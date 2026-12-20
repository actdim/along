---
protocol: along
protocol_version: "4.9.1"
slug: harness-config-only-routing
type: feat
status: done
completed: 2026-12-20
priority: high
created: 2026-12-17
updated: 2026-12-20
agent: claude-code
tags: [inference, runner, docs]
milestone: v5.0.0-agent-run-protocol-and-observability
blocked_by: [debt--compose-style-env-references, debt--unified-repo-config-yaml, feat--repo-test-along-home, bug--codex-acp-headless-gaps]
related: [spike--acp-runtime-hook-parity, feat--interactive-harness-inference-launch, feat--pi-custom-endpoint-support, feat--acp-runtime-bridge]
verify: {tests: required, scope: '', reason: 'Changes production inference, runner and CLI code plus tests and docs', tracked_by: '', checks: []}
plan_status: approved
---

# Route every Along harness only through the inference config (Step 5-7 of acp-runtime-hook-parity)

## Problem
Along must launch every harness (`claude`, `codex`, `opencode`, `pi`, `dsh`) only through the inference
config in `~/.along/config.yaml` (`inference.endpoints.<name>`, `default`). Today `pi` and `dsh` are not routed,
interactive launch is missing, and the docs describe only three harnesses. The maintainer must be able to switch
between a local and a cloud model by editing that config. This work was split out of
`spike--acp-runtime-hook-parity` (Revision 4 of its plan), which stays a measurement spike.

## Routing rule (normative)
1. Along reads the selected endpoint from `~/.along/config.yaml`, adapts it to the harness, and launches the harness through it.
2. The endpoint may be local (llama.cpp) or cloud (for example DeepSeek, any OpenAI-compatible service).
3. A harness never uses its own login or subscription as inference source: no `~/.codex/auth.json`, no Google or ChatGPT account login, no OAuth. Host variables that carry such authentication are removed from the child environment.
4. Same rule on Windows and Linux, in tests, in the ACP probe, in WebDev and in orchestration.
5. Exception: `agy` (Antigravity) is not routable through the Along config here. Its runs use the maintainer's subscription on Windows only and are labelled as such. It is out of scope.

## Requirements
- REQ-1: `pi` MUST be launched with a run-scoped `PI_CODING_AGENT_DIR/models.json` generated from the selected endpoint; the global `~/.pi/agent/models.json` MUST NOT be modified, and the temp dir MUST be removed after the run.
- REQ-2: `dsh` MUST map `DEEPSEEK_BASE_URL`, `DEEPSEEK_API_KEY` and the model from the selected Along endpoint, and MUST refuse with a non-zero exit if the endpoint lacks the wire API `dsh` speaks.
- REQ-3: `claude`, `codex` and `opencode` MUST take `--inference` as their only inference source for ACP, runner and interactive launches; any code path that reads a harness login cache MUST be removed.
- REQ-4: Interactive launch `along <harness> --inference <name>` MUST work in the working directory for all five harnesses (scope of `feat--interactive-harness-inference-launch` REQ-1, REQ-2).
- REQ-5: A routed harness called with no selected endpoint MUST exit non-zero and MUST NOT fall back to a login.
- REQ-6: `--dry-run` MUST NOT call `ensure`; secrets MUST be redacted in dry-run payloads, run records and fixtures.
- REQ-7: The rule above MUST be written in `docs/topic--local-inference.md`, `docs/topic--multi-runtime-orchestration.md` and the runtime docs, in the same words, with the `agy` exception. Check `doc-manual-lock` and `doc-routing-compliance` before editing.

## Open Questions (For Maintainer Review Before Planning)
- **Q1 (Overlap with `feat--pi-custom-endpoint-support` and `feat--interactive-harness-inference-launch`)**: REQ-1..REQ-6 absorb both sibling tickets for `claude`, `codex`, `opencode`, `pi`, and `dsh`. Should those two backlog issues be superseded/closed into `feat--harness-config-only-routing`, or completed first as dependencies?
- **Q2 (CLI command surface for REQ-4)**: REQ-4 states `along <harness> --inference <name>` (5 top-level harness commands: `along claude`, `along codex`, `along opencode`, `along pi`, `along dsh`), whereas `feat--interactive-harness-inference-launch` recommends `along inference launch <runtime>` / `along run <runtime> --interactive` to share binary resolution and avoid top-level CLI subcommand sprawl. Decide exact command syntax.
- **Q3 (Live cloud endpoint testing)**: Host `~/.along/config.yaml` currently has only `local`. Confirm whether cloud endpoint acceptance is verified hermetically via mock endpoints + `tests/along-home/` (`feat--repo-test-along-home`), or live against a configured cloud API key.
- **Q4 (Container config propagation for `along env` vs tests)**: Test-suite container propagation lives in `feat--repo-test-along-home` (`tests/along-home/`). Clarify whether production `along env` should also support explicit `--inference-config <path>` cleanly without copying host personal secrets.

Proposed defaults (2026-12-17, see `plan.md`): Q1 parent with two children (`parent:` set in feat--pi-custom-endpoint-support and feat--interactive-harness-inference-launch), Phase A here, then the children, then Phase B (docs, acceptance); Q2 `along inference launch <runtime> [<endpoint>]`; Q3 hermetic mocks + opt-in `cloud-test` in `tests/along-home/`; Q4 `along env` propagation in a follow-up issue; new Q5 remove `--base-url`; new Q6 `health_check: false` for cloud endpoints.

## Acceptance Criteria
- [x] REQ-1 to REQ-7 implemented, each with hermetic tests in the default run (mock endpoint, no network).
- [x] Every routed harness runs through the config with a local endpoint on Windows. Live cloud runs wait until the maintainer adds a cloud endpoint with a key to `~/.along/config.yaml`; hermetic cloud tests cover the rest. (Verified 2026-12-20 against default `local` `http://127.0.0.1:8080` `qwen35-9b`: all 5 headless runs `along run <rt> --adhoc -p "Reply with OK"` exited `0` with `outcome: "done"` and `text: "OK"`; `dsh 0.2.2-rc.5` fixed via Cordis `--patch along-patch.yml`, omitting `--model`, and `final`/camelCase usage parsing; `ALONG_LIVE_INFERENCE=1 tests/test_inference_integration.py` passed `7/7`, `0` skipped; all 5 `along inference launch <rt> --dry-run` clean; bounded non-TTY launch smoke confirmed `opencode` TUI and `dsh` web UI stay alive and `pi` exits `0` on EOF, while `claude` and `codex` hit non-TTY/`TERM=dumb` guards requiring a real interactive terminal.)
- [x] Docs state the rule and the `agy` exception, and match the code.
- [x] `along lint` and `along sanitize` clean; `python .along/scripts/test.py -q` green.
