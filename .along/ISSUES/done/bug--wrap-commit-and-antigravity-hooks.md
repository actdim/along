---
protocol: along
protocol_version: "4.9.1"
slug: wrap-commit-and-antigravity-hooks
type: bug
status: done
completed: 2026-11-29
priority: high
created: 2026-11-27
updated: 2026-11-29
agent: antigravity
tags: [wrap, commit, typography, antigravity, hooks, attribution]
blocked_by: []
related: []
plan_status: approved
---

# Wrap pre-flight typography, scoped deliverables and projections, and Antigravity hook schema

## Problem

Three defects observed when running `along` v4.9.1 under Google Antigravity on Windows:

1. **`along wrap` mutates state before typography validation**:
   `alongkit.sanitizer` excludes `.along/.session/` (`.session` is in `repo.IGNORED_DIRS`), and `typography` runs at commit/CI time rather than runtime. When blackboard artifacts (`research.md`, `notes.md`, `reviews/*.md`, etc.) or `--summary` contain banned non-ASCII typography, `along wrap` moves the issue to `ISSUES/done/`, updates `ISSUES.md` and `HISTORY.md`, writes `.along/SESSIONS/...md`, deletes `.along/.session/<slug>/`, prints `[OK] Successfully wrapped up`, and only then fails in `_auto_commit_wrapped_work()` -> `along_commit.py`.

2. **`along wrap` auto-commit and `next: along commit ... --paths ...` omit session deliverables and include unrelated dirty projections**:
   - Under Google Antigravity (`write_file` / `edit_file` using `Path`, `Content`, `Replacement`, and `multi_replace_file_content` using `ReplacementChunks`), `AntigravityAdapter` and `predicates._extract_target_file()` fail to extract `"Path"`, so `PostToolUse` records zero `edit` events in `events.jsonl` and `attributed_files()` omits all session file-tool deliverables. In subprojects, `lifecycle.py` also resolves `attributed_map` keys against `repo_root` instead of `session.binding_root(repo_root)`.
   - `_auto_commit_wrapped_work()` sweeps all dirty `closeout.PROJECTION_FILES` unconditionally, picking up pre-existing dirty `docs/decisions/INDEX.md` (or `kb_sync`-regenerated `docs/decisions/INDEX.md` referencing an unrelated uncommitted ADR on disk), which breaks the Link Integrity Gate on clean checkout.

3. **Antigravity `PreToolUse` advisory response emits unknown fields (`systemMessage`, `additionalContext`)**:
   `AntigravityAdapter.format_response()` injects `"systemMessage"` and `"additionalContext"` on `PreToolUse` when `result.notice` is set. Neither field exists in Antigravity's `PreToolUse` protojson contract (`decision`, `reason`, `permissionOverrides`, `overwrite`), causing `protojson` unmarshaling to crash tool calls (`unknown field "systemMessage"`).

4. **Sibling integration audit findings**:
   - **Hook response schemas**: `claude.py` and `dsh.py` emit `systemMessage` + `hookSpecificOutput.additionalContext`, which are valid for Claude Code and `@deepseek-ai/dsh-hooks-claude-code`; `codex.py` and `generic.py` (`cursor`, `opencode`, `generic`) return exit code 2 / empty stdout without extra JSON fields. Only `antigravity.py` has the unknown-field JSON crash.
   - **Sibling tool arg / `MultiEdit` attribution gaps**: `dsh.py` maps `"MultiEdit": "replace_file_content"` and `generic.py` maps `"MultiEdit"` / `"apply_patch"`, while `codex.py` misses `"Path"` and `edits`, `dsh.py` misses `edits` extraction on `MultiEdit` and `Path` normalization on read tools, and `generic.py` (`cursor`, `opencode`, `generic`) misses `"Path"`, `"Content"`, `"Replacement"`, `"ReplacementChunks"`, lowercase `"multiedit"` (OpenCode), and `edits`.
   - **Sibling closeout projection sweep (`closeout.py`)**: `along session close` (`closeout.run_closeout`) shares the identical unconditional `PROJECTION_FILES` sweep bug as `lifecycle.py`, sweeping pre-existing dirty `docs/decisions/INDEX.md`, `docs/INDEX.md`, `llms.txt`, and `llms-full.txt` (plus `kb_sync`-regenerated `docs/decisions/INDEX.md` linking to unrelated uncommitted ADRs) into the final closeout commit.

## Requirements

- REQ-1: `lifecycle.execute_wrap` MUST validate typography across all wrap-consumed blackboard artifacts (`research.md`, `notes.md`, `execution_trace.md`, `handoff.md`, `reviews/*.md`, `questions/*.md`, `blackboard.json`, `plan.md`), the issue ticket, `--summary`, and rendered blackboard markdown during pre-flight before any filesystem mutation.
- REQ-2: `lifecycle.execute_wrap` MUST run `gates.typography_gate` in pre-flight when auto-commit is active and `no_verify` is false so repository typography failures abort before issue closure or blackboard purge, and MUST only print `[OK] Successfully wrapped up` when auto-commit succeeds (or `--no-commit` is requested).
- REQ-3: `AntigravityAdapter`, sibling adapters (`dsh.py`, `codex.py`, `generic.py`), `hookpreflight`, `containment`, `normalize`, `config`, `gates`, and `predicates` MUST extract file paths (`Path`) and write/multi-edit payloads (`Content`, `Replacement`, `ReplacementChunks`, `edits`, `multi_replace_file_content`, `multiedit`) consistently across runtimes so `PostToolUse` attributes file-tool edits in `events.jsonl`.
- REQ-4: `lifecycle._auto_commit_wrapped_work` and `lifecycle._warn_uncommitted_work` MUST resolve attributed paths relative to `session.binding_root(repo_root)` (falling back to session log `files:` on already-done re-wraps) and MUST include them in both auto-commit and the `next: along commit ... --paths ...` command.
- REQ-5: Both `lifecycle._auto_commit_wrapped_work` and sibling `closeout.run_closeout` MUST NOT include `docs/decisions/INDEX.md`, `docs/INDEX.md`, `llms.txt`, or `llms-full.txt` unless produced by the current wrap/closeout or attributed to the wrapped issue(s), and MUST exclude `docs/decisions/INDEX.md` (and any compiled index linking to untracked files outside the commit set) when no ADR belongs to the wrapped issue(s).
- REQ-6: `AntigravityAdapter.format_response` MUST omit `"systemMessage"` and `"additionalContext"` on `PreToolUse` and encode `result.notice` using only the schema-supported `"reason"` field alongside `"decision"`.

## Acceptance Criteria

- [x] `along wrap` rejects banned typography in blackboard files (and rendered wrap inputs) during pre-flight, leaving the issue file, `ISSUES.md`, `HISTORY.md`, and `.along/.session/<slug>/` untouched on failure.
- [x] Antigravity `write_file`, `edit_file`, and `multi_replace_file_content` `PostToolUse` events record `edit` attribution in `events.jsonl`, sibling adapters (`dsh`, `codex`, `generic`/`opencode`) normalize multi-edit/`Path` args cleanly, and both `along wrap` auto-commit and its `next:` retry command include all session-attributed deliverables.
- [x] `along wrap` and `along session close` exclude unrelated dirty `docs/decisions/INDEX.md` (both pre-existing dirty and triggered by unrelated uncommitted ADRs) from auto-commit, closeout projections commit, and `next:` retry command.
- [x] Antigravity `PreToolUse` advisory responses use only schema-supported fields (`decision`, `reason`, `permissionOverrides`, `overwrite`) without `"systemMessage"` or `"additionalContext"`.
- [x] Targeted suites, static/KB/sanitize gates, and 2106/2107 full-suite tests pass (1 pre-existing unrelated failure tracked in `windows-dsh-cmd-case-test`).
