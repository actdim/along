# Living Plan: bug--xdist-bootstrap-project-env

Issue: [bug--xdist-bootstrap-project-env](../bug--xdist-bootstrap-project-env.md)
Execution Mode: Direct
Verify Policy: targeted tests (tests/test_update_and_hooks_hardening.py standalone and xdist), full repo test suite, sanitize, gates check

## Goals & Requirement Mapping
- **REQ-1**: Make `TestUpdateAndHooksHardening.test_ensure_project_env_reexecs_through_uv_project` and `test_ensure_project_env_returns_when_it_cannot_or_need_not_help` (`tests/test_update_and_hooks_hardening.py`) hermetic regardless of worker `sys.argv[0]` values under `pytest-xdist` (`-n=auto`).

## Steps
1. Update `_run_ensure_project_env` and its test methods in `tests/test_update_and_hooks_hardening.py`
   - Patch `sys.argv` in `_run_ensure_project_env` (defaulting to `[os.path.abspath(__file__)]`, overridable via an `argv` argument) so `bootstrap.ensure_project_env` does not return early when `pytest-xdist` sets `sys.argv[0] == "-c"`.
   - Add an explicit assertion in `test_ensure_project_env_returns_when_it_cannot_or_need_not_help` verifying that `argv=["-c"]` returns `command=None` cleanly.
2. Verify standalone, parallel xdist, and full test runs
   - Run `python .along/scripts/test.py tests/test_update_and_hooks_hardening.py -q`.
   - Run `python .along/scripts/test.py tests/test_update_and_hooks_hardening.py -n=auto -q`.
   - Run full suite `python .along/scripts/test.py -n=auto -q`.
   - Check off Acceptance Criteria in `.along/ISSUES/bug--xdist-bootstrap-project-env.md`, verify `along sanitize` / `along gates check`, and wrap/commit cleanly.
