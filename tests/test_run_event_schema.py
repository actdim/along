#!/usr/bin/env python3
"""
tests/test_run_event_schema.py - Unit tests for schema 2 run events and RunEventAssembler.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from alongkit import orchestrator, session, textio
from alongkit.acp import events as acp_events
from alongkit.runner import BaseRunner, RunResult
import hermetic


def _read_ndjson_events(path: str) -> list:
    with open(path, "r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


class TestRunEventSchema(unittest.TestCase):
    def test_seq_is_monotonic_from_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ev_path = os.path.join(tmp, "run.events.jsonl")
            asm = acp_events.RunEventAssembler("run-1", ev_path, session_key="opencode--s1", slug="demo")
            e1 = asm.emit("run.started", data={"mode": "acp"})
            e2 = asm.emit("turn.started", turn_id="t1", data={})
            e3 = asm.emit("run.finished", data={"status": "passed"})
            asm.close()

            self.assertEqual([e1["seq"], e2["seq"], e3["seq"]], [1, 2, 3])
            rows = _read_ndjson_events(ev_path)
            self.assertEqual([r["seq"] for r in rows], [1, 2, 3])
            for row in rows:
                self.assertEqual(acp_events.validate_run_event(row), [])
                self.assertIn("stage_id", row)
                self.assertIsNone(row["stage_id"])

    def test_seq_continues_after_existing_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ev_path = os.path.join(tmp, "run.events.jsonl")
            asm1 = acp_events.RunEventAssembler("run-2", ev_path)
            asm1.emit("run.started")
            asm1.emit("turn.started", turn_id="t1")
            asm1.close()

            asm2 = acp_events.RunEventAssembler("run-2", ev_path)
            e3 = asm2.emit("turn.completed", turn_id="t1", data={"stop_reason": "end_turn"})
            asm2.close()

            self.assertEqual(e3["seq"], 3)
            rows = _read_ndjson_events(ev_path)
            self.assertEqual([r["seq"] for r in rows], [1, 2, 3])

    def test_validate_rejects_bad_events(self) -> None:
        base = acp_events.RunEvent(
            schema=2,
            seq=1,
            ts="2026-12-20T00:00:00.000Z",
            run_id="run-x",
            session_key=None,
            slug=None,
            stage_id=None,
            role=None,
            runtime=None,
            kind="run.started",
            turn_id=None,
            item_id=None,
            data={},
        ).to_dict()
        self.assertEqual(acp_events.validate_run_event(base), [])

        wrong_schema = dict(base, schema=1)
        self.assertTrue(acp_events.validate_run_event(wrong_schema))

        seq_zero = dict(base, seq=0)
        self.assertTrue(acp_events.validate_run_event(seq_zero))

        unknown_kind = dict(base, kind="made.up")
        self.assertTrue(acp_events.validate_run_event(unknown_kind))

    def test_email_is_redacted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ev_path = os.path.join(tmp, "run.events.jsonl")
            asm = acp_events.RunEventAssembler("run-3", ev_path)
            ev = asm.emit(
                "session.initialized",
                data={"user": "alice.smith@example.org", "nested": ["bob@corp.test"]},
            )
            asm.close()

            self.assertEqual(ev["data"]["user"], "[REDACTED_EMAIL]")
            self.assertEqual(ev["data"]["nested"], ["[REDACTED_EMAIL]"])
            with open(ev_path, "r", encoding="utf-8") as handle:
                raw = handle.read()
            self.assertNotIn("alice.smith@example.org", raw)
            self.assertNotIn("bob@corp.test", raw)

    def test_deltas_coalesce_into_transcript(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ev_path = os.path.join(tmp, "run.events.jsonl")
            tx_path = os.path.join(tmp, "run.transcript.ndjson")
            asm = acp_events.RunEventAssembler("run-4", ev_path, transcript_path=tx_path)
            asm.emit("message.delta", turn_id="t1", item_id="m1", data={"text": "Hel"})
            asm.emit("message.delta", turn_id="t1", item_id="m1", data={"text": "lo "})
            asm.emit("message.delta", turn_id="t1", item_id="m1", data={"text": "world"})
            asm.close()

            tx_rows = _read_ndjson_events(tx_path)
            self.assertEqual(len(tx_rows), 1)
            self.assertEqual(tx_rows[0]["kind"], "message.completed")
            self.assertEqual(tx_rows[0]["data"]["text"], "Hello world")
            self.assertEqual(tx_rows[0]["data"]["chunks"], 3)

    def test_listener_error_is_swallowed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ev_path = os.path.join(tmp, "run.events.jsonl")

            def _boom(_event: dict) -> None:
                raise RuntimeError("listener failure")

            asm = acp_events.RunEventAssembler("run-5", ev_path, listener=_boom)
            ev = asm.emit("run.started", data={})
            asm.close()

            self.assertEqual(ev["seq"], 1)
            rows = _read_ndjson_events(ev_path)
            self.assertEqual(len(rows), 1)

    def test_orchestrator_emits_schema2_with_legacy_event_key(self) -> None:
        repo_root = hermetic.make_repo_fixture(prefix="along-test-ev-s2-")
        self.addCleanup(hermetic.rmtree, repo_root)
        ev_path = os.path.join(repo_root, "pipe.events.jsonl")

        class _FakeDryRunner(BaseRunner):
            def __init__(self, runtime: str, **kw):
                kw.pop("runtime", None)
                super().__init__(**kw)
                self.runtime = runtime

            def execute_run(self, brief, role="implementer", model=None, timeout=None,
                            step=None, run_id=None, handoff_note=None, dry_run=None, effort=None):
                rec = {
                    "run_id": self.run_id, "role": role, "runtime": self.runtime,
                    "model": model or self.model, "outcome": "done", "exit_code": 0, "text": "",
                }
                self.last_result = RunResult(
                    run_id=self.run_id, outcome="done", exit_code=0, stdout="", text="", record=rec,
                )
                return rec

        spec = {
            "name": "s2-dry",
            "stages": [
                {"id": "s1", "runtime": "opencode", "prompt": "first"},
                {"id": "s2", "runtime": "opencode", "prompt": "second"},
            ],
        }
        with mock.patch("alongkit.inference.prepare_launch", return_value=(object(), object())):
            res = orchestrator.run_pipeline_orchestration(
                pipeline=spec,
                repo_root=repo_root,
                dry_run=True,
                events_file=ev_path,
                runner_factory=lambda runtime, **kw: _FakeDryRunner(runtime=runtime, **kw),
            )
        self.assertEqual(res["status"], "dry-run", f"unexpected status: {res}")
        rows = _read_ndjson_events(ev_path)
        self.assertTrue(rows)
        self.assertEqual([r["seq"] for r in rows], list(range(1, len(rows) + 1)))
        for row in rows:
            self.assertEqual(row["schema"], 2)
            self.assertEqual(acp_events.validate_run_event(row), [])
            self.assertIn("event", row)
            self.assertTrue(row["event"])

    def test_unrecorded_files_accepts_transcripts(self) -> None:
        repo_root = hermetic.make_repo_fixture(prefix="along-test-unrec-tx-")
        self.addCleanup(hermetic.rmtree, repo_root)
        slug = "tx-check"
        runs_dir = os.path.join(session.get_session_dir(repo_root, slug), "runs")
        os.makedirs(runs_dir, exist_ok=True)
        textio.write_text(os.path.join(runs_dir, "r1.transcript.log"), "ok\n", newline="\n")
        textio.write_text(os.path.join(runs_dir, "r1.transcript.ndjson"), "{}\n", newline="\n")
        textio.write_text(os.path.join(runs_dir, "foo.bin"), "x", newline="\n")
        unrec = session.unrecorded_files(repo_root, slug)
        self.assertNotIn("runs/r1.transcript.log", unrec)
        self.assertNotIn("runs/r1.transcript.ndjson", unrec)
        self.assertIn("runs/foo.bin", unrec)


if __name__ == "__main__":
    unittest.main()
