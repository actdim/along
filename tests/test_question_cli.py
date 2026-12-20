#!/usr/bin/env python3
"""tests/test_question_cli.py - Unit tests for along question CLI handler."""

from __future__ import annotations

import contextlib
import io
import json
import os
import unittest
from unittest import mock

if not os.environ.get("ALONG_TEST_RUNNER"):
    raise SystemExit(
        "[Error] Tests must not be run directly or via standard test commands (unittest/pytest).\n"
        "To run tests with automatically resolved dependencies, use the official project entry point:\n"
        "    python .along/scripts/test.py"
    )

import hermetic
from alongkit import handoff, session
from alongkit.commands.question import handle_question_command


class TestQuestionCli(unittest.TestCase):
    """Verify along question list/show/answer/create behavior and exit codes."""

    def setUp(self) -> None:
        hermetic.along_home(self)
        self.repo = hermetic.make_repo_fixture(prefix="along-test-question-", test=self)
        self.slug = "fixture-sample-task"
        session.init_session(self.repo, self.slug, title="Fixture Sample Task")

    def _run_cli(self, args: list[str]) -> tuple[int, str, str]:
        out = io.StringIO()
        err = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = handle_question_command(self.repo, args)
        return code, out.getvalue(), err.getvalue()

    def test_create_then_list_shows_open_question(self) -> None:
        code, out, err = self._run_cli([
            "create", self.slug,
            "--question", "Which signing algorithm?",
            "--options", "RS256,HS256",
            "--recommended", "RS256",
        ])
        self.assertEqual(code, 0, err)
        self.assertIn("q-1", out)

        code, out, err = self._run_cli(["list", self.slug, "--json"])
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["slug"], self.slug)
        self.assertEqual(len(payload["questions"]), 1)
        item = payload["questions"][0]
        self.assertEqual(item["status"], "open")
        self.assertEqual(item["options"], ["RS256", "HS256"])
        self.assertEqual(item["recommended"], "RS256")
        self.assertTrue(item["path"].endswith("questions/q-1.md"))
        self.assertNotIn("body", item)
        self.assertNotIn("file_path", item)

    def test_create_rejects_recommended_not_in_options(self) -> None:
        code, _out, err = self._run_cli([
            "create", self.slug,
            "--question", "Pick one?",
            "--options", "a,b",
            "--recommended", "c",
        ])
        self.assertEqual(code, 2)
        self.assertIn("--recommended", err)
        self.assertEqual(handoff.list_questions(self.repo, self.slug), [])

    def test_create_without_slug_uses_issue_slug_env(self) -> None:
        with mock.patch.dict(os.environ, {"ALONG_ISSUE_SLUG": self.slug}):
            code, _out, err = self._run_cli(["create", "--question", "Q?"])
        self.assertEqual(code, 0, err)
        questions = handoff.list_questions(self.repo, self.slug)
        self.assertEqual(len(questions), 1)
        self.assertEqual(questions[0]["question"], "Q?")

    def test_create_without_slug_and_no_session_exits_2(self) -> None:
        env = dict(os.environ)
        env.pop("ALONG_ISSUE_SLUG", None)
        with (
            mock.patch.dict(os.environ, env, clear=True),
            mock.patch.object(session, "get_active_session_slug", return_value=None),
        ):
            code, _out, err = self._run_cli(["create", "--question", "Q?"])
        self.assertEqual(code, 2)
        self.assertIn("slug", err.lower())

    def test_answer_records_attribution(self) -> None:
        code, _out, err = self._run_cli([
            "create", self.slug,
            "--question", "Which signing algorithm?",
            "--options", "RS256,HS256",
            "--recommended", "RS256",
        ])
        self.assertEqual(code, 0, err)

        code, out, err = self._run_cli(["answer", self.slug, "q-1", "--answer", "RS256"])
        self.assertEqual(code, 0, err)
        self.assertIn("q-1", out)
        q = handoff.load_question(self.repo, self.slug, "q-1")
        self.assertIsNotNone(q)
        self.assertEqual(q["answered_by"], "operator-cli")
        self.assertEqual(q["answer"], "RS256")
        self.assertEqual(q["status"], "answered")

    def test_answer_twice_is_refused(self) -> None:
        self._run_cli(["create", self.slug, "--question", "Pick?"])
        code1, _out1, err1 = self._run_cli(["answer", self.slug, "q-1", "--answer", "first"])
        self.assertEqual(code1, 0, err1)
        code2, _out2, err2 = self._run_cli(["answer", self.slug, "q-1", "--answer", "second"])
        self.assertEqual(code2, 1)
        self.assertIn("already answered", err2)
        q = handoff.load_question(self.repo, self.slug, "q-1")
        self.assertEqual(q["answer"], "first")

    def test_show_json_round_trip(self) -> None:
        code, _out, err = self._run_cli([
            "create", self.slug,
            "--question", "Need clarification?",
            "--body", "Context explaining the ambiguity.",
        ])
        self.assertEqual(code, 0, err)
        code, out, err = self._run_cli(["show", self.slug, "q-1", "--json"])
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual(data["question"], "Need clarification?")
        self.assertIn("Context explaining the ambiguity.", data["body"])
        self.assertNotIn("file_path", data)

    def test_unknown_slug_exits_1(self) -> None:
        code, _out, err = self._run_cli(["list", "no-such-issue"])
        self.assertEqual(code, 1)
        self.assertIn("along issue find", err)

    def test_help_lists_subcommands(self) -> None:
        code, out, err = self._run_cli(["--help"])
        self.assertEqual(code, 0, err)
        self.assertIn("Usage:", out)
        for sub in ("list", "show", "answer", "create"):
            self.assertIn(sub, out)


if __name__ == "__main__":
    unittest.main()
