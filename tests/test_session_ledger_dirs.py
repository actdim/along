#!/usr/bin/env python3
"""
tests/test_session_ledger_dirs.py - Missing and purged session directories in the event ledger.

Regression suite for [bug--ledger-missing-events-dir]:
- REQ-1: Recreate `.along/.session/<slug>/` when the issue is still `in-progress`.
- REQ-2: Skip writes to purged sessions (closed, done, or missing issue) with one
  stderr notice per `(realpath(ctx), slug)` per process and no ledger error.
- Clear stale `ledger_errors.json` entries for a slug when `purge_session()` runs.
"""

from __future__ import annotations

import builtins
import contextlib
import io
import json
import os
import sys
import unittest
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import hermetic
from alongkit import bootstrap

bootstrap.ensure_deps()

from alongkit import repo, session, textio
from alongkit.hooks import HookEvent, HookEventType
from alongkit.hooks import predicates

CLEAN_ENV = {k: v for k, v in os.environ.items() if k not in session.SESSION_ENV_VARS}


class LedgerDirTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = hermetic.temp_dir(self, "ledger-dir")
        self.home = hermetic.temp_dir(self, "ledger-home")
        os.makedirs(os.path.join(self.root, ".git"), exist_ok=True)
        os.makedirs(os.path.join(self.root, ".along", "ISSUES"), exist_ok=True)
        os.makedirs(os.path.join(self.root, ".along", ".session"), exist_ok=True)
        self.env = mock.patch.dict(os.environ, {**CLEAN_ENV, "ALONG_HOME": self.home}, clear=True)
        self.env.start()
        self.key = session.session_key("claude", "sess-ledger-dir")
        session._PURGED_NOTICES.clear()

    def tearDown(self) -> None:
        self.env.stop()
        session._PURGED_NOTICES.clear()

    def _write_issue(self, slug: str, status: str) -> str:
        path = os.path.join(self.root, ".along", "ISSUES", f"bug--{slug}.md")
        textio.write_text(
            path,
            f"---\nprotocol: along\nslug: {slug}\ntype: bug\nstatus: {status}\n"
            f"priority: medium\ncreated: 2026-12-16\nupdated: 2026-12-16\n---\n\n# {slug}\n",
            newline="\n",
        )
        return path

    def test_append_recreates_missing_dir_for_in_progress_issue(self) -> None:
        slug = "live-missing"
        self._write_issue(slug, "in-progress")
        session.init_session(self.root, slug)
        sdir = session.get_session_dir(self.root, slug)
        hermetic.rmtree(sdir)
        self.assertFalse(os.path.exists(sdir))

        event = session.append_event(self.root, slug, self.key, "edit", "src/a.py")

        self.assertIsNotNone(event)
        self.assertTrue(os.path.isfile(session.events_path(self.root, slug)))
        loaded = session.load_events(self.root, slug)
        self.assertEqual(len(loaded), 1)
        self.assertEqual(loaded[0]["kind"], "edit")
        self.assertEqual(loaded[0]["path"], "src/a.py")
        self.assertNotIn(slug, session.ledger_errors(self.root))

    def test_purged_session_skips_without_ledger_error(self) -> None:
        slug = "purged-skip"
        self._write_issue(slug, "done")
        session.init_session(self.root, slug)
        self.assertTrue(session.purge_session(self.root, slug))
        sdir = session.get_session_dir(self.root, slug)
        self.assertFalse(os.path.exists(sdir))

        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            first = session.append_event(
                self.root, slug, self.key, "resolve", extra={"id": "d-1", "via": "retry"}
            )
            second = session.append_event(
                self.root, slug, self.key, "resolve", extra={"id": "d-2", "via": "retry"}
            )

        self.assertIsNone(first)
        self.assertIsNone(second)
        self.assertFalse(os.path.exists(sdir))
        self.assertNotIn(slug, session.ledger_errors(self.root))
        expected = f"[Along] Ledger of '{slug}' skipped: its session was purged (wrapped or archived)."
        self.assertEqual(buf.getvalue().splitlines(), [expected])

    def test_resolve_retry_after_wrap_is_silent(self) -> None:
        slug = "wrapped-retry"
        self._write_issue(slug, "done")
        session.init_session(self.root, slug)
        session.purge_session(self.root, slug)
        sdir = session.get_session_dir(self.root, slug)

        event = HookEvent(
            event_type=HookEventType.POST_TOOL_USE,
            tool_name="write_to_file",
            tool_args={"TargetFile": os.path.join(self.root, "src", "a.py"), "CodeContent": "x = 1\n"},
            workspace_root=self.root,
            runtime="claude",
            conversation_id="sess-ledger-dir",
        )
        digest = predicates._target_digest(event)
        self.assertIsNotNone(digest)
        trace = {
            "last_edit_time": None,
            "last_test_time": None,
            "edited_files": [],
            "open_denials": [
                {
                    "id": "d-retry",
                    "gate": "require-plan-approval",
                    "digest": digest,
                    "ctx": self.root,
                    "slug": slug,
                }
            ],
        }
        predicates.save_activity_trace(self.root, trace, self.key)

        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            predicates._resolve_retried_denials(event, self.root, self.key, trace)

        self.assertNotIn(slug, session.ledger_errors(self.root))
        self.assertFalse(os.path.exists(sdir))
        saved = predicates.load_activity_trace(self.root, self.key)
        self.assertEqual(saved.get("open_denials"), [])

    def test_vanished_between_check_and_open(self) -> None:
        slug = "race-vanished"
        self._write_issue(slug, "in-progress")
        session.init_session(self.root, slug)
        sdir = session.get_session_dir(self.root, slug)
        target = session.events_path(self.root, slug)
        real_open = builtins.open

        def vanishing_open(file, *args, **kwargs):
            # Compare canonical paths: `append_event` opens the file through `live_context`
            # (a realpath), which expands a Windows 8.3 short TEMP such as the CI runner's.
            # [bug--ledger-vanished-dir-test-windows]
            if isinstance(file, (str, os.PathLike)) and \
                    os.path.normcase(os.path.realpath(os.fspath(file))) == \
                    os.path.normcase(os.path.realpath(target)):
                hermetic.rmtree(sdir)
                self._write_issue(slug, "done")
                raise FileNotFoundError(2, "No such file or directory", os.fspath(file))
            return real_open(file, *args, **kwargs)

        buf = io.StringIO()
        with contextlib.redirect_stderr(buf), mock.patch("builtins.open", side_effect=vanishing_open):
            result = session.append_event(self.root, slug, self.key, "edit", "src/a.py")

        self.assertIsNone(result)
        self.assertFalse(os.path.exists(sdir))
        self.assertNotIn(slug, session.ledger_errors(self.root))
        expected = f"[Along] Ledger of '{slug}' skipped: its session was purged (wrapped or archived)."
        self.assertEqual(buf.getvalue().splitlines(), [expected])

    def test_purge_clears_ledger_error(self) -> None:
        slug = "clear-error"
        self._write_issue(slug, "done")
        session.init_session(self.root, slug)
        repo.ensure_diagnostics_dir(self.root)
        err_file = os.path.join(repo.diagnostics_dir(self.root), session.LEDGER_ERRORS_FILENAME)
        seeded = {
            slug: {"count": 2, "last_error": "[Errno 2] No such file or directory", "ts": "2026-12-16T00:00:00Z"},
            "other-slug": {"count": 1, "last_error": "disk full", "ts": "2026-12-16T00:00:00Z"},
        }
        textio.write_text(err_file, json.dumps(seeded, indent=2) + "\n", newline="\n")

        self.assertTrue(session.purge_session(self.root, slug))
        remaining = session.ledger_errors(self.root)
        self.assertNotIn(slug, remaining)
        self.assertIn("other-slug", remaining)


if __name__ == "__main__":
    unittest.main()
