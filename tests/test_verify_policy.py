#!/usr/bin/env python3
"""
tests/test_verify_policy.py - Declared test policy and the shared test gate.

Covers [bug--test-gate-no-tests-policy]: `verify.tests` = required | none in
`.along/config.json`, a misconfigured hook reported as such (not as failing tests), counting
executed tests from coloured output, and the documentation-only commit skip. Every test runs
in a throwaway fixture; fake hooks stand in for npm / vitest.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import unittest
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from alongkit import bootstrap
bootstrap.ensure_deps()

from alongkit import gates, lifecycle, textio, verify
from hermetic import make_repo_fixture

COMMIT = os.path.join(SCRIPTS_DIR, "along_commit.py")
DEBT = """---
protocol: along
slug: add-tests
type: debt
status: open
priority: low
created: 2026-10-11
updated: 2026-10-11
---

# Add tests
"""


class _Fixture(unittest.TestCase):
    def setUp(self):
        self.root = make_repo_fixture(prefix="along-verify-", with_docs=False)
        textio.write_text(os.path.join(self.root, "package.json"),
                          json.dumps({"name": "fixture", "version": "1.0.0", "scripts": {"build": "tsc"}}) + "\n")
        textio.write_text(os.path.join(self.root, ".along", "ISSUES", "debt--add-tests.md"), DEBT)
        self.scripts = os.path.join(self.root, ".along", "scripts")
        os.makedirs(self.scripts, exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def hook(self, name, body):
        textio.write_text(os.path.join(self.scripts, f"{name}.py"), "import sys\n" + body + "\n")

    def policy(self, **verify_block):
        textio.write_text(os.path.join(self.root, ".along", "config.yaml"),
                          "version: 1\nverify: " + json.dumps(verify_block) + "\n")

    def missing_npm_script_hook(self):
        # Fixture A: the generated hook runs `npm test` and there is no test script.
        self.hook("test", "print('-> Running: npm test')\n"
                          "sys.stderr.write('npm error Missing script: \"test\"\\n')\nsys.exit(1)")

    def build_hook(self):
        marker = os.path.join(self.root, "build-ran.txt").replace("\\", "/")
        self.hook("build", f"open('{marker}', 'w').write('ok')")
        return marker


class TestPolicyNone(_Fixture):
    def test_none_with_tracking_issue_runs_checks_instead_of_tests(self):
        self.missing_npm_script_hook()
        marker = self.build_hook()
        self.policy(tests="none", reason="prototype without tests", tracked_by="debt--add-tests", checks=["build"])
        self.assertEqual(gates.run_test_gate(self.root, "T"), gates.TESTS_PASSED)
        self.assertTrue(os.path.isfile(marker))

    def test_failing_check_fails_the_gate(self):
        self.hook("build", "sys.exit(2)")
        self.policy(tests="none", reason="r", tracked_by="debt--add-tests", checks=["build"])
        self.assertEqual(gates.run_test_gate(self.root, "T"), gates.TESTS_FAILED)

    def test_none_without_reason_or_tracking_issue_is_invalid(self):
        for block in ({"tests": "none", "tracked_by": "debt--add-tests"},
                      {"tests": "none", "reason": "r"},
                      {"tests": "none", "reason": "r", "tracked_by": "debt--nowhere"},
                      {"tests": "sometimes"}):
            with self.subTest(block=block):
                self.policy(**block)
                self.assertEqual(gates.run_test_gate(self.root, "T"), gates.TESTS_POLICY_INVALID)

    def test_describe_names_reason_and_issue(self):
        self.policy(tests="none", reason="prototype", tracked_by="debt--add-tests")
        self.assertEqual(verify.load_policy(self.root).describe(), "tests: none - prototype (debt--add-tests)")


class TestPolicyRequired(_Fixture):
    def test_missing_npm_script_is_a_misconfiguration_with_a_hint(self):
        self.missing_npm_script_hook()
        self.assertEqual(gates.run_test_gate(self.root, "T"), gates.TESTS_MISCONFIGURED)
        self.assertIn("verify.tests", verify.misconfiguration_message("x"))
        self.assertEqual(verify.misconfiguration('npm error Missing script: "test"', 1), 'npm script "test" not found')

    def test_coloured_silent_vitest_summary_is_counted(self):
        # Fixture B: `npm test -- --silent` with vitest, colour codes around the counts.
        self.hook("test", "print('-> Running: npm test -- --silent')\n"
                          "print('\\x1b[32m Test Files \\x1b[39m 2 passed (2)')\n"
                          "print('\\x1b[32m      Tests \\x1b[39m\\x1b[1m\\x1b[32m 5 passed\\x1b[39m\\x1b[22m (5)')")
        self.assertEqual(gates.run_test_gate(self.root, "T"), gates.TESTS_PASSED)
        self.assertEqual(lifecycle.executed_tests("\x1b[32m5 passed\x1b[39m"), 5)

    def test_zero_executed_tests_fail(self):
        self.hook("test", "print('Ran 0 tests in 0.000s')")
        self.assertEqual(gates.run_test_gate(self.root, "T"), gates.TESTS_NONE_EXECUTED)

    def test_silent_npm_script_resolving_to_a_known_runner_counts_as_none(self):
        textio.write_text(os.path.join(self.root, "package.json"),
                          json.dumps({"scripts": {"test": "vitest run"}}) + "\n")
        self.assertEqual(lifecycle.tests_ran(["npm", "test"], "", self.root), 0)
        self.assertIsNone(lifecycle.tests_ran(["npm", "test"], ""))

    def test_declared_required_without_any_test_command_is_misconfigured(self):
        self.policy(tests="required")
        self.assertEqual(gates.run_test_gate(self.root, "T"), gates.TESTS_MISCONFIGURED)

    def test_undeclared_policy_without_tests_keeps_the_old_skip(self):
        self.assertEqual(gates.run_test_gate(self.root, "T"), gates.TESTS_SKIPPED)

    def test_node_detection_drops_silent_and_needs_a_test_script(self):
        self.assertNotEqual(lifecycle.detect_lifecycle_action(self.root, "test")[0], "npm test")
        textio.write_text(os.path.join(self.root, "package.json"), json.dumps({"scripts": {"test": "vitest run"}}))
        self.assertEqual(lifecycle.detect_lifecycle_action(self.root, "test"), ("npm test", True))

    def test_zero_test_candidate_falls_through_to_next(self):
        fake_unittest = os.path.join(self.root, "fake_unittest.py")
        fake_pytest = os.path.join(self.root, "fake_pytest.py")
        textio.write_text(fake_unittest, "print('Ran 0 tests in 0.000s')\n")
        textio.write_text(fake_pytest, "print('3 passed in 0.01s')\n")
        runner = lifecycle.TestRunner(
            self.root,
            [[sys.executable, fake_unittest], [sys.executable, fake_pytest]],
            "detected",
        )
        out = io.StringIO()
        with mock.patch.object(lifecycle, "resolve_test_runner", return_value=runner), \
                contextlib.redirect_stdout(out):
            outcome = gates.run_test_gate(self.root, "T")
        self.assertEqual(outcome, gates.TESTS_PASSED)
        self.assertIn("0 tests discovered; trying", out.getvalue())

    def test_all_candidates_zero_keeps_none_executed(self):
        fake_one = os.path.join(self.root, "fake_one.py")
        fake_two = os.path.join(self.root, "fake_two.py")
        textio.write_text(fake_one, "print('Ran 0 tests in 0.000s')\n")
        textio.write_text(fake_two, "print('Ran 0 tests in 0.000s')\n")
        runner = lifecycle.TestRunner(
            self.root,
            [[sys.executable, fake_one], [sys.executable, fake_two]],
            "detected",
        )
        with mock.patch.object(lifecycle, "resolve_test_runner", return_value=runner), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            outcome = gates.run_test_gate(self.root, "T")
        self.assertEqual(outcome, gates.TESTS_NONE_EXECUTED)

    def test_workspace_skip_returns_skipped(self):
        runner = lifecycle.TestRunner(
            self.root,
            [],
            "workspace-skip",
            note="-> packages/a is a member of the workspace at /ws: skipped.",
        )
        out = io.StringIO()
        with mock.patch.object(lifecycle, "resolve_test_runner", return_value=runner), \
                contextlib.redirect_stdout(out):
            outcome = gates.run_test_gate(self.root, "T")
        self.assertEqual(outcome, gates.TESTS_SKIPPED)
        self.assertIn("is a member of the workspace at", out.getvalue())

    def test_gate_attributed_paths_relative_to_runner_root(self):
        from alongkit import session
        ws = make_repo_fixture(prefix="along-ws-runner-", with_docs=False, test=self)
        member = os.path.join(ws, "packages", "a")
        os.makedirs(os.path.join(member, ".along", "ISSUES"), exist_ok=True)
        textio.write_text(
            os.path.join(member, ".along", "ISSUES", "debt--member-task.md"),
            DEBT.replace("add-tests", "member-task"),
        )
        textio.write_text(os.path.join(member, "x.py"), "x = 1\n")
        session.record_plan_approval_event(
            member, "debt--member-task", "approve",
            verify={"tests": "affected", "reason": "workspace member affected"},
        )
        captured = os.path.join(ws, "captured.txt")
        fake_hook = os.path.join(ws, "fake_hook.py")
        textio.write_text(
            fake_hook,
            "import os, shutil\n"
            f"shutil.copyfile(os.environ['ALONG_ATTRIBUTED_FILES'], {captured!r})\n"
            "print('Ran 1 test in 0.001s')\n"
            "print('OK')\n",
        )
        runner = lifecycle.TestRunner(ws, [[sys.executable, fake_hook]], "enclosing-hook")
        with mock.patch.object(lifecycle, "resolve_test_runner", return_value=runner), \
                contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            outcome = gates.run_test_gate(member, "T", slug="debt--member-task", files=["packages/a/x.py"])
        self.assertEqual(outcome, gates.TESTS_PASSED)
        self.assertEqual(textio.read_text(captured).splitlines(), ["packages/a/x.py"])


class TestDocsOnlyChange(unittest.TestCase):
    def test_classification(self):
        self.assertTrue(verify.docs_only_change(".", ["README.md", "docs/a.png", ".along/ISSUES/x.md", "llms.txt"]))
        self.assertFalse(verify.docs_only_change(".", ["README.md", "src/app.ts"]))
        self.assertFalse(verify.docs_only_change(".", [".along/scripts/test.py"]))
        self.assertFalse(verify.docs_only_change(".", []))
        self.assertFalse(verify.docs_only_change(".", ["requirements.txt"]))
        self.assertFalse(verify.docs_only_change(".", ["constraints.txt"]))
        self.assertFalse(verify.docs_only_change(".", ["CMakeLists.txt"]))
        self.assertFalse(verify.is_doc_only_path("requirements.txt"))
        self.assertFalse(verify.is_doc_only_path("constraints.txt"))
        self.assertTrue(verify.is_doc_only_path("llms.txt"))
        self.assertTrue(verify.is_doc_only_path("llms-full.txt"))

    def test_nested_along_paths(self):
        # [bug--wrap-docs-only-test-skip] REQ-2: Any .along/ path segment counts as Along state (except .along/scripts/)
        self.assertTrue(verify.is_doc_only_path("apps/server/.along/ISSUES.md"))
        self.assertTrue(verify.is_doc_only_path("apps/server/.along/config.json"))
        self.assertTrue(verify.is_doc_only_path("packages/webmold/.along"))
        self.assertTrue(verify.is_doc_only_path(".along/ISSUES/x.md"))
        self.assertTrue(verify.is_doc_only_path("./.along/config.json"))
        self.assertFalse(verify.is_doc_only_path("apps/server/.along/scripts/test.py"))
        self.assertFalse(verify.is_doc_only_path("apps/server/.along/scripts"))
        self.assertFalse(verify.is_doc_only_path(".along/scripts/test.py"))
        self.assertFalse(verify.is_doc_only_path(".along/scripts"))
        self.assertFalse(verify.is_doc_only_path("src/app.ts"))

        self.assertTrue(verify.docs_only_change(".", ["apps/server/.along/config.json", "docs/guide.md"]))
        self.assertFalse(verify.docs_only_change(".", ["apps/server/.along/scripts/test.py"]))

        # Exclusions: skills, protocol code, package code are NOT doc-only
        self.assertFalse(verify.is_doc_only_path("skills/along-team/SKILL.md"))
        self.assertTrue(verify.is_doc_only_path("AGENTS.md"))
        self.assertTrue(verify.is_doc_only_path("CLAUDE.md"))
        self.assertFalse(verify.is_doc_only_path("skills/along-init/protocol.md"))
        self.assertFalse(verify.is_doc_only_path("packages/dashboard-ui/README.md"))
        self.assertFalse(verify.is_doc_only_path("scripts/README.md"))
        self.assertTrue(verify.is_doc_only_path("docs/topic--architecture.md"))
        self.assertTrue(verify.is_doc_only_path("README.md"))

    def test_version_only_package_json(self):
        bump = '--- a/package.json\n+++ b/package.json\n@@\n-  "version": "1.0.0",\n+  "version": "1.0.1",\n'
        dep = bump + '+  "left-pad": "1.0.0",\n'
        self.assertTrue(verify.docs_only_change(".", ["package.json", "CHANGELOG.md"], lambda _p: bump))
        self.assertFalse(verify.docs_only_change(".", ["package.json"], lambda _p: dep))


class TestTestInertPaths(_Fixture):
    def test_is_test_inert_path(self):
        globs = verify.TEST_INERT_GLOBS
        self.assertTrue(verify.is_test_inert_path(".vscode/settings.json", globs))
        self.assertTrue(verify.is_test_inert_path(".vscode/tasks.json", globs))
        self.assertTrue(verify.is_test_inert_path(".idea/workspace.xml", globs))
        self.assertTrue(verify.is_test_inert_path("my.code-workspace", globs))
        self.assertTrue(verify.is_test_inert_path("nested/sub/my.code-workspace", globs))
        self.assertTrue(verify.is_test_inert_path(".editorconfig", globs))
        self.assertTrue(verify.is_test_inert_path("sub/.editorconfig", globs))
        self.assertTrue(verify.is_test_inert_path(".claude/settings.local.json", globs))
        self.assertTrue(verify.is_test_inert_path(".codex/config.json", globs))
        self.assertTrue(verify.is_test_inert_path(".cursor/rules.json", globs))
        self.assertTrue(verify.is_test_inert_path("./.vscode/settings.json", globs))

        self.assertFalse(verify.is_test_inert_path("src/app.py", globs))
        self.assertFalse(verify.is_test_inert_path("package.json", globs))
        self.assertFalse(verify.is_test_inert_path("README.md", globs))
        self.assertFalse(verify.is_test_inert_path(".vscode_other/foo", globs))

    def test_test_inert_globs_and_gate_option(self):
        default_globs = verify.test_inert_globs(self.root)
        self.assertEqual(default_globs, list(verify.TEST_INERT_GLOBS))

        gates_yaml = (
            "gates:\n"
            "  - id: test_before_stop\n"
            "    ignore_paths:\n"
            "      - \"build/**\"\n"
            "      - \"   \"\n"
            "      - 42\n"
            "      - \"dist/**\"\n"
        )
        os.makedirs(os.path.join(self.root, ".along", "rules"), exist_ok=True)
        textio.write_text(os.path.join(self.root, ".along", "rules", "gates.yaml"), gates_yaml)

        custom_globs = verify.test_inert_globs(self.root)
        self.assertEqual(custom_globs, list(verify.TEST_INERT_GLOBS) + ["build/**", "dist/**"])
        self.assertTrue(verify.is_test_inert_path("build/out.js", custom_globs))

    def test_docs_only_change_with_inert_paths(self):
        self.assertTrue(verify.docs_only_change(self.root, [".vscode/settings.json", ".claude/settings.local.json"]))
        self.assertTrue(verify.docs_only_change(self.root, [".vscode/settings.json", "docs/topic.md"]))
        self.assertFalse(verify.docs_only_change(self.root, [".vscode/settings.json", "package.json"]))
        self.assertFalse(verify.docs_only_change(self.root, [".vscode/settings.json", "src/app.ts"]))



class TestCommitUnderPolicy(_Fixture):
    def setUp(self):
        super().setUp()
        for args in (["init", "-q"], ["config", "user.email", "t@example.com"], ["config", "user.name", "t"],
                     ["config", "core.autocrlf", "false"]):
            subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True)
        textio.write_text(os.path.join(self.root, "src", "app.js"), "console.log(1);\n")

    def commit(self):
        return subprocess.run([sys.executable, COMMIT, "-i", "add-tests", "-a", "-m", "chore: x"],
                              cwd=self.root, capture_output=True, text=True, encoding="utf-8")

    def test_fixture_a_with_policy_none_commits_without_no_verify(self):
        self.missing_npm_script_hook()
        marker = self.build_hook()
        self.policy(tests="none", reason="prototype", tracked_by="debt--add-tests", checks=["build"])
        res = self.commit()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertTrue(os.path.isfile(marker))

    def test_fixture_a_without_policy_names_the_misconfiguration(self):
        self.missing_npm_script_hook()
        res = self.commit()
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("Test hook misconfigured", res.stderr)
        self.assertIn("verify.tests", res.stderr)
        self.assertNotIn("Fix failing tests", res.stderr)


class TestVerifyPolicyIssueExtension(_Fixture):
    def test_mode_validation(self):
        textio.write_text(
            os.path.join(self.root, ".along", "config.yaml"),
            "version: 1\nverify:\n  scopes:\n    api: ['src/api/**']\n",
        )

        p_req = verify.VerifyPolicy(tests="required", source="issue", issue="test-1")
        self.assertEqual(verify.policy_problems(self.root, p_req), [])

        p_aff_no_reason = verify.VerifyPolicy(tests="affected", source="issue", issue="test-1")
        self.assertIn("needs a non-empty verify.reason", verify.policy_problems(self.root, p_aff_no_reason)[0])

        p_aff = verify.VerifyPolicy(tests="affected", reason="api only", source="issue", issue="test-1")
        self.assertEqual(verify.policy_problems(self.root, p_aff), [])

        p_sc_no_scope = verify.VerifyPolicy(tests="scoped", reason="api", source="issue", issue="test-1")
        self.assertIn("needs verify.scope", verify.policy_problems(self.root, p_sc_no_scope)[0])

        p_sc_bad = verify.VerifyPolicy(tests="scoped", scope="worker", reason="worker", source="issue", issue="test-1")
        self.assertIn("not declared in verify.scopes", verify.policy_problems(self.root, p_sc_bad)[0])

        p_sc_ok = verify.VerifyPolicy(tests="scoped", scope="api", reason="api", source="issue", issue="test-1")
        self.assertEqual(verify.policy_problems(self.root, p_sc_ok), [])

    def test_spike_exemption_from_tracked_by(self):
        p_none = verify.VerifyPolicy(tests="none", reason="spike prototype", source="issue", issue="test-spike")
        problems_feat = verify.policy_problems(self.root, p_none, issue_type="feat")
        self.assertTrue(any("needs verify.tracked_by" in p for p in problems_feat))

        problems_spike = verify.policy_problems(self.root, p_none, issue_type="spike")
        self.assertEqual(problems_spike, [])

    def test_precedence_and_drift_warning(self):
        from alongkit import session
        self.policy(tests="required")

        eff = verify.load_effective_policy(self.root, "debt--add-tests")
        self.assertEqual(eff.tests, "required")
        self.assertEqual(eff.source, "repo")

        session.record_plan_approval_event(
            self.root, "debt--add-tests", "approve",
            verify={"tests": "affected", "reason": "touching tests only"},
        )
        eff_snap = verify.load_effective_policy(self.root, "debt--add-tests")
        self.assertEqual(eff_snap.tests, "affected")
        self.assertEqual(eff_snap.source, "issue")
        self.assertEqual(eff_snap.reason, "touching tests only")

        from alongkit import entities
        entities.update_issue_frontmatter(
            self.root, "add-tests",
            {"verify": {"tests": "none", "reason": "changed"}},
        )
        import io
        from unittest.mock import patch
        with patch("sys.stderr", new_callable=io.StringIO) as mock_err:
            eff_drift = verify.load_effective_policy(self.root, "debt--add-tests")
            err = mock_err.getvalue()
        self.assertIn("[Warning] verify changed after plan approval", err)
        self.assertEqual(eff_drift.tests, "affected")


if __name__ == "__main__":
    unittest.main(verbosity=2)
