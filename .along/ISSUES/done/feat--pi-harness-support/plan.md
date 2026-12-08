# Execution Plan: Pi Coding Agent Runtime, Skills & Pipeline Integration

Execution Mode: Role-Based

Order in Roadmap: #5 (Depends on `#1: feat--universal-pipeline-orchestrator`; independent of `#2`..`#4`, recommended before `#6` so unified service launches all supported harnesses out of the box)

## Goal

Integrate Pi Coding Agent (`pi`) into Along as a first-class runtime adapter (`RUNNER_MAP` + `stages:` pipelines + `${env:...}` + native `--thinking` effort), global/local skill installer target (`~/.pi/agent/skills/`), and TypeScript extension gate bridge.

## Architecture & Invariants (Critical Guardrails)

1. **Upstream Pi Directory Layout (`~/.pi/agent/`, NOT `~/.pi/`)**:
   - Pi discovers user-scope skills under `~/.pi/agent/skills/<skill>/SKILL.md` and user-scope extensions under `~/.pi/agent/extensions/*.ts` (overridable via `PI_CODING_AGENT_DIR`).
   - Because `alongkit.install.planned_files()` installs `FOLDER_PROVIDERS` into `os.path.join(homes.provider_home(provider), "skills", skill)`, `Homes.defaults()` MUST define:
     `"pi": os.environ.get("PI_CODING_AGENT_DIR") or os.path.join(home, ".pi", "agent")`
     (matching how `"antigravity"` points to `~/.gemini/config`).
   - `alongkit.install.mcp_target("pi", homes)` MUST handle `"pi"` explicitly (`verified=False`, reporting that Pi uses skills/CLI rather than built-in MCP config) so iterating over `PROVIDERS` in `install.ps1 -RegisterMcp` and `tests/test_installers.py` never raises `ValueError("unknown provider: pi")`.
   - Update all 4 installer/updater touchpoints in lockstep: `scripts/alongkit/install.py`, `scripts/install_manifest.py` (`--target pi`, `--pi-home`), `install.ps1` (`-Target pi`, `-PiHome`), `install.sh` (`--target pi`, `--pi-home`), and `scripts/along_update.py` (`get_global_skill_paths()` + global skill sync targets).

2. **`PiRunner` Headless CLI Contract (`scripts/alongkit/runner/pi.py`)**:
   - Command structure: `[binary, "-p", "--mode", "json", "--no-session"]` (`--no-session` avoids polluting operator TUI session history during automated runs).
   - Model & provider flags: if `self.model` is set, pass `["--model", self.model]` (supports `<provider>/<model>` pattern directly; `VALUE_FLAGS` includes `--model`, `--provider`, `--thinking`, `--mode`, `--tools`, `--session-dir`).
   - Effort translation (from `#1`): when `self.effort` is set (and `--thinking` is not already in `extra_args`), pass `["--thinking", self.effort]`.
   - Prompt delivery: `brief_via_stdin = True` (or positional/stdin supported cleanly; test multiline prompts on Windows and POSIX).
   - `RUNTIME_ENV_ALLOW`: `{"ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL", "OPENAI_API_KEY", "OPENAI_BASE_URL", "GEMINI_API_KEY", "OPENROUTER_API_KEY", "PI_CODING_AGENT_DIR"}` and `RUNTIME_ENV_ALLOW_PREFIXES = ("PI_",)`.
   - `parse_output()`: parse JSONL events (`message_update` / assistant text chunks, `tool_execution_*` / `toolcall_*` file paths for `write`/`edit`, usage token counts & cost) into `{"outcome", "usage", "changed_files", "handoff_note", "text"}`.

3. **Hook Adapter & TypeScript Extension Bridge (`hooks/adapters/pi.py`, `hooks/config.py`, `along_hook.py`, `hookpreflight.py`)**:
   - `PiAdapter` (`scripts/alongkit/hooks/adapters/pi.py`, registered in `ADAPTERS["pi"]` in `scripts/alongkit/hooks/adapters/__init__.py` and handled in `scripts/alongkit/hookpreflight.py`):
     - Normalizes Pi's 4 built-in tools to Along canonical names BEFORE gate evaluation so `normalize.py` never logs false `_along_unmapped_tool` entries:
       - `"bash"` -> `"bash"` (maps `command` -> `CommandLine` / `command`)
       - `"read"` -> `"read_file"` (maps `path` -> `TargetFile` / `file_path`)
       - `"write"` -> `"write_to_file"` (maps `path` -> `TargetFile`, `content` -> `CodeContent`)
       - `"edit"` -> `"replace_file_content"` (maps `path` -> `TargetFile`, `newText` -> `ReplacementContent` / `content`)
   - `install_pi_hooks()` in `scripts/alongkit/hooks/config.py` + `--runtime pi` in `scripts/along_hook.py` (and cleanup in `purge_local_along_hooks` for consumer repos):
     - Writes a self-contained TypeScript extension (`along-gates.ts`) into `.pi/extensions/along-gates.ts` (local) or `<pi_home>/extensions/along-gates.ts` (global).
     - Subscribes to `pi.on("tool_call", ...)` -> spawns `along hook --runtime pi --event PreToolUse` with JSON payload on stdin, returning `{ block: true, reason }` on non-zero exit / deny; `pi.on("tool_result", ...)` -> `PostToolUse`; `pi.on("agent_end", ...)` -> `Stop`.

4. **Documentation Gate Compliance**:
   - Never hand-edit `docs/INDEX.md` (`[gate: projection-protection]`); run `python scripts/along_kb_sync.py` to recompile `docs/INDEX.md` and provenance hashes.
   - Keep `README.md` edits limited to concise provider overview mentions (no deep code fences or CLI specs in `README.md` per `[gate: doc-routing-compliance]`).

## Steps

### Step 1: Installer, Manifest & Global Updater Registration (`Requirements Section 1`)
1. Update `scripts/alongkit/install.py`: add `pi` to `PROVIDERS`, `FOLDER_PROVIDERS`, `Homes` (`~/.pi/agent` or `PI_CODING_AGENT_DIR`), and `mcp_target()`.
2. Update `scripts/install_manifest.py` (`--target pi`, `--pi-home`), `install.ps1` (`-Target pi`, `-PiHome`), `install.sh` (`--target pi`, `--pi-home`), and `scripts/along_update.py` (`get_global_skill_paths` & global sync).
3. Extend `tests/test_installers.py` to assert full Windows/POSIX parity, manifest tracking, MCP target handling, and `--uninstall` cleanup for `pi`.

### Step 2: `PiRunner` Adapter & Universal Pipeline Integration (`Requirements Section 2`)
1. Implement `scripts/alongkit/runner/pi.py` (`PiRunner` with `allow_adhoc`, `--thinking` effort mapping, `--no-session`, `RunResult.text`, JSONL text/tool/usage parsing).
2. Register `"pi"` in `scripts/alongkit/runner/__init__.py` (`RUNNER_MAP`), `scripts/alongkit/orchestration_profiles.py` (`VALID_RUNTIMES`), `scripts/alongkit/orchestrator.py` (`ORCHESTRATOR_RUNTIMES`), and `scripts/alongkit/commands/ops.py`.
3. Add recorded JSONL contract fixtures under `tests/fixtures/runtimes/pi/` and unit tests in `tests/test_runtime_adapters.py`, `tests/test_runtime_contracts.py`, and `tests/test_pipeline_orchestrator.py`.

### Step 3: `PiAdapter`, TypeScript Extension Gate Bridge & Documentation (`Requirements Section 2, Section 3`)
1. Implement `scripts/alongkit/hooks/adapters/pi.py`, register `"pi"` in `scripts/alongkit/hooks/adapters/__init__.py` and `scripts/alongkit/hookpreflight.py`, implement `install_pi_hooks()` in `scripts/alongkit/hooks/config.py`, and add `"pi"` to `scripts/along_hook.py` (`--runtime` choices).
2. Add hook adapter & installer tests verifying `read`/`write`/`edit`/`bash` normalization, `PreToolUse` blocking, `PostToolUse` ledger attribution, and `Stop` gate enforcement for `--runtime pi`.
3. Document Pi setup, `~/.pi/agent/skills/` discovery, `stages:` usage, and `.pi/extensions/along-gates.ts` in `docs/topic--runtime-hooks-and-gates.md` and `docs/topic--setup-and-workflow.md`, add a brief mention in `README.md`, and run `python scripts/along_kb_sync.py`.

## Verification Plan
- `python .along/scripts/test.py tests/test_installers.py tests/test_runtime_adapters.py tests/test_runtime_contracts.py tests/test_pipeline_orchestrator.py -q`
- `python scripts/along_hook.py install --runtime pi --dry-run`
- `python scripts/along_kb_sync.py --check` and `python scripts/along_exec.py sanitize`
- `python .along/scripts/test.py -q`
