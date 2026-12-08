---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-08
slug: unified-daemon-dashboard-service
agent: antigravity
branch: main
commit: ba2ae05
summary: Implement unified daemon and dashboard execution service with Telegram live tracking
issues_advanced: []
issues_completed: [feat--unified-daemon-dashboard-service]
decisions: []
files: [.along/ISSUES/feat--unified-daemon-dashboard-service.md, .along/service.example.yaml, .env.example, dashboard/api/auth_api.py, dashboard/api/router.py, dashboard/api/runs_api.py, dashboard/app.py, dashboard/core/watcher.py, dashboard/schemas/runs.py, docs/topic--architecture.md, docs/topic--autonomous-environment.md, docs/topic--cli-reference.md, docs/topic--vps-service-and-access.md, packages/dashboard-ui/src/App.test.tsx, packages/dashboard-ui/src/App.tsx, packages/dashboard-ui/src/api/client.test.ts, packages/dashboard-ui/src/bus.ts, packages/dashboard-ui/src/components/ActiveRunsPanel.tsx, packages/dashboard-ui/src/components/Header.tsx, packages/dashboard-ui/src/components/LoginDialog.tsx, packages/dashboard-ui/src/components/RunLauncherModal.tsx, packages/dashboard-ui/src/components/SearchModal.test.tsx, packages/dashboard-ui/src/components/ServiceRuns.test.tsx, packages/dashboard-ui/src/services/apiService.ts, packages/dashboard-ui/src/types.ts, scripts/along_exec.py, scripts/alongkit/auth.py, scripts/alongkit/commands/__init__.py, scripts/alongkit/commands/daemon.py, scripts/alongkit/commands/orchestrator.py, scripts/alongkit/daemon.py, scripts/alongkit/orchestrator.py, scripts/alongkit/service_config.py, scripts/alongkit/telegram.py, tests/test_daemon.py, tests/test_daemon_subprocess_pool.py, tests/test_dashboard_runs_api.py, tests/test_service_auth.py, tests/test_telegram.py]
---

# Session: Unified daemon dashboard service

## Summary
Implement unified daemon and dashboard execution service with Telegram live tracking

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: role-based; plan revision 1; approved: true.

| Step | Title | Status | Retries | Review |
| --- | --- | --- | --- | --- |
| 1 | Step 1 | passed | 0 | yes |
| 2 | Step 2 | passed | 0 | yes |
| 3 | Step 3 | passed | 0 | yes |
| 4 | Step 4 | passed | 0 | yes |
| 5 | Step 5 | passed | 0 | yes |

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: unified-daemon-dashboard-service
- 2026-12-08T19:17:40Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-08T19:17:58Z plan approved (along scratch; approved_via: cli-unverified)
- 2026-12-08T19:19:31Z step 1: pending -> in-progress
- 2026-12-08T19:21:10Z edit scripts/alongkit/service_config.py
- 2026-12-08T19:21:36Z edit scripts/alongkit/auth.py
- 2026-12-08T19:21:59Z edit scripts/alongkit/daemon.py
- 2026-12-08T19:22:14Z edit .along/service.example.yaml
- 2026-12-08T19:22:15Z edit .env.example
- 2026-12-08T19:22:24Z edit tests/test_daemon.py
- 2026-12-08T19:22:46Z edit tests/test_service_auth.py
- 2026-12-08T19:23:07Z edit scripts/alongkit/service_config.py
- 2026-12-08T19:23:45Z step 1: in-progress -> passed
- 2026-12-08T19:23:54Z step 2: pending -> in-progress
- 2026-12-08T19:25:17Z edit scripts/alongkit/orchestrator.py
- 2026-12-08T19:25:18Z edit scripts/alongkit/commands/orchestrator.py
- 2026-12-08T19:26:56Z edit scripts/alongkit/daemon.py (x2)
- 2026-12-08T19:27:26Z edit tests/test_daemon_subprocess_pool.py
- 2026-12-08T19:31:02Z edit scripts/alongkit/daemon.py
- 2026-12-08T19:31:38Z edit tests/test_daemon_subprocess_pool.py (x2)
- 2026-12-08T19:32:33Z edit scripts/alongkit/daemon.py
- 2026-12-08T19:32:34Z edit tests/test_daemon_subprocess_pool.py
- 2026-12-08T19:33:35Z step 2: in-progress -> passed
- 2026-12-08T19:33:52Z step 3: pending -> in-progress
- 2026-12-08T19:34:47Z edit scripts/alongkit/telegram.py (x2)
- 2026-12-08T19:34:48Z edit scripts/alongkit/daemon.py
- 2026-12-08T19:35:11Z edit tests/test_telegram.py
- 2026-12-08T19:36:13Z step 3: in-progress -> passed
- 2026-12-08T19:36:19Z step 4: pending -> in-progress
- 2026-12-08T19:37:22Z edit dashboard/schemas/runs.py
- 2026-12-08T19:37:23Z edit dashboard/api/auth_api.py
- 2026-12-08T19:37:24Z edit dashboard/api/runs_api.py
- 2026-12-08T19:37:42Z edit dashboard/core/watcher.py
- 2026-12-08T19:37:43Z edit dashboard/api/router.py
- 2026-12-08T19:37:44Z edit dashboard/app.py
- 2026-12-08T19:40:11Z edit scripts/alongkit/daemon.py
- 2026-12-08T19:40:33Z edit scripts/alongkit/commands/daemon.py (x2)
- 2026-12-08T19:40:34Z edit scripts/alongkit/commands/__init__.py
- 2026-12-08T19:40:35Z edit scripts/along_exec.py
- 2026-12-08T19:40:36Z edit tests/test_daemon.py
- 2026-12-08T19:44:34Z edit tests/test_dashboard_runs_api.py (x4)
- 2026-12-08T19:44:51Z edit dashboard/schemas/runs.py
- 2026-12-08T19:44:52Z edit tests/test_dashboard_runs_api.py
- 2026-12-08T19:46:31Z step 4: in-progress -> passed
- 2026-12-08T19:46:31Z step 5: pending -> in-progress
- 2026-12-08T19:49:58Z edit packages/dashboard-ui/src/api/client.test.ts
- 2026-12-08T19:49:59Z edit packages/dashboard-ui/src/App.test.tsx
- 2026-12-08T19:50:00Z edit packages/dashboard-ui/src/components/SearchModal.test.tsx
- 2026-12-08T19:50:01Z edit packages/dashboard-ui/src/types.ts
- 2026-12-08T19:50:02Z edit packages/dashboard-ui/src/bus.ts
- 2026-12-08T19:50:03Z edit packages/dashboard-ui/src/services/apiService.ts
- 2026-12-08T19:50:54Z edit packages/dashboard-ui/src/components/LoginDialog.tsx
- 2026-12-08T19:50:55Z edit packages/dashboard-ui/src/components/RunLauncherModal.tsx
- 2026-12-08T19:50:56Z edit packages/dashboard-ui/src/components/ActiveRunsPanel.tsx
- 2026-12-08T19:51:23Z edit packages/dashboard-ui/src/components/Header.tsx
- 2026-12-08T19:51:49Z edit packages/dashboard-ui/src/App.tsx (x2)
- 2026-12-08T19:51:50Z edit packages/dashboard-ui/src/components/LoginDialog.tsx
- 2026-12-08T19:51:51Z edit packages/dashboard-ui/src/components/RunLauncherModal.tsx
- 2026-12-08T19:51:52Z edit packages/dashboard-ui/src/components/ActiveRunsPanel.tsx
- 2026-12-08T19:52:52Z edit packages/dashboard-ui/src/components/LoginDialog.tsx
- 2026-12-08T19:52:53Z edit packages/dashboard-ui/src/components/RunLauncherModal.tsx
- 2026-12-08T19:52:54Z edit packages/dashboard-ui/src/components/ActiveRunsPanel.tsx
- 2026-12-08T19:54:08Z edit packages/dashboard-ui/src/components/ServiceRuns.test.tsx (x3)
- 2026-12-08T19:55:09Z edit docs/topic--vps-service-and-access.md
- 2026-12-08T19:55:10Z edit docs/topic--autonomous-environment.md
- 2026-12-08T19:55:11Z edit docs/topic--cli-reference.md
- 2026-12-08T19:55:15Z edit docs/topic--autonomous-environment.md
- 2026-12-08T19:55:42Z edit docs/topic--architecture.md
- 2026-12-08T19:58:29Z edit .along/ISSUES/feat--unified-daemon-dashboard-service.md
- 2026-12-08T19:58:31Z step 5: in-progress -> passed

### Review step-1

---
verdict: pass
defects: []
---

#### Step 1 Review: Two-Layer Config, Strict `user_id` Authorization & `OperatorAuthProvider` Core

##### Summary
- Added pure-stdlib `scripts/alongkit/service_config.py` implementing two-layer config loading (`Layer 1` repo operational defaults with `envcfg` interpolation and security-key rejection vs `Layer 2` host-external `~/.along/service.yaml`, `--config`, `ALONG_SERVICE_CONFIG`, and host `~/.along/.env` with hermetic `environ` isolation).
- Added pure-stdlib `scripts/alongkit/auth.py` (`OperatorAuthProvider`, HMAC-SHA256 signed session cookies, session-bound CSRF token validation, single-use 300s TTL Bot-challenge store, Telegram Login Widget HMAC verifier, HTTPS `Secure` flag helper, and strict origin allowlist check).
- Updated `alongkit.daemon.is_sender_authorized()` to require immutable numeric `user_id` matching (`chat_id` alone never grants access), wired `resolve_daemon_config` and `RunnerDaemon` to `service_config`, added tracked `.along/service.example.yaml`, updated `.env.example`, and added `tests/test_service_auth.py`.

##### Verification Evidence
- `python .along/scripts/test.py tests/test_service_auth.py tests/test_daemon.py tests/test_alongkit.py tests/test_telegram.py -q`: 142 tests ran, OK.
- `python scripts/along_exec.py sanitize`: 1501 files scanned, no banned characters.
- `along graph-impact scripts/alongkit/daemon.py`: healthy, no unexpected regressions.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [tests/test_service_auth.py, tests/test_daemon.py, tests/test_alongkit.py, tests/test_telegram.py: 142 passed]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-3, REQ-4]
- Blast Radius: EXECUTED (PASS) [code-review-graph]
- Documentation Parity: SKIPPED (Step 5 owns docs updates)
- Clean Typography: EXECUTED (PASS)

VERDICT: PASS

### Review step-2

---
verdict: pass
defects: []
---

#### Step 2 Review: Subprocess Worker Pool, Worktree Concurrency Locks & Checkpoint Resume

##### Summary
- Refactored `RunnerDaemon` (`scripts/alongkit/daemon.py`) to manage a disk-backed run queue (`.along/.daemon/runs/<run_id>.json`), spawn isolated child subprocesses (`along orchestrate <slug>` / `along orchestrate pipeline ...` with `--events-file` and `proc.spawn_group_kwargs()`), store `(pid, process_identity(pid))`, reconcile orphans safely on restart via `is_daemon_process`, and cancel active runs via `proc.kill_process_tree`.
- Enforced `concurrency >= 1` (`concurrency > 1` forces `worktree=True`), exclusive per-issue/worktree claim locks (`RunConflictError`), and collision-free worktree naming (`<issue_slug>` vs `run-<run_id>` for ad-hoc pipelines with clean ephemeral worktree teardown).
- Wired `--events-file` and `--resume` into `CrossRuntimeOrchestrator` (`scripts/alongkit/orchestrator.py` and `scripts/alongkit/commands/orchestrator.py`), preserving paused `needs-input` worktrees/checkpoints and skipping already-completed stages/steps on resume without duplicating finished work.
- Thread-safe `_state_lock` prevents `telegram_offset` / `daemon.json` clobbering between polling and supervisor threads.

##### Verification Evidence
- `python .along/scripts/test.py tests/test_daemon_subprocess_pool.py tests/test_daemon.py tests/test_alongkit.py -q`: 132 tests ran, OK.
- `python scripts/along_exec.py sanitize`: 1502 files scanned, no banned characters.
- `along graph-impact scripts/alongkit/orchestrator.py`: healthy, no unexpected blast radius.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [tests/test_daemon_subprocess_pool.py, tests/test_daemon.py, tests/test_alongkit.py: 132 passed]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-8]
- Blast Radius: EXECUTED (PASS) [code-review-graph]
- Documentation Parity: SKIPPED (Step 5 owns docs updates)
- Clean Typography: EXECUTED (PASS)

VERDICT: PASS

### Review step-3

---
verdict: pass
defects: []
---

#### Step 3 Review: `OperationalChatGateway` & Throttled Telegram Live Status Cards

##### Summary
- Updated `scripts/alongkit/telegram.py`: added `send_message_ex` returning `message_id`, updated `TelegramClient.send_message` to return integer `message_id` when returned by Telegram Bot API, added `edit_message_text` (treating `HTTP 400: message is not modified` as benign success and raising `TelegramRateLimitError` on `HTTP 429 retry_after`).
- Implemented `OperationalChatGateway` and `TelegramChatGateway` rendering secret-redacted (`alongkit.telemetry.redactor.Redactor` + bot token stripping) Live Status Cards updated in-place with `(text, reply_markup)` hash deduplication, `>= 1.5s` throttling on intermediate edits, `429 retry_after` cooldown, and immediate forced flushes for `needs_input` and terminal `run_finished` events.
- Wired `TelegramChatGateway` and Bot-challenge `/start login_<nonce>` / `/login <nonce>` handling inside `RunnerDaemon` (`scripts/alongkit/daemon.py`), keeping single-consumer `getUpdates` ownership.
- Added unit coverage in `tests/test_telegram.py`.

##### Verification Evidence
- `python .along/scripts/test.py tests/test_telegram.py tests/test_daemon.py tests/test_daemon_subprocess_pool.py tests/test_service_auth.py tests/test_alongkit.py -q`: 151 tests ran, OK.
- `python scripts/along_exec.py sanitize`: 1502 files scanned, no banned characters.
- `along graph-impact scripts/alongkit/telegram.py`: healthy, no unexpected blast radius.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [tests/test_telegram.py, tests/test_daemon.py, tests/test_daemon_subprocess_pool.py, tests/test_service_auth.py, tests/test_alongkit.py: 151 passed]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-7]
- Blast Radius: EXECUTED (PASS) [code-review-graph]
- Documentation Parity: SKIPPED (Step 5 owns docs updates)
- Clean Typography: EXECUTED (PASS)

VERDICT: PASS

### Review step-4

---
verdict: pass
defects: []
---

#### Step 4 Review: Authenticated FastAPI Runs & SSE Service + `along serve` / `along daemon --web`

##### Summary
- Added Pydantic v2 schemas in `dashboard/schemas/runs.py` (`AuthStatusResponse`, `AuthChallengeCreateResponse`, `AuthChallengeStatusResponse`, `TelegramWidgetAuthRequest`, `AuthLogoutResponse`, `RunStageSchema`, `RunSummarySchema`, `CreateRunRequest`, `ResumeRunRequest`, `PipelinesListResponse`).
- Implemented `dashboard/api/auth_api.py` (`/api/auth/status`, `/api/auth/challenge`, `/api/auth/challenge/{challenge_id}`, `/api/auth/telegram-widget`, `/api/auth/logout`) with fail-closed `require_authenticated_operator`, `require_csrf_and_origin` (`X-CSRF-Token` + `Origin`/`Referer` check), and `HttpOnly; SameSite=Lax` cookies (`Secure` set only when HTTPS or trusted `X-Forwarded-Proto: https`). `auth_api.py` never calls Telegram `getUpdates`.
- Implemented `dashboard/api/runs_api.py` (`GET /api/runs/pipelines`, `GET /api/runs`, `GET /api/runs/{run_id}`, `POST /api/runs`, `POST /api/runs/{run_id}/stop`, `POST /api/runs/{run_id}/resume`, `GET /api/runs/{run_id}/events`) and extended `dashboard/core/watcher.py` with `event: run_update` and `tail_run_events_sse`.
- Updated `dashboard/api/router.py` and `dashboard/app.py` (`create_app(..., service_mode=False, supervisor=None, auth_provider=None)`) preserving standalone `along dash --web` localhost read-only access while failing closed in `service_mode=True` and replacing wildcard CORS `allow_origins=["*"]` with strict localhost + optional `public_url` validation.
- Wired `along serve` and `along daemon --web` cleanly via `scripts/along_exec.py` -> `scripts/alongkit/commands/daemon.py` (`run_web_service`, `validate_service_bind_config`) with lazy `uvicorn`/`dashboard.app` imports so headless `along daemon` remains 100% FastAPI-free (`ADR-2026-10-29`), enforcing default `127.0.0.1` bind safety.
- Updated `tests/test_daemon.py` and added `tests/test_dashboard_runs_api.py`.

##### Verification Evidence
- `python .along/scripts/test.py tests/test_dashboard_runs_api.py tests/test_daemon.py tests/test_subcommand_help.py tests/test_cli_argparse.py tests/test_alongkit.py -q`: 141 tests ran, OK.
- `python scripts/along_exec.py sanitize`: 1506 files scanned, no banned characters.
- `python scripts/along_exec.py serve --help`: exit 0, valid usage printed.
- `python scripts/along_graph_impact.py dashboard/app.py`: healthy, blast radius reviewed.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [tests/test_dashboard_runs_api.py, tests/test_daemon.py, tests/test_subcommand_help.py, tests/test_cli_argparse.py, tests/test_alongkit.py: 141 passed]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-3, REQ-4, REQ-6, REQ-8, REQ-9]
- Blast Radius: EXECUTED (PASS) [code-review-graph]
- Documentation Parity: SKIPPED (Step 5 owns UI + OpenAPI + docs updates)
- Clean Typography: EXECUTED (PASS)

VERDICT: PASS

### Review step-5

---
verdict: pass
defects: []
---

#### Step 5 Review: Dashboard UI (`packages/dashboard-ui/`), NSwag Client, Docs & Final Integration

##### Summary
- Exported OpenAPI 3.0.3-compatible `packages/dashboard-ui/openapi.json` from `dashboard.app.create_app(service_mode=True)` and regenerated `packages/dashboard-ui/src/api/client.ts` via NSwag toolchain v14.8.0.
- Updated `packages/dashboard-ui/src/types.ts`, `src/bus.ts`, and `src/services/apiService.ts` with typed cookie (`credentials: 'same-origin'`) and `X-CSRF-Token` fetch wrapper, `run_update` SSE listener, and automatic `APP.AUTH.REQUIRED` session expiration handling.
- Implemented `@actdim/dynstruct` + `@actdim/ui-core` UI components cleanly with zero `any`/`as` and zero raw React hooks:
  - `packages/dashboard-ui/src/components/LoginDialog.tsx` (Bot-challenge deep-link, copyable `/login <nonce>`, polling, optional HTTPS Telegram Login Widget loader).
  - `packages/dashboard-ui/src/components/RunLauncherModal.tsx` (issue & pipeline dispatch modal).
  - `packages/dashboard-ui/src/components/ActiveRunsPanel.tsx` (queued/running/paused/historical runs monitor, live `/api/runs/{run_id}/events` SSE tailing, Stop & Resume controls).
  - Updated `packages/dashboard-ui/src/components/Header.tsx` & `src/App.tsx` (preserving 5 tabs in standalone `service_mode=false` for visual smoke compatibility and unlocking `Runs` tab + auth lock flow in `service_mode=true`).
- Added unit tests in `packages/dashboard-ui/src/components/ServiceRuns.test.tsx` and updated mock fixtures in `client.test.ts`, `App.test.tsx`, `SearchModal.test.tsx`.
- Authored `docs/topic--vps-service-and-access.md` and updated `docs/topic--autonomous-environment.md`, `docs/topic--cli-reference.md`, and `docs/topic--architecture.md` (with `along_kb_sync.py --accept-drift docs/topic--architecture.md --reviewed` + full KB sync).
- Normalized LF line endings on all modified/created files matching `.gitattributes`.

##### Verification Evidence
- `python .along/scripts/test.py tests/test_service_auth.py tests/test_daemon_subprocess_pool.py tests/test_dashboard_runs_api.py tests/test_daemon.py tests/test_alongkit.py -q`: 148 tests ran, OK.
- `pnpm --dir packages/dashboard-ui run typecheck`: exit 0.
- `pnpm --dir packages/dashboard-ui run test`: 5 test files, 23 tests passed.
- `pnpm --dir packages/dashboard-ui run build`: Vite production bundle built cleanly (`dashboard/ui/dist/`).
- `python scripts/along_webdev.py run tests/webdev/dashboard-visual-smoke/scenario.yaml`: 2 PASS, 0 FAIL, 0 NOT RUN.
- `python scripts/along_kb_sync.py --check`: exit 0 (22 active root articles, 5 subproject articles, 787 relative links verified, zero drift).
- `python scripts/along_exec.py sanitize`: 1508 files scanned, no banned characters.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [backend 148 passed, frontend 23 passed, webdev smoke 2 passed]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1..REQ-10 verified]
- Blast Radius: EXECUTED (PASS) [checked across Python + TypeScript + docs]
- Documentation Parity: EXECUTED (PASS) [along kb-sync --check green]
- Clean Typography: EXECUTED (PASS)

VERDICT: PASS

## Blackboard Record (2, 2026-12-08T20:07:22Z)

Execution mode: direct; plan revision 1; approved: true.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: unified-daemon-dashboard-service
- 2026-12-08T20:03:58Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-08T20:04:10Z edit tests/test_telegram.py
