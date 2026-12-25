# Plan: the strict link gate does not fail on links the append-only rule forbids fixing

Issue: `bug--link-gate-append-only-conflict` (blocks the v5.0.0 cut).
Execution Mode: Direct (2 files: `scripts/along_kb_sync.py`, `tests/test_skills_and_scripts.py`; one subsystem).
Verify: the link integrity tests in `tests/test_skills_and_scripts.py`, the kb-sync tests, the full suite, `along kb-sync --check --strict` on this repository (the release gate's call), then the release CI run.

## 1. Facts
- `along_kb_sync.validate_repo_link_integrity` checks every relative link in every `.md` under the repository; `print_link_integrity` reports them, and the release (`along version-bump`) fails in strict mode on any broken one.
- `[gate: session-record-append-only]` (`gitgates.check_session_records`) refuses a change that removes or rewrites a line inside a `## Blackboard Record` section of a session log; the protected lines are `gitgates.record_line_numbers(text)`. The Summary and other sections stay editable.
- The only broken link in this repository: `.along/SESSIONS/2026/2026-10-09--inquiry-readonly-commands-blocked.md:52`, a Blackboard Record line linking `scripts/alongkit/hooks/shellparse.py`, removed by `debt--gates-drop-command-parsing`. Editing it was refused by the append-only gate.

## 2. Change
1. `validate_repo_link_integrity`: for a session log (`.along/SESSIONS/**.md`, the same path test as `check_session_records`), compute `record_line_numbers` once per file. A broken link on one of those lines goes to a new list `historical_links` instead of `broken_links`. Everything else is unchanged: broken links in the editable sections of session logs, and everywhere else, stay in `broken_links`; `file://` links stay forbidden everywhere.
2. `LinkIntegrityResult` / `LinkIntegrityTriple` carry `historical_links` as an attribute (default `[]`); the tuple shape, and so every existing caller, stays as it is.
3. `print_link_integrity` prints them as `[NOTICE] <n> link(s) in append-only session records point to removed files (history, not checked)` with the locations; the strict failure counts `broken_links` only.
4. The path test and `record_line_numbers` are imported from `alongkit.gitgates`, so the link gate and the append-only gate agree on what a record line is.

## 3. Tests (`tests/test_skills_and_scripts.py`, next to `test_17b_link_integrity_covers_along_directory`)
- A session log with a broken link inside `## Blackboard Record`: not in `broken_links`, present in `historical_links`.
- The same broken link in the log's Summary section: in `broken_links` (REQ-2).
- A broken link in a `docs/topic--*.md` and in an issue: in `broken_links`.
- `test_17b` keeps passing unchanged (its session log has no Blackboard Record, so its broken link still counts).

## 4. Steps
1. `along start link-gate-append-only-conflict`.
2. Add the tests; the record-section one fails at HEAD.
3. Implement section 2.
4. Run the link tests, then the full suite; run the release's strict link check on this repository (`along kb-sync --check --strict` or the call `along version-bump` makes) and confirm 0 broken links plus 1 notice.
5. `/along-commit`, wrap with `--no-decisions`.
6. Continue in `task--release-v5-0-cut`: push, CI run, close the release task, `along version-bump 5.0.0 -c`.

## 5. Out of scope
- Rewriting existing session records (forbidden by design).
- Changing how future records are written (agents may still link files; such links simply become history when a file is removed).
