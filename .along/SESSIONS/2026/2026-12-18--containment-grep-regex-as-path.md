---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-18
slug: containment-grep-regex-as-path
agent: antigravity
branch: main
commit: 5386682d
summary: "Split search tools into content vs path-glob so containment and hookpreflight stop treating content-search regexes as paths. Extracted stdlib-only leaf scripts/alongkit/searchtools.py (CONTENT_SEARCH_TOOLS, PATH_SEARCH_TOOLS, SEARCH_TOOLS, RAW_PATH_GLOB_SEARCH_TOOLS) re-exported by normalize.py after Step 3 caught a real crash: importing alongkit.hooks.adapters.normalize from hookpreflight.py ran hooks/__init__.py -> config.py:1088 -> declarative.py:337 -> bootstrap.require('ruamel.yaml'), crashing along_hook.py before bootstrap.ensure_deps() on interpreters without ruamel.yaml (Plan Rev 2). Import time ('python -X importtime' importing alongkit.hookpreflight from scripts/, Python 3.12.16 without ruamel.yaml): before revision 103.1 ms cumulative (alongkit.hooks 12.5 ms) crashing with MissingDependency; after revision 88.1 ms cumulative (alongkit.searchtools 0.60 ms), exit 0, zero hooks/ruamel imports. Updated containment.py search branch (glob/Glob/Includes only for content search, pattern/Pattern only for path-glob search, fixed missing seen.add(base)) and hookpreflight.py (imports RAW_PATH_GLOB_SEARCH_TOOLS from .searchtools, checks glob/Glob on non-path-glob tools). Added 5 tests in test_workspace_containment.py and 1 test in test_hook_activation.py (in-process preflight; live no-ruamel smoke test ran via scripts/along_hook.py on system Python 3.12.16). Preserved predicates.py, all adapter TOOL_NAME_MAPs, SEARCH_TOOLS order, CANONICAL_TOOLS, shell branch of touched_paths(), and test_search_tools_checked. Non-blocking observation: hookpreflight.py checks glob/Glob as strings while Antigravity Includes lists are enforced in containment.py. Targeted tests: 70 + 158 passed; lint and sanitize clean."
issues_advanced: []
issues_completed: [bug--containment-grep-regex-as-path]
decisions: []
files: [.along/ISSUES/bug--containment-grep-regex-as-path.md, .along/ISSUES/bug--containment-grep-regex-as-path/plan.md, scripts/alongkit/hookpreflight.py, scripts/alongkit/hooks/adapters/normalize.py, scripts/alongkit/hooks/containment.py, scripts/alongkit/searchtools.py, tests/test_hook_activation.py, tests/test_workspace_containment.py]
---

# Session: Containment grep regex as path

## Summary
Split search tools into content vs path-glob so containment and hookpreflight stop treating content-search regexes as paths. Extracted stdlib-only leaf scripts/alongkit/searchtools.py (CONTENT_SEARCH_TOOLS, PATH_SEARCH_TOOLS, SEARCH_TOOLS, RAW_PATH_GLOB_SEARCH_TOOLS) re-exported by normalize.py after Step 3 caught a real crash: importing alongkit.hooks.adapters.normalize from hookpreflight.py ran hooks/__init__.py -> config.py:1088 -> declarative.py:337 -> bootstrap.require('ruamel.yaml'), crashing along_hook.py before bootstrap.ensure_deps() on interpreters without ruamel.yaml (Plan Rev 2). Import time ('python -X importtime' importing alongkit.hookpreflight from scripts/, Python 3.12.16 without ruamel.yaml): before revision 103.1 ms cumulative (alongkit.hooks 12.5 ms) crashing with MissingDependency; after revision 88.1 ms cumulative (alongkit.searchtools 0.60 ms), exit 0, zero hooks/ruamel imports. Updated containment.py search branch (glob/Glob/Includes only for content search, pattern/Pattern only for path-glob search, fixed missing seen.add(base)) and hookpreflight.py (imports RAW_PATH_GLOB_SEARCH_TOOLS from .searchtools, checks glob/Glob on non-path-glob tools). Added 5 tests in test_workspace_containment.py and 1 test in test_hook_activation.py (in-process preflight; live no-ruamel smoke test ran via scripts/along_hook.py on system Python 3.12.16). Preserved predicates.py, all adapter TOOL_NAME_MAPs, SEARCH_TOOLS order, CANONICAL_TOOLS, shell branch of touched_paths(), and test_search_tools_checked. Non-blocking observation: hookpreflight.py checks glob/Glob as strings while Antigravity Includes lists are enforced in containment.py. Targeted tests: 70 + 158 passed; lint and sanitize clean.

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: role-based; plan revision 3; approved: true.

| Step | Title | Status | Retries | Review |
| --- | --- | --- | --- | --- |
| 1 | Step 1 | passed | 0 | yes |
| 2 | Step 2 | passed | 0 | yes |
| 3 | Step 3 | passed | 0 | yes |
| 4 | Step 4 | passed | 0 | yes |

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Research

#### Research: containment-grep-regex-as-path

##### Relevant Files and Symbols
- `scripts/alongkit/hooks/adapters/normalize.py`: line 90 defines `SEARCH_TOOLS`; line 104 defines `CANONICAL_TOOLS`.
- `scripts/alongkit/hooks/containment.py`: line 47 imports `SEARCH_TOOLS`; line 416 defines `_glob_base()`; lines 426-469 define `touched_paths()` with the search branch at lines 464-468.
- `scripts/alongkit/hookpreflight.py`: lines 61-64 define `_SEARCH_TOOLS`; lines 158-174 define `is_workspace_read()`.
- Adapter maps verified (read-only, untouched):
  - `scripts/alongkit/hooks/adapters/claude.py`: `Grep -> grep_search`, `Glob -> find_by_name`.
  - `scripts/alongkit/hooks/adapters/codex.py`: `grep_search/GrepSearch/grep/Grep -> grep_search`, `find_by_name/Glob -> find_by_name`, `find_files/FindFiles -> find_files`, `file_search/FileSearch -> file_search`.
  - `scripts/alongkit/hooks/adapters/generic.py`: `grep/Grep/grep_search/GrepSearch/ripgrep/codebase_search -> grep_search`, `glob/Glob/find_by_name -> find_by_name`, `find_files/FindFiles -> find_files`, `file_search/FileSearch/glob_file_search -> file_search`.
  - `scripts/alongkit/hooks/adapters/antigravity.py`: `grep_search -> grep_search`, `find_by_name -> find_by_name`.
  - `scripts/alongkit/hooks/adapters/pi.py`: `grep/grep_search -> grep_search`, `find/find_by_name -> find_by_name`, `find_files -> find_files`, `file_search -> file_search`.
  - `scripts/alongkit/hooks/adapters/dsh.py`: `DSH_TOOL_NAME_MAP`: `grep/Grep/grep_search -> grep_search`, `grep -> grep` (identity override at line 116!), `glob/Glob/find_by_name/tool-fs-search/tool_fs_search/fs_search -> find_by_name`, `find_files -> find_files`, `file_search -> file_search`.
- `tests/test_workspace_containment.py`: `_ContainmentFixture`, `TestReadWriteAsymmetry.test_search_tools_checked`.
- `tests/test_hook_activation.py`: `TestHookProcess.test_workspace_read_answers_without_the_pipeline`.

##### Constraints and Risks
- `SEARCH_TOOLS` members and order must stay `("grep_search", "grep", "find_by_name", "find_files", "file_search")`.
- Do not modify `predicates.py`, adapter `TOOL_NAME_MAP`, `CANONICAL_TOOLS`, shell branch of `touched_paths()`, or `test_search_tools_checked`.
- Minor observation: `hookpreflight.py` `is_workspace_read()` checks `glob`/`Glob` as strings; `Includes` (Antigravity list arg) is checked in `containment.py` Step 2, not in `hookpreflight.py` Step 3 per the approved plan.
- Note in `dsh.py`: `"grep": "grep_search"` at line 30 is overridden by `"grep": "grep"` at line 116 (still in `CONTENT_SEARCH_TOOLS`).
- Note `along graph-impact` ran healthy via `code-review-graph` for all 3 source files.

##### Unknowns
- None blocking. Ready to execute Steps 1-4 against the approved plan.

### Execution Trace

#### Execution Trace: containment-grep-regex-as-path
- 2026-12-18T21:52:51Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-18T21:53:59Z step 1: pending -> in-progress
- 2026-12-18T21:54:03Z edit scripts/alongkit/hooks/adapters/normalize.py
- 2026-12-18T21:54:18Z step 1: in-progress -> passed
- 2026-12-18T21:54:19Z step 2: pending -> in-progress
- 2026-12-18T21:54:26Z edit scripts/alongkit/hooks/containment.py
- 2026-12-18T21:54:41Z step 2: in-progress -> passed
- 2026-12-18T21:54:42Z step 3: pending -> in-progress
- 2026-12-18T21:54:47Z edit scripts/alongkit/hookpreflight.py
- type: replan_loop, step: 3, revision: 3, reason: "hookpreflight importing alongkit.hooks.adapters.normalize executes hooks/__init__.py -> config.py -> declarative.py -> bootstrap.require('ruamel.yaml'), crashing along_hook.py before bootstrap.ensure_deps() on Python without ruamel.yaml; extracted pure stdlib leaf scripts/alongkit/searchtools.py re-exported by normalize.py"
- 2026-12-18T21:56:36Z plan recorded: revision 2 (along plan revise): Step 3 importing from alongkit.hooks.adapters.normalize executes hooks/__init__.py -> config.py -> declarative.py -> bootstrap.require('ruamel.yaml'), crashing along_hook.py before bootstrap.ensure_deps() on Python without ruamel.yaml; move single table to stdlib-only scripts/alongkit/searchtools.py and re-export from normalize.py
- 2026-12-18T21:56:42Z edit scripts/alongkit/searchtools.py
- 2026-12-18T21:56:43Z edit scripts/alongkit/hooks/adapters/normalize.py
- 2026-12-18T21:56:44Z edit scripts/alongkit/hookpreflight.py
- 2026-12-18T21:56:48Z edit scripts/alongkit/hooks/adapters/normalize.py
- 2026-12-18T21:57:22Z step 3: in-progress -> passed
- 2026-12-18T21:57:22Z step 4: pending -> in-progress
- 2026-12-18T21:57:37Z edit tests/test_workspace_containment.py
- 2026-12-18T21:57:38Z edit tests/test_hook_activation.py
- 2026-12-18T21:58:36Z step 4: in-progress -> passed
- 2026-12-18T21:58:43Z edit .along/ISSUES/bug--containment-grep-regex-as-path.md
- 2026-12-18T21:58:44Z edit .along/ISSUES/bug--containment-grep-regex-as-path/plan.md
- 2026-12-18T22:02:07Z test pass (Wrap Quality Gate)

### Review step-1

#### Review: Step 1 - Split search tools in normalize.py

##### Checks
- File integrity: `scripts/alongkit/hooks/adapters/normalize.py` (7633 bytes), `py_compile` exit 0.
- Diff scope audit: only line 90 replaced with `CONTENT_SEARCH_TOOLS`, `PATH_SEARCH_TOOLS`, `SEARCH_TOOLS`, and `RAW_PATH_GLOB_SEARCH_TOOLS`.
- `SEARCH_TOOLS` members and order preserved: `("grep_search", "grep", "find_by_name", "find_files", "file_search")`.
- `CANONICAL_TOOLS` untouched. No adapter `TOOL_NAME_MAP` touched.
- Requirement traceability: REQ-3 (canonical single table in `normalize.py`).
- Blast radius: `along graph-impact scripts/alongkit/hooks/adapters/normalize.py` healthy (`code_review_graph`); callers rely on `SEARCH_TOOLS` and `CANONICAL_TOOLS`, both preserved.
- Documentation parity: internal constant split; no CLI/skill/public interface change.
- Typography: pure ASCII.

VERDICT: PASS

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS) [7633 bytes, py_compile OK]
- Automated Tests: SKIPPED (deferred to Step 4 targeted runs and wrap gate per plan)
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-3]
- Blast Radius: EXECUTED (PASS) [code-review-graph]
- Documentation Parity: SKIPPED (no public interface changes)
- Clean Typography: EXECUTED (PASS)

### Review step-2

#### Review: Step 2 - Containment reads paths only from path arguments

##### Checks
- File integrity: `scripts/alongkit/hooks/containment.py` (21145 bytes), `py_compile` exit 0.
- Diff scope audit: only import at line 47 and search branch at lines 464-468 modified.
  - Shell branch of `touched_paths()` (lines 432-444) untouched.
  - `_glob_base()` untouched.
  - `predicates.py` untouched.
- Content-search tools (`CONTENT_SEARCH_TOOLS`): `pattern`, `Pattern`, `Query` are never passed to `_glob_base()`; only `glob`, `Glob`, `Includes` (string or list/tuple) are checked when absolute.
- Path-glob tools (`PATH_SEARCH_TOOLS`): `pattern` and `Pattern` continue through `_glob_base()`.
- Dedupe fix: `seen.add(base)` added when appending glob base.
- Requirement traceability: REQ-1, REQ-2.
- Blast radius: `along graph-impact scripts/alongkit/hooks/containment.py` healthy (`code_review_graph`); external signature of `touched_paths()` unchanged.
- Documentation parity: bug fix restoring intended behavior; no CLI/skill/public interface change.
- Typography: pure ASCII.

VERDICT: PASS

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS) [21145 bytes, py_compile OK]
- Automated Tests: SKIPPED (deferred to Step 4 targeted runs and wrap gate per plan)
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2]
- Blast Radius: EXECUTED (PASS) [code-review-graph]
- Documentation Parity: SKIPPED (no public interface changes)
- Clean Typography: EXECUTED (PASS)

### Review step-3

#### Review: Step 3 - Preflight uses shared stdlib searchtools table (Rev 3)

##### Initial Attempt (FAIL -> Re-plan)
- Importing `from .hooks.adapters.normalize import RAW_PATH_GLOB_SEARCH_TOOLS` directly in `hookpreflight.py` triggered `alongkit/hooks/__init__.py` -> `config.py:1088` -> `build_pre_tool_matcher()` -> `declarative.py:337` -> `bootstrap.require("ruamel.yaml")`.
- On default system Python (`3.12.16` without `ruamel.yaml`), `python -X importtime -c "import alongkit.hookpreflight"` crashed at ~103.1 ms cumulative (`alongkit.hooks` 12.5 ms) with `MissingDependency: missing required package 'ruamel.yaml'`.
- `along_hook.py` imports `hookpreflight` before `bootstrap.ensure_deps()`, so that would crash every hook invocation on interpreters without `ruamel.yaml`.
- Triggered `[Re-plan Loop]` -> `along plan revise` (Plan Rev 3): extracted stdlib-only leaf module `scripts/alongkit/searchtools.py`, re-exported by `scripts/alongkit/hooks/adapters/normalize.py`, imported directly by `scripts/alongkit/hookpreflight.py`.

##### Revised Verification (PASS)
- File integrity:
  - `scripts/alongkit/searchtools.py` (1534 bytes, `py_compile` OK)
  - `scripts/alongkit/hooks/adapters/normalize.py` (7007 bytes, `py_compile` OK)
  - `scripts/alongkit/hookpreflight.py` (7755 bytes, `py_compile` OK)
- Import time (`python -X importtime -c "import alongkit.hookpreflight"` from `scripts/`, system Python without `ruamel.yaml`):
  - `alongkit.searchtools`: 598 us (~0.60 ms) cumulative
  - `alongkit.hookpreflight`: 88121 us (~88.1 ms) cumulative, exit 0, zero `alongkit.hooks` or `ruamel` imports
- Live smoke test without `ruamel.yaml`: `Read` on `README.md` and `Grep` with leading-backslash regex in `scripts/` both returned exit 0 with empty stderr from `scripts/along_hook.py`.
- Diff scope audit: `hookpreflight.py` drops `_SEARCH_TOOLS`, imports `RAW_PATH_GLOB_SEARCH_TOOLS` from `.searchtools`, checks `pattern`/`Pattern` only for `RAW_PATH_GLOB_SEARCH_TOOLS` and `glob`/`Glob` otherwise.
- Requirement traceability: REQ-3.
- Blast radius: `hookpreflight.py` has 0 downstream dependents outside tests and `along_hook.py`; `normalize.py` preserves exact symbols and identity.
- Minor observation (non-blocking, out of scope of approved Step 3 snippet): `hookpreflight.py` checks `glob`/`Glob` as strings; Antigravity `Includes` (list) is still caught by `containment.py` (and `hookpreflight.py` previously did not check `glob`/`Glob`/`Includes` at all).
- Documentation parity: internal leaf module; no CLI/skill/public interface change.
- Typography: pure ASCII.

VERDICT: PASS

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS) [searchtools.py 1534B, normalize.py 7007B, hookpreflight.py 7755B, py_compile OK]
- Automated Tests: SKIPPED (deferred to Step 4 targeted runs and wrap gate per plan)
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-3]
- Blast Radius: EXECUTED (PASS) [code-review-graph]
- Documentation Parity: SKIPPED (no public interface changes)
- Clean Typography: EXECUTED (PASS)

### Review step-4

#### Review: Step 4 - Tests, lint, and sanitize verification

##### Checks
- File integrity:
  - `tests/test_workspace_containment.py` modified (+70 lines; existing `test_search_tools_checked` untouched).
  - `tests/test_hook_activation.py` modified (+26 lines).
- Targeted tests executed (`ALONG_TEST_MODE=affected python .along/scripts/test.py ...`):
  - `tests/test_workspace_containment.py tests/test_hook_activation.py`: Ran 70 tests in 2.801s, OK (skipped=1, symlink creation permission).
  - `tests/test_hook_manifest_coverage.py tests/test_hooks_tool_coverage.py tests/test_opencode_runtime.py tests/test_hooks_claude.py tests/test_hooks_codex.py tests/test_hooks_generic.py tests/test_hooks_dsh.py tests/test_hooks_pi.py`: Ran 158 tests in 26.509s, OK.
- Lint & sanitize:
  - `python scripts/along_exec.py lint` on all 6 touched files: all checks passed.
  - `python scripts/along_exec.py sanitize`: 1654 files scanned, no banned characters.
- Diff scope audit:
  - `scripts/alongkit/searchtools.py` (new stdlib-only leaf table)
  - `scripts/alongkit/hooks/adapters/normalize.py` (re-export)
  - `scripts/alongkit/hooks/containment.py` (search branch + dedupe fix only; shell branch untouched)
  - `scripts/alongkit/hookpreflight.py` (import from `.searchtools`, `glob`/`Glob` check on non-path-glob tools)
  - `tests/test_workspace_containment.py` (5 new tests; `test_search_tools_checked` untouched)
  - `tests/test_hook_activation.py` (1 new test)
  - `predicates.py` and all adapter `TOOL_NAME_MAP` untouched.
- Requirement traceability:
  - REQ-1: `test_grep_regex_with_leading_backslash_is_not_a_path`, `test_grep_absolute_glob_filter_outside_is_checked`, `test_claude_grep_incident_payload_allowed`, `test_preflight_grep_leading_backslash_regex_is_workspace_read`.
  - REQ-2: existing `test_search_tools_checked` (unchanged), `test_glob_base_is_deduplicated`, `test_preflight_grep_leading_backslash_regex_is_workspace_read`.
  - REQ-3: `test_search_tool_split_covers_adapters` (including `hookpreflight.RAW_PATH_GLOB_SEARCH_TOOLS is normalize.RAW_PATH_GLOB_SEARCH_TOOLS`).
- Blast radius: `along graph-impact` verified healthy (`code_review_graph`); `SEARCH_TOOLS` members and order unchanged; `hookpreflight` stays stdlib-only.
- Documentation parity: bug fix with internal stdlib leaf table; no CLI/skill/public interface change.
- Clean typography: verified by `along_exec.py sanitize`.

VERDICT: PASS

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [70 + 158 targeted tests OK; final suite runs in along wrap]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2, REQ-3]
- Blast Radius: EXECUTED (PASS) [code-review-graph]
- Documentation Parity: SKIPPED (no public interface changes)
- Clean Typography: EXECUTED (PASS) [1654 files scanned]
