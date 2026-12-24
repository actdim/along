# Plan: `along doctor` reports the protocol leaked into consumer docs

Issue: `feat--doctor-detect-protocol-leak`. Milestone: v5.0.0.
Execution Mode: Direct (one doctor check, tests, one doc section).

## 1. Facts (2026-12-22)
- Managed marker: `scripts/alongkit/scaffold.py:63` `REFERENCE_MARKER`, helper at `:133` (returns `REFERENCE_MARKER in text`).
- Pruning already exists: `scripts/along_update.py:314-324` and `scripts/migrate_protocol.py:1369-1396` delete `docs/topic--along-protocol.md` only when it carries the marker, and warn otherwise. `scripts/along_kb_sync.py:1034` and `scripts/alongkit/provenance.py:39` skip the file when indexing.
- Doctor layout: checks are `_doctor_*` functions in `scripts/alongkit/commands/doctor.py` returning updated counters; `_doctor_zombie_docs_checks` (`:480`) is the model (walk, findings list, `[WARN: ...]` lines, used both in the full run at `:1196` and the `--entities`-style sub-run at `:738`).

## 2. Steps
1. Add `_doctor_protocol_leak_checks(repo_root, warnings) -> Tuple[int, List[dict]]` next to `_doctor_zombie_docs_checks`:
   - walk the repo with the same pruning as the zombie-docs check (`repo.IGNORED_DIRS`, `repo.PROVIDER_DIRS`, nested `.git`), collect every `docs/topic--along-protocol*.md`;
   - for each file report `managed` or `unmarked` via the scaffold helper;
   - read `docs/INDEX.md`, `llms.txt`, `llms-full.txt` in each context root and report a hit on `topic--along-protocol` or "Along Protocol Reference";
   - print `[WARN: protocol-leak] <path> (managed)` + fix line `along update` then `along kb-sync`; for `unmarked` print the path and "not managed by Along; review by hand" with no delete advice; print `[OK] No Along protocol reference in docs/.` when clean.
2. Call it in the full doctor run next to the zombie-docs check (`:1196`) and add its findings to the JSON output if `--json` builds one there.
3. Tests (new `tests/test_doctor_protocol_leak.py`, temp repos via the existing hermetic helpers): managed file + index entry -> two warnings and both fix commands; unmarked file -> warning without "along update"; index-only leak -> one warning; clean repo -> `[OK]` line, zero warnings from this check.
4. Docs: add the check to the doctor section of `docs/topic--troubleshooting.md` (find the exact section with `/along-kb-search doctor` first; if the doctor checks are listed in another topic article, use that one).
5. `along doctor` on this repo: expect `[OK]`. Full suite.

## 3. Verification
The four tests above, `along doctor` output on this repo, full suite green.

## 4. Risks
- Walking large trees: reuse the zombie-docs pruning so the cost stays the same as that check.
- This repo's own `docs/` is the source of the protocol docs: the check must look only for `topic--along-protocol*` and index references to it, not for other protocol articles such as `topic--agent-run-protocol.md`.

## Revision 2 (2026-12-22, during implementation)
A plain substring match on `topic--along-protocol` / "Along Protocol Reference" would flag this repository's own `llms-full.txt`, which inlines the migration and protocol docs that mention the slug in prose. An index counts as leaking only when it links to the article (`](docs/topic--along-protocol.md)`, `](./topic--along-protocol.md)`, `[Along Protocol Reference](`) or inlines it (`## Document: docs/topic--along-protocol.md`). The doc file match is the exact name `topic--along-protocol.md`. Doctor has no JSON output for the full run, so step 2's JSON part does not apply; the check also runs under `along doctor --docs`. A fifth test covers ignored and provider directories.
