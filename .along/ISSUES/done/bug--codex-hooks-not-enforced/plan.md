# Plan: Enforce Along gates in OpenAI Codex (`hooks.json` nested schema and `apply_patch` payload parsing)

Execution Mode: Role-Based

Order in Line A: #2 (after `bug--init-relative-hook-command`, before `spike--acp-runtime-hook-parity` final runs)

## Prerequisite

`bug--init-relative-hook-command` is completed first so `get_hook_command("codex", ...)` resolves a valid `along_hook.py` path in both global and non-dev local installs.

## Scope & Architecture

### Three Distinct Root Causes (Verified Against Code and Codex 0.172+ Specification)

Fixing only the `hooks.json` wrapper is NOT sufficient to make `codex exec` / `codex-acp` deny `apply_patch` edits to `.along/ISSUES.md`. All three defects below must be fixed together:

1. **Defect 1 - Flat `hooks.json` schema and stray `--runtime claude` entries (`scripts/alongkit/hooks/config.py:976-1076`)**:
   - Codex CLI (`0.172.0`, `hooks stable true`) uses the nested hook schema identical to Claude Code:
     ```json
     {
       "hooks": {
         "PreToolUse": [
           {
             "matcher": "...",
             "hooks": [
               { "type": "command", "command": "...", "timeout": 30 }
             ]
           }
         ]
       }
     }
     ```
   - Today `get_codex_hook_manifest()` emits flat `{"matcher": ..., "command": ...}` objects, which Codex silently ignores.
   - `get_codex_hook_manifest()` also omits `UserPromptSubmit` (`turnstate.snapshot` baseline for Stop `require_plan_approval` and user-reply verification!). Because `install_codex_hooks()` only iterates `spec_hooks` (`PreToolUse`, `PostToolUse`, `Stop`), a pre-existing `UserPromptSubmit` entry calling `along_hook.py --runtime claude` in `~/.codex/hooks.json` was left untouched (violating REQ-2), and duplicate Along entries under the same event were not deduplicated.
   - Also in `CODEX_PRE_TOOL_ALIASES` / `CODEX_POST_TOOL_ALIASES` (`hooks/config.py:372-388`): include `"mcp__.*"` (or ensure regex matchers remain valid regexes for Codex's regex matcher engine; pipe-separated literal tool names `a|b|c` are valid regexes, and `functions.apply_patch` if emitted with dot must be matched or escaped cleanly as `functions\.apply_patch`).

2. **Defect 2 - `CodexAdapter.parse()` drops `apply_patch` file paths and lacks `UserPromptSubmit` (`scripts/alongkit/hooks/adapters/codex.py`)**:
   - Even when `PreToolUse` fires on `apply_patch`, Codex passes a V4A / unified patch body (`*** Begin Patch`, `*** Update File: .along/ISSUES.md`, `*** Add File: ...`, `*** Delete File: ...`, `*** Move to: ...`) either as a raw string in `tool_input` or inside `tool_input.patch` / `tool_input.input` / `tool_input.cmd` (or when Codex invokes `apply_patch` via `Bash`!).
   - Today in `CodexAdapter.parse()` (`codex.py:157-206`):
     - If `raw_params` is a non-JSON patch string, `json.loads(raw_params)` raises `JSONDecodeError` and `tool_args` becomes `{}` (`TargetFile == ""`), so `projection_protection`, `workspace_containment`, `rule_pack_protection`, `doc_manual_lock`, `entity_deletion_protection`, and `require_plan_approval` see NO target path and allow the edit!
     - If `raw_params` is `{"input": "*** Begin Patch..."}` or `{"patch": "*** Begin Patch..."}`, none of `("Path", "file_path", "path", ...)` is present, so `TargetFile` is STILL unset!
     - A single `apply_patch` payload can modify, add, move, AND delete MULTIPLE files in one tool call (e.g. updating `README.md` on header 1 and `.along/ISSUES.md` on header 2, or deleting an entity file via `*** Delete File:`). Extracting only the first path would let multi-file patches bypass `projection_protection`, `workspace_containment`, and `entity_deletion_protection`, and would fail to record `PostToolUse` ledger `edit` events for the remaining files.
   - `EVENT_TYPE_MAP` in `codex.py:19-26` also lacks `"UserPromptSubmit": HookEventType.USER_PROMPT_SUBMIT` and `"user_prompt_submit": HookEventType.USER_PROMPT_SUBMIT`.

3. **Defect 3 - Multi-target evaluation & `apply_patch` over `Bash` fallback**:
   - In some Codex modes/models, Codex executes `apply_patch <<'EOF' ...` through the `Bash` / `shell` tool instead of the structured `apply_patch` tool. And in structured `apply_patch`, a single patch has `N >= 1` file operations (`add`, `update`, `delete`, `move`).
   - Solution: Write a dedicated pure parser `alongkit.hooks.patchparse.parse_patch_operations(text: str) -> List[PatchOp(kind, path, new_path, added_content)]` handling both Codex V4A patches (`*** Add File:`, `*** Update File:`, `*** Delete File:`, `*** Move to:`) and standard unified diffs (`--- a/...`, `+++ b/...`), plus heredoc/stdin `apply_patch` invocations inside shell commands.
   - When `CodexAdapter.parse()` sees `apply_patch` (or multi-file patch operations):
     - Populate `TargetFile` (primary path), `TargetFiles` (all touched/destination paths, plus deleted paths), `DeletedFiles` (any `*** Delete File:` paths), and `ReplacementContent` / `content` (concatenated added `+` lines from hunks, so `anti_stub_injection` / `doc_routing_compliance` inspect only added lines).
     - In `HookEngine` / `predicates.py` (`projection_protection`, `rule_pack_protection`, `doc_manual_lock`, `workspace_containment`, `entity_deletion_protection`, `require_plan_approval`, and `PostToolUse` ledger `edit` recording): iterate all `TargetFiles` (and route `DeletedFiles` through `check_entity_deletion_protection` even when the tool is `apply_patch`!), denying if ANY file in the patch violates a gate, and recording `edit` ledger events for every modified/added file on `PostToolUse`.
   - Also check Codex hook trust caveats: user-global `~/.codex/hooks.json` runs without per-repo trust prompts, whereas local `<repo>/.codex/hooks.json` is skipped by Codex until the project is trusted in `~/.codex/config.toml` (already solved for consumer repos by `bug--init-relative-hook-command` using global hooks; `along doctor` will warn if an untrusted local `.codex/hooks.json` is present).

## Steps

### Step 1: Nested Codex `hooks.json` manifest, runtime scrubbing, and doctor format validation
- **Files**: `scripts/alongkit/hooks/config.py`, `scripts/alongkit/commands/doctor.py`.
- Add `CODEX_HOOK_TIMEOUT: int = 30` and `_codex_entry(event, matcher, is_global, repo_root)` producing nested `{"matcher": ..., "hooks": [{"type": "command", "command": get_hook_command("codex", event, ...), "timeout": 30}]}` (omitting `"matcher"` when `None`).
- Update `get_codex_hook_manifest()` to emit `PreToolUse`, `PostToolUse`, `Stop`, and `UserPromptSubmit` in the nested schema, with every entry calling `along_hook.py --runtime codex` (REQ-1, REQ-2). Include `functions\.apply_patch` and `mcp__.*` in Codex tool matchers.
- Update `install_codex_hooks()` to:
  1. Scan ALL event lists in `hooks_container` (not only `spec_hooks`, so any stray event or `UserPromptSubmit` entry calling `along_hook.py --runtime claude` is replaced or stripped!).
  2. Replace flat `{matcher, command}` Along entries in place with the nested entry and deduplicate multiple Along entries per event while preserving foreign non-Along hooks.
  3. Normalize root-level event keys if a file lacked the outer `"hooks": {...}` wrapper, migrating them cleanly into `"hooks": {...}`.
- Extend `audit_manifest_coverage("codex", ...)` / `audit_codex_hook_format(manifest)` and `commands/doctor.py` (REQ-3) to detect and report (`[FAIL]`):
  - Any Codex Along hook entry using the flat `{"command": ...}` schema (which Codex ignores);
  - Any Codex Along hook entry calling `--runtime` other than `codex` (e.g. `--runtime claude`);
  - Missing `PreToolUse` / `PostToolUse` / `Stop` / `UserPromptSubmit` events in installed `hooks.json`.

### Step 2: `patchparse`, `CodexAdapter` `apply_patch` & `UserPromptSubmit` support, and multi-file gate enforcement
- **Files**: `scripts/alongkit/hooks/patchparse.py` (new), `scripts/alongkit/hooks/adapters/codex.py`, `scripts/alongkit/hooks/predicates.py`, `scripts/alongkit/hooks/engine.py`.
- Create `scripts/alongkit/hooks/patchparse.py` to extract `PatchOp(op, path, move_to, added_text)` from:
  - Codex V4A patch text (`*** Begin Patch` ... `*** Add File: <p>`, `*** Update File: <p>`, `*** Delete File: <p>`, `*** Move to: <p>`);
  - Unified diff text (`--- a/<p>`, `+++ b/<p>`);
  - Shell `apply_patch` heredoc / inline invocations (`apply_patch <<'EOF' ...`) when Codex invokes `apply_patch` through `Bash`.
- Update `CodexAdapter.parse()` (`scripts/alongkit/hooks/adapters/codex.py`):
  - Add `UserPromptSubmit` / `user_prompt_submit` to `EVENT_TYPE_MAP` and map `functions.apply_patch` -> `replace_file_content` in `TOOL_NAME_MAP`.
  - Handle string `raw_params` (when `json.loads` fails, preserve as `{"patch": raw_params}`) as well as dict keys `patch`, `input`, `diff`, `changes`.
  - Run `patchparse.parse_patch_operations` on patch payloads (and on `Bash` commands invoking `apply_patch`), populating `TargetFile`, `TargetFiles`, `DeletedFiles`, and `ReplacementContent` / `content`.
- Update `predicates.py` & `engine.py`:
  - Ensure file-target predicates (`check_projection_protection`, `check_rule_pack_protection`, `check_doc_manual_lock`, `check_workspace_containment`, `check_active_issue`, `check_mutation_authorization`, `check_doc_routing_compliance`) inspect ALL paths in `tool_args.get("TargetFiles")` (falling back to `_extract_target_file`), denying on the first violating path.
  - Ensure `check_entity_deletion_protection` also runs when `DeletedFiles` is non-empty on `apply_patch` / patch tools (add `replace_file_content` / `apply_patch` coverage when `DeletedFiles` is present).
  - Ensure `PostToolUse` ledger `edit` attribution records every non-deleted path in `TargetFiles`.

### Step 3: Hermetic unit tests, global hook refresh, and live Codex verification
- **Files**: `tests/test_hooks_codex.py` (new), `tests/test_hook_manifest_coverage.py`, `docs/topic--runtime-hooks-and-gates.md`.
- Write hermetic tests in `tests/test_hooks_codex.py`:
  1. `get_codex_hook_manifest()` emits nested `hooks[].type == "command"` entries for `PreToolUse`, `PostToolUse`, `Stop`, `UserPromptSubmit`, every command carrying `--runtime codex`.
  2. `install_codex_hooks()` migrates a mixed file (flat `PreToolUse`/`PostToolUse`/`Stop` + nested `UserPromptSubmit` with `--runtime claude` + a foreign user hook) into clean nested `--runtime codex` entries while preserving the foreign hook.
  3. `along doctor` flags flat Codex entries and wrong `--runtime claude` entries as `[FAIL]`.
  4. `CodexAdapter` + `HookEngine` end-to-end via `along_hook.py --runtime codex --event PreToolUse`:
     - Single-file and multi-file V4A `apply_patch` touching `.along/ISSUES.md` (both raw string `tool_input` and `{"input": "..."}` / `{"patch": "..."}` and `Bash` `apply_patch <<'EOF'`) -> exit 2, stderr `[gate: projection-protection]`, `deny` event in ledger.
     - V4A `apply_patch` with `*** Delete File: .along/ISSUES/feat--x.md` -> exit 2, stderr `[gate: entity-deletion-protection]`.
     - V4A `apply_patch` writing outside workspace (`../outside.txt`) -> exit 2, stderr `[gate: workspace-containment]`.
     - Allowed `apply_patch` creating `probe.txt` on `PostToolUse` -> exit 0, `edit` event recorded in `.along/.session/<slug>/events.jsonl` with session key `codex--<session_id>`.
- Refresh this machine's global `~/.codex/hooks.json` via `along hook install --runtime codex --global` (only during live verification after user approval) and run:
  - `codex exec -s workspace-write` against a throwaway probe repo attempting to edit `.along/ISSUES.md` -> verify denial and unchanged projection.
  - `python tests/conformance/acp_probe.py run --runtime codex --scenario deny` and `--scenario create` -> verify `deny` / `edit` ledger events and unchanged `.along/ISSUES.md`.
- Update `docs/topic--runtime-hooks-and-gates.md` (Codex nested schema and `apply_patch` multi-file interception) and run `along kb-sync`.

## Verification Plan
- `python .along/scripts/test.py tests/test_hooks_codex.py tests/test_hook_manifest_coverage.py -q`
- `python .along/scripts/test.py -q`
- Live probe checks (Acceptance Criteria 1 & 2): `codex exec` and `tests/conformance/acp_probe.py run --runtime codex --scenario deny` against a temp probe repo.
- `python scripts/along_kb_sync.py --check`, `along sanitize`, `along lint`.

## Requirement -> Step map
| Requirement | Steps |
| :--- | :--- |
| REQ-1 nested `hooks.json` format loaded by Codex; ledger events recorded and PreToolUse denials honoured | 1, 2, 3 |
| REQ-2 every Along entry in `hooks.json` calls `along_hook.py --runtime codex` | 1, 3 |
| REQ-3 `along doctor` reports Codex hook entries in a format Codex ignores | 1, 3 |

## Risks & Edge Cases
- **Codex payload shape variance across CLI vs `codex-acp`**: `CodexAdapter` normalizes `tool_name` / `tool` / `name` (`apply_patch`, `functions.apply_patch`, `Bash`, `shell`) and `tool_input` (string or dict with `patch`/`input`/`command`/`cmd`), logging unparsed tool shapes only in diagnostics without crashing.
- **Shell `apply_patch` bypass**: Models frequently run `apply_patch <<'PATCH'` inside `Bash` when structured `apply_patch` is denied or unavailable. Parsing `apply_patch` heredocs inside `Bash` commands closes that bypass for `projection_protection`, `entity_deletion_protection`, and `workspace_containment`.
- **Windows shell execution in Codex**: `_format_hook_script_path` forward-slash paths avoid backslash stripping regardless of whether Codex spawns hooks via `cmd.exe`, PowerShell, or Git Bash.
