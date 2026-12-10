#!/usr/bin/env python3
"""tests/test_state_locking.py - per-session lock around state.json / blackboard.json read-modify-write."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

if not os.environ.get("ALONG_TEST_RUNNER"):
    raise SystemExit(
        "[Error] Tests must not be run directly or via standard test commands (unittest/pytest).\n"
        "To run tests with automatically resolved dependencies, use the official project entry point:\n"
        "    python .along/scripts/test.py"
    )

import hermetic
from alongkit import session, textio

_WORKER = r"""
import sys
sys.path.insert(0, sys.argv[1])
from alongkit import session
repo, slug, tag, count = sys.argv[2], sys.argv[3], sys.argv[4], int(sys.argv[5])
for i in range(count):
    session.patch_blackboard(repo, slug, {"custom": {f"{tag}-{i}": "x"}})
    session.update_state(repo, slug, current_step=i + 1)
"""


class TestFileLock(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp(prefix="along-test-flock-")
        self.path = os.path.join(self.tmp, "sub", "x.lock")

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_lock_file_removed_on_release(self) -> None:
        with textio.file_lock(self.path):
            self.assertTrue(os.path.exists(self.path))
        self.assertFalse(os.path.exists(self.path))

    def test_reentrant_in_same_thread(self) -> None:
        with textio.file_lock(self.path, timeout=0.2):
            with textio.file_lock(self.path, timeout=0.2):
                self.assertTrue(os.path.exists(self.path))
            self.assertTrue(os.path.exists(self.path))
        self.assertFalse(os.path.exists(self.path))

    def test_timeout_raises_when_held_by_another_thread(self) -> None:
        held = threading.Event()
        release = threading.Event()

        def holder() -> None:
            with textio.file_lock(self.path):
                held.set()
                release.wait(5)

        t = threading.Thread(target=holder)
        t.start()
        self.assertTrue(held.wait(5))
        try:
            with self.assertRaises(TimeoutError):
                with textio.file_lock(self.path, timeout=0.2):
                    self.fail("must not enter the critical section")
        finally:
            release.set()
            t.join(5)

    def test_stale_lock_is_recovered(self) -> None:
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        textio.write_text(self.path, "dead-owner")
        old = time.time() - 100
        os.utime(self.path, (old, old))
        with textio.file_lock(self.path, timeout=1.0, stale_after=30.0):
            self.assertTrue(os.path.exists(self.path))
        self.assertFalse(os.path.exists(self.path))

    def test_fresh_foreign_lock_is_not_stolen(self) -> None:
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        textio.write_text(self.path, "live-owner")
        with self.assertRaises(TimeoutError):
            with textio.file_lock(self.path, timeout=0.2, stale_after=30.0):
                pass
        self.assertTrue(os.path.exists(self.path))

    def test_release_does_not_remove_a_reclaimed_lock(self) -> None:
        with textio.file_lock(self.path):
            textio.write_text(self.path, "new-owner-after-stale-reclaim")
        self.assertTrue(os.path.exists(self.path))


class TestSessionStateLocking(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-test-state-lock-")
        self.slug = "lock-task"
        session.init_session(self.repo, self.slug, title="Lock Task", total_steps=2)

    def tearDown(self) -> None:
        shutil.rmtree(self.repo, ignore_errors=True)

    def test_two_processes_lose_no_blackboard_update(self) -> None:
        scripts_dir = os.path.dirname(os.path.dirname(session.__file__))
        count = 15
        procs = [
            subprocess.Popen(
                [sys.executable, "-c", _WORKER, scripts_dir, self.repo, self.slug, tag, str(count)],
                stderr=subprocess.PIPE,
            )
            for tag in ("a", "b")
        ]
        for p in procs:
            _, err = p.communicate(timeout=120)
            self.assertEqual(p.returncode, 0, err.decode("utf-8", errors="replace"))
        bb = session.load_blackboard(self.repo, self.slug)
        self.assertIsNotNone(bb)
        notes = bb.get("custom", {})
        expected = {f"{tag}-{i}" for tag in ("a", "b") for i in range(count)}
        self.assertEqual(expected - set(notes), set(), "lost blackboard updates")
        self.assertFalse(os.path.exists(os.path.join(session.get_session_dir(self.repo, self.slug), session.STATE_LOCK_FILENAME)))

    def test_concurrent_update_state_threads_keep_every_step(self) -> None:
        errors: list[BaseException] = []

        def work(step: int) -> None:
            try:
                session.update_state(self.repo, self.slug, current_step=step, step_status="in-progress")
            except BaseException as exc:  # collected and asserted below, not swallowed
                errors.append(exc)

        threads = [threading.Thread(target=work, args=(s,)) for s in range(1, 9)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        self.assertEqual(errors, [])
        state = session.load_state(self.repo, self.slug)
        steps = {s["step"]: s["status"] for s in state["steps"]}
        self.assertEqual(sorted(steps), list(range(1, 9)))
        self.assertTrue(all(v == "in-progress" for v in steps.values()))

    def test_lock_timeout_fails_loudly_and_does_not_write(self) -> None:
        lock_path = os.path.join(session.get_session_dir(self.repo, self.slug), session.STATE_LOCK_FILENAME)
        textio.write_text(lock_path, "other-process")
        before = session.load_state(self.repo, self.slug)
        with patch.object(session, "STATE_LOCK_TIMEOUT_SECONDS", 0.2):
            with self.assertRaises(TimeoutError) as ctx:
                session.update_state(self.repo, self.slug, current_step=2, step_status="passed")
            self.assertIn("update not applied", str(ctx.exception))
            with self.assertRaises(TimeoutError):
                session.patch_blackboard(self.repo, self.slug, {"custom": {"k": "v"}})
        after = session.load_state(self.repo, self.slug)
        self.assertEqual(before, after)
        self.assertNotIn("k", (session.load_blackboard(self.repo, self.slug) or {}).get("custom", {}))

    def test_stale_state_lock_is_recovered(self) -> None:
        lock_path = os.path.join(session.get_session_dir(self.repo, self.slug), session.STATE_LOCK_FILENAME)
        textio.write_text(lock_path, "dead-process")
        old = time.time() - session.STATE_LOCK_STALE_SECONDS - 5
        os.utime(lock_path, (old, old))
        state, _ = session.update_state(self.repo, self.slug, current_step=2, step_status="passed")
        self.assertEqual(state["current_step"], 2)
        self.assertFalse(os.path.exists(lock_path))


if __name__ == "__main__":
    unittest.main()
