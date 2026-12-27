# Plan: OpenCode reads and searches go through workspace containment

Execution Mode: Direct
Order: 2
Depends on: none
Touches: `scripts/alongkit/hookpreflight.py`, `tests/test_hook_activation.py`, `tests/test_opencode_runtime.py`

## Problem & Root Cause (verified in code and by driving the installed plugin on Windows)
- The plugin sends arguments as `tool_args`. `hookpreflight._tool` reads only `tool_input`, `input` and
  `toolCall.args`, so it returns `{}`.
- `is_workspace_read` then finds no path, falls back to `cwd` and answers "workspace read, allow".
- `_PATH_KEYS` lacks `filePath`, so reading `tool_args` alone does not fix `read`.
- `read` and `grep` are in `READ_TOOLS`; `glob` and `list` in lower case are not, which is why those two
  are denied correctly today.
- The full pipeline is right: the generic adapter already accepts `tool_args` and `filePath`.

## Design / Decisions
- The preflight only answers when it understands the call. Arguments without a recognised path go to the
  full pipeline (REQ-3), so the next unknown argument name fails safe instead of open.
- Accept the same argument containers, in the same order, as the generic adapter: `tool_input`,
  `tool_args`, `parameters`, `arguments`, `args`, `input`.
- Consequence: a `Grep` or `Glob` with a pattern and no path no longer gets the fast answer. This costs one
  pipeline run and changes no decision.

## Steps

### Step 1: Failing tests
**Files**: `tests/test_hook_activation.py`, `tests/test_opencode_runtime.py`
- Preflight unit cases with the OpenCode payload shape (`tool_name`, `tool_args`, `cwd`):
  - `read` with `filePath` in a credential store of the isolated home: `None` (goes to the pipeline);
  - `grep` with `path` in a credential store: `None`;
  - `grep` whose `include` is an absolute path outside the root: `None`;
  - `read` with an unknown path key: `None`;
  - `read` with `filePath` inside the workspace, absolute and relative: the fast allow.
- Hook subprocess with `--runtime opencode` and the isolated home: `read` and `grep` on the credential store
  exit 2; the workspace read exits 0.
- Node test through the real plugin's `execute.before`: `read` of the credential file throws, the workspace
  read does not. Skip when `node` is absent, as the existing contract test does.
- Use dummy files in the isolated home, never a real credential store.

### Step 2: Fix the preflight
**Files**: `scripts/alongkit/hookpreflight.py`
- `_tool`: take the first container that is a dict from the list above; keep the `toolCall` branch.
- `_PATH_KEYS`: add `filePath`. The filter check also covers `include`.
- `is_workspace_read`: when `args` is not empty and no `_PATH_KEYS` value is found, return False. The
  fallback to `cwd` stays only for empty arguments.
- `_target_path` uses the same `_tool`, so multi-root routing now sees OpenCode paths too; cover it with one
  case of two Along roots.

### Step 3: Check the other runtimes
- Run the preflight cases once per payload shape (claude, codex, cursor, dsh, pi, antigravity, opencode) in a
  table test: a credential-store read never gets the fast allow.

## Windows and Linux
- Build paths with `os.path.join` and `os.path.expanduser`; add one Windows-only case with a different drive
  letter case and forward slashes.
- `docs/` and `.along/` reads keep going to the pipeline on both systems.

## Verification
- `python .along/scripts/test.py tests/test_hook_activation.py -q` and
  `python .along/scripts/test.py tests/test_opencode_runtime.py -q`, then the full suite.
- Windows: the `python` CI job (`[ci: python]`).

## Out of scope
- Which hook script and interpreter the plugin starts: `bug--bridges-run-repo-local-hook`.
