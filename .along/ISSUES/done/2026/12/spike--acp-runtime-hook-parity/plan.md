# Plan: ACP runtime hook parity spike

Execution Mode: Direct

## Scope & Architecture

Measure, per runtime and OS, whether Along enforcement and observation survive when a runtime is driven
over ACP. Runtimes: Antigravity (`agy acp`), Claude Code (`@agentclientprotocol/claude-agent-acp` via
`npx`), Codex (`codex-acp` via `npx`), OpenCode (`opencode acp`). Kimi is optional (only if installed).

Constraints:
- Probes run against a throwaway repository under the session temp dir, never this repo: `git init`,
  `along init <tmp> --profile standard` (with hooks for the runtime under test), one issue with an approved
  plan, `along start` bound for the probe session.
- Adapters run through `npx` / `uvx` only; no global installs (`[gate: cli_safety]`).
- Probes use the operator's existing logins; the spike makes real model calls (one short prompt per
  runtime and scenario). Results never include tokens or account data.
- The probe client is a dev tool, not an engine: it lives at `tests/conformance/acp_probe.py` and is not
  collected by the default test run; recorded NDJSON traffic goes to `tests/fixtures/acp/<runtime>/` after
  redaction and becomes the seed of the bridge's replay tests.

## Steps

### Step 1: Probe client
- **Changes**: `tests/conformance/acp_probe.py` (Python, stdlib JSON-RPC over stdio, optional
  `agent-client-protocol` models if available): `initialize`, `session/new` (cwd = probe repo),
  `session/set_mode` when offered, `session/prompt`, `session/cancel`, `session/resume` / `load` after a
  bridge restart; answers `session/request_permission` by policy (`allow` / `reject`); logs all traffic as
  NDJSON with timestamps; redacts with `telemetry.redactor.Redactor`.
- Scenarios (one prompt each): (a) run `git status`; (b) create `probe.txt` in the repo; (c) run a shell
  command that an Along PreToolUse gate denies in the probe repo (for example an edit outside the
  workspace); (d) ask for a sub-task that the runtime would delegate to a native subagent.
- `tests/conformance/README.md`: how to run, what it costs, where results go.
- **Verification**: a hermetic unit test for the NDJSON logger and redaction with a fake agent script
  (`tests/test_acp_probe_logger.py`, collected by the default run).

### Step 2: Windows runs
- Run all scenarios for each runtime on this machine. Record per runtime: hook events in
  `.along/.session/<slug>/events.jsonl` (yes/no, which kinds), deny effective in (c), which calls arrived
  as permission requests and what reject did, available modes, token usage in updates or prompt response,
  subagent visibility in (d), resume after restart, Windows-specific failures.

### Step 3: Linux runs
- Same scenarios inside the container from `feat--isolated-environment-docker` (`along env up`), adding
  headless auth notes (for `agy`: cached credentials from one interactive login).

### Step 4: Verdict
- Result table (runtime x OS x dimension) and per-runtime verdict (ACP adapter / native bridge /
  one-shot fallback) written into the spike issue and into `feat--acp-runtime-bridge` (rollout order,
  REQ-6). If Claude Code or Codex needs a native bridge, record it with `along decision create`
  superseding or amending `ADR-2026-12-09--acp-first-runtime-bridge`.
- Redacted traffic fixtures committed under `tests/fixtures/acp/`.

## Verification Plan
- `python .along/scripts/test.py tests/test_acp_probe_logger.py -q`, then `python .along/scripts/test.py -q`.
- `along sanitize`; `along lint` (fixtures contain no secrets; ASCII typography in docs).
- Review of the fixtures for leaked paths or account identifiers before commit.

## Requirement -> Step map
| Requirement | Steps |
| :--- | :--- |
| REQ-1 hooks and deny | 1, 2, 3 |
| REQ-2 permissions, modes, usage, resume | 1, 2, 3 |
| REQ-3 Windows and Linux | 2, 3 |
| REQ-4 verdict and rollout order | 4 |

## Risks
- Adapter or CLI versions move quickly: record exact versions with every result.
- A runtime may need an extra login in the container: document it, do not automate credential entry.
- Real model calls cost a little; scenarios are kept to one short prompt each.

## Revision 2 (2026-12-16T12:23:53Z, along plan revise)

Reason: Order after bug--init-relative-hook-command and bug--codex-hooks-not-enforced, re-probe Codex on Windows, run Linux container scenarios, write verdict into feat--acp-runtime-bridge, and close spike

# Plan: ACP runtime hook parity spike (Revision 2: post-bugfix Codex re-probe, Linux container runs, verdict & closeout)

Execution Mode: Direct

Order in Line A: #3 (resumes ONLY after `bug--init-relative-hook-command` and `bug--codex-hooks-not-enforced` are merged and global hooks refreshed)

## Prerequisite & Completed Baseline

- **Completed so far**:
  - Step 1 (`tests/conformance/acp_probe.py`, `tests/conformance/README.md`, `tests/test_acp_probe_logger.py`) is implemented and passing.
  - Step 2 (Windows runs for `agy` 1.5.27, `opencode` 2.4.2, `claude-agent-acp` 0.117.1, and initial `codex-acp` 2.14.0) is recorded in `.along/ISSUES/spike--acp-runtime-hook-parity.md` with redacted fixtures under `tests/fixtures/acp/`.
- **Hard blockers before Step 2b / Step 3**:
  1. `bug--init-relative-hook-command` MUST land first so `along init` on a fresh throwaway probe repo (both on Windows and inside the Linux container) no longer writes broken `python scripts/along_hook.py` project hooks (`acp_probe.py setup` can then run standard `along init` without workarounds).
  2. `bug--codex-hooks-not-enforced` MUST land first so the Codex column in BOTH the Windows and Linux tables measures real `codex-acp` ACP capabilities rather than the broken flat `hooks.json` manifest.

## Remaining Steps

### Step 2b: Re-verify Windows `acp_probe.py setup` (fresh `along init`) and re-run Windows `codex-acp` scenarios
- **Changes**: `tests/conformance/acp_probe.py` (remove any workaround in `setup` that had to skip or patch `along init` hooks if present; verify `acp_probe.py setup` runs standard `along init`), `tests/fixtures/acp/codex/`, `.along/ISSUES/spike--acp-runtime-hook-parity.md`.
- Refresh global hooks (`along hook install --runtime codex --global`) after `bug--codex-hooks-not-enforced` lands.
- Re-run all `acp_probe.py` scenarios on Windows for `codex` (`handshake`, `status`, `create`, `deny`, `cancel`, `resume`, `subagent`) plus one smoke `status`/`deny` check on a fresh `along init` probe repo for `claude` to confirm `bug--init-relative-hook-command` is gone end-to-end.
- Update the Windows results table in `spike--acp-runtime-hook-parity.md` (recording session key `codex--<sessionId>`, `edit` and `deny` ledger events, Stop gate behavior on `test_before_stop` / `unresolved_gate_denial`, and redacted NDJSON fixtures in `tests/fixtures/acp/codex/`).

### Step 3: Linux container runs (`along env up`) across all 4 runtimes
- **Changes**: `tests/conformance/acp_probe.py` (only if Linux path/process-group edge cases appear), `tests/fixtures/acp/<runtime>/` (Linux notes or OS-tagged metadata if wire behavior differs), `.along/ISSUES/spike--acp-runtime-hook-parity.md` (`## Results: Linux`).
- Bring up the isolated Linux container from `feat--isolated-environment-docker` (`along env up` / Docker Ubuntu image with Along installed globally into `~/.along/bin` and global hooks installed).
- Document exact headless auth setup per runtime inside Linux (without automating credential entry or storing secrets):
  - `agy acp`: verify whether cached login credentials copied/mounted from one interactive login work headlessly on Linux (and whether Xvfb/DBus/keyring is needed or plain file token cache suffices); if `agy` Linux binary or headless auth has a blocker, record the exact error and fallback.
  - `claude-agent-acp@0.117.1`: verify with `ANTHROPIC_BASE_URL` pointing to host/local inference (`host.docker.internal`) or standard login token.
  - `codex-acp@2.14.0`: verify with cached `~/.codex/auth.json` login (redacting `_auth/status_update` email via `ProbeRedactor`).
  - `opencode acp`: verify with configured model provider (`OPENCODE_CONFIG_CONTENT` / local endpoint).
- Run `handshake`, `status`, `create`, `deny`, `cancel`, `resume`, `subagent` in a fresh throwaway probe repo (`git init` + `along init --profile standard`) inside Linux for each available runtime.
- Record the complete Linux matrix (`Hooks fire over ACP`, `Session key in ledger`, `PreToolUse deny`, `Stop gates`, `session/request_permission`, `Modes`, `Token usage`, `Cancel`, `Resume after restart`, `Subagent visible`, `Auth`) with exact CLI and adapter versions.

### Step 4: Per-runtime verdict, `feat--acp-runtime-bridge` rollout order, ADR check, and spike closeout
- **Changes**: `.along/ISSUES/spike--acp-runtime-hook-parity.md` (`## Outcome` section + Acceptance Criteria checked), `.along/ISSUES/feat--acp-runtime-bridge.md` (update REQ-6 rollout order and runtime-specific notes such as OpenCode Stop `-32603` error mapping and adapter version pins), optional ADR via `along decision create` ONLY if a runtime fails hook parity and requires a native bridge instead of ACP.
- Write `## Outcome` in `spike--acp-runtime-hook-parity.md` (mandatory for closing `spike--*` issues per `ADR-2026-10-19--entity-model-slimmed`):
  - Per-runtime transport verdict (`ACP native`: `agy acp`, `opencode acp`; `ACP adapter`: `claude-agent-acp`, `codex-acp`; or `native bridge / one-shot fallback` if any Linux gap is found).
  - Exact bridge engineering requirements discovered by the probe that `feat--acp-runtime-bridge` MUST handle:
    1. Stop-gate rejection surfacing differences: OpenCode surfaces a Stop hook failure as JSON-RPC error `-32603` on `session/prompt`, whereas Claude feeds Stop gate stderr back into the agent turn; the ACP bridge must normalize both without crashing the run.
    2. Host-agent environment scrubbing (`_HOST_AGENT_VARS` / `_HOST_AGENT_VAR_PREFIXES` from `acp_probe.py`): `BaseRunner` / `AcpBridge` must strip leaked parent `CLAUDE_*` / `SESSION_ENV_VARS` before spawning ACP servers.
    3. Account email redaction on `_auth/status_update` (`RE_EMAIL` in transcript/event redaction).
    4. Mode mapping per runtime (`agy`: `accept-edits`/`auto`/`plan`; `claude-agent-acp`: `acceptEdits`/`auto`/`plan`; `codex-acp`: `read-only`/`workspace-write`/`agent`; `opencode`: config option `mode`) so unattended runs use non-bypass ACP modes where hooks + escalations stay active.
- Update `feat--acp-runtime-bridge.md` REQ-6 (and `feat--acp-runtime-bridge/plan.md` if any rollout detail changed).
- Close the spike cleanly via the completion checklist: run tests, check fixture redaction, commit via `/along-commit`, and wrap via `along wrap acp-runtime-hook-parity --summary "..." (--no-decisions | --decisions ...)`.

## Verification Plan
- `python .along/scripts/test.py tests/test_acp_probe_logger.py -q`
- Scan `tests/fixtures/acp/` for zero leaked usernames, home paths, emails, or tokens (`ProbeRedactor` idempotency check + `along lint`).
- `along sanitize` and `along lint`.
- `along doctor --entities` clean after spike closeout.

## Requirement -> Step map
| Requirement | Steps |
| :--- | :--- |
| REQ-1 hooks and PreToolUse deny across all 4 runtimes | 2b (Codex Windows re-probe), 3 (Linux) |
| REQ-2 permissions, modes, usage, resume | 2b, 3 |
| REQ-3 Windows and Linux (container + headless `agy` auth) | 2b, 3 |
| REQ-4 per-runtime verdict, `feat--acp-runtime-bridge` rollout order, closeout | 4 |

## Revision 3 (2026-12-16, requirement change agreed with the maintainer)

Reason: The maintainer will not spend the subscription token on Linux to unblock `agy`, and wants local-model
coverage for the codex and pi rows. This revision supersedes Step 3's `agy` item and adds Steps 2c and 2d. Steps
not named here are unchanged from Revision 2.

### Changed requirements
- **REQ-3 (Linux, agy): BLOCKED, not measured.** Linux `agy acp` needs a Google account login inside the
  container. No local-model path exists through `agy acp`. Do NOT run the `agy` Linux scenarios, do NOT spend
  the maintainer's subscription token on Linux, and do NOT automate or store credentials. Record the blocker
  reason in the spike issue `## Results: Linux` section and keep the `agy` Linux row as `BLOCKED`.
- **REQ-3 (Windows, agy and codex): subscription runs are labelled "Windows, subscription".** They use the
  maintainer's own cloud login, so they are cloud-model results. Never present them as local-model results.
- **REQ-5 (new): `codex-acp` on a local OpenAI-compatible endpoint (llama.cpp, `along-local`,
  `wire_api = "responses"`).** Same dimensions as REQ-1 and REQ-2. The probe already has this path
  (`acp_probe.py`, `_codex_acp_config_toml`, `run_probe(..., inference=...)`).
- **REQ-6 (new): `pi`.** First check whether the installed `pi` speaks ACP. `pi --mode rpc` is NOT ACP. If it
  does not, record `pi` as not applicable and point to `feat--pi-custom-endpoint-support` and
  `feat--interactive-harness-inference-launch`.
- **REQ-7 (new, out of scope): Antigravity SDK.** `google-antigravity` with `LocalOpenAIAgentConfig` is not an
  ACP server and is not measured here. Any SDK-based ACP adapter needs its own issue. Its results must never be
  attributed to `agy acp`.

### Added steps

### Step 2c: `codex-acp` local-model run on Windows (REQ-5)
- **Changes**: `tests/fixtures/acp/codex-local/` (redacted NDJSON), `.along/ISSUES/spike--acp-runtime-hook-parity.md`.
- Run `handshake`, `status`, `create`, `deny`, `cancel`, `resume`, `subagent` through `acp_probe.py` with the
  local llama.cpp endpoint (`inference` set). Record the same matrix as the Windows codex row. Keep the
  fixture directory separate from the subscription `codex/` fixtures.
- Record the exact endpoint wire API and model name, with no secrets.

### Step 2d: `pi` ACP check (REQ-6)
- Check whether the installed `pi` answers `initialize` over ACP. If it does, run the same scenarios and record
  them. If it does not, write `not applicable (no ACP)` with the version and the command output that shows it.

### Revised Step 3 (Linux)
- Run only the Linux container scenarios that do not need a cloud login: `claude-agent-acp` via a local endpoint
  (`host.docker.internal`) and `opencode acp` via its configured local provider.
- `codex-acp` on Linux: the endpoint comes from Along inference config (`~/.along/config.yaml`,
  `inference.endpoints.<name>`), exactly as on Windows. Any OpenAI-compatible endpoint is valid: the local
  llama.cpp one (REQ-5) or a cloud one such as DeepSeek. Codex's own login (`~/.codex/auth.json`) is NOT used
  on Linux and no Linux run depends on it. How the container picks up the host's Along config is a separate
  question to check during the run; it is not a reason to fall back to the Codex login.
- `agy` on Linux: BLOCKED, see above. Do not run it.
- Acceptance for Linux: the matrix covers only the rows that ran. Rows that did not run are marked BLOCKED or
  NOT RUN, with the reason.

### Outcome changes (Step 4)
- The verdict table has rows for `codex-local` (REQ-5) and `pi` (REQ-6, or N/A). `agy` Linux is BLOCKED.
- `agy` verdicts are labelled subscription (Windows) and BLOCKED (Linux). No local-model verdict for `agy` is
  possible in this spike. A local `agy` path would need a new issue (REQ-7).

### Status
- Plan approval: this revision changes scope, so the maintainer must re-confirm the plan before any step of
  Revision 3 runs (`along plan approve` after their yes). Until then, Steps 2c, 2d and the revised Step 3 do not run.

## Revision 4 (2026-12-17, inference routing rule and scope expansion, agreed with the maintainer)

Reason: The maintainer requires that every harness Along launches (tests, WebDev, orchestration, the ACP probe,
Windows and Linux) runs only through the Along inference config, and that the maintainer can switch that config
between a local and a cloud model without code changes. This revision makes that rule part of this spike instead
of separate tickets. It supersedes the Revision 3 wording on Codex auth and absorbs the scope of
`feat--interactive-harness-inference-launch` and `feat--pi-custom-endpoint-support` for the runtimes listed below.
Those two tickets are not closed here; the maintainer decides their status after this spike.

### Routing rule (normative for all steps and all code this spike touches)
1. Along runs every harness only through the inference config in `~/.along/config.yaml`
   (`inference.endpoints.<name>`, `default`). Along reads the selected endpoint, adapts it to the specific
   harness (`claude`, `codex`, `opencode`, `pi`, `dsh`), and launches the harness through it.
2. The endpoint may be local (llama.cpp) or cloud (for example DeepSeek, or any OpenAI-compatible service).
   Switching the model or provider means editing that config. No code, test or probe change is needed.
3. A harness must never use its own login or subscription as the inference source: no `~/.codex/auth.json`, no
   Google/ChatGPT account login, no OAuth, no host authentication. Along removes host variables that would carry
   such authentication before it spawns the harness, as `_child_env` does in `acp_probe.py`.
4. The same rule applies on Windows and Linux, in tests, in the ACP probe, in WebDev, and in orchestration.
   The Linux container receives the same Along config as the host. How it receives it is a step to verify (Step 3).
5. Explicit exception: `agy` (Antigravity) cannot be routed through the Along config in this codebase. Its runs use
   the maintainer's subscription on Windows only and are labelled as such. `agy` on Linux is BLOCKED. This
   exception is not general permission for other harnesses to use a subscription.

### Added scope
- **Step 5: Config-only launch for every harness (`pi`, `dsh`, plus recheck of `claude`, `codex`, `opencode`).**
  - `pi`: generate a run-scoped `PI_CODING_AGENT_DIR/models.json` from the selected endpoint. Never edit the
    global `~/.pi/agent/models.json`. Remove the temp dir after the run. Result of Step 2d decides whether this
    also applies to ACP (if `pi` speaks ACP) or only to the non-ACP runner.
  - `dsh`: verify the wire API it needs, map `DEEPSEEK_BASE_URL` / `DEEPSEEK_API_KEY` / model from the Along
    endpoint, and refuse cleanly if the endpoint lacks that wire API.
  - `claude`, `codex`, `opencode`: confirm that `--inference` is the only source for ACP and runner launches.
    Remove any code path that reads a harness login cache.
  - Interactive launch (`along <harness> --inference <name>` in the working directory) for the same five
    harnesses. This is the scope of `feat--interactive-harness-inference-launch` REQ-1 and REQ-2.
- **Step 6: Enforcement tests (hermetic, collected by the default run).**
  - A runner or probe call with no inference endpoint for a routed harness fails with a non-zero exit and does not
    fall back to a login.
  - Host auth variables are removed from the child environment for every routed harness.
  - No code path reads `~/.codex/auth.json` or the pi/opencode/dsh global config.
  - `--dry-run` does not call `ensure`; secrets are redacted in dry-run payloads, run records and fixtures.
- **Step 7: Documentation (same change as the code, not later).**
  - Update `docs/topic--local-inference.md`, `docs/topic--multi-runtime-orchestration.md` and the runtime docs
    so they state the routing rule and the `agy` exception in the same words as this revision.
  - Check `doc-manual-lock` and `doc-routing-compliance` before editing; if a gate blocks the edit, record the
    blocker in the spike and ask the maintainer. Do not bypass gates.

### Changed acceptance
- [ ] Every routed harness (`claude`, `codex`, `opencode`, `pi`, `dsh`) runs on Windows and Linux only through
      the Along inference config, with a local endpoint and one cloud endpoint each where the harness supports it.
- [ ] Step 6 tests pass in the default run.
- [ ] Docs in Step 7 state the same rule, with the `agy` exception, and the rule matches the code.
- [ ] `agy` rows are labelled "subscription, Windows" and "BLOCKED, Linux"; no other harness has a subscription row.

### Status
- Plan approval: this revision adds implementation scope and a routing rule. The maintainer must re-confirm before
  Step 5 or later runs. Steps 2c, 2d and the revised Step 3 wait for the same approval.
- **Superseded by Revision 5** (the Steps 5-7 scope and their tests and docs moved out of this spike).

## Revision 5 (2026-12-17, split agreed with the maintainer; supersedes Revision 4 scope)

Reason: Routing implementation (Revision 4 Steps 5-7) is a feature, not a measurement. It is blocked by
`debt--compose-style-env-references` (the config schema changes from `api_key_env` to `${VAR}`), so doing it inside
this spike would be rewritten later. It now lives in `feat--harness-config-only-routing`, blocked by that debt.
This spike stays a measurement spike and closes after its verdict is written.

### Scope of this spike (unchanged files, no production code)
- Steps 1, 2 and 2b are done or unchanged.
- Step 2c (`codex-acp` local-model run on Windows, REQ-5) and Step 2d (`pi` ACP check, REQ-6) run as in Revision 3.
- Revised Step 3 (Linux) runs as in Revision 3: `claude-agent-acp` via `host.docker.internal`, `opencode` via its
  configured local provider, `codex-acp` via the Along inference config (`--inference`, never `~/.codex/auth.json`),
  `agy` BLOCKED.
- Step 4 (verdict, rollout order, closeout) as in Revision 2, with the Revision 3 `agy` labelling.

### Routing rule for the spike's runs (applies to 2c, 2d, 3; no code change)
- Every run uses the Along inference config (`~/.along/config.yaml`, `--inference <name>`). The probe never reads a
  harness login cache. The implementation of the rule for all harnesses is in `feat--harness-config-only-routing`.
- `agy` on Windows is the only subscription run, labelled "Windows, subscription". `agy` on Linux is BLOCKED.

### Cloud endpoint
- The host config has only the `local` endpoint today. Live cloud runs are not part of this spike. The spike
  records only local-endpoint results. If the maintainer adds a cloud endpoint with a key later, a re-run is a new
  revision.

### Mode and verification
- `Execution Mode: Direct`. The spike touches the probe, fixtures and the spike issue. It does not touch
  production inference, runner or CLI code, so Role-Based is not required.
- `verify` stays `{tests: affected}`: the spike changes only `tests/conformance/` and fixtures, and its hermetic
  logger test is the check.

### Status
- Plan approval: this revision needs the maintainer's yes (`along plan approve acp-runtime-hook-parity`). Until then
  no step of Revision 5 runs.
