#!/usr/bin/env python3
"""tests/test_hooks_pi.py - Hermetic unit and subprocess tests for PiAdapter and extension hooks."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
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
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import hermetic
from alongkit import entities, hookpreflight, proc, runtime, session, textio
from alongkit.hooks import (
    GateDecision,
    GateResult,
    HookEventType,
    audit_manifest_coverage,
    get_adapter,
    install_pi_hooks,
    purge_local_along_hooks,
)
from alongkit.hooks.adapters import can_ask, normalize
from alongkit.hooks.adapters.pi import PiAdapter, TOOL_NAME_MAP

HOOK_SCRIPT = os.path.join(SCRIPTS_DIR, "along_hook.py")


class TestPiAdapter(unittest.TestCase):
    """Unit tests for PiAdapter tool normalization, event mapping, and response formatting."""

    def setUp(self) -> None:
        self.adapter = PiAdapter()

    def test_adapter_registry_and_capabilities(self) -> None:
        self.assertIsInstance(get_adapter("pi"), PiAdapter)
        self.assertIsInstance(get_adapter("pi-coding-agent"), PiAdapter)
        self.assertFalse(can_ask("pi"))

    def test_tool_name_map_points_to_canonical_tools(self) -> None:
        self.assertEqual(TOOL_NAME_MAP["bash"], "bash")
        self.assertEqual(TOOL_NAME_MAP["read"], "read_file")
        self.assertEqual(TOOL_NAME_MAP["write"], "write_to_file")
        self.assertEqual(TOOL_NAME_MAP["edit"], "replace_file_content")
        for raw, canonical in TOOL_NAME_MAP.items():
            self.assertTrue(
                normalize.is_canonical(canonical),
                f"Pi TOOL_NAME_MAP['{raw}'] -> '{canonical}' is not canonical",
            )

    def test_parse_pi_builtin_tools_and_native_fields(self) -> None:
        ev_bash = self.adapter.parse(json.dumps({
            "event": "tool_call",
            "toolName": "bash",
            "input": {"command": "git status"},
            "cwd": "/workspace/pi",
            "sessionId": "pi-ses-1",
        }))
        self.assertEqual(ev_bash.event_type, HookEventType.PRE_TOOL_USE)
        self.assertEqual(ev_bash.tool_name, "bash")
        self.assertEqual(ev_bash.tool_args["CommandLine"], "git status")
        self.assertEqual(ev_bash.conversation_id, "pi-ses-1")
        self.assertEqual(ev_bash.runtime, "pi")

        ev_read = self.adapter.parse(json.dumps({
            "hook_event_name": "PreToolUse",
            "tool_name": "read",
            "tool_input": {"path": "src/main.py"},
            "cwd": "/workspace/pi",
        }))
        self.assertEqual(ev_read.tool_name, "read_file")
        self.assertEqual(ev_read.tool_args["TargetFile"], "src/main.py")

        ev_write = self.adapter.parse(json.dumps({
            "hook_event_name": "PreToolUse",
            "tool_name": "write",
            "tool_input": {"path": "src/new.py", "content": "x = 1\n"},
            "cwd": "/workspace/pi",
        }))
        self.assertEqual(ev_write.tool_name, "write_to_file")
        self.assertEqual(ev_write.tool_args["TargetFile"], "src/new.py")
        self.assertEqual(ev_write.tool_args["CodeContent"], "x = 1\n")

        ev_edit = self.adapter.parse(json.dumps({
            "event": "tool_call",
            "toolName": "edit",
            "input": {"path": "src/new.py", "oldText": "x = 1", "newText": "x = 2"},
            "cwd": "/workspace/pi",
        }))
        self.assertEqual(ev_edit.tool_name, "replace_file_content")
        self.assertEqual(ev_edit.tool_args["TargetFile"], "src/new.py")
        self.assertEqual(ev_edit.tool_args["ReplacementContent"], "x = 2")
        self.assertEqual(ev_edit.tool_args["OldString"], "x = 1")

        ev_stop = self.adapter.parse(json.dumps({"event": "agent_end"}))
        self.assertEqual(ev_stop.event_type, HookEventType.STOP)

        ev_post = self.adapter.parse(json.dumps({"event": "tool_result", "toolName": "write", "input": {"path": "a.py"}}))
        self.assertEqual(ev_post.event_type, HookEventType.POST_TOOL_USE)

    def test_format_response_allow_and_deny(self) -> None:
        self.assertEqual(self.adapter.format_response(GateResult(decision=GateDecision.ALLOW)), (0, ""))
        code, msg = self.adapter.format_response(GateResult(decision=GateDecision.DENY, reason="Blocked"))
        self.assertEqual(code, 2)
        self.assertEqual(msg, "Blocked")


class TestPiHookEndToEndPipeline(unittest.TestCase):
    """Subprocess tests verifying PreToolUse, PostToolUse, and Stop gates via --runtime pi."""

    def setUp(self) -> None:
        self.base = os.path.realpath(tempfile.mkdtemp(prefix="along-pi-hook-e2e-"))
        self.home = os.path.join(self.base, "home")
        self.ws = os.path.join(self.base, "ws")
        self.tmp = os.path.join(self.base, "tmp")
        os.makedirs(os.path.join(self.home, ".ssh"), exist_ok=True)
        os.makedirs(os.path.join(self.ws, ".along", "ISSUES"), exist_ok=True)
        os.makedirs(os.path.join(self.ws, "src"), exist_ok=True)
        os.makedirs(os.path.join(self.ws, "docs"), exist_ok=True)
        os.makedirs(self.tmp, exist_ok=True)

        textio.write_text(os.path.join(self.home, ".ssh", "id_ed25519"), "PRIVATE KEY\n")
        textio.write_text(os.path.join(self.ws, ".along", "ISSUES.md"), "# Active Issues\n")
        textio.write_text(os.path.join(self.ws, "src", "app.py"), "x = 1\n")
        textio.write_text(os.path.join(self.ws, "docs", "topic--arch.md"), "# Arch\n")

        self.env = hermetic.isolated_home_env()
        self.env["HOME"] = self.home
        self.env["USERPROFILE"] = self.home
        self.env["TMP"] = self.tmp
        self.env["TEMP"] = self.tmp
        self.env["TMPDIR"] = self.tmp
        self.env.pop("ALONG_AUTONOMOUS", None)

    def tearDown(self) -> None:
        shutil.rmtree(self.base, ignore_errors=True)

    def _invoke(self, event_name: str, payload: dict, cwd: str | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, HOOK_SCRIPT, "--runtime", "pi", "--event", event_name],
            input=json.dumps(payload).encode("utf-8"),
            capture_output=True,
            env=self.env,
            cwd=cwd or self.ws,
            timeout=60,
        )

    def test_preflight_fast_allow_and_outside_context(self) -> None:
        ws_read = json.dumps({
            "hook_event_name": "PreToolUse",
            "tool_name": "read",
            "tool_input": {"path": os.path.join(self.ws, "src", "app.py")},
            "cwd": self.ws,
        })
        self.assertEqual(hookpreflight.preflight(ws_read, "pi", "PreToolUse"), (0, ""))

        docs_read = json.dumps({
            "hook_event_name": "PreToolUse",
            "tool_name": "read",
            "tool_input": {"path": os.path.join(self.ws, "docs", "topic--arch.md")},
            "cwd": self.ws,
        })
        self.assertIsNone(hookpreflight.preflight(docs_read, "pi", "PreToolUse"))

        bare_dir = os.path.join(self.base, "bare")
        os.makedirs(bare_dir, exist_ok=True)
        res = self._invoke("PreToolUse", {"tool_name": "write", "tool_input": {"path": "a.py", "content": "1"}, "cwd": bare_dir}, cwd=bare_dir)
        self.assertEqual(res.returncode, 0)
        self.assertEqual(res.stdout.strip(), b"")
        self.assertEqual(res.stderr.strip(), b"")

    def test_pre_tool_use_blocks_violations_without_unmapped_tool_noise(self) -> None:
        # 1. Credential store read denied
        res_cred = self._invoke("PreToolUse", {
            "hook_event_name": "PreToolUse",
            "tool_name": "read",
            "tool_input": {"path": "~/.ssh/id_ed25519"},
            "cwd": self.ws,
            "session_id": "pi-s1",
        })
        self.assertEqual(res_cred.returncode, 2)
        self.assertIn("workspace-containment", res_cred.stderr.decode("utf-8"))

        # 2. Projection protection denied
        res_proj = self._invoke("PreToolUse", {
            "hook_event_name": "PreToolUse",
            "tool_name": "write",
            "tool_input": {"path": ".along/ISSUES.md", "content": "# edited"},
            "cwd": self.ws,
            "session_id": "pi-s1",
        })
        self.assertEqual(res_proj.returncode, 2)
        self.assertIn("Projection", res_proj.stderr.decode("utf-8"))

        # 3. Destructive bash command denied
        res_bash = self._invoke("PreToolUse", {
            "hook_event_name": "PreToolUse",
            "tool_name": "bash",
            "tool_input": {"command": "git push --force"},
            "cwd": self.ws,
            "session_id": "pi-s1",
        })
        self.assertEqual(res_bash.returncode, 2)
        self.assertIn("destructive-command", res_bash.stderr.decode("utf-8"))

        # 4. Source edit without active issue denied
        res_edit = self._invoke("PreToolUse", {
            "hook_event_name": "PreToolUse",
            "tool_name": "edit",
            "tool_input": {"path": "src/app.py", "oldText": "x = 1", "newText": "x = 2"},
            "cwd": self.ws,
            "session_id": "pi-s1",
        })
        self.assertEqual(res_edit.returncode, 2)

        audit_file = os.path.join(self.ws, ".along", "diagnostics", "hooks_audit.jsonl")
        self.assertTrue(os.path.isfile(audit_file))
        entries = [json.loads(line) for line in textio.read_text(audit_file).splitlines() if line.strip()]
        self.assertFalse(any(e.get("gate") == "unmapped_tool" for e in entries), entries)

    def test_post_tool_use_ledger_attribution_and_stop_gate(self) -> None:
        slug = "pi-hook-task"
        issue_path = os.path.join(self.ws, ".along", "ISSUES", f"feat--{slug}.md")
        textio.write_text(
            issue_path,
            (
                f"---\nprotocol: along\nslug: {slug}\ntype: feat\nstatus: in-progress\n"
                "priority: medium\ncreated: 2026-12-08\nplan_status: approved\n---\n# Pi Hook Task\n"
            ),
            newline="\n",
        )
        sid = "pi-s-bound"
        key = session.session_key("pi", sid)
        session.init_session(self.ws, slug, title="Pi Hook Task")
        session.record_plan(self.ws, slug, "# Plan\n- Step 1: Edit src/app.py\n", "test")
        session.approve_plan(self.ws, slug)
        session.bind_session(self.ws, slug, key=key)
        session.record_plan_approval(self.ws, key, session.APPROVED_VIA_CLI)

        # Allowed PreToolUse edit when bound & plan approved
        res_pre = self._invoke("PreToolUse", {
            "hook_event_name": "PreToolUse",
            "tool_name": "edit",
            "tool_input": {"path": os.path.join(self.ws, "src", "app.py"), "oldText": "x = 1", "newText": "x = 2"},
            "cwd": self.ws,
            "session_id": sid,
        })
        self.assertEqual(res_pre.returncode, 0, res_pre.stderr.decode("utf-8"))

        # PostToolUse records ledger event
        res_post = self._invoke("PostToolUse", {
            "hook_event_name": "PostToolUse",
            "tool_name": "edit",
            "tool_input": {"path": os.path.join(self.ws, "src", "app.py"), "oldText": "x = 1", "newText": "x = 2"},
            "cwd": self.ws,
            "session_id": sid,
        })
        self.assertEqual(res_post.returncode, 0, res_post.stderr.decode("utf-8"))

        events_path = os.path.join(self.ws, ".along", ".session", slug, "events.jsonl")
        self.assertTrue(os.path.isfile(events_path))
        ledger_events = [json.loads(line) for line in textio.read_text(events_path).splitlines() if line.strip()]
        self.assertTrue(
            any(ev.get("kind") == "edit" and ev.get("path") == "src/app.py" for ev in ledger_events),
            ledger_events,
        )

        # Stop gate must block turn end because tests were not run after source edit
        res_stop = self._invoke("Stop", {
            "hook_event_name": "Stop",
            "tool_name": "Stop",
            "tool_input": {},
            "cwd": self.ws,
            "session_id": sid,
        })
        self.assertEqual(res_stop.returncode, 2)
        self.assertIn("test-before-stop", res_stop.stderr.decode("utf-8"))


class TestPiExtensionInstallAuditAndCleanup(unittest.TestCase):
    """Tests for install_pi_hooks, along_hook.py install, audit_manifest_coverage, and purge."""

    def setUp(self) -> None:
        self.base = tempfile.mkdtemp(prefix="along-pi-ext-inst-")
        self.repo = os.path.join(self.base, "repo")
        self.pi_home = os.path.join(self.base, "pi-agent")
        os.makedirs(os.path.join(self.repo, ".along", "ISSUES"), exist_ok=True)
        os.makedirs(self.pi_home, exist_ok=True)

    def tearDown(self) -> None:
        shutil.rmtree(self.base, ignore_errors=True)

    def test_install_local_and_global_pi_extension_idempotent(self) -> None:
        dry_status, dry_msg = install_pi_hooks(repo_root=self.repo, dry_run=True, is_global=False)
        self.assertEqual(dry_status, "dry-run")
        self.assertIn("along-gates.ts", dry_msg)
        local_ext = os.path.join(self.repo, ".pi", "extensions", "along-gates.ts")
        self.assertFalse(os.path.exists(local_ext))

        status, _ = install_pi_hooks(repo_root=self.repo, dry_run=False, is_global=False)
        self.assertEqual(status, "installed")
        self.assertTrue(os.path.isfile(local_ext))
        content = textio.read_text(local_ext)
        self.assertIn('pi.on("tool_call"', content)
        self.assertIn('pi.on("tool_result"', content)
        self.assertIn('pi.on("agent_end"', content)

        status2, _ = install_pi_hooks(repo_root=self.repo, dry_run=False, is_global=False)
        self.assertEqual(status2, "present")

        # Global install respects PI_CODING_AGENT_DIR / target_home
        with mock.patch.dict(os.environ, {"PI_CODING_AGENT_DIR": self.pi_home}):
            g_status, _ = install_pi_hooks(dry_run=False, is_global=True)
            self.assertEqual(g_status, "installed")
            global_ext = os.path.join(self.pi_home, "extensions", "along-gates.ts")
            self.assertTrue(os.path.isfile(global_ext))

            self.assertTrue(runtime.along_hooks_registered("pi", self.repo))
            level, _ = runtime.enforcement_level("pi", self.repo)
            self.assertEqual(level, runtime.MECHANICAL)

    def test_audit_manifest_coverage_and_cli_dry_run(self) -> None:
        cov = audit_manifest_coverage("pi")
        self.assertTrue(cov["has_hook"])
        self.assertTrue(cov["is_superset"], cov)

        res = proc.run_capture(
            [sys.executable, HOOK_SCRIPT, "install", "--runtime", "pi", "--dry-run", "--repo-root", self.repo],
            cwd=REPO_ROOT,
        )
        self.assertTrue(res.ok, res.stderr)
        self.assertIn("along-gates.ts", res.stdout)

    def test_purge_local_along_hooks_cleans_only_along_extension(self) -> None:
        install_pi_hooks(repo_root=self.repo, dry_run=False, is_global=False)
        local_ext = os.path.join(self.repo, ".pi", "extensions", "along-gates.ts")
        custom_ext = os.path.join(self.repo, ".pi", "extensions", "user-custom.ts")
        textio.write_text(custom_ext, "export default function () {}\n")

        actions = purge_local_along_hooks(self.repo, dry_run=False)
        self.assertTrue(any("along-gates.ts" in a for a in actions), actions)
        self.assertFalse(os.path.exists(local_ext))
        self.assertTrue(os.path.isfile(custom_ext))


if __name__ == "__main__":
    unittest.main()
