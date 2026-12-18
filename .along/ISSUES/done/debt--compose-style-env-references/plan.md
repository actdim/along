# Plan: Docker Compose env reference syntax (`${VAR}`) and plain config keys (remove `*_env` and `${env:...}`)

Execution Mode: Role-Based
Order: 7
Depends on: none (Orders 1-6 touch no file listed below; must land before debt--unified-repo-config-yaml, Order 8)
Touches: scripts/alongkit/envcfg.py, scripts/alongkit/hostconfig.py, scripts/alongkit/inference.py, scripts/alongkit/commands/inference.py, scripts/alongkit/commands/doctor.py, scripts/alongkit/webdev/config.py, scripts/alongkit/webdev/schema.py, scripts/alongkit/orchestration_profiles.py, scripts/alongkit/orchestrator.py (docstring/test only, see Decisions), scripts/along_feedback.py, config/along-host-config.schema.json, config/along-host-config.example.yaml, .env.example, skills/along-feedback/SKILL.md, skills/along-webdev/SKILL.md, docs/topic--cli-reference.md, docs/topic--local-inference.md, docs/topic--multi-runtime-orchestration.md, docs/topic--vps-service-and-access.md, docs/topic--webdev-verification.md, tests/webdev/**/scenario.yaml, tests/webdev/**/pipeline.yaml, tests/conformance/acp_probe.py, tests/test_envcfg.py (new), tests/test_hostconfig.py, tests/test_hostconfig_migration.py, tests/test_inference.py, tests/test_inference_cli.py, tests/test_inference_integration.py, tests/test_orchestration_profiles.py, tests/test_webdev_scenarios.py, tests/test_webdev_services.py

Order in Line B: #1 (must land before the next release and before `debt--unified-repo-config-yaml`, so both host and repo migrations emit final `${VAR}` syntax)

## Scope & Architecture

### Why First & What Must Be Tight

`${env:...}` and `inference.endpoints.<name>.api_key_env` exist on `main` (introduced after `v4.9.5` by `debt--unified-host-config-yaml` and `feat--host-local-inference-endpoint`), so neither has shipped in a tagged release. Replacing them now avoids any permanent compatibility layer, with ONE practical reality to handle cleanly: developer machines that ran `along` between 2026-12-14 and today already have `~/.along/config.yaml` containing `${env:...}` and possibly `api_key_env` (the operator's own host config has one `${env:` reference on 2026-12-17).

**One migration (operator requirement):** the rewrite `${env:X...}` -> `${X...}` and `api_key_env: NAME` -> `api_key: "${NAME}"` is a step of the EXISTING host migration in `hostconfig.py` (the module behind `migrate_legacy_json`, run by `load_host_config(migrate=True)`, `along config migrate` and doctor). It runs automatically on the untracked host file, exactly like the JSON -> YAML step, with the same backup. There is no second migration path and no `doctor --fix`-only rewrite: a hook or command must never fail on a host config that the migration can fix. `along doctor` only reports what the migration changed or could not change.

### Exact Docker Compose Interpolation Contract (`scripts/alongkit/envcfg.py`, REQ-1, REQ-2, REQ-5)

1. **Supported forms (single-pass scanner, NOT naive `re.sub` so `$$` escaping is 100% exact)**:
   - `$$` -> literal `$` (e.g. `$${VAR}` -> literal `${VAR}`, `$$$$` -> `$$`, `$$PATH` -> `$PATH`).
   - `${VAR}` -> `env_map[VAR]` if `VAR in env_map`, else `""`.
   - `${VAR:-default}` -> `env_map[VAR]` if `VAR in env_map and env_map[VAR] != ""`, else `default`.
   - `${VAR-default}` -> `env_map[VAR]` if `VAR in env_map` (empty string `""` is KEPT!), else `default`.
   - `${VAR:?err}` -> `env_map[VAR]` if `VAR in env_map and env_map[VAR] != ""`, else raise `EnvInterpolationError(key_path, var_name, message)` (`err` if non-empty, else `"is required and must be non-empty"`).
   - `${VAR?err}` -> `env_map[VAR]` if `VAR in env_map` (empty string `""` is valid!), else raise `EnvInterpolationError(key_path, var_name, message)` (`err` if non-empty, else `"is required"`).
   - Bare `$VAR` (without braces) -> NOT interpolated (kept literal to avoid corrupting shell/regex/price strings).
   - Non-identifier `${...}` (e.g. `${env:FOO}`, `${123}`, `${foo.bar}`):
     - `${env:...}` MUST NOT be interpolated any more (REQ-1). The host config never reaches the interpolator with `${env:` because the host migration rewrites it first (see "One migration" above). In tracked files (webdev scenarios/pipelines, orchestration profiles, repo config, test fixtures) a leftover `${env:NAME...}` raises a clear `EnvInterpolationError` naming the file, key path and the rewritten `${NAME...}` form.
     - Behavior change to cover explicitly (REQ-5): today `envcfg` only matches the `env:` prefix, so a shell/JS `${HOME}` or `${PORT}` in any interpolated field passes through untouched. After the switch every `${NAME}` in an interpolated field is substituted. Each `interpolate_data()` call site therefore gets an explicit `preserve_paths` list, decided field by field and listed in the module docstring:
       - `webdev/config.py`: `("services", "*", "env")` (kept); decide and test `services.*.command` and `services.*.cwd` (interpolate, as Compose does, but document that a shell variable must be written `$${VAR}`).
       - `webdev/schema.py`: step code fields `script`, `expression`, `fn` (preserved).
       - `orchestration_profiles.py`: `stages[*].run`, `stages[*].command`, `stages[*].prompt` (preserved; `{var}` pipeline templating and shell variables live there).
       - `service_config.py`, `hostconfig.py`: no code fields; nothing preserved.
       - One test per preserved field proving a literal `${X}` survives, and one per interpolated field proving substitution.
2. **Error safety & key-path attribution (REQ-2)**:
   - `interpolate_data(obj, env_map, preserve_paths=(), root_prefix="")` threads the dotted key path (`service.cookie_secret`, `inference.endpoints.local.api_key`, `stages[0].timeout`) into `resolve_env_string(value, env_map, key_path=...)`.
   - `EnvInterpolationError` (subclass of `AlongError, ValueError`) formats: `"Missing required environment variable '<VAR>' referenced at '<key_path>': <msg>"`. It NEVER includes any value from `env_map`.
3. **Escape-aware reference helpers for secret guard & variable-name consumers (REQ-4)**:
   - `has_env_ref(value: str) -> bool`: scans `value` skipping `$$` pairs; returns `True` ONLY if at least one unescaped valid Compose reference `${VAR...}` is present. Critically, `"$${LITERAL_FAKE}"` returns `False` so `check_secrets()` cannot be tricked by `$$` into accepting a literal secret!
   - `extract_single_env_var(value: str) -> Optional[str]`: returns `"VAR"` ONLY when `value.strip()` is a single bare `${VAR}` reference with no default/error operator and no surrounding prefix/suffix text (e.g. `"${LLAMA_LOCAL_API_KEY}"` -> `"LLAMA_LOCAL_API_KEY"`; `"${VAR:-fallback}"` or `"Bearer ${VAR}"` -> `None`).
   - `find_legacy_env_refs(obj: Any) -> List[Tuple[str, str, str]]`: walks raw config data and returns `(dotted_path, old_expr, rewritten_expr)` for any leftover `${env:VAR}` / `${env:VAR:-default}` strings (used by `along doctor` and config loader error hints, REQ-6).

### Plain `api_key` in `inference` & Consumer Variable-Name Derivation (REQ-3, REQ-4)

1. **Schema & `hostconfig` (`scripts/alongkit/hostconfig.py`, `config/along-host-config.schema.json`)**:
   - Replace `inference.endpoints.<name>.api_key_env` with `api_key` (optional string, e.g. `api_key: "${LLAMA_LOCAL_API_KEY}"` or `api_key: "${LLAMA_LOCAL_API_KEY:-}"`).
   - Because `api_key` ends with `"api_key"` (`SECRET_SUFFIXES`), `hostconfig.check_secrets(raw_plain)` (which runs BEFORE `envcfg.interpolate_data()`) automatically enforces REQ-4: `api_key: "sk-literal"` is REFUSED, while `api_key: ""` or `api_key: "${LLAMA_LOCAL_API_KEY}"` is ACCEPTED!
   - Remove `check_env_var_names()`, `_format_env_name_error()`, `ENV_VAR_NAME_RE` (if unused elsewhere), and all `*_env` config validation from `hostconfig.py` and `config/along-host-config.schema.json`. If a user file still contains `api_key_env`, `_validate_inference_endpoint()` reports a targeted validation error: `"inference.endpoints.<name>.api_key_env was replaced by 'api_key: \"${<VAL>}\"'."`
   - Update `hostconfig._extract_legacy_secrets_to_env()` (line 916), `_format_secret_error()` (line 650), and `EXAMPLE_TEMPLATE` so host migration immediately writes `"${NAME}"` (never `"${env:NAME}"`)!
2. **Preserving raw reference metadata into `alongkit.inference` (REQ-3, REQ-4)**:
   - Subtle trap: `hostconfig.load_host_config()` interpolates `raw` before building `HostConfig.inference`. If `Endpoint` only saw the post-interpolation `cfg.inference`, `api_key: "${LLAMA_LOCAL_API_KEY}"` would already be expanded to the secret value (or `""`), losing the variable name `"LLAMA_LOCAL_API_KEY"` needed by Codex (`env_key`) and OpenCode (`{env:NAME}`) and `along inference show`!
   - Clean solution: `HostConfig` keeps uninterpolated `inference_raw` (or attaches `raw_api_key_ref` before interpolation) alongside interpolated `inference`.
   - `Endpoint` replaces `api_key_env: Optional[str]` with `api_key_ref: Optional[str] = None` (the raw configured string, e.g. `"${LLAMA_LOCAL_API_KEY}"`, never a literal secret because `check_secrets` already ran) and resolves `(key_value, source_var_name, is_secret)` in `resolve_endpoint_key(endpoint, env_map)`:
     - Case 1 (`api_key` omitted or empty, or resolves to empty string `""`): returns `(NON_SECRET_PLACEHOLDER_KEY, DEFAULT_CODEX_KEY_ENV, False)` (unchanged local no-auth behavior).
     - Case 2 (`extract_single_env_var(endpoint.api_key_ref)` returns `var_name`, e.g. `"LLAMA_LOCAL_API_KEY"`, and resolved value is non-empty): returns `(resolved_val, var_name, True)`. Codex receives `env_key=LLAMA_LOCAL_API_KEY` and OpenCode receives `"apiKey": "{env:LLAMA_LOCAL_API_KEY}"` with `secret_env["LLAMA_LOCAL_API_KEY"] = resolved_val` (`secret_refs[var_name] = var_name`) - zero literal secret in CLI args or `OPENCODE_CONFIG_CONTENT`!
     - Nested references: Compose allows a reference inside a default or message (`${A:-${B}}`). The parser MUST support nesting in the default/message part (recursive resolve, unit test) so this example is valid.
     - Case 3 (`endpoint.api_key_ref` is a composite or defaulted expression like `"${PRIMARY_KEY:-${FALLBACK_KEY}}"` or `"prefix-${KEY}"` whose resolved value is non-empty): derives a deterministic generated variable name `ALONG_INFERENCE_KEY_<ENDPOINT_UPPER>` (sanitized `[A-Z0-9_]`), passes that generated variable name to Codex `env_key` and OpenCode `{env:ALONG_INFERENCE_KEY_<NAME>}`, and puts the resolved secret into `Launch.secret_env[gen_var] = resolved_val`! Thus `along inference env` exports/injects the generated env var safely without ever embedding the secret value in `-c` args or `OPENCODE_CONFIG_CONTENT` (REQ-4)!
   - In `commands/inference.py` (`along inference show [--json]`): replace `api_key_env` output field with `api_key` (showing the redacted raw reference string such as `"${LLAMA_LOCAL_API_KEY}"` or `"(none)"`, NEVER the resolved value) and `api_key_status` (`"set"` / `"unset"` / `"none"`).

## Steps

### Step 1: Rewrite `alongkit.envcfg` for Docker Compose interpolation & `preserve_paths` audit (REQ-1, REQ-2, REQ-5)
- **Files**: `scripts/alongkit/envcfg.py`, `scripts/alongkit/webdev/config.py`, `scripts/alongkit/webdev/schema.py`, `scripts/alongkit/orchestration_profiles.py`, `tests/test_envcfg.py` (new or expanded).
- Implement character-level single-pass Compose parser in `envcfg.py` supporting `${VAR}`, `${VAR:-default}`, `${VAR-default}`, `${VAR:?message}`, `${VAR?message}`, and `$$` escaping, plus `EnvInterpolationError(key_path, var_name, detail)`, `has_env_ref()`, `extract_single_env_var()`, `mask_env_refs()`, and `find_legacy_env_refs()`.
- Reject leftover `${env:...}` expressions during interpolation of tracked files with an explicit error showing the rewritten `${...}` form (the host file is rewritten by the host migration before it is interpolated, Step 2).
- Support nested references in the default/message part (`${A:-${B}}`).
- Audit and update `preserve_paths` in `webdev/config.py` (`("services", "*", "env")`, plus update `ENV_REF_RE` and `mask_env_dict` at lines 15 & 43-51 to use `envcfg`), `webdev/schema.py` (preserve JS `script` / `expression` step bodies while interpolating URLs/env fields), and `orchestration_profiles.py` (update `BUILTIN_PIPELINES` lines 70 & 114 from `"${env:ALONG_PIPELINE_RUNTIME:-}"` to `"${ALONG_PIPELINE_RUNTIME:-}"`, and preserve shell `run` commands where `$` / `${...}` may be bash variables!).
- Unit tests in `tests/test_envcfg.py` covering every Compose operator, empty-vs-unset distinction (`:-` vs `-`, `:?` vs `?`), `$$` escaping (`$${VAR}`, `$$$$`, `has_env_ref("$${VAR}") == False`), key-path error reporting without leaking secret values, rejection of `${env:VAR}`, and `preserve_paths` keeping shell/JS `${...}` untouched.

### Step 2: Remove `api_key_env` & `check_env_var_names`, wire plain `api_key` in `hostconfig` and `inference` (REQ-3, REQ-4)
- **Files**: `scripts/alongkit/hostconfig.py`, `scripts/alongkit/inference.py`, `scripts/alongkit/commands/inference.py`, `config/along-host-config.schema.json`, `config/along-host-config.example.yaml`, `tests/test_hostconfig.py`, `tests/test_hostconfig_migration.py`, `tests/test_inference.py`.
- In `hostconfig.py`:
  - Remove `check_env_var_names`, `_format_env_name_error`, and `*_env` special-casing in `_is_secret_key` (line 250: drop `if low.endswith("_env"): return False` so nobody can sneak a literal secret under `foo_api_key_env` either!).
  - Update `_validate_inference_endpoint` and `config/along-host-config.schema.json` to validate optional string `api_key` (and emit a clear migration error if legacy `api_key_env` is present).
  - Preserve uninterpolated `inference` raw strings (`HostConfig.inference_raw` or raw endpoint `api_key` expressions) before `envcfg.interpolate_data` runs.
  - Update `_extract_legacy_secrets_to_env`, `_format_secret_error`, and `EXAMPLE_TEMPLATE` (and `config/along-host-config.example.yaml`) to write `"${NAME}"` / `"${NAME:-}"`.
  - Add the rewrite step to the existing host migration (same module, same backup, same entry points): `${env:X...}` -> `${X...}` in every string value, `inference.endpoints.<name>.api_key_env: NAME` -> `api_key: "${NAME}"`. Idempotent (a second run changes nothing), comment-preserving, covered in `tests/test_hostconfig_migration.py` with a config that carries both legacy forms.
- In `inference.py` & `commands/inference.py`:
  - Replace `Endpoint.api_key_env` with `Endpoint.api_key` (raw reference expression) + resolved lookup via `envcfg.resolve_env_string`.
  - Implement single-ref variable name extraction (`${NAME}` -> `NAME`) and generated variable fallback (`ALONG_INFERENCE_KEY_<NAME>`) in `resolve_endpoint_key` and `runtime_launch` for Claude, Codex, and OpenCode.
  - Update `along inference show` and `along inference env` (+ redaction scrubbing tests).

### Step 3: `along doctor` leftover `${env:` / `api_key_env` detector, docs, skills, and fixtures sweep (REQ-6)
- **Files**: `scripts/alongkit/commands/doctor.py`, `scripts/along_feedback.py`, `.env.example`, `skills/along-feedback/SKILL.md`, `skills/along-webdev/SKILL.md`, `docs/topic--cli-reference.md`, `docs/topic--local-inference.md`, `docs/topic--multi-runtime-orchestration.md`, `docs/topic--vps-service-and-access.md`, `docs/topic--webdev-verification.md`, `tests/webdev/**`, `tests/test_*.py`.
- In `commands/doctor.py` (`_doctor_host_config_checks` and repo/webdev config checks): inspect raw file text / parsed raw structure before interpolation; if `${env:` or `api_key_env` is found in a tracked file, report `[FAIL]` with the exact file path, dotted key, and rewritten Compose form (e.g. `Replace '${env:TELEGRAM_BOT_TOKEN:-}' with '${TELEGRAM_BOT_TOKEN:-}'`). For the host file doctor reports the result of the host migration (Step 2); it has no rewrite logic of its own.
- Sweep every example, doc, skill, `.env.example`, and test fixture across the repository so grep for `\$\{env:` and `api_key_env` outside `envcfg` / `doctor` detector tests returns zero hits (note: historical ADRs in `.along/DECISIONS/` are immutable per protocol and are never edited; record a short note or superseding ADR amendment only if required, while `docs/topic--*.md` are updated and synced via `along kb-sync`).

## Verified call sites and corrections (2026-12-18)

Line numbers checked against the tree at commit 7a9d57ab. Where the body above disagrees, this section wins.

- `scripts/alongkit/envcfg.py` (187 lines): `ENV_VAR_RE` line 21, `parse_env_file` 24, `load_dotenv_vars` 56, `load_env_vars` 95, `has_env_ref` 115, `resolve_env_string(value, env_map)` 120, `_is_preserved_path` 141, `interpolate_data(obj, env_map, preserve_paths=())` 153, `__all__` 178.
- Path semantics of `_walk` (line 164): list items do NOT add a path segment (`[_walk(item, path) for item in node]`). Keep that for `preserve_paths` matching, so the patterns below are written without list wildcards (`("checks", "steps", "eval")`, not `("checks", "*", "steps", ...)`). The new error `key_path` is a separate string that DOES carry indices (`checks[0].steps[2].goto`); `_walk` tracks both: `match_path: Tuple[str, ...]` (unchanged rule) and `key_path: str` (for messages).
- New signatures (exact):
  - `class EnvInterpolationError(AlongError, ValueError)` (`from .exceptions import AlongError`; `AlongError` is at `scripts/alongkit/exceptions.py:15`) with `__init__(self, key_path: str, var_name: str, detail: str)`; `str(err)` == `f"Missing required environment variable '{var_name}' referenced at '{key_path}': {detail}"`. For a leftover legacy form the message is `f"Unsupported reference '{old}' at '{key_path}' in {source}: write '{new}' (Docker Compose syntax)"` (raised as the same class with `var_name` set to the variable).
  - `resolve_env_string(value: str, env_map: Mapping[str, str], key_path: str = "", source: str = "") -> str`
  - `interpolate_data(obj: Any, env_map: Mapping[str, str], preserve_paths: Sequence[Tuple[str, ...]] = (), root_prefix: str = "", source: str = "") -> Any`
  - `has_env_ref(value: str) -> bool`, `extract_single_env_var(value: str) -> Optional[str]`, `mask_env_refs(value: str) -> str` (each unescaped reference replaced by `***NAME***`, the format of `webdev/config.mask_secret`), `find_legacy_env_refs(obj: Any) -> List[Tuple[str, str, str]]`.
  - Remove `ENV_VAR_RE` from the module and from `__all__`; its only external user is `webdev/config.py:48` (`mask_env_dict`), which switches to `envcfg.mask_env_refs`.
- `scripts/alongkit/hostconfig.py`: `SECRET_SUFFIXES` 54, `ENV_VAR_NAME_RE` 55 (only used by `check_env_var_names`: delete it and its `__all__` entry at 1325), `EXAMPLE_TEMPLATE` 57 (`${env:` at lines 58, 69, 93, 95, 96; `api_key_env` comment at 113), `class HostConfig` 197, `_is_secret_key` 248 (the `endswith("_env")` at 250), `check_secrets` 257 (calls `envcfg.has_env_ref` at 268), `check_env_var_names` 280, `_validate_inference_endpoint` 529, `_format_secret_error` 650 (text at 654), `_format_env_name_error` 658, `_extract_legacy_secrets_to_env` 916 (writes `${{env:...}}` at 949 and 961), `migrate_legacy_json` 973, `load_host_config` 1072 (interpolation at 1126 and 1187; `HostConfig(... inference=...)` built at 1093, 1137, 1153, 1199).
- `scripts/alongkit/inference.py`: `Endpoint` 71 (`api_key_env` field 79), `_endpoint_from_raw` 136 (reads `api_key_env` at 144-145), `_collect_known_secrets` 267 (uses `api_key_env` at 269-270), `resolve_endpoint_key` 327, `runtime_launch` 345 (OpenCode `{env:...}` at 426 stays).
- `scripts/alongkit/commands/inference.py`: `_endpoint_payload` 97 (`api_key_env` at 111-112), `_handle_show` 125 (print at 182), `_handle_env` 235.
- `scripts/alongkit/commands/doctor.py`: `_doctor_host_config_checks` 217 (calls `load_host_config(migrate=True)` at 238).
- `interpolate_data` call sites (all get an explicit `preserve_paths` argument, even if empty, and a `source=` file label):
  - `webdev/config.py:110` (`from_dict` area, `preserve_paths=(("services", "*", "env"),)` at 113): keep that tuple; `services.*.command`, `services.*.cwd`, probe URLs are interpolated. `ENV_REF_RE` (line 15) is deleted; `resolve_env_val` (line 23) and `mask_env_dict` (43-51) use `envcfg.has_env_ref` / `envcfg.resolve_env_string` / `envcfg.mask_env_refs`.
  - `webdev/schema.py:187` and `:242`: STALE in the body above - scenarios have no `script` / `expression` / `fn` fields. The JS-carrying fields (from `webdev/steps.py:750-753` and `:947`) are: `eval` (string or mapping), `expr`, `wait_for.js`, `wait_for.expr`, `wait_for.function`. Preserve exactly: `(("checks", "steps", "eval"), ("checks", "steps", "expr"), ("checks", "steps", "wait_for", "js"), ("checks", "steps", "wait_for", "expr"), ("checks", "steps", "wait_for", "function"))` as module constant `SCENARIO_PRESERVE_PATHS` in `webdev/schema.py`; both call sites pass it.
  - `orchestration_profiles.py:650` (pipeline config), `:794` (profile file), `:847` (repo config candidate): pass module constant `PIPELINE_PRESERVE_PATHS = (("stages", "run"), ("stages", "command"), ("stages", "prompt"))`. `BUILTIN_PIPELINES` lines 70 and 114: `"${env:ALONG_PIPELINE_RUNTIME:-}"` -> `"${ALONG_PIPELINE_RUNTIME:-}"`. `:664` (`--set` values through `resolve_env_string`) keeps interpolating.
  - `service_config.py:767` and `:787`: no preserve paths (pass `()`), `source=` the file label.
  - `hostconfig.py:1126` and `:1187`: no preserve paths.
  - Not listed in the body: `orchestrator.py:1405` interpolates `prompt_file` contents with `resolve_env_string`. See Decisions taken D4.
- `scripts/along_feedback.py:79`: user hint text `"${env:TELEGRAM_BOT_TOKEN}"` -> `"${TELEGRAM_BOT_TOKEN}"`.
- `tests/conformance/acp_probe.py` uses `api_key_env`: switch to `api_key`.

## Tests (all hermetic: `tmp_path` / `tempfile.TemporaryDirectory`, `ALONG_HOME` set to a temp dir via `monkeypatch.setenv`, explicit `env_map` dicts; never the real `~/.along` or this repo's `.along/`)

`tests/test_envcfg.py` (new, plain functions):
- `test_braced_var_substituted`: `resolve_env_string("a-${X}-b", {"X": "1"}) == "a-1-b"`; unset `X` -> `"a--b"`.
- `test_colon_dash_default_on_unset_and_empty`: `${X:-d}` -> `"d"` for `{}` and for `{"X": ""}`; `"v"` for `{"X": "v"}`.
- `test_dash_default_only_on_unset`: `${X-d}` -> `"d"` for `{}`, `""` for `{"X": ""}`.
- `test_colon_question_required_non_empty`: `${X:?need it}` with `{"X": ""}` raises `EnvInterpolationError`; `str(exc)` contains `'X'`, the key path and `need it`; default message `is required and must be non-empty` when the message part is empty.
- `test_question_required_allows_empty`: `${X?m}` with `{"X": ""}` -> `""`; with `{}` raises, default message `is required`.
- `test_dollar_escape`: `$${X}` -> `"${X}"`, `$$$$` -> `"$$"`, `$$PATH` -> `"$PATH"`, bare `$X` unchanged.
- `test_nested_default`: `${A:-${B}}` with `{"B": "b"}` -> `"b"`; `${A:?${B}}` message resolves `B`.
- `test_legacy_env_form_rejected`: `interpolate_data({"k": "${env:X:-d}"}, {}, source="p.yaml")` raises; message contains `p.yaml`, `k` and `${X:-d}`.
- `test_error_never_contains_values`: env_map `{"SECRET": "s3cr3t-value"}`, a missing required var elsewhere in the same string; `"s3cr3t-value" not in str(exc)`.
- `test_key_path_includes_list_index`: `{"stages": [{"t": "${X:?}"}]}` -> message contains `stages[0].t`.
- `test_preserve_paths_ignore_list_index`: `preserve_paths=(("stages", "run"),)` keeps `"echo ${HOME}"` literal in `stages[0].run` while `stages[0].timeout: "${T}"` is substituted.
- `test_has_env_ref_escape_aware`: `has_env_ref("$${FAKE}") is False`, `has_env_ref("${X}") is True`, `has_env_ref("${env:X}") is False`.
- `test_extract_single_env_var`: `"${K}"` -> `"K"`, `" ${K} "` -> `"K"`, `"${K:-x}"` / `"Bearer ${K}"` / `"${env:K}"` -> `None`.
- `test_mask_env_refs`: `"Bearer ${K}"` -> `"Bearer ***K***"`.
- `test_find_legacy_env_refs`: returns `[("a.b", "${env:X:-d}", "${X:-d}")]` for `{"a": {"b": "${env:X:-d}"}}`.

`tests/test_hostconfig.py` (extend):
- `test_api_key_literal_refused`: config with `inference.endpoints.local.api_key: "sk-literal"` -> `HostConfigError` naming `inference.endpoints.local.api_key`.
- `test_api_key_reference_accepted`: `api_key: "${LLAMA_LOCAL_API_KEY}"` loads; `cfg.inference_raw["endpoints"]["local"]["api_key"] == "${LLAMA_LOCAL_API_KEY}"`.
- `test_escaped_literal_secret_refused`: `bot_token: "$${FAKE}"` -> refused (escape-aware guard).
- `test_secret_suffix_env_key_no_longer_exempt`: `foo_api_key_env: "sk-x"` -> refused (line 250 exemption removed).
- `test_legacy_api_key_env_in_validation_message`: `validate_host_config` on raw with `api_key_env: K` (bypassing migration) returns the message `inference.endpoints.<name>.api_key_env was replaced by 'api_key: "${K}"'.`
- Remove tests of `check_env_var_names` / `_format_env_name_error` (functions deleted by REQ-3; this is the ticket's own scope, not "editing tests to pass").

`tests/test_hostconfig_migration.py` (extend):
- `test_migration_rewrites_legacy_env_refs`: host yaml with `bot_token: "${env:TELEGRAM_BOT_TOKEN:-}"` and `api_key_env: LLAMA_LOCAL_API_KEY`; after `load_host_config(global_dir=tmp, migrate=True)` the file text contains `${TELEGRAM_BOT_TOKEN:-}` and `api_key: "${LLAMA_LOCAL_API_KEY}"`, no `${env:` and no `api_key_env`; a backup exists under `tmp/.migration-backup/`; YAML comments survive.
- `test_migration_env_rewrite_idempotent`: second load leaves the file byte-identical and creates no new backup.
- `test_json_migration_writes_compose_refs`: legacy `config.json` with a literal secret -> `config.yaml` holds `"${NAME}"`, `.env` holds the value.

`tests/test_inference.py` / `tests/test_inference_cli.py` (extend, rename `api_key_env` fixtures to `api_key`):
- `test_resolve_key_single_ref`: `api_key_ref="${K}"`, env `{"K": "v"}` -> `("v", "K", True)`.
- `test_resolve_key_composite_uses_generated_var`: `api_key_ref="${A:-${B}}"`, env `{"B": "v"}`, endpoint `local-gpu` -> `("v", "ALONG_INFERENCE_KEY_LOCAL_GPU", True)`.
- `test_resolve_key_empty_is_placeholder`: unset -> `(NON_SECRET_PLACEHOLDER_KEY, DEFAULT_CODEX_KEY_ENV, False)`.
- `test_codex_and_opencode_never_get_value`: for `codex` and `opencode` `runtime_launch(...)`, the secret value is absent from `launch.args` and from `launch.env["OPENCODE_CONFIG_CONTENT"]`, present only in `launch.secret_env`.
- `test_inference_show_prints_reference_not_value` (CLI): output contains `api_key:` with `${K}` and `(set)`, never the value.

`tests/test_orchestration_profiles.py`, `tests/test_webdev_scenarios.py`, `tests/test_webdev_services.py` (extend):
- `test_pipeline_run_preserves_shell_var`, `test_pipeline_prompt_preserves_literal`, `test_pipeline_runtime_interpolated`.
- `test_scenario_js_fields_preserved` (`wait_for.js` and `eval` keep `${x}`), `test_scenario_goto_interpolated`.
- `test_service_env_preserved_and_masked` (`services.*.env` raw value kept; `mask_env_dict` gives `***NAME***`), `test_service_command_interpolated`.

`tests/test_doctor*.py`: no new file. Add `test_doctor_reports_host_env_rewrite` to `tests/test_hostconfig_migration.py` instead: `_doctor_host_config_checks` output (captured with `capsys`, `ALONG_HOME=tmp`) names the rewritten keys.

## Commands (in order)

```bash
ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_envcfg.py tests/test_hostconfig.py tests/test_hostconfig_migration.py -q
# expect: all pass
ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_inference.py tests/test_inference_cli.py tests/test_inference_integration.py -q
# expect: all pass
ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_orchestration_profiles.py tests/test_webdev_scenarios.py tests/test_webdev_services.py tests/test_config_cli.py -q
# expect: all pass
git grep -n -e '${env:' -e 'api_key_env' -- scripts config skills docs tests .env.example
# expect: hits only in scripts/alongkit/envcfg.py (legacy detector), scripts/alongkit/hostconfig.py (migration rewrite),
#         scripts/alongkit/commands/doctor.py and their tests; none elsewhere
python scripts/along_kb_sync.py --check
# expect: exit 0
along lint scripts config skills docs tests .env.example
# expect: exit 0
along sanitize
# expect: no findings
python .along/scripts/test.py -q
# expect: same pass/fail set as before the change (full suite last, not the only check)
```

## Definition of done
- [x] AC1 "envcfg implements the Compose forms with unit tests per form, including `$$` and the required-variable error": `tests/test_envcfg.py` has the 15 tests above and passes.
- [x] AC2 "No `${env:` in code, configs, docs, skills or fixtures (grep check), doctor hint for leftovers": the `git grep` above shows only detector/migration hits; `test_legacy_env_form_rejected` and `test_doctor_reports_host_env_rewrite` pass.
- [x] AC3 "`api_key_env` gone; `api_key: ${VAR}` works for every runtime row of `along inference env`": `Endpoint.api_key_env` deleted, `test_codex_and_opencode_never_get_value` and the `resolve_endpoint_key` tests pass.
- [x] AC4 "Secret guard and redaction tests": `test_api_key_literal_refused`, `test_escaped_literal_secret_refused`, `test_error_never_contains_values`, `test_inference_show_prints_reference_not_value` pass.
- [x] AC5 "Automated tests passing": the three affected runs and the final full run pass; `along lint`, `along sanitize`, `along_kb_sync --check` clean.

## Decisions taken
- D1 `HostConfig` keeps the raw block as a new field `inference_raw: Dict[str, Any]` (plain dict after `check_secrets`, before `interpolate_data`), set at all four construction sites (1093, 1137, 1153, 1199); `_endpoint_from_raw` reads `api_key_ref` from it. The "or attach `raw_api_key_ref`" alternative in the body is dropped. (default, operator may override)
- D2 `webdev/config.py` `services.*.command` and `services.*.cwd` are interpolated (Compose behavior); a shell variable there is written `$${VAR}`; documented in `docs/topic--webdev-verification.md`. (default, operator may override)
- D3 Generated variable name: `ALONG_INFERENCE_KEY_` + endpoint name upper-cased with every char outside `[A-Z0-9]` replaced by `_` (`local-gpu` -> `ALONG_INFERENCE_KEY_LOCAL_GPU`). (default, operator may override)
- D4 `orchestrator.py:1405` (`prompt_file` contents) keeps calling `envcfg.resolve_env_string`, now with Compose syntax; inline `stages[*].prompt` stays preserved as the body says. This is an asymmetry the body did not address; the executor adds `test_prompt_file_compose_interpolation` in `tests/test_orchestration_profiles.py` and one sentence in `docs/topic--multi-runtime-orchestration.md` ("prompt files are interpolated; write `$${X}` for a literal"). Reported to the operator as an open design point. (default, operator may override)
- D5 Historical files are not swept: `.along/DECISIONS/**`, `docs/decisions/**`, `.along/ISSUES/done/**`, `.along/SESSIONS/**`, `.along/.migration-backup/**`, `CHANGELOG.md` entries of past versions, generated `llms-full.txt` (regenerated by kb-sync). (default, operator may override)
- D6 `along doctor` on the host file prints one `[INFO]` line per rewritten key from `MigrationResult` (no `[FAIL]`); `[FAIL]` only for a `${env:` / `api_key_env` found in a tracked file (webdev scenario/pipeline, orchestration profile, repo config) via `envcfg.find_legacy_env_refs`. (default, operator may override)

## Do not
- Do not touch repo config readers or add any reader of `.along/config.json` / `.along/config.yaml` (that is Order 8, `debt--unified-repo-config-yaml`).
- Do not change `load_dotenv_vars` / `load_env_vars` precedence or the root `.env` behavior (Order 8 owns that).
- Do not add a second migration path or a `doctor --fix`-only rewrite for the host file.
- Do not change OpenCode's own `{env:NAME}` syntax in `OPENCODE_CONFIG_CONTENT` (`inference.py:426`).
- Do not edit ADRs, `.along/ISSUES/done/**`, sessions, or projections (`ISSUES.md`, `DECISIONS.md`, `CONSTRAINTS.md`, `docs/INDEX.md`) by hand.
- Do not edit tests outside this ticket's scope to make them pass; tests change only where they exercise `${env:` / `api_key_env` / `check_env_var_names`.
- Do not touch the real `~/.along` in tests; do not install anything globally.

## Verification Plan
- See "Commands (in order)" above; the full suite runs last and is never the only check.

## Requirement -> Step map
| Requirement | Steps |
| :--- | :--- |
| REQ-1 Compose syntax (`${VAR}`, `:-`, `-`, `:?`, `?`, `$$`) everywhere; `${env:VAR}` rejected | 1 |
| REQ-2 missing required var fails naming config key path and variable name, never value | 1 |
| REQ-3 plain `api_key` replaces `api_key_env`; `check_env_var_names` and `*_env` handling removed | 2 |
| REQ-4 secret guard checks references (`$$`-safe); Codex/OpenCode derive var name from `${NAME}` or generated env var | 1, 2 |
| REQ-5 `preserve_paths` keeps code/service-env `${...}` uninterpolated with tests | 1 |
| REQ-6 examples, docs, skills, `.env.example`, fixtures updated; `along doctor` flags leftover `${env:` with rewritten form | 3 |

## Risks & Edge Cases
- **Shell commands in orchestration pipelines (`stages[*].run`)**: Bash commands inside `stages[*].run` can legitimately use `${ my_shell_var }`! Preserving `("stages", "*", "run")` in `orchestration_profiles.py` (just like `("services", "*", "env")` in `webdev/config.py`) prevents `envcfg` from blanking shell variables at YAML load time.
- **OpenCode `{env:NAME}` syntax**: Note that OpenCode's OWN `OPENCODE_CONFIG_CONTENT` JSON uses `{env:NAME}` (no leading `$`). That is OpenCode's internal provider syntax generated by `inference.py:426`, NOT Along's `${env:NAME}` syntax - keep `{env:...}` in `OPENCODE_CONFIG_CONTENT` untouched!
- **Developer machines with yesterday's `~/.along/config.yaml`**: the host migration rewrites it on the first load (with backup); hooks and commands keep working. `along doctor` shows what was rewritten.
- **Shell variables in interpolated fields**: after the switch, a shell `${VAR}` in an interpolated (not preserved) field is substituted; it must be written `$${VAR}`. Docs (`topic--webdev-verification`, `topic--multi-runtime-orchestration`) state which fields are interpolated.

## Revision 2 (2026-12-17T17:08:27Z, along plan revise)

Reason: operator review: one host migration for env:, explicit preserve paths, nested refs

## Review revision (2026-12-17)

Changes made in the body above after operator review:
- The `${env:X}` -> `${X}` and `api_key_env` -> `api_key: "${X}"` rewrite of the host file is a step of the existing host migration in `hostconfig.py` (one migration, automatic, with backup). No `doctor --fix`-only rewrite; doctor only reports. Loaders raise on `${env:` only in tracked files.
- Explicit `preserve_paths` list per `interpolate_data()` call site, with a test per field, because every `${NAME}` in an interpolated field is now substituted (shell variables must be written `$${VAR}`).
- The parser supports nested references in the default/message part (`${A:-${B}}`).
- Line references fixed (`_extract_legacy_secrets_to_env` 916, `_format_secret_error` 650).
