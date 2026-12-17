# Plan: Resolve ISSUES.md 8192 B context budget overflow with large backlog

Execution Mode: Direct

Revision note (2026-12-17, review): scope reduced to a fixed constant. No new `budget.issues_board_backlog`
config key and no shared config helper: every new `.along/config.json` reader would have to be moved again by
`debt--unified-repo-config-yaml` (R2), which can add the key later if a repository needs it. No `plan_status`
weighting in the sort. The file keeps growing with every new issue: 8,802 B on 2026-12-17.

## Problem & Root Cause (Verified)

`along context-budget --check` currently fails on `issues_md_bytes`:
- `.along/ISSUES.md`: **8,567 B** at plan draft, **8,802 B** at review (95+ lines) vs `DEFAULT_BUDGET_LIMITS["issues_md_bytes"] = 8192`.
- Section breakdown:
  - `## Active`: 3 items, 344 B (~115 B/item).
  - `## Backlog`: 79 items, 7,625 B (~96.5 B/item avg, max 145 B; 89.0% of file).
  - `## Done (recent)`: 5 items + archive comment, 541 B.
  - Headings and newlines: 57 B.
- `mandatory_session_bytes`: **35,115 B** / 36,864 B (only **1,749 B** headroom, with `.along/CONSTRAINTS.md` at 18,587 B / 20,480 B).

`## Done (recent)` is already capped by `RECENT_DONE_LIMIT = 5`, whereas `## Backlog` in `scripts/alongkit/entities/projections.py::compile_issues_board()` emits every open and blocked issue without bound (`O(N)` growth).

## Options Evaluated

1. **Bounded sliding window on `## Backlog` in `compile_issues_board()` (Recommended)**:
   - Mirrors `RECENT_DONE_LIMIT = 5` on `## Done (recent)` and `DECISIONS_BOARD_RECENT = 30` (`debt--decisions-board-sliding-window`) on `.along/DECISIONS.md`.
   - Keeps `## Active` (`in-progress`) uncapped. Caps `## Backlog` to the constant `BACKLOG_BOARD_LIMIT = 30` (no config override in this issue), sorted deterministically by recency (`updated` / `created` descending, then priority `high` -> `medium` -> `low`, then filename ascending; no `os.path.getmtime` fallback), with a pointer comment `<!-- <N> older backlog issue(s) in .along/ISSUES/; run 'along issue list --compact' -->`.
   - Projected `.along/ISSUES.md` size on live repo: ~3,910 B (< 50% of 8,192 B limit), freeing ~4.6 KB of `mandatory_session_bytes` headroom without breaking `BOARD_ENTRY_RE`, `format_board_entry`/`parse_board_entry`, or any SSOT reader (`along_commit.py`, `along_kb_search.py`, `along issue list`, `dashboard/core/collector.py`).
2. **Compact per-item link format in `ISSUES.md`** (Rejected):
   - Removing `` `(<type>)` `` or altering `[slug](ISSUES/<type>--<slug>.md)` breaks `BOARD_ENTRY_RE`, `tests/test_commit.py::test_01_board_entry_roundtrip`, `tests/test_lifecycle_wrap.py::test_01_wrap_success`, `tests/test_multi_subproject_find.py::test_board_compiles_plan_approved`, and `entities/validation.py`. Still grows `O(N)` and saves only ~632 B today.
3. **Separate `.along/BACKLOG.md` projection** (Rejected):
   - Breaks existing tests expecting `## Backlog` entries in `ISSUES.md` (`test_issue_lifecycle.py`, `test_merge_driver.py`, `test_issue_drafts.py`, `test_cross_repo_entities.py`) and adds a new projection across `gitgates.py`, `merge.py`, `closeout.py`, `predicates.py`, `along_init.py`, and `migration.py`.
4. **Bump `DEFAULT_BUDGET_LIMITS["issues_md_bytes"]` or add repo config override** (Rejected):
   - `issues_md_bytes` was already bumped twice (`4096 -> 6144 -> 8192`). Raising it again erodes session-start token discipline and overflows `mandatory_session_bytes` (36,864 B).
   - `debt--unified-repo-config-yaml` is still `open` and `blocked_by: [debt--compose-style-env-references]` (also `open`), and this repository intentionally has no `.along/config.json`.

## Steps

### Step 1: Expose the `BACKLOG_BOARD_LIMIT` constant (REQ-1)
- **Files**: `scripts/alongkit/entities/projections.py`, `scripts/alongkit/entities/__init__.py`, `scripts/alongkit/budget.py` (comment only)
- Add `BACKLOG_BOARD_LIMIT = 30` next to `RECENT_DONE_LIMIT` in `projections.py` and re-export it in `entities/__init__.py`.
- `budget.py`: no new reader and no new key; keep `DEFAULT_BUDGET_LIMITS["issues_md_bytes"] = 8192` and only fix its stale inline comment.

### Step 2: Implement deterministic `## Backlog` sliding window in board compiler (REQ-1, REQ-2)
- **Files**: `scripts/alongkit/entities/projections.py`, `scripts/alongkit/commands/issue.py`, `.along/ISSUES.md` (compiled)
- Update `compile_issues_board(repo_root, recent_done_limit=RECENT_DONE_LIMIT, backlog_limit=BACKLOG_BOARD_LIMIT)` and `sync_issues_board(...)` with the same parameter (tests pass a small limit; a non-positive value means "no cap"):
  - Collect `(sort_key, entry)` for `backlog_items` where `sort_key` orders newest-updated first deterministically without `os.path.getmtime`: `updated` (fallback `created`, ISO `YYYY-MM-DD`, or `""`) descending, `priority` (`high` < `medium` < `low` < other), `created` descending, and filename `f` ascending.
  - Slice `backlog_items[:effective_limit]`; when `total_backlog > effective_limit`, append `<!-- {total_backlog - effective_limit} older backlog issue(s) in .along/ISSUES/; run 'along issue list --compact' -->`.
  - Keep `## Active`, `## Backlog` heading, `## Done (recent)`, `BOARD_ENTRY_RE`, `format_board_entry`, and `parse_board_entry` intact.
- Update `scripts/alongkit/commands/issue.py` (`_issue_sync`) status message to note both backlog and recent-done caps.
- Run `along issue sync` to recompile `.along/ISSUES.md`.

### Step 3: Add hermetic unit/CLI tests and update docs (REQ-1, REQ-2)
- **Files**: `tests/test_context_budget.py`, `docs/topic--cli-reference.md`, `docs/topic--setup-and-workflow.md`
- Add tests in `tests/test_context_budget.py`:
  - `test_backlog_board_sliding_window`: fixture with >30 backlog issues verifies `## Backlog` is capped at 30, newest-updated and higher-priority ties appear, omitted count comment points to `along issue list --compact`, and `## Active` remains uncapped.
  - `test_backlog_board_limit_parameter`: an explicit `backlog_limit` argument caps the list; a non-positive value disables the cap.
  - Verify existing `test_live_repo_budget_compliance` passes with wide headroom.
- Update `docs/topic--cli-reference.md` (`along issue sync`) to document the backlog cap and the pointer comment, and run `along kb-sync` if provenance updates are needed.

## Requirement -> Step Map
| Requirement | Steps |
| :--- | :--- |
| REQ-1 reduce `.along/ISSUES.md` size without eroding session-start token discipline | 1, 2, 3 |
| REQ-2 `test_live_repo_budget_compliance` passes in default runs | 2, 3 |

## Verification Plan
- `python .along/scripts/test.py tests/test_context_budget.py -q`
- `python .along/scripts/test.py tests/test_issue_lifecycle.py tests/test_commit.py tests/test_git_gate_enforcement.py tests/test_alongkit.py -q`
- `along context-budget --check`
- `along sanitize`
- `python .along/scripts/test.py -q` (full suite)

## Risks & Edge Cases
- **Index snapshot determinism (`gitgates.py`)**: Never use `os.path.getmtime` in backlog sorting because `git checkout-index` snapshots rewrite file mtimes; use frontmatter dates (`updated`, `created`) and filename only.
- **Many active (`in-progress`) issues**: `## Active` is never truncated so ongoing work is never hidden; repositories running unusually many concurrent active issues can tune `budget.issues_md_bytes`.
- **No new config reader**: the cap is a constant; a `budget.issues_board_backlog` key, if ever needed, belongs to the unified repo config loader (`debt--unified-repo-config-yaml`).
