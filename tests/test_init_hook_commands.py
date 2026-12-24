#!/usr/bin/env python3
"""
tests/test_init_hook_commands.py - Hermetic regression tests for [bug--init-relative-hook-command].

Verifies:
- REQ-1: Non-dev local hook installs write runnable commands pointing to an existing `along_hook.py`,
  and `along init` in consumer repositories purges broken local hooks and configures global hooks
  (excluding opt-in Cursor global hooks) while dev repos retain portable `scripts/along_hook.py`.
- REQ-2: `along doctor` reports broken project and global hook commands whose script path does not exist.
- REQ-3: Running `along init` on a non-dev fixture repository leaves zero hook commands pointing to
  non-existent `scripts/along_hook.py`, and every written command runs cleanly.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
for _path in (SCRIPTS_DIR, TESTS_DIR):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import hermetic
from alongkit import proc, textio
from alongkit.hooks import (
    audit_hook_command_paths,
    extract_hook_script_path,
    install_antigravity_hooks,
    install_claude_hooks,
    install_codex_hooks,
    install_cursor_hooks,
    install_dsh_hooks,
    resolve_installed_hook_script,
)
from alongkit.hooks.config import _hook_python, get_hook_command, hook_entry_commands

_INIT_SCRIPT = os.path.join(SCRIPTS_DIR, "along_init.py")
_HOOK_SCRIPT = os.path.join(SCRIPTS_DIR, "along_hook.py")
_EXEC_SCRIPT = os.path.join(SCRIPTS_DIR, "along_exec.py")


def _ihc_isolated_env(home_dir: str, along_home: str) -> dict:
    """Build a completely isolated child environment with temp HOME/USERPROFILE/ALONG_HOME."""
    env = hermetic.isolated_home_env()
    env["HOME"] = home_dir
    env["USERPROFILE"] = home_dir
    env["ALONG_HOME"] = along_home
    env["XDG_CONFIG_HOME"] = os.path.join(home_dir, ".config")
    env["DSH_HOME"] = os.path.join(home_dir, ".dsh")
    env["PI_CODING_AGENT_DIR"] = os.path.join(home_dir, ".pi", "agent")
    return env


def _ihc_collect_manifest_commands(path: str) -> list[str]:
    """Extract all command strings from a hook manifest JSON file."""
    data = json.loads(textio.read_text(path, strict=False))
    commands: list[str] = []
    if "along-runtime-gates" in data and isinstance(data["along-runtime-gates"], dict):
        container = data["along-runtime-gates"]
    elif "hooks" in data and isinstance(data["hooks"], dict):
        container = data["hooks"]
    else:
        container = data
    if not isinstance(container, dict):
        return commands
    for entries in container.values():
        if isinstance(entries, str):
            commands.append(entries)
        elif isinstance(entries, list):
            for entry in entries:
                commands.extend(hook_entry_commands(entry))
    return commands


def _ihc_seed_installed_along_hook(along_home: str) -> str:
    """Copy scripts/ and alongkit/ into temp ALONG_HOME/bin so global hook execution is hermetic."""
    bin_dir = os.path.join(along_home, "bin")
    os.makedirs(bin_dir, exist_ok=True)
    for name in os.listdir(SCRIPTS_DIR):
        src = os.path.join(SCRIPTS_DIR, name)
        if name.endswith(".py") and os.path.isfile(src):
            shutil.copy2(src, os.path.join(bin_dir, name))
    shutil.copytree(
        os.path.join(SCRIPTS_DIR, "alongkit"),
        os.path.join(bin_dir, "alongkit"),
        ignore=shutil.ignore_patterns("__pycache__"),
        dirs_exist_ok=True,
    )
    return os.path.join(bin_dir, "along_hook.py")


class TestInitAndHookCommands(unittest.TestCase):
    """Hermetic tests for along init hook policy, local non-dev installs, and doctor auditing."""

    def setUp(self) -> None:
        self.base = os.path.realpath(tempfile.mkdtemp(prefix="along-init-hooks-"))
        self.home = os.path.join(self.base, "home")
        self.along_home = os.path.join(self.base, "along_home")
        os.makedirs(self.home, exist_ok=True)
        os.makedirs(self.along_home, exist_ok=True)
        self.env = _ihc_isolated_env(self.home, self.along_home)

    def tearDown(self) -> None:
        shutil.rmtree(self.base, ignore_errors=True)

    def _make_consumer_git_repo(self, name: str = "consumer") -> str:
        repo_dir = os.path.join(self.base, name)
        os.makedirs(repo_dir, exist_ok=True)
        textio.write_text(os.path.join(repo_dir, "README.md"), "# Consumer Repo\n")
        proc.git(["init", "-q"], cwd=repo_dir, check=True)
        proc.git(["config", "user.name", "along-test"], cwd=repo_dir, check=True)
        proc.git(["config", "user.email", "test@example.invalid"], cwd=repo_dir, check=True)
        proc.git(["add", "-A"], cwd=repo_dir, check=True)
        proc.git(["commit", "-q", "-m", "chore: initial commit"], cwd=repo_dir, check=True)
        return repo_dir

    def test_along_init_on_consumer_repo_writes_no_relative_project_hooks_and_purges_stale(self) -> None:
        installed_hook = _ihc_seed_installed_along_hook(self.along_home)
        repo_dir = self._make_consumer_git_repo("fresh-consumer")

        res = proc.run_capture(
            [sys.executable, _INIT_SCRIPT, repo_dir, "--profile", "standard", "--no-rules", "--no-git"],
            cwd=repo_dir,
            env=self.env,
        )
        self.assertEqual(res.returncode, 0, f"{res.stdout}\n{res.stderr}")

        # No project-level Along hook files are written in consumer repos
        for rel in (
            os.path.join(".agents", "hooks.json"),
            os.path.join(".claude", "settings.json"),
            os.path.join(".codex", "hooks.json"),
            os.path.join(".cursor", "hooks.json"),
            os.path.join(".opencode", "plugins", "along-gates.js"),
            os.path.join(".dsh", "along-hooks.json"),
            os.path.join(".dsh", "cordis.patch.yml"),
            os.path.join(".pi", "extensions", "along-gates.ts"),
        ):
            self.assertFalse(os.path.exists(os.path.join(repo_dir, rel)), f"Unexpected project hook file: {rel}")

        # Global Cursor hooks stay opt-in
        self.assertFalse(os.path.exists(os.path.join(self.home, ".cursor", "hooks.json")))

        # Global manifests exist, contain no relative scripts/along_hook.py, and point to existing scripts
        global_manifests = [
            os.path.join(self.home, ".gemini", "config", "hooks.json"),
            os.path.join(self.home, ".claude", "settings.json"),
            os.path.join(self.home, ".codex", "hooks.json"),
            os.path.join(self.home, ".dsh", "profiles", "desktop", "along-hooks.json"),
        ]
        expected_norm = os.path.normcase(os.path.abspath(installed_hook))
        checked_cmds = 0
        for mpath in global_manifests:
            self.assertTrue(os.path.isfile(mpath), f"Missing global hook manifest: {mpath}")
            cmds = _ihc_collect_manifest_commands(mpath)
            self.assertTrue(cmds, f"No commands in {mpath}")
            for cmd in cmds:
                checked_cmds += 1
                self.assertNotIn("scripts/along_hook.py", cmd)
                extracted = extract_hook_script_path(cmd)
                self.assertIsNotNone(extracted, f"Failed to extract script path from {cmd}")
                self.assertTrue(os.path.isfile(extracted), f"Missing hook script {extracted} in {cmd}")
                self.assertEqual(os.path.normcase(os.path.abspath(extracted)), expected_norm)
        self.assertGreater(checked_cmds, 0)

        # Executing the extracted script actually starts and succeeds
        probe = proc.run_capture(
            [sys.executable, extracted, "--runtime", "claude", "--event", "UserPromptSubmit"],
            cwd=repo_dir,
            env=self.env,
            stdin_text=json.dumps({"session_id": "init-probe", "prompt": "hi"}),
        )
        self.assertEqual(probe.returncode, 0, probe.stderr)

        # along doctor passes with zero broken hook errors after consumer along init
        doc_res = proc.run_capture([sys.executable, _EXEC_SCRIPT, "doctor"], cwd=repo_dir, env=self.env)
        self.assertEqual(doc_res.returncode, 0, f"{doc_res.stdout}\n{doc_res.stderr}")
        self.assertNotIn("points to missing or invalid script", doc_res.stdout)

        # Re-init cleans up any pre-existing broken project scripts/along_hook.py manifests
        broken_claude = os.path.join(repo_dir, ".claude", "settings.json")
        os.makedirs(os.path.dirname(broken_claude), exist_ok=True)
        textio.write_text(
            broken_claude,
            json.dumps({
                "theme": "dark",
                "hooks": {
                    "UserPromptSubmit": [
                        {"hooks": [{"type": "command", "command": "python scripts/along_hook.py --runtime claude --event UserPromptSubmit"}]},
                        {"hooks": [{"type": "command", "command": "echo user-hook"}]},
                    ]
                },
            }),
        )
        broken_oc = os.path.join(repo_dir, ".opencode", "plugins", "along-gates.js")
        os.makedirs(os.path.dirname(broken_oc), exist_ok=True)
        textio.write_text(broken_oc, 'export default { id: "along-gates" };\n')

        res_rerun = proc.run_capture(
            [sys.executable, _INIT_SCRIPT, repo_dir, "--profile", "standard", "--no-rules", "--no-git", "--no-migrate", "--json"],
            cwd=repo_dir,
            env=self.env,
        )
        self.assertEqual(res_rerun.returncode, 0, f"{res_rerun.stdout}\n{res_rerun.stderr}")
        parsed = json.loads(res_rerun.stdout)
        self.assertTrue(any(p["step"] == "hook purge" and p["status"] == "ok" for p in parsed["pipeline"]))
        self.assertFalse(os.path.exists(broken_oc))
        cleaned_claude = json.loads(textio.read_text(broken_claude))
        self.assertEqual(cleaned_claude["theme"], "dark")
        self.assertEqual(
            cleaned_claude["hooks"]["UserPromptSubmit"],
            [{"hooks": [{"type": "command", "command": "echo user-hook"}]}],
        )

    def test_explicit_local_hook_install_in_consumer_repo_writes_existing_script(self) -> None:
        installed_hook = _ihc_seed_installed_along_hook(self.along_home)
        repo_dir = self._make_consumer_git_repo("explicit-local")

        res = proc.run_capture(
            [sys.executable, _HOOK_SCRIPT, "install", "--runtime", "all", "--repo-root", repo_dir],
            cwd=repo_dir,
            env=self.env,
        )
        self.assertEqual(res.returncode, 0, f"{res.stdout}\n{res.stderr}")

        local_manifests = [
            ("antigravity", os.path.join(repo_dir, ".agents", "hooks.json")),
            ("claude", os.path.join(repo_dir, ".claude", "settings.json")),
            ("codex", os.path.join(repo_dir, ".codex", "hooks.json")),
            ("cursor", os.path.join(repo_dir, ".cursor", "hooks.json")),
            ("dsh", os.path.join(repo_dir, ".dsh", "along-hooks.json")),
        ]
        expected_norm = os.path.normcase(os.path.abspath(installed_hook))
        for rt, mpath in local_manifests:
            self.assertTrue(os.path.isfile(mpath), f"Missing {rt} manifest at {mpath}")
            cmds = _ihc_collect_manifest_commands(mpath)
            self.assertTrue(cmds, f"Empty commands for {rt}")
            for cmd in cmds:
                self.assertNotIn("python scripts/along_hook.py", cmd)
                script_path = extract_hook_script_path(cmd, base_dir=repo_dir)
                self.assertIsNotNone(script_path)
                self.assertTrue(os.path.isfile(script_path), f"Missing script {script_path} for {rt}")
                self.assertEqual(os.path.normcase(os.path.abspath(script_path)), expected_norm)
                run_res = proc.run_capture(
                    [sys.executable, script_path, "--runtime", rt, "--event", "UserPromptSubmit"],
                    cwd=repo_dir,
                    env=self.env,
                    stdin_text="{}",
                )
                self.assertEqual(run_res.returncode, 0, f"{rt} hook failed: {run_res.stderr}")

        with mock.patch.dict(os.environ, self.env, clear=True):
            self.assertEqual(audit_hook_command_paths(repo_dir), [])

    def test_installers_fail_cleanly_when_no_hook_script_exists(self) -> None:
        repo_dir = self._make_consumer_git_repo("missing-hook-script")
        with mock.patch.dict(os.environ, self.env, clear=True), \
                mock.patch("alongkit.hooks.config.resolve_installed_hook_script", return_value=None):
            for fn in (
                install_antigravity_hooks,
                install_claude_hooks,
                install_codex_hooks,
                install_cursor_hooks,
                install_dsh_hooks,
            ):
                status, msg = fn(repo_root=repo_dir, is_global=False)
                self.assertEqual(status, "failed", f"{fn.__name__} did not fail: {msg}")
                self.assertIn("along_hook.py", msg)

    def test_dev_repo_local_install_runs_the_installed_hook_not_the_tree(self) -> None:
        """[debt--installed-engine-drift] REQ-3: hooks run the installed engine in the Along
        source repository too; its own `scripts/along_hook.py` is never selected."""
        dev_sim = self._make_dev_sim("dev-sim")
        installed = _ihc_seed_installed_along_hook(self.along_home)

        with mock.patch.dict(os.environ, self.env, clear=True):
            resolved = resolve_installed_hook_script(dev_sim, is_global=False)
            self.assertTrue(os.path.samefile(resolved, installed), resolved)
            status, msg = install_claude_hooks(dev_sim, is_global=False)
            self.assertEqual(status, "installed", msg)
            data = json.loads(textio.read_text(os.path.join(dev_sim, ".claude", "settings.json")))
            cmd = data["hooks"]["UserPromptSubmit"][0]["hooks"][0]["command"]
            self.assertNotIn(" scripts/along_hook.py", cmd)
            self.assertIn("/bin/along_hook.py", cmd.replace("\\", "/"))
            self.assertEqual(audit_hook_command_paths(dev_sim), [])

    def test_a_relative_project_hook_is_flagged_in_the_dev_repo_too(self) -> None:
        dev_sim = self._make_dev_sim("dev-sim-relative")
        settings = os.path.join(dev_sim, ".claude", "settings.json")
        textio.write_text(settings, json.dumps({"hooks": {"UserPromptSubmit": [{"hooks": [{
            "type": "command",
            "command": "python scripts/along_hook.py --runtime claude --event UserPromptSubmit",
        }]}]}}))
        with mock.patch.dict(os.environ, self.env, clear=True):
            findings = audit_hook_command_paths(dev_sim)
        self.assertEqual([f["scope"] for f in findings], ["project"], findings)

    def _make_dev_sim(self, name: str = "dev-sim-interp") -> str:
        dev_sim = os.path.join(self.base, name)
        os.makedirs(os.path.join(dev_sim, "skills", "along-init"), exist_ok=True)
        os.makedirs(os.path.join(dev_sim, "skills", "along-version-bump"), exist_ok=True)
        os.makedirs(os.path.join(dev_sim, "scripts"), exist_ok=True)
        textio.write_text(os.path.join(dev_sim, "skills", "along-init", "SKILL.md"), "---\nname: along-init\n---\n")
        textio.write_text(os.path.join(dev_sim, "skills", "along-version-bump", "SKILL.md"), "---\nname: along-version-bump\n---\n")
        shutil.copy2(_HOOK_SCRIPT, os.path.join(dev_sim, "scripts", "along_hook.py"))
        return dev_sim

    def test_hook_command_uses_python3_on_posix(self) -> None:
        dev_sim = self._make_dev_sim("dev-sim-posix")
        with mock.patch.dict(os.environ, self.env, clear=True), \
                mock.patch("alongkit.hooks.config._hook_python", return_value="python3"):
            cmd = get_hook_command("claude", "PreToolUse", repo_root=dev_sim)
            self.assertTrue(cmd.startswith("python3 "), f"Expected python3 prefix, got: {cmd}")

    def test_hook_command_uses_python_on_windows(self) -> None:
        dev_sim = self._make_dev_sim("dev-sim-win")
        with mock.patch.dict(os.environ, self.env, clear=True), \
                mock.patch("alongkit.hooks.config._hook_python", return_value="python"):
            cmd = get_hook_command("claude", "PreToolUse", repo_root=dev_sim)
            self.assertTrue(cmd.startswith("python "), f"Expected python prefix, got: {cmd}")
            self.assertFalse(cmd.startswith("python3"), f"Did not expect python3 prefix, got: {cmd}")

    def test_reinstall_rewrites_legacy_python_hook_on_posix(self) -> None:
        installed_hook = _ihc_seed_installed_along_hook(self.along_home)
        claude_dir = os.path.join(self.home, ".claude")
        codex_dir = os.path.join(self.home, ".codex")
        os.makedirs(claude_dir, exist_ok=True)
        os.makedirs(codex_dir, exist_ok=True)
        claude_settings = os.path.join(claude_dir, "settings.json")
        codex_hooks = os.path.join(codex_dir, "hooks.json")
        foreign_cmd = "echo foreign-hook-preserved"

        textio.write_text(
            claude_settings,
            json.dumps({
                "hooks": {
                    "PreToolUse": [
                        {"matcher": "Edit", "hooks": [{"type": "command", "command": f"python {installed_hook} --runtime claude --event PreToolUse"}]},
                        {"hooks": [{"type": "command", "command": foreign_cmd}]},
                    ]
                }
            }, indent=2) + "\n",
        )
        textio.write_text(
            codex_hooks,
            json.dumps({
                "hooks": {
                    "PreToolUse": [
                        {"matcher": "Bash", "hooks": [{"type": "command", "command": f"python {installed_hook} --runtime codex --event PreToolUse"}]},
                        {"hooks": [{"type": "command", "command": foreign_cmd}]},
                    ]
                }
            }, indent=2) + "\n",
        )

        with mock.patch.dict(os.environ, self.env, clear=True), \
                mock.patch("alongkit.hooks.config._hook_python", return_value="python3"):
            st_c1, msg_c1 = install_claude_hooks(is_global=True, target_home=claude_dir)
            st_x1, msg_x1 = install_codex_hooks(is_global=True, target_home=codex_dir)
            self.assertEqual(st_c1, "installed", msg_c1)
            self.assertEqual(st_x1, "installed", msg_x1)

            claude_bytes_1 = open(claude_settings, "rb").read()
            codex_bytes_1 = open(codex_hooks, "rb").read()

            for label, mpath in (("claude", claude_settings), ("codex", codex_hooks)):
                cmds = _ihc_collect_manifest_commands(mpath)
                self.assertIn(foreign_cmd, cmds, f"{label} lost foreign hook")
                along_cmds = [c for c in cmds if "along_hook.py" in c]
                self.assertTrue(along_cmds, f"{label} has no Along commands")
                for c in along_cmds:
                    self.assertTrue(c.startswith("python3 "), f"{label} command not python3: {c}")
                    self.assertFalse(c.startswith("python "), f"{label} command still uses python: {c}")

            # Second run must be byte-identical and report present
            st_c2, msg_c2 = install_claude_hooks(is_global=True, target_home=claude_dir)
            st_x2, msg_x2 = install_codex_hooks(is_global=True, target_home=codex_dir)
            self.assertEqual(st_c2, "present", msg_c2)
            self.assertEqual(st_x2, "present", msg_x2)
            self.assertEqual(open(claude_settings, "rb").read(), claude_bytes_1)
            self.assertEqual(open(codex_hooks, "rb").read(), codex_bytes_1)

    def test_doctor_fails_on_broken_project_and_global_hook_commands(self) -> None:
        repo_dir = self._make_consumer_git_repo("broken-doctor")
        proc.run_capture(
            [sys.executable, _INIT_SCRIPT, repo_dir, "--no-hooks", "--no-rules", "--no-git", "--no-migrate"],
            cwd=repo_dir,
            env=self.env,
        )
        broken_claude = os.path.join(repo_dir, ".claude", "settings.json")
        os.makedirs(os.path.dirname(broken_claude), exist_ok=True)
        textio.write_text(
            broken_claude,
            json.dumps({
                "hooks": {
                    "UserPromptSubmit": [{
                        "hooks": [{
                            "type": "command",
                            "command": "python scripts/along_hook.py --runtime claude --event UserPromptSubmit",
                        }]
                    }]
                }
            }, indent=2),
        )

        res = proc.run_capture([sys.executable, _EXEC_SCRIPT, "doctor"], cwd=repo_dir, env=self.env)
        self.assertEqual(res.returncode, 1, f"Expected exit 1 on broken hook:\n{res.stdout}\n{res.stderr}")
        self.assertIn("[FAIL]", res.stdout)
        self.assertIn("settings.json", res.stdout)
        self.assertIn("along_hook.py", res.stdout)

        # Also check DSH cordis.patch.yml pointing to missing configPath
        os.remove(broken_claude)
        dsh_dir = os.path.join(repo_dir, ".dsh")
        os.makedirs(dsh_dir, exist_ok=True)
        textio.write_text(
            os.path.join(dsh_dir, "cordis.patch.yml"),
            "- id: along-hooks-bridge\n  name: '@deepseek-ai/dsh-hooks-claude-code'\n  config:\n    configPath: ./.dsh/missing-hooks.json\n",
        )
        res_dsh = proc.run_capture([sys.executable, _EXEC_SCRIPT, "doctor"], cwd=repo_dir, env=self.env)
        self.assertEqual(res_dsh.returncode, 1)
        self.assertIn("[FAIL]", res_dsh.stdout)
        self.assertIn("cordis.patch.yml", res_dsh.stdout)

        # Also check global ~/.claude/settings.json pointing to non-existent along_hook.py
        os.remove(os.path.join(dsh_dir, "cordis.patch.yml"))
        global_claude = os.path.join(self.home, ".claude", "settings.json")
        os.makedirs(os.path.dirname(global_claude), exist_ok=True)
        textio.write_text(
            global_claude,
            json.dumps({
                "hooks": {
                    "PreToolUse": [{
                        "hooks": [{
                            "type": "command",
                            "command": "python ~/missing_bin/along_hook.py --runtime claude --event PreToolUse",
                        }]
                    }]
                }
            }),
        )
        res_global = proc.run_capture([sys.executable, _EXEC_SCRIPT, "doctor"], cwd=repo_dir, env=self.env)
        self.assertEqual(res_global.returncode, 1)
        self.assertIn("[FAIL]", res_global.stdout)
        self.assertIn("settings.json", res_global.stdout)

    def test_along_init_without_along_home_bin_falls_back_to_checkout_hook_script(self) -> None:
        repo_dir = self._make_consumer_git_repo("fallback-consumer")
        # self.along_home has NO bin/along_hook.py -> falls back to repo.resolve_tool_script("along_hook.py")
        res = proc.run_capture(
            [sys.executable, _INIT_SCRIPT, repo_dir, "--profile", "standard", "--no-rules", "--no-git", "--no-migrate"],
            cwd=repo_dir,
            env=self.env,
        )
        self.assertEqual(res.returncode, 0, f"{res.stdout}\n{res.stderr}")
        claude_global = os.path.join(self.home, ".claude", "settings.json")
        self.assertTrue(os.path.isfile(claude_global))
        cmds = _ihc_collect_manifest_commands(claude_global)
        self.assertTrue(cmds)
        expected_fallback = os.path.normcase(os.path.abspath(_HOOK_SCRIPT))
        for cmd in cmds:
            extracted = extract_hook_script_path(cmd)
            self.assertIsNotNone(extracted)
            self.assertTrue(os.path.isfile(extracted))
            self.assertEqual(os.path.normcase(os.path.abspath(extracted)), expected_fallback)

    def test_opencode_and_pi_templates_honor_along_home_and_fallback_env(self) -> None:
        pi_src = textio.read_text(os.path.join(SCRIPTS_DIR, "alongkit", "hooks", "pi_extension.ts"))
        self.assertIn("process.env.ALONG_HOME", pi_src)
        self.assertIn("process.env.ALONG_HOOK_SCRIPT", pi_src)

        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("node binary unavailable")

        plugin_src = os.path.join(SCRIPTS_DIR, "alongkit", "hooks", "opencode_plugin.js")
        along_hook_bin = os.path.join(self.along_home, "bin", "along_hook.py")
        os.makedirs(os.path.dirname(along_hook_bin), exist_ok=True)
        log_file = os.path.join(self.base, "opencode_calls.jsonl")
        textio.write_text(
            along_hook_bin,
            "import json, sys\n"
            f"with open({log_file!r}, 'a', encoding='utf-8') as f:\n"
            "    f.write(sys.stdin.read() + '\\n')\n",
        )
        empty_proj = os.path.join(self.base, "empty-proj")
        os.makedirs(empty_proj, exist_ok=True)

        eval_js = (
            "import { pathToFileURL } from 'node:url';\n"
            "const mod = await import(pathToFileURL(process.argv[1]).href);\n"
            "let promptFn;\n"
            "await mod.default.setup({\n"
            "  location: { directory: process.argv[2] },\n"
            "  session: { hook: async (n, fn) => { if (n === 'prompt') promptFn = fn; } }\n"
            "});\n"
            "await promptFn({ sessionID: 'oc-env-test', prompt: 'hello' });\n"
        )
        env = dict(self.env)
        env["ALONG_PYTHON"] = sys.executable
        res = subprocess.run(
            [node_bin, "--input-type=module", "-e", eval_js, plugin_src, empty_proj],
            env=env,
            cwd=empty_proj,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(res.returncode, 0, f"{res.stdout}\n{res.stderr}")
        self.assertTrue(os.path.isfile(log_file), "opencode_plugin.js did not resolve ALONG_HOME/bin/along_hook.py")

        # Also verify ALONG_HOOK_SCRIPT fallback when ALONG_HOME/bin/along_hook.py does not exist
        os.remove(along_hook_bin)
        fallback_script = os.path.join(self.base, "fallback_along_hook.py")
        fallback_log = os.path.join(self.base, "opencode_fallback_calls.jsonl")
        textio.write_text(
            fallback_script,
            "import sys\n"
            f"with open({fallback_log!r}, 'a', encoding='utf-8') as f:\n"
            "    f.write(sys.stdin.read() + '\\n')\n",
        )
        env_fb = dict(env)
        env_fb["ALONG_HOOK_SCRIPT"] = fallback_script
        res_fb = subprocess.run(
            [node_bin, "--input-type=module", "-e", eval_js, plugin_src, empty_proj],
            env=env_fb,
            cwd=empty_proj,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(res_fb.returncode, 0, f"{res_fb.stdout}\n{res_fb.stderr}")
        self.assertTrue(os.path.isfile(fallback_log), "opencode_plugin.js did not fall back to ALONG_HOOK_SCRIPT")


if __name__ == "__main__":
    unittest.main(verbosity=2)
