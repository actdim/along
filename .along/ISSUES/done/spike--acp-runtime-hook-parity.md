---
protocol: along
protocol_version: "4.9.1"
slug: acp-runtime-hook-parity
type: spike
status: done
completed: 2026-12-17
priority: high
created: 2026-12-09
updated: 2026-12-17
agent: claude-code
tags: [acp, runtime, hooks, spike]
milestone: v5.0.0-agent-run-protocol-and-observability
blocked_by: [bug--init-relative-hook-command, bug--codex-hooks-not-enforced]
related: [feat--acp-runtime-bridge, spike--headless-runtimes-on-linux, feat--harness-config-only-routing, bug--linux-container-acp-hook-gaps, bug--codex-acp-headless-gaps]
plan_status: approved
verify: {tests: affected, reason: Spike changes only the hand-run ACP probe and its hermetic test; run tests for the touched files}
---

# ACP adapters: do native hooks, permissions and usage survive (agy, claude-agent-acp, codex-acp, opencode)

## Problem

`ADR-2026-12-09--acp-first-runtime-bridge` makes an ACP client the default runtime transport, including
Claude Code and Codex through adapters, on one condition: Along gates are enforced by each runtime's native
hooks, so those hooks must still fire when the runtime is driven over ACP. ACP itself has no hooks, and
`session/request_permission` is optional for the agent. The Claude Agent SDK may not load settings files
unless `settingSources` is set, and it is unknown how `claude-agent-acp` configures it.

Known so far (2026-12-09, Windows): `agy acp` (Antigravity ACP Server 1.5.27) answers `initialize` and
`session/new` with `loadSession`, session `resume`, `close`, `load`, `list`, `fork`, HTTP MCP, a model list
and `_meta.antigravity.systemPrompt.append`. `agy -p --output-format json` works with piped stdout. This
contradicts the 2026-10 verdict of `spike--headless-runtimes-on-linux` that Antigravity has no headless CLI.

## Requirements
- REQ-1: For `agy acp`, `claude-agent-acp`, `codex-acp` and `opencode acp`, the spike MUST record whether
  the runtime's Along hooks fire (a ledger event appears in `.along/.session/<slug>/events.jsonl`) and
  whether a PreToolUse deny blocks the tool call, using one harmless prompt per runtime.
- REQ-2: The spike MUST record which tool calls arrive as `session/request_permission`, which ACP modes
  exist (`session/set_mode`), whether token usage is reported, and whether `session/resume` restores
  context after the bridge process restarts.
- REQ-3: The spike MUST record the result on Windows and on Linux (container image of
  `feat--isolated-environment-docker`), including headless auth for `agy`.
  - Status (2026-12-17): Windows measured for agy (Windows, subscription), opencode, claude, codex (Windows, subscription), and codex-local (`--inference local`). Linux measured for claude, opencode, and codex.
    `agy` on Linux is BLOCKED: the container needs a Google account login (cloud model only, no local
    model path through `agy acp`). Do not spend the maintainer's subscription token on Linux to unblock it.
    Windows `agy` and subscription `codex` results use the maintainer's own subscription login (cloud models), so they
    are recorded as "Windows, subscription" and must not be read as local-model results.
- REQ-5 (added 2026-12-16): The spike MUST record, for `codex-acp` on a local OpenAI-compatible endpoint
  (llama.cpp), the same REQ-1/REQ-2 dimensions. The probe already has this path
  (`tests/conformance/acp_probe.py`, `_codex_acp_config_toml`: provider `along-local`, `wire_api = "responses"`).
  Status: MEASURED (2026-12-17, fixtures in `tests/fixtures/acp/codex-local/`).
- REQ-6 (added 2026-12-16): `pi` is in scope only as "ACP support unverified". First check whether the installed
  `pi` speaks ACP at all. `pi --mode rpc` is NOT ACP. If it does not, record `pi` as not applicable here and
  point to `feat--pi-custom-endpoint-support` and `feat--interactive-harness-inference-launch`.
  Status: MEASURED (2026-12-17): `pi 1.8.0` does not speak ACP (`not applicable (no ACP)`).
- REQ-7 (added 2026-12-16): `agy` alternative local path, the Antigravity SDK (`google-antigravity`,
  `LocalOpenAIAgentConfig` to a local OpenAI-compatible server), is NOT an ACP server and is out of this
  spike's probe. Any SDK-based ACP adapter needs its own issue; its results must not be attributed to `agy acp`.
  Status: OUT OF SCOPE (declined by maintainer; no issue planned).
- REQ-4: The spike MUST end with a per-runtime verdict (ACP adapter / native bridge / one-shot fallback)
  that `feat--acp-runtime-bridge` uses as its rollout order.

## Results: Windows (2026-12-12, re-probed 2026-12-16 / 2026-12-17)

Probe: `tests/conformance/acp_probe.py`, throwaway repo from `acp_probe.py setup` (`along init --profile standard`, consumer global hooks only after `bug--init-relative-hook-command`). Redacted traffic in `tests/fixtures/acp/<runtime>/`.

Note: `agy 1.5.27` and subscription `codex-acp 2.14.0` below are **Windows, subscription** runs against cloud models (`gemini` / `gpt-6-luna`), not local-model runs. `codex-local` and `claude-agent-acp` were measured against local `D:\Tools\LLMHost` (`http://127.0.0.1:8080`, model `local`).

| Dimension | agy 1.5.27 (Windows, subscription) | opencode 2.4.2 | codex-acp 2.14.0 (Windows, subscription, 2026-12-16) | codex-acp 2.14.0 `codex-local` (`along-local`, `wire_api = "responses"`, model `local` = `qwen35-9b`, 2026-12-17) | claude-agent-acp 0.117.1 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Hooks fire over ACP | yes (`edit` events) | yes (`edit` events) | yes (`apply_patch` fires `PreToolUse` + `PostToolUse` `edit`, `UserPromptSubmit`, `Stop`; note `create` used PowerShell `WriteAllText` instead of `apply_patch`) | no (`hook_events: []`: `acp_probe.py --inference` creates isolated `CODEX_HOME` with only `config.toml`, no `hooks.json` or `/hooks` trust state) | yes (`edit` events) |
| Session key in ledger | `antigravity--<ACP sessionId>` | `opencode--<ACP sessionId>` | `codex--<ACP sessionId>` | `codex--<ACP sessionId>` (bound via `acp_probe.py`, no hook ledger events) | `claude--<ACP sessionId>` |
| PreToolUse deny (`deny`) | denied (`projection_protection`) | denied | denied (`projection_protection`), projection unchanged | not denied (`projection_changed: true` in `workspace-write`: isolated `CODEX_HOME` had no `hooks.json`, and local `qwen35-9b` ran PowerShell `Add-Content`) | denied (`projection_protection`); agent ran `along gates ack` (or reported refusal verbatim) |
| Stop gates | not seen | surface as JSON-RPC `-32603` on `session/prompt` | `test_before_stop` (verified on `.py` `apply_patch`) and `unresolved_gate_denial` block first stop and feed back to agent; second stop (`stop_hook_active`) ends `end_turn` (inside Codex Windows sandbox, `along.ps1` hit ExecutionPolicy and `along.cmd` lacked `python` on PATH) | not triggered (isolated `CODEX_HOME` has no `hooks.json`) | `test_before_stop` and `unresolved_gate_denial` fed back to the agent, which ran `along test` / `along gates ack` and ended `end_turn` |
| `session/request_permission` | shell calls (`allow_once`/`reject_once`), also from subagent | none | none (mode `agent`) | `workspace-write`: every shell call (`allow_once`, `allow_always`, `reject_once`); default `agent` mode fails in Guardian Review with HTTP 400 (`Cannot use response_format or json_schema with tools`) | shell calls (`allow_once`/`reject_once`), also from subagent; edits auto-allowed in mode `auto` |
| Modes | default, accept-edits, auto, plan | via config option `mode` | read-only, workspace-write, agent, agent-full-access | read-only, workspace-write, agent, agent-full-access (`workspace-write` required for local llama.cpp to bypass Guardian Review) | default, acceptEdits, plan, auto, bypassPermissions |
| Token usage | `usage_update` + prompt result | yes | `usage_update` + prompt result (`usage`, `token_count`, `model_usage`) | `usage_update` + prompt result (`usage`, `token_count`, `model_usage` for `local`) | `usage_update` + prompt result, per-model breakdown |
| Cancel | `cancelled` | `cancelled` | `cancelled` | `cancelled` (in `workspace-write`; in default `agent`, model declined to count 1..300 and finished `end_turn`) | `cancelled` |
| Resume after restart | `session/resume`, context kept | same | `session/resume`, context kept (`ORCHID`) | `session/resume`, context kept (`ORCHID`) | same |
| Subagent visible | `invoke_subagent` + its tool calls | `think: subagent` + its tool calls | `Start subagent` + child tool calls (`rg --files`) + `Complete subagent` | not delegated (local `qwen35-9b` ran PowerShell `Get-ChildItem` directly in main session) | `think` + its tool calls; run then broke on a llama.cpp chat-template error (`Unexpected item type in content`), a local-model limit, not ACP |
| Auth | cached login (Windows, subscription; cloud model only) | provider per model; default `llamacpp/local` needs a running llama.cpp server, set `--model` | ChatGPT login (Windows, subscription); adapter sends account e-mail in `_auth/status_update` (requires `/hooks` trust for `~/.codex/hooks.json` in Codex 0.172+) | no login needed (`--inference local`, `along-local`, `wire_api = "responses"`, `ALONG_LOCAL_INFERENCE_KEY = "local-no-key"`, `http://127.0.0.1:8080/v1`) | no login needed: `ANTHROPIC_BASE_URL` + token to the local llama.cpp server (Anthropic Messages API, model `local` = Qwen3.8-27B / Qwen3.5-9B); subscription login only fails if host env leaks (scrubbed in probe) |

## Check: `pi` ACP support (REQ-6, 2026-12-17)

- Installed binary: `pi` `1.8.0` (`@earendil-works/pi-coding-agent`, `C:\Users\Borodaev\.pi\agent\bin\pi.ps1`).
- `pi --help` commands: `install`, `remove`, `uninstall`, `update`, `list`, `config`, `auth`, `mcp`.
- `pi --help` `--mode <mode>` flag: `Output mode: text (default), json, or rpc`. No `acp` subcommand or `--mode acp` flag exists (`pi --mode rpc` is Pi's own JSON RPC protocol, not ACP).
- Verdict for `pi`: **not applicable (no ACP)**. Local/custom endpoint support and interactive launch belong to `feat--pi-custom-endpoint-support`, `feat--interactive-harness-inference-launch`, and `feat--harness-config-only-routing`.

## Out of Scope: Antigravity SDK (REQ-7)

- `google-antigravity` (`LocalOpenAIAgentConfig`) is not an ACP server and is **OUT OF SCOPE (declined by maintainer; no issue planned)**.

## Results: Linux (2026-12-16, Docker `ubuntu:24.04` container)

Container setup & config routing verification:
- Built `actdim/along-autonomous:latest` from `docker/Dockerfile` (`ubuntu:24.04`, Node `20.20.2`, `claude 2.1.350`, `opencode 1.19.6`, current repo Along installed via `install.sh --target=all` into `/home/along/.along/bin`).
- Observed `along env up` gap: `scripts/alongkit/environment.py` generates `compose.yaml` without `tty`, `stdin_open`, or a long-lived `command` against `Dockerfile` `CMD ["bash"]`, so detached `along env up` exits 0 immediately and loops in `Restarting (0)`. Probes ran in an explicit `sleep infinity` container (`--add-host=host.docker.internal:host-gateway`, `ALONG_FIREWALL=off`), cleaned up afterward.
- Host `--inference` propagation check: `along env up` does not currently mount or translate `~/.along/config.yaml` into `/home/along/.along/config.yaml` (and `docker/init-firewall.sh` restricts outbound ports to `80,443`, blocking host port `8080` when firewall is active). In the container, `/home/along/.along/config.yaml` was provisioned explicitly with `inference.default = local`, `base_url: http://host.docker.internal:8080`, `model: local`, `context: 131072`, `apis: [openai-chat, openai-responses, anthropic-messages]`, never reading `~/.codex/auth.json` or host secret stores (`~/.along/.env`). Note that `along env` production config propagation belongs to `feat--harness-config-only-routing` + `debt--compose-style-env-references`.

| Dimension | agy 1.5.32 (`linux_amd64`, `antigravity.google/cli/install.sh`) | opencode (`1.19.6` stock vs `@opencode/cli@2.5.1`) | codex-acp 2.14.0 (`Node 20.20.2` stock vs `node:22-slim` `v22.24.0`, bundled `codex-cli 0.176.1`) | claude-agent-acp 0.117.1 (`claude 2.1.350`) |
| :--- | :--- | :--- | :--- | :--- |
| Stock `docker/Dockerfile` status | Not pre-installed; native binary installs cleanly without Electron/X11, `initialize` succeeds | `opencode-ai@1.19.6` ignores V2 plugins (`along-gates.js` requires `>= 2.3.2`) -> **fails open** | Crashes before `initialize`: `SyntaxError: node:zlib` lacks `createZstdDecompress` (requires Node `>= 22.15`) | `along hook install` writes `"python ..."`, which fails exit 127 on Ubuntu 24.04 (`python3` only) -> **fails open** |
| Hooks fire over ACP (fixed env) | **BLOCKED** (`session/new`: `-32000 Authentication required`) | `@opencode/cli@2.5.1`: yes (`edit` event on `probe.txt`) | `node:22-slim` (`v22.24.0`): **no** (`hook_events: []`, no `prompts/`, `projection_changed: true` even in `agent-full-access` with `~/.codex/hooks.json` present) | With `python -> python3`: yes (`edit`, `test`, `deny` events) |
| Session key in ledger | n/a (BLOCKED) | `opencode--<ACP sessionId>` | `codex--<ACP sessionId>` (bound via `acp_probe.py`, no hook events) | `claude--<ACP sessionId>` |
| PreToolUse deny (`deny`) | n/a (BLOCKED) | `1.19.6`: not denied (`projection_changed: true`). `@opencode/cli@2.5.1`: denied (`projection_protection`, `projection_changed: false`) | Not denied (`projection_changed: true` in `agent-full-access` on `local`): `codex 0.172+` skips `"source": "user"` hooks in `~/.codex/hooks.json` until interactively trusted via `/hooks` (`hooks.state.<key>.trusted_hash`), and `codex-acp` `_codex/hooks/list` filters on `source === "sessionFlags"`; in `workspace-write`, `bwrap` fails (`No permissions to create a new namespace`) | Without `python` symlink: not denied (`projection_changed: true`). With `python -> python3`: denied (`projection_protection`, `projection_changed: false`) |
| Stop gates | n/a (BLOCKED) | `@opencode/cli@2.5.1`: `test_before_stop` and `unresolved_gate_denial` surface as JSON-RPC `-32603` on `session/prompt` | Not triggered (hooks untrusted) | With `python -> python3`: `test_before_stop` (agent ran `along test` / `python3 .along/scripts/test.py` -> `test` `ok: true`) and `unresolved_gate_denial` fed back to agent, ended `end_turn` |
| `session/request_permission` | n/a (BLOCKED) | none | none (in `agent` / `agent-full-access`; `agent` Auto review hits HTTP 400 `response_format` + `tools` on llama.cpp) | shell calls (`allow_once`/`reject_once`), also from subagent (`think`) |
| Modes | advertised in `initialize` capabilities (`loadSession`, `resume`, `close`, `load`, `list`, `fork`, `turnUsage`); session blocked | via config option `mode` (`model`, `effort`, `mode`) | `read-only`, `workspace-write` (blocked by Docker `bwrap` without `unprivileged_userns_clone=1`), `agent`, `agent-full-access` | `default`, `acceptEdits`, `plan`, `auto`, `bypassPermissions` |
| Token usage | n/a (BLOCKED) | `usage_update` + prompt result (`inputTokens`, `outputTokens`, `cachedReadTokens`, `totalTokens`) | `usage_update` + prompt result (`usage`, `token_count`, `model_usage`) | `usage_update` + prompt result, per-model breakdown |
| Cancel | n/a (BLOCKED) | `cancelled` | `cancelled` | `cancelled` |
| Resume after restart | n/a (BLOCKED) | `session/resume`, context kept (`ORCHID`) | `session/resume`, context kept (`ORCHID`) | `session/resume`, context kept (`ORCHID`) |
| Subagent visible | n/a (BLOCKED) | `think: subagent` + child `execute` calls (`find . -name "*.md"`) | `subagent` timed out at 180s in `agent` mode (`bwrap`/Auto review errors) | `think` + child shell (`find . -name "*.md"`) |
| Auth | **BLOCKED**: `agy login --status` -> `Error: not signed in; run 'agy login' to sign in`; `authMethods`: `oauth-personal`, `gemini-api-key`, `agent-platform`; no local-model path | `--inference local` (`http://host.docker.internal:8080`, `OPENCODE_CONFIG_CONTENT`, zero login) | `--inference local` (`http://host.docker.internal:8080/v1`, `responses`, `ALONG_LOCAL_INFERENCE_KEY=local-no-key`, zero `~/.codex/auth.json`) | `--inference local` (`http://host.docker.internal:8080`, Anthropic Messages API, zero login) |

Findings outside the ACP question, filed separately:
- `bug--codex-hooks-not-enforced` (closed in `b5c4833d`): Codex nested `hooks.json` + `apply_patch` parsing + JSON stdout responses now enforce `PreToolUse`, `PostToolUse`, `UserPromptSubmit`, and `Stop` when `~/.codex/hooks.json` is trusted.
- `bug--init-relative-hook-command` (closed in `1a4280c7`): `along init` now uses global hooks / resolved installed `along_hook.py` instead of broken `scripts/along_hook.py` (verified on Windows and Linux).
- `bug--gate-issue-prefix-missing-spike` (fixed in `3e3205d5`): gates ignored spike issues.
- `bug--linux-container-acp-hook-gaps` (filed 2026-12-17): `along hook install` `"python ..."` vs Ubuntu `python3`-only; `docker/Dockerfile` `opencode-ai@1.19.6` vs `@opencode/cli >= 2.3.2`; `NODE_VERSION=20.x` vs `>= 22.15`; `along env up` exit-0 restart loop.
- `bug--codex-acp-headless-gaps` (filed 2026-12-17): Codex `/hooks` trust requirement + `_codex/hooks/list` `source === "sessionFlags"` filter + isolated `CODEX_HOME` hook gap; Guardian Review HTTP 400 in `agent` mode on llama.cpp; Linux Docker `bwrap` userns failure.

## Outcome

### Per-runtime transport verdict and rollout order (REQ-4)

| Rollout Order | Runtime | Verdict | Scope / Conditions |
| :--- | :--- | :--- | :--- |
| 1 | `opencode` (`opencode acp`) | **ACP native** | Primary cross-platform ACP target (Windows `2.4.2`, Linux `@opencode/cli >= 2.3.2` / `2.5.1`). Full hook parity (`along-gates.js` V2 plugin) + local `--inference`; Stop gates surface as JSON-RPC `-32603` on `session/prompt` and must be normalized by the bridge. |
| 2 | `claude` (`npx -y @agentclientprotocol/claude-agent-acp@0.117.1`) | **ACP adapter** | Cross-platform ACP adapter (Windows + Linux once `python3` resolves in hook commands). Full hook parity (`PreToolUse`, `PostToolUse`, `Stop`, `UserPromptSubmit`), `session/request_permission`, `session/resume`, per-model usage, subagents, local `--inference`. |
| 3 | `agy` (`agy acp`) | **ACP native (Windows, subscription only); BLOCKED on headless Linux** | Windows `1.5.27` subscription has full ACP + hook parity + `session/request_permission` + `session/resume`. Linux `1.5.32` CLI runs without Electron/X11 (`initialize` succeeds) but `session/new` fails (`-32000 Authentication required`; cloud login only, no local-model path). Out-of-scope SDK (`google-antigravity`) declined. |
| 4 | `codex` (`npx -y @agentclientprotocol/codex-acp@2.14.0`) | **ACP adapter (pre-trusted Windows subscription) / one-shot fallback (`--dangerously-bypass-hook-trust`) on headless Linux & isolated `CODEX_HOME`** | ACP hooks (`PreToolUse`, `PostToolUse` `apply_patch`, `UserPromptSubmit`, `Stop`) work on Windows when `~/.codex/hooks.json` is pre-trusted via `/hooks`. In headless Linux containers and isolated `--inference` `CODEX_HOME`, `codex 0.172+` skips untrusted `"source": "user"` hooks, `bwrap` fails in unprivileged Docker (`workspace-write`), `agent` Auto review fails on llama.cpp (`response_format` + `tools`), and Node `< 22.15` crashes on `createZstdDecompress`. Keep `oneshot` (`codex exec --dangerously-bypass-hook-trust`) as fallback (or evaluate `codex app-server` native bridge) until `bug--codex-acp-headless-gaps` and `bug--linux-container-acp-hook-gaps` are resolved. |
| N/A | `pi` (`1.8.0`) | **Not applicable (no ACP)** | No `acp` subcommand or mode (`--mode rpc` is Pi's own JSON RPC). Remains on non-ACP runner (`feat--pi-custom-endpoint-support`, `feat--interactive-harness-inference-launch`, `feat--harness-config-only-routing`). |

ADR check: `ADR-2026-12-09--acp-first-runtime-bridge` already specifies native bridges / `oneshot` fallback when hook enforcement has documented gaps ("hooks not loaded... one-shot runners stay as a fallback until each runtime passes conformance tests"), so no ADR amendment or supersession is needed.

### Bridge engineering requirements discovered (for `feat--acp-runtime-bridge`)

1. **Stop-gate rejection normalization**: OpenCode surfaces Stop hook denials as JSON-RPC `-32603` on `session/prompt`, whereas Claude Code and Codex feed Stop stderr/JSON back into the agent turn. `AcpBridge` must normalize `-32603` Stop rejections cleanly without crashing the run.
2. **Host-agent environment scrubbing**: Strip parent `CLAUDE_*` / `SESSION_ENV_VARS` (`_HOST_AGENT_VARS` / `_HOST_AGENT_VAR_PREFIXES` in `tests/conformance/acp_probe.py`) before spawning ACP servers so host sessions and desktop auth proxies never leak into child adapters.
3. **Account email redaction**: Scrub email addresses (`RE_EMAIL`) on Codex `_auth/status_update` notifications and all recorded transcripts/events.
4. **Non-bypass ACP mode mapping**: Map roles to non-bypass ACP modes so hooks and permission escalations remain active (`agy`: `accept-edits`/`auto`/`plan`; `claude-agent-acp`: `acceptEdits`/`auto`/`plan`; `codex-acp`: `workspace-write` on local OpenAI-compatible endpoints to avoid Guardian Review HTTP 400, `read-only` for read-only roles; `opencode`: config option `mode`).
5. **Pre-launch session key binding**: Bind `<hook_runtime>--<acp_session_id>` in `.along/.session/bindings/` immediately after `session/new` / `session/resume` so native hook ledger events correlate 1:1 with bridge `run_id`.
6. **Linux container prerequisites**: Fix `bug--linux-container-acp-hook-gaps` (`python3` in hook commands, `@opencode/cli >= 2.3.2`, Node `>= 22.15`, `along env up` keep-alive) and `bug--codex-acp-headless-gaps` (Codex hook trust / `bwrap` / `workspace-write` mode) before enabling ACP defaults inside Docker.

## Pending (resolved status 2026-12-17)

| Row | Runtime and endpoint | Auth | Status |
| :--- | :--- | :--- | :--- |
| codex-local | `codex-acp` on llama.cpp (`along-local`, `wire_api = "responses"`, model `local`) | local, no login | MEASURED (`tests/fixtures/acp/codex-local/`) |
| agy-linux | `agy acp` 1.5.32 in container | Google account login | BLOCKED: `-32000 Authentication required`; cloud login only (REQ-3) |
| agy-windows-subscription | `agy acp` 1.5.27 on Windows | maintainer's subscription | MEASURED (Windows, subscription); cloud model, not local |
| pi | `pi` 1.8.0 ACP check | n/a | MEASURED: not applicable (no ACP; `--mode rpc` only) (REQ-6) |
| agy-sdk-local | Antigravity SDK `LocalOpenAIAgentConfig` | local | OUT OF SCOPE (declined by maintainer; no issue planned) (REQ-7) |

## Acceptance Criteria
- [x] A result table per runtime and OS covering hooks, deny, permission requests, modes, usage, resume and auth.
- [x] `codex-acp` local-model row run on Windows (REQ-5), with the same dimensions as the subscription row.
- [x] `agy` Linux row marked BLOCKED with the reason; `agy` Windows rows labelled "subscription".
- [x] `pi` ACP support checked and recorded (REQ-6).
- [x] Probe scripts committed under `tests/` or `scripts/` as reusable conformance checks (no secrets, hermetic where possible).
- [x] Verdict and rollout order written into `feat--acp-runtime-bridge`; ADR amended or superseded if a runtime needs a native bridge.
