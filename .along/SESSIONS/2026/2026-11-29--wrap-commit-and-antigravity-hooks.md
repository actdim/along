---
protocol: along
protocol_version: "4.9.1"
date: 2026-11-29
slug: wrap-commit-and-antigravity-hooks
agent: antigravity
branch: temp-rel-wrap
commit: 19397c2
summary: Validate wrap typography pre-flight, scope wrap/closeout deliverables and projections, and fix Antigravity PreToolUse schema & multi-runtime attribution
issues_advanced: []
issues_completed: [bug--wrap-commit-and-antigravity-hooks]
decisions: []
---

# Session: Wrap commit and antigravity hooks

## Summary
Validate wrap typography pre-flight, scope wrap/closeout deliverables and projections, and fix Antigravity PreToolUse schema & multi-runtime attribution

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: role-based; plan revision 2; approved: true.

| Step | Title | Status | Retries | Review |
| --- | --- | --- | --- | --- |
| 1 | Step 1 | passed | 0 | yes |
| 2 | Step 2 | passed | 0 | yes |
| 3 | Step 3 | passed | 0 | yes |
| 4 | Step 4 | passed | 0 | yes |

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Research

#### Research & Sibling Integration Audit: wrap-commit-and-antigravity-hooks

##### Root Causes Verified

1. **Wrap pre-flight typography (`scripts/alongkit/lifecycle.py`)**:
   - `.session` is in `repo.IGNORED_DIRS` and `typography` runs at commit/CI time. `execute_wrap` only ran `run_repository_tests`, `zero_byte_working_tree_audit`, and `entity_integrity_gate` before `tx.commit()`, `along_kb_sync`, and `purge_archived()`. Banned Unicode in `.along/.session/<slug>/*`, `plan.md`, `--summary`, or deliverables caused post-purge commit failures.
   - `execute_wrap` printed `-> [OK] Successfully wrapped up '<slug>'.` unconditionally before `_auto_commit_wrapped_work`.

2. **Deliverable attribution & unrelated dirty projections (`scripts/alongkit/hooks/adapters/antigravity.py`, `lifecycle.py`, `closeout.py`)**:
   - Antigravity 2.0 `write_file`/`edit_file` pass `Path`, `Content`, `Replacement`, and IDE `multi_replace_file_content` passes `ReplacementChunks`. `AntigravityAdapter.parse`, `_extract_target_file`, `_extract_content`, `normalize._PATH_KEYS`/`_CONTENT_KEYS`, `hookpreflight._PATH_KEYS`, `containment.PATH_ARG_KEYS`, `gates`, and `config.audit_target` missed `Path` / `Content` / `Replacement` / `ReplacementChunks`, leaving `events.jsonl` without `edit` entries.
   - `lifecycle.py` resolved `attributed_map` keys against `repo_root` rather than `session.binding_root(repo_root)`.
   - `lifecycle._auto_commit_wrapped_work` and sibling `closeout.run_closeout` both swept all dirty `closeout.PROJECTION_FILES` (`docs/decisions/INDEX.md`, `docs/INDEX.md`, `llms.txt`, `llms-full.txt`) unconditionally, pulling in pre-existing dirty indexes or `docs/decisions/INDEX.md` linking to unrelated uncommitted ADRs.

3. **Antigravity `PreToolUse` protojson schema (`scripts/alongkit/hooks/adapters/antigravity.py`)**:
   - `AntigravityAdapter.format_response` emitted top-level `"systemMessage"` and `"additionalContext"` when `result.notice` was set. Antigravity `PreToolUse` protojson schema accepts only `decision`, `reason`, `permissionOverrides`, and `overwrite`.

##### Sibling Integration Check

- `claude.py` & `dsh.py`: Emit Claude-dialect `systemMessage` + `hookSpecificOutput.additionalContext` (valid per runtime contracts and unit tests). `dsh.py` maps `MultiEdit`, but omitted `edits` text extraction and non-write `Path` normalization.
- `codex.py` & `generic.py` (`cursor`, `opencode`, `generic`): Return `(2, reason)` or `(0, "")` without extra JSON keys on `ALLOW` (no unknown-field JSON crash). `codex.py` missed `Path` and `edits`; `generic.py` missed `Path`, `Content`, `Replacement`, `ReplacementChunks`, lowercase `multiedit`, and `edits`.
- `closeout.py` (`along session close`): Mirrored `lifecycle.py`'s unconditional `PROJECTION_FILES` sweep flaw.

### Execution Trace

#### Execution Trace: wrap-commit-and-antigravity-hooks
- 2026-11-28T22:20:10Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-11-28T22:20:26Z step 1: pending -> in-progress
- 2026-11-28T22:20:40Z plan approved (along scratch; approved_via: cli-unverified)
- 2026-11-28T22:27:20Z step 1: in-progress -> passed
- 2026-11-28T22:27:20Z step 2: pending -> in-progress
- 2026-11-28T22:30:04Z step 2: in-progress -> passed
- 2026-11-28T22:30:04Z step 3: pending -> in-progress
- 2026-11-28T22:40:07Z step 3: in-progress -> passed
- 2026-11-28T22:40:07Z step 4: pending -> in-progress
- 2026-11-28T22:50:46Z step 4: in-progress -> passed
- 2026-11-29T10:10:52Z bypass [tests] (unverified): Pre-existing bug--windows-dsh-cmd-case-test on Windows PATHEXT; 2106/2107 tests pass

### Review step-1

#### Step 1 Review: Multi-Runtime Hook Schema & Attribution Normalization

- **Verdict**: PASS
- **Files Modified**:
  - `scripts/alongkit/hooks/adapters/normalize.py`: Added `"Path"`, `"Content"`, `"Replacement"`, `"ReplacementChunks"`, `"newString"`, `"replacement"`, `"new_content"` to `_PATH_KEYS` / `_CONTENT_KEYS` and extracted shared `extract_multi_edit_text()` + `apply_multi_edit_content()`.
  - `scripts/alongkit/hooks/adapters/antigravity.py`: Mapped Antigravity tools (`multi_replace_file_content`, `view_file_outline`, `view_code_item`, `write_file`, `edit_file`, etc.), normalized `Path`/`Content`/`Replacement`/`ReplacementChunks`/`Target`, and removed `"systemMessage"` / `"additionalContext"` from `PreToolUse` responses (encoding `result.notice` in `"reason"`).
  - `scripts/alongkit/hooks/adapters/claude.py`, `dsh.py`, `codex.py`, `generic.py`: Shared `normalize.apply_multi_edit_content()` for `MultiEdit`/`multiedit`/`ReplacementChunks`, normalized `Path` / `Content` / `Replacement` / `multiedit`.
  - `scripts/alongkit/hooks/config.py`, `hookpreflight.py`, `containment.py`, `gates.py`, `predicates.py`: Added Antigravity aliases, `Path` / `Content` / `Replacement` / multi-chunk extraction, and `audit_manifest_coverage("antigravity")` support.
- **Verification**:
  - Ran `tests/test_hooks_core.py` (27/27 passed) and Step 1 hook regression suites (`test_hook_activation.py`, `test_hook_manifest_coverage.py`, `test_hooks_claude.py`, `test_hooks_dsh.py`, `test_hooks_codex.py`, `test_hooks_generic.py`, `test_opencode_runtime.py`, `test_hooks_tool_coverage.py`, `test_alongkit.py`).

### Review step-2

#### Step 2 Review: Wrap Pre-Flight Typography Validation

- **Verdict**: PASS
- **Files Modified**:
  - `scripts/alongkit/lifecycle.py`: Added `_wrap_typography_findings()` and `_format_typography_findings()`; invoked pre-flight typography validation before `# 1. Pre-Flight Test Gate` (always checking issue ticket, `plan.md`, blackboard files `research.md`, `notes.md`, `execution_trace.md`, `handoff.md`, `blackboard.json`, `reviews/*`, `questions/*`, `--summary`, and rendered blackboard markdown, plus `gates.typography_gate` when `not no_commit and not no_verify and not dry_run`); suppressed `-> [OK] Successfully wrapped up` when `_auto_commit_wrapped_work` fails.
  - `tests/test_lifecycle_wrap.py`: Added `test_28_wrap_aborts_preflight_on_blackboard_and_plan_typography` and `test_29_wrap_aborts_preflight_on_repo_typography_and_hides_ok_on_commit_fail`.
- **Verification**:
  - Ran `tests/test_lifecycle_wrap.py`, `tests/test_wrap_atomicity.py`, `tests/test_wrap_engine_writes.py`, `tests/test_alongkit.py` (157 tests passed in 24.045s).

### Review step-3

#### Step 3 Review: Scoped Wrap & Closeout Deliverables and Projection Filtering

- **Verdict**: PASS
- **Files Modified**:
  - `scripts/alongkit/closeout.py`: Kept `PROJECTION_FILES`, introduced `WRAP_STATE_PROJECTION_FILES`, added shared helpers `resolve_attributed_paths()` (workspace-root resolution via `session.binding_root(repo_root)` plus session-log `files:` fallback), `has_session_adr()`, `session_decision_docs()`, and `filter_safe_projections()` (excluding `docs/decisions/INDEX.md` without session ADR ownership and compiled indexes linking to uncommitted new files outside the commit set). Updated `run_closeout()` to check deliverable typography pre-flight and filter closeout projections cleanly.
  - `scripts/alongkit/lifecycle.py`: Refactored `_warn_uncommitted_work()` and `_auto_commit_wrapped_work()` to share `closeout.resolve_attributed_paths()`, `_format_commit_paths_cli()`, `closeout.WRAP_STATE_PROJECTION_FILES`, `closeout.session_decision_docs()`, and `closeout.filter_safe_projections()`; initialized `top` safely in `execute_wrap()` and passed `decisions` through.
  - `tests/test_lifecycle_wrap.py`, `tests/test_wrap_engine_writes.py`, `tests/test_parallel_closeout.py`: Added tests for failed-wrap `next:` hints preserving deliverables and excluding unrelated `docs/decisions/INDEX.md`, subproject `binding_root` resolution, owned `--decisions` ADR commits vs dangling index exclusion, and `closeout.run_closeout()` skipping unrelated dirty ADR/index files.
- **Verification**:
  - Ran `tests/test_lifecycle_wrap.py`, `tests/test_wrap_engine_writes.py`, `tests/test_wrap_atomicity.py`, `tests/test_alongkit.py` and `tests/test_parallel_closeout.py` (49 tests in `test_parallel_closeout.py` OK).

### Review step-4

#### Step 4 Review: Documentation Reconciliation & Full Suite Verification

- **Verdict**: PASS (with pre-existing unrelated baseline failure noted below)
- **Files Modified**:
  - `docs/topic--runtime-hooks-and-gates.md`: Updated `AntigravityAdapter` contract (Antigravity IDE and 2.0 normalization, protojson `PreToolUse` fields encoding `result.notice` in `reason` without `systemMessage` or `additionalContext`), `ANTIGRAVITY_PRE_TOOL_ALIASES` / `ANTIGRAVITY_POST_TOOL_ALIASES`, shared multi-edit normalization (`edits`, `ReplacementChunks`, `multiedit`), and `audit_manifest_coverage("antigravity")`.
  - `docs/topic--session-lifecycle.md`: Updated Section 6 to document pre-flight wrap typography validation (`_wrap_typography_findings` + `gates.typography_gate` before mutations), `along session close` deliverable pre-flight typography validation, workspace `binding_root` / session-log fallback attribution, scoped `closeout.filter_safe_projections` and `WRAP_STATE_PROJECTION_FILES` filtering, and `[OK]` suppression on failed auto-commit.
- **Verification**:
  - `python scripts/along_exec.py hook verify --strict`: PASSED (35 / 35 active & traceable gates).
  - `python scripts/along_exec.py kb-sync --check --strict`: PASSED (713 + 39 relative Markdown links verified cleanly).
  - `python scripts/along_exec.py sanitize`: PASSED (1415 files scanned, no banned characters).
  - Full repository suite (`.along/scripts/test.py -q` via base Python 3.13 + `.venv\Lib\site-packages` due to Windows sandbox `.venv\Scripts\python.exe` `0xc0000142`): 2107 tests ran (17 skipped), 2106 passed, 1 pre-existing unrelated Windows failure in untouched `tests/test_runtime_adapters.py::TestDeepSeekEnvironmentAndBinaryFallback::test_deepseek_binary_resolution` (tracked in `.along/ISSUES/bug--windows-dsh-cmd-case-test.md`, uppercase `dsh.CMD`).
  - Targeted suites (`test_hooks_core.py` 27/27, `test_parallel_closeout.py` 49/49, `test_lifecycle_wrap.py`, `test_wrap_engine_writes.py`, `test_wrap_atomicity.py`, `test_hook_activation.py`, `test_hook_manifest_coverage.py`, `test_hooks_claude.py`, `test_hooks_dsh.py`, `test_hooks_codex.py`, `test_hooks_generic.py`, `test_opencode_runtime.py`, `test_hooks_tool_coverage.py`, `test_alongkit.py`): ALL PASSED.
