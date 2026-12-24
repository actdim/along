# Execution Plan: Unified Daemon & Dashboard Service with Telegram Progress Tracking

Execution Mode: Role-Based

Order in Roadmap: #6 (Depends on `#1: feat--universal-pipeline-orchestrator` and `#3: feat--orchestrator-webdev-pipeline`; recommended after `#4` SearchModal fix and `#5` Pi harness)

## Goal

Unify background execution supervision and the FastAPI Web Dashboard into a single configurable host service (`along daemon --web` / `along serve`) supporting `concurrency: N` isolated worktree worker subprocesses, two-layer repo/host security config, zero-domain Telegram Bot-challenge auth (+ optional HTTPS Login Widget), authenticated Dashboard run controls + SSE `.events.jsonl` streaming, outbound Telegram Live Status Cards (`editMessageText`), `needs-input` checkpoint/resume, and Windows/Linux VPS deployment guides, while keeping headless stdlib `along daemon` Core dependency-free (`ADR-2026-10-29`).

## Architecture & Invariants (Critical Guardrails)

1. **`ADR-2026-10-29` Packaging & Import Boundary (`scripts/alongkit/` vs `dashboard/`)**:
   - `scripts/alongkit/` MUST remain 100% stdlib + `ruamel.yaml` (`tests/test_alongkit.py` enforces module boundaries). NEVER import `fastapi`, `uvicorn`, `pydantic`, or `dashboard.*` at top level inside `scripts/alongkit/`.
   - Pure-stdlib modules in `scripts/alongkit/`:
     - `scripts/alongkit/service_config.py`: loads two-layer config (`ruamel.yaml` + `json` + `alongkit.envcfg`).
     - `scripts/alongkit/auth.py`: `OperatorAuthProvider`, HMAC-SHA256 session token signing/verification (`hmac.compare_digest`), CSRF double-submit / session-bound token helpers, Bot-challenge nonce store, and Telegram Login Widget hash verifier (`secret_key = hashlib.sha256(bot_token.encode()).digest()` + `auth_date` max-age check).
   - FastAPI integration:
     - `scripts/along_exec.py` routes `along serve` (and `along daemon --web`) into `alongkit.commands.daemon`, which lazy-imports `dashboard.app` and `uvicorn` ONLY when `--web` / `serve` is requested (raising a clean `CommandError` telling the user to install `actdim-along[dash]` or run via `uv` if FastAPI is missing). Do NOT create a new top-level `scripts/along_serve.py` file (avoids `pyproject.toml` wheel `force-include` drift in `test_engine_manifest_matches_scripts_dir`).

2. **Two-Layer Config & Fail-Closed `user_id` Security (`service_config.py`, `daemon.py`)**:
   - **Layer 1 - Repo operational defaults (`.along/config.yaml` / `.along/config.json`)**: non-secret defaults (`runtime`, `model` with `${env:VAR:-default}`, `effort`, `concurrency` default `1`, `worktree`, `poll_interval`). Security keys (`operators`, `cookie_secret`, `bot_token`, `allowed_chats`) present in repo-tracked files MUST be ignored with a logged security warning so agent commits can never self-grant admin access.
   - **Layer 2 - Host-external security policy (`~/.along/service.yaml` / `~/.along/config.json` / `--config <path>` / `ALONG_SERVICE_CONFIG` + `.env`)**: per-repo `repos.<repo_key>.operators` (`[{name, telegram_id, discord_id}]`), `cookie_secret` (`ALONG_SESSION_SECRET`), `TELEGRAM_BOT_TOKEN`, `public_url`.
   - Fix `alongkit.daemon.is_sender_authorized()`: require immutable numeric `user_id` match against configured `operators` (`telegram_id`) whenever `operators` is configured (and in legacy config, require explicit `user_id` match rather than granting any member of a group `chat_id`; if `chat_ids` room restriction is also set, BOTH `chat_id` and `user_id` must pass).
   - Provide tracked `.along/service.example.yaml` and update `.env.example` (zero real tokens/secrets per `[gate: no-tracked-secrets]`).

3. **Subprocess Worker Pool, Worktree Naming & Process-Identity Safety (`scripts/alongkit/daemon.py`)**:
   - Replace in-thread `self.orchestrator_fn(...)` in `RunnerDaemon` with a disk-backed run queue (`.along/.daemon/runs/<run_id>.json`) and child subprocess supervisor (`subprocess.Popen` running `[sys.executable, along_exec_path, "orchestrate", ...]` with `--events-file .along/.daemon/runs/<run_id>.events.jsonl` and `proc.spawn_group_kwargs()`). Keep `orchestrator_fn` injectable ONLY as an explicit unit-test shim if needed by legacy tests in `tests/test_daemon.py`, while testing the real subprocess pool thoroughly in `tests/test_daemon_subprocess_pool.py`.
   - Worktree isolation & collision-free naming when `concurrency > 1`:
     - Enforce `concurrency >= 1`; when `concurrency > 1`, `use_worktree` is forced `True`.
     - **Issue-bound runs (`kind: "issue"`, `slug: <issue_slug>`)**: acquire an exclusive per-issue lock (no two queued/running workers may target the same `issue_slug` or branch simultaneously) and create worktree `worktree.create_worktree(repo_root, issue_slug)`.
     - **Ad-hoc / template pipeline runs (`kind: "pipeline"`, no `issue_slug`)**: create a unique per-run worktree `worktree.create_worktree(repo_root, f"run-{run_id}")` so two concurrent pipeline runs never collide on `.along/worktrees/adhoc` or `.git/index.lock`; remove clean ephemeral pipeline worktrees on completion.
   - PID reuse protection on restart & stop:
     - Store both `pid` and `pid_token = process_identity(pid)` in `.along/.daemon/runs/<run_id>.json`.
     - For live in-memory `Popen` workers, stop via `proc.kill_process_tree(popen_obj)`. For post-restart orphan reconciliation, verify `is_daemon_process(pid, pid_token)` BEFORE signalling or marking dead (`status: "interrupted"` if process exited while daemon was down).

4. **Auth Modes: Unified Service vs Standalone Read-Only `along dash --web` (`dashboard/app.py`)**:
   - **Backward compatibility with standalone `along dash --web` (and `#2`/`#4` WebDev tests + `nswag.json`)**:
     - `create_app(agents_dir, service_mode: bool = False, supervisor: Optional[...] = None, auth_provider: Optional[...] = None)`:
     - When `service_mode=False` (standalone local `along dash --web`): read-only `GET /api/*` and `/openapi.json` remain accessible on localhost without requiring a Telegram bot, while mutating `POST /api/runs*` routes return `HTTP 503` (`"Run supervisor is only active under 'along serve' / 'along daemon --web'"`). Even in standalone mode, replace `allow_origins=["*"]` + `allow_credentials=True` with strict localhost origin checks (`http://127.0.0.1:*`, `http://localhost:*`).
     - When `service_mode=True` (`along serve` / `along daemon --web`): **fail-closed authentication** is enforced on ALL `/api/*` data, SSE, and run-control endpoints (except `/api/auth/*`). Every `POST` / mutating endpoint additionally enforces `X-CSRF-Token` validation + strict same-origin / configured `public_url` origin check. Default bind host is `127.0.0.1` (refusing `0.0.0.0` unless `--allow-insecure-bind` or HTTPS `public_url` proxy mode is explicitly passed).
   - **Single `getUpdates` Poller for Bot-Challenge**:
     - `dashboard/api/auth_api.py` MUST NEVER call `TelegramClient.get_updates()` (which would trigger `HTTP 409 Conflict` against `RunnerDaemon`).
     - `POST /api/auth/challenge` creates a short-lived challenge (`nonce`, 300s TTL, stored in `OperatorAuthProvider` / `.along/.daemon/auth_challenges.json`) and returns `{challenge_id, bot_deep_link_command: "/start login_<nonce>", manual_command: "/login <nonce>"}`.
     - `RunnerDaemon.process_update()` intercepts `/start login_<nonce>` and `/login <nonce>`, verifies `user_id` is in `operators`, marks the challenge approved with `{user_id, operator_name}`, and replies `"Dashboard login approved"`.
     - `GET /api/auth/challenge/{challenge_id}` (polled by login UI) consumes the approved single-use challenge and sets the HMAC-signed `HttpOnly; SameSite=Lax` session cookie (`Secure` set strictly when `request.url.scheme == "https"` or `X-Forwarded-Proto == "https"` when trusted proxy is enabled, so `http://127.0.0.1:8787` over SSH tunnel works cleanly) plus a readable/header CSRF token.

5. **Telegram Live Status Cards & `editMessageText` Resilience (`scripts/alongkit/telegram.py`)**:
   - Add `TelegramClient.edit_message_text(chat_id, message_id, text, reply_markup=None)` (returning `message_id` from `send_message` as well).
   - Handle Telegram's `HTTP 400 Bad Request: message is not modified` as a benign success and cache last `(text, reply_markup)` hash per card to skip redundant API calls.
   - Throttle intermediate progress edits (`>= 1.5s` min interval per card, honoring `HTTP 429 retry_after`), always flushing `needs_input` and terminal `run_finished` updates immediately, and redacting all text via `alongkit.telemetry.redactor.Redactor`.

6. **Frontend NSwag Client & `@actdim/ui-core` Discipline (`packages/dashboard-ui/`)**:
   - Export updated OpenAPI schema from FastAPI `create_app(..., service_mode=True).openapi()` to `packages/dashboard-ui/openapi.json` and update typed client (`packages/dashboard-ui/src/api/client.ts`), passing a custom `{ fetch }` wrapper into `new DashboardApiClient("", authFetch)` that attaches `credentials: "same-origin"` and `X-CSRF-Token` on mutating requests (zero `any`/`as`, strict `@actdim/dynstruct` + `@actdim/ui-core`).
   - Do NOT force-add gitignored `dashboard/ui/dist/` to Git; never hand-edit `docs/INDEX.md` (run `python scripts/along_kb_sync.py`).

## Steps

### Step 1: Two-Layer Config, Strict `user_id` Authorization & `OperatorAuthProvider` Core (`REQ-3`, `REQ-4`)
1. Create stdlib-only `scripts/alongkit/service_config.py` (merging repo `.along/config.*` operational defaults via `alongkit.envcfg` with host-external `~/.along/service.yaml` / `--config` / `ALONG_SERVICE_CONFIG` security policy; rejecting repo-sourced `operators`/secrets).
2. Create stdlib-only `scripts/alongkit/auth.py` (`OperatorAuthProvider`: HMAC session cookies, CSRF tokens, single-use TTL Bot-challenge store, and Telegram Login Widget `SHA256(bot_token)` HMAC verifier).
3. Update `alongkit.daemon.is_sender_authorized()` to enforce strict immutable numeric `user_id` matching against `operators`, add tracked `.along/service.example.yaml`, and update `.env.example`.

### Step 2: Subprocess Worker Pool, Worktree Concurrency Locks & Checkpoint Resume (`REQ-1`, `REQ-8`)
1. Refactor `RunnerDaemon` (`scripts/alongkit/daemon.py`) to manage a disk-backed run queue (`.along/.daemon/runs/<run_id>.json`), spawn isolated `along orchestrate` / `along orchestrate pipeline` child subprocesses emitting `.events.jsonl`, record `(pid, process_identity(pid))`, reconcile orphans safely on startup, and cancel active runs via `proc.kill_process_tree`.
2. Enforce per-issue/branch exclusivity locks and collision-free worktree naming (`<issue_slug>` vs `run-<run_id>` for ad-hoc pipelines) whenever `concurrency > 1` or `worktree: true`.
3. Wire pause/resume orchestration (`--checkpoint-file` / `--from-stage` from `#3` for pipelines, and blackboard step resume for `CrossRuntimeOrchestrator`) so paused `needs-input` runs resume without repeating finished stages.

### Step 3: `OperationalChatGateway` & Throttled Telegram Live Status Cards (`REQ-7`)
1. Update `scripts/alongkit/telegram.py`: return `message_id` from `TelegramClient.send_message`, add `edit_message_text` (handling `"message is not modified"` and `429 retry_after`), and define `OperationalChatGateway` + `TelegramChatGateway`.
2. Stream `.events.jsonl` updates in the supervisor into a single secret-redacted, throttled Live Status Card per run (`run_started` -> `stage_started` -> `stage_retry` -> `needs_input` -> `run_finished`), and handle `/start login_<nonce>` / `/login <nonce>` inside `RunnerDaemon.process_update()`.

### Step 4: Unified FastAPI Host (`along serve` / `along daemon --web`), Auth & Run Control API (`REQ-2`, `REQ-4`, `REQ-5`, `REQ-6`)
1. Add `dashboard/api/auth_api.py` (`/api/auth/status`, `POST /api/auth/challenge`, `GET /api/auth/challenge/{id}`, `POST /api/auth/telegram-widget`, `POST /api/auth/logout`) and `dashboard/api/runs_api.py` + `dashboard/schemas/runs.py` (`POST /api/runs`, `GET /api/runs`, `GET /api/runs/{run_id}`, `POST /api/runs/{run_id}/stop`, `POST /api/runs/{run_id}/resume`, `GET /api/runs/{run_id}/events` SSE tailer).
2. Update `dashboard/core/watcher.py` and `dashboard/app.py`: support `service_mode=True` (fail-closed session + CSRF + origin guards) vs standalone `along dash --web` (`service_mode=False`, read-only localhost backward compatibility), replacing wildcard `allow_origins=["*"]` CORS everywhere.
3. Wire `along daemon --web` and `along serve` in `scripts/alongkit/commands/daemon.py` and `scripts/along_exec.py` with cooperative `stop_event` shutdown between Uvicorn and `RunnerDaemon`, keeping headless `along daemon` 100% FastAPI-free.

### Step 5: Dashboard UI Controls, Windows/Linux VPS Docs & Hermetic + Live Verification (`REQ-9`, `REQ-10`)
1. Export updated `packages/dashboard-ui/openapi.json`, update `packages/dashboard-ui/src/api/client.ts` + CSRF/cookie `fetch` wrapper and `src/bus.ts`, and build Dynstruct UI components (`LoginDialog` / Bot-challenge flow, `RunLauncherModal`, `ActiveRunsPanel` with live SSE stage progress, Stop/Resume controls) using `@actdim/ui-core` (zero `any`/`as`). Run `pnpm --dir packages/dashboard-ui run typecheck`, `test`, and `build` (updating `vite.config.ts` proxy if needed).
2. Author `docs/topic--vps-service-and-access.md` and update `docs/topic--autonomous-environment.md` and `docs/topic--cli-reference.md` covering Windows (PowerShell, OpenSSH `ssh -N -L 8787:127.0.0.1:8787`, background service/Task Scheduler, Tailscale) and Linux (`systemd`, SSH port forwarding, Tailscale Serve, optional HTTPS reverse proxy for Login Widget), then run `python scripts/along_kb_sync.py`.
3. Add hermetic tests:
   - `tests/test_service_auth.py` (two-layer config boundary, repo-config operator rejection, strict `user_id` vs group `chat_id`, Bot-challenge lifecycle, HTTPS vs HTTP `Secure` cookie flag, Login Widget HMAC, CSRF rejection).
   - `tests/test_daemon_subprocess_pool.py` (`concurrency > 1` worktree isolation for both issue & pipeline runs, duplicate-issue lock, PID+identity restart reconciliation, stop cancellation, `needs-input` checkpoint resume, stdlib headless mode without FastAPI).
   - `tests/test_dashboard_runs_api.py` (fail-closed `service_mode=True` auth, standalone `service_mode=False` backward compatibility, `POST /api/runs`, stop/resume, SSE `.events.jsonl` tailing, mocked Telegram `editMessageText` throttling & `"message is not modified"` handling).

## Verification Plan
- `python .along/scripts/test.py tests/test_service_auth.py tests/test_daemon_subprocess_pool.py tests/test_dashboard_runs_api.py tests/test_daemon.py tests/test_alongkit.py -q`
- `pnpm --dir packages/dashboard-ui run typecheck`
- `pnpm --dir packages/dashboard-ui run test`
- `pnpm --dir packages/dashboard-ui run build`
- `python scripts/along_webdev.py run tests/webdev/dashboard-visual-smoke/scenario.yaml`
- `python scripts/along_kb_sync.py --check` and `python scripts/along_exec.py sanitize`
- `python .along/scripts/test.py -q`
