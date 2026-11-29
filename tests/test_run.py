"""Tests for harness.run (one-shot core)."""
from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

from harness.gate import GATED_EXIT_CODE, GateDecision
from harness.run import COMMENTS_FILE, build_prompt, run_item

URL = "https://github.com/o/r"


def _gate(allowed=True, comments=None):
    gate = MagicMock()
    gate.check.return_value = GateDecision(allowed, "ok" if allowed else "nope")
    gate.authorized_comments.return_value = [] if comments is None and allowed else comments
    return gate


def _clone(tmp_path):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    return repo


def test_build_prompt_names_item_and_comments_file():
    prompt = build_prompt(URL, "pr", 7)
    assert prompt.startswith(f"Run harness for pr #7 in repository {URL}")
    assert COMMENTS_FILE in prompt


def test_gated_item_never_provisions_or_runs_agent():
    with (
        patch("harness.run.provision") as prov,
        patch("harness.run.invoke_agent") as inv,
    ):
        code = run_item(URL, "issue", 3, "/w", "/h", gate=_gate(allowed=False))
    assert code == GATED_EXIT_CODE
    prov.assert_not_called()
    inv.assert_not_called()


def test_unreadable_comments_deny():
    gate = _gate()
    gate.authorized_comments.return_value = None
    with patch("harness.run.provision") as prov, patch("harness.run.invoke_agent") as inv:
        assert run_item(URL, "issue", 3, "/w", "/h", gate=gate) == GATED_EXIT_CODE
    prov.assert_not_called()
    inv.assert_not_called()


def test_provisions_writes_authorized_comments_then_invokes_agent(tmp_path):
    repo = _clone(tmp_path)
    comments = [{"id": 1, "author": "me", "body": "go", "created_at": "t"}]
    with (
        patch("harness.run.provision", return_value=repo) as prov,
        patch("harness.run.invoke_agent", return_value=0) as inv,
    ):
        code = run_item(URL, "issue", 3, "/w", "/h", gate=_gate(comments=comments))

    prov.assert_called_once_with("/w", URL, "/h")
    inv.assert_called_once_with(str(repo), build_prompt(URL, "issue", 3), repo_url=URL)
    assert json.loads((repo / COMMENTS_FILE).read_text()) == comments
    assert code == 0


def test_returns_agent_exit_code(tmp_path):
    with (
        patch("harness.run.provision", return_value=_clone(tmp_path)),
        patch("harness.run.invoke_agent", return_value=5),
    ):
        assert run_item("u", "pr", 1, "/w", "/h", gate=_gate()) == 5


def test_provision_failure_skips_agent():
    with (
        patch("harness.run.provision", side_effect=RuntimeError("boom")),
        patch("harness.run.invoke_agent") as inv,
    ):
        assert run_item("u", "pr", 1, "/w", "/h", gate=_gate()) == 1
    inv.assert_not_called()
