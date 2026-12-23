#!/usr/bin/env python3
"""
alongkit.proc - Subprocess execution with fixed encoding conventions.

Every text-capturing subprocess call in Along goes through `run_capture`.

Why this module exists: `subprocess.run(..., text=True)` without `encoding=`
decodes child output with `locale.getpreferredencoding()`. On a Russian Windows
install that is cp1251, on a Chinese one cp936. A single non-ASCII byte then raises
UnicodeDecodeError inside the reader thread, `run` returns `stdout=None` rather than
failing, and the caller crashes later on a confusing secondary error. The defect was
present at 25+ call sites, which is why the convention is enforced here instead of
being remembered per call.
"""


from __future__ import annotations
if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along --help   (or: python scripts/along_exec.py --help)"
    )


import contextlib
import contextvars
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Iterator, List, Optional, Sequence, Union

Command = Union[str, Sequence[str]]

#: Child environment overrides that force UTF-8 on both sides of the pipe.
UTF8_CHILD_ENV: Dict[str, str] = {
    "PYTHONIOENCODING": "utf-8",
    # PEP 540: makes a child CPython use UTF-8 for stdio and the filesystem
    # regardless of the host locale.
    "PYTHONUTF8": "1",
}


class ProcessError(RuntimeError):
    """A captured command failed and the caller asked for `check=True`."""

    def __init__(self, result: "Result"):
        self.result = result
        detail = (result.stderr or result.stdout or "").strip()
        suffix = f": {detail.splitlines()[-1]}" if detail else ""
        super().__init__(f"command failed ({result.returncode}): {result.display}{suffix}")


@dataclass(frozen=True)
class Result:
    """Outcome of a captured command. `stdout` and `stderr` are always strings."""

    cmd: Command
    returncode: int
    stdout: str
    stderr: str
    #: Distilled high-signal summary, set only by `run_capture(distill=True)`.
    #: `stdout` / `stderr` always stay raw.
    observation: Optional[str] = None

    @property
    def ok(self) -> bool:
        return self.returncode == 0

    @property
    def display(self) -> str:
        if isinstance(self.cmd, str):
            return self.cmd
        return " ".join(str(part) for part in self.cmd)

    @property
    def out(self) -> str:
        """Stdout without surrounding whitespace, the usual form for parsing."""
        return self.stdout.strip()

    def lines(self) -> List[str]:
        """Non-empty stdout lines, stripped."""
        return [ln.strip() for ln in self.stdout.splitlines() if ln.strip()]


def child_env(extra: Optional[Dict[str, str]] = None,
              base: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """Environment for a child process, with UTF-8 stdio forced."""
    env = dict(base if base is not None else os.environ)
    env.update(UTF8_CHILD_ENV)
    if extra:
        env.update(extra)
    return env


_DUBIOUS_OWNERSHIP_RE = re.compile(
    r"detected dubious ownership in repository at '([^']+)'"
)


@dataclass
class GitBudget:
    """Per-context time and timeout-count budget for git subprocesses."""

    timeout: float = 5.0
    max_timeouts: int = 3
    failures: List[Dict[str, str]] = field(default_factory=list)
    timeouts: int = 0

    @property
    def exhausted(self) -> bool:
        return self.timeouts >= self.max_timeouts

    def record_skipped(self, cmd: Command, cwd: Optional[str]) -> None:
        cmd_str = cmd if isinstance(cmd, str) else " ".join(str(part) for part in cmd)
        self.failures.append({
            "cmd": cmd_str,
            "cwd": str(cwd) if cwd else "",
            "kind": "skipped",
            "path": "",
        })

    def observe(self, cmd: Command, cwd: Optional[str], result: Result) -> None:
        cwd_str = str(cwd) if cwd else ""
        if result.returncode == 124:
            self.timeouts += 1
            self.failures.append({
                "cmd": result.display,
                "cwd": cwd_str,
                "kind": "timeout",
                "path": "",
            })
            return
        stderr = result.stderr or ""
        matches = _DUBIOUS_OWNERSHIP_RE.findall(stderr)
        if matches:
            for path in matches:
                self.failures.append({
                    "cmd": result.display,
                    "cwd": cwd_str,
                    "kind": "dubious-ownership",
                    "path": path,
                })
        elif "detected dubious ownership" in stderr.lower():
            self.failures.append({
                "cmd": result.display,
                "cwd": cwd_str,
                "kind": "dubious-ownership",
                "path": cwd_str,
            })


_GIT_BUDGET: contextvars.ContextVar[Optional[GitBudget]] = contextvars.ContextVar(
    "along_git_budget", default=None
)


def active_git_budget() -> Optional[GitBudget]:
    """Return the active GitBudget for this context, or None."""
    return _GIT_BUDGET.get()


@contextlib.contextmanager
def git_budget(timeout: float = 5.0, max_timeouts: int = 3) -> Iterator[GitBudget]:
    """Bound git subprocesses executed via run_capture() inside this block."""
    budget = GitBudget(timeout=timeout, max_timeouts=max_timeouts)
    token = _GIT_BUDGET.set(budget)
    try:
        yield budget
    finally:
        _GIT_BUDGET.reset(token)


def _is_git_cmd(cmd: Command) -> bool:
    """Return True if argv `cmd` invokes git (matching git, git.exe, git.cmd)."""
    if not isinstance(cmd, (list, tuple)) or not cmd:
        return False
    base = os.path.splitext(os.path.basename(str(cmd[0])))[0].lower()
    return base == "git"


def _resolve_cmd(cmd: Command, shell: bool) -> Command:
    if os.name == "nt" and not shell and isinstance(cmd, (list, tuple)) and cmd:
        resolved = shutil.which(cmd[0])
        if resolved:
            return [resolved, *cmd[1:]]
    return cmd


def run_capture(cmd: Command,
                cwd: Optional[str] = None,
                timeout: Optional[float] = None,
                check: bool = False,
                env: Optional[Dict[str, str]] = None,
                stdin_text: Optional[str] = None,
                stdin_bytes: Optional[bytes] = None,
                shell: bool = False,
                telemetry_span: Optional[Any] = None,
                tracer: Optional[Any] = None,
                distill: bool = False,
                distill_max_lines: Optional[int] = None,
                distill_max_bytes: Optional[int] = None,
                creationflags: Optional[int] = None) -> Result:
    """Run `cmd`, capture stdout and stderr as UTF-8 text, never raise on decode.

    Decoding uses `errors="replace"`, so undecodable bytes surface as replacement
    characters instead of destroying the result. A command that cannot be started,
    or that exceeds `timeout`, is reported as a Result with a non-zero returncode
    and the reason in `stderr`; only `check=True` turns a failure into an exception.

    Pass `stdin_bytes` instead of `stdin_text` to pipe exact bytes without
    Windows `text=True` newline translation (`\\n` -> `\\r\\n`).

    `distill=True` also fills `Result.observation` with `alongkit.distill.distill()`
    (bounded by `distill_max_lines` / `distill_max_bytes`). A telemetry span then
    records the observation and the raw output goes to an offloaded artifact.
    """
    if stdin_text is not None and stdin_bytes is not None:
        raise ValueError("Specify at most one of stdin_text or stdin_bytes.")
    started = time.monotonic()
    active_tracer = tracer
    if active_tracer is None:
        try:
            from .telemetry.tracer import Tracer
            active_tracer = Tracer.get_active()
        except ImportError:
            active_tracer = None

    active_span = telemetry_span
    if active_span is None and active_tracer is not None:
        active_span = active_tracer.active_span

    effective_timeout = timeout
    effective_env = env
    budget = active_git_budget() if _is_git_cmd(cmd) else None
    if budget is not None:
        if budget.exhausted:
            budget.record_skipped(cmd, cwd)
            skipped = Result(cmd, 124, "", "skipped: doctor git budget exhausted")
            if check:
                raise ProcessError(skipped)
            return skipped
        if effective_timeout is None or effective_timeout > budget.timeout:
            effective_timeout = budget.timeout
        effective_env = child_env(
            extra={"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"},
            base=env,
        )

    target_cmd = _resolve_cmd(cmd, shell)

    popen_kwargs: Dict[str, Any] = {}
    if os.name == "nt":
        popen_flags = creationflags
        if popen_flags is None:
            popen_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        popen_kwargs["creationflags"] = popen_flags
    elif creationflags is not None:
        popen_kwargs["creationflags"] = creationflags

    has_stdin = stdin_bytes is not None or stdin_text is not None
    binary_mode = stdin_bytes is not None
    io_kwargs: Dict[str, Any] = {"text": False} if binary_mode else {
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
    }

    pid: Optional[int] = None
    try:
        proc = subprocess.Popen(
            target_cmd,
            cwd=cwd,
            shell=shell,
            stdin=subprocess.PIPE if has_stdin else None,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=child_env(base=effective_env) if effective_env is not None else child_env(),
            **io_kwargs,
            **popen_kwargs,
        )
        pid = proc.pid
        comm_input: Union[str, bytes, None] = stdin_bytes if binary_mode else stdin_text
        stdout_data, stderr_data = proc.communicate(input=comm_input, timeout=effective_timeout)
        result = Result(
            cmd,
            proc.returncode,
            _as_text(stdout_data, normalize_newlines=binary_mode),
            _as_text(stderr_data, normalize_newlines=binary_mode),
        )
    except subprocess.TimeoutExpired as exc:
        if "proc" in locals():
            try:
                proc.kill()
                stdout_data, stderr_data = proc.communicate(timeout=2.0)
            except subprocess.TimeoutExpired:
                kill_process_tree(proc, grace=0.5)
                stdout_data, stderr_data = "", ""
            except (OSError, subprocess.SubprocessError):
                stdout_data, stderr_data = "", ""
            result = Result(
                cmd,
                124,
                _as_text(stdout_data, normalize_newlines=binary_mode),
                _as_text(stderr_data, normalize_newlines=binary_mode) or f"timed out after {effective_timeout}s",
            )
        else:
            result = Result(
                cmd,
                124,
                _as_text(exc.stdout, normalize_newlines=binary_mode),
                _as_text(exc.stderr, normalize_newlines=binary_mode) or f"timed out after {effective_timeout}s",
            )
    except (OSError, ValueError) as exc:
        # Missing executable, bad arguments: a normal outcome for optional tooling.
        result = Result(cmd, 127, "", str(exc))

    if budget is not None:
        budget.observe(cmd, cwd, result)

    if distill:
        from . import distill as distill_mod
        limits = {}
        if distill_max_lines is not None:
            limits["max_lines"] = distill_max_lines
        if distill_max_bytes is not None:
            limits["max_bytes"] = distill_max_bytes
        obs = distill_mod.distill(result.stdout, result.stderr, result.returncode, cmd,
                                  duration=time.monotonic() - started, **limits)
        result = Result(result.cmd, result.returncode, result.stdout, result.stderr, obs.text)

    if active_span is not None:
        if active_tracer is not None:
            active_tracer.record_command_result(
                span=active_span,
                cmd=cmd,
                exit_code=result.returncode,
                stdout=result.stdout,
                stderr=result.stderr,
                pid=pid,
                observation=result.observation,
            )
        else:
            try:
                from .telemetry.tracer import Tracer
                temp_tracer = Tracer(cwd or os.getcwd())
                temp_tracer.record_command_result(
                    span=active_span,
                    cmd=cmd,
                    exit_code=result.returncode,
                    stdout=result.stdout,
                    stderr=result.stderr,
                    pid=pid,
                    observation=result.observation,
                )
            except (OSError, RuntimeError, ValueError, TypeError, AttributeError):
                pass

    if check and not result.ok:
        raise ProcessError(result)
    return result


def run_passthrough(cmd: Command,
                    cwd: Optional[str] = None,
                    env: Optional[Dict[str, str]] = None,
                    shell: bool = False) -> int:
    """Run `cmd` with inherited stdio (no capture) and return its exit code.

    For dispatching to another tool whose output belongs to the user, where
    capturing would hide progress. The UTF-8 child environment still applies.
    """
    target_cmd = _resolve_cmd(cmd, shell)

    try:
        completed = subprocess.run(target_cmd, cwd=cwd, shell=shell,
                                   env=child_env(base=env) if env is not None else child_env())
        return completed.returncode
    except (OSError, ValueError) as exc:
        print(f"[Error] cannot execute {cmd}: {exc}", file=sys.stderr)
        return 127


def run_python(args: Sequence[str], **kwargs) -> Result:
    """`run_capture` with the current interpreter, for invoking sibling engines."""
    return run_capture([sys.executable, *args], **kwargs)


def _find_git_dir(start_dir: str) -> Optional[str]:
    cur = os.path.abspath(start_dir)
    while True:
        candidate = os.path.join(cur, ".git")
        if os.path.isdir(candidate):
            return candidate
        if os.path.isfile(candidate):
            try:
                with open(candidate, "r", encoding="utf-8", errors="ignore") as f:
                    line = f.read().strip()
                if line.startswith("gitdir:"):
                    gdir = line.split(":", 1)[1].strip()
                    if not (os.path.isabs(gdir) or gdir.startswith(("/", "\\"))):
                        gdir = os.path.normpath(os.path.join(cur, gdir))
                    return gdir
            except (OSError, UnicodeDecodeError):
                pass
        parent = os.path.dirname(cur)
        if parent == cur:
            return None
        cur = parent


def _heal_git_index(git_dir: str, work_tree: str, force_lock: bool = False) -> bool:
    """Heal corrupted or locked .git/index (< 12 bytes or stale lock)."""
    idx_path = os.path.join(git_dir, "index")
    lock_path = os.path.join(git_dir, "index.lock")
    healed = False

    if os.path.isfile(lock_path):
        try:
            lock_age = time.time() - os.path.getmtime(lock_path)
            if force_lock or lock_age > 5.0:
                os.remove(lock_path)
                healed = True
        except OSError:
            pass

    if os.path.isfile(idx_path):
        try:
            size = os.path.getsize(idx_path)
            if size < 12:
                os.remove(idx_path)
                run_capture(["git", "reset"], cwd=work_tree)
                healed = True
        except OSError:
            pass
    return healed


def git(args: Sequence[str], cwd: Optional[str] = None, check: bool = False,
        timeout: Optional[float] = None) -> Result:
    """Run a git command and capture its output with index corruption resilience."""
    target_cwd = cwd or os.getcwd()
    git_dir = _find_git_dir(target_cwd)
    if git_dir:
        _heal_git_index(git_dir, target_cwd)

    result = run_capture(["git", *args], cwd=cwd, check=False, timeout=timeout)
    combined = (result.stderr or "") + (result.stdout or "")
    if ("index file smaller than expected" in combined or "bad signature" in combined or "index.lock" in combined) and git_dir:
        time.sleep(0.2)
        _heal_git_index(git_dir, target_cwd, force_lock=("index.lock" in combined))
        result = run_capture(["git", *args], cwd=cwd, check=False, timeout=timeout)

    if check and not result.ok:
        raise ProcessError(result)
    return result


def _as_text(value, *, normalize_newlines: bool = False) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        text = value.decode("utf-8", errors="replace")
    else:
        text = str(value)
    if normalize_newlines:
        text = text.replace("\r\n", "\n").replace("\r", "\n")
    return text


def spawn_group_kwargs(hide_window: bool = True) -> Dict[str, Any]:
    """Return subprocess.Popen keyword arguments to start the child in a new process group."""
    if os.name == "nt":
        # getattr: tests that fake `os.name = "nt"` run this on POSIX, where the constant is absent.
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
        if hide_window:
            flags |= getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        return {"creationflags": flags}
    return {"start_new_session": True}


def reap_child(pid: Optional[int]) -> bool:
    """Non-blockingly reap an exited direct POSIX child process; return True if reaped."""
    if os.name == "nt" or not pid or pid <= 0:
        return False
    waitpid_fn = getattr(os, "waitpid", None)
    wnohang = getattr(os, "WNOHANG", 1)
    if waitpid_fn is None:
        return False
    try:
        reaped_pid, _status = waitpid_fn(pid, wnohang)
        return reaped_pid == pid
    except (ChildProcessError, OSError):
        return False


def _is_linux_zombie_or_dead(pid: int) -> bool:
    """Return True if Linux /proc/<pid>/stat reports process state Z, X, or x."""
    stat_path = f"/proc/{pid}/stat"
    if not os.path.isfile(stat_path):
        return False
    try:
        with open(stat_path, "r", encoding="utf-8", errors="replace") as handle:
            raw = handle.read()
        rparen = raw.rfind(")")
        if rparen == -1:
            return False
        after = raw[rparen + 1 :].lstrip()
        if not after:
            return False
        state_char = after[0]
        return state_char in ("Z", "X", "x")
    except OSError:
        return False


def is_pid_alive(pid: Optional[int]) -> bool:
    """Return True if process with PID is currently alive (reaping POSIX zombies first)."""
    if not pid or pid <= 0:
        return False

    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel32.GetExitCodeProcess.restype = wintypes.BOOL
        kernel32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        kernel32.CloseHandle.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)

        SYNCHRONIZE = 0x00100000
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259

        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE, False, int(pid))
        if not handle:
            return ctypes.get_last_error() == 5  # ERROR_ACCESS_DENIED implies process exists
        try:
            exit_code = wintypes.DWORD()
            if kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return int(exit_code.value) == STILL_ACTIVE
            return False
        finally:
            kernel32.CloseHandle(handle)

    if reap_child(pid):
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return not _is_linux_zombie_or_dead(pid)
    except OSError:
        return False
    return not _is_linux_zombie_or_dead(pid)


def kill_process_tree(popen: Any, grace: float = 5.0) -> None:
    """Kill a process tree started with spawn_group_kwargs.

    On POSIX, signals the process group (SIGTERM, wait up to grace, SIGKILL) and reaps.
    On Windows, uses taskkill /PID <pid> /T /F, falling back to popen.kill().
    """
    pid = getattr(popen, "pid", None)
    if not pid:
        if isinstance(popen, int):
            pid = popen
        else:
            try:
                popen.kill()
            except (OSError, AttributeError):
                pass
            return

    if os.name == "nt":
        try:
            extra_taskkill: Dict[str, Any] = {}
            if getattr(subprocess, "CREATE_NO_WINDOW", None) is not None:
                extra_taskkill["creationflags"] = subprocess.CREATE_NO_WINDOW
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                capture_output=True,
                timeout=30,
                **extra_taskkill,
            )
        except (subprocess.SubprocessError, OSError):
            try:
                popen.kill()
            except (OSError, AttributeError):
                pass
        if hasattr(popen, "poll"):
            try:
                popen.poll()
            except (OSError, AttributeError):
                pass
    else:
        import signal
        try:
            pgid = os.getpgid(pid)
            own_pgid = os.getpgid(0)
            same_group = pgid == own_pgid

            def _send(sig: int) -> None:
                if same_group:
                    os.kill(pid, sig)
                else:
                    os.killpg(pgid, sig)

            def _is_exited() -> bool:
                if hasattr(popen, "poll"):
                    return popen.poll() is not None
                return not is_pid_alive(pid)

            _send(signal.SIGTERM)
            deadline = time.monotonic() + grace
            while time.monotonic() < deadline:
                if _is_exited():
                    return
                time.sleep(0.05)
            _send(getattr(signal, "SIGKILL", 9))
            kill_deadline = time.monotonic() + 0.5
            while time.monotonic() < kill_deadline:
                if _is_exited():
                    return
                time.sleep(0.05)
        except (ProcessLookupError, OSError):
            if hasattr(popen, "kill"):
                try:
                    popen.kill()
                except (OSError, AttributeError):
                    pass
            reap_child(pid)

