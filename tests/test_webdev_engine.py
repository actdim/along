#!/usr/bin/env python3
"""tests/test_webdev_engine.py - Hermetic tests for locators, redaction, origin guard, and capture (REQ-2..REQ-7)."""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "scripts")))

from alongkit.webdev import capture, locators, probes, redact, session, steps


class TestLocatorsAndCoordinates(unittest.TestCase):
    """Unit tests for locator parsing and coordinate safety gating (REQ-2)."""

    def test_describe_locator(self):
        self.assertEqual(locators.describe_locator("button.submit"), "button.submit")
        self.assertEqual(
            locators.describe_locator({"role": "button", "name": "Send"}),
            "{name='Send', role='button'}",
        )

    def test_coordinates_validation_fails_without_allow_coordinates(self):
        step = {"action": "click", "at": {"x": 100, "y": 200}}
        with self.assertRaises(ValueError) as ctx:
            locators.validate_coordinates_allowed(step)
        self.assertIn("allow_coordinates: true", str(ctx.exception))

    def test_coordinates_validation_passes_with_allow_coordinates(self):
        step = {"action": "click", "at": {"x": 100, "y": 200}, "allow_coordinates": True}
        # Must not raise
        locators.validate_coordinates_allowed(step)

    def test_coordinates_validation_rejects_nested_and_raw_xy(self):
        for bad in (
            {"click": {"selector": "#btn", "at": {"x": 10, "y": 20}}},
            {"click": {"x": 10, "y": 20}},
            {"action": "click", "selector": {"x": 10, "y": 20}},
            {"action": "click", "x": 10, "y": 20},
        ):
            with self.assertRaises(ValueError) as ctx:
                locators.validate_coordinates_allowed(bad)
            self.assertIn("allow_coordinates: true", str(ctx.exception))
            allowed = dict(bad, allow_coordinates=True)
            locators.validate_coordinates_allowed(allowed)


class TestRedaction(unittest.TestCase):
    """Unit tests for centralized secret and header redaction (REQ-3, REQ-7)."""

    def setUp(self):
        self.redactor = redact.Redactor(secrets={"API_SECRET": "topsecret_12345"})

    def test_sensitive_headers_redacted(self):
        headers = {
            "Authorization": "Bearer topsecret_12345",
            "Cookie": "session=xyz",
            "User-Agent": "AlongBrowser/1.0",
        }
        cleaned = self.redactor.redact_headers(headers)
        self.assertEqual(cleaned["Authorization"], "[REDACTED]")
        self.assertEqual(cleaned["Cookie"], "[REDACTED]")
        self.assertEqual(cleaned["User-Agent"], "AlongBrowser/1.0")

    def test_secret_text_redacted(self):
        text = "Server responded with token topsecret_12345 for user"
        cleaned = self.redactor.redact_text(text)
        self.assertEqual(cleaned, "Server responded with token ***API_SECRET*** for user")

    def test_recursive_data_redaction(self):
        data = {
            "user": "alice",
            "password": "plain_password_here",
            "nested": {"api_key": "some_key", "count": 5},
        }
        cleaned = self.redactor.redact_data(data)
        self.assertEqual(cleaned["password"], "[REDACTED]")
        self.assertEqual(cleaned["nested"]["api_key"], "[REDACTED]")
        self.assertEqual(cleaned["user"], "alice")


class TestCaptureAndNoiseFiltering(unittest.TestCase):
    """Unit tests for console and network capture with noise filtering (REQ-7)."""

    def test_console_noise_filtering(self):
        harvester = capture.DiagnosticsHarvester(
            console_noise=[r".*\[HMR\].*", r".*DevTools.*"]
        )
        harvester.console_messages.append(
            capture.ConsoleMessage(level="error", text="[HMR] Connection failed to dev server")
        )
        harvester.console_messages.append(
            capture.ConsoleMessage(level="error", text="Real application runtime error: Uncaught TypeError")
        )

        filtered = harvester.filtered_console_errors()
        self.assertEqual(len(filtered), 1)
        self.assertEqual(filtered[0].text, "Real application runtime error: Uncaught TypeError")

    def test_network_noise_filtering(self):
        harvester = capture.DiagnosticsHarvester(
            network_noise=[r".*favicon\.ico.*"]
        )
        harvester.network_records.append(
            capture.NetworkRecord(method="GET", url="http://localhost:5173/favicon.ico", status=404)
        )
        harvester.network_records.append(
            capture.NetworkRecord(method="POST", url="http://localhost:5173/api/data", status=500)
        )

        filtered = harvester.filtered_failed_requests()
        self.assertEqual(len(filtered), 1)
        self.assertEqual(filtered[0].url, "http://localhost:5173/api/data")
        self.assertEqual(filtered[0].status, 500)


class TestOriginGuard(unittest.TestCase):
    """Unit tests for navigation origin allowlist checking (REQ-2)."""

    def test_is_origin_allowed(self):
        allowed = ["http://localhost:5173", "http://127.0.0.1:8000"]
        self.assertTrue(session.is_origin_allowed("http://localhost:5173/dashboard", allowed))
        self.assertTrue(session.is_origin_allowed("http://127.0.0.1:8000/api/users", allowed))
        self.assertTrue(session.is_origin_allowed("about:blank", allowed))

        # Disallowed origins
        self.assertFalse(session.is_origin_allowed("https://accounts.google.com/signin", allowed))
        self.assertFalse(session.is_origin_allowed("http://evil-origin.com/login", allowed))


class TestProbesJsBundle(unittest.TestCase):
    """Unit tests for in-page geometry and spy probe definitions (REQ-6)."""

    def test_probes_script_present_and_has_required_probes(self):
        code = probes.get_probes_script()
        self.assertTrue(len(code) > 100)
        self.assertIn("window.__along_probes__.box", code)
        self.assertIn("window.__along_probes__.above", code)
        self.assertIn("window.__along_probes__.covered_by", code)
        self.assertIn("window.__along_probes__.overflow_x", code)
        self.assertIn("window.__along_probes__.install_spy", code)


class TestSyntheticFixtures(unittest.TestCase):
    """Unit tests for synthetic upload fixture generator (REQ-5)."""

    def test_generate_synthetic_png_fixture(self):
        path = steps.generate_synthetic_fixture(kind="png", size_kb=2)
        try:
            self.assertTrue(os.path.isfile(path))
            size = os.path.getsize(path)
            self.assertGreaterEqual(size, 2048)
            with open(path, "rb") as f:
                header = f.read(8)
            self.assertEqual(header, b"\x89PNG\r\n\x1a\n")
        finally:
            if os.path.isfile(path):
                os.remove(path)


class TestStepValidationAndReservedSessionDir(unittest.TestCase):
    """Verify step validation, wait_for handling, and RESERVED_SESSION_DIRS for webdev."""

    def test_validate_step_rejects_malformed_steps(self):
        for bad in (
            {},
            {"goto:http://127.0.0.1:41999/": None},
            {"screenshot:test.png": None},
            {"unknown_action": "foo"},
            {"action": "bogus"},
            {"goto": ""},
        ):
            with self.assertRaises(ValueError):
                steps.validate_step(bad)

    def test_execute_step_wait_for_and_rejects_unknown(self):
        from alongkit.webdev.runner import SimulatedPage
        page = SimulatedPage()
        old = os.environ.get("ALONG_WEBDEV_HERMETIC")
        os.environ["ALONG_WEBDEV_HERMETIC"] = "1"
        try:
            res = steps.execute_step(page, {"action": "wait_for", "timeout_ms": 50})
            self.assertTrue(res["ok"])
            self.assertEqual(res["action"], "wait_for")
            with self.assertRaises(ValueError):
                steps.execute_step(page, {"bogus:123": None})
        finally:
            if old is None:
                os.environ.pop("ALONG_WEBDEV_HERMETIC", None)
            else:
                os.environ["ALONG_WEBDEV_HERMETIC"] = old

    def test_webdev_dir_is_not_reported_as_orphan_blackboard(self):
        import tempfile
        import shutil
        from alongkit import lifecycle
        from alongkit import session as along_session

        self.assertIn("webdev", along_session.RESERVED_SESSION_DIRS)
        tmp_repo = tempfile.mkdtemp()
        try:
            os.makedirs(os.path.join(tmp_repo, ".along", ".session", "webdev"), exist_ok=True)
            orphans = lifecycle.orphan_blackboards(tmp_repo)
            self.assertEqual(orphans, [])
        finally:
            shutil.rmtree(tmp_repo, ignore_errors=True)


class TestExtendedStepsAndNetworkIdle(unittest.TestCase):
    """Unit tests for scroll, wait_for (DOM/JS/load_state/network_idle), eval.expect, retries, and wait_for_user."""

    def test_resolve_json_path_and_eval_expect(self):
        data = {"overflow": False, "nested": {"count": 3}, "items": [{"id": "C1"}]}
        self.assertEqual(steps.resolve_json_path(data, "$"), (True, data))
        self.assertEqual(steps.resolve_json_path(data, "$.overflow"), (True, False))
        self.assertEqual(steps.resolve_json_path(data, "$.nested.count"), (True, 3))
        self.assertEqual(steps.resolve_json_path(data, "$.items[0].id"), (True, "C1"))
        self.assertEqual(steps.resolve_json_path(data, "$.missing"), (False, None))
        self.assertEqual(steps.resolve_json_path(data, "$.items[9].id"), (False, None))

        class EvalMockPage:
            def evaluate(self, expr):
                return {"overflow": False, "scrolled": True, "count": 5}

        page = EvalMockPage()
        res = steps.execute_step(
            page,
            {
                "eval": {
                    "expr": "() => ({})",
                    "expect": {"$.overflow": False, "$.scrolled": True, "$.count": 5},
                }
            },
        )
        self.assertTrue(res["ok"])

        # Previously ignored custom JSON-path keys must now fail loudly on mismatch or missing path
        with self.assertRaises(AssertionError) as ctx_mismatch:
            steps.execute_step(page, {"action": "eval", "eval": "x", "expect": {"$.scrolled": False}})
        self.assertIn("$.scrolled", str(ctx_mismatch.exception))

        with self.assertRaises(AssertionError) as ctx_missing:
            steps.execute_step(page, {"action": "eval", "eval": "x", "expect": {"$.nonexistent": True}})
        self.assertIn("not found", str(ctx_missing.exception))

    def test_scroll_step_variants_and_validation(self):
        from alongkit.webdev.runner import SimulatedPage

        page = SimulatedPage()
        self.assertTrue(steps.execute_step(page, {"scroll": "text=Footer"})["ok"])
        self.assertTrue(steps.execute_step(page, {"scroll": "bottom"})["ok"])
        self.assertTrue(steps.execute_step(page, {"scroll": {"position": "top", "selector": ".panel"}})["ok"])
        self.assertTrue(steps.execute_step(page, {"scroll": {"delta_y": 300}})["ok"])
        self.assertTrue(steps.execute_step(page, {"scroll_into_view": {"role": "heading", "name": "Overview"}})["ok"])

        for invalid in (
            {"scroll": {}},
            {"scroll": {"position": "diagonal"}},
            {"scroll_into_view": ""},
        ):
            with self.assertRaises(ValueError):
                steps.validate_step(invalid)

    def test_wait_for_modes_and_sse_safe_network_idle(self):
        class FakeReq:
            def __init__(self, url: str, rtype: str = "fetch", headers: dict | None = None):
                self.url = url
                self.resource_type = rtype
                self.headers = headers or {}

        harvester = capture.DiagnosticsHarvester()
        sse_req = FakeReq("http://127.0.0.1:8765/api/events", rtype="eventsource")
        ws_req = FakeReq("ws://127.0.0.1:8765/ws", rtype="websocket")
        fetch_sse_req = FakeReq("http://127.0.0.1:8765/stream", rtype="fetch", headers={"Accept": "text/event-stream"})
        api_req = FakeReq("http://127.0.0.1:8765/api/data", rtype="fetch")

        # Streaming requests must never block network_idle
        harvester._handle_request(sse_req)
        harvester._handle_request(ws_req)
        harvester._handle_request(fetch_sse_req)
        self.assertEqual(harvester.active_inflight_urls(), [])

        # Non-streaming fetch request must be tracked until finished
        harvester._handle_request(api_req)
        self.assertEqual(harvester.active_inflight_urls(), ["http://127.0.0.1:8765/api/data"])

        class DummyPage:
            def wait_for_timeout(self, ms: int) -> None:
                import time
                time.sleep(min(ms, 20) / 1000.0)

        dummy_page = DummyPage()
        old_herm = os.environ.pop("ALONG_WEBDEV_HERMETIC", None)
        try:
            with self.assertRaises(TimeoutError):
                harvester.wait_for_network_idle(dummy_page, idle_ms=30, timeout_ms=80)

            harvester._handle_requestfinished(api_req)
            info = steps.execute_step(
                dummy_page,
                {"wait_for": {"network_idle": True, "idle_ms": 20, "timeout_ms": 500}},
                harvester=harvester,
            )
            self.assertTrue(info["ok"])
            self.assertEqual(info["mode"], "network_idle")
        finally:
            if old_herm is not None:
                os.environ["ALONG_WEBDEV_HERMETIC"] = old_herm

        # Validate state & load_state rejection
        with self.assertRaises(ValueError):
            steps.validate_step({"wait_for": {"selector": "#x", "state": "bogus"}})
        with self.assertRaises(ValueError):
            steps.validate_step({"wait_for": {"load_state": "invalid"}})

    def test_auto_retrying_assert_text_and_visibility(self):
        class DelayedTextLocator:
            def __init__(self):
                self.calls = 0

            def inner_text(self) -> str:
                self.calls += 1
                return "Loading..." if self.calls < 3 else "Loaded: webdev-dashboard-visual-testing"

            def wait_for(self, state: str = "visible", timeout: int = 5000) -> None:
                return None

        loc_inst = DelayedTextLocator()

        class DelayedPage:
            def locator(self, spec):
                return loc_inst

            def wait_for_timeout(self, ms: int) -> None:
                pass

        old_herm = os.environ.pop("ALONG_WEBDEV_HERMETIC", None)
        try:
            page = DelayedPage()
            res = steps.execute_step(
                page,
                {"assert_text": {"selector": "main", "contains": "webdev-dashboard", "timeout_ms": 1000}},
            )
            self.assertTrue(res["ok"])
            self.assertGreaterEqual(loc_inst.calls, 3)

            with self.assertRaises(AssertionError):
                steps.execute_step(
                    page,
                    {"assert_text": {"selector": "main", "contains": "never-appears", "timeout_ms": 60}},
                )
        finally:
            if old_herm is not None:
                os.environ["ALONG_WEBDEV_HERMETIC"] = old_herm

    def test_wait_for_user_refuses_unattended_headless_and_supports_simulation(self):
        class HudMockPage:
            def __init__(self):
                self.confirmed = False
                self.input_val = ""
                self.hud_removed = False

            def evaluate(self, script, arg=None):
                s = str(script)
                if "__along_webdev_hud__" in s and "attachShadow" in s:
                    return True
                if "simulate_fill" in s:
                    self.input_val = "gate"
                    return True
                if "along-continue-btn" in s:
                    self.confirmed = bool(self.input_val)
                    return self.confirmed
                if "capture_val" in s:
                    return {"typed": self.input_val}
                if "if (el) el.remove()" in s:
                    self.hud_removed = True
                    return None
                return None

        old_herm = os.environ.pop("ALONG_WEBDEV_HERMETIC", None)
        try:
            page = HudMockPage()
            # Headless without simulate_js must fail fast
            with self.assertRaises(RuntimeError) as ctx:
                steps.execute_step(page, {"wait_for_user": "Type something"}, headed=False)
            self.assertIn("--headed", str(ctx.exception))

            # Headless WITH simulate_js executes HUD lifecycle cleanly
            res = steps.execute_step(
                page,
                {
                    "wait_for_user": {
                        "message": "Type query",
                        "simulate_js": "() => 'simulate_fill'",
                        "capture_js": "() => 'capture_val'",
                    }
                },
                headed=False,
            )
            self.assertTrue(res["ok"])
            self.assertTrue(res["simulated"])
            self.assertEqual(res["captured"], {"typed": "gate"})
            self.assertTrue(page.hud_removed)
        finally:
            if old_herm is not None:
                os.environ["ALONG_WEBDEV_HERMETIC"] = old_herm

    def test_wait_for_user_evaluates_until_js_without_in_page_eval(self):
        self.assertNotIn("(0, eval)", steps._HUD_INSTALL_JS)

        class CspSafeMockPage:
            def __init__(self):
                self.query_val = ""
                self.condition_met = False
                self.confirmed = False
                self.poll_count = 0
                self.hud_removed = False

            def evaluate(self, script, arg=None):
                s = str(script)
                if "__along_webdev_hud__" in s and "attachShadow" in s:
                    self.condition_met = not bool(arg.get("hasUntilJs"))
                    return True
                if "until_fn" in s:
                    return bool(self.query_val.strip())
                if "window.__along_user_state__.conditionMet" in s:
                    self.condition_met = bool(arg)
                    return None
                if "simulate_set" in s:
                    self.query_val = "webdev"
                    return None
                if "along-continue-btn" in s:
                    if self.condition_met:
                        self.confirmed = True
                    return self.confirmed
                if "window.__along_user_state__.confirmed" in s:
                    self.poll_count += 1
                    if self.poll_count == 2:
                        self.query_val = "gate"
                    if self.poll_count >= 3 and self.condition_met:
                        self.confirmed = True
                    return self.confirmed
                if "Boolean(document.getElementById('__along_webdev_hud__'))" in s:
                    return True
                if "if (el) el.remove()" in s:
                    self.hud_removed = True
                    return None
                return None

            def wait_for_timeout(self, ms):
                pass

        old_herm = os.environ.pop("ALONG_WEBDEV_HERMETIC", None)
        try:
            # 1. Live polling evaluates until_js via page.evaluate (CSP-safe) and enables confirmation
            live_page = CspSafeMockPage()
            live_res = steps.execute_step(
                live_page,
                {
                    "wait_for_user": {
                        "message": "Type query",
                        "until_js": "() => 'until_fn'",
                        "timeout_ms": 5000,
                    }
                },
                headed=True,
            )
            self.assertTrue(live_res["ok"])
            self.assertFalse(live_res["simulated"])
            self.assertTrue(live_page.condition_met)
            self.assertTrue(live_page.hud_removed)

            # 2. simulate_js failing until_js raises AssertionError
            fail_page = CspSafeMockPage()
            with self.assertRaises(AssertionError):
                steps.execute_step(
                    fail_page,
                    {
                        "wait_for_user": {
                            "message": "Type query",
                            "until_js": "() => 'until_fn'",
                            "simulate_js": "() => 'noop'",
                        }
                    },
                    headed=False,
                )

            # 3. simulate_js satisfying until_js passes via CDP conditionMet sync
            pass_page = CspSafeMockPage()
            pass_res = steps.execute_step(
                pass_page,
                {
                    "wait_for_user": {
                        "message": "Type query",
                        "until_js": "() => 'until_fn'",
                        "simulate_js": "() => 'simulate_set'",
                    }
                },
                headed=False,
            )
            self.assertTrue(pass_res["ok"])
            self.assertTrue(pass_res["simulated"])
            self.assertTrue(pass_page.condition_met)
        finally:
            if old_herm is not None:
                os.environ["ALONG_WEBDEV_HERMETIC"] = old_herm

    def test_wait_for_user_dual_mode_truth_table_and_pre_hermetic_validation(self):
        class DualModeHudPage:
            def __init__(self):
                self.simulate_calls = 0
                self.poll_calls = 0
                self.confirmed = False
                self.condition_met = False
                self.hud_removed = False

            def evaluate(self, script, arg=None):
                s = str(script)
                if "__along_webdev_hud__" in s and "attachShadow" in s:
                    self.condition_met = not bool(arg.get("hasUntilJs"))
                    return True
                if "simulate_action" in s:
                    self.simulate_calls += 1
                    self.condition_met = True
                    return True
                if "until_ok" in s:
                    return True
                if "window.__along_user_state__.conditionMet" in s:
                    self.condition_met = bool(arg)
                    return None
                if "along-continue-btn" in s:
                    if self.condition_met:
                        self.confirmed = True
                    return self.confirmed
                if "window.__along_user_state__.confirmed" in s:
                    self.poll_calls += 1
                    if self.poll_calls >= 2:
                        self.confirmed = True
                    return self.confirmed
                if "Boolean(document.getElementById('__along_webdev_hud__'))" in s:
                    return True
                if "if (el) el.remove()" in s:
                    self.hud_removed = True
                    return None
                return None

            def wait_for_timeout(self, ms):
                pass

        dual_step = {
            "wait_for_user": {
                "message": "Interact with UI",
                "until_js": "() => 'until_ok'",
                "simulate_js": "() => 'simulate_action'",
                "timeout_ms": 2000,
            }
        }
        plain_step = {"wait_for_user": {"message": "Interact manually", "timeout_ms": 2000}}

        old_herm = os.environ.pop("ALONG_WEBDEV_HERMETIC", None)
        try:
            # 1. headed=True, simulate=False WITH simulate_js -> ignores simulate_js, waits for human
            p_human = DualModeHudPage()
            res_human = steps.execute_step(p_human, dual_step, headed=True, simulate=False)
            self.assertTrue(res_human["ok"])
            self.assertFalse(res_human["simulated"])
            self.assertEqual(p_human.simulate_calls, 0)
            self.assertGreaterEqual(p_human.poll_calls, 2)
            self.assertTrue(p_human.hud_removed)

            # 2. headed=True, simulate=True WITH simulate_js -> runs simulate_js visibly
            p_hsim = DualModeHudPage()
            res_hsim = steps.execute_step(p_hsim, dual_step, headed=True, simulate=True)
            self.assertTrue(res_hsim["ok"])
            self.assertTrue(res_hsim["simulated"])
            self.assertEqual(p_hsim.simulate_calls, 1)
            self.assertEqual(p_hsim.poll_calls, 0)
            self.assertTrue(p_hsim.hud_removed)

            # 3. headed=False, simulate=False WITH simulate_js -> auto-simulates
            p_headless = DualModeHudPage()
            res_headless = steps.execute_step(p_headless, dual_step, headed=False, simulate=False)
            self.assertTrue(res_headless["ok"])
            self.assertTrue(res_headless["simulated"])
            self.assertEqual(p_headless.simulate_calls, 1)

            # 4. headed=False, simulate=True WITH simulate_js -> auto-simulates
            p_hs = DualModeHudPage()
            res_hs = steps.execute_step(p_hs, dual_step, headed=False, simulate=True)
            self.assertTrue(res_hs["ok"])
            self.assertTrue(res_hs["simulated"])
            self.assertEqual(p_hs.simulate_calls, 1)

            # Without simulate_js: simulate=True fails with ValueError; headed=False fails with RuntimeError
            for h_flag in (True, False):
                with self.assertRaises(ValueError):
                    steps.execute_step(DualModeHudPage(), plain_step, headed=h_flag, simulate=True)
            with self.assertRaises(RuntimeError):
                steps.execute_step(DualModeHudPage(), plain_step, headed=False, simulate=False)

            # Pre-hermetic validation MUST still enforce illegal flag combinations when ALONG_WEBDEV_HERMETIC=1
            os.environ["ALONG_WEBDEV_HERMETIC"] = "1"
            with self.assertRaises(ValueError):
                steps.execute_step(DualModeHudPage(), plain_step, headed=True, simulate=True)
            with self.assertRaises(RuntimeError):
                steps.execute_step(DualModeHudPage(), plain_step, headed=False, simulate=False)
            herm_human = steps.execute_step(DualModeHudPage(), dual_step, headed=True, simulate=False)
            self.assertFalse(herm_human["simulated"])
            herm_sim = steps.execute_step(DualModeHudPage(), dual_step, headed=True, simulate=True)
            self.assertTrue(herm_sim["simulated"])
        finally:
            if old_herm is None:
                os.environ.pop("ALONG_WEBDEV_HERMETIC", None)
            else:
                os.environ["ALONG_WEBDEV_HERMETIC"] = old_herm

    def test_parse_viewport_spec_fluid_and_step_guard(self):
        for preset in ("fluid", "responsive", "window", "none"):
            parsed = session.parse_viewport_spec(preset)
            self.assertIsNone(parsed["viewport"])
            self.assertTrue(parsed["no_viewport"])

        class NoViewportPage:
            def __init__(self):
                self.called = False

            def set_viewport_size(self, vp):
                self.called = True

        page = NoViewportPage()
        res = steps.execute_step(page, {"viewport": "fluid"})
        self.assertTrue(res["ok"])
        self.assertIsNone(res["viewport"])
        self.assertFalse(page.called)

    def test_wait_for_user_raises_webdev_needs_input_error_and_runner_exits_3(self):
        import json
        import shutil
        import tempfile
        from unittest import mock
        from alongkit.webdev import runner

        self.assertEqual(steps.EXIT_NEEDS_INPUT, 3)
        self.assertTrue(issubclass(steps.WebdevNeedsInputError, RuntimeError))

        tmp_repo = tempfile.mkdtemp()
        try:
            os.makedirs(os.path.join(tmp_repo, ".along"), exist_ok=True)
            scenario = {
                "meta": {"issue": "feat--ni-test", "title": "Needs Input Scenario"},
                "checks": [
                    {
                        "id": "C1",
                        "title": "Interactive prompt",
                        "steps": [{"wait_for_user": {"message": "Approve MFA prompt"}}],
                    },
                    {
                        "id": "C2",
                        "title": "Subsequent check",
                        "steps": [{"eval": "1 + 1"}],
                    },
                ],
            }
            with mock.patch.dict(os.environ, {"ALONG_WEBDEV_HERMETIC": "1"}, clear=False):
                code, rep = runner.run_scenario(tmp_repo, scenario, headed=False)
            self.assertEqual(code, 3)
            self.assertEqual(rep["status"], "needs-input")
            self.assertEqual(rep["reason"], "wait_for_user")
            self.assertEqual(rep["check_id"], "C1")
            self.assertEqual(rep["step_index"], 0)
            self.assertEqual(rep["message"], "Approve MFA prompt")
            self.assertEqual(rep["summary"]["needs_input"], 1)
            self.assertEqual(rep["results"][0]["status"], "NEEDS_INPUT")
            self.assertEqual(len(rep["results"]), 1)

            # Autonomous profile also blocks headed wait_for_user without simulate_js
            with mock.patch.dict(
                os.environ,
                {"ALONG_WEBDEV_HERMETIC": "1", "ALONG_PROFILE": "autonomous"},
                clear=False,
            ):
                auto_code, auto_rep = runner.run_scenario(tmp_repo, scenario, headed=True)
            self.assertEqual(auto_code, 3)
            self.assertEqual(auto_rep["status"], "needs-input")
            # JSON serializable
            self.assertEqual(json.loads(json.dumps(auto_rep))["status"], "needs-input")
        finally:
            shutil.rmtree(tmp_repo, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
