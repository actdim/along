---
protocol: along
protocol_version: "4.9.1"
slug: compose-style-env-references
type: debt
status: done
completed: 2026-12-19
priority: high
created: 2026-12-15
updated: 2026-12-19
agent: claude-code
tags: [config, secrets, host-config, inference]
blocked_by: []
related: [debt--unified-host-config-yaml, feat--host-local-inference-endpoint, debt--unified-repo-config-yaml]
plan_status: approved
---

# Config env references: Docker Compose syntax, no *_env keys

The operator's intent for every Along config file: keys stay plain (`api_key`, `bot_token`,
`cookie_secret`), and a value may reference an environment variable, as in Docker Compose. Secrets are
then written as references in the config and their values live in `~/.along/.env` or the process
environment.

What exists today (2026-12-15):

- One interpolator, `scripts/alongkit/envcfg.py` (`ENV_VAR_RE`, `resolve_env_string`, `interpolate_data`,
  `has_env_ref`), with the syntax `${env:VAR}` / `${env:VAR:-default}`. It is used by `hostconfig`,
  `service_config`, `orchestration_profiles`, `webdev/config.py`, `webdev/schema.py`, `along_feedback.py`,
  `config/along-host-config.example.yaml`, `.env.example`, `tests/webdev/*/scenario.yaml|pipeline.yaml`,
  docs (`topic--cli-reference`, `topic--multi-runtime-orchestration`, `topic--vps-service-and-access`,
  `topic--webdev-verification`) and skills (`along-feedback`, `along-webdev`).
- `envcfg.py` is not in the latest release tag `v4.9.5`, so the `${env:...}` syntax is unreleased and can be
  replaced without a compatibility layer.
- One key breaks the "plain keys" rule: `inference.endpoints.<name>.api_key_env` (holds a variable name;
  `scripts/alongkit/inference.py`, `commands/inference.py`, `hostconfig.EXAMPLE_TEMPLATE`, schema, docs).
  `hostconfig.check_env_var_names()` exists only to validate `*_env` keys.
- No other `*_env` config keys exist (internal names such as `Launch.secret_env` are code, not config).

Chosen syntax: Docker Compose interpolation, the most widely known form (Compose, `envsubst`, many
CI systems): `${VAR}`, `${VAR:-default}` (unset or empty), `${VAR-default}` (unset), `${VAR:?message}` and
`${VAR?message}` (required, error), `$$` for a literal `$`. Bare `$VAR` is not interpolated (avoids false
matches in shell snippets).

## Requirements
- REQ-1: `envcfg` MUST interpolate Docker Compose syntax (`${VAR}`, `${VAR:-default}`, `${VAR-default}`, `${VAR:?message}`, `${VAR?message}`, `$$` escape) in every config file it serves today, and MUST NOT accept `${env:VAR}` any more.
- REQ-2: A required reference whose variable is missing MUST fail the load with an error naming the config key path and the variable, never its value.
- REQ-3: Config keys MUST be plain names: `inference.endpoints.<name>.api_key_env` is replaced by `api_key` holding a reference such as `${LLAMA_LOCAL_API_KEY}`; `check_env_var_names()` and every other `*_env` config handling are removed.
- REQ-4: The secret guard MUST accept a secret-looking key only when its value is empty or contains a reference, and consumers that need the variable NAME (Codex `env_key`, OpenCode `{env:NAME}`) MUST derive it from a value that is exactly one `${NAME}` reference, and fall back to passing the resolved value through a generated variable otherwise.
- REQ-5: Fields that carry code where `${...}` is literal text (webdev `services.*.env` and any script bodies) MUST stay uninterpolated through `envcfg` preserve paths, with a test.
- REQ-6: All examples, docs, skills, `.env.example` and test fixtures MUST use the new syntax; `along doctor` MUST flag a leftover `${env:` with the rewritten form.

## Acceptance Criteria
- [x] `envcfg` implements the Compose forms with unit tests per form, including `$$` and the required-variable error.
- [x] No `${env:` in code, configs, docs, skills or fixtures (grep check), doctor hint for leftovers.
- [x] `api_key_env` gone; `api_key: ${VAR}` works for every runtime row of `along inference env` (Codex and OpenCode still receive a variable name, never the value).
- [x] Secret guard and redaction tests: literal secrets refused, references accepted, values never printed.
- [x] Automated tests passing
