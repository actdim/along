# Plan: one session scope across a parent issue and a nested subproject issue

Execution Mode: Role-Based
Order: 24
Depends on: none functionally. Shares `scripts/alongkit/hooks/predicates.py` with Orders 2-6, `scripts/alongkit/hooks/containment.py` with Order 3 (`bug--containment-grep-regex-as-path`) and `scripts/alongkit/session.py` with Order 12 (`bug--worktree-lifecycle-context-gaps`); rebase after them. No config keys (nothing for Orders 7/8).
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

### Step 1: Session scope storage
**Files**: `scripts/alongkit/session.py`
- `SessionScope` (dataclass: `issues`, `paths`), `load_session_scope(repo_root, key)`,
  `add_session_scope(repo_root, key, entry)`, `remove_session_scope(...)`, `clear_session_scope(...)` working on
  `binding["scope"]` through `load_binding` / `save_binding` (~408-426). Entries are normalized to posix paths
  relative to `binding_root` and deduplicated; issue refs are validated with `entities.parse_key`.
- `scope_issue_contexts(repo_root, key) -> List[Tuple[str, str]]`: absolute context and slug of each scope issue
  whose front matter says `in-progress`.
- `_save_or_drop_binding` keeps a binding with a non-empty `scope`. `bind_session` needs no change beyond a test
  proving `scope` survives a rebind.

### Step 2: Gates read the session scope
**Files**: `scripts/alongkit/hooks/predicates.py`, `scripts/alongkit/hooks/containment.py`
- `_subproject_issue_ok`: true when `context_root` is the context of an in-progress scope issue; umbrella lookup via
  `session.resolve_bound` (root cause 1) with `_children_in_context` evaluated against the bound context and
  `repo_root`.
- `_bound_scope_covers`: also true for a target inside a scope path or a scope issue context.
- Hints in the two gate messages.
- `containment.issue_scope`: when `scope` is non-empty after reading the bound issue, append scope paths and scope
  issue contexts (canonicalized against `binding_root`).

### Step 3: CLI
**Files**: `scripts/alongkit/commands/session.py`
- `scope` subparser and handler per Design; `show` prints the bound issue, each scope entry and whether it is active
  (issue in-progress / path exists); usage line added to the help text (~180-186).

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
  - Negative, gate not weakened: `api/src/s.py` (no scope, no umbrella) is still denied by both gates; a scope
    issue moved to `done` covers nothing; a scope path inside `api` passes require-active-issue but not
    subproject-boundary.
  - Containment: with no `write_scope` on the bound issue, `build_policy(...).can_write` stays true for
    `root/other/a.py` after a session scope is added (no new narrowing); with a `write_scope`, the scope issue
    context becomes writable.
- `tests/test_session_scope_cli.py`: `along session scope add/show/remove/clear` round trip through
  `handle_session_command` with a fixed `ALONG_SESSION_ID`, temp repo, `mock.patch.dict(os.environ, ..., clear=True)`;
  `add` marks the scope issue in-progress without changing the binding's `slug`; bad ref and missing session id
  exit 2.

### Step 5: Docs
**Files**: `docs/topic--session-lifecycle.md`, `docs/topic--runtime-hooks-and-gates.md`, `docs/topic--cli-reference.md`,
`skills/along-init/protocol-reference.md`
- Describe session scope versus issue `write_scope` versus umbrella issues, and the new command. The core
  protocol block in `AGENTS.md` is not changed (see open question). Then `along kb-sync`.

## Verification Plan
- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_subproject_model.py tests/test_session_scope_cli.py tests/test_subproject_and_team_gates.py tests/test_workspace_containment.py tests/test_plan_scope.py -q`
- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_autonomous_gate_profile.py -q` (bindings and Stop path share `session.py`)
- `along sanitize`, `along lint`, `python scripts/along_kb_sync.py --check`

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
- Should `along session scope add <ctx>:<key>` mark a not-yet-started scope issue `in-progress` itself? Proposed
  default: yes (same front-matter update as `along start`, no rebinding, recorded in the bound issue's trace).
- Mention session scope in the core `AGENTS.md` gate line for subproject-boundary? Proposed default: no, only in
  `PROTOCOL.md` reference and docs, to keep the core block short; the gate messages carry the hint.
