---
protocol: along
slug: skills-reference
title: Skills & Slash Commands Technical Reference
type: reference
created: 2026-08-30
updated: 2026-11-25
tags: [skills, commands, reference, runners, lifecycle, automation, multi-agent, cursor]
sources:
  - path: skills/along-init/SKILL.md
    hash: "1303e48322bd447c29e669a4818094c195d941cad83465482cb2c4c2324c2082"
  - path: skills/along-kb-sync/SKILL.md
    hash: "de21b4bfb49f9c19ee803123814309bf476f64272aca45dd790e76b13b8407c3"
  - path: skills/along-update/SKILL.md
    hash: "34e66cf3c096c3fcb1033276f01177c80536f5c26d3616bfaf26fc479b9ad46e"
---

# Skills & Slash Commands Technical Reference

Along provides an integrated suite of **22 singular automation skills** operating across Claude Code, OpenAI Codex, OpenCode, Google Antigravity, DeepSeek Harness, and Cursor.

Each skill is built on a domain-first naming pattern (`along-<entity>-<action>`), guarantees clean ASCII output, operates on strongly typed repository entities, and can be invoked either explicitly via slash commands/CLI or automatically via semantic intent recognition.

---

## Skills Ecosystem & Workflow Phases

```mermaid
flowchart TD
    subgraph Phase1["1. Bootstrap & Protocol"]
        INIT["along-init"]
        UPDATE["along-update"]
        BUMP["along-version-bump"]
    end

    subgraph Phase2["2. Planning & Multi-Agent"]
        TEAM["along-team"]
        ISSUE_SYNC["along-issue-sync"]
        DEC_SYNC["along-decision-sync"]
    end

    subgraph Phase3["3. Lifecycle Runners"]
        BUILD["along-build"]
        TEST["along-test"]
        DEV["along-dev"]
        WEBDEV["along-webdev"]
    end

    subgraph Phase4["4. Quality & Code Graph"]
        COMMIT["along-commit"]
        GRAPH["along-graph-check"]
        GRAPH_SYNC["along-graph-sync"]
        GRAPH_IMPACT["along-graph-impact"]
        GRAPH_ARCH["along-graph-arch"]
        DEP["along-dep-scan"]
    end

    subgraph Phase5["5. LLM-Wiki Intelligence"]
        KB_SYNC["along-kb-sync"]
        KB_SEARCH["along-kb-search"]
    end

    subgraph Phase6["6. Analytics & Wrap"]
        DASH["along-dash"]
        HIST_SYNC["along-history-sync"]
        FEEDBACK["along-feedback"]
        WRAP["along-wrap"]
    end

    INIT --> TEAM
    TEAM --> BUILD & TEST & DEV & WEBDEV
    TEST --> GRAPH & COMMIT
    COMMIT --> KB_SYNC & KB_SEARCH
    KB_SYNC --> DASH & WRAP
```

---

## 1. Bootstrap & Repository Protocol Management

### `along-init`
- **What it is**: The foundation bootstrapping engine for Along in any repository. Scaffolds or refreshes root `AGENTS.md` (carrying the managed protocol block), `CLAUDE.md`, a create-only `.cursor/rules/along.mdc` pointer rule at non-nested architecture roots, `.gitattributes` (with `merge=union`), and the `.along/` directory skeleton (`config.yaml` from `config/along-repo-config.example.yaml` when absent and unmigrated, ensuring `.env` is ignored by git, plus `ISSUES/`, `DECISIONS.md`, `MILESTONES/`, `SESSIONS/`, `docs/`; `config.yaml`, `GLOSSARY.md`, and the `VISION.md` skeleton only where the context is not nested under a FULL ancestor).
- **Architectural Rationale**:
  - *Idempotent Managed Block*: Never overwrites custom human developer instructions in `AGENTS.md`; only refreshes the block between `<!-- BEGIN ALONG-PROTOCOL ... -->` and `<!-- END ALONG-PROTOCOL -->`.
  - *Core + On-Demand Reference*: the block is a small always-loaded core; situational procedure lives in the managed `.along/PROTOCOL.md` (rendered from `skills/along-init/protocol-reference.md` at FULL roots, refreshed only while it carries the managed marker), pulled via `/along-kb-search`. Both are rendered for the active gate strictness profile.
  - *Non-Destructive Initialization*: Creates directories and template files only if missing, preserving existing project history as well as existing `.cursor/rules/along.mdc` edits and unrelated files under `.cursor/`.
  - *Deterministic Engine, Judgment by the Agent*: `along init` performs every mechanical step (FULL/REF protocol block bounded by the git working tree, hand-written `AGENTS.md` adoption under `## Project specifics`, create-only `.cursor/rules/along.mdc` at architecture roots, root `VISION.md` moved into `.along/VISION.md`, rule packs, merge drivers, hooks, migration). The agent then decomposes an imported VISION section, routes root notes (`ROADMAP.md`, `ARCHITECTURE.md`, ...), optionally configures execution runtime via `along config set` after asking the user, and runs the re-run dialog.
- **Invocation Triggers**:
  - *Explicit*: `/along-init`, `install.ps1`, `install.sh`.
  - *Semantic / Automatic*: Triggered when an agent detects an uninitialized repository, missing `AGENTS.md`, or a user prompt like *"Set up Along in this repo"*, *"Initialize agent instructions"*.
- **Entities Operated On**: `AGENTS.md`, `CLAUDE.md`, `.cursor/rules/along.mdc`, `.gitattributes`, `.along/ISSUES/`, `.along/DECISIONS.md`, `docs/`.
- **Ecosystem Chaining**: Followed immediately by `/along-kb-sync` (to ingest `README.md`) and `/along-dep-scan`.

---

### `along-update`
- **What it is**: Automated protocol, skill, and runtime hook synchronizer. Checks and pulls latest Along skills, migrations, and protocol definitions across user home directories (`~/.claude`, `~/.codex`, `~/.gemini`, `~/.dsh`, `~/.cursor`, `~/.config/opencode`) and local repositories, reconciles commit attribution (`~/.claude/settings.json`, `~/.cursor/cli-config.json`), and reconciles global runtime lifecycle hooks across supported agent environments (keeping global Cursor hooks opt-in via `along hook install --runtime cursor --global`).
- **Architectural Rationale**:
  - Eliminates skill drift across multiple developer machines while isolating updates to the target repository by default (global machine skills update requires an explicit `--global` flag). Refreshing the global install is the user's command: an agent runs `--global` only when asked for exactly that or when a lagging-copy message in the Along source repository hands it the refresh, and it is the fix named when the installed engine lags behind its source or a repository is newer than the engine (see [One Installed Engine](./topic--setup-and-workflow.md#one-installed-engine)).
  - Automatically executes retroactive migration scripts (`scripts/migrate_protocol.py`) to upgrade legacy front-matter schemas and directory layouts without data loss.
  - Reconciles global runtime lifecycle hooks (`~/.gemini/config/hooks.json`, `~/.claude/settings.json`, `~/.codex/hooks.json`, `~/.config/opencode/plugins/along-gates.js`, `~/.dsh/profiles/*/cordis.patch.yml`), reconciles Claude and Cursor commit attribution (`cli-config.json`), and purges legacy local hooks (including `.cursor/hooks.json`) from consumer repositories while preserving user rules and unrelated keys.
- **Invocation Triggers**:
  - *Explicit*: `/along-update`, `along update` (fallback: `python ~/.along/bin/along_exec.py update`).
  - *Semantic / Automatic*: Triggered on protocol version mismatch, outdated skills warnings, or prompts like *"Upgrade Along protocol"*, *"Update agents"*.
- **Entities Operated On**: Global skill folders (`~/.gemini/config/skills/along-*`, `~/.claude/skills/along-*`, `~/.codex/skills/along-*`, `~/.dsh/skills/along-*`, `~/.cursor/skills/along-*`, `~/.config/opencode/commands/along-*.md`), target repository `AGENTS.md`, `scripts/`, and runtime hook/attribution configurations (`.claude/`, `.codex/`, `.agents/`, `.cursor/`).
- **Ecosystem Chaining**: Runs `migrate_protocol.py`, reconciles runtime hooks, and triggers `/along-kb-sync --strict` to validate repository link integrity after updates.

---

### `along-version-bump`
- **What it is**: Universal multi-stack semantic version bumper and release orchestrator. Updates project versions across Node (`package.json`), Python (`pyproject.toml`), Rust (`Cargo.toml`), .NET (`*.csproj`), or Along protocol files.
- **Architectural Rationale**:
  - *Stack-Agnostic Hook Architecture*: Executes repository-specific hooks in `.along/scripts/bump_version.py` with automatic fallback to stack auto-detection.
  - *Pre-Release Quality Gate & CI Precondition*: Looks up the CI status of the commit being released via `gh run list --commit <sha>` before mutating when workflows and `gh` exist (bypassed with `--skip-ci --reason "..."`). With `release.ci_jobs` in `.along/config.yaml` it judges jobs, not runs (`gh run view <id> --json jobs`): each listed job id of `release.ci_workflow` must have run and passed in the newest run on the commit that ran it; a skipped job counts as not run, unlisted jobs do not count. Without `ci_jobs`, a green run whose jobs were all skipped (jobs that others `need` aside) does not count. Runs the test suite, the typography check, and the Markdown link check BEFORE the first byte is written, on every invocation rather than only when `--commit` is passed. The typography step aborts on a finding rather than rewriting the tree; `--fix-typography` opts into the repair.
  - *Transactional Release*: Every mutation is recorded by `alongkit.transaction.FileTransaction`. A failure anywhere up to the git commit restores each file byte for byte and reports what it put back, so an aborted release leaves no half-released tree. The transaction closes once the commit exists.
  - *No Global Side Effects*: A version bump never reinstalls the machine's agent configuration. Installing globally is `/along-update` or the installer.
- **Invocation Triggers**:
  - *Explicit*: `/along-version-bump [patch|minor|major|<version>] [-c|--commit] [-p|--push] [--fix-typography] [-n|--no-verify] [--skip-ci] [--carry-over <milestone>]`, `along bump` (fallback: `python ~/.along/bin/along_exec.py bump`).
  - *Semantic / Automatic*: Triggered when preparing a release, completing a milestone sprint, or prompted with *"Release version 2.3.0"*, *"Bump patch version"*.
- **Entities Operated On**: `package.json`, `pyproject.toml`, `Cargo.toml`, `*.csproj`, `VERSION`, `AGENTS.md`, `CHANGELOG.md`, the milestone in `.along/MILESTONES/` whose front-matter `slug` names the released version.
- **Ecosystem Chaining**: Chains with `/along-test` for pre-release validation, `/along-kb-sync --check --strict` for the link gate, and creates the release commit plus the annotated `v<version>` tag itself.

---

## 2. Orchestration, Planning & Multi-Agent Teams

### `along-team`
- **What it is**: Sequential multi-agent development engine and living plan orchestrator. Replaces chaotic chat rooms with a deterministic state machine: `Supervisor -> Scout (Research) -> Architect (Living Plan) -> Step Loop [Implementer -> Reviewer/Tester -> Reassess] -> Wrap`.
- **Architectural Rationale**:
  - *Context Pruning Gatekeeping*: The Supervisor strips raw tool outputs from the Scout, injecting only distilled facts into the Implementer to prevent prompt saturation.
  - *Dual-Track UI & Memory Projections*: Projects the Living Plan and Walkthrough into native IDE visual design cards (`implementation_plan.md` with interactive "Proceed" feedback, and `walkthrough.md`) when running under Google Antigravity, while persisting portable Markdown on disk (`.along/.session/<slug>/`) across all CLI runtimes (Claude Code, OpenAI Codex, OpenCode).
  - *Loop Disambiguation (Fix Loop vs Re-plan Loop)*: Distinguishes local micro-iterations (`[Fix Loop]`: worker resolves test/lint errors within immediate diff, max 2 retries) from structural architectural revisions (`[Re-plan Loop]`: Architect increments living plan to `Revision N+1` on blockers or assumption changes).
  - *Engineering Provenance Compilation*: Captures the full trajectory (initial plan baseline, execution trace of fix and re-plan loops, and final gate verification manifest) and compiles it into the permanent session log in `.along/SESSIONS/`.
  - *Independent Gatekeeper Review*: Reviewer evaluates code in an isolated subagent context (or single-agent fallback) against the conditional 7-point verification rubric (file integrity, automated tests, diff scope, requirement traceability, AST blast radius, documentation parity, clean ASCII).
  - *Adaptive Complexity Routing*: Fast-paths S-size tasks (1-2 files) without subagents; uses full state machine only for M/L/XL tasks.
- **Invocation Triggers**:
  - *Explicit*: `/along-team <slug>`, `/goal <task>`.
  - *Semantic / Automatic*: Triggered automatically for multi-file feature requests, complex refactorings, or prompts like *"Implement this feature with the agent team"*.
- **Entities Operated On**: `.along/ISSUES/<type>--<slug>.md`, `.along/ISSUES/<type>--<slug>/plan.md`, `.along/.session/<slug>/` (ephemeral blackboard: `research.md`, `execution_trace.md`, `state.json`, `reviews/`), `docs/`.
- **Ecosystem Chaining**: Uses `along-build`, `along-test`, `along-graph-check` during step loops, and finishes via `along-wrap`.

---

### `along-issue-sync`
- **What it is**: Idempotent synchronization engine that reconciles atomic issue files (`.along/ISSUES/*.md`, `.along/ISSUES/done/YYYY/MM/*.md`, legacy `.along/ISSUES/done/*.md`) into the compact active issue board projection (`.along/ISSUES.md`).
- **Architectural Rationale**:
  - *Zero-Manual-Merge Principle*: Because `ISSUES.md` is a compiled projection, git merge conflicts are resolved automatically by running `along-issue-sync` rather than manually resolving diffs.
- **Invocation Triggers**:
  - *Explicit*: `/along-issue-sync`, `along issue sync` (fallback: `python ~/.along/bin/along_exec.py issue sync`).
  - *Semantic / Automatic*: Triggered during `/along-wrap`, when an issue changes status, or during post-git-merge reconciliation.
- **Entities Operated On**: `.along/ISSUES/*.md`, `.along/ISSUES/done/**/*.md`, `.along/ISSUES.md`.
- **Ecosystem Chaining**: Feeds data into `along-dash` and `along-wrap`.

---

### `along-decision-sync`
- **What it is**: Architectural Decision Record (ADR) recorder. Appends structured architectural decisions with decentralized slug headers (`## ADR-YYYY-MM-DD--<slug>`) into `.along/DECISIONS.md`.
- **Architectural Rationale**:
  - *Decentralized Slug Headers*: Prevents merge collisions across concurrent branches compared to sequential integer numbering (`#012`).
  - *Append-Only Invariance*: Old decisions are never deleted or rewritten; when superseded, they are marked `superseded by ADR-YYYY-MM-DD--<slug>`.
- **Invocation Triggers**:
  - *Explicit*: `/along-decision-sync`, `along decision create` (fallback: `python ~/.along/bin/along_exec.py decision create`).
  - *Semantic / Automatic*: Triggered whenever a non-trivial architectural choice, library selection, or database schema design is confirmed during a session or spike.
- **Entities Operated On**: `.along/DECISIONS.md`.
- **Ecosystem Chaining**: Governs Reviewer checks in `along-team` and informs documentation updates in `along-kb-sync`.

---

## 3. Development & Lifecycle Execution Runners

### `along-build`
- **What it is**: Universal build runner. Executes repository build lifecycle via `.along/scripts/build.py` (or `.sh`, `.ps1`, `.bat`) with fallback to auto-detected package runners (`npm run build`, `cargo build`, `dotnet build`, `python -m build`). Custom project hooks in `.along/scripts/` take absolute precedence.
- **Architectural Rationale**:
  - *Non-Destructive Standardized Interface*: AI agents execute a single unified command (`along-build`) across any programming language or technology stack without needing custom per-repo prompt tuning.
- **Invocation Triggers**:
  - *Explicit*: `/along-build`, `along build` (fallback: `python ~/.along/bin/along_exec.py build`).
  - *Semantic / Automatic*: Triggered after code edits, before pre-commit checks, or when the user prompts *"Build the project"*.
- **Entities Operated On**: `.along/scripts/build.py` (and `.sh`, `.ps1`, `.bat`), build output targets (`dist/`, `build/`, `bin/`).
- **Ecosystem Chaining**: Prerequisite for `along-test` and `along-dash` UI builds.

---

### `along-test`
- **What it is**: Universal automated test runner with quiet flags (`pytest -q`, `npm test`, `cargo test -q`, `dotnet test -v q`). Executes `.along/scripts/test.py` (or `.sh`, `.ps1`, `.bat`) with custom hooks taking absolute precedence over auto-detection.
- **Architectural Rationale**:
  - *Token Hygiene via Quiet Flags*: Suppresses massive verbose test logs in agent prompts, emitting clean summary counts (pass/fail) to conserve context budget.
- **Invocation Triggers**:
  - *Explicit*: `/along-test`, `along test` (fallback: `python ~/.along/bin/along_exec.py test`).
  - *Semantic / Automatic*: Triggered during every Reviewer step in `along-team`, before pre-commit in `along-commit`, and during `/along-wrap`.
- **Entities Operated On**: `.along/scripts/test.py` (and `.sh`, `.ps1`, `.bat`), test suites (`tests/`, `src/**/*.test.ts`).
- **Ecosystem Chaining**: Core quality gate for `along-team`, `along-commit`, and `along-version-bump`.

---

### `along-dev`
- **What it is**: Development server runner. Launches local dev servers or debug runners via `.along/scripts/dev.py` (or `.sh`, `.ps1`, `.bat`) or auto-detected runners (`npm run dev`, `cargo run`, `dotnet run`, `python main.py`).
- **Architectural Rationale**:
  - Provides a single standardized hook (`.along/scripts/dev.py`) for background daemon execution.
- **Invocation Triggers**:
  - *Explicit*: `/along-dev`, `along dev` (fallback: `python ~/.along/bin/along_exec.py dev`).
  - *Semantic / Automatic*: Triggered when the user requests *"Start local dev server"*, *"Run application locally"*.
- **Entities Operated On**: `.along/scripts/dev.py` (and `.sh`, `.ps1`, `.bat`).
- **Ecosystem Chaining**: Pairs with `along-dash` for local interactive debugging.

---

## 4. Quality Gates, Code Graph & Commit Integrity

### `along-commit`
- **What it is**: Smart, ASCII-clean Conventional Committer. Validates typography, binds commit messages to active `.along/` issues, and creates clean Git commits.
- **Architectural Rationale**:
  - *Typography & Non-ASCII Gate*: Scans repository text to block forbidden typographic characters (em-dash, smart curly quotes, non-breaking spaces, byte order marks) that corrupt Windows shell execution or AST parsers. It reports findings by file and line and aborts; it does not rewrite the tree unless `--fix-typography` is passed, and it never rewrites a file that is not valid UTF-8. See [ADR-2026-09-01--typography-rule-scope](./decisions/ADR-2026-09-01--typography-rule-scope.md).
  - *Issue Traceability*: Enforces issue slug references (`(refs #<slug>)` or `[<slug>]`) for 100% auditability.
- **Invocation Triggers**:
  - *Explicit*: `/along-commit -i <slug> -m "<message>" [--fix-typography]`, `along commit` (fallback: `python ~/.along/bin/along_exec.py commit`).
  - *Semantic / Automatic*: Triggered when completing a task or when prompted with *"Commit changes"*.
- **Entities Operated On**: Git staging index, `.along/ISSUES/`, active commit logs.
- **Ecosystem Chaining**: Precedes `/along-wrap`.

---

### `along-graph-check`
- **What it is**: AST call graph and code intelligence preflight engine. Performs health check, binary validation, and `.code-review-graph-ignore` audit for the `code-review-graph` AST engine.
- **Architectural Rationale**:
  - *Deterministic Blast Radius*: Prevents silent regression bugs by identifying all dependent callers across the codebase before code is merged.
  - *Graph-Ignore Filtering*: Enforces `.code-review-graph-ignore` to exclude `node_modules` and vendor directories, preventing graph database ballooning.
- **Invocation Triggers**:
  - *Explicit*: `/along-graph-check`, `along graph-check` (fallback: `python ~/.along/bin/along_exec.py graph-check`).
  - *Semantic / Automatic*: Triggered during Phase 4 (Reviewer) in `along-team` and before session wrap-up for non-trivial refactorings.
- **Entities Operated On**: `.code-review-graph-ignore`, AST symbol database.
- **Ecosystem Chaining**: Maps identified AST symbols directly into `along-kb-search` for Knowledge Base synchronization.

---

### `along-graph-sync`
- **What it is**: Code intelligence AST graph build and incremental synchronization engine. Connects to `code-review-graph` to index repository symbols, functions, classes, and call hierarchies.
- **Architectural Rationale**:
  - *Incremental Synchronization*: Updates only modified files by default, keeping the AST database current without long rebuild delays.
  - *Self-Healing Exclusions*: Automatically creates or verifies `.code-review-graph-ignore` with standard exclusions to prevent parser bloat from `node_modules` and build directories.
- **Invocation Triggers**:
  - *Explicit*: `/along-graph-sync`, `along graph-sync` (or `along graph-build`), `along graph-sync --full`.
  - *Semantic / Automatic*: Invoked during `along-init` (initial index), `along-update` (symbol refresh), and before blast-radius review in `along-wrap`.
- **Entities Operated On**: `.code-review-graph-ignore`, AST graph database.
- **Ecosystem Chaining**: Feeds the AST call graph used by `along-graph-impact` during `along-wrap` and `along-team`.

---

### `along-graph-impact`
- **What it is**: Semantic blast radius and affected execution flow analyzer. Queries the `code-review-graph` AST database to evaluate the downstream impact of planned or executed modifications.
- **Architectural Rationale**:
  - *Comprehensive Downstream Tracing*: Traces direct callers, callees, and impacted execution paths, eliminating blind spots when refactoring shared functions.
  - *Candidate Test Selection*: Pinpoints covering automated test files to guide targeted pre-commit verification.
  - *Documentation Mapping*: Directly maps affected symbols to Knowledge Base articles in `docs/topic--*.md`.
  - *Resilient Degradation*: Automatically degrades to static search if `code-review-graph` or `uvx` is offline, ensuring review gates are never skipped.
- **Invocation Triggers**:
  - *Explicit*: `/along-graph-impact <symbol|file>`, `along graph-impact <symbol|file>`, `along graph impact <symbol|file>`.
  - *Semantic / Automatic*: Invoked during `along-team` Phase 2 (Architect) and Phase 4 (Reviewer), and during `along-wrap` before session finalization.
- **Entities Operated On**: AST symbol graph, source files, `tests/`, `docs/topic--*.md`.
- **Ecosystem Chaining**: Uses the AST database built by `along-graph-sync` and provides input to `along-test` and `along-wrap`.

---

### `along-graph-arch`
- **What it is**: High-level architectural overview, modular community structure, and coupling hotspot analyzer using `code-review-graph`.
- **Architectural Rationale**:
  - *Community Boundary Analysis*: Groups codebase symbols into cohesive functional communities and evaluates cross-boundary dependency coupling.
  - *Hub Hotspot Detection*: Identifies high fan-in / high fan-out symbols carrying high architectural and refactoring risk.
  - *Bottleneck Bridge Identification*: Detects critical bridge nodes sitting on shortest execution paths across subsystems.
- **Invocation Triggers**:
  - *Explicit*: `/along-graph-arch`, `along graph-arch`, `along graph arch`.
  - *Semantic / Automatic*: Triggered before large refactorings or during architectural review gates in `along-team`.
- **Entities Operated On**: AST graph database, package structure, cross-community dependency graph.
- **Ecosystem Chaining**: Informs architectural decision-making in `.along/DECISIONS/` and `along-decision-sync`.

---

### `along-dep-scan`
- **What it is**: Hierarchical multi-project and submodule dependency scanner. Scans package manifests (`package.json`, `pyproject.toml`, `Cargo.toml`, `*.csproj`), custom hooks (`.along/scripts/dep_scan.py`), submodules, and symlinks for declared AI instructions and vendor rules.
- **Architectural Rationale**:
  - Extracts subproject constraints, custom ecosystem hooks, and vendor AI rules into `docs/topic--dependencies.md`, giving agents unified visibility into third-party constraints without manual file hunting.
- **Invocation Triggers**:
  - *Explicit*: `/along-dep-scan`, `along dep-scan` (fallback: `python ~/.along/bin/along_exec.py dep-scan`).
  - *Semantic / Automatic*: Triggered during `/along-init`, after dependency updates, or when adding a new Git submodule.
- **Entities Operated On**: `package.json`, `pyproject.toml`, `Cargo.toml`, `*.csproj`, `.along/scripts/dep_scan.py`, `docs/topic--dependencies.md`.
- **Ecosystem Chaining**: Feeds architectural constraints into `docs/topic--dependencies.md` and `along-kb-sync`.

---

## 5. Knowledge Base & LLM-Wiki Intelligence

### `along-kb-sync`
- **What it is**: Idempotent LLM-Wiki compiler, inbound link rewriter, and link integrity gate for `docs/`.
- **Architectural Rationale**:
  - *LLM-Wiki Paradigm*: Implements Andrej Karpathy's LLM-Wiki architecture in Python with a single runtime dependency (`ruamel.yaml`, for front-matter), resolved automatically by `uv`.
  - *Inbound Link Rewriter*: Recursively scans Markdown files and safely rewrites legacy internal paths (`.along/KB/...`, `.agents/KB/...`) to standard relative `docs/` paths only when target exists on disk, skipping code fences and unrelated numbered docs unless opted in.
  - *Link Integrity Gate*: In `--strict` mode, validates that every relative Markdown link physically resolves to an existing file on disk.
  - *In-Place Source Provenance & Drift Gate*: Reconciles raw notes, code, and specs in-place with `sources: [{path, hash}]` front-matter tracking, detecting drift via SHA-256 and guarding accidental reductions via the `--prune-intent` gate.
  - *Deterministic LLM Context Exports*: Non-destructively reconciles `llms.txt` and compiles `llms-full.txt` across `.well-known/` and context root locations for whole-project and subproject contexts.
- **Invocation Triggers**:
  - *Explicit*: `/along-kb-sync [--strict] [--prune-intent [REASON]] [--dry-run] [--migrate-numbered]`, `along kb-sync` (fallback: `python ~/.along/bin/along_exec.py kb-sync`).
  - *Semantic / Automatic*: Triggered during `/along-wrap`, after modifying documentation in `docs/`, or during protocol migration.
- **Entities Operated On**: `docs/*.md`, `docs/INDEX.md`, `llms.txt`, `llms-full.txt`, `.well-known/`, all repository Markdown files.
- **Ecosystem Chaining**: Compiles the Knowledge Base queried by `along-kb-search` and visualized by `along-dash`.

---

### `along-kb-search`
- **What it is**: Ultra-fast, token-efficient multi-scope search engine across Knowledge Base (`docs/`) and living project memory (`ISSUES/` including spikes, `DECISIONS.md`, `MILESTONES/`, `SESSIONS/`). Categories: `all`, `kb`, `issue`, `decision`, `milestone`, `session`.
- **Architectural Rationale**:
  - *Targeted Snippet Window Extraction*: Instead of reading whole multi-kilobyte documents into prompt context, retrieves concise word-boundary aligned snippet windows (capped at <= 150 words), verifiable via `--stats`.
  - *Multi-Tier Relevance Scoring & IDF Weighting*: Ranks results using word-boundary token matching, lightweight stemming, smoothed inverse document frequency (IDF), and exact phrase matching with AND semantics by default (`--any` for OR).
  - *Recommended, Not Enforced*: Agents SHOULD query `along kb-search` before grepping or reading whole files under `docs/` and `.along/` to save tokens. No gate blocks `grep_search` / `find_by_name` there (the former `fast_retrieval` gate was removed in `debt--gate-simplification`).
- **Invocation Triggers**:
  - *Explicit*: `/along-kb-search "<query>" [--category <cat>] [--any] [--prefix] [--stats]`, `along kb-search` (fallback: `python ~/.along/bin/along_exec.py kb-search`).
  - *Semantic / Automatic*: Recommended first step for agents when researching domain architecture, investigating existing decisions, or mapping blast radius.
- **Entities Operated On**: `docs/`, `.along/ISSUES/`, `.along/DECISIONS.md`, `.along/MILESTONES/`, `.along/SESSIONS/`.
- **Ecosystem Chaining**: Used by Scout and Supervisor in `along-team` during Phase 1 (Research).

---

## 6. Visual Analytics, History & Diagnostics

### `along-dash`
- **What it is**: Multi-mode executive dashboard and interactive Cytoscape DAG visualizer. Serves a FastAPI REST API and Server-Sent Events (SSE) stream with a modern reactive UI.
- **Architectural Rationale**:
  - *Autonomous Multi-Mode Architecture*: Runs in 3 decoupled modes via `scripts/along_dash.py`: CLI Mode, Interactive Web Mode (`http://127.0.0.1:8765`), and Static HTML Export (`--export`, untracked).
  - *Zero Setup Overhead*: Uses PEP 723 inline script metadata (`# /// script ...`) for instant zero-config execution.
- **Invocation Triggers**:
  - *Explicit*: `/along-dash [-w|--web] [-c|--cli] [-e|--export]`, `along dash` (fallback: `python ~/.along/bin/along_exec.py dash`).
  - *Semantic / Automatic*: Triggered when the user asks for a project status overview, dependency visualization, or sprint progress report.
- **Entities Operated On**: `.along/`, `docs/`.
- **Ecosystem Chaining**: Visualizes the entire entity DAG created by `along-team`, `along-issue-sync`, and `along-kb-sync`.

---

### `along-history-sync`
- **What it is**: Git history reconstruction engine. Reconciles `.along/` entities, closed issues, milestones, and session journals from historical Git commits, tags, and pull requests.
- **Architectural Rationale**:
  - Enables legacy repositories adopting Along to immediately gain full project memory and completed issue archives without manual retrospective data entry.
- **Invocation Triggers**:
  - *Explicit*: `/along-history-sync`, `along history-sync` (fallback: `python ~/.along/bin/along_exec.py history-sync`).
  - *Semantic / Automatic*: Triggered during initial onboarding on existing git repositories or after major branch rebases.
- **Entities Operated On**: Git commit log, `.along/ISSUES/done/`, `.along/SESSIONS/`, `.along/HISTORY.md`.
- **Ecosystem Chaining**: Reconstructs historical data visualized in `along-dash`.

---

### `along-feedback`
- **What it is**: Self-diagnostics, incident reporting, and maintainer feedback subsystem. Collects sanitized diagnostic logs, redacts PII and credentials, and dispatches feedback via GitHub Pull Request, Telegram, Webhook, or File export.
- **Architectural Rationale**:
  - *Zero-Leak Redaction*: Automatic regex-based redaction of user home paths, tokens, and credentials guarantees that sensitive data is never transmitted.
  - *Pluggable Transports*: Supports GitHub Pull Request creation (with automatic fork and browser web fallback), offline file export, direct Telegram bot notifications, or custom webhook endpoints.
  - *Explicit User Consent*: GitHub Pull Request creation requires explicit confirmation (`--yes`) before any network dispatch or browser interaction.
- **Invocation Triggers**:
  - *Explicit*: `/along-feedback`, `along feedback` (fallback: `python ~/.along/bin/along_exec.py feedback`), `along feedback send --channel github --title "<title>" --body-file <path> --yes`.
  - *Semantic / Automatic*: Triggered when an Along internal script encounters unhandled exceptions or when prompted with *"Report bug in Along"* or *"Create feedback for Along"*.
- **Entities Operated On**: `~/.along/diagnostics/incidents/`, `~/.along/diagnostics/REPORT.md`, `.along/inbox/`.
- **Ecosystem Chaining**: Provides operational telemetry, user feedback loops, and continuous improvement for the Along protocol.

---

### `along-webdev`
- **What it is**: Self-contained web development and browser execution substrate for Playwright verification, exploratory sessions, and visual proof.
- **Architectural Rationale**:
  - *Provider-Agnostic Substrate*: Runs standalone without requiring harness-specific browser tools.
  - *Hermetic Evidence*: Writes deterministic screenshot evidence under `.along/artifacts/webdev/` protected by self-ignoring `.gitignore`.
  - *Lifecycle Alignment*: Integrates application service lifecycle probes, interactive exploratory daemons, and declarative scenario execution.
- **Invocation Triggers**:
  - *Explicit*: `/along-webdev`, `along webdev` (`along webdev serve up`, `along webdev session start`, `along webdev run`).
  - *Semantic / Automatic*: Triggered when validating web UI routes, interactive browser flows, or checking layout invariants across viewports.
- **Entities Operated On**: `.along/webdev.json`, `.along/artifacts/webdev/`, `.along/ISSUES/`.
- **Ecosystem Chaining**: Provides browser verification results for issue completion and wrap verification gates.

---

### `along-wrap`
- **What it is**: Unified session and stage wrap-up orchestrator. Executes the mandatory completion checklist: runs tests, checks documentation blast radius, moves finished issues to `done/`, reconciles `ISSUES.md`, appends to `HISTORY.md`, compiles engineering provenance, and purges session blackboards.
- **Architectural Rationale**:
  - *Consolidated Lifecycle & Engineering Provenance*: Eliminates fragmentation between session wrap-up and stage wrap-up, providing a single deterministic checklist. For multi-step tasks or `along-team` runs, writes the blackboard into the session log as a `## Blackboard Record` (step table, research, execution trace, notes, reviews); attributed paths go to the `files:` front matter and the approved plan is not copied.
  - *Automated Garbage Collection*: Completely cleans up ephemeral blackboard directories (`.along/.session/<slug>/`), ensuring zero leftover state files.
- **Invocation Triggers**:
  - *Explicit*: `/along-wrap`, `along wrap` (fallback: `python ~/.along/bin/along_exec.py wrap`).
  - *Semantic / Automatic*: Triggered whenever a developer says *"I'm done for today"*, *"Wrap up session"*, or upon completing all steps in an issue.
- **Entities Operated On**: `.along/ISSUES/`, `.along/ISSUES/done/`, `.along/ISSUES.md`, `.along/SESSIONS/`, `.along/HISTORY.md`, `.along/.session/`.
- **Ecosystem Chaining**: Finalizes work executed by `along-team` and triggers `along-kb-sync` and `along-issue-sync`.
