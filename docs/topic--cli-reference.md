---
protocol: along
protocol_version: "3.9.4"
slug: cli-reference
title: Along CLI Command Reference
type: reference
curated: true
created: 2026-09-14
updated: 2026-12-28
tags: [cli, commands, router, lifecycle, tools, reference, cursor]
---

# Along CLI Command Reference

This document provides the canonical command-line interface reference for the `along` toolchain.

The Along CLI acts as the unified command router for human developers, terminal scripts, CI/CD pipelines, and autonomous AI agents. It guarantees identical execution semantics whether invoked as a globally installed console script, via Python directly in a repository checkout, or through a shared global installation.

---

## 1. Invocation Architecture & Paths

The CLI is routed through `scripts/along_exec.py` backed by the shared `alongkit` engine library. It automatically ensures runtime dependencies (such as `ruamel.yaml`) via `uv run` fallback if they are missing in the active interpreter.

```text
Invocation Paths:
  1. Canonical Console Script:   along <command> [subcommand] [options...]
  2. Local Repository Checkout: python scripts/along_exec.py <command> [subcommand] [options...]
  3. Global User Installation:   python ~/.along/bin/along_exec.py <command> [subcommand] [options...]
```

### In-Band vs Out-of-Band Execution

- **In-Band (Inside Agent Session)**: Standard day-to-day workflow driven by the agent using specialized skills (`/along-test`, `/along-wrap`, `/along-kb-sync`).
- **Out-of-Band (External OS Terminal CLI)**: Direct command execution by the developer or bootstrap scripts via `along <command>` (e.g. `along update`, `along doctor`). Essential for initial bootstrapping, protocol upgrades, and disaster recovery when runtime lifecycle hooks are in a broken state.

General help and command listing are accessible via:
```bash
along --help
along <command> --help
along <command> <subcommand> --help
```

For the entity and repository commands (section 3), `-h` / `--help` anywhere after the
subcommand, before a `--` separator, prints the usage for that subcommand, exits 0 and writes
nothing. `run`, `kb`, `graph`, the tool engines and the lifecycle hooks pass `--help` on to the
command they run. Entity names that start with `-` are rejected with exit code 2.

`along --version` (or `-V`) prints `along <toolchain version> (protocol v<protocol version>)` and
exits 0. It works the same through every invocation path above, including the file-install shims
(`along`, `along.cmd`, `along.ps1`) that call `along_exec.py` directly; `docker/Dockerfile` uses it
as a build-time check.

---

## 2. Project Lifecycle Hooks

Lifecycle commands provide a uniform execution contract across any programming language or build stack. They execute repository-specific hooks in `.along/scripts/` when present, or automatically detect the underlying project runner.

### `along build`
Executes the project build lifecycle hook.
- **Engine Script**: `.along/scripts/build.py`
- **Auto-Detection Fallback**: Detects `package.json` (`npm run build`), `Cargo.toml` (`cargo build`), `.csproj`/`.sln` (`dotnet build`), `pyproject.toml`/`setup.py` (`python -m build`).
- **Synthesis**: If no build script exists, automatically synthesizes a verified or unconfigured template in `.along/scripts/build.py`. An unconfigured template exits `0` with a `[Warning]` that nothing was verified, and the wrap / commit quality gates report "tests are not configured" instead of a pass.
- **Usage**:
  ```bash
  along build [args...]
  ```

### `along test`
Executes automated test suites using quiet, token-efficient flags.
- **Engine Script**: `.along/scripts/test.py`
- **Auto-Detection Fallback**: Detects `pytest` (`pytest -q`), `npm` (`npm test`, only when `package.json` has a `test` script; no `--silent` is added), `dotnet` (`dotnet test <solution or test project> -v q`, only with a `*.sln` / `*.slnx` or a test project referencing `Microsoft.NET.Test.Sdk` / `<IsTestProject>`; a library project alone detects nothing), `cargo` (`cargo test -q`).
- **Enclosing hook**: a nested context without its own hook runs the nearest enclosing context's hook of the same git repository instead of synthesizing one; a folder with only an `AGENTS.md` uses the enclosing context.
- **No tests is not a pass**: when the runner output shows zero executed tests (`Ran 0 tests`, `no tests ran`, `Total tests: 0`, `No test is available`, `No test files found`, ...), `along test` prints `FAIL: ... executed no tests` and exits `5`, and the run is not recorded green. Output that says nothing about test counts is judged by the exit code alone. Executed-test counting strips ANSI colour codes first, and `npm test` resolves to the `package.json` `test` script for runner detection.
- **Test policy & scoping flags**:
  - By default, `along test` runs under the effective verify policy of the bound issue (approved plan snapshot > repository config).
  - `--full`: Forces running the full test suite.
  - `--affected`: Runs tests targeting attributed files in the active session.
  - `--scope <name>`: Runs a named test scope declared in `.along/config.yaml` under `verify.scopes`.
  - Flags are consumed by Along and stripped from the hook's argv. Environment variables `ALONG_TEST_MODE`, `ALONG_TEST_SCOPE`, and `ALONG_ATTRIBUTED_FILES` are passed to `.along/scripts/test.py`.
  - The repository `verify` block of `.along/config.yaml` (`tests: required | none`, `reason`, `tracked_by`, `checks`, `scopes`) sets the repository default. `required`: tests must actually run. `none`: requires `reason` and `tracked_by` issue key. See [Setup and Workflow](./topic--setup-and-workflow.md).
- **Distilled Output** (`along test`, `along build`): When stdout is not a terminal (an agent or a pipe reads it), the output is distilled by `alongkit.distill`. A pass becomes `PASS: <cmd> completed successfully (code 0, <s>s)` plus the runner summary (`Ran N tests`, `OK`). A failure keeps the failure blocks: tracebacks, unittest `FAIL:` / `ERROR:` sections, pytest `E` lines, compiler `error:` lines, panics. Resolver chatter, deprecation notices, progress redraws and passing-test lines are dropped. The result is capped at 50 lines / 2 KB, with the runner summary always kept. The raw output is written to `.along/artifacts/lifecycle/<action>.log` (gitignored, overwritten per run). In a terminal the output streams as before.
  - `--raw` streams the full output, `--distill` forces distillation. Both flags are consumed by Along and not passed on; `--verbose` is left alone because pytest and cargo use it. `ALONG_OUTPUT=raw|distill` sets the mode for a whole session. `along dev` / `along debug` always stream.
- **Usage**:
  ```bash
  along test [args...]
  along test --raw -q
  ```

### `along dev`
Launches the local development server or watcher.
- **Engine Script**: `.along/scripts/dev.py`
- **Auto-Detection Fallback**: Detects `npm run dev`, `cargo run`, `dotnet run`, or `python main.py`.
- **Usage**:
  ```bash
  along dev [args...]
  ```

### `along dev-env`
Initializes local developer virtual environment (`scripts/alongkit/devenv.py`).
- Provisions `.venv` in the repository root using `uv` (with `venv` fallback) and installs `alongkit` in editable mode (`pip install -e .`).
- **Options**:
  - `--reinstall`: Forces removal and clean recreation of the existing `.venv` environment.
- **Usage**:
  ```bash
  along dev-env
  along dev-env --reinstall
  ```

### `along debug`
Executes project debugging or diagnostics profile.
- **Engine Script**: `.along/scripts/debug.py`
- **Usage**:
  ```bash
  along debug [args...]
  ```

---

## 3. Entity & Repository Management

Entity commands manage the durable in-repo memory stored inside `.along/` (issues, decisions, sessions, scratchpads, and isolated worktrees).

They work inside an Along installation only: the nearest folder (from the current directory upward) whose `.along/` holds Along state. A folder with only an `AGENTS.md` (a folder guide) or a stateless `.along/` is passed by, so a command run in a package folder writes to the installation above it. Outside any installation `issue`, `start`, `session`, `plan`, `decision`, `milestone`, `scratch`, `worktree`, `wrap` and `commit` exit `2` with "Along is not installed"; only `along init` creates an installation, and `along test|build|dev` there run the detected command without writing a hook.

### `along status`
Displays an instant terminal summary of repository health, active in-flight issues, and recent completed sessions, plus the test policy line (e.g. `tests: required (default)` or `tests: none - <reason> (<tracked_by>)`).
- **Usage**:
  ```bash
  along status
  ```

### `along config`
Inspects and configures operational execution defaults (`runtime`, `model`, `effort`, and per-role `roles.<role>.*`) across repository (`.along/config.yaml`) and host (`~/.along/config.yaml`) scopes (`scripts/alongkit/commands/config.py`), and migrates legacy host or repository config files. Security keys (`REPO_FORBIDDEN_SECURITY_KEYS`), `write_roots`, and `profile` are refused with exit code `2` (security policy lives under `service:` / `repos:` in `~/.along/config.yaml`; `autonomous` profile is environment-only).
- **Operational Precedence (low to high)**:
  1. `~/.along/config.yaml` (`defaults:` + `service:`, provenance `host-config`)
  2. Explicit override file via `--config` / `ALONG_SERVICE_CONFIG` (`host-override`)
  3. Repo `.along/config.yaml` (`repo:.along/config.yaml`; unmigrated legacy `along.json`, `along.yaml`, `along.yml`, `.along/config.json`, `.along/config.yml` are read in memory with a deprecation warning until migrated)
  4. Host `repos.<repo_key>` in `~/.along/config.yaml`, then override file (`host-repo`)
  5. Environment: `ALONG_PIPELINE_RUNTIME`, `ALONG_PIPELINE_MODEL`, `ALONG_PIPELINE_EFFORT` (`env`; `ALONG_RUNTIME` stays host-harness identity)
  6. Explicit CLI / UI / API run overrides (`cli`)
- **Subcommands**:
  - `show [--role <role>] [--json]`: Print resolved `runtime`, `model`, `effort`, binary path, per-field provenance, and all contributing sources; warns when multiple repo files set the same key.
  - `set [--scope repo|host] [--role <role>] [--runtime <name>] [--model <model>] [--effort <level>] [--json]`: Write `.along/config.yaml` (`--scope repo`, default, round-trip comment-preserving) or `~/.along/config.yaml` `defaults:` (`--scope host`, atomic round-trip write; preserves comments and never touches `service:` / `repos:`). Warns if the runtime binary is missing on `PATH` or if a higher-ranked source shadows the written key.
  - `unset [--scope repo|host] [--role <role>] [--runtime] [--model] [--effort] [--json]`: Remove the specified operational keys from the target scope.
  - `migrate [--scope host|repo|all] [--dry-run] [--json]`: Migrate legacy config files into `config.yaml` via the shared `alongkit.yamlcfg` engine. Default `--scope host` converts `~/.along/config.json` into `~/.along/config.yaml` (backing up under `~/.along/.migration-backup/<UTC>/config.json`, extracting literal secrets into `~/.along/.env`, and rewriting leftover `${env:...}` / `api_key_env` refs). `--scope repo` converts legacy `.along/config.json`, `.along/config.yml`, `along.yaml`, `along.yml`, and `along.json` into tracked `.along/config.yaml` (no in-repo backup; git history is the backup; literal secrets move to git-ignored `.along/.env`; forbidden host-only keys are stripped with warnings). `--scope all` runs both.
- **Usage**:
  ```bash
  along config show
  along config show --json
  along config set --runtime claude-code
  along config set --scope host --runtime codex --effort high
  along config set --role implementer --runtime opencode --model deepseek-chat
  along config unset --model
  along config migrate
  ```

### `along inference`
Inspects, ensures, and exports launch environments for host local inference endpoints configured under `inference:` in `~/.along/config.yaml` (`scripts/alongkit/commands/inference.py`). Secret key values resolved from `api_key` Compose references (for example `"${LLAMA_LOCAL_API_KEY}"`) are never printed or returned in JSON payloads.
- **Subcommands**:
  - `show [<name>] [--health] [--json]`: Display configured endpoints, `default` marker, `health_check`, `source`, and redacted `api_key` reference with status (`set` / `unset` / `none`). Health is probed only when `--health` is passed and `health_check` is `true` (otherwise prints `skipped (health_check: false)`).
  - `ensure [<name>] [--json]`: When `health_check` is `false`, returns the endpoint immediately without probing. Otherwise checks `health_path`; if unhealthy, executes the endpoint's `ensure` argv command, applies any single-line JSON descriptor overrides on stdout, and polls until healthy. Exits `0` on readiness, `1` if ensure/health fails, `2` if unconfigured or unknown endpoint.
  - `env --runtime <claude|codex|opencode|pi|dsh> [<name>] [--format json|sh|ps1] [--no-ensure]`: Ensure endpoint readiness (unless `--no-ensure`) and emit environment overrides, `secret_refs` (never secret values), CLI `args`, and resolved `model`. For `pi`, writes non-secret `models.json` and the Along gate extension into `<ALONG_HOME>/inference/pi/<endpoint>/`. For `dsh`, writes non-secret `along-patch.yml` into `<ALONG_HOME>/inference/dsh/<endpoint>/` and emits `--patch <path>` in `args`. Exits `2` for refused runtimes (`antigravity`, `generic`, others) or when the endpoint lacks the runtime's wire API.
  - `launch <runtime> [<endpoint>] [--dry-run] [-m|--model <id>] [-b|--binary <path>] [-- <extra args>]`: Resolve and `ensure` `<endpoint>` (or `inference.default` when omitted; skipped on `--dry-run`), scrub `ROUTING_SCRUB_VARS` plus parent-session and host-agent variables (`inference.scrub_host_agent_env()`), inject `Launch.secret_env` only into the spawned child process environment, and launch the harness interactively in `cwd` with stdio passthrough (`proc.run_passthrough`). Extra arguments after `--` are appended last.
    - Verified interactive argv: `claude` (`[binary]` + optional `--model`), `codex` (`[binary, "-m", <model>, *Launch.args, "--dangerously-bypass-hook-trust"]` in an isolated temp `CODEX_HOME`, refused with exit `2` if interactive `codex --help` lacks `--dangerously-bypass-hook-trust`), `opencode` (`[binary, "--standalone"]` reading `OPENCODE_CONFIG_CONTENT`; v2.4.2 rejects `-m`/`--model` at top level, so `--model` updates the child-env JSON copy), `pi` (`[binary, "--provider", "along-local", "--model", <model>]` in an isolated temp `PI_CODING_AGENT_DIR`), `dsh` (`[binary, "--profile", "web", "--patch", "<temp>/along-patch.yml"]`; 0.2.2-rc.5 requires `--profile`, rejects `--model`, ships no `tui` profile, and ignores `DEEPSEEK_BASE_URL`/`DEEPSEEK_MODEL` on its default Messages transport, so `--model` updates both `DEEPSEEK_MODEL` and `along-patch.yml`).
    - `--dry-run` skips `ensure`, temp-home creation, and process launch, printing redacted JSON `{runtime, endpoint, cwd, command, env, scrubbed, runtime_home}` passed through `scrub_literal_secrets()`.
    - Exit codes: child exit code (`0` on success), `1` if endpoint ensure/health fails or runtime binary is missing (`127` if spawn fails), `2` on config/unsupported/wire-API/hook-trust refusal or bad arguments, `130` on interrupt (after temp-home cleanup).
- **Usage**:
  ```bash
  along inference show
  along inference show --health --json
  along inference ensure --json
  along inference env --runtime claude --format ps1 --no-ensure
  along inference env --runtime codex --format json --no-ensure
  along inference launch claude
  along inference launch codex --dry-run
  along inference launch opencode --model local-m -- --print-logs
  ```

<!-- along:routing-rule:start -->
### Routing rule (normative)

Applies only to harness processes Along starts (`along run`, orchestrator stages, daemon and pipelines, `along inference launch`). A harness the operator opens under their own login is not affected; Along only installs hooks and gates there.

Selection order: stage `inference:` or `--inference <name>` -> `inference.default` -> exit `2` (no login fallback). Endpoint names under `inference.endpoints` are free-form.

1. Along reads the selected endpoint from `~/.along/config.yaml`, adapts it to the harness, and launches the harness through it.
2. The endpoint may be local (llama.cpp) or cloud (for example DeepSeek, any OpenAI-compatible service).
3. A harness never uses its own login or subscription as inference source: no `~/.codex/auth.json`, no Google or ChatGPT account login, no OAuth. Host variables that carry such authentication are removed from the child environment.
4. Same rule on Windows and Linux, in tests, in the ACP probe, in WebDev and in orchestration.
5. Exception: `agy` (Antigravity) is not routable through the Along config here. Its runs use the maintainer's subscription on Windows only and are labelled as such. It is out of scope.
<!-- along:routing-rule:end -->

### `along doctor`
Validates repository compliance with the Along protocol. Audits `.along/` directory layout, `.gitattributes` merge drivers, and ADR header formatting.
- **Host configuration section**: validates `~/.along/config.yaml` against `config/along-host-config.schema.json` (triggering lazy migration if only `config.json` is present), fails on YAML syntax errors, schema violations, or literal secrets (printing key paths only, never values), and warns on stale `config.json` alongside `config.yaml`, leftover `service.yaml|yml|json`, unknown top-level keys, or unmapped `legacy:` keys.
- **Repository configuration section**: validates `.along/config.yaml` against `config/along-repo-config.schema.json`, fails on forbidden host-only security keys (`REPO_FORBIDDEN_SECURITY_KEYS`, `write_roots`, `profile: autonomous`), literal secrets, schema errors, or tracked/unignored `.along/.env`, and warns on unmigrated or stale legacy repo config files, unmapped `legacy:` keys, or `${VAR}` references defined only in root `<repo>/.env` (Along no longer reads root `.env`). Passing `--fix` runs `along config migrate --scope repo` inside an Along-initialized repository; plain `along doctor` never writes.
- **Runtime section**: names the runtime (`claude-code`, `cowork`, `antigravity`, `codex`, `cursor`, `dsh`, `opencode`, ...), the gate enforcement level (`mechanical` only when Along hooks are registered for that runtime, otherwise `advisory`), hook script path validation (failing with `[FAIL]` and exit code 1 when any project or global hook entry or DSH `configPath` points to a missing script, or when a consumer repo references relative `scripts/along_hook.py`), a live probe of every registered hook (one forbidden write in a throwaway repository, sent from a subfolder; `[FAIL]` and exit code 1 when the gates do not deny it), installed hook manifest coverage audits and explicit runtime narrowings (such as `RUNTIME_HOOK_NARROWINGS['cursor']`), the Python floor (3.11), a stale `.git/index.lock`, and a cross-OS or VM-mounted repository (worktrees unsafe). See the capability matrix in [Runtime Lifecycle Hooks & Mechanical Gates](./topic--runtime-hooks-and-gates.md).
- **Execution runtime section**: reports the resolved execution `runtime`, `model`, `effort` with provenance and CLI binary availability; emits `[WARN]` with an `along config set` hint when unset or when the binary is missing on `PATH` (read-only repos remain green with exit code `0`).
- **Vision & root notes**: warns about a root `VISION.md` next to `.along/`, an unresolved `along:imported-vision needs-restructure` section in `.along/VISION.md`, and root notes (`ROADMAP.md`, `ARCHITECTURE.md`, `SPEC.md`, `TODO.md`, `DESIGN.md`) that the agent must route into the Knowledge Base.
- **Tracked diagnostics**: warns when files under any `.along/diagnostics/` are still tracked in git (committed before the directory ignored itself) and names `along migrate --apply` (or `git rm --cached`) as the fix.
- **Nested installs**: warns about nested `.along/` contexts that sit in no nested git repository (possibly created per manifest folder by older versions) and lists them. It changes nothing: consolidating them into the root is a manual per-repository task. A deliberate nested context is silenced with `subproject: { intentional: true }` in its `.along/config.yaml`. See ADR `subproject-boundary-is-git-or-explicit-init`.
- **Sessions**: warns about orphan blackboards (no session bound, issue closed or missing; fix with `along session gc` or `along scratch purge <slug>`), session bindings older than 72 h or without a blackboard (`along session gc`), and issues in progress with no session bound. See [Parallel Sessions](./topic--parallel-sessions.md).
- **Verification & gates**: prints the test policy line (`Verify: tests: ...`, see `along test`; `tests: none` is a warning, an invalid policy such as a missing `reason` / `tracked_by` an error), active gate strictness profile (`strict`, `standard`, `light`), warns about gates shadowed by repository config and names the most-bypassed gates (see `along gates stats`).
- **Git subprocess budget**: `handle_doctor_command()` (`scripts/alongkit/commands/doctor.py`) wraps execution in `proc.git_budget(timeout=_doctor_git_timeout())` backed by `GitBudget` (`scripts/alongkit/proc.py`). Each git subprocess defaults to `5.0s` (`DOCTOR_GIT_TIMEOUT`, overridable via `ALONG_DOCTOR_GIT_TIMEOUT`, clamped to `[0.1, 60.0]` seconds). On timeout, `proc.run_capture()` kills the process, waits up to `2.0s` in `communicate()`, falls back to `kill_process_tree(..., grace=0.5)`, and returns code `124`. After `max_timeouts = 3` timeouts, the circuit breaker skips subsequent git calls. `_doctor_git_budget_report()` emits `--- Git subprocesses ---` with `[WARN]` entries for timeouts, dubious ownership (`git config --global --add safe.directory`), and skipped calls.
- **Options**:
  - `entities`, `--entities`: Performs deep validation of the entity DAG graph, verifying parent/child relationships, `blocked_by` dependencies, and detecting circular references. References resolve against the current `.along/`, every enclosing `.along/` up to the outermost context below home (crossing nested git / submodule boundaries), every nested subproject `.along/` below it, and every sibling `.along/` of the same git repository (nested git repositories and dependency/build dirs are not entered). Schema findings on archived issues (`.along/ISSUES/done/`) are warnings.
  - `entities --fix`, `--entities --fix`: Removes `milestone` fields of issues and session logs that resolve to no milestone, lists the changed files, then validates.
  - `issues`, `--issues`: Validates issue entity quality across `.along/ISSUES/`, detecting boilerplate placeholders, unfilled scaffold stubs, and incomplete criteria.
  - `docs`, `--docs`: Validates documentation quality across `docs/` and detects abandoned zombie stubs and protocol leaks (below).
- **Protocol leak** (full run and `--docs`): warns `[WARN: protocol-leak]` for every legacy `docs/topic--along-protocol.md` in the repository or its subprojects, saying whether it carries the Along managed marker, and for every `docs/INDEX.md`, `llms.txt` or `llms-full.txt` that links to it or inlines it (a prose mention of the slug is not counted). The fix line is `along update` (prunes the managed file) then `along kb-sync` (recompiles the indexes); a file without the marker is reported for review by hand and never suggested for deletion. A clean repository prints `[OK]`.
- **Usage**:
  ```bash
  along doctor
  along doctor --entities
  along doctor --issues
  along doctor --docs
  along doctor --entities --fix
  ```

### `along issue`
Manages atomic issue files in `.along/ISSUES/` and recompiles the active board projection (`.along/ISSUES.md`).
- **Subcommands**:
  - `along issue create <type> <slug> --title "Title" [options...]`: Creates a new issue file. Valid types: `feat`, `bug`, `debt`, `task`, `docs`, `spike`. A `spike` is scaffolded with an `## Outcome` section, filled before it is closed as `done`. A risk or blocker is an ordinary issue (usually `debt`) tagged `risk` with a `## Mitigation` section.
    - Options: `--priority {high,medium,low,critical}`, `--tags "t1,t2"`, `--agent <name>`, `--milestone <name>`, `--verify-tests {required,affected,scoped,none}`, `--verify-scope <name>`, `--verify-reason "<text>"`, `--verify-tracked-by <key>`, `--verify-checks <c1,c2>`.
  - `along issue update <slug> [options...]` (alias: `along issue edit`): Updates frontmatter metadata of an existing issue, preserving YAML comments and ordering.
    - Options:
      - `--milestone <name>`, `-m <name>`: Assigns or reassigns issue to a milestone. Supports fuzzy matching (exact slug, version prefix such as `v4.0` or `4.0`, or unambiguous substring). Use `"none"`, `"null"`, or `""` to unassign. Automatically triggers bidirectional milestone synchronization.
      - `--priority <p>`, `-p <p>`: Updates priority (`critical`, `high`, `medium`, `low`).
      - `--status <s>`, `-s <s>`: Updates status (`open`, `in-progress`, `blocked`, `done`, `superseded`, `cancelled`, `duplicate`).
      - `--tags <t1,t2>`: Replaces tags with a comma-separated list.
      - `--title <title>`, `-t <title>`: Updates the issue title in frontmatter.
      - `--verify-tests {required,affected,scoped,none}`, `--verify-scope <name>`, `--verify-reason "<text>"`, `--verify-tracked-by <key>`, `--verify-checks <c1,c2>`, `--verify-clear`: Updates or clears the issue verify policy block.
      - `--read-root <path>` (repeatable; alias `--allow-root`), `--write-scope <path>` (repeatable): Appends deduplicated paths to the issue's `read_roots` / `write_scope` frontmatter for `[gate: workspace-containment]`.
      - `--clear-read-roots`, `--clear-write-scope`: Clears `read_roots` (and legacy `allowed_roots`) or `write_scope` from issue frontmatter.
    - Side-effects: Automatically recompiles `.along/ISSUES.md` board projection and synchronizes affected milestones.
  - `along issue show <slug> [--json]` (alias: `along issue get`): Displays detailed summary of an issue, including frontmatter metadata, priority, status, milestone, body excerpt, `verify` (frontmatter block) and `verify_effective` (effective policy description).
    - Options: `--json` outputs structured JSON payload.
  - `along issue done <slug> --status superseded|duplicate|cancelled [options...]`: Closes the issue without delivery, records `completed: YYYY-MM-DD`, and moves the file and its folder into `.along/ISSUES/done/YYYY/MM/` (the month of `completed`; links inside are rebased). `--status` is mandatory. `done` is a delivery and is refused (exit 2) with the exact `along wrap <slug> --summary "..." (--decisions <ADR...> | --no-decisions)` command: wrap records the summary, the decisions answer and the commit, and needs a recorded, approved plan [debt--unify-lifecycle-decisions]. Work done under another ticket closes as `--status superseded --superseded-by <key>`, a duplicate as `--status duplicate --duplicate-of <key>`, dropped work as `--status cancelled`. In the same transaction the issue's blackboard (if any) is archived into today's session log `.along/SESSIONS/<YYYY>/<date>--<slug>.md`; the blackboard is purged after the commit. See [Session Lifecycle](./topic--session-lifecycle.md).
    - Options: `--status {superseded,cancelled,duplicate}`, `--superseded-by <slug>`, `--duplicate-of <slug>`, `--force-reason "..."`.
    - Closing as `superseded` refuses while the blackboard holds gate denials that are open or acknowledged without a user reply since (see `along gates denials`); `--force-reason` passes under the bypass rules (the refusal first, then the user's reply) and is recorded. `cancelled` / `duplicate` are not held. [feat--anti-silent-fallback-gate]
  - `along issue reopen <slug>`: Moves a closed issue (and its folder) from the archive `.along/ISSUES/done/` (month folder or legacy flat entry) back to `.along/ISSUES/`, sets `status: open`, removes `completed` / `superseded_by` / `duplicate_of`, rebases the relative links inside it and recompiles `.along/ISSUES.md` (one transaction). Session logs that list it as completed stay as they are. Resume with `along start <slug>`.
  - `along issue sync`: Recompiles `.along/ISSUES.md` deterministically from atomic files in `.along/ISSUES/` and the archive `.along/ISSUES/done/` (read through the index cache `.along/.cache/issues-index.json`), then runs the entity reference integrity gate (`validate_entities`): dangling references or schema / enum violations that are absent at `HEAD` exit `1` in `enforce` mode and only warn in `shadow` mode; problems already present at `HEAD` are printed as a warning and never fail it. A `parent` found in an enclosing context is printed as `<key>: parent <parent> (found in <ctx>)`. `## Backlog` lists the 30 most recently updated open issues (`BACKLOG_BOARD_LIMIT`); older ones are counted in a pointer comment, see `along issue list --compact`.
  - `along issue list`: Lists all active in-progress and open issues in the terminal.
  - `along issue rename <old-key> <new-key>`: Renames an issue (type and/or slug; a bare slug keeps the type). Rewrites the file name and `slug`/`type`, then every inbound reference in the nearest `.along/`: `related`, `blocked_by`, `parent`, `superseded_by`, `duplicate_of` in issues and ADRs, milestone `target_issues`, and session `issues_advanced` / `issues_completed`.
  - `along issue cancel <slug>`: Same as `along issue done <slug> --status cancelled`.
  - `along issue delete <slug>`: Removes an issue created by mistake: strips it from `related` / `blocked_by` lists and milestone `target_issues`, deletes the file and recompiles milestones and the board. Refused when a session log, a `parent` / `superseded_by` / `duplicate_of` reference or a commit message names it; cancel or supersede such an issue instead.
  - `along issue supersede <old-key> --by <new-key>`: Closes the old issue as `superseded` with `superseded_by: <new-key>` and moves it to `done/` (the file is kept, so session history stays valid). Dependency fields of other entities (`related`, `blocked_by`, `parent`, ...) are rewritten to the successor; session logs are left as they are.
  - `along issue create ... --milestone <m>` and `along issue update --milestone <m>` keep the milestone `target_issues` in sync (added on assignment, removed from the previous milestone on reassignment).
- **Usage**:
  ```bash
  along issue create feat token-refresh --title "Add OAuth token refresh" --priority high
  along issue update token-refresh --priority critical --tags "auth,security" --milestone v4.0.0
  along issue show token-refresh
  along issue list
  along issue done token-refresh --status superseded --superseded-by feat--session-auth-rework
  along issue rename feat--token-refresh feat--oauth-token-refresh
  along issue supersede feat--oauth-token-refresh --by feat--session-auth-rework
  along issue sync
  ```

### `along start`
Atomically marks an issue as `in-progress`, updates `updated: YYYY-MM-DD`, recompiles the active board projection (`.along/ISSUES.md`), initializes the session blackboard (`.along/.session/<slug>/`) and binds this agent session to the issue (`.along/.session/bindings/<runtime>--<session_id>.json`). Starting is refused if the issue is already closed in `done/` (reopen first with `along issue reopen <slug>`) or if the issue file contains unfilled scaffold placeholders or lacks concrete acceptance criteria.
- **Unsettled denials**: after binding, prints the issue's gate denials that are not settled (`<n> unsettled gate denial(s) on this issue (they block wrap)`, then id, gate, target, recording session, age, `active` or `inherited`) with the `along gates ack` / `along gates approve` wording; denials whose file target is gone are settled first. [feat--gate-denial-lifecycle]
- **Clean Start Guard**: Hard-blocks starting when uncommitted changes from previously wrapped issues remain in the working tree (advising `along commit -i <slug>` or `along session close`), or when other in-progress issues have uncommitted changes (suggesting `along start <slug> --worktree` to avoid dirtying the shared checkout). Override with `--allow-dirty`. A wrapped issue's leftovers are the ones `along session list` reports (`closeout.done_leftovers`): a path committed at or after the issue's closing commit is later work and does not block [bug--start-stale-done-leftovers].
- **Options**:
  - `--profile <strict|standard|light>`: Sets the gate strictness profile for this session.
  - `--allow-dirty`: Bypasses the Clean Start Guard to proceed despite uncommitted working tree changes.
  - `--approved`: Mark the plan approved at once (scripted and runner use only). Held to the same check as `along plan approve`: refused when the plan changed after the user's last message.
  - A plan approved ahead (ticket `plan_status: approved` with an approval logged by `along plan approve` on this machine) is used as is: the session starts in `execution` with "Using the approved plan in .along/ISSUES/<key>/plan.md" and no further approval. `approved` without a logged approval here (approved elsewhere, or written by hand) leaves the session in `planning` with a note to show the plan and ask; `needs-rework` does the same.
  - `--worktree`: Enforces git worktree workspace isolation. Verifies environment readiness, provisions an isolated worktree at `.along/worktrees/<slug>` on branch `along/<slug>`, links heavy dependencies (`node_modules`, `.venv`) via NTFS junctions on Windows or symlinks on POSIX, copies untracked configuration (`.env*`), and points agent execution to the worktree path. The worktree is cut from HEAD, so the ticket and its folder are copied in where they are not committed (including the `status: in-progress` edit start just made; commit them with the work); if the issue still does not resolve in the worktree, start refuses and says how to fix it. The output names the worktree branch: commits for the issue are accepted on `along/<slug>` and on the branch start ran on (merge and wrap), refused on any other ([bug--worktree-start-remove-gaps]).
  - `--read-root <path>` (repeatable; alias `--allow-root`): Adds `path` to the issue's `read_roots` frontmatter: extra read-only roots for `[gate: workspace-containment]` (for example a sibling contracts repository).
  - `--write-scope <path>` (repeatable): Adds `path` to the issue's `write_scope` frontmatter: once set, workspace writes are limited to these subfolders plus `.along/`.
- **Usage**:
  ```bash
  along start token-refresh
  along start token-refresh --worktree
  along start token-refresh --profile light
  along start token-refresh --allow-root ../contracts --write-scope packages/auth
  along start token-refresh --allow-dirty
  ```

### `along milestone`
Tracks progress across high-level milestones and sprints in `.along/MILESTONES/`. Provides bidirectional synchronization with issues and dynamic progress tracking.
- **Subcommands**:
  - `along milestone sync [<slug>]`: Scans all active and completed issues in `.along/ISSUES/`, discovers issues declaring `milestone: <slug>`, dynamically updates `target_issues: [...]` in milestone frontmatter, recalculates `progress_pct = round(100 * done_count / total)`, and automatically transitions status to `completed` when all target issues are closed. An explicit `target_issues` entry stays as long as its issue exists and names no other milestone. If `<slug>` is omitted, synchronizes all milestones in `.along/MILESTONES/` except `completed` ones, which change only when named.
  - `along milestone list [--status <status>] [--json]`: Lists all milestones with progress statistics, completion percentages, and target issue counts.
    - Options: `--status` filters by status (`open`, `in-progress`, `completed`), `--json` outputs machine-readable JSON array.
  - `along milestone show <slug> [--json]`: Displays detailed milestone status, due date, progress percentage, and checklist of all target issues with individual completion states. Supports fuzzy query resolution (exact slug, version prefix such as `4.0`, or substring).
    - Options: `--json` emits structured JSON payload.
  - `along milestone create <slug> --title "Title" [--due YYYY-MM-DD]`: Creates `.along/MILESTONES/<slug>.md` with standard front-matter (`status: open`, empty `target_issues`, `progress_pct: 0`). Refuses to overwrite an existing file and rejects a slug whose version collides with an existing milestone.
- **Usage**:
  ```bash
  along milestone create v5.5.0-priority-aware-planning --title "v5.5.0: Priority-Aware Planning" --due 2027-09-30
  along milestone sync
  along milestone list --status in-progress
  along milestone show v4.0.0-runtime-gates-and-worktree-isolation
  along milestone show 4.0
  ```

### `along session`
Manages session logs in `.along/SESSIONS/` and records engineering provenance.
- **Subcommands**:
  - `along session create <slug> --summary "Summary" [options...]`: Initializes a new session log.
    - Options: `--issues "slug1,slug2"`, `--decisions "ADR-slug"`, `--agent <name>`, `--milestone <name>`, `--commit <sha>`.
    - Front-matter is emitted through `ruamel.yaml`; `branch` and `commit` come from git (omitted outside a repository). Named issues are filed by their status: closed ones under `issues_completed`, the rest under `issues_advanced` (canonical keys); `## Work Completed` lists each with its title and status. The body records test evidence when a passing `along test` run was recorded for the current working tree (in this context or an enclosing one) or the runtime hooks recorded a run after the last edit. The `HISTORY.md` line is written through the same one-line-per-slug writer as `along wrap`.
  - `along session wrap <slug> [options...]`: Same as `along wrap` (see below), including the required `--decisions` / `--no-decisions` answer.
    - Options: `--status {done,superseded,cancelled,duplicate}`, `--summary "Summary"`, `--decisions "ADR-a,ADR-b"` or `--no-decisions`, `--force-reason "..."`, `--dry-run`, `-n`.
  - Short flags: `-s` is `--status` wherever a session command defines it (`session wrap`); `-m` is `--milestone` on `session create` and `--summary` on `session wrap`. `--summary` has no short form on `session create` (`-s` there is rejected as an unrecognized argument since v5.0.0).
  - `along session bindings`: Lists agent-session bindings (session key, issue, approval, last update).
  - `along session gc [--dry-run]`: Removes bindings older than 72 hours or pointing at a purged blackboard. Also archives (into the session log) and removes unbound blackboards whose issue is already closed; blackboards of missing issues are only reported.
  - `along session list [--json]`: Readiness of every issue in progress, every bound issue and every blackboard: sessions and their last event, attributed files (exclusive / shared with which issues, still uncommitted), last edit vs last test run, acceptance criteria ticked / total, plan recorded, verdict `ready` / `blocked` with reasons; for the repository: uncommitted changes grouped by wrapped issue, truly unattributed and staged paths, a merge / rebase in progress, conflict markers.
  - `along session close <slug>... | --ready [--dry-run] [--push]`: Closes out finished work in one step. Needs the user's approval recorded with `along plan approve --closeout` in this session. Refuses during a merge / rebase / cherry-pick, with conflicts or with staged files. Plans the commits first, runs the tests once (nothing is touched when they fail), wraps each issue, then commits by attribution: one commit per issue (its files, issue move, session log), one combined commit per set of issues sharing files (all refs), the projections last. Files also attributed to an issue not closed now are held back; unattributed changes are never committed. Also supports already wrapped done issues (`along session close <done-slug>`), reading attributed files from their session log (`files:` front matter, or the legacy `### Attributed Files` table) and committing them without re-wrapping. `--push` pushes once at the end. Idempotent: a re-run (`along session close`) resumes from `.along/.session/.closeout.json`. Issues that are not ready are listed and left untouched.
  - `along session scope add <ctx>:<key> | <path>`: Adds a subproject issue ref (`<ctx>:<type>--<slug>`, relative to `binding_root`) or workspace path to this session's binding scope (requires a session id; exits `2` without one or on invalid/missing/closed refs or paths outside the workspace). For an open issue ref, marks the issue `in-progress` and syncs that context's board without rebinding the session; the bound issue's approved plan continues to govern edits. Recorded in the bound issue's execution trace. Unlike issue `write_scope`, session scope survives switching the active issue with `along start`.
  - `along session scope remove <entry>`: Removes an issue ref or path from this session's binding scope (normalized the same way as `add`) and records the change in the bound issue's trace.
  - `along session scope show`: Prints `bound: <ctx>:<slug>` (or `bound: -`) and one status line per scope entry (`issue <ref> in-progress|closed|missing|<status>` or `path <p> exists|missing`).
  - `along session scope clear`: Clears all entries from this session's binding scope and drops the binding file if nothing else remains in it.
- **Usage**:
  ```bash
  along session list
  along session scope add webapp/templates/app:feat--tpl
  along session scope add webapp/docs
  along session scope show
  along session scope remove webapp/docs
  along session scope clear
  along plan approve --closeout --ready
  along session close --ready --push
  along session create token-refresh --summary "Implementing OAuth token refresh logic"
  along session wrap token-refresh --status done --no-decisions --summary "Completed implementation and hermetic tests"
  along session gc --dry-run
  ```

### `along history`
Appends typed entries to `.along/HISTORY.md` and regenerates the managed `ALONG-HISTORY` journal block in `CHANGELOG.md`.
- **Subcommands**:
  - `along history append <slug> [summary...] [--type <type>] [--agent <name>]`: Append or update a typed entry in `.along/HISTORY.md`. Rejects a missing/unknown `--type` or an unknown issue with exit code `2`. Legacy untyped lines are never rewritten; appending to a slug with only a legacy line appends a new typed line.
  - `along history changelog [--check]`: Regenerate the `ALONG-HISTORY` block in `CHANGELOG.md` from typed `HISTORY.md` lines grouped by milestone and type, preserving text outside the markers byte for byte. `--check` exits `1` if stale and writes nothing.
- **Line format**:
  ```text
  <YYYY-MM-DD> - <slug> - <type> - <issue-key> - <runtime> - <summary> - <link>
  ```
  - `type`: `feat | fix | debt | docs | protocol | gate | migration | release | task` (default from issue type: `feat->feat`, `bug->fix`, `debt->debt`, `docs->docs`, `task->task`, `spike->task`).
  - `issue-key`: canonical key (`<issue-type>--<slug>`) of an existing issue.
- **Usage**:
  ```bash
  along history append token-refresh "Implemented OAuth refresh" --type feat
  along history changelog --check
  along history changelog
  ```

### `along plan`
Draft, inspect, and approve plans for this agent session ([gate: require-plan-approval]); resolves issues across root and nested subprojects.
- **Subcommands**:
  - `along plan draft [<slug>] [--plan-file <path>]`: Scaffolds or validates `.along/ISSUES/<key>/plan.md` directly (or imports `--plan-file <path>`) and sets `plan_status: needs-approval`. Drafts belong directly in `.along/ISSUES/<key>/plan.md` (never in temp or scratch directories).
  - `along plan approve [<slug>] [--plan-file <path>]`: Records the user's approval of `.along/ISSUES/<key>/plan.md` in place (run only after the user's explicit yes; in Claude Code accepting a plan via `ExitPlanMode` records it automatically, plan text included). `--plan-file` optionally imports an external plan file; blackboards without an issue keep `.along/.session/<slug>/plan.md`. Approval is refused (exit 2) while `plan.md` is missing or still the scaffold, and sets `plan_status: approved` plus an approval event in `.along/.session/plan-approvals.jsonl`. **Before `along start`** (no blackboard yet) it approves ahead from `.along/ISSUES/<key>/plan.md` (or `--plan-file` / `ExitPlanMode`): the issue is not started and no blackboard is created; the next `along start <slug>` runs the plan without asking again. Where the runtime records user messages (Claude Code `UserPromptSubmit` hook), approval is also refused when the plan file changed after the user's last message ("plan changed after the user's last message; show it and wait for a reply"); with no recorded message it passes as `approved_via: cli-unverified`. The binding records `approved_via` (`exit-plan-mode` | `cli` | `cli-unverified`), `approved_at` and `plan_sha256`.
  - `along plan approve --from <dir> [--dry-run]`: Batch-approves candidate plan files in `<dir>` into matching root or subproject issues.
  - `along plan revise <slug> --plan-file <path> --reason "..."`: Appends a correction made during the work as the plan's next revision, with a `Reason:` line. The status stays as it is; corrections within the ticket's requirements need no new approval.
  - `along plan rework <slug> --reason "..."`: The plan cannot be followed within the ticket: sets `plan_status: needs-rework`, appends a `## Rework requested` note to the plan, logs it, and returns a started session to `planning` unapproved. Then stop and ask the user.
  - `along plan approve --closeout <slug>... | --closeout --ready`: Records the user's approval to close these issues out (`--ready`: every issue `along session list` shows ready) in this session's binding; works from a fresh session. `along session close` of those issues passes with it; the closeout consumes it; it lapses after 72 h. Run it only after the user's explicit yes.
  - `along plan status [<slug>]`: Prints the session key, the resolved issue (`binding`, `single`, `ambiguous`, `elsewhere`, `none`), phase, approval flag, and issue plan state/path (`.along/ISSUES/<key>/plan.md`).
- **Usage**:
  ```bash
  along plan draft token-refresh
  along plan status
  along plan approve token-refresh
  ```

### `along decision`
Manages Architectural Decision Records (ADRs) and architectural constraints.
- **Subcommands**:
  - `along decision create <slug> --title "Title" --context "Why" --decision "What" --consequences "Tradeoffs"`: Creates a decentralized ADR in `.along/DECISIONS/ADR-YYYY-MM-DD--<slug>.md` and mirrors to `docs/decisions/`.
  - `along decision sync`: Recompiles the lean projection board `.along/DECISIONS.md` and active architectural constraints in `.along/CONSTRAINTS.md`.
- **Usage**:
  ```bash
  along decision create jwt-auth --title "Adopt JWT for API Auth" --context "Need stateless tokens" --decision "Use RS256 JWTs" --consequences "Key rotation required"
  along decision sync
  ```

### `along scratch`
Manages ephemeral multi-agent session blackboard memory (`.along/.session/<slug>/`) used by `along-team`.
- **Subcommands**:
  - `along scratch init <slug> [--title "Title"] [--steps N] [--restart] [--mode direct]`: Initializes session scratchpad directory, `state.json`, and `plan.md`. The blackboard is `role-based` (held to the along-team step loop by `[gate: team-step-active]` and `[gate: team-reviews-before-stop]`) unless `--mode direct` is given.
  - `along scratch state <slug> [--json]`: Displays current step progress, status, and retry counters.
  - `along scratch patch <slug> <json-delta> [--file <path>] [--show]`: Atomically updates structured working memory in `blackboard.json` using the deterministic merge operator ($\Sigma_{t+1} = \Sigma_t \oplus \Delta \Sigma_t$) with null-deletion semantics (passing `null` deletes the key). Supports `active_hypotheses`, `discovered_symbols`, `touched_files` (deduplicated), `open_defects`, and `custom` nested dicts.
  - `along scratch phase <slug> <inquiry|planning|execution> [--approve]`: Sets the session phase; `--approve` also marks the plan as approved.
  - `along scratch approve <slug>` (alias: `plan-approve`): Grants plan approval and moves the session to the `execution` phase. Refused while `.along/ISSUES/<key>/plan.md` (or unbound `plan.md`) is missing or still the scaffold.
  - `along scratch update <slug> [--step N] [--step-status {pending,in-progress,passed,failed}] [--inc-retry] [--status {in-progress,completed,failed}]`: Updates execution state.
  - `along scratch fallback <slug> --reason "..."`: Switches the blackboard to single-agent (`direct`) execution and records the reason in `execution_trace.md`. A bypass: where user messages are recorded, a team-step gate must have failed in this session and the user must have replied after that failure.
  - `approve`, `phase --approve` and `update --approve` follow the `along plan approve` check (refused when the plan changed after the user's last message).
  - `along scratch purge <slug> [--force --reason "..."]`: Archives the blackboard into today's session log of the issue, then deletes it and the bindings to it (direct blackboards included). Refuses (exit 2) while a role-based blackboard has steps that are not `passed` or passed steps without `reviews/step-N.md`, unless forced with a reason; the reason is written into the record and the trace. `--force` is a bypass held to the same rules as `fallback`.
- **Usage**:
  ```bash
  along scratch init token-refresh --title "Token Refresh Step Loop" --steps 4
  along scratch state token-refresh
  along scratch patch token-refresh '{"active_hypotheses": {"H1": "valid"}}' --show
  along scratch update token-refresh --step 1 --step-status in-progress
  along scratch update token-refresh --step 1 --step-status passed
  along scratch fallback token-refresh --reason "single file change, no parallel roles"
  along scratch purge token-refresh
  ```

### `along worktree`
Manages runtime Git worktree workspace isolation for parallel or multi-agent execution, enforcing the 3-part Environment Readiness Contract.
- **Subcommands**:
  - `along worktree create <slug> [--branch <name>] [--base-ref <ref>]`: Provisions an isolated worktree at `.along/worktrees/<slug>`, links heavy dependencies (`node_modules`, `.venv`) via NTFS directory junctions on Windows (`mklink /J`) or symlinks on POSIX, copies untracked `.env*` files, and shares the session blackboard.
  - `along worktree remove <slug> [--force] [--keep-branch]`: Safely unlinks dependency junctions (`os.rmdir`) without touching parent files, resets CWD, and prunes the worktree with an exponential backoff loop for Windows file handle lock resilience. Without `--force` it refuses when the worktree has uncommitted changes outside compiled projections (`ISSUES.md`, `HISTORY.md`, `DECISIONS.md`, `CONSTRAINTS.md`, compiled indexes) and Along runtime files, and lists them (dependency links that Along made do not count); `--force` discards them. It always runs `git worktree prune`, so no registration is left behind. The branch `along/<slug>` is deleted once merged (`git branch -d`); an unmerged branch is kept with a warning (deleted with `--force`); `--keep-branch` keeps it ([bug--worktree-start-remove-gaps]).
  - `along worktree merge <slug> [--squash|--ff]`: Merges changes from the worktree branch into the primary working branch. Default is squash-staging (`--squash` is kept as a no-op alias), leaving changes staged without committing so they go through `/along-commit` before `along wrap`. Pass `--ff` for a fast-forward merge; `--ff` and `--squash` are mutually exclusive.
  - `along worktree list [--json]`: Lists active worktrees, branches, and linked dependencies.
  - `along worktree status [--json]`: Displays environment readiness and filesystem capability matrix.
  - `along worktree gc`: Prunes orphaned worktrees and purges deferred trash directories (`.along/worktrees/.trash_*`).
- **Merge-to-wrap sequence (run from the primary repository)**:
  1. `along worktree merge <slug>` (squash-stages `along/<slug>` without committing)
  2. `/along-commit` (refs `#<slug>`) to commit the staged squash changes
  3. `along wrap <slug>` (invoking `along wrap` inside `.along/worktrees/<slug>` fails fast with exit 2 and redirects to the primary repository; `--dry-run` redirects too and `--force-reason` does not bypass it)
- **Usage**:
  ```bash
  along worktree create worker-auth --branch feature/auth
  along worktree list
  along worktree merge worker-auth
  along commit -i worker-auth -m "feat: add worker auth (refs #worker-auth)"
  along wrap worker-auth --no-decisions -m "Completed worker auth"
  along worktree remove worker-auth --force
  along worktree gc
  ```

### `along git`
Protects Along markdown from silent line merges and registers Along's custom git merge drivers. No git hooks are installed. `along update` and `along init` run `setup` on the root context automatically.
- **Two layers** (`feat--git-automerge-protection-and-semantic-merge`):
  - *Committed baseline* (managed block of the tracked `.gitattributes`): `-merge` on `**/.along/**/*.md`, `**/docs/**/*.md`, `AGENTS.md`, `CLAUDE.md`, followed by `merge=union` for `**/.along/HISTORY.md` (and a monolithic `**/.along/DECISIONS.md`). `-merge` is built into git, so EVERY clone stops on concurrent edits of these files with a conflict, keeps "ours" in the working tree without markers, and leaves index stages `:1:`/`:2:`/`:3:` for `along resolve` / `along git sync`.
  - *Per-clone drivers*: the driver commands live in `.git/config` and their file bindings in `$GIT_COMMON_DIR/info/attributes` (highest attribute precedence, never tracked). A committed `merge=along-*` line would be unsafe: git falls back to its built-in TEXT merge for a driver name that `.git/config` does not define, so a fresh clone would line-merge silently.
- **Drivers**:
  - `along-projection` (`**/.along/ISSUES.md`, `**/.along/CONSTRAINTS.md`, `**/docs/INDEX.md`, plus `**/.along/DECISIONS.md` when modular `.along/DECISIONS/` exists): keeps "ours", exits 0, and records the path in `$GIT_DIR/along-projection-resync`. Git runs drivers before the merged entity files reach the working tree, so recompiling inside the driver would only rebuild the pre-merge board. A file that is not an Along projection falls back to a standard 3-way merge.
  - `along-frontmatter` (`**/.along/ISSUES/**/*.md`, `**/.along/DECISIONS/**/*.md`): 3-way YAML merge. A key changed on one side takes that side; if both sides changed it, lists get a 3-way set merge, `status` takes the most advanced lifecycle state, `updated`/`completed` take the later date, and other scalars take the side with the newer `updated` (ours on a tie). Bodies merge through `git merge-file`; overlapping body edits still leave conflict markers and a non-zero exit.
- **Subcommands**:
  - `along git setup [--uninstall] [--dry-run]`: Idempotently writes `merge.along-projection.*` / `merge.along-frontmatter.*` (absolute paths to the interpreter and `along_merge_driver.py`), refreshes the `.gitattributes` protection block and the `info/attributes` driver bindings. `--uninstall` removes all three.
  - `along git status [--json]`: Reports driver registration, the `.gitattributes` protection block, the `info/attributes` bindings, and projections awaiting a resync. `along doctor` reports the same and also probes the effective `merge` attribute (`git check-attr`) of sample paths: `[OK] Git auto-merge protection: active` or `[WARN] ... missing`.
  - `along git sync`: After a merge: resolves unmerged markdown (index stages for `-merge` conflicts, `git add` when clean), recompiles `ISSUES.md`, `DECISIONS.md`, `CONSTRAINTS.md` (root and subprojects named in the marker) and `docs/INDEX.md`, clears the marker, and runs the commit-time file gates on the touched files. Exits 1 while conflicts or gate violations remain.
- **Usage**:
  ```bash
  along git setup
  git merge feature/x
  along git sync
  ```

### `along rules`
Attaches engineering guidelines and rule packs to the project.
- **Subcommands**:
  - `along rules attach`: Automatically inspects repository dependencies and project manifests, attaching appropriate language and platform rule packs into `.along/rules/`. A pack whose body differs from its managed header hash is kept (`--on-conflict preserve|diff|overwrite`); an obsolete pack is pruned only when it is unmodified (a headerless legacy pack must match the current template).
  - `along rules status [--json]`, `along rules diff <rule>`, `along rules restore [<rule>]`: audit, diff and restore packs against the Along templates (restore backs up to `.along/.migration-backup/`).
- Agents never edit `.along/rules/**/*.md` directly: [gate: rule-pack-protection] denies file-tool writes at runtime and `along gates check` flags an edited pack (including shell edits) by its header hash.
- **Usage**:
  ```bash
  along rules attach
  along rules status
  along rules restore platforms/web.md
  ```

### `along budget` (alias `along context-budget`)
Audits repository token footprint and context budgets against protocol limits.
- **Options**:
  - `--check`: Exits with status code 1 if any measured file exceeds configured budget thresholds (e.g. `AGENTS.md` exceeding 7 KB).
  - `--json`: Outputs structured JSON report for CI/CD gates.
- **AGENTS.md limits**: `agents_md_bytes` (7168) measures `AGENTS.md` without its "Project specifics" section (the managed core; procedure lives in `.along/PROTOCOL.md`); `project_specifics_bytes` (4096) is a soft limit on that section that only warns, with the hint to move details into `docs/topic--*.md`. Both are overridable in the `budget` block of `.along/config.yaml`.
- **Session-start limit**: `mandatory_session_tokens` (4500) caps the estimated tokens (3.8 chars/token) of the mandatory session-start reads: `AGENTS.md`, `.along/ISSUES.md`, `.along/CONSTRAINTS.md`. It replaced the byte-based `mandatory_session_bytes`, which is now ignored. `.along/CONSTRAINTS.md` lists one ADR key per active ADR, so `constraints_md_bytes` is 6144. Overridable in the same `budget` block.
- **Usage**:
  ```bash
  along budget
  along budget --check
  along budget --json
  ```

### `along patch`
Executes deterministic Python AST code modifications without LLM syntax corruption.
- **Subcommands**:
  - `along patch replace-func <target_file> <function_name> <replacement_code_file>`: Replaces an existing Python function definition in `<target_file>` with code from `<replacement_code_file>`, preserving comments, formatting, and surrounding file contents.
- **Usage**:
  ```bash
  along patch replace-func scripts/engine.py validate_token scratch/new_validate.py
  ```

### `along permissions`
Prints the permission rules along commands need under auto mode; reads and writes no file.
- **Subcommands**:
  - `along permissions list [--format table|claude-settings|json] [--tool Bash|PowerShell]`: Print the permission rules along commands need.
  - `along permissions rule [--json] [--] <along words...>`: Name the rule one along command needs (`allow`, `ask`, or `none`).
- The user applies the rules to their own settings; agents never edit permission settings. `config/claude-permissions.along.json` is the reviewed copy in the Along repo.
- **Usage**:
  ```bash
  along permissions list
  along permissions list --format claude-settings
  along permissions rule -- issue create feat my-slug
  ```

---

## 4. Protocol Tool Engines

Protocol tools provide specialized repository maintenance, release management, and intelligence operations.

### `along wrap`
Transactional end-of-stage wrap engine.
- Validates quality gates, inspects git diffs, updates active issue status, moves files to `done/`, writes session logs, recompiles projections, appends to `HISTORY.md`, and atomically commits wrapped work.
- **Check-then-write**: every check (team steps, plan, completion of `- [ ]` checklist items in issue Acceptance Criteria and living plan, tests, zero-byte audit, entity graph) runs before the first write; a failed wrap leaves the tree unchanged. KB sync runs after the transaction commits and only warns on failure.
- **Atomic auto-commit**: Automatically commits attributed files, issue status change, session log, and updated projections in a single atomic commit linked to the issue slug. `.along/PROTOCOL.md` and any `AGENTS.md` changed only inside its managed blocks (engine refreshes) are included too. Pass `--no-commit` to keep changes staged/unstaged on disk.
- **Options**:
  - `-s, --status <status>`: Closing status (`done`, `superseded`, `cancelled`, `duplicate`). Default: `done`.
  - `-m, --summary "<text>"`: One-line summary for `.along/HISTORY.md` index (falls back to issue title if omitted).
  - `--no-commit`: Skip automatic git commit of attributed and wrap metadata files.
  - `--dry-run`: Simulate wrap-up operations without writing or moving files.
  - `-n, --no-verify --reason "<text>"`: Skip pre-flight automated tests (`--force-reason` also serves as the reason). A recorded bypass, see [Runtime Lifecycle Hooks & Mechanical Gates](./topic--runtime-hooks-and-gates.md).
  - `-a, --agent "<name>"`: Explicit agent name.
  - `--history-type <type>`: Explicit `.along/HISTORY.md` entry type (`feat | fix | debt | docs | protocol | gate | migration | release | task`). Defaults from the issue type (`feat->feat`, `bug->fix`, `debt->debt`, `docs->docs`, `task->task`, `spike->task`).
  - `-d, --decisions "ADR-a,ADR-b"` or `--no-decisions` (one is required): The answer to "were architectural decisions made?". The session log for today is written or extended with `issues_completed: [<type>--<slug>]`, the decisions, the attributed paths as the front-matter list `files:`, and the blackboard record (step table, research, execution trace, notes, reviews; the plan is not copied). A second record of the same issue on the same day is appended as `## Blackboard Record (<n>, <ts>)`. The blackboard is purged only after the wrap transaction committed.
  - `--force-reason "<text>"`: Wrap past open steps, uncompleted checklist items, a scaffold plan, or a plan that was never approved (refused otherwise, exit 2). A delivered status (`done`) needs a plan approved through `along plan approve` or `ExitPlanMode` in any session (`session.plan_approved_for_close`); `plan_status: approved` without an approval event does not count, and `cancelled` / `superseded` / `duplicate` need no approval; it also passes the entity-reference-integrity gate. The reason is recorded in the trace and the session log; when a check is actually forced it is a recorded bypass.
- **Worktree guard**: `along wrap` must run in the primary repository, never inside an Along worktree (`.along/worktrees/<slug>`). Invoking it inside a worktree (including with `--dry-run`) exits `2` with a redirect listing the primary repository path and the `along worktree merge <slug> -> /along-commit -> along wrap <slug>` sequence; `--force-reason` does not bypass it. When squash-merged changes are staged but not yet committed on the primary branch, wrap reports that they must be committed before wrapping.
- **Uncommitted work warning**: when `--no-commit` is used and files attributed to the issue remain uncommitted after wrap, warns with the list of paths and emits the exact `along commit -i <slug> --paths ...` command.
- **Completion token**: the purge removes the session's binding; when this session had an approved plan for the slug, it keeps a completion token so a manual `along commit -i <slug>` passes the plan gate without a new approval (see `along commit`).
- **Usage**:
  ```bash
  along wrap <slug> --no-decisions -m "Summary of work"
  along wrap <slug> --decisions ADR-2026-10-01--session-bindings -m "Summary of work"
  along wrap <slug> --no-commit --no-decisions -m "Summary of work"
  along wrap <slug> -s superseded --no-decisions
  ```

### `along kb-sync` (alias `along kb sync`)
Idempotent compiler and integrity gate for the living LLM-Wiki in `docs/`.
- Validates SHA-256 provenance against source files, recompiles `docs/INDEX.md`, updates `llms.txt` and `llms-full.txt`, rewrites legacy `.along/KB/` links, and enforces link integrity.
- **Options**:
  - `--strict`: Fails with non-zero exit code on broken relative links or missing targets.
  - `--accept-drift <topic> [<source>...]`: Accepts current LF-normalized SHA-256 content hashes for drifted sources in a topic. A `<source>` matches a tracked path exactly or as a suffix on a `/` boundary; one matching several tracked sources is refused (exit 1) with the candidates listed. Requires `--reviewed` or `--no-doc-impact "<reason>"`.
  - `--reviewed`: Confirms topic text was verified against the source code changes.
  - `--no-doc-impact "<reason>"`: Specifies why source changes do not require documentation revisions.
  - `--drift-diff <topic>`: Shows the git diff of drifted sources from the last commit whose topic front-matter recorded the expected hash.
  - `--crosslink-check`: Audits documentation for unlinked topic concepts.
  - `--crosslink-apply`: Automatically applies deterministic markdown cross-links.
  - `--strict-sections`: Enforces Section Taxonomy Contracts across standard topic files.
  - `--dry-run`: Reports planned modifications without writing to disk.
- **Usage**:
  ```bash
  along kb-sync
  along kb-sync --strict
  along kb-sync --drift-diff topic--mod
  along kb-sync --accept-drift topic--mod --reviewed
  along kb-sync --accept-drift topic--mod src/app.py --no-doc-impact "Internal refactor only"
  along kb-sync --crosslink-check
  ```

### `along kb-search` (alias `along kb search`)
Targeted snippet retrieval engine across `docs/` and `.along/` living memory.
- Uses token-based Inverse Document Frequency (IDF) scoring to extract relevant headings and paragraphs, minimizing prompt token consumption.
- **Options**:
  - `--category <cat>`: Filters by category (`all`, `kb`, `issue`, `decision`, `milestone`, `session`). Spikes are indexed as issues.
  - `--any`: Matches any query token (OR match).
  - `--prefix`: Enables prefix matching.
  - `--stats`: Outputs query timing and corpus indexing statistics.
- **Usage**:
  ```bash
  along kb-search "worktree readiness contract"
  along kb-search "token refresh" --category issue
  ```

### `along dep-scan`
Hierarchical dependency discovery and AI instruction scanner.
- Traverses multi-project repositories (npm, pip, cargo, nuget, go), parses dependencies, discovers vendor AI instruction files, and updates `docs/topic--dependencies.md`.
- **Options**:
  - `--json`: Emits raw JSON discovery data.
- **Usage**:
  ```bash
  along dep-scan
  along dep-scan --json
  ```

### `along history-sync`
Git commit history reconciliation engine.
- Reconstructs `.along/` milestones, issues, and session logs from existing Git commit history, tags, and PR references.
- **Options**:
  - `--gaps`: Report commits that name no issue, or name a closed/unknown issue, and have no `HISTORY.md` line (report only; writes nothing; rejected with `--synthesize`).
- **Usage**:
  ```bash
  along history-sync
  along history-sync --gaps
  ```

### `along commit`
Conventional Commits generator with active issue binding and typography validation.
- Automatically checks modified files for forbidden non-ASCII typography, binds commit messages to the active `.along/` issue slug, and creates clean Git commits.
- **Options**:
  - `-i <slug>`: Explicitly specifies target issue slug (otherwise auto-detected from active issue).
  - `-m "<message>"`: Commit message body.
  - `--fix-typography`: Automatically rewrites non-ASCII typography violations before committing.
  - `-n, --no-verify --reason "<text>"`: Skips the pre-commit gates. A recorded bypass: the commit carries an `Along-Bypass: <gate>; <verified|unverified>; <reason>` trailer.
  - `-a, --all` / `--paths <file>...`: Stage the whole tree / only these paths. Prefer `--paths` when other sessions have uncommitted work in the tree.
  - `-p, --push`: Push after the commit.
- **Plan gate**: commits (`along commit`, `git commit`) are not held by `require_plan_approval`; it judges file-tool targets and, at turn end, the files the turn changed (see [Runtime Hooks & Gates](./topic--runtime-hooks-and-gates.md)).
- **Test reuse**: the pre-commit test gate (also of `along wrap` and `along bump`) skips the suite when a recorded green run on the same working tree covers the effective verify policy (full covers all; scoped/affected cover matching mode and scope). Partial runs never satisfy full. Runs are kept in `.along/diagnostics/test_runs.json`.
- **Docs-only skip**: `along commit` skips the test gate when the change touches only `*.md`, `docs/**`, `.along/**` (not `.along/scripts/`), `llms*.txt` or a version-only `package.json` change.
- **Usage**:
  ```bash
  along commit -i token-refresh -m "feat(auth): implement refresh token rotation"
  along commit -i token-refresh -m "fix(auth): handle expired token" --fix-typography
  ```

### `along version-bump` (alias `along bump`)
Multi-stack project version incrementer and release packager.
- Checks pre-release quality gates, updates package manifests (`package.json`, `pyproject.toml`, `Cargo.toml`), updates `CHANGELOG.md`, creates annotated Git release tags, and generates release commits with transactional rollback on test failure.
- **Options**:
  - `patch` | `minor` | `major` | `<version>`: Version increment level (default: `patch`).
  - `-c`, `--commit`: Automatically creates release commit.
  - `-p`, `--push`: Pushes release commit and tag to remote.
  - `--fix-typography`: Automatically repairs typography before releasing.
  - `-n`, `--no-verify --reason "<text>"`: Bypasses pre-mutation quality gates (a recorded bypass; the reason is required).
  - `--carry-over <milestone>`: Moves still-open issues of the released milestone to `<milestone>` (issue `milestone` field and both `target_issues` lists) instead of aborting.
- **Milestone reconciliation**: The milestone whose slug names the new version is set to `completed` only when all its issues (by `milestone` field or `target_issues`) are closed (`done`, `superseded`, `cancelled`, `duplicate`). Otherwise the release aborts inside the transaction and lists the open issues. `progress_pct` is closed / total.
- **Usage**:
  ```bash
  along bump patch
  along bump minor --carry-over v4.6.0-next-release
  along bump minor --commit
  ```

### `along init`
Deterministic scaffolder behind `/along-init` (`scripts/along_init.py`). Idempotent; existing state is never overwritten.
- **AGENTS.md**: FULL protocol block at an architecture root; a short REF block (`ref=<relpath>`) in a nested folder whose ancestor inside the same git working tree carries the FULL block. A git repository or submodule root always gets FULL. A hand-written file without markers gets the block on top and keeps its text under `## Project specifics`.
- **Files**: `CLAUDE.md` import line, `.cursor/rules/along.mdc` create-only pointer rule (at non-nested architecture roots; never overwrites user edits or unrelated `.cursor/` files), `.gitattributes` merge lines, `.along/` skeleton (`ISSUES.md`, `ISSUES/done/`, `DECISIONS/`, `GLOSSARY.md`, `HISTORY.md`, `SESSIONS/<YYYY>/`), `docs/INDEX.md`. A nested context that gets a REF block creates no `GLOSSARY.md` and no `VISION.md` skeleton; they are created on first use.
- **VISION**: a root `VISION.md` ends up only in `.along/VISION.md` (moved, deduplicated, or merged under an `along:imported-vision needs-restructure` marker); links to it are repointed (public files -> `docs/INDEX.md`). Otherwise a skeleton with `## Scope`, `## Non-goals`, `## Roadmap` is created (FULL contexts only).
- **Pipeline**: `along rules attach`, `along git setup` (git roots), runtime hooks (unless `--no-hooks`: consumer repos purge stale project hooks, install/refresh global default hooks excluding opt-in Cursor, and reconcile attribution; dev repo runs `along hook install --runtime all`), `along migrate --apply`.
- **Report**: CREATED / UPDATED / UNTOUCHED files, VISION outcome, repointed links, `AGENT ACTIONS` (imported VISION section, root notes `ROADMAP.md` / `ARCHITECTURE.md` / `SPEC.md` / `TODO.md` / `DESIGN.md`, adopted hand-written `AGENTS.md`) and, when `.along/` already existed, `RE-RUN QUESTIONS` for the user.
- **Options**: `--dry-run`, `--json`, `--profile <strict|standard|light>`, `--no-rules`, `--no-git`, `--no-hooks`, `--no-migrate`.
- **Usage**:
  ```bash
  along init --dry-run
  along init
  along init --profile light
  along init packages/lib --no-hooks
  ```

### `along update`
Self-update engine for the Along protocol and skills suite.
- Refreshes the managed protocol block in every context with the same rules as `along init` (FULL/REF, hand-written adoption) and runs the migration, whose heal passes (Step 13: root `VISION.md`; Step 16: legacy risk, spike and checklist records) run even on an up-to-date repository.
- Reconciles local repository files, managed protocol blocks, and global user skills (`~/.claude/`, `~/.gemini/`, `~/.codex/`, `~/.dsh/`, `~/.cursor/`, `~/.config/opencode/`) against the latest upstream release from GitHub.
- When `--global` is passed, runs the global installer to reconcile skills and global runtime lifecycle hooks (`~/.gemini/config/hooks.json`, `~/.claude/settings.json`, `~/.codex/hooks.json`, `~/.config/opencode/plugins/along-gates.js`, `~/.dsh/profiles/*/cordis.patch.yml`); global Cursor hooks (`~/.cursor/hooks.json`) remain opt-in, while Cursor commit attribution (`~/.cursor/cli-config.json`) is reconciled on every run unless `--no-hooks` is set. Recursively purges legacy local hooks (including `.cursor/hooks.json`) and workaround scripts from consumer repositories.
- Performs pre-flight hook cleanup and per-context exception isolation so that corrupt or locked files in one subproject do not abort the update for remaining contexts.
- Refreshes existing contexts only: it never creates a context and never offers a package-manifest folder for `along init` (a manifest is not a subproject). Nested git repositories without a context are listed as a note.
- **Out-of-Band Recovery**: If an agent session is ever locked due to a broken hook configuration (chicken-and-egg problem), running `along update` from an external OS terminal bypasses agent interception, cleans up broken local hooks, and restores the environment.
- **Options**:
  - `--check-only`: Only inspect versions without making modifications.
  - `--dry-run`: Simulate updates, migrations, and hook installations without writing files.
  - `--force`: Force reinstallation even if versions match.
  - `--local-only`: Skip remote GitHub check and use local installation.
  - `--no-hooks`: Skip automatic reconciliation of runtime lifecycle hooks.
  - `--kb-sync`, `--dep-scan`, `--history-sync`, `--all-sync`: Post-update sync triggers.
- **Usage**:
  ```bash
  along update
  along update --dry-run
  along update --no-hooks
  ```

### `along dash` (alias `along dashboard`)
Launches the Along executive dashboard service.
- Provides interactive web UI (FastAPI + MobX), Cytoscape DAG dependency graph, OpenAPI Swagger interface, and static HTML reporting.
- **Options**:
  - `-w`, `--web`: Starts local web server on port 8000.
  - `-c`, `--cli`: Displays terminal summary table.
  - `-e`, `--export`: Generates standalone static HTML report.
- **Usage**:
  ```bash
  along dash --web
  along dash --cli
  ```

### `along migrate`
Protocol migration engine.
- Migrates legacy directory structures (`.agents/` to `.along/`, monolithic `DECISIONS.md` to modular ADRs), updates front-matter schemas, and preserves destination backups in `.along/.migration-backup/`.
- **Options**:
  - `--apply`: Applies planned migration operations (default is safe dry-run plan output).
- **Usage**:
  ```bash
  along migrate
  along migrate --apply
  ```

### `along sanitize` (alias `along typography`)
Typography inspection and ASCII enforcement utility.
- Scans documentation, scripts, and code files for forbidden unicode characters (em-dash, en-dash, curly quotes, guillemets, unicode ellipsis, non-breaking spaces) and reports line-by-line violations.
- **Options**:
  - `--dry-run`: Reports findings and exits with code 0 without modifying files.
  - `--write`: Applies clean ASCII replacements in-place.
  - `--json`: Emits structured JSON findings for CI automation.
  - `--include-data`: Also scans `.json`, `.yaml`, `.yml`, and `.toml` files.
  - `--exclude '<glob>'`: Skips paths matching specified glob pattern.
- **Usage**:
  ```bash
  along sanitize
  along sanitize --write
  along sanitize --check
  ```

### `along feedback` (aliases `diagnostics`, `telemetry`)
System diagnostics and incident dispatch engine.
- Gathers sanitized incident traces from `~/.along/diagnostics/` and exports or dispatches reports via GitHub Pull Request, Telegram bot, Webhook, or local export.
- **Subcommands**:
  - `list`: Lists unresolved diagnostic incidents (`--all` includes resolved).
  - `show <id>`: Shows full details of an incident.
  - `record --component <name> --error <msg>`: Records an incident manually.
  - `report`: Generates markdown diagnostics report (`--output <path>` saves to file).
  - `send`: Dispatches report or feedback note (`--channel {all,telegram,webhook,file,github}`, `--title <title>`, `--body-file <path>`, `--yes`, `--dry-run`).
  - `clear`: Purges diagnostic incident logs (`--all` purges resolved too; `--synthetic` targets only `metadata.environment == "test"` and known legacy synthetic fingerprints; `--dry-run` counts matches per fingerprint without deleting).
  - `config`: Manages feedback transport configuration (`show`, `init`, `path`).
- **Usage**:
  ```bash
  along feedback list
  along feedback send --dry-run
  along feedback send --channel github --title "Feedback Title" --body-file feedback.md --yes
  along feedback clear --synthetic --dry-run
  along feedback clear --synthetic
  ```

### `along graph-check`
Preflight verification for `code-review-graph` AST engine.
- Verifies graph indexing status, validates `.code-review-graph-ignore` configuration to prevent repository bloat, and checks tool accessibility.
- **Usage**:
  ```bash
  along graph-check
  along graph-check --json
  ```

### `along graph-sync` (alias `along graph-build`)
Code intelligence AST knowledge graph synchronization engine.
- Runs incremental AST update (default) or full rebuild (`--full`) via pinned `code-review-graph`.
- Automatically creates or repairs `.code-review-graph-ignore` with standard exclusions (`node_modules/`, `dist/`, `.venv/`, etc.) before indexing.
- **Usage**:
  ```bash
  along graph-sync              # Incremental update (changed files only)
  along graph-sync --full       # Full graph rebuild from scratch
  along graph-sync --status     # Show current graph statistics
  along graph-build             # Alias for graph-sync
  ```

### `along graph-impact`
Semantic blast radius and affected execution flow analyzer.
- Traces direct callers, callees, and importers using `code-review-graph` AST queries with automatic fallback to static search.
- Automatically maps impacted symbols to candidate tests and affected documentation articles in `docs/topic--*.md`.
- **Options**:
  - `TARGET`: Symbol name or file path (auto-detects changes from git if omitted).
  - `--base REF`: Git base ref for change detection (default: `HEAD~1`).
  - `--max-depth N`: Traversal depth in the call hierarchy (default: `2`).
  - `--json`: Output machine-readable JSON report.
  - `--optional`: Treat offline AST engine state as non-fatal warning.
- **Usage**:
  ```bash
  along graph-impact                          # Auto-detect changed files from git
  along graph-impact scripts/along_exec.py    # Target specific file
  along graph-impact my_symbol --max-depth 3  # Trace symbol callers up to 3 hops
  along graph-impact --json                   # Output machine-readable JSON report
  ```

### `along graph-arch`
Architectural intelligence, community clustering, and coupling hotspot analyzer.
- Analyzes repository modular structure, cohesion-based functional communities, hub hotspots, and critical bridge nodes.
- **Options**:
  - `--detail-level {standard,minimal}`: Output detail level (default: `standard`).
  - `--top-hubs N`: Maximum number of hub nodes to display (default: `5`).
  - `--top-bridges N`: Maximum number of bridge nodes to display (default: `5`).
  - `--json`: Output machine-readable JSON report.
- **Usage**:
  ```bash
  along graph-arch
  along graph-arch --detail-level minimal
  along graph-arch --json
  ```

### `along hook` (alias `along hooks`)
Runtime lifecycle hook interceptor and declarative gate evaluation harness.
- **Subcommands**:
  - `along hook eval <event> [--runtime {antigravity,claude,codex,cursor,opencode,dsh,generic}]`: Evaluates declarative gates against an incoming event payload passed via stdin or argument (CLI help lists `antigravity`, `claude`, `codex`, `cursor`, `opencode`, `generic`, and the adapter registry also maps `dsh`).
  - `along hook install [--runtime {antigravity,claude,codex,cursor,opencode,dsh,all}] [--global] [--target-home DIR]`: Scaffolds or updates runtime hook configuration manifests (`.agents/hooks.json` / `~/.gemini/config/hooks.json`, `.claude/settings.json` / `~/.claude/settings.json`, `.codex/hooks.json` / `~/.codex/hooks.json`, `.cursor/hooks.json` / `~/.cursor/hooks.json` with `preToolUse`/`postToolUse`/`stop`/`beforeSubmitPrompt`, `.opencode/plugins/along-gates.js` / `~/.config/opencode/plugins/along-gates.js`, `.dsh/cordis.patch.yml` / `~/.dsh/profiles/*/cordis.patch.yml`).
  - `along hook attribution [--runtime {claude,cursor,all}] [--claude-home DIR] [--cursor-home DIR] [--dry-run]`: Turns off AI commit attribution (`Co-Authored-By:` trailers) in existing runtime homes: `attribution.commit = ""` + `includeCoAuthoredBy = false` in Claude Code `settings.json`, `attribution.attributeCommitsToAgent = false` in Cursor `cli-config.json`. Writes no hooks. Also run by the installers and every `/along-update`.
  - `along hook install --git [--uninstall] [--dry-run]`: Opt-in, never run by init/update. Writes `pre-commit` and `commit-msg` shims into the repository's hooks directory that run `along gates check --hook <name>`. A foreign hook already there is kept as `<hook>.pre-along` and run first (restored on `--uninstall`); with `core.hooksPath` set (husky, lefthook) nothing is written and the commands to add to the manager are printed.
  - `along hook verify [--strict]`: Audits bi-directional traceability between prose badges (`[gate: <id>]`) across `AGENTS.md`, `.along/*.md`, documentation, and skills against declarative YAML gate rules in `default_gates.yaml`, and prints the enforcement matrix (`runtime` / `git` / `ci` per gate). Fails with exit `1` on dangling badges, schema errors, or undocumented gates by default (`--strict` defaults to enabled).
- **Usage**:
  ```bash
  along hook verify --strict
  along hook install --runtime all
  along hooks install --git
  ```

### `along gates`
Runs the commit-time gate subset (catalogue entries with `git` or `ci` in `enforcement`) outside agent runtimes. Read-only: projection freshness is checked by recompiling in a temp snapshot. Exit `0` clean, `1` violations, `2` usage error.
- **Subcommands**:
  - `along gates check`: Staged changes (same as `--hook pre-commit`).
  - `along gates check --hook pre-commit`: Added lines of the staged diff (typography in `.md`/`.py`/`.sh`/`.ps1`/`.bat`, conflict markers, anti-stub) and freshness of staged `.along/` boards (`ISSUES.md`, `DECISIONS.md`, `CONSTRAINTS.md`). Only added lines count, so existing debt elsewhere never blocks a commit.
  - `along gates check --hook commit-msg <file>`: Issue binding and AI co-author trailers in the message.
  - `along gates check --ci [--range R] [--no-links] [--json]`: Every non-merge commit message in the range, the range diff, projection freshness of the checkout, and link integrity (`along kb-sync --check`). The range defaults to `origin/$GITHUB_BASE_REF...HEAD` for PRs, `$ALONG_CI_BEFORE..HEAD` for pushes, else `HEAD^..HEAD`. Used by `.github/workflows/tests.yml`.
  - `along gates stats [--since YYYY-MM-DD]`: Per-gate blocked / warned / bypassed counts aggregated from `.along/diagnostics/hooks_audit.jsonl` (shadow-mode records, `decision: "warn"`, count as warnings; `decision: bypass` entries as bypasses), then "Repeated blocks": identical (gate, target) blocks >= 3 in one conversation, a loop indicator. Each audit entry ends with `target` (the judged command or file path, redacted, at most 200 chars); entries without it fall back to the reason. Read-only.
  - `along gates denials [--slug SLUG] [--json]`: Gate denials of the bound issue (or `--slug`) from its event ledger, as well as Stop denials from the session activity trace: `open`, `resolved (retry)` (the same command or path later went through; a write counts once it succeeded), `resolved (approve)` (a `denial: procedural` gate - `require_plan_approval`, `require_active_issue` - after the plan approval), `resolved (target-gone)` (the denied file existed and is gone; settled when the list is read), `resolved (gate-removed)` (the gate left the catalogue), or `acked` (verified once the user replied after the ack). Each ledger denial names its recording session, its age and whether that session is still `active` on the issue or the denial is `inherited` (still blocking); `--json` adds `owner_active`, `inherited`, `paths`, `existed`. Operates even without active session binding by inspecting recent session activity traces. Read-only. [feat--anti-silent-fallback-gate]
  - `along gates ack (ID... | --all) --note "..." [--slug SLUG]`: Records that the user was told what a denied tool call left undone (`ack` ledger event plus a trace line). Acknowledges PreToolUse ledger denials and Stop-time activity trace denials alike, even after session unbinding or wrap. Releases [gate: unresolved_gate_denial] at turn end; `along wrap`, `along issue done` and `along session close` accept it once the user has replied after the denial (the reply may come before or after the ack). Exit `2` without `--note` or with an unknown id.
  - `along gates approve (ID... | --all) [--reason "..."] [--slug SLUG]`: Records that the user already accepted the denial (`resolve` via `user-approval`); settles it at once. Refused (exit `2`) for a denial raised after the user's last message: tell the user first, or use `ack`. Where the runtime records no user messages it is allowed as `user-approval-unverified`.
- **Usage**:
  ```bash
  along gates check --ci --range origin/main...HEAD
  along gates stats --since 2026-10-01
  along gates denials
  along gates ack d-1a2b3c --note "force push not done: held by the gate, left to the user"
  ```

### `along transcript`
Reads the opt-in hook transcript: one line per tool call the runtime hooks judged, in `.along/diagnostics/transcripts/<slug>.jsonl` (gitignored). Recording is off until `hooks.record_transcript: true` is set in `.along/config.yaml`, a hook command passes `along_hook.py --transcript`, or the runtime runs with `ALONG_HOOK_TRANSCRIPT=1`. See [Runtime Lifecycle Hooks & Mechanical Gates](./topic--runtime-hooks-and-gates.md), section 7.
- **Subcommands**:
  - `along transcript list [--json]`: Streams present, newest first, with call counts.
  - `along transcript view [<slug>] [--limit N] [--json]`: Last N calls (default 50; `0` for all): time, event, tool, decision with the blocking gate, hook time, redacted target.
  - `along transcript stats [<slug>] [--json]`: Calls per tool, event, decision and blocking gate, deny/ask rate, p50/p95 hook time.
- `<slug>` defaults to the issue this session is bound to; an issue key (`feat--x`) works; `_unbound` holds calls made with no issue bound. Exit `0`, `1` when no slug is given or bound, `2` on a usage error.
- **Usage**:
  ```bash
  along transcript stats
  along transcript view hook-transcript-stream --limit 20
  ```

### `along lint`
Alias of `along gates check`: runs the commit-time checks on demand (typography, anti-stub, AI co-author trailers, code fence languages, portable links, stable entry point, Windows-safe filenames, tracked secrets). The same checks run in pre-commit / commit-msg hooks and CI, not while the agent works. Takes the same options as `along gates check`.
- **Usage**:
  ```bash
  along lint
  along lint --ci --range origin/main...HEAD
  ```

### `along run`
Executes an agent runtime supervisor or runs a shell command behind the Along runtime lifecycle hook and declarative gate pipeline.

#### 1. Agent Runtime Runner
Supervises an autonomous agent runtime (such as Google Antigravity), enforcing workspace containment, active issue binding, and dual-channel OpenTelemetry tracing:

```bash
along run antigravity [--dry-run] [-i|--issue <slug>] [--run-id <id>] [-e|--endpoint <url>] [-b|--binary <path>] [-- <agent-args...>]
along run agy [--dry-run] [-i|--issue <slug>] [--run-id <id>] [-e|--endpoint <url>] [-b|--binary <path>] [-- <agent-args...>]
along run deepseek [--dry-run] [-i|--issue <slug>] [--run-id <id>] [-m|--model <name>] [-- <dsh-args...>]
along run dsh [--dry-run] [-i|--issue <slug>] [--run-id <id>] [-m|--model <name>] [-- <dsh-args...>]
```

Parameters:
- `--dry-run`, `-n`: Preview configured environment variables, resolved binary, and active issue binding without spawning the process.
- `-i`, `--issue <slug>`: Bind the run to an explicit active issue (defaults to the currently in-progress issue in `.along/ISSUES/`).
- `--run-id <id>`: Set an explicit 32-character run ID for telemetry grouping.
- `-e`, `--endpoint <url>`: Target OpenTelemetry OTLP/HTTP traces endpoint.
- `-b`, `--binary <path>`: Explicit path to the Antigravity binary executable.
- `--inference [<name>]`: Selects a host inference endpoint from `~/.along/config.yaml` for routed runtimes (`claude`, `codex`, `opencode`, `pi`, `dsh`). When omitted, routed runtimes use `inference.default` and exit `2` if unset (no login fallback). Refuses unrouted runtimes (`agy` / `antigravity`, `generic`) or endpoints missing the required wire API with exit `2`. Legacy `--base-url` was removed and exits `2`. See [Host Local Inference Endpoints](./topic--local-inference.md).

#### 2. Lifecycle Command Proxy
Runs a command through the `PreToolUse` / `PostToolUse` pipeline. The gates judge results (paths written, files the command changed), never the command text ([ADR-2026-12-23--gates-never-read-command-text](./decisions/ADR-2026-12-23--gates-never-read-command-text.md)):

```bash
along run pytest -q
along run npm test
```

### `along orchestrate`
Cross-runtime multi-agent supervisor orchestrator for tiered model workflows. Executes sequential multi-agent loops across heterogeneous CLI runtimes (`claude`, `claude-code`, `codex`, `deepseek`, `deepseek-harness`, `dsh`, `opencode`, `pi`, `generic`). Non-dry runs fail fast in preflight before creating claims or worktrees if the effective runtime is unset or its binary is missing on `PATH` (configure via `along config set --runtime <name>`).

- **Usage**:
  ```bash
  along orchestrate <slug> [options]
  ```
- **Options**:
  - `--dry-run`: Preview prompt payloads and simulated runs without launching processes (succeeds even when runtime is `unset`).
  - `--max-retries <N>`: Maximum retry attempts per step (default: 3).
  - `--timeout <sec>`: Process timeout per role execution in seconds.
  - `--scout <runtime>`: Runtime adapter for scout role.
  - `--architect <runtime>`: Runtime adapter for architect role.
  - `--implementer <runtime>`: Runtime adapter for implementer role.
  - `--reviewer <runtime>`: Runtime adapter for reviewer role.
  - `--model <model>`: Default model override across roles.
  - `--effort <level>`: Default reasoning effort override across roles.
  - `--transport <acp|oneshot>`: Override runtime transport for issue or pipeline orchestration (precedence: CLI > stage/role > repo `runtimes.<name>.transport` > registry default).
  - `--skip-scout`: Skip scout research phase.
  - `--skip-architect`: Skip architect living plan phase.
  - `--auto-approve-plan`: Approve the architect's plan for this run and continue to implementation (does not approve a waiting issue plan).
  - `--no-interactive`: Never prompt on a terminal; halt with `needs-input` as in non-TTY runs.
  - `--resume`: Resume a paused `needs-input` orchestration from saved blackboard state.
  - `--run-id <id>`: Use this run id instead of minting one.
  - `--force`: Force claim acquisition or execution restart.
  - `--json`: Output execution results as JSON.

  When run in an interactive terminal (TTY stdin and stderr) without `--no-interactive`, `--json`, or `--dry-run`, open questions created during a run are prompted on stderr and answered inline (attributed `operator-cli`), then the loop resumes with the same `run_id` up to 10 rounds; empty input or EOF stops and exits with `needs-input`.

### `along resolve`
Semantic and test-gated conflict auto-resolution engine for documentation and source code (`feat--docs-semantic-conflict-resolution`, `feat--test-gated-code-merge-pipeline`).
- **Documentation mode (`--docs`, default)**:
  - Detects unmerged markdown files (`UU`, `AA`, `UD`, `DU` in any `*.md`: docs at any depth, root instruction files, `.along/` entities) and reconciles structural conflicts outside fenced code blocks.
  - Marker-less conflicts (left by the `-merge` protection of `along git setup`) are resolved from index stages `:1:` base, `:2:` ours, `:3:` theirs: projections keep ours for `along git sync`; files with front-matter on both sides use the Along entity merge (status rank, latest dates, list union); other files a 3-way text merge; leftover hunks go through the reconcilers below. A clean result is staged with `git add`. Delete/modify conflicts stay manual.
  - Non-overlapping headings/sections combined in deterministic order.
  - Task checklists (`- [ ]`, `- [x]`) merged via set-union with `[x]` completion priority; table rows deduplicated.
  - Recompiles the Knowledge Base via `along kb sync` after successful resolution.
- **Source code mode (`--code`)**:
  - Detects unmerged source code files, reconciling non-overlapping imports, functions, classes, and methods.
  - Enforces test-gated verification: executes the project test suite (`along test`) immediately after code resolution. If tests fail, `FileTransaction` restores all original conflict markers and exits with code 1.
- **Options**:
  - `--docs`: Target unmerged markdown files (default).
  - `--code`: Resolve unmerged source code files with test-gated verification.
  - `--no-tests`: Skip running test runner during code conflict resolution verification.
  - `--check`, `--dry-run`: Test resolution and report outcomes without writing changes to disk.
  - `--strict`: Fail with exit code 1 if any conflict cannot be cleanly resolved or broken links remain.
  - `--no-kb-sync`: Skip post-merge `along kb sync` execution.
  - `files`: Optional explicit file paths to resolve.
- **Usage**:
  ```bash
  along resolve --docs
  along resolve --code
  along resolve --check
  along resolve --strict docs/topic--architecture.md
  ```

### `along conflict-check` (alias `along conflictcheck`)
Predicts git merge conflict risks and AST symbol collisions between `HEAD` and a target branch before merging (`scripts/along_conflict_check.py`).
- Analyzes the common merge-base ancestor between branches.
- Detects overlapping modified files across branches.
- Identifies colliding AST symbols across function and class definitions.
- Classifies risk level (`CLEAN`, `LOW`, `MEDIUM`, `HIGH`, `UNKNOWN`) and exits with code 1 on `HIGH` or `UNKNOWN` risk.
- **Options**:
  - `branch`: Target branch to compare against HEAD.
  - `--json`: Output report in structured JSON format.
- **Usage**:
  ```bash
  along conflict-check origin/main
  along conflict-check feature-branch --json
  ```

### `along brief`
Compile compact, role-specific handoff context for an issue (`scripts/alongkit/commands/brief.py`).
- Assembles deterministic context prompt for `architect`, `implementer`, or `reviewer`.
- Validates issue existence, required issue slug, and role parameter.
- Usage errors (missing issue slug, missing role, or invalid role) exit with code 2.
- **Options**:
  - `<slug>`: Target issue slug (required).
  - `--role <architect|implementer|reviewer>`: Target role for prompt brief compilation (required).
- **Usage**:
  ```bash
  along brief my-feature --role implementer
  along brief my-feature --role reviewer
  ```

### `along question`
Manage file-based operator question entities under `.along/.session/<slug>/questions/<id>.md` (`scripts/alongkit/commands/question.py`).
- Exit codes: `0` ok, `1` not found or already answered, `2` usage error.
- **Subcommands**:
  - `along question list [<slug>] [--status open|answered] [--json]`: List question entities for an issue (defaults to the active session slug).
  - `along question show <slug> <qid> [--json]`: Display question details, options, recommendation, answer, and body rationale.
  - `along question answer <slug> <qid> --answer "<text>" [--by <name>]`: Record an operator answer (`--by` defaults to `operator-cli`).
  - `along question create [<slug>] --question "<text>" [--options "a,b"] [--recommended <a>] [--body "<text>"]`: Create an open question entity (uses `ALONG_ISSUE_SLUG` / bound session when `<slug>` is omitted).
- **Usage**:
  ```bash
  along question list my-feature --status open
  along question answer my-feature q-1 --answer "RS256"
  along question create my-feature --question "Which token algorithm?" --options "RS256,HS256" --recommended RS256
  ```

### `along serve` & `along daemon`
Runner daemon that executes issues and pipelines given to it from the terminal, the REST API or Telegram (`scripts/alongkit/commands/daemon.py`). `along daemon start` runs the daemon alone; `along serve` runs the daemon, the REST API and the dashboard. Headless `along daemon start` remains 100% FastAPI-free (`actdim-along` core); `along serve` and `along daemon --web` lazy-import the optional `[dash]` stack.

- **Subcommands (`along daemon`)**:
  - `--web`: Launch unified foreground daemon supervisor + authenticated FastAPI web dashboard (equivalent to `along serve`).
  - `start [--foreground] [--concurrency <N>] [--worktree] [--dry-run] [--poll-interval <sec>] [--config <path>]`: Start headless background/foreground runner daemon.
  - `run <slug> [--runtime <name>] [--model <id>] [--timeout <sec>] [--auto-approve-plan] [--follow] [--json]`: Give the running daemon an issue.
  - `run --pipeline <name|path> [--issue <slug>] [--set KEY=VAL ...] [--runtime <name>] [--model <id>] [--timeout <sec>] [--follow] [--json]`: Give it a launch file.
  - `run --resume <run-id> [--follow] [--json]`: Continue a paused, interrupted or failed run.
  - `runs [<run-id>] [--limit <n>] [--follow] [--json]`: List runs with status, stage, working time and failure cause, or show and follow one.
  - `stop`: Terminate the daemon verified by PID + identity token. It waits up to 20 s for active runs (not on Windows), ends their workers and agents, marks them `interrupted`, and exits `1` naming the PID when one is still alive.
  - `status [--json]`: Display daemon state, uptime, active runs and the runs that wait for you (`active_runs`, `waiting_runs` in JSON).
  - `logs [-f] [--tail <N>]`: View or follow `.along/.daemon/daemon.log`.
- **Exit codes of `run` and `runs`**: `0` accepted or `completed` / `dry-run` (without `--follow` also `queued` and `running`), `1` refused, failed or stopped, `2` usage error, `3` `needs-input`, `130` view ended with Ctrl+C. `runs` without a run id exits `0`.
- **JSON**: `run --json` and `runs <run-id> --json` print one run object (`run_id`, `kind`, `target`, `slug`, `status`, `stage`, `runtime`, `model`, `stages`, `created_at`, `started_at`, `finished_at`, `elapsed_s`, `reason`, `next`, `worker_alive`, `worktree_path`, `events_file`, `log_file`); `runs --json` prints `{"schema": 1, "daemon": {...}, "runs": [...]}`; with `--follow` each change is one object on its own line.
- **Web Service Options (`along serve` / `along daemon --web`)**:
  - `--host <ip>`: Web bind host (default: `127.0.0.1`; non-localhost binds fail unless TLS proxy or `--allow-insecure-bind` is set).
  - `--port <port>`: Web server port (default: `8787`).
  - `--config <path>`: Explicit host-external override YAML/JSON file (`config.yaml` layout).
  - `--concurrency <N>`: Maximum concurrent child worker subprocesses (values `> 1` automatically force `--worktree`).
  - `--worktree`: Execute runs in isolated git worktrees.
  - `--poll-interval <sec>`: Telegram polling interval in seconds.
  - `--dry-run`: Simulate orchestration runs without modifying files.
  - `--allow-insecure-bind`: Explicitly permit non-localhost binding over plain HTTP.
  - `--no-browser`: Do not automatically open a local browser window.
- **Usage**:
  ```bash
  along serve
  along serve --host 127.0.0.1 --port 8787 --concurrency 2 --no-browser
  along daemon --web --port 8787 --no-browser
  along daemon start --worktree
  along daemon status --json
  along daemon run my-feature --follow
  along daemon runs
  ```
See [Give the Daemon a Task](./topic--daemon-tasks.md) for every way to start a run and the `/api/runs` reference, and [VPS Service Mode, Operator Auth & Remote Dashboard Access](./topic--vps-service-and-access.md) for deployment topologies.

### `along webdev`
Substrate for web development services, interactive browser sessions, visual proof capture, and Playwright verification (`scripts/along_webdev.py`).
- **Subcommands**:
  - `bootstrap`: Provision or inspect portable Chrome for Testing (CfT) runtime (`--status`, `--download`, `--version`, `--json`).
  - `limits`: Display declared unverifiable surfaces and emulation substitutes (`--json`).
  - `schema`: Print declarative scenario JSON Schema.
  - `serve`: Manage application dev services lifecycle (`up`, `status`, `logs`, `down`).
  - `session`: Interactive browser session daemon (`start`, `step`, `batch`, `save`, `status`, `stop`).
  - `validate`: Validate declarative scenario YAML/JSON without launching Playwright (`--strict`, `--json`).
  - `run`: Run Playwright script or declarative YAML scenario (`--issue`, `--check`, `--matrix`, `--headed`, `--simulate`, `--file-failures`, `--keep-evidence`, `--json`).
  - `shot`: Quick visual proof screenshot of a web route (`--url`, `--out`, `--viewport`, `--theme`).
  - `checklist`: Extract Markdown checklist items into a scenario skeleton (`compile <target> [--out <file>]`).
  - `mcp`: Run stdio Model Context Protocol (MCP) server.
- **Usage**:
  ```bash
  along webdev serve up
  along webdev session start --issue my-feature
  along webdev validate scenario.yaml --strict
  along webdev run scenario.yaml --issue my-feature
  along webdev shot --url http://localhost:5173 --out proof.png
  ```

---

## 5. Exit Codes and CI/CD Automation

All Along CLI commands adhere to standard POSIX process exit code conventions:

| Exit Code | Meaning | Example Scenarios |
| :--- | :--- | :--- |
| `0` | Success | Operation completed cleanly; all gates passed. |
| `1` | General Failure / Gate Denial | Syntax error, broken link (`kb-sync --strict`), forbidden typography (`sanitize`), failed test. |
| `2` | Usage / CLI Argument Error / Agent Denial | Missing or invalid CLI arguments (e.g. invalid role in `along brief`), entity names starting with `-`, or OpenAI Codex hook denial. |


For automated CI/CD validation pipelines, run the following sequence to enforce total repository integrity:

```bash
# 1. Verify gate traceability
along hook verify --strict

# 2. Check typography cleanliness
along sanitize

# 3. Check link integrity and taxonomy
along kb-sync --strict --strict-sections

# 4. Check context budget
along budget --check

# 5. Run hermetic tests
along test
```
