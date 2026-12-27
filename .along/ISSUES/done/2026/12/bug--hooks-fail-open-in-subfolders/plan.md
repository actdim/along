# Plan: runtime hooks enforce gates from any working directory

Execution Mode: Role-Based
Order: 1
Depends on: none
Touches: `scripts/along_hook.py`, `scripts/alongkit/repo.py`, `scripts/alongkit/runtime.py`, `scripts/alongkit/commands/doctor.py`, `tests/hermetic.py`, `tests/test_hook_bare_interpreter.py` (new), `docs/topic--runtime-hooks-and-gates.md`

## Problem & Root Cause (verified in code and by running the installed hook on Windows)
- `along_hook._preflight_or_load` calls `hookpreflight.preflight` before `_hooks()`, and only `_hooks()`
  runs `bootstrap.ensure_deps()` (the re-exec into `~/.along/venv`).
- For a `cwd` without its own `.along/`, `repo.declared_root` calls `configured_context_roots`, which
  loads `config.yaml` and needs `ruamel.yaml`. `bootstrap.MissingDependency` is a `RuntimeError`, is not
  in the `except` tuple, and ends in the fail-open handler of `along_hook.py`: exit 0.
- It matters where the session's `cwd` is, not where the edited file is.
- Windows is affected as well: the registered command is `python .../along_hook.py`, and a standard
  Python has no `ruamel.yaml`.
- Tests missed it because the suite runs under an interpreter that has the package, and the isolated
  home has no `config.yaml`. The failure needs a subfolder `cwd`, a bare interpreter and a config file.

## Design / Decisions
- Do NOT add `MissingDependency` to the `except` tuple of `configured_context_roots`. Returning `[]`
  would silently drop a root declared in `context_roots`, so that repository would lose its gates.
- Two layers instead:
  1. A standard-library fast answer when `config.yaml` clearly declares no `context_roots`. This is the
     default config, so the common path stays cheap and silent.
  2. Otherwise `MissingDependency` reaches `_preflight_or_load`, which bootstraps and answers again.
- The fast answer is used only when it is certain. Any doubt goes to layer 2.
- When neither the cached environment nor `uv` is available, the documented fail-open for a setup fault
  stays (`docs/topic--runtime-hooks-and-gates.md`, section 4); it is the same at the root and in a subfolder.

## Steps

### Step 1: Failing tests under a bare interpreter
**Files**: `tests/hermetic.py`, `tests/test_hook_bare_interpreter.py`
- `hermetic.bare_interpreter(test)`: create a virtual environment without pip in a temp folder
  (`venv.EnvBuilder(with_pip=False, symlinks=os.name != "nt")`) and return its interpreter
  (`bootstrap.venv_python`). Assert that it cannot import `ruamel.yaml`, otherwise the test proves nothing.
- `hermetic.cached_runtime(test)`: a second environment that stands in for `~/.along/venv`, built without
  the network: a `.pth` file in its site-packages points at the folder holding the suite's `ruamel`
  package, and `.along-deps` holds the lines of `bootstrap.RUNTIME_DEPENDENCIES`. Pass it as `ALONG_VENV`.
- The child environment starts from `hermetic.isolated_home_env()`; clear `GUARD_ENV` and `ALONG_HOME`, and
  copy `config/along-host-config.example.yaml` to `<home>/.along/config.yaml`.
- Run the hook as a subprocess. Cases, each with `cwd` at the root and in a subfolder, expecting the same
  decision:
  - `Write` to `.along/ISSUES.md`: denied;
  - `Write` to a source file without an issue: denied;
  - `Read` of `<home>/.ssh/id_rsa` (a dummy file in the isolated home): denied;
  - `Stop` with open work: denied;
  - the projection write through the `codex` runtime: denied in that adapter's JSON form.
- A root declared only through `context_roots` in `config.yaml`: the projection write is denied. This case
  guards against the tempting "return []" fix.
- No Along context: exit 0 and empty stderr.
- Confirm that the subfolder and no-context cases fail before Step 2.

### Step 2: Fix the resolution
**Files**: `scripts/alongkit/repo.py`, `scripts/along_hook.py`
- `repo._context_roots_absent(global_dir)`: standard library only. True when `config.yaml` exists, no
  legacy `config.json` sits next to it, and the file either has no top-level
  `context_roots` key or has it as `[]` (a trailing comment is allowed). Any other form, a decoding error,
  a flow mapping at top level or a quoted key returns False.
- `configured_context_roots` returns `[]` when that check is True and otherwise loads the config as today.
  Take the folder from `service_config.resolve_global_dir`, so `ALONG_HOME` works on both systems.
- `_preflight_or_load`: catch `bootstrap.MissingDependency` around `preflight`, call `_hooks()` (it
  re-executes with the saved stdin bytes and does not return), then run `preflight` once more for the case
  where the package became importable.
- Read the file as UTF-8 and accept a BOM and CRLF line ends.

### Step 3: Live probe in `along doctor`
**Files**: `scripts/alongkit/runtime.py`, `scripts/alongkit/commands/doctor.py`
- `runtime.probe_hook_enforcement(command)`: create a temp repository with `.along/ISSUES.md` and a
  subfolder, take the interpreter and script from the registered hook command, and feed a projection write
  with `cwd` in the subfolder. Return ok, or the first stderr line. Timeout 15 seconds; no shell.
- Run it for runtimes that register a command. For OpenCode and Pi, probe the script their bridge resolves.
- `[FAIL]` and a non-zero exit when the call is not denied. `Gate enforcement: mechanical` must not be
  printed for a runtime whose probe failed.
- The probe writes nothing to the user's repository.
- Test: a registered command pointing to a stub hook that exits 0 makes doctor fail; the real one passes.

### Step 4: Documentation
**Files**: `docs/topic--runtime-hooks-and-gates.md`
- Describe the order preflight, bootstrap, preflight again, and the doctor probe.

## Windows and Linux
- Interpreter paths come from `bootstrap.venv_python`; no `bin/` or `Scripts/` literals in tests.
- Payload paths are built with `os.path.join`; compare decisions, not path text.

## Verification
- `python .along/scripts/test.py tests/test_hook_bare_interpreter.py -q`, then the full suite.
- On Linux: `install.sh --target=all` into a throwaway `HOME`, then the reproduction from the ticket.
- Windows: the `python` CI job (`[ci: python]`) runs the same tests on `windows-latest`.

## Out of scope
- Changing the fail-open policy for internal errors.

## Revision 2 (2026-12-27T16:55:15Z, along plan revise)

Reason: Independent review of the doctor probe: it must not run repository code and must not depend on the caller's environment

Changes to Step 3, within the ticket's requirements:

- The probe never runs code that the inspected repository brings along. For OpenCode and Pi it starts the installed
  hook, not the project's `scripts/along_hook.py`, which their bridges still prefer until
  `bug--bridges-run-repo-local-hook` is done. For a manifest inside the repository it calls the hook only when the
  manifest names the installed script; otherwise it prints `[WARN]`.
- A hand-written command that uses shell syntax is not called and gives `[WARN]`, not `[FAIL]`.
- `python3` or `python` is looked up without the virtual environment doctor runs in, so an activated environment does
  not hide a missing package.
- The 15 second limit is extended by the build limit of the runtime environment while that environment is not built.
- `Gate enforcement: mechanical` stays when another registered hook of the same runtime passed the probe.
- The Codex and Cursor doctor tests registered a hook that could not run or depended on the machine's `python3`; their
  fixtures now provide a working engine and runtime environment. `docs/topic--cli-reference.md` is updated too.
