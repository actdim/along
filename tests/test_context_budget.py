#!/usr/bin/env python3
"""
tests/test_context_budget.py - Tests for context budget measurement and CLI tooling.

Ensures that:
1. alongkit.budget correctly measures files, tokens, and context categories.
2. `along context-budget --json` outputs compliant JSON.
3. `along context-budget --check` returns correct exit codes based on compliance.
4. The test respects hermetic invariants (no REPO_ROOT in command list literals).
"""

from __future__ import annotations

import datetime
import json
import os
import sys
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from alongkit import budget, entities, proc
from tests import hermetic


class TestContextBudgetEngine(unittest.TestCase):

    def test_estimate_tokens_ratio(self):
        chars = 380
        self.assertEqual(budget.estimate_tokens(chars), 100)

    def test_measure_file_nonexistent(self):
        self.assertIsNone(budget.measure_file("/nonexistent/file/path.md"))

    def test_measure_file_real(self):
        with hermetic.repo_fixture() as fixture:
            sample_path = os.path.join(fixture, "AGENTS.md")
            info = budget.measure_file(sample_path, fixture)
            self.assertIsNotNone(info)
            self.assertEqual(info["path"], "AGENTS.md")
            self.assertGreater(info["bytes"], 0)
            self.assertGreater(info["chars"], 0)
            self.assertGreater(info["tokens"], 0)
            self.assertGreater(info["lines"], 0)

    def test_measure_context_fixture(self):
        with hermetic.repo_fixture() as fixture:
            report = budget.measure_context(fixture)
            self.assertEqual(report["protocol"], "along")
            self.assertIn("auto_loaded", report["categories"])
            self.assertIn("mandatory_session_start", report["categories"])
            self.assertIn("per_skill", report["categories"])
            self.assertIn("checks", report)
            self.assertTrue(isinstance(report["all_passed"], bool))

    def test_live_repo_budget_compliance(self):
        """Guard against context overhead creep in the live repository (REQ-2)."""
        report = budget.measure_context(REPO_ROOT)
        for name, check in report["checks"].items():
            self.assertTrue(
                check["passed"],
                f"Context budget violation on {name}: actual {check['actual']} B exceeds limit {check['limit']} B"
            )
        self.assertTrue(report["all_passed"], "Live repo must satisfy all context budget limits")

    def test_agents_md_hard_size_limit(self):
        """AGENTS.md without "Project specifics" MUST stay under 7 KB (core-only since
        debt--agents-md-core-slimming; specifics are budgeted apart since
        debt--agents-md-budget-project-specifics)."""
        agents_md = os.path.join(REPO_ROOT, "AGENTS.md")
        size = os.path.getsize(agents_md) - budget.project_specifics_bytes(agents_md)
        self.assertLess(
            size, 7168,
            f"AGENTS.md (without Project specifics) is {size} bytes, exceeds 7 KB budget ceiling (7168 B)"
        )

    def test_managed_block_hard_size_limit(self):
        """The managed protocol block in AGENTS.md MUST stay at or under 6 KB
        (REQ-3 of debt--agents-md-core-slimming)."""
        with open(os.path.join(REPO_ROOT, "AGENTS.md"), "rb") as f:
            raw = f.read().decode("utf-8")
        end = "<!-- END ALONG-PROTOCOL -->"
        block = raw[: raw.index(end) + len(end)]
        size = len(block.encode("utf-8"))
        self.assertLessEqual(size, 6144, f"managed block is {size} bytes, exceeds 6 KB ceiling (6144 B)")

    def test_protocol_md_hard_size_limit(self):
        """Canonical template MUST stay at or under 6 KB (REQ-3 of debt--agents-md-core-slimming)."""
        protocol_md = os.path.join(REPO_ROOT, "skills", "along-init", "protocol.md")
        size = os.path.getsize(protocol_md)
        self.assertLessEqual(
            size, 6144,
            f"protocol.md is {size} bytes, exceeds 6 KB budget ceiling (6144 B)"
        )


class TestMandatorySessionTokens(unittest.TestCase):
    """[debt--session-start-token-target]: the session-start target is checked in tokens."""

    def test_check_is_in_tokens_with_4500_default(self):
        self.assertEqual(budget.DEFAULT_BUDGET_LIMITS["mandatory_session_tokens"], 4500)
        self.assertNotIn("mandatory_session_bytes", budget.DEFAULT_BUDGET_LIMITS)

    def test_live_repo_within_token_target(self):
        check = budget.measure_context(REPO_ROOT)["checks"]["mandatory_session_tokens"]
        self.assertTrue(check["passed"], f"mandatory reads are {check['actual']} tokens (limit {check['limit']})")

    def test_fixture_over_token_target_fails(self):
        with hermetic.repo_fixture() as fixture:
            before = budget.measure_context(fixture)
            self.assertTrue(before["checks"]["mandatory_session_tokens"]["passed"])
            # Every file stays under its own byte check, so only the token check can fail.
            agents = os.path.join(fixture, "AGENTS.md")
            issues = os.path.join(fixture, ".along", "ISSUES.md")
            constraints = os.path.join(fixture, ".along", "CONSTRAINTS.md")
            with open(agents, "a", encoding="utf-8") as f:
                f.write("- detail line that belongs in docs/topic--x.md\n" * 80)
            with open(issues, "w", encoding="utf-8") as f:
                f.write("x" * 8000)
            with open(constraints, "w", encoding="utf-8") as f:
                f.write("y" * 6000)
            report = budget.measure_context(fixture)
            check = report["checks"]["mandatory_session_tokens"]
            for name in ("agents_md_bytes", "issues_md_bytes", "constraints_md_bytes"):
                self.assertTrue(report["checks"][name]["passed"], name)
            self.assertGreater(check["actual"], 4500)
            self.assertFalse(check["passed"])
            self.assertFalse(report["all_passed"])
            text = budget.format_budget_text(report)
            self.assertIn("[FAIL] mandatory_session_tokens", text)
            self.assertIn("tok", text)

    def test_token_limit_is_configurable(self):
        with hermetic.repo_fixture() as fixture:
            with open(os.path.join(fixture, ".along", "config.yaml"), "w", encoding="utf-8") as f:
                f.write("version: 1\nbudget:\n  mandatory_session_tokens: 5\n  mandatory_session_bytes: 10\n")
            self.assertEqual(budget.config_limits(fixture), {"mandatory_session_tokens": 5})
            self.assertFalse(budget.measure_context(fixture)["checks"]["mandatory_session_tokens"]["passed"])


class TestProjectSpecificsBudget(unittest.TestCase):
    """[debt--agents-md-budget-project-specifics]."""

    def test_specifics_count_apart_and_only_warn(self):
        with hermetic.repo_fixture() as fixture:
            agents = os.path.join(fixture, "AGENTS.md")
            with open(agents, "a", encoding="utf-8") as f:
                f.write("- detail line that belongs in docs/topic--x.md\n" * 400)
            specifics = budget.project_specifics_bytes(agents)
            self.assertGreater(specifics, 16000)
            report = budget.measure_context(fixture)
            self.assertTrue(report["checks"]["agents_md_bytes"]["passed"])
            self.assertLess(report["checks"]["agents_md_bytes"]["actual"], 1000)
            self.assertTrue(report["checks"]["project_specifics_bytes"]["warn"])
            # Specifics are still read at session start, so ~5k tokens of them fail the
            # token check [debt--session-start-token-target]; no byte check fails.
            failed = sorted(n for n, c in report["checks"].items() if not c["passed"])
            self.assertEqual(failed, ["mandatory_session_tokens"])
            text = budget.format_budget_text(report)
            self.assertIn("[WARN] project_specifics_bytes", text)
            self.assertIn("docs/topic--*.md", text)

    def test_limits_are_configurable(self):
        with hermetic.repo_fixture() as fixture:
            with open(os.path.join(fixture, ".along", "config.yaml"), "w", encoding="utf-8") as f:
                f.write("version: 1\nbudget:\n  agents_md_bytes: 10\n  project_specifics_bytes: true\n")
            limits = budget.config_limits(fixture)
            self.assertEqual(limits, {"agents_md_bytes": 10})
            exec_script = os.path.join(SCRIPTS_DIR, "along_exec.py")
            res = proc.run_python([exec_script, "context-budget", "--check"], cwd=fixture)
            self.assertEqual(res.returncode, 1, res.stdout)
            self.assertIn("managed protocol block is over budget", res.stdout)


class TestContextBudgetCLI(unittest.TestCase):

    def test_cli_human_readable_output(self):
        with hermetic.repo_fixture() as fixture:
            exec_script = os.path.join(SCRIPTS_DIR, "along_exec.py")
            res = proc.run_python([exec_script, "context-budget"], cwd=fixture)
            self.assertTrue(res.ok, f"context-budget failed: {res.stderr}")
            self.assertIn("Along Context Budget Report", res.stdout)
            self.assertIn("Auto-loaded files", res.stdout)
            self.assertIn("Mandatory Session-Start", res.stdout)

    def test_cli_json_output(self):
        with hermetic.repo_fixture() as fixture:
            exec_script = os.path.join(SCRIPTS_DIR, "along_exec.py")
            res = proc.run_python([exec_script, "context-budget", "--json"], cwd=fixture)
            self.assertTrue(res.ok, f"context-budget --json failed: {res.stderr}")
            parsed = json.loads(res.stdout)
            self.assertEqual(parsed["protocol"], "along")
            self.assertIn("categories", parsed)
            self.assertIn("auto_loaded", parsed["categories"])

    def test_cli_check_mode_exit_codes(self):
        with hermetic.repo_fixture() as fixture:
            exec_script = os.path.join(SCRIPTS_DIR, "along_exec.py")
            # Fixture is small and should pass default budget checks
            res = proc.run_python([exec_script, "context-budget", "--check"], cwd=fixture)
            self.assertEqual(res.returncode, 0, f"check failed: {res.stderr}\n{res.stdout}")

            # Artificially blow up ISSUES.md in fixture to trigger check failure
            huge_board = os.path.join(fixture, ".along", "ISSUES.md")
            with open(huge_board, "w", encoding="utf-8") as f:
                f.write("# Huge Board\n" + ("- [x] item\n" * 1000))

            res_fail = proc.run_python([exec_script, "context-budget", "--check"], cwd=fixture)
            self.assertEqual(res_fail.returncode, 1, "check should have failed with exit code 1")


class TestBacklogBoardWindow(unittest.TestCase):
    """[debt--issues-md-budget-overflow]."""

    @staticmethod
    def _clear_issues(fixture):
        issues_dir = os.path.join(fixture, ".along", "ISSUES")
        for name in os.listdir(issues_dir):
            path = os.path.join(issues_dir, name)
            if name.endswith(".md") and os.path.isfile(path):
                os.remove(path)

    @staticmethod
    def _write_issue(fixture, key, status, updated, priority="medium", created=None):
        itype, slug = key.split("--", 1)
        created_val = created if created is not None else updated
        issues_dir = os.path.join(fixture, ".along", "ISSUES")
        path = os.path.join(issues_dir, f"{key}.md")
        content = (
            "---\n"
            "protocol: along\n"
            f"slug: {slug}\n"
            f"type: {itype}\n"
            f"status: {status}\n"
            f"priority: {priority}\n"
            f"created: {created_val}\n"
            f"updated: {updated}\n"
            "---\n\n"
            f"# {slug}\n"
        )
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        return path

    @staticmethod
    def _section(board, heading):
        marker = f"## {heading}\n"
        start = board.index(marker) + len(marker)
        rest = board[start:]
        next_idx = rest.find("\n## ")
        return rest if next_idx == -1 else rest[:next_idx]

    def test_backlog_board_sliding_window(self):
        with hermetic.repo_fixture() as fixture:
            self._clear_issues(fixture)
            base_date = datetime.date(2026, 1, 1)
            for i in range(35):
                day = (base_date + datetime.timedelta(days=i)).isoformat()
                self._write_issue(fixture, f"feat--b{i:02d}", "open", day)
            self._write_issue(fixture, "feat--active-one", "in-progress", "2026-01-01")
            self._write_issue(fixture, "feat--active-two", "in-progress", "2026-01-02")

            board = entities.compile_issues_board(fixture)
            active = self._section(board, "Active")
            backlog = self._section(board, "Backlog")

            backlog_entries = [ln for ln in backlog.splitlines() if ln.startswith("- [ ] ")]
            self.assertEqual(len(backlog_entries), 30)
            self.assertIn("feat--b34", backlog)
            for i in range(5):
                self.assertNotIn(f"feat--b{i:02d}", backlog)
            self.assertIn(
                "<!-- 5 older backlog issue(s) in .along/ISSUES/; run 'along issue list --compact' -->",
                board,
            )
            self.assertIn("feat--active-one", active)
            self.assertIn("feat--active-two", active)

    def test_backlog_board_priority_tiebreak(self):
        with hermetic.repo_fixture() as fixture:
            self._clear_issues(fixture)
            self._write_issue(fixture, "feat--aaa-low", "open", "2026-05-01", priority="low")
            self._write_issue(fixture, "feat--zzz-high", "open", "2026-05-01", priority="high")

            board = entities.compile_issues_board(fixture, backlog_limit=1)
            backlog = self._section(board, "Backlog")
            self.assertIn("feat--zzz-high", backlog)
            self.assertNotIn("feat--aaa-low", backlog)

    def test_backlog_board_limit_parameter(self):
        with hermetic.repo_fixture() as fixture:
            self._clear_issues(fixture)
            for i in range(5):
                self._write_issue(fixture, f"feat--item-{i}", "open", f"2026-03-0{i + 1}")

            capped = entities.compile_issues_board(fixture, backlog_limit=2)
            capped_backlog = self._section(capped, "Backlog")
            capped_entries = [ln for ln in capped_backlog.splitlines() if ln.startswith("- [ ] ")]
            self.assertEqual(len(capped_entries), 2)
            self.assertIn("3 older backlog issue(s)", capped)

            uncapped = entities.compile_issues_board(fixture, backlog_limit=0)
            uncapped_backlog = self._section(uncapped, "Backlog")
            uncapped_entries = [ln for ln in uncapped_backlog.splitlines() if ln.startswith("- [ ] ")]
            self.assertEqual(len(uncapped_entries), 5)
            self.assertNotIn("older backlog issue(s)", uncapped)

    def test_backlog_board_deterministic(self):
        with hermetic.repo_fixture() as fixture:
            self._clear_issues(fixture)
            p1 = self._write_issue(fixture, "feat--tie-a", "open", "2026-04-01", priority="medium")
            p2 = self._write_issue(fixture, "feat--tie-b", "open", "2026-04-01", priority="medium")
            p3 = self._write_issue(fixture, "feat--older", "open", "2026-03-01", priority="high")

            first = entities.compile_issues_board(fixture)
            os.utime(p1, (1700000000, 1700000000))
            os.utime(p2, (1800000000, 1800000000))
            os.utime(p3, (1900000000, 1900000000))
            second = entities.compile_issues_board(fixture)
            self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
