# Execution Plan: Bidirectional Telegram Operational Gateway & Execution Gates

Execution Mode: Role-Based

Order in Roadmap: #7 (Depends on `#6: feat--unified-daemon-dashboard-service`, plus completed `feat--agent-run-protocol-core` and `feat--vps-runner-daemon`)

## Goal

Extend the unified daemon/dashboard service (`#6`) into a full bidirectional Telegram operational gateway: `/run`, `/task` (auto-anchoring non-stub `.along/ISSUES/` tickets), paginated `/issues`, inline `@bot issue <query>`, cross-process synchronous blocking `PreToolUse` approval gates (`[ Approve ]` / `[ Reject ]`), multi-room and Forum Topic routing (`room_bindings` + `message_thread_id`), and HTTPS Telegram Mini App (`initData`) authentication.

## Architecture & Invariants (Critical Guardrails)

1. **Cross-Process `PreToolUse` Escalation Without Leaking `TELEGRAM_BOT_TOKEN` (`along_hook.py`, `hooks/escalation.py`, `daemon.py`)**:
   - **Process boundary fact**: `PreToolUse` hooks do NOT execute inside the `RunnerDaemon` Python process; agent harnesses (`claude`, `codex`, `opencode`, `pi`, `dsh`) spawn short-lived `python scripts/along_hook.py --runtime <rt> --event PreToolUse` child processes. Therefore an in-memory `set_escalation_handler()` inside `RunnerDaemon` does NOT reach `along_hook.py`, and child agent environments MUST NEVER receive `TELEGRAM_BOT_TOKEN` (preventing autonomous shell commands from exfiltrating the bot secret).
   - **Zero-secret IPC architecture**:
     - When `RunnerDaemon` launches a worker subprocess, it injects `ALONG_ESCALATION_DIR=<repo>/.along/.daemon/escalations/<run_id>` (and `ALONG_DAEMON_RUN_ID=<run_id>`) via `BaseRunner.ENV_ALLOW` / `env_overrides`. Keeping escalation files under `.along/.daemon/escalations/` (gitignored) also guarantees `session.unrecorded_files()` never blocks `along wrap <slug>`.
     - In `scripts/along_hook.py` (or inside `alongkit.hooks.escalation.route_escalation()` when `get_escalation_handler()` is `None` and `os.environ.get("ALONG_ESCALATION_DIR")` is set): automatically invoke `FileEscalationHandler`:
       1. Generate a compact 12-hex-char `req_id` (`esc_<12hex>`, keeping Telegram `callback_data` well under Telegram's strict **64-byte UTF-8 limit**, e.g. `esc_ok:a1b2c3d4e5f6` = 19 bytes).
       2. Atomically write `<ALONG_ESCALATION_DIR>/<req_id>.request.json` containing `{req_id, run_id, issue_slug, op_type, tool_name, redacted_detail, redacted_command, created_at, expires_at}` (redacted via `alongkit.telemetry.redactor.Redactor`).
       3. Poll locally (every `0.25s`, zero network/Telegram calls from child) for `<ALONG_ESCALATION_DIR>/<req_id>.decision.json` up to `ALONG_ESCALATION_TIMEOUT` (default `120s`). On timeout or `"decision": "reject"`, return fail-closed `GateResult(decision=GateDecision.DENY, exit_code=2, ...)`; on `"decision": "approve"`, return `GateResult(decision=GateDecision.ALLOW, ...)`.
     - Meanwhile `RunnerDaemon`'s supervisor loop monitors `.along/.daemon/escalations/*/*.request.json`:
       1. Immediately updates the run's Live Status Card via `editMessageText` (`Status: WAITING FOR APPROVAL`, redacted operation preview, inline buttons `[ Approve ]` -> `esc_ok:<req_id>` and `[ Reject ]` -> `esc_no:<req_id>`).
       2. On `callback_query` (`esc_ok:<req_id>` / `esc_no:<req_id>`), verifies clicking `user_id` against the target repo's `operators` allowlist, acquires an atomic single-winner lock via `os.open("<req_id>.decision.json", os.O_CREAT | os.O_EXCL | os.O_WRONLY)` (if `FileExistsError`, reads existing winner and calls `answerCallbackQuery(show_alert=True, text="Decision already recorded by @...")`), writes `{decision, user_id, username, decided_at}`, calls `answerCallbackQuery`, and updates the Live Status Card in-place with attribution (`[x] Approved by @operator at HH:MM UTC`).

2. **Telegram Bot API Serialization & Forum Topic Routing (`scripts/alongkit/telegram.py`, `service_config.py`, `daemon.py`)**:
   - **Fix `getUpdates` `allowed_updates` serialization**: in `TelegramClient.get_updates()`, `params["allowed_updates"]` MUST be JSON-encoded (`json.dumps(list(allowed_updates))`) before `urllib.parse.urlencode(params)` (or sent as a POST JSON body), fixing the stdlib `urlencode` bug that previously serialized Python single-quoted `['message']` and would break `["message", "callback_query", "inline_query"]`.
   - **64-byte `callback_data` budget**: enforce `len(callback_data.encode("utf-8")) <= 64` in keyboard helper builders (`esc_ok:<id>`, `esc_no:<id>`, `plan_ok:<id>`, `iss_p:<page>:<filter>`, `run_i:<short_hash>`).
   - **Forum Topic `message_thread_id` propagation**:
     - Extend `TelegramClient.send_message(..., message_thread_id: Optional[int] = None, reply_markup: Optional[Dict[str, Any]] = None)` so all replies and initial Live Status Cards in Forum Topics stay inside the bound topic thread (`editMessageText` uses `(chat_id, message_id)`).
     - `room_bindings` in host-external `service.yaml` / `config.json`: resolve `(str(chat_id), str(message_thread_id) if message_thread_id else None)` -> `repo_root` / `project_slug`. Reject unmapped DMs or unmapped chats with an ambiguity error unless the command explicitly qualifies `<project_slug>:<issue_slug>` (and the operator is in that repo's `operators` allowlist).

3. **Issue Anchoring (`/task`, `/run`) & Plan Approval Respecting `ALONG_ARCHITECT_SELF_APPROVAL` (`PROTOCOL.md` line 61)**:
   - `/run <type>--<slug>` or `/run #<slug>` (`--branch`, `--dry-run`, `--runtime`, `--model`, `--effort`, `--autonomy-limit`): resolves existing ticket in the bound repo and enqueues into `#6`'s subprocess pool.
   - `/task "<title>" [--type feat|bug|debt|task] [--priority high|medium|low]`: creates a valid, **non-stub** `.along/ISSUES/<type>--<slug>.md` file (`source: telegram-remote` in frontmatter, populated `## Problem`, `## Requirements`, and `## Acceptance Criteria` derived from `<title>` so `entities.is_issue_stub()` passes during `along start`!), runs `entities.sync_issues_board()`, and enqueues execution.
   - **Plan approval checkpoint in Telegram**: per `PROTOCOL.md`, unless `ALONG_ARCHITECT_SELF_APPROVAL=1` is set in operator env, unapproved plans halt at `needs-input` (`plan_status: needs-approval`). When a daemon run pauses with `needs-input` due to an unapproved plan (or open question in `.along/.session/<slug>/questions/*.md`), the Live Status Card renders `[ Approve Plan & Resume ]` (`plan_ok:<run_id>`) / `[ Cancel ]` (or option buttons / reply capture writing the answer to the `.md` question file, never child stdin) so the operator can approve (`session.approve_issue_plan`) and resume the run directly from Telegram.

4. **Telegram Mini App (TMA) `initData` vs Login Widget HMAC Distinction (`scripts/alongkit/auth.py`, `dashboard/api/auth_api.py`)**:
   - Do NOT reuse Login Widget's `SHA256(bot_token)` key for Mini App `initData`!
   - Per Telegram WebApp spec, `verify_telegram_webapp_init_data(init_data_raw, bot_token, max_age_seconds=3600)` MUST compute:
     `secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()`
     then `expected_hash = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()`, compare via `hmac.compare_digest`, verify `auth_date` freshness, extract `user.id`, check membership in `operators`, and issue the standard `#6` signed session cookie + CSRF token via `POST /api/auth/telegram-webapp`.

## Steps

### Step 1: Bot API Interactive Extensions, `room_bindings` & `/run` / `/task` / `/issues` / Inline Search
1. Update `scripts/alongkit/telegram.py`: fix JSON serialization of `allowed_updates=["message", "callback_query", "inline_query"]`, add `message_thread_id` and `reply_markup` to `send_message`, add `answer_callback_query` and `answer_inline_query`, and add inline keyboard helpers enforcing the 64-byte `callback_data` limit.
2. Extend `scripts/alongkit/service_config.py` and `scripts/alongkit/daemon.py` with multi-repo `room_bindings` (`chat_id` + optional Forum `message_thread_id` -> `repo_root`, `project_slug`), ambiguity rejection on unmapped chats without `<project>:<slug>`, and strict per-repo `user_id` operator checks on every `message`, `callback_query`, and `inline_query`.
3. Implement `/run` (with `--branch`, `--dry-run`, `--runtime`, `--model`, `--effort`, `--autonomy-limit`), `/task` (creating non-stub `source: telegram-remote` `.along/ISSUES/` tickets + syncing `ISSUES.md`), paginated `/issues [active|backlog|all]` cards with `[ Run Task ]` callback, and `@bot issue <query>` inline query results.

### Step 2: Zero-Secret Cross-Process `PreToolUse` Escalation & `needs-input` Plan/Question Callbacks
1. Implement `FileEscalationHandler` in `scripts/alongkit/hooks/escalation.py` and auto-wire it in `scripts/along_hook.py` / `route_escalation()` whenever `ALONG_ESCALATION_DIR` is present in `os.environ` (also adding `ALONG_ESCALATION_DIR`, `ALONG_ESCALATION_TIMEOUT`, `ALONG_DAEMON_RUN_ID` to `BaseRunner.ENV_ALLOW`), enforcing secret redaction and fail-closed `GateDecision.DENY` on timeout.
2. Add escalation request watcher + atomic `O_CREAT | O_EXCL` decision writer in `RunnerDaemon` (`scripts/alongkit/daemon.py`), updating the Live Status Card with `[ Approve ]` / `[ Reject ]`, resolving multi-operator callback races with `@operator` alert attribution, and recording escalation outcomes.
3. Add callback handlers on `needs-input` Live Status Cards for `[ Approve Plan & Resume ]` (recording `approve_issue_plan` when an allowlisted operator taps approve, then invoking `#6` run resume) and file-based question answers (`.along/.session/<slug>/questions/<id>.md`).

### Step 3: Telegram Mini App (`initData`) Auth, Hermetic Tests & Documentation
1. Implement `verify_telegram_webapp_init_data` (`HMAC-SHA256("WebAppData", bot_token)`) in `scripts/alongkit/auth.py`, expose `POST /api/auth/telegram-webapp` in `dashboard/api/auth_api.py`, and add transparent `window.Telegram?.WebApp?.initData` auto-login detection in `packages/dashboard-ui/` when opened inside Telegram over HTTPS (rebuilding local `dashboard/ui/dist/`).
2. Create `tests/test_telegram_gateway.py` and `tests/test_escalation_callbacks.py` covering:
   - `getUpdates` JSON-encoded `allowed_updates` query formatting and 64-byte `callback_data` validation.
   - `room_bindings` (`chat_id` + `message_thread_id`) routing, Forum Topic thread preservation, unmapped chat ambiguity rejection, and unauthorized `user_id` rejection across messages, callbacks, and inline queries.
   - `/task` non-stub issue creation (`is_issue_stub` == `False`), `/issues` pagination, and `@bot issue` inline search.
   - End-to-end cross-process `along_hook.py --event PreToolUse` escalation via `ALONG_ESCALATION_DIR` (zero `TELEGRAM_BOT_TOKEN` in child env): approve, reject, atomic multi-operator race winner + alert, 120s timeout fail-closed `DENY`, and secret redaction.
   - `needs-input` plan approval & resume callback, plus Telegram Mini App `initData` (`"WebAppData"` HMAC) success, replay/expired `auth_date` rejection, and non-operator rejection.
3. Update `docs/topic--vps-service-and-access.md` and `docs/topic--agent-run-protocol.md` with Telegram commands, `room_bindings`, cross-process escalation flow, and HTTPS Mini App setup, then run `python scripts/along_kb_sync.py`.

## Verification Plan
- `python .along/scripts/test.py tests/test_telegram_gateway.py tests/test_escalation_callbacks.py tests/test_escalation.py tests/test_service_auth.py tests/test_daemon.py -q`
- `pnpm --dir packages/dashboard-ui run typecheck` and `pnpm --dir packages/dashboard-ui run test`
- `python scripts/along_kb_sync.py --check` and `python scripts/along_exec.py sanitize`
- `python .along/scripts/test.py -q`

## Revision 2 (2026-12-09T16:36:12Z, along plan revise)

Reason: Align with ADR-2026-12-09 ACP runtime bridge: transport-independent escalation schema, shared env keys, event-driven card, depends on runner reliability fixes

# Execution Plan: Bidirectional Telegram Operational Gateway & Execution Gates

Execution Mode: Role-Based

Order in Roadmap: #7 (Depends on `#6: feat--unified-daemon-dashboard-service`, plus completed `feat--agent-run-protocol-core` and `feat--vps-runner-daemon`). Revision 2 (2026-12-09): starts after `bug--orchestration-runner-reliability` (one run id, cancel finalization, resume from the run's own checkpoint), which the Live Status Card and `[ Approve Plan & Resume ]` rely on.

## Goal

Extend the unified daemon/dashboard service (`#6`) into a full bidirectional Telegram operational gateway: `/run`, `/task` (auto-anchoring non-stub `.along/ISSUES/` tickets), paginated `/issues`, inline `@bot issue <query>`, cross-process synchronous blocking `PreToolUse` approval gates (`[ Approve ]` / `[ Reject ]`), multi-room and Forum Topic routing (`room_bindings` + `message_thread_id`), and HTTPS Telegram Mini App (`initData`) authentication.

## Architecture & Invariants (Critical Guardrails)

1. **Cross-Process `PreToolUse` Escalation Without Leaking `TELEGRAM_BOT_TOKEN` (`along_hook.py`, `hooks/escalation.py`, `daemon.py`)**:
   - **Process boundary fact**: `PreToolUse` hooks do NOT execute inside the `RunnerDaemon` Python process; agent harnesses (`claude`, `codex`, `opencode`, `pi`, `dsh`) spawn short-lived `python scripts/along_hook.py --runtime <rt> --event PreToolUse` child processes. Therefore an in-memory `set_escalation_handler()` inside `RunnerDaemon` does NOT reach `along_hook.py`, and child agent environments MUST NEVER receive `TELEGRAM_BOT_TOKEN` (preventing autonomous shell commands from exfiltrating the bot secret).
   - **Zero-secret IPC architecture**:
     - When `RunnerDaemon` launches a worker subprocess, it injects `ALONG_ESCALATION_DIR=<repo>/.along/.daemon/escalations/<run_id>` (and `ALONG_DAEMON_RUN_ID=<run_id>`) via `BaseRunner.ENV_ALLOW` / `env_overrides`. Keeping escalation files under `.along/.daemon/escalations/` (gitignored) also guarantees `session.unrecorded_files()` never blocks `along wrap <slug>`.
     - In `scripts/along_hook.py` (or inside `alongkit.hooks.escalation.route_escalation()` when `get_escalation_handler()` is `None` and `os.environ.get("ALONG_ESCALATION_DIR")` is set): automatically invoke `FileEscalationHandler`:
       1. Generate a compact 12-hex-char `req_id` (`esc_<12hex>`, keeping Telegram `callback_data` well under Telegram's strict **64-byte UTF-8 limit**, e.g. `esc_ok:a1b2c3d4e5f6` = 19 bytes).
       2. Atomically write `<ALONG_ESCALATION_DIR>/<req_id>.request.json` containing `{req_id, run_id, issue_slug, op_type, tool_name, redacted_detail, redacted_command, created_at, expires_at}` (redacted via `alongkit.telemetry.redactor.Redactor`).
       3. Poll locally (every `0.25s`, zero network/Telegram calls from child) for `<ALONG_ESCALATION_DIR>/<req_id>.decision.json` up to `ALONG_ESCALATION_TIMEOUT` (default `120s`). On timeout or `"decision": "reject"`, return fail-closed `GateResult(decision=GateDecision.DENY, exit_code=2, ...)`; on `"decision": "approve"`, return `GateResult(decision=GateDecision.ALLOW, ...)`.
     - Meanwhile `RunnerDaemon`'s supervisor loop monitors `.along/.daemon/escalations/*/*.request.json`:
       1. Immediately updates the run's Live Status Card via `editMessageText` (`Status: WAITING FOR APPROVAL`, redacted operation preview, inline buttons `[ Approve ]` -> `esc_ok:<req_id>` and `[ Reject ]` -> `esc_no:<req_id>`).
       2. On `callback_query` (`esc_ok:<req_id>` / `esc_no:<req_id>`), verifies clicking `user_id` against the target repo's `operators` allowlist, acquires an atomic single-winner lock via `os.open("<req_id>.decision.json", os.O_CREAT | os.O_EXCL | os.O_WRONLY)` (if `FileExistsError`, reads existing winner and calls `answerCallbackQuery(show_alert=True, text="Decision already recorded by @...")`), writes `{decision, user_id, username, decided_at}`, calls `answerCallbackQuery`, and updates the Live Status Card in-place with attribution (`[x] Approved by @operator at HH:MM UTC`).

2. **Telegram Bot API Serialization & Forum Topic Routing (`scripts/alongkit/telegram.py`, `service_config.py`, `daemon.py`)**:
   - **Fix `getUpdates` `allowed_updates` serialization**: in `TelegramClient.get_updates()`, `params["allowed_updates"]` MUST be JSON-encoded (`json.dumps(list(allowed_updates))`) before `urllib.parse.urlencode(params)` (or sent as a POST JSON body), fixing the stdlib `urlencode` bug that previously serialized Python single-quoted `['message']` and would break `["message", "callback_query", "inline_query"]`.
   - **64-byte `callback_data` budget**: enforce `len(callback_data.encode("utf-8")) <= 64` in keyboard helper builders (`esc_ok:<id>`, `esc_no:<id>`, `plan_ok:<id>`, `iss_p:<page>:<filter>`, `run_i:<short_hash>`).
   - **Forum Topic `message_thread_id` propagation**:
     - Extend `TelegramClient.send_message(..., message_thread_id: Optional[int] = None, reply_markup: Optional[Dict[str, Any]] = None)` so all replies and initial Live Status Cards in Forum Topics stay inside the bound topic thread (`editMessageText` uses `(chat_id, message_id)`).
     - `room_bindings` in host-external `service.yaml` / `config.json`: resolve `(str(chat_id), str(message_thread_id) if message_thread_id else None)` -> `repo_root` / `project_slug`. Reject unmapped DMs or unmapped chats with an ambiguity error unless the command explicitly qualifies `<project_slug>:<issue_slug>` (and the operator is in that repo's `operators` allowlist).

3. **Issue Anchoring (`/task`, `/run`) & Plan Approval Respecting `ALONG_ARCHITECT_SELF_APPROVAL` (`PROTOCOL.md` line 61)**:
   - `/run <type>--<slug>` or `/run #<slug>` (`--branch`, `--dry-run`, `--runtime`, `--model`, `--effort`, `--autonomy-limit`): resolves existing ticket in the bound repo and enqueues into `#6`'s subprocess pool.
   - `/task "<title>" [--type feat|bug|debt|task] [--priority high|medium|low]`: creates a valid, **non-stub** `.along/ISSUES/<type>--<slug>.md` file (`source: telegram-remote` in frontmatter, populated `## Problem`, `## Requirements`, and `## Acceptance Criteria` derived from `<title>` so `entities.is_issue_stub()` passes during `along start`!), runs `entities.sync_issues_board()`, and enqueues execution.
   - **Plan approval checkpoint in Telegram**: per `PROTOCOL.md`, unless `ALONG_ARCHITECT_SELF_APPROVAL=1` is set in operator env, unapproved plans halt at `needs-input` (`plan_status: needs-approval`). When a daemon run pauses with `needs-input` due to an unapproved plan (or open question in `.along/.session/<slug>/questions/*.md`), the Live Status Card renders `[ Approve Plan & Resume ]` (`plan_ok:<run_id>`) / `[ Cancel ]` (or option buttons / reply capture writing the answer to the `.md` question file, never child stdin) so the operator can approve (`session.approve_issue_plan`) and resume the run directly from Telegram.

4. **Telegram Mini App (TMA) `initData` vs Login Widget HMAC Distinction (`scripts/alongkit/auth.py`, `dashboard/api/auth_api.py`)**:
   - Do NOT reuse Login Widget's `SHA256(bot_token)` key for Mini App `initData`!
   - Per Telegram WebApp spec, `verify_telegram_webapp_init_data(init_data_raw, bot_token, max_age_seconds=3600)` MUST compute:
     `secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()`
     then `expected_hash = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()`, compare via `hmac.compare_digest`, verify `auth_date` freshness, extract `user.id`, check membership in `operators`, and issue the standard `#6` signed session cookie + CSRF token via `POST /api/auth/telegram-webapp`.

## Steps

### Step 1: Bot API Interactive Extensions, `room_bindings` & `/run` / `/task` / `/issues` / Inline Search
1. Update `scripts/alongkit/telegram.py`: fix JSON serialization of `allowed_updates=["message", "callback_query", "inline_query"]`, add `message_thread_id` and `reply_markup` to `send_message`, add `answer_callback_query` and `answer_inline_query`, and add inline keyboard helpers enforcing the 64-byte `callback_data` limit.
2. Extend `scripts/alongkit/service_config.py` and `scripts/alongkit/daemon.py` with multi-repo `room_bindings` (`chat_id` + optional Forum `message_thread_id` -> `repo_root`, `project_slug`), ambiguity rejection on unmapped chats without `<project>:<slug>`, and strict per-repo `user_id` operator checks on every `message`, `callback_query`, and `inline_query`.
3. Implement `/run` (with `--branch`, `--dry-run`, `--runtime`, `--model`, `--effort`, `--autonomy-limit`), `/task` (creating non-stub `source: telegram-remote` `.along/ISSUES/` tickets + syncing `ISSUES.md`), paginated `/issues [active|backlog|all]` cards with `[ Run Task ]` callback, and `@bot issue <query>` inline query results.

### Step 2: Zero-Secret Cross-Process `PreToolUse` Escalation & `needs-input` Plan/Question Callbacks
1. Implement `FileEscalationHandler` in `scripts/alongkit/hooks/escalation.py` and auto-wire it in `scripts/along_hook.py` / `route_escalation()` whenever `ALONG_ESCALATION_DIR` is present in `os.environ` (also adding `ALONG_ESCALATION_DIR`, `ALONG_ESCALATION_TIMEOUT`, `ALONG_DAEMON_RUN_ID` to `BaseRunner.ENV_ALLOW`), enforcing secret redaction and fail-closed `GateDecision.DENY` on timeout.
   - Revision 2: the escalation request is a transport-independent, versioned record: `{schema: 1, req_id, run_id, issue_slug, source: "hook" | "acp", kind: "tool" | "question" | "plan", op_type, tool_name, redacted_detail, redacted_command, options, created_at, expires_at}`; the decision record is `{schema: 1, req_id, decision, option_id, user_id, username, decided_at}`. Put the read/write helpers in `alongkit.hooks.escalation` as the only API, so `feat--acp-runtime-bridge` writes ACP `session/request_permission` requests through the same helpers instead of a second channel. `source: "acp"` is accepted and rendered now (tests use a synthetic request); nothing else of the bridge is built here.
   - Revision 2: the env names above are exported as one constant tuple (`ESCALATION_ENV_KEYS`) consumed by `BaseRunner.ENV_ALLOW` now and by the bridge launcher later.
2. Add escalation request watcher + atomic `O_CREAT | O_EXCL` decision writer in `RunnerDaemon` (`scripts/alongkit/daemon.py`), updating the Live Status Card with `[ Approve ]` / `[ Reject ]`, resolving multi-operator callback races with `@operator` alert attribution, and recording escalation outcomes.
   - Revision 2: the Live Status Card renders from run events (the stage-level schema today: `run_started`, `stage_*`, `needs_input`, `run_finished`, plus escalation records), through one renderer function that takes events, not runner internals, so tool-level lines from the bridge's event schema plug in later without touching the Telegram code.
3. Add callback handlers on `needs-input` Live Status Cards for `[ Approve Plan & Resume ]` (recording `approve_issue_plan` when an allowlisted operator taps approve, then invoking `#6` run resume) and file-based question answers (`.along/.session/<slug>/questions/<id>.md`).

### Step 3: Telegram Mini App (`initData`) Auth, Hermetic Tests & Documentation
1. Implement `verify_telegram_webapp_init_data` (`HMAC-SHA256("WebAppData", bot_token)`) in `scripts/alongkit/auth.py`, expose `POST /api/auth/telegram-webapp` in `dashboard/api/auth_api.py`, and add transparent `window.Telegram?.WebApp?.initData` auto-login detection in `packages/dashboard-ui/` when opened inside Telegram over HTTPS (rebuilding local `dashboard/ui/dist/`).
2. Create `tests/test_telegram_gateway.py` and `tests/test_escalation_callbacks.py` covering:
   - `getUpdates` JSON-encoded `allowed_updates` query formatting and 64-byte `callback_data` validation.
   - `room_bindings` (`chat_id` + `message_thread_id`) routing, Forum Topic thread preservation, unmapped chat ambiguity rejection, and unauthorized `user_id` rejection across messages, callbacks, and inline queries.
   - `/task` non-stub issue creation (`is_issue_stub` == `False`), `/issues` pagination, and `@bot issue` inline search.
   - End-to-end cross-process `along_hook.py --event PreToolUse` escalation via `ALONG_ESCALATION_DIR` (zero `TELEGRAM_BOT_TOKEN` in child env): approve, reject, atomic multi-operator race winner + alert, 120s timeout fail-closed `DENY`, and secret redaction.
   - `needs-input` plan approval & resume callback, plus Telegram Mini App `initData` (`"WebAppData"` HMAC) success, replay/expired `auth_date` rejection, and non-operator rejection.
   - Revision 2: escalation record schema round-trip for `source: "hook"` and a synthetic `source: "acp"` request with options; card renderer driven only by an event list.
3. Update `docs/topic--vps-service-and-access.md` and `docs/topic--agent-run-protocol.md` with Telegram commands, `room_bindings`, cross-process escalation flow, and HTTPS Mini App setup, then run `python scripts/along_kb_sync.py`.

## Verification Plan
- `python .along/scripts/test.py tests/test_telegram_gateway.py tests/test_escalation_callbacks.py tests/test_escalation.py tests/test_service_auth.py tests/test_daemon.py -q`
- `pnpm --dir packages/dashboard-ui run typecheck` and `pnpm --dir packages/dashboard-ui run test`
- `python scripts/along_kb_sync.py --check` and `python scripts/along_exec.py sanitize`
- `python .along/scripts/test.py -q`
