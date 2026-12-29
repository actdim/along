---
protocol: along
slug: runtime-hooks-and-gates
title: Runtime Lifecycle Hooks & Mechanical Gates
type: architecture
created: 2026-09-11
updated: 2026-12-27
tags: [hooks, gates, runtime, enforcement, antigravity, claude, codex, cursor, pi, typography, attribution, test-records]
sources:
  - path: scripts/alongkit/attribution.py
  - path: scripts/alongkit/repochecks.py
  - path: scripts/alongkit/hooks/engine.py
  - path: scripts/along_hook.py
  - path: scripts/alongkit/hooks/transcript.py
  - path: scripts/alongkit/hookpreflight.py
  - path: scripts/alongkit/repo.py
  - path: scripts/alongkit/hooks/adapters/claude.py
  - path: scripts/alongkit/hooks/adapters/codex.py
  - path: scripts/alongkit/hooks/patchparse.py
  - path: scripts/alongkit/hooks/adapters/pi.py
  - path: scripts/alongkit/hooks/pi_extension.ts
  - path: scripts/alongkit/hooks/turnstate.py
  - path: scripts/alongkit/testruns.py
---

# Runtime Lifecycle Hooks & Mechanical Gates

## 1. System Topology & Overview

Passive prose instructions in `AGENTS.md` and `skills/*/SKILL.md` decay as agent conversation transcripts expand. When context windows fill, probabilistic LLMs cut corners, emit forbidden non-ASCII typography (em-dashes, curly quotes, guillemets), write heredocs over shell tools, or attempt to terminate turns prematurely without executing tests.

The Along Runtime Hook and Gate System establishes deterministic, programmatic interception at the agent harness boundary. Rather than relying on fragile in-process monkey-patching or invasive Git-level hooks (`.git/hooks/*`), Along hooks directly into host agent runtime lifecycle events (`PreToolUse`, `PostToolUse`, `Stop`, `UserPromptSubmit`) supported by Google Antigravity, Claude Code, OpenAI Codex, OpenCode, DeepSeek Harness, Pi Coding Agent (`.pi/extensions/along-gates.ts` / `~/.pi/agent/extensions/along-gates.ts`), and optionally Cursor (`.cursor/hooks.json` / `~/.cursor/hooks.json`).

```text
+-------------------------------------------------------------------------+
|                         Agent Runtime Harness                           |
|       Google Antigravity (.agents/hooks.json)                           |
|       Claude Code (.claude/settings.json)                               |
|       OpenAI Codex (.codex/hooks.json)                                  |
|       DeepSeek Harness (.dsh/cordis.patch.yml)                          |
|       Pi Coding Agent (.pi/extensions/along-gates.ts)                   |
|       Cursor (.cursor/hooks.json, optional)                             |
+-------------------------------------------------------------------------+
                                   |
                         stdin (JSON / protojson)
                                   v
+-------------------------------------------------------------------------+
|                  Universal Dispatcher: scripts/along_hook.py            |
|                  --runtime <name> --event <event_type>                  |
+-------------------------------------------------------------------------+
                                   |
                                   v
+-------------------------------------------------------------------------+
|                       alongkit.hooks Pipeline                           |
|                                                                         |
|  1. Configuration & Governance (alongkit.hooks.config):                 |
|     - Modes: enforce vs shadow                                          |
|     - Audit Log: .along/diagnostics/hooks_audit.jsonl                   |
|                                                                         |
|  2. Stateless Content Gates (alongkit.hooks.gates):                     |
|     - TypographyGate: blocks non-ASCII typography (table in typography) |
|     - ProjectionProtectionGate: blocks manual edits to ISSUES.md/INDEX  |
|                                                                         |
|  3. Runtime Adapters (alongkit.hooks.adapters):                         |
|     - AntigravityAdapter: JSON { decision: "deny" | "allow" }          |
|     - ClaudeCodeAdapter: exit code 0 (allow) / 2 (deny + stderr)        |
|     - CodexAdapter: exit code 0 (allow) / 2 (deny + stderr)             |
|     - DeepSeekHarnessAdapter: exit code 0 (allow) / 2 (deny + stderr)   |
|     - PiAdapter: exit code 0 (allow) / 2 (deny + stderr -> { block })   |
|     - GenericCliAdapter (Cursor / generic): exit 0 (allow) / 2 (deny)   |
+-------------------------------------------------------------------------+
```

---

## 2. Core Components & Engine Implementation

### 2.1 Canonical Event Models (`alongkit.hooks.models`)
- `HookEventType`: Enumerates `PreToolUse`, `PostToolUse`, `PreInvocation`, `PostInvocation`, `Stop`, and `UserPromptSubmit`.
- `HookEvent`: Carries normalized event data (`tool_name`, `tool_args`, `workspace_root`, `conversation_id`, `step_idx`).
- `GateDecision`: Categorizes decisions into `allow`, `deny`, `ask`, and `force_ask`.
- `GateResult`: Carries the final decision, remediation message, gate identifier, and optional argument overwrites.

### 2.2 Gate Implementations (`alongkit.hooks.gates`)
1. **`TypographyGate`** (`typography`):
   - Runs at commit only (`enforcement: [git, ci]`: pre-commit, CI and `along lint`); there is no runtime hook on file writes.
   - Uses `alongkit.typography.findings()` to scan text payloads.
   - Forbids em-dashes (U+2014), en-dashes (U+2013), math minus (U+2212), curly quotes (U+201C, U+201D), guillemets (U+00AB, U+00BB), ellipsis glyphs (U+2026), and non-breaking spaces (U+00A0, U+202F, U+200B).
   - Exempts localized resource directories (`locales/`, `i18n/`, `translations/`).
   - Returns exact 1-based line numbers and character descriptions in remediation messages.
2. **`ProjectionProtectionGate`**:
   - Intercepts file mutation tools.
   - Prevents direct manual writes to compiled projection views (`.along/ISSUES.md`, `docs/INDEX.md`).
   - Instructs agents to mutate atomic files (`.along/ISSUES/<type>--<slug>.md`) and run compiler sync commands.
3. **`DocRoutingComplianceGate`** (`doc_routing_compliance`):
   - Intercepts file mutation tools (`write_to_file`, `replace_file_content`, etc.).
   - Enforces the Along Documentation Routing Tree: `README.md` must remain a high-level overview.
   - Forbids deep code fences (>50 lines) and oversized coding convention or technical reference sections (>50 lines) directly in `README.md`.
   - Forbids `AGENTS.md` from referencing `README.md` as the conventions source of truth instead of `docs/topic--<slug>.md` or `docs/INDEX.md`.
   - Enforced across runtime hooks, git `pre-commit`, `--ci`, `along kb sync`, and `along doctor`.

### 2.3 Declarative Extension & Traceability Matrix
Beyond hardcoded Python gates, Along provides an extensible, declarative YAML gate catalogue (`default_gates.yaml` and `.along/rules/gates.yaml`) enforcing 34 canonical gates. Fourteen of them are git/CI-only commit-time checks (commit-issue binding, conflict markers, AI co-author trailers, typography, anti-stub, code fences, links, entry point, filenames, exports, issue lifecycle, session records, provenance drift, and secrets; run on demand by `along lint`). The remaining 20 gates enforce runtime lifecycle hooks (some also enforced in git/CI), including `require_plan_approval` (file-tool target path before the write, `git status` at turn end), `entity_deletion_protection` (file tools at runtime, key continuity at commit and in CI), `head_switch_drift` (see 2.11a), `worktree_env_readiness`, and `workspace_containment`, which keeps file, search and shell-cwd paths inside the workspace; see [Declarative Gates](./topic--declarative-gates-and-traceability.md). The catalogue is verified bi-directionally against prose badges (`[gate: <id>]`) via `along hook verify`.
For full specification and architecture, see [Declarative Gate Engine & Traceability Matrix](./topic--declarative-gates-and-traceability.md).


### 2.4 Runtime Adapters (`alongkit.hooks.adapters`)
- **`AntigravityAdapter`**: Translates Google Antigravity IDE (`toolCall.name`/`toolCall.args`, `TargetFile`, `CodeContent`, `ReplacementContent`, `ReplacementChunks`, `multi_replace_file_content`, `view_file_outline`, `view_code_item`) and Antigravity 2.0 (`write_file`, `edit_file`, `read_file` with `Path`, `Content`, `Replacement`, `Target`) JSON payloads to canonical `HookEvent`s. On `PreToolUse`, returns JSON stdout using only Antigravity's protojson-supported fields (`decision`, `reason`, `permissionOverrides`, `overwrite`), encoding advisory `result.notice` messages in `reason` and omitting `systemMessage` and `additionalContext`; returns `{}` on `PostToolUse`.
- **`ClaudeCodeAdapter`**: Translates Anthropic Claude Code payloads to `HookEvent`, mapping `Write` to `write_to_file`, `Edit`/`MultiEdit`/`NotebookEdit` to `replace_file_content`, `Bash`/`PowerShell` to `run_command`, and `Read`/`Grep`/`Glob` to the read tools; `session_id` becomes the event's session id. Responses: exit 0 for allow; exit 2 with the remediation on `stderr` for a denial; exit 0 with `hookSpecificOutput.permissionDecision: "ask"` for an ASK (the user decides); on `Stop` with `stop_hook_active: true` a denial is reported once as a `systemMessage` instead of forcing another continuation.
- **Manifest matcher superset (`alongkit.hooks.config`)**: Every runtime manifest (`get_antigravity_hook_manifest`, `get_claude_hook_manifest`, `get_codex_hook_manifest`, `get_cursor_hook_manifest`, `get_dsh_hook_manifest`) derives its `PreToolUse` matcher from `runtime_gate_tool_union()` over `default_gates.yaml` (every enabled `runtime`-enforced gate) merged with that runtime's own tool aliases (such as `ANTIGRAVITY_PRE_TOOL_ALIASES` / `ANTIGRAVITY_POST_TOOL_ALIASES`), so invariant gates (`workspace_containment` reads/searches, `entity_deletion_protection` deletes), multi-chunk edits (`edits`, `ReplacementChunks`, `multiedit` via shared `normalize.apply_multi_edit_content`), and `bounded_prompt_gate` subagent tools always reach `along_hook.py`. `along doctor` audits installed hook manifests for missing gate tools (including Antigravity, Claude, Codex, Cursor, and DSH aliases) and reports explicit runtime narrowings (`RUNTIME_HOOK_NARROWINGS`).
- **Claude Code hook schema**: `along hook install --runtime claude [--global]` writes the nested schema Claude Code reads, `{"matcher": ..., "hooks": [{"type": "command", "command": ..., "timeout": 30}]}`, for `PreToolUse` (all Claude aliases including `Write`, `Edit`, `MultiEdit`, `NotebookEdit`, `Bash`, `PowerShell`, `Read`, `Grep`, `Glob`, `LS`, `Task`, `Agent`, `TodoWrite`, `SendMessage` plus the `default_gates.yaml` runtime union), `PostToolUse` (edits, shells, and `ExitPlanMode`), `Stop` and `UserPromptSubmit` (no matcher; records the time of the user's last message, see 2.8). Legacy flat `{matcher, command}` entries, which Claude Code ignores, are migrated in place; foreign hooks are kept.
- **`CodexAdapter` & Codex hook schema**: `along hook install --runtime codex [--global]` writes the nested schema Codex CLI (`0.172+`) reads, `{"matcher": ..., "hooks": [{"type": "command", "command": ..., "timeout": 30}]}` under `"hooks"`, for `PreToolUse`, `PostToolUse` (both including `functions\.apply_patch` and `mcp__.*`), `Stop`, and `UserPromptSubmit` (every entry calling `along_hook.py --runtime codex`). Legacy flat `{matcher, command}` entries, root-level event wrappers, duplicates, and stray `--runtime claude` entries are migrated and scrubbed in place while keeping foreign hooks; `along doctor` reports flat entries, wrong `--runtime` targets, and missing events as `[FAIL]`, and warns on untrusted local `.codex/hooks.json`. Because Codex CLI `0.172+` wraps hook commands via `powershell.exe -Command` on Windows (which coerces native exit code 2 and fails open) and skips newly-written `"source": "user"` (`~/.codex/hooks.json`) hooks until reviewed via `/hooks` (or `--dangerously-bypass-hook-trust` for `codex exec`), `CodexAdapter` translates `PreToolUse`, `PostToolUse`, `Stop`, and `UserPromptSubmit` payloads to `HookEvent`, maps `apply_patch` / `functions.apply_patch` (string or `patch`/`input`/`diff`/`changes` dict) and shell `apply_patch` heredocs via `alongkit.hooks.patchparse.parse_patch_operations` into `TargetFile`, `TargetFiles`, `DeletedFiles`, and added-only `ReplacementContent`/`content`, enforces multi-file write/delete/containment gates on every touched or deleted path, records `PostToolUse` `edit` ledger events for every non-deleted target, and formats exit code `0` JSON stdout (`hookSpecificOutput.permissionDecision: "deny"` on `PreToolUse`; `decision: "block"` on `Stop`/`PostToolUse`/`UserPromptSubmit`, respecting `stop_hook_active`) so both `apply_patch` and `Bash` blocks enforce cleanly across Windows and Unix. (Note: `@agentclientprotocol/codex-acp` `2.14.0` filters `_codex/hooks/list` on `source === "sessionFlags"` while Codex `0.172.0` reports `"source": "user"` for `~/.codex/hooks.json`, so ACP sessions require trusting `~/.codex/hooks.json` in Codex `/hooks` first.)
- **`DeepSeekHarnessAdapter`**: Translates DeepSeek Harness (DSH) lifecycle events mounted through `@deepseek-ai/dsh-hooks-claude-code`. Normalizes Windows (`tool-pwsh`) and Unix (`tool-bash`) execution to `run_command`, filesystem mutations (`tool-fs`, `fs_write`, `fs_edit`) to `write_to_file` and `replace_file_content`, and search (`tool-fs-search`) to `find_by_name`. Formats exit code 0 for allow, and exit code 2 with the stderr remediation message for gate denials. Configured via `along hook install --runtime dsh` into `cordis.patch.yml`.
- **`GenericCliAdapter`**: Translates generic CLI tool invocations, terminal proxy wrappers, Cursor (`.cursor/hooks.json` / `~/.cursor/hooks.json`), and OpenCode to `HookEvent`. Normalizes Cursor's lifecycle events (`preToolUse`, `beforeShellExecution`, `beforeFileEdit`, `beforeReadFile`, `postToolUse`, `afterShellExecution`, `afterFileEdit`, `stop`, `beforeSubmitPrompt`), native tool names (`Shell`, `Read`, `Write`, `Edit`, `StrReplace`, `Delete`, `Grep`, `Glob`, `LS`, `Task`, `TodoWrite`, `run_terminal_cmd`, `beforeReadFile`, `workspace_roots`), and arguments across tool types, supports plain command strings as fallback `run_command`, and formats exit code 0 for allow or exit code 2 with stderr remediation message for gate denials. `get_cursor_hook_manifest` emits `preToolUse`, `postToolUse`, `stop`, and `beforeSubmitPrompt` (invoking `--event UserPromptSubmit`). Cursor's remaining platform limits are recorded in `RUNTIME_HOOK_NARROWINGS['cursor']` (`unexpressible_tools`: `view_image`, `send_message`, `spawn_subagent`, plus IDE editor-tab/`@`-mention reads bypassing hooks; `missing_capabilities`: `ask`, `global_installer_hooks`) and reported by `along doctor`. For OpenCode 2.3.2+, read-only tools (`read`, `glob`, `grep`, `webfetch`, `list`) are explicitly allowlisted to canonical read/search tools without `unmapped_tool` audit noise, while non-read-only tools (`skill`, `task`, `todowrite`) map to canonical gated tools (`invoke_subagent`, `Task`, `write_to_file`).
- **OpenCode V2 Plugin Contract (2.3.2+)**: `along hook install --runtime opencode` installs the V2 plugin (`{ id: "along-gates", setup }`) using `tool.hook("execute.before"|"execute.after")`, `session.hook("experimental.idle"|"prompt")`, and `shell.hook("create.before")`. `experimental.idle` (excluding `background: true`) serves as the Stop-equivalent signal, deduped per session turn. `along doctor` reports `mechanical` for OpenCode only after validating the installed plugin against the 2.3.2 contract and observing a lifecycle heartbeat (`Stop`/`experimental.idle`/`UserPromptSubmit`).
- **`PiAdapter` & TypeScript Extension Bridge (`pi_extension.ts`)**: `along hook install --runtime pi` writes `along-gates.ts` into `.pi/extensions/along-gates.ts` (local) or `<pi_home>/extensions/along-gates.ts` (global, defaulting to `PI_CODING_AGENT_DIR` or `~/.pi/agent`). The extension subscribes to `before_agent_start` (`UserPromptSubmit`), `tool_call` (`PreToolUse`, returning `{ block: true, reason }` on non-zero exit), `tool_result` (`PostToolUse`), and `agent_end` (`Stop`). `PiAdapter` (`scripts/alongkit/hooks/adapters/pi.py`) normalizes Pi's built-in tools (`bash` -> `bash`, `read` -> `read_file`, `write` -> `write_to_file`, `edit` -> `replace_file_content` mapping `newText` -> `ReplacementContent`/`content`) before gate evaluation so `normalize.fail_closed` avoids `unmapped_tool` entries, and `hookpreflight` fast-allows in-workspace `read` operations outside `docs/` and `.along/`.

### 2.5 Execution Pipeline & Dispatcher (`alongkit.hooks.engine` & `scripts/along_hook.py`)
- `HookEngine`: Evaluates incoming events sequentially against all registered gates (both built-in and declarative).
- `along_hook.py`: Universal CLI driver handling process I/O, error recovery, adapter dispatch, and `verify` audit.
- **Engine stop** (`HookEngine._engine_stop`, before the gate loop): when the engine does not fit the repository (`alongkit.enginefit.context_fit`: the repository is at a newer protocol version or layout revision, or below the supported range) the pipeline answers by itself and runs no gate. A write, a delete, a shell command, a subagent and a tool no adapter maps are denied; a prompt is denied where the runtime can refuse one (Claude Code, Codex, DeepSeek Harness, Cursor); a read or a search is allowed; a Stop is allowed with the message. It is a precondition of the pipeline and not a catalogue gate: no profile or mode switches it off, it is audited under the name `engine_fit`, and its denial is not an unresolved gate denial, because nothing the agent does settles it. No command is let through, the fix included (see 2.11): the user runs it. On the first prompt of a session in the Along source repository the engine also adds one notice when the installed engine lags behind its source. See [One Installed Engine](./topic--setup-and-workflow.md#one-installed-engine).
- **Activation** (`alongkit.hookpreflight`, stdlib only, before the dependency bootstrap): the gates apply only inside an Along context. A context is an Along installation (`repo.is_installed`): a `.along/` holding Along state (`repo.STATE_ENTRIES`: `ISSUES`, `HISTORY.md`, `DECISIONS`, `.protocol-version`, ...; an empty `.along/` or one with only what Along writes on its own - `diagnostics/`, `scripts/`, `artifacts/`, `.session/`, `.migration-backup/` - is not), a legacy `.agents/` with Along entities, or a declared root. A bare `AGENTS.md` does not activate anything: it is a tool-agnostic convention and, in a subfolder, a folder guide. Outside a context the hook allows and exits without loading dependencies; `Read`/`Grep`/`Glob` inside the root and outside `docs/` and the state directory are answered the same way. Progress notes of the bootstrap are suppressed in hooks, since hook stderr lands in every tool result.
- **Order: preflight, bootstrap, preflight again** (`along_hook._preflight_or_load`): finding the root of a `cwd` without its own `.along/` asks for the declared roots in `~/.along/config.yaml`, and the interpreter that runs the hook usually has no `ruamel.yaml`. `repo._context_roots_absent` first answers with the standard library, and only when the file certainly declares none (a plain top-level mapping without `context_roots`, or with `context_roots: []`, as in the default config). In any other case `repo.configured_context_roots` raises `bootstrap.MissingDependency`; the hook then re-executes in the cached runtime environment with the same stdin and asks the preflight again. A missing package is never read as "no declared roots": that would switch the gates off for a repository declared only there. The decision is therefore the same for a `cwd` at the root and in a subfolder.
- **Declared roots** (`repo.declared_root`): a directory whose Along state lives elsewhere, for example a nested personal repository, declares it with `<!-- along-root: .local -->` in its `AGENTS.md`, or without touching shared files in `~/.along/config.yaml`:

  ```yaml
  context_roots:
    - workspace: D:/work/product/src
      root: .local
  ```

  State then resolves to `<root>/.along/` (`repo.state_dir`), while gates keep evaluating paths against the declaring directory; paths inside the state directory are matched as `.along/...`.
- Subcommand `along hook install`: Scaffolds runtime hook configurations (`.agents/hooks.json` for Antigravity, `.claude/settings.json` for Claude Code, `.codex/hooks.json` for OpenAI Codex, `plugins/along-gates.js` for OpenCode, `.dsh/cordis.patch.yml` for DeepSeek Harness, `.pi/extensions/along-gates.ts` for Pi Coding Agent, `.cursor/hooks.json` for Cursor). Accepts `--runtime {antigravity,claude,codex,cursor,opencode,dsh,pi,all}`. Also turns off AI commit attribution where the runtime documents a key for it (see 2.7). Global and local installs, in every repository (the Along source repository included), resolve the installed `along_hook.py` (`$ALONG_ENGINE_DIR/bin`, then `$ALONG_HOME/bin/along_hook.py` / `~/.along/bin/along_hook.py`, then the engine the command runs from) via `resolve_installed_hook_script` and fail cleanly if none exists on disk; a repository's own `scripts/along_hook.py` is never selected, and `along doctor` flags a relative hook path in any project manifest. `opencode_plugin.js` and `pi_extension.ts` likewise check `ALONG_HOME`, `~/.along/bin/along_hook.py`, and `ALONG_HOOK_SCRIPT`.
- Subcommand `along run <cmd...>` (and `along_hook.py run <cmd...>`): Command proxy wrapper evaluating `run_command` through `HookEngine` prior to execution. Provides mechanical gate enforcement in environments without native PreToolUse lifecycle hooks (CI and external terminals).
- Subcommand `along hook verify`: Audits bi-directional traceability between prose badges and YAML gates (failing by default on missing badges or dangling references).

### 2.6 End-of-Turn Result Check (`alongkit.hooks.turnstate`)
Gates do not predict harm from command text: whether a shell command writes is not decidable before it runs (`debt--gate-simplification`). `require_plan_approval` (catalogue `event: [PreToolUse, Stop]`) judges facts instead:
- **Before a file-writing tool** (`PreToolUse`): the target path. It holds a write to a repository file that is not a planning or session artifact while no plan is approved. Shell commands are never checked before they run. Compiled projections (such as `.along/ISSUES.md`, `.along/DECISIONS.md`, `docs/INDEX.md`, or package-level indexes like `packages/<pkg>/docs/INDEX.md` carrying `protocol: along` and `type: index`) are not plan-governed (`closeout.is_compiled_projection`).
- **Baseline** (`UserPromptSubmit`): `turnstate.snapshot` records `git status --porcelain -uall` plus content hashes of the dirty files as `turn_baseline` in the session activity trace.
- **At turn end** (`Stop`): `turnstate.changed_since` compares the working tree with the baseline. Paths the turn changed outside Along state (`.along/**`, except `.along/scripts/**`), compiled projections, and planning artifacts, with no approved plan, hold the turn once: `PLAN_REQUIRED [gate: require-plan-approval]: this turn changed <files> ... Ask the user: approve (...) or revert (...)`. The Stop check filters mutations by session-attributed writes, so that writes a concurrent session recorded are not attributed to the active turn. Explicit writes (file tools, and targets parsed from a shell command line) go to `turn_writes`. A shell command's tree diff (snapshot at `PreToolUse`, compared at `PostToolUse`) goes to `turn_shell_writes`: it also takes in whatever other sessions wrote while the command ran, so it is a weaker claim [bug--shell-snapshot-steals-foreign-writes]. The rule is the same whatever the session wrote: a change is excused only when another session recorded it in its `turn_writes` (never its `turn_shell_writes`) and this session did not write it explicitly. A path this session holds only through a shell diff is excused when another session wrote it explicitly, and counts otherwise. A session's previous turn counts too: on `UserPromptSubmit` its `turn_writes` move to `prev_turn_writes` with `prev_turn_end`, and another session's Stop also excuses those paths when that turn ended after its own turn started (one previous turn only) [feat--gate-denial-lifecycle]. A change no session recorded counts, because the hook cannot tell the user's editor from a write through a tool it does not see (an MCP tool, for example); an edit made by hand during a turn is held and can be acknowledged with `along gates ack`. Files already dirty before the turn and unchanged are not attributed to it; content decides, so a file another session only staged or unstaged (` M` to `M `, same hash) is unchanged. A path attributed to a live issue of another session (its edit events in that issue's ledger, the attribution `along session list` shows) is excused too when this session recorded no write to it, however many turns ago that session wrote it [bug--stop-hook-uncommitted-false-positives].
- **Bounded Stop retries**: `HookEngine._stop_bound()` (`scripts/alongkit/hooks/engine.py`) caps consecutive denied `Stop` events per session and turn at `STOP_RETRY_MAX = 2` (keyed by `turn = session.last_user_prompt_at(root, key) or ""` in the activity trace's `stop_streak`). On the 3rd consecutive denied `Stop` in one turn, it allows the turn to end with `notice` prefixed by `STOP_BOUND_PREFIX` (`"[Along] Not enforced again this turn"`, `scripts/alongkit/hooks/models.py`) and records an audit entry with mode `"stop-bound"`. Claude Code (`scripts/alongkit/hooks/adapters/claude.py`) and Codex (`scripts/alongkit/hooks/adapters/codex.py`) adapters also check `stop_hook_active` to emit the same `systemMessage` with exit `0`, and `GenericCliAdapter` (`scripts/alongkit/hooks/adapters/generic.py`) and `PiAdapter` (`scripts/alongkit/hooks/adapters/pi.py`) return exit `0` with `result.notice` when it starts with `STOP_BOUND_PREFIX`. Antigravity still gets ASK for file-tool holds.
- **Forged approvals and worktrees** ([bug--worktree-remove-revokes-approval]): at `Stop`, `_revoke_forged_approval` revokes a plan approval that a binding or blackboard state gained this turn without an `approve` event in the issue's ledger since the turn started. A session bound inside a worktree records the context `.along/worktrees/<slug>`; the worktree's `.session/<slug>` is linked to the primary, so its ledger and state live in the primary checkout. Once the worktree is gone, `session.live_context` resolves that context to the primary (in `binding_context`, the Stop check and `append_event`), and `along worktree remove` merges the worktree's `plan-approvals.jsonl` into the primary and rebinds sessions bound to the worktree (`session.merge_plan_approvals`, `session.rebind_context`), so `along plan status` in the parent still shows the approval as confirmed on this machine. When the ledger to judge by is missing, the hook prints a notice naming the slug and the missing path and does not revoke: a missing ledger is not a forgery.
- **Commits** (`along commit`, `git commit`) are not held by this gate.
- **Process hangs** are handled by runner timeouts; there is no circuit breaker and Stop gates do not wait on one.

### 2.7 Commit Attribution Policy (`alongkit.attribution`)
Agent runtimes append `Co-Authored-By:` trailers naming themselves (for example `Claude ... <noreply@anthropic.com>`). GitHub resolves the trailer email to an account and lists the vendor as a repository contributor; undoing it later needs a history rewrite and a force-push. The `commit_no_ai_coauthor` gate (`enforcement: [git, ci]`) and the attribution settings keep the trailers out in three layers:

| Layer | Where | What it does |
| :--- | :--- | :--- |
| Runtime config | `along hook install --runtime claude` | Sets `attribution.commit = ""` and legacy `includeCoAuthoredBy = false` in `settings.json`; other keys are kept. |
| Runtime config | `along hook install --runtime cursor --global` | Sets `attribution.attributeCommitsToAgent = false` in `~/.cursor/cli-config.json`. |
| Reconcile | `along hook attribution [--runtime claude\|cursor\|all]`, `install.ps1` / `install.sh`, every `/along-update` run | `reconcile_attribution` writes only the attribution keys above, only for runtime homes that already exist, even when the install is up to date. `--no-hooks` skips it in `/along-update`. |
| Gate | `commit_no_ai_coauthor` (`gitgates.check_message`) | Rejects a commit whose message carries an AI co-author trailer, at commit time (commit-msg hook, CI, `along lint`). Human co-authors pass. |
| Commit engine | `/along-commit` | Strips AI co-author trailers from the message before committing. |

Codex and Antigravity document no attribution key; for them the gate and `/along-commit` are the only layers. Opt out per repository with `.along/config.yaml`:

```json
{ "commits": { "allow_ai_coauthor": true } }
```

### 2.8 Agent-Session Binding & Plan Approval (`alongkit.session`)
Several agent sessions may work in one repository at once, so gates never read a repository-wide "active issue". Each session is bound to one issue:

- **Binding**: `along start <slug>` writes `.along/.session/bindings/<runtime>--<session_id>.json` (`slug`, `context`, `plan_approved`, `approved_slug`, and optional `scope: {issues, paths}`). The session id comes from the hook payload (`session_id`, antigravity conversation id) and, for CLI calls, from `CLAUDE_CODE_SESSION_ID`, `ANTIGRAVITY_CONVERSATION_ID`, `CODEX_SESSION_ID` or `ALONG_SESSION_ID` (+ `ALONG_SESSION_RUNTIME`). Bindings live in the outermost `.along/` of the workspace (up to the git top, never `~/.along`); `context` names the `.along/` the issue belongs to, so a session bound to a subproject issue is visible at the root. Session `scope` (managed via `along session scope add|remove|show|clear`) belongs to the session, survives switching the active issue with `along start`, and preserves the binding file even when `slug` is cleared until `scope` is emptied.
- **Session scope and containment**: Scope issue entries (`<ctx>:<type>--<slug>`, relative to `binding_root`) cover their context for `require_active_issue` and `subproject_boundary` only while the referenced issue is `in-progress`. Scope path entries cover `require_active_issue` only and do not bypass `subproject_boundary`. `containment.issue_scope` appends scope paths and in-progress scope issue contexts only when a `write_scope` narrowing is already declared; an empty `write_scope` stays empty so session scope never narrows workspace writes. Plan approval and activity attribution remain on the bound issue.
- **Resolution** (`session.resolve_active_session`): `ALONG_ISSUE_SLUG` (runner) > own binding > the single in-progress blackboard not bound to another session > none. Several unbound candidates are `ambiguous`: gates refuse and point at `along start <slug>`. A single candidate names the issue, but its blackboard's `plan_approved` counts only for the session bound to it (or a runner's `ALONG_ISSUE_SLUG`): an unbound session with a known id never inherits the approval of a blackboard whose session ended. Runtimes that pass no session id keep it.
- **Plan approval**: `along start` binds with `phase: planning`, `plan_approved: false`. Write draft plans directly into `.along/ISSUES/<key>/plan.md` and run `along plan draft <slug>` (`plan_status: needs-approval`), never in temp or scratch directories. Approval is recorded per session when the user accepts a plan in Claude Code (`PostToolUse` on `ExitPlanMode`; the plan text from `tool_input.plan` is written into `.along/ISSUES/<key>/plan.md`, or kept as `pending_plan` in the binding until the first `along start`), or by `along plan approve [<slug>]` in place after the user's explicit yes (`--plan-file <path>` optionally imports from an external path), which is refused while `plan.md` is missing or still the scaffold (`session.is_scaffold_plan`); an approval given before `along start` carries over to the first bound slug, and an `ExitPlanMode` approval carries over to a newly started slug until the user's next message (the plan is recorded under the new slug). `along start --approved` is for scripted runs.
- **Issue plans approved ahead** ([feat--pre-approved-plans], ADR-2026-10-23--issue-plans-approved-ahead): an issue's plan is `.along/ISSUES/<key>/plan.md` (`session.plan_path`; a plan written into an issue's blackboard `plan.md` is moved there on first use). Every CLI or `ExitPlanMode` approval of a slug with a ticket also sets the ticket's `plan_status: approved` (`session.approve_issue_plan`) and appends `{slug, event: approve, at, via, session}` to `.along/.session/plan-approvals.jsonl`; `along plan rework` appends `event: rework`. `along plan draft <slug>` scaffolds/validates `.along/ISSUES/<key>/plan.md` and sets `plan_status: needs-approval`; `along plan approve <slug>` before `along start` approves it ahead (both resolve across nested subprojects without creating a blackboard). `along start` binds approved when `session.issue_plan_state` is `ready` (status `approved` and the log's last event for the slug an approval). The plan gate denies file-tool writes to the log (`APPROVAL_RECORD_PATTERNS`) and file-tool edits of a ticket that add `plan_status: approved` (`_sets_plan_approved`), while allowing pre-approval writes to `.along/ISSUES/<key>/plan.md` and `plan_status: needs-approval`; at Stop it reports tickets the turn changed that say `approved` with no logged approval (`_unlogged_plan_approvals`).
- **User reply check** (`session.record_user_prompt`, `session.check_cli_approval`): the Claude Code `UserPromptSubmit` hook records the time of the user's last message in `.along/.session/prompts/<key>.json` (it does not bind the session). CLI approvals (`along plan approve`, `along start --approved`, `along scratch approve|phase --approve|update --approve`) are refused when the plan file changed after that message ("plan changed after the user's last message; show it and wait for a reply"); with no recorded message they pass as `approved_via: cli-unverified`. Bindings record `approved_via` (`exit-plan-mode` | `cli` | `cli-unverified`), `approved_at` and `plan_sha256`. The denial hint reads: "EnterPlanMode / ExitPlanMode, or write the plan directly into .along/ISSUES/<key>/plan.md ('along plan draft <slug>'), show that path, and run 'along plan approve <slug>' after the user's yes".
- **Plan-approval next-step hint** ([feat--plan-approval-denial-storm], `scripts/alongkit/hooks/predicates.py`): `_bump_plan_gate_streak()` tracks consecutive `PreToolUse` `require_plan_approval` holds per `(slug, plan_state)` in the activity trace (`plan_gate_streak`). Holds 1 and 2 keep the standard `PLAN_REQUIRED [gate: require-plan-approval]: ... Fix: <approve>.` text. Starting at hold 3 (`PLAN_GATE_HINT_AFTER = 3`), the message switches to `Next step: <_plan_next_step(...)> (hold <count> for this plan state; every further edit is held the same way).`. `_plan_next_step()` is read-only and returns one state-specific instruction covering unbound sessions (`along start <slug>`), missing plans (`along plan draft <slug>`), `needs-approval`, `needs-rework` (`along plan revise`), unconfirmed machine approvals, and `PLAN_READY` sessions not yet in an edit phase (`along start <slug>`). `Stop` holds use `_plan_next_step()` directly inside `Ask the user: approve (...)`.
- **What the plan gate holds** (see 2.6): file-tool writes to repository files before approval, and at turn end the files the turn changed according to `git status`. Shell commands are never classified before they run. File-tool writes to `.along/ISSUES|SESSIONS|.session|diagnostics` (spike issues included), compiled projections (`closeout.is_compiled_projection`), and planning artifacts (`implementation_plan.md`, `walkthrough.md`, `living_plan.md`) pass, and the end-of-turn check ignores Along state under `.along/` (except `.along/scripts/`), so an issue can be written and started before a plan exists.
- **Unbound sessions**: `require_plan_approval` and `test_before_stop` hold only sessions bound to an issue (`along start`, or `ALONG_ISSUE_SLUG` from a runner). A repository that wants unbound sessions held too sets `enforce_unbound: true` for those gates in `.along/rules/gates.yaml` (this repository does). `require_active_issue` is unaffected: source edits still need an in-progress issue.
- **Closing needs an approved plan**: `along wrap --status done` refuses unless a plan is recorded and approved for close, with or without a blackboard (a plan approved ahead counts), and the closeout verdict lists `plan not approved` (`decisions.plan_approval(..., "close")` over `session.plan_approved_for_close`: blackboard `plan_approved` or a logged approval event, from any session; front matter alone does not count). `--force-reason` passes it under the bypass rules. `done` closes only through wrap: `along issue done` refuses it and closes `superseded`, `duplicate` and `cancelled` only. The rule is read at close time; tickets already in `done/` are never re-judged. [bug--wrap-ignores-plan-approval], [debt--unify-lifecycle-decisions]
- **Completion tokens**: `along wrap` purges the blackboard and every binding of the wrapped slug. The wrapping session, if its plan for that slug was approved, keeps a token in its binding (`completed: [{slug, approved_at, wrapped_at}]`; `slug` and approval cleared). The token is ignored after 72 h (by `wrapped_at`), survives `along start <other>`, and leaves with the binding (`along session gc`). `along scratch purge` leaves no token. Tokens and closeout approvals serve `along session close` and the `wrapped_work_uncommitted` warning; commits are not held by `require_plan_approval`.
- **No shell parsing** (2.11): no gate reads command text, so tests and builds run in every phase without a special case. Only the Codex `apply_patch` envelope is parsed (`patchparse`).
- **Session root**: the hook evaluates against the session's project, not the agent's current shell cwd (which follows `cd`). With Claude Code, `CLAUDE_PROJECT_DIR` anchors the root whenever the cwd lies inside it (`repo.find_session_root`), so session bindings and containment survive a `cd` into a nested `.along/` context.
- **Entity reference integrity**: the Stop predicate runs only after an entity file changed and blocks only problems absent at `HEAD` (`gitgates.baseline_entity_problems` validates a `git archive` snapshot of every `.along/` entity dir); problems already committed are left to `along doctor --entities`. Schema findings on archived issues (`.along/ISSUES/done/`: enums, dates, slug, dangling milestone) are warnings marked `(archived issue)`, so an older archive never fails `along update` or `issue sync`; dangling issue references stay errors there too. `along doctor --fix` is not read-only for the plan gate. References resolve upward (enclosing contexts up to the outermost one below home, crossing nested git / submodule boundaries; the snapshot check adds the working-tree keys of contexts above the git top, `gitgates.outer_context_keys`) and downward (nested subproject contexts, `entities.descendant_entity_keys`) and sideways (sibling contexts of the same git repository, `entities.sibling_entity_keys`).
- **Repository-level `.along/.session/state.json`** is read only for runtimes that pass no session id; `purge` removes it when it points at the purged slug.
- **Housekeeping**: `along plan status`, `along session bindings`, `along session gc [--dry-run]` (bindings older than 72 h or without a blackboard; unbound blackboards of closed issues are archived into the session log and removed, those of missing issues only reported). `along scratch purge` / `along wrap` remove the slug's bindings (`along wrap` keeps the wrapping session's completion token).
- **Activity trace** (`test_before_stop`): per session in `.along/diagnostics/activity/<key>.json`; edits under `.along/` are not source edits, and documentation edits (Markdown anywhere, anything under a `docs/`) count only when the gate sets `count_docs: true` (this repository does, since its suite tests Markdown). Under `count_docs: true`, doc-only edits can be satisfied by a scoped run of Markdown-facing tests (`along test --doc` or `python .along/scripts/test.py --doc`, running declared `doc_tests: [...]` from `.along/rules/gates.yaml`) rather than the full suite. Built-in test-inert paths (`.vscode/**`, `.idea/**`, `*.code-workspace`, `.editorconfig`, `.claude/**`, `.codex/**`, `.cursor/**`) and patterns declared under `ignore_paths` in `.along/rules/gates.yaml` update neither edit timestamp and never arm `test_before_stop`. On turn completion rejection, the Stop gate message lists up to 5 modified source files. Only what the gates let through is recorded: an edit on `PostToolUse` (the tool succeeded), so changes made outside the session or writes a gate rejected never count. Test runs are not taken from the trace: the gate reads the run records (`testruns`, `.along/diagnostics/test_runs.json` of the hook root, the bound context and the contexts above them). A record counts when its `started` time is after the last edit and its mode covers the approved policy, or it is `targeted` (a run of a target, `-k` or `--unit`); its result does not matter. `along test`, `.along/scripts/test.py`, a scaffolded test hook, commit and wrap record runs; a raw `pytest` or `npm test` records nothing and does not count, even in a repository without a lifecycle hook. `doc` and `targeted` records never stand for a run of the tree (`covers_run`), so commit, wrap and bump still run the suite. A covering run after the last edit resets `edited_files`. The same trace holds `turn_baseline` (2.6).
- **Execution trace** (`session.trace_event`): the bound issue's `.along/.session/<slug>/execution_trace.md` records, in direct and role-based mode, every repository edit (`PostToolUse`, except `.along/.session/**` and diagnostics; repeated edits of a path collapse to `(xN)`), enforced gate denials (`engine.py` -> `predicates.record_gate_denial`), plan recorded / approved, phase, step and retry changes (`session.update_state`), and test runs with their result from `along test` and the wrap / commit test gate (`gates.run_repository_tests`). Raw runners are not traced (no Bash `PostToolUse`). Unbound sessions write nothing; the trace keeps the newest 400 entries. See [Session Lifecycle](./topic--session-lifecycle.md).
- **Session event ledger** (ADR-2026-10-05--session-event-ledger-feeds-telemetry): the same capture points append one versioned record `{schema, ts, session, slug, kind, path, path_kind, ok}` (`kind`: edit, test, plan, approve, deny, resolve, ack; `path_kind`: source, docs, state; `path` relative to the workspace root; gate-denial records add `id`, `gate`, `tool`, `target`, `reason`, `procedural`, `via`, `note`) to `.along/.session/<slug>/events.jsonl` (`session.record_event`, append only, at most 2000 events per issue, oldest edits dropped first). It is the source of truth for attribution and closeout readiness (`alongkit.closeout`); the session log keeps the attributed paths as the front-matter list `files:` (older logs carry a `### Attributed Files` table, still read). A failed append is reported on stderr and counted in `.along/diagnostics/ledger_errors.json`, which blocks that issue's closeout. With a runner Tracer, the PostToolUse span event carries the same record (`along.session.key`, `along.event.*`, `along.issue.slug`; fail-open).
- **Gate denials** (`unresolved_gate_denial`, [feat--anti-silent-fallback-gate]): an enforced denial of a bound session's tool call (PreToolUse; Stop denials hold the turn by themselves) is a `deny` ledger event with a short id, recorded once per gate and target while open (`predicates.record_gate_denial`); the session's activity trace keeps `open_denials` with a digest of the raw target. Stop denials (such as `require-plan-approval` at `Stop`) are also recorded in the session activity trace with deterministic IDs (`predicates.stop_denials`, capped at `STOP_DENIALS_MAX = 50`) and can be listed or acknowledged via `along gates ack <id>` even after session unbinding or wrap. It is settled by an allowed retry on the same target (`resolve`, via retry: a write once it succeeded on PostToolUse, any other tool on Pre- or PostToolUse), by a later `approve` event when the catalogue marks the gate `denial: procedural` (`require_plan_approval`, `require_active_issue`), or disclosed by `along gates ack` (`ack`, counted once the user replied after the denial, whether before or after the ack), or settled by `along gates approve` (the user already accepted it; refused for a denial newer than the user's last message, `user-approval-unverified` where no user messages are recorded) [bug--gates-ack-approve-confusion]. The Stop gate holds a turn with open denials raised since the user's last message (strict/standard block, light warn); `session.denial_blockers` adds the closeout reasons that `along session status/close`, `along wrap` and `along issue done` (delivered statuses) refuse on, passable only with `--force-reason` under the bypass rules. Unsettled denials are listed in the session log under "Disclosed Gate Denials". Lifecycle [feat--gate-denial-lifecycle]: a file-tool denial records `paths` (relative to the issue's context root) and `existed` (each path existed at denial time); when every path existed and none exists any more, `session.settle_gone_targets` settles it (`resolve` via `target-gone`, with a note) the next time the issue's denials are read (`denial_blockers`, `along start`, `along gates denials`). A denied create (`existed: false`) and shell denials never settle this way. A denial recorded by a session that has ended (no binding naming the issue, and not the current session) still blocks closeout, tagged `inherited from session <key>, <age>` in the blockers, `along gates denials` and the session log. `along start` prints the issue's unsettled denials (id, gate, target, session, age, active or inherited) with the settle commands, so the question reaches the user at the start of work. To prevent Stop-denial loops ([bug--stop-hook-denial-loop]), `check_unresolved_denials()` (`scripts/alongkit/hooks/predicates.py`) excludes Stop denials (`d.get("tool") != "Stop"`), `_record_stop_denial()` returns early when `gate == "unresolved_gate_denial"` so it never self-records, `record_tool_activity()` settles open Stop denials via `_settle_stop_denials(..., "stop-passed")` and clears `stop_streak` on a passing `Stop`, and `HookEngine._stop_bound()` (`scripts/alongkit/hooks/engine.py`) caps consecutive denied `Stop` events per turn at `STOP_RETRY_MAX = 2` (see 2.6).
- **Test reuse & baseline** (`alongkit.testruns`): every test run is recorded with the tree hash of the working tree (`git write-tree` through a throwaway index; `.along/` except `.along/scripts/`, KB projections, `__pycache__`, and test-inert paths left out) in `.along/diagnostics/test_runs.json`. The Stop gate (`test_before_stop`) as well as `along wrap`, `along commit` and `along bump` reuse the last run on the same tree when it was green (`testruns.green_run_for(repo_root, tree_hash)`), allowing clean or reverted trees to pass immediately without re-running tests. Failing test runs output a `[Baseline]` diagnostic indicating whether the suite already failed at `HEAD` (pre-existing defect: report to user and file an issue, do not fix under the active task, bypass with agreement) or passed at `HEAD` (regressions introduced by the working-tree changes). `along bump` records a green run for the post-bump tree so `along wrap` can reuse it. `along test` always runs.
- **Diagnostics** (`hooks_audit.jsonl`, activity traces, `hook_heartbeat.json`) are machine-local: `.along/diagnostics/` carries its own `*` `.gitignore`. They go to the resolved state directory (`repo.diagnostics_dir`); without one they go to `~/.along/diagnostics/workspaces/<path>/`. The hooks never create a `.along/` of their own.

### 2.8a Shared Lifecycle Decisions (`alongkit.decisions`)
Four questions decide whether a lifecycle step may proceed. Each has one function, and every entry point calls it instead of answering on its own, so one command never accepts what the next refuses [debt--unify-lifecycle-decisions]. `tests/test_lifecycle_decisions_contract.py` runs the entry points on shared fixtures per decision and asserts they agree.

| Decision | Function | Entry points |
| --- | --- | --- |
| Close route | `close_route(status)`: `done` is a delivery (`along wrap` only); `superseded`, `duplicate`, `cancelled` close without delivery | `along wrap`, `along issue done` (requires `--status`, refuses `done` with the wrap command) |
| Issue completion | `issue_completion(content, status)`, `issue_stub(content)`: placeholders, `## Acceptance Criteria`, unchecked items (waivable; a forced wrap's `forced_close` waives them for every later check) | wrap, commit Issue Stub gate, `along start`, `along plan draft/approve`, drafts, `along doctor issues` |
| Plan approval | `plan_approval(repo_root, slug, purpose, key)`: `edit` (approved and in an edit phase, or an approved issue plan in the default phase, or autonomous), `session` (the session holds an approval), `close` (recorded plan approved through a recorded approval, by any session) | PreToolUse and Stop mutation gate (`edit`), doc-manual lock, `along start`, `along plan status` (`session`), wrap and closeout verdicts (`close`) |
| Uncommitted leftovers | `uncommitted_leftovers(repo_root, target)` over one `closeout.closeout_status` snapshot: `wrapped` (closed issues' unfinished paths), `others_dirty` (other in-progress issues), `unattributed`, `own` | `along start`, `along session list` / `close` (`closeout.done_issue_item`), Stop `wrapped_work_uncommitted`, doctor |

- **Paths**: ledger entries and a session log's `files:` are workspace paths (relative to `session.binding_root`); live and closed attribution both join them there.
- **Target's own work** (`along start`): the ledgers, entity files (ticket, issue folder, session logs) of the target and its hierarchy (children, parent), and projections. A path is never the target's because its name contains the slug.
- **Bypass** (`BypassGrant`, `bypass_for`): one operation authorises and records `--force-reason` once (`alongkit.bypass` rules); every check it forces in that operation reads the same grant. `--no-verify` is a separate decision (bypass `tests`).
- The rules stay in the modules that own the data (`entities.stubs`, `session`, `closeout`, `bypass`); `decisions` is the only API entry points use for them.

### 2.9 along-team Step Discipline & Wrap Record
- `along scratch init` creates a `role-based` blackboard (`--mode direct` opts out); `along start` creates a `direct` one. `[gate: team-step-active]` denies source edits in a role-based session while no step is `in-progress`; `[gate: team-reviews-before-stop]` blocks the turn end while a `passed` step lacks `reviews/step-N.md`.
- `along scratch purge` and `along wrap` refuse while role-based steps are open or reviews are missing; `--force --reason` / `--force-reason` records why in `execution_trace.md`. `along scratch fallback <slug> --reason` switches to single-agent execution with the reason in the trace.
- `along wrap` requires `--decisions ADR-...` or `--no-decisions`, writes (or extends) today's session log with `issues_completed: [<type>--<slug>]`, the decisions answer, the attributed paths as `files:` and the blackboard record (step table, research, trace, notes, reviews; the plan is not copied: an issue's plan stays committed in `.along/ISSUES/<key>/plan.md`, moved to `done/` with the ticket, and the record names it), and purges the blackboard only after its transaction committed. It refuses a blackboard whose `plan.md` is the scaffold unless `--force-reason`.
- One archive path (`lifecycle.write_session_record`, `lifecycle.archive_and_purge`) serves `along wrap`, `along scratch purge`, `along issue done` and `along session gc`: no blackboard is deleted without its record; scaffold placeholders are not rendered; a forced purge's reason goes into the record; a second record on the same day is appended as `## Blackboard Record (<n>, <ts>)`.
- `wrap_before_stop` (Stop): every issue closed as `done` today (local date) must be in `issues_completed` of a session log of today. `along doctor` warns about orphan blackboards (no binding, issue closed or missing), stale bindings and issues in progress with no session bound.
- `session_record_append_only` (git, ci; `gitgates.check_session_records`, also run by `along commit`): a change never removes or rewrites lines inside a `## Blackboard Record` section of a committed session log; the Summary stays editable.
- `provenance_drift` (git, ci; `gitgates.check_provenance`, also run by `along commit`): rejects staged changes to tracked doc sources when topic provenance hashes are not updated. Settle via `along kb-sync --accept-drift <topic> <source> (--reviewed | --no-doc-impact "<reason>")`.

### 2.10 Stop Gates, Subproject Boundary & Gate Tiers
- **`projection_sync_before_stop`** (`predicates.check_projection_sync_before_stop`): compares content (the compiled board vs `ISSUES.md`, not mtimes) in every context and rewrites a stale board itself, reporting `Auto-synced stale projection(s): ...` on stderr. It never blocks.
- **`wrapped_work_uncommitted`** (Stop): lists in full only the current session's issues (its completion tokens, its bound slug, issues whose ledger names this session); other sessions' issues collapse to "N other session issue(s) have uncommitted attributed files ('along session list')". Without a session id everything is listed. A completion token of an issue still open (`wrap --keep-open`) counts only while that issue has changed attributed paths. The issues counted are exactly the "wrapped" leftovers `along session list` reports (`closeout.done_leftovers`): a changed path counts for a closed issue only when the issue's attribution names it, no live issue claims it, and it was not committed at or after the issue's closing commit (the newest `(refs #<slug>)` commit or the one that added its `ISSUES/done/` file); an issue with no closing commit keeps every match. Projections (`ISSUES.md`, `HISTORY.md`, `DECISIONS.md`, `CONSTRAINTS.md`, compiled indexes, `llms*.txt`) are never part of a closed issue's attribution [bug--stop-hook-uncommitted-false-positives].
- **`subproject_boundary`** (`predicates.check_subproject_boundary`): decided from the target file path and the session binding, never the shell cwd. A session bound to a subproject issue may write root `.along/` entities only on that issue's parent chain (`_bound_subproject_owns_root_entity`, `_parent_chain_slugs`); an umbrella issue in any bound context covers its children at any depth (`ISSUES/` and `done/`, matching `children:` relative to both the bound context and `repo_root`). An in-progress scope issue registered with `along session scope add <sub>:<key>` also covers its subproject context (scope paths alone do not). Denial messages for both `require-active-issue` ("elsewhere") and `subproject-boundary` hint `along session scope add`.
- **Gate tiers** (`hooks.config.GATE_TIERS`): `invariant` gates (`workspace_containment`, `no_tracked_secrets`, `projection_protection`, `rule_pack_protection`, `entity_deletion_protection`) always enforce, cannot be shadowed or disabled by repository config and have no bypass. `advisory` gates (`wrapped_work_uncommitted`, `projection_sync_before_stop`) always run in shadow. All other gates are `process` gates that follow the configured mode.
- **Bypass accountability** (`alongkit.bypass`): `along commit -n --reason`, `along wrap -n --reason` (or `--force-reason`), `along wrap --force-reason` (when a check is actually forced), `along bump -n --reason`, `along scratch fallback --reason` and `along scratch purge --force --reason` need a non-empty reason. Where user messages are recorded (Claude Code `UserPromptSubmit`), the gate must have failed in this session and the user must have replied after the failure; otherwise the bypass is allowed and marked `unverified`. Every bypass goes to the session trace and to `.along/diagnostics/hooks_audit.jsonl` (`decision: bypass`); a commit also carries an `Along-Bypass: <gate>; <verified|unverified>; <reason>` trailer.
- **Audit record**: each `hooks_audit.jsonl` entry ends with `target`, the command or file path the gate judged (redacted with the telemetry Redactor, cut to 200 chars). A shadow-mode record carries `decision: "warn"`, not the raw `deny`, so an advisory gate such as `wrapped_work_uncommitted` no longer shows up as denials.
- **Gate stats** (`alongkit.gatestats`): `along gates stats [--since YYYY-MM-DD]` prints per-gate blocked / warned / bypassed counts from `hooks_audit.jsonl`, plus "Repeated blocks": identical (gate, target) blocks >= 3 in one conversation, a loop indicator (entries without `target` fall back to the reason). `along doctor` warns about gates set to shadow by config and about the most-bypassed gates (a gate bypassed about as often as it blocks is wrong or too strict).

### 2.11 No Command Is Read (ADR-2026-12-23--gates-never-read-command-text)
No gate reads the text of a shell command (`debt--gates-drop-command-parsing`). Guessing from a command line what it will do is unsolvable: quoting, wrappers, scripts and interpreters defeat any parser, and every false positive (a commit message that quotes `rm -rf .along/ISSUES/...`) stops real work. The former `cli_safety`, `destructive_command` and `head_switch_protection` gates, the autonomous escalation classifier, the approval-record shell guard, the shell read paths of `workspace_containment` and the test-command patterns of `test_before_stop` are gone; their modules (`deletion.py`, `headswitch.py`, `shellparse.py`, `shellwrite.py`) were deleted.

What judges instead:
- Results: the end-of-turn check (2.6) holds source files a turn changed without an approved plan; Stop revokes a forged approval in session state or a binding; `test_before_stop` reads the run records (2.10); `head_switch_drift` sees a branch switch after it happened (2.11a).
- Commit time: entity deletion (`gitgates.check_entity_deletions`: an issue, ADR or milestone file removed while its key is still referenced), commit-issue binding, conflict markers and AI co-author trailers run in the `pre-commit` / `commit-msg` hooks and CI.
- The one exact tool format still parsed: the Codex `apply_patch` envelope (`patchparse.parse_shell_apply_patch`), turned into the file tool it is, so its writes and deletes meet the file-tool gates. A shell event's `Cwd` outside the workspace is still held (2.12).
- Irreversible commands (`rm -rf`, `git reset --hard`, `git push --force`, publish, deploy) are bounded by the runtime's own permission prompts and the container, not by Along.

Known gaps, accepted: no Along prompt before such commands; shell reads of package caches and secret paths are not held; an `approve` line written into the event ledger from the shell is not detected (the ledger is not authenticated). Removed gate ids left in a config are ignored with a `[WARN: removed-gate]` from `along doctor`, and open denials of them settle as `gate-removed`.

### 2.11a Shared-Checkout Branch Drift
Several agents can work in one checkout, and a branch switch by one of them moves all of them: their commits land on the new branch without notice (`feat--shared-checkout-branch-guard`). The rule (switch only when the user asks; branch work goes to `along worktree create <slug>`) is protocol text; the command is not read.

`head_switch_drift` covers the result. `along start <slug>` records the checked-out branch in `.along/.session/<slug>/state.json` (`session.record_branch`). `session.branch_drift` compares it with the current branch:
- `along commit` refuses a commit for that issue on another branch with exit code 2; `-n` does not skip it.
- The `commit-msg` hook (`gitgates.check_branch_drift`) refuses a raw `git commit` whose message names that issue. CI has no session state and does not run it.
- The Stop hook warns (advisory) for the bound session.

Re-running `along start <slug>` records the new branch and clears the drift. Nothing is recorded for a detached HEAD, and older sessions without a recorded branch pass.

### 2.12 Workspace Containment: Package Caches & Runtime Inventory
`workspace_containment` (`alongkit.hooks.containment`, `predicates.check_workspace_containment`) treats third-party package-manager caches and runtime shims as non-readable and non-writable, alongside credential stores:
- **Package cache roots** (`containment.package_cache_roots`): fixed locations resolved without spawning package-manager subprocesses (`$npm_config_cache`, `%LOCALAPPDATA%\npm-cache`, `%APPDATA%\npm-cache`, `~/.npm`, `$PNPM_HOME`, `$npm_config_store_dir`, `%LOCALAPPDATA%\pnpm`, `~/.local/share/pnpm`, `~/Library/pnpm`, `~/.pnpm-store`, and `~/.codex/packages`). Any root containing the workspace root is dropped so a repo inside such a directory is never locked out.
- **Unconditional denial**: `can_read()` and `can_write()` reject package-cache roots before workspace, `GLOBAL_READ_DIRS` (`~/.codex`), and `read_roots` checks, so `read_roots` does not re-open them. Both interactive and autonomous runs return `DENY` with a CLI-query hint (`<cli> --version`, `along doctor runtimes`, `npm view <pkg> version`, `pnpm list -g --depth 0`, or the package docs) instead of `read_roots`.
- **Shell commands**: only a shell event's working directory (`Cwd`) is checked; the command text is not read, so a shell read of a package cache is not held (ADR-2026-12-23--gates-never-read-command-text). Read tools on the same paths are.
- **Runtime CLI inventory** (`alongkit.runtime_inventory`): `along doctor runtimes [--json]` (and the `--- Runtime CLIs ---` section in full `along doctor`) probes `claude`, `codex`, `opencode`, `pi`, and `dsh` with a 5 s timeout, reads bounded global `package.json` metadata next to resolved npm/pnpm shims, reports the newest cached `@agentclientprotocol/codex-acp` under `_npx`, warns when `opencode` is below `2.3.2` or installed from deprecated `opencode-ai` (suggesting `@opencode/cli`), and lists missing CLIs as `[INFO]`.

### 2.13 Auto-Mode Permission Allowlist
Under auto mode, Along commands should be pre-classified so routine state commands do not stall on permission prompts while user-owned decisions still prompt ([feat--along-command-permission-allowlist]):
- **Single source of truth**: `RULES` and `PUSH_ASK_PATTERNS` in `scripts/alongkit/permissions.py` define the canonical tiers (`allow`, `ask`, `none`) and Claude Code pattern wrapping (`tool_wrap()` for `Bash` or `PowerShell`):
  - `allow`: `issue` (excluding `issue delete`), `plan draft`, `plan status`, `plan revise`, `wrap`, `history`, `commit` (without push), and `lint`.
  - `ask`: `issue delete`, `plan approve`, `start`, and `commit` with `--push` or `-p` (`along commit *--push*`, `along commit -p*`, `along commit * -p`, `along commit * -p *`).
  - Anything not matching `RULES` classifies as `none` ("Not pre-approved; the runtime asks as usual.").
- **Read-only CLI** (`scripts/alongkit/commands/permissions.py`): `along permissions list [--format table|claude-settings|json] [--tool Bash|PowerShell]` prints the full rule table or Claude Code snippet, and `along permissions rule [--json] [--] <along words...>` classifies a single command. The command reads and writes no files. See [Along CLI Command Reference](./topic--cli-reference.md).
- **Reviewed settings snippet**: `config/claude-permissions.along.json` holds the reviewed `Bash` snippet rendered from `permissions.render_claude_settings("Bash")`. Users apply the snippet to their own runtime settings; agents never edit permission settings files.

---

## 3. Data Flow & Execution Workflow

When an agent emits a tool call, the execution loop flows through the hook harness:

```text
[Agent Emits Tool Call]
          |
          v
[Runtime Harness: PreToolUse]
          |
          +--> Invokes: python ../scripts/along_hook.py --runtime antigravity --event PreToolUse
                     |
                     v (JSON payload over stdin)
          [Adapter parses HookEvent]
                     |
                     v
          [HookEngine evaluates Gates]
                     |
         +-----------+-----------+
         |                       |
     (Violation)              (Clean)
         |                       |
   [Mode == enforce?]            v
      /         \         [GateResult: ALLOW]
    YES          NO (shadow)     |
     |            |              v
     v            +--------> [Audit Log Appended]
 [GateResult: DENY]              |
     |                           v
     +---------------------> [Adapter formats JSON stdout]
                                 |
                                 v
                     [Runtime Harness receives output]
                                 |
                     +-----------+-----------+
                     |                       |
                (ALLOW: runs tool)      (DENY: blocks tool & reports reason to model)
```

---

## 4. Invariants & Failure Modes

1. **No Git Hooks by Default Invariant** (supersedes "Zero Git Hooks", see ADR `opt-in-git-hooks-supersede-zero-git-hooks`):
   - Nothing Along installs by default (`along-init`, `along update`, `install.*`) writes `.git/hooks/*`. Standard Git commands stay untouched until the user opts in.
   - Opt-in: `along hooks install --git` writes `pre-commit` and `commit-msg` shims that run `along gates check --hook <name>`. A foreign hook already in place is moved to `<hook>.pre-along` and run first; with `core.hooksPath` (husky, lefthook) nothing is written and the command to add to the manager is printed. `--uninstall` removes the shims and restores the previous hooks. The checks are read-only.
   - Merge drivers (`along git setup`) are per-clone `.git/config` entries bound in `.git/info/attributes`, not hooks. The tracked `.gitattributes` carries only the built-in `-merge` / `merge=union` baseline, so a clone without the drivers stops on concurrent edits of Along markdown instead of line-merging them. See ADR `projection-merge-driver-defers-recompile` and ADR `drivers-bound-per-clone-merge-protection-committed`.
   - Runtime gates (`PreToolUse`, `Stop`) remain the primary layer, but they exist only where the host runtime loads Along's hooks. The portable baseline is the CI job `along gates check --ci`, plus the opt-in git hooks. Each gate declares its layers in `enforcement: [runtime, git, ci]`; `along hook verify` prints the matrix.
2. **Deterministic Rejection over Silent Overwrites**:
   - In `enforce` mode, gate violations result in an immediate `deny` decision with actionable remediation text. Silent auto-replacement is avoided so LLMs receive explicit negative feedback and learn rule adherence.
3. **Dual-Mode Governance (Shadow vs Enforce)**:
   - Configurable per-gate in `.along/config.yaml` or via `ALONG_HOOK_MODE`.
   - In `shadow` mode, violations emit a stderr warning and append a structured event (`decision: "warn"`) to `.along/diagnostics/hooks_audit.jsonl` without halting tool execution.
4. **Hermetic Test Guarantees**:
   - All hook engine unit tests target temporary directories (`tempfile.mkdtemp()`).
   - The test suite strictly asserts that `.along/diagnostics/` is never written into the repository root during automated testing.
5. **Fail-Open & Crash Resilience Invariant**:
   - Runtime lifecycle hooks must never cause agent paralysis (tool interception deadlock) due to missing scripts, unhandled exceptions, or non-Along workspaces.
   - Hook commands use direct, robust script paths rather than fragile shell inline scripts (`python -c`).
   - If `along_hook.py` encounters any unexpected internal error or runs in a workspace without Along protocol files, it catches the exception and exits `0` (`ALLOW`), ensuring tools are never blocked by infrastructure faults.
   - A missing `ruamel.yaml` with no usable `uv` is such a fault: `along_hook.py` calls `bootstrap.ensure_deps(missing_exit_code=0)`, because Claude Code reads exit code `2` as "block the tool".
   - When the interpreter lacks the dependencies, `bootstrap.ensure_deps()` re-executes into a cached runtime environment (`~/.along/venv`, override with `ALONG_VENV`). It is built once with `uv`, stamped with the dependency specs in `.along-deps`, and rebuilt when those specs change. `uv run --with` is only the fallback when the build fails, so a hook does not re-resolve dependencies on every tool use.
   - The re-exec marker (`ALONGKIT_BOOTSTRAPPED`) guards one re-exec only: `ensure_deps()` clears it once the dependencies import, so an engine started from a bootstrapped process (an installer running `install_manifest.py` under a bare interpreter) still bootstraps itself instead of exiting `2`.
   - `~/.along/venv` carries the runtime dependencies only. The repository's own test hook (`.along/scripts/test.py`) first calls `bootstrap.ensure_project_env()`, which re-executes through `uv run --project <repo>` so the suite gets the `dev` group (the dashboard stack); without `uv`, tests that need that stack are skipped with a reason.
   - On Windows, global hook commands use forward slashes only (`python C:/Users/<user>/.along/bin/along_hook.py ...`). Claude Code runs hooks through Git Bash, which strips backslashes; Python then cannot open the script and exits `2`, blocking every tool. Re-running `along update --global` rewrites old entries in place.
   - A Windows path with a space is written with the 8.3 names of its folders, never of the script: every check that looks for Along's hooks goes by `along_hook.py`. Older versions shortened the script as well (`AL5D17~1.PY`), so `runs_along_hook()` in `alongkit.hooks.config` still accepts that name together with `--runtime`; an install replaces such an entry and an uninstall removes it.
   - Hook interpreter selection (`_hook_python()` in `alongkit.hooks.config`): emitted command hooks use `python3` on POSIX hosts (where stock distributions such as Ubuntu 24.04 omit `python`) and `python` on Windows (where `python3.exe` can resolve to the Microsoft Store stub). Re-running `along hook install` or `along update` rewrites legacy `python .../along_hook.py` entries in place while preserving foreign hooks.
   - Separate engine directory (`ALONG_ENGINE_DIR`): when set (for example `/opt/along` inside the autonomous container image), `alongkit.install` installs `bin/`, `rules/`, and `install-manifest.json` into `ALONG_ENGINE_DIR` while keeping mutable state under `ALONG_HOME`; `resolve_installed_hook_script()` checks `<ALONG_ENGINE_DIR>/bin/along_hook.py` first, `rules.get_global_rules_dir()` prefers `<ALONG_ENGINE_DIR>/rules`, and workspace containment denies writes under `<ALONG_ENGINE_DIR>/bin`. When unset, host installs keep engine and state together under `ALONG_HOME`.
6. **Global Hook Centralization & Recursive Monorepo Purge**:
   - Since Along v3.9.2, runtime hooks are installed globally in user home configurations (`~/.gemini/config/hooks.json`, `~/.claude/settings.json`, `~/.codex/hooks.json`, `~/.config/opencode/plugins/along-gates.js`, `~/.dsh/profiles/*/cordis.patch.yml`, `~/.pi/agent/extensions/along-gates.ts`), while global Cursor hooks (`~/.cursor/hooks.json`) stay opt-in (`along hook install --runtime cursor --global`).
   - In non-dev consumer repositories, `along init` follows the same global-first policy: it purges any stale or broken project-level Along hooks, ensures the default global hooks are installed (excluding opt-in Cursor global hooks), and reconciles commit attribution (`reconcile_attribution`), leaving zero project hook manifests pointing to `scripts/along_hook.py`. Only the Along dev repository (`repo.is_dev_repo`) runs local `along hook install --runtime all` during `along init`.
   - Consumer repositories and all nested subprojects are recursively purged of legacy local hooks (`.agents/hooks.json`, `.claude/settings.json`, `.codex/hooks.json`, `.cursor/hooks.json`, `.opencode/plugins/along-gates.js`, `.dsh/along-hooks.json`, `along-hooks-bridge` in `.dsh/cordis.patch.yml`, `.pi/extensions/along-gates.ts`, and workaround `along_hook.py` copies) during `along update`, `along migrate`, and `along init`.
   - `along doctor` runs `audit_hook_command_paths(repo_root)` across project and global hook manifests (plus DSH `cordis.patch.yml` `configPath`) and fails (`[FAIL]`, exit code 1) whenever a hook command references a missing `along_hook.py` script or a non-dev consumer project manifest uses relative `scripts/along_hook.py`.
   - `along doctor` also calls the hooks (`runtime.probe_registered_hooks`): for each registered `PreToolUse` command it feeds a projection write in a throwaway repository, with the session in a subfolder. If the gates do not deny it, doctor prints `[FAIL]` with the first stderr line of the hook, exits 1, and does not report `mechanical` for a runtime none of whose hooks passed. A registered hook is thus proven to work, not only to exist. The interpreter is looked up on `PATH` without the virtual environment doctor itself runs in. Code from the inspected repository is never run: a hook file inside it is called only when it names the installed script, and for OpenCode and Pi the installed hook is probed. A command that needs a shell is not called (`[WARN]`).
   - The uninstall takes the global hooks out again (`uninstall_global_hooks()` in `alongkit.hooks.config`, called by `install.uninstall`), and does so before it deletes any engine file: an entry left behind would start a missing script, and that exit code `2` blocks every tool.
     - Removed: every entry whose `along_hook.py` belongs to the engine being uninstalled or to the checkout it came from, or no longer exists, in the Claude, Codex, Antigravity, Cursor and DSH files; the `along-hooks-bridge` entry of every DSH profile; the OpenCode plugin and the Pi extension.
     - Kept: foreign hooks and settings, also inside an entry that Along shares; an entry that starts another existing engine; a DSH bridge that still mounts foreign hooks; an OpenCode or Pi file changed since Along wrote it (the manifest records its digest under `hook_files`). All but the foreign hooks are reported as `kept`. The commit attribution settings (2.7) stay too, because they may be the user's own choice.
     - Every file is parsed before the first one is written. When one cannot be read, parsed or written, the uninstall names it, exits `1` and deletes no engine file, so the install keeps working. It is safe to run it again.
   - Out-of-band execution via `along update` in an external OS terminal serves as the canonical disaster recovery path if runtime hooks are ever damaged.

## 4a. Protocol Rule Enforcement Audit

Every rule of the managed `AGENTS.md` block, classified: **a** enforced by a gate or test, **b** mechanically checkable but not yet enforced, **c** judgment-only. Layers come from the catalogue `enforcement` field (`along hook verify` prints the full matrix). Class-a rules are one line in `AGENTS.md` with a gate tag; the gate's error message carries the detail. Commit-time checks (typography, anti-stub, AI co-author, code fences, links, entry point, filenames, secrets) carry no tag in the `AGENTS.md` core: `AGENTS.md` lists them on one line as checked by `along lint` (pre-commit and CI), not while you work, while their `[gate: <id>]` traceability badges live in `.along/PROTOCOL.md`.

Since `debt--agents-md-core-slimming` the managed block is a core of at most 6 KB: where state lives, issue anchoring, every gate tag with one line, and class-c rules as one-liners. The full wording of every rule below, plus situational procedure (completion checklist, documentation routing tree, concurrency and merge, parallel closeout, along-team routing, tool-use rules), lives in Along Protocol Reference (`.along/PROTOCOL.md`). Its source is `skills/along-init/protocol-reference.md`; `along init` / `along update` render it into each FULL root's `.along/`. `tests/test_scaffold_profiles.py` checks that no gate tag leaves the core and no named rule leaves the reference.

| Rule | Class | Enforced by | Layer |
| :--- | :--- | :--- | :--- |
| Nearest context boundary, precedence, session-start reading | c | - | - |
| Subproject localization (edits under a subproject `.along/` need its issue or a root umbrella with `parent:` children) | a | `subproject_boundary` | runtime |
| Subproject boundary: only a nested `.git` or a user-run `along init` (never a manifest folder) | a | `subproject_boundary` ignores bare manifests; `along update` creates no context; `along doctor` lists unmarked nested installs | runtime |
| Zero-manual-merge of projections | a | `projection_protection`, merge drivers (`along git setup`) | runtime, git, ci |
| Append-only `HISTORY.md` merge | a | `along git setup` writes `merge=union` | git |
| No silent line merge of `.along/`, `docs/`, `AGENTS.md`, `CLAUDE.md` markdown | a | `along git setup` writes `-merge` (committed); `along doctor` probes `git check-attr`; `along resolve` / `along git sync` resolve from index stages | git |
| Untracked exports | a | `untracked_exports` | git, ci |
| Context isolation | c | - | - |
| No code without issue | a | `require_active_issue` | runtime |
| Commit binding | a | `commit_issue_binding` | runtime, git, ci |
| No AI co-authors | a | `commit_no_ai_coauthor` | git, ci |
| Canonical keys, reference by key (front-matter reference fields) | a | `entity_reference_integrity` (a path or unknown key is dangling) | runtime, git, ci |
| Never delete a referenced entity; rename / supersede | a | `entity_reference_integrity`, `along issue rename` / `supersede` | runtime, git, ci |
| ADRs never edited, only superseded | c | - | - |
| Issue lifecycle (`done/` placement) | a | `issue_lifecycle` | git, ci |
| Session log Blackboard Record is append-only | a | `session_record_append_only` (also `along commit`) | git, ci |
| Doc provenance drift (tracked sources match topic hashes) | a | `provenance_drift` (also `along commit`) | git, ci |
| Auto-entity creation | c | - | - |
| Stable entry point | a | `stable_entry_point` (also `along kb-sync --check`) | git, ci |
| Portable links | a | `portable_links` (also `along kb-sync --check`) | git, ci |
| Fact grounding, doc blast radius, routing tree | c | - | - |
| Fast retrieval (`along kb-search` recommended) | c | - | - |
| Manual document lock | a | `doc_manual_lock` | runtime, git, ci |
| Managed rule packs (`.along/rules/**/*.md`) not edited by agents | a | `rule_pack_protection` (runtime: file tools only; shell edits are caught at commit, where git / ci check that the body matches the managed header hash) | runtime, git, ci |
| Lifecycle hooks first, token hygiene, post-change review | c | - | - |
| Checklist: tests (edits under `.along/scripts/` count as source edits) | a | `test_before_stop` | runtime |
| Checklist: session log | a | `wrap_before_stop` | runtime |
| Checklist: denied tool calls redone or disclosed, never dropped silently | a | `unresolved_gate_denial` (closeout, `along wrap`, `along issue done` refuse unsettled denials) | runtime |
| Checklist: uncommitted wrapped work | a | `wrapped_work_uncommitted` | runtime |
| Checklist: projections | a | `projection_sync_before_stop`, projection freshness in `along gates check` | runtime, git, ci |
| Checklist: file integrity, review, reconciliation, HISTORY, compaction | c | - | - |
| Environment isolation (no global installs) | c | - (no gate reads the command; ADR-2026-12-23--gates-never-read-command-text) | - |
| Workspace containment | a | `workspace_containment` | runtime |
| Recursive deletes and history rewrites (`rm -rf`, `git reset --hard`, `git clean -f`, `git push --force`) | c | - (bounded by the runtime's permissions and the container; entity files by `entity_deletion_protection` at commit and CI) | git, ci |
| Branches in a shared checkout: commit on the checked-out branch, switch only when the user asks | a | `head_switch_drift` (`along commit` and `commit-msg` refuse, Stop warns); the switch itself is not read | runtime, git |
| Anti-deletion, anchored edits | c | - | - |
| No stubs or skeletons | a | `anti_stub_injection`, `along lint` | git, ci |
| Clean ASCII (incl. BOM) | a | `typography`, `along sanitize`, `along lint` | git, ci |
| Code fence languages | a | `code_fence_language` | git, ci |
| File content via tools only | c | - (no gate reads the command) | - |
| CLI black-box invariance | c | - (Treat Along CLI as strict opaque black box; no engine source inspection in consumer repos) | - |
| Verify written files | c | - | - |
| Hermetic tests | a | `tests/test_zz_hermetic_suite.py` (this repo) | ci |
| Plan approval before repository changes (file-tool target path; files changed by the turn at Stop) | a | `require_plan_approval` | runtime |
| Complexity escalation to `along-team` | c | - | - |
| along-team step loop and reviews | a | `team_step_active`, `team_reviews_before_stop`, `along scratch purge` / `along wrap` refusal | runtime |
| Bounded subagent step prompt footprint | a | `bounded_prompt_gate` (`[gate: bounded-prompt-gate]`, hard limit 32 KB, soft warning 16 KB, attention leak detection) | runtime |
| ADR question at wrap | a | `along wrap --decisions / --no-decisions` (required) | runtime |
| WebDev browser verification | a | `along wrap` refusal on FAIL or unreasoned NOT RUN when `verify.checks` includes `webdev` | runtime |
| Windows-safe filenames | a | `windows_safe_filenames` | git, ci |
| `ISSUES.md` compact | a | `along context-budget --check`, `tests/test_context_budget.py` | ci |
| No secrets in tracked files | a | `no_tracked_secrets` | git, ci |

## 5. Runtime Capability Matrix

Gates are mechanical only where the runtime loads Along's `PreToolUse`/`Stop` hooks. Everywhere else the protocol in `AGENTS.md` is advisory: the agent must self-apply every gate-tagged rule and route tests, commits, entity changes, and wrap through the `along` CLI. `along doctor` prints the level for the runtime it runs in (`alongkit.runtime`).

| Runtime | Along skills | Along runtime hooks | Enforcement |
| :--- | :--- | :--- | :--- |
| Claude Code | auto (`~/.claude/skills`) | yes (`~/.claude/settings.json`, nested schema) | mechanical once `along hook install` ran; `along doctor` also checks the schema and the last hook heartbeat |
| Google Antigravity | auto (`~/.gemini`) | yes (`~/.gemini/config/hooks.json`) | mechanical once installed |
| OpenAI Codex | auto (`~/.codex`) | yes (`~/.codex/hooks.json`, nested schema) | mechanical once `along hook install --runtime codex --global` ran (`PreToolUse`, `PostToolUse`, `Stop`, `UserPromptSubmit` with `--runtime codex`); `along doctor` fails on flat/wrong-runtime/missing-event entries and warns on untrusted local `.codex/hooks.json` |
| Claude Cowork | not loaded (Cowork reads plugins from the claude.ai account, not `~/.claude`) | no (Cowork ignores `settings.json`; plugin hooks are tracked in `feat--cowork-plugin-skill-packaging`) | advisory |
| OpenCode | commands (`~/.config/opencode/commands`) | yes (`plugins/along-gates.js`, V2 2.3.2+) | mechanical once `along hook install --runtime opencode` ran, hook names match 2.3.2 contract, and a lifecycle heartbeat is recorded |
| DeepSeek Harness | auto (`~/.dsh/skills`) | yes (`cordis.patch.yml` via bridge) | mechanical once `along hook install --runtime dsh` ran |
| Pi Coding Agent | auto (`~/.pi/agent/skills` or `$PI_CODING_AGENT_DIR/skills`) | yes (`extensions/along-gates.ts` via `tool_call`, `tool_result`, `agent_end`) | mechanical once `along hook install --runtime pi` ran |
| Cursor | rules (`.cursor/rules/along.mdc`) + auto (`~/.cursor/skills`) | optional (`.cursor/hooks.json` or `~/.cursor/hooks.json` covering `preToolUse`, `postToolUse`, `stop`, `beforeSubmitPrompt` via `along hook install --runtime cursor [--global]`) | advisory by default (project rules remain advisory until hooks are installed); mechanical on hooked tools once installed; `along doctor` reports `RUNTIME_HOOK_NARROWINGS['cursor']` (`view_image`, `send_message`, `spawn_subagent`, IDE editor-tab/`@`-mention bypass, no native `ASK`, opt-in global installer) |
| plain shell, human | rules only | no | advisory |

Advisory runtimes are still covered at commit time by the portable layer: `along hooks install --git` (opt-in, local) and the CI job `along gates check --ci` enforce the gates whose catalogue entry lists `git` / `ci` (typography, conflict markers, anti-stub on added lines, issue binding, AI co-author trailers, projection freshness, rule pack integrity), regardless of which agent or human made the commit.

Runtime detection (`entities.detect_agent`) honours `--agent` and `ALONG_AGENT` first; Claude Cowork is recognised by `ALONG_RUNTIME=cowork`, or by `CLAUDE_CODE_HOST_HTTP_PROXY_PORT` together with a `/sessions/` home (markers observed 2026-09-27, heuristic); Pi is recognised when `PI_CLI`, `PI_AGENT`, or `PI_SESSION_ID` is set; Cursor is recognised when `CURSOR_AGENT`, `CURSOR_TRACE_ID`, or `CURSOR_CLI` is set in the environment (unless a higher-precedence runtime marker such as `CLAUDECODE` is present).

### Working from Claude Cowork

Cowork runs the agent in a cloud container plus a Linux VM on the user's machine, with connected folders mounted under `$HOME/mnt/<folder>`:

1. Connect the repository folder in the Claude desktop app.
2. Grant delete permission for the folder before any git write. Without it the mount allows create and rename but not unlink, so `git status`, `git add`, and `git commit` leave a stale `.git/index.lock` and `along wrap` cannot move an issue into `done/`. `along doctor` warns when the lock exists.
3. Run the CLI with a supported interpreter, for example `uv run --python 3.12 --with ruamel.yaml python scripts/along_exec.py <command>` (Python 3.11+ is required from v5.0.0; see `task--require-python-311`).
4. Do not run `along worktree` from the VM: the repository is on the host filesystem (`core.symlinks=false`), so worktree metadata would record VM paths. `along doctor` warns on a cross-OS mount.
5. Pass `--agent cowork` only when detection reports `unknown`.

---

## 6. Gate Strictness Profiles per Model Tier

Complex procedural ceremonies and rigid review checklists impose significant token overhead. To accommodate varying model capabilities, Along decouples the immutable **state layer** from the **control layer** via named Gate Strictness Profiles.

### 6.1 Named Profiles

| Profile | Target Tier | Behavior |
| :--- | :--- | :--- |
| `strict` | Standard & Junior models | Full procedural ceremony, mandatory plan approval for all mutations, low complexity escalation thresholds, full 9-step completion checklist. |
| `standard` | Default baseline | Preserves default Along behavior: all 34 catalogue gates at their default severity, role-based escalation for multi-file/cross-system tasks. |
| `light` | Frontier / Strong models | Streamlines procedural ceremony: warns rather than blocks on procedural gates (`require_plan_approval`, `code_fence_language`, `team_step_active`), compacts the Stage Completion Checklist to 5 core invariants, and allows direct execution with user alignment. |

Profile-specific prose is declared in the protocol sources, not patched in by code: a line `<!-- profile: light -->` (or `<!-- profile: !light -->`, or a comma list) opens a section that only the named profiles keep (or that every other profile keeps), and `<!-- /profile -->` closes it. `alongkit.scaffold.render_profile_sections` resolves the sections and strips the markers for both the `AGENTS.md` core and `.along/PROTOCOL.md`. `along init` and `along update` both render for the resolved active profile.

### 6.2 State-Layer Invariance

Regardless of active profile (`strict`, `standard`, or `light`), immutable state integrity gates and safety invariants ALWAYS evaluate to `block`:
- **State-Layer Gates**: `require_active_issue`, `projection_protection`, `test_before_stop`.
- **Invariant Safety Gates**: `workspace_containment`, `no_tracked_secrets`, `rule_pack_protection`, `entity_deletion_protection`.

### 6.3 Resolution Hierarchy

Active profile resolves through the following precedence order:
1. **Session Binding**: `along start <slug> --profile <p>` or `.along/.session/<slug>/state.json`.
2. **Environment Variable**: `ALONG_PROFILE=<p>`.
3. **Repository Configuration**: `.along/config.yaml` (`profile: <p>` or `hooks.profile: <p>`).
4. **Default Baseline**: `standard`.

### 6.4 Inspection & Visibility

- `along doctor`: Reports active profile, resolution source, strictness counts, and the complete gate strictness matrix.
- `along hook verify`: Shows active profile in the traceability report header and annotates each gate with its active strictness mode (`[BLOCK]`, `[WARN]`, `[OFF]`).
- `along init --profile <p>`: Scaffolds `AGENTS.md` with rules tailored to the selected profile.

---

## 7. Hook Transcript (opt-in)

`hooks_audit.jsonl` keeps only non-allow decisions, the session event ledger only edits, denials and approvals, and ACP run transcripts only `along run` sessions. The hook transcript records every call the gate pipeline judged, so a session can be read back offline ([feat--hook-transcript-stream]).

- **Switches** (any one): `hooks.record_transcript: true` in `.along/config.yaml`, `along_hook.py --transcript` in a hook command, or `ALONG_HOOK_TRANSCRIPT=1` in the runtime's environment. Off by default.
- **Where**: `.along/diagnostics/transcripts/<slug>.jsonl`, `<slug>` being the issue the calling session is bound to (`session.resolve_bound`), `_unbound.jsonl` when none is. The diagnostics directory ignores itself, so nothing reaches Git. Past 5 MB a stream rotates to `<slug>.1.jsonl`; one older generation is kept.
- **Line** (`schema: along.hook-transcript/1`): `ts`, `slug`, `runtime`, `session`, `event`, `tool` (the adapter's normalized name, for example `run_command` for Claude's `Bash`), `target` (command or path, cut to 200 chars), `decision` the runtime received, `mode`, `gate` and `reason` (cut to 300 chars), `duration_ms` (time spent in `evaluate_event`), `subagent`. Strings go through the audit `Redactor`, so tokens and home paths are masked.
- **Reading**: `along transcript list`, `along transcript view [<slug>] [--limit N] [--json]` (last 50 calls by default), `along transcript stats [<slug>] [--json]` (calls per tool, event, decision and blocking gate, deny/ask rate, p50/p95 hook time). `<slug>` defaults to the bound issue; an issue key (`feat--x`) works too.
- **Not recorded**: calls the preflight fast path answers before the pipeline loads (anything outside an Along context, workspace reads), and shadow-mode violations as such: the runtime got `allow`, which is what the line says; the would-be block stays in `hooks_audit.jsonl` as `warn`.
- **Failure**: recording is fail-open. A write error is logged at debug level and the hook's answer is unchanged. Test runs never write into this checkout (`testenv.refuses_repo_write`).

---

## 8. Trade-offs

| Choice | Taken | Cost accepted | Rejected alternative |
| :--- | :--- | :--- | :--- |
| Gate failure behavior | Fail-open on infrastructure faults (missing deps, crashes, no Along context) | A broken install silently stops enforcing; `along doctor` and the hook heartbeat are how it is noticed | Fail-closed: one bad interpreter path blocks every tool in every session (seen on Windows Git Bash) |
| Rollout of a new gate | Shadow mode first, enforce after `along gates stats` shows few false positives | Violations pass during the shadow period | Enforce on day one: false positives stop real work and teach agents to route around gates |
| What a gate reads | Tool arguments, file results and session state; never shell command text | Shell commands that read caches or delete files are bounded by the runtime's own prompts, not Along | Command parsing: quoting, wrappers and scripts defeat it, and its false positives blocked legitimate commits |
| Hook latency | One Python process per tool call; reads answered by the preflight fast path without loading dependencies | A Python start-up plus gate evaluation on every gated call (`along transcript stats` shows the evaluation part) | A resident daemon: faster, but one more process to install, supervise and keep in sync with the repo |
| Transcript | Opt-in, local, redacted, rotated at 5 MB | Off by default, so a session that went wrong has no transcript unless it was switched on beforehand; preflight-answered reads are missing | Always on: disk growth and a record of every command in every repo by default |
| Runtime coverage tests | Fixture-based adapter tests (recorded payloads per runtime) plus `along doctor` probes | A runtime that changes its hook payload format or stops calling hooks is caught only when a user notices or `along doctor` reports no heartbeat | A live E2E runner driving installed runtimes: needs signed-in CLIs and real model calls, is nondeterministic, and would skip in CI. Dropped in [feat--hook-transcript-stream] |
