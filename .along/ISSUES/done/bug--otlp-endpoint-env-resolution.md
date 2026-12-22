---
protocol: along
protocol_version: "4.9.1"
slug: otlp-endpoint-env-resolution
type: bug
status: done
completed: 2026-12-22
priority: high
created: 2026-12-22
updated: 2026-12-22
agent: claude-code
tags: [telemetry, otlp, release-blocker]
milestone: v5.0.0-agent-run-protocol-and-observability
blocked_by: []
related: [task--release-v5-0-cut, feat--otlp-grpc-transport]
plan_status: approved
---

# OTLP exporter ignores ~/.along/.env and treats OTEL_EXPORTER_OTLP_ENDPOINT as a full traces URL

## Problem
Found during the v5.0 release check against a local OpenObserve (2026-12-22). The operator put `OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:5080/api/default`, `OTEL_EXPORTER_OTLP_HEADERS` and `OTEL_SERVICE_NAME` in `~/.along/.env`. Three defects:

1. `alongkit.telemetry.otlp.resolve_telemetry_config` reads `OTEL_*` and `ALONG_OPENOBSERVE_*` from `os.environ` only. `~/.along/.env` and `.along/.env` are never consulted, so `along telemetry status` reports the default `http://localhost:4318/v1/traces`. The rest of Along (`envcfg.load_env_vars`) reads both files.
2. `resolve_telemetry_config` uses `OTEL_EXPORTER_OTLP_ENDPOINT` verbatim as the traces URL. The OpenTelemetry spec defines it as a base URL; the HTTP exporter appends `/v1/traces` (only `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` is used verbatim). With the spec value the export POSTs to `/api/default` and fails; with `/v1/traces` appended by hand the span arrives (verified: trace found through the OpenObserve search API).
3. `along telemetry status` resolves the endpoint with its own function (`commands/telemetry.py::_get_active_telemetry_endpoint`) that appends `/v1/traces` unconditionally (a full URL becomes `/v1/traces/v1/traces`), ignores the repo `telemetry:` config, and probes without the configured headers, so an authenticated backend shows "connected (HTTP 401)" as if healthy.

`docs/topic--multi-runtime-orchestration.md` section 5.1 documents `OTEL_EXPORTER_OTLP_ENDPOINT` as a "full traces endpoint URL", contrary to the spec.

## Requirements
- REQ-1: Telemetry config resolution MUST read `OTEL_*` and `ALONG_OPENOBSERVE_*` with the canonical precedence `os.environ` > `.along/.env` > `~/.along/.env` (`envcfg.load_env_vars`).
- REQ-2: `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` MUST be used verbatim; `OTEL_EXPORTER_OTLP_ENDPOINT` MUST get `/v1/traces` appended unless it already ends with `/v1/traces` (back-compat for configs written per the old docs).
- REQ-3: `along telemetry status` and `flush` MUST resolve the endpoint through the same resolver as the exporter (keeping `--endpoint` and `ALONG_TELEMETRY_ENDPOINT` overrides) and probe with the resolved headers; HTTP 401/403 MUST be reported as an authentication failure, not as connected.
- REQ-4: Tests MUST stay hermetic: no test reads the developer's real `~/.along/.env` or exports to a real backend.

## Acceptance Criteria
- [x] `.env` precedence covered by hermetic tests (`ALONG_HOME` temp dir).
- [x] Base URL gets `/v1/traces`; full URL and `TRACES_ENDPOINT` stay verbatim (tests).
- [x] `along telemetry status` uses the shared resolver, sends headers, reports 401 as auth failure (tests; the probe tests keep the environment and drop only `OTEL_*`, because `clear=True` removes `SYSTEMROOT` and breaks Windows sockets).
- [x] Docs section 5.1 and the status section of `docs/topic--agent-run-protocol.md` match the spec behaviour.
- [x] Manual check 2026-12-22: `along telemetry status` shows `http://127.0.0.1:5080/api/default/v1/traces [connected (HTTP 200)]` from `~/.along/.env`; a probe span exported through `OTLPExporter` was found in OpenObserve by `trace_id`.
- [x] Automated tests passing (four full-suite runs green).
