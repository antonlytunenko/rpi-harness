# Plan: Agent Abstraction, Sandboxing and Remote-Ready Execution

## Goals

1. **Safety** — wherever the harness runs, the agent can only modify the target
   repository workspace. The boundary is enforced *outside* the agent (container),
   never by the agent's own permission flags.
2. **User input only via workflow steps** — GitHub issues, labels and comments from
   authorized actors. No other input channel reaches the agent.
3. **Remote-capable** — start with local Docker, then move to a central runner
   (VPS / Fly.io / ECS) and optionally an Actions trigger without a rewrite.
4. **Agent-agnostic** — Copilot is one backend among several.

## Decisions (from discussion)

- Repos may be **public or private** → design for the public (stricter) case.
- Model auth for remote is **undecided** → the credential is an injected secret behind a
  seam; each backend declares the env vars it needs. Local phase uses Copilot.
- Trigger is a **central runner/watcher** (polling) for now. Actions trigger is a later,
  optional stage.
- Start **local Docker only**.

## Architecture

```
Trigger  →  Dispatcher  →  Sandbox  →  AgentBackend
(poller)    (gate: actor,   (container,  (copilot, later
             repo, phase)    scoped       claude/codex/…)
                             token)
```

Seams that must be kept so later stages are incremental:

1. **One-shot core**: `harness run` handles exactly one item and exits. The poller only
   calls it.
2. **Sandbox is an interface**: `DockerSandbox` first. Running on the host is never the
   default; a remote host that is itself isolated may opt in via an explicit attestation
   (e.g. `HARNESS_ISOLATED=1` set by the image).
3. **Secrets via env injection only**; nothing mounted from the host (no `~/.config/gh`,
   no `~/.ssh`).
4. **Config over arguments**: repos, backend, token source and policy live in a config file.

## Staged evolution

| Stage | Change | Unchanged |
|---|---|---|
| 1. Local Docker | poller on laptop → `harness run` → container | — |
| 2. Central runner | same poller in a VPS/Fly/ECS; secrets from a secret store | image, CLI, gate, backends |
| 3. Actions trigger (optional) | workflow calls the same `harness run` | everything above |
| 4. More backends / ACP / SDK | new `AgentBackend` classes | everything else |

Stage 2 caveat: never mount the Docker socket into the poller container. Run the poller
on the VM directly, or use rootless Podman.

## Execution order (revised)

Phase 4 (Docker sandbox) is executed **before** Phase 2 and 3: the agent currently runs
with `--allow-all-tools` on the host, which is the largest risk. Order: 1 → 4 → 2 → 3 → 5 → 6.

## Status

- Phase 1: done.
- Phase 4: 4.1 (Dockerfile, built), 4.2 (`harness/sandbox.py`), 4.3 (egress allowlist) and
  4.5 (sandbox is the default; host only via `HARNESS_ALLOW_HOST=1`) implemented.
  - 4.3: agent runs on a Docker `--internal` network; its only route out is a
    hardened proxy sidecar (`harness/egress_proxy.py`, CONNECT :443 to allowlisted
    hostnames only). If the proxy cannot start the agent is not run. DENY lines are logged
    as warnings. Verified live: git to github.com works; example.com gets 403; direct
    IP/DNS bypass fails; Copilot CLI honors the proxy (reached api.github.com).
  - 4.4 v1 done: `harness/tokens.py` (per-repo `TokenProvider`, separate repo and model
    tokens); run refused without a repo token (no fallback to the user's `gh` login). Copilot rejects classic `ghp_` PATs: a fine-grained PAT is
    required. No token minting or branch-protection docs yet.
- Phase 2: 2.1–2.3 done (`harness/gate.py`, wired into `run_item`). Every `agent-*` label on
  an item must have been applied (latest event) by a collaborator with write/admin, or a
  login in `HARNESS_TRUSTED_ACTORS`; fork PRs refused unless the repo is in
  `HARNESS_ALLOW_FORK_REPOS`; all failures deny. Comments by unauthorized authors are
  filtered into `.git/harness-authorized-comments.json` and the prompt tells the agent to
  treat only those as user input. Exit code 3 = gated. Checked read-only against the real
  API. 2.4 (bot identity, replacing the 🚀 marker) not started.
  - Limits: comment filtering is instruction-level (the container token can still read all
    comments); an issue body written by a stranger is trusted once an authorized person
    labels it; the gate uses the operator's `gh` login on the host.
- Phase 3: done (branch `feat/agent-backend-decoupling`).
  - 3.1: `harness/backends/` (`AgentBackend`: `command`, `host_command`,
    `credential_env`, `model_token_env`, `allowed_hosts`, `image`, `render`/`prepare`),
    `CopilotBackend`, registry, `--agent` on `main.py` and `python -m harness run`.
    Runner, tokens and sandbox host list no longer name Copilot; GitHub hosts are the
    only sandbox default and the backend adds its own.
  - 3.2: neutral workflow in `workflows/` (`harness.md`, `phases/`, `rules/`; neutral
    tools `search/read/edit/shell/repo`, `scope` globs), loaded by `harness/workflow.py`.
    `CopilotBackend.render` reproduces the previous `.github/` layout byte for byte
    (checked against the committed files before they were deleted, including the
    `model: claude-sonnet-4-5` pin, now an optional neutral `model` hint). The committed
    `.github/{agents,prompts,instructions}` files are removed: they are rendered into each
    clone (`python -m harness render --out DIR [--check]` still writes/checks them).
    `workspace.provision` only clones; `run_item` calls `backend.prepare`.
  - A test-only `FakeBackend` proves a second agent works through the same path.
  - 6.2 done: `ClaudeBackend` (`claude -p … --agent harness --permission-mode
    bypassPermissions`; `.claude/agents/harness.md` with the scoped rules appended, plus
    `.claude/commands/<phase>.md`). One image per backend: `python -m harness build-image
    --agent <name>` (Dockerfile `AGENT_NPM_PACKAGE` arg). Claude needs its own credential
    (`HARNESS_CLAUDE_TOKEN`: `sk-ant-oat…` OAuth token or API key; the repo token is never
    reused), sandbox egress is `api.anthropic.com` only with telemetry/updater disabled.
    Interface changes the second backend forced: `npm_package`, `extra_env`,
    `model_token_falls_back_to_repo_token`, and `MissingCredentialError`.
  - Verified live for Claude (dummy key, no real model call): CLI runs in the sandbox,
    honors the proxy, contacts only api.anthropic.com, and `--agent harness` resolves the
    rendered agent file (a bogus name lists `harness` among available agents).
  - Not done: a real Claude run with a valid credential; Copilot's command still does not
    pass `--agent harness` (the CLI supports it, but changing it is untested); README.
- Real runs: a Copilot run after the refactor (issue to PR with `RESEARCH.md`) worked.
  Findings fixed: the gate now re-reads label events (3 retries, 2s apart) while an active
  label has no event yet, because GitHub's events API lags a few seconds behind a fresh
  label (never retried for an unauthorized actor); the image now installs `gh` from
  GitHub's apt repository (2.106 instead of Debian's 2.23, which lacked
  `closingIssuesReferences` and failed `gh pr edit` on Projects-classic; the latter is
  not re-verified live). Claude has no real run yet (needs `HARNESS_CLAUDE_TOKEN`).
- Claude real run: worked end to end (issue to draft PR with `RESEARCH.md`; egress only
  api.anthropic.com + GitHub). Findings fixed: commits now use an identity set by the
  harness (`HARNESS_GIT_NAME`/`HARNESS_GIT_EMAIL`, default `rpi-harness`; the agent had
  invented `harness@example.com`), and the image configures git to authenticate to
  github.com through `gh auth git-credential` (reads the per-run `GH_TOKEN`; other hosts get
  no credentials). Verified inside both images. Copilot after these two changes not re-run.
- opencode + Ollama backend (`--agent opencode`, `harness/backends/opencode.py`): a keyless,
  fully local model. New interface bit: `needs_model_token = False` (only the repo token is
  required). Provider config is passed as `OPENCODE_CONFIG_CONTENT` (not written to the
  workspace, so a repo's own `opencode.json` cannot redirect the model). Egress: one extra
  proxy rule `host.docker.internal:11434`; the proxy now accepts `host:port` rules and forwards
  plain `http://` requests only to explicit non-443 rules (TLS hosts stay CONNECT-only).
  Env: `HARNESS_OLLAMA_URL`, `HARNESS_OLLAMA_MODEL` (default `qwen3-coder:30b`),
  `HARNESS_ADD_HOST_GATEWAY=1` on native Linux only (Docker/Rancher Desktop resolve
  `host.docker.internal` themselves; forcing `host-gateway` there pointed at the VM).
  Verified live (Rancher Desktop): opencode in the sandbox wrote a file via host Ollama; the
  only allowed egress was Ollama; `harness` agent resolves. Not verified: a full
  issue-to-PR run with a local model, Linux. Ollama needs a bigger context than its 4k default
  (`OLLAMA_CONTEXT_LENGTH=32768`). opencode still tries `registry.npmjs.org` (denied, harmless).
- Unverified: a full Copilot run with a real token (hosts beyond api.github.com, e.g.
  `*.githubcopilot.com`, are allowlisted but untested). Target-repo dependency installs
  (npm/pip registries) are blocked by default; add hosts via `SandboxConfig.allowed_hosts`.

---

## Phase 1: One-shot core

### Step 1.1 — Extract `run_item` into `harness/run.py`

**Input**: `main.py` loop body provisions a workspace and calls `invoke_agent` inline.

**Output**:
- New `harness/run.py` with `run_item(repo_url, kind, number, work_dir, harness_root) -> int`:
  builds the prompt, provisions the workspace, invokes the agent, returns the exit code
  (non-zero when provisioning fails).
- `main.py` loop calls `run_item` instead of inlining the logic. Behaviour unchanged.

**Dependency**: None
**Verification**: `pytest tests/test_run.py tests/test_main.py` passes; `main.py` no longer
imports `provision` or `invoke_agent`.

### Step 1.2 — `harness run` CLI

**Input**: Step 1.1.

**Output**: `python -m harness run --repo URL --kind {issue,pr} --number N --work-dir DIR`
runs a single item and exits with its code. `main.py` stays the polling entry-point.

**Dependency**: 1.1
**Verification**: running the CLI with `invoke_agent` patched calls it once and exits.

---

## Phase 2: Authorization gate

### Step 2.1 — Actor allowlist

**Output**: `harness/gate.py` with `is_authorized_actor(repo_url, login) -> bool`, backed by
`gh api repos/{o}/{r}/collaborators/{login}/permission` (write or admin only).

### Step 2.2 — Gate the label applier and comment authors

**Output**: before any agent starts, the dispatcher verifies the actor who applied the
current phase label (issue/PR events API) and drops comments by unauthorized authors from
the input the agent sees. Unauthorized → skip with a log line, never invoke the agent.

### Step 2.3 — Refuse fork PRs by default

**Output**: PRs whose head repo differs from the base repo are skipped unless the repo is
explicitly opted in via config.

### Step 2.4 — Bot identity (replace the 🚀 marker)

**Output**: agent comments are identified by the bot login, not by an emoji in the body.
Update `.github/agents/harness.md` Comment Detection accordingly.

**Verification (phase)**: tests for authorized, unauthorized, fork, and missing-permission
(`gh` failure → deny) paths.

---

## Phase 3: Backend interface

### Step 3.1 — `AgentBackend` base and `CopilotBackend`

**Output**: `harness/backends/base.py` (`name`, `required_env`, `prepare(workspace)`,
`command(prompt) -> list[str]`) and `harness/backends/copilot.py` holding today's
`gh copilot -- -p … --allow-all-tools` command. `runner.py` dispatches via the registry.
`--agent` flag, default `copilot`.

### Step 3.2 — Neutral workflow definition

**Output**: move agent/prompt/instruction content into `workflows/`; `CopilotBackend.prepare`
renders it to the current `.github/{agents,prompts,instructions}` layout (byte-identical to
today's files). `workspace.provision` calls `backend.prepare` instead of hardcoding
`.github/`.

**Verification (phase)**: existing runner/workspace tests updated; a render test compares
output to the current files.

---

## Phase 4: Docker sandbox

### Step 4.1 — Image

**Output**: `Dockerfile` with `git`, `gh`, the Copilot CLI and the harness; non-root user.

### Step 4.2 — `DockerSandbox`

**Output**: `harness/sandbox.py` runs the backend command in an ephemeral container:
workspace-only read-write mount, read-only rootfs, no privileged mode, CPU/memory/time
limits, env-only secrets (scoped GitHub token + the backend's `required_env`), no host
mounts.

### Step 4.3 — Egress allowlist

**Output**: network restricted to `api.github.com`, `github.com` and the backend's provider
host (declared by the backend), via an internal Docker network plus an allowlisting proxy.

### Step 4.4 — Credentials (revised: multi-repo, no single-repo token requirement)

The harness polls many repositories, so a single-repo token is not the model. Two
credentials with different jobs:

- **Repo token** (`GH_TOKEN`/`GITHUB_TOKEN`) resolved per run through a `TokenProvider`
  (`harness/tokens.py`).
  - v1 (done): `EnvTokenProvider`, one fine-grained PAT (`HARNESS_GH_TOKEN`) covering the
    monitored repositories. Blast radius = those repos, not the whole account.
  - v2 (later): a GitHub App installed on the monitored repos; the harness mints a
    short-lived installation token restricted to *only the repo being processed* with
    minimal permissions. The App private key stays on the host and never enters the
    container. Plugs in as another `TokenProvider`; no caller changes.
- **Model token** (`COPILOT_GITHUB_TOKEN`, from `HARNESS_COPILOT_TOKEN`): needs no repo
  access (target: a fine-grained PAT with only the Copilot Requests permission). Falls
  back to the repo token with a warning. Note: App installation tokens cannot
  authenticate Copilot, which is why the two are separate. *Unverified*: that a
  Copilot-only PAT works while repo access comes from the other token.
- The user's own `gh` login is never read or forwarded.
- Branch protection on default branches remains the server-side backstop (document it).
- Host-side polling currently uses the user's `gh` login; give it its own read-only token
  before running remotely.

### Step 4.5 — Sandbox is mandatory

**Output**: no code path runs the agent on the host except an explicit, loudly logged dev
override and the `HARNESS_ISOLATED=1` attestation.

**Verification (phase)**: unit tests assert the exact `docker run` argv (mounts, flags,
env). Manual check: from inside the container, reading `~` of the host and writing outside
the workspace both fail; a request to a non-allowlisted host fails.

---

## Phase 5: Config file

### Step 5.1 — `harness.toml`

**Output**: repos (with per-repo options such as fork opt-in), backend, token source,
resource limits, allowlisted actors. `repositories.txt` remains supported as a fallback.

---

## Phase 6: Docs and second backend

### Step 6.1 — Update README (state file and labels are stale).
### Step 6.2 — Add an API-key backend (e.g. Claude) to validate the interface; adjust the
interface where it turns out to be wrong.

---

## Out of scope (for now)

- Actions trigger, ACP/SDK backends, remote deployment (Stage 2+ are deployment work once
  Phases 1–5 exist).
- Defending against malicious content in the target repo itself beyond the sandbox, scoped
  token and branch protection.

## Notes

- Pre-existing uncommitted changes to `harness/scanner.py` / `main.py` (per-label
  `find_labeled_items(repo, kind, labels)`) currently break 3 tests; reconcile them
  separately from this plan.
