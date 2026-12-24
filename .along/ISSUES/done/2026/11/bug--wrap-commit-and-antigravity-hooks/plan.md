# Living Plan: wrap-commit-and-antigravity-hooks

## Execution Mode

`Role-Based (along-team)` - Scope spans more than 3 files across two core subsystems (`lifecycle`/`closeout` wrap/commit pipeline and `hooks/adapters`/`predicates` runtime attribution and schema).

## Critical Design Notes

1. **Issue 1 scope**: Checking only `research.md`, `plan.md`, and `reviews/*.md` is insufficient because `write_session_record` and `append_history_entry` also render `notes.md`, `execution_trace.md`, `handoff.md`, `questions/*.md`, `blackboard.json`, the issue ticket, and `--summary`. Pre-flight checks both raw blackboard/plan/issue inputs and the in-memory rendered blackboard markdown, plus `gates.typography_gate` when auto-commit is enabled (`not no_commit and not no_verify`). Rolling back the wrap transaction on all auto-commit failures would contradict the `next: along commit ... --paths ...` retry workflow, so `execute_wrap` validates typography pre-flight and suppresses `[OK] Successfully wrapped up` when auto-commit fails.
2. **Issue 2 root cause**: Antigravity 2.0 `write_file`/`edit_file` pass `"Path"`, `"Content"`, `"Replacement"` (and Antigravity IDE `multi_replace_file_content` passes `"ReplacementChunks"`). Neither `AntigravityAdapter` nor `predicates._extract_target_file` extracts `"Path"`, causing `PostToolUse` to record zero `edit` events in `events.jsonl` (verified in this repo's own `.along/.session/issue-bound-draft-plans/events.jsonl`). Do NOT pull `activity_trace.turn_writes` into wrap (Antigravity does not register `UserPromptSubmit`, so `turn_writes` accumulates stale paths across issues). Fix attribution at `AntigravityAdapter` + shared argument extraction, fix `binding_root` path resolution in `lifecycle.py`, and restrict KB/ADR projections in `_auto_commit_wrapped_work` to wrap-changed, session-owned projections without dangling untracked links.
3. **Issue 3 schema flaw in report**: Keeping `"additionalContext"` on Antigravity `PreToolUse` responses is unsafe: `agy-customizations/docs/hooks.md` documents only `decision`, `reason`, `permissionOverrides`, and `overwrite` on `PreToolUse` (`additionalContext` is a Claude Code `hookSpecificOutput` field; `protojson` stopped at `"systemMessage"` first). Encode `result.notice` in `"reason"` and omit both `"systemMessage"` and `"additionalContext"`.

4. **Sibling integration audit**:
   - Response schemas: `claude.py` & `dsh.py` emit Claude-dialect `systemMessage` + `hookSpecificOutput.additionalContext` (valid per runtime tests); `codex.py` & `generic.py` (`cursor`, `opencode`, `generic`) return exit 2 / empty stdout with no extra JSON fields. Only `antigravity.py` had the protojson unknown-field defect.
   - Tool arg normalization: `dsh.py` misses `edits` on `MultiEdit` and `Path` normalization for non-write tools; `codex.py` misses `Path` and `edits`; `generic.py` (`cursor`, `opencode`, `generic`) misses `Path`, `Content`, `Replacement`, `ReplacementChunks`, lowercase `multiedit` (OpenCode), and `edits`.
   - Projection commits: `closeout.run_closeout` (`along session close`) has the same unconditional `PROJECTION_FILES` sweep bug as `lifecycle.py`, sweeping pre-existing dirty `docs/decisions/INDEX.md`, `docs/INDEX.md`, `llms.txt`, `llms-full.txt` and `kb_sync`-dirtied ADR indexes linking to unrelated uncommitted ADRs.

## Steps

### Step 1: Antigravity PreToolUse Schema & Multi-Runtime Attribution Normalization (REQ-3, REQ-6)
- **Targets**:
  - `scripts/alongkit/hooks/adapters/antigravity.py` (`AntigravityAdapter.parse`, `AntigravityAdapter.format_response`)
  - `scripts/alongkit/hooks/adapters/dsh.py`, `codex.py`, `generic.py` (`edits` / `multiedit` / `Path` / `Content` / `Replacement` normalization)
  - `scripts/alongkit/hooks/adapters/normalize.py` (`_PATH_KEYS`, `_CONTENT_KEYS`, shared edit-payload helpers)
  - `scripts/alongkit/hooks/config.py` (`ANTIGRAVITY_PRE_TOOL_ALIASES`, `ANTIGRAVITY_POST_TOOL_ALIASES`, `get_antigravity_hook_manifest`, `audit_target`)
  - `scripts/alongkit/hookpreflight.py` (`_PATH_KEYS`)
  - `scripts/alongkit/hooks/containment.py` (`PATH_ARG_KEYS`)
  - `scripts/alongkit/hooks/gates.py` (`TypographyGate`, `ProjectionProtectionGate`)
  - `scripts/alongkit/hooks/predicates.py` (`_extract_target_file`, `_extract_content`)
- **Behavior**:
  - Omit `"systemMessage"` and `"additionalContext"` in `AntigravityAdapter.format_response()` on `PreToolUse`; set `response["reason"] = result.notice` when `result.notice` is present and `reason` is not already set.
  - Extract a shared multi-edit/content helper in `normalize.py` (no duplicate adapter loops) and normalize `multi_replace_file_content` / `multiedit`, `Path` -> `TargetFile`, `Content` -> `CodeContent`, `Replacement` -> `ReplacementContent`, `ReplacementChunks` / `edits` -> `ReplacementContent` / `content` across `AntigravityAdapter`, `DeepSeekHarnessAdapter`, `CodexAdapter`, `GenericCliAdapter` (`cursor`/`opencode`), shared extractors, and `ANTIGRAVITY_*_ALIASES`.
- **Verification**: Hermetic unit/subprocess tests in `tests/test_hooks_core.py`, `tests/test_hook_activation.py`, `tests/test_hook_manifest_coverage.py`, `tests/test_hooks_dsh.py`, `tests/test_hooks_codex.py`, `tests/test_hooks_generic.py`, and `tests/test_opencode_runtime.py`.

### Step 2: `along wrap` Pre-Flight Typography Validation (REQ-1, REQ-2)
- **Targets**:
  - `scripts/alongkit/lifecycle.py` (`_wrap_typography_check`, `execute_wrap`)
- **Behavior**:
  - Add a pure pre-flight typography helper executed in `execute_wrap` before `run_test_gate` / `FileTransaction` writes: scans blackboard files (`research.md`, `notes.md`, `execution_trace.md`, `handoff.md`, `reviews/*.md`, `questions/*.md`, `blackboard.json`, `plan.md`), the issue ticket, `--summary`, and the rendered blackboard markdown via `alongkit.typography.findings()` / `alongkit.sanitizer.inspect_file()`.
  - When `not no_commit and not no_verify and not dry_run`, also invoke `gates.typography_gate(repo_root, "Wrap Quality Gate")` before mutating state.
  - Only print `-> [OK] Successfully wrapped up '<slug>'.` when `_auto_commit_wrapped_work` succeeds (or `no_commit` is True); on auto-commit failure print an explicit error/warning preserving the `next: along commit ... --paths ...` command.
- **Verification**: Hermetic tests in `tests/test_lifecycle_wrap.py` verifying banned typography in `research.md`, `plan.md`, `reviews/step-1.md`, `notes.md`, `--summary`, or a deliverable aborts pre-flight with zero mutations to `.along/ISSUES/`, `ISSUES.md`, `HISTORY.md`, or `.along/.session/<slug>/`.

### Step 3: Scoped Wrap & Closeout Deliverables and Clean KB/ADR Projection Filtering (REQ-4, REQ-5)
- **Targets**:
  - `scripts/alongkit/lifecycle.py` (`_warn_uncommitted_work`, `_auto_commit_wrapped_work`, `execute_wrap`)
  - `scripts/alongkit/closeout.py` (`run_closeout`, shared compiled-projection and ADR-index safety helpers)
- **Behavior**:
  - Resolve `attributed_map` keys against `session.binding_root(repo_root)` (with fallback to session log `files:` on already-done re-wraps).
  - Restrict the unconditional `PROJECTION_FILES` sweep in both `lifecycle._auto_commit_wrapped_work` and `closeout.run_closeout` to wrap/engine-owned files (`.along/ISSUES.md`, `.along/HISTORY.md`, `.along/PROTOCOL.md`).
  - Include KB/ADR compiled projections (`docs/INDEX.md`, `docs/decisions/INDEX.md`, `llms.txt`, `llms-full.txt`, and nested equivalents) only when attributed or produced by this wrap/closeout (`kb_written` / `run["byproducts"]`), and exclude `docs/decisions/INDEX.md` when no ADR belongs to the wrapped issue(s) or when a compiled index links to an untracked file outside the commit set. When `--decisions` or an attributed `.along/DECISIONS/ADR-*.md` is present, include its exported `docs/decisions/ADR-*.md` in `extra_projections`.
- **Verification**: Hermetic tests in `tests/test_lifecycle_wrap.py`, `tests/test_wrap_engine_writes.py`, and `tests/test_parallel_closeout.py` covering multi-deliverable attribution, subproject `binding_root` resolution, unrelated dirty `docs/decisions/INDEX.md` (both pre-existing dirty and dirtied by an unrelated uncommitted ADR), and `next: along commit ... --paths ...` contents.

### Step 4: Documentation Reconciliation & Full Suite Verification
- **Targets**:
  - `docs/topic--runtime-hooks-and-gates.md`
  - `docs/topic--session-lifecycle.md`
- **Behavior**:
  - Update docs to match the Antigravity `PreToolUse` response contract, multi-runtime `Path`/`Content`/`Replacement`/`edits` normalization, wrap pre-flight typography gate, and scoped KB/ADR projection auto-commit/closeout behavior.
  - Run `python .along/scripts/test.py` and `python scripts/along_exec.py hook verify --strict` and `along kb-sync --check --strict`.
