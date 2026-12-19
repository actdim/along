---
protocol: along
protocol_version: "4.9.1"
slug: otlp-grpc-transport
type: feat
status: open
priority: high
created: 2026-12-19
updated: 2026-12-19
agent: claude-code
tags: []
milestone: v5.0.0-agent-run-protocol-and-observability
blocked_by: []
related: []
plan_status: approved
---

# OTLP/gRPC exporter transport for AEP/ARP telemetry

## Problem
The v5.0.0 Definition of Done requires an exporter supporting OTLP/gRPC and OTLP/HTTP. `scripts/alongkit/telemetry/otlp.py` implements only OTLP/HTTP (`OTLPExporter`, documented as "OTLP/HTTP Trace Exporter"). `docs/topic--agent-run-protocol.md` section 2.6 describes the same single transport. No gRPC transport or protocol selector exists.

## Requirements
- REQ-1: The exporter MUST accept a transport selector (`grpc` or `http/json`) in the repo telemetry config, defaulting to `http/json` so existing setups keep working.
- REQ-2: With `grpc` selected, the exporter MUST send spans to the configured endpoint over OTLP/gRPC with the same secret redaction and disk-spool failover as the HTTP path.
- REQ-3: `docs/topic--agent-run-protocol.md` section 2.6 MUST document both transports and the selector.

## Acceptance Criteria
- [ ] Hermetic test: gRPC export against a local fake collector delivers spans with redaction applied.
- [ ] Hermetic test: spool failover keeps spans when the gRPC endpoint is down and flushes them later.
- [ ] Existing HTTP telemetry tests (`tests/test_telemetry_otlp.py`) pass unchanged.
- [ ] End-to-end trace emission verified against OpenObserve or Aspire Dashboard (the unchecked item in `feat--agent-run-protocol-core`).
- [ ] Automated tests passing.
