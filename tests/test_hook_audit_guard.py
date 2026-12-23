#!/usr/bin/env python3
"""tests/test_hook_audit_guard.py - Unit tests for repo-write audit guard under test runs."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

if not os.environ.get("ALONG_TEST_RUNNER"):
    raise SystemExit(
        "[Error] Tests must not be run directly or via standard test commands (unittest/pytest).\n"
        "To run tests with automatically resolved dependencies, use the official project entry point:\n"
        "    python .along/scripts/test.py"
    )

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from alongkit import testenv
from alongkit.hooks.config import HookMode, record_audit_entry
from alongkit.hooks.models import GateDecision, GateResult, HookEvent, HookEventType


class TestHookAuditGuard(unittest.TestCase):
    def _make_event_and_result(self, workspace_root: str) -> tuple[HookEvent, GateResult]:
        event = HookEvent(
            event_type=HookEventType.PRE_TOOL_USE,
            tool_name="run_shell",
            tool_args={"command": "echo test"},
            workspace_root=workspace_root,
            runtime="antigravity",
            conversation_id="conv-123",
            step_idx=1,
        )
        deny_result = GateResult(
            decision=GateDecision.DENY,
            reason="blocked by guard test",
            gate_name="projection_protection",
        )
        return event, deny_result

    def test_audit_write_into_checkout_refused_under_test_run(self) -> None:
        run_root = tempfile.mkdtemp(prefix="along-audit-guard-root-")
        self.addCleanup(testenv.rmtree_robust, run_root)
        checkout = testenv.checkout_root()
        event, deny_result = self._make_event_and_result(checkout)

        with (
            mock.patch.dict(os.environ, {testenv.RUN_ROOT_ENV: run_root}),
            mock.patch("alongkit.repo.ensure_diagnostics_dir") as mock_ensure,
        ):
            record_audit_entry(checkout, event, deny_result, HookMode.ENFORCE)

        mock_ensure.assert_not_called()

    def test_audit_write_into_temp_repo_allowed_under_test_run(self) -> None:
        run_root = tempfile.mkdtemp(prefix="along-audit-guard-root-")
        tmp_repo = tempfile.mkdtemp(prefix="along-audit-guard-repo-")
        self.addCleanup(testenv.rmtree_robust, run_root)
        self.addCleanup(testenv.rmtree_robust, tmp_repo)
        os.makedirs(os.path.join(tmp_repo, ".along", "ISSUES"), exist_ok=True)
        event, deny_result = self._make_event_and_result(tmp_repo)

        with mock.patch.dict(os.environ, {testenv.RUN_ROOT_ENV: run_root}):
            record_audit_entry(tmp_repo, event, deny_result, HookMode.ENFORCE)

        audit_file = os.path.join(tmp_repo, ".along", "diagnostics", "hooks_audit.jsonl")
        self.assertTrue(os.path.isfile(audit_file))
        with open(audit_file, "r", encoding="utf-8") as handle:
            lines = handle.readlines()
        self.assertEqual(len(lines), 1)
        payload = json.loads(lines[0])
        self.assertEqual(payload["decision"], "deny")


if __name__ == "__main__":
    unittest.main()
