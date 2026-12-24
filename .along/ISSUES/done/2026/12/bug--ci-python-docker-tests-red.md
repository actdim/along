---
protocol: along
protocol_version: "4.9.1"
slug: ci-python-docker-tests-red
type: bug
status: done
completed: 2026-12-23
priority: high
created: 2026-12-23
updated: 2026-12-23
agent: claude-code
tags: [ci, regression]
blocked_by: []
related: [feat--ci-job-selection, bug--dockerfile-version-check-fails, debt--release-ci-precondition-skipped-jobs]
plan_status: approved
---

# Tests on GitHub fail in every python cell and in docker while the local suite is green

`.github/workflows/tests.yml` has been red since at least 2026-12-18. The last green run is on
commit `32a94228` (2026-12-07). In the latest full runs (for example run 51381183537 on `25fba002`):

| Job | Result | Failed step |
| :--- | :--- | :--- |
| `python`, all 6 cells (3.11, 3.12, 3.13 x ubuntu, windows) | failure | Test suite (`.along/scripts/test.py`) |
| `docker` | failure | Run Docker integration test |
| `gates` | success | - |
| `dashboard-ui` | success | - |

Locally (Windows, the project venv) the same suite passes: 2885 passed, 33 skipped on 2026-12-23.
The job logs need an authenticated `gh` (`gh run view <id> --log-failed`); the public API gives only
`Process completed with exit code 1`.

Likely causes to check first:
- `docker`: `bug--dockerfile-version-check-fails` (`RUN along --version` breaks the image build).
- `python`: a difference between CI and local runs - the CI step uses `uv run --no-project` with an
  explicit `--with` list (no project venv), no global Along install, a clean home directory and Linux;
  the runner's hermeticity check (`[Error] Hermeticity violation after parallel run`) exits 1 even when
  pytest is green, so a test that writes into the checkout fails CI only.

Since `feat--ci-job-selection`, jobs run only with a `[ci: ...]` marker or a manual run, so this stays
hidden on routine pushes; it blocks the release list `[ci: python, gates, dashboard-ui]`.

## Root causes (from `gh run view 51381183537 --log-failed`)

Not one regression: several independent defects that only CI's environment exposes (no agent CLIs
or global Along on PATH, Linux, Python 3.11 and 3.13, a fast runner).

| Failing test | Cells | Cause | Fix |
| :--- | :--- | :--- | :--- |
| `test_runner_antigravity::test_along_run_fails_fast_on_missing_issue` | all | runtime preflight needs `antigravity`/`agy` on PATH before the issue check | test passes `--binary <python>` |
| `test_pipeline_orchestrator::test_checkpoint_pause_and_resume_from_stage` | all | role preflight needs `claude` on PATH | test stubs `service_config.resolve_runner_binary` |
| `test_webdev_orchestrator_e2e::...autonomous_fail_fast` | all | `shutil.which` mock returned a path for `along` too, so the `scaffold` shell stage ran a global `along` instead of `along_exec.py` | stub resolves runtimes only |
| `test_gates_traceability::test_other_session_write_excused_after_it_starts_a_new_turn` | all | turn stamps have whole-second precision; `prev_turn_end > turn_start` fails when both fall in one second | `>=` in `hooks/predicates.py`; new same-second test |
| `test_wrap_engine_writes::test_protocol_reference_stays_out_when_its_source_is_dirty`, `test_parallel_closeout::test_closeout_leaves_foreign_protocol_and_history_lines` | ubuntu | `path_key` keeps case off Windows, but `.along/PROTOCOL.md` / `HISTORY.md` were matched with lowercase literals | `closeout.PROTOCOL_KEY_SUFFIX` / `HISTORY_KEY_SUFFIX` built with `path_key` |
| `test_pipeline_orchestrator::test_opencode_windows_multiline_prompt_file_and_cleanup` | ubuntu | test fakes `os.name = "nt"`; `proc.spawn_group_kwargs` then reads `subprocess.CREATE_NEW_PROCESS_GROUP`, absent on POSIX | `getattr` with the Win32 value |
| `test_doctor_git_budget::test_budget_circuit_breaker` | ubuntu | POSIX Popen gets a bare `git`; the spawn counter matched only resolved paths | counter resolves bare names on the child's PATH |
| `test_cli_argparse::test_documented_concrete_invocations_parse_cleanly` (`inference launch ... -- --print-logs`) | 3.11 | 3.11 argparse rejects options after `--`; the handler strips them before parsing, the test did not | test strips at `--` |
| `test_hostconfig::test_valid_containment_and_per_repo_containment` | windows 3.13 | 3.13 `os.path.isabs("/opt/x")` is False on Windows | `_is_abs_or_tilde` accepts rooted paths |
| `docker` image build | docker | `RUN along --version`: `Unknown command: '--version'` | `bug--dockerfile-version-check-fails` |

Guard: `tests/conftest.py` strips the directories of agent CLIs and a global `along` from PATH for
the suite (opt-out `ALONG_TEST_KEEP_RUNTIMES` or `ALONG_LIVE_LLM_TESTS`); `tests/test_runtime_path_guard.py`
checks it.

## Requirements
- REQ-1: The `python` job MUST pass on all six matrix cells on GitHub for the current `main`.
- REQ-2: The root cause MUST be recorded here with evidence from the failing job logs (test names or the runner message), and a test or runner change MUST keep it from coming back silently.
- REQ-3: The `docker` job MUST pass once `bug--dockerfile-version-check-fails` is fixed; if it still fails, the remaining cause is fixed or filed separately.

## Acceptance Criteria
- [x] Failing job logs read (`gh run view --log-failed`) and the cause written down
- [x] Tests run with `python gates dashboard-ui` green: run 51431321415 on `84817a4e` (push with the `ci` marker), all six python cells
- [x] `docker` job green after the Dockerfile fix (or a follow-up issue filed): its only cause is owned by `bug--dockerfile-version-check-fails`
- [x] Automated tests passing
