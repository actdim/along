---
protocol: along
protocol_version: "4.9.1"
slug: installer-current-test-env-dependent
type: bug
status: done
completed: 2026-12-25
priority: high
created: 2026-12-25
updated: 2026-12-25
agent: claude-code
tags: [ci, windows, regression]
blocked_by: []
related: [debt--installed-engine-drift, task--release-v5-0-cut]
milestone: v5.0.0-agent-run-protocol-and-observability
plan_status: approved
---

# TestARealInstallIsCurrent fails on Windows CI and in isolation (engine record source/engine_hash)

## Problem
Blocks the v5.0.0 cut: `along version-bump` requires green CI, and run 51832135434 (workflow_dispatch on `e9cdab79`, jobs `python gates dashboard-ui`) is red on all three Windows legs. Last green Windows run: 51431321415 on `84817a4e` (2026-12-23).

- CI (Windows, Python 3.11/3.12/3.13): `tests/test_installers.py::TestARealInstallIsCurrent::test_powershell_install_is_current` fails at `self.assertTrue(install.same_path(record["source"], self.checkout))` (`tests/test_installers.py:492`).
- Local Windows, run alone (`pytest tests/test_installers.py::TestARealInstallIsCurrent`): both `test_bash_install_is_current` and `test_powershell_install_is_current` fail earlier with `KeyError: 'engine_hash'` (`tests/test_installers.py:489`). In the full local suite (`python .along/scripts/test.py`) they passed, so the result depends on the environment or on test order.
- The test class and the `engine_hash` / `source` fields of the install record were added in `30b47d88` (`debt--installed-engine-drift`). The likely cause is that `enginefit.install_record()` does not read the temp home the test installs into (it reads another `ALONG_HOME` / manifest), or that the source path is recorded in a different form (short name, drive case, realpath) on the runner.

## Requirements
- REQ-1: `TestARealInstallIsCurrent` MUST pass alone and in the full suite, on Windows CI and local Windows, reading only the install it just made.
- REQ-2: If the installer records the source path in a form `install.same_path` does not match, the fix MUST be in the recording or the comparison, not in the test's assertion.

## Acceptance Criteria
- [x] Both tests pass when run alone and in the full suite locally, also with `TEMP`/`TMP` set to an 8.3 short-form folder (which reproduced the CI failure exactly before the fix).
- [x] Automated tests passing: full suite 3112 passed, 24 skipped.

## Resolution
Root causes (see `plan.md`): CI's short-form `TEMP` against the long-form `source` the manifest records (`install.same_path` did not expand 8.3 names), and locally a Python the installer could not find under the test environment. Fixed in `27febcb5`. The Windows legs of `tests.yml` are confirmed by the CI run of `task--release-v5-0-cut` (gate "Test suite green" there), once `bug--ledger-vanished-dir-test-windows` is in too.
