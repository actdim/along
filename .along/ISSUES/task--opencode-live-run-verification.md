---
protocol: along
protocol_version: "4.9.1"
slug: opencode-live-run-verification
type: task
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

# Verify OpenCode live run: real Stop audit entry and along run opencode completing a prompt

## Problem
Two checks from `bug--opencode-runtime-integration-defects` were never done live. Partial evidence exists: the local `.along/diagnostics/hooks_audit.jsonl` holds OpenCode `Stop` entries, one with a real `ses_...` id (2026-12-10), but on an OpenCode version other than the 2.3.2 the issue named (installed now: 2.4.2). No completed `along run opencode` prompt is recorded.

## Requirements
- REQ-1: A real OpenCode session on the current version MUST produce a `Stop` (or idle) audit entry with a real session id.
- REQ-2: `along run opencode` MUST complete a trivial prompt end to end, with the run record kept as evidence.

## Acceptance Criteria
- [ ] REQ-1 verified, OpenCode version and audit entry recorded here.
- [ ] REQ-2 verified, run id recorded here.
