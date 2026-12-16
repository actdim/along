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
