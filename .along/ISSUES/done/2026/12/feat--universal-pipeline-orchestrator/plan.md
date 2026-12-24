# Execution Plan: Universal Pipeline Orchestrator, Global .env Interpolation & OpenCode Two-Stage Test

Execution Mode: Role-Based

Order in Roadmap: #1 (Foundational prerequisite for `feat--webdev-checklist-ps1-workflow`, `feat--orchestrator-webdev-pipeline`, `feat--pi-harness-support`, and `feat--unified-daemon-dashboard-service`)

## Goal

Replace rigid 4-role/3-mode assumptions in `alongkit.orchestrator` with a universal declarative `stages:` pipeline engine and unified `.env` (`${env:VAR:-default}`) YAML interpolation across both orchestration and WebDev configs, verified by a hermetic + opt-in live two-stage OpenCode integration fixture reading `DeepSeek-A` from gitignored `.env`.

## Architecture & Invariants (Critical Guardrails)

1. **Unified `.env` & Environment Variable Interpolation (`scripts/alongkit/envcfg.py`)**:
   - Canonical parser + recursive interpolator:
     - `load_env_vars(repo_root: Optional[str] = None, extra_dirs: Sequence[str] = (), environ: Optional[Mapping[str, str]] = None) -> Dict[str, str]`
     - `resolve_env_string(value: str, env_map: Mapping[str, str]) -> str`
     - `interpolate_data(obj: Any, env_map: Mapping[str, str], preserve_paths: Sequence[Tuple[str, ...]] = ()) -> Any`
   - Precedence (highest to lowest): `environ` (`os.environ`) > closest directory `.env` (pipeline/scenario file directory passed via `extra_dirs`) > `<repo_root>/.along/.env` > `<repo_root>/.env`.
   - Syntax: match ONLY `\$\{env:([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}` (both full-string and inline inside URLs, commands, model names, prompts). NEVER touch bare `${foo}` so JavaScript template literals in WebDev `eval:` / `js:` / `until_js:` / `simulate_js:` remain intact.
   - Secret-masking preservation in `scripts/alongkit/webdev/config.py`:
     - Interpolate `defaults` (`origins`, etc.), `services.*.command`, `services.*.cwd`, and `services.*.probe`, while keeping `services.*.raw_env` (`services.*.env`) UNINTERPOLATED in `WebdevConfig` so `mask_env_dict()` and `test_env_secret_never_leaked` continue masking `${env:SECRET}` as `***SECRET***` until `services.serve_up()` resolves values into `child_env` (extending `resolve_env_val` to support `${env:KEY:-default}` via `envcfg`).
   - Child agent environment isolation: `.env` values resolved into pipeline YAML fields (such as `model: ${env:ALONG_OPENCODE_MODEL:-DeepSeek-A}`) do NOT dump the entire `.env` file into child subprocess `os.environ`. Child agent processes continue using `BaseRunner.build_env()` allowlists (`ENV_ALLOW | RUNTIME_ENV_ALLOW | set(env_passthrough)`), resolving `env_passthrough` keys from `os.environ` merged with `envcfg.load_env_vars(repo_root)` ONLY for keys explicitly listed in `RUNTIME_ENV_ALLOW` or stage `env_passthrough`.

2. **Runner Upgrades (`scripts/alongkit/runner/base.py`, `claude.py`, `codex.py`, `opencode.py`, `deepseek.py`, `commands/ops.py`)**:
   - `allow_adhoc: bool = False` on `BaseRunner.__init__`:
     - When `allow_adhoc=True` and `self.issue_slug` is `None` (and no bound/in-progress issue is required), `resolve_active_issue()` returns `"adhoc"` without raising `RuntimeError`.
     - When `allow_adhoc=True` and no explicit `issue_slug` was provided, `execute_run()` MUST NOT call `handoff.create_run_record()` or `handoff.finish_run_record()` on disk (constructs the in-memory `record` dict directly), guaranteeing zero `.along/.session/adhoc/` pollution.
   - Fix per-call `model` / `effort` propagation in `BaseRunner.execute_run()`:
     - Temporarily bind `effective_model` and `effective_effort` before calling `self.build_command(brief)` (restoring in `finally:`), fixing the existing bug where `execute_run(..., model="X")` ignored `effective_model` inside `build_command()`.
   - `effort: Optional[str] = None` on `BaseRunner.__init__` and `execute_run()`:
     - `ClaudeCodeRunner`: appends `["--effort", effort]` (unless `--effort` already in `extra_args`).
     - `OpenCodeRunner`: formats `-m <model>#<effort>` when `model` is set and `"#"` is not already in `model` (if `model` is unset, emits a stderr warning and suggests `model` or `args`).
     - `CodexRunner`, `DeepSeekRunner`, `BaseRunner`: emits a clear warning to `sys.stderr` (`[Along Runner] Runtime '<rt>' has no unified effort flag; ignoring effort='<lvl>' (pass runtime-specific flags via args)`) without failing.
     - Expose `--effort <level>` on `along run` in `scripts/alongkit/commands/ops.py`.
   - `RunResult.text: str = ""` (included in `RunResult.to_dict()` and `record["text"]` in memory; do not break existing disk `runs/<id>.json` schema readers): populated from `parsed.get("text", "")` across all adapters (`ClaudeCodeRunner`, `CodexRunner`, `OpenCodeRunner`, `DeepSeekRunner`, `BaseRunner`).
   - `OpenCodeRunner` Windows multiline prompt transport (`opencode.py`):
     - On `os.name == "nt"` when `prompt` contains `"\n"` or `len(prompt) > 4000`: do NOT create leaked temp files inside pure `build_command()` calls or `dry_run=True`. In `dry_run` / pure `build_command()`, preview `["--file", "<temp-prompt.md>", "Follow instructions in the attached file."]`; during real `execute_run()`, allocate a UTF-8 temp `.md` file via `tempfile.NamedTemporaryFile(delete=False, suffix=".md")` inside a `try...finally:` block around `Popen`/`communicate` and unlink it unconditionally in `finally:`.

3. **Universal `stages:` Pipeline Engine (`orchestration_profiles.py`, `orchestrator.py`, `commands/orchestrator.py`, `session.py`)**:
   - Detection: any YAML/JSON config with top-level `stages:` (list of stage mappings) is validated via `validate_pipeline_dict()` and executed by `PipelineOrchestrator` with NO `mode:` or 4-role (`scout`/`architect`/`implementer`/`reviewer`) requirement. Existing role-based profiles (`direct`, `team-native`, `cross-tiered`) and `along orchestrate <slug>` remain 100% backward-compatible.
   - Safe template variable substitution (`--set KEY=VAL`, `{workspace}`, `{config_dir}`, `{out_dir}`):
     - Use targeted regex `\{([A-Za-z_][A-Za-z0-9_]*)\}` replacing ONLY declared variable names from `vars_map`. NEVER call Python `str.format()`, which crashes with `KeyError` on JSON literals, shell braces, or JS snippets inside prompts/commands.
   - Deterministic `run:` stage:
     - Runs command in `working_dir` (default `repo_root`, overridable per pipeline/stage relative to `repo_root` or `config_dir`) with `proc.spawn_group_kwargs()` and stage `timeout`.
     - If a `run:` or `validate:` command starts with `along ` and `shutil.which("along")` is absent (or inside dev repo), rewrite the leading `along` token to `"{sys.executable}" "{repo_scripts}/along_exec.py"` so pipelines work identically in uninstalled dev checkouts and CI.
   - Universal `agent:` stage:
     - Supports `runtime`, `model`, `effort`, `args`, `env_passthrough`, `timeout`, `skills: [...]` (loads `skills/<name>/SKILL.md` from `repo_root` or installed `~/.along` fallback), `context_files: [...]` (reads each UTF-8 file with clear `### Context: <rel_path>` delimiters; fails fast if a required context file is missing), `prompt` or `prompt_file` (resolved relative to `config_dir` first, then `repo_root`).
     - `output_file` + `extract: raw | markdown | yaml | json`: extracts fenced payload (or raw text) from `RunResult.text`, validates syntax when `extract` is `yaml` or `json`, and writes `output_file` atomically (`textio.write_text`), so read-only/sandboxed model calls can emit artifacts deterministically.
     - Optional `validate: "<cmd>"` (post-stage shell check) and `expect_verdict: true` (parses `VERDICT:\s*(PASS|FAIL)` from `RunResult.text` or `output_file`).
   - Bounded `on_fail` control flow:
     - `on_fail: <target_stage_id>` (must reference the current stage or an earlier stage ID in `stages:`) + `max_retries: <int>` (default `2`).
     - Maintain a total retry counter per failing stage edge so rework loops terminate deterministically when `retries > max_retries` and inject the concise failure reason (`stderr` / validation output / `FAIL` verdict) into the retried agent stage brief under `## Rework Feedback (Attempt N)`.
   - Structured JSONL progress events & `session.unrecorded_files()` compatibility:
     - Event types: `run_started`, `stage_started`, `stage_retry`, `stage_finished`, `needs_input`, `run_finished`. Every record carries `{schema: 1, ts, run_id, pipeline, event, stage_id, attempt, status, runtime, model, effort, duration_ms, detail}`.
     - Delivered to optional `on_event: Callable[[Dict[str, Any]], None]` and appended as UTF-8 JSONL when `events_file` (`--events-file <path>`) is provided (or under `.along/.session/<slug>/runs/<run_id>.events.jsonl` ONLY when bound to an explicit `issue_slug`; adhoc runs without `--events-file` write nothing to `.along/.session/`).
     - **Blackboard purge safety**: update `session.unrecorded_files()` in `scripts/alongkit/session.py` to permit `runs/*.events.jsonl` and `runs/*.checkpoint.json` alongside `runs/*.json` so `along wrap <slug>` never fails with `Refusing to purge blackboard` after an issue-bound pipeline run.
   - Worker-thread signal safety:
     - In `scripts/alongkit/orchestrator.py` (both `CrossRuntimeOrchestrator.orchestrate()` and `PipelineOrchestrator.run()`), guard `signal.getsignal()` / `signal.signal()` installation and `finally:` restoration with `can_handle_signals = (threading.current_thread() is threading.main_thread())` so running inside worker threads never raises `ValueError: signal only works in main thread of the main interpreter`.

## Steps

### Step 1: Canonical `.env` / YAML Interpolation Module & WebDev/Orchestration Integration (`REQ-1`, `REQ-2`)
1. Create `scripts/alongkit/envcfg.py` implementing `load_env_vars`, `resolve_env_string`, and `interpolate_data` with `${env:VAR}` and `${env:VAR:-default}` support while leaving non-`env:` `${...}` expressions untouched.
2. Refactor `scripts/alongkit/webdev/config.py` and `scripts/alongkit/webdev/services.py` to use `alongkit.envcfg` (interpolating non-secret fields on load while preserving `services.*.raw_env` secret masking in `mask_env_dict()` until `serve_up()`).
3. Update `scripts/alongkit/webdev/schema.py` (`load_scenario(path_or_content, repo_root=..., env_dir=...)`) and `scripts/alongkit/webdev/runner.py` so scenario YAMLs resolve `${env:VAR:-default}` using the scenario directory + repo `.env` chain before validation/execution.
4. Verify `.gitignore` keeps `.env` and `*.env` ignored and create tracked `.env.example` documenting `ALONG_OPENCODE_MODEL=DeepSeek-A` and optional local endpoints without secrets.

### Step 2: Runner `allow_adhoc`, `effort`, `RunResult.text`, and OpenCode Windows Prompt Fix (`REQ-3`)
1. Update `scripts/alongkit/runner/base.py`: add `allow_adhoc: bool = False`, `effort: Optional[str] = None`, `RunResult.text`, per-call `effective_model`/`effective_effort` binding around `build_command()`, `.env`-aware `env_passthrough` lookup, and disk-free `allow_adhoc` execution.
2. Update `scripts/alongkit/runner/claude.py`, `codex.py`, `opencode.py`, `deepseek.py`, `scripts/alongkit/runner/__init__.py` (`get_runner` kwargs forwarding), and `scripts/alongkit/commands/ops.py` (`along run --effort <level>`), including `OpenCodeRunner` Windows `--file` temp-file prompt attachment in `execute_run()` (`try...finally` cleanup, leak-free `dry_run`).
3. Run existing runtime adapter/contract tests (`tests/test_runtime_adapters.py`, `tests/test_runtime_contracts.py`, `tests/test_opencode_runtime.py`) to confirm zero regressions.

### Step 3: Universal `stages:` Pipeline Loader, Engine, Progress Stream & CLI (`REQ-4`, `REQ-6`)
1. Update `scripts/alongkit/orchestration_profiles.py` with `is_pipeline_dict()`, `validate_pipeline_dict()`, and `load_pipeline_config()` (applying `alongkit.envcfg` + safe `{var}` substitution while keeping legacy 4-role profiles intact).
2. Implement `PipelineOrchestrator` in `scripts/alongkit/orchestrator.py`: `run:` & `agent:` stage execution, `along` CLI dev-checkout command resolution, `skills` + `context_files` brief builder, `extract` (`raw`/`markdown`/`yaml`/`json`) + atomic `output_file`, `validate` + `expect_verdict`, bounded `on_fail` rework loops, structured `on_event` + `--events-file` JSONL writer, and `threading.main_thread()` signal guards on both orchestrators.
3. Update `scripts/alongkit/session.py` (`unrecorded_files`) to allow `runs/*.events.jsonl` and `runs/*.checkpoint.json`.
4. Wire `along orchestrate pipeline <config_or_template> [--runtime <rt>] [--model <m>] [--effort <lvl>] [--timeout <sec>] [--set KEY=VAL]... [--events-file <path>] [--dry-run] [--json]` in `scripts/alongkit/commands/orchestrator.py`.

### Step 4: Non-WebDev Two-Stage OpenCode Fixture, Hermetic + Opt-In Live Tests & Docs (`REQ-5`, `REQ-6`)
1. Create `tests/pipelines/opencode-two-stage/pipeline.yaml`:
   - Resolves model `${env:ALONG_OPENCODE_MODEL:-DeepSeek-A}`.
   - Writes all stage outputs strictly under `{out_dir}` (`{out_dir}/stage1-summary.md` -> Stage 2 `context_files: ["{out_dir}/stage1-summary.md"]` -> `{out_dir}/stage2-verified.md` -> deterministic `validate` check). NEVER write into tracked repo paths or `.along/tmp-*` so tests remain 100% hermetic (`git status --porcelain -u` clean).
2. Create `tests/test_pipeline_orchestrator.py`:
   - Hermetic fast tests (always run in standard suite, using `tempfile.TemporaryDirectory()` for `out_dir` and `events_file`): `.env` precedence & `${env:VAR:-default}`, WebDev `config.py` secret masking + `schema.py` interpolation without touching JS `${...}`, `allow_adhoc` zero `.along/.session/` writes, `effort` translation & warnings, `OpenCodeRunner` Windows `--file` multiline prompt handling & temp cleanup, `on_fail` rework loop + retry cap, `--events-file` JSONL event schema, worker-thread execution without `signal.signal()` `ValueError`, `--dry-run`, and hermetic simulated two-stage OpenCode pipeline execution.
   - Opt-in live test (`@unittest.skipUnless(os.environ.get("ALONG_LIVE_LLM_TESTS") == "1", ...)` and listed in `INTEGRATION_TESTS` in `tests/_integration.py`, keeping the module itself in unit runs) executing `tests/pipelines/opencode-two-stage/pipeline.yaml` against real `opencode` and `.env`.
3. Update `docs/topic--multi-runtime-orchestration.md` documenting `stages:` YAML schema, `along orchestrate pipeline`, `effort`, `--events-file`, and `${env:VAR:-default}`, then run `python scripts/along_kb_sync.py`.

## Verification Plan
- `python .along/scripts/test.py tests/test_pipeline_orchestrator.py tests/test_orchestrator.py tests/test_orchestration_profiles.py tests/test_runtime_adapters.py tests/test_runtime_contracts.py tests/test_opencode_runtime.py tests/test_webdev_services.py tests/test_webdev_scenarios.py -q`
- `python scripts/along_exec.py orchestrate pipeline tests/pipelines/opencode-two-stage/pipeline.yaml --set out_dir=testing/opencode-smoke --dry-run`
- Opt-in live OpenCode verification (when `ALONG_LIVE_LLM_TESTS=1` and `opencode` is installed): `ALONG_LIVE_LLM_TESTS=1 python .along/scripts/test.py tests/test_pipeline_orchestrator.py -k test_live_opencode -q`
- `python scripts/along_kb_sync.py --check` and `python scripts/along_exec.py sanitize`
- `python .along/scripts/test.py -q`
