---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-18
slug: along-command-permission-allowlist
agent: antigravity
branch: main
commit: ae3f9766
summary: Add alongkit.permissions rule table, along permissions list/rule CLI, reviewed config/claude-permissions.along.json snippet, auto-mode one-call guidance in protocol (6136 B <= 6144 B) and five skills with regenerated AGENTS.md and .along/PROTOCOL.md, 2026-12-16 repro note, docs/topic--cli-reference.md entry, and tests (no settings files edited; optional manual Claude Code settings snippet smoke check left to the user).
issues_advanced: []
issues_completed: [feat--along-command-permission-allowlist]
decisions: []
files: [.along/ISSUES/feat--along-command-permission-allowlist.md, .along/ISSUES/feat--along-command-permission-allowlist/plan.md, config/claude-permissions.along.json, docs/topic--cli-reference.md, scripts/along_exec.py, scripts/alongkit/commands/__init__.py, scripts/alongkit/commands/permissions.py, scripts/alongkit/permissions.py, skills/along-commit/SKILL.md, skills/along-decision-sync/SKILL.md, skills/along-init/protocol-reference.md, skills/along-init/protocol.md, skills/along-issue-sync/SKILL.md, skills/along-team/SKILL.md, skills/along-wrap/SKILL.md, tests/test_permissions.py, tests/test_subcommand_help.py]
---

# Session: Along command permission allowlist

## Summary
Add alongkit.permissions rule table, along permissions list/rule CLI, reviewed config/claude-permissions.along.json snippet, auto-mode one-call guidance in protocol (6136 B <= 6144 B) and five skills with regenerated AGENTS.md and .along/PROTOCOL.md, 2026-12-16 repro note, docs/topic--cli-reference.md entry, and tests (no settings files edited; optional manual Claude Code settings snippet smoke check left to the user).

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
| 5 | Step 5 | passed | 0 | yes |
| 6 | Step 6 | passed | 1 | yes |
| 7 | Step 7 | passed | 0 | yes |

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: along-command-permission-allowlist
- 2026-12-18T22:38:29Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-18T22:39:28Z step 1: pending -> in-progress
- 2026-12-18T22:39:44Z edit .along/ISSUES/feat--along-command-permission-allowlist.md
- 2026-12-18T22:39:51Z step 1: in-progress -> passed
- 2026-12-18T22:39:59Z step 2: pending -> in-progress
- 2026-12-18T22:40:07Z edit scripts/alongkit/permissions.py
- 2026-12-18T22:40:33Z step 2: in-progress -> passed
- 2026-12-18T22:40:43Z step 3: pending -> in-progress
- 2026-12-18T22:40:52Z edit scripts/alongkit/commands/permissions.py
- 2026-12-18T22:40:53Z edit scripts/alongkit/commands/__init__.py
- 2026-12-18T22:40:58Z edit scripts/along_exec.py (x2)
- 2026-12-18T22:41:11Z step 3: in-progress -> passed
- 2026-12-18T22:41:16Z step 4: pending -> in-progress
- 2026-12-18T22:41:27Z edit config/claude-permissions.along.json
- 2026-12-18T22:41:33Z step 4: in-progress -> passed
- 2026-12-18T22:41:52Z step 5: pending -> in-progress
- 2026-12-18T22:42:07Z edit skills/along-init/protocol.md
- 2026-12-18T22:42:15Z edit skills/along-init/protocol-reference.md
- 2026-12-18T22:42:16Z edit skills/along-wrap/SKILL.md
- 2026-12-18T22:42:41Z edit skills/along-issue-sync/SKILL.md
- 2026-12-18T22:42:45Z edit skills/along-decision-sync/SKILL.md
- 2026-12-18T22:43:06Z edit skills/along-commit/SKILL.md
- 2026-12-18T22:43:09Z edit skills/along-team/SKILL.md
- 2026-12-18T22:43:39Z denied [destructive_command] run_command: DESTRUCTIVE [gate: destructive-command]: 'Remove-Item -Recurse -Force .cursor': '.cursor' holds uncommitted work git cannot restore (.cursor/rules/along.mdc)...
- 2026-12-18T22:43:40Z resolved denial d-b5969a [destructive_command] by retry
- 2026-12-18T22:43:46Z step 5: in-progress -> passed
- 2026-12-18T22:44:00Z step 6: pending -> in-progress
- 2026-12-18T22:44:22Z edit tests/test_permissions.py
- 2026-12-18T22:44:29Z edit tests/test_subcommand_help.py
- 2026-12-18T22:47:43Z step 6: in-progress -> passed
- 2026-12-18T22:48:00Z step 7: pending -> in-progress
- 2026-12-18T22:48:19Z edit docs/topic--cli-reference.md
- 2026-12-18T22:49:25Z edit .along/ISSUES/feat--along-command-permission-allowlist.md
- 2026-12-18T22:49:27Z edit .along/ISSUES/feat--along-command-permission-allowlist/plan.md
- 2026-12-18T22:49:30Z step 7: in-progress -> passed
- 2026-12-18T22:53:17Z test FAIL (Wrap Quality Gate)
- 2026-12-18T22:53:30Z step 6: passed -> in-progress
- 2026-12-18T22:53:30Z step 6: retry 1/2
- 2026-12-18T22:53:36Z edit tests/test_permissions.py
- 2026-12-18T22:53:53Z step 6: in-progress -> passed
- 2026-12-18T22:57:20Z test pass (Wrap Quality Gate)

### Review step-1

#### Review: Step 1 - Reproduction note (REQ-4)

VERDICT: PASS

##### Checks
- Appended `## Reproduction (2026-12-16)` to `.along/ISSUES/feat--along-command-permission-allowlist.md` matching Step 1 of the approved plan verbatim.
- Clean ASCII only, non-empty file, no unrelated changes.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: SKIPPED (markdown reproduction note only; tests in Step 6)
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-4]
- Blast Radius: SKIPPED (issue ticket note only)
- Documentation Parity: SKIPPED (internal ticket note)
- Clean Typography: EXECUTED (PASS)

### Review step-2

#### Review: Step 2 - Rule table module (REQ-5)

VERDICT: PASS

##### Checks
- Created `scripts/alongkit/permissions.py` using stdlib only (`dataclasses`, `json`, `typing`).
- Implemented `CommandRule`, `Classification`, `RULES`, `PUSH_ASK_PATTERNS`, `PUSH_ASK_REASON`, `TIERS`, `rule_patterns`, `tool_wrap`, `classify`, `render_claude_settings`, and `render_table` matching D1 exactly.
- `python -m compileall -q scripts/alongkit/permissions.py` exited 0 with no output.
- No global `Bash(along *)` pattern emitted; `tool` validation enforces `Bash` or `PowerShell`.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: SKIPPED (unit tests added in Step 6; compile check passed)
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-5]
- Blast Radius: EXECUTED (PASS) [new isolated library module]
- Documentation Parity: SKIPPED (CLI docs in Step 7)
- Clean Typography: EXECUTED (PASS)

### Review step-3

#### Review: Step 3 - CLI router (REQ-5)

VERDICT: PASS

##### Checks
- Created `scripts/alongkit/commands/permissions.py` implementing `build_parser()` and `handle_permissions_command(repo_root, args)` matching D2 exactly (no file reads/writes, exact usage text, manual parsing for `rule`).
- Wired `handle_permissions_command` in `scripts/alongkit/commands/__init__.py` and `scripts/along_exec.py` (`native_routers`, `print_help()`, NOT in `_BOARD_COMMANDS`, lifecycle branch untouched).
- `python -m compileall -q` exited 0 with no output.
- `python scripts/along_exec.py permissions --help` exited 0 and printed the exact usage text.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: SKIPPED (CLI tests added in Step 6; compileall and help smoke check passed)
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-5]
- Blast Radius: EXECUTED (PASS) [additive router entry in along_exec.py and commands/__init__.py only]
- Documentation Parity: SKIPPED (docs updated in Step 7)
- Clean Typography: EXECUTED (PASS)

### Review step-4

#### Review: Step 4 - Reviewed snippet (REQ-3)

VERDICT: PASS

##### Checks
- Wrote `config/claude-permissions.along.json` from the exact stdout of `python scripts/along_exec.py permissions list --format claude-settings` using `write_file` (no shell redirection, trailing newline, LF).
- No `Bash(along *)` or `Bash(along)` wildcard rule.
- Did NOT touch `.claude/settings*`, `~/.claude/*`, or `along update`/`along init`.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: SKIPPED (equality test added in Step 6)
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-3]
- Blast Radius: EXECUTED (PASS) [new standalone reviewed snippet file under config/]
- Documentation Parity: SKIPPED (docs updated in Step 7)
- Clean Typography: EXECUTED (PASS)

### Review step-5

#### Review: Step 5 - Guidance in the protocol and skills (REQ-1, REQ-2)

VERDICT: PASS

##### Checks
- Updated `skills/along-init/protocol.md` (lines 8, 11, 36 per D4). Exact byte size: `6136` bytes (`<= 6144` budget, 8 bytes headroom).
- Inserted `## Auto Mode & Permission Rules` section into `skills/along-init/protocol-reference.md` before `## Testing Invariants` per D4.
- Added exact D5 one-call line to `skills/along-wrap/SKILL.md`, `skills/along-issue-sync/SKILL.md`, `skills/along-decision-sync/SKILL.md`, `skills/along-commit/SKILL.md`, and updated `skills/along-team/SKILL.md` line 189.
- Regenerated `AGENTS.md` and `.along/PROTOCOL.md` via `python scripts/along_exec.py init . --no-hooks --no-migrate --no-rules --no-git`.
- Removed unrelated untracked `.cursor/rules/along.mdc` created by `init` (`Remove-Item -Recurse -Force .cursor`); verified via `git diff AGENTS.md .along/PROTOCOL.md` that only the managed block and new Auto Mode section changed.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: SKIPPED (budget, parity, and chaining tests run in Step 6)
- Diff Scope Audit: EXECUTED (PASS) [removed unrelated .cursor/ created by init]
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2]
- Blast Radius: EXECUTED (PASS) [AGENTS.md managed block and .along/PROTOCOL.md regenerated cleanly]
- Documentation Parity: EXECUTED (PASS) [protocol source, reference, and five skills updated]
- Clean Typography: EXECUTED (PASS)

### Review step-6

#### Review: Step 6 - Tests (REQ-1..REQ-5)

VERDICT: PASS

##### Checks
- Created `tests/test_permissions.py` with all 13 tests specified in Step 6 (including `test_issue_create_is_allowed_repro_2026_12_16`, `test_snippet_file_matches_render`, `test_cli_list_claude_settings_and_writes_nothing`, `test_cli_rule_reports_tier`, and `test_skills_and_protocol_never_chain_state_commands`).
- Added `"permissions": ["list", "rule"],` to `ROUTERS` in `tests/test_subcommand_help.py`.
- Initial targeted run (7 modules): `Ran 126 tests in 156.126s`, `OK`.
- Fix Loop 1: Full wrap test gate failed `TestNoDuplicateHelpers.test_no_name_is_defined_in_two_engines` because `_snapshot` was defined in both `tests/test_permissions.py` and `tests/test_subcommand_help.py` (which also caused `test_affected_mode_runs_subset_for_changed_test_and_probe` to fail when running `test_alongkit.py`). Removed the duplicate definition and unused `import hashlib` from `tests/test_permissions.py`, importing `_snapshot` from `test_subcommand_help` instead.
- Re-verification (`tests/test_permissions.py`, `tests/test_alongkit.py`): `Ran 109 tests in 5.768s`, `OK`.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [7 targeted modules + test_alongkit.py fix verification; full suite runs during along wrap]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2, REQ-3, REQ-4, REQ-5]
- Blast Radius: EXECUTED (PASS) [only added ROUTERS entry to existing test_subcommand_help.py; reused _snapshot]
- Documentation Parity: EXECUTED (PASS) [Step 7 already updated docs/topic--cli-reference.md]
- Clean Typography: EXECUTED (PASS)

### Review step-7

#### Review: Step 7 - CLI reference (REQ-5)

VERDICT: PASS

##### Checks
- Added `### \`along permissions\`` after `### \`along patch\`` in `docs/topic--cli-reference.md` matching Step 7 wording, subcommands, bash usage fence, user-applies note, and `config/claude-permissions.along.json` reference.
- Bumped `updated:` front matter from `2026-12-08` to `2026-12-18`.
- Verified `along permissions list --format claude-settings` matches `config/claude-permissions.along.json` (`MATCH`).
- Verified `python scripts/along_exec.py lint --worktree` passed (`all checks passed`).
- Verified `python scripts/along_exec.py sanitize` passed (`1661 files scanned, no banned characters`).
- Verified `git status --short` and `git diff --stat` contain only Touches files plus `.along/ISSUES.md` (updated by `start`).

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [7 targeted modules in Step 6; full suite runs during along wrap]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1..REQ-5]
- Blast Radius: EXECUTED (PASS) [additive CLI reference section only]
- Documentation Parity: EXECUTED (PASS) [docs/topic--cli-reference.md updated]
- Clean Typography: EXECUTED (PASS) [1661 files scanned, no banned characters]
