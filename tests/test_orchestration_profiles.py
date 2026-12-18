#!/usr/bin/env python3
"""
tests/test_orchestration_profiles.py - Hermetic tests for orchestration profiles and resolution.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from alongkit import orchestration_profiles, orchestrator


class TestOrchestrationProfiles(unittest.TestCase):
    def test_list_profile_names_includes_builtins(self) -> None:
        names = orchestration_profiles.list_profile_names()
        self.assertIn("direct", names)
        self.assertIn("team-native", names)
        self.assertIn("cross-tiered", names)

    def test_builtin_profiles_are_valid(self) -> None:
        with tempfile.TemporaryDirectory() as empty_home:
            clean_env = {"HOME": empty_home, "USERPROFILE": empty_home, "ALONG_HOME": os.path.join(empty_home, ".along")}
            with mock.patch.dict(os.environ, clean_env, clear=True):
                for name in ("direct", "team-native", "cross-tiered"):
                    profile = orchestration_profiles.resolve_orchestration_profile(name, repo_root=empty_home)
                    self.assertEqual(profile["name"], name)
                    valid, errors = orchestration_profiles.validate_profile_dict(profile)
                    self.assertTrue(valid, f"Built-in profile '{name}' failed validation: {errors}")
                direct_p = orchestration_profiles.resolve_orchestration_profile("direct", repo_root=empty_home)
                for r_name in orchestration_profiles.SUPPORTED_ROLES:
                    self.assertIsNone(direct_p["roles"][r_name]["runtime"])
                cross_p = orchestration_profiles.resolve_orchestration_profile("cross-tiered", repo_root=empty_home)
                self.assertEqual(cross_p["roles"]["implementer"]["runtime"], "opencode")
                self.assertEqual(cross_p["roles"]["scout"]["runtime"], "claude-code")

    def test_implicit_profiles_and_pipelines_inherit_repo_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            clean_env = {"HOME": tmpdir, "USERPROFILE": tmpdir, "ALONG_HOME": os.path.join(tmpdir, ".along")}
            repo_dir = os.path.join(tmpdir, "repo")
            os.makedirs(os.path.join(repo_dir, ".along"), exist_ok=True)
            with mock.patch.dict(os.environ, clean_env, clear=True):
                # Unconfigured pipeline leaves agent stage runtime as None
                unconf = orchestration_profiles.resolve_pipeline_config("team-loop", repo_root=repo_dir)
                self.assertIsNone(unconf["stages"][0]["runtime"])
                self.assertIsNone(unconf["defaults"]["runtime"])

                # Repo .along/config.yaml provides defaults for direct/team-native and pipelines
                with open(os.path.join(repo_dir, ".along", "config.yaml"), "w", encoding="utf-8") as fh:
                    fh.write("runtime: codex\nmodel: o3-mini\neffort: high\n")

                direct_p = orchestration_profiles.resolve_orchestration_profile("direct", repo_root=repo_dir)
                self.assertEqual(direct_p["roles"]["implementer"]["runtime"], "codex")
                self.assertEqual(direct_p["roles"]["implementer"]["model"], "o3-mini")
                self.assertEqual(direct_p["roles"]["implementer"]["effort"], "high")

                pipe = orchestration_profiles.resolve_pipeline_config("team-loop", repo_root=repo_dir)
                self.assertEqual(pipe["stages"][0]["runtime"], "codex")
                self.assertEqual(pipe["stages"][0]["model"], "o3-mini")
                self.assertEqual(pipe["stages"][0]["effort"], "high")

    def test_load_custom_profile_from_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            pdir = orchestration_profiles.get_profiles_dir(tmpdir)
            os.makedirs(pdir, exist_ok=True)
            custom_file = os.path.join(pdir, "custom-deepseek.json")
            with open(custom_file, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "name": "custom-deepseek",
                        "mode": "cross-runtime",
                        "workspace": "worktree",
                        "timeout": 2400,
                        "roles": {
                            "scout": {"runtime": "claude-code", "model": "claude-3-7-sonnet"},
                            "architect": {"runtime": "claude-code", "model": "claude-3-7-sonnet"},
                            "implementer": {"runtime": "opencode", "model": "deepseek-coder"},
                            "reviewer": {"runtime": "codex", "model": "o3-mini"},
                        },
                    },
                    f,
                )

            names = orchestration_profiles.list_profile_names(repo_root=tmpdir)
            self.assertIn("custom-deepseek", names)

            resolved = orchestration_profiles.resolve_orchestration_profile("custom-deepseek", repo_root=tmpdir)
            self.assertEqual(resolved["name"], "custom-deepseek")
            self.assertEqual(resolved["mode"], "cross-runtime")
            self.assertEqual(resolved["workspace"], "worktree")
            self.assertEqual(resolved["roles"]["implementer"]["runtime"], "opencode")
            self.assertEqual(resolved["roles"]["reviewer"]["runtime"], "codex")

    def test_validation_rejects_invalid_runtime_or_mode(self) -> None:
        bad_profile = {
            "name": "bad",
            "mode": "invalid-mode",
            "roles": {
                "scout": {"runtime": "non-existent-runner"},
            },
        }
        valid, errors = orchestration_profiles.validate_profile_dict(bad_profile)
        self.assertFalse(valid)
        self.assertTrue(any("invalid-mode" in err.lower() for err in errors))

    def test_overrides_cascade(self) -> None:
        profile = orchestration_profiles.resolve_orchestration_profile(
            "cross-tiered",
            overrides={"model": "test-override-model", "timeout": 999},
        )
        for r_name in orchestration_profiles.SUPPORTED_ROLES:
            self.assertEqual(profile["roles"][r_name]["model"], "test-override-model")
            self.assertEqual(profile["roles"][r_name]["timeout"], 999)

    def test_orchestrator_load_role_config_with_profile(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            pdir = orchestration_profiles.get_profiles_dir(tmpdir)
            os.makedirs(pdir, exist_ok=True)
            custom_file = os.path.join(pdir, "hybrid.json")
            with open(custom_file, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "name": "hybrid",
                        "mode": "cross-runtime",
                        "roles": {
                            "scout": {"runtime": "claude-code"},
                            "architect": {"runtime": "claude-code"},
                            "implementer": {"runtime": "opencode"},
                            "reviewer": {"runtime": "codex"},
                        },
                    },
                    f,
                )

            role_cfg = orchestrator.load_role_config(repo_root=tmpdir, profile="hybrid")
            self.assertEqual(role_cfg["implementer"]["runtime"], "opencode")
            self.assertEqual(role_cfg["reviewer"]["runtime"], "codex")

    def test_builtin_pipelines_and_alias_resolution(self) -> None:
        names = orchestration_profiles.list_pipeline_names()
        self.assertIn("webdev-verify", names)
        self.assertIn("webdev-compile-and-verify", names)
        self.assertIn("team-loop", names)

        with tempfile.TemporaryDirectory() as tmpdir:
            along_dir = os.path.join(tmpdir, ".along")
            os.makedirs(along_dir, exist_ok=True)
            env_file = os.path.join(along_dir, ".env")
            with open(env_file, "w", encoding="utf-8") as fh:
                fh.write("ALONG_PIPELINE_RUNTIME=opencode\n")

            cfg_verify = orchestration_profiles.resolve_pipeline_config(
                "webdev-verify",
                repo_root=tmpdir,
                overrides={"model": "DeepSeek-V3", "effort": "high"},
                set_vars={"input": "tests/chk.md", "out": "testing/out.yaml", "issue": "feat--demo"},
            )
            cfg_alias = orchestration_profiles.resolve_pipeline_config(
                "webdev-compile-and-verify",
                repo_root=tmpdir,
                overrides={"model": "DeepSeek-V3", "effort": "high"},
                set_vars={"input": "tests/chk.md", "out": "testing/out.yaml", "issue": "feat--demo"},
            )
            self.assertEqual(cfg_verify["name"], "webdev-verify")
            self.assertEqual(cfg_alias["name"], "webdev-verify")
            self.assertEqual([s["id"] for s in cfg_verify["stages"]], ["scaffold", "compile_scenario", "verify_browser"])
            self.assertEqual(cfg_verify["stages"], cfg_alias["stages"])
            self.assertIn('--issue "feat--demo"', cfg_verify["stages"][0]["run"])
            self.assertEqual(cfg_verify["stages"][1]["runtime"], "opencode")
            self.assertEqual(cfg_verify["stages"][1]["model"], "DeepSeek-V3")
            self.assertEqual(cfg_verify["stages"][1]["effort"], "high")
            self.assertTrue(cfg_verify["stages"][2]["interactive"])

            cfg_team = orchestration_profiles.resolve_pipeline_config(
                "team-loop",
                repo_root=tmpdir,
                overrides={"runtime": "codex", "model": "o3-mini"},
                set_vars={"task": "Fix parser bug", "out_dir": "out/team"},
            )
            self.assertEqual([s["id"] for s in cfg_team["stages"]], ["implement", "test", "review"])
            self.assertEqual(cfg_team["stages"][0]["runtime"], "codex")
            self.assertEqual(cfg_team["stages"][0]["model"], "o3-mini")
            self.assertIn("Fix parser bug", cfg_team["stages"][0]["prompt"])
            self.assertEqual(cfg_team["stages"][1]["on_fail"], "implement")
            self.assertEqual(cfg_team["stages"][2]["output_file"], "out/team/review.md")
            self.assertTrue(cfg_team["stages"][2]["expect_verdict"])

    def test_repo_orchestration_template_overrides_builtin(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            pdir = orchestration_profiles.get_profiles_dir(tmpdir)
            os.makedirs(pdir, exist_ok=True)
            with open(os.path.join(pdir, "webdev-verify.yaml"), "w", encoding="utf-8") as fh:
                fh.write(
                    "name: webdev-verify\n"
                    "vars:\n"
                    "  input: default.md\n"
                    "stages:\n"
                    "  - id: custom_only\n"
                    "    run: echo {input}\n"
                )
            with open(os.path.join(pdir, "custom-pipe.yaml"), "w", encoding="utf-8") as fh:
                fh.write("name: custom-pipe\nstages:\n  - id: s1\n    run: echo ok\n")

            listed = orchestration_profiles.list_pipeline_names(repo_root=tmpdir)
            self.assertIn("custom-pipe", listed)
            self.assertNotIn("direct", listed)

            for name in ("webdev-verify", "webdev-compile-and-verify"):
                resolved = orchestration_profiles.resolve_pipeline_config(
                    name, repo_root=tmpdir, set_vars={"input": "override.md"}
                )
                self.assertEqual([s["id"] for s in resolved["stages"]], ["custom_only"])
                self.assertEqual(resolved["stages"][0]["run"], "echo override.md")

    def test_pipeline_run_preserves_shell_var(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            pipe = {
                "name": "shell-var-pipe",
                "stages": [
                    {"id": "s1", "run": "echo ${HOME} && true"},
                    {"id": "s2", "type": "run", "command": "echo ${USER}"},
                ],
            }
            with mock.patch.dict(os.environ, {"HOME": "/fake-home", "USER": "fake-user"}):
                resolved = orchestration_profiles.resolve_pipeline_config(pipe, repo_root=tmpdir)
            self.assertEqual(resolved["stages"][0]["run"], "echo ${HOME} && true")
            self.assertEqual(resolved["stages"][1]["command"], "echo ${USER}")

    def test_pipeline_prompt_preserves_literal(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            pipe = {
                "name": "prompt-preserve-pipe",
                "stages": [
                    {"id": "s1", "prompt": "Keep literal ${API_KEY} and ${HOME}"},
                ],
            }
            with mock.patch.dict(os.environ, {"API_KEY": "should-not-expand", "HOME": "/fake-home"}):
                resolved = orchestration_profiles.resolve_pipeline_config(pipe, repo_root=tmpdir)
            self.assertEqual(resolved["stages"][0]["prompt"], "Keep literal ${API_KEY} and ${HOME}")

    def test_pipeline_runtime_interpolated(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            with mock.patch.dict(os.environ, {"ALONG_PIPELINE_RUNTIME": "codex"}):
                resolved = orchestration_profiles.resolve_pipeline_config("team-loop", repo_root=tmpdir)
            self.assertEqual(resolved["defaults"]["runtime"], "codex")
            self.assertEqual(resolved["stages"][0]["runtime"], "codex")

    def test_prompt_file_compose_interpolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            os.makedirs(os.path.join(tmpdir, ".along"), exist_ok=True)
            prompt_path = os.path.join(tmpdir, "prompt.md")
            with open(prompt_path, "w", encoding="utf-8") as fh:
                fh.write("Target=${TARGET:-fallback} Lit=$${KEEP}")
            pipe = {
                "name": "prompt-file-pipe",
                "defaults": {"runtime": "codex"},
                "stages": [{"id": "s1", "prompt_file": "prompt.md"}],
            }
            with mock.patch.dict(os.environ, {"TARGET": "prod", "KEEP": "nope"}):
                orch = orchestrator.PipelineOrchestrator(pipe, repo_root=tmpdir, dry_run=True)
                brief, _ = orch._build_agent_brief(orch.config["stages"][0], tmpdir, None, 1)
            self.assertEqual(brief.strip(), "Target=prod Lit=${KEEP}")


if __name__ == "__main__":
    unittest.main()
