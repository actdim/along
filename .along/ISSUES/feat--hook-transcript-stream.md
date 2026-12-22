---
protocol: along
protocol_version: "4.9.1"
slug: hook-transcript-stream
type: feat
status: open
priority: low
created: 2026-12-22
updated: 2026-12-22
agent: claude-code
tags: []
milestone: v5.1.0-language-ecosystem-expansion
blocked_by: []
related: []
---

# Hook transcript stream, along transcript view/stats and a runtime E2E runner

## Problem
Phases 3-6 of `feat--runtime-enforcement-of-prose-rules` never shipped, although the issue was closed. The hook framework itself exists (`scripts/along_hook.py` with `--runtime`, `--event`, `--mode`; `along hook install`; `hooks_audit.jsonl`; hermetic `tests/test_hooks_*.py`). Missing: the `--transcript` flag and the `.along/diagnostics/transcripts/` stream, `along transcript view|stats`, a runtime E2E runner (`scripts/along_test_runtime_e2e.py` was planned), and a trade-offs section in `docs/topic--runtime-hooks-and-gates.md`. Decide first whether each piece is still wanted; drop the ones that are not, with the reason.

## Requirements
- REQ-1: Each missing piece above MUST be either delivered or dropped with a recorded reason.
- REQ-2: Anything delivered MUST have hermetic tests; the E2E runner, if kept, runs outside the default suite.

## Acceptance Criteria
- [ ] Decision per piece recorded in this issue.
- [ ] Kept pieces implemented and documented.
- [ ] Automated tests passing
