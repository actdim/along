#!/usr/bin/env python3
"""
tests/test_hook_activation.py - When the runtime hooks apply, where their state goes, and what
the plan and test gates hold. Regression suite for [bug--hook-activation-and-gate-deadlock]:

- a bare AGENTS.md activated every gate in repositories that never adopted Along;
- a root whose state lives elsewhere (`<dir>/.local/.along/`) could not be declared;
- diagnostics created `.along/` in whatever directory the session sat in, which then counted
  as a subproject and blocked every edit under it;
- `awk` and build/lint commands were rejected as mutations in the inquiry phase;
- a write a gate rejected still counted as "source modified" for test-before-stop;
- sessions not bound to an issue were held by the plan and test gates.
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
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

from alongkit import bootstrap
bootstrap.ensure_deps()

import hermetic
from alongkit import hookpreflight, repo, session
from alongkit.hooks import HookEngine, HookEvent, HookEventType, HooksConfig
from alongkit.hooks.predicates import (
    check_mutation_authorization,
    check_subproject_boundary,
    check_test_before_stop,
    load_activity_trace,
    record_tool_activity,
)

HOOK = os.path.join(SCRIPTS_DIR, "along_hook.py")


def _put(path: str, text: str = "") -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    return path


def _along(root: str) -> str:
    """Make `root` an Along context (a state directory with real content)."""
    _put(os.path.join(root, ".along", "ISSUES.md"), "# Active Issues\n")
    os.makedirs(os.path.join(root, ".along", "ISSUES"), exist_ok=True)
    return root


def _edit_tool_event(target: str, root: str, event_type=HookEventType.PRE_TOOL_USE, key="sess-1") -> HookEvent:
    return HookEvent(event_type=event_type, tool_name="write_to_file",
                     tool_args={"TargetFile": target, "CodeContent": "x = 1\n"},
                     workspace_root=root, runtime="claude", conversation_id=key)


def _bash_tool_event(cmd: str, root: str, key="sess-1") -> HookEvent:
    return HookEvent(event_type=HookEventType.PRE_TOOL_USE, tool_name="run_command",
                     tool_args={"CommandLine": cmd}, workspace_root=root, runtime="claude",
                     conversation_id=key)


class _TempRoot(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="along-activation-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)


class TestContextResolution(_TempRoot):
    def test_bare_agents_md_is_not_a_context(self):
        _put(os.path.join(self.root, "AGENTS.md"), "# Team instructions\n")
        self.assertIsNone(repo.find_hook_root(self.root))
        self.assertIsNone(repo.find_state_dir(self.root))

    def test_diagnostics_only_along_is_not_a_context(self):
        _put(os.path.join(self.root, ".along", "diagnostics", "hook_heartbeat.json"), "{}\n")
        _put(os.path.join(self.root, ".along", "diagnostics", ".gitignore"), "*\n")
        self.assertFalse(repo.is_along_state_dir(os.path.join(self.root, ".along")))
        self.assertIsNone(repo.find_hook_root(self.root))

    def test_foreign_agents_dir_is_not_a_context(self):
        os.makedirs(os.path.join(self.root, ".agents", "skills", "x"))
        self.assertIsNone(repo.find_hook_root(self.root))
        _put(os.path.join(self.root, ".agents", "ISSUES.md"), "# Active Issues\n")
        self.assertIsNotNone(repo.find_hook_root(self.root))

    def test_real_along_activates_from_a_subdirectory(self):
        _along(self.root)
        sub = os.path.join(self.root, "pkg", "src")
        os.makedirs(sub)
        self.assertTrue(repo._same_path(repo.find_hook_root(sub), self.root))

    def test_agents_md_pointer_declares_a_nested_root(self):
        _put(os.path.join(self.root, "AGENTS.md"), "# Team\n\n<!-- along-root: .local -->\n")
        _along(os.path.join(self.root, ".local"))
        sub = os.path.join(self.root, "Service", "Core")
        os.makedirs(sub)
        self.assertTrue(repo._same_path(repo.find_hook_root(sub), self.root))
        self.assertTrue(repo._same_path(repo.state_dir(self.root),
                                        os.path.join(self.root, ".local", ".along")))
        owner, sdir = repo.find_context(sub)
        self.assertTrue(repo._same_path(owner, self.root))

    def test_pointer_to_missing_state_does_not_activate(self):
        _put(os.path.join(self.root, "AGENTS.md"), "<!-- along-root: .local -->\n")
        self.assertIsNone(repo.find_hook_root(self.root))

    def test_config_context_roots_declare_a_root(self):
        from alongkit import hostconfig

        home = tempfile.mkdtemp(prefix="along-home-")
        hostconfig.clear_cache()
        try:
            _along(os.path.join(self.root, "state"))
            _put(
                os.path.join(home, ".along", "config.yaml"),
                "version: 1\ncontext_roots:\n  - workspace: "
                + json.dumps(self.root)
                + "\n    root: state\n",
            )
            env_patch = {"HOME": home, "USERPROFILE": home, "ALONG_HOME": os.path.join(home, ".along")}
            with mock.patch.dict(os.environ, env_patch):
                self.assertTrue(repo._same_path(repo.find_hook_root(self.root), self.root))
                self.assertTrue(repo._same_path(repo.state_dir(self.root),
                                                os.path.join(self.root, "state", ".along")))
        finally:
            hostconfig.clear_cache()
            shutil.rmtree(home, ignore_errors=True)


class TestDiagnosticsPlacement(_TempRoot):
    def test_no_state_dir_goes_to_global_diagnostics(self):
        home = tempfile.mkdtemp(prefix="along-home-")
        try:
            env = dict(os.environ, HOME=home, USERPROFILE=home)
            env.pop("ALONG_HOME", None)
            with mock.patch.dict(os.environ, env, clear=True):
                path = repo.ensure_diagnostics_dir(self.root)
            self.assertFalse(os.path.exists(os.path.join(self.root, ".along")))
            self.assertTrue(repo.is_within(path, os.path.join(home, ".along", "diagnostics")))
        finally:
            shutil.rmtree(home, ignore_errors=True)

    def test_declared_root_keeps_diagnostics_in_its_state(self):
        _put(os.path.join(self.root, "AGENTS.md"), "<!-- along-root: .local -->\n")
        _along(os.path.join(self.root, ".local"))
        path = repo.ensure_diagnostics_dir(self.root)
        self.assertTrue(repo._same_path(path, os.path.join(self.root, ".local", ".along", "diagnostics")))
        self.assertFalse(os.path.exists(os.path.join(self.root, ".along")))


class TestHookProcess(_TempRoot):
    """The hook as the runtime runs it: a subprocess fed a JSON payload on stdin."""

    def _run(self, payload: dict, event="PreToolUse", runtime="claude", project_dir=None):
        env = hermetic.isolated_home_env()
        env.pop("CLAUDE_PROJECT_DIR", None)
        if project_dir:
            env["CLAUDE_PROJECT_DIR"] = project_dir
        return subprocess.run([sys.executable, HOOK, "--runtime", runtime, "--event", event],
                              input=json.dumps(payload).encode("utf-8"), capture_output=True,
                              env=env, cwd=self.root, timeout=120)

    def test_bare_agents_md_allows_and_creates_nothing(self):
        _put(os.path.join(self.root, "AGENTS.md"), "# Team instructions\n")
        sub = os.path.join(self.root, "Service")
        os.makedirs(sub)
        target = os.path.join(sub, "a.cs")
        done = self._run({"hook_event_name": "PreToolUse", "tool_name": "Write", "cwd": sub,
                          "tool_input": {"file_path": target, "content": "class A {}\n"}})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stderr.strip(), b"")
        for current, dirs, _files in os.walk(self.root):
            self.assertNotIn(".along", dirs, f"hook created .along/ under {current}")

    def test_stray_diagnostics_dir_does_not_block_edits(self):
        _along(self.root)
        sub = os.path.join(self.root, "Service")
        _put(os.path.join(sub, ".along", "diagnostics", "hook_heartbeat.json"), "{}\n")
        event = _edit_tool_event(os.path.join(sub, "a.py"), self.root)
        self.assertIsNone(check_subproject_boundary(event, self.root))

    def test_antigravity_allow_outside_a_context_is_json(self):
        done = self._run({"toolCall": {"name": "write_to_file", "args": {"TargetFile": "x"}},
                          "workspacePaths": [self.root]}, runtime="antigravity")
        self.assertEqual(done.returncode, 0)
        self.assertEqual(json.loads(done.stdout.decode("utf-8")), {"decision": "allow"})

    def test_workspace_read_answers_without_the_pipeline(self):
        _along(self.root)
        payload = {"tool_name": "Read", "cwd": self.root,
                   "tool_input": {"file_path": os.path.join(self.root, "src", "a.py")}}
        self.assertEqual(hookpreflight.preflight(json.dumps(payload), "claude", "PreToolUse"), (0, ""))
        docs = {"tool_name": "Grep", "cwd": self.root, "tool_input": {"path": os.path.join(self.root, "docs")}}
        self.assertIsNone(hookpreflight.preflight(json.dumps(docs), "claude", "PreToolUse"))
        outside = {"tool_name": "Read", "cwd": self.root,
                   "tool_input": {"file_path": os.path.join(os.path.dirname(self.root), "other.txt")}}
        self.assertIsNone(hookpreflight.preflight(json.dumps(outside), "claude", "PreToolUse"))

    def test_preflight_grep_leading_backslash_regex_is_workspace_read(self):
        _along(self.root)
        regex = chr(92) + ".along" + chr(92) + ".env|along-home|" + chr(92) + ".env"
        grep_payload = {
            "tool_name": "Grep",
            "cwd": self.root,
            "tool_input": {"path": os.path.join(self.root, "src"), "pattern": regex},
        }
        self.assertEqual(hookpreflight.preflight(json.dumps(grep_payload), "claude", "PreToolUse"), (0, ""))
        glob_payload = {
            "tool_name": "Glob",
            "cwd": self.root,
            "tool_input": {"pattern": os.path.join(os.path.dirname(self.root), "x", "*.py")},
        }
        self.assertIsNone(hookpreflight.preflight(json.dumps(glob_payload), "claude", "PreToolUse"))
        grep_outside_glob = {
            "tool_name": "Grep",
            "cwd": self.root,
            "tool_input": {
                "path": os.path.join(self.root, "src"),
                "pattern": "TODO",
                "glob": os.path.join(os.path.dirname(self.root), "x", "*.py"),
            },
        }
        self.assertIsNone(hookpreflight.preflight(json.dumps(grep_outside_glob), "claude", "PreToolUse"))

    def test_gates_still_run_inside_a_context(self):
        _along(self.root)
        target = os.path.join(self.root, ".along", "ISSUES.md")
        done = self._run({"hook_event_name": "PreToolUse", "tool_name": "Write", "cwd": self.root,
                          "tool_input": {"file_path": target, "content": "# hand edit\n"}})
        # projection_protection holds a hand edit of a compiled projection.
        self.assertIn(b"Projection Protection Violation", done.stdout + done.stderr)

    def test_multi_root_find_hook_root_and_preflight(self):
        base = tempfile.mkdtemp(prefix="along-multi-root-")
        try:
            non_along = os.path.join(base, "tools")
            repo_a = os.path.join(base, "repo_a")
            repo_b = os.path.join(base, "repo_b")
            for d in (non_along, repo_a, repo_b):
                os.makedirs(d)
            _along(repo_a)
            _along(repo_b)

            # Non-Along folder first in workspace_roots still resolves repo_a
            resolved = repo.find_hook_root(cwd=non_along, workspace_roots=[non_along, repo_a])
            self.assertTrue(repo._same_path(resolved, repo_a))

            # Disjoint Along repos: target_path routes to repo_b; absent target_path routes to repo_a
            resolved_b = repo.find_hook_root(
                cwd=non_along,
                workspace_roots=[non_along, repo_a, repo_b],
                target_path=os.path.join(repo_b, "src", "x.py"),
            )
            self.assertTrue(repo._same_path(resolved_b, repo_b))

            resolved_fallback = repo.find_hook_root(
                cwd=non_along,
                workspace_roots=[non_along, repo_a, repo_b],
                target_path=None,
            )
            self.assertTrue(repo._same_path(resolved_fallback, repo_a))

            # Preflight: read inside repo_b/src fast-allows; read inside repo_b/docs or non_along falls through
            p_src = {
                "toolCall": {"name": "view_file", "args": {"AbsolutePath": os.path.join(repo_b, "src", "x.py")}},
                "workspacePaths": [non_along, repo_a, repo_b],
            }
            self.assertIsNotNone(hookpreflight.preflight(json.dumps(p_src), "antigravity", "PreToolUse"))

            p_docs = {
                "toolCall": {"name": "view_file", "args": {"AbsolutePath": os.path.join(repo_b, "docs", "INDEX.md")}},
                "workspacePaths": [non_along, repo_a, repo_b],
            }
            self.assertIsNone(hookpreflight.preflight(json.dumps(p_docs), "antigravity", "PreToolUse"))

            p_non_along = {
                "toolCall": {"name": "view_file", "args": {"AbsolutePath": os.path.join(non_along, "readme.txt")}},
                "workspacePaths": [non_along, repo_a],
            }
            self.assertIsNone(hookpreflight.preflight(json.dumps(p_non_along), "antigravity", "PreToolUse"))
        finally:
            shutil.rmtree(base, ignore_errors=True)


class TestPlanGate(_TempRoot):
    def setUp(self):
        super().setUp()
        _along(self.root)
        self.src = os.path.join(self.root, "src", "a.py")

    def test_unbound_session_is_not_held_by_default(self):
        self.assertIsNone(check_mutation_authorization(_edit_tool_event(self.src, self.root), self.root))

    def test_unbound_session_is_held_when_the_repository_opts_in(self):
        res = check_mutation_authorization(_edit_tool_event(self.src, self.root), self.root,
                                           options={"enforce_unbound": True})
        reason = res.reason if hasattr(res, "reason") else (res or "")
        self.assertIn("require-plan-approval", reason)

    def test_bound_session_without_approval_is_held(self):
        session.bind_session(self.root, "work", key=session.session_key("claude", "sess-1"))
        res = check_mutation_authorization(_edit_tool_event(self.src, self.root), self.root)
        reason = res.reason if hasattr(res, "reason") else (res or "")
        self.assertIn("require-plan-approval", reason)

    def test_shell_is_never_held_before_it_runs(self):
        # [debt--gate-simplification]: shell results are judged at Stop by git status.
        session.bind_session(self.root, "work", key=session.session_key("claude", "sess-1"))
        for cmd in ("dotnet build -v q", "rm -rf src", "python tools/x.py", 'along commit "fix" -i work --all'):
            with self.subTest(cmd=cmd):
                self.assertIsNone(check_mutation_authorization(_bash_tool_event(cmd, self.root), self.root))

    def test_declared_root_whitelists_its_state_paths(self):
        nested = tempfile.mkdtemp(prefix="along-declared-")
        try:
            _put(os.path.join(nested, "AGENTS.md"), "<!-- along-root: .local -->\n")
            _along(os.path.join(nested, ".local"))
            issue = os.path.join(nested, ".local", ".along", "ISSUES", "bug--x.md")
            reason = check_mutation_authorization(_edit_tool_event(issue, nested), nested,
                                                  options={"enforce_unbound": True})
            self.assertIsNone(reason)
            self.assertIsNone(check_subproject_boundary(_edit_tool_event(issue, nested), nested))
        finally:
            shutil.rmtree(nested, ignore_errors=True)


class TestCommitAfterWrap(_TempRoot):
    """`along wrap` leaves a completion token for the session that had its plan approved.

    Commits themselves are no longer held by the plan gate [debt--gate-simplification]; the
    tokens still drive closeout and the wrapped-work warning. See [bug--commit-blocked-after-wrap].
    """
    ENFORCE = {"enforce_unbound": True}

    def setUp(self):
        super().setUp()
        _along(self.root)
        self.src = os.path.join(self.root, "src", "a.py")
        self.key = session.session_key("claude", "sess-1")

    def _wrap(self, slug="work", approve=True, key=None):
        """What `along wrap` does to the session: bind, approve, purge with completion."""
        key = key or self.key
        session.init_session(self.root, slug)
        session.bind_session(self.root, slug, key=key)
        if approve:
            session.record_plan_approval(self.root, key)
        session.purge_session(self.root, slug, key=key, complete=True)

    def test_approved_wrap_leaves_a_token(self):
        self._wrap()
        self.assertEqual(session.completion_tokens(self.root, self.key), ["work"])

    def test_unapproved_wrap_leaves_no_token(self):
        self._wrap(approve=False)
        self.assertEqual(session.completion_tokens(self.root, self.key), [])

    def test_scratch_purge_leaves_no_token(self):
        session.init_session(self.root, "work")
        session.bind_session(self.root, "work", key=self.key)
        session.record_plan_approval(self.root, self.key)
        session.purge_session(self.root, "work", key=self.key)
        self.assertEqual(session.completion_tokens(self.root, self.key), [])

    def test_source_edits_after_wrap_stay_held(self):
        self._wrap()
        self.assertIsNotNone(check_mutation_authorization(
            _edit_tool_event(self.src, self.root), self.root, options=self.ENFORCE))

    def test_consumed_token_is_gone(self):
        self._wrap()
        self.assertTrue(session.consume_completion_token(self.root, self.key, "work"))
        self.assertEqual(session.completion_tokens(self.root, self.key), [])
        self.assertIsNone(session.load_binding(self.root, self.key), "an empty binding is removed")

    def test_fresh_session_does_not_inherit_an_orphan_approval(self):
        """An approved blackboard whose session ended approves nobody else (Rev 2)."""
        session.init_session(self.root, "orphan")
        session.update_state(self.root, "orphan", phase="execution", plan_approved=True)
        edit = _edit_tool_event(self.src, self.root, key="fresh")
        res = check_mutation_authorization(edit, self.root, options=self.ENFORCE)
        reason = res.reason if hasattr(res, "reason") else (res or "")
        self.assertIn("require-plan-approval", reason)
        session.bind_session(self.root, "orphan", key=session.session_key("claude", "fresh"))
        self.assertIsNone(check_mutation_authorization(edit, self.root, options=self.ENFORCE),
                          "the bound session uses its blackboard")


class TestActivityTrace(_TempRoot):
    def setUp(self):
        super().setUp()
        _along(self.root)
        self.key = session.session_key("claude", "sess-1")
        self.src = os.path.join(self.root, "src", "a.py")

    def test_pre_tool_write_is_not_an_edit(self):
        record_tool_activity(_edit_tool_event(self.src, self.root), self.root)
        self.assertIsNone(load_activity_trace(self.root, self.key).get("last_edit_time"))
        record_tool_activity(_edit_tool_event(self.src, self.root, HookEventType.POST_TOOL_USE), self.root)
        self.assertIsNotNone(load_activity_trace(self.root, self.key).get("last_edit_time"))

    def test_rejected_write_never_reaches_the_trace(self):
        _put(os.path.join(self.root, ".along", "rules", "gates.yaml"),
               "version: 1\ngates:\n  - id: require_plan_approval\n    enforce_unbound: true\n")
        engine = HookEngine(config=HooksConfig(mode="enforce"), repo_root=self.root)
        result = engine.evaluate(_edit_tool_event(self.src, self.root), repo_root=self.root)
        self.assertTrue(result.is_denied)
        self.assertIsNone(load_activity_trace(self.root, self.key).get("last_edit_time"))

    def test_unbound_session_does_not_demand_tests(self):
        stop = HookEvent(event_type=HookEventType.STOP, workspace_root=self.root, runtime="claude",
                         conversation_id="sess-1")
        record_tool_activity(_edit_tool_event(self.src, self.root, HookEventType.POST_TOOL_USE), self.root)
        self.assertIsNone(check_test_before_stop(stop, self.root))
        enforce = {"enforce_unbound": True}
        self.assertIn("test-before-stop", check_test_before_stop(stop, self.root, options=enforce) or "")

    def test_raw_test_runner_raises_no_notice_and_notices_keep_their_format(self):
        # The command line is not read [debt--gates-drop-command-parsing]: no raw-runner notice.
        from alongkit.hooks.adapters.claude import ClaudeCodeAdapter
        from alongkit.hooks.models import GateDecision, GateResult
        _put(os.path.join(self.root, ".along", "scripts", "test.py"), "print('test')\n")
        engine = HookEngine(config=HooksConfig(mode="enforce"), repo_root=self.root)
        event = _bash_tool_event("pnpm run test", self.root)
        result = engine.evaluate(event, repo_root=self.root)
        self.assertTrue(result.is_allowed)
        self.assertFalse(result.notice and "test_before_stop" in result.notice)

        # An advisory notice reaches each runtime in its own field.
        result = GateResult(decision=GateDecision.ALLOW, notice="[Along] advisory notice")
        adapter = ClaudeCodeAdapter()
        adapter.parse(json.dumps({"tool_name": "Bash", "tool_input": {"command": "ls"}}), event_type=HookEventType.PRE_TOOL_USE)
        code, out = adapter.format_response(result)
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertIn("advisory notice", data.get("systemMessage", ""))
        self.assertIn("additionalContext", data.get("hookSpecificOutput", {}))

        from alongkit.hooks.adapters.antigravity import AntigravityAdapter
        agy = AntigravityAdapter()
        agy.parse(json.dumps({"toolCall": {"name": "run_command", "args": {"CommandLine": "ls"}}}),
                  event_type=HookEventType.PRE_TOOL_USE)
        agy_code, agy_out = agy.format_response(result)
        self.assertEqual(agy_code, 0)
        agy_data = json.loads(agy_out)
        self.assertEqual(agy_data["decision"], "allow")
        self.assertIn("advisory notice", agy_data.get("reason", ""))
        self.assertNotIn("systemMessage", agy_data)
        self.assertNotIn("additionalContext", agy_data)

    def test_raw_test_runner_has_no_notice_without_lifecycle_hook(self):
        engine = HookEngine(config=HooksConfig(mode="enforce"), repo_root=self.root)
        event = _bash_tool_event("pnpm run test", self.root)
        result = engine.evaluate(event, repo_root=self.root)
        self.assertTrue(result.is_allowed)
        self.assertIsNone(result.notice)

    def test_lifecycle_runner_has_no_notice(self):
        _put(os.path.join(self.root, ".along", "scripts", "test.py"), "print('test')\n")
        engine = HookEngine(config=HooksConfig(mode="enforce"), repo_root=self.root)
        event = _bash_tool_event("python .along/scripts/test.py", self.root)
        result = engine.evaluate(event, repo_root=self.root)
        self.assertTrue(result.is_allowed)
        self.assertIsNone(result.notice)


if __name__ == "__main__":
    unittest.main()
