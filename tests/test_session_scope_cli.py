#!/usr/bin/env python3
"""
tests/test_session_scope_cli.py - CLI tests for `along session scope`.
[feat--multi-subproject-scope]
"""

from __future__ import annotations

import contextlib
import io
import os
import sys
import unittest
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from alongkit import bootstrap
bootstrap.ensure_deps()

from alongkit import entities, session, textio
from alongkit.commands.session import handle_session_command

import hermetic


def _ssc_put_issue(ctx: str, key: str, status: str = "open") -> str:
    itype, slug = key.split("--", 1)
    path = os.path.join(ctx, ".along", "ISSUES", f"{key}.md")
    textio.write_text(
        path,
        f"---\nslug: {slug}\ntype: {itype}\nstatus: {status}\n---\n\n# {slug}\n",
        newline="\n",
    )
    return path


class TestSessionScopeCli(unittest.TestCase):
    def setUp(self):
        self.home = hermetic.along_home(self)
        self.root = hermetic.temp_dir(self, "scope-cli")
        self.web = os.path.join(self.root, "webapp")
        self.plain = os.path.join(self.root, "plaindir")
        os.makedirs(os.path.join(self.root, ".git"))
        for ctx in (self.root, self.web):
            os.makedirs(os.path.join(ctx, ".along", "ISSUES", "done"))
            os.makedirs(os.path.join(ctx, ".along", ".session"))
        os.makedirs(os.path.join(self.web, "docs"))
        os.makedirs(self.plain)
        _ssc_put_issue(self.root, "feat--root-task", status="in-progress")
        _ssc_put_issue(self.web, "feat--tpl", status="open")
        _ssc_put_issue(self.web, "feat--closed", status="done")

        self.env = mock.patch.dict(
            os.environ,
            {"ALONG_SESSION_ID": "test-key", "ALONG_HOME": self.home},
            clear=True,
        )
        self.env.start()
        self.addCleanup(self.env.stop)

        self.key = session.current_session_key()
        session.init_session(self.root, "root-task", execution_mode="direct", total_steps=1)
        session.bind_session(self.root, "root-task", key=self.key, approved=True)

    def _run_scope(self, args):
        out = io.StringIO()
        err = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = handle_session_command(self.root, ["scope"] + list(args))
        return code, out.getvalue(), err.getvalue()

    def test_scope_round_trip(self):
        code, _out, err = self._run_scope(["add", "webapp:feat--tpl"])
        self.assertEqual(code, 0, err)
        self.assertEqual(
            session.load_session_scope(self.root, self.key),
            session.SessionScope(issues=("webapp:feat--tpl",), paths=()),
        )

        code, _out, err = self._run_scope(["add", "webapp/docs"])
        self.assertEqual(code, 0, err)
        self.assertEqual(
            session.load_session_scope(self.root, self.key),
            session.SessionScope(issues=("webapp:feat--tpl",), paths=("webapp/docs",)),
        )

        code, out, err = self._run_scope(["show"])
        self.assertEqual(code, 0, err)
        self.assertIn("bound: .:root-task", out)
        self.assertIn("issue webapp:feat--tpl in-progress", out)
        self.assertIn("path webapp/docs exists", out)

        code, _out, err = self._run_scope(["remove", "webapp/docs"])
        self.assertEqual(code, 0, err)
        self.assertEqual(
            session.load_session_scope(self.root, self.key),
            session.SessionScope(issues=("webapp:feat--tpl",), paths=()),
        )

        code, _out, err = self._run_scope(["clear"])
        self.assertEqual(code, 0, err)
        self.assertEqual(
            session.load_session_scope(self.root, self.key),
            session.SessionScope(),
        )

    def test_add_marks_issue_in_progress_without_rebinding(self):
        code, _out, err = self._run_scope(["add", "webapp:feat--tpl"])
        self.assertEqual(code, 0, err)
        iss = entities.find_issue_by_slug(self.web, "feat--tpl")
        self.assertIsNotNone(iss)
        self.assertEqual(iss["status"], "in-progress")
        binding = session.load_binding(self.root, self.key)
        self.assertEqual(binding.get("slug"), "root-task")
        self.assertEqual(binding.get("context"), ".")
        trace_path = os.path.join(self.root, ".along", ".session", "root-task", session.TRACE_FILENAME)
        self.assertTrue(os.path.isfile(trace_path))
        self.assertIn("session scope add webapp:feat--tpl", textio.read_text(trace_path))

    def test_bad_ref_exits_2(self):
        for entry in ("webapp:feat--missing", "plaindir:feat--tpl", "webapp:feat--closed", "../outside"):
            with self.subTest(entry=entry):
                code, _out, err = self._run_scope(["add", entry])
                self.assertEqual(code, 2)
                self.assertTrue(err.startswith("[Error]"), err)

    def test_missing_session_id_exits_2(self):
        with mock.patch.dict(os.environ, {"ALONG_HOME": self.home}, clear=True):
            code, _out, err = self._run_scope(["show"])
        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("[Error]"), err)


if __name__ == "__main__":
    unittest.main()
