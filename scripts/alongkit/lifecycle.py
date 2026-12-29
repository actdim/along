#!/usr/bin/env python3
"""
alongkit.lifecycle - Repository execution lifecycle hooks and script synthesis.

Manages standard project execution hooks in `.along/scripts/`:
  - build.py (.sh / .ps1 / .bat)
  - test.py  (.sh / .ps1 / .bat)
  - dev.py   (.sh / .ps1 / .bat)

Provides explicit interpreter selection without shell=True, and generates
safe, non-interpolated hook scripts using shared repo-root discovery.
"""

from __future__ import annotations
if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along --help   (or: python scripts/along_exec.py --help)"
    )

import ast
from dataclasses import dataclass
import glob
import json
import ntpath
import os
import posixpath
import re
import shlex
import shutil
import sys
import tempfile
from typing import Dict, List, Optional, Sequence, Tuple, Union

from . import decisions as decide  # `decisions` is execute_wrap's ADR-list parameter
from .entities import archive
from . import bootstrap, closeout, entities, frontmatter, gates, history, markdown, proc, repo, session, testruns, textio, transaction, typography, verify, worktree

LIFECYCLE_ACTIONS: tuple = ("build", "test", "dev", "debug")


def build_interpreter_cmd(script_file: str, extra_args: Sequence[str] = ()) -> List[str]:
    """Build an explicit argv command list for executing a lifecycle hook without shell=True.

    Selects interpreter by extension:
      - .py  -> sys.executable
      - .sh  -> bash
      - .ps1 -> powershell / pwsh (-NoProfile -File)
      - .bat / .cmd -> cmd.exe /c
      - default -> direct invocation
    """
    args = list(extra_args)
    if script_file.endswith(".py"):
        return [sys.executable, script_file, *args]

    if script_file.endswith(".sh"):
        bash_bin = shutil.which("bash") or "bash"
        return [bash_bin, script_file, *args]

    if script_file.endswith(".ps1"):
        ps_bin = shutil.which("pwsh") or shutil.which("powershell") or "powershell"
        return [ps_bin, "-NoProfile", "-File", script_file, *args]

    if script_file.endswith((".bat", ".cmd")):
        cmd_bin = os.environ.get("COMSPEC", "cmd.exe")
        return [cmd_bin, "/c", script_file, *args]

    return [script_file, *args]


#: Stands for the project's interpreter as the first element of a command. Generated hooks store
#: it instead of a path, and a detected command keeps it when no interpreter was found.
PYTHON_TOKEN = "{python}"
_INTERPRETER_NAME_RE = re.compile(r"^(?:python|pypy|py)[\d.]*(?:\.exe)?$", re.IGNORECASE)
_IMPORT_CHECK_TIMEOUT = 10
_import_checks: Dict[Tuple[str, str, str], Optional[bool]] = {}


def project_python(repo_root: str) -> Optional[str]:
    """The interpreter that runs this project's Python tests, or None.

    Order: the active virtual environment, `<repo>/.venv`, `PATH`. Along's own runtime
    environment is never the answer, active or on `PATH`: it has none of the project's
    packages. The path is not resolved through symlinks, because `.venv/bin/python` is one on
    POSIX and following it loses the environment. `VERIFIED_HOOK_TEMPLATE` carries the same
    order for a hook started without `alongkit`. [bug--test-runner-uses-engine-venv] REQ-1
    """
    engine_env = bootstrap.runtime_venv_dir()
    for env_dir in (os.environ.get("VIRTUAL_ENV"), os.path.join(os.path.abspath(repo_root), ".venv")):
        if env_dir and not _same_dir(env_dir, engine_env):
            python = bootstrap.venv_python(env_dir)
            if os.path.isfile(python):
                return python
    engine_bin = os.path.dirname(bootstrap.venv_python(engine_env))
    path = os.pathsep.join(d for d in os.environ.get("PATH", "").split(os.pathsep)
                           if d and not _same_dir(d, engine_bin))
    for name in (("python", "py") if sys.platform == "win32" else ("python3", "python")):
        found = shutil.which(name, path=path)
        if found:
            return found
    return None


def _same_dir(a: str, b: str) -> bool:
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def _can_import(python: str, module: str, cwd: str) -> Optional[bool]:
    """Whether `python -m <module>` started in `cwd` would find `module`; None when unknown."""
    key = (python, module, os.path.abspath(cwd))
    if key not in _import_checks:
        code = f"import importlib.util, sys; sys.exit(importlib.util.find_spec({module!r}) is None)"
        res = proc.run_capture([python, "-c", code], cwd=cwd, timeout=_IMPORT_CHECK_TIMEOUT)
        _import_checks[key] = None if res.returncode == 124 else res.ok
    return _import_checks[key]


def runner_problem(cmd: Sequence[str], cwd: str) -> Optional[str]:
    """Why a detected Python test command cannot run, or None. [bug--test-runner-uses-engine-venv] REQ-3

    The hook template prints the same two messages; `verify.misconfiguration` recognizes them.
    """
    if cmd and cmd[0] == PYTHON_TOKEN:
        return ("no Python interpreter found for the tests: activate the project's virtual environment, "
                "create .venv, or put Python on PATH")
    if list(cmd[1:3]) == ["-m", "pytest"] and _can_import(cmd[0], "pytest", cwd) is False:
        return (f"{cmd[0]} cannot import 'pytest', the test runner of this project. Install it there "
                f"(\"{cmd[0]}\" -m pip install pytest) or activate the environment that has it")
    return None


def _is_interpreter_path(arg: str) -> bool:
    """True for an absolute path of a Python interpreter, in the form of any system."""
    return ((ntpath.isabs(arg) or posixpath.isabs(arg))
            and _INTERPRETER_NAME_RE.match(ntpath.basename(arg)) is not None)


def get_lifecycle_script_path(repo_root: str, action: str) -> str:
    """Locate existing lifecycle hook in .along/scripts/ or return default .py target."""
    scripts_dir = os.path.join(repo_root, ".along", "scripts")
    for ext in [".py", ".sh", ".ps1", ".bat"]:
        p = os.path.join(scripts_dir, f"{action}{ext}")
        if os.path.exists(p):
            return p
    return os.path.join(scripts_dir, f"{action}.py")


#: Lifecycle actions whose output is distilled for non-interactive callers. `dev` and
#: `debug` run servers / debuggers and always stream.
DISTILLED_ACTIONS = ("test", "build")
OUTPUT_MODE_ENV = "ALONG_OUTPUT"


def resolve_output_mode(action: str, args: Sequence[str],
                        stdout_isatty: Optional[bool] = None) -> Tuple[str, List[str]]:
    """Return ("raw" | "distill", args without Along's own flags).

    Precedence: `--raw` / `--distill` flag, then `ALONG_OUTPUT=raw|distill`, then the
    default: distill `test`/`build` when stdout is not a terminal (an agent or a pipe is
    reading it), stream otherwise so humans keep live progress. `--raw` is used rather
    than `--verbose` because `--verbose` belongs to the wrapped runners (pytest, cargo).
    """
    rest = [a for a in args if a not in ("--raw", "--distill")]
    if "--raw" in args:
        return "raw", rest
    if "--distill" in args:
        return "distill", rest
    env = os.environ.get(OUTPUT_MODE_ENV, "").strip().lower()
    if env in ("raw", "distill"):
        return env, rest
    if action not in DISTILLED_ACTIONS:
        return "raw", rest
    if stdout_isatty is None:
        try:
            stdout_isatty = sys.stdout.isatty()
        except (AttributeError, ValueError):
            stdout_isatty = False
    return ("raw" if stdout_isatty else "distill"), rest


def raw_log_path(repo_root: str, action: str) -> str:
    """`<state>/artifacts/lifecycle/<action>.log` in an installation, else under the
    per-workspace diagnostics in `~/.along`: a run never creates a `.along/` by side effect
    [bug--along-install-marker-ambiguous]."""
    if repo.is_installed(repo_root):
        return os.path.join(repo.state_dir(repo_root), "artifacts", "lifecycle", f"{action}.log")
    return os.path.join(repo.diagnostics_dir(repo_root), "lifecycle", f"{action}.log")


#: Runner summaries that count executed tests: the number is summed over every match.
_TEST_COUNT_RES = (
    re.compile(r"^Ran (\d+) tests? in ", re.MULTILINE),                    # unittest
    re.compile(r"\b(\d+) passed\b"),                                       # pytest, vitest, jest
    re.compile(r"\b(\d+) failed\b"),
    re.compile(r"Total tests:\s*(\d+)"),                                   # dotnet (vstest)
    re.compile(r"Passed!\s*-\s*Failed:\s*\d+,\s*Passed:\s*(\d+)"),         # dotnet summary
    re.compile(r"^running (\d+) tests?$", re.MULTILINE),                   # cargo
    re.compile(r"\b(\d+) passing\b"),                                      # mocha
    re.compile(r"^\s*total:\s*(\d+)\s*$", re.MULTILINE | re.IGNORECASE),   # dotnet (MTP)
)
#: Runner output that proves tests ran without giving a count.
_TESTS_RAN_RES = (
    re.compile(r"^ok\s+\S+", re.MULTILINE),                                # go test (per package)
    re.compile(r"^--- PASS", re.MULTILINE),                                # go test -v
)
#: Test runners that always print a summary when tests run: silence after exit 0 means none ran.
_KNOWN_RUNNER_RE = re.compile(
    r"\bpytest\b|-m\s+(?:pytest|unittest)\b|\bdotnet\s+test\b|\bcargo\s+test\b|\bgo\s+test\b"
    r"|\bvitest\b|\bjest\b", re.IGNORECASE)
_HOOK_RUNNING_RE = re.compile(r"^-> Running: (.+)$", re.MULTILINE)
#: Runner messages that say no test ran.
_NO_TESTS_RES = (
    re.compile(r"no tests ran", re.IGNORECASE),
    re.compile(r"No test files found", re.IGNORECASE),
    re.compile(r"No tests found", re.IGNORECASE),
    re.compile(r"No test is available", re.IGNORECASE),
    re.compile(r"\[no test files\]"),
)


def executed_tests(output: str) -> Optional[int]:
    """How many tests the runner output says ran: None when it says nothing about it.

    0 means the output shows a run without tests (counts of zero, or a "no tests" message
    and no positive count). [bug--lifecycle-test-false-pass] REQ-1

    Colour codes are stripped first: `\\x1b[32m5 passed` is a count too, whatever flags the
    runner got. [bug--test-gate-no-tests-policy]
    """
    from .distill import _ANSI_RE

    output = _ANSI_RE.sub("", output or "")
    counts = [int(m.group(1)) for rx in _TEST_COUNT_RES for m in rx.finditer(output)]
    if any(counts):
        return sum(counts)
    ran = sum(len(rx.findall(output or "")) for rx in _TESTS_RAN_RES)
    if ran:
        return ran
    if counts or any(rx.search(output or "") for rx in _NO_TESTS_RES):
        return 0
    return None


def tests_ran(cmd: Sequence[str], output: str, repo_root: Optional[str] = None) -> Optional[int]:
    """`executed_tests`, where a known runner's silence also counts as zero.

    The runner is the command itself or, for a synthesized hook, its `-> Running:` line;
    `npm test` / `npm run test` resolve to the package.json script when `repo_root` is given.
    A known runner (pytest, unittest, dotnet test, cargo test, go test, vitest, jest) always
    prints a summary when tests run. [bug--along-install-marker-ambiguous] REQ-5
    """
    count = executed_tests(output)
    if count is not None:
        return count
    commands = [" ".join(cmd)] + _HOOK_RUNNING_RE.findall(output or "")
    if repo_root:
        commands += [s for s in (_package_test_script(repo_root, c) for c in commands) if s]
    return 0 if any(_KNOWN_RUNNER_RE.search(c) for c in commands) else None


_PACKAGE_TEST_RE = re.compile(r"\b(?:npm|pnpm|yarn|bun)(?:\.cmd)?\s+(?:run\s+)?test\b")


def _package_test_script(repo_root: str, command: str) -> Optional[str]:
    """The package.json `test` script a `npm test` command runs, else None."""
    if not _PACKAGE_TEST_RE.search(command):
        return None
    try:
        with open(os.path.join(repo_root, "package.json"), "r", encoding="utf-8") as handle:
            scripts = json.load(handle).get("scripts") or {}
    except (OSError, ValueError, AttributeError):
        return None
    script = scripts.get("test") if isinstance(scripts, dict) else None
    return str(script) if script else None


#: Exit code of a test run that executed no tests (pytest uses 5 for the same case).
NO_TESTS_EXIT_CODE = 5


def affected_files(repo_root: str, ctx_root: str, slug: Optional[str]) -> List[str]:
    """Return sorted, de-duplicated POSIX paths relative to `repo_root` for affected tests.

    Session attribution entries are keyed relative to `ctx_root`; paths outside
    `repo_root` (for example primary-only files when running inside a worktree) are
    dropped. Working-tree changes come from `repo_root` itself.
    """
    paths = set()
    if slug:
        attributed = session.attributed_files(ctx_root, slug) or {}
        for p in attributed.keys():
            abs_p = p if os.path.isabs(p) else os.path.join(ctx_root, p)
            if repo.is_within(abs_p, repo_root):
                paths.add(repo.normalize_posix(repo.canonical_relpath(abs_p, repo_root)))
    wt_changes = repo.working_tree_changes(repo_root) or []
    for p in wt_changes:
        abs_p = p if os.path.isabs(p) else os.path.join(repo_root, p)
        if repo.is_within(abs_p, repo_root):
            paths.add(repo.normalize_posix(repo.canonical_relpath(abs_p, repo_root)))
    return sorted(paths)


#: `along test` options that take a value (the value is not a test target).
_VALUE_OPTIONS = ("-k", "-n", "--slowest")


def recorded_test_mode(run_args: Sequence[str], policy_mode: str) -> str:
    """The mode a test run is recorded under, from the arguments given to `along test`.

    `--doc` runs record `doc`; a run of a target, `-k` or `--unit` records `targeted`: neither
    stands for a run of the tree [debt--gates-drop-command-parsing].
    """
    args = list(run_args)
    if any(a in ("--doc", "--doc-tests") for a in args):
        return testruns.MODE_DOC
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in _VALUE_OPTIONS:
            if arg == "-k":
                return testruns.MODE_TARGETED
            i += 2
            continue
        if arg.startswith("-k") or arg in ("--unit", "--fast") or not arg.startswith("-"):
            return testruns.MODE_TARGETED
        i += 1
    return policy_mode


def run_lifecycle_command(
    action: str,
    cmd: Sequence[str],
    repo_root: str,
    mode: str,
    test_mode: Optional[str] = None,
    test_scope: str = "",
    fallback_cmds: Sequence[Sequence[str]] = (),
    run_args: Sequence[str] = (),
) -> int:
    """Run a lifecycle command; in distill mode print the observation and keep the raw
    output in `.along/artifacts/lifecycle/<action>.log` (overwritten per run).

    A test run and its result go into the execution trace of the session's bound issue
    [bug--session-records-not-captured]. A test run whose output shows that no test ran
    is a failure, never recorded green [bug--lifecycle-test-false-pass].
    """
    from . import verify

    effective_mode = test_mode or "full"
    effective_scope = test_scope if effective_mode == "scoped" else ""
    tmp_files_path = None
    hook_env = None

    if action == "test":
        bound_key = session.current_session_key()
        bound_slug = None
        ctx_root = repo_root
        if bound_key:
            res = session.resolve_bound(repo_root, bound_key)
            if res:
                ctx_root, bound_slug = res

        policy = verify.load_effective_policy(ctx_root, bound_slug)
        issue_type = None
        if bound_slug:
            iss = entities.find_issue_by_slug(ctx_root, bound_slug)
            if iss:
                issue_type = iss.get("type") or (iss.get("frontmatter") or {}).get("type")
        problems = verify.policy_problems(ctx_root, policy, issue_type=issue_type)
        if problems:
            source_desc = f"issue {bound_slug}" if policy.source == "issue" else ".along/config.yaml"
            print(f"[Error] Invalid verify policy in {source_desc}:\n"
                  + "\n".join(f"  - {p}" for p in problems), file=sys.stderr)
            return 1

        if not test_mode:
            if policy.tests == verify.TESTS_NONE:
                print(f"-> {policy.describe()}")
                return 0 if verify.run_checks(ctx_root, policy.checks, "along test") else 1
            effective_mode = policy.hook_mode()
            effective_scope = policy.scope if effective_mode == "scoped" else ""

        attributed_files = []
        if effective_mode == "affected":
            attributed_files = affected_files(repo_root, ctx_root, bound_slug)
            if not attributed_files:
                effective_mode = "full"
                print("-> affected mode has no attributed files; falling back to full suite.")

        extra_env = {
            "ALONG_TEST_MODE": effective_mode,
            "ALONG_TEST_SCOPE": effective_scope,
            "ALONG_ATTRIBUTED_FILES": "",
        }
        if effective_mode == "affected" and attributed_files:
            fd, tmp_files_path = tempfile.mkstemp(prefix="along-attributed-", suffix=".txt")
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as h:
                for p in attributed_files:
                    h.write(p + "\n")
            extra_env["ALONG_ATTRIBUTED_FILES"] = tmp_files_path

        hook_env = proc.child_env(extra=extra_env)

    try:
        started = testruns.now_iso()
        tree = testruns.tree_hash(repo_root) if action == "test" else None
        code = _run_lifecycle_command(action, cmd, repo_root, mode, env=hook_env, fallback_cmds=fallback_cmds)
        if action == "test":
            # The tree is hashed before the run: a file changed during the run makes the record
            # stale, never wrongly green [feat--parallel-session-closeout] REQ-8. A `--doc` or
            # targeted run is recorded as such, never under the policy mode.
            record_mode = recorded_test_mode(run_args, effective_mode)
            record_scope = effective_scope if record_mode == effective_mode else ""
            testruns.record_run(repo_root, code == 0, tree, "along test", mode=record_mode, scope=record_scope,
                                started=started)
            trace_label = f"along test [{record_mode}]" if record_mode != "full" else "along test"
            session.trace_test_run(repo_root, code == 0, trace_label)
            if code != 0 and code != NO_TESTS_EXIT_CODE:
                note = testruns.baseline_note(repo_root)
                if note:
                    print(note, file=sys.stderr)
        return code
    finally:
        if tmp_files_path and os.path.exists(tmp_files_path):
            try:
                os.unlink(tmp_files_path)
            except OSError:
                pass


def _print_misconfiguration(output: str, code: int) -> None:
    """Name a test hook that could not run at all, so it does not read as failing tests."""
    from . import verify

    detail = verify.misconfiguration(output, code)
    if detail:
        print(f"[Error] {verify.misconfiguration_message(detail)}", file=sys.stderr)


def _no_tests_message(cmd: Sequence[str]) -> str:
    return (f"FAIL: {' '.join(cmd)} exited 0 but executed no tests: nothing is verified. "
            "Point the test hook (.along/scripts/test.py) at the test projects or the solution.")


def _run_tee(cmd: Sequence[str], cwd: str, env: Optional[Dict[str, str]] = None) -> Tuple[int, str]:
    """Stream a command's combined output to stdout while keeping its tail for inspection."""
    import collections
    import subprocess

    tail: "collections.deque[str]" = collections.deque(maxlen=400)
    try:
        child = subprocess.Popen(list(cmd), cwd=cwd, env=env or proc.child_env(), stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                 errors="replace")
    except OSError as exc:
        print(f"[Error] Could not start {cmd[0]}: {exc}", file=sys.stderr)
        return 127, ""
    if child.stdout is None:
        return child.wait(), ""
    for line in child.stdout:
        sys.stdout.write(line)
        sys.stdout.flush()
        tail.append(line)
    return child.wait(), "".join(tail)


def _run_lifecycle_command(
    action: str,
    cmd: Sequence[str],
    repo_root: str,
    mode: str,
    env: Optional[Dict[str, str]] = None,
    fallback_cmds: Sequence[Sequence[str]] = (),
) -> int:
    problem = runner_problem(cmd, repo_root) if action == "test" else None
    if problem:
        print(f"[Error] {problem}.", file=sys.stderr)
        return 2
    if mode != "distill":
        if action != "test":
            return proc.run_passthrough(list(cmd), cwd=repo_root)
        code, output = _run_tee(cmd, repo_root, env=env)
        if code == 0 and tests_ran(cmd, output, repo_root) == 0:
            if fallback_cmds:
                next_cmd = fallback_cmds[0]
                print(f"-> {' '.join(cmd)}: 0 tests discovered; trying {' '.join(next_cmd)}")
                return _run_lifecycle_command(
                    action, next_cmd, repo_root, mode, env=env, fallback_cmds=fallback_cmds[1:]
                )
            if repo.is_intentional_subproject(repo_root) or entities.ancestor_contexts(repo_root):
                print("-> tests: none (subproject has no tests)")
                return 0
            print(_no_tests_message(cmd))
            return NO_TESTS_EXIT_CODE
        _print_misconfiguration(output, code)
        return code

    log_path = raw_log_path(repo_root, action)
    rel_log = repo.safe_relpath(log_path, repo_root).replace("\\", "/")
    # No anomaly classification: test output legitimately contains strings such as
    # "bad signature" from fixtures, and passthrough mode never classified it either.
    result = proc.run_capture(list(cmd), cwd=repo_root, distill=True, env=env)
    raw = result.stdout + ("\n" if result.stdout and result.stderr else "") + result.stderr
    try:
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        textio.write_text(log_path, raw, newline="\n")
        saved = True
    except OSError:
        saved = False
    code = result.returncode
    if action == "test" and code == 0 and tests_ran(cmd, raw, repo_root) == 0:
        if fallback_cmds:
            next_cmd = fallback_cmds[0]
            print(f"-> {' '.join(cmd)}: 0 tests discovered; trying {' '.join(next_cmd)}")
            return _run_lifecycle_command(
                action, next_cmd, repo_root, mode, env=env, fallback_cmds=fallback_cmds[1:]
            )
        if repo.is_intentional_subproject(repo_root) or entities.ancestor_contexts(repo_root):
            print("-> tests: none (subproject has no tests)")
            code = 0
        else:
            print(_no_tests_message(cmd))
            code = NO_TESTS_EXIT_CODE
    else:
        print(result.observation or "")
        if action == "test":
            _print_misconfiguration(raw, code)
    if saved:
        print(f"(raw output: {rel_log}; rerun with --raw to stream it)")
    return code


def synthesize_lifecycle_script(script_path: str, content: str) -> None:
    """Write synthesized lifecycle hook to disk with executable permissions."""
    os.makedirs(os.path.dirname(script_path), exist_ok=True)
    with open(script_path, "w", encoding="utf-8", newline=textio.newline_for_path(script_path)) as f:
        f.write(content)
    try:
        os.chmod(script_path, 0o755)
    except OSError:
        pass
    print(f"-> Created lifecycle hook: {script_path}")


def _is_dotnet_test_project(path: str) -> bool:
    try:
        text = textio.read_text(path, strict=False)
    except (OSError, UnicodeDecodeError):
        return False
    return "Microsoft.NET.Test.Sdk" in text or re.search(r"<IsTestProject>\s*true", text, re.IGNORECASE) is not None


def enclosing_hook(repo_root: str, action: str) -> Optional[Tuple[str, str]]:
    """(context root, hook path) of the nearest enclosing context of the same git repository
    that has a hook for `action`, or None.

    A nested context without its own hook runs the enclosing one instead of synthesizing a
    hook that may test nothing. [bug--lifecycle-test-false-pass] REQ-3
    """
    root = os.path.abspath(repo_root)
    if os.path.exists(os.path.join(root, ".git")):
        return None
    found = repo.find_context(os.path.dirname(root))
    while found:
        ctx = found[0]
        script = get_lifecycle_script_path(ctx, action)
        if os.path.exists(script):
            return ctx, script
        if os.path.exists(os.path.join(ctx, ".git")):
            return None
        found = repo.find_context(os.path.dirname(ctx))
    return None


GENERATED_HOOK_MARKER = "# Auto-generated by Along for"
_PYTEST_DEP_RE = re.compile(r"^pytest(?:\s*\[[^\]]*\])?(?:\s*(?:[<>=!~;@].*)?)?$", re.IGNORECASE)
_PYTEST_DEP_FALLBACK_RE = re.compile(r"""["']pytest(?:\s*\[[^\]]*\])?(?:\s*[<>=!~;@][^"']*)?["']""", re.IGNORECASE)
_POETRY_PYTEST_FALLBACK_RE = re.compile(r"""^\s*pytest\s*=""", re.IGNORECASE | re.MULTILINE)


@dataclass(frozen=True)
class TestRunner:
    root: str                     # directory the command runs in
    commands: List[List[str]]     # ordered candidates; empty = nothing to run
    source: str                   # "hook" | "enclosing-hook" | "detected" | "workspace-skip" | "none"
    note: str = ""                # one line printed before running (delegation / skip reason)


def _is_generated_hook(path: str) -> bool:
    """True when `path` contains the auto-generated marker written by VERIFIED_HOOK_TEMPLATE."""
    if not os.path.isfile(path):
        return False
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return GENERATED_HOOK_MARKER in handle.read()
    except OSError:
        return False


def _repair_generated_hook(path: str) -> None:
    """Render a generated hook again when it starts a fixed interpreter path.

    Such a path belongs to the machine that created the hook and fails on any other. The hook
    is read, not executed. A hand-written hook is never touched.
    [bug--test-runner-uses-engine-venv] REQ-2
    """
    if not path.endswith(".py") or not _is_generated_hook(path):
        return
    try:
        text = textio.read_text(path)
        tree = ast.parse(text)
    except (OSError, UnicodeDecodeError, SyntaxError, ValueError):
        return
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id == "base_cmd"):
            continue
        try:
            cmd = ast.literal_eval(node.value)
        except ValueError:
            return
        if not (isinstance(cmd, list) and cmd and all(isinstance(a, str) for a in cmd)
                and _is_interpreter_path(cmd[0])):
            return
        action = os.path.splitext(os.path.basename(path))[0]
        status = re.search(r"^# Status: (\S+)", text, re.MULTILINE)
        try:
            textio.write_text(path, render_lifecycle_script(action, cmd, status.group(1) if status else "verified"),
                              newline=textio.newline_for_path(path))
        except OSError as exc:
            print(f"[Warning] {path} starts a fixed interpreter ({cmd[0]}) and could not be rewritten: {exc}",
                  file=sys.stderr)
            return
        print(f"-> Rewrote the generated hook {path}: it started {cmd[0]}, now it finds the project's Python itself.")
        return


def _pyproject_uses_pytest(pyproject_path: str) -> bool:
    try:
        raw = textio.read_text(pyproject_path, strict=False)
    except (OSError, UnicodeDecodeError):
        return False
    if "[tool.pytest.ini_options]" in raw:
        return True
    try:
        import tomllib
    except ImportError:
        return bool(_PYTEST_DEP_FALLBACK_RE.search(raw) or _POETRY_PYTEST_FALLBACK_RE.search(raw))
    try:
        data = tomllib.loads(raw)
    except ValueError:
        return bool(_PYTEST_DEP_FALLBACK_RE.search(raw) or _POETRY_PYTEST_FALLBACK_RE.search(raw))
    if not isinstance(data, dict):
        return False
    tool = data.get("tool")
    if isinstance(tool, dict):
        pytest_cfg = tool.get("pytest")
        if isinstance(pytest_cfg, dict) and "ini_options" in pytest_cfg:
            return True
        poetry = tool.get("poetry")
        if isinstance(poetry, dict):
            for key in ("dependencies", "dev-dependencies"):
                deps = poetry.get(key)
                if isinstance(deps, dict) and any(str(k).lower() == "pytest" for k in deps):
                    return True
            groups = poetry.get("group")
            if isinstance(groups, dict):
                for grp in groups.values():
                    deps = grp.get("dependencies") if isinstance(grp, dict) else None
                    if isinstance(deps, dict) and any(str(k).lower() == "pytest" for k in deps):
                        return True
    project = data.get("project")
    dep_lists: List[object] = []
    if isinstance(project, dict):
        dep_lists.append(project.get("dependencies"))
        opt = project.get("optional-dependencies")
        if isinstance(opt, dict):
            dep_lists.extend(opt.values())
    dep_groups = data.get("dependency-groups")
    if isinstance(dep_groups, dict):
        dep_lists.extend(dep_groups.values())
    for items in dep_lists:
        if isinstance(items, list):
            for item in items:
                if isinstance(item, str) and _PYTEST_DEP_RE.match(item.strip()):
                    return True
    return False


def _pytest_configured_or_importable(repo_root: str, python: Optional[str]) -> bool:
    if os.path.isfile(os.path.join(repo_root, "pytest.ini")):
        return True
    if os.path.isfile(os.path.join(repo_root, "conftest.py")):
        return True
    if os.path.isfile(os.path.join(repo_root, "tests", "conftest.py")):
        return True
    pyproject_path = os.path.join(repo_root, "pyproject.toml")
    if os.path.isfile(pyproject_path) and _pyproject_uses_pytest(pyproject_path):
        return True
    return bool(python) and _can_import(python, "pytest", repo_root) is True


def detect_test_candidates(repo_root: str) -> List[List[str]]:
    """Ordered test command candidates for `repo_root` across supported ecosystems.

    Python commands start with `project_python`, or with `PYTHON_TOKEN` when there is none;
    `runner_problem` then says so instead of a silent substitute.
    """
    candidates: List[List[str]] = []

    # 1. Node.js
    pkg_json = os.path.join(repo_root, "package.json")
    if os.path.exists(pkg_json):
        try:
            with open(pkg_json, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and isinstance(data.get("scripts"), dict) and "test" in data["scripts"]:
                # No `--silent`: the gate counts executed tests from the runner summary.
                # Without a `test` script there is no Node test command to verify.
                # [bug--test-gate-no-tests-policy]
                candidates.append(["npm", "test"])
        except (OSError, json.JSONDecodeError, UnicodeDecodeError, ValueError) as exc:
            print(f"[Warning] cannot read package.json: {exc}", file=sys.stderr)

    # 2. Rust
    if os.path.exists(os.path.join(repo_root, "Cargo.toml")):
        candidates.append(["cargo", "test", "-q"])

    # 3. .NET
    solutions = sorted(glob.glob(os.path.join(repo_root, "*.sln")) + glob.glob(os.path.join(repo_root, "*.slnx")))
    projects = sorted(glob.glob(os.path.join(repo_root, "*.csproj")))
    if solutions or projects or os.path.exists(os.path.join(repo_root, "Directory.Build.props")):
        # Only a solution or a test project runs tests; a library project alone ran
        # nothing and reported success [bug--lifecycle-test-false-pass] REQ-2.
        target = (solutions[:1] or [p for p in projects if _is_dotnet_test_project(p)][:1])
        if not target:
            print("[Warning] No .NET solution or test project (Microsoft.NET.Test.Sdk / "
                  "<IsTestProject>) in this folder: no test command detected.", file=sys.stderr)
        else:
            candidates.append(["dotnet", "test", os.path.basename(target[0]), "-v", "q"])

    # 4. Python
    has_python_manifest = (
        os.path.exists(os.path.join(repo_root, "pyproject.toml"))
        or os.path.exists(os.path.join(repo_root, "setup.py"))
    )
    tests_dir = os.path.join(repo_root, "tests")
    has_test_files = False
    if os.path.isdir(tests_dir):
        try:
            has_test_files = any(f.startswith("test_") and f.endswith(".py") for f in os.listdir(tests_dir))
        except OSError:
            has_test_files = False
    if has_python_manifest or has_test_files:
        python = project_python(repo_root)
        if _pytest_configured_or_importable(repo_root, python):
            candidates.append([python or PYTHON_TOKEN, "-m", "pytest", "-q"])
        candidates.append([python or PYTHON_TOKEN, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"])

    return candidates


def resolve_test_runner(repo_root: str) -> TestRunner:
    """Resolve the test runner for `repo_root` with workspace delegation rules.

    Order:
    1. Hand-written own hook in `.along/scripts/test.*` (not auto-generated).
    2. Workspace member (`repo.workspace_root_of`): enclosing hook if present, else skip.
       An auto-generated own hook in a member is ignored with a note (never deleted).
    3. Non-member: auto-generated own hook, else detected candidates, else none.

    A generated hook that is about to run and starts a fixed interpreter path is rendered
    again first (`_repair_generated_hook`).
    """
    abs_root = os.path.abspath(repo_root)
    own_hook = get_lifecycle_script_path(abs_root, "test")
    has_own_hook = os.path.exists(own_hook)

    if has_own_hook and not _is_generated_hook(own_hook):
        return TestRunner(root=abs_root, commands=[build_interpreter_cmd(own_hook)], source="hook")

    ws_root = repo.workspace_root_of(abs_root)
    if ws_root is not None:
        rel = repo.safe_relpath(abs_root, ws_root).replace("\\", "/")
        ignored = ""
        if has_own_hook:
            ignored = f" (ignoring auto-generated {rel}/.along/scripts/{os.path.basename(own_hook)})"
        enclosing = enclosing_hook(abs_root, "test")
        if enclosing:
            ctx, script = enclosing
            _repair_generated_hook(script)
            note = f"-> {rel} is a member of the workspace at {ws_root}: running its test hook there.{ignored}"
            return TestRunner(root=ctx, commands=[build_interpreter_cmd(script)], source="enclosing-hook", note=note)
        note = (
            f"-> {rel} is a member of the workspace at {ws_root}: "
            f"tests run from the workspace root (no hook there); skipped.{ignored}"
        )
        return TestRunner(root=abs_root, commands=[], source="workspace-skip", note=note)

    if has_own_hook:
        _repair_generated_hook(own_hook)
        return TestRunner(root=abs_root, commands=[build_interpreter_cmd(own_hook)], source="hook")

    candidates = detect_test_candidates(abs_root)
    if candidates:
        return TestRunner(root=abs_root, commands=candidates, source="detected")
    return TestRunner(root=abs_root, commands=[], source="none")


def detect_lifecycle_action(repo_root: str, action: str) -> Tuple[Optional[str], bool]:
    """Auto-detect build/test/dev command for common project ecosystems."""
    if action == "test":
        candidates = detect_test_candidates(repo_root)
        if not candidates:
            return None, False
        return shlex.join(candidates[0]), True

    # 1. Node.js
    pkg_json = os.path.join(repo_root, "package.json")
    if os.path.exists(pkg_json):
        try:
            with open(pkg_json, "r", encoding="utf-8") as f:
                data = json.load(f)
            scripts = data.get("scripts", {})
            if action == "build" and "build" in scripts:
                return "npm run build", True
            elif action == "dev":
                cmd = "npm run dev" if "dev" in scripts else ("npm start" if "start" in scripts else None)
                if cmd:
                    return cmd, True
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            pass

    # 2. Rust
    if os.path.exists(os.path.join(repo_root, "Cargo.toml")):
        if action == "build":
            return "cargo build", True
        elif action == "dev":
            return "cargo run", True

    # 3. .NET
    solutions = sorted(glob.glob(os.path.join(repo_root, "*.sln")) + glob.glob(os.path.join(repo_root, "*.slnx")))
    projects = sorted(glob.glob(os.path.join(repo_root, "*.csproj")))
    if solutions or projects or os.path.exists(os.path.join(repo_root, "Directory.Build.props")):
        if action == "build":
            return "dotnet build -v q", True
        elif action == "dev":
            return "dotnet run", True

    # 4. Python
    if os.path.exists(os.path.join(repo_root, "pyproject.toml")) or os.path.exists(os.path.join(repo_root, "setup.py")):
        if action == "build":
            return "python -m build", True
        elif action == "dev":
            for main_file in ["main.py", "app.py", "server.py"]:
                if os.path.exists(os.path.join(repo_root, main_file)):
                    return f"python {main_file}", True

    return None, False


VERIFIED_HOOK_TEMPLATE = """#!/usr/bin/env python3
# Status: {status_tag}
# Auto-generated by Along for {action}
import os
import shutil
import subprocess
import sys

def find_repo_root(start_dir=None):
    try:
        from alongkit.repo import find_repo_root as resolver
        return resolver(start_dir)
    except ImportError:
        cur = os.path.abspath(start_dir or os.path.dirname(__file__))
        while True:
            for marker in (".git", os.path.join(".along", "ISSUES"), os.path.join(".along", "ISSUES.md"),
                           os.path.join(".along", "HISTORY.md")):
                if os.path.exists(os.path.join(cur, marker)):
                    return cur
            parent = os.path.dirname(cur)
            if parent == cur:
                return os.path.abspath(start_dir or os.path.dirname(__file__))
            cur = parent

def main():
    repo_root = find_repo_root(os.path.dirname(__file__))
    # Scoped test environment variables (when configured):
    # test_mode = os.environ.get("ALONG_TEST_MODE", "full")       # full | affected | scoped
    # test_scope = os.environ.get("ALONG_TEST_SCOPE", "")          # name from verify.scopes
    # attr_files = os.environ.get("ALONG_ATTRIBUTED_FILES", "")    # path to file list
    base_cmd = {base_cmd_repr}
    if base_cmd[:1] == ["{python_token}"]:
        base_cmd[0] = resolve_python(repo_root, base_cmd)
    full_cmd = list(base_cmd) + sys.argv[1:]
    print(f"-> Running: {{' '.join(full_cmd)}}")
    target = shutil.which(full_cmd[0]) if (os.name == "nt" and full_cmd) else full_cmd[0]
    exec_cmd = [target or full_cmd[0]] + full_cmd[1:]
    record = start_record(repo_root) if "{action}" == "test" else None
    res = subprocess.run(exec_cmd, cwd=repo_root)
    if record:
        finish_record(repo_root, record, res.returncode == 0)
    sys.exit(res.returncode)

def project_python(repo_root):
    # The active virtual environment, then .venv, then PATH; never Along's own environment.
    windows = sys.platform == "win32"
    def bin_dir(env_dir):
        return os.path.join(env_dir, "Scripts" if windows else "bin")
    def same(a, b):
        return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))
    engine = os.environ.get("ALONG_VENV") or os.path.join(os.path.expanduser("~"), ".along", "venv")
    for env_dir in (os.environ.get("VIRTUAL_ENV"), os.path.join(repo_root, ".venv")):
        if env_dir and not same(env_dir, engine):
            python = os.path.join(bin_dir(env_dir), "python.exe" if windows else "python")
            if os.path.isfile(python):
                return python
    path = os.pathsep.join(d for d in os.environ.get("PATH", "").split(os.pathsep)
                           if d and not same(d, bin_dir(engine)))
    for name in (("python", "py") if windows else ("python3", "python")):
        found = shutil.which(name, path=path)
        if found:
            return found
    return None

def resolve_python(repo_root, cmd):
    python = project_python(repo_root)
    if not python:
        print("[Error] no Python interpreter found for the tests: activate the project's virtual "
              "environment, create .venv, or put Python on PATH.", file=sys.stderr)
        sys.exit(2)
    if cmd[1:3] == ["-m", "pytest"]:
        code = "import importlib.util, sys; sys.exit(importlib.util.find_spec('pytest') is None)"
        if subprocess.run([python, "-c", code], cwd=repo_root, stderr=subprocess.DEVNULL).returncode:
            print(f"[Error] {{python}} cannot import 'pytest', the test runner of this project. Install it "
                  f"there (\\"{{python}}\\" -m pip install pytest) or activate the environment that has it.",
                  file=sys.stderr)
            sys.exit(2)
    return python

def start_record(repo_root):
    # The Stop gate reads test runs from their records, never from command lines.
    try:
        from alongkit import testruns
    except ImportError:
        return None
    return (testruns.now_iso(), testruns.tree_hash(repo_root))

def finish_record(repo_root, record, ok):
    try:
        from alongkit import testruns
        from alongkit.lifecycle import recorded_test_mode
    except ImportError:
        return
    policy_mode = os.environ.get("ALONG_TEST_MODE") or "full"
    mode = recorded_test_mode(sys.argv[1:], policy_mode)
    scope = os.environ.get("ALONG_TEST_SCOPE", "") if mode == "scoped" else ""
    testruns.record_run(repo_root, ok, record[1], "test hook", mode=mode, scope=scope, started=record[0])

if __name__ == "__main__":
    main()
"""

UNCONFIGURED_HOOK_TEMPLATE = """#!/usr/bin/env python3
# Status: {status_tag}
# Template for {action} in this repository
import os
import sys

def find_repo_root(start_dir=None):
    try:
        from alongkit.repo import find_repo_root as resolver
        return resolver(start_dir)
    except ImportError:
        cur = os.path.abspath(start_dir or os.path.dirname(__file__))
        while True:
            for marker in (".git", os.path.join(".along", "ISSUES"), os.path.join(".along", "ISSUES.md"),
                           os.path.join(".along", "HISTORY.md")):
                if os.path.exists(os.path.join(cur, marker)):
                    return cur
            parent = os.path.dirname(cur)
            if parent == cur:
                return os.path.abspath(start_dir or os.path.dirname(__file__))
            cur = parent

def main():
    repo_root = find_repo_root(os.path.dirname(__file__))
    print("[Warning] {action} is not configured for this repository: nothing was verified. "
          "Configure the command in .along/scripts/{action}.py", file=sys.stderr)
    sys.exit(0)

if __name__ == "__main__":
    main()
"""


def render_lifecycle_script(action: str,
                            base_cmd: Optional[Union[str, Sequence[str]]] = None,
                            status_tag: str = "verified") -> str:
    """Render a standalone Python lifecycle hook script.

    If `status_tag` is "unconfigured" or `base_cmd` is empty, renders the unconfigured notice template.
    Otherwise, splits command string into list at generation time and renders verified runner.
    An absolute interpreter in the first position becomes `PYTHON_TOKEN`: the file is committed,
    and a path of this machine fails on another. [bug--test-runner-uses-engine-venv] REQ-2
    """
    if status_tag == "unconfigured" or not base_cmd:
        return UNCONFIGURED_HOOK_TEMPLATE.format(status_tag="unconfigured", action=action)

    if isinstance(base_cmd, str):
        cmd_list = shlex.split(base_cmd)
    else:
        cmd_list = list(base_cmd)
    if cmd_list and (_is_interpreter_path(cmd_list[0]) or cmd_list[0] == sys.executable):
        cmd_list[0] = PYTHON_TOKEN

    return VERIFIED_HOOK_TEMPLATE.format(
        status_tag=status_tag,
        action=action,
        base_cmd_repr=repr(cmd_list),
        python_token=PYTHON_TOKEN,
    )


def session_log_path(repo_root: str, slug: str, today: str) -> str:
    """`.along/SESSIONS/<YYYY>/<today>--<slug>.md`: one session log per issue and day."""
    return os.path.join(repo.state_dir(repo_root), "SESSIONS", today.split("-")[0], f"{today}--{slug}.md")


_RECORD_HEADING = re.compile(r"^## Blackboard Record\b", re.MULTILINE)


def write_session_record(repo_root: str, tx: "transaction.FileTransaction", slug: str, *, today: str,
                         issue: Optional[dict] = None, completed: bool = False,
                         summary: Optional[str] = None, agent: Optional[str] = None,
                         decisions: Optional[List[str]] = None, reason: Optional[str] = None) -> str:
    """Create or extend today's session log of `slug` with the blackboard record.

    The one writer behind `along wrap`, `along scratch purge` and `along issue done`
    [bug--session-records-not-captured]. `completed` adds the issue key to `issues_completed`
    [feat--wrap-session-log-from-blackboard]. `decisions` (wrap's answer) adds the Decisions
    section; None leaves it out. The paths attributed to `slug` go to the `files:` front
    matter (merged on a later record). A later record of the same day is appended as
    `## Blackboard Record (<n>, <ts>)` instead of being dropped; `reason` (a forced purge) is
    written into the record.
    """
    from .version import CURRENT_PROTOCOL_VERSION

    issue = issue or entities.find_issue_by_slug(repo_root, slug) or {}
    log_path = session_log_path(repo_root, slug, today)
    key = f"{issue.get('type', 'task')}--{slug}"
    blackboard = session.render_blackboard_markdown(repo_root, slug, reason=reason)
    # Attribution survives the purge as the log's `files:` front matter, which
    # `closeout.done_issues_attribution` reads back [feat--parallel-session-closeout] REQ-2,
    # [debt--entity-model-slimming].
    files = sorted(session.attributed_files(repo_root, slug))
    decisions_md = None
    if decisions is not None:
        decisions_md = "\n".join(f"- [{d}]" for d in decisions) if decisions else \
            "- None (confirmed at wrap: no architectural decisions)."
    tx.protect(log_path)

    if os.path.isfile(log_path):
        content = textio.read_text(log_path)
        fm, body, _err = frontmatter.try_parse(content)
        if fm is not None:
            updates = {}
            if completed:
                done = [str(x) for x in (fm.get("issues_completed") or [])]
                if key not in done:
                    updates["issues_completed"] = done + [key]
            known = [str(x) for x in (fm.get("decisions") or [])]
            extra = [d for d in (decisions or []) if d not in known]
            if extra:
                updates["decisions"] = known + extra
            logged = [str(x) for x in (fm.get("files") or [])]
            if any(f not in logged for f in files):
                updates["files"] = sorted(set(logged) | set(files))
            if updates:
                content = frontmatter.update(content, updates)
        addition = ""
        if decisions_md and "## Decisions" not in content:
            addition += f"\n## Decisions\n{decisions_md}\n"
        if blackboard:
            records = len(_RECORD_HEADING.findall(content))
            if records:
                blackboard = blackboard.replace(
                    "## Blackboard Record", f"## Blackboard Record ({records + 1}, {session._utc_now_iso()})", 1)
            addition += "\n" + blackboard
        textio.write_text(log_path, content.rstrip("\n") + "\n" + addition, newline="\n")
        return log_path

    branch = proc.git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=repo_root)
    head = proc.git(["rev-parse", "--short", "HEAD"], cwd=repo_root)
    fm_out = {
        "protocol": "along",
        "protocol_version": frontmatter.quoted(CURRENT_PROTOCOL_VERSION),
        "date": today,
        "slug": slug,
        "agent": agent or entities.detect_agent(),
    }
    if branch.ok and branch.stdout.strip():
        fm_out["branch"] = branch.stdout.strip()
    if head.ok and head.stdout.strip():
        fm_out["commit"] = head.stdout.strip()
    fm_out["summary"] = (summary or (f"Completed {key}" if completed else f"Record of {key}")).strip()
    milestone = (issue.get("frontmatter") or {}).get("milestone")
    if milestone:
        fm_out["milestone"] = milestone
    fm_out.update({
        "issues_advanced": [],
        "issues_completed": [key] if completed else [],
        "decisions": list(decisions or []),
    })
    if files:
        fm_out["files"] = files
    title = (issue.get("frontmatter") or {}).get("title") or slug.replace("-", " ").capitalize()
    body = f"# Session: {title}\n\n## Summary\n{fm_out['summary']}\n\n"
    if decisions_md:
        body += f"## Decisions\n{decisions_md}\n\n"
    body += blackboard or ""
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    textio.write_text(log_path, frontmatter.render(fm_out, body), newline="\n")
    return log_path


def archive_and_purge(repo_root: str, slug: str, *, reason: Optional[str] = None, completed: bool = False,
                      source: str = "purge", today: Optional[str] = None,
                      tx: Optional["transaction.FileTransaction"] = None) -> Optional[str]:
    """Write the blackboard of `slug` into its session log, then delete it.

    The only way a blackboard leaves the repository [bug--session-records-not-captured]
    REQ-3. With `tx`, the log is written in the caller's transaction and the caller purges
    (`purge_archived`) after committing; without, this commits its own. Returns the log path,
    or None when there is no blackboard.
    """
    if not session.load_state(repo_root, slug):
        return None
    unrecorded = session.unrecorded_files(repo_root, slug)
    if unrecorded:
        raise RuntimeError(
            f"Refusing to purge blackboard '{slug}': unknown non-scaffold file(s): "
            f"{', '.join(unrecorded)}"
        )
    today = today or entities.today_iso()
    session.append_trace(repo_root, slug, f"archived by {source}" + (f": {reason}" if reason else ""))
    own = tx is None
    tx = tx or transaction.FileTransaction(repo_root, label=f"archive-{slug}")
    try:
        log_path = write_session_record(repo_root, tx, slug, today=today, completed=completed, reason=reason)
        if own:
            tx.commit()
    except Exception:
        if own:
            tx.rollback()
        raise
    if own:
        purge_archived(repo_root, slug)
    return log_path


def last_issue_trace_entry(session_dir: str, slug: str) -> Optional[str]:
    """Find the last execution trace entry touching the issue file, or the last trace entry."""
    trace_path = os.path.join(session_dir, session.TRACE_FILENAME)
    if not os.path.isfile(trace_path):
        return None
    try:
        content = textio.read_text(trace_path, strict=False)
    except (OSError, UnicodeDecodeError):
        return None

    entries: List[str] = []
    for line in content.splitlines():
        line = line.strip()
        if line.startswith("- "):
            entries.append(line[2:].strip())

    if not entries:
        return None

    issue_indicators = (".along/issues", "issues/", slug)
    for entry in reversed(entries):
        entry_lower = entry.lower()
        if any(ind in entry_lower for ind in issue_indicators):
            return entry

    return entries[-1]


def orphan_blackboards(repo_root: str) -> List[Tuple[str, str]]:
    """(slug, why) of blackboards no session is bound to whose issue is closed or missing.

    `along doctor` reports them; `along scratch purge <slug>` archives and removes one.
    See [bug--session-records-not-captured] REQ-8.
    """
    s_root = os.path.join(repo.state_dir(repo_root), ".session")
    if not os.path.isdir(s_root):
        return []
    bound = {str(b.get("slug")) for b in session.list_bindings(repo_root) if b.get("slug")}
    found: List[Tuple[str, str]] = []
    for entry in sorted(os.scandir(s_root), key=lambda e: e.name):
        if not entry.is_dir() or entry.name.startswith(".") or entry.name in session.RESERVED_SESSION_DIRS:
            continue
        if entry.name in bound:
            continue
        issue = entities.find_issue_by_slug(repo_root, entry.name)
        if not issue:
            trace_entry = last_issue_trace_entry(entry.path, entry.name)
            if trace_entry:
                found.append((entry.name, f"issue missing; last trace: {trace_entry}"))
            else:
                found.append((entry.name, "issue missing"))
        elif issue.get("status") in entities.CLOSED_ISSUE_STATUSES:
            found.append((entry.name, f"issue {issue.get('status')}"))
    return found


_STANDARD_ROOT_ENTRIES = frozenset({
    ".along", "AGENTS.md", "CLAUDE.md", ".gitattributes",
    "llms.txt", "llms-full.txt", "docs",
})


def empty_untracked_root_dirs(repo_root: str) -> List[str]:
    """Return sorted names of empty, non-hidden, non-gitignored directories in `repo_root`."""
    candidates: List[str] = []
    try:
        entries = sorted(os.scandir(repo_root), key=lambda e: e.name)
    except OSError:
        return []
    for entry in entries:
        if not entry.is_dir(follow_symlinks=False) or entry.name.startswith("."):
            continue
        try:
            with os.scandir(entry.path) as sub:
                if next(sub, None) is None:
                    candidates.append(entry.name)
        except OSError:
            continue
    if not candidates:
        return []
    from . import closeout
    top = closeout.git_top(repo_root)
    if top:
        res = proc.run_capture(["git", "check-ignore", "--", *candidates], cwd=repo_root, check=False)
        if res.stdout:
            ignored = {line.strip().rstrip("/") for line in res.stdout.splitlines() if line.strip()}
            if sys.platform == "win32":
                ignored_cmp = {i.lower() for i in ignored}
                candidates = [c for c in candidates if c.lower() not in ignored_cmp]
            else:
                candidates = [c for c in candidates if c not in ignored]
    return candidates


def new_root_entries(repo_root: str, paths: List[str]) -> List[str]:
    """Return sorted top-level entries in `paths` absent from git HEAD (excluding standard protocol entries)."""
    from . import closeout
    top = closeout.git_top(repo_root)
    if not top:
        return []
    res = proc.git(["ls-tree", "--name-only", "HEAD"], cwd=top)
    if not res.ok:
        return []
    head_entries = {line.strip() for line in res.stdout.splitlines() if line.strip()}
    if sys.platform == "win32":
        head_cmp = {e.lower() for e in head_entries}
        std_cmp = {e.lower() for e in _STANDARD_ROOT_ENTRIES}
    else:
        head_cmp = head_entries
        std_cmp = set(_STANDARD_ROOT_ENTRIES)
    found: List[str] = []
    seen = set()
    for p in paths:
        norm = repo.normalize_posix(str(p)).lstrip("/")
        if not norm:
            continue
        root_seg = norm.split("/", 1)[0]
        key = root_seg.lower() if sys.platform == "win32" else root_seg
        if key in head_cmp or key in std_cmp or key in seen:
            continue
        seen.add(key)
        found.append(root_seg)
    return sorted(found)


def gc_closed_blackboards(repo_root: str, dry_run: bool = False) -> List[str]:
    """Archive and remove unbound blackboards whose issue is already closed.

    `along session gc` calls it, so a blackboard a crashed or older wrap left behind does
    not linger [debt--entity-model-slimming]. The record goes into the session log first
    (`archive_and_purge`); a blackboard whose issue is missing, or that holds unknown
    files, is only reported. Returns the slugs removed (or that would be).
    """
    removed: List[str] = []
    for slug, why in orphan_blackboards(repo_root):
        if not why.startswith("issue ") or why.startswith("issue missing"):
            continue
        if dry_run:
            removed.append(slug)
            continue
        try:
            if archive_and_purge(repo_root, slug, source="session gc"):
                removed.append(slug)
        except (OSError, RuntimeError, ValueError) as exc:
            print(f"[Warning] Blackboard '{slug}' kept: {exc}", file=sys.stderr)
    return removed


def purge_archived(repo_root: str, slug: str, complete: bool = False) -> bool:
    """Purge a blackboard whose record is committed; a failed delete only warns (nothing is lost)."""
    try:
        return session.purge_session(repo_root, slug, complete=complete)
    except (OSError, RuntimeError) as exc:
        print(f"[Warning] Blackboard '.along/.session/{slug}' archived but not deleted: {exc}", file=sys.stderr)
        return False


def _issue_folder_changes(dest_file: Optional[str], top: str, changed_keys: Dict[str, str]) -> List[str]:
    """Changed paths of the wrap's move besides the ticket in done/: the ticket at its open
    place (deleted) and the issue's folder (its plan) at both places.
    [bug--wrap-misses-moved-issue-folder]"""
    from . import closeout
    if not dest_file:
        return []
    issues_dir = archive.issues_dir_of(dest_file)
    name = os.path.basename(dest_file)
    found = []
    for path in [os.path.join(issues_dir, name)] + closeout.issue_folder_files(issues_dir, name):
        pk = closeout.path_key(repo.canonical_relpath(path, top))
        if pk in changed_keys:
            found.append(changed_keys[pk])
    return found


def _format_commit_paths_cli(paths: Sequence[str]) -> str:
    """Format git-top relative paths for copy-pasteable `--paths` hints."""
    return " ".join(shlex.quote(p) if (" " in p or "\t" in p) else p for p in paths)


def _drop_shared_attributed(
    repo_root: str,
    slug: str,
    issue: Optional[Dict[str, Any]],
    dirty_attributed: List[str],
) -> List[str]:
    """Remove files another open issue also changed from `dirty_attributed`, with a notice.

    [bug--wrap-commits-foreign-state-projections] REQ-3, REQ-4: same rule as
    `closeout.plan_closeout`; fail-open with a warning.
    """
    from . import closeout
    if not dirty_attributed:
        return dirty_attributed
    clean_slug = entities.parse_key(slug)[1] or slug
    found = issue or entities.find_issue_by_slug(repo_root, slug) or {}
    key = f"{found.get('type') or 'task'}--{clean_slug}"
    try:
        status = closeout.closeout_status(repo_root)
        items = [i for i in status["items"]
                 if i["key"] != key and entities.parse_key(i["key"])[1] != clean_slug]
        items.append({"key": key, "changed_files": list(dirty_attributed)})
        foreign = closeout.foreign_owners({"items": items}, [key])
    except (OSError, ValueError, KeyError) as exc:  # fail-open: wrap auxiliaries must not abort the wrap
        print(f"[Warning] Could not check files shared with other open issues: {exc}", file=sys.stderr)
        return dirty_attributed
    kept: List[str] = []
    for p in dirty_attributed:
        owners = foreign.get(closeout.path_key(p))
        if owners:
            print(f"[Notice] Left '{p}' out of the wrap commit: also attributed to {', '.join(owners)}. "
                  f"Commit it with: along commit -i {clean_slug} --paths {p}")
        else:
            kept.append(p)
    return kept


def _warn_uncommitted_work(
    repo_root: str,
    slug: str,
    attributed_map: Dict[str, Any],
    dest_file: Optional[str] = None,
    log_path: Optional[str] = None,
) -> List[str]:
    """Warn when files attributed to `slug` remain uncommitted [bug--wrapped-work-left-uncommitted] REQ-1."""
    from . import closeout
    top = closeout.git_top(repo_root)
    if not top:
        return []
    changes = closeout.git_changes(repo_root)
    if not changes:
        return []
    changed_keys = {closeout.path_key(p): p for p in changes}

    dirty_attributed = closeout.resolve_attributed_paths(
        repo_root, top, attributed_map, changed_keys, log_path=log_path,
    )
    dirty_attributed = _drop_shared_attributed(repo_root, slug, None, dirty_attributed)
    if not dirty_attributed:
        return []

    dirty_entities: List[str] = _issue_folder_changes(dest_file, top, changed_keys)
    for path in (dest_file, log_path):
        if path and os.path.exists(path):
            top_rel = repo.canonical_relpath(path, top)
            pk = closeout.path_key(top_rel)
            if pk in changed_keys:
                dirty_entities.append(changed_keys[pk])

    uncommitted = sorted(dict.fromkeys(dirty_attributed + dirty_entities))
    print(f"[Warning] Issue '{slug}' wrapped with uncommitted attributed files:")
    for p in uncommitted:
        print(f"  - {p}")
    paths_str = _format_commit_paths_cli(uncommitted)
    print(f"Commit them with:\n  along commit -i {slug} --paths {paths_str}")
    return uncommitted


def _auto_commit_wrapped_work(
    repo_root: str,
    slug: str,
    attributed_map: Dict[str, Any],
    dest_file: Optional[str] = None,
    log_path: Optional[str] = None,
    issue: Optional[Dict[str, Any]] = None,
    issue_content: Optional[str] = None,
    summary: Optional[str] = None,
    dry_run: bool = False,
    no_verify: bool = False,
    bypass_reason: Optional[str] = None,
    extra_projections: Optional[List[str]] = None,
    decisions: Optional[List[str]] = None,
) -> int:
    """Automatically commit attributed files and wrap metadata [feat--atomic-wrap-commit-and-start-guard] REQ-1."""
    from . import closeout
    top = closeout.git_top(repo_root)
    if not top:
        return 0
    changes = closeout.git_changes(repo_root)
    if not changes:
        return 0
    changed_keys = {closeout.path_key(p): p for p in changes}

    dirty_attributed = closeout.resolve_attributed_paths(
        repo_root, top, attributed_map, changed_keys, log_path=log_path,
    )
    dirty_attributed = _drop_shared_attributed(repo_root, slug, issue, dirty_attributed)

    dirty_entities: List[str] = _issue_folder_changes(dest_file, top, changed_keys)
    for path in (dest_file, log_path):
        if path and os.path.exists(path):
            top_rel = repo.canonical_relpath(path, top)
            pk = closeout.path_key(top_rel)
            if pk in changed_keys:
                dirty_entities.append(changed_keys[pk])

    state_projections: List[str] = []
    history_rel: Optional[str] = None
    history_blob: Optional[str] = None
    for proj in closeout.WRAP_STATE_PROJECTION_FILES:
        proj_abs = os.path.join(repo_root, proj)
        if os.path.isfile(proj_abs):
            top_rel = repo.canonical_relpath(proj_abs, top)
            pk = closeout.path_key(top_rel)
            if pk in changed_keys:
                cand = changed_keys[pk]
                if pk.endswith(closeout.PROTOCOL_KEY_SUFFIX):
                    ok, why = closeout.protocol_reference_safe(
                        repo_root, top, changes, dirty_attributed + dirty_entities)
                    if not ok:
                        print(f"[Notice] Excluded '{cand}' from wrap commit: {why}.")
                        continue
                if pk.endswith(closeout.HISTORY_KEY_SUFFIX):
                    history_rel = cand
                    continue
                state_projections.append(cand)
    if history_rel:
        own = [entities.parse_key(slug)[1] or slug]
        if closeout.stage_own_history(top, history_rel, own, dry_run=dry_run) == history_rel:
            state_projections.append(history_rel)
        else:
            history_blob = history_rel

    # Engine-refreshed managed blocks carry no edit events [bug--wrap-misses-engine-writes].
    dirty_managed = closeout.managed_only_agents_changes(repo_root, changes)

    kb_candidates: List[str] = []
    extra_non_index: List[str] = []
    for p in extra_projections or []:
        pk = closeout.path_key(p)
        if pk not in changed_keys:
            continue
        cand = changed_keys[pk]
        if closeout.is_compiled_projection(cand, top):
            kb_candidates.append(cand)
        else:
            extra_non_index.append(cand)

    owned_adr_docs = closeout.session_decision_docs(
        repo_root, top, changes,
        decision_slugs=decisions or (),
        attributed_paths=dirty_attributed,
    )
    for cand in owned_adr_docs:
        if cand not in extra_non_index:
            extra_non_index.append(cand)

    base_commit_paths = dirty_attributed + dirty_entities + state_projections + dirty_managed + extra_non_index
    allow_dec_index = closeout.has_session_adr(base_commit_paths, decisions=decisions or ())
    if allow_dec_index:
        # Include docs/decisions/INDEX.md when an owned ADR belongs to this wrap, even if written pre-wrap.
        dec_idx_abs = os.path.join(repo_root, "docs", "decisions", "INDEX.md")
        if os.path.isfile(dec_idx_abs):
            pk = closeout.path_key(repo.canonical_relpath(dec_idx_abs, top))
            if pk in changed_keys:
                kb_candidates.append(changed_keys[pk])

    dirty_projections, excluded_projs = closeout.filter_safe_projections(
        top, kb_candidates, base_commit_paths, changes, allow_decision_index=allow_dec_index,
    )
    for excl_path, excl_reason in excluded_projs:
        print(f"[Notice] Excluded '{excl_path}' from wrap commit: {excl_reason}.")

    commit_paths = sorted(dict.fromkeys(base_commit_paths + dirty_projections))
    if not commit_paths and not history_blob:
        return 0

    commit_keys = {closeout.path_key(p) for p in commit_paths}
    leftover_unattributed = sorted(
        p for p in changes
        if closeout.path_key(p) not in commit_keys
        and not p.startswith(".along/")
    )
    if leftover_unattributed:
        sample = ", ".join(leftover_unattributed[:5]) + (", ..." if len(leftover_unattributed) > 5 else "")
        print(f"[Notice] {len(leftover_unattributed)} unattributed dirty file(s) remain outside this commit: {sample}.")

    if dry_run:
        print(f"-> [dry-run] Would commit {len(commit_paths)} file(s) for '{slug}':")
        for p in commit_paths:
            print(f"     {p}")
        return 0

    itype = str((issue or {}).get("type") or "task").lower()
    title = extract_issue_title(issue_content or "", issue, slug)
    type_map = {"feat": "feat", "bug": "fix", "debt": "refactor", "task": "chore", "docs": "docs", "spike": "chore"}
    ctype = type_map.get(itype, "chore")
    commit_desc = summary.strip() if summary and summary.strip() else title
    commit_msg = f"{ctype}: {commit_desc} (refs #{slug})"

    script = repo.resolve_tool_script("along_commit.py", repo_root)
    if not script:
        print("[Error] along_commit.py not found; cannot auto-commit.", file=sys.stderr)
        print(f"wrap: failed to commit (along_commit.py not found); next: along commit -i {slug}", file=sys.stderr)
        return 1

    abs_paths = [os.path.join(top, *p.split("/")) for p in commit_paths]
    cmd = [sys.executable, script, commit_msg, "-i", slug]
    if abs_paths:
        cmd += ["--paths", *abs_paths]
    if no_verify:
        cmd.append("-n")
        cmd.extend(["--reason", bypass_reason or "Automated wrap verification"])

    env = dict(os.environ, ALONG_COMMIT_KEEP_STAGED=json.dumps([history_blob])) if history_blob else None
    result = proc.run_capture(cmd, cwd=repo_root, env=env, check=False)
    if result.stdout:
        print(result.stdout.rstrip())
    if not result.ok:
        if result.stderr:
            print(result.stderr.rstrip(), file=sys.stderr)
        print(f"[Error] Auto-commit failed for '{slug}'.", file=sys.stderr)
        # Unstage only the paths that were staged for this commit to prevent leaving them in the index,
        # without affecting any unrelated files already in the index.
        reset_paths = abs_paths + ([os.path.join(top, *history_blob.split("/"))] if history_blob else [])
        proc.git(["reset", "HEAD", "--", *reset_paths], cwd=top)
        err_line = result.stderr.strip() if result.stderr else (result.stdout.strip().splitlines()[-1] if result.stdout else "pre-commit gate failed")
        paths_str = _format_commit_paths_cli(commit_paths)
        print(f"wrap: failed to commit ({err_line}); next: along commit -i {slug} --paths {paths_str}", file=sys.stderr)
        return result.returncode

    sha = ""
    rev = proc.git(["rev-parse", "--short", "HEAD"], cwd=repo_root)
    if rev.ok and rev.stdout.strip():
        sha = f" {rev.stdout.strip()}"
    print(f"-> [OK] Automatically committed {len(commit_paths)} file(s) for '{slug}'.")
    print(f"wrap: committed{sha}")
    return 0


def auto_commit_submodule_protocol_updates(repo_root: str, contexts: List[str], version_str: str) -> List[str]:
    """Commit protocol-managed files in each dirty submodule [feat--session-hierarchy-and-submodule-automation] REQ-3."""
    from . import proc, repo
    committed = []
    protocol_patterns = (
        "AGENTS.md", "CLAUDE.md", ".along", ".protocol-version",
        ".gitattributes", "llms.txt", "llms-full.txt"
    )
    for ctx in contexts:
        if repo._same_path(ctx, repo_root):
            continue
        if not os.path.exists(os.path.join(ctx, ".git")):
            continue

        res = proc.run_capture(["git", "status", "--porcelain"], cwd=ctx, check=False)
        if not res.ok or not res.stdout.strip():
            continue

        dirty_lines = res.stdout.strip().splitlines()
        to_stage = []
        for line in dirty_lines:
            if len(line) < 4:
                continue
            path = line[3:].strip().strip('"')
            parts = path.replace("\\", "/").split("/")
            if any(parts[0] == p or path.startswith(p) for p in protocol_patterns):
                to_stage.append(path)

        if not to_stage:
            continue

        proc.run_capture(["git", "add", "--"] + to_stage, cwd=ctx, check=False)
        msg = f"chore(along): protocol v{version_str}"
        cres = proc.run_capture(["git", "commit", "-m", msg], cwd=ctx, check=False)
        rel = repo.canonical_relpath(ctx, repo_root)
        if cres.ok:
            committed.append(rel)
            print(f"   [OK] Committed protocol update in submodule '{rel}': {msg}")
        else:
            print(f"   [WARN] Failed to auto-commit in submodule '{rel}': {cres.stderr.strip()}", file=sys.stderr)

    return committed



def extract_issue_title(content: str, issue: Optional[Dict[str, Any]], slug: str) -> str:
    """Extract human-readable title from issue frontmatter or Markdown H1."""
    if issue:
        fm_title = (issue.get("frontmatter") or {}).get("title")
        if fm_title and str(fm_title).strip():
            return str(fm_title).strip()
    if content:
        for line in content.splitlines():
            line_s = line.strip()
            if line_s.startswith("# "):
                h1 = line_s[2:].strip()
                if h1:
                    return h1
    return slug.replace("-", " ").capitalize()


def resolve_history_summary(
    summary: Optional[str],
    issue: Optional[Dict[str, Any]],
    content: str,
    slug: str,
    log_path: Optional[str] = None,
) -> Tuple[str, bool]:
    """Resolve summary for HISTORY.md entry.

    Returns (effective_summary, is_fallback).
    """
    if summary and summary.strip():
        return summary.strip(), False

    if log_path and os.path.isfile(log_path):
        try:
            log_content = textio.read_text(log_path)
            fm, _, _ = frontmatter.try_parse(log_content)
            if fm and fm.get("summary") and str(fm["summary"]).strip():
                log_sum = str(fm["summary"]).strip()
                key = f"{(issue or {}).get('type', 'task')}--{slug}"
                if log_sum != f"Completed {key}" and log_sum != f"Record of {key}":
                    return log_sum, True
        except (OSError, ValueError, frontmatter.FrontmatterError):
            pass

    title = extract_issue_title(content, issue, slug)
    if title:
        return title, True

    itype = (issue or {}).get("type", "task")
    return f"Completed {itype}--{slug}", True


def append_history_entry(
    repo_root: str,
    slug: str,
    *,
    summary: Optional[str] = None,
    agent: Optional[str] = None,
    today: Optional[str] = None,
    tx: Optional["transaction.FileTransaction"] = None,
    issue: Optional[Dict[str, Any]] = None,
    issue_content: Optional[str] = None,
    session_log_path: Optional[str] = None,
    dest_file: Optional[str] = None,
    is_wrap: bool = False,
    entry_type: Optional[str] = None,
    issue_key: Optional[str] = None,
) -> int:
    """Append or update a typed history entry in .along/HISTORY.md.

    Guarantees idempotency per slug: legacy lines are never rewritten, while
    typed lines are preserved on summary-less wrap and updated on explicit calls.
    """
    clean_type, clean_slug = entities.parse_key(slug)
    today = today or entities.today_iso()
    effective_agent = agent or entities.detect_agent()
    sdir = repo.state_dir(repo_root)
    history_file = os.path.join(sdir, "HISTORY.md")
    if not os.path.isfile(history_file):
        print(f"[Error] HISTORY.md not found at {history_file}", file=sys.stderr)
        return 1

    lookup = issue_key or slug
    issue = issue or entities.find_issue_by_slug(repo_root, lookup)
    if not issue:
        print(
            f"[Error] A HISTORY entry needs an existing issue: '{lookup}' was not found "
            f"(run 'along issue find {lookup}').",
            file=sys.stderr,
        )
        return 2

    if not issue_content and os.path.isfile(issue.get("file_path", "")):
        try:
            issue_content = textio.read_text(issue["file_path"])
        except OSError:
            issue_content = ""

    effective_summary, is_fallback = resolve_history_summary(
        summary, issue, issue_content or "", clean_slug, log_path=session_log_path
    )

    year = today.split("-")[0]
    session_file = session_log_path or os.path.join(sdir, "SESSIONS", year, f"{today}--{clean_slug}.md")
    if os.path.isfile(session_file):
        link = f"[Session Log](./SESSIONS/{year}/{os.path.basename(session_file)})"
    elif dest_file and os.path.isfile(dest_file):
        rel_done = repo.safe_relpath(dest_file, sdir).replace("\\", "/")
        link = f"[{issue.get('type', 'issue')}](./{rel_done})"
    elif os.path.isfile(issue.get("file_path", "")):
        rel_path = repo.safe_relpath(issue["file_path"], sdir).replace("\\", "/")
        link = f"[{issue.get('type', 'issue')}](./{rel_path})"
    else:
        link = f"[Session Log](./SESSIONS/{year}/{today}--{clean_slug}.md)"

    key = entities.canonical_key(issue["type"], issue["slug"])
    try:
        htype = history.resolve_entry_type(issue.get("type"), entry_type)
        rendered = history.render_line(today, clean_slug, htype, key, effective_agent, effective_summary, link)
    except history.HistoryEntryError as exc:
        print(f"[Error] {exc.message}", file=sys.stderr)
        return 2
    history_line = rendered + "\n"

    hist_raw = textio.read_text(history_file)
    lines = hist_raw.splitlines()
    typed_idx = -1
    legacy_hit = False
    for idx, l in enumerate(lines):
        parsed_entry = history.parse_line(l)
        if parsed_entry and parsed_entry.slug == clean_slug:
            if parsed_entry.typed:
                if typed_idx == -1:
                    typed_idx = idx
            else:
                legacy_hit = True

    if tx:
        tx.protect(history_file)

    if typed_idx != -1:
        if is_wrap and not summary:
            print(f"-> Entry for '{clean_slug}' already exists in HISTORY.md; skipping duplicate append.")
            return 0
        lines[typed_idx] = rendered
        new_content = "\n".join(lines).rstrip("\n") + "\n"
        textio.write_text(history_file, new_content, newline="\n")
        print(f"-> Updated history entry for '{clean_slug}' in {repo.safe_relpath(history_file, repo_root)}")
        return 0

    if legacy_hit:
        if is_wrap and not summary:
            print(f"-> Entry for '{clean_slug}' already exists in HISTORY.md; skipping duplicate append.")
            return 0
        if not hist_raw.endswith("\n"):
            hist_raw += "\n"
        hist_raw += history_line
        textio.write_text(history_file, hist_raw, newline="\n")
        print(f"-> Appended a typed history entry for '{clean_slug}'; the legacy line stays as written.")
        return 0

    if not hist_raw.endswith("\n"):
        hist_raw += "\n"
    hist_raw += history_line
    textio.write_text(history_file, hist_raw, newline="\n")
    print(f"-> Appended history entry to {repo.safe_relpath(history_file, repo_root)}")
    if is_wrap and is_fallback:
        print("-> [Notice] No --summary provided; generated HISTORY entry from issue title.")
        print("   To specify a custom summary next time, pass --summary \"<summary>\".")
        print(f"   Or update it with: along history append {clean_slug} \"<summary>\"")
    return 0


def tick_issue_phase(content: str, phase_name: str) -> Tuple[str, bool]:
    """Tick - [ ] <phase_name> to - [x] <phase_name> in the issue body markdown."""
    trimmed = phase_name.strip()
    direct_pattern = re.compile(
        r"^(?P<prefix>\s*-\s*\[)\s*(\]\s*(?:\*\*)?" + re.escape(trimmed) + r"(?:\*\*)?)",
        re.IGNORECASE | re.MULTILINE
    )
    if direct_pattern.search(content):
        return direct_pattern.sub(r"\g<prefix>x\2", content, count=1), True

    prefix_pattern = re.compile(
        r"^(?P<prefix>\s*-\s*\[)\s*(\]\s*(?:\*\*)?(?:Phase\s+\d+[:\s]+)?" + re.escape(trimmed) + r"(?:\*\*)?)",
        re.IGNORECASE | re.MULTILINE
    )
    if prefix_pattern.search(content):
        return prefix_pattern.sub(r"\g<prefix>x\2", content, count=1), True

    return content, False


def _check_webdev_wrap_blockers(repo_root: str, slug: str) -> List[str]:
    """Inspect issue body and latest webdev results for wrap verification gate (REQ-14)."""
    issue = entities.find_issue_by_slug(repo_root, slug)
    if not issue:
        return [f"Issue '{slug}' not found."]

    fpath = issue.get("file_path") or issue.get("path")
    if not fpath or not os.path.isfile(fpath):
        return [f"Issue file for '{slug}' not found."]

    content = textio.read_text(fpath, strict=False)
    block = frontmatter.split(content)
    body = block.body if block else content

    m = re.search(
        r"^##\s+Browser Verification Results\b(.*?)(?=(?:^## |\Z))",
        body,
        re.MULTILINE | re.DOTALL,
    )
    if not m:
        return ["No '## Browser Verification Results' section found in issue. Run 'along webdev run ... --issue <slug>'."]

    sec_text = m.group(1).strip()
    if not sec_text or "No checks executed" in sec_text:
        return ["Browser verification results section is empty or contains no executed checks."]

    table_lines = [ln.strip() for ln in sec_text.splitlines() if ln.strip().startswith("|")]
    if len(table_lines) < 2:
        return ["No results table found under '## Browser Verification Results'."]

    blockers: List[str] = []
    for line in table_lines[2:]:
        cols = [c.strip() for c in line.split("|")[1:-1]]
        if len(cols) < 5:
            continue
        chk_name = cols[0]
        vp = cols[2] if len(cols) > 2 else ""
        theme = cols[3] if len(cols) > 3 else ""
        status_col = cols[4] if len(cols) > 4 else ""
        reason_col = cols[5] if len(cols) > 5 else ""

        clean_status = status_col.replace("*", "").replace("`", "").strip().upper()

        if "FAIL" in clean_status:
            blockers.append(f"Check {chk_name} ({vp}/{theme}) failed: {reason_col or 'unknown failure'}")
        elif "NOT RUN" in clean_status:
            clean_reason = reason_col.replace("*", "").replace("`", "").strip()
            if not clean_reason.startswith("platform-limit:") and not clean_reason.startswith("limit:"):
                blockers.append(
                    f"Check {chk_name} ({vp}/{theme}) was NOT RUN without an approved platform limit substitute (reason: {clean_reason or 'unspecified'})"
                )

    return blockers


def _wrap_typography_findings(
    repo_root: str,
    slug: str,
    src_file: str,
    summary: Optional[str],
) -> List[Tuple[str, List[Tuple[int, int, str]]]]:
    """Collect banned typography findings in all wrap inputs and rendered blackboard output."""
    found: List[Tuple[str, List[Tuple[int, int, str]]]] = []
    candidates: List[Tuple[str, str]] = []

    if src_file and os.path.isfile(src_file):
        candidates.append((repo.safe_relpath(src_file, repo_root), src_file))

    plan_file = session.plan_path(repo_root, slug)
    if plan_file and os.path.isfile(plan_file):
        candidates.append((repo.safe_relpath(plan_file, repo_root), plan_file))

    sdir = session.get_session_dir(repo_root, slug)
    if os.path.isdir(sdir):
        for name in ("research.md", "notes.md", "execution_trace.md", "handoff.md", "blackboard.json", "plan.md"):
            path = os.path.join(sdir, name)
            if os.path.isfile(path):
                candidates.append((repo.safe_relpath(path, repo_root), path))
        for sub in ("reviews", "questions"):
            subdir = os.path.join(sdir, sub)
            if os.path.isdir(subdir):
                for entry in sorted(os.listdir(subdir)):
                    path = os.path.join(subdir, entry)
                    if os.path.isfile(path):
                        candidates.append((repo.safe_relpath(path, repo_root), path))

    seen_paths = set()
    for label, path in candidates:
        real = os.path.realpath(path)
        if real in seen_paths:
            continue
        seen_paths.add(real)
        try:
            text = textio.read_text(path, strict=True)
        except (OSError, UnicodeDecodeError) as exc:
            found.append((f"{label} ({exc})", [(1, 1, "unreadable UTF-8")]))
            continue
        hits = typography.findings(text)
        if hits:
            found.append((label, hits))

    if summary:
        sum_hits = typography.findings(summary)
        if sum_hits:
            found.append(("--summary", sum_hits))

    rendered = session.render_blackboard_markdown(repo_root, slug)
    if rendered:
        ren_hits = typography.findings(rendered)
        if ren_hits and not found:
            found.append((f"rendered blackboard for '{slug}'", ren_hits))

    return found


def _format_typography_findings(
    findings_by_source: Sequence[Tuple[str, List[Tuple[int, int, str]]]],
) -> str:
    """Format per-file typography findings without mutating inputs."""
    from collections import Counter

    lines: List[str] = []
    for label, hits in findings_by_source:
        counts = Counter(
            ch if ch == "unreadable UTF-8" else typography.name_of(ch)
            for _line, _col, ch in hits
        )
        summary_parts = ", ".join(f"{n} {name}" for name, n in counts.items())
        line_nums = sorted({ln for ln, _col, _ch in hits})
        if len(line_nums) == 1:
            loc = f"line {line_nums[0]}"
        else:
            shown = ", ".join(str(x) for x in line_nums[:5])
            loc = f"lines {shown}" + (f", +{len(line_nums) - 5} more" if len(line_nums) > 5 else "")
        lines.append(f"  {label}: {summary_parts} ({loc})")
    return "\n".join(lines)


def execute_wrap(
    repo_root: str,
    slug: str,
    status: str = "done",
    summary: Optional[str] = None,
    dry_run: bool = False,
    no_verify: bool = False,
    agent: Optional[str] = None,
    decisions: Optional[List[str]] = None,
    force_reason: Optional[str] = None,
    guard_bypass: bool = False,
    bypass_reason: Optional[str] = None,
    no_commit: bool = False,
    keep_open: bool = False,
    phase: Optional[str] = None,
    allow_new_root: bool = False,
    history_type: Optional[str] = None,
) -> int:
    """Execute automated session and issue wrap-up.

    `guard_bypass` (set by the `along wrap` CLI) holds `no_verify` and a used
    `force_reason` to `alongkit.bypass`: a reason, the user's reply after the failure, and a
    record. Internal callers (closeout, after its own test run) leave it off.
    [feat--gate-friction-and-bypass-accountability] REQ-3

    `decisions` is the answer to "were architectural decisions made?": a list of ADR keys,
    or [] for an explicit no. When given, the session log for today is written (or
    extended) with the blackboard record before the purge. A role-based blackboard with
    open steps or missing reviews blocks the wrap unless `force_reason` says why.
    See [feat--wrap-session-log-from-blackboard] and [feat--along-team-step-enforcement].

    1. Pre-flight test gate: executes repository automated tests unless no_verify.
    2. Working tree audit: a truncated tracked file or an empty session-edited file aborts;
       other empty files only warn.
    3. Issue finalization: updates YAML front-matter (status, updated, completed),
       rewrites sibling markdown links, and relocates to .along/ISSUES/done/.
    4. Projection recompilation: recompiles .along/ISSUES.md and Knowledge Base.
    5. Session log: the blackboard record (refused while plan.md is the scaffold, unless
       `force_reason`).
    6. History append: appends formatted entry to .along/HISTORY.md when summary is provided.
    7. Session blackboard purge, after the transaction committed: deletes .along/.session/<slug>/.

    All disk mutations are protected by FileTransaction for byte-exact rollback on failure.
    """
    primary = worktree.primary_of(repo_root)
    if primary is not None:
        wt_top = worktree._find_git_top(repo_root)
        wt_slug = os.path.basename(wt_top) if wt_top else entities.parse_key(slug)[1]
        print(
            f"[Error] Wrap must run in the primary repository, not inside the worktree of '{wt_slug}'.\n"
            f"  Primary repository: {primary}\n"
            f"  From there: along worktree merge {wt_slug}  ->  /along-commit (refs #{wt_slug})  ->  along wrap {wt_slug}",
            file=sys.stderr,
        )
        return 2

    clean_type, clean_slug = entities.parse_key(slug)
    issue = entities.find_issue_by_slug(repo_root, slug)
    if not issue:
        print(f"[Error] Issue '{slug}' not found in .along/ISSUES/.", file=sys.stderr)
        return 1

    if keep_open or phase:
        keep_open = True
        status = "in-progress"
    elif status not in entities.CLOSED_ISSUE_STATUSES:
        print(
            f"[Error] Invalid closing status '{status}'. "
            f"Allowed statuses: {', '.join(entities.CLOSED_ISSUE_STATUSES)}",
            file=sys.stderr,
        )
        return 1

    try:
        resolved_history_type = history.resolve_entry_type(issue.get("type"), history_type)
    except history.HistoryEntryError as exc:
        print(f"[Error] {exc.message}", file=sys.stderr)
        return 2

    src_file = issue["file_path"]
    is_already_done = issue.get("done", False) or archive.is_archived_path(src_file)

    # Every check runs before the first write (plan -> validate -> apply); forced checks are
    # recorded inside the transaction. [bug--wrap-not-transactional]
    forced: List[str] = []
    forced_close = ""  # reason written to the closed issue when unchecked criteria were forced
    from . import bypass
    # One grant per wrap: every check --force-reason passes reads it, so the bypass is
    # authorised and recorded once (REQ-3 of [debt--unify-lifecycle-decisions]).
    grant = decide.bypass_for(repo_root, bypass.WRAP_CHECKS, force_reason, slug=clean_slug,
                              guarded=guard_bypass, dry_run=dry_run)

    def _check_failed() -> None:
        grant.failed()

    def _force_allowed() -> bool:
        """A check is about to be forced: the CLI holds --force-reason to the bypass rules once."""
        return grant.use()

    if guard_bypass and no_verify and not dry_run:
        if not bypass.guard(repo_root, bypass.TESTS, bypass_reason or force_reason, slug=clean_slug):
            return 2

    # The installed engine lags behind this repository's own engine: no ticket closes on it.
    # [debt--installed-engine-drift] REQ-2
    from . import enginefit
    lagging = enginefit.lagging_copy_refusal(repo_root, "Wrap", force_reason, slug=clean_slug,
                                             guarded=guard_bypass, dry_run=dry_run)
    if lagging:
        print(f"[Error] {lagging}", file=sys.stderr)
        return 2

    # 0. along-team step discipline
    problems = session.completion_problems(repo_root, clean_slug)
    if problems and not force_reason:
        _check_failed()
        print(f"[Error] Wrap aborted: role-based blackboard '{clean_slug}' is not complete:\n"
              + "\n".join(f"  - {p}" for p in problems)
              + "\n  Finish the steps with reviews/step-N.md, or pass --force-reason \"...\".", file=sys.stderr)
        return 2
    if problems and not _force_allowed():
        return 2
    if problems:
        forced.append(f"Wrapped with open steps ({'; '.join(problems)}): {force_reason}")
    # [bug--session-records-not-captured] REQ-5: a blackboard is never archived without its plan.
    has_blackboard = session.load_state(repo_root, clean_slug) is not None
    delivery = status in entities.DELIVERED_ISSUE_STATUSES and not keep_open
    # [debt--unify-lifecycle-decisions] done is a delivery: a recorded plan approved through a
    # recorded approval, with or without a blackboard (a plan approved ahead counts).
    close_plan = decide.plan_approval(repo_root, clean_slug, decide.PURPOSE_CLOSE) if delivery else None
    if close_plan is not None and not close_plan.ok:
        if not force_reason:
            _check_failed()
            print(f"[Error] Wrap aborted: closing '{clean_slug}' as {status} needs an approved plan: "
                  + "; ".join(close_plan.reasons) + ".\n"
                  f"  Write the plan into .along/ISSUES/<key>/plan.md ('along plan draft {clean_slug}'), show it "
                  f"to the user and run 'along plan approve {clean_slug}' after their yes; or close without "
                  "delivery (--status superseded|duplicate|cancelled); or pass --force-reason \"...\".",
                  file=sys.stderr)
            return 2
        if not _force_allowed():
            return 2
        if not session.plan_recorded(repo_root, clean_slug):
            forced.append(f"Wrapped without a recorded plan: {force_reason}")
        else:
            plan_state = session.plan_status(repo_root, clean_slug) or "none"
            forced.append(f"Wrapped with an unapproved plan (plan_status: {plan_state}): {force_reason}")
    if close_plan is None and has_blackboard and not session.plan_recorded(repo_root, clean_slug):
        if not force_reason:
            _check_failed()
            print(f"[Error] Wrap aborted: no plan recorded for '{clean_slug}' (.along/ISSUES/<key>/plan.md "
                  "is missing or still the scaffold).\n"
                  f"  Write the plan directly into .along/ISSUES/<key>/plan.md ('along plan draft {clean_slug}' -> "
                  f"'along plan approve {clean_slug}'), or pass --force-reason \"...\".", file=sys.stderr)
            return 2
        if not _force_allowed():
            return 2
        forced.append(f"Wrapped without a recorded plan: {force_reason}")
    # [bug--wrap-ignores-plan-approval] the approval half of the close decision above.

    # [feat--worktree-lifecycle-hardening]
    wt_blockers = worktree.close_blockers(repo_root, clean_slug)
    if wt_blockers and not force_reason:
        _check_failed()
        print("[Error] Wrap aborted: the issue's worktree holds work not in this branch:\n"
              + "\n".join(f"  - {b}" for b in wt_blockers)
              + "\n  Or pass --force-reason \"...\".",
              file=sys.stderr)
        return 2
    if wt_blockers and not _force_allowed():
        return 2
    if wt_blockers:
        forced.append(f"Wrapped with unmerged worktree ({'; '.join(wt_blockers)}): {force_reason}")

    # [feat--anti-silent-fallback-gate]: a denied tool call is redone or disclosed to the user.
    denial_reasons = session.denial_blockers(repo_root, clean_slug) \
        if has_blackboard and status in entities.DELIVERED_ISSUE_STATUSES else []
    if denial_reasons:
        if not force_reason:
            _check_failed()
            print(f"[Error] Wrap aborted: gate denials of '{clean_slug}' are not settled:\n"
                  + "\n".join(f"  - {r}" for r in denial_reasons)
                  + f"\n  See 'along gates denials --issue {clean_slug}'. Settle each with {session.DENIAL_SETTLE_HINT}, "
                  "or pass --force-reason \"...\".", file=sys.stderr)
            return 2
        if not _force_allowed():
            return 2
        forced.append(f"Wrapped with unsettled gate denials ({'; '.join(denial_reasons)}): {force_reason}")

    if has_blackboard:
        unrecorded = session.unrecorded_files(repo_root, clean_slug)
        if unrecorded:
            print(
                f"[Error] Wrap aborted: blackboard '{clean_slug}' contains unknown non-scaffold file(s):\n"
                + "\n".join(f"  - {f}" for f in unrecorded)
                + "\n  Remove or record these files before wrapping.",
                file=sys.stderr,
            )
            return 2

    if guard_bypass and not no_commit and not allow_new_root:
        top = closeout.git_top(repo_root)
        if top:
            changes = closeout.git_changes(repo_root)
            changed_keys = {closeout.path_key(p): p for p in changes}
            attr_map = session.attributed_files(repo_root, clean_slug)
            dirty_attr = closeout.resolve_attributed_paths(repo_root, top, attr_map, changed_keys)
            new_roots = new_root_entries(repo_root, dirty_attr)
            if new_roots:
                roots_str = ", ".join(new_roots)
                if dry_run:
                    print(f"[Notice] Would introduce new top-level root entry/entries not in HEAD: {roots_str} (pass --allow-new-root to confirm).")
                else:
                    print(
                        f"[Error] Wrap blocked: this session introduces new top-level root entry/entries not in HEAD: {roots_str}.\n"
                        "  Move files into an existing directory, or re-run with --allow-new-root if the new root entry is intentional.",
                        file=sys.stderr,
                    )
                    return 2

    # Verify that issue acceptance criteria checklist items are completed and issue is not a stub
    src_content = textio.read_text(src_file, strict=False)
    if status in entities.DELIVERED_ISSUE_STATUSES:
        completion = decide.issue_completion(src_content, status)
        comp_ok, comp_reasons = completion.ok, list(completion.reasons)
        if not comp_ok:
            if not force_reason:
                _check_failed()
                print(
                    f"[Error] Wrap aborted: issue '{clean_slug}' failed completion validation:\n"
                    + "\n".join(f"  - {r}" for r in comp_reasons)
                    + "\n  Complete all checklist items, remove placeholders, or pass --force-reason \"...\".",
                    file=sys.stderr,
                )
                return 2
            if not completion.waivable:
                # Only unchecked items can be forced: the commit gate re-checks the rest
                # [bug--wrap-force-commit-silent-fail].
                _check_failed()
                print(
                    f"[Error] Wrap aborted: issue '{clean_slug}' failed completion validation in a way "
                    "--force-reason cannot cover (only unchecked checklist items can be forced):\n"
                    + "\n".join(f"  - {r}" for r in comp_reasons)
                    + "\n  Fill in the issue (requirements, concrete acceptance criteria), then retry.",
                    file=sys.stderr,
                )
                return 2
            if not _force_allowed():
                return 2
            forced_close = force_reason
            forced.append(f"Wrapped with uncompleted issue criteria ({'; '.join(comp_reasons)}): {force_reason}")


    # Verify that living plan checklist items are completed
    if has_blackboard and status in entities.DELIVERED_ISSUE_STATUSES:
        plan_text = session.read_plan(repo_root, clean_slug)
        plan_unchecked = markdown.extract_unchecked_checklist_items(plan_text)
        if plan_unchecked:
            if not force_reason:
                _check_failed()
                print(
                    f"[Error] Wrap aborted: living plan for '{clean_slug}' has {len(plan_unchecked)} uncompleted checklist item(s) (- [ ]):\n"
                    + "\n".join(f"  - [ ] {item}" for item in plan_unchecked)
                    + "\n  Complete all checklist items, or pass --force-reason \"...\".",
                    file=sys.stderr,
                )
                return 2
            if not _force_allowed():
                return 2
            forced.append(f"Wrapped with open plan checklist items: {force_reason}")

    # [feat--along-webdev-runner] REQ-14: webdev verification wrap gate
    eff_policy = verify.load_effective_policy(repo_root, clean_slug)
    if eff_policy and "webdev" in (eff_policy.checks or []):
        webdev_blockers = _check_webdev_wrap_blockers(repo_root, clean_slug)
        if webdev_blockers:
            if not force_reason:
                _check_failed()
                print(
                    f"[Error] Wrap aborted: webdev verification required by policy for '{clean_slug}':\n"
                    + "\n".join(f"  - {b}" for b in webdev_blockers)
                    + "\n  Run 'along webdev run ... --issue <slug>', fix failing checks, or pass --force-reason \"...\".",
                    file=sys.stderr,
                )
                return 2
            if not _force_allowed():
                return 2
            forced.append(f"Wrapped with unverified webdev checks ({'; '.join(webdev_blockers)}): {force_reason}")

    # 0. Pre-Flight Typography Gate (validate blackboard/wrap inputs & repo before mutations)
    if not dry_run:
        wrap_typo = _wrap_typography_findings(repo_root, clean_slug, src_file, summary)
        if wrap_typo:
            print(
                "[Error] Wrap aborted: banned typography found in wrap inputs:\n"
                + _format_typography_findings(wrap_typo)
                + "\n  Clean the typography before wrapping. Nothing was changed.",
                file=sys.stderr,
            )
            return 1
        if not no_commit and not no_verify:
            if not gates.typography_gate(repo_root, "Wrap Quality Gate"):
                print(
                    "[Error] Wrap aborted: repository contains banned typography that would fail auto-commit. "
                    "Clean the typography (or run 'along sanitize --write') before wrapping. Nothing was changed.",
                    file=sys.stderr,
                )
                return 1

    # 1. Pre-Flight Test Gate
    if not no_verify and not dry_run:
        skip_tests = False
        combined_changes = set(affected_files(repo_root, repo_root, clean_slug))
        if combined_changes and verify.docs_only_change(repo_root, list(combined_changes)):
            skip_tests = True

        if skip_tests:
            print("-> [Wrap Quality Gate] Only documentation / Along state changes: tests skipped. tests: skipped (docs-only change)")
        else:
            wt_before = set(repo.working_tree_changes(repo_root) or [])
            tree_before = testruns.tree_hash(repo_root)
            outcome = gates.run_test_gate(
                repo_root,
                label="Wrap Quality Gate",
                slug=clean_slug,
                files=sorted(combined_changes),
            )
            wt_after = set(repo.working_tree_changes(repo_root) or [])
            tree_after = testruns.tree_hash(repo_root)
            if tree_before is not None and tree_after is not None and tree_after != tree_before:
                diff = sorted(wt_after - wt_before)
                paths_str = ", ".join(diff[:10]) if diff else "files already modified"
                print(
                    f"[Warning] Wrap Quality Gate: the test run changed the working tree "
                    f"({paths_str}); add them to .gitignore or ignore_paths in "
                    ".along/rules/gates.yaml, or the pre-commit gate runs the suite again.",
                    file=sys.stderr,
                )
            if outcome not in (gates.TESTS_PASSED, gates.TESTS_SKIPPED):
                if guard_bypass:
                    bypass.record_failure(repo_root, bypass.TESTS)
                print(f"[Error] Wrap aborted: {gates.test_gate_abort_reason(outcome)}. "
                      "Nothing was changed.", file=sys.stderr)
                return 1

    # 2. Working tree zero-byte audit
    if not dry_run:
        corrupt_files, empty_files = gates.zero_byte_working_tree_audit(repo_root)
        if empty_files:
            print("[Warning] Empty file(s) in the working tree, not edited in an agent session "
                  "(not blocking):\n" + "\n".join(f"  - {f}" for f in empty_files), file=sys.stderr)
        if corrupt_files:
            print(
                "[Error] Wrap aborted: 0-byte file(s) detected in working tree:\n"
                + "\n".join(f"  - {f}" for f in corrupt_files),
                file=sys.stderr,
            )
            return 1

    # [gate: entity-reference-integrity] before any write. Closing an issue changes only its
    # status and folder, never its key, so the current graph decides. --force-reason passes
    # it and the reason goes to the session log. [bug--wrap-not-transactional] REQ-1, REQ-3
    if not dry_run and not gates.entity_integrity_gate(repo_root, "Wrap Quality Gate"):
        if not force_reason:
            _check_failed()
            print("[Error] Wrap aborted before any change: the entity graph has new dangling references "
                  "or schema violations. Fix them, or pass --force-reason \"...\".", file=sys.stderr)
            return 1
        if not _force_allowed():
            return 2
        forced.append(f"Wrapped past [gate: entity-reference-integrity]: {force_reason}")

    dest_file = archive.archived_path(repo.state_dir(repo_root), os.path.basename(src_file)[:-3],
                                      entities.today_iso())

    from . import handoff
    from .runner import format_usage_summary
    agg_usage, usage_runs = handoff.aggregate_run_usage(handoff.list_run_records(repo_root, clean_slug))
    usage_line = (
        f"{format_usage_summary(agg_usage)} ({len(usage_runs)} run(s))"
        if agg_usage and usage_runs
        else None
    )

    # 3. Dry-run mode
    if dry_run:
        print(f"-> [Dry-Run] Wrap plan for issue '{slug}':")
        if keep_open:
            print(f"   - Keep open in .along/ISSUES/ (status=in-progress, updated={entities.today_iso()})")
            if phase:
                print(f"   - Tick phase checkbox: '{phase}'")
        elif not is_already_done:
            print(f"   - Relocate {repo.safe_relpath(src_file, repo_root)} -> {repo.safe_relpath(dest_file, repo_root)}")
            print(f"   - Update front-matter: status={status}, completed={entities.today_iso()}, updated={entities.today_iso()}")
        else:
            print(f"   - Issue already in done/: {repo.safe_relpath(src_file, repo_root)}")
        print("   - Recompile .along/ISSUES.md projection board")
        print("   - Synchronize Knowledge Base (docs/INDEX.md)")
        print(f"   - Purge session blackboard: .along/.session/{clean_slug}/")
        if usage_line:
            print(f"   - Token usage summary: {usage_line}")
        try:
            issue_raw = textio.read_text(src_file)
        except OSError:
            issue_raw = ""
        hist_sum, is_fb = resolve_history_summary(summary, issue, issue_raw, clean_slug, log_path=None)
        if summary:
            print(f"   - Append {resolved_history_type} entry to .along/HISTORY.md: {hist_sum}")
        else:
            print(f"   - Append {resolved_history_type} entry to .along/HISTORY.md (auto-generated from issue title): {hist_sum}")
        return 0

    # 4. Transactional execution
    tx = transaction.FileTransaction(repo_root, label=f"wrap-{clean_slug}")
    try:
        today = entities.today_iso()
        content = textio.read_text(src_file)

        if not frontmatter.has_frontmatter(content):
            print(f"[Error] {os.path.basename(src_file)} has no parseable YAML front-matter.", file=sys.stderr)
            return 1

        if keep_open:
            updates = {"status": "in-progress", "updated": today}
            new_content = frontmatter.update(content, updates)
            if phase:
                new_content, ticked = tick_issue_phase(new_content, phase)
                if ticked:
                    print(f"-> Marked phase '{phase}' completed in {repo.safe_relpath(src_file, repo_root)}")
                else:
                    print(f"[Warning] Phase checkbox '- [ ] {phase}' not found in issue body.", file=sys.stderr)
            tx.protect(src_file)
            textio.write_text(src_file, new_content, newline="\n")
            dest_file = src_file
            print(f"-> Updated issue in-progress: {repo.safe_relpath(src_file, repo_root)}")
        elif not is_already_done:
            updates = {"status": status, "updated": today, "completed": today}
            place_after = {"completed": "status"}
            if forced_close:
                # The commit stub gate honours this record [bug--wrap-force-commit-silent-fail].
                updates[entities.FORCED_CLOSE_FIELD] = forced_close
                place_after[entities.FORCED_CLOSE_FIELD] = "completed"
            new_content = frontmatter.update(
                content,
                updates,
                place_after=place_after,
            )
            # The move rebases every relative link of the ticket and its folder to the
            # archive depth (`done/YYYY/MM/`). [debt--done-archive-month-partition]
            dest_file = archive.move_to_archive(repo.state_dir(repo_root), src_file, today,
                                                content=new_content, tx=tx)
            print(f"-> Moved issue to done: {repo.safe_relpath(dest_file, repo_root)}")
        else:
            updates = {"status": status, "updated": today}
            new_content = frontmatter.update(content, updates)
            tx.protect(src_file)
            textio.write_text(src_file, new_content, newline="\n")
            print(f"-> Updated issue in done: {repo.safe_relpath(src_file, repo_root)}")

        # Recompile .along/ISSUES.md
        board_file = os.path.join(repo.state_dir(repo_root), "ISSUES.md")
        tx.protect(board_file)
        board_content = entities.compile_issues_board(repo_root)
        textio.write_text(board_file, board_content, newline="\n")
        print(f"-> Updated {repo.safe_relpath(board_file, repo_root)}")

        # Forced checks go to the blackboard trace (rendered into the session log).
        if forced and has_blackboard:
            tx.protect(os.path.join(session.get_session_dir(repo_root, clean_slug), session.TRACE_FILENAME))
            for note in forced:
                session.append_trace(repo_root, clean_slug, note)

        # Session log with the blackboard record; the blackboard is purged only after the
        # transaction committed [bug--session-records-not-captured].
        log_path: Optional[str] = None
        if decisions is not None or has_blackboard or forced:
            log_path = write_session_record(
                repo_root, tx, clean_slug, today=today, issue=issue, completed=(not keep_open and status == "done"),
                summary=summary, agent=agent, decisions=decisions,
                reason="; ".join(forced) if forced else None,
            )
            print(f"-> Wrote session log: {repo.safe_relpath(log_path, repo_root)}")

        # Append to HISTORY.md (REQ-1, REQ-2)
        history_file = os.path.join(repo.state_dir(repo_root), "HISTORY.md")
        if os.path.isfile(history_file):
            append_history_entry(
                repo_root,
                clean_slug,
                summary=summary,
                agent=agent,
                today=today,
                tx=tx,
                issue=issue,
                issue_content=content,
                session_log_path=log_path,
                dest_file=dest_file,
                is_wrap=True,
                entry_type=resolved_history_type,
            )

        tx.commit()
        # Knowledge Base projections are regenerable and written by a subprocess the
        # transaction cannot undo, so they run after the commit; a failure warns.
        # [bug--wrap-not-transactional] REQ-2
        kb_written: List[str] = []
        top = closeout.git_top(repo_root)
        kb_script = repo.resolve_tool_script("along_kb_sync.py", repo_root)
        if kb_script:
            pre = closeout.content_fingerprint(top, sorted(closeout.git_changes(repo_root))) if top else {}
            kb_cmd = [kb_script, repo_root]
            issue_type = str(issue.get("type", "")).lower()
            issue_tags = [str(t).lower() for t in (issue.get("tags") or [])]
            if issue_type == "docs" or any(t in issue_tags for t in ("cleanup", "refactor", "prune")):
                kb_cmd.extend(["--prune-intent", f"Issue wrap: {clean_slug}"])
            kb_res = proc.run_python(kb_cmd, cwd=repo_root)
            if kb_res.ok:
                print("-> Synchronized Knowledge Base.")
            else:
                print(f"[Warning] Knowledge Base sync failed; run 'along kb-sync':\n{kb_res.stderr or kb_res.stdout}",
                      file=sys.stderr)
            if top:
                post = closeout.content_fingerprint(top, sorted(set(closeout.git_changes(repo_root)) | set(pre)))
                kb_written = [p for p, blob in post.items() if pre.get(p, "absent") != blob and closeout.is_compiled_projection(p, top)]
        # This session keeps a completion token for the commit that follows
        # [bug--commit-blocked-after-wrap].
        attributed_map = session.attributed_files(repo_root, clean_slug)
        if purge_archived(repo_root, clean_slug, complete=not keep_open):
            print(f"-> Purged session blackboard: .along/.session/{clean_slug}")
        if not dry_run and not keep_open:
            wpath = worktree.get_worktree_path(repo_root, clean_slug)
            if os.path.isdir(wpath):
                if wt_blockers:
                    print(f"[Notice] Preserved worktree .along/worktrees/{clean_slug} (wrapped with force).")
                else:
                    try:
                        if worktree.remove_worktree(repo_root, clean_slug):
                            print(f"-> Removed worktree .along/worktrees/{clean_slug}")
                        else:
                            print(f"[Notice] Worktree removal deferred (file locks); run 'along worktree gc' later.")
                    except OSError as exc:
                        print(f"[Notice] Worktree not removed: {exc}. Run 'along worktree remove {clean_slug}'.")
        if no_commit:
            print(f"-> [OK] Successfully wrapped up '{clean_slug}'.")
            if usage_line:
                print(f"-> Token usage: {usage_line}")
            _warn_uncommitted_work(repo_root, clean_slug, attributed_map, dest_file, log_path)
            return 0
        code = _auto_commit_wrapped_work(
            repo_root=repo_root,
            slug=clean_slug,
            attributed_map=attributed_map,
            dest_file=dest_file,
            log_path=log_path,
            issue=issue,
            issue_content=content,
            summary=summary,
            dry_run=dry_run,
            no_verify=no_verify,
            bypass_reason=bypass_reason or force_reason,
            extra_projections=kb_written,
            decisions=decisions,
        )
        if code == 0:
            print(f"-> [OK] Successfully wrapped up '{clean_slug}'.")
            if usage_line:
                print(f"-> Token usage: {usage_line}")
        else:
            print(
                f"[Error] Wrap updated entity state for '{clean_slug}', but auto-commit failed (exit {code}).",
                file=sys.stderr,
            )
        return code

    except (OSError, RuntimeError, ValueError, KeyError, frontmatter.FrontmatterError) as exc:
        print(f"[Error] Wrap failed: {exc}", file=sys.stderr)
        restored = tx.rollback()
        if restored:
            print(f"-> Rolled back {len(restored)} modified file(s):", file=sys.stderr)
            for r in restored:
                print(f"   - {r}", file=sys.stderr)
        return 1
    except Exception:
        tx.rollback()
        raise

