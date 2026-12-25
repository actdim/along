# Plan: TestARealInstallIsCurrent passes on Windows CI and locally

Issue: `bug--installer-current-test-env-dependent` (milestone v5.0.0, blocks `task--release-v5-0-cut`).
Execution Mode: Direct (3 files: `scripts/alongkit/install.py`, `tests/test_installers.py`, `tests/test_install_paths.py` or the nearest existing `install` unit test file; one subsystem).
Verify: `tests/test_installers.py`, the `install` / `enginefit` unit tests, the full suite, then a Windows CI run.

## 1. Diagnosis (measured 2026-12-25)
Two independent causes, one per environment.

1. CI: 8.3 short paths. On the GitHub Windows runner `TEMP` is the short form (`C:\Users\RUNNER~1\...`), so the test's checkout path is short. `install_manifest.py sync` records `source` in the long form. `install.same_path` compares `normcase(abspath(...))`, which does not expand 8.3 names, so `same_path(record["source"], checkout)` is False (`tests/test_installers.py:492`). Reproduced locally: an install from `...\632465~1\SCRATC~1\LONGTE~1\along checkout X` records `.../632465633445/scratchpad/longtempdirectoryname/along checkout X`. This is a product defect, not only a test one: `enginefit` uses `same_path` / `under` to decide whether a repository is the install's source (`_same_repository`), so a checkout reached through a short name is misjudged.
2. Local: no Python for the installer. Under the test run's environment `install.ps1`'s `Get-PythonExe` finds no interpreter that answers `-V` (here `python` is a mise shim that does not resolve in the test environment). The installer prints `python not found; no install manifest was written` and exits 0, so `install_record()` is `{}` and the test fails with `KeyError: 'engine_hash'`. The test assumes a Python on PATH without providing one.

## 2. Change
1. `scripts/alongkit/install.py`: a helper `_long_form(path)` that, on Windows, expands 8.3 short components with `GetLongPathNameW` (ctypes) on the longest existing prefix and re-joins the rest; elsewhere it returns the path unchanged. It does not resolve links (no `realpath`): the link-safety checks that rely on `under` keep their meaning. `same_path` and `under` compare `normcase(abspath(_long_form(p)))`.
2. `tests/test_installers.py`:
   - `run_sh` / `run_ps1` accept an optional `env`; `TestARealInstallIsCurrent` runs the installer with the directory of `sys.executable` first on `PATH`, so the installer finds the interpreter that runs the tests.
   - `_assert_current` first asserts that the manifest exists, with the installer output in the message, so a missing Python reads as that and not as a `KeyError`; and the `same_path` assertion message shows both paths.
3. Unit test for `install.same_path` / `install.under` on Windows: a directory with a long name compared with its short form (skipped where the volume has no 8.3 names, detected by `GetShortPathNameW` returning the same path).

## 3. Steps
1. `along start installer-current-test-env-dependent`.
2. Add the unit test (fails at HEAD where 8.3 names exist) and the test-side changes; run `tests/test_installers.py::TestARealInstallIsCurrent` alone (must pass after step 3; at HEAD it fails on the `same_path` assertion once Python is found, under a short TEMP).
3. Implement `_long_form` in `install.py`.
4. Run the installer and enginefit tests alone and the full suite (`python .along/scripts/test.py`), plus `TestARealInstallIsCurrent` with `TEMP`/`TMP` set to a short-form directory.
5. `/along-commit`, wrap with `--no-decisions`. Windows CI is checked once both blocker issues are in (a single `gh workflow run tests.yml -f jobs="python gates dashboard-ui"`).

## 4. Out of scope
- `install.ps1` exiting 0 without a manifest when Python is missing is the installer's documented behavior (it tells the user what to run); not changed here.
- `bug--ledger-vanished-dir-test-windows` (separate issue, done next).
