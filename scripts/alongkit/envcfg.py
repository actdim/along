#!/usr/bin/env python3
"""alongkit.envcfg - Canonical .env loader and Docker Compose (${VAR}) YAML/dict interpolator."""

from __future__ import annotations

if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along --help   (or: python scripts/along_exec.py --help)"
    )

import copy
import os
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from . import repo
from .exceptions import AlongError

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*")
_LEGACY_ENV_BODY_RE = re.compile(r"^env:([A-Za-z_][A-Za-z0-9_]*)((?::-|-|:\?|\?).*)?$", re.DOTALL)


class EnvInterpolationError(AlongError, ValueError):
    """Raised when a required Compose env var is missing or a legacy ${env:...} ref is encountered."""

    def __init__(
        self,
        key_path: str,
        var_name: str,
        detail: str,
        *,
        message: Optional[str] = None,
    ) -> None:
        self.key_path = key_path
        self.var_name = var_name
        self.detail = detail
        if message is None:
            message = f"Missing required environment variable '{var_name}' referenced at '{key_path}': {detail}"
        super().__init__(message)

    @classmethod
    def legacy(
        cls,
        key_path: str,
        var_name: str,
        old_expr: str,
        new_expr: str,
        source: str = "",
    ) -> "EnvInterpolationError":
        where = f" in {source}" if source else ""
        msg = f"Unsupported reference '{old_expr}' at '{key_path}'{where}: write '{new_expr}' (Docker Compose syntax)"
        return cls(key_path=key_path, var_name=var_name, detail=msg, message=msg)


def parse_env_file(path: str) -> Dict[str, str]:
    """Parse a dotenv file into a key-value mapping without mutating os.environ."""
    result: Dict[str, str] = {}
    if not path or not os.path.isfile(path):
        return result
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            lines = handle.readlines()
    except OSError:
        return result

    for idx, line in enumerate(lines):
        if idx == 0 and line.startswith("\ufeff"):
            line = line[1:]
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("export "):
            stripped = stripped[7:].strip()
        if "=" not in stripped:
            continue
        key, val = stripped.split("=", 1)
        key = key.strip()
        if not key:
            continue
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        result[key] = val
    return result


def load_dotenv_vars(
    repo_root: Optional[str] = None,
    extra_dirs: Sequence[str] = (),
    *,
    global_dir: Optional[str] = None,
) -> Dict[str, str]:
    """Load .env files only (without os.environ), ordered lowest to highest precedence.

    Precedence (highest to lowest):
      1. extra_dirs (highest priority first, skipping duplicates of repo_root/.along and repo_root)
      2. <repo_root>/.along/.env
      3. host <global_dir>/.env (defaults to ~/.along/.env via repo.global_along_dir(); "" skips host)

    The repository root `<repo_root>/.env` belongs to the project itself and is never read.
    """
    merged: Dict[str, str] = {}
    base_canon_dirs: list[str] = []

    host_dir = repo.global_along_dir() if global_dir is None else global_dir
    if host_dir:
        merged.update(parse_env_file(os.path.join(host_dir, ".env")))

    if repo_root:
        root_abs = repo.canonical_path(repo_root)
        along_dir = repo.canonical_path(repo.state_dir(root_abs))
        base_canon_dirs.extend([root_abs, along_dir])
        merged.update(parse_env_file(os.path.join(along_dir, ".env")))

    seen_extra: set[str] = {os.path.normcase(p) for p in base_canon_dirs if p}
    ordered_extra: list[str] = []
    for directory in extra_dirs:
        if not directory:
            continue
        canon = repo.canonical_path(directory)
        norm = os.path.normcase(canon)
        if norm in seen_extra:
            continue
        seen_extra.add(norm)
        ordered_extra.append(canon)

    for directory in reversed(ordered_extra):
        merged.update(parse_env_file(os.path.join(directory, ".env")))

    return merged


def load_env_vars(
    repo_root: Optional[str] = None,
    extra_dirs: Sequence[str] = (),
    environ: Optional[Mapping[str, str]] = None,
    *,
    global_dir: Optional[str] = None,
) -> Dict[str, str]:
    """Load merged environment variables in canonical precedence order.

    Precedence (highest to lowest):
      1. environ (defaults to os.environ)
      2. closest directory .env via extra_dirs (ordered highest priority first)
      3. <repo_root>/.along/.env
      4. host <global_dir>/.env (defaults to ~/.along/.env via repo.global_along_dir())

    The repository root `<repo_root>/.env` is never read.
    """
    merged = load_dotenv_vars(repo_root=repo_root, extra_dirs=extra_dirs, global_dir=global_dir)
    env_source = os.environ if environ is None else environ
    for k, v in env_source.items():
        merged[str(k)] = str(v)
    return merged


def _find_brace_end(text: str, start: int) -> int:
    """Find matching '}' for '{' at start, skipping '$$' pairs and tracking nested '${'."""
    depth = 1
    i = start + 1
    length = len(text)
    while i < length:
        ch = text[i]
        if ch == "$" and i + 1 < length:
            nxt = text[i + 1]
            if nxt == "$":
                i += 2
                continue
            if nxt == "{":
                depth += 1
                i += 2
                continue
        if ch == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _rewrite_legacy_body(body: str) -> Tuple[str, str, str]:
    """Rewrite a legacy 'env:NAME...' expression body into Compose form.

    Returns (var_name, old_expr, new_expr).
    """
    match = _LEGACY_ENV_BODY_RE.match(body)
    if not match:
        return "", "${" + body + "}", "${" + body + "}"
    var_name = match.group(1)
    rest = match.group(2) or ""
    if rest:
        rewritten_rest, _ = rewrite_legacy_env_string(rest)
    else:
        rewritten_rest = ""
    return var_name, "${" + body + "}", "${" + var_name + rewritten_rest + "}"


def _parse_expr(body: str) -> Optional[Tuple[str, str, str]]:
    """Parse Compose expression body inside '${...}' into (var_name, op, operand).

    Returns None for legacy '${env:...}' and non-Compose forms.
    """
    if _LEGACY_ENV_BODY_RE.match(body):
        return None
    match = _IDENT_RE.match(body)
    if not match:
        return None
    var_name = match.group(0)
    rest = body[match.end():]
    if rest == "":
        return var_name, "", ""
    if rest.startswith(":-"):
        return var_name, ":-", rest[2:]
    if rest.startswith("-"):
        return var_name, "-", rest[1:]
    if rest.startswith(":?"):
        return var_name, ":?", rest[2:]
    if rest.startswith("?"):
        return var_name, "?", rest[1:]
    return None


def rewrite_legacy_env_string(value: str) -> Tuple[str, List[Tuple[str, str]]]:
    """Rewrite unescaped '${env:VAR...}' references to Compose '${VAR...}', skipping '$$' pairs.

    Returns (rewritten_string, list_of_(old_expr, new_expr)).
    """
    if not isinstance(value, str) or "${" not in value:
        return value, []
    out: List[str] = []
    changes: List[Tuple[str, str]] = []
    i = 0
    length = len(value)
    while i < length:
        if value[i] == "$" and i + 1 < length:
            if value[i + 1] == "$":
                out.append("$$")
                i += 2
                continue
            if value[i + 1] == "{":
                end = _find_brace_end(value, i + 1)
                if end != -1:
                    body = value[i + 2:end]
                    if _LEGACY_ENV_BODY_RE.match(body):
                        _, old_expr, new_expr = _rewrite_legacy_body(body)
                        out.append(new_expr)
                        changes.append((old_expr, new_expr))
                        i = end + 1
                        continue
                    parsed = _parse_expr(body)
                    if parsed is not None and parsed[2]:
                        new_op_arg, nested_changes = rewrite_legacy_env_string(parsed[2])
                        if nested_changes:
                            out.append("${" + parsed[0] + parsed[1] + new_op_arg + "}")
                            changes.extend(nested_changes)
                            i = end + 1
                            continue
                    out.append(value[i:end + 1])
                    i = end + 1
                    continue
        out.append(value[i])
        i += 1
    return "".join(out), changes


def find_legacy_env_refs(obj: Any, root_prefix: str = "") -> List[Tuple[str, str, str]]:
    """Walk raw config data and return (key_path, old_expr, rewritten_expr) for leftover '${env:...}'."""
    found: List[Tuple[str, str, str]] = []

    def _walk(node: Any, key_path: str) -> None:
        if isinstance(node, str):
            _, changes = rewrite_legacy_env_string(node)
            for old_expr, new_expr in changes:
                found.append((key_path, old_expr, new_expr))
        elif isinstance(node, dict):
            for k, v in node.items():
                ks = str(k)
                child = f"{key_path}.{ks}" if key_path else ks
                _walk(v, child)
        elif isinstance(node, (list, tuple)):
            for idx, item in enumerate(node):
                _walk(item, f"{key_path}[{idx}]")

    _walk(obj, root_prefix)
    return found


def has_env_ref(value: str) -> bool:
    """Return True if value contains at least one unescaped Compose '${VAR...}' reference."""
    if not isinstance(value, str) or "${" not in value:
        return False
    i = 0
    length = len(value)
    while i < length:
        if value[i] == "$" and i + 1 < length:
            if value[i + 1] == "$":
                i += 2
                continue
            if value[i + 1] == "{":
                end = _find_brace_end(value, i + 1)
                if end != -1:
                    body = value[i + 2:end]
                    if _parse_expr(body) is not None:
                        return True
                    i = end + 1
                    continue
        i += 1
    return False


def extract_single_env_var(value: str) -> Optional[str]:
    """Return VAR if value.strip() is exactly one bare '${VAR}' reference, else None."""
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    if not stripped.startswith("${") or not stripped.endswith("}"):
        return None
    end = _find_brace_end(stripped, 1)
    if end != len(stripped) - 1:
        return None
    parsed = _parse_expr(stripped[2:-1])
    if parsed is None:
        return None
    var_name, op, _ = parsed
    if op != "":
        return None
    return var_name


def mask_env_refs(value: str) -> str:
    """Replace each unescaped Compose '${VAR...}' reference with '***VAR***'."""
    if not isinstance(value, str) or "${" not in value:
        return value
    out: List[str] = []
    i = 0
    length = len(value)
    while i < length:
        if value[i] == "$" and i + 1 < length:
            if value[i + 1] == "$":
                out.append("$$")
                i += 2
                continue
            if value[i + 1] == "{":
                end = _find_brace_end(value, i + 1)
                if end != -1:
                    body = value[i + 2:end]
                    parsed = _parse_expr(body)
                    if parsed is not None:
                        out.append(f"***{parsed[0]}***")
                        i = end + 1
                        continue
                    out.append(value[i:end + 1])
                    i = end + 1
                    continue
        out.append(value[i])
        i += 1
    return "".join(out)


def resolve_env_string(
    value: str,
    env_map: Mapping[str, str],
    key_path: str = "",
    source: str = "",
) -> str:
    """Interpolate Docker Compose '${VAR...}' expressions and '$$' escapes inside a string.

    Supported forms:
      - $$ -> literal '$'
      - ${VAR} -> value if set, else ''
      - ${VAR:-default} -> value if set and non-empty, else default (recursively resolved)
      - ${VAR-default} -> value if set (empty string kept), else default (recursively resolved)
      - ${VAR:?err} -> value if set and non-empty, else raise EnvInterpolationError
      - ${VAR?err} -> value if set (empty string kept), else raise EnvInterpolationError

    Bare '$VAR' and non-identifier '${...}' stay literal. Legacy '${env:...}' raises
    EnvInterpolationError with the rewritten Compose syntax.
    """
    if not isinstance(value, str) or "$" not in value:
        return value
    out: List[str] = []
    i = 0
    length = len(value)
    while i < length:
        if value[i] == "$" and i + 1 < length:
            if value[i + 1] == "$":
                out.append("$")
                i += 2
                continue
            if value[i + 1] == "{":
                end = _find_brace_end(value, i + 1)
                if end != -1:
                    body = value[i + 2:end]
                    if _LEGACY_ENV_BODY_RE.match(body):
                        var_name, old_expr, new_expr = _rewrite_legacy_body(body)
                        raise EnvInterpolationError.legacy(
                            key_path=key_path,
                            var_name=var_name,
                            old_expr=old_expr,
                            new_expr=new_expr,
                            source=source,
                        )
                    parsed = _parse_expr(body)
                    if parsed is not None:
                        var_name, op, operand = parsed
                        present = var_name in env_map and env_map[var_name] is not None
                        raw_val = str(env_map[var_name]) if present else ""
                        if op == "":
                            out.append(raw_val if present else "")
                        elif op == ":-":
                            if present and raw_val != "":
                                out.append(raw_val)
                            else:
                                out.append(resolve_env_string(operand, env_map, key_path=key_path, source=source))
                        elif op == "-":
                            if present:
                                out.append(raw_val)
                            else:
                                out.append(resolve_env_string(operand, env_map, key_path=key_path, source=source))
                        elif op == ":?":
                            if present and raw_val != "":
                                out.append(raw_val)
                            else:
                                detail = (
                                    resolve_env_string(operand, env_map, key_path=key_path, source=source)
                                    if operand
                                    else ""
                                )
                                if not detail:
                                    detail = "is required and must be non-empty"
                                raise EnvInterpolationError(key_path, var_name, detail)
                        elif op == "?":
                            if present:
                                out.append(raw_val)
                            else:
                                detail = (
                                    resolve_env_string(operand, env_map, key_path=key_path, source=source)
                                    if operand
                                    else ""
                                )
                                if not detail:
                                    detail = "is required"
                                raise EnvInterpolationError(key_path, var_name, detail)
                        i = end + 1
                        continue
                    out.append(value[i:end + 1])
                    i = end + 1
                    continue
        out.append(value[i])
        i += 1
    return "".join(out)


def _is_preserved_path(
    path: Tuple[str, ...],
    preserve_paths: Sequence[Tuple[str, ...]],
) -> bool:
    for pattern in preserve_paths:
        if len(pattern) != len(path):
            continue
        if all(pat == "*" or pat == seg for pat, seg in zip(pattern, path)):
            return True
    return False


def interpolate_data(
    obj: Any,
    env_map: Mapping[str, str],
    preserve_paths: Sequence[Tuple[str, ...]] = (),
    root_prefix: str = "",
    source: str = "",
) -> Any:
    """Recursively resolve Compose '${VAR...}' strings inside nested dicts/lists.

    Paths matching any tuple in preserve_paths (supporting '*' segment wildcards;
    list items do NOT add a path segment) are deep-copied without interpolation.
    Error messages carry dotted key paths including list indices (e.g. 'stages[0].t').
    """
    def _walk(node: Any, match_path: Tuple[str, ...], key_path: str) -> Any:
        if preserve_paths and _is_preserved_path(match_path, preserve_paths):
            return copy.deepcopy(node)
        if isinstance(node, str):
            return resolve_env_string(node, env_map, key_path=key_path, source=source)
        if isinstance(node, dict):
            result: Dict[Any, Any] = {}
            for k, v in node.items():
                ks = str(k)
                child_key = f"{key_path}.{ks}" if key_path else ks
                result[k] = _walk(v, match_path + (ks,), child_key)
            return result
        if isinstance(node, list):
            return [
                _walk(item, match_path, f"{key_path}[{idx}]")
                for idx, item in enumerate(node)
            ]
        if isinstance(node, tuple):
            return tuple(
                _walk(item, match_path, f"{key_path}[{idx}]")
                for idx, item in enumerate(node)
            )
        return node

    return _walk(obj, (), root_prefix)


__all__ = [
    "EnvInterpolationError",
    "extract_single_env_var",
    "find_legacy_env_refs",
    "has_env_ref",
    "interpolate_data",
    "load_dotenv_vars",
    "load_env_vars",
    "mask_env_refs",
    "parse_env_file",
    "resolve_env_string",
    "rewrite_legacy_env_string",
]
