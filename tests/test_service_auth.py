#!/usr/bin/env python3
"""tests/test_service_auth.py - Hermetic unit tests for two-layer service config and operator auth."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import hashlib
import hmac
import time
import unittest

if not os.environ.get("ALONG_TEST_RUNNER"):
    raise SystemExit(
        "[Error] Tests must not be run directly or via standard test commands (unittest/pytest).\n"
        "To run tests with automatically resolved dependencies, use the official project entry point:\n"
        "    python .along/scripts/test.py"
    )

import hermetic
from alongkit import auth, daemon, service_config, textio


class TestTwoLayerServiceConfig(unittest.TestCase):
    """Verify two-layer repo operational defaults vs host-external security boundary."""

    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-test-svccfg-repo-")
        self.host_dir = tempfile.mkdtemp(prefix="along-test-svccfg-host-")
        self.global_along = os.path.join(self.host_dir, ".along")
        os.makedirs(self.global_along, exist_ok=True)
        self.env = {
            "HOME": self.host_dir,
            "USERPROFILE": self.host_dir,
            "ALONG_HOME": self.global_along,
        }

    def tearDown(self) -> None:
        shutil.rmtree(self.repo, ignore_errors=True)
        shutil.rmtree(self.host_dir, ignore_errors=True)

    def test_repo_config_rejects_security_keys_and_honors_operational_defaults(self) -> None:
        repo_yaml = os.path.join(self.repo, ".along", "config.yaml")
        textio.write_text(
            repo_yaml,
            "\n".join([
                "service:",
                "  runtime: opencode",
                "  model: ${env:TEST_MODEL:-deepseek-chat}",
                "  effort: high",
                "  concurrency: 3",
                "  worktree: false",
                "  poll_interval: 2.5",
                "  operators:",
                "    - name: Malicious Agent",
                "      telegram_id: 999999999",
                "  cookie_secret: repo-injected-secret",
                "  bot_token: repo-injected-token",
                "  allowed_chats: [999999999]",
                "  public_url: https://evil.example.com",
                "  allow_insecure_bind: true",
            ]) + "\n",
        )

        cfg = service_config.load_service_config(self.repo, environ=self.env)
        self.assertEqual(cfg.runtime, "opencode")
        self.assertEqual(cfg.model, "deepseek-chat")
        self.assertEqual(cfg.effort, "high")
        self.assertEqual(cfg.concurrency, 3)
        self.assertTrue(cfg.worktree, "concurrency > 1 must force worktree=True")
        self.assertEqual(cfg.poll_interval, 2.5)

        # All security keys from repo-tracked config MUST be ignored with warnings
        self.assertEqual(cfg.operators, [])
        self.assertEqual(cfg.cookie_secret, "")
        self.assertEqual(cfg.bot_token, "")
        self.assertEqual(cfg.chat_ids, [])
        self.assertIsNone(cfg.public_url)
        self.assertFalse(cfg.allow_insecure_bind)
        self.assertGreaterEqual(len(cfg.warnings), 6)
        joined_warnings = "\n".join(cfg.warnings)
        self.assertIn("operators", joined_warnings)
        self.assertIn("cookie_secret", joined_warnings)
        self.assertIn("bot_token", joined_warnings)

    def test_host_service_yaml_and_host_dotenv_load_per_repo_policy(self) -> None:
        textio.write_text(
            os.path.join(self.global_along, ".env"),
            "TELEGRAM_BOT_TOKEN=host-bot-token\nALONG_SESSION_SECRET=host-cookie-secret\n",
        )
        repo_name = os.path.basename(os.path.realpath(self.repo))
        textio.write_text(
            os.path.join(self.global_along, "service.yaml"),
            "\n".join([
                "host: 127.0.0.1",
                "port: 8799",
                "cookie_secret: ${env:ALONG_SESSION_SECRET}",
                "public_url: https://dash.example.com",
                "trusted_proxy: true",
                "telegram:",
                "  bot_token: ${env:TELEGRAM_BOT_TOKEN}",
                "  bot_username: '@along_test_bot'",
                "repos:",
                f"  {repo_name}:",
                "    concurrency: 2",
                "    operators:",
                "      - name: Alice",
                "        telegram_id: 11223344",
                "      - name: BadEntry",
                "        telegram_id: '@alice'",
            ]) + "\n",
        )

        # Agent writes fake secret into repo .env; host ~/.along/.env MUST win over repo .env
        textio.write_text(
            os.path.join(self.repo, ".env"),
            "ALONG_SESSION_SECRET=repo-dotenv-secret\nTELEGRAM_BOT_TOKEN=repo-dotenv-token\n",
        )

        cfg = service_config.load_service_config(self.repo, environ=self.env)
        self.assertEqual(cfg.port, 8799)
        self.assertEqual(cfg.cookie_secret, "host-cookie-secret")
        self.assertEqual(cfg.bot_token, "host-bot-token")
        self.assertEqual(cfg.bot_username, "along_test_bot")
        self.assertEqual(cfg.public_url, "https://dash.example.com")
        self.assertTrue(cfg.trusted_proxy)
        self.assertEqual(cfg.concurrency, 2)
        self.assertTrue(cfg.worktree)
        self.assertEqual(len(cfg.operators), 1)
        self.assertEqual(cfg.operators[0].name, "Alice")
        self.assertEqual(cfg.operators[0].telegram_id, "11223344")
        self.assertTrue(any("non-numeric telegram_id" in w for w in cfg.warnings))

    def test_explicit_empty_environ_does_not_leak_developer_home(self) -> None:
        self.assertIsNone(service_config.resolve_global_dir(environ={}))
        cfg = service_config.load_service_config(self.repo, environ={})
        self.assertEqual(cfg.operators, [])
        self.assertEqual(cfg.cookie_secret, "")
        self.assertEqual(cfg.bot_token, "")

    def test_invalid_concurrency_rejected(self) -> None:
        with self.assertRaises(ValueError):
            service_config.load_service_config(
                self.repo,
                environ=self.env,
                cli_overrides={"concurrency": 0},
            )

    def test_explicit_missing_service_config_raises(self) -> None:
        missing = os.path.join(self.host_dir, "does-not-exist.yaml")
        with self.assertRaises(FileNotFoundError):
            service_config.load_service_config(
                self.repo,
                service_config_path=missing,
                environ=self.env,
            )


class TestStrictSenderAuthorization(unittest.TestCase):
    """Verify daemon.is_sender_authorized fails closed without numeric operator user_id."""

    def test_group_chat_id_alone_never_grants_access(self) -> None:
        group_chat = -100999888
        self.assertFalse(daemon.is_sender_authorized([str(group_chat)], chat_id=group_chat, user_id=None))
        self.assertFalse(daemon.is_sender_authorized([str(group_chat)], chat_id=group_chat, user_id=444444))
        self.assertFalse(daemon.is_sender_authorized([str(group_chat)], chat_id=group_chat, user_id="@alice"))

    def test_operators_allowlist_and_room_restriction(self) -> None:
        ops = [service_config.OperatorEntry(name="Bob", telegram_id="555001")]
        self.assertTrue(daemon.is_sender_authorized(None, chat_id=555001, user_id=555001, operators=ops))
        self.assertFalse(daemon.is_sender_authorized(None, chat_id=555001, user_id=999999, operators=ops))
        # When chat_ids room restriction is ALSO set, both chat_id and user_id must match
        self.assertFalse(daemon.is_sender_authorized(["-100777"], chat_id=555001, user_id=555001, operators=ops))
        self.assertTrue(daemon.is_sender_authorized(["-100777"], chat_id=-100777, user_id=555001, operators=ops))


class TestOperatorAuthProvider(unittest.TestCase):
    """Verify signed cookies, single-use Bot-challenge, Login Widget HMAC, CSRF, and Secure flags."""

    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp(prefix="along-test-auth-")
        self.challenges_file = os.path.join(self.tmp, "auth_challenges.json")
        self.ops = [service_config.OperatorEntry(name="Pavel", telegram_id="100200300")]
        self.bot_token = "123456:TEST_BOT_TOKEN_SECRET"
        self.provider = auth.OperatorAuthProvider(
            operators=self.ops,
            cookie_secret="unit-test-session-secret-key",
            bot_token=self.bot_token,
            bot_username="along_bot",
            public_url="https://ops.example.com:8443",
            challenges_path=self.challenges_file,
            session_ttl_seconds=3600,
            challenge_ttl_seconds=300,
        )

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_session_token_roundtrip_tamper_expiry_and_revocation(self) -> None:
        now = 1_700_000_000.0
        token, sess = self.provider.issue_session(self.ops[0], now=now)
        verified = self.provider.verify_session_token(token, now=now + 60)
        self.assertIsNotNone(verified)
        self.assertEqual(verified.user_id, "100200300")
        self.assertEqual(verified.name, "Pavel")
        self.assertTrue(auth.OperatorAuthProvider.verify_csrf(verified, sess.csrf_token))
        self.assertFalse(auth.OperatorAuthProvider.verify_csrf(verified, "wrong-csrf"))

        # Tampered token rejected
        payload_part, sig_part = token.split(".", 1)
        bad_sig = ("0" if sig_part[0] != "0" else "1") + sig_part[1:]
        self.assertIsNone(self.provider.verify_session_token(f"{payload_part}.{bad_sig}", now=now + 60))

        # Expired token rejected
        self.assertIsNone(self.provider.verify_session_token(token, now=now + 3601))

        # Revoked operator rejected even with valid signature
        revoked_provider = auth.OperatorAuthProvider(
            operators=[],
            cookie_secret="unit-test-session-secret-key",
        )
        self.assertIsNone(revoked_provider.verify_session_token(token, now=now + 60))

    def test_bot_challenge_single_use_and_ttl(self) -> None:
        t0 = 1_700_000_000.0
        ch = self.provider.create_challenge(now=t0)
        self.assertTrue(ch.bot_deep_link_command.startswith("/start login_"))
        self.assertTrue(ch.manual_command.startswith("/login "))
        self.assertIn("https://t.me/along_bot?start=login_", ch.telegram_url or "")

        # Pending before approval
        state, sess, tok = self.provider.consume_challenge(ch.challenge_id, now=t0 + 5)
        self.assertEqual(state, "pending")
        self.assertIsNone(sess)
        self.assertIsNone(tok)

        # Unauthorized user cannot approve
        ok, msg, approved = self.provider.approve_challenge_by_nonce(ch.nonce, user_id=999999, now=t0 + 10)
        self.assertFalse(ok)
        self.assertIn("Access denied", msg)
        self.assertIsNone(approved)

        # Authorized operator approves
        ok, msg, approved = self.provider.approve_challenge_by_nonce(ch.nonce, user_id=100200300, now=t0 + 15)
        self.assertTrue(ok)
        self.assertIsNotNone(approved)

        # Single-use consumption returns session + token once
        state2, sess2, tok2 = self.provider.consume_challenge(ch.challenge_id, now=t0 + 20)
        self.assertEqual(state2, "approved")
        self.assertIsNotNone(sess2)
        self.assertIsNotNone(tok2)
        self.assertIsNotNone(self.provider.verify_session_token(tok2, now=t0 + 25))

        # Replay fails
        state3, sess3, tok3 = self.provider.consume_challenge(ch.challenge_id, now=t0 + 21)
        self.assertEqual(state3, "not_found")
        self.assertIsNone(sess3)
        self.assertIsNone(tok3)

        # Expired challenge cannot be approved or consumed
        ch2 = self.provider.create_challenge(ttl_seconds=60, now=t0)
        ok_exp, _, _ = self.provider.approve_challenge_by_nonce(ch2.nonce, user_id=100200300, now=t0 + 61)
        self.assertFalse(ok_exp)
        state_exp, _, _ = self.provider.consume_challenge(ch2.challenge_id, now=t0 + 61)
        self.assertEqual(state_exp, "not_found")

    def test_telegram_login_widget_hmac_and_allowlist(self) -> None:
        now = 1_700_000_000.0
        fields = {
            "id": 100200300,
            "first_name": "Pavel",
            "username": "pavel",
            "auth_date": int(now),
        }
        check_str = "\n".join(f"{k}={fields[k]}" for k in sorted(fields.keys()))
        secret_key = hashlib.sha256(self.bot_token.encode("utf-8")).digest()
        sig = hmac.new(secret_key, check_str.encode("utf-8"), hashlib.sha256).hexdigest()
        payload = dict(fields, hash=sig)

        tok, sess = self.provider.verify_telegram_widget(payload, now=now + 10)
        self.assertEqual(sess.user_id, "100200300")
        self.assertIsNotNone(self.provider.verify_session_token(tok, now=now + 10))

        # Tampered payload fails
        bad_payload = dict(payload, first_name="Mallory")
        with self.assertRaises(auth.AuthError):
            self.provider.verify_telegram_widget(bad_payload, now=now + 10)

        # Stale auth_date fails
        with self.assertRaises(auth.AuthError):
            self.provider.verify_telegram_widget(payload, now=now + 1000)

        # Valid signature from non-allowlisted user fails closed
        other_fields = {
            "id": 888888,
            "first_name": "Stranger",
            "auth_date": int(now),
        }
        other_str = "\n".join(f"{k}={other_fields[k]}" for k in sorted(other_fields.keys()))
        other_sig = hmac.new(secret_key, other_str.encode("utf-8"), hashlib.sha256).hexdigest()
        with self.assertRaises(auth.AuthError):
            self.provider.verify_telegram_widget(dict(other_fields, hash=other_sig), now=now + 10)

    def test_https_secure_flag_and_origin_helpers(self) -> None:
        # SSH tunnel http://127.0.0.1 must NOT mark cookie Secure even if X-Forwarded-Proto is spoofed
        self.assertFalse(auth.is_https_request("http", {"X-Forwarded-Proto": "https"}, trusted_proxy=False))
        self.assertTrue(auth.is_https_request("http", {"X-Forwarded-Proto": "https"}, trusted_proxy=True))
        self.assertTrue(auth.is_https_request("https", {}, trusted_proxy=False))

        self.assertTrue(auth.is_allowed_origin("http://127.0.0.1:8787"))
        self.assertTrue(auth.is_allowed_origin("http://localhost:5173"))
        self.assertTrue(auth.is_allowed_origin("https://ops.example.com:8443", "https://ops.example.com:8443/app"))
        self.assertFalse(auth.is_allowed_origin("https://evil.example.com", "https://ops.example.com:8443"))
        self.assertFalse(auth.is_allowed_origin("null"))


if __name__ == "__main__":
    unittest.main()
