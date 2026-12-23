# Plan: wrap and closeout require an approved plan

## Execution Mode
Direct

Two source files (`lifecycle.py`, `closeout.py`) plus tests.

## Facts verified in code
- `scripts/alongkit/lifecycle.py` `execute_wrap` (line ~1863): the only plan check is
  `has_blackboard and not session.plan_recorded(repo_root, clean_slug)` -> "no plan recorded".
  `plan_recorded` = plan is not the scaffold (`session.py:1818`). Approval is never read.
- `scripts/alongkit/closeout.py` (line ~361): `plan = has_blackboard and session.plan_recorded(ctx, slug)`;
  reason "no plan recorded"; result key `plan_recorded`.
- Approval sources in `session.py`:
  - `issue_plan_state(repo_root, slug)` -> `ready` (plan_status approved + approval event
    logged in `plan-approvals.jsonl` + plan present), `unconfirmed` (front matter says
    approved, no event: hand-edited), `needs-approval`, `needs-rework`, or None.
  - blackboard `state.json` `plan_approved` (set by `approve_plan`, ExitPlanMode path
    `update_state(..., plan_approved=True)`), read by `is_plan_approved`.
  - `is_plan_approved` itself is session-scoped (returns False for a session not bound to the
    slug, `bug--commit-blocked-after-wrap`), so it is wrong for wrap, which may run from a
    later session.
- `wrap` runs the denial check only for `status in entities.DELIVERED_ISSUE_STATUSES`; the same
  condition fits the plan check (REQ-4).
- `--force-reason` handling: `_force_allowed()` / `forced.append(...)` pattern, used by each check.
- Tests that wrap with a recorded but unapproved plan and will start failing:
  `tests/test_lifecycle_wrap.py` setUp (`session.record_plan(...)`, line ~56) and
  `_git_fixture_with_issue_plan`; likely `tests/test_session_wrap_partial.py`,
  `tests/test_parallel_closeout.py`. They need an approval in their fixture: this issue is
  about exactly that behaviour, so changing those fixtures is in scope.

## Steps

### Step 1: one helper (`session.py`)
```python
def plan_approved_for_close(repo_root: str, slug: str) -> bool:
    """The issue's plan was approved through a recorded approval, by any session."""
    st = load_state(repo_root, slug) or {}
    return bool(st.get("plan_approved")) or issue_plan_state(repo_root, slug) == PLAN_READY
```
No session key: an approval given in an earlier session still counts at wrap.
`unconfirmed` does not count (front matter alone never approves).

### Step 2: wrap check (`lifecycle.py`, right after the "no plan recorded" block)
```python
if has_blackboard and status in entities.DELIVERED_ISSUE_STATUSES \
        and session.plan_recorded(repo_root, clean_slug) \
        and not session.plan_approved_for_close(repo_root, clean_slug):
```
Without `--force-reason`: `_check_failed()`, print
`[Error] Wrap aborted: the plan of '<slug>' is not approved (plan_status: <value>). Show it to
the user and run 'along plan approve <slug>' after their yes, or pass --force-reason "..."`,
return 2. With it: `_force_allowed()` and `forced.append("Wrapped with an unapproved plan: ...")`.

### Step 3: closeout (`closeout.py`)
After the "no plan recorded" reason: when the plan is recorded and
`not session.plan_approved_for_close(ctx, slug)`, append `"plan not approved"`; add
`"plan_approved": <bool>` to the result dict next to `plan_recorded`.

### Step 4: tests
- `tests/test_lifecycle_wrap.py`: fixtures approve after `record_plan`
  (`session.update_state(root, slug, plan_approved=True)` or the module's existing approve
  helper). New tests:
  - recorded, unapproved -> exit 2, stderr names "not approved";
  - same with `--force-reason` -> wraps, reason in the session log forced list;
  - `plan_status: approved` in front matter without an approval event -> still refused;
  - closing as `cancelled` with an unapproved plan -> not refused.
- `tests/test_parallel_closeout.py`: closeout verdict lists "plan not approved".
- Fix the other fixtures that fail for this reason only.

### Step 5: docs
`docs/topic--cli-reference.md` (wrap section) and `docs/topic--runtime-hooks-and-gates.md`:
one sentence each that wrap and closeout require an approved plan.

### Step 6: verify
`python .along/scripts/test.py`.

## Risks
- Existing open issues with a recorded, never-approved plan cannot be wrapped without
  `along plan approve` or `--force-reason`. Intended.
