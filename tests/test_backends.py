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
