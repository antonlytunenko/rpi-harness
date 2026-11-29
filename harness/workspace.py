"""Workspace module: provision isolated working directories for target repos."""
from __future__ import annotations

import logging
import pathlib
import subprocess
import tempfile

logger = logging.getLogger(__name__)


def provision(work_dir: str, repo_url: str) -> pathlib.Path:
    """Clone *repo_url* into a unique subdir of *work_dir*.

    Injecting the agent workflow is the backend's job (``AgentBackend.prepare``).

    Args:
        work_dir: Base directory under which the unique subdir is created.
        repo_url: Full GitHub URL of the repository to clone.

    Returns:
        Path to the cloned repository directory.

    Raises:
        RuntimeError: When ``git clone`` exits with a non-zero status.
    """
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

    return clone_dest
