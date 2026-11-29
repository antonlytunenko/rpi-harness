"""Credentials injected into the sandbox.

Two separate credentials, because they have different jobs and blast radii:

* **repo token** (``GH_TOKEN``/``GITHUB_TOKEN``): lets the agent use ``git`` and
  ``gh`` on the repository being processed. Resolved *per repository* through a
  :class:`TokenProvider`, so the harness can poll many repositories while each
  run gets the narrowest token the provider can produce.
* **model token** (``COPILOT_GITHUB_TOKEN``): authenticates the model backend.
  It needs no repository access at all.

The user's own ``gh`` login is never read or forwarded.
"""
from __future__ import annotations

import logging
import os
from typing import Protocol

logger = logging.getLogger(__name__)

REPO_TOKEN_ENV = "HARNESS_GH_TOKEN"
MODEL_TOKEN_ENV = "HARNESS_COPILOT_TOKEN"


class TokenProvider(Protocol):
    def token_for(self, repo_url: str) -> str | None:
        """Return a token for working on *repo_url*, or None if unavailable."""


class EnvTokenProvider:
    """One static token from ``HARNESS_GH_TOKEN`` used for every repository.

    Use a fine-grained PAT limited to the monitored repositories. A provider that
    mints a short-lived token scoped to only ``repo_url`` (e.g. a GitHub App
    installation token) can replace this without touching callers.
    """

    def token_for(self, repo_url: str) -> str | None:
        return os.environ.get(REPO_TOKEN_ENV) or None


def build_agent_env(repo_url: str, provider: TokenProvider | None = None) -> dict[str, str] | None:
    """Return the credential env for one run, or None when no repo token exists."""
    repo_token = (provider or EnvTokenProvider()).token_for(repo_url)
    if not repo_token:
        return None

    model_token = os.environ.get(MODEL_TOKEN_ENV)
    if not model_token:
        logger.warning(
            "%s not set: falling back to the repo token for model auth, which gives "
            "the agent a repo-capable credential for the model backend as well",
            MODEL_TOKEN_ENV,
        )
        model_token = repo_token

    return {
        "GH_TOKEN": repo_token,
        "GITHUB_TOKEN": repo_token,
        "COPILOT_GITHUB_TOKEN": model_token,
    }
