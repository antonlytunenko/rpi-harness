"""Workspace module: provision isolated working directories for target repos."""
from __future__ import annotations

import logging
import pathlib
import shlex
import subprocess
import tempfile

from harness.gate import repo_slug

logger = logging.getLogger(__name__)

# Branches that are protected even when the default branch cannot be determined.
_FALLBACK_PROTECTED = ("main", "master")


def _pr_head_branch(repo_url: str, number: int) -> str:
    """Return the head branch name of PR *number* (host ``gh`` login, read-only)."""
    slug = repo_slug(repo_url)
    if slug is None:
        raise RuntimeError(f"cannot derive owner/repo from {repo_url}")
    result = subprocess.run(
        ["gh", "pr", "view", str(number), "--repo", slug, "--json", "headRefName",
         "--jq", ".headRefName"],
        capture_output=True,
        text=True,
    )
    branch = result.stdout.strip() if result.returncode == 0 else ""
    if not branch:
        raise RuntimeError(f"could not read the head branch of PR #{number} in {slug}")
    return branch


def _default_branch(clone_dest: pathlib.Path) -> str | None:
    result = subprocess.run(
        ["git", "-C", str(clone_dest), "symbolic-ref", "--short", "refs/remotes/origin/HEAD"],
        capture_output=True,
        text=True,
    )
    out = result.stdout if isinstance(result.stdout, str) else ""
    if result.returncode != 0 or not out.strip():
        return None
    return out.strip().removeprefix("origin/")


def _install_push_guard(clone_dest: pathlib.Path) -> None:
    """Refuse ``git push`` to the default branch from inside the workspace.

    Agent work must land on a feature/PR branch and reach the default branch only through
    a reviewed merge. This hook is a guard against accidents (the agent cannot be assumed
    to be adversarial here); the hard boundary is the scope of the repo token.
    """
    default = _default_branch(clone_dest)
    protected = {default} if default else set(_FALLBACK_PROTECTED)
    patterns = "|".join(shlex.quote(f"refs/heads/{b}") for b in sorted(protected))
    hook = (
        "#!/bin/sh\n"
        "# Installed by rpi-harness: never push the default branch directly.\n"
        "while read local_ref local_sha remote_ref remote_sha; do\n"
        '  case "$remote_ref" in\n'
        f"    {patterns})\n"
        '      echo "harness: pushing to $remote_ref is not allowed; use a PR branch" >&2\n'
        "      exit 1;;\n"
        "  esac\n"
        "done\n"
        "exit 0\n"
    )
    hooks_dir = clone_dest / ".git" / "hooks"
    hooks_dir.mkdir(parents=True, exist_ok=True)
    path = hooks_dir / "pre-push"
    path.write_text(hook)
    path.chmod(0o755)


def provision(
    work_dir: str, repo_url: str, kind: str = "issue", number: int | None = None
) -> pathlib.Path:
    """Clone *repo_url* into a unique subdir of *work_dir*.

    For ``kind == "pr"`` the PR's head branch is checked out, so the agent works on (and
    pushes to) the PR branch instead of the default branch. A push guard that refuses
    pushes to the default branch is always installed.

    Injecting the agent workflow is the backend's job (``AgentBackend.prepare``).

    Args:
        work_dir: Base directory under which the unique subdir is created.
        repo_url: Full GitHub URL of the repository to clone.
        kind: ``"issue"`` or ``"pr"``.
        number: Issue or PR number (needed to find the PR head branch).

    Returns:
        Path to the cloned repository directory.

    Raises:
        RuntimeError: When the clone or the PR branch checkout fails.
    """
    branch = _pr_head_branch(repo_url, number) if kind == "pr" and number is not None else None

    unique_dir = pathlib.Path(tempfile.mkdtemp(dir=work_dir))
    clone_dest = unique_dir / "repo"

    result = subprocess.run(
        ["git", "clone", repo_url, str(clone_dest)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        logger.error("git clone failed for %s: %s", repo_url, result.stderr)
        raise RuntimeError(f"git clone failed for {repo_url}: {result.stderr}")

    if branch:
        checkout = subprocess.run(
            ["git", "-C", str(clone_dest), "checkout", branch],
            capture_output=True,
            text=True,
        )
        if checkout.returncode != 0:
            logger.error("checkout of %s failed for %s: %s", branch, repo_url, checkout.stderr)
            raise RuntimeError(f"git checkout {branch} failed for {repo_url}: {checkout.stderr}")

    _install_push_guard(clone_dest)
    return clone_dest
