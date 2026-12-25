---
protocol: along
protocol_version: "4.9.1"
slug: diagnostic-levels-and-progress-events
type: feat
status: open
priority: medium
created: 2026-12-25
updated: 2026-12-25
agent: claude-code
tags: [telemetry, hooks, diagnostics, ledger]
milestone: v5.1.0-language-ecosystem-expansion
blocked_by: [debt--schema-driven-data-structures, docs--telemetry-schema]
related: [docs--telemetry-schema, feat--run-telemetry-projection, feat--harness-artifact-pointers]
parent: feat--agent-run-protocol-and-observability
---

# Diagnostic levels (facts, progress, full) and agent progress events in the session ledger

## Problem

In a plain harness session (no daemon) hooks already write: the session ledger
(`.along/.session/<slug>/events.jsonl`, always), `hooks_audit.jsonl` (non-allow decisions, always)
and, only with `hooks.record_transcript: true`, the hook transcript
(`.along/diagnostics/transcripts/<slug>.jsonl`, every tool call; `feat--hook-transcript-stream`).
Gaps:
- Agent progress (todo and plan updates such as Claude `TodoWrite` or Codex `update_plan`) is not
  recorded, so progress cannot be followed uniformly across runtimes.
- The hook transcript has its own keys and is not read by the OTel exporter, so with a collector
  configured the per-call detail never reaches OTel.
- Detail is one on/off flag; there is no named level.

## Requirements
- REQ-1: A setting `diagnostics.level` (`facts` | `progress` | `full`) MUST select what hooks record; `facts` is today's ledger, `progress` adds progress events, `full` adds the per-call transcript. `hooks.record_transcript: true` MUST keep working as `full`.
- REQ-2: Todo and plan tool calls MUST be normalized per runtime adapter into a ledger `progress` event (step text, status, counts), fail-open; runtimes whose todo tool does not pass through hooks MUST be listed in the docs.
- REQ-3: Hook transcript lines MUST use the keys of `docs--telemetry-schema` so `feat--run-telemetry-projection` can export them at level `full`.
- REQ-4: The default level MUST be decided and recorded (proposed: `progress`), with the measured size per 100 tool calls.

## Acceptance Criteria
- [ ] Each level writes exactly its set of records (tests per level).
- [ ] A Claude and a Codex fixture with todo updates produce `progress` events.
- [ ] `along transcript stats` (or `along session list`) shows progress per issue.
- [ ] Automated tests passing (`python .along/scripts/test.py -q`).
