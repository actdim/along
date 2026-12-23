#!/usr/bin/env python3
"""tests/test_webdev_orchestrator_e2e.py - Hermetic E2E tests for shipped pipeline templates, rework loops, and needs-input handoffs."""

from __future__ import annotations

import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

if not os.environ.get("ALONG_TEST_RUNNER"):
    raise SystemExit(
        "[Error] Tests must not be run directly or via standard test commands (unittest/pytest).\n"
        "To run tests with automatically resolved dependencies, use the official project entry point:\n"
        "    python .along/scripts/test.py"
    )

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(TESTS_DIR)
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import hermetic
from alongkit import handoff, lifecycle, orchestration_profiles, orchestrator, session, textio
from alongkit.commands.orchestrator import handle_orchestrate_command
from alongkit.runner import BaseRunner, RunResult


def _which_runtime_stub(name, *args, **kwargs):
    """`shutil.which` stand-in: runtime binaries resolve to a fake path, but `along` does not.

    A global `along` on the host would otherwise keep shell stages (`along webdev ...`) off the
    in-repo `along_exec.py`; CI installs no global Along, so the stub must not invent one.
    """
    if os.path.splitext(os.path.basename(str(name)))[0].lower() == "along":
        return None
    return f"/mock/{name}"


class E2EWebDevScriptedRunner(BaseRunner):
    """Hermetic scripted runner for E2E webdev-verify and team-loop pipeline scenarios."""

    def __init__(self, script_fn, **kwargs):
        kwargs.pop("runtime", None)
        super().__init__(**kwargs)
        self._script_fn = script_fn

    def execute_run(
        self,
        brief: str,
        role: str = "implementer",
        model: str | None = None,
        timeout: int | None = None,
        step: int | None = None,
        run_id: str | None = None,
        handoff_note: str | None = None,
        dry_run: bool | None = None,
        effort: str | None = None,
    ) -> dict:
        eff_model = model if model is not None else self.model
        eff_effort = effort if effort is not None else self.effort
        is_dry = self.dry_run if dry_run is None else bool(dry_run)
        if is_dry:
            rec = {
                "run_id": self.run_id,
                "role": role,
                "runtime": self.runtime,
                "model": eff_model,
                "effort": eff_effort,
                "outcome": "done",
                "exit_code": 0,
                "command": ["mock-cli", "--model", str(eff_model or "")],
                "text": "",
            }
            self.last_result = RunResult(
                run_id=self.run_id,
                outcome="done",
                exit_code=0,
                stdout=json.dumps(rec),
                text="",
                record=rec,
            )
            return rec

        res = self._script_fn(
            runner=self,
            brief=brief,
            role=role,
            model=eff_model,
            effort=eff_effort,
            step=step,
        )
        outcome = res.get("outcome", "done")
        exit_code = int(res.get("exit_code", 0 if outcome == "done" else 1))
        text_val = str(res.get("text", ""))
        stderr_val = str(res.get("stderr", ""))
        rec = {
            "run_id": self.run_id,
            "role": role,
            "runtime": self.runtime,
            "model": eff_model,
            "effort": eff_effort,
            "outcome": outcome,
            "exit_code": exit_code,
            "changed_files": list(res.get("changed_files") or []),
            "text": text_val,
        }
        self.last_result = RunResult(
            run_id=self.run_id,
            outcome=outcome,
            exit_code=exit_code,
            stdout=text_val,
            stderr=stderr_val,
            text=text_val,
            record=rec,
        )
        return rec


class TestWebDevOrchestratorE2E(unittest.TestCase):
    """Verify REQ-1, REQ-2, REQ-3 end-to-end across shipped templates and WebDev CLI."""

    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-test-webdev-e2e-")
        skill_dir = os.path.join(self.repo, "skills", "along-webdev")
        os.makedirs(skill_dir, exist_ok=True)
        textio.write_text(
            os.path.join(skill_dir, "SKILL.md"),
            "# Along WebDev Skill\nUse strict declarative YAML scenarios.\n",
            newline="\n",
        )
        self.checklist_path = os.path.join(self.repo, "checklist.md")
        textio.write_text(
            self.checklist_path,
            (
                "# Feature UI Verification\n\n"
                "## Browser Verification\n"
                "- [ ] C1: Verify dashboard panel renders without errors (AC-1)\n"
            ),
            newline="\n",
        )

    def tearDown(self) -> None:
        shutil.rmtree(self.repo, ignore_errors=True)

    def _run_cli_pipeline(self, argv: list[str]) -> tuple[int, dict]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = handle_orchestrate_command(self.repo, ["pipeline", *argv])
        return rc, json.loads(buf.getvalue())

    def test_shipped_templates_cli_list_dry_run_and_alias_parity(self) -> None:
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
        list_buf = io.StringIO()
        with redirect_stdout(list_buf):
            rc_list = handle_orchestrate_command(self.repo, ["pipeline", "--list", "--json"])
        self.assertEqual(rc_list, 0)
        listed = json.loads(list_buf.getvalue())["pipelines"]
        self.assertIn("webdev-verify", listed)
        self.assertIn("webdev-compile-and-verify", listed)
        self.assertIn("team-loop", listed)

        rc_a, dry_a = self._run_cli_pipeline([
            "webdev-verify",
            "--set", "input=checklist.md",
            "--set", "out=testing/out.yaml",
            "--runtime", "opencode",
            "--model", "DeepSeek-A",
            "--effort", "medium",
            "--dry-run",
            "--json",
        ])
        rc_b, dry_b = self._run_cli_pipeline([
            "webdev-compile-and-verify",
            "--set", "input=checklist.md",
            "--set", "out=testing/out.yaml",
            "--runtime", "opencode",
            "--model", "DeepSeek-A",
            "--effort", "medium",
            "--dry-run",
            "--json",
        ])
        self.assertEqual(rc_a, 0)
        self.assertEqual(rc_b, 0)
        self.assertEqual(dry_a["status"], "dry-run")
        self.assertEqual([s["id"] for s in dry_a["stages"]], ["scaffold", "compile_scenario", "verify_browser"])
        self.assertEqual([s["id"] for s in dry_b["stages"]], ["scaffold", "compile_scenario", "verify_browser"])
        self.assertEqual(dry_a["stages"][1]["runtime"], "opencode")
        self.assertEqual(dry_a["stages"][1]["model"], "DeepSeek-A")
        self.assertEqual(dry_a["stages"][1]["effort"], "medium")

        rc_team, dry_team = self._run_cli_pipeline([
            "team-loop",
            "--set", "task=Add health endpoint",
            "--set", "out_dir=testing/team",
            "--dry-run",
            "--json",
        ])
        self.assertEqual(rc_team, 0)
        self.assertEqual([s["id"] for s in dry_team["stages"]], ["implement", "test", "review"])

    def test_webdev_verify_cross_stage_on_fail_rework_loop(self) -> None:
        compile_briefs: list[str] = []

        def _compile_script(runner, brief, role, model, effort, step):
            compile_briefs.append(brief)
            attempt = len(compile_briefs)
            expr_val = "False" if attempt == 1 else "True"
            yaml_body = (
                "```yaml\n"
                "meta:\n"
                "  issue: feat--rework\n"
                "  title: Rework Scenario\n"
                "defaults:\n"
                "  origins: ['http://127.0.0.1:8765']\n"
                "checks:\n"
                "  - id: C1\n"
                "    title: Evaluate condition\n"
                "    steps:\n"
                "      - eval:\n"
                f"          expr: \"{expr_val}\"\n"
                "          expect:\n"
                "            $: true\n"
                "```\n"
            )
            return {"outcome": "done", "text": yaml_body}

        with mock.patch("alongkit.orchestrator.shutil.which", return_value=None), \
             mock.patch.dict(os.environ, {"ALONG_WEBDEV_HERMETIC": "1"}, clear=False):
            res = orchestrator.run_pipeline_orchestration(
                pipeline="webdev-compile-and-verify",
                repo_root=self.repo,
                set_vars={
                    "input": "checklist.md",
                    "out": "testing/rework/scenario.yaml",
                    "issue": "feat--rework",
                },
                runner_factory=lambda runtime, **kw: E2EWebDevScriptedRunner(_compile_script, **kw),
            )

        self.assertEqual(res["status"], "completed", res)
        self.assertEqual(len(compile_briefs), 2)
        self.assertIn("Rework Feedback", compile_briefs[1])
        self.assertIn("verify_browser", compile_briefs[1])
        stage_ids = [s["id"] for s in res["stages"]]
        self.assertEqual(
            stage_ids,
            ["scaffold", "compile_scenario", "verify_browser", "compile_scenario", "verify_browser"],
        )
        self.assertEqual(res["stages"][2]["status"], "failed")
        self.assertEqual(res["stages"][2]["exit_code"], 1)
        self.assertEqual(res["stages"][4]["status"], "passed")
        self.assertEqual(res["stages"][4]["exit_code"], 0)
        event_names = [ev["event"] for ev in res["events"]]
        self.assertIn("stage_retry", event_names)
        self.assertTrue(os.path.isfile(os.path.join(self.repo, "testing", "rework", "scenario.yaml.skeleton.yaml")))

    def test_webdev_verify_wait_for_user_pause_checkpoint_resume_and_autonomous_fail_fast(self) -> None:
        slug = "webdev-pause-resume"
        issue_path = os.path.join(self.repo, ".along", "ISSUES", f"feat--{slug}.md")
        textio.write_text(
            issue_path,
            (
                f"---\nprotocol: along\nprotocol_version: \"4.9.1\"\nslug: {slug}\n"
                "type: feat\nstatus: in-progress\npriority: medium\ncreated: 2026-12-08\n---\n"
                "# Interactive Pause Resume\n\n## Acceptance Criteria\n- [x] Resumed cleanly\n"
            ),
            newline="\n",
        )
        session.init_session(self.repo, slug, title="Interactive Pause Resume")
        session.record_plan(self.repo, slug, "# Plan\n- Step 1: Verify\n", "test")
        session.update_state(self.repo, slug, plan_approved=True)

        compile_calls = 0

        def _wait_script(runner, brief, role, model, effort, step):
            nonlocal compile_calls
            compile_calls += 1
            yaml_body = (
                "```yaml\n"
                "meta:\n"
                f"  issue: {slug}\n"
                "  title: Interactive Wait Scenario\n"
                "defaults:\n"
                "  origins: ['http://127.0.0.1:8765']\n"
                "checks:\n"
                "  - id: C1\n"
                "    title: Interactive confirmation\n"
                "    steps:\n"
                "      - wait_for_user:\n"
                "          message: \"Approve dialog in browser\"\n"
                "```\n"
            )
            return {"outcome": "done", "text": yaml_body}

        scenario_rel = "testing/ni/scenario.yaml"
        scenario_abs = os.path.join(self.repo, scenario_rel)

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

        # 1. Autonomous profile MUST fail fast without retry when verify_browser hits exit 3
        with mock.patch("shutil.which", side_effect=_which_runtime_stub), \
             mock.patch("alongkit.inference.health", return_value=True), \
             mock.patch("alongkit.orchestrator.get_runner", side_effect=lambda runtime, **kw: E2EWebDevScriptedRunner(_wait_script, **kw)), \
             mock.patch.dict(os.environ, {"ALONG_WEBDEV_HERMETIC": "1", "ALONG_PROFILE": "autonomous"}, clear=False):
            rc_auto, auto_res = self._run_cli_pipeline([
                "webdev-verify",
                "--runtime", "claude-code",
                "--transport", "oneshot",
                "--set", "input=checklist.md",
                "--set", f"out={scenario_rel}",
                "--set", f"issue={slug}",
                "--json",
            ])
        self.assertEqual(rc_auto, 1)
        self.assertEqual(auto_res["status"], "failed")
        self.assertEqual(auto_res["failed_stage"], "verify_browser")
        self.assertIn("requires interactive operator input in unattended run", auto_res["reason"])
        self.assertEqual(compile_calls, 1, "Autonomous needs-input must bypass on_fail retries")

        # 2. Interactive run (not autonomous) pauses on verify_browser with exit 3 + issue checkpoint
        compile_calls = 0
        env_clean = {"ALONG_WEBDEV_HERMETIC": "1", "ALONG_PROFILE": "standard", "ALONG_AUTONOMOUS": ""}
        with mock.patch("shutil.which", side_effect=_which_runtime_stub), \
             mock.patch("alongkit.inference.health", return_value=True), \
             mock.patch("alongkit.orchestrator.get_runner", side_effect=lambda runtime, **kw: E2EWebDevScriptedRunner(_wait_script, **kw)), \
             mock.patch.dict(os.environ, env_clean, clear=False):
            rc_pause, pause_res = self._run_cli_pipeline([
                "webdev-verify",
                "--runtime", "claude-code",
                "--transport", "oneshot",
                "--issue", slug,
                "--set", "input=checklist.md",
                "--set", f"out={scenario_rel}",
                "--set", f"issue={slug}",
                "--json",
            ])
        self.assertEqual(rc_pause, 3)
        self.assertEqual(pause_res["status"], "needs-input")
        self.assertEqual(pause_res["paused_stage"], "verify_browser")
        self.assertEqual(pause_res["paused_stage_index"], 2)
        cp_path = pause_res["checkpoint_file"]
        self.assertIsNotNone(cp_path)
        self.assertTrue(os.path.isfile(cp_path))
        self.assertEqual(compile_calls, 1, "needs-input must pause instead of triggering on_fail retries")
        self.assertIn("needs_input", [e["event"] for e in pause_res["events"]])

        # 3. Operator adds simulate_js (or satisfies interactive step) and resumes via --checkpoint-file --resume
        textio.write_text(
            scenario_abs,
            (
                "meta:\n"
                f"  issue: {slug}\n"
                "  title: Interactive Wait Scenario\n"
                "defaults:\n"
                "  origins: ['http://127.0.0.1:8765']\n"
                "checks:\n"
                "  - id: C1\n"
                "    title: Interactive confirmation\n"
                "    steps:\n"
                "      - wait_for_user:\n"
                "          message: \"Approve dialog in browser\"\n"
                "          simulate_js: \"() => true\"\n"
            ),
            newline="\n",
        )
        with mock.patch("alongkit.orchestrator.shutil.which", return_value=None), \
             mock.patch("alongkit.inference.health", return_value=True), \
             mock.patch("alongkit.orchestrator.get_runner", side_effect=lambda runtime, **kw: E2EWebDevScriptedRunner(_wait_script, **kw)), \
             mock.patch.dict(os.environ, env_clean, clear=False):
            rc_res, resumed_res = self._run_cli_pipeline([
                "webdev-verify",
                "--transport", "oneshot",
                "--checkpoint-file", cp_path,
                "--resume",
                "--json",
            ])
        self.assertEqual(rc_res, 0)
        self.assertEqual(resumed_res["status"], "completed")
        self.assertEqual(resumed_res["run_id"], pause_res["run_id"])
        self.assertEqual(resumed_res["resumed_from"], "verify_browser")
        self.assertEqual(resumed_res["skipped_stages"], ["scaffold", "compile_scenario"])
        self.assertEqual([s["id"] for s in resumed_res["stages"]], ["verify_browser"])
        self.assertEqual(compile_calls, 1, "Completed scaffold and compile_scenario must be skipped on resume")

        # Verify issue runs/ artifacts (events + checkpoint) are permitted by along wrap
        self.assertEqual(session.unrecorded_files(self.repo, slug), [])
        with redirect_stdout(io.StringIO()):
            wrap_rc = lifecycle.execute_wrap(
                self.repo,
                slug,
                status="done",
                no_verify=True,
                no_commit=True,
                decisions=[],
            )
        self.assertEqual(wrap_rc, 0)

    def test_team_loop_e2e_rework_across_test_and_review(self) -> None:
        with tempfile.TemporaryDirectory() as out_dir:
            marker_file = os.path.join(out_dir, "fixed.txt")
            impl_briefs: list[str] = []
            review_calls = 0

            def _team_script(runner, brief, role, model, effort, step):
                nonlocal review_calls
                if role == "implementer":
                    impl_briefs.append(brief)
                    if len(impl_briefs) >= 2:
                        textio.write_text(marker_file, "ok\n", newline="\n")
                    return {"outcome": "done", "text": f"Implemented pass {len(impl_briefs)}"}
                review_calls += 1
                if review_calls == 1:
                    return {"outcome": "done", "text": "Missing edge case\nVERDICT: FAIL"}
                return {"outcome": "done", "text": "All verified\nVERDICT: PASS"}

            test_cmd = (
                f'"{sys.executable}" -c "import os, sys; '
                f'sys.exit(0 if os.path.isfile(r\'{marker_file}\') else 1)"'
            )
            res = orchestrator.run_pipeline_orchestration(
                pipeline="team-loop",
                repo_root=self.repo,
                set_vars={
                    "task": "Implement feature X",
                    "test_cmd": test_cmd,
                    "out_dir": out_dir,
                },
                runner_factory=lambda runtime, **kw: E2EWebDevScriptedRunner(_team_script, **kw),
            )
            self.assertEqual(res["status"], "completed", res)
            self.assertEqual(len(impl_briefs), 3)
            self.assertIn("Failure in stage 'test'", impl_briefs[1])
            self.assertIn("Failure in stage 'review'", impl_briefs[2])
            self.assertTrue(os.path.isfile(os.path.join(out_dir, "review.md")))


if __name__ == "__main__":
    unittest.main()
