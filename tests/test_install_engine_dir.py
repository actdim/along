#!/usr/bin/env python3
"""
tests/test_install_engine_dir.py - Hermetic tests for ALONG_ENGINE_DIR separation.

Verifies [bug--linux-container-acp-hook-gaps] Step 2a:
- Without ALONG_ENGINE_DIR, engine paths stay under ALONG_HOME (host behavior unchanged).
- With ALONG_ENGINE_DIR set, bin/, rules/, and install-manifest.json move to ALONG_ENGINE_DIR.
- resolve_installed_hook_script() prefers <ALONG_ENGINE_DIR>/bin/along_hook.py.
- get_global_rules_dir() prefers <ALONG_ENGINE_DIR>/rules.
- Workspace containment denies writes under <ALONG_ENGINE_DIR>/bin.
"""

from __future__ import annotations

import os
import shutil
import sys
import unittest
from unittest import mock

if not os.environ.get("ALONG_TEST_RUNNER"):
    raise SystemExit(
        "[Error] Tests must not be run directly or via standard test commands (unittest/pytest).\n"
        "To run tests with automatically resolved dependencies, use the official project entry point:\n"
        "    python .along/scripts/test.py"
    )

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
for _path in (SCRIPTS_DIR, TESTS_DIR):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import hermetic
from alongkit import install, rules, textio
from alongkit.hooks import config as hook_config
from alongkit.hooks import containment


class TestInstallEngineDir(unittest.TestCase):
    """Verify ALONG_ENGINE_DIR separates immutable engine files from ALONG_HOME state."""

    def setUp(self) -> None:
        self.base = hermetic.temp_dir(self, "engine-dir")
        self.home = os.path.join(self.base, "home")
        self.along_home = os.path.join(self.home, ".along")
        self.engine_dir = os.path.join(self.base, "opt")
        os.makedirs(self.home, exist_ok=True)
        os.makedirs(self.along_home, exist_ok=True)

    def _base_env(self) -> dict[str, str]:
        env = hermetic.isolated_home_env()
        env["HOME"] = self.home
        env["USERPROFILE"] = self.home
        env["ALONG_HOME"] = self.along_home
        env.pop("ALONG_ENGINE_DIR", None)
        return env

    def test_engine_defaults_to_along_home(self) -> None:
        with mock.patch.dict(os.environ, self._base_env(), clear=True):
            homes = install.Homes.defaults(user_home=self.home)
            self.assertEqual(homes.engine, homes.along)
            self.assertEqual(homes.bin, os.path.join(homes.along, "bin"))

            custom_along = os.path.join(self.base, "custom-along")
            custom_homes = install.Homes.defaults(user_home=self.home, along=custom_along)
            self.assertEqual(custom_homes.engine, os.path.abspath(custom_along))
            self.assertEqual(custom_homes.bin, os.path.join(os.path.abspath(custom_along), "bin"))

    def test_engine_dir_env_moves_bin_rules_manifest(self) -> None:
        env = self._base_env()
        env["ALONG_ENGINE_DIR"] = self.engine_dir
        with mock.patch.dict(os.environ, env, clear=True):
            homes = install.Homes.defaults(user_home=self.home)
            self.assertEqual(homes.engine, os.path.abspath(self.engine_dir))
            self.assertEqual(homes.along, os.path.abspath(self.along_home))
            self.assertEqual(homes.bin, os.path.join(os.path.abspath(self.engine_dir), "bin"))

            plan = install.planned_files(REPO_ROOT, homes, providers=("claude",))
            expected_hook = os.path.join(homes.engine, "bin", "along_hook.py")
            self.assertIn(expected_hook, plan)
            self.assertTrue(
                any(install.under(dest, os.path.join(homes.engine, "rules")) for dest in plan),
                "Expected rules/ destinations under homes.engine",
            )
            self.assertFalse(
                any(install.under(dest, os.path.join(homes.along, "bin")) for dest in plan),
                "Did not expect bin/ destinations under homes.along",
            )
            self.assertFalse(
                any(install.under(dest, os.path.join(homes.along, "rules")) for dest in plan),
                "Did not expect rules/ destinations under homes.along",
            )

            roots = install.owned_roots(homes, ("claude",))
            self.assertIn(os.path.join(homes.engine, "bin"), roots)
            self.assertIn(os.path.join(homes.engine, "rules"), roots)
            self.assertNotIn(os.path.join(homes.along, "bin"), roots)
            self.assertNotIn(os.path.join(homes.along, "rules"), roots)

            # Materialize planned files into temp dirs and verify sync_manifest + uninstall
            for dest, src in plan.items():
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                shutil.copy2(src, dest)
            report = install.sync_manifest(REPO_ROOT, homes, ("claude",), "9.9.9")
            expected_manifest = os.path.join(homes.engine, install.MANIFEST_NAME)
            self.assertEqual(os.path.normcase(report["manifest"]), os.path.normcase(expected_manifest))
            self.assertTrue(os.path.isfile(expected_manifest))
            self.assertFalse(os.path.exists(os.path.join(homes.along, install.MANIFEST_NAME)))
            self.assertFalse(os.path.exists(os.path.join(homes.along, "bin")))
            self.assertFalse(os.path.exists(os.path.join(homes.along, "rules")))

            manifest_data = install.read_manifest(homes.engine)
            self.assertEqual(manifest_data["homes"]["engine"], install.path_key(homes.engine))
            uninstalled = install.uninstall(homes.engine)
            self.assertEqual(uninstalled["failed"], [])
            self.assertFalse(os.path.exists(expected_hook))

    def test_hook_script_resolves_from_engine_dir(self) -> None:
        engine_hook = os.path.join(self.engine_dir, "bin", "along_hook.py")
        os.makedirs(os.path.dirname(engine_hook), exist_ok=True)
        textio.write_text(engine_hook, "# fake hook\n")

        # Also create an older ALONG_HOME hook to prove ALONG_ENGINE_DIR wins
        home_hook = os.path.join(self.along_home, "bin", "along_hook.py")
        os.makedirs(os.path.dirname(home_hook), exist_ok=True)
        textio.write_text(home_hook, "# home hook\n")

        env = self._base_env()
        env["ALONG_ENGINE_DIR"] = self.engine_dir
        with mock.patch.dict(os.environ, env, clear=True):
            resolved = hook_config.resolve_installed_hook_script(is_global=True)
            self.assertIsNotNone(resolved)
            self.assertEqual(
                os.path.normcase(os.path.abspath(resolved)),
                os.path.normcase(os.path.abspath(engine_hook)),
            )

    def test_global_rules_dir_prefers_engine_dir(self) -> None:
        engine_rules = os.path.join(self.engine_dir, "rules")
        home_rules = os.path.join(self.along_home, "rules")
        os.makedirs(engine_rules, exist_ok=True)
        os.makedirs(home_rules, exist_ok=True)

        env = self._base_env()
        env["ALONG_ENGINE_DIR"] = self.engine_dir
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(
                os.path.normcase(os.path.abspath(rules.get_global_rules_dir())),
                os.path.normcase(os.path.abspath(engine_rules)),
            )

    def test_containment_denies_engine_bin(self) -> None:
        consumer = os.path.join(self.base, "consumer")
        os.makedirs(consumer, exist_ok=True)
        engine_bin_file = os.path.join(self.engine_dir, "bin", "along_hook.py")
        os.makedirs(os.path.dirname(engine_bin_file), exist_ok=True)
        textio.write_text(engine_bin_file, "# protected\n")

        env = self._base_env()
        env["ALONG_ENGINE_DIR"] = self.engine_dir
        policy = containment.build_policy(consumer, home=self.home, env=env)
        expected_denied = containment.canonical(os.path.join(self.engine_dir, "bin"))
        self.assertIn(expected_denied, policy.denied_roots)
        self.assertFalse(policy.can_write(containment.canonical(engine_bin_file)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
