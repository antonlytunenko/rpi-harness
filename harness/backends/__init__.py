"""Agent backends and their registry."""
from __future__ import annotations

from harness.backends.base import AgentBackend
from harness.backends.claude import ClaudeBackend
from harness.backends.copilot import CopilotBackend
from harness.backends.opencode import OpenCodeBackend

DEFAULT_BACKEND = "copilot"

BACKENDS: dict[str, type[AgentBackend]] = {
    CopilotBackend.name: CopilotBackend,
    ClaudeBackend.name: ClaudeBackend,
    OpenCodeBackend.name: OpenCodeBackend,
}


def get_backend(name: str = DEFAULT_BACKEND) -> AgentBackend:
    """Return an instance of the backend registered as *name*."""
    try:
        return BACKENDS[name]()
    except KeyError:
        raise ValueError(
            f"unknown agent backend {name!r}; available: {', '.join(sorted(BACKENDS))}"
        ) from None


__all__ = ["AgentBackend", "BACKENDS", "DEFAULT_BACKEND", "get_backend"]
