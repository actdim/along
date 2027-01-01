#!/usr/bin/env python3
"""alongkit.runtime_inventory - Probe installed agent runtime CLIs and cached adapters.

Reads CLI `--version` output (bounded by a 5 s timeout) and bounded package.json metadata
next to resolved shims so agents can inspect runtime versions and package variants via
`along doctor runtimes [--json]` instead of reading external package caches or shims.
"""

from __future__ import annotations

if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along doctor runtimes   (or: python scripts/along_exec.py doctor runtimes)"
    )

import json
import os
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from . import proc, runtime, service_config, textio

CLI_PROBE_TIMEOUT = 5.0

#: Canonical runtime CLIs reported by `along doctor runtimes` (RUNNER_MAP minus aliases/generic).
RUNTIME_CLIS: Dict[str, Dict[str, Any]] = {
    "claude": {
        "packages": ("@anthropic-ai/claude-code",),
    },
    "codex": {
        "packages": ("@openai/codex",),
    },
    "opencode": {
        "packages": ("@opencode/cli", "opencode-ai"),
        "deprecated": {"opencode-ai": "@opencode/cli"},
        "min_version": runtime.OPENCODE_MIN_VERSION,
    },
    "pi": {
        "packages": ("@mariozechner/pi-coding-agent",),
    },
    "dsh": {
        "packages": ("@deepseek-ai/dsh",),
    },
}

_CODEX_ACP_PACKAGE = "@agentclientprotocol/codex-acp"


def parse_semver(raw: str) -> Optional[Tuple[int, int, int]]:
    """Extract the first major.minor.patch tuple from `raw`, or None."""
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", raw or "")
    if not match:
        return None
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def _env_value(env: Mapping[str, str], key: str) -> str:
    """Case-insensitive environment lookup returning a stripped string, or ''."""
    if key in env:
        val = env.get(key)
        return val.strip() if isinstance(val, str) else ""
    key_lower = key.lower()
    for k, val in env.items():
        if isinstance(k, str) and k.lower() == key_lower and isinstance(val, str):
            return val.strip()
    return ""


def _read_package_json(path: str) -> Optional[Dict[str, Any]]:
    """Parse a package.json file into a dict, or return None if missing or malformed."""
    if not os.path.isfile(path):
        return None
    try:
        data = json.loads(textio.read_text(path, strict=False))
    except (OSError, ValueError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def _is_within_dir(path: str, root: str) -> bool:
    """True when canonical `path` lies inside canonical `root`."""
    try:
        p_canon = os.path.normcase(os.path.realpath(path))
        r_canon = os.path.normcase(os.path.realpath(root))
        return os.path.commonpath([p_canon, r_canon]) == r_canon
    except ValueError:
        return False


def _package_parts(pkg: str) -> Tuple[str, ...]:
    return tuple(part for part in pkg.split("/") if part)


def _subdirs(path: str) -> List[str]:
    try:
        return [p for p in (os.path.join(path, n) for n in sorted(os.listdir(path))) if os.path.isdir(p)]
    except OSError:
        return []


def _pnpm_global_node_modules(global_dir: str) -> List[str]:
    """`node_modules` folders of pnpm's global installs.

    pnpm 10 and older keep one per layout version (`global/5/node_modules`); newer versions
    keep one per install (`global/v11/<install>/node_modules`).
    """
    found: List[str] = []
    for slot in _subdirs(global_dir):
        shared = os.path.join(slot, "node_modules")
        if os.path.isdir(shared):
            found.append(shared)
            continue
        found.extend(nm for nm in (os.path.join(d, "node_modules") for d in _subdirs(slot)) if os.path.isdir(nm))
    return found


def npm_package_of(
    exe: str,
    candidates: Sequence[str],
    env: Mapping[str, str],
) -> Optional[Tuple[str, str]]:
    """Return `(package_name, version)` for the global npm/pnpm install owning `exe`, or None."""
    if not exe or not candidates:
        return None
    shim_dir = os.path.dirname(os.path.abspath(exe))
    search_roots: List[str] = [
        os.path.join(shim_dir, "node_modules"),
        os.path.join(os.path.dirname(shim_dir), "lib", "node_modules"),
    ]
    pnpm_home = _env_value(env, "PNPM_HOME")
    if pnpm_home and _is_within_dir(exe, pnpm_home):
        search_roots.extend(_pnpm_global_node_modules(os.path.join(pnpm_home, "global")))

    for nm_root in search_roots:
        for pkg in candidates:
            pkg_json = os.path.join(nm_root, *_package_parts(pkg), "package.json")
            data = _read_package_json(pkg_json)
            if data is None:
                continue
            raw_name = data.get("name")
            if raw_name and str(raw_name) != pkg:
                continue
            version = str(data.get("version") or "")
            return (str(raw_name or pkg), version)
    return None


def cached_codex_acp(env: Mapping[str, str], home: str) -> Optional[Dict[str, str]]:
    """Return `{"version", "dir"}` for the newest cached `@agentclientprotocol/codex-acp` in `_npx`."""
    from .hooks import containment

    pkg_parts = _package_parts(_CODEX_ACP_PACKAGE)
    best: Optional[Tuple[float, str, str]] = None
    for cache_root in containment.package_cache_roots(home, env):
        npx_dir = os.path.join(cache_root, "_npx")
        if not os.path.isdir(npx_dir):
            continue
        try:
            entries = sorted(os.listdir(npx_dir))
        except OSError:
            continue
        for entry in entries:
            pkg_dir = os.path.join(npx_dir, entry, "node_modules", *pkg_parts)
            pkg_json = os.path.join(pkg_dir, "package.json")
            data = _read_package_json(pkg_json)
            if data is None:
                continue
            version = str(data.get("version") or "")
            try:
                mtime = os.path.getmtime(pkg_json)
            except OSError:
                mtime = 0.0
            key = (mtime, pkg_dir, version)
            if best is None or key[:2] > best[:2]:
                best = key
    if best is None:
        return None
    return {"version": best[2], "dir": best[1]}


def probe_cli(rt: str, env: Optional[Mapping[str, str]] = None) -> Dict[str, Any]:
    """Probe one runtime CLI (`--version` + global package metadata + compatibility hints)."""
    env_map: Mapping[str, str] = os.environ if env is None else env
    spec = RUNTIME_CLIS.get(rt) or {}
    binary = service_config.resolve_runner_binary(rt)
    if not binary:
        return {
            "runtime": rt,
            "binary": None,
            "found": False,
            "version": None,
            "raw": "",
            "package": None,
            "package_version": None,
            "hints": [],
        }

    res = proc.run_capture([binary, "--version"], timeout=CLI_PROBE_TIMEOUT, check=False)
    raw = f"{res.stdout or ''} {res.stderr or ''}".strip()
    parsed = parse_semver(raw)
    version = ".".join(str(part) for part in parsed) if parsed is not None else None

    pkg_info = npm_package_of(binary, spec.get("packages") or (), env_map)
    pkg_name = pkg_info[0] if pkg_info else None
    pkg_version = pkg_info[1] if pkg_info else None

    hints: List[str] = []
    min_version_str = spec.get("min_version")
    if min_version_str and parsed is not None:
        min_ver = parse_semver(str(min_version_str))
        if min_ver is not None and parsed < min_ver:
            hints.append(
                f"{rt} {version} is below the supported minimum {min_version_str}; upgrade it."
            )
    deprecated = spec.get("deprecated") or {}
    if pkg_name and pkg_name in deprecated:
        replacement = deprecated[pkg_name]
        hints.append(
            f"{rt} is installed from the deprecated package '{pkg_name}'; "
            f"install '{replacement}' instead."
        )

    return {
        "runtime": rt,
        "binary": binary,
        "found": True,
        "version": version,
        "raw": raw,
        "package": pkg_name,
        "package_version": pkg_version,
        "hints": hints,
    }


def inventory(
    env: Optional[Mapping[str, str]] = None,
    home: Optional[str] = None,
) -> Dict[str, Any]:
    """Return JSON-serializable runtime CLI and cached `codex-acp` inventory."""
    env_map: Mapping[str, str] = os.environ if env is None else env
    home_dir = home or _env_value(env_map, "HOME") or _env_value(env_map, "USERPROFILE") or os.path.expanduser("~")
    return {
        "runtimes": [probe_cli(rt, env=env_map) for rt in RUNTIME_CLIS],
        "codex_acp": cached_codex_acp(env_map, home_dir),
    }


__all__ = (
    "CLI_PROBE_TIMEOUT",
    "RUNTIME_CLIS",
    "cached_codex_acp",
    "inventory",
    "npm_package_of",
    "parse_semver",
    "probe_cli",
)
