---
protocol: along
protocol_version: "4.4.3"
slug: init-onboarding-regressions
type: bug
status: done
completed: 2026-10-04
priority: high
created: 2026-10-04
updated: 2026-10-04
agent: claude-code
tags: [init, update, migration, wrap, kb-sync]
blocked_by: []
related: []
---

# along-init: restore root VISION.md move, FULL/REF blocks, hand-written AGENTS.md migration, deterministic init; wrap/kb-sync onboarding gaps

`/along-init` had lost behaviour from the old `init-agents` skill: a root `VISION.md` stayed next to `.along/VISION.md`, FULL/REF protocol blocks were undocumented, and a hand-written `AGENTS.md` got no `## Project specifics`. Fixed in 79471fc0 with a deterministic `along init` (`scripts/along_init.py`, `scripts/alongkit/scaffold.py`), migration Step 13 and wrap/kb-sync onboarding reminders.

## Acceptance Criteria
- [x] Root `VISION.md` is reconciled into `.along/VISION.md` (moved, deduplicated or merged), links repointed (evidence: tests/test_scaffold_init.py::TestReconcileRootVision, ::test_first_run_scaffolds_and_moves_vision)
- [x] FULL/REF protocol blocks and hand-written `AGENTS.md` adoption under `## Project specifics` (evidence: tests/test_scaffold_init.py::test_nested_folder_gets_ref_inside_one_git_tree, ::test_handwritten_agents_md_keeps_text_under_project_specifics)
- [x] `along init` is a deterministic CLI command and migration Step 13 heals existing repos (evidence: scripts/along_exec.py `"init": "along_init.py"`; scripts/migrate_protocol.py Step 13; tests/test_scaffold_init.py::test_already_migrated_repo_heals_root_vision)
- [x] Wrap reminds about README, GLOSSARY and VISION roadmap (evidence: scripts/along_wrap.py lines 146-147)
