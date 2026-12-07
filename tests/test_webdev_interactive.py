#!/usr/bin/env python3
"""tests.test_webdev_interactive - Unit tests for webdev interactive session and checklists (REQ-10)."""

import json
import os
import shutil
import tempfile
import unittest

from alongkit.webdev import checklist, daemon, runner, schema


SAMPLE_CHECKLIST_MD = """# Verification Checklist

Some introductory remarks.

## Browser Verification

- [ ] C1: on 375x812 the composer stays above the fixed footer (AC-1)
- [ ] C2: [AC-2] dark theme switch applies immediately
- [ ] C3: error banner is displayed when network drops
"""


class TestChecklistCompiler(unittest.TestCase):
    """Checklist markdown parser and compiler tests (REQ-10)."""

    def setUp(self):
        self.temp_repo = tempfile.mkdtemp()
        self.issues_dir = os.path.join(self.temp_repo, ".along", "ISSUES")
        os.makedirs(self.issues_dir, exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.temp_repo, ignore_errors=True)

    def test_parse_checklist_markdown(self):
        items = checklist.parse_checklist_markdown(SAMPLE_CHECKLIST_MD)
        self.assertEqual(len(items), 3)

        self.assertEqual(items[0]["id"], "C1")
        self.assertEqual(items[0]["ac"], "AC-1")
        self.assertEqual(items[0]["viewport_hint"], "mobile-375x812")

        self.assertEqual(items[1]["id"], "C2")
        self.assertEqual(items[1]["ac"], "AC-2")
        self.assertEqual(items[1]["theme_hint"], "dark")

        self.assertEqual(items[2]["id"], "C3")
        self.assertIsNone(items[2]["ac"])

    def test_compile_checklist_from_file_and_uncompiled_status(self):
        chk_file = os.path.join(self.temp_repo, "checklist.md")
        with open(chk_file, "w", encoding="utf-8") as f:
            f.write(SAMPLE_CHECKLIST_MD)

        out_scenario = os.path.join(self.temp_repo, "compiled_scenario.yaml")
        scenario_data = checklist.compile_checklist(self.temp_repo, chk_file, output_path=out_scenario)

        self.assertTrue(os.path.isfile(out_scenario))
        with open(out_scenario, "r", encoding="utf-8") as fh:
            out_text = fh.read()
        self.assertIn("# Validate: along webdev validate ", out_text)
        self.assertIn("--strict", out_text)
        self.assertIn("# Run:      along webdev run ", out_text)
        self.assertEqual(len(scenario_data["checks"]), 3)
        self.assertEqual(scenario_data["checks"][0]["steps"], [])

        # Schema validates compiled scenario
        validated = schema.load_scenario(out_scenario)
        self.assertEqual(len(validated["checks"]), 3)

        # Running compiled scenario without filled steps marks checks as NOT RUN not-compiled
        os.environ["ALONG_WEBDEV_HERMETIC"] = "1"
        try:
            exit_code, rep = runner.run_scenario(self.temp_repo, out_scenario)
            self.assertEqual(exit_code, 0)
            for res in rep["results"]:
                self.assertEqual(res["status"], "NOT RUN")
                self.assertEqual(res["reason"], "not-compiled")
        finally:
            os.environ.pop("ALONG_WEBDEV_HERMETIC", None)

    def test_compile_checklist_from_issue_section(self):
        issue_path = os.path.join(self.issues_dir, "feat--chat-ui.md")
        issue_content = (
            "---\nprotocol: along\nslug: chat-ui\ntype: feat\nstatus: in-progress\n---\n\n"
            "# Chat UI Feature\n\n"
            "## Browser Verification\n"
            "- [ ] C1: composer expands smoothly (AC-1)\n"
            "- [ ] C2: attachments list displays chips\n"
        )
        with open(issue_path, "w", encoding="utf-8") as f:
            f.write(issue_content)

        scenario_data = checklist.compile_checklist(self.temp_repo, "chat-ui")
        self.assertEqual(scenario_data["meta"]["issue"], "chat-ui")
        self.assertEqual(len(scenario_data["checks"]), 2)
        self.assertEqual(scenario_data["checks"][0]["id"], "C1")
        self.assertEqual(scenario_data["checks"][0]["ac"], "AC-1")

    def test_compile_checklist_uses_project_origins_and_emits_skeleton(self):
        webdev_cfg = os.path.join(self.temp_repo, ".along", "webdev.yaml")
        with open(webdev_cfg, "w", encoding="utf-8") as f:
            f.write(
                "defaults:\n"
                "  origins:\n"
                "    - http://localhost:35173\n"
                "  viewport: desktop-1440x900\n"
            )
        chk_file = os.path.join(self.temp_repo, "actionable.md")
        with open(chk_file, "w", encoding="utf-8") as f:
            f.write(
                "## Browser Verification\n"
                "- [ ] C1: Open /inbox at 375x812, check layout and screenshot (AC-1)\n"
                "- [ ] C2: Open /settings and verify .panel is visible\n"
            )

        scenario_data = checklist.compile_checklist(self.temp_repo, chk_file)
        self.assertEqual(scenario_data["defaults"]["origins"], ["http://localhost:35173"])
        self.assertEqual(scenario_data["checks"][0]["matrix"]["viewport"], ["mobile-375x812"])
        self.assertEqual(scenario_data["checks"][0]["steps"], [])
        self.assertEqual(scenario_data["checks"][1]["steps"], [])


class TestInteractiveSessionDaemon(unittest.TestCase):
    """Hermetic tests for interactive session daemon and transcript recorder (REQ-10)."""

    def setUp(self):
        self.temp_repo = tempfile.mkdtemp()
        self.sdir = os.path.join(self.temp_repo, ".along")
        os.makedirs(self.sdir, exist_ok=True)
        os.environ["ALONG_WEBDEV_HERMETIC"] = "1"

    def tearDown(self):
        daemon.session_stop(self.temp_repo)
        shutil.rmtree(self.temp_repo, ignore_errors=True)
        os.environ.pop("ALONG_WEBDEV_HERMETIC", None)

    def test_daemon_lifecycle_token_auth_and_recording(self):
        # 1. Start daemon
        start_res = daemon.session_start(self.temp_repo, issue_key="test-feature")
        self.assertTrue(start_res["ok"])
        sess_info = daemon.read_session_info(self.temp_repo)
        self.assertIsNotNone(sess_info)
        port = sess_info["port"]
        token = sess_info["token"]
        self.assertTrue(port > 0)
        self.assertEqual(len(token), 32)

        # 2. Check status via helper
        status_res = daemon.session_status(self.temp_repo)
        self.assertTrue(status_res["ok"])
        self.assertTrue(status_res["alive"])
        self.assertEqual(status_res["steps_count"], 0)

        # 3. Unauthorized access rejection
        import urllib.request
        req_unauth = urllib.request.Request(f"http://127.0.0.1:{port}/status")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req_unauth)
        self.assertEqual(ctx.exception.code, 401)

        # 4. Execute single step
        step1 = {"goto": "/login"}
        step_res = daemon.session_step(self.temp_repo, step1)
        self.assertTrue(step_res["ok"])
        self.assertEqual(step_res["transcript_index"], 0)

        # 5. Execute batch of steps
        batch = [
            {"fill": {"role": "textbox", "name": "Username"}, "value": "alice"},
            {"click": {"role": "button", "name": "Submit"}},
            {"wait_for": {"url": "/home"}},
            {"screenshot": {"out": "home.png"}},
        ]
        batch_res = daemon.session_batch(self.temp_repo, batch)
        self.assertTrue(batch_res["ok"])
        self.assertEqual(batch_res["executed_count"], 4)
        self.assertEqual(batch_res["transcript_count"], 5)

        # 6. Save transcript to scenario YAML
        out_yaml = os.path.join(self.temp_repo, "recorded_scenario.yaml")
        save_res = daemon.session_save(self.temp_repo, out_yaml, title="Alice Login Flow")
        self.assertTrue(save_res["ok"])
        self.assertEqual(save_res["steps_count"], 5)
        self.assertTrue(os.path.isfile(out_yaml))

        # Validate scenario format
        loaded = schema.load_scenario(out_yaml)
        self.assertEqual(loaded["meta"]["issue"], "test-feature")
        self.assertEqual(loaded["meta"]["title"], "Alice Login Flow")
        self.assertEqual(len(loaded["checks"][0]["steps"]), 5)

        # 7. Stop daemon
        stop_res = daemon.session_stop(self.temp_repo)
        self.assertTrue(stop_res["ok"])
        self.assertIsNone(daemon.read_session_info(self.temp_repo))

    def test_create_browser_session_reuses_existing_page(self):
        from unittest.mock import MagicMock, patch
        from alongkit.webdev import session

        mock_bp = MagicMock()
        mock_pw = MagicMock()
        mock_b_inst = MagicMock()
        mock_ctx = MagicMock()
        mock_existing_page = MagicMock()
        mock_ctx.pages = [mock_existing_page]
        mock_b_inst.contexts = [mock_ctx]

        with patch("alongkit.webdev.browser.launch_cft", return_value=mock_bp) as p_launch, \
             patch("alongkit.webdev.browser.connect_playwright", return_value=(mock_pw, mock_b_inst)) as p_conn:
            bp, (pw, page) = session.create_browser_session(self.temp_repo, headed=True, allowed_origins=["http://localhost:3000"])
            self.assertEqual(bp, mock_bp)
            self.assertEqual(pw, mock_pw)
            self.assertEqual(page, mock_existing_page)
            mock_b_inst.new_page.assert_not_called()
            p_launch.assert_called_once_with(headless=False, repo_root=self.temp_repo)
            p_conn.assert_called_once_with(mock_bp)

    def test_create_browser_session_fallback_new_page(self):
        from unittest.mock import MagicMock, patch
        from alongkit.webdev import session

        mock_bp = MagicMock()
        mock_pw = MagicMock()
        mock_b_inst = MagicMock()
        mock_b_inst.contexts = []
        mock_fallback_page = MagicMock()
        mock_b_inst.new_page.return_value = mock_fallback_page

        with patch("alongkit.webdev.browser.launch_cft", return_value=mock_bp), \
             patch("alongkit.webdev.browser.connect_playwright", return_value=(mock_pw, mock_b_inst)):
            bp, (pw, page) = session.create_browser_session(self.temp_repo, headed=False)
            self.assertEqual(page, mock_fallback_page)
            mock_b_inst.new_page.assert_called_once()

    def test_normalize_step_payload(self):
        # 1. Standard dict
        self.assertEqual(daemon.normalize_step_payload({"goto": "/home"}), {"goto": "/home"})

        # 2. cmd.exe split args with single quotes
        cmd_tokens = ["'{\"goto\":", "https://www.google.com}'"]
        parsed = daemon.normalize_step_payload(cmd_tokens)
        self.assertEqual(parsed, {"goto": "https://www.google.com"})

        # 3. Outer quotes wrapped string
        self.assertEqual(daemon.normalize_step_payload("'{\"click\": \"button\"}'"), {"click": "button"})

        # 4. Key=value shorthand
        self.assertEqual(daemon.normalize_step_payload("goto=https://example.com"), {"goto": "https://example.com"})

        # 5. File reference
        step_file = os.path.join(self.temp_repo, "step.json")
        with open(step_file, "w", encoding="utf-8") as f:
            f.write('{"fill": {"locator": "input", "text": "hello"}}')
        self.assertEqual(
            daemon.normalize_step_payload(f"@{step_file}"),
            {"fill": {"locator": "input", "text": "hello"}}
        )

        # 6. Malformed colon strings must be rejected (never silently accepted)
        for malformed in ("goto:http://127.0.0.1:41999/", "screenshot:test.png"):
            with self.assertRaises(ValueError):
                daemon.normalize_step_payload(malformed)

    def test_daemon_rejects_invalid_step_without_recording(self):
        daemon.session_start(self.temp_repo, issue_key="invalid-step-test")
        res = daemon.session_step(self.temp_repo, {"goto:http://127.0.0.1:41999/": None})
        self.assertFalse(res["ok"])
        self.assertIn("Unknown or invalid webdev step", res.get("error", ""))
        st = daemon.session_status(self.temp_repo)
        self.assertEqual(st["steps_count"], 0)

    def test_normalize_batch_payload(self):
        # 1. Pre-parsed dict list
        self.assertEqual(daemon.normalize_batch_payload([{"goto": "/a"}, {"click": "#b"}]), [{"goto": "/a"}, {"click": "#b"}])

        # 2. JSON array string
        self.assertEqual(daemon.normalize_batch_payload('[{"goto": "/a"}, {"click": "#b"}]'), [{"goto": "/a"}, {"click": "#b"}])

        # 3. File reference
        batch_file = os.path.join(self.temp_repo, "batch.json")
        with open(batch_file, "w", encoding="utf-8") as f:
            f.write('[{"goto": "/test"}]')
        self.assertEqual(daemon.normalize_batch_payload(f"@{batch_file}"), [{"goto": "/test"}])

    def test_run_scenario_closes_startup_pages_and_honors_fluid_viewport(self):
        from unittest.mock import MagicMock, patch

        mock_bp = MagicMock()
        mock_bp.__enter__.return_value = mock_bp
        mock_bp.__exit__.return_value = None
        mock_pw = MagicMock()
        mock_b_inst = MagicMock()

        startup_page = MagicMock()
        startup_ctx = MagicMock()
        startup_ctx.pages = [startup_page]
        mock_b_inst.contexts = [startup_ctx]

        scenario_ctx = MagicMock()
        scenario_page = MagicMock()
        scenario_ctx.new_page.return_value = scenario_page
        mock_b_inst.new_context.return_value = scenario_ctx

        scenario_spec = {
            "meta": {"issue": "test-fluid", "title": "Fluid Single Window Check"},
            "defaults": {"viewport": "fluid", "theme": "light"},
            "checks": [
                {
                    "id": "C1",
                    "title": "Single window fluid check",
                    "steps": [{"goto": "http://127.0.0.1:8765/"}],
                }
            ],
        }

        old_herm = os.environ.pop("ALONG_WEBDEV_HERMETIC", None)
        try:
            with patch("alongkit.webdev.browser.launch_cft", return_value=mock_bp), \
                 patch("alongkit.webdev.browser.connect_playwright", return_value=(mock_pw, mock_b_inst)):
                exit_code, report = runner.run_scenario(self.temp_repo, scenario_spec, headed=True)

            self.assertEqual(exit_code, 0)
            self.assertEqual(report["summary"]["passed"], 1)
            startup_page.close.assert_called_once()
            ctx_kwargs = mock_b_inst.new_context.call_args.kwargs
            self.assertTrue(ctx_kwargs.get("no_viewport"))
            self.assertNotIn("viewport", ctx_kwargs)
        finally:
            if old_herm is not None:
                os.environ["ALONG_WEBDEV_HERMETIC"] = old_herm

    def test_run_scenario_selectively_tears_down_newly_started_services(self):
        from unittest.mock import patch

        scenario_base = {
            "meta": {"issue": "feat--svc-teardown", "title": "Service Teardown"},
            "services": ["pre_svc", "attached_svc", "new_svc"],
            "checks": [
                {
                    "id": "C1",
                    "title": "Passing eval",
                    "steps": [{"eval": "1 + 1"}],
                }
            ],
        }

        state_store = {
            "pre_svc": {"state": "running", "pid": 1001, "started_by_along": True, "attached": False},
            "attached_svc": {"state": "attached", "pid": None, "started_by_along": False, "attached": True},
        }
        down_calls = []

        def fake_load_state(_root):
            return dict(state_store)

        def fake_is_alive(pid):
            return pid in (1001, 2002)

        def fake_serve_up(_root, service_names=None):
            state_store["new_svc"] = {
                "state": "running",
                "pid": 2002,
                "started_by_along": True,
                "attached": False,
            }
            return {"ok": True, "services": state_store}

        def fake_serve_down(_root, service_names=None):
            down_calls.append(list(service_names or []))
            return {n: "stopped" for n in (service_names or [])}

        with patch("alongkit.webdev.services.load_services_state", side_effect=fake_load_state), \
             patch("alongkit.webdev.services.is_pid_alive", side_effect=fake_is_alive), \
             patch("alongkit.webdev.services.serve_up", side_effect=fake_serve_up), \
             patch("alongkit.webdev.services.serve_down", side_effect=fake_serve_down):
            code, _ = runner.run_scenario(self.temp_repo, scenario_base, simulate=True)

        self.assertEqual(code, 0)
        self.assertEqual(down_calls, [["new_svc"]])

    def test_run_scenario_tears_down_on_step_failure_and_partial_serve_up_failure(self):
        from unittest.mock import patch

        # 1. Step failure (coordinate violation) still stops newly started service
        failing_scenario = {
            "meta": {"issue": "feat--svc-teardown-fail", "title": "Fail Teardown"},
            "services": ["svc_a"],
            "checks": [
                {
                    "id": "C1",
                    "title": "Failing step",
                    "steps": [{"action": "click", "selector": "#btn", "at": {"x": 5, "y": 5}}],
                }
            ],
        }
        state_a = {}
        down_a = []

        def fake_up_a(_root, service_names=None):
            state_a["svc_a"] = {"state": "running", "pid": 3003, "started_by_along": True, "attached": False}

        def fake_down_a(_root, service_names=None):
            down_a.append(list(service_names or []))

        with patch("alongkit.webdev.services.load_services_state", side_effect=lambda _r: dict(state_a)), \
             patch("alongkit.webdev.services.is_pid_alive", return_value=True), \
             patch("alongkit.webdev.services.serve_up", side_effect=fake_up_a), \
             patch("alongkit.webdev.services.serve_down", side_effect=fake_down_a):
            code, rep = runner.run_scenario(self.temp_repo, failing_scenario)

        self.assertEqual(code, 1)
        self.assertEqual(rep["summary"]["failed"], 1)
        self.assertEqual(down_a, [["svc_a"]])

        # 2. Partial serve_up failure (svc1 started, svc2 raised RuntimeError) still tears down svc1
        partial_scenario = {
            "meta": {"issue": "feat--svc-partial", "title": "Partial Serve Up"},
            "services": ["svc1", "svc2"],
            "checks": [{"id": "C1", "title": "Pass", "steps": [{"eval": "1 + 1"}]}],
        }
        state_b = {}
        down_b = []

        def fake_up_partial(_root, service_names=None):
            state_b["svc1"] = {"state": "running", "pid": 4004, "started_by_along": True, "attached": False}
            raise RuntimeError("svc2 failed readiness probe")

        def fake_down_b(_root, service_names=None):
            down_b.append(list(service_names or []))

        with patch("alongkit.webdev.services.load_services_state", side_effect=lambda _r: dict(state_b)), \
             patch("alongkit.webdev.services.is_pid_alive", return_value=True), \
             patch("alongkit.webdev.services.serve_up", side_effect=fake_up_partial), \
             patch("alongkit.webdev.services.serve_down", side_effect=fake_down_b):
            runner.run_scenario(self.temp_repo, partial_scenario)

        self.assertEqual(down_b, [["svc1"]])

    def test_run_scenario_forwards_simulate_flag_to_execute_step(self):
        from unittest.mock import patch

        scenario = {
            "meta": {"issue": "feat--sim-forward", "title": "Simulate Flag Forwarding"},
            "checks": [
                {
                    "id": "C1",
                    "title": "Wait user simulated",
                    "steps": [
                        {
                            "wait_for_user": {
                                "message": "Filter items",
                                "simulate_js": "() => true",
                            }
                        }
                    ],
                }
            ],
        }
        seen_kwargs = []
        orig_execute = runner.steps.execute_step

        def spy_execute(page, step_obj, **kwargs):
            seen_kwargs.append(kwargs)
            return orig_execute(page, step_obj, **kwargs)

        with patch.object(runner.steps, "execute_step", side_effect=spy_execute):
            code, _ = runner.run_scenario(self.temp_repo, scenario, headed=True, simulate=True)

        self.assertEqual(code, 0)
        self.assertEqual(len(seen_kwargs), 1)
        self.assertTrue(seen_kwargs[0]["headed"])
        self.assertTrue(seen_kwargs[0]["simulate"])



if __name__ == "__main__":
    unittest.main()
