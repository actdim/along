# Plan: commit staged deletions by path; drop the dead escalation chain

## Execution Mode
Direct

Two small, independent edits: one function in `scripts/along_commit.py`, one deletion in
`scripts/alongkit/hooks/escalation.py` plus its registration in `scripts/along_hook.py`.

## Steps

### Step 1: stage named deletions (`scripts/along_commit.py`, `--paths` branch)
Before `git add`, split the named paths: a path that exists in the working tree or the index
goes to `git add -A -- <paths>` (`-A` also stages a removal from disk); a path in neither is
accepted when `git diff --cached --name-only --diff-filter=D -- <path>` lists it (already
staged deletion) and is left out of `git add`. Any other path is passed to `git add` as
today, so git reports it (REQ-2). The named-staged set keeps every named path, so the
foreign-staged check does not count those deletions as foreign.

### Step 2: tests (`tests/test_along_commit*.py`, the module that drives `--paths`)
In a temp git repo: (a) `git rm tracked.txt`, then commit with `--paths tracked.txt` ->
committed, file gone from HEAD; (b) file deleted from disk only -> same; (c)
`--paths missspelled.txt` -> abort, git error text shown, index restored.

### Step 3: remove the dead escalation chain
Delete `route_escalation`, `record_escalation_outcome`, the handler registry and
`FileEscalationHandler` from `hooks/escalation.py` (module docstring updated), the
registration block in `along_hook.py`, and the tests that only exercise them
(`tests/test_autonomous_gate_profile.py`: `test_route_escalation_*`, `reset_escalation_handler`
calls). Grep `scripts/`, `tests/`, `docs/`, `skills/` for the names; fix docs that describe
hook-side routing (`docs/topic--runtime-hooks-and-gates.md` and others found).

### Step 4: verify
`python .along/scripts/test.py`; `along lint`; commit via `along commit`.

## Out of scope
- The escalation file transport and its users (ACP, daemon, Telegram).
