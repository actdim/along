# Plan: Bounded git subprocesses in `along doctor`

Execution Mode: Direct
Order: 14
Depends on: debt--unified-repo-config-yaml (Order 8) lands first in `commands/doctor.py`; this plan rebases on it
Touches: scripts/alongkit/proc.py, scripts/alongkit/commands/doctor.py, tests/test_doctor_git_budget.py (new)

## Problem & Root Cause (verified in code)

- No git subprocess reached from `along doctor` has a timeout:
  - Direct calls in `commands/doctor.py::handle_doctor_command()` (~446-945): `config --local --get
    push.followTags` (~547), `remote get-url origin` (~555), `ls-remote --tags origin` (~557, NETWORK),
    `for-each-ref` (~567), `log --grep` (~584), one `tag -l` per release commit (~596), and in the user-pack
    block `remote get-url` / `status --porcelain` (~789, ~793). `_doctor_runtime_checks()` calls
    `config --get core.symlinks` (~173).
  - Indirect calls through helpers that use `proc.run_capture(["git", ...])` with no timeout:
    `closeout.closeout_status()` -> `_git_text(..., "status", "--porcelain", "-z", "-uall")`
    (`closeout.py` ~38-40, ~60), which recurses into every submodule; `gitgates.tracked_diagnostics()` ->
    `ls-files -z` (`gitgates.py` ~620-628, ~419-422); `merge.status()` / `protection_status()`
    (`merge.py` ~179, ~488, ~500, ~600); `lifecycle.empty_untracked_root_dirs()` (`lifecycle.py` ~809, ~826);
    `worktree.list_worktrees()` (`worktree.py` ~598); `runtime.runtime_report()` (`runtime.py` ~532, ~603).
- `proc.git()` (`proc.py` ~331) and `proc.run_capture()` (~105) accept `timeout=None` and default to
  "wait forever". `git ls-remote` against a remote that needs credentials can block on a credential prompt
  (no `GIT_TERMINAL_PROMPT=0`), and `git status` in a monorepo walks every submodule.
- A "detected dubious ownership" failure inside a submodule is fast, but it makes the parent `git status`
  fail; today the result is silently treated as "no output" (`_git_text` returns `None`), so doctor gives
  no diagnostic.
- Secondary hang risk in the timeout path itself: `run_capture()` (~189-201) calls `proc.kill()` then
  `proc.communicate()` WITHOUT a timeout. On Windows `kill()` ends only `git.exe`; a grandchild
  (`git-remote-https`, a submodule `git status`, a credential helper) keeps the pipes open, so
  `communicate()` blocks indefinitely even after the timeout fired.

## Design / Decisions

1. One mechanism for every git call doctor makes, direct or through helpers: a git budget in `proc`.
   - `proc.GitBudget(timeout=5.0, max_timeouts=3)` plus context manager `proc.git_budget(...)`, kept in a
     `contextvars.ContextVar` (default `None`, so nothing changes outside doctor).
   - While a budget is active, `run_capture()` applies it to commands whose executable basename is `git`
     (`git`, `git.exe`): `timeout = budget.timeout` when the caller passed none (an explicit smaller timeout
     wins), and child env adds `GIT_TERMINAL_PROMPT=0` and `GCM_INTERACTIVE=never` (no credential prompt).
   - After `max_timeouts` timeouts, further git calls return immediately with `Result(cmd, 124, "",
     "skipped: doctor git budget exhausted")` instead of spawning (circuit breaker). Worst case for git is
     then about `max_timeouts * timeout` plus fast failures: bounded (REQ-2).
   - Every timed-out or "dubious ownership" result is recorded in `budget.failures` as
     `{cmd, cwd, kind: "timeout" | "dubious-ownership" | "skipped", path}`; `path` comes from git's
     message `detected dubious ownership in repository at '<path>'`.
   - Why not thread `timeout=` through each helper: eight modules (closeout, gitgates, merge, lifecycle,
     worktree, runtime, doctor, proc) with their own callers outside doctor; the budget keeps the change
     scoped to the doctor run and to two files.
2. Fix the timeout path of `run_capture()`: after `proc.kill()`, call `communicate(timeout=2.0)`; if that
   also times out, `kill_process_tree(proc, grace=0.5)` (exists, `proc.py` ~453) and return the 124 result
   with empty output. This benefits all callers that already pass `timeout=` and is the only behavior change
   outside a budget (only on an already-failed path).
3. Doctor wiring with minimal diff (so it rebases cleanly on Order 8, which edits the `verify.scopes`
   block ~816-840, the profile warning ~891, the nested-context message ~706-708 and the host-config
   checks in `_doctor_host_config_checks()`):
   - Rename the existing `handle_doctor_command()` to `_doctor_main()` (one line) and add a new
     `handle_doctor_command(repo_root, args)` that runs `_doctor_main()` inside
     `proc.git_budget(timeout=DOCTOR_GIT_TIMEOUT)`. Callers (`along_exec.py` ~29/~332,
     `commands/__init__.py` ~20/~53) keep the same name.
   - Insert ONE call `warnings = _doctor_git_budget_report(warnings)` just before the
     `Doctor Summary` print (~944). It prints a `--- Git subprocesses ---` section: `[OK] All git
     subprocesses finished within 5s.` or one `[WARN]` per failure: timeout (`git <args> in <cwd> timed out
     after 5s; result skipped`), dubious ownership (`git refused '<path>': detected dubious ownership. Fix
     the owner, or run: git config --global --add safe.directory '<path>'`), and one line for skipped calls.
   - Doctor functions touched: `handle_doctor_command` (renamed to `_doctor_main`, new thin wrapper),
     new `_doctor_git_budget_report`, and the summary line area of `_doctor_main`. No change to
     `_doctor_runtime_checks`, `_doctor_host_config_checks`, or the config-validation blocks.
4. `DOCTOR_GIT_TIMEOUT = 5.0` (ticket: 3-5 s; 5 s gives `ls-remote` over a slow network a chance).
   Override for tests and slow machines via the env var `ALONG_DOCTOR_GIT_TIMEOUT` (seconds, float,
   clamped 0.1-60). No config key (settled config model: no new repo keys before Order 8; a host key is not
   needed for a diagnostic knob).
5. Out of scope, reported as follow-ups if seen: non-git slow steps (`along_graph_check.run_graph_check`,
   `webdev.cft.status`, the `os.walk` for doc routing ~919 that also descends into submodules).

## Steps

### Step 1: Bounded kill in `run_capture()`
**Files**: `scripts/alongkit/proc.py`
- In the `except subprocess.TimeoutExpired` branch (~189-201): `proc.kill()`, then
  `proc.communicate(timeout=2.0)`; on a second `TimeoutExpired`, `kill_process_tree(proc, grace=0.5)` and
  use empty output; keep returncode 124 and the `timed out after {timeout}s` stderr text.

### Step 2: Git budget in `proc`
**Files**: `scripts/alongkit/proc.py`
- Add `GitBudget` dataclass (`timeout`, `max_timeouts`, `failures: List[dict]`, `timeouts: int`),
  `_GIT_BUDGET: ContextVar[Optional[GitBudget]]`, `git_budget(timeout, max_timeouts=3)` context manager,
  `active_git_budget()`.
- In `run_capture()` (~105), BEFORE `_resolve_cmd()` (~97, which on Windows replaces `cmd[0]` with the
  `shutil.which()` path, e.g. `...\git.cmd` for the test shim): detect git with
  `_is_git_cmd(cmd)` = `isinstance(cmd, (list, tuple)) and cmd and
  os.path.splitext(os.path.basename(str(cmd[0])))[0].lower() == "git"` (matches `git`, `git.exe`, `git.cmd`;
  `shell=True` string commands are never budgeted). If a budget is active: exhausted -> return the skipped `Result` (record `skipped`);
  else set the effective timeout and `child_env(extra={"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE":
  "never"}, base=env)`.
- After the result is built: `budget.observe(cmd, cwd, result)` records timeouts (returncode 124) and
  `dubious ownership` (regex on stderr, captures the path).
- `proc.git()` needs no change: both its calls go through `run_capture()`.

### Step 3: Doctor wrapper and report
**Files**: `scripts/alongkit/commands/doctor.py`
- `DOCTOR_GIT_TIMEOUT` constant + `_doctor_git_timeout()` reading `ALONG_DOCTOR_GIT_TIMEOUT`.
- Rename `handle_doctor_command` -> `_doctor_main`; new `handle_doctor_command()` wraps it in
  `with proc.git_budget(timeout=_doctor_git_timeout()):` and returns its return value.
- New `_doctor_git_budget_report(warnings) -> int` as described in Design 3; call it before the summary.
- Update the help text (~448) with one line: "git subprocesses are bounded (ALONG_DOCTOR_GIT_TIMEOUT,
  default 5s)".

### Step 4: Tests
**Files**: `tests/test_doctor_git_budget.py` (new). Hermetic: temp repo, `ALONG_HOME` temp dir, a fake
`git` placed first on `PATH` (a Python script plus a `git.cmd` shim on Windows) whose behavior is chosen by
an env var: `sleep` (sleeps 30 s, spawns a sleeping child that inherits stdout to reproduce the pipe hang),
`dubious` (prints `fatal: detected dubious ownership in repository at '<tmp>/sub'`, exit 128), `count`
(appends to a marker file and exits 0).
- `test_budget_times_out_git_and_returns`: `sleep` mode, budget 0.5 s -> `run_capture(["git", "status"])`
  returns 124 in under 5 s, including the grandchild-holds-pipe case (Step 1).
- `test_budget_circuit_breaker`: after 3 timeouts the 4th call is not spawned (marker count) and is
  recorded as `skipped`.
- `test_dubious_ownership_is_reported`: `dubious` mode -> `_doctor_git_budget_report()` prints the
  `safe.directory` hint with the path and returns `warnings + 1` (acceptance: "reported").
- `test_no_budget_no_change`: outside a budget `run_capture(["git", ...])` keeps `timeout=None` semantics
  and the caller's env (no `GIT_TERMINAL_PROMPT` injected).
- `test_doctor_finishes_with_hanging_git`: `sleep` mode, `ALONG_DOCTOR_GIT_TIMEOUT=0.3`,
  `handle_doctor_command(repo, [])` with `_doctor_runtime_checks`, `_doctor_webdev_checks` and the
  graph check patched to no-ops; returns within a bound (assert < 30 s) and prints the git section
  (acceptance: "doctor exits", REQ-2).
- A real submodule with foreign ownership cannot be created hermetically without admin rights; the fake git
  reproduces git's exact message, which is what doctor parses. Note this in the test docstring.
- Fixture details: class `DoctorGitBudgetTests(unittest.TestCase)`; `setUp` creates `self.tmp = tempfile.mkdtemp(prefix="along-doctor-git-")`
  with `repo/` (holding `.git/` and `.along/ISSUES/`), `home/` (used as `ALONG_HOME`) and `bin/` (the fake git:
  `bin/fake_git.py` plus `bin/git.cmd` = `@"<sys.executable>" "%~dp0fake_git.py" %*` on Windows, or `bin/git` with a
  `#!<sys.executable>` shebang and mode 0o755 on POSIX). Patch `os.environ` with
  `mock.patch.dict(os.environ, {"PATH": bin + os.pathsep + os.environ["PATH"], "ALONG_HOME": home, "FAKE_GIT_MODE": <mode>, "FAKE_GIT_MARKER": <tmp>/calls.txt}, clear=False)`.
  `tearDown`: `shutil.rmtree(self.tmp, ignore_errors=True)`. The fake git writes its child's PID nowhere outside `self.tmp`.
- Assertions per test: `test_budget_times_out_git_and_returns` - `res.returncode == 124`, elapsed `< 5.0`,
  `budget.failures[0]["kind"] == "timeout"`. `test_budget_circuit_breaker` - marker file has 3 lines after 4 calls,
  the 4th result has `returncode == 124` and stderr `"skipped: doctor git budget exhausted"`, last failure kind
  `"skipped"`. `test_dubious_ownership_is_reported` - captured stdout contains `safe.directory` and the `<tmp>/sub`
  path, return value `== warnings_in + 1`. `test_no_budget_no_change` - with `mock.patch.object(subprocess, "Popen", wraps=subprocess.Popen)`
  the call kwargs have no `GIT_TERMINAL_PROMPT` in `env` and `proc.active_git_budget() is None`.
  `test_doctor_finishes_with_hanging_git` - elapsed `< 30`, stdout contains `--- Git subprocesses ---`.

## Verification Plan

- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_doctor_git_budget.py tests/test_config_cli.py tests/test_diagnostics_untracked.py tests/test_diagnostics_profiles.py tests/test_issue_drafts.py tests/test_parallel_closeout.py -q`
- Any test file that imports `handle_doctor_command` (found with `git grep -n handle_doctor_command tests`)
  joins the affected list.
- `along graph-impact` on `proc.run_capture` (core engine; the timeout-path change touches every caller
  that passes `timeout=`).
- Manual on the operator's monorepo with submodules: `along doctor` finishes and lists any submodule with
  dubious ownership.

## Requirement -> Step map

| Requirement | Steps |
| --- | --- |
| REQ-1 every doctor git subprocess has a short timeout and failure is a diagnostic | 2, 3, 4 |
| REQ-2 doctor finishes in bounded time with an unreadable submodule | 1, 2, 3, 4 |
| AC: dubious-ownership submodule is reported and doctor exits | 4 |

## Risks & Edge Cases

- `git status -uall` in a large monorepo can legitimately need more than 5 s; the closeout block then
  reports a timeout instead of the wrapped-issue list. That is the intended trade-off (bounded time); the
  warning names the env override.
- `GIT_TERMINAL_PROMPT=0` makes `ls-remote` against a private remote fail fast instead of prompting; doctor
  already treats a failed `ls-remote` as "skip the tag check".
- `ContextVar` is per thread/async context: doctor is single-threaded, so every helper call sees the budget.
- Merge with Order 8: both edit `handle_doctor_command`; this plan only renames the def line and adds one
  line before the summary, so a rebase conflict is at most those two lines.
- `kill_process_tree()` on Windows runs `taskkill /T /F` with its own 30 s timeout; only reached when the
  bounded `communicate()` failed.

## Commands (in order)

1. `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_doctor_git_budget.py tests/test_config_cli.py tests/test_diagnostics_untracked.py tests/test_diagnostics_profiles.py tests/test_issue_drafts.py tests/test_parallel_closeout.py -q`
   - expected: all pass (the three existing doctor callers `test_diagnostics_profiles.py:78`,
     `test_diagnostics_untracked.py:184`, `test_issue_drafts.py:211` keep working through the new wrapper).
2. `/along-graph-impact` on `proc.run_capture` - expected: no caller relies on `communicate()` blocking after a timeout.
3. `along lint scripts/alongkit/proc.py scripts/alongkit/commands/doctor.py tests/test_doctor_git_budget.py` - expected: clean.
4. `along sanitize` - expected: clean.
5. Manual (operator, optional): `along doctor` in the monorepo with submodules finishes and prints `--- Git subprocesses ---`.

## Definition of done

- [ ] REQ-1: while `along doctor` runs, every `git` call through `proc.run_capture()` / `proc.git()` has timeout 5 s
      (or `ALONG_DOCTOR_GIT_TIMEOUT`) and `GIT_TERMINAL_PROMPT=0`; each timeout / dubious-ownership / skip is printed as
      a `[WARN]` in `--- Git subprocesses ---` (`test_budget_times_out_git_and_returns`, `test_dubious_ownership_is_reported`).
- [ ] REQ-2: doctor finishes in bounded time with hanging git (`test_doctor_finishes_with_hanging_git`,
      `test_budget_circuit_breaker`).
- [ ] AC "a submodule with dubious ownership is reported, and doctor exits": `test_dubious_ownership_is_reported` and
      `test_doctor_finishes_with_hanging_git` pass.
- [ ] Outside doctor nothing changes (`test_no_budget_no_change`).
- [ ] AC "automated tests passing": command 1 green; lint and sanitize clean.

## Decisions taken

- D1 (operator decision 2026-12-18): 5 s per git call, skip the remaining git calls after 3 timeouts, override via
  `ALONG_DOCTOR_GIT_TIMEOUT` (float seconds, clamped 0.1-60).
- D2: the budget is applied in `along doctor` only; a later issue can reuse `proc.git_budget()`.
  (default, operator may override; accepted by the operator 2026-12-18)
- D3: no config key for the timeout, env var only. (default, operator may override)

## Do not

- Do not add `timeout=` parameters to `closeout`, `gitgates`, `merge`, `lifecycle`, `worktree` or `runtime`
  helpers; the budget covers them (Design 1).
- Do not touch the `verify.scopes` block, the profile warning, the nested-context message or
  `_doctor_host_config_checks()` in `commands/doctor.py`; those belong to debt--unified-repo-config-yaml (Order 8).
- Do not touch `_doctor_runtime_checks()` beyond what the budget does implicitly: debt--external-runtime-inspection-gaps
  (Order 15) edits that area next.
- Do not make the non-git slow steps (`run_graph_check`, `webdev.cft.status`, doc-routing `os.walk`) part of
  this change; file a follow-up issue if they hang.
- Do not edit existing doctor tests to make them pass; do not run a real `git ls-remote` against a network remote in tests.
- Do not hand-edit projections.
