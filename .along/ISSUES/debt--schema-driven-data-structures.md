---
protocol: along
protocol_version: "4.9.1"
slug: schema-driven-data-structures
type: debt
status: open
priority: high
created: 2026-12-25
updated: 2026-12-25
agent: claude-code
tags: [schema, architecture, config, entities, telemetry]
milestone: v5.1.0-language-ecosystem-expansion
blocked_by: []
related: [docs--telemetry-schema, feat--diagnostic-levels-and-progress-events, feat--harness-artifact-pointers, feat--run-telemetry-projection, bug--hook-otel-export-noop]
---

# Schema-driven data structures: one formal versioned schema per structure as the single source of truth for models, validation, docs and API

## Problem

Along has many structured data formats (configs, entity front matter, ledgers, run events, hook
payloads, dashboard API), but formal schemas almost never drive the code. Survey of 2026-12-25:

| Structure | Described in | How code handles it |
| :--- | :--- | :--- |
| Repo config `.along/config.yaml` | `config/along-repo-config.schema.json` | Hand-written `if` chain in `repoconfig.validate_repo_config`; the schema file is only named in a docstring, never loaded. |
| Host config `~/.along/config.yaml` | `config/along-host-config.schema.json` | Hand-written `hostconfig.validate_host_config`; the schema file is not referenced by code. |
| Entity front matter (issues, ADRs, milestones) | `docs/topic--domain-model.md`, tuples in `entities/vocabulary.py` | Raw dicts with string keys (`.get("status")` about 147 times; `milestone`, `parent`, `blocked_by` likewise). |
| Same entities for the dashboard | `dashboard/schemas/entities.py` (Pydantic) | A third, independent copy of the entity model. |
| Session ledger, hooks audit, hook transcript, daemon run events | Constant tuples (`EVENT_KINDS`, `EVENT_EXTRA_FIELDS`), schema version numbers | Raw dicts, string keys, no formal schema. |
| ACP run events (schema 2) | `dataclass`es in `acp/events.py`, `tests/test_run_event_schema.py` | Typed, but no formal schema. |
| Runtime hook payloads | `hooks/adapters/*` | Raw dicts, string keys per runtime. |
| Dashboard API | `packages/dashboard-ui/openapi.json` | Schema-driven: NSwag generates the TypeScript client. The only end-to-end example. |
| webdev scenarios | `webdev/schema.py` | Schema generated from code (`get_scenario_schema_json`). |

Consequences: rules are duplicated and drift (config schema vs `if` chain; entity model written
three times, nothing checks they agree); magic-string keys surface typos and renames only in tests
or production; no versioning or legacy isolation except for the ledger and run events, so formats
cannot be changed safely.

This issue defines the one technical approach used everywhere, including telemetry and diagnostics.
It goes first: `docs--telemetry-schema`, `feat--diagnostic-levels-and-progress-events`,
`feat--harness-artifact-pointers` and `feat--run-telemetry-projection` are blocked by it and apply
the approach instead of inventing their own.

## Requirements
- REQ-1: Every persisted or exchanged structure (configs, front matter per entity type, ledgers, run events, normalized hook events, dashboard API models) MUST have a formal, machine-readable, versioned schema that is its single source of truth.
- REQ-2: Typed models (stdlib `dataclasses` / `TypedDict`) and key constants MUST be generated from or checked against the schemas; runtime dependencies stay `ruamel.yaml` only (generators and schema tooling are dev-time).
- REQ-3: Validation MUST run against the schema itself, not a hand-written copy; hand-written `if`-chain validators for schema-covered structures are removed.
- REQ-4: Raw dicts from YAML/JSON MUST be parsed into models at one boundary per structure; code past that boundary reads model fields, not string keys. A lint/test MUST fail when a schema key appears as a string literal outside generated code and boundary codecs.
- REQ-5: Versioning MUST follow one layout for all structures: one codec module per schema version, dispatch on the record's version field, one canonical in-memory model for consumers, previous-version codecs isolated in a legacy location tagged with the `MIN_SUPPORTED_PROTOCOL_VERSION` after which they are removed. Old records are read, never converted (see `docs--telemetry-schema` REQ-7).
- REQ-6: The dashboard Pydantic models and `openapi.json` MUST be generated from the same schemas, making schema -> Python -> OpenAPI -> TypeScript client one chain.
- REQ-7: Reference docs (`docs/topic--domain-model.md`, config reference) MUST be generated from or checked against the schemas.
- REQ-8: The chosen approach MUST be recorded as an ADR and in a `docs/topic--schemas.md` guide that the telemetry and diagnostics issues reference.
- REQ-9: Strict typing with static (pre-run) checks is the goal: generated models MUST be fully typed (no `Any` in their fields; enums as `Literal`/`Enum`, optional fields explicit), boundary codecs return those models instead of `Dict[str, Any]`, and a static type checker (`mypy --strict` or `pyright` strict, choice recorded in the ADR) MUST run on generated code and on every module migrated to models, in the test suite or CI, failing the build on errors. Today there is no type checker configuration in the repo and `Dict[str, Any]` appears about 823 times in `scripts/`; strict mode is widened module by module as structures migrate, never relaxed. TypeScript consumers (dashboard) keep `strict` with zero `any`/`as`, fed by the generated OpenAPI client.
- REQ-10: Rollout MUST be split into child issues; proposed order: (1) configs (schemas already exist), (2) entity front matter (most magic strings), (3) ledgers and events together with `docs--telemetry-schema`, (4) dashboard and OpenAPI.

## Options to evaluate (decided when the issue is planned)
- Schema language: JSON Schema 2020-12 per structure and version (standard, editor and LLM friendly, also covers YAML configs and front matter); OTel Weaver registry for telemetry attribute keys; Protobuf rejected for file formats read by LLMs unless a strong reason appears.
- Validation: a small stdlib validator for the JSON Schema subset in use (type, enum, required, pattern, additionalProperties, items, $ref) vs optional `jsonschema` with generated checks on hot paths (hooks).
- Codegen: own small generator (schema -> dataclasses + constants + docs) vs existing tools (`datamodel-code-generator`, Weaver templates) run at dev time with generated code committed and a drift check in tests.
- Type checker: `mypy --strict` vs `pyright` (strict), as a dev-time tool invoked from the test suite or CI; per-module strictness list that only grows.
- Direction for existing code-first schemas (webdev scenarios, ACP events): flip to schema-first or keep code-first with exported schema plus drift test.

## Acceptance Criteria
- [ ] ADR and `docs/topic--schemas.md` record schema language, validator, codegen and version layout.
- [ ] Child issues filed for the four rollout steps and linked.
- [ ] Pilot on repo and host config: validation runs from the JSON Schema files, hand-written chains removed, models generated.
- [ ] Magic-string lint/test in place for migrated structures.
- [ ] Static type checker configured in strict mode for generated models and migrated modules, run by the test suite or CI and failing on errors.
- [ ] Automated tests passing (`python .along/scripts/test.py -q`).
