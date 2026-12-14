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
from unittest import mock

if not os.environ.get("ALONG_TEST_RUNNER"):
    raise SystemExit(
        "[Error] Tests must not be run directly or via standard test commands (unittest/pytest).\n"
        "To run tests with automatically resolved dependencies, use the official project entry point:\n"
        "    python .along/scripts/test.py"
    )

import hermetic
from alongkit import auth, daemon, hostconfig, service_config, textio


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
        hostconfig.clear_cache()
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

    def test_host_config_yaml_and_host_dotenv_load_per_repo_policy(self) -> None:
        textio.write_text(
            os.path.join(self.global_along, ".env"),
            "TELEGRAM_BOT_TOKEN=host-bot-token\nALONG_SESSION_SECRET=host-cookie-secret\n",
        )
        repo_name = os.path.basename(os.path.realpath(self.repo))
        # Leftover ~/.along/service.yaml MUST be ignored
        textio.write_text(
            os.path.join(self.global_along, "service.yaml"),
            "port: 9999\noperators:\n  - name: IgnoredSvc\n    telegram_id: 99999999\n",
        )
        textio.write_text(
            os.path.join(self.global_along, "config.yaml"),
            "\n".join([
                "version: 1",
                "feedback:",
                "  transports:",
                "    telegram:",
                "      enabled: true",
                "      bot_token: ${env:TELEGRAM_BOT_TOKEN:-}",
                "      chat_id: '777888999'",
                "service:",
                "  host: 127.0.0.1",
                "  port: 8799",
                "  cookie_secret: ${env:ALONG_SESSION_SECRET}",
                "  public_url: https://dash.example.com",
                "  trusted_proxy: true",
                "  telegram:",
                "    bot_token: ${env:TELEGRAM_BOT_TOKEN}",
                "    bot_username: '@along_test_bot'",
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
        # Feedback chat_id MUST NOT leak into daemon chat_ids
        self.assertEqual(cfg.chat_ids, [])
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


class TestOperationalPrecedenceAndPreflight(unittest.TestCase):
    """Verify operational defaults resolution, provenance, precedence, and preflight."""

    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-test-opdef-repo-")
        self.host_dir = tempfile.mkdtemp(prefix="along-test-opdef-host-")
        self.global_along = os.path.join(self.host_dir, ".along")
        os.makedirs(self.global_along, exist_ok=True)
        self.env = {
            "HOME": self.host_dir,
            "USERPROFILE": self.host_dir,
            "ALONG_HOME": self.global_along,
        }

    def tearDown(self) -> None:
        hostconfig.clear_cache()
        shutil.rmtree(self.repo, ignore_errors=True)
        shutil.rmtree(self.host_dir, ignore_errors=True)

    def test_unconfigured_defaults_are_none_with_unset_provenance(self) -> None:
        with mock.patch("shutil.which", return_value=None):
            cfg = service_config.load_service_config(self.repo, environ=self.env)
            resolved = service_config.resolve_operational_defaults(self.repo, environ=self.env)
        self.assertIsNone(service_config.DEFAULT_RUNTIME)
        self.assertIsNone(cfg.runtime)
        self.assertIsNone(resolved.runtime)
        self.assertIsNone(resolved.model)
        self.assertIsNone(resolved.effort)
        self.assertIsNone(resolved.binary)
        self.assertEqual(resolved.runtime_source, "unset")
        self.assertEqual(resolved.model_source, "unset")
        self.assertEqual(resolved.effort_source, "unset")

    def test_precedence_with_host_config_yaml_and_override(self) -> None:
        repo_name = os.path.basename(os.path.realpath(self.repo))
        # Rank 1: ~/.along/config.yaml
        textio.write_text(
            os.path.join(self.global_along, "config.yaml"),
            "\n".join([
                "version: 1",
                "defaults:",
                "  runtime: claude-code",
                "  model: m-host-cfg",
                "  effort: low",
            ]) + "\n",
        )
        # Leftover ~/.along/service.yaml is ignored (does not create host-service rank)
        textio.write_text(
            os.path.join(self.global_along, "service.yaml"),
            "runtime: deepseek\nmodel: ignored-service-yaml\n",
        )
        # Rank 2: explicit override file via ALONG_SERVICE_CONFIG
        override_path = os.path.join(self.host_dir, "override.yaml")
        textio.write_text(
            override_path,
            "version: 1\ndefaults:\n  runtime: codex\n  model: m-host-ovr\n",
        )
        # Rank 3: Repo .along/config.yaml overrides Rank 1 and Rank 2
        textio.write_text(
            os.path.join(self.repo, ".along", "config.yaml"),
            "runtime: opencode\n",
        )

        env2 = dict(self.env, ALONG_SERVICE_CONFIG=override_path)
        with mock.patch("shutil.which", return_value="/usr/bin/opencode"):
            cfg = service_config.load_service_config(self.repo, environ=env2)
            resolved = service_config.resolve_operational_defaults(self.repo, environ=env2)

        self.assertEqual(cfg.runtime, "opencode")
        self.assertEqual(cfg.model, "m-host-ovr")
        self.assertEqual(cfg.effort, "low")
        self.assertEqual(resolved.runtime, "opencode")
        self.assertEqual(resolved.runtime_source, "repo:.along/config.yaml")
        self.assertEqual(resolved.model, "m-host-ovr")
        self.assertEqual(resolved.model_source, "host-override")
        self.assertEqual(resolved.effort, "low")
        self.assertEqual(resolved.effort_source, "host-config")
        self.assertEqual(resolved.binary, "/usr/bin/opencode")

        # Rank 4: host config.yaml repos.<repo_key> overrides repo
        textio.write_text(
            os.path.join(self.global_along, "config.yaml"),
            "\n".join([
                "version: 1",
                "defaults:",
                "  runtime: claude-code",
                "  model: m-host-cfg",
                "  effort: low",
                "repos:",
                f"  {repo_name}:",
                "    runtime: pi",
            ]) + "\n",
        )
        hostconfig.clear_cache()
        with mock.patch("shutil.which", return_value="/usr/bin/pi"):
            cfg4 = service_config.load_service_config(self.repo, environ=env2)
            res4 = service_config.resolve_operational_defaults(self.repo, environ=env2)
        self.assertEqual(cfg4.runtime, "pi")
        self.assertEqual(res4.runtime, "pi")
        self.assertEqual(res4.runtime_source, "host-repo")

        # Flat daemon layout in explicit override emits deprecation warning while still applying
        flat_override = os.path.join(self.host_dir, "flat-override.yaml")
        textio.write_text(flat_override, "host: 127.0.0.1\nport: 8899\n")
        flat_cfg = service_config.load_service_config(
            self.repo,
            environ=self.env,
            service_config_path=flat_override,
        )
        self.assertEqual(flat_cfg.port, 8899)
        self.assertTrue(any("deprecated flat daemon layout" in w for w in flat_cfg.warnings))

        # Rank 5: ALONG_PIPELINE_* overrides host-repo; ALONG_RUNTIME is ignored
        env5 = dict(env2)
        env5["ALONG_RUNTIME"] = "codex"
        env5["ALONG_PIPELINE_RUNTIME"] = "deepseek"
        env5["ALONG_PIPELINE_MODEL"] = "deepseek-reasoner"
        env5["ALONG_PIPELINE_EFFORT"] = "high"
        with mock.patch("shutil.which", return_value="/usr/bin/dsh"):
            cfg5 = service_config.load_service_config(self.repo, environ=env5)
            res5 = service_config.resolve_operational_defaults(self.repo, environ=env5)
        self.assertEqual(cfg5.runtime, "deepseek")
        self.assertEqual(cfg5.model, "deepseek-reasoner")
        self.assertEqual(cfg5.effort, "high")
        self.assertEqual(res5.runtime_source, "env")
        self.assertEqual(res5.model_source, "env")
        self.assertEqual(res5.effort_source, "env")

        # Rank 6: CLI overrides env
        with mock.patch("shutil.which", return_value="/usr/bin/claude"):
            cfg6 = service_config.load_service_config(
                self.repo, environ=env5, cli_overrides={"runtime": "claude-code"}
            )
            res6 = service_config.resolve_operational_defaults(
                self.repo, environ=env5, cli_overrides={"runtime": "claude-code"}
            )
        self.assertEqual(cfg6.runtime, "claude-code")
        self.assertEqual(res6.runtime, "claude-code")
        self.assertEqual(res6.runtime_source, "cli")

    def test_role_resolution_inherits_and_overrides(self) -> None:
        textio.write_text(
            os.path.join(self.global_along, "config.yaml"),
            "\n".join([
                "version: 1",
                "defaults:",
                "  roles:",
                "    reviewer:",
                "      runtime: claude-code",
                "      effort: max",
            ]) + "\n",
        )
        textio.write_text(
            os.path.join(self.repo, ".along", "config.yaml"),
            "\n".join([
                "runtime: opencode",
                "model: qwen-coder",
                "roles:",
                "  implementer:",
                "    runtime: codex",
                "    model: gpt-5",
            ]) + "\n",
        )
        with mock.patch("shutil.which", return_value="/usr/bin/bin"):
            scout = service_config.resolve_operational_defaults(self.repo, role="scout", environ=self.env)
            impl = service_config.resolve_operational_defaults(self.repo, role="implementer", environ=self.env)
            rev = service_config.resolve_operational_defaults(self.repo, role="reviewer", environ=self.env)

        self.assertEqual(scout.runtime, "opencode")
        self.assertEqual(scout.runtime_source, "repo:.along/config.yaml")
        self.assertEqual(impl.runtime, "codex")
        self.assertEqual(impl.model, "gpt-5")
        self.assertEqual(impl.runtime_source, "repo:.along/config.yaml")
        self.assertEqual(rev.runtime, "claude-code")
        self.assertEqual(rev.runtime_source, "host-config")
        self.assertEqual(rev.effort, "max")
        self.assertEqual(rev.model, "qwen-coder")

    def test_preflight_runtime_errors_and_binary_override(self) -> None:
        with mock.patch("shutil.which", return_value=None):
            unset_res = service_config.resolve_operational_defaults(self.repo, environ=self.env)
            with self.assertRaises(service_config.RuntimeNotConfiguredError) as ctx_unset:
                service_config.preflight_runtime(unset_res)
            self.assertIn("along config set --runtime", str(ctx_unset.exception))

            textio.write_text(os.path.join(self.repo, ".along", "config.yaml"), "runtime: codex\n")
            missing_bin_res = service_config.resolve_operational_defaults(self.repo, environ=self.env)
            with self.assertRaises(service_config.RuntimeNotConfiguredError) as ctx_bin:
                service_config.preflight_runtime(missing_bin_res)
            self.assertIn("codex", str(ctx_bin.exception))
            self.assertIn("along config set --runtime", str(ctx_bin.exception))

        # Explicit --binary override succeeds when found on PATH or as file
        with mock.patch("shutil.which", side_effect=lambda name: f"/custom/{name}" if name == "my-codex" else None):
            resolved = service_config.resolve_operational_defaults(self.repo, environ=self.env)
            self.assertIsNone(resolved.binary)
            self.assertEqual(
                service_config.preflight_runtime(resolved, binary_override="my-codex"),
                "/custom/my-codex",
            )


if __name__ == "__main__":
    unittest.main()
