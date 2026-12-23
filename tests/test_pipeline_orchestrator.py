#!/usr/bin/env python3
"""tests/test_pipeline_orchestrator.py - Hermetic + opt-in live tests for stages pipeline, envcfg, and runner upgrades."""

from __future__ import annotations

import concurrent.futures
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

if not os.environ.get("ALONG_TEST_RUNNER"):
    raise SystemExit(
        "[Error] Tests must not be run directly or via standard test commands (unittest/pytest).\n"
        "To run tests with automatically resolved dependencies, use the official project entry point:\n"
        "    python .along/scripts/test.py"
    )

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
SCRIPTS_DIR = os.path.abspath(os.path.join(TESTS_DIR, "..", "scripts"))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import hermetic
from alongkit import envcfg, handoff, lifecycle, orchestration_profiles, orchestrator, service_config, session, textio
from alongkit.commands.ops import handle_run_command
from alongkit.commands.orchestrator import handle_orchestrate_command
from alongkit.runner import (
    BaseRunner,
    ClaudeCodeRunner,
    CodexRunner,
    DeepSeekHarnessRunner,
    GenericCliRunner,
    OpenCodeRunner,
    PiRunner,
    RunResult,
)
from alongkit.webdev import config as webdev_config
from alongkit.webdev import schema as webdev_schema
from alongkit.webdev import services as webdev_services


PIPELINE_FIXTURE_PATH = os.path.join(
    TESTS_DIR, "pipelines", "opencode-two-stage", "pipeline.yaml"
)


class ScriptedPipelineRunner(BaseRunner):
    """Hermetic runner emitting predetermined outputs for PipelineOrchestrator tests."""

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


class TestEnvCfgAndWebDevIntegration(unittest.TestCase):
    """Verify .env precedence, Compose ${VAR:-default} resolution, and WebDev integration."""

    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-test-envcfg-")
        self.sub_dir = os.path.join(self.repo, "scenarios", "nested")
        os.makedirs(self.sub_dir, exist_ok=True)

    def tearDown(self) -> None:
        shutil.rmtree(self.repo, ignore_errors=True)

    def test_env_precedence_and_defaults(self) -> None:
        textio.write_text(
            os.path.join(self.repo, ".env"),
            "VAR_A=root\nVAR_B=root\nVAR_C=root\n# comment\nexport VAR_D='quoted#val'\n",
            newline="\n",
        )
        textio.write_text(
            os.path.join(self.repo, ".along", ".env"),
            "VAR_B=along\nVAR_C=along\n# comment\nexport VAR_D='quoted#val'\n",
            newline="\n",
        )
        textio.write_text(
            os.path.join(self.sub_dir, ".env"),
            "VAR_C=local\nEMPTY_VAR=\n",
            newline="\n",
        )

        env_map = envcfg.load_env_vars(
            repo_root=self.repo,
            extra_dirs=(self.sub_dir,),
            environ={"VAR_A": "os_override"},
        )
        self.assertEqual(env_map["VAR_A"], "os_override")
        self.assertEqual(env_map["VAR_B"], "along")
        self.assertEqual(env_map["VAR_C"], "local")
        self.assertEqual(env_map["VAR_D"], "quoted#val")

        resolved = envcfg.interpolate_data(
            {
                "url": "http://localhost:${PORT:-5173}/api?v=${VAR_C}",
                "fallback_empty": "${EMPTY_VAR:-default_val}",
                "missing": "${NONEXISTENT_KEY}",
                "js_literal": "const s = `$${window.location.origin}/$${item.id}`;",
            },
            env_map,
        )
        self.assertEqual(resolved["url"], "http://localhost:5173/api?v=local")
        self.assertEqual(resolved["fallback_empty"], "default_val")
        self.assertEqual(resolved["missing"], "")
        self.assertEqual(
            resolved["js_literal"],
            "const s = `${window.location.origin}/${item.id}`;",
        )

    def test_webdev_config_masks_secrets_and_interpolates_non_secrets(self) -> None:
        textio.write_text(
            os.path.join(self.repo, ".along", ".env"),
            "WEB_PORT=5199\nAPI_SECRET=top-secret-xyz\n",
            newline="\n",
        )
        raw_cfg = {
            "defaults": {"origins": ["http://localhost:${WEB_PORT:-5173}"]},
            "services": {
                "api": {
                    "command": "python app.py --port ${API_PORT:-8011}",
                    "cwd": "${API_CWD:-backend}",
                    "env": {
                        "TOKEN": "${API_SECRET}",
                        "MODE": "${APP_MODE:-prod}",
                    },
                    "probe": {
                        "http": {"url": "http://127.0.0.1:${API_PORT:-8011}/health"}
                    },
                }
            },
        }
        cfg = webdev_config.parse_webdev_config(raw_cfg, self.repo)
        self.assertEqual(cfg.origins, ["http://localhost:5199"])
        svc = cfg.services["api"]
        self.assertEqual(svc.command, "python app.py --port 8011")
        self.assertEqual(svc.cwd, "backend")
        self.assertEqual(svc.probe["http"]["url"], "http://127.0.0.1:8011/health")

        # raw_env remains uninterpolated until serve_up so mask_env_dict keeps secrets hidden
        self.assertEqual(svc.raw_env["TOKEN"], "${API_SECRET}")
        masked = webdev_config.mask_env_dict(svc.raw_env)
        self.assertEqual(masked["TOKEN"], "***API_SECRET***")
        self.assertEqual(masked["MODE"], "***APP_MODE***")

        val_secret, is_sec = webdev_config.resolve_env_val("${API_SECRET}", envcfg.load_env_vars(self.repo))
        self.assertTrue(is_sec)
        self.assertEqual(val_secret, "top-secret-xyz")

        val_def, is_sec2 = webdev_config.resolve_env_val("${APP_MODE:-prod}", envcfg.load_env_vars(self.repo))
        self.assertTrue(is_sec2)
        self.assertEqual(val_def, "prod")

    def test_webdev_scenario_interpolates_env_and_preserves_js_literals(self) -> None:
        textio.write_text(
            os.path.join(self.repo, ".along", ".env"),
            "BASE_URL=http://127.0.0.1:4173\n",
            newline="\n",
        )
        textio.write_text(
            os.path.join(self.sub_dir, ".env"),
            "ISSUE_KEY=feat--local-scen\n",
            newline="\n",
        )
        scen_path = os.path.join(self.sub_dir, "scenario.yaml")
        textio.write_text(
            scen_path,
            (
                "meta:\n"
                "  issue: ${ISSUE_KEY:-feat--default}\n"
                "  title: Scenario ${SCEN_TITLE:-Smoke}\n"
                "defaults:\n"
                "  origins: ['${BASE_URL}']\n"
                "checks:\n"
                "  - id: C1\n"
                "    title: Check JS literal\n"
                "    steps:\n"
                "      - goto: '${BASE_URL}/app'\n"
                "      - eval: \"`${window.location.origin}/ok`\"\n"
            ),
            newline="\n",
        )
        loaded = webdev_schema.load_scenario(scen_path, repo_root=self.repo)
        self.assertEqual(loaded["meta"]["issue"], "feat--local-scen")
        self.assertEqual(loaded["meta"]["title"], "Scenario Smoke")
        self.assertEqual(loaded["defaults"]["origins"], ["http://127.0.0.1:4173"])
        self.assertEqual(loaded["checks"][0]["steps"][0]["goto"], "http://127.0.0.1:4173/app")
        self.assertEqual(loaded["checks"][0]["steps"][1]["eval"], "`${window.location.origin}/ok`")


class TestRunnerUpgrades(unittest.TestCase):
    """Verify allow_adhoc, effort mapping, RunResult.text, and OpenCode Windows --file handling."""

    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-test-runner-upg-")

    def tearDown(self) -> None:
        shutil.rmtree(self.repo, ignore_errors=True)

    def test_allow_adhoc_executes_without_session_disk_writes(self) -> None:
        # Remove any existing issues and add an unrelated in-progress issue to verify isolation
        unrelated_issue = os.path.join(self.repo, ".along", "ISSUES", "feat--unrelated.md")
        textio.write_text(
            unrelated_issue,
            "---\nprotocol: along\nslug: unrelated\ntype: feat\nstatus: in-progress\n---\n# Unrelated\n",
            newline="\n",
        )
        session_dir = os.path.join(self.repo, ".along", ".session")
        if os.path.isdir(session_dir):
            shutil.rmtree(session_dir)

        runner = GenericCliRunner(
            repo_root=self.repo,
            allow_adhoc=True,
            command_template=[sys.executable, "-c", "import sys; print('adhoc text output')"],
        )
        self.assertEqual(runner.resolve_active_issue(), "adhoc")
        record = runner.execute_run(brief="hello adhoc", role="worker")
        self.assertEqual(record["outcome"], "done")
        self.assertEqual(record["text"].strip(), "adhoc text output")
        self.assertIsNotNone(runner.last_result)
        self.assertEqual(runner.last_result.text.strip(), "adhoc text output")
        self.assertEqual(runner.last_result.to_dict()["text"].strip(), "adhoc text output")
        self.assertFalse(os.path.exists(session_dir))

    def test_per_call_model_and_effort_binding_and_warnings(self) -> None:
        claude = ClaudeCodeRunner(repo_root=self.repo, allow_adhoc=True, binary_path="claude-bin")
        rec = claude.execute_run(brief="test", model="claude-sonnet-4", effort="high", dry_run=True)
        self.assertIn("--model", rec["command"])
        self.assertIn("claude-sonnet-4", rec["command"])
        self.assertIn("--effort", rec["command"])
        self.assertIn("high", rec["command"])
        self.assertIsNone(claude.model)
        self.assertIsNone(claude.effort)

        # Avoid duplicating --effort if already in extra_args
        claude_extra = ClaudeCodeRunner(
            repo_root=self.repo,
            allow_adhoc=True,
            binary_path="claude-bin",
            effort="high",
            extra_args=["--effort", "low"],
        )
        cmd_extra = claude_extra.build_command("test")
        self.assertEqual(cmd_extra.count("--effort"), 1)
        self.assertEqual(cmd_extra[cmd_extra.index("--effort") + 1], "low")

        # OpenCode effort appends #effort unless '#' already present
        oc = OpenCodeRunner(
            repo_root=self.repo,
            allow_adhoc=True,
            binary_path="opencode-bin",
            model="DeepSeek-A",
            effort="high",
        )
        oc_cmd = oc.build_command("ping")
        self.assertIn("DeepSeek-A#high", oc_cmd)

        oc_already = OpenCodeRunner(
            repo_root=self.repo,
            allow_adhoc=True,
            binary_path="opencode-bin",
            model="DeepSeek-A#low",
            effort="high",
        )
        self.assertIn("DeepSeek-A#low", oc_already.build_command("ping"))

        oc_no_model = OpenCodeRunner(
            repo_root=self.repo,
            allow_adhoc=True,
            binary_path="opencode-bin",
            effort="high",
        )
        err_buf = io.StringIO()
        with redirect_stderr(err_buf):
            oc_no_model.build_command("ping")
        self.assertIn("requires a model", err_buf.getvalue())

        # Codex / DeepSeek emit stderr warning without failing
        for r_cls in (CodexRunner, DeepSeekHarnessRunner):
            err_buf = io.StringIO()
            inst = r_cls(repo_root=self.repo, allow_adhoc=True, binary_path="bin-x", effort="high")
            with redirect_stderr(err_buf):
                inst.build_command("ping")
            self.assertIn("has no unified effort flag", err_buf.getvalue())

    def test_unset_or_blank_model_omits_cli_model_flag_for_all_runners(self) -> None:
        runners = (ClaudeCodeRunner, CodexRunner, OpenCodeRunner, DeepSeekHarnessRunner, PiRunner)
        for r_cls in runners:
            for blank_val in (None, "", "   "):
                inst = r_cls(
                    repo_root=self.repo,
                    allow_adhoc=True,
                    binary_path="bin-x",
                    model=blank_val,
                )
                self.assertIsNone(inst.model)
                with mock.patch.object(inst, "validate_runtime_version", return_value=None) if hasattr(inst, "validate_runtime_version") else mock.MagicMock():
                    cmd = inst.build_command("ping")
                self.assertNotIn("-m", cmd, f"{r_cls.__name__} emitted -m for {blank_val!r}: {cmd}")
                self.assertNotIn("--model", cmd, f"{r_cls.__name__} emitted --model for {blank_val!r}: {cmd}")

    def test_opencode_windows_multiline_prompt_file_and_cleanup(self) -> None:
        multiline = "Line 1\nLine 2\nLine 3"
        oc = OpenCodeRunner(
            repo_root=self.repo,
            allow_adhoc=True,
            binary_path="opencode-bin",
            model="DeepSeek-A",
        )
        with mock.patch("alongkit.runner.opencode.os.name", "nt"):
            pure_cmd = oc.build_command(multiline)
            self.assertIn("--file", pure_cmd)
            self.assertIn("<temp-prompt.md>", pure_cmd)
            self.assertIn("Follow instructions in the attached file.", pure_cmd)

            dry_rec = oc.execute_run(brief=multiline, dry_run=True)
            self.assertIn("<temp-prompt.md>", dry_rec["command"])

            captured_files: list[str] = []
            seen_prompt_text: list[str] = []

            class FakePopen:
                returncode = 0

                def __init__(self, cmd, **kw):
                    f_idx = cmd.index("--file")
                    fpath = cmd[f_idx + 1]
                    captured_files.append(fpath)
                    self.assert_file = os.path.isfile(fpath)
                    with open(fpath, "r", encoding="utf-8") as fh:
                        seen_prompt_text.append(fh.read())

                def communicate(self, input=None, timeout=None):
                    return (
                        json.dumps({"type": "text", "part": {"type": "text", "text": "WIN_FILE_OK"}}) + "\n",
                        "",
                    )

            with mock.patch("alongkit.runner.base.subprocess.Popen", side_effect=FakePopen):
                rec = oc.execute_run(brief=multiline, dry_run=False)

            self.assertEqual(rec["outcome"], "done")
            self.assertEqual(rec["text"], "WIN_FILE_OK")
            self.assertEqual(seen_prompt_text, [multiline])
            self.assertEqual(len(captured_files), 1)
            self.assertFalse(os.path.exists(captured_files[0]), "Temp prompt file must be unlinked in finally:")

    def test_child_env_does_not_leak_full_dotenv(self) -> None:
        textio.write_text(
            os.path.join(self.repo, ".along", ".env"),
            (
                "ALONG_OPENCODE_MODEL=DeepSeek-A\n"
                "UNRELATED_DOTENV_SECRET=do-not-leak\n"
                "OPENAI_BASE_URL=http://localhost:11434/v1\n"
                "CUSTOM_STAGE_VAR=allowed-val\n"
            ),
            newline="\n",
        )
        oc = OpenCodeRunner(
            repo_root=self.repo,
            allow_adhoc=True,
            env_passthrough=["CUSTOM_STAGE_VAR"],
        )
        child_env = oc.build_env()
        self.assertEqual(child_env.get("OPENAI_BASE_URL"), "http://localhost:11434/v1")
        self.assertEqual(child_env.get("CUSTOM_STAGE_VAR"), "allowed-val")
        self.assertNotIn("ALONG_OPENCODE_MODEL", child_env)
        self.assertNotIn("UNRELATED_DOTENV_SECRET", child_env)

    def test_pi_runner_allow_adhoc_effort_and_multiline_stdin(self) -> None:
        session_dir = os.path.join(self.repo, ".along", ".session")
        if os.path.isdir(session_dir):
            shutil.rmtree(session_dir)

        shim_py = os.path.join(self.repo, "fake_pi.py")
        textio.write_text(
            shim_py,
            (
                "import json, sys\n"
                "prompt = sys.stdin.read()\n"
                "args = sys.argv[1:]\n"
                "assert '-p' in args and '--mode' in args and 'json' in args and '--no-session' in args\n"
                "thinking = args[args.index('--thinking') + 1] if '--thinking' in args else ''\n"
                "model = args[args.index('--model') + 1] if '--model' in args else ''\n"
                "msg = f'PI_OK:{model}:{thinking}:lines={len(prompt.splitlines())}'\n"
                "print(json.dumps({'type': 'message_end', 'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': msg}], 'usage': {'input': 20, 'output': 10, 'cost': {'total': 0.001}}, 'stopReason': 'stop'}}))\n"
            ),
            newline="\n",
        )
        if os.name == "nt":
            shim_bin = os.path.join(self.repo, "fake_pi.cmd")
            textio.write_text(shim_bin, f'@echo off\r\n"{sys.executable}" "{shim_py}" %*\r\n', newline="\r\n")
        else:
            shim_bin = os.path.join(self.repo, "fake_pi.sh")
            textio.write_text(shim_bin, f'#!/bin/sh\nexec "{sys.executable}" "{shim_py}" "$@"\n', newline="\n")
            os.chmod(shim_bin, 0o755)

        runner = PiRunner(
            repo_root=self.repo,
            allow_adhoc=True,
            binary_path=shim_bin,
            model="anthropic/claude-sonnet-4-6",
            effort="high",
        )
        multiline = "Line one\nLine two\nLine three"
        rec = runner.execute_run(brief=multiline, role="scout")
        self.assertEqual(rec["outcome"], "done")
        self.assertEqual(rec["text"], "PI_OK:anthropic/claude-sonnet-4-6:high:lines=3")
        self.assertIsNotNone(runner.last_result)
        self.assertEqual(runner.last_result.text, "PI_OK:anthropic/claude-sonnet-4-6:high:lines=3")
        self.assertFalse(os.path.exists(session_dir))


class TestPipelineOrchestratorEngine(unittest.TestCase):
    """Verify stages: pipeline validation, execution, on_fail loops, events, and thread safety."""

    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-test-pipeline-")

    def tearDown(self) -> None:
        shutil.rmtree(self.repo, ignore_errors=True)

    def _make_opencode_shim(self, script_body: str) -> str:
        py_path = os.path.join(self.repo, "fake_opencode.py")
        textio.write_text(py_path, script_body, newline="\n")
        if os.name == "nt":
            shim_path = os.path.join(self.repo, "fake_opencode.cmd")
            textio.write_text(shim_path, f'@echo off\r\n"{sys.executable}" "{py_path}" %*\r\n', newline="\r\n")
        else:
            shim_path = os.path.join(self.repo, "fake_opencode.sh")
            textio.write_text(shim_path, f'#!/bin/sh\nexec "{sys.executable}" "{py_path}" "$@"\n', newline="\n")
            os.chmod(shim_path, 0o755)
        return shim_path

    def test_validation_rejects_forward_on_fail_and_preserves_json_braces(self) -> None:
        bad = {
            "name": "bad-loop",
            "stages": [
                {"id": "first", "run": "echo hi", "on_fail": "second"},
                {"id": "second", "run": "echo bye"},
            ],
        }
        ok, errors = orchestration_profiles.validate_pipeline_dict(bad)
        self.assertFalse(ok)
        self.assertTrue(any("on_fail" in e for e in errors))

        cfg = orchestration_profiles.load_pipeline_config(
            {
                "name": "brace-safe",
                "vars": {"out_dir": "out"},
                "stages": [
                    {
                        "id": "emit",
                        "runtime": "opencode",
                        "prompt": 'Return {"dir": "{out_dir}", "js": "${item.name}"}',
                    }
                ],
            },
            repo_root=self.repo,
        )
        self.assertEqual(
            cfg["stages"][0]["prompt"],
            'Return {"dir": "out", "js": "${item.name}"}',
        )

    def test_on_fail_rework_loop_and_retry_exhaustion(self) -> None:
        with tempfile.TemporaryDirectory() as out_dir:
            draft_briefs: list[str] = []
            verify_calls = 0

            def script_fn(runner, brief, role, model, effort, step):
                nonlocal verify_calls
                if role == "draft":
                    draft_briefs.append(brief)
                    attempt_num = len(draft_briefs)
                    return {"outcome": "done", "text": f"```json\n{{\"attempt\": {attempt_num}}}\n```"}
                verify_calls += 1
                if verify_calls == 1:
                    return {"outcome": "done", "text": "Missing field\nVERDICT: FAIL"}
                return {"outcome": "done", "text": "Verified\nVERDICT: PASS"}

            pipeline_spec = {
                "name": "rework-test",
                "stages": [
                    {
                        "id": "draft",
                        "runtime": "claude",
                        "prompt": "Generate JSON artifact",
                        "output_file": os.path.join(out_dir, "artifact.json"),
                        "extract": "json",
                    },
                    {
                        "id": "verify",
                        "runtime": "claude",
                        "context_files": [os.path.join(out_dir, "artifact.json")],
                        "prompt": "Check artifact",
                        "expect_verdict": True,
                        "on_fail": "draft",
                        "max_retries": 2,
                    },
                ],
            }

            res = orchestrator.run_pipeline_orchestration(
                pipeline=pipeline_spec,
                repo_root=self.repo,
                runner_factory=lambda runtime, **kw: ScriptedPipelineRunner(script_fn, **kw),
            )
            self.assertEqual(res["status"], "completed")
            self.assertEqual(len(draft_briefs), 2)
            self.assertIn("Rework Feedback", draft_briefs[1])
            self.assertIn("VERDICT: FAIL", draft_briefs[1])
            event_names = [ev["event"] for ev in res["events"]]
            self.assertIn("stage_retry", event_names)

            # Retry cap exhaustion
            exhaust_spec = {
                "name": "exhaust-test",
                "stages": [
                    {
                        "id": "only",
                        "runtime": "claude",
                        "prompt": "Always fail verdict",
                        "expect_verdict": True,
                        "on_fail": "only",
                        "max_retries": 1,
                    }
                ],
            }
            res_fail = orchestrator.run_pipeline_orchestration(
                pipeline=exhaust_spec,
                repo_root=self.repo,
                runner_factory=lambda runtime, **kw: ScriptedPipelineRunner(
                    lambda **kw2: {"outcome": "done", "text": "VERDICT: FAIL"},
                    **kw,
                ),
            )
            self.assertEqual(res_fail["status"], "failed")
            self.assertIn("exceeded max_retries (1)", res_fail["reason"])

    def test_explicit_run_id_replaces_minted_id(self) -> None:
        spec = {"name": "rid-check", "stages": [{"id": "c", "run": f'"{sys.executable}" -c "print(1)"'}]}
        minted = orchestrator.PipelineOrchestrator(pipeline=spec, repo_root=self.repo)
        self.assertTrue(minted.run_id.startswith("pipe-"))
        fixed = orchestrator.PipelineOrchestrator(pipeline=spec, repo_root=self.repo, run_id="run-fixed42")
        self.assertEqual(fixed.run_id, "run-fixed42")
        res = fixed.run()
        self.assertEqual(res["run_id"], "run-fixed42")
        self.assertTrue(all(ev["run_id"] == "run-fixed42" for ev in res["events"]))

    def _flaky_spec(self, marker: str) -> dict:
        marker_py = marker.replace("\\", "/")
        check = f'"{sys.executable}" -c "import os,sys; sys.exit(0 if os.path.exists(r\'{marker_py}\') else 1)"'
        return {
            "name": "resume-budget",
            "stages": [
                {"id": "prep", "run": f'"{sys.executable}" -c "print(1)"'},
                {"id": "check", "run": check, "on_fail": "prep", "max_retries": 2},
            ],
        }

    def test_failed_run_resumes_from_own_checkpoint_with_retry_budget(self) -> None:
        """[bug--orchestration-runner-reliability] REQ-3."""
        with tempfile.TemporaryDirectory() as tmp:
            marker = os.path.join(tmp, "ok.flag")
            cp = os.path.join(tmp, "run.checkpoint.json")
            first = orchestrator.PipelineOrchestrator(
                pipeline=self._flaky_spec(marker), repo_root=self.repo, checkpoint_file=cp,
            ).run()
            self.assertEqual(first["status"], "failed")
            saved = json.loads(textio.read_text(cp))
            self.assertEqual(saved["status"], "failed")
            self.assertEqual(saved["paused_stage"], "check")
            self.assertEqual(saved["retry_counts"], {"check": 3})
            self.assertIn("prep", saved["completed_stages"])

            # Still failing: the exhausted budget is restored, so there is no new rework loop.
            again = orchestrator.PipelineOrchestrator(
                pipeline=self._flaky_spec(marker), repo_root=self.repo, checkpoint_file=cp, resume=True,
            ).run()
            self.assertEqual(again["status"], "failed")
            self.assertEqual([s["id"] for s in again["stages"]], ["check"])
            self.assertIn("exceeded max_retries", again["reason"])

            # Once the cause is fixed the run completes from the failed stage only.
            textio.write_text(marker, "ok\n", newline="\n")
            done = orchestrator.PipelineOrchestrator(
                pipeline=self._flaky_spec(marker), repo_root=self.repo, checkpoint_file=cp, resume=True,
            ).run()
            self.assertEqual(done["status"], "completed")
            self.assertEqual([s["id"] for s in done["stages"]], ["check"])

    def test_checkpoint_written_after_each_finished_stage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            marker = os.path.join(tmp, "ok.flag")
            textio.write_text(marker, "ok\n", newline="\n")
            cp = os.path.join(tmp, "run.checkpoint.json")
            res = orchestrator.PipelineOrchestrator(
                pipeline=self._flaky_spec(marker), repo_root=self.repo, checkpoint_file=cp,
            ).run()
            self.assertEqual(res["status"], "completed")
            saved = json.loads(textio.read_text(cp))
            self.assertEqual(saved["status"], "completed")
            self.assertEqual(saved["completed_stages"], ["prep", "check"])

    def test_resume_never_loads_another_runs_checkpoint(self) -> None:
        from alongkit import handoff
        slug = "task--ckpt-owner"
        runs_dir = handoff.get_runs_dir(self.repo, slug)
        os.makedirs(runs_dir, exist_ok=True)
        textio.write_text(os.path.join(runs_dir, "run-other.checkpoint.json"), "{}\n", newline="\n")
        spec = {"name": "p", "stages": [{"id": "s", "run": f'"{sys.executable}" -c "print(1)"'}]}
        with self.assertRaises(FileNotFoundError) as ctx:
            orchestrator.PipelineOrchestrator(
                pipeline=spec, repo_root=self.repo, issue_slug=slug, resume=True, run_id="run-mine",
            )
        self.assertIn("run-mine.checkpoint.json", str(ctx.exception))
        with self.assertRaises(FileNotFoundError):
            orchestrator.PipelineOrchestrator(
                pipeline=spec, repo_root=self.repo, issue_slug=slug, resume=True,
            )

    def test_unsupported_stage_option_fails_with_run_finished(self) -> None:
        """[bug--orchestration-runner-reliability] REQ-4."""
        spec = {
            "name": "opts",
            "stages": [{"id": "a", "runtime": "claude", "prompt": "hi", "base_url": "http://localhost:1/v1"}],
        }
        res = orchestrator.PipelineOrchestrator(pipeline=spec, repo_root=self.repo, dry_run=True).run()
        self.assertEqual(res["status"], "failed")
        self.assertIn("base_url", res["reason"])
        self.assertIn("was removed", res["reason"])
        self.assertIn("inference", res["reason"])
        self.assertEqual(res["events"][-1]["event"], "run_finished")
        self.assertEqual(res["events"][-1]["status"], "failed")

    def test_runner_construction_error_becomes_run_finished(self) -> None:
        spec = {"name": "ctor", "stages": [{"id": "a", "runtime": "claude", "prompt": "hi"}]}

        def broken_factory(runtime, **kw):
            raise TypeError("unexpected keyword argument 'zzz'")

        res = orchestrator.PipelineOrchestrator(
            pipeline=spec, repo_root=self.repo, runner_factory=broken_factory,
        ).run()
        self.assertEqual(res["status"], "failed")
        self.assertIn("Cannot start runtime", res["reason"])
        self.assertEqual(res["events"][-1]["event"], "run_finished")

    def test_cli_rejects_unsafe_run_id(self) -> None:
        err = io.StringIO()
        with redirect_stderr(err), redirect_stdout(io.StringIO()):
            rc = handle_orchestrate_command(
                self.repo, ["pipeline", "team-loop", "--run-id", "../evil", "--dry-run"]
            )
        self.assertEqual(rc, 2)
        self.assertIn("--run-id", err.getvalue())

    def test_events_file_jsonl_and_no_session_pollution(self) -> None:
        session_root = os.path.join(self.repo, ".along", ".session")
        if os.path.isdir(session_root):
            shutil.rmtree(session_root)

        streamed: list[dict] = []
        with tempfile.TemporaryDirectory() as tmp_dir:
            events_path = os.path.join(tmp_dir, "progress.events.jsonl")
            spec = {
                "name": "events-check",
                "stages": [
                    {"id": "step_cmd", "run": f'"{sys.executable}" -c "print(\'shell-ok\')"'},
                    {
                        "id": "step_agent",
                        "runtime": "opencode",
                        "model": "DeepSeek-A",
                        "effort": "medium",
                        "prompt": "Emit YAML",
                        "output_file": os.path.join(tmp_dir, "out.yaml"),
                        "extract": "yaml",
                    },
                ],
            }
            res = orchestrator.run_pipeline_orchestration(
                pipeline=spec,
                repo_root=self.repo,
                events_file=events_path,
                on_event=streamed.append,
                runner_factory=lambda runtime, **kw: ScriptedPipelineRunner(
                    lambda **kw2: {"outcome": "done", "text": "```yaml\nkey: value\n```"},
                    **kw,
                ),
            )
            self.assertEqual(res["status"], "completed")
            self.assertFalse(os.path.exists(session_root))
            self.assertTrue(os.path.isfile(events_path))

            with open(events_path, "r", encoding="utf-8") as fh:
                disk_events = [json.loads(line) for line in fh if line.strip()]
            self.assertEqual(disk_events, streamed)
            self.assertEqual(disk_events[0]["event"], "run_started")
            self.assertEqual(disk_events[-1]["event"], "run_finished")
            for ev in disk_events:
                for key in (
                    "schema", "ts", "run_id", "pipeline", "event",
                    "stage_id", "attempt", "status", "runtime",
                    "model", "effort", "duration_ms", "detail",
                ):
                    self.assertIn(key, ev)
                self.assertEqual(ev["schema"], 2)

    def test_issue_bound_pipeline_events_permitted_by_along_wrap(self) -> None:
        slug = "pipeline-wrap-compat"
        issue_path = os.path.join(self.repo, ".along", "ISSUES", f"feat--{slug}.md")
        textio.write_text(
            issue_path,
            (
                f"---\nprotocol: along\nprotocol_version: \"4.9.1\"\nslug: {slug}\n"
                "type: feat\nstatus: in-progress\npriority: medium\ncreated: 2026-12-07\n---\n"
                "# Wrap Compat\n\n"
                "## Acceptance Criteria\n"
                "- [x] Pipeline executed cleanly\n"
            ),
            newline="\n",
        )
        session.init_session(self.repo, slug, title="Wrap Compat")
        session.record_plan(self.repo, slug, "# Plan\n- Step 1: Run pipeline\n", "test")
        session.update_state(self.repo, slug, plan_approved=True)

        with tempfile.TemporaryDirectory() as out_dir:
            spec = {
                "name": "bound-pipe",
                "stages": [
                    {
                        "id": "s1",
                        "runtime": "opencode",
                        "prompt": "Say done",
                        "output_file": os.path.join(out_dir, "s1.txt"),
                    }
                ],
            }
            res = orchestrator.run_pipeline_orchestration(
                pipeline=spec,
                repo_root=self.repo,
                issue_slug=slug,
                runner_factory=lambda runtime, **kw: ScriptedPipelineRunner(
                    lambda **kw2: {"outcome": "done", "text": "done"},
                    **kw,
                ),
            )
            self.assertEqual(res["status"], "completed")
            runs_dir = handoff.get_runs_dir(self.repo, slug)
            self.assertTrue(any(f.endswith(".events.jsonl") for f in os.listdir(runs_dir)))
            # Checkpoint files under runs/ must also pass unrecorded_files()
            textio.write_text(os.path.join(runs_dir, f"{res['run_id']}.checkpoint.json"), "{}\n", newline="\n")
            self.assertEqual(session.unrecorded_files(self.repo, slug), [])

            with redirect_stdout(io.StringIO()):
                rc = lifecycle.execute_wrap(
                    self.repo,
                    slug,
                    status="done",
                    no_verify=True,
                    no_commit=True,
                    decisions=[],
                )
            self.assertEqual(rc, 0)

    def test_worker_thread_execution_avoids_signal_value_error(self) -> None:
        slug = "worker-thread-issue"
        issue_path = os.path.join(self.repo, ".along", "ISSUES", f"feat--{slug}.md")
        textio.write_text(
            issue_path,
            f"---\nprotocol: along\nslug: {slug}\ntype: feat\nstatus: in-progress\n---\n# Worker Thread\n",
            newline="\n",
        )
        session.init_session(self.repo, slug, title="Worker Thread")
        session.record_plan(self.repo, slug, "# Plan\n- Step 1: Execute\n", "test")
        session.update_state(self.repo, slug, plan_approved=True)
        session.approve_plan(self.repo, slug)

        def _run_cross_in_worker():
            def _exec(runner, role, step, brief):
                if role == "reviewer":
                    handoff.write_review_verdict(self.repo, slug, step=step, verdict="pass", defects=[])
                return {"outcome": "done", "text": "ok"}

            return orchestrator.run_orchestration(
                repo_root=self.repo,
                slug=slug,
                skip_scout=True,
                skip_architect=True,
                runner_factory=lambda runtime, **kw: ScriptedPipelineRunner(
                    lambda runner, brief, role, model, effort, step: _exec(runner, role, step, brief),
                    **kw,
                ),
            )

        def _run_pipe_in_worker():
            return orchestrator.run_pipeline_orchestration(
                pipeline={
                    "name": "thread-pipe",
                    "stages": [{"id": "s1", "run": f'"{sys.executable}" -c "print(123)"'}],
                },
                repo_root=self.repo,
            )

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_run_cross_in_worker)
            f2 = pool.submit(_run_pipe_in_worker)
            r1 = f1.result(timeout=30)
            r2 = f2.result(timeout=30)

        self.assertEqual(r1["status"], "completed")
        self.assertEqual(r2["status"], "completed")

    def test_simulated_two_stage_opencode_pipeline(self) -> None:
        # Prepare fake opencode shim honoring --version, -m, and --file
        shim_code = (
            "import json, os, sys\n"
            "args = sys.argv[1:]\n"
            "if '--version' in args:\n"
            "    print('opencode 2.3.2')\n"
            "    sys.exit(0)\n"
            "model = args[args.index('-m') + 1] if '-m' in args else ''\n"
            "if '--file' in args:\n"
            "    fpath = args[args.index('--file') + 1]\n"
            "    with open(fpath, 'r', encoding='utf-8') as f:\n"
            "        prompt = f.read()\n"
            "else:\n"
            "    prompt = args[-1] if args else ''\n"
            "if 'STAGE2_OK' in prompt:\n"
            "    if 'STAGE1_OK' not in prompt:\n"
            "        print(json.dumps({'type': 'text', 'part': {'type': 'text', 'text': 'VERDICT: FAIL\\nMissing STAGE1_OK'}}))\n"
            "    else:\n"
            "        txt = f'Verified stage 1 for model={model}\\nSTAGE2_OK\\nVERDICT: PASS'\n"
            "        print(json.dumps({'type': 'text', 'part': {'type': 'text', 'text': txt}}))\n"
            "else:\n"
            "    txt = f'- CURRENT_VERSION\\n- CURRENT_PROTOCOL_VERSION\\n- Model {model}\\nSTAGE1_OK'\n"
            "    print(json.dumps({'type': 'text', 'part': {'type': 'text', 'text': txt}}))\n"
            "print(json.dumps({'type': 'step_finish', 'part': {'tokens': {'input': 50, 'output': 20}}}))\n"
            "sys.exit(0)\n"
        )
        shim = self._make_opencode_shim(shim_code)

        # Write a .env in the temp fixture repo so model resolves from .env
        textio.write_text(
            os.path.join(self.repo, ".along", ".env"),
            "ALONG_OPENCODE_MODEL=DeepSeek-A-Test\n",
            newline="\n",
        )
        # Provide minimal target file referenced in pipeline prompt
        ver_file = os.path.join(self.repo, "scripts", "alongkit", "version.py")
        os.makedirs(os.path.dirname(ver_file), exist_ok=True)
        textio.write_text(ver_file, 'CURRENT_VERSION = "4.9.1"\n', newline="\n")

        with tempfile.TemporaryDirectory() as out_dir:
            events_file = os.path.join(out_dir, "run.events.jsonl")
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("ALONG_OPENCODE_MODEL", None)
                res = orchestrator.run_pipeline_orchestration(
                    pipeline=PIPELINE_FIXTURE_PATH,
                    repo_root=self.repo,
                    set_vars={"out_dir": out_dir},
                    events_file=events_file,
                    runner_factory=lambda runtime, **kw: OpenCodeRunner(
                        binary_path=shim,
                        **kw,
                    ),
                )
            self.assertEqual(res["status"], "completed", res)
            s1_path = os.path.join(out_dir, "stage1-summary.md")
            s2_path = os.path.join(out_dir, "stage2-verified.md")
            self.assertTrue(os.path.isfile(s1_path))
            self.assertTrue(os.path.isfile(s2_path))
            s1_txt = textio.read_text(s1_path)
            s2_txt = textio.read_text(s2_path)
            self.assertIn("STAGE1_OK", s1_txt)
            self.assertIn("DeepSeek-A-Test", s1_txt)
            self.assertIn("STAGE2_OK", s2_txt)
            self.assertIn("VERDICT: PASS", s2_txt)

    def test_simulated_pi_pipeline_with_env_interpolation(self) -> None:
        shim_py = os.path.join(self.repo, "fake_pi_pipe.py")
        textio.write_text(
            shim_py,
            (
                "import json, sys\n"
                "prompt = sys.stdin.read()\n"
                "args = sys.argv[1:]\n"
                "model = args[args.index('--model') + 1] if '--model' in args else ''\n"
                "thinking = args[args.index('--thinking') + 1] if '--thinking' in args else ''\n"
                "out_txt = f'Pi ran model={model} thinking={thinking}\\nVERDICT: PASS'\n"
                "print(json.dumps({'type': 'message_end', 'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': out_txt}], 'usage': {'input': 30, 'output': 15}, 'stopReason': 'stop'}}))\n"
            ),
            newline="\n",
        )
        if os.name == "nt":
            shim_bin = os.path.join(self.repo, "fake_pi_pipe.cmd")
            textio.write_text(shim_bin, f'@echo off\r\n"{sys.executable}" "{shim_py}" %*\r\n', newline="\r\n")
        else:
            shim_bin = os.path.join(self.repo, "fake_pi_pipe.sh")
            textio.write_text(shim_bin, f'#!/bin/sh\nexec "{sys.executable}" "{shim_py}" "$@"\n', newline="\n")
            os.chmod(shim_bin, 0o755)

        textio.write_text(
            os.path.join(self.repo, ".along", ".env"),
            "PI_TEST_MODEL=openrouter/qwen/qwen3-coder\nPI_TEST_THINKING=medium\n",
            newline="\n",
        )
        with tempfile.TemporaryDirectory() as out_dir:
            spec = {
                "name": "pi-stage-pipe",
                "defaults": {
                    "runtime": "pi",
                    "model": "${PI_TEST_MODEL}",
                    "effort": "${PI_TEST_THINKING}",
                },
                "stages": [
                    {
                        "id": "review",
                        "prompt": "Verify repo state",
                        "output_file": os.path.join(out_dir, "review.md"),
                        "expect_verdict": True,
                    }
                ],
            }
            res = orchestrator.run_pipeline_orchestration(
                pipeline=spec,
                repo_root=self.repo,
                runner_factory=lambda runtime, **kw: PiRunner(binary_path=shim_bin, **kw),
            )
            self.assertEqual(res["status"], "completed", res)
            review_txt = textio.read_text(os.path.join(out_dir, "review.md"))
            self.assertIn("model=openrouter/qwen/qwen3-coder", review_txt)
            self.assertIn("thinking=medium", review_txt)
            self.assertIn("VERDICT: PASS", review_txt)

    def test_cli_pipeline_dry_run_and_standalone_directory(self) -> None:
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
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = handle_orchestrate_command(
                self.repo,
                ["pipeline", PIPELINE_FIXTURE_PATH, "--set", "out_dir=testing/opencode-smoke", "--dry-run", "--json"],
            )
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["status"], "dry-run")
        self.assertEqual(len(payload["stages"]), 2)

        # Verify standalone directory without .along/ works via along_exec.py
        with tempfile.TemporaryDirectory() as bare_dir:
            pipe_path = os.path.join(bare_dir, "pipe.yaml")
            cmd_yaml = json.dumps(f'"{sys.executable}" -c "print(1)"')
            textio.write_text(
                pipe_path,
                f"name: bare-smoke\nstages:\n  - id: hello\n    run: {cmd_yaml}\n",
                newline="\n",
            )
            along_exec = os.path.join(SCRIPTS_DIR, "along_exec.py")
            from alongkit import proc
            proc_res = proc.run_capture(
                [sys.executable, along_exec, "orchestrate", "pipeline", pipe_path, "--json"],
                cwd=bare_dir,
            )
            self.assertTrue(proc_res.ok, proc_res.stderr)
            out_json = json.loads(proc_res.stdout)
            self.assertEqual(out_json["status"], "completed")

    def test_skills_prompt_file_along_rewrite_and_needs_input(self) -> None:
        skill_dir = os.path.join(self.repo, "skills", "custom-skill")
        os.makedirs(skill_dir, exist_ok=True)
        textio.write_text(
            os.path.join(skill_dir, "SKILL.md"),
            "# Custom Skill\nUse strict checks.\n",
            newline="\n",
        )
        prompt_path = os.path.join(self.repo, "prompts", "stage1.md")
        os.makedirs(os.path.dirname(prompt_path), exist_ok=True)
        textio.write_text(prompt_path, "Inspect {target_dir} carefully.\n", newline="\n")

        seen_briefs: list[str] = []

        def _capture_script(runner, brief, role, model, effort, step):
            seen_briefs.append(brief)
            return {"outcome": "done", "text": "skill output"}

        with tempfile.TemporaryDirectory() as out_dir:
            spec = {
                "name": "skills-and-along",
                "vars": {
                    "out_dir": "default-out",
                    "target_dir": "{out_dir}/nested",
                },
                "stages": [
                    {
                        "id": "help_cmd",
                        "run": "along --help",
                    },
                    {
                        "id": "prompted",
                        "runtime": "claude",
                        "skills": ["custom-skill"],
                        "prompt_file": "prompts/stage1.md",
                        "output_file": "{target_dir}/result.md",
                    },
                ],
            }
            with mock.patch("alongkit.orchestrator.shutil.which", return_value=None):
                res = orchestrator.run_pipeline_orchestration(
                    pipeline=spec,
                    repo_root=self.repo,
                    set_vars={"out_dir": out_dir},
                    runner_factory=lambda runtime, **kw: ScriptedPipelineRunner(_capture_script, **kw),
                )
            self.assertEqual(res["status"], "completed", res)
            self.assertEqual(res["stages"][0]["exit_code"], 0)
            self.assertIn("along", res["stages"][0]["stdout"].lower())
            self.assertEqual(len(seen_briefs), 1)
            self.assertIn("### Skill: custom-skill", seen_briefs[0])
            self.assertIn("Use strict checks.", seen_briefs[0])
            expected_target = f"{out_dir}/nested"
            self.assertIn(f"Inspect {expected_target} carefully.", seen_briefs[0])
            self.assertTrue(os.path.isfile(os.path.join(out_dir, "nested", "result.md")))

        # needs-input pauses cleanly when interactive: true, and fails fast when interactive: false or autonomous
        needs_res = orchestrator.run_pipeline_orchestration(
            pipeline={
                "name": "needs-input-pipe",
                "stages": [
                    {"id": "ask", "runtime": "claude", "prompt": "Need decision", "interactive": True},
                    {"id": "after", "run": "echo unreachable"},
                ],
            },
            repo_root=self.repo,
            runner_factory=lambda runtime, **kw: ScriptedPipelineRunner(
                lambda **kw2: {"outcome": "needs-input", "text": "clarify?"},
                **kw,
            ),
        )
        self.assertEqual(needs_res["status"], "needs-input")
        self.assertEqual(needs_res["paused_stage"], "ask")
        self.assertEqual(needs_res["paused_stage_index"], 0)
        ev_names = [e["event"] for e in needs_res["events"]]
        self.assertIn("needs_input", ev_names)
        self.assertEqual(ev_names[-1], "run_finished")
        self.assertEqual(len(needs_res["stages"]), 1)

        # Default interactive: false fails fast without triggering on_fail
        fail_fast_res = orchestrator.run_pipeline_orchestration(
            pipeline={
                "name": "needs-input-fail-fast",
                "stages": [
                    {"id": "ask", "runtime": "claude", "prompt": "Need decision", "on_fail": "ask", "max_retries": 2},
                ],
            },
            repo_root=self.repo,
            runner_factory=lambda runtime, **kw: ScriptedPipelineRunner(
                lambda **kw2: {"outcome": "needs-input", "text": "clarify?"},
                **kw,
            ),
        )
        self.assertEqual(fail_fast_res["status"], "failed")
        self.assertIn("requires interactive operator input in unattended run", fail_fast_res["reason"])
        self.assertEqual(len(fail_fast_res["stages"]), 1)

        # allow_needs_input: true alias works identically to interactive: true
        alias_cfg = orchestration_profiles.load_pipeline_config(
            {
                "name": "alias-ni",
                "stages": [{"id": "ask", "run": f'"{sys.executable}" -c "import sys; sys.exit(3)"', "allow_needs_input": True}],
            },
            repo_root=self.repo,
        )
        self.assertTrue(alias_cfg["stages"][0]["interactive"])

    def test_checkpoint_pause_and_resume_from_stage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            cp_path = os.path.join(tmp_dir, "run.checkpoint.json")
            marker_path = os.path.join(tmp_dir, "stage1.count")
            s1_cmd = (
                f'"{sys.executable}" -c "p=r\'{marker_path}\'; '
                'n=int(open(p).read())+1 if __import__(\'os\').path.exists(p) else 1; '
                'open(p,\'w\').write(str(n))"'
            )
            spec = {
                "name": "cp-resume-pipe",
                "vars": {"target_msg": "saved-var"},
                "stages": [
                    {"id": "step_one", "run": s1_cmd},
                    {"id": "step_two", "runtime": "claude", "prompt": "Check {target_msg}", "interactive": True},
                    {"id": "step_three", "run": f'"{sys.executable}" -c "print(\'resumed-ok\')"'},
                ],
            }

            buf = io.StringIO()
            with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as tf:
                import ruamel.yaml
                yaml_io = ruamel.yaml.YAML()
                yaml_io.dump(spec, tf)
                pipe_file = tf.name

            try:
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
                # 1. Run until step_two pauses with needs-input (CLI exit 3). The runtime preflight
                # resolves a stand-in binary: the host PATH may have no 'claude' (CI does not).
                with mock.patch("alongkit.inference.health", return_value=True), \
                     mock.patch("alongkit.service_config.resolve_runner_binary", return_value=sys.executable), \
                     mock.patch("alongkit.orchestrator.get_runner", side_effect=lambda runtime, **kw: ScriptedPipelineRunner(
                         lambda **kw2: {"outcome": "needs-input", "text": "waiting for user"}, **kw
                     )):
                    with redirect_stdout(buf):
                        rc = handle_orchestrate_command(
                            self.repo,
                            ["pipeline", pipe_file, "--transport", "oneshot", "--checkpoint-file", cp_path, "--set", "target_msg=custom-val", "--json"],
                        )
                self.assertEqual(rc, 3)
                paused = json.loads(buf.getvalue())
                self.assertEqual(paused["status"], "needs-input")
                self.assertEqual(paused["paused_stage"], "step_two")
                self.assertEqual(paused["paused_stage_index"], 1)
                self.assertEqual(paused["checkpoint_file"], os.path.abspath(cp_path))
                self.assertTrue(os.path.isfile(cp_path))
                self.assertEqual(textio.read_text(marker_path).strip(), "1")

                # 2. Resume via --checkpoint-file --resume (without repeating --set)
                seen_prompts: list[str] = []
                buf_res = io.StringIO()
                with mock.patch("alongkit.inference.health", return_value=True), \
                     mock.patch("alongkit.service_config.resolve_runner_binary", return_value=sys.executable), \
                     mock.patch("alongkit.orchestrator.get_runner", side_effect=lambda runtime, **kw: ScriptedPipelineRunner(
                         lambda brief, **kw2: (seen_prompts.append(brief), {"outcome": "done", "text": "ok"})[1], **kw
                     )):
                    with redirect_stdout(buf_res):
                        rc_res = handle_orchestrate_command(
                            self.repo,
                            ["pipeline", "--transport", "oneshot", "--checkpoint-file", cp_path, "--resume", "--json"],
                        )
                self.assertEqual(rc_res, 0)
                resumed = json.loads(buf_res.getvalue())
                self.assertEqual(resumed["status"], "completed")
                self.assertEqual(resumed["run_id"], paused["run_id"])
                self.assertEqual(resumed["resumed_from"], "step_two")
                self.assertEqual(resumed["skipped_stages"], ["step_one"])
                self.assertEqual([s["id"] for s in resumed["stages"]], ["step_two", "step_three"])
                self.assertEqual(textio.read_text(marker_path).strip(), "1", "Completed stage must not re-run on resume")
                self.assertIn("Check custom-val", seen_prompts[0])
            finally:
                if os.path.isfile(pipe_file):
                    os.unlink(pipe_file)

    def test_unset_env_model_normalizes_to_none_and_omits_opencode_flag(self) -> None:
        isolated_pipe = os.path.join(self.repo, "opencode-two-stage.yaml")
        shutil.copy2(PIPELINE_FIXTURE_PATH, isolated_pipe)
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ALONG_OPENCODE_MODEL", None)
            cfg = orchestration_profiles.load_pipeline_config(isolated_pipe, repo_root=self.repo)
            self.assertIsNone(cfg["defaults"]["model"])
            self.assertIsNone(cfg["stages"][0]["model"])
            dry_res = orchestrator.run_pipeline_orchestration(
                isolated_pipe,
                repo_root=self.repo,
                dry_run=True,
                runner_factory=lambda runtime, **kw: OpenCodeRunner(binary_path="opencode-bin", **kw),
            )
            self.assertEqual(dry_res["status"], "dry-run")
            self.assertIsNone(dry_res["stages"][0]["model"])
            self.assertNotIn("-m", dry_res["stages"][0]["command"])

            # Explicit CLI override still applies cleanly
            dry_override = orchestrator.run_pipeline_orchestration(
                isolated_pipe,
                repo_root=self.repo,
                overrides={"model": "provider/custom-model"},
                dry_run=True,
                runner_factory=lambda runtime, **kw: OpenCodeRunner(binary_path="opencode-bin", **kw),
            )
            self.assertEqual(dry_override["stages"][0]["model"], "provider/custom-model")
            self.assertIn("-m", dry_override["stages"][0]["command"])
            self.assertIn("provider/custom-model", dry_override["stages"][0]["command"])


class TestPipelineAndRunPreflight(unittest.TestCase):
    """Verify fail-fast preflight on agent pipelines and along run, while shell pipelines pass."""

    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-test-pipe-preflight-")
        self.iso_home = tempfile.mkdtemp(prefix="along-test-pipe-home-")
        self.env = {
            "HOME": self.iso_home,
            "USERPROFILE": self.iso_home,
            "ALONG_HOME": os.path.join(self.iso_home, ".along"),
        }

    def tearDown(self) -> None:
        shutil.rmtree(self.repo, ignore_errors=True)
        shutil.rmtree(self.iso_home, ignore_errors=True)

    def test_agent_pipeline_fails_fast_before_preceding_run_stage_and_events(self) -> None:
        marker = os.path.join(self.repo, "ran_stage_1.txt")
        events_file = os.path.join(self.repo, "events.jsonl")
        spec = {
            "name": "mixed-pipe",
            "stages": [
                {"id": "prep", "run": f'"{sys.executable}" -c "open({marker!r}, \'w\').write(\'1\')"'},
                {"id": "agent_step", "prompt": "Do work"},
            ],
        }
        with mock.patch.dict(os.environ, self.env, clear=True), mock.patch("shutil.which", return_value=None):
            orch = orchestrator.PipelineOrchestrator(
                pipeline=spec,
                repo_root=self.repo,
                events_file=events_file,
                dry_run=False,
            )
            with self.assertRaises(service_config.RuntimeNotConfiguredError) as ctx:
                orch.run()
        self.assertIn("along config set --runtime", str(ctx.exception))
        self.assertFalse(os.path.exists(marker))
        self.assertFalse(os.path.exists(events_file))

    def test_shell_only_pipeline_succeeds_without_runtime(self) -> None:
        spec = {
            "name": "shell-only",
            "stages": [
                {"id": "s1", "run": f'"{sys.executable}" -c "print(\'ok\')"'},
            ],
        }
        with mock.patch.dict(os.environ, self.env, clear=True), mock.patch("shutil.which", return_value=None):
            res = orchestrator.run_pipeline_orchestration(pipeline=spec, repo_root=self.repo, dry_run=False)
        self.assertEqual(res["status"], "completed")

    def test_dry_run_pipeline_with_unset_runtime_shows_unset(self) -> None:
        with mock.patch.dict(os.environ, self.env, clear=True), mock.patch("shutil.which", return_value=None):
            res = orchestrator.run_pipeline_orchestration(pipeline="team-loop", repo_root=self.repo, dry_run=True)
        self.assertEqual(res["status"], "dry-run")
        self.assertEqual(res["stages"][0]["runtime"], "unset")

    def test_along_run_preflight_checks_binary_and_honors_override(self) -> None:
        from alongkit import hostconfig
        os.makedirs(self.env["ALONG_HOME"], exist_ok=True)
        textio.write_text(
            os.path.join(self.env["ALONG_HOME"], "config.yaml"),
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
        self.addCleanup(hostconfig.clear_cache)
        with mock.patch.dict(os.environ, self.env, clear=True), \
             mock.patch("shutil.which", return_value=None), \
             mock.patch("alongkit.inference.health", return_value=True):
            err_buf = io.StringIO()
            with redirect_stderr(err_buf):
                rc = handle_run_command(self.repo, ["codex", "--adhoc", "--brief", "hi"])
            self.assertEqual(rc, 1)
            self.assertIn("codex", err_buf.getvalue())
            self.assertIn("along config set --runtime", err_buf.getvalue())

            # --dry-run skips binary preflight
            out_buf = io.StringIO()
            with redirect_stdout(out_buf):
                rc_dry = handle_run_command(self.repo, ["codex", "--adhoc", "--dry-run", "--brief", "hi"])
            self.assertEqual(rc_dry, 0)

        # --binary pointing to existing executable file passes preflight
        fake_bin = os.path.join(self.iso_home, "fake-codex.cmd")
        textio.write_text(fake_bin, "@echo off\n", newline="\n")
        with mock.patch.dict(os.environ, self.env, clear=True), \
             mock.patch("shutil.which", return_value=None), \
             mock.patch("alongkit.inference.health", return_value=True):
            with mock.patch("alongkit.runner.codex.CodexRunner.execute_run", return_value={"outcome": "done", "exit_code": 0}):
                out_buf2 = io.StringIO()
                with redirect_stdout(out_buf2):
                    rc_bin = handle_run_command(
                        self.repo, ["codex", "--adhoc", "--binary", fake_bin, "--brief", "hi"]
                    )
                self.assertEqual(rc_bin, 0)


class TestLiveOpenCodePipeline(unittest.TestCase):
    """Opt-in real OpenCode two-stage pipeline integration test."""

    @unittest.skipUnless(
        os.environ.get("ALONG_LIVE_LLM_TESTS") == "1",
        "Set ALONG_LIVE_LLM_TESTS=1 to run live OpenCode integration test",
    )
    def test_live_opencode_two_stage_pipeline(self) -> None:
        if shutil.which("opencode") is None:
            self.skipTest("opencode binary not installed on PATH")
        repo_root = os.path.dirname(TESTS_DIR)
        with tempfile.TemporaryDirectory() as out_dir:
            events_file = os.path.join(out_dir, "live.events.jsonl")
            res = orchestrator.run_pipeline_orchestration(
                pipeline=PIPELINE_FIXTURE_PATH,
                repo_root=repo_root,
                set_vars={"out_dir": out_dir},
                events_file=events_file,
            )
            self.assertEqual(res["status"], "completed", f"Live OpenCode failed: {res}")
            s1_path = os.path.join(out_dir, "stage1-summary.md")
            s2_path = os.path.join(out_dir, "stage2-verified.md")
            self.assertTrue(os.path.isfile(s1_path) and os.path.getsize(s1_path) > 0)
            self.assertTrue(os.path.isfile(s2_path) and os.path.getsize(s2_path) > 0)


if __name__ == "__main__":
    unittest.main()
