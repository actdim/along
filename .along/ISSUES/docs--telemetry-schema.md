---
protocol: along
protocol_version: "4.9.1"
slug: telemetry-schema
type: docs
status: open
priority: medium
created: 2026-12-25
updated: 2026-12-25
agent: claude-code
tags: [telemetry, otel, schema]
milestone: v5.1.0-language-ecosystem-expansion
blocked_by: [debt--schema-driven-data-structures]
related: [debt--schema-driven-data-structures, feat--run-telemetry-projection, feat--diagnostic-levels-and-progress-events, feat--harness-artifact-pointers]
parent: feat--agent-run-protocol-and-observability
---

# Telemetry schema: which ledger and run events map to which OTel spans and attributes (OpenInference, GenAI, along.*)

## Problem

The standards are named in one paragraph of `feat--agent-run-protocol-and-observability`
(OpenInference span kinds, OTel GenAI semantic conventions, OTel process conventions, `along.*`)
and as constants in `scripts/alongkit/telemetry/conventions.py`. There is no schema that says which
ledger record kind (`edit`, `test`, `tool`, `plan`, `approve`, `deny`, `resolve`, `ack`), hook
transcript line and ACP run event becomes which span or span event, which attributes are required,
and how trace/span ids are derived. The exporter, the hook transcript and the daemon each risk
inventing their own keys.

The same schema should also govern the local JSONL files, not only OTLP: one event model
(timestamp, name, trace/span ids, flat attributes with OpenInference / GenAI / process / `along.*`
keys) written both to files and to OTel, so the files, the exporter and LLM readers see one shape.
Today each file has its own shape and its own readers:
- `.along/.session/<slug>/events.jsonl` (`EVENT_SCHEMA = 1`, `scripts/alongkit/session.py`): read by
  attribution, readiness and `along session close`; it backs gates, so a break here blocks work.
- `.along/diagnostics/hooks_audit.jsonl`: read by `along gates stats` (`scripts/alongkit/gatestats.py`).
- `.along/diagnostics/transcripts/<slug>.jsonl` (`along.hook-transcript/1`): read by `along transcript view|stats`.
- `.along/.daemon/runs/<run_id>.events.jsonl`: read by the daemon for Live Status Cards (`scripts/alongkit/daemon.py`).

## Requirements
- REQ-0: The schema language, validator, codegen and version layout MUST be the ones decided in `debt--schema-driven-data-structures` (this issue applies them to telemetry and diagnostics; it does not choose its own). Where the options below differ from that decision, the decision wins.
- REQ-1: `docs/topic--telemetry-schema.md` MUST map every ledger kind, hook transcript line and ACP run event to a span or span event with its required and optional attributes.
- REQ-2: The schema MUST use OpenInference, OTel GenAI and OTel process keys where they exist and `along.*` only where none does.
- REQ-3: The schema MUST define trace and span id derivation from run id and session key (session-level trace when there is no run id), matching `ADR-2026-12-09--run-telemetry-dual-source`.
- REQ-4: The schema MUST state the redaction rule for every free-text attribute.
- REQ-5: The schema choice MUST be recorded as an ADR.
- REQ-6: The session ledger, `hooks_audit.jsonl`, the hook transcript and daemon run events MUST be written in the same event model and attribute keys as the OTel export, so the exporter maps records to spans or span events without renaming keys.
- REQ-7: The switch MUST be versioned (each file gets a new schema version) and MUST NOT convert existing records; migration leaves old files as they are.
  - Diagnostic files (`hooks_audit.jsonl`, hook transcripts, daemon run events) are read mostly by LLMs: code readers switch to the new version only, and the schema doc MUST keep a "Previous formats" section (per file and version) that an agent opens through progressive disclosure when it meets an old `schema` value.
  - The session ledger is functional state, not only diagnostics: `unresolved_gate_denial` and `along wrap` read denial state from it (`session.denial_status`, `commands/lifecycle.py`), `along gates` lists denials, closeout attributes edits by it (`closeout.py`). Decision (user, 2026-12-25): its readers read both versions (no additive mixing of old and new keys in one record), since an older engine copy (another worktree or install) may append the old version to a live ledger.
- REQ-8: The implementation of REQ-6 and REQ-7 MUST be tracked as its own `feat`/`debt` issue (or issues) linked here, since this issue only defines the schema.
- REQ-9: The schema (current and every previous version) MUST be defined formally in machine-readable files that are the single source of truth; key names, types, required fields and enums MUST NOT be defined by string literals scattered in code. Constants, record models and the human-readable doc MUST be generated from or checked against those files.
- REQ-10: Code MUST separate versions structurally: one codec module per schema version (parse and validate one record of that version), a dispatch on the record's `schema` value, and one canonical in-memory model that every consumer (gates, closeout, `along gates`, `along transcript`, the OTel exporter) reads. Consumers MUST NOT branch on schema versions or on old key names.
- REQ-11: Legacy support MUST be isolated and removable: previous-version codecs live in a clearly named legacy location, each tagged with the protocol version that introduced it and the `MIN_SUPPORTED_PROTOCOL_VERSION` after which it is deleted; writers emit only the current version.
- REQ-12: Each version MUST have golden fixture records and tests (parse, validate, map to the canonical model; current version also round-trips and maps to OTel spans/events).

## Options to evaluate (decided when the issue is planned)

Formal schema definition:
- **OTel Weaver semantic-convention registry** (YAML registry, `weaver registry check`, template codegen for constants and docs): the tool OTel itself uses for GenAI and other conventions; natural fit for attribute keys and for reusing upstream OpenInference/GenAI definitions; dev-time tool, not a runtime dependency.
- **JSON Schema (2020-12), one file per record type and version**: standard, editor and LLM friendly, also documents the JSONL envelope (timestamp, name, ids, attributes); runtime validation would need a dependency (`jsonschema`) or a small stdlib validator for the subset used; codegen to dataclasses possible.
- **Protobuf** (OTLP itself is proto): strongest typing and versioning rules, but heavy for JSONL files read by LLMs and adds a toolchain.
- Likely combination: Weaver registry for attribute keys and enums, JSON Schema for the per-file envelope, both generating `conventions.py` constants and the doc.

Code structure for versions:
- **Codec per version + dispatch table** keyed by the `schema` field (`<format>/v1.py`, `<format>/v2.py`, registry `{version: codec}`).
- **Upcasting** (event-sourcing pattern): legacy codecs translate an old record to the canonical model on read; the stored record is never rewritten (matches REQ-7).
- **Typed canonical model** with stdlib `dataclasses` / `TypedDict` (runtime deps stay `ruamel.yaml` only), generated or checked against the formal schema; validation at the boundary, plain objects inside.
- **Anti-corruption boundary**: only the codec layer knows key names; a lint/test fails when a schema key literal appears outside generated constants and codecs.

## Acceptance Criteria
- [ ] `docs/topic--telemetry-schema.md` exists and is linked from `docs/INDEX.md`.
- [ ] ADR recorded and referenced from `feat--run-telemetry-projection`.
- [ ] `conventions.py` constants match the schema (no key used in code that the schema lacks).
- [ ] The schema doc covers the four local JSONL files with their new schema versions, a "Previous formats" section for agents, and the ledger switch rule naming each code reader.
- [ ] Implementation issue(s) for REQ-6 and REQ-7 filed and linked in `related`.
- [ ] Formal schema files exist for the current and every previous version; the option chosen is recorded in the ADR.
- [ ] Code layout rule (codec per version, legacy location, canonical model, no version branches in consumers) documented in the schema doc.
