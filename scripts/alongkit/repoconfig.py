#!/usr/bin/env python3
"""alongkit.repoconfig - Single repository-level YAML configuration loader, validator, and writer.

Manages tracked `.along/config.yaml` via the shared `alongkit.yamlcfg` engine:
- Fast `os.stat` absence check avoids importing `ruamel.yaml` when no repo config exists.
- Never mutates files on disk during loads, hooks, or gates; unmigrated legacy files are
  read strictly in memory with a deprecation warning.
- Enforces host-only security boundaries (`REPO_FORBIDDEN_SECURITY_KEYS`, `write_roots`,
  `profile: autonomous`) and refuses literal secrets (requiring Compose `${VAR}` references).
"""

from __future__ import annotations

if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along --help   (or: python scripts/along_exec.py --help)"
    )

import copy
from dataclasses import dataclass, field
from datetime import datetime
import os
import re
from typing import Any, Callable, Dict, List, Literal, Mapping, Optional, Sequence, Tuple

from . import envcfg, repo, yamlcfg

REPO_CONFIG_NAME: str = "config.yaml"

OPERATIONAL_KEYS: Tuple[str, ...] = (
    "runtime",
    "model",
    "effort",
    "concurrency",
    "worktree",
    "poll_interval",
    "max_command_age",
    "conflict_window",
)

MAPPING_SECTIONS: Tuple[str, ...] = (
    "roles",
    "hooks",
    "verify",
    "commits",
    "budget",
    "release",
    "subproject",
    "orchestration",
    "telemetry",
    "feedback",
    "webdev",
    "legacy",
)

ALLOWED_TOP_LEVEL_KEYS: frozenset[str] = frozenset({
    "version",
    "runtime",
    "model",
    "effort",
    "roles",
    "concurrency",
    "worktree",
    "poll_interval",
    "max_command_age",
    "conflict_window",
    "profile",
    "hooks",
    "verify",
    "commits",
    "budget",
    "release",
    "subproject",
    "orchestration",
    "telemetry",
    "feedback",
    "webdev",
    "legacy",
})
VALIDATED_TOP_LEVEL_KEYS: frozenset[str] = ALLOWED_TOP_LEVEL_KEYS

ALLOWED_REPO_PROFILES: frozenset[str] = frozenset({"strict", "standard", "light"})
ALLOWED_HOOK_MODES: frozenset[str] = frozenset({"enforce", "shadow"})
ALLOWED_VERIFY_TESTS: frozenset[str] = frozenset({"required", "affected", "scoped", "none"})

_SECURITY_SCAN_CONTAINERS: frozenset[str] = frozenset({
    "service",
    "daemon",
    "auth",
    "security",
    "telegram",
    "transports",
    "repos",
    "feedback",
    "containment",
})

_FALLBACK_FORBIDDEN_SECURITY_KEYS: frozenset[str] = frozenset({
    "operators",
    "cookie_secret",
    "session_secret",
    "bot_token",
    "allowed_chats",
    "allowed_users",
    "chat_id",
    "chat_ids",
    "telegram_id",
    "telegram_ids",
    "discord_id",
    "discord_ids",
    "public_url",
    "trusted_proxy",
    "allow_insecure_bind",
    "host",
    "port",
})

_WEBDEV_PRESERVE_PATHS: Tuple[Tuple[str, ...], ...] = (("webdev", "services", "*", "env"),)
_ENV_REF_EXTRACT_RE = re.compile(r"(?<!\$)\$\{([A-Za-z_][A-Za-z0-9_]*)(?:(?::-|-|:\?|\?)[^}]*)?\}")

EXAMPLE_TEMPLATE: str = """# .along/config.yaml - tracked repository settings for Along.
# Host-only security keys (operators, bot_token, cookie_secret, allowed_chats, write_roots, host, port)
# are forbidden here and belong in ~/.along/config.yaml. A secret-looking key may only hold a
# "${VAR}" reference; its value lives in .along/.env (git-ignored) or in ~/.along/.env.
version: 1

# Operational defaults (rank 3 "repo:.along/config.yaml"; managed by `along config set --scope repo`)
# runtime: claude-code
# model: ""
# effort: ""
# roles:
#   reviewer: { runtime: codex }
# concurrency: 1
# worktree: false

# Gate strictness & runtime hook governance (autonomous profile is env-only, never config)
# profile: standard            # strict | standard | light
# hooks:
#   mode: enforce              # enforce | shadow
#   record_transcript: false
#   gates: {}

# Test verification policy & named scopes
# verify:
#   tests: required            # required | affected | scoped | none
#   scopes: {}

# Commit, budget, release, subproject, orchestration, telemetry, feedback & webdev overrides
# commits:
#   allow_ai_coauthor: false
# budget: {}
# release:
#   require_ci: false
#   ci_workflow: Tests          # the workflow whose runs the release CI check reads
#   ci_jobs: [python]           # job ids that must have run and passed (skipped = not run)
# subproject:
#   intentional: false
# orchestration: {}
# telemetry:
#   enabled: true
#   auto_redact_secrets: true
# feedback:
#   default_transport: file
#   transports: {}
# webdev: {}
"""


class RepoConfigError(yamlcfg.YamlConfigError):
    """Raised when `.along/config.yaml` cannot be parsed, fails security rules, or cannot be migrated safely."""


@dataclass(frozen=True)
class RepoConfig:
    """Resolved repository configuration from `.along/config.yaml` (or in-memory legacy fallback)."""

    path: Optional[str]
    raw: Dict[str, Any] = field(default_factory=dict)
    operational: Dict[str, Any] = field(default_factory=dict)
    roles: Dict[str, Any] = field(default_factory=dict)
    profile: Optional[str] = None
    hooks: Dict[str, Any] = field(default_factory=dict)
    verify: Dict[str, Any] = field(default_factory=dict)
    commits: Dict[str, Any] = field(default_factory=dict)
    budget: Dict[str, Any] = field(default_factory=dict)
    release: Dict[str, Any] = field(default_factory=dict)
    subproject: Dict[str, Any] = field(default_factory=dict)
    orchestration: Dict[str, Any] = field(default_factory=dict)
    telemetry: Dict[str, Any] = field(default_factory=dict)
    feedback: Dict[str, Any] = field(default_factory=dict)
    webdev: Dict[str, Any] = field(default_factory=dict)
    legacy: Dict[str, Any] = field(default_factory=dict)
    warnings: Tuple[str, ...] = ()
    security_violations: Tuple[str, ...] = ()
    source: Literal["yaml", "legacy-unmigrated", "absent"] = "absent"


def _forbidden_security_keys() -> frozenset[str]:
    try:
        from . import service_config
        return service_config.REPO_FORBIDDEN_SECURITY_KEYS
    except ImportError:
        return _FALLBACK_FORBIDDEN_SECURITY_KEYS


def repo_config_path(repo_root: str) -> str:
    """Return canonical `<repo_root>/.along/config.yaml` path."""
    return os.path.join(repo.state_dir(repo_root), REPO_CONFIG_NAME)


def load_example_template() -> str:
    """Return `config/along-repo-config.example.yaml` text or embedded fallback."""
    return yamlcfg.load_example_template("along-repo-config.example.yaml", EXAMPLE_TEMPLATE)


def example_header_comments() -> str:
    """Return the leading `#` header block from `along-repo-config.example.yaml`."""
    return yamlcfg.example_header_comments(load_example_template())


def clear_cache() -> None:
    """Clear shared cached parsed YAML config entries."""
    yamlcfg.clear_cache()


def _resolve_dotenv_global_dir(
    global_dir: Optional[str],
    environ: Optional[Mapping[str, str]],
) -> Optional[str]:
    if global_dir is not None:
        return global_dir
    if environ is not None:
        if environ.get("ALONG_HOME"):
            return os.path.abspath(os.path.expanduser(str(environ["ALONG_HOME"])))
        home = environ.get("HOME") or environ.get("USERPROFILE")
        if home:
            return os.path.join(os.path.abspath(str(home)), ".along")
        return ""
    return None


def _load_env_map(
    repo_root: str,
    *,
    global_dir: Optional[str] = None,
    environ: Optional[Mapping[str, str]] = None,
) -> Dict[str, str]:
    resolved_global = _resolve_dotenv_global_dir(global_dir, environ)
    merged = envcfg.load_dotenv_vars(repo_root=repo_root, global_dir=resolved_global)
    env_source = os.environ if environ is None else environ
    for k, v in env_source.items():
        merged[str(k)] = str(v)
    return merged


def _delete_dotted_path(data: Dict[str, Any], dotted_path: str) -> None:
    """Remove a dotted key path (supporting simple `[idx]` segments) from `data` in place."""
    if not dotted_path:
        return
    parts = dotted_path.split(".")
    curr: Any = data
    for seg in parts[:-1]:
        if "[" in seg and seg.endswith("]"):
            key_part, idx_part = seg[:-1].split("[", 1)
            if key_part:
                if not isinstance(curr, dict) or key_part not in curr:
                    return
                curr = curr[key_part]
            try:
                idx = int(idx_part)
            except ValueError:
                return
            if not isinstance(curr, list) or not (0 <= idx < len(curr)):
                return
            curr = curr[idx]
        else:
            if not isinstance(curr, dict) or seg not in curr:
                return
            curr = curr[seg]
    last = parts[-1]
    if "[" in last and last.endswith("]"):
        key_part, idx_part = last[:-1].split("[", 1)
        if key_part and isinstance(curr, dict) and key_part in curr:
            curr = curr[key_part]
        try:
            idx = int(idx_part)
        except ValueError:
            return
        if isinstance(curr, list) and 0 <= idx < len(curr):
            curr[idx] = None
    elif isinstance(curr, dict):
        curr.pop(last, None)


def _strip_security_boundaries(
    data: Dict[str, Any],
    *,
    source_label: str,
) -> List[str]:
    """Strip host-only security keys, `write_roots`, and `profile: autonomous` in place.

    Returns human-readable violation strings for every stripped item.
    """
    forbidden = _forbidden_security_keys()
    violations: List[str] = []

    def _walk_forbidden(node: Any, prefix: str) -> None:
        if not isinstance(node, dict):
            return
        for raw_key in list(node.keys()):
            key = str(raw_key).strip()
            dotted = f"{prefix}.{key}" if prefix else key
            if key in forbidden:
                del node[raw_key]
                violations.append(
                    f"Forbidden host-only security key '{dotted}' in '{source_label}' refused; "
                    "configure operators, tokens, chat IDs, and bind/proxy settings in ~/.along/config.yaml."
                )
                continue
            if key == "write_roots":
                del node[raw_key]
                violations.append(
                    f"Forbidden containment escalation key '{dotted}' in '{source_label}' refused; "
                    "write_roots may only be configured in ~/.along/config.yaml under repos.<exact_path>.containment."
                )
                continue
            val = node[raw_key]
            if isinstance(val, dict):
                if key in _SECURITY_SCAN_CONTAINERS:
                    _walk_forbidden(val, dotted)
                elif key != "webdev":
                    _walk_write_roots(val, dotted)
            elif isinstance(val, list) and key != "webdev":
                for idx, item in enumerate(val):
                    if isinstance(item, dict):
                        _walk_write_roots(item, f"{dotted}[{idx}]")

    def _walk_write_roots(node: Any, prefix: str) -> None:
        if not isinstance(node, dict):
            return
        for raw_key in list(node.keys()):
            key = str(raw_key).strip()
            dotted = f"{prefix}.{key}" if prefix else key
            if key == "write_roots":
                del node[raw_key]
                violations.append(
                    f"Forbidden containment escalation key '{dotted}' in '{source_label}' refused; "
                    "write_roots may only be configured in ~/.along/config.yaml under repos.<exact_path>.containment."
                )
                continue
            val = node[raw_key]
            if isinstance(val, dict):
                _walk_write_roots(val, dotted)
            elif isinstance(val, list):
                for idx, item in enumerate(val):
                    if isinstance(item, dict):
                        _walk_write_roots(item, f"{dotted}[{idx}]")

    _walk_forbidden(data, "")

    top_prof = data.get("profile")
    if isinstance(top_prof, str) and top_prof.strip().lower() == "autonomous":
        data.pop("profile", None)
        violations.append(
            f"Forbidden 'profile: autonomous' in '{source_label}' refused; "
            "autonomous profile is env-only and cannot be set in repository config."
        )
    for section in ("hooks", "orchestration"):
        sec_val = data.get(section)
        if isinstance(sec_val, dict):
            sec_prof = sec_val.get("profile")
            if isinstance(sec_prof, str) and sec_prof.strip().lower() == "autonomous":
                sec_val.pop("profile", None)
                violations.append(
                    f"Forbidden '{section}.profile: autonomous' in '{source_label}' refused; "
                    "autonomous profile is env-only and cannot be set in repository config."
                )

    return violations


def _sanitize_and_build(
    raw_plain: Mapping[str, Any],
    *,
    repo_root: str,
    config_path: str,
    source_label: str,
    source_kind: Literal["yaml", "legacy-unmigrated"],
    warnings: List[str],
    environ: Optional[Mapping[str, str]] = None,
    global_dir: Optional[str] = None,
) -> RepoConfig:
    cleaned = copy.deepcopy(dict(raw_plain))
    violations: List[str] = []

    secret_paths = yamlcfg.check_secrets(cleaned)
    for spath in secret_paths:
        _delete_dotted_path(cleaned, spath)
        violations.append(
            f"Literal secret value refused at '{spath}' in '{source_label}'; "
            "store secrets in .along/.env (git-ignored) or ~/.along/.env and reference them as '${VAR}'."
        )

    violations.extend(_strip_security_boundaries(cleaned, source_label=source_label))

    for top_key in cleaned:
        if top_key not in ALLOWED_TOP_LEVEL_KEYS:
            warnings.append(f"Unknown top-level key '{top_key}' in '{source_label}'; keeping and ignoring.")

    env_map = _load_env_map(repo_root, global_dir=global_dir, environ=environ)
    interpolated = envcfg.interpolate_data(
        cleaned,
        env_map,
        preserve_paths=_WEBDEV_PRESERVE_PATHS,
        source=config_path,
    )

    for sec in MAPPING_SECTIONS:
        if sec not in interpolated or interpolated[sec] is None:
            interpolated[sec] = {}
        elif not isinstance(interpolated[sec], dict):
            warnings.append(f"Expected mapping for '{sec}' in '{source_label}'; ignoring non-mapping value.")
            interpolated[sec] = {}

    operational: Dict[str, Any] = {}
    for k in OPERATIONAL_KEYS:
        if k in interpolated and interpolated[k] is not None:
            operational[k] = copy.deepcopy(interpolated[k])

    raw_profile = interpolated.get("profile")
    profile: Optional[str] = None
    if isinstance(raw_profile, str) and raw_profile.strip():
        cand = raw_profile.strip().lower()
        if cand in ALLOWED_REPO_PROFILES:
            profile = cand
    elif isinstance(interpolated["hooks"].get("profile"), str):
        cand = interpolated["hooks"]["profile"].strip().lower()
        if cand in ALLOWED_REPO_PROFILES:
            profile = cand

    return RepoConfig(
        path=config_path,
        raw=interpolated,
        operational=operational,
        roles=interpolated["roles"],
        profile=profile,
        hooks=interpolated["hooks"],
        verify=interpolated["verify"],
        commits=interpolated["commits"],
        budget=interpolated["budget"],
        release=interpolated["release"],
        subproject=interpolated["subproject"],
        orchestration=interpolated["orchestration"],
        telemetry=interpolated["telemetry"],
        feedback=interpolated["feedback"],
        webdev=interpolated["webdev"],
        legacy=interpolated["legacy"],
        warnings=tuple(warnings),
        security_violations=tuple(violations),
        source=source_kind,
    )


def _map_legacy_repo_entries(
    entries: Sequence[Tuple[str, Dict[str, Any]]],
) -> Tuple[Dict[str, Any], List[str], List[str]]:
    """Merge legacy repo config files (lowest-to-highest order) into unified `.along/config.yaml` shape."""
    merged_legacy: Dict[str, Any] = {}
    for _src, data in entries:
        if isinstance(data, Mapping):
            merged_legacy = yamlcfg.deep_merge_dicts(merged_legacy, data)

    mapped: Dict[str, Any] = {"version": 1}
    telemetry: Dict[str, Any] = {}
    feedback: Dict[str, Any] = {}
    orchestration: Dict[str, Any] = {}
    legacy_bucket: Dict[str, Any] = {}
    legacy_keys: List[str] = []
    warnings: List[str] = []
    forbidden = _forbidden_security_keys()

    def _merge_section(name: str, val: Any) -> None:
        if not isinstance(val, Mapping):
            legacy_bucket[name] = copy.deepcopy(val)
            legacy_keys.append(name)
            return
        existing = mapped.get(name)
        if isinstance(existing, dict):
            mapped[name] = yamlcfg.deep_merge_dicts(existing, val)
        else:
            mapped[name] = copy.deepcopy(dict(val))

    for raw_key, val in merged_legacy.items():
        key = str(raw_key)
        if key in ("$schema", "version"):
            continue
        if key == "telemetry_enabled":
            telemetry["enabled"] = copy.deepcopy(val)
        elif key == "auto_redact_secrets":
            telemetry["auto_redact_secrets"] = copy.deepcopy(val)
        elif key == "default_transport":
            feedback["default_transport"] = copy.deepcopy(val)
        elif key == "transports":
            if isinstance(val, Mapping):
                existing_tr = feedback.get("transports")
                if isinstance(existing_tr, dict):
                    feedback["transports"] = yamlcfg.deep_merge_dicts(existing_tr, val)
                else:
                    feedback["transports"] = copy.deepcopy(dict(val))
            else:
                legacy_bucket[key] = copy.deepcopy(val)
                legacy_keys.append(key)
        elif key == "orchestrator":
            if isinstance(val, Mapping):
                orchestration = yamlcfg.deep_merge_dicts(orchestration, val)
            else:
                legacy_bucket[key] = copy.deepcopy(val)
                legacy_keys.append(key)
        elif key == "orchestration":
            if isinstance(val, Mapping):
                orchestration = yamlcfg.deep_merge_dicts(orchestration, val)
            else:
                legacy_bucket[key] = copy.deepcopy(val)
                legacy_keys.append(key)
        elif key == "telemetry":
            if isinstance(val, Mapping):
                telemetry = yamlcfg.deep_merge_dicts(telemetry, val)
            else:
                legacy_bucket[key] = copy.deepcopy(val)
                legacy_keys.append(key)
        elif key == "feedback":
            if isinstance(val, Mapping):
                feedback = yamlcfg.deep_merge_dicts(feedback, val)
            else:
                legacy_bucket[key] = copy.deepcopy(val)
                legacy_keys.append(key)
        elif key in ("defaults", "daemon", "service"):
            if isinstance(val, Mapping):
                for sk, sv in val.items():
                    sks = str(sk)
                    if sks in OPERATIONAL_KEYS or sks == "profile":
                        mapped.setdefault(sks, copy.deepcopy(sv))
                    elif sks == "roles" and isinstance(sv, Mapping):
                        _merge_section("roles", sv)
                    elif sks in forbidden or sks == "write_roots":
                        mapped.setdefault(key, {})[sks] = copy.deepcopy(sv)
            else:
                legacy_bucket[key] = copy.deepcopy(val)
                legacy_keys.append(key)
        elif key in OPERATIONAL_KEYS or key == "profile":
            mapped[key] = copy.deepcopy(val)
        elif key in MAPPING_SECTIONS and key != "legacy":
            _merge_section(key, val)
        elif key == "legacy":
            if isinstance(val, Mapping):
                legacy_bucket = yamlcfg.deep_merge_dicts(legacy_bucket, val)
        elif key in forbidden or key in ("write_roots", "containment"):
            mapped[key] = copy.deepcopy(val)
        else:
            legacy_bucket[key] = copy.deepcopy(val)
            legacy_keys.append(key)
            warnings.append(f"Unmapped legacy key '{key}' preserved under 'legacy.{key}'.")

    if telemetry:
        mapped["telemetry"] = telemetry
    if feedback:
        mapped["feedback"] = feedback
    if orchestration:
        mapped["orchestration"] = orchestration
    if legacy_bucket:
        mapped["legacy"] = legacy_bucket

    return mapped, legacy_keys, warnings


def load_repo_config(
    repo_root: str,
    *,
    environ: Optional[Mapping[str, str]] = None,
    global_dir: Optional[str] = None,
) -> RepoConfig:
    """Load `.along/config.yaml` (or unmigrated legacy config in memory) without writing to disk."""
    root = repo.canonical_path(repo_root)
    yaml_path = repo_config_path(root)
    warnings: List[str] = []

    try:
        st = os.stat(yaml_path)
    except FileNotFoundError:
        legacy_rels = yamlcfg.find_legacy_repo_files(root)
        if not legacy_rels:
            return RepoConfig(path=yaml_path, source="absent")
        _rels, parsed_entries, read_warnings = yamlcfg.read_unmigrated_legacy(root, error_cls=RepoConfigError)
        warnings.extend(read_warnings)
        primary_rel = legacy_rels[-1]
        warnings.insert(
            0,
            f"Legacy repo config '{primary_rel}' is deprecated; run "
            "'along config migrate --scope repo' (or 'along doctor --fix') and commit '.along/config.yaml'.",
        )
        mapped, _legacy_keys, map_warnings = _map_legacy_repo_entries(parsed_entries)
        warnings.extend(map_warnings)
        return _sanitize_and_build(
            mapped,
            repo_root=root,
            config_path=os.path.join(root, *primary_rel.split("/")),
            source_label=primary_rel,
            source_kind="legacy-unmigrated",
            warnings=warnings,
            environ=environ,
            global_dir=global_dir,
        )

    legacy_rels = yamlcfg.find_legacy_repo_files(root)
    if legacy_rels:
        joined = ", ".join(legacy_rels)
        warnings.append(
            f"Stale legacy repo config ({joined}) exists alongside '.along/config.yaml'; "
            "'.along/config.yaml' wins. Remove the stale legacy file(s)."
        )

    canon = os.path.abspath(yaml_path)
    try:
        raw_plain = yamlcfg.parse_yaml_cached(canon, st.st_mtime_ns, st.st_size)
    except yamlcfg.YamlConfigError as exc:
        raise RepoConfigError(exc.raw_message, path=exc.path, line=exc.line) from exc

    return _sanitize_and_build(
        raw_plain,
        repo_root=root,
        config_path=yaml_path,
        source_label=".along/config.yaml",
        source_kind="yaml",
        warnings=warnings,
        environ=environ,
        global_dir=global_dir,
    )


def read_raw_repo_config(repo_root: str) -> Optional[Dict[str, Any]]:
    """Return the unstripped raw YAML mapping from `.along/config.yaml`, or None when absent."""
    yaml_path = repo_config_path(repo.canonical_path(repo_root))
    try:
        st = os.stat(yaml_path)
    except FileNotFoundError:
        return None
    canon = os.path.abspath(yaml_path)
    try:
        return copy.deepcopy(yamlcfg.parse_yaml_cached(canon, st.st_mtime_ns, st.st_size))
    except yamlcfg.YamlConfigError as exc:
        raise RepoConfigError(exc.raw_message, path=exc.path, line=exc.line) from exc


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def validate_repo_config(raw: Any) -> List[str]:
    """Validate `raw` against `config/along-repo-config.schema.json` and security boundaries."""
    errors: List[str] = []
    if not isinstance(raw, Mapping):
        return ["Repo config root must be a YAML mapping."]

    for top_key in raw:
        if top_key not in ALLOWED_TOP_LEVEL_KEYS:
            errors.append(f"Unknown top-level key '{top_key}'.")

    if "version" in raw and raw["version"] is not None:
        if not _is_int(raw["version"]) or raw["version"] != 1:
            errors.append("version must be integer 1.")

    for str_key in ("runtime", "model", "effort"):
        if str_key in raw and raw[str_key] is not None and not isinstance(raw[str_key], str):
            errors.append(f"{str_key} must be a string.")
    if "concurrency" in raw and raw["concurrency"] is not None:
        if not _is_int(raw["concurrency"]) or raw["concurrency"] < 1:
            errors.append("concurrency must be an integer >= 1.")
    if "worktree" in raw and raw["worktree"] is not None and not isinstance(raw["worktree"], bool):
        errors.append("worktree must be a boolean.")
    if "poll_interval" in raw and raw["poll_interval"] is not None:
        if not _is_number(raw["poll_interval"]) or raw["poll_interval"] <= 0:
            errors.append("poll_interval must be a number > 0.")
    for nonneg_key in ("max_command_age", "conflict_window"):
        if nonneg_key in raw and raw[nonneg_key] is not None:
            if not _is_number(raw[nonneg_key]) or raw[nonneg_key] < 0:
                errors.append(f"{nonneg_key} must be a number >= 0.")

    if "profile" in raw and raw["profile"] is not None:
        prof = raw["profile"]
        if not isinstance(prof, str) or prof.strip().lower() not in ALLOWED_REPO_PROFILES:
            errors.append("profile must be one of: strict, standard, light.")

    if "roles" in raw and raw["roles"] is not None:
        if not isinstance(raw["roles"], Mapping):
            errors.append("roles must be a mapping.")
        else:
            for rname, rval in raw["roles"].items():
                if not isinstance(rval, (Mapping, str)):
                    errors.append(f"roles.{rname} must be a mapping or runtime string.")

    hooks = raw.get("hooks")
    if hooks is not None:
        if not isinstance(hooks, Mapping):
            errors.append("hooks must be a mapping.")
        else:
            if "mode" in hooks and hooks["mode"] is not None:
                if not isinstance(hooks["mode"], str) or hooks["mode"].strip().lower() not in ALLOWED_HOOK_MODES:
                    errors.append("hooks.mode must be one of: enforce, shadow.")
            if "profile" in hooks and hooks["profile"] is not None:
                if not isinstance(hooks["profile"], str) or hooks["profile"].strip().lower() not in ALLOWED_REPO_PROFILES:
                    errors.append("hooks.profile must be one of: strict, standard, light.")
            if "record_transcript" in hooks and hooks["record_transcript"] is not None:
                if not isinstance(hooks["record_transcript"], bool):
                    errors.append("hooks.record_transcript must be a boolean.")
            if "gates" in hooks and hooks["gates"] is not None and not isinstance(hooks["gates"], Mapping):
                errors.append("hooks.gates must be a mapping.")

    verify = raw.get("verify")
    if verify is not None:
        if not isinstance(verify, Mapping):
            errors.append("verify must be a mapping.")
        else:
            if "tests" in verify and verify["tests"] is not None:
                if not isinstance(verify["tests"], str) or verify["tests"].strip().lower() not in ALLOWED_VERIFY_TESTS:
                    errors.append("verify.tests must be one of: required, affected, scoped, none.")
            for skey in ("reason", "tracked_by"):
                if skey in verify and verify[skey] is not None and not isinstance(verify[skey], str):
                    errors.append(f"verify.{skey} must be a string.")
            if "checks" in verify and verify["checks"] is not None and not isinstance(verify["checks"], list):
                errors.append("verify.checks must be a list.")
            if "scopes" in verify and verify["scopes"] is not None and not isinstance(verify["scopes"], Mapping):
                errors.append("verify.scopes must be a mapping.")

    commits = raw.get("commits")
    if commits is not None:
        if not isinstance(commits, Mapping):
            errors.append("commits must be a mapping.")
        elif "allow_ai_coauthor" in commits and commits["allow_ai_coauthor"] is not None:
            if not isinstance(commits["allow_ai_coauthor"], bool):
                errors.append("commits.allow_ai_coauthor must be a boolean.")

    budget = raw.get("budget")
    if budget is not None:
        if not isinstance(budget, Mapping):
            errors.append("budget must be a mapping.")
        else:
            for bkey in (
                "agents_md_bytes",
                "project_specifics_bytes",
                "issues_md_bytes",
                "constraints_md_bytes",
                "mandatory_session_bytes",
                "decisions_board_recent",
            ):
                if bkey in budget and budget[bkey] is not None:
                    if not _is_int(budget[bkey]) or budget[bkey] < 1:
                        errors.append(f"budget.{bkey} must be an integer >= 1.")

    release = raw.get("release")
    if release is not None:
        if not isinstance(release, Mapping):
            errors.append("release must be a mapping.")
        else:
            if "require_ci" in release and release["require_ci"] is not None:
                if not isinstance(release["require_ci"], bool):
                    errors.append("release.require_ci must be a boolean.")
            if "ci_workflow" in release and release["ci_workflow"] is not None:
                if not isinstance(release["ci_workflow"], str):
                    errors.append("release.ci_workflow must be a string.")
            if "ci_jobs" in release and release["ci_jobs"] is not None:
                ci_jobs = release["ci_jobs"]
                if (not isinstance(ci_jobs, (list, tuple))
                        or not all(isinstance(j, str) and j.strip() for j in ci_jobs)):
                    errors.append("release.ci_jobs must be a list of job ids.")

    subproject = raw.get("subproject")
    if subproject is not None:
        if not isinstance(subproject, Mapping):
            errors.append("subproject must be a mapping.")
        elif "intentional" in subproject and subproject["intentional"] is not None:
            if not isinstance(subproject["intentional"], bool):
                errors.append("subproject.intentional must be a boolean.")

    for mkey in ("orchestration", "telemetry", "feedback", "webdev", "legacy"):
        if raw.get(mkey) is not None and not isinstance(raw[mkey], Mapping):
            errors.append(f"{mkey} must be a mapping.")

    telemetry = raw.get("telemetry")
    if isinstance(telemetry, Mapping):
        for bkey in ("enabled", "auto_redact_secrets"):
            if bkey in telemetry and telemetry[bkey] is not None and not isinstance(telemetry[bkey], bool):
                errors.append(f"telemetry.{bkey} must be a boolean.")
        if "timeout" in telemetry and telemetry["timeout"] is not None:
            if not _is_number(telemetry["timeout"]) or telemetry["timeout"] <= 0:
                errors.append("telemetry.timeout must be a number > 0.")

    return errors


def _format_secret_error(paths: Sequence[str]) -> str:
    joined = ", ".join(paths)
    return (
        f"Literal secret value refused in repository config for key(s): {joined}. "
        'Store secrets in .along/.env (git-ignored) or ~/.along/.env and reference them as "${VAR}".'
    )


def edit_repo_config(
    repo_root: str,
    mutator: Callable[[Any], None],
) -> str:
    """Round-trip edit `<repo_root>/.along/config.yaml`, preserving comments and security boundaries."""
    root = repo.canonical_path(repo_root)
    yaml_path = repo_config_path(root)

    def _post_validate(plain: Mapping[str, Any]) -> None:
        probe = copy.deepcopy(dict(plain))
        violations = _strip_security_boundaries(probe, source_label=".along/config.yaml")
        if violations:
            raise RepoConfigError("; ".join(violations), path=yaml_path)

    return yamlcfg.edit_yaml_config(
        yaml_path,
        mutator,
        example_template=load_example_template(),
        error_cls=RepoConfigError,
        label="repository config",
        secret_error_formatter=_format_secret_error,
        post_validate=_post_validate,
        on_after_write=clear_cache,
    )


def migrate_repo_config(
    repo_root: str,
    *,
    dry_run: bool = False,
    now: Optional[datetime] = None,
) -> yamlcfg.MigrationResult:
    """Explicitly migrate legacy repo config files into `.along/config.yaml` (no in-repo backup)."""
    root = repo.canonical_path(repo_root)
    yaml_path = repo_config_path(root)
    env_path = os.path.join(repo.state_dir(root), ".env")
    source_paths = [os.path.join(root, *rel.split("/")) for rel in yamlcfg.LEGACY_REPO_FILES]

    def _ensure_env_safe() -> None:
        if not yamlcfg.ensure_env_ignored(root):
            raise RepoConfigError(
                "Refusing to write '.along/.env' because it is not ignored by git "
                "(check '.along/.gitignore' for '!.env').",
                path=env_path,
            )

    def _post_map_hook(mapped: Dict[str, Any], warnings: List[str]) -> None:
        violations = _strip_security_boundaries(mapped, source_label="legacy repo config")
        warnings.extend(violations)

    def _env_var_notice(moved_vars: Sequence[str]) -> str:
        joined = ", ".join(moved_vars)
        return (
            f"Moved literal secret(s) ({joined}) into git-ignored '.along/.env'. "
            "Other clones must set these variable(s) in their own '.along/.env' or '~/.along/.env'. "
            "Rotate any secret that was previously committed to git history."
        )

    def _stale_warning(existing: Sequence[str], ypath: str) -> str:
        rels = [repo.canonical_relpath(p, root).replace("\\", "/") for p in existing]
        joined = ", ".join(rels)
        return (
            f"Stale legacy repo config ({joined}) exists alongside '{ypath}'; "
            f"'{ypath}' wins. Review and remove the stale legacy file(s)."
        )

    return yamlcfg.migrate_legacy_files(
        yaml_path=yaml_path,
        source_paths=source_paths,
        mapper=_map_legacy_repo_entries,
        env_path=env_path,
        header=example_header_comments(),
        backup_dir=None,
        ensure_env_safe=_ensure_env_safe,
        post_map_hook=_post_map_hook,
        env_var_notice=_env_var_notice,
        stale_warning_formatter=_stale_warning,
        error_cls=RepoConfigError,
        label="repo config",
        stale_status="stale-legacy",
        noop_status="noop",
        dry_run=dry_run,
        now=now,
        on_after_write=clear_cache,
    )


def find_root_dotenv_only_vars(
    repo_root: str,
    *,
    environ: Optional[Mapping[str, str]] = None,
    global_dir: Optional[str] = None,
) -> List[str]:
    """Return sorted `${VAR}` names referenced in `.along/config.yaml` that exist only in root `<repo>/.env`."""
    root = repo.canonical_path(repo_root)
    raw = read_raw_repo_config(root)
    if not raw:
        return []
    root_env_path = os.path.join(root, ".env")
    if not os.path.isfile(root_env_path):
        return []
    root_vars = envcfg.parse_env_file(root_env_path)
    if not root_vars:
        return []

    active_vars = _load_env_map(root, global_dir=global_dir, environ=environ)
    referenced: set[str] = set()

    def _walk(node: Any) -> None:
        if isinstance(node, str):
            for match in _ENV_REF_EXTRACT_RE.finditer(node):
                referenced.add(match.group(1))
        elif isinstance(node, Mapping):
            for v in node.values():
                _walk(v)
        elif isinstance(node, (list, tuple)):
            for item in node:
                _walk(item)

    _walk(raw)
    return sorted(v for v in referenced if v in root_vars and v not in active_vars)


__all__ = [
    "ALLOWED_HOOK_MODES",
    "ALLOWED_REPO_PROFILES",
    "ALLOWED_TOP_LEVEL_KEYS",
    "ALLOWED_VERIFY_TESTS",
    "EXAMPLE_TEMPLATE",
    "MAPPING_SECTIONS",
    "OPERATIONAL_KEYS",
    "REPO_CONFIG_NAME",
    "RepoConfig",
    "RepoConfigError",
    "VALIDATED_TOP_LEVEL_KEYS",
    "clear_cache",
    "edit_repo_config",
    "example_header_comments",
    "find_root_dotenv_only_vars",
    "load_example_template",
    "load_repo_config",
    "migrate_repo_config",
    "read_raw_repo_config",
    "repo_config_path",
    "validate_repo_config",
]
