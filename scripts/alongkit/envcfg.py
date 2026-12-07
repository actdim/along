#!/usr/bin/env python3
"""alongkit.envcfg - Canonical .env loader and ${env:VAR:-default} YAML/dict interpolator."""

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
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple

from . import repo

#: Matches ${env:VAR} and ${env:VAR:-default} only; bare JS ${foo} literals are never matched.
ENV_VAR_RE = re.compile(r"\$\{env:([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")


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
) -> Dict[str, str]:
    """Load .env files only (without os.environ), ordered lowest to highest precedence.

    Precedence (highest to lowest):
      1. extra_dirs (highest priority first, skipping duplicates of repo_root/.along)
      2. <repo_root>/.along/.env
      3. <repo_root>/.env
    """
    merged: Dict[str, str] = {}
    base_canon_dirs: list[str] = []

    if repo_root:
        root_abs = repo.canonical_path(repo_root)
        along_dir = repo.canonical_path(repo.state_dir(root_abs))
        base_canon_dirs.extend([root_abs, along_dir])
        merged.update(parse_env_file(os.path.join(root_abs, ".env")))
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
) -> Dict[str, str]:
    """Load merged environment variables in canonical precedence order.

    Precedence (highest to lowest):
      1. environ (defaults to os.environ)
      2. closest directory .env via extra_dirs (ordered highest priority first)
      3. <repo_root>/.along/.env
      4. <repo_root>/.env
    """
    merged = load_dotenv_vars(repo_root=repo_root, extra_dirs=extra_dirs)
    env_source = os.environ if environ is None else environ
    for k, v in env_source.items():
        merged[str(k)] = str(v)
    return merged


def has_env_ref(value: str) -> bool:
    """Return True if value contains at least one ${env:VAR} or ${env:VAR:-default} placeholder."""
    return bool(ENV_VAR_RE.search(value))


def resolve_env_string(value: str, env_map: Mapping[str, str]) -> str:
    """Interpolate ${env:VAR} and ${env:VAR:-default} occurrences inside a string.

    Leaves bare ${...} expressions (such as JS template literals) untouched.
    """
    if not isinstance(value, str) or "${env:" not in value:
        return value

    def _replace(match: re.Match[str]) -> str:
        key = match.group(1)
        default = match.group(2)
        resolved = env_map.get(key)
        if resolved is not None and resolved != "":
            return str(resolved)
        if default is not None:
            return default
        return ""

    return ENV_VAR_RE.sub(_replace, value)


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
) -> Any:
    """Recursively resolve ${env:VAR} strings inside nested dicts/lists.

    Paths matching any tuple in preserve_paths (supporting '*' segment wildcards)
    are deep-copied without interpolation.
    """
    def _walk(node: Any, path: Tuple[str, ...]) -> Any:
        if preserve_paths and _is_preserved_path(path, preserve_paths):
            return copy.deepcopy(node)
        if isinstance(node, str):
            return resolve_env_string(node, env_map)
        if isinstance(node, dict):
            return {k: _walk(v, path + (str(k),)) for k, v in node.items()}
        if isinstance(node, list):
            return [_walk(item, path) for item in node]
        if isinstance(node, tuple):
            return tuple(_walk(item, path) for item in node)
        return node

    return _walk(obj, ())


__all__ = [
    "ENV_VAR_RE",
    "has_env_ref",
    "interpolate_data",
    "load_dotenv_vars",
    "load_env_vars",
    "parse_env_file",
    "resolve_env_string",
]
