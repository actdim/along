# Plan: Telegram live card approval callback and timeout

Status: draft, awaiting operator approval (`along plan approve` after an explicit yes).
Issue: `feat--telegram-approval-callback-and-timeout` (milestone v5.0.0, priority high).

## 1. Current state (verified in code, 2026-12-19)
- `scripts/alongkit/telegram.py`:
  - `send_message_ex()` and `edit_message_text()` already accept `reply_markup` (lines ~203-311). So a keyboard can be sent and edited.
  - `TelegramClient.get_updates()` (line ~363) sets `allowed_updates: ["message"]`. Callback queries are never delivered, even if a keyboard is sent.
  - `TelegramChatGateway.send_or_update_run_card()` (line ~628) takes `reply_markup` and folds it into the payload hash, so it already supports updating a card with buttons.
  - No production caller passes `reply_markup` with approve or deny buttons. The only `get_updates` caller is `daemon.py:2395`, which filters for `message` updates only (`process_update`, daemon.py:2267).
  - No `answerCallbackQuery` call exists.
- Gate integration point: `scripts/alongkit/hooks/escalation.py`.
  - `set_escalation_handler(handler)` registers a callable `(event, op_type, detail, repo_root) -> GateResult`.
  - `route_escalation()` already handles three cases: a `TimeoutError` raised by the handler becomes a deny with outcome `timeout`; any other error becomes a deny with outcome `error`; no handler becomes a deny with outcome `unhandled`.
  - Nothing in `scripts/` registers a handler in production. Only `tests/test_autonomous_gate_profile.py` does.
- Consequence: the timeout and deny plumbing exists. What is missing is the Telegram handler, the callback routing, and its registration in the daemon.

## 2. Design
- Pending decision record, stored in the run/session state (not in memory), keys: `decision_id` (random, 12 hex chars), `op_type`, `detail`, `run_id`, `chat_id`, `card_message_id`, `expires_at`, `status` (pending, approved, denied, timeout, stale).
- Card: the existing live card plus an inline keyboard with two buttons. Callback data is `ap:<decision_id>:y` or `ap:<decision_id>:n`. Telegram limits callback data to 64 bytes; the id keeps it well below.
- Callback handling runs in the daemon's existing poll loop. `allowed_updates` becomes `["message", "callback_query"]`. The handler verifies: chat id is allowed, sender is allowed (same filter as `process_update`), decision is `pending`, and `expires_at` has not passed. On success it sets the status, calls `answerCallbackQuery` with a short notice, and edits the card to the outcome.
- Gate side: the registered handler creates the pending record and waits on its status. It polls the state file every 0.5 s up to `expires_at`. It returns allow or deny. On timeout it raises `TimeoutError`, which `route_escalation()` already converts to a deny with outcome `timeout`.
- Wait bound: the hook timeout (`hooks` config, currently 30 s for shell hooks) must be larger than the approval timeout. Default approval timeout: 120 s, configurable under `service.telegram.approval_timeout_seconds`. Validate at config load that it is below the hook timeout.
- Fail-closed: no callback, unauthorized sender, expired record, or any exception means deny.

## 3. Steps
1. Read the paths in section 1 again and confirm line numbers; the daemon's `process_update` signature.
2. Add `ApprovalStore` (new module `scripts/alongkit/telegram_approval.py`): create, get, transition (compare-and-set on `status`), expire. Storage under the run record directory used by `telegram_message_id`.
3. Extend `TelegramClient.get_updates()` to accept `allowed_updates` and return callback queries. Add `answer_callback_query()` and `TelegramClient` wrappers. Keep the existing `message` behaviour unchanged.
4. Extend `send_or_update_run_card()` callers: build the keyboard in a helper `approval_markup(decision_id)`. Only the approval path passes it.
5. Daemon: in the poll loop, dispatch `callback_query` updates to `ApprovalStore`. Persist the offset as today (`_save_offset`). Add a test that a callback before the offset save is not replayed.
6. Register the handler: in the daemon start-up (or in the hook entry point when a daemon is running), call `set_escalation_handler(telegram_approval_handler)`. If no daemon or no bot token is configured, do not register; the existing deterministic deny stays in force.
7. Tests (hermetic, fake Bot API object, fake clock):
   - approve: status approved, card edited, `answerCallbackQuery` called once.
   - deny: status denied, handler returns deny.
   - stale: callback for an expired or already decided id is answered, nothing changes.
   - duplicate press: second press is a no-op.
   - unauthorized sender or chat: ignored, nothing changes.
   - timeout: no press, `TimeoutError` raised, deny with outcome `timeout`, card edited to the timeout text.
   - no daemon or no token: escalation denies with `unhandled`.
8. Docs: `docs/topic--agent-run-protocol.md` (Telegram section) and `docs/topic--runtime-hooks-and-gates.md` (approval flow, timeout, fail-closed). Run `along kb sync --check`.
9. `along sanitize` on changed files; quiet test run `python .along/scripts/test.py`.

## 4. Security notes
- Only allowed chat and sender ids may approve. Reuse the existing allow-list check, do not add a second one.
- Never log callback payloads with the bot token. The token stays in the host secret store (`~/.along/.env`).
- Destructive actions (push to default branch, deploy, publish, dangerous deletion) are the only ones routed through escalation; the plan must not widen that list.

## 5. Risks
- The poll loop is single-threaded. A slow approval wait inside the daemon would block polling, so the daemon must never wait on a decision; it only writes the callback result. The gate side waits, and it must read the decision from shared state. Open point: the gate runs in a hook process, and whether that process can reach the daemon's state file on every adapter must be confirmed in step 1 before step 2.
- Telegram rate limits on `editMessageText`: the existing rate-limit handling in `TelegramChatGateway` must cover the approval card.

## 6. Done when
All tests in step 7 pass, the callback path is covered end to end with the fake API, docs updated, and an operator sees the buttons in a real chat (manual check, reported as not done if not performed).
