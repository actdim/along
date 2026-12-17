# Plan: Docker Compose env reference syntax (`${VAR}`) and plain config keys (remove `*_env` and `${env:...}`)

Execution Mode: Role-Based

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

## Verification Plan
- `python .along/scripts/test.py tests/test_envcfg.py tests/test_hostconfig.py tests/test_hostconfig_migration.py tests/test_inference.py -q`
- `python .along/scripts/test.py -q`
- Grep verification: verify zero `${env:` and zero `api_key_env` in `scripts/` (outside migration/doctor leftover detection), `config/`, `.env.example`, `skills/`, `docs/`, and non-detector `tests/` fixtures.
- `python scripts/along_kb_sync.py --check`, `along sanitize`, `along lint`.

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
