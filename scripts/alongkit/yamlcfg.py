#!/usr/bin/env python3
"""alongkit.yamlcfg - Shared YAML parsing, secret guarding, editing, and legacy migration engine.

Serves both host-level configuration (`alongkit.hostconfig`) and repository-level configuration
(`alongkit.repoconfig`) from one implementation with zero duplicated migration logic.
"""

from __future__ import annotations

if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along --help   (or: python scripts/along_exec.py --help)"
    )

import copy
from dataclasses import dataclass
from datetime import datetime, timezone
import functools
import io
import json
import os
import re
import tempfile
from typing import Any, Callable, Dict, List, Literal, Mapping, Optional, Sequence, Tuple

from . import bootstrap, envcfg, proc, repo, textio
from .exceptions import AlongError

SECRET_EXACT_KEYS: frozenset[str] = frozenset({
    "bot_token",
    "cookie_secret",
    "session_secret",
})
SECRET_SUFFIXES: Tuple[str, ...] = ("token", "secret", "password", "api_key")

#: Legacy repository config filenames in lowest-to-highest precedence order.
LEGACY_REPO_FILES: Tuple[str, ...] = (
    "along.json",
    "along.yaml",
    "along.yml",
    ".along/config.json",
    ".along/config.yml",
)

#: Legacy `along env` filenames migrated into `config.yaml` and `.env`.
LEGACY_ENV_YAML_NAME: str = "env.yaml"
LEGACY_SECRETS_ENV_NAME: str = "secrets.env"
ENV_CONFIG_NAME: str = "config.yaml"
ENV_DOTENV_NAME: str = ".env"
_ENV_SECTION_KEYS: Tuple[str, ...] = (
    "name",
    "repo",
    "branch",
    "runtimes",
    "egress_allowlist",
    "extra_hosts",
    "image",
    "gvisor",
)

#: Module flag flipped to True only when `ruamel.yaml` is actually imported.
_yaml_imported: bool = False


class YamlConfigError(AlongError, ValueError):
    """Raised when a YAML/JSON configuration file cannot be parsed or fails validation."""

    def __init__(self, message: str, *, path: Optional[str] = None, line: Optional[int] = None) -> None:
        self.path = path
        self.line = line
        self.raw_message = message
        if path and line:
            formatted = f"{path}:{line}: {message}"
        elif path:
            formatted = f"{path}: {message}"
        elif line:
            formatted = f"line {line}: {message}"
        else:
            formatted = message
        super().__init__(formatted)


@dataclass(frozen=True)
class MigrationResult:
    """Result of migrating legacy host or repository configuration into `config.yaml`."""

    status: Literal["none", "noop", "migrated", "stale-json", "stale-legacy"]
    yaml_path: Optional[str]
    backup_path: Optional[str]
    moved_env_vars: Tuple[str, ...]
    legacy_keys: Tuple[str, ...]
    warnings: Tuple[str, ...]
    rewritten_keys: Tuple[str, ...] = ()


def _require_yaml() -> Any:
    """Single import site for `ruamel.yaml`, keeping absent-config fast paths import-free."""
    global _yaml_imported
    mod = bootstrap.require("ruamel.yaml")
    _yaml_imported = True
    return mod


def to_plain(obj: Any) -> Any:
    """Recursively convert ruamel CommentedMap/CommentedSeq containers into plain Python types."""
    if isinstance(obj, Mapping):
        return {str(k): to_plain(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [to_plain(item) for item in obj]
    if isinstance(obj, tuple):
        return [to_plain(item) for item in obj]
    return obj


def deep_merge_dicts(base: Mapping[str, Any], override: Mapping[str, Any]) -> Dict[str, Any]:
    """Deep-merge `override` onto a copy of `base` without mutating either input."""
    merged: Dict[str, Any] = copy.deepcopy(dict(base))
    for k, v in override.items():
        if isinstance(v, Mapping) and isinstance(merged.get(k), Mapping):
            merged[k] = deep_merge_dicts(merged[k], v)
        else:
            merged[k] = copy.deepcopy(v)
    return merged


def is_secret_key(
    key: str,
    *,
    exact_keys: frozenset[str] = SECRET_EXACT_KEYS,
    suffixes: Sequence[str] = SECRET_SUFFIXES,
) -> bool:
    """Return True when `key` looks like a secret field (including `*_env` variants)."""
    low = key.strip().lower()
    if not low:
        return False
    # Check both exact key and base name without trailing '_env' so '*_api_key_env' cannot bypass the guard.
    candidates = (low, low[:-4]) if low.endswith("_env") and len(low) > 4 else (low,)
    for cand in candidates:
        if cand in exact_keys or any(cand.endswith(sfx) for sfx in suffixes):
            return True
    return False


def _is_special_secret_path(dotted: str, prefix: str, key: str) -> bool:
    if dotted.lower() == "telemetry.openobserve.auth":
        return True
    low_key = key.lower()
    low_prefix = prefix.lower()
    if low_key == "authorization" and (low_prefix == "headers" or low_prefix.endswith(".headers")):
        return True
    return False


def _is_literal_secret_value(val: Any) -> bool:
    if val is None:
        return False
    if isinstance(val, str):
        return bool(val.strip()) and not envcfg.has_env_ref(val)
    return True


def check_secrets(
    raw: Any,
    prefix: str = "",
    *,
    exact_keys: frozenset[str] = SECRET_EXACT_KEYS,
    suffixes: Sequence[str] = SECRET_SUFFIXES,
) -> List[str]:
    """Return dotted key paths for any literal non-empty secret values in `raw`."""
    found: List[str] = []
    if isinstance(raw, Mapping):
        for raw_key, val in raw.items():
            key = str(raw_key).strip()
            dotted = f"{prefix}.{key}" if prefix else key
            if is_secret_key(key, exact_keys=exact_keys, suffixes=suffixes) or _is_special_secret_path(dotted, prefix, key):
                if _is_literal_secret_value(val):
                    found.append(dotted)
                continue
            found.extend(check_secrets(val, prefix=dotted, exact_keys=exact_keys, suffixes=suffixes))
    elif isinstance(raw, Sequence) and not isinstance(raw, (str, bytes)):
        for idx, item in enumerate(raw):
            found.extend(
                check_secrets(
                    item,
                    prefix=f"{prefix}[{idx}]" if prefix else f"[{idx}]",
                    exact_keys=exact_keys,
                    suffixes=suffixes,
                )
            )
    return found


@functools.lru_cache(maxsize=64)
def parse_yaml_cached(canon_path: str, mtime_ns: int, size: int) -> Dict[str, Any]:
    """Parse and cache raw YAML mapping keyed by `(canon_path, mtime_ns, size)`."""
    del mtime_ns, size
    ruamel_yaml = _require_yaml()
    yaml = ruamel_yaml.YAML(typ="rt")
    raw_text = textio.read_text(canon_path, strict=True)
    if not raw_text.strip():
        return {}
    try:
        loaded = yaml.load(raw_text)
    except ruamel_yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        line = int(mark.line) + 1 if mark is not None and getattr(mark, "line", None) is not None else None
        raise YamlConfigError(f"Failed to parse YAML config: {exc}", path=canon_path, line=line) from exc
    if loaded is None:
        return {}
    if not isinstance(loaded, Mapping):
        raise YamlConfigError("YAML config root must be a mapping.", path=canon_path)
    return to_plain(loaded)


def clear_cache() -> None:
    """Clear the cached parsed YAML config entries."""
    parse_yaml_cached.cache_clear()


def load_example_template(filename: str, fallback: str) -> str:
    """Load `config/<filename>` from the Along repo tree, falling back to `fallback`."""
    pkg_dir = os.path.dirname(os.path.abspath(__file__))
    repo_root = os.path.dirname(os.path.dirname(pkg_dir))
    cand = os.path.join(repo_root, "config", filename)
    if os.path.isfile(cand):
        return textio.read_text(cand, strict=True).replace("\r\n", "\n")
    return fallback


def example_header_comments(template: str) -> str:
    """Extract the leading `#` comment block from a YAML example template."""
    lines: List[str] = []
    for line in template.splitlines():
        if line.startswith("#"):
            lines.append(line)
        else:
            break
    return ("\n".join(lines) + "\n") if lines else ""


def write_bytes_atomic(path: str, data: bytes) -> None:
    """Write raw bytes atomically via temp file + `os.replace`."""
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=".along-tmp-", suffix=os.path.basename(path))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp_path, path)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def format_dotenv_assignment(name: str, value: str) -> str:
    """Format a `NAME=VALUE` line safe for `.env` files."""
    if any(ch in value for ch in (" ", "\t", "#", '"', "'", "\n", "\r")) or value != value.strip():
        escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "\\r")
        return f'{name}="{escaped}"'
    return f"{name}={value}"


def append_dotenv_pairs(env_path: str, env_pairs: Sequence[Tuple[str, str]]) -> None:
    """Append `env_pairs` atomically to `env_path`, preserving existing content."""
    if not env_pairs:
        return
    existing_env_text = textio.read_text(env_path, strict=False) if os.path.isfile(env_path) else ""
    lines_to_add = [format_dotenv_assignment(k, v) for k, v in env_pairs]
    prefix = existing_env_text
    if prefix and not prefix.endswith("\n"):
        prefix += "\n"
    new_env_text = prefix + "\n".join(lines_to_add) + "\n"
    textio.write_text(env_path, new_env_text, atomic=True, newline="\n")


def preferred_env_name(dotted_path: str) -> str:
    """Choose a canonical environment variable name for a secret field path."""
    leaf = dotted_path.rsplit(".", 1)[-1].lower()
    if leaf == "bot_token":
        return "TELEGRAM_BOT_TOKEN"
    if leaf in ("cookie_secret", "session_secret"):
        return "ALONG_SESSION_SECRET"
    sanitized = re.sub(r"[^A-Za-z0-9]+", "_", dotted_path).strip("_").upper()
    return f"ALONG_{sanitized}" if sanitized else "ALONG_SECRET"


def fallback_env_name(
    dotted_path: str,
    taken: Mapping[str, str],
    existing_env: Mapping[str, str],
    value: str,
) -> str:
    """Generate a collision-free fallback environment variable name."""
    sanitized = re.sub(r"[^A-Za-z0-9]+", "_", dotted_path).strip("_").upper()
    base = f"ALONG_{sanitized}" if sanitized else "ALONG_SECRET"
    cand = base
    idx = 2
    while (cand in taken and taken[cand] != value) or cand in existing_env:
        cand = f"{base}_{idx}"
        idx += 1
    return cand


def extract_secrets_to_env(
    mapped: Dict[str, Any],
    env_path: str,
) -> Tuple[List[str], List[Tuple[str, str]], List[str]]:
    """Replace literal secrets in `mapped` with Compose `${NAME}` references.

    Returns `(moved_var_names, ordered_env_pairs, warnings)`. Existing entries in `env_path`
    are preserved without overwriting.
    """
    existing_env = envcfg.parse_env_file(env_path)
    moved_vars: List[str] = []
    new_assignments: Dict[str, str] = {}
    warnings: List[str] = []
    warned_existing: set[str] = set()

    def _walk(node: Any, prefix: str) -> None:
        if isinstance(node, dict):
            for k in list(node.keys()):
                v = node[k]
                ks = str(k)
                dotted = f"{prefix}.{ks}" if prefix else ks
                if is_secret_key(ks) or _is_special_secret_path(dotted, prefix, ks):
                    if not _is_literal_secret_value(v):
                        continue
                    secret_val = v if isinstance(v, str) else str(v)

                    preferred = preferred_env_name(dotted)
                    if preferred in existing_env:
                        chosen = preferred
                        if chosen not in warned_existing:
                            warned_existing.add(chosen)
                            warnings.append(
                                f"Environment variable '{chosen}' is already defined in '{env_path}'; "
                                f"keeping existing value and referencing '${{{chosen}}}' for '{dotted}'."
                            )
                    elif preferred in new_assignments and new_assignments[preferred] != secret_val:
                        chosen = fallback_env_name(dotted, new_assignments, existing_env, secret_val)
                        new_assignments[chosen] = secret_val
                        moved_vars.append(chosen)
                    else:
                        chosen = preferred
                        if chosen not in new_assignments:
                            new_assignments[chosen] = secret_val
                            moved_vars.append(chosen)

                    node[k] = f"${{{chosen}}}"
                else:
                    _walk(v, dotted)
        elif isinstance(node, list):
            for idx, item in enumerate(node):
                _walk(item, f"{prefix}[{idx}]" if prefix else f"[{idx}]")

    _walk(mapped, "")
    ordered_pairs = [(name, new_assignments[name]) for name in moved_vars]
    return moved_vars, ordered_pairs, warnings


def quote_env_refs(node: Any, dq: Any) -> None:
    """Double-quote strings containing Compose `${VAR}` references before ruamel YAML dump."""
    if isinstance(node, dict):
        for k in list(node.keys()):
            v = node[k]
            if isinstance(v, str) and envcfg.has_env_ref(v):
                node[k] = dq(v)
            else:
                quote_env_refs(v, dq)
    elif isinstance(node, list):
        for idx, item in enumerate(node):
            if isinstance(item, str) and envcfg.has_env_ref(item):
                node[idx] = dq(item)
            else:
                quote_env_refs(item, dq)


def dump_yaml_config(yaml_path: str, data: Mapping[str, Any], *, header: str = "") -> None:
    """Serialize `data` atomically to `yaml_path` with Compose env refs quoted and optional header."""
    ruamel_yaml = _require_yaml()
    yaml = ruamel_yaml.YAML(typ="rt")
    yaml.preserve_quotes = True
    dq = ruamel_yaml.scalarstring.DoubleQuotedScalarString
    payload = copy.deepcopy(dict(data))
    quote_env_refs(payload, dq)
    buf = io.StringIO()
    yaml.dump(payload, buf)
    textio.write_text(yaml_path, header + buf.getvalue(), atomic=True, newline="\n")


def edit_yaml_config(
    yaml_path: str,
    mutator: Callable[[Any], None],
    *,
    example_template: str = "",
    error_cls: type[Exception] = YamlConfigError,
    label: str = "YAML config",
    secret_error_formatter: Optional[Callable[[Sequence[str]], str]] = None,
    post_validate: Optional[Callable[[Mapping[str, Any]], None]] = None,
    on_after_write: Optional[Callable[[], None]] = None,
) -> str:
    """Round-trip edit a YAML config file, preserving comments/order and guarding secrets atomically."""
    ruamel_yaml = _require_yaml()
    yaml = ruamel_yaml.YAML(typ="rt")
    yaml.preserve_quotes = True

    if os.path.isfile(yaml_path):
        raw_text = textio.read_text(yaml_path, strict=True)
        if raw_text.strip():
            try:
                doc = yaml.load(raw_text)
            except ruamel_yaml.YAMLError as exc:
                mark = getattr(exc, "problem_mark", None)
                line = int(mark.line) + 1 if mark is not None and getattr(mark, "line", None) is not None else None
                raise error_cls(f"Failed to parse {label}: {exc}", path=yaml_path, line=line) from exc
        else:
            doc = ruamel_yaml.comments.CommentedMap()
    elif example_template:
        doc = yaml.load(example_template)
    else:
        doc = ruamel_yaml.comments.CommentedMap()

    if doc is None:
        doc = ruamel_yaml.comments.CommentedMap()
    if not isinstance(doc, Mapping):
        raise error_cls(f"{label.capitalize()} must be a YAML mapping.", path=yaml_path)

    mutator(doc)

    plain = to_plain(doc)
    secret_paths = check_secrets(plain)
    if secret_paths:
        if secret_error_formatter is not None:
            msg = secret_error_formatter(secret_paths)
        else:
            joined = ", ".join(secret_paths)
            msg = f"Literal secret value refused in {label} for key(s): {joined}."
        raise error_cls(msg, path=yaml_path)

    if post_validate is not None:
        post_validate(plain)

    buf = io.StringIO()
    yaml.dump(doc, buf)
    textio.write_text(yaml_path, buf.getvalue(), atomic=True, newline="\n")
    if on_after_write is not None:
        on_after_write()
    else:
        clear_cache()
    return yaml_path


def _parse_legacy_file(
    path: str,
    *,
    error_cls: type[Exception] = YamlConfigError,
    label: str = "legacy config",
) -> Tuple[bytes, Dict[str, Any]]:
    with open(path, "rb") as handle:
        raw_bytes = handle.read()
    try:
        decoded = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise error_cls(f"Failed to decode {label}: {exc}", path=path) from exc
    if not decoded.strip():
        return raw_bytes, {}
    if path.lower().endswith((".yaml", ".yml")):
        ruamel_yaml = _require_yaml()
        yaml = ruamel_yaml.YAML(typ="rt")
        try:
            loaded = yaml.load(decoded)
        except ruamel_yaml.YAMLError as exc:
            mark = getattr(exc, "problem_mark", None)
            line = int(mark.line) + 1 if mark is not None and getattr(mark, "line", None) is not None else None
            raise error_cls(f"Failed to parse YAML {label}: {exc}", path=path, line=line) from exc
        if loaded is None:
            return raw_bytes, {}
        if not isinstance(loaded, Mapping):
            raise error_cls(f"YAML {label} must be a mapping.", path=path)
        return raw_bytes, to_plain(loaded)
    try:
        loaded_json = json.loads(decoded)
    except (json.JSONDecodeError, ValueError) as exc:
        raise error_cls(f"Failed to parse legacy JSON {label}: {exc}", path=path) from exc
    if not isinstance(loaded_json, dict):
        raise error_cls(f"Legacy JSON {label} must be a JSON object.", path=path)
    return raw_bytes, loaded_json


def find_legacy_repo_files(repo_root: str) -> List[str]:
    """Return existing legacy repo config relative paths in lowest-to-highest precedence order."""
    found: List[str] = []
    for rel in LEGACY_REPO_FILES:
        abs_path = os.path.join(repo_root, *rel.split("/"))
        if os.path.isfile(abs_path):
            found.append(rel)
    return found


def read_unmigrated_legacy(
    repo_root: str,
    *,
    error_cls: type[Exception] = YamlConfigError,
) -> Tuple[List[str], List[Tuple[str, Dict[str, Any]]], List[str]]:
    """Read legacy repo config files in memory without mutating disk.

    Returns `(rel_paths, [(rel_path, parsed_dict), ...], warnings)` in lowest-to-highest order.
    """
    rels = find_legacy_repo_files(repo_root)
    parsed_entries: List[Tuple[str, Dict[str, Any]]] = []
    warnings: List[str] = []
    for rel in rels:
        abs_path = os.path.join(repo_root, *rel.split("/"))
        try:
            _raw, data = _parse_legacy_file(abs_path, error_cls=error_cls, label="legacy repo config")
        except (OSError, ValueError, YamlConfigError) as exc:
            warnings.append(str(exc))
            continue
        parsed_entries.append((rel, data))
    return rels, parsed_entries, warnings


def migrate_legacy_files(
    *,
    yaml_path: str,
    source_paths: Sequence[str],
    mapper: Callable[[Sequence[Tuple[str, Dict[str, Any]]]], Tuple[Dict[str, Any], List[str], List[str]]],
    env_path: str,
    header: str,
    backup_dir: Optional[str] = None,
    backup_name_fn: Optional[Callable[[str], str]] = None,
    ensure_env_safe: Optional[Callable[[], None]] = None,
    post_map_hook: Optional[Callable[[Dict[str, Any], List[str]], None]] = None,
    env_var_notice: Optional[Callable[[Sequence[str]], str]] = None,
    stale_warning_formatter: Optional[Callable[[Sequence[str], str], str]] = None,
    error_cls: type[Exception] = YamlConfigError,
    label: str = "config",
    stale_status: Literal["stale-json", "stale-legacy"] = "stale-legacy",
    noop_status: Literal["none", "noop"] = "noop",
    dry_run: bool = False,
    now: Optional[datetime] = None,
    on_after_write: Optional[Callable[[], None]] = None,
) -> MigrationResult:
    """Shared transactional multi-source migrator converting legacy config files into `config.yaml`."""
    existing_sources = [p for p in source_paths if os.path.isfile(p)]
    if not existing_sources:
        return MigrationResult(
            status=noop_status,
            yaml_path=None,
            backup_path=None,
            moved_env_vars=(),
            legacy_keys=(),
            warnings=(),
        )

    if os.path.isfile(yaml_path):
        if stale_warning_formatter is not None:
            warn = stale_warning_formatter(existing_sources, yaml_path)
        else:
            joined = ", ".join(existing_sources)
            warn = (
                f"Stale legacy {label} ({joined}) exists alongside '{yaml_path}'; "
                f"'{yaml_path}' wins. Back up or remove the legacy file(s)."
            )
        return MigrationResult(
            status=stale_status,
            yaml_path=yaml_path,
            backup_path=None,
            moved_env_vars=(),
            legacy_keys=(),
            warnings=(warn,),
        )

    raw_blobs: List[Tuple[str, bytes]] = []
    parsed_entries: List[Tuple[str, Dict[str, Any]]] = []
    for spath in existing_sources:
        raw_bytes, data = _parse_legacy_file(spath, error_cls=error_cls, label=label)
        raw_blobs.append((spath, raw_bytes))
        parsed_entries.append((spath, data))

    mapped, legacy_keys, warnings = mapper(parsed_entries)
    if post_map_hook is not None:
        post_map_hook(mapped, warnings)

    moved_vars, env_pairs, env_warnings = extract_secrets_to_env(mapped, env_path)
    warnings.extend(env_warnings)
    if moved_vars and env_var_notice is not None:
        warnings.append(env_var_notice(moved_vars))

    ts = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup_path: Optional[str] = None
    if backup_dir:
        ts_dir = os.path.join(backup_dir, ts)
        if not dry_run:
            for spath, raw_bytes in raw_blobs:
                rel_name = backup_name_fn(spath) if backup_name_fn else os.path.basename(spath)
                dst = os.path.join(ts_dir, rel_name)
                write_bytes_atomic(dst, raw_bytes)
                if backup_path is None:
                    backup_path = dst
        else:
            rel_name = backup_name_fn(raw_blobs[0][0]) if backup_name_fn else os.path.basename(raw_blobs[0][0])
            backup_path = os.path.join(ts_dir, rel_name)

    if dry_run:
        return MigrationResult(
            status="migrated",
            yaml_path=yaml_path,
            backup_path=backup_path,
            moved_env_vars=tuple(moved_vars),
            legacy_keys=tuple(legacy_keys),
            warnings=tuple(warnings),
        )

    if env_pairs:
        if ensure_env_safe is not None:
            ensure_env_safe()
        append_dotenv_pairs(env_path, env_pairs)

    dump_yaml_config(yaml_path, mapped, header=header)

    for spath in existing_sources:
        os.unlink(spath)

    if on_after_write is not None:
        on_after_write()
    else:
        clear_cache()

    return MigrationResult(
        status="migrated",
        yaml_path=yaml_path,
        backup_path=backup_path,
        moved_env_vars=tuple(moved_vars),
        legacy_keys=tuple(legacy_keys),
        warnings=tuple(warnings),
    )


def has_legacy_env_files(env_dir: str) -> bool:
    """Return True when `env_dir` still contains legacy `env.yaml` or `secrets.env`."""
    return (
        os.path.isfile(os.path.join(env_dir, LEGACY_ENV_YAML_NAME))
        or os.path.isfile(os.path.join(env_dir, LEGACY_SECRETS_ENV_NAME))
    )


def migrate_env_dir(
    env_dir: str,
    *,
    backup_root: Optional[str] = None,
    now: Optional[datetime] = None,
) -> bool:
    """Migrate a legacy `along env` directory (`env.yaml` + `secrets.env`) to `config.yaml` + `.env`.

    Backs up originals to `<backup_root>/<UTC>/envs/<name>/` (defaulting `backup_root` to
    `<ALONG_HOME>/.migration-backup`), merges into an existing `config.yaml` preserving comments,
    renames `secrets.env` to `.env` (mode 600 on POSIX), and removes the legacy files.
    Returns True when anything changed, False when the directory is already migrated.
    """
    env_yaml_path = os.path.join(env_dir, LEGACY_ENV_YAML_NAME)
    secrets_path = os.path.join(env_dir, LEGACY_SECRETS_ENV_NAME)
    has_env_yaml = os.path.isfile(env_yaml_path)
    has_secrets_env = os.path.isfile(secrets_path)
    if not has_env_yaml and not has_secrets_env:
        return False

    env_name = os.path.basename(os.path.normpath(os.path.abspath(env_dir)))
    raw_blobs: List[Tuple[str, bytes]] = []
    legacy_data: Dict[str, Any] = {}
    if has_env_yaml:
        env_bytes, legacy_data = _parse_legacy_file(env_yaml_path, label="environment config")
        raw_blobs.append((LEGACY_ENV_YAML_NAME, env_bytes))

    secrets_bytes = b""
    if has_secrets_env:
        with open(secrets_path, "rb") as handle:
            secrets_bytes = handle.read()
        raw_blobs.append((LEGACY_SECRETS_ENV_NAME, secrets_bytes))

    if backup_root is None:
        from . import service_config

        global_dir = service_config.resolve_global_dir() or os.path.join(os.path.expanduser("~"), ".along")
        base_backup = os.path.join(global_dir, ".migration-backup")
    else:
        base_backup = backup_root

    ts = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup_dir = os.path.join(base_backup, ts, "envs", env_name)
    for rel_name, blob in raw_blobs:
        write_bytes_atomic(os.path.join(backup_dir, rel_name), blob)

    config_path = os.path.join(env_dir, ENV_CONFIG_NAME)
    if has_env_yaml:
        ruamel_yaml = _require_yaml()
        raw_chat_id = legacy_data.get("telegram_chat_id")
        chat_id_str = "" if raw_chat_id is None else str(raw_chat_id)

        def _mutate_env_config(doc: Any) -> None:
            if "version" not in doc:
                if hasattr(doc, "insert"):
                    doc.insert(0, "version", 1)
                else:
                    doc["version"] = 1
            env_sec = doc.get("environment")
            if not isinstance(env_sec, Mapping):
                env_sec = ruamel_yaml.comments.CommentedMap()
                doc["environment"] = env_sec
            if hasattr(env_sec, "fa"):
                env_sec.fa.set_block_style()
            for key in _ENV_SECTION_KEYS:
                if key in legacy_data and key not in env_sec:
                    env_sec[key] = copy.deepcopy(legacy_data[key])
            if "name" not in env_sec:
                env_sec["name"] = env_name

            if chat_id_str:
                fb = doc.get("feedback")
                if not isinstance(fb, Mapping):
                    fb = ruamel_yaml.comments.CommentedMap()
                    doc["feedback"] = fb
                if hasattr(fb, "fa"):
                    fb.fa.set_block_style()
                transports = fb.get("transports")
                if not isinstance(transports, Mapping):
                    transports = ruamel_yaml.comments.CommentedMap()
                    fb["transports"] = transports
                if hasattr(transports, "fa"):
                    transports.fa.set_block_style()
                tg = transports.get("telegram")
                if not isinstance(tg, Mapping):
                    tg = ruamel_yaml.comments.CommentedMap()
                    transports["telegram"] = tg
                if hasattr(tg, "fa"):
                    tg.fa.set_block_style()
                existing_chat_id = tg.get("chat_id")
                if existing_chat_id in (None, ""):
                    tg["chat_id"] = chat_id_str

        edit_yaml_config(config_path, _mutate_env_config, label="environment config")

    dotenv_path = os.path.join(env_dir, ENV_DOTENV_NAME)
    if has_secrets_env:
        if not os.path.exists(dotenv_path):
            write_bytes_atomic(dotenv_path, secrets_bytes)
        else:
            existing_vars = envcfg.parse_env_file(dotenv_path)
            legacy_vars = envcfg.parse_env_file(secrets_path)
            missing_pairs = [(k, v) for k, v in legacy_vars.items() if k not in existing_vars]
            if missing_pairs:
                append_dotenv_pairs(dotenv_path, missing_pairs)
        if os.name != "nt":
            try:
                os.chmod(dotenv_path, 0o600)
            except OSError:
                pass

    if has_env_yaml:
        os.unlink(env_yaml_path)
    if has_secrets_env:
        os.unlink(secrets_path)
    clear_cache()
    return True


def _is_git_worktree(repo_root: str) -> bool:
    res = proc.git(["rev-parse", "--is-inside-work-tree"], cwd=repo_root)
    return res.ok and (res.stdout or "").strip().lower() == "true"


def ensure_env_ignored(repo_root: str) -> bool:
    """Ensure `.along/.env` is ignored by git, appending `.env` to `.along/.gitignore` if needed.

    Refuses to override an explicit `!.env` negation line in `.along/.gitignore`.
    Returns True outside a git work tree or once `git check-ignore -q .along/.env` exits 0.
    """
    if not _is_git_worktree(repo_root):
        return True
    check = proc.git(["check-ignore", "-q", ".along/.env"], cwd=repo_root)
    if check.returncode == 0:
        return True

    along_dir = repo.state_dir(repo_root)
    gitignore_path = os.path.join(along_dir, ".gitignore")
    existing = textio.read_text(gitignore_path, strict=False) if os.path.isfile(gitignore_path) else ""
    lines = [line.strip() for line in existing.splitlines()]
    if "!.env" in lines:
        return False
    if ".env" not in lines:
        prefix = existing
        if prefix and not prefix.endswith("\n"):
            prefix += "\n"
        os.makedirs(along_dir, exist_ok=True)
        textio.write_text(gitignore_path, prefix + ".env\n", atomic=True, newline="\n")

    recheck = proc.git(["check-ignore", "-q", ".along/.env"], cwd=repo_root)
    return recheck.returncode == 0


def check_env_git_safety(repo_root: str) -> Tuple[bool, str]:
    """Return `(is_safe, reason)` verifying `.along/.env` is neither tracked nor unignored."""
    env_path = os.path.join(repo.state_dir(repo_root), ".env")
    if not os.path.isfile(env_path) or not _is_git_worktree(repo_root):
        return True, ""
    tracked = proc.git(["ls-files", "--error-unmatch", ".along/.env"], cwd=repo_root)
    if tracked.returncode == 0:
        return False, "'.along/.env' is tracked by git; remove it from the index and rotate any secrets inside."
    ignored = proc.git(["check-ignore", "-q", ".along/.env"], cwd=repo_root)
    if ignored.returncode != 0:
        return False, "'.along/.env' is not ignored by git; add '.env' to '.along/.gitignore'."
    return True, ""


__all__ = [
    "LEGACY_REPO_FILES",
    "MigrationResult",
    "SECRET_EXACT_KEYS",
    "SECRET_SUFFIXES",
    "YamlConfigError",
    "_require_yaml",
    "_yaml_imported",
    "append_dotenv_pairs",
    "check_env_git_safety",
    "check_secrets",
    "clear_cache",
    "deep_merge_dicts",
    "dump_yaml_config",
    "edit_yaml_config",
    "ensure_env_ignored",
    "example_header_comments",
    "extract_secrets_to_env",
    "fallback_env_name",
    "find_legacy_repo_files",
    "format_dotenv_assignment",
    "has_legacy_env_files",
    "is_secret_key",
    "load_example_template",
    "migrate_env_dir",
    "migrate_legacy_files",
    "parse_yaml_cached",
    "preferred_env_name",
    "quote_env_refs",
    "read_unmigrated_legacy",
    "to_plain",
    "write_bytes_atomic",
]
