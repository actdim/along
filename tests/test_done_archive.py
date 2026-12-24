#!/usr/bin/env python3
"""
tests/test_done_archive.py - Closed issues archived by completion month.

Covers [debt--done-archive-month-partition]:
- REQ-1: closing places `<key>.md` and `<key>/` under `ISSUES/done/YYYY/MM/` by `completed`;
  reopen moves both back; relative links follow the move.
- REQ-2: readers find issues in the partitioned layout and the legacy flat `done/`; a key lookup
  parses only the target file.
- REQ-3/REQ-4: the migration moves flat `done/` entries (git mv when tracked), rewrites links,
  places an entry without `completed` by its last commit date and reports it; a second run is a no-op.
- REQ-5: full scans re-parse only files whose mtime/size changed (index cache).
- REQ-6: kb-search leaves archived issues out unless asked.
- Only `entities/archive.py` builds `done` paths by hand.
"""

from __future__ import annotations

import io
import contextlib
import os
import re
import sys
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from alongkit import bootstrap
bootstrap.ensure_deps()

from alongkit import entities, frontmatter, proc, textio
from alongkit.commands import issue as issue_cmd
from alongkit.entities import archive
import hermetic


def _ticket(slug: str, itype: str = "task", status: str = "open", completed: str = "",
            body: str = "", extra: str = "") -> str:
    lines = ["---", "protocol: along", f"slug: {slug}", f"type: {itype}", f"status: {status}",
             "priority: low", "created: 2026-08-01", "updated: 2026-08-01"]
    if completed:
        lines.append(f"completed: {completed}")
    if extra:
        lines.append(extra)
    lines += ["---", "", f"# {slug}", "", body or "Body.", "", "## Acceptance Criteria", "- [x] Done", ""]
    return "\n".join(lines)


class _ArchiveFixture(unittest.TestCase):
    def setUp(self):
        self.root = hermetic.make_repo_fixture(prefix="along-done-archive-", test=self)
        self.state = os.path.join(self.root, ".along")
        self.issues = os.path.join(self.state, "ISSUES")

    def put(self, rel: str, text: str) -> str:
        path = os.path.join(self.issues, *rel.split("/"))
        textio.write_text(path, text)
        return path

    def run_issue(self, *args: str) -> int:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                code = issue_cmd.handle_issue_command(self.root, list(args))
            except Exception as exc:  # CommandError / ValidationError carry exit codes
                self.output = out.getvalue() + str(exc)
                return getattr(exc, "exit_code", 1)
        self.output = out.getvalue()
        return code or 0


class TestLayout(unittest.TestCase):
    def test_archive_dir_by_completed_month(self):
        self.assertEqual(archive.archived_path("S", "feat--x", "2026-09-30"),
                         os.path.join("S", "ISSUES", "done", "2026", "09", "feat--x.md"))

    def test_classify_tickets_and_folder_files(self):
        self.assertEqual(archive.classify(".along/ISSUES/feat--x.md"), ("ticket", "feat--x", False))
        self.assertEqual(archive.classify(".along/ISSUES/done/feat--x.md"), ("ticket", "feat--x", True))
        self.assertEqual(archive.classify(".along/ISSUES/done/2026/09/feat--x.md"), ("ticket", "feat--x", True))
        self.assertEqual(archive.classify(".along/ISSUES/done/2026/09/feat--x/plan.md"), ("folder", "feat--x", True))
        self.assertEqual(archive.classify(".along/ISSUES/feat--x/plan.md"), ("folder", "feat--x", False))
        self.assertIsNone(archive.classify(".along/ISSUES/done/2026/feat--x.md"))
        self.assertTrue(entities.is_issue_ticket_path(".along/ISSUES/done/2026/09/feat--x.md"))
        self.assertFalse(entities.is_issue_ticket_path(".along/ISSUES/done/2026/09/feat--x/plan.md"))
        self.assertTrue(entities.is_canonical_entity_path(".along/ISSUES/done/2026/09/feat--x/plan.md"))


class TestMixedLayoutReaders(_ArchiveFixture):
    """REQ-2: partitioned and legacy flat entries are both found."""

    def setUp(self):
        super().setUp()
        self.put("done/2026/09/feat--new-style.md", _ticket("new-style", "feat", "done", "2026-09-03"))
        self.put("done/bug--old-style.md", _ticket("old-style", "bug", "done", "2026-08-02"))

    def test_find_issue_in_both_layouts(self):
        new = entities.find_issue_by_slug(self.root, "new-style")
        old = entities.find_issue_by_slug(self.root, "bug--old-style")
        self.assertTrue(new and new["done"] and new["file_path"].endswith(os.path.join("2026", "09", "feat--new-style.md")))
        self.assertTrue(old and old["done"])

    def test_scan_and_board_and_integrity(self):
        keys = {entities.canonical_key(i["type"], i["slug"]) for i in entities.scan_issues(self.root, include_done=True)}
        self.assertTrue({"feat--new-style", "bug--old-style"} <= keys)
        board = entities.compile_issues_board(self.root)
        self.assertIn("(ISSUES/done/2026/09/feat--new-style.md)", board)
        self.assertIn("(ISSUES/done/bug--old-style.md)", board)
        self.put("task--refers.md", _ticket("refers", extra="related: [feat--new-style, bug--old-style]"))
        result = entities.validate_entities(self.root)
        self.assertFalse([e for e in result["errors"] if "dangling" in str(e)], result["errors"])

    def test_key_lookup_parses_only_the_target(self):
        for n in range(5):
            self.put(f"done/2026/08/task--filler-{n}.md", _ticket(f"filler-{n}", status="done", completed="2026-08-05"))
        before = archive.parse_count
        found = entities.find_issue_by_slug(self.root, "feat--new-style")
        self.assertTrue(found)
        self.assertEqual(archive.parse_count - before, 1)


class TestIndexCache(_ArchiveFixture):
    """REQ-5: a second scan re-parses only changed files."""

    def setUp(self):
        super().setUp()
        archive.ensure_cache(self.state)

    def test_read_never_creates_the_cache(self):
        other = hermetic.make_repo_fixture(prefix="along-done-nocache-", test=self)
        entities.scan_issues(other, include_done=True)
        self.assertFalse(os.path.exists(os.path.join(other, ".along", ".cache")))

    def test_second_scan_reuses_the_cache(self):
        for n in range(4):
            self.put(f"done/2026/08/task--c-{n}.md", _ticket(f"c-{n}", status="done", completed="2026-08-05"))
        entities.scan_issues(self.root, include_done=True)
        before = archive.parse_count
        entities.scan_issues(self.root, include_done=True)
        self.assertEqual(archive.parse_count, before)
        path = self.put("done/2026/08/task--c-1.md", _ticket("c-1", status="done", completed="2026-08-05", body="Changed body text."))
        os.utime(path, None)
        before = archive.parse_count
        issues = entities.scan_issues(self.root, include_done=True)
        self.assertEqual(archive.parse_count - before, 1)
        self.assertTrue(any(i["slug"] == "c-1" for i in issues))

    def test_corrupt_cache_rebuilds(self):
        entities.scan_issues(self.root, include_done=True)
        textio.write_text(archive.index_path(self.state), "{not json")
        self.assertTrue(entities.scan_issues(self.root, include_done=True))
        with open(os.path.join(self.state, ".cache", ".gitignore"), encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "*\n")


class TestLifecycleMoves(_ArchiveFixture):
    """REQ-1: issue done / reopen / supersede move the ticket and its folder."""

    def test_issue_done_and_reopen_move_ticket_and_folder(self):
        self.put("feat--movable.md", _ticket("movable", "feat", "in-progress",
                                             body="See [Other](feat--other.md) and [Docs](../../docs/INDEX.md)."))
        self.put("feat--movable/plan.md", "# Plan\n\n[Ticket](../feat--movable.md)\n")
        self.assertEqual(self.run_issue("done", "movable", "--status", "cancelled"), 0, self.output)
        today = entities.today_iso()
        dest = archive.archived_path(self.state, "feat--movable", today)
        self.assertTrue(os.path.isfile(dest))
        self.assertTrue(os.path.isfile(os.path.join(archive.plan_dir_for(dest), "plan.md")))
        self.assertFalse(os.path.exists(os.path.join(self.issues, "feat--movable.md")))
        self.assertFalse(os.path.exists(os.path.join(self.issues, "feat--movable")))
        text = textio.read_text(dest)
        self.assertIn("[Other](../../../feat--other.md)", text)
        self.assertIn("[Docs](../../../../../docs/INDEX.md)", text)
        self.assertIn("[Ticket](../feat--movable.md)", textio.read_text(os.path.join(archive.plan_dir_for(dest), "plan.md")))

        self.assertEqual(self.run_issue("reopen", "movable"), 0, self.output)
        back = os.path.join(self.issues, "feat--movable.md")
        self.assertTrue(os.path.isfile(back))
        self.assertTrue(os.path.isfile(os.path.join(self.issues, "feat--movable", "plan.md")))
        self.assertIn("[Other](feat--other.md)", textio.read_text(back))
        self.assertIn("[Docs](../../docs/INDEX.md)", textio.read_text(back))
        self.assertFalse(os.path.exists(os.path.dirname(dest)), "an emptied month folder is removed")

    def test_supersede_moves_into_the_month(self):
        self.put("feat--older.md", _ticket("older", "feat"))
        self.put("feat--newer.md", _ticket("newer", "feat"))
        entities.supersede_issue(self.root, "feat--older", "feat--newer")
        self.assertTrue(os.path.isfile(archive.archived_path(self.state, "feat--older", entities.today_iso())))


class TestMigration(unittest.TestCase):
    """REQ-3/REQ-4 on a git fixture."""

    def setUp(self):
        self.root = hermetic.make_repo_fixture(prefix="along-done-migrate-", test=self)
        self.state = os.path.join(self.root, ".along")
        done = os.path.join(self.state, "ISSUES", "done")
        textio.write_text(os.path.join(done, "feat--dated.md"),
                          _ticket("dated", "feat", "done", "2026-09-14", body="Sibling [x](bug--undated.md)."))
        textio.write_text(os.path.join(done, "feat--dated", "plan.md"), "# Plan\n\n[Ticket](../feat--dated.md)\n")
        textio.write_text(os.path.join(done, "bug--undated.md"), _ticket("undated", "bug", "done"))
        textio.write_text(os.path.join(self.root, "docs", "notes.md"),
                          "# Notes\n\nSee [dated](../.along/ISSUES/done/feat--dated.md#feat--dated).\n")
        for args in (["init", "-q"], ["config", "user.email", "t@example.invalid"], ["config", "user.name", "T"],
                     ["add", "-A"], ["-c", "commit.gpgsign=false", "commit", "-q", "-m", "seed",
                                     "--date", "2026-08-20T10:00:00"]):
            proc.run_capture(["git", *args], cwd=self.root, check=True)

    def test_moves_rewrites_reports_and_is_idempotent(self):
        dry = archive.partition_legacy(self.root, self.state, dry_run=True)
        self.assertEqual(len(dry["moves"]), 2)
        self.assertTrue(os.path.isfile(os.path.join(self.state, "ISSUES", "done", "feat--dated.md")), "dry run moves nothing")

        backups = []
        report = archive.partition_legacy(self.root, self.state, before_change=lambda: backups.append(1))
        self.assertEqual(backups, [1])
        dated = os.path.join(self.state, "ISSUES", "done", "2026", "09", "feat--dated.md")
        self.assertTrue(os.path.isfile(dated))
        self.assertTrue(os.path.isfile(os.path.join(self.state, "ISSUES", "done", "2026", "09", "feat--dated", "plan.md")))
        undated = [u for u in report["undated"] if u[0].endswith("bug--undated.md")]
        self.assertEqual(len(undated), 1)
        self.assertEqual(undated[0][2], "last commit")
        commit_month = proc.run_capture(["git", "log", "-1", "--format=%cs"], cwd=self.root).stdout.strip()[:7]
        self.assertTrue(os.path.isfile(os.path.join(self.state, "ISSUES", "done", *commit_month.split("-"), "bug--undated.md")))
        self.assertEqual(archive.legacy_entries(self.state), [])

        notes = textio.read_text(os.path.join(self.root, "docs", "notes.md"))
        self.assertIn("(../.along/ISSUES/done/2026/09/feat--dated.md#feat--dated)", notes)
        self.assertIn("[Ticket](../feat--dated.md)",
                      textio.read_text(os.path.join(self.state, "ISSUES", "done", "2026", "09", "feat--dated", "plan.md")))
        status = proc.run_capture(["git", "status", "--porcelain"], cwd=self.root).stdout
        self.assertIn("R ", status, "tracked files are moved with git mv")

        again = archive.partition_legacy(self.root, self.state)
        self.assertEqual((again["moves"], again["links"]), ([], 0))


class TestCommitGateOnMovedTickets(unittest.TestCase):
    """The commit stub gate judges a moved ticket only for problems its HEAD version lacked."""

    def test_moved_legacy_ticket_keeps_old_problems_out(self):
        import along_commit
        root = hermetic.make_repo_fixture(prefix="along-done-gate-", test=self)
        old_rel = ".along/ISSUES/done/feat--old-style.md"
        legacy = "---\nprotocol: along\nslug: old-style\ntype: feat\nstatus: done\ncompleted: 2026-09-01\n---\n\n# Old\n\nNo criteria.\n"
        textio.write_text(os.path.join(root, *old_rel.split("/")), legacy)
        for args in (["init", "-q"], ["config", "user.email", "t@example.invalid"], ["config", "user.name", "T"],
                     ["add", "-A"], ["-c", "commit.gpgsign=false", "commit", "-q", "-m", "seed"]):
            proc.run_capture(["git", *args], cwd=root, check=True)
        new_rel = ".along/ISSUES/done/2026/09/feat--old-style.md"
        os.makedirs(os.path.join(root, ".along", "ISSUES", "done", "2026", "09"))
        proc.run_capture(["git", "mv", old_rel, new_rel], cwd=root, check=True)

        renames = along_commit._staged_renames(root)
        self.assertEqual(renames.get(new_rel), old_rel)
        self.assertTrue(along_commit._judge_ticket(legacy, new_rel).reasons, "the ticket itself is incomplete")
        self.assertEqual(along_commit._ticket_problems(root, new_rel, legacy, old_rel), [])
        self.assertEqual(along_commit._ticket_problems(root, new_rel, legacy, None),
                         list(along_commit._judge_ticket(legacy, new_rel).reasons), "a new ticket is judged in full")


class TestSearchScope(unittest.TestCase):
    """REQ-6: archived issues are out of the default kb-search scope."""

    def test_archived_issue_is_archived_entry(self):
        import along_kb_search
        self.assertTrue(along_kb_search.is_archived_entry(
            {"category": "issue", "status": "", "file_path": ".along/ISSUES/done/2026/09/feat--x.md"}))
        self.assertFalse(along_kb_search.is_archived_entry(
            {"category": "issue", "status": "open", "file_path": ".along/ISSUES/feat--x.md"}))


class TestSearchIgnores(unittest.TestCase):
    """REQ-6: `.rgignore` and an existing graph ignore file leave the archive out; user lines kept."""

    def test_lines_appended_once(self):
        root = hermetic.temp_dir(self, "rgignore")
        textio.write_text(os.path.join(root, ".code-review-graph-ignore"), "node_modules/\n")
        changed = archive.ensure_search_ignores(root)
        self.assertEqual(len(changed), 2)
        for name in (".rgignore", ".code-review-graph-ignore"):
            self.assertIn(".along/ISSUES/done/\n", textio.read_text(os.path.join(root, name)))
        self.assertIn("node_modules/", textio.read_text(os.path.join(root, ".code-review-graph-ignore")))
        self.assertEqual(archive.ensure_search_ignores(root), [])


class TestOnePathAuthority(unittest.TestCase):
    """No engine module joins an `ISSUES/done` path by hand outside entities/archive.py."""

    PATTERNS = (
        re.compile(r"os\.path\.join\([^)]*[\"']ISSUES[\"']\s*,\s*[\"']done[\"']"),
        re.compile(r"os\.path\.join\([^)]*issues_dir[^)]*,\s*[\"']done[\"']"),
        re.compile(r"[\"']ISSUES/done/\{"),
        re.compile(r"glob\(\s*[\"']done/"),
    )
    ROOTS = (SCRIPTS_DIR, os.path.join(REPO_ROOT, "dashboard"))
    ALLOWED = {
        os.path.join("alongkit", "entities", "archive.py"),
        "along_init.py",          # scaffolds the empty archive root
        "migrate_protocol.py",    # historical steps that run before the partition step
    }

    def test_no_hand_joined_done_paths(self):
        offenders = []
        for path, rel in self._python_files():
            if rel in self.ALLOWED:
                continue
            for number, line in enumerate(textio.read_text(path).splitlines(), 1):
                if any(p.search(line) for p in self.PATTERNS):
                    offenders.append(f"{rel}:{number}: {line.strip()}")
        self.assertEqual(offenders, [])

    def _python_files(self):
        """(path, rel) of every engine and dashboard module; `rel` is relative to scripts/ for
        engine files (matching ALLOWED) and to the repo root otherwise."""
        for root in self.ROOTS:
            base = SCRIPTS_DIR if root == SCRIPTS_DIR else REPO_ROOT
            for current, dirs, files in os.walk(root):
                dirs[:] = [d for d in dirs if d not in ("__pycache__", "node_modules")]
                for name in files:
                    if name.endswith(".py"):
                        path = os.path.join(current, name)
                        yield path, os.path.relpath(path, base)


if __name__ == "__main__":
    unittest.main()
