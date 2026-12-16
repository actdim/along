#!/usr/bin/env python3
"""
alongkit.hooks.patchparse - Pure parser for Codex V4A patches, unified diffs, and shell apply_patch invocations.
"""

from __future__ import annotations

if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along hook verify   (or: python scripts/along_exec.py hook verify)"
    )

from dataclasses import dataclass
import re
from typing import Any, List, Optional, Sequence


@dataclass(frozen=True)
class PatchOp:
    """Single file operation extracted from a patch payload."""
    op: str  # "add" | "update" | "delete" | "move"
    path: str
    move_to: Optional[str] = None
    added_text: str = ""


_V4A_ADD_RE = re.compile(r"^\*\*\*\s+Add File:\s*(.+?)\s*$")
_V4A_UPDATE_RE = re.compile(r"^\*\*\*\s+Update File:\s*(.+?)\s*$")
_V4A_DELETE_RE = re.compile(r"^\*\*\*\s+Delete File:\s*(.+?)\s*$")
_V4A_MOVE_RE = re.compile(r"^\*\*\*\s+Move to:\s*(.+?)\s*$")
_V4A_BEGIN_RE = re.compile(r"^\*\*\*\s+Begin Patch\s*$")
_V4A_END_RE = re.compile(r"^\*\*\*\s+End Patch\s*$")
_V4A_EOF_RE = re.compile(r"^\*\*\*\s+End of File\s*$")

_UNIFIED_OLD_RE = re.compile(r"^---\s+(.+?)(?:\t.*)?$")
_UNIFIED_NEW_RE = re.compile(r"^\+\+\+\s+(.+?)(?:\t.*)?$")

_APPLY_PATCH_CMD_RE = re.compile(
    r"(?:^|[|;&(\n\s])(?:\S+[/\\])?apply_patch(?:\.exe)?(?:\s|$|<<|['\"])",
    re.IGNORECASE,
)
_HEREDOC_START_RE = re.compile(
    r"<<[-~]?\s*(?:'([^']+)'|\"([^\"]+)\"|([A-Za-z0-9_]+))\s*(?:[;|&].*)?$"
)
_POWERSHELL_HERESTRING_RE = re.compile(
    r"@(['\"])\s*\r?\n(.*?)\r?\n\1@",
    re.DOTALL,
)
_INLINE_ARG_RE = re.compile(
    r"(?:^|[|;&(\n\s])(?:\S+[/\\])?apply_patch(?:\.exe)?\s+(?:'([^']*)'|\"([^\"]*)\")",
    re.DOTALL | re.IGNORECASE,
)


def _clean_path_token(raw: str) -> str:
    tok = (raw or "").strip()
    if len(tok) >= 2 and ((tok[0] == '"' and tok[-1] == '"') or (tok[0] == "'" and tok[-1] == "'")):
        tok = tok[1:-1].strip()
    return tok


def _strip_diff_prefix(raw: str, prefix: str) -> str:
    tok = _clean_path_token(raw)
    if tok == "/dev/null":
        return tok
    if tok.startswith(prefix):
        return tok[len(prefix):]
    return tok


def looks_like_patch(text: str) -> bool:
    """True when `text` carries V4A patch directives, unified diff headers, or shell apply_patch."""
    if not text or not isinstance(text, str):
        return False
    for line in text.splitlines():
        if (
            _V4A_BEGIN_RE.match(line)
            or _V4A_ADD_RE.match(line)
            or _V4A_UPDATE_RE.match(line)
            or _V4A_DELETE_RE.match(line)
        ):
            return True
    lines = text.splitlines()
    for idx in range(len(lines) - 1):
        if _UNIFIED_OLD_RE.match(lines[idx]) and _UNIFIED_NEW_RE.match(lines[idx + 1]):
            return True
    if _APPLY_PATCH_CMD_RE.search(text):
        return bool(parse_shell_apply_patch(text))
    return False


def _parse_v4a_lines(lines: Sequence[str]) -> List[PatchOp]:
    ops: List[PatchOp] = []
    cur_op: Optional[str] = None
    cur_path: str = ""
    cur_move: Optional[str] = None
    added_lines: List[str] = []
    in_patch = False
    saw_v4a = False

    def flush() -> None:
        nonlocal cur_op, cur_path, cur_move, added_lines
        if cur_op and cur_path:
            effective_op = "move" if (cur_op == "update" and cur_move) else cur_op
            ops.append(
                PatchOp(
                    op=effective_op,
                    path=cur_path,
                    move_to=cur_move,
                    added_text="\n".join(added_lines),
                )
            )
        cur_op = None
        cur_path = ""
        cur_move = None
        added_lines = []

    for line in lines:
        if _V4A_BEGIN_RE.match(line):
            saw_v4a = True
            in_patch = True
            continue
        if _V4A_END_RE.match(line):
            flush()
            in_patch = False
            continue
        if _V4A_EOF_RE.match(line):
            continue

        m_add = _V4A_ADD_RE.match(line)
        if m_add:
            saw_v4a = True
            flush()
            cur_op = "add"
            cur_path = _clean_path_token(m_add.group(1))
            in_patch = True
            continue

        m_upd = _V4A_UPDATE_RE.match(line)
        if m_upd:
            saw_v4a = True
            flush()
            cur_op = "update"
            cur_path = _clean_path_token(m_upd.group(1))
            in_patch = True
            continue

        m_del = _V4A_DELETE_RE.match(line)
        if m_del:
            saw_v4a = True
            flush()
            cur_op = "delete"
            cur_path = _clean_path_token(m_del.group(1))
            in_patch = True
            continue

        m_mov = _V4A_MOVE_RE.match(line)
        if m_mov and cur_op == "update":
            cur_move = _clean_path_token(m_mov.group(1))
            continue

        if not in_patch or cur_op is None:
            continue

        if cur_op == "add":
            if line.startswith("+"):
                added_lines.append(line[1:])
            else:
                added_lines.append(line)
        elif cur_op == "update":
            if line.startswith("+"):
                added_lines.append(line[1:])

    flush()
    return ops if saw_v4a else []


def _parse_unified_diff_lines(lines: Sequence[str]) -> List[PatchOp]:
    ops: List[PatchOp] = []
    cur_op: Optional[str] = None
    cur_path: str = ""
    cur_move: Optional[str] = None
    added_lines: List[str] = []
    in_hunk = False

    def flush() -> None:
        nonlocal cur_op, cur_path, cur_move, added_lines, in_hunk
        if cur_op and cur_path:
            ops.append(
                PatchOp(
                    op=cur_op,
                    path=cur_path,
                    move_to=cur_move,
                    added_text="\n".join(added_lines),
                )
            )
        cur_op = None
        cur_path = ""
        cur_move = None
        added_lines = []
        in_hunk = False

    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        if line.startswith("diff --git "):
            flush()
            i += 1
            continue

        if i + 1 < n:
            m_old = _UNIFIED_OLD_RE.match(line)
            m_new = _UNIFIED_NEW_RE.match(lines[i + 1])
            if m_old and m_new:
                old_p = _strip_diff_prefix(m_old.group(1), "a/")
                new_p = _strip_diff_prefix(m_new.group(1), "b/")
                flush()
                if old_p == "/dev/null" and new_p != "/dev/null":
                    cur_op = "add"
                    cur_path = new_p
                elif new_p == "/dev/null" and old_p != "/dev/null":
                    cur_op = "delete"
                    cur_path = old_p
                elif old_p == new_p:
                    cur_op = "update"
                    cur_path = new_p
                else:
                    cur_op = "move"
                    cur_path = old_p
                    cur_move = new_p
                i += 2
                continue

        if cur_op is not None:
            if line.startswith("@@"):
                in_hunk = True
                i += 1
                continue
            if in_hunk:
                if line.startswith("+"):
                    added_lines.append(line[1:])
                elif line.startswith("-") or line.startswith(" ") or line == "" or line.startswith("\\"):
                    pass
                else:
                    in_hunk = False
        i += 1

    flush()
    return ops


def _extract_heredoc_bodies(command: str) -> List[str]:
    bodies: List[str] = []
    lines = command.splitlines()
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        m = _HEREDOC_START_RE.search(line)
        if m:
            delim = m.group(1) or m.group(2) or m.group(3)
            collected: List[str] = []
            i += 1
            while i < n:
                if lines[i].strip() == delim:
                    break
                collected.append(lines[i])
                i += 1
            if collected:
                bodies.append("\n".join(collected))
        i += 1
    return bodies


def parse_shell_apply_patch(command: str) -> List[PatchOp]:
    """Extract patch operations from shell commands invoking `apply_patch`."""
    if not command or not isinstance(command, str):
        return []
    if not _APPLY_PATCH_CMD_RE.search(command):
        return []

    ops: List[PatchOp] = []

    # 1. Heredoc bodies (e.g. `apply_patch <<'EOF' ... EOF` or `cat <<'EOF' | apply_patch`)
    for body in _extract_heredoc_bodies(command):
        body_ops = _parse_raw_patch(body)
        if body_ops:
            ops.extend(body_ops)
    if ops:
        return ops

    # 2. PowerShell here-strings (`@' ... '@ | apply_patch`)
    for match in _POWERSHELL_HERESTRING_RE.finditer(command):
        body_ops = _parse_raw_patch(match.group(2))
        if body_ops:
            ops.extend(body_ops)
    if ops:
        return ops

    # 3. Direct V4A block embedded anywhere inside the apply_patch command
    v4a_ops = _parse_v4a_lines(command.splitlines())
    if v4a_ops:
        return v4a_ops

    # 4. Inline quoted patch argument (`apply_patch "*** Begin Patch\n..."`)
    for match in _INLINE_ARG_RE.finditer(command):
        arg = match.group(1) if match.group(1) is not None else (match.group(2) or "")
        if "\\n" in arg and "\n" not in arg:
            arg = arg.replace("\\r\\n", "\n").replace("\\n", "\n").replace("\\t", "\t")
        arg_ops = _parse_raw_patch(arg)
        if arg_ops:
            ops.extend(arg_ops)
    return ops


def _parse_raw_patch(text: str) -> List[PatchOp]:
    if not text or not isinstance(text, str):
        return []
    lines = text.splitlines()
    v4a_ops = _parse_v4a_lines(lines)
    if v4a_ops:
        return v4a_ops
    return _parse_unified_diff_lines(lines)


def parse_patch_operations(text: str) -> List[PatchOp]:
    """Parse V4A patches, unified diffs, or shell `apply_patch` invocations into PatchOps."""
    if not text or not isinstance(text, str):
        return []
    shell_ops = parse_shell_apply_patch(text)
    if shell_ops:
        return shell_ops
    return _parse_raw_patch(text)


def _change_item_to_op(path: str, meta: Any) -> Optional[PatchOp]:
    clean_path = str(path or "").strip()
    if not clean_path:
        return None
    if not isinstance(meta, dict):
        return PatchOp(op="update", path=clean_path)
    kind = str(meta.get("type") or meta.get("kind") or meta.get("op") or "update").strip().lower()
    move_to = str(meta.get("move_path") or meta.get("move_to") or meta.get("new_path") or "").strip() or None
    diff_text = meta.get("unified_diff") or meta.get("diff") or meta.get("patch") or ""
    added = ""
    if isinstance(diff_text, str) and diff_text.strip():
        parsed = _parse_raw_patch(diff_text)
        if parsed:
            added = "\n".join(p.added_text for p in parsed if p.added_text)
    if not added and isinstance(meta.get("content"), str):
        added = meta["content"]
    op_name = "delete" if kind == "delete" else ("add" if kind == "add" else ("move" if move_to else "update"))
    return PatchOp(op=op_name, path=clean_path, move_to=move_to, added_text=added)


def parse_structured_changes(changes: Any) -> List[PatchOp]:
    """Convert Codex `changes` dict/list tool payloads into PatchOps."""
    ops: List[PatchOp] = []
    if isinstance(changes, dict):
        for raw_path, meta in changes.items():
            op = _change_item_to_op(str(raw_path or ""), meta)
            if op is not None:
                ops.append(op)
    elif isinstance(changes, list):
        for item in changes:
            if not isinstance(item, dict):
                continue
            raw_path = item.get("path") or item.get("file_path") or item.get("Path") or ""
            op = _change_item_to_op(str(raw_path), item)
            if op is not None:
                ops.append(op)
    return ops


__all__ = (
    "PatchOp",
    "looks_like_patch",
    "parse_patch_operations",
    "parse_shell_apply_patch",
    "parse_structured_changes",
)
