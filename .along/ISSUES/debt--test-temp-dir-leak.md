---
protocol: along
protocol_version: "4.9.1"
slug: test-temp-dir-leak
type: debt
status: open
priority: medium
created: 2026-12-12
updated: 2026-12-12
agent: claude-code
tags: [tests, hermetic]
blocked_by: [bug--test-runs-pollute-global-diagnostics]
related: [feat--repo-test-along-home]
plan_status: needs-approval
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
- [ ] Two consecutive full runs on Windows leave no new `along*` directories in `%TEMP%`.
- [ ] Shared cleanup helper in `tests/hermetic.py` handles read-only git objects on Windows.
- [ ] Leak check from REQ-4 is part of the default run.
- [ ] `python .along/scripts/test.py -q` passes.
