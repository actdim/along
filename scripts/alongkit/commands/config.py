#!/usr/bin/env python3
"""
alongkit.commands.config - Modular CLI command router for along config.

Manages operational runtime, model, and effort defaults across repository
(.along/config.yaml) and host (~/.along/config.yaml `defaults:` block) scopes
without touching host security keys (`service:`, `repos:`), plus `migrate`
for legacy ~/.along/config.json.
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
from typing import Any, Dict, List, Mapping, Optional, Tuple

from alongkit import bootstrap, hostconfig, orchestrator, repo, repoconfig, service_config

ALLOWED_CONFIG_KEYS: Tuple[str, ...] = ("runtime", "model", "effort")
VALID_EFFORTS: Tuple[str, ...] = ("off", "minimal", "low", "medium", "high", "xhigh", "max")
_FORBIDDEN_KEYS: frozenset[str] = service_config.REPO_FORBIDDEN_SECURITY_KEYS | frozenset({"profile"})


def build_parser() -> argparse.ArgumentParser:
    """Build argparse parser for `along config`."""
    parser = argparse.ArgumentParser(
        prog="along config",
        description="Inspect and configure operational runtime, model, and effort defaults.",
        allow_abbrev=False,
    )
    sub = parser.add_subparsers(dest="subcmd")

    p_show = sub.add_parser("show", help="Show resolved runtime/model/effort with provenance")
    p_show.add_argument("--role", type=str, default=None, help="Inspect defaults for a specific role")
    p_show.add_argument("--json", action="store_true", help="Output configuration as JSON")

    p_set = sub.add_parser("set", help="Set operational runtime/model/effort defaults")
    p_set.add_argument("--scope", choices=("repo", "host"), default="repo", help="Target scope (default: repo)")
    p_set.add_argument("--role", type=str, default=None, help="Set per-role defaults under roles.<role>")
    p_set.add_argument("--runtime", type=str, default=None, help="Execution runtime adapter name")
    p_set.add_argument("--model", type=str, default=None, help="Default model identifier")
    p_set.add_argument("--effort", type=str, default=None, help="Default reasoning effort level")
    p_set.add_argument("--json", action="store_true", help="Output result as JSON")

    p_unset = sub.add_parser("unset", help="Remove operational runtime/model/effort defaults")
    p_unset.add_argument("--scope", choices=("repo", "host"), default="repo", help="Target scope (default: repo)")
    p_unset.add_argument("--role", type=str, default=None, help="Unset per-role defaults under roles.<role>")
    p_unset.add_argument("--runtime", action="store_true", help="Unset runtime")
    p_unset.add_argument("--model", action="store_true", help="Unset model")
    p_unset.add_argument("--effort", action="store_true", help="Unset effort")
    p_unset.add_argument("--json", action="store_true", help="Output result as JSON")

    p_migrate = sub.add_parser("migrate", help="Migrate legacy host or repository config files to config.yaml")
    p_migrate.add_argument("--scope", choices=("host", "repo", "all"), default="host", help="Target scope (default: host)")
    p_migrate.add_argument("--dry-run", action="store_true", help="Preview migration without modifying files")
    p_migrate.add_argument("--json", action="store_true", help="Output result as JSON")

    return parser


def _print_help() -> None:
    print("Usage: along config [show|set|unset|migrate] [options]")
    print("Subcommands:")
    print("  show    [--role <role>] [--json]")
    print("  set     [--scope repo|host] [--role <role>] [--runtime <name>] [--model <model>] [--effort <level>] [--json]")
    print("  unset   [--scope repo|host] [--role <role>] [--runtime] [--model] [--effort] [--json]")
    print("  migrate [--scope host|repo|all] [--dry-run] [--json]")
    print("")
    print("Only operational keys (runtime, model, effort, and roles.<role>.*) are managed.")
    print("Security keys belong in ~/.along/config.yaml service: / repos:; 'profile' is environment-only.")


def _validate_extra_tokens(extra: List[str], prog: str) -> Optional[str]:
    """Return error message if extra positional args or flags name forbidden or unsupported keys."""
    if not extra:
        return None
    for tok in extra:
        raw = tok.lstrip("-")
        key = raw.split("=", 1)[0].strip().lower()
        if key in _FORBIDDEN_KEYS:
            return (
                f"{prog}: refusing forbidden/host-only key '{key}'. "
                "'along config' only manages runtime, model, and effort."
            )
        return (
            f"{prog}: unrecognized or unsupported key/argument '{tok}'. "
            "Allowed options: --runtime, --model, --effort, --role, --scope, --json."
        )
    return None


def _validate_role(raw_role: Optional[str]) -> Tuple[Optional[str], Optional[str]]:
    if raw_role is None:
        return None, None
    role = str(raw_role).strip().lower()
    if role not in orchestrator.SUPPORTED_ROLES:
        return None, f"Invalid role '{raw_role}'. Expected one of: {', '.join(orchestrator.SUPPORTED_ROLES)}"
    return role, None


def _repo_shadow_warnings(resolved: service_config.OperationalDefaults) -> List[str]:
    """Detect when multiple repository config files set the same operational key."""
    key_sources: Dict[str, List[str]] = {}
    for src in resolved.sources:
        if src.rank != 3:
            continue
        for k, _v in src.values:
            key_sources.setdefault(k, []).append(src.provenance)
        for r_name, r_items in src.role_values:
            for k, _v in r_items:
                key_sources.setdefault(f"roles.{r_name}.{k}", []).append(src.provenance)
    warnings: List[str] = []
    for k, provs in sorted(key_sources.items()):
        if len(provs) > 1:
            warnings.append(
                f"Multiple repository config files set '{k}' ({', '.join(provs)}); "
                f"'{provs[-1]}' takes precedence."
            )
    return warnings


def _handle_show(repo_root: str, args: List[str]) -> int:
    parser = argparse.ArgumentParser(prog="along config show", allow_abbrev=False)
    parser.add_argument("--role", type=str, default=None)
    parser.add_argument("--json", action="store_true")
    parsed, extra = parser.parse_known_args(args)
    err = _validate_extra_tokens(extra, "along config show")
    if err:
        print(f"[Error] {err}", file=sys.stderr)
        return 2

    role, role_err = _validate_role(parsed.role)
    if role_err:
        print(f"[Error] {role_err}", file=sys.stderr)
        return 2

    resolved = service_config.resolve_operational_defaults(repo_root, role=role)
    warnings = _repo_shadow_warnings(resolved)
    try:
        warnings.extend(repoconfig.load_repo_config(repo_root).warnings)
    except (repoconfig.RepoConfigError, OSError, ValueError):
        pass
    for w in warnings:
        print(f"[Warning] {w}", file=sys.stderr)

    sources_out = []
    for src in resolved.sources:
        entry: Dict[str, Any] = {
            "rank": src.rank,
            "provenance": src.provenance,
            "path": src.path,
            "values": dict(src.values),
        }
        if src.role_values:
            entry["roles"] = {rk: dict(rv) for rk, rv in src.role_values}
        sources_out.append(entry)

    payload: Dict[str, Any] = {
        "repo_root": repo.canonical_path(repo_root),
        "role": resolved.role,
        "runtime": resolved.runtime,
        "model": resolved.model,
        "effort": resolved.effort,
        "binary": resolved.binary,
        "provenance": resolved.provenance,
        "sources": sources_out,
        "warnings": warnings,
    }

    if parsed.json:
        print(json.dumps(payload, indent=2))
        return 0

    header = f"Along Operational Configuration (role: {resolved.role})" if resolved.role else "Along Operational Configuration"
    print(header)
    print(f"  runtime: {resolved.runtime or 'unset'} (source: {resolved.runtime_source})")
    print(f"  model:   {resolved.model or 'unset'} (source: {resolved.model_source})")
    print(f"  effort:  {resolved.effort or 'unset'} (source: {resolved.effort_source})")
    print(f"  binary:  {resolved.binary or 'not found'}")
    if sources_out:
        print("Contributing sources:")
        for src in sources_out:
            loc = f" ({src['path']})" if src.get("path") else ""
            vals = ", ".join(f"{k}={v}" for k, v in (src.get("values") or {}).items())
            if src.get("roles"):
                r_desc = "; ".join(
                    f"roles.{rk}: " + ",".join(f"{k}={v}" for k, v in rv.items())
                    for rk, rv in src["roles"].items()
                )
                vals = f"{vals}; {r_desc}" if vals else r_desc
            print(f"  - [{src['rank']}] {src['provenance']}{loc}: {vals}")
    return 0


def _handle_set(repo_root: str, args: List[str]) -> int:
    parser = argparse.ArgumentParser(prog="along config set", allow_abbrev=False)
    parser.add_argument("--scope", choices=("repo", "host"), default="repo")
    parser.add_argument("--role", type=str, default=None)
    parser.add_argument("--runtime", type=str, default=None)
    parser.add_argument("--model", type=str, default=None)
    parser.add_argument("--effort", type=str, default=None)
    parser.add_argument("--json", action="store_true")
    parsed, extra = parser.parse_known_args(args)

    err = _validate_extra_tokens(extra, "along config set")
    if err:
        print(f"[Error] {err}", file=sys.stderr)
        return 2

    role, role_err = _validate_role(parsed.role)
    if role_err:
        print(f"[Error] {role_err}", file=sys.stderr)
        return 2

    updates: Dict[str, str] = {}
    if parsed.runtime is not None:
        rt = str(parsed.runtime).strip().lower()
        if rt not in orchestrator.ORCHESTRATOR_RUNTIMES:
            print(
                f"[Error] Invalid runtime '{parsed.runtime}'. "
                f"Expected one of: {', '.join(orchestrator.ORCHESTRATOR_RUNTIMES)}",
                file=sys.stderr,
            )
            return 2
        updates["runtime"] = rt

    if parsed.model is not None:
        m = str(parsed.model).strip()
        if not m:
            print("[Error] --model cannot be empty (use 'along config unset --model' to remove).", file=sys.stderr)
            return 2
        updates["model"] = m

    if parsed.effort is not None:
        e = str(parsed.effort).strip().lower()
        if e not in VALID_EFFORTS:
            print(
                f"[Error] Invalid effort '{parsed.effort}'. Expected one of: {', '.join(VALID_EFFORTS)}",
                file=sys.stderr,
            )
            return 2
        updates["effort"] = e

    if not updates:
        print("[Error] Nothing to set. Pass at least one of --runtime, --model, or --effort.", file=sys.stderr)
        return 2

    try:
        if parsed.scope == "repo":
            ruamel_yaml = bootstrap.require("ruamel.yaml")

            def _mutate_repo(data: Any) -> None:
                if role:
                    roles_map = data.get("roles")
                    if not isinstance(roles_map, Mapping):
                        roles_map = ruamel_yaml.comments.CommentedMap()
                        data["roles"] = roles_map
                    role_entry = roles_map.get(role)
                    if not isinstance(role_entry, Mapping):
                        role_entry = ruamel_yaml.comments.CommentedMap()
                        roles_map[role] = role_entry
                    for k, v in updates.items():
                        role_entry[k] = v
                else:
                    for k, v in updates.items():
                        data[k] = v

            target_path = repoconfig.edit_repo_config(repo_root, _mutate_repo)
            expected_prov = "repo:.along/config.yaml"
        else:
            hostconfig.migrate_legacy_json()
            ruamel_yaml = bootstrap.require("ruamel.yaml")

            def _mutate_host(doc: Any) -> None:
                defaults_map = doc.get("defaults")
                if not isinstance(defaults_map, Mapping):
                    defaults_map = ruamel_yaml.comments.CommentedMap()
                    doc["defaults"] = defaults_map
                if hasattr(defaults_map, "fa"):
                    defaults_map.fa.set_block_style()
                if role:
                    roles_map = defaults_map.get("roles")
                    if not isinstance(roles_map, Mapping):
                        roles_map = ruamel_yaml.comments.CommentedMap()
                        defaults_map["roles"] = roles_map
                    if hasattr(roles_map, "fa"):
                        roles_map.fa.set_block_style()
                    role_entry = roles_map.get(role)
                    if not isinstance(role_entry, Mapping):
                        role_entry = ruamel_yaml.comments.CommentedMap()
                        roles_map[role] = role_entry
                    if hasattr(role_entry, "fa"):
                        role_entry.fa.set_block_style()
                    for k, v in updates.items():
                        role_entry[k] = v
                else:
                    for k, v in updates.items():
                        defaults_map[k] = v

            target_path = hostconfig.edit_host_config(_mutate_host)
            expected_prov = "host-config"
    except (OSError, ValueError) as exc:
        print(f"[Error] Failed to write {parsed.scope} configuration: {exc}", file=sys.stderr)
        return 2

    warnings: List[str] = []
    if "runtime" in updates:
        rt_val = updates["runtime"]
        if service_config.resolve_runner_binary(rt_val) is None:
            w = f"Execution runtime '{rt_val}' binary was not found on PATH; configuration saved anyway."
            warnings.append(w)
            print(f"[Warning] {w}", file=sys.stderr)

    after = service_config.resolve_operational_defaults(repo_root, role=role)
    for k in updates:
        actual_prov = after.provenance.get(k, "unset")
        if actual_prov != expected_prov:
            w = (
                f"Written '{k}' in {target_path} is shadowed by {actual_prov} "
                f"(effective value: {getattr(after, k)!r})."
            )
            warnings.append(w)
            print(f"[Warning] {w}", file=sys.stderr)

    if parsed.json:
        print(
            json.dumps(
                {
                    "ok": True,
                    "scope": parsed.scope,
                    "path": target_path,
                    "role": role,
                    "updated": updates,
                    "effective": {
                        "runtime": after.runtime,
                        "model": after.model,
                        "effort": after.effort,
                        "provenance": after.provenance,
                    },
                    "warnings": warnings,
                },
                indent=2,
            )
        )
    else:
        scope_desc = f"{parsed.scope} ({target_path})"
        target_desc = f"role '{role}'" if role else "defaults"
        items = ", ".join(f"{k}={v}" for k, v in updates.items())
        print(f"-> Updated {target_desc} in {scope_desc}: {items}")
    return 0


def _handle_unset(repo_root: str, args: List[str]) -> int:
    parser = argparse.ArgumentParser(prog="along config unset", allow_abbrev=False)
    parser.add_argument("--scope", choices=("repo", "host"), default="repo")
    parser.add_argument("--role", type=str, default=None)
    parser.add_argument("--runtime", action="store_true")
    parser.add_argument("--model", action="store_true")
    parser.add_argument("--effort", action="store_true")
    parser.add_argument("--json", action="store_true")
    parsed, extra = parser.parse_known_args(args)

    err = _validate_extra_tokens(extra, "along config unset")
    if err:
        print(f"[Error] {err}", file=sys.stderr)
        return 2

    role, role_err = _validate_role(parsed.role)
    if role_err:
        print(f"[Error] {role_err}", file=sys.stderr)
        return 2

    to_remove = [k for k in ALLOWED_CONFIG_KEYS if getattr(parsed, k, False)]
    if not to_remove:
        print("[Error] Nothing to unset. Pass at least one of --runtime, --model, or --effort.", file=sys.stderr)
        return 2

    removed: List[str] = []
    try:
        if parsed.scope == "repo":
            target_path = repoconfig.repo_config_path(repo_root)
            if os.path.isfile(target_path):
                def _mutate_repo_unset(data: Any) -> None:
                    if role:
                        roles_map = data.get("roles")
                        if isinstance(roles_map, Mapping) and isinstance(roles_map.get(role), Mapping):
                            role_entry = roles_map[role]
                            for k in to_remove:
                                if k in role_entry:
                                    del role_entry[k]
                                    removed.append(k)
                            if not role_entry:
                                del roles_map[role]
                            if not roles_map:
                                del data["roles"]
                    else:
                        for k in to_remove:
                            if k in data:
                                del data[k]
                                removed.append(k)

                target_path = repoconfig.edit_repo_config(repo_root, _mutate_repo_unset)
        else:
            hostconfig.migrate_legacy_json()
            target_path = hostconfig.host_config_path() or ""
            if not target_path:
                print("[Error] Cannot determine host configuration directory (ALONG_HOME / HOME unset).", file=sys.stderr)
                return 2
            if os.path.isfile(target_path):
                def _mutate_host_unset(doc: Any) -> None:
                    defaults_map = doc.get("defaults")
                    if not isinstance(defaults_map, Mapping):
                        return
                    if role:
                        roles_map = defaults_map.get("roles")
                        if isinstance(roles_map, Mapping) and isinstance(roles_map.get(role), Mapping):
                            role_entry = roles_map[role]
                            for k in to_remove:
                                if k in role_entry:
                                    del role_entry[k]
                                    removed.append(k)
                            if not role_entry:
                                del roles_map[role]
                            if not roles_map:
                                del defaults_map["roles"]
                    else:
                        for k in to_remove:
                            if k in defaults_map:
                                del defaults_map[k]
                                removed.append(k)

                target_path = hostconfig.edit_host_config(_mutate_host_unset)
    except (OSError, ValueError) as exc:
        print(f"[Error] Failed to update {parsed.scope} configuration: {exc}", file=sys.stderr)
        return 2

    if parsed.json:
        print(
            json.dumps(
                {
                    "ok": True,
                    "scope": parsed.scope,
                    "path": target_path,
                    "role": role,
                    "removed": removed,
                },
                indent=2,
            )
        )
    else:
        if removed:
            print(f"-> Removed {', '.join(removed)} from {parsed.scope} ({target_path})")
        else:
            print(f"-> Nothing to remove in {parsed.scope} ({target_path})")
    return 0


def _migration_payload(res: Any) -> Dict[str, Any]:
    return {
        "ok": True,
        "status": res.status,
        "yaml_path": res.yaml_path,
        "backup_path": res.backup_path,
        "moved_env_vars": list(res.moved_env_vars),
        "legacy_keys": list(res.legacy_keys),
        "warnings": list(res.warnings),
    }


def _print_host_migration(res: Any) -> None:
    if res.status == "migrated":
        print(f"-> Migrated host config to {res.yaml_path}")
        print(f"   Backup: {res.backup_path}")
        if res.moved_env_vars:
            print(f"   Moved secret env vars: {', '.join(res.moved_env_vars)}")
        if res.legacy_keys:
            print(f"   Legacy keys preserved under legacy.: {', '.join(res.legacy_keys)}")
    elif res.status == "stale-json":
        print(f"-> Host config already at {res.yaml_path}; stale config.json left untouched.")
    else:
        print("-> No legacy config.json found; nothing to migrate.")


def _print_repo_migration(res: Any, *, dry_run: bool = False) -> None:
    prefix = "[DRY-RUN] " if dry_run else ""
    if res.status == "migrated":
        verb = "Would migrate" if dry_run else "Migrated"
        print(f"-> {prefix}{verb} repo config to {res.yaml_path}")
        if res.moved_env_vars:
            print(f"   Moved secret env vars to .along/.env: {', '.join(res.moved_env_vars)}")
        if res.legacy_keys:
            print(f"   Legacy keys preserved under legacy.: {', '.join(res.legacy_keys)}")
    elif res.status == "stale-legacy":
        print(f"-> Repo config already at {res.yaml_path}; stale legacy file(s) left untouched.")
    else:
        print("-> No legacy repo config found; nothing to migrate.")


def _handle_migrate(repo_root: str, args: List[str]) -> int:
    parser = argparse.ArgumentParser(prog="along config migrate", allow_abbrev=False)
    parser.add_argument("--scope", choices=("host", "repo", "all"), default="host")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--json", action="store_true")
    parsed, extra = parser.parse_known_args(args)
    err = _validate_extra_tokens(extra, "along config migrate")
    if err:
        print(f"[Error] {err}", file=sys.stderr)
        return 2

    if parsed.scope == "host":
        try:
            res = hostconfig.migrate_legacy_json()
        except (OSError, ValueError) as exc:
            print(f"[Error] Host config migration failed: {exc}", file=sys.stderr)
            return 1

        for warn in res.warnings:
            print(f"[Warning] {warn}", file=sys.stderr)

        if parsed.json:
            print(json.dumps(_migration_payload(res), indent=2))
            return 0
        _print_host_migration(res)
        return 0

    if parsed.scope == "repo":
        try:
            res = repoconfig.migrate_repo_config(repo_root, dry_run=parsed.dry_run)
        except (OSError, ValueError) as exc:
            print(f"[Error] Repo config migration failed: {exc}", file=sys.stderr)
            return 1

        for warn in res.warnings:
            print(f"[Warning] {warn}", file=sys.stderr)

        if parsed.json:
            print(json.dumps(_migration_payload(res), indent=2))
            return 0
        _print_repo_migration(res, dry_run=parsed.dry_run)
        return 0

    # scope == "all"
    try:
        host_res = hostconfig.migrate_legacy_json()
        repo_res = repoconfig.migrate_repo_config(repo_root, dry_run=parsed.dry_run)
    except (OSError, ValueError) as exc:
        print(f"[Error] Config migration failed: {exc}", file=sys.stderr)
        return 1

    all_warnings = list(host_res.warnings) + list(repo_res.warnings)
    for warn in all_warnings:
        print(f"[Warning] {warn}", file=sys.stderr)

    if parsed.json:
        print(
            json.dumps(
                {
                    "ok": True,
                    "scope": "all",
                    "host": _migration_payload(host_res),
                    "repo": _migration_payload(repo_res),
                    "warnings": all_warnings,
                },
                indent=2,
            )
        )
        return 0
    _print_host_migration(host_res)
    _print_repo_migration(repo_res, dry_run=parsed.dry_run)
    return 0


def handle_config_command(repo_root: Optional[str], args: List[str]) -> int:
    """CLI handler for `along config [show|set|unset|migrate] [options]`."""
    effective_root = repo_root or os.getcwd()
    if args and args[0] in ("-h", "--help", "help"):
        _print_help()
        return 0

    if not args:
        return _handle_show(effective_root, [])

    subcmd = args[0].lower().strip()
    if subcmd == "show":
        return _handle_show(effective_root, args[1:])
    if subcmd == "set":
        return _handle_set(effective_root, args[1:])
    if subcmd == "unset":
        return _handle_unset(effective_root, args[1:])
    if subcmd == "migrate":
        return _handle_migrate(effective_root, args[1:])
    if subcmd.startswith("-"):
        return _handle_show(effective_root, args)

    print(f"[Error] Unknown config subcommand '{subcmd}'. Expected show, set, unset, or migrate.", file=sys.stderr)
    return 2


__all__ = [
    "ALLOWED_CONFIG_KEYS",
    "VALID_EFFORTS",
    "build_parser",
    "handle_config_command",
]
