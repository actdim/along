#!/usr/bin/env python3
"""alongkit.hostconfig - Single host-level YAML configuration loader, validator, and writer.

Manages `~/.along/config.yaml` (resolved via `service_config.resolve_global_dir()` so
`ALONG_HOME` is honoured), keeping secrets strictly out of YAML in `~/.along/.env` or the
process environment via Docker Compose `${...}` references.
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
from datetime import datetime, timezone
import functools
import io
import json
import os
import re
from typing import Any, Callable, Dict, List, Literal, Mapping, Optional, Sequence, Tuple

from . import bootstrap, envcfg, textio, yamlcfg
from .exceptions import AlongError

HOST_CONFIG_NAME: str = "config.yaml"
LEGACY_JSON_NAME: str = "config.json"

ALLOWED_TOP_LEVEL_KEYS: frozenset[str] = frozenset({
    "version",
    "telemetry",
    "feedback",
    "context_roots",
    "containment",
    "defaults",
    "service",
    "repos",
    "legacy",
    "inference",
    "environment",
})
VALIDATED_TOP_LEVEL_KEYS: frozenset[str] = ALLOWED_TOP_LEVEL_KEYS

SECRET_EXACT_KEYS: frozenset[str] = yamlcfg.SECRET_EXACT_KEYS
SECRET_SUFFIXES: Tuple[str, ...] = yamlcfg.SECRET_SUFFIXES

EXAMPLE_TEMPLATE: str = """# ~/.along/config.yaml - host settings for Along.
# Secrets never go here: put them in ~/.along/.env and reference them as "${NAME}".
version: 1

telemetry:
  enabled: true
  auto_redact_secrets: true

feedback:                      # along-feedback transports
  default_transport: file
  transports:
    file: { enabled: true, export_dir: ~/.along/diagnostics/export }
    telegram: { enabled: false, bot_token: "${TELEGRAM_BOT_TOKEN:-}", chat_id: "" }
    webhook: { enabled: false, url: "", headers: { Content-Type: application/json } }

context_roots: []              # [{workspace: <dir>, root: <dir holding .along/>}]

containment:                   # machine-wide read-only roots (absolute or ~/...); per-repo write_roots live under repos.<exact_path>.containment
  read_roots: []

defaults: {}                   # host operational defaults (rank "host-config"); along config set --scope host writes here
  # runtime: claude-code
  # model: ""
  # effort: ""
  # roles: { reviewer: { runtime: codex } }
  # concurrency: 1
  # worktree: false

service:                       # along daemon / dashboard service
  host: 127.0.0.1
  port: 8787
  # Set trusted_proxy: true ONLY behind a local HTTPS reverse proxy (Caddy/Nginx/Tailscale Serve)
  trusted_proxy: false
  # Set public_url to your HTTPS origin to enable Telegram Login Widget alongside Bot-challenge
  public_url: ""
  # Signed session cookie secret (stored in ~/.along/.env)
  cookie_secret: "${ALONG_SESSION_SECRET:-}"
  telegram:
    bot_token: "${TELEGRAM_BOT_TOKEN:-}"
    bot_username: "${ALONG_TELEGRAM_BOT_USERNAME:-}"
    # Optional room/group restriction. When set alongside operators, BOTH chat_id and user_id must match.
    allowed_chats: []
  # operators:
  #   - name: "Primary Operator"
  #     telegram_id: 123456789

repos: {}                      # per-repo host overrides: <full path | dir basename | default>: {runtime, operators, ...}

# inference:                   # host local inference endpoints (see docs/topic--local-inference.md)
#   default: local
#   endpoints:
#     local:
#       base_url: http://127.0.0.1:8080
#       model: local
#       context: 131072
#       apis: [openai-chat, openai-responses, anthropic-messages]
#       api_key: "${LLAMA_LOCAL_API_KEY}"
#       health_path: /health
#       ensure: ["llama-ensure", "qwen35-9b"]
#       ensure_timeout: 300
"""

DEFAULTS: Dict[str, Any] = {
    "version": 1,
    "telemetry": {
        "enabled": True,
        "auto_redact_secrets": True,
    },
    "feedback": {
        "default_transport": "file",
        "transports": {
            "file": {
                "enabled": True,
                "export_dir": "~/.along/diagnostics/export",
            },
            "telegram": {
                "enabled": False,
                "bot_token": "",
                "chat_id": "",
            },
            "webhook": {
                "enabled": False,
                "url": "",
                "headers": {
                    "Content-Type": "application/json",
                },
            },
        },
    },
    "context_roots": [],
    "containment": {
        "read_roots": [],
    },
    "defaults": {},
    "service": {
        "host": "127.0.0.1",
        "port": 8787,
        "trusted_proxy": False,
        "public_url": "",
        "cookie_secret": "",
        "telegram": {
            "bot_token": "",
            "bot_username": "",
            "allowed_chats": [],
        },
    },
    "repos": {},
    "inference": {},
}

_MAPPING_SECTIONS: Tuple[str, ...] = (
    "telemetry",
    "feedback",
    "containment",
    "defaults",
    "service",
    "repos",
    "legacy",
    "inference",
    "environment",
)


class HostConfigError(AlongError, ValueError):
    """Raised when `~/.along/config.yaml` cannot be parsed, fails checks, or embeds literal secrets."""

    def __init__(self, message: str, *, path: Optional[str] = None, line: Optional[int] = None) -> None:
        self.path = path
        self.line = line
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
class HostConfig:
    """Resolved host-level configuration loaded from `~/.along/config.yaml`."""

    path: Optional[str]
    raw: Dict[str, Any]
    telemetry: Dict[str, Any]
    feedback: Dict[str, Any]
    context_roots: List[Tuple[str, str]]
    defaults: Dict[str, Any]
    service: Dict[str, Any]
    repos: Dict[str, Any]
    inference: Dict[str, Any]
    warnings: Tuple[str, ...]
    source: Literal["yaml", "legacy-json", "absent"]
    containment: Dict[str, Any] = field(default_factory=dict)
    inference_raw: Dict[str, Any] = field(default_factory=dict)


MigrationResult = yamlcfg.MigrationResult
_to_plain = yamlcfg.to_plain
_deep_merge_dicts = yamlcfg.deep_merge_dicts
_is_secret_key = yamlcfg.is_secret_key
check_secrets = yamlcfg.check_secrets


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _validate_operational_block(block: Mapping[str, Any], prefix: str, errors: List[str]) -> None:
    for str_key in ("runtime", "model", "effort"):
        if str_key in block and block[str_key] is not None and not isinstance(block[str_key], str):
            errors.append(f"{prefix}.{str_key} must be a string.")
    if "concurrency" in block and block["concurrency"] is not None:
        conc = block["concurrency"]
        if not _is_int(conc) or conc < 1:
            errors.append(f"{prefix}.concurrency must be an integer >= 1.")
    if "worktree" in block and block["worktree"] is not None and not isinstance(block["worktree"], bool):
        errors.append(f"{prefix}.worktree must be a boolean.")
    if "poll_interval" in block and block["poll_interval"] is not None:
        pi = block["poll_interval"]
        if not _is_number(pi) or pi <= 0:
            errors.append(f"{prefix}.poll_interval must be a number > 0.")
    for nonneg_key in ("max_command_age", "conflict_window"):
        if nonneg_key in block and block[nonneg_key] is not None:
            val = block[nonneg_key]
            if not _is_number(val) or val < 0:
                errors.append(f"{prefix}.{nonneg_key} must be a number >= 0.")


def _validate_telemetry(val: Any, errors: List[str]) -> None:
    if val is None:
        return
    if not isinstance(val, Mapping):
        errors.append("telemetry must be a mapping.")
        return
    for bkey in ("enabled", "auto_redact_secrets"):
        if bkey in val and val[bkey] is not None and not isinstance(val[bkey], bool):
            errors.append(f"telemetry.{bkey} must be a boolean.")


def _validate_feedback(val: Any, errors: List[str]) -> None:
    if val is None:
        return
    if not isinstance(val, Mapping):
        errors.append("feedback must be a mapping.")
        return
    if "default_transport" in val and val["default_transport"] is not None:
        dt = val["default_transport"]
        if not isinstance(dt, str) or not dt.strip():
            errors.append("feedback.default_transport must be a non-empty string.")
    transports = val.get("transports")
    if transports is None:
        return
    if not isinstance(transports, Mapping):
        errors.append("feedback.transports must be a mapping.")
        return
    for name in ("file", "telegram", "webhook"):
        entry = transports.get(name)
        if entry is None:
            continue
        if not isinstance(entry, Mapping):
            errors.append(f"feedback.transports.{name} must be a mapping.")
            continue
        if "enabled" in entry and entry["enabled"] is not None and not isinstance(entry["enabled"], bool):
            errors.append(f"feedback.transports.{name}.enabled must be a boolean.")
    file_cfg = transports.get("file")
    if isinstance(file_cfg, Mapping) and "export_dir" in file_cfg and file_cfg["export_dir"] is not None:
        if not isinstance(file_cfg["export_dir"], str):
            errors.append("feedback.transports.file.export_dir must be a string.")
    tg_cfg = transports.get("telegram")
    if isinstance(tg_cfg, Mapping):
        if "bot_token" in tg_cfg and tg_cfg["bot_token"] is not None and not isinstance(tg_cfg["bot_token"], str):
            errors.append("feedback.transports.telegram.bot_token must be a string.")
        if "chat_id" in tg_cfg and tg_cfg["chat_id"] is not None and not isinstance(tg_cfg["chat_id"], (str, int)):
            errors.append("feedback.transports.telegram.chat_id must be a string or integer.")
        if isinstance(tg_cfg.get("chat_id"), bool):
            errors.append("feedback.transports.telegram.chat_id must be a string or integer.")
    wh_cfg = transports.get("webhook")
    if isinstance(wh_cfg, Mapping):
        if "url" in wh_cfg and wh_cfg["url"] is not None and not isinstance(wh_cfg["url"], str):
            errors.append("feedback.transports.webhook.url must be a string.")
        if "headers" in wh_cfg and wh_cfg["headers"] is not None and not isinstance(wh_cfg["headers"], Mapping):
            errors.append("feedback.transports.webhook.headers must be a mapping.")


def _validate_context_roots(val: Any, errors: List[str]) -> None:
    if val is None:
        return
    if not isinstance(val, Sequence) or isinstance(val, (str, bytes)):
        errors.append("context_roots must be a list of {workspace, root} mappings.")
        return
    for idx, item in enumerate(val):
        if not isinstance(item, Mapping):
            errors.append(f"context_roots[{idx}] must be a mapping.")
            continue
        ws = item.get("workspace")
        rt = item.get("root")
        if not isinstance(ws, str) or not ws.strip():
            errors.append(f"context_roots[{idx}].workspace must be a non-empty string.")
        if not isinstance(rt, str) or not rt.strip():
            errors.append(f"context_roots[{idx}].root must be a non-empty string.")


def _validate_defaults(val: Any, errors: List[str]) -> None:
    if val is None:
        return
    if not isinstance(val, Mapping):
        errors.append("defaults must be a mapping.")
        return
    _validate_operational_block(val, "defaults", errors)
    if "roles" in val and val["roles"] is not None:
        roles = val["roles"]
        if not isinstance(roles, Mapping):
            errors.append("defaults.roles must be a mapping.")
        else:
            for rname, rval in roles.items():
                if not isinstance(rval, (Mapping, str)):
                    errors.append(f"defaults.roles.{rname} must be a mapping or runtime string.")


def _validate_service(val: Any, errors: List[str]) -> None:
    if val is None:
        return
    if not isinstance(val, Mapping):
        errors.append("service must be a mapping.")
        return
    _validate_operational_block(val, "service", errors)
    if "host" in val and val["host"] is not None:
        if not isinstance(val["host"], str) or not val["host"].strip():
            errors.append("service.host must be a non-empty string.")
    if "port" in val and val["port"] is not None:
        port = val["port"]
        if not _is_int(port) or port < 1 or port > 65535:
            errors.append("service.port must be an integer between 1 and 65535.")
    for bkey in ("allow_insecure_bind", "trusted_proxy"):
        if bkey in val and val[bkey] is not None and not isinstance(val[bkey], bool):
            errors.append(f"service.{bkey} must be a boolean.")
    for skey in ("public_url", "cookie_secret", "session_secret"):
        if skey in val and val[skey] is not None and not isinstance(val[skey], str):
            errors.append(f"service.{skey} must be a string.")
    if "operators" in val and val["operators"] is not None:
        ops = val["operators"]
        if not isinstance(ops, Sequence) or isinstance(ops, (str, bytes)):
            errors.append("service.operators must be a list.")
    tg = val.get("telegram")
    if tg is not None:
        if not isinstance(tg, Mapping):
            errors.append("service.telegram must be a mapping.")
        else:
            for skey in ("bot_token", "bot_username"):
                if skey in tg and tg[skey] is not None and not isinstance(tg[skey], str):
                    errors.append(f"service.telegram.{skey} must be a string.")
            for lkey in ("chat_ids", "allowed_chats"):
                if lkey in tg and tg[lkey] is not None:
                    if not isinstance(tg[lkey], Sequence) or isinstance(tg[lkey], (str, bytes)):
                        errors.append(f"service.telegram.{lkey} must be a list.")


def _is_abs_or_tilde(path: str) -> bool:
    s = path.strip()
    # A rooted path ("/opt/x", "\\share") counts as absolute on every platform; Python 3.13's
    # `os.path.isabs` on Windows no longer says so for a rooted path without a drive.
    return bool(s) and (s.startswith(("~", "/", "\\")) or os.path.isabs(s))


def _validate_path_list(val: Any, prefix: str, errors: List[str]) -> None:
    if val is None:
        return
    if not isinstance(val, Sequence) or isinstance(val, (str, bytes)):
        errors.append(f"{prefix} must be a list of non-empty absolute or '~'-prefixed path strings.")
        return
    for idx, item in enumerate(val):
        if not isinstance(item, str) or not item.strip():
            errors.append(f"{prefix}[{idx}] must be a non-empty string.")
        elif not _is_abs_or_tilde(item):
            errors.append(f"{prefix}[{idx}] must be an absolute or '~'-prefixed path (got relative {item!r}).")


def _validate_containment(
    val: Any,
    prefix: str,
    errors: List[str],
    *,
    allow_write_roots: bool = False,
    allow_inherit_host: bool = False,
) -> None:
    if val is None:
        return
    if not isinstance(val, Mapping):
        errors.append(f"{prefix} must be a mapping.")
        return
    _validate_path_list(val.get("read_roots"), f"{prefix}.read_roots", errors)
    _validate_path_list(val.get("allowed_roots"), f"{prefix}.allowed_roots", errors)
    if "write_roots" in val and val["write_roots"] is not None:
        if not allow_write_roots:
            errors.append(
                f"{prefix}.write_roots is not allowed globally; configure per-repo write_roots under "
                "repos.<exact_path>.containment.write_roots."
            )
        else:
            _validate_path_list(val.get("write_roots"), f"{prefix}.write_roots", errors)
    if "inherit_host" in val and val["inherit_host"] is not None:
        if not allow_inherit_host or not isinstance(val["inherit_host"], bool):
            errors.append(f"{prefix}.inherit_host must be a boolean.")


def _validate_repos(val: Any, errors: List[str]) -> None:
    if val is None:
        return
    if not isinstance(val, Mapping):
        errors.append("repos must be a mapping.")
        return
    for rkey, rval in val.items():
        if not isinstance(rval, Mapping):
            errors.append(f"repos.{rkey} must be a mapping.")
        else:
            _validate_operational_block(rval, f"repos.{rkey}", errors)
            if "containment" in rval:
                _validate_containment(
                    rval.get("containment"),
                    f"repos.{rkey}.containment",
                    errors,
                    allow_write_roots=True,
                    allow_inherit_host=True,
                )


_INFERENCE_ENDPOINT_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
INFERENCE_APIS: Tuple[str, ...] = ("openai-chat", "openai-responses", "anthropic-messages")


def _validate_inference_endpoint(name: str, ep: Any, errors: List[str]) -> None:
    prefix = f"inference.endpoints.{name}"
    if not isinstance(ep, Mapping):
        errors.append(f"{prefix} must be a mapping.")
        return

    base_url = ep.get("base_url")
    if not isinstance(base_url, str) or not base_url.strip():
        errors.append(f"{prefix}.base_url must be a non-empty http(s):// URL string.")
    else:
        from urllib.parse import urlsplit
        parts = urlsplit(base_url.strip())
        if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
            errors.append(f"{prefix}.base_url must be an http(s):// URL with host, got {base_url!r}.")

    model = ep.get("model")
    if not isinstance(model, str) or not model.strip():
        errors.append(f"{prefix}.model must be a non-empty string.")

    context = ep.get("context")
    if not _is_int(context) or context <= 0:
        errors.append(f"{prefix}.context must be a positive integer.")

    apis = ep.get("apis")
    if not isinstance(apis, Sequence) or isinstance(apis, (str, bytes)) or not apis:
        errors.append(f"{prefix}.apis must be a non-empty list of wire API names.")
    else:
        for idx, item in enumerate(apis):
            if not isinstance(item, str) or item not in INFERENCE_APIS:
                errors.append(
                    f"{prefix}.apis[{idx}] must be one of {list(INFERENCE_APIS)}, got {item!r}."
                )

    if "api_key_env" in ep:
        legacy_val = ep.get("api_key_env")
        val_str = legacy_val.strip() if isinstance(legacy_val, str) and legacy_val.strip() else "<NAME>"
        errors.append(
            f"{prefix}.api_key_env was replaced by 'api_key: \"${{{val_str}}}\"'."
        )

    if "api_key" in ep and ep["api_key"] is not None:
        if not isinstance(ep["api_key"], str):
            errors.append(f"{prefix}.api_key must be a string (such as '${{LLAMA_LOCAL_API_KEY}}').")

    if "health_path" in ep and ep["health_path"] is not None:
        hp = ep["health_path"]
        if not isinstance(hp, str) or not hp.startswith("/"):
            errors.append(f"{prefix}.health_path must be a string starting with '/'.")

    if "health_check" in ep and ep["health_check"] is not None:
        hc = ep["health_check"]
        if not isinstance(hc, bool):
            errors.append(f"{prefix}.health_check must be a boolean.")
        elif hc is False and ep.get("ensure"):
            errors.append(f"{prefix}.health_check: false cannot be combined with ensure.")

    if "ensure" in ep and ep["ensure"] is not None:
        ens = ep["ensure"]
        if isinstance(ens, (str, bytes)) or not isinstance(ens, Sequence) or len(ens) == 0:
            errors.append(f"{prefix}.ensure must be a non-empty argv list of strings (no shell string).")
        else:
            for idx, arg in enumerate(ens):
                if not isinstance(arg, str) or not arg.strip():
                    errors.append(f"{prefix}.ensure[{idx}] must be a non-empty string.")

    if "ensure_timeout" in ep and ep["ensure_timeout"] is not None:
        et = ep["ensure_timeout"]
        if not _is_number(et) or et <= 0:
            errors.append(f"{prefix}.ensure_timeout must be a positive number.")


def _validate_inference(val: Any, errors: List[str]) -> None:
    if val is None:
        return
    if not isinstance(val, Mapping):
        errors.append("inference must be a mapping.")
        return
    if not val:
        return

    endpoints = val.get("endpoints")
    if endpoints is not None and not isinstance(endpoints, Mapping):
        errors.append("inference.endpoints must be a mapping.")
        return

    ep_names: set[str] = set()
    if isinstance(endpoints, Mapping):
        for raw_name, ep in endpoints.items():
            if not isinstance(raw_name, str) or not _INFERENCE_ENDPOINT_RE.match(raw_name):
                errors.append(
                    f"inference.endpoints key {raw_name!r} must match ^[a-z0-9][a-z0-9_-]*$."
                )
                continue
            ep_names.add(raw_name)
            _validate_inference_endpoint(raw_name, ep, errors)

    if "default" in val and val["default"] is not None:
        default_name = val["default"]
        if not isinstance(default_name, str) or not default_name.strip():
            errors.append("inference.default must be a non-empty endpoint name.")
        elif default_name not in ep_names:
            errors.append(
                f"inference.default '{default_name}' must name an existing entry under inference.endpoints."
            )


def _validate_environment(val: Any, errors: List[str]) -> None:
    if val is None:
        return
    if not isinstance(val, Mapping):
        errors.append("environment must be a mapping.")
        return
    for skey in ("name", "repo", "branch", "image"):
        if skey in val and val[skey] is not None and not isinstance(val[skey], str):
            errors.append(f"environment.{skey} must be a string.")
    for lkey in ("runtimes", "egress_allowlist", "extra_hosts"):
        if lkey in val and val[lkey] is not None:
            seq = val[lkey]
            if not isinstance(seq, Sequence) or isinstance(seq, (str, bytes)):
                errors.append(f"environment.{lkey} must be a list of strings.")
            elif not all(isinstance(item, str) for item in seq):
                errors.append(f"environment.{lkey} must contain only strings.")
    if "gvisor" in val and val["gvisor"] is not None and not isinstance(val["gvisor"], bool):
        errors.append("environment.gvisor must be a boolean.")


def _validate_mapping_section(val: Any, name: str, errors: List[str]) -> None:
    if val is not None and not isinstance(val, Mapping):
        errors.append(f"{name} must be a mapping.")


def validate_host_config(raw: Any) -> List[str]:
    """Validate `raw` against the `~/.along/config.yaml` schema and return structural error strings."""
    errors: List[str] = []
    if not isinstance(raw, Mapping):
        return ["Host config root must be a YAML mapping."]

    if "version" in raw and raw["version"] is not None:
        ver = raw["version"]
        if not _is_int(ver) or ver != 1:
            errors.append("version must be integer 1.")

    _validate_telemetry(raw.get("telemetry"), errors)
    _validate_feedback(raw.get("feedback"), errors)
    _validate_context_roots(raw.get("context_roots"), errors)
    _validate_containment(raw.get("containment"), "containment", errors)
    _validate_defaults(raw.get("defaults"), errors)
    _validate_service(raw.get("service"), errors)
    _validate_repos(raw.get("repos"), errors)
    _validate_mapping_section(raw.get("legacy"), "legacy", errors)
    _validate_inference(raw.get("inference"), errors)
    _validate_environment(raw.get("environment"), errors)
    return errors


def _format_secret_error(paths: Sequence[str]) -> str:
    joined = ", ".join(paths)
    return (
        f"Literal secret value refused in host config for key(s): {joined}. "
        'Store secrets in ~/.along/.env and reference them as "${NAME}".'
    )


_parse_yaml_cached = yamlcfg.parse_yaml_cached
clear_cache = yamlcfg.clear_cache


def host_config_path(
    global_dir: Optional[str] = None,
    environ: Optional[Mapping[str, str]] = None,
) -> Optional[str]:
    """Return `~/.along/config.yaml` path via `service_config.resolve_global_dir()`, or None when unset."""
    from . import service_config

    resolved = service_config.resolve_global_dir(environ=environ, global_dir=global_dir)
    if not resolved:
        return None
    return os.path.join(resolved, HOST_CONFIG_NAME)


def _normalize_context_roots(entries: Any) -> List[Tuple[str, str]]:
    pairs: List[Tuple[str, str]] = []
    if not isinstance(entries, Sequence) or isinstance(entries, (str, bytes)):
        return pairs
    for item in entries:
        if not isinstance(item, Mapping):
            continue
        raw_ws = item.get("workspace")
        raw_rt = item.get("root")
        if not raw_ws or not raw_rt:
            continue
        workspace = os.path.abspath(os.path.expanduser(str(raw_ws)))
        root = os.path.normpath(os.path.join(workspace, os.path.expanduser(str(raw_rt))))
        pairs.append((workspace, root))
    return pairs


def _coerce_empty_sections(raw_plain: Mapping[str, Any]) -> Dict[str, Any]:
    cleaned = copy.deepcopy(dict(raw_plain))
    for sec in _MAPPING_SECTIONS:
        if sec in cleaned and cleaned[sec] is None:
            cleaned[sec] = {}
    if "context_roots" in cleaned and cleaned["context_roots"] is None:
        cleaned["context_roots"] = []
    return cleaned


def _load_example_template() -> str:
    return yamlcfg.load_example_template("along-host-config.example.yaml", EXAMPLE_TEMPLATE)


def _example_header_comments() -> str:
    return yamlcfg.example_header_comments(_load_example_template())


_write_bytes_atomic = yamlcfg.write_bytes_atomic
_format_dotenv_assignment = yamlcfg.format_dotenv_assignment


_LEGACY_DEFAULTS_KEYS: frozenset[str] = frozenset({
    "runtime",
    "model",
    "effort",
    "roles",
    "concurrency",
    "worktree",
    "poll_interval",
    "max_command_age",
    "conflict_window",
})

_LEGACY_SERVICE_KEYS: frozenset[str] = frozenset({
    "host",
    "port",
    "allow_insecure_bind",
    "trusted_proxy",
    "public_url",
    "operators",
    "cookie_secret",
    "session_secret",
})


def _map_legacy_json(data: Mapping[str, Any]) -> Tuple[Dict[str, Any], List[str], List[str]]:
    """Translate legacy `config.json` structure into the unified `config.yaml` mapping."""
    mapped: Dict[str, Any] = {"version": 1}
    telemetry: Dict[str, Any] = {}
    feedback: Dict[str, Any] = {}
    defaults: Dict[str, Any] = {}
    service: Dict[str, Any] = {}
    legacy: Dict[str, Any] = {}
    legacy_keys: List[str] = []
    warnings: List[str] = []

    for raw_key, val in data.items():
        key = str(raw_key)
        if key in ("$schema", "version"):
            continue
        if key == "telemetry_enabled":
            telemetry["enabled"] = val
        elif key == "auto_redact_secrets":
            telemetry["auto_redact_secrets"] = val
        elif key == "default_transport":
            feedback["default_transport"] = val
        elif key == "transports":
            if isinstance(val, Mapping):
                feedback["transports"] = copy.deepcopy(dict(val))
            else:
                legacy[key] = copy.deepcopy(val)
                legacy_keys.append(key)
        elif key == "context_roots":
            mapped["context_roots"] = copy.deepcopy(val)
        elif key in _LEGACY_DEFAULTS_KEYS:
            defaults[key] = copy.deepcopy(val)
        elif key in _LEGACY_SERVICE_KEYS:
            service[key] = copy.deepcopy(val)
        elif key in ("service", "daemon", "auth"):
            if isinstance(val, Mapping):
                for sk, sv in val.items():
                    if sk == "telegram" and isinstance(sv, Mapping):
                        tg_dst = service.setdefault("telegram", {})
                        tg_dst.update(copy.deepcopy(dict(sv)))
                    else:
                        service[str(sk)] = copy.deepcopy(sv)
            else:
                legacy[key] = copy.deepcopy(val)
                legacy_keys.append(key)
        elif key == "telegram":
            if isinstance(val, Mapping):
                tg_dst = service.setdefault("telegram", {})
                tg_dst.update(copy.deepcopy(dict(val)))
            else:
                legacy[key] = copy.deepcopy(val)
                legacy_keys.append(key)
        elif key in ("bot_token", "bot_username"):
            service.setdefault("telegram", {})[key] = copy.deepcopy(val)
        elif key in ("chat_id", "chat_ids", "allowed_chats"):
            tg_dst = service.setdefault("telegram", {})
            existing = tg_dst.setdefault("allowed_chats", [])
            if isinstance(existing, list):
                items = val if isinstance(val, list) else [val]
                for item in items:
                    if item not in ("", None) and item not in existing:
                        existing.append(item)
        elif key == "repos":
            if isinstance(val, Mapping):
                mapped["repos"] = copy.deepcopy(dict(val))
            else:
                legacy[key] = copy.deepcopy(val)
                legacy_keys.append(key)
        else:
            legacy[key] = copy.deepcopy(val)
            legacy_keys.append(key)
            warnings.append(
                f"Unmapped legacy key '{key}' from config.json preserved under 'legacy.{key}'."
            )

    if telemetry:
        mapped["telemetry"] = telemetry
    if feedback:
        mapped["feedback"] = feedback
    if "context_roots" not in mapped:
        mapped["context_roots"] = []
    if defaults:
        mapped["defaults"] = defaults
    if service:
        mapped["service"] = service
    if "repos" not in mapped:
        mapped["repos"] = {}
    if legacy:
        mapped["legacy"] = legacy

    return mapped, legacy_keys, warnings


_preferred_env_name = yamlcfg.preferred_env_name
_fallback_env_name = yamlcfg.fallback_env_name


_LEGACY_ENV_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _rewrite_yaml_legacy_env(doc: Any, ruamel_yaml: Any) -> Tuple[List[str], List[str]]:
    """Rewrite legacy '${env:...}' refs and 'inference.endpoints.<name>.api_key_env' in-place.

    Preserves ruamel round-trip comments and key ordering. Returns (rewritten_keys, warnings).
    """
    dq = ruamel_yaml.scalarstring.DoubleQuotedScalarString
    rewritten: List[str] = []
    warnings: List[str] = []

    def _walk(node: Any, prefix: str, in_endpoint: bool = False) -> None:
        if isinstance(node, Mapping):
            keys = list(node.keys())
            for k in keys:
                ks = str(k)
                dotted = f"{prefix}.{ks}" if prefix else ks
                if in_endpoint and ks == "api_key_env":
                    raw_val = node[k]
                    if raw_val is None or (isinstance(raw_val, str) and not raw_val.strip()):
                        del node[k]
                        rewritten.append(f"{dotted} (removed empty)")
                        continue
                    if not isinstance(raw_val, str) or not _LEGACY_ENV_NAME_RE.match(raw_val.strip()):
                        warnings.append(
                            f"Cannot auto-rewrite '{dotted}' ({raw_val!r}) to 'api_key': "
                            "expected an environment variable name."
                        )
                        continue
                    var_name = raw_val.strip()
                    if "api_key" in node and str(node["api_key"] or "").strip():
                        del node[k]
                        warnings.append(
                            f"Removed legacy '{dotted}' because 'api_key' is already set at '{prefix}.api_key'."
                        )
                        rewritten.append(f"{dotted} (dropped; api_key already set)")
                        continue
                    idx = list(node.keys()).index(k)
                    del node[k]
                    new_val = dq(f"${{{var_name}}}")
                    if hasattr(node, "insert"):
                        node.insert(idx, "api_key", new_val)
                    else:
                        node["api_key"] = new_val
                    rewritten.append(f"{dotted} -> {prefix}.api_key")
                    continue
                val = node[k]
                if isinstance(val, str):
                    new_str, changes = envcfg.rewrite_legacy_env_string(val)
                    if changes:
                        node[k] = dq(new_str) if type(val).__name__ == "DoubleQuotedScalarString" else new_str
                        rewritten.append(dotted)
                else:
                    child_is_ep = prefix == "inference.endpoints"
                    _walk(val, dotted, in_endpoint=child_is_ep)
        elif isinstance(node, list):
            for idx, item in enumerate(node):
                item_path = f"{prefix}[{idx}]" if prefix else f"[{idx}]"
                if isinstance(item, str):
                    new_str, changes = envcfg.rewrite_legacy_env_string(item)
                    if changes:
                        node[idx] = dq(new_str) if type(item).__name__ == "DoubleQuotedScalarString" else new_str
                        rewritten.append(item_path)
                else:
                    _walk(item, item_path, in_endpoint=False)

    _walk(doc, "", in_endpoint=False)
    return rewritten, warnings


def _migrate_existing_yaml_env_refs(
    yaml_path: str,
    resolved_global: str,
    now: Optional[datetime],
) -> MigrationResult:
    """In-place backup-backed rewrite of legacy '${env:...}' and 'api_key_env' in config.yaml."""
    with open(yaml_path, "rb") as handle:
        raw_bytes = handle.read()
    try:
        raw_text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise HostConfigError(f"Failed to decode YAML host config: {exc}", path=yaml_path) from exc

    if "${env:" not in raw_text and "api_key_env" not in raw_text:
        return MigrationResult(
            status="none",
            yaml_path=yaml_path,
            backup_path=None,
            moved_env_vars=(),
            legacy_keys=(),
            warnings=(),
            rewritten_keys=(),
        )

    ruamel_yaml = bootstrap.require("ruamel.yaml")
    yaml = ruamel_yaml.YAML(typ="rt")
    yaml.preserve_quotes = True
    try:
        doc = yaml.load(raw_text) if raw_text.strip() else None
    except ruamel_yaml.YAMLError:
        return MigrationResult(
            status="none",
            yaml_path=yaml_path,
            backup_path=None,
            moved_env_vars=(),
            legacy_keys=(),
            warnings=(),
            rewritten_keys=(),
        )

    if not isinstance(doc, Mapping):
        return MigrationResult(
            status="none",
            yaml_path=yaml_path,
            backup_path=None,
            moved_env_vars=(),
            legacy_keys=(),
            warnings=(),
            rewritten_keys=(),
        )

    rewritten, warnings = _rewrite_yaml_legacy_env(doc, ruamel_yaml)
    if not rewritten:
        return MigrationResult(
            status="none",
            yaml_path=yaml_path,
            backup_path=None,
            moved_env_vars=(),
            legacy_keys=(),
            warnings=tuple(warnings),
            rewritten_keys=(),
        )

    ts = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup_path = os.path.join(resolved_global, ".migration-backup", ts, HOST_CONFIG_NAME)
    _write_bytes_atomic(backup_path, raw_bytes)

    buf = io.StringIO()
    yaml.dump(doc, buf)
    textio.write_text(yaml_path, buf.getvalue(), atomic=True, newline="\n")
    clear_cache()

    return MigrationResult(
        status="migrated",
        yaml_path=yaml_path,
        backup_path=backup_path,
        moved_env_vars=(),
        legacy_keys=(),
        warnings=tuple(warnings),
        rewritten_keys=tuple(rewritten),
    )


_extract_legacy_secrets_to_env = yamlcfg.extract_secrets_to_env


def migrate_legacy_json(
    *,
    global_dir: Optional[str] = None,
    environ: Optional[Mapping[str, str]] = None,
    now: Optional[datetime] = None,
) -> MigrationResult:
    """Migrate `~/.along/config.json` -> `~/.along/config.yaml` and rewrite legacy env refs in YAML."""
    from . import service_config

    resolved_global = service_config.resolve_global_dir(environ=environ, global_dir=global_dir)
    if not resolved_global:
        return MigrationResult(
            status="none",
            yaml_path=None,
            backup_path=None,
            moved_env_vars=(),
            legacy_keys=(),
            warnings=(),
        )

    json_path = os.path.join(resolved_global, LEGACY_JSON_NAME)
    yaml_path = os.path.join(resolved_global, HOST_CONFIG_NAME)

    if not os.path.isfile(json_path):
        if os.path.isfile(yaml_path):
            return _migrate_existing_yaml_env_refs(yaml_path, resolved_global, now)
        return MigrationResult(
            status="none",
            yaml_path=None,
            backup_path=None,
            moved_env_vars=(),
            legacy_keys=(),
            warnings=(),
        )

    def _stale_warning(existing: Sequence[str], ypath: str) -> str:
        jpath = existing[0]
        return (
            f"Stale legacy host config '{jpath}' exists alongside '{ypath}'; "
            f"'{ypath}' wins. Back up or remove '{jpath}'."
        )

    return yamlcfg.migrate_legacy_files(
        yaml_path=yaml_path,
        source_paths=(json_path,),
        mapper=lambda entries: _map_legacy_json(entries[0][1]),
        env_path=os.path.join(resolved_global, ".env"),
        header=_example_header_comments(),
        backup_dir=os.path.join(resolved_global, ".migration-backup"),
        stale_warning_formatter=_stale_warning,
        error_cls=HostConfigError,
        label="host config",
        stale_status="stale-json",
        noop_status="none",
        now=now,
        on_after_write=clear_cache,
    )


def load_host_config(
    *,
    global_dir: Optional[str] = None,
    environ: Optional[Mapping[str, str]] = None,
    migrate: bool = True,
) -> HostConfig:
    """Load, validate secrets in, interpolate, and fill defaults for `~/.along/config.yaml`."""
    from . import service_config

    resolved_global = service_config.resolve_global_dir(environ=environ, global_dir=global_dir)
    if not resolved_global:
        merged_absent = copy.deepcopy(DEFAULTS)
        return HostConfig(
            path=None,
            raw=merged_absent,
            telemetry=merged_absent["telemetry"],
            feedback=merged_absent["feedback"],
            context_roots=[],
            defaults=merged_absent["defaults"],
            service=merged_absent["service"],
            repos=merged_absent["repos"],
            inference=merged_absent["inference"],
            warnings=(),
            source="absent",
            containment=merged_absent["containment"],
            inference_raw={},
        )

    warnings: List[str] = []
    if migrate:
        mig = migrate_legacy_json(global_dir=resolved_global, environ=environ)
        warnings.extend(mig.warnings)

    yaml_path = os.path.join(resolved_global, HOST_CONFIG_NAME)
    json_path = os.path.join(resolved_global, LEGACY_JSON_NAME)

    if not os.path.isfile(yaml_path):
        if not migrate and os.path.isfile(json_path):
            raw_json_txt = textio.read_text(json_path, strict=False)
            try:
                loaded_json = json.loads(raw_json_txt) if raw_json_txt.strip() else {}
            except (json.JSONDecodeError, ValueError) as exc:
                raise HostConfigError(f"Failed to parse legacy JSON host config: {exc}", path=json_path) from exc
            if not isinstance(loaded_json, dict):
                raise HostConfigError("Legacy JSON host config must be a JSON object.", path=json_path)
            mapped, _legacy_keys, map_warnings = _map_legacy_json(loaded_json)
            warnings.extend(map_warnings)
            warnings.append(
                f"Using unmigrated legacy '{json_path}'; run 'along config migrate' to convert to '{yaml_path}'."
            )
            env_map = service_config.load_service_env(
                repo_root=None,
                global_dir=resolved_global,
                environ=environ,
            )
            coerced_json = _coerce_empty_sections(mapped)
            interpolated = envcfg.interpolate_data(coerced_json, env_map, preserve_paths=(), source=json_path)
            merged = _deep_merge_dicts(DEFAULTS, interpolated)
            return HostConfig(
                path=json_path,
                raw=merged,
                telemetry=merged["telemetry"],
                feedback=merged["feedback"],
                context_roots=_normalize_context_roots(merged.get("context_roots")),
                defaults=merged["defaults"],
                service=merged["service"],
                repos=merged["repos"],
                inference=merged["inference"],
                warnings=tuple(warnings),
                source="legacy-json",
                containment=merged["containment"],
                inference_raw=copy.deepcopy(coerced_json.get("inference") or {}),
            )

        merged_absent = copy.deepcopy(DEFAULTS)
        return HostConfig(
            path=yaml_path,
            raw=merged_absent,
            telemetry=merged_absent["telemetry"],
            feedback=merged_absent["feedback"],
            context_roots=[],
            defaults=merged_absent["defaults"],
            service=merged_absent["service"],
            repos=merged_absent["repos"],
            inference=merged_absent["inference"],
            warnings=tuple(warnings),
            source="absent",
            containment=merged_absent["containment"],
            inference_raw={},
        )

    if not migrate and os.path.isfile(json_path):
        warnings.append(
            f"Stale legacy host config '{json_path}' exists alongside '{yaml_path}'; "
            f"'{yaml_path}' wins. Back up or remove '{json_path}'."
        )

    canon = os.path.abspath(yaml_path)
    st = os.stat(canon)
    try:
        raw_plain = _parse_yaml_cached(canon, st.st_mtime_ns, st.st_size)
    except yamlcfg.YamlConfigError as exc:
        raise HostConfigError(exc.raw_message, path=exc.path, line=exc.line) from exc

    secret_paths = check_secrets(raw_plain)
    if secret_paths:
        raise HostConfigError(_format_secret_error(secret_paths), path=yaml_path)

    for top_key in raw_plain:
        if top_key not in ALLOWED_TOP_LEVEL_KEYS:
            warnings.append(f"Unknown top-level key '{top_key}' in '{yaml_path}'; keeping and ignoring.")

    env_map = service_config.load_service_env(
        repo_root=None,
        global_dir=resolved_global,
        environ=environ,
    )
    cleaned = _coerce_empty_sections(raw_plain)
    interpolated = envcfg.interpolate_data(cleaned, env_map, preserve_paths=(), source=yaml_path)
    merged = _deep_merge_dicts(DEFAULTS, interpolated)

    return HostConfig(
        path=yaml_path,
        raw=merged,
        telemetry=merged["telemetry"],
        feedback=merged["feedback"],
        context_roots=_normalize_context_roots(merged.get("context_roots")),
        defaults=merged["defaults"],
        service=merged["service"],
        repos=merged["repos"],
        inference=merged["inference"],
        warnings=tuple(warnings),
        source="yaml",
        containment=merged["containment"],
        inference_raw=copy.deepcopy(cleaned.get("inference") or {}),
    )


def _extract_abs_paths(value: Any) -> List[str]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        return []
    out: List[str] = []
    for item in value:
        if isinstance(item, str) and _is_abs_or_tilde(item):
            out.append(item.strip())
    return out


def resolve_repo_containment(
    repo_root: str,
    hcfg: Optional[HostConfig] = None,
    *,
    global_dir: Optional[str] = None,
    environ: Optional[Mapping[str, str]] = None,
    inherit_host_override: Optional[bool] = None,
) -> Tuple[List[str], List[str], bool]:
    """Return `(read_roots, write_roots, inherit_host)` from `~/.along/config.yaml` for `repo_root`.

    Per-repo `repos.<path>.containment` is matched strictly by exact canonical path (never by
    basename or `default`/`*`) so unrelated repositories with the same folder name never
    inherit another repository's external `write_roots`.
    """
    cfg = hcfg
    if cfg is None:
        try:
            cfg = load_host_config(global_dir=global_dir, environ=environ, migrate=False)
        except (HostConfigError, OSError, ValueError):
            return [], [], True

    target_canon = os.path.normcase(os.path.realpath(os.path.abspath(repo_root)))
    repo_containment: Mapping[str, Any] = {}
    if isinstance(cfg.repos, Mapping):
        for raw_key, rval in cfg.repos.items():
            if not isinstance(rval, Mapping):
                continue
            k_str = str(raw_key).strip()
            if not k_str or k_str in ("default", "*") or not _is_abs_or_tilde(k_str):
                continue
            k_canon = os.path.normcase(os.path.realpath(os.path.abspath(os.path.expanduser(k_str))))
            if k_canon == target_canon:
                cand = rval.get("containment")
                if isinstance(cand, Mapping):
                    repo_containment = cand
                break

    inherit_host = repo_containment.get("inherit_host") is not False
    if inherit_host_override is False:
        inherit_host = False
    read_roots: List[str] = []
    if inherit_host and isinstance(cfg.containment, Mapping):
        read_roots.extend(_extract_abs_paths(cfg.containment.get("read_roots")))
        read_roots.extend(_extract_abs_paths(cfg.containment.get("allowed_roots")))
    read_roots.extend(_extract_abs_paths(repo_containment.get("read_roots")))
    read_roots.extend(_extract_abs_paths(repo_containment.get("allowed_roots")))

    write_roots = _extract_abs_paths(repo_containment.get("write_roots"))
    return read_roots, write_roots, inherit_host


def edit_host_config(
    mutator: Callable[[Any], None],
    *,
    global_dir: Optional[str] = None,
    environ: Optional[Mapping[str, str]] = None,
) -> str:
    """Round-trip edit `~/.along/config.yaml` (seeding from example if absent), preserving comments and order."""
    from . import service_config

    resolved_global = service_config.resolve_global_dir(environ=environ, global_dir=global_dir)
    if not resolved_global:
        raise HostConfigError("Cannot determine host configuration directory (ALONG_HOME / HOME unset).")

    yaml_path = os.path.join(resolved_global, HOST_CONFIG_NAME)
    return yamlcfg.edit_yaml_config(
        yaml_path,
        mutator,
        example_template=_load_example_template(),
        error_cls=HostConfigError,
        label="host config",
        secret_error_formatter=_format_secret_error,
        on_after_write=clear_cache,
    )


__all__ = [
    "ALLOWED_TOP_LEVEL_KEYS",
    "DEFAULTS",
    "EXAMPLE_TEMPLATE",
    "HOST_CONFIG_NAME",
    "HostConfig",
    "HostConfigError",
    "LEGACY_JSON_NAME",
    "MigrationResult",
    "SECRET_EXACT_KEYS",
    "SECRET_SUFFIXES",
    "VALIDATED_TOP_LEVEL_KEYS",
    "check_secrets",
    "clear_cache",
    "edit_host_config",
    "host_config_path",
    "load_host_config",
    "migrate_legacy_json",
    "resolve_repo_containment",
    "validate_host_config",
]
