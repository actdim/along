#!/usr/bin/env python3
"""
tests/test_subproject_model.py - [bug--subproject-model-overdetection].

Per [ADR-2026-10-06--subproject-boundary-is-git-or-explicit-init]: a package manifest is no
subproject (update offers no init and creates no context, the subproject-boundary gate ignores
a bare `package.json`), monorepo root markers are recognized, nested installs without `.git`
are reported (unless marked intentional) and left untouched, gate excludes match relative to
the owning context, sibling contexts resolve entity references, and a bound issue's
`write_scope` / `allowed_roots` cover edits outside its subproject. Throwaway directories only.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from alongkit import bootstrap
bootstrap.ensure_deps()

from alongkit import entities, repo, session, textio
from alongkit.hooks import containment
from alongkit.hooks.predicates import (
    check_active_issue,
    check_mutation_authorization,
    check_subproject_boundary,
)

import hermetic
from test_entity_reference_integrity import _er_git, _er_issue, _er_write
from test_subproject_and_team_gates import KEY, Workspace, _put_issue, _write_event

UPDATE = os.path.join(SCRIPTS_DIR, "along_update.py")


def _scoped_issue(ctx: str, key: str, write_scope=(), allowed_roots=()) -> None:
    itype, slug = key.split("--", 1)
    textio.write_text(os.path.join(ctx, ".along", "ISSUES", f"{key}.md"),
                      f"---\nslug: {slug}\ntype: {itype}\nstatus: in-progress\n"
                      f"write_scope: [{', '.join(write_scope)}]\n"
                      f"allowed_roots: [{', '.join(allowed_roots)}]\n---\n\n# {slug}\n")


class TestContextRelativeExcludes(Workspace):
    """REQ-6: a sibling subproject's Along state passes; its scripts and sources do not."""

    def setUp(self):
        super().setUp()
        self.api = os.path.join(self.root, "api")
        os.makedirs(os.path.join(self.api, ".along", "ISSUES"))
        _put_issue(self.web, "feat--web-form")

    def test_other_subproject_state_passes_issue_anchoring(self):
        self.start(self.web, "feat--web-form")
        for rel in ("api/.along/ISSUES/feat--api-new.md", "api/.along/SESSIONS/2026/s.md",
                    "api/docs/topic--x.md"):
            self.assertIsNone(check_active_issue(_write_event(self.root, rel), self.root), rel)
        for rel in ("api/.along/scripts/test.py", "api/src/server.py"):
            self.assertIn("require-active-issue", check_active_issue(_write_event(self.root, rel), self.root), rel)

    def test_other_subproject_issue_passes_plan_gate_before_approval(self):
        self.start(self.web, "feat--web-form", approved=False)
        edit = _write_event(self.root, "api/.along/ISSUES/feat--api-new.md")
        self.assertIsNone(check_mutation_authorization(edit, self.root))
        self.assertIsNotNone(check_mutation_authorization(_write_event(self.root, "api/src/a.py"), self.root))


class TestBoundIssueScope(Workspace):
    """REQ-8: `write_scope` / `allowed_roots` of the bound subproject issue cover outside edits."""

    def setUp(self):
        super().setUp()
        _scoped_issue(self.web, "feat--web-form", write_scope=["../tests"])
        self.start(self.web, "feat--web-form")

    def test_scope_covers_edit_outside_the_subproject(self):
        self.assertIsNone(check_active_issue(_write_event(self.root, "tests/test_form.py"), self.root))
        message = check_active_issue(_write_event(self.root, "other/a.py"), self.root)
        self.assertIn("outside that subproject", message)
        self.assertIn("--write-scope", message)

    def test_containment_reads_the_bound_issue_and_keeps_its_context(self):
        policy = containment.build_policy(self.root, session_key=KEY)
        canon = containment.canonical
        self.assertTrue(policy.can_write(canon(os.path.join(self.root, "tests", "t.py"))))
        self.assertTrue(policy.can_write(canon(os.path.join(self.web, "src", "form.ts"))))
        self.assertFalse(policy.can_write(canon(os.path.join(self.root, "other", "a.py"))))


class TestBoundaryIgnoresBareManifest(Workspace):
    """REQ-5: a `package.json` folder without `.along/` is not a subproject."""

    def test_root_entity_write_from_manifest_folder(self):
        # The shell cwd no longer decides [bug--subproject-boundary-cwd-context]; an unbound
        # session may write root entities from anywhere.
        lib = os.path.join(self.root, "lib")
        os.makedirs(lib)
        textio.write_text(os.path.join(lib, "package.json"), "{}\n")
        edit = _write_event(self.root, ".along/ISSUES/feat--root-new.md")
        for cwd in (lib, self.web, self.root):
            with self.subTest(cwd=cwd), mock.patch("os.getcwd", return_value=cwd):
                self.assertIsNone(check_subproject_boundary(edit, self.root))


class TestSiblingReferences(unittest.TestCase):
    """REQ-7: entities of sibling subprojects resolve; a real dangling reference still fails."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="along_siblings_")
        _er_git(self.root, "init", "-q")
        self.web = os.path.join(self.root, "apps", "webapp")
        self.server = os.path.join(self.root, "apps", "server")
        _er_write(self.server, ".along/ISSUES/feat--catalog-import.md",
                  _er_issue("catalog-import", milestone=""))
        _er_write(self.web, ".along/ISSUES/feat--catalog-view.md",
                  _er_issue("catalog-view", milestone="", blocked_by=["feat--catalog-import"]))

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_sibling_reference_resolves(self):
        self.assertIn("feat--catalog-import", entities.sibling_entity_keys(self.web))
        self.assertEqual(entities.validate_entities(self.web)["errors"], [])
        messages = [m for _, m in entities.validate_entities(self.web, siblings=False)["errors"]]
        self.assertIn("dangling blocked_by reference: 'feat--catalog-import'", messages)

    def test_real_dangling_and_nested_repository_stay_out(self):
        nested = os.path.join(self.root, "apps", "vendored")
        os.makedirs(os.path.join(nested, ".git"))
        _er_write(nested, ".along/ISSUES/feat--vendored-task.md", _er_issue("vendored-task", milestone=""))
        _er_write(self.web, ".along/ISSUES/feat--catalog-view.md",
                  _er_issue("catalog-view", milestone="", blocked_by=["feat--vendored-task"]))
        self.assertNotIn("feat--vendored-task", entities.sibling_entity_keys(self.web))
        messages = [m for _, m in entities.validate_entities(self.web)["errors"]]
        self.assertEqual(messages, ["dangling blocked_by reference: 'feat--vendored-task'"])

    def test_git_top_has_no_siblings(self):
        self.assertEqual(entities.sibling_entity_keys(self.root), set())


class TestDiscoveryHelpers(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="along_discovery_")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_monorepo_root_markers(self):
        self.assertEqual(repo.monorepo_root_markers(self.root), [])
        textio.write_text(os.path.join(self.root, "App.sln"), "\n")
        textio.write_text(os.path.join(self.root, "Directory.Packages.props"), "<Project/>\n")
        textio.write_text(os.path.join(self.root, "Cargo.toml"), "[workspace]\nmembers = []\n")
        self.assertEqual(repo.monorepo_root_markers(self.root),
                         ["App.sln", "Directory.Packages.props", "Cargo.toml [workspace]"])
        self.assertNotIn("Directory.Build.props", repo.STANDARD_MANIFESTS)

    def test_nested_contexts_reported_unless_intentional(self):
        for name in ("LibA", "LibB", "ext"):
            _er_write(self.root, f"{name}/.along/ISSUES/feat--x.md", "x\n")
        os.makedirs(os.path.join(self.root, "ext", ".git"))
        found = [os.path.basename(p) for p in repo.find_unmarked_nested_contexts(self.root)]
        self.assertEqual(found, ["LibA", "LibB"])
        textio.write_text(os.path.join(self.root, "LibB", ".along", "config.yaml"),
                          "version: 1\nsubproject:\n  intentional: true\n")
        found = [os.path.basename(p) for p in repo.find_unmarked_nested_contexts(self.root)]
        self.assertEqual(found, ["LibA"])
        self.assertEqual([os.path.basename(p) for p in repo.find_nested_git_roots(self.root)], ["ext"])

    def test_lone_agents_md_does_not_start_a_context(self):
        _er_write(self.root, ".along/ISSUES/feat--x.md", "x\n")
        guide = os.path.join(self.root, "pkg")
        _er_write(guide, "AGENTS.md", "# guide\n")
        self.assertEqual(os.path.normcase(repo.find_repo_root(guide)),
                         os.path.normcase(os.path.abspath(self.root)))
        self.assertFalse(repo.is_installed(guide))
        self.assertEqual(repo.find_agent_contexts(self.root), [os.path.abspath(self.root)])


class TestUpdateInSolutionRepository(unittest.TestCase):
    """REQ-1..REQ-3: one root context; no init hint for project folders; nested installs kept."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="along_solution_")
        _er_git(self.root, "init", "-q")
        textio.write_text(os.path.join(self.root, "App.sln"), "\n")
        textio.write_text(os.path.join(self.root, "Directory.Packages.props"), "<Project/>\n")
        textio.write_text(os.path.join(self.root, "AGENTS.md"), "# App\n\n## Project specifics\n")
        _er_write(self.root, ".along/ISSUES/feat--root-task.md", _er_issue("root-task", milestone=""))
        for name in ("LibA", "LibB", "LibC"):
            textio.write_text(os.path.join(self.root, name, f"{name}.csproj"), "<Project/>\n")
        self.legacy_issue = _er_write(self.root, "LibC/.along/ISSUES/feat--legacy-task.md",
                                      _er_issue("legacy-task", milestone=""))
        os.makedirs(os.path.join(self.root, "ext", ".git"))

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_update_creates_no_context_and_keeps_existing_nested_install(self):
        res = subprocess.run([sys.executable, UPDATE, self.root, "--local-only", "--no-hooks"],
                             capture_output=True, text=True, encoding="utf-8", errors="replace",
                             stdin=subprocess.DEVNULL)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        for name in ("LibA", "LibB"):
            self.assertFalse(os.path.exists(os.path.join(self.root, name, ".along")), name)
            self.assertFalse(os.path.exists(os.path.join(self.root, name, "AGENTS.md")), name)
            self.assertNotIn(name, res.stdout)
        self.assertTrue(os.path.isfile(self.legacy_issue))
        self.assertIn("- ext (run 'along init' there only if", res.stdout)
        self.assertNotIn("/along-init", res.stdout)


class TestWorkspaceRootOf(unittest.TestCase):
    """[bug--nested-subproject-test-run] workspace membership stops at git boundaries."""

    def setUp(self):
        self.root = hermetic.temp_dir(self, "wsroot")
        os.makedirs(os.path.join(self.root, ".git"))

    def test_member_of_pnpm_workspace(self):
        textio.write_text(os.path.join(self.root, "pnpm-workspace.yaml"), "packages:\n  - packages/*\n")
        member = os.path.join(self.root, "packages", "a")
        textio.write_text(os.path.join(member, "package.json"), "{}\n")
        self.assertEqual(repo.workspace_root_of(member), os.path.abspath(self.root))

    def test_member_of_package_json_workspaces(self):
        textio.write_text(os.path.join(self.root, "package.json"),
                          json.dumps({"workspaces": ["packages/*"]}) + "\n")
        member = os.path.join(self.root, "packages", "a")
        os.makedirs(member)
        self.assertEqual(repo.workspace_root_of(member), os.path.abspath(self.root))

    def test_pnpm_settings_file_without_packages_is_no_workspace(self):
        """[task--pnpm-12-support] pnpm 12 keeps the settings of a single package in this file."""
        marker = os.path.join(self.root, "pnpm-workspace.yaml")
        member = os.path.join(self.root, "packages", "a")
        os.makedirs(member)
        for text in ("allowBuilds:\n  esbuild: false\n", "# packages: none\nallowBuilds:\n  packages: true\n", ""):
            with self.subTest(text=text):
                textio.write_text(marker, text)
                self.assertEqual(repo.monorepo_root_markers(self.root), [])
                self.assertIsNone(repo.workspace_root_of(member))
        for text in ("allowBuilds:\n  esbuild: false\npackages:\n  - packages/*\n", "\"packages\": ['packages/*']\n"):
            with self.subTest(text=text):
                textio.write_text(marker, text)
                self.assertEqual(repo.monorepo_root_markers(self.root), ["pnpm-workspace.yaml"])

    def test_workspace_root_itself_is_none(self):
        textio.write_text(os.path.join(self.root, "pnpm-workspace.yaml"), "packages:\n  - packages/*\n")
        self.assertIsNone(repo.workspace_root_of(self.root))

    def test_submodule_boundary_is_none(self):
        textio.write_text(os.path.join(self.root, "pnpm-workspace.yaml"), "packages:\n  - packages/*\n")
        sub = os.path.join(self.root, "sub")
        textio.write_text(os.path.join(sub, ".git"), "gitdir: ../.git/modules/sub\n")
        member = os.path.join(sub, "pkg")
        os.makedirs(member)
        self.assertIsNone(repo.workspace_root_of(member))
        self.assertIsNone(repo.workspace_root_of(sub))

    def test_no_marker_is_none(self):
        member = os.path.join(self.root, "a", "b")
        os.makedirs(member)
        self.assertIsNone(repo.workspace_root_of(member))


class TestSessionScope(Workspace):
    """[feat--multi-subproject-scope] REQ-1, REQ-2: session scope and subproject umbrella."""

    def setUp(self):
        self.home = hermetic.along_home(self)
        super().setUp()
        os.environ["ALONG_HOME"] = self.home
        self.tpl = os.path.join(self.web, "templates", "app")
        self.api = os.path.join(self.root, "api")
        for ctx in (self.tpl, self.api):
            os.makedirs(os.path.join(ctx, ".along", "ISSUES"))
            os.makedirs(os.path.join(ctx, ".along", ".session"))
        _put_issue(self.web, "feat--web-form")
        _put_issue(self.tpl, "feat--tpl")
        _put_issue(self.api, "feat--api-part")

    def test_parent_and_nested_subproject_edits_pass_in_one_session(self):
        self.start(self.web, "feat--web-form")
        session.add_session_scope(self.root, KEY, "webapp/templates/app:feat--tpl")
        for rel in ("webapp/src/a.ts", "webapp/templates/app/x.ts"):
            edit = _write_event(self.root, rel)
            self.assertIsNone(check_active_issue(edit, self.root), rel)
            self.assertIsNone(check_subproject_boundary(edit, self.root), rel)

    def test_switching_active_issue_keeps_scope(self):
        _put_issue(self.web, "feat--web-other")
        self.start(self.web, "feat--web-form")
        session.add_session_scope(self.root, KEY, "webapp/templates/app:feat--tpl")
        session.init_session(self.web, "web-other", execution_mode="direct", total_steps=1)
        session.bind_session(self.web, "web-other", key=KEY, approved=True)
        binding = session.load_binding(self.root, KEY)
        self.assertEqual(binding.get("slug"), "web-other")
        self.assertEqual(
            binding.get("scope"),
            {"issues": ["webapp/templates/app:feat--tpl"], "paths": []},
        )
        edit = _write_event(self.root, "webapp/templates/app/x.ts")
        self.assertIsNone(check_active_issue(edit, self.root))
        self.assertIsNone(check_subproject_boundary(edit, self.root))

    def test_umbrella_in_subproject_context_covers_child(self):
        _put_issue(self.web, "feat--web-form", children=["templates/app:feat--tpl"])
        self.start(self.web, "feat--web-form")
        edit = _write_event(self.root, "webapp/templates/app/x.ts")
        self.assertIsNone(check_active_issue(edit, self.root))
        self.assertIsNone(check_subproject_boundary(edit, self.root))

    def test_unscoped_sibling_subproject_still_denied(self):
        self.start(self.web, "feat--web-form")
        edit = _write_event(self.root, "api/src/s.py")
        self.assertIn("[gate: require-active-issue]", check_active_issue(edit, self.root))
        self.assertIn("[gate: subproject-boundary]", check_subproject_boundary(edit, self.root))

    def test_closed_scope_issue_covers_nothing(self):
        _put_issue(self.tpl, "feat--tpl", status="done")
        self.start(self.web, "feat--web-form")
        session.add_session_scope(self.root, KEY, "webapp/templates/app:feat--tpl")
        edit = _write_event(self.root, "webapp/templates/app/x.ts")
        self.assertIn("[gate: require-active-issue]", check_active_issue(edit, self.root))
        self.assertIn("[gate: subproject-boundary]", check_subproject_boundary(edit, self.root))

    def test_scope_path_does_not_bypass_subproject_boundary(self):
        self.start(self.web, "feat--web-form")
        session.add_session_scope(self.root, KEY, "api/src")
        edit = _write_event(self.root, "api/src/s.py")
        self.assertIsNone(check_active_issue(edit, self.root))
        self.assertIn("[gate: subproject-boundary]", check_subproject_boundary(edit, self.root))

    def test_denial_messages_name_session_scope_command(self):
        self.start(self.web, "feat--web-form")
        edit = _write_event(self.root, "api/src/s.py")
        self.assertIn("along session scope add", check_active_issue(edit, self.root))
        self.assertIn("along session scope add", check_subproject_boundary(edit, self.root))

    def test_binding_with_only_scope_is_kept(self):
        self.start(self.web, "feat--web-form")
        session.add_session_scope(self.root, KEY, "webapp/templates/app:feat--tpl")
        binding_path = os.path.join(self.root, ".along", ".session", "bindings", f"{KEY}.json")
        binding = session.load_binding(self.root, KEY)
        binding["slug"] = None
        session._save_or_drop_binding(self.root, KEY, binding)
        self.assertTrue(os.path.isfile(binding_path))
        self.assertEqual(session.clear_session_scope(self.root, KEY), 1)
        self.assertFalse(os.path.exists(binding_path))

    def test_session_scope_never_narrows_containment(self):
        self.start(self.web, "feat--web-form")
        session.add_session_scope(self.root, KEY, "webapp/templates/app:feat--tpl")
        session.add_session_scope(self.root, KEY, "webapp/docs")
        policy = containment.build_policy(self.root, session_key=KEY)
        self.assertEqual(policy.write_scope, [])
        self.assertTrue(policy.can_write(os.path.join(self.root, "other", "a.py")))

    def test_session_scope_extends_declared_write_scope(self):
        _scoped_issue(self.web, "feat--web-form", write_scope=["src"])
        self.start(self.web, "feat--web-form")
        session.add_session_scope(self.root, KEY, "api:feat--api-part")
        session.add_session_scope(self.root, KEY, "shared/util")
        policy = containment.build_policy(self.root, session_key=KEY)
        self.assertTrue(policy.can_write(os.path.join(self.web, "src", "a.ts")))
        self.assertTrue(policy.can_write(os.path.join(self.api, "s.py")))
        self.assertTrue(policy.can_write(os.path.join(self.root, "shared", "util", "u.py")))
        self.assertFalse(policy.can_write(os.path.join(self.root, "other", "a.py")))


if __name__ == "__main__":
    unittest.main()
