"""Asynchronous filesystem watcher and run SSE tailer for Along Dashboard."""

import asyncio
import json
import os
import time
from pathlib import Path
from typing import Any, AsyncGenerator, Awaitable, Callable, Dict, Optional

from alongkit import daemon


class RepoWatcher:
    """Watches .along/ and docs/ directories (plus .along/.daemon/runs/) for SSE updates."""

    def __init__(self, root_dir: Path, poll_interval: float = 1.0):
        self.root_dir = root_dir
        self.along_dir = root_dir / ".along"
        self.docs_dir = root_dir / "docs"
        self.runs_dir = self.along_dir / ".daemon" / "runs"
        self.poll_interval = poll_interval
        self._last_doc_mtimes: Dict[str, float] = {}
        self._last_run_mtimes: Dict[str, float] = {}

    def _scan_doc_mtimes(self) -> Dict[str, float]:
        mtimes: Dict[str, float] = {}
        for base in (self.along_dir, self.docs_dir):
            if not base.exists():
                continue
            for root, dirs, files in os.walk(base):
                dirs[:] = [d for d in dirs if d not in (".daemon", ".session", "worktrees", "node_modules")]
                for f in files:
                    if f.endswith((".md", ".yaml", ".yml")):
                        fp = os.path.join(root, f)
                        try:
                            mtimes[fp] = os.path.getmtime(fp)
                        except OSError:
                            pass
        return mtimes

    def _scan_run_mtimes(self) -> Dict[str, float]:
        mtimes: Dict[str, float] = {}
        if not self.runs_dir.exists():
            return mtimes
        try:
            for fname in os.listdir(self.runs_dir):
                if fname.endswith((".json", ".events.jsonl")) and not fname.endswith(".checkpoint.json"):
                    fp = os.path.join(self.runs_dir, fname)
                    try:
                        mtimes[fp] = os.path.getmtime(fp)
                    except OSError:
                        pass
        except OSError:
            pass
        return mtimes

    async def event_generator(self) -> AsyncGenerator[str, None]:
        """Yield Server-Sent Events on repo entity/doc or daemon run changes."""
        self._last_doc_mtimes = self._scan_doc_mtimes()
        self._last_run_mtimes = self._scan_run_mtimes()
        ticks_since_heartbeat = 0

        while True:
            await asyncio.sleep(self.poll_interval)
            cur_docs = self._scan_doc_mtimes()
            cur_runs = self._scan_run_mtimes()

            docs_changed = cur_docs != self._last_doc_mtimes
            runs_changed = cur_runs != self._last_run_mtimes

            emitted = False
            if docs_changed:
                self._last_doc_mtimes = cur_docs
                yield f"event: reload\ndata: {json.dumps({'timestamp': time.time()})}\n\n"
                emitted = True

            if runs_changed:
                self._last_run_mtimes = cur_runs
                yield f"event: run_update\ndata: {json.dumps({'timestamp': time.time()})}\n\n"
                emitted = True

            if emitted:
                ticks_since_heartbeat = 0
            else:
                ticks_since_heartbeat += 1
                if ticks_since_heartbeat * self.poll_interval >= 15.0:
                    ticks_since_heartbeat = 0
                yield ": heartbeat\n\n"


def _read_json_file_safe(path: Path) -> Optional[Dict[str, Any]]:
    if not path.is_file():
        return None
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
        data = json.loads(raw)
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError, ValueError):
        return None


async def tail_run_events_sse(
    *,
    events_file: Path,
    record_file: Path,
    is_disconnected: Optional[Callable[[], Awaitable[bool]]] = None,
    poll_interval: float = 0.25,
    max_idle_seconds: float = 1800.0,
) -> AsyncGenerator[str, None]:
    """Async SSE generator tailing `<run_id>.events.jsonl` and `<run_id>.json` state."""
    offset = 0
    last_status: Optional[str] = None
    last_heartbeat = time.monotonic()
    started = last_heartbeat
    terminal_or_paused = set(daemon.TERMINAL_RUN_STATUSES) | {"needs-input"}

    while True:
        if is_disconnected is not None and await is_disconnected():
            break

        new_events, offset = daemon.read_run_events(str(events_file), offset)
        for ev in new_events:
            yield f"event: stage_event\ndata: {json.dumps(ev)}\n\n"

        rec = _read_json_file_safe(record_file)
        cur_status = str(rec.get("status") or "") if rec else None
        if cur_status and cur_status != last_status:
            last_status = cur_status
            payload = {
                "run_id": rec.get("run_id") if rec else None,
                "status": cur_status,
                "current_stage": rec.get("current_stage") if rec else None,
                "stages": rec.get("stages") if rec else [],
                "reason": rec.get("reason") if rec else None,
            }
            yield f"event: run_status\ndata: {json.dumps(payload)}\n\n"

        if cur_status in terminal_or_paused:
            # Drain any trailing line written right as status finalized
            trailing, offset = daemon.read_run_events(str(events_file), offset)
            for ev in trailing:
                yield f"event: stage_event\ndata: {json.dumps(ev)}\n\n"
            break

        now = time.monotonic()
        if now - started >= max_idle_seconds:
            break
        if now - last_heartbeat >= 15.0:
            last_heartbeat = now
            yield ": heartbeat\n\n"

        await asyncio.sleep(poll_interval)
