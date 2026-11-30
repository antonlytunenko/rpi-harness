"""Tests for harness.run (one-shot core)."""
from __future__ import annotations

import json
import pathlib
from unittest.mock import MagicMock, patch

from harness.gate import GATED_EXIT_CODE, GateDecision
from harness.run import COMMENTS_FILE, build_prompt, run_item
from tests.fakes import FakeBackend

URL = "https://github.com/o/r"
ROOT = str(pathlib.Path(__file__).resolve().parent.parent)


def _gate(allowed=True, comments=None):
    gate = MagicMock()
    gate.check.return_value = GateDecision(allowed, "ok" if allowed else "nope")
    gate.authorized_comments.return_value = [] if comments is None and allowed else comments
    return gate


def _clone(tmp_path):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    return repo


def _run(tmp_path=None, kind="issue", number=3, gate=None, backend=None, work="/w", root=ROOT):
    return run_item(URL, kind, number, work, root, gate=gate or _gate(), backend=backend or FakeBackend())


def test_build_prompt_names_item_and_comments_file():
    prompt = build_prompt(URL, "pr", 7)
    assert prompt.startswith(f"Run harness for pr #7 in repository {URL}")
    assert COMMENTS_FILE in prompt


def test_gated_item_never_provisions_or_runs_agent():
    with patch("harness.run.provision") as prov, patch("harness.run.invoke_agent") as inv:
        code = _run(gate=_gate(allowed=False))
    assert code == GATED_EXIT_CODE
    prov.assert_not_called()
    inv.assert_not_called()


def test_unreadable_comments_deny():
    gate = _gate()
    gate.authorized_comments.return_value = None
    with patch("harness.run.provision") as prov, patch("harness.run.invoke_agent") as inv:
        assert _run(gate=gate) == GATED_EXIT_CODE
    prov.assert_not_called()
    inv.assert_not_called()


def test_invalid_workflow_skips_everything(tmp_path):
    with patch("harness.run.provision") as prov, patch("harness.run.invoke_agent") as inv:
        assert _run(root=str(tmp_path)) == 1
    prov.assert_not_called()
    inv.assert_not_called()


def test_provisions_prepares_with_backend_writes_comments_then_invokes_agent(tmp_path):
    repo = _clone(tmp_path)
    comments = [{"id": 1, "author": "me", "body": "go", "created_at": "t"}]
    backend = FakeBackend()
    with (
        patch("harness.run.provision", return_value=repo) as prov,
        patch("harness.run.invoke_agent", return_value=0) as inv,
    ):
        code = _run(gate=_gate(comments=comments), backend=backend, work="/w")

    prov.assert_called_once_with("/w", URL, "issue", 3)
    inv.assert_called_once_with(str(repo), build_prompt(URL, "issue", 3), backend, repo_url=URL)
    # the backend rendered the neutral workflow into the workspace
    assert (repo / ".fake" / "agent.md").is_file()
    assert (repo / ".fake" / "research.md").is_file()
    assert json.loads((repo / COMMENTS_FILE).read_text()) == comments
    assert code == 0


def test_defaults_to_copilot_backend(tmp_path):
    repo = _clone(tmp_path)
    with (
        patch("harness.run.provision", return_value=repo),
        patch("harness.run.invoke_agent", return_value=0) as inv,
    ):
        run_item(URL, "issue", 3, "/w", ROOT, gate=_gate())
    assert inv.call_args.args[2].name == "copilot"
    assert (repo / ".github" / "agents" / "harness.md").is_file()


def test_returns_agent_exit_code(tmp_path):
    with (
        patch("harness.run.provision", return_value=_clone(tmp_path)),
        patch("harness.run.invoke_agent", return_value=5),
    ):
        assert _run() == 5


def test_provision_failure_skips_agent():
    with (
        patch("harness.run.provision", side_effect=RuntimeError("boom")),
        patch("harness.run.invoke_agent") as inv,
    ):
        assert _run() == 1
    inv.assert_not_called()
