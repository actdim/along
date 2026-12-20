#!/usr/bin/env python3
"""alongkit.runner.base - Base supervisor interface for headless agent CLI runtimes."""

from __future__ import annotations

if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along --help   (or: python scripts/along_exec.py --help)"
    )

import json
import os
import shutil
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Set, Tuple
import uuid

from .. import entities, envcfg, handoff, proc, repo, session, textio


def _as_text(value: Any) -> str:
    """Coerce partial subprocess output (str, bytes or None) to text."""
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def _normalize_runner_opt(value: Any) -> Optional[str]:
    """Return stripped non-empty option string or None when unset/blank."""
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned or None


def merge_args(base: List[str], extra: List[str], value_flags: Optional[Set[str]] = None) -> List[str]:
    """Merge extra CLI arguments into base, skipping flags already present in base.

    If an extra argument is in base, it is dropped. If it is in value_flags and has a
    separate value argument following it, the value argument is dropped too.
    """
    vflags = value_flags or set()
    base_flags: Set[str] = set()
    for token in base:
        if token.startswith("-"):
            base_flags.add(token.split("=")[0])

    merged = list(base)
    i = 0
    while i < len(extra):
        token = extra[i]
        flag_name = token.split("=")[0] if token.startswith("-") else ""
        if flag_name and flag_name in base_flags:
            if token == flag_name and flag_name in vflags and i + 1 < len(extra):
                i += 2
            else:
                i += 1
            continue
        merged.append(token)
        i += 1
    return merged


class RunResult:
    """Encapsulates captured execution metrics and artifacts for a runner invocation."""

    def __init__(
        self,
        run_id: str,
        outcome: str,
        exit_code: Optional[int] = None,
        stdout: str = "",
        stderr: str = "",
        duration_seconds: float = 0.0,
        changed_files: Optional[List[str]] = None,
        usage: Optional[Dict[str, Any]] = None,
        handoff_note: Optional[str] = None,
        record: Optional[Dict[str, Any]] = None,
        text: str = "",
    ) -> None:
        self.run_id = run_id
        self.outcome = outcome
        self.exit_code = exit_code
        self.stdout = stdout
        self.stderr = stderr
        self.duration_seconds = duration_seconds
        self.changed_files = list(changed_files) if changed_files is not None else []
        self.usage = usage
        self.handoff_note = handoff_note
        self.record = record or {}
        self.text = text

    def to_dict(self) -> Dict[str, Any]:
        """Serialize run result to a standard dictionary."""
        return {
            "run_id": self.run_id,
            "outcome": self.outcome,
            "exit_code": self.exit_code,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "duration_seconds": self.duration_seconds,
            "changed_files": self.changed_files,
            "usage": self.usage,
            "handoff_note": self.handoff_note,
            "record": self.record,
            "text": self.text,
        }


class BaseRunner:
    """Base supervisor interface for headless agent CLI runtimes."""

    runtime: str = "generic"
    runtime_label: str = "Generic CLI"
    default_binary: str = "bash"
    cli_version: str = ""
    brief_via_stdin: bool = True
    #: Pipeline stage options (beyond the common ones) this runtime accepts, e.g. `base_url`.
    SUPPORTED_STAGE_OPTIONS: frozenset = frozenset()

    ENV_ALLOW: Set[str] = {
        "PATH", "PATHEXT", "HOME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH",
        "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "SYSTEMROOT", "SYSTEMDRIVE",
        "WINDIR", "COMSPEC", "TEMP", "TMP", "TMPDIR", "LANG", "LANGUAGE",
        "TZ", "TERM", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME",
        "XDG_STATE_HOME", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY",
        "SSL_CERT_FILE", "NODE_EXTRA_CA_CERTS",
        "ALONG_ESCALATION_DIR", "ALONG_ESCALATION_TIMEOUT", "ALONG_DAEMON_RUN_ID",
    }
    ENV_ALLOW_PREFIXES: Tuple[str, ...] = ("LC_",)
    RUNTIME_ENV_ALLOW: Set[str] = set()
    RUNTIME_ENV_ALLOW_PREFIXES: Tuple[str, ...] = ()
    VALUE_FLAGS: Set[str] = set()

    def __init__(
        self,
        repo_root: Optional[str] = None,
        issue_slug: Optional[str] = None,
        run_id: Optional[str] = None,
        model: Optional[str] = None,
        timeout: Optional[int] = None,
        binary_path: Optional[str] = None,
        dry_run: bool = False,
        extra_args: Optional[List[str]] = None,
        env_overrides: Optional[Dict[str, str]] = None,
        role: Optional[str] = None,
        env_passthrough: Optional[List[str]] = None,
        allow_adhoc: bool = False,
        effort: Optional[str] = None,
        inference: Optional[Any] = None,
    ) -> None:
        self.repo_root = os.path.abspath(repo_root) if repo_root else (repo.find_repo_root() or os.getcwd())
        self.issue_slug = issue_slug
        self.run_id = str(run_id) if run_id is not None else uuid.uuid4().hex
        self.inference = inference
        norm_model = _normalize_runner_opt(model)
        if norm_model is None and inference is not None:
            norm_model = _normalize_runner_opt(getattr(inference, "model", None))
        self.model = norm_model
        self.timeout = timeout
        self.binary_path = binary_path
        self.dry_run = bool(dry_run)
        self.extra_args = list(extra_args) if extra_args is not None else []
        self.env_overrides = dict(env_overrides) if env_overrides is not None else {}
        self._runtime_home_env: Dict[str, str] = {}
        self.role = role
        self.env_passthrough = list(env_passthrough) if env_passthrough is not None else []
        self.allow_adhoc = bool(allow_adhoc)
        self.effort = _normalize_runner_opt(effort)
        self.last_result: Optional[RunResult] = None

    @classmethod
    def fixture_dir(cls, fixtures_root: Optional[str] = None) -> str:
        """Return absolute path to recorded fixtures directory for this runtime and version."""
        if not fixtures_root:
            repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
            fixtures_root = os.path.join(repo_root, "tests", "fixtures", "runtimes")
        return os.path.join(fixtures_root, cls.runtime, cls.cli_version)

    @classmethod
    def role_args(cls, role: str) -> List[str]:
        """Return default arguments for a specific multi-agent role."""
        return []

    def resolve_binary(self) -> str:
        """Resolve path or executable name for runtime CLI binary."""
        if self.binary_path:
            return self.binary_path
        resolved = shutil.which(self.default_binary)
        if resolved:
            return resolved
        return self.default_binary

    def resolve_active_issue(self) -> str:
        """Resolve active issue slug from parameters, active session, or in-progress issues."""
        if self.issue_slug:
            found = entities.find_issue_by_slug(self.repo_root, self.issue_slug)
            if found:
                self.issue_slug = str(found["slug"])
                return self.issue_slug
            session_dir = session.get_session_dir(self.repo_root, self.issue_slug)
            if os.path.isdir(session_dir):
                return self.issue_slug
            if not self.dry_run and not self.allow_adhoc:
                raise RuntimeError(
                    f"Cannot run {self.runtime_label}: issue '{self.issue_slug}' not found in .along/ISSUES/."
                )
            return self.issue_slug

        if self.allow_adhoc:
            return "adhoc"

        active_slug = session.get_active_session_slug(self.repo_root)
        if active_slug:
            found = entities.find_issue_by_slug(self.repo_root, active_slug)
            if found:
                self.issue_slug = str(found["slug"])
                return self.issue_slug
            self.issue_slug = active_slug
            return self.issue_slug

        issues = entities.scan_issues(self.repo_root, include_done=False)
        in_progress = [iss for iss in issues if iss.get("status") == "in-progress"]
        if in_progress:
            self.issue_slug = str(in_progress[0]["slug"])
            return self.issue_slug

        if not self.dry_run:
            raise RuntimeError(
                f"Cannot run {self.runtime_label}: no active in-progress issue found in .along/ISSUES/. Run 'along start <slug>' first."
            )
        return "adhoc"

    def _warn_unsupported_effort(self) -> None:
        """Emit a warning when effort is configured on a runtime without a unified flag."""
        if self.effort:
            sys.stderr.write(
                f"[Along Runner] Runtime '{self.runtime}' has no unified effort flag; "
                f"ignoring effort='{self.effort}' (pass runtime-specific flags via args)\n"
            )

    def _inference_args(self) -> List[str]:
        if self.inference is None:
            return []
        raw_args = getattr(self.inference, "args", None)
        return [str(a) for a in raw_args] if raw_args else []

    def _inference_secret_keys(self) -> Set[str]:
        if self.inference is None:
            return set()
        raw_secrets = getattr(self.inference, "secret_env", None)
        return set(raw_secrets.keys()) if isinstance(raw_secrets, dict) else set()

    def _inference_secret_values(self) -> Tuple[str, ...]:
        if self.inference is None:
            return ()
        raw_secrets = getattr(self.inference, "secret_env", None)
        if not isinstance(raw_secrets, dict):
            return ()
        return tuple(str(v) for v in raw_secrets.values() if v)

    def _redact_env_mapping(self, mapping: Dict[str, str]) -> Dict[str, str]:
        from .. import inference as inference_mod
        secret_keys = self._inference_secret_keys()
        secret_vals = self._inference_secret_values()
        masked: Dict[str, str] = {}
        for k, v in mapping.items():
            if k in secret_keys:
                masked[k] = "<redacted>"
            else:
                masked[k] = inference_mod.scrub_literal_secrets(str(v), secret_vals)
        return masked

    def _scrub_secret_literals(self, text: str) -> str:
        vals = self._inference_secret_values()
        if not vals:
            return text
        from .. import inference as inference_mod
        return inference_mod.scrub_literal_secrets(text, vals)

    def build_command(self, prompt: Optional[str] = None) -> List[str]:
        """Construct the subprocess argument list for a headless run."""
        self._warn_unsupported_effort()
        binary = self.resolve_binary()
        cmd = [binary]
        if self.model:
            cmd.extend(["--model", self.model])
        role = self.role or "implementer"
        r_args = self.role_args(role)
        cmd = merge_args(cmd, r_args, self.VALUE_FLAGS)
        if self.extra_args:
            cmd = merge_args(cmd, self.extra_args, self.VALUE_FLAGS)
        cmd.extend(self._inference_args())
        if not self.brief_via_stdin and prompt:
            cmd.append(prompt)
        return cmd

    def build_env(self) -> Dict[str, str]:
        """Construct execution environment for child runtime process with strict allowlist."""
        active_slug = self.resolve_active_issue()
        all_allowed_keys = {k.upper() for k in (self.ENV_ALLOW | self.RUNTIME_ENV_ALLOW | set(self.env_passthrough))}
        all_allowed_prefixes = tuple(p.upper() for p in (self.ENV_ALLOW_PREFIXES + self.RUNTIME_ENV_ALLOW_PREFIXES))

        scrub_vars: Set[str] = set()
        if self.inference is not None:
            from .. import inference as inference_mod
            scrub_vars = {k.upper() for k in inference_mod.ROUTING_SCRUB_VARS}

        env_source = envcfg.load_env_vars(self.repo_root)
        env: Dict[str, str] = {}
        for k, v in env_source.items():
            ukey = k.upper()
            if ukey in scrub_vars:
                continue
            if ukey in all_allowed_keys or any(ukey.startswith(pfx) for pfx in all_allowed_prefixes):
                env[k] = v

        env.update(proc.UTF8_CHILD_ENV)
        env["ALONG_RUN_ID"] = str(self.run_id)
        env["ALONG_ISSUE_SLUG"] = str(active_slug)
        env["ALONG_REPO_ROOT"] = str(self.repo_root)
        env["ALONG_OBSERVABILITY_LEVEL"] = "complete"
        env["ALONG_OBSERVABILITY_SOURCES"] = f"{self.runtime}_runner,stdout_stream"
        if self.env_overrides:
            for k, v in self.env_overrides.items():
                if k.upper() in scrub_vars:
                    continue
                env[k] = v
        # Apply runner-owned isolated runtime homes (e.g. CODEX_HOME, PI_CODING_AGENT_DIR)
        # after the login-var scrub on host/caller env and before Launch env overrides.
        if self._runtime_home_env:
            env.update(self._runtime_home_env)
        if self.inference is not None:
            inf_env = getattr(self.inference, "env", None)
            if isinstance(inf_env, dict):
                env.update({str(k): str(v) for k, v in inf_env.items()})
            inf_secret = getattr(self.inference, "secret_env", None)
            if isinstance(inf_secret, dict):
                env.update({str(k): str(v) for k, v in inf_secret.items()})
        return env

    def parse_output(self, stdout: str, stderr: str, exit_code: int) -> Dict[str, Any]:
        """Parse runtime-specific output for usage metrics, changed files, and verdict."""
        outcome = "done" if exit_code == 0 else "fail"
        return {
            "outcome": outcome,
            "usage": None,
            "changed_files": [],
            "handoff_note": None,
            "text": stdout,
        }

    def _write_agent_sidecar(self, pid: Optional[int]) -> Optional[str]:
        """Record the agent pid and identity token for the daemon when running under it.

        The daemon's stop path reads `<daemon runs dir>/<run_id>.agent.json` to kill the agent
        tree even when the agent sits in its own session (POSIX) and the worker is already gone.
        """
        daemon_run_id = os.environ.get("ALONG_DAEMON_RUN_ID")
        runs_dir = os.environ.get("ALONG_DAEMON_RUNS_DIR")
        if not daemon_run_id or not runs_dir or pid is None:
            return None
        from .. import daemon

        try:
            path = os.path.join(runs_dir, f"{daemon._validate_run_id(daemon_run_id)}.agent.json")
            payload = {"pid": int(pid), "pid_token": daemon.process_identity(int(pid))}
            textio.write_text(path, json.dumps(payload) + "\n", newline="\n")
        except (OSError, ValueError) as exc:
            print(f"[Warning] Could not write agent sidecar: {exc}", file=sys.stderr)
            return None
        return path

    @staticmethod
    def _remove_agent_sidecar(path: Optional[str]) -> None:
        if not path:
            return
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
        except OSError as exc:
            print(f"[Warning] Could not remove agent sidecar '{path}': {exc}", file=sys.stderr)

    def _snapshot_git_status(self) -> Dict[str, str]:
        """Capture snapshot of working tree files via git status --porcelain=v1 -z --untracked-files=all."""
        try:
            res = proc.git(["status", "--porcelain=v1", "-z", "--untracked-files=all"], cwd=self.repo_root)
            if not res.ok:
                return {}
            status_map: Dict[str, str] = {}
            entries = res.stdout.split("\0")
            i = 0
            while i < len(entries):
                entry = entries[i]
                if not entry:
                    i += 1
                    continue
                if len(entry) >= 3:
                    status = entry[:2]
                    path = entry[3:]
                    status_map[path] = status
                    if "R" in status or "C" in status:
                        i += 1
                i += 1
            return status_map
        except (OSError, RuntimeError):
            return {}

    def _diff_git_status(self, before: Dict[str, str], after: Dict[str, str]) -> List[str]:
        """Find files modified, added, or deleted between two git status snapshots."""
        changed: List[str] = []
        for path, status in after.items():
            if path not in before or before[path] != status:
                changed.append(path)
        return sorted(changed)

    def execute_run(
        self,
        brief: str,
        role: str = "implementer",
        model: Optional[str] = None,
        timeout: Optional[int] = None,
        step: Optional[int] = None,
        run_id: Optional[str] = None,
        handoff_note: Optional[str] = None,
        dry_run: Optional[bool] = None,
        effort: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Launch headless runtime process, monitor execution, and record handoff run result."""
        has_explicit_issue = bool(self.issue_slug)
        slug = self.resolve_active_issue()
        persist_run = not (self.allow_adhoc and not has_explicit_issue)
        effective_run_id = str(run_id) if run_id is not None else self.run_id
        self.run_id = effective_run_id
        norm_model = _normalize_runner_opt(model)
        effective_model = norm_model if norm_model is not None else _normalize_runner_opt(self.model)
        norm_effort = _normalize_runner_opt(effort)
        effective_effort = norm_effort if norm_effort is not None else _normalize_runner_opt(self.effort)
        effective_timeout = timeout if timeout is not None else self.timeout
        is_dry_run = self.dry_run if dry_run is None else bool(dry_run)
        start_iso = session._utc_now_iso()

        def _make_memory_record(
            outcome: str,
            exit_code: Optional[int],
            changed_files: List[str],
            usage: Optional[Dict[str, Any]],
            note: Optional[str],
            text_val: str = "",
        ) -> Dict[str, Any]:
            return {
                "run_id": effective_run_id,
                "role": str(role).lower().strip(),
                "runtime": self.runtime,
                "model": effective_model.strip() if effective_model else None,
                "step": step,
                "start": start_iso,
                "end": session._utc_now_iso(),
                "exit_code": exit_code,
                "outcome": outcome,
                "changed_files": list(changed_files),
                "usage": usage,
                "handoff_note": note,
                "text": text_val,
            }

        def _persist_transcript(out_txt: str, err_txt: str) -> Optional[str]:
            if not persist_run:
                return None
            try:
                return handoff.write_transcript(
                    self.repo_root,
                    slug,
                    effective_run_id,
                    self._scrub_secret_literals(out_txt),
                    self._scrub_secret_literals(err_txt),
                )
            except OSError as exc:
                print(
                    f"[Warning] Could not persist transcript for run '{effective_run_id}': {exc}",
                    file=sys.stderr,
                )
                return None

        prev_model = self.model
        prev_effort = self.effort
        prev_role = self.role
        self.model = effective_model
        self.effort = effective_effort
        self.role = role
        try:
            # 1. Initialize in-progress run record (skipped in disk-free adhoc mode)
            if persist_run:
                record = handoff.create_run_record(
                    repo_root=self.repo_root,
                    slug=slug,
                    run_id=effective_run_id,
                    role=role,
                    runtime=self.runtime,
                    model=effective_model,
                    step=step,
                    start=start_iso,
                )

            cmd = self.build_command(brief)
            env = self.build_env()

            # 2. Handle dry-run preview
            if is_dry_run:
                safe_cmd = [self._scrub_secret_literals(str(a)) for a in cmd]
                safe_env = self._redact_env_mapping(env)
                safe_overrides = self._redact_env_mapping(self.env_overrides or {})
                dry_payload = {
                    "dry_run": True,
                    "command": safe_cmd,
                    "role": role,
                    "runtime": self.runtime,
                    "model": effective_model,
                    "effort": effective_effort,
                    "timeout": effective_timeout,
                    "stdin_bytes": len(brief.encode("utf-8")) if self.brief_via_stdin else 0,
                    "env": safe_env,
                    "env_overrides": safe_overrides,
                }
                stdout = json.dumps(dry_payload, indent=2)
                stderr = ""
                if persist_run:
                    record = handoff.finish_run_record(
                        repo_root=self.repo_root,
                        slug=slug,
                        run_id=effective_run_id,
                        outcome="done",
                        exit_code=0,
                        changed_files=[],
                        usage=None,
                        handoff_note=handoff_note,
                    )
                    if isinstance(record, dict):
                        record.update(dry_payload)
                        record["text"] = ""
                else:
                    record = _make_memory_record("done", 0, [], None, handoff_note, text_val="")
                    record.update(dry_payload)
                self.last_result = RunResult(
                    run_id=effective_run_id,
                    outcome="done",
                    exit_code=0,
                    stdout=stdout,
                    stderr=stderr,
                    duration_seconds=0.0,
                    changed_files=[],
                    usage=None,
                    handoff_note=handoff_note,
                    record=record,
                    text="",
                )
                return record

            # 3. Snapshot working tree prior to process launch
            before_git = self._snapshot_git_status()
            start_time = time.monotonic()

            # 4. Spawn child process
            kwargs = proc.spawn_group_kwargs()
            stdin_mode = subprocess.PIPE if self.brief_via_stdin else subprocess.DEVNULL
            try:
                proc_obj = subprocess.Popen(
                    cmd,
                    cwd=self.repo_root,
                    env=env,
                    stdin=stdin_mode,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    **kwargs,
                )
            except (FileNotFoundError, OSError) as exc:
                duration = time.monotonic() - start_time
                if persist_run:
                    record = handoff.finish_run_record(
                        repo_root=self.repo_root,
                        slug=slug,
                        run_id=effective_run_id,
                        outcome="fail",
                        exit_code=127,
                        changed_files=[],
                        usage=None,
                        handoff_note=None,
                        transcript=_persist_transcript("", str(exc)),
                        text="",
                    )
                else:
                    record = _make_memory_record("fail", 127, [], None, None, text_val="")
                self.last_result = RunResult(
                    run_id=effective_run_id,
                    outcome="fail",
                    exit_code=127,
                    stdout="",
                    stderr=str(exc),
                    duration_seconds=duration,
                    changed_files=[],
                    usage=None,
                    handoff_note=None,
                    record=record,
                    text="",
                )
                return record

            # 5. Supervise process completion with timeout
            timed_out = False
            sidecar_path = self._write_agent_sidecar(getattr(proc_obj, "pid", None))
            try:
                input_text = brief if self.brief_via_stdin else None
                stdout, stderr = proc_obj.communicate(input=input_text, timeout=effective_timeout)
                exit_code = proc_obj.returncode
            except subprocess.TimeoutExpired as timeout_exc:
                timed_out = True
                partial_out = _as_text(timeout_exc.stdout)
                partial_err = _as_text(timeout_exc.stderr)
                proc.kill_process_tree(proc_obj, grace=5.0)
                try:
                    stdout, stderr = proc_obj.communicate(timeout=10)
                    stdout = _as_text(stdout) or partial_out
                    stderr = _as_text(stderr) or partial_err
                except (subprocess.TimeoutExpired, OSError):
                    try:
                        if proc_obj.stdout:
                            proc_obj.stdout.close()
                        if proc_obj.stderr:
                            proc_obj.stderr.close()
                    except OSError:
                        pass
                    stdout, stderr = partial_out, partial_err
                exit_code = 124
            except BaseException:
                # SystemExit (worker SIGTERM handler), KeyboardInterrupt or any error:
                # never leave the agent tree running behind a dead supervisor.
                proc.kill_process_tree(proc_obj, grace=3.0)
                raise
            finally:
                self._remove_agent_sidecar(sidecar_path)

            duration = time.monotonic() - start_time

            # 6. Parse output and determine outcome
            if timed_out:
                outcome = "timeout"
                parsed: Dict[str, Any] = {"usage": None, "changed_files": [], "handoff_note": None, "text": ""}
            else:
                parsed = self.parse_output(stdout, stderr, exit_code)
                candidate_outcome = parsed.get("outcome")
                if candidate_outcome in handoff.RUN_OUTCOMES:
                    outcome = candidate_outcome
                else:
                    outcome = "done" if exit_code == 0 else "fail"

            stdout = self._scrub_secret_literals(stdout)
            stderr = self._scrub_secret_literals(stderr)
            text_val = self._scrub_secret_literals(str(parsed.get("text") or ""))

            # 7. Collect changed files
            after_git = self._snapshot_git_status()
            git_files = self._diff_git_status(before_git, after_git)
            parsed_files = list(parsed.get("changed_files") or [])
            all_changed = sorted(set(git_files + parsed_files))

            # 8. Check for handoff note
            effective_note = handoff_note or parsed.get("handoff_note")
            if isinstance(effective_note, str):
                effective_note = self._scrub_secret_literals(effective_note)
            if persist_run and not effective_note:
                note_path = handoff.get_handoff_path(self.repo_root, slug)
                if os.path.isfile(note_path):
                    effective_note = "handoff.md"

            # 9. Finalize run record
            if persist_run:
                record = handoff.finish_run_record(
                    repo_root=self.repo_root,
                    slug=slug,
                    run_id=effective_run_id,
                    outcome=outcome,
                    exit_code=exit_code,
                    changed_files=all_changed,
                    usage=parsed.get("usage"),
                    handoff_note=effective_note,
                    transcript=_persist_transcript(stdout, stderr),
                    text=text_val,
                )
            else:
                record = _make_memory_record(
                    outcome=outcome,
                    exit_code=exit_code,
                    changed_files=all_changed,
                    usage=parsed.get("usage"),
                    note=effective_note,
                    text_val=text_val,
                )

            self.last_result = RunResult(
                run_id=effective_run_id,
                outcome=outcome,
                exit_code=exit_code,
                stdout=stdout,
                stderr=stderr,
                duration_seconds=duration,
                changed_files=all_changed,
                usage=parsed.get("usage"),
                handoff_note=effective_note,
                record=record,
                text=text_val,
            )
            return record
        finally:
            self.model = prev_model
            self.effort = prev_effort
            self.role = prev_role
