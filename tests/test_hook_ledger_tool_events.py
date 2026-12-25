#!/usr/bin/env python3
"""
tests/test_hook_ledger_tool_events.py - hook tool-call facts reach the session ledger.

Covers [bug--hook-otel-export-noop]: the hook runs as a child process of the runtime and
cannot reach the orchestrator's tracer, so it writes one `tool` record per allowed Pre- and
PostToolUse of an orchestrated run (`ALONG_RUN_ID` set) to the bound session's ledger; the
ledger exporter projects those records to OTel. Interactive sessions write none. Compaction
drops `tool` records before `edit` records, and `ledger_event_attributes` maps the new fields.
"""

from __future__ import annotations

import json
import os
import sys
import unittest
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
for _path in (SCRIPTS_DIR, TESTS_DIR):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import hermetic  # noqa: E402  (enforces the official test runner)
from alongkit import bootstrap  # noqa: E402
bootstrap.ensure_deps()

from alongkit import proc, session, textio  # noqa: E402
from alongkit.telemetry import conventions  # noqa: E402

HOOK = os.path.join(SCRIPTS_DIR, "along_hook.py")
CONV = "conv-otel-ledger"


def _hl_repo(test: unittest.TestCase) -> str:
    root = hermetic.temp_dir(test, "hook-ledger")
    os.makedirs(os.path.join(root, ".along", "ISSUES"), exist_ok=True)
    textio.write_text(os.path.join(root, ".along", "ISSUES", "bug--alpha.md"),
                      "---\nprotocol: along\nslug: alpha\ntype: bug\nstatus: in-progress\n---\n\n# alpha\n",
                      newline="\n")
    session.init_session(root, "alpha")
    session.bind_session(root, "alpha", key=session.session_key("antigravity", CONV))
    return root


def _hl_env(run_id: str = "") -> dict:
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("ALONG_SESSION", "CLAUDE", "CODEX", "ALONG_RUN_ID"))}
    if run_id:
        env["ALONG_RUN_ID"] = run_id
    return env


def _hl_call(root: str, event: str, payload: dict, run_id: str = "") -> None:
    payload = dict(payload, conversationId=CONV, workspacePaths=[root])
    res = proc.run_capture([sys.executable, HOOK, "--runtime", "antigravity", "--event", event, "--repo-root", root],
                           stdin_text=json.dumps(payload), env=_hl_env(run_id))
    if res.returncode != 0:
        raise AssertionError(f"hook exit {res.returncode}: {res.stderr}")


def _hl_tools(root: str) -> list:
    return [e for e in session.load_events(root, "alpha") if e.get("kind") == "tool"]


RUN = {"toolCall": {"name": "run_command", "args": {"CommandLine": "echo hi"}},
       "toolResult": {"exitCode": 3, "durationMs": 41}}


class TestHookWritesToolRecords(unittest.TestCase):

    def test_orchestrated_run_records_pre_and_post_with_all_fields(self):
        root = _hl_repo(self)
        _hl_call(root, "PreToolUse", RUN, run_id="run-7")
        _hl_call(root, "PostToolUse", RUN, run_id="run-7")
        pre, post = _hl_tools(root)
        self.assertEqual((pre["tool"], pre["phase"], pre["runtime"], pre["decision"], pre["run_id"]),
                         ("run_command", "pre", "antigravity", "allow", "run-7"))
        self.assertNotIn("exit_code", pre)
        self.assertEqual((post["tool"], post["phase"], post["exit_code"], post["duration_ms"], post["run_id"]),
                         ("run_command", "post", 3, 41, "run-7"))
        self.assertIn(post["decision"], ("allow", "warn"))
        self.assertEqual(post["session"], session.session_key("antigravity", CONV))

    def test_interactive_session_writes_no_tool_record(self):
        root = _hl_repo(self)
        _hl_call(root, "PreToolUse", RUN)
        _hl_call(root, "PostToolUse", RUN)
        self.assertEqual(_hl_tools(root), [])

    def test_hook_no_longer_looks_for_a_tracer(self):
        with open(HOOK, encoding="utf-8") as handle:
            source = handle.read()
        self.assertNotIn("Tracer.get_active", source)
        self.assertNotIn("alongkit.telemetry.tracer", source)


class TestLedgerToolRecordSupport(unittest.TestCase):

    def test_compaction_drops_tool_records_before_edits(self):
        root = _hl_repo(self)
        key = session.session_key("antigravity", CONV)
        with mock.patch.object(session, "EVENTS_MAX", 4), mock.patch.object(session, "_EVENTS_COMPACT_BYTES", 0):
            session.append_event(root, "alpha", key, "edit", "src/a.py")
            for i in range(3):
                session.append_event(root, "alpha", key, "tool", extra={"tool": f"t{i}", "phase": "pre"})
            session.append_event(root, "alpha", key, "edit", "src/b.py")
            session.append_event(root, "alpha", key, "edit", "src/c.py")
        kinds = [(e["kind"], e.get("path") or e.get("tool")) for e in session.load_events(root, "alpha")]
        self.assertEqual(kinds, [("edit", "src/a.py"), ("tool", "t2"), ("edit", "src/b.py"), ("edit", "src/c.py")])

    def test_conventions_map_tool_record_fields(self):
        attrs = conventions.ledger_event_attributes({
            "schema": 1, "session": "k", "slug": "alpha", "kind": "tool", "tool": "run_command", "phase": "post",
            "runtime": "codex", "decision": "allow", "exit_code": 0, "duration_ms": 12, "run_id": "r1"})
        self.assertEqual(attrs[conventions.TOOL_NAME], "run_command")
        self.assertEqual(attrs[conventions.ALONG_HOOK_PHASE], "post")
        self.assertEqual(attrs[conventions.ALONG_HOOK_RUNTIME], "codex")
        self.assertEqual(attrs[conventions.ALONG_HOOK_DECISION], "allow")
        self.assertEqual(attrs[conventions.PROCESS_EXIT_CODE], 0)
        self.assertEqual(attrs[conventions.TOOL_DURATION_MS], 12)
        self.assertEqual(attrs[conventions.ALONG_RUN_ID], "r1")


if __name__ == "__main__":
    unittest.main()
