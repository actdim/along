# Plan: Block agent reads of package caches and runtime shims; report runtime versions in doctor

Execution Mode: Role-Based (crosses hooks/containment, hooks/predicates, doctor and a new inventory module; 6 files)
Order: 15
Depends on: bug--containment-grep-regex-as-path (Order 3, edits `containment.touched_paths()` search branch), debt--unified-repo-config-yaml (Order 8, edits `commands/doctor.py`), bug--doctor-hangs-on-submodules (Order 14, wraps `handle_doctor_command`)
Touches: scripts/alongkit/hooks/containment.py, scripts/alongkit/hooks/predicates.py, scripts/alongkit/runtime_inventory.py (new), scripts/alongkit/commands/doctor.py, tests/test_workspace_containment.py, tests/test_doctor_runtimes.py (new), docs/topic--runtime-hooks-and-gates.md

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
  (`~/.codex`) and declared `read_roots` do not re-open it (Q2 default, below). `can_write()` gets the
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
**Files**: `scripts/alongkit/runtime_inventory.py` (new), `scripts/alongkit/runner/opencode.py` (import the
moved `_parse_semver`; only if the move is done, otherwise import from the runner)
- As in Design D; pure functions, no printing; JSON-serializable dicts.

### Step 5: Doctor wiring
**Files**: `scripts/alongkit/commands/doctor.py`
- `runtimes` sub-mode with `--json` (prints `json.dumps({"runtimes": [...], "codex_acp": ...}, indent=2)`
  and returns 0); text mode prints the same as the full-report section.
- `_doctor_runtime_cli_checks(warnings)` in the full report.

### Step 6: Tests
**Files**: `tests/test_workspace_containment.py`, `tests/test_doctor_runtimes.py` (new). Hermetic: temp home
via `build_policy(home=...)`, fake `env` mapping for `LOCALAPPDATA`/`APPDATA`/`PNPM_HOME`, temp dirs only.
- Containment (new class `TestPackageCacheReads(_ContainmentFixture)`, `run_gate` helper ~78):
  - `read_file` on `<home>/AppData/Local/npm-cache/_npx/x/node_modules/a/index.js` -> DENY with the CLI
    hint, not `read_roots`, both interactive and autonomous.
  - `run_command` `cat <cache>/_npx/.../index.js`, `rg foo <PNPM_HOME>/bin/opencode.ps1`,
    `Get-Content -Path $env:LOCALAPPDATA\npm-cache\x.js` -> DENY.
  - `read_file` on `<home>/.codex/packages/x` -> DENY although `~/.codex` is a global read dir.
  - No false positives: `python -m pytest -q`, `rg TODO scripts`, `cat README.md`, `npm --version`,
    `pnpm list -g --depth 0` -> allowed; `cat <sibling-dir>/file` still allowed for shell (no new general
    shell containment).
  - Explicit `read_roots` containing the cache does not re-open it.
  - Workspace located inside a fake `PNPM_HOME` -> the cache root is dropped, workspace reads allowed.
- Doctor (`tests/test_doctor_runtimes.py`): fake CLIs on a temp `PATH` printing versions; a fake pnpm
  global layout with `node_modules/opencode-ai/package.json` -> deprecated-variant hint; OpenCode `2.0.0`
  -> min-version warning; fake npx cache with `@agentclientprotocol/codex-acp` -> reported;
  `along doctor runtimes --json` output parses and holds the fields; text mode lines present.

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
- Machines with a custom npm cache not exported as `npm_config_cache` are not covered; the open question
  below proposes no config key for now.
- Order 3 and this plan both edit `touched_paths()`/`violations()` neighbors in `containment.py`; this plan
  adds new functions and one `violations()` hunk and leaves the SEARCH_TOOLS branch to Order 3.
- `--version` of a broken shim may hang; the 5 s timeout plus Order 14 Step 1 bounds it.

## Open questions for the operator

- Q1 (shell scope): inspect only the listed read commands and only against package caches and credential
  stores? Proposed default: yes; no general shell containment.
- Q2 (override): package caches denied even when listed in `read_roots`, override only via user approval /
  `along gates ack`? Proposed default: yes.
- Q3 (doctor scope): compact section in full `along doctor` plus `along doctor runtimes [--json]` for detail?
  Proposed default: yes.
- Q4 (extra roots): add a host key `containment.package_cache_roots` in `~/.along/config.yaml` for custom
  cache locations? Proposed default: no for now; env vars cover npm and pnpm.
- Q5 (opencode variant): the ticket calls `opencode-ai` deprecated in favor of `@opencode/cli`; confirm
  before the hint text ships. Proposed default: ship the hint as named in the ticket, in one table entry.
