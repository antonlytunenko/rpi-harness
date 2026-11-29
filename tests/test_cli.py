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

    run_item.assert_called_once_with(
        "https://github.com/o/r", "pr", 9, str(work), HARNESS_ROOT
    )
    assert code == 3
    assert work.is_dir()


def test_invalid_kind_is_rejected(tmp_path):
    with pytest.raises(SystemExit):
        main(["run", "--repo", "u", "--kind", "branch", "--number", "1",
              "--work-dir", str(tmp_path)])


def test_missing_command_is_rejected():
    with pytest.raises(SystemExit):
        main([])
