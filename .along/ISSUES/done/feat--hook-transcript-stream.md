---
protocol: along
protocol_version: "4.9.1"
slug: hook-transcript-stream
type: feat
status: done
completed: 2026-12-23
priority: low
created: 2026-12-22
updated: 2026-12-23
agent: claude-code
tags: []
milestone: v5.1.0-language-ecosystem-expansion
blocked_by: []
related: []
plan_status: approved
---

# Hook transcript stream, along transcript view/stats and a runtime E2E runner

## Problem
Phases 3-6 of `feat--runtime-enforcement-of-prose-rules` never shipped, although the issue was closed. The hook framework itself exists (`scripts/along_hook.py` with `--runtime`, `--event`, `--mode`; `along hook install`; `hooks_audit.jsonl`; hermetic `tests/test_hooks_*.py`). Missing: the `--transcript` flag and the `.along/diagnostics/transcripts/` stream, `along transcript view|stats`, a runtime E2E runner (`scripts/along_test_runtime_e2e.py` was planned), and a trade-offs section in `docs/topic--runtime-hooks-and-gates.md`. Decide first whether each piece is still wanted; drop the ones that are not, with the reason.

## Requirements
- REQ-1: Each missing piece above MUST be either delivered or dropped with a recorded reason.
- REQ-2: Anything delivered MUST have hermetic tests; the E2E runner, if kept, runs outside the default suite.

## Decisions (user, 2026-12-23)
- **`--transcript` stream**: delivered. `hooks.record_transcript` was validated and documented but did nothing; no existing record covers every tool call with its decision across runtimes (`hooks_audit.jsonl`: non-allow only; session ledger: edits, denials, approvals; ACP transcripts: `along run` only). Implemented in `scripts/alongkit/hooks/transcript.py`, wired in `scripts/along_hook.py`.
- **`along transcript view|stats`**: delivered (`scripts/alongkit/commands/transcript.py`), plus `list`.
- **Runtime E2E runner** (`scripts/along_test_runtime_e2e.py`): dropped. It needs installed, signed-in runtimes and real model calls (cost, nondeterminism) and would skip in CI. Its one unique catch, a runtime changing its hook payload or no longer calling hooks, is left to fixture-based adapter tests and the `along doctor` heartbeat; recorded as a trade-off in `docs/topic--runtime-hooks-and-gates.md` section 8.
- **Trade-offs section**: delivered (section 8 of that doc; section 7 documents the transcript).
- Deviation from the plan: no `warn` decision in transcript lines. The engine resolves shadow-mode violations to `allow` before the hook sees the result; the line records what the runtime received, and the would-be block stays in `hooks_audit.jsonl`.

## Acceptance Criteria
- [x] Decision per piece recorded in this issue. (evidence: section Decisions above)
- [x] Kept pieces implemented and documented. (evidence: scripts/alongkit/hooks/transcript.py, scripts/alongkit/commands/transcript.py, scripts/along_hook.py --transcript; docs/topic--runtime-hooks-and-gates.md sections 7-8; docs/topic--cli-reference.md `along transcript`; tests/test_hooks_transcript.py)
- [x] Automated tests passing (evidence: python .along/scripts/test.py, full suite)
