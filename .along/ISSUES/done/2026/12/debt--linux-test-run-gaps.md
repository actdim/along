---
protocol: along
protocol_version: "4.9.1"
slug: linux-test-run-gaps
type: debt
status: done
completed: 2026-12-25
priority: medium
created: 2026-12-25
updated: 2026-12-25
agent: claude-code
tags: []
blocked_by: []
related: []
plan_status: approved
---

# Tests on Linux: the container image cannot run the full suite and three doctor tests need uvx on the host

Found on 2026-12-24 while checking `debt--installed-engine-drift` on Linux in the local
container image `along-autonomous:test` (Python 3.12.3, git 2.43.0, a copy of the working
tree with a fresh `git init`).

1. **The full suite cannot be run in the image.** `python .along/scripts/test.py` without
   targets needs `pytest`, which the image does not carry (`ModuleNotFoundError: No module
   named 'pytest'`), and there is no `uv` to prepare it. Single files run through the
   unittest path and pass.
2. **Three tests fail there, at HEAD as well as on the working tree.** They run
   `along doctor` and assert exit code 0, while doctor prints
   `[FAIL] code-review-graph MCP server: code-review-graph==2.3.8 probe failed (uvx not found
   in PATH. Install uv (https://astral.sh/uv).)` (`scripts/alongkit/commands/doctor.py`,
   the "Check code-review-graph MCP server" block). The tests depend on a program installed
   on the host, so they are not hermetic:
   - `tests/test_hooks_codex.py`: `test_doctor_fails_on_flat_and_wrong_runtime_codex_entries`,
     `test_doctor_warns_on_untrusted_local_codex_hooks`
   - `tests/test_init_hook_commands.py`:
     `test_along_init_on_consumer_repo_writes_no_relative_project_hooks_and_purges_stale`
3. **The image's own environment leaks into the tests.** It sets `ALONG_ENGINE_DIR=/opt/along`
   and `ALONG_HOOK_SCRIPT=/opt/along/bin/along_hook.py`; with them 17 tests fail (for example
   `tests/test_update_and_hooks_hardening.py::test_global_hook_manifests` gets
   `/opt/along/bin/along_hook.py` instead of the test's own home). They pass once the
   variables are unset before the run.

Open question for the plan: whether CI (`.github/workflows/tests.yml`, `ubuntu-latest`) sees
item 2, or has `uvx` on PATH and hides it.

## Requirements
- REQ-1: The test runner MUST clear `ALONG_ENGINE_DIR`, `ALONG_HOOK_SCRIPT` and other
  engine-selecting variables of the host before a test starts.
- REQ-2: Tests that run `along doctor` MUST NOT depend on `uvx` or any other program being
  installed on the host.
- REQ-3: The full suite MUST be runnable on Linux in a documented local way (the container
  image or a documented command).

## Acceptance Criteria
- [x] The three tests of item 2 pass on a Linux host without `uvx`.
- [x] The suite passes with `ALONG_ENGINE_DIR` and `ALONG_HOOK_SCRIPT` set in the environment.
- [x] The full suite runs on Linux locally and the way to do it is documented.
- [x] Automated tests passing

## Result (2026-12-25)
- Linux, `python:3.12-slim` (Python 3.12.16, no uv, no agent CLIs), with `ALONG_ENGINE_DIR`,
  `ALONG_HOOK_SCRIPT` and `ALONG_CONTAINER` set: 3062 passed, 31 skipped.
- Linux, `along-autonomous:test`: 3063 passed, 1 failed -
  `test_runtime_clis_are_not_on_the_suite_path`, because the image installs `claude` into
  `/usr/bin` next to git. A property of the image, documented, not changed here.
- Windows: 3069 passed, 24 skipped.
- Answer to the open question: CI installs uv (`astral-sh/setup-uv`), so `uvx` was on PATH
  there and item 2 never showed.
