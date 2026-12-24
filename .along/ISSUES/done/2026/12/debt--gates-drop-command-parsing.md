---
protocol: along
protocol_version: "4.9.1"
slug: gates-drop-command-parsing
type: debt
status: done
completed: 2026-12-23
priority: high
created: 2026-12-23
updated: 2026-12-23
agent: claude-code
tags: [gates, simplification]
blocked_by: []
related: [feat--gate-denial-lifecycle]
plan_status: approved
---

# Gates stop reading shell command text: drop command parsing, keep result-based checks

## Problem

What a shell command will do is not decidable from its text (scripts, aliases, variables, wrappers, quoting). Every runtime gate that reads the command string has both failure modes: false positives (2026-12-23: `entity_deletion_protection` held `along commit "... rm -rf ~ ..." --paths .along/ISSUES/...` because `rm -rf` sat inside the quoted commit message, and the denial then blocked a wrap) and misses (`rm` inside a script, `python -c "shutil.rmtree(...)"`, `find -delete`). Each fix adds parsing (`sh -c` unwrapping, `cd` tracking, `~` and `$env:` expansion) without closing the gap; the flaky `test_destructive_command` (`bug--destructive-test-home-dependent`, HOME-dependent `~` expansion) is a symptom. ADR-2026-10-17 (gates-judge-results-not-commands) already moved the plan gate to results but kept a list of command-text gates; the user decided (2026-12-23) to drop command-text analysis entirely.

Inventory (2026-12-23, `scripts/alongkit/hooks/`), with what stays after removal:

| Place | Gate | Stays / replacement |
|---|---|---|
| `check_commit_issue_binding` (runtime) | commit_issue_binding | commit-msg hook, `along commit`, CI (`gitgates.check_message`) |
| `check_staged_conflict_markers` (runtime) | commit_no_conflict_markers | pre-commit `gitgates.check_diff`, CI |
| `check_ai_coauthor` handler | commit_no_ai_coauthor | dead in hook mode (`enforcement: [git, ci]`); `gitgates.check_message` |
| `check_head_switch` + `headswitch.py` | head_switch_protection | `head_switch_drift` (recorded vs current branch; Stop warn, commit refuse) |
| `check_approval_record_shell_write` | require_plan_approval (shell branch) | Stop `_revoke_forged_approval`, `_unlogged_plan_approvals`; file-tool path check |
| `check_worktree_env_readiness` shell branch | worktree_env_readiness | file-tool path and process cwd branches |
| `record_tool_activity` test-runner detection | feeds test_before_stop | `testruns.green_run_for(tree_hash)` recorded by `test.py`, commit, wrap |
| `check_entity_deletion_protection` shell branch | entity_deletion_protection | file-delete tools and `DeletedFiles` stay; NEW pre-commit/CI check (no git/ci check exists today despite `enforcement: [runtime, git, ci]`) |
| `check_cli_safety`, `CliSafetyGate` | cli_safety | rule text stays in AGENTS.md / PROTOCOL.md, no gate |
| `check_destructive_command` + `deletion.py` | destructive_command | runtime permissions and container (ADR docker-isolation-now-gvisor-later) |
| `escalation.classify_escalation` | autonomous escalation | environment: no publish credentials in the container, remote branch protection |
| `containment.shell_read_paths` | workspace_containment (shell-read) | file/search/read tool paths stay; runtime sandbox / deny rules |

Stays as is: the Codex `apply_patch` parser (`patchparse.py`, an exact format for a file tool delivered through the shell), command text in the audit log and the denial digest (records, not decisions).

Supersedes `bug--entity-deletion-gate-quoted-text` (that ticket proposed better parsing; the fix is to stop parsing).

## Requirements
- REQ-1: No runtime gate MUST read the command text of a shell tool event to decide allow / ask / deny / warn. The only exception is an exact tool format delivered through the shell (Codex `apply_patch`).
- REQ-2: `commit_issue_binding` and `commit_no_conflict_markers` MUST run only at git and CI layers; the runtime handlers and their `CommandLine` matchers are removed; `check_ai_coauthor` is removed.
- REQ-3: `cli_safety`, `destructive_command`, `head_switch_protection` and the autonomous command escalation classifier MUST be removed with their modules (`deletion.py`, `headswitch.py`, `shellwrite.py`, and `shellparse.py` once unused); `head_switch_drift` stays.
- REQ-4: The shell branches of `entity_deletion_protection`, `require_plan_approval` (approval-record shell writes), `worktree_env_readiness` and `workspace_containment` (shell-read) MUST be removed; their file-tool and result-based branches stay.
- REQ-5: Deleting an issue, ADR or milestone file MUST be refused at pre-commit and in CI from the staged / committed diff (a move into `done/`, an `along issue rename` / `supersede` and ADR supersession stay allowed).
- REQ-6: `test_before_stop` MUST decide only from recorded test runs (`testruns`), not from detecting test commands.
- REQ-7: A repository whose config or profile names a removed gate id MUST keep working (ignored with one `along doctor` warning), not fail.
- REQ-8: AGENTS.md core, `.along/PROTOCOL.md` and `docs/` MUST stop naming removed gates; the rules they carried stay as plain rules where still wanted (file content via file tools, no global installs, branch switch only on request).
- REQ-9: A new ADR MUST supersede ADR-2026-10-17 points 1 and 3 and record REQ-1.

## Acceptance Criteria
- [x] Test: a sweep of shell commands (deletes, heredocs, `git checkout`, `git push --force`, `cat` of a secret path, a quoted `rm -rf` in a commit message) through `HookEngine` yields no deny / ask / warn
- [x] Test: pre-commit and CI refuse a staged deletion of `.along/ISSUES/<key>.md`; a move into `done/` passes
- [x] Test: `test_before_stop` passes after a recorded green run and holds after an edit with no run
- [x] Test: a config naming a removed gate id loads; `along doctor` warns once
- [x] Removed gates absent from `default_gates.yaml`, AGENTS.md core, PROTOCOL.md and docs
- [x] ADR recorded
- [x] Automated tests passing
