# Plan: OTLP/gRPC exporter transport

Status: draft, awaiting operator approval (`along plan approve` after an explicit yes).
Issue: `feat--otlp-grpc-transport` (milestone v5.0.0, priority high).

## 1. Current state (verified in code, 2026-12-19)
- `scripts/alongkit/telemetry/otlp.py` has one transport: `OTLPExporter.export()` builds a JSON payload with `build_otlp_payload()` and POSTs it with `urllib.request` to `self.endpoint`. No gRPC code, no `grpc` import anywhere under `scripts/` or `pyproject.toml`.
- Endpoint resolution is `resolve_telemetry_config()` (otlp.py:68). Priority: env (`OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`, `OTEL_EXPORTER_OTLP_ENDPOINT`, `ALONG_OPENOBSERVE_*`), then the repo `telemetry:` section, then the default `http://localhost:4318/v1/traces`. No protocol selector exists.
- Spool failover: `_spool_spans()` appends to the WAL through `Spooler`; `flush_spool()` re-exports and clears on success. Both are transport-agnostic and can be reused.
- Repo config schema `config/along-repo-config.schema.json` (line ~124) lists `telemetry` keys: `enabled`, `auto_redact_secrets`, `endpoint`, `traces_endpoint`, `service_name`, `timeout`, `headers`, `openobserve`. No transport key.
- Runtime dependency policy (AGENTS.md): the only runtime dependency is `ruamel.yaml`. Adding a gRPC stack is a policy decision, not an implementation detail.

## 2. Decision needed before coding (operator)
Pick one:
- A. Add `grpcio` plus the OTLP protobuf message package as an optional extra (`pip install actdim-along[otlp-grpc]`). Default install unchanged. Recommended.
- B. Ship gRPC through a vendored minimal protobuf encoder. More code, no new dependency, higher maintenance.
- C. Defer gRPC to 5.1.0 and change the DoD wording to "OTLP/HTTP with a documented gRPC bridge (OpenTelemetry Collector)". Smallest, but it changes the milestone contract.

This plan assumes A. If the operator picks C, steps 3-5 are dropped and the DoD line is edited.

## 3. Steps (assuming option A)
1. Add the selector to the schema and example: `telemetry.protocol: http/json | grpc` (default `http/json`). Add `OTEL_EXPORTER_OTLP_PROTOCOL` as the env override with the same precedence as the endpoint. Update `config/along-repo-config.example.yaml`.
2. Refactor `OTLPExporter` into a transport interface: `_post_http(payload)` (existing code, unchanged behaviour) and `_post_grpc(payload)`. `export()` builds the payload once, then calls the selected transport. Keep the public signature of `export()` and `flush_spool()` identical.
3. Implement `_post_grpc` with the optional import inside the function. If the import fails, raise a typed error that `export()` turns into a spool (fail-open, same as network errors), and `along telemetry status` reports "grpc transport unavailable: install extra". Do not crash the hook.
4. Redaction stays before encoding, in `_format_span`, so both transports receive redacted spans. Add a test that asserts a `Bearer` token and an `api_key` value never reach the fake collector in either transport.
5. Spool: confirm `flush_spool()` works for grpc. Test: collector down, spans spooled, collector up, flush clears the WAL.
6. Tests (hermetic, no network): a local in-process gRPC server that records requests (skip with a clear reason if the extra is missing); HTTP tests in `tests/test_telemetry_otlp.py` must pass unchanged; a unit test for selector precedence (env over repo config over default).
7. Docs: `docs/topic--agent-run-protocol.md` section 2.6 (both transports and the selector) and section 5.1 (`along telemetry status` output includes the transport). Run `along kb sync --check`.
8. Quiet test run: `python .along/scripts/test.py`; keep the output for the closing note.

## 4. Acceptance mapping
| AC | Covered by |
|---|---|
| gRPC delivers redacted spans to a fake collector | step 4, 6 |
| spool failover and later flush | step 5, 6 |
| HTTP tests unchanged | step 2, 6 |
| OpenObserve or Aspire end-to-end | not in this plan's code scope; needs a running collector. Leave unchecked if unavailable and say so. |

## 5. Risks
- New optional dependency: the extra must not be pulled into the base install; check `pyproject.toml` extras.
- Windows: gRPC wheels for the local Python (3.12 in this repo's venv) must exist; verify before step 3.
- Blocking: the exporter runs inside hooks. The gRPC call needs the same short timeout as HTTP (`timeout` config, default 3 s) so a hook never waits longer than today.

## 6. Done when
Test suite green, `along doctor` shows no new errors, both transports covered, docs updated, AC boxes checked only with a test reference.
