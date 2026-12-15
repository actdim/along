---
protocol: along
protocol_version: "4.9.1"
slug: daemon-run-record-retention
type: debt
status: open
priority: low
created: 2026-12-11
updated: 2026-12-11
agent: antigravity
tags: [daemon, housekeeping, retention]
blocked_by: []
related: [bug--orchestration-runner-reliability]
---

# Add retention and GC for daemon run records, transcripts, and events

## Problem

`bug--orchestration-runner-reliability` (closed in `9aa86096`) fixed run cancellation, transcripts, resume, SSE, state locking, and daemon housekeeping, but explicitly left run record retention / garbage collection out of scope (Problem #9 in `bug--orchestration-runner-reliability.md` and Out of scope in its `plan.md`).

Currently `.along/.daemon/runs/` (and `.along/.session/<slug>/runs/`) accumulates `<run_id>.json`, `<run_id>.events.jsonl`, `<run_id>.transcript.log`, and `<run_id>.checkpoint.json` indefinitely without pruning.

## Requirements
- REQ-1: `RunnerDaemon` (or a dedicated retention helper in `scripts/alongkit/daemon.py`) MUST prune completed/cancelled/failed daemon run artifacts older than a configurable retention window or max count, while never deleting active (`running`/`queued`/`needs-input`) runs or their checkpoints.
- REQ-2: Retention parameters MUST have sensible defaults and be configurable via daemon/service config.

## Acceptance Criteria
- [ ] Hermetic tests verify old terminal run records, events, transcripts, and checkpoints are pruned while active and `needs-input` runs are preserved.
- [ ] `python .along/scripts/test.py -q` passes.
