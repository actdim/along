# Plan: OpenCode and Pi bridges run only the installed engine

Execution Mode: Role-Based
Order: 3
Depends on: none
Touches: `scripts/alongkit/hooks/opencode_plugin.js`, `scripts/alongkit/hooks/pi_extension.ts`, `scripts/alongkit/runtime.py`, `scripts/alongkit/commands/doctor.py`, `tests/test_opencode_runtime.py`, `tests/test_hooks_pi.py`, `docs/topic--runtime-hooks-and-gates.md`

## Problem & Root Cause (verified by running both bridges on Windows with a decoy script)
- `findAlongHook` in both bridges checks `<project>/scripts/along_hook.py`,
  `<project>/.along/scripts/along_hook.py` and the same paths under the current directory first. The decoy ran
  and the projection write was allowed.
- `resolvePythonCommand` prefers `<project>/.along/venv`.
- The final fallback starts a bare `python` or `python3`. `PATH` may contain the project's active
  virtual environment, and on Windows a bare command name may also be looked up in the current directory.
  Removing the explicit candidates is therefore not enough for REQ-2.

## Design / Decisions
- Hook script order in both bridges: `ALONG_ENGINE_DIR/bin`, `ALONG_HOME/bin`, `~/.along/bin`,
  `ALONG_HOOK_SCRIPT`. The Python side (`resolve_installed_hook_script`) starts with the same first three.
- Interpreter order: `ALONG_PYTHON`, `ALONG_HOME/venv`, `~/.along/venv`, then an absolute path found on `PATH`.
- The `PATH` lookup is done in the bridge, skips empty and relative entries and every folder inside the
  project, and always passes an absolute path to `spawnSync`.
- `ALONG_*` variables are the user's own settings and are not filtered.
- The Along source repository gets no exception (ADR-2026-12-25--one-installed-engine-and-hard-stop).
- No installed hook: the bridge stays inactive, as today. No interpreter: the tool call is denied with a clear
  message, as a failed spawn is today.
- Both files stay self-contained (each is installed as a single file). A test keeps the shared functions equal.

## Steps

### Step 1: Failing tests
**Files**: `tests/test_opencode_runtime.py`, `tests/test_hooks_pi.py`
- The existing `test_node_plugin_module_contract` plants its fake hook in `<project>/scripts/`, which is the
  defect itself. Move that fake hook to `<ALONG_HOME>/bin/along_hook.py`; keep its assertions.
- Decoy script test for each bridge: marker-writing scripts in both project locations, a recording hook in
  `ALONG_HOME/bin`. After one tool call no marker exists and the installed hook was called. Repeat with the
  process working directory set to the project.
- Decoy interpreter test for each bridge: a fake interpreter in `<project>/.along/venv`, and one in
  `<project>/.venv` placed first on `PATH`. Neither is started.
  - Linux: an executable shell script that writes the marker.
  - Windows: `python.exe` cannot be a script, so assert on the resolved command. Expose the resolver to the
    test through a copy of the module text with an extra export; do not add exports to the shipped file, since
    OpenCode loads plugin exports.
- The Pi file is TypeScript. Run it with Node when type stripping is available, otherwise skip. Static checks on
  its text (no project candidates) always run.

### Step 2: Resolver change in both bridges
**Files**: `scripts/alongkit/hooks/opencode_plugin.js`, `scripts/alongkit/hooks/pi_extension.ts`
- `findAlongHook()` takes no project argument.
- `resolvePythonCommand(projectDir)` uses the project only to exclude folders. Compare real paths
  (`fs.realpathSync`) with `path.relative`, so symlinks and Windows letter case are handled.
- Windows names: `py.exe` (with `-3`), then `python.exe`. Entries under `Microsoft\WindowsApps` come last,
  because they may hold the Store stub. POSIX names: `python3`, then `python`.
- `cachedPython` becomes a map keyed by project folder: the excluded folders differ per project.

### Step 3: Doctor reports a changed bridge file (REQ-3)
**Files**: `scripts/alongkit/runtime.py`, `scripts/alongkit/commands/doctor.py`
- `opencode_plugin_audit` already compares with the template, but the result is shown only when OpenCode is the
  current runtime. Add the same comparison for the Pi extension and report both whenever the file exists.
- Compare with CRLF normalised. Honour `OPENCODE_HOME` and `PI_CODING_AGENT_DIR`.
- `[WARN]` with the exact reinstall command. Users keep the vulnerable copy until they reinstall, so this
  message matters.

### Step 4: Documentation
**Files**: `docs/topic--runtime-hooks-and-gates.md`
- Section 2.5: the resolution order for both bridges, and that a project's script or interpreter is never used.

## Windows and Linux
- Use `path.delimiter`, `path.join` and `process.platform`; no hard-coded separators.
- Keep `windowsHide: true` (an existing test checks it).

## Verification
- `python .along/scripts/test.py tests/test_opencode_runtime.py -q` and
  `python .along/scripts/test.py tests/test_hooks_pi.py -q`, then the full suite.
- Manual on Linux: install into a throwaway `HOME`, repeat the ticket's reproduction with both bridges.
- Windows: the `python` CI job (`[ci: python]`).

## Out of scope
- Argument parsing in the preflight: `bug--opencode-read-containment-bypass`.
