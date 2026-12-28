---
protocol: along
slug: vps-service-and-access
title: VPS Service Mode, Operator Auth & Remote Dashboard Access
type: topic
category: architecture
status: active
created: 2026-12-08
updated: 2026-12-28
tags: [architecture, daemon, dashboard, security, telegram, vps, windows, linux]
---

# VPS Service Mode, Operator Auth & Remote Dashboard Access

Architecture, two-layer security boundary, and Windows/Linux deployment runbook for the unified Along Daemon & Dashboard Service (`along serve` / `along daemon --web`).

---

## 1. Unified Process Model & Packaging Boundary

Running Along on a persistent host combines two execution modes over a single disk-backed supervision store under `.along/.daemon/`:

- **Headless Mode (`along daemon start`)**: Polls Telegram (`getUpdates`), manages isolated child worker subprocesses, and stays 100% pure stdlib + `ruamel.yaml` with zero FastAPI/Uvicorn imports (`[dash]` extra is optional).
- **Unified Web Service (`along serve` / `along daemon --web`)**: Runs the same `RunnerDaemon` supervisor loop alongside an authenticated FastAPI/Uvicorn SPA + REST + SSE server in one process (`scripts/along_exec.py` -> `alongkit.commands.daemon`, lazy-importing `dashboard.app` and `uvicorn`).
- **Standalone Local Viewer (`along dash --web`)**: Starts `create_app(..., service_mode=False)` for localhost read-only browsing of repository metrics, KB, and entities; mutating supervisor endpoints return HTTP `503`.

How to give this daemon a task (terminal, launch file, `POST /api/runs`, Telegram) and how to follow it is described in [Give the Daemon a Task](./topic--daemon-tasks.md).

All run state is persisted outside git history in `.along/.daemon/`:
- `runs/<run_id>.json`: Authoritative queued, running, needs-input, and terminal run record (`pid`, identity token, worktree branch, stage list).
- `runs/<run_id>.events.jsonl`: Structured NDJSON orchestrator telemetry tailed live by Telegram Live Status Cards and `GET /api/runs/{run_id}/events` SSE streams.
- `runs/<run_id>.checkpoint.json`: Resumable pipeline stage checkpoint.
- `auth_challenges.json`: Single-use 300-second Bot-challenge nonces.

---

## 2. Two-Layer Configuration & Trust Boundary

Security policy and secrets MUST NEVER reside in git-tracked repository files. Along strictly splits configuration into two isolated layers (`scripts/alongkit/service_config.py`):

1. **Layer 1 - Repository Operational Defaults (`.along/config.yaml`)**:
   - Permitted keys: `runtime`, `model`, `effort`, `roles.<role>.{runtime,model,effort}`, `concurrency`, `worktree`, `poll_interval`, `max_command_age`, `conflict_window` (plus Docker Compose `${...}` interpolation via `alongkit.envcfg`). Manage safely via `along config set --runtime <name>`.
   - Precedence: repo operational defaults override host-wide settings under `defaults:` / `service:` in `~/.along/config.yaml` (`host-config`) and explicit override files (`ALONG_SERVICE_CONFIG` / `--config`, `host-override`), while host `repos.<repo_key>` (`host-repo`) overrides repo defaults so a VPS operator can pin a repo runtime without modifying git-tracked files. Env vars (`ALONG_PIPELINE_RUNTIME`, `ALONG_PIPELINE_MODEL`, `ALONG_PIPELINE_EFFORT`) and explicit CLI/UI/API overrides rank highest.
   - Hard defense: security keys (`operators`, `cookie_secret`, `session_secret`, `bot_token`, `allowed_chats`, `allowed_users`, `chat_id`, `chat_ids`, `telegram_id`, `public_url`, `trusted_proxy`, `allow_insecure_bind`, `host`, `port`) found in repo-tracked files are **always ignored** and logged as warnings.

2. **Layer 2 - Host-External Policy & Secrets (`~/.along/config.yaml`, `~/.along/.env`, or `--config <path>`)**:
   - Template reference: copy `config/along-host-config.example.yaml` to `~/.along/config.yaml` (Linux/macOS) or `%USERPROFILE%\.along\config.yaml` (Windows) and apply restrictive permissions (`chmod 0600`). Secrets live exclusively in `~/.along/.env` and are referenced as `"${NAME}"` (literal secret values in `config.yaml` are refused). For host-wide operational defaults without editing YAML by hand, run `along config set --scope host --runtime <name>` (writes under `defaults:`).
   - Defines `service.operators` allowlist (strict immutable numeric `telegram_id` entries; Telegram group `chat_id` alone NEVER grants command access; feedback `feedback.transports.telegram.chat_id` is isolated from daemon `service.telegram.allowed_chats`), `service.telegram.bot_token`, `service.telegram.bot_username`, `service.cookie_secret`, `service.host` (default `127.0.0.1`), `service.port` (default `8787`), `service.public_url`, `service.trusted_proxy`, and per-repo overrides (`repos:`).
   - **Explicit runtime preflight**: Along no longer falls back to `claude-code` silently. `along serve` / `along daemon start` emits a `[Warning]` on startup if no runtime is resolved or its binary is missing (read-only Dashboard/KB/git routes and `run:`-only pipelines remain operational); `POST /api/runs` returns HTTP `422` when an issue or agent-stage pipeline run has an unset runtime or missing binary. Existing VPS installs migrating from implicit defaults can run `along config set --scope host --runtime claude-code`.

```yaml
# ~/.along/config.yaml (host-external, chmod 0600; secrets in ~/.along/.env)
version: 1
defaults:
  concurrency: 2
  worktree: true
service:
  host: "127.0.0.1"
  port: 8787
  cookie_secret: "${ALONG_SESSION_SECRET}"
  telegram:
    bot_token: "${TELEGRAM_BOT_TOKEN}"
    bot_username: "my_along_bot"
  operators:
    - name: "Primary Operator"
      telegram_id: 123456789
```

---

## 3. Fail-Closed Authentication, CSRF & CORS Policy

When `service_mode=True` (`along serve` / `along daemon --web`):

- **Default Loopback Safety Guard**: `along serve` refuses non-localhost binds (`0.0.0.0` or LAN IP) unless either HTTPS reverse-proxy mode is declared (`trusted_proxy: true` and `public_url: https://...`) or `--allow-insecure-bind` (`allow_insecure_bind: true`) is passed explicitly.
- **Fail-Closed `/api/*` Auth**: Every route under `/api/*` (except `/api/auth/*`) returns HTTP `401` unless the caller holds a valid HMAC-SHA256 signed `HttpOnly; SameSite=Lax` cookie (`along_session`) bound to an immutable numeric user ID currently in `operators`. When zero operators are configured, all authenticated routes remain locked (`401`).
- **Cookie `Secure` Flag Discipline**: `Secure` is attached **strictly** when the connection arrived over HTTPS (`request.url.scheme == "https"`) or when `trusted_proxy: true` and `X-Forwarded-Proto: https` are present. Over `127.0.0.1` SSH tunnels or plain HTTP loopback, `Secure` stays unset so browsers store cookies reliably without spoofing risk.
- **CSRF + Origin Enforcement**: All mutating requests (`POST /api/runs`, `/stop`, `/resume`, `/logout`) validate `Origin`/`Referer` against loopback origins or exact `public_url`, and require the session-bound `X-CSRF-Token` header (`403` otherwise).
- **Single-Poller Architecture**: `dashboard/api/auth_api.py` never calls Telegram `getUpdates`. `RunnerDaemon` owns the sole Telegram poller, approving single-use nonces on `/start login_<nonce>` or `/login <nonce>`.

---

## 4. Concurrency, Worktree Isolation & Telegram Live Cards

- Setting `concurrency > 1` (e.g., `--concurrency 2` or `concurrency: 2` under `defaults:` / `service:` / `repos.<key>:` in `~/.along/config.yaml`) automatically enforces `--worktree` isolation so concurrent child workers never mutate the shared main checkout simultaneously.
- Issue runs acquire exclusive per-issue/branch locks (rejecting duplicate concurrent runs on the same issue with HTTP `409 Conflict` / Telegram notice); ad-hoc pipelines execute in unique ephemeral worktrees (`run-<run_id>`) cleaned up on completion when the tree is clean.
- On restart, `RunnerDaemon` verifies stored `(pid, process_identity(pid))` records cleanly and marks dead orphaned runs `interrupted` without signaling recycled OS PIDs.
- Telegram notifications emit secret-redacted Live Status Cards (`Redactor` + bot token masking) updated in place via `editMessageText`, deduplicated by hash, rate-limited to `>= 1.5s` (honoring HTTP `429 retry_after`), and flushed immediately on `needs-input` or terminal completion.

### Telegram control (MVP)

- **Commands** (authorized strictly by numeric operator `user_id`):
  - `/run <slug> [--auto-approve-plan]`: Queue and run an existing issue.
  - `/task "<title>" [--type feat|bug|debt|task] [--priority high|medium|low] [--auto-approve-plan]`: Create a non-stub issue (`source: telegram-remote`, `status: in-progress`) and queue a run. A single unquoted token (`/task <slug>`) runs an existing issue.
  - `/answer <run_id> [<qid>] <text>`: Record a free-text answer in the open question file (never through process stdin) and resume the run once the last open question is answered.
  - `/resume <run_id> [from_stage]`, `/stop [run_id]`, `/status`: Existing lifecycle controls.
- **Escalation buttons**: The daemon injects `ALONG_ESCALATION_DIR` (`.along/.daemon/escalations/<run_id>/`) into every worker and renders Approve / Reject inline buttons on the Live Status Card for pending `kind: "tool"` escalation requests. Decisions are written exclusively and atomically by the daemon (`write_escalation_decision`); `ALONG_ESCALATION_TIMEOUT` defaults to `120` s and fails closed (denied) on timeout or expiry.
- **Question buttons**: When a run pauses in `needs-input` with open question files, the card shows option buttons (up to 8 per question) and the `/answer` hint. Tapping an option or running `/answer` updates the question file via `handoff.answer_question` and resumes the run once no open questions remain.
- **Worktrees and `/task`**: When worktree isolation is enabled, the daemon writes the seeded issue file into the run's worktree rather than the main checkout, so the issue file lives on branch `along/<slug>`.
- **Plan approval**: Plan approval from Telegram is not supported in the MVP yet. Pass `--auto-approve-plan` on `/run` or `/task`, or approve on the host with `along plan approve <slug>` (or `along -C <worktree> plan approve <slug>` for worktree runs).
- **Operational boundary**: Telegram is strictly for semi-autonomous operational control (task dispatch, status cards, approval buttons, question answers). Deep interactive coding, refactoring, and debugging stay in the IDE workspace.

---

## 5. Remote Access Topologies (Windows & Linux VPS)

### Option A: SSH Tunnel over Loopback (Zero Public Exposure - Recommended Default)

Keep `host: 127.0.0.1` and `port: 8787` on the server. Forward port `8787` locally:

```bash
# Linux / macOS / Windows PowerShell (OpenSSH)
ssh -N -L 8787:127.0.0.1:8787 ops@your-vps.example.com
```

Open `http://127.0.0.1:8787` in your local browser and click **Sign In via Telegram Bot Challenge** (`Open in Telegram` or `/login <nonce>`). No public DNS domain, TLS certificate, or firewall port opening is required.

### Option B: Tailscale Serve (Encrypted Private HTTPS Mesh)

Expose loopback `127.0.0.1:8787` over private HTTPS via Tailscale:

```bash
tailscale serve --bg http://127.0.0.1:8787
```

Set `trusted_proxy: true` and `public_url: "https://<node>.<tailnet>.ts.net"` under `service:` in `~/.along/config.yaml` to activate HTTPS cookie `Secure` flags and optional Telegram Login Widget support.

### Option C: Public Reverse Proxy (Caddy / Nginx + Optional Telegram Login Widget)

Keep Along bound to `127.0.0.1:8787` behind TLS termination forwarding SSE unbuffered and setting `X-Forwarded-Proto`:

```caddyfile
along.example.com {
    reverse_proxy 127.0.0.1:8787 {
        flush_interval -1
    }
}
```

In `~/.along/config.yaml`:

```yaml
service:
  host: "127.0.0.1"
  port: 8787
  trusted_proxy: true
  public_url: "https://along.example.com"
```

Register `along.example.com` with `@BotFather` (`/setdomain`) if you want one-click HTTPS **Telegram Login Widget** verification alongside Bot-challenge login.

---

## 6. Host Service Deployment Recipes

### Container Variant (`along env`)

When deployed with `along env`, the container runs `along daemon start --foreground` directly inside `/workspace` (no `systemd` unit is installed inside the container), supervised by Docker Compose `restart: unless-stopped`. See [Fresh Ubuntu VPS](./topic--autonomous-environment.md#fresh-ubuntu-vps) for prerequisites, the `config.yaml` + `.env` pair, and local image builds with `--build-context`.

### Linux (`systemd` Unit)

Ensure permissions on `~/.along/config.yaml` and `~/.along/.env` are `0600`. The shipped bare-VPS unit `docker/along-runner.service` follows the same single host pair (`EnvironmentFile=-/home/along/.along/.env`; no separate `/etc/along/runner.env`). For containerized deployments using the identical `config.yaml` + `.env` layout (including the container level -> source table), see [Autonomous Environment Architecture & Docker Isolation](./topic--autonomous-environment.md). Install a user or system unit:

```ini
[Unit]
Description=Along Unified Daemon and Dashboard Service
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=/srv/projects/myrepo
EnvironmentFile=/home/along/.along/.env
ExecStart=/home/along/.local/bin/uv run --project /srv/projects/myrepo along serve --host 127.0.0.1 --port 8787 --no-browser
Restart=on-failure
RestartSec=5
RestartPreventExitStatus=78

[Install]
WantedBy=multi-user.target
```

### Windows Host / Windows Server VPS

On Windows, store host configuration in `%USERPROFILE%\.along\config.yaml` and secrets in `%USERPROFILE%\.along\.env` (or pass `--config C:\srv\along\override.yaml`).

Launch the unified supervisor in PowerShell:

```powershell
# Interactive host runner + local authenticated dashboard
uv run along serve --host 127.0.0.1 --port 8787 --concurrency 2 --no-browser
```

To run persistently across reboots on Windows Server via Task Scheduler:

```powershell
$action = New-ScheduledTaskAction -Execute "powershell.exe" `
  -Argument "-NoProfile -ExecutionPolicy Bypass -Command `"cd D:\srv\myrepo; uv run along serve --no-browser`""
$trigger = New-ScheduledTaskTrigger -AtStartup
Register-ScheduledTask -TaskName "AlongUnifiedService" -Action $action -Trigger $trigger -RunLevel Highest
```

Connect remotely from any client workstation using Windows OpenSSH:

```powershell
ssh -N -L 8787:127.0.0.1:8787 ops@windows-vps.example.com
```
