#!/usr/bin/env python3
"""
tests/test_enginefit.py - The one module that compares an engine with what it works on.

[debt--installed-engine-drift]
- `repo_fit`: an engine older than the repository stops (patch included); a repository below
  the supported range stops; an unreadable or missing record never stops.
- `copy_state`: the installed copy against the source it was installed from.
- `tree_engine_on_own_repo`: a tree engine does not change the repository it lives in while
  the installed copy differs from it.
- `is_read_only`: the one list of commands the stop lets through.
- Structure: nothing outside the module compares these values.
"""

from __future__ import annotations

import os
import re
import shutil
import sys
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
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
for _path in (SCRIPTS_DIR, TESTS_DIR):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import hermetic
from alongkit import enginefit, install, migration, proc, semver, textio
from alongkit import version as along_version


def _bumped(version: str, part: str) -> str:
    return semver.calculate_next(version, part)


def _link_directory(test: unittest.TestCase, target: str, link: str) -> None:
    """Link `link` to the directory `target` the way the installers do: a symlink, or on
    Windows a junction (which needs no privilege). The link is removed before the fixture."""
    os.makedirs(os.path.dirname(link), exist_ok=True)
    if os.name == "nt":
        made = proc.run_capture(["cmd", "/c", "mklink", "/J", link, target])
        test.assertEqual(made.returncode, 0, made.stdout + made.stderr)
    else:
        os.symlink(target, link, target_is_directory=True)
    test.assertTrue(install.is_link(link))
    test.addCleanup(lambda: os.path.lexists(link) and install.remove_file(link))


class TestRepoFit(unittest.TestCase):
    """REQ-4: when the engine and the repository do not fit, and when they do."""

    def setUp(self) -> None:
        self.state = os.path.join(hermetic.temp_dir(self, "fit"), ".along")
        os.makedirs(self.state)

    def _record(self, version: str | None = None, revision: object = None) -> None:
        if version is not None:
            textio.write_text(os.path.join(self.state, migration.STATE_FILENAME), f"{version}\n")
        if revision is not None:
            textio.write_text(os.path.join(self.state, migration.LAYOUT_FILENAME), f"{revision}\n")

    def test_the_same_version_and_revision_pass(self) -> None:
        self._record(along_version.CURRENT_PROTOCOL_VERSION, migration.MIGRATION_REVISION)
        verdict = enginefit.repo_fit(self.state)
        self.assertFalse(verdict.stops, verdict.message())
        self.assertEqual(verdict.state, enginefit.FIT)

    def test_a_repository_one_patch_newer_stops(self) -> None:
        newer = _bumped(along_version.CURRENT_PROTOCOL_VERSION, "patch")
        self._record(newer)
        verdict = enginefit.repo_fit(self.state)
        self.assertTrue(verdict.stops)
        self.assertEqual(verdict.state, enginefit.REPO_NEWER)
        text = verdict.message()
        self.assertIn(newer, text)
        self.assertIn(along_version.CURRENT_PROTOCOL_VERSION, text)
        self.assertEqual(verdict.actor, enginefit.USER)

    def test_a_newer_layout_revision_stops_at_the_same_version(self) -> None:
        self._record(along_version.CURRENT_PROTOCOL_VERSION, migration.MIGRATION_REVISION + 1)
        verdict = enginefit.repo_fit(self.state)
        self.assertTrue(verdict.stops)
        self.assertEqual(verdict.state, enginefit.LAYOUT_NEWER)
        self.assertIn(str(migration.MIGRATION_REVISION + 1), verdict.message())
        self.assertEqual(verdict.actor, enginefit.USER)

    def test_a_repository_below_the_range_stops_and_names_along_update(self) -> None:
        self._record("1.0.0")
        verdict = enginefit.repo_fit(self.state)
        self.assertTrue(verdict.stops)
        self.assertEqual(verdict.state, enginefit.REPO_TOO_OLD)
        self.assertIn("along update", verdict.remedy)
        self.assertIn(along_version.MIN_SUPPORTED_PROTOCOL_VERSION, verdict.message())

    def test_an_older_repository_inside_the_range_passes(self) -> None:
        self._record(along_version.MIN_SUPPORTED_PROTOCOL_VERSION, 1)
        self.assertFalse(enginefit.repo_fit(self.state).stops)

    def test_a_lower_layout_revision_passes(self) -> None:
        self._record(along_version.CURRENT_PROTOCOL_VERSION, 1)
        self.assertFalse(enginefit.repo_fit(self.state).stops)

    def test_nothing_recorded_passes(self) -> None:
        self.assertFalse(enginefit.repo_fit(self.state).stops)

    def test_no_state_directory_passes(self) -> None:
        self.assertFalse(enginefit.repo_fit(None).stops)
        self.assertFalse(enginefit.repo_fit(os.path.join(self.state, "absent")).stops)

    def test_an_unreadable_record_never_stops(self) -> None:
        for version, revision in (("not a version", None), ("", "many"),
                                  (along_version.CURRENT_PROTOCOL_VERSION, "x19"),
                                  ("<<<<<<< HEAD", "-3")):
            with self.subTest(version=version, revision=revision):
                self._record(version, revision)
                self.assertFalse(enginefit.repo_fit(self.state).stops)

    def test_the_message_names_who_runs_the_remedy(self) -> None:
        self._record(_bumped(along_version.CURRENT_PROTOCOL_VERSION, "minor"))
        text = enginefit.repo_fit(self.state).message()
        self.assertIn("user", text.lower())
        self.assertIn("update --global", text)


class TestLayoutRevision(unittest.TestCase):
    """REQ-8: the revision the migration records."""

    def test_the_revision_is_the_highest_migration_step(self) -> None:
        source = textio.read_text(os.path.join(SCRIPTS_DIR, "migrate_protocol.py"))
        steps = [int(n) for n in re.findall(r"\bStep (\d+)\b", source)]
        self.assertEqual(migration.MIGRATION_REVISION, max(steps),
                         "a new migration step raises migration.MIGRATION_REVISION with it")

    def test_the_record_is_written_and_read_back(self) -> None:
        root = hermetic.make_repo_fixture(test=self)
        state = os.path.join(root, ".along")
        self.assertIsNone(enginefit.read_layout_revision(state))
        mig = migration.Migration(root, dry_run=False)
        mig.record_layout_revision()
        self.assertEqual(enginefit.read_layout_revision(state), migration.MIGRATION_REVISION)

    def test_a_dry_run_writes_nothing(self) -> None:
        root = hermetic.make_repo_fixture(test=self)
        migration.Migration(root, dry_run=True).record_layout_revision()
        self.assertFalse(os.path.exists(os.path.join(root, ".along", migration.LAYOUT_FILENAME)))

    def test_the_revision_file_is_not_an_installation_marker(self) -> None:
        from alongkit import repo
        base = hermetic.temp_dir(self, "marker")
        state = os.path.join(base, ".along")
        os.makedirs(state)
        textio.write_text(os.path.join(state, migration.LAYOUT_FILENAME), "19\n")
        self.assertFalse(repo.is_along_state_dir(state))


class _SourceCase(unittest.TestCase):
    """A small git repository shaped like the Along source, and an install made from it."""

    def setUp(self) -> None:
        self.base = hermetic.temp_dir(self, "copy")
        self.source = os.path.join(self.base, "source")
        self.along_home = os.path.join(self.base, "home", ".along")
        os.makedirs(os.path.join(self.source, "scripts", "alongkit"))
        os.makedirs(os.path.join(self.source, "skills", "along-init"))
        os.makedirs(self.along_home)
        textio.write_text(os.path.join(self.source, "scripts", "along_exec.py"), "print('one')\n")
        textio.write_text(os.path.join(self.source, "scripts", "alongkit", "__init__.py"), "\n")
        textio.write_text(os.path.join(self.source, "skills", "along-init", "SKILL.md"), "# s\n")
        textio.write_text(os.path.join(self.source, "README.md"), "# Source\n")
        self._git(["init", "-q"])
        self._git(["config", "user.name", "along-test"])
        self._git(["config", "user.email", "test@example.invalid"])
        self._commit("chore: initial commit")
        patcher = mock.patch.dict(os.environ, {"ALONG_HOME": self.along_home})
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("ALONG_ENGINE_DIR", None)
        self.homes = install.Homes.defaults(user_home=os.path.join(self.base, "home"),
                                            along=self.along_home)

    def _git(self, args: list[str], cwd: str | None = None) -> str:
        return proc.git(args, cwd=cwd or self.source, check=True).stdout.strip()

    def _commit(self, message: str) -> None:
        self._git(["add", "-A"])
        self._git(["commit", "-q", "-m", message])

    def _install(self) -> dict:
        """What the installer does for the engine: copy the files, then record them."""
        for rel, src in install.engine_files(self.source).items():
            dest = os.path.join(self.homes.bin, rel)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.copy2(src, dest)
        return install.sync_manifest(self.source, self.homes, ("claude",), "9.9.9")

    def _edit_engine(self, text: str = "print('two')\n") -> None:
        textio.write_text(os.path.join(self.source, "scripts", "along_exec.py"), text)


class TestInstallRecord(_SourceCase):
    """REQ-1: what the install records about its source."""

    def test_the_record_names_the_source_commit_tree_and_hash(self) -> None:
        self._install()
        record = enginefit.install_record()
        self.assertTrue(install.same_path(record["source"], self.source))
        self.assertEqual(record["source_commit"], self._git(["rev-parse", "HEAD"]))
        self.assertEqual(record["source_tree"], self._git(["rev-parse", "HEAD:scripts"]))
        self.assertIs(record["source_dirty"], False)
        self.assertEqual(record["engine_hash"],
                         enginefit.engine_hash(os.path.join(self.source, "scripts"), self.source))

    def test_an_install_from_edited_engine_files_is_recorded_as_dirty(self) -> None:
        self._edit_engine()
        self._install()
        self.assertIs(enginefit.install_record()["source_dirty"], True)

    def test_a_source_outside_git_records_no_commit(self) -> None:
        hermetic.rmtree(os.path.join(self.source, ".git"))
        self._install()
        record = enginefit.install_record()
        self.assertEqual(record["source_commit"], "")
        self.assertEqual(record["source_tree"], "")
        self.assertTrue(record["engine_hash"])

    def test_no_install_gives_an_empty_record(self) -> None:
        self.assertEqual(enginefit.install_record(), {})

    def test_the_hash_ignores_the_dashboard_and_compiled_caches(self) -> None:
        before = enginefit.engine_hash(os.path.join(self.source, "scripts"), self.source)
        os.makedirs(os.path.join(self.source, "dashboard"))
        textio.write_text(os.path.join(self.source, "dashboard", "app.py"), "x = 1\n")
        os.makedirs(os.path.join(self.source, "scripts", "alongkit", "__pycache__"))
        textio.write_text(
            os.path.join(self.source, "scripts", "alongkit", "__pycache__", "a.pyc"), "x")
        self.assertEqual(
            before, enginefit.engine_hash(os.path.join(self.source, "scripts"), self.source))


class TestCopyState(_SourceCase):
    """REQ-2: the installed copy against the checkout it came from."""

    def test_a_fresh_install_is_current(self) -> None:
        self._install()
        verdict = enginefit.copy_state(self.source)
        self.assertEqual(verdict.state, enginefit.COPY_CURRENT)
        self.assertFalse(verdict.stops)

    def test_an_uncommitted_engine_edit_does_not_make_the_copy_lag(self) -> None:
        """Work in progress on the engine: the copy still matches the commit."""
        self._install()
        self._edit_engine()
        self.assertEqual(enginefit.copy_state(self.source).state, enginefit.COPY_CURRENT)

    def test_a_committed_engine_change_makes_the_copy_lag(self) -> None:
        self._install()
        self._edit_engine()
        self._commit("feat: engine change")
        verdict = enginefit.copy_state(self.source)
        self.assertEqual(verdict.state, enginefit.COPY_BEHIND)
        self.assertTrue(verdict.stops)
        self.assertIn("update --global", verdict.remedy)
        self.assertIn(self.source.replace("\\", "/"), verdict.remedy.replace("\\", "/"))

    # [debt--agent-refreshes-lagging-copy] who runs the refresh
    AGENT_WORDS = "An agent runs this refresh itself"
    USER_WORDS = "Refreshing the global install is the user's command"

    def _lag_by_a_commit(self) -> None:
        self._install()
        self._edit_engine()
        self._commit("feat: engine change")

    def test_committed_lag_with_a_clean_engine_folder_is_the_agents_step(self) -> None:
        self._lag_by_a_commit()
        verdict = enginefit.copy_state(self.source)
        self.assertEqual(verdict.actor, enginefit.AGENT)
        self.assertIn(self.AGENT_WORDS, verdict.message())
        self.assertNotIn(self.USER_WORDS, verdict.message())
        notice = enginefit.session_notice(self.source)
        self.assertIn(self.AGENT_WORDS, notice)
        self.assertIn("Run the refresh now", notice)
        self.assertNotIn("Tell the user now", notice)

    def test_a_change_outside_the_engine_folder_does_not_take_the_step_from_the_agent(self) -> None:
        self._lag_by_a_commit()
        textio.write_text(os.path.join(self.source, "README.md"), "# Source, in progress\n")
        self.assertEqual(enginefit.copy_state(self.source).actor, enginefit.AGENT)

    def test_committed_lag_with_unfinished_engine_work_stays_with_the_user(self) -> None:
        self._lag_by_a_commit()
        self._edit_engine("print('unfinished')\n")
        verdict = enginefit.copy_state(self.source)
        self.assertEqual(verdict.state, enginefit.COPY_BEHIND)
        self.assertEqual(verdict.actor, enginefit.USER)
        self.assertIn("uncommitted", verdict.detail)
        self.assertIn(self.USER_WORDS, verdict.message())
        self.assertNotIn(self.AGENT_WORDS, verdict.message())
        notice = enginefit.session_notice(self.source)
        self.assertIn("Tell the user now", notice)
        self.assertNotIn("Run the refresh now", notice)

    def test_a_new_untracked_engine_file_stays_with_the_user(self) -> None:
        self._lag_by_a_commit()
        textio.write_text(os.path.join(self.source, "scripts", "along_new.py"), "x = 1\n")
        self.assertEqual(enginefit.copy_state(self.source).actor, enginefit.USER)

    def test_a_dirty_install_that_moved_on_stays_with_the_user(self) -> None:
        self._edit_engine()
        self._install()
        self._edit_engine("print('three')\n")
        self.assertEqual(enginefit.copy_state(self.source).actor, enginefit.USER)

    def test_a_worktree_sees_the_same_actor_as_the_source(self) -> None:
        self._install()
        worktree = os.path.join(self.base, "wt-actor")
        self._git(["worktree", "add", "-q", "-b", "side-actor", worktree])
        self._edit_engine()
        self._commit("feat: engine change")
        self.assertEqual(enginefit.copy_state(worktree).actor, enginefit.AGENT)
        self._edit_engine("print('unfinished')\n")
        self.assertEqual(enginefit.copy_state(worktree).actor, enginefit.USER)

    def test_the_refusal_of_start_wrap_and_done_carries_the_same_words(self) -> None:
        self._lag_by_a_commit()
        text = enginefit.lagging_copy_refusal(self.source, "along wrap", guarded=False)
        self.assertIn(self.AGENT_WORDS, text)
        self._edit_engine("print('unfinished')\n")
        text = enginefit.lagging_copy_refusal(self.source, "along wrap", guarded=False)
        self.assertIn(self.USER_WORDS, text)

    def test_a_commit_outside_the_engine_keeps_the_copy_current(self) -> None:
        self._install()
        textio.write_text(os.path.join(self.source, "README.md"), "# Source, edited\n")
        self._commit("docs: readme")
        self.assertEqual(enginefit.copy_state(self.source).state, enginefit.COPY_CURRENT)

    def test_an_install_from_a_dirty_tree_is_current_before_and_after_its_commit(self) -> None:
        self._edit_engine()
        self._install()
        self.assertEqual(enginefit.copy_state(self.source).state, enginefit.COPY_CURRENT)
        self._commit("feat: engine change")
        self.assertEqual(enginefit.copy_state(self.source).state, enginefit.COPY_CURRENT)

    def test_a_dirty_install_lags_once_the_tree_moves_on(self) -> None:
        self._edit_engine()
        self._install()
        self._edit_engine("print('three')\n")
        self.assertEqual(enginefit.copy_state(self.source).state, enginefit.COPY_BEHIND)

    def test_refreshing_the_copy_makes_it_current_again(self) -> None:
        self._install()
        self._edit_engine()
        self._commit("feat: engine change")
        self._install()
        self.assertEqual(enginefit.copy_state(self.source).state, enginefit.COPY_CURRENT)

    def test_a_worktree_of_the_source_is_judged_by_the_source_checkout(self) -> None:
        self._install()
        worktree = os.path.join(self.base, "wt")
        self._git(["worktree", "add", "-q", "-b", "side", worktree])
        self.assertEqual(enginefit.copy_state(worktree).state, enginefit.COPY_CURRENT)
        self._edit_engine()
        self._commit("feat: engine change")
        self.assertEqual(enginefit.copy_state(worktree).state, enginefit.COPY_BEHIND)

    def test_another_repository_is_not_judged(self) -> None:
        self._install()
        self._edit_engine()
        self._commit("feat: engine change")
        other = hermetic.make_repo_fixture(test=self)
        verdict = enginefit.copy_state(other)
        self.assertEqual(verdict.state, enginefit.COPY_NOT_APPLICABLE)
        self.assertFalse(verdict.stops)

    def test_no_install_is_not_judged(self) -> None:
        self.assertEqual(enginefit.copy_state(self.source).state, enginefit.COPY_NOT_APPLICABLE)

    def test_a_missing_source_is_reported_and_does_not_stop(self) -> None:
        self._install()
        moved = os.path.join(self.base, "moved")
        os.rename(self.source, moved)
        verdict = enginefit.copy_state(moved)
        self.assertEqual(verdict.state, enginefit.COPY_NOT_APPLICABLE)
        self.assertFalse(verdict.stops)
        self.assertEqual(enginefit.describe_install()["source_state"], enginefit.SOURCE_NOT_FOUND)


class TestTreeEngineOnItsOwnRepository(_SourceCase):
    """REQ-3: tree code changes its own repository only while the copy is the same code."""

    def _verdict(self, repo_root: str):
        with mock.patch.object(enginefit.repo, "engines_dir",
                               return_value=os.path.join(self.source, "scripts")):
            return enginefit.tree_engine_on_own_repo(repo_root)

    def test_it_passes_while_the_copy_equals_the_tree(self) -> None:
        self._install()
        self.assertFalse(self._verdict(self.source).stops)

    def test_it_stops_when_the_tree_differs_from_the_copy(self) -> None:
        self._install()
        self._edit_engine()
        verdict = self._verdict(self.source)
        self.assertTrue(verdict.stops)
        self.assertEqual(verdict.state, enginefit.TREE_ENGINE_MIX)
        self.assertEqual(verdict.actor, enginefit.USER)

    def test_another_repository_is_free(self) -> None:
        self._install()
        self._edit_engine()
        other = hermetic.make_repo_fixture(test=self)
        self.assertFalse(self._verdict(other).stops)

    def test_no_installed_copy_is_free(self) -> None:
        self._edit_engine()
        self.assertFalse(self._verdict(self.source).stops)

    def test_the_installed_copy_itself_is_free(self) -> None:
        self._install()
        self._edit_engine()
        with mock.patch.object(enginefit.repo, "engines_dir", return_value=self.homes.bin):
            self.assertFalse(enginefit.tree_engine_on_own_repo(self.source).stops)


class TestTreeEngineFromTheCommandLine(unittest.TestCase):
    """REQ-3 end to end: a real engine in a checkout's `scripts/`, started by its path."""

    MIX = "Two engines must not write one repository's state"
    CREATE = ("issue", "create", "task", "probe-task", "--title", "Probe", "--no-milestone")

    def setUp(self) -> None:
        self.base = hermetic.temp_dir(self, "tree-engine")
        self.source = os.path.join(self.base, "source")
        self.engine = os.path.join(self.source, "scripts")
        for rel, src in install.engine_files(REPO_ROOT).items():
            if rel.startswith("dashboard"):
                continue
            dest = os.path.join(self.engine, rel)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.copy2(src, dest)
        os.makedirs(os.path.join(self.source, ".along", "ISSUES", "done"))
        textio.write_text(os.path.join(self.source, "AGENTS.md"), "# Agents\n")
        textio.write_text(os.path.join(self.source, ".along", migration.STATE_FILENAME),
                          f"{along_version.CURRENT_PROTOCOL_VERSION}\n")
        self.along_home = os.path.join(self.base, "home", ".along")
        self.env = hermetic.isolated_home_env()
        self.env["ALONG_HOME"] = self.along_home
        with mock.patch.dict(os.environ, {"ALONG_HOME": self.along_home}):
            os.environ.pop("ALONG_ENGINE_DIR", None)
            homes = install.Homes.defaults(user_home=os.path.join(self.base, "home"),
                                           along=self.along_home)
            for rel, src in install.engine_files(self.source).items():
                dest = os.path.join(homes.bin, rel)
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                shutil.copy2(src, dest)
            install.sync_manifest(self.source, homes, ("claude",), "9.9.9")
        self.bin = homes.bin

    def _run(self, engine: str, *args: str, cwd: str | None = None):
        return proc.run_capture([sys.executable, os.path.join(engine, "along_exec.py"), *args],
                                cwd=cwd or self.source, env=self.env, timeout=180)

    def _diverge(self) -> None:
        with open(os.path.join(self.engine, "along_brief.py"), "a", encoding="utf-8") as handle:
            handle.write("\n# an engine change the installed copy does not have\n")

    def _created(self) -> bool:
        return os.path.isfile(os.path.join(self.source, ".along", "ISSUES", "task--probe-task.md"))

    def test_the_tree_engine_changes_its_repository_while_the_copy_is_the_same_code(self) -> None:
        res = self._run(self.engine, *self.CREATE)
        self.assertNotIn(self.MIX, res.stdout + res.stderr)
        self.assertTrue(self._created(), res.stdout + res.stderr)

    def test_it_refuses_once_the_tree_differs_and_still_reads(self) -> None:
        self._diverge()
        res = self._run(self.engine, *self.CREATE)
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertIn(self.MIX, res.stderr)
        self.assertIn("update --global", res.stderr)
        self.assertFalse(self._created())
        self.assertEqual(self._run(self.engine, "status").returncode, 0)

    def test_a_tool_script_started_by_its_path_refuses_too(self) -> None:
        self._diverge()
        res = proc.run_capture(
            [sys.executable, os.path.join(self.engine, "along_wrap.py"), "probe",
             "--summary", "s", "--no-decisions"], cwd=self.source, env=self.env, timeout=180)
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertIn(self.MIX, res.stderr)

    def test_the_installed_copy_and_other_repositories_are_not_concerned(self) -> None:
        self._diverge()
        res = self._run(self.bin, *self.CREATE)
        self.assertNotIn(self.MIX, res.stdout + res.stderr)
        self.assertTrue(self._created(), res.stdout + res.stderr)
        consumer = hermetic.make_repo_fixture(test=self)
        other = self._run(self.engine, *self.CREATE, cwd=consumer)
        self.assertNotIn(self.MIX, other.stdout + other.stderr)


class _AlongSourceCase(_SourceCase):
    """The source repository as an Along context with one open issue, installed, then one
    engine commit ahead of the copy."""

    SLUG = "fixture-sample-task"

    def setUp(self) -> None:
        super().setUp()
        issues = os.path.join(self.source, ".along", "ISSUES")
        os.makedirs(os.path.join(issues, "done"))
        textio.write_text(os.path.join(issues, f"task--{self.SLUG}.md"),
                          hermetic.FIXTURE_ISSUE.format(version=along_version.CURRENT_PROTOCOL_VERSION))
        textio.write_text(os.path.join(self.source, ".along", migration.STATE_FILENAME),
                          f"{along_version.CURRENT_PROTOCOL_VERSION}\n")
        textio.write_text(os.path.join(self.source, "AGENTS.md"), "# Agents\n")
        self._commit("chore: along state")
        self._install()
        self.env = hermetic.isolated_home_env()
        self.env["ALONG_HOME"] = self.along_home

    def _lag(self) -> None:
        self._edit_engine()
        self._commit("feat: engine change")

    def _along(self, *args: str, cwd: str | None = None, script: str = "along_exec.py"):
        return proc.run_capture([sys.executable, os.path.join(SCRIPTS_DIR, script), *args],
                                cwd=cwd or self.source, env=self.env, timeout=180)


class TestLaggingCopyBlocksTheLifecycle(_AlongSourceCase):
    """REQ-2: with the copy behind, the ticket lifecycle refuses in the source repository."""

    LAG = "lags behind its source"

    def _assert_refused(self, res) -> None:
        text = res.stdout + res.stderr
        self.assertNotEqual(res.returncode, 0, text)
        self.assertIn(self.LAG, text)
        self.assertIn("update --global", text)

    def test_start_wrap_and_issue_done_refuse(self) -> None:
        self._lag()
        for args in (("start", self.SLUG),
                     ("wrap", self.SLUG, "--summary", "s", "--no-decisions"),
                     ("issue", "done", self.SLUG, "--status", "cancelled")):
            with self.subTest(args=args):
                res = self._along(*args)
                self._assert_refused(res)
                self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertEqual(self._git(["status", "--porcelain", "--", ".along/ISSUES"]), "")

    def test_version_bump_refuses_before_it_writes(self) -> None:
        self._lag()
        res = self._along("patch", script="along_version_bump.py")
        self._assert_refused(res)
        self.assertEqual(self._git(["status", "--porcelain", "--untracked-files=no"]), "")

    def test_a_worktree_of_the_source_refuses_too(self) -> None:
        self._lag()
        worktree = os.path.join(self.base, "wt")
        self._git(["worktree", "add", "-q", "-b", "side", worktree])
        self._assert_refused(self._along("start", self.SLUG, cwd=worktree))

    def test_they_pass_once_the_copy_is_refreshed(self) -> None:
        self._lag()
        self._install()
        for args in (("start", self.SLUG),
                     ("issue", "done", self.SLUG, "--status", "cancelled")):
            with self.subTest(args=args):
                res = self._along(*args)
                self.assertNotIn(self.LAG, res.stdout + res.stderr)

    def test_a_consumer_repository_is_unaffected(self) -> None:
        self._lag()
        consumer = hermetic.make_repo_fixture(test=self)
        res = self._along("start", "fixture-sample-task", cwd=consumer)
        self.assertNotIn(self.LAG, res.stdout + res.stderr)
        status = self._along("status", cwd=consumer)
        self.assertNotIn("[Error]", status.stdout)

    def test_a_reason_passes_and_is_recorded_as_a_bypass(self) -> None:
        self._lag()
        self.assertIn(self.LAG, enginefit.lagging_copy_refusal(self.source, "Start"))
        self.assertIsNone(enginefit.lagging_copy_refusal(
            self.source, "Start", "the user accepts the old copy for this start"))
        from alongkit import gatestats
        stats = gatestats.collect(self.source)
        self.assertIn("engine-copy", str(stats))

    def test_status_shows_an_error_and_still_succeeds(self) -> None:
        self._lag()
        res = self._along("status")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("[Error] The installed Along engine", res.stdout)


class TestDoctorShowsTheInstall(_AlongSourceCase):
    """REQ-6: what doctor says about the installed copy."""

    def _doctor(self, cwd: str | None = None) -> str:
        res = self._along("doctor", cwd=cwd)
        return res.stdout + res.stderr

    def test_a_current_copy(self) -> None:
        out = self._doctor()
        self.assertIn("--- Installed Engine ---", out)
        self.assertIn(self.homes.bin, out)
        self.assertIn(self._git(["rev-parse", "HEAD"])[:8], out)
        self.assertIn("[OK] The installed engine matches its source.", out)

    def test_a_lagging_copy_is_a_failure_in_its_source_and_a_note_elsewhere(self) -> None:
        self._lag()
        out = self._doctor()
        self.assertIn("[FAIL] The installed Along engine", out)
        self.assertIn("update --global", out)
        elsewhere = self._doctor(cwd=hermetic.make_repo_fixture(test=self))
        self.assertIn("[INFO] The installed engine lags behind its source.", elsewhere)
        self.assertNotIn("[FAIL] The installed Along engine", elsewhere)

    def test_a_missing_source(self) -> None:
        consumer = hermetic.make_repo_fixture(test=self)
        os.rename(self.source, os.path.join(self.base, "moved"))
        self.assertIn("[INFO] Source not found", self._doctor(cwd=consumer))

    def test_a_linked_skill_and_a_foreign_driver_path(self) -> None:
        link = os.path.join(self.homes.claude, "skills", "along-init")
        manifest = install.read_manifest(self.homes.engine)
        manifest["files"][install.path_key(link)] = "symlink"
        install.write_manifest(self.homes.engine, manifest)
        _link_directory(self, os.path.join(self.source, "skills", "along-init"), link)
        foreign = os.path.join(self.source, "scripts", "along_merge_driver.py").replace("\\", "/")
        self._git(["config", "merge.along-union.driver", f'"python" "{foreign}" union %O %A %B %P'])
        out = self._doctor()
        self.assertIn("[WARN] Installed as a link into a checkout, not a copy:", out)
        self.assertIn("[WARN] Registered outside the installed engine: merge.along-union.driver", out)


class TestSessionNotice(_AlongSourceCase):
    """REQ-2: the first prompt of a session states the lag to the agent, once."""

    def _prompt(self, root: str, conversation: str = "s-1"):
        from alongkit.hooks import HookEngine, HookEvent, HookEventType
        event = HookEvent(event_type=HookEventType.USER_PROMPT_SUBMIT, workspace_root=root,
                          runtime="claude", conversation_id=conversation)
        return HookEngine(repo_root=root).evaluate(event, repo_root=root)

    def test_the_first_prompt_carries_it_and_the_next_does_not(self) -> None:
        self._lag()
        first = self._prompt(self.source)
        self.assertTrue(first.is_allowed)
        self.assertIn("lags behind its source", first.notice or "")
        self.assertIn("update --global", first.notice)
        self.assertFalse(self._prompt(self.source).notice)
        self.assertIn("lags behind its source", self._prompt(self.source, "s-2").notice or "")

    def test_a_current_copy_and_another_repository_say_nothing(self) -> None:
        self.assertFalse(self._prompt(self.source).notice)
        self._lag()
        self.assertFalse(self._prompt(hermetic.make_repo_fixture(test=self)).notice)

    def test_the_prompt_is_still_recorded_as_the_users(self) -> None:
        from alongkit import session
        from alongkit.hooks import predicates
        self._lag()
        self._prompt(self.source)
        key = session.session_key("claude", "s-1")
        self.assertIsNotNone(session.last_user_prompt_at(self.source, key))
        self.assertIn("turn_baseline", predicates.load_activity_trace(self.source, key))


class TestReadOnlyCommands(unittest.TestCase):
    """REQ-4: the one list of commands a stop lets through."""

    def test_reading_commands_are_read_only(self) -> None:
        for argv in (["status"], ["doctor"], ["doctor", "entities"], ["--version"], ["--help"],
                     ["issue", "show", "x"], ["issue", "list"], ["issue", "find", "x"],
                     ["plan", "status"], ["gates", "stats"], ["gates", "denials"],
                     ["kb-search", "term"], ["config", "show"], ["lint"],
                     ["scratch", "state", "x"], ["start", "--help"], ["wrap", "-h"],
                     ["sanitize"], ["test"], ["hook", "run"], ["graph", "impact", "x"]):
            with self.subTest(argv=argv):
                self.assertTrue(enginefit.is_read_only(argv))

    def test_everything_else_is_state_changing(self) -> None:
        for argv in (["start", "x"], ["wrap", "x"], ["commit"], ["issue", "done", "x"],
                     ["issue", "create", "x"], ["issue"], ["plan", "approve", "x"],
                     ["scratch", "update", "x"], ["version-bump"], ["init"],
                     ["gates", "ack"], ["config", "set"], ["some-new-command"], [],
                     ["sanitize", "--write"], ["doctor", "--fix"], ["hook", "install"]):
            with self.subTest(argv=argv):
                self.assertFalse(enginefit.is_read_only(argv))

    def test_the_remedy_for_an_old_repository_is_named(self) -> None:
        self.assertTrue(enginefit.is_migration_command(["update"]))
        self.assertTrue(enginefit.is_migration_command(["migrate", "--apply"]))
        self.assertFalse(enginefit.is_migration_command(["wrap"]))


class TestRequireFit(unittest.TestCase):
    """The single call the router and the tool scripts make."""

    def _repo(self, version: str) -> str:
        return hermetic.make_repo_fixture(protocol_version=version, test=self)

    def _write_state(self, root: str, version: str) -> None:
        textio.write_text(os.path.join(root, ".along", migration.STATE_FILENAME), f"{version}\n")

    def test_a_state_change_on_a_newer_repository_is_refused(self) -> None:
        from alongkit.exceptions import ValidationError
        root = self._repo(along_version.CURRENT_PROTOCOL_VERSION)
        self._write_state(root, _bumped(along_version.CURRENT_PROTOCOL_VERSION, "patch"))
        with self.assertRaises(ValidationError) as raised:
            enginefit.require_fit(root, ["wrap", "x"])
        self.assertEqual(raised.exception.exit_code, 2)
        enginefit.require_fit(root, ["status"])
        with self.assertRaises(ValidationError):
            enginefit.require_fit(root, ["update"])

    def test_below_the_range_only_the_migration_runs(self) -> None:
        from alongkit.exceptions import ValidationError
        root = self._repo(along_version.CURRENT_PROTOCOL_VERSION)
        self._write_state(root, "1.0.0")
        with self.assertRaises(ValidationError):
            enginefit.require_fit(root, ["wrap", "x"])
        enginefit.require_fit(root, ["update"])
        enginefit.require_fit(root, ["migrate", "--apply"])
        enginefit.require_fit(root, ["doctor"])

    def test_a_fitting_repository_is_not_refused(self) -> None:
        root = self._repo(along_version.CURRENT_PROTOCOL_VERSION)
        self._write_state(root, along_version.CURRENT_PROTOCOL_VERSION)
        enginefit.require_fit(root, ["wrap", "x"])

    def test_a_folder_without_along_is_not_refused(self) -> None:
        enginefit.require_fit(hermetic.temp_dir(self, "bare"), ["init"])


class TestTheStopFromTheCommandLine(unittest.TestCase):
    """REQ-4 end to end: the router, a tool script started directly, doctor, the migration."""

    def setUp(self) -> None:
        self.root = hermetic.make_repo_fixture(test=self)
        self.env = hermetic.isolated_home_env()
        self.env["ALONG_HOME"] = hermetic.temp_dir(self, "home")
        self.newer = _bumped(along_version.CURRENT_PROTOCOL_VERSION, "patch")

    def _record(self, version: str) -> None:
        textio.write_text(os.path.join(self.root, ".along", migration.STATE_FILENAME), f"{version}\n")

    def _run(self, script: str, *args: str):
        return proc.run_capture([sys.executable, os.path.join(SCRIPTS_DIR, script), *args],
                                cwd=self.root, env=self.env, timeout=180)

    def test_the_router_refuses_a_state_change_and_still_reads(self) -> None:
        self._record(self.newer)
        refused = self._run("along_exec.py", "issue", "create", "task", "x", "--title", "X")
        self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
        self.assertIn(self.newer, refused.stderr)
        self.assertIn("update --global", refused.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.root, ".along", "ISSUES", "task--x.md")))
        for args in (("status",), ("issue", "list"), ("plan", "status")):
            with self.subTest(args=args):
                res = self._run("along_exec.py", *args)
                self.assertNotIn(self.newer, res.stderr, res.stdout + res.stderr)

    def test_update_and_migrate_are_refused_on_a_newer_repository(self) -> None:
        self._record(self.newer)
        for args in (("update",), ("migrate", "--apply")):
            with self.subTest(args=args):
                res = self._run("along_exec.py", *args)
                self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertEqual(migration.read_state(os.path.join(self.root, ".along")), self.newer)

    def test_tool_scripts_started_directly_refuse_too(self) -> None:
        self._record(self.newer)
        for script, args in (("along_wrap.py", ("fixture-sample-task", "--summary", "s",
                                               "--no-decisions")),
                             ("along_commit.py", ("-m", "x")),
                             ("migrate_protocol.py", (self.root, "--apply"))):
            with self.subTest(script=script):
                res = self._run(script, *args)
                self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
                self.assertIn(self.newer, res.stderr)

    def test_doctor_reports_the_stop_as_a_failure(self) -> None:
        self._record(self.newer)
        res = self._run("along_exec.py", "doctor")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("[FAIL] This repository is at Along protocol v" + self.newer, res.stdout)

    def test_below_the_range_the_migration_runs_and_records_the_revision(self) -> None:
        self._record("4.0.0")
        refused = self._run("along_exec.py", "issue", "create", "task", "x", "--title", "X")
        self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
        self.assertIn("along update", refused.stderr)
        res = self._run("along_exec.py", "migrate", "--apply")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        state = os.path.join(self.root, ".along")
        self.assertEqual(migration.read_state(state), along_version.CURRENT_PROTOCOL_VERSION)
        self.assertEqual(enginefit.read_layout_revision(state), migration.MIGRATION_REVISION)

    def test_a_current_repository_without_the_revision_gets_it_on_the_next_migration(self) -> None:
        self._record(along_version.CURRENT_PROTOCOL_VERSION)
        state = os.path.join(self.root, ".along")
        dry = self._run("migrate_protocol.py", self.root, "--dry-run")
        self.assertEqual(dry.returncode, 0, dry.stdout + dry.stderr)
        self.assertIsNone(enginefit.read_layout_revision(state))
        res = self._run("migrate_protocol.py", self.root, "--apply")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(enginefit.read_layout_revision(state), migration.MIGRATION_REVISION)
        again = self._run("migrate_protocol.py", self.root, "--apply")
        self.assertIn("nothing to do", again.stdout)


class TestOnePlace(unittest.TestCase):
    """REQ-5: the comparisons exist in `enginefit` and nowhere else."""

    #: A name, and the modules that may mention it besides `enginefit`: the one that
    #: defines it and the ones that write the value.
    OWNERS = {
        "MIGRATION_REVISION": {"alongkit/migration.py"},
        "MIN_SUPPORTED_PROTOCOL_VERSION": {"alongkit/version.py", "along_version_bump.py"},
        "LAYOUT_FILENAME": {"alongkit/migration.py", "alongkit/lifecycle.py"},
        ".layout-revision": {"alongkit/migration.py"},
        "source_tree": {"alongkit/install.py"},
        "source_commit": {"alongkit/install.py"},
        "engine_hash": {"alongkit/install.py"},
        "is_protocol_supported": {"alongkit/version.py"},
    }

    def test_no_other_module_reads_these_values(self) -> None:
        offenders = []
        for current, dirs, files in os.walk(SCRIPTS_DIR):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for name in files:
                if not name.endswith(".py"):
                    continue
                path = os.path.join(current, name)
                rel = os.path.relpath(path, SCRIPTS_DIR).replace("\\", "/")
                if rel == "alongkit/enginefit.py":
                    continue
                text = textio.read_text(path)
                for token, owners in self.OWNERS.items():
                    if token in text and rel not in owners:
                        offenders.append(f"{rel}: {token}")
        self.assertEqual(offenders, [],
                         "compare engine, repository and install through alongkit.enginefit")


if __name__ == "__main__":
    unittest.main()
