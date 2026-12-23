"""
tests/conftest.py - Pytest configuration and environment bridge for Along test suite.

Satisfies the ALONG_TEST_RUNNER guard for Pytest and IDE test explorers while
ensuring repository roots and scripts are in sys.path.
"""

from __future__ import annotations

import os
import sys

# Ensure runner environment flag is set during conftest evaluation
os.environ["ALONG_TEST_RUNNER"] = "pytest"

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS_DIR = os.path.join(REPO_ROOT, "tests")
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")

for p in (REPO_ROOT, TESTS_DIR, SCRIPTS_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

#: Agent runtime CLIs and a global Along: CI has none of them, so the suite must not find them on a
#: developer machine either, or a test that silently needs one stays green only locally.
#: [bug--ci-python-docker-tests-red]
HOST_ONLY_BINARIES = (
    "along", "claude", "codex", "opencode", "pi", "dsh", "antigravity", "agy", "antigravity-ide",
)
#: Opt-out for live runs that need the real CLIs (ALONG_LIVE_LLM_TESTS) or a manual debug session.
KEEP_RUNTIMES_ENV = "ALONG_TEST_KEEP_RUNTIMES"


def strip_host_only_binaries(path_value: str, keep_dirs: tuple = ()) -> str:
    """PATH without the directories that hold a HOST_ONLY_BINARIES executable.

    Directories in `keep_dirs` (the interpreter's, git's) stay even if one of those CLIs sits
    next to them.
    """
    import shutil

    keep = {os.path.normcase(os.path.abspath(d)) for d in keep_dirs if d}
    kept = []
    for entry in path_value.split(os.pathsep):
        if not entry:
            continue
        norm = os.path.normcase(os.path.abspath(entry))
        if norm not in keep and any(shutil.which(name, path=entry) for name in HOST_ONLY_BINARIES):
            continue
        kept.append(entry)
    return os.pathsep.join(kept)


def _hide_host_only_binaries() -> None:
    if os.environ.get(KEEP_RUNTIMES_ENV) or os.environ.get("ALONG_LIVE_LLM_TESTS"):
        return
    import shutil

    git = shutil.which("git")
    keep_dirs = (os.path.dirname(sys.executable), os.path.dirname(git) if git else "")
    os.environ["PATH"] = strip_host_only_binaries(os.environ.get("PATH", ""), keep_dirs)


def pytest_configure(config):
    """Pytest configuration hook executed before test discovery and import."""
    os.environ["ALONG_TEST_RUNNER"] = "pytest"
    for p in (REPO_ROOT, TESTS_DIR, SCRIPTS_DIR):
        if p not in sys.path:
            sys.path.insert(0, p)

    # Clear active agent session variables so tests remain hermetic
    from alongkit import session, testenv
    for var in session.SESSION_ENV_VARS:
        os.environ.pop(var, None)
    _hide_host_only_binaries()

    if not (os.environ.get(testenv.RUN_ROOT_ENV) or "").strip():
        run = testenv.start_run()
        config.add_cleanup(lambda: testenv.finish_run(run))


def pytest_collection_modifyitems(config, items):
    """Mark integration tests from registry and deselect hermetic meta-test under xdist."""
    import pytest
    from _integration import INTEGRATION_MODULES, INTEGRATION_TESTS

    is_xdist = bool(os.environ.get("PYTEST_XDIST_WORKER"))
    selected = []
    deselected = []

    for item in items:
        mod_name = getattr(item.module, "__name__", "")
        if mod_name.startswith("tests."):
            mod_name = mod_name[len("tests."):]
        file_stem = os.path.splitext(os.path.basename(str(item.fspath)))[0]

        if is_xdist and (file_stem == "test_zz_hermetic_suite" or mod_name == "test_zz_hermetic_suite"):
            deselected.append(item)
            continue

        selected.append(item)

        dotted_nodeid = item.nodeid.replace("\\", "/")
        if dotted_nodeid.startswith("tests/"):
            dotted_nodeid = dotted_nodeid[len("tests/"):]
        dotted_nodeid = dotted_nodeid.replace(".py::", ".").replace("::", ".")

        if (
            file_stem in INTEGRATION_MODULES
            or mod_name in INTEGRATION_MODULES
            or item.nodeid in INTEGRATION_TESTS
            or dotted_nodeid in INTEGRATION_TESTS
        ):
            item.add_marker(pytest.mark.integration)

    if deselected:
        config.hook.pytest_deselected(items=deselected)
        items[:] = selected
