---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-08
slug: pi-harness-support
agent: antigravity
branch: main
commit: 5c9cc62
summary: Integrate Pi coding agent runtime, skill installer, and extension hook bridge
milestone: v5.2.0-external-harness-expansion
issues_advanced: []
issues_completed: [feat--pi-harness-support]
decisions: []
files: [.along/ISSUES/feat--pi-harness-support.md, README.md, docs/topic--architecture.md, docs/topic--multi-runtime-orchestration.md, docs/topic--runtime-hooks-and-gates.md, docs/topic--setup-and-workflow.md, install.bat, install.ps1, install.sh, scripts/along_hook.py, scripts/along_update.py, scripts/alongkit/commands/ops.py, scripts/alongkit/entities/vocabulary.py, scripts/alongkit/hookpreflight.py, scripts/alongkit/hooks/__init__.py, scripts/alongkit/hooks/adapters/__init__.py, scripts/alongkit/hooks/adapters/pi.py, scripts/alongkit/hooks/config.py, scripts/alongkit/hooks/pi_extension.ts, scripts/alongkit/install.py, scripts/alongkit/orchestration_profiles.py, scripts/alongkit/orchestrator.py, scripts/alongkit/repo.py, scripts/alongkit/runner/__init__.py, scripts/alongkit/runner/pi.py, scripts/alongkit/runtime.py, scripts/alongkit/session.py, scripts/alongkit/verify.py, scripts/configure_mcp.py, scripts/install_manifest.py, tests/fixtures/runtimes/README.md, tests/fixtures/runtimes/pi/0.55.0/help.txt, tests/fixtures/runtimes/pi/0.55.0/sample-ok.jsonl, tests/fixtures/runtimes/pi/0.55.0/sample-write.jsonl, tests/fixtures/runtimes/pi/0.55.0/version.txt, tests/hermetic.py, tests/test_hook_manifest_coverage.py, tests/test_hooks_dsh.py, tests/test_hooks_pi.py, tests/test_hooks_tool_coverage.py, tests/test_installers.py, tests/test_pipeline_orchestrator.py, tests/test_runtime_adapters.py, tests/test_runtime_contracts.py, tests/test_skills_and_scripts.py]
---

# Session: Pi harness support

## Summary
Integrate Pi coding agent runtime, skill installer, and extension hook bridge

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: role-based; plan revision 2; approved: true.

| Step | Title | Status | Retries | Review |
| --- | --- | --- | --- | --- |
| 1 | Step 1 | passed | 0 | yes |
| 2 | Step 2 | passed | 0 | yes |
| 3 | Step 3 | passed | 0 | yes |

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: pi-harness-support
- 2026-12-07T23:56:21Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-07T23:56:45Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-07T23:56:50Z step 1: pending -> in-progress
- 2026-12-07T23:58:27Z edit scripts/alongkit/install.py
- 2026-12-07T23:58:28Z edit scripts/install_manifest.py
- 2026-12-07T23:58:29Z edit scripts/configure_mcp.py
- 2026-12-07T23:58:30Z edit scripts/along_update.py
- 2026-12-07T23:58:31Z edit scripts/alongkit/repo.py
- 2026-12-07T23:59:03Z edit install.ps1
- 2026-12-07T23:59:03Z edit install.sh
- 2026-12-07T23:59:04Z edit install.bat
- 2026-12-07T23:59:05Z edit tests/hermetic.py
- 2026-12-07T23:59:06Z edit tests/test_skills_and_scripts.py
- 2026-12-07T23:59:07Z edit tests/test_installers.py
- 2026-12-08T00:00:37Z step 1: in-progress -> passed
- 2026-12-08T00:00:38Z step 2: pending -> in-progress
- 2026-12-08T00:03:06Z edit scripts/alongkit/runner/pi.py
- 2026-12-08T00:03:07Z edit scripts/alongkit/runner/__init__.py
- 2026-12-08T00:03:08Z edit scripts/alongkit/orchestration_profiles.py
- 2026-12-08T00:03:09Z edit scripts/alongkit/orchestrator.py
- 2026-12-08T00:03:10Z edit scripts/alongkit/commands/ops.py
- 2026-12-08T00:03:22Z edit tests/fixtures/runtimes/pi/0.55.0/version.txt
- 2026-12-08T00:03:23Z edit tests/fixtures/runtimes/pi/0.55.0/help.txt
- 2026-12-08T00:03:24Z edit tests/fixtures/runtimes/pi/0.55.0/sample-ok.jsonl
- 2026-12-08T00:03:25Z edit tests/fixtures/runtimes/pi/0.55.0/sample-write.jsonl
- 2026-12-08T00:03:26Z edit tests/fixtures/runtimes/README.md
- 2026-12-08T00:03:47Z edit tests/test_runtime_contracts.py
- 2026-12-08T00:03:47Z edit tests/test_runtime_adapters.py
- 2026-12-08T00:03:48Z edit tests/test_pipeline_orchestrator.py
- 2026-12-08T00:04:44Z step 2: in-progress -> passed
- 2026-12-08T00:04:45Z step 3: pending -> in-progress
- 2026-12-08T00:06:08Z edit scripts/alongkit/install.py
- 2026-12-08T00:06:09Z edit scripts/alongkit/hooks/pi_extension.ts
- 2026-12-08T00:06:10Z edit scripts/alongkit/hooks/adapters/pi.py
- 2026-12-08T00:06:11Z edit scripts/alongkit/hooks/adapters/__init__.py
- 2026-12-08T00:06:12Z edit scripts/alongkit/hookpreflight.py
- 2026-12-08T00:06:34Z edit scripts/alongkit/hooks/config.py
- 2026-12-08T00:06:35Z edit scripts/alongkit/hooks/__init__.py
- 2026-12-08T00:06:36Z edit scripts/alongkit/runtime.py
- 2026-12-08T00:06:37Z edit scripts/alongkit/verify.py
- 2026-12-08T00:06:37Z edit scripts/alongkit/entities/vocabulary.py
- 2026-12-08T00:06:38Z edit scripts/alongkit/session.py
- 2026-12-08T00:06:51Z edit scripts/along_hook.py
- 2026-12-08T00:06:52Z edit install.ps1
- 2026-12-08T00:06:53Z edit install.sh
- 2026-12-08T00:07:19Z edit tests/test_hooks_pi.py
- 2026-12-08T00:07:20Z edit tests/test_hooks_tool_coverage.py
- 2026-12-08T00:07:21Z edit tests/test_hook_manifest_coverage.py
- 2026-12-08T00:07:22Z edit tests/test_hooks_dsh.py
- 2026-12-08T00:08:10Z edit docs/topic--runtime-hooks-and-gates.md
- 2026-12-08T00:08:11Z edit docs/topic--setup-and-workflow.md
- 2026-12-08T00:08:12Z edit docs/topic--multi-runtime-orchestration.md
- 2026-12-08T00:08:13Z edit README.md
- 2026-12-08T00:08:47Z edit .along/ISSUES/feat--pi-harness-support.md
- 2026-12-08T00:09:00Z edit docs/topic--architecture.md
- 2026-12-08T00:12:11Z edit tests/test_hooks_pi.py
- 2026-12-08T00:12:12Z edit tests/test_installers.py
- 2026-12-08T00:13:08Z edit tests/test_hooks_pi.py
- 2026-12-08T00:14:18Z step 3: in-progress -> passed
- 2026-12-08T00:14:39Z plan approved (approved issue plan; approved_via: issue-plan)

### Review step-1

#### Step 1 Review: Installer, Manifest & Global Updater Registration

##### Audit Summary
- Registered `"pi"` in `scripts/alongkit/install.py` (`PROVIDERS`, `FOLDER_PROVIDERS`, `Homes.defaults()` pointing to `PI_CODING_AGENT_DIR` or `~/.pi/agent`, `mcp_target("pi", homes)` with `verified=False`, and guarded non-MCP layouts in `register_mcp`).
- Updated `scripts/install_manifest.py` (`--target pi`, `--pi-home`), `scripts/configure_mcp.py` (`--provider pi`, `--pi-home`), `install.ps1` (`-Target pi`, `-PiHome`), `install.sh` (`--target pi` / `--target=pi`, `--pi-home` / `--pi-home=`), `install.bat`, `scripts/along_update.py` (`get_global_skill_paths`, `purge_legacy_global_skills`), and `scripts/alongkit/repo.py` (`SKILL_TOOL_DIRS`, `PROVIDER_DIRS`).
- Extended `tests/hermetic.py`, `tests/test_skills_and_scripts.py`, and `tests/test_installers.py` for Pi skill folder planning, `PI_CODING_AGENT_DIR` override, `along_update` global skill path detection, unverified MCP handling, PowerShell/Bash target parity, and uninstall cleanup.

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS) [all modified files non-empty and valid syntax]
- Automated Tests: EXECUTED (PASS) [python .along/scripts/test.py tests/test_installers.py tests/test_alongkit.py tests/test_skills_and_scripts.py -q -> Ran 184 tests, OK (skipped=4)]
- Diff Scope Audit: EXECUTED (PASS) [git diff --stat scoped strictly to Step 1 installer, manifest, updater, and test parity files]
- Requirement Traceability: EXECUTED (PASS) [Requirements Section 1 & Plan Step 1 satisfied]
- Blast Radius: EXECUTED (PASS) [along graph-impact scripts/alongkit/install.py -> HEALTHY, code_review_graph]
- Documentation Parity: SKIPPED (Step 3 owns docs/ and README.md updates)
- Clean Typography: EXECUTED (PASS) [along sanitize -> 1485 files scanned, no banned characters]

VERDICT: PASS

### Review step-2

#### Step 2 Review: PiRunner Adapter & Universal Pipeline Integration

##### Audit Summary
- Created `scripts/alongkit/runner/pi.py` (`PiRunner`) implementing `[binary, "-p", "--mode", "json", "--no-session"]`, `--model <model>`, `--thinking <effort>` (deduplicated against `extra_args`), `brief_via_stdin = True` (plus positional prompt support when disabled), `allow_adhoc`, `RunResult.text`, `RUNTIME_ENV_ALLOW` + `RUNTIME_ENV_ALLOW_PREFIXES = ("PI_",)`, and JSONL parsing for `message_update`, `message_end`, `toolcall_*`, `tool_execution_*` (`write`/`edit` changed files excluding failed tool calls), usage/cost, and errors.
- Registered `"pi"` in `scripts/alongkit/runner/__init__.py` (`RUNNER_MAP` + `PiRunner` export), `scripts/alongkit/orchestration_profiles.py` (`VALID_RUNTIMES`), `scripts/alongkit/orchestrator.py` (`ORCHESTRATOR_RUNTIMES`), and updated `scripts/alongkit/commands/ops.py` `--effort` help text.
- Added recorded CLI contract and JSONL fixtures under `tests/fixtures/runtimes/pi/0.55.0/` (`version.txt`, `help.txt`, `sample-ok.jsonl`, `sample-write.jsonl`) and `tests/fixtures/runtimes/README.md`, plus unit/integration tests in `tests/test_runtime_contracts.py`, `tests/test_runtime_adapters.py`, and `tests/test_pipeline_orchestrator.py`.

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS) [all new and modified files non-empty and valid syntax]
- Automated Tests: EXECUTED (PASS) [python .along/scripts/test.py tests/test_runtime_adapters.py tests/test_runtime_contracts.py tests/test_pipeline_orchestrator.py tests/test_alongkit.py -q -> Ran 167 tests, OK (skipped=2)]
- Diff Scope Audit: EXECUTED (PASS) [git diff --stat scoped strictly to Step 2 runner, orchestrator, fixtures, and test files]
- Requirement Traceability: EXECUTED (PASS) [Requirements Section 2 PiRunner/orchestrator items & Plan Step 2 satisfied]
- Blast Radius: EXECUTED (PASS) [along graph-impact scripts/alongkit/runner/__init__.py -> HEALTHY, code_review_graph]
- Documentation Parity: SKIPPED (Step 3 owns docs/ and README.md updates)
- Clean Typography: EXECUTED (PASS) [along sanitize -> 1486 files scanned, no banned characters]

VERDICT: PASS

### Review step-3

#### Step 3 Review: PiAdapter Hook Bridge, Documentation & Verification

##### Audit Summary
- Added `scripts/alongkit/hooks/pi_extension.ts` TypeScript bridge subscribing to `before_agent_start` (UserPromptSubmit), `tool_call` (PreToolUse, returning `{ block: true, reason }` on non-zero exit), `tool_result` (PostToolUse), and `agent_end` (Stop).
- Added `scripts/alongkit/hooks/adapters/pi.py` (`PiAdapter` mapping `bash` -> `bash`, `read` -> `read_file`, `write` -> `write_to_file`, `edit` -> `replace_file_content` with `newText` -> `ReplacementContent`/`content`) and registered `"pi"` / `"pi-coding-agent"` in `scripts/alongkit/hooks/adapters/__init__.py` and `scripts/alongkit/hookpreflight.py`.
- Implemented `install_pi_hooks()`, manifest audit coverage (`audit_manifest_coverage`, `audit_installed_hook_manifests`), `_extract_pre_tool_matchers`, and safe local cleanup (`purge_local_along_hooks`) in `scripts/alongkit/hooks/config.py`; updated `scripts/alongkit/hooks/__init__.py`, `scripts/along_hook.py`, `install.ps1`, `install.sh`, `scripts/alongkit/install.py` (`engine_files` `.ts` extension), `scripts/alongkit/runtime.py`, `scripts/alongkit/verify.py`, `scripts/alongkit/entities/vocabulary.py`, and `scripts/alongkit/session.py`.
- Added hook unit, end-to-end subprocess, preflight, installer, audit, and cleanup tests in `tests/test_hooks_pi.py`, `tests/test_hooks_tool_coverage.py`, `tests/test_hook_manifest_coverage.py`, and `tests/test_hooks_dsh.py`.
- Updated `docs/topic--runtime-hooks-and-gates.md`, `docs/topic--setup-and-workflow.md`, `docs/topic--architecture.md`, `docs/topic--multi-runtime-orchestration.md`, and `README.md`, reconciled reviewed KB drift, and compiled `docs/INDEX.md` and `llms-full.txt` via `python scripts/along_kb_sync.py`.

##### Gate Execution Manifest
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS) [all new and modified Python, TypeScript, script, and Markdown files verified cleanly]
- Automated Tests: EXECUTED (PASS) [python .along/scripts/test.py tests/test_hooks_pi.py tests/test_hooks_tool_coverage.py tests/test_hook_manifest_coverage.py tests/test_hooks_dsh.py tests/test_hooks_generic.py tests/test_hook_activation.py tests/test_update_and_hooks_hardening.py tests/test_installers.py tests/test_alongkit.py -q -> Ran 265 tests, OK (skipped=4)]
- Diff Scope Audit: EXECUTED (PASS) [scoped to Pi hook adapter, extension bridge, registration/installer updates, tests, docs, and README]
- Requirement Traceability: EXECUTED (PASS) [Step 3 hook bridge, adapter, CLI install, tests, and docs completed; Acceptance Criteria checkboxes verified]
- Blast Radius: EXECUTED (PASS) [along graph-impact scripts/alongkit/hooks/config.py -> HEALTHY, code_review_graph]
- Documentation Parity: EXECUTED (PASS) [python scripts/along_kb_sync.py --check -> OK, 761 links verified, zero drift]
- Clean Typography: EXECUTED (PASS) [along sanitize -> 1488 files scanned, no banned characters]

VERDICT: PASS
