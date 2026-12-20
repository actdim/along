---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-21
slug: agent-execution-gate-telegram
agent: antigravity
branch: main
commit: 3b0068c7
summary: 'Implemented Telegram gateway MVP: JSON allowed_updates, answerCallbackQuery, card interactions and escalation history, exclusive escalation decision writer and listing helpers, gateway_actions codec/keyboard/task parsing/issue rendering, daemon ALONG_ESCALATION_DIR wiring, callback/answer/task-title handlers, unit tests, and docs. Deferred non-MVP ACs remain unticked for feat--telegram-gateway-extended.'
milestone: v5.0.0-agent-run-protocol-and-observability
issues_advanced: []
issues_completed: []
decisions: []
files: [.along/ISSUES/feat--agent-execution-gate-telegram.md, .along/ISSUES/feat--agent-execution-gate-telegram/plan.md, docs/topic--agent-run-protocol.md, docs/topic--vps-service-and-access.md, scripts/alongkit/daemon.py, scripts/alongkit/gateway_actions.py, scripts/alongkit/hooks/escalation.py, scripts/alongkit/telegram.py, tests/test_telegram_gateway.py]
---

# Session: Agent execution gate telegram

## Summary
Implemented Telegram gateway MVP: JSON allowed_updates, answerCallbackQuery, card interactions and escalation history, exclusive escalation decision writer and listing helpers, gateway_actions codec/keyboard/task parsing/issue rendering, daemon ALONG_ESCALATION_DIR wiring, callback/answer/task-title handlers, unit tests, and docs. Deferred non-MVP ACs remain unticked for feat--telegram-gateway-extended.

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: role-based; plan revision 2; approved: true.

| Step | Title | Status | Retries | Review |
| --- | --- | --- | --- | --- |
| 1 | Step 1 | passed | 0 | yes |
| 2 | Step 2 | passed | 0 | yes |
| 3 | Step 3 | passed | 0 | yes |
| 4 | Step 4 | passed | 0 | yes |
| 5 | Step 5 | passed | 0 | yes |

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: agent-execution-gate-telegram
- 2026-12-20T23:16:22Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-20T23:17:05Z plan approved (along scratch; approved_via: cli-unverified)
- 2026-12-20T23:17:56Z denied [team_step_active] edit_file: along-team Step Violation [gate: team-step-active]: 'agent-execution-gate-telegram' runs the along-team step loop, but no step is in progress, so 'scripts/al...
- 2026-12-20T23:17:56Z denied [team_step_active] write_file: along-team Step Violation [gate: team-step-active]: 'agent-execution-gate-telegram' runs the along-team step loop, but no step is in progress, so 'tests/test...
- 2026-12-20T23:18:01Z step 1: pending -> in-progress
- 2026-12-20T23:18:16Z resolved denial d-23c279 [team_step_active] by retry
- 2026-12-20T23:18:16Z edit scripts/alongkit/telegram.py
- 2026-12-20T23:18:17Z resolved denial d-62c3ea [team_step_active] by retry
- 2026-12-20T23:18:17Z edit tests/test_telegram_gateway.py
- 2026-12-20T23:18:36Z step 1: in-progress -> passed
- 2026-12-20T23:18:40Z step 2: pending -> in-progress
- 2026-12-20T23:18:54Z edit scripts/alongkit/hooks/escalation.py
- 2026-12-20T23:18:55Z edit tests/test_telegram_gateway.py
- 2026-12-20T23:19:19Z step 2: in-progress -> passed
- 2026-12-20T23:19:22Z step 3: pending -> in-progress
- 2026-12-20T23:19:44Z edit scripts/alongkit/gateway_actions.py
- 2026-12-20T23:19:45Z edit tests/test_telegram_gateway.py
- 2026-12-20T23:19:56Z step 3: in-progress -> passed
- 2026-12-20T23:20:01Z step 4: pending -> in-progress
- 2026-12-20T23:20:56Z edit scripts/alongkit/daemon.py
- 2026-12-20T23:20:57Z edit tests/test_telegram_gateway.py
- 2026-12-20T23:21:25Z edit scripts/alongkit/daemon.py
- 2026-12-20T23:22:27Z step 4: in-progress -> passed
- 2026-12-20T23:22:31Z step 5: pending -> in-progress
- 2026-12-20T23:22:44Z edit docs/topic--vps-service-and-access.md
- 2026-12-20T23:22:45Z edit docs/topic--agent-run-protocol.md
- 2026-12-20T23:22:46Z edit .along/ISSUES/feat--agent-execution-gate-telegram.md
- 2026-12-20T23:24:11Z edit .along/ISSUES/feat--agent-execution-gate-telegram/plan.md
- 2026-12-20T23:24:16Z step 5: in-progress -> passed
- 2026-12-20T23:27:43Z test pass (Wrap Quality Gate)

### Review step-1

---
verdict: pass
defects: []
---

#### Step 1 Review: Telegram client - JSON allowed_updates, answerCallbackQuery, card interactions

##### Summary
- Added `ALLOWED_UPDATES = ("message", "callback_query")` and exported it plus `answer_callback_query` in `scripts/alongkit/telegram.py` `__all__`.
- Updated `TelegramClient.get_updates` to serialize `allowed_updates` with `json.dumps(list(ALLOWED_UPDATES))`.
- Added module function `answer_callback_query` and method `TelegramClient.answer_callback_query` returning safe `(bool, str)` / `bool` without raising or leaking the bot token.
- Updated `OperationalChatGateway.send_or_update_run_card`, `TelegramChatGateway.send_or_update_run_card`, and `TelegramChatGateway.render_run_card` with keyword `interactions` to render escalation history, pending escalations, and open questions, suppressing `Resume:` when open questions are present.

##### Verification
- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_telegram_gateway.py tests/test_telegram.py -q` -> 11 tests OK.
- `test_single_home_for_telegram_api_endpoint` passed.

### Review step-2

---
verdict: pass
defects: []
---

#### Step 2 Review: Escalation helpers for the daemon side

##### Summary
- Added `ESCALATION_DECISIONS = ("approve", "reject")` and `_SAFE_REQ_ID_RE` to `scripts/alongkit/hooks/escalation.py` without changing any existing ACP escalation functions or record schema.
- Added `write_escalation_decision(directory, req_id, decision, *, user_id, username=None, option_id=None)` using temp file + `os.link` for exclusive atomic creation and returning `(False, existing_record)` on `FileExistsError`, cleaning up `.tmp` in `finally`.
- Added `list_escalations(directory, now=None)` returning `*.request.json` entries annotated with `state` (`pending`, `approved`, `rejected`, `withdrawn`, `expired`) and `decision_record` when decided.
- Added `TestEscalationDecisionFiles` in `tests/test_telegram_gateway.py` using `hermetic.temp_dir`.

##### Verification
- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_telegram_gateway.py tests/test_acp_escalation.py tests/test_autonomous_gate_profile.py -q` -> 51 tests OK.

### Review step-3

---
verdict: pass
defects: []
---

#### Step 3 Review: Callback codec, keyboard, /task parsing, and issue rendering

##### Summary
- Created `scripts/alongkit/gateway_actions.py` with `__main__` library guard, pure stdlib helpers (`encode_callback`, `decode_callback`, `build_interaction_keyboard`, `TaskRequest`, `parse_task_args`, `derive_remote_slug`, `render_remote_issue`), no network imports, and ASCII-only escapes for smart quotes.
- Enforced 64-byte UTF-8 limit and part regex validation (`^[A-Za-z0-9._-]{1,64}$`, rejecting `..`) in callback encoding/decoding.
- Verified `render_remote_issue` emits front matter with `source: telegram-remote`, `status: in-progress`, title only in body, and passes `entities.is_issue_stub` as non-stub.
- Added `TestGatewayActions` in `tests/test_telegram_gateway.py`.

##### Verification
- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_telegram_gateway.py -q` -> 12 tests OK.

### Review step-4

---
verdict: pass
defects: []
---

#### Step 4 Review: Daemon - escalation dir, interactions on every card, callbacks, /answer, /task "<title>"

##### Summary
- Added `get_run_escalation_dir`, `_format_decision_by`, `_SEED_ISSUE_PATH_RE`, `_QUESTION_ID_RE`, and `RunnerDaemon._run_context_root` in `scripts/alongkit/daemon.py`.
- Extended `enqueue_run` with `auto_approve_plan`, `seed_issue`, and `"escalations": []`; extended `_build_worker_command` to pass `--auto-approve-plan`; updated `_dispatch_queued_runs` to validate/write `seed_issue` into `exec_cwd`, create `ALONG_ESCALATION_DIR`, and inject it into `extra_env`.
- Added `_WorkerHandle.interaction_fp`, `_collect_interactions`, `_sync_escalation_history`, and unified `_send_card` used by `_on_run_started_notification`, `_on_run_events_notification`, `_on_run_finished_notification`, and `_poll_worker_events_locked` (so interaction changes refresh the card even without new run events).
- Added `handle_callback_query`, `_answer_callback`, `_decide_escalation`, `_apply_question_answer`, `_answer_question_option`, and `handle_answer_command`.
- Updated `handle_task_command` (preserving existing legacy inline mode behavior for `tests/test_daemon.py` callers) and `process_update` to route `callback_query`, `/task "<title>"`, `/run <slug> [--auto-approve-plan]`, `/answer`, and updated `/help`.
- Removed an accidental duplicate block emitted between `handle_stop_command` and `handle_resume_command` before running tests.
- Added `TestDaemonGateway` (14 tests) in `tests/test_telegram_gateway.py` using `hermetic.make_repo_fixture(..., test=self)` and `hermetic.along_home(self)`.

##### Verification
- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_telegram_gateway.py tests/test_telegram.py tests/test_daemon.py tests/test_daemon_subprocess_pool.py -q` -> 88 tests OK.

### Review step-5

---
verdict: pass
defects: []
---

#### Step 5 Review: Docs, ticket ACs, and verification

##### Summary
- Added `### Telegram control (MVP)` subsection to `docs/topic--vps-service-and-access.md` covering commands, escalation buttons, `ALONG_ESCALATION_DIR` / `ALONG_ESCALATION_TIMEOUT`, question buttons and `/answer`, worktree behavior for `/task`, lack of Telegram plan approval in MVP, and the semi-autonomous vs IDE operational boundary.
- Added daemon decision-writer (`write_escalation_decision`, `list_escalations`) and run record `escalations` history paragraph to `docs/topic--agent-run-protocol.md`.
- Ticked `[x]` on the 7 implemented MVP Acceptance Criteria (plus the already-ticked 409 AC = 8 total) in `.along/ISSUES/feat--agent-execution-gate-telegram.md`, leaving the 5 deferred ACs unticked `[ ]` per `plan.md`.
- Ticked `[x]` on all Definition of done items in `.along/ISSUES/feat--agent-execution-gate-telegram/plan.md`.

##### Verification
- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_telegram_gateway.py tests/test_telegram.py tests/test_daemon.py tests/test_daemon_subprocess_pool.py tests/test_acp_escalation.py tests/test_autonomous_gate_profile.py tests/test_alongkit.py tests/test_cli_argparse.py tests/test_zz_hermetic_suite.py -q` -> 236 tests OK.
- `python scripts/along_kb_sync.py --check` -> exit 0 (39 + 840 relative links verified).
- `python scripts/along_exec.py lint <8 modified files>` -> all checks passed.
- `python scripts/along_exec.py sanitize` -> 1739 files scanned, no banned characters.
