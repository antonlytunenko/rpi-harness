"""Docker sandbox: run the agent in an ephemeral, locked-down container.

The boundary lives outside the agent:

* only the workspace is mounted, the root filesystem is read-only, all
  capabilities are dropped, and secrets are injected through environment
  variables only (never mounted from the host);
* the agent runs on a Docker ``--internal`` network with no route out. Its only
  path to the internet is an allowlisting HTTPS proxy sidecar
  (:mod:`harness.egress_proxy`). If the proxy cannot be started the agent is not
  run: there is no fallback to open networking.
"""
from __future__ import annotations

import logging
import os
import subprocess
import time
import uuid
from dataclasses import dataclass

logger = logging.getLogger(__name__)

TIMEOUT_EXIT_CODE = 124
SETUP_FAILED_EXIT_CODE = 125

PROXY_PORT = 3128
PROXY_SCRIPT = "/opt/harness/egress_proxy.py"
HOST_GATEWAY = "host.docker.internal"

# Hosts every run needs for git/gh. A backend adds its own model-provider hosts
# (AgentBackend.allowed_hosts). ``*.example.com`` matches subdomains only.
GITHUB_HOSTS: tuple[str, ...] = (
    "github.com",
    "api.github.com",
    "codeload.github.com",
    "*.githubusercontent.com",
)


@dataclass(frozen=True)
class SandboxConfig:
    image: str = "rpi-harness-agent:latest"
    memory: str = "4g"
    cpus: str = "2"
    pids_limit: int = 512
    timeout_s: int = 3600
    allowed_hosts: tuple[str, ...] = GITHUB_HOSTS
    #: map host.docker.internal to the host gateway for the proxy (native Linux only)
    host_gateway: bool = False


class SandboxSetupError(RuntimeError):
    """The sandbox (network or egress proxy) could not be set up safely."""


def _hardening_flags(uid: int, gid: int) -> list[str]:
    return [
        "--user", f"{uid}:{gid}",
        "--read-only",
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
    ]


def build_docker_argv(
    name: str,
    workspace: str,
    command: list[str],
    env_names: list[str],
    config: SandboxConfig,
    uid: int,
    gid: int,
    network: str,
    proxy_host: str,
) -> list[str]:
    """Return the ``docker run`` argv for one sandboxed agent invocation.

    Secret *values* never appear in argv: ``-e NAME`` makes docker read the value
    from its own environment (see :func:`run_in_sandbox`).
    """
    proxy_url = f"http://{proxy_host}:{PROXY_PORT}"
    argv = [
        "docker", "run", "--rm",
        "--name", name,
        *_hardening_flags(uid, gid),
        "--network", network,
        "--memory", config.memory,
        "--cpus", config.cpus,
        "--pids-limit", str(config.pids_limit),
        "--tmpfs", "/tmp:rw,exec,mode=1777,size=1g",
        "--tmpfs", "/home/agent:rw,exec,mode=1777,size=512m",
        "-e", "HOME=/home/agent",
        "-v", f"{workspace}:/workspace:rw",
        "-w", "/workspace",
    ]
    for var in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy"):
        argv += ["-e", f"{var}={proxy_url}"]
    argv += ["-e", "NO_PROXY=", "-e", "no_proxy="]
    for env_name in env_names:
        argv += ["-e", env_name]
    return argv + [config.image] + command


def build_proxy_argv(
    name: str, network: str, config: SandboxConfig, uid: int, gid: int
) -> list[str]:
    """Return the ``docker run`` argv for the egress proxy sidecar.

    It starts on the internal network only; the caller then attaches it to the
    default bridge so it alone can reach the internet.
    """
    argv = [
        "docker", "run", "-d",
        "--name", name,
        *_hardening_flags(uid, gid),
        "--network", network,
        "--memory", "256m",
        "--pids-limit", "128",
    ]
    # Docker/Rancher Desktop resolve host.docker.internal themselves (and forcing
    # host-gateway there would point at the VM, not the machine). Native Linux needs it.
    # Only the proxy, never the agent, can resolve the host.
    if config.host_gateway:
        argv += ["--add-host", f"{HOST_GATEWAY}:host-gateway"]
    argv += [config.image, "python3", PROXY_SCRIPT, "--port", str(PROXY_PORT)]
    for host in config.allowed_hosts:
        argv += ["--allow", host]
    return argv


def _docker(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    result = subprocess.run(["docker", *args], capture_output=True, text=True)
    if check and result.returncode != 0:
        raise SandboxSetupError(
            f"docker {' '.join(args[:2])} failed: {result.stderr.strip()}"
        )
    return result


def _start_egress(
    net: str, proxy: str, config: SandboxConfig, uid: int, gid: int, wait_s: float = 15
) -> None:
    """Create the internal network and start the proxy; raise if it is not ready."""
    _docker("network", "create", "--internal", net)
    result = subprocess.run(
        build_proxy_argv(proxy, net, config, uid, gid), capture_output=True, text=True
    )
    if result.returncode != 0:
        raise SandboxSetupError(f"proxy start failed: {result.stderr.strip()}")
    _docker("network", "connect", "bridge", proxy)

    deadline = time.monotonic() + wait_s
    while time.monotonic() < deadline:
        logs = _docker("logs", proxy, check=False)
        if "LISTENING" in logs.stdout + logs.stderr:
            return
        time.sleep(0.2)
    raise SandboxSetupError("egress proxy did not become ready")


def _stop_egress(net: str, proxy: str) -> None:
    """Log the proxy's allow/deny audit trail, then remove proxy and network."""
    logs = _docker("logs", proxy, check=False)
    for line in (logs.stdout + logs.stderr).splitlines():
        if line.startswith("DENY"):
            logger.warning("egress %s", line)
        elif line.startswith(("ALLOW", "FAIL")):
            logger.info("egress %s", line)
    _docker("rm", "-f", proxy, check=False)
    _docker("network", "rm", net, check=False)


def run_in_sandbox(
    workspace: str,
    command: list[str],
    env: dict[str, str],
    config: SandboxConfig | None = None,
) -> int:
    """Run *command* in a fresh container with *workspace* as its only mount.

    Returns the container's exit code, ``TIMEOUT_EXIT_CODE`` when the time limit
    is hit (the container is killed), or ``SETUP_FAILED_EXIT_CODE`` when the
    egress proxy could not be started (the agent is then never run).
    """
    config = config or SandboxConfig()
    run_id = uuid.uuid4().hex[:12]
    name = f"rpi-harness-{run_id}"
    net, proxy = f"{name}-net", f"{name}-proxy"
    uid, gid = os.getuid(), os.getgid()

    try:
        _start_egress(net, proxy, config, uid, gid)
    except SandboxSetupError as exc:
        logger.error("sandbox setup failed, agent not run: %s", exc)
        _stop_egress(net, proxy)
        return SETUP_FAILED_EXIT_CODE

    argv = build_docker_argv(
        name, str(workspace), command, sorted(env), config, uid, gid, net, proxy
    )
    docker_env = {**os.environ, **env}
    try:
        return subprocess.run(argv, env=docker_env, timeout=config.timeout_s).returncode
    except subprocess.TimeoutExpired:
        logger.error("sandbox %s exceeded %ds, killing", name, config.timeout_s)
        subprocess.run(["docker", "kill", name], capture_output=True)
        return TIMEOUT_EXIT_CODE
    finally:
        _stop_egress(net, proxy)
