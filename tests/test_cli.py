"""Tests for the one-shot ``python -m harness run`` CLI."""
from __future__ import annotations

from unittest.mock import patch

import pytest

from harness.__main__ import HARNESS_ROOT, main


def test_run_invokes_run_item_once_and_returns_its_code(tmp_path):
    work = tmp_path / "w"
    with patch("harness.__main__.run_item", return_value=3) as run_item:
        code = main(
            ["run", "--repo", "https://github.com/o/r", "--kind", "pr",
             "--number", "9", "--work-dir", str(work)]
        )

    args, kwargs = run_item.call_args
    assert args == ("https://github.com/o/r", "pr", 9, str(work), HARNESS_ROOT)
    assert kwargs["backend"].name == "copilot"
    assert code == 3
    assert work.is_dir()


def test_invalid_kind_is_rejected(tmp_path):
    with pytest.raises(SystemExit):
        main(["run", "--repo", "u", "--kind", "branch", "--number", "1",
              "--work-dir", str(tmp_path)])


def test_missing_command_is_rejected():
    with pytest.raises(SystemExit):
        main([])


def test_unknown_agent_is_rejected(tmp_path):
    with pytest.raises(SystemExit):
        main(["run", "--repo", "u", "--kind", "pr", "--number", "1",
              "--work-dir", str(tmp_path), "--agent", "nope"])


def test_render_check_detects_drift_and_render_fixes_it(tmp_path, capsys):
    assert main(["render", "--check", "--out", str(tmp_path)]) == 1
    assert "out of date: .github/agents/harness.md" in capsys.readouterr().err
    assert main(["render", "--out", str(tmp_path)]) == 0
    assert main(["render", "--check", "--out", str(tmp_path)]) == 0


def test_build_image_command_uses_the_chosen_backend():
    with patch("harness.__main__.build_image", return_value=0) as build:
        assert main(["build-image", "--agent", "claude"]) == 0
    backend, context = build.call_args.args
    assert backend.name == "claude" and context == HARNESS_ROOT


def test_run_accepts_claude_agent(tmp_path):
    with patch("harness.__main__.run_item", return_value=0) as run_item:
        main(["run", "--repo", "u", "--kind", "pr", "--number", "1",
              "--work-dir", str(tmp_path), "--agent", "claude"])
    assert run_item.call_args.kwargs["backend"].name == "claude"
