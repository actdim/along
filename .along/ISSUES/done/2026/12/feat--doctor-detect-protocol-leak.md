---
protocol: along
protocol_version: "4.8.1"
slug: doctor-detect-protocol-leak
type: feat
status: done
completed: 2026-12-22
priority: low
created: 2026-11-13
updated: 2026-12-22
agent: claude-code
tags: [doctor, docs, kb-sync, leak]
blocked_by: []
related: [bug--protocol-leaks-into-docs]
milestone: v5.0.0-agent-run-protocol-and-observability
plan_status: approved
---

# along doctor detects Along protocol leaked into consumer docs

## Problem

`bug--protocol-leaks-into-docs` moved the protocol reference to `.along/PROTOCOL.md` and made `along update` / `migrate_protocol.py` prune the legacy `docs/topic--along-protocol.md` (only when it carries the managed marker). Consumer repos are cleaned only after someone runs `along update` and then `along kb-sync`; until then the protocol stays in `docs/`, `docs/INDEX.md`, `llms.txt` and the published doc sites. `along doctor` (`scripts/alongkit/commands/doctor.py`) has no check for this, so the leak is invisible.

## Requirements
- REQ-1: `along doctor` MUST warn when any `docs/topic--along-protocol.md` exists in the repo or its subprojects, stating whether it carries the managed marker (`scaffold.REFERENCE_MARKER`).
- REQ-2: `along doctor` MUST warn when a `docs/INDEX.md`, `llms.txt` or `llms-full.txt` references `topic--along-protocol` or "Along Protocol Reference".
- REQ-3: Each warning MUST print the fix: `along update` (prunes the managed file) then `along kb-sync` (recompiles indexes); an unmarked file is reported but never suggested for deletion.
- REQ-4: A clean repo MUST print an `[OK]` line for this check.

## Acceptance Criteria
- [x] Doctor warns on a temp repo with a managed legacy file and a leaked index entry, and prints the fix commands. Evidence: `doctor._doctor_protocol_leak_checks` (full run and `--docs`); `tests/test_doctor_protocol_leak.py::test_managed_doc_and_index_entry_warn_with_fix` and `::test_index_only_leak_in_a_subproject`.
- [x] Doctor reports an unmarked `docs/topic--along-protocol.md` without suggesting deletion. Evidence: `::test_unmarked_doc_is_reported_without_delete_advice` (no `along update`, no "delete" in the output).
- [x] Doctor prints `[OK]` on a clean temp repo. Evidence: `::test_clean_repo_prints_ok` (prose mentions in `llms-full.txt` are not a leak); `python scripts/along_exec.py doctor` on this repo prints the `[OK]` line. Documented in `docs/topic--cli-reference.md` (`along doctor`).
- [x] `python .along/scripts/test.py` passes. Evidence: 2861 passed, 24 skipped.

## Plan

Execution Mode: Direct (one command module plus tests).

1. In `scripts/alongkit/commands/doctor.py`, add `_doctor_protocol_leak_checks(repo_root, warnings) -> Tuple[int, List[dict]]`, modeled on `_doctor_zombie_docs_checks`: walk with `repo.IGNORED_DIRS` / `repo.PROVIDER_DIRS` pruning, find `docs/topic--along-protocol.md` and grep `docs/INDEX.md`, `llms.txt`, `llms-full.txt` for the slug/title. Reuse `scaffold.REFERENCE_MARKER` for the managed check. Print `[WARN: protocol-leak]` lines with the fix, or `[OK]`.
2. Call it from `handle_doctor_command` next to the zombie-docs check and include results in the JSON output if doctor has one.
3. Tests in a new or existing doctor test module: managed leak, unmarked file, index-only leak, clean repo; temp repos only.
4. Update the doctor section in the relevant `docs/topic--*.md` (locate via `/along-kb-search doctor`).

Verification: the new tests, the full suite, and `along doctor` on this repo (expects `[OK]`).
