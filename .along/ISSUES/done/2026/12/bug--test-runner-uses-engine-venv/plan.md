# Plan: `along test` uses the project's interpreter

Execution Mode: Role-Based
Order: 5
Depends on: none
Touches: `scripts/alongkit/lifecycle.py`, `scripts/alongkit/bootstrap.py`, `scripts/alongkit/resolve_code.py`, `tests/test_lifecycle_interpreter.py` (new), `tests/test_lifecycle_hooks.py`, `docs/topic--setup-and-workflow.md`

## Problem & Root Cause (verified on Windows with an activated project `.venv`)
- `detect_test_candidates` builds the pytest and unittest commands from `sys.executable`. After the bootstrap
  re-exec that is `~/.along/venv`, which has only `ruamel.yaml`: `No module named pytest`.
- `_pytest_configured_or_importable` looks for pytest in the engine's interpreter, so detection is wrong too.
- `render_lifecycle_script` writes the command with its absolute interpreter into `.along/scripts/test.py`. With
  another machine's path the hook ends in `FileNotFoundError`, on Windows as well.
- `resolve_code.py` has the same `sys.executable -m unittest` fallback.

## Design / Decisions
- One resolver, `lifecycle.project_python(repo_root)`: the active virtual environment, then `<repo>/.venv`, then
  `PATH`. It returns None when nothing is found; the engine's interpreter is never a silent substitute.
- The engine's own environment is never "the active virtual environment". `uv run` sets `VIRTUAL_ENV` for its
  child, so `bootstrap._reexec` saves the caller's value first (`ALONG_CALLER_VIRTUAL_ENV`, empty when there was
  none) and the resolver prefers it.
- When pytest is configured but not importable, report an error. Do not fall through to unittest: it could find
  nothing or pass on a subset.
- Generated hooks resolve the interpreter at run time and contain no machine path.
- Hooks already committed with an absolute interpreter are repaired: they carry the generated marker, so Along may
  rewrite them. Hand-written hooks are never touched.
- The hook file itself still runs under the engine's interpreter (`build_interpreter_cmd`); only the command it
  starts changes.

## Steps

### Step 1: Failing tests
**Files**: `tests/test_lifecycle_interpreter.py`
- Fixture: a pytest project whose `.venv` is created without pip and holds a stub `pytest` package that prints its
  `sys.executable` and `1 passed`. No network.
- `along test` started from an interpreter without pytest passes and the stub reports the project's `.venv`.
- Resolver order: active environment over `.venv`, `.venv` over `PATH`; the engine environment in `VIRTUAL_ENV` or on
  `PATH` is ignored; a broken `.venv` without an interpreter is skipped.
- The generated hook has no absolute path: check every string in its `base_cmd` with both `ntpath.isabs` and
  `posixpath.isabs`, whatever system runs the test.
- A generated hook with a foreign interpreter path, one case in Windows form and one in Linux form, is rewritten and
  then passes. A hand-written hook with such a path stays byte-identical.
- pytest configured but missing: non-zero exit; the message names the interpreter and `pytest`.
- The generated hook works when started directly, without `alongkit` on the import path.

### Step 2: Resolver and detection
**Files**: `scripts/alongkit/bootstrap.py`, `scripts/alongkit/lifecycle.py`
- Save the caller's `VIRTUAL_ENV` in `_reexec`.
- Add `project_python`. Use `bootstrap.venv_python` for environment folders. On `PATH`: `python3`, then `python` on
  POSIX; `python`, then `py` on Windows. Skip the runtime environment's folder.
- `_pytest_configured_or_importable` checks the import in the project's interpreter with a short subprocess
  (10-second timeout, result cached per interpreter).
- `detect_test_candidates` uses the resolver. Before running a pytest command, check that pytest is importable and
  print the REQ-3 message otherwise. Give the install command for the found interpreter.

### Step 3: Generated hook
**Files**: `scripts/alongkit/lifecycle.py`
- `render_lifecycle_script` replaces an interpreter in the first position with the token `{python}`. The template gets
  a standard-library `project_python()` with the same order, and replaces the token at run time.
- `_run_lifecycle_command` and `tests_ran` keep receiving the resolved command.
- In `resolve_test_runner`, a generated hook whose `base_cmd` starts with an absolute interpreter path (read with
  `ast`, not executed) is rendered again with the token, with one printed line that says so.
- Existing tests render hooks with `sys.executable` and a worker file. Keep them valid: only the first element
  changes, and the worker still runs.

### Step 4: The same fallback in `resolve_code.py`, and documentation
**Files**: `scripts/alongkit/resolve_code.py`, `docs/topic--setup-and-workflow.md`
- Use `project_python` for the `-m unittest` fallback. The project's own test script keeps the engine interpreter.
- Document the interpreter order and the repair of old generated hooks.
- Add one test each that `along commit` and `along wrap` verification reach the same runner. The ticket states this,
  but it was not reproduced.

## Windows and Linux
- `Scripts\python.exe` and `bin/python` come from `bootstrap.venv_python`; the hook template carries the same branch.
- Do not resolve `.venv/bin/python` with `realpath`: on Linux it is a symlink to the base interpreter, and following
  it loses the environment.

## Verification
- `python .along/scripts/test.py tests/test_lifecycle_interpreter.py -q` and
  `python .along/scripts/test.py tests/test_lifecycle_hooks.py -q`, then the full suite.
- Manual on Linux: the ticket's reproduction with a real pytest in `.venv`.
- Windows: the `python` CI job (`[ci: python]`).

## Out of scope
- Poetry, conda and other environment managers without an active environment or a `.venv` folder.

## Revision 2 (2026-12-29T18:27:03Z, along plan revise)

Reason: The saved environment must not outlive the re-exec, and uv run changes PATH as well

Changes to Steps 2 and 3, within the ticket's requirements:

- The caller's `VIRTUAL_ENV` is saved in `_reexec` as planned, but the re-executed process puts it back and drops
  the saved copy, so the resolver reads plain `VIRTUAL_ENV`. A copy left in the environment would win over an
  environment activated later in a shell that Along itself started.
- `PATH` is saved and put back the same way: `uv run` also prepends its own environment there, and the resolver would
  have found that interpreter first.
- The re-exec into the project environment (`ensure_project_env`) saves nothing: that environment is meant to be active.
- `scripts/alongkit/gates.py` and `scripts/alongkit/verify.py` are touched too: the test gate of commit and wrap
  reports a missing pytest as a misconfigured hook, not as failing tests.
- `test_unittest_only_when_pytest_absent` in `tests/test_lifecycle_test_evidence.py` expected the interpreter that runs
  Along, which is the defect; it now expects the project's interpreter.
