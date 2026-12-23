# Plan: bug--ci-python-docker-tests-red

Execution Mode: Direct (fixes are small and independent; mostly tests, two one-line engine guards)

## Evidence (run 51381183537 on `25fba002`, `gh run view --log-failed`)

Failures per cell (U = ubuntu, W = windows):

| # | Test | Cells | Cause |
| :--- | :--- | :--- | :--- |
| 1 | `test_runner_antigravity.py::TestCliDispatchAntigravity::test_along_run_fails_fast_on_missing_issue` | all 6 | runtime preflight runs before the issue check; CI has no `antigravity`/`agy` on PATH |
| 2 | `test_pipeline_orchestrator.py::TestPipelineOrchestratorEngine::test_checkpoint_pause_and_resume_from_stage` (`1 != 3`) | all 6 | `Orchestrator._preflight_roles` calls the real `preflight_runtime`; stderr: `Execution runtime 'claude' binary 'claude' was not found on PATH` |
| 3 | `test_webdev_orchestrator_e2e.py::...autonomous_fail_fast` (`'scaffold' != 'verify_browser'`) | all 6 | same preflight on a role whose binary is not covered by the test's `shutil.which` mock |
| 4 | `test_gates_traceability.py::TestStopUntracedChanges::test_other_session_write_excused_after_it_starts_a_new_turn` | all 6 | not reproduced locally (passes at HEAD, also with a stripped env); suspect: B's write and B's next prompt get the same timestamp on a fast runner, so the write is not "before B's new turn" |
| 5 | `test_parallel_closeout.py::...test_closeout_leaves_foreign_protocol_and_history_lines` | U x3 | `closeout.protocol_reference_safe` does not see the dirty source on Linux (path key / realpath / `ls-files` mismatch - to confirm) |
| 6 | `test_wrap_engine_writes.py::TestForeignStateStaysOut::test_protocol_reference_stays_out_when_its_source_is_dirty` | U x3 | same as 5 |
| 7 | `test_pipeline_orchestrator.py::TestRunnerUpgrades::test_opencode_windows_multiline_prompt_file_and_cleanup` (`subprocess has no attribute CREATE_NEW_PROCESS_GROUP`) | U x3 | test patches `alongkit.runner.opencode.os.name` = the shared `os` module, so `proc.spawn_group_kwargs` takes the Windows branch on Linux |
| 8 | `test_doctor_git_budget.py::DoctorGitBudgetTests::test_budget_circuit_breaker` (`0 != 3`) | U x3 | `proc._resolve_cmd` resolves via `shutil.which` only on Windows; on Linux Popen gets bare `git`, so `_fake_git_spawns` (matches argv[0] dir == shim dir) counts 0 |
| 9 | `test_cli_argparse.py::...test_documented_concrete_invocations_parse_cleanly` for `along inference launch opencode --model local-m -- --print-logs` (exit 2) | 3.11 x2 | test feeds the whole argv to the parser; `_handle_launch` splits at `--` first. Python 3.11 argparse rejects `--print-logs` after `--` (3.12+ accepts) |
| 10 | `test_hostconfig.py::TestHostContainmentValidation::test_valid_containment_and_per_repo_containment` | W 3.13 | Python 3.13 `os.path.isabs("/opt/specs")` is False on Windows (rooted, no drive); `_is_abs_or_tilde` rejects it |
| 11 | runner `[Error] Leak check: 1 temp directory created through tests/hermetic.py were not removed` | W 3.13 | likely a follow-on of 10 or a Windows file lock; recheck after 10 |
| D | `docker`: `RUN along --version` -> `Unknown command: '--version'` | docker | `along_exec.py` has no `--version`; owned by `bug--dockerfile-version-check-fails` (plan approved) |

Locally green because the dev machine has `claude` and `agy` on PATH and runs only Windows with
the project venv's single Python version (5-8 are Linux-only, 9 is 3.11-only, 10 is Windows 3.13-only). Reproduced 1-3 locally with
`env -i` (stripped PATH, empty HOME) on a `git archive HEAD` snapshot.

## Steps

1. Wait for `bug--stop-hook-uncommitted-false-positives` (another session has uncommitted edits in
   `scripts/alongkit/closeout.py`, `hooks/turnstate.py`, `hooks/predicates.py`); start from its commit.
2. Runtime-binary independence (1-3): in the tests, make the runtime binary resolvable hermetically
   (a fake `claude` / `antigravity` shim on a test PATH, or patch `service_config.resolve_runner_binary`)
   instead of relying on the host PATH. For 1 also decide the order: issue check before runtime
   preflight in `commands/ops.py` (`along run antigravity`) - the message the test expects is the
   better UX; change the engine only if the issue check is cheap and side-effect free.
3. (7) Test: patch the runner's platform check narrowly (not the global `os.name`), and harden
   `proc.spawn_group_kwargs` with `getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200)`.
4. (8) Test: count spawns by `os.path.basename(argv[0])` resolving to the shim (or `shutil.which` the
   argv[0] under the patched PATH) so it works without Windows-only resolution.
5. (9) Test: split documented commands at `--` before `parse_args`, mirroring `_handle_launch`.
6. (10) Engine: `_is_abs_or_tilde` accepts rooted POSIX-style paths (`/x`) on Windows as before 3.13
   (`os.path.isabs(s) or s.startswith(("/", "\\"))`); recheck the leak (11).
7. (5, 6) Reproduce on Linux (`docker run python:3.12` with the repo mounted, run the two tests),
   fix the path comparison in `protocol_reference_safe`; add a unit test for the key comparison.
8. (4) Reproduce on Linux and under load; if it is timestamp equality, compare turn order by a
   monotonic sequence (or `<=`) and add a test that writes and prompts within one clock tick.
9. CI guard (REQ-2): add a hermetic-env assertion to the runner or a conftest fixture that strips
   `claude`/`agy`/`antigravity`/`opencode` from PATH for the suite, so host binaries can no longer
   hide a dependency locally.
10. Record the causes in the issue body; run `python .along/scripts/test.py`; push with
    `[ci: python, gates, dashboard-ui]`, then `gh workflow run tests.yml --ref main -f jobs="python gates dashboard-ui"`.
11. Docker: after `bug--dockerfile-version-check-fails` lands, run `-f jobs=docker`; file a follow-up if still red.

## Verify policy
- Local: full suite via `python .along/scripts/test.py`, plus the 9 tests under a stripped env and in a Linux container.
- Remote: the manual Tests run above green on all six python cells.

## Out of scope
- `ast.Str` DeprecationWarning in `gates.py:451` (not failing).
