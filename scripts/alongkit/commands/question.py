#!/usr/bin/env python3
"""
alongkit.commands.question - Modular CLI command router for along question.

Manages file-based operator question entities (.along/.session/<slug>/questions/<id>.md).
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
import os
import sys
from typing import Any, Dict, List, Optional

from .. import entities, handoff, repo, session
from ..exceptions import CommandError

USAGE = """Usage: along question <subcommand> [args...]

Subcommands:
  list    [<slug>] [--status open|answered] [--json]
  show    <slug> <qid> [--json]
  answer  <slug> <qid> --answer "<text>" [--by <name>]
  create  [<slug>] --question "<text>" [--options "a,b"] [--recommended <a>] [--body "<text>"]"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="along question",
        description="Manage file-based agent questions for the operator.",
        allow_abbrev=False,
    )
    sub = parser.add_subparsers(dest="sub")

    p_list = sub.add_parser("list", help="List questions for an issue")
    p_list.add_argument("slug", nargs="?", help="Issue slug or canonical key")
    p_list.add_argument("--status", choices=handoff.QUESTION_STATUSES, default=None, help="Filter by status")
    p_list.add_argument("--json", action="store_true", help="Output as JSON")

    p_show = sub.add_parser("show", help="Show a question entity")
    p_show.add_argument("slug", help="Issue slug or canonical key")
    p_show.add_argument("qid", help="Question id (for example q-1)")
    p_show.add_argument("--json", action="store_true", help="Output as JSON")

    p_answer = sub.add_parser("answer", help="Record an operator answer to a question")
    p_answer.add_argument("slug", help="Issue slug or canonical key")
    p_answer.add_argument("qid", help="Question id (for example q-1)")
    p_answer.add_argument("--answer", required=True, help="Answer text")
    p_answer.add_argument("--by", default="operator-cli", help="Attribution stored in answered_by")

    p_create = sub.add_parser("create", help="Create an open question for the operator")
    p_create.add_argument("slug", nargs="?", help="Issue slug or canonical key (defaults to active session)")
    p_create.add_argument("--question", required=True, help="Question text")
    p_create.add_argument("--options", default=None, help="Comma-separated answer options")
    p_create.add_argument("--recommended", default=None, help="Recommended option")
    p_create.add_argument("--body", default="", help="Rationale or context in the question body")

    return parser


def _resolve_slug(repo_root: str, slug: Optional[str]) -> str:
    if slug:
        iss = entities.find_issue_by_slug(repo_root, slug)
        if iss:
            return str(iss["slug"])
        if os.path.isdir(session.get_session_dir(repo_root, slug)):
            return slug
        raise CommandError(
            f"No issue '{slug}' in this context. Run 'along issue find {slug}'.",
            exit_code=1,
        )
    active = session.get_active_session_slug(repo_root)
    if not active:
        raise CommandError(
            "No <slug> given and no active issue for this session; pass the issue slug.",
            exit_code=2,
        )
    return active


def _question_payload(repo_root: str, q: Dict[str, Any], include_body: bool = False) -> Dict[str, Any]:
    data = {k: v for k, v in q.items() if k not in ("body", "file_path")}
    file_path = q.get("file_path")
    if file_path:
        data["path"] = repo.normalize_posix(repo.safe_relpath(file_path, repo_root))
    if include_body:
        data["body"] = q.get("body", "")
    return data


def handle_question_command(repo_root: str, args: List[str]) -> int:
    """CLI handler for `along question <list|show|answer|create>`."""
    if not args or args[0] in ("-h", "--help", "help"):
        print(USAGE)
        return 0

    sub = args[0].lower().strip()
    if sub not in ("list", "show", "answer", "create"):
        print(f"[Error] Unknown question subcommand '{args[0]}'. Run 'along question --help'.", file=sys.stderr)
        return 2

    parsed = build_parser().parse_args(args)

    try:
        slug = _resolve_slug(repo_root, parsed.slug)

        if parsed.sub == "list":
            rows = handoff.list_questions(repo_root, slug, status=parsed.status)
            if parsed.json:
                items = [_question_payload(repo_root, q) for q in rows]
                print(json.dumps({"slug": slug, "questions": items}, indent=2))
            elif not rows:
                print(f"No questions for '{slug}'.")
            else:
                for q in rows:
                    q_text = str(q.get("question", "")).replace("\n", " ")[:80]
                    print(f"{str(q.get('id', '')):<6} {str(q.get('status', '')):<9} {q_text}")
            return 0

        if parsed.sub == "show":
            q = handoff.load_question(repo_root, slug, parsed.qid)
            if not q:
                print(f"[Error] Question '{parsed.qid}' not found for '{slug}'.", file=sys.stderr)
                return 1
            if parsed.json:
                print(json.dumps(_question_payload(repo_root, q, include_body=True), indent=2))
            else:
                print(f"ID: {q.get('id', '')}")
                print(f"Status: {q.get('status', '')}")
                print(f"Question: {q.get('question', '')}")
                options = q.get("options") or []
                if options:
                    print("Options:")
                    rec = q.get("recommended")
                    for idx, opt in enumerate(options, 1):
                        marker = " (recommended)" if rec is not None and opt == rec else ""
                        print(f"  {idx}) {opt}{marker}")
                if q.get("answer") is not None:
                    print(f"Answer: {q.get('answer')}")
                if q.get("answered_by") is not None:
                    print(f"Answered by: {q.get('answered_by')}")
                body = (q.get("body") or "").strip()
                if body:
                    print("")
                    print(body)
            return 0

        if parsed.sub == "answer":
            q = handoff.load_question(repo_root, slug, parsed.qid)
            if not q:
                print(f"[Error] Question '{parsed.qid}' not found for '{slug}'.", file=sys.stderr)
                return 1
            if q.get("status") == "answered":
                print(
                    f"[Error] Question '{parsed.qid}' is already answered by {q.get('answered_by')}.",
                    file=sys.stderr,
                )
                return 1
            ans_text = parsed.answer.strip()
            if not ans_text:
                print("[Error] --answer must not be empty.", file=sys.stderr)
                return 2
            handoff.answer_question(repo_root, slug, parsed.qid, ans_text, answered_by=parsed.by)
            print(f"-> Answered {parsed.qid} for '{slug}'.")
            return 0

        if parsed.sub == "create":
            q_text = parsed.question.strip()
            if not q_text:
                print("[Error] --question must not be empty.", file=sys.stderr)
                return 2
            options: Optional[List[str]] = None
            if parsed.options is not None:
                parsed_opts = [o.strip() for o in parsed.options.split(",") if o.strip()]
                options = parsed_opts or None
            recommended = parsed.recommended.strip() if parsed.recommended is not None else None
            if recommended == "":
                recommended = None
            if recommended is not None and options is not None and recommended not in options:
                print("[Error] --recommended must be one of --options.", file=sys.stderr)
                return 2
            created = handoff.create_question(
                repo_root,
                slug,
                q_text,
                options=options,
                recommended=recommended,
                body=parsed.body,
            )
            q_path = os.path.join(handoff.get_questions_dir(repo_root, slug), f"{created['id']}.md")
            rel_path = repo.normalize_posix(repo.safe_relpath(q_path, repo_root))
            print(f"-> Created question {created['id']} for '{slug}': {rel_path}")
            print("   Stop this run now; the operator's answer appears in your next brief.")
            return 0

    except CommandError as exc:
        print(f"[Error] {exc.message}", file=sys.stderr)
        return exc.exit_code
    except ValueError as exc:
        print(f"[Error] {exc}", file=sys.stderr)
        return 2

    return 2
