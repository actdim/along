#!/usr/bin/env python3
"""
tests/test_parallel_closeout.py - Parallel sessions: attribution, readiness, closeout.

Regression suite for [feat--parallel-session-closeout]: the session event ledger attributes
every edit and test run to the issue a session is bound to (REQ-1, REQ-2), test runs are reused
for an unchanged tree (REQ-8), readiness is computed per issue (REQ-3, REQ-4), a closeout is
approved (REQ-6) and executed (REQ-5), issues can be reopened (REQ-7) and doctor reports stale
state (REQ-9).

All tests use throwaway directories and a cleared session environment.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import hermetic
from alongkit import bootstrap
bootstrap.ensure_deps()

from alongkit import entities, session, textio
from alongkit.hooks import HookEvent, HookEventType
from alongkit.hooks.predicates import record_tool_activity

CLEAN_ENV = {k: v for k, v in os.environ.items() if k not in session.SESSION_ENV_VARS}


def _closeout_issue(root: str, slug: str, status: str = "in-progress", itype: str = "feat",
                    body: str = "") -> str:
    path = os.path.join(root, ".along", "ISSUES", f"{itype}--{slug}.md")
    textio.write_text(path, f"---\nprotocol: along\nslug: {slug}\ntype: {itype}\nstatus: {status}\n"
                            f"priority: medium\ncreated: 2026-10-01\nupdated: 2026-10-01\n---\n\n# {slug}\n{body}",
                      newline="\n")
    return path


def _edit_event(root: str, rel: str, sid: str) -> HookEvent:
    return HookEvent(event_type=HookEventType.POST_TOOL_USE, tool_name="write_to_file",
                     tool_args={"TargetFile": os.path.join(root, rel), "CodeContent": "x = 1\n"},
                     workspace_root=root, runtime="claude", conversation_id=sid)


class LedgerFixture(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, CLEAN_ENV, clear=True)
        self.env.start()
        self.root = hermetic.temp_dir(self, "closeout-test")
        os.makedirs(os.path.join(self.root, ".git"), exist_ok=True)
        os.makedirs(os.path.join(self.root, ".along", "ISSUES"))
        os.makedirs(os.path.join(self.root, ".along", ".session"))
        self.key_a = session.session_key("claude", "sess-a")
        self.key_b = session.session_key("claude", "sess-b")

    def tearDown(self):
        self.env.stop()

    def start(self, slug: str, key: str, body: str = "") -> None:
        _closeout_issue(self.root, slug, body=body)
        session.init_session(self.root, slug)
        session.bind_session(self.root, slug, key=key)

    def edit(self, rel: str, sid: str = "sess-a") -> HookEvent:
        event = _edit_event(self.root, rel, sid)
        record_tool_activity(event, self.root)
        return event


class TestLedger(LedgerFixture):
    """REQ-1, REQ-2 (ADR session-event-ledger-feeds-telemetry)."""

    def test_path_kinds(self):
        self.assertEqual(session.path_kind("src/a.py"), "source")
        self.assertEqual(session.path_kind("docs/topic--x.md"), "docs")
        self.assertEqual(session.path_kind("README.md"), "docs")
        self.assertEqual(session.path_kind(".along/ISSUES/feat--a.md"), "state")
        self.assertEqual(session.path_kind("packages/ui/docs/INDEX.md"), "docs")

    def test_edits_are_attributed_to_the_bound_issue_only(self):
        self.start("alpha", self.key_a)
        self.start("beta", self.key_b)
        event = self.edit("src/a.py")
        self.edit("docs/topic--x.md")
        self.edit(".along/ISSUES/feat--alpha.md")
        self.edit("src/b.py", sid="sess-b")
        self.edit("src/u.py", sid="sess-unbound")
        alpha = session.load_events(self.root, "alpha")
        edits = [(e["path"], e["path_kind"]) for e in alpha if e["kind"] == "edit"]
        self.assertEqual(edits, [("src/a.py", "source"), ("docs/topic--x.md", "docs"),
                                 (".along/ISSUES/feat--alpha.md", "state")])
        self.assertTrue(all(e["schema"] == session.EVENT_SCHEMA and e["session"] == self.key_a for e in alpha))
        self.assertEqual(list(session.attributed_files(self.root, "beta")), ["src/b.py"])
        self.assertEqual(event.ledger_event["path"], "src/a.py")

    def test_test_runs_plans_and_approvals_are_recorded(self):
        self.start("alpha", self.key_a)
        with mock.patch.dict(os.environ, {"ALONG_SESSION_ID": "sess-a", "ALONG_SESSION_RUNTIME": "claude"}):
            session.trace_test_run(self.root, False, "along test")
            session.trace_test_run(self.root, True, "along test")
        session.record_accepted_plan(self.root, self.key_a, "1. plan")
        kinds = [(e["kind"], e["ok"]) for e in session.load_events(self.root, "alpha")]
        self.assertEqual(kinds, [("test", False), ("test", True), ("plan", None), ("approve", None)])

    def test_compaction_drops_oldest_edits_first(self):
        self.start("alpha", self.key_a)
        with mock.patch.object(session, "EVENTS_MAX", 4), mock.patch.object(session, "_EVENTS_COMPACT_BYTES", 0):
            session.append_event(self.root, "alpha", self.key_a, "test", ok=True)
            for i in range(5):
                session.append_event(self.root, "alpha", self.key_a, "edit", f"src/{i}.py")
        events = session.load_events(self.root, "alpha")
        self.assertEqual(len(events), 4)
        self.assertEqual(events[0]["kind"], "test")
        self.assertEqual([e["path"] for e in events[1:]], ["src/2.py", "src/3.py", "src/4.py"])

    def test_failed_write_is_reported(self):
        self.start("alpha", self.key_a)
        with mock.patch("builtins.open", side_effect=OSError("disk full")):
            self.assertIsNone(session.append_event(self.root, "alpha", self.key_a, "edit", "src/a.py"))
        errors = session.ledger_errors(self.root)
        self.assertEqual(errors["alpha"]["count"], 1)
        self.assertIn("disk full", errors["alpha"]["last_error"])

    def test_record_keeps_attributed_files(self):
        """Attribution moves to the log's `files:` front matter [debt--entity-model-slimming]."""
        from alongkit import closeout, entities, frontmatter, lifecycle, transaction
        self.start("alpha", self.key_a)
        self.edit("src/a.py")
        self.edit("src/a.py")
        rendered = session.render_blackboard_markdown(self.root, "alpha")
        self.assertNotIn("### Attributed Files", rendered)
        tx = transaction.FileTransaction(self.root, label="test-record")
        log = lifecycle.write_session_record(self.root, tx, "alpha", today=entities.today_iso())
        tx.commit()
        fm, _body = frontmatter.parse(textio.read_text(log))
        self.assertEqual(fm["files"], ["src/a.py"])
        self.assertEqual(closeout._session_log_files(textio.read_text(log)),
                         {"src/a.py": {"path_kind": "source"}})

    def test_legacy_attributed_files_table_is_still_read(self):
        from alongkit import closeout
        legacy = ("---\nprotocol: along\nslug: alpha\n---\n\n## Blackboard Record\n\n"
                  "### Attributed Files\n\n| Path | Kind | Edits | Last edit | Sessions |\n"
                  "| --- | --- | --- | --- | --- |\n| `src/old.py` | source | 1 | t | s |\n")
        self.assertEqual(closeout._session_log_files(legacy), {"src/old.py": {"path_kind": "source"}})

    def test_unknown_lines_and_old_records_are_tolerated(self):
        self.start("alpha", self.key_a)
        textio.write_text(session.events_path(self.root, "alpha"),
                          'not json\n{"kind":"edit","path":"src/a.py"}\n', newline="\n")
        events = session.load_events(self.root, "alpha")
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["schema"], 1)

    def test_telemetry_projection_uses_conventions(self):
        from alongkit.telemetry import conventions
        attrs = conventions.ledger_event_attributes({"schema": 1, "session": "k", "slug": "alpha", "kind": "edit",
                                                     "path": "src/a.py", "path_kind": "source", "ok": None})
        self.assertEqual(attrs[conventions.ALONG_ISSUE_SLUG], "alpha")
        self.assertEqual(attrs[conventions.ALONG_EVENT_PATH_KIND], "source")
        self.assertNotIn(conventions.ALONG_EVENT_OK, attrs)


def _co_git(root: str, *args: str) -> str:
    import subprocess
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8",
                          check=True).stdout


def _co_put(root: str, rel: str, text: str) -> None:
    textio.write_text(os.path.join(root, *rel.split("/")), text, newline="\n")


COUNTING_TEST_HOOK = (
    "#!/usr/bin/env python3\n# Status: verified\nimport os\n"
    "path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'runs.txt')\n"
    "with open(path, 'a') as f:\n    f.write('run\\n')\n"
    "raise SystemExit(1 if os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), "
    "'..', '..', 'FAIL')) else 0)\n"
)


class GitFixture(unittest.TestCase):
    """A real git repository with an Along context and a counting test hook."""

    def setUp(self):
        self.env = mock.patch.dict(os.environ, CLEAN_ENV, clear=True)
        self.env.start()
        self.root = hermetic.temp_dir(self, "closeout-git")
        _co_git(self.root, "init", "-q")
        _co_git(self.root, "config", "user.email", "t@example.com")
        _co_git(self.root, "config", "user.name", "T")
        _co_put(self.root, ".gitignore", "ignored.txt\n.along/.session/\n.along/diagnostics/\n")
        _co_put(self.root, ".along/ISSUES.md", "# Active Issues\n")
        _co_put(self.root, ".along/scripts/test.py", COUNTING_TEST_HOOK)
        _co_put(self.root, "src/a.py", "a = 1\n")
        _co_put(self.root, "docs/INDEX.md", "# Index\n")
        _co_git(self.root, "add", "-A")
        _co_git(self.root, "commit", "-q", "-m", "init")

    def tearDown(self):
        self.env.stop()

    def runs(self) -> int:
        path = os.path.join(self.root, ".along", "runs.txt")
        return len(textio.read_text(path).splitlines()) if os.path.isfile(path) else 0


class TestTestRunReuse(GitFixture):
    """REQ-8: one test run per completion."""

    def test_tree_hash_ignores_state_and_projections_only(self):
        from alongkit import testruns
        base = testruns.tree_hash(self.root)
        self.assertTrue(base)
        _co_put(self.root, ".along/ISSUES.md", "# Active Issues\n- changed\n")
        _co_put(self.root, "docs/INDEX.md", "# Index\n- regenerated\n")
        _co_put(self.root, "llms.txt", "x\n")
        _co_put(self.root, "ignored.txt", "x\n")
        self.assertEqual(testruns.tree_hash(self.root), base)
        _co_put(self.root, "src/new.py", "b = 2\n")
        self.assertNotEqual(testruns.tree_hash(self.root), base, "untracked source counts")
        os.remove(os.path.join(self.root, "src", "new.py"))
        _co_put(self.root, ".along/scripts/test.py", COUNTING_TEST_HOOK + "# changed\n")
        self.assertNotEqual(testruns.tree_hash(self.root), base, "the test hook counts")

    def test_gate_reuses_a_green_run_on_the_same_tree(self):
        from alongkit import gates
        self.assertTrue(gates.run_repository_tests(self.root, "Wrap Quality Gate"))
        _co_put(self.root, ".along/ISSUES.md", "# Active Issues\n- wrapped\n")
        self.assertTrue(gates.run_repository_tests(self.root, "Pre-Commit Quality Gate"))
        self.assertEqual(self.runs(), 1)
        _co_put(self.root, "src/a.py", "a = 2\n")
        self.assertTrue(gates.run_repository_tests(self.root, "Pre-Commit Quality Gate"))
        self.assertEqual(self.runs(), 2)

    def test_a_red_run_is_never_reused(self):
        from alongkit import gates
        _co_put(self.root, "FAIL", "1\n")
        self.assertFalse(gates.run_repository_tests(self.root, "Wrap Quality Gate"))
        self.assertFalse(gates.run_repository_tests(self.root, "Wrap Quality Gate"))
        self.assertEqual(self.runs(), 2)

    def test_inert_file_does_not_change_tree_hash(self):
        from alongkit import testruns
        base = testruns.tree_hash(self.root)
        self.assertTrue(base)
        _co_put(self.root, ".vscode/settings.json", "{\"test\": 1}\n")
        _co_put(self.root, ".claude/settings.local.json", "{\"test\": 2}\n")
        _co_put(self.root, "sub/.editorconfig", "root = true\n")
        self.assertEqual(testruns.tree_hash(self.root), base)

    def test_head_tree_hash_equals_tree_hash_on_clean_repo(self):
        from alongkit import testruns
        head = testruns.head_tree_hash(self.root)
        tree = testruns.tree_hash(self.root)
        self.assertIsNotNone(head)
        self.assertEqual(head, tree)

    def test_scoped_run_not_reused_for_full_request(self):
        from alongkit import testruns
        tree = testruns.tree_hash(self.root)
        testruns.record_run(self.root, True, tree, "test", mode="scoped", scope="api")
        self.assertIsNone(testruns.green_run_for(self.root, tree, mode="full"))

    def test_full_run_reused_for_scoped_request(self):
        from alongkit import testruns
        tree = testruns.tree_hash(self.root)
        testruns.record_run(self.root, True, tree, "test", mode="full")
        run = testruns.green_run_for(self.root, tree, mode="scoped", scope="api")
        self.assertIsNotNone(run)
        self.assertTrue(run.get("ok"))

    def test_legacy_record_counts_as_full(self):
        from alongkit import testruns
        tree = testruns.tree_hash(self.root)
        # Manually append legacy record without mode/scope
        runs = testruns.load_runs(self.root)
        runs.append({"tree_hash": tree, "ok": True, "source": "legacy"})
        runs_file = os.path.join(self.root, ".along", "diagnostics", "test_runs.json")
        textio.write_text(runs_file, json.dumps(runs) + "\n")
        self.assertIsNotNone(testruns.green_run_for(self.root, tree, mode="full"))
        self.assertIsNotNone(testruns.green_run_for(self.root, tree, mode="scoped", scope="api"))

    def test_scoped_api_not_reused_for_scoped_web(self):
        from alongkit import testruns
        tree = testruns.tree_hash(self.root)
        testruns.record_run(self.root, True, tree, "test", mode="scoped", scope="api")
        self.assertIsNone(testruns.green_run_for(self.root, tree, mode="scoped", scope="web"))

    def test_head_tree_hash_none_without_commits(self):
        from alongkit import testruns
        empty_git = hermetic.temp_dir(self, "empty-git")
        _co_git(empty_git, "init", "-q")
        self.assertIsNone(testruns.head_tree_hash(empty_git))

    def test_baseline_note_states(self):
        from alongkit import testruns
        # 1. No run recorded
        note = testruns.baseline_note(self.root)
        self.assertIn("No recorded run at HEAD", note)

        head_tree = testruns.head_tree_hash(self.root)

        # 2. Green run recorded at HEAD
        testruns.record_run(self.root, True, head_tree, "test.py")
        note = testruns.baseline_note(self.root)
        self.assertIn("The suite passed at HEAD", note)

        # 3. Red run recorded at HEAD
        testruns.record_run(self.root, False, head_tree, "test.py")
        note = testruns.baseline_note(self.root)
        self.assertIn("The suite already failed at HEAD", note)

    def test_run_test_gate_prints_baseline_on_failure(self):
        import io
        from contextlib import redirect_stderr
        from alongkit import gates
        _co_put(self.root, "FAIL", "1\n")
        buf = io.StringIO()
        with redirect_stderr(buf):
            outcome = gates.run_test_gate(self.root, "Quality Gate")
        self.assertEqual(outcome, gates.TESTS_FAILED)
        self.assertIn("[Baseline]", buf.getvalue())



AC_DONE = "\n## Acceptance Criteria\n- [x] works\n- [x] tested\n"
AC_OPEN = "\n## Acceptance Criteria\n- [x] works\n- [ ] tested\n\n## Notes\n- [ ] not a criterion\n"


class CloseoutFixture(GitFixture):
    """Git fixture with two sessions working on two issues."""

    def setUp(self):
        super().setUp()
        self.key_a = session.session_key("claude", "sess-a")
        self.key_b = session.session_key("claude", "sess-b")

    def start(self, slug: str, sid: str, body: str = AC_DONE, plan: bool = True, approved: bool = True) -> None:
        _closeout_issue(self.root, slug, body=body)
        session.init_session(self.root, slug)
        key = session.session_key("claude", sid)
        session.bind_session(self.root, slug, key=key)
        if plan:
            session.record_plan(self.root, slug, "1. plan", "test", key=key)
            if approved:
                session.update_state(self.root, slug, plan_approved=True)

    def edit(self, rel: str, sid: str, text: str = "x = 1\n") -> None:
        _co_put(self.root, rel, text)
        record_tool_activity(_edit_event(self.root, rel, sid), self.root)

    def ran_tests(self, sid: str, ok: bool = True) -> None:
        with mock.patch.dict(os.environ, {"ALONG_SESSION_ID": sid, "ALONG_SESSION_RUNTIME": "claude"}):
            session.trace_test_run(self.root, ok, "along test")

    def status(self):
        from alongkit import closeout
        return closeout.closeout_status(self.root)

    def item(self, status, key):
        return next(i for i in status["items"] if i["key"] == key)


class TestAcceptanceCriteria(unittest.TestCase):
    def test_only_the_section_counts(self):
        from alongkit import entities
        self.assertEqual(entities.acceptance_criteria(AC_OPEN), (1, 2))
        self.assertEqual(entities.acceptance_criteria(AC_DONE), (2, 2))
        self.assertEqual(entities.acceptance_criteria("# x\n- [ ] free\n"), (0, 0))
        fenced = "## Acceptance Criteria\n```markdown\n- [ ] example\n```\n- [X] real\n"
        self.assertEqual(entities.acceptance_criteria(fenced), (1, 1))


class TestReadiness(CloseoutFixture):
    """REQ-3, REQ-4."""

    def test_two_sessions_exclusive_shared_and_unattributed(self):
        self.start("alpha", "sess-a")
        self.start("beta", "sess-b")
        self.edit("src/alpha.py", "sess-a")
        self.edit("src/shared.py", "sess-a")
        self.edit("src/beta.py", "sess-b")
        self.edit("src/shared.py", "sess-b", "y = 2\n")
        _co_put(self.root, "src/unrelated.py", "z = 3\n")
        self.ran_tests("sess-a")
        self.ran_tests("sess-b")
        status = self.status()
        alpha, beta = self.item(status, "feat--alpha"), self.item(status, "feat--beta")
        self.assertEqual(alpha["verdict"], "ready", alpha["reasons"])
        self.assertEqual(beta["verdict"], "ready", beta["reasons"])
        self.assertEqual(alpha["files"]["src/shared.py"]["shared_with"], ["feat--beta"])
        self.assertEqual(alpha["files"]["src/alpha.py"]["shared_with"], [])
        self.assertEqual(alpha["changed_files"], ["src/alpha.py", "src/shared.py"])
        self.assertIn("src/unrelated.py", status["repository"]["unattributed"])
        self.assertNotIn("src/shared.py", status["repository"]["unattributed"])
        self.assertEqual(alpha["sessions"][0]["key"], self.key_a)

    def test_short_and_long_path_mismatch_resolved(self):
        self.start("alpha", "sess-a")
        self.edit("src/alpha.py", "sess-a")
        self.ran_tests("sess-a")
        from alongkit import closeout
        canonical_top = os.path.realpath(self.root)
        simulated_short_root = os.path.join(os.path.dirname(self.root), "SHORT~1")

        orig_realpath = os.path.realpath

        def fake_realpath(p):
            norm = os.path.normpath(str(p))
            if norm == os.path.normpath(simulated_short_root) or norm.startswith(os.path.normpath(simulated_short_root) + os.sep):
                tail = os.path.relpath(norm, simulated_short_root)
                target = canonical_top if tail == "." else os.path.join(canonical_top, tail)
                return orig_realpath(target)
            return orig_realpath(p)

        with mock.patch("os.path.realpath", side_effect=fake_realpath):
            status = closeout.closeout_status(simulated_short_root)
            alpha = self.item(status, "feat--alpha")
            self.assertEqual(alpha["verdict"], "ready")
            self.assertIn("src/alpha.py", alpha["files"])
            self.assertEqual(alpha["files"]["src/alpha.py"]["shared_with"], [])

    def test_windows_short_path_compatibility(self):
        if sys.platform != "win32":
            return
        import ctypes
        buf = ctypes.create_unicode_buffer(500)
        res = ctypes.windll.kernel32.GetShortPathNameW(self.root, buf, 500)
        short_root = buf.value if res else self.root
        self.start("alpha", "sess-a")
        self.edit("src/alpha.py", "sess-a")
        self.ran_tests("sess-a")
        from alongkit import closeout
        status = closeout.closeout_status(short_root)
        alpha = self.item(status, "feat--alpha")
        self.assertEqual(alpha["verdict"], "ready")
        self.assertIn("src/alpha.py", alpha["files"])

    def test_blockers(self):
        self.start("alpha", "sess-a", body=AC_OPEN)
        self.start("beta", "sess-b", plan=False)
        self.edit("src/alpha.py", "sess-a")
        self.ran_tests("sess-b", ok=False)
        status = self.status()
        alpha, beta = self.item(status, "feat--alpha"), self.item(status, "feat--beta")
        self.assertIn("no test run after the last edit", alpha["reasons"])
        self.assertIn("acceptance criteria 1/2 ticked", alpha["reasons"])
        self.assertIn("no plan recorded", beta["reasons"])
        self.assertIn("last test run failed", beta["reasons"])

    def test_unapproved_plan_blocks(self):
        # [bug--wrap-ignores-plan-approval] REQ-3
        self.start("alpha", "sess-a", approved=False)
        alpha = self.item(self.status(), "feat--alpha")
        self.assertEqual(alpha["verdict"], "blocked")
        self.assertIn("plan not approved", alpha["reasons"])
        self.assertTrue(alpha["plan_recorded"])
        self.assertFalse(alpha["plan_approved"])

    def test_test_before_the_last_edit_does_not_count(self):
        self.start("alpha", "sess-a")
        self.ran_tests("sess-a")
        self.edit("src/alpha.py", "sess-a")
        self.assertIn("no test run after the last edit", self.item(self.status(), "feat--alpha")["reasons"])

    def test_ledger_error_blocks(self):
        self.start("alpha", "sess-a")
        with mock.patch("builtins.open", side_effect=OSError("denied")):
            session.append_event(self.root, "alpha", self.key_a, "edit", "src/a.py")
        self.assertTrue(any("ledger write failed" in r for r in self.item(self.status(), "feat--alpha")["reasons"]))

    def test_repository_state(self):
        _co_put(self.root, "src/a.py", "<<<<<<< ours\na = 1\n=======\na = 2\n>>>>>>> theirs\n")
        _co_put(self.root, "src/staged.py", "s = 1\n")
        _co_git(self.root, "add", "src/staged.py")
        _co_put(self.root, os.path.join(".git", "MERGE_HEAD"), "0" * 40 + "\n")
        rep = self.status()["repository"]
        self.assertEqual(rep["conflicts"], ["src/a.py"])
        self.assertEqual(rep["staged"], ["src/staged.py"])
        self.assertEqual(rep["operation"], "merge")

    def test_session_list_cli(self):
        from alongkit import proc
        self.start("alpha", "sess-a")
        exe = os.path.join(SCRIPTS_DIR, "along_exec.py")
        text = proc.run_capture([sys.executable, exe, "session", "list"], cwd=self.root)
        self.assertTrue(text.ok, text.stderr)
        self.assertIn("feat--alpha [ready]", text.stdout)
        data = proc.run_capture([sys.executable, exe, "session", "list", "--json"], cwd=self.root)
        self.assertEqual(json.loads(data.stdout)["items"][0]["key"], "feat--alpha")


class TestCloseoutPlan(unittest.TestCase):
    """REQ-5.4: commit grouping by attribution."""

    def test_groups(self):
        from alongkit import closeout

        def item(key, files, verdict="ready"):
            return {"key": key, "changed_files": files, "verdict": verdict}
        status = {"repository": {"unattributed": ["src/other.py"]}, "items": [
            item("feat--a", ["src/a.py", "src/shared.py", "src/ab_c.py"]),
            item("feat--b", ["src/b.py", "src/shared.py", "src/ab_c.py"]),
            item("feat--c", ["src/ab_c.py", "src/c.py"], verdict="blocked"),
            item("feat--d", []),
        ]}
        plan = closeout.plan_closeout(status, ["feat--a", "feat--b", "feat--d"])
        groups = {tuple(g["keys"]): g["files"] for g in plan["groups"]}
        self.assertEqual(groups[("feat--a",)], ["src/a.py"])
        self.assertEqual(groups[("feat--b",)], ["src/b.py"])
        self.assertEqual(groups[("feat--d",)], [])
        self.assertEqual(groups[("feat--a", "feat--b")], ["src/shared.py"])
        self.assertEqual([g["keys"] for g in plan["groups"]][-1], ["feat--a", "feat--b"], "shared commits last")
        self.assertEqual(plan["held"], [{"path": "src/ab_c.py", "with": ["feat--c"]}])
        self.assertEqual(plan["unattributed"], ["src/other.py"])

    def test_commit_messages(self):
        from alongkit import closeout
        self.assertEqual(closeout._commit_message(["bug--a"], {"bug--a": "Fix A"}), "fix: Fix A (refs #a)")
        self.assertIn("(refs #a) (refs #b)", closeout._commit_message(["feat--a", "feat--b"], {}))


def _run_exec(root: str, args, sid: str = None):
    from alongkit import proc
    env = dict(os.environ)
    if sid:
        env.update({"ALONG_SESSION_ID": sid, "ALONG_SESSION_RUNTIME": "claude"})
    return proc.run_capture([sys.executable, os.path.join(SCRIPTS_DIR, "along_exec.py"), *args],
                            cwd=root, env=env)


class TestCloseoutApproval(LedgerFixture):
    """REQ-6."""

    def gate(self, cmd: str, sid: str = "fresh"):
        from alongkit.hooks.predicates import check_mutation_authorization
        event = HookEvent(event_type=HookEventType.PRE_TOOL_USE, tool_name="run_command",
                          tool_args={"CommandLine": cmd}, workspace_root=self.root, runtime="claude",
                          conversation_id=sid)
        return check_mutation_authorization(event, self.root, options={"enforce_unbound": True})

    def test_commits_are_not_held_and_closeout_approval_is_no_plan_approval(self):
        # [debt--gate-simplification]: shell commands, commits included, are never held up front.
        fresh = session.session_key("claude", "fresh")
        self.assertIsNone(self.gate('along commit "x" -i alpha --paths a.py'))
        session.record_closeout_approval(self.root, fresh, ["alpha", "beta"])
        from alongkit.hooks.predicates import check_mutation_authorization
        edit = HookEvent(event_type=HookEventType.PRE_TOOL_USE, tool_name="write_to_file",
                         tool_args={"TargetFile": "src/a.py", "CodeContent": "x\n"}, workspace_root=self.root,
                         runtime="claude", conversation_id="fresh")
        self.assertIsNotNone(check_mutation_authorization(edit, self.root, options={"enforce_unbound": True}),
                             "a closeout approval is not a plan approval")

    def test_consumed_and_expiring(self):
        from datetime import datetime, timedelta, timezone
        fresh = session.session_key("claude", "fresh")
        session.record_closeout_approval(self.root, fresh, ["alpha", "beta"])
        later = datetime.now(timezone.utc) + timedelta(hours=session.BINDING_MAX_AGE_HOURS + 1)
        self.assertEqual(session.closeout_approved(self.root, fresh, now=later), [])
        session.consume_closeout_approval(self.root, fresh, ["alpha"])
        self.assertEqual(session.closeout_approved(self.root, fresh), ["beta"])
        session.consume_closeout_approval(self.root, fresh, ["beta"])
        self.assertIsNone(session.load_binding(self.root, fresh), "an empty binding is removed")

    def test_token_consumption_keeps_a_closeout_binding(self):
        session.save_binding(self.root, self.key_a, {"slug": None, "completed": [
            {"slug": "alpha", "approved_at": None, "wrapped_at": session._utc_now_iso()}]})
        session.record_closeout_approval(self.root, self.key_a, ["beta"])
        session.consume_completion_token(self.root, self.key_a, "alpha")
        self.assertEqual(session.closeout_approved(self.root, self.key_a), ["beta"])

    def test_cli(self):
        res = _run_exec(self.root, ["plan", "approve", "--closeout", "feat--alpha", "beta"], sid="cli")
        self.assertTrue(res.ok, res.stderr)
        self.assertEqual(session.closeout_approved(self.root, session.session_key("claude", "cli")), ["alpha", "beta"])
        empty = _run_exec(self.root, ["plan", "approve", "--closeout", "--ready"], sid="cli")
        self.assertEqual(empty.returncode, 2)


class TestReopenAndDoctor(unittest.TestCase):
    """REQ-7, REQ-9."""

    def setUp(self):
        self.env = mock.patch.dict(os.environ, CLEAN_ENV, clear=True)
        self.env.start()
        self.root = hermetic.make_repo_fixture(test=self)

    def tearDown(self):
        self.env.stop()

    def test_reopen_round_trip(self):
        from alongkit import entities, frontmatter
        slug = "fixture-sample-task"
        self.assertTrue(_run_exec(self.root, ["issue", "done", slug, "--status", "superseded",
                                              "--superseded-by", "task--x"]).ok)
        res = _run_exec(self.root, ["issue", "reopen", slug])
        self.assertTrue(res.ok, res.stderr)
        issue = entities.find_issue_by_slug(self.root, slug)
        self.assertEqual(issue["status"], "open")
        self.assertNotIn("done", os.path.normpath(issue["file_path"]).split(os.sep))
        fm, _body = frontmatter.parse(textio.read_text(issue["file_path"]))
        self.assertNotIn("completed", fm)
        self.assertNotIn("superseded_by", fm)
        self.assertIn(f"{slug}", textio.read_text(os.path.join(self.root, ".along", "ISSUES.md")))
        again = _run_exec(self.root, ["issue", "reopen", slug])
        self.assertEqual(again.returncode, 1)

    def test_doctor_reports_stale_bindings_and_unbound_work(self):
        slug = "fixture-sample-task"
        self.assertTrue(_run_exec(self.root, ["issue", "update", slug, "--status", "in-progress"]).ok)
        key = session.session_key("claude", "old")
        session.save_binding(self.root, key, {"slug": "gone"})
        res = _run_exec(self.root, ["doctor"])
        self.assertIn("stale session binding(s)", res.stdout)
        self.assertIn(f"issue(s) in progress with no session bound: {slug}", res.stdout)

    def test_unattributed_changes_grouped_by_done_issue_and_doctor_reports(self):
        """[bug--wrapped-work-left-uncommitted] REQ-2: group uncommitted changes by done issue."""
        from alongkit import closeout, lifecycle, proc
        proc.run_capture(["git", "init", "-q"], cwd=self.root)
        proc.run_capture(["git", "config", "user.email", "t@example.com"], cwd=self.root)
        proc.run_capture(["git", "config", "user.name", "T"], cwd=self.root)
        proc.run_capture(["git", "add", "-A"], cwd=self.root)
        proc.run_capture(["git", "commit", "-q", "-m", "init"], cwd=self.root)

        slug = "fixture-sample-task"
        session.init_session(self.root, slug)
        session.record_plan(self.root, slug, "1. Plan", "test")
        session.update_state(self.root, slug, plan_approved=True)
        session.append_event(self.root, slug, "sess-1", "edit", "src/work.py")
        os.makedirs(os.path.join(self.root, "src"), exist_ok=True)
        textio.write_text(os.path.join(self.root, "src", "work.py"), "code = 1\n")
        textio.write_text(os.path.join(self.root, "src", "unrelated.py"), "u = 2\n")

        code = lifecycle.execute_wrap(self.root, slug, status="done", no_verify=True, decisions=[], no_commit=True)
        self.assertEqual(code, 0)

        status = closeout.closeout_status(self.root)
        rep = status["repository"]
        self.assertIn("task--fixture-sample-task", rep["wrapped"])
        self.assertIn("src/work.py", rep["wrapped"]["task--fixture-sample-task"])
        self.assertNotIn("src/work.py", rep["unattributed"])
        self.assertIn("src/unrelated.py", rep["unattributed"])

        formatted = closeout.format_closeout_status(status)
        self.assertIn("Uncommitted changes from wrapped issue(s):", formatted)
        self.assertIn("task--fixture-sample-task", formatted)
        self.assertIn("src/work.py", formatted)

        doc_res = _run_exec(self.root, ["doctor"])
        self.assertIn("uncommitted file(s) belong to wrapped issue(s):", doc_res.stdout)
        self.assertIn("task--fixture-sample-task", doc_res.stdout)
        self.assertIn("src/work.py", doc_res.stdout)
        self.assertIn(f"along commit -i {slug} --paths", doc_res.stdout)


class TestCloseoutScenario(unittest.TestCase):
    """Two sessions, two issues, one shared file, one unrelated change, one issue not ready:
    one closeout closes both ready issues, commits by attribution, pushes once."""

    def setUp(self):
        self.env = mock.patch.dict(os.environ, CLEAN_ENV, clear=True)
        self.env.start()
        self.root = hermetic.make_repo_fixture(prefix="along-test-closeout-scenario-", test=self)
        self.remote = hermetic.temp_dir(self, "closeout-remote")
        _co_git(self.remote, "init", "-q", "--bare")
        _co_git(self.root, "init", "-q")
        _co_git(self.root, "config", "user.email", "t@example.com")
        _co_git(self.root, "config", "user.name", "T")
        _co_put(self.root, ".gitignore", ".along/.session/\n.along/artifacts/\n")
        _co_put(self.root, ".along/scripts/test.py", COUNTING_TEST_HOOK)
        _co_put(self.root, ".along/.gitignore", "runs.txt\n")
        _co_put(self.root, "src/shared.py", "s = 0\n")
        _co_git(self.root, "add", "-A")
        _co_git(self.root, "commit", "-q", "-m", "init")
        _co_git(self.root, "remote", "add", "origin", self.remote)
        _co_git(self.root, "push", "-q", "-u", "origin", "HEAD")
        self.base = _co_git(self.root, "rev-parse", "HEAD").strip()
        self.work("alpha", "sess-a", ["src/alpha.py", "src/shared.py"])
        self.work("beta", "sess-b", ["src/beta.py", "src/shared.py"])
        self.work("gamma", "sess-c", ["src/gamma.py"], body=AC_OPEN)
        _co_put(self.root, "src/unrelated.py", "u = 1\n")
        self.closer = session.session_key("claude", "closer")

    def tearDown(self):
        self.env.stop()

    def work(self, slug: str, sid: str, files, body: str = AC_DONE) -> None:
        key = session.session_key("claude", sid)
        _closeout_issue(self.root, slug, body=body)
        session.init_session(self.root, slug)
        session.bind_session(self.root, slug, key=key)
        session.record_plan(self.root, slug, f"1. implement {slug}", "test", key=key)
        session.update_state(self.root, slug, plan_approved=True)
        for rel in files:
            path = os.path.join(self.root, *rel.split("/"))
            old = textio.read_text(path) if os.path.isfile(path) else ""
            _co_put(self.root, rel, old + f"# {slug}\n")
            record_tool_activity(_edit_event(self.root, rel, sid), self.root)
        with mock.patch.dict(os.environ, {"ALONG_SESSION_ID": sid, "ALONG_SESSION_RUNTIME": "claude"}):
            session.trace_test_run(self.root, True, "along test")

    def close(self, **kwargs) -> int:
        from alongkit import closeout
        return closeout.run_closeout(self.root, session_key=self.closer, **kwargs)

    def commits(self):
        """(subject, {paths}) of the commits after the fixture's base, oldest first."""
        out = []
        for sha in _co_git(self.root, "rev-list", "--reverse", f"{self.base}..HEAD").split():
            subject = _co_git(self.root, "log", "-1", "--format=%s", sha).strip()
            names = _co_git(self.root, "show", "--name-only", "--format=", sha).split()
            out.append((subject, set(names)))
        return out

    def runs(self) -> int:
        path = os.path.join(self.root, ".along", "runs.txt")
        return len(textio.read_text(path).splitlines()) if os.path.isfile(path) else 0

    def test_full_closeout(self):
        from alongkit import entities
        session.record_closeout_approval(self.root, self.closer, ["alpha", "beta"])
        self.assertEqual(self.close(ready=True, push=True), 0)
        commits = self.commits()
        subjects = [s for s, _ in commits]
        self.assertEqual(len(commits), 4, subjects)
        alpha, beta, shared, projections = commits
        self.assertIn("src/alpha.py", alpha[1])
        self.assertIn(".along/ISSUES/done/" + entities.today_iso()[:7].replace("-", "/") + "/feat--alpha.md", alpha[1])
        self.assertTrue(any(p.startswith(".along/SESSIONS/") for p in alpha[1]))
        self.assertIn("(refs #alpha)", alpha[0])
        self.assertIn("src/beta.py", beta[1])
        self.assertEqual(shared[1], {"src/shared.py"})
        self.assertIn("(refs #alpha) (refs #beta)", shared[0])
        self.assertIn(".along/ISSUES.md", projections[1])
        status = _co_git(self.root, "status", "--porcelain", "-uall")
        self.assertIn("src/unrelated.py", status)
        self.assertIn("src/gamma.py", status)
        self.assertEqual(entities.find_issue_by_slug(self.root, "gamma")["status"], "in-progress")
        self.assertEqual(entities.find_issue_by_slug(self.root, "alpha")["status"], "done")
        self.assertEqual(_co_git(self.remote, "rev-parse", "HEAD").strip(),
                         _co_git(self.root, "rev-parse", "HEAD").strip(), "pushed once at the end")
        self.assertEqual(self.runs(), 1, "one test run for the whole closeout")
        self.assertIn("docs/topic--architecture.md", projections[1], "KB provenance the wraps rewrote")
        self.assertEqual(session.closeout_approved(self.root, self.closer), [], "approval consumed")
        log = textio.read_text(os.path.join(self.root, ".along", "SESSIONS", entities.today_iso()[:4],
                                            f"{entities.today_iso()}--alpha.md"))
        from alongkit import frontmatter
        fm, _body = frontmatter.parse(log)
        self.assertIn("src/shared.py", fm["files"])
        self.assertNotIn("### Attributed Files", log)

    def test_resume_after_a_failed_commit(self):
        from alongkit import closeout
        session.record_closeout_approval(self.root, self.closer, ["alpha", "beta"])
        real = closeout._commit
        calls = {"n": 0}

        def flaky(*args, **kwargs):
            calls["n"] += 1
            return 1 if calls["n"] == 2 else real(*args, **kwargs)
        with mock.patch.object(closeout, "_commit", side_effect=flaky):
            self.assertEqual(self.close(ready=True), 1)
        self.assertTrue(os.path.isfile(closeout.run_file(self.root)))
        self.assertEqual(self.close(), 0, "a re-run continues")
        self.assertEqual(len(self.commits()), 4)
        history = textio.read_text(os.path.join(self.root, ".along", "HISTORY.md"))
        self.assertEqual(history.count(" - alpha - "), 1, "no issue wrapped twice")
        self.assertFalse(os.path.isfile(closeout.run_file(self.root)))

    def test_red_tests_touch_nothing(self):
        from alongkit import entities
        session.record_closeout_approval(self.root, self.closer, ["alpha", "beta"])
        _co_put(self.root, "FAIL", "1\n")
        self.assertEqual(self.close(ready=True), 1)
        self.assertEqual(self.commits(), [])
        self.assertEqual(entities.find_issue_by_slug(self.root, "alpha")["status"], "in-progress")

    def test_without_approval_nothing_happens(self):
        self.assertEqual(self.close(ready=True), 2)
        self.assertEqual(self.commits(), [])
        session.record_closeout_approval(self.root, self.closer, ["alpha"])
        self.assertEqual(self.close(keys=["alpha", "beta"]), 2, "every closed issue must be approved")

    def test_named_not_ready_issue_is_left_untouched(self):
        session.record_closeout_approval(self.root, self.closer, ["alpha", "gamma"])
        self.assertEqual(self.close(keys=["alpha", "gamma"]), 0)
        subjects = [s for s, _ in self.commits()]
        self.assertTrue(all("gamma" not in s for s in subjects), subjects)
        status = _co_git(self.root, "status", "--porcelain", "-uall")
        self.assertIn("src/shared.py", status, "shared with beta, which is not closed now: held back")

    def test_a_source_change_during_the_wraps_is_tested_again(self):
        from alongkit import lifecycle
        session.record_closeout_approval(self.root, self.closer, ["alpha", "beta"])
        real = lifecycle.execute_wrap

        def wrap_while_someone_edits(*args, **kwargs):
            _co_put(self.root, "src/gamma.py", "edited during the closeout\n")
            return real(*args, **kwargs)
        with mock.patch.object(lifecycle, "execute_wrap", side_effect=wrap_while_someone_edits):
            self.assertEqual(self.close(ready=True), 0)
        self.assertEqual(self.runs(), 2, "the green run is not carried over a source change")
        self.assertTrue(all("src/gamma.py" not in files for _s, files in self.commits()))

    def test_dry_run_writes_nothing(self):
        from alongkit import closeout
        before = _co_git(self.root, "status", "--porcelain", "-uall")
        self.assertEqual(self.close(ready=True, dry_run=True), 0)
        self.assertEqual(_co_git(self.root, "status", "--porcelain", "-uall"), before)
        self.assertFalse(os.path.isfile(closeout.run_file(self.root)))

    def test_closeout_wrapped_issue_commits_attributed_files(self):
        """[bug--wrapped-work-left-uncommitted] REQ-3: along session close on a done slug commits files."""
        from alongkit import closeout, lifecycle
        code = lifecycle.execute_wrap(self.root, "alpha", status="done", no_verify=True, decisions=[])
        self.assertEqual(code, 0)
        self.assertFalse(os.path.isdir(session.get_session_dir(self.root, "alpha")))

        session.record_closeout_approval(self.root, self.closer, ["alpha"])

        close_code = self.close(keys=["alpha"])
        self.assertEqual(close_code, 0)

        subjects = [s for s, files in self.commits()]
        self.assertTrue(any("alpha" in s for s in subjects))
        changes = closeout.git_changes(self.root)
        self.assertNotIn("src/alpha.py", changes)

    def test_closeout_leaves_foreign_protocol_and_history_lines(self):
        """[bug--wrap-commits-foreign-state-projections] REQ-1, REQ-4 for `along session close`."""
        _co_put(self.root, "skills/along-init/protocol-reference.md", "v1\n")
        _co_put(self.root, ".along/PROTOCOL.md", "p1\n")
        _co_git(self.root, "add", "-A")
        _co_git(self.root, "commit", "-q", "-m", "ref")
        self.base = _co_git(self.root, "rev-parse", "HEAD").strip()
        _co_put(self.root, "skills/along-init/protocol-reference.md", "v2\n")
        _co_put(self.root, ".along/PROTOCOL.md", "p2\n")
        hist = os.path.join(self.root, ".along", "HISTORY.md")
        with open(hist, "a", encoding="utf-8", newline="\n") as handle:
            handle.write("2026-12-09 - foreign - agent - Foreign - [x](./x.md)\n")
        session.record_closeout_approval(self.root, self.closer, ["alpha", "beta"])
        self.assertEqual(self.close(ready=True), 0)
        committed = set().union(*(paths for _s, paths in self.commits()))
        self.assertNotIn(".along/PROTOCOL.md", committed)
        self.assertNotIn("skills/along-init/protocol-reference.md", committed)
        head_hist = _co_git(self.root, "show", "HEAD:.along/HISTORY.md")
        self.assertIn(" - alpha - ", head_hist)
        self.assertNotIn(" - foreign - ", head_hist)
        self.assertIn(" - foreign - ", textio.read_text(hist))

    def test_closeout_excludes_unrelated_dirty_decision_index_and_adr(self):
        """[bug--wrap-commit-and-antigravity-hooks]: closeout skips unrelated dirty docs/decisions/INDEX.md."""
        from alongkit import closeout
        _co_put(self.root, "docs/decisions/INDEX.md", "---\nprotocol: along\ntype: index\n---\n# Decisions\n")
        _co_git(self.root, "add", "docs/decisions/INDEX.md")
        _co_git(self.root, "commit", "-q", "-m", "add decision index")
        self.base = _co_git(self.root, "rev-parse", "HEAD").strip()

        # Unrelated pre-existing dirty decision ADR + updated index (neither belongs to alpha/beta).
        _co_put(
            self.root,
            ".along/DECISIONS/ADR-2026-11-28--other.md",
            "---\nprotocol: along\nid: ADR-2026-11-28--other\nslug: other\nstatus: accepted\ndate: 2026-11-28\n---\n\n# Other\n",
        )
        _co_put(self.root, "docs/decisions/ADR-2026-11-28--other.md", "# Other\n")
        _co_put(
            self.root,
            "docs/decisions/INDEX.md",
            "---\nprotocol: along\ntype: index\n---\n# Decisions\n\n- [Other](ADR-2026-11-28--other.md)\n",
        )

        session.record_closeout_approval(self.root, self.closer, ["alpha", "beta"])
        self.assertEqual(self.close(ready=True, push=False), 0)
        commits = self.commits()
        committed_all = set().union(*(paths for _subj, paths in commits))
        self.assertNotIn("docs/decisions/INDEX.md", committed_all)
        self.assertNotIn("docs/decisions/ADR-2026-11-28--other.md", committed_all)
        remaining_changes = closeout.git_changes(self.root)
        self.assertIn("docs/decisions/INDEX.md", remaining_changes)
        self.assertIn("docs/decisions/ADR-2026-11-28--other.md", remaining_changes)


class TestWrapCommitsPackageIndex(GitFixture):
    """Verifies wrap commits package-level compiled projections changed by kb-sync. [bug--stop-gate-false-positives] REQ-3"""

    def test_wrap_commits_package_docs_index(self):
        from alongkit import closeout, lifecycle
        # Setup package docs and issue
        _co_put(self.root, "packages/pkg/AGENTS.md", "# Pkg Agents\n")
        _co_put(self.root, "packages/pkg/docs/topic--b.md", (
            "---\nprotocol: along\nslug: b\ntitle: Old Title\ntype: architecture\ntags: [b]\n---\n\n# Old Title\n\nContent.\n"
        ))
        _co_git(self.root, "add", "-A")
        _co_git(self.root, "commit", "-q", "-m", "add package")

        # Create in-progress issue
        slug = "pkg-task"
        _closeout_issue(self.root, slug, status="in-progress", body="## Acceptance Criteria\n- [x] Done\n")
        session.init_session(self.root, slug, execution_mode="direct")
        session.record_plan(self.root, slug, "1. Plan", "test")
        session.update_state(self.root, slug, plan_approved=True)
        session.approve_issue_plan(self.root, slug, via="cli-unverified")

        # Edit topic title so package index changes
        _co_put(self.root, "packages/pkg/docs/topic--b.md", (
            "---\nprotocol: along\nslug: b\ntitle: New Title\ntype: architecture\ntags: [b]\n---\n\n# New Title\n\nContent.\n"
        ))
        session.append_event(self.root, slug, "sess-1", "edit", "packages/pkg/docs/topic--b.md")

        # Wrap with commit enabled
        code = lifecycle.execute_wrap(self.root, slug, status="done", no_verify=True, decisions=[])
        self.assertEqual(code, 0)

        # Working tree must be clean
        changes = closeout.git_changes(self.root)
        self.assertFalse(changes, f"Dirty files left after wrap: {changes}")

        # packages/pkg/docs/INDEX.md must be committed in the wrap commit
        last_commit_files = _co_git(self.root, "show", "--name-only", "--format=", "HEAD").strip().splitlines()
        norm_files = [f.replace("\\", "/") for f in last_commit_files]
        self.assertIn("packages/pkg/docs/INDEX.md", norm_files)


class TestWrapHoldsBackSharedFiles(CloseoutFixture):
    """[bug--wrap-commits-foreign-state-projections] REQ-3, REQ-4."""

    def _setup_shared(self):
        self.start("alpha", "sess-a")
        self.start("beta", "sess-b")
        self.edit("src/alpha.py", "sess-a")
        self.edit("src/shared.py", "sess-a")
        self.edit("src/shared.py", "sess-b", "y = 2\n")

    def test_wrap_leaves_file_shared_with_open_issue(self):
        import contextlib
        import io
        from alongkit import lifecycle
        self._setup_shared()
        attributed = {"src/alpha.py": {}, "src/shared.py": {}}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = lifecycle._auto_commit_wrapped_work(
                self.root, "alpha", attributed, issue={"type": "feat"}, dry_run=True)
        out = buf.getvalue()
        self.assertEqual(code, 0)
        self.assertIn("     src/alpha.py", out)
        self.assertNotIn("     src/shared.py", out)
        self.assertIn("[Notice] Left 'src/shared.py' out of the wrap commit: also attributed to feat--beta", out)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            uncommitted = lifecycle._warn_uncommitted_work(self.root, "alpha", attributed)
        self.assertEqual(uncommitted, ["src/alpha.py"])

    def test_foreign_owners_matches_plan_closeout_held(self):
        from alongkit import closeout
        self._setup_shared()
        status = self.status()
        foreign = closeout.foreign_owners(status, ["feat--alpha"])
        held = closeout.plan_closeout(status, ["feat--alpha"])["held"]
        self.assertEqual(foreign, {"src/shared.py": ["feat--beta"]})
        self.assertEqual([h["path"] for h in held], ["src/shared.py"])
        self.assertEqual(held[0]["with"], ["feat--beta"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
