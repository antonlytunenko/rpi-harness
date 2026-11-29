# Research: Issue #23 — modules to change to add a third agent backend

## Problem Analysis

The issue asks (research only, no code) which modules in `harness/` would need to change to add a third agent backend (call it `foo`). Backend-specific knowledge is concentrated behind the `AgentBackend` ABC (`harness/backends/base.py`), which answers: how the agent is started (`command`, `host_command`), which credential it needs and how it is passed (`model_token_env`, `credential_env`, `model_token_falls_back_to_repo_token`), which extra hosts the sandbox may reach (`allowed_hosts`), non-secret env (`extra_env`), which image/npm package (`image`, `npm_package`), and how the neutral workflow is laid out in the workspace (`render`).

Conclusion: adding a backend requires **one new module and one registry line**. Everything else consumes the backend through the ABC and needs no change.

## Affected Files

Must change:
- `harness/backends/foo.py` (new) — subclass `AgentBackend`; set `name`, `model_token_env`, `npm_package`, and optionally `image`, `allowed_hosts`, `extra_env`, `model_token_falls_back_to_repo_token`; implement `command`, `credential_env`, `render` (and `host_command` if the dev override differs). Needs its own tool-name map from the neutral vocabulary (`search`, `read`, `edit`, `shell`, `repo`) — see `_TOOL_MAP` in `copilot.py` / `claude.py`.
- `harness/backends/__init__.py` — import the class and add it to the `BACKENDS` dict. This also feeds the `--agent` choices in the CLI (`choices=sorted(BACKENDS)`) and the `ValueError` message in `get_backend`, so no CLI edit is needed.

Optional / non-code-path:
- `harness/backends/_yaml.py` — shared `frontmatter` helper; only changes if the new agent needs a format it cannot produce (e.g. TOML/JSON).
- `tests/test_backends.py` (+ possibly `tests/test_tokens.py`, `tests/test_cli.py`) — tests for the new backend's command, credentials, render output and registry presence (existing pattern for Claude).
- `README.md` — still describes `gh copilot suggest` and `runner.py` that way; stale for the backend design.
- `Dockerfile` — `CMD ["copilot", "--help"]` is only a default; build arg `AGENT_NPM_PACKAGE` already parametrises the CLI install. Edits needed only if the new CLI is not installable via npm (then `image.build_argv` and the Dockerfile need generalising).

Verified backend-agnostic (no change needed):
- `harness/runner.py` — uses `backend.image`, `allowed_hosts`, `command/host_command`; `HARNESS_IMAGE` override.
- `harness/tokens.py` — reads `model_token_env`, `extra_env`, `credential_env`, fallback flag.
- `harness/sandbox.py`, `harness/egress_proxy.py` — take `allowed_hosts` via `SandboxConfig`; `GITHUB_HOSTS` is the shared base.
- `harness/run.py`, `harness/__main__.py` (`run`, `render`, `build-image`), `harness/image.py` — operate on `AgentBackend`.
- `harness/workflow.py`, `gate.py`, `scanner.py`, `dedup.py`, `workspace.py` — no backend references.
- `workflows/` — neutral definitions, rendered per backend.

## Technical Constraints

- Python package (`pyproject.toml`/`uv.lock`); tests run with `pytest`.
- Patterns: class attributes for static config; `render()` returns `{relative path: content}`; `prepare()` never overwrites files the target repo already has.
- The neutral tool vocabulary is fixed (`search`, `read`, `edit`, `shell`, `repo`); a tool map must cover all five (unknown names raise `KeyError`).
- Security: `model_token_falls_back_to_repo_token` must stay `False` unless the provider authenticates with GitHub tokens. `allowed_hosts` must list every provider host the CLI needs (egress is allow-list proxied); disable telemetry via `extra_env` to keep egress minimal.
- Each backend has its own image tag, built with `python -m harness build-image --agent <name>`.

## Open Questions

1. Is the third backend's CLI distributed via npm? If not, `Dockerfile`/`image.build_argv` need generalising (currently hard-wired to `npm install -g`).
2. Which provider hosts and credential type will it use (determines `allowed_hosts`, `credential_env`, fallback flag)?
3. Should README/docs be updated when adding a backend (currently stale)?

## Run-environment notes

The `closingIssuesReferences` guard command is unsupported by the installed `gh`; the guard was verified with `gh pr list` (no open PRs). `gh pr edit` fails on the Projects-classic GraphQL deprecation, so the `agent-research` label was applied through the REST API.
