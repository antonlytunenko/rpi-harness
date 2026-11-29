"""Build the sandbox image for one backend."""
from __future__ import annotations

import subprocess

from harness.backends.base import AgentBackend


def build_argv(backend: AgentBackend, context: str) -> list[str]:
    """Return the ``docker build`` argv that installs *backend*'s CLI into its image."""
    return [
        "docker", "build",
        "--build-arg", f"AGENT_NPM_PACKAGE={backend.npm_package}",
        "-t", backend.image,
        context,
    ]


def build_image(backend: AgentBackend, context: str) -> int:
    """Build the image for *backend*; returns docker's exit code."""
    return subprocess.run(build_argv(backend, context)).returncode
