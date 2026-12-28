#!/usr/bin/env python3
"""tests/test_dashboard_runs_api.py - Hermetic FastAPI service-mode auth, CSRF, CORS, runs, and SSE tests."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
from http.cookies import SimpleCookie
import json
import os
import shutil
import tempfile
import time
import unittest
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from unittest.mock import patch
from urllib.parse import urlsplit

if not os.environ.get("ALONG_TEST_RUNNER"):
    raise SystemExit(
        "[Error] Tests must not be run directly or via standard test commands (unittest/pytest).\n"
        "To run tests with automatically resolved dependencies, use the official project entry point:\n"
        "    python .along/scripts/test.py"
    )

import hermetic
from alongkit import daemon, service_config, textio
from alongkit.commands.daemon import handle_serve_command, validate_service_bind_config
from alongkit.exceptions import CommandError


@dataclass
class _AsgiResponse:
    status_code: int
    headers: Dict[str, str]
    set_cookies: List[str]
    content: bytes

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", errors="replace")

    def json(self) -> Any:
        return json.loads(self.text)


class _AsgiClient:
    """Self-contained zero-dependency ASGI3 test client (no httpx dependency required)."""

    def __init__(self, app: Any) -> None:
        self.app = app
        self.cookies: Dict[str, str] = {}

    def request(
        self,
        method: str,
        url: str,
        *,
        json_body: Any = None,
        headers: Optional[Dict[str, str]] = None,
        scheme: str = "http",
    ) -> _AsgiResponse:
        parsed = urlsplit(url)
        raw_body = b""
        hdrs: List[Tuple[bytes, bytes]] = [(b"host", b"testserver")]
        if json_body is not None:
            raw_body = json.dumps(json_body).encode("utf-8")
            hdrs.append((b"content-type", b"application/json"))
            hdrs.append((b"content-length", str(len(raw_body)).encode("ascii")))

        if headers:
            for k, v in headers.items():
                hdrs.append((k.lower().encode("latin-1"), str(v).encode("latin-1")))

        if self.cookies:
            cookie_val = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
            hdrs.append((b"cookie", cookie_val.encode("latin-1")))

        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": method.upper(),
            "scheme": scheme,
            "path": parsed.path or "/",
            "raw_path": (parsed.path or "/").encode("ascii"),
            "query_string": parsed.query.encode("ascii"),
            "root_path": "",
            "headers": hdrs,
            "client": ("127.0.0.1", 54321),
            "server": ("testserver", 443 if scheme == "https" else 80),
        }

        async def _call() -> _AsgiResponse:
            sent_request = False
            disconnect_gate = asyncio.Event()
            status_code = 500
            raw_headers: List[Tuple[bytes, bytes]] = []
            chunks: List[bytes] = []

            async def receive() -> Dict[str, Any]:
                nonlocal sent_request
                if not sent_request:
                    sent_request = True
                    return {"type": "http.request", "body": raw_body, "more_body": False}
                # Stay open while StreamingResponse/SSE streams; Starlette cancels on response end
                await disconnect_gate.wait()
                return {"type": "http.disconnect"}

            async def send(message: Dict[str, Any]) -> None:
                nonlocal status_code, raw_headers
                mtype = message.get("type")
                if mtype == "http.response.start":
                    status_code = int(message.get("status", 500))
                    raw_headers = list(message.get("headers") or [])
                elif mtype == "http.response.body":
                    chunk = message.get("body") or b""
                    if chunk:
                        chunks.append(chunk)

            await self.app(scope, receive, send)
            header_map: Dict[str, str] = {}
            set_cookies: List[str] = []
            for hk, hv in raw_headers:
                key = hk.decode("latin-1").lower()
                val = hv.decode("latin-1")
                if key == "set-cookie":
                    set_cookies.append(val)
                else:
                    header_map[key] = val

            for sc in set_cookies:
                jar: SimpleCookie = SimpleCookie()
                jar.load(sc)
                for cname, morsel in jar.items():
                    max_age = morsel.get("max-age")
                    if max_age is not None and str(max_age) == "0":
                        self.cookies.pop(cname, None)
                    elif not morsel.value:
                        self.cookies.pop(cname, None)
                    else:
                        self.cookies[cname] = morsel.value

            return _AsgiResponse(
                status_code=status_code,
                headers=header_map,
                set_cookies=set_cookies,
                content=b"".join(chunks),
            )

        return asyncio.run(_call())

    def get(self, url: str, **kwargs: Any) -> _AsgiResponse:
        return self.request("GET", url, **kwargs)

    def post(self, url: str, json: Any = None, **kwargs: Any) -> _AsgiResponse:
        return self.request("POST", url, json_body=json, **kwargs)

    def options(self, url: str, **kwargs: Any) -> _AsgiResponse:
        return self.request("OPTIONS", url, **kwargs)


class TestDashboardRunsAndAuthApi(unittest.TestCase):
    """Test standalone vs service_mode FastAPI apps, auth challenges, CSRF, CORS, and SSE runs API."""

    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-test-dash-api-")
        self.host_dir = tempfile.mkdtemp(prefix="along-test-dash-host-")
        self.global_along = os.path.join(self.host_dir, ".along")
        os.makedirs(self.global_along, exist_ok=True)
        self.agents_dir = Path(self.repo) / ".along"
        self._daemons: list[daemon.RunnerDaemon] = []

    def tearDown(self) -> None:
        for d in self._daemons:
            d.stop_supervisor()
        shutil.rmtree(self.repo, ignore_errors=True)
        shutil.rmtree(self.host_dir, ignore_errors=True)

    def _write_host_cfg(self, *, public_url: str = "", trusted_proxy: bool = False) -> str:
        textio.write_text(
            os.path.join(self.global_along, ".env"),
            "TELEGRAM_BOT_TOKEN=999000:TEST_WIDGET_SECRET_TOKEN\n"
            "ALONG_SESSION_SECRET=test-cookie-signing-secret-xyz\n",
            newline="\n",
        )
        cfg_path = os.path.join(self.global_along, "config.yaml")
        lines = [
            "version: 1",
            "service:",
            '  cookie_secret: "${ALONG_SESSION_SECRET}"',
            "  telegram:",
            '    bot_token: "${TELEGRAM_BOT_TOKEN}"',
            "    bot_username: 'along_test_bot'",
            "  operators:",
            "    - name: Alice",
            "      telegram_id: 1001",
        ]
        if public_url:
            lines.append(f"  public_url: '{public_url}'")
        if trusted_proxy:
            lines.append("  trusted_proxy: true")
        textio.write_text(cfg_path, "\n".join(lines) + "\n")
        return cfg_path

    def _make_daemon(self, *, public_url: str = "", trusted_proxy: bool = False) -> daemon.RunnerDaemon:
        self._write_host_cfg(
            public_url=public_url,
            trusted_proxy=trusted_proxy,
        )
        d = daemon.RunnerDaemon(
            repo_root=self.repo,
            service_config_path=None,
            global_dir=self.global_along,
            log_to_stdout=False,
            dry_run=True,
        )
        d._along_exec_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "scripts",
            "along_exec.py",
        )
        self._daemons.append(d)
        return d

    def _login_via_challenge(
        self,
        client: _AsgiClient,
        d: daemon.RunnerDaemon,
        headers: Optional[Dict[str, str]] = None,
    ) -> tuple[str, str]:
        res = client.post("/api/auth/challenge")
        self.assertEqual(res.status_code, 200, res.text)
        ch = res.json()
        cid = ch["challenge_id"]
        nonce = ch["manual_command"].split()[-1]

        poll1 = client.get(f"/api/auth/challenge/{cid}")
        self.assertEqual(poll1.status_code, 200)
        self.assertEqual(poll1.json()["status"], "pending")
        self.assertFalse(poll1.json()["authenticated"])

        d.process_update(
            {
                "update_id": int(time.time()) % 100000,
                "message": {
                    "message_id": 1,
                    "date": int(time.time()),
                    "chat": {"id": 1001, "type": "private"},
                    "from": {"id": 1001, "username": "alice"},
                    "text": f"/start login_{nonce}",
                },
            }
        )

        poll2 = client.get(f"/api/auth/challenge/{cid}", headers=headers)
        self.assertEqual(poll2.status_code, 200)
        data = poll2.json()
        self.assertEqual(data["status"], "approved")
        self.assertTrue(data["authenticated"])
        self.assertEqual(data["user_id"], "1001")
        self.assertTrue(data["csrf_token"])

        # Replay must return not_found
        poll3 = client.get(f"/api/auth/challenge/{cid}")
        self.assertEqual(poll3.status_code, 200)
        self.assertEqual(poll3.json()["status"], "not_found")
        return str(data["csrf_token"]), (poll2.set_cookies[0] if poll2.set_cookies else "")

    @hermetic.requires_dashboard_deps
    def test_standalone_mode_preserves_localhost_reads_and_disables_mutating_supervisor(self) -> None:
        from dashboard.app import create_app

        app = create_app(self.agents_dir, service_mode=False)
        client = _AsgiClient(app)

        auth_status = client.get("/api/auth/status")
        self.assertEqual(auth_status.status_code, 200)
        self.assertFalse(auth_status.json()["service_mode"])
        self.assertFalse(auth_status.json()["authenticated"])

        data_res = client.get("/api/data")
        self.assertEqual(data_res.status_code, 200)

        runs_res = client.get("/api/runs")
        self.assertEqual(runs_res.status_code, 200)
        self.assertEqual(runs_res.json(), [])

        pipes_res = client.get("/api/runs/pipelines")
        self.assertEqual(pipes_res.status_code, 200)
        self.assertIsInstance(pipes_res.json()["pipelines"], list)

        post_run = client.post("/api/runs", json={"kind": "issue", "slug": "fixture-sample-task"})
        self.assertEqual(post_run.status_code, 503)

        post_ch = client.post("/api/auth/challenge")
        self.assertEqual(post_ch.status_code, 503)

        # Strict CORS: localhost allowed, foreign origin denied (never wildcard '*')
        ok_cors = client.options(
            "/api/data",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "GET",
            },
        )
        self.assertEqual(ok_cors.headers.get("access-control-allow-origin"), "http://localhost:5173")

        bad_cors = client.options(
            "/api/data",
            headers={
                "Origin": "https://evil.example.com",
                "Access-Control-Request-Method": "GET",
            },
        )
        self.assertIsNone(bad_cors.headers.get("access-control-allow-origin"))

    @hermetic.requires_dashboard_deps
    def test_service_mode_fail_closed_auth_and_cookie_security_flags(self) -> None:
        from dashboard.app import create_app

        # No operators configured -> every protected route returns 401 (never open access)
        empty_app = create_app(self.agents_dir, service_mode=True)
        empty_client = _AsgiClient(empty_app)
        for path in ("/api/data", "/api/metrics", "/api/entities/issues", "/api/kb", "/api/runs", "/api/runs/pipelines"):
            r = empty_client.get(path)
            self.assertEqual(r.status_code, 401, f"{path} leaked without auth: {r.status_code}")

        ch = empty_client.post("/api/auth/challenge")
        self.assertEqual(ch.status_code, 403)

        # With configured operator over HTTP (tunnel) vs trusted HTTPS proxy
        d_http = self._make_daemon(trusted_proxy=False)
        app_http = create_app(self.agents_dir, service_mode=True, supervisor=d_http, auth_provider=d_http.auth_provider)
        client = _AsgiClient(app_http)

        self.assertEqual(client.get("/api/data").status_code, 401)
        self.assertEqual(client.get("/api/runs").status_code, 401)
        self.assertEqual(client.get("/api/runs/nonexistent/events").status_code, 401)
        self.assertEqual(client.post("/api/runs", json={"kind": "issue", "slug": "fixture-sample-task"}).status_code, 401)

        # Even with spoofed X-Forwarded-Proto on untrusted HTTP connection, cookie MUST NOT set Secure
        csrf, set_cookie = self._login_via_challenge(
            client,
            d_http,
            headers={"X-Forwarded-Proto": "https"},
        )
        self.assertIn("httponly", set_cookie.lower())
        self.assertIn("samesite=lax", set_cookie.lower())
        self.assertNotIn("; secure", set_cookie.lower())

        # Now authenticated
        self.assertEqual(client.get("/api/data").status_code, 200)
        status_res = client.get("/api/auth/status").json()
        self.assertTrue(status_res["authenticated"])
        self.assertEqual(status_res["csrf_token"], csrf)

        # Missing or bad CSRF rejected 403
        no_csrf = client.post("/api/runs", json={"kind": "issue", "slug": "fixture-sample-task"})
        self.assertEqual(no_csrf.status_code, 403)
        bad_csrf = client.post(
            "/api/runs",
            json={"kind": "issue", "slug": "fixture-sample-task"},
            headers={"X-CSRF-Token": "wrong-token"},
        )
        self.assertEqual(bad_csrf.status_code, 403)

        # Foreign Origin rejected 403 even with valid CSRF + cookie
        bad_origin = client.post(
            "/api/runs",
            json={"kind": "issue", "slug": "fixture-sample-task"},
            headers={"X-CSRF-Token": csrf, "Origin": "https://attacker.example"},
        )
        self.assertEqual(bad_origin.status_code, 403)

        # Logout clears cookie
        logout_res = client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf})
        self.assertEqual(logout_res.status_code, 200)
        self.assertEqual(client.get("/api/runs").status_code, 401)

        # Trusted HTTPS reverse proxy -> Secure cookie flag IS set
        d_https = self._make_daemon(public_url="https://along.example.com", trusted_proxy=True)
        app_https = create_app(self.agents_dir, service_mode=True, supervisor=d_https, auth_provider=d_https.auth_provider)
        client_https = _AsgiClient(app_https)
        _csrf, set_cookie_https = self._login_via_challenge(
            client_https,
            d_https,
            headers={"X-Forwarded-Proto": "https"},
        )
        self.assertIn("; secure", set_cookie_https.lower())

    @hermetic.requires_dashboard_deps
    def test_telegram_login_widget_endpoint_enforces_https_and_verifies_hmac(self) -> None:
        from dashboard.app import create_app

        # HTTP local mode disables Login Widget -> 400
        d_local = self._make_daemon()
        app_local = create_app(self.agents_dir, service_mode=True, supervisor=d_local, auth_provider=d_local.auth_provider)
        client_local = _AsgiClient(app_local)
        res = client_local.post(
            "/api/auth/telegram-widget",
            json={"id": 1001, "auth_date": int(time.time()), "hash": "deadbeef"},
        )
        self.assertEqual(res.status_code, 400)

        # HTTPS public_url enables Login Widget with strict SHA256(bot_token) HMAC verification
        d_pub = self._make_daemon(public_url="https://along.example.com", trusted_proxy=True)
        app_pub = create_app(self.agents_dir, service_mode=True, supervisor=d_pub, auth_provider=d_pub.auth_provider)
        now_ts = int(time.time())
        payload = {"id": 1001, "first_name": "Alice", "username": "alice", "auth_date": now_ts}
        data_check = "\n".join(f"{k}={payload[k]}" for k in sorted(payload.keys()))
        secret = hashlib.sha256(b"999000:TEST_WIDGET_SECRET_TOKEN").digest()
        sig = hmac.new(secret, data_check.encode("utf-8"), hashlib.sha256).hexdigest()

        client_pub = _AsgiClient(app_pub)
        bad = client_pub.post("/api/auth/telegram-widget", json={**payload, "hash": "0" * 64})
        self.assertEqual(bad.status_code, 403)

        ok = client_pub.post(
            "/api/auth/telegram-widget",
            json={**payload, "hash": sig},
            headers={"Origin": "https://along.example.com"},
            scheme="https",
        )
        self.assertEqual(ok.status_code, 200, ok.text)
        body = ok.json()
        self.assertTrue(body["authenticated"])
        self.assertEqual(body["provider"], "telegram-widget")
        self.assertEqual(client_pub.get("/api/runs", scheme="https").status_code, 200)

    @hermetic.requires_dashboard_deps
    def test_runs_lifecycle_stop_resume_and_sse_event_tailing(self) -> None:
        from dashboard.app import create_app

        d = self._make_daemon()
        app = create_app(self.agents_dir, service_mode=True, supervisor=d, auth_provider=d.auth_provider)
        client = _AsgiClient(app)
        csrf, _ = self._login_via_challenge(client, d)

        # 1. Enqueue queued run via API while supervisor loop is paused -> test stop
        with patch.object(d, "step_supervisor", return_value=None):
            create_res = client.post(
                "/api/runs",
                json={"kind": "issue", "slug": "fixture-sample-task", "dry_run": True},
                headers={"X-CSRF-Token": csrf},
            )
        self.assertEqual(create_res.status_code, 200, create_res.text)
        run_rec = create_res.json()
        run_id = run_rec["run_id"]
        self.assertEqual(run_rec["status"], "queued")

        # Duplicate active issue rejected with 409 Conflict
        dup_res = client.post(
            "/api/runs",
            json={"kind": "issue", "slug": "fixture-sample-task", "dry_run": True},
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(dup_res.status_code, 409)

        stop_res = client.post(f"/api/runs/{run_id}/stop", headers={"X-CSRF-Token": csrf})
        self.assertEqual(stop_res.status_code, 200)
        self.assertEqual(stop_res.json()["status"], "cancelled")

        # 2. Simulate paused needs-input run with real events JSONL -> stream via SSE and resume
        paused_id = "run-paused-sse-01"
        events_path = daemon.get_run_events_path(self.repo, paused_id)
        os.makedirs(os.path.dirname(events_path), exist_ok=True)
        with open(events_path, "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"event": "run_started", "target": "fixture-sample-task"}) + "\n")
            fh.write(json.dumps({"event": "stage_finished", "id": "architect", "status": "needs-input", "detail": "Clarify target port"}) + "\n")
        daemon.save_run_record(
            self.repo,
            {
                "run_id": paused_id,
                "kind": "issue",
                "target": "fixture-sample-task",
                "slug": "fixture-sample-task",
                "status": "needs-input",
                "dry_run": True,
                "events_file": events_path,
                "checkpoint_file": daemon.get_run_checkpoint_path(self.repo, paused_id),
                "reason": "Clarify target port",
                "stages": [{"id": "architect", "status": "needs-input", "detail": "Clarify target port"}],
            },
        )

        # SSE endpoint streams stage_event and run_status then closes for needs-input
        sse_res = client.get(f"/api/runs/{paused_id}/events")
        self.assertEqual(sse_res.status_code, 200)
        self.assertIn("event: stage_event", sse_res.text)
        self.assertIn("Clarify target port", sse_res.text)
        self.assertIn("event: run_status", sse_res.text)

        with patch.object(d, "step_supervisor", return_value=None):
            resume_res = client.post(
                f"/api/runs/{paused_id}/resume",
                json={"from_stage": "architect", "answer": "Use port 8787", "set_vars": {"human_input": "Use port 8787"}},
                headers={"X-CSRF-Token": csrf},
            )
        self.assertEqual(resume_res.status_code, 200, resume_res.text)
        resumed = resume_res.json()
        self.assertEqual(resumed["status"], "queued")
        self.assertEqual(resumed["from_stage"], "architect")
        self.assertTrue(resumed["resume"])
        disk_rec = daemon.load_run_record(self.repo, paused_id)
        self.assertIsNotNone(disk_rec)
        self.assertEqual(disk_rec["set_vars"].get("human_input"), "Use port 8787")

        listed = client.get("/api/runs")
        self.assertEqual(listed.status_code, 200)
        self.assertEqual({r["run_id"] for r in listed.json()}, {run_id, paused_id})

    @hermetic.requires_dashboard_deps
    def test_list_survives_agent_sidecar_and_unknown_targets_answer_400(self) -> None:
        """[feat--daemon-run-and-follow]"""
        from dashboard.app import create_app

        d = self._make_daemon()
        client = _AsgiClient(create_app(self.agents_dir, service_mode=True, supervisor=d, auth_provider=d.auth_provider))
        csrf, _ = self._login_via_challenge(client, d)
        daemon.save_run_record(self.repo, {
            "schema": 1, "run_id": "run-killed", "kind": "issue", "target": "fixture-sample-task",
            "slug": "fixture-sample-task", "status": "interrupted", "created_at": "2026-12-01T00:00:00Z",
        })
        # A killed worker leaves this file beside its record.
        textio.write_text(daemon.get_run_agent_path(self.repo, "run-killed"), '{"pid": 1, "pid_token": "x"}')
        listed = client.get("/api/runs")
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertEqual([r["run_id"] for r in listed.json()], ["run-killed"])

        for body, name in (
            ({"kind": "issue", "slug": "no-such-issue"}, "no-such-issue"),
            ({"kind": "pipeline", "pipeline": "no-such-file"}, "no-such-file"),
        ):
            res = client.post("/api/runs", json={**body, "dry_run": False}, headers={"X-CSRF-Token": csrf})
            self.assertEqual(res.status_code, 400, res.text)
            self.assertIn(name, res.json()["detail"])
        self.assertEqual(len(daemon.list_run_records(self.repo)), 1)

    @hermetic.requires_dashboard_deps
    def test_post_runs_preflight_returns_422_for_unset_or_missing_runtime_and_accepts_shell_pipeline(self) -> None:
        from dashboard.app import create_app

        d = self._make_daemon()
        app = create_app(self.agents_dir, service_mode=True, supervisor=d, auth_provider=d.auth_provider)
        client = _AsgiClient(app)
        csrf, _ = self._login_via_challenge(client, d)

        # Status reports default_runtime = None when unset
        with patch.dict(os.environ, {"HOME": self.host_dir, "USERPROFILE": self.host_dir, "ALONG_HOME": self.global_along}, clear=True):
            st_unset = client.get("/api/auth/status").json()
        self.assertIsNone(st_unset["default_runtime"])

        # Non-dry-run issue run with unset runtime -> 422 without saving any run record
        with patch.dict(os.environ, {"HOME": self.host_dir, "USERPROFILE": self.host_dir, "ALONG_HOME": self.global_along}, clear=True), patch("shutil.which", return_value=None):
            res_unset = client.post(
                "/api/runs",
                json={"kind": "issue", "slug": "fixture-sample-task", "dry_run": False},
                headers={"X-CSRF-Token": csrf},
            )
        self.assertEqual(res_unset.status_code, 422, res_unset.text)
        self.assertIn("along config set --runtime", res_unset.json()["detail"])
        self.assertEqual(daemon.list_run_records(self.repo), [])

        # Non-dry-run issue run with explicit runtime whose binary is missing -> 422
        with patch.dict(os.environ, {"HOME": self.host_dir, "USERPROFILE": self.host_dir, "ALONG_HOME": self.global_along}, clear=True), patch("shutil.which", return_value=None):
            res_missing_bin = client.post(
                "/api/runs",
                json={"kind": "issue", "slug": "fixture-sample-task", "runtime": "codex", "dry_run": False},
                headers={"X-CSRF-Token": csrf},
            )
        self.assertEqual(res_missing_bin.status_code, 422, res_missing_bin.text)
        self.assertIn("codex", res_missing_bin.json()["detail"])

        # Shell-only pipeline -> 200 accepted even with no runtime and shutil.which=None
        shell_pipe = os.path.join(self.repo, ".along", "orchestration", "shell-smoke.yaml")
        os.makedirs(os.path.dirname(shell_pipe), exist_ok=True)
        textio.write_text(shell_pipe, "name: shell-smoke\nstages:\n  - id: ok\n    run: echo ok\n")
        with patch.dict(os.environ, {"HOME": self.host_dir, "USERPROFILE": self.host_dir, "ALONG_HOME": self.global_along}, clear=True), patch("shutil.which", return_value=None), patch.object(d, "step_supervisor", return_value=None):
            res_shell = client.post(
                "/api/runs",
                json={"kind": "pipeline", "pipeline": "shell-smoke", "dry_run": False},
                headers={"X-CSRF-Token": csrf},
            )
        self.assertEqual(res_shell.status_code, 200, res_shell.text)

        # Configured repo runtime -> auth/status reflects default_runtime
        textio.write_text(os.path.join(self.repo, ".along", "config.yaml"), "runtime: opencode\n")
        with patch.dict(os.environ, {"HOME": self.host_dir, "USERPROFILE": self.host_dir, "ALONG_HOME": self.global_along}, clear=True), patch("shutil.which", return_value="/usr/bin/opencode"):
            st_cfg = client.get("/api/auth/status").json()
        self.assertEqual(st_cfg["default_runtime"], "opencode")

    def test_bind_safety_refuses_public_http_without_opt_in_or_https_proxy(self) -> None:
        cfg_local = service_config.ServiceConfig(repo_root=self.repo, host="127.0.0.1", port=8787)
        validate_service_bind_config(cfg_local)

        cfg_public_http = service_config.ServiceConfig(repo_root=self.repo, host="0.0.0.0", port=8787)
        with self.assertRaises(CommandError) as ctx:
            validate_service_bind_config(cfg_public_http)
        self.assertEqual(ctx.exception.exit_code, 2)
        self.assertIn("SSH tunnel", ctx.exception.message)

        with self.assertRaises(CommandError) as cli_ctx:
            handle_serve_command(self.repo, ["--host", "0.0.0.0", "--no-browser"])
        self.assertEqual(cli_ctx.exception.exit_code, 2)

        cfg_allow = service_config.ServiceConfig(
            repo_root=self.repo, host="0.0.0.0", port=8787, allow_insecure_bind=True
        )
        validate_service_bind_config(cfg_allow)

        cfg_proxy = service_config.ServiceConfig(
            repo_root=self.repo,
            host="0.0.0.0",
            port=8787,
            trusted_proxy=True,
            public_url="https://along.example.com",
        )
        validate_service_bind_config(cfg_proxy)


class _FakeClock:
    """Deterministic clock: `sleep` advances time and runs an optional per-tick hook."""

    def __init__(self, on_tick: Any = None) -> None:
        self.now = 0.0
        self.on_tick = on_tick

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.now += seconds
        if self.on_tick is not None:
            self.on_tick(self.now)


class TestRunEventsSseResume(unittest.TestCase):
    """SSE tail: ids, Last-Event-ID resume, idle timeout from last event, heartbeat spacing."""

    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp(prefix="along-test-sse-")
        self.events_file = Path(self.tmp) / "r.events.jsonl"
        self.record_file = Path(self.tmp) / "r.json"

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _append(self, n: int) -> None:
        with open(self.events_file, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"event": "tick", "detail": f"e{n}"}) + "\n")

    def _set_status(self, status: str) -> None:
        self.record_file.write_text(json.dumps({"run_id": "r", "status": status}), encoding="utf-8")

    def _collect(self, **kwargs: Any) -> str:
        from dashboard.core.watcher import tail_run_events_sse

        async def run() -> str:
            chunks: List[str] = []
            async for chunk in tail_run_events_sse(
                events_file=self.events_file, record_file=self.record_file, **kwargs
            ):
                chunks.append(chunk)
            return "".join(chunks)

        return asyncio.run(run())

    def test_long_active_stream_is_not_cut_by_idle_timeout(self) -> None:
        self._set_status("running")
        self._append(0)
        emitted = {"n": 1}

        def on_tick(now: float) -> None:
            # One event every 50s for 500s total: far beyond max_idle_seconds=100 overall.
            if now % 50 == 0 and emitted["n"] < 10:
                self._append(emitted["n"])
                emitted["n"] += 1
            elif now >= 500:
                self._set_status("completed")

        clock = _FakeClock(on_tick)
        out = self._collect(poll_interval=1.0, max_idle_seconds=100.0, clock=clock, sleep=clock.sleep)
        self.assertEqual(out.count("event: stage_event"), 10)
        self.assertIn('"status": "completed"', out)

    def test_idle_timeout_measured_from_last_event(self) -> None:
        self._set_status("running")
        self._append(0)
        clock = _FakeClock()
        out = self._collect(poll_interval=1.0, max_idle_seconds=100.0, clock=clock, sleep=clock.sleep)
        self.assertEqual(out.count("event: stage_event"), 1)
        self.assertLess(clock.now, 105.0)

    def test_stage_events_carry_ids_and_resume_replays_only_later(self) -> None:
        for n in range(4):
            self._append(n)
        self._set_status("completed")

        full = self._collect()
        self.assertEqual([ln for ln in full.splitlines() if ln.startswith("id: ")], ["id: 0", "id: 1", "id: 2", "id: 3"])

        resumed = self._collect(last_event_id=1)
        ids = [ln for ln in resumed.splitlines() if ln.startswith("id: ")]
        self.assertEqual(ids, ["id: 2", "id: 3"])
        self.assertNotIn('"e0"', resumed)
        self.assertNotIn('"e1"', resumed)
        self.assertEqual(resumed.count("event: stage_event"), 2)

    def test_heartbeat_spacing_with_fake_clock(self) -> None:
        self._set_status("running")
        clock = _FakeClock()
        out = self._collect(poll_interval=1.0, max_idle_seconds=100.0, clock=clock, sleep=clock.sleep)
        # Heartbeats at t=15,30,45,60,75,90 only (not every tick).
        self.assertEqual(out.count(": heartbeat"), 6)

    def test_repo_watcher_heartbeat_only_every_15_seconds(self) -> None:
        from dashboard.core.watcher import RepoWatcher

        clock = _FakeClock()
        watcher = RepoWatcher(Path(self.tmp), poll_interval=1.0, clock=clock)

        async def run() -> int:
            beats = 0
            gen = watcher.event_generator()
            with patch("dashboard.core.watcher.asyncio.sleep", clock.sleep):
                async for chunk in gen:
                    if chunk.startswith(": heartbeat"):
                        beats += 1
                        if beats == 3:
                            break
            await gen.aclose()
            return beats

        self.assertEqual(asyncio.run(run()), 3)
        self.assertEqual(clock.now, 45.0)

    def test_events_endpoint_honours_last_event_id_header(self) -> None:
        from dashboard.app import create_app

        repo = hermetic.make_repo_fixture(prefix="along-test-sse-api-")
        self.addCleanup(shutil.rmtree, repo, True)
        run_id = "run-resume-01"
        events_path = daemon.get_run_events_path(repo, run_id)
        os.makedirs(os.path.dirname(events_path), exist_ok=True)
        with open(events_path, "w", encoding="utf-8") as fh:
            for n in range(3):
                fh.write(json.dumps({"event": "tick", "detail": f"e{n}"}) + "\n")
        daemon.save_run_record(
            repo,
            {"run_id": run_id, "kind": "issue", "target": "t", "slug": "t", "status": "needs-input",
             "events_file": events_path, "stages": []},
        )
        client = _AsgiClient(create_app(Path(repo) / ".along"))
        res = client.get(f"/api/runs/{run_id}/events", headers={"Last-Event-ID": "0"})
        self.assertEqual(res.status_code, 200, res.text)
        ids = [ln for ln in res.text.splitlines() if ln.startswith("id: ")]
        self.assertEqual(ids, ["id: 1", "id: 2"])
        bad = client.get(f"/api/runs/{run_id}/events", headers={"Last-Event-ID": "abc"})
        self.assertEqual(bad.status_code, 400)


if __name__ == "__main__":
    unittest.main()
