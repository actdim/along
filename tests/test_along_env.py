#!/usr/bin/env python3
"""
tests/test_along_env.py - Tests for along env isolated Docker environment manager.
[feat--isolated-environment-docker]
[bug--autonomous-container-build-and-firewall]
"""

from __future__ import annotations

import io
import json
import os
import re
import stat
import sys
import unittest
from unittest.mock import patch

if not os.environ.get("ALONG_TEST_RUNNER"):
    raise SystemExit(
        "[Error] Tests must not be run directly or via standard test commands (unittest/pytest).\n"
        "To run tests with automatically resolved dependencies, use the official project entry point:\n"
        "    python .along/scripts/test.py"
    )

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
for _p in (SCRIPTS_DIR, TESTS_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hermetic
from alongkit import environment, proc, textio, yamlcfg
from alongkit.exceptions import CommandError
from alongkit.commands.env import handle_env_command

ALONG_EXEC = os.path.join(SCRIPTS_DIR, "along_exec.py")
ALONG_ENV = os.path.join(SCRIPTS_DIR, "along_env.py")


class TestEnvConfigAndCompose(unittest.TestCase):
    """Test environment configuration loading, saving, and compose synthesis."""

    def setUp(self):
        self.tmp_dir = hermetic.temp_dir(self, "env")
        self.along_home = hermetic.along_home(self)

    def test_resolve_env_dir(self):
        """Path resolution properly handles base dir and specific env dir."""
        resolved = environment.resolve_env_dir("proj1", base_dir=self.tmp_dir)
        self.assertEqual(resolved, os.path.join(self.tmp_dir, "proj1"))

        # Passing env directory itself as base_dir
        specific = os.path.join(self.tmp_dir, "proj1")
        self.assertEqual(environment.resolve_env_dir("proj1", base_dir=specific), specific)

        # Empty name raises ValueError
        with self.assertRaises(ValueError):
            environment.resolve_env_dir("")

    def test_save_and_load_config_stays_under_20_lines(self):
        """config.yaml default environment configuration must stay under 20 non-blank lines."""
        env_dir = os.path.join(self.tmp_dir, "myproj")
        config = {
            "name": "myproj",
            "repo": "https://github.com/actdim/along.git",
            "branch": "develop",
            "runtimes": ["claude-code", "opencode"],
            "telegram_chat_id": "12345",
            "egress_allowlist": ["custom.api.io"],
            "image": "actdim/along-autonomous:latest",
            "gvisor": False,
        }
        config_file = environment.save_env_config(env_dir, config)
        self.assertTrue(os.path.exists(config_file))
        self.assertEqual(os.path.basename(config_file), "config.yaml")

        with open(config_file, "r", encoding="utf-8") as f:
            lines = [ln for ln in f.readlines() if ln.strip()]
        self.assertLess(len(lines), 20, f"config.yaml must stay under 20 lines (got {len(lines)})")

        loaded = environment.load_env_config(env_dir)
        self.assertEqual(loaded["name"], "myproj")
        self.assertEqual(loaded["repo"], "https://github.com/actdim/along.git")
        self.assertEqual(loaded["branch"], "develop")
        self.assertEqual(loaded["runtimes"], ["claude-code", "opencode"])
        self.assertEqual(loaded["telegram_chat_id"], "12345")
        self.assertEqual(loaded["egress_allowlist"], ["custom.api.io"])

    def test_ensure_dotenv_file_template(self):
        """Names-only .env template contains referenced vars plus defaults and is not overwritten."""
        env_dir = os.path.join(self.tmp_dir, "dotenv-test")
        config_text = (
            "version: 1\n"
            "inference:\n"
            "  endpoints:\n"
            "    local:\n"
            '      api_key: "${LOCAL_API_KEY}"\n'
            '      base_url: "${LOCAL_URL:-http://127.0.0.1:8080}"\n'
            '      note: "$${IGNORED_ESCAPED}"\n'
        )
        dotenv_file = environment.ensure_dotenv_file(env_dir, config_text)
        self.assertTrue(os.path.exists(dotenv_file))
        self.assertEqual(os.path.basename(dotenv_file), ".env")

        if os.name != "nt":
            mode = stat.S_IMODE(os.stat(dotenv_file).st_mode)
            self.assertEqual(mode, 0o600)

        content = textio.read_text(dotenv_file, strict=True)
        non_comment = [
            ln.strip() for ln in content.splitlines()
            if ln.strip() and not ln.strip().startswith("#")
        ]
        for ln in non_comment:
            self.assertRegex(ln, r"^[A-Z0-9_]+=$")

        self.assertEqual(
            non_comment,
            ["GITHUB_TOKEN=", "LOCAL_API_KEY=", "LOCAL_URL=", "TELEGRAM_BOT_TOKEN="],
        )
        self.assertNotIn("IGNORED_ESCAPED", content)
        self.assertNotIn("ALONG_AUTONOMOUS", content)

        # Calling again does not overwrite custom content
        with open(dotenv_file, "a", encoding="utf-8") as f:
            f.write("CUSTOM_KEY=custom_value\n")
        environment.ensure_dotenv_file(env_dir, config_text)
        self.assertIn("CUSTOM_KEY=custom_value", textio.read_text(dotenv_file, strict=True))

    def test_generate_compose_yaml_deterministic(self):
        """compose.yaml contains standard mounts, restart policies, and security caps."""
        config = {
            "name": "alpha",
            "repo": "https://github.com/actdim/along.git",
            "branch": "main",
            "runtimes": ["claude-code", "opencode"],
            "telegram_chat_id": "-1001",
            "egress_allowlist": ["api.example.com"],
            "image": "actdim/along-autonomous:latest",
            "gvisor": False,
        }
        yaml1 = environment.generate_compose_yaml(config)
        yaml2 = environment.generate_compose_yaml(config)
        self.assertEqual(yaml1, yaml2, "compose.yaml synthesis must be deterministic")

        ruamel = environment.bootstrap.require("ruamel.yaml")
        yaml_parser = ruamel.YAML(typ="safe")
        data = yaml_parser.load(yaml1)

        runner = data["services"]["runner"]
        self.assertEqual(runner["container_name"], "along-alpha")
        self.assertEqual(runner["restart"], "unless-stopped")
        self.assertTrue(runner.get("init"))
        self.assertEqual(runner.get("security_opt"), ["no-new-privileges:true"])
        self.assertEqual(runner.get("sysctls"), {"net.ipv6.conf.all.disable_ipv6": 1})
        self.assertEqual(runner["cap_add"], ["NET_ADMIN"])
        self.assertEqual(runner["command"], ["along", "daemon", "start", "--foreground"])
        self.assertEqual(runner["working_dir"], "/workspace")
        self.assertNotIn("tty", runner)
        self.assertNotIn("stdin_open", runner)
        self.assertEqual(runner["env_file"], [".env"])
        self.assertEqual(runner["environment"]["ALONG_AUTONOMOUS"], "1")
        self.assertEqual(runner["environment"]["TELEGRAM_CHAT_ID"], "-1001")
        self.assertEqual(
            runner["volumes"],
            [
                "./config.yaml:/home/along/.along/config.yaml:ro",
                "state:/home/along/.along",
                "repo:/workspace",
                "cache:/home/along/.cache",
            ],
        )
        self.assertEqual(set(data["volumes"].keys()), {"state", "repo", "cache"})
        self.assertNotIn("runtime", runner)

        # Test gVisor switch
        config["gvisor"] = True
        yaml_gvisor = environment.generate_compose_yaml(config)
        data_gvisor = yaml_parser.load(yaml_gvisor)
        self.assertEqual(data_gvisor["services"]["runner"]["runtime"], "runsc")

    def test_compose_standard_layout(self):
        """Generated compose strictly uses ro config bind, env_file .env, state volume, no login dirs."""
        config = {
            "name": "std-env",
            "repo": "https://github.com/actdim/along.git",
            "branch": "main",
            "runtimes": ["claude-code", "opencode"],
            "egress_allowlist": [],
            "image": "actdim/along-autonomous:latest",
            "gvisor": False,
        }
        compose_text = environment.generate_compose_yaml(config)
        ruamel = environment.bootstrap.require("ruamel.yaml")
        data = ruamel.YAML(typ="safe").load(compose_text)
        runner = data["services"]["runner"]
        self.assertEqual(
            runner["volumes"],
            [
                "./config.yaml:/home/along/.along/config.yaml:ro",
                "state:/home/along/.along",
                "repo:/workspace",
                "cache:/home/along/.cache",
            ],
        )
        self.assertEqual(runner["env_file"], [".env"])
        self.assertEqual(runner["command"], ["along", "daemon", "start", "--foreground"])
        self.assertEqual(runner["working_dir"], "/workspace")
        self.assertEqual(set(data["volumes"].keys()), {"state", "repo", "cache"})
        for forbidden in (".claude", ".opencode", ".codex", "secrets.env"):
            self.assertNotIn(forbidden, compose_text)

    def test_generate_compose_yaml_extra_hosts(self):
        """extra_hosts round-trips in config.yaml, emits in compose.yaml, and rejects bad entries."""
        config = {
            "name": "eh-env",
            "repo": "https://github.com/actdim/along.git",
            "branch": "main",
            "runtimes": ["claude-code"],
            "egress_allowlist": ["host.docker.internal:8080"],
            "extra_hosts": ["host.docker.internal:host-gateway"],
        }
        compose_str = environment.generate_compose_yaml(config)
        ruamel = environment.bootstrap.require("ruamel.yaml")
        yaml_parser = ruamel.YAML(typ="safe")
        parsed = yaml_parser.load(compose_str)
        self.assertEqual(
            parsed["services"]["runner"]["extra_hosts"],
            ["host.docker.internal:host-gateway"],
        )

        env_dir = os.path.join(self.tmp_dir, "eh-env")
        environment.save_env_config(env_dir, config)
        loaded = environment.load_env_config(env_dir)
        self.assertEqual(loaded["extra_hosts"], ["host.docker.internal:host-gateway"])

        bad_dir = os.path.join(self.tmp_dir, "bad-eh")
        os.makedirs(bad_dir, exist_ok=True)
        textio.write_text(
            os.path.join(bad_dir, "config.yaml"),
            'version: 1\nenvironment:\n  name: bad-eh\n  extra_hosts:\n    - "bad name:x"\n',
            newline="\n",
        )
        with self.assertRaises(environment.EnvConfigError):
            environment.load_env_config(bad_dir)

    def test_compose_daemon_command_when_repo_set(self):
        """Repo set with default daemon mode runs along daemon start --foreground in /workspace."""
        config = {
            "name": "d-env",
            "repo": "https://github.com/actdim/along.git",
            "branch": "main",
            "runtimes": ["claude-code", "opencode"],
            "egress_allowlist": [],
        }
        ruamel = environment.bootstrap.require("ruamel.yaml")
        data = ruamel.YAML(typ="safe").load(environment.generate_compose_yaml(config))
        runner = data["services"]["runner"]
        self.assertEqual(runner["command"], ["along", "daemon", "start", "--foreground"])
        self.assertEqual(runner["working_dir"], "/workspace")

    def test_compose_keepalive_without_repo_or_with_daemon_false(self):
        """Empty repo or daemon=false falls back to sleep infinity with no working_dir."""
        ruamel = environment.bootstrap.require("ruamel.yaml")
        parser = ruamel.YAML(typ="safe")

        no_repo_cfg = {"name": "idle-a", "repo": "", "daemon": True}
        runner_a = parser.load(environment.generate_compose_yaml(no_repo_cfg))["services"]["runner"]
        self.assertEqual(runner_a["command"], ["sleep", "infinity"])
        self.assertNotIn("working_dir", runner_a)

        disabled_cfg = {
            "name": "idle-b",
            "repo": "https://github.com/actdim/along.git",
            "daemon": False,
        }
        runner_b = parser.load(environment.generate_compose_yaml(disabled_cfg))["services"]["runner"]
        self.assertEqual(runner_b["command"], ["sleep", "infinity"])
        self.assertNotIn("working_dir", runner_b)

    def test_compose_git_identity_default_and_custom(self):
        """GIT_AUTHOR_* and GIT_COMMITTER_* default from env name and honor git_author overrides."""
        ruamel = environment.bootstrap.require("ruamel.yaml")
        parser = ruamel.YAML(typ="safe")

        default_cfg = {"name": "bot1", "repo": "https://github.com/actdim/along.git"}
        env_default = parser.load(environment.generate_compose_yaml(default_cfg))["services"]["runner"]["environment"]
        self.assertEqual(env_default["GIT_AUTHOR_NAME"], "Along Runner (bot1)")
        self.assertEqual(env_default["GIT_AUTHOR_EMAIL"], "along-bot1@localhost")
        self.assertEqual(env_default["GIT_COMMITTER_NAME"], "Along Runner (bot1)")
        self.assertEqual(env_default["GIT_COMMITTER_EMAIL"], "along-bot1@localhost")

        custom_cfg = {
            "name": "bot1",
            "repo": "https://github.com/actdim/along.git",
            "git_author": {"name": "CI Bot", "email": "ci@example.com"},
        }
        env_custom = parser.load(environment.generate_compose_yaml(custom_cfg))["services"]["runner"]["environment"]
        self.assertEqual(env_custom["GIT_AUTHOR_NAME"], "CI Bot")
        self.assertEqual(env_custom["GIT_AUTHOR_EMAIL"], "ci@example.com")
        self.assertEqual(env_custom["GIT_COMMITTER_NAME"], "CI Bot")
        self.assertEqual(env_custom["GIT_COMMITTER_EMAIL"], "ci@example.com")

        env_dir = os.path.join(self.tmp_dir, "bot1")
        environment.save_env_config(env_dir, custom_cfg)
        loaded = environment.load_env_config(env_dir)
        self.assertEqual(loaded["daemon"], True)
        self.assertEqual(loaded["git_author"], {"name": "CI Bot", "email": "ci@example.com"})

    def test_load_env_config_rejects_bad_daemon_and_git_author(self):
        """Invalid daemon or git_author entries raise EnvConfigError naming the bad key."""
        cases = [
            ("daemon", 'daemon: "yes"\n'),
            ("git_author", 'git_author:\n    name: ""\n'),
            ("git_author", "git_author:\n    name: a\n    email: b\n"),
            ("git_author", "git_author:\n    name: a\n    email: a@b\n    extra: 1\n"),
        ]
        for idx, (expected_key, snippet) in enumerate(cases):
            with self.subTest(expected_key=expected_key, snippet=snippet):
                case_dir = os.path.join(self.tmp_dir, f"bad-step1-{idx}")
                os.makedirs(case_dir, exist_ok=True)
                textio.write_text(
                    os.path.join(case_dir, "config.yaml"),
                    f"version: 1\nenvironment:\n  name: bad-{idx}\n  {snippet}",
                    newline="\n",
                )
                with self.assertRaises(environment.EnvConfigError) as cm:
                    environment.load_env_config(case_dir)
                self.assertIn(expected_key, str(cm.exception))

    def test_compose_build_context_sets_build_and_local_image(self):
        """build_context adds compose build mapping and swaps DEFAULT_IMAGE to LOCAL_IMAGE."""
        ruamel = environment.bootstrap.require("ruamel.yaml")
        parser = ruamel.YAML(typ="safe")
        checkout = os.path.abspath(os.path.join(self.tmp_dir, "along-src"))

        cfg_default = {
            "name": "local-env",
            "repo": "https://github.com/actdim/along.git",
            "image": environment.DEFAULT_IMAGE,
            "build_context": checkout,
        }
        runner_default = parser.load(environment.generate_compose_yaml(cfg_default))["services"]["runner"]
        self.assertEqual(
            runner_default["build"],
            {"context": checkout, "dockerfile": "docker/Dockerfile"},
        )
        self.assertEqual(runner_default["image"], "along-autonomous:local")
        keys = list(runner_default.keys())
        self.assertEqual(keys.index("build"), keys.index("image") + 1)

        cfg_custom = dict(cfg_default, image="registry.example.com/custom:1")
        runner_custom = parser.load(environment.generate_compose_yaml(cfg_custom))["services"]["runner"]
        self.assertEqual(runner_custom["image"], "registry.example.com/custom:1")
        self.assertEqual(
            runner_custom["build"],
            {"context": checkout, "dockerfile": "docker/Dockerfile"},
        )

    def test_env_up_build_context_without_dockerfile_raises(self):
        """env_up rejects build_context lacking docker/Dockerfile and accepts one that has it."""
        empty_ctx = os.path.join(self.tmp_dir, "empty-ctx")
        os.makedirs(empty_ctx, exist_ok=True)
        with self.assertRaises(environment.EnvConfigError) as cm:
            environment.env_up("bc-fail", base_dir=self.tmp_dir, run_compose=False, build_context=empty_ctx)
        self.assertIn("docker/Dockerfile", str(cm.exception))

        valid_ctx = os.path.join(self.tmp_dir, "valid-ctx")
        os.makedirs(os.path.join(valid_ctx, "docker"), exist_ok=True)
        textio.write_text(os.path.join(valid_ctx, "docker", "Dockerfile"), "", newline="\n")
        res = environment.env_up("bc-ok", base_dir=self.tmp_dir, run_compose=False, build_context=valid_ctx)
        loaded = environment.load_env_config(res["path"])
        self.assertEqual(loaded["build_context"], os.path.abspath(valid_ctx))

        rel_dir = os.path.join(self.tmp_dir, "rel-bc")
        os.makedirs(rel_dir, exist_ok=True)
        textio.write_text(
            os.path.join(rel_dir, "config.yaml"),
            "version: 1\nenvironment:\n  name: rel-bc\n  build_context: relative/path\n",
            newline="\n",
        )
        with self.assertRaises(environment.EnvConfigError) as cm_rel:
            environment.load_env_config(rel_dir)
        self.assertIn("build_context", str(cm_rel.exception))

        nonstr_dir = os.path.join(self.tmp_dir, "nonstr-bc")
        os.makedirs(nonstr_dir, exist_ok=True)
        textio.write_text(
            os.path.join(nonstr_dir, "config.yaml"),
            "version: 1\nenvironment:\n  name: nonstr-bc\n  build_context: 123\n",
            newline="\n",
        )
        with self.assertRaises(environment.EnvConfigError) as cm_type:
            environment.load_env_config(nonstr_dir)
        self.assertIn("build_context", str(cm_type.exception))

    def test_env_update_with_build_context_builds_not_pulls(self):
        """env_update runs compose build then up -d without pull or --build when build_context is set."""
        checkout = os.path.join(self.tmp_dir, "upd-ctx")
        os.makedirs(os.path.join(checkout, "docker"), exist_ok=True)
        textio.write_text(os.path.join(checkout, "docker", "Dockerfile"), "", newline="\n")
        environment.env_up("upd-bc", base_dir=self.tmp_dir, run_compose=False, build_context=checkout)

        recorded_calls = []

        def fake_run_bc(cmd, **kwargs):
            recorded_calls.append(list(cmd))
            return proc.Result(cmd, 0, "ok", "")

        with patch.object(environment, "get_docker_compose_cmd", return_value=["docker", "compose"]), \
             patch.object(environment.proc, "run_capture", side_effect=fake_run_bc):
            res = environment.env_update("upd-bc", base_dir=self.tmp_dir, run_compose=True)

        self.assertTrue(res["updated"])
        self.assertIsNone(res["error"])
        self.assertEqual(len(recorded_calls), 2)
        self.assertEqual(recorded_calls[0][-1], "build")
        self.assertEqual(recorded_calls[1][-2:], ["up", "-d"])
        for call in recorded_calls:
            self.assertNotIn("pull", call)
            self.assertNotIn("--build", call)


class TestEnvYamlSafety(unittest.TestCase):
    """Test safety against YAML key injection, invalid names, and malformed configuration."""

    def setUp(self):
        self.tmp_dir = hermetic.temp_dir(self, "yaml-safety")
        self.along_home = hermetic.along_home(self)
        self.env = dict(os.environ)
        self.env["ALONG_ENVS_DIR"] = self.tmp_dir
        self.env["ALONG_HOME"] = self.along_home
        self.env["PATH"] = os.path.dirname(sys.executable)

    def test_repo_key_injection_prevention(self):
        """Values with quotes and newlines in repo URL are escaped and cannot inject YAML keys."""
        malicious_repo = 'x"\nprivileged: true'
        config = {
            "name": "safe-env",
            "repo": malicious_repo,
            "branch": 'feature"branch',
            "runtimes": ["claude-code"],
            "egress_allowlist": ["api.example.com"],
        }
        compose_str = environment.generate_compose_yaml(config)
        ruamel = environment.bootstrap.require("ruamel.yaml")
        yaml_parser = ruamel.YAML(typ="safe")
        parsed = yaml_parser.load(compose_str)

        runner = parsed["services"]["runner"]
        self.assertNotIn("privileged", runner, "Key injection succeeded: 'privileged' key created in runner")
        self.assertEqual(runner["environment"]["ALONG_REPO_URL"], malicious_repo)
        self.assertEqual(runner["environment"]["ALONG_REPO_BRANCH"], 'feature"branch')

        env_dir = os.path.join(self.tmp_dir, "safe-env")
        environment.save_env_config(env_dir, config)
        loaded = environment.load_env_config(env_dir)
        self.assertEqual(loaded["repo"], malicious_repo)
        self.assertEqual(loaded["branch"], 'feature"branch')

    def test_name_validation(self):
        """Invalid names (traversals, path separators, uppercase) raise ValueError and exit code 2."""
        for bad_name in ("../x", "a/b", "A", "-flag", "", "name with space"):
            with self.subTest(bad_name=bad_name):
                with self.assertRaises(ValueError):
                    environment.resolve_env_dir(bad_name, base_dir=self.tmp_dir)

        res = proc.run_capture([sys.executable, ALONG_EXEC, "env", "up", "../x", "--dir", self.tmp_dir],
                               cwd=REPO_ROOT, env=self.env)
        self.assertEqual(res.returncode, 2)
        self.assertIn("[Error]", res.stderr)

    def test_malformed_yaml_raises_env_config_error(self):
        """Malformed config.yaml or non-mapping document raises EnvConfigError."""
        env_dir = os.path.join(self.tmp_dir, "bad-yaml-env")
        os.makedirs(env_dir, exist_ok=True)
        config_file = os.path.join(env_dir, "config.yaml")

        with open(config_file, "w", encoding="utf-8") as f:
            f.write("a: [\n")
        with self.assertRaises(environment.EnvConfigError):
            environment.load_env_config(env_dir)

        with open(config_file, "w", encoding="utf-8") as f:
            f.write("- item1\n- item2\n")
        with self.assertRaises(environment.EnvConfigError):
            environment.load_env_config(env_dir)

    def test_egress_host_validation(self):
        """Egress host accepts host, CIDR, host:port, CIDR:port and rejects bad values."""
        self.assertEqual(
            environment.validate_egress_host("host.docker.internal:8080"),
            "host.docker.internal:8080",
        )
        self.assertEqual(
            environment.validate_egress_host("10.0.0.0/8:5432"),
            "10.0.0.0/8:5432",
        )
        for bad in ("evil.com\n  privileged: true", "bad;host", "h:0", "h:65536", "h:abc"):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    environment.validate_egress_host(bad)


class TestEnvDockerFailureHandling(unittest.TestCase):
    """Test non-zero exit codes when docker operations fail."""

    def setUp(self):
        self.tmp_dir = hermetic.temp_dir(self, "env-fail")
        self.along_home = hermetic.along_home(self)

    def test_up_failure_exits_1(self):
        with patch.object(environment, "get_docker_compose_cmd", return_value=["docker", "compose"]), \
             patch.object(environment.proc, "run_capture", return_value=proc.Result([], 1, "", "boom")):
            with patch("sys.stderr", new=io.StringIO()) as fake_err:
                with self.assertRaises((SystemExit, CommandError)) as cm:
                    handle_env_command(REPO_ROOT, ["up", "fail-env", "--dir", self.tmp_dir])
                code = cm.exception.exit_code if hasattr(cm.exception, "exit_code") else cm.exception.code
                self.assertEqual(code, 1)
                err_text = fake_err.getvalue() or getattr(cm.exception, "message", "")
                self.assertIn("boom", err_text)

    def test_down_failure_exits_1(self):
        environment.env_up("fail-env", base_dir=self.tmp_dir, run_compose=False)
        with patch.object(environment, "get_docker_compose_cmd", return_value=["docker", "compose"]), \
             patch.object(environment.proc, "run_capture", return_value=proc.Result([], 1, "", "boom")):
            with patch("sys.stderr", new=io.StringIO()) as fake_err:
                with self.assertRaises((SystemExit, CommandError)) as cm:
                    handle_env_command(REPO_ROOT, ["down", "fail-env", "--dir", self.tmp_dir])
                code = cm.exception.exit_code if hasattr(cm.exception, "exit_code") else cm.exception.code
                self.assertEqual(code, 1)
                err_text = fake_err.getvalue() or getattr(cm.exception, "message", "")
                self.assertIn("boom", err_text)

    def test_update_failure_exits_1_and_no_build_flag(self):
        environment.env_up("fail-env", base_dir=self.tmp_dir, run_compose=False)
        recorded_calls = []

        def fake_run(cmd, **kwargs):
            recorded_calls.append(cmd)
            return proc.Result(cmd, 1, "", "boom")

        with patch.object(environment, "get_docker_compose_cmd", return_value=["docker", "compose"]), \
             patch.object(environment.proc, "run_capture", side_effect=fake_run):
            with patch("sys.stderr", new=io.StringIO()) as fake_err:
                with self.assertRaises((SystemExit, CommandError)) as cm:
                    handle_env_command(REPO_ROOT, ["update", "fail-env", "--dir", self.tmp_dir])
                code = cm.exception.exit_code if hasattr(cm.exception, "exit_code") else cm.exception.code
                self.assertEqual(code, 1)
                err_text = fake_err.getvalue() or getattr(cm.exception, "message", "")
                self.assertIn("boom", err_text)

        for call in recorded_calls:
            self.assertNotIn("--build", call, "update command must not contain --build flag")

    def test_down_docker_stop_fallback_failure_exits_1(self):
        environment.env_up("fail-env", base_dir=self.tmp_dir, run_compose=False)
        with patch.object(environment, "get_docker_compose_cmd", return_value=None), \
             patch.object(environment.shutil, "which", return_value="/bin/docker"), \
             patch.object(environment.proc, "run_capture", return_value=proc.Result([], 1, "", "stop-failed")):
            with patch("sys.stderr", new=io.StringIO()) as fake_err:
                with self.assertRaises((SystemExit, CommandError)) as cm:
                    handle_env_command(REPO_ROOT, ["down", "fail-env", "--dir", self.tmp_dir])
                code = cm.exception.exit_code if hasattr(cm.exception, "exit_code") else cm.exception.code
                self.assertEqual(code, 1)
                err_text = fake_err.getvalue() or getattr(cm.exception, "message", "")
                self.assertIn("stop-failed", err_text)

    def test_success_exits_0(self):
        with patch.object(environment, "get_docker_compose_cmd", return_value=["docker", "compose"]), \
             patch.object(environment.proc, "run_capture", return_value=proc.Result([], 0, "ok", "")):
            try:
                code = handle_env_command(REPO_ROOT, ["up", "ok-env", "--dir", self.tmp_dir])
            except SystemExit as cm:
                code = cm.code
            self.assertEqual(code or 0, 0)


class TestEnvLifecycle(unittest.TestCase):
    """Test environment lifecycle functions (up, down, status, update)."""

    def setUp(self):
        self.tmp_dir = hermetic.temp_dir(self, "env-lifecycle")
        self.along_home = hermetic.along_home(self)

    def test_env_up_creates_structure(self):
        """env_up provisions directory, config.yaml, .env, and compose.yaml."""
        res = environment.env_up(
            name="testenv",
            repo_url="https://github.com/actdim/along.git",
            branch="main",
            base_dir=self.tmp_dir,
            run_compose=False,
        )
        self.assertEqual(res["name"], "testenv")
        env_dir = res["path"]
        self.assertTrue(os.path.isdir(env_dir))
        self.assertTrue(os.path.isfile(os.path.join(env_dir, "config.yaml")))
        self.assertTrue(os.path.isfile(os.path.join(env_dir, ".env")))
        self.assertTrue(os.path.isfile(os.path.join(env_dir, "compose.yaml")))

    def test_env_up_fresh_creates_only_pair(self):
        """Fresh env_up creates strictly .env, compose.yaml, and config.yaml."""
        res = environment.env_up(
            name="fresh-env",
            repo_url="https://github.com/actdim/along.git",
            branch="main",
            base_dir=self.tmp_dir,
            run_compose=False,
        )
        env_dir = res["path"]
        self.assertEqual(sorted(os.listdir(env_dir)), [".env", "compose.yaml", "config.yaml"])
        if os.name != "nt":
            mode = stat.S_IMODE(os.stat(os.path.join(env_dir, ".env")).st_mode)
            self.assertEqual(mode, 0o600)
        loaded = environment.load_env_config(env_dir)
        self.assertEqual(loaded["name"], "fresh-env")

    def test_env_down_preserves_volumes_and_files(self):
        """env_down preserves persistent configuration files."""
        res_up = environment.env_up("down-test", base_dir=self.tmp_dir, run_compose=False)
        env_dir = res_up["path"]

        res_down = environment.env_down("down-test", base_dir=self.tmp_dir, run_compose=False)
        self.assertEqual(res_down["name"], "down-test")
        self.assertTrue(os.path.isfile(os.path.join(env_dir, "config.yaml")))
        self.assertTrue(os.path.isfile(os.path.join(env_dir, ".env")))
        self.assertTrue(os.path.isfile(os.path.join(env_dir, "compose.yaml")))

    def test_env_down_nonexistent_raises(self):
        """env_down on missing environment raises FileNotFoundError."""
        with self.assertRaises(FileNotFoundError):
            environment.env_down("nonexistent", base_dir=self.tmp_dir, run_compose=False)

    def test_env_status_single_and_listing(self):
        """env_status returns structured metadata for single and multiple environments."""
        environment.env_up("env-a", repo_url="https://repo-a.git", base_dir=self.tmp_dir, run_compose=False)
        environment.env_up("env-b", repo_url="https://repo-b.git", base_dir=self.tmp_dir, run_compose=False)

        status_a = environment.env_status("env-a", base_dir=self.tmp_dir)
        self.assertIsInstance(status_a, dict)
        self.assertEqual(status_a["name"], "env-a")
        self.assertEqual(status_a["repo"], "https://repo-a.git")
        self.assertTrue(status_a["has_dotenv"])
        self.assertNotIn("has_secrets", status_a)
        self.assertTrue(status_a["has_compose"])

        all_envs = environment.env_status(base_dir=self.tmp_dir)
        self.assertIsInstance(all_envs, list)
        self.assertEqual(len(all_envs), 2)
        names = [e["name"] for e in all_envs]
        self.assertIn("env-a", names)
        self.assertIn("env-b", names)

    def test_env_update_refreshes_compose(self):
        """env_update regenerates compose.yaml with any updated config.yaml settings."""
        res_up = environment.env_up("upd-env", base_dir=self.tmp_dir, run_compose=False)
        env_dir = res_up["path"]

        config = environment.load_env_config(env_dir)
        config["gvisor"] = True
        environment.save_env_config(env_dir, config)

        environment.env_update("upd-env", base_dir=self.tmp_dir, run_compose=False)
        with open(os.path.join(env_dir, "compose.yaml"), "r", encoding="utf-8") as f:
            self.assertIn("runtime: runsc", f.read())

    def test_env_update_warns_once_on_legacy_volumes(self):
        """env_update prints the removed-login-volumes notice once when replacing legacy compose."""
        res_up = environment.env_up("warn-env", base_dir=self.tmp_dir, run_compose=False)
        env_dir = res_up["path"]
        compose_path = os.path.join(env_dir, "compose.yaml")
        textio.write_text(
            compose_path,
            "services:\n  runner:\n    volumes:\n      - claude_auth:/home/along/.claude\n",
            newline="\n",
        )
        with patch("sys.stderr", new=io.StringIO()) as err1:
            environment.env_update("warn-env", base_dir=self.tmp_dir, run_compose=False)
        self.assertIn("claude_auth", err1.getvalue())
        self.assertIn("left in place", err1.getvalue())

        with patch("sys.stderr", new=io.StringIO()) as err2:
            environment.env_update("warn-env", base_dir=self.tmp_dir, run_compose=False)
        self.assertEqual(err2.getvalue(), "")

    def test_get_container_status_states(self):
        """get_container_status parses {{.State}} and maps stopped and passed-through states."""
        from alongkit.proc import Result

        with patch("alongkit.environment.shutil.which", return_value="/usr/bin/docker"):
            # Paused
            with patch("alongkit.environment.proc.run_capture", return_value=Result([], 0, "paused\n", "")):
                self.assertEqual(environment.get_container_status("along-test"), "paused")

            # Running
            with patch("alongkit.environment.proc.run_capture", return_value=Result([], 0, "running\n", "")):
                self.assertEqual(environment.get_container_status("along-test"), "running")

            # Exited -> stopped
            with patch("alongkit.environment.proc.run_capture", return_value=Result([], 0, "exited\n", "")):
                self.assertEqual(environment.get_container_status("along-test"), "stopped")

            # Dead -> stopped
            with patch("alongkit.environment.proc.run_capture", return_value=Result([], 0, "dead\n", "")):
                self.assertEqual(environment.get_container_status("along-test"), "stopped")

            # Empty -> not_created
            with patch("alongkit.environment.proc.run_capture", return_value=Result([], 0, "\n", "")):
                self.assertEqual(environment.get_container_status("along-test"), "not_created")

            # Non-zero returncode -> unknown
            with patch("alongkit.environment.proc.run_capture", return_value=Result([], 1, "", "docker error")):
                self.assertEqual(environment.get_container_status("along-test"), "unknown")

    def test_environment_makes_no_raw_subprocess_calls(self):
        """environment.py must execute subprocesses only through alongkit.proc.run_capture."""
        import ast

        env_py_path = os.path.join(REPO_ROOT, "scripts", "alongkit", "environment.py")
        with open(env_py_path, "r", encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=env_py_path)

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotEqual(alias.name, "subprocess", "environment.py imports subprocess")
            elif isinstance(node, ast.ImportFrom):
                self.assertNotEqual(node.module, "subprocess", "environment.py imports from subprocess")
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Attribute) and node.func.attr == "run":
                    if isinstance(node.func.value, ast.Name) and node.func.value.id == "subprocess":
                        self.fail("environment.py contains a direct call to subprocess.run")


class TestEnvMigration(unittest.TestCase):
    """Test one-time migration from legacy env.yaml + secrets.env to config.yaml + .env."""

    def setUp(self):
        self.base_dir = hermetic.temp_dir(self, "envs-mig")
        self.along_home = hermetic.along_home(self)
        self.backup_root = hermetic.temp_dir(self, "mig-backup")

    def test_legacy_dir_migrates_once(self):
        """Legacy env.yaml + secrets.env migrates once with backup; rerun is a byte-identical no-op."""
        env_dir = os.path.join(self.base_dir, "legacy-env")
        os.makedirs(env_dir, exist_ok=True)
        orig_env_yaml = (
            "name: legacy-env\n"
            "repo: https://github.com/actdim/along.git\n"
            "branch: main\n"
            "runtimes:\n"
            "  - claude-code\n"
            "telegram_chat_id: 42\n"
            "egress_allowlist:\n"
            "  - api.example.com\n"
            "gvisor: false\n"
        )
        orig_secrets = "GITHUB_TOKEN=abc\n"
        textio.write_text(os.path.join(env_dir, "env.yaml"), orig_env_yaml, newline="\n")
        textio.write_text(os.path.join(env_dir, "secrets.env"), orig_secrets, newline="\n")

        status = environment.env_status("legacy-env", base_dir=self.base_dir)
        self.assertTrue(status["has_dotenv"])
        self.assertTrue(status["has_compose"])
        self.assertFalse(os.path.exists(os.path.join(env_dir, "env.yaml")))
        self.assertFalse(os.path.exists(os.path.join(env_dir, "secrets.env")))

        cfg_path = os.path.join(env_dir, "config.yaml")
        dotenv_path = os.path.join(env_dir, ".env")
        ruamel = environment.bootstrap.require("ruamel.yaml")
        parsed = ruamel.YAML(typ="safe").load(textio.read_text(cfg_path, strict=True))
        self.assertEqual(parsed["environment"]["name"], "legacy-env")
        self.assertEqual(parsed["environment"]["egress_allowlist"], ["api.example.com"])
        self.assertEqual(parsed["feedback"]["transports"]["telegram"]["chat_id"], "42")
        self.assertIn("GITHUB_TOKEN=abc", textio.read_text(dotenv_path, strict=True))
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(os.stat(dotenv_path).st_mode), 0o600)

        mig_root = os.path.join(self.along_home, ".migration-backup")
        self.assertTrue(os.path.isdir(mig_root))
        ts_dirs = os.listdir(mig_root)
        self.assertEqual(len(ts_dirs), 1)
        backup_env = os.path.join(mig_root, ts_dirs[0], "envs", "legacy-env")
        self.assertEqual(textio.read_text(os.path.join(backup_env, "env.yaml"), strict=True), orig_env_yaml)
        self.assertEqual(textio.read_text(os.path.join(backup_env, "secrets.env"), strict=True), orig_secrets)

        with open(cfg_path, "rb") as fh:
            cfg_before = fh.read()
        with open(dotenv_path, "rb") as fh:
            dotenv_before = fh.read()
        self.assertFalse(yamlcfg.migrate_env_dir(env_dir, backup_root=self.backup_root))
        with open(cfg_path, "rb") as fh:
            self.assertEqual(fh.read(), cfg_before)
        with open(dotenv_path, "rb") as fh:
            self.assertEqual(fh.read(), dotenv_before)

        other_dir = os.path.join(self.base_dir, "legacy-explicit")
        os.makedirs(other_dir, exist_ok=True)
        textio.write_text(os.path.join(other_dir, "env.yaml"), "name: legacy-explicit\n", newline="\n")
        textio.write_text(os.path.join(other_dir, "secrets.env"), "GITHUB_TOKEN=xyz\n", newline="\n")
        self.assertTrue(yamlcfg.migrate_env_dir(other_dir, backup_root=self.backup_root))
        explicit_ts = os.listdir(self.backup_root)
        self.assertEqual(len(explicit_ts), 1)
        explicit_bdir = os.path.join(self.backup_root, explicit_ts[0], "envs", "legacy-explicit")
        self.assertTrue(os.path.isfile(os.path.join(explicit_bdir, "env.yaml")))
        self.assertTrue(os.path.isfile(os.path.join(explicit_bdir, "secrets.env")))

    def test_migration_merges_into_existing_config(self):
        """Existing config.yaml inference section and comments survive migration."""
        env_dir = os.path.join(self.base_dir, "merge-env")
        os.makedirs(env_dir, exist_ok=True)
        existing_cfg = (
            "# Operator header comment\n"
            "version: 1\n"
            "inference:\n"
            "  # Keep inference comment\n"
            "  default: local\n"
            "  endpoints:\n"
            "    local:\n"
            "      base_url: http://127.0.0.1:8080\n"
            "      model: local\n"
            "      context: 8192\n"
            "      apis: [openai-chat]\n"
        )
        textio.write_text(os.path.join(env_dir, "config.yaml"), existing_cfg, newline="\n")
        textio.write_text(
            os.path.join(env_dir, "env.yaml"),
            "name: merge-env\ntelegram_chat_id: 7\negress_allowlist:\n  - x.example.com\n",
            newline="\n",
        )
        self.assertTrue(yamlcfg.migrate_env_dir(env_dir, backup_root=self.backup_root))
        merged_text = textio.read_text(os.path.join(env_dir, "config.yaml"), strict=True)
        self.assertIn("# Operator header comment", merged_text)
        self.assertIn("# Keep inference comment", merged_text)
        ruamel = environment.bootstrap.require("ruamel.yaml")
        parsed = ruamel.YAML(typ="safe").load(merged_text)
        self.assertEqual(parsed["inference"]["default"], "local")
        self.assertEqual(parsed["environment"]["name"], "merge-env")
        self.assertEqual(parsed["environment"]["egress_allowlist"], ["x.example.com"])
        self.assertEqual(parsed["feedback"]["transports"]["telegram"]["chat_id"], "7")
        self.assertFalse(yamlcfg.migrate_env_dir(env_dir, backup_root=self.backup_root))

    def test_env_status_listing_includes_legacy_dir(self):
        """env_status listing discovers and migrates legacy env.yaml directories."""
        env_dir = os.path.join(self.base_dir, "old-list-env")
        os.makedirs(env_dir, exist_ok=True)
        textio.write_text(
            os.path.join(env_dir, "env.yaml"),
            "name: old-list-env\nrepo: https://example.com/repo.git\n",
            newline="\n",
        )
        listing = environment.env_status(base_dir=self.base_dir)
        self.assertEqual(len(listing), 1)
        self.assertEqual(listing[0]["name"], "old-list-env")
        self.assertFalse(os.path.exists(os.path.join(env_dir, "env.yaml")))
        self.assertTrue(os.path.isfile(os.path.join(env_dir, "config.yaml")))


class TestEnvCliCommands(unittest.TestCase):
    """Test CLI commands and argument parsing for along env."""

    def setUp(self):
        self.tmp_dir = hermetic.temp_dir(self, "cli-env")
        self.along_home = hermetic.along_home(self)
        self.env = dict(os.environ)
        self.env["ALONG_ENVS_DIR"] = self.tmp_dir
        self.env["ALONG_HOME"] = self.along_home
        # Ensure tests are hermetic and cannot invoke real docker
        self.env["PATH"] = os.path.dirname(sys.executable)

    def _run(self, *args: str) -> proc.Result:
        return proc.run_capture([sys.executable, ALONG_EXEC, "env", *args], cwd=REPO_ROOT, env=self.env)

    def test_env_help(self):
        """along env --help and -h output usage with return code 0."""
        for flag in ("--help", "-h"):
            res = self._run(flag)
            self.assertEqual(res.returncode, 0)
            self.assertIn("Usage: along env", res.stdout)
            self.assertIn("up", res.stdout)
            self.assertIn("down", res.stdout)
            self.assertIn("status", res.stdout)

    def test_subcommand_help_options(self):
        """Subcommand --help displays specific usage and exits 0."""
        for sub in ("up", "down", "status", "logs", "shell", "update"):
            res = self._run(sub, "--help")
            self.assertEqual(res.returncode, 0)
            self.assertIn(f"along env {sub}", res.stdout)

    def test_unknown_subcommand_fails_with_code_2(self):
        """Unrecognized subcommand fails with exit code 2."""
        res = self._run("unknown-cmd")
        self.assertEqual(res.returncode, 2)
        self.assertIn("Unknown subcommand", res.stderr)

    def test_flag_like_names_fail_with_code_2(self):
        """Entity names starting with hyphen must fail with exit code 2."""
        for sub in ("up", "down", "logs", "shell", "update"):
            res = self._run(sub, "-bad-name")
            self.assertEqual(res.returncode, 2, f"Subcommand {sub} did not reject flag-like name")
            self.assertIn("cannot start with '-'", res.stderr)

    def test_unrecognized_arguments_fail_with_code_2(self):
        """Unrecognized flags fail loudly with exit code 2."""
        res = self._run("up", "testenv", "--invalid-flag")
        self.assertEqual(res.returncode, 2)
        self.assertIn("unrecognized arguments", res.stderr)

    def test_cli_up_without_docker_exits_1(self):
        """along env up without docker exits 1 with docker error on stderr and writes files."""
        res = self._run("up", "no-docker-proj", "--dir", self.tmp_dir)
        self.assertEqual(res.returncode, 1)
        self.assertIn("docker", res.stderr.lower())
        env_dir = os.path.join(self.tmp_dir, "no-docker-proj")
        self.assertTrue(os.path.isfile(os.path.join(env_dir, "config.yaml")))
        self.assertTrue(os.path.isfile(os.path.join(env_dir, ".env")))
        self.assertTrue(os.path.isfile(os.path.join(env_dir, "compose.yaml")))

    def test_cli_up_status_and_down_lifecycle(self):
        """End-to-end CLI lifecycle for up, status (--json), and down executed hermetically in-process."""
        # 1. UP with compose returning 0
        with patch.object(environment, "get_docker_compose_cmd", return_value=["docker", "compose"]), \
             patch.object(environment.proc, "run_capture", return_value=proc.Result([], 0, "", "")), \
             patch.object(environment, "get_container_status", return_value="running"):
            with patch("sys.stdout", new=io.StringIO()) as fake_out:
                code = handle_env_command(REPO_ROOT, ["up", "cli-proj", "--repo", "https://github.com/actdim/along.git", "--dir", self.tmp_dir])
                self.assertEqual(code or 0, 0)
                self.assertIn("Created isolated environment: cli-proj", fake_out.getvalue())

        # 2. STATUS (single env, JSON)
        with patch.object(environment, "get_container_status", return_value="running"):
            with patch("sys.stdout", new=io.StringIO()) as fake_out:
                code = handle_env_command(REPO_ROOT, ["status", "cli-proj", "--dir", self.tmp_dir, "--json"])
                self.assertEqual(code or 0, 0)
                data = json.loads(fake_out.getvalue())
                self.assertEqual(data["name"], "cli-proj")
                self.assertEqual(data["repo"], "https://github.com/actdim/along.git")
                self.assertTrue(data["has_dotenv"])
                self.assertNotIn("has_secrets", data)
                self.assertTrue(data["has_compose"])

        # 3. STATUS (table listing)
        with patch.object(environment, "get_container_status", return_value="running"):
            with patch("sys.stdout", new=io.StringIO()) as fake_out:
                code = handle_env_command(REPO_ROOT, ["status", "--dir", self.tmp_dir])
                self.assertEqual(code or 0, 0)
                self.assertIn("cli-proj", fake_out.getvalue())

        # 4. DOWN with compose returning 0
        with patch.object(environment, "get_docker_compose_cmd", return_value=["docker", "compose"]), \
             patch.object(environment.proc, "run_capture", return_value=proc.Result([], 0, "", "")):
            with patch("sys.stdout", new=io.StringIO()) as fake_out:
                code = handle_env_command(REPO_ROOT, ["down", "cli-proj", "--dir", self.tmp_dir])
                self.assertEqual(code or 0, 0)
                self.assertIn("Stopped isolated environment: cli-proj", fake_out.getvalue())

    def test_hermetic_suite_does_not_invoke_docker(self):
        """Proof that the default suite never invokes real docker via PATH."""
        fake_bin_dir = os.path.join(self.tmp_dir, "fake-docker-bin")
        os.makedirs(fake_bin_dir, exist_ok=True)
        marker_file = os.path.join(self.tmp_dir, "docker-invoked.marker")

        if sys.platform == "win32":
            shim = os.path.join(fake_bin_dir, "docker.cmd")
            with open(shim, "w", encoding="utf-8") as f:
                f.write(f'@echo invoked > "{marker_file}"\n@exit /b 0\n')
        else:
            shim = os.path.join(fake_bin_dir, "docker")
            with open(shim, "w", encoding="utf-8") as f:
                f.write(f'#!/bin/sh\necho invoked > "{marker_file}"\nexit 0\n')
            st = os.stat(shim)
            os.chmod(shim, st.st_mode | stat.S_IEXEC)

        # Run CLI tests with fake docker first on PATH
        test_env = dict(self.env)
        test_env["PATH"] = fake_bin_dir + os.pathsep + test_env["PATH"]

        res = proc.run_capture([sys.executable, ALONG_EXEC, "env", "--help"], cwd=REPO_ROOT, env=test_env)
        self.assertEqual(res.returncode, 0)
        self.assertFalse(os.path.exists(marker_file), "docker executable was invoked unexpectedly")

    def test_standalone_along_env_script(self):
        """scripts/along_env.py direct execution works identically."""
        res = proc.run_capture([sys.executable, ALONG_ENV, "--help"], cwd=REPO_ROOT, env=self.env)
        self.assertEqual(res.returncode, 0)
        self.assertIn("Usage: along env", res.stdout)

    def test_cli_up_build_context_flag(self):
        """along env up --build-context stores the absolute checkout path in config.yaml."""
        checkout = os.path.join(self.tmp_dir, "cli-checkout")
        os.makedirs(os.path.join(checkout, "docker"), exist_ok=True)
        textio.write_text(os.path.join(checkout, "docker", "Dockerfile"), "", newline="\n")

        with patch.object(environment, "get_docker_compose_cmd", return_value=["docker", "compose"]), \
             patch.object(environment.proc, "run_capture", return_value=proc.Result([], 0, "", "")), \
             patch.object(environment, "get_container_status", return_value="running"):
            with patch("sys.stdout", new=io.StringIO()):
                code = handle_env_command(
                    REPO_ROOT,
                    ["up", "x", "--dir", self.tmp_dir, "--build-context", checkout],
                )
        self.assertEqual(code or 0, 0)
        loaded = environment.load_env_config(os.path.join(self.tmp_dir, "x"))
        self.assertEqual(loaded["build_context"], os.path.abspath(checkout))


class TestDockerAssetsIntegrity(unittest.TestCase):
    """Test Docker assets specifications and firewall allowlist."""

    def test_dockerfiles_exist_and_configured(self):
        """Dockerfile exists and configures user without ubuntu collision, no sudoers, and ipset."""
        autonomous_path = os.path.join(REPO_ROOT, "docker", "Dockerfile.autonomous")
        self.assertFalse(os.path.exists(autonomous_path), "docker/Dockerfile.autonomous must be removed")

        dockerfile_path = os.path.join(REPO_ROOT, "docker", "Dockerfile")
        self.assertTrue(os.path.isfile(dockerfile_path), "Missing docker/Dockerfile")

        with open(dockerfile_path, "r", encoding="utf-8") as f:
            content = f.read()

        self.assertIn("FROM ubuntu:24.04", content)
        self.assertIn("userdel --remove ubuntu", content)
        self.assertNotIn("sudoers", content)
        self.assertIn("ipset", content)

        # Ensure userdel appears before groupadd -g 1000 along
        userdel_idx = content.find("userdel --remove ubuntu")
        groupadd_idx = content.find("groupadd -g 1000 along")
        self.assertNotEqual(userdel_idx, -1)
        self.assertNotEqual(groupadd_idx, -1)
        self.assertLess(userdel_idx, groupadd_idx, "userdel must precede groupadd -g 1000 along")

        self.assertIn("@anthropic-ai/claude-code", content)
        self.assertIn("@opencode/cli", content)
        self.assertIn("ARG CODEX_VERSION=", content)
        self.assertIn("@openai/codex@${CODEX_VERSION}", content)
        self.assertNotIn("opencode-ai", content)
        self.assertIn("python-is-python3", content)
        self.assertIn("node_${NODE_VERSION}", content)
        self.assertNotIn("node_20.x", content)
        self.assertIn("ALONG_CONTAINER=1", content)
        self.assertIn("ALONG_ENGINE_DIR=/opt/along", content)
        self.assertIn("install.sh --target=all", content)
        self.assertNotIn("|| true", content)
        self.assertIn("VOLUME [\"/workspace\"", content)

    def test_dockerignore_excludes_secrets_and_state(self):
        """.dockerignore excludes VCS metadata, dependencies, env secrets, and session state."""
        ignore_path = os.path.join(REPO_ROOT, ".dockerignore")
        self.assertTrue(os.path.isfile(ignore_path), "Missing .dockerignore")
        with open(ignore_path, "r", encoding="utf-8") as f:
            entries = {line.strip() for line in f if line.strip() and not line.strip().startswith("#")}
        for required in (".git/", ".env", "*.env", ".along/.session/", ".along/diagnostics/", "node_modules/"):
            self.assertIn(required, entries, f"Missing .dockerignore entry: {required}")

    def test_init_firewall_contains_mandatory_allowlist(self):
        """init-firewall.sh declares iptables egress rules for required endpoints."""
        fw_path = os.path.join(REPO_ROOT, "docker", "init-firewall.sh")
        self.assertTrue(os.path.isfile(fw_path))
        with open(fw_path, "r", encoding="utf-8") as f:
            content = f.read()

        required_hosts = [
            "api.anthropic.com",
            "api.openai.com",
            "generativelanguage.googleapis.com",
            "github.com",
            "pypi.org",
            "registry.npmjs.org",
            "api.telegram.org",
        ]
        for host in required_hosts:
            self.assertIn(host, content, f"Missing required allowlisted host: {host}")

        self.assertIn("iptables -P OUTPUT DROP", content)
        self.assertIn("iptables -P INPUT DROP", content)

    def test_entrypoint_exists(self):
        """entrypoint.sh exists and configures initialization."""
        entry_path = os.path.join(REPO_ROOT, "docker", "entrypoint.sh")
        self.assertTrue(os.path.isfile(entry_path))
        with open(entry_path, "r", encoding="utf-8") as f:
            content = f.read()
        self.assertIn("FIREWALL_SCRIPT=/usr/local/bin/init-firewall.sh", content)
        self.assertNotIn("sudo", content)
        self.assertIn("setpriv", content)
        self.assertNotIn("|| true", content)
        self.assertIn("exec", content)


if __name__ == "__main__":
    unittest.main()
