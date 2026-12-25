---
protocol: along
slug: declarative-gates-and-traceability
title: Declarative Gate Engine & Protocol Traceability Matrix
type: architecture
created: 2026-09-13
updated: 2026-12-25
tags: [hooks, gates, declarative, traceability, verification, protocol, predicates]
sources:
  - path: scripts/alongkit/hooks/default_gates.yaml
  - path: scripts/alongkit/hooks/declarative.py
  - path: scripts/alongkit/hooks/predicates.py
  - path: scripts/alongkit/hooks/traceability.py
  - path: scripts/along_hook.py
---

# Declarative Gate Engine & Protocol Traceability Matrix

## 1. System Topology & Overview

Natural language guidelines and prose instructions in `AGENTS.md` and `skills/*/SKILL.md` are vulnerable to context truncation and probabilistic LLM compliance degradation. While runtime hooks provide interception at the agent harness boundary, hardcoded Python gates create maintenance overhead and opacity: agents and developers cannot easily inspect which prose instructions correspond to active enforcement logic.

The Along Declarative Gate Engine and Bi-Directional Traceability Matrix bridges this gap. It replaces opaque programmatic gates with an extensible, metadata-driven YAML gate catalogue (`scripts/alongkit/hooks/default_gates.yaml` and repository-level `.along/rules/gates.yaml`), paired with explicit inline prose badges (`[gate: <id>]`) embedded across protocol specifications and skill manifests.

```text
+-------------------------------------------------------------------------+
|                  Prose Specifications & Skill Manifests                 |
|  AGENTS.md, .along/*.md, skills/, docs/, .along/rules/                  |
|  Embedded Badges: [gate: <id>] (e.g. [gate: commit_issue_binding])      |
+-------------------------------------------------------------------------+
                                    |
                    Machine-Checked Bi-Directional Audit
                    (along hook verify / traceability.py)
                                    v
+-------------------------------------------------------------------------+
|                   Declarative Gate Engine Catalogue                     |
|  scripts/alongkit/hooks/default_gates.yaml                              |
|  .along/rules/gates.yaml (repository overrides)                         |
+-------------------------------------------------------------------------+
       |                                                    |
       v (Regex/Match rules)                                v (Stateful predicates)
+----------------------------+             +------------------------------+
| Declarative Content Gates  |             | Stateful Predicates Engine   |
| - anti_stub_injection (git)|             | - require_active_issue       |
| - entity_deletion (rt+git) |             | - require_plan_approval      |
| - projection_protection    |             | - workspace_containment      |
| - typography (git)         |             | - test_before_stop           |
| - commit_issue_binding(git)|             | - wrap_before_stop           |
| - commit_no_conflict_marker|             | - subproject_boundary        |
+----------------------------+             +------------------------------+
               \                                         /
                v                                       v
+-------------------------------------------------------------------------+
|                         Runtime Hook Execution                          |
|         Universal Dispatcher: scripts/along_hook.py                     |
|         Runtimes: Antigravity, Claude Code, OpenAI Codex                |
+-------------------------------------------------------------------------+
```

---

## 2. Core Components & Engine Implementation

### 2.1 Declarative Schema & Gate Catalogue (`default_gates.yaml`)

Gates are declared in YAML format with standard schema fields:
- `id`: Canonical identifier matching prose badges (e.g., `commit_issue_binding`).
- `description`: Human-readable summary of the invariant.
- `event`: Lifecycle trigger event (`PreToolUse`, `PostToolUse`, `Stop`), or a list of them (`require_plan_approval` uses `[PreToolUse, Stop]`). Gates with `enforcement: [git, ci]` declare no event.
- `decision`: Action on match (`deny`, `ask`, `force_ask`).
- `target_tools`: List of tools intercepted (e.g., `run_command`, `write_to_file`).
- `match_type`: Evaluation strategy (`regex`, `predicate`, `composite`).
- `patterns`: Regex patterns for argument matching (for `regex` matchers).
- `predicate`: Name of python predicate handler in `alongkit.hooks.predicates`.
- `remediation`: Explicit remediation message returned to the agent on violation.
- `enforcement`: Layers that enforce the gate, any of `runtime` (agent hooks, the default), `git` (opt-in `along hooks install --git`), `ci` (`along gates check --ci`). An unknown layer is a schema error. `alongkit.gitgates` reads its patterns (issue binding, anti-stub) from the same entries, so the layers cannot disagree. `along hook verify` prints the resulting matrix.

The catalogue defines 34 gates (14 git/CI-only commit-time checks and 20 runtime-enforced gates, some also checked in git/CI); no gate reads shell command text ([ADR-2026-12-23--gates-never-read-command-text]). The ones below are described here (the team, doc-lock, entity-deletion, session-record, provenance-drift, bounded-prompt and shared-checkout branch gates are covered in [Runtime Hooks & Gates](./topic--runtime-hooks-and-gates.md)). Commit-time content checks (`commit_issue_binding`, `commit_no_conflict_markers`, `typography`, `anti_stub_injection`, `commit_no_ai_coauthor`, `session_record_append_only`, `provenance_drift`, plus 17-23) run at pre-commit / commit-msg / CI and on demand through `along lint` (alias of `along gates check`):
1. `commit_issue_binding` (`enforcement: [git, ci]`): The commit-msg hook and CI require issue binding: `[<type>--<slug>]` or `(refs #<slug>)`, the form `/along-commit` appends. Subjects starting with `release: `, `Merge `, `Revert "`, `fixup! `, `squash! ` are exempt. The `git commit` command line is not read.
2. `commit_no_conflict_markers` (`enforcement: [git, ci]`): The pre-commit hook and CI inspect the lines the commit adds (the staged diff) for unresolved merge conflict markers at line start (`<<<<<<< `, `=======`, `>>>>>>> `). The commit message itself is not inspected, so a Markdown rule of `=======` in a message is allowed. No file class is exempt: `merge=union` files never receive markers from git, so a marker there is a real conflict too.
3. `anti_stub_injection` (`enforcement: [git, ci]`): Forbids stub markers and lazy truncation skeletons on added lines at commit time.
4. `cli_safety`: removed (ADR-2026-12-23--gates-never-read-command-text). File content via file tools stays a protocol rule; an id left in a config is ignored with a `[WARN: removed-gate]` from `along doctor`.
5. `projection_protection`: Intercepts file writes to derived projections (`.along/ISSUES.md`, `docs/INDEX.md`, `DECISIONS.md`).
6. `typography` (`enforcement: [git, ci]`): Enforces ASCII typography at commit time (no em-dashes, curly quotes, guillemets, ellipsis glyphs, or NBSP); no runtime hook.
7. `require_active_issue`: Stateful predicate requiring an active `in-progress` issue in `.along/ISSUES/` bound to the current session. It never fires on Along state under any `.along/` (except `.along/scripts/`, which is code). Its `exclude_paths` (`docs/**`, `CHANGELOG.md`) match relative to the context owning the file, so a subproject's own state and docs pass like the root's. A session bound to a subproject issue may also edit inside that issue's `write_scope` / `allowed_roots` (`along start --write-scope/--allow-root`, relative to the issue's context).
8. `test_before_stop`: At session termination (`Stop`) requires a test run recorded after the last edit, read from the run records (`alongkit.testruns`), never from command lines. A record counts when it started after the last edit and its mode covers the effective verify policy (full covers all; scoped/affected require matching mode and scope), or it is `targeted` (a target, `-k` or `--unit`); its result does not matter. Passes immediately when the working tree matches a recorded green run covering the policy. A record after the edit that does not cover the policy keeps the gate armed and states the mismatch. Documentation edits re-arm it only with the option `count_docs: true`, where doc-only edits can be satisfied by a `doc` record (`along test --doc`, running `doc_tests: [...]`). Built-in test-inert paths (`.vscode/**`, `.idea/**`, `*.code-workspace`, `.editorconfig`, `.claude/**`, `.codex/**`, `.cursor/**`) and patterns declared under `ignore_paths` do not arm the gate. On rejection, the gate message lists the modified source files.
9. `wrap_before_stop`: Intercepts session termination (`Stop`) to ensure a session log exists if an issue was marked done.
10. `projection_sync_before_stop`: At session termination (`Stop`) recompiles a stale `ISSUES.md` itself (content compared with the compiled board); it never blocks.
11. `subproject_boundary`: Enforces context localization for subprojects with their own `.along/`, preventing subproject entities from leaking to workspace root `.along/`. A folder with only a package manifest is not a subproject.
12. `worktree_env_readiness`: Verifies dependency junctions and environment config propagation before worktree tool execution.
13. `destructive_command`: removed (ADR-2026-12-23--gates-never-read-command-text). Irreversible commands are bounded by the runtime's permissions and the container; an issue, ADR or milestone file deleted from the shell is refused at commit and in CI by `entity_deletion_protection` (key continuity).
14. `require_plan_approval` (`event: [PreToolUse, Stop]`): Without an approved plan, holds a file-tool write to a repository file (not a planning or session artifact) before it runs, and at `Stop` the files the turn changed according to `git status` (baseline taken at the user's message, `alongkit.hooks.turnstate`), outside Along state and planning artifacts. Shell commands are never checked before they run; commits are not held.
15. `commit_no_ai_coauthor` (`enforcement: [git, ci]`): Rejects at commit time (commit-msg hook, CI, `along lint`) a message carrying a `Co-Authored-By:` trailer that names an AI agent. Human co-authors pass. Opt-out: `.along/config.yaml` `commits.allow_ai_coauthor: true`. See [Runtime Hooks & Gates](./topic--runtime-hooks-and-gates.md).
16. `workspace_containment`: Keeps file, search and shell `Cwd` paths inside the workspace (`alongkit.hooks.containment`). Paths are canonicalized with `os.path.realpath`, so `..` and symlinks cannot escape. Writes are allowed in the workspace (limited to `write_scope` plus `.along/` when declared), the system temp dir, the runtime brain dir of the current conversation, `~/.claude/projects/`, `~/.claude/plans/`, and trusted external `write_roots`. External `write_roots` are operator/harness-only to prevent agent self-escalation: `~/.along/config.yaml` (`repos.<exact_canonical_path>.containment.write_roots`, matched strictly by exact canonical path), `HookEvent.workspace_roots` (attached IDE/harness folders), `ALONG_WRITE_ROOTS`, session `write_roots`, and runtime-scoped user-level configs (`~/.claude/settings.json` `permissions.additionalDirectories` for Claude; `~/.codex/config.toml` `sandbox_workspace_write.writable_roots` for Codex). Repo-tracked files (`.along/rules/gates.yaml`, issue frontmatter, repo-local `.claude/` or `.codex/`) never grant `write_roots`. Reads are also allowed in declared `read_roots` (canonical; `allowed_roots` accepted as a backwards-compatible alias across host `~/.along/config.yaml` `containment.read_roots`, per-repo `repos.<exact_path>.containment.read_roots`, `.along/rules/gates.yaml`, issue frontmatter, and `along start`/`along issue update --read-root`), a worktree's main checkout, and the read-only global dirs `~/.gemini`, `~/.claude`, `~/.codex`, `~/.cursor`, `~/.along`. Global provider dirs remain read-only outside their explicit artifact subdirs, and `home`, its ancestors, and filesystem roots are rejected from `write_roots`. Credential stores (`~/.ssh`, `~/.aws`, ...) are never accessible. Set `inherit_host: false` in `repos.<exact_path>.containment` or `.along/rules/gates.yaml` to opt a repo out of host-global `containment.read_roots`. A write outside scope is denied. A read outside scope returns `ask` in interactive mode and `deny` in autonomous mode (Claude Code `bypassPermissions`, `ALONG_AUTONOMOUS=1`, or `on_violation: deny`). Multi-root workspaces resolve the Along context across all attached folders (`project_dir`, `cwd`, `workspace_roots`, and enclosing `target_path` for disjoint Along repos) while keeping nested-subproject precedence inside a single repo (`repo.find_hook_root`).

The shared-checkout branch gate `head_switch_drift` (`along commit`, the `commit-msg` hook and Stop compare the branch with the one recorded by `along start`) is described in [Runtime Hooks & Gates](./topic--runtime-hooks-and-gates.md) section 2.11a; `head_switch_protection`, which read the switch command, was removed.

Repository-state gates (17-23) declare `enforcement: [git, ci]` and no runtime layer, so the runtime pipeline skips them. `along gates check` runs their `alongkit.repochecks` handlers over the staged blobs (pre-commit) or every tracked file (`--ci`). A line containing `along: allow-<gate-id>` is exempt (for fixtures), and `exclude_paths` (fnmatch globs) exempts whole files:

17. `windows_safe_filenames`: No `<>:"|?*`, control characters, trailing dot/space or reserved device names (`CON`, `NUL`, `COM1`, ...) in any path component.
18. `untracked_exports`: `.along/dashboard.html`, `.along/DASHBOARD.md`, per-machine `.along/diagnostics/` files and the telemetry spool `.along/telemetry/` (any context depth) are never tracked ([bug--telemetry-spool-not-gitignored]). Untracking (`git rm --cached`) passes; migration Step 14 untracks diagnostics committed before the directory ignored itself, and `along doctor` reports any that remain.
19. `code_fence_language`: Every opening Markdown code fence names a language (`text` for plain output).
20. `portable_links`: Markdown link targets use no `file://` scheme and no backslashes. Inline code and fenced blocks are ignored.
21. `stable_entry_point`: Files in `scope` (default `README.md`, `docs/*`) never link into `.along/`.
22. `issue_lifecycle`: Closed issues (`done`, `cancelled`, `superseded`, ...) live in the archive `.along/ISSUES/done/YYYY/MM/` (legacy flat `done/` still recognized); open, in-progress or blocked ones never do.
23. `no_tracked_secrets`: No private key headers or well-known token shapes (AWS, GitHub, Anthropic, OpenAI, Slack, Google).

The entity graph gate spans all three layers:

24. `entity_reference_integrity`: `alongkit.entities.validate_entities` finds no dangling reference (`related`, `blocked_by`, `parent`, `superseded_by`, `duplicate_of`, `milestone`, `target_issues`, session `issues_*`) and no schema or enum violation. References resolve in the nearest `.along/`, in enclosing contexts up to the git root, in nested subproject contexts below it (`descendant_entity_keys`) and in sibling contexts of the same git repository (`sibling_entity_keys`); nested git repositories are not entered. Schema findings on archived issues are warnings. Runtime: a `Stop` predicate once git reports a changed entity file; `along wrap` (rolls back) and `along issue sync` (exit `1`) call `alongkit.gates.entity_integrity_gate`, which only warns in `shadow` mode. All three block only problems absent at `HEAD` (`gitgates.baseline_entity_problems`); pre-existing ones are printed as a warning. Git/CI: `along gates check` and `along commit` validate a snapshot of the staged (or checked-out) `.along/` against HEAD (or the range base) and block only problems the change introduces; pre-existing ones are printed as a notice. Renaming or retiring a referenced issue goes through `along issue rename` / `along issue supersede`, which rewrite the inbound references.

The managed rule pack gate also spans all three layers:

25. `rule_pack_protection`: Managed rule packs (`.along/rules/**/*.md` in any `.along/`) belong to `along rules attach`. Runtime: denies file-tool writes to them (shell edits are caught at commit by the header hash check below); `.along/rules/gates.yaml` stays editable. Git/CI: `alongkit.gitgates.check_rule_packs` runs `repochecks.check_rule_pack_integrity` over staged (or tracked) rule packs, which must carry the managed header with a body matching its `sha256`. The gate's catalogue rule is the runtime predicate, so the repository-state loop does not run it. Project guidelines go to `docs/topic--<slug>.md` or `AGENTS.md` "Project specifics"; `along rules restore` reverts a pack.

26. `wrapped_work_uncommitted` [gate: wrapped_work_uncommitted]: Intercepts session termination (`Stop`) to warn when the active session wrapped an issue but attributed files remain uncommitted on disk. Non-blocking: runs in `shadow` mode by default, emitting guidance on committing attributed files.

27. `doc_routing_compliance` [gate: doc-routing-compliance]: Enforces the Along Documentation Routing Tree. `README.md` must remain a high-level overview (no deep code fences >50 lines, no coding convention or technical reference sections >50 lines, no overall bloat >300 lines with technical reference content). `AGENTS.md` must not treat `README.md` as the conventions source of truth instead of `docs/topic--<slug>.md` or `docs/INDEX.md`. Enforced across runtime (`PreToolUse`), git `pre-commit`, and `--ci`.

Gate options: keys of a gate entry other than the definition keys (`id`, `title`, `description`, `event`, `tools`, `match_args`, `rule(s)`, `enforcement`, `enabled`) are passed to predicate handlers as `options=`. A `.along/rules/gates.yaml` entry whose `id` names a built-in gate is merged into it: keys it sets win and the rest is inherited, so an entry can just add options or set `enabled: false`:

```yaml
gates:
  - id: workspace_containment
    read_roots: ["../contracts", "../shared-lib"]   # alias: allowed_roots
    write_scope: ["packages/auth"]
    inherit_host: true
    on_violation: deny      # auto (default) | ask | deny
  - id: require_plan_approval
    enforce_unbound: true   # also hold sessions not bound to an issue (default false)
  - id: test_before_stop
    enforce_unbound: true
    ignore_paths: ["build/**", "dist/**"]  # additional test-inert paths (globs)
```

`enforce_unbound` (`require_plan_approval`, `test_before_stop`): by default these gates hold only agent sessions bound to an issue (`along start <slug>`); unbound sessions fail open. Set it to `true` to hold every session.


### 2.2 Stateful Predicate Handlers (`alongkit.hooks.predicates`)

While regex gates evaluate single tool calls in isolation, complex invariants require session state:
- `record_tool_activity()`: Records modified paths (and the files a shell command changed, from a snapshot before and after) into the per-session activity trace; command text is not read.
- `load_activity_trace()`: Reconstructs session tool call history to evaluate post-conditions.
- Predicate functions (`check_require_active_issue`, `check_test_before_stop`, `check_wrap_before_stop`, `check_uncommitted_wrap_before_stop`, `check_projection_sync_before_stop`, `check_subproject_boundary`, `check_mutation_authorization`) return a violation message string or `None`.

### 2.3 Bi-Directional Traceability Scanner (`alongkit.hooks.traceability`)

The traceability engine guarantees zero drift between written instructions and active enforcement:
- `scan_prose_anchors()`: Parses Markdown files across `AGENTS.md`, `CLAUDE.md`, `README.md`, `.along/*.md` (including `.along/PROTOCOL.md`, `.along/VISION.md`, `.along/CONSTRAINTS.md`, `.along/GLOSSARY.md`), `.along/rules/**/*.md`, `skills/**/*.md`, and `docs/**/*.md` using regex `r"(?:\[gate:\s*([a-zA-Z0-9_-]+)\]|<!--\s*gate:\s*([a-zA-Z0-9_-]+)\s*-->)"`.
- `audit_traceability()`: Correlates prose anchors against active gates loaded from YAML.
  - Reports missing anchors (gates defined in YAML with no prose badge).
  - Reports dangling badges (badges in prose with no corresponding YAML gate).
  - `TraceabilityReport.is_clean` requires zero dangling references, zero schema errors, and zero undocumented gates.
- CLI verification: `along hook verify` (or `python scripts/along_hook.py verify`) runs the audit and outputs a structured matrix report, exiting with code `1` by default when any gate lacks a prose badge (`--strict` defaults to enabled).

---

## 3. Data Flow & Execution Workflow

### 3.1 Declarative Gate Evaluation Flow

```text
[Tool Invocation Event]
          |
          v
[Declarative Engine: load_gates()]
  Reads: scripts/alongkit/hooks/default_gates.yaml
  Reads: .along/rules/gates.yaml (if present)
          |
          v
[Filter Gates by event_type and target_tools]
          |
   +------+------+
   |             |
(Regex)     (Predicate)
   |             |
   |             +--> [Execute alongkit.hooks.predicates]
   |                  Reads repository state & activity trace
   v                  Returns violation string or None
[Regex Match on Args]    |
   |                     |
   +----------+----------+
              |
         (Violation?)
          /        \
        YES         NO
         |           |
         v           v
    [GateResult:   [GateResult:
     DENY]          ALLOW]
```

### 3.2 Machine-Checked Traceability Verification Flow

```text
[Developer / Agent invokes: along hook verify]
                       |
                       v
         [audit_traceability(repo_root)]
          /                           \
         v                             v
[Parse Prose Badges]          [Load Declarative Gates]
AGENTS.md, .along/*.md,        default_gates.yaml + gates.yaml
skills/, docs/, .along/rules/
         \                             /
          v                           v
         [Cross-Reference Badges <-> Gate IDs]
                       |
        +--------------+--------------+
        |                             |
 (Clean 1:1 Match)             (Drift Detected)
        |                             |
        v                             v
[Verdict: PASSED]             [Verdict: FAILED]
Exit Code: 0                  Exit Code: 1 (lists missing/dangling)
```

---

## 4. Invariants & Failure Modes

1. **Strict Bi-Directional Traceability Invariant**:
   - Every active gate in `default_gates.yaml` MUST have at least one corresponding `[gate: <id>]` badge in scanned prose documentation (`AGENTS.md`, `.along/*.md`, `skills/`, `docs/`, or `.along/rules/`).
   - Every `[gate: <id>]` badge in documentation MUST map to an active gate in the catalogue, and every badge emitted in a gate error message MUST match its catalogue gate id.
   - `along hook verify` (and `along hook verify --strict`) MUST exit with code 0 in CI and local test suites (`tests/test_gates_traceability.py`).
2. **Deterministic Isolation**:
   - Predicate handlers and file parsers use narrow exception handling `(OSError, UnicodeDecodeError, ValueError)`. Generic exceptions (`except Exception:`) and unhandled crashes are forbidden.
3. **Repository Extensibility**:
   - Projects can extend or override default gates by adding `.along/rules/gates.yaml`.
   - Repository-specific gates are merged with `default_gates.yaml`, allowing local project rules to participate in declarative verification.
4. **Hermetic Test Guarantees**:
   - All tests for declarative gate loading, predicate evaluation, and traceability verification run strictly within throwaway temporary directories (`tempfile.mkdtemp()`).
