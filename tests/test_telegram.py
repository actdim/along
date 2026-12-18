#!/usr/bin/env python3
"""
tests/test_telegram.py - Unit tests for alongkit.telegram unified Telegram helper.
"""

import io
import json
import os
import shutil
import tempfile
import unittest
import urllib.error
from unittest.mock import MagicMock, patch

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

from alongkit import daemon, diagnostics, hostconfig, service_config, telegram


class TestTelegramResolution(unittest.TestCase):
    def setUp(self):
        hostconfig.clear_cache()
        self.tmp = tempfile.mkdtemp(prefix="along-test-telegram-")
        self.repo_dir = os.path.join(self.tmp, "repo")
        os.makedirs(os.path.join(self.repo_dir, ".along"), exist_ok=True)
        self.along_home = os.path.join(self.tmp, ".along")
        os.makedirs(self.along_home, exist_ok=True)

    def tearDown(self):
        hostconfig.clear_cache()
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_precedence_global_local_and_env(self):
        # 1. Global host config.yaml + .env
        with open(os.path.join(self.along_home, ".env"), "w", encoding="utf-8", newline="\n") as f:
            f.write("TELEGRAM_BOT_TOKEN=token-A\n")
        with open(os.path.join(self.along_home, "config.yaml"), "w", encoding="utf-8", newline="\n") as f:
            f.write(
                "version: 1\n"
                "feedback:\n"
                "  transports:\n"
                "    telegram:\n"
                '      bot_token: "${TELEGRAM_BOT_TOKEN:-}"\n'
                '      chat_id: "1"\n'
                "      enabled: false\n"
            )
        hcfg = hostconfig.load_host_config(global_dir=self.along_home, environ={})

        # 2. Local repo config (host-only bot_token and chat_id are forbidden and refused in repo config)
        local_cfg = os.path.join(self.repo_dir, ".along", "config.yaml")
        with open(local_cfg, "w", encoding="utf-8") as f:
            f.write(
                "version: 1\n"
                "feedback:\n"
                "  transports:\n"
                "    telegram:\n"
                '      bot_token: "token-B"\n'
                '      chat_id: "2"\n'
                "      enabled: false\n"
            )

        # 3. Environment overrides
        environ = {
            "TELEGRAM_BOT_TOKEN": "token-C",
            "ALONG_TELEGRAM_CHAT_ID": "3,4",
        }

        settings = telegram.resolve_settings(
            repo_root=self.repo_dir,
            environ=environ,
            global_config=hcfg,
        )

        self.assertEqual(settings.bot_token, "token-C")
        self.assertEqual(settings.chat_ids, ["1", "3", "4"])
        self.assertEqual(settings.primary_chat_id, "3")
        self.assertTrue(settings.enabled)

    def test_diagnostics_load_config_with_unprefixed_env_tokens(self):
        # Container environment with TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID
        environ = {
            "TELEGRAM_BOT_TOKEN": "container-bot-token",
            "TELEGRAM_CHAT_ID": "999888",
        }
        with patch.dict(os.environ, environ, clear=True):
            cfg = diagnostics.ConfigManager.load_config(repo_root=self.repo_dir)
            t_cfg = cfg["transports"]["telegram"]
            self.assertEqual(t_cfg["bot_token"], "container-bot-token")
            self.assertEqual(t_cfg["chat_id"], "999888")
            self.assertTrue(t_cfg["enabled"])

    def test_diagnostics_load_config_does_not_mutate_default_config(self):
        # First call with env vars
        with patch.dict(os.environ, {"ALONG_TELEGRAM_BOT_TOKEN": "ephemeral-token"}, clear=True):
            cfg1 = diagnostics.ConfigManager.load_config(repo_root=self.repo_dir)
            self.assertEqual(cfg1["transports"]["telegram"]["bot_token"], "ephemeral-token")

        # Second call with empty env and no config files
        empty_tmp = tempfile.mkdtemp(prefix="along-test-empty-")
        try:
            with patch.dict(os.environ, {}, clear=True):
                cfg2 = diagnostics.ConfigManager.load_config(repo_root=empty_tmp)
                self.assertEqual(cfg2["transports"]["telegram"]["bot_token"], "")
                self.assertFalse(cfg2["transports"]["telegram"]["enabled"])
        finally:
            import shutil
            shutil.rmtree(empty_tmp, ignore_errors=True)


class TestTelegramDispatch(unittest.TestCase):
    @patch("urllib.request.urlopen")
    def test_send_message_http_error_redacts_token(self, mock_urlopen):
        err = urllib.error.HTTPError(
            url="https://api.telegram.org/botSUPER_SECRET_TOKEN/sendMessage",
            code=401,
            msg="Unauthorized",
            hdrs={},
            fp=None,
        )
        mock_urlopen.side_effect = err

        ok, detail = telegram.send_message("SUPER_SECRET_TOKEN", "12345", "test message")
        self.assertFalse(ok)
        self.assertNotIn("SUPER_SECRET_TOKEN", detail)
        self.assertIn("401", detail)

    def test_single_home_for_telegram_api_endpoint(self):
        # api.telegram.org and sendMessage appear under scripts/ only in alongkit/telegram.py
        scripts_dir = os.path.join(REPO_ROOT, "scripts")
        telegram_py = os.path.normpath(os.path.join(scripts_dir, "alongkit", "telegram.py"))

        violations = []
        for root, _, files in os.walk(scripts_dir):
            for fname in files:
                if not fname.endswith(".py"):
                    continue
                path = os.path.normpath(os.path.join(root, fname))
                if path == telegram_py:
                    continue
                with open(path, "r", encoding="utf-8") as f:
                    content = f.read()
                if "api.telegram.org" in content:
                    violations.append(f"{path}: contains 'api.telegram.org'")
                if "sendMessage" in content:
                    violations.append(f"{path}: contains 'sendMessage'")

        self.assertEqual(violations, [], f"Found unauthorized Telegram API references: {violations}")


class _MockHttpResp:
    def __init__(self, payload: dict, status: int = 200) -> None:
        self._raw = json.dumps(payload).encode("utf-8")
        self.status = status

    def read(self) -> bytes:
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class TestTelegramLiveCardsAndBotChallenge(unittest.TestCase):
    """Test message_id return, editMessageText resilience, throttling, redaction, and Bot-challenge."""

    def test_send_message_returns_message_id_and_edit_handles_not_modified_and_429(self):
        client = telegram.TelegramClient("123:BOT_SECRET_ABC")

        with patch("urllib.request.urlopen", return_value=_MockHttpResp({"ok": True, "result": {"message_id": 777}})):
            mid = client.send_message(100, "hello card")
        self.assertEqual(mid, 777)
        self.assertEqual(client.last_message_id, 777)

        # HTTP 400 "message is not modified" treated as benign success
        err_not_mod = urllib.error.HTTPError(
            url="https://api.telegram.org/bot123:BOT_SECRET_ABC/editMessageText",
            code=400,
            msg="Bad Request",
            hdrs={},
            fp=io.BytesIO(b'{"ok":false,"description":"Bad Request: message is not modified"}'),
        )
        with patch("urllib.request.urlopen", side_effect=err_not_mod):
            ok, detail = client.edit_message_text(100, 777, "hello card")
        self.assertTrue(ok)
        self.assertIn("unchanged", detail.lower())

        # HTTP 429 raises TelegramRateLimitError with retry_after and redacted token
        err_429 = urllib.error.HTTPError(
            url="https://api.telegram.org/bot123:BOT_SECRET_ABC/editMessageText",
            code=429,
            msg="Too Many Requests",
            hdrs={},
            fp=io.BytesIO(b'{"ok":false,"parameters":{"retry_after":4}}'),
        )
        with patch("urllib.request.urlopen", side_effect=err_429):
            with self.assertRaises(telegram.TelegramRateLimitError) as ctx:
                client.edit_message_text(100, 777, "updated")
        self.assertEqual(ctx.exception.retry_after, 4)
        self.assertNotIn("BOT_SECRET_ABC", str(ctx.exception))

    def test_live_card_throttling_dedup_redaction_and_forced_flush(self):
        clock = {"now": 10.0}
        sent = []
        edited = []

        class _FakeClient(telegram.TelegramClient):
            def __init__(self):
                super().__init__("tok-secret-999")

            def send_message(self, chat_id, text, reply_markup=None):
                sent.append((chat_id, text))
                return 555

            def edit_message_text(self, chat_id, message_id, text, reply_markup=None):
                edited.append((chat_id, message_id, text))
                return True, "ok"

        gw = telegram.TelegramChatGateway(
            _FakeClient(),
            min_edit_interval=1.5,
            time_fn=lambda: clock["now"],
        )
        rec = {
            "run_id": "run-card-1",
            "kind": "pipeline",
            "target": "team-loop",
            "status": "running",
            "chat_id": "100",
            "current_stage": "implement",
            "stages": [{"id": "implement", "status": "running", "runtime": "opencode"}],
        }

        # 1. Initial send creates single card with message_id=555
        mid = gw.send_or_update_run_card(rec, force=True)
        self.assertEqual(mid, 555)
        self.assertEqual(rec["telegram_message_id"], 555)
        self.assertEqual(len(sent), 1)
        self.assertEqual(len(edited), 0)

        # 2. Rapid intermediate update within < 1.5s is throttled
        clock["now"] = 10.4
        rec["stages"][0]["attempt"] = 2
        gw.send_or_update_run_card(rec, force=False)
        self.assertEqual(len(edited), 0)

        # 3. After >= 1.5s, intermediate update edits in-place and redacts secrets
        fake_api_key = "sk-ant-" + "api03-secretvalue123456789012345"
        clock["now"] = 12.1
        rec["stages"][0]["status"] = "retry"
        gw.send_or_update_run_card(
            rec,
            events=[{"event": "stage_retry", "detail": f"leak {fake_api_key} and tok-secret-999"}],
            force=False,
        )
        self.assertEqual(len(edited), 1)
        self.assertNotIn("secretvalue123456789012345", edited[0][2])
        self.assertNotIn("tok-secret-999", edited[0][2])

        # 4. Identical payload hash skips redundant editMessageText call
        clock["now"] = 15.0
        gw.send_or_update_run_card(
            rec,
            events=[{"event": "stage_retry", "detail": f"leak {fake_api_key} and tok-secret-999"}],
            force=False,
        )
        self.assertEqual(len(edited), 1)

        # 5. Terminal/needs_input force=True bypasses min_edit_interval immediately
        clock["now"] = 15.2
        rec["status"] = "needs-input"
        rec["reason"] = "Need operator confirmation"
        gw.send_or_update_run_card(rec, force=True)
        self.assertEqual(len(edited), 2)
        self.assertIn("NEEDS-INPUT", edited[1][2])
        self.assertIn("/resume run-card-1", edited[1][2])

    def test_daemon_process_update_handles_bot_challenge_commands(self):
        tmp = tempfile.mkdtemp(prefix="along-test-bot-challenge-")
        self.addCleanup(lambda: shutil.rmtree(tmp, ignore_errors=True))
        os.makedirs(os.path.join(tmp, ".along", "ISSUES"), exist_ok=True)
        iso_home = os.path.join(tmp, "home")
        os.makedirs(iso_home, exist_ok=True)

        sent_msgs = []

        class _ChallengeClient(telegram.TelegramClient):
            def __init__(self):
                super().__init__("bot-token")

            def send_message(self, chat_id, text, reply_markup=None):
                sent_msgs.append((chat_id, text))
                return 900 + len(sent_msgs)

        with patch.dict(os.environ, {"HOME": iso_home, "USERPROFILE": iso_home, "ALONG_HOME": os.path.join(iso_home, ".along")}):
            d = daemon.RunnerDaemon(
                repo_root=tmp,
                operators=[service_config.OperatorEntry(name="Alice", telegram_id="777001")],
                telegram_client=_ChallengeClient(),
                log_to_stdout=False,
            )

            # Deep-link /start login_<nonce>
            ch1 = d.auth_provider.create_challenge()
            d.process_update({
                "update_id": 10,
                "message": {"chat": {"id": 777001}, "from": {"id": 777001}, "text": ch1.bot_deep_link_command},
            })
            self.assertTrue(any("Dashboard login approved" in m[1] for m in sent_msgs))
            state1, sess1, tok1 = d.auth_provider.consume_challenge(ch1.challenge_id)
            self.assertEqual(state1, "approved")
            self.assertIsNotNone(sess1)
            self.assertEqual(sess1.user_id, "777001")
            self.assertIsNotNone(tok1)

            # Manual /login <nonce>
            sent_msgs.clear()
            ch2 = d.auth_provider.create_challenge()
            d.process_update({
                "update_id": 11,
                "message": {"chat": {"id": 777001}, "from": {"id": 777001}, "text": ch2.manual_command},
            })
            self.assertTrue(any("Dashboard login approved" in m[1] for m in sent_msgs))
            state2, sess2, _ = d.auth_provider.consume_challenge(ch2.challenge_id)
            self.assertEqual(state2, "approved")
            self.assertEqual(sess2.user_id, "777001")
