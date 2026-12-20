#!/usr/bin/env python3
"""
tests/test_telegram_gateway.py - Tests for Telegram gateway MVP (callbacks, escalations, /task, /answer).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
import subprocess
import sys
import unittest
import urllib.error
import urllib.parse
from unittest.mock import patch

import hermetic  # noqa: F401 - enforces ALONG_TEST_RUNNER and sets sys.path
from alongkit import daemon, entities, frontmatter, gateway_actions, handoff, session, telegram
from alongkit.hooks import escalation
from alongkit.version import CURRENT_PROTOCOL_VERSION


class _GatewayMockHttpResp:
    def __init__(self, payload: dict, status: int = 200) -> None:
        self._raw = json.dumps(payload).encode("utf-8")
        self.status = status

    def read(self) -> bytes:
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class TestTelegramClientCallbacks(unittest.TestCase):
    def test_get_updates_sends_json_allowed_updates(self) -> None:
        captured = {}

        def _fake_urlopen(req, timeout=None):
            captured["url"] = req.full_url
            return _GatewayMockHttpResp({"ok": True, "result": []})

        client = telegram.TelegramClient("123456:ABCDEF_fake_bot_token_value", base_url="https://example.invalid")
        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            updates = client.get_updates(offset=10, timeout=5)
        self.assertEqual(updates, [])
        parsed = urllib.parse.urlparse(captured["url"])
        qs = urllib.parse.parse_qs(parsed.query)
        self.assertEqual(json.loads(qs["allowed_updates"][0]), ["message", "callback_query"])

    def test_answer_callback_query_posts_json_and_never_raises(self) -> None:
        token = "123456:ABCDEF_fake_bot_token_value"
        captured = {}

        def _fake_ok(req, timeout=None):
            captured["url"] = req.full_url
            captured["body"] = json.loads(req.data.decode("utf-8"))
            return _GatewayMockHttpResp({"ok": True, "result": True})

        with patch("urllib.request.urlopen", side_effect=_fake_ok):
            ok, detail = telegram.answer_callback_query(
                token,
                "cq-1",
                text="Approved.",
                show_alert=True,
                base_url="https://example.invalid",
            )
        self.assertTrue(ok)
        self.assertNotIn(token, detail)
        self.assertTrue(captured["url"].endswith("/answerCallbackQuery"))
        self.assertEqual(captured["body"]["callback_query_id"], "cq-1")
        self.assertTrue(captured["body"]["show_alert"])
        self.assertEqual(captured["body"]["text"], "Approved.")

        client = telegram.TelegramClient(token, base_url="https://example.invalid")
        for code in (400, 401, 429):
            err = urllib.error.HTTPError(
                url=f"https://example.invalid/bot{token}/answerCallbackQuery",
                code=code,
                msg="Error",
                hdrs={},
                fp=None,
            )
            with patch("urllib.request.urlopen", side_effect=err):
                ok_err, detail_err = telegram.answer_callback_query(
                    token,
                    "cq-err",
                    base_url="https://example.invalid",
                )
                self.assertFalse(ok_err)
                self.assertNotIn(token, detail_err)
                self.assertFalse(client.answer_callback_query("cq-err", text="nope"))

        with patch("urllib.request.urlopen", side_effect=urllib.error.URLError(f"boom {token}")):
            ok_net, detail_net = telegram.answer_callback_query(
                token,
                "cq-net",
                base_url="https://example.invalid",
            )
        self.assertFalse(ok_net)
        self.assertNotIn(token, detail_net)

    def test_card_renders_interactions_and_history(self) -> None:
        token = "123456:ABCDEF_fake_bot_token_value"
        client = telegram.TelegramClient(token, base_url="https://example.invalid")
        gw = telegram.TelegramChatGateway(client)
        rec = {
            "run_id": "run-esc-1",
            "kind": "issue",
            "target": "fixture-sample-task",
            "status": "needs-input",
            "escalations": [
                {
                    "req_id": "esc-0",
                    "op_type": "tag_or_release",
                    "tool_name": "bash",
                    "outcome": "approved",
                    "by": "@op",
                    "at": "2026-12-20T14:22:00Z",
                }
            ],
        }
        interactions = {
            "escalations": [
                {
                    "req_id": "esc-1",
                    "op_type": "deploy",
                    "redacted_command": f"deploy --token {token}",
                    "expires_at": "2026-12-20T14:25:30Z",
                }
            ],
            "questions": [
                {
                    "id": "q-1",
                    "question": "Which signing algorithm?",
                    "options": ["RS256", "HS256"],
                    "recommended": "RS256",
                }
            ],
        }
        text = gw.render_run_card(rec, interactions=interactions)
        self.assertIn("Waiting for approval:", text)
        self.assertIn("Questions:", text)
        self.assertIn("/answer run-esc-1 <qid> <text>", text)
        self.assertIn("[OK]", text)
        self.assertIn("14:22 UTC", text)
        self.assertIn("14:25:30 UTC", text)
        self.assertIn("RS256 *", text)
        self.assertNotIn(token, text)
        self.assertNotIn("Resume:", text)


def _tg_gw_write_request(
    directory: str,
    req_id: str,
    *,
    run_id: str = "run-1",
    op_type: str = "tag_or_release",
    tool_name: str = "bash",
    command: str = "git tag v1.0.0",
    expires_at: str | None = None,
) -> str:
    os.makedirs(directory, exist_ok=True)
    now = datetime.now(timezone.utc)
    exp = expires_at or (now + timedelta(seconds=120)).strftime("%Y-%m-%dT%H:%M:%SZ")
    payload = {
        "schema": 1,
        "req_id": req_id,
        "run_id": run_id,
        "issue_slug": "fixture-sample-task",
        "source": "hook",
        "kind": "tool",
        "op_type": op_type,
        "tool_name": tool_name,
        "redacted_detail": f"{op_type} operation",
        "redacted_command": command,
        "options": [
            {"optionId": "allow_once", "kind": "allow_once"},
            {"optionId": "reject_once", "kind": "reject_once"},
        ],
        "created_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "expires_at": exp,
    }
    path = os.path.join(directory, f"{req_id}.request.json")
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle)
    return path


class TestEscalationDecisionFiles(unittest.TestCase):
    def test_write_decision_is_exclusive(self) -> None:
        esc_dir = hermetic.temp_dir(self, "esc")
        _tg_gw_write_request(esc_dir, "esc-1")
        created1, rec1 = escalation.write_escalation_decision(
            esc_dir,
            "esc-1",
            "approve",
            user_id="67890",
            username="op",
        )
        created2, rec2 = escalation.write_escalation_decision(
            esc_dir,
            "esc-1",
            "reject",
            user_id="11111",
            username="other",
        )
        self.assertTrue(created1)
        self.assertFalse(created2)
        self.assertEqual(rec2, rec1)
        self.assertEqual(rec1["decision"], "approve")
        self.assertFalse(any(name.endswith(".tmp") for name in os.listdir(esc_dir)))

    def test_list_escalations_states(self) -> None:
        esc_dir = hermetic.temp_dir(self, "esc")
        now = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)
        future = "2026-12-20T12:05:00Z"
        past = "2026-12-20T11:55:00Z"

        _tg_gw_write_request(esc_dir, "esc-1-pending", expires_at=future)
        _tg_gw_write_request(esc_dir, "esc-2-approved", expires_at=future)
        escalation.write_escalation_decision(esc_dir, "esc-2-approved", "approve", user_id="67890", username="op")
        _tg_gw_write_request(esc_dir, "esc-3-withdrawn", expires_at=future)
        escalation.withdraw_escalation(esc_dir, "esc-3-withdrawn", reason="cancelled")
        _tg_gw_write_request(esc_dir, "esc-4-expired", expires_at=past)

        items = escalation.list_escalations(esc_dir, now=now)
        states = {item["req_id"]: item["state"] for item in items}
        self.assertEqual(states, {
            "esc-1-pending": "pending",
            "esc-2-approved": "approved",
            "esc-3-withdrawn": "withdrawn",
            "esc-4-expired": "expired",
        })
        approved_item = next(item for item in items if item["req_id"] == "esc-2-approved")
        self.assertEqual(approved_item["decision_record"]["username"], "op")
        self.assertEqual(escalation.list_escalations(os.path.join(esc_dir, "missing")), [])

    def test_decision_readable_by_hook_poller(self) -> None:
        esc_dir = hermetic.temp_dir(self, "esc")
        _tg_gw_write_request(esc_dir, "esc-poll")
        ok, _rec = escalation.write_escalation_decision(esc_dir, "esc-poll", "approve", user_id="67890", username="op")
        self.assertTrue(ok)
        got = escalation.await_escalation_decision(esc_dir, "esc-poll", timeout=1.0)
        self.assertIsNotNone(got)
        self.assertEqual(got["decision"], "approve")

    def test_bad_req_id_rejected(self) -> None:
        esc_dir = hermetic.temp_dir(self, "esc")
        with self.assertRaises(ValueError):
            escalation.write_escalation_decision(esc_dir, "../x", "approve", user_id="67890")


class TestGatewayActions(unittest.TestCase):
    def test_callback_round_trip_and_limit(self) -> None:
        ea = gateway_actions.encode_callback("ea", "esc-abc123")
        self.assertEqual(gateway_actions.decode_callback(ea), ("ea", ("esc-abc123",)))

        qa = gateway_actions.encode_callback("qa", "run-1234", "q-1", "2")
        self.assertEqual(gateway_actions.decode_callback(qa), ("qa", ("run-1234", "q-1", "2")))

        with self.assertRaises(ValueError):
            gateway_actions.encode_callback("ea", "a" * 70)

        self.assertIsNone(gateway_actions.decode_callback("qa:x"))
        self.assertIsNone(gateway_actions.decode_callback("zz:a"))
        self.assertIsNone(gateway_actions.decode_callback("ea:../x"))

    def test_keyboard_rows_and_byte_budget(self) -> None:
        interactions = {
            "escalations": [{"req_id": "esc-1", "op_type": "deploy"}],
            "questions": [
                {
                    "id": "q-1",
                    "question": "Signing algorithm?",
                    "options": ["RS256", "HS256"],
                    "recommended": "RS256",
                }
            ],
        }
        kb = gateway_actions.build_interaction_keyboard("run-42", interactions)
        self.assertIsNotNone(kb)
        rows = kb["inline_keyboard"]
        self.assertEqual(len(rows), 3)
        for row in rows:
            for btn in row:
                self.assertLessEqual(len(btn["callback_data"].encode("utf-8")), 64)
        self.assertTrue(rows[1][0]["text"].endswith(" *"))
        self.assertFalse(rows[2][0]["text"].endswith(" *"))

    def test_parse_task_args(self) -> None:
        req = gateway_actions.parse_task_args(
            '"Add greeting helper" --type feat --priority high --auto-approve-plan'
        )
        self.assertEqual(req.title, "Add greeting helper")
        self.assertIsNone(req.slug)
        self.assertEqual(req.itype, "feat")
        self.assertEqual(req.priority, "high")
        self.assertTrue(req.auto_approve_plan)

        smart_arg = (
            f"{chr(0x201C)}Add greeting helper{chr(0x201D)} "
            "--type feat --priority high --auto-approve-plan"
        )
        req_smart = gateway_actions.parse_task_args(smart_arg)
        self.assertEqual(req_smart, req)

        req_slug = gateway_actions.parse_task_args("fixture-sample-task")
        self.assertEqual(req_slug.slug, "fixture-sample-task")
        self.assertIsNone(req_slug.title)

        with self.assertRaises(ValueError):
            gateway_actions.parse_task_args("--bogus x")
        with self.assertRaises(ValueError):
            gateway_actions.parse_task_args("")

    def test_derive_remote_slug(self) -> None:
        self.assertEqual(
            gateway_actions.derive_remote_slug(
                "Add greeting helper",
                exists=lambda _s: False,
                today="2026-12-18",
                token="a1b2",
            ),
            "add-greeting-helper",
        )
        cyrillic_title = chr(0x041F) + chr(0x0440) + chr(0x0438) + chr(0x0432) + chr(0x0435) + chr(0x0442)
        self.assertEqual(
            gateway_actions.derive_remote_slug(
                cyrillic_title,
                exists=lambda _s: False,
                today="2026-12-18",
                token="a1b2",
            ),
            "remote-task-20261218-a1b2",
        )
        self.assertEqual(
            gateway_actions.derive_remote_slug(
                "Add greeting helper",
                exists=lambda _s: True,
                today="2026-12-18",
                token="a1b2",
            ),
            "remote-task-20261218-a1b2",
        )
        self.assertEqual(
            gateway_actions.derive_remote_slug(
                "Refactor",
                exists=lambda _s: False,
                today="2026-12-18",
                token="a1b2",
            ),
            "refactor-task",
        )

    def test_rendered_issue_is_not_a_stub(self) -> None:
        rel_path, content = gateway_actions.render_remote_issue(
            title="Add greeting helper",
            slug="add-greeting-helper",
            itype="task",
            priority="medium",
            requested_by="67890",
            today="2026-12-18",
            milestone=None,
            protocol_version=CURRENT_PROTOCOL_VERSION,
        )
        self.assertEqual(rel_path, ".along/ISSUES/task--add-greeting-helper.md")
        is_stub, reasons = entities.is_issue_stub(content)
        self.assertFalse(is_stub, reasons)
        fm, _body = frontmatter.parse(content)
        self.assertEqual(fm["source"], "telegram-remote")
        self.assertEqual(fm["status"], "in-progress")


class _GatewayRecordingClient(telegram.TelegramClient):
    def __init__(self, updates=None) -> None:
        super().__init__("123456:ABCDEF_fake_bot_token_value", base_url="https://example.invalid")
        self.sent = []
        self.edited = []
        self.answers = []
        self._updates = list(updates or [])
        self.on_idle = None

    def get_updates(self, offset=None, limit=100, timeout=20):
        if self._updates:
            batch = self._updates
            self._updates = []
            return batch
        if self.on_idle is not None:
            self.on_idle()
        return []

    def send_message(self, chat_id, text, reply_markup=None):
        mid = 100 + len(self.sent) + 1
        self.sent.append({"chat_id": chat_id, "text": text, "reply_markup": reply_markup, "message_id": mid})
        return mid

    def edit_message_text(self, chat_id, message_id, text, reply_markup=None):
        self.edited.append({
            "chat_id": chat_id,
            "message_id": message_id,
            "text": text,
            "reply_markup": reply_markup,
        })
        return True, "ok"

    def answer_callback_query(self, callback_query_id, text=None, show_alert=False):
        self.answers.append({
            "callback_query_id": callback_query_id,
            "text": text,
            "show_alert": show_alert,
        })
        return True


class TestDaemonGateway(unittest.TestCase):
    def setUp(self) -> None:
        hermetic.along_home(self)
        self.repo = hermetic.make_repo_fixture(prefix="along-test-tg-gateway-", test=self)

    def _make_daemon(self, client=None, *, dry_run: bool = False) -> daemon.RunnerDaemon:
        cli = client or _GatewayRecordingClient()
        d = daemon.RunnerDaemon(
            repo_root=self.repo,
            telegram_token="123456:ABCDEF_fake_bot_token_value",
            telegram_client=cli,
            operators=[{"name": "Op", "telegram_id": 67890}],
            dry_run=dry_run,
            log_to_stdout=False,
        )
        d._setup_signals = lambda: None
        return d

    def _save_record(self, run_id: str, *, status: str = "running", slug: str = "fixture-sample-task") -> dict:
        rec = {
            "schema": 1,
            "run_id": run_id,
            "kind": "issue",
            "target": slug,
            "slug": slug,
            "status": status,
            "chat_id": "67890",
            "telegram_message_id": None,
            "events_file": daemon.get_run_events_path(self.repo, run_id),
            "escalations": [],
        }
        daemon.save_run_record(self.repo, rec)
        return rec

    def _cb_update(self, data: str, *, user_id: int = 67890, username: str = "op", cq_id: str = "cq-1") -> dict:
        return {
            "id": cq_id,
            "from": {"id": user_id, "username": username},
            "message": {"chat": {"id": 67890}},
            "data": data,
        }

    def test_unauthorized_callback_gets_alert_and_no_decision(self) -> None:
        cli = _GatewayRecordingClient()
        d = self._make_daemon(cli)
        self._save_record("run-auth")
        esc_dir = daemon.get_run_escalation_dir(self.repo, "run-auth")
        _tg_gw_write_request(esc_dir, "esc-auth", run_id="run-auth")

        d.handle_callback_query(self._cb_update("ea:esc-auth", user_id=11111, username="intruder"))
        self.assertEqual(len(cli.answers), 1)
        self.assertTrue(cli.answers[0]["show_alert"])
        self.assertIn("Access denied", cli.answers[0]["text"])
        self.assertFalse(os.path.isfile(os.path.join(esc_dir, "esc-auth.decision.json")))

    def test_approve_callback_writes_decision_and_history(self) -> None:
        cli = _GatewayRecordingClient()
        d = self._make_daemon(cli)
        self._save_record("run-app")
        esc_dir = daemon.get_run_escalation_dir(self.repo, "run-app")
        _tg_gw_write_request(esc_dir, "esc-app", run_id="run-app")

        d.handle_callback_query(self._cb_update("ea:esc-app", user_id=67890, username="op"))
        dec_path = os.path.join(esc_dir, "esc-app.decision.json")
        self.assertTrue(os.path.isfile(dec_path))
        with open(dec_path, "r", encoding="utf-8") as handle:
            dec = json.load(handle)
        self.assertEqual(dec["decision"], "approve")
        self.assertEqual(dec["user_id"], "67890")
        loaded = daemon.load_run_record(self.repo, "run-app")
        self.assertEqual(loaded["escalations"][0]["outcome"], "approved")
        self.assertEqual(loaded["escalations"][0]["by"], "@op")
        self.assertEqual(cli.answers[-1]["text"], "Approved.")
        self.assertFalse(cli.answers[-1]["show_alert"])

    def test_reject_callback_writes_reject(self) -> None:
        cli = _GatewayRecordingClient()
        d = self._make_daemon(cli)
        self._save_record("run-rej")
        esc_dir = daemon.get_run_escalation_dir(self.repo, "run-rej")
        _tg_gw_write_request(esc_dir, "esc-rej", run_id="run-rej")

        d.handle_callback_query(self._cb_update("er:esc-rej", user_id=67890, username="op"))
        with open(os.path.join(esc_dir, "esc-rej.decision.json"), "r", encoding="utf-8") as handle:
            dec = json.load(handle)
        self.assertEqual(dec["decision"], "reject")
        self.assertEqual(cli.answers[-1]["text"], "Rejected.")

    def test_second_press_gets_already_recorded_alert(self) -> None:
        cli = _GatewayRecordingClient()
        d = self._make_daemon(cli)
        self._save_record("run-race")
        esc_dir = daemon.get_run_escalation_dir(self.repo, "run-race")
        _tg_gw_write_request(esc_dir, "esc-race", run_id="run-race")

        d.handle_callback_query(self._cb_update("ea:esc-race", cq_id="cq-1"))
        d.handle_callback_query(self._cb_update("er:esc-race", cq_id="cq-2"))
        self.assertTrue(cli.answers[-1]["show_alert"])
        self.assertIn("already recorded", cli.answers[-1]["text"])

    def test_expired_request_is_not_decided(self) -> None:
        cli = _GatewayRecordingClient()
        d = self._make_daemon(cli)
        self._save_record("run-exp")
        esc_dir = daemon.get_run_escalation_dir(self.repo, "run-exp")
        past = (datetime.now(timezone.utc) - timedelta(seconds=60)).strftime("%Y-%m-%dT%H:%M:%SZ")
        _tg_gw_write_request(esc_dir, "esc-exp", run_id="run-exp", expires_at=past)

        d.handle_callback_query(self._cb_update("ea:esc-exp"))
        self.assertTrue(cli.answers[-1]["show_alert"])
        self.assertIn("expired", cli.answers[-1]["text"].lower())
        self.assertFalse(os.path.isfile(os.path.join(esc_dir, "esc-exp.decision.json")))

    def test_question_option_answers_and_resumes(self) -> None:
        cli = _GatewayRecordingClient()
        d = self._make_daemon(cli)
        session.init_session(self.repo, "fixture-sample-task")
        handoff.create_question(
            self.repo,
            "fixture-sample-task",
            "Which algorithm?",
            options=["RS256", "HS256"],
            recommended="RS256",
            qid="q-1",
        )
        self._save_record("run-q", status="needs-input", slug="fixture-sample-task")

        with patch.object(d, "resume_run", return_value={"run_id": "run-q", "status": "queued"}) as mock_resume:
            d.handle_callback_query(self._cb_update("qa:run-q:q-1:2", user_id=67890, username="op"))
        q = handoff.load_question(self.repo, "fixture-sample-task", "q-1")
        self.assertEqual(q["answer"], "HS256")
        self.assertEqual(q["answered_by"], "telegram:@op")
        mock_resume.assert_called_once_with("run-q", dispatch_now=True)

    def test_answer_command_free_text_single_question(self) -> None:
        cli = _GatewayRecordingClient()
        d = self._make_daemon(cli)
        session.init_session(self.repo, "fixture-sample-task")
        handoff.create_question(self.repo, "fixture-sample-task", "Pick port?", qid="q-1")
        self._save_record("run-a1", status="needs-input", slug="fixture-sample-task")

        with patch.object(d, "resume_run", return_value={"run_id": "run-a1", "status": "queued"}) as mock_resume:
            d.handle_answer_command(67890, 67890, "op", "run-a1 use port 8080")
        q = handoff.load_question(self.repo, "fixture-sample-task", "q-1")
        self.assertEqual(q["answer"], "use port 8080")
        self.assertEqual(q["answered_by"], "telegram:@op")
        mock_resume.assert_called_once_with("run-a1", dispatch_now=True)

    def test_answer_command_requires_qid_when_several(self) -> None:
        cli = _GatewayRecordingClient()
        d = self._make_daemon(cli)
        session.init_session(self.repo, "fixture-sample-task")
        handoff.create_question(self.repo, "fixture-sample-task", "First?", qid="q-1")
        handoff.create_question(self.repo, "fixture-sample-task", "Second?", qid="q-2")
        self._save_record("run-a2", status="needs-input", slug="fixture-sample-task")

        d.handle_answer_command(67890, 67890, "op", "run-a2 hello world")
        self.assertIn("Several open questions", cli.sent[-1]["text"])
        self.assertEqual(handoff.load_question(self.repo, "fixture-sample-task", "q-1")["status"], "open")

        with patch.object(d, "resume_run", return_value={"run_id": "run-a2", "status": "queued"}) as mock_resume:
            d.handle_answer_command(67890, 67890, "op", "run-a2 q-1 first answer")
        self.assertEqual(handoff.load_question(self.repo, "fixture-sample-task", "q-1")["answer"], "first answer")
        mock_resume.assert_not_called()

    def test_event_update_keeps_buttons(self) -> None:
        cli = _GatewayRecordingClient()
        d = self._make_daemon(cli)
        rec = self._save_record("run-ev")
        esc_dir = daemon.get_run_escalation_dir(self.repo, "run-ev")
        _tg_gw_write_request(esc_dir, "esc-ev", run_id="run-ev")

        d._on_run_events_notification(rec, [{"event": "stage_started", "detail": "running"}])
        calls = cli.sent + cli.edited
        self.assertTrue(calls)
        markup = calls[-1]["reply_markup"]
        self.assertIsNotNone(markup)
        cbs = [btn["callback_data"] for row in markup["inline_keyboard"] for btn in row]
        self.assertTrue(any(cb.startswith("ea:") for cb in cbs))

    def test_worker_env_has_escalation_dir(self) -> None:
        cli = _GatewayRecordingClient()
        d = self._make_daemon(cli, dry_run=True)
        captured = {}

        def _fake_spawn(cmd, cwd, log_file, extra_env=None):
            captured["cmd"] = list(cmd)
            captured["extra_env"] = dict(extra_env or {})
            return subprocess.Popen([sys.executable, "-c", ""])

        with patch.object(d, "_spawn_worker_subprocess", side_effect=_fake_spawn):
            rec = d.enqueue_run(kind="issue", slug="fixture-sample-task", dry_run=True)
        d.stop_supervisor()
        expected = daemon.get_run_escalation_dir(self.repo, rec["run_id"])
        self.assertEqual(captured["extra_env"]["ALONG_ESCALATION_DIR"], expected)
        self.assertTrue(os.path.isdir(expected))

    def test_task_title_creates_seed_issue_and_flag(self) -> None:
        cli = _GatewayRecordingClient()
        d = self._make_daemon(cli, dry_run=True)
        captured = {}

        def _fake_spawn(cmd, cwd, log_file, extra_env=None):
            captured["cmd"] = list(cmd)
            captured["extra_env"] = dict(extra_env or {})
            return subprocess.Popen([sys.executable, "-c", ""])

        with patch.object(d, "_spawn_worker_subprocess", side_effect=_fake_spawn):
            d.process_update({
                "update_id": 1,
                "message": {
                    "chat": {"id": 67890},
                    "from": {"id": 67890, "username": "op"},
                    "text": '/task "Add greeting helper" --auto-approve-plan',
                },
            })
        d.stop_supervisor()
        runs = d.list_runs()
        self.assertEqual(len(runs), 1)
        rec = runs[0]
        self.assertEqual(rec["seed_issue"]["path"], ".along/ISSUES/task--add-greeting-helper.md")
        self.assertTrue(rec["auto_approve_plan"])
        self.assertTrue(os.path.isfile(os.path.join(self.repo, ".along", "ISSUES", "task--add-greeting-helper.md")))
        self.assertIn("--auto-approve-plan", captured["cmd"])
        self.assertTrue(any("Created task--add-greeting-helper" in m["text"] for m in cli.sent))

    def test_task_single_token_runs_existing_issue(self) -> None:
        cli = _GatewayRecordingClient()
        d = self._make_daemon(cli, dry_run=True)
        with patch.object(d, "_spawn_worker_subprocess", side_effect=lambda *a, **kw: subprocess.Popen([sys.executable, "-c", ""])):
            d.process_update({
                "update_id": 2,
                "message": {
                    "chat": {"id": 67890},
                    "from": {"id": 67890, "username": "op"},
                    "text": "/task fixture-sample-task",
                },
            })
        d.stop_supervisor()
        runs = d.list_runs()
        self.assertEqual(len(runs), 1)
        self.assertIsNone(runs[0].get("seed_issue"))

    def test_task_unknown_single_token_replies_hint(self) -> None:
        cli = _GatewayRecordingClient()
        d = self._make_daemon(cli, dry_run=True)
        d.process_update({
            "update_id": 3,
            "message": {
                "chat": {"id": 67890},
                "from": {"id": 67890, "username": "op"},
                "text": "/task no-such-issue",
            },
        })
        self.assertEqual(d.list_runs(), [])
        self.assertTrue(any("No issue 'no-such-issue'" in m["text"] for m in cli.sent))

    def test_get_updates_loop_routes_callback(self) -> None:
        cb_update = {
            "update_id": 42,
            "callback_query": self._cb_update("ea:esc-loop"),
        }
        cli = _GatewayRecordingClient(updates=[cb_update])
        d = self._make_daemon(cli, dry_run=True)
        cli.on_idle = d.request_stop
        with patch.object(d, "handle_callback_query") as mock_cb:
            rc = d.run(acquire_pid=False, setup_signals=False)
        self.assertEqual(rc, 0)
        mock_cb.assert_called_once_with(cb_update["callback_query"])



