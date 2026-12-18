# Plan: Resolve ISSUES.md 8192 B context budget overflow with large backlog

Execution Mode: Direct
Order: 1
Depends on: none
Touches: scripts/alongkit/entities/vocabulary.py, scripts/alongkit/entities/__init__.py, scripts/alongkit/entities/projections.py, scripts/alongkit/commands/issue.py, scripts/alongkit/budget.py (comment only), tests/test_context_budget.py, docs/topic--cli-reference.md, .along/ISSUES.md (compiled by `along issue sync`, never by hand)

Revision note (2026-12-17, review): scope reduced to a fixed constant. No new `budget.issues_board_backlog`
config key and no shared config helper: every new `.along/config.json` reader would have to be moved again by
`debt--unified-repo-config-yaml` (R2), which can add the key later if a repository needs it. No `plan_status`
weighting in the sort. The file keeps growing with every new issue: 8,802 B on 2026-12-17.

Revision note (2026-12-18, executor audit): line numbers re-verified; `RECENT_DONE_LIMIT` lives in
`scripts/alongkit/entities/vocabulary.py` (line 59), not in `projections.py`, so the new constant goes there too.
Added Commands, Definition of done, Decisions taken and Do not sections. Design unchanged.

## Problem & Root Cause (Verified)

`along context-budget --check` currently fails on `issues_md_bytes`:
- `.along/ISSUES.md`: **8,567 B** at plan draft, **8,802 B** at review (95+ lines) vs `DEFAULT_BUDGET_LIMITS["issues_md_bytes"] = 8192` (`scripts/alongkit/budget.py` line 36).
- Section breakdown:
  - `## Active`: 3 items, 344 B (~115 B/item).
  - `## Backlog`: 79 items, 7,625 B (~96.5 B/item avg, max 145 B; 89.0% of file).
  - `## Done (recent)`: 5 items + archive comment, 541 B.
  - Headings and newlines: 57 B.
- `mandatory_session_bytes`: **35,115 B** / 36,864 B (only **1,749 B** headroom, with `.along/CONSTRAINTS.md` at 18,587 B / 20,480 B).

`## Done (recent)` is already capped by `RECENT_DONE_LIMIT = 5` (`entities/vocabulary.py` line 59), whereas `## Backlog` in `scripts/alongkit/entities/projections.py::compile_issues_board()` (line 70) appends every non-`in-progress` issue to `backlog_items` (line 135) and emits all of them (line 197) without bound (`O(N)` growth).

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
- **Files**: `scripts/alongkit/entities/vocabulary.py`, `scripts/alongkit/entities/__init__.py`, `scripts/alongkit/budget.py` (comment only)
- `vocabulary.py`: directly below `RECENT_DONE_LIMIT: int = 5` (line 59) add `BACKLOG_BOARD_LIMIT: int = 30` with a one-line comment `# ## Backlog window in ISSUES.md [debt--issues-md-budget-overflow]`.
- `entities/__init__.py`: add `BACKLOG_BOARD_LIMIT` to the `from .vocabulary import (...)` list (next to `RECENT_DONE_LIMIT`, line 104) and to `__all__` (next to `"RECENT_DONE_LIMIT"`, line 144).
- `budget.py` line 36: keep the value `8192`; replace the stale inline comment with `# 8 KB; ## Backlog is capped by BACKLOG_BOARD_LIMIT`. No new reader and no new key.

### Step 2: Implement deterministic `## Backlog` sliding window in board compiler (REQ-1, REQ-2)
- **Files**: `scripts/alongkit/entities/projections.py`, `scripts/alongkit/commands/issue.py`, `.along/ISSUES.md` (compiled)
- `projections.py` line 19: import `BACKLOG_BOARD_LIMIT` from `.vocabulary` alongside `RECENT_DONE_LIMIT`.
- Change the signature (line 70) to `def compile_issues_board(repo_root: str, recent_done_limit: int = RECENT_DONE_LIMIT, backlog_limit: int = BACKLOG_BOARD_LIMIT) -> str:` and `sync_issues_board` (line 204) to `def sync_issues_board(repo_root: str, recent_done_limit: int = RECENT_DONE_LIMIT, backlog_limit: int = BACKLOG_BOARD_LIMIT) -> str:`, passing `backlog_limit=backlog_limit` through.
- In the issue loop (line 133-135), replace `backlog_items.append(entry)` with `backlog_records.append((fm, f, entry))` (`backlog_records` is a new list initialised next to `backlog_items`, line 76).
- After the loop, sort and slice. Sorting rule: newest `updated` (fallback `created`) first, then priority high before medium before low before other, then newest `created`, then filename ascending. Missing values become `""`. Implement exactly as two stable sorts with a module-level constant:
  ```python
  _PRIORITY_RANK = {"high": 0, "medium": 1, "low": 2}


  def _backlog_desc_key(record):
      fm = record[0]
      updated = str(fm.get("updated") or fm.get("created") or "")
      prio = _PRIORITY_RANK.get(str(fm.get("priority") or "").strip().lower(), 3)
      created = str(fm.get("created") or "")
      return (updated, -prio, created)


  # inside compile_issues_board, after the issue loop:
  backlog_records.sort(key=lambda r: r[1])                      # filename ascending
  backlog_records.sort(key=_backlog_desc_key, reverse=True)     # stable: ties keep filename order
  ```
  (`-prio` under `reverse=True` puts rank 0 = high first.) Never call `os.path.getmtime` here.
- `total_backlog = len(backlog_records)`; `effective_limit = backlog_limit if backlog_limit > 0 else total_backlog`; `backlog_items = [r[2] for r in backlog_records[:effective_limit]]`; if `total_backlog > effective_limit`, append exactly `f"<!-- {total_backlog - effective_limit} older backlog issue(s) in .along/ISSUES/; run 'along issue list --compact' -->"`.
- Keep `## Active`, the `## Backlog` heading, `## Done (recent)`, `BOARD_ENTRY_RE`, `format_board_entry`, and `parse_board_entry` intact. The placeholder `<!-- No backlog issues -->` stays for zero items.
- `scripts/alongkit/commands/issue.py::_issue_sync` (line 382-391): add `BACKLOG_BOARD_LIMIT = entities.BACKLOG_BOARD_LIMIT` below `RECENT_DONE_LIMIT = entities.RECENT_DONE_LIMIT` (line 28), and change the message at line 388 to `f"-> Recompiled .along/ISSUES.md projection (backlog capped to {BACKLOG_BOARD_LIMIT}, {RECENT_DONE_LIMIT} recent completed issues)."`. The other `sync_issues_board` callers (lines 181, 322, 373, 619) keep their current arguments; they get the backlog default.
- Run `along issue sync` to recompile `.along/ISSUES.md`.

### Step 3: Add hermetic unit tests and update docs (REQ-1, REQ-2)
- **Files**: `tests/test_context_budget.py`, `docs/topic--cli-reference.md`
- Add a new class `TestBacklogBoardWindow(unittest.TestCase)` to `tests/test_context_budget.py`, using `with hermetic.repo_fixture() as fixture:` (temp dir outside the repo; never this repo's `.along/`). Helper inside the class: `_write_issue(fixture, key, status, updated, priority="medium", created=None)` writes `.along/ISSUES/<key>.md` with front matter (`protocol: along`, `slug`, `type`, `status`, `priority`, `created`, `updated`) and a `# Title` body via `open(..., "w", encoding="utf-8")`.
  - `test_backlog_board_sliding_window`: write 35 `open` issues `feat--b00`..`feat--b34` with `updated` `2026-01-01`..`2026-02-04` (distinct days) and 2 `in-progress` issues. Call `entities.compile_issues_board(fixture)`. Assert: the `## Backlog` section contains exactly 30 `- [ ]` lines; `feat--b34` (newest) is present and `feat--b00`..`feat--b04` are absent; the text contains `<!-- 5 older backlog issue(s) in .along/ISSUES/; run 'along issue list --compact' -->`; both `in-progress` issues are under `## Active`.
  - `test_backlog_board_priority_tiebreak`: with `backlog_limit=1`, two `open` issues with the same `updated`, priorities `low` and `high`: only the `high` one is listed.
  - `test_backlog_board_limit_parameter`: 5 open issues; `compile_issues_board(fixture, backlog_limit=2)` lists 2 and a `3 older backlog issue(s)` comment; `backlog_limit=0` lists all 5 and no pointer comment.
  - `test_backlog_board_deterministic`: two consecutive `compile_issues_board(fixture)` calls return identical strings after `os.utime` changes the mtimes of the issue files.
- Existing `TestContextBudgetEngine.test_live_repo_budget_compliance` (line 58) must pass unchanged after Step 2's `along issue sync`.
- `docs/topic--cli-reference.md` line 215 (`along issue sync`): append one sentence: "`## Backlog` lists the 30 most recently updated open issues (`BACKLOG_BOARD_LIMIT`); older ones are counted in a pointer comment, see `along issue list --compact`."

## Requirement -> Step Map
| Requirement | Steps |
| :--- | :--- |
| REQ-1 reduce `.along/ISSUES.md` size without eroding session-start token discipline | 1, 2, 3 |
| REQ-2 `test_live_repo_budget_compliance` passes in default runs | 2, 3 |

## Verification Plan
- Targeted tests listed in "Commands (in order)" below; the full suite is a final confirmation only, never the only check.

## Commands (in order)
```bash
ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_context_budget.py -q
# expected: all pass, including the 4 new TestBacklogBoardWindow tests
along issue sync
# expected: "-> Recompiled .along/ISSUES.md projection (backlog capped to 30, 5 recent completed issues)."
along context-budget --check
# expected: exit 0, [PASS] on issues_md_bytes and mandatory_session_bytes
ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_issue_lifecycle.py tests/test_commit.py tests/test_git_gate_enforcement.py tests/test_alongkit.py tests/test_multi_subproject_find.py tests/test_lifecycle_wrap.py -q
# expected: all pass (board format unchanged)
along lint scripts/alongkit/entities/vocabulary.py scripts/alongkit/entities/__init__.py scripts/alongkit/entities/projections.py scripts/alongkit/commands/issue.py scripts/alongkit/budget.py tests/test_context_budget.py docs/topic--cli-reference.md
# expected: no findings
along sanitize
# expected: no typography findings
python .along/scripts/test.py -q
# expected: zero failures (acceptance criterion; failures not caused by this issue are filed, not fixed)
```

## Definition of done
- [ ] `BACKLOG_BOARD_LIMIT = 30` exists in `entities/vocabulary.py` and is exported from `alongkit.entities`.
- [ ] `compile_issues_board` / `sync_issues_board` accept `backlog_limit`; `## Backlog` is capped, deterministically sorted, with the pointer comment; `## Active` is uncapped.
- [ ] The 4 new tests in `tests/test_context_budget.py` pass.
- [ ] Acceptance: `along context-budget --check` reports `[PASS]` on all checks (`issues_md_bytes` and `mandatory_session_bytes`).
- [ ] Acceptance: `python .along/scripts/test.py tests/test_context_budget.py -q` and the full suite pass with zero failures.
- [ ] `.along/ISSUES.md` regenerated only via `along issue sync`; `along lint` and `along sanitize` clean.

## Decisions taken
- Q1 (shared `budget` reader with `decisions.py`): no new reader and no refactor of `decisions_board_recent()`; the limit is a constant. The ticket's REQ-1 phrase "reusing shared `.along/config.json` budget loading logic" is superseded by the 2026-12-17 review revision: config keys belong to `debt--unified-repo-config-yaml` (Order 8). (default, operator may override)
- Q2 (`plan_status: approved` weighting): no weighting; strict recency then priority; `along issue list --compact` shows the rest. (default, operator may override)
- Q3 (window size): `BACKLOG_BOARD_LIMIT = 30`, matching `DECISIONS_BOARD_RECENT`; only `docs/topic--cli-reference.md` gets the note, `AGENTS.md` is not changed. (default, operator may override)
- A non-positive `backlog_limit` means "no cap" (tests only; no CLI flag). (default, operator may override)

## Do not
- Do not hand-edit `.along/ISSUES.md`; regenerate it with `along issue sync`.
- Do not raise `DEFAULT_BUDGET_LIMITS["issues_md_bytes"]` or any other budget limit.
- Do not add a `.along/config.json` reader or a `budget.issues_board_backlog` key.
- Do not change `BOARD_ENTRY_RE`, `format_board_entry`, `parse_board_entry`, or the entry text format.
- Do not use `os.path.getmtime` in the backlog sort.
- Do not edit existing tests to make them pass; do not touch files of other tickets (hooks, gitgates, along_commit).

## Risks & Edge Cases
- **Index snapshot determinism (`gitgates.py`)**: Never use `os.path.getmtime` in backlog sorting because `git checkout-index` snapshots rewrite file mtimes; use frontmatter dates (`updated`, `created`) and filename only.
- **Many active (`in-progress`) issues**: `## Active` is never truncated so ongoing work is never hidden; repositories running unusually many concurrent active issues can tune `budget.issues_md_bytes`.
- **No new config reader**: the cap is a constant; a `budget.issues_board_backlog` key, if ever needed, belongs to the unified repo config loader (`debt--unified-repo-config-yaml`).
- **Validation**: `entities/validation.py` checks only rows present in `ISSUES.md`, so omitted backlog rows are not reported as missing.
