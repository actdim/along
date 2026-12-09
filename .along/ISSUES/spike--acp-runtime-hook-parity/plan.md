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
