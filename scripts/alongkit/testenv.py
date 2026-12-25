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
- `TestRun`: frozen dataclass describing `(root, along_home, owner, saved_temp)`.
- `RunReport`: frozen dataclass describing `(leftovers, removed)`.
- `start_run(environ=os.environ, seed_home_from=None, seed_files=...)`: create
  or reuse a run root, point `ALONG_HOME` and temp vars (`TMP`, `TEMP`, `TMPDIR`,
  `tempfile.tempdir`) inside it, and sweep stale run roots for the owner.
- `finish_run(run)`: collect leftovers under `<root>/tmp`, remove `run.root`,
  and restore saved temp vars when `run.owner` is True; return `RunReport`.
- `sweep_stale_runs(max_age_hours=24, temp_root=None)`: remove aged
  `along-test-run-*` directories in the original system temp dir.
- `legacy_temp_candidates(prefixes, max_age_hours=24, temp_root=None)`: list
  aged legacy suite temp directories (never symlinks, never bare `along`).
- `HOST_ENGINE_ENV_VARS`, `HOST_STUBS`: what `start_run` hides of the host - the variables
  that select an engine, and the programs replaced by a do-nothing stand-in first on `PATH`.
- `write_host_stubs(stub_dir, names=HOST_STUBS)`: write those stand-ins.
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

from dataclasses import dataclass, field
import os
import shutil
import stat
import sys
import tempfile
import time
from typing import Dict, List, MutableMapping, Optional, Sequence

from . import repo

RUN_ROOT_ENV = "ALONG_TEST_RUN_ROOT"
RUN_PREFIX = "along-test-run-"
TEMP_ENV_VARS = ("TMP", "TEMP", "TMPDIR")
#: Host variables that pick an engine or a hook script (an Along container image sets all three).
#: A run that kept them would test the machine's install instead of this checkout.
HOST_ENGINE_ENV_VARS = ("ALONG_ENGINE_DIR", "ALONG_HOOK_SCRIPT", "ALONG_CONTAINER")
#: Host programs the suite must not depend on: each gets a stand-in, first on PATH, that answers
#: every call with exit code 0 and no output. `along doctor` probes `uvx`, which on a real machine
#: needs an installed uv, the network on first use and an answer within seconds.
HOST_STUBS = ("uvx",)
STUB_DIRNAME = "host-stubs"
_ORIG_TEMP_ROOT: Optional[str] = None
_RUN_ENVS: Dict[str, MutableMapping[str, str]] = {}
_RUN_PREV_ORIG_TEMP: Dict[str, Optional[str]] = {}


@dataclass(frozen=True)
class TestRun:
    root: str
    along_home: str
    owner: bool
    saved_temp: Dict[str, Optional[str]] = field(default_factory=dict)


@dataclass(frozen=True)
class RunReport:
    leftovers: List[str]
    removed: bool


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


def _resolve_temp_root(temp_root: Optional[str]) -> str:
    if temp_root is not None:
        return temp_root
    if _ORIG_TEMP_ROOT:
        return _ORIG_TEMP_ROOT
    return tempfile.gettempdir()


def sweep_stale_runs(max_age_hours: float = 24, temp_root: Optional[str] = None) -> int:
    """Remove `along-test-run-*` directories older than `max_age_hours`; return count removed."""
    base = _resolve_temp_root(temp_root)
    if not base or not os.path.isdir(base):
        return 0
    cutoff = time.time() - (max_age_hours * 3600.0)
    active_root = (os.environ.get(RUN_ROOT_ENV) or "").strip()
    removed = 0
    try:
        with os.scandir(base) as entries:
            for entry in entries:
                if not entry.name.startswith(RUN_PREFIX):
                    continue
                if entry.name == "along":
                    continue
                if entry.is_symlink() or os.path.islink(entry.path):
                    continue
                try:
                    if not entry.is_dir(follow_symlinks=False):
                        continue
                    if active_root and repo._same_path(entry.path, active_root):
                        continue
                    if entry.stat(follow_symlinks=False).st_mtime < cutoff:
                        if rmtree_robust(entry.path):
                            removed += 1
                except OSError:
                    continue
    except OSError:
        return removed
    return removed


def legacy_temp_candidates(
    prefixes: Sequence[str],
    max_age_hours: float = 24,
    temp_root: Optional[str] = None,
) -> List[str]:
    """List aged directories matching suite `prefixes`, skipping symlinks and bare `along`."""
    base = _resolve_temp_root(temp_root)
    if not base or not os.path.isdir(base):
        return []
    valid_prefixes = tuple(
        p for p in prefixes
        if p and p.strip() and p.strip() != "along"
    )
    if not valid_prefixes:
        return []
    cutoff = time.time() - (max_age_hours * 3600.0)
    found: List[str] = []
    try:
        with os.scandir(base) as entries:
            for entry in entries:
                if entry.name == "along":
                    continue
                if not any(entry.name.startswith(p) for p in valid_prefixes):
                    continue
                if entry.is_symlink() or os.path.islink(entry.path):
                    continue
                try:
                    if not entry.is_dir(follow_symlinks=False):
                        continue
                    if entry.stat(follow_symlinks=False).st_mtime < cutoff:
                        found.append(os.path.abspath(entry.path))
                except OSError:
                    continue
    except OSError:
        return sorted(found)
    return sorted(found)


def write_host_stubs(stub_dir: str, names: Sequence[str] = HOST_STUBS) -> List[str]:
    """Write a do-nothing stand-in for each program in `names`; return the paths written."""
    os.makedirs(stub_dir, exist_ok=True)
    written: List[str] = []
    for name in names:
        if os.name == "nt":
            path = os.path.join(stub_dir, name + ".cmd")
            body = "@exit /b 0\r\n"
        else:
            path = os.path.join(stub_dir, name)
            body = "#!/bin/sh\nexit 0\n"
        if not os.path.isfile(path):
            with open(path, "w", encoding="ascii", newline="") as handle:
                handle.write(body)
            if os.name != "nt":
                os.chmod(path, 0o755)
        written.append(path)
    return written


def _isolate_from_host(environ: MutableMapping[str, str], root: str) -> None:
    """Drop the host's engine variables and put the stand-ins first on PATH."""
    for key in HOST_ENGINE_ENV_VARS:
        environ.pop(key, None)
    stub_dir = os.path.join(root, STUB_DIRNAME)
    write_host_stubs(stub_dir)
    entries = [e for e in (environ.get("PATH") or "").split(os.pathsep) if e]
    if not entries or not repo._same_path(entries[0], stub_dir):
        entries = [stub_dir] + [e for e in entries if not repo._same_path(e, stub_dir)]
    environ["PATH"] = os.pathsep.join(entries)


def start_run(
    environ: MutableMapping[str, str] = os.environ,
    seed_home_from: Optional[str] = None,
    seed_files: Sequence[str] = ("config.yaml", ".env"),
) -> TestRun:
    """Create or reuse a run root and redirect `ALONG_HOME` and temp vars inside it.

    The run is also cut off from the host: `HOST_ENGINE_ENV_VARS` are removed and a stand-in
    for each of `HOST_STUBS` goes first on `PATH`. `finish_run` puts all of it back.
    """
    global _ORIG_TEMP_ROOT
    saved_temp: Dict[str, Optional[str]] = {
        key: environ.get(key) for key in TEMP_ENV_VARS + HOST_ENGINE_ENV_VARS + ("PATH",)
    }
    saved_temp["tempfile.tempdir"] = tempfile.tempdir

    orig_temp = tempfile.gettempdir()
    inherited = (environ.get(RUN_ROOT_ENV) or "").strip()
    if inherited:
        root = inherited
        owner = False
    else:
        root = tempfile.mkdtemp(prefix=RUN_PREFIX)
        owner = True
        _RUN_ENVS[root] = environ
        _RUN_PREV_ORIG_TEMP[root] = _ORIG_TEMP_ROOT
        if _ORIG_TEMP_ROOT is None:
            _ORIG_TEMP_ROOT = orig_temp

    along_home = os.path.join(root, "along-home")
    os.makedirs(along_home, exist_ok=True)
    tmp_dir = os.path.join(root, "tmp")
    os.makedirs(tmp_dir, exist_ok=True)

    if owner:
        sweep_stale_runs(temp_root=orig_temp)
        if seed_home_from:
            seed_home(along_home, seed_home_from, seed_files)

    environ[RUN_ROOT_ENV] = root
    environ["ALONG_HOME"] = along_home
    for key in TEMP_ENV_VARS:
        environ[key] = tmp_dir
    tempfile.tempdir = tmp_dir
    _isolate_from_host(environ, root)

    hostconfig_mod = sys.modules.get("alongkit.hostconfig")
    if hostconfig_mod is not None:
        clear_fn = getattr(hostconfig_mod, "clear_cache", None)
        if callable(clear_fn):
            clear_fn()

    return TestRun(root=root, along_home=along_home, owner=owner, saved_temp=saved_temp)


def checkout_root() -> str:
    """Return the Along checkout root containing this module."""
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def refuses_repo_write(repo_root: str) -> bool:
    """True when running under `ALONG_TEST_RUN_ROOT` and `repo_root` is this checkout."""
    if not (os.environ.get(RUN_ROOT_ENV) or "").strip():
        return False
    return repo._same_path(repo_root, checkout_root())


def finish_run(run: TestRun) -> RunReport:
    """Collect `<root>/tmp` leftovers, remove `run.root`, and restore temp vars for the owner."""
    global _ORIG_TEMP_ROOT
    if not run.owner:
        return RunReport(leftovers=[], removed=False)

    tmp_dir = os.path.join(run.root, "tmp")
    leftovers: List[str] = []
    if os.path.isdir(tmp_dir):
        try:
            entries = [
                os.path.abspath(os.path.join(tmp_dir, name))
                for name in os.listdir(tmp_dir)
            ]
        except OSError:
            entries = []
        leftovers = sorted(
            entries,
            key=lambda p: (
                0 if os.path.basename(p).startswith("along-test-") else 1,
                os.path.basename(p),
            ),
        )

    try:
        removed = rmtree_robust(run.root)
    finally:
        target_env = _RUN_ENVS.pop(run.root, None)
        if target_env is not None:
            for key in TEMP_ENV_VARS + HOST_ENGINE_ENV_VARS + ("PATH",):
                if key in run.saved_temp:
                    val = run.saved_temp[key]
                    if val is None:
                        target_env.pop(key, None)
                    else:
                        target_env[key] = val
        if "tempfile.tempdir" in run.saved_temp:
            tempfile.tempdir = run.saved_temp["tempfile.tempdir"]
        if run.root in _RUN_PREV_ORIG_TEMP:
            _ORIG_TEMP_ROOT = _RUN_PREV_ORIG_TEMP.pop(run.root)

    return RunReport(leftovers=leftovers, removed=removed)
