#!/usr/bin/env python3
"""
tests/hermetic.py - throwaway repository fixtures for the Along test suite.

The rule this module exists to make cheap: no test may point a writing engine at the
repository that contains it. Three tests used to pass `REPO_ROOT` to `along_dash.py`,
`migrate_protocol.py`, and `along_update.py`. The migration engine rewrites front-matter,
sanitizes typography, and rewrites Markdown links across the whole tree, so running the
suite could edit files a developer was working on: it once turned a newly created
`protocol_version: "2.2.8"` into `protocol_version: 2.2.8` mid-session. A suite that
mutates its own repository cannot be a gate, because "the suite is green" and "the tree is
clean" stop being simultaneously achievable. See `[bug--tests-mutate-working-tree]`.

Every engine invocation therefore targets a fixture built here, and
`tests/test_zz_hermetic_suite.py` proves the suite left the real tree alone.

Reading live repository content is still allowed, and several tests depend on it (the ADR
format guard, the entity-status guard, the typography gate). Those tests must open files
read-only and must not invoke an engine that writes.
"""

from __future__ import annotations

import os
import sys

if not os.environ.get("ALONG_TEST_RUNNER"):
    raise SystemExit(
        "[Error] Tests must not be run directly or via standard test commands (unittest/pytest).\n"
        "To run tests with automatically resolved dependencies, use the official project entry point:\n"
        "    python .along/scripts/test.py"
    )

import atexit
import contextlib
import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from typing import Optional
import unittest
import venv
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from alongkit import bootstrap, testenv, textio
from alongkit.version import CURRENT_PROTOCOL_VERSION

TEST_PREFIX = "along-test-"
rmtree = testenv.rmtree_robust

#: Skips a test that needs the dashboard stack (`dev` group: `actdim-along[dash]`) when the
#: interpreter lacks it, e.g. no `uv` to enter the project environment.
#: See [bug--test-hook-lacks-dashboard-deps].
requires_dashboard_deps = unittest.skipUnless(
    bootstrap.have_deps(("fastapi", "pydantic")),
    "dashboard stack (fastapi, pydantic) not installed; run in the project environment (uv sync)")

BEGIN_MARKER = "<!-- BEGIN ALONG-PROTOCOL root (managed by along-init - do not edit by hand) -->"
END_MARKER = "<!-- END ALONG-PROTOCOL -->"

#: A fixture issue that satisfies the front-matter schema in AGENTS.md, so the entity
#: graph validator in the migration engine has something real to parse.
FIXTURE_ISSUE = """---
protocol: along
protocol_version: "{version}"
slug: fixture-sample-task
type: task
status: open
priority: medium
created: 2026-09-01
updated: 2026-09-01
agent: test-suite
tags: [fixture]
---

# Fixture sample task

A single well-formed entity, so an engine walking `.along/ISSUES/` is not walking an
empty directory.

## Acceptance Criteria
- [x] Fixture acceptance criterion satisfied
"""

FIXTURE_TOPIC = """---
protocol: along
protocol_version: "{version}"
slug: topic--architecture
title: Architecture
type: architecture
created: 2026-09-01
updated: 2026-09-01
tags: [architecture]
---

# Architecture

The fixture Knowledge Base article. Present so that link rewriting and index compilation
have a real target to resolve against.
"""

FIXTURE_ISSUES_BOARD = (
    "# Active Issues\n\n"
    "## Active\n"
    "- [ ] `(task)` fixture-sample-task\n\n"
    "## Backlog\n\n"
    "## Done (recent)\n"
)

FIXTURE_DECISIONS = (
    "# Architectural Decisions\n\n"
    "## ADR-2026-09-01--fixture-decision - Fixture decision\n\n"
    "- Date: 2026-09-01\n"
    "- Status: accepted\n"
    "- Context: The fixture needs exactly one parseable ADR.\n"
    "- Decision: Keep exactly one.\n"
    "- Consequences: None.\n"
)


def to_short_path(path: str) -> str:
    """Return 8.3 short path representation on Windows, or original path on other platforms.

    Used by fixtures to simulate Windows CI runner environments (such as GitHub Actions
    `RUNNER~1` paths) on local developer machines.
    """
    if sys.platform != "win32":
        return path
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(500)
        res = ctypes.windll.kernel32.GetShortPathNameW(path, buf, 500)
        if res > 0 and buf.value:
            return buf.value
    except (OSError, ValueError, AttributeError):
        pass
    return path


def _mkdtemp_outside_repo(prefix: str) -> str:
    """Create a temp directory and fail fast if TEMP/TMP resolved inside REPO_ROOT."""
    raw = tempfile.mkdtemp(prefix=prefix)
    real_raw = os.path.realpath(os.path.abspath(raw))
    real_repo = os.path.realpath(os.path.abspath(REPO_ROOT))
    try:
        inside = os.path.commonpath([real_raw, real_repo]) == real_repo
    except ValueError:
        inside = False
    if inside:
        rmtree(raw)
        raise RuntimeError(
            f"Refusing to create test fixture inside REPO_ROOT ({raw}). "
            "Check TEMP/TMP/TMPDIR environment variables."
        )
    return raw


def _clear_hostconfig_cache() -> None:
    hostconfig_mod = sys.modules.get("alongkit.hostconfig")
    if hostconfig_mod is not None:
        clear_fn = getattr(hostconfig_mod, "clear_cache", None)
        if callable(clear_fn):
            clear_fn()


def temp_dir(test: unittest.TestCase, name: str = "") -> str:
    """Create a temp directory under `TEST_PREFIX` and register `addCleanup(rmtree, path)`."""
    prefix = f"{TEST_PREFIX}{name}-" if name else TEST_PREFIX
    path = _mkdtemp_outside_repo(prefix=prefix)
    test.addCleanup(rmtree, path)
    return path


def along_home(test: unittest.TestCase, seed_from: Optional[str] = None) -> str:
    """Create a per-test writable `ALONG_HOME` and restore env and cache on cleanup."""
    path = temp_dir(test, "home")
    if seed_from:
        testenv.seed_home(path, seed_from)
    test.addCleanup(_clear_hostconfig_cache)
    patcher = mock.patch.dict(os.environ, {"ALONG_HOME": path})
    patcher.start()
    test.addCleanup(patcher.stop)
    _clear_hostconfig_cache()
    return path


class HermeticTestCase(unittest.TestCase):
    """Base TestCase exposing `tmp()` and `home()` backed by `temp_dir` / `along_home`."""

    def tmp(self, name: str = "") -> str:
        return temp_dir(self, name)

    def home(self, seed_from: Optional[str] = None) -> str:
        return along_home(self, seed_from)


def closed_issue_path(root: str, key: str) -> str:
    """Where a closed issue lives in the fixture at `root`: its archive place (`done/YYYY/MM/`,
    or legacy flat `done/`), else where closing it today puts it.
    [debt--done-archive-month-partition]"""
    from alongkit import entities
    from alongkit.entities import archive
    state = os.path.join(root, ".along")
    found = archive.locate(state, key)
    if found and archive.is_archived_path(found):
        return found
    return archive.archived_path(state, key, entities.today_iso())


def make_repo_fixture(prefix: str = "along-test-fixture-",
                      protocol_version: str | None = None,
                      with_docs: bool = True,
                      simulate_short_path: bool = True,
                      *,
                      test: Optional[unittest.TestCase] = None) -> str:
    """Create a throwaway repository that looks like a current Along project.

    Returns its path; the caller removes it (or passes `test=self`, or uses `repo_fixture()`).
    Deliberately NOT a git repository: nothing a test runs here should be able to reach
    a real index or history.
    """
    version = protocol_version or CURRENT_PROTOCOL_VERSION
    raw_root = _mkdtemp_outside_repo(prefix=prefix)
    if test is not None:
        test.addCleanup(rmtree, raw_root)
    root = to_short_path(raw_root) if simulate_short_path else raw_root
    put = textio.write_text

    put(os.path.join(root, "AGENTS.md"),
        f"{BEGIN_MARKER}\n"
        f"# ALONG-PROTOCOL v{version}\n\n"
        "Fixture context. Entities live in `.along/`.\n"
        f"{END_MARKER}\n\n"
        "## Project specifics\n\n"
        "- A throwaway fixture repository built by tests/hermetic.py.\n")
    put(os.path.join(root, "CLAUDE.md"), "See @AGENTS.md.\n")
    put(os.path.join(root, "README.md"),
        "# Fixture Project\n\nSee [Index](./docs/INDEX.md).\n")

    along = os.path.join(root, ".along")
    os.makedirs(os.path.join(along, "ISSUES", "done"), exist_ok=True)
    os.makedirs(os.path.join(along, "SESSIONS"), exist_ok=True)
    put(os.path.join(along, "ISSUES", "task--fixture-sample-task.md"),
        FIXTURE_ISSUE.format(version=version))
    put(os.path.join(along, "ISSUES.md"), FIXTURE_ISSUES_BOARD)
    put(os.path.join(along, "DECISIONS.md"), FIXTURE_DECISIONS)
    put(os.path.join(along, "HISTORY.md"), "# History\n\n")
    put(os.path.join(along, "GLOSSARY.md"), "# Glossary\n\n")
    put(os.path.join(along, "VISION.md"), "# Vision\n\nFixture.\n")

    if with_docs:
        docs = os.path.join(root, "docs")
        put(os.path.join(docs, "topic--architecture.md"),
            FIXTURE_TOPIC.format(version=version))
        put(os.path.join(docs, "INDEX.md"),
            "# Knowledge Base Index\n\n- [Architecture](./topic--architecture.md)\n")
    return root


@contextlib.contextmanager
def repo_fixture(prefix: str = "along-test-fixture-",
                 protocol_version: str | None = None,
                 with_docs: bool = True,
                 simulate_short_path: bool = True):
    """`make_repo_fixture` as a context manager that always cleans up."""
    root = make_repo_fixture(prefix=prefix, protocol_version=protocol_version,
                             with_docs=with_docs,
                             simulate_short_path=simulate_short_path)
    try:
        yield root
    finally:
        rmtree(root)


#: Provider-specific overrides that would point an engine back at real user state.
PROVIDER_HOME_VARS = ("CODEX_HOME", "CLAUDE_CONFIG_DIR", "OPENCODE_HOME", "GEMINI_HOME", "PI_CODING_AGENT_DIR")

_ISOLATED_HOME: str | None = None


def isolated_home() -> str:
    """One empty throwaway home directory per test process, removed at exit."""
    global _ISOLATED_HOME
    if _ISOLATED_HOME is None or not os.path.isdir(_ISOLATED_HOME):
        run_root = (os.environ.get(testenv.RUN_ROOT_ENV) or "").strip()
        if run_root and os.path.isdir(run_root):
            raw = tempfile.mkdtemp(prefix="along-home-", dir=run_root)
            _ISOLATED_HOME = to_short_path(raw)
        else:
            raw = _mkdtemp_outside_repo(prefix="along-home-")
            _ISOLATED_HOME = to_short_path(raw)
            atexit.register(rmtree, raw)
    return _ISOLATED_HOME


def isolated_home_env(base: dict | None = None) -> dict:
    """A child environment whose home directory is an empty throwaway directory.

    Engines resolve global skills, manifests, and diagnostics through `~`; a child started
    with this environment cannot read or write the developer's real `~/.claude`,
    `~/.codex`, `~/.gemini`, or `~/.along`, so a result never depends on whether Along is
    installed on the machine running the suite. See [bug--non-hermetic-global-skill-tests].
    """
    env = dict(os.environ if base is None else base)
    home = isolated_home()
    env["HOME"] = home
    env["USERPROFILE"] = home
    env["XDG_CONFIG_HOME"] = os.path.join(home, ".config")
    for var in PROVIDER_HOME_VARS:
        env.pop(var, None)
    return env


def _create_venv(test: unittest.TestCase, name: str) -> str:
    path = temp_dir(test, name)
    venv.EnvBuilder(with_pip=False, symlinks=os.name != "nt").create(path)
    return path


def bare_interpreter(test: unittest.TestCase) -> str:
    """Interpreter of a fresh virtual environment without `ruamel.yaml`.

    The suite itself runs under an interpreter that has the package, so a hook started with
    `sys.executable` never meets the state of an ordinary system Python.
    See [bug--hooks-fail-open-in-subfolders].
    """
    python = bootstrap.venv_python(_create_venv(test, "bare-python"))
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME")}
    probe = subprocess.run([python, "-c", "import ruamel.yaml"], env=env, capture_output=True, timeout=60)
    test.assertIn(b"ModuleNotFoundError", probe.stderr,
                  "the bare interpreter must run and must not have ruamel.yaml")
    return python


def cached_runtime(test: unittest.TestCase) -> str:
    """Stand-in for `~/.along/venv`, built without the network; pass it as `ALONG_VENV`.

    It borrows the suite's own `ruamel.yaml` through a `.pth` file and carries the stamp that
    `bootstrap` checks before it re-executes a hook there.
    """
    import importlib.util

    path = _create_venv(test, "runtime-venv")
    package = importlib.util.find_spec("ruamel.yaml")
    packages_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(package.origin))))
    site_dir = sysconfig.get_path("purelib", "venv", vars={"base": path, "platbase": path})
    textio.write_text(os.path.join(site_dir, "along-suite.pth"), packages_dir + "\n")
    textio.write_text(os.path.join(path, bootstrap._VENV_STAMP),
                      "\n".join(bootstrap.RUNTIME_DEPENDENCIES) + "\n")
    return path


#: What an installer needs from a checkout, and nothing else: no `.along/`, no `.git`,
#: no tests. Keeping the migration step's trigger out of the copy is deliberate - an
#: installer test must not exercise the migration engine as a side effect.
CHECKOUT_CONTENTS = ("skills", "rules", "scripts", "dashboard", "config",
                     "install.sh", "install.ps1", "install.bat")


def make_installer_checkout(prefix: str = "along checkout ") -> str:
    """Copy the parts of this checkout an installer reads into a throwaway directory.

    The installers are run against this copy rather than against `REPO_ROOT`, for the
    same reason every other engine is run against a fixture: an installer is a program
    that writes, and a test that points one at the repository containing it cannot
    prove anything about a clean tree.

    The default prefix contains a space on purpose. `install.ps1` falls back to
    `cmd /c mklink /J` when it cannot create a symlink, and that call used to be
    double-quoted (`""C:\\path""`), which works only while no path contains a space -
    the exact case the fallback exists to serve.
    See `[bug--installer-parity-and-destructive-rules-overwrite]` REQ-5.
    """
    root = _mkdtemp_outside_repo(prefix=prefix)
    for name in CHECKOUT_CONTENTS:
        source = os.path.join(REPO_ROOT, name)
        target = os.path.join(root, name)
        if os.path.isdir(source):
            shutil.copytree(source, target,
                            ignore=shutil.ignore_patterns("__pycache__"))
        elif os.path.isfile(source):
            shutil.copy2(source, target)
    return root


@contextlib.contextmanager
def installer_checkout(prefix: str = "along checkout "):
    """`make_installer_checkout` as a context manager that always cleans up."""
    root = make_installer_checkout(prefix=prefix)
    try:
        yield root
    finally:
        rmtree(root)
