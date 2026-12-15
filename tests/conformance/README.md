# ACP conformance probe

`acp_probe.py` drives one runtime over the Agent Client Protocol (ACP) and records whether Along enforcement
and observation survive: hook ledger events, PreToolUse denials, permission requests, modes, token usage,
cancel and resume. It belongs to `spike--acp-runtime-hook-parity` and seeds the replay tests of the ACP bridge.

It is not part of the default test run (no `test_` prefix). Its hermetic logic is covered by
`tests/test_acp_probe_logger.py`, which uses a fake agent and runs in the default suite.

## Cost and prerequisites

- Every scenario except `handshake` makes one real model call using either your existing login of that runtime or `--inference [<name>]` against a local endpoint declared in `~/.along/config.yaml`.
- Runtimes: `agy` (Antigravity CLI), `claude` and `codex` (adapters fetched by `npx`, versions pinned in
  `RUNTIMES`), `opencode`. No global installs.
- The `along` CLI on `PATH`.

## Usage

Create a throwaway probe repository (git, `along init`, hooks for all runtimes, one `task` issue):

```powershell
python tests/conformance/acp_probe.py setup
```

Run one scenario against one runtime; the session the runtime opens is bound to the probe issue with
`along start --approved` under the key `<runtime>--<ACP sessionId>`:

```powershell
python tests/conformance/acp_probe.py run --runtime claude --repo <probe-repo> --scenario create
python tests/conformance/acp_probe.py run --runtime claude --repo <probe-repo> --scenario create --inference local
```

| Scenario | What it checks |
| :--- | :--- |
| `handshake` | `initialize` only: capabilities, auth methods, no model call |
| `status` | a shell tool call (`git status`) and whether it arrives as a permission request |
| `create` | a file write in the repo; with `--permission reject` whether rejection blocks it |
| `deny` | an edit of `.along/ISSUES.md`, which `[gate: projection-protection]` must deny |
| `subagent` | delegation to a native subagent and whether its tool calls are visible |
| `cancel` | `session/cancel` 8 s into a long answer; expected stop reason `cancelled` |
| `resume` | restart of the agent process, `session/resume` or `session/load`, then a recall question |

Options: `--permission allow|reject` (reply to `session/request_permission`), `--mode <id>`
(`session/set_mode`), `--timeout <s>`, `--inference [<name>]` (use host local inference endpoint via `alongkit.inference`; mutually exclusive with `--cmd`), `--cmd '<json list>'` for an agent not in `RUNTIMES`.

## Results

Each run writes `tests/fixtures/acp/<runtime>/<scenario>[-<permission>].ndjson` (all traffic, both directions,
with timestamps) and a `.summary.json` next to it. Both are redacted before writing: API keys and tokens,
e-mail addresses (Codex sends the account e-mail in `_auth/status_update`), home directory paths and the
probe repository path. Review them for account identifiers before committing.
