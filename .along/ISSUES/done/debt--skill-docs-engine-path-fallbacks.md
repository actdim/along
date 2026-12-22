---
protocol: along
protocol_version: "4.9.1"
slug: skill-docs-engine-path-fallbacks
type: debt
status: done
completed: 2026-12-22
priority: low
created: 2026-12-22
updated: 2026-12-22
agent: claude-code
tags: []
milestone: v5.0.0-agent-run-protocol-and-observability
blocked_by: []
related: []
plan_status: approved
---

# SKILL.md files still show scripts/<engine>.py fallbacks; no test runs every documented skill command

## Problem
Left over from `bug--skill-commands-reference-missing-script-paths`. Three SKILL.md files still show repo-relative engine paths as fallbacks, which do not exist in a consumer repo: `skills/along-dash/SKILL.md:30` (`python scripts/along_dash.py . --cli`), `skills/along-kb-search/SKILL.md:27` (`python scripts/along_exec.py kb-search`), `skills/along-team/SKILL.md:291` (`python scripts/along_exec.py <command> --help`). No test runs every documented skill command against a fresh repo with a global install; `tests/test_alongkit.py::test_an_engine_runs_from_a_flat_directory_copy` covers only `status`.

## Requirements
- REQ-1: SKILL.md files MUST NOT give `scripts/<engine>.py` as a user-facing command; fallbacks use `~/.along/bin/...`.
- REQ-2: A hermetic test MUST run each documented skill command (help or dry-run form) from a temp repo against an installed copy.

## Acceptance Criteria
- [x] Grep of `skills/*/SKILL.md` finds no `scripts/along_*.py` command. Evidence: `along-dash` and `along-team` fallbacks now `python ~/.along/bin/along_exec.py ...`; the repo-root kb-search line removed (the installed fallback above it stays); `tests/test_skill_commands.py::TestSkillDocsUseInstalledCommands::test_no_skill_names_a_repo_relative_engine`.
- [x] REQ-2 test exists and passes. Evidence: `tests/test_skill_commands.py::TestDocumentedCommandsAnswerHelp` runs `along_exec.py <cmd> --help` for all 37 subcommands named in SKILL.md code, from a flat install-shaped copy in a temp consumer repo with an isolated `ALONG_HOME`; exit 0 and a usage line, consumer repo unchanged. `kb` is a known help bug tracked by `bug--kb-help-runs-search`.
- [x] Automated tests passing. Evidence: `python .along/scripts/test.py -q`: 2866 passed, 24 skipped.
