"""Runner module: invoke a backend's agent for a prepared workspace.

By default the agent runs inside the Docker sandbox. Running on the host is only
possible through the explicit dev override ``HARNESS_ALLOW_HOST=1``.
"""
from __future__ import annotations

import logging
import os
import subprocess

from harness.backends import AgentBackend
from harness.sandbox import GITHUB_HOSTS, SandboxConfig, run_in_sandbox
from harness.tokens import MissingCredentialError, TokenProvider, build_agent_env

logger = logging.getLogger(__name__)

ALLOW_HOST_ENV = "HARNESS_ALLOW_HOST"
SANDBOX_REFUSED_EXIT_CODE = 2


def _sandbox_config(backend: AgentBackend) -> SandboxConfig:
    return SandboxConfig(
        image=os.environ.get("HARNESS_IMAGE", backend.image),
        allowed_hosts=GITHUB_HOSTS + backend.allowed_hosts,
    )


def invoke_agent(
    repo_path: str,
    prompt: str,
    backend: AgentBackend,
    repo_url: str = "",
    provider: TokenProvider | None = None,
) -> int:
    """Run *backend*'s agent with *prompt* against the workspace at *repo_path*.

    Sandboxed unless ``HARNESS_ALLOW_HOST=1``. The sandbox gets credentials only
    from :mod:`harness.tokens` (a repo token resolved for *repo_url*, plus a
    model token); the user's own ``gh`` login is never forwarded.

    Returns:
        The process exit code (``2`` when the sandbox cannot be used safely).
    """
    if os.environ.get(ALLOW_HOST_ENV) == "1":
        logger.warning("%s=1: running the agent on the HOST without isolation", ALLOW_HOST_ENV)
        result = subprocess.run(
            backend.host_command(prompt),
            cwd=repo_path,
        )
        return result.returncode

    try:
        env = build_agent_env(repo_url, backend, provider)
    except MissingCredentialError as exc:
        logger.error(
            "%s; refusing to run without credentials "
            "(set %s=1 to run unsandboxed for development)",
            exc,
            ALLOW_HOST_ENV,
        )
        return SANDBOX_REFUSED_EXIT_CODE

    return run_in_sandbox(
        repo_path,
        backend.command(prompt),
        env=env,
        config=_sandbox_config(backend),
    )
