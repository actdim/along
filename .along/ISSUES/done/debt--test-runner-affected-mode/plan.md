# Plan: debt--test-runner-affected-mode

Execution Mode: Direct

## Context & Workspace
- Issue: `debt--test-runner-affected-mode` (`.along/ISSUES/debt--test-runner-affected-mode.md`)
- Workspace: isolated worktree `.along/worktrees/test-runner-affected-mode` (main tree has uncommitted changes for `bug--projection-protection-nested-subprojects`).
- Scope: 2 files (`.along/scripts/test.py`, `tests/test_test_runner.py`), single subsystem.

## Problem
When an issue uses `verify.tests: affected`, `along test` (`alongkit/lifecycle.py`) and `gates.test_gate` (`alongkit/gates.py`) set `ALONG_TEST_MODE=affected` and write the posix-normalized changed file paths to a temp file referenced by `ALONG_ATTRIBUTED_FILES`. Currently `.along/scripts/test.py` ignores `ALONG_ATTRIBUTED_FILES` and runs the entire 2200+ test suite.

## Design

### 1. Affected-file resolver in `.along/scripts/test.py`
Add pure-Python resolution helpers (no external dependencies, stdlib `ast` only):
- `GUARD_TESTS = ("tests/test_alongkit.py", "tests/test_zz_hermetic_suite.py")`: always appended to any affected subset (filtered to existing files and sorted so `test_zz_hermetic_suite.py` runs last).
- `_is_inert_state_path(rel)`: ignore Along tracking state under `.along/**` (except `.along/scripts/**`) and compiled projections (`docs/INDEX.md`, `docs/decisions/INDEX.md`, `llms.txt`, `llms-full.txt`) so session/issue files always present in `ALONG_ATTRIBUTED_FILES` do not trigger false fallbacks.
- `_build_scripts_import_graph(repo_root)`: parse `scripts/**/*.py` with `ast.parse` to build a reverse-import graph (`module -> set[importers]`, handling absolute and relative imports) and compute transitive closure for any changed `scripts/**/*.py` module.
- `_index_test_references(repo_root)`: parse `tests/test_*.py` with `ast.parse` (imported modules) + raw text (for dynamic `spec_from_file_location` / subprocess script basename references such as `acp_probe.py`, `along_wrap.py`, `test.py`).
- `_resolve_affected_tests(repo_root, attributed_files) -> Tuple[Optional[List[str]], str]`:
  - Per-file mapping:
    1. Inert state/projection -> skip.
    2. `tests/test_*.py` -> map to itself if present on disk (if deleted, skip).
    3. `.along/scripts/test.py` -> `tests/test_test_runner.py`.
    4. Docs/markdown (`docs/**`, `README.md`, `AGENTS.md`, `CLAUDE.md`, `skills/**/*.md`, `tests/**/*.md`) -> existing files from `gates.get_doc_tests(repo_root)`.
    5. `scripts/**/*.py` -> transitive importers in `scripts/` mapped to `tests/test_*.py` via AST imports or basename match. If none found -> unmapped.
    6. Non-test Python files under `tests/` (excluding global `tests/conftest.py` and `tests/_integration.py`, which are treated as unmapped) such as `tests/conformance/acp_probe.py`, `tests/support/*.py`, `tests/hermetic.py` -> `tests/test_*.py` importing or referencing the file. If none found -> unmapped.
    7. Any other file (`pyproject.toml`, `install.*`, `dashboard/**`, etc.) -> unmapped.
  - Fallback (REQ-2): if `attributed_files` is empty, any file is unmapped, or no test targets were mapped (e.g. only inert files), return `(None, reason)` where `reason` names the unmapped file(s) or empty state.
  - Otherwise return `(sorted(mapped | existing_guard_tests), "")`.

### 2. Integration in `.along/scripts/test.py` `main()`
- Only activate affected-mode resolution when `ALONG_TEST_MODE == "affected"` AND no explicit CLI selectors (`positional_args`, `--doc`, `-k`) were passed.
- Read `ALONG_ATTRIBUTED_FILES` (if missing, empty, or unreadable -> print fallback reason and run full suite with `effective_mode = "full"`).
- When resolved to a subset `affected_targets`:
  - Print `-> [affected] Running <N> test file(s): ...`.
  - Use sequential `unittest` when `len(affected_targets) <= 8` (avoiding xdist worker startup overhead) unless `-n` is explicitly passed; allow xdist auto-parallelism for larger subsets (running the serial hermeticity check + `meta_suite` afterwards).
  - Record `testruns.record_run(..., mode="affected")` on subset runs and `mode="full"` on fallback runs.

### 3. Tests in `tests/test_test_runner.py`
Add unit and subprocess tests covering:
- Changed test file(s) -> subset containing those tests + guard tests.
- Changed probe file (`tests/conformance/acp_probe.py`) -> `tests/test_acp_probe_logger.py` + guard tests.
- Changed `scripts/alongkit/*.py` module -> direct + transitive test mapping + guard tests.
- Changed `.along/scripts/test.py` -> `tests/test_test_runner.py` + guard tests.
- Inert `.along/` files mixed with test/code changes do not cause fallback.
- Unmapped file (e.g. `pyproject.toml`, `tests/conftest.py`, `unknown/file.txt`) -> fallback to full suite with the unmapped file named in the reason.
- Missing/empty `ALONG_ATTRIBUTED_FILES` -> fallback with reason.
- Explicit CLI positional args override affected-mode auto-selection.
- Subprocess execution with `ALONG_TEST_MODE=affected` and a temp `ALONG_ATTRIBUTED_FILES` file runs only the subset and exits 0.

## Verification
- Run `python .along/scripts/test.py tests/test_test_runner.py` in the worktree.
- Run `ALONG_TEST_MODE=affected` end-to-end check with a sample attributed file list.
- Run full test suite or `along test` in the worktree before wrapping.
