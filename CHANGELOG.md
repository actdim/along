# Changelog

All notable changes to this project, newest first.

## v5.0.0 - 2026-12-26

- docs: file two 5.1 issues found during the 5.0.0 cut: test runs keep failed test names and output; the subprocess-pool test leaks its fixture on Windows CI (refs #test-failure-names-persisted)
- docs(release): pull six small issues into v5.0.0 with approved plans (subprocess encoding regression, Python 3.11 floor, session create -s flag, doctor protocol-leak check, skill doc engine paths, backfill test gaps); bug--root-pnpm-lockfile-from-build recorded in v5.0.0 (refs #release-v5-0-cut)
- fix(kb-sync): a broken link on an append-only Blackboard Record line of a session log is history, reported as a notice and not counted as broken, so the strict release link gate no longer fails on a record that may not be edited; every other broken link still fails (refs #link-gate-append-only-conflict)
- fix: Vanished-dir ledger test compares canonical paths, so its open patch fires when append_event reaches the events file through live_context's realpath under a Windows 8.3 short TEMP; reproduced the CI failure locally with a short TEMP. (refs #ledger-vanished-dir-test-windows)
- fix(install): same_path and under expand Windows 8.3 short names (GetLongPathNameW, links untouched), so a checkout reached through a short TEMP such as the GitHub runner's matches its long-form install record; TestARealInstallIsCurrent gives the installer the test interpreter on PATH and says when no manifest was written (refs #installer-current-test-env-dependent)
- fix(gates): a shell command's tree diff no longer makes another session's concurrent write this session's own at Stop; shell-diff paths are kept in turn_shell_writes, excused when another session wrote them explicitly, and never excuse anything for other sessions; overlap regression tests (refs #shell-snapshot-steals-foreign-writes)
- fix(telemetry): the hook no longer looks for a tracer it cannot reach; in orchestrated runs it writes one tool record per allowed Pre/PostToolUse (tool, phase, runtime, decision, run id, exit code, duration) to the session ledger, conventions map those fields for the ledger exporter, and compaction drops tool records first (refs #hook-otel-export-noop)
- fix(docs-site): README links resolve against the repository root on the site, so a link to a repository file becomes its GitHub blob URL instead of a missing page under docs/; mkdocs build --strict passes (refs #site-readme-links-resolve-wrong)
- docs: file eight v5.2.0 improvements adopted from agent-harness-next (failure remedy catalog, gate profile floor, change-impact test selection, rule pack overlays, skill trigger evals, skill install profiles, daemon auto-resume, instruction ownership map) (refs #failure-remedy-catalog)
- docs: Along has an emblem (D1), a dark and light banner, a social preview and three how-it-works diagrams (structure, human process, daemon preview) as static SVGs under docs/assets/; README opens with them, the docs site shows the emblem as logo and favicon with a brand palette, the link hook resolves src/srcset of inline images, and the dashboard favicon is the emblem. (refs #readme-branding-and-diagrams)
- docs: Along emblem, banner and three how-it-works diagrams (structure, human process, daemon preview) as static dark and light SVGs; README opens with them, the docs site uses the emblem as logo and favicon with a brand palette, the link hook resolves src/srcset of inline images, and the dashboard favicon is the emblem
- fix(telemetry): .along/telemetry/ ignores itself (written by the spooler before the first WAL line and by along init) and the untracked_exports commit gate refuses any staged path under it; this repo's .gitignore lists it too (refs #telemetry-spool-not-gitignored)
- docs: file schema-driven data structures debt (one formal versioned schema per structure as single source of truth for models, validation, docs and API) and make telemetry and diagnostics issues blocked by it (refs #schema-driven-data-structures)
- fix(tests): the affected-mode runner test drives test.py main() in-process with a mocked suite instead of a nested run on the live checkout, so a tree change during the run no longer fails it; guard tests stay in real affected runs (refs #affected-mode-test-live-tree)
- docs: file telemetry and diagnostics issues: hook OTel export no-op and unignored telemetry spool bugs, telemetry schema (formal versioned schema shared by local JSONL and OTel), diagnostic levels with progress events, harness artifact pointers (refs #telemetry-schema)
- fix(worktree): start --worktree carries an uncommitted ticket into the worktree and names its branch (the guard accepts the worktree and start branches); worktree remove refuses uncommitted work outside projections without --force, always prunes the registration and deletes the branch once merged (refs #worktree-start-remove-gaps)
- fix: an agent refreshes a lagging installed copy itself: when the copy lags behind committed engine code and scripts/ holds no uncommitted changes the message hands the refresh to the agent (enginefit.AGENT); with uncommitted engine changes, a repository newer than the engine or a tree engine on its own repository it stays the user's command (refs #agent-refreshes-lagging-copy)
- fix(worktree): keep plan-approval evidence across worktree remove: a removed worktree context resolves to the primary, remove merges the approval log and rebinds sessions, a missing ledger is reported instead of revoked as forged (refs #worktree-remove-revokes-approval)
- fix: the test suite does not depend on the machine and runs on Linux with one command: testenv.start_run removes the host's ALONG_ENGINE_DIR, ALONG_HOOK_SCRIPT and ALONG_CONTAINER and puts a do-nothing stand-in for uvx first on PATH; docker/run-tests.sh runs the full suite in a throwaway Linux container from a read-only mount (refs #linux-test-run-gaps)
- refactor: one installed engine and a hard stop when the engine does not fit the repository: all comparisons in alongkit.enginefit, layout revision file, install record with source commit and hash, lagging copy blocks start/wrap/done/version-bump, hooks deny writes in a stop state, engines no longer search a repository's scripts folder, installer never deletes through a link; file migration-walks-worktrees and linux-test-run-gaps (refs #installed-engine-drift)
- fix: The migration stays inside its own state: steps scan through migration.state_files and context_files (no worktrees, package folders or other checkouts), an unreadable file is skipped, a legacy .agents with only foreign files no longer re-runs the chain. along update in this repository exits 0 and wrote .along/.layout-revision. (refs #migration-walks-worktrees)
- chore(issues): file worktree-merge-without-primary: worktree merge goes only through the primary working copy and fails on another session's uncommitted overlap; add a preflight naming the owning issues and a remote integration path that leaves the primary untouched (refs #worktree-merge-without-primary)
- refactor: Closed issues are archived by completion month (ISSUES/done/YYYY/MM/) through one path authority, alongkit.entities.archive: wrap, issue done, supersede and reopen move ticket and folder with links rebased; key lookup parses one file; full scans use an untracked front-matter index cache; legacy flat done/ stays readable; migration Step 19 (also a heal pass) partitions it with git mv and link rewrites; archived issues are out of default search. Fixed on the way: dashboard collector and the commit stub gate on moved tickets. This repo migrated (477 issues); closed-key lookup 3.37 s -> 1.65 s (startup 1.08 s). Protocol minor bump left for the release. (refs #done-archive-month-partition)
- refactor: one alongkit.decisions facade answers close route, issue completion, plan approval (edit/session/close) and uncommitted leftovers for wrap, issue done, commit, start, session close, Stop hook and gates; done closes only via wrap with a recorded approved plan, issue done requires --status superseded|duplicate|cancelled; start drops the slug-substring heuristic; one bypass grant per wrap; contract tests and ADR-2026-12-24--done-is-a-wrap-delivery-with-shared-decisions (refs #unify-lifecycle-decisions)
- chore(issues): file standards-grounded-rules-and-review: anchor rule packs and code review to published standards and linter rule ids, linter-first split, per-language review checklists (refs #standards-grounded-rules-and-review)
- fix: a wrap forced past unchecked criteria records forced_close on the closed issue, and validate_issue_completion (wrap, commit stub gate, doctor) waives only those items on that record, so the closing commit passes without -n; wrap refuses --force-reason for stubs before any write (refs #wrap-force-commit-silent-fail)
- fix: Container test reads along inference show --json endpoints as the list the CLI prints, indexed by name; opt-in container suite passes (15 passed, 5 live-inference skipped); full suite green. (refs #docker-test-endpoint-list-shape)
- fix: along --version and -V work through along_exec.py, so the file-install shims match the wheel entry point and the docker/Dockerfile build check passes (image builds on a git archive copy); static test checks every along call in the Dockerfile against the router; .dockerignore skips .pytest_cache; file bug docker-test-endpoint-list-shape for the container test that reads inference endpoints as a map. (refs #dockerfile-version-check-fails)
- fix: release CI precondition judges release jobs, not whole runs: release.ci_jobs lists job ids that must have run and passed on the commit (skipped = not run, newest run that ran a job decides, a manual dispatch counts); this repo requires python and dashboard-ui; without ci_jobs an all-skipped run no longer counts as green (refs #release-ci-precondition-skipped-jobs)
- fix: along start uses the same closed-issue leftover rule as along session list and the Stop hook (closeout.done_leftovers), so a path committed after the issue closed no longer blocks starting new work (refs #start-stale-done-leftovers)
- fix: CI-only test failures: runtime-binary tests stub their binary (CI has no claude/agy), webdev which-stub no longer invents a global along, Stop excuse compares whole-second turn stamps with >=, wrap matches .along/PROTOCOL.md and HISTORY.md by path_key (case kept off Windows), spawn_group_kwargs and the git-budget spawn counter work on POSIX, argparse test strips args after --, hostconfig accepts rooted paths on Windows 3.13; conftest hides agent CLIs and a global along from PATH so local runs match CI. [ci: python, gates, dashboard-ui] (refs #ci-python-docker-tests-red)
- fix: sk- key patterns skip issue slugs where sk is a word (bug--sk-..., task--fix-sk-proj-...); one definition in alongkit/secret_patterns.py serves the telemetry and diagnostics redactors, so diagnostics no longer cuts task-- and desk- slugs and masks Anthropic keys as sk-ant-[REDACTED]. (refs #redactor-sk-word-in-slug)
- fix: Stop hook stops flagging closed issues and other sessions' edits as uncommitted work: closed-issue leftovers skip projections and paths committed since the issue's closing commit (same set as along session list), the turn snapshot compares content not staged state, and paths attributed to another live session are not charged to the turn. (refs #stop-hook-uncommitted-false-positives)
- fix: the Tests select job ignores bracket text that is not a list of job names (placeholders in commit messages no longer fail CI); a misspelt job name still fails; file bug ci-python-docker-tests-red. [ci: gates] (refs #ci-marker-placeholder-fails-select)
- feat: Tests jobs run only when selected: a ci marker with job names in the head commit (push and PR, none without it) or the workflow_dispatch jobs input; select job gates the four jobs; release list without docker; VS Code gh tasks (refs #ci-job-selection)
- feat: Opt-in hook transcript delivered: hooks.record_transcript / along_hook.py --transcript / ALONG_HOOK_TRANSCRIPT=1 append one redacted line per gated call to .along/diagnostics/transcripts/<slug>.jsonl; along transcript list|view|stats read it. Runtime E2E runner dropped (needs signed-in runtimes and paid model calls, would skip in CI). Trade-offs section added to docs/topic--runtime-hooks-and-gates.md. (refs #hook-transcript-stream)
- refactor: Session-start reads are checked in tokens (mandatory_session_tokens, 4,500) instead of bytes; CONSTRAINTS.md lists one ADR key per active ADR. Mandatory reads went from ~8,180 to ~4,090 tokens. The 3k goal was dropped because AGENTS.md + ISSUES.md alone are ~3k. (refs #session-start-token-target)
- docs(issues): record Muse-Glimmer 72K profile results in Strata spike (refs #strata-vs-llamacpp-speed)
- debt: along commit --paths commits a named path whose deletion is already staged (misspelled paths still fail in git); the dead hook escalation chain (route_escalation, handler registry, FileEscalationHandler, run-record outcomes, along_hook registration) is removed, the file transport stays. (refs #commit-deletions-dead-escalation)
- fix: test_turnkey_webdev copies the repository's along-webdev skill into its temp repo, so the pipeline dry run no longer depends on a global install or the home directory. (refs #webdev-turnkey-test-home-dependent)
- feat: gate denials record their file targets and settle as target-gone once the file is gone; denials of ended sessions are tagged inherited and still block; along start lists unsettled denials; gates denials shows the owner session; the Stop plan check excuses another session's previous-turn writes. (refs #gate-denial-lifecycle)
- debt: gates never read shell command text: cli_safety, destructive_command, head_switch_protection, the escalation classifier and every shell branch removed; commit gates run in git hooks and CI; entity deletion refused at commit by key continuity; test_before_stop reads run records (started, doc and targeted modes); removed gate ids tolerated with a doctor warning; ADR-2026-12-23--gates-never-read-command-text supersedes ADR-2026-10-17. (refs #gates-drop-command-parsing)
- fix: test_destructive_command pins HOME/USERPROFILE for the home-directory delete case so the result no longer depends on the test process environment; new test shows a temp-dir home passes and an outside home is held (refs #destructive-test-home-dependent)
- fix: gates ack settles once the user replied after the denial (before or after the ack); gates approve needs a user message after the denial (unverified where none are recorded); help, closeout, wrap and Stop messages name both commands with one meaning each; PROTOCOL reference, docs and ADR-2026-12-23--denial-ack-and-approve-settlement updated (refs #gates-ack-approve-confusion)
- fix: wrap (delivered statuses) refuses an issue whose recorded plan was never approved, from any session; front matter alone does not count; --force-reason passes it and is recorded; closeout lists 'plan not approved'; cancelled/superseded/duplicate need no approval; fixtures that wrap now approve their plan; docs updated (refs #wrap-ignores-plan-approval)
- fix: redactor sk- and sk-ant- key patterns get a left word boundary, so task--<long-slug> paths and words like desk-/disk- pass unchanged while real keys after start, space, =, quote, colon or -- are still redacted; denial targets keep the full issue key (refs #redactor-sk-pattern-mangles-slugs)
- fix: kb-sync --accept-drift refuses a source name that matches several tracked sources and lists them; suffix matching respects a / boundary (a/notes.md no longer matches xa/notes.md); tests replace the old every-match pin and cover the boundary and a unique basename; docs describe the matching rule (refs #provenance-accept-basename-ambiguity)
- fix: along kb --help / -h prints the kb group usage (sync, search) and exits 0 instead of running an empty search; kb dropped from KNOWN_HELP_BUGS; test covers both flags (refs #kb-help-runs-search)
- refactor: Tests added: python -m alongkit --version through __main__.py; provenance with two same-basename sources; graph-impact skips write_policy: manual and locked docs. Filed bug--provenance-accept-basename-ambiguity (bare basename / unbounded suffix accept). 2871 passed. (refs #backfill-test-gaps)
- refactor: SKILL.md fallbacks now point at ~/.along/bin/along_exec.py (dash, team; repo-root kb-search line removed). tests/test_skill_commands.py: static check plus --help for all 37 documented subcommands from an install-shaped flat copy. Filed bug--kb-help-runs-search. 2866 passed. (refs #skill-docs-engine-path-fallbacks)
- feat: along doctor warns [WARN: protocol-leak] on legacy docs/topic--along-protocol.md (managed or unmarked, no delete advice for unmarked) and on INDEX.md/llms.txt/llms-full.txt that link or inline it, prints the along update + kb-sync fix, [OK] when clean; runs in full doctor and --docs. 5 tests; 2861 passed. (refs #doctor-detect-protocol-leak)
- refactor: session create no longer binds -s to --summary; -s is --status in every along session command, -m unchanged. Tests in test_session_create, CLI reference note, CHANGELOG Breaking. 2856 tests passed. (refs #session-create-flag-standardization)
- feat: require Python 3.11+: requires-python >=3.11 in pyproject, PEP 723 headers and uv.lock, runtime floor and doctor messages at 3.11, CI drops 3.10, tomllib without fallback, README/topic docs/schema.jsonld/CHANGELOG updated. (refs #require-python-311)
- fix: 16 capturing subprocess calls (graph engines, devenv, daemon, deepseek/opencode runners) now decode with encoding=utf-8, errors=replace; AST guard test in test_alongkit fails on any new text=True call without encoding= in scripts/. 2853 tests passed. (refs #subprocess-text-without-encoding-regression)
- fix: Dashboard build runs inside its package (pnpm -C packages/dashboard-ui run build), root build calls it via npm; .along/scripts/build.py same. Root cause: pnpm 12 implicit install before pnpm run in the root wrote a stray root lockfile and pruned root node_modules/.pnpm. Verified: no root lockfile after npm run build and build.py, Vite build ok, tracked lockfile unchanged, 2851 tests passed. (refs #root-pnpm-lockfile-from-build)
- refactor: Backfilled acceptance criteria in 113 done issues with evidence per tick; doctor stub-issues 113 -> 0; unverifiable or missing work moved to 7 new v5.1 issues; four 5.1 issues paused; stray root pnpm-lock.yaml removed and filed as a bug. (refs #done-issue-acceptance-criteria-backfill)
- feat(gates): add shared-checkout branch guard (head-switch-protection, head-switch-drift) (refs #shared-checkout-branch-guard)
- fix(telemetry): read OTEL settings from .env chain, treat OTEL_EXPORTER_OTLP_ENDPOINT as base URL, probe status with auth headers (refs #otlp-endpoint-env-resolution)
- fix: Six load-sensitive tests made deterministic: circuit-breaker counts git spawns instead of child-written markers; short deadlines became hang guards. 30x stress and 4 full runs green. (refs #doctor-git-budget-test-timing)
- docs(planning): record operator decision A (type untyped HISTORY lines) for changelog backfill (refs #changelog-backfill-v5-0)
- feat(env,docker,docs): add daemon default, git identity, --build-context, and Codex CLI (Steps 1-4) (refs #autonomous-multi-runtime-mvp)
- feat(session): support persistent scope across parent and nested subprojects (refs #multi-subproject-scope)
- feat(telegram,daemon): implement Telegram gateway MVP callbacks, escalations, /task, and /answer (refs #agent-execution-gate-telegram)
- feat(cli,orchestrator): add along question CLI, brief contract, --auto-approve-plan, and TTY answer loop (refs #agent-interactive-stdin-bridge)
- feat(acp,orchestrator): add ACP runtime bridge and unified schema 2 run events (refs #acp-runtime-bridge)
- docs(issues): record plan approval (refs #orchestration-runner-reliability-followup)
- fix(wrap): skip living-plan checklist gate on non-delivered wraps (refs #wrap-keep-open-plan-checklist)
- feat(inference,runner): enforce config-only harness routing Phase A (refs #harness-config-only-routing)
- feat(inference,cli): add along inference launch for interactive harnesses (refs #interactive-harness-inference-launch)
- feat(inference,runner): pi custom endpoint support (work in progress snapshot) (refs #pi-custom-endpoint-support)
- docs(planning): record maintainer decisions in cli-black-box-contract (exit-code decades, slug codes, tracebacks kept) (refs #cli-black-box-contract)
- fix(runner,codex): isolate CODEX_HOME via runtime_home, bypass interactive trust prompt cleanly, and align codex_sandbox_mode (refs #codex-acp-headless-gaps)
- refactor(env,docker): unify docker and along env around config.yaml and .env (refs #docker-config-and-env-file)
- fix(hooks,docker): use python3 hook commands, engine dir separation, and keep-alive compose (refs #linux-container-acp-hook-gaps)
- feat(tests,docker): add repo-tracked tests/along-home and host:port firewall egress (refs #repo-test-along-home)
- fix(hooks,doctor): block package-cache reads and add doctor runtimes (refs #external-runtime-inspection-gaps)
- fix(doctor): bound git subprocesses with GitBudget and bounded kill (refs #doctor-hangs-on-submodules)
- fix(session): handle missing and purged ledger session directories (refs #ledger-missing-events-dir)
- feat(history): support typed HISTORY entries and managed CHANGELOG journal block (refs #history-typed-entries)
- fix(worktree): fix affected attribution, wrap redirect, and merge-to-wrap flow (refs #worktree-lifecycle-context-gaps)
- fix(lifecycle): delegate workspace member test runs and skip 0-test runners (refs #nested-subproject-test-run)
- fix(tests): eliminate temp directory leaks with run-root redirection and leak check (refs #test-temp-dir-leak)
- fix(tests): isolate ALONG_HOME and diagnostics per test run (test-runs-pollute-global-diagnostics) (refs #test-runs-pollute-global-diagnostics)
- refactor(config): unify repo settings in .along/config.yaml and share migration engine (refs #unified-repo-config-yaml)
- refactor(envcfg): use Docker Compose env syntax and plain api_key (refs #compose-style-env-references)
- feat: add along permissions allowlist, auto-mode guidance, and chaining guard (refs #along-command-permission-allowlist)
- feat(hooks): add plan-state next-step hint after repeated require_plan_approval holds (refs #plan-approval-denial-storm)
- fix(hooks): break Stop denial loop, bound consecutive Stops, and speed up Stop (refs #stop-hook-denial-loop)
- fix: overlay nested git repo ISSUES in index snapshots and harden along commit abort/staging (refs #projection-protection-false-positive-staged)
- fix(hooks): stop reading content-search regexes as paths in containment and preflight [bug--containment-grep-regex-as-path]
- fix(hooks): judge plan approval against its own slug ledger (refs #gate-approval-baseline-false-positive)
- fix(budget): cap ISSUES.md backlog to BACKLOG_BOARD_LIMIT = 30 (refs #issues-md-budget-overflow)
- chore(along): reset inactive issue statuses and archive stale planning sessions
- docs(issues): detach from autonomous MVP epic (refs #gate-event-remeasure)
- docs(issues): detach from autonomous MVP epic (refs #gate-config-layers)
- docs(issues): file Telegram gateway follow-up beyond the MVP (refs #telegram-gateway-extended)

## Unreleased

### Features
- **Host local inference endpoint & CLI** (`feat--host-local-inference-endpoint`):
  - Added `inference:` host configuration schema and validator (`scripts/alongkit/hostconfig.py`, `config/along-host-config.schema.json`, `config/along-host-config.example.yaml`) supporting declared wire APIs (`openai-chat`, `openai-responses`, `anthropic-messages`), `api_key_env` secret references in `~/.along/.env`, and idempotent `ensure` argv commands with optional JSON stdout overrides.
  - Added `scripts/alongkit/inference.py` (`load_endpoints`, `resolve`, `health`, `ensure`, `runtime_launch` for `claude`, `codex`, and `opencode`; explicit `InferenceUnsupported` refusal for runtimes without custom endpoint support or missing APIs; secret masking on `Launch`, run records, dry-run payloads, transcripts, and error messages).
  - Added `along inference [show|ensure|env]` CLI (`scripts/alongkit/commands/inference.py`), `--inference` support in `along run`, `PipelineOrchestrator` stage option `inference`, `tests/conformance/acp_probe.py run --inference`, opt-in live test helper `tests/support/local_inference.py`, and [Host Local Inference Endpoints](./docs/topic--local-inference.md).
- **Multi-root workspace hook routing & host containment roots** (`feat--multi-root-workspace-and-containment`):
  - Hook adapters (`antigravity`, `claude`, `codex`, `dsh`, `generic`/`opencode`, `pi`) and `hookpreflight` extract all attached harness folders into `HookEvent.workspace_roots`; `repo.find_hook_root`, `along_hook.py`, and `HookEngine` route disjoint multi-root workspaces by target path without dropping secondary Along repos.
  - Added `~/.along/config.yaml` top-level `containment.read_roots` (machine-wide read-only) and exact-canonical-path `repos.<path>.containment` (`read_roots`, `write_roots`, `inherit_host`), runtime-scoped user-level Claude/Codex writable roots, anti-self-escalation isolation (repo-tracked files never grant `write_roots`), `GLOBAL_READ_DIRS` write protection, and `read_roots` canonical naming (with `allowed_roots` / `--allow-root` preserved as backwards-compatible aliases) across `along start` and `along issue update`.

### Breaking Changes
- **One installed engine, and a lagging engine stops the work** (`debt--installed-engine-drift`):
  - Changed: an engine starts only its own scripts. `repo.tool_search_path` no longer searches `<repo_root>/scripts`, hook commands always name the installed `along_hook.py` (the Along source repository lost its relative `scripts/along_hook.py` form), and `along doctor` flags a relative hook path in any project manifest.
  - Added: `scripts/alongkit/enginefit.py`, the one module that compares an engine with a repository and an installed copy with its source. A repository at a newer protocol version (patch included) or a newer layout revision than the engine, or below the supported range, stops every state-changing `along` command (exit 2) and, in the hooks, every write, command and prompt; reads and the end of a turn stay allowed. Below the range `along update` / `along migrate` still run from a terminal. `along doctor` reports it as `[FAIL]` (was `[WARN]`); `version.is_protocol_supported` is removed.
  - Added: `.along/.layout-revision` (tracked; the number of the latest applied migration step, `migration.MIGRATION_REVISION`), written by `along update`, `along migrate` and `along version-bump --protocol`.
  - Added: the install manifest records `source_commit`, `source_tree`, `source_dirty` and `engine_hash`. In the repository the copy was installed from, and its worktrees, a committed engine change makes the copy lag: `along start`, `along wrap`, `along issue done` and `along version-bump` refuse and name `along -C <source> update --global` (`--force-reason` records a bypass under the new name `engine-copy`; `along start` gained the flag), `along status` shows an error, the first prompt of a session tells the agent, and `along doctor` gained an "Installed Engine" section (copy, source and commit, current or not, linked skill folders, a merge driver or git hook registered outside the installed engine).
  - Fixed: the installer no longer deletes through a link. A copy install followed by `install.ps1 -Symlink` pruned the previously recorded files through the new links and deleted 24 tracked files in the checkout's `skills/`; `install.remove_file` now refuses a path reached through a link or outside its owning root (`skipped (linked)`), in pruning and in uninstall, and manifest entries under none of this machine's homes leave the record without being deleted.
- **Gates never read shell command text** (`debt--gates-drop-command-parsing`, ADR-2026-12-23--gates-never-read-command-text):
  - Removed: the `cli_safety`, `destructive_command` and `head_switch_protection` gates, the autonomous escalation classifier (no command is escalated from its text), the approval-record shell guard of `require_plan_approval`, the shell read paths of `workspace_containment`, the shell branches of `entity_deletion_protection` and `worktree_env_readiness`, and the test-command patterns of `test_before_stop`; `scripts/alongkit/hooks/deletion.py`, `headswitch.py`, `shellparse.py` and `shellwrite.py` are deleted. Irreversible commands are bounded by the runtime's permissions and the container. Removed gate ids left in a config are ignored with `[WARN: removed-gate]` from `along doctor`; their open denials settle as `gate-removed`.
  - Changed: `commit_issue_binding`, `commit_no_conflict_markers` and `commit_no_ai_coauthor` run only in the git hooks and CI (`along doctor` warns with `[WARN: git-hooks]` when the hooks are missing). Entity deletion is refused at pre-commit and in CI by key continuity (`gitgates.check_entity_deletions`); file-tool deletes are still held at runtime. The Codex `apply_patch` envelope is still parsed.
  - Changed: `test_before_stop` reads the run records: a run counts when it started after the last edit and covers the policy, or is `targeted` (a target, `-k` or `--unit`); its result does not matter. Runs now record `started`, `--doc` runs record mode `doc` and targeted runs mode `targeted` (neither stands for a run of the tree in commit, wrap or bump reuse). `along test`, `.along/scripts/test.py`, scaffolded test hooks, commit and wrap record runs, so a run started from a script or wrapper counts; a raw `pytest` / `npm test` no longer counts, also in repositories without a lifecycle hook. The raw-runner notice is gone.
- **`along session create` no longer accepts `-s` for `--summary`** (`debt--session-create-flag-standardization`): `-s` now means `--status` in every `along session` command. Use `--summary`; an old `-s "text"` call fails with "unrecognized arguments" instead of being reinterpreted. `-m` (`--milestone` on create, `--summary` on wrap) is unchanged.
- **Python 3.11 is now the minimum** (`task--require-python-311`): `requires-python = ">=3.11"` in `pyproject.toml` and the PEP 723 headers, `along doctor` fails below 3.11, CI drops the 3.10 leg, and `tomllib` is imported without a fallback. Python 3.10 reached end of life in October 2026.
- **Unified repository config `.along/config.yaml` & shared migration engine** (`debt--unified-repo-config-yaml`):
  - Extracted shared YAML parsing, caching, Compose secret guard (including `telemetry.openobserve.auth` and `*.headers.Authorization`), `.env` secret extraction, atomic round-trip editing, git-ignore verification, and transactional multi-source migration into `scripts/alongkit/yamlcfg.py` serving both `hostconfig.py` and the new `scripts/alongkit/repoconfig.py`.
  - Added `config/along-repo-config.schema.json` and `config/along-repo-config.example.yaml`; switched all 16 repo config readers/writers (`attribution`, `budget`, `entities/decisions`, `hooks/config`, `profiles`, `verify`, `repo`, `along_version_bump`, `commands/doctor`, `diagnostics`, `telegram`, `service_config`, `commands/config`, `orchestration_profiles`, `telemetry/otlp`, `webdev/config`) onto `repoconfig.load_repo_config` / `edit_repo_config`.
  - Added explicit non-silent migration via `along config migrate --scope repo|all [--dry-run]`, `along doctor --fix`, and `migrate_protocol.py` (no in-repo backup copy; git history is the backup; literal secrets move to git-ignored `.along/.env`; forbidden host-only keys, `write_roots`, and `profile: autonomous` are stripped with warnings). Unmigrated legacy files remain read in memory with a deprecation warning.
  - Dropped reading repository root `<repo>/.env` in `envcfg.load_dotenv_vars` (precedence: process env > `extra_dirs` `.env` > `.along/.env` > `~/.along/.env`); `along doctor` warns on `${VAR}` refs present only in root `.env` and fails when `.along/.env` is tracked or unignored.
  - `along init` seeds `.along/config.yaml` from the example template at non-nested roots when no legacy config exists and ensures `.along/.env` is git-ignored.
- **Unified host config `~/.along/config.yaml` (breaking)**:
  - Consolidated `~/.along/config.json` and `~/.along/service.yaml` into one host YAML file `~/.along/config.yaml` (`config/along-host-config.example.yaml`, validated against `config/along-host-config.schema.json`), with secrets strictly in `~/.along/.env` referenced via `${env:NAME}` (literal secrets in YAML are refused).
  - Removed `~/.along/service.yaml|yml|json` discovery (`ALONG_SERVICE_CONFIG` / `--config` remain as `host-override` rank 2, superseding `host-service`; flat daemon overrides still load with a deprecation warning).
  - Automatic lazy migration (and `along config migrate`) converts existing `~/.along/config.json` once, moving literal secrets to `~/.along/.env` and backing up original bytes under `~/.along/.migration-backup/<UTC>/config.json`.
  - Daemon `service_config` no longer reads `feedback.transports.telegram.chat_id` into `chat_ids` (configure `service.telegram.allowed_chats` explicitly); `along-feedback config init` no longer overwrites an existing config file.
- **Explicit LLM runtime configuration (no silent `claude-code` / `opencode` fallback)**: `service_config.DEFAULT_RUNTIME` is now `None`, implicit profiles (`direct`, `team-native`) and built-in pipelines (`webdev-verify`, `team-loop`) inherit the resolved default instead of falling back to `claude-code`, and `tests/webdev/dashboard-visual-smoke/pipeline.yaml` uses `${env:ALONG_PIPELINE_RUNTIME:-}`. Real LLM runs (`CrossRuntimeOrchestrator`, `PipelineOrchestrator` agent stages, `RunnerDaemon` / `POST /api/runs` HTTP `422`, `along run <adapter>`) fail fast before creating claims or worktrees when `runtime` is unset or its binary is missing. Read-only Dashboard/KB/git commands and `run:`-only shell pipelines continue working without a runtime.
  - **Migration**: run `along config set --scope host --runtime claude-code` (or set `--scope repo` per project) to restore the previous default.
- **Repo-over-host operational precedence & `along config` CLI**: Unified operational resolution (`runtime`, `model`, `effort`, `roles.<role>.*`) with low-to-high precedence: `~/.along/config.yaml` (`host-config`) < explicit `--config` / `ALONG_SERVICE_CONFIG` (`host-override`) < repo `along.*` / `.along/config.*` < host `repos.<repo_key>` (`host-repo`) < `ALONG_PIPELINE_{RUNTIME,MODEL,EFFORT}` < CLI/UI/API overrides. Security keys (`REPO_FORBIDDEN_SECURITY_KEYS`) remain strictly host-only. Added `along config [show|set|unset|migrate]` and `along doctor` host config / Execution runtime diagnostics.

### Fixes
- **An agent refreshes a lagging installed copy itself** (`debt--agent-refreshes-lagging-copy`): in the Along source repository every committed engine change stopped `along start`, `along wrap`, `along issue done` and `along version-bump` in all sessions until the user ran the refresh. When the copy lags behind committed code and `scripts/` holds no uncommitted changes, the message now tells the agent to run `along -C <source> update --global` itself, repeat what was refused and tell the user (`enginefit.AGENT`). With uncommitted engine changes the refresh stays with the user, as do the stops for a repository newer than the engine and for a tree engine on its own repository. No refusal is removed.
- **The test suite does not depend on the machine, and runs on Linux with one command** (`debt--linux-test-run-gaps`): `testenv.start_run` removes the host's `ALONG_ENGINE_DIR`, `ALONG_HOOK_SCRIPT` and `ALONG_CONTAINER` (set by the container image; 17 tests failed with them) and puts a do-nothing stand-in for `uvx` first on `PATH`, so tests that run `along doctor` no longer need an installed uv, the network or a fast answer from it. Added `docker/run-tests.sh`: the full suite in a throwaway Linux container from a read-only mount of the checkout, with the test dependencies of CI.
- **A migration stays inside its own state** (`bug--migration-walks-worktrees`): the version chain walked the whole `.along/` and globbed `<repo>/**/AGENTS.md`, so it read and could rewrite files of a worktree under `.along/worktrees/`, of a nested repository and of packages in `node_modules`, and it ended with a traceback on a path over the Windows length limit. Steps now get their files from `migration.state_files` / `migration.context_files`, which keep out of machine-local state folders, package folders and any folder with its own `.git`; a file that cannot be opened is reported as skipped. A legacy `.agents/` re-runs the chain only while it holds Along entities, so a repository whose `.agents/` belongs to another tool is no longer migrated from scratch on every `along update`.

## v4.9.5 - 2026-12-04

- feat: Add minimal workspace root hygiene guards in hermetic tests, doctor, and wrap (refs #workspace-root-hygiene-guards)
- chore: Remove 61 leftover root temp dirs and move dashboard webdev example from examples/ to tests/fixtures/webdev/ (refs #cleanup-root-temp-and-examples)
- fix: Fix along webdev Windows runtime bootstrap, session validation, checklist/NL compilation, orphan blackboard, and add Along Dashboard browser test example (refs #webdev-windows-fixes)
- fix: Make ensure_project_env test hermetic against xdist worker sys.argv (refs #xdist-bootstrap-project-env)
- fix: Normalize dsh.CMD casing and isolate PATH in test_deepseek_binary_resolution (refs #windows-dsh-cmd-case-test)
- feat: Implement issue-bound draft plans and nested subproject plan approval (refs #issue-bound-draft-plans)

## v4.9.4 - 2026-11-29

- fix: validate wrap typography pre-flight, scope wrap/closeout deliverables and projections, and fix Antigravity hook schema (refs #wrap-commit-and-antigravity-hooks)
- refactor: Decoupled CURRENT_PROTOCOL_VERSION from CURRENT_VERSION across version.py, pyproject.toml, along_version_bump.py, doctor diagnostics, and release tests (refs #decouple-protocol-and-toolchain-versioning)

## v4.9.3 - 2026-11-25

- fix(changelog): prioritize primary commit types in deduplicator and rebuild CHANGELOG.md (refs #changelog-deduplicator-priority-and-rebuild)
- docs: reconcile count claims, phase/rubric parity, snippet unit, along start approval, and provenance drift (refs #count-claim-and-plan-approval-drift)
- debt(tests): harden structural and AST assertions in test_docs and test_skills_and_scripts (refs #docs-and-skills-test-hardening)
- feat(runner): wire DeepSeek cache telemetry into wrap/doctor, enforce timeout safety net, and document proxy caching (refs #deepseek-telemetry-and-timeout)
- feat(cursor): add .cursor/rules/along.mdc scaffolding, installer/MCP/skills support, beforeSubmitPrompt hook, and runtime alignment (refs #cursor-agent-and-rules-integration)
- fix(gates): scan .along/*.md in traceability, fail on missing badges, and badge commit-time gates (refs #traceability-blind-to-protocol-md-and-unbadged-gates)
- fix(hooks): enforce commit gates on chained and git -C commits (refs #commit-gates-skip-chained-and-dash-c-commits)
- fix(hooks): cover full runtime gate union in manifest matchers, adapters, and doctor (refs #antigravity-manifest-matcher-unenforceable-invariants)
- fix: OpenCode 2.3.2 lifecycle hooks, runner CLI, doctor, and AC gaps (refs #opencode-runtime-integration-defects)
- chore: Sync .gitattributes after along update (refs #decouple-protocol-and-toolchain-versioning)

## v4.9.2 - 2026-11-24

- chore: Commit versioning decoupling and pending issue files (refs #decouple-protocol-and-toolchain-versioning)
- fix: Fix DSH tool-name map, global configPath/is_global, ASK capability, and DSH skills updater support (refs #dsh-tool-name-map-and-ask-capability)
- docs: Deduplicate commit entries in CHANGELOG and release engine (refs #changelog-deduplication)
- docs: Reconcile protocol counts, VISION version, and extras across documentation (refs #reconcile-protocol-counts-and-extras)
- feat(runner): support positional prompt delivery and token cache ratio observability for deepseek runner (refs #opencode-deepseek-cache-configuration-audit)
- debt(tests): deduplicate version bump tests and harden contract assertions across suite (refs #test-suite-paper-compliance-cleanup)
- fix(opencode): isolate node plugin contract test in tempdir to ensure test hermeticity (refs #opencode-plugin-test-hermeticity)
- feat: implement umbrella session hierarchy, smart dirty tree start handling, and submodule protocol auto-commit (refs #session-hierarchy-and-submodule-automation)
- fix: Fix engine wrap atomicity, gate reference integrity, and multi-subproject session friction across lifecycle, gates, and repo engines (refs #engine-atomicity-and-gate-resilience)
- feat(harness): create local LLM runtime harness epic and child work packages (refs #local-llm-runtime-harness)
- feat: Implement self-contained offline NL-to-WebDev step compiler and runner (refs #webdev-local-llm-engine)
- feat: Implement DeepSeek Harness headless runner and orchestration adapter (refs #deepseek-runtime-adapter)
- feat: add DeepSeek Harness adapter, installer target, and cordis bridge (refs #deepseek-harness-bridge)
- fix(webdev): prevent dual browser windows, handle SIGINT cleanly, and support CMD step shortcuts (refs #webdev-session-ux-improvements)

## v4.9.1 - 2026-11-21

- fix(webdev): session browser creation, thread affinity, and doctor checks (refs #webdev-session-create-browser-helper)
- fix(opencode): guard undefined output in shell hooks and align runner CLI contract (refs #opencode-shell-env-runner-fix)
- feat(webdev): browser engine, semantic locators, redaction, in-page probes, and diagnostics capture (refs #along-webdev-runner)
- feat(kb-sync): doc provenance drift CLI and commit-time verification gate (refs #provenance-drift-gate)
- feat: Preventive Git auto-merge protection, update propagation and stage-aware conflict resolution (refs #git-automerge-protection-and-semantic-merge)
- fix(gates): count untraced changes at Stop with one rule (refs #stop-gate-empty-writes-fallback)
- fix(ci): normalize line endings in opencode hooks and configure gitattributes text defaults (refs #windows-ci-line-endings)

## v4.9.0 - 2026-11-14

- fix(gates): resolve Stop gate false positives and add trace-backed denials (refs #stop-gate-false-positives)
- feat: implement named orchestration profiles, OpenObserve OTLP telemetry sink, and orchestrator tracing (refs #openobserve-telemetry-sink)
- feat: Implement issue-scoped verify policy with plan-approval snapshots and coverage-aware test reuse (refs #issue-test-scoping-policy)
- docs(issues): file provenance drift gate issue with approved plan (refs #provenance-drift-gate)
- docs(issues): file DITA topic paragraph and stale provenance hash review (refs #dita-topics-and-drift)
- docs(kb): align kb-search docs with engine; add authoring and progressive-disclosure sections (refs #kb-search-docs-accuracy)
- docs(comparisons): align LLM-Wiki stance and kb-search latency claim with measured behavior (refs #system-comparisons)
- feat(feedback): implement GitHub PR transport with gh CLI and web fallback (refs #feedback-github-pr-transport)
- refactor: Point budget.py comment at .along/PROTOCOL.md (leftover from bug--protocol-leaks-into-docs) (refs #stale-protocol-path-comment)
- fix(opencode): v2 plugin definition, complete lifecycle coverage and argument normalization (refs #opencode-runtime-v2-hardening)
- feat: opencode runtime hooks integration and multi-subproject issue discovery (refs #opencode-runtime-integration)
- chore(docs): sync index projections after v4.8.1 release (refs #bump-minor-version-and-reconcile-protocol-references)

## v4.8.1 - 2026-11-11

- fix(ci): hermetic sys.path in test_cli_chdir for uv no-project (refs #ci-test-matrix-workflow)
- feat(drafts): first-class untracked issue drafts with promotion and doctor hygiene (refs #issue-drafts-lifecycle)
- feat(hooks): emit early PreToolUse notice for raw test runners when lifecycle hook exists (refs #early-raw-runner-warning)
- feat(lint): validate existence of specified paths and return code 2 on missing files (refs #lint-arbitrary-paths)
- feat(planscope): approved plan grants Files to change as write scope (refs #plan-grants-write-scope)
- feat(worktree): harden lifecycle with wrap guards, teardown, and doctor audits (refs #worktree-lifecycle-hardening)
- feat(subproject): support top-down children binding and cross-context authorization (refs #top-down-umbrella-subproject-binding)
- fix(lifecycle): do not blame dirty files claimed by in-progress issues on wrapped issues (refs #start-dirty-check-misattribution)
- fix(subproject): map issue folder files to issue key in subproject boundary (refs #subproject-boundary-issue-folder-files)
- fix(gates): resolve retried denials and ack across issues (refs #gates-ack-cross-issue-denials)
- docs: finalize knowledge base index and llms-full synchronization (refs #release-v4-8-0)

## v4.8.0 - 2026-11-10

- chore: synchronize dependency registry, milestones, and issue tracking (refs #release-v4-8-0)
- feat(dashboard): integrate @actdim/ui-core runtime dependencies, tokens and component tests (refs #integrate-actdim-ui-core-runtime)
- refactor(errors): centralize domain exceptions hierarchy and error boundary (refs #domain-exceptions-and-error-flow)
- perf(test): add integration test registry and parallel xdist execution support (refs #optimize-test-suite-execution-time)
- fix(test): harden hermetic suite against windows git stat-cache flips (refs #hermetic-suite-flaky-git-cache)
- fix(hooks): resolve cli_safety false positives and detection gaps (refs #simplify-cli-safety-gate-and-predicates)
- refactor(cli): move _handle_chdir_options into dependency-free cliargs module (refs #refactor-cli-chdir-common)
- feat(test): add pytest runner support and fine-grained test runner filtering (refs #pytest-support-and-test-runner-filtering)
- fix(worktree): handle POSIX and root-relative paths in inspect_git_dir on Windows under Python 3.13 (refs #ci-worktree-python313-posix-path)

## v4.7.0 - 2026-11-06

- fix(lifecycle): prevent UnboundLocalError when updating already-done issue in wrap (refs #verify-worktree-env-readiness-hardening)
- fix(lifecycle): make --phase imply --keep-open and support flexible phase formats (refs #partial-session-wrap) (refs #verify-worktree-env-readiness-hardening)
- fix(cli): support global -C and --chdir options in alongkit.cli entrypoint (refs #cli-global-chdir)
- feat(gates): support subagent attribution for gate denials and unresolved reporting (refs #gate-denials-subagent-attribution)
- feat(gates): support unstaged linting and subproject protocol version skew doctor audit (refs #lint-worktree-and-doctor-subprojects)
- feat(entities): implement cross-repo and submodule entity references with path qualifiers (refs #cross-repo-entity-references)
- feat(lifecycle): implement batch plan approval and status: draft rejection (refs #plan-approve-batch)
- fix(gates): narrow entity-deletion-protection to canonical entity paths and plan.md (refs #entity-deletion-protection-path-scope)
- fix(hooks): prevent worktree-env-readiness false positives on submodules and allow recovery commands (refs #worktree-env-readiness-submodules)

## v4.6.1 - 2026-11-05

- fix: Relocate agent protocol to .along/PROTOCOL.md and exclude from public docs (refs #protocol-leaks-into-docs)
- fix(ci): fix executable permissions in docker test harness and update node to 24 (refs #autonomous-container-build-and-firewall)

## v4.6.0 - 2026-11-01

- docs(entities): register autonomous execution, team worktree, and diagnostics roadmap issues
- docs(dashboard-ui): sync topic index date header
- feat(gates): test-inert path classification, ignore_paths, and pre-existing failure baseline (refs #test-gate-scope)
- fix(autonomous): packaging cleanup, unified telegram helper, and env/brief hardening (refs #autonomous-mvp-minor-defects)
- fix(env): autonomous container build and fail-closed firewall (refs #autonomous-container-build-and-firewall)
- fix(runner): ground runtime adapters in verified CLI contracts and harden supervisor (refs #runtime-adapters-invented-cli-contracts)
- fix(daemon): classify telegram poll errors, jitter backoff and bound 409 conflict window (refs #telegram-poll-error-classification)
- chore(along): update dashboard-ui docs index projection
- fix(hooks): close autonomous gate residual holes and escalation overrides (refs #autonomous-gate-residual-holes)
- docs: record Telegram bot ownership and update transport design (refs #agent-execution-gate-telegram)

## v4.5.4 - 2026-10-28

- fix(daemon): keep worktree branches, persist the Telegram offset, verify PID identity, run tasks off the poll loop (refs #runner-daemon-lifecycle-safety)
- fix(orchestrator): fail closed on missing or invalid reviews; exclusive claims; read-only dry run; safe handoff ids (refs #orchestrator-review-fail-open)

## v4.5.3 - 2026-10-23

- fix(docs): declare text language on the isolation diagram fence (CI code-fence-language gate) (refs #ci-fence-language-missing)
- fix(hooks): ExitPlanMode capture reads the plan from tool_response.plan or the plan file, not only tool_input.plan (refs #exit-plan-text-not-captured)
- fix(wrap): auto-commit and uncommitted-work warning include the moved issue folder and the ticket's old path (refs #wrap-misses-moved-issue-folder)
- feat(plans): issue plans live with the ticket and can be approved ahead of along start; plan_status approved is set only by the CLI (approval log, gate guard, Stop check); along plan revise/rework; orchestrator runs an approved plan instead of its architect (refs #pre-approved-plans)
- fix(gates): plan gate accepts only CLI-written approval; restore session ownership check (refs #plan-approval-self-approval-bypass)
- feat(daemon): implement VPS runner daemon and Telegram ingress loop (refs #vps-runner-daemon)
- feat(orchestration): implement cross-runtime supervisor orchestrator for tiered multi-agent loops (refs #cross-runtime-supervisor-orchestrator)
- feat(runtime): implement multi-runtime adapters for Claude Code, Codex, OpenCode, and generic CLI (refs #agent-runtime-adapters-claude-codex-opencode)
- feat(gates): implement autonomous gate profile and deterministic decision engine (refs #autonomous-gate-profile)
- feat(handoff): implement cross-runtime handoff entities, run records, claims, and along brief (refs #cross-runtime-handoff-entities)
- feat(docker): implement along env isolated Docker environment CLI and assets (refs #isolated-environment-docker)
- refactor(core): define along core and modular extras architecture (refs #along-core-extras-split)
- docs(spike): assess headless agent runtimes on Linux and update downstream architecture (refs #headless-runtimes-on-linux)

## v4.5.2 - 2026-10-23

- feat: Gate denials are ledger events settled by retry, approval or user-verified ack; Stop gate unresolved_gate_denial; along gates denials/ack; closeout, wrap and issue done refuse unsettled denials (--force-reason under bypass rules); ADR-2026-10-23--gate-denials-are-ledger-events (refs #anti-silent-fallback-gate)
- chore: Supersede automated-ui-screenshots with along-webdev-runner, add along-report-engine and along-storage-providers issues, refresh milestone progress (refs #along-webdev-runner)
- feat(ste): implement Controlled Natural Language specification engine and issue scaffold (refs #ste-cnl-specification-engine)
- docs: reconcile v4.5.1 release history, milestone, and Step 16 migration scope

## v4.5.1 - 2026-10-21

- chore: setup v4.5.1 hotfix milestone and carry over v4.5.2
- fix: Quote description string in along-issue-sync frontmatter to fix YAML parsing in Antigravity (refs #along-issue-sync-frontmatter-quotes)
- refactor: Slim the entity model: spike becomes an issue type, risk and checklist types retire (migration Step 16 converts RISKS/SPIKES/CHECKLISTS with backup and reference rewrite), session logs keep attributed paths as files: front matter without plan or file-table copies, session gc archives blackboards of closed issues, nested contexts get no empty VISION/GLOSSARY, ADR-2026-10-19--entity-model-slimmed (refs #entity-model-slimming)
- fix: Wrap and session close commit engine-refreshed files (docs/topic--along-protocol.md, AGENTS.md changed only inside managed blocks); migration Step 15 removes retired circuit-breaker and tool-classifier artifacts with backup (refs #wrap-misses-engine-writes)
- chore: Doc sweep for the AGENTS.md core + protocol reference split, kb-sync per-context slug fix, global reinstall, release v4.5.0 tagged and pushed (refs #release-v4-5-0)

## v4.5.0 - 2026-10-18

- fix(kb-sync): treat engine-written per-context slugs (dependencies, along-protocol) as standard so strict release gate does not flag them as cross-project collisions; repin reviewed source hashes; hermetic rule now points to the protocol reference (refs #release-v4-5-0)
- refactor: Slim AGENTS.md managed block to a 4.9 KB core (state locations, issue anchoring, gate list, judgment rules); full procedure moved to managed on-demand docs/topic--along-protocol.md rendered by along init/update; marker-based profile sections; update honours active profile (refs #agents-md-core-slimming)
- refactor: DECISIONS.md board as a sliding window of the newest active ADRs with compact superseded lines (refs #decisions-board-sliding-window)
- refactor: Gates judge results, not commands: remove tool-nature classifier, circuit breaker and fast_retrieval; plan gate checks file targets and end-of-turn git status; narrow destructive_command gate; content rules commit-time via along lint; audit target field and loop stats (refs #gate-simplification)
- docs: Plan autonomous multi-runtime MVP: epic, headless-runtimes spike, Docker-now gVisor-later ADR, gate and entity simplification debts, handoff entities, re-scoped daemon/Telegram/orchestrator issues (refs #autonomous-multi-runtime-mvp)
- refactor: Prune and limit migration backups in .along (refs #migration-backup-retention-and-cleanup)
- refactor: Decomposed along_exec.py (2128 to 394 lines) and alongkit/entities.py (2453 lines) into modular command and entity subsystems with full backward compatibility (refs #split-along-exec-and-entities)
- fix: Improve session-record-append-only gate for deletions, renames, and subproject consolidation (refs #session-record-gate-lifecycle-resilience)
- chore: sync dependency registry and dashboard KB projections (refs #migrate-to-actdim-ui-core)
- docs: Sync recent features documentation across CLI reference and lifecycle guides (refs #sync-recent-features-documentation)
- docs: Document Monorepo Workspaces vs Git Submodules in release cycles (refs #monorepo-submodule-release-workflow)

## v4.4.16 - 2026-10-16

- feat: Implement issue stub validation, lifecycle quality gates, and doctor audit (refs #issue-stub-validation-and-lifecycle-gates)
- debt(dashboard-ui): consolidate subproject context into root repository (refs #consolidate-dashboard-ui-subproject)
- feat: atomic wrap commit, clean start guard, and CLI black-box invariance (refs #atomic-wrap-commit-and-start-guard)

## v4.4.15 - 2026-10-16

- docs: sync kb index and register backlog feature anti-silent-fallback-gate (refs #anti-silent-fallback-gate)
- refactor(dashboard-ui): align with dynstruct and msgmesh conventions
- feat(lifecycle): implement wrap checklist verification, prune amnesty, and zombie stub detection (refs #kb-integrity-and-wrap-verification)
- debt(vision): decouple roadmap into strategic horizons and relax tests (refs #vision-roadmap-decoupling)

## v4.4.14 - 2026-10-14

- fix(ci): cross-os toolnature paths, code-fence tag and secret pragma (refs #ci-linux-toolnature-and-secrets)
- chore(dashboard-ui): sync dashboard dependencies and milestone projections (refs #bump-dashboard-deps)
- fix: along-dash-missing-dashboard (refs #along-dash-missing-dashboard)
- fix: session-scanner-prompts-dir-leak (refs #session-scanner-prompts-dir-leak)
- feat: bounded-prompt-footprint-gate (refs #bounded-prompt-footprint-gate)
- chore: dashboard-docs-kb-alignment (refs #dashboard-docs-kb-alignment)
- feat: doc-routing-compliance-gate (refs #doc-routing-compliance-gate)
- refactor: remove-static-dashboard-data-json-export (refs #remove-static-dashboard-data-json-export)

## v4.4.13 - 2026-10-14

- feat: gate-strictness-profiles (refs #gate-strictness-profiles)
- feat(session): structured blackboard state machine and deterministic patch merging (refs #structured-blackboard-state-machine)

## v4.4.12 - 2026-10-13

- feat(orchestrator): add cross-runtime supervisor orchestrator issue (refs #cross-runtime-supervisor-orchestrator)
- docs(wiki): ground topic-based documentation architecture (refs #ground-topic-based-docs)
- fix(security): consume destructive confirmation on PreToolUse and eliminate classifier false positives (refs #destructive-pre-tool-consumption-and-false-positives)
- fix(security): harden destructive authorization, doc-manual-lock, git -c allowlist, and env stripping (refs #destructive-authorization-and-lock-hardening)
- fix(core): restore external commands, implement plan confirmation flags, and harden classifiers (refs #post-audit-regressions-and-alignment)
- fix(core): resolve audit findings across gates, toolnature, bootstrap, and docs (refs #post-audit-core-hardening)
- docs(claims): benchmark kb-search, ground performance metrics, and neutralize tone (refs #unverified-performance-claims)
- docs(rules): document prohibition of ad-hoc shell code probing (refs #anti-pattern-shell-code-probing)
- docs(comparisons): document paradigm 7 comparing conversational history vs explicit state (refs #state-centric-execution-and-skill-state-comparison)
- docs(vision): refresh scope, roadmap, bounded non-goals, and provenance (refs #vision-md-refresh)
- refactor(cli): migrate along_exec to modular commands with argparse validation (refs #along-exec-argparse-migration)
- feat(dev): automated local dev environment setup and editable install (refs #dev-environment-setup-and-editable-install)
- feat(bootstrap): support inline -c invocation in ensure_deps (refs #bootstrap-resilience-and-subcommand-proxying)
- debt(protocol): cleanup plan approval wording, literal kb-search, and quiet test runner (refs #protocol-friction-cleanup)
- feat(context): implement progressive disclosure, catalog toc, and issue contracts (refs #progressive-disclosure-and-context-scaling)
- feat(kb-search): exclude archived issues and session logs by default (refs #kb-search-archive-scope-default)
- feat(hooks): classify tools by nature with versioned layered rules (refs #tool-nature-classification)
- feat(release): check CI status of released commit before version bump (refs #release-ci-precondition-check)
- feat(security): scrub secrets in hooks audit logs and isolate diagnostics (refs #secret-scrubbing-in-hooks-and-diagnostics)
- fix(worktree): refuse worktree creation on cross-OS mounted repositories (refs #worktree-cross-os-mount-guard)
- fix(entities): prevent entity file deletion and support multi-issue supersede (refs #uncommitted-issue-deleted-without-trace)
- fix(lifecycle): skip wrap test gate for docs and along-only changes (refs #wrap-docs-only-test-skip)

## v4.4.11 - 2026-10-12

- chore(sync): reconcile entity projections and knowledge base index (refs #wrap-docs-only-test-skip)
- fix(git): enable push.followTags in git setup and add doctor checks for unpushed release tags (refs #release-tags-not-pushed)
- fix(lifecycle): auto-generate history entry on wrap fallback and add along history append (refs #history-append-blocked-after-wrap)
- fix(install): purge default MCP auto-registration from installers (refs #mcp-installer-cleanup-serve-arg)
- chore(release): close out v4.4.10 release task and glossary terms (refs #release-v4-4-10)

## v4.4.10 - 2026-10-11

- fix(gates): cross-context entity refs, test policy, transactional wrap, path-based subproject boundary, plan approval check, quote-aware CLI safety, scoped stop hook, AGENTS.md budget split; gate tiers, recorded bypasses and gate stats (refs #field-report-fixes)
- feat(merge): test-gated code conflict resolution and pre-merge predictor (refs #test-gated-code-merge-pipeline)

## v4.4.9 - 2026-10-10

- refactor: constraints-superseded-adr-filtering (refs #constraints-superseded-adr-filtering)
- chore(along): projections after closing out bug--along-install-marker-ambiguous, bug--archive-drops-research-md, bug--breaker-trips-on-test-output, bug--ci-windows-closeout-short-paths, bug--cli-entity-sync-defects, bug--inquiry-readonly-commands-blocked, bug--lexical-path-root-resolution, bug--lifecycle-test-false-pass, bug--plan-gate-blocks-help, bug--runtime-plan-dir-containment, bug--subcommand-help-as-argument, bug--subproject-model-overdetection, bug--update-maintenance-friction, bug--wrapped-work-left-uncommitted, debt--canonical-windows-paths, debt--constraints-superseded-adr-filtering, feat--docs-semantic-conflict-resolution, feat--test-gate-cost-reduction (refs #along-install-marker-ambiguous) (refs #archive-drops-research-md) (refs #breaker-trips-on-test-output) (refs #ci-windows-closeout-short-paths) (refs #cli-entity-sync-defects) (refs #inquiry-readonly-commands-blocked) (refs #lexical-path-root-resolution) (refs #lifecycle-test-false-pass) (refs #plan-gate-blocks-help) (refs #runtime-plan-dir-containment) (refs #subcommand-help-as-argument) (refs #subproject-model-overdetection) (refs #update-maintenance-friction) (refs #wrapped-work-left-uncommitted) (refs #canonical-windows-paths) (refs #constraints-superseded-adr-filtering) (refs #docs-semantic-conflict-resolution) (refs #test-gate-cost-reduction)
- chore: changes shared by bug--breaker-trips-on-test-output, bug--lexical-path-root-resolution, bug--lifecycle-test-false-pass, bug--subproject-model-overdetection, bug--wrapped-work-left-uncommitted, debt--canonical-windows-paths, feat--test-gate-cost-reduction (refs #breaker-trips-on-test-output) (refs #lexical-path-root-resolution) (refs #lifecycle-test-false-pass) (refs #subproject-model-overdetection) (refs #wrapped-work-left-uncommitted) (refs #canonical-windows-paths) (refs #test-gate-cost-reduction)
- chore: changes shared by bug--lifecycle-test-false-pass, bug--runtime-plan-dir-containment, bug--subproject-model-overdetection, bug--wrapped-work-left-uncommitted, feat--test-gate-cost-reduction (refs #lifecycle-test-false-pass) (refs #runtime-plan-dir-containment) (refs #subproject-model-overdetection) (refs #wrapped-work-left-uncommitted) (refs #test-gate-cost-reduction)
- chore: changes shared by bug--cli-entity-sync-defects, bug--subproject-model-overdetection, bug--update-maintenance-friction, debt--canonical-windows-paths, debt--constraints-superseded-adr-filtering (refs #cli-entity-sync-defects) (refs #subproject-model-overdetection) (refs #update-maintenance-friction) (refs #canonical-windows-paths) (refs #constraints-superseded-adr-filtering)
- chore: changes shared by bug--ci-windows-closeout-short-paths, bug--wrapped-work-left-uncommitted, debt--canonical-windows-paths (refs #ci-windows-closeout-short-paths) (refs #wrapped-work-left-uncommitted) (refs #canonical-windows-paths)
- fix: archive-drops-research-md (refs #archive-drops-research-md)
- chore: changes shared by debt--canonical-windows-paths, feat--docs-semantic-conflict-resolution (refs #canonical-windows-paths) (refs #docs-semantic-conflict-resolution)
- fix: inquiry-readonly-commands-blocked (refs #inquiry-readonly-commands-blocked)
- feat: docs-semantic-conflict-resolution (refs #docs-semantic-conflict-resolution)
- fix: wrapped-work-left-uncommitted (refs #wrapped-work-left-uncommitted)
- fix: plan-gate-blocks-help (refs #plan-gate-blocks-help)
- feat(gates): reduce test gate cost via tree-hash reuse and scoped doc tests (refs #test-gate-cost-reduction)

## v4.4.8 - 2026-10-08

- docs(issues): track canonical path gate expansion and record session (refs #canonical-path-gate-expansion)
- fix: preserve lexical path form in root discovery and installation while maintaining semantic canonicalization (refs #lexical-path-root-resolution)
- debt: enforce canonical path resolution across repository engines and test fixtures (refs #canonical-windows-paths)
- fix(ci): resolve windows 8.3 short paths against canonical git top in closeout engine (refs #ci-windows-closeout-short-paths)
- docs(issues): file v4.5.0 fixes from the 2026-10-07 closeout: archive-drops-research-md, wrapped-work-left-uncommitted, history-append-blocked-after-wrap, uncommitted-issue-deleted-without-trace, plan-gate-blocks-help, inquiry-readonly-commands-blocked, release-ci-precondition-check, protocol-friction-cleanup; test-gate-cost-reduction gains REQ-6 (version-only changes keep a green run) and moves to v4.5.0 (refs #file-v4-5-fixes-update)
- chore(release): wrap release-v4-4-7 closeout: session log, task moved to done, board (refs #release-v4-4-7)

## v4.4.7 - 2026-10-07

- docs(issues): file feat--test-gate-cost-reduction (Stop gate reuses green runs by tree hash, scoped doc tests under count_docs, suite speed); refine feat--tool-class-model, feat--tool-nature-classification, feat--agent-run-protocol-and-observability (refs #test-gate-cost-reduction)
- fix: land the 2026-10-06/07 session batch: stop gates no longer deadlock on the breaker and the breaker ignores test output; install marker disambiguated; CLI entity sync defects; lifecycle test false pass (executed test count, doc edits via count_docs); runtime plan dir containment; subcommand --help no longer taken as an argument; subproject boundary is a nested git or explicit init (ADR-2026-10-06); update maintenance commands pass the plan gate; Along installation is state, not AGENTS.md (ADR-2026-10-07); session logs, done issues and projections; orphan blackboards archived into session logs (refs #stop-gates-breaker-deadlock #breaker-trips-on-test-output #along-install-marker-ambiguous #cli-entity-sync-defects #lifecycle-test-false-pass #runtime-plan-dir-containment #subcommand-help-as-argument #subproject-model-overdetection #update-maintenance-friction) (refs #release-v4-4-7)
- feat(session): close parallel sessions in one step: session event ledger per issue (attribution of edits, test runs, plans, approvals; telemetry projection per ADR-2026-10-05--session-event-ledger-feeds-telemetry); test runs reused by working-tree hash; readiness via along session list; closeout approval (along plan approve --closeout); along session close (tests once, wrap, commits by attribution, push once, resumable); along issue reopen; doctor reports stale bindings and unbound work (refs #parallel-session-closeout)
- fix(session): session record captured and never lost: approved plan recorded in plan.md (ExitPlanMode tool_input.plan, plan approve --plan-file, scaffold refused, revisions kept); direct-mode execution trace from hooks and Along commands (edits, test results, gate denials, approvals, phase and step changes, bounded); one archive path for wrap, scratch purge and issue done, purge after the transaction commit; wrap-before-stop per completed issue; append-only Blackboard Record gate (git, ci, along commit); doctor reports orphan blackboards (refs #session-records-not-captured)
- fix(hooks): narrow the commit gate after wrap to completion tokens: along wrap leaves a token to the session whose plan for the slug was approved; along commit -i <slug> passes the plan gate only on that token and consumes it; held commits say why; an unbound session no longer inherits an orphan blackboard's approval (b7d1379 blanket allow removed) (refs #commit-blocked-after-wrap)
- fix(ci): resolve windows 8.3 short paths against git canonical top in gates and predicates (refs #ci-windows-short-paths)
- docs(issues): spec feat--tool-nature-classification: one rule model for shell and agent tools, three levels of nature, ask-and-record flow, versioned layers (built-in, rule packs, Along-managed user pack, repository), trusted fail-closed classifier plugins, phased plan (refs #tool-nature-classification)

## v4.4.6 - 2026-10-05

- chore(issues): file bug--subcommand-help-as-argument (decision create --help made an ADR named --help) (refs #subcommand-help-as-argument)
- chore(issues): file feat--tool-nature-classification (ask the nature of unknown tools, layered config, act by class) and bug--stop-gates-breaker-deadlock (refs #tool-nature-classification)
- fix(hooks): plan gate lets read-only git through: pure-read subcommands (ls-remote, for-each-ref, show-ref, cat-file, rev-list, blame, ...) and listing forms of tag/remote/stash/config/reflog/worktree/notes; git words keep their case so -C passes and -c stays held; file bug--release-tags-not-pushed; includes parallel-session issue notes (commit-blocked-after-wrap reopened, parallel-session-closeout) (refs #plan-gate-blocks-readonly-git)
- fix(hooks): along commit passes the plan gate as a completion command, so the checklist can commit after wrap unbinds the session (--fix-typography and raw git commit stay held) (refs #commit-blocked-after-wrap)
- chore(update): run along update in the dev repository (merge drivers registered, dashboard-ui migration state 4.4.5); file bug--session-records-not-captured (refs #along-update-dev-repo)
- fix(gates): keep per-machine .along/diagnostics/ out of git: untracked-exports rejects staging it at any depth, migration Step 14 untracks it (also on up-to-date repositories), along doctor reports leftovers (refs #diagnostics-files-stay-tracked)
- fix(hooks): activate only on an Along context (no bare AGENTS.md) or a declared root, never create .along/ for diagnostics, awk and verification commands pass the plan gate, edits counted on PostToolUse, unbound sessions fail open unless enforce_unbound (refs #hook-activation-and-gate-deadlock)
- fix(bootstrap): clear the re-exec guard once deps import so child engines bootstrap themselves; test hook runs in the uv project environment, dashboard tests skip without the stack (refs #bootstrap-guard-leaks-to-children)
- fix(entities): resolve downward references to nested .along contexts, gates block only problems absent at HEAD, migration stops inventing milestones (doctor --entities --fix), unconfigured test hook warns instead of passing, wrap empty-file audit scoped to truncations and session edits; untrack per-machine diagnostics (refs #entity-refs-ignore-nested-contexts)
- fix(hooks): anchor hook root on CLAUDE_PROJECT_DIR instead of shell cwd; read-only classifier accepts filters, sed/find reads, loops and command substitution (refs #readonly-classifier-pipelines) (refs #containment-root-from-shell-cwd)

## v4.4.5 - 2026-10-05

- fix(hooks): forward-slash global hook paths on Windows, fail open on missing deps, cached ~/.along/venv runtime (refs #cached-runtime-venv) (refs #windows-hook-fail-open)
## v4.4.4 - 2026-10-04

- fix(init): restore root VISION.md reconcile, FULL/REF blocks and hand-written AGENTS.md adoption via deterministic along init; migration Step 13; wrap and kb-sync onboarding checks (refs #init-onboarding-regressions)
- fix(ci): fix gates argparse on python <= 3.12 and windows short path traversal (refs #ci-matrix-gate-session-fixes) (refs #init-onboarding-regressions)

## v4.4.3 - 2026-10-03

- feat(gates): agent session bindings, scoped traces, Claude hook nested schema, and gate hardening [bug--session-state-cross-session-leak]

## v4.4.2 - 2026-10-01

- feat(gates): merge drivers, git-level and repo-state gates, containment, distillation, entity integrity, rule pack integrity (refs #rule-packs-local-extensions)
- chore(milestones): carry open v4.4.0 scope to new v4.5.0 and shift v4.5-v4.7 roadmap to v4.6-v4.8 (refs #roadmap-shift-after-v440-release)

## v4.4.1 - 2026-09-29

- chore(entities): add milestone target_issues sync requirement and log global update session (refs #entity-reference-integrity-gate)

## v4.4.0 - 2026-09-29

- chore(entities): reconcile entity references, schema priority, and Antigravity post-tool hook
- feat: suppress AI co-author attribution in agent runtimes and add commit gate (refs #suppress-ai-coauthor-attribution)

## v4.3.0 - 2026-09-29

- fix: resolve v4.3.0 review issues, CI matrix workflow, and Cowork support (refs #ci-test-matrix-workflow)
- feat: implement Antigravity runtime runner and bump v4.2.1 (refs #agent-runtime-runner-antigravity)

## v4.2.1 - 2026-09-27

- No commits recorded since the previous release tag.

## v4.2.0 - 2026-09-27

- chore(sync): synchronize projections, documentation and milestone progress [docs--state-centric-execution-and-skill-state-comparison]
- feat(governance): add doc taxonomy write policy, milestone collision gate, and cli safety [feat--doc-taxonomy-and-write-policy]
- feat(dep-scan): add subproject-scoped dependencies and internal monorepo dag [feat--subproject-scoped-dependencies]
- feat(telemetry): implement agent run protocol core specification and otlp engine [feat--agent-run-protocol-core]

## v4.1.0 - 2026-09-23

- feat(skills): add along-graph-impact and along-graph-arch user skills with lifecycle enforcement (refs #code-review-graph-user-skills)
- feat(kb): add deterministic fast-retrieval gate and harden kb-search skill (refs #kb-search-deterministic-gate-and-skill-hardening)
- refactor(dashboard): relocate dashboard ui architecture to standalone package (refs #relocate-dashboard-ui-frontend-architecture-to-package)

## v4.0.2 - 2026-09-23

- docs(readme): enhance dual-tier memory architecture and zero-vector retrieval (refs #readme-wiki-unified-search)

## v4.0.1 - 2026-09-23

- fix(ci): install uv and use uv run for dashboard export in pages workflow (refs #pages-workflow-uv-dependencies)

## v4.0.0 - 2026-09-22

- docs(cli): document entity lifecycle and milestone synchronization (refs #entity-lifecycle-cli-documentation)
- feat(dashboard): add architecture graph and automated GitHub Pages deployment (refs #dashboard-architecture-graph-and-pages-publish)

## v3.9.5 - 2026-09-22

- chore(entities): synchronize session logs, milestones, and backlog partition [feat--issues-board-backlog-partition]
- refactor(dashboard-ui): NSwag type safety, DOMPurify XSS, and security hardening [debt--dashboard-ui-type-safety-and-security]
- refactor(scripts): Python monolithic functions refactoring and cleanup [debt--python-monolithic-functions-and-boilerplate]
- docs(cli): documentation traceability and CLI reference reconciliation [docs--cli-and-documentation-traceability-reconciliation]
- feat(installer): cross-platform one-liner installer and CLI resolution [feat--oneliner-installer]
- refactor: Python CLI error handling hardening, BOM normalization, and IO standardization (refs #python-error-handling-and-io-consistency)

## v3.9.4 - 2026-09-21

- fix(hooks): omit quotes on windows hook commands (refs #windows-hook-command-quote-escaping)

## v3.9.3 - 2026-09-21

- fix: update engine deadlock, recursive hook purge, and CLI launcher shims (refs #update-engine-deadlock-and-cli-hardening)

## v3.9.2 - 2026-09-21

- fix: preserve agent runtime dirs on hook purge and sync doc versions (refs #preserve-runtime-dirs-and-doc-version-sync)

## v3.9.1 - 2026-09-21

- fix: harden runtime hooks dispatch and monorepo sync (refs #update-hooks-and-monorepo-sync-hardening)

## v3.9.0 - 2026-09-21

- feat: decouple repository updates from global skill installation (refs #updater-explicit-global-sync)

## v3.8.0 - 2026-09-20

- fix: fix CLI wrap flag collision and add dev script UV bootstrap (refs #cli-flag-collision-and-bootstrap)

## v3.7.0 - 2026-09-18

- feat: entity lifecycle orchestration, issue update, and milestone sync (refs #entity-lifecycle-cli-orchestration)

## v3.6.0 - 2026-09-16

- feat(hooks): Cursor and OpenCode runtime hook adapters, GenericCliAdapter, and along run proxy [feat--runtime-hooks-cursor-opencode]

## v3.5.0 - 2026-09-15

- feat(graph): add along-graph-sync engine, auto-ignore, and lifecycle hooks [feat--graph-build-lifecycle-integration]
- docs(actdim-along-full-branding): close issue, move to done

## v3.4.0 - 2026-09-15 (unreleased - consolidated into v3.5.0)

- feat(graph): code intelligence AST graph synchronization engine and lifecycle integration (refs #graph-build-lifecycle-integration)
- feat(resilience): systemic anomaly circuit breaker and zero-retry execution halts (refs #systemic-anomaly-circuit-breaker)
- docs(actdim-along-full-branding): adopt canonical ActDim Along branding across protocol entry points

## v3.3.0 - 2026-09-15

- No commits recorded since the previous release tag.

## v3.2.0 - 2026-09-14

- feat(runtime): worktree workspace isolation, runtime hooks, and automated lifecycle gates (refs #runtime-worktree-isolation)

## v3.1.0 - 2026-09-13

- feat: implement declarative gate engine and protocol traceability matrix [feat--declarative-gates-and-protocol-traceability]
- docs: record runtime hook rationale and reject monkey patching (refs #runtime-enforcement-of-prose-rules)

## v3.0.1 - 2026-09-10

- fix(updater): resolve sync_constraints path, along_update help flag, and AGENTS.md spacing (refs #updater-regressions-and-sync-constraints)
- fix: resolve MkDocs root 404 and sync home with README v3.0.0 (refs #mkdocs-root-index-404-and-version-drift)

## v3.0.0 - 2026-09-10

- chore(entities): reconcile v3.0 milestone, register v3.1 modular decisions and clean session log

## v2.6.1 - 2026-09-10

- fix(risks): resolve antigravity git index truncation following upstream v1.3.0 fix (refs #antigravity-extension-git-index-truncation)

## v2.6.0 - 2026-09-10

- No commits recorded since the previous release tag.

## v2.5.0 - 2026-09-10

- feat: implement executable along wrap CLI engine (refs #executable-along-wrap-engine)

## v2.4.0 - 2026-09-10

- refactor: prune AGENTS.md context budget and reconcile v3 DoD (refs #agents-md-context-budget-pruning)

## v2.3.0 - 2026-09-09

- fix(release): resolve broken relative links in session log and sync along-init skill on version bump (refs #runtime-enforcement-of-prose-rules)
- chore(milestone): move circuit breaker to milestone 4.0 and bind dependency on runtime enforcement (refs #systemic-anomaly-circuit-breaker)
- feat(kb): deterministic topic dictionary, auto-crosslinking, and ast grounding (refs #deterministic-kb-pipeline-and-ast-grounding)
- feat: programmatic integrity gates, AST patcher, and git guard (refs #programmatic-integrity-gates-and-git-guard)
- chore(audit): wrap session, record session log, and close quality audit remediation epic (refs #protocol-quality-audit-remediation)
- feat(kb-search): token-based IDF ranking, exact phrases, snippet extraction, and close debt--kb-search-ranking-and-snippet-quality (refs #kb-search-ranking-and-snippet-quality)
- fix(line-endings): enforce declared newlines across generator writers and add newline_for_path (refs #line-ending-churn-vs-gitattributes)
- chore: close debt--unpinned-mcp-and-ghost-wiki-query-tool (6/6 criteria met) (refs #unpinned-mcp-and-ghost-wiki-query-tool)
- docs(lifecycle): pluggable lifecycle hooks showcase and docs sync (refs #pluggable-lifecycle-hooks-showcase)

## v2.2.27 - 2026-09-09

- chore(protocol): untrack dashboard artifacts, formalize projection policy, and extend taxonomy (refs #generated-dashboard-artifact-committed)
- feat: auto-generate CONSTRAINTS.md on along-update and migration

## v2.2.26 - 2026-09-07

- refactor: optimize context budget, cap issues board, and compile active constraints (refs #always-on-context-budget-exceeds-claims)
- fix: record ADR for subproject Git path resolution under intent gate and ignore session blackboards (refs #kb-sync-subproject-intent-gate)
- docs(drift): resolve protocol documentation drift and update readme [debt--protocol-documentation-drift]

## v2.2.25 - 2026-09-07

- docs: clean illustrative links in session and decisions, include pyproject.toml in version bump
- fix(protocol): ban file:// URI scheme, update link gates, and migrate legacy references [generated-docs-emit-file-uri-links]

## v2.2.24 - 2026-09-07

- fix: revert broken git locking workarounds and restore stat cache (refs #remove-git-locking-workarounds)

## v2.2.23 - 2026-09-07

- feat: standardize skill commands, add durable session blackboard, and clean changelog (refs #skill-commands-reference-missing-script-paths)

## v2.2.22 - 2026-09-07

- fix: git index self-healing, committer selective staging, and kb-sync idempotency (refs #programmatic-integrity-gates-and-git-guard)
- docs(issues): translate worktree isolation issue to English and eliminate Cyrillic across all issues (refs #runtime-worktree-isolation)
- feat: add issue for deterministic kb pipeline and ast grounding (refs #deterministic-kb-pipeline-and-ast-grounding)

## v2.2.21 - 2026-09-06

- feat(orchestration): provider-agnostic team, engineering provenance, and runtime worktree isolation (refs #runtime-worktree-isolation)

## v2.2.20 - 2026-09-04

- feat(migration): migration resilience and link reconciliation (refs #migration-resilience-and-link-reconciliation)

## v2.2.19 - 2026-09-04

- fix(alongkit): clean up syntax and deduplicate rules.py logic (refs #recent-features-defects-and-guard-messages)

## v2.2.18 - 2026-09-02

- refactor(dashboard-ui): upgrade actdim packages to 1.5.13 and refactor EntityDrawer to Dynstruct (refs #runtime-enforcement-of-prose-rules)

## v2.2.17 - 2026-09-02

- feat: implement programmatic rule pack attachment and pruning (refs #runtime-enforcement-of-prose-rules)

## v2.2.16 - 2026-09-02

- No commits recorded since the previous release tag.

## v2.2.15 - 2026-09-02

- fix(alongkit): add library execution guards and ensure_deps to engine scripts Completed debt--library-modules-runnable-as-scripts and updated AGENTS.md rules (refs #kb-source-provenance-and-reconstruction)

## v2.2.14 - 2026-09-02

- No commits recorded since the previous release tag.

## v2.2.13 - 2026-09-02

- No commits recorded since the previous release tag.

## v2.2.12 - 2026-09-01

- test: properly skip bash installer tests if WSL is broken on Windows
- feat(installers): install manifest, MCP honesty, installer parity without deletion
- fix(migration): extend Step 5 typography scope to docs/ and AGENTS.md/README.md

## v2.2.11 - 2026-09-01

- fix(migration): merge instead of overwriting, back up first, dry run by default

## v2.2.10 - 2026-09-01

- fix(release): gate before mutating, roll back on failure, stop reinstalling globals
- fix(migration): stop rewriting prose in an already-current AGENTS.md
- docs(issues): record the managed-block drift finding and the closed REQ-5 in protocol-documentation-drift
- docs(protocol): ban file content in command lines, resync the managed block, gate both
- refactor(engines): extract scripts/alongkit/ as the single implementation, front-matter on ruamel.yaml
- fix: reframe BOM handling around the real invariant, report normalization, clean typography
- fix: repair ADR retrieval and entity lifecycle corruption, record v3.0.0 quality plan

## v2.2.7 - 2026-09-01

- feat(protocol): integrate documentation blast radius and llm-wiki synchronization (refs #automated-ui-screenshots-and-visual-verification)

## v2.2.6 - 2026-09-01

- fix(update): add retroactive link rewriting, ~/.along/bin script discovery, and interactive prompts (refs #automated-ui-screenshots-and-visual-verification)

## v2.2.5 - 2026-08-31

- feat(kb): add inbound link rewriting, link integrity gate, header dedup, and bump v2.2.5 (refs #automated-ui-screenshots-and-visual-verification)

## v2.2.3 - 2026-08-31

- feat(dashboard): integrate knowledge base and ADR decisions into graph visualization v2.2.2 (refs #automated-ui-screenshots-and-visual-verification)
- feat(protocol): bump to v2.2.1, concurrency projections, decentralized ADRs, and remove CONTEXT.md [feat--concurrency-projections-and-context-deprecation]

## v2.1.8 - 2026-08-31

- feat(bumper): auto-sync global installation on local machine during release bump

## v2.1.6 - 2026-08-31

- feat: multi-agent-blackboard-and-architectural-rationale feat(cli): add native entity and scratchpad subcommands to along_exec to prevent shell escaping errors (refs #external-issue-trackers-sync-and-import)

## v2.1.4 - 2026-08-31

- feat: centralize scripts suite, clean skills declarative purity, unify router, and bump v2.1.4 (refs #external-issue-trackers-sync-and-import)

## v2.1.3 - 2026-08-30

- docs: compile session log, refresh context snapshot and history for v2.1.2 release

## v2.1.2 - 2026-08-30

- feat: enable live Mermaid diagram rendering in Dashboard Drawer
- fix: implement transparent uv self-bootstrapping for along_dash runner
- feat: implement dual visual graph architecture with auto-generated Mermaid in INDEX.md and interactive Cytoscape in Dashboard
- refactor: rename along_bump_version to along_version_bump and purge all redundant skill aliases
- feat: implement unified multi-scope knowledge retrieval engine across docs/ and .along/ artifacts
- feat: treat README.md as primary KB source, streamline README into executive entry point, and enforce universal package registry rendering
- docs: add topic--llm-wiki-architecture.md and remove third-party repo references in favor of native paradigm
- feat: enforce strict source scanning (docs, wiki, kb, .along/KB) and front-matter discrimination in along-kb-sync
- fix: enforce deterministic migration pipeline in Step 7 and purge all legacy KB references
- docs: standardize all knowledge base articles to topic-- naming and scaffold .archive/ isolation folder
- docs: populate comprehensive architecture, domain-model and setup articles in docs/
- docs: document adaptive parallel research ingestion heuristic in along-kb-sync
- docs: compile full LLM-Wiki knowledge base and topic index in docs/
- feat: enforce nearest subproject localization and domain-first skill command aliases

## v2.1.1 - 2026-08-30

- v2.1.1 - LLM-Wiki Knowledge Base architecture, docs migration and singular domain-first skills refactoring

## v2.0.11 - 2026-08-28

- docs(llms): add llms.txt standard files, highlight dynamic dashboard and KB search, bump release v2.0.11
- fix(dashboard): resolve header KB search modal opening and reactive state binding
- docs(kb): sync Knowledge Base articles and index cross-links

## v2.0.10 - 2026-08-28

- feat(deps): add along-scan-deps skill and fix dashboard drawer scroll theme and search modal (v2.0.10)

## v2.0.9 - 2026-08-28

- v2.0.9 - upgrade ActDim packages to v1.5.9, NSwag client integration, dynamic MsgMesh adapters, and Decision #011
- docs(dash): update dashboard statistics for v2.0.8 (refs #external-issue-trackers-sync-and-import)

## v2.0.8 - 2026-08-27

- feat(tests): add comprehensive unit test suite and enforce pre-commit testing gate (refs #external-issue-trackers-sync-and-import)

## v2.0.7 - 2026-08-27

- fix(scripts): ensure clean 707-line migrate_protocol.py across scripts and skills/along-init -p (refs #external-issue-trackers-sync-and-import)

## v2.0.6 - 2026-08-27

- fix(dash): ensure defensive Cytoscape graph edge validation and add v2.0.0 milestone -p (refs #external-issue-trackers-sync-and-import)

## v2.0.5 - 2026-08-27

- fix(protocol): bump CURRENT_PROTOCOL_VERSION to 2.0.4 in migrate_protocol.py -p (refs #external-issue-trackers-sync-and-import)

## v2.0.4 - 2026-08-27

- feat(skills): unify along-wrap, add along-commit, and deploy lifecycle suite (refs #external-issue-trackers-sync-and-import)
- fix(scripts): ensure clean migrate_protocol.py and universal bump version engine

## v2.0.2 - 2026-08-27

- v2.0.2 - bump version and deploy global skills
- feat(issues): add external issue trackers integration and importer issue
- feat(issues): add OpenClaw and Hermes Agent integration issue
- feat(protocol): implement mandatory agentic code review and blast radius assessment gate
- feat(issues): add automated UI screenshots and agentic code review issues

## v2.0.1 - 2026-08-27

- v2.0.1 - bump version and deploy global skills
- docs: note former actdim-agents name in README subtitle

## v2.0.0 - 2026-08-27

- along v2.0.0 rebranding, isolated .along/ directory, along-* skills, and migration engine

## v1.5.7 - 2026-08-27

- v1.5.7 - repository dashboard and executive analytics engine

## v1.5.6 - 2026-08-27

- v1.5.6 - Recursive in-place update-agents and multi-context migration engine
- feat(update-agents): recursive in-place discovery and update of existing agent contexts

## v1.5.5 - 2026-08-27

- v1.5.5 - Platform Rule Packs, Central Package Management and Monorepo standards

## v1.5.4 - 2026-08-27

- v1.5.4 - entity relationships, dependency graph, and update-agents skill

## v1.5.3 - 2026-08-27

- v1.5.3 - Add bump-version skill and sanitize_typography helper
- feat(skills): add bump-version skill and auto-increment support to bump-version.py
- feat(typography): add sanitize_typography.py, expand forbidden non-ASCII character ban, and sanitize codebase
- fix(scripts): escape emdash unicode character in sanitize_emdash.py

## v1.5.2 - 2026-08-27

- v1.5.2 - Git history reconciliation, typography sanitization, and protocol sync
- fix(skills): populate sync-history SKILL.md and analyze_git_history.py

## v1.5.1 - 2026-08-27

- v1.5.1 - Protocol upgrade, migration engine, Language Rule Packs, and sync-history skill

## v1.3.3 - 2026-08-26

- v1.3.3 release with explicit MCP tool calls across all skills
- feat(skills): explicitly reference wiki-llm MCP tools (search_wiki_tool, sync_wiki_tool) in search-kb and sync-kb

## v1.3.2 - 2026-08-26

- fix(i18n): replace remaining Russian header text in search-kb SKILL.md with English
- feat(tools): add scripts/bump-version.py helper script for safe 2-step version updates
- feat(skills): restore and verify full SKILL.md contents for version v1.3.1
- fix(docs): ensure clean v1.3.1 versioning audit across all docs and protocol

## v1.3.1 - 2026-08-26

- feat(installer): add Windows Junction fallback for seamless non-admin Symlink creation
- feat(skills): add interactive re-initialization prompts for Code Graph and Knowledge Base
- feat(graph): add automatic .code-review-graph-ignore scaffolding and exclusion rules
- feat(protocol): add strict anti-hallucination & fact-grounding rules to protocol and init-kb v1.3.0
- feat(deps): add .mise.toml, uv dependency check, and -InstallDeps flag to installers
- docs(readme): add Git clone and One-Liner install instructions to README and KB
- docs(session): update commit hash in session log

## v1.2.0 - 2026-08-26

- feat(v1.2.0): Knowledge Base (KB) architecture, /init-kb, /search-kb, /check-graph skills and ADR #002/#003
- added stage definition, readme updated, plans updated
- Self-applied, planned new features
- update (tasks->issues) + antigravity support
- Readme updated
- added sync-decisions skill, removed general instructions
- Initial Commit

<!-- BEGIN ALONG-HISTORY (generated by 'along history changelog' from .along/HISTORY.md - do not edit by hand) -->
## Change journal

_Generated from typed lines of .along/HISTORY.md; 322 earlier lines without a type are listed only there._

### v5.0.0-agent-run-protocol-and-observability

#### Features

- 2026-12-22 `feat--doctor-detect-protocol-leak` along doctor warns [WARN: protocol-leak] on legacy docs/topic--along-protocol.md (managed or unmarked, no delete advice for unmarked) and on INDEX.md/llms.txt/llms-full.txt that link or inline it, prints the along update + kb-sync fix, [OK] when clean; runs in full doctor and --docs. 5 tests; 2861 passed.
- 2026-12-21 `feat--agent-interactive-stdin-bridge` Add along question CLI, brief operator-question contract, --auto-approve-plan, and interactive TTY prompt-and-resume loop in orchestrate.
- 2026-12-20 `feat--harness-config-only-routing` Completed Phase B: normative routing-rule parity across runtime docs, fixed dsh 0.2.2-rc.5 Cordis --patch routing and output parsing, verified all 5 headless harnesses live against local qwen35-9b, passed ALONG_LIVE_INFERENCE=1 integration tests and bounded interactive launch smoke.
- 2026-12-19 `feat--repo-test-along-home` Add repo-tracked tests/along-home config, isolated test/probe helpers, firewall host:port egress with along-allow-port ipset, compose extra_hosts validation, opt-in Docker test class, and docs

#### Fixes

- 2026-12-25 `bug--ledger-vanished-dir-test-windows` Vanished-dir ledger test compares canonical paths, so its open patch fires when append_event reaches the events file through live_context's realpath under a Windows 8.3 short TEMP; reproduced the CI failure locally with a short TEMP.
- 2026-12-25 `bug--installer-current-test-env-dependent` install.same_path/under expand Windows 8.3 short names (links untouched); TestARealInstallIsCurrent runs the installer with the test interpreter on PATH and reports a missing manifest; short-name unit tests. Reproduced the CI failure with a short TEMP; full suite green.
- 2026-12-25 `bug--shell-snapshot-steals-foreign-writes` Stop plan gate no longer charges a session for another session's write made during its shell command: shell tree-diff paths go to turn_shell_writes, are excused when another session wrote them explicitly or they belong to another live issue, and never excuse anything for other sessions. 6 overlap regression tests; full suite green.
- 2026-12-22 `bug--subprocess-text-without-encoding-regression` 16 capturing subprocess calls (graph engines, devenv, daemon, deepseek/opencode runners) now decode with encoding=utf-8, errors=replace; AST guard test in test_alongkit fails on any new text=True call without encoding= in scripts/. 2853 tests passed.
- 2026-12-22 `bug--root-pnpm-lockfile-from-build` Dashboard build runs inside its package (pnpm -C packages/dashboard-ui run build), root build calls it via npm; .along/scripts/build.py same. Root cause: pnpm 12 implicit install before pnpm run in the root wrote a stray root lockfile and pruned root node_modules/.pnpm. Verified: no root lockfile after npm run build and build.py, Vite build ok, tracked lockfile unchanged, 2851 tests passed.
- 2026-12-22 `bug--otlp-endpoint-env-resolution` Telemetry reads OTEL settings from os.environ, .along/.env, ~/.along/.env; OTEL_EXPORTER_OTLP_ENDPOINT is a spec base URL (+/v1/traces); telemetry status shares the resolver, sends auth headers, reports 401/403 as auth failure. Verified against local OpenObserve.
- 2026-12-20 `bug--codex-acp-headless-gaps` Added alongkit.runtime_home (isolated CODEX_HOME with config.toml and hooks.json, codex_sandbox_mode, CODEX_ACP_HOOKS_TRUSTED=False), BaseRunner._runtime_home_env, CodexRunner isolated home and --dangerously-bypass-hook-trust probe/refusal, acp_probe reuse with non-Auto-review mode and hook_gap reporting, hermetic tests, and docs.
- 2026-12-20 `bug--linux-container-acp-hook-gaps` POSIX python3 hook commands, ALONG_ENGINE_DIR engine separation, Dockerfile Node 22 / @opencode/cli / pinned ACP adapters / ruamel.yaml / .dockerignore / symlink-safe scripts/along, compose sleep infinity keep-alive, opt-in TestDockerImageRuntimes and docs. Live Docker + inference checks remain gated behind ALONG_DOCKER_TESTS=1 and ALONG_LIVE_INFERENCE=1 for maintainer host sign-off.
- 2026-12-10 `bug--orchestration-runner-reliability` Cancel kills agent tree and finalizes state, persisted redacted transcripts, one run id, resume from own checkpoint with retry budget, stage option validation, SSE ids and reconnect, state file locking, daemon housekeeping

#### Debt

- 2026-12-22 `debt--backfill-test-gaps` Tests added: python -m alongkit --version through __main__.py; provenance with two same-basename sources; graph-impact skips write_policy: manual and locked docs. Filed bug--provenance-accept-basename-ambiguity (bare basename / unbounded suffix accept). 2871 passed.
- 2026-12-22 `debt--skill-docs-engine-path-fallbacks` SKILL.md fallbacks now point at ~/.along/bin/along_exec.py (dash, team; repo-root kb-search line removed). tests/test_skill_commands.py: static check plus --help for all 37 documented subcommands from an install-shaped flat copy. Filed bug--kb-help-runs-search. 2866 passed.
- 2026-12-22 `debt--session-create-flag-standardization` session create no longer binds -s to --summary; -s is --status in every along session command, -m unchanged. Tests in test_session_create, CLI reference note, CHANGELOG Breaking. 2856 tests passed.
- 2026-12-19 `debt--external-runtime-inspection-gaps` Block reads of external package caches and runtime shims in workspace_containment (file and explicit shell read tools with CLI-query hints), add alongkit.runtime_inventory and along doctor runtimes [--json], move parse_semver from runner/opencode.py, add hermetic tests, and document in topic--runtime-hooks-and-gates.md.

#### Docs

- 2026-12-21 `docs--changelog-backfill-v5-0` Typed 28 legacy Dec 9-19 HISTORY entries (Decision A), generated CHANGELOG ALONG-HISTORY journal block (46 typed entries), documented Stop-loop break, plan-approval hint, and along permissions in topic--runtime-hooks-and-gates.md, and documented doctor GitBudget in topic--cli-reference.md

#### Tasks

- 2026-12-26 `task--release-v5-0-cut` Release 5.0.0 cut prepared: milestone scope complete, four blockers fixed (Stop gate shell attribution, installer 8.3 paths, ledger test 8.3 paths, link gate vs append-only records), CI green, doctor 0 errors; version-bump follows.
- 2026-12-22 `task--require-python-311` Python floor raised to 3.11: pyproject, PEP 723 headers, uv.lock (3.10-only deps dropped), runtime.python_supported and doctor messages, CI matrix without 3.10, tomllib imported directly, README/5 topic articles/schema.jsonld/CHANGELOG Breaking entry. 2853 tests passed.
- 2026-12-17 `spike--acp-runtime-hook-parity` Probe codex-local, pi ACP check, Linux containers, and write bridge verdict

### v5.1.0-language-ecosystem-expansion

#### Features

- 2026-12-23 `feat--hook-transcript-stream` Opt-in hook transcript delivered: hooks.record_transcript / along_hook.py --transcript / ALONG_HOOK_TRANSCRIPT=1 append one redacted line per gated call to .along/diagnostics/transcripts/<slug>.jsonl; along transcript list|view|stats read it. Runtime E2E runner dropped (needs signed-in runtimes and paid model calls, would skip in CI). Trade-offs section added to docs/topic--runtime-hooks-and-gates.md.
- 2026-12-21 `feat--autonomous-multi-runtime-mvp` Completed Steps 1-4 of autonomous-multi-runtime-mvp: daemon default and git identity env vars (G3, G4), local image build via --build-context (G5), pinned @openai/codex 0.176.1 in docker/Dockerfile (G6), and VPS quick-start docs; Step 5 live VPS acceptance and Step 6 epic closure remain open.
- 2026-12-21 `feat--agent-execution-gate-telegram` Implemented Telegram gateway MVP: JSON allowed_updates, answerCallbackQuery, card interactions and escalation history, exclusive escalation decision writer and listing helpers, gateway_actions codec/keyboard/task parsing/issue rendering, daemon ALONG_ESCALATION_DIR wiring, callback/answer/task-title handlers, unit tests, and docs. Deferred non-MVP ACs remain unticked for feat--telegram-gateway-extended.
- 2026-12-20 `feat--acp-runtime-bridge` Implement ACP runtime bridge, schema 2 run events, FileEscalationHandler, unified runtime registry, --transport selection, and conformance replay tests; host opencode/agy live smoke checks pending operator.

#### Fixes

- 2026-12-25 `bug--hook-otel-export-noop` The hook no longer looks for a tracer it cannot reach: in orchestrated runs it writes one tool record per allowed Pre/PostToolUse (tool, phase, runtime, decision, run id, exit code, duration) to the session ledger, conventions map those fields for the ledger exporter, and compaction drops tool records before edits.
- 2026-12-25 `bug--telemetry-spool-not-gitignored` .along/telemetry/ ignores itself (written by the spooler before the first WAL line and by along init) and the untracked_exports commit gate refuses any staged path under it; this repo's .gitignore lists it too.
- 2026-12-23 `bug--provenance-accept-basename-ambiguity` accept-drift refuses a source name matching several tracked sources (lists candidates, writes nothing); suffix matching on a / boundary; tests and docs updated.
- 2026-12-23 `bug--kb-help-runs-search` along kb --help / -h prints the kb group usage and exits 0 without running a search; kb removed from KNOWN_HELP_BUGS; test covers both flags.

#### Debt

- 2026-12-23 `debt--session-start-token-target` Session-start reads are checked in tokens (mandatory_session_tokens, 4,500) instead of bytes; CONSTRAINTS.md lists one ADR key per active ADR. Mandatory reads went from ~8,180 to ~4,090 tokens. The 3k goal was dropped because AGENTS.md + ISSUES.md alone are ~3k.

### No milestone

#### Features

- 2026-12-23 `feat--ci-job-selection` Tests jobs run only when selected: [ci: <names>] marker in the head commit (push and PR, none without it) or the workflow_dispatch jobs input; select job gates the four jobs; release list without docker; VS Code gh tasks
- 2026-12-23 `feat--gate-denial-lifecycle` Gate denials record file targets and settle as target-gone; ended sessions' denials are tagged inherited and still block; along start lists unsettled denials; gates denials shows the owner; Stop excuses another session's previous-turn writes.
- 2026-12-22 `feat--shared-checkout-branch-guard` New gates head-switch-protection (asks/denies branch switches of the shared checkout from agent shells; worktrees exempt) and head-switch-drift (along start records the branch; along commit and commit-msg refuse a commit on another branch; Stop warns). Protocol core and docs updated, 37 gates.
- 2026-12-21 `feat--multi-subproject-scope` Support persistent session scope across parent and nested subproject issues via binding storage, gate/containment integration, and along session scope CLI
- 2026-12-20 `feat--interactive-harness-inference-launch` Added along inference launch for interactive claude, codex, opencode, pi, and dsh sessions with shared scrub_host_agent_env, verified CLI argv, isolated temp homes, dry-run secret redaction, hermetic tests, and docs.
- 2026-12-20 `feat--pi-custom-endpoint-support` Support custom local/private endpoints for Pi via generated models.json, PI_CODING_AGENT_DIR isolation, runtime_home.prepare_pi_home gate extension installation, and live llama.cpp verification.
- 2026-12-19 `feat--history-typed-entries` Typed HISTORY entries, managed CHANGELOG journal block, and history-sync --gaps report
- 2026-12-18 `feat--along-command-permission-allowlist` Add alongkit.permissions rule table, along permissions list/rule CLI, reviewed config/claude-permissions.along.json snippet, auto-mode one-call guidance in protocol (6136 B <= 6144 B) and five skills with regenerated AGENTS.md and .along/PROTOCOL.md, 2026-12-16 repro note, docs/topic--cli-reference.md entry, and tests (no settings files edited; optional manual Claude Code settings snippet smoke check left to the user).
- 2026-12-18 `feat--plan-approval-denial-storm` Add plan-state next-step hint and streak tracking after 3 consecutive require_plan_approval PreToolUse holds (keeping holds 1-2 text and prefix unchanged), use the next-step helper in Stop messages, and add TestPlanGateNextStep tests locking hints and end-to-end read-only allowance.
- 2026-12-15 `feat--host-local-inference-endpoint` Implemented host local inference endpoint support (host config schema, along inference CLI, runner/orchestrator/ACP probe wiring, live smoke helper, and docs)
- 2026-12-15 `feat--multi-root-workspace-and-containment` Implemented multi-root workspace hook routing across all adapters and preflight, host containment.read_roots and exact-path per-repo repos.<path>.containment.write_roots with anti-self-escalation and GLOBAL_READ_DIRS write protection, runtime-scoped user-level Claude/Codex writable roots, and canonical read_roots with allowed_roots alias.
- 2026-12-14 `feat--explicit-runtime-config-and-cli` Remove silent runtime fallbacks, unify repo-over-host operational precedence with preflight, and add along config CLI and doctor checks

#### Fixes

- 2026-12-25 `bug--link-gate-append-only-conflict` Strict link gate treats broken links on append-only Blackboard Record lines of session logs as history (notice, not broken), matching gitgates.record_line_numbers; all other broken links still fail. Repo strict check: 0 broken, 1 notice; full suite green.
- 2026-12-25 `bug--site-readme-links-resolve-wrong` README links resolve against the repository root on the docs site: a link to a repository file becomes its GitHub blob URL instead of a missing page under docs/, docs/ links, LICENSE and images keep their site paths, and mkdocs build --strict passes.
- 2026-12-25 `bug--affected-mode-test-live-tree` The affected-mode runner test drives test.py main() in-process with a mocked suite instead of a nested run on the live checkout: the mapping (changed test, probe, issue file, guard tests, no full-suite fallback, mode recorded as affected) stays covered, and a file changing in the checkout during the run no longer fails it.
- 2026-12-25 `bug--worktree-start-remove-gaps` along start --worktree copies an uncommitted ticket and its folder into the new worktree (or refuses with the fix) and names the worktree branch; the commit guard accepts the worktree branch and the start branch. along worktree remove refuses uncommitted work outside projections unless --force, always prunes the git registration, and deletes the branch once merged (an unmerged one is kept with a warning).
- 2026-12-25 `bug--worktree-remove-revokes-approval` Plan-approval evidence survives worktree removal: a removed worktree context resolves to the primary checkout (session.live_context), along worktree remove merges the worktree's plan-approvals.jsonl into the primary and rebinds sessions bound to it, and the Stop check reports a missing ledger instead of revoking the approval as forged.
- 2026-12-25 `bug--migration-walks-worktrees` The migration stays inside its own state: steps scan through migration.state_files and context_files (no worktrees, package folders or other checkouts), an unreadable file is skipped, a legacy .agents with only foreign files no longer re-runs the chain. along update in this repository exits 0 and wrote .along/.layout-revision.
- 2026-12-24 `bug--wrap-force-commit-silent-fail` A wrap forced past unchecked criteria records forced_close on the closed issue; validate_issue_completion (wrap, commit stub gate, doctor) waives only those items on that record, so the closing commit passes without -n; wrap refuses --force-reason for stubs before any write.
- 2026-12-24 `bug--docker-test-endpoint-list-shape` Container test reads along inference show --json endpoints as the list the CLI prints, indexed by name; opt-in container suite passes (15 passed, 5 live-inference skipped); full suite green.
- 2026-12-24 `bug--dockerfile-version-check-fails` along --version / -V now work through along_exec.py (file-install shims), so the docker/Dockerfile build check passes; image builds on a clean archive copy. Static Dockerfile-vs-router test added; .dockerignore skips .pytest_cache; cli reference updated. Container suite: 14 pass, 1 unrelated failure filed as bug--docker-test-endpoint-list-shape; GitHub docker job not checked (no gh, not pushed).
- 2026-12-23 `bug--start-stale-done-leftovers` along start uses the shared closed-issue leftover rule (closeout.done_leftovers); paths committed after the issue closed no longer block
- 2026-12-23 `bug--ci-python-docker-tests-red` CI python job green on all six cells (run 51431321415): fixed nine CI-only failures (runtime-binary assumptions in tests, whole-second Stop turn stamps, case-sensitive PROTOCOL/HISTORY key match on Linux, POSIX spawn flags and git resolution, 3.11 argparse after --, Windows 3.13 isabs) and made the suite hide agent CLIs from PATH; docker stays with bug--dockerfile-version-check-fails.
- 2026-12-23 `bug--redactor-sk-word-in-slug` sk- key patterns keep issue slugs with sk as a word; one shared definition (alongkit/secret_patterns.py) for the telemetry and diagnostics redactors
- 2026-12-23 `bug--stop-hook-uncommitted-false-positives` Stop hook no longer flags closed issues or other sessions' edits: leftovers skip projections and paths committed since the closing commit (same set as session list), turn snapshot compares content, other live sessions' paths are not charged
- 2026-12-23 `bug--ci-marker-placeholder-fails-select` Tests select job ignores bracket text that is not a list of job names, so commit messages may describe the syntax; misspelt names still fail
- 2026-12-23 `bug--webdev-turnkey-test-home-dependent` test_turnkey_webdev brings the repository's along-webdev skill into its temp repo; the dry run no longer depends on a global install or the home directory.
- 2026-12-23 `bug--destructive-test-home-dependent` test_destructive_command pins HOME/USERPROFILE for the home-directory case; regression test shows a temp-dir home passes and an outside home is held.
- 2026-12-23 `bug--gates-ack-approve-confusion` ack settles on a user reply after the denial; approve needs one; both named in help and gate messages; ADR records the settlement rule.
- 2026-12-23 `bug--wrap-ignores-plan-approval` wrap and closeout require an approved plan for delivered statuses (any session; front matter alone does not count); --force-reason bypass recorded; fixtures approve their plans.
- 2026-12-23 `bug--redactor-sk-pattern-mangles-slugs` sk- / sk-ant- key patterns get a left word boundary; slugs and words ending in sk pass unchanged, real keys still redacted; denial targets keep the full issue key.
- 2026-12-22 `bug--doctor-git-budget-test-timing` Six load-sensitive tests made deterministic: circuit-breaker counts git spawns instead of child-written markers; short deadlines became hang guards. 30x stress and 4 full runs green.
- 2026-12-20 `bug--wrap-keep-open-plan-checklist` Gate living-plan unchecked checklist validation on DELIVERED_ISSUE_STATUSES so partial --keep-open/--phase wraps succeed.
- 2026-12-19 `bug--doctor-hangs-on-submodules` Bound git subprocesses in along doctor with GitBudget (default 5s timeout, 3-timeout circuit breaker, ALONG_DOCTOR_GIT_TIMEOUT override), bounded kill in proc.run_capture(), dubious-ownership diagnostics report, and hermetic tests.
- 2026-12-19 `bug--ledger-missing-events-dir` Recreate missing ledger session dir for live issues, skip purged sessions with one stderr notice, and clear stale ledger_errors entries on purge
- 2026-12-19 `bug--worktree-lifecycle-context-gaps` Fix worktree affected file attribution, wrap redirect, and merge-to-wrap flow
- 2026-12-19 `bug--nested-subproject-test-run` Delegate workspace member test runs to enclosing root hook or skip without child synthesis; add unified resolve_test_runner and 0-test candidate fallthrough preferring pytest
- 2026-12-19 `bug--test-runs-pollute-global-diagnostics` Implemented run-scoped hermetic test isolation (alongkit.testenv.start_run/finish_run/seed_home/rmtree_robust/checkout_root/refuses_repo_write), wired .along/scripts/test.py and tests/conftest.py (plus hermetic.rmtree and isolated_home under run root), switched alongkit.diagnostics to call-time _dirs() with real-home refusal guard and metadata.environment=test tagging, added alongkit.hooks.config.record_audit_entry checkout-write guard, added along feedback clear --synthetic [--dry-run] with SYNTHETIC_FINGERPRINTS and per-fingerprint counts, and updated CLI and setup docs. Also fixed two latent non-hermetic tests exposed by isolated ALONG_HOME (tests/test_hook_activation.py::test_no_state_dir_goes_to_global_diagnostics and tests/test_hooks_dsh.py::test_install_global_dsh_hooks) without weakening assertions. Automated tests, lint, sanitize, and kb-sync pass without touching real ~/.along. Operator-only manual host cleanup/check commands (not executed by agent): along feedback list; along feedback clear --synthetic --dry-run; along feedback clear --synthetic.
- 2026-12-18 `bug--stop-hook-denial-loop` Exclude Stop denials from unresolved_gate_denial, skip self-recording unresolved_gate_denial, settle open Stop denials on passing Stop, enforce STOP_RETRY_MAX=2 consecutive Stop bound across runtimes, and skip stale activity traces and unnecessary tree_hash calls on Stop.
- 2026-12-18 `bug--projection-protection-false-positive-staged` Overlay nested git repo .along/ISSUES trees into index snapshots/sync so staged projection_protection matches along issue sync; make along commit flush output in order, restore index on abort, and reject foreign staged files under --paths (with ALONG_COMMIT_KEEP_STAGED for closeout/wrap filtered HISTORY.md blobs)
- 2026-12-18 `bug--containment-grep-regex-as-path` Split search tools into content vs path-glob so containment and hookpreflight stop treating content-search regexes as paths. Extracted stdlib-only leaf scripts/alongkit/searchtools.py (CONTENT_SEARCH_TOOLS, PATH_SEARCH_TOOLS, SEARCH_TOOLS, RAW_PATH_GLOB_SEARCH_TOOLS) re-exported by normalize.py after Step 3 caught a real crash: importing alongkit.hooks.adapters.normalize from hookpreflight.py ran hooks/__init__.py -> config.py:1088 -> declarative.py:337 -> bootstrap.require('ruamel.yaml'), crashing along_hook.py before bootstrap.ensure_deps() on interpreters without ruamel.yaml (Plan Rev 2). Import time ('python -X importtime' importing alongkit.hookpreflight from scripts/, Python 3.12.16 without ruamel.yaml): before revision 103.1 ms cumulative (alongkit.hooks 12.5 ms) crashing with MissingDependency; after revision 88.1 ms cumulative (alongkit.searchtools 0.60 ms), exit 0, zero hooks/ruamel imports. Updated containment.py search branch (glob/Glob/Includes only for content search, pattern/Pattern only for path-glob search, fixed missing seen.add(base)) and hookpreflight.py (imports RAW_PATH_GLOB_SEARCH_TOOLS from .searchtools, checks glob/Glob on non-path-glob tools). Added 5 tests in test_workspace_containment.py and 1 test in test_hook_activation.py (in-process preflight; live no-ruamel smoke test ran via scripts/along_hook.py on system Python 3.12.16). Preserved predicates.py, all adapter TOOL_NAME_MAPs, SEARCH_TOOLS order, CANONICAL_TOOLS, shell branch of touched_paths(), and test_search_tools_checked. Non-blocking observation: hookpreflight.py checks glob/Glob as strings while Antigravity Includes lists are enforced in containment.py. Targeted tests: 70 + 158 passed; lint and sanitize clean.
- 2026-12-18 `bug--gate-approval-baseline-false-positive` Fixed Stop gate forged-approval false positive by judging each approval record against its own slug/context ledger and turn_start timestamp via _approved_since/_revoke_forged_approval, recording carried ExitPlanMode approve events in bind_session, and adding 4 repro/regression tests. Refresh ~/.along/bin with /along-update after merge.
- 2026-12-16 `bug--codex-hooks-not-enforced` Enforce Along gates in Codex nested schema, apply_patch payload parsing, and JSON hook responses
- 2026-12-16 `bug--init-relative-hook-command` Resolve installed along_hook.py for non-dev installs, enforce global-first consumer along init with complete local purge, and fail along doctor on missing hook scripts
- 2026-12-15 `bug--projection-protection-nested-subprojects` Fix projection_protection false-positive with nested subproject External Children
- 2026-12-14 `bug--scratch-restart-and-denial-dedup` Preserved plan approval and execution phase across scratch init --restart, deduplicated procedural gate denials by (gate, digest) without polluting open_denials, allowed approved issue plans in default inquiry phase, and emitted ledger approve events from scratch approval commands.
- 2026-12-12 `bug--gate-issue-prefix-missing-spike` require-active-issue and _issue_frontmatter now take issue file prefixes from entities.ISSUE_TYPES (adds spike); regression test for bound spike open vs in-progress; full suite 2254 passed; installed copy refreshed via install.ps1.
- 2026-12-09 `bug--wrap-commits-foreign-state-projections` Wrap and closeout leave out PROTOCOL.md with dirty source, stage only own HISTORY lines, hold back files shared with open issues; board syncs under -n

#### Debt

- 2026-12-25 `debt--agent-refreshes-lagging-copy` A lagging installed copy is refreshed by the agent itself when it lags behind committed engine code and scripts/ holds no uncommitted changes; with unfinished engine work and in the two other stops the refresh stays the user's command. No refusal is removed.
- 2026-12-25 `debt--linux-test-run-gaps` The test suite no longer depends on the machine: testenv.start_run removes the host's engine variables and puts a stand-in for uvx first on PATH. docker/run-tests.sh runs the full suite in a throwaway Linux container; 3062 passed on python:3.12-slim, 3069 on Windows.
- 2026-12-25 `debt--installed-engine-drift` One installed engine and a hard stop when the engine does not fit the repository: every comparison lives in alongkit.enginefit; .layout-revision; the install records its source commit and hash; a lagging copy blocks start, wrap, issue done and version-bump in the source repository; hooks deny writes in a stop state; engines no longer search a repository's scripts folder; the installer never deletes through a link.
- 2026-12-24 `debt--done-archive-month-partition` Closed issues are archived by completion month (ISSUES/done/YYYY/MM/) through one path authority, alongkit.entities.archive: wrap, issue done, supersede and reopen move ticket and folder with links rebased; key lookup parses one file; full scans use an untracked front-matter index cache; legacy flat done/ stays readable; migration Step 19 (also a heal pass) partitions it with git mv and link rewrites; archived issues are out of default search. Fixed on the way: dashboard collector and the commit stub gate on moved tickets. This repo migrated (477 issues); closed-key lookup 3.37 s -> 1.65 s (startup 1.08 s). Protocol minor bump left for the release.
- 2026-12-24 `debt--unify-lifecycle-decisions` alongkit.decisions facade: one answer per lifecycle decision (close route, completion, plan approval edit/session/close, uncommitted leftovers, one bypass grant per operation) used by wrap, issue done, commit, start, session close, Stop hook and gates; done closes only via wrap with a recorded approved plan, issue done needs --status superseded|duplicate|cancelled; start drops the slug-substring heuristic; contract tests; docs and ADR
- 2026-12-24 `debt--release-ci-precondition-skipped-jobs` Release CI precondition judges release jobs (release.ci_jobs: python, dashboard-ui), skipped = not run; without ci_jobs an all-skipped run is not green
- 2026-12-23 `debt--commit-deletions-dead-escalation` along commit --paths commits named staged deletions; the dead hook escalation chain is removed, the file transport stays.
- 2026-12-23 `debt--gates-drop-command-parsing` Gates never read shell command text: cli_safety, destructive_command, head_switch_protection, the escalation classifier and all shell branches removed; commit gates at git/CI; entity deletion by key continuity at commit; test_before_stop by run records; removed ids tolerated.
- 2026-12-22 `debt--done-issue-acceptance-criteria-backfill` Backfilled acceptance criteria in 113 done issues with evidence per tick; doctor stub-issues 113 -> 0; unverifiable or missing work moved to 7 new v5.1 issues; four 5.1 issues paused; stray root pnpm-lock.yaml removed and filed as a bug.
- 2026-12-20 `debt--docker-config-and-env-file` Unify along env and Docker layout around config.yaml (environment section, ro bind), .env (names-only template, env_file, mode 600), state volume, shared yamlcfg migration, and updated docs/tests
- 2026-12-19 `debt--test-temp-dir-leak` Eliminated test temp dir leaks via run-root temp redirection, RunReport leak check, sweep_stale_runs, legacy_temp_candidates, and --clean-temp [--yes] in alongkit.testenv and .along/scripts/test.py; added hermetic.TEST_PREFIX, temp_dir, along_home, HermeticTestCase, and make_repo_fixture(..., test=self) with Windows-safe rmtree across tests/hermetic.py; migrated all 10 measured leaking test files plus 4 additional along-test-* make_repo_fixture callers caught by the new REQ-4 leak check (test_daemon_subprocess_pool.py, test_runtime_adapters.py, test_issue_stub_validation.py, test_lifecycle_wrap.py) without editing assertions; added AST ratchet test_04_temp_cleanup_uses_hermetic_helper (102-file legacy allowlist) and included it in xdist meta_suite; updated docs/topic--setup-and-workflow.md and synced llms-full.txt. Operator-only checks (not executed by agent): two consecutive full runs with before/after %TEMP% count, and python .along/scripts/test.py --clean-temp [--yes].
- 2026-12-19 `debt--unified-repo-config-yaml` Consolidated repository config into .along/config.yaml via shared alongkit.yamlcfg engine and alongkit.repoconfig, added schema/example and explicit migration (along config migrate --scope repo|all, along doctor --fix, migrate_protocol Step 18, no in-repo backup), dropped root .env reading in envcfg.load_dotenv_vars, switched all 16 readers/writers and along init, updated docs/skills/CHANGELOG/tests, and verified AC4 migration on a throwaway released config.json repo (D .along/config.json, ?? .along/config.yaml, no backup, rerun noop).
- 2026-12-19 `debt--compose-style-env-references` Replace legacy env syntax and api_key_env with Docker Compose interpolation and plain api_key
- 2026-12-18 `debt--issues-md-budget-overflow` Cap ## Backlog in ISSUES.md to BACKLOG_BOARD_LIMIT = 30
- 2026-12-16 `debt--test-runner-affected-mode` Implement ALONG_ATTRIBUTED_FILES affected-mode test selection and fallback in .along/scripts/test.py
- 2026-12-14 `debt--unified-host-config-yaml` Consolidated ~/.along/config.json and service.yaml into ~/.along/config.yaml with hostconfig loader, lazy/CLI migration, secret guard, doctor checks, docs, and ADR

#### Docs

- 2026-12-25 `docs--readme-branding-and-diagrams` Along has an emblem (D1), a dark and light banner, a social preview and three how-it-works diagrams (structure, human process, daemon preview) as static SVGs under docs/assets/; README opens with them, the docs site shows the emblem as logo and favicon with a brand palette, the link hook resolves src/srcset of inline images, and the dashboard favicon is the emblem.

#### Tasks

- 2026-12-23 `spike--strata-vs-llamacpp-speed` Strata vs llama.cpp on Muse-Glimmer UD-Q4_K_XL 32K: llama.cpp ~30 tok/s decode, ~1900 tok/s prefill; Strata ~2 and ~27 (VRAM spill). Strata removed from LLMHost; glimmer profile and start-glimmer-32k.cmd added with Ngl auto.
- 2026-12-20 `task--orchestration-runner-reliability-followup` REQ-3: add test_pipeline_worker_command_passes_effort; Step 2 manual Windows cancel check pending operator; REQ-4 DeepSeek telemetry watch, not reproduced
- 2026-12-17 `task--llmhost-concurrency-lock-and-scoping` LLMHost: Global named mutex per port serializes ensure/start/stop/Assert; stop and update scoped to own port; verified locally (concurrent cold start, abandoned mutex, port isolation). RDP cross-session check not run by user decision.
- 2026-12-11 `task--orchestration-runner-reliability-followup` REQ-1: forged-approval Stop revocation now revokes the binding approval and records the deny event before taking the state lock; on lock timeout the Stop stays blocked with a message naming the lock file and the state revocation completes on the next Stop (new test test_stop_time_revocation_under_held_state_lock). Severity re-checked: not fail-open, along_hook.py denies on evaluation errors. REQ-4: DeepSeek telemetry test not reproduced in 10 full runs (2253 passed each); left open. Dashboard vitest 28/28 and typecheck pass. Open: manual Windows cancel check, REQ-3 after explicit-runtime-config merges, REQ-4 if it recurs.

<!-- END ALONG-HISTORY -->
