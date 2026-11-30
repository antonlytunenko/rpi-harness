# Plan: Local Model Evaluation for the opencode + Ollama Backend

## Goal

Find a local model that runs a full issue-to-PR harness run reliably through the
opencode + Ollama backend. `qwen3-coder:30b` (current default) was not good enough in the
last real run.

## Constraints

- Host: MacBook (Mac16,7), 48 GB unified memory → ~32–36 GB usable for weights + KV cache.
- Backend: opencode in the sandbox, talking to host Ollama (`HARNESS_OLLAMA_URL`,
  `HARNESS_OLLAMA_MODEL`).
- Needs dependable multi-step tool calling over long contexts.

## Candidates

Sizes are rough Q4 estimates. Candidates come from model knowledge, not from a benchmark on
this harness, so confirm each tag exists in the Ollama library before pulling.

| Order | Model | Why | Size |
|---|---|---|---|
| 1 | `devstral-small-2` (24B) | Trained for agentic coding and tool use | ~15 GB |
| 2 | `qwen3:32b` (already installed) | Dense, steadier on multi-step plans; thinking mode | 20 GB |
| 3 | `gpt-oss:20b` | Strong tool calling, fast MoE; check opencode/Ollama support for its harmony format first | ~13 GB |
| 4 | `glm-4.7-flash` | 30B-class MoE built for agentic coding | ~19 GB |
| – | `qwen3-coder-next` (80B MoE) | Better successor, but ~46 GB; only with a low quant | ~46 GB |
| – | `gpt-oss:120b` | Does not fit | ~65 GB |

Baseline for comparison: `qwen3-coder:30b`.

## Ollama settings

- `OLLAMA_CONTEXT_LENGTH=65536` (32768 minimum; agent loops fill context fast and
  truncation looks like a "dumb model").
- `OLLAMA_FLASH_ATTENTION=1` and `OLLAMA_KV_CACHE_TYPE=q8_0` to roughly halve KV memory.
- `OLLAMA_KEEP_ALIVE` high so the model is not reloaded between steps.
- Quantization: Q4_K_M by default; try Q6/Q8 on the ~24B model if memory allows.

## Method

1. Pick one small, fixed ticket (a bounded change with a clear acceptance check) and use it
   for every model.
2. For each model run the harness with `HARNESS_OLLAMA_MODEL=<tag>`, same repo state and
   same Ollama settings.
3. Record per run: finished or not, produced a valid diff, tests/acceptance passed,
   number of steps, malformed or failed tool calls, wall time, peak memory.
4. Repeat the best two models once more to check run-to-run variance.

## Success criteria

- Completes the fixed ticket end to end without manual intervention.
- No repeated malformed tool calls.
- Fits in memory at the chosen context length without swapping.

## Outcome

Pick a default model (or a per-phase split) and update `HARNESS_OLLAMA_MODEL` default in
`harness/backends/opencode.py` and the README. Record the results table here.

## Results

Test ticket: `antonlytunenko/consumerstats` PR #2 (`issue-1/create-build-sh-file-for-be-api`,
head `76bfe1c`), `CONFLICTING` against `master`. Real conflict: add/add in
`.tickets/ticket1/PLAN.md`, `.tickets/ticket1/RESEARCH.md`, `be-api/build.sh`.
Success is judged by the PR's `mergeable` state on GitHub, not by the agent's own report.

| Model | Finished | Conflict resolved | Time | Notes |
|---|---|---|---|---|
| `qwen3-coder:30b` | claimed yes | **No** (still CONFLICTING) | – | Log said "Resolved all merge conflicts"; PR unchanged |
| `devstral-small-2` | exit 0 | **No** (still CONFLICTING, head unchanged) | ~16 min | Never ran a merge or rebase. Investigated labels and issues, then looped on `grep ... \| head -N` with N doubling to 2e18 until the run ended |

Findings:

- **Root cause of the conflict was the harness, not the model.** `provision()` cloned the
  default branch even for `--kind pr`, so agents committed and pushed directly to `master`
  of the target repo (17 agent commits), which made the PR branch conflict. Fixed in
  rpi-harness PR 29 (checks out the PR head branch; pre-push hook blocks the default
  branch). Neither run above is a fair model comparison: both started on `master`.
- `consumerstats` was cleaned up: `master` reset to `020f2bb` (old head kept on
  `backup/master-before-reset`), stray branches removed, PR #2 reset to the human commits
  and merged.
- The harness reports exit 0 even when the agent did nothing useful.
- devstral-small-2 looped on `grep ... | head -N` with N doubling; worth watching for in
  the next runs.

## Next

PR #2 is merged, so it can no longer serve as the test ticket. Pick a new small issue on a
fresh branch, run `devstral-small-2`, `qwen3:32b` and `qwen3-coder:30b` on it with the fixed
harness, and fill in the table above.
