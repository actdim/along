#!/usr/bin/env python3
"""
alongkit.commands.permissions - Modular CLI command router for along permissions.
[feat--along-command-permission-allowlist]
"""

from __future__ import annotations
if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: python .along/scripts/test.py"
    )

import argparse
import json
import sys
from typing import List

from alongkit import permissions
from alongkit.exceptions import ValidationError
from .common import check_unknown_args


def _print_help() -> None:
    print("Usage: along permissions <list|rule> [options]")
    print("  list [--format table|claude-settings|json] [--tool Bash|PowerShell]  Print the permission rules along commands need")
    print("  rule [--json] [--] <along words...>  Name the rule one along command needs (allow, ask or none)")


def build_parser() -> argparse.ArgumentParser:
    """Build argparse parser for `along permissions list`."""
    parser = argparse.ArgumentParser(
        prog="along permissions list",
        description="Print the permission rules along commands need.",
        allow_abbrev=False,
    )
    parser.add_argument(
        "--format",
        choices=("table", "claude-settings", "json"),
        default="table",
        help="Output format (default: table)",
    )
    parser.add_argument(
        "--tool",
        choices=permissions.VALID_TOOLS,
        default="Bash",
        help="Tool prefix for claude-settings output (default: Bash)",
    )
    return parser


def _handle_list(args: List[str]) -> int:
    parser = build_parser()
    parsed, extra = parser.parse_known_args(args)
    check_unknown_args(extra, "along permissions list")

    if parsed.format == "table":
        print(permissions.render_table())
        return 0
    if parsed.format == "claude-settings":
        sys.stdout.write(permissions.render_claude_settings(parsed.tool))
        return 0

    rows = [
        {
            "words": " ".join(rule.words),
            "tier": rule.tier,
            "patterns": list(permissions.rule_patterns(rule)),
            "reason": rule.reason,
        }
        for rule in permissions.RULES
    ]
    rows.append(
        {
            "words": "commit --push",
            "tier": "ask",
            "patterns": list(permissions.PUSH_ASK_PATTERNS),
            "reason": permissions.PUSH_ASK_REASON,
        }
    )
    print(json.dumps(rows, indent=2))
    return 0


def _handle_rule(args: List[str]) -> int:
    rest = list(args)
    as_json = False
    if rest and rest[0] == "--json":
        as_json = True
        rest = rest[1:]
    if rest and rest[0] == "--":
        rest = rest[1:]

    if not rest:
        raise ValidationError(
            "along permissions rule needs the command words, e.g. 'along permissions rule -- issue create'."
        )

    result = permissions.classify(rest)
    if as_json:
        print(
            json.dumps(
                {
                    "tier": result.tier,
                    "patterns": list(result.patterns),
                    "reason": result.reason,
                },
                indent=2,
            )
        )
        return 0

    rendered = ", ".join(permissions.tool_wrap(p) for p in result.patterns) or "(no rule)"
    print(f"{result.tier}: {rendered} - {result.reason}")
    return 0


def handle_permissions_command(repo_root: str, args: List[str]) -> int:
    """Dispatch `along permissions` subcommands; reads and writes no files."""
    del repo_root
    if not args or args[0] in ("-h", "--help", "help"):
        _print_help()
        return 0

    sub = args[0].lower()
    if sub == "list":
        return _handle_list(args[1:])
    if sub == "rule":
        return _handle_rule(args[1:])

    raise ValidationError(
        f"Unknown permissions subcommand '{sub}'. Run 'along permissions --help'."
    )
