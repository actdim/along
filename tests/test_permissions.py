#!/usr/bin/env python3
"""
tests/test_permissions.py - Auto-mode permission rule table, CLI, snippet parity,
and no-chaining regression guard [feat--along-command-permission-allowlist].
"""

from __future__ import annotations

import glob
import json
import os
import re
import shutil
import sys
import unittest

if not os.environ.get("ALONG_TEST_RUNNER"):
    raise SystemExit(
        "[Error] Tests must not be run directly or via standard test commands (unittest/pytest).\n"
        "To run tests with automatically resolved dependencies, use the official project entry point:\n"
        "    python .along/scripts/test.py"
    )

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

import hermetic
from alongkit import permissions, proc
from test_subcommand_help import _snapshot

REPO_ROOT = os.path.dirname(TESTS_DIR)
ALONG_EXEC = os.path.join(REPO_ROOT, "scripts", "along_exec.py")
SNIPPET_PATH = os.path.join(REPO_ROOT, "config", "claude-permissions.along.json")

STATE_CMD = (
    r"along\s+(?:issue\s+(?:create|update|done|delete|rename|supersede|sync)"
    r"|plan\s+(?:draft|approve|revise|rework)"
    r"|start|wrap|history\s+append"
    r"|session\s+(?:create|wrap)"
    r"|decision\s+(?:create|sync)"
    r"|milestone\s+(?:create|sync)"
    r"|commit)\b"
)
CHAIN_RE = re.compile(STATE_CMD + r"[^\n`]*?(?:&&|\|\||;)\s*along\s+")


class TestPermissionsRules(unittest.TestCase):

    def test_issue_create_is_allowed_repro_2026_12_16(self):
        result = permissions.classify(
            ["issue", "create", "feat", "history-typed-entries", "--title", "X"]
        )
        self.assertEqual(result.tier, "allow")
        self.assertEqual(result.patterns, ("along issue", "along issue *"))

    def test_start_plan_approve_issue_delete_ask(self):
        for words in (["start", "x"], ["plan", "approve", "x"], ["issue", "delete", "x"]):
            with self.subTest(words=words):
                self.assertEqual(permissions.classify(words).tier, "ask")

    def test_plan_draft_status_revise_allow(self):
        for sub in ("draft", "status", "revise"):
            with self.subTest(sub=sub):
                self.assertEqual(permissions.classify(["plan", sub, "x"]).tier, "allow")
        self.assertEqual(permissions.classify(["plan", "rework", "x"]).tier, "none")

    def test_commit_push_asks_plain_commit_allows(self):
        for words in (
            ["commit", "msg", "--push"],
            ["commit", "-p", "msg"],
            ["commit", "--push=origin"],
        ):
            with self.subTest(words=words):
                result = permissions.classify(words)
                self.assertEqual(result.tier, "ask")
                self.assertEqual(result.patterns, permissions.PUSH_ASK_PATTERNS)
        self.assertEqual(permissions.classify(["commit", "msg"]).tier, "allow")

    def test_leading_along_word_is_ignored(self):
        self.assertEqual(permissions.classify(["along", "wrap", "x"]).tier, "allow")

    def test_unlisted_and_empty_are_none(self):
        for words in (["config", "set", "--runtime", "x"], ["env", "up"], []):
            with self.subTest(words=words):
                result = permissions.classify(words)
                self.assertEqual(result.tier, "none")
                self.assertEqual(result.patterns, ())

    def test_render_never_emits_global_wildcard(self):
        parsed = json.loads(permissions.render_claude_settings())
        perms = parsed["permissions"]
        for bucket in ("allow", "ask"):
            for entry in perms[bucket]:
                self.assertNotEqual(entry, "Bash(along *)")
                self.assertNotEqual(entry, "Bash(along)")
                self.assertTrue(entry.startswith("Bash(along "), f"unexpected entry: {entry!r}")

    def test_ask_contains_every_ask_rule_and_push(self):
        parsed = json.loads(permissions.render_claude_settings())
        allow = set(parsed["permissions"]["allow"])
        ask = set(parsed["permissions"]["ask"])
        for rule in permissions.RULES:
            if rule.tier == "ask":
                for pattern in permissions.rule_patterns(rule):
                    self.assertIn(f"Bash({pattern})", ask)
        for pattern in permissions.PUSH_ASK_PATTERNS:
            self.assertIn(f"Bash({pattern})", ask)
        self.assertFalse(allow & ask, f"overlapping allow/ask entries: {allow & ask}")

    def test_render_powershell_tool_and_rejects_other(self):
        parsed = json.loads(permissions.render_claude_settings("PowerShell"))
        for bucket in ("allow", "ask"):
            for entry in parsed["permissions"][bucket]:
                self.assertTrue(
                    entry.startswith("PowerShell(along "), f"unexpected entry: {entry!r}"
                )
        with self.assertRaises(ValueError):
            permissions.render_claude_settings("Shell")

    def test_snippet_file_matches_render(self):
        expected = permissions.render_claude_settings()
        with open(SNIPPET_PATH, "r", encoding="utf-8", newline="") as fh:
            raw = fh.read()
        self.assertEqual(json.loads(raw), json.loads(expected))
        self.assertEqual(raw.replace("\r\n", "\n"), expected.replace("\r\n", "\n"))


class TestPermissionsCLI(unittest.TestCase):

    def setUp(self):
        self.tmp = hermetic.make_repo_fixture(prefix="along-permissions-test-")
        self.env = hermetic.isolated_home_env()
        self.env.pop("ALONG_SESSION_ID", None)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run(self, *args: str) -> proc.Result:
        return proc.run_capture(
            [sys.executable, ALONG_EXEC, *args],
            cwd=self.tmp,
            env=self.env,
            timeout=60,
        )

    def test_cli_list_claude_settings_and_writes_nothing(self):
        before = _snapshot(self.tmp)
        res = self._run("permissions", "list", "--format", "claude-settings")
        self.assertEqual(res.returncode, 0, f"stdout={res.stdout!r} stderr={res.stderr!r}")
        expected = permissions.render_claude_settings()
        self.assertEqual(json.loads(res.stdout), json.loads(expected))
        self.assertEqual(res.stdout.replace("\r\n", "\n"), expected.replace("\r\n", "\n"))
        self.assertEqual(_snapshot(self.tmp), before, "permissions list must not write files")

    def test_cli_rule_reports_tier(self):
        res_allow = self._run("permissions", "rule", "--", "issue", "create", "feat", "x")
        self.assertEqual(res_allow.returncode, 0, res_allow.stderr)
        self.assertTrue(
            res_allow.stdout.startswith("allow: Bash(along issue), Bash(along issue *)"),
            f"unexpected stdout: {res_allow.stdout!r}",
        )

        res_json = self._run("permissions", "rule", "--json", "--", "start", "x")
        self.assertEqual(res_json.returncode, 0, res_json.stderr)
        payload = json.loads(res_json.stdout)
        self.assertEqual(payload["tier"], "ask")

        res_empty = self._run("permissions", "rule")
        self.assertEqual(res_empty.returncode, 2, f"stdout={res_empty.stdout!r} stderr={res_empty.stderr!r}")


class TestNoStateCommandChaining(unittest.TestCase):

    def test_skills_and_protocol_never_chain_state_commands(self):
        paths = sorted(glob.glob(os.path.join(REPO_ROOT, "skills", "*", "SKILL.md")))
        paths.extend(
            [
                os.path.join(REPO_ROOT, "skills", "along-init", "protocol.md"),
                os.path.join(REPO_ROOT, "skills", "along-init", "protocol-reference.md"),
            ]
        )
        offenders = []
        for path in paths:
            rel = os.path.relpath(path, REPO_ROOT)
            with open(path, "r", encoding="utf-8") as fh:
                for lineno, line in enumerate(fh, start=1):
                    if CHAIN_RE.search(line):
                        offenders.append(f"{rel}:{lineno}: {line.strip()}")
        self.assertEqual(offenders, [], "Chained state commands found:\n" + "\n".join(offenders))
