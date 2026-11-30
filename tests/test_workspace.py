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


# --- PR branch checkout and push guard (real git against a local bare remote) ----------
import subprocess as _sp


def _git(*args, cwd=None):
    return _sp.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True)


@pytest.fixture
def remote(tmp_path):
    """A bare remote with ``master`` and a PR branch ``feat/x``."""
    seed = tmp_path / "seed"
    seed.mkdir()
    _git("init", "-q", "-b", "master", cwd=seed)
    _git("config", "user.email", "t@t", cwd=seed)
    _git("config", "user.name", "t", cwd=seed)
    (seed / "a.txt").write_text("a")
    _git("add", ".", cwd=seed)
    _git("commit", "-qm", "init", cwd=seed)
    _git("checkout", "-qb", "feat/x", cwd=seed)
    (seed / "b.txt").write_text("b")
    _git("add", ".", cwd=seed)
    _git("commit", "-qm", "feature", cwd=seed)
    bare = tmp_path / "remote.git"
    _git("clone", "-q", "--bare", str(seed), str(bare))
    _git("symbolic-ref", "HEAD", "refs/heads/master", cwd=bare)
    work = tmp_path / "work"
    work.mkdir()
    return str(bare), str(work)


def _branch(repo):
    return _git("rev-parse", "--abbrev-ref", "HEAD", cwd=repo).stdout.strip()


def test_issue_provision_stays_on_default_branch(remote):
    bare, work = remote
    repo = provision(work, bare, "issue", 1)
    assert _branch(repo) == "master"


def test_pr_provision_checks_out_the_pr_head_branch(remote):
    bare, work = remote
    with patch("harness.workspace._pr_head_branch", return_value="feat/x"):
        repo = provision(work, bare, "pr", 2)
    assert _branch(repo) == "feat/x"
    assert (repo / "b.txt").exists()


def test_pr_checkout_failure_raises(remote):
    bare, work = remote
    with patch("harness.workspace._pr_head_branch", return_value="no/such-branch"):
        with pytest.raises(RuntimeError, match="git checkout"):
            provision(work, bare, "pr", 2)


def test_pr_without_resolvable_head_branch_fails_closed(remote):
    bare, work = remote
    with patch("harness.workspace._pr_head_branch", side_effect=RuntimeError("no head")):
        with pytest.raises(RuntimeError, match="no head"):
            provision(work, bare, "pr", 2)


def test_push_guard_rejects_default_branch_but_allows_pr_branch(remote):
    bare, work = remote
    with patch("harness.workspace._pr_head_branch", return_value="feat/x"):
        repo = provision(work, bare, "pr", 2)
    _git("config", "user.email", "t@t", cwd=repo)
    _git("config", "user.name", "t", cwd=repo)

    (repo / "c.txt").write_text("c")
    _git("add", ".", cwd=repo)
    _git("commit", "-qm", "work", cwd=repo)

    ok = _sp.run(["git", "push", "origin", "HEAD:refs/heads/feat/x"], cwd=repo,
                 capture_output=True, text=True)
    assert ok.returncode == 0, ok.stderr

    bad = _sp.run(["git", "push", "origin", "HEAD:refs/heads/master"], cwd=repo,
                  capture_output=True, text=True)
    assert bad.returncode != 0
    assert "not allowed" in bad.stderr
    # the remote master was not moved
    assert _git("rev-parse", "master", cwd=bare).stdout.strip() != \
        _git("rev-parse", "HEAD", cwd=repo).stdout.strip()
