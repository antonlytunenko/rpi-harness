"""Authorization gate: decide, before any agent starts, whether an item may run.

On a public repository anyone can open issues and comment, so a label alone is not
enough. An item runs only when:

* every ``agent-*`` label currently on it was applied by an authorized actor
  (collaborator with write/admin permission, or a login in
  ``HARNESS_TRUSTED_ACTORS``), and
* for a PR, its head lives in the same repository, unless that repository is listed
  in ``HARNESS_ALLOW_FORK_REPOS`` (``owner/repo``, comma separated).

Everything fails closed: any ``gh`` error, missing event or unparsable answer denies.

The gate runs on the host with the operator's ``gh`` login (read-only calls). The
agent never receives that login.
"""
from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass

logger = logging.getLogger(__name__)

AGENT_LABELS = ("agent-ready", "agent-research", "agent-plan", "agent-implement")
AUTHORIZED_PERMISSIONS = {"admin", "write"}
GATED_EXIT_CODE = 3

_REPO_RE = re.compile(r"^https://github\.com/([^/\s]+)/([^/\s]+?)(?:\.git)?/?$")


@dataclass(frozen=True)
class GateDecision:
    allowed: bool
    reason: str


def _deny(reason: str) -> GateDecision:
    return GateDecision(False, reason)


def repo_slug(repo_url: str) -> str | None:
    """Return ``owner/repo`` for a github.com URL, or None."""
    match = _REPO_RE.match(repo_url.strip())
    return f"{match.group(1)}/{match.group(2)}" if match else None


def _csv_env(name: str) -> set[str]:
    return {v.strip().lower() for v in os.environ.get(name, "").split(",") if v.strip()}


class Gate:
    """Authorization checks.

    GitHub's events API can lag a few seconds behind a just-applied label, so when an
    active label has no event yet the events are re-read up to *event_retries* more
    times, *event_retry_delay_s* apart, before denying. An event from an unauthorized
    actor is never retried.
    """

    def __init__(
        self,
        event_retries: int = 3,
        event_retry_delay_s: float = 2.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._event_retries = event_retries
        self._event_retry_delay_s = event_retry_delay_s
        self._sleep = sleep
        self._trusted = _csv_env("HARNESS_TRUSTED_ACTORS")
        self._fork_ok = _csv_env("HARNESS_ALLOW_FORK_REPOS")
        self._authz_cache: dict[tuple[str, str], bool] = {}

    # -- gh access (patched in tests) ------------------------------------
    def _gh(self, *args: str) -> str | None:
        result = subprocess.run(["gh", *args], capture_output=True, text=True)
        if result.returncode != 0:
            logger.debug("gh %s failed: %s", " ".join(args[:2]), result.stderr.strip())
            return None
        return result.stdout

    def _gh_lines(self, endpoint: str, jq: str) -> list[dict] | None:
        """Paginated ``gh api`` call; *jq* must emit one JSON object per line."""
        out = self._gh("api", "--paginate", endpoint, "--jq", jq)
        if out is None:
            return None
        try:
            return [json.loads(line) for line in out.splitlines() if line.strip()]
        except json.JSONDecodeError:
            return None

    # -- checks ----------------------------------------------------------
    def is_authorized_actor(self, slug: str, login: str | None) -> bool:
        if not login:
            return False
        login_l = login.lower()
        if login_l in self._trusted:
            return True
        key = (slug, login_l)
        if key not in self._authz_cache:
            out = self._gh(
                "api", f"repos/{slug}/collaborators/{login}/permission", "--jq", ".permission"
            )
            self._authz_cache[key] = (
                out is not None and out.strip() in AUTHORIZED_PERMISSIONS
            )
        return self._authz_cache[key]

    def check(self, repo_url: str, kind: str, number: int) -> GateDecision:
        slug = repo_slug(repo_url)
        if slug is None:
            return _deny(f"not a github.com repository URL: {repo_url}")

        out = self._gh("api", f"repos/{slug}/issues/{number}", "--jq", "[.labels[].name]")
        try:
            current = json.loads(out) if out is not None else None
        except json.JSONDecodeError:
            current = None
        if current is None:
            return _deny("could not read item labels")
        active = [label for label in current if label in AGENT_LABELS]
        if not active:
            return _deny("item no longer carries an agent label")

        appliers_by_label = self._label_appliers(slug, number, active)
        if appliers_by_label is None:
            return _deny("could not read label events")
        for label in active:
            appliers = appliers_by_label.get(label)
            if not appliers:
                return _deny(f"no label event found for {label}")
            if not self.is_authorized_actor(slug, appliers[-1]):
                return _deny(f"{label} was applied by unauthorized actor {appliers[-1]}")

        if kind == "pr":
            return self._check_fork(slug, number)
        return GateDecision(True, "ok")

    def _label_appliers(
        self, slug: str, number: int, active: list[str]
    ) -> dict[str, list[str]] | None:
        """Map each active label to the actors who applied it, oldest first.

        Retries while some active label has no event yet. Returns None when the
        events cannot be read at all.
        """
        for attempt in range(self._event_retries + 1):
            events = self._gh_lines(
                f"repos/{slug}/issues/{number}/events",
                '.[] | select(.event=="labeled") | {label: .label.name, actor: .actor.login}',
            )
            if events is None:
                return None
            appliers: dict[str, list[str]] = {}
            for event in events:
                appliers.setdefault(event.get("label"), []).append(event.get("actor"))
            if all(appliers.get(label) for label in active) or attempt == self._event_retries:
                return appliers
            logger.info(
                "label event for %s #%d not visible yet, retrying (%d/%d)",
                slug, number, attempt + 1, self._event_retries,
            )
            self._sleep(self._event_retry_delay_s)
        return None  # pragma: no cover (loop always returns)

    def _check_fork(self, slug: str, number: int) -> GateDecision:
        out = self._gh(
            "api", f"repos/{slug}/pulls/{number}", "--jq",
            "{head: .head.repo.full_name, base: .base.repo.full_name}",
        )
        try:
            info = json.loads(out) if out is not None else None
        except json.JSONDecodeError:
            info = None
        if not info or not info.get("base"):
            return _deny("could not read PR head/base repositories")
        head = info.get("head")
        if head and head.lower() == info["base"].lower():
            return GateDecision(True, "ok")
        if slug.lower() in self._fork_ok:
            return GateDecision(True, "fork allowed by HARNESS_ALLOW_FORK_REPOS")
        return _deny(f"PR head {head or '<deleted fork>'} is not in {slug} (fork PRs refused)")

    # -- comment filtering -----------------------------------------------
    def authorized_comments(self, repo_url: str, kind: str, number: int) -> list[dict] | None:
        """Return comments on the item written by authorized actors only.

        Covers conversation comments and, for PRs, review comments. Returns None
        when comments could not be read (callers must then not run the agent).
        """
        slug = repo_slug(repo_url)
        if slug is None:
            return None
        jq = ".[] | {id, author: .user.login, body, created_at}"
        endpoints = [f"repos/{slug}/issues/{number}/comments"]
        if kind == "pr":
            endpoints.append(f"repos/{slug}/pulls/{number}/comments")
        kept: list[dict] = []
        for endpoint in endpoints:
            comments = self._gh_lines(endpoint, jq)
            if comments is None:
                return None
            for comment in comments:
                if self.is_authorized_actor(slug, comment.get("author")):
                    comment["source"] = endpoint.rsplit("/", 1)[-1]
                    kept.append(comment)
        return sorted(kept, key=lambda c: c.get("created_at", ""))
