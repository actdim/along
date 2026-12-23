# Plan: pin ~ in the destructive-command test

Issue: `bug--destructive-test-home-dependent`.
Execution Mode: Direct (one test file).

## 1. Facts (2026-12-23)
`_target_problem` uses `os.path.expanduser`; a `~` under the temp dir is treated as a temp path and passes. The test's `rm -rf ~` subtest therefore depends on the process's `HOME`/`USERPROFILE`.

## 2. Steps
1. In `test_outside_the_repository_is_held`, wrap the subtests in `mock.patch.dict(os.environ, {"HOME": self.outside, "USERPROFILE": self.outside})`. `self.outside` is already outside both the repository and the temp dir and is never created (the check is by path).
2. Add a regression test that sets `HOME`/`USERPROFILE` to a folder inside the temp dir before the same check, proving the pinned case no longer reads the ambient value (the outside case is held regardless of what was set before).

## 3. Verification
Module green alone; full suite green.

## 4. Risks
None: test-only change; the gate code is unchanged.
