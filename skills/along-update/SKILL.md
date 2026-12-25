---
name: along-update
description: Check and update Along protocol and skills to the latest version across local repository, global installation, and GitHub. Reconciles global skills (including ~/.cursor/skills/), commit attribution (.claude/settings.json, .cursor/cli-config.json), and runtime lifecycle hooks (.claude, .codex, .agents, .config/opencode, .dsh; global Cursor hooks stay opt-in), cleans up legacy local hooks and un-namespaced skills, and optionally runs post-update sync engines. Use when the user asks to update agents/along, upgrade the repository protocol, or invokes /along-update.
---

# Along Update (`/along-update`)
Discovers all existing agent contexts across the repository tree and updates them to the latest protocol standard: synchronizing global skill installations (`--global`, including `~/.cursor/skills/`), executing versioned migrations, reconciling commit attribution (`~/.claude/settings.json`, `~/.cursor/cli-config.json`) and global runtime lifecycle hooks for supported agents (Antigravity, Claude Code, OpenAI Codex, OpenCode, DeepSeek Harness; global Cursor hooks remain opt-in via `along hook install --runtime cursor --global`), purging legacy local hooks (including `.cursor/hooks.json`), rewriting legacy inbound links, and validating repository-wide link integrity.

On the git root it also refreshes Git auto-merge protection (`along git setup`): the committed `.gitattributes` `-merge` block for Along markdown and the per-clone merge driver bindings in `.git/info/attributes`.

## When to use
- The user requests an update of Along protocol, instructions, or skills (`/along-update`, "update along", "upgrade protocol").
- Upgrading an existing workspace from an older protocol version.
- Reconciling global agent environments (Claude, Codex, Gemini, OpenCode, DeepSeek Harness, Cursor).

## Execution

```bash
along update [target_root] [options]
```
*(Or fallback: `python ~/.along/bin/along_exec.py update [target_root] [options]` or `/along-update`)*

### CLI Flags
- `--check-only`: Inspect versions and print status report without modifying files.
- `--dry-run`: Simulate updates and migrations without writing to disk.
- `--force`: Force reinstallation and refresh even if versions match.
- `--local-only`: Skip remote GitHub check and use local installation.
- `--global`: Synchronize global skills installation on the host machine (dev repo -> host, or GitHub -> host). By default, updates are strictly isolated to the target repository. Refreshing the global install is the user's command: an agent runs it only when the user asked for exactly that, or when a lagging-copy message in the Along source repository says the agent runs the refresh itself (see below); otherwise it reports the refresh command and stops.
- `--no-hooks`: Skip automatic reconciliation of runtime lifecycle hooks.
- `--kb-sync`: Run Knowledge Base sync (`/along-kb-sync`) across all contexts.
- `--dep-scan`: Run multi-project dependencies scan (`/along-dep-scan`) across all contexts.
- `--history-sync`: Run Git commit history reconciliation (`/along-history-sync`).
- `--all-sync`: Execute all three post-update sync operations sequentially.

## When the engine and the repository do not fit
- The repository is newer than the installed engine (protocol version or `.along/.layout-revision`): every state-changing command, `along update` included, exits 2 and the hooks deny writes and commands. The engine must be refreshed first (`along update --global` from a current source checkout, its installer, or `uv tool upgrade actdim-along`); that is the user's command.
- The repository is below the supported range: `along update` (or `along migrate --apply`) is the fix and still runs from a terminal; the hooks deny it to an agent, so the user runs it.
- In the Along source repository, a committed engine change makes the installed copy lag: starting, wrapping and closing an issue and cutting a release refuse until it is refreshed with `along -C <source checkout> update --global`. This one refresh is the agent's own step: when the message says "An agent runs this refresh itself", run the printed command as one call, repeat what was refused, and tell the user. When the engine folder (`scripts/`) holds uncommitted changes the message keeps the refresh with the user, because it would install unfinished work: stop and report.

## What the update changes in each context
For every folder with `AGENTS.md`, `.along/` or `.agents/` (root first, then nested):
- **Protocol block** (shared with `along init`, `alongkit.scaffold`): FULL at an architecture root, a short REF in a nested folder of the same git working tree; a git submodule root gets FULL. A hand-written `AGENTS.md` without markers gets the block on top and keeps its text under `## Project specifics`. The block is rendered for the active gate strictness profile.
- **Protocol reference**: at a FULL root, the managed `.along/PROTOCOL.md` (the on-demand procedure the core block points to) is created or refreshed from `protocol-reference.md`; a hand-written file at that path without the managed marker is left alone with a warning.
- **Migration** (`along migrate --apply`), including Step 13: a root `VISION.md` is moved into `.along/VISION.md` (or deduplicated, or merged under an `along:imported-vision needs-restructure` marker) and deleted; links to it are repointed (public files -> `docs/INDEX.md`). This check runs even when the context is already on the current version. Root notes (`ROADMAP.md`, `ARCHITECTURE.md`, `SPEC.md`, `TODO.md`, `DESIGN.md`) are listed.

### Agent actions after the update (mandatory, same run)
- Decompose any `along:imported-vision` section (scope / non-goals / roadmap stay; architecture -> `docs/topic--architecture.md`; backlog -> issues and milestones), then delete the section and its markers.
- Route listed root notes the same way and delete them.
- Run `along doctor` in each touched context; it must report no leftover marker, root `VISION.md` or root note.

## Post-Update Recommended Operations
When run without automatic sync flags, `/along-update` displays a recommended next steps summary table offering:
1. `📚 /along-kb-sync`: Ingest and compile Knowledge Base in `docs/` with in-place source provenance and `llms.txt` / `llms-full.txt` sync.
2. `🔍 /along-dep-scan`: Scan dependencies, submodules, and installed packages for AI rules into `docs/topic--dependencies.md`.
3. `📜 /along-history-sync`: Reconcile past Git history and commit logs into `.along/` entities.
4. `📊 /along-dash`: Launch the repository executive dashboard to inspect KPI metrics and DAG graph.
