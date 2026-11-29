"""opencode + Ollama backend: a fully local model behind the sandbox.

opencode is the agent CLI; the model is served by an Ollama instance on the
operator's machine. No model credential exists, so none is required or injected.

Layout written into the workspace (never over files the repository already has):

* ``.opencode/agent/harness.md``   the orchestrator (``--agent harness``), with the
  file-scoped rules appended, as for Claude;
* ``.opencode/command/<phase>.md`` one command per phase prompt.

The provider is *not* written into the workspace. It is passed as
``OPENCODE_CONFIG_CONTENT`` so a repository's own ``opencode.json`` cannot redirect
the model to another host, and so nothing needs to be committed or cleaned up.

Network: the sandbox has no route to the host. The egress proxy is given exactly one
extra rule, ``<ollama host>:<port>``; everything else stays blocked.

Ollama defaults to a 4k context window, far too small for an agent loop. Start it
with a larger one, e.g. ``OLLAMA_CONTEXT_LENGTH=32768 ollama serve``.

Environment (host side):

* ``HARNESS_OLLAMA_URL``   Ollama base URL as the sandbox sees it
  (default ``http://host.docker.internal:11434``);
* ``HARNESS_OLLAMA_MODEL`` model tag (default ``qwen3-coder:30b``); must support tools.
"""
from __future__ import annotations

import json
import os
from urllib.parse import urlsplit

from harness.backends._yaml import frontmatter
from harness.backends.base import AgentBackend
from harness.workflow import Workflow

AGENT_NAME = "harness"
PROVIDER_ID = "ollama"

OLLAMA_URL_ENV = "HARNESS_OLLAMA_URL"
OLLAMA_MODEL_ENV = "HARNESS_OLLAMA_MODEL"
DEFAULT_OLLAMA_URL = "http://host.docker.internal:11434"
DEFAULT_OLLAMA_MODEL = "qwen3-coder:30b"

_ALL_TOOLS = ("bash", "edit", "write", "patch", "read", "grep", "glob", "list", "webfetch")
_TOOL_MAP = {
    "search": ["grep", "glob", "list"],
    "read": ["read"],
    "edit": ["edit", "write", "patch"],
    "shell": ["bash"],
    "repo": [],  # repository access goes through `gh` in bash
}


def _tools(names: list[str]) -> dict[str, bool]:
    """Enable exactly the requested tools; opencode enables everything not listed."""
    enabled = {tool for name in names for tool in _TOOL_MAP[name]}
    return {tool: tool in enabled for tool in _ALL_TOOLS}


def _demote_h1(body: str) -> str:
    return "\n".join(
        "#### " + line[2:] if line.startswith("# ") else line for line in body.strip().splitlines()
    )


def _rule(url: str) -> str:
    """Return the egress-proxy rule (``host:port``) that permits *url*."""
    parts = urlsplit(url)
    if not parts.hostname:
        raise ValueError(f"{OLLAMA_URL_ENV} must be an absolute URL, got {url!r}")
    port = parts.port or (443 if parts.scheme == "https" else 80)
    return f"{parts.hostname}:{port}"


class OpenCodeBackend(AgentBackend):
    name = "opencode"
    image = "rpi-harness-agent-opencode:latest"
    npm_package = "opencode-ai"
    model_token_env = ""
    needs_model_token = False
    model_token_falls_back_to_repo_token = False

    def __init__(self, ollama_url: str | None = None, model: str | None = None) -> None:
        self.ollama_url = (
            ollama_url or os.environ.get(OLLAMA_URL_ENV) or DEFAULT_OLLAMA_URL
        ).rstrip("/")
        self.model = model or os.environ.get(OLLAMA_MODEL_ENV) or DEFAULT_OLLAMA_MODEL
        self.allowed_hosts = (_rule(self.ollama_url),)
        self.extra_env = {
            "OPENCODE_CONFIG_CONTENT": self.config_json(self.ollama_url),
            "OPENCODE_DISABLE_AUTOUPDATE": "true",
            # Model metadata comes from models.dev / models.opencode.ai; not needed offline.
            "OPENCODE_DISABLE_MODELS_FETCH": "true",
        }

    def config_json(self, base_url: str) -> str:
        """opencode config: Ollama as an OpenAI-compatible provider, nothing prompts."""
        return json.dumps({
            "$schema": "https://opencode.ai/config.json",
            "model": f"{PROVIDER_ID}/{self.model}",
            "autoupdate": False,
            "share": "disabled",
            # The container is the permission boundary, so prompts are bypassed inside it.
            "permission": {"edit": "allow", "bash": "allow", "webfetch": "deny"},
            "provider": {
                PROVIDER_ID: {
                    "npm": "@ai-sdk/openai-compatible",
                    "name": "Ollama",
                    "options": {"baseURL": f"{base_url}/v1"},
                    "models": {self.model: {"name": self.model, "tools": True}},
                }
            },
        }, separators=(",", ":"))

    def command(self, prompt: str) -> list[str]:
        return [
            "opencode", "run", prompt,
            "--agent", AGENT_NAME,
            "--model", f"{PROVIDER_ID}/{self.model}",
        ]

    def host_command(self, prompt: str) -> list[str]:
        # On the host Ollama is on loopback, not behind the container gateway.
        host_url = os.environ.get(OLLAMA_URL_ENV) or "http://localhost:11434"
        return [
            "env", f"OPENCODE_CONFIG_CONTENT={self.config_json(host_url.rstrip('/'))}",
            *self.command(prompt),
        ]

    def credential_env(self, model_token: str) -> dict[str, str]:
        return {}  # Ollama is keyless

    def render(self, workflow: Workflow) -> dict[str, str]:
        agent = workflow.agent
        body = agent.body.rstrip("\n") + "\n"
        if workflow.rules:
            body += (
                "\n## File-scoped constraints\n\n"
                "Each rule below applies only when working on files matching its scope.\n"
            )
            for doc in workflow.rules.values():
                body += f"\n### Scope: `{doc.meta['scope']}`\n\n{_demote_h1(doc.body)}\n"

        files = {
            f".opencode/agent/{AGENT_NAME}.md": frontmatter([
                ("description", agent.meta["description"]),
                ("mode", "primary"),
                ("tools", _tools(agent.meta["tools"])),
            ]) + body
        }
        for phase, doc in workflow.phases.items():
            files[f".opencode/command/{phase}.md"] = (
                frontmatter([
                    ("description", doc.meta["description"]),
                    ("agent", AGENT_NAME),
                ])
                + doc.body
            )
        return files
