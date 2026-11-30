# Research: Tests report attached as implementation comment (Issue #31)

## Problem Analysis

Issue #31 asks that the agent runs tests to verify implementation changes and then posts the test changes and the run results as a comment on the PR.

Today the Implement phase runs tests, but the PR comment on success is a fixed sentence with no report: `workflows/phases/implement.md:88` and `workflows/harness.md:221` both post only "Implementation complete. All tests pass. Ready for human review. 🚀". The reviewer sees neither which tests were added or changed nor the test output. The failure path already includes test output (`workflows/phases/implement.md:99-105`, `workflows/harness.md:227`), but it also does not list test changes.

The Implement phase also has no step that collects which test files/cases were added or modified during the run, so there is currently no defined source for the "test changes" part of the report.

## Affected Files

| File | Role |
|---|---|
| `workflows/phases/implement.md` | Phase prompt; green path (lines 83-91) and red path (lines 93-110) define the PR comments. Test command detection at lines 30-32; test loop at lines 55-81. |
| `workflows/harness.md` | Orchestrator prompt duplicating the Implement phase; test loop (~line 198) and final comments (lines 218-227). Must stay consistent with the phase file. |
| `workflows/rules/implement.md` | Scoped rules for source files; requires tests for new functions and a full test run (line 11-13 region). Possibly relevant if a reporting rule is added. |
| `.specs/harness-spec-001.md` | Product spec; line 24 describes feedback loops for failing sensors but says nothing about reporting results to the PR. |
| `README.md` | Describes harness flow; may need mention if behaviour is documented there (uncertain). |
| `tests/test_workflow.py` | Existing tests on workflow files (not yet inspected in detail); may assert on prompt text. |

## Technical Constraints

- Python 3.11+ project; test runner is `pytest -q` (detected from `pyproject.toml`, per `workflows/phases/implement.md:30`).
- All agent PR comments must contain 🚀 (`workflows/phases/implement.md:36`) so they are distinguishable from human comments.
- Implement-phase behaviour is encoded in prompt/markdown files, not Python code; the harness runtime (`harness/`) does not itself post implementation comments.
- The phase prompt and `workflows/harness.md` duplicate the same logic and currently must be kept in sync manually.
- PR comments are subject to GitHub's body size limit (65536 characters); long pytest output could exceed it.
- Hard boundaries: PLAN.md/RESEARCH.md are read-only during Implement; PR must only be marked ready on green tests.

## Open Questions

All answers below come from PR comments by `antonlytunenko` on 2026-11-30.

1. **Resolved** — Same comment or separate? Answer: same message as the completion message ("Same message.", antonlytunenko, 2026-11-30).
2. **Resolved** — Report on red path too? Answer: on both green and red paths ("On both.", antonlytunenko, 2026-11-30).
3. **Resolved** — What defines "test changes"? Answer: new, updated or removed tests (antonlytunenko, 2026-11-30).
4. **Resolved** — Full output or summary? Answer: a summary (antonlytunenko, 2026-11-30).
5. **Resolved** — Report each iteration or only final? Answer: final run only (antonlytunenko, 2026-11-30).
6. **Resolved, with a residual ambiguity** — Scope of files: "Only implement. spec is not intended to change, new spec should be added." (antonlytunenko, 2026-11-30). So `.specs/harness-spec-001.md` must not be edited; a new spec file is to be added instead. "Only implement" is read as limiting changes to Implement-phase behaviour.
7. **Open** — Does "Only implement" still cover both `workflows/phases/implement.md` and `workflows/harness.md` (which duplicates the Implement phase at lines 218-227)? Not stated explicitly.
8. **Open** — Name/location of the new spec file (existing spec is `.specs/harness-spec-001.md`; a new file would presumably follow the numbering, unconfirmed).
