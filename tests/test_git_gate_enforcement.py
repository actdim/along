#!/usr/bin/env python3
"""
tests/test_git_gate_enforcement.py - runtime-agnostic gates via git hooks and CI.

Covers [feat--git-level-gate-enforcement]: the `enforcement` catalogue field, the
commit-time checks in `alongkit.gitgates` (added-line typography / conflict markers /
anti-stub, issue binding, AI co-author trailers, projection freshness), the opt-in hook
installer (chaining, core.hooksPath, uninstall), and real `git commit` runs through the
installed hooks in throwaway repositories. Nothing touches the live repository.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import hermetic
from alongkit import bootstrap
bootstrap.ensure_deps()

from alongkit import gitgates, proc
from alongkit.hooks.declarative import DEFAULT_GATES_FILE, load_gate_definitions, parse_gate_dict
from alongkit.hooks.traceability import audit_traceability, format_traceability_report

EM_DASH = chr(0x2014)
AI_TRAILER = "Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"


def _gg_diff(path, *added, start=1):
    body = [f"diff --git a/{path} b/{path}", f"--- a/{path}", f"+++ b/{path}",
            f"@@ -0,0 +{start},{len(added)} @@"]
    body += [f"+{line}" for line in added]
    return "\n".join(body) + "\n"


def _gg_issue(slug, status="open"):
    return (
        "---\nprotocol: along\n"
        f"slug: {slug}\ntype: feat\nstatus: {status}\npriority: medium\n"
        "created: 2026-09-20\nupdated: 2026-09-20\ntags: [git]\n---\n\n"
        f"# {slug}\n\nBody.\n"
    )


def _gg_git(cwd, *args, check=True):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", check=check)


def _gg_write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


class TestEntityDeletionByDiff(unittest.TestCase):
    """Entity records cannot leave the tree at pre-commit or in CI; the engine's own moves pass.
    [debt--gates-drop-command-parsing] REQ-5"""

    def setUp(self):
        self.root = hermetic._mkdtemp_outside_repo(prefix=f"{hermetic.TEST_PREFIX}entity-del-")
        self.addCleanup(hermetic.rmtree, self.root)
        _gg_git(self.root, "init", "-q")
        _gg_git(self.root, "config", "user.email", "t@example.com")
        _gg_git(self.root, "config", "user.name", "t")
        # The board names every ticket, as the compiled projection does.
        _gg_write(os.path.join(self.root, ".along", "ISSUES.md"),
                  "# Active Issues\n\n- feat--alpha-work\n- feat--beta-work\n- feat--nested-work\n")
        for slug in ("alpha-work", "beta-work"):
            _gg_write(self._ticket(slug), _gg_issue(slug))
        _gg_write(os.path.join(self.root, ".along", "DECISIONS", "ADR-2026-01-01--sample.md"),
                  "---\nprotocol: along\nslug: sample\ntype: decision\nstatus: accepted\n---\n\n# ADR\n")
        _gg_write(os.path.join(self.root, "sub", ".along", "ISSUES", "feat--nested-work.md"), _gg_issue("nested-work"))
        self._commit("chore: seed entities")

    def _ticket(self, slug, done=False):
        parts = [self.root, ".along", "ISSUES"] + (["done"] if done else []) + [f"feat--{slug}.md"]
        return os.path.join(*parts)

    def _commit(self, message):
        _gg_git(self.root, "add", "-A")
        _gg_git(self.root, "commit", "-q", "-m", message)

    def _staged(self):
        _gg_git(self.root, "add", "-A")
        return [v for v in gitgates.check_entity_deletions(self.root, "git", "HEAD")]

    def test_git_rm_of_records_is_refused(self):
        _gg_git(self.root, "rm", "-q", ".along/ISSUES/feat--alpha-work.md",
                ".along/DECISIONS/ADR-2026-01-01--sample.md", "sub/.along/ISSUES/feat--nested-work.md")
        found = sorted(v.location for v in self._staged())
        self.assertEqual(found, [".along/DECISIONS/ADR-2026-01-01--sample.md",
                                 ".along/ISSUES/feat--alpha-work.md",
                                 "sub/.along/ISSUES/feat--nested-work.md"])
        self.assertTrue(all("along issue supersede" in v.message for v in self._staged()))

    def test_done_ticket_deletion_is_refused(self):
        os.makedirs(os.path.dirname(self._ticket("alpha-work", done=True)), exist_ok=True)
        os.replace(self._ticket("alpha-work"), self._ticket("alpha-work", done=True))
        self._commit("chore: done alpha-work")
        os.remove(self._ticket("alpha-work", done=True))
        self.assertEqual([v.location for v in self._staged()], [".along/ISSUES/done/feat--alpha-work.md"])

    def test_move_into_done_with_rewritten_front_matter_passes(self):
        text = open(self._ticket("alpha-work"), encoding="utf-8").read().replace("status: open", "status: done")
        _gg_write(self._ticket("alpha-work", done=True), text + "\nClosed.\n")
        os.remove(self._ticket("alpha-work"))
        self.assertEqual(self._staged(), [])

    def test_engine_rename_supersede_and_delete_pass(self):
        from alongkit import entities
        entities.rename_issue(self.root, "alpha-work", "feat--gamma-work")
        self.assertEqual(self._staged(), [])
        self._commit("chore: rename")
        entities.supersede_issue(self.root, "gamma-work", "beta-work")
        self.assertEqual(self._staged(), [])
        self._commit("chore: supersede")
        _gg_write(self._ticket("mistake-work"), _gg_issue("mistake-work"))
        self._commit("chore: seed one more")
        entities.delete_issue(self.root, "mistake-work")
        self.assertEqual(self._staged(), [])

    def test_ci_range_delete_then_restore_passes_and_bypass_authorises(self):
        base = _gg_git(self.root, "rev-parse", "HEAD").stdout.strip()
        os.remove(self._ticket("alpha-work"))
        self._commit("chore: drop alpha")
        _gg_write(self._ticket("alpha-work"), _gg_issue("alpha-work"))
        self._commit("chore: restore alpha")
        self.assertEqual(gitgates.check_entity_deletions(self.root, "ci", base, target="HEAD"), [])
        os.remove(self._ticket("beta-work"))
        self._commit("chore: drop beta")
        found = gitgates.check_entity_deletions(self.root, "ci", base, target="HEAD")
        self.assertEqual([v.location for v in found], [".along/ISSUES/feat--beta-work.md"])
        base2 = _gg_git(self.root, "rev-parse", "HEAD").stdout.strip()
        os.remove(os.path.join(self.root, ".along", "DECISIONS", "ADR-2026-01-01--sample.md"))
        self._commit("chore: retire\n\nAlong-Bypass: entity_deletion_protection; verified; user asked")
        self.assertEqual(gitgates.check_entity_deletions(self.root, "ci", base2, target="HEAD"), [])

    def test_disabled_gate_reports_nothing(self):
        os.remove(self._ticket("beta-work"))
        from unittest import mock
        with mock.patch.object(gitgates, "_definitions", return_value={}):
            self.assertEqual(self._staged(), [])


class TestEnforcementCatalogue(unittest.TestCase):
    def test_default_is_runtime_and_unknown_layer_rejected(self):
        self.assertEqual(parse_gate_dict({"id": "x"}).enforcement, ["runtime"])
        self.assertEqual(parse_gate_dict({"id": "x", "enforcement": "ci"}).enforcement, ["ci"])
        with self.assertRaises(ValueError):
            parse_gate_dict({"id": "x", "enforcement": ["runtime", "cron"]})

    def test_commit_time_subset_declares_git_and_ci(self):
        by_id = {d.id: d.enforcement for d in load_gate_definitions(DEFAULT_GATES_FILE)}
        self.assertEqual(by_id["projection_protection"], ["runtime", "git", "ci"])
        # Content rules and commit gates run at commit only [debt--gate-simplification]
        # [debt--gates-drop-command-parsing].
        for gid in ("commit_issue_binding", "commit_no_conflict_markers", "commit_no_ai_coauthor",
                    "anti_stub_injection", "typography"):
            self.assertEqual(by_id[gid], ["git", "ci"], gid)

    def test_traceability_report_prints_matrix(self):
        report = audit_traceability(REPO_ROOT)
        self.assertIn("git", report.enforcement["typography"])
        text = format_traceability_report(report)
        self.assertIn("[Enforcement Matrix]", text)
        self.assertTrue(all(line == line.rstrip() for line in text.splitlines()))


class TestDiffChecks(unittest.TestCase):
    def test_added_lines_tracks_new_line_numbers(self):
        diff = _gg_diff("a.md", "one", "two", start=7)
        self.assertEqual(gitgates.added_lines(diff), {"a.md": [(7, "one"), (8, "two")]})

    def test_typography_only_in_governed_suffixes(self):
        violations = gitgates.check_diff(_gg_diff("docs/a.md", f"x {EM_DASH} y"), "")
        self.assertEqual([(v.gate, v.location) for v in violations], [("typography", "docs/a.md:1")])
        self.assertEqual(gitgates.check_diff(_gg_diff("data.json", f"x {EM_DASH} y"), ""), [])
        self.assertEqual(gitgates.check_diff(_gg_diff("locales/ru.md", f"x {EM_DASH} y"), ""), [])

    def test_conflict_markers_and_stub(self):
        # Built at runtime so this file never trips the same gates when committed.
        diff = _gg_diff("a.py", "<" * 7 + " HEAD", "# " + "..." + " rest of code", "ok = 1")
        gates = sorted(v.gate for v in gitgates.check_diff(diff, ""))
        self.assertEqual(gates, ["anti_stub_injection", "commit_no_conflict_markers"])

    def test_context_lines_are_ignored(self):
        diff = ("diff --git a/a.md b/a.md\n--- a/a.md\n+++ b/a.md\n@@ -1,2 +1,3 @@\n"
                f" old {EM_DASH} debt\n+clean line\n")
        self.assertEqual(gitgates.check_diff(diff, ""), [])


class TestMessageChecks(unittest.TestCase):
    def _gates(self, text):
        return [v.gate for v in gitgates.check_message(text, None)]

    def test_binding_forms(self):
        self.assertEqual(self._gates("feat: x (refs #my-slug)"), [])
        self.assertEqual(self._gates("feat: x [feat--my-slug]"), [])
        self.assertEqual(self._gates("feat: x"), ["commit_issue_binding"])

    def test_exempt_subjects_and_comments(self):
        self.assertEqual(self._gates("release: v1.2.3 - bump"), [])
        self.assertEqual(self._gates("Merge branch 'x'"), [])
        self.assertEqual(self._gates("# Please enter the commit message\n"), [])

    def test_ai_coauthor(self):
        self.assertEqual(self._gates(f"feat: x (refs #s)\n\n{AI_TRAILER}\n"), ["commit_no_ai_coauthor"])
        self.assertEqual(self._gates("feat: x (refs #s)\n\nCo-Authored-By: Jane <j@example.com>\n"), [])


@unittest.skipUnless(shutil.which("git"), "git not available")
class TestGitHooksEndToEnd(unittest.TestCase):
    def setUp(self):
        self.repo = hermetic.temp_dir(self, "gitgates")
        _gg_git(self.repo, "init", "-q", "-b", "main")
        for key, value in (("user.name", "Along Test"), ("user.email", "test@example.invalid"),
                           ("commit.gpgsign", "false"), ("core.autocrlf", "false")):
            _gg_git(self.repo, "config", key, value)
        _gg_write(os.path.join(self.repo, ".along", "ISSUES", "feat--a.md"), _gg_issue("feat--a"))
        _gg_write(os.path.join(self.repo, ".along", "ISSUES", "done", ".keep"), "keep\n")
        from alongkit import entities
        entities.sync_issues_board(self.repo)
        _gg_write(os.path.join(self.repo, "README.md"), "# Repo\n")
        _gg_git(self.repo, "add", "-A")
        _gg_git(self.repo, "commit", "-q", "-m", "base (refs #a)")
        self.hooks = gitgates.hooks_dir(self.repo)[0]

    def _commit(self, message):
        return _gg_git(self.repo, "commit", "-q", "-m", message, check=False)

    def test_install_is_idempotent_and_uninstall_clean(self):
        self.assertEqual(set(gitgates.install_hooks(self.repo).values()), {"installed"})
        self.assertEqual(set(gitgates.install_hooks(self.repo).values()), {"present"})
        self.assertTrue(all(gitgates.hooks_status(self.repo).values()))
        self.assertEqual(set(gitgates.install_hooks(self.repo, uninstall=True).values()), {"removed"})
        self.assertFalse(any(gitgates.hooks_status(self.repo).values()))

    def test_dry_run_writes_nothing(self):
        gitgates.install_hooks(self.repo, dry_run=True)
        self.assertFalse(any(gitgates.hooks_status(self.repo).values()))

    def test_foreign_hook_is_chained_and_restored(self):
        foreign = os.path.join(self.hooks, "pre-commit")
        _gg_write(foreign, "#!/bin/sh\nexit 0\n")
        os.chmod(foreign, 0o755)
        report = gitgates.install_hooks(self.repo)
        self.assertEqual(report["pre-commit"], "installed-chained-previous")
        self.assertTrue(os.path.isfile(foreign + gitgates.CHAINED_SUFFIX))
        report = gitgates.install_hooks(self.repo, uninstall=True)
        self.assertEqual(report["pre-commit"], "removed-restored-previous")
        with open(foreign, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "#!/bin/sh\nexit 0\n")

    def test_core_hooks_path_is_left_alone(self):
        _gg_git(self.repo, "config", "core.hooksPath", ".husky")
        self.assertEqual(set(gitgates.install_hooks(self.repo).values()), {"skipped-core-hooksPath"})
        self.assertFalse(os.path.isdir(os.path.join(self.repo, ".husky")))

    def test_hooks_block_violations_regardless_of_committer(self):
        gitgates.install_hooks(self.repo)

        _gg_write(os.path.join(self.repo, "README.md"), f"# Repo\n\nA {EM_DASH} B\n")
        _gg_git(self.repo, "add", "README.md")
        res = self._commit("docs: dash (refs #a)")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("typography", res.stderr + res.stdout)

        _gg_write(os.path.join(self.repo, "README.md"), "# Repo\n\nA - B\n")
        _gg_git(self.repo, "add", "README.md")
        res = self._commit("docs: no binding")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("commit-issue-binding", res.stderr + res.stdout)

        res = self._commit("docs: clean dash (refs #a)")
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_stale_projection_blocks_commit(self):
        gitgates.install_hooks(self.repo)
        _gg_write(os.path.join(self.repo, ".along", "ISSUES", "feat--b.md"), _gg_issue("feat--b"))
        _gg_git(self.repo, "add", "-A")
        res = self._commit("feat: add b (refs #b)")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn(".along/ISSUES.md", res.stderr + res.stdout)

        from alongkit import entities
        entities.sync_issues_board(self.repo)
        _gg_git(self.repo, "add", "-A")
        res = self._commit("feat: add b (refs #b)")
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_checks_never_mutate_the_working_tree(self):
        _gg_write(os.path.join(self.repo, ".along", "ISSUES", "feat--b.md"), _gg_issue("feat--b"))
        _gg_git(self.repo, "add", "-A")
        before = _gg_git(self.repo, "status", "--porcelain", "-u").stdout
        self.assertTrue(gitgates.check_pre_commit(self.repo))
        self.assertEqual(_gg_git(self.repo, "status", "--porcelain", "-u").stdout, before)

    def test_ci_range_reports_same_violations(self):
        _gg_write(os.path.join(self.repo, "README.md"), f"# Repo\n\nA {EM_DASH} B\n")
        _gg_git(self.repo, "add", "-A")
        _gg_git(self.repo, "commit", "-q", "--no-verify", "-m", "docs: unbound")
        gates = sorted({v.gate for v in gitgates.check_ci(self.repo, "HEAD^..HEAD", links=False)})
        self.assertEqual(gates, ["commit_issue_binding", "typography"])

    def test_run_capture_stdin_bytes_preserves_lf(self):
        res = proc.run_capture(
            [sys.executable, "-c", "import sys; print(repr(sys.stdin.buffer.read()))"],
            stdin_bytes=b"alpha\nbeta\n",
            check=True,
        )
        self.assertEqual(res.stdout.strip(), "b'alpha\\nbeta\\n'")
        with self.assertRaises(ValueError):
            proc.run_capture(
                [sys.executable, "-c", "pass"],
                stdin_text="a\n",
                stdin_bytes=b"a\n",
            )

    def test_sync_index_projections_stores_lf_and_heals_crlf_index(self):
        _gg_write(os.path.join(self.repo, ".gitattributes"), "*.md text eol=lf\n")
        _gg_write(os.path.join(self.repo, ".along", "ISSUES", "feat--b.md"), _gg_issue("feat--b"))
        _gg_git(self.repo, "add", ".gitattributes", ".along/ISSUES/feat--b.md")

        updated = gitgates.sync_index_projections(self.repo, [""])
        self.assertIn(".along/ISSUES.md", updated)

        raw_blob = subprocess.run(
            ["git", "cat-file", "-p", ":.along/ISSUES.md"],
            cwd=self.repo,
            capture_output=True,
            check=True,
        ).stdout
        self.assertNotIn(b"\r\n", raw_blob)
        self.assertIn(b"feat--b", raw_blob)

        # Simulate a legacy CRLF index blob with identical text (`i/crlf`) and ensure it heals to `i/lf`.
        crlf_blob = raw_blob.replace(b"\n", b"\r\n")
        bad_sha = subprocess.run(
            ["git", "hash-object", "-w", "--stdin"],
            cwd=self.repo,
            input=crlf_blob,
            capture_output=True,
            check=True,
        ).stdout.decode("utf-8").strip()
        _gg_git(self.repo, "update-index", "--add", "--cacheinfo", f"100644,{bad_sha},.along/ISSUES.md")

        healed = gitgates.sync_index_projections(self.repo, [""])
        self.assertIn(".along/ISSUES.md", healed)

        fixed_blob = subprocess.run(
            ["git", "cat-file", "-p", ":.along/ISSUES.md"],
            cwd=self.repo,
            capture_output=True,
            check=True,
        ).stdout
        self.assertNotIn(b"\r\n", fixed_blob)
        eol = _gg_git(self.repo, "ls-files", "--eol", "--", ".along/ISSUES.md").stdout
        self.assertIn("i/lf", eol)

    def test_is_along_under_roots_nested_and_no_sibling_collision(self):
        self.assertTrue(gitgates._is_along_under_roots(".along/ISSUES.md", [""]))
        self.assertTrue(gitgates._is_along_under_roots("templates/app/.along/ISSUES/done/feat--x.md", [""]))
        self.assertFalse(gitgates._is_along_under_roots("templates/app/src/app.py", [""]))
        self.assertTrue(gitgates._is_along_under_roots("packages/a/.along/ISSUES.md", ["packages/a"]))
        self.assertTrue(gitgates._is_along_under_roots("packages/a/sub/.along/ISSUES/feat--x.md", ["packages/a"]))
        self.assertFalse(gitgates._is_along_under_roots("packages/ab/.along/ISSUES.md", ["packages/a"]))
        self.assertFalse(gitgates._is_along_under_roots(".along/ISSUES.md", ["packages/a"]))

    def test_projection_protection_includes_nested_subproject_external_children(self):
        from alongkit import entities

        parent_issue = (
            "---\nprotocol: along\n"
            "slug: starter-template\ntype: feat\nstatus: in-progress\npriority: high\n"
            "created: 2026-12-15\nupdated: 2026-12-15\ntags: [template]\n---\n\n"
            "# starter-template\n\nParent issue.\n"
        )
        child_issue = (
            "---\nprotocol: along\n"
            "slug: starter-rev3-fixes\ntype: feat\nstatus: done\npriority: medium\n"
            "created: 2026-12-15\nupdated: 2026-12-15\ncompleted: 2026-12-15\n"
            "parent: feat--starter-template\ntags: [template]\n---\n\n"
            "# starter-rev3-fixes\n\nNested child issue.\n"
        )
        sub_root = os.path.join(self.repo, "templates", "app")
        _gg_write(os.path.join(self.repo, ".along", "ISSUES", "feat--starter-template.md"), parent_issue)
        _gg_write(os.path.join(sub_root, ".along", "ISSUES", "done", "feat--starter-rev3-fixes.md"), child_issue)
        entities.sync_issues_board(sub_root)
        board = entities.sync_issues_board(self.repo)
        expected_line = (
            "  - External Children: [app:feat--starter-rev3-fixes]"
            "(templates/app/.along/ISSUES/done/feat--starter-rev3-fixes.md)"
        )
        self.assertIn(expected_line, board)

        # Commit initial parent + nested subproject state.
        _gg_git(self.repo, "add", "-A")
        _gg_git(self.repo, "commit", "-q", "-m", "feat: add starter template and child (refs #starter-template)")

        # Modify ONLY parent .along/ so along_roots(staged) == [""] (nested subproject untouched).
        _gg_write(os.path.join(self.repo, ".along", "ISSUES", "feat--b.md"), _gg_issue("feat--b"))
        entities.sync_issues_board(self.repo)
        _gg_git(self.repo, "add", ".along/ISSUES/feat--b.md", ".along/ISSUES.md")

        # 1. --worktree passes via CLI.
        exec_script = os.path.join(SCRIPTS_DIR, "along_exec.py")
        wt = subprocess.run(
            [sys.executable, exec_script, "gates", "check", "--worktree", "--json"],
            cwd=self.repo, capture_output=True, text=True, encoding="utf-8", check=False,
        )
        self.assertEqual(wt.returncode, 0, wt.stdout + wt.stderr)
        self.assertEqual(wt.stdout.strip(), "[]")

        # 2. Staged (pre-commit) passes without projection_protection false positive.
        self.assertEqual(gitgates.check_pre_commit(self.repo), [])
        staged_cli = subprocess.run(
            [sys.executable, exec_script, "gates", "check", "--json"],
            cwd=self.repo, capture_output=True, text=True, encoding="utf-8", check=False,
        )
        self.assertEqual(staged_cli.returncode, 0, staged_cli.stdout + staged_cli.stderr)
        self.assertEqual(staged_cli.stdout.strip(), "[]")

        # 3. Commit parent-only change and verify --ci --range and standalone --range pass.
        _gg_git(self.repo, "commit", "-q", "-m", "feat: add b (refs #b)")
        self.assertEqual(gitgates.check_ci(self.repo, "HEAD~1..HEAD", links=False), [])
        range_cli = subprocess.run(
            [sys.executable, exec_script, "gates", "check", "--range", "HEAD~1..HEAD", "--no-links", "--json"],
            cwd=self.repo, capture_output=True, text=True, encoding="utf-8", check=False,
        )
        self.assertEqual(range_cli.returncode, 0, range_cli.stdout + range_cli.stderr)
        self.assertEqual(range_cli.stdout.strip(), "[]")

        # 4. Genuinely stale projection (missing External Children) still fails in both modes.
        stale_board = "\n".join(line for line in open(os.path.join(self.repo, ".along", "ISSUES.md"), encoding="utf-8").read().splitlines()
                                if "External Children:" not in line) + "\n"
        _gg_write(os.path.join(self.repo, ".along", "ISSUES.md"), stale_board)
        _gg_git(self.repo, "add", ".along/ISSUES.md")
        pre_violations = gitgates.check_pre_commit(self.repo)
        self.assertTrue(
            any(v.gate == "projection_protection" and v.location == ".along/ISSUES.md" for v in pre_violations),
            pre_violations,
        )
        ci_violations = gitgates.check_ci(self.repo, "HEAD~1..HEAD", links=False)
        self.assertTrue(
            any(v.gate == "projection_protection" and v.location == ".along/ISSUES.md" for v in ci_violations),
            ci_violations,
        )

    def test_staged_sync_output_with_children_passes(self):
        from alongkit import entities

        child_issue = (
            "---\nprotocol: along\n"
            "slug: child\ntype: feat\nstatus: open\npriority: medium\n"
            "created: 2026-12-16\nupdated: 2026-12-16\n"
            "parent: feat--a\ntags: [git]\n---\n\n"
            "# child\n\nChild issue.\n"
        )
        sub_root = os.path.join(self.repo, "sub")
        _gg_write(os.path.join(sub_root, ".along", "ISSUES", "feat--child.md"), child_issue)
        entities.sync_issues_board(sub_root)
        entities.sync_issues_board(self.repo)
        _gg_git(self.repo, "add", "-A")

        self.assertEqual(gitgates.check_pre_commit(self.repo), [])
        staged_board = _gg_git(self.repo, "cat-file", "-p", ":.along/ISSUES.md").stdout
        self.assertIn("External Children:", staged_board)

    def test_staged_sync_output_with_nested_git_children_passes(self):
        from alongkit import entities

        child_issue = (
            "---\nprotocol: along\n"
            "slug: child\ntype: feat\nstatus: open\npriority: medium\n"
            "created: 2026-12-16\nupdated: 2026-12-16\n"
            "parent: feat--a\ntags: [git]\n---\n\n"
            "# child\n\nNested git child issue.\n"
        )
        sub_root = os.path.join(self.repo, "sub")
        os.makedirs(sub_root, exist_ok=True)
        _gg_git(sub_root, "init", "-q", "-b", "main")
        for key, value in (("user.name", "Along Test"), ("user.email", "test@example.invalid"),
                           ("commit.gpgsign", "false"), ("core.autocrlf", "false")):
            _gg_git(sub_root, "config", key, value)
        _gg_write(os.path.join(sub_root, ".along", "ISSUES", "feat--child.md"), child_issue)
        entities.sync_issues_board(sub_root)
        _gg_git(sub_root, "add", "-A")
        _gg_git(sub_root, "commit", "-q", "-m", "feat: add child (refs #child)")

        _gg_write(os.path.join(self.repo, ".gitignore"), "sub/\n")
        board = entities.sync_issues_board(self.repo)
        self.assertIn("External Children:", board)
        _gg_git(self.repo, "add", "-A")

        self.assertEqual(gitgates.check_pre_commit(self.repo), [])

        gitgates.sync_index_projections(self.repo, [""])
        synced_blob = _gg_git(self.repo, "cat-file", "-p", ":.along/ISSUES.md").stdout
        self.assertIn("External Children:", synced_blob)

    def test_staged_hand_edit_still_rejected(self):
        board_path = os.path.join(self.repo, ".along", "ISSUES.md")
        with open(board_path, "a", encoding="utf-8", newline="\n") as handle:
            handle.write("- hand edit\n")
        _gg_git(self.repo, "add", ".along/ISSUES.md")

        violations = gitgates.check_pre_commit(self.repo)
        self.assertTrue(any(v.gate == "projection_protection" for v in violations), violations)


if __name__ == "__main__":
    unittest.main()
