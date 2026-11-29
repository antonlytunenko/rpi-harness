"""GitHub Copilot CLI backend."""
from __future__ import annotations

from harness.backends._yaml import frontmatter as _frontmatter
from harness.backends.base import AgentBackend
from harness.workflow import Workflow

_TOOL_MAP = {
    "search": "codebase",
    "read": "readFile",
    "edit": "editFiles",
    "shell": "runCommands",
    "repo": "githubRepo",
}

def _tools(names: list[str]) -> list[str]:
    return [_TOOL_MAP[name] for name in names]


class CopilotBackend(AgentBackend):
    name = "copilot"
    model_token_env = "HARNESS_COPILOT_TOKEN"
    npm_package = "@github/copilot"
    model_token_falls_back_to_repo_token = True
    allowed_hosts = ("api.githubcopilot.com", "*.githubcopilot.com")

    def command(self, prompt: str) -> list[str]:
        return ["copilot", "-p", prompt, "--allow-all-tools"]

    def host_command(self, prompt: str) -> list[str]:
        return ["gh", "copilot", "--", "-p", prompt, "--allow-all-tools"]

    def credential_env(self, model_token: str) -> dict[str, str]:
        return {"COPILOT_GITHUB_TOKEN": model_token}

    def render(self, workflow: Workflow) -> dict[str, str]:
        files: dict[str, str] = {}
        agent = workflow.agent
        files[".github/agents/harness.md"] = (
            _frontmatter([
                ("name", agent.meta["name"]),
                ("description", agent.meta["description"]),
                *([("model", agent.meta["model"])] if "model" in agent.meta else []),
                ("tools", _tools(agent.meta["tools"])),
            ])
            + agent.body
        )
        for phase, doc in workflow.phases.items():
            files[f".github/prompts/{phase}.prompt.md"] = (
                _frontmatter([
                    ("mode", "agent"),
                    ("description", doc.meta["description"]),
                    ("tools", _tools(doc.meta["tools"])),
                ])
                + doc.body
            )
        for phase, doc in workflow.rules.items():
            files[f".github/instructions/{phase}.instructions.md"] = (
                _frontmatter([("applyTo", doc.meta["scope"])]) + doc.body
            )
        return files
