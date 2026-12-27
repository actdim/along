---
protocol: along
protocol_version: "4.9.1"
slug: doctor-fails-without-code-graph
type: bug
status: open
priority: low
created: 2026-12-27
updated: 2026-12-27
agent: unknown
tags: [doctor, offline]
blocked_by: []
related: []
---

# along doctor fails offline because of the optional code graph

## Problem
Without network access and with an empty `uv` cache, `along doctor` exits 1 with `[FAIL] code-review-graph MCP server: ... probe failed`. The code graph is optional, and it has not been an MCP server since ADR-2026-09-27--decouple-code-review-graph-from-mcp-to-direct-cli, so both the severity and the name mislead (`scripts/alongkit/commands/doctor.py:1190`).

## Requirements
- REQ-1: `along doctor` MUST report an unavailable `code-review-graph` as a warning.
- REQ-2: `along doctor` MUST NOT call `code-review-graph` an MCP server.

## Acceptance Criteria
- [ ] `along doctor` in an otherwise healthy repository exits 0 when the `uvx` probe fails (test).
- [ ] Automated tests passing
