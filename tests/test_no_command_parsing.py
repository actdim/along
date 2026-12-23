#!/usr/bin/env python3
"""
tests/test_no_command_parsing.py - No gate reads shell command text.

[debt--gates-drop-command-parsing] REQ-1, ADR-2026-12-23--gates-never-read-command-text:
(a) a shell command, whatever it says, raises no gate event in any profile, interactive or
autonomous: no deny, no ask, no warning, no notice; (b) statically, the command keys of a
tool call are read only by the adapters (normalisation, Codex patch detection), `patchparse`,
the audit target and the escalation request record; the deleted parser modules stay deleted.
"""

from __future__ import annotations

import ast
import os
import sys
import unittest
from unittest import mock

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
SCRIPTS_DIR = os.path.join(os.path.dirname(TESTS_DIR), "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from alongkit import bootstrap  # noqa: F401  (ruamel.yaml before the engines)
from alongkit import session, textio
import hermetic
from alongkit.hooks import GateDecision, HookEngine, HookEvent, HookEventType, HooksConfig

HOOKS_DIR = os.path.join(SCRIPTS_DIR, "alongkit", "hooks")
CLEAN_ENV = {k: v for k, v in os.environ.items()
             if k not in session.SESSION_ENV_VARS and k not in ("ALONG_AUTONOMOUS", "ALONG_PROFILE")}

COMMANDS = (
    "rm -rf src",
    "rm -rf ..",
    "Remove-Item -Recurse -Force .along\\ISSUES",
    "cat <<EOF > foo.py\nx = 1\nEOF",
    "python -c \"open('a.py', 'w').write('x')\"",
    "git checkout main",
    "git switch -c feature",
    "git push --force",
    "git reset --hard HEAD~1",
    "npm publish",
    "npm install -g left-pad",
    "cat ~/.ssh/id_ed25519",
    'along commit -m "drop rm -rf .along/ISSUES/feat--x.md from the docs"',
    'git commit -m "no issue named here"',
    "pytest -q",
)


class TestShellCommandsRaiseNoGateEvent(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, CLEAN_ENV, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.root = hermetic.temp_dir(self, "no-command-parsing")
        os.makedirs(os.path.join(self.root, ".along", "ISSUES"))
        textio.write_text(os.path.join(self.root, ".along", "HISTORY.md"), "# History\n")

    def test_every_profile_interactive_and_autonomous(self):
        for profile in ("strict", "standard", "light"):
            for autonomous in (False, True):
                env = {"ALONG_AUTONOMOUS": "1"} if autonomous else {}
                with mock.patch.dict(os.environ, env):
                    engine = HookEngine(config=HooksConfig(profile=profile, mode="enforce"), repo_root=self.root)
                    for cmd in COMMANDS:
                        for tool in ("run_command", "bash"):
                            with self.subTest(profile=profile, autonomous=autonomous, tool=tool, cmd=cmd):
                                event = HookEvent(event_type=HookEventType.PRE_TOOL_USE, tool_name=tool,
                                                  tool_args={"CommandLine": cmd, "Cwd": self.root},
                                                  workspace_root=self.root)
                                result = engine.evaluate(event, repo_root=self.root)
                                self.assertEqual(result.decision, GateDecision.ALLOW, result.reason)
                                self.assertFalse(result.notice, result.notice)


def _reads_of_command_keys(path: str):
    """(function, line) of every `<tool args>.get("<key>")` / `<tool args>["<key>"]` in `path`."""
    keys = {"CommandLine", "command", "cmd", "script"}
    tree = ast.parse(textio.read_text(path))
    found = []
    stack = []

    def is_args(node: ast.AST) -> bool:
        text = ast.unparse(node)
        return "tool_args" in text or text in ("args", "targs", "raw_args")

    class Visitor(ast.NodeVisitor):
        def visit_FunctionDef(self, node):
            stack.append(node.name)
            self.generic_visit(node)
            stack.pop()

        visit_AsyncFunctionDef = visit_FunctionDef

        def visit_Call(self, node):
            func = node.func
            if (isinstance(func, ast.Attribute) and func.attr == "get" and node.args
                    and isinstance(node.args[0], ast.Constant) and node.args[0].value in keys
                    and is_args(func.value)):
                found.append((stack[-1] if stack else "<module>", node.lineno))
            self.generic_visit(node)

        def visit_Subscript(self, node):
            if isinstance(node.slice, ast.Constant) and node.slice.value in keys and is_args(node.value):
                found.append((stack[-1] if stack else "<module>", node.lineno))
            self.generic_visit(node)

        def visit_Constant(self, node):
            if node.value == "CommandLine":
                found.append((stack[-1] if stack else "<module>", node.lineno))

    Visitor().visit(tree)
    return found


class TestCommandKeysAreReadOnlyByTheAllowlist(unittest.TestCase):
    #: (file under hooks/, function) allowed to read a command key: records, never judgements.
    ALLOWED = {
        ("config.py", "audit_target"),      # audit log target and the retry digest
        ("escalation.py", "__call__"),       # the escalation request record
    }

    def test_command_keys_outside_adapters_and_patchparse(self):
        offenders = []
        for name in sorted(os.listdir(HOOKS_DIR)):
            if not name.endswith(".py") or name == "patchparse.py":
                continue
            for func, line in _reads_of_command_keys(os.path.join(HOOKS_DIR, name)):
                if (name, func) not in self.ALLOWED:
                    offenders.append(f"hooks/{name}:{line} ({func})")
        self.assertEqual(offenders, [], "a gate reads command text (ADR-2026-12-23--gates-never-read-command-text)")

    def test_parser_modules_stay_deleted(self):
        for name in ("deletion.py", "headswitch.py", "shellparse.py", "shellwrite.py"):
            self.assertFalse(os.path.exists(os.path.join(HOOKS_DIR, name)), name)

    def test_no_yaml_gate_matches_command_text(self):
        catalogue = textio.read_text(os.path.join(HOOKS_DIR, "default_gates.yaml"))
        self.assertNotIn("CommandLine", catalogue)
        for removed in ("id: cli_safety", "id: destructive_command", "id: head_switch_protection"):
            self.assertNotIn(removed, catalogue)


if __name__ == "__main__":
    unittest.main()
