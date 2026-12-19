---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-19
slug: external-runtime-inspection-gaps
agent: antigravity
branch: main
commit: d29ba5ee
summary: Block reads of external package caches and runtime shims in workspace_containment (file and explicit shell read tools with CLI-query hints), add alongkit.runtime_inventory and along doctor runtimes [--json], move parse_semver from runner/opencode.py, add hermetic tests, and document in topic--runtime-hooks-and-gates.md.
milestone: v5.0.0-agent-run-protocol-and-observability
issues_advanced: []
issues_completed: [debt--external-runtime-inspection-gaps]
decisions: []
files: [.along/ISSUES/debt--external-runtime-inspection-gaps.md, .along/ISSUES/debt--external-runtime-inspection-gaps/plan.md, docs/topic--runtime-hooks-and-gates.md, scripts/alongkit/commands/doctor.py, scripts/alongkit/hooks/containment.py, scripts/alongkit/hooks/predicates.py, scripts/alongkit/runner/opencode.py, scripts/alongkit/runtime_inventory.py, tests/test_doctor_runtimes.py, tests/test_workspace_containment.py]
---

# Session: External runtime inspection gaps

## Summary
Block reads of external package caches and runtime shims in workspace_containment (file and explicit shell read tools with CLI-query hints), add alongkit.runtime_inventory and along doctor runtimes [--json], move parse_semver from runner/opencode.py, add hermetic tests, and document in topic--runtime-hooks-and-gates.md.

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
| 6 | Step 6 | passed | 0 | yes |
| 7 | Step 7 | passed | 0 | yes |

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: external-runtime-inspection-gaps
- 2026-12-19T01:40:38Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-19T01:42:11Z step 1: pending -> in-progress
- 2026-12-19T01:42:26Z edit scripts/alongkit/hooks/containment.py
- 2026-12-19T01:42:47Z step 1: in-progress -> passed
- 2026-12-19T01:42:51Z step 2: pending -> in-progress
- 2026-12-19T01:43:10Z edit scripts/alongkit/hooks/containment.py
- 2026-12-19T01:43:46Z step 2: in-progress -> passed
- 2026-12-19T01:44:03Z step 3: pending -> in-progress
- 2026-12-19T01:44:32Z edit scripts/alongkit/hooks/predicates.py
- 2026-12-19T01:44:56Z step 3: in-progress -> passed
- 2026-12-19T01:45:03Z step 4: pending -> in-progress
- 2026-12-19T01:45:28Z edit scripts/alongkit/runtime_inventory.py
- 2026-12-19T01:45:30Z edit scripts/alongkit/runner/opencode.py
- 2026-12-19T01:46:18Z step 4: in-progress -> passed
- 2026-12-19T01:46:23Z step 5: pending -> in-progress
- 2026-12-19T01:46:34Z edit scripts/alongkit/commands/doctor.py
- 2026-12-19T01:46:45Z step 5: in-progress -> passed
- 2026-12-19T01:46:54Z step 6: pending -> in-progress
- 2026-12-19T01:47:15Z edit tests/test_workspace_containment.py
- 2026-12-19T01:47:16Z edit tests/test_doctor_runtimes.py
- 2026-12-19T01:47:52Z step 6: in-progress -> passed
- 2026-12-19T01:47:59Z step 7: pending -> in-progress
- 2026-12-19T01:48:11Z edit docs/topic--runtime-hooks-and-gates.md
- 2026-12-19T01:48:51Z step 7: in-progress -> passed
- 2026-12-19T01:49:04Z edit .along/ISSUES/debt--external-runtime-inspection-gaps.md
- 2026-12-19T01:49:17Z edit .along/ISSUES/debt--external-runtime-inspection-gaps/plan.md
- 2026-12-19T01:52:56Z test pass (Wrap Quality Gate)

### Review step-1

#### Step 1 Review: Package-cache roots and policy check

Scope: `scripts/alongkit/hooks/containment.py`

Checks:
- `package_cache_roots(home_dir, env, workspace_root)` added with npm, pnpm, and `~/.codex/packages` locations, no subprocess calls, deduplication, and exclusion of any root containing `workspace_root`.
- `ContainmentPolicy.package_cache_roots` and `is_package_cache(path)` added.
- `can_read()` and `can_write()` reject `package_cache_roots` immediately after `denied_roots` and before workspace/`GLOBAL_READ_DIRS`/`read_roots`.
- `build_policy()` accepts optional `env` mapping and passes `workspace_root=root` when populating `package_cache_roots`.
- Docstring "never" bullet updated; `package_cache_roots` exported in `__all__`.
- Existing containment suite green (`tests/test_workspace_containment.py`: 37 tests, OK, skipped=1).
- Clean ASCII typography verified.

VERDICT: PASS

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [test_workspace_containment.py: 37 OK]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-2]
- Blast Radius: DEGRADED (PASS) [checked via git grep; graph-impact scheduled before wrap]
- Documentation Parity: SKIPPED (Step 7 updates docs/topic--runtime-hooks-and-gates.md)
- Clean Typography: EXECUTED (PASS)

### Review step-2

#### Step 2 Review: Shell read candidates

Scope: `scripts/alongkit/hooks/containment.py`

Checks:
- `SHELL_READ_COMMANDS` (19 commands), `COMMAND_ARG_KEYS` (`CommandLine`, `command`, `cmd`), `_PATH_VALUE_FLAGS` (`-path`, `-literalpath`, `-filepath`), `_SHELL_ENV_VARS` (`LOCALAPPDATA`, `APPDATA`, `HOME`, `USERPROFILE`, `PNPM_HOME`) added.
- `_expand_env_refs()` expands `~`, `%VAR%`, `$env:VAR`, and `$VAR` for known cache/home env vars, and normalizes Windows separators on POSIX when expanding Windows-style env references.
- `shell_read_paths()` reuses `hooks.shellparse.split_segments()` and `words()`, fails open on `None` or `SUBST`, strips path and `.exe` from command name, handles `-Path`/`-LiteralPath`/`-FilePath`, resolves relative candidates against event cwd, skips null bytes, and deduplicates output.
- `violations()` accepts optional `env` and appends `("shell-read", path)` only for paths matching `policy.is_package_cache(path)` or `policy.is_secret(path)`.
- `touched_paths()` (including the `SEARCH_TOOLS` pattern branch) was not modified.
- Existing containment suite green (`tests/test_workspace_containment.py`: 37 tests, OK, skipped=1).
- Clean ASCII typography verified.

VERDICT: PASS

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [test_workspace_containment.py: 37 OK]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-2]
- Blast Radius: DEGRADED (PASS) [checked via git grep; graph-impact scheduled before wrap]
- Documentation Parity: SKIPPED (Step 7 updates docs/topic--runtime-hooks-and-gates.md)
- Clean Typography: EXECUTED (PASS)

### Review step-3

#### Step 3 Review: Denial message

Scope: `scripts/alongkit/hooks/predicates.py`

Checks:
- `check_workspace_containment()` adds `"shell-read": "Shell read"` to `what`.
- `elif policy.is_package_cache(path):` overrides the generic `read_roots` hint with the exact CLI-query denial message from Design C.
- `policy.is_package_cache(path)` unconditionally returns `GateDecision.DENY` (both interactive and autonomous modes).
- Credential-store (`policy.is_secret(path)`) branch left untouched.
- Existing containment suite green (`tests/test_workspace_containment.py`: 37 tests, OK, skipped=1).
- Clean ASCII typography verified.

VERDICT: PASS

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [test_workspace_containment.py: 37 OK]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-2]
- Blast Radius: DEGRADED (PASS) [checked via git grep; graph-impact scheduled before wrap]
- Documentation Parity: SKIPPED (Step 7 updates docs/topic--runtime-hooks-and-gates.md)
- Clean Typography: EXECUTED (PASS)

### Review step-4

#### Step 4 Review: Runtime inventory module

Scope: `scripts/alongkit/runtime_inventory.py` (new), `scripts/alongkit/runner/opencode.py` (import only)

Checks:
- `runtime_inventory.py` has the library guard (`if __name__ == "__main__": raise SystemExit(...)`).
- `RUNTIME_CLIS` covers `claude`, `codex`, `opencode`, `pi`, `dsh` with candidate npm package metadata, `opencode` deprecated variant (`opencode-ai` -> `@opencode/cli`), and `min_version = runtime.OPENCODE_MIN_VERSION`.
- `parse_semver()` moved from `runner/opencode.py` into `runtime_inventory.py`; `runner/opencode.py` imports `from ..runtime_inventory import parse_semver as _parse_semver` and drops unused `import re`.
- `probe_cli(rt, env=None)`, `npm_package_of(exe, candidates, env)`, `cached_codex_acp(env, home)`, and `inventory(env=None, home=None)` match the plan signatures, return shapes, and exact hint strings.
- `cached_codex_acp()` reuses `containment.package_cache_roots(home, env)` (no duplicated cache-root list).
- `npm_package_of()` checks `<shimdir>/node_modules`, `<shimdir>/../lib/node_modules`, and `<PNPM_HOME>/global/*/node_modules` (only when `exe` is inside `PNPM_HOME`).
- Zero import cycles; OpenCode runner tests green (`test_runtime_adapters.py`, `test_runtime_contracts.py`, `test_pipeline_orchestrator.py`, `test_inference_integration.py`: 91 tests, OK, skipped=3).
- Clean ASCII typography verified.

VERDICT: PASS

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [4 OpenCode runner test files: 91 OK, 3 skipped]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1]
- Blast Radius: DEGRADED (PASS) [checked via git grep; graph-impact scheduled before wrap]
- Documentation Parity: SKIPPED (Step 7 updates docs/topic--runtime-hooks-and-gates.md)
- Clean Typography: EXECUTED (PASS)

### Review step-5

#### Step 5 Review: Doctor wiring

Scope: `scripts/alongkit/commands/doctor.py`

Checks:
- `_doctor_runtime_cli_checks(warnings)` prints `--- Runtime CLIs ---`, one line per runtime in `RUNTIME_CLIS` (`[OK]`, `[WARN]` with indented hint lines incrementing `warnings`, or `[INFO] <rt>: not installed`), plus `[INFO] codex-acp (cached): ...` when present.
- `_doctor_main()` adds `runtimes` / `--runtimes` sub-mode supporting `--json` (raw `json.dumps(runtime_inventory.inventory(), indent=2)`, exit 0) and text mode (exit 0).
- Help text updated to list `runtimes [--json]`.
- Full doctor report calls `warnings = _doctor_runtime_cli_checks(warnings)` right after `_doctor_runtime_checks(...)`.
- `_doctor_runtime_checks()`, `_doctor_host_config_checks()`, and Order 14's `handle_doctor_command` / git-budget wrapper and report untouched.
- `python scripts/along_exec.py doctor --help` verified clean.
- Clean ASCII typography verified.

VERDICT: PASS

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: SKIPPED (Step 6 adds and runs DoctorRuntimesTests)
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1]
- Blast Radius: DEGRADED (PASS) [checked via git grep; graph-impact scheduled before wrap]
- Documentation Parity: SKIPPED (Step 7 updates docs/topic--runtime-hooks-and-gates.md)
- Clean Typography: EXECUTED (PASS)

### Review step-6

#### Step 6 Review: Hermetic tests

Scope: `tests/test_workspace_containment.py` (`TestPackageCacheReads`), `tests/test_doctor_runtimes.py` (new `DoctorRuntimesTests`)

Checks:
- `TestPackageCacheReads` adds all 9 required tests (`test_read_file_npx_cache_denied_with_cli_hint`, `test_read_file_cache_denied_in_autonomous_mode`, `test_shell_cat_npx_cache_denied`, `test_shell_rg_pnpm_bin_denied`, `test_shell_get_content_env_path_denied`, `test_codex_packages_denied_despite_global_read_dir`, `test_shell_commands_without_cache_paths_allowed`, `test_read_roots_do_not_reopen_cache`, `test_workspace_inside_pnpm_home_not_blocked`).
- `DoctorRuntimesTests` adds all 8 required tests (`test_probe_cli_reports_version`, `test_opencode_deprecated_variant_hint`, `test_opencode_below_min_version_warns`, `test_cached_codex_acp_reported`, `test_missing_cli_is_info_not_error`, `test_doctor_runtimes_json`, `test_doctor_runtimes_text`, `test_opencode_runner_still_parses_semver`).
- Hermetic isolation: `hermetic.temp_dir` / `hermetic.along_home`, `mock.patch.dict(os.environ, ...)`, zero `shutil.rmtree(..., ignore_errors=True)` in new code, unique `_dr_`-prefixed helpers (verified by `TestNoDuplicateHelpers`).
- Existing tests untouched.
- Targeted test run passed: 244 passed, 4 skipped, 12 subtests passed in 21.99s (`test_workspace_containment`, `test_doctor_runtimes`, `test_config_cli`, `test_runtime_adapters`, `test_runtime_contracts`, `test_pipeline_orchestrator`, `test_inference_integration`, `test_zz_hermetic_suite`, `test_alongkit`).
- Clean ASCII typography verified.

VERDICT: PASS

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [9 targeted test files: 244 passed, 4 skipped]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2, REQ-3]
- Blast Radius: DEGRADED (PASS) [graph-impact scheduled after Step 7]
- Documentation Parity: SKIPPED (Step 7 updates docs/topic--runtime-hooks-and-gates.md)
- Clean Typography: EXECUTED (PASS)

### Review step-7

#### Step 7 Review: Documentation and pre-wrap checks

Scope: `docs/topic--runtime-hooks-and-gates.md`

Checks:
- Added section `### 2.12 Workspace Containment: Package Caches & Runtime Inventory` covering non-readable/non-writable package-cache roots, unconditional `DENY` with CLI-query hints (not `read_roots`), narrow `SHELL_READ_COMMANDS` inspection and scope limits (dynamic runtime paths, interpreters, unexported custom npm caches), and `along doctor runtimes [--json]` / `--- Runtime CLIs ---`.
- Updated front-matter `updated:` date to `2026-12-19`.
- `python scripts/along_kb_sync.py` and `--check`: exit 0, 824 relative Markdown links verified, `docs/INDEX.md` unchanged, `llms-full.txt` compiled.
- `python scripts/along_exec.py graph-impact scripts/alongkit/hooks/containment.py` (+ `containment.violations`, `ContainmentPolicy.can_read`): healthy; callers verified (only `hooks/predicates.py` calls `containment.violations`, no external caller assumes `~/.codex/packages` is readable).
- `python scripts/along_exec.py lint` on all 8 touched files: passed.
- `python scripts/along_exec.py sanitize`: 1689 files scanned, no banned characters.

VERDICT: PASS

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [targeted suite passed in Step 6; full suite runs in wrap gate]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2, REQ-3]
- Blast Radius: EXECUTED (code-review-graph) (PASS) [containment.py, containment.violations, ContainmentPolicy.can_read]
- Documentation Parity: EXECUTED (PASS) [docs/topic--runtime-hooks-and-gates.md + kb-sync]
- Clean Typography: EXECUTED (PASS) [1689 files scanned, clean]
