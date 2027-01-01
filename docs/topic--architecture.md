---
protocol: along
slug: architecture
title: System Architecture & Flow
type: architecture
created: 2026-08-30
updated: 2026-12-08
tags: [architecture, boundaries, multi-agent, blackboard, concurrency, ast, flow, cursor]
sources:
  - path: README.md
    hash: "867dd487c0f32b016b6322430b5104ce1ccdff616a64c6790ab99e7d0950f903"
  - path: dashboard/app.py
    hash: "941999788ef7ef7fe941cfff4a3ac6c7bc4b4e7547ded8970e2adcc66b459f7b"
  - path: skills/along-dash/SKILL.md
    hash: "44a321ec73621cbe06d81d0376b0d301bc1eee64e8e07c51b1e196c1a1903da1"
---

# System Architecture & Flow

ActDim Along (`actdim-along`) is a provider-agnostic agent-context, project memory, and documentation protocol designed to give software repositories a persistent, durable, token-efficient, and human-readable context layer.

---

## 1. System Topology & Architecture

Along operates as a modular, three-layer architecture spanning host AI agent runtimes, repository-native persistent memory, and integrated execution tooling:

```mermaid
flowchart TD
    subgraph HostAgents["Host AI Agent Runtimes"]
        CC["Claude Code (~/.claude)"]
        CX["Codex (~/.codex)"]
        OC["OpenCode (~/.config/opencode)"]
        AG["Antigravity (~/.gemini/config)"]
        CR["Cursor (~/.cursor)"]
        PI["Pi Coding Agent (~/.pi/agent)"]
    end

    subgraph MemoryLayer["Repository Persistent Memory (.along/ & docs/)"]
        AGENTS["AGENTS.md (Root Protocol & Conventions)"]
        ALONG_DIR[".along/ (Living Project State: ISSUES, DECISIONS, SESSIONS)"]
        DOCS["docs/ (Compiled LLM-Wiki Knowledge Base)"]
        EXPORTS["llms.txt & llms-full.txt (.well-known/ or root)"]
    end

    subgraph MultiAgentEngine["Multi-Agent Orchestration & Execution"]
        TEAM["Sequential State Machine (/along-team)"]
        BLACKBOARD[".along/.session/<slug>/ (Ephemeral Blackboard)"]
        LIFECYCLE["Lifecycle Suite (build, test, dev, commit, wrap)"]
    end

    subgraph ToolingAndAST["Tooling & Code Intelligence"]
        CRG["along graph-* CLI (code-review-graph AST Engine)"]
        WIKI_SEARCH["along-kb-search (Fast Multi-Scope Retrieval)"]
        DASH["FastAPI Dashboard + Cytoscape DAG (/along-dash)"]
    end

    CC --> AGENTS
    CX --> AGENTS
    OC --> AGENTS
    AG --> AGENTS
    CR --> AGENTS
    PI --> AGENTS

    AGENTS --> ALONG_DIR
    AGENTS --> DOCS
    DOCS --> EXPORTS
    ALONG_DIR --> TEAM
    TEAM --> BLACKBOARD
    TEAM --> LIFECYCLE
    LIFECYCLE --> CRG
    DOCS --> WIKI_SEARCH
    ALONG_DIR --> DASH
```

---

## 2. Provider Compatibility & Discovery Paths

Along avoids vendor lock-in by utilizing standard agent discovery paths without requiring custom binary daemons:

| Host Agent | Discovery & Context Entry Point | Skills Installation Target | Execution Mechanism |
| :--- | :--- | :--- | :--- |
| **Claude Code** | Reads `CLAUDE.md`, which references `@AGENTS.md`. | `~/.claude/skills/along-*/` | Direct slash commands (`/along-*`) and CLI tools. |
| **Codex** | Reads `AGENTS.md` natively on session initialization. | `~/.codex/skills/along-*/` | Native skill execution and prompt injection. |
| **OpenCode** | Reads `AGENTS.md` and `CLAUDE.md` natively. | `~/.config/opencode/commands/along-*.md` | Flat markdown command declarations. |
| **Google Antigravity** | Reads `AGENTS.md` (or `GEMINI.md`) natively. | `~/.gemini/config/skills/along-*/` | Slash commands, `/goal` autonomy, and CLI tools. |
| **Cursor** | Reads `.cursor/rules/along.mdc` (`alwaysApply: true`, pointing to `AGENTS.md`, `.along/`, and `docs/INDEX.md`) and `AGENTS.md`. | `~/.cursor/skills/along-*/` | Skills, `along` CLI workflows, optional `~/.cursor/mcp.json` (`mcpServers` for `code-review-graph` / `along-webdev`), and optional `.cursor/hooks.json` / `~/.cursor/hooks.json` via `GenericCliAdapter` (advisory by default until hooks are installed). |
| **Pi Coding Agent** | Reads `AGENTS.md` / `CLAUDE.md` natively in workspace root and ancestors. | `~/.pi/agent/skills/along-*/` (or `$PI_CODING_AGENT_DIR/skills/`) | Headless JSONL execution (`PiRunner`: `pi -p --mode json --no-session`) and lifecycle TypeScript extension hooks (`.pi/extensions/along-gates.ts` via `PiAdapter`). |

---

## 3. Nearest Context Boundary & Subproject Localization

### Subproject Boundary Definition (ADR-2026-10-06)

Following [ADR-2026-10-06](./decisions/ADR-2026-10-06--subproject-boundary-is-git-or-explicit-init.md), a subproject context boundary is strictly determined by one of two conditions:
1. **A nested Git boundary**: A directory containing its own `.git` (Git submodule, nested clone, or worktree).
2. **An explicit user initialization**: A directory where the user explicitly executed `along init`.

Package manifests alone (`package.json`, `Cargo.toml`, `*.csproj`, `pyproject.toml`) do **not** establish a subproject boundary. In a monorepo workspace (e.g. `pnpm-workspace.yaml` with a `packages` key, Cargo `[workspace]`, or npm workspaces), all package folders (`packages/*`) belong to the root Along context unless explicitly initialized.

### Monorepo Workspaces vs Git Submodules

Understanding the architectural distinction between Monorepo Workspaces and Git Submodules is essential for proper change management and release orchestration:

| Architectural Dimension | Monorepo Workspaces (`packages/*`) | Git Submodules (`.gitmodules`) |
| :--- | :--- | :--- |
| **Git Repositories** | Single shared `.git` repository. | Multiple distinct `.git` repositories with independent remotes. |
| **Commit Atomicity** | Atomic: A single Git commit can span changes across multiple packages. | Fragmented: Each submodule requires its own independent Git commit; the root records only a commit pointer (SHA). |
| **Context Ownership** | Root `.along/` manages issues and history across packages. | Nearest `.along/`: Each submodule maintains its own isolated `.along/` memory. |
| **Release Flow** | Single release run: `along bump` updates all package manifests in one commit. | Multi-stage orchestration: Submodules must be tested, committed, and pushed to origin before root can update their pointers. |

### Anti-Root Pollution Rule

When true subprojects exist (submodules with independent `.git` or explicit subprojects):
1. **Nearest `.along/` Boundary**: Agents MUST evaluate and write entities (`ISSUES/`, `SESSIONS/`, `DECISIONS.md`, `HISTORY.md`) to the **NEAREST** `.along/` corresponding to the modified files.
2. **Submodule Isolation**: When fixing a defect or adding a feature inside a Git submodule, the issue ticket, ADR, session log, and history line are recorded directly in that submodule's `.along/`.
3. **Parent Orchestration**: The workspace root `.along/` is reserved strictly for whole-solution orchestration, integration tasks, and cross-package architectural ADRs. Parent issues reference subproject issues via canonical keys (e.g. `[pkg-auth:feat--token-refresh]`), never by copying internal history.

---

## 4. Multi-Branch Concurrency & Git File Model

Collaborative software development requires parallel feature branches without merge conflicts on tracking files. Along solves this through a formal distinction between SSOT entities and derived projections:

### Single Source of Truth (SSOT) vs Derived Projections

```mermaid
flowchart LR
    subgraph SSOT["Single Source of Truth (Atomic Files)"]
        I["Atomic Issue Files (.along/ISSUES/<type>--<slug>.md)"]
        S["Session Journals (.along/SESSIONS/<YYYY>/<date>--<slug>.md)"]
        T["Knowledge Base Topics (docs/topic--<slug>.md)"]
    end

    subgraph Projections["Compiled Projections (Derived Views)"]
        IB["Active Issue Board (.along/ISSUES.md)"]
        KI["Knowledge Index (docs/INDEX.md)"]
    end

    I -->|along-issue-sync| IB
    T -->|along-kb-sync| KI
```

1. **Atomic SSOT Files**: Each issue (`.along/ISSUES/<type>--<slug>.md`) and session journal (`.along/SESSIONS/<YYYY>/<date>--<slug>.md`) is an isolated Markdown file with YAML front-matter. Parallel branches create distinct files, resulting in zero Git merge collisions.
2. **Derived Projections & Export Artifacts**: `.along/ISSUES.md` and `docs/INDEX.md` are dynamically compiled views tracked in Git as entry points. Under the **Zero-Manual-Merge Rule**, developers and agents never resolve Git conflicts in projection files manually: accept either version and run `/along-issue-sync` or `/along-kb-sync` to recompile cleanly from source. `along git setup` automates this with custom merge drivers: projections merge as "ours" and `along git sync` recompiles them, and entity files get a 3-way front-matter merge (see [CLI Reference](./topic--cli-reference.md)). Generated dashboards (`.along/dashboard.html`, `.along/DASHBOARD.md`) are untracked export artifacts kept out of Git via `.gitignore`.
3. **Append-Only Linear Merge Driver**: `.along/HISTORY.md` and `.along/DECISIONS.md` are append-only. `.gitattributes` configures `merge=union` for these files, enabling Git to automatically combine appended entries from concurrent branches without conflicts.

---

## 5. Engine Implementation Layer (`scripts/` and `scripts/alongkit/`)

The 22 skills are thin: every one of them dispatches to a Python engine in `scripts/`.
Those engines share one implementation package, `scripts/alongkit/`, introduced in v3.0.0.

Before it existed, the engines were twelve standalone programs with no shared module.
`find_repo_root` had five divergent copies that disagreed on what a repository root is,
front-matter parsing had four, and `subprocess.run` was called at 25+ sites with no shared
convention, which is how one encoding defect reached every engine at once. The demonstrated
cost is recorded in `[bug--adr-retrieval-blind-to-slug-headers]`: the ADR header format
changed in v2.2.0, was updated where ADRs are written and validated, and was missed in the
reader, so ADR search returned zero results in every released version.

| Module | Owns |
| :--- | :--- |
| `alongkit/repo.py` | The installation definition (`is_installed`: Along state, never an `AGENTS.md`), root discovery (installation or `.git`), nearest `.along/` discovery, package doc roots, engine resolution, directory walking and the shared ignore set. |
| `alongkit/frontmatter.py` | The single YAML front-matter reader and writer (`ruamel.yaml`, round-trip). |
| `alongkit/commands/` | Modular command handlers for the CLI router (doctor, lifecycle, gates, ops, telemetry, session, issue). |
| `alongkit/entities/` | Modular entity subsystem (vocabulary, decisions, projections, query, mutation, validation) with backward-compatible `alongkit.entities` facade. |
| `alongkit/proc.py` | Subprocess execution with UTF-8 fixed on both sides of the pipe. |
| `alongkit/markdown.py` | Link parsing, fenced-code tracking, GitHub heading anchors, and link resolution. |
| `alongkit/typography.py` | The forbidden-character table, shared with the quality gate. |
| `alongkit/sanitizer.py` | Which files that table governs, strict reads, the modes, and the JSON report. |
| `alongkit/gates.py` | Pre-commit and pre-release test, typography, and Markdown link gates. |
| `alongkit/transaction.py` | Snapshot and byte-exact rollback around a multi-file mutation. |
| `alongkit/migration.py` | Collision policy, on-disk backup, and the dry-run plan behind the migration engine. |
| `alongkit/semver.py` | Version parsing, increments, comparison. |
| `alongkit/version.py` | The protocol version constant, declared exactly once. |
| `alongkit/bootstrap.py` | Dependency resolution for a directly invoked engine. |
| `alongkit/cli.py` | The `along` console entry point, which delegates to the `along_exec.py` router. |

### Front-matter and the runtime dependency

Front-matter is YAML because tools that are not Along read it: GitHub, static site
generators, `gray-matter`. The engines therefore use a real YAML implementation rather than
a bespoke parser. `ruamel.yaml` is chosen over `pyyaml` because round-trip mode preserves
comments, key order, and quoting style, which is what makes editing a file the user owns
safe. Reads are strict and refuse a block they cannot understand; edits name individual
keys and leave every other line byte-identical.

See [ADR-2026-09-01--frontmatter-on-ruamel-yaml](./decisions/ADR-2026-09-01--frontmatter-on-ruamel-yaml.md) and
[ADR-2026-09-01--shared-engine-package](./decisions/ADR-2026-09-01--shared-engine-package.md).

### The typography rule: what it governs, and who may rewrite

Two modules, deliberately split. `alongkit/typography.py` is the character table and a
pure string transformation; it never opens a file. `alongkit/sanitizer.py` owns every
decision that touches a user's disk.

| Question | Answer |
| :--- | :--- |
| Which files? | `.md`, `.py`, `.sh`, `.ps1`, `.bat`. Data files (`.json`, `.yaml`, `.yml`, `.toml`) only with `--include-data`. Localized resource directories (`locales/`, `i18n/`, `translations/`, ...) never. |
| Which directories? | All of them, hidden included, so a byte order mark in `.along/**` is finally visible. Excludable per repository with `.alongsanitizeignore` or `--exclude`. |
| Who may write? | Only an explicit `--write` (standalone) or `--fix-typography` (commit, release). The gates verify and abort. |
| What about a file that is not UTF-8? | Skipped, reported by path with the decode reason, left byte-identical. Never decoded lossily and rewritten. |
| What about line endings? | Preserved verbatim. Nothing parses `.gitattributes`, because preserving what a file already uses cannot contradict it. |
| What do callers consume? | `sanitizer.Report` (`--json` on stdout, human output on stderr), never printed text. |

The previous implementation did the opposite of each row and ran that way unattended
before every commit and every release. See
[ADR-2026-09-01--typography-rule-scope](./decisions/ADR-2026-09-01--typography-rule-scope.md).

### Gates precede mutations, and mutations roll back

A gate that reports after the fact is not a gate. The release engine used to bump the
version, rewrite the tree with the sanitizer, flip the milestone to `completed`, and
regenerate the dashboard, and only then run the tests - and only when `--commit` was
passed. When they failed it printed "Release aborted" and exited over a tree that was
already half-released, with nothing to undo it.

Two rules follow, and `[bug--release-engine-mutates-before-tests-and-reinstalls-globals]`
records what each of them cost:

1. **Every gate runs on the untouched tree, unconditionally.** Tests, the typography check,
   and the Markdown link check all run before the first byte is written, whatever flags the
   invocation carries. `--no-verify` is the single documented way past them.
2. **Every mutation is recorded.** `alongkit/transaction.py` snapshots a file's exact bytes
   (or its absence) before anything writes to it. On failure the transaction restores each
   one and names it; a mutation it cannot undo - a project's own
   `.along/scripts/bump_version.py` writing paths the engine cannot see - is reported
   rather than assumed away. The transaction closes at the git commit, past which a
   rollback would destroy committed work instead of repairing anything.

The release also stages only the paths it wrote, rather than `git add -A`, and touches no
machine-global state: it used to finish by running `install.ps1 -Target all`, which then
deleted and recreated `~/.claude/rules`. Installing no longer deletes that directory
either; see the next section.

### An installer never deletes what it did not write

Both installers copied their artifacts over a destination they had just removed
(`Remove-Item -Recurse -Force ~/.claude/rules`), which took the user's own rule files with
it on every run. The delete existed to stop superseded files accumulating, so it is
replaced by knowledge rather than by force: `install_manifest.py` records every path an
install wrote into `~/.along/install-manifest.json`, and the next run removes, by name,
only the files the previous install wrote and this one no longer ships. The same record is
what `-Uninstall` / `--uninstall` reads, after it has taken Along's runtime hooks out of the
provider settings.

The layout itself is described once, in `alongkit.install.planned_files`, and both
installers are measured against it end to end, so `install.sh` cannot again ship without
the rule packs the way it did for months. Code intelligence tools (`code-review-graph`)
execute directly via CLI (`along graph-*`), bypassing stdio IPC serialization overhead
and IDE authorization dialogs, while legacy MCP registration is decoupled and managed
via `configure_mcp.py --clean`. When opting into MCP registration for existing servers
(`code-review-graph` via `--register-mcp` or `along-webdev` via `--server along-webdev`),
Claude Code (`~/.claude.json`) and Cursor (`~/.cursor/mcp.json`) are the verified
`mcpServers` JSON targets; unverified provider configs are reported unless
`--include-unverified` is supplied.

### A migration merges; it does not choose a winner

The same failure in a different shape. The migration engine moved legacy `.agents/`
content onto `.along/` by deleting the destination first, so a repository that held both -
a partial migration, or two branches migrating separately - lost the newer `DECISIONS.md`
and `HISTORY.md`. Both are append-only by protocol, so nothing could bring them back.

`alongkit/migration.py` makes the destination untouchable. On a collision the file class
decides: append-only files are union-merged the way `.gitattributes` already merges them
across branches, derived projections keep the destination and drop the legacy copy for
recompilation, and anything else keeps the destination with the legacy copy preserved
beside it as `<name>.legacy.md`. Before the first change the state directories are copied
to `.along/.migration-backup/<timestamp>/` (machine-local state excluded, newest 5 snapshots
kept), and the copy ignores itself so it never enters history.

Where the release engine needs an in-memory transaction - undo everything, the tests
failed - a migration needs the opposite: a durable copy that outlives the process, because
it is meant to be run, inspected, and re-run. What the two share is the rule that produced
both defects: an operation that writes before it is sure, and cannot be undone, has no
business being unattended. Which is why the migration is a dry run for every caller that
is not a human at a terminal, and why installing no longer migrates at all. See
[ADR-2026-09-01--migration-never-deletes-a-destination](./decisions/ADR-2026-09-01--migration-never-deletes-a-destination.md).

### Three invocation paths, one package

```mermaid
flowchart TD
    A["along <subcommand> (console script)"] --> R["along_exec.py (router)"]
    B["python scripts/along_exec.py (source checkout)"] --> R
    C["python ~/.along/bin/along_exec.py (global file copy)"] --> R
    R --> K["alongkit (shared implementation)"]
    K --> D{"ruamel.yaml importable?"}
    D -->|Yes| E["Run"]
    D -->|No| F["alongkit.bootstrap re-executes under `uv run`"]
    F --> E
```

Python places the running script's own directory on `sys.path`, and the installers copy
`alongkit/` next to the engines, so `from alongkit import ...` resolves in a flat
`~/.along/bin/` install with no path manipulation and no package install. When the
interpreter lacks `ruamel.yaml`, `alongkit.bootstrap` re-executes the engine under
`uv run` once; if `uv` is absent it exits with an actionable message rather than a
traceback. For the comprehensive reference of console subcommands, options, and exit codes, see [Along CLI Command Reference](./topic--cli-reference.md).

### Structural guards

Two tests keep the duplication from growing back
([tests/test_alongkit.py](../tests/test_alongkit.py)):

- no name may be defined at module level in two different engines;
- no engine may redefine a name the shared package already owns.

A third asserts that an engine still runs from a flat directory copy, and a fourth that
both installers carry the package.

A fifth structural gate enforces clean exception handling (`alongkit.gates.exception_handling_gate`),
verifying via AST analysis that zero bare `except:` or swallowed generic `except Exception: pass`
clauses exist across `scripts/` and `dashboard/`. Internal engine errors and skipped entity files
are systematically reported and recorded through centralized telemetry in `alongkit.diagnostics`
(`try_record_incident`). See [ADR-2026-09-09--error-handling-and-failure-visibility](./decisions/ADR-2026-09-09--error-handling-and-failure-visibility.md).

Two more guard the suite itself
([tests/test_zz_hermetic_suite.py](../tests/test_zz_hermetic_suite.py)): the working tree
must be byte-identical before and after a run, and no test may build an engine command
line whose target is the repository root. Engines write, so a test that passes the real
root can rewrite project memory mid-session; fixtures come from
[tests/hermetic.py](../tests/hermetic.py). See
[Writing Tests: the Hermetic Rule](./topic--setup-and-workflow.md).

---
## 6. End-to-End Human & Developer Workflow

The lifecycle of a task in Along follows a structured, low-friction flow designed to eliminate administrative burden for the developer:

```mermaid
sequenceDiagram
    autonumber
    actor Human as Developer / User
    participant Agent as Host AI Agent
    participant Memory as .along/ ISSUES & Blackboard
    participant Team as Multi-Agent Engine (along-team)
    participant Verify as Reviewer & Code Graph CLI
    participant Commit as along-commit & along-wrap

    Human->>Agent: "Implement JWT refresh token rotation"
    Note over Agent: Intent Heuristics Auto-Detects New Feature
    Agent->>Memory: Auto-create .along/ISSUES/feat--jwt-refresh-token.md
    Agent->>Team: Launch /along-team (Adaptive Sizing)
    Team->>Team: Scout (Research) -> Architect (Living Plan)
    loop Each Step in Living Plan
        Team->>Team: Implementer executes isolated code edits
        Team->>Verify: Reviewer runs tests, checks diff & blast radius
        Verify-->>Team: PASS / Feedback Loop
    end
    Agent->>Commit: /along-commit (ASCII Cleanliness + Conventional Commit)
    Agent->>Commit: /along-wrap (Session log, move to done/, update ISSUES.md)
    Agent-->>Human: Present concise executive summary
```

1. **Intent Recognition (Zero-Friction Tracking)**: Natural developer prompts ("Build feature X", "Fix bug Y", "Investigate library Z") automatically trigger the creation of typed issues (`feat`, `bug`, `spike`; a blocker is an issue tagged `risk`) in `.along/ISSUES/` without requiring manual file management.
2. **Mandatory Issue Anchoring**: All non-trivial code modifications must bind to an active issue in `.along/ISSUES/` with `status: in-progress`.
3. **Autonomous Execution**: The agent executes the task via `/along-team` or direct fast-path.
4. **Verification Gate**: Automated tests, file integrity audits, and AST blast radius checks are executed before finalizing changes.
5. **Issue-Linked Commits**: `/along-commit` checks typography (clean ASCII) and formats Conventional Commits linked directly to the issue slug.
6. **Session Wrap-Up**: `/along-wrap` moves finished issues to `.along/ISSUES/done/YYYY/MM/`, reconciles `ISSUES.md`, records `.along/SESSIONS/`, and appends to `HISTORY.md`.

---

## 7. Deep Architectural Rationale: Multi-Agent State Machine vs Single-Agent Linear Execution

A core architectural decision in Along is the deployment of a **Sequential Multi-Agent State Machine** (`/along-team`) instead of unconstrained single-agent linear execution.

### Why Single-Agent Linear Execution Fails on Complex Tasks

When a single LLM agent attempts to research, plan, write code, run tests, and review its own output in a single continuous conversation context, it inevitably succembers to three fundamental failure modes:

1. **Prompt Pollution & Context Saturation**:
   - Running terminal searches, directory listings, and build outputs dumps thousands of raw tokens into the context window.
   - By the time the agent reaches the implementation phase, the prompt is saturated with irrelevant tool noise, degrading the model's reasoning capabilities and causing context truncation.
2. **Author Bias & Hallucinated Test Passes**:
   - The same agent instance that wrote the code has severe confirmation bias. When verifying its own changes, it routinely overlooks edge cases, ignores unhandled exceptions, and accepts superficial test runs.
3. **Plan Drift on AST/Build Errors**:
   - When encountering a compilation or runtime error, a single linear agent tends to make hasty, localized patches without reassessing the overarching system architecture, leading to architectural debt.

### The Multi-Agent Sequential State Machine Solution

Along replaces unstructured chat swarms and single-agent linear loops with a deterministic **7-Phase State Machine** (Phases 0 through 6):

```mermaid
flowchart TD
    TASK["Developer Task / Goal"] --> ANALYZE["Phase 0: Analyze (Supervisor)"]
    ANALYZE -->|S-Size: 1-2 files| FASTPATH["Direct Single-Agent Fast-Path"]
    ANALYZE -->|M / L / XL-Size| SCOUT["Phase 1: Research Scout (research)"]
    
    SCOUT --> ARCHITECT["Phase 2: Architect (Living Plan)"]
    
    subgraph StepLoop["Step Execution Loop (Steps 1..N)"]
        WORKER["Phase 3: Implementer (self)"]
        REVIEWER["Phase 4: Gatekeeper Reviewer (self)"]
        REASSESS["Phase 5: Reassess & Living Plan Update"]
        
        WORKER --> REVIEWER
        REVIEWER -->|FAIL: Retries <= 2| WORKER
        REVIEWER -->|PASS| REASSESS
    end
    
    ARCHITECT --> StepLoop
    REASSESS -->|More Steps| StepLoop
    REASSESS -->|All Steps Complete| WRAP["Phase 6: Wrap-up (/along-wrap)"]
    FASTPATH --> WRAP
```

### Adaptive Complexity Routing (T-Shirt Sizing)

Multi-agent execution introduces context switching overhead. Therefore, Along enforces strict **Adaptive Complexity Routing**:

- **`S-Size` Tasks (1-2 files, clear scope, minor bug/tweak)**:
  - *Strategy*: **Fast-Path Single-Agent Execution**. Subagents are **NOT** spawned. The primary agent directly applies edits, runs tests, and completes the task, preserving token budget.
- **`M-Size` Tasks (3-5 files, isolated module/route)**:
  - *Strategy*: **Fast Loop** (Scout -> Worker -> Reviewer) in a single linear pass.
- **`L / XL-Size` Tasks (Cross-module refactorings, protocol changes, new subsystems)**:
  - *Strategy*: **Full State Machine** with dynamic Living Plan, step-by-step worker subagents, independent gatekeeper review, and reassess cycles.

### The 5 Specialized Roles & Strict Contracts

Along establishes 5 clearly separated functional roles:

1. **Supervisor (Lead Orchestrator)**:
   - *Responsibility*: Requirement extraction (`REQ-1`, `REQ-2`), acceptance criteria enforcement, task sizing, and gatekeeping. Runs in parent context; never writes low-level code directly in L/XL tasks.
   - *Context Pruning Rule*: The Supervisor strictly strips raw search logs and tool output from the Scout, passing only distilled facts (target files, constraints, AST symbols) to the Implementer.
2. **Researcher (Scout)**:
   - *Responsibility*: Read-only discovery. Maps existing code patterns, dependencies, and potential risks without touching file contents (`TypeName: "research"`, `enable_write_tools: false`).
3. **Architect**:
   - *Responsibility*: Executes Public Surface Discovery (searching for all mirrors across `README.md`, `AGENTS.md`, `docs/`) and converts scout findings into a concrete **Living Plan** composed of 2 to 5 verifiable steps mapped directly to `REQ-N`.
4. **Implementer (Worker)**:
   - *Responsibility*: Executes the specific step in an isolated context (`TypeName: "self"`, `Workspace: "branch"` or `"inherit"`). Focuses exclusively on the assigned step without worrying about global orchestration.
5. **Reviewer (Gatekeeper: Tester + Critic + Judge)**:
   - *Responsibility*: Evaluates the implementer's changes in an isolated context against the mandatory **7-Point Verification Rubric**:
     1. *Zero-Byte & File Integrity Gate*: `git status -u` check ensuring `size > 0` and zero empty placeholders.
     2. *Automated Test Suite*: Runs `/along-test` ensuring zero failures and increased test coverage.
     3. *Diff & Scope Audit*: Verifies that only requested files were touched without unintended edits.
     4. *Requirement Coverage Gate*: Verifies 100% satisfaction of every `REQ-N` from the initial user prompt.
     5. *AST Blast Radius & ADR Compliance*: Verifies downstream callers and checks conformance with `.along/DECISIONS.md`.
     6. *Documentation & Public Surface Parity*: Ensures both internal `docs/topic--*.md` and public entry points (`README.md`, `AGENTS.md`) reflect modifications without drift.
     7. *Clean ASCII & Typography*: Validates clean UTF-8 without forbidden typographic characters.

---

## 8. Ephemeral Session Blackboard Memory

To prevent multi-agent coordination data from leaking across sessions or cluttering the git history, Along establishes an **Ephemeral Session Blackboard**:

- **Location**: `.along/.session/<issue-slug>/` (automatically excluded in `.gitignore`).
- **Artifacts**:
  - `state.json`: Phase, approval, execution mode (`direct` / `role-based`), steps and retry counters.
  - `plan.md`: The Living Plan for an issue belongs in `.along/ISSUES/<type>--<slug>/plan.md` (drafted via `along plan draft`, approved in place via `along plan approve`, later corrections appended as `## Revision N`); blackboards without an issue keep `plan.md` here.
  - `research.md`: Scout findings (symbols, constraints, patterns).
  - `execution_trace.md`: Edits, test runs with results, gate denials, approvals, phase and step changes (written by the hooks and Along commands).
  - `reviews/step-N.md`: Reviewer reports and verdicts per step.
- **Lifecycle**:
  1. *Allocated*: `along start` (direct) or `along scratch init` (role-based).
  2. *Updated*: Plan capture at approval, trace by the hooks, step state by `along scratch update`.
  3. *Archived*: `along wrap`, `along scratch purge`, `along issue done` and `along session gc` (unbound blackboards of closed issues) write the Blackboard Record into `.along/SESSIONS/<YYYY>/<date>--<slug>.md` (append-only once committed); attributed paths go to its `files:` front matter, the plan itself is not copied.
  4. *Purged*: Deleted only after the record is committed.

See [Session Lifecycle](./topic--session-lifecycle.md).

---

## 9. Historical Analysis: Documentation Truncation Incident & Prevention

During the transition to the LLM-Wiki architecture in commit `5bab25dc5b3e57c0e83b23f47b7ce221773a6e90` (2026-08-30), an automated file renaming routine accidentally replaced populated documentation files (`01-architecture.md`, `02-domain-model.md`, `03-setup-and-workflow.md`) with 13-line placeholder templates. Subsequent feature PRs updated internal skill instructions while failing to backfill the public `docs/` Knowledge Base.

### Institutionalized Quality Gates

To guarantee that documentation remains synchronized with code and is never silently truncated:
1. **Mandatory Post-Batch & Destructive Operation Audit Gate**: After executing any batch replacement, migration script, refactoring tool, or multi-file rewrite, agents MUST immediately run `git diff --stat` to verify that net line counts and file sizes align with expectations. Any unexpected net reduction in file size or line count must be inspected in detail before proceeding.
2. **Anti-Stub & Size Regression Invariant**: Automated test suite (`test_21_docs_articles_not_empty_placeholders`) and Reviewer rubrics reject any file modification that reduces substantial documentation or code to empty placeholder stubs or skeleton templates.
3. **Documentation Blast Radius Gate**: Mandatory in `/along-wrap` and `AGENTS.md`. Whenever public interfaces, commands, or system architectures change, the affected `docs/topic--*.md` articles MUST be updated before closing an issue.
4. **Link Integrity Gate (`along-kb-sync --strict`)**: Verifies that all cross-references across `docs/`, `README.md`, and `.along/` resolve to valid physical files.

---

## 10. Lifecycle & Polyglot Hook Architecture (`alongkit.lifecycle`)

Along decouples AI agent operational intent from underlying repository toolchains through the **Contract-First Lifecycle Hook Architecture**:

```mermaid
flowchart TD
    AGENT["AI Coding Agent (/along-test, /along-build, /along-dev)"]
    ROUTER["along_exec.py Dispatcher"]
    SUB_CHECK{"Subproject Hook exists? (packages/*/.along/scripts/)"}
    ROOT_CHECK{"Root Hook exists? (.along/scripts/)"}
    INTERPRETER["alongkit.lifecycle.build_interpreter_cmd()"]
    RUN_EXEC["Safe Process Execution (shell=False, argv list)"]
    AUTODETECT["Stack Detector (Node, Rust, .NET, Python, Go)"]
    SYNTHESIZE["Synthesize .along/scripts/<action>.py"]

    AGENT --> ROUTER
    ROUTER --> SUB_CHECK
    SUB_CHECK -->|Yes| INTERPRETER
    SUB_CHECK -->|No| ROOT_CHECK
    ROOT_CHECK -->|Yes| INTERPRETER
    ROOT_CHECK -->|No| AUTODETECT
    AUTODETECT -->|Known Stack| SYNTHESIZE
    SYNTHESIZE --> INTERPRETER
    AUTODETECT -->|Unknown Stack| UNCONFIG["Generate Unconfigured Template"]
    INTERPRETER --> RUN_EXEC
```

### Architectural Principles

1. **Stack-Agnostic Interface**: AI agents interact exclusively with standardized verbs (`/along-build`, `/along-test`, `/along-dev`, `/along-version-bump`, `/along-dep-scan`). The agent never needs custom prompt tuning for different languages.
2. **Polyglot Interpreter Selection**:
   - `.py`: Executed via `sys.executable`.
   - `.sh`: Executed via `bash` binary.
   - `.ps1`: Executed via `pwsh` or `powershell` with `-NoProfile -File`.
   - `.bat` / `.cmd`: Executed via `cmd.exe /c`.
   - Native binaries: Executed directly.
3. **Safe Execution without Shell Injection**: All lifecycle commands avoid `shell=True`. Arguments are pre-split or passed as discrete argv lists, preserving spaces and special characters.
4. **Nearest-Boundary Monorepo Localization**: In modular codebases and Git submodules, the dispatcher locates the nearest `.along/scripts/` hook before falling back to workspace root.
5. **Non-Destructive Auto-Synthesis**: When hooks are absent, Along analyzes project manifests (`package.json`, `Cargo.toml`, `*.csproj`, `pyproject.toml`, `go.mod`), injects quiet flags (`-q`, `-v q`; never `--silent` for `npm test`, since the test gate counts executed tests from the runner summary), and synthesizes an executable `.along/scripts/<action>.py` hook marked with `# Status: verified`.

---

## 11. Unified Daemon & Authenticated Dashboard Service (`along serve`)

`dashboard/app.py` (`create_app(..., service_mode=False, supervisor=None, auth_provider=None)`) preserves local standalone read-only inspection (`along dash --web`) while enabling fail-closed operator authentication, strict loopback/configured `public_url` CORS, CSRF-protected run dispatch/control (`/api/runs*`), and live SSE stage tailing (`/api/runs/{run_id}/events`) when started via `along serve` or `along daemon --web`. FastAPI and Uvicorn remain lazy-imported behind `scripts/alongkit/commands/daemon.py` so headless `along daemon start` requires zero `[dash]` extras. See [VPS Service Mode, Operator Auth & Remote Dashboard Access](./topic--vps-service-and-access.md).
