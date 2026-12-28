#!/usr/bin/env python3
"""tests/test_daemon_docs.py - The page about giving the daemon a task is found first and stays true.

[feat--daemon-run-and-follow]
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import contextlib
import io
import json
import os
from pathlib import Path
import re
import unittest
from typing import Any, Dict, List, Set

if not os.environ.get("ALONG_TEST_RUNNER"):
    raise SystemExit(
        "[Error] Tests must not be run directly or via standard test commands (unittest/pytest).\n"
        "To run tests with automatically resolved dependencies, use the official project entry point:\n"
        "    python .along/scripts/test.py"
    )

import hermetic
from alongkit import daemon_runs, proc, textio
from alongkit.commands.daemon import DOCS_PAGE_URL, build_parser, handle_daemon_command

PAGE = "topic--daemon-tasks.md"
PAGE_PATH = os.path.join(hermetic.REPO_ROOT, "docs", PAGE)
QUESTIONS = (
    "give the daemon a task",
    "submit a run to the daemon",
    "start a task through the API",
    "daemon REST API",
    "POST /api/runs",
)


def _section(text: str, heading: str) -> str:
    """Text of `heading` up to the next heading of the same or a higher level."""
    level = len(heading) - len(heading.lstrip("#"))
    start = text.index(f"\n{heading}\n") + len(heading) + 2
    end = re.search(rf"^#{{1,{level}}} ", text[start:], re.M)
    return text[start:start + end.start()] if end else text[start:]


def _first_cells(section: str) -> List[str]:
    rows = [line.split("|")[1] for line in section.splitlines() if line.startswith("|")]
    return rows[2:]


def _names(section: str) -> Set[str]:
    return {name for cell in _first_cells(section) for name in re.findall(r"`([^`]+)`", cell)}


class TestDaemonTasksPage(unittest.TestCase):

    def setUp(self) -> None:
        self.text = textio.read_text(PAGE_PATH)

    def _subparser(self, name: str) -> argparse.ArgumentParser:
        actions = [a for a in build_parser()._actions if isinstance(a, argparse._SubParsersAction)]
        return actions[0].choices[name]

    def test_search_returns_the_page_first_among_documents(self) -> None:
        search = os.path.join(hermetic.SCRIPTS_DIR, "along_kb_search.py")
        with ThreadPoolExecutor(max_workers=len(QUESTIONS)) as pool:
            results = list(pool.map(
                lambda question: proc.run_python([search, question], cwd=hermetic.REPO_ROOT), QUESTIONS))
        for question, res in zip(QUESTIONS, results):
            with self.subTest(question=question):
                self.assertEqual(res.returncode, 0, res.stderr)
                docs = re.findall(r"\(\./docs/(topic--[a-z0-9-]+\.md)#", res.stdout)
                self.assertEqual(docs[:1], [PAGE], res.stdout[:2000])

    @hermetic.requires_dashboard_deps
    def test_endpoints_and_body_fields_equal_the_served_schema(self) -> None:
        from dashboard.app import create_app

        repo = hermetic.make_repo_fixture(prefix="along-test-daemon-docs-", test=self)
        schema: Dict[str, Any] = create_app(Path(repo) / ".along").openapi()
        served = {
            f"{method.upper()} {path}"
            for path, methods in schema["paths"].items() if path.startswith("/api/runs")
            for method in methods
        }
        self.assertEqual(_names(_section(self.text, "### Endpoints")), served)
        for heading, model in (
            ("### Body of `POST /api/runs`", "CreateRunRequest"),
            ("### Body of `POST /api/runs/{run_id}/resume`", "ResumeRunRequest"),
        ):
            fields = set(schema["components"]["schemas"][model]["properties"])
            self.assertEqual(_names(_section(self.text, heading)), fields, heading)
        listed = schema["paths"]["/api/runs"]["get"]["parameters"]
        limit = next(p for p in listed if p["name"] == "limit")
        bounds = json.dumps(limit)
        self.assertIn('"minimum": 1', bounds)
        self.assertIn('"maximum": 200', bounds)
        self.assertIn("`limit` (1 to 200)", self.text)

    def test_commands_and_options_on_the_page_exist(self) -> None:
        used: Dict[str, Set[str]] = {}
        for sub, rest in re.findall(r"along daemon (\w+)([^`\n]*)", self.text):
            used.setdefault(sub, set()).update(re.findall(r"--[a-z][a-z-]*", rest))
        self.assertLessEqual({"run", "runs", "start", "status", "stop"}, set(used))
        for sub, options in used.items():
            with self.subTest(sub=sub):
                self.assertLessEqual(options, set(self._subparser(sub)._option_string_actions))
        table = {opt for name in _names(_section(self.text, "### Options of `along daemon run`"))
                 for opt in re.findall(r"--[a-z][a-z-]*", name)}
        real = {opt for opt in self._subparser("run")._option_string_actions if opt.startswith("--")} - {"--help"}
        self.assertEqual(table, real)

    def test_run_object_table_equals_the_run_object(self) -> None:
        repo = hermetic.make_repo_fixture(prefix="along-test-daemon-docs-view-", test=self)
        view = daemon_runs.run_view(repo, {"run_id": "run-1", "kind": "issue", "status": "completed"})
        self.assertEqual(_names(_section(self.text, "### Run object (`--json`)")), set(view))

    def test_help_leads_to_the_page(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(handle_daemon_command(hermetic.REPO_ROOT, ["--help"]), 0)
        self.assertTrue(DOCS_PAGE_URL.endswith(f"/docs/{PAGE}"))
        for needed in (DOCS_PAGE_URL, "along daemon run <slug>", "POST /api/runs", "--pipeline", "/task"):
            self.assertIn(needed, out.getvalue())
        for path in ("README.md", "AGENTS.md", "docs/topic--cli-reference.md", "docs/topic--vps-service-and-access.md"):
            self.assertIn(PAGE, textio.read_text(os.path.join(hermetic.REPO_ROOT, *path.split("/"))), path)


if __name__ == "__main__":
    unittest.main()
