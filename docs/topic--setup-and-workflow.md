---
protocol: along
slug: setup-and-workflow
title: Setup & Developer Workflow
type: setup-workflow
created: 2026-08-30
updated: 2026-12-25
tags: [setup-workflow, installation, lifecycle, runners, developer-workflow, testing, cursor, pi]
sources:
  - path: README.md
    hash: "867dd487c0f32b016b6322430b5104ce1ccdff616a64c6790ab99e7d0950f903"
  - path: AGENTS.md
    hash: "07d8a3c392f0e69a356e2401e59602ed1c3ef56fe87a62582acc0c4d06fa3276"
---

# Setup & Developer Workflow

Complete guide for installing Along, configuring repository lifecycle runners, and executing day-to-day development workflows across host AI agent runtimes.

---

## 1. Installation & Multi-Platform Setup

Along installs globally and configures provider-agnostic agent discoverability across Claude Code, OpenAI Codex, OpenCode, Google Antigravity, DeepSeek Harness, Cursor, and Pi Coding Agent.

### One-Liner Installation (Recommended)

Install Along across all supported agent runtimes without cloning the repository manually:

**Windows (PowerShell)**:
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://raw.githubusercontent.com/actdim/along/main/install.ps1 | iex"
```

**Linux / macOS (Bash)**:
```bash
curl -fsSL https://raw.githubusercontent.com/actdim/along/main/install.sh | bash
```

The one-liner detects standalone/remote execution, bootstraps the repository into `~/.cache/actdim-along/repo` (using shallow `git clone` or downloading the GitHub archive if `git` is absent), and executes the installer with manifest tracking.

### Manual / Local Checkout Installation

When working from a local clone of the repository:

**Windows**:
```powershell
# Install for all supported agent runtimes (Claude, Codex, Antigravity, OpenCode, DSH, Cursor, Pi)
powershell -NoProfile -ExecutionPolicy Bypass -File install.ps1 -Target all

# Or run the batch installer, which forwards its arguments to install.ps1
install.bat -Target all
```

**Linux / macOS**:
```bash
# Make installer executable and run
chmod +x install.sh
./install.sh --target=all
```

### Supported Installation Targets
- `-Target all` / `--target=all`: Deploys skills to `~/.claude/skills/`, `~/.codex/skills/`, `~/.gemini/config/skills/`, `~/.dsh/skills/`, `~/.cursor/skills/`, `~/.pi/agent/skills/` (or `$PI_CODING_AGENT_DIR/skills/`), and `~/.config/opencode/commands/`.
- `-Target claude` / `--target=claude`: Deploys only to Claude Code.
- `-Target codex` / `--target=codex`: Deploys only to OpenAI Codex.
- `-Target antigravity` / `--target=antigravity`: Deploys only to Google Antigravity.
- `-Target dsh` / `--target=dsh`: Deploys only to DeepSeek Harness.
- `-Target cursor` / `--target=cursor`: Deploys skills to `~/.cursor/skills/` and reconciles Cursor commit attribution (`~/.cursor/cli-config.json` when present). Global Cursor hooks (`~/.cursor/hooks.json`) remain opt-in via `along hook install --runtime cursor --global`.
- `-Target pi` / `--target=pi`: Deploys skills to `~/.pi/agent/skills/` (overridable via `PI_CODING_AGENT_DIR`, `--pi-home`, or `-PiHome`) and installs the Pi lifecycle extension bridge (`along-gates.ts`) into `<pi-home>/extensions/along-gates.ts`. Pi natively discovers repository `AGENTS.md` and `SKILL.md` skills and can run headless in `stages:` pipelines or via `along run pi` (`pi -p --mode json --no-session` with `--thinking <effort>`).
- `-Target opencode` / `--target=opencode`: Deploys only to OpenCode.

### What an Install Writes

| Artifact | Destination | Notes |
| :--- | :--- | :--- |
| Skill folders (`skills/along-*`) | `<provider home>/skills/` | Copied. `-Symlink` / `--symlink` links them instead and is an explicit choice: `along doctor` then reports the links. |
| Language & platform rule packs (`rules/`) | `<provider home>/rules/` | Copied over the destination, never replacing the directory. |
| Engines and `alongkit/` | `~/.along/bin/` | The shared package travels with the engines. |
| OpenCode commands | `~/.config/opencode/commands/along-*.md` | Generated from the same `SKILL.md` bodies. |
| Default configuration | `~/.along/config.yaml` | Seeded only when absent (or unmigrated `config.json`); yours afterwards (holds host defaults, containment roots, and `inference:` endpoints; see [Host Local Inference Endpoints](./topic--local-inference.md)). |
| Install manifest | `~/.along/install-manifest.json` | Version, target homes, every file the install wrote, and where the engine came from: `source`, `source_commit`, `source_tree`, `source_dirty`, `engine_hash`. |

Both installers write exactly the same artifact set; `tests/test_installers.py` runs each
one against a throwaway checkout and compares the result to the single layout description
in `alongkit.install.planned_files`.

Every root is overridable, which is how the tests run a real installer without touching
your own home: `--along-home=DIR --claude-home=DIR --codex-home=DIR --opencode-home=DIR
--antigravity-home=DIR --dsh-home=DIR --cursor-home=DIR --pi-home=DIR` (`-AlongHome DIR`,
`-ClaudeHome DIR`, ..., `-CursorHome DIR`, `-PiHome DIR` in PowerShell).

The install also turns off AI commit attribution (`Co-Authored-By:` trailers) in Claude Code
`settings.json` and, when a Cursor home exists, in Cursor `cli-config.json`. Global hooks are
registered for Claude Code, Codex, OpenCode, Antigravity, DeepSeek Harness, and Pi Coding Agent
(`~/.pi/agent/extensions/along-gates.ts`); global Cursor
hooks (`~/.cursor/hooks.json`) remain opt-in via `along hook install --runtime cursor --global`,
so Cursor remains advisory by default unless hooks are explicitly installed.
`/along-update` repeats attribution reconciliation on every run, including when the install is
already up to date; `python ~/.along/bin/along_hook.py attribution` does it on demand. See
[Runtime Hooks & Gates](./topic--runtime-hooks-and-gates.md).

### One Installed Engine

`along`, the runtime hooks, the git hooks and the merge drivers run the installed engine
(`~/.along/bin`) and nothing else. An engine starts only its own scripts: a repository's
`scripts/` folder is never searched for them, in the Along source repository either. Code in
a checkout runs when it is called by its path (`python scripts/along_exec.py ...`, the test
suite), and the tests use throwaway repositories and a throwaway home.

Every comparison between an engine, a repository and an install is made in one module,
`alongkit.enginefit`; the CLI, the tool scripts, the hooks, `along doctor` and `along status`
call it.

**A repository the engine does not fit stops the work.** The engine reads
`.along/.protocol-version` and `.along/.layout-revision` (the number of the latest migration
step that was applied; written by `along update` / `along migrate`):

| Repository is | Result |
| :--- | :--- |
| at a newer protocol version than the engine, by any amount | stop; the engine must be refreshed |
| at a newer layout revision than the engine knows | stop; the engine must be refreshed |
| below the supported range | stop; `along update` (or `along migrate --apply`) brings it up |
| older but inside the range, the same, or with nothing recorded or readable | work goes on |

While stopped, every state-changing `along` command exits 2 with the versions and the fix
(read-only commands such as `status`, `doctor`, `issue show` still run), and the hooks deny
every write and every command, refuse a new prompt where the runtime can refuse one, allow
reads and let a turn end with the message. The hooks cannot let a single command through:
they do not read command text. So the fix is run by the user in a terminal.

**In the Along source repository a lagging copy blocks the ticket lifecycle.** The copy is
current while its files equal the engine files of the checkout it was installed from, or
while it was installed from a clean commit whose `scripts/` tree is still the one at `HEAD`
(unfinished work in the checkout does not make it lag; a committed engine change does). When
it is not current, in that repository and its worktrees:

- `along start`, `along wrap`, `along issue done` and `along version-bump` refuse and name
  the refresh command (`--force-reason "..."` after the user's reply records a bypass;
  `along version-bump -n --reason "..."` likewise);
- `along doctor` reports a failure and `along status` an error line;
- the first prompt of a session tells the agent.

Other repositories are not affected. The fix is one command:

```bash
along -C <source checkout> update --global
```

Who runs it depends on the state of the source checkout, and the message says which:

| Engine folder (`scripts/`) of the source checkout | Who refreshes |
| :--- | :--- |
| no uncommitted changes (the copy lags behind committed code) | the agent: it runs the command as one call, repeats what was refused and tells the user |
| uncommitted changes, tracked or new files | the user: a refresh would install unfinished work, possibly another session's |

Everywhere else refreshing the global install stays the user's command: a repository newer
than the engine, a tree engine on its own repository, and any `--global` run nobody asked for.

A tree engine refuses to change the repository it lives in while the installed copy is
different code, so one repository's state is never written by two engines.

**Order of a change to the engine's own contract** (a projection format, a layout step, a
protocol version):

1. Change the engine and its tests; leave the repository's own state as it is.
2. The installed engine is refreshed from that checkout: by the agent once the engine change
   is committed, otherwise by the user.
3. `along update` migrates and regenerates the repository's state with the installed engine.
4. Commit.

`along doctor` shows the copy's path, its source and commit, whether it is current,
skill folders installed as links, and a merge driver or git hook registered to an engine
outside the installed one.

### Removing an Install

```bash
./install.sh --uninstall
powershell -NoProfile -ExecutionPolicy Bypass -File install.ps1 -Uninstall
```

The uninstall first takes Along's runtime hooks out of the provider settings (Claude, Codex,
Antigravity, Cursor, DSH) and removes the OpenCode plugin and the Pi extension. Then it removes
exactly the files listed in `~/.along/install-manifest.json`. Nothing else changes: rules you
wrote yourself, `~/.along/config.yaml`, `~/.along/.env`, your own hooks and all other provider
settings stay, the commit attribution settings included. If a settings file cannot be parsed or
written, the uninstall names it, exits `1` and deletes no installed file, so no agent is left with a hook
that starts a missing script; correct the file and run it again. What it keeps and reports is in
[Runtime Lifecycle Hooks & Mechanical Gates](./topic--runtime-hooks-and-gates.md), section 4.

The same manifest is what lets a re-install remove a file Along used
to ship without deleting the directory that holds it. A recorded path that is now reached
through a link (a copy install followed by a linked one), or that lies outside the root that
owns it, is never deleted: it is reported as `skipped (linked)` and leaves the record. See
[ADR-2026-09-01--installers-never-delete-what-they-did-not-write](./decisions/ADR-2026-09-01--installers-never-delete-what-they-did-not-write.md).

### Code Intelligence & MCP Decoupling

Code intelligence capabilities (`code-review-graph`) run on-demand directly via command-line execution (`along graph-impact`, `along graph-arch`, `along graph-sync`, `along graph-check`), eliminating background daemon requirements, JSON-RPC stdio pipe stalls, and IDE security approval dialogs.

Historically, `code-review-graph` was registered as an MCP server. By default the installers remove stale `code-review-graph` entries from verified provider configuration files (`~/.claude.json`, `~/.cursor/mcp.json`) and clean any legacy entries from `~/.codex/config.toml` and `opencode.json`. To clean them on demand, run:
```bash
python scripts/configure_mcp.py --clean
```
When opting into MCP registration for existing servers (`code-review-graph` via `-RegisterMcp` / `--register-mcp`, or `along-webdev` via `--server along-webdev`), only verified targets (`claude` at `~/.claude.json` and `cursor` at `~/.cursor/mcp.json`, both `verified: True` using the `mcpServers` JSON layout) are written by default; unverified targets (`codex`, `opencode`, `antigravity`, `dsh`, `pi`) are printed unless `--include-unverified` is passed (and `pi`, which uses skills/CLI/TypeScript extensions rather than built-in MCP config, is always skipped):
```bash
python scripts/configure_mcp.py --provider cursor --cursor-home ~/.cursor --server along-webdev
```
If legacy configuration entries are present, they are inert and can be cleaned without impacting CLI code-intelligence workflows.

### Windows Git Concurrency & Index Handling

When running rapid AI coding agents (such as Google Antigravity, Claude Code, Codex, or Cursor) on Windows, tools generate multiple file modifications in quick succession (< 500ms).

#### The Problem on Windows NTFS
By default, Git commands attempt to replace `.git/index` by writing to `.git/index.lock` and atomically replacing `.git/index` via Windows `ReplaceFileW`. If another process (such as Windows Defender, Search Indexer, or an IDE file watcher) has `.git/index` open for reading, NTFS sharing constraints cause `ReplaceFileW` to fail or get interrupted, leaving `.git/index` truncated to 0 bytes:
```text
fatal: .git/index: index file smaller than expected
```

#### Safe Mitigations
1. **Exclude `.git` from Antivirus and Search Indexing**:
   Add the repository root or `.git` directory to Windows Defender and Windows Search exclusion lists. Background file scanners are the primary source of file locking collisions during Git atomic replacements on NTFS.

2. **Self-Healing Index Recovery**:
   If `.git/index` becomes corrupted or truncated to 0 bytes due to an external lock collision, Along automatically executes index self-healing via `git read-tree HEAD` or `git reset` to restore the index without data loss.

3. **Avoid Disabling Stat-Cache Flags**:
   Do not set `GIT_OPTIONAL_LOCKS=0` or `diff.autoRefreshIndex false`. While intended to prevent lock contention during read operations, these flags disable Git stat-cache refresh on Windows, causing clean files to be falsely reported as modified (`" M"`) whenever file timestamps change.

#### Line Ending Normalization & `.gitattributes`
To eliminate conversion warnings and CRLF/LF diff noise on Windows:
1. **Repository-Managed Line Endings**:
   `.gitattributes` defines exact line endings per file class: `eol=lf` for Markdown, Python, JSON, YAML, Shell, and text files; `eol=crlf` strictly for `.ps1` and `.bat`.
2. **Recommended Git Configuration**:
   Set `git config core.autocrlf false` in the repository so Git relies strictly on `.gitattributes` rather than performing unprompted system-wide CRLF conversions.
3. **Working Tree Normalization**:
   If cloning onto a Windows environment with pre-existing CRLF drift, renormalize via:
   ```bash
   git add --renormalize .
   ```

---

## 2. Python Runtime & Dependencies

The engines behind the skills need one third-party package, `ruamel.yaml`, to read and
write entity front-matter. Everything else is standard library.

```bash
# Recommended: install the toolchain with uv (creates an isolated environment)
uv tool install actdim-along

# Working inside this repository: initialize local .venv and install alongkit in editable mode
along dev-env

# Working inside this repository: uv resolves the environment from pyproject.toml
uv run python .along/scripts/test.py -q

# Running tests with pattern filter or pytest-style node selectors:
python .along/scripts/test.py -k <pattern>
python .along/scripts/test.py tests/test_x.py::TestClass::test_method

# Running tests directly via pytest:
uv run pytest -q tests/test_x.py

# No uv, no install: add the dependency to the active interpreter
python -m pip install "ruamel.yaml>=0.18"
```

An engine invoked directly as `python scripts/along_exec.py ...` or
`python ~/.along/bin/along_exec.py ...` checks for the dependency itself: if it is missing
and `uv` is on `PATH`, the engine re-executes once under `uv run` and continues. If `uv` is
absent it exits with code 2 and the two commands above, rather than a traceback.

Why a dependency at all: front-matter is YAML because tools that are not Along read it, and
a hand-rolled parser silently dropped block sequences and emitted blocks that no strict YAML
reader accepts. See [ADR-2026-09-01--frontmatter-on-ruamel-yaml](./decisions/ADR-2026-09-01--frontmatter-on-ruamel-yaml.md).

The dashboard (`/along-dash`) additionally needs FastAPI, Uvicorn, Pydantic, and Rich,
declared as the `dash` extra and resolved automatically by `uv run scripts/along_dash.py`.

### The full suite on Linux, from any machine

`docker/run-tests.sh` runs the suite in a throwaway Linux container without touching the
checkout (mount it read-only):

```bash
docker run --rm -v "<checkout>:/src:ro" python:3.12-slim bash /src/docker/run-tests.sh -q
```

The script copies the checkout to a scratch folder inside the container (no `.git`,
`node_modules`, virtual environments, worktrees or session state), makes a throwaway git
repository there, installs the test dependencies CI uses (`.github/workflows/tests.yml`)
into a virtual environment and runs `.along/scripts/test.py` with the arguments it was given
(test files, `-q`, `-k <pattern>`). It needs bash, tar, Python 3.11+ and access to PyPI; git
is installed with `apt-get` when the image lacks it and the container runs as root.
`ALONG_TEST_KEEP=1` keeps the scratch folder.

A clean image is the closest to CI. In the `along-autonomous` image one test fails by
design of the image: `test_runtime_clis_are_not_on_the_suite_path`, because the image
installs the agent CLIs into `/usr/bin` next to git.

### Test isolation

The test runner (`.along/scripts/test.py`) and raw `pytest` sessions (`tests/conftest.py`)
start a shared run-scoped fixture via `alongkit.testenv.start_run()`:

- Each run creates one temporary root directory (`along-test-run-*`) under the system temp
  dir and exports `ALONG_TEST_RUN_ROOT` so child processes and pytest-xdist workers reuse it
  without creating extra roots. `start_run()` also creates `<run_root>/tmp`, redirects `TMP`,
  `TEMP`, `TMPDIR`, and in-process `tempfile.tempdir` into it, restores the saved values for
  the owner in `finish_run()`, and sweeps `along-test-run-*` directories older than 24 hours
  from the original system temp dir when starting as owner.
- `ALONG_HOME` is pointed at `<run_root>/along-home` (empty and writable by default), so
  diagnostics, events, and reports never touch the developer's real `~/.along`. The runner
  never reads, copies, or stats `~/.along`, and removes the run root in `finally` when it
  owns it (clearing read-only bits such as `.git/objects` via `rmtree_robust`).
- PATH matches CI: `tests/conftest.py` removes the directories that hold an agent CLI (`claude`,
  `codex`, `opencode`, `pi`, `dsh`, `antigravity`, `agy`) or a global `along` from `PATH` for the
  suite, keeping the interpreter's and git's directories. A test that needs a runtime binary
  stubs it (`--binary`, `service_config.resolve_runner_binary`). Set `ALONG_TEST_KEEP_RUNTIMES=1`
  (or `ALONG_LIVE_LLM_TESTS=1`) to keep them for a live run.
- The host's Along install stays out: `start_run()` removes `ALONG_ENGINE_DIR`,
  `ALONG_HOOK_SCRIPT` and `ALONG_CONTAINER` (`testenv.HOST_ENGINE_ENV_VARS`; the container
  image sets all three) and `finish_run()` restores them for the owner.
- No dependence on `uvx`: `start_run()` writes a stand-in for each program in
  `testenv.HOST_STUBS` (`uvx`) into `<run_root>/host-stubs` and puts that folder first on
  `PATH`. The stand-in answers every call with exit code 0 and no output, so `along doctor`
  in a test gives the same answer with or without uv, offline, and without waiting for a
  package download. A test about a missing or failing `uvx` patches it itself.
- Tests should allocate per-test temp directories and homes through `tests/hermetic.py`:
  - `hermetic.temp_dir(self, name)` creates an `along-test-<name>-*` directory outside
    `REPO_ROOT` and registers `addCleanup(hermetic.rmtree, path)` immediately so failed
    tests and failed `setUp` calls still clean up.
  - `hermetic.along_home(self, seed_from=None)` creates a per-test writable `ALONG_HOME`
    under `temp_dir(self, "home")`, restores `ALONG_HOME`, and clears the `hostconfig` cache.
  - `hermetic.HermeticTestCase` provides `self.tmp(name)` and `self.home(seed_from=None)`.
  - `hermetic.make_repo_fixture(..., test=self)` uses the `along-test-fixture-` prefix and
    registers cleanup on `test`.
  - `hermetic.rmtree` aliases `alongkit.testenv.rmtree_robust`.
- Leak check: `testenv.finish_run(run)` returns `RunReport(leftovers, removed)`. In both the
  unittest and pytest-xdist paths, `.along/scripts/test.py` reports leftover `along-test-*`
  directories as `[Error] Leak check:` and fails a passing run with exit code 1. Leftovers
  with legacy prefixes print a `[Notice]` and are removed with the run root.
- Legacy ratchet: `test_04_temp_cleanup_uses_hermetic_helper` in
  `tests/test_zz_hermetic_suite.py` blocks new `shutil.rmtree(..., ignore_errors=True)` calls
  outside the shrinking `LEGACY_RMTREE_IGNORE_ERRORS` allowlist.
- To inspect or remove old suite temp directories already left on a developer machine (older
  than 24 hours, suite prefixes only, never matching bare `along` or following symlinks):
  ```bash
  python .along/scripts/test.py --clean-temp
  python .along/scripts/test.py --clean-temp --yes
  ```
- `alongkit.diagnostics` resolves paths at call time, stamps incidents recorded while
  `ALONG_TEST_RUNNER` is set with `metadata.environment = "test"`, and refuses to record
  into the default real `~/.along` when `ALONG_TEST_RUNNER` is set without `ALONG_HOME`.
- `alongkit.hooks.config.record_audit_entry` refuses to write `.along/diagnostics/hooks_audit.jsonl`
  into the Along checkout itself while `ALONG_TEST_RUN_ROOT` is set.
- To inspect or remove historical synthetic incidents from a developer host manually:
  ```bash
  along feedback clear --synthetic --dry-run
  along feedback clear --synthetic
  ```

---
## 3. Bootstrapping a New or Existing Repository

To initialize Along in any repository:
```bash
# Inside the repository root, run:
along init
```
*(Or invoke `/along-init` directly inside your AI agent prompt: the skill runs `along init` and then does the judgment steps.)*

### What `along init` Configures:
1. `AGENTS.md`: Generates the root protocol context with the managed `ALONG-PROTOCOL v4.9.1` block (a short REF block in a nested folder of the same git repository; a hand-written file keeps its text under `## Project specifics`). The block is a small core (state locations, issue anchoring, gates) rendered for the active gate strictness profile.
   - `.along/PROTOCOL.md`: the managed on-demand protocol reference (completion checklist, documentation routing tree, merge rules, along-team routing, full rule wording) the core points to; refreshed on every `along init` / `along update`, written only at a FULL root.
2. `CLAUDE.md`: Scaffolds the standard `@AGENTS.md` import line.
3. `.cursor/rules/along.mdc` (at non-nested architecture roots; skipped in nested `REF` contexts): Scaffolds a create-only Cursor MDC pointer rule (`description`, `globs: "*"`, `alwaysApply: true`) pointing to `AGENTS.md`, `.along/ISSUES.md`, `.along/CONSTRAINTS.md`, `.along/PROTOCOL.md`, `docs/INDEX.md` / `along kb-search`, and canonical `along` CLI workflows. Re-running `along init` never overwrites an existing `.cursor/rules/along.mdc` or unrelated files under `.cursor/`.
4. `.gitattributes`: Configures `merge=union` for `.along/HISTORY.md` and `.along/DECISIONS.md` to prevent merge collisions across branches.
5. `.along/`: Creates the persistent repository memory skeleton (`ISSUES/`, `DECISIONS/`, `MILESTONES/`, `SESSIONS/`, `docs/`; `GLOSSARY.md` and the `VISION.md` skeleton at the repository root - a nested context under a FULL ancestor creates them on first use).
6. `VISION.md`: A root `VISION.md` is moved into `.along/VISION.md` (or merged under a `needs-restructure` marker the agent resolves); there is never a second copy.
7. Pipeline: rule packs (`along rules attach`), git merge drivers (`along git setup`), runtime hooks (unless `--no-hooks` is passed, consumer repositories purge stale local hooks, install/refresh global default hooks excluding opt-in Cursor global hooks, and reconcile commit attribution; only the Along dev repo installs local `along hook install --runtime all`), and migration (`along migrate --apply`).

The agent then works through the report's `AGENT ACTIONS` (imported VISION section, root notes such as `ROADMAP.md`, `## Project specifics`) and, on a re-run, asks the `RE-RUN QUESTIONS`. See [Along CLI Command Reference](./topic--cli-reference.md).

---

## 4. Repository Lifecycle Runners (`.along/scripts/`)

Along establishes a unified interface for project lifecycle operations via `.along/scripts/`. This allows AI agents to build, test, run, and bump versions across any technology stack without requiring custom prompt tuning.

```mermaid
flowchart LR
    AGENT["AI Agent Command (/along-test)"] --> ROUTER["along_exec.py Router"]
    ROUTER --> CHECK{"Custom .along/scripts/ hook exists?"}
    CHECK -->|Yes| CUSTOM[".along/scripts/test.py (Hook)"]
    CHECK -->|No| DETECT["Auto-Detect Stack (npm, cargo, dotnet, pytest)"]
    DETECT --> RUNNER["Execute with Quiet Flags (-q, -v q)"]
    CUSTOM --> RUNNER
```

### Standard Lifecycle Commands:

| Command | Canonical Script | Fallback Stack Auto-Detection | Purpose |
| :--- | :--- | :--- | :--- |
| `/along-build` | `.along/scripts/build.py` | `npm run build` \| `cargo build` \| `dotnet build` \| `python -m build` | Compiles source artifacts. |
| `/along-test` | `.along/scripts/test.py` | `pytest -q` \| `npm test` \| `cargo test -q` \| `dotnet test -v q` | Executes unit tests with quiet flags. |
| `/along-dev` | `.along/scripts/dev.py` | `npm run dev` \| `cargo run` \| `dotnet run` \| `python main.py` | Starts local development server. |
| `/along-version-bump` | `.along/scripts/bump_version.py` | Node `package.json` \| Python `pyproject.toml` \| Rust `Cargo.toml` \| .NET `*.csproj` | Bumps version and orchestrates release. |
| `/along-dep-scan` | `.along/scripts/dep_scan.py` | Node `package.json` \| Python `pyproject.toml` \| Rust `Cargo.toml` \| .NET `*.csproj` \| Go `go.mod` | Discovers dependencies and AI instruction rules. |

### Polyglot Hook Selection & Security

Lifecycle hooks are not limited to Python. Along detects the file extension and selects the appropriate interpreter:

| Extension | Runtime / Interpreter | Invocation Pattern |
| :--- | :--- | :--- |
| `.py` | Current Python runtime | `[sys.executable, script_path, *args]` |
| `.sh` | Bash shell | `[bash, script_path, *args]` |
| `.ps1` | PowerShell Core / Desktop | `[pwsh, -NoProfile, -File, script_path, *args]` |
| `.bat`, `.cmd` | Windows Command Processor | `[cmd.exe, /c, script_path, *args]` |
| (binary) | Direct executable | `[script_path, *args]` |

Every invocation enforces `shell=False` and passes command arguments as pre-split lists (`argv`). This guarantees that argument spaces, quotes, and shell metacharacters arrive in the child process without shell injection vulnerabilities.

### Zero-Config Auto-Synthesis & Status Tags

When an AI agent runs `/along-test` or `/along-build` in a repository that lacks `.along/scripts/`:
1. Along scans repository manifests to identify the active ecosystem (Node.js, Rust, .NET, Python, Go).
2. If recognized, Along synthesizes a verified hook file (e.g. `.along/scripts/test.py`) with quiet flags (`-q`, `-v q`) and writes a `# Status: verified` header tag. Node gets `npm test` only when `package.json` has a `test` script, and no `--silent` (the test gate counts executed tests from the runner summary).
3. If the ecosystem cannot be inferred, Along generates a safe template marked `# Status: unconfigured`, prompting the developer or agent to customize the command.

For tests specifically, both `along test` and the shared test gate (`along wrap`, `along commit`, `along version-bump`) use one resolver (`lifecycle.resolve_test_runner()`):
- **Workspace delegation**: A hand-written hook (`.along/scripts/test.*` without the `# Auto-generated by Along for` marker) always wins. Otherwise, if `repo.workspace_root_of()` finds an enclosing workspace root in the same git repository (stopping at `.git` boundaries), Along delegates to the nearest enclosing hook or skips (`skipped` in the test gate, exit `0` in `along test`) without synthesizing a hook in the child package. An auto-generated hook inside a workspace member is ignored with a one-line notice and never deleted. Intentional subprojects (`subproject.intentional: true`) are not exempt from workspace delegation.
- **Pytest detection**: `detect_test_candidates()` checks `pyproject.toml` / `setup.py` or `tests/test_*.py` and prefers `<python> -m pytest -q` before `<python> -m unittest discover -s tests -p "test_*.py"` when pytest is configured (`[tool.pytest.ini_options]` in `pyproject.toml`, `pytest.ini`, root or `tests/` `conftest.py`, or `pytest` listed in `pyproject.toml` dependencies) or importable by that `<python>`, without requiring `pytest` on `PATH`.
- **Project interpreter**: `<python>` is the project's own (`lifecycle.project_python()`): the active virtual environment, else `<repo>/.venv`, else `python3` / `python` on `PATH` (`python` / `py` on Windows). Along's runtime environment `~/.along/venv` is never used, because it has none of the project's packages. If pytest is configured and this interpreter lacks it, `along test` stops with `<python> cannot import 'pytest'` and the install command; it does not fall back to unittest.
- **Generated hooks hold no interpreter path**: `.along/scripts/test.py` stores the token `{python}` and finds the interpreter at run time in the same order, so the committed file works on every machine. A generated hook of an older version that starts a fixed path (`/home/<user>/.along/venv/bin/python`) is rendered again on the next test run, with one printed line. Hand-written hooks are never changed.
- **0-test fallthrough**: For `detected` candidates only (explicit hooks are never second-guessed), if a candidate exits `0` with `0` executed tests, Along prints `-> <cmd>: 0 tests discovered; trying <next>` and tries the next candidate. No-tests failure/skip handling applies only when every candidate executes `0` tests.

### Test Policy (`verify`)

The wrap / commit / bump test gate follows the effective `verify` policy resolved for the active context and issue:

```yaml
version: 1
verify:
  tests: required
  scopes:
    api: ["src/api/**", "tests/api/**"]
    web: ["src/web/**", "tests/web/**"]
```

#### Policy Levels & Precedence

1. **Repository Level** (`.along/config.yaml`):
   - `tests: "required"` (default): automated tests must run and exit code 0.
   - `tests: "none"`: requires `reason` and `tracked_by` pointing to an existing issue. Declared `checks` (`build`, `lint`, `typecheck`) run instead.
   - `scopes`: mapping of scope names to path globs for targeted test runs.
2. **Issue Level** (YAML frontmatter in `.along/ISSUES/<type>--<slug>.md`):
   - `verify: {tests: required | affected | scoped | none, scope: "<name>", reason: "...", tracked_by: "...", checks: []}`
   - `affected`: runs tests targeting attributed files. Falls back to `full` if no attributed files exist.
   - `scoped`: runs tests for the named scope declared in repository `verify.scopes`.
   - `none`: requires `reason` and `tracked_by` (except spikes, which are exempt from `tracked_by`).
   - Every mode other than `required` requires `reason`.
3. **Plan Approval Snapshot**:
   - The issue-level verify policy takes effect **only** when snapshotted during `along plan approve`.
   - Manual edits to the issue frontmatter after plan approval trigger a drift warning; the gate uses the approved snapshot until the plan is re-approved.
   - Effective precedence: approved issue plan snapshot > repository config > default (`required`).

#### Runner Contract & Scoping

The test runner passes execution context to `.along/scripts/test.py` via environment variables:
- `ALONG_TEST_MODE`: `full | affected | scoped`
- `ALONG_TEST_SCOPE`: scope name from `verify.scopes`
- `ALONG_ATTRIBUTED_FILES`: path to file listing repo-relative paths of modified files

#### Target-Repository Guidance

- **Choosing Mode**: Use `required` for broad changes; use `scoped` for isolated modular components declared in `verify.scopes`; use `affected` for targeted incremental updates; use `none` on spikes or early prototypes tracked by debt issues.
- **Scoped `test.py`**: In `.along/scripts/test.py`, inspect `os.environ.get("ALONG_TEST_MODE")` and dispatch to targeted runners or test file paths.
- **AGENTS.md Project Specifics**: Document available test scopes and runner commands in the project specifics section of `AGENTS.md`.

- `along commit` skips the test gate when the change touches only `*.md`, `docs/**`, `.along/**` (not `.along/scripts/`), `llms*.txt` or a version-only `package.json` change.
- `along status`, `along doctor` and dashboard metrics (`verify_policy`) show the effective policy line, e.g. `tests: scoped (api) - <reason> (issue feat--slug)`.

### Typography: checking and repairing

`along sanitize` (or `python scripts/sanitize_typography.py`) reports banned characters
by file and line. It **checks by default and writes nothing**; repairing is an explicit act.

| Invocation | Effect |
| :--- | :--- |
| `along sanitize` | Report findings, exit 1. Nothing is written. |
| `along sanitize --dry-run` | Report findings, exit 0. Nothing is written. |
| `along sanitize --write` | Apply the ASCII replacements. |
| `along sanitize --json` | The same report as JSON on stdout, for tooling and CI. |
| `along sanitize --include-data` | Also scan `.json`, `.yaml`, `.yml`, `.toml`. |
| `along sanitize --exclude '<glob>'` | Skip matching paths; `.alongsanitizeignore` in the repository root does the same, one glob per line. |

Scope is `.md`, `.py`, `.sh`, `.ps1`, `.bat`; hidden directories such as `.along/` are
included; localized resource directories (`locales/`, `i18n/`, `translations/`, ...) are
never scanned. A file that is not valid UTF-8 is skipped and reported, and existing line
endings are preserved, so a CRLF `.ps1` stays CRLF. See
[ADR-2026-09-01--typography-rule-scope](./decisions/ADR-2026-09-01--typography-rule-scope.md).

### Repository Diagnostics, Health & Token Budgets

Along provides terminal utilities for inspecting repository state, verifying protocol adherence, and guarding context budgets:

- **`along status`**: Quick terminal overview of repository health, active issues, and recent sessions.
- **`along doctor [--entities] [--issues] [--docs]`**: Comprehensive repository health check validating directory structure, `.gitattributes`, ADR headers, entity DAG dependencies (`--entities`), issue template placeholders and incomplete criteria (`--issues`), and abandoned documentation stubs (`--docs`). It also reports whether the engine fits the repository and what the installed engine is (see [One Installed Engine](#one-installed-engine)).
- **`along budget [--check]`**: Audits context footprint across root protocol files (`AGENTS.md`, `CLAUDE.md`, `.along/ISSUES.md`, `.along/CONSTRAINTS.md`) against strict limits (7 KB for `AGENTS.md`, measured without its "Project specifics" section; that section has a 4 KB soft limit that only warns), exiting with code 1 on budget breach. Limits are overridable in the `budget` block of `.along/config.yaml`.

For full command syntax, flags, exit codes, and subcommands, see the [Along CLI Command Reference](./topic--cli-reference.md).

### Releasing: gates first, then a transaction

`/along-version-bump [patch|minor|major|<version>]` runs in a fixed order, and the order is
the point: the tests, the typography check, and the Markdown link check all run **before the
first byte is written**, on every invocation. A bump without `--commit` is verified exactly
as strictly as one with it.

| Step | What it writes |
| :--- | :--- |
| 1. Gates | Nothing. Tests, typography check, `along_kb_sync.py --check --strict`. |
| 2. Version | `.along/scripts/bump_version.py` if present, else the detected manifest (`package.json`, `pyproject.toml`, `Cargo.toml`, `VERSION`, or the Along protocol files). |
| 3. Milestone | Front-matter of the milestone in `.along/MILESTONES/` whose `slug` names the version: `status: completed`, `progress_pct: 100`. The body is never touched. |
| 4. CHANGELOG | A `## v<version>` section listing commit subjects since the previous tag. |
| 5. Commit and tag (`-c`) | Stages only the paths steps 2 to 4 wrote, commits `release: v<version>`, creates the annotated tag `v<version>`. `-p` pushes both. |

Steps 2 to 4 are transactional. A failure in any of them, or in staging, restores every file
byte for byte and prints what it put back; the transaction closes once the commit exists,
because past that point a rollback would discard committed work. `--fix-typography` opts
into repairing the findings from step 1 and is itself covered by the rollback. `-n` /
`--no-verify --reason "..."` is the one documented way past the gates; it is a recorded bypass.

A release writes nothing outside the repository. Installing skills for your providers is
`/along-update` or `install.ps1` / `install.sh`, run deliberately.

### Monorepo Workspaces vs Git Submodules in Releases

When managing multi-component projects, the release pipeline behaves fundamentally differently depending on whether components are organized as Monorepo Workspaces or Git Submodules:

#### Monorepo Workspaces (`packages/*`)
In monorepos sharing a single `.git` repository (such as pnpm or npm workspaces):
- `along bump` automatically detects all workspace manifests (e.g. root `package.json` and nested `packages/*/package.json`).
- Version updates, changelog generation, git commit (`release: vX.Y.Z`), annotated git tag, and remote push happen in a single atomic transaction.
- There are no detached commit pointers or distributed push failure risks.

#### Git Submodules (`.gitmodules`)
Git submodules are independent remote repositories. Git fundamentally forbids committing files belonging to a nested `.git` from the parent repository; the parent repository only records a 40-character commit hash pointer.

Because of this distributed architecture:
- **Default root `along bump` does NOT cascade into submodules**: Running `along bump` in the root repository bumps only the root repository. It will not blindly create commits or push tags to foreign submodule remotes.
- **Two-phase release sequence**: If code changed both in a submodule and in the root application:
  1. **Phase 1 (Submodule)**: Finalize the submodule task (`along wrap`) and release the submodule (`along bump patch -cp` inside the submodule). Push the submodule commit and tag to its remote.
  2. **Phase 2 (Root)**: Stage the updated submodule commit SHA in the root repository (`along commit "chore: update submodule pointer"`), then release the root (`along bump patch -cp`).

### Cascading Releases Across Git Submodules (.along/scripts/bump_version.py)

If a project requires Unified / Lockstep Versioning (where changing the root version must automatically cascade the exact same version string, commit, tag, and push across all Git submodules), this behavior must be explicitly implemented via the project hook `.along/scripts/bump_version.py`.

Standard `along bump` delegates to `.along/scripts/bump_version.py` whenever this file exists. The custom hook orchestrates the distributed release:

```python
#!/usr/bin/env python3
"""Custom project version bumper with cascading submodule release."""
import subprocess
import sys
import os

def run(cmd, cwd=None):
    res = subprocess.run(cmd, cwd=cwd, check=True)
    return res.returncode

def main():
    bump_arg = sys.argv[1] if len(sys.argv) > 1 else "patch"
    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))

    # 1. Target submodules requiring lockstep release
    submodules = ["packages/ui-core", "packages/common-api"]

    # 2. Step through each submodule: run tests, bump version, commit, and push
    for sub in submodules:
        sub_dir = os.path.join(repo_root, sub)
        print(f"-> Cascading release to submodule: {sub}")
        # Run submodule along bump with commit and push (-cp)
        # Submodules MUST push immediately so their commit SHA exists on the remote
        run(["along", "bump", bump_arg, "-cp"], cwd=sub_dir)

    # 3. In root repository: stage updated submodule pointers
    run(["git", "add", *submodules], cwd=repo_root)

    # 4. Return new version to Along release engine
    print("4.5.0")
    return 0

if __name__ == "__main__":
    sys.exit(main())
```

> [!WARNING]
> Distributed submodule releases are not atomic across Git remotes. If a network error or test failure occurs midway through a cascading push, already-pushed submodule tags cannot be automatically rolled back without administrative force-pushes. For tightly coupled components released on the same cadence, a Monorepo Workspace is strongly recommended over Git Submodules.

### Continuous Integration

`.github/workflows/tests.yml` triggers on every push to `main`, every pull request and on manual
runs, but its jobs run only when selected (see below):

| Job | What it checks |
| :--- | :--- |
| `select` | Always runs first; resolves which of the jobs below run. |
| `python` | Syntax gate (`compileall`) and `python .along/scripts/test.py -q` on Python 3.11, 3.12, 3.13 x `ubuntu-latest`, `windows-latest`. |
| `gates` | `along gates check --ci` (commit and repository gates), typography gate (`sanitize_typography.py --check`), `along hook verify --strict`, and the Markdown link report (`along_kb_sync.py --check --strict`, report-only until the links into `node_modules` in `docs/topic--dependencies.md` are fixed). |
| `dashboard-ui` | `pnpm install --frozen-lockfile` and `typecheck` for `packages/dashboard-ui`. |
| `docker` | Builds `docker/Dockerfile` and runs `tests/test_docker_image_integration.py` with `ALONG_DOCKER_TESTS=1` (the live-inference class stays skipped). |

**Job selection.** Valid names: `python`, `gates`, `dashboard-ui`, `docker`, and `all` for every job.
Names are separated by commas and/or spaces; an unknown name fails the `select` job. A marker holds
only job names, commas and spaces: bracket text with other characters (a placeholder in angle
brackets, an ellipsis) is not a marker and is ignored with a notice in the `select` log, so a commit
message may describe the syntax. A misspelt name in a real marker still fails.

- **Push and pull request**: only a `[ci: <names>]` marker in the head commit message starts jobs,
  for example `[ci: python, gates]` or `[ci: all]` (case-insensitive; several markers are merged).
  On a pull request the marker is read from the last commit of the branch. Without a marker no job
  runs: routine commits are covered by the local test run before commit and wrap.
- **Manual run**: the `jobs` input decides (default `all`); a commit marker is ignored.

```powershell
gh workflow run tests.yml --ref main -f jobs="python docker"
```

From VS Code (`.vscode/tasks.json`, needs the GitHub CLI `gh`, signed in): **CI: run job on GitHub**
(pick one job or `all`), **CI: run jobs on GitHub (list)** (type several names) and **CI: watch
latest run** (`gh run watch`). Each run task asks for the ref, `main` by default.

A green `Tests` run on the release commit is the precondition for `/along-version-bump`: the
local gates see only one interpreter and one operating system. `.along/config.yaml` names the
release jobs (`release.ci_jobs: [python, dashboard-ui]`): every python matrix cell and
`dashboard-ui` must have run and passed on that commit, and a skipped job counts as not run. So
the commit being released carries the release list `[ci: python, gates, dashboard-ui]`, or you
start that list by hand (`gh workflow run tests.yml --ref main -f jobs="python gates dashboard-ui"`,
or the **release** entry of **CI: run job on GitHub**) and wait for it before bumping; the abort
message prints that command. Any run on the commit counts, a manual dispatch included. `gates`
and `docker` are not release jobs: `docker` stays in `all`, and neither blocks a release when
skipped or red.

### Brand Assets and Diagrams

The emblem, banners and README diagrams are static SVG files with no web fonts and no icon CDN:

| Path | Contents |
| :--- | :--- |
| `docs/assets/brand/` | `along-mark.svg` (emblem), `along-mark-mono.svg` (`currentColor`), `favicon.svg` (tuned for 16-32 px), `along-lockup-{dark,light}.svg` (emblem and wordmark), `banner-{dark,light}.svg`, `social-preview.svg` and `social-preview.png` (1280x640), `extra.css` (docs-site palette). |
| `docs/assets/diagrams/` | `structure-*`, `process-human-*` and `process-daemon-*` in `dark` and `light` variants. |

- **Colors carry meaning**: gold is a human decision, teal is the agent and the gates, violet is
  repository state and docs. Block names match the docs: Agent runtime, Daemon, Gates,
  Knowledge base, Project state, Code graph, Git history, KB search, Verification, WebDev.
- **README and the site share the files**: `README.md` embeds them with `<picture>` (dark or light
  by `prefers-color-scheme`); on the site `hooks/rewrite_links.py` rewrites `src`/`srcset` of those
  tags to site paths. `mkdocs.yml` sets `theme.logo` and `theme.favicon`; the dashboard embeds the
  favicon as a data URI in `packages/dashboard-ui/index.html`.
- **Social preview**: GitHub does not read it from the repository. A maintainer uploads
  `docs/assets/brand/social-preview.png` under the repository's Settings, General, Social preview.
  To regenerate the PNG after changing the SVG, take a 1280x640 headless browser screenshot:
  `msedge --headless=new --window-size=1280,640 --screenshot=social-preview.png social-preview.svg`
  (Chrome takes the same flags).

---

## 5. Day-in-the-Life Developer & Agent Workflow

The standard developer workflow in an Along-enabled repository flows through 6 phases:

```mermaid
sequenceDiagram
    autonumber
    actor Dev as Developer
    participant Agent as AI Agent (Antigravity / Claude)
    participant Protocol as .along/ ISSUES & Memory
    participant Runners as Lifecycle Runners (test / build)
    participant Wrap as along-wrap & along-commit

    Dev->>Agent: "Add rate limiting middleware to auth routes"
    Note over Agent: Phase 1: Intent Heuristics & Issue Anchoring
    Agent->>Protocol: Auto-create .along/ISSUES/feat--rate-limiting-middleware.md
    
    Note over Agent: Phase 2: Autonomous Multi-Agent Execution (/along-team)
    Agent->>Agent: Scout researches auth routes -> Architect creates Living Plan
    loop Step Loop (1..N)
        Agent->>Agent: Implementer applies code edits
        Agent->>Runners: Reviewer runs /along-test & checks AST blast radius
    end

    Note over Dev,Agent: Phase 3: Validation & Committing
    Dev->>Agent: "Commit and wrap up"
    Agent->>Wrap: /along-commit (ASCII validation + Conventional Commit)
    Agent->>Wrap: /along-wrap (Test gate, move issue to done/, update SESSIONS/ and HISTORY.md)
    Agent-->>Dev: Final concise summary
```

### Step 1: Morning Sync & Task Triage
- Launch `/along-dash` to inspect sprint KPIs, active blockers (issues tagged `risk`), and the entity DAG.
- Review active issues in `.along/ISSUES.md` or inspect milestone progress via `along milestone list` and `along milestone show <slug>`.

### Step 2: Task Claiming & Atomic Session Start
- Issue a natural language prompt to the agent (e.g. *"Fix Windows path escaping in CLI"*) or invoke `along start <slug> [--worktree]`.
- The agent infers the issue type (`bug`), creates `.along/ISSUES/bug--windows-path-escaping.md`, and runs `along start <slug> [--worktree]`.
- **Atomic Initialization**:
  - Sets issue `status: in-progress` and updates `updated: YYYY-MM-DD`.
  - Recompiles the active board projection (`.along/ISSUES.md`).
  - Initializes session blackboard in `.along/.session/<slug>/` (`state.json`) and binds the active agent session to the issue.
  - Leaves the session in `phase: planning` (`plan_approved: false`) by default: binding alone does not unlock source edits, which remain blocked by `[gate: require-plan-approval]` until the user explicitly approves the plan (via `ExitPlanMode`, or by drafting directly into `.along/ISSUES/<type>--<slug>/plan.md`, running `along plan draft <slug>`, showing that path, and running `along plan approve <slug>` in place after the user's explicit yes; or `--approved` for scripted runs after a user reply, or automatically when `plan_status: approved` was already logged on this machine). Never keep draft plans in temp or scratch directories.
  - If `--worktree` is specified, provisions an isolated Git worktree at `.along/worktrees/<slug>` with linked dependencies.
- **Mid-Flight Metadata Adjustments**:
  Use `along issue update <slug> [--milestone <m>] [--priority <p>] [--tags <t>]` to adjust issue metadata without manually editing YAML frontmatter.

### Step 3: Execution via `/along-team`
- For S-size tasks (1-2 files): The agent fast-paths edits directly and runs tests.
- For M/L/XL-size tasks: The agent activates the multi-agent sequential state machine, creating a dynamic Living Plan and verifying each step with an independent Reviewer subagent.

### Git Worktree Workspace Isolation (`along worktree`)
For complex or autonomous tasks requiring complete isolation from uncommitted developer work:
- Run with `--worktree` flag (e.g. `/along-team <slug> --worktree` or `along worktree create <slug>`).
- **Environment Readiness Contract** [gate: worktree-env-readiness]:
  - Package dependencies (`node_modules`, `.venv`) are linked via NTFS directory junctions on Windows (`mklink /J`) or symlinks on POSIX (`os.symlink`) without duplicating storage. The linked folders are `node_modules`, `.venv`, `venv` and `env` of the repository root and `packages/*/node_modules`. `venv` and `env` can also be source folders, so they are linked only when git ignores them or they contain `pyvenv.cfg`; otherwise a note says that they were left out.
  - Each link gets an entry such as `/node_modules` in the repository's `info/exclude` (never in `.gitignore`), because a pattern with a trailing slash (`node_modules/`) does not match a symlink. Git reads that file for the primary tree too. `along wrap` and `along worktree remove` also skip these links on their own; a link staged with `git add -f` still counts as a change, because it holds a path of this machine.
  - Untracked configuration files (`.env`, `.env.local`) are copied to the worktree.
  - Ephemeral session blackboards (`.along/.session/<slug>/`) are shared in real time and preserved before teardown.
- **Fail-Fast Policy**: If worktree isolation is requested but environment readiness cannot be satisfied, execution halts immediately in Phase 0.
- **CLI Commands**:
  - `along worktree create <slug> [--branch <name>]`: Provisions `.along/worktrees/<slug>` and links dependencies.
  - `along worktree remove <slug> [--force]`: Safely unlinks junctions (`os.rmdir`) and prunes worktree with Windows lock retry backoff.
  - `along worktree merge <slug> [--squash|--ff]`: Merges worktree branch into current working branch (default: squash-staging without committing; `--ff` fast-forwards; `--ff` and `--squash` are mutually exclusive).
  - `along worktree status [--json]`: Lists active worktrees and environment readiness states.
  - `along worktree gc`: Prunes orphaned worktrees and purges deferred trash directories.
- **Closing a worktree issue (run from the primary repository)**:
  1. Run `along worktree merge <slug>` in the primary repository to squash-stage the changes (or pass `--ff` to fast-forward).
  2. For a squash merge, commit the staged changes with `/along-commit` (refs `#<slug>`). If you run `along wrap` before committing, wrap stops with a message saying the squash-merged changes are staged but not committed.
  3. Run `along wrap <slug>` from the primary repository. Running `along wrap` (even with `--dry-run`) inside `.along/worktrees/<slug>` exits `2` and prints the redirect back to the primary repository; `--force-reason` does not bypass it.

For complete options, flags, and teardown mechanics, see [Along CLI Command Reference: along worktree](./topic--cli-reference.md#along-worktree).

### Step 4: Verification & AST Blast Radius Gate
- Run `/along-test` to ensure zero regressions.
- Execute `/along-graph-check` to trace caller contracts and map affected symbols to `docs/topic--*.md` Knowledge Base articles.

### Step 5: Clean Conventional Commit
- Execute `/along-commit -i <slug> -m "<summary>"`.
- Verifies clean ASCII typography (no em-dashes, no curly quotes) and binds the commit to the active issue.
- The typography gate **reports and aborts**; it does not rewrite the working tree. Findings
  are printed with file and line. Add `--fix-typography` to apply the replacements in the
  same run, or clean them by hand.
- A file that is not valid UTF-8 is skipped and named, never decoded lossily and rewritten.
  See [ADR-2026-09-01--typography-rule-scope](./decisions/ADR-2026-09-01--typography-rule-scope.md).

### Step 6: Session Wrap-Up
- Invoke `/along-wrap` to execute the mandatory completion checklist:
  1. Automated test suite check.
  2. Documentation blast radius sync (`/along-kb-sync`).
  3. Move issue to `.along/ISSUES/done/YYYY/MM/`.
  4. Reconcile `ISSUES.md` projection.
  5. Record work session log in `.along/SESSIONS/<YYYY>/`.
  6. Append history line to `.along/HISTORY.md`.
  7. Purge ephemeral blackboard `.along/.session/<slug>/`.

---

## 6. Writing Tests: the Hermetic Rule

Agents write most of the tests in this repository, so the rule that keeps the suite
trustworthy is stated here as well as in the protocol (a one-liner in the `AGENTS.md` core, the full rule
in Along Protocol Reference (`.along/PROTOCOL.md`)).

**A test must never point an engine at the repository that contains it.** The engines
write: `migrate_protocol.py` normalizes front-matter, sanitizes typography, and rewrites
Markdown links across the whole tree; `along_update.py` regenerates the managed protocol
block; `along_exec.py` creates and moves entities. Three tests used to pass `REPO_ROOT`
straight into those engines, and one of them rewrote a newly created issue file mid-session,
turning `protocol_version: "2.2.8"` into `protocol_version: 2.2.8`. A suite in that state
cannot act as a gate, because "the suite is green" and "the tree is clean" are no longer
simultaneously achievable, and CI cannot tell a real change from test noise.

### How to write one

```python
import hermetic          # tests/hermetic.py

def test_engine_does_the_thing(self):
    with hermetic.repo_fixture(prefix="along-mything-") as fixture:
        res = proc.run_capture([sys.executable, engine_script, fixture])
        self.assertEqual(res.returncode, 0, res.stderr)
```

`hermetic.repo_fixture()` builds a throwaway repository that looks like a current Along
project (`AGENTS.md` with the managed block, `.along/` with one valid entity, an ADR, the
board, and a small `docs/` Knowledge Base) and removes it afterwards. It is deliberately
not a git repository, so nothing a test runs can reach a real index or history. For an
engine that resolves its target from the working directory, such as `along_exec.py`, pass
the fixture as `cwd` instead of as an argument.

Reading live repository content is still allowed and several guards depend on it: the ADR
format guard in `tests/test_kb_search.py`, the entity-status guard in
`tests/test_issue_lifecycle.py`, and the typography and link gates. Those tests open files
read-only and never invoke an engine that writes.

### What enforces it

`tests/test_zz_hermetic_suite.py` runs last (alphabetically, under `unittest discover`) and
holds two gates:

| Gate | What it does |
| :--- | :--- |
| `test_01_working_tree_is_unchanged_by_the_suite` | Snapshots `git status --porcelain -u` at import time and again after the suite, failing on any path that appeared, vanished, or changed status. |
| `test_02_no_test_targets_the_repository_root` | Parses every `tests/*.py` and fails on a command-shaped list literal built with `REPO_ROOT` as an argument, so a regression is caught when it is written rather than when it happens to do damage. |

Run the suite with `python .along/scripts/test.py` (it resolves `ruamel.yaml` through `uv`
when the interpreter lacks it), `uv run python .along/scripts/test.py`, or `npm run test:quiet`
(`-q` / `--quiet` switches to dot output). This runner is the only supported entry point for
this repository: `tests/__init__.py` refuses raw `python -m unittest` and `pytest`, because the
suite needs `ALONG_TEST_RUNNER`, the pre-flight syntax gate, and the resolved dependencies.
The generic test-runner patterns in the `require-plan-approval` gate allowlist (`pytest`,
`python -m unittest`, `npm test`, ...) stay, because they describe consumer repositories, not
this one.
