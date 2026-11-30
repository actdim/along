---
protocol: along
protocol_version: "4.9.1"
slug: windows-dsh-cmd-case-test
type: bug
status: done
completed: 2026-11-29
priority: low
created: 2026-11-27
updated: 2026-11-29
agent: antigravity
tags: [tests, windows, runner]
blocked_by: []
related: []
plan_status: approved
---

# Case-sensitive dsh.cmd check in test_runtime_adapters fails on Windows PATHEXT

## Problem
On Windows when DeepSeek Harness CLI is on `PATH`, `shutil.which("dsh")` returns `...\dsh.CMD` (uppercase `.CMD` extension per `PATHEXT`). `TestDeepSeekEnvironmentAndBinaryFallback.test_deepseek_binary_resolution` in `tests/test_runtime_adapters.py` asserts `resolved.endswith("dsh") or resolved.endswith("dsh.cmd")` case-sensitively and fails.

## Requirements
- REQ-1: `tests/test_runtime_adapters.py` (`test_deepseek_binary_resolution`) MUST normalize casing (`resolved.lower()`) or isolate `PATH` cleanly so Windows `.CMD`/`.EXE` extensions resolve deterministically.

## Acceptance Criteria
- [x] `TestDeepSeekEnvironmentAndBinaryFallback.test_deepseek_binary_resolution` passes on Windows with `dsh.CMD` on `PATH`
- [x] Automated tests in `tests/test_runtime_adapters.py` pass
