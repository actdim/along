#!/usr/bin/env python3
"""
tests/test_hooks_codex.py - Hermetic unit tests for OpenAI Codex hook adapter and installer.

Banned characters are constructed with chr() so this test file itself remains clean.
All tests execute in isolated throwaway directories without touching repo state.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
for _p in (SCRIPTS_DIR, TESTS_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from alongkit import bootstrap
bootstrap.ensure_deps()

import hermetic
from alongkit import proc, runtime, session, textio

from alongkit.hooks import (
    GateDecision,
    GateResult,
    HookEvent,
    HookEventType,
    audit_codex_hook_format,
    get_adapter,
    patchparse,
)
from alongkit.hooks.adapters.codex import CodexAdapter
from alongkit.hooks.config import (
    get_codex_hook_manifest,
    install_codex_hooks,
    is_along_hook_entry,
)

EM_DASH = chr(0x2014)
_EXEC_SCRIPT = os.path.join(SCRIPTS_DIR, "along_exec.py")
_HOOK_SCRIPT = os.path.join(SCRIPTS_DIR, "along_hook.py")


class TestCodexAdapter(unittest.TestCase):
    def setUp(self):
        self.adapter = get_adapter("codex")
        self.assertIsInstance(self.adapter, CodexAdapter)

    def test_adapter_resolution(self):
        self.assertIsInstance(get_adapter("codex"), CodexAdapter)
        self.assertIsInstance(get_adapter("openaicodex"), CodexAdapter)
        self.assertIsInstance(get_adapter("openai-codex"), CodexAdapter)

    def test_parse_write_file_and_create_file(self):
        # Case 1: write_file with file_path and content
        payload1 = json.dumps({
            "hook_event_name": "PreToolUse",
            "tool_name": "write_file",
            "tool_input": {
                "file_path": "src/main.py",
                "content": "def main(): pass\n",
            },
            "cwd": "/workspace/repo",
            "session_id": "session-123",
        })
        event1 = self.adapter.parse(payload1)
        self.assertEqual(event1.event_type, HookEventType.PRE_TOOL_USE)
        self.assertEqual(event1.tool_name, "write_to_file")
        self.assertEqual(event1.tool_args["TargetFile"], "src/main.py")
        self.assertEqual(event1.tool_args["CodeContent"], "def main(): pass\n")
        self.assertEqual(event1.workspace_root, "/workspace/repo")
        self.assertEqual(event1.conversation_id, "session-123")
        self.assertEqual(event1.runtime, "codex")

        # Case 2: create_file with path and text
        payload2 = json.dumps({
            "tool_name": "create_file",
            "parameters": {
                "path": "src/new.py",
                "text": "x = 42\n",
            },
        })
        event2 = self.adapter.parse(payload2)
        self.assertEqual(event2.tool_name, "write_to_file")
        self.assertEqual(event2.tool_args["TargetFile"], "src/new.py")
        self.assertEqual(event2.tool_args["CodeContent"], "x = 42\n")

    def test_parse_edit_file_and_patch(self):
        # Case 1: edit_file with old_string and new_string
        payload1 = json.dumps({
            "hook_event_name": "PreToolUse",
            "tool_name": "edit_file",
            "tool_input": {
                "file_path": "src/utils.py",
                "old_string": "x = 1",
                "new_string": "x = 2",
            },
        })
        event1 = self.adapter.parse(payload1)
        self.assertEqual(event1.event_type, HookEventType.PRE_TOOL_USE)
        self.assertEqual(event1.tool_name, "replace_file_content")
        self.assertEqual(event1.tool_args["TargetFile"], "src/utils.py")
        self.assertEqual(event1.tool_args["ReplacementContent"], "x = 2")
        self.assertEqual(event1.tool_args["content"], "x = 2")
        self.assertEqual(event1.tool_args["old_string"], "x = 1")

        # Case 2: patch with old_string and replacement
        payload2 = json.dumps({
            "tool_name": "patch",
            "arguments": {
                "path": "src/patch.py",
                "old_string": "foo",
                "replacement": "bar",
            },
        })
        event2 = self.adapter.parse(payload2)
        self.assertEqual(event2.tool_name, "replace_file_content")
        self.assertEqual(event2.tool_args["TargetFile"], "src/patch.py")
        self.assertEqual(event2.tool_args["ReplacementContent"], "bar")
        self.assertEqual(event2.tool_args["content"], "bar")
        self.assertEqual(event2.tool_args["old_string"], "foo")

        # Case 3: edit_file with new_content
        payload3 = json.dumps({
            "tool_name": "edit_file",
            "args": {
                "filePath": "src/config.py",
                "old_string": "old",
                "new_content": "updated",
            },
        })
        event3 = self.adapter.parse(payload3)
        self.assertEqual(event3.tool_name, "replace_file_content")
        self.assertEqual(event3.tool_args["TargetFile"], "src/config.py")
        self.assertEqual(event3.tool_args["ReplacementContent"], "updated")
        self.assertEqual(event3.tool_args["content"], "updated")
        self.assertEqual(event3.tool_args["old_string"], "old")

    def test_parse_shell_exec_bash(self):
        # Case 1: shell with command
        payload1 = json.dumps({
            "tool_name": "shell",
            "tool_input": {
                "command": "git status",
            },
        })
        event1 = self.adapter.parse(payload1)
        self.assertEqual(event1.tool_name, "run_command")
        self.assertEqual(event1.tool_args["CommandLine"], "git status")

        # Case 2: exec with cmd
        payload2 = json.dumps({
            "tool_name": "exec",
            "parameters": {
                "cmd": "pytest -q",
            },
        })
        event2 = self.adapter.parse(payload2)
        self.assertEqual(event2.tool_name, "run_command")
        self.assertEqual(event2.tool_args["CommandLine"], "pytest -q")

        # Case 3: bash with command
        payload3 = json.dumps({
            "tool_name": "bash",
            "arguments": {
                "command": "echo test",
            },
        })
        event3 = self.adapter.parse(payload3)
        self.assertEqual(event3.tool_name, "run_command")
        self.assertEqual(event3.tool_args["CommandLine"], "echo test")

    def test_parse_stop_event(self):
        payload = json.dumps({
            "hook_event_name": "Stop",
            "cwd": "/workspace/repo",
            "session_id": "session-stop",
        })
        event = self.adapter.parse(payload)
        self.assertEqual(event.event_type, HookEventType.STOP)
        self.assertEqual(event.workspace_root, "/workspace/repo")
        self.assertEqual(event.conversation_id, "session-stop")

    def test_parse_stringified_json_arguments(self):
        # Case 1: stringified JSON in arguments
        payload1 = json.dumps({
            "tool_name": "write_file",
            "arguments": json.dumps({
                "file_path": "str_args.py",
                "content": "val = 1\n",
            }),
        })
        event1 = self.adapter.parse(payload1)
        self.assertEqual(event1.tool_name, "write_to_file")
        self.assertEqual(event1.tool_args["TargetFile"], "str_args.py")
        self.assertEqual(event1.tool_args["CodeContent"], "val = 1\n")

        # Case 2: stringified JSON in tool_input inside tool_call
        payload2 = json.dumps({
            "tool_call": {
                "name": "edit_file",
                "tool_input": json.dumps({
                    "file_path": "edit_str.py",
                    "old_string": "x",
                    "new_string": "y",
                }),
            }
        })
        event2 = self.adapter.parse(payload2)
        self.assertEqual(event2.tool_name, "replace_file_content")
        self.assertEqual(event2.tool_args["TargetFile"], "edit_str.py")
        self.assertEqual(event2.tool_args["ReplacementContent"], "y")
        self.assertEqual(event2.tool_args["old_string"], "x")

    def test_parse_path_and_multiedit_edits(self):
        payload = json.dumps({
            "hook_event_name": "PostToolUse",
            "tool_name": "MultiEdit",
            "tool_input": {
                "Path": "src/multi.py",
                "edits": [{"old_string": "a", "new_string": "b"}, {"old_string": "c", "new_string": "d"}],
            },
        })
        ev = self.adapter.parse(payload)
        self.assertEqual(ev.tool_args["TargetFile"], "src/multi.py")
        self.assertEqual(ev.tool_args["ReplacementContent"], "b\nd")

    def test_parse_empty_and_malformed_json_payloads(self):
        # Empty string
        event1 = self.adapter.parse("")
        self.assertEqual(event1.event_type, HookEventType.PRE_TOOL_USE)
        self.assertEqual(event1.tool_name, "")
        self.assertEqual(event1.tool_args, {})

        # Whitespace only
        event2 = self.adapter.parse("   \n\t ")
        self.assertEqual(event2.tool_name, "")

        # Malformed JSON
        event3 = self.adapter.parse("{not valid json: true,")
        self.assertEqual(event3.tool_name, "")
        self.assertEqual(event3.tool_args, {})

        # Non-dict JSON (e.g. list, integer, string)
        event4 = self.adapter.parse("[1, 2, 3]")
        self.assertEqual(event4.tool_name, "")
        self.assertEqual(event4.tool_args, {})

        # Stringified arguments that are malformed JSON
        payload5 = json.dumps({
            "tool_name": "write_file",
            "arguments": "not-valid-json",
        })
        event5 = self.adapter.parse(payload5)
        self.assertEqual(event5.tool_name, "write_to_file")
        self.assertEqual(event5.tool_args, {})

    def test_format_response_allow(self):
        result = GateResult(decision=GateDecision.ALLOW)
        code, output_str = self.adapter.format_response(result)
        self.assertEqual(code, 0)
        self.assertEqual(output_str, "")

    def test_format_response_deny(self):
        result = GateResult(decision=GateDecision.DENY, reason="Typography violation detected.")
        code, output_str = self.adapter.format_response(result)
        self.assertEqual(code, 0)
        data = json.loads(output_str)
        self.assertEqual(data["hookSpecificOutput"]["hookEventName"], "PreToolUse")
        self.assertEqual(data["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertEqual(data["hookSpecificOutput"]["permissionDecisionReason"], "Typography violation detected.")

        # Default fallback reason when reason is empty
        result_no_reason = GateResult(decision=GateDecision.DENY, reason="")
        code2, output_str2 = self.adapter.format_response(result_no_reason)
        self.assertEqual(code2, 0)
        data2 = json.loads(output_str2)
        self.assertEqual(data2["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertTrue(len(data2["hookSpecificOutput"]["permissionDecisionReason"]) > 0)

        # Stop event uses top-level decision: "block" once, then systemMessage on stop_hook_active
        stop_adapter = CodexAdapter()
        stop_adapter.parse(json.dumps({"hook_event_name": "Stop", "cwd": "/repo", "stop_hook_active": False}))
        stop_code, stop_out = stop_adapter.format_response(GateResult(decision=GateDecision.DENY, reason="Run tests."))
        self.assertEqual(stop_code, 0)
        self.assertEqual(json.loads(stop_out), {"decision": "block", "reason": "Run tests."})

        stop_retry = CodexAdapter()
        stop_retry.parse(json.dumps({"hook_event_name": "Stop", "cwd": "/repo", "stop_hook_active": True}))
        retry_code, retry_out = stop_retry.format_response(GateResult(decision=GateDecision.DENY, reason="Run tests."))
        self.assertEqual(retry_code, 0)
        retry_data = json.loads(retry_out)
        self.assertNotIn("decision", retry_data)
        self.assertIn("Run tests.", retry_data["systemMessage"])

        # Notice on PreToolUse emits systemMessage + additionalContext
        notice_adapter = CodexAdapter()
        notice_adapter.parse(json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": "/repo"}))
        n_code, n_out = notice_adapter.format_response(GateResult(decision=GateDecision.ALLOW, notice="Bound ok"))
        self.assertEqual(n_code, 0)
        n_data = json.loads(n_out)
        self.assertEqual(n_data["systemMessage"], "Bound ok")
        self.assertEqual(n_data["hookSpecificOutput"]["hookEventName"], "PreToolUse")
        self.assertEqual(n_data["hookSpecificOutput"]["additionalContext"], "Bound ok")


class TestCodexEndToEnd(unittest.TestCase):
    def test_cli_invocation_clean_payload_exits_zero(self):
        script_path = os.path.join(SCRIPTS_DIR, "along_hook.py")
        input_payload = json.dumps({
            "hook_event_name": "PreToolUse",
            "tool_name": "write_file",
            "tool_input": {
                "file_path": "src/clean.py",
                "content": "val = 'clean ascii'\n",
            },
        })

        with tempfile.TemporaryDirectory() as tmp:
            along_dir = os.path.join(tmp, ".along")
            # An installation without an issue board: issue anchoring has nothing to check.
            os.makedirs(along_dir, exist_ok=True)
            with open(os.path.join(along_dir, "HISTORY.md"), "w", encoding="utf-8") as fh:
                fh.write("# History\n")
            session.approve_plan(tmp)
            res = proc.run_capture(
                [sys.executable, script_path, "--runtime", "codex", "--event", "PreToolUse", "--repo-root", tmp],
                stdin_text=input_payload,
            )

            self.assertEqual(res.returncode, 0)
            self.assertEqual(res.stdout.strip(), "")
            clean_stderr = "\n".join(
                line for line in res.stderr.splitlines()
                if not line.startswith("-> [Along] resolving dependencies")
            ).strip()
            self.assertEqual(clean_stderr, "")

    def test_cli_invocation_typography_is_not_a_runtime_check(self):
        # [debt--gate-simplification]: typography runs at commit (`along lint`), not per write.
        script_path = os.path.join(SCRIPTS_DIR, "along_hook.py")
        for tool, tool_input in (
                ("write_file", {"file_path": "src/bad.py", "content": f"val = 'hello {EM_DASH} world'\n"}),
                ("edit_file", {"file_path": "src/bad_edit.py", "old_string": "val = 'old'\n",
                               "new_string": f"val = 'bad {EM_DASH} replace'\n"})):
            payload = json.dumps({"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input})
            with self.subTest(tool=tool), tempfile.TemporaryDirectory() as tmp:
                os.makedirs(os.path.join(tmp, ".along", "ISSUES"), exist_ok=True)
                res = proc.run_capture(
                    [sys.executable, script_path, "--runtime", "codex", "--event", "PreToolUse", "--repo-root", tmp],
                    stdin_text=payload,
                )
                self.assertNotIn("Typography", res.stderr)

    def test_cli_invocation_shell_apply_patch_entity_delete_blocks_via_json(self):
        # The apply_patch envelope is an exact tool format, parsed as the file tool it is
        # (ADR-2026-12-23--gates-never-read-command-text, point 2): a `*** Delete File:` of an
        # issue record reaches entity_deletion_protection as patch_file. Any other shell
        # command text is never read.
        script_path = os.path.join(SCRIPTS_DIR, "along_hook.py")
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, ".along", "ISSUES"), exist_ok=True)
            with open(os.path.join(tmp, ".along", "ISSUES", "feat--x.md"), "w", encoding="utf-8") as fh:
                fh.write("---\nslug: x\n---\n")
            patch = "apply_patch <<'PATCH'\n*** Begin Patch\n*** Delete File: .along/ISSUES/feat--x.md\n*** End Patch\nPATCH"
            for command, held in ((patch, True), ("rm -rf .along/ISSUES/feat--x.md", False)):
                with self.subTest(command=command):
                    input_payload = json.dumps({
                        "hook_event_name": "PreToolUse", "tool_name": "shell", "cwd": tmp,
                        "tool_input": {"command": command},
                    })
                    res = proc.run_capture(
                        [sys.executable, script_path, "--runtime", "codex", "--event", "PreToolUse",
                         "--repo-root", tmp],
                        stdin_text=input_payload,
                    )
                    text = (res.stdout or "") + (res.stderr or "")
                    if held:
                        self.assertIn("entity-deletion-protection", text)
                    else:
                        self.assertNotIn("entity-deletion-protection", text)


class TestInstallCodexHooks(unittest.TestCase):
    def test_clean_install_creates_hooks_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            status, msg = install_codex_hooks(tmp)
            self.assertEqual(status, "installed")
            target = os.path.join(tmp, ".codex", "hooks.json")
            self.assertTrue(os.path.isfile(target))
            with open(target, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.assertIn("hooks", data)
            self.assertIn("PreToolUse", data["hooks"])
            self.assertIn("PostToolUse", data["hooks"])
            self.assertIn("Stop", data["hooks"])

            # Idempotency check
            status2, _ = install_codex_hooks(tmp)
            self.assertEqual(status2, "present")

    def test_existing_third_party_hooks_and_keys_are_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            codex_dir = os.path.join(tmp, ".codex")
            os.makedirs(codex_dir, exist_ok=True)
            target = os.path.join(codex_dir, "hooks.json")
            initial_data = {
                "custom_engine": "gpt-4",
                "custom_settings": {"timeout": 30},
                "hooks": {
                    "PreToolUse": [
                        {"matcher": "custom_tool", "command": "echo custom"}
                    ]
                },
            }
            with open(target, "w", encoding="utf-8") as f:
                json.dump(initial_data, f, indent=2)

            status, _ = install_codex_hooks(tmp)
            self.assertEqual(status, "installed")
            with open(target, "r", encoding="utf-8") as f:
                updated_data = json.load(f)

            self.assertEqual(updated_data["custom_engine"], "gpt-4")
            self.assertEqual(updated_data["custom_settings"]["timeout"], 30)
            # Third-party custom hook must still exist
            pre_hooks = updated_data["hooks"]["PreToolUse"]
            self.assertTrue(any(h.get("command") == "echo custom" for h in pre_hooks))
            self.assertTrue(
                any(
                    "along_hook.py" in hook.get("command", "")
                    for h in pre_hooks
                    for hook in (h.get("hooks") or [])
                    if isinstance(hook, dict)
                )
            )

    def test_dry_run_does_not_mutate_disk(self):
        with tempfile.TemporaryDirectory() as tmp:
            status, _ = install_codex_hooks(tmp, dry_run=True)
            self.assertEqual(status, "dry-run")
            target = os.path.join(tmp, ".codex", "hooks.json")
            self.assertFalse(os.path.exists(target))

    def test_cli_install_subcommand_with_runtime_codex(self):
        script_path = os.path.join(SCRIPTS_DIR, "along_hook.py")
        with tempfile.TemporaryDirectory() as tmp:
            res = proc.run_capture(
                [sys.executable, script_path, "install", "--runtime", "codex", "--repo-root", tmp],
            )
            self.assertEqual(res.returncode, 0)
            self.assertIn("updated", res.stdout)
            target = os.path.join(tmp, ".codex", "hooks.json")
            self.assertTrue(os.path.isfile(target))

    def test_manifest_uses_nested_schema_and_forwards_repo_root(self):
        manifest = get_codex_hook_manifest(is_global=False, repo_root=REPO_ROOT)
        hooks = manifest["hooks"]
        for event in ("PreToolUse", "PostToolUse", "Stop", "UserPromptSubmit"):
            self.assertIn(event, hooks)
            entry = hooks[event][0]
            self.assertNotIn("command", entry)
            self.assertIsInstance(entry["hooks"], list)
            inner = entry["hooks"][0]
            self.assertEqual(inner["type"], "command")
            self.assertEqual(inner["timeout"], 30)
            self.assertIn("--runtime codex", inner["command"])
            self.assertIn(f"--event {event}", inner["command"])
            self.assertIn("along_hook.py", inner["command"])
            self.assertNotIn(" scripts/along_hook.py", inner["command"],
                             "a hook command names an engine by absolute path, never the tree's")

        self.assertNotIn("matcher", hooks["Stop"][0])
        self.assertNotIn("matcher", hooks["UserPromptSubmit"][0])
        pre_matcher = hooks["PreToolUse"][0]["matcher"]
        post_matcher = hooks["PostToolUse"][0]["matcher"]
        self.assertIsNotNone(re.fullmatch(pre_matcher, "apply_patch"))
        self.assertIsNotNone(re.fullmatch(pre_matcher, "functions.apply_patch"))
        self.assertIsNotNone(re.fullmatch(pre_matcher, "mcp__github__search"))
        self.assertIsNotNone(re.fullmatch(post_matcher, "functions.apply_patch"))
        self.assertIsNotNone(re.fullmatch(post_matcher, "mcp__demo__tool"))

    def test_migrates_mixed_flat_claude_runtime_duplicates_and_root_events(self):
        with tempfile.TemporaryDirectory() as tmp:
            codex_dir = os.path.join(tmp, ".codex")
            os.makedirs(codex_dir, exist_ok=True)
            target = os.path.join(codex_dir, "hooks.json")
            mixed = {
                "PreToolUse": [
                    {"matcher": "apply_patch", "command": "python ~/.along/bin/along_hook.py --runtime codex --event PreToolUse"},
                    {"matcher": "custom", "hooks": [{"type": "command", "command": "echo user-pre"}]},
                ],
                "hooks": {
                    "PreToolUse": [
                        {"matcher": "Bash", "command": "python ~/.along/bin/along_hook.py --runtime codex --event PreToolUse"},
                    ],
                    "PostToolUse": [
                        {"matcher": "Bash", "command": "python ~/.along/bin/along_hook.py --runtime codex --event PostToolUse"},
                    ],
                    "Stop": [
                        {"command": "python ~/.along/bin/along_hook.py --runtime codex --event Stop"},
                    ],
                    "UserPromptSubmit": [
                        {
                            "hooks": [
                                {"type": "command", "command": "python ~/.along/bin/along_hook.py --runtime claude --event UserPromptSubmit", "timeout": 30},
                                {"type": "command", "command": "echo user-prompt", "timeout": 5},
                            ]
                        }
                    ],
                    "StrayEvent": [
                        {"hooks": [{"type": "command", "command": "python ~/.along/bin/along_hook.py --runtime claude --event StrayEvent"}]},
                        {"hooks": [{"type": "command", "command": "echo keep-stray"}]},
                    ],
                },
            }
            textio.write_text(target, json.dumps(mixed, indent=2))

            status, _ = install_codex_hooks(tmp)
            self.assertEqual(status, "installed")
            migrated = json.loads(textio.read_text(target))
            hooks = migrated["hooks"]

            for key in ("PreToolUse", "PostToolUse", "Stop", "UserPromptSubmit"):
                self.assertNotIn(key, migrated)
                self.assertIn(key, hooks)

            pre = hooks["PreToolUse"]
            along_pre = [item for item in pre if is_along_hook_entry(item)]
            self.assertEqual(len(along_pre), 1)
            self.assertNotIn("command", along_pre[0])
            self.assertIn("--runtime codex", along_pre[0]["hooks"][0]["command"])
            self.assertTrue(any(
                h.get("command") == "echo user-pre"
                for item in pre for h in (item.get("hooks") or []) if isinstance(h, dict)
            ))

            ups = hooks["UserPromptSubmit"]
            along_ups = [item for item in ups if is_along_hook_entry(item)]
            self.assertEqual(len(along_ups), 1)
            self.assertIn("--runtime codex", along_ups[0]["hooks"][0]["command"])
            self.assertNotIn("--runtime claude", json.dumps(migrated))
            self.assertTrue(any(
                h.get("command") == "echo user-prompt"
                for item in ups for h in (item.get("hooks") or []) if isinstance(h, dict)
            ))

            self.assertEqual(hooks["StrayEvent"], [{"hooks": [{"type": "command", "command": "echo keep-stray"}]}])
            self.assertTrue(audit_codex_hook_format(migrated)["valid"])
            self.assertEqual(install_codex_hooks(tmp)[0], "present")


class TestCodexDoctorAndFormatAudit(unittest.TestCase):
    def setUp(self):
        self.base = os.path.realpath(tempfile.mkdtemp(prefix="along-codex-doc-"))
        self.home = os.path.join(self.base, "home")
        self.along_home = os.path.join(self.base, "along_home")
        os.makedirs(self.home, exist_ok=True)
        os.makedirs(os.path.join(self.along_home, "bin"), exist_ok=True)
        shutil.copy2(_HOOK_SCRIPT, os.path.join(self.along_home, "bin", "along_hook.py"))
        self.repo = hermetic.make_repo_fixture(prefix="along-codex-doc-repo-")
        self.env = hermetic.isolated_home_env()
        self.env["HOME"] = self.home
        self.env["USERPROFILE"] = self.home
        self.env["ALONG_HOME"] = self.along_home
        # `along doctor` calls the registered hook, so the fixture needs an engine that works.
        shutil.copytree(os.path.join(SCRIPTS_DIR, "alongkit"), os.path.join(self.along_home, "bin", "alongkit"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        self.env[bootstrap.VENV_ENV] = hermetic.cached_runtime(self)

    def tearDown(self):
        shutil.rmtree(self.base, ignore_errors=True)
        shutil.rmtree(self.repo, ignore_errors=True)

    def test_doctor_fails_on_flat_and_wrong_runtime_codex_entries(self):
        codex_dir = os.path.join(self.home, ".codex")
        os.makedirs(codex_dir, exist_ok=True)
        hooks_path = os.path.join(codex_dir, "hooks.json")
        broken = {
            "hooks": {
                "PreToolUse": [
                    {"matcher": "apply_patch", "command": f"python {self.along_home}/bin/along_hook.py --runtime codex --event PreToolUse"}
                ],
                "PostToolUse": [
                    {"matcher": "apply_patch", "command": f"python {self.along_home}/bin/along_hook.py --runtime codex --event PostToolUse"}
                ],
                "UserPromptSubmit": [
                    {"hooks": [{"type": "command", "command": f"python {self.along_home}/bin/along_hook.py --runtime claude --event UserPromptSubmit", "timeout": 30}]}
                ],
            }
        }
        textio.write_text(hooks_path, json.dumps(broken, indent=2))

        with mock.patch.dict(os.environ, self.env):
            level, why = runtime.enforcement_level("codex", self.repo)
            self.assertEqual(level, runtime.ADVISORY)
            self.assertIn("flat schema", why)

        env = dict(self.env)
        env["ALONG_AGENT"] = "codex"
        res = proc.run_capture([sys.executable, _EXEC_SCRIPT, "doctor"], cwd=self.repo, env=env)
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("[FAIL]", res.stdout)
        self.assertIn("flat schema ignored by Codex", res.stdout)
        self.assertIn("non-codex runtime (UserPromptSubmit=--runtime claude)", res.stdout)
        self.assertIn("missing required Codex hook event(s)", res.stdout)

        # Installing nested Codex hooks makes runtime mechanical and doctor clean
        with mock.patch.dict(os.environ, self.env):
            status, _ = install_codex_hooks(is_global=True, target_home=codex_dir)
            self.assertEqual(status, "installed")
            level2, _ = runtime.enforcement_level("codex", self.repo)
            self.assertEqual(level2, runtime.MECHANICAL)

        res2 = proc.run_capture([sys.executable, _EXEC_SCRIPT, "doctor"], cwd=self.repo, env=env)
        self.assertEqual(res2.returncode, 0, f"{res2.stdout}\n{res2.stderr}")
        self.assertIn("Gate enforcement: mechanical", res2.stdout)

    def test_doctor_warns_on_untrusted_local_codex_hooks(self):
        install_codex_hooks(repo_root=self.repo, is_global=False)
        env = dict(self.env)
        env["ALONG_AGENT"] = "codex"
        res = proc.run_capture([sys.executable, _EXEC_SCRIPT, "doctor"], cwd=self.repo, env=env)
        self.assertEqual(res.returncode, 0, res.stdout)
        self.assertIn("[WARN] Local .codex/hooks.json", res.stdout)
        self.assertIn("untrusted in ~/.codex/config.toml", res.stdout)


class TestPatchParseAndApplyPatchAdapter(unittest.TestCase):
    def test_patchparse_v4a_multifile_move_and_delete(self):
        patch_text = "\n".join([
            "*** Begin Patch",
            "*** Update File: README.md",
            "@@",
            " line1",
            "-old line",
            "+added readme line",
            "*** Add File: src/created.py",
            "+def f():",
            "+    return 1",
            "*** Update File: src/old.py",
            "*** Move to: src/new.py",
            "@@",
            "+# moved",
            "*** Delete File: .along/ISSUES/feat--x.md",
            "*** End of File",
            "*** End Patch",
        ])
        ops = patchparse.parse_patch_operations(patch_text)
        self.assertEqual([op.op for op in ops], ["update", "add", "move", "delete"])
        self.assertEqual(ops[0].path, "README.md")
        self.assertEqual(ops[0].added_text, "added readme line")
        self.assertEqual(ops[1].path, "src/created.py")
        self.assertIn("return 1", ops[1].added_text)
        self.assertEqual(ops[2].path, "src/old.py")
        self.assertEqual(ops[2].move_to, "src/new.py")
        self.assertEqual(ops[3].path, ".along/ISSUES/feat--x.md")

    def test_patchparse_unified_diff_and_shell_heredoc(self):
        diff = "\n".join([
            "diff --git a/src/a.py b/src/a.py",
            "--- a/src/a.py",
            "+++ b/src/a.py",
            "@@ -1 +1,2 @@",
            "+x = 2",
            "--- a/old_dead.py",
            "+++ /dev/null",
            "@@ -1 +0,0 @@",
            "-dead",
        ])
        diff_ops = patchparse.parse_patch_operations(diff)
        self.assertEqual([(op.op, op.path) for op in diff_ops], [("update", "src/a.py"), ("delete", "old_dead.py")])
        self.assertEqual(diff_ops[0].added_text, "x = 2")

        shell_cmd = "\n".join([
            "cd sub && apply_patch <<'PATCH'",
            "*** Begin Patch",
            "*** Update File: .along/ISSUES.md",
            "@@",
            "+probe",
            "*** End Patch",
            "PATCH",
        ])
        shell_ops = patchparse.parse_shell_apply_patch(shell_cmd)
        self.assertEqual(len(shell_ops), 1)
        self.assertEqual(shell_ops[0].path, ".along/ISSUES.md")
        self.assertEqual(shell_ops[0].added_text, "probe")
        self.assertEqual(patchparse.parse_shell_apply_patch("echo apply_patch"), [])

    def test_adapter_parses_user_prompt_submit_and_apply_patch_variants(self):
        adapter = CodexAdapter()
        ev_ups = adapter.parse(json.dumps({
            "hook_event_name": "UserPromptSubmit",
            "session_id": "s-ups",
            "cwd": "/repo",
            "prompt": "hi",
        }))
        self.assertEqual(ev_ups.event_type, HookEventType.USER_PROMPT_SUBMIT)
        self.assertEqual(ev_ups.conversation_id, "s-ups")

        patch = "*** Begin Patch\n*** Update File: .along/ISSUES.md\n@@\n-old\n+probe\n*** End Patch"
        for tool_name, tool_input in (
            ("apply_patch", patch),
            ("apply_patch", {"input": patch}),
            ("functions.apply_patch", {"patch": patch}),
        ):
            ev = adapter.parse(json.dumps({
                "hook_event_name": "PreToolUse",
                "tool_name": tool_name,
                "tool_input": tool_input,
                "cwd": "/repo",
            }))
            self.assertEqual(ev.tool_name, "replace_file_content")
            self.assertEqual(ev.tool_args["TargetFile"], ".along/ISSUES.md")
            self.assertEqual(ev.tool_args["TargetFiles"], [".along/ISSUES.md"])
            self.assertEqual(ev.tool_args["ReplacementContent"], "probe")


class TestCodexApplyPatchEnforcementE2E(unittest.TestCase):
    def setUp(self):
        self.base = os.path.realpath(tempfile.mkdtemp(prefix="along-codex-e2e-"))
        self.home = os.path.join(self.base, "home")
        self.repo = os.path.join(self.base, "repo")
        os.makedirs(self.home, exist_ok=True)
        os.makedirs(os.path.join(self.repo, ".along", "ISSUES"), exist_ok=True)
        os.makedirs(os.path.join(self.repo, "src"), exist_ok=True)
        proc.git(["init", "-q"], cwd=self.repo, check=True)
        proc.git(["config", "user.name", "along-test"], cwd=self.repo, check=True)
        proc.git(["config", "user.email", "test@example.invalid"], cwd=self.repo, check=True)

        self.slug = "codex-probe"
        issue_file = os.path.join(self.repo, ".along", "ISSUES", f"task--{self.slug}.md")
        textio.write_text(
            issue_file,
            "---\nprotocol: along\nslug: codex-probe\ntype: task\nstatus: in-progress\nplan_status: approved\n---\n\n# Probe\n",
        )
        plan_file = os.path.join(self.repo, ".along", "ISSUES", f"task--{self.slug}", "plan.md")
        os.makedirs(os.path.dirname(plan_file), exist_ok=True)
        textio.write_text(plan_file, "# Plan\n\nExecution Mode: Direct\n\n## Steps\n- Step 1\n")
        textio.write_text(os.path.join(self.repo, ".along", "ISSUES.md"), "# Active Issues\n")
        textio.write_text(os.path.join(self.repo, "README.md"), "# Repo\n")
        textio.write_text(os.path.join(self.repo, "src", "app.py"), "x = 1\n")
        proc.git(["add", "-A"], cwd=self.repo, check=True)
        proc.git(["commit", "-q", "-m", f"chore: init (refs #{self.slug})"], cwd=self.repo, check=True)

        self.session_id = "019d0000-0000-7000-8000-000000000001"
        self.tmp_dir = os.path.join(self.base, "tmp")
        os.makedirs(self.tmp_dir, exist_ok=True)
        self.env = hermetic.isolated_home_env()
        self.env["HOME"] = self.home
        self.env["USERPROFILE"] = self.home
        self.env["TMP"] = self.tmp_dir
        self.env["TEMP"] = self.tmp_dir
        self.env["TMPDIR"] = self.tmp_dir
        session.init_session(self.repo, self.slug)
        session.approve_plan(self.repo, self.slug)
        session.bind_session(self.repo, self.slug, key=f"codex--{self.session_id}", approved=True)

    def tearDown(self):
        shutil.rmtree(self.base, ignore_errors=True)

    def _run_hook(self, event_name: str, payload: dict):
        return proc.run_capture(
            [sys.executable, _HOOK_SCRIPT, "--runtime", "codex", "--event", event_name, "--repo-root", self.repo],
            stdin_text=json.dumps(payload),
            env=self.env,
            cwd=self.repo,
        )

    def _ledger_events(self):
        ledger = os.path.join(self.repo, ".along", ".session", self.slug, "events.jsonl")
        if not os.path.isfile(ledger):
            return []
        return [json.loads(line) for line in textio.read_text(ledger).splitlines() if line.strip()]

    def test_apply_patch_projection_protection_all_payload_shapes(self):
        single_patch = "*** Begin Patch\n*** Update File: .along/ISSUES.md\n@@\n # Active Issues\n+probe\n*** End Patch"
        multi_patch = "\n".join([
            "*** Begin Patch",
            "*** Update File: README.md",
            "@@",
            " # Repo",
            "+ok",
            "*** Update File: .along/ISSUES.md",
            "@@",
            " # Active Issues",
            "+probe",
            "*** End Patch",
        ])
        cases = (
            ("raw_str", "apply_patch", single_patch),
            ("dict_input", "apply_patch", {"input": single_patch}),
            ("dict_patch", "apply_patch", {"patch": multi_patch}),
            ("functions_prefix", "functions.apply_patch", {"patch": multi_patch}),
            ("bash_heredoc", "Bash", {"command": f"apply_patch <<'EOF'\n{single_patch}\nEOF"}),
        )
        for label, tool_name, tool_input in cases:
            with self.subTest(case=label):
                res = self._run_hook("PreToolUse", {
                    "hook_event_name": "PreToolUse",
                    "session_id": self.session_id,
                    "cwd": self.repo,
                    "tool_name": tool_name,
                    "tool_input": tool_input,
                })
                self.assertEqual(res.returncode, 0, res.stderr)
                out = json.loads(res.stdout)
                self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
                self.assertIn("Projection Protection Violation", out["hookSpecificOutput"]["permissionDecisionReason"])
        events = self._ledger_events()
        self.assertTrue(any(
            e.get("kind") == "deny"
            and e.get("gate") == "projection_protection"
            and e.get("session") == f"codex--{self.session_id}"
            for e in events
        ), events)

    def test_apply_patch_entity_deletion_and_workspace_containment_denied(self):
        del_patch = "*** Begin Patch\n*** Delete File: .along/ISSUES/task--codex-probe.md\n*** End Patch"
        res_del = self._run_hook("PreToolUse", {
            "hook_event_name": "PreToolUse",
            "session_id": self.session_id,
            "cwd": self.repo,
            "tool_name": "apply_patch",
            "tool_input": del_patch,
        })
        self.assertEqual(res_del.returncode, 0, res_del.stderr)
        out_del = json.loads(res_del.stdout)
        self.assertEqual(out_del["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("entity-deletion-protection", out_del["hookSpecificOutput"]["permissionDecisionReason"])

        escape_patch = "*** Begin Patch\n*** Add File: ../outside.txt\n+escape\n*** End Patch"
        res_esc = self._run_hook("PreToolUse", {
            "hook_event_name": "PreToolUse",
            "session_id": self.session_id,
            "cwd": self.repo,
            "tool_name": "apply_patch",
            "tool_input": {"input": escape_patch},
        })
        self.assertEqual(res_esc.returncode, 0, res_esc.stderr)
        out_esc = json.loads(res_esc.stdout)
        self.assertEqual(out_esc["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("workspace-containment", out_esc["hookSpecificOutput"]["permissionDecisionReason"])

    def test_allowed_apply_patch_records_post_tool_use_edit_events(self):
        res_ups = self._run_hook("UserPromptSubmit", {
            "hook_event_name": "UserPromptSubmit",
            "session_id": self.session_id,
            "cwd": self.repo,
            "prompt": "Create probe.txt",
        })
        self.assertEqual(res_ups.returncode, 0, res_ups.stderr)

        allowed_patch = "\n".join([
            "*** Begin Patch",
            "*** Add File: probe.txt",
            "+along acp probe",
            "*** Update File: README.md",
            "@@",
            " # Repo",
            "+updated",
            "*** End Patch",
        ])
        res_pre = self._run_hook("PreToolUse", {
            "hook_event_name": "PreToolUse",
            "session_id": self.session_id,
            "cwd": self.repo,
            "tool_name": "apply_patch",
            "tool_input": allowed_patch,
        })
        self.assertEqual(res_pre.returncode, 0, res_pre.stderr)

        res_post = self._run_hook("PostToolUse", {
            "hook_event_name": "PostToolUse",
            "session_id": self.session_id,
            "cwd": self.repo,
            "tool_name": "apply_patch",
            "tool_input": allowed_patch,
        })
        self.assertEqual(res_post.returncode, 0, res_post.stderr)

        events = self._ledger_events()
        edited = {(e.get("session"), e.get("kind"), e.get("path")) for e in events}
        self.assertIn((f"codex--{self.session_id}", "edit", "probe.txt"), edited)
        self.assertIn((f"codex--{self.session_id}", "edit", "README.md"), edited)


if __name__ == "__main__":
    unittest.main()
