#!/usr/bin/env python3
"""
alongkit.commands.transcript - `along transcript view|stats`: read the opt-in hook
transcript (`.along/diagnostics/transcripts/<slug>.jsonl`). [feat--hook-transcript-stream]
"""

from __future__ import annotations
if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: python .along/scripts/test.py"
    )

import json
from typing import List, Optional

from .common import flag_value

_ISSUE_TYPES = ("feat", "bug", "debt", "task", "docs", "spike")

USAGE = """Usage: along transcript view [<slug>] [--limit N] [--json]
       along transcript stats [<slug>] [--json]
       along transcript list [--json]
  Read the hook transcript, one line per tool call the hooks saw (tool, target,
  decision, gate, hook time). Recording is opt-in: hooks.record_transcript: true in
  .along/config.yaml, along_hook.py --transcript, or ALONG_HOOK_TRANSCRIPT=1.
  <slug> defaults to the issue this session is bound to; '_unbound' names calls made
  with no issue bound."""


def _positional(args: List[str]) -> Optional[str]:
    skip = False
    for a in args:
        if skip:
            skip = False
            continue
        if a == "--limit":
            skip = True
            continue
        if not a.startswith("-"):
            return a
    return None


def _resolve_name(repo_root: str, args: List[str]) -> Optional[str]:
    from alongkit import session
    from alongkit.hooks import transcript

    given = _positional(args)
    if given:
        # An issue key (`feat--x`) names the same stream as its slug (`x`).
        prefix, sep, rest = given.partition("--")
        if sep and prefix in _ISSUE_TYPES:
            given = rest
        return transcript.stream_name(given)
    try:
        _ctx, slug = session.resolve_bound(repo_root)
    except (OSError, ValueError, KeyError, TypeError):
        slug = None
    return transcript.stream_name(slug) if slug else None


def _print_list(repo_root: str, as_json: bool) -> int:
    from alongkit.hooks import transcript

    streams = transcript.list_streams(repo_root)
    if as_json:
        print(json.dumps([{k: v for k, v in s.items() if k != "path"} for s in streams], indent=2))
        return 0
    if not streams:
        print("No hook transcripts recorded (.along/diagnostics/transcripts/). "
              "Turn recording on with hooks.record_transcript: true.")
        return 0
    print("Hook transcripts:")
    for s in streams:
        print(f"  {s['name']:<40} {s['lines']:>6} call(s)  {s['bytes']:>9,} B")
    return 0


def handle_transcript_command(repo_root: str, args: List[str]) -> int:
    if not args or args[0] in ("-h", "--help", "help"):
        print(USAGE)
        return 0

    from alongkit.hooks import transcript

    subcmd, rest = args[0].lower(), args[1:]
    as_json = "--json" in rest
    if subcmd == "list":
        return _print_list(repo_root, as_json)
    if subcmd not in ("view", "stats"):
        print(f"Unknown transcript subcommand: {subcmd}\n{USAGE}")
        return 2

    name = _resolve_name(repo_root, rest)
    if not name:
        print("No issue is bound to this session; name one (along transcript "
              f"{subcmd} <slug>) or pick from the list below.\n")
        _print_list(repo_root, False)
        return 1
    entries = transcript.load_entries(repo_root, name)

    if subcmd == "stats":
        stats = transcript.compute_stats(entries)
        if as_json:
            print(json.dumps(dict(stats, name=name), indent=2))
        else:
            print(transcript.format_stats(name, stats))
        return 0

    limit_raw = flag_value(rest, "--limit")
    limit = 50
    if limit_raw is not None:
        try:
            limit = int(limit_raw)
        except ValueError:
            print(f"--limit expects a number, got '{limit_raw}'")
            return 2
    shown = entries[-limit:] if limit > 0 else entries
    if as_json:
        print(json.dumps(shown, indent=2))
        return 0
    if not entries:
        print(f"Transcript '{name}' is empty or missing.")
        return 0
    print(f"Transcript '{name}': last {len(shown)} of {len(entries)} call(s)")
    for entry in shown:
        print(transcript.format_entry(entry))
    return 0
