---
protocol: along
protocol_version: "4.9.1"
slug: unified-daemon-dashboard-service
type: feat
status: done
completed: 2026-12-08
priority: high
created: 2026-12-06
updated: 2026-12-08
agent: antigravity
tags: [daemon, dashboard, telegram, service, orchestrator]
blocked_by: [feat--universal-pipeline-orchestrator, feat--orchestrator-webdev-pipeline]
related: [feat--agent-execution-gate-telegram, feat--vps-runner-daemon, bug--dashboard-search-modal-input]
plan_status: approved
---

# Unified daemon and dashboard execution service with Telegram progress tracking

## Problem

Currently, `along daemon` (`scripts/alongkit/daemon.py`) and `along_dash` (`dashboard/app.py`) operate as two disconnected components with structural gaps preventing "launch task/pipeline from Dashboard UI -> track live progress in Telegram":
1. **Read-only Dashboard & open CORS**: `dashboard/api/router.py` exposes only `GET` endpoints; `app.py` configures `allow_origins=["*"]` with `allow_credentials=True` (unsafe once run-triggering `POST` routes exist); `RepoWatcher` scans only `.md`/`.yaml`/`.yml` and ignores run `.json`/`.events.jsonl` state.
2. **Daemon limitations**: `RunnerDaemon` only accepts Telegram `/task`/`/run` for legacy `CrossRuntimeOrchestrator`, executes tasks on a `threading.Thread` (exposing main-thread `signal.signal()` conflicts), rejects concurrent/queued dispatches (`current_task` lock only), lacks `PipelineOrchestrator` (`stages:`) support, and sends only 2 static Telegram messages (start + final result).
3. **Missing Live Card in `telegram.py`**: `TelegramClient` supports `sendMessage` and `getUpdates(allowed_updates=["message"])`, lacking `editMessageText` for single-message live progress updates (and interactive buttons tracked in `feat--agent-execution-gate-telegram`).
4. **Core vs `[dash]` packaging boundary**: Per `ADR-2026-10-29--along-core-and-dash-extra`, Core (`along daemon` headless on VPS) must remain stdlib + `ruamel.yaml` only, while FastAPI/Uvicorn belong in optional `[dash]`.

## Architectural Design

- **Keep Orchestrator Stateless & Child-Isolated**: `PipelineOrchestrator` and `CrossRuntimeOrchestrator` remain one-shot CLI/library engines executed inside isolated child subprocesses ("worker runs"), emitting structured `.events.jsonl` progress events and returning deterministic exit/checkpoint states.
- **1 Host Service -> N Concurrent Workers per Repo**: One unified FastAPI host service (`along daemon --web` / `along serve`) coordinates Dashboard UI/API, auth sessions, run queue, chat gateways, and `concurrency: N` child worker subprocesses (`along orchestrate ...`), while headless stdlib-only `along daemon` remains available without `[dash]` (`ADR-2026-10-29`). When `concurrency > 1` within a single repository, isolated `git worktree` per worker and per-issue/branch exclusivity locks are mandatory to prevent working-tree and `.git/index.lock` collisions.
- **Two-Layer Config (Repo Operational Defaults vs Host-External Security Policy)**:
  - **Repo-tracked defaults (`.along/config.yaml` / `.along/config.json` + `.along/orchestration/*.yaml` + `${env:VAR:-default}`)**: Stores per-repository operational settings - default `runtime`, `model`, `effort`, `concurrency`, `worktree`, `poll_interval`, and pipelines (extending existing `orchestration_profiles.py` and `daemon.py`). Safe to commit and visible across worktrees; tracked `.along/service.example.yaml` and `.env.example` document optional keys without secrets.
  - **Host-external security policy & secrets (`~/.along/service.yaml` / `~/.along/config.json` / `--config <path>` + gitignored `.env`, or read-only `:ro` container mount)**: Stores per-repo `operators` (`repos.<repo_key>.operators` with `name`, immutable `telegram_id`, future `discord_id`), `cookie_secret`, and bot tokens strictly outside agent-writable git paths. All listed operators are admins (no RBAC/DB); security fields are NEVER loaded from committed repo files, and authorization MUST verify immutable numeric `user_id` strictly (`chat_id` alone in groups MUST NOT grant access, fixing `daemon.py:is_sender_authorized`). Precedence for operational defaults: CLI/UI trigger > host/env override > repo `.along/config.*` > global `~/.along/config.*`.
- **VPS Access Without a Domain (SSH Tunnel / VPN) & Optional HTTPS**:
  - Binding raw plaintext HTTP directly on a public VPS IP is unsafe (exposes session cookies and bot tokens). When no public domain/TLS exists, the host service binds `127.0.0.1` by default and operators connect over an encrypted **SSH tunnel (`ssh -N -L 8787:127.0.0.1:8787 user@vps`)** or private VPN (Tailscale/WireGuard), while Telegram still runs outbound `getUpdates` without inbound ports.
  - Primary zero-domain login uses **Bot-challenge** (`/start login_<nonce>` deep-link or `/login <code>` over `getUpdates`, issuing a signed `HttpOnly` cookie with `Secure` enabled only for HTTPS requests so `http://127.0.0.1` over SSH tunnels works cleanly). When an HTTPS `public_url` is configured, **Telegram Login Widget** (HMAC-SHA256 + `auth_date` check) is additionally supported via `OperatorAuthProvider`.
- **Telegram First, Discord Deferred**: Implement `OperationalChatGateway` and `OperatorAuthProvider` interfaces with **Telegram** first; Discord is deferred to `feat--agent-chat-adapters-discord-slack-mattermost-matrix`.
- **Crash-Safe Disk State**: Active subprocess PIDs, queued runs, `.events.jsonl` streams, and `needs-input` checkpoints live on disk under `.along/.daemon/` / `.along/.session/` so UI restarts or service restarts recover cleanly without orphaned child processes.

## Requirements
- REQ-1: `RunnerDaemon` (`scripts/alongkit/daemon.py`) MUST supervise a disk-backed run queue and launch `along orchestrate <slug>` / `along orchestrate pipeline <config>` as isolated child subprocesses supporting configurable `concurrency` (default 1; `concurrency > 1` MUST require per-run `git worktree` isolation plus exclusive `issue_slug`/branch claim locks), PID reconciliation on restart, and `kill_process_tree` cancellation rather than in-thread orchestrator calls.
- REQ-2: Provide a unified single-process FastAPI host service (`along daemon --web [--host 127.0.0.1] [--port ...]` / `along serve`) hosting both the worker supervisor + chat gateway and `dashboard/app.py` with cooperative shutdown when `[dash]` is installed, while preserving zero-FastAPI headless `along daemon` execution per `ADR-2026-10-29`.
- REQ-3: Support a two-layer config model: load per-repo non-secret service/orchestration defaults (`runtime`, `model`, `effort`, `concurrency`, `worktree`, `${env:...}`) from `.along/config.yaml`/`.along/config.json` (plus tracked `.along/service.example.yaml` and `.env.example`), while loading per-repo `operators` allowlists (`name`, immutable numeric `user_id`s), `cookie_secret`, and bot tokens strictly from host-external/read-only config (`~/.along/service.yaml` / `~/.along/config.json` / `--config` + `.env`), never trusting security policy from git-tracked repo files and fixing `is_sender_authorized` so `user_id` matching is mandatory.
- REQ-4: Implement `OperatorAuthProvider` session authentication on Dashboard routes issuing signed `HttpOnly` cookies (fail-closed; setting `Secure` strictly on HTTPS requests so `http://127.0.0.1` SSH tunnels work without rejecting cookies), supporting zero-domain **Telegram Bot-challenge** (`/start login_<nonce>` / `/login <code>` over `getUpdates`) as default and optional HTTPS **Telegram Login Widget** when `public_url` uses HTTPS.
- REQ-5: `dashboard/api/` MUST add authenticated run-control endpoints (`POST /api/runs`, `GET /api/runs`, `GET /api/runs/{run_id}`, `POST /api/runs/{run_id}/stop`, `POST /api/runs/{run_id}/resume`) bound to `127.0.0.1` by default (preventing accidental unencrypted public IP exposure unless `--allow-insecure-bind` / HTTPS proxy is explicitly configured), removing wildcard `allow_origins=["*"]` with credentials and enforcing CSRF/session checks on all mutating endpoints.
- REQ-6: `dashboard/core/watcher.py` (or dedicated run SSE stream) MUST watch run state `.json` and orchestrator `.events.jsonl` files to stream per-stage/retry/model progress events live to authenticated UI clients.
- REQ-7: `scripts/alongkit/telegram.py` MUST implement `OperationalChatGateway` with `editMessageText` and throttled Live Status Card rendering fed by `.events.jsonl` stage events (`run_started`, `stage_started`, `stage_retry`, `stage_finished`, `needs_input`, `run_finished`) with secret redaction, keeping single-consumer `getUpdates` ownership (`HTTP 409` safe) and coordinating interactive approval callbacks with `feat--agent-execution-gate-telegram`.
- REQ-8: Unified service + `PipelineOrchestrator` MUST persist stage progress/outputs at `needs-input` pause boundaries (coordinating with `feat--orchestrator-webdev-pipeline`) so runs can be resumed cleanly from Dashboard or Telegram without repeating completed stages.
- REQ-9: `packages/dashboard-ui/` MUST add messenger login UI, run dispatch triggers, live stage progress monitor, and stop/resume controls using `@actdim/ui-core` and typed NSwag clients, covered by hermetic unit tests (concurrent worktree queue, fail-closed `user_id` & Bot-challenge auth, auth/CORS guards, SSE `.jsonl` stream, mocked Telegram `editMessageText`) and live WebDev verification.
- REQ-10: Documentation (`docs/` topic and deployment guide) MUST cover end-to-end VPS setup and Dashboard access instructions for both **Windows** (PowerShell / OpenSSH `ssh -N -L` / Windows systemd-equivalent or background run / Tailscale) and **Linux** (systemd unit + SSH tunnel `ssh -N -L` / Tailscale Serve / optional HTTPS reverse proxy for Login Widget), including configuring `~/.along/service.yaml`, `.env`, and repo `.along/config.yaml`.

## Acceptance Criteria
- [x] Tracked `.along/service.example.yaml` documents operator allowlist/auth settings while live `operators` and secrets resolve strictly outside git-tracked agent paths.
- [x] Single unified FastAPI host (`along daemon --web` / `along serve`) enforces Telegram Bot-challenge login (working on `localhost` without a domain) and optional HTTPS Telegram Login Widget, with fail-closed `user_id` allowlist verification.
- [x] Service dispatches multiple concurrent worker runs cleanly into isolated `git worktree` subprocesses with per-issue/branch locks, streams live stage progress over SSE, and supports stop/resume; headless stdlib `along daemon` still works without FastAPI installed.
- [x] Telegram receives one Live Status Card updated in-place via `editMessageText` as stages start, retry, pause (`needs-input`), or complete, without HTTP 409 conflicts.
- [x] Mutating Dashboard endpoints enforce localhost/origin restrictions, CSRF/session auth, `packages/dashboard-ui/` typecheck/build/visual + unit tests pass, and VPS setup/access docs cover Windows and Linux.
