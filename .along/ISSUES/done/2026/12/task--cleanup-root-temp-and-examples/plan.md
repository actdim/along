# Plan: Remove Root Temp Dirs and Move Dashboard WebDev Example

Execution Mode: Direct
Verify: scoped (tests/test_webdev_bootstrap.py)

## Steps
1. Delete the 61 empty `along-issue-plans-*` and `along-test-*` directories from the repository root.
2. Move `examples/webdev-dashboard-test.yaml` and `examples/run_dashboard_browser_test.py` to `tests/fixtures/webdev/`, update `repo_root` and `scenario_path` inside `run_dashboard_browser_test.py`, and remove `examples/`.
3. Verify with `along test --scope tests/test_webdev_bootstrap.py` and wrap up.
