# Plan: Block agent reads of package caches and runtime shims; report runtime versions in doctor

Execution Mode: Role-Based (crosses hooks/containment, hooks/predicates, doctor and a new inventory module; 6 files)
Order: 15
Depends on: bug--containment-grep-regex-as-path (Order 3, edits `containment.touched_paths()` search branch), debt--unified-repo-config-yaml (Order 8, edits `commands/doctor.py`), bug--doctor-hangs-on-submodules (Order 14, wraps `handle_doctor_command`)
Touches: scripts/alongkit/hooks/containment.py, scripts/alongkit/hooks/predicates.py, scripts/alongkit/runtime_inventory.py (new), scripts/alongkit/runner/opencode.py (import only), scripts/alongkit/commands/doctor.py, tests/test_workspace_containment.py, tests/test_doctor_runtimes.py (new), docs/topic--runtime-hooks-and-gates.md

## Problem & Root Cause (verified in code)

1. No runtime inventory: `along doctor` (`commands/doctor.py`) reports the configured execution runtime and
   whether its binary is on PATH (`_doctor_runtime_checks()` ~184-212 via
   `service_config.resolve_operational_defaults()`), but never the installed version or npm package of
   `claude`, `codex`, `opencode`, `pi`, `dsh`, nor a cached `codex-acp`. The only version probe is private to
   the OpenCode runner (`runner/opencode.py::validate_runtime_version()` ~98-128, minimum
   `runtime.OPENCODE_MIN_VERSION = "2.3.2"`, `runtime.py` ~50). So a debugging agent opens shims and
   bundles instead.
2. Shell reads are not inspected: `containment.touched_paths()` (`hooks/containment.py` ~426-469) returns,
   for `SHELL_TOOLS` (`hooks/adapters/normalize.py` ~89: `run_command`, `execute_command`, `bash`, `shell`),
   only the cwd and `TargetFiles`; the command text is never parsed. `cat`, `rg`, `Get-Content` on
   `~/AppData/Local/npm-cache/_npx/...` pass, while `read_file` on the same path asks/denies.
3. Misleading hint: `predicates.check_workspace_containment()` (~2742-2779) always suggests declaring
   `read_roots` for a read outside scope. Only credential stores (`SECRET_DIRS`, containment ~68-71) get a
   different message. Also `~/.codex` is in `GLOBAL_READ_DIRS` (~66), so `~/.codex/packages/...` is
   readable today via `read_file`.

Ticket staleness: the acceptance criterion "JSON and text modes" of `along doctor` assumes a JSON mode;
`handle_doctor_command()` has none (only `entities|docs|issues` sub-modes, ~447-496). This plan adds a
`runtimes` sub-mode with `--json` (see Design B). `check_workspace_containment` lives in
`hooks/predicates.py`, not in `containment.py` as the ticket implies.

## Design / Decisions

### A. Package-cache classification (REQ-2)
- New `containment.package_cache_roots(home_dir, env) -> List[str]` (canonical, existing or not), built from
  fixed, documented locations; no subprocess (`npm config get cache` would cost 300+ ms per hook call):
  - npm: `$npm_config_cache`; Windows `%LOCALAPPDATA%\npm-cache` and `%APPDATA%\npm-cache`; POSIX `~/.npm`
    (covers `_npx` and `_cacache`).
  - pnpm: `$PNPM_HOME` (global shims and, on Windows, the store; covers the observed `D:\Tools\pnpm\bin`
    when `PNPM_HOME` points there or to its parent), `$npm_config_store_dir`; Windows `%LOCALAPPDATA%\pnpm`;
    POSIX `~/.local/share/pnpm`, `~/Library/pnpm`, `~/.pnpm-store`.
  - Codex: `~/.codex/packages`.
  - Exclusion: a cache root that contains the workspace root is dropped (never block the repo itself).
- `ContainmentPolicy` gets `package_cache_roots: List[str]` and `is_package_cache(path)`. `can_read()`
  checks it right after `denied_roots` and BEFORE the workspace/read-root checks, so `GLOBAL_READ_DIRS`
  (`~/.codex`) and declared `read_roots` do not re-open it (Decision D2). `can_write()` gets the
  same check (an agent has no reason to write into a cache).
- No new config key. Operator escape hatch is the existing user-approval path (`along gates ack` /
  a one-off user approval), because a deliberate package-source review is rare and should be visible.

### B. Shell read inspection, narrow by design (REQ-2, ticket Q1)
- Only explicit read commands are parsed, and their path arguments are checked ONLY against package-cache
  roots (and credential stores, which are already "never"). General shell containment for other paths
  stays out of scope, so build/test commands inside the repo and ordinary reads elsewhere get no new
  prompts (no false positives by construction).
- Implementation: `touched_paths()` keeps its current output; a new function
  `shell_read_paths(event) -> List[str]` uses `hooks/shellparse.py` (`split_segments()` ~83, `words()` ~160;
  the same splitter `deletion.py` and `escalation.py` use). Command text from `CommandLine` / `command` /
  `cmd` (the keys `predicates._extract_command()` ~310 reads). For each segment whose first word
  (basename, lowercased, `.exe` stripped) is in `SHELL_READ_COMMANDS` = `cat`, `type`, `gc`,
  `get-content`, `head`, `tail`, `less`, `more`, `bat`, `sed`, `awk`, `grep`, `rg`, `findstr`, `sls`,
  `select-string`, `strings`, `xxd`, `od`: every word that does not start with `-` (plus the value of
  `-Path` / `-LiteralPath` / `-FilePath`) is a candidate; a `SUBST` word or an unparseable command
  (`split_segments()` returns `None`) yields nothing (fail open for this narrow check; the classic
  containment checks still apply).
- Candidates resolve against the event cwd (`CWD_ARG_KEYS`) or the workspace base; `~` and `%VAR%` /
  `$env:VAR` / `$VAR` forms of `LOCALAPPDATA`, `APPDATA`, `HOME`, `USERPROFILE`, `PNPM_HOME` are expanded
  with the same env mapping used for the roots, so `Get-Content $env:LOCALAPPDATA\npm-cache\...` is caught.
- `violations()` adds `("shell-read", path)` for a candidate inside a package-cache root or a credential
  store. Regex pattern arguments of `rg`/`grep` (first positional) are only a problem if they resolve inside
  a cache root, which a regex practically never does.

### C. Denial message (REQ-2)
- `check_workspace_containment()` gets a branch before the generic hint: when `policy.is_package_cache(path)`
  the reason is `Workspace containment violation [gate: workspace-containment]: '<path>' is a third-party
  package cache or runtime shim; agents do not read it. Ask the tool instead: '<cli> --version',
  'along doctor runtimes', 'npm view <pkg> version', 'pnpm list -g --depth 0', or the package docs.`
  Decision: DENY in interactive and autonomous mode (like credential stores); the `read_roots` hint is
  never shown for these paths. The `what` map gains `"shell-read": "Shell read"`.

### D. Runtime inventory in doctor (REQ-1, ticket Q3)
- New module `scripts/alongkit/runtime_inventory.py`:
  - `RUNTIME_CLIS` table: `claude`, `codex`, `opencode`, `pi`, `dsh` (the `RUNNER_MAP` keys in
    `runner/__init__.py` ~25-35 minus aliases and `generic`). Binary via
    `service_config.resolve_runner_binary(rt)` (~648).
  - `probe_cli(rt) -> dict`: `[exe, "--version"]` through `proc.run_capture(timeout=5)`, first semver parsed
    (same rule as `runner/opencode.py::_parse_semver`; move that helper here and import it back in the
    runner to avoid a duplicate).
  - `npm_package_of(exe) -> Optional[(name, version)]`: bounded file checks next to the resolved shim, in
    the known global layouts: `<shimdir>/node_modules/<pkg>/package.json` (npm on Windows),
    `<shimdir>/../lib/node_modules/<pkg>/package.json` (npm on POSIX),
    `<PNPM_HOME>/global/*/node_modules/<pkg>/package.json` (pnpm). Candidate package names per runtime come
    from `RUNTIME_CLIS` (for opencode: `@opencode/cli` and `opencode-ai`, as named in the ticket).
    Along code reads these metadata files on the agent's behalf; that is the point of REQ-1.
  - `cached_codex_acp() -> Optional[dict]`: newest
    `<npm cache>/_npx/*/node_modules/@agentclientprotocol/codex-acp/package.json` (version + dir), using
    the same root list as Design A.
  - Hints: OpenCode below `runtime.OPENCODE_MIN_VERSION` -> warn; opencode installed from the deprecated
    variant -> warn with the replacement package; CLI not found -> info.
- Doctor: new sub-mode `along doctor runtimes [--json]` (help text updated), plus a compact
  `--- Runtime CLIs ---` section in the full report (one line per runtime; not-installed runtimes as one
  `[INFO]` line). Added as `_doctor_runtime_cli_checks(warnings)` called right after
  `_doctor_runtime_checks()` (~941). Doctor functions touched: `handle_doctor_command`/`_doctor_main`
  (new sub-mode branch next to `issues` ~491-496, one call line ~941), new `_doctor_runtime_cli_checks`.
  Version probes are not git calls, so Order 14's git budget does not apply; each probe has its own 5 s
  timeout (Order 14 Step 1 makes that timeout reliable on Windows).

## Steps

### Step 1: Package-cache roots and policy check
**Files**: `scripts/alongkit/hooks/containment.py`
- Add `package_cache_roots()` (Design A), `ContainmentPolicy.package_cache_roots` + `is_package_cache()`,
  the early checks in `can_read()` / `can_write()`, and population in `build_policy()` (~310-389, next to
  `denied`), passing `home_dir` and `os.environ` (tests pass a fake env through a new optional `env`
  parameter of `build_policy`). Update the module docstring "never" bullet.

### Step 2: Shell read candidates
**Files**: `scripts/alongkit/hooks/containment.py`
- Add `SHELL_READ_COMMANDS`, `COMMAND_ARG_KEYS`, `_expand_env_refs()`, `shell_read_paths(event, env)`;
  `violations()` (~472) appends `("shell-read", path)` for candidates where `policy.is_package_cache(path)
  or policy.is_secret(path)`. Do not touch the SEARCH_TOOLS `pattern` branch (Order 3 owns it).

### Step 3: Denial message
**Files**: `scripts/alongkit/hooks/predicates.py`
- In `check_workspace_containment()` (~2764-2779): `what` map entry for `shell-read`; package-cache reason
  and unconditional DENY (Design C). Credential-store branch unchanged.

### Step 4: Runtime inventory module
**Files**: `scripts/alongkit/runtime_inventory.py` (new), `scripts/alongkit/runner/opencode.py` (import only)
- Move `_parse_semver()` (`runner/opencode.py` lines 26-30) into `runtime_inventory.py` as public
  `parse_semver(raw: str) -> Optional[Tuple[int, int, int]]` (same regex `(\d+)\.(\d+)\.(\d+)`). In
  `runner/opencode.py` replace the def with `from ..runtime_inventory import parse_semver as _parse_semver`
  so existing callers and tests keep the name. No import cycle: `runtime_inventory` imports only `proc`,
  `runtime`, `service_config` (which imports `bootstrap, envcfg, repo, textio`).
- Public functions with these exact signatures: `probe_cli(rt: str) -> Dict[str, Any]` returning
  `{"runtime", "binary", "found": bool, "version": Optional[str], "raw": str, "package": Optional[str],
  "package_version": Optional[str], "hints": List[str]}`; `npm_package_of(exe: str, candidates: Sequence[str],
  env: Mapping[str, str]) -> Optional[Tuple[str, str]]`; `cached_codex_acp(env: Mapping[str, str], home: str)
  -> Optional[Dict[str, str]]` returning `{"version", "dir"}`; `inventory(env=None, home=None) -> Dict[str, Any]`
  returning `{"runtimes": [probe_cli(rt) for rt in RUNTIME_CLIS], "codex_acp": cached_codex_acp(...)}`.
- Hint texts (exact): `"opencode <v> is below the supported minimum <OPENCODE_MIN_VERSION>; upgrade it."` and
  `"opencode is installed from the deprecated package 'opencode-ai'; install '@opencode/cli' instead."`.
- Pure functions, no printing; JSON-serializable dicts. Cache root list comes from
  `containment.package_cache_roots(home, env)` (Step 1), not a second copy.

### Step 5: Doctor wiring
**Files**: `scripts/alongkit/commands/doctor.py`
- `runtimes` sub-mode with `--json` (prints `json.dumps({"runtimes": [...], "codex_acp": ...}, indent=2)`
  and returns 0); text mode prints the same as the full-report section.
- `_doctor_runtime_cli_checks(warnings)` in the full report.

### Step 6: Tests
**Files**: `tests/test_workspace_containment.py`, `tests/test_doctor_runtimes.py` (new). Hermetic: temp home
via `build_policy(home=...)`, fake `env` mapping for `LOCALAPPDATA`/`APPDATA`/`PNPM_HOME`, temp dirs only.
- Containment (new class `TestPackageCacheReads(_ContainmentFixture)` in `tests/test_workspace_containment.py`;
  the fixture at line 55 already patches `HOME`/`USERPROFILE` to `self.home` and `tempfile.gettempdir` to
  `self.tmp`; extend `setUp` of the new class with `mock.patch.dict(os.environ, {"LOCALAPPDATA":
  <home>/AppData/Local, "APPDATA": <home>/AppData/Roaming, "PNPM_HOME": <base>/pnpm})`; `run_gate` helper line 78).
  Test names and assertions:
  - `test_read_file_npx_cache_denied_with_cli_hint`: `read_file` on
    `<home>/AppData/Local/npm-cache/_npx/x/node_modules/a/index.js` -> `res.decision == GateDecision.DENY`,
    `"package cache" in res.reason`, `"--version" in res.reason`, `"read_roots" not in res.reason`.
  - `test_read_file_cache_denied_in_autonomous_mode`: same with `containment.AUTONOMOUS_ENV` set to `"1"` -> DENY.
  - `test_shell_cat_npx_cache_denied`, `test_shell_rg_pnpm_bin_denied` (`rg foo <PNPM_HOME>/bin/opencode.ps1`),
    `test_shell_get_content_env_path_denied` (`Get-Content -Path $env:LOCALAPPDATA\npm-cache\x.js`): each
    `res.decision == GateDecision.DENY`, reason starts with
    `"Workspace containment violation [gate: workspace-containment]"` and contains `"package cache"`.
  - `test_codex_packages_denied_despite_global_read_dir`: `read_file` on `<home>/.codex/packages/x` -> DENY;
    `read_file` on `<home>/.codex/config.toml` -> not DENY (regression guard for `GLOBAL_READ_DIRS`).
  - `test_shell_commands_without_cache_paths_allowed`: each of `python -m pytest -q`, `rg TODO scripts`,
    `cat README.md`, `npm --version`, `pnpm list -g --depth 0`, `cat <sibling>/file` -> decision is not DENY.
  - `test_read_roots_do_not_reopen_cache`: `options={"read_roots": [<npm-cache dir>]}` -> still DENY.
  - `test_workspace_inside_pnpm_home_not_blocked`: set `PNPM_HOME` to `self.base` (parent of `self.ws`);
    `read_file` on `<ws>/src/a.py` -> not DENY.
- Doctor (`tests/test_doctor_runtimes.py`, class `DoctorRuntimesTests`; temp dir with `bin/` prepended to `PATH`,
  `ALONG_HOME` and `HOME`/`USERPROFILE` pointed at temp dirs; fake CLIs are `<name>.cmd` on Windows /
  executable scripts on POSIX that echo a version; all via `mock.patch.dict(os.environ, ...)`):
  - `test_probe_cli_reports_version`: fake `claude` echoes `1.2.3 (Claude Code)` -> `probe_cli("claude")["version"] == "1.2.3"`.
  - `test_opencode_deprecated_variant_hint`: fake pnpm global layout `<PNPM_HOME>/global/5/node_modules/opencode-ai/package.json`
    and shim in `<PNPM_HOME>` -> hint text contains `"deprecated package 'opencode-ai'"`.
  - `test_opencode_below_min_version_warns`: fake `opencode` echoes `2.0.0` -> hint contains `"below the supported minimum"`.
  - `test_cached_codex_acp_reported`: `<LOCALAPPDATA>/npm-cache/_npx/abc/node_modules/@agentclientprotocol/codex-acp/package.json`
    with `"version": "0.9.1"` -> `cached_codex_acp(...)["version"] == "0.9.1"`.
  - `test_missing_cli_is_info_not_error`: `pi` absent -> `found is False`, no exception.
  - `test_doctor_runtimes_json`: `handle_doctor_command(root, ["runtimes", "--json"])` returns 0; captured stdout
    parses with `json.loads`; keys `runtimes` and `codex_acp` present; each runtime entry has `runtime`, `found`, `version`.
  - `test_doctor_runtimes_text`: `handle_doctor_command(root, ["runtimes"])` stdout contains `--- Runtime CLIs ---`
    and one line per runtime in `RUNTIME_CLIS`.
  - `test_opencode_runner_still_parses_semver`: `from alongkit.runner.opencode import _parse_semver`;
    `_parse_semver("opencode 2.3.2") == (2, 3, 2)`.

### Step 7: Docs
**Files**: `docs/topic--runtime-hooks-and-gates.md`
- Workspace-containment section: package caches are never readable (file and shell read tools), what the
  denial suggests, and `along doctor runtimes [--json]`.

## Verification Plan

- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_workspace_containment.py tests/test_doctor_runtimes.py tests/test_config_cli.py -q`
  plus every test file that imports `alongkit.runner.opencode` (find with
  `git grep -ln "runner.opencode\|OpenCodeRunner" tests`), because `_parse_semver` moves.
- `along graph-impact` on `containment.violations` and `ContainmentPolicy.can_read` (every hook call).
- Manual: `along doctor runtimes` on the operator machine lists claude/codex/opencode/pi with versions;
  a `Get-Content` on the npm cache from an agent session is denied with the CLI hint.

## Requirement -> Step map

| Requirement | Steps |
| --- | --- |
| REQ-1 doctor reports runtime CLI versions and package variant hints | 4, 5, 6 |
| REQ-2 classify package caches; deny via file-read and read-only shell; CLI-query hint, not read_roots | 1, 2, 3, 6, 7 |
| REQ-3 hermetic tests for denials (file + shell) and runtime reporting | 6 |
| AC: doctor text and JSON output | 5, 6 |
| AC: containment blocks file and shell reads with CLI hints | 1, 2, 3, 6 |

## Risks & Edge Cases

- Hook hot path: `package_cache_roots()` is a few `os.path` joins per call; shell parsing only runs for
  `SHELL_TOOLS` and only checks a short command list.
- Paths built at runtime (`$p = ...; cat $p`) or through an interpreter (`node -e`, `python -c`) are not
  caught; documented as a limit (the gate does not classify arbitrary commands, see the `shellparse`
  docstring).
- Machines with a custom npm cache not exported as `npm_config_cache` are not covered; Decision D4 adds
  no config key for now.
- Order 3 and this plan both edit `touched_paths()`/`violations()` neighbors in `containment.py`; this plan
  adds new functions and one `violations()` hunk and leaves the SEARCH_TOOLS branch to Order 3.
- `--version` of a broken shim may hang; the 5 s timeout plus Order 14 Step 1 bounds it.

## Commands (in order)

1. `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_workspace_containment.py tests/test_doctor_runtimes.py tests/test_config_cli.py tests/test_runtime_adapters.py tests/test_runtime_contracts.py tests/test_pipeline_orchestrator.py tests/test_inference_integration.py -q`
   - expected: all pass (the last four import `alongkit.runner.opencode` and cover the `_parse_semver` move).
2. `/along-graph-impact` on `containment.violations` and `ContainmentPolicy.can_read` - expected: no caller outside
   the containment gate depends on `can_read()` returning True for `~/.codex/packages`.
3. `along lint scripts/alongkit/hooks/containment.py scripts/alongkit/hooks/predicates.py scripts/alongkit/runtime_inventory.py scripts/alongkit/runner/opencode.py scripts/alongkit/commands/doctor.py tests/test_workspace_containment.py tests/test_doctor_runtimes.py docs/topic--runtime-hooks-and-gates.md` - expected: clean.
4. `along sanitize` - expected: clean.
5. Manual (operator, optional): `along doctor runtimes` and `along doctor runtimes --json` on the Windows host.

## Definition of done

- [x] AC "doctor prints runtime package/version hints in JSON and text modes" (REQ-1): `test_doctor_runtimes_json`,
      `test_doctor_runtimes_text`, `test_probe_cli_reports_version`, `test_opencode_deprecated_variant_hint`,
      `test_opencode_below_min_version_warns`, `test_cached_codex_acp_reported` pass; the full `along doctor` report
      has the `--- Runtime CLIs ---` section.
- [x] AC "containment blocks package-cache reads for read_file and run_command with CLI hints" (REQ-2):
      the `TestPackageCacheReads` tests pass, including `test_shell_commands_without_cache_paths_allowed` (no false positives).
- [x] REQ-3: hermetic tests in `tests/test_workspace_containment.py` and `tests/test_doctor_runtimes.py`; no test
      touches the real home, npm cache or `PATH` outside `mock.patch.dict`.
- [x] AC "automated tests pass": command 1 green; lint and sanitize clean; docs section updated (Step 7).

## Decisions taken

- D1 (Q1 shell scope): inspect only the commands in `SHELL_READ_COMMANDS`, and only against package-cache roots and
  credential stores; no general shell containment. (default, operator may override)
- D2 (Q2 override): package caches are denied even when listed in `read_roots`; the only override is a user approval /
  `along gates ack`. (default, operator may override)
- D3 (Q3 doctor scope): compact `--- Runtime CLIs ---` section in full `along doctor` plus `along doctor runtimes [--json]`.
  (default, operator may override)
- D4 (Q4 extra roots): no host key `containment.package_cache_roots`; env vars cover npm and pnpm. (default, operator may override)
- D5 (Q5 opencode variant): ship the deprecated-variant hint as named in the ticket (`opencode-ai` -> `@opencode/cli`),
  one table entry in `RUNTIME_CLIS`. (default, operator may override)
- D6: `_parse_semver` moves to `runtime_inventory.parse_semver`; the runner re-imports it under the old name. (default)

## Do not

- Do not edit the `SEARCH_TOOLS` `pattern` branch of `touched_paths()`: bug--containment-grep-regex-as-path (Order 3) owns it.
- Do not change the credential-store (`SECRET_DIRS`) branch or remove `.codex` from `GLOBAL_READ_DIRS`.
- Do not add general shell-path containment, a new repo config key, or a host config key.
- Do not touch `_doctor_runtime_checks()`, `_doctor_host_config_checks()` or the git-budget wrapper/report added by
  bug--doctor-hangs-on-submodules (Order 14); only add the `runtimes` sub-mode branch and one call line.
- Do not spawn `npm config get cache` or any package manager from hooks.
- Do not edit existing tests to make them pass; tests never read the real npm/pnpm cache or `~/.codex`.
- Do not hand-edit projections.
