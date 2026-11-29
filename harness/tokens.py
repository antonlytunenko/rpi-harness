"""Credentials injected into the sandbox.

Two separate credentials, because they have different jobs and blast radii:

* **repo token** (``GH_TOKEN``/``GITHUB_TOKEN``): lets the agent use ``git`` and
  ``gh`` on the repository being processed. Resolved *per repository* through a
  :class:`TokenProvider`, so the harness can poll many repositories while each
  run gets the narrowest token the provider can produce.
* **model token**: authenticates the agent backend. It needs no repository access at
  all. Which host variable holds it and how it reaches the container is the backend's
  business (``AgentBackend.model_token_env`` / ``credential_env``).

The user's own ``gh`` login is never read or forwarded.
"""
from __future__ import annotations

import logging
import os
from typing import Protocol

from harness.backends.base import AgentBackend

logger = logging.getLogger(__name__)

REPO_TOKEN_ENV = "HARNESS_GH_TOKEN"


class MissingCredentialError(RuntimeError):
    """A credential needed for the run is not available."""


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


def build_agent_env(
    repo_url: str, backend: AgentBackend, provider: TokenProvider | None = None
) -> dict[str, str]:
    """Return the container environment for one run.

    Raises:
        MissingCredentialError: no repo token, or no model token and the backend does
            not allow reusing the repo token for model authentication.
    """
    repo_token = (provider or EnvTokenProvider()).token_for(repo_url)
    if not repo_token:
        raise MissingCredentialError(
            f"no repo token available for {repo_url} (set {REPO_TOKEN_ENV})"
        )

    if not backend.needs_model_token:
        return {**backend.extra_env, "GH_TOKEN": repo_token, "GITHUB_TOKEN": repo_token}

    model_token = os.environ.get(backend.model_token_env)
    if not model_token:
        if not backend.model_token_falls_back_to_repo_token:
            raise MissingCredentialError(
                f"{backend.model_token_env} is not set "
                f"(the {backend.name} backend needs its own model credential)"
            )
        logger.warning(
            "%s not set: falling back to the repo token for model auth, which gives "
            "the agent a repo-capable credential for the model backend as well",
            backend.model_token_env,
        )
        model_token = repo_token

    return {
        **backend.extra_env,
        "GH_TOKEN": repo_token,
        "GITHUB_TOKEN": repo_token,
        **backend.credential_env(model_token),
    }
