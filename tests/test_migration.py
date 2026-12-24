#!/usr/bin/env python3
"""
tests/test_migration.py - the migration must never be able to lose content.

Every case corresponds to a way `migrate_protocol.py` used to damage a repository, from
`[bug--migration-deletes-destination-without-backup]`:

- it moved legacy `.agents/` content onto `.along/` by calling `os.remove(dst)` first, so
  a repository holding both (a partial migration, or two branches migrating separately)
  lost the newer `DECISIONS.md` and `HISTORY.md`, which are append-only by protocol and
  therefore irrecoverable;
- it had no dry run, so there was no way to see the plan before it executed;
- it took no backup, so there was nothing to go back to;
- it read markdown with `errors="ignore"` and wrote the result back, deleting every
  undecodable byte of a file that was not valid UTF-8;
- it recorded no state, so all eight steps re-ran on every invocation;
- it was invoked implicitly by `install.ps1` and by the test suite, against whatever
  repository they happened to sit in.

The assertions are about content on disk, not about the engine's output: a migration that
prints "completed successfully" over a truncated `HISTORY.md` is the failure being tested.

Fixtures are throwaway trees; nothing here points the engine at the repository that
contains it.
"""

from __future__ import annotations

import hashlib
import io
import os
import shutil
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
for _path in (SCRIPTS_DIR, TESTS_DIR):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import hermetic
from alongkit import migration, proc, textio
from alongkit.version import CURRENT_PROTOCOL_VERSION

ENGINE = os.path.join(SCRIPTS_DIR, "migrate_protocol.py")

#: An ADR only the current `.along/DECISIONS.md` knows about.
CURRENT_ADR = (
    "# Architectural Decisions\n\n"
    "## ADR-2026-09-01--current-decision - Recorded on the current branch\n\n"
    "- Date: 2026-09-01\n"
    "- Status: accepted\n"
    "- Context: Written after the repository had already moved to .along/.\n"
    "- Decision: Keep it.\n"
    "- Consequences: None.\n"
)

#: An ADR only the legacy `.agents/DECISIONS.md` knows about.
LEGACY_ADR = (
    "# Architectural Decisions\n\n"
    "## ADR-2026-08-20--legacy-decision - Recorded before the move\n\n"
    "- Date: 2026-08-20\n"
    "- Status: accepted\n"
    "- Context: Written while the repository still used .agents/.\n"
    "- Decision: Keep it too.\n"
    "- Consequences: None.\n"
)

CURRENT_HISTORY = ("# History\n\n"
                   "2026-09-01 - current-work - claude-code - Done on the new layout - .\n")
LEGACY_HISTORY = ("# History\n\n"
                  "2026-08-20 - legacy-work - antigravity - Done on the old layout - .\n")

CURRENT_ISSUE = """---
protocol: along
protocol_version: "{version}"
slug: shared-slug
type: bug
status: in-progress
priority: high
created: 2026-09-01
updated: 2026-09-01
agent: claude-code
tags: [current]
---

# The current issue body

Written after the move to .along/, and the only copy that reflects today's work.
"""

LEGACY_ISSUE = """---
protocol: along
slug: shared-slug
type: bug
status: open
priority: low
created: 2026-08-20
updated: 2026-08-20
agent: antigravity
tags: [legacy]
---

# The legacy issue body

Written before the move, and stale, but still the author's text.
"""


def tree_digest(root: str) -> str:
    """A hash of every file path and its bytes under `root`, for before/after equality."""
    digest = hashlib.sha256()
    for current, dirs, files in os.walk(root):
        dirs.sort()
        for name in sorted(files):
            path = os.path.join(current, name)
            digest.update(os.path.relpath(path, root).replace("\\", "/").encode("utf-8"))
            with open(path, "rb") as handle:
                digest.update(handle.read())
    return digest.hexdigest()


def read(path: str) -> str:
    with io.open(path, "r", encoding="utf-8") as handle:
        return handle.read()


def migrate(root: str, *flags: str):
    """Run the engine as a child process, the way every caller reaches it."""
    return proc.run_capture([sys.executable, ENGINE, root, *flags])


def collision_fixture() -> str:
    """A repository mid-migration: a populated `.agents/` beside a populated `.along/`.

    This is the state the engine used to resolve by deleting the `.along/` side.
    """
    root = hermetic.make_repo_fixture(prefix="along-collision-")
    along = os.path.join(root, ".along")
    agents = os.path.join(root, ".agents")

    textio.write_text(os.path.join(along, "DECISIONS.md"), CURRENT_ADR)
    textio.write_text(os.path.join(along, "HISTORY.md"), CURRENT_HISTORY)
    textio.write_text(os.path.join(along, "ISSUES", "bug--shared-slug.md"),
                      CURRENT_ISSUE.format(version=CURRENT_PROTOCOL_VERSION))

    textio.write_text(os.path.join(agents, "DECISIONS.md"), LEGACY_ADR)
    textio.write_text(os.path.join(agents, "HISTORY.md"), LEGACY_HISTORY)
    textio.write_text(os.path.join(agents, "ISSUES.md"),
                      "# Active Issues\n\n## Active\n- [ ] `(bug)` stale-board-entry\n")
    textio.write_text(os.path.join(agents, "ISSUES", "bug--shared-slug.md"), LEGACY_ISSUE)
    textio.write_text(os.path.join(agents, "ISSUES", "feat--legacy-only.md"),
                      "---\nprotocol: along\nslug: legacy-only\ntype: feat\n"
                      "status: open\n---\n\n# Only in the legacy directory\n")
    return root


class TestUnionMerge(unittest.TestCase):
    """The primitive that replaces `os.remove(dst)` for append-only files."""

    def test_sections_from_both_sides_survive(self):
        merged, adopted = migration.union_merge(CURRENT_ADR, LEGACY_ADR)
        self.assertEqual(adopted, 1)
        self.assertIn("ADR-2026-09-01--current-decision", merged)
        self.assertIn("ADR-2026-08-20--legacy-decision", merged)

    def test_a_section_present_in_both_is_not_duplicated(self):
        merged, adopted = migration.union_merge(CURRENT_ADR, CURRENT_ADR)
        self.assertEqual(adopted, 0)
        self.assertEqual(merged, CURRENT_ADR)
        self.assertEqual(merged.count("ADR-2026-09-01--current-decision"), 1)

    def test_lines_from_both_sides_survive(self):
        merged, adopted = migration.union_merge(CURRENT_HISTORY, LEGACY_HISTORY)
        self.assertEqual(adopted, 1)
        self.assertIn("current-work", merged)
        self.assertIn("legacy-work", merged)
        self.assertEqual(merged.count("# History"), 1)

    def test_crlf_destination_keeps_its_line_endings(self):
        merged, _ = migration.union_merge(CURRENT_HISTORY.replace("\n", "\r\n"),
                                          LEGACY_HISTORY)
        self.assertIn("legacy-work", merged)
        self.assertTrue(merged.endswith("\r\n"))
        self.assertNotIn("\n", merged.replace("\r\n", ""),
                         "a CRLF destination must not gain a bare LF from the legacy copy")

    def test_an_empty_destination_takes_the_legacy_body(self):
        merged, adopted = migration.union_merge("", LEGACY_HISTORY)
        self.assertEqual(merged, LEGACY_HISTORY)
        self.assertEqual(adopted, 0)


class TestCollisionPolicy(unittest.TestCase):
    """`classify` decides what happens to a destination, and it is never deletion."""

    def test_append_only_files_are_recognized(self):
        for name in ("DECISIONS.md", "HISTORY.md"):
            self.assertEqual(migration.classify(os.path.join("x", ".along", name)),
                             migration.APPEND_ONLY, name)

    def test_projections_are_recognized(self):
        for name in ("ISSUES.md", "INDEX.md", "dashboard.html"):
            self.assertEqual(migration.classify(name), migration.PROJECTION, name)

    def test_entity_files_are_content(self):
        self.assertEqual(migration.classify("bug--x.md"), migration.CONTENT)

    def test_a_second_collision_gets_its_own_sidecar(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "bug--x.md")
            textio.write_text(target, "destination\n")
            first = migration.sidecar_path(target)
            self.assertTrue(first.endswith("bug--x.legacy.md"))
            textio.write_text(first, "first legacy copy\n")
            second = migration.sidecar_path(target)
            self.assertTrue(second.endswith("bug--x.legacy-2.md"))


class TestMigrationLosesNothing(unittest.TestCase):
    """REQ-8: a populated `.agents/` beside a populated `.along/` loses no content."""

    def test_both_histories_are_present_after_migration(self):
        root = collision_fixture()
        try:
            result = migrate(root, "--apply")
            self.assertEqual(result.returncode, 0, result.stderr)

            decisions = read(os.path.join(root, ".along", "DECISIONS.md"))
            self.assertIn("ADR-2026-09-01--current-decision", decisions,
                          "the current ADR must survive the migration")
            self.assertIn("ADR-2026-08-20--legacy-decision", decisions,
                          "the legacy ADR must be adopted, not discarded")

            history = read(os.path.join(root, ".along", "HISTORY.md"))
            self.assertIn("current-work", history)
            self.assertIn("legacy-work", history)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_a_colliding_entity_keeps_the_destination_and_preserves_the_legacy_copy(self):
        root = collision_fixture()
        try:
            self.assertEqual(migrate(root, "--apply").returncode, 0)

            destination = os.path.join(root, ".along", "ISSUES", "bug--shared-slug.md")
            self.assertIn("The current issue body", read(destination),
                          "the destination entity must not be replaced by the legacy copy")

            sidecar = os.path.join(root, ".along", "ISSUES", "bug--shared-slug.legacy.md")
            self.assertTrue(os.path.isfile(sidecar),
                            "the legacy copy must be preserved beside the destination")
            self.assertIn("The legacy issue body", read(sidecar))
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_legacy_only_entities_are_adopted(self):
        root = collision_fixture()
        try:
            self.assertEqual(migrate(root, "--apply").returncode, 0)
            adopted = os.path.join(root, ".along", "ISSUES", "feat--legacy-only.md")
            self.assertTrue(os.path.isfile(adopted),
                            "an entity that exists only in .agents/ must be moved over")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_the_destination_projection_wins_and_is_not_merged(self):
        """A board is derived state: the destination stays, the legacy copy goes."""
        root = collision_fixture()
        try:
            self.assertEqual(migrate(root, "--apply").returncode, 0)
            board = read(os.path.join(root, ".along", "ISSUES.md"))
            self.assertNotIn("stale-board-entry", board,
                             "a stale legacy projection must not overwrite the current board")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_a_backup_is_written_before_the_first_mutation(self):
        root = collision_fixture()
        try:
            self.assertEqual(migrate(root, "--apply").returncode, 0)
            backup_root = os.path.join(root, ".along", migration.BACKUP_DIRNAME)
            self.assertTrue(os.path.isdir(backup_root), "REQ-3: a backup must be written")
            stamps = [d for d in os.listdir(backup_root)
                      if os.path.isdir(os.path.join(backup_root, d))]
            self.assertEqual(len(stamps), 1, f"expected one timestamped backup, got {stamps}")

            saved = os.path.join(backup_root, stamps[0], ".agents", "DECISIONS.md")
            self.assertTrue(os.path.isfile(saved),
                            "the pre-migration state of .agents/ must be recoverable")
            self.assertIn("ADR-2026-08-20--legacy-decision", read(saved))
            self.assertTrue(
                os.path.isfile(os.path.join(backup_root, ".gitignore")),
                "the backup must keep itself out of the user's history")
        finally:
            shutil.rmtree(root, ignore_errors=True)


class TestDryRun(unittest.TestCase):
    """REQ-1: the plan is visible, and producing it changes nothing."""

    def test_dry_run_writes_nothing(self):
        root = collision_fixture()
        try:
            before = tree_digest(root)
            result = migrate(root, "--dry-run")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(tree_digest(root), before,
                             "a dry run must not change a single byte on disk")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_dry_run_prints_the_operations_it_would_perform(self):
        root = collision_fixture()
        try:
            out = migrate(root, "--dry-run").stdout
            self.assertIn("dry run", out.lower())
            self.assertIn("Planned operations:", out)
            self.assertIn("Full operation list:", out)
            self.assertIn("merge", out, "the plan must name the append-only merge")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_a_non_interactive_caller_gets_a_dry_run_by_default(self):
        """The installer and the test suite both invoked this engine with no flags."""
        root = collision_fixture()
        try:
            before = tree_digest(root)
            result = migrate(root)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(tree_digest(root), before,
                             "a tool-to-tool invocation must not mutate the repository")
            self.assertIn("--apply", result.stdout,
                          "the notice must say how to perform the migration")
        finally:
            shutil.rmtree(root, ignore_errors=True)


class TestMigrationState(unittest.TestCase):
    """REQ-4: a completed migration is recorded, and the next run is a no-op."""

    def test_the_state_marker_is_written(self):
        with hermetic.repo_fixture(prefix="along-state-") as root:
            self.assertEqual(migrate(root, "--apply").returncode, 0)
            self.assertEqual(migration.read_state(os.path.join(root, ".along")),
                             CURRENT_PROTOCOL_VERSION)

    def test_a_second_run_does_nothing(self):
        with hermetic.repo_fixture(prefix="along-state-") as root:
            self.assertEqual(migrate(root, "--apply").returncode, 0)
            after_first = tree_digest(root)

            second = migrate(root, "--apply")
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertIn("nothing to do", second.stdout)
            self.assertEqual(tree_digest(root), after_first,
                             "a repository already at the current version must be left alone")

    def test_force_re_runs_the_steps(self):
        with hermetic.repo_fixture(prefix="along-state-") as root:
            self.assertEqual(migrate(root, "--apply").returncode, 0)
            forced = migrate(root, "--apply", "--force")
            self.assertEqual(forced.returncode, 0, forced.stderr)
            self.assertNotIn("nothing to do", forced.stdout)


class TestStrictReads(unittest.TestCase):
    """REQ-5: a file the engine cannot decode is reported, never rewritten."""

    def test_an_undecodable_entity_is_left_byte_identical(self):
        with hermetic.repo_fixture(prefix="along-encoding-") as root:
            broken = os.path.join(root, ".along", "ISSUES", "bug--cp1251-body.md")
            payload = ("---\nprotocol: along\nslug: cp1251-body\ntype: bug\n"
                       "status: open\n---\n\n# Windows-1251 body\n").encode("utf-8")
            payload += b"\xd0\xf3\xf1\xf1\xea\xe8\xe9 \xf2\xe5\xea\xf1\xf2\n"
            with open(broken, "wb") as handle:
                handle.write(payload)

            result = migrate(root, "--apply")
            self.assertEqual(result.returncode, 0, result.stderr)
            with open(broken, "rb") as handle:
                self.assertEqual(handle.read(), payload,
                                 "an undecodable file must not be rewritten from a partial read")
            self.assertIn("cp1251-body", result.stdout + result.stderr,
                          "a skipped file must be reported, not passed over in silence")


class TestAnAlreadyCurrentRepositoryIsLeftAlone(unittest.TestCase):
    """A migration with nothing to migrate must write nothing at all.

    The dry-run plan is what made this visible: run against a repository already at the
    current version, the engine still announced an AGENTS.md rewrite.
    """

    def test_a_crlf_agents_md_keeps_its_line_endings(self):
        with hermetic.repo_fixture(prefix="along-crlf-") as root:
            agents_md = os.path.join(root, "AGENTS.md")
            with open(agents_md, "rb") as handle:
                crlf = handle.read().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
            with open(agents_md, "wb") as handle:
                handle.write(crlf)

            self.assertEqual(migrate(root, "--apply").returncode, 0)

            with open(agents_md, "rb") as handle:
                after = handle.read()
            self.assertNotIn(after.replace(b"\r\n", b""), (b"",),
                             "sanity: the file must not have been emptied")
            self.assertEqual(
                after.count(b"\n"), after.count(b"\r\n"),
                "the marker dedup must not rewrite CRLF as LF in a file it does not change")

    def test_duplicated_markers_are_still_collapsed(self):
        with hermetic.repo_fixture(prefix="along-dup-markers-") as root:
            agents_md = os.path.join(root, "AGENTS.md")
            body = read(agents_md)
            textio.write_text(agents_md,
                              body.replace(hermetic.BEGIN_MARKER,
                                           hermetic.BEGIN_MARKER + "\n" + hermetic.BEGIN_MARKER))

            self.assertEqual(migrate(root, "--apply").returncode, 0)
            self.assertEqual(read(agents_md).count(hermetic.BEGIN_MARKER), 1,
                             "a genuinely duplicated marker must still be collapsed")


class TestMigrationStaysInItsOwnState(unittest.TestCase):
    """[bug--migration-walks-worktrees] A migration reads and rewrites this context's state
    and nothing else: not a worktree under `.along/worktrees/`, not a package folder, not
    another checkout nested in the repository."""

    OLD_MARKER = ("<!-- BEGIN ACTDIM-AGENTS-PROTOCOL root -->\n"
                  "# ACTDIM-AGENTS-PROTOCOL v1.0.0\n"
                  "<!-- END ACTDIM-AGENTS-PROTOCOL -->\n")
    FRONT_MATTER = "---\ntitle: someone else's page\n---\n\n# Page\n"

    def _write(self, path: str, text: str) -> str:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        textio.write_text(path, text)
        return path

    def _foreign(self, root: str) -> list[str]:
        """Folders that are not this context's state, each with files a scan would rewrite."""
        along = os.path.join(root, ".along")
        worktree = os.path.join(along, "worktrees", "other-branch")
        self._write(os.path.join(worktree, ".git"), "gitdir: elsewhere\n")
        self._write(os.path.join(worktree, "AGENTS.md"), self.OLD_MARKER)
        self._write(os.path.join(worktree, ".along", "ISSUES", "task--other-work.md"),
                    self.FRONT_MATTER)
        self._write(os.path.join(worktree, "node_modules", "pkg", "docs", "page.md"),
                    self.FRONT_MATTER)
        packages_in_state = os.path.join(along, "notes", "node_modules")
        self._write(os.path.join(packages_in_state, "pkg", "page.md"), self.FRONT_MATTER)
        packages = os.path.join(root, "node_modules")
        self._write(os.path.join(packages, "pkg", "AGENTS.md"), self.OLD_MARKER)
        nested = os.path.join(root, "vendor", "nested-repo")
        self._write(os.path.join(nested, ".git", "HEAD"), "ref: refs/heads/main\n")
        self._write(os.path.join(nested, "AGENTS.md"), self.OLD_MARKER)
        session = os.path.join(along, ".session")
        self._write(os.path.join(session, "some-slug", "notes.md"), self.FRONT_MATTER)
        return [worktree, packages_in_state, packages, nested, session]

    def test_a_forced_migration_leaves_foreign_folders_untouched(self):
        with hermetic.repo_fixture(prefix="along-foreign-") as root:
            foreign = self._foreign(root)
            own_page = self._write(os.path.join(root, ".along", "notes", "own-page.md"),
                                   self.FRONT_MATTER)
            own_guide = self._write(os.path.join(root, "src", "AGENTS.md"), self.OLD_MARKER)
            before = [tree_digest(path) for path in foreign]

            result = migrate(root, "--apply", "--force")

            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual([tree_digest(path) for path in foreign], before,
                             "the migration changed a file outside this context's state")
            self.assertIn("protocol: along", read(own_page),
                          "the scan must still reach this context's own files")
            self.assertIn("ALONG-PROTOCOL", read(own_guide))
            self.assertNotIn("ACTDIM-AGENTS-PROTOCOL", read(own_guide))

    def test_the_scans_do_not_yield_foreign_files(self):
        with hermetic.repo_fixture(prefix="along-foreign-scan-") as root:
            foreign = [os.path.normcase(path) for path in self._foreign(root)]
            own = self._write(os.path.join(root, ".along", "KB", "own-page.md"), self.FRONT_MATTER)
            found = list(migration.state_files(os.path.join(root, ".along")))
            found += list(migration.context_files(root, "AGENTS.md"))
            for path in found:
                self.assertFalse(
                    any(os.path.normcase(path).startswith(prefix + os.sep) for prefix in foreign),
                    f"a migration scan entered a foreign folder: {path}")
            self.assertIn(own, found)
            self.assertIn(os.path.join(root, "AGENTS.md"), found)

    def test_a_file_that_cannot_be_opened_is_skipped_and_the_run_goes_on(self):
        from unittest import mock
        import migrate_protocol
        with hermetic.repo_fixture(prefix="along-unreadable-") as root:
            along = os.path.join(root, ".along")
            blocked = self._write(os.path.join(along, "KB", "a-blocked.md"), self.FRONT_MATTER)
            later = self._write(os.path.join(along, "KB", "b-later.md"), self.FRONT_MATTER)
            real = textio.read_text

            def read_text(path, *args, **kwargs):
                if os.path.normcase(path) == os.path.normcase(blocked):
                    raise FileNotFoundError(2, "No such file or directory", path)
                return real(path, *args, **kwargs)

            mig = migration.Migration(root, dry_run=False, state_dir=along, backup=False)
            with mock.patch.object(migrate_protocol.textio, "read_text", side_effect=read_text):
                migrate_protocol._v2_0_inject_protocol_frontmatter(along, mig)

            self.assertEqual(mig.errors, [])
            self.assertTrue(any("a-blocked.md" in path and "cannot be read" in reason
                                for path, reason in mig.skipped), mig.skipped)
            self.assertIn("protocol: along", read(later), "the run stopped at the unreadable file")

    def test_a_foreign_file_in_dot_agents_does_not_rerun_the_chain(self):
        with hermetic.repo_fixture(prefix="along-foreign-agents-") as root:
            foreign = self._write(os.path.join(root, ".agents", "skills", "other-tool", "SKILL.md"),
                                  "# Another tool's skill\n")
            layout = migration.layout_revision_path(os.path.join(root, ".along"))
            if os.path.exists(layout):
                os.unlink(layout)
            self.assertEqual(migrate(root, "--apply").returncode, 0)

            result = migrate(root, "--apply")

            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertNotIn("Step 4", result.stdout)
            self.assertIn("nothing to do", result.stdout)
            self.assertTrue(migration.layout_revision_recorded(os.path.join(root, ".along")))
            self.assertEqual(read(foreign), "# Another tool's skill\n")

    def test_a_legacy_dot_agents_with_along_entities_still_migrates(self):
        import migrate_protocol
        with hermetic.repo_fixture(prefix="along-legacy-agents-") as root:
            agents = os.path.join(root, ".agents")
            self._write(os.path.join(agents, "hooks.json"), "{}\n")
            self.assertEqual(migrate_protocol.legacy_agents_entries(agents), [])
            self._write(os.path.join(agents, "ISSUES", "task--old-one.md"), self.FRONT_MATTER)
            self.assertEqual(migrate_protocol.legacy_agents_entries(agents), ["ISSUES"])

    def test_no_step_scans_a_whole_state_directory_or_repository_by_itself(self):
        source = read(ENGINE)
        forbidden = ("os.walk(along_dir", "os.walk(target_dir", "os.walk(repo_root",
                     "os.walk(working_dir", 'os.path.join(repo_root, "**"',
                     'os.path.join(along_dir, "**"', 'os.path.join(working_dir, "**"')
        self.assertEqual(
            [text for text in forbidden if text in source], [],
            "scan a state directory with migration.state_files and a repository with "
            "migration.context_files: they keep out of worktrees, package folders and other "
            "checkouts")


class TestNoRawFileOperations(unittest.TestCase):
    """The engine may not reach past `alongkit.migration` to the filesystem.

    A structural guard rather than a behavioural one: every deletion this issue is about
    was one `os.remove` call, and each new one would have to be caught by a test written
    in advance. Routing them all through the recorded, backed-up, dry-runnable primitives
    is what makes that unnecessary.
    """

    FORBIDDEN = ("shutil.move", "shutil.rmtree", "shutil.copytree",
                 "os.remove", "os.rename", "os.unlink")

    def test_the_engine_calls_no_raw_destructive_operation(self):
        source = read(ENGINE)
        offenders = [call for call in self.FORBIDDEN if call in source]
        self.assertEqual(
            offenders, [],
            "migrate_protocol.py must go through alongkit.migration, which records, "
            f"backs up and honours --dry-run; found: {offenders}")


class TestMigrationFrontmatterRepairAndShellScan(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="along-test-resilience-")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_unquoted_colon_repair_in_frontmatter(self):
        # Pre-2.2.9 repo fixture
        agents_md = os.path.join(self.tmp, "AGENTS.md")
        with open(agents_md, "w", encoding="utf-8") as f:
            f.write("<!-- BEGIN ALONG-PROTOCOL root -->\n# ALONG-PROTOCOL v2.2.4\n<!-- END ALONG-PROTOCOL -->\n")

        along_dir = os.path.join(self.tmp, ".along")
        milestones_dir = os.path.join(along_dir, "MILESTONES")
        os.makedirs(milestones_dir, exist_ok=True)
        milestone_path = os.path.join(milestones_dir, "v2.0.0-transition.md")
        broken_content = (
            "---\n"
            "protocol: along\n"
            "slug: v2.0.0-transition\n"
            "title: v2.0.0: Transition to Along Ecosystem & .along/ Directory\n"
            "summary: Work session: fixed \"quotes\" and colons\n"
            "status: in-progress\n"
            "---\n\n"
            "# Milestone Body\n"
        )
        with open(milestone_path, "w", encoding="utf-8") as f:
            f.write(broken_content)

        from alongkit import frontmatter
        _, _, err = frontmatter.try_parse(broken_content)
        self.assertIsNotNone(err, "Broken front-matter must fail strict parsing initially")

        res = migrate(self.tmp, "--apply")
        self.assertEqual(res.returncode, 0, f"Migration failed:\n{res.stderr}")

        repaired = read(milestone_path)
        parsed_fields, _, parsed_err = frontmatter.try_parse(repaired)
        self.assertIsNone(parsed_err, f"Repaired front-matter must parse without errors: {parsed_err}")
        self.assertEqual(parsed_fields.get("title"), "v2.0.0: Transition to Along Ecosystem & .along/ Directory")
        self.assertEqual(parsed_fields.get("summary"), 'Work session: fixed "quotes" and colons')

    def test_shell_escape_advisory_scan_gated_by_version(self):
        # When detected_version is 2.2.4, advisory warnings must be emitted
        agents_md = os.path.join(self.tmp, "AGENTS.md")
        with open(agents_md, "w", encoding="utf-8") as f:
            f.write("<!-- BEGIN ALONG-PROTOCOL root -->\n# ALONG-PROTOCOL v2.2.4\n<!-- END ALONG-PROTOCOL -->\n")

        along_dir = os.path.join(self.tmp, ".along")
        os.makedirs(along_dir, exist_ok=True)
        docs_dir = os.path.join(self.tmp, "docs")
        os.makedirs(docs_dir, exist_ok=True)
        sample_doc = os.path.join(docs_dir, "topic--architecture.md")
        with open(sample_doc, "w", encoding="utf-8") as f:
            f.write("# Topic Architecture\n\nRefer to \\ActDim.Emitron\\ and \\\"escaped quote\\\" in prose.\n")

        res = migrate(self.tmp, "--apply")
        self.assertEqual(res.returncode, 0, f"Migration failed:\n{res.stderr}")
        self.assertIn("potential shell-escaping artifact", res.stdout)
        self.assertIn("Suspicious paired backslashes", res.stdout)

        # But for >= 2.2.9, advisory scan is skipped
        with open(agents_md, "w", encoding="utf-8") as f:
            f.write("<!-- BEGIN ALONG-PROTOCOL root -->\n# ALONG-PROTOCOL v2.2.9\n<!-- END ALONG-PROTOCOL -->\n")
        res2 = migrate(self.tmp, "--apply", "--force")
        self.assertNotIn("Advisory scan for potential shell-escaping artifacts", res2.stdout)

    def test_step_10_version_ssot_cleanup(self):
        # Pre-3.0.0 repository fixture
        agents_md = os.path.join(self.tmp, "AGENTS.md")
        with open(agents_md, "w", encoding="utf-8") as f:
            f.write("<!-- BEGIN ALONG-PROTOCOL root -->\n# ALONG-PROTOCOL v2.2.25\n<!-- END ALONG-PROTOCOL -->\n")

        along_dir = os.path.join(self.tmp, ".along")
        os.makedirs(along_dir, exist_ok=True)
        docs_dir = os.path.join(self.tmp, "docs")
        os.makedirs(docs_dir, exist_ok=True)
        skills_dir = os.path.join(self.tmp, "skills", "along-sample")
        os.makedirs(skills_dir, exist_ok=True)

        # 1. Create legacy docs articles with protocol_version
        doc_path = os.path.join(docs_dir, "topic--sample.md")
        doc_content = (
            "---\n"
            "protocol: along\n"
            "protocol_version: \"2.2.25\"\n"
            "slug: sample\n"
            "title: Sample Topic\n"
            "type: topic\n"
            "created: 2026-09-01\n"
            "---\n\n"
            "# Sample Topic\n\n"
            "Sample documentation body.\n"
        )
        with open(doc_path, "w", encoding="utf-8") as f:
            f.write(doc_content)

        doc2_path = os.path.join(docs_dir, "topic--extra.md")
        doc2_content = (
            "---\n"
            "protocol: along\n"
            "protocol_version: \"2.2.25\"\n"
            "slug: extra\n"
            "title: Extra Topic\n"
            "type: topic\n"
            "created: 2026-09-01\n"
            "---\n\n"
            "# Extra Topic\n\n"
            "Extra documentation body.\n"
        )
        with open(doc2_path, "w", encoding="utf-8") as f:
            f.write(doc2_content)

        # 2. Create legacy INDEX.md with protocol_version
        index_path = os.path.join(docs_dir, "INDEX.md")
        index_content = (
            "---\n"
            "protocol: along\n"
            "protocol_version: \"2.2.25\"\n"
            "slug: INDEX\n"
            "title: Knowledge Base Topic Index\n"
            "type: index\n"
            "---\n\n"
            "# Knowledge Base Topic Index\n"
        )
        with open(index_path, "w", encoding="utf-8") as f:
            f.write(index_content)

        # 3. Create legacy skill manifest with version suffix in title
        skill_path = os.path.join(skills_dir, "SKILL.md")
        skill_content = (
            "---\n"
            "name: along-sample\n"
            "description: Sample skill.\n"
            "---\n\n"
            "# Along Sample (`/along-sample`) [v2.2.25]\n\n"
            "Execute sample skill action.\n"
        )
        with open(skill_path, "w", encoding="utf-8") as f:
            f.write(skill_content)

        # Execute migration
        res = migrate(self.tmp, "--apply")
        self.assertEqual(res.returncode, 0, f"Migration failed:\n{res.stderr}")
        self.assertIn("Cleaning up version declarations in docs/ and skills/", res.stdout)
        self.assertIn("Stripped protocol_version from 2 document(s) in docs/", res.stdout)
        self.assertIn("Stripped version suffixes from 1 skill manifest(s)", res.stdout)

        # Verify docs/topic--sample.md and docs/topic--extra.md
        from alongkit import frontmatter
        migrated_doc = read(doc_path)
        fm_doc, _ = frontmatter.parse(migrated_doc)
        self.assertEqual(fm_doc.get("protocol"), "along")
        self.assertNotIn("protocol_version", fm_doc)
        self.assertEqual(fm_doc.get("slug"), "sample")
        self.assertEqual(fm_doc.get("title"), "Sample Topic")

        migrated_doc2 = read(doc2_path)
        fm_doc2, _ = frontmatter.parse(migrated_doc2)
        self.assertEqual(fm_doc2.get("protocol"), "along")
        self.assertNotIn("protocol_version", fm_doc2)
        self.assertEqual(fm_doc2.get("slug"), "extra")

        # Verify docs/INDEX.md
        migrated_index = read(index_path)
        fm_index, _ = frontmatter.parse(migrated_index)
        self.assertEqual(fm_index.get("protocol"), "along")
        self.assertNotIn("protocol_version", fm_index)

        # Verify skills/along-sample/SKILL.md
        migrated_skill = read(skill_path)
        self.assertIn("# Along Sample (`/along-sample`)\n", migrated_skill)
        self.assertNotIn("[v2.2.25]", migrated_skill)

        # Verify idempotency: re-running migration does not alter clean files
        res2 = migrate(self.tmp, "--apply", "--force")
        self.assertEqual(res2.returncode, 0)
        self.assertIn("docs/ front-matter is clean; no protocol_version churn detected", res2.stdout)
        self.assertIn("Skill manifests are clean; no legacy version suffixes found", res2.stdout)


if __name__ == "__main__":
    unittest.main()

