# Plan: Tests report attached as implementation comment (Issue #31)

Grounded in `RESEARCH.md` and PR #32 comments by `antonlytunenko` on 2026-11-30.

## Assumptions (open questions 7 and 8 are unresolved)

- Q7: `workflows/harness.md` duplicates the Implement phase (RESEARCH.md: Affected Files, Technical Constraints), so it is updated together with `workflows/phases/implement.md` to keep them in sync. Human to confirm or object in a PR comment.
- Q8: The new spec is `.specs/harness-spec-002.md`, following the existing numbering. Human to confirm or object.

## Phases

1. Phase prompt update
2. Orchestrator prompt update
3. New spec
4. Tests and verification

## Steps

### Phase 1 — Phase prompt update

**1.1** Edit `workflows/phases/implement.md` (green path, Step 3).
- Input: current green comment (line ~88).
- Output: the same single completion comment now also contains a test report: a summary (not full output) of test changes (new, updated or removed tests) and a summary of the final test run result. Source: PR comments, 2026-11-30 (same message; summary; final run only; test changes definition).
- Verify: `grep -n "Implementation complete" workflows/phases/implement.md` shows the comment with a report section, still containing 🚀.

**1.2** Edit `workflows/phases/implement.md` (red path, Step 4).
- Input: current failure comment (lines ~93-110).
- Output: failure comment also includes the test-changes summary; test output is a summary of the last run, replacing the "full test output" placeholder. Source: PR comment "On both", "Summary", "Final run".
- Verify: red path text mentions test changes and summary of the last run; still contains 🚀.

**1.3** Add an instruction in `workflows/phases/implement.md` on how the agent determines test changes (new, updated, removed tests, e.g. from the diff of test files against the base branch) before posting.
- Output: a defined source for the "test changes" part (RESEARCH.md: Problem Analysis, last paragraph).
- Verify: instruction present in the file.

### Phase 2 — Orchestrator prompt update (depends on 1.1–1.3)

**2.1** Apply the equivalent changes to the final comments in `workflows/harness.md` (lines ~218-227) and its test-collection wording.
- Output: wording consistent with `workflows/phases/implement.md`.
- Verify: read both files side by side; the report requirements match.

### Phase 3 — New spec (depends on 1.1–1.2)

**3.1** Create `.specs/harness-spec-002.md` describing the requirement: the Implement phase's final PR comment, on both green and red paths, reports a summary of test changes and of the final test run. `.specs/harness-spec-001.md` is not modified.
- Verify: `git diff --stat main -- .specs` shows only the new file added.

### Phase 4 — Tests and verification (depends on Phases 1–3)

**4.1** Add tests in `tests/test_workflow.py` asserting that the loaded implement phase prompt and `workflows/harness.md` mention the test-changes and test-run summary in both the green and red comments and keep 🚀.
- Verify: `pytest -q tests/test_workflow.py` passes.

**4.2** Run the full suite.
- Verify: `pytest -q` passes.

## Dependencies

1.1, 1.2, 1.3 → 2.1; 1.1, 1.2 → 3.1; all → 4.1 → 4.2.

## Scope Boundary

**Included**
- `workflows/phases/implement.md`
- `workflows/harness.md` (pending Q7 confirmation)
- New `.specs/harness-spec-002.md` (name pending Q8 confirmation)
- New tests in `tests/test_workflow.py`

**Excluded**
- `.specs/harness-spec-001.md` (must not change)
- Research and Plan phase prompts
- `workflows/rules/implement.md` and `README.md` (not requested)
- Posting a separate comment, per-iteration reports, full test output
- Changes to Python runtime in `harness/`
