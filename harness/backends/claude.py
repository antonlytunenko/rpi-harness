"""Claude Code backend.

Layout written into the workspace (never over files the repository already has):

* ``.claude/agents/harness.md``   the orchestrator, started with ``--agent harness``;
  the file-scoped rules are appended to it, because the harness fully controls this
  file whereas a repository may already own its ``CLAUDE.md``.
* ``.claude/commands/<phase>.md`` one slash command per phase prompt.

The workflow's ``model`` hint is a Copilot-era pin and is deliberately not applied
here; Claude Code's default model is used.
"""
from __future__ import annotations

from harness.backends._yaml import frontmatter
from harness.backends.base import AgentBackend
from harness.workflow import Workflow

AGENT_NAME = "harness"

_TOOL_MAP = {
    "search": ["Grep", "Glob"],
    "read": ["Read"],
    "edit": ["Edit", "Write"],
    "shell": ["Bash"],
    "repo": [],  # repository access goes through `gh` in Bash
}

OAUTH_TOKEN_PREFIX = "sk-ant-oat"


def _tools(names: list[str]) -> str:
    seen: list[str] = []
    for name in names:
        for tool in _TOOL_MAP[name]:
            if tool not in seen:
                seen.append(tool)
    return ", ".join(seen)


def _demote_h1(body: str) -> str:
    return "\n".join(
        "#### " + line[2:] if line.startswith("# ") else line for line in body.strip().splitlines()
    )


class ClaudeBackend(AgentBackend):
    name = "claude"
    image = "rpi-harness-agent-claude:latest"
    model_token_env = "HARNESS_CLAUDE_TOKEN"
    npm_package = "@anthropic-ai/claude-code"
    allowed_hosts = ("api.anthropic.com",)
    # Keep the sandbox's only model-provider egress to api.anthropic.com.
    extra_env = {
        "DISABLE_TELEMETRY": "1",
        "DISABLE_ERROR_REPORTING": "1",
        "DISABLE_AUTOUPDATER": "1",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    }
    # An Anthropic credential is unrelated to GitHub tokens: never reuse the repo token.
    model_token_falls_back_to_repo_token = False

    def command(self, prompt: str) -> list[str]:
        # The container is the permission boundary, so prompts are bypassed inside it.
        return [
            "claude", "-p", prompt,
            "--agent", AGENT_NAME,
            "--permission-mode", "bypassPermissions",
        ]

    def credential_env(self, model_token: str) -> dict[str, str]:
        # `claude setup-token` yields an OAuth token; otherwise assume an API key.
        if model_token.startswith(OAUTH_TOKEN_PREFIX):
            return {"CLAUDE_CODE_OAUTH_TOKEN": model_token}
        return {"ANTHROPIC_API_KEY": model_token}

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
            f".claude/agents/{AGENT_NAME}.md": frontmatter([
                ("name", agent.meta["name"]),
                ("description", agent.meta["description"]),
                ("tools", _tools(agent.meta["tools"])),
            ]) + body
        }
        for phase, doc in workflow.phases.items():
            files[f".claude/commands/{phase}.md"] = (
                frontmatter([
                    ("description", doc.meta["description"]),
                    ("allowed-tools", _tools(doc.meta["tools"])),
                ])
                + doc.body
            )
        return files
