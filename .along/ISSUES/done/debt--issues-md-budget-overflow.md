---
protocol: along
protocol_version: "4.9.1"
slug: issues-md-budget-overflow
type: debt
status: done
completed: 2026-12-18
priority: high
created: 2026-12-17
updated: 2026-12-18
agent: antigravity
tags: [budget, projection, tests]
blocked_by: []
related: [debt--unified-repo-config-yaml, debt--decisions-board-sliding-window]
plan_status: approved
---

# Resolve ISSUES.md 8192 B context budget overflow with large backlog

## Problem

As the open issue backlog grew, the compiled `.along/ISSUES.md` projection exceeded the 8192 B (`issues_md_bytes`) limit in `scripts/alongkit/budget.py`, causing `tests/test_context_budget.py::TestContextBudgetEngine::test_live_repo_budget_compliance` and `along context-budget --check` to fail on default and fallback test runs.

Measured breakdown on live repo (`2026-12-17`):
- `.along/ISSUES.md`: **8,590 B** (limit `8,192 B`, overrun `+398 B`).
- `## Active`: 3 items (`344 B`).
- `## Backlog`: 79 open/blocked items (`7,625 B`, ~89% of file; `## Backlog` in `scripts/alongkit/entities/projections.py::compile_issues_board()` currently has no bound, unlike `RECENT_DONE_LIMIT = 5` on `## Done (recent)`).
- `## Done (recent)`: 5 items + archive note (`541 B`).
- `mandatory_session_bytes`: **35,138 B / 36,864 B** (only `1,726 B` headroom because `.along/CONSTRAINTS.md` is `18,587 B / 20,480 B` and `AGENTS.md` is `7,961 B`).

## Options Evaluated (Recorded in Draft `plan.md`)
1. **Bounded sliding window on `## Backlog` (`BACKLOG_BOARD_LIMIT = 30`, Recommended)**:
   - Mirrors `DECISIONS_BOARD_RECENT = 30` (`scripts/alongkit/entities/decisions.py`, `debt--decisions-board-sliding-window`) and `RECENT_DONE_LIMIT = 5`.
   - Keeps `## Active` uncapped, caps `## Backlog` at `30` (overridable via `budget.issues_board_backlog`), sorts deterministically by frontmatter dates/priority/filename (no `os.path.getmtime`), and appends `<!-- <N> older backlog issue(s) in .along/ISSUES/; run 'along issue list --compact' -->`.
   - Projected live `.along/ISSUES.md` size: `~3,910 B` (< 50% of `8,192 B`), freeing `~4.6 KB` headroom while keeping `BOARD_ENTRY_RE`, `## Backlog`, and all readers/tests compatible (`entities/validation.py` checks only rows present in `ISSUES.md`).
2. **Compact link/entry syntax in `ISSUES.md`** (Rejected): breaks `BOARD_ENTRY_RE`, `test_01_board_entry_roundtrip`, `test_01_wrap_success`, `test_board_compiles_plan_approved`, and only saves `~632 B` today while staying `O(N)`.
3. **Separate `.along/BACKLOG.md` projection** (Rejected): breaks existing `ISSUES.md` tests and requires wiring a new projection across `gitgates.py`, `merge.py`, `closeout.py`, `predicates.py`, `along_init.py`, and `migration.py`.
4. **Raise `issues_md_bytes` ceiling** (Rejected): already raised twice (`4096 -> 6144 -> 8192`); raising further breaks `mandatory_session_bytes` (`36,864 B`) and erodes instruction-context budget discipline.

## Requirements
- REQ-1: Bound `.along/ISSUES.md` `## Backlog` compiled size cleanly (without eroding `mandatory_session_bytes` or breaking `BOARD_ENTRY_RE` and SSOT readers), reusing shared `.along/config.json` budget loading logic in `scripts/alongkit/budget.py` (clean handoff for `debt--unified-repo-config-yaml`).
- REQ-2: Ensure `along context-budget --check` and `tests/test_context_budget.py::TestContextBudgetEngine::test_live_repo_budget_compliance` pass cleanly in default runs (`python .along/scripts/test.py -q`).

## Open Questions (For Maintainer Review Before Plan Approval)
- **Q1 (Deduplicate `budget` config reader with `decisions.py`)**: `scripts/alongkit/entities/decisions.py::decisions_board_recent()` already reads `budget.decisions_board_recent` from `.along/config.json`. Should Step 1 in `plan.md` refactor `decisions_board_recent()` to reuse the new `_read_budget_block(repo_root)` helper in `budget.py` so there is only one `budget` config reader before `debt--unified-repo-config-yaml`?
- **Q2 (Visibility of `plan_status: approved` issues in the 30-item Backlog window)**: Pure recency sorting (`updated` desc, then `priority`) can push older ready-to-execute issues with `plan_status: approved` below rank 30 when many new tickets are filed. Should `plan_status: approved` be weighted above ordinary `open` items inside the Backlog window, or keep strict recency and rely on `along issue list --compact`?
- **Q3 (Limit calibration vs sliding window size)**: Is `BACKLOG_BOARD_LIMIT = 30` (matching `DECISIONS_BOARD_RECENT = 30`) the right default window size, and are there any instructions/docs in `AGENTS.md` / `docs/topic--setup-and-workflow.md` needing clarification about truncated Backlog views?

## Acceptance Criteria
- [x] `along context-budget --check` reports `[PASS]` on all checks (`issues_md_bytes` and `mandatory_session_bytes`).
- [x] `python .along/scripts/test.py tests/test_context_budget.py -q` and full test suite pass with zero failures.
