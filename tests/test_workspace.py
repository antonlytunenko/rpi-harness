"""Tests for harness.workspace: provisioning is a plain clone; the backend adds the workflow."""
import pathlib
from unittest.mock import MagicMock, patch

import pytest

from harness.workspace import provision


def _mock_clone_success(cmd, **kwargs):
    m = MagicMock()
    m.returncode = 0
    m.stderr = ""
    # Actually create the destination directory so copytree works
    dest = pathlib.Path(cmd[-1])
    dest.mkdir(parents=True, exist_ok=True)
    return m


def _mock_clone_failure(cmd, **kwargs):
    m = MagicMock()
    m.returncode = 1
    m.stderr = "fatal: repository not found"
    return m


def test_provision_creates_subdirectory(tmp_path):
    work_dir = tmp_path / "work"
    work_dir.mkdir()

    with patch("harness.workspace.subprocess.run", side_effect=_mock_clone_success):
        clone_path = provision(str(work_dir), "https://github.com/owner/repo")

    assert clone_path.exists()
    assert clone_path.is_dir()
    assert str(work_dir) in str(clone_path)


def test_provision_raises_on_clone_failure(tmp_path):
    work_dir = tmp_path / "work"
    work_dir.mkdir()

    with patch("harness.workspace.subprocess.run", side_effect=_mock_clone_failure):
        with pytest.raises(RuntimeError, match="git clone failed"):
            provision(str(work_dir), "https://github.com/owner/repo")
