---
protocol: along
protocol_version: "4.9.1"
slug: test-runner-uses-engine-venv
type: bug
status: done
completed: 2026-12-29
priority: high
created: 2026-12-27
updated: 2026-12-29
agent: unknown
tags: [lifecycle, tests, linux, windows]
blocked_by: []
related: []
plan_status: approved
---

# along test runs project tests in the engine venv and commits a host path

## Problem
In a project that configures pytest, `along test` fails after a standard Linux install: `~/.along/venv/bin/python: No module named pytest`. An active project virtual environment changes nothing. `along commit` and `along wrap` use the same runner.

The synthesized `.along/scripts/test.py` also stores the absolute interpreter path of the machine that created it (`/home/<user>/.along/venv/bin/python`). The file is meant to be committed; with another user's path it fails with `FileNotFoundError`.

Reproduction (5.0.0): a repository with `[tool.pytest.ini_options]`, a `.venv` with pytest and one test; `along init`; `along test`.

Cause: `lifecycle.detect_test_candidates` builds the command from `sys.executable` (`scripts/alongkit/lifecycle.py:645-646`). When the engine re-executed into its cached runtime, that interpreter carries only `ruamel.yaml`.

Windows is affected too (checked 2026-12-27): `along test` ran `~/.along/venv/Scripts/python.exe -m pytest` with the project's `.venv` active, and a foreign interpreter path in the generated hook gave `FileNotFoundError`.

## Requirements
- REQ-1: `along test` MUST run Python tests with the project's interpreter: the active virtual environment, else `<repo>/.venv`, else the interpreter on `PATH`.
- REQ-2: A synthesized lifecycle hook MUST NOT contain an absolute interpreter path.
- REQ-3: `along test` MUST name the interpreter and the missing module when the selected interpreter cannot import the detected test runner.

## Acceptance Criteria
- [x] A pytest project with its own `.venv` passes `along test` when the engine runs from `~/.along/venv` (test).
- [x] The synthesized hook of that project contains no path outside the repository (test).
- [x] Automated tests passing
