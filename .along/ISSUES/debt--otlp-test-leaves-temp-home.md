---
protocol: along
protocol_version: "4.9.1"
slug: otlp-test-leaves-temp-home
type: debt
status: open
priority: low
created: 2026-12-27
updated: 2026-12-27
agent: unknown
tags: [tests, hermetic]
blocked_by: []
related: []
---

# test_telemetry_otlp leaves a temporary home behind

## Problem
A full suite run ends with `[Notice] 2 legacy temp directories left by tests not yet using hermetic.temp_dir (removed with the run root): along-otlp-home-, uv-`.

`along-otlp-home-` comes from `tests/test_telemetry_otlp.py:560`, which calls `tempfile.mkdtemp` inside `patch.dict` and registers no cleanup. The source of the `uv-` directory was not traced; no test or engine file uses that prefix.

The run root is removed at the end, so nothing stays on the machine, but the notice hides new leaks.

## Requirements
- REQ-1: `tests/test_telemetry_otlp.py` MUST create its temporary home through `tests/hermetic.py`.
- REQ-2: The leak check MUST NOT list the `uv-` directory when `uv` itself created it.

## Acceptance Criteria
- [ ] A full suite run on Linux prints no legacy temp directory notice.
- [ ] Automated tests passing
