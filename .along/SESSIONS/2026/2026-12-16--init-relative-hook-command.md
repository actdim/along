---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-16
slug: init-relative-hook-command
agent: antigravity
branch: main
commit: 1c4d63a1
summary: Resolve installed along_hook.py for non-dev installs, enforce global-first consumer along init with complete local purge, and fail along doctor on missing hook scripts
issues_advanced: []
issues_completed: [bug--init-relative-hook-command]
decisions: []
files: [.along/ISSUES/bug--init-relative-hook-command.md, docs/topic--cli-reference.md, docs/topic--runtime-hooks-and-gates.md, docs/topic--setup-and-workflow.md, scripts/along_init.py, scripts/alongkit/commands/doctor.py, scripts/alongkit/hooks/__init__.py, scripts/alongkit/hooks/config.py, scripts/alongkit/hooks/opencode_plugin.js, scripts/alongkit/hooks/pi_extension.ts, scripts/alongkit/runtime.py, skills/along-init/SKILL.md, tests/test_init_hook_commands.py, tests/test_update_and_hooks_hardening.py]
---

# Session: Init relative hook command

## Summary
Resolve installed along_hook.py for non-dev installs, enforce global-first consumer along init with complete local purge, and fail along doctor on missing hook scripts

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

### Research

#### Research & Findings: init-relative-hook-command

##### Target Symbols and Files
- `scripts/alongkit/hooks/config.py`:
  - `get_hook_command(runtime, event, is_global=False)` at lines 335-341 currently hardcodes `python scripts/along_hook.py --runtime <rt> --event <ev>` when `is_global=False`.
  - `_format_hook_script_path(script_path)` at lines 304-332 handles Windows forward-slash normalization and 8.3 short paths on whitespace.
  - `get_antigravity_hook_manifest`, `get_claude_hook_manifest`, `_claude_entry`, `get_codex_hook_manifest`, `get_cursor_hook_manifest`, `get_dsh_hook_manifest`, `_dsh_entry`, `_write_dsh_hooks_file`, and `install_*_hooks` need `repo_root` threaded so non-dev local installs resolve an existing `along_hook.py` script.
  - `purge_local_along_hooks` (lines 1576-1748) purges `.agents/hooks.json`, `.claude/settings.json`, `.codex/hooks.json`, `.cursor/hooks.json`, `.pi/extensions/along-gates.ts`, and workaround `along_hook.py` scripts, but omits `.opencode/plugins/along-gates.js`, `.dsh/along-hooks.json`, and `along-hooks-bridge` in `.dsh/cordis.patch.yml`.
- `scripts/alongkit/hooks/opencode_plugin.js` (`findAlongHook`, lines 66-83) and `scripts/alongkit/hooks/pi_extension.ts` (`findAlongHook`, lines 18-34): hardcode `os.homedir()/.along/bin/along_hook.py`, ignoring `process.env.ALONG_HOME` and `process.env.ALONG_HOOK_SCRIPT`.
- `scripts/along_init.py` (`run_pipeline`, lines 265-290): unconditionally appends `along hook install --runtime all` for all repos, contradicting `along_update.py` global-first hook policy.
- `scripts/alongkit/runtime.py` (`runtime_report`, lines 589-604) and `scripts/alongkit/commands/doctor.py` (`_doctor_runtime_checks`, lines 27-169): report manifest coverage warnings, but do not check whether referenced `along_hook.py` paths (or DSH `configPath`) exist on disk.
- `scripts/alongkit/repo.py`: provides `is_dev_repo`, `global_along_dir`, `resolve_tool_script`, `canonical_relpath`, `safe_relpath`. `service_config.resolve_global_dir()` resolves `ALONG_HOME` / `~/.along`.

##### Constraints & Risks
- `repo.is_dev_repo(None)` falls back to `find_repo_root()` from cwd; `resolve_installed_hook_script` must only return relative `"scripts/along_hook.py"` when `not is_global and repo_root` is explicitly provided and `repo.is_dev_repo(repo_root)` is True.
- `tests/test_update_and_hooks_hardening.py::TestUpdateAndHooksHardening.test_global_hook_manifests` calls `get_*_hook_manifest(is_global=True)` without creating `~/.along/bin/along_hook.py`; on CI without `~/.along`, `resolve_installed_hook_script` falls back to `repo.resolve_tool_script("along_hook.py")`, so `test_global_hook_manifests` must be made hermetic with temp `ALONG_HOME` and also test fallback.
- `along hook install --runtime all --global` in `scripts/along_hook.py` includes `cursor`, whereas global Cursor hooks must remain opt-in (`install.ps1` / `install.sh` / `test_installers.py`); `along_init.py` must exclude `cursor` when installing global hooks for consumer repos.
- `shlex.split(..., posix=True)` strips backslashes in Windows paths; `extract_hook_script_path` must parse Windows paths safely (e.g. `posix=False` + quote stripping).
- Repo invariants (`tests/test_alongkit.py`): zero raw `os.path.relpath` in `scripts/alongkit/`, zero `except Exception: pass` or bare `except:`, ASCII-only typography, no duplicated top-level helper names across engines/tests.

##### Architectural Patterns
- Hook path formatting uses `_format_hook_script_path` (forward slashes + Windows 8.3 short paths).
- Graph impact (`along graph-impact`) reports affected KB docs including `docs/topic--runtime-hooks-and-gates.md`, `docs/topic--cli-reference.md`, `docs/topic--setup-and-workflow.md`.

### Execution Trace

#### Execution Trace: init-relative-hook-command
- 2026-12-16T16:49:39Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-16T16:54:59Z step 1: pending -> in-progress
- 2026-12-16T16:55:58Z edit scripts/alongkit/hooks/config.py
- 2026-12-16T16:55:59Z edit scripts/alongkit/hooks/opencode_plugin.js
- 2026-12-16T16:56:00Z edit scripts/alongkit/hooks/pi_extension.ts
- 2026-12-16T16:57:32Z step 1: in-progress -> passed
- 2026-12-16T16:57:32Z step 2: pending -> in-progress
- 2026-12-16T16:58:12Z edit scripts/alongkit/hooks/config.py
- 2026-12-16T16:58:13Z edit scripts/alongkit/hooks/__init__.py
- 2026-12-16T16:58:14Z edit scripts/alongkit/runtime.py
- 2026-12-16T16:58:15Z edit scripts/alongkit/commands/doctor.py
- 2026-12-16T16:58:16Z edit scripts/along_init.py
- 2026-12-16T16:59:12Z step 2: in-progress -> passed
- 2026-12-16T16:59:12Z step 3: pending -> in-progress
- 2026-12-16T17:00:21Z edit tests/test_update_and_hooks_hardening.py
- 2026-12-16T17:00:38Z edit tests/test_init_hook_commands.py (x2)
- 2026-12-16T17:01:11Z edit docs/topic--runtime-hooks-and-gates.md
- 2026-12-16T17:01:12Z edit skills/along-init/SKILL.md
- 2026-12-16T17:01:13Z edit docs/topic--setup-and-workflow.md
- 2026-12-16T17:01:14Z edit docs/topic--cli-reference.md
- 2026-12-16T17:01:16Z edit tests/test_init_hook_commands.py
- 2026-12-16T17:05:25Z edit .along/ISSUES/bug--init-relative-hook-command.md
- 2026-12-16T17:05:36Z step 3: in-progress -> passed

### Review step-1

#### Review: Step 1 - Fix hook command resolution, local hook installers, and consumer-repo purge completeness

##### Rubric Audit
1. **Zero-Byte & File Integrity Gate**: `scripts/alongkit/hooks/config.py`, `scripts/alongkit/hooks/opencode_plugin.js`, and `scripts/alongkit/hooks/pi_extension.ts` are non-empty, syntactically valid, and complete.
2. **Automated Tests**:
   - `python .along/scripts/test.py tests/test_hooks_core.py tests/test_hooks_claude.py tests/test_hooks_codex.py tests/test_hooks_dsh.py tests/test_hooks_pi.py tests/test_opencode_runtime.py tests/test_hook_manifest_coverage.py tests/test_ai_coauthor_attribution.py tests/test_alongkit.py -q`: 267 tests ran, OK.
   - `python .along/scripts/test.py tests/test_update_and_hooks_hardening.py -q`: 23 tests ran, OK.
   - `test_alongkit.py` verified zero raw `os.path.relpath` in `alongkit/` and zero swallowed generic exceptions.
3. **Diff & Scope Audit**:
   - `scripts/alongkit/hooks/config.py`: Added `resolve_installed_hook_script(repo_root, is_global)`, updated `get_hook_command` and all runtime manifest/installer helpers (`antigravity`, `claude`, `codex`, `cursor`, `dsh`) to thread `repo_root` and fail cleanly when no `along_hook.py` exists, extracted `_strip_hooks_container`, and extended `purge_local_along_hooks` to purge `.opencode/plugins/along-gates.js` (and legacy `along-opencode-plugin.js`), `.dsh/along-hooks.json`, and `along-hooks-bridge` in `.dsh/cordis.patch.yml`.
   - `scripts/alongkit/hooks/opencode_plugin.js` & `scripts/alongkit/hooks/pi_extension.ts`: Updated `findAlongHook` and `resolveAlongHomeDir` to honor `ALONG_HOME` and fall back to `ALONG_HOOK_SCRIPT`.
4. **Requirement Traceability**: Satisfies Step 1 portion of `REQ-1` (non-dev local hook installs resolve existing absolute `along_hook.py` formatted with `_format_hook_script_path`; dev repo keeps `scripts/along_hook.py`).
5. **Blast Radius & Architecture**: `along graph-impact scripts/alongkit/hooks/config.py` executed; existing manifest coverage, adapter, and installer tests remain green.
6. **Documentation & Public Surface Parity**: `SKIPPED` (scheduled for Step 3 per approved plan).
7. **Typography & Clean ASCII**: Clean ASCII verified across all modified files.

VERDICT: PASS

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [267 + 23 tests]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1]
- Blast Radius: EXECUTED (PASS) [code-review-graph]
- Documentation Parity: SKIPPED (deferred to Step 3 per plan)
- Clean Typography: EXECUTED (PASS)

### Review step-2

#### Review: Step 2 - Consumer-repo along init policy and along doctor hook path validation

##### Rubric Audit
1. **Zero-Byte & File Integrity Gate**: `scripts/along_init.py`, `scripts/alongkit/hooks/config.py`, `scripts/alongkit/hooks/__init__.py`, `scripts/alongkit/runtime.py`, and `scripts/alongkit/commands/doctor.py` are complete, syntactically valid, and non-empty.
2. **Automated Tests**:
   - `python .along/scripts/test.py tests/test_scaffold_init.py tests/test_config_cli.py tests/test_runtime_detection.py tests/test_hook_manifest_coverage.py tests/test_update_and_hooks_hardening.py tests/test_alongkit.py -q`: 182 tests ran, OK.
   - `test_alongkit.py` verified zero raw `os.path.relpath` in `alongkit/` and zero swallowed generic exceptions.
3. **Diff & Scope Audit**:
   - `scripts/alongkit/hooks/config.py` & `__init__.py`: Added `GLOBAL_DEFAULT_HOOK_RUNTIMES`, `install_global_default_hooks`, `extract_hook_script_path`, and `audit_hook_command_paths` (checking both JSON hook commands and `.dsh/cordis.patch.yml` `configPath`, plus flagging relative paths in consumer/global manifests).
   - `scripts/alongkit/runtime.py`: Exposed `hook_command_audits` in `runtime_report`.
   - `scripts/alongkit/commands/doctor.py`: Reported every `hook_command_audits` finding as `[FAIL]` and incremented `errors` (exit 1).
   - `scripts/along_init.py`: Preserved local `along hook install --runtime all` for dev repos, while consumer repos purge stale/broken local Along hooks, ensure global default hooks (excluding opt-in Cursor global hooks), and reconcile commit attribution.
4. **Requirement Traceability**: Satisfies `REQ-1` (consumer `along init` policy) and `REQ-2` (`along doctor` broken hook path detection).
5. **Blast Radius & Architecture**: `along graph-impact` executed on `scripts/along_init.py`, `scripts/alongkit/commands/doctor.py`, and `scripts/alongkit/runtime.py`; all candidate tests pass.
6. **Documentation & Public Surface Parity**: `SKIPPED` (scheduled for Step 3 per plan).
7. **Typography & Clean ASCII**: `python scripts/sanitize_typography.py . --check -q` scanned 1595 files with 0 banned characters.

VERDICT: PASS

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [182 tests]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2]
- Blast Radius: EXECUTED (PASS) [code-review-graph]
- Documentation Parity: SKIPPED (deferred to Step 3 per plan)
- Clean Typography: EXECUTED (PASS)

### Review step-3

#### Review: Step 3 - Hermetic regression tests and documentation sync

##### Rubric Audit
1. **Zero-Byte & File Integrity Gate**: `tests/test_init_hook_commands.py`, `tests/test_update_and_hooks_hardening.py`, `docs/topic--runtime-hooks-and-gates.md`, `docs/topic--setup-and-workflow.md`, `docs/topic--cli-reference.md`, `docs/topic--skills-reference.md`, `skills/along-init/SKILL.md`, and `llms-full.txt` are non-empty, valid, and complete.
2. **Automated Tests**:
   - `python .along/scripts/test.py tests/test_init_hook_commands.py tests/test_update_and_hooks_hardening.py -q`: 30 tests ran, OK.
   - `python .along/scripts/test.py -q`: 2348 passed, 20 skipped, 1015 subtests passed + `test_zz_hermetic_suite.py` (2 tests OK).
3. **Diff & Scope Audit**:
   - `tests/test_init_hook_commands.py`: Added hermetic end-to-end tests covering fresh & broken consumer `along init`, fallback without `ALONG_HOME/bin/along_hook.py`, explicit local `along hook install --runtime all` in consumer repos, failure behavior when no script exists, dev repo relative command preservation, `along doctor` broken project/global/DSH hook path detection, and `opencode_plugin.js` / `pi_extension.ts` `ALONG_HOME` / `ALONG_HOOK_SCRIPT` resolution.
   - `tests/test_update_and_hooks_hardening.py`: Made `test_global_hook_manifests` hermetic with temp `ALONG_HOME` + fallback check; added `.opencode/plugins/along-gates.js`, `.dsh/along-hooks.json`, and `.dsh/cordis.patch.yml` purge coverage.
   - `docs/topic--runtime-hooks-and-gates.md`, `docs/topic--setup-and-workflow.md`, `docs/topic--cli-reference.md`, `skills/along-init/SKILL.md`: Documented consumer vs dev `along init` hook pipeline, `resolve_installed_hook_script`, complete local purge targets, `ALONG_HOME` / `ALONG_HOOK_SCRIPT` lookup, and `along doctor` script path validation. Ran `along kb-sync` and settled `docs/topic--skills-reference.md` provenance hash via `--accept-drift`.
4. **Requirement Traceability**: Satisfies `REQ-1`, `REQ-2`, and `REQ-3`.
5. **Blast Radius & Architecture**: `along kb-sync --check` verified 838 root + 39 subproject links on disk; `along doctor --entities` returned 0 errors, 0 warnings; `along gates check --hook pre-commit --no-links` passed.
6. **Documentation & Public Surface Parity**: `EXECUTED (PASS)` (`docs/` + `skills/along-init/SKILL.md` + `along kb-sync` synced).
7. **Typography & Clean ASCII**: `along sanitize --check -q` scanned 1596 files with 0 banned characters.

VERDICT: PASS

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [2348 passed, 20 skipped, 1015 subtests passed; 2 hermetic meta-tests OK]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2, REQ-3]
- Blast Radius: EXECUTED (PASS) [code-review-graph + kb-sync + doctor --entities]
- Documentation Parity: EXECUTED (PASS) [docs + skills/along-init/SKILL.md + kb-sync]
- Clean Typography: EXECUTED (PASS)
