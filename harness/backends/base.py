"""AgentBackend: everything that is specific to one coding agent.

A backend answers four questions and nothing else knows the answers:

* how is the agent started (``command``);
* which credential does it need and how is it passed (``model_token_env``,
  ``credential_env``);
* which extra hosts may the sandbox reach (``allowed_hosts``);
* how is the neutral workflow laid out in the workspace for it (``render``).
"""
from __future__ import annotations

import pathlib
from abc import ABC, abstractmethod

from harness.workflow import Workflow


class AgentBackend(ABC):
    #: registry key, used by ``--agent``
    name: str
    #: sandbox image that contains this agent's CLI
    image: str = "rpi-harness-agent:latest"
    #: host environment variable holding the model credential
    model_token_env: str
    #: hosts the agent needs beyond the GitHub hosts every backend gets
    allowed_hosts: tuple[str, ...] = ()
    #: npm package that provides the agent CLI (used to build the sandbox image)
    npm_package: str
    #: non-secret container environment (e.g. switching off telemetry)
    extra_env: dict[str, str] = {}
    #: may a missing model token be replaced by the repo token? Only safe when the
    #: model provider authenticates with GitHub tokens; never send one elsewhere.
    model_token_falls_back_to_repo_token: bool = False
    #: False for a keyless provider (e.g. a local Ollama): no model credential is
    #: required or injected, and ``model_token_env`` is ignored.
    needs_model_token: bool = True

    @abstractmethod
    def command(self, prompt: str) -> list[str]:
        """Return the argv that runs the agent non-interactively inside the sandbox."""

    def host_command(self, prompt: str) -> list[str]:
        """Return the argv for the unsandboxed development override."""
        return self.command(prompt)

    @abstractmethod
    def credential_env(self, model_token: str) -> dict[str, str]:
        """Return the container environment variables that carry *model_token*."""

    @abstractmethod
    def render(self, workflow: Workflow) -> dict[str, str]:
        """Return ``{relative path: content}`` for the files this agent reads."""

    def prepare(self, workspace: str | pathlib.Path, workflow: Workflow) -> list[str]:
        """Write the rendered workflow into *workspace*; never overwrite existing files.

        Files the target repository already provides take precedence. Returns the
        relative paths that were written.
        """
        root = pathlib.Path(workspace)
        written: list[str] = []
        for rel, content in self.render(workflow).items():
            target = root / rel
            if target.exists():
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content)
            written.append(rel)
        return written
