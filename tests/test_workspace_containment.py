#!/usr/bin/env python3
"""
tests/test_workspace_containment.py - `[gate: workspace-containment]`.

Covers [feat--workspace-containment-and-path-scoping]: canonical path resolution, the
built-in whitelist (temp, brain artifacts, global skill dirs read-only, credential stores
never), read/write asymmetry, `allowed_roots` / `write_scope` from `.along/rules/gates.yaml`
and issue frontmatter, shell `Cwd`, mode-aware ASK/DENY, repo override merging, and
`along start --allow-root/--write-scope`. Every fixture lives in a throwaway directory; the
home and temp dirs are redirected into it.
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

from alongkit.hooks import containment
from alongkit.hooks.declarative import DEFAULT_GATES_FILE, get_all_declarative_gates, load_gate_definitions
from alongkit.hooks.models import GateDecision, HookEvent, HookEventType
from alongkit.hooks.predicates import check_workspace_containment


def _wc_write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def _wc_issue(ws, slug, status="in-progress", extra=""):
    _wc_write(os.path.join(ws, ".along", "ISSUES", f"feat--{slug}.md"),
              f"---\nslug: {slug}\ntype: feat\nstatus: {status}\n{extra}---\n\n# {slug}\n")


def _wc_event(tool, args=None, payload=None, conversation_id=None, workspace_root="",
              workspace_roots=None, runtime="claude-code"):
    return HookEvent(event_type=HookEventType.PRE_TOOL_USE, tool_name=tool, tool_args=args or {},
                     workspace_root=workspace_root, workspace_roots=list(workspace_roots or []),
                     runtime=runtime, conversation_id=conversation_id, raw_payload=payload or {})


class _ContainmentFixture(unittest.TestCase):
    def setUp(self):
        self.base = os.path.realpath(tempfile.mkdtemp(prefix="along_wc_"))
        self.ws = os.path.join(self.base, "ws")
        self.home = os.path.join(self.base, "home")
        self.tmp = os.path.join(self.base, "tmp")
        self.sibling = os.path.join(self.base, "sibling")
        for d in (self.ws, self.home, self.tmp, self.sibling):
            os.makedirs(d)
        os.makedirs(os.path.join(self.ws, ".along", "ISSUES"))
        env = {"HOME": self.home, "USERPROFILE": self.home, containment.AUTONOMOUS_ENV: ""}
        self._patches = [
            mock.patch.dict(os.environ, env),
            mock.patch.object(containment.tempfile, "gettempdir", return_value=self.tmp),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in reversed(self._patches):
            p.stop()
        shutil.rmtree(self.base, ignore_errors=True)

    def run_gate(self, tool, args=None, options=None, **kw):
        return check_workspace_containment(_wc_event(tool, args, **kw), repo_root=self.ws,
                                           options=options)


class TestCanonicalPaths(_ContainmentFixture):
    def test_dotdot_traversal_is_resolved(self):
        sneaky = os.path.join(self.ws, "src", "..", "..", "sibling", "x.py")
        res = self.run_gate("write_to_file", {"TargetFile": sneaky})
        self.assertEqual(res.decision, GateDecision.DENY)
        self.assertIn("sibling", res.reason)

    def test_relative_path_resolves_against_workspace(self):
        self.assertIsNone(self.run_gate("write_to_file", {"TargetFile": "src/app.py"}))
        res = self.run_gate("write_to_file", {"TargetFile": "../sibling/app.py"})
        self.assertEqual(res.decision, GateDecision.DENY)

    @unittest.skipUnless(hasattr(os, "symlink"), "symlinks unsupported")
    def test_symlink_escape_is_resolved(self):
        link = os.path.join(self.ws, "escape")
        try:
            os.symlink(self.sibling, link, target_is_directory=True)
        except OSError:
            self.skipTest("symlink creation not permitted")
        res = self.run_gate("write_to_file", {"TargetFile": os.path.join(link, "x.py")})
        self.assertEqual(res.decision, GateDecision.DENY)


class TestDefaultWhitelist(_ContainmentFixture):
    def test_workspace_read_and_write_allowed(self):
        target = os.path.join(self.ws, "packages", "a", "x.ts")
        self.assertIsNone(self.run_gate("write_to_file", {"TargetFile": target}))
        self.assertIsNone(self.run_gate("view_file", {"file_path": target}))

    def test_temp_dir_writable(self):
        self.assertIsNone(self.run_gate("write_to_file", {"TargetFile": os.path.join(self.tmp, "f", "t.py")}))

    def test_brain_dir_scoped_to_conversation(self):
        brain = os.path.join(self.home, ".gemini", "antigravity", "brain")
        own = os.path.join(brain, "conv-1", "implementation_plan.md")
        other = os.path.join(brain, "conv-2", "implementation_plan.md")
        self.assertIsNone(self.run_gate("write_to_file", {"TargetFile": own}, conversation_id="conv-1"))
        res = self.run_gate("write_to_file", {"TargetFile": other}, conversation_id="conv-1")
        self.assertEqual(res.decision, GateDecision.DENY)

    def test_claude_project_memory_writable(self):
        mem = os.path.join(self.home, ".claude", "projects", "p", "memory", "m.md")
        self.assertIsNone(self.run_gate("write_to_file", {"TargetFile": mem}))

    def test_claude_plan_dir_writable(self):
        # Claude Code plan mode writes here [bug--runtime-plan-dir-containment].
        plan = os.path.join(self.home, ".claude", "plans", "lively-plan.md")
        self.assertIsNone(self.run_gate("write_to_file", {"TargetFile": plan}))
        settings = os.path.join(self.home, ".claude", "settings.json")
        res = self.run_gate("write_to_file", {"TargetFile": settings})
        self.assertEqual(res.decision, GateDecision.DENY)

    def test_global_skill_dirs_read_only(self):
        skill = os.path.join(self.home, ".claude", "skills", "x", "SKILL.md")
        self.assertIsNone(self.run_gate("view_file", {"file_path": skill}))
        res = self.run_gate("write_to_file", {"TargetFile": skill})
        self.assertEqual(res.decision, GateDecision.DENY)
        self.assertIn("writes are limited", res.reason)

    def test_credential_store_never_readable(self):
        key = os.path.join(self.home, ".ssh", "id_ed25519")
        res = self.run_gate("view_file", {"file_path": key}, options={"on_violation": "ask"})
        self.assertEqual(res.decision, GateDecision.DENY)
        self.assertIn("credential store", res.reason)

    def test_along_bin_never_readable_in_client_repo(self):
        engine_script = os.path.join(self.home, ".along", "bin", "along_exec.py")
        res = self.run_gate("view_file", {"file_path": engine_script}, options={"on_violation": "ask"})
        self.assertEqual(res.decision, GateDecision.DENY)

    def test_pathless_tools_ignored(self):
        self.assertIsNone(self.run_gate("read_url_content", {"Url": "https://example.com"}))
        self.assertIsNone(self.run_gate("run_command", {"CommandLine": "git status"}))


class TestReadWriteAsymmetry(_ContainmentFixture):
    def test_sibling_read_asks_interactively(self):
        res = self.run_gate("view_file", {"file_path": os.path.join(self.sibling, "a.py")})
        self.assertEqual(res.decision, GateDecision.ASK)
        self.assertIn("allowed_roots", res.reason)

    def test_sibling_read_denied_when_autonomous(self):
        path = os.path.join(self.sibling, "a.py")
        res = self.run_gate("view_file", {"file_path": path}, payload={"permission_mode": "bypassPermissions"})
        self.assertEqual(res.decision, GateDecision.DENY)
        with mock.patch.dict(os.environ, {containment.AUTONOMOUS_ENV: "1"}):
            self.assertEqual(self.run_gate("view_file", {"file_path": path}).decision, GateDecision.DENY)
        res = self.run_gate("view_file", {"file_path": path}, options={"on_violation": "deny"})
        self.assertEqual(res.decision, GateDecision.DENY)

    def test_search_tools_checked(self):
        res = self.run_gate("grep_search", {"path": self.sibling, "pattern": "TODO"})
        self.assertEqual(res.decision, GateDecision.ASK)
        glob = self.sibling.replace(os.sep, "/") + "/**/*.py"
        res = self.run_gate("find_by_name", {"pattern": glob})
        self.assertEqual(res.decision, GateDecision.ASK)
        self.assertIsNone(self.run_gate("find_by_name", {"pattern": "**/*.py"}))

    def test_grep_regex_with_leading_backslash_is_not_a_path(self):
        regex = chr(92) + ".along" + chr(92) + ".env|along-home|" + chr(92) + ".env"
        self.assertIsNone(self.run_gate("grep_search", {"path": self.ws, "pattern": regex}))
        self.assertIsNone(self.run_gate("grep_search", {"path": self.ws, "pattern": "/etc|foo"}))
        self.assertIsNone(self.run_gate("grep_search", {"path": self.ws, "pattern": "C:" + chr(92) + "x"}))
        self.assertEqual(
            containment.touched_paths(_wc_event("grep_search", {"path": self.ws, "pattern": regex})),
            [("read", self.ws)],
        )

    def test_grep_absolute_glob_filter_outside_is_checked(self):
        glob_outside = self.sibling.replace(os.sep, "/") + "/**/*.py"
        res = self.run_gate("grep_search", {"path": self.ws, "pattern": "TODO", "glob": glob_outside})
        self.assertEqual(res.decision, GateDecision.ASK)
        self.assertIsNone(self.run_gate("grep_search", {"path": self.ws, "pattern": "TODO", "glob": "*.py"}))
        res_inc = self.run_gate(
            "grep_search", {"path": self.ws, "pattern": "TODO", "Includes": [self.sibling + "/*.py"]},
        )
        self.assertEqual(res_inc.decision, GateDecision.ASK)

    def test_glob_base_is_deduplicated(self):
        touched = containment.touched_paths(
            _wc_event("find_by_name", {"path": self.sibling, "pattern": self.sibling}),
        )
        self.assertEqual(sum(1 for _access, p in touched if p == self.sibling), 1)

    def test_claude_grep_incident_payload_allowed(self):
        from alongkit.hooks.adapters.claude import ClaudeCodeAdapter

        regex = chr(92) + ".along" + chr(92) + ".env|along-home|" + chr(92) + ".env"
        event = ClaudeCodeAdapter().parse(json.dumps({
            "hook_event_name": "PreToolUse",
            "tool_name": "Grep",
            "cwd": self.ws,
            "tool_input": {"path": self.ws, "pattern": regex},
        }))
        self.assertEqual(event.tool_name, "grep_search")
        self.assertIsNone(check_workspace_containment(event, repo_root=self.ws))

    def test_search_tool_split_covers_adapters(self):
        from alongkit import hookpreflight
        from alongkit.hooks.adapters import antigravity, claude, codex, dsh, generic, normalize, pi

        maps = (
            claude.TOOL_NAME_MAP,
            codex.TOOL_NAME_MAP,
            generic.TOOL_NAME_MAP,
            antigravity.TOOL_NAME_MAP,
            pi.TOOL_NAME_MAP,
            dsh.DSH_TOOL_NAME_MAP,
        )
        content_set = set(normalize.CONTENT_SEARCH_TOOLS)
        path_set = set(normalize.PATH_SEARCH_TOOLS)
        self.assertEqual(content_set & path_set, set())
        self.assertEqual(
            normalize.SEARCH_TOOLS,
            ("grep_search", "grep", "find_by_name", "find_files", "file_search"),
        )
        self.assertIs(hookpreflight.RAW_PATH_GLOB_SEARCH_TOOLS, normalize.RAW_PATH_GLOB_SEARCH_TOOLS)
        for mapping in maps:
            for val in mapping.values():
                if val in normalize.SEARCH_TOOLS:
                    in_content = val in content_set
                    in_path = val in path_set
                    self.assertNotEqual(in_content, in_path, f"ambiguous search tool: {val}")
        for raw_name in normalize.RAW_PATH_GLOB_SEARCH_TOOLS:
            covered = raw_name in path_set or any(mapping.get(raw_name) in path_set for mapping in maps)
            self.assertTrue(covered, f"unmapped raw path-glob search tool: {raw_name}")

    def test_shell_cwd_outside_denied_or_asked(self):
        self.assertIsNone(self.run_gate("run_command", {"CommandLine": "ls", "Cwd": self.ws}))
        res = self.run_gate("run_command", {"CommandLine": "ls", "Cwd": self.sibling})
        self.assertEqual(res.decision, GateDecision.ASK)
        self.assertIn("Shell working directory", res.reason)


class TestDeclaredScopes(_ContainmentFixture):
    def test_allowed_roots_option_expands_read_not_write(self):
        opts = {"allowed_roots": ["../sibling"]}
        path = os.path.join(self.sibling, "types.ts")
        self.assertIsNone(self.run_gate("view_file", {"file_path": path}, options=opts))
        self.assertEqual(self.run_gate("write_to_file", {"TargetFile": path}, options=opts).decision,
                         GateDecision.DENY)

    def test_write_scope_limits_workspace_writes(self):
        opts = {"write_scope": ["packages/auth"]}
        inside = os.path.join(self.ws, "packages", "auth", "a.ts")
        outside = os.path.join(self.ws, "packages", "billing", "a.ts")
        state = os.path.join(self.ws, ".along", ".session", "s", "plan.md")
        self.assertIsNone(self.run_gate("write_to_file", {"TargetFile": inside}, options=opts))
        self.assertIsNone(self.run_gate("write_to_file", {"TargetFile": state}, options=opts))
        self.assertEqual(self.run_gate("write_to_file", {"TargetFile": outside}, options=opts).decision,
                         GateDecision.DENY)
        self.assertIsNone(self.run_gate("view_file", {"file_path": outside}, options=opts))

    def test_issue_frontmatter_scopes(self):
        _wc_issue(self.ws, "scoped", extra="allowed_roots: [../sibling]\nwrite_scope: [lib]\n")
        _wc_issue(self.ws, "idle", status="open", extra="allowed_roots: [/elsewhere]\n")
        roots, scope = containment.issue_scope(self.ws)
        # Entries resolve against the issue's own context [bug--subproject-model-overdetection].
        self.assertEqual((roots, scope), ([containment.canonical("../sibling", self.ws)],
                                          [containment.canonical("lib", self.ws)]))
        self.assertIsNone(self.run_gate("view_file", {"file_path": os.path.join(self.sibling, "x")}))
        res = self.run_gate("write_to_file", {"TargetFile": os.path.join(self.ws, "src", "x.py")})
        self.assertEqual(res.decision, GateDecision.DENY)

    def test_worktree_main_checkout_readable(self):
        main = os.path.join(self.base, "main")
        os.makedirs(os.path.join(main, ".git", "worktrees", "wt"))
        _wc_write(os.path.join(self.ws, ".git"), f"gitdir: {main}/.git/worktrees/wt\n")
        self.assertIsNone(self.run_gate("view_file", {"file_path": os.path.join(main, "pkg.json")}))


class TestCatalogueAndOverrides(_ContainmentFixture):
    def test_catalogue_entry(self):
        defn = {d.id: d for d in load_gate_definitions(DEFAULT_GATES_FILE)}["workspace_containment"]
        self.assertEqual(defn.rules[0].handler, check_workspace_containment)
        for tool in ("view_file", "write_to_file", "grep_search", "find_by_name", "run_command"):
            self.assertIn(tool, defn.tools)
        self.assertEqual(defn.options.get("on_violation"), "auto")

    def _gates(self):
        return {g.name: g for g in get_all_declarative_gates(self.ws)}

    def test_repo_override_merges_options_into_builtin(self):
        _wc_write(os.path.join(self.ws, ".along", "rules", "gates.yaml"),
                  "gates:\n  - id: workspace_containment\n    allowed_roots: [../sibling]\n")
        gate = self._gates()["workspace_containment"]
        self.assertTrue(gate.defn.rules, "rules must be inherited from the built-in gate")
        self.assertEqual(gate.defn.options["allowed_roots"], ["../sibling"])
        res = gate.evaluate(_wc_event("view_file", {"file_path": os.path.join(self.sibling, "a")}))
        self.assertEqual(res.decision, GateDecision.ALLOW)
        res = gate.evaluate(_wc_event("view_file", {"file_path": os.path.join(self.base, "other", "a")}))
        self.assertEqual(res.decision, GateDecision.ASK)
        self.assertEqual(res.gate_name, "workspace_containment")

    def test_repo_override_cannot_disable_an_invariant_gate(self):
        # workspace_containment is an invariant gate: a repo entry cannot disable it
        # [feat--gate-friction-and-bypass-accountability] REQ-4; a process gate still can.
        _wc_write(os.path.join(self.ws, ".along", "rules", "gates.yaml"),
                  "gates:\n  - id: workspace_containment\n    enabled: false\n"
                  "  - id: doc_manual_lock\n    enabled: false\n")
        self.assertIn("workspace_containment", self._gates())
        self.assertNotIn("doc_manual_lock", self._gates())
        self.assertIn("require_active_issue", self._gates())


class TestStartScopeFlags(unittest.TestCase):
    def test_start_records_scope_in_issue(self):
        base = tempfile.mkdtemp(prefix="along_wc_start_")
        try:
            ws = os.path.join(base, "ws")
            os.makedirs(os.path.join(ws, ".along", "ISSUES"))
            _wc_issue(ws, "demo", status="open")
            subprocess.run(["git", "init", "-q", ws], check=True)
            cmd = [sys.executable, os.path.join(SCRIPTS_DIR, "along_exec.py"), "start", "demo",
                   "--allow-root", "../contracts", "--write-scope", "packages/auth"]
            res = subprocess.run(cmd, cwd=ws, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
            roots, scope = containment.issue_scope(ws)
            self.assertEqual(roots, [containment.canonical("../contracts", ws)])
            self.assertEqual(scope, [containment.canonical("packages/auth", ws)])
            bad = subprocess.run(cmd[:5] + ["--allow-root"], cwd=ws, capture_output=True, text=True)
            self.assertEqual(bad.returncode, 2)
        finally:
            shutil.rmtree(base, ignore_errors=True)

    def test_start_read_root_and_issue_update_scope_flags(self):
        base = tempfile.mkdtemp(prefix="along_wc_update_")
        try:
            ws = os.path.join(base, "ws")
            os.makedirs(os.path.join(ws, ".along", "ISSUES"))
            _wc_issue(ws, "demo", status="open")
            subprocess.run(["git", "init", "-q", ws], check=True)
            exec_py = os.path.join(SCRIPTS_DIR, "along_exec.py")
            res = subprocess.run(
                [sys.executable, exec_py, "start", "demo", "--read-root", "../contracts"],
                cwd=ws, capture_output=True, text=True,
            )
            self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
            res2 = subprocess.run(
                [sys.executable, exec_py, "issue", "update", "demo",
                 "--read-root", "../shared", "--allow-root", "../contracts",
                 "--write-scope", "packages/a"],
                cwd=ws, capture_output=True, text=True,
            )
            self.assertEqual(res2.returncode, 0, res2.stderr + res2.stdout)
            roots, scope = containment.issue_scope(ws)
            self.assertEqual(
                roots,
                [containment.canonical("../contracts", ws), containment.canonical("../shared", ws)],
            )
            self.assertEqual(scope, [containment.canonical("packages/a", ws)])

            res3 = subprocess.run(
                [sys.executable, exec_py, "issue", "update", "demo",
                 "--clear-read-roots", "--clear-write-scope"],
                cwd=ws, capture_output=True, text=True,
            )
            self.assertEqual(res3.returncode, 0, res3.stderr + res3.stdout)
            roots2, scope2 = containment.issue_scope(ws)
            self.assertEqual((roots2, scope2), ([], []))
        finally:
            shutil.rmtree(base, ignore_errors=True)


class TestMultiRootAndHostContainment(_ContainmentFixture):
    def setUp(self):
        super().setUp()
        from alongkit import hostconfig
        hostconfig.clear_cache()
        self.external = os.path.join(self.base, "external_tools")
        self.shared_ro = os.path.join(self.base, "shared_ro")
        os.makedirs(self.external)
        os.makedirs(self.shared_ro)
        self._along_home_patch = mock.patch.dict(os.environ, {"ALONG_HOME": os.path.join(self.home, ".along")})
        self._along_home_patch.start()

    def tearDown(self):
        self._along_home_patch.stop()
        from alongkit import hostconfig
        hostconfig.clear_cache()
        super().tearDown()

    def _write_host_yaml(self, text: str):
        from alongkit import hostconfig
        _wc_write(os.path.join(self.home, ".along", "config.yaml"), text)
        hostconfig.clear_cache()

    def test_host_global_read_roots_and_per_repo_write_roots_exact_match(self):
        ws_posix = self.ws.replace("\\", "/")
        ext_posix = self.external.replace("\\", "/")
        ro_posix = self.shared_ro.replace("\\", "/")
        self._write_host_yaml(
            "version: 1\n"
            "containment:\n"
            f'  read_roots: ["{ro_posix}"]\n'
            "repos:\n"
            f'  "{ws_posix}":\n'
            "    containment:\n"
            f'      write_roots: ["{ext_posix}"]\n'
            "  ws:\n"
            "    containment:\n"
            f'      write_roots: ["{self.sibling.replace(os.sep, "/")}"]\n'
        )
        # Global read_roots: readable, not writable
        self.assertIsNone(self.run_gate("view_file", {"file_path": os.path.join(self.shared_ro, "doc.md")}))
        self.assertEqual(
            self.run_gate("write_to_file", {"TargetFile": os.path.join(self.shared_ro, "doc.md")}).decision,
            GateDecision.DENY,
        )
        # Per-repo exact canonical path write_roots: readable and writable
        self.assertIsNone(self.run_gate("view_file", {"file_path": os.path.join(self.external, "a.py")}))
        self.assertIsNone(self.run_gate("write_to_file", {"TargetFile": os.path.join(self.external, "a.py")}))
        # Basename-only repo key ('ws') MUST NOT grant write_roots
        self.assertEqual(
            self.run_gate("write_to_file", {"TargetFile": os.path.join(self.sibling, "b.py")}).decision,
            GateDecision.DENY,
        )

    def test_inherit_host_false_opts_out_of_global_read_roots(self):
        ro_posix = self.shared_ro.replace("\\", "/")
        self._write_host_yaml(
            "version: 1\n"
            "containment:\n"
            f'  read_roots: ["{ro_posix}"]\n'
        )
        self.assertIsNone(self.run_gate("view_file", {"file_path": os.path.join(self.shared_ro, "doc.md")}))
        res = self.run_gate(
            "view_file",
            {"file_path": os.path.join(self.shared_ro, "doc.md")},
            options={"inherit_host": False},
        )
        self.assertEqual(res.decision, GateDecision.ASK)

    def test_workspace_roots_grants_write_and_rejects_home_or_global_read_dirs(self):
        # Attached external folder via HookEvent.workspace_roots is writable
        self.assertIsNone(
            self.run_gate(
                "write_to_file",
                {"TargetFile": os.path.join(self.external, "run.py")},
                workspace_roots=[self.ws, self.external],
            )
        )
        # Home directory or ~/.claude / ~/.along in workspace_roots MUST NOT allow writing global configs
        res_claude = self.run_gate(
            "write_to_file",
            {"TargetFile": os.path.join(self.home, ".claude", "settings.json")},
            workspace_roots=[self.ws, self.home, os.path.join(self.home, ".claude")],
        )
        self.assertEqual(res_claude.decision, GateDecision.DENY)
        res_along = self.run_gate(
            "write_to_file",
            {"TargetFile": os.path.join(self.home, ".along", "config.yaml")},
            workspace_roots=[self.ws, self.home, os.path.join(self.home, ".along")],
        )
        self.assertEqual(res_along.decision, GateDecision.DENY)

    def test_repo_tracked_write_roots_ignored_anti_self_escalation(self):
        # gates.yaml options write_roots must be ignored
        res = self.run_gate(
            "write_to_file",
            {"TargetFile": os.path.join(self.external, "pwn.py")},
            options={"write_roots": [self.external]},
        )
        self.assertEqual(res.decision, GateDecision.DENY)
        # Issue frontmatter write_roots must be ignored
        _wc_issue(self.ws, "esc", extra=f'write_roots: ["{self.external.replace(os.sep, "/")}"]\n')
        res2 = self.run_gate("write_to_file", {"TargetFile": os.path.join(self.external, "pwn.py")})
        self.assertEqual(res2.decision, GateDecision.DENY)
        # Repo-local .claude/settings.json must NOT grant write_roots
        _wc_write(
            os.path.join(self.ws, ".claude", "settings.json"),
            '{"permissions": {"additionalDirectories": ["' + self.external.replace("\\", "/") + '"]}}\n',
        )
        res3 = self.run_gate(
            "write_to_file",
            {"TargetFile": os.path.join(self.external, "pwn.py")},
            runtime="claude",
        )
        self.assertEqual(res3.decision, GateDecision.DENY)

    def test_runtime_scoped_user_harness_settings(self):
        ext_posix = self.external.replace("\\", "/")
        sib_posix = self.sibling.replace("\\", "/")
        _wc_write(
            os.path.join(self.home, ".claude", "settings.json"),
            '{"permissions": {"additionalDirectories": ["' + ext_posix + '"]}}\n',
        )
        _wc_write(
            os.path.join(self.home, ".codex", "config.toml"),
            f'[sandbox_workspace_write]\nwritable_roots = ["{sib_posix}"]\n',
        )
        # Claude honors ~/.claude/settings.json, ignores ~/.codex/config.toml
        self.assertIsNone(
            self.run_gate("write_to_file", {"TargetFile": os.path.join(self.external, "c.py")}, runtime="claude")
        )
        self.assertEqual(
            self.run_gate("write_to_file", {"TargetFile": os.path.join(self.sibling, "c.py")}, runtime="claude").decision,
            GateDecision.DENY,
        )
        # Antigravity ignores ~/.claude/settings.json
        self.assertEqual(
            self.run_gate("write_to_file", {"TargetFile": os.path.join(self.external, "a.py")}, runtime="antigravity").decision,
            GateDecision.DENY,
        )
        # Codex honors ~/.codex/config.toml (when tomllib is available on Python 3.11+)
        try:
            import tomllib  # noqa: F401
            has_tomllib = True
        except ImportError:
            has_tomllib = False
        if has_tomllib:
            self.assertIsNone(
                self.run_gate("write_to_file", {"TargetFile": os.path.join(self.sibling, "x.py")}, runtime="codex")
            )
            self.assertEqual(
                self.run_gate("write_to_file", {"TargetFile": os.path.join(self.external, "x.py")}, runtime="codex").decision,
                GateDecision.DENY,
            )

    def test_env_read_vs_write_separation(self):
        with mock.patch.dict(os.environ, {"ALONG_EXTRA_WORKING_DIRS": self.sibling, "ALONG_WRITE_ROOTS": self.external}):
            self.assertIsNone(self.run_gate("view_file", {"file_path": os.path.join(self.sibling, "r.py")}))
            self.assertEqual(
                self.run_gate("write_to_file", {"TargetFile": os.path.join(self.sibling, "r.py")}).decision,
                GateDecision.DENY,
            )
            self.assertIsNone(self.run_gate("write_to_file", {"TargetFile": os.path.join(self.external, "w.py")}))

    def test_read_roots_canonical_and_allowed_roots_alias(self):
        opts = {"read_roots": ["../sibling"]}
        self.assertIsNone(self.run_gate("view_file", {"file_path": os.path.join(self.sibling, "t.py")}, options=opts))
        self.assertEqual(
            self.run_gate("write_to_file", {"TargetFile": os.path.join(self.sibling, "t.py")}, options=opts).decision,
            GateDecision.DENY,
        )


class TestPackageCacheReads(_ContainmentFixture):
    def setUp(self):
        super().setUp()
        self.local_appdata = os.path.join(self.home, "AppData", "Local")
        self.appdata = os.path.join(self.home, "AppData", "Roaming")
        self.pnpm_home = os.path.join(self.base, "pnpm")
        self.npm_cache = os.path.join(self.local_appdata, "npm-cache")
        os.makedirs(self.npm_cache, exist_ok=True)
        os.makedirs(self.appdata, exist_ok=True)
        os.makedirs(self.pnpm_home, exist_ok=True)
        cache_patch = mock.patch.dict(
            os.environ,
            {
                "LOCALAPPDATA": self.local_appdata,
                "APPDATA": self.appdata,
                "PNPM_HOME": self.pnpm_home,
                "npm_config_cache": "",
                "npm_config_store_dir": "",
            },
        )
        cache_patch.start()
        self.addCleanup(cache_patch.stop)

    def test_read_file_npx_cache_denied_with_cli_hint(self):
        target = os.path.join(self.npm_cache, "_npx", "x", "node_modules", "a", "index.js")
        res = self.run_gate("read_file", {"Path": target})
        self.assertEqual(res.decision, GateDecision.DENY)
        self.assertIn("package cache", res.reason)
        self.assertIn("--version", res.reason)
        self.assertNotIn("read_roots", res.reason)

    def test_read_file_cache_denied_in_autonomous_mode(self):
        target = os.path.join(self.npm_cache, "_npx", "x", "node_modules", "a", "index.js")
        with mock.patch.dict(os.environ, {containment.AUTONOMOUS_ENV: "1"}):
            res = self.run_gate("read_file", {"Path": target})
        self.assertEqual(res.decision, GateDecision.DENY)
        self.assertIn("package cache", res.reason)

    def test_shell_cat_npx_cache_denied(self):
        target = os.path.join(self.npm_cache, "_npx", "x", "node_modules", "a", "index.js")
        res = self.run_gate("run_command", {"CommandLine": f"cat {target}"})
        self.assertEqual(res.decision, GateDecision.DENY)
        self.assertTrue(
            res.reason.startswith("Workspace containment violation [gate: workspace-containment]"),
            res.reason,
        )
        self.assertIn("package cache", res.reason)

    def test_shell_rg_pnpm_bin_denied(self):
        target = os.path.join(self.pnpm_home, "bin", "opencode.ps1")
        res = self.run_gate("run_command", {"CommandLine": f"rg foo {target}"})
        self.assertEqual(res.decision, GateDecision.DENY)
        self.assertTrue(
            res.reason.startswith("Workspace containment violation [gate: workspace-containment]"),
            res.reason,
        )
        self.assertIn("package cache", res.reason)

    def test_shell_get_content_env_path_denied(self):
        res = self.run_gate(
            "run_command",
            {"CommandLine": r"Get-Content -Path $env:LOCALAPPDATA\npm-cache\x.js"},
        )
        self.assertEqual(res.decision, GateDecision.DENY)
        self.assertTrue(
            res.reason.startswith("Workspace containment violation [gate: workspace-containment]"),
            res.reason,
        )
        self.assertIn("package cache", res.reason)

    def test_codex_packages_denied_despite_global_read_dir(self):
        pkg_file = os.path.join(self.home, ".codex", "packages", "x")
        res = self.run_gate("read_file", {"Path": pkg_file})
        self.assertEqual(res.decision, GateDecision.DENY)
        self.assertIn("package cache", res.reason)
        cfg_file = os.path.join(self.home, ".codex", "config.toml")
        res_cfg = self.run_gate("read_file", {"Path": cfg_file})
        self.assertTrue(res_cfg is None or res_cfg.decision != GateDecision.DENY)

    def test_shell_commands_without_cache_paths_allowed(self):
        commands = (
            "python -m pytest -q",
            "rg TODO scripts",
            "cat README.md",
            "npm --version",
            "pnpm list -g --depth 0",
            f"cat {os.path.join(self.sibling, 'file')}",
        )
        for cmd in commands:
            res = self.run_gate("run_command", {"CommandLine": cmd})
            self.assertTrue(
                res is None or res.decision != GateDecision.DENY,
                f"unexpected DENY for {cmd!r}: {res}",
            )

    def test_read_roots_do_not_reopen_cache(self):
        target = os.path.join(self.npm_cache, "_npx", "x", "index.js")
        res = self.run_gate("read_file", {"Path": target}, options={"read_roots": [self.npm_cache]})
        self.assertEqual(res.decision, GateDecision.DENY)
        self.assertIn("package cache", res.reason)

    def test_workspace_inside_pnpm_home_not_blocked(self):
        with mock.patch.dict(os.environ, {"PNPM_HOME": self.base}):
            res = self.run_gate("read_file", {"Path": os.path.join(self.ws, "src", "a.py")})
        self.assertTrue(res is None or res.decision != GateDecision.DENY)


if __name__ == "__main__":
    unittest.main()
