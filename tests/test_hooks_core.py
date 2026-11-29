#!/usr/bin/env python3
"""
tests/test_hooks_core.py - Hermetic unit tests for the core hook engine and gates.

Banned characters are constructed with chr() so this test file itself remains clean.
All tests execute in isolated throwaway directories without touching repo state.
"""

from __future__ import annotations

import io
import json
import os
import shutil
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from alongkit import bootstrap
bootstrap.ensure_deps()

from alongkit import proc, session


from alongkit.hooks import (
    GateDecision,
    GateResult,
    HookEngine,
    HookEvent,
    HookEventType,
    HooksConfig,
    evaluate_event,
    get_adapter,
)
from alongkit.hooks.config import HookMode
from alongkit.hooks.gates import (
    CliSafetyGate,
    ProjectionProtectionGate,
    TypographyGate,
)

EM_DASH = chr(0x2014)
LEFT_CURLY_QUOTE = chr(0x201C)
RIGHT_CURLY_QUOTE = chr(0x201D)
NBSP = chr(0x00A0)
ELLIPSIS_GLYPH = chr(0x2026)


class TestTypographyGate(unittest.TestCase):
    def setUp(self):
        self.gate = TypographyGate()

    def test_clean_ascii_is_allowed(self):
        event = HookEvent(
            event_type=HookEventType.PRE_TOOL_USE,
            tool_name="write_to_file",
            tool_args={"TargetFile": "src/main.py", "CodeContent": "x = 'hello world'\n"},
        )
        result = self.gate.evaluate(event)
        self.assertEqual(result.decision, GateDecision.ALLOW)

    def test_em_dash_in_write_to_file_is_denied(self):
        bad_text = f"title = 'hello {EM_DASH} world'\n"
        event = HookEvent(
            event_type=HookEventType.PRE_TOOL_USE,
            tool_name="write_to_file",
            tool_args={"TargetFile": "docs/guide.md", "CodeContent": bad_text},
        )
        result = self.gate.evaluate(event)
        self.assertEqual(result.decision, GateDecision.DENY)
        self.assertIn("Typography Gate Violation", result.reason or "")
        self.assertIn("em dash", result.reason or "")
        self.assertIn("line", result.reason or "")

    def test_curly_quotes_in_replace_file_content_is_denied(self):
        bad_text = f"value = {LEFT_CURLY_QUOTE}quoted{RIGHT_CURLY_QUOTE}\n"
        event = HookEvent(
            event_type=HookEventType.PRE_TOOL_USE,
            tool_name="replace_file_content",
            tool_args={"TargetFile": "src/utils.py", "ReplacementContent": bad_text},
        )
        result = self.gate.evaluate(event)
        self.assertEqual(result.decision, GateDecision.DENY)
        self.assertIn("curly double quote", result.reason or "")

    def test_localized_directories_are_skipped(self):
        bad_text = f"welcome = 'bonjour {LEFT_CURLY_QUOTE}'\n"
        event = HookEvent(
            event_type=HookEventType.PRE_TOOL_USE,
            tool_name="write_to_file",
            tool_args={"TargetFile": "locales/fr.json", "CodeContent": bad_text},
        )
        result = self.gate.evaluate(event)
        self.assertEqual(result.decision, GateDecision.ALLOW)

    def test_non_governed_extensions_are_skipped(self):
        bad_text = f"binary data with {EM_DASH}"
        event = HookEvent(
            event_type=HookEventType.PRE_TOOL_USE,
            tool_name="write_to_file",
            tool_args={"TargetFile": "assets/data.bin", "CodeContent": bad_text},
        )
        result = self.gate.evaluate(event)
        self.assertEqual(result.decision, GateDecision.ALLOW)


class TestProjectionProtectionGate(unittest.TestCase):
    def setUp(self):
        self.gate = ProjectionProtectionGate()

    def test_direct_edit_to_issues_projection_is_denied(self):
        event = HookEvent(
            event_type=HookEventType.PRE_TOOL_USE,
            tool_name="write_to_file",
            tool_args={"TargetFile": ".along/ISSUES.md", "CodeContent": "# Fake Edit\n"},
        )
        result = self.gate.evaluate(event)
        self.assertEqual(result.decision, GateDecision.DENY)
        self.assertIn("Projection Protection Violation", result.reason or "")
        self.assertIn("Single Source of Truth", result.reason or "")

    def test_direct_edit_to_docs_index_is_denied(self):
        event = HookEvent(
            event_type=HookEventType.PRE_TOOL_USE,
            tool_name="replace_file_content",
            tool_args={"TargetFile": "docs/INDEX.md", "ReplacementContent": "# Index\n"},
        )
        result = self.gate.evaluate(event)
        self.assertEqual(result.decision, GateDecision.DENY)
        self.assertIn("Projection Protection Violation", result.reason or "")

    def test_edit_to_atomic_issue_is_allowed(self):
        event = HookEvent(
            event_type=HookEventType.PRE_TOOL_USE,
            tool_name="write_to_file",
            tool_args={"TargetFile": ".along/ISSUES/feat--sample.md", "CodeContent": "---\n---\n"},
        )
        result = self.gate.evaluate(event)
        self.assertEqual(result.decision, GateDecision.ALLOW)


class TestCliSafetyGate(unittest.TestCase):
    def setUp(self):
        self.gate = CliSafetyGate()

    def test_clean_shell_command_is_allowed(self):
        event = HookEvent(
            event_type=HookEventType.PRE_TOOL_USE,
            tool_name="run_command",
            tool_args={"CommandLine": "pytest -q"},
        )
        result = self.gate.evaluate(event)
        self.assertEqual(result.decision, GateDecision.ALLOW)

    def test_heredoc_is_denied(self):
        event = HookEvent(
            event_type=HookEventType.PRE_TOOL_USE,
            tool_name="run_command",
            tool_args={"CommandLine": "cat <<EOF > test.py\nx = 1\nEOF"},
        )
        result = self.gate.evaluate(event)
        self.assertEqual(result.decision, GateDecision.DENY)
        self.assertIn("Heredoc syntax", result.reason or "")

    def test_inline_python_writer_is_denied(self):
        event = HookEvent(
            event_type=HookEventType.PRE_TOOL_USE,
            tool_name="run_command",
            tool_args={"CommandLine": "python -c \"open('out.py', 'w').write('data')\""},
        )
        result = self.gate.evaluate(event)
        self.assertEqual(result.decision, GateDecision.DENY)
        self.assertIn("Inline Python file writer", result.reason or "")

    def test_git_reset_hard_is_left_to_destructive_command(self):
        # [debt--gate-simplification]: judged by git status in alongkit.hooks.deletion.
        event = HookEvent(
            event_type=HookEventType.PRE_TOOL_USE,
            tool_name="run_command",
            tool_args={"CommandLine": "git reset --hard HEAD~1"},
        )
        self.assertEqual(self.gate.evaluate(event).decision, GateDecision.ALLOW)

    def test_global_npm_install_is_denied(self):
        event = HookEvent(
            event_type=HookEventType.PRE_TOOL_USE,
            tool_name="run_command",
            tool_args={"CommandLine": "npm install -g along-tools"},
        )
        result = self.gate.evaluate(event)
        self.assertEqual(result.decision, GateDecision.DENY)
        self.assertIn("npm -g", result.reason or "")


class TestAntigravityAdapter(unittest.TestCase):
    def setUp(self):
        self.adapter = get_adapter("antigravity")

    def test_parse_pre_tool_use(self):
        raw_json = json.dumps({
            "toolCall": {
                "name": "write_to_file",
                "args": {
                    "TargetFile": "test.txt",
                    "CodeContent": "hello",
                },
            },
            "stepIdx": 5,
            "conversationId": "conv-123",
            "workspacePaths": ["/workspace/proj"],
        })
        event = self.adapter.parse(raw_json, event_type=HookEventType.PRE_TOOL_USE)
        self.assertEqual(event.event_type, HookEventType.PRE_TOOL_USE)
        self.assertEqual(event.tool_name, "write_to_file")
        self.assertEqual(event.tool_args["TargetFile"], "test.txt")
        self.assertEqual(event.workspace_root, "/workspace/proj")
        self.assertEqual(event.conversation_id, "conv-123")
        self.assertEqual(event.step_idx, 5)

    def test_format_allow_response(self):
        result = GateResult(decision=GateDecision.ALLOW)
        code, output_str = self.adapter.format_response(result)
        self.assertEqual(code, 0)
        data = json.loads(output_str)
        self.assertEqual(data["decision"], "allow")

    def test_format_deny_response(self):
        result = GateResult(decision=GateDecision.DENY, reason="Forbidden character")
        code, output_str = self.adapter.format_response(result)
        self.assertEqual(code, 0)
        data = json.loads(output_str)
        self.assertEqual(data["decision"], "deny")
        self.assertEqual(data["reason"], "Forbidden character")

    def test_format_allow_notice_omits_system_message_and_additional_context(self):
        self.adapter.parse(json.dumps({
            "toolCall": {"name": "run_command", "args": {"CommandLine": "Get-Process | ? { $_ -match 'pytest' }"}},
        }), event_type=HookEventType.PRE_TOOL_USE)
        result = GateResult(decision=GateDecision.ALLOW, notice="[Along] Raw test advisory.")
        code, output_str = self.adapter.format_response(result)
        self.assertEqual(code, 0)
        data = json.loads(output_str)
        self.assertEqual(data["decision"], "allow")
        self.assertEqual(data["reason"], "[Along] Raw test advisory.")
        self.assertNotIn("systemMessage", data)
        self.assertNotIn("additionalContext", data)
        self.assertTrue(set(data.keys()).issubset({"decision", "reason", "permissionOverrides", "overwrite"}))

    def test_parse_antigravity2_path_content_replacement_and_multi_replace(self):
        ev_write = self.adapter.parse(json.dumps({
            "toolCall": {"name": "write_file", "args": {"Path": "src/a.py", "Content": "x = 1\n"}},
        }), event_type=HookEventType.POST_TOOL_USE)
        self.assertEqual(ev_write.tool_name, "write_file")
        self.assertEqual(ev_write.tool_args["TargetFile"], "src/a.py")
        self.assertEqual(ev_write.tool_args["CodeContent"], "x = 1\n")

        ev_edit = self.adapter.parse(json.dumps({
            "toolCall": {"name": "edit_file", "args": {"Path": "src/b.py", "Target": "a", "Replacement": "b"}},
        }), event_type=HookEventType.POST_TOOL_USE)
        self.assertEqual(ev_edit.tool_name, "edit_file")
        self.assertEqual(ev_edit.tool_args["TargetFile"], "src/b.py")
        self.assertEqual(ev_edit.tool_args["ReplacementContent"], "b")
        self.assertEqual(ev_edit.tool_args["OldString"], "a")

        ev_multi = self.adapter.parse(json.dumps({
            "toolCall": {
                "name": "multi_replace_file_content",
                "args": {
                    "TargetFile": "src/c.py",
                    "ReplacementChunks": [{"ReplacementContent": "c1"}, {"ReplacementContent": "c2"}],
                },
            },
        }), event_type=HookEventType.POST_TOOL_USE)
        self.assertEqual(ev_multi.tool_name, "replace_file_content")
        self.assertEqual(ev_multi.tool_args["TargetFile"], "src/c.py")
        self.assertEqual(ev_multi.tool_args["ReplacementContent"], "c1\nc2")

    def test_post_tool_use_antigravity_tools_record_attribution(self):
        from alongkit import session, textio
        from alongkit.hooks.predicates import record_tool_activity

        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, ".along", "ISSUES"), exist_ok=True)
            textio.write_text(
                os.path.join(tmp, ".along", "ISSUES", "feat--alpha.md"),
                "---\nprotocol: along\nslug: alpha\ntype: feat\nstatus: in-progress\n---\n\n# alpha\n",
                newline="\n",
            )
            key = session.session_key("antigravity", "conv-agy-attr")
            session.init_session(tmp, "alpha")
            session.bind_session(tmp, "alpha", key=key)

            for name, args in (
                ("write_file", {"Path": os.path.join(tmp, "src", "w.py"), "Content": "w = 1\n"}),
                ("edit_file", {"Path": os.path.join(tmp, "src", "e.py"), "Target": "a", "Replacement": "b"}),
                ("multi_replace_file_content", {
                    "TargetFile": os.path.join(tmp, "src", "m.py"),
                    "ReplacementChunks": [{"ReplacementContent": "m = 1\n"}],
                }),
            ):
                ev = self.adapter.parse(json.dumps({
                    "toolCall": {"name": name, "args": args},
                    "conversationId": "conv-agy-attr",
                    "workspacePaths": [tmp],
                }), event_type=HookEventType.POST_TOOL_USE)
                record_tool_activity(ev, tmp)

            attr = session.attributed_files(tmp, "alpha")
            self.assertEqual(sorted(attr.keys()), ["src/e.py", "src/m.py", "src/w.py"])

    def test_cli_invocation_advisory_notice_has_no_system_message(self):
        script_path = os.path.join(SCRIPTS_DIR, "along_hook.py")
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, ".along", "ISSUES"), exist_ok=True)
            os.makedirs(os.path.join(tmp, ".along", "scripts"), exist_ok=True)
            with open(os.path.join(tmp, ".along", "scripts", "test.py"), "w", encoding="utf-8") as fh:
                fh.write("# Status: verified\nprint('ok')\n")
            payload = json.dumps({
                "toolCall": {
                    "name": "run_command",
                    "args": {"CommandLine": "Get-Process | Where-Object { $_.CommandLine -match 'pytest' }"},
                },
                "workspacePaths": [tmp],
            })
            res = proc.run_capture(
                [sys.executable, script_path, "--runtime", "antigravity", "--event", "PreToolUse", "--repo-root", tmp],
                stdin_text=payload,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            data = json.loads(res.stdout)
            self.assertEqual(data["decision"], "allow")
            self.assertIn("test_before_stop", data.get("reason", ""))
            self.assertNotIn("systemMessage", data)
            self.assertNotIn("additionalContext", data)


class TestEngineGovernanceAndAudit(unittest.TestCase):
    def test_shadow_mode_permits_execution_and_logs(self):
        with tempfile.TemporaryDirectory() as tmp:
            along_dir = os.path.join(tmp, ".along")
            # An installation without an issue board: only the cli_safety gate speaks.
            os.makedirs(along_dir, exist_ok=True)
            with open(os.path.join(along_dir, "HISTORY.md"), "w", encoding="utf-8") as fh:
                fh.write("# History\n")

            config = HooksConfig(
                mode=HookMode.SHADOW,
                gates={"cli_safety": HookMode.SHADOW},
            )
            engine = HookEngine(config=config)

            event = HookEvent(
                event_type=HookEventType.PRE_TOOL_USE,
                tool_name="run_command",
                tool_args={"CommandLine": "cat <<EOF > foo.py\nx = 1\nEOF"},
                workspace_root=tmp,
            )

            result = engine.evaluate(event, repo_root=tmp)
            # In shadow mode, decision remains ALLOW
            self.assertEqual(result.decision, GateDecision.ALLOW)

            # Audit file must be created; a shadow record says `warn` [debt--gate-simplification]
            audit_file = os.path.join(along_dir, "diagnostics", "hooks_audit.jsonl")
            self.assertTrue(os.path.isfile(audit_file))
            with open(audit_file, "r", encoding="utf-8") as handle:
                lines = handle.readlines()
            self.assertEqual(len(lines), 1)
            record = json.loads(lines[0])
            self.assertEqual(record["gate"], "cli_safety")
            self.assertEqual(record["mode"], HookMode.SHADOW)
            self.assertEqual(record["decision"], "warn")
            self.assertIn("cat <<EOF", record["target"])

    def test_enforce_mode_blocks_execution(self):
        with tempfile.TemporaryDirectory() as tmp:
            along_dir = os.path.join(tmp, ".along")
            os.makedirs(os.path.join(along_dir, "ISSUES"), exist_ok=True)

            config = HooksConfig(
                mode=HookMode.ENFORCE,
                gates={"cli_safety": HookMode.ENFORCE},
            )
            engine = HookEngine(config=config)

            event = HookEvent(
                event_type=HookEventType.PRE_TOOL_USE,
                tool_name="run_command",
                tool_args={"CommandLine": "cat <<EOF > foo.py\nx = 1\nEOF"},
                workspace_root=tmp,
            )

            result = engine.evaluate(event, repo_root=tmp)
            self.assertEqual(result.decision, GateDecision.DENY)
            self.assertIn("Heredoc", result.reason or "")

            audit_file = os.path.join(along_dir, "diagnostics", "hooks_audit.jsonl")
            self.assertTrue(os.path.isfile(audit_file))

    def test_pip_install_checks_virtual_env(self):
        from alongkit.hooks.predicates import check_cli_safety
        with tempfile.TemporaryDirectory() as tmp:
            old_venv = os.environ.pop("VIRTUAL_ENV", None)
            try:
                event = HookEvent(
                    event_type=HookEventType.PRE_TOOL_USE,
                    tool_name="run_command",
                    tool_args={"CommandLine": "pip install requests"},
                    workspace_root=tmp,
                )
                err = check_cli_safety(event, tmp)
                self.assertIsNotNone(err)
                self.assertIn("pip install", err)

                os.environ["VIRTUAL_ENV"] = os.path.join(tmp, ".venv")
                err_venv = check_cli_safety(event, tmp)
                self.assertIsNone(err_venv)

                os.environ.pop("VIRTUAL_ENV", None)
                os.makedirs(os.path.join(tmp, ".venv"), exist_ok=True)
                err_dir = check_cli_safety(event, tmp)
                self.assertIsNone(err_dir)
            finally:
                if old_venv is not None:
                    os.environ["VIRTUAL_ENV"] = old_venv


class TestAlongHookCliE2E(unittest.TestCase):
    def test_cli_invocation_returns_valid_antigravity_json(self):
        script_path = os.path.join(SCRIPTS_DIR, "along_hook.py")
        input_payload = json.dumps({
            "toolCall": {
                "name": "write_to_file",
                "args": {
                    "TargetFile": ".along/ISSUES.md",
                    "CodeContent": "# hand-edited board\n",
                },
            },
        })

        with tempfile.TemporaryDirectory() as tmp:
            along_dir = os.path.join(tmp, ".along")
            os.makedirs(os.path.join(along_dir, "ISSUES"), exist_ok=True)
            res = proc.run_capture(
                [sys.executable, script_path, "--runtime", "antigravity", "--event", "PreToolUse", "--repo-root", tmp],
                stdin_text=input_payload,
            )
            self.assertEqual(res.returncode, 0)
            data = json.loads(res.stdout)
            self.assertEqual(data["decision"], "deny")
            self.assertIn("Projection Protection Violation", data["reason"])


class TestInstallAntigravityHooks(unittest.TestCase):
    def test_clean_install_creates_hooks_json(self):
        from alongkit.hooks.config import install_antigravity_hooks
        with tempfile.TemporaryDirectory() as tmp:
            status, msg = install_antigravity_hooks(tmp)
            self.assertEqual(status, "installed")
            target = os.path.join(tmp, ".agents", "hooks.json")
            self.assertTrue(os.path.isfile(target))
            with open(target, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.assertIn("along-runtime-gates", data)
            self.assertIn("PreToolUse", data["along-runtime-gates"])

            # Idempotency check
            status2, _ = install_antigravity_hooks(tmp)
            self.assertEqual(status2, "present")

    def test_existing_custom_hooks_are_preserved(self):
        from alongkit.hooks.config import install_antigravity_hooks
        with tempfile.TemporaryDirectory() as tmp:
            agents_dir = os.path.join(tmp, ".agents")
            os.makedirs(agents_dir, exist_ok=True)
            target = os.path.join(agents_dir, "hooks.json")
            with open(target, "w", encoding="utf-8") as f:
                json.dump({"user-lint": {"PostToolUse": []}}, f)

            status, _ = install_antigravity_hooks(tmp)
            self.assertEqual(status, "installed")
            with open(target, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.assertIn("user-lint", data)
            self.assertIn("along-runtime-gates", data)

    def test_dry_run_does_not_mutate_disk(self):
        from alongkit.hooks.config import install_antigravity_hooks
        with tempfile.TemporaryDirectory() as tmp:
            status, _ = install_antigravity_hooks(tmp, dry_run=True)
            self.assertEqual(status, "dry-run")
            target = os.path.join(tmp, ".agents", "hooks.json")
            self.assertFalse(os.path.exists(target))


if __name__ == "__main__":
    unittest.main()

