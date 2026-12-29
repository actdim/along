#!/usr/bin/env python3
"""
tests/test_installers.py - the installers install the same thing, destroy nothing, and
say only what is true.

The four guarantees, each tied to a way the previous installers were wrong
(`[bug--installer-parity-and-destructive-rules-overwrite]`):

1. **Parity by artifact, not by name.** Both installers are run against a throwaway
   checkout and their output on disk is compared to `alongkit.install.planned_files`,
   the single description of the installed layout. The previous parity test compared
   skill folder NAMES, which is why `install.sh` shipped without installing `rules/`
   at all and no test noticed for months.

2. **Nothing a user wrote is deleted.** `install.ps1` opened with
   `Remove-Item -Recurse -Force ~/.claude/rules` on every run, and the release engine
   ran the installer unasked. A user rule file is planted before each install and must
   still be there afterwards, and after an uninstall.

3. **A link install stays a link install.** The symlink fallback creates a Windows
   junction, which `os.path.islink` does not report. Recording the files behind it
   would make an uninstall delete the source checkout, so the test uninstalls a linked
   install and counts the checkout's files afterwards.

   The same uninstall takes Along's runtime hooks out of the provider settings first
   (`[bug--uninstall-leaves-runtime-hooks]`), and leaves every foreign hook in place.

4. **No claimed success that never happened.** MCP registration is written only where
   the contract is verified, an unparseable configuration file is left alone rather
   than replaced, and everything else is reported as skipped.

Hermetic rule: every installer invocation targets `hermetic.make_installer_checkout()`
and homes under `tempfile`, never `REPO_ROOT` and never the developer's real
`~/.claude`. See `tests/test_zz_hermetic_suite.py`.
"""

import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
for _path in (REPO_ROOT, SCRIPTS_DIR, os.path.dirname(os.path.abspath(__file__))):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from alongkit import install, proc
from alongkit.hooks import config as hook_config
import hermetic


class InstallerCase(unittest.TestCase):
    """Shared fixtures: one throwaway checkout, one throwaway user home per test."""

    @classmethod
    def setUpClass(cls):
        cls.checkout = hermetic.make_installer_checkout()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.checkout, ignore_errors=True)

    def make_home(self):
        """A user home with a space in its path, removed when the test ends."""
        home = tempfile.mkdtemp(prefix="along home ")
        self.addCleanup(shutil.rmtree, home, ignore_errors=True)
        return home

    def homes_for(self, home):
        return install.Homes.defaults(
            home,
            along=os.path.join(home, ".along"),
            claude=os.path.join(home, ".claude"),
            codex=os.path.join(home, ".codex"),
            opencode=os.path.join(home, ".config", "opencode"),
            antigravity=os.path.join(home, ".gemini", "config"),
            dsh=os.path.join(home, ".dsh"),
            cursor=os.path.join(home, ".cursor"),
            pi=os.path.join(home, ".pi", "agent"))

    def home_arguments(self, home, style):
        """The home overrides in the argument style of one installer."""
        pairs = [("along-home", os.path.join(home, ".along")),
                 ("claude-home", os.path.join(home, ".claude")),
                 ("codex-home", os.path.join(home, ".codex")),
                 ("opencode-home", os.path.join(home, ".config", "opencode")),
                 ("antigravity-home", os.path.join(home, ".gemini", "config")),
                 ("dsh-home", os.path.join(home, ".dsh")),
                 ("cursor-home", os.path.join(home, ".cursor")),
                 ("pi-home", os.path.join(home, ".pi", "agent"))]
        if style == "sh":
            return [f"--{name}={value}" for name, value in pairs]
        flags = {"along-home": "-AlongHome", "claude-home": "-ClaudeHome",
                 "codex-home": "-CodexHome", "opencode-home": "-OpencodeHome",
                 "antigravity-home": "-AntigravityHome", "dsh-home": "-DshHome",
                 "cursor-home": "-CursorHome", "pi-home": "-PiHome"}
        arguments = []
        for name, value in pairs:
            arguments.extend([flags[name], value])
        return arguments

    def plant_user_rule(self, home):
        """A file the user wrote into a provider home, which an install must not touch."""
        path = os.path.join(home, ".along", "rules", "my-own-rule.md")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with io.open(path, "w", encoding="utf-8") as handle:
            handle.write("# My own rule\n\nWritten by the user, not by Along.\n")
        return path

    def installed_under(self, roots):
        """Every file (or link) actually on disk under the install's own roots."""
        found = set()
        for root in roots:
            if not os.path.isdir(root):
                continue
            for current, dirs, files in os.walk(root):
                if install.is_link(current):
                    found.add(install.path_key(current))
                    dirs[:] = []
                    continue
                keep = []
                for name in sorted(dirs):
                    path = os.path.join(current, name)
                    if install.is_link(path):
                        found.add(install.path_key(path))
                    else:
                        keep.append(name)
                dirs[:] = keep
                for name in files:
                    found.add(install.path_key(os.path.join(current, name)))
        return found

    def _fake_install(self, homes, providers=install.PROVIDERS):
        """Put the planned files on disk without running a shell installer."""
        for dest, source in install.planned_files(self.checkout, homes, providers).items():
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.copy2(source, dest)

    def read_manifest(self, home):
        path = os.path.join(home, ".along", install.MANIFEST_NAME)
        self.assertTrue(os.path.isfile(path), f"no install manifest at {path}")
        with io.open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)

    def bash(self):
        found = shutil.which("bash")
        if not found:
            self.skipTest("bash is unavailable")
        if sys.platform == "win32":
            # On Windows, bash.exe is usually WSL, which might be installed
            # but lack a default distro or have a non-standard one like docker-desktop.
            probe = proc.run_capture([found, "-c", "echo 1"])
            if not probe.ok:
                self.skipTest(f"bash is present but broken or WSL distro is unsupported: {probe.stderr.strip()}")
        return found

    def powershell(self):
        if sys.platform != "win32":
            self.skipTest("install.ps1 is only exercised on Windows")
        found = shutil.which("powershell") or shutil.which("pwsh")
        if not found:
            self.skipTest("powershell is unavailable")
        return found

    def run_sh(self, arguments, env=None):
        command = [self.bash(), os.path.join(self.checkout, "install.sh")] + arguments
        result = proc.run_capture(command, cwd=self.checkout, timeout=600, env=env)
        self.assertTrue(result.ok,
                        f"install.sh failed ({result.returncode})\n"
                        f"{result.stdout}\n{result.stderr}")
        return result

    def run_ps1(self, arguments, env=None):
        command = [self.powershell(), "-NoProfile", "-ExecutionPolicy", "Bypass",
                   "-File", os.path.join(self.checkout, "install.ps1")] + arguments
        result = proc.run_capture(command, cwd=self.checkout, timeout=600, env=env)
        self.assertTrue(result.ok,
                        f"install.ps1 failed ({result.returncode})\n"
                        f"{result.stdout}\n{result.stderr}")
        return result


class TestInstalledLayoutPlan(InstallerCase):
    """`planned_files` is the specification both installers are measured against."""

    def test_rules_are_planned_for_along_home(self):
        homes = self.homes_for(self.make_home())
        plan = install.planned_files(self.checkout, homes)
        rules = os.path.join(homes.along, "rules", "INDEX.md")
        self.assertIn(rules, plan,
                      "along home must receive the rule packs")

    def test_engines_and_the_shared_package_land_in_along_bin(self):
        homes = self.homes_for(self.make_home())
        plan = install.planned_files(self.checkout, homes)
        self.assertIn(os.path.join(homes.bin, "along_exec.py"), plan)
        self.assertIn(os.path.join(homes.bin, "alongkit", "install.py"), plan)

    def test_opencode_gets_one_command_per_skill_and_the_helper_engines(self):
        homes = self.homes_for(self.make_home())
        plan = install.planned_files(self.checkout, homes, ["opencode"])
        commands = os.path.join(homes.opencode, "commands")
        for skill in install.source_skills(self.checkout):
            self.assertIn(os.path.join(commands, skill + ".md"), plan)
        helper = os.path.join(homes.opencode, "actdim-along")
        self.assertIn(os.path.join(helper, "protocol.md"), plan)
        self.assertIn(os.path.join(helper, "protocol-reference.md"), plan)
        self.assertIn(os.path.join(helper, "alongkit", "repo.py"), plan)

    def test_the_user_configuration_is_not_owned_by_the_install(self):
        """`~/.along/config.yaml` is seeded once and then belongs to the user."""
        homes = self.homes_for(self.make_home())
        plan = install.planned_files(self.checkout, homes)
        self.assertNotIn(os.path.join(homes.along, "config.yaml"), plan)
        self.assertNotIn(os.path.join(homes.along, "config.json"), plan)

    def test_cursor_gets_skill_folders(self):
        homes = self.homes_for(self.make_home())
        plan = install.planned_files(self.checkout, homes, ["cursor"])
        for skill in install.source_skills(self.checkout):
            self.assertIn(os.path.join(homes.cursor, "skills", skill, "SKILL.md"), plan)

    def test_pi_gets_skill_folders_under_agent_dir_and_respects_env_override(self):
        self.assertIn("pi", install.PROVIDERS)
        self.assertIn("pi", install.FOLDER_PROVIDERS)
        home = self.make_home()
        prev = os.environ.pop("PI_CODING_AGENT_DIR", None)
        try:
            default_homes = install.Homes.defaults(home)
            self.assertEqual(default_homes.pi, os.path.join(home, ".pi", "agent"))
            plan = install.planned_files(self.checkout, default_homes, ["pi"])
            for skill in install.source_skills(self.checkout):
                self.assertIn(os.path.join(default_homes.pi, "skills", skill, "SKILL.md"), plan)

            custom_pi = os.path.join(home, "custom-pi-agent")
            os.environ["PI_CODING_AGENT_DIR"] = custom_pi
            env_homes = install.Homes.defaults(home)
            self.assertEqual(env_homes.pi, os.path.abspath(custom_pi))
        finally:
            if prev is not None:
                os.environ["PI_CODING_AGENT_DIR"] = prev
            else:
                os.environ.pop("PI_CODING_AGENT_DIR", None)

    def test_along_update_global_skill_paths_include_pi(self):
        from scripts import along_update
        home = self.make_home()
        custom_pi = os.path.join(home, "custom-pi-agent")
        prev_home = os.environ.get("HOME")
        prev_up = os.environ.get("USERPROFILE")
        prev_pi = os.environ.get("PI_CODING_AGENT_DIR")
        try:
            os.environ["HOME"] = home
            os.environ["USERPROFILE"] = home
            os.environ.pop("PI_CODING_AGENT_DIR", None)
            default_paths = along_update.get_global_skill_paths()
            self.assertIn(
                os.path.join(home, ".pi", "agent", "skills", "along-init", "protocol.md"),
                default_paths,
            )
            os.environ["PI_CODING_AGENT_DIR"] = custom_pi
            override_paths = along_update.get_global_skill_paths()
            self.assertIn(
                os.path.join(custom_pi, "skills", "along-init", "protocol.md"),
                override_paths,
            )
        finally:
            for key, val in (("HOME", prev_home), ("USERPROFILE", prev_up), ("PI_CODING_AGENT_DIR", prev_pi)):
                if val is not None:
                    os.environ[key] = val
                else:
                    os.environ.pop(key, None)


class TestInstallManifestLifecycle(InstallerCase):

    def test_a_second_sync_reports_everything_unchanged(self):
        home = self.make_home()
        homes = self.homes_for(home)
        self._fake_install(homes)
        first = install.sync_manifest(self.checkout, homes, install.PROVIDERS, "9.9.9")
        second = install.sync_manifest(self.checkout, homes, install.PROVIDERS, "9.9.9")
        self.assertEqual(first["missing"], [])
        self.assertGreater(first["installed"], 0)
        self.assertEqual((second["added"], second["changed"]), (0, 0))
        self.assertEqual(second["unchanged"], second["installed"])

    def test_a_superseded_file_is_pruned_and_a_user_file_is_not(self):
        home = self.make_home()
        homes = self.homes_for(home)
        self._fake_install(homes)
        install.sync_manifest(self.checkout, homes, install.PROVIDERS, "9.9.9")

        user_file = self.plant_user_rule(home)
        superseded = os.path.join(homes.along, "rules", "languages", "retired.md")
        os.makedirs(os.path.dirname(superseded), exist_ok=True)
        with io.open(superseded, "w", encoding="utf-8") as handle:
            handle.write("# A rule pack Along used to ship\n")
        # Claim it in the manifest, exactly as a previous version of Along would have.
        path = install.manifest_path(homes.along)
        with io.open(path, "r", encoding="utf-8") as handle:
            manifest = json.load(handle)
        manifest["files"][install.path_key(superseded)] = "0" * 16
        with io.open(path, "w", encoding="utf-8") as handle:
            json.dump(manifest, handle)

        report = install.sync_manifest(self.checkout, homes, install.PROVIDERS, "9.9.9")
        self.assertIn(install.path_key(superseded), report["removed"])
        self.assertFalse(os.path.exists(superseded))
        self.assertTrue(os.path.isfile(user_file),
                        "an install removed a file the user wrote; this is the whole bug")

    def test_pruning_is_scoped_to_the_providers_of_this_run(self):
        """Installing one provider must not uninstall another."""
        home = self.make_home()
        homes = self.homes_for(home)
        self._fake_install(homes)
        install.sync_manifest(self.checkout, homes, install.PROVIDERS, "9.9.9")
        codex_skill = os.path.join(homes.codex, "skills", "along-init", "SKILL.md")
        self.assertTrue(os.path.isfile(codex_skill))

        install.sync_manifest(self.checkout, homes, ["claude"], "9.9.9")
        self.assertTrue(os.path.isfile(codex_skill),
                        "a claude-only install pruned the codex install")
        manifest = self.read_manifest(home)
        self.assertIn(install.path_key(codex_skill), manifest["files"],
                      "the codex files must stay recorded, or uninstall would miss them")

    def test_uninstall_removes_only_recorded_files(self):
        home = self.make_home()
        homes = self.homes_for(home)
        self._fake_install(homes)
        user_file = self.plant_user_rule(home)
        install.sync_manifest(self.checkout, homes, install.PROVIDERS, "9.9.9")

        report = install.uninstall(homes.along)
        self.assertEqual(report["failed"], [])
        self.assertGreater(len(report["removed"]), 0)
        self.assertTrue(os.path.isfile(user_file))
        self.assertFalse(os.path.exists(
            os.path.join(homes.claude, "skills", "along-init", "SKILL.md")))
        self.assertFalse(os.path.isfile(install.manifest_path(homes.along)))


class TestUninstallUnregistersHooks(InstallerCase):
    """[bug--uninstall-leaves-runtime-hooks]: a hook entry left behind starts a deleted script, and
    Python's exit code 2 reads as "block the tool" in Claude Code."""

    FOREIGN_STOP = {"hooks": [{"type": "command", "command": "echo mine"}]}
    FOREIGN_PATCH = "- id: mine\n  name: \"@me/plugin\" # keep\n"

    def setUp(self):
        self.home = self.make_home()
        self.homes = self.homes_for(self.home)
        env = {**os.environ, "HOME": self.home, "USERPROFILE": self.home, "ALONG_HOME": self.homes.along}
        for var in ("ALONG_ENGINE_DIR", *hermetic.PROVIDER_HOME_VARS, "DSH_HOME"):
            env.pop(var, None)
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def path(self, provider, *parts):
        return os.path.join(self.homes.provider_home(provider), *parts)

    def write(self, path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with io.open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        return path

    def read(self, path):
        with io.open(path, "r", encoding="utf-8") as handle:
            return handle.read()

    def load(self, path):
        return json.loads(self.read(path))

    def install(self):
        """The engine, the hooks of every runtime, Cursor's opt-in ones, and the manifest."""
        self._fake_install(self.homes)
        self.install_hooks()
        install.sync_manifest(self.checkout, self.homes, install.PROVIDERS, "9.9.9")

    def install_hooks(self):
        for provider in install.PROVIDERS:
            hook = getattr(hook_config, f"install_{provider}_hooks")
            status, message = hook(is_global=True, target_home=self.homes.provider_home(provider))
            self.assertEqual(status, "installed", message)

    def mentions(self):
        """Files below the home that still name the hook script."""
        found = []
        for current, _dirs, files in os.walk(self.home):
            for name in files:
                with open(os.path.join(current, name), "rb") as handle:
                    if b"along_hook.py" in handle.read():
                        found.append(os.path.join(current, name))
        return found

    def snapshot(self):
        return {path: install.file_digest(path) for path in install.walk_tree(self.home)}

    def test_nothing_starts_the_deleted_script(self):
        self.install()
        self.assertGreater(len(self.mentions()), 6)
        report = install.uninstall(self.homes.engine)
        self.assertEqual((report["hooks_failed"], report["hooks_kept"], report["failed"]), ([], [], []))
        self.assertEqual(self.mentions(), [])
        self.assertEqual(len(report["hooks_removed"]), 8, report["hooks_removed"])
        for path in (self.path("opencode", "plugins", "along-gates.js"),
                     self.path("pi", "extensions", "along-gates.ts"),
                     self.path("dsh", "profiles", "desktop", hook_config.DSH_HOOKS_FILE_NAME)):
            self.assertFalse(os.path.exists(path), path)
        # Attribution is a setting the user may have chosen, so it stays.
        self.assertIn("attribution", self.load(self.path("claude", "settings.json")))
        self.assertEqual(self.load(self.path("codex", "hooks.json")), {})

        before = self.snapshot()
        again = install.uninstall(self.homes.engine, homes=self.homes)
        self.assertEqual((again["hooks_removed"], again["hooks_failed"], again["failed"]), ([], [], []))
        self.assertEqual(self.snapshot(), before)

    def test_a_command_with_the_windows_short_name_is_along_s(self):
        """With a space in the home path, older versions wrote the 8.3 name of the script."""
        short = [{"hooks": [{"type": "command", "command":
                             f"python C:/Users/ME~1/ALONG~1/bin/{name} --runtime claude --event Stop"}]}
                 for name in ("AL5D17~1.PY", "ALONG_~1.PY")]
        # The same kind of name without Along's arguments, and another script's name.
        foreign = [{"hooks": [{"type": "command", "command": command}]} for command in
                   ("python C:/tools/ALONG_~1.PY --check", "python C:/tools/OTHER~1.PY --runtime claude")]
        settings = self.path("claude", "settings.json")
        self.write(settings, json.dumps({"hooks": {"Stop": [*short, *foreign]}}))
        self.install()
        stop = self.load(settings)["hooks"]["Stop"]
        self.assertEqual(len(stop), 3, "the old entries are replaced, not added to")

        self.write(settings, json.dumps({"hooks": {"Stop": [*short, *foreign]}}))
        install.uninstall(self.homes.engine)
        self.assertEqual(self.load(settings), {"hooks": {"Stop": foreign}})

    def test_a_short_path_keeps_the_name_of_the_script(self):
        def shorten(_path, buffer, _size):
            buffer.value = "C:\\Users\\ME~1\\ALONG~1\\bin\\AL5D17~1.PY"
            return len(buffer.value)

        import ctypes
        windll = mock.Mock()
        windll.kernel32.GetShortPathNameW.side_effect = shorten
        with mock.patch.object(hook_config.sys, "platform", "win32"), \
                mock.patch.object(ctypes, "windll", windll, create=True):
            self.assertEqual(hook_config._format_hook_script_path("C:/Users/Me Too/.along/bin/along_hook.py"),
                             "C:/Users/ME~1/ALONG~1/bin/along_hook.py")

    def test_foreign_hooks_and_settings_are_unchanged(self):
        settings = self.path("claude", "settings.json")
        self.write(settings, json.dumps({"model": "sonn\u00e9", "hooks": {"Stop": [self.FOREIGN_STOP]}}))
        for profile in ("desktop", "work"):
            self.write(self.path("dsh", "profiles", profile, "cordis.patch.yml"), self.FOREIGN_PATCH)
        self.write(self.path("antigravity", "hooks.json"), json.dumps({"my-gates": {"PreToolUse": []}}))
        self.install()

        data = self.load(settings)
        along = data["hooks"]["PreToolUse"][0]["hooks"][0]
        mine = {"type": "command", "command": "echo mixed"}
        data["hooks"]["PreToolUse"][0]["hooks"] = [along, mine]
        self.write(settings, json.dumps(data))

        report = install.uninstall(self.homes.engine)
        self.assertEqual(report["hooks_failed"], [])
        self.assertEqual(self.mentions(), [])
        left = self.load(settings)
        self.assertEqual(left["model"], "sonn\u00e9")
        self.assertIn("sonn\u00e9", self.read(settings))
        self.assertEqual(left["hooks"]["Stop"], [self.FOREIGN_STOP])
        self.assertEqual(left["hooks"]["PreToolUse"][0]["hooks"], [mine])
        self.assertEqual(sorted(left["hooks"]), ["PreToolUse", "Stop"])
        self.assertEqual(self.load(self.path("antigravity", "hooks.json")), {"my-gates": {"PreToolUse": []}})
        for profile in ("desktop", "work"):
            patch = self.read(self.path("dsh", "profiles", profile, "cordis.patch.yml"))
            self.assertNotIn(hook_config.DSH_BRIDGE_ID, patch)
            self.assertIn("id: mine", patch)
            self.assertIn("# keep", patch)

    def test_a_bridge_of_foreign_dsh_hooks_stays(self):
        self.install()
        hooks_file = self.path("dsh", "profiles", "desktop", hook_config.DSH_HOOKS_FILE_NAME)
        data = self.load(hooks_file)
        data["hooks"]["Stop"].append(self.FOREIGN_STOP)
        self.write(hooks_file, json.dumps(data))
        report = install.uninstall(self.homes.engine)
        self.assertEqual(self.load(hooks_file), {"hooks": {"Stop": [self.FOREIGN_STOP]}})
        self.assertIn(hook_config.DSH_BRIDGE_ID,
                      self.read(self.path("dsh", "profiles", "desktop", "cordis.patch.yml")))
        self.assertEqual(len(report["hooks_kept"]), 1, report["hooks_kept"])
        self.assertEqual(self.mentions(), [])

    def test_a_changed_bridge_file_is_kept_and_reported(self):
        self.install()
        plugin = self.path("opencode", "plugins", "along-gates.js")
        self.write(plugin, self.read(plugin) + "\n// my change\n")
        report = install.uninstall(self.homes.engine)
        self.assertTrue(os.path.isfile(plugin))
        self.assertEqual([line for line in report["hooks_kept"] if plugin in line], report["hooks_kept"])
        self.assertEqual(len(report["hooks_kept"]), 1)
        self.assertFalse(os.path.exists(self.path("pi", "extensions", "along-gates.ts")))

    def test_a_bridge_file_of_another_version_is_known_by_its_recorded_digest(self):
        self.install()
        plugin = self.path("opencode", "plugins", "along-gates.js")
        self.write(plugin, "// what an older Along shipped\n")
        manifest = install.read_manifest(self.homes.engine)
        self.assertNotIn(install.path_key(plugin), manifest["files"])
        manifest["hook_files"][install.path_key(plugin)] = install.file_digest(plugin)
        install.write_manifest(self.homes.engine, manifest)

        # A sync that did not write the plugin keeps what is known about it.
        install.sync_manifest(self.checkout, self.homes, ["claude"], "9.9.9")
        self.assertEqual(install.read_manifest(self.homes.engine)["hook_files"], manifest["hook_files"])
        self.assertEqual(install.uninstall(self.homes.engine)["hooks_kept"], [])
        self.assertFalse(os.path.exists(plugin))

    def test_a_manifest_of_an_older_along_still_works(self):
        self.install()
        manifest = install.read_manifest(self.homes.engine)
        del manifest["hook_files"]
        install.write_manifest(self.homes.engine, manifest)
        self.assertEqual(install.uninstall(self.homes.engine)["hooks_kept"], [])
        self.assertEqual(self.mentions(), [])

    def test_an_unreadable_file_stops_the_uninstall_before_any_change(self):
        cases = {
            ("claude", "settings.json"): "{ \"hooks\": along_hook.py",
            ("codex", "hooks.json"): "[\"along_hook.py\"]",
            ("dsh", "profiles", "desktop", "cordis.patch.yml"): "- id: along-hooks-bridge\n  - broken: [\n",
        }
        for parts, text in cases.items():
            with self.subTest(file=parts[-1]):
                self.install()
                broken = self.path(*parts)
                original = self.read(broken)
                self.write(broken, text)
                before = self.snapshot()
                report = install.uninstall(self.homes.engine)
                self.assertEqual(self.snapshot(), before)
                self.assertEqual(report["removed"], [])
                self.assertEqual(report["hooks_removed"], [])
                self.assertEqual(len(report["hooks_failed"]), 1)
                self.assertIn(broken, report["hooks_failed"][0])

                result = proc.run_capture(
                    [sys.executable, os.path.join(SCRIPTS_DIR, "install_manifest.py"), "uninstall",
                     "--user-home", self.home, "--along-home", self.homes.along])
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn(broken, result.stderr)
                self.assertIn("No installed file was deleted", result.stderr)
                self.assertEqual(self.snapshot(), before)

                self.write(broken, original)
                self.assertEqual(install.uninstall(self.homes.engine)["hooks_failed"], [])
                self.assertEqual(self.mentions(), [])
                shutil.rmtree(self.home)
                os.makedirs(self.home)

    def test_a_broken_file_without_along_hooks_is_none_of_our_business(self):
        self.install()
        broken = self.write(self.path("codex", "hooks.json"), "{ not json")
        self.assertEqual(install.uninstall(self.homes.engine)["hooks_failed"], [])
        self.assertEqual(self.read(broken), "{ not json")
        self.assertEqual(self.mentions(), [])

    def test_a_file_that_cannot_be_written_keeps_the_engine(self):
        self.install()
        with mock.patch.object(hook_config.textio, "write_text", side_effect=PermissionError("read-only")):
            report = install.uninstall(self.homes.engine)
        self.assertEqual(report["removed"], [])
        self.assertIn("read-only", report["hooks_failed"][0])
        self.assertTrue(os.path.isfile(os.path.join(self.homes.bin, "along_hook.py")))
        self.assertTrue(os.path.isfile(install.manifest_path(self.homes.engine)))

    def test_only_entries_of_this_engine_or_of_no_engine_go(self):
        self.install()
        other = self.write(os.path.join(self.home, "other engine", "bin", "along_hook.py"), "")
        missing = os.path.join(self.home, "gone", "bin", "along_hook.py")
        settings = self.path("claude", "settings.json")
        entry = lambda script: {"hooks": [{"type": "command", "command": f'python3 "{script}" --event Stop'}]}
        self.write(settings, json.dumps({"hooks": {"Stop": [
            entry(other), entry(missing), entry("scripts/along_hook.py"),
            entry(os.path.join(self.checkout, "scripts", "along_hook.py")),
            # The copy in the OpenCode helper folder is an installed file like any other.
            entry(self.path("opencode", "actdim-along", "along_hook.py"))]}}))
        report = install.uninstall(self.homes.engine)
        self.assertEqual(self.load(settings), {"hooks": {"Stop": [entry(other)]}})
        self.assertEqual(len(report["hooks_kept"]), 1)
        self.assertIn("other engine", report["hooks_kept"][0])

    def test_dry_run_lists_the_entries_and_changes_nothing(self):
        self.install()
        before = self.snapshot()
        report = install.uninstall(self.homes.engine, dry_run=True)
        self.assertEqual(self.snapshot(), before)
        listed = "\n".join(report["hooks_removed"])
        self.assertIn(f"{self.path('claude', 'settings.json')} (PreToolUse, PostToolUse, Stop, UserPromptSubmit)",
                      listed)
        self.assertIn(self.path("opencode", "plugins", "along-gates.js"), listed)

    def test_hooks_go_without_a_manifest_too(self):
        self._fake_install(self.homes, [])
        self.install_hooks()
        shutil.rmtree(self.homes.along)
        self.assertEqual(install.uninstall(self.homes.engine)["hooks_removed"], [])  # no homes known
        result = proc.run_capture([sys.executable, os.path.join(SCRIPTS_DIR, "install_manifest.py"), "uninstall"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.mentions(), [])

    @unittest.skipIf(sys.platform == "win32", "creating a symlink needs a privilege on Windows")
    def test_a_linked_settings_file_stays_a_link(self):
        real = self.write(os.path.join(self.home, "dotfiles", "settings.json"), "{}")
        os.makedirs(self.homes.claude)
        settings = self.path("claude", "settings.json")
        self.install()
        os.replace(settings, real)
        os.symlink(real, settings)
        install.uninstall(self.homes.engine)
        self.assertTrue(os.path.islink(settings))
        self.assertNotIn("along_hook.py", self.read(real))

    def test_the_installer_itself(self):
        """One real install and uninstall with every home below the throwaway one."""
        settings = self.path("claude", "settings.json")
        self.write(settings, json.dumps({"hooks": {"Stop": [self.FOREIGN_STOP]}}))
        env = {**os.environ, "ALONG_VENV": hermetic.cached_runtime(self)}
        if sys.platform == "win32":
            homes = self.home_arguments(self.home, "ps1") + ["-NoPathUpdate"]
            self.run_ps1(["-Target", "all"] + homes, env=env)
        else:
            homes = self.home_arguments(self.home, "sh")
            self.run_sh(["--target=all"] + homes, env=env)
        installed = self.load(settings)["hooks"]
        self.assertIn(".along", installed["PreToolUse"][0]["hooks"][0]["command"].replace("ALONG~1", ".along"))
        self.assertEqual(len(installed["Stop"]), 2)

        broken = self.path("codex", "hooks.json")
        original = self.read(broken)
        self.write(broken, "{ along_hook.py")
        stop = [os.path.join(self.checkout, "install.ps1" if sys.platform == "win32" else "install.sh")]
        if sys.platform == "win32":
            stop = [self.powershell(), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", *stop, "-Uninstall"]
        else:
            stop = [self.bash(), *stop, "--uninstall"]
        stopped = proc.run_capture(stop + homes, cwd=self.checkout, timeout=600, env=env)
        self.assertEqual(stopped.returncode, 1, stopped.stdout + stopped.stderr)
        self.assertIn("The uninstall is not complete", stopped.stdout + stopped.stderr)
        self.assertTrue(os.path.isfile(os.path.join(self.homes.bin, "along_hook.py")))

        self.write(broken, original)
        done = proc.run_capture(stop + homes, cwd=self.checkout, timeout=600, env=env)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.mentions(), [])
        self.assertEqual(self.load(settings)["hooks"], {"Stop": [self.FOREIGN_STOP]})


class TestInstallNeverDeletesThroughALink(InstallerCase):
    """[debt--installed-engine-drift] REQ-7: on 2026-12-24 `install.ps1 -Symlink` over a copy
    install deleted 24 tracked files in the checkout's `skills/`: the manifest still listed
    the copied files, their folder had become a link, and pruning followed it."""

    def _source_snapshot(self):
        root = os.path.join(self.checkout, "skills")
        return {os.path.relpath(path, root): install.file_digest(path)
                for path in install.walk_tree(root)}

    def _copy_then_link(self, homes):
        """A copy install on record, then its claude skill folders replaced by links."""
        plan = install.planned_files(self.checkout, homes, ("claude",))
        for dest, source in plan.items():
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.copy2(source, dest)
        install.sync_manifest(self.checkout, homes, ("claude",), "9.9.9")
        skills = os.path.join(homes.claude, "skills")
        for name in install.source_skills(self.checkout):
            shutil.rmtree(os.path.join(skills, name))
            self._link(os.path.join(self.checkout, "skills", name), os.path.join(skills, name))

    def _link(self, target, link):
        if sys.platform == "win32":
            made = proc.run_capture(["cmd", "/c", "mklink", "/J", link, target])
            self.assertEqual(made.returncode, 0, made.stdout + made.stderr)
        else:
            os.symlink(target, link, target_is_directory=True)
        self.addCleanup(lambda: os.path.lexists(link) and install.remove_file(
            link, stop_at=os.path.dirname(link)))

    def test_pruning_after_a_link_install_leaves_the_checkout_alone(self):
        homes = self.homes_for(self.make_home())
        before = self._source_snapshot()
        self._copy_then_link(homes)
        recorded = os.path.join(homes.claude, "skills", "along-init", "SKILL.md")

        report = install.sync_manifest(self.checkout, homes, ("claude",), "9.9.9")
        self.assertEqual(self._source_snapshot(), before,
                         "pruning deleted files of the checkout through the link")
        self.assertIn(install.path_key(recorded), report["skipped"])
        self.assertNotIn(install.path_key(recorded), report["removed"])
        files = install.read_manifest(homes.engine)["files"]
        self.assertNotIn(install.path_key(recorded), files)
        self.assertEqual(files[install.path_key(os.path.dirname(recorded))], "symlink")

    def test_uninstall_with_stale_entries_behind_a_link_leaves_the_checkout_alone(self):
        homes = self.homes_for(self.make_home())
        before = self._source_snapshot()
        self._copy_then_link(homes)

        report = install.uninstall(homes.engine)
        self.assertEqual(self._source_snapshot(), before,
                         "uninstall deleted files of the checkout through the link")
        self.assertEqual(report["failed"], [])
        self.assertGreater(len(report["skipped"]), 0)

    def test_a_dry_run_uninstall_does_not_promise_to_delete_through_a_link(self):
        homes = self.homes_for(self.make_home())
        self._copy_then_link(homes)
        report = install.uninstall(homes.engine, dry_run=True)
        recorded = install.path_key(os.path.join(homes.claude, "skills", "along-init", "SKILL.md"))
        self.assertIn(recorded, report["skipped"])
        self.assertNotIn(recorded, report["removed"])

    def test_remove_file_refuses_a_path_outside_its_root_and_takes_a_link_itself(self):
        home = self.make_home()
        inside = os.path.join(home, "owned")
        outside = os.path.join(home, "elsewhere", "kept.md")
        os.makedirs(inside)
        os.makedirs(os.path.dirname(outside))
        with io.open(outside, "w", encoding="utf-8") as handle:
            handle.write("kept\n")
        self.assertFalse(install.remove_file(outside, stop_at=inside))
        self.assertFalse(install.remove_file(outside))
        link = os.path.join(inside, "link")
        self._link(os.path.dirname(outside), link)
        self.assertFalse(install.remove_file(os.path.join(link, "kept.md"), stop_at=inside))
        self.assertTrue(os.path.isfile(outside))
        self.assertTrue(install.remove_file(link, stop_at=inside))
        self.assertFalse(os.path.lexists(link))
        self.assertTrue(os.path.isfile(outside))

    def test_recorded_paths_outside_every_home_leave_the_record_undeleted(self):
        home = self.make_home()
        homes = self.homes_for(home)
        self._copy_then_link(homes)
        foreign = os.path.join(self.make_home(), ".codex", "skills", "along-init", "SKILL.md")
        os.makedirs(os.path.dirname(foreign))
        with io.open(foreign, "w", encoding="utf-8") as handle:
            handle.write("another account's file\n")
        manifest = install.read_manifest(homes.engine)
        manifest["files"][install.path_key(foreign)] = "0" * 16
        install.write_manifest(homes.engine, manifest)

        report = install.sync_manifest(self.checkout, homes, ("claude",), "9.9.9")
        self.assertIn(install.path_key(foreign), report["dropped"])
        self.assertTrue(os.path.isfile(foreign))
        self.assertNotIn(install.path_key(foreign), install.read_manifest(homes.engine)["files"])

    def _run_installer(self, home, linked, uninstall=False):
        if sys.platform == "win32":
            arguments = ["-Uninstall"] if uninstall else ["-Target", "claude"] + (["-Symlink"] if linked else [])
            return self.run_ps1(arguments + self.home_arguments(home, "ps1"))
        arguments = ["--uninstall"] if uninstall else ["--target=claude"] + (["--symlink"] if linked else [])
        return self.run_sh(arguments + self.home_arguments(home, "sh"))

    def test_the_installer_itself_in_both_orders_and_uninstall(self):
        """Copy then link, link then copy, then uninstall: the checkout is never touched."""
        home = self.make_home()
        homes = self.homes_for(home)
        before = self._source_snapshot()
        linked = os.path.join(homes.claude, "skills", "along-init")

        self._run_installer(home, linked=False)
        self.assertFalse(install.is_link(linked))
        self._run_installer(home, linked=True)
        self.assertTrue(install.is_link(linked))
        self.assertEqual(self._source_snapshot(), before, "a link install over a copy install")

        self._run_installer(home, linked=False)
        self.assertFalse(install.is_link(linked))
        self.assertTrue(os.path.isfile(os.path.join(linked, "SKILL.md")))
        self.assertEqual(self._source_snapshot(), before, "a copy install over a link install")

        self._run_installer(home, linked=True)
        self._run_installer(home, linked=False, uninstall=True)
        self.assertEqual(self._source_snapshot(), before, "uninstall")
        self.assertFalse(os.path.lexists(linked))


class TestARealInstallIsCurrent(InstallerCase):
    """[debt--installed-engine-drift] REQ-1, REQ-2: what each real installer puts on disk is
    the engine of its source, byte for byte, so a fresh install is never reported as lagging."""

    @staticmethod
    def _env_with_test_python():
        # The installers look for `python` on PATH; put the interpreter running these tests
        # first, so the result does not depend on what PATH resolves under the test run (a
        # version-manager shim may not). [bug--installer-current-test-env-dependent]
        env = dict(os.environ)
        env["PATH"] = os.path.dirname(sys.executable) + os.pathsep + env.get("PATH", "")
        return env

    def _assert_current(self, home, result):
        from unittest import mock
        from alongkit import enginefit
        homes = self.homes_for(home)
        self.assertTrue(os.path.isfile(install.manifest_path(homes.along)),
                        f"the installer wrote no manifest\n{result.stdout}\n{result.stderr}")
        with mock.patch.dict(os.environ, {"ALONG_HOME": homes.along}):
            os.environ.pop("ALONG_ENGINE_DIR", None)
            record = enginefit.install_record()
            self.assertEqual(
                record["engine_hash"],
                enginefit.engine_hash(os.path.join(self.checkout, "scripts"), self.checkout),
                "the installer changed an engine file while copying it")
            self.assertTrue(install.same_path(record["source"], self.checkout),
                            f"recorded source {record['source']!r} is not {self.checkout!r}")
            self.assertEqual(enginefit.copy_state(self.checkout).state, enginefit.COPY_CURRENT)
            self.assertEqual(enginefit.describe_install()["source_state"], enginefit.COPY_CURRENT)

    def test_bash_install_is_current(self):
        home = self.make_home()
        result = self.run_sh(["--target=claude"] + self.home_arguments(home, "sh"),
                             env=self._env_with_test_python())
        self._assert_current(home, result)

    def test_powershell_install_is_current(self):
        home = self.make_home()
        result = self.run_ps1(["-Target", "claude"] + self.home_arguments(home, "ps1"),
                              env=self._env_with_test_python())
        self._assert_current(home, result)


@unittest.skipUnless(sys.platform == "win32", "8.3 short names exist only on Windows")
class TestShortNamePaths(unittest.TestCase):
    """`install.same_path` and `install.under` see a folder reached through its 8.3 short name
    as the same folder (the GitHub Windows runner's TEMP is a short form).
    [bug--installer-current-test-env-dependent]"""

    def setUp(self):
        import ctypes
        self.long = tempfile.mkdtemp(prefix="along-long-folder-name-")
        self.addCleanup(shutil.rmtree, self.long, ignore_errors=True)
        buf = ctypes.create_unicode_buffer(1024)
        n = ctypes.windll.kernel32.GetShortPathNameW(self.long, buf, len(buf))
        self.short = buf.value if n else self.long
        if os.path.normcase(self.short) == os.path.normcase(self.long):
            self.skipTest("this volume does not generate 8.3 short names")

    def test_same_path_matches_short_and_long_form(self):
        self.assertTrue(install.same_path(self.short, self.long))
        self.assertTrue(install.same_path(self.long, self.short))

    def test_same_path_matches_a_missing_child_through_the_short_form(self):
        self.assertTrue(install.same_path(os.path.join(self.short, "not", "there"),
                                          os.path.join(self.long, "not", "there")))

    def test_under_matches_short_and_long_form(self):
        self.assertTrue(install.under(os.path.join(self.short, "a.txt"), self.long))
        self.assertTrue(install.under(os.path.join(self.long, "a.txt"), self.short))

    def test_different_folders_stay_different(self):
        other = tempfile.mkdtemp(prefix="along-other-folder-name-")
        self.addCleanup(shutil.rmtree, other, ignore_errors=True)
        self.assertFalse(install.same_path(self.short, other))
        self.assertFalse(install.under(os.path.join(other, "a.txt"), self.short))


class TestMcpRegistrationContract(InstallerCase):

    def test_only_the_verified_target_is_written(self):
        home = self.make_home()
        homes = self.homes_for(home)
        report = {entry["provider"]: entry
                  for entry in install.configure_mcp(install.PROVIDERS, homes)}
        for verified_provider in ("claude", "cursor"):
            self.assertEqual(report[verified_provider]["status"], "registered")
        for provider in ("codex", "opencode", "antigravity", "dsh", "pi"):
            self.assertEqual(report[provider]["status"], "skipped",
                             "an unverified provider must be reported, not written")
            self.assertFalse(os.path.exists(report[provider]["path"]),
                             "nothing may be created at an unverified path")

        pi_opt_in = install.configure_mcp(["pi"], homes, include_unverified=True)
        self.assertEqual(pi_opt_in[0]["status"], "skipped")
        self.assertFalse(os.path.exists(pi_opt_in[0]["path"]))

        for mcp_path in (os.path.join(home, ".claude.json"),
                         os.path.join(homes.cursor, "mcp.json")):
            with io.open(mcp_path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
            self.assertEqual(data["mcpServers"][install.MCP_SERVER_NAME],
                             install.MCP_SERVER_ENTRY)
        self.assertEqual(install.MCP_SERVER_ENTRY["args"], [install.MCP_SERVER_PACKAGE])
        self.assertIn("==", install.MCP_SERVER_PACKAGE)

    def test_an_existing_configuration_is_preserved_and_not_duplicated(self):
        home = self.make_home()
        homes = self.homes_for(home)
        path = os.path.join(home, ".claude.json")
        with io.open(path, "w", encoding="utf-8") as handle:
            json.dump({"numStartups": 7, "mcpServers": {"other": {"command": "x"}}},
                      handle)

        install.configure_mcp(["claude"], homes)
        with io.open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        self.assertEqual(data["numStartups"], 7, "unrelated settings must survive")
        self.assertIn("other", data["mcpServers"])

        again = install.configure_mcp(["claude"], homes)
        self.assertEqual(again[0]["status"], "present")

    def test_cursor_mcp_preserves_existing_and_is_idempotent(self):
        home = self.make_home()
        homes = self.homes_for(home)
        path = os.path.join(homes.cursor, "mcp.json")
        os.makedirs(homes.cursor, exist_ok=True)
        with io.open(path, "w", encoding="utf-8") as handle:
            json.dump({"customTopKey": True, "mcpServers": {"existing-mcp": {"command": "node"}}},
                      handle)

        first = install.configure_mcp(["cursor"], homes)
        self.assertEqual(first[0]["status"], "registered")
        with io.open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        self.assertIs(data["customTopKey"], True)
        self.assertIn("existing-mcp", data["mcpServers"])
        self.assertEqual(data["mcpServers"][install.MCP_SERVER_NAME], install.MCP_SERVER_ENTRY)

        second = install.configure_mcp(["cursor"], homes)
        self.assertEqual(second[0]["status"], "present")

    def test_an_unparseable_configuration_is_left_alone(self):
        """The previous installer restarted from `{}` and overwrote the whole file."""
        home = self.make_home()
        homes = self.homes_for(home)
        path = os.path.join(home, ".claude.json")
        damaged = '{"mcpServers": {"other": {"command": "x"'
        with io.open(path, "w", encoding="utf-8") as handle:
            handle.write(damaged)

        report = install.configure_mcp(["claude"], homes)
        self.assertEqual(report[0]["status"], "failed")
        with io.open(path, "r", encoding="utf-8") as handle:
            self.assertEqual(handle.read(), damaged)

    def test_cursor_unparseable_mcp_json_is_left_alone(self):
        home = self.make_home()
        homes = self.homes_for(home)
        os.makedirs(homes.cursor, exist_ok=True)
        path = os.path.join(homes.cursor, "mcp.json")
        damaged = '{"mcpServers": {"other": '
        with io.open(path, "w", encoding="utf-8") as handle:
            handle.write(damaged)

        report = install.configure_mcp(["cursor"], homes)
        self.assertEqual(report[0]["status"], "failed")
        with io.open(path, "r", encoding="utf-8") as handle:
            self.assertEqual(handle.read(), damaged)

    def test_cursor_mcp_webdev_and_clean_via_cli(self):
        home = self.make_home()
        homes = self.homes_for(home)
        os.makedirs(homes.cursor, exist_ok=True)
        path = os.path.join(homes.cursor, "mcp.json")
        with io.open(path, "w", encoding="utf-8") as handle:
            json.dump({"mcpServers": {"user-tool": {"command": "echo"}}}, handle)

        configure_script = os.path.join(self.checkout, "scripts", "configure_mcp.py")
        reg = proc.run_capture([
            sys.executable, configure_script,
            "--provider", "cursor",
            "--server", "along-webdev",
            "--cursor-home", homes.cursor,
            "--json",
        ], cwd=self.checkout)
        self.assertTrue(reg.ok, reg.stderr)
        reg_json = json.loads(reg.stdout)
        self.assertEqual(reg_json["targets"][0]["status"], "registered")

        with io.open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        self.assertEqual(data["mcpServers"]["along-webdev"], install.WEBDEV_MCP_SERVER_ENTRY)
        self.assertEqual(data["mcpServers"]["user-tool"], {"command": "echo"})

        clean = proc.run_capture([
            sys.executable, configure_script,
            "--provider", "cursor",
            "--server", "along-webdev",
            "--cursor-home", homes.cursor,
            "--clean",
            "--json",
        ], cwd=self.checkout)
        self.assertTrue(clean.ok, clean.stderr)
        clean_json = json.loads(clean.stdout)
        self.assertEqual(clean_json["targets"][0]["status"], "cleaned")

        with io.open(path, "r", encoding="utf-8") as handle:
            after = json.load(handle)
        self.assertNotIn("along-webdev", after["mcpServers"])
        self.assertEqual(after["mcpServers"]["user-tool"], {"command": "echo"})

    def test_an_unverified_target_can_be_opted_into_and_is_idempotent(self):
        home = self.make_home()
        homes = self.homes_for(home)
        os.makedirs(homes.codex, exist_ok=True)
        config = os.path.join(homes.codex, "config.toml")
        with io.open(config, "w", encoding="utf-8") as handle:
            handle.write("model = \"o3\"\n")

        first = install.configure_mcp(["codex"], homes, include_unverified=True)
        self.assertEqual(first[0]["status"], "registered")
        with io.open(config, "r", encoding="utf-8") as handle:
            body = handle.read()
        self.assertIn("model = \"o3\"", body, "the existing configuration must survive")
        self.assertIn(f"[mcp_servers.{install.MCP_SERVER_NAME}]", body)
        self.assertIn(install.MCP_SERVER_PACKAGE, body)

        second = install.configure_mcp(["codex"], homes, include_unverified=True)
        self.assertEqual(second[0]["status"], "present")
        with io.open(config, "r", encoding="utf-8") as handle:
            self.assertEqual(handle.read(), body, "a second run must change nothing")

    def test_unregister_mcp_removes_configuration(self):
        home = self.make_home()
        homes = self.homes_for(home)
        install.configure_mcp(["claude"], homes)
        path = os.path.join(home, ".claude.json")
        with io.open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        self.assertIn(install.MCP_SERVER_NAME, data["mcpServers"])

        report = install.configure_mcp(["claude"], homes, clean=True)
        self.assertEqual(report[0]["status"], "cleaned")
        with io.open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        self.assertNotIn(install.MCP_SERVER_NAME, data["mcpServers"])

        again = install.configure_mcp(["claude"], homes, clean=True)
        self.assertEqual(again[0]["status"], "absent")


class TestInstallerScriptsMatchThePlan(InstallerCase):
    """The end-to-end guarantee: run the real installers, compare disk to the plan."""

    def assert_matches_plan(self, home, providers, label, user_files=()):
        homes = self.homes_for(home)
        plan = install.planned_files(self.checkout, homes, providers)
        expected = {install.path_key(path) for path in plan}
        # A file the user wrote sits inside an owned root and is deliberately absent
        # from the plan: the install neither creates it nor is allowed to remove it.
        theirs = {install.path_key(path) for path in user_files}
        actual = self.installed_under(install.owned_roots(homes, providers)) - theirs
        self.assertEqual(
            sorted(expected - actual), [],
            f"{label} did not install everything the layout describes")
        self.assertEqual(
            sorted(actual - expected), [],
            f"{label} installed files the layout does not describe")
        manifest = self.read_manifest(home)
        self.assertEqual(set(manifest["files"]), expected,
                         f"{label} recorded a manifest that does not match the install")
        return expected

    def test_bash_installer_matches_the_plan_and_spares_user_files(self):
        home = self.make_home()
        user_file = self.plant_user_rule(home)
        self.run_sh(["--target=all"] + self.home_arguments(home, "sh"))
        expected = self.assert_matches_plan(home, install.PROVIDERS, "install.sh",
                                           user_files=[user_file])
        self.assertTrue(os.path.isfile(user_file),
                        "install.sh deleted a rule file the user wrote")

        self.run_sh(["--uninstall"] + self.home_arguments(home, "sh"))
        self.assertTrue(os.path.isfile(user_file), "--uninstall removed a user file")
        still_there = [path for path in expected if os.path.lexists(path)]
        self.assertEqual(still_there, [], "--uninstall left installed files behind")

    def test_powershell_installer_matches_the_same_plan(self):
        home = self.make_home()
        user_file = self.plant_user_rule(home)
        self.run_ps1(["-Target", "all"] + self.home_arguments(home, "ps1"))
        expected = self.assert_matches_plan(home, install.PROVIDERS, "install.ps1",
                                            user_files=[user_file])
        self.assertTrue(os.path.isfile(user_file),
                        "install.ps1 deleted a rule file the user wrote; it used to "
                        "start with Remove-Item -Recurse -Force on this directory")

        self.run_ps1(["-Uninstall"] + self.home_arguments(home, "ps1"))
        self.assertTrue(os.path.isfile(user_file), "-Uninstall removed a user file")
        still_there = [path for path in expected if os.path.lexists(path)]
        self.assertEqual(still_there, [], "-Uninstall left installed files behind")

    def test_bash_cursor_target_matches_plan_and_keeps_hooks_opt_in(self):
        home = self.make_home()
        homes = self.homes_for(home)
        self.run_sh(["--target=cursor", "--register-mcp"] + self.home_arguments(home, "sh"))
        expected = self.assert_matches_plan(home, ["cursor"], "install.sh --target=cursor")
        self.assertFalse(os.path.exists(os.path.join(homes.cursor, "hooks.json")),
                         "global Cursor hooks must remain opt-in")
        with io.open(os.path.join(homes.cursor, "mcp.json"), "r", encoding="utf-8") as handle:
            mcp_data = json.load(handle)
        self.assertEqual(mcp_data["mcpServers"][install.MCP_SERVER_NAME], install.MCP_SERVER_ENTRY)
        with io.open(os.path.join(homes.cursor, "cli-config.json"), "r", encoding="utf-8") as handle:
            cli_data = json.load(handle)
        self.assertIs(cli_data["attribution"]["attributeCommitsToAgent"], False)

        self.run_sh(["--uninstall"] + self.home_arguments(home, "sh"))
        still_there = [path for path in expected if os.path.lexists(path)]
        self.assertEqual(still_there, [])

    def test_powershell_cursor_target_matches_plan_and_keeps_hooks_opt_in(self):
        home = self.make_home()
        homes = self.homes_for(home)
        self.run_ps1(["-Target", "cursor", "-RegisterMcp"] + self.home_arguments(home, "ps1"))
        expected = self.assert_matches_plan(home, ["cursor"], "install.ps1 -Target cursor")
        self.assertFalse(os.path.exists(os.path.join(homes.cursor, "hooks.json")),
                         "global Cursor hooks must remain opt-in")
        with io.open(os.path.join(homes.cursor, "mcp.json"), "r", encoding="utf-8") as handle:
            mcp_data = json.load(handle)
        self.assertEqual(mcp_data["mcpServers"][install.MCP_SERVER_NAME], install.MCP_SERVER_ENTRY)
        with io.open(os.path.join(homes.cursor, "cli-config.json"), "r", encoding="utf-8") as handle:
            cli_data = json.load(handle)
        self.assertIs(cli_data["attribution"]["attributeCommitsToAgent"], False)

        self.run_ps1(["-Uninstall"] + self.home_arguments(home, "ps1"))
        still_there = [path for path in expected if os.path.lexists(path)]
        self.assertEqual(still_there, [])

    def test_bash_pi_target_matches_plan_and_uninstalls(self):
        home = self.make_home()
        homes = self.homes_for(home)
        custom_pi = os.path.join(home, "custom pi agent")
        custom_homes = install.Homes.defaults(
            home,
            along=homes.along,
            claude=homes.claude,
            codex=homes.codex,
            opencode=homes.opencode,
            antigravity=homes.antigravity,
            dsh=homes.dsh,
            cursor=homes.cursor,
            pi=custom_pi,
        )
        args = [a for a in self.home_arguments(home, "sh") if not a.startswith("--pi-home=")]
        self.run_sh(["--target", "pi", "--pi-home", custom_pi] + args)
        plan = install.planned_files(self.checkout, custom_homes, ["pi"])
        expected = {install.path_key(path) for path in plan}
        actual = self.installed_under(install.owned_roots(custom_homes, ["pi"]))
        self.assertEqual(sorted(expected - actual), [])
        self.assertEqual(sorted(actual - expected), [])
        manifest = self.read_manifest(home)
        self.assertEqual(set(manifest["files"]), expected)
        self.assertEqual(manifest["providers"], ["pi"])

        self.run_sh(["--uninstall", "--pi-home", custom_pi] + args)
        still_there = [path for path in expected if os.path.lexists(path)]
        self.assertEqual(still_there, [])

    def test_powershell_pi_target_matches_plan_and_uninstalls(self):
        home = self.make_home()
        self.run_ps1(["-Target", "pi"] + self.home_arguments(home, "ps1"))
        expected = self.assert_matches_plan(home, ["pi"], "install.ps1 -Target pi")
        manifest = self.read_manifest(home)
        self.assertEqual(manifest["providers"], ["pi"])

        self.run_ps1(["-Uninstall"] + self.home_arguments(home, "ps1"))
        still_there = [path for path in expected if os.path.lexists(path)]
        self.assertEqual(still_there, [])

    def test_a_linked_install_records_links_and_uninstalls_without_touching_the_source(self):
        """REQ-5: the junction fallback, on a path with a space, and a safe uninstall."""
        home = self.make_home()
        arguments = self.home_arguments(home, "sh")
        if sys.platform == "win32":
            self.run_ps1(["-Target", "claude", "-Symlink"]
                         + self.home_arguments(home, "ps1"))
        else:
            self.run_sh(["--target=claude", "--symlink"] + arguments)

        homes = self.homes_for(home)
        linked = os.path.join(homes.claude, "skills", "along-init")
        self.assertTrue(install.is_link(linked),
                        "the skill folder should be a link, not a copy")
        manifest = self.read_manifest(home)
        self.assertEqual(manifest["files"][install.path_key(linked)], "symlink",
                         "a link must be recorded as one, or uninstall follows it")

        before = sum(len(files) for _, _, files
                     in os.walk(os.path.join(self.checkout, "skills")))
        if sys.platform == "win32":
            self.run_ps1(["-Uninstall"] + self.home_arguments(home, "ps1"))
        else:
            self.run_sh(["--uninstall"] + arguments)
        after = sum(len(files) for _, _, files
                    in os.walk(os.path.join(self.checkout, "skills")))
        self.assertEqual(before, after,
                         "uninstalling a linked install deleted the source checkout")
        self.assertFalse(os.path.lexists(linked))


class TestInstallerSelfBootstrap(InstallerCase):
    """Standalone / remote bootstrap execution when skills/ is not in the script root."""

    def test_powershell_standalone_bootstrap_installs_matching_plan(self):
        if sys.platform != "win32":
            self.skipTest("powershell installer is only exercised on Windows")
        home = self.make_home()
        homes = self.homes_for(home)
        standalone_dir = tempfile.mkdtemp(prefix="along-standalone-")
        self.addCleanup(shutil.rmtree, standalone_dir, ignore_errors=True)

        script_copy = os.path.join(standalone_dir, "install.ps1")
        shutil.copy2(os.path.join(REPO_ROOT, "install.ps1"), script_copy)

        command = [
            self.powershell(), "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", script_copy,
            "-Target", "claude",
            "-CacheDir", self.checkout,
        ] + self.home_arguments(home, "ps1")

        result = proc.run_capture(command, cwd=standalone_dir, timeout=600)
        self.assertTrue(result.ok, f"standalone install.ps1 failed: {result.stderr}\n{result.stdout}")
        self.assertIn("standalone/remote installer detected", result.stdout)

        plan = install.planned_files(self.checkout, homes, ["claude"])
        expected = {install.path_key(path) for path in plan}
        actual = self.installed_under(install.owned_roots(homes, ["claude"]))
        self.assertEqual(sorted(expected - actual), [])

    def test_bash_standalone_bootstrap_installs_matching_plan(self):
        bash_bin = self.bash()
        home = self.make_home()
        homes = self.homes_for(home)
        standalone_dir = tempfile.mkdtemp(prefix="along-standalone-")
        self.addCleanup(shutil.rmtree, standalone_dir, ignore_errors=True)

        script_copy = os.path.join(standalone_dir, "install.sh")
        shutil.copy2(os.path.join(REPO_ROOT, "install.sh"), script_copy)

        command = [
            bash_bin, script_copy,
            "--target=claude",
            f"--cache-dir={self.checkout}",
        ] + self.home_arguments(home, "sh")

        result = proc.run_capture(command, cwd=standalone_dir, timeout=600)
        self.assertTrue(result.ok, f"standalone install.sh failed: {result.stderr}\n{result.stdout}")
        self.assertIn("standalone/remote installer detected", result.stdout)

        plan = install.planned_files(self.checkout, homes, ["claude"])
        expected = {install.path_key(path) for path in plan}
        actual = self.installed_under(install.owned_roots(homes, ["claude"]))
        self.assertEqual(sorted(expected - actual), [])


class TestInstallerSourceHygiene(unittest.TestCase):
    """Two rules the installers themselves have to obey, checked in their source."""

    def sources(self):
        """Both installers as executable lines: comments are documentation, not code.

        The comments deliberately quote the patterns being banned, to say what the
        code used to do and why it no longer does it. A gate that reads them as
        violations would force the explanation out of the file.
        """
        found = {}
        for name in ("install.ps1", "install.sh"):
            with io.open(os.path.join(REPO_ROOT, name), "r", encoding="utf-8") as handle:
                lines = [line for line in handle.read().splitlines()
                         if not line.lstrip().startswith("#")]
            found[name] = lines
        return found

    def test_no_installer_runs_an_inline_python_program(self):
        """AGENTS.md forbids it, and both installers used to carry a 24-line one."""
        offenders = []
        for name, lines in self.sources().items():
            for number, line in enumerate(lines, start=1):
                if re.search(r"python3?(?:\.exe)?[\"']?\s+-c\b", line):
                    offenders.append(f"{name} (line {number} of the code): {line.strip()}")
        self.assertEqual(offenders, [],
                         "an installer passes a program to `python -c`; put it in "
                         "scripts/ and call it with arguments instead:\n"
                         + "\n".join(offenders))

    def test_no_installer_deletes_a_rules_directory(self):
        patterns = (r"Remove-Item[^\n]*\$dst", r"rm\s+-rf[^\n]*rules")
        offenders = []
        for name, lines in self.sources().items():
            for pattern in patterns:
                for match in re.finditer(pattern, "\n".join(lines)):
                    offenders.append(f"{name}: {match.group(0).strip()}")
        self.assertEqual(offenders, [],
                         "an installer deletes a destination directory it does not own; "
                         "superseded files are pruned by name from the install manifest")


if __name__ == "__main__":
    unittest.main()
