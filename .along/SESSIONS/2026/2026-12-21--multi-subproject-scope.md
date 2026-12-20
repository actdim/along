---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-21
slug: multi-subproject-scope
agent: antigravity
branch: main
commit: b101c94e
summary: Support persistent session scope across parent and nested subproject issues via binding storage, gate/containment integration, and along session scope CLI
issues_advanced: []
issues_completed: [feat--multi-subproject-scope]
decisions: []
files: [.along/ISSUES/feat--multi-subproject-scope.md, .along/ISSUES/feat--multi-subproject-scope/plan.md, docs/topic--cli-reference.md, docs/topic--runtime-hooks-and-gates.md, docs/topic--session-lifecycle.md, scripts/alongkit/commands/session.py, scripts/alongkit/hooks/containment.py, scripts/alongkit/hooks/predicates.py, scripts/alongkit/session.py, skills/along-init/protocol-reference.md, tests/test_session_scope_cli.py, tests/test_subproject_model.py]
---

# Session: Multi subproject scope

## Summary
Support persistent session scope across parent and nested subproject issues via binding storage, gate/containment integration, and along session scope CLI

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: role-based; plan revision 2; approved: true.

| Step | Title | Status | Retries | Review |
| --- | --- | --- | --- | --- |
| 1 | Step 1 | passed | 0 | yes |
| 2 | Step 2 | passed | 0 | yes |
| 3 | Step 3 | passed | 0 | yes |
| 4 | Step 4 | passed | 0 | yes |
| 5 | Step 5 | passed | 0 | yes |

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: multi-subproject-scope
- 2026-12-20T23:29:54Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-20T23:30:57Z step 1: pending -> in-progress
- 2026-12-20T23:31:11Z edit scripts/alongkit/session.py
- 2026-12-20T23:31:30Z step 1: in-progress -> passed
- 2026-12-20T23:31:34Z step 2: pending -> in-progress
- 2026-12-20T23:31:47Z edit scripts/alongkit/hooks/predicates.py
- 2026-12-20T23:31:49Z edit scripts/alongkit/hooks/containment.py
- 2026-12-20T23:32:07Z step 2: in-progress -> passed
- 2026-12-20T23:32:11Z step 3: pending -> in-progress
- 2026-12-20T23:32:28Z edit scripts/alongkit/commands/session.py
- 2026-12-20T23:34:26Z step 3: in-progress -> passed
- 2026-12-20T23:34:30Z step 4: pending -> in-progress
- 2026-12-20T23:34:56Z edit tests/test_subproject_model.py
- 2026-12-20T23:34:57Z edit tests/test_session_scope_cli.py
- 2026-12-20T23:35:18Z step 4: in-progress -> passed
- 2026-12-20T23:35:22Z step 5: pending -> in-progress
- 2026-12-20T23:35:46Z edit docs/topic--session-lifecycle.md
- 2026-12-20T23:35:48Z edit docs/topic--runtime-hooks-and-gates.md
- 2026-12-20T23:35:49Z edit docs/topic--cli-reference.md
- 2026-12-20T23:35:50Z edit skills/along-init/protocol-reference.md
- 2026-12-20T23:36:49Z step 5: in-progress -> passed
- 2026-12-20T23:37:16Z edit .along/ISSUES/feat--multi-subproject-scope.md
- 2026-12-20T23:37:17Z edit .along/ISSUES/feat--multi-subproject-scope/plan.md
- 2026-12-20T23:40:47Z test pass (Wrap Quality Gate)

### Review step-1

#### Review: Step 1 - Session scope storage

Status: PASSED

##### Scope
- `scripts/alongkit/session.py`

##### Verification
- Added `SessionScope` frozen dataclass (`issues: Tuple[str, ...]`, `paths: Tuple[str, ...]`).
- Added `_raw_scope_lists`, `classify_scope_entry`, `load_session_scope`, `add_session_scope`, `remove_session_scope`, `clear_session_scope`, `scope_issue_contexts`.
- Updated `_save_or_drop_binding` and its docstring to preserve bindings with non-empty `scope.issues` or `scope.paths`.
- Left `bind_session` and `unbind_slug` untouched so `scope` survives active-issue switches and Order 2 changes stay intact.
- Ran `python -m compileall -q scripts\alongkit\session.py` (exit 0).
- Ran `$env:ALONG_TEST_MODE="affected"; python .along/scripts/test.py tests/test_subproject_model.py -q` (17 tests passed).

##### Findings
- None. Full unit tests for `TestSessionScope` will be added in Step 4 per plan execution order.

### Review step-2

#### Review: Step 2 - Gates read the session scope

Status: PASSED

##### Scope
- `scripts/alongkit/hooks/predicates.py`
- `scripts/alongkit/hooks/containment.py`

##### Verification
- `_subproject_issue_ok` checks in-progress scope issue contexts via `session.scope_issue_contexts(repo_root, key)` before umbrella checks, and resolves the umbrella via `session.resolve_bound(repo_root, key)` matching `children:` against both `bctx` and `repo_root` (when distinct).
- `_bound_scope_covers` checks the bound issue's `write_scope` / `read_roots` / `allowed_roots` (when present) and additionally accepts session scope `paths` (relative to `session.binding_root`) and in-progress scope issue contexts.
- Denial messages for `require-active-issue` ("elsewhere") and `subproject-boundary` name `along session scope add`.
- `containment.issue_scope` extends `scope` with canonical session scope paths and in-progress scope issue contexts only when `scope` is already non-empty (an empty `write_scope` stays empty and never narrows).
- Ran `python -m compileall -q scripts\alongkit\hooks\predicates.py scripts\alongkit\hooks\containment.py` (exit 0).
- Ran `$env:ALONG_TEST_MODE="affected"; python .along/scripts/test.py tests/test_subproject_model.py tests/test_subproject_and_team_gates.py tests/test_workspace_containment.py tests/test_plan_scope.py -q` (89 tests passed, 1 skipped).

##### Findings
- None. Full unit tests covering the new positive, negative, umbrella, and containment cases will be added in Step 4 per plan execution order.

### Review step-3

#### Review: Step 3 - CLI `along session scope`

Status: PASSED

##### Scope
- `scripts/alongkit/commands/session.py`

##### Verification
- Added `scope` subparser (`add <entry>`, `remove <entry>`, `show`, `clear`) to `build_parser()`.
- Added `_print_scope_usage()` and `_handle_scope(repo_root, sub_args)` wired from `handle_session_command()`.
- Updated `along session` help text with the four `session scope` usage lines.
- Enforced missing session id exit 2 with `[Error] ...` on stderr, bad entry / non-Along context / missing or closed issue exit 2 with `[Error] ...` on stderr.
- On `add <ctx>:<key>`, marks non-`in-progress` open issues `in-progress` via `entities.update_issue_frontmatter` and `entities.sync_issues_board(abs_target)` without rebinding.
- Appends `session scope <action> ...` to the bound issue's trace via `session.append_trace(bctx, bslug, ...)` whenever a bound slug exists.
- `show` prints `bound: <ctx>:<slug>` (or `bound: -`) and one line per issue/path entry with live status.
- Ran `python -m compileall -q scripts\alongkit\commands\session.py` (exit 0).
- Ran `$env:ALONG_TEST_MODE="affected"; python .along/scripts/test.py tests/test_cli_argparse.py tests/test_subcommand_help.py -q` (10 tests passed).

##### Findings
- None. Dedicated CLI unit tests (`tests/test_session_scope_cli.py`) will be added in Step 4 per plan execution order.

### Review step-4

#### Review: Step 4 - Tests

Status: PASSED

##### Scope
- `tests/test_subproject_model.py`
- `tests/test_session_scope_cli.py` (new)

##### Verification
- Added `TestSessionScope(Workspace)` in `tests/test_subproject_model.py` using `hermetic.along_home(self)` before `super().setUp()` (re-applied inside `CLEAN_ENV` so LIFO teardown restores the environment cleanly and `~/.along` is never touched).
- Added positive, switch, umbrella, negative (`unscoped sibling`, `closed scope issue`, `scope path does not bypass subproject-boundary`), denial message hint, binding persistence, containment non-narrowing, and containment extension tests.
- In `test_session_scope_extends_declared_write_scope`, bound issue has `write_scope: [src]` in `webapp` and scope covers `api:feat--api-part` plus `shared/util` to prove extension outside `ctx` (not just auto-included `ctx`).
- Added `tests/test_session_scope_cli.py` using `hermetic.along_home(self)` and `hermetic.temp_dir(self, ...)` (no `shutil.rmtree(..., ignore_errors=True)`), unique helper `_ssc_put_issue`, testing round-trip, in-progress transition without rebinding and trace entry, bad refs / closed issue / missing context / outside workspace exit 2, and missing session id exit 2.
- Ran `$env:ALONG_TEST_MODE="affected"; python .along/scripts/test.py tests/test_subproject_model.py tests/test_session_scope_cli.py tests/test_subproject_and_team_gates.py tests/test_workspace_containment.py tests/test_plan_scope.py -q` (103 tests passed, 1 skipped).

##### Findings
- None.

### Review step-5

#### Review: Step 5 - Docs, kb-sync --check, lint, sanitize

Status: PASSED

##### Scope
- `docs/topic--session-lifecycle.md`
- `docs/topic--runtime-hooks-and-gates.md`
- `docs/topic--cli-reference.md`
- `skills/along-init/protocol-reference.md`
- `.along/PROTOCOL.md` (regenerated via `along update --local-only --no-hooks`)
- `llms-full.txt` (regenerated via `along_kb_sync.py`)

##### Verification
- Documented session scope vs issue `write_scope` vs umbrella issues and `along session scope add|remove|show|clear` in all four authored docs while keeping the core protocol block in `AGENTS.md` untouched (D2).
- Ran `python scripts/along_exec.py update --local-only --no-hooks` (exit 0; refreshed `.along/PROTOCOL.md` and confirmed `AGENTS.md` stayed unmodified).
- Ran `python scripts/along_kb_sync.py --check` (exit 0; 39 links verified in `packages/dashboard-ui`, 843 links verified at root, taxonomy and doc routing clean).
- Ran `python scripts/along_kb_sync.py --drift-diff declarative-gates-and-traceability` (no drifted sources).
- Ran `python scripts/along_exec.py lint` on all 11 modified/new source, test, and doc files (all checks passed).
- Ran `python scripts/along_exec.py sanitize` (1741 files scanned, no banned characters).

##### Findings
- None.
