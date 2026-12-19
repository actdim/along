#!/usr/bin/env python3
"""
alongkit.testenv - Shared run-scoped hermetic environment for Along tests.

Provides a single run root (`ALONG_TEST_RUN_ROOT`) containing a writable,
isolated `along-home` (`ALONG_HOME`) so test runs never read or write the
developer's real `~/.along`. Child processes (including `bootstrap.ensure_project_env`
re-execs and pytest-xdist workers) inherit `ALONG_TEST_RUN_ROOT` and reuse the
same run root with `owner=False`.

Public API:
- `RUN_ROOT_ENV`: env var carrying the run root path across child processes.
- `RUN_PREFIX`: directory name prefix created under the system temp dir.
- `TestRun`: frozen dataclass describing `(root, along_home, owner)`.
- `start_run(environ=os.environ, seed_home_from=None, seed_files=...)`: create
  or reuse a run root and point `ALONG_HOME` inside it.
- `finish_run(run)`: remove `run.root` when `run.owner` is True; return any
  paths that could not be removed.
- `seed_home(along_home, source_dir, files=...)`: copy-only helper for seeding
  config files into the writable temp home without touching `source_dir`.
- `rmtree_robust(path, retries=5, delay=0.2)`: cross-platform removal that
  clears read-only bits (e.g. `.git/objects`) and retries transient locks.
"""

from __future__ import annotations

if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: python .along/scripts/test.py"
    )

from dataclasses import dataclass
import os
import shutil
import stat
import sys
import tempfile
import time
from typing import List, MutableMapping, Optional, Sequence

from . import repo

RUN_ROOT_ENV = "ALONG_TEST_RUN_ROOT"
RUN_PREFIX = "along-test-run-"


@dataclass(frozen=True)
class TestRun:
    root: str
    along_home: str
    owner: bool


def _make_writable_and_retry(func, target: str) -> None:
    try:
        try:
            mode = os.lstat(target).st_mode
            if stat.S_ISDIR(mode):
                os.chmod(target, mode | stat.S_IRUSR | stat.S_IWUSR | stat.S_IXUSR)
            else:
                os.chmod(target, mode | stat.S_IWRITE | stat.S_IREAD)
        except OSError:
            os.chmod(target, stat.S_IWRITE)
        func(target)
    except OSError:
        # Leave the entry for the outer retry loop to handle transient locks.
        return


def rmtree_robust(path: str, retries: int = 5, delay: float = 0.2) -> bool:
    """Remove a directory tree or file, clearing read-only bits and retrying locks."""
    if not os.path.exists(path) and not os.path.islink(path):
        return True

    def _on_exc(func, target, _exc):
        _make_writable_and_retry(func, target)

    def _on_error(func, target, _exc_info):
        _make_writable_and_retry(func, target)

    attempts = max(1, retries + 1)
    for attempt in range(attempts):
        if not os.path.exists(path) and not os.path.islink(path):
            return True
        try:
            if os.path.isfile(path) or os.path.islink(path):
                try:
                    os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
                except OSError:
                    pass
                os.unlink(path)
            elif sys.version_info >= (3, 12):
                shutil.rmtree(path, onexc=_on_exc)
            else:
                shutil.rmtree(path, onerror=_on_error)
        except OSError:
            pass
        if not os.path.exists(path) and not os.path.islink(path):
            return True
        if attempt < attempts - 1 and delay > 0:
            time.sleep(delay)

    return not os.path.exists(path) and not os.path.islink(path)


def seed_home(
    along_home: str,
    source_dir: str,
    files: Sequence[str] = ("config.yaml", ".env"),
) -> List[str]:
    """Copy listed files from `source_dir` into `along_home` without writing `source_dir`."""
    os.makedirs(along_home, exist_ok=True)
    copied: List[str] = []
    for name in files:
        src = os.path.join(source_dir, name)
        if not os.path.isfile(src):
            continue
        dst = os.path.join(along_home, name)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
        copied.append(dst)
    return copied


def start_run(
    environ: MutableMapping[str, str] = os.environ,
    seed_home_from: Optional[str] = None,
    seed_files: Sequence[str] = ("config.yaml", ".env"),
) -> TestRun:
    """Create or reuse a run root and set `ALONG_TEST_RUN_ROOT` and `ALONG_HOME` in `environ`."""
    inherited = (environ.get(RUN_ROOT_ENV) or "").strip()
    if inherited:
        root = inherited
        owner = False
    else:
        root = tempfile.mkdtemp(prefix=RUN_PREFIX)
        owner = True

    along_home = os.path.join(root, "along-home")
    os.makedirs(along_home, exist_ok=True)

    if seed_home_from and owner:
        seed_home(along_home, seed_home_from, seed_files)

    environ[RUN_ROOT_ENV] = root
    environ["ALONG_HOME"] = along_home

    hostconfig_mod = sys.modules.get("alongkit.hostconfig")
    if hostconfig_mod is not None:
        clear_fn = getattr(hostconfig_mod, "clear_cache", None)
        if callable(clear_fn):
            clear_fn()

    return TestRun(root=root, along_home=along_home, owner=owner)


def checkout_root() -> str:
    """Return the Along checkout root containing this module."""
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def refuses_repo_write(repo_root: str) -> bool:
    """True when running under `ALONG_TEST_RUN_ROOT` and `repo_root` is this checkout."""
    if not (os.environ.get(RUN_ROOT_ENV) or "").strip():
        return False
    return repo._same_path(repo_root, checkout_root())


def finish_run(run: TestRun) -> List[str]:
    """Remove `run.root` when this process owns it; return paths that could not be removed."""
    if not run.owner:
        return []
    if rmtree_robust(run.root):
        return []
    return [run.root]
