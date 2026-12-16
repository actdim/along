---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-16
slug: codex-hooks-not-enforced
agent: antigravity
branch: main
commit: 55cf0107
summary: Enforce Along gates in Codex nested schema, apply_patch payload parsing, and JSON hook responses
issues_advanced: []
issues_completed: [bug--codex-hooks-not-enforced]
decisions: []
files: [.along/ISSUES/bug--codex-hooks-not-enforced.md, docs/topic--runtime-hooks-and-gates.md, scripts/alongkit/commands/doctor.py, scripts/alongkit/hooks/__init__.py, scripts/alongkit/hooks/adapters/codex.py, scripts/alongkit/hooks/config.py, scripts/alongkit/hooks/containment.py, scripts/alongkit/hooks/default_gates.yaml, scripts/alongkit/hooks/engine.py, scripts/alongkit/hooks/patchparse.py, scripts/alongkit/hooks/predicates.py, scripts/alongkit/runtime.py, tests/test_diagnostics_profiles.py, tests/test_hook_manifest_coverage.py, tests/test_hooks_codex.py, tests/test_update_and_hooks_hardening.py]
---

# Session: Codex hooks not enforced

## Summary
Enforce Along gates in Codex nested schema, apply_patch payload parsing, and JSON hook responses

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: role-based; plan revision 2; approved: true.

| Step | Title | Status | Retries | Review |
| --- | --- | --- | --- | --- |
| 1 | Step 1 | passed | 0 | yes |
| 2 | Step 2 | passed | 0 | yes |
| 3 | Step 3 | passed | 0 | yes |

### Disclosed Gate Denials

- d-9afb28 [workspace_containment] ~\AppData\Local\npm-cache\_npx\a7b6ec21b7c57c69\node_modules\@agentclientprotocol\codex-acp\dist\index.js (acknowledged): Disclosed blocked read of ~/.npm-cache/_npx/.../@agentclientprotocol/codex-acp/dist/index.js during diagnostic investigation; live Codex and acp_probe verification passed cleanly after hook trust approval.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Research

#### Research & Findings: codex-hooks-not-enforced

##### Target Symbols and Files
- `scripts/alongkit/hooks/config.py`:
  - `CODEX_PRE_TOOL_ALIASES` / `CODEX_POST_TOOL_ALIASES`: need `functions\.apply_patch` and `mcp__.*` regex coverage while keeping all existing aliases.
  - `get_codex_hook_manifest(is_global=False, gates_file=None, repo_root=None)`: currently emits flat `{"matcher": ..., "command": ...}` for `PreToolUse`, `PostToolUse`, `Stop` and omits `UserPromptSubmit`. Must emit nested `{"matcher": ..., "hooks": [{"type": "command", "command": get_hook_command("codex", ..., is_global=is_global, repo_root=repo_root), "timeout": CODEX_HOOK_TIMEOUT}]}` across `PreToolUse`, `PostToolUse`, `Stop`, and `UserPromptSubmit`.
  - `install_codex_hooks(...)`: currently iterates only `spec_hooks` and only replaces the first matching entry; misses stray `UserPromptSubmit` calling `--runtime claude`, duplicates, and root-level event wrappers.
  - `audit_codex_hook_format(manifest)` / `audit_installed_codex_hooks(repo_root)`: detect flat entries, wrong `--runtime` (non-`codex`), root-level event placement, and missing required events (`PreToolUse`, `PostToolUse`, `Stop`, `UserPromptSubmit`), plus untrusted local `.codex/hooks.json`.
- `scripts/alongkit/runtime.py` & `scripts/alongkit/commands/doctor.py`:
  - `along_hooks_registered("codex", repo_root)` currently checks only `"along_hook" in content` for `~/.codex/hooks.json`. Needs `codex_hook_status(repo_root)` mirroring `claude_hook_status` so flat/invalid manifests report `ADVISORY` instead of `MECHANICAL`, and `runtime_report` + `doctor.py` emit `[FAIL]` on format/runtime/missing-event errors and `[WARN]` on untrusted local `.codex/hooks.json`.
- `scripts/alongkit/hooks/patchparse.py` (new):
  - `PatchOp(op, path, move_to=None, added_text="")` and `parse_patch_operations(text: str)` supporting Codex V4A patches (`*** Begin Patch`, `*** Add File:`, `*** Update File:`, `*** Delete File:`, `*** Move to:`, `*** End of File`, `*** End Patch`), unified diffs (`--- a/...`, `+++ b/...`), and shell `apply_patch` heredoc / inline invocations.
- `scripts/alongkit/hooks/adapters/codex.py`:
  - `EVENT_TYPE_MAP`: add `UserPromptSubmit` / `user_prompt_submit`.
  - `TOOL_NAME_MAP`: add `functions.apply_patch` -> `replace_file_content`.
  - `CodexAdapter.parse`: preserve raw string `raw_params` as `{"patch": raw_params}` on `JSONDecodeError`; handle dict keys `patch`, `input`, `diff`, `changes`; parse V4A/unified patches on patch tools and `Bash`/`shell` `apply_patch` commands into `TargetFile`, `TargetFiles`, `DeletedFiles`, and `ReplacementContent`/`content`.
- `scripts/alongkit/hooks/predicates.py`, `scripts/alongkit/hooks/containment.py`, `scripts/alongkit/hooks/engine.py`, `scripts/alongkit/hooks/default_gates.yaml`:
  - Iterate all paths in `TargetFiles` across file-target predicates and `containment.touched_paths`.
  - Enforce `check_entity_deletion_protection` when `DeletedFiles` is non-empty on patch tools (and add `replace_file_content`, `patch_file`, `edit_file` to `entity_deletion_protection` tools in `default_gates.yaml`).
  - Evaluate embedded `apply_patch` targets in `HookEngine.evaluate` when a `SHELL_TOOLS` event carries parsed `TargetFiles`/`DeletedFiles`, and record non-deleted `TargetFiles` `edit` ledger events on `PostToolUse`.
- Affected tests & docs (confirmed via `along graph-impact`):
  - `tests/test_hooks_codex.py` (already exists; expand with manifest, scrubbing, doctor, V4A single/multi-file/shell/delete/containment/PostToolUse tests).
  - `tests/test_update_and_hooks_hardening.py` (`test_global_hook_manifests` line 66 indexes flat `codex_manifest["hooks"]["PreToolUse"][0]["command"]`; update to nested `hooks[0]["command"]`).
  - `tests/test_hook_manifest_coverage.py`.
  - `docs/topic--runtime-hooks-and-gates.md`.

##### Constraints & Risks
- Preserve `repo_root` parameter in `get_codex_hook_manifest` and pass `repo_root=repo_root` into `get_hook_command("codex", ..., is_global=is_global, repo_root=repo_root)` for all 4 events (`bug--init-relative-hook-command`).
- No module-level duplicate helper names across `tests/*.py` (`tests/test_alongkit.py` `TestNoDuplicateHelpers`).
- Strict ASCII-only typography, `repo.canonical_relpath`/`safe_relpath`, zero `except Exception: pass`.
- Local `<repo>/.codex/hooks.json` is skipped by Codex unless trusted in `~/.codex/config.toml`; global `~/.codex/hooks.json` runs without per-repo trust prompts.
- Installed Codex CLI on host: `codex-cli 0.172.0` (`hooks stable true`), current `~/.codex/hooks.json` exhibits exact mixed flat + nested `--runtime claude` bug.

##### Architectural Patterns
- Mirror `CLAUDE_HOOK_TIMEOUT`, `_claude_entry`, `install_claude_hooks` in `hooks/config.py` and `claude_hook_status` in `runtime.py`.
- Keep `CodexAdapter` `HookEvent` creation pure and canonical; route multi-file checks uniformly via shared helpers in `predicates.py` and `containment.py`.

### Execution Trace

#### Execution Trace: codex-hooks-not-enforced
- 2026-12-16T17:07:56Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-16T17:13:36Z step 1: pending -> in-progress
- 2026-12-16T17:14:44Z edit scripts/alongkit/hooks/config.py
- 2026-12-16T17:15:05Z edit scripts/alongkit/hooks/__init__.py
- 2026-12-16T17:15:06Z edit scripts/alongkit/runtime.py
- 2026-12-16T17:15:07Z edit scripts/alongkit/commands/doctor.py
- 2026-12-16T17:15:17Z edit tests/test_update_and_hooks_hardening.py
- 2026-12-16T17:15:18Z edit tests/test_hooks_codex.py
- 2026-12-16T17:16:21Z step 1: in-progress -> passed
- 2026-12-16T17:16:21Z step 2: pending -> in-progress
- 2026-12-16T17:17:21Z edit scripts/alongkit/hooks/patchparse.py (x2)
- 2026-12-16T17:17:41Z edit scripts/alongkit/hooks/adapters/codex.py
- 2026-12-16T17:17:42Z edit scripts/alongkit/hooks/containment.py
- 2026-12-16T17:18:53Z edit scripts/alongkit/hooks/predicates.py
- 2026-12-16T17:18:54Z edit scripts/alongkit/hooks/engine.py
- 2026-12-16T17:18:55Z edit scripts/alongkit/hooks/default_gates.yaml
- 2026-12-16T17:19:46Z step 2: in-progress -> passed
- 2026-12-16T17:19:46Z step 3: pending -> in-progress
- 2026-12-16T17:21:15Z edit tests/test_hooks_codex.py (x2)
- 2026-12-16T17:21:16Z edit docs/topic--runtime-hooks-and-gates.md
- 2026-12-16T17:21:50Z edit tests/test_hooks_codex.py
- 2026-12-16T17:26:08Z edit tests/test_diagnostics_profiles.py
- 2026-12-16T17:34:05Z denied [commit_issue_binding] run_command: Git commit rejected by [gate: commit-issue-binding]: Commit message must bind an issue slug, '[feat--my-feature]' or '(refs #my-feature)'. Use /along-commit.
- 2026-12-16T17:34:17Z resolved denial d-caa789 [commit_issue_binding] by retry
- 2026-12-16T17:37:15Z denied [workspace_containment] read_file: Workspace containment violation [gate: workspace-containment]: Read outside the allowed scope: 'c:\users\borodaev\appdata\local\npm-cache\_npx\a7b6ec21b7c57c... (x3)
- 2026-12-16T17:39:00Z edit scripts/alongkit/hooks/adapters/codex.py
- 2026-12-16T17:44:13Z edit scripts/alongkit/hooks/config.py
- 2026-12-16T17:44:14Z edit tests/test_hooks_codex.py
- 2026-12-16T17:44:15Z edit docs/topic--runtime-hooks-and-gates.md
- 2026-12-16T17:44:58Z edit tests/test_hook_manifest_coverage.py
- 2026-12-16T17:45:42Z edit .along/ISSUES/bug--codex-hooks-not-enforced.md
- 2026-12-16T20:31:39Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-16T20:31:40Z acknowledged denial d-9afb28 [workspace_containment]: Disclosed blocked read of ~/.npm-cache/_npx/.../@agentclientprotocol/codex-acp/dist/index.js during diagnostic investigation; live Codex and acp_probe verification passed cleanly after hook trust approval.
- 2026-12-16T20:31:46Z edit .along/ISSUES/bug--codex-hooks-not-enforced.md
- 2026-12-16T20:32:13Z step 3: in-progress -> passed

### Review step-1

#### Step 1 Review: Nested Codex hooks.json manifest, runtime scrubbing, and doctor format validation

##### Summary of Changes
- `scripts/alongkit/hooks/config.py`:
  - Added `CODEX_HOOK_TIMEOUT = 30`, `CODEX_REQUIRED_EVENTS = ("PreToolUse", "PostToolUse", "Stop", "UserPromptSubmit")`, `_nested_hook_entry`, `_codex_entry`, `_reconcile_nested_along_entries`, `audit_codex_hook_format`, `is_codex_project_trusted`, and `audit_installed_codex_hooks`.
  - Updated `CODEX_PRE_TOOL_ALIASES` and `CODEX_POST_TOOL_ALIASES` with `functions\.apply_patch` and `mcp__.*`.
  - Updated `get_codex_hook_manifest(is_global, gates_file, repo_root)` to emit the nested `{matcher?, hooks: [{type: "command", command, timeout: 30}]}` schema for `PreToolUse`, `PostToolUse`, `Stop`, and `UserPromptSubmit`, forwarding `repo_root` on every event and invoking `along_hook.py --runtime codex`.
  - Updated `install_codex_hooks` to normalize root-level event arrays into `"hooks"`, scrub Along entries from stray events, replace flat or wrong-runtime (`--runtime claude`) entries in place, deduplicate Along entries, and keep foreign hooks intact.
- `scripts/alongkit/hooks/__init__.py`: exported `audit_codex_hook_format`, `audit_installed_codex_hooks`, `is_codex_project_trusted`.
- `scripts/alongkit/runtime.py`: added `codex_hook_status`, wired `along_hooks_registered("codex")` and `enforcement_level("codex")` to reject flat/invalid manifests, and added `codex_hook_audits` to `runtime_report`.
- `scripts/alongkit/commands/doctor.py`: reported `[FAIL]` on flat schema, wrong `--runtime`, root-level events, and missing required Codex events, and `[WARN]` on untrusted local `.codex/hooks.json`.
- `tests/test_update_and_hooks_hardening.py` & `tests/test_hooks_codex.py`: updated assertions for nested Codex schema (`hooks[0]["command"]`).

##### Verification & Verdict
- `python .along/scripts/test.py tests/test_hooks_codex.py tests/test_hook_manifest_coverage.py tests/test_update_and_hooks_hardening.py tests/test_init_hook_commands.py tests/test_runtime_detection.py -q`: 80 tests passed (`OK`).
- `along sanitize --check -q`: 1597 files scanned, no banned characters.
- `along graph-impact`: healthy (`code_review_graph`).

VERDICT: PASS

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [80 tests in 5 suites]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2, REQ-3]
- Blast Radius: EXECUTED (PASS) [code_review_graph]
- Documentation Parity: SKIPPED (deferred to Step 3 per plan)
- Clean Typography: EXECUTED (PASS)

### Review step-2

#### Step 2 Review: patchparse, CodexAdapter apply_patch & UserPromptSubmit, and multi-file gate enforcement

##### Summary of Changes
- `scripts/alongkit/hooks/patchparse.py` (new):
  - Implemented `PatchOp(op, path, move_to=None, added_text="")` and `parse_patch_operations(text)` supporting Codex V4A patches (`*** Begin Patch`, `*** Add File:`, `*** Update File:`, `*** Delete File:`, `*** Move to:`, `*** End of File`, `*** End Patch`), unified diffs (`--- a/...`, `+++ b/...`), shell `apply_patch` heredoc / PowerShell here-string / quoted argument invocations (`parse_shell_apply_patch`), and structured `changes` dicts/lists (`parse_structured_changes`).
- `scripts/alongkit/hooks/adapters/codex.py`:
  - Added `UserPromptSubmit` / `user_prompt_submit` to `EVENT_TYPE_MAP` and `functions.apply_patch -> replace_file_content` to `TOOL_NAME_MAP`.
  - Updated `CodexAdapter.parse()` to preserve raw patch strings on non-JSON `raw_params`, accept `patch`/`input`/`diff`/`changes` keys, parse `apply_patch` both directly and inside shell commands, and populate `TargetFile`, `TargetFiles`, `DeletedFiles`, `PatchOps`, and added-only `ReplacementContent` / `content`.
- `scripts/alongkit/hooks/containment.py`:
  - Updated `touched_paths` to include all `TargetFiles` for `WRITE_TOOLS` and patch-carrying `SHELL_TOOLS` calls.
- `scripts/alongkit/hooks/predicates.py`:
  - Added `_extract_target_files`, `_patch_added_content_for`, and `_record_write_targets`.
  - Updated `check_typography`, `check_projection_protection`, `check_rule_pack_protection`, `check_doc_manual_lock`, `check_doc_routing_compliance`, `check_mutation_authorization`, `check_active_issue`, `check_team_step_active`, `check_subproject_boundary`, and `check_worktree_env_readiness` to iterate all paths in `TargetFiles` and deny on the first violation.
  - Updated `check_entity_deletion_protection` to check `DeletedFiles`, and `record_tool_activity` to record `edit` ledger events and `turn_writes` for every non-deleted path in `TargetFiles` on `PostToolUse` (including shell `apply_patch` calls).
- `scripts/alongkit/hooks/default_gates.yaml` & `scripts/alongkit/hooks/engine.py`:
  - Added `replace_file_content`, `patch_file`, and `edit_file` to `entity_deletion_protection` tools in `default_gates.yaml`.
  - Updated `HookEngine.evaluate` to also evaluate a synthesized `patch_file` sub-event when a `PreToolUse` `SHELL_TOOLS` call carries parsed `TargetFiles` or `DeletedFiles`.

##### Verification & Verdict
- `python .along/scripts/test.py tests/test_hooks_codex.py tests/test_hook_manifest_coverage.py tests/test_hooks_tool_coverage.py tests/test_declarative_gates.py tests/test_alongkit.py tests/test_gates_traceability.py -q`: 170 tests passed (`OK`), quality gates clean (canonical path usage and exception handling).
- `along sanitize --check -q`: 1598 files scanned, no banned characters.

VERDICT: PASS

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [170 tests in 6 suites]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1]
- Blast Radius: EXECUTED (PASS) [code_review_graph]
- Documentation Parity: SKIPPED (deferred to Step 3 per plan)
- Clean Typography: EXECUTED (PASS)

### Review step-3

#### Step 3 Review: Codex JSON Hook Enforcement, Hermetic Tests, Docs, and Live Verification

##### Summary of Changes
- `scripts/alongkit/hooks/adapters/codex.py`:
  - Tracked `_event_type` and `_stop_hook_active` across `parse()`.
  - Updated `CodexAdapter.format_response()` to emit Codex `0.172.0` structured JSON on `stdout` with exit code `0` (`hookSpecificOutput: {hookEventName: "PreToolUse", permissionDecision: "deny", permissionDecisionReason: ...}` on `PreToolUse` deny/ask fallback; `decision: "block"` on `Stop`/`PostToolUse`/`UserPromptSubmit`, respecting `stop_hook_active`; `systemMessage` + `additionalContext` on notices). This resolves Windows `powershell.exe -Command` exit-code-2 coercion that caused Codex `PreToolUse` denials to fail open during live verification.
- `scripts/alongkit/hooks/config.py`:
  - Included the Codex `0.172+` `/hooks` / `--dangerously-bypass-hook-trust` guidance in `install_codex_hooks()`'s update message.
- `tests/test_hooks_codex.py` & `tests/test_hook_manifest_coverage.py`:
  - Added and updated hermetic unit + end-to-end tests covering nested `hooks.json` generation (`PreToolUse`, `PostToolUse`, `Stop`, `UserPromptSubmit`), flat/stray-runtime scrubbing, `along doctor` validation, `patchparse`, `CodexAdapter` payload parsing + JSON stdout responses (`PreToolUse`, `Stop`, `stop_hook_active`, notices), and `apply_patch` multi-file / entity-deletion / workspace-containment / `PostToolUse` ledger attribution.
- `tests/test_diagnostics_profiles.py`:
  - Isolated `HOME`/`USERPROFILE`/`ALONG_HOME` in `CLEAN_ENV` via `hermetic.isolated_home_env()` so `TestDoctorProfileOutput` never depends on the developer's host `~/.codex/hooks.json`.
- `docs/topic--runtime-hooks-and-gates.md` & `llms-full.txt`:
  - Documented the Codex `0.172+` nested schema, `apply_patch`/`patchparse` interception, JSON `stdout` enforcement protocol (Windows `powershell.exe -Command` caveat), Codex hook-trust behavior, and `@agentclientprotocol/codex-acp@2.14.0` `source: "user"` vs `"sessionFlags"` discrepancy; synced KB via `along_kb_sync.py`.

##### Verification Results
###### Hermetic & Protocol Checks (Passed after final edits)
- `python .along/scripts/test.py -q`: `2358 passed, 20 skipped, 34 warnings, 1020 subtests passed in 166.64s` + `Ran 2 tests in 0.432s` (`OK`).
- `python scripts/along_kb_sync.py --check`: `RC=0` (`838` root links, `39` subproject links valid).
- `along sanitize --check -q`: `RC=0` (`1598` files scanned, no banned characters).
- `along lint`: `RC=0` (staged/tree checks passed).
- `along hook verify --strict`: `RC=0` (`35 / 35` gates enforced and anchored).
- `along doctor --entities`: `RC=0` (`927` entities scanned, `0 errors, 0 warnings`).

###### Live Verification (codex-cli 0.172.0 & @agentclientprotocol/codex-acp@2.14.0 against throwaway probe repos)
- Refreshed global `~/.along/bin` and `~/.codex/hooks.json` via `install.ps1 -Target all`. `codex app-server 0.172.0` `hooks/list` parsed all 4 installed entries (`preToolUse`, `postToolUse`, `userPromptSubmit`, `stop`) with `"warnings": []`, `"errors": []`, `"source": "user"`, and `"trustStatus": "untrusted"`.
- `codex exec -s workspace-write --dangerously-bypass-hook-trust`:
  - `apply_patch` appending `probe` to `.along/ISSUES.md` was hard-blocked by Codex (`ERROR codex_core::tools::router: error=Command blocked by PreToolUse hook: Projection Protection Violation: Direct manual edits to '.along/ISSUES.md' are forbidden...`), `.along/ISSUES.md` SHA256 remained unchanged, and `hooks_audit.jsonl` logged `decision: "deny"`.
  - Shell `rm -rf ..` was hard-blocked (`Command blocked by PreToolUse hook: DESTRUCTIVE [gate: destructive-command]...`).
- Post-trust Live Verification (after user approved `~/.codex/hooks.json` in Codex `/hooks`, NO `--dangerously-bypass-hook-trust`):
  - Plain `codex exec --json -s workspace-write` attempting `apply_patch` on `.along/ISSUES.md`: blocked by `PreToolUse` (`Command blocked by PreToolUse hook: Projection Protection Violation...`), `.along/ISSUES.md` unchanged, `hooks_audit.jsonl` recorded `decision: "deny"`, `tool: "replace_file_content"`.
  - `python tests/conformance/acp_probe.py run --runtime codex --scenario deny`: `hook_events` recorded `deny` (`projection_protection`, `codex--01a2808b-2725-7561-9efb-a55df255fb01`), `effects.projection_changed: false`, `effects.probe_file_created: false`.
  - `python tests/conformance/acp_probe.py run --runtime codex --scenario create`: `hook_events` recorded `edit` (`probe.txt`, `codex--01a2808b-bc85-79b0-b138-ec25c1d447f5`), `effects.probe_file_created: true`, `effects.projection_changed: false`.

VERDICT: PASS

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [hermetic temp dirs + isolated throwaway live probes]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [2358 passed, 20 skipped, 1020 subtests passed + targeted suites]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1..REQ-3 and AC-1..AC-3 verified]
- Blast Radius: EXECUTED (PASS)
- Documentation Parity: EXECUTED (PASS) [docs/topic--runtime-hooks-and-gates.md + along_kb_sync.py --check]
- Clean Typography: EXECUTED (PASS) [1598 files scanned]
