#!/usr/bin/env python3
"""
alongkit.commands.telemetry - Telemetry spool status, endpoint verification, and WAL flushing.
[debt--split-along-exec-and-entities]
"""

from __future__ import annotations
if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: python .along/scripts/test.py"
    )

import json
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

from alongkit.exceptions import CommandError

from .. import repo


def _get_active_telemetry_endpoint(explicit_endpoint: Optional[str] = None, repo_root: Optional[str] = None) -> str:
    """Endpoint for `along telemetry status|flush`.

    Order: `--endpoint`, `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`, `ALONG_TELEMETRY_ENDPOINT`, then the
    exporter's own resolution (`OTEL_EXPORTER_OTLP_ENDPOINT` + `/v1/traces`, `ALONG_OPENOBSERVE_ENDPOINT`,
    repo `telemetry:` config, default). Variables come from os.environ, `.along/.env`, `~/.along/.env`.
    """
    from alongkit.telemetry.otlp import resolve_telemetry_config, telemetry_env

    if explicit_endpoint:
        return explicit_endpoint
    env = telemetry_env(repo_root)
    env_traces = (env.get("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT") or "").strip()
    if env_traces:
        return env_traces
    along_ep = (env.get("ALONG_TELEMETRY_ENDPOINT") or "").strip()
    if along_ep:
        return along_ep
    return str(resolve_telemetry_config(repo_root=repo_root)["endpoint"])


def _test_endpoint_connectivity(
    endpoint: str,
    timeout: float = 1.5,
    headers: Optional[Dict[str, str]] = None,
) -> Tuple[bool, str]:
    """Probe the endpoint with an empty OTLP payload and the configured headers.

    Returns (reachable, detail). HTTP 401/403 is reachable but reported as an authentication failure.
    """
    import urllib.error
    import urllib.request
    from alongkit.telemetry.otlp import build_otlp_payload

    payload = build_otlp_payload(service_name="actdim-along", resource_attrs={}, spans=[])
    data = json.dumps(payload, ensure_ascii=True).encode("utf-8")
    req_headers = dict(headers or {})
    req_headers["Content-Type"] = "application/json"
    req = urllib.request.Request(
        url=endpoint,
        data=data,
        headers=req_headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = getattr(resp, "status", 200)
            return True, f"HTTP {status}"
    except urllib.error.HTTPError as exc:
        return True, f"HTTP {exc.code}"
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        reason = getattr(exc, "reason", str(exc))
        return False, str(reason)


_AUTH_REJECTED_CODES = ("HTTP 401", "HTTP 403")


def _telemetry_status(repo_root: str, args: List[str]):
    as_json = "--json" in args
    explicit_endpoint = None
    idx = 0
    while idx < len(args):
        if args[idx] in ("--endpoint", "-e") and idx + 1 < len(args):
            explicit_endpoint = args[idx + 1]
            idx += 2
        else:
            idx += 1

    from alongkit.telemetry.otlp import resolve_telemetry_config

    endpoint = _get_active_telemetry_endpoint(explicit_endpoint, repo_root=repo_root)
    probe_headers = resolve_telemetry_config(repo_root=repo_root)["headers"]
    spool_dir = os.path.join(repo_root, ".along", "telemetry", "spool")

    wal_files: List[Tuple[str, int]] = []
    total_bytes = 0
    if os.path.isdir(spool_dir):
        try:
            for entry in sorted(os.scandir(spool_dir), key=lambda e: e.name):
                if entry.is_file() and entry.name.endswith(".wal"):
                    size = entry.stat().st_size
                    wal_files.append((entry.name, size))
                    total_bytes += size
        except OSError:
            pass

    connected, conn_detail = _test_endpoint_connectivity(endpoint, timeout=1.5, headers=probe_headers)
    auth_ok = connected and conn_detail not in _AUTH_REJECTED_CODES

    if as_json:
        result = {
            "wal_count": len(wal_files),
            "total_bytes": total_bytes,
            "endpoint": endpoint,
            "connected": connected,
            "auth_ok": auth_ok,
            "endpoint_status": conn_detail,
            "spool_dir": spool_dir,
            "wal_files": [{"name": name, "size_bytes": sz} for name, sz in wal_files],
        }
        print(json.dumps(result, indent=2))
    else:
        if not connected:
            conn_str = f"unreachable ({conn_detail})"
        elif not auth_ok:
            conn_str = f"authentication rejected ({conn_detail}): check OTEL_EXPORTER_OTLP_HEADERS"
        else:
            conn_str = f"connected ({conn_detail})"
        print("Along Telemetry Status:")
        print(f"  Endpoint:      {endpoint} [{conn_str}]")
        print(f"  Spool Dir:     {spool_dir}")
        print(f"  Pending WALs:  {len(wal_files)} file(s)")
        print(f"  Spooled Size:  {total_bytes} bytes")
        if wal_files:
            print("  WAL Files:")
            for name, sz in wal_files:
                print(f"    - {name} ({sz} bytes)")
    return 0


def _telemetry_flush(repo_root: str, args: List[str]):
    explicit_endpoint = None
    idx = 0
    while idx < len(args):
        if args[idx] in ("--endpoint", "-e") and idx + 1 < len(args):
            explicit_endpoint = args[idx + 1]
            idx += 2
        else:
            idx += 1

    endpoint = _get_active_telemetry_endpoint(explicit_endpoint, repo_root=repo_root)
    spool_dir = os.path.join(repo_root, ".along", "telemetry", "spool")

    wal_paths: List[str] = []
    if os.path.isdir(spool_dir):
        try:
            for entry in sorted(os.scandir(spool_dir), key=lambda e: e.name):
                if entry.is_file() and entry.name.endswith(".wal"):
                    wal_paths.append(entry.path)
        except OSError:
            pass

    if not wal_paths:
        print("No pending telemetry spans in spool.")
        return 0

    from alongkit.telemetry.otlp import OTLPExporter

    all_spans: List[Dict[str, Any]] = []
    valid_wal_paths: List[str] = []
    for p in wal_paths:
        try:
            with open(p, "r", encoding="utf-8") as f:
                file_has_spans = False
                for line in f:
                    line = line.strip()
                    if line:
                        try:
                            span_dict = json.loads(line)
                            all_spans.append(span_dict)
                            file_has_spans = True
                        except json.JSONDecodeError:
                            pass
                if file_has_spans:
                    valid_wal_paths.append(p)
                else:
                    try:
                        os.remove(p)
                    except OSError:
                        pass
        except OSError:
            pass

    if not all_spans:
        print("No pending telemetry spans in spool.")
        return 0

    exporter = OTLPExporter(endpoint=endpoint, timeout=5.0, repo_root=repo_root)
    success = exporter.export(all_spans, spool_on_failure=False)
    if success:
        for p in valid_wal_paths:
            try:
                os.remove(p)
            except OSError:
                pass
        print(f"Successfully flushed {len(all_spans)} telemetry span(s) to {endpoint}.")
        return 0
    else:
        raise CommandError(
            f"Failed to flush {len(all_spans)} telemetry span(s) to {endpoint}: network or endpoint failure."
        )


def handle_telemetry_command(repo_root: Optional[str], args: List[str]):
    effective_root = repo_root or repo.find_repo_root() or os.getcwd()
    sub = args[0].lower() if args else "status"

    if sub in ("-h", "--help", "help"):
        print("Usage: along telemetry [status|flush] [options]")
        print("")
        print("Commands:")
        print("  status [--json] [--endpoint <url>]  Report pending WAL spool files and endpoint connectivity")
        print("  flush  [--endpoint <url>]           Export pending spans from WAL spool to OTLP endpoint")
        return 0

    if sub == "status":
        return _telemetry_status(effective_root, args[1:])
    elif sub == "flush":
        return _telemetry_flush(effective_root, args[1:])
    else:
        raise CommandError(f"Unknown telemetry subcommand: '{sub}'. Run 'along telemetry --help'.")
