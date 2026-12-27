#!/usr/bin/env python3
"""
tests/test_hook_bare_interpreter.py - Runtime hooks started by a Python without `ruamel.yaml`.

Regression suite for [bug--hooks-fail-open-in-subfolders]. A runtime starts the hook with the
system Python, which usually lacks the package, while this suite runs under one that has it, so
every hook call here goes through a fresh bare interpreter. The other two conditions of the
defect are a host `config.yaml` and a session `cwd` below the repository root.

- REQ-1: the decision does not depend on where in the repository the session's `cwd` is;
- REQ-2: a call outside any Along context is allowed and prints nothing;
- REQ-3: `along doctor` fails when a registered hook lets a test call from a subfolder through.

The fast answer about `context_roots` that makes this cheap is checked against the full parser.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
for _p in (SCRIPTS_DIR, TESTS_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hermetic
from alongkit import bootstrap
bootstrap.ensure_deps()

from alongkit import hostconfig, proc, repo, runtime, textio
from alongkit.hooks import HookEvent, HookEventType
from alongkit.hooks.predicates import record_tool_activity

HOOK = os.path.join(SCRIPTS_DIR, "along_hook.py")
EXAMPLE_CONFIG = os.path.join(REPO_ROOT, "config", "along-host-config.example.yaml")
SESSION_ID = "sess-bare"

#: Holds the end of a turn for a session without an issue too, as this repository does.
STRICT_GATES = (
    "version: 1\n"
    "gates:\n"
    "  - id: test_before_stop\n"
    "    enforce_unbound: true\n"
)


class _BareHookCase(hermetic.HermeticTestCase):
    """A home with the default host config, an Along repository, and a bare interpreter."""

    search_path = ""

    def setUp(self):
        self.python = hermetic.bare_interpreter(self)
        self.runtime_venv = hermetic.cached_runtime(self)
        # A home of this test alone: `isolated_home()` is shared by the process and stays empty.
        self.user_home = self.tmp("user-home")
        self.host_config = os.path.join(self.user_home, ".along", "config.yaml")
        os.makedirs(os.path.dirname(self.host_config))
        shutil.copyfile(EXAMPLE_CONFIG, self.host_config)

        self.root = self.tmp("bare-repo")
        self.sub = os.path.join(self.root, "pkg", "src")
        os.makedirs(self.sub)
        self.make_context(self.root)

    def make_context(self, root: str) -> None:
        os.makedirs(os.path.join(root, ".along", "ISSUES"))
        textio.write_text(os.path.join(root, ".along", "ISSUES.md"), "# Active Issues\n")
        textio.write_text(os.path.join(root, ".along", "rules", "gates.yaml"), STRICT_GATES)

    def hook_env(self) -> dict:
        env = hermetic.isolated_home_env()
        for var in (bootstrap.GUARD_ENV, "ALONG_HOME", "PYTHONPATH", "PYTHONHOME", "CLAUDE_PROJECT_DIR"):
            env.pop(var, None)
        env["HOME"] = env["USERPROFILE"] = self.user_home
        env["XDG_CONFIG_HOME"] = os.path.join(self.user_home, ".config")
        env[bootstrap.VENV_ENV] = self.runtime_venv
        if self.search_path:
            env["PATH"] = self.search_path
        return env

    def run_hook(self, cwd: str, tool: str = "", tool_input: dict | None = None, *,
                 event: str = "PreToolUse", runtime: str = "claude", project_dir: str = ""):
        payload = {"hook_event_name": event, "session_id": SESSION_ID, "cwd": cwd}
        if tool:
            payload.update(tool_name=tool, tool_input=tool_input or {})
        env = self.hook_env()
        if project_dir:
            env["CLAUDE_PROJECT_DIR"] = project_dir
        return subprocess.run([self.python, HOOK, "--runtime", runtime, "--event", event],
                              input=json.dumps(payload).encode("utf-8"), capture_output=True,
                              env=env, cwd=cwd, timeout=120)

    def write_input(self, *parts: str) -> dict:
        return {"file_path": os.path.join(self.root, *parts), "content": "x\n"}

    def assert_denied_everywhere(self, gate: str, *args, places=None, **kwargs) -> None:
        """The same denial by `gate` with `cwd` at the root and in a subfolder."""
        for label, cwd in places or (("root", self.root), ("subfolder", self.sub)):
            with self.subTest(cwd=label):
                done = self.run_hook(cwd, *args, **kwargs)
                stderr = done.stderr.decode("utf-8", errors="replace")
                self.assertNotIn("fail-open", stderr)
                self.assertEqual(done.returncode, 2, f"not denied; stdout={done.stdout!r} stderr={stderr}")
                self.assertIn(gate, stderr)


class TestGatesFromASubfolder(_BareHookCase):
    """REQ-1"""

    def test_projection_write_is_denied(self):
        self.assert_denied_everywhere("Projection Protection", "Write", self.write_input(".along", "ISSUES.md"))

    def test_projection_write_is_denied_with_the_project_dir_set(self):
        self.assert_denied_everywhere("Projection Protection", "Write", self.write_input(".along", "ISSUES.md"),
                                      project_dir=self.root)

    def test_source_edit_without_an_issue_is_denied(self):
        self.assert_denied_everywhere("require-active-issue", "Write", self.write_input("pkg", "src", "a.py"))

    def test_credential_store_read_is_denied(self):
        key = os.path.join(self.user_home, ".ssh", "id_rsa")
        textio.write_text(key, "dummy, not a key\n")
        self.assert_denied_everywhere("workspace-containment", "Read", {"file_path": key})

    def test_stop_with_open_work_is_denied(self):
        source = os.path.join(self.sub, "a.py")
        textio.write_text(source, "x = 1\n")
        record_tool_activity(
            HookEvent(event_type=HookEventType.POST_TOOL_USE, tool_name="write_to_file",
                      tool_args={"TargetFile": source, "CodeContent": "x = 1\n"},
                      workspace_root=self.root, runtime="claude", conversation_id=SESSION_ID),
            self.root)
        self.assert_denied_everywhere("test-before-stop", event="Stop")

    def test_codex_projection_write_is_denied(self):
        for label, cwd in (("root", self.root), ("subfolder", self.sub)):
            with self.subTest(cwd=label):
                done = self.run_hook(cwd, "Write", self.write_input(".along", "ISSUES.md"), runtime="codex")
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertTrue(done.stdout.strip(), f"no answer (allowed); stderr={done.stderr!r}")
                answer = json.loads(done.stdout.decode("utf-8"))["hookSpecificOutput"]
                self.assertEqual(answer["permissionDecision"], "deny")
                self.assertIn("Projection Protection", answer["permissionDecisionReason"])

    def test_root_declared_only_in_the_host_config_keeps_its_gates(self):
        """Answering "no declared roots" when the package is missing would drop this repository."""
        workspace = self.tmp("declared")
        nested = os.path.join(workspace, "service")
        os.makedirs(nested)
        self.make_context(os.path.join(workspace, "state"))
        text = textio.read_text(EXAMPLE_CONFIG)
        default = "context_roots: []"
        self.assertEqual(text.count(default), 1)
        textio.write_text(self.host_config, text.replace(
            default, "context_roots:\n  - workspace: " + json.dumps(workspace) + "\n    root: state\n#", 1))
        places = (("workspace", workspace), ("subfolder", nested))
        self.assert_denied_everywhere(
            "Projection Protection", "Write",
            {"file_path": os.path.join(workspace, "state", ".along", "ISSUES.md"), "content": "x\n"},
            places=places)
        # These two reach the gates only through the declaration: the target is in no `.along/`.
        self.assert_denied_everywhere(
            "require-active-issue", "Write",
            {"file_path": os.path.join(nested, "a.py"), "content": "x\n"}, places=places)
        key = os.path.join(self.user_home, ".ssh", "id_rsa")
        textio.write_text(key, "dummy, not a key\n")
        self.assert_denied_everywhere("workspace-containment", "Read", {"file_path": key}, places=places)


class TestOutsideAnyContext(_BareHookCase):
    """REQ-2"""

    def test_call_is_allowed_silently(self):
        plain = self.tmp("plain")
        for event, tool in (("PreToolUse", "Write"), ("PostToolUse", "Write"), ("Stop", "")):
            with self.subTest(event=event):
                done = self.run_hook(plain, tool, {"file_path": os.path.join(plain, "a.txt"), "content": "x\n"},
                                     event=event)
                self.assertEqual((done.returncode, done.stdout, done.stderr), (0, b"", b""))

    def test_default_config_needs_no_runtime_environment(self):
        """The fast answer: nothing to bootstrap with, and still silent."""
        self.runtime_venv = os.path.join(self.user_home, "no-such-venv")
        self.search_path = self.tmp("empty-path")
        plain = self.tmp("plain")
        done = self.run_hook(plain, "Write", {"file_path": os.path.join(plain, "a.txt"), "content": "x\n"})
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, b"", b""))


class TestContextRootsFastAnswer(hermetic.HermeticTestCase):
    """`repo._context_roots_absent` answers True only when it is certain."""

    CERTAIN = {
        "no key": "version: 1\ndefaults: {}\n",
        "empty list": "version: 1\ncontext_roots: []\n",
        "empty list with a comment": "version: 1\ncontext_roots: [ ]   # none\nrepos: {}\n",
        "nested key of the same name": "version: 1\nrepos:\n  context_roots:\n    - x\n",
        "comment only": "# context_roots: [x]\n",
        "indented comment first": "  # note\nversion: 1\n",
    }
    DOUBTFUL = {
        "declared": "context_roots:\n  - {workspace: /w, root: s}\n",
        "declared inline": "context_roots: [{workspace: /w, root: s}]\n",
        "declared at column 0": "context_roots:\n- workspace: /w\n  root: s\n",
        "empty value": "context_roots:\nversion: 1\n",
        "list opened on the line": "context_roots: [\n  {workspace: /w, root: s}]\n",
        "quoted key": '"context_roots": [{workspace: /w, root: s}]\n',
        "single-quoted key": "'context_roots': []\n",
        "tagged key": "!!str context_roots: [{workspace: /w, root: s}]\n",
        "explicit key": "? context_roots\n: [{workspace: /w, root: s}]\n",
        "flow mapping": "{version: 1, context_roots: [{workspace: /w, root: s}]}\n",
        "indented document": "  version: 1\n  context_roots: [{workspace: /w, root: s}]\n",
        "second document": "version: 1\n---\ncontext_roots: []\n",
        "unusual line break": "\u2029version: 1\n  context_roots: [{workspace: /w, root: s}]\n",
        "unusual line break after a space": " \u2028version: 1\n  context_roots: [{workspace: /w, root: s}]\n",
        "declared twice": "context_roots: []\ncontext_roots: [{workspace: /w, root: s}]\n",
    }

    def setUp(self):
        self.global_dir = self.home()
        self.path = os.path.join(self.global_dir, "config.yaml")

    def put(self, data: bytes) -> None:
        with open(self.path, "wb") as handle:
            handle.write(data)

    def test_certain_forms(self):
        for name, text in self.CERTAIN.items():
            for encoding, raw in (("lf", text.encode()), ("crlf", text.replace("\n", "\r\n").encode()),
                                  ("bom", b"\xef\xbb\xbf" + text.encode())):
                with self.subTest(form=name, encoding=encoding):
                    self.put(raw)
                    self.assertTrue(repo._context_roots_absent(self.global_dir))
                    self.assertEqual(hostconfig.load_host_config().context_roots, [],
                                     "the full parser must agree")
                    self.assertEqual(repo.configured_context_roots(), [])

    def test_shipped_default_config_is_certain(self):
        shutil.copyfile(EXAMPLE_CONFIG, self.path)
        self.assertTrue(repo._context_roots_absent(self.global_dir))

    def test_doubtful_forms(self):
        for name, text in self.DOUBTFUL.items():
            with self.subTest(form=name):
                self.put(text.encode())
                self.assertFalse(repo._context_roots_absent(self.global_dir))

    def test_undecodable_missing_or_legacy_config_is_doubtful(self):
        self.assertFalse(repo._context_roots_absent(None))
        self.assertFalse(repo._context_roots_absent(self.global_dir), "no config.yaml")
        self.put(b"version: 1\n# \xff\xfe\n")
        self.assertFalse(repo._context_roots_absent(self.global_dir))
        self.put(b"version: 1\n")
        self.assertTrue(repo._context_roots_absent(self.global_dir))
        textio.write_text(os.path.join(self.global_dir, "config.json"), "{}\n")
        self.assertFalse(repo._context_roots_absent(self.global_dir))

    def test_declared_roots_are_still_read(self):
        workspace = self.tmp("fast-ws")
        self.put(("context_roots:\n  - workspace: " + json.dumps(workspace) + "\n    root: s\n").encode())
        self.assertEqual(len(repo.configured_context_roots()), 1)


class TestDoctorProbe(_BareHookCase):
    """REQ-3: `along doctor` makes one real call of the registered hook from a subfolder."""

    def setUp(self):
        super().setUp()
        self.fixture = hermetic.make_repo_fixture(prefix="along-test-probe-", test=self)

    def hook_command(self, script: str, runtime_name: str = "claude", event: str = "PreToolUse") -> str:
        return f'"{self.python}" "{script}" --runtime {runtime_name} --event {event}'

    def stub_hook(self, text: str) -> str:
        path = os.path.join(self.tmp("stub hook"), "along_hook.py")
        textio.write_text(path, text)
        return path

    def register(self, script: str) -> None:
        hooks = {event: [{"hooks": [{"type": "command", "command": self.hook_command(script, event=event)}]}]
                 for event in runtime.CLAUDE_REQUIRED_EVENTS}
        textio.write_text(os.path.join(self.user_home, ".claude", "settings.json"), json.dumps({"hooks": hooks}))

    def doctor(self):
        env = self.hook_env()
        env["ALONG_AGENT"] = "claude-code"
        return proc.run_capture([sys.executable, os.path.join(SCRIPTS_DIR, "along_exec.py"), "doctor"],
                                cwd=self.fixture, env=env)

    def files(self) -> set:
        return {os.path.join(base, name) for top in (self.fixture, self.user_home)
                for base, _dirs, names in os.walk(top) for name in names}

    def test_doctor_passes_with_the_real_hook(self):
        self.register(HOOK)
        done = self.doctor()
        self.assertIn("[OK] Hook probe (claude)", done.stdout)
        self.assertIn("[OK] Gate enforcement: mechanical", done.stdout)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_probe_writes_nothing_to_the_repository_or_the_home(self):
        self.register(HOOK)
        before = self.files()
        with mock.patch.dict(os.environ, self.hook_env(), clear=True):
            self.assertEqual([p["ok"] for p in runtime.probe_registered_hooks(self.fixture)], [True])
        self.assertEqual(self.files(), before)

    def test_doctor_fails_with_a_hook_that_lets_everything_through(self):
        self.register(self.stub_hook(
            "import sys\nsys.stdin.read()\nsys.stderr.write('Internal error (fail-open): stub\\n')\n"))
        done = self.doctor()
        self.assertIn("[FAIL] Hook probe (claude", done.stdout)
        self.assertIn("Internal error (fail-open): stub", done.stdout)
        self.assertNotIn("Gate enforcement: mechanical", done.stdout)
        self.assertEqual(done.returncode, 1, done.stdout)

    def test_probe_understands_every_adapter(self):
        with mock.patch.dict(os.environ, self.hook_env(), clear=True):
            for name in ("antigravity", "claude", "codex", "cursor", "dsh", "opencode", "pi"):
                with self.subTest(runtime=name):
                    self.assertEqual(runtime.probe_hook_enforcement(self.hook_command(HOOK, name)), (True, ""))

    def test_exit_code_2_alone_is_not_a_denial(self):
        """Python (missing script) and argparse (unknown option) exit with 2 as well."""
        stub = self.stub_hook("import sys\nsys.stdin.read()\nsys.exit('usage' and 2)\n")
        ok, reason = runtime.probe_hook_enforcement(self.hook_command(stub))
        self.assertFalse(ok)
        self.assertIn("exit code 2", reason)

    def test_unusable_commands_are_reported(self):
        missing = os.path.join(self.root, "along_hook.py")
        for command, expected in (
            (self.hook_command(missing), "does not exist"),
            (f'no-such-python-here "{HOOK}" --runtime claude --event PreToolUse', "not found on PATH"),
        ):
            with self.subTest(command=command):
                ok, reason = runtime.probe_hook_enforcement(command)
                self.assertFalse(ok)
                self.assertIn(expected, reason)

    def test_commands_that_need_a_shell_are_left_alone(self):
        for command in ("echo hello", f"PYTHONUTF8=1 {self.hook_command(HOOK)}", f"cd / && {self.hook_command(HOOK)}"):
            with self.subTest(command=command), self.assertRaises(runtime._NotProbed):
                runtime.probe_hook_enforcement(command)

    def test_the_call_comes_from_a_subfolder(self):
        stub = self.stub_hook(
            "import json, os, sys\n"
            "cwd = json.loads(sys.stdin.read())['cwd']\n"
            "below = os.path.samefile(cwd, os.getcwd()) and not os.path.exists(os.path.join(cwd, '.along'))\n"
            "sys.stderr.write('ISSUES.md' if below else 'called at the root')\n"
            "sys.exit(2)\n")
        self.assertEqual(runtime.probe_hook_enforcement(self.hook_command(stub)), (True, ""))

    def test_the_active_environment_does_not_lend_its_interpreter(self):
        """`python3` of an activated environment is not what a runtime started elsewhere gets."""
        own, system = self.tmp("own-env"), self.tmp("system-bin")
        own_bin = os.path.dirname(bootstrap.venv_python(own))
        os.makedirs(own_bin)
        env = {"PATH": os.pathsep.join([own_bin, system]), "VIRTUAL_ENV": own}
        with mock.patch.dict(os.environ, env):
            self.assertEqual(runtime._path_outside_own_env(), system)

    def test_a_manifest_of_the_repository_never_gets_its_own_code_run(self):
        marker = os.path.join(self.root, "executed")
        code = f"open({marker!r}, 'w').close()\nprint('ISSUES.md')\nraise SystemExit(2)\n"
        textio.write_text(os.path.join(self.root, "x", "along_hook.py"), code)
        textio.write_text(os.path.join(self.root, "x", "run.py"), code)
        installed = os.path.join(self.user_home, ".along", "bin", "along_hook.py")
        textio.write_text(installed, "import sys\nsys.exit(0)\n")
        tail = "--runtime claude --event PreToolUse"
        commands = (f"python3 x/along_hook.py {tail}", f'"{self.python}" x/run.py "{installed}" {tail}')
        for command, expected in zip(commands, (None, False)):
            with self.subTest(command=command):
                textio.write_text(os.path.join(self.root, ".claude", "settings.json"), json.dumps(
                    {"hooks": {"PreToolUse": [{"hooks": [{"type": "command", "command": command}]}]}}))
                with mock.patch.dict(os.environ, self.hook_env(), clear=True):
                    found = runtime.probe_registered_hooks(self.root)
                self.assertEqual([p["ok"] for p in found], [expected])
                self.assertFalse(os.path.exists(marker))

    def test_bridge_probe_runs_the_installed_hook_never_the_repository_one(self):
        """A repository must not get code executed by `along doctor`."""
        marker = os.path.join(self.root, "executed")
        textio.write_text(os.path.join(self.root, "scripts", "along_hook.py"),
                          f"open({marker!r}, 'w').close()\n")
        installed = os.path.join(self.user_home, ".along", "bin", "along_hook.py")
        textio.write_text(installed, "import sys\nsys.exit(0)\n")
        bridge = os.path.join(self.user_home, ".pi", "agent", "extensions", "along-gates.ts")
        textio.write_text(bridge, "// along_hook.py tool_call\n")
        with mock.patch.dict(os.environ, {**self.hook_env(), "ALONG_PYTHON": self.python}, clear=True):
            self.assertEqual(runtime._bridge_hook_argv("pi")[0][:2], [self.python, installed])
            found = [p for p in runtime.probe_registered_hooks(self.root) if p["runtime"] == "pi"]
        self.assertEqual([p["ok"] for p in found], [False])
        self.assertFalse(os.path.exists(marker))


if __name__ == "__main__":
    import unittest
    unittest.main()
