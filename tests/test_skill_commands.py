#!/usr/bin/env python3
"""
tests/test_skill_commands.py - Every command a SKILL.md documents runs from an installed copy.

[debt--skill-docs-engine-path-fallbacks]: skill docs must not point at repo-relative engine
paths (`python scripts/along_*.py`), which do not exist in a consumer repository, and every
`along <subcommand>` they name must answer `--help` when run the way an install runs it:
a flat copy of the engines (plus `alongkit/` and `dashboard/`, as the installers lay them
out), invoked from a throwaway consumer repository with an isolated `ALONG_HOME`.
"""

from __future__ import annotations

import concurrent.futures
import glob
import os
import re
import shutil
import sys
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(TESTS_DIR)
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
for _path in (TESTS_DIR, SCRIPTS_DIR):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import hermetic
from alongkit import proc, textio

SKILL_FILES = sorted(glob.glob(os.path.join(REPO_ROOT, "skills", "*", "SKILL.md")))
CODE_RE = re.compile(r"```[^\n]*\n(.*?)```|`([^`\n]+)`", re.S)
#: `along <subcommand>`; a wildcard such as `along graph-*` is not a command.
COMMAND_RE = re.compile(r"(?<![\w/.-])along ([a-z][a-z0-9]*(?:-[a-z0-9]+)*)(?![\w*-])")
REPO_ENGINE_RE = re.compile(r"python3? (?:\./)?scripts/along_\w+\.py")

#: Subcommands whose `--help` is known to misbehave, each tracked by an open issue.
#: The test asserts they still misbehave, so a fix shows up as a failure to clean up here.
KNOWN_HELP_BUGS: dict = {}


def documented_commands() -> dict:
    """Map each `along <subcommand>` named in a SKILL.md code span or fence to its skills."""
    found: dict = {}
    for path in SKILL_FILES:
        skill = os.path.basename(os.path.dirname(path))
        for match in CODE_RE.finditer(textio.read_text(path)):
            chunk = match.group(1) or match.group(2) or ""
            for command in COMMAND_RE.finditer(chunk):
                found.setdefault(command.group(1), set()).add(skill)
    return found


class TestSkillDocsUseInstalledCommands(unittest.TestCase):
    def test_no_skill_names_a_repo_relative_engine(self):
        offenders = []
        for path in SKILL_FILES:
            for lineno, line in enumerate(textio.read_text(path).splitlines(), 1):
                if REPO_ENGINE_RE.search(line):
                    offenders.append(f"{os.path.relpath(path, REPO_ROOT)}:{lineno}")
        self.assertEqual(offenders, [], "use `along <cmd>` or `python ~/.along/bin/along_exec.py <cmd>`")

    def test_collector_finds_the_documented_commands(self):
        commands = documented_commands()
        self.assertGreaterEqual(len(commands), 20, sorted(commands))
        for expected in ("commit", "wrap", "kb-search", "test", "dash"):
            self.assertIn(expected, commands)
        self.assertNotIn("graph-", commands)


class TestDocumentedCommandsAnswerHelp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root =hermetic._mkdtemp_outside_repo(prefix=f"{hermetic.TEST_PREFIX}skill-cmds-")
        cls._root = root
        cls.bin_dir = os.path.join(root, "bin")
        os.makedirs(cls.bin_dir)
        for name in os.listdir(SCRIPTS_DIR):
            if name.endswith(".py"):
                shutil.copy2(os.path.join(SCRIPTS_DIR, name), os.path.join(cls.bin_dir, name))
        ignore = shutil.ignore_patterns("__pycache__", "node_modules")
        shutil.copytree(os.path.join(SCRIPTS_DIR, "alongkit"), os.path.join(cls.bin_dir, "alongkit"), ignore=ignore)
        shutil.copytree(os.path.join(REPO_ROOT, "dashboard"), os.path.join(cls.bin_dir, "dashboard"), ignore=ignore)

        cls.consumer = os.path.join(root, "consumer")
        os.makedirs(os.path.join(cls.consumer, ".along", "ISSUES"))
        textio.write_text(os.path.join(cls.consumer, "AGENTS.md"), "# AGENTS\n")
        home = os.path.join(root, "home")
        os.makedirs(home)
        env = hermetic.isolated_home_env()
        env["ALONG_HOME"] = home
        cls.env = env

        commands = sorted(documented_commands())
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            cls.results = dict(zip(commands, pool.map(cls._help, commands)))

    @classmethod
    def tearDownClass(cls):
        hermetic.rmtree(cls._root)

    @classmethod
    def _help(cls, command):
        return proc.run_capture(
            [sys.executable, os.path.join(cls.bin_dir, "along_exec.py"), command, "--help"],
            cwd=cls.consumer, env=cls.env, timeout=180,
        )

    def test_every_documented_command_prints_help(self):
        for command, res in sorted(self.results.items()):
            if command in KNOWN_HELP_BUGS:
                continue
            with self.subTest(command=command):
                output = res.stdout + res.stderr
                self.assertEqual(res.returncode, 0, f"along {command} --help:\n{output[-1500:]}")
                self.assertIn("usage", output.lower(), f"along {command} --help printed no usage:\n{output[-800:]}")

    def test_known_help_bugs_are_still_open(self):
        for command, issue in KNOWN_HELP_BUGS.items():
            with self.subTest(command=command, issue=issue):
                self.assertIn(command, self.results, f"{command} is no longer documented; drop it")
                output = (self.results[command].stdout + self.results[command].stderr).lower()
                self.assertNotIn("usage", output,
                                 f"`along {command} --help` works now: close {issue} and drop the entry")

    def test_kb_group_help_runs_no_search(self):
        # [bug--kb-help-runs-search]: `--help` in the sub position used to be dropped,
        # and an empty search ran instead.
        short = proc.run_capture(
            [sys.executable, os.path.join(self.bin_dir, "along_exec.py"), "kb", "-h"],
            cwd=self.consumer, env=self.env, timeout=180,
        )
        for flag, res in (("--help", self.results["kb"]), ("-h", short)):
            with self.subTest(flag=flag):
                output = res.stdout + res.stderr
                self.assertEqual(res.returncode, 0, output[-800:])
                self.assertIn("along kb search", output)
                self.assertNotIn("Knowledge Search", output)

    def test_help_leaves_the_consumer_repo_unchanged(self):
        self.assertEqual(sorted(os.listdir(self.consumer)), [".along", "AGENTS.md"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
