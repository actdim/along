---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-23
slug: gates-drop-command-parsing
agent: claude-code
branch: main
commit: 842e3f34
summary: 'Gates never read shell command text: cli_safety, destructive_command, head_switch_protection, the escalation classifier and all shell branches removed; commit gates at git/CI; entity deletion by key continuity at commit; test_before_stop by run records; removed ids tolerated.'
issues_advanced: []
issues_completed: [debt--gates-drop-command-parsing]
decisions: [ADR-2026-12-23--gates-never-read-command-text]
files: [.along/DECISIONS/ADR-2026-10-17--gates-judge-results-not-commands.md, .along/scripts/test.py, CHANGELOG.md, scripts/alongkit/commands/doctor.py, scripts/alongkit/commands/ops.py, scripts/alongkit/gitgates.py, scripts/alongkit/hooks/config.py, scripts/alongkit/hooks/containment.py, scripts/alongkit/hooks/declarative.py, scripts/alongkit/hooks/engine.py, scripts/alongkit/hooks/escalation.py, scripts/alongkit/hooks/gates.py, scripts/alongkit/hooks/predicates.py, scripts/alongkit/lifecycle.py, scripts/alongkit/session.py, scripts/alongkit/testruns.py, skills/along-init/protocol-reference.md, tests/test_acp_escalation.py, tests/test_declarative_gates.py, tests/test_git_gate_enforcement.py, tests/test_head_switch_drift.py, tests/test_hook_activation.py, tests/test_hooks_core.py, tests/test_hooks_pi.py, tests/test_lifecycle_test_evidence.py, tests/test_no_command_parsing.py, tests/test_removed_gates.py, tests/test_session_records.py, tests/test_subagent_denials.py, tests/test_test_gate_records.py]
---

# Session: Gates drop command parsing

## Summary
Gates never read shell command text: cli_safety, destructive_command, head_switch_protection, the escalation classifier and all shell branches removed; commit gates at git/CI; entity deletion by key continuity at commit; test_before_stop by run records; removed ids tolerated.

## Decisions
- [ADR-2026-12-23--gates-never-read-command-text]

## Blackboard Record

Execution mode: role-based; plan revision 2; approved: true.

| Step | Title | Status | Retries | Review |
| --- | --- | --- | --- | --- |
| 1 | Step 1 | passed | 0 | yes |
| 2 | Step 2 | passed | 0 | yes |
| 3 | Step 3 | passed | 0 | yes |
| 4 | Step 4 | passed | 0 | yes |
| 5 | Step 5 | passed | 0 | yes |
| 6 | Step 6 | passed | 0 | yes |
| 7 | Step 7 | passed | 0 | yes |
| 8 | Step 8 | passed | 0 | yes |
| 9 | Step 9 | passed | 0 | yes |
| 10 | Step 10 | passed | 0 | yes |

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: gates-drop-command-parsing
- 2026-12-23T10:54:11Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-23T10:54:49Z step 1: pending -> in-progress
- 2026-12-23T10:55:46Z edit .along/DECISIONS/ADR-2026-10-17--gates-judge-results-not-commands.md (x2)
- 2026-12-23T10:56:06Z step 1: in-progress -> passed
- 2026-12-23T10:56:08Z step 2: pending -> in-progress
- 2026-12-23T10:58:08Z edit scripts/alongkit/gitgates.py (x5)
- 2026-12-23T10:58:51Z edit tests/test_git_gate_enforcement.py
- 2026-12-23T10:59:19Z edit scripts/alongkit/gitgates.py
- 2026-12-23T10:59:22Z edit tests/test_git_gate_enforcement.py
- 2026-12-23T10:59:42Z edit scripts/alongkit/gitgates.py
- 2026-12-23T11:04:36Z step 2: in-progress -> passed
- 2026-12-23T11:04:38Z step 3: pending -> in-progress
- 2026-12-23T11:05:38Z edit scripts/alongkit/hooks/declarative.py (x3)
- 2026-12-23T11:05:41Z edit scripts/alongkit/hooks/config.py
- 2026-12-23T11:05:48Z edit scripts/alongkit/hooks/declarative.py
- 2026-12-23T11:06:18Z edit scripts/alongkit/session.py (x2)
- 2026-12-23T11:07:18Z edit scripts/alongkit/commands/doctor.py (x2)
- 2026-12-23T11:07:59Z edit tests/test_removed_gates.py
- 2026-12-23T11:08:48Z step 3: in-progress -> passed
- 2026-12-23T11:08:51Z step 4: pending -> in-progress
- 2026-12-23T11:11:41Z edit tests/test_git_gate_enforcement.py
- 2026-12-23T11:12:03Z edit scripts/alongkit/commands/doctor.py (x2)
- 2026-12-23T11:13:27Z step 4: in-progress -> passed
- 2026-12-23T11:13:29Z step 5: pending -> in-progress
- 2026-12-23T11:14:31Z edit scripts/alongkit/hooks/escalation.py (x2)
- 2026-12-23T11:14:56Z edit scripts/alongkit/hooks/engine.py
- 2026-12-23T11:16:26Z edit scripts/alongkit/hooks/gates.py
- 2026-12-23T11:16:46Z edit tests/test_head_switch_drift.py
- 2026-12-23T11:17:35Z edit tests/test_hooks_core.py
- 2026-12-23T11:18:18Z edit tests/test_hook_activation.py
- 2026-12-23T11:19:05Z edit tests/test_hooks_core.py
- 2026-12-23T11:19:44Z edit scripts/alongkit/commands/ops.py
- 2026-12-23T11:19:51Z step 5: in-progress -> passed
- 2026-12-23T11:19:53Z step 6: pending -> in-progress
- 2026-12-23T11:22:17Z edit scripts/alongkit/hooks/containment.py
- 2026-12-23T11:23:17Z edit scripts/alongkit/hooks/predicates.py
- 2026-12-23T11:26:44Z step 6: in-progress -> passed
- 2026-12-23T11:26:46Z step 7: pending -> in-progress
- 2026-12-23T11:29:15Z edit scripts/alongkit/testruns.py (x3)
- 2026-12-23T11:30:37Z edit scripts/alongkit/hooks/predicates.py
- 2026-12-23T11:32:00Z edit scripts/alongkit/lifecycle.py (x3)
- 2026-12-23T11:32:57Z edit .along/scripts/test.py (x5)
- 2026-12-23T11:36:09Z edit tests/test_hooks_pi.py
- 2026-12-23T11:36:12Z edit tests/test_acp_escalation.py
- 2026-12-23T11:36:15Z edit tests/test_session_records.py
- 2026-12-23T11:36:18Z edit tests/test_hooks_core.py
- 2026-12-23T11:36:52Z edit tests/test_declarative_gates.py (x2)
- 2026-12-23T11:37:37Z edit tests/test_lifecycle_test_evidence.py (x3)
- 2026-12-23T11:38:35Z edit tests/test_test_gate_records.py
- 2026-12-23T11:43:36Z edit tests/test_lifecycle_test_evidence.py
- 2026-12-23T11:43:39Z edit tests/test_test_gate_records.py
- 2026-12-23T11:46:16Z edit skills/along-init/protocol-reference.md (x5)
- 2026-12-23T11:50:35Z edit CHANGELOG.md
- 2026-12-23T11:53:24Z edit tests/test_subagent_denials.py
- 2026-12-23T11:55:02Z step 7: in-progress -> passed
- 2026-12-23T11:55:04Z step 8: pending -> in-progress
- 2026-12-23T11:55:06Z step 8: in-progress -> passed
- 2026-12-23T11:55:09Z step 9: pending -> in-progress
- 2026-12-23T11:56:22Z edit tests/test_no_command_parsing.py
- 2026-12-23T11:57:28Z step 9: in-progress -> passed
- 2026-12-23T11:57:31Z step 10: pending -> in-progress
- 2026-12-23T12:07:18Z test FAIL (Pre-Commit Quality Gate)
- 2026-12-23T12:12:11Z test FAIL (Pre-Commit Quality Gate)
- 2026-12-23T12:19:10Z test pass (Pre-Commit Quality Gate)
- 2026-12-23T12:25:45Z test pass (Pre-Commit Quality Gate)
- 2026-12-23T12:27:08Z step 10: in-progress -> passed

### Review step-1

#### Review: Step 1 - ADR

VERDICT: PASS

- ADR-2026-12-23--gates-never-read-command-text created via `along decision create`; restates the surviving points 2, 4, 5, 6, 7 of ADR-2026-10-17 (whole supersession, as the plan requires).
- ADR-2026-10-17 marked `status: superseded`, `superseded_by: gates-never-read-command-text`, status line updated, same form as earlier superseded ADRs; body untouched.
- `along decision sync`: CONSTRAINTS.md lists the new ADR, no longer the superseded one.
- No head-switch or escalation-list ADR exists to amend (grep of `.along/DECISIONS/`); ADR-2026-12-09 (ACP bridge) keeps "ACP permission requests are routed into the same escalation channel", the transport stays, so it is not amended.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: SKIPPED (no code change in this step)
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-9]
- Blast Radius: SKIPPED (decision records only)
- Documentation Parity: EXECUTED (PASS) [docs/decisions synced by the CLI]
- Clean Typography: EXECUTED (PASS)

### Review step-10

#### Review: Step 10 - verify

VERDICT: PASS

- Full suite through `python .along/scripts/test.py`: 2869 passed, 24 skipped (twice; the commit gate ran it again on the final tree and recorded it green). Hermeticity alarms during runs came from my own ticket edit and from a parallel session creating `spike--strata-vs-llamacpp-speed` in the shared checkout; the commit waited for that session to go quiet and left its files out.
- `along doctor`: no `removed-gate` or `git-hooks` warning; remaining warnings are pre-existing (merge drivers, release tags). `along hook verify`: PASSED. `along lint` and `along lint --ci`: clean. `along sanitize`: no banned characters.
- Provenance drift from the AGENTS.md / README.md changes reviewed (no stale content in domain-model, setup-and-workflow, architecture) and accepted with `Doc-Provenance` trailers.
- Commit 842e3f34 via `along commit -i gates-drop-command-parsing`. Tooling note: `along commit --paths` cannot take files already deleted in the index (pathspec error) and refuses them outside `--paths`; worked around by unstaging the deletions and passing them in `--paths`.
- Acceptance criteria ticked.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [python .along/scripts/test.py, full]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1..REQ-8]
- Blast Radius: DEGRADED (PASS) [static search]
- Documentation Parity: EXECUTED (PASS)
- Clean Typography: EXECUTED (PASS)

### Review step-2

#### Review: Step 2 - entity deletion by result

VERDICT: PASS

- `gitgates.check_entity_deletions(repo_root, layer, base, target=None)`, active only when `entity_deletion_protection` is enforced at the layer; wired into `check_pre_commit` (base HEAD, index) and `check_ci` (range base..HEAD). `along commit` and `along gates check` share these entry points.
- Protected: issue tickets (`ISSUES/<key>.md`, `ISSUES/done/<key>.md`), ADR and milestone records in every context root; plan.md and session logs are not (session logs have their own gate).
- Allowed by facts of what the engine leaves, checked against `entities/mutation.py`:
  - key continuity `ISSUES/` <-> `ISSUES/done/` (issue done, reopen, supersede; `issue done` writes + `os.remove`, so `--no-renames` D + A is handled);
  - rename: an added ticket of the same context with the same body (`rename_issue` keeps the body, rewrites front matter);
  - `along issue delete`: no commit up to base mentions the slug and no tracked `.along/` file names the key (the facts `delete_issue` itself requires);
  - CI: `Along-Bypass:` trailer for this gate (`_is_change_authorized`, generalised from the session-record check; session behaviour unchanged).
- Tests `TestEntityDeletionByDiff` (6): git rm of open ticket / ADR / nested ticket refused; done ticket refused; move into done with rewritten front matter passes; engine rename, supersede, delete pass; CI delete-then-restore passes, a real delete is refused, a bypass trailer authorises; disabled gate reports nothing.
- Real history: `along gates check --ci` over HEAD~800..HEAD reports no entity-deletion violation.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [test_git_gate_enforcement, test_session_records: 79 passed]
- Diff Scope Audit: EXECUTED (PASS) [gitgates.py, tests/test_git_gate_enforcement.py]
- Requirement Traceability: EXECUTED (PASS) [REQ-5]
- Blast Radius: DEGRADED (PASS) [static search: callers of check_pre_commit / check_ci / _is_session_change_authorized]
- Documentation Parity: SKIPPED (docs in step 8)
- Clean Typography: EXECUTED (PASS)

### Review step-3

#### Review: Step 3 - removed gate ids tolerated

VERDICT: PASS

- `hooks/declarative.py`: `REMOVED_GATE_IDS` (cli_safety, destructive_command, head_switch_protection -> ADR-2026-12-23--gates-never-read-command-text), `is_removed_gate`. `load_gate_entries` skips a removed id in any file but the built-in catalogue (the catalogue still carries them until step 5), and an entry whose handler cannot be imported (`ImportError`, `AttributeError`) is skipped with the existing "Skipping invalid gate entry" warning.
- `hooks/config.py`: a `hooks.gates` mode for a removed id is ignored.
- `commands/doctor.py`: `removed_gate_references` + `_doctor_removed_gate_checks`: one `[WARN: removed-gate]` per id and file (repo config, host config, repo gates.yaml), naming the ADR.
- `session.denial_status`: a non-resolved denial of a removed gate settles as `resolved`, `via: gate-removed` (`DENIAL_VIA_GATE_REMOVED`); Stop (`session_denials`), wrap and closeout (`denial_blockers`) all read `denial_status`, so all three release it.
- Shell-branch denials (step 6 gates): `_resolve_retried_denials` settles a denial when the same target digest passes later; once step 6 lands, a rerun of the same command passes and settles it. No extra path added.
- `gatestats` does not consult the catalogue; removed ids still render.
- Tests `tests/test_removed_gates.py` (7) pass; anti-silent-fallback, declarative gates, doctor, profiles, hooks core: 110 passed.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [targeted suites]
- Diff Scope Audit: EXECUTED (PASS) [declarative.py, config.py, doctor.py, session.py, tests/test_removed_gates.py]
- Requirement Traceability: EXECUTED (PASS) [REQ-9]
- Blast Radius: DEGRADED (PASS) [static search: load_gate_entries callers (config profiles, gitgates._definitions), denial_status callers]
- Documentation Parity: SKIPPED (docs in step 8)
- Clean Typography: EXECUTED (PASS)

### Review step-4

#### Review: Step 4 - commit gates at git / CI only

VERDICT: PASS

- `default_gates.yaml`: `commit_issue_binding` is `[git, ci]` with the `regex_match` rule only (`field: message` as a label; comment says the git layer applies it to the commit message); `commit_no_conflict_markers` and `commit_no_ai_coauthor` are `[git, ci]` with no rule and no handler (the loader accepts a gate without rules).
- `predicates.py`: deleted `GIT_COMMIT_RE`, `_COMMIT_ALL_FLAG`, `_COMMIT_MSG_FILE_RE`, `_COMMIT_VALUE_FLAGS`, `_COMMIT_SHORT_VALUE_FLAGS`, `_has_commit_all_flag`, `_extract_git_commit_invocations`, `_run_git_diff_for_commit`, `check_commit_issue_binding`, `check_staged_conflict_markers`, `check_ai_coauthor`. Kept `find_added_conflict_markers`, `_CONFLICT_MARKER_LINE`. `_SHELL_LEAD_KEYWORDS`, `_SHELL_WRAPPER_NAMES`, `_ENV_ASSIGNMENT_RE`, `_extract_nested_shell_script` still have a caller (`headswitch.py`) and go in step 5; `_CD_COMMANDS` goes in step 6.
- `along doctor`: `[WARN: git-hooks]` when the pre-commit / commit-msg hooks are missing and a commit gate is enabled (D3).
- Tests: every yaml id loads; enforcement matrix `[git, ci]` for the three; `check_message` refuses unbound / AI-trailer messages at git and CI; `check_diff` refuses staged markers; raw `git commit` events pass the engine. Runtime-hook cases of `test_conflict_marker_gate.py` and `test_ai_coauthor_attribution.py` replaced; `TestCommitGateSharedPatternAndShapes` replaced by `TestCommitGatesAtGitAndCiOnly`.
- 73 + 32 passed (git gates, declarative, coauthor, conflict markers, doctor, traceability).

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [targeted suites]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-2]
- Blast Radius: DEGRADED (PASS) [repo-wide grep of removed symbols: only docs and history mention them; docs in step 8]
- Documentation Parity: SKIPPED (step 8)
- Clean Typography: EXECUTED (PASS)

### Review step-5

#### Review: Step 5 - remove command gates

VERDICT: PASS

- `hooks/escalation.py`: `classify_escalation`, `_is_git_push_default_branch`, `_is_tag_or_release`, `_is_package_publish`, `_is_deploy`, `OP_*`, `DEFAULT_BRANCHES`, `ALL_ESCALATION_OPERATIONS` deleted (no caller outside the module: telegram/daemon grep empty); `deletion` / `shellparse` / `SHELL_TOOLS` imports gone. Kept: handlers, `route_escalation`, `record_escalation_outcome`, file escalations, timeouts, `withdraw_escalation`. Module docstring states the classifier was removed.
- `hooks/engine.py`: the autonomous classify-and-route block and its import deleted.
- `cli_safety`: yaml entry, `check_cli_safety`, `DANGEROUS_CLI_PATTERNS`, `PipGlobalInstallMatcher`, `_is_pip_install_words`, `CliSafetyGate` (+ export in `hooks/__init__.py`, docstring line and import in `gates.py`) deleted.
- `destructive_command`: yaml, `check_destructive_command`, `hooks/deletion.py` deleted. `head_switch_protection`: yaml, `check_head_switch`, `hooks/headswitch.py` deleted; with them `_SHELL_LEAD_KEYWORDS`, `_SHELL_WRAPPER_NAMES`, `_ENV_ASSIGNMENT_RE`, `_extract_nested_shell_script` (last caller was headswitch). Kept `head_switch_drift`, `session.branch_drift`, `gitgates.check_branch_drift`.
- `along run` help: gates judge results, never the command text.
- `shellwrite.py`, `shellparse.py`, `_command_base_cwd`, `_CD_COMMANDS`: still used by step-6 branches; removed there.
- Tests: deleted `test_cli_safety_patterns.py`, `test_destructive_command.py`, `test_head_switch_gate.py` (drift cases moved to new `test_head_switch_drift.py`); `test_hooks_core.py` mode/audit tests re-pointed to a stub write gate, plus "shell command text is not judged"; `test_autonomous_gate_profile.py` escalation class re-pointed to the transport and "no escalation from command text"; `test_hook_activation.py` context test uses a projection write; `test_error_handling_and_io.py`, `test_declarative_gates.py` imports fixed. 284 passed over the affected suites.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [targeted suites]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-3]
- Blast Radius: DEGRADED (PASS) [repo-wide grep of each removed symbol; pyflakes on touched modules]
- Documentation Parity: SKIPPED (step 8)
- Clean Typography: EXECUTED (PASS)

### Review step-6

#### Review: Step 6 - remove shell branches

VERDICT: PASS

- `entity_deletion_protection`: shell branch, `_ENTITY_DIR_PATTERN`, `_SHELL_DELETION_CMD_RE` deleted; delete tools and `DeletedFiles` kept; yaml `tools` lose the shell tools. A Codex shell `apply_patch` delete still reaches the gate as `patch_file` (engine embedded-patch path) - tested end to end through `along_hook.py --runtime codex`; a plain `rm -rf` of the same path is not read.
- `require_plan_approval`: `check_approval_record_shell_write`, its call, `_APPROVAL_RECORD_SHELL_RE`, `_PWSH_RECORD_WRITERS`, `_DOTNET_IO_WRITE`, `_INLINE_INTERPRETER_RE`, `_extract_approval_record_token` deleted; shell tools keep the `_extract_target_files` check and target loop (embedded patches); Stop branch untouched. Finding: `_approved_since` trusts any `approve` line in the event ledger, so one appended from the shell is not detected; recorded as a known gap in the ADR consequences (no parsing added).
- `worktree_env_readiness`: yaml tools without shell tools; command branch, `_is_recovery_command`, `_effective_command_dir`, `_CD_COMMANDS` deleted; the gate judges write targets, else the process cwd.
- `workspace_containment`: `shell_read_paths`, its call in `violations`, `SHELL_READ_COMMANDS`, `COMMAND_ARG_KEYS`, `_PATH_VALUE_FLAGS`, `_SHELL_ENV_VARS`, env regexes, `_expand_env_refs`, the `env` parameter, `__all__` names and the `shell-read` label deleted; `Cwd` handling in `touched_paths` kept (tested: Cwd in a package cache is still held).
- `shellparse.py`, `shellwrite.py`, `_command_base_cwd` deleted (grep: no caller). `_extract_command` stays only for the test-run detection removed in step 7.
- Tests: shell-guard tests in `test_autonomous_gate_profile.py` replaced by "not read up front" (Stop revocation tests kept); `test_declarative_gates.py` shell deletion cases assert None, including a quoted `rm -rf .along/ISSUES/...` in a commit message; `test_worktree.py` test_16 via the catalogue gate (shell commands pass, a write is held with the mklink remediation), test_20 dropped; `test_workspace_containment.py` shell cache reads replaced; `test_shell_classification.py` parser unit tests dropped (result tests kept); Codex test re-pointed. 256 passed.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [targeted suites]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-4, REQ-6]
- Blast Radius: DEGRADED (PASS) [grep of every removed symbol over scripts and tests; pyflakes]
- Documentation Parity: SKIPPED (step 8)
- Clean Typography: EXECUTED (PASS)

### Review step-7

#### Review: Step 7 - test runs by record only

VERDICT: PASS

- `testruns`: `record_run(..., started=)` (UTC ISO with microseconds, default now); `MODE_DOC`, `MODE_TARGETED`; `now_iso`, `parse_time`, `run_started` (`started`, else `ts` of old records), `context_roots` (start roots and the contexts above them), `runs_since` (strictly after: Windows gives an edit and a run one clock reading about 15 ms wide, found by a flaky test; a run that may have started before the edit does not count). `covers_run` returns False for `doc` / `targeted` against any requirement (pinned by a test), so `green_run_for` never takes them.
- Recorders pass `started` taken before the tree hash: `lifecycle.run_lifecycle_command` (new `run_args`; `recorded_test_mode` records `--doc` as `doc`, a target / `-k` / `--unit` as `targeted`, never under the policy mode - the bug the plan asked to check was real: `along test tests/x.py` was recorded as a full run), `gates.py` (commit, wrap), `.along/scripts/test.py` (every run recorded, red ones in the xdist path too; tree hashed before the run), the scaffolded `VERIFIED_HOOK_TEMPLATE` (best effort through `alongkit` when importable). `along_exec` forwards `run_args`.
- `check_test_before_stop`: unbound and `tests: none` pass; records after the last edit decide (covering or `targeted`, any result, D1/D2); a non-covering record names its mode and the required one; `count_docs` takes `doc`, `targeted` or covering records after the doc edit; `green_run_for(tree)` still passes; `edited_files` cleared when a covering run is found. New Stop message "No test run is recorded after the last edit (files)".
- `record_tool_activity`: `LIFECYCLE_TEST_PATTERNS`, `TEST_COMMAND_PATTERNS`, mode/scope regexes, raw-runner notice, `_extract_command`, `has_lifecycle_test_hook` deleted; `shell_pending` snapshot and `turn_writes` kept; trace defaults drop `last_test_time` (old traces read fine).
- `commands/session.py:_tests_evidence_line`: second branch reads records after the last edit.
- Tests: new `tests/test_test_gate_records.py` (19: each case of the plan list, incl. same-reading order by `started`, old `ts` records, nested context, raw command alone held, lifecycle and scaffolded hook record `targeted`); `test_lifecycle_test_evidence.py`, `test_declarative_gates.py`, `test_hook_activation.py` (notice format kept with a constructed notice), `test_hooks_core.py`, `test_hooks_pi.py`, `test_acp_escalation.py`, `test_session_records.py` re-pointed. Stability: 8 consecutive parallel runs green.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [targeted suites; full suite run, failures fixed in steps 8-9]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-5]
- Blast Radius: DEGRADED (PASS) [grep of record_run, trace keys and removed patterns over scripts, tests, .along/scripts]
- Documentation Parity: EXECUTED (PASS) [step 8]
- Clean Typography: EXECUTED (PASS)

### Review step-8

#### Review: Step 8 - protocol and docs

VERDICT: PASS

- `skills/along-init/protocol.md` (core, 6097 of 6144 bytes): `[gate: head-switch-protection]` dropped from the branch line; the `cli_safety` line kept as a plain rule. `protocol-reference.md`: branch section without the gate and pointing to the drift check; approval integrity names the unauthenticated ledger gap; the escalation list replaced by "no command is classified from its text"; file-content rule without gate tag; new "Stop Gate By Record" invariant. `AGENTS.md` and `.along/PROTOCOL.md` refreshed with `along init --no-rules --no-git --no-hooks --no-migrate`; the `.along/config.yaml` and `.cursor/rules/along.mdc` it created were removed.
- `docs/topic--runtime-hooks-and-gates.md`: topology diagram, 2.2 (no `CliSafetyGate`), gate counts (34; 14 git/CI-only; 20 runtime), commit co-author row (`gitgates.check_message`), shell parsing line, activity trace / test-by-record text, 2.11 rewritten as "No Command Is Read" (what judges instead, known gaps), 2.11a drift only, 2.12 shell reads, audit table rows, tags and sources.
- `docs/topic--declarative-gates-and-traceability.md`: counts, diagram cells, items 1, 2, 4, 8, 13, branch-gate paragraph, predicate list, `record_tool_activity`. `docs/topic--cli-reference.md` (`along run`), `docs/topic--troubleshooting.md`, `docs/topic--system-comparisons.md`, `skills/along-team/SKILL.md`, `README.md` and `.along/VISION.md` counts. No doc touched has `write_policy: manual` except the protocol reference sources, which change under this issue as the plan states.
- ADR consequences amended with the ledger gap (both copies), `along decision sync` run.
- `CHANGELOG.md`: Breaking Changes entry (Removed / Changed commit gates and entity deletion / test gate by record).
- `along hook verify`: PASSED (clean bi-directional contract). `tests/test_docs.py`, `tests/test_scaffold_profiles.py`, `tests/test_gates_traceability.py` green after updating expected tags and counts.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [test_docs, test_scaffold_profiles, test_gates_traceability]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-7]
- Blast Radius: DEGRADED (PASS) [grep of removed ids over *.md, yaml, json, ts]
- Documentation Parity: EXECUTED (PASS)
- Clean Typography: EXECUTED (PASS) [along sanitize in step 10]

### Review step-9

#### Review: Step 9 - tests

VERDICT: PASS

Rule applied: a test is deleted only when the behaviour it asserts is removed by a REQ; a test that used a removed gate as a vehicle is re-pointed to a surviving gate.

Deleted (behaviour removed): `tests/test_destructive_command.py`, `tests/test_cli_safety_patterns.py`, `tests/test_head_switch_gate.py` (drift cases first moved to the new `tests/test_head_switch_drift.py`), the parser unit tests of `tests/test_shell_classification.py` (5; result tests kept), the classifier cases of `tests/test_autonomous_gate_profile.py` (transport tests kept), the shell approval-record guard tests (replaced by "not read up front"; Stop revocation kept), `test_worktree.py` test_20.

Re-pointed or rewritten (per file): `test_ai_coauthor_attribution` 1 (gitgates.check_message), `test_conflict_marker_gate` 1 (gitgates.check_diff), `test_declarative_gates` 3 (commit gates at git/CI, shell deletes pass, Stop by record), `test_docs` 3 (gate counts, no `cli_safety` badge), `test_gate_friction` 1, `test_hook_audit_guard` 1, `test_hooks_audit_scrubbing` 4, `test_subagent_denials` 2 (labels and the denial vehicle moved to `projection_protection`), `test_git_gate_enforcement` 1 (catalogue) + 6 new, `test_hook_activation` 2, `test_hooks_codex` 1 (shell apply_patch delete held, rm not read), `test_hooks_core` 3, `test_hooks_claude` 2 -> 1, `test_hooks_generic` 2, `test_hook_manifest_coverage` 1, `test_hooks_pi` 1, `test_acp_escalation` 1, `test_session_records` 1, `test_scaffold_profiles` 1 (core tag list), `test_workspace_containment` 3 -> 1, `test_worktree` 1, `test_lifecycle_test_evidence` 5. Kept unchanged: `test_session_ledger_dirs` (its trace fixture with `last_test_time` checks that old traces still read).

New: `tests/test_no_command_parsing.py` - (a) 15 commands (deletes, heredoc, inline writer, checkout / switch, force push, reset --hard, publish, global install, secret read, a quoted `rm -rf` in an `along commit` message, a raw `git commit`, a raw `pytest`) x 2 shell tools x 3 profiles x interactive / autonomous through `HookEngine`: allow, no notice; (b) static AST scan of `scripts/alongkit/hooks/*.py` (adapters and `patchparse` excluded): command keys read only by `config.audit_target` and the escalation request record; deleted modules absent; no catalogue gate matches `CommandLine` or carries a removed id. Also new in earlier steps: `test_removed_gates.py`, `test_head_switch_drift.py`, `test_test_gate_records.py`.

Must-not-regress table: every guard exists and is green (Codex patch path, containment untouched, forged approval revoked at Stop, wrap plan check, denial settlement incl. `gate-removed`, verify policy coverage, nested record lookup, worktree repair from the shell, stale ids skipped, projection checks, drift, redaction).

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [targeted; full suite in step 10]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-8]
- Blast Radius: DEGRADED (PASS) [grep of removed names over tests/]
- Documentation Parity: SKIPPED (no public interface changes in this step)
- Clean Typography: EXECUTED (PASS)
