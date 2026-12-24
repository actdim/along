# Plan: one session scope across a parent issue and a nested subproject issue

Execution Mode: Role-Based
Order: 24
Depends on: none functionally. Shares `scripts/alongkit/hooks/predicates.py` with Orders 2-6, `scripts/alongkit/hooks/containment.py` with Order 3 (`bug--containment-grep-regex-as-path`) and `scripts/alongkit/session.py` with Order 2 (`bug--gate-approval-baseline-false-positive`, adds an `approve` event in the `bind_session()` carry branch), Order 13 (`bug--ledger-missing-events-dir`, `purge_session` / ledger errors) and Order 23 (`feat--acp-runtime-bridge`, `unrecorded_files`); rebase after them. None of them edits the functions this plan changes (`_save_or_drop_binding`, `_subproject_issue_ok`, `_bound_scope_covers`, `containment.issue_scope`). No config keys (nothing for Orders 7/8).
Touches: `scripts/alongkit/session.py`, `scripts/alongkit/hooks/predicates.py`, `scripts/alongkit/hooks/containment.py`, `scripts/alongkit/commands/session.py`, `tests/test_subproject_model.py`, `tests/test_session_scope_cli.py` (new), `docs/topic--session-lifecycle.md`, `docs/topic--runtime-hooks-and-gates.md`, `docs/topic--cli-reference.md`, `skills/along-init/protocol-reference.md`

## Problem & Root Cause (verified in code, 2026-12-17)
Scenario from the ticket: the session works on a parent issue of subproject `src/app-core` and edits a linked file
in the nested subproject `templates/app`; the hook runs with `repo_root` = the nearest installed context of the cwd
(`repo.find_repo_root`, `scripts/along_hook.py` ~98), usually the top-level context.

1. **The umbrella rule only works for a root-context binding.** `_subproject_issue_ok` (`scripts/alongkit/hooks/predicates.py`
   ~2624-2652) looks for the umbrella with `session.get_active_session_slug(repo_root, key)`. For a session bound to an
   issue of another context, `session.resolve_active_session` (`scripts/alongkit/session.py` ~875-901) returns
   `(None, "elsewhere")`, so the parent issue in `src/app-core` is never considered as an umbrella of a child in
   `templates/app`, even with `children:` / `parent:` set. Both gates use this helper:
   `_check_active_issue_target` (~2068-2070, require-active-issue) and `_check_subproject_boundary_target`
   (~2686-2701, subproject-boundary).
2. **Scope lives only on the bound issue.** `along start --write-scope` writes the issue front matter
   (`scripts/alongkit/commands/lifecycle.py` ~253-257); `_bound_scope_covers` (predicates.py ~347-364) and
   `containment.issue_scope` (`scripts/alongkit/hooks/containment.py` ~222-286) read only the bound issue. When
   `along start` binds another issue (`session.bind_session`, session.py ~429-474, which rewrites `slug` and
   `context` of the binding), the scope of the previous issue stops applying: this is the "reset" in the ticket.
   The binding file itself keeps unknown keys (it is loaded, updated and saved), so a scope stored there survives a switch.
3. **Declared scope and subproject-boundary disagree.** `_bound_scope_covers` lets require-active-issue pass
   (~2078) for a path in the bound issue's `write_scope`, but `_check_subproject_boundary_target` never looks at
   any scope, so the same edit is denied by subproject-boundary: the "conflicts with subproject boundaries".

## Design / Decisions
- **Session scope in the binding** (REQ-1, REQ-2). The binding (`.along/.session/bindings/<key>.json` at
  `session.binding_root`) gets an optional `scope` object: `{"issues": ["<ctx>:<type>--<slug>", ...], "paths": ["<posix path>", ...]}`,
  both relative to `binding_root`. It belongs to the agent session, not to an issue, so `bind_session` keeps it
  when the active issue changes (REQ-2). `_save_or_drop_binding` (session.py ~808) keeps a binding that holds a
  non-empty `scope`.
- **Scope issues keep the protocol rule "an issue in each subproject".** A scope issue entry covers its own
  context for both gates (require-active-issue and subproject-boundary) only while that issue is `in-progress`.
  A closed or missing issue covers nothing (checked at gate time, no cleanup needed). Scope `paths` cover
  require-active-issue only (like the issue `write_scope` today); a path inside a subproject context still needs an
  issue of that context (scope issue, binding or umbrella), so subproject-boundary is not weakened.
- **Umbrella from any context** (root cause 1). `_subproject_issue_ok` takes the umbrella from
  `session.resolve_bound(repo_root, key)` (context and slug of the binding) instead of the root-context slug, and
  matches `children:` qualifiers relative to that bound context as well as to `repo_root`. The `parent:` chain scan
  is unchanged.
- **Containment never narrows because of a session scope.** `containment.issue_scope` adds scope paths and the
  contexts of in-progress scope issues to the write scope only when the bound issue already declares a
  `write_scope` (a narrowing exists). An empty write scope means "whole workspace"; adding entries there would
  create false denials (settled decision 3).
- **Plan approval is unchanged.** Edits in a scope issue's context are governed by the bound issue's approved plan
  (require-plan-approval reads the binding); the scope issue does not need its own approved plan. Activity events
  stay attributed to the bound issue.
- **CLI**: `along session scope add <ctx>:<key> | <path>`, `along session scope remove <entry>`,
  `along session scope show`, `along session scope clear`, in `scripts/alongkit/commands/session.py`
  (`build_parser` ~132, `handle_session_command` ~178). `add` with an issue ref resolves the context folder,
  finds the issue (`entities.find_issue_by_slug(ctx, slug)`), and marks it `in-progress` with the same
  front-matter update `along start` uses (`entities.update_issue_frontmatter`, then `entities.sync_issues_board`
  of that context), without rebinding. Requires a session id (`session.current_session_key()`); without one it
  exits 2 with a message. Every change is appended to the bound issue's trace (`session.append_trace`).
- Gate messages get the new hint: require-active-issue "elsewhere" (~2083-2088) and subproject-boundary (~2695-2701)
  name `along session scope add <sub>:<key>` next to the existing options.

## Steps

Each step is one commit (`/along-commit`, bound to `feat--multi-subproject-scope`); steps 1-3 each ship with the
tests of Step 4 that cover them.

### Step 1: Session scope storage
**Files**: `scripts/alongkit/session.py` (verified 2026-12-18: `load_binding` 408, `save_binding` 421,
`bind_session` 429-474, `_save_or_drop_binding` 806-814, `resolve_bound` 904, `current_session_key` 338,
`binding_root` 368)
- Add, after `save_binding` (~426):
  - `@dataclass(frozen=True) class SessionScope: issues: Tuple[str, ...]; paths: Tuple[str, ...]`.
  - `load_session_scope(repo_root: str, key: Optional[str]) -> SessionScope`: empty scope when no key or no
    binding; reads `binding.get("scope") or {}`.
  - `add_session_scope(repo_root: str, key: str, entry: str) -> SessionScope`: an entry containing `:` whose
    right part passes `entities.parse_key` (type not None) is an issue ref, stored as
    `"<ctx posix rel to binding_root>:<type>--<slug>"` (ctx `"."` for the binding root); any other entry is a path,
    stored as a posix path relative to `binding_root(repo_root)` (absolute input is made relative; a path outside
    `binding_root` raises `ValueError("scope path outside the workspace: <entry>")`). Deduplicated, order kept.
    A binding that does not exist yet is created as `{"created": _utc_now_iso(), "scope": {...}}`.
  - `remove_session_scope(repo_root, key, entry) -> bool` (True when something was removed, entry normalized the
    same way) and `clear_session_scope(repo_root, key) -> int` (number of entries removed); both save through
    `_save_or_drop_binding`.
  - `scope_issue_contexts(repo_root: str, key: Optional[str]) -> List[Tuple[str, str]]`: `(abs ctx, slug)` of each
    scope issue whose issue file (`entities.find_issue_by_slug(ctx, slug)`) has `status: in-progress`; missing
    context folder or missing issue is skipped silently.
- `_save_or_drop_binding` (806): keep the file also when `(binding.get("scope") or {}).get("issues")` or
  `.get("paths")` is non-empty; update its docstring.
- `bind_session` is NOT changed (it loads, updates and saves the binding, so `scope` survives).

### Step 2: Gates read the session scope
**Files**: `scripts/alongkit/hooks/predicates.py` (verified 2026-12-18: `_bound_scope_covers` 347,
`_check_active_issue_target` 2047, elsewhere message 2081-2088, `_children_in_context` 2600, `_subproject_issue_ok`
2624-2652, `_check_subproject_boundary_target` 2686, its message 2693-2701), `scripts/alongkit/hooks/containment.py`
(`issue_scope` 222-286, `build_policy` 310)
- `_subproject_issue_ok(context_root, repo_root, key)`: first, return True when `os.path.normcase(context_root)`
  equals the normcased abs ctx of any entry of `session.scope_issue_contexts(repo_root, key)`. Then the umbrella
  lookup takes `bctx, bslug = session.resolve_bound(repo_root, key)` instead of
  `session.get_active_session_slug(repo_root, key)`, and checks `children:` of the bound issue with
  `_children_in_context(bctx, fm, context_root)` and, unchanged, `_children_in_context(repo_root, fm, context_root)`.
  The `parent:` chain scan is unchanged.
- `_bound_scope_covers(repo_root, key, rel_target)`: additionally True when `rel_target` (posix, rel to
  `repo_root`, converted to rel to `session.binding_root(repo_root)`) equals or is under a scope path, or is under
  the ctx of an in-progress scope issue.
- Hints: append to the require-active-issue "elsewhere" message (2083-2088) the sentence
  `" Or add it to this session's scope: 'along session scope add <ctx>:<key>' or 'along session scope add <path>'."`;
  append to the subproject-boundary message (2695-2701) `", or add an in-progress issue of '{sub}' to this session's
  scope ('along session scope add {sub}:<key>')"` before the final period.
- `containment.issue_scope`: after the bound issue's `write_scope` is read, and only when that list is non-empty,
  append each scope path and each in-progress scope issue ctx (canonical abs path against `binding_root`). An empty
  `write_scope` returns unchanged (no new narrowing).

### Step 3: CLI
**Files**: `scripts/alongkit/commands/session.py` (verified 2026-12-18: `build_parser` 132, `handle_session_command` 178)
- `scope` subparser with actions `add <entry>`, `remove <entry>`, `show`, `clear`, handled in a new
  `_handle_scope(repo_root, args) -> int` called from `handle_session_command`.
- No session id (`session.current_session_key()` is None): print
  `"[Error] along session scope needs an agent session id (ALONG_SESSION_ID or the runtime's session variable)."`
  to stderr, exit 2. A bad entry (`ValueError` from `add_session_scope`, or `ctx:` part that is not a folder with
  `.along/`, or an issue that `entities.find_issue_by_slug` cannot find): print `"[Error] <reason>"`, exit 2.
- `add <ctx>:<key>`: if the issue is not `in-progress`, `entities.update_issue_frontmatter(ctx, slug,
  {"status": "in-progress"})` then `entities.sync_issues_board(ctx)`; the binding `slug` / `context` are not changed.
- Every add / remove / clear appends `session.append_trace(repo_root, bound_slug, "session scope <action> <entry>")`
  when a bound slug exists.
- `show` prints `bound: <ctx>:<slug>` then one line per entry: `issue <ref> in-progress|closed|missing` or
  `path <p> exists|missing`. Exit 0.
- Add the four usage lines to the help text (~180-186).

### Step 4: Tests
**Files**: `tests/test_subproject_model.py`, `tests/test_session_scope_cli.py` (new)
- In `tests/test_subproject_model.py`, new `TestSessionScope(Workspace)` (fixture from
  `tests/test_subproject_and_team_gates.py` ~56: `root` + `webapp`), adding a nested context
  `webapp/templates/app` and a sibling `api`:
  - `test_parent_and_nested_subproject_edits_pass_in_one_session` (acceptance 1): bound to `feat--web-form` in
    `webapp`, scope issue `webapp/templates/app:feat--tpl` in-progress; `check_active_issue` and
    `check_subproject_boundary` return None for `webapp/src/a.ts` and `webapp/templates/app/x.ts` with
    `repo_root = root`.
  - `test_switching_active_issue_keeps_scope` (acceptance 2): add scope, `bind_session` to another issue, the
    binding still has `scope` and the templates edit still passes.
  - `test_umbrella_in_subproject_context_covers_child`: parent in `webapp` with `children: [templates/app:feat--tpl]`,
    no session scope; both gates pass (root cause 1).
  - Negative, gate not weakened (one test each):
    `test_unscoped_sibling_subproject_still_denied` (`api/src/s.py`, no scope, no umbrella: both gates return a
    message containing `[gate: require-active-issue]` resp. `[gate: subproject-boundary]`),
    `test_closed_scope_issue_covers_nothing` (scope issue set to `status: done`: both gates deny the templates edit),
    `test_scope_path_does_not_bypass_subproject_boundary` (scope path `api/src`: `check_active_issue` None,
    `check_subproject_boundary` returns the boundary message).
  - `test_denial_messages_name_session_scope_command`: both denial messages contain `along session scope add`.
  - `test_binding_with_only_scope_is_kept`: `clear` of slug via `_save_or_drop_binding` keeps the file when
    `scope` is non-empty, removes it once `clear_session_scope` empties it.
  - Containment: `test_session_scope_never_narrows_containment` (no `write_scope` on the bound issue:
    `containment.build_policy(root, ...).can_write(<root>/other/a.py)` stays True after a scope is added) and
    `test_session_scope_extends_declared_write_scope` (bound issue `write_scope: [webapp/src]`: the scope issue ctx
    `webapp/templates/app/x.ts` becomes writable).
  - Fixture rules: `Workspace` already patches `os.environ` with `CLEAN_ENV` (clear=True) and uses
    `tempfile.mkdtemp`; set `ALONG_HOME` to a temp dir in `CLEAN_ENV` if the class does not; never this repo's `.along/`.
- `tests/test_session_scope_cli.py` (new; temp repo with root + `webapp` contexts like `Workspace`,
  `mock.patch.dict(os.environ, {"ALONG_SESSION_ID": "test-key", "ALONG_HOME": <tmp>}, clear=True)`, stdout/stderr
  captured with `contextlib.redirect_stdout` / `redirect_stderr`):
  - `test_scope_round_trip`: `add webapp:feat--tpl`, `add webapp/docs`, `show` lists both, `remove webapp/docs`,
    `clear` returns exit 0 each and `load_session_scope` matches after each call.
  - `test_add_marks_issue_in_progress_without_rebinding`: scope issue `status: open` becomes `in-progress`; the
    binding `slug` is still the bound issue; trace of the bound issue contains `session scope add`.
  - `test_bad_ref_exits_2` (unknown issue key and a ctx without `.along/`) and `test_missing_session_id_exits_2`
    (env without `ALONG_SESSION_ID`): exit 2, stderr starts with `[Error]`.

### Step 5: Docs
**Files**: `docs/topic--session-lifecycle.md`, `docs/topic--runtime-hooks-and-gates.md`, `docs/topic--cli-reference.md`,
`skills/along-init/protocol-reference.md`
- Describe session scope versus issue `write_scope` versus umbrella issues, and the new command. The core
  protocol block in `AGENTS.md` is not changed (Decisions taken, D2). Then `along kb-sync`.

## Verification Plan
- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_subproject_model.py tests/test_session_scope_cli.py tests/test_subproject_and_team_gates.py tests/test_workspace_containment.py tests/test_plan_scope.py -q`
- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_autonomous_gate_profile.py -q` (bindings and Stop path share `session.py`)
- `along sanitize`, `along lint`, `python scripts/along_kb_sync.py --check`

## Commands (in order)
1. After Step 1: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_subproject_model.py -q` -> the
   storage tests (`test_switching_active_issue_keeps_scope`, `test_binding_with_only_scope_is_kept`) pass.
2. After Step 2: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_subproject_model.py tests/test_subproject_and_team_gates.py tests/test_workspace_containment.py tests/test_plan_scope.py -q` -> all pass, no existing test changed.
3. After Step 3: `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_session_scope_cli.py -q` -> pass.
4. `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_autonomous_gate_profile.py -q` -> pass.
5. After Step 5: `python scripts/along_kb_sync.py --check` -> exit 0.
6. `along lint scripts/alongkit/session.py scripts/alongkit/hooks/predicates.py scripts/alongkit/hooks/containment.py scripts/alongkit/commands/session.py tests/test_subproject_model.py tests/test_session_scope_cli.py docs/topic--session-lifecycle.md docs/topic--runtime-hooks-and-gates.md docs/topic--cli-reference.md skills/along-init/protocol-reference.md` -> no findings.
7. `along sanitize` -> no findings.

## Definition of done
- [x] Ticket "Test: parent and nested-subproject edits pass without a gate denial in one session":
  `test_parent_and_nested_subproject_edits_pass_in_one_session` and
  `test_umbrella_in_subproject_context_covers_child` pass.
- [x] Ticket "Test: switching the active issue keeps the write scope": `test_switching_active_issue_keeps_scope` passes.
- [x] Gates not weakened: the three negative tests and `test_session_scope_never_narrows_containment` pass.
- [x] `along session scope add|remove|show|clear` works (`tests/test_session_scope_cli.py` passes) and is in `docs/topic--cli-reference.md`.
- [x] Ticket "Automated tests passing": every command in "Commands (in order)" passes.
- [x] Docs updated, `along kb-sync --check` clean, `along lint` and `along sanitize` clean.

## Decisions taken
- D1 `along session scope add <ctx>:<key>` marks a not-yet-started scope issue `in-progress` itself (same
  front-matter update as `along start`, no rebinding, recorded in the bound issue's trace). (default, operator may override)
- D2 Session scope is NOT mentioned in the core `AGENTS.md` gate line; only in the `PROTOCOL.md` reference
  (`skills/along-init/protocol-reference.md`) and docs; the gate messages carry the hint. (default, operator may override)
- D3 Scope paths cover require-active-issue only; subproject-boundary needs an in-progress issue of that context.
  (default, operator may override)

## Do not
- Do not change `bind_session`, `unbind_slug` or the plan-approval logic; do not give scope issues their own plan gate.
- Do not change the core protocol block in `AGENTS.md` or `skills/along-init/` templates other than `protocol-reference.md`.
- Do not hand-edit projections (`.along/ISSUES.md`, `docs/INDEX.md`); use `sync_issues_board` / `along kb-sync`.
- Do not edit existing tests or fixtures to make them pass; a red existing test is a defect of this change.
- Do not touch files of other tickets' plans beyond the functions listed here (Order 2 owns the `bind_session`
  carry branch, Order 3 owns `containment.touched_paths`, Order 13 owns the ledger error helpers).
- Do not read or write the real `~/.along` or this repo's `.along/` in tests.

## Requirement -> Step map
| Requirement | Steps |
| :--- | :--- |
| REQ-1 one session declares a scope covering a parent issue and a nested subproject issue | 1, 2, 3, 4 (`test_parent_and_nested_subproject_edits_pass_in_one_session`, `test_umbrella_in_subproject_context_covers_child`) |
| REQ-2 switching the active issue keeps the scope | 1, 4 (`test_switching_active_issue_keeps_scope`) |
| Acceptance: automated tests pass | 4, Verification Plan |

## Risks & Edge Cases
- Weakening subproject-boundary: limited by requiring an in-progress issue in each covered context; negative tests
  guard it.
- Slug collisions across contexts: scope entries are context-qualified, so `_subproject_issue_ok` compares the
  context path, not only the bare slug.
- `session.unbind_slug` (~681, called on wrap ~2293) deletes the whole binding file of the wrapped bound issue, so
  the session scope ends with the bound issue; that is a session end, not a switch (REQ-2 unaffected). Documented.
- Worktrees: `binding_root` of a worktree is its own top; scope paths are relative to it, so they resolve inside
  the worktree.
- Plan-granted `write_scope` (`session.py` ~1707-1742) keeps working; session scope only extends it.

## Open questions for the operator
- None left open; see "Decisions taken" (D1, D2, D3).
