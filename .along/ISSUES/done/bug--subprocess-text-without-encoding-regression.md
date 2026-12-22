---
protocol: along
protocol_version: "4.9.1"
slug: subprocess-text-without-encoding-regression
type: bug
status: done
completed: 2026-12-22
priority: medium
created: 2026-12-22
updated: 2026-12-22
agent: claude-code
tags: []
milestone: v5.0.0-agent-run-protocol-and-observability
blocked_by: []
related: []
plan_status: approved
---

# Raw subprocess.run(text=True) without encoding= is back in runner, devenv and graph code

## Problem
`bug--subprocess-encoding-breaks-on-non-utf8-locale` routed every capturing call through `alongkit.proc.run_capture`. Newer code went back to raw `subprocess.run(..., text=True)` with no `encoding=`, so output decoding again follows the locale code page (cp1251/cp1252 on Windows). Found by the 2026-12-22 AC backfill at: `scripts/alongkit/devenv.py:66,83,88`, `scripts/alongkit/daemon.py:574`, `scripts/alongkit/runner/deepseek.py:137`, `scripts/alongkit/runner/opencode.py:96`, `scripts/along_graph_arch.py:164,188,201`, `scripts/along_graph_check.py:41,115`, `scripts/along_graph_impact.py:49,69,~213`, `scripts/along_graph_sync.py:~240,267`; still to check: `scripts/alongkit/orchestrator.py:~1410`, `scripts/alongkit/runner/base.py:~581`, `tests/conformance/acp_probe.py:802`.

## Requirements
- REQ-1: Every capturing subprocess call in `scripts/` MUST decode with an explicit encoding (via `alongkit.proc.run_capture` or `encoding=`/`errors=`).
- REQ-2: A test MUST fail when a new `text=True` call without `encoding=` appears in `scripts/`.

## Acceptance Criteria
- [x] Grep over `scripts/` shows zero `subprocess.run`/`Popen`/`check_output` with `text=True` and no `encoding=`. Evidence: 16 calls in 8 files now pass `encoding="utf-8", errors="replace"`; the remaining `text=True` hits (`orchestrator.py:1410`, `runner/base.py:581`, `lifecycle.py:350`) already set `encoding=`; `tests/conformance/acp_probe.py:802` was already correct.
- [x] A guard test enforces REQ-2. Evidence: `tests/test_alongkit.py::TestSubprocessConventions::test_no_text_subprocess_call_without_encoding_in_scripts` (AST scan of `scripts/**/*.py`) plus a self-test; with the fix reverted it fails and lists `file:line`.
- [x] Automated tests passing. Evidence: `python .along/scripts/test.py -q`: 2853 passed, 24 skipped.
