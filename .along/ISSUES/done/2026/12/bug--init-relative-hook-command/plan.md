# Plan: Fix repo-relative hook commands written by `along init` in consumer repositories

Execution Mode: Role-Based

Order in Line A: #1 (unblocks `bug--codex-hooks-not-enforced` and fresh-repo probes in `spike--acp-runtime-hook-parity`)

## Scope & Architecture

### Root Cause & Architectural Contradiction (Verified in Code)

1. **`get_hook_command()` hardcodes a dev-only relative path (`scripts/alongkit/hooks/config.py:335-341`)**:
   - For `is_global=False`, `get_hook_command(runtime, event, is_global=False)` unconditionally returns `python scripts/along_hook.py --runtime <rt> --event <ev>`.
   - `scripts/along_hook.py` exists ONLY inside the Along source repository (`repo.is_dev_repo(repo_root) == True`). In every consumer repository, `python scripts/along_hook.py` exits with code 2 (`can't open file '.../scripts/along_hook.py'`), which Claude Code (`UserPromptSubmit` / `PreToolUse`), Codex, DSH, and Cursor treat as a hard block.
2. **`along_init.py` and `along_update.py` directly contradict each other**:
   - `scripts/along_init.py:274` runs `along hook install --runtime all` (local project install, `is_global=False`), writing `.agents/hooks.json`, `.claude/settings.json`, `.codex/hooks.json`, `.cursor/hooks.json`, `.opencode/plugins/along-gates.js`, `.dsh/along-hooks.json` + `.dsh/cordis.patch.yml`, and `.pi/extensions/along-gates.ts` into every consumer repository.
   - Immediately afterwards, `scripts/along_update.py:472` calls `purge_local_along_hooks(ctx_dir)` (`hooks/config.py:1576-1748`), which strips local Along hooks from consumer repos because global hooks (`~/.gemini/config/hooks.json`, `~/.claude/settings.json`, `~/.codex/hooks.json`, `~/.config/opencode/plugins/along-gates.js`, `~/.dsh/profiles/*`, `~/.pi/agent/extensions/along-gates.ts`) are the canonical installation target.
   - Furthermore, writing project-level hooks when global hooks are installed causes double hook execution per tool call (global + project hooks are additive in Claude Code and Codex), triggers Codex's untrusted-project-hook block on fresh repositories, and pollutes git working trees with machine-specific paths if committed.
   - Notice also two gaps in `purge_local_along_hooks()` (`hooks/config.py:1576-1748`): it currently forgets to purge `.opencode/plugins/along-gates.js` and `.dsh/along-hooks.json` / `.dsh/cordis.patch.yml` (`along-hooks-bridge` entry) in consumer repositories.
   - Notice also a gap in `opencode_plugin.js:79` and `pi_extension.ts:31`: `findAlongHook()` ignores `process.env.ALONG_HOME` (hardcoding `os.homedir()/.along/bin/along_hook.py`) and has no fallback when Along runs from a source checkout or wheel/editable install without `~/.along/bin/along_hook.py`.

### Design Decisions

1. **Canonical hook script resolution (`resolve_installed_hook_script(repo_root=None)`)**:
   - In `scripts/alongkit/hooks/config.py`, resolve the executable `along_hook.py` path deterministically:
     1. If `repo_root` is the Along dev repo (`repo.is_dev_repo(repo_root)` and `<repo_root>/scripts/along_hook.py` exists) and `is_global=False`: return relative `"scripts/along_hook.py"` so the Along repository's own tracked hooks remain portable across machines.
     2. Otherwise (global install OR local install in a non-dev consumer repo): resolve an existing absolute `along_hook.py` path in order:
        - `<ALONG_HOME or ~/.along>/bin/along_hook.py` (via `service_config.resolve_global_dir()` / `repo.global_along_dir()`), if `os.path.isfile(...)`;
        - `repo.resolve_tool_script("along_hook.py", repo_root)` (covers `alongkit/engines/along_hook.py` in wheel / `uv tool` installs and `<checkout>/scripts/along_hook.py` when running `along` directly from a source checkout before `install.ps1` / `install.sh`);
     3. Format via `_format_hook_script_path(...)` (forward slashes, Windows 8.3 short-path or safe quoting on whitespace). If no existing `along_hook.py` file can be found on disk, `install_*_hooks` returns `("failed", ...)` rather than writing a dead command.
2. **Global-first policy in `along init` (`scripts/along_init.py:274`)**:
   - In the Along dev repo (`repo.is_dev_repo(root)`): `along init` keeps running local `along hook install --runtime all` (maintaining tracked repo-relative dev hooks).
   - In any consumer repo (`not repo.is_dev_repo(root)`):
     - `along init` does NOT write project-level hook manifests when global hooks are installed (or installs/refreshes global user-level hooks + `reconcile_attribution` instead, matching `along update`), and calls `purge_local_along_hooks(root)` so re-running `along init` on an already-broken consumer repo cleans up any previously written broken `scripts/along_hook.py` project hooks!
     - If an operator explicitly runs `along hook install --runtime <rt>` (without `--global`, e.g. for opt-in local Cursor hooks or an isolated container with no global home), `get_hook_command(..., is_global=False, repo_root=repo_root)` writes the verified absolute path to the installed `along_hook.py` (REQ-1) so every written local hook command actually starts.
   - Extend `purge_local_along_hooks()` to also clean `.opencode/plugins/along-gates.js` and `.dsh/along-hooks.json` + the `along-hooks-bridge` entry in `.dsh/cordis.patch.yml` in consumer repos.
   - Update `opencode_plugin.js` and `pi_extension.ts` `findAlongHook()` to check `process.env.ALONG_HOME` before `os.homedir()/.along`, and embed/fall back to `process.env.ALONG_HOOK_SCRIPT` if set.
3. **`along doctor` broken hook script path detection (`scripts/alongkit/hooks/config.py` & `scripts/alongkit/commands/doctor.py`, REQ-2)**:
   - Add `extract_hook_script_path(command: str, base_dir: Optional[str] = None) -> Optional[str]` and `audit_hook_command_paths(repo_root: Optional[str] = None) -> List[Dict[str, Any]]` in `alongkit.hooks.config`.
   - Inspect every Along hook entry across project manifests (`.agents/hooks.json`, `.claude/settings.json`, `.claude/settings.local.json`, `.codex/hooks.json`, `.cursor/hooks.json`, `.dsh/along-hooks.json`, plus `.dsh/cordis.patch.yml` `configPath`) and global manifests.
   - Parse the target `along_hook.py` argument (handling quoted paths, forward slashes, `~`, and relative paths resolved against `repo_root`). If the resolved script file does not exist on disk (or in a non-dev repo points to relative `scripts/along_hook.py`), record a broken-hook finding with `runtime`, `manifest_path`, `event`, `command`, `missing_script`, and exact remediation (`along update` / ` purge` for spurious consumer project hooks, or `along hook install --runtime <rt> [--global]`).
   - In `commands/doctor.py` (`_doctor_runtime_checks`), report each broken hook command as `[FAIL]` and increment `errors` (exit code 1) so broken project hooks never hide behind `[WARN]`.

## Steps

### Step 1: Fix `get_hook_command`, local hook installers, and consumer-repo purge completeness
- **Files**: `scripts/alongkit/hooks/config.py`, `scripts/alongkit/hooks/opencode_plugin.js`, `scripts/alongkit/hooks/pi_extension.ts`.
- Add `resolve_installed_hook_script(repo_root: Optional[str] = None, is_global: bool = False) -> Optional[str]` using `repo.is_dev_repo`, `service_config.resolve_global_dir()` (`ALONG_HOME`-aware), and `repo.resolve_tool_script("along_hook.py", repo_root)`.
- Thread `repo_root: Optional[str] = None` into `get_hook_command()`, `get_antigravity_hook_manifest()`, `get_claude_hook_manifest()`, `get_codex_hook_manifest()`, `get_cursor_hook_manifest()`, `get_dsh_hook_manifest()`, and `_write_dsh_hooks_file()`, passing `repo_root` from `install_*_hooks()`. Fail cleanly (`"failed"`) if no existing `along_hook.py` can be resolved.
- Extend `purge_local_along_hooks()` to also purge `.opencode/plugins/along-gates.js` and `.dsh/along-hooks.json` + the `along-hooks-bridge` entry in `.dsh/cordis.patch.yml` in non-dev consumer repos.
- Update `findAlongHook()` in `opencode_plugin.js` and `pi_extension.ts` to honour `process.env.ALONG_HOME`.

### Step 2: Stop `along init` from writing redundant/broken project hooks in consumer repos and wire `along doctor` path validation
- **Files**: `scripts/along_init.py`, `scripts/alongkit/hooks/config.py`, `scripts/alongkit/runtime.py`, `scripts/alongkit/commands/doctor.py`.
- In `scripts/along_init.py` (`run_pipeline`):
  - When `repo.is_dev_repo(root)` is True: keep `along hook install --runtime all` (local dev repo hooks).
  - When `repo.is_dev_repo(root)` is False: purge any stale/broken local Along hooks in `root` (`purge_local_along_hooks(root)`), ensure global hooks are installed if missing (`along hook install --runtime all --global` excluding opt-in Cursor global hooks, matching `install.py` / `along_update.py`), and run `along hook attribution --repo-root <root>`.
- Implement `audit_hook_command_paths(repo_root)` in `alongkit.hooks.config`, expose it in `runtime.runtime_report()`, and print `[FAIL]` in `commands/doctor.py` (`errors += 1`) whenever any project or global hook entry points to a non-existent `along_hook.py` script or `.dsh/cordis.patch.yml` points to a missing `configPath`.

### Step 3: Hermetic regression tests and documentation sync
- **Files**: `tests/test_init_hook_commands.py` (new), `tests/test_update_and_hooks_hardening.py`, `docs/topic--runtime-hooks-and-gates.md`, `skills/along-init/SKILL.md`.
- Write hermetic tests (all with `tempfile.TemporaryDirectory()` and isolated `ALONG_HOME` / `HOME`, never mutating developer `~`):
  1. `along init` on a fresh non-dev fixture repo leaves zero hook commands pointing to relative `scripts/along_hook.py` (and cleans up pre-existing broken project `scripts/along_hook.py` entries on re-init).
  2. Explicit `along hook install --runtime all` (local, without `--global`) on a non-dev fixture repo writes hook commands for Antigravity, Claude, Codex, Cursor, and DSH whose extracted `along_hook.py` path exists on disk (`os.path.isfile(script_path)` is True) and executes `--help` / `eval` with exit 0.
  3. `along hook install --runtime all` inside a simulated dev repo (`is_dev_repo == True`) still writes portable `python scripts/along_hook.py ...`.
  4. `along doctor` on a consumer repo seeded with `"command": "python scripts/along_hook.py --runtime claude --event UserPromptSubmit"` in `.claude/settings.json` exits non-zero with `[FAIL]` naming `.claude/settings.json` and the missing script path.
- Update `docs/topic--runtime-hooks-and-gates.md` and `skills/along-init/SKILL.md`, then run `along kb-sync`.

## Verification Plan
- `python .along/scripts/test.py tests/test_init_hook_commands.py tests/test_update_and_hooks_hardening.py -q`
- `python .along/scripts/test.py -q`
- `python scripts/along_kb_sync.py --check`
- `along sanitize` and `along lint`

## Requirement -> Step map
| Requirement | Steps |
| :--- | :--- |
| REQ-1 non-dev hook install writes runnable command / no broken project hooks when global hooks installed | 1, 2 |
| REQ-2 `along doctor` reports project hook commands whose script path does not exist | 2 |
| REQ-3 test runs `along init` on non-dev fixture repo and verifies every written hook command points to an existing script | 3 |

## Risks & Edge Cases
- **Windows path quoting in Git Bash / `cmd.exe`**: `_format_hook_script_path` already converts backslashes to forward slashes and resolves 8.3 short names when spaces exist; Step 1 reuses `_format_hook_script_path` for all absolute paths so Claude Code's Git Bash runner on Windows never strips backslashes.
- **Wheel / `uv tool` installs without `~/.along/bin/`**: `resolve_installed_hook_script` falls back to `repo.resolve_tool_script("along_hook.py", repo_root)` (`alongkit/engines/along_hook.py`), avoiding any assumption that `install.ps1` / `install.sh` was used.
- **Hermetic test isolation**: `along init` pipeline tests must set `ALONG_HOME` / `HOME` / `USERPROFILE` to a temp directory so global hook checks never touch the operator's live `~/.claude` or `~/.codex`.
