# Research: Issue #19 — Does the README accurately describe how to start the harness?

## Problem Analysis

Smoke-test, research only. The README was compared against `main.py` and `harness/*.py`.
Flags are accurate; the state-file/dedup description and the agent-invocation description are stale; the label workflow is under-documented.

### Accurate
- Flags `--work-dir` (required), `--repos-file` (default `repositories.txt`), `--interval` (int, default 300) match `main.py`.
- `repositories.txt` format (one URL per line, `#` comments, blanks ignored) matches `scanner.read_repo_urls`.
- Prerequisites (Python >=3.11, `gh`, `git`) match `pyproject.toml`.
- `pip install -e .` works (no runtime dependencies).

### Inaccurate / stale
1. **State file (README "How it works" step 3)**: README says items are deduplicated via `<work-dir>/.harness_state.json`. `main.py` no longer imports or uses `harness.dedup` (removed after ticket 17). No state file is written; every labelled item is re-processed every poll cycle. `harness/dedup.py` and `scanner.fetch_updated_at` are dead code, still tested.
2. **Agent invocation (README intro, step 5, layout)**: README says `gh copilot suggest`. `runner.invoke_agent` runs `gh copilot -- -p <prompt> --allow-all-tools` (its docstring is also stale).
3. **Labels**: README says it scans for `agent-research`, `agent-plan`, `agent-implement`. `main.py` also scans **issues** for `agent-ready` (`ISSUE_LABELS`) and PRs for the three phase labels. `agent-ready` is undocumented.
4. **"Dry-run style one-shot" example**: no one-shot/dry-run mode exists; the example uses `--interval 999999` and Ctrl-C. The first cycle *does* invoke the agent with `--allow-all-tools`, so it is not a dry run.
5. **Project layout**: omits `.github/` (agents/instructions/prompts), which `workspace.provision` copies into each clone, and `.tickets/`. `dedup.py` is listed as active.
6. **Workspace**: clones are created via `tempfile.mkdtemp(dir=work_dir)` and never cleaned up (they accumulate in `--work-dir`). Not documented.
7. **Prompt**: the agent receives only `Run harness for <kind> #<n> in repository <url>`; the phase is detected by the agent from PR labels, not by the harness. Not documented.

## Affected Files
- `README.md` — stale sections above (intro, How it works 3/5, Usage examples, layout).
- `main.py` — source of truth for flags, labels, loop (no dedup).
- `harness/runner.py` — actual copilot invocation (docstring stale).
- `harness/scanner.py` — `find_labeled_items`; `fetch_updated_at` unused.
- `harness/dedup.py` — unused by `main.py`.
- `harness/workspace.py` — clone + `.github/` injection, no cleanup.

## Technical Constraints
- Python >=3.11, no runtime deps; pytest for tests.
- No code changes expected by the issue; any follow-up would be README-only.

## Open Questions
1. Should the README drop the dedup/state-file claims, or should dedup be restored? (Ticket 17 suggests it was deliberately removed.)
2. Should dead code (`dedup.py`, `fetch_updated_at`) be removed or kept?
3. Should a real one-shot/`--once` mode be added, or just remove the pseudo dry-run example?
4. Should workspace cleanup be documented or implemented?
