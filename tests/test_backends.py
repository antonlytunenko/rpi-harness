"""Tests for the backend registry, CopilotBackend rendering and prepare()."""
from __future__ import annotations

import pathlib

import pytest

from harness.backends import BACKENDS, get_backend
from harness.workflow import load_workflow
from tests.fakes import FakeBackend

ROOT = pathlib.Path(__file__).resolve().parent.parent
WORKFLOW = load_workflow(ROOT / "workflows")


def test_registry_and_unknown_backend():
    assert "copilot" in BACKENDS
    assert get_backend("copilot").name == "copilot"
    with pytest.raises(ValueError, match="unknown agent backend 'nope'.*copilot"):
        get_backend("nope")


def test_copilot_command_and_credentials():
    b = get_backend("copilot")
    assert b.command("p") == ["copilot", "-p", "p", "--allow-all-tools"]
    assert b.host_command("p") == ["gh", "copilot", "--", "-p", "p", "--allow-all-tools"]
    assert b.credential_env("t") == {"COPILOT_GITHUB_TOKEN": "t"}
    assert b.model_token_env == "HARNESS_COPILOT_TOKEN"
    assert "*.githubcopilot.com" in b.allowed_hosts


def test_copilot_render_produces_the_seven_expected_files():
    assert sorted(get_backend("copilot").render(WORKFLOW)) == [
        ".github/agents/harness.md",
        ".github/instructions/implement.instructions.md",
        ".github/instructions/plan.instructions.md",
        ".github/instructions/research.instructions.md",
        ".github/prompts/implement.prompt.md",
        ".github/prompts/plan.prompt.md",
        ".github/prompts/research.prompt.md",
    ]


def test_copilot_render_uses_copilot_vocabulary():
    files = get_backend("copilot").render(WORKFLOW)
    agent = files[".github/agents/harness.md"]
    assert agent.startswith("---\nname: harness\ndescription: State-machine orchestrator")
    assert "\nmodel: claude-sonnet-4-5\ntools:\n" in agent
    assert "  - codebase\n  - runCommands\n  - readFile\n  - editFiles\n  - githubRepo\n" in agent
    assert files[".github/prompts/plan.prompt.md"].startswith("---\nmode: agent\n")
    assert files[".github/instructions/implement.instructions.md"].startswith(
        '---\napplyTo: "**/*.{py,js,ts,go,rb}"\n---\n'
    )


def test_prepare_writes_files_and_never_overwrites_existing(tmp_path):
    existing = tmp_path / ".github" / "agents" / "harness.md"
    existing.parent.mkdir(parents=True)
    existing.write_text("repo's own agent")

    written = get_backend("copilot").prepare(tmp_path, WORKFLOW)

    assert existing.read_text() == "repo's own agent"
    assert ".github/agents/harness.md" not in written
    assert (tmp_path / ".github" / "prompts" / "research.prompt.md").is_file()
    assert len(written) == 6


def test_another_backend_gets_its_own_layout_from_the_same_workflow(tmp_path):
    written = FakeBackend().prepare(tmp_path, WORKFLOW)
    assert ".fake/agent.md" in written
    assert not (tmp_path / ".github").exists()
    assert (tmp_path / ".fake" / "agent.md").read_text() == WORKFLOW.agent.body


# --- Claude ---------------------------------------------------------------

CLAUDE = get_backend("claude")


def test_claude_command_starts_the_harness_agent_with_permissions_bypassed():
    assert CLAUDE.command("do it") == [
        "claude", "-p", "do it", "--agent", "harness", "--permission-mode", "bypassPermissions",
    ]
    assert CLAUDE.command("x") == CLAUDE.host_command("x")


def test_claude_agent_name_matches_the_neutral_workflow():
    from harness.backends.claude import AGENT_NAME
    assert WORKFLOW.agent.meta["name"] == AGENT_NAME


def test_claude_credentials_oauth_token_vs_api_key():
    assert CLAUDE.credential_env("sk-ant-oat01-abc") == {"CLAUDE_CODE_OAUTH_TOKEN": "sk-ant-oat01-abc"}
    assert CLAUDE.credential_env("sk-ant-api03-abc") == {"ANTHROPIC_API_KEY": "sk-ant-api03-abc"}


def test_claude_never_reuses_the_repo_token_and_limits_egress():
    assert CLAUDE.model_token_falls_back_to_repo_token is False
    assert CLAUDE.allowed_hosts == ("api.anthropic.com",)
    assert CLAUDE.extra_env["DISABLE_TELEMETRY"] == "1"
    assert CLAUDE.image != get_backend("copilot").image
    assert CLAUDE.npm_package == "@anthropic-ai/claude-code"


def test_claude_render_layout_and_tool_vocabulary():
    files = CLAUDE.render(WORKFLOW)
    assert sorted(files) == [
        ".claude/agents/harness.md",
        ".claude/commands/implement.md",
        ".claude/commands/plan.md",
        ".claude/commands/research.md",
    ]
    agent = files[".claude/agents/harness.md"]
    assert agent.startswith("---\nname: harness\ndescription: State-machine orchestrator")
    assert "\ntools: Grep, Glob, Bash, Read, Edit, Write\n---\n" in agent
    assert "model:" not in agent.split("---")[1]            # Copilot-era pin not applied
    assert "allowed-tools: Read, Edit, Write, Bash\n" in files[".claude/commands/plan.md"]


def test_claude_inlines_scoped_rules_into_the_agent_file():
    agent = CLAUDE.render(WORKFLOW)[".claude/agents/harness.md"]
    assert "## File-scoped constraints" in agent
    for scope in ("**/*.{py,js,ts,go,rb}", ".tickets/ticket*/PLAN.md", ".tickets/ticket*/RESEARCH.md"):
        assert f"### Scope: `{scope}`" in agent
    assert "#### Implement Phase Constraints" in agent      # H1 demoted under the section
    assert "\n# Implement Phase Constraints" not in agent


def test_claude_prepare_keeps_a_repositorys_own_claude_files(tmp_path):
    own = tmp_path / ".claude" / "agents" / "harness.md"
    own.parent.mkdir(parents=True)
    own.write_text("mine")
    written = CLAUDE.prepare(tmp_path, WORKFLOW)
    assert own.read_text() == "mine"
    assert written == [
        ".claude/commands/implement.md", ".claude/commands/plan.md", ".claude/commands/research.md",
    ]
