"""
alongkit.hooks.transcript - opt-in stream of every hook decision, one JSON line per call.

`hooks_audit.jsonl` keeps only non-allow decisions and the session ledger only edits,
denials and approvals. The transcript records every tool call the hook saw, with the
decision the runtime got and how long the gates took, so a session can be replayed
offline (`along transcript view|stats`). [feat--hook-transcript-stream]

Opt-in: `hooks.record_transcript: true` in `.along/config.yaml`, `along_hook.py
--transcript`, or `ALONG_HOOK_TRANSCRIPT=1`. Lines go to the gitignored
`.along/diagnostics/transcripts/<slug>.jsonl` (`_unbound.jsonl` when no issue is bound),
redacted like the audit log. Recording is fail-open: it never changes the hook's answer.
"""

from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from .. import repo, testenv, textio
from .config import AUDIT_TARGET_MAX, HooksConfig, _get_audit_redactor, audit_target
from .models import GateResult, HookEvent

_LOG = logging.getLogger(__name__)

TRANSCRIPT_SCHEMA = "along.hook-transcript/1"
TRANSCRIPT_ENV = "ALONG_HOOK_TRANSCRIPT"
UNBOUND_NAME = "_unbound"
#: Past this size the stream rotates to `<name>.1.jsonl`; one older generation is kept.
ROTATE_BYTES = 5 * 1024 * 1024
#: Longest `reason` kept in a line.
REASON_MAX = 300

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def enabled(config: Optional[HooksConfig], flag: bool = False) -> bool:
    """True when the flag, the repo config, or ALONG_HOOK_TRANSCRIPT turns recording on."""
    if flag:
        return True
    env = (os.environ.get(TRANSCRIPT_ENV) or "").strip().lower()
    if env in ("1", "true", "yes", "on"):
        return True
    return bool(config is not None and config.record_transcript)


def transcripts_dir(repo_root: str) -> str:
    return os.path.join(repo.diagnostics_dir(repo_root), "transcripts")


def stream_name(slug: Optional[str]) -> str:
    """File stem for an issue slug; unsafe characters become '-'."""
    if not slug:
        return UNBOUND_NAME
    name = _SAFE_NAME_RE.sub("-", str(slug)).strip(".-")
    return name or UNBOUND_NAME


def transcript_path(repo_root: str, slug: Optional[str]) -> str:
    return os.path.join(transcripts_dir(repo_root), stream_name(slug) + ".jsonl")


def _cut(text: Optional[str], limit: int) -> Optional[str]:
    if not text:
        return text
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[:limit - 3] + "..."


def build_entry(event: HookEvent, result: GateResult, mode: str,
                duration_ms: Optional[float], slug: Optional[str]) -> Dict[str, Any]:
    """One redacted transcript line for a hook call."""
    redactor = _get_audit_redactor()

    def clean(value: Optional[str]) -> Optional[str]:
        return redactor.sanitize_text(value) if value else value

    decision = getattr(getattr(result, "decision", None), "value", None) or "allow"
    entry: Dict[str, Any] = {
        "schema": TRANSCRIPT_SCHEMA,
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        "slug": slug,
        "runtime": clean(event.runtime),
        "session": clean(event.conversation_id) if isinstance(event.conversation_id, str) else None,
        "event": event.event_type.value,
        "tool": clean(event.tool_name) or None,
        "target": clean(audit_target(event)),
        "decision": decision,
        "mode": mode,
        "gate": clean(result.gate_name) or None,
        "reason": clean(_cut(result.reason, REASON_MAX)),
        "duration_ms": round(duration_ms, 1) if duration_ms is not None else None,
    }
    subagent = event.subagent_role or event.subagent_id
    if subagent:
        entry["subagent"] = clean(subagent)
    return entry


def _rotate_if_large(path: str) -> None:
    try:
        if os.path.getsize(path) < ROTATE_BYTES:
            return
    except OSError:
        return
    older = path[:-len(".jsonl")] + ".1.jsonl"
    os.replace(path, older)


def record(repo_root: Optional[str], event: HookEvent, result: GateResult, mode: str,
           duration_ms: Optional[float], slug: Optional[str]) -> Optional[str]:
    """Append one line for this hook call; returns the file written, or None. Never raises."""
    if not repo_root or testenv.refuses_repo_write(repo_root):
        return None
    try:
        entry = build_entry(event, result, mode, duration_ms, slug)
        repo.ensure_diagnostics_dir(repo_root)  # first: it writes the ignore-all .gitignore
        os.makedirs(transcripts_dir(repo_root), exist_ok=True)
        path = transcript_path(repo_root, slug)
        with textio.file_lock(path + ".lock"):
            if os.path.isfile(path):
                _rotate_if_large(path)
            with open(path, "a", encoding="utf-8", newline="\n") as handle:
                handle.write(json.dumps(entry, ensure_ascii=True, sort_keys=False) + "\n")
        return path
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        _LOG.debug("hook transcript not written: %s", exc)
        return None


# ---------------------------------------------------------------------------
# Reading: `along transcript view|stats`
# ---------------------------------------------------------------------------

def list_streams(repo_root: str) -> List[Dict[str, Any]]:
    """[{name, path, bytes, lines}] of the transcripts present, newest first."""
    tdir = transcripts_dir(repo_root)
    if not os.path.isdir(tdir):
        return []
    items = []
    for fname in os.listdir(tdir):
        if not fname.endswith(".jsonl") or fname.endswith(".1.jsonl"):
            continue
        path = os.path.join(tdir, fname)
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                lines = sum(1 for ln in handle if ln.strip())
            items.append({"name": fname[:-len(".jsonl")], "path": path,
                          "bytes": os.path.getsize(path), "lines": lines,
                          "mtime": os.path.getmtime(path)})
        except OSError:
            continue
    items.sort(key=lambda it: it["mtime"], reverse=True)
    return items


def load_entries(repo_root: str, slug: Optional[str]) -> List[Dict[str, Any]]:
    """Entries of a stream, the rotated generation first; malformed lines are skipped."""
    path = transcript_path(repo_root, slug)
    entries: List[Dict[str, Any]] = []
    for candidate in (path[:-len(".jsonl")] + ".1.jsonl", path):
        if not os.path.isfile(candidate):
            continue
        with open(candidate, "r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    item = json.loads(line)
                except ValueError:
                    continue
                if isinstance(item, dict):
                    entries.append(item)
    return entries


def _percentile(values: List[float], pct: float) -> Optional[float]:
    if not values:
        return None
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round(pct / 100.0 * (len(ordered) - 1)))))
    return round(ordered[idx], 1)


def _count(entries: List[Dict[str, Any]], key: str) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for e in entries:
        value = e.get(key)
        if value is None or value == "":
            continue
        counts[str(value)] = counts.get(str(value), 0) + 1
    return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))


def compute_stats(entries: List[Dict[str, Any]]) -> Dict[str, Any]:
    total = len(entries)
    denied = sum(1 for e in entries if e.get("decision") in ("deny", "ask", "force_ask"))
    durations = [float(e["duration_ms"]) for e in entries
                 if isinstance(e.get("duration_ms"), (int, float))]
    return {
        "calls": total,
        "first": entries[0].get("ts") if entries else None,
        "last": entries[-1].get("ts") if entries else None,
        "by_tool": _count(entries, "tool"),
        "by_event": _count(entries, "event"),
        "by_decision": _count(entries, "decision"),
        "by_gate": _count([e for e in entries if e.get("decision") != "allow"], "gate"),
        "deny_rate": round(denied / total, 3) if total else 0.0,
        "hook_ms_p50": _percentile(durations, 50),
        "hook_ms_p95": _percentile(durations, 95),
    }


def format_stats(name: str, stats: Dict[str, Any]) -> str:
    lines = [f"Transcript '{name}': {stats['calls']} call(s)"]
    if stats["calls"]:
        lines.append(f"  span: {stats['first']} .. {stats['last']}")
        lines.append(f"  deny/ask rate: {stats['deny_rate'] * 100:.1f}%")
        lines.append(f"  hook time: p50 {stats['hook_ms_p50']} ms, p95 {stats['hook_ms_p95']} ms")
        for title, key in (("By tool", "by_tool"), ("By event", "by_event"),
                           ("By decision", "by_decision"), ("Blocking gates", "by_gate")):
            if stats[key]:
                lines.append(f"  {title}:")
                for k, v in stats[key].items():
                    lines.append(f"    {k:<28} {v:>6}")
    return "\n".join(lines)


def format_entry(entry: Dict[str, Any]) -> str:
    ts = str(entry.get("ts") or "")[:19].replace("T", " ")
    decision = str(entry.get("decision") or "")
    gate = f" [{entry['gate']}]" if entry.get("gate") and decision != "allow" else ""
    ms = entry.get("duration_ms")
    ms_text = f"{ms:>7} ms" if isinstance(ms, (int, float)) else " " * 10
    target = _cut(entry.get("target"), AUDIT_TARGET_MAX) or ""
    verdict = decision + gate
    return (f"{ts}  {str(entry.get('event') or ''):<12} {str(entry.get('tool') or '-'):<14} "
            f"{verdict:<6} {ms_text}  {target}").rstrip()
