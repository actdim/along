---
protocol: along
protocol_version: "4.9.1"
slug: docs-only-gitlinks-run-tests
type: bug
status: open
priority: medium
created: 2026-12-27
updated: 2026-12-27
agent: claude-code
tags: [commit, submodules, tests]
blocked_by: []
related: []
plan_status: approved
---

# Docs-only submodule links trigger the full test suite in along commit

## Problem
`along commit` skips tests when only documentation or `.along` files change (`tests: skipped (docs-only change)`). When the same commit also contains submodule links (gitlinks), the full suite runs, even if the submodule commits changed only `.along` files.

Seen on 2026-12-27 with Along 4.9.1 in a repository with submodules. The commit held a ticket, its plan and five submodule links. Every submodule commit changed only `.along` files. The gate ran the full suite, including Docker integration tests, and refused the commit because Docker was off. A later commit in the same repository with only `.along` files skipped the tests.

Reproduction:
1. In a submodule, commit a change to `.along/ISSUES.md` only.
2. In the parent repository, change a ticket under `.along/ISSUES/`.
3. Run `along commit` with `--paths` naming the ticket and the submodule.

Actual: `tests: required (default)`, the full suite runs. Expected: tests are skipped as a docs-only change.

Cause (checked 2026-12-27 on temporary repositories): `verify.docs_only_change` (`scripts/alongkit/verify.py:434`) judges path names only. Git reports a gitlink as the bare submodule folder (`sub`), which is not a documentation path. `along wrap` and `gates.run_test_gate` use the same function.

The same cause has a reverse effect: a gitlink below `docs/` (`docs/site`) counts as documentation by its path, so the tests are skipped even when the submodule commit changed code.

## Requirements
- REQ-1: For each changed gitlink, the gate MUST classify the files changed between the old and the new submodule commit by the same docs-only rule.
- REQ-2: Tests MUST be skipped when all changed files, including those behind gitlinks, are documentation or Along state.
- REQ-3: Tests MUST run when a submodule range contains any other file, or when the range cannot be read (missing commit, uninitialized submodule).
- REQ-4: The output MUST name the path that made the tests required.

## Acceptance Criteria
- [ ] Ticket plus docs-only gitlink: tests skipped (test).
- [ ] Ticket plus gitlink with a code change: tests run (test).
- [ ] Gitlink below `docs/` with a code change: tests run (test).
- [ ] Gitlink with an unreadable range: tests run, with the reason printed (test).
- [ ] Nested submodules are covered by a test.
- [ ] Automated tests passing
