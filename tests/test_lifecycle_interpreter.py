#!/usr/bin/env python3
"""
tests/test_lifecycle_interpreter.py - Python tests run in the project's environment.

Regression suite for [bug--test-runner-uses-engine-venv]. The engine usually runs from
`~/.along/venv`, which has none of the project's packages.

- REQ-1: the active virtual environment, then `<repo>/.venv`, then `PATH`; never Along's own;
- REQ-2: a generated hook holds no interpreter path, and an old one that does is rendered again;
- REQ-3: a missing pytest is reported with the interpreter that lacks it.

The project's `.venv` holds a stub `pytest` that prints the environment it runs in, so nothing
here needs the network.
"""

from __future__ import annotations

import ast
import contextlib
import io
import ntpath
import os
import posixpath
import subprocess
import sys
import sysconfig
import unittest
import venv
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

from alongkit import gates, lifecycle, resolve_code, session, textio, verify

EXEC = os.path.join(SCRIPTS_DIR, "along_exec.py")
COMMIT = os.path.join(SCRIPTS_DIR, "along_commit.py")
SLUG = "fixture-sample-task"
STUB = "import sys\nprint('stub pytest in', sys.prefix)\nprint('1 passed in 0.01s')\n"
WINDOWS_PATH = r"C:\Users\someone\.along\venv\Scripts\python.exe"
POSIX_PATH = "/home/someone/.along/venv/bin/python"
PYTEST_ARGS = ["-m", "pytest", "-q"]


def make_env(path: str, stub_pytest: bool = False) -> str:
    """A virtual environment without pip at `path`; returns its interpreter."""
    venv.EnvBuilder(with_pip=False, symlinks=os.name != "nt").create(path)
    if stub_pytest:
        site_dir = sysconfig.get_path("purelib", "venv", vars={"base": path, "platbase": path})
        textio.write_text(os.path.join(site_dir, "pytest", "__init__.py"), "")
        textio.write_text(os.path.join(site_dir, "pytest", "__main__.py"), STUB)
    return bootstrap.venv_python(path)


def plant_python(directory: str, *names: str) -> str:
    """Empty executables in `directory`: enough for a resolver that starts nothing."""
    path = ""
    for name in names:
        path = os.path.join(directory, name + (".exe" if os.name == "nt" else ""))
        textio.write_text(path, "")
        os.chmod(path, 0o755)
    return path


def base_cmd(hook: str) -> list:
    """The command list written into a generated hook."""
    for node in ast.walk(ast.parse(textio.read_text(hook))):
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "base_cmd":
            return ast.literal_eval(node.value)
    raise AssertionError(f"no base_cmd in {hook}")


class _Project(hermetic.HermeticTestCase):
    """An installed pytest project in a git repository, and an environment free of the caller's."""

    def setUp(self):
        self.root = hermetic.make_repo_fixture(prefix="along-test-interp-", with_docs=False, test=self)
        self.hook = os.path.join(self.root, ".along", "scripts", "test.py")
        textio.write_text(os.path.join(self.root, "pyproject.toml"), "[tool.pytest.ini_options]\n")
        textio.write_text(os.path.join(self.root, "tests", "test_a.py"), "def test_ok():\n    assert True\n")
        textio.write_text(os.path.join(self.root, ".gitignore"), ".venv/\n.along/.session/\n.along/artifacts/\n")
        for args in (["init", "-q"], ["config", "user.email", "t@example.com"], ["config", "user.name", "t"],
                     ["config", "core.autocrlf", "false"], ["config", "commit.gpgSign", "false"]):
            subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True)

        env = hermetic.isolated_home_env()
        for var in ("VIRTUAL_ENV", "PYTHONPATH", "PYTHONHOME", bootstrap.VENV_ENV, bootstrap.GUARD_ENV,
                    bootstrap.CALLER_VENV_ENV, bootstrap.CALLER_PATH_ENV, *session.SESSION_ENV_VARS):
            env.pop(var, None)
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        lifecycle._import_checks.clear()
        self.addCleanup(lifecycle._import_checks.clear)

    def project_env(self) -> str:
        return make_env(os.path.join(self.root, ".venv"), stub_pytest=True)

    def run_py(self, script: str, *args: str, python: str = sys.executable, cwd: str = "", **env: str):
        return subprocess.run([python, script, *args], cwd=cwd or self.root, env={**os.environ, **env},
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)

    def assert_ran_in(self, env_dir: str, output: str) -> None:
        prefixes = [line.split("stub pytest in ", 1)[1].strip()
                    for line in output.splitlines() if "stub pytest in " in line]
        self.assertTrue(prefixes, output)
        for prefix in prefixes:
            self.assertTrue(os.path.samefile(prefix, env_dir), f"{prefix} is not {env_dir}")


class TestAlongTestUsesTheProjectEnvironment(_Project):
    def test_engine_in_its_own_runtime(self):
        """The ticket's case: a system Python re-executes into the runtime, `.venv` has pytest."""
        self.project_env()
        res = self.run_py(EXEC, "test", "--raw", python=hermetic.bare_interpreter(self),
                          **{bootstrap.VENV_ENV: hermetic.cached_runtime(self)})
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assert_ran_in(os.path.join(self.root, ".venv"), res.stdout)

        # The second run goes through the hook the first one wrote.
        again = self.run_py(EXEC, "test", "--raw")
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
        self.assertIn("Executing .along/scripts/test.py", again.stdout)
        self.assert_ran_in(os.path.join(self.root, ".venv"), again.stdout)

    def test_active_environment_wins_over_dot_venv(self):
        make_env(os.path.join(self.root, ".venv"))
        active = self.tmp("active-env")
        make_env(active, stub_pytest=True)
        for run in ("detected", "hook"):
            with self.subTest(run=run):
                res = self.run_py(EXEC, "test", "--raw", VIRTUAL_ENV=active)
                self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                self.assert_ran_in(active, res.stdout)

    def test_commit_and_wrap_reach_the_same_runner(self):
        self.project_env()
        textio.write_text(os.path.join(self.root, "src", "app.py"), "VALUE = 1\n")
        res = self.run_py(COMMIT, "-i", SLUG, "-a", "-m", "chore: add the app")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        python = lifecycle.project_python(self.root)
        self.assertIn(f"Running automated tests: {python} -m pytest -q", res.stdout)

        session.init_session(self.root, SLUG, title="T", total_steps=1, step_titles=["S"])
        session.record_plan(self.root, SLUG, "1. Fixture plan.", "test")
        session.update_state(self.root, SLUG, plan_approved=True)
        textio.write_text(os.path.join(self.root, "src", "app.py"), "VALUE = 2\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = lifecycle.execute_wrap(self.root, SLUG, status="done", no_commit=True)
        self.assertEqual(code, 0, out.getvalue())
        self.assertIn(f"Running automated tests: {python} -m pytest -q", out.getvalue())

    def test_conflict_resolution_fallback(self):
        python = self.project_env()
        with mock.patch.object(resolve_code.proc, "run_capture") as run:
            run.return_value.ok = True
            self.assertEqual(resolve_code.verify_code_gates(self.root, []), (True, []))
        self.assertEqual(run.call_args.args[0], [python, "-m", "unittest"])


class TestResolverOrder(_Project):
    """`lifecycle.project_python` and the copy inside the generated hook answer the same."""

    def setUp(self):
        super().setUp()
        rendered = lifecycle.render_lifecycle_script("test", [sys.executable, *PYTEST_ARGS])
        self.in_hook: dict = {"__name__": "hook", "__file__": self.hook}
        exec(compile(rendered, self.hook, "exec"), self.in_hook)
        self.bin = self.tmp("path-bin")
        self.on_path = plant_python(self.bin, "python" if os.name == "nt" else "python3")
        os.environ["PATH"] = self.bin

    def plant_env(self, path: str) -> str:
        python = bootstrap.venv_python(path)
        plant_python(os.path.dirname(python), "python")
        return python

    def assert_resolves(self, expected) -> None:
        for name, resolve in (("alongkit", lifecycle.project_python), ("hook", self.in_hook["project_python"])):
            with self.subTest(resolver=name):
                found = resolve(self.root)
                if expected is None:
                    self.assertIsNone(found)
                else:
                    self.assertEqual(os.path.normcase(found or ""), os.path.normcase(expected))

    def test_active_then_dot_venv_then_path(self):
        self.assert_resolves(self.on_path)
        local = self.plant_env(os.path.join(self.root, ".venv"))
        self.assert_resolves(local)
        active = self.tmp("active")
        os.environ["VIRTUAL_ENV"] = active
        self.assert_resolves(local)  # an environment without an interpreter is skipped
        python = self.plant_env(active)
        self.assert_resolves(python)

    def test_broken_dot_venv_is_skipped(self):
        os.makedirs(os.path.join(self.root, ".venv"))
        self.assert_resolves(self.on_path)

    def test_along_runtime_is_never_the_project_interpreter(self):
        for location in ("ALONG_VENV", "home"):
            with self.subTest(location=location):
                if location == "ALONG_VENV":
                    runtime = os.environ[bootstrap.VENV_ENV] = self.tmp("engine")
                else:
                    os.environ.pop(bootstrap.VENV_ENV)
                    home = self.tmp("engine-home")
                    os.environ.update({"HOME": home, "USERPROFILE": home})
                    runtime = os.path.join(home, ".along", "venv")
                python = self.plant_env(runtime)
                if os.name != "nt":
                    plant_python(os.path.dirname(python), "python3")
                os.environ["VIRTUAL_ENV"] = runtime
                os.environ["PATH"] = os.pathsep.join([os.path.dirname(python), self.bin])
                self.assert_resolves(self.on_path)
                os.environ["PATH"] = os.path.dirname(python)
                self.assert_resolves(None)

    @unittest.skipIf(os.name == "nt", "a virtual environment holds a real python.exe on Windows")
    def test_interpreter_link_is_not_followed(self):
        python = make_env(os.path.join(self.root, ".venv"))
        self.assertTrue(os.path.islink(python))
        self.assert_resolves(python)


class TestCallerEnvironmentSurvivesTheReexec(_Project):
    """`uv run` replaces `VIRTUAL_ENV` and prepends its environment to `PATH`."""

    PROBE = (
        "import os, sys\n"
        "sys.path.insert(0, {scripts!r})\n"
        "from alongkit import bootstrap\n"
        "bootstrap.ensure_deps(modules=('probe_dependency',))\n"
        "print(os.environ.get('VIRTUAL_ENV', 'none'), os.environ['PATH'], sep='\\n')\n"
        "print([v for v in os.environ if v.startswith('ALONG_CALLER')])\n"
    )

    def reexec(self, active: str):
        """Values seen after a re-exec whose child was given another environment."""
        modules = self.tmp("modules")
        textio.write_text(os.path.join(modules, "probe_dependency.py"), "")
        script = os.path.join(self.tmp("probe"), "probe.py")
        textio.write_text(script, self.PROBE.format(scripts=SCRIPTS_DIR))
        with mock.patch.dict(os.environ, {"VIRTUAL_ENV": active} if active else {}), \
                mock.patch.object(bootstrap.subprocess, "run", return_value=mock.Mock(returncode=0)) as run, \
                self.assertRaises(SystemExit):
            bootstrap._reexec(["uv"], 2)
        given = run.call_args.kwargs["env"]
        env = {**given, "VIRTUAL_ENV": "uv-env", "PATH": "uv-bin" + os.pathsep + given["PATH"],
               "PYTHONPATH": modules}
        return subprocess.check_output([sys.executable, script], env=env, text=True).splitlines()

    def test_values_are_restored_and_consumed(self):
        for active in ("", "my-env"):
            with self.subTest(active=active):
                self.assertEqual(self.reexec(active), [active or "none", os.environ["PATH"], "[]"])

    def test_the_project_environment_stays_active(self):
        with mock.patch.object(bootstrap.subprocess, "run", return_value=mock.Mock(returncode=0)) as run, \
                self.assertRaises(SystemExit):
            bootstrap._reexec(["uv"], 2, guard=bootstrap.PROJECT_GUARD_ENV)
        self.assertNotIn(bootstrap.CALLER_VENV_ENV, run.call_args.kwargs["env"])


class TestGeneratedHook(_Project):
    def old_hook(self, interpreter: str) -> str:
        """A hook as Along wrote it before: the interpreter of the machine that created it."""
        text = lifecycle.render_lifecycle_script("test", [sys.executable, *PYTEST_ARGS])
        text = text.replace(repr([lifecycle.PYTHON_TOKEN, *PYTEST_ARGS]), repr([interpreter, *PYTEST_ARGS]))
        textio.write_text(self.hook, text)
        self.assertEqual(base_cmd(self.hook)[0], interpreter)
        return text

    def test_holds_no_absolute_path_and_works_on_its_own(self):
        self.project_env()
        res = self.run_py(EXEC, "test")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        for arg in base_cmd(self.hook):
            self.assertFalse(ntpath.isabs(arg) or posixpath.isabs(arg), arg)
        text = textio.read_text(self.hook)
        for path in (sys.executable, sys.prefix, self.root, os.path.expanduser("~")):
            self.assertNotIn(path, text)
            self.assertNotIn(path.replace("\\", "\\\\"), text)

        # Started by a system Python: no alongkit on the import path, nothing but the stdlib.
        alone = self.run_py(self.hook, python=hermetic.bare_interpreter(self), cwd=self.tmp("elsewhere"))
        self.assertEqual(alone.returncode, 0, alone.stdout + alone.stderr)
        self.assert_ran_in(os.path.join(self.root, ".venv"), alone.stdout)

    def test_foreign_interpreter_is_repaired(self):
        self.project_env()
        for interpreter in (WINDOWS_PATH, POSIX_PATH, "/usr/bin/python3.12"):
            with self.subTest(interpreter=interpreter):
                self.old_hook(interpreter)
                res = self.run_py(EXEC, "test", "--raw")
                self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                self.assertIn("Rewrote the generated hook", res.stdout)
                self.assert_ran_in(os.path.join(self.root, ".venv"), res.stdout)
                self.assertEqual(base_cmd(self.hook), [lifecycle.PYTHON_TOKEN, *PYTEST_ARGS])
                self.assertNotIn("Rewrote", self.run_py(EXEC, "test").stdout)

    def test_only_a_generated_hook_with_a_fixed_interpreter_is_rewritten(self):
        generated = self.old_hook(POSIX_PATH)
        hand_written = generated.replace(lifecycle.GENERATED_HOOK_MARKER, "# Our own runner for")
        other_program = generated.replace(POSIX_PATH, "/opt/tools/run-tests")
        by_name = generated.replace(POSIX_PATH, "python3")
        broken = generated + "\ndef (\n"
        for name, text in (("hand-written", hand_written), ("other program", other_program),
                           ("found by name", by_name), ("does not parse", broken)):
            with self.subTest(name):
                textio.write_text(self.hook, text)
                before = open(self.hook, "rb").read()
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    lifecycle.resolve_test_runner(self.root)
                self.assertEqual(open(self.hook, "rb").read(), before)
                self.assertEqual(out.getvalue(), "")

    def test_other_commands_keep_their_first_word(self):
        for command in ("npm test", ["python", "-m", "build"], ["/opt/tools/run-tests", "-q"]):
            with self.subTest(command=command):
                self.assertNotIn(f"base_cmd = ['{lifecycle.PYTHON_TOKEN}'",
                                 lifecycle.render_lifecycle_script("test", command))


class TestMissingRunner(_Project):
    """REQ-3. `.venv` exists and has no pytest; unittest would find nothing or a part of the suite."""

    def setUp(self):
        super().setUp()
        self.python = make_env(os.path.join(self.root, ".venv"))

    def assert_named(self, text: str) -> None:
        self.assertIn(f"{lifecycle.project_python(self.root)} cannot import 'pytest'", text)
        self.assertIn("-m pip install pytest", text)

    def test_along_test_names_interpreter_and_module(self):
        for run in ("detected", "hook"):
            with self.subTest(run=run):
                res = self.run_py(EXEC, "test", "--raw")
                self.assertNotEqual(res.returncode, 0)
                self.assert_named(res.stdout + res.stderr)
                self.assertNotIn("unittest", res.stdout + res.stderr)
        self.assertTrue(os.path.isfile(self.hook))

    def test_the_test_gate_calls_it_a_misconfiguration(self):
        for run in ("detected", "hook"):
            with self.subTest(run=run):
                if run == "hook":
                    textio.write_text(self.hook, lifecycle.render_lifecycle_script("test", [sys.executable, *PYTEST_ARGS]))
                err = io.StringIO()
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                    self.assertEqual(gates.run_test_gate(self.root, "T"), gates.TESTS_MISCONFIGURED)
                self.assert_named(err.getvalue())

    def test_no_interpreter_at_all(self):
        os.remove(self.python)
        textio.write_text(self.hook, lifecycle.render_lifecycle_script("test", [sys.executable, *PYTEST_ARGS]))
        empty = self.tmp("empty-path")
        hook = self.run_py(self.hook, PATH=empty)
        self.assertEqual(hook.returncode, 2, hook.stdout)
        with mock.patch.dict(os.environ, {"PATH": empty}):
            command = lifecycle.detect_test_candidates(self.root)[0]
        self.assertEqual(command, [lifecycle.PYTHON_TOKEN, *PYTEST_ARGS])
        problem = lifecycle.runner_problem(command, self.root) or ""
        for text in (hook.stderr, f"[Error] {problem}."):
            self.assertIn("no Python interpreter found", text)
            self.assertIsNotNone(verify.misconfiguration(text, 2))

    def test_pytest_only_in_the_engine_is_not_the_projects(self):
        """A project that does not mention pytest gets unittest when its Python has no pytest."""
        os.remove(os.path.join(self.root, "pyproject.toml"))
        self.assertEqual([c[:3] for c in lifecycle.detect_test_candidates(self.root)],
                         [[self.python, "-m", "unittest"]])


if __name__ == "__main__":
    unittest.main()
