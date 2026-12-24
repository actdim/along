# Plan: One installed engine, no mixes, and a lagging engine stops the work

Execution Mode: Role-Based (`along-team`): tool resolution and dev-repository special cases
(`scripts/alongkit/repo.py`, `hooks/config.py`, `orchestrator.py`), migration state
(`scripts/alongkit/migration.py`, `scripts/migrate_protocol.py`), the guard in CLI and hooks, lifecycle
commands (start, wrap, issue done, version-bump), installer (`scripts/alongkit/install.py`,
`scripts/install_manifest.py`), doctor and docs.

Goal (user, 2026-12-24, after the plan review): stay on the ordinary install. The installation stands
on its own: an installed `along` and installed hooks run installed code only, in every repository, this
one included; the tree's code runs only when it is called by its path, and only against fixtures. A
copy that lags where it matters must get in the agent's way - a refusal the agent runs into and cannot
route around - not a line in a log. Prevent the problem by how state and code are organized.

Dropped: an engine selected by repository (dispatcher, working-tree hooks, fallback to the copy, commit
snapshots). It made a session's gates depend on half-edited code or hid the result of the code under
test, tied the design to one runtime's project variable, and was too intricate to maintain.

## 1. Facts (read 2026-12-24)

### What happened and why nothing saw it

- A copy that differs from the tree is harmless for most changes. It breaks work only when a change
  alters the contract between engine and repository state - the layout of `.along/`, a projection
  format, how a gate reads state - and the repository's own state is written by the newer code before
  the copy is refreshed.
- 2026-12-24: this repository was migrated by the tree's code (Step 19, `ISSUES/done/YYYY/MM/`, new
  `CONSTRAINTS.md` format) while the copy was two days older; commits then went through
  `python scripts/along_exec.py`. The old copy read and wrote an already migrated repository.
- Nothing recorded it. A repository records only `.along/.protocol-version` (tracked; `4.9.1` here,
  `migration.py:469`). Migration steps are numbered in `migrate_protocol.py` (Step 19 is the latest),
  not recorded; the protocol bump was left for the release. `version.is_protocol_supported` checks
  `[4.8.0, 4.9.1]`, doctor only warns (`doctor.py:1095`), nothing refuses.
- The manifest (`install-manifest.json` in `homes.engine`) has `source` but no commit or hash; its
  `version` (4.9.5, the toolchain version) identifies no code; doctor says nothing about the install.

### Mixes of installed and tree code that exist today

- `repo.tool_search_path` (`repo.py:440`) puts `<repo_root>/scripts` first for any repository with a
  `scripts/` folder; about 30 callers reach it through `resolve_tool_script`: the router's tool scripts
  (`along_exec.py:403,420,428`: wrap, commit, migrate, update, kb-sync, ...), `cli.py:61` (the wheel
  entry finds the router itself), `closeout.py:708`, `lifecycle.py:1391,2303`, `gates.py:268`,
  `commands/gates.py:101,186`, `along_resolve.py:108`, `along_update.py:496,671`,
  `migrate_protocol.py:641,1444`, `resolve_code.py:359`. In this repository the installed router and
  hooks therefore run the tree's `along_wrap.py`, `along_commit.py`, `migrate_protocol.py`.
- `hooks/config.py:355,374`: a project-level hook install in the dev repository writes the relative
  `scripts/along_hook.py` - the tree's hook. `.opencode/plugins/along-gates.js` exists in this
  repository and names `along_hook.py`. `along update` installs project hooks by default
  (`feat--along-update-auto-installs-runtime-hooks`).
- `orchestrator.py:1362,1378`: in the dev repository an agent's `along ...` is rewritten to the tree's
  `along_exec.py`.
- `webdev/daemon.py:447` hardcodes `<repo_root>/scripts/along_webdev.py`.
- `along git setup` registers the merge driver and git hooks with the engine that ran it
  (`merge.py:414`, `gitgates.py:1328`, `install.engine_script`). This repository's `.git/config` points
  at the tree's `along_merge_driver.py`.
- Skills: `~/.codex`, `~/.cursor`, `~/.dsh`, `~/.pi/agent`, `~/.gemini/config` hold 22 links each into
  this tree (`-Symlink`); `~/.claude/skills` is empty.
- Legitimate uses of `repo.is_dev_repo` that stay: `along_update.py:581` (the source of
  `along update --global`), `migrate_protocol.py:805` and `hooks/config.py:2299` (do not purge the
  source's own `scripts/along_hook.py`), `along_version_bump.py:79`, `along_init.py:330`.

### Lessons from closed tickets that bound the design

- `bug--windows-hook-fail-open`, `bug--hook-activation-and-gate-deadlock`,
  `bug--update-engine-deadlock-and-cli-hardening`: a hook that exits 2 on a setup fault blocks every
  tool. A stop in hooks must come from a positively read state, never from a read error, and only
  inside a real Along context.
- `bug--stop-hook-denial-loop`: a denial on `Stop` that the agent cannot act on loops. A stop state must
  let the turn end and must not be recorded as an unresolved denial.
- `feat--updater-explicit-global-sync`,
  `bug--release-engine-mutates-before-tests-and-reinstalls-globals`: the global install changes only on
  an explicit command; nothing reinstalls it as a side effect. `along update --global` in the source
  repository is that command (`along_update.py:249` runs `install.ps1 -Target all` / `bash install.sh`).
- `bug--init-relative-hook-command`: a repo-relative hook command breaks; hook commands are absolute
  paths into the installed engine.
- `bug--non-hermetic-global-skill-tests`, `debt--skill-docs-engine-path-fallbacks`: tests never read
  the real user home; an installed-copy check is a flat install-shaped copy in a temp home
  (`tests/test_skill_commands.py`, `test_installers.py`, `test_install_engine_dir.py`).
- `debt--decouple-protocol-and-toolchain-versioning`: the protocol version changes only with the
  format, at release. Between releases several format changes share one future version, so it cannot
  tell them apart; hence the separate revision in 2.2.
- `bug--bootstrap-guard-leaks-to-children`: no state passed to child processes through the environment.

### Installer bug (REQ-7)

- Reproduced 2026-12-24: `install.ps1 -Target all -Symlink` over a copy install deleted 24 tracked files
  in `skills/` (restored). `sync_manifest` (`install.py:732`) prunes old per-file entries;
  `.../skills/along-wrap/SKILL.md` resolves through the new folder link and `remove_file` deletes the
  repository file. `symlink_ancestor` guards recorded files only. `uninstall()` (`install.py:778`) calls
  the same `remove_file` with no link check. `Remove-Item -Recurse -Force` on a junction
  (`install.ps1:305`) removes the link only on this machine (PowerShell 5.1.26100, tested in scratch).
- The manifest keeps every entry outside this run's `owned_roots` (`install.py:747`): on purpose for
  providers this run did not install, garbage for paths outside every home (`C:/Users/Admin/...`).

## 2. Design

### 2.0 One place for every check

- All detection lives in one module, `alongkit/enginefit.py`, and nowhere else:
  - `repo_fit(state_dir)` - engine against repository (2.3): versions, range, layout revision;
  - `copy_state(repo_root)` - the installed copy against its source (2.4): hash, `source_tree`,
    whether this is the recorded source or its worktree;
  - `tree_engine_on_own_repo(repo_root)` - the rule of 2.1;
  - `engine_hash(root, files)` and the readers of `.layout-revision` and of the install record.
- Each returns one result object (state, the numbers compared, the remedy command, who runs it) and
  one function renders the message from it. Router, tool scripts, hooks, lifecycle commands, doctor,
  status and the installer call these and print what they get; none of them compares versions, hashes
  or paths itself. The existing range check in `doctor.py:1095` moves onto `repo_fit`.
- A test fails when `MIGRATION_REVISION`, `MIN_SUPPORTED_PROTOCOL_VERSION`, `.layout-revision` or the
  manifest's source fields are read for comparison outside this module (same style as the helper check
  in `tests/test_alongkit.py`).

### 2.1 The installation stands on its own - REQ-3

- `repo.tool_search_path` starts with the running engine's own folder (`engines_dir()`, then the
  bundled engines) and drops `<repo_root>/scripts`. Each of the callers listed in Facts is read:
  `resolve_code.py:359` looks for a repository's `test.py`, which is not an engine and gets its own
  lookup.
- The dev-repository branches that select tree code go: a project-level hook install writes the
  absolute installed path in every repository (`hooks/config.py:355,374`); the orchestrator uses
  `along` on PATH, else its own engine (`orchestrator.py:1362,1378`); `webdev/daemon.py:447` resolves
  through the engine.
- Result: which code runs depends only on how it was started. `along ...` and the registered hooks run
  the copy. `python scripts/<engine>.py ...` runs the tree.
- The repository's state is written only by the installed engine. A tree engine (one that is not the
  installed copy) started with a state-changing command against the repository it lives in refuses,
  with "use `along ...`; to try this code, run it against a fixture", unless the copy is identical to
  the tree (`engine_hash` equal: then it makes no difference). Read-only commands run. Tests are not
  affected: they work on temp repositories and a temp home. This closes the route taken on 2026-12-24
  (`python scripts/along_exec.py` to migrate and commit).

### 2.2 The repository records what migrated it - REQ-8

- `migration.MIGRATION_REVISION`: the number of the latest migration step this engine knows (19 today).
  A test keeps it equal to the highest `Step N` in `migrate_protocol.py`, so adding a step raises it.
- The migration writes it to a tracked file `.along/.layout-revision` per context whenever it finishes,
  heal passes included. A separate file: engines already installed read the whole of
  `.protocol-version` as the version.
- Meaning: "transformed by an engine that knows steps up to N" - a lower bound that tells older engines
  to stop, not a record of which steps ran (steps stay idempotent heal passes).

### 2.3 Hard stop when the engine does not fit the repository - REQ-4

Decision (user, 2026-12-24): an engine behind its repository is abnormal and stops hard and at once, on
any difference; a repository behind the engine works while the engine promises to read it.

- `enginefit.repo_fit(state_dir)` (2.0), on the nearest `.along/`:
  - repository protocol version newer than `CURRENT_PROTOCOL_VERSION`, a patch included: stop, remedy
    "refresh the engine";
  - repository layout revision higher than `MIGRATION_REVISION`: stop, same remedy;
  - repository protocol version below `MIN_SUPPORTED_PROTOCOL_VERSION`: stop, remedy `along update`;
  - equal, older inside the range, lower revision, nothing recorded, or a state file that cannot be
    read or parsed: pass (a read fault never stops; doctor reports it).
- CLI: called by the router before every state-changing command and at the top of the tool scripts
  that change state, so a direct `python ~/.along/bin/along_wrap.py` is covered. Exit 2. Read-only
  commands work (doctor, status, show). Below the range `along update` / `along migrate` run: they are
  the remedy.
- Hooks, inside an Along context only: `UserPromptSubmit` blocks the prompt with the message where the
  runtime supports it; `PreToolUse` denies every tool call that writes a file or runs a command; reads
  are allowed. `Stop` is allowed with the message and the other Stop gates are skipped; guard denials
  are not recorded as unresolved denials.
- The message names the engine's version, range and revision, the repository's, and the exact command,
  and says who runs it: refreshing the global install is the user's explicit command
  (`along -C <recorded source> update --global`, the installer for an install without a checkout,
  `uv tool upgrade actdim-along` for a wheel); the agent stops and reports it.
- `along doctor`: the out-of-range warning (`doctor.py:1095`) becomes an error with the same message;
  the revision is shown beside the version.
- Limit, stated in the docs: an engine installed before this change has no guard.

### 2.4 In the source repository a lagging copy blocks the ticket lifecycle - REQ-2, REQ-5

- The installer records `source`, `source_commit`, `source_dirty`, `source_tree`
  (`git rev-parse HEAD:scripts`) and `engine_hash` (2.5).
- "Current" in the recorded source repository and its worktrees: the copy's `engine_hash` equals the
  hash of the source checkout's `scripts/` on disk, or the recorded `source_tree` equals the source
  checkout's `HEAD:scripts` (one git call; the main checkout's HEAD, also when asked from a worktree:
  an unmerged branch is not yet the repository's engine).
- Where the agent runs into it - refusals, not notes:
  - `along start <slug>`: refuses while the copy is not current. Work on an issue starts under gates
    that are the committed code.
  - `along wrap`, `along issue done`: refuse while the copy is not current. An issue that changed the
    engine is closed by that engine: commit, the user refreshes the copy, then wrap. This is the step
    that went wrong on 2026-12-24 (an old wrap filing into a new layout).
  - `along version-bump`: refuses while the copy is not current. A release is cut by the engine it
    releases.
  - The Stop gates `wrap_before_stop` keeps holding the session at its end, so the refused wrap cannot
    be skipped; the refusal text is what the agent reports to the user.
  - First prompt of a session (once per session): the same statement goes into the agent's context
    through the hook answer, so it knows before it starts.
  - `along doctor` and `along status`: an error line (doctor exits non-zero), not information.
- Bypass is the user's call, as for every gate: `--force-reason "<why>"` after their reply, recorded in
  `along gates stats`. Running the tree's engine instead is closed by 2.1.
- Outside the source repository none of this applies: a consumer repository is covered by 2.3.

### 2.5 What the installed copy is - REQ-1, REQ-6

- `install_manifest.py sync` (the one Python engine both installers call) writes the fields of 2.4.
- `engine_hash`: the one function of 2.0, sha256 over the sorted relative
  paths and bytes of `install.engine_files()` (engines plus `alongkit`; no `dashboard/`, no
  `__pycache__`), used for the copy and for a source tree alike.
- `along doctor` shows the copy's path, source path and commit (marked dirty when it was), current or
  not, `source not found` when the recorded tree is gone, skill folders that are links into a checkout,
  and a merge driver or git hook registered with a path outside the installed engine.

### 2.6 Installer safety - REQ-7

- The check lives in `install.remove_file`, so pruning and `uninstall()` share it: a path that resolves
  through a link (`symlink_ancestor`) or whose `os.path.realpath` lies outside the owned root is never
  deleted; the entry leaves the manifest and is reported `skipped (linked)`. Removing the link itself
  stays allowed.
- Manifest entries under no home recorded in `homes` (all providers, not just this run's) are dropped
  from the record; nothing is deleted on disk. Entries of providers this run did not install stay.
- Skills: copies are the default. `-Symlink` stays an explicit opt-in for other users; doctor reports
  it (2.5). This machine goes back to copies in step 7.

### 2.7 Procedure and docs

- Order for a change to the layout, a projection format or how a gate reads state. It ships a migration
  step. In this repository: commit the engine change with its tests (own state untouched) -> the user
  refreshes the copy -> `along update` migrates the repository and regenerates projections with the
  copy -> commit that. 2.1 and 2.4 enforce the order; the checklist states it.
- Written in `docs/topic--setup-and-workflow.md` (what runs where, the rule of 2.1, the stops of 2.3
  and 2.4 with their messages, what doctor shows, how to check an installed copy without a live
  session), the completion checklist in `.along/PROTOCOL.md`, `README.md` install section, skill
  `along-update`.

## 3. Open decisions (user)

None. Decided 2026-12-24: no mixes (2.1); hints are refusals in hooks, CLI and the ticket lifecycle
(2.3, 2.4); hard stop on any newer version and below the supported range (2.3).

## 4. Steps (along-team step loop)

1. Tests first (flat install-shaped copy in a temp home, temp repositories; nothing reads the real
   home):
   - one place: the structural test of 2.0;
   - no mixes: under the installed router `along wrap` and `along commit` start the copy's scripts in
     a repository that has its own `scripts/along_wrap.py`; a project hook install in a look-alike of
     the dev repository writes the installed absolute path; the orchestrator rewrite does not point
     into the tree; a tree engine refuses a state-changing command on its own repository when the copy
     differs, runs it when the copy is identical or absent, and runs read-only commands;
   - revision: `MIGRATION_REVISION` equals the highest step; a migration and a heal pass write
     `.along/.layout-revision`; a repository without the file passes;
   - guard: one patch newer, and a higher revision at the same version, refuse in the router and in a
     directly started tool script; read-only commands work; the hook blocks the prompt, denies a write
     and a command, allows a read, allows Stop, records no unresolved denial; an unreadable state file
     passes; no stop outside an Along context; below the range stops and `along update` runs;
   - lifecycle: with a copy that is not current `along start`, `along wrap`, `along issue done` and
     `along version-bump` refuse in the source repository and in its worktree, pass with
     `--force-reason`, pass when current by hash and when current by `source_tree`; a consumer
     repository is not affected; the first-prompt statement appears once per session;
   - installer: stale entry under a linked skill folder survives pruning and `uninstall`; copy over
     linked and linked over copy leave the source untouched; foreign-path entries dropped, another
     provider's entries kept after a single-target install;
   - manifest fields; hash equal for an unchanged tree, different after an edit; doctor output for a
     current copy, a lagging copy, a missing source, linked skills, a foreign driver path.
   Read first and settle here: the whole-tree guard tests that compile this repository's own
   projections with the tree's code (see Risks).
2. No mixes (2.1).
3. Layout revision (2.2) and the guard in CLI, tool scripts, hooks, doctor (2.3).
4. Manifest fields, hash, doctor (2.5); lifecycle refusals and the first-prompt statement (2.4).
5. Installer safety (2.6).
6. Docs and checklist (2.7).
7. On this machine, in the order of 2.7: commit; the user runs `along update --global` (copies, no
   `-Symlink`) - `git status` stays clean, `~/.claude/skills` holds the Along skills again; then with
   the copy: `along git setup` (driver path), `along update` (writes `.along/.layout-revision`,
   replaces the project hook files that point into the tree), `along doctor` clean.
8. Verify, commit via `/along-commit`, wrap.

## 5. Verification

- `python .along/scripts/test.py` green; new tests red before their step and green after.
- By hand in step 7: with the copy one commit behind, `along wrap` refuses and names the command; a
  throwaway repository with `.along/.layout-revision` raised by one stops the installed hook and
  `along wrap`; `python scripts/along_exec.py wrap` in this repository refuses while the copy differs.

## 6. Risks

- Engine work in this repository now has a fixed rhythm: every issue that changes `scripts/` ends with
  the user refreshing the copy before the wrap. That is the intended friction; the cost is one command
  per such issue.
- A projection-format change cannot regenerate this repository's projections in the same commit as the
  code (2.7). Whole-tree guard tests that compile the live checkout with the tree's code would be red
  for the commit in between. Step 1 reads them and decides: they accept the previous format until the
  migration commit, or that one commit takes the user's `--force-reason`.
- Dropping `<repo_root>/scripts` from tool resolution removes an override some consumer repository may
  rely on. None is known; the docs name the change.
- Every new migration step stops engines that do not know it, also steps an older engine would have
  survived. Accepted: a step means the repository was transformed, and refreshing is one command.
- A contract change made without a migration step is invisible to the guard; the lifecycle refusals of
  2.4 still catch it in this repository, nothing does in others until the release bump.
- Until step 7 the copy on this machine has none of this.

## Revision 2 (2026-12-24T19:22:55Z, along plan revise)

Reason: Phase 1 research: hooks cannot read command text, no state-changing registry, no once-per-session mechanism, start and supersede lack a bypass flag, heal passes write no state

Corrections from the Phase 1 research (`.along/.session/installed-engine-drift/research.md`). All stay
inside the ticket's requirements.

1. 2.3, hooks and the remedy. `ADR-2026-12-23--gates-never-read-command-text` forbids a runtime gate to
   judge a shell command's text, so hooks cannot let `along update` / `along migrate` /
   `along update --global` through while denying other commands. In a stop state hooks deny every write
   and every command, in both directions; the remedy is run by the user. The CLI itself still runs
   `along update` / `along migrate` below the supported range. The sentence "The remedy stays runnable,
   in CLI and hooks" applies to the CLI only.
2. 2.3, where the stop sits in hooks. It is an engine precondition in `HookEngine.evaluate`
   (`hooks/engine.py`, before the gate loop), not a catalogue gate: a catalogue gate is subject to
   profiles and shadow mode and its denials are recorded as unresolved. It therefore carries no
   `[gate: ...]` badge in any scanned document (it would be a dangling reference for
   `along hook verify`); the docs describe it in prose. Tool classes come from one new helper
   `mutates(event)` in `hooks/adapters/normalize.py` over the existing `WRITE_TOOLS`, `SHELL_TOOLS`,
   `DELETE_TOOLS`, `SUBAGENT_TOOLS`; anything that is not a known read or search tool is denied.
   On `UserPromptSubmit` the stop returns a deny (Claude, DSH, Codex, Cursor block the prompt;
   OpenCode, Pi and Antigravity cannot, the `PreToolUse` deny covers them). On `Stop` it returns allow
   with the message. The decision is recorded in an ADR at wrap (the same ADR item 7 asks a new runtime
   check to be justified).
3. 2.3, "every state-changing command". No registry of state-changing commands exists. `enginefit`
   holds the one list, written as the read-only commands and subcommands (status, doctor, help and
   version, `issue show|list`, `plan status`, `milestone list|show`, `session bindings`, `kb search`,
   `kb-search`, `budget`, `gates stats|denials`, `transcript`, `config show`, `permissions`, `lint`,
   `git status`, `worktree list|status`, `scratch state`, `question list|show`, `graph-*`); everything
   else is guarded. The router calls it at the existing choke point (`along_exec.py`, beside
   `_require_installation`); the state-changing tool scripts call it at their top.
4. 2.4, bypass. `along start` and `along issue supersede` have no `--force-reason` today; the flag is
   added to both and goes through `decisions.bypass_for` with one new bypass name in `bypass.py`
   (`ENGINE_COPY`), so authorisation and recording are the existing ones. `along version-bump` uses its
   existing `-n --reason` path (`RELEASE_GATES`). `along status` keeps exit 0 and prints the error line
   first; doctor counts it in `errors` with the `[FAIL]` tag.
5. 2.4, first-prompt statement. No once-per-session mechanism exists. The flag is kept in the
   per-session activity trace (`predicates.load_activity_trace` / `save_activity_trace`); the Claude
   adapter gets a `UserPromptSubmit` branch that turns a notice into
   `hookSpecificOutput.additionalContext` (Codex already has it). The statement is a notice on an
   allowed prompt, so the normal prompt bookkeeping in `record_tool_activity` still runs. Runtimes
   whose prompt hook cannot inject context (OpenCode, Pi, Antigravity, Cursor) rely on the refusals.
6. 2.2, writers of the revision. `Migration.record_state` is called on the full path only. The revision
   is written by one new `Migration` method, called on the full path, in the heal branch and in the
   "nothing to do" branch of `migrate_protocol.run_migrations`, and beside the two other writers of
   `.protocol-version` (`along_update.py --recursive`, `along_version_bump.py --protocol`).
   `.layout-revision` is added to `protocol_patterns` in `lifecycle.py` (auto-commit in submodules) and
   not to `repo.STATE_ENTRIES`.
7. 2.0 / 2.5, the install record of the running copy. No helper finds it. `enginefit.install_record()`
   reads `install-manifest.json` beside the running engine's folder (a file install), else in
   `install.Homes.defaults().engine` (a tree engine, the OpenCode helper copy, a wheel). `engine_hash`
   covers `install.engine_files()` without the `dashboard/` entries (`engine_files` includes them).
8. Risks, whole-tree guard tests. No test compiles `.along/ISSUES.md`, `CONSTRAINTS.md`, `DECISIONS.md`,
   `docs/INDEX.md` or `llms-full.txt` from the live tree and compares it with the committed file; exact
   equality exists only for the AGENTS.md managed block and `.along/PROTOCOL.md`, rendered from the
   skill sources. The risk reduces to the parse and size tests on live files; nothing to settle in
   step 1.
9. Step 2, existing tests that assert the removed behaviour and are rewritten with it:
   `tests/test_init_hook_commands.py` (`test_dev_repo_local_install_preserves_portable_relative_command`
   and the two `test_hook_command_uses_python*`), `tests/test_hooks_codex.py`
   (`test_manifest_uses_nested_schema_and_forwards_repo_root`), and the fixture copy in
   `tests/test_skills_and_scripts.py` `test_33`.
