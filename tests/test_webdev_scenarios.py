#!/usr/bin/env python3
"""tests/test_webdev_scenarios.py - Hermetic tests for scenario schema, results, evidence, and failure filing."""

from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "scripts")))

import hermetic
import along_webdev
from alongkit import orchestration_profiles, orchestrator, repochecks, textio
from alongkit.webdev import evidence, failures, results, runner, schema


EXTENDED_SCENARIO_EXAMPLE = """
meta: {issue: feat--chat-composer-layout, title: "Composer and player layout pass"}
services: [api, web, cors-static]
auth:
  dev:
    - {goto: "/dev-login"}
    - {click: {role: button, name: "Dev sign-in"}}
    - {wait_for: {url: "/app"}}
defaults:
  origins: ["http://localhost:5173", "http://localhost:8000", "http://localhost:8099"]
  storage: {localStorage: {"app.theme": "system"}}
checks:
  - id: C1
    title: Composer stays above the fixed footer while growing
    ac: AC-3
    matrix: {viewport: [mobile-375x812, mobile-390x844, desktop-1440x900], theme: [light, dark]}
    steps:
      - {use_auth: dev}
      - {goto: "/app/chat"}
      - {fill: {role: textbox, name: "Message"}, value: "one"}
      - {press: "Shift+Enter", repeat: 4}
      - {eval: "above('[data-testid=composer]', 'footer')", expect: {"$": true}}
      - {eval: "covered_by({role: 'button', name: 'Send'})", expect: {"$.self": true}}
      - {eval: "overflow_x()", expect: {"$.overflow": false}}
      - {screenshot: {of: {test_id: composer}}}
  - id: C2
    title: Upload error is shown when the server fails
    steps:
      - {route: {url: "/api/upload", fulfill: {status: 500}}}
      - {upload: {label: "Attach"}, generate: {kind: png, size_kb: 200, name: "a.png"}}
      - {assert_text: {role: alert}, contains: "failed"}
  - id: C3
    title: Media session position reaches the OS flyout
    not_run: "platform-limit:os-media-flyout"
"""


class TestScenarioSchemaValidation(unittest.TestCase):
    """Schema validation tests (REQ-9)."""

    def test_extended_scenario_validates(self):
        data = schema.load_scenario(EXTENDED_SCENARIO_EXAMPLE)
        self.assertEqual(data["meta"]["issue"], "feat--chat-composer-layout")
        self.assertEqual(len(data["checks"]), 3)

    def test_invalid_scenario_missing_meta(self):
        invalid = "checks: [{id: C1, title: test}]"
        with self.assertRaises(ValueError) as ctx:
            schema.load_scenario(invalid)
        self.assertIn("meta", str(ctx.exception))

    def test_scenario_js_fields_preserved(self):
        raw = {
            "meta": {"issue": "feat--js", "title": "JS preserve"},
            "checks": [
                {
                    "id": "C1",
                    "title": "Keep JS literals",
                    "steps": [
                        {"eval": "() => `${x}`"},
                        {"eval": {"expr": "() => `${y}`", "expect": {"$": True}}},
                        {"wait_for": {"js": "window.val === `${x}`"}},
                        {"wait_for": {"expr": "`${x}` === 'ok'"}},
                        {"wait_for": {"function": "() => `${x}`"}},
                        {"expr": "`${x}`"},
                    ],
                }
            ],
        }
        with patch.dict(os.environ, {"x": "REPLACED", "y": "REPLACED"}):
            loaded = schema.load_scenario(raw)
        steps_out = loaded["checks"][0]["steps"]
        self.assertEqual(steps_out[0]["eval"], "() => `${x}`")
        self.assertEqual(steps_out[1]["eval"]["expr"], "() => `${y}`")
        self.assertEqual(steps_out[2]["wait_for"]["js"], "window.val === `${x}`")
        self.assertEqual(steps_out[3]["wait_for"]["expr"], "`${x}` === 'ok'")
        self.assertEqual(steps_out[4]["wait_for"]["function"], "() => `${x}`")
        self.assertEqual(steps_out[5]["expr"], "`${x}`")

    def test_scenario_goto_interpolated(self):
        raw = {
            "meta": {"issue": "feat--goto", "title": "Goto interpolate"},
            "defaults": {"origins": ["${BASE_URL}"]},
            "checks": [
                {
                    "id": "C1",
                    "title": "Interpolate goto",
                    "steps": [{"goto": "${BASE_URL}/home"}],
                }
            ],
        }
        with patch.dict(os.environ, {"BASE_URL": "http://127.0.0.1:9000"}):
            loaded = schema.load_scenario(raw)
        self.assertEqual(loaded["defaults"]["origins"], ["http://127.0.0.1:9000"])
        self.assertEqual(loaded["checks"][0]["steps"][0]["goto"], "http://127.0.0.1:9000/home")


class TestEvidenceAndArtifactIsolation(unittest.TestCase):
    """Artifact directory and untracked exports checks (REQ-8)."""

    def setUp(self):
        self.temp_repo = tempfile.mkdtemp()
        self.state_dir = os.path.join(self.temp_repo, ".along")
        os.makedirs(self.state_dir, exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.temp_repo, ignore_errors=True)

    def test_artifacts_dir_creates_self_ignoring_gitignore(self):
        art_dir = evidence.ensure_artifacts_dir(self.temp_repo)
        gi_path = os.path.join(art_dir, ".gitignore")
        self.assertTrue(os.path.isfile(gi_path))
        with open(gi_path, "r", encoding="utf-8") as f:
            content = f.read()
        self.assertIn("*\n!.gitignore", content)

    def test_deterministic_evidence_filename(self):
        name = evidence.evidence_filename("C1", "mobile-375x812", "dark", "composer", "png")
        self.assertEqual(name, "C1--mobile-375x812--dark--composer.png")

    def test_repochecks_flags_staged_artifacts(self):
        paths = [".along/artifacts/webdev/feat--ui/run-1/shot.png", "src/app.py"]
        findings = repochecks.check_untracked_exports(paths, lambda p: "", {})
        flagged = [f[0] for f in findings]
        self.assertIn(".along/artifacts/webdev/feat--ui/run-1/shot.png", flagged)
        self.assertNotIn("src/app.py", flagged)


class TestResultsMarkdownAndIssueReplace(unittest.TestCase):
    """Result formatting and issue body replacement (REQ-11)."""

    def setUp(self):
        self.temp_repo = tempfile.mkdtemp()
        self.issues_dir = os.path.join(self.temp_repo, ".along", "ISSUES")
        os.makedirs(self.issues_dir, exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.temp_repo, ignore_errors=True)

    def test_format_results_markdown_table(self):
        raw_res = [
            {
                "check_id": "C1",
                "title": "Composer Layout",
                "ac": "AC-1",
                "viewport": "mobile-375x812",
                "theme": "dark",
                "status": "PASS",
                "reason": "",
                "evidence": ["shot.png"],
            }
        ]
        md = results.format_results_markdown("run-100", raw_res)
        self.assertIn("## Browser Verification Results", md)
        self.assertIn("| **C1**: Composer Layout | AC-1 | mobile-375x812 | dark | **PASS** | - | [shot.png](shot.png) |", md)

    def test_update_issue_results_replaces_section(self):
        issue_path = os.path.join(self.issues_dir, "feat--my-feature.md")
        initial_content = (
            "---\nprotocol: along\nslug: my-feature\ntype: feat\nstatus: in-progress\n---\n\n"
            "# Feature Title\n\n"
            "## Browser Verification Results\nOld results table from run-1\n\n"
            "## Acceptance Criteria\n- [ ] AC1\n"
        )
        with open(issue_path, "w", encoding="utf-8") as f:
            f.write(initial_content)

        new_results = "## Browser Verification Results\nNew run results for run-2\n\n"
        ok = results.update_issue_results(self.temp_repo, "my-feature", new_results)
        self.assertTrue(ok)

        with open(issue_path, "r", encoding="utf-8") as f:
            updated = f.read()

        self.assertIn("New run results for run-2", updated)
        self.assertNotIn("Old results table from run-1", updated)
        self.assertIn("## Acceptance Criteria", updated)


class TestFailureFiling(unittest.TestCase):
    """Automated failure filing into bug issues (REQ-11)."""

    def setUp(self):
        self.temp_repo = tempfile.mkdtemp()
        self.issues_dir = os.path.join(self.temp_repo, ".along", "ISSUES")
        os.makedirs(self.issues_dir, exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.temp_repo, ignore_errors=True)

    def test_file_failures_creates_bug_issue(self):
        failed_res = [
            {
                "check_id": "C2",
                "title": "Upload Failure Handling",
                "reason": "Expected alert text 'failed', got '500 Internal Server Error'",
                "steps": [{"action": "click", "selector": "#upload"}],
                "evidence": ["evidence/fail.png"],
            }
        ]
        created = failures.file_failures(self.temp_repo, "feat--chat-upload", failed_res)
        self.assertEqual(len(created), 1)
        created_path = created[0]
        self.assertTrue(os.path.isfile(created_path))
        with open(created_path, "r", encoding="utf-8") as f:
            content = f.read()

        self.assertIn("type: bug", content)
        self.assertIn("related: [feat--chat-upload]", content)
        self.assertIn("Expected alert text 'failed'", content)


class TestScenarioExecutionExitCodes(unittest.TestCase):
    """Hermetic execution runner exit codes (REQ-9)."""

    def setUp(self):
        self.temp_repo = tempfile.mkdtemp()
        self.state_dir = os.path.join(self.temp_repo, ".along")
        os.makedirs(self.state_dir, exist_ok=True)
        os.environ["ALONG_WEBDEV_HERMETIC"] = "1"

    def tearDown(self):
        os.environ.pop("ALONG_WEBDEV_HERMETIC", None)
        shutil.rmtree(self.temp_repo, ignore_errors=True)

    def test_all_pass_returns_zero(self):
        scenario = {
            "meta": {"issue": "feat--test", "title": "Test Pass"},
            "checks": [
                {
                    "id": "C1",
                    "title": "Check 1",
                    "steps": [{"action": "eval", "expr": "1 + 1"}],
                }
            ],
        }
        code, rep = runner.run_scenario(self.temp_repo, scenario)
        self.assertEqual(code, 0)
        self.assertEqual(rep["summary"]["passed"], 1)

    def test_failing_step_returns_one(self):
        scenario = {
            "meta": {"issue": "feat--test", "title": "Test Fail"},
            "checks": [
                {
                    "id": "C1",
                    "title": "Check 1",
                    "steps": [
                        {"action": "click", "selector": "#btn", "at": {"x": 50, "y": 50}}
                    ],
                }
            ],
        }
        code, rep = runner.run_scenario(self.temp_repo, scenario)
        self.assertEqual(code, 1)
        self.assertEqual(rep["summary"]["failed"], 1)
        self.assertIn("Coordinate targeting", rep["results"][0]["reason"])

    def test_schema_error_returns_two(self):
        code, _ = runner.run_scenario(self.temp_repo, "not a valid scenario text")
        self.assertEqual(code, 2)


class TestScenarioValidatorAndTurnkeyFolders(unittest.TestCase):
    """Tests for Playwright-free `along webdev validate --strict` and turnkey scenario folders."""

    def setUp(self):
        self.temp_repo = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.temp_repo, ".along"), exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.temp_repo, ignore_errors=True)

    def _run_validate_cli(self, argv):
        buf = io.StringIO()
        with patch("alongkit.repo.find_repo_root", return_value=self.temp_repo), \
             patch("alongkit.bootstrap.ensure_deps"), \
             patch("alongkit.bootstrap.ensure_runtime") as mock_rt, \
             redirect_stdout(buf):
            code = along_webdev.main(argv)
        mock_rt.assert_not_called()
        return code, buf.getvalue()

    def test_validate_does_not_require_playwright(self):
        self.assertFalse(along_webdev._requires_playwright(argparse.Namespace(subcommand="validate")))
        self.assertTrue(along_webdev._requires_playwright(argparse.Namespace(subcommand="run")))

    def test_strict_validator_catches_empty_steps_unknown_actions_and_coords(self):
        empty_steps_yaml = os.path.join(self.temp_repo, "empty_steps.yaml")
        with open(empty_steps_yaml, "w", encoding="utf-8") as f:
            f.write(
                "meta: {issue: feat--x, title: Empty}\n"
                "checks:\n"
                "  - id: C1\n"
                "    title: Missing steps\n"
                "    steps: []\n"
            )
        # Base mode allows skeleton steps: []
        c_base, out_base = self._run_validate_cli(["validate", empty_steps_yaml, "--json"])
        self.assertEqual(c_base, 0)
        self.assertTrue(json.loads(out_base)["valid"])

        # Strict mode rejects empty steps
        c_strict, out_strict = self._run_validate_cli(["validate", empty_steps_yaml, "--strict", "--json"])
        self.assertEqual(c_strict, 1)
        payload = json.loads(out_strict)
        self.assertFalse(payload["valid"])
        self.assertEqual(payload["checks_count"], 1)
        self.assertTrue(any("non-empty 'steps'" in e for e in payload["errors"]))

        # not_run check is allowed without steps even in strict mode
        not_run_yaml = os.path.join(self.temp_repo, "not_run.yaml")
        with open(not_run_yaml, "w", encoding="utf-8") as f:
            f.write(
                "meta: {issue: feat--x, title: NotRun}\n"
                "checks:\n"
                "  - id: C1\n"
                "    title: Platform limit\n"
                "    not_run: platform-limit:os-media-flyout\n"
            )
        c_nr, out_nr = self._run_validate_cli(["validate", not_run_yaml, "--strict", "--json"])
        self.assertEqual(c_nr, 0)
        self.assertTrue(json.loads(out_nr)["valid"])

        # Unknown step action rejected in strict mode
        bad_action_yaml = os.path.join(self.temp_repo, "bad_action.yaml")
        with open(bad_action_yaml, "w", encoding="utf-8") as f:
            f.write(
                "meta: {issue: feat--x, title: BadAction}\n"
                "checks:\n"
                "  - id: C1\n"
                "    title: Unknown\n"
                "    steps:\n"
                "      - {not_a_step: 123}\n"
            )
        c_bad, out_bad = self._run_validate_cli(["validate", bad_action_yaml, "--strict", "--json"])
        self.assertEqual(c_bad, 1)
        self.assertTrue(any("Unknown or invalid webdev step" in e for e in json.loads(out_bad)["errors"]))

        # Unapproved coordinates rejected, allowed with allow_coordinates: true
        bad_coord_yaml = os.path.join(self.temp_repo, "bad_coord.yaml")
        with open(bad_coord_yaml, "w", encoding="utf-8") as f:
            f.write(
                "meta: {issue: feat--x, title: Coords}\n"
                "checks:\n"
                "  - id: C1\n"
                "    title: Raw coords\n"
                "    steps:\n"
                "      - {click: {x: 10, y: 20}}\n"
            )
        c_coord, out_coord = self._run_validate_cli(["validate", bad_coord_yaml, "--strict", "--json"])
        self.assertEqual(c_coord, 1)
        self.assertTrue(any("allow_coordinates: true" in e for e in json.loads(out_coord)["errors"]))

        good_coord_yaml = os.path.join(self.temp_repo, "good_coord.yaml")
        with open(good_coord_yaml, "w", encoding="utf-8") as f:
            f.write(
                "meta: {issue: feat--x, title: CoordsAllowed}\n"
                "checks:\n"
                "  - id: C1\n"
                "    title: Explicit coords\n"
                "    steps:\n"
                "      - {click: {x: 10, y: 20}, allow_coordinates: true}\n"
            )
        c_gc, _ = self._run_validate_cli(["validate", good_coord_yaml, "--strict", "--json"])
        self.assertEqual(c_gc, 0)

    def test_validate_missing_and_malformed_files_exit_two(self):
        c_miss, out_miss = self._run_validate_cli(["validate", os.path.join(self.temp_repo, "nope.yaml"), "--json"])
        self.assertEqual(c_miss, 2)
        self.assertFalse(json.loads(out_miss)["valid"])

        broken_yaml = os.path.join(self.temp_repo, "broken.yaml")
        with open(broken_yaml, "w", encoding="utf-8") as f:
            f.write("meta: [\n  unclosed\n")
        c_parse, out_parse = self._run_validate_cli(["validate", broken_yaml, "--json"])
        self.assertEqual(c_parse, 2)
        self.assertFalse(json.loads(out_parse)["valid"])

    def test_fixtures_webdev_contains_only_four_mock_servers(self):
        repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        fixtures_dir = os.path.join(repo_root, "tests", "fixtures", "webdev")
        entries = sorted(name for name in os.listdir(fixtures_dir) if name != "__pycache__")
        self.assertEqual(
            entries,
            ["crash_service.py", "fatal_service.py", "good_service.py", "noise_service.py"],
        )

    def test_turnkey_webdev_folders_validate_strictly_and_run_hermetically(self):
        repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        smoke_dir = os.path.join(repo_root, "tests", "webdev", "dashboard-visual-smoke")
        hud_dir = os.path.join(repo_root, "tests", "webdev", "dashboard-interactive-hud")

        for req_path in (
            os.path.join(smoke_dir, "checklist.md"),
            os.path.join(smoke_dir, "pipeline.yaml"),
            os.path.join(smoke_dir, "scenario.yaml"),
            os.path.join(smoke_dir, "compile.ps1"),
            os.path.join(smoke_dir, "run.ps1"),
            os.path.join(hud_dir, "scenario.yaml"),
            os.path.join(hud_dir, "run.ps1"),
        ):
            self.assertTrue(os.path.isfile(req_path), f"Missing turnkey asset: {req_path}")

        class DashboardSimulatedLocator(runner.SimulatedLocator):
            def inner_text(self) -> str:
                return "webdev WebDev & Browser Execution Substrate"

        class DashboardSimulatedPage(runner.SimulatedPage):
            def locator(self, spec, **kw):
                return DashboardSimulatedLocator(spec)

            def evaluate(self, expr: str, *args, **kw):
                text = str(expr)
                if "tabCount" in text:
                    return {"overflow": False, "tabCount": 5}
                if "hasQuery" in text:
                    return {"hasQuery": True, "overflow": False}
                if "overflow" in text:
                    return {"overflow": False}
                return super().evaluate(expr, *args, **kw)

        for scen_path, expected_passed in (
            (os.path.join(smoke_dir, "scenario.yaml"), 2),
            (os.path.join(hud_dir, "scenario.yaml"), 1),
        ):
            code, out = self._run_validate_cli(["validate", scen_path, "--strict", "--json"])
            self.assertEqual(code, 0, out)
            self.assertTrue(json.loads(out)["valid"])

            # Verify hermetic execution against DashboardSimulatedPage using temp_repo (zero writes to repo)
            old_herm = os.environ.get("ALONG_WEBDEV_HERMETIC")
            orig_cwd = os.getcwd()
            os.environ["ALONG_WEBDEV_HERMETIC"] = "1"
            os.chdir(self.temp_repo)
            try:
                loaded = schema.load_scenario(scen_path, repo_root=self.temp_repo, strict=True)
                self.assertTrue(
                    any("http://127.0.0.1:8765" in o for o in loaded["defaults"]["origins"])
                )
                with patch("alongkit.webdev.runner.SimulatedPage", DashboardSimulatedPage):
                    rc, rep = runner.run_scenario(self.temp_repo, loaded)
                self.assertEqual(rc, 0, rep)
                self.assertEqual(rep["summary"]["passed"], expected_passed)
            finally:
                os.chdir(orig_cwd)
                if old_herm is None:
                    os.environ.pop("ALONG_WEBDEV_HERMETIC", None)
                else:
                    os.environ["ALONG_WEBDEV_HERMETIC"] = old_herm

        # Verify pipeline.yaml loads with model=None when ALONG_OPENCODE_MODEL is unset and dry-runs routed through inference.default
        from alongkit import hostconfig
        home = hermetic.along_home(self)
        textio.write_text(
            os.path.join(home, "config.yaml"),
            "\n".join([
                "version: 1",
                "inference:",
                "  default: local-a",
                "  endpoints:",
                "    local-a:",
                "      base_url: http://127.0.0.1:9",
                "      model: m-local",
                "      context: 8192",
                "      apis: [anthropic-messages, openai-responses, openai-chat]",
            ]) + "\n",
            newline="\n",
        )
        hostconfig.clear_cache()
        pipe_path = os.path.join(smoke_dir, "pipeline.yaml")
        isolated_pipe = os.path.join(self.temp_repo, "pipeline.yaml")
        shutil.copy2(pipe_path, isolated_pipe)
        # The agent stage needs the along-webdev skill: bring the repository's copy, so it
        # resolves from the temp repo whatever the home directory holds.
        # [bug--webdev-turnkey-test-home-dependent]
        skill_dst = os.path.join(self.temp_repo, "skills", "along-webdev")
        os.makedirs(skill_dst, exist_ok=True)
        shutil.copy2(os.path.join(repo_root, "skills", "along-webdev", "SKILL.md"), skill_dst)
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ALONG_OPENCODE_MODEL", None)
            os.environ.pop("ALONG_PIPELINE_RUNTIME", None)
            cfg = orchestration_profiles.load_pipeline_config(isolated_pipe, repo_root=self.temp_repo)
            self.assertEqual([s["id"] for s in cfg["stages"]], ["compile-skeleton", "synthesize-scenario"])
            self.assertIsNone(cfg["defaults"]["model"])
            self.assertIsNone(cfg["stages"][1]["model"])
            dry_res = orchestrator.run_pipeline_orchestration(
                isolated_pipe,
                repo_root=self.temp_repo,
                overrides={"runtime": "opencode"},
                dry_run=True,
                transport="oneshot",
            )
            self.assertEqual(dry_res["status"], "dry-run", dry_res)
            self.assertEqual(len(dry_res["stages"]), 2)
            cmd = dry_res["stages"][1]["command"]
            self.assertIn("-m", cmd)
            self.assertEqual(cmd[cmd.index("-m") + 1], "along-local/m-local")


if __name__ == "__main__":
    unittest.main()
