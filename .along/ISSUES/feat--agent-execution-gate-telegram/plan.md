# Plan: Telegram gateway MVP - buttons for escalations and questions, `/task "<title>"`, `/answer`

Execution Mode: Role-Based (daemon, Telegram client, escalation helpers, one new module, tests and docs)
Order: 23b (after 23 feat--acp-runtime-bridge and 23a feat--agent-interactive-stdin-bridge, before 24 and the epic 25)
Depends on: feat--acp-runtime-bridge (23, Step 5: the file escalation channel in `scripts/alongkit/hooks/escalation.py` - `write_escalation_request`, `await_escalation_decision`, `withdraw_escalation`, `FileEscalationHandler`, env keys `ALONG_ESCALATION_DIR` / `ALONG_ESCALATION_TIMEOUT` / `ALONG_DAEMON_RUN_ID` in `BaseRunner.ENV_ALLOW`; this plan only adds the daemon side and two helpers), feat--agent-interactive-stdin-bridge (23a: `--auto-approve-plan` on `along orchestrate`, the brief's question contract), task--orchestration-runner-reliability-followup (22, soft: one run id, resume from the run's checkpoint), debt--test-temp-dir-leak (10: `hermetic.make_repo_fixture(test=self)`).
Touches: `scripts/alongkit/gateway_actions.py` (new), `scripts/alongkit/daemon.py`, `scripts/alongkit/telegram.py`, `scripts/alongkit/hooks/escalation.py` (two helpers only), `tests/test_telegram_gateway.py` (new), `docs/topic--vps-service-and-access.md`, `docs/topic--agent-run-protocol.md`, `.along/ISSUES/feat--agent-execution-gate-telegram.md` (note only)

## Why this replaces the 2026-12-09 plan (revision 2)

The earlier plan (approved 2026-12-09) is stale against the code and the settled decisions of 2026-12-18:
it reads `~/.along/config.json` / `service.yaml` for `room_bindings`, includes the Mini App, inline search,
paginated `/issues`, room and forum-topic routing and multi-operator races, and builds the file escalation channel
that feat--acp-runtime-bridge Step 5 now lands. This plan keeps only the "MVP Scope (2026-10-17)" section of the
ticket plus REQ-5 of feat--agent-interactive-stdin-bridge. Everything else is out of scope (see "Out of scope").

## Problem & Root Cause (verified in code, 2026-12-18)

Already done (verified, not rebuilt here):
- Long polling with HTTP 409 / 429 handling: `RunnerDaemon.run` (`daemon.py` 2342-2465), `TelegramClient.get_updates`
  (`telegram.py` 365-420). The 409 acceptance criterion is ticked in the ticket.
- One in-place Live Status Card per run: `TelegramChatGateway.render_run_card` (`telegram.py` 544-615) and
  `send_or_update_run_card` (630-705, hash dedup, 1.5 s throttle, 429 back-off, redaction through `Redactor` and
  bot-token masking in `sanitize` 536-542); called from `_on_run_started_notification` (1778),
  `_on_run_events_notification` (1789) and `_on_run_finished_notification` (1799). `reply_markup` is already
  plumbed through `send_message_ex` (200) and `edit_message_text` (285).
- `/run <slug>`, `/task <slug>` (alias), `/pipeline`, `/stop`, `/resume`, `/status`, `/help`
  (`process_update` 2267-2340, `handle_task_command` 2046-2116), operator allowlist by numeric `user_id`
  (`is_sender_authorized` 869-910), stale-command guard (2293-2302).
- Resume of a paused run: `resume_run` (1922-1984) re-queues the record with `resume: True`.

Missing (the MVP gaps):
- G1 `callback_query` is never received or handled: `get_updates` asks only for `"allowed_updates": ["message"]`
  (375) and `urllib.parse.urlencode` (380) serializes the list as the Python repr `['message']`, not JSON;
  `process_update` returns at 2269-2271 when the update has no `message`. There is no `answerCallbackQuery` call.
- G2 Escalations never reach Telegram: the worker env has only `ALONG_DAEMON_RUN_ID` and `ALONG_DAEMON_RUNS_DIR`
  (`_dispatch_queued_runs` 1601-1604), no `ALONG_ESCALATION_DIR`, so hooks in daemon runs have no file channel and
  deny (`hooks/escalation.route_escalation` 317 without a handler). Nothing in the daemon reads escalation requests
  or writes decisions.
- G3 Questions cannot be answered from Telegram: `handle_resume_command` (2175-2187) never passes `answer`;
  only the dashboard does (`dashboard/api/runs_api.py` 174), and `resume_run` 1954-1957 answers every open question
  with the same text. The card shows only `Resume: /resume <run_id>` (`telegram.py` 612-613).
- G4 `/task "<title>"` does not create an issue: `/task` is the same handler as `/run` and rejects anything that is
  not `^[a-zA-Z0-9_-]+$` (`_SAFE_SLUG_RE` 86, check at 2054).
- G5 A run started from Telegram stops at the architect's plan unless the host env has
  `ALONG_ARCHITECT_SELF_APPROVAL=1` (`orchestrator.py` 452-460); `_build_worker_command` (1468-1496) has no way to
  pass 23a's `--auto-approve-plan`.

Line numbers are today's; Orders 19, 22 and 23 edit `daemon.py` first (23 Step 2 `_fold_events`, Step 9 listener),
so locate code by function name.

## Design / Decisions

1. **Transport stays as is**: one long-polling receiver per bot token (ticket section 7). `allowed_updates` becomes
   the JSON text `["message", "callback_query"]`.
2. **No new channel**: escalations use 23's files in `ALONG_ESCALATION_DIR=<repo>/.along/.daemon/escalations/<run_id>`
   (`<req_id>.request.json`, `<req_id>.decision.json`, `<req_id>.withdrawn.json`, record schema 1 of 23 Design 3).
   The daemon sets the env var for every worker and is the only writer of decision files. Two helpers join 23's API
   in `hooks/escalation.py`: `write_escalation_decision` (exclusive, atomic) and `list_escalations` (state per
   request). The run never polls Telegram; the hook never sees the bot token (the worker env is built from
   `os.environ` of the daemon, and `BaseRunner.ENV_ALLOW` does not pass `TELEGRAM_BOT_TOKEN`).
3. **Questions are answered in the question files** (`handoff.answer_question`), never through stdin. Option buttons
   for questions with options, `/answer <run_id> [<qid>] <text>` for free text. When the last open question of a
   paused run is answered, the daemon calls `resume_run(run_id)` without `answer`.
4. **Card = run record + events + interactions**: `render_run_card(run_record, events, *, interactions)` where
   `interactions` is computed from files (pending tool escalations, open questions). Every card update goes through
   one daemon method that attaches the current keyboard, so an event update never strips the buttons.
5. **Callback data** is short and validated: `ea:<req_id>` (approve), `er:<req_id>` (reject),
   `qa:<run_id>:<qid>:<option index>`; at most 64 UTF-8 bytes (Telegram limit); parts match
   `^[A-Za-z0-9._-]{1,64}$`.
6. **`/task "<title>"` creates a non-stub issue** (`source: telegram-remote`, `status: in-progress`) and queues a run.
   The file content travels in the run record (`seed_issue`) and is written into the run's working directory at
   dispatch (worktree or repo root), so the main checkout of a worktree daemon stays clean. `/task <slug>` (one
   unquoted token naming an existing issue) keeps today's behavior.
7. **Plan approval from Telegram is not in the MVP**: `/run` and `/task` accept `--auto-approve-plan` (23a flag,
   passed to the worker); without it the card shows the existing reason (`along plan approve <slug>` on the host).

## Steps

### Step 1: Telegram client - JSON `allowed_updates`, `answerCallbackQuery`, card interactions (G1, G3)
**Files**: `scripts/alongkit/telegram.py`, `tests/test_telegram_gateway.py` (new)

- Module constant `ALLOWED_UPDATES: Tuple[str, ...] = ("message", "callback_query")`; add to `__all__` (708).
- `TelegramClient.get_updates` (365): `"allowed_updates": json.dumps(list(ALLOWED_UPDATES))`.
- New module function after `edit_message_text` (285-353):
  `def answer_callback_query(bot_token: str, callback_query_id: str, text: Optional[str] = None, *,
  show_alert: bool = False, base_url: str = API_BASE, timeout: float = 10.0) -> Tuple[bool, str]`: POST JSON
  `{"callback_query_id": id, "text": text[:200] (only when text), "show_alert": show_alert}` to
  `<base>/bot<token>/answerCallbackQuery` with the same headers and error mapping as `edit_message_text`, except
  that it never raises: 401/404 -> `(False, "HTTP <code>")`, 429 -> `(False, "rate limited")`, network errors ->
  `(False, "Network error: ...")`. Detail strings never contain the token.
- `TelegramClient.answer_callback_query(self, callback_query_id: str, text: Optional[str] = None,
  show_alert: bool = False) -> bool`: calls the module function with `self.raw_base_url`, returns the bool.
- `render_run_card(self, run_record, events=None, *, interactions: Optional[Mapping[str, Any]] = None)` (544):
  after the stages block and before `Latest:`:
  - history from `run_record.get("escalations")` (list of dicts `req_id, op_type, tool_name, outcome, by, at`):
    header `Escalations:`, one line each: `  [OK] <op_type> (<tool_name>) approved by <by> at <HH:MM> UTC`,
    `  [NO] ... rejected by <by> at <HH:MM> UTC`, `  [TIME] ... timed out (denied)`, `  [--] ... withdrawn`.
  - `interactions["escalations"]` (pending requests): header `Waiting for approval:`, one line each
    `  [!] <op_type>: <redacted_command or redacted_detail, cut to 200 chars> (expires <HH:MM:SS> UTC)`.
  - `interactions["questions"]` (open questions): header `Questions:`, per question `  <id>: <question>` and
    options `    <n>) <option>` (` *` after the recommended one), then once
    `Answer: tap an option or send /answer <run_id> <qid> <text>`.
  - The existing `Resume: /resume <run_id>` line (612-613) is printed only when there are no open questions.
  - Everything still goes through `self.sanitize` (redaction + token masking).
- `OperationalChatGateway.send_or_update_run_card` (487) and `TelegramChatGateway.send_or_update_run_card` (630):
  new keyword `interactions: Optional[Mapping[str, Any]] = None`, passed to `render_run_card`.
- Do not write the words `sendMessage` or `api.telegram.org` outside `telegram.py`
  (`tests/test_telegram.py` 128-148 enforces it).
- Tests (`tests/test_telegram_gateway.py`, class `TestTelegramClientCallbacks`; `_MockHttpResp` pattern of
  `tests/test_telegram.py` 151-163, `patch("urllib.request.urlopen")`):
  - `test_get_updates_sends_json_allowed_updates`: capture the `Request`; `urllib.parse.parse_qs` of its query ->
    `json.loads(qs["allowed_updates"][0]) == ["message", "callback_query"]`.
  - `test_answer_callback_query_posts_json_and_never_raises`: ok response -> True and body has
    `callback_query_id`, `show_alert`; `HTTPError` 400, 401, 429 and `URLError` -> False, no exception, detail
    without the token.
  - `test_card_renders_interactions_and_history`: record with one history entry (`approved`, by `@op`), one pending
    escalation whose `redacted_command` contains `123456:ABCDEF_fake_bot_token_value` (the client token) and one
    question with options -> text contains `Waiting for approval:`, `Questions:`, `/answer`, `[OK]`, not the
    token, and no `Resume:` line.

### Step 2: Escalation helpers for the daemon side (G2)
**Files**: `scripts/alongkit/hooks/escalation.py`, `tests/test_telegram_gateway.py`

Precondition: `git grep -n "def write_escalation_request\|def await_escalation_decision" scripts/alongkit/hooks/escalation.py`
shows both (23 Step 5 landed). If not, stop and report: this ticket starts after 23.

Add next to 23's helpers (same module, same record schema):
- `ESCALATION_DECISIONS: Tuple[str, ...] = ("approve", "reject")`.
- `def write_escalation_decision(directory: str, req_id: str, decision: str, *, user_id: str,
  username: Optional[str] = None, option_id: Optional[str] = None) -> Tuple[bool, Dict[str, Any]]`:
  - `req_id` must match `^[A-Za-z0-9._-]{1,64}$` and `decision in ESCALATION_DECISIONS`, else `ValueError`.
  - record `{"schema": 1, "req_id", "decision", "option_id", "user_id", "username", "decided_at": <UTC ISO>}`.
  - write it to `<directory>/<req_id>.decision.json.<pid>.tmp` with `textio.write_text`, then
    `os.link(tmp, final)`; `FileExistsError` -> read and return `(False, existing_record)`; always remove the tmp
    file. Success -> `(True, record)`. (Exclusive and atomic: 23's poller never reads a half-written file.)
- `def list_escalations(directory: str, now: Optional[datetime] = None) -> List[Dict[str, Any]]`: for every
  `*.request.json` (sorted by file name) return the request dict plus `"state"`:
  `approved` / `rejected` (decision file, plus `"decision_record"`), `withdrawn` (withdrawn file), `expired`
  (`expires_at` parsed and earlier than `now`), else `pending`. Unreadable files are skipped. Missing directory ->
  `[]`.
- Tests (class `TestEscalationDecisionFiles`, temp dir from `hermetic.temp_dir(self, "esc")`; request files written
  as JSON with the 23 Design 3 fields, `kind: "tool"`, `source: "hook"`):
  - `test_write_decision_is_exclusive`: first call `(True, rec)`, second `(False, rec_of_first)`, no `*.tmp` left.
  - `test_list_escalations_states`: four requests -> `pending`, `approved`, `withdrawn`, `expired`.
  - `test_decision_readable_by_hook_poller`: `await_escalation_decision(dir, req_id, timeout=1.0)` (23) returns a
    record with `decision == "approve"` after `write_escalation_decision`.
  - `test_bad_req_id_rejected`: `"../x"` -> `ValueError`.

### Step 3: Callback codec, keyboard, `/task` parsing and issue rendering (G1, G3, G4)
**Files**: `scripts/alongkit/gateway_actions.py` (new), `tests/test_telegram_gateway.py`

New stdlib module (`__main__` guard like `daemon.py` 19-24 with `Run: along daemon --help`), no network code:
- Constants: `CALLBACK_MAX_BYTES = 64`, `ACTION_ESC_APPROVE = "ea"`, `ACTION_ESC_REJECT = "er"`,
  `ACTION_QUESTION = "qa"`, `MAX_OPTION_BUTTONS = 8`, `TASK_TYPES = ("feat", "bug", "debt", "task")`,
  `TASK_PRIORITIES = ("high", "medium", "low")`, `TASK_USAGE = 'Usage: /task "<title>" [--type feat|bug|debt|task]
  [--priority high|medium|low] [--auto-approve-plan]   or   /task <slug>'`.
- `def encode_callback(action: str, *parts: str) -> str`: every part matches `^[A-Za-z0-9._-]{1,64}$`, result
  `":".join((action,) + parts)` and `len(result.encode("utf-8")) <= 64`, else `ValueError`.
- `def decode_callback(data: str) -> Optional[Tuple[str, Tuple[str, ...]]]`: split on `:`; action known and
  arity `ea`/`er` = 1, `qa` = 3; every part valid; `qa` index part is digits; else `None`.
- `def build_interaction_keyboard(run_id: str, interactions: Mapping[str, Any]) -> Optional[Dict[str, Any]]`:
  rows: per pending escalation `[{"text": "Approve", "callback_data": ea}, {"text": "Reject", "callback_data": er}]`;
  per open question with options, one row per option (first `MAX_OPTION_BUTTONS`):
  `{"text": f"{qid}: {label}", "callback_data": encode_callback("qa", run_id, qid, str(index))}` with the label cut
  to 40 chars and ` *` for the recommended option. A part that `encode_callback` rejects is skipped (logged by the
  caller through the returned `None` rows). No rows -> `None`; else `{"inline_keyboard": rows}`.
- `@dataclass(frozen=True) class TaskRequest`: `title: Optional[str]`, `slug: Optional[str]`, `itype: str`,
  `priority: str`, `auto_approve_plan: bool`.
- `def parse_task_args(arg: Optional[str]) -> TaskRequest`: replace U+201C, U+201D, U+201E, U+00AB, U+00BB with
  `"`; `shlex.split` (its `ValueError` -> `ValueError(TASK_USAGE)`); flags `--type <t>` (in `TASK_TYPES`, default
  `task`), `--priority <p>` (in `TASK_PRIORITIES`, default `medium`), `--auto-approve-plan`; any other `-`-token ->
  `ValueError(f"Unknown option '<tok>'. " + TASK_USAGE)`; a flag without a value -> `ValueError(TASK_USAGE)`.
  Positionals: exactly one, no `"` in the normalized text, matching `^[a-zA-Z0-9_-]+$` -> `slug=<it>, title=None`;
  otherwise `title=" ".join(positionals)` with whitespace collapsed and cut to 120 chars. No positional ->
  `ValueError(TASK_USAGE)`.
- `def derive_remote_slug(title: str, *, exists: Callable[[str], bool], today: str, token: str) -> str`:
  `s = entities.slugify(title, max_words=5)`; one word (not `untitled`) -> `f"{s}-task"`; if
  `not entities.is_valid_slug(s)` or `s == "untitled"` or `exists(s)` ->
  `f"remote-task-{today.replace('-', '')}-{token}"` (`token` = 4 lowercase hex from the caller).
- `def render_remote_issue(*, title: str, slug: str, itype: str, priority: str, requested_by: str, today: str,
  milestone: Optional[str], protocol_version: str) -> Tuple[str, str]`: returns
  `(f".along/ISSUES/{itype}--{slug}.md", content)`; content (front matter keys in this order): `protocol: along`,
  `protocol_version: "<v>"`, `slug`, `type`, `status: in-progress`, `priority`, `created`, `updated`,
  `agent: telegram-remote`, `source: telegram-remote`, `requested_by: "<id>"`, `tags: [telegram]`, `milestone`
  (only when set), `blocked_by: []`, `related: []`; body:

  ```markdown
  # <title>

  ## Problem
  Requested from Telegram by operator <requested_by> on <today>: <title>

  ## Requirements
  - REQ-1: The change MUST do what the title asks: <title>.

  ## Acceptance Criteria
  - [ ] <title>
  - [ ] Automated tests passing
  ```

  The title appears only in the body (no YAML quoting issue).
- Tests (class `TestGatewayActions`):
  - `test_callback_round_trip_and_limit`: encode/decode `ea` and `qa`; a 70-char id -> `ValueError`;
    `decode_callback("qa:x")`, `decode_callback("zz:a")`, `decode_callback("ea:../x")` -> `None`.
  - `test_keyboard_rows_and_byte_budget`: one escalation + one question with options `RS256`, `HS256`
    (recommended `RS256`) -> 3 rows, every `callback_data` <= 64 bytes, first option label ends with ` *`.
  - `test_parse_task_args`: `'"Add greeting helper" --type feat --priority high --auto-approve-plan'` -> title,
    `feat`, `high`, True; the same with U+201C / U+201D quotes (built with `chr(0x201C)`, `chr(0x201D)`) -> same
    title; `"fixture-sample-task"` -> slug ref; `"--bogus x"` and `""` -> `ValueError`.
  - `test_derive_remote_slug`: `"Add greeting helper"` -> `add-greeting-helper`; a Cyrillic title (built with
    `chr`) -> `remote-task-20261218-a1b2`; `exists` True -> the fallback; `"Refactor"` -> `refactor-task`.
  - `test_rendered_issue_is_not_a_stub`: `entities.is_issue_stub(content)[0] is False`; `frontmatter.parse` gives
    `source == "telegram-remote"`, `status == "in-progress"`.

### Step 4: Daemon - escalation dir, interactions on every card, callbacks, `/answer`, `/task "<title>"` (G1-G5)
**Files**: `scripts/alongkit/daemon.py`, `tests/test_telegram_gateway.py`

Imports: `from . import gateway_actions`, `from .hooks import escalation`, `from .version import
CURRENT_PROTOCOL_VERSION`, `import hashlib`.

4.1 Paths and worker env
- `def get_run_escalation_dir(repo_root: str, run_id: str) -> str` next to `get_run_agent_path` (154):
  `os.path.join(get_daemon_dir(repo_root), "escalations", _validate_run_id(run_id))`.
- `_dispatch_queued_runs` (1553): after the worktree block (1587-1594) and before `_build_worker_command`:
  - seed issue: `seed = rec.get("seed_issue")`; when a mapping whose `path` matches
    `^\.along/ISSUES/[a-z]+--[a-z0-9-]+\.md$`: target `os.path.join(exec_cwd, *seed["path"].split("/"))`; if it does
    not exist, `os.makedirs` its parent and `textio.write_text(target, seed["content"], newline="\n",
    atomic=True)`. A path that does not match -> the run fails to start with reason `Invalid seed issue path`.
  - `esc_dir = get_run_escalation_dir(self.repo_root, rid)`; `os.makedirs(esc_dir, exist_ok=True)`; add
    `"ALONG_ESCALATION_DIR": esc_dir` to `extra_env` (1601-1604).
- `_build_worker_command` (1468) issue branch: after `--resume` handling append `--auto-approve-plan` when
  `rec.get("auto_approve_plan")`.
- `enqueue_run` (1243): new keywords `auto_approve_plan: bool = False`, `seed_issue: Optional[Mapping[str, str]] =
  None`; record (1336-1368) gains `"auto_approve_plan": bool(auto_approve_plan)`, `"seed_issue": dict(seed_issue)
  if seed_issue else None`, `"escalations": []`.
- New `def _run_context_root(self, rec: Mapping[str, Any]) -> str`: `rec["worktree_path"]` when it is an existing
  directory, else `self.repo_root`; `resume_run` 1955 uses it instead of its inline expression.

4.2 Interactions and one card path
- `_WorkerHandle` (955-968): add `interaction_fp: str = ""`.
- `def _collect_interactions(self, rec: Mapping[str, Any]) -> Dict[str, List[Dict[str, Any]]]`:
  `escalations` = items of `escalation.list_escalations(get_run_escalation_dir(...))` with `state == "pending"` and
  `kind == "tool"` (other kinds are ignored: ACP questions arrive as question files); `questions` =
  `handoff.list_questions(self._run_context_root(rec), slug, status="open")` when `rec["status"] == "needs-input"`
  and `rec.get("slug")`, each reduced to `id, question, options, recommended`.
- `def _sync_escalation_history(self, rec: Dict[str, Any]) -> bool`: for every non-pending item of
  `list_escalations` whose `req_id` is not yet in `rec["escalations"]`, append `{req_id, op_type, tool_name,
  outcome: "approved"|"rejected"|"timeout"|"withdrawn", by, at}` (`by` from the decision record: `@<username>` or
  `user <user_id>`; `expired` maps to `timeout`). Returns True when it appended.
- `def _send_card(self, rec: Dict[str, Any], *, events=None, force: bool = False) -> None`: no gateway or no
  `chat_id` -> return; `interactions = self._collect_interactions(rec)`; `changed = self._sync_escalation_history(rec)`;
  `markup = gateway_actions.build_interaction_keyboard(str(rec["run_id"]), interactions)`; call
  `self.chat_gateway.send_or_update_run_card(rec, events=events, force=force or changed, reply_markup=markup,
  interactions=interactions)`; save the record when `telegram_message_id` or the history changed. (The
  fingerprint check that decides when to call it without new events is in `_poll_worker_events_locked`, below.)
- Replace the three gateway calls in `_on_run_started_notification` (1782), `_on_run_events_notification` (1795)
  and `_on_run_finished_notification` (1803) with `self._send_card(rec, events=..., force=...)` (same `force`
  values as today).
- `_poll_worker_events_locked` (1749): at the top, `rec = load_run_record(self.repo_root, rid)`; when it has a
  `chat_id`, compute `fp = hashlib.sha256(json.dumps(self._collect_interactions(rec), sort_keys=True,
  default=str).encode("utf-8")).hexdigest()`; when `fp != handle.interaction_fp`, set `handle.interaction_fp = fp`
  and call `self._send_card(rec, force=True)`. Then continue with the existing event reading (1755-1776). This shows a new escalation within one supervisor tick (0.25 s,
  `_supervisor_loop` 1993) even when no event arrives.

4.3 Callbacks
- `process_update` (2267): before the `message` check, `cq = update.get("callback_query")`; when a dict, call
  `self.handle_callback_query(cq)` and return.
- `def handle_callback_query(self, cq: Mapping[str, Any]) -> None`:
  - `cq_id`, `user_id = cq["from"]["id"]`, `username = cq["from"].get("username")`,
    `chat_id = cq["message"]["chat"]["id"]` (missing keys -> treat as None).
  - not `is_sender_authorized(self.allowed_chats, chat_id, user_id, operators=self.operators)` -> log WARNING
    `Unauthorized callback rejected from chat_id=..., user_id=...` and answer
    `("Access denied: unauthorized sender ID.", alert=True)`.
  - `gateway_actions.decode_callback(data)` is None -> answer `("Unknown or expired button.", alert=True)`.
  - `ea` / `er` -> `self._decide_escalation(req_id, approve=..., user_id=..., username=...)`;
    `qa` -> `self._answer_question_option(run_id, qid, int(index), user_id=..., username=...)`; both return
    `(text, alert)` passed to `self._answer_callback(cq_id, text, alert)`.
- `def _answer_callback(self, cq_id: str, text: str, alert: bool) -> None`: when `self.client` has
  `answer_callback_query`, call it; swallow `(OSError, ValueError, RuntimeError)` with a WARNING log.
- `def _decide_escalation(self, req_id, *, approve, user_id, username) -> Tuple[str, bool]`:
  - find the run: the first record of `self.list_runs(status="running")` whose escalation dir holds
    `<req_id>.request.json`; none -> `("Request not found or its run has finished.", True)`.
  - state from `list_escalations`: `approved` / `rejected` -> `(f"Decision already recorded by {by}.", True)`;
    `expired` -> `("Request expired; the action was denied.", True)`; `withdrawn` -> `("Request was withdrawn.",
    True)`.
  - `ok, record = escalation.write_escalation_decision(dir, req_id, "approve" if approve else "reject",
    user_id=str(user_id), username=username)`; not ok -> already-recorded reply as above.
  - log INFO `Escalation <req_id> <approved|rejected> by <by> (run <run_id>)`; `self._send_card(rec, force=True)`
    (history appended there); return `("Approved." if approve else "Rejected.", False)`.
- `def _answer_question_option(self, run_id, qid, index, *, user_id, username) -> Tuple[str, bool]`: record
  missing -> `("Run not found.", True)`; status not `needs-input` -> `(f"Run {run_id} is {status}; nothing to
  answer.", True)`; question missing -> `("Question not found.", True)`; already answered ->
  `(f"Already answered by {answered_by}.", True)`; index outside `1..len(options)` -> `("Unknown option.", True)`;
  else `(self._apply_question_answer(rec, qid, options[index - 1], by=label), False)` with
  `label = f"telegram:@{username}"` or `f"telegram:{user_id}"`.
- `def _apply_question_answer(self, rec, qid, answer, *, by) -> str`:
  `handoff.answer_question(self._run_context_root(rec), slug, qid, answer, answered_by=by)`; remaining open
  questions -> `self._send_card(rec, force=True)` and return `f"Answer recorded; {n} question(s) left."`; none ->
  `self.resume_run(run_id, dispatch_now=True)` and return `f"Answer recorded; run {run_id} resumed."`;
  `RunNotFoundError` / `RunConflictError` / `ValueError` from resume -> `f"Answer recorded; resume failed: {exc}"`.

4.4 Commands
- `/answer <run_id> [<qid>] <text>`: new `def handle_answer_command(self, chat_id, user_id, username, arg)`:
  fewer than two tokens -> usage `Usage: /answer <run_id> [<qid>] <text>`; second token matching `^q-\d+$` and a
  third token -> explicit qid; else the text is everything after the run id and the qid is the only open question
  (none -> `No open question for run <run_id>.`; several -> `Several open questions (<ids>): /answer <run_id> <qid>
  <text>`). Same record/status checks as 4.3, then `_apply_question_answer`; reply with its text.
- `/task` and `/run`: `handle_task_command(self, chat_id, slug, *, user_id=None, username=None)` (keyword-only
  additions keep existing callers and tests):
  - `/run <slug> [--auto-approve-plan]`: strip the flag, then today's path with
    `enqueue_run(..., auto_approve_plan=flag)`.
  - `/task`: `req = gateway_actions.parse_task_args(arg)` (`ValueError` -> reply its text).
    `req.slug` -> existing issue (`entities.find_issue_by_slug`) runs as `/run`; unknown ->
    `No issue '<slug>'. To create one, quote the title: /task "<title>"`.
    `req.title` -> only in pool mode (`self._legacy_inline_mode` False; else reply `Creating issues from Telegram
    needs the worker pool.`); `slug = derive_remote_slug(title, exists=<find_issue_by_slug or an active/queued
    record with that slug>, today=entities.today_iso(), token=uuid.uuid4().hex[:4])`; `rel, content =
    render_remote_issue(..., requested_by=str(user_id), milestone=entities.resolve_in_progress_milestone(self.repo_root),
    protocol_version=CURRENT_PROTOCOL_VERSION)`; `enqueue_run(kind="issue", slug=slug, chat_id=chat_id,
    requested_by=str(user_id), auto_approve_plan=req.auto_approve_plan, seed_issue={"path": rel, "content":
    content}, dispatch_now=True)`; reply `Created <itype>--<slug> and queued run <run_id>.` plus, when the run uses a
    worktree, ` The issue file lives on branch along/<slug>.`
- `process_update`: read `username = sender.get("username")`; route `task` / `run` with `user_id`, `username`;
  `answer` -> `handle_answer_command`; help text (2327-2337) gains
  `- /task "<title>"  : Create an issue and run it (--type, --priority, --auto-approve-plan)` and
  `- /answer <run_id> [<qid>] <text> : Answer a paused run's question`.

4.5 Tests (class `TestDaemonGateway` in `tests/test_telegram_gateway.py`; repo `hermetic.make_repo_fixture(
prefix="along-test-tg-gateway-", test=self)`; `hermetic.along_home(self)`; operators
`[{"name": "Op", "telegram_id": 67890}]`; a `RecordingClient(daemon.TelegramClient)` that records `send_message`
/ `edit_message_text` with `reply_markup` and `answer_callback_query`; run records saved with
`daemon.save_run_record`; request files written as in Step 2; `daemon.RunnerDaemon(..., log_to_stdout=False)`):
- `test_unauthorized_callback_gets_alert_and_no_decision` (user 11111).
- `test_approve_callback_writes_decision_and_history`: running record, pending request; callback `ea:<req_id>`
  from user 67890 `username=op` -> decision file `decision == "approve"`, `user_id == "67890"`; record
  `escalations[0]["outcome"] == "approved"`, `by == "@op"`; callback answer `Approved.`.
- `test_reject_callback_writes_reject`.
- `test_second_press_gets_already_recorded_alert`.
- `test_expired_request_is_not_decided`: `expires_at` in the past -> alert contains `expired`, no decision file.
- `test_question_option_answers_and_resumes`: `needs-input` record for `fixture-sample-task`, question with options
  `RS256`, `HS256`; `d.resume_run` patched; callback `qa:<rid>:q-1:2` -> `answer == "HS256"`,
  `answered_by == "telegram:@op"`, `resume_run` called once with `rid`.
- `test_answer_command_free_text_single_question` and `test_answer_command_requires_qid_when_several`.
- `test_event_update_keeps_buttons`: pending request; `d._on_run_events_notification(rec, [event])` -> the last
  recorded call has a `reply_markup` with an `ea:` button.
- `test_worker_env_has_escalation_dir`: `_spawn_worker_subprocess` patched to capture `extra_env` and return
  `subprocess.Popen([sys.executable, "-c", ""])`; `enqueue_run(kind="issue", slug="fixture-sample-task",
  dry_run=True)` -> `extra_env["ALONG_ESCALATION_DIR"] == daemon.get_run_escalation_dir(repo, rid)` and the dir
  exists.
- `test_task_title_creates_seed_issue_and_flag`: message `/task "Add greeting helper" --auto-approve-plan` from
  67890 (spawn patched as above, `dry_run=True` daemon) -> record `seed_issue.path ==
  ".along/ISSUES/task--add-greeting-helper.md"`, `auto_approve_plan` True, the file exists under the repo root,
  the worker command contains `--auto-approve-plan`, reply contains `Created task--add-greeting-helper`.
- `test_task_single_token_runs_existing_issue` (`/task fixture-sample-task` -> no `seed_issue`) and
  `test_task_unknown_single_token_replies_hint`.
- `test_get_updates_loop_routes_callback`: a client whose `get_updates` returns one `callback_query` update ->
  `process_update` reaches `handle_callback_query` (patched) once.

### Step 5: Docs and ticket note
**Files**: `docs/topic--vps-service-and-access.md`, `docs/topic--agent-run-protocol.md`,
`.along/ISSUES/feat--agent-execution-gate-telegram.md`

- `topic--vps-service-and-access.md` section 4 (81-86): new subsection "Telegram control (MVP)": commands
  (`/run <slug> [--auto-approve-plan]`, `/task "<title>" [--type] [--priority] [--auto-approve-plan]`, `/answer`,
  `/resume`, `/stop`, `/status`), Approve / Reject buttons, the escalation files and `ALONG_ESCALATION_TIMEOUT`
  (default 120 s, fail closed), question buttons, the worktree note for `/task`, that plan approval from Telegram
  is not supported yet (use `--auto-approve-plan` or approve on the host), and the boundary: semi-autonomous control
  in Telegram, interactive development in the IDE.
- `topic--agent-run-protocol.md`: one paragraph on the decision file (`write_escalation_decision`: exclusive,
  atomic, written only by the daemon) and the `escalations` history in the run record.
- Run `along kb-sync`.
- Ticket: tick only acceptance criteria whose tests pass (see Definition of done); the re-scope note is already in
  the ticket.

## Out of scope (proposed follow-up `feat--telegram-gateway-extended`, not created)
Telegram Mini App and dashboard tunnel, inline issue search (`@bot issue <query>`), paginated `/issues` cards,
multi-room and forum-topic routing (`room_bindings`, `message_thread_id`, ambiguity guard), operator roles,
multi-operator race attribution beyond the exclusive decision file, plan approval and "Approve Plan & Resume" from
Telegram, `--branch` / `--dry-run` / `--autonomy-limit` dispatch flags, a "View Trace" link. Their acceptance
criteria stay open in this ticket's list and move with the follow-up.

## Verification Plan / Commands (in order)
1. `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_telegram_gateway.py -q` -> pass.
2. `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_telegram.py tests/test_daemon.py tests/test_daemon_subprocess_pool.py tests/test_acp_escalation.py tests/test_autonomous_gate_profile.py -q` -> pass with no existing test edited.
3. `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_alongkit.py tests/test_cli_argparse.py -q` -> pass (helpers live in `alongkit/`, library guard).
4. `along lint scripts/alongkit/gateway_actions.py scripts/alongkit/daemon.py scripts/alongkit/telegram.py scripts/alongkit/hooks/escalation.py docs/topic--vps-service-and-access.md docs/topic--agent-run-protocol.md .along/ISSUES/feat--agent-execution-gate-telegram.md` -> clean.
5. `along sanitize` -> clean; `python scripts/along_kb_sync.py --check` -> exit 0.
6. Operator smoke (host with a test bot, optional before the epic run): `/task "Add greeting helper" --auto-approve-plan`
   creates the issue and a card; an escalation (e.g. `git tag`) shows Approve / Reject; a question shows option
   buttons and `/answer` works. The full acceptance is epic Step 5.6-5.7.

## Requirement -> Step map
| Requirement (ticket MVP scope + 23a REQ-5) | Steps |
| --- | --- |
| One chat, one allowlisted operator `user_id` | existing `is_sender_authorized`; callbacks checked in Step 4.3 |
| `/run <slug>`, `/task "<title>"`, `/status` | `/status` exists; Steps 3, 4.4 |
| One in-place status card per run from run records and events | existing card; Step 1 (interactions), Step 4.2 |
| Approve / Reject for the escalation list of feat--autonomous-gate-profile | Steps 2, 4.1-4.3 |
| Answer open question files (option buttons or text), never stdin | Steps 3, 4.3, 4.4 |
| Fail-safe timeout with default deny; redaction of everything shown | 23 hook timeout; Step 2 `expired`; Step 1 `sanitize` |
| 23a REQ-5 questions as Telegram cards, answers update the file and resume | Steps 4.2-4.4 |

## Definition of done
- [ ] AC "Bidirectional task initiation via `/run <slug>` and `/task <title>`": `test_task_title_creates_seed_issue_and_flag`, `test_task_single_token_runs_existing_issue`.
- [ ] AC "Tasks dispatched via Telegram bind to or create `.along/ISSUES/` records": same tests plus `test_rendered_issue_is_not_a_stub`.
- [ ] AC "Live Status Card updates in place without chat spam": existing tests in `tests/test_telegram.py` plus `test_event_update_keeps_buttons`.
- [ ] AC "Blocking permission hook halts tool execution until an authorized inline callback": Steps 2 and 4 tests plus 23's `test_hook_uses_file_handler_when_dir_set`.
- [ ] AC "Configurable timeout aborts stalled runs safely": `test_expired_request_is_not_decided` plus 23's `test_timeout_rejects_once`.
- [ ] AC "Outbound notifications and status cards sent directly via Bot API calls": unchanged code, covered by `tests/test_telegram.py`.
- [ ] AC "Clear operational boundary": Step 5 docs.
- [ ] Deferred ACs (room routing, unmapped chats, inline search and `/issues`, Mini App, multi-operator races) stay unticked and are listed under "Out of scope".
- [ ] Commands 1-5 pass.

## Risks & Edge Cases
- Worktree daemons: the `/task` issue file exists only on the run's branch; approving its plan on the host needs
  `along -C <worktree> plan approve <slug>`; the MVP path is `--auto-approve-plan` (documented).
- Card edits are throttled (1.5 s); an escalation forces an update (`force=True`), so buttons appear within one
  supervisor tick plus one Bot API call.
- A tap after the hook timed out: the request is `expired`, no decision is written, the operator gets an alert.
- Two taps at the same moment (one operator, two devices): `os.link` makes the first decision win; the second gets
  "already recorded". Full multi-operator attribution is deferred.
- Non-ASCII titles: kept as written in the issue body; the slug falls back to `remote-task-<date>-<hex>`.
- `os.link` needs a filesystem with hard links (NTFS, ext4, overlayfs in Docker volumes); `.along/.daemon/` is
  always local.
- Callback data of an old card after a daemon restart: handlers read state from files, so they still work or
  answer with an alert.

## Decisions taken
- Re-plan to the ticket's MVP scope; the deferred parts go to a proposed follow-up `feat--telegram-gateway-extended`
  (not created). (operator brief 2026-12-18)
- 23a REQ-5 (questions in Telegram) is implemented here. (operator brief 2026-12-18)
- No file escalation channel here: 23 Step 5 owns it; this plan adds only `write_escalation_decision` and
  `list_escalations`. (operator brief 2026-12-18)
- Free-text answers use `/answer <run_id> [<qid>] <text>`, not reply-to-message capture. (default, operator may override)
- `/task` issues are created with `status: in-progress`, type `task`, priority `medium` by default. (default, operator may override)
- `/task <single-token>` keeps running an existing issue; a quoted or multi-word argument creates one. (default, operator may override)
- Plan approval from Telegram is not in the MVP; `--auto-approve-plan` on `/run` and `/task` is the remote path. (default, operator may override)
- Only `kind: "tool"` escalation requests get buttons; ACP questions are answered through their question files. (default, operator may override)
- No new config keys: the bot token, operators and chat ids stay where `service_config.load_service_config` reads
  them (host `config.yaml` `service:` after Orders 7-8); the timeout is the env var `ALONG_ESCALATION_TIMEOUT`
  (host `.env`, as in epic Step 5.3). (default, operator may override)

## Do not
- Do not build the escalation request writer, the hook poller or `FileEscalationHandler` (23 owns them); do not
  change their record schema.
- Do not implement anything listed under "Out of scope"; do not add `room_bindings` or read `config.json` /
  `service.yaml`.
- Do not pass `TELEGRAM_BOT_TOKEN` or any Telegram setting to workers or hooks; runs never call Telegram.
- Do not write `sendMessage` or `api.telegram.org` outside `scripts/alongkit/telegram.py`.
- Do not answer questions through process stdin; do not change `resume_run(answer=...)` semantics used by the
  dashboard.
- Do not edit existing tests to make them pass; tests never touch the real `~/.along`, this repo's `.along/` or the
  network.
- Do not hand-edit projections; do not edit other tickets' files.
