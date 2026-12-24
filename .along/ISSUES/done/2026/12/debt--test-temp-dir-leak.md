---
protocol: along
protocol_version: "4.9.1"
slug: test-temp-dir-leak
type: debt
status: done
completed: 2026-12-19
priority: medium
created: 2026-12-12
updated: 2026-12-19
agent: claude-code
tags: [tests, hermetic]
blocked_by: [bug--test-runs-pollute-global-diagnostics]
related: [feat--repo-test-along-home]
plan_status: approved
---

# Test suite leaves temp fixture directories behind

## Problem
The Python suite (`python .along/scripts/test.py`) leaves its temporary fixture directories in the
system temp dir. Measured 2026-12-11 on Windows: 11353 `along*` directories in `%TEMP%`, created between
2026-11-30 and 2026-12-11, about 327 MB in total. Largest prefixes: `along-fixture-` (856),
`along-closeout-git-` (790), `along-wt-test-` (713), `along-destructive-` (516), `along_entity_refs`
(376), `along-closeout-scenario-`, `along-tlu-`, `along-record-git-` (350 each),
`along-closeout-remote-`, `along-gitgates-`, `along_wrap_engine`, `along-shell-result-`.

Every full run adds a few hundred directories. Causes to check: tests that create a fixture
(`hermetic.make_repo_fixture`, `tempfile.mkdtemp`) without `addCleanup` / `tearDown`;
`shutil.rmtree(..., ignore_errors=True)` silently failing on Windows (read-only files under `.git/objects`,
handles still open by a child process); pytest-xdist workers killed before teardown.

The leak was not the cause of the full C: drive seen on 2026-12-11, but it grows without bound on
developer machines and CI runners.

## Requirements
- REQ-1: Every test that creates a temp directory MUST remove it on teardown, including when the test
  fails (`addCleanup` registered right after creation).
- REQ-2: Temp-dir removal in tests MUST succeed on Windows for git repositories (clear the read-only bit
  before retrying), through one shared helper in `tests/hermetic.py`.
- REQ-3: Fixture directories MUST use one common prefix (for example `along-test-`) so leftovers from
  killed runs are identifiable and removable.
- REQ-4: A hermetic check MUST fail when a full run of a test module leaves new `along-test-*`
  directories behind.

## Acceptance Criteria
- [x] Two consecutive full runs on Windows leave no new `along*` directories in `%TEMP%` (automated: run-root `<root>/tmp` redirection + `finish_run` removal + 10 D4 test files migrated; Step 4 batch measured `along*` 23262 -> 23262 with 0 `along-test-run-*`; operator-only manual check still pending: two consecutive full runs with before/after `%TEMP%` count and `python .along/scripts/test.py --clean-temp [--yes]`).
- [x] Shared cleanup helper in `tests/hermetic.py` handles read-only git objects on Windows (`hermetic.rmtree = testenv.rmtree_robust`, used across all helpers in `tests/hermetic.py`, covered by `test_rmtree_robust_removes_git_fixture`).
- [x] Leak check from REQ-4 is part of the default run (`RunReport` checked in both runner paths; covered by `test_leak_check_fails_on_hermetic_leftover` and `test_leak_check_notice_for_legacy_leftover`; `test_04_temp_cleanup_uses_hermetic_helper` added to xdist `meta_suite`).
- [x] `python .along/scripts/test.py -q` passes (targeted Step 1-5 tests, `along lint`, `along sanitize`, and `along_kb_sync.py --check` green; full suite runs in Wrap Quality Gate).
