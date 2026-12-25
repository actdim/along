---
protocol: along
protocol_version: "4.9.1"
slug: harness-artifact-pointers
type: feat
status: open
priority: low
created: 2026-12-25
updated: 2026-12-25
agent: claude-code
tags: [telemetry, hooks, diagnostics, runtimes]
milestone: v5.1.0-language-ecosystem-expansion
blocked_by: [debt--schema-driven-data-structures, docs--telemetry-schema]
related: [docs--telemetry-schema, feat--diagnostic-levels-and-progress-events]
parent: feat--agent-run-protocol-and-observability
---

# Record pointers to harness-native artifacts (Claude transcript, Antigravity brain, Codex sessions) at Stop, behind a flag

## Problem

Each runtime keeps its own session data in its own place and format: Claude Code passes
`transcript_path` in hook payloads, Antigravity keeps a brain folder, Codex keeps session rollouts.
Along records none of it, so after a session there is no single place that says where the
runtime's own record of that session is. Copying these files on every tool call would be heavy
and would duplicate what the runtime already stores.

## Requirements
- REQ-1: Behind a flag (off by default), the Stop hook MUST append a ledger record per runtime artifact: runtime, kind, absolute path, size, mtime, content hash; no file content.
- REQ-2: Each runtime adapter MUST own the lookup of its artifacts; unknown runtimes record nothing, fail-open.
- REQ-3: An explicit command MUST copy referenced artifacts into git-ignored `.along/diagnostics/` with the same redaction as the audit log.
- REQ-4: Paths outside the workspace MUST respect `[gate: workspace-containment]` (read through `allowed_roots` or record the pointer only).

## Acceptance Criteria
- [ ] Claude fixture with `transcript_path` yields a pointer record on Stop with the flag on, none with it off.
- [ ] Copy command produces a redacted copy under `.along/diagnostics/`, not tracked by Git.
- [ ] Automated tests passing (`python .along/scripts/test.py -q`).
