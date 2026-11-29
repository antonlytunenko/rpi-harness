"""Tests for harness.sandbox."""
from __future__ import annotations

import subprocess
from unittest.mock import MagicMock, patch

from harness.sandbox import (
    SETUP_FAILED_EXIT_CODE,
    TIMEOUT_EXIT_CODE,
    SandboxConfig,
    SandboxSetupError,
    build_docker_argv,
    build_proxy_argv,
    run_in_sandbox,
)


def _argv(**kw):
    return build_docker_argv(
        "n", "/ws", ["copilot", "-p", "x"], kw.get("env", ["GH_TOKEN"]),
        kw.get("config", SandboxConfig()), 501, 20, "net1", "proxy1",
    )


def _value(argv, flag):
    return argv[argv.index(flag) + 1]


def test_hardening_flags_present():
    argv = _argv()
    assert argv[:3] == ["docker", "run", "--rm"]
    assert "--read-only" in argv
    assert _value(argv, "--cap-drop") == "ALL"
    assert _value(argv, "--security-opt") == "no-new-privileges"
    assert _value(argv, "--user") == "501:20"
    assert "--privileged" not in argv


def test_only_workspace_is_mounted():
    argv = _argv()
    volumes = [argv[i + 1] for i, a in enumerate(argv) if a in ("-v", "--volume")]
    assert volumes == ["/ws:/workspace:rw"]
    assert not any("docker.sock" in a for a in argv)


def test_agent_is_on_internal_network_and_uses_proxy():
    argv = _argv()
    assert _value(argv, "--network") == "net1"
    assert "HTTPS_PROXY=http://proxy1:3128" in argv
    assert "NO_PROXY=" in argv


def test_resource_limits_from_config():
    argv = _argv(config=SandboxConfig(memory="1g", cpus="1", pids_limit=64))
    assert _value(argv, "--memory") == "1g"
    assert _value(argv, "--cpus") == "1"
    assert _value(argv, "--pids-limit") == "64"


def test_env_passed_by_name_only_and_command_after_image():
    argv = _argv(env=["GH_TOKEN"])
    assert "GH_TOKEN" in argv and not any(a.startswith("GH_TOKEN=") for a in argv)
    image_idx = argv.index("rpi-harness-agent:latest")
    assert argv[image_idx + 1:] == ["copilot", "-p", "x"]


def test_proxy_argv_is_hardened_unmounted_and_carries_allowlist():
    cfg = SandboxConfig(allowed_hosts=("github.com", "*.example.org"))
    argv = build_proxy_argv("p", "net1", cfg, 501, 20)
    assert "--read-only" in argv and _value(argv, "--cap-drop") == "ALL"
    assert _value(argv, "--network") == "net1"
    assert "-v" not in argv and "--volume" not in argv
    allowed = [argv[i + 1] for i, a in enumerate(argv) if a == "--allow"]
    assert allowed == ["github.com", "*.example.org"]


def test_default_allowlist_is_github_only_and_has_no_wildcard_everything():
    hosts = SandboxConfig().allowed_hosts
    assert "*" not in hosts and "*." not in hosts
    assert not any("copilot" in h for h in hosts)


def _patched(**overrides):
    base = dict(
        _start_egress=MagicMock(), _stop_egress=MagicMock(),
    )
    base.update(overrides)
    return base


def test_secret_value_never_in_argv_but_in_subprocess_env():
    mocks = _patched()
    with (
        patch("harness.sandbox._start_egress", mocks["_start_egress"]),
        patch("harness.sandbox._stop_egress", mocks["_stop_egress"]),
        patch("harness.sandbox.subprocess.run", return_value=MagicMock(returncode=0)) as run,
    ):
        run_in_sandbox("/ws", ["true"], {"GH_TOKEN": "s3cret"})
    args, kwargs = run.call_args
    assert "s3cret" not in " ".join(args[0])
    assert kwargs["env"]["GH_TOKEN"] == "s3cret"


def test_returns_container_exit_code_and_always_cleans_up():
    start, stop = MagicMock(), MagicMock()
    with (
        patch("harness.sandbox._start_egress", start),
        patch("harness.sandbox._stop_egress", stop),
        patch("harness.sandbox.subprocess.run", return_value=MagicMock(returncode=7)),
    ):
        assert run_in_sandbox("/ws", ["true"], {}) == 7
    start.assert_called_once()
    stop.assert_called_once()


def test_agent_not_run_when_egress_setup_fails():
    stop = MagicMock()
    with (
        patch("harness.sandbox._start_egress", side_effect=SandboxSetupError("boom")),
        patch("harness.sandbox._stop_egress", stop),
        patch("harness.sandbox.subprocess.run") as run,
    ):
        code = run_in_sandbox("/ws", ["true"], {})
    assert code == SETUP_FAILED_EXIT_CODE
    run.assert_not_called()
    stop.assert_called_once()


def test_timeout_kills_container_and_cleans_up():
    calls = []
    stop = MagicMock()

    def fake_run(argv, **kw):
        calls.append(argv)
        if argv[1] == "run":
            raise subprocess.TimeoutExpired(argv, 1)
        return MagicMock(returncode=0)

    with (
        patch("harness.sandbox._start_egress"),
        patch("harness.sandbox._stop_egress", stop),
        patch("harness.sandbox.subprocess.run", side_effect=fake_run),
    ):
        code = run_in_sandbox("/ws", ["sleep", "9"], {}, SandboxConfig(timeout_s=1))

    assert code == TIMEOUT_EXIT_CODE
    assert calls[-1][:2] == ["docker", "kill"]
    assert calls[-1][2] == calls[0][calls[0].index("--name") + 1]
    stop.assert_called_once()


def test_host_gateway_is_opt_in_and_only_for_the_proxy():
    plain = build_proxy_argv("p", "n", SandboxConfig(), 501, 20)
    assert "--add-host" not in plain          # Docker/Rancher Desktop resolve it natively
    cfg = SandboxConfig(allowed_hosts=("host.docker.internal:11434",), host_gateway=True)
    argv = build_proxy_argv("p", "n", cfg, 501, 20)
    assert _value(argv, "--add-host") == "host.docker.internal:host-gateway"
    assert argv.index("--add-host") < argv.index(cfg.image)
    assert "--add-host" not in _argv(config=cfg)   # the agent container never gets it
