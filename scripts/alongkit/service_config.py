#!/usr/bin/env python3
"""alongkit.service_config - Two-layer service configuration and operator allowlist loader.

Enforces the strict trust boundary between repository-tracked operational defaults
and host-external security policy & secrets:
- Layer 1 (Repo-tracked `.along/config.yaml` / `.along/config.json`):
  Loads non-secret operational defaults (`runtime`, `model`, `effort`, `concurrency`,
  `worktree`, `poll_interval`, `max_command_age`, `conflict_window`) with `${env:...}`
  interpolation via `alongkit.envcfg`. Security keys (`operators`, `cookie_secret`,
  `bot_token`, `allowed_chats`, etc.) in repo files are ALWAYS ignored with a warning.
- Layer 2 (Host-external `~/.along/service.yaml`, `~/.along/config.json`, `--config`,
  `ALONG_SERVICE_CONFIG`, and `.env`):
  Loads per-repo `operators` allowlists, `cookie_secret`, `bot_token`, `public_url`,
  bind `host`/`port`, and proxy settings strictly outside git-tracked agent paths.
"""

from __future__ import annotations

if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along daemon --help   (or: python scripts/along_exec.py daemon --help)"
    )

from dataclasses import dataclass, field
import json
import os
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple, Union

from . import bootstrap, envcfg, repo, textio

DEFAULT_HOST: str = "127.0.0.1"
DEFAULT_PORT: int = 8787
DEFAULT_CONCURRENCY: int = 1
DEFAULT_POLL_INTERVAL: float = 5.0
DEFAULT_MAX_COMMAND_AGE: float = 600.0
DEFAULT_CONFLICT_WINDOW: float = 60.0
DEFAULT_RUNTIME: str = "claude-code"

#: Security-sensitive keys that MUST NEVER be honored from repo-tracked config files.
REPO_FORBIDDEN_SECURITY_KEYS: frozenset[str] = frozenset({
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

#: Operational keys permitted from repo-tracked `.along/config.*`.
REPO_OPERATIONAL_KEYS: frozenset[str] = frozenset({
    "runtime",
    "model",
    "effort",
    "concurrency",
    "worktree",
    "poll_interval",
    "max_command_age",
    "conflict_window",
    "profile",
})


@dataclass(frozen=True)
class OperatorEntry:
    """Authorized operator identity with immutable numeric platform IDs."""

    name: str
    telegram_id: Optional[str] = None
    discord_id: Optional[str] = None


@dataclass
class ServiceConfig:
    """Resolved two-layer daemon and dashboard host service configuration."""

    repo_root: str
    runtime: str = DEFAULT_RUNTIME
    model: Optional[str] = None
    effort: Optional[str] = None
    concurrency: int = DEFAULT_CONCURRENCY
    worktree: bool = False
    poll_interval: float = DEFAULT_POLL_INTERVAL
    max_command_age: float = DEFAULT_MAX_COMMAND_AGE
    conflict_window: float = DEFAULT_CONFLICT_WINDOW
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    allow_insecure_bind: bool = False
    trusted_proxy: bool = False
    public_url: Optional[str] = None
    cookie_secret: str = ""
    bot_token: str = ""
    bot_username: Optional[str] = None
    chat_ids: List[str] = field(default_factory=list)
    operators: List[OperatorEntry] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    @property
    def operator_telegram_ids(self) -> List[str]:
        """Ordered list of immutable numeric Telegram user IDs for all operators."""
        out: List[str] = []
        for op in self.operators:
            if op.telegram_id and op.telegram_id not in out:
                out.append(op.telegram_id)
        return out

    def find_operator_by_telegram(self, user_id: Union[int, str, None]) -> Optional[OperatorEntry]:
        """Return matching OperatorEntry for numeric Telegram user_id, or None."""
        norm = normalize_numeric_id(user_id, allow_negative=False)
        if not norm:
            return None
        for op in self.operators:
            if op.telegram_id == norm:
                return op
        return None


def normalize_numeric_id(value: Any, *, allow_negative: bool = True) -> Optional[str]:
    """Normalize an immutable numeric ID (Telegram user/chat ID) or return None if invalid."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        if value == 0:
            return None
        if value < 0 and not allow_negative:
            return None
        return str(value)
    raw = str(value).strip()
    if not raw:
        return None
    if raw.isdigit():
        parsed = int(raw)
        return str(parsed) if parsed > 0 else None
    if allow_negative and raw.startswith("-") and raw[1:].isdigit():
        parsed = int(raw)
        return str(parsed) if parsed != 0 else None
    return None


def resolve_global_dir(
    environ: Optional[Mapping[str, str]] = None,
    global_dir: Optional[str] = None,
) -> Optional[str]:
    """Resolve host-external `.along` directory without leaking host state when isolated.

    When `environ` is explicitly supplied and omits `ALONG_HOME`, `HOME`, and
    `USERPROFILE`, returns None so hermetic tests cannot read developer `~/.along/`.
    """
    if global_dir is not None:
        return os.path.abspath(global_dir) if str(global_dir).strip() else None
    if environ is not None:
        if environ.get("ALONG_HOME"):
            return os.path.abspath(os.path.expanduser(str(environ["ALONG_HOME"])))
        home = environ.get("HOME") or environ.get("USERPROFILE")
        if not home:
            return None
        return os.path.join(os.path.abspath(str(home)), ".along")
    env_home = os.environ.get("ALONG_HOME")
    if env_home:
        return os.path.abspath(os.path.expanduser(env_home))
    return repo.global_along_dir()


def load_service_env(
    repo_root: Optional[str] = None,
    *,
    global_dir: Optional[str] = None,
    environ: Optional[Mapping[str, str]] = None,
    extra_dirs: Sequence[str] = (),
) -> Dict[str, str]:
    """Load merged env vars with host-external `.env` and process `environ` precedence.

    Precedence (highest to lowest):
      1. process `environ` (defaults to `os.environ`)
      2. `<global_dir>/.env` (host-external secrets)
      3. `extra_dirs` `.env`
      4. `<repo_root>/.along/.env`
      5. `<repo_root>/.env`
    """
    merged = envcfg.load_dotenv_vars(repo_root=repo_root, extra_dirs=extra_dirs)
    resolved_global = resolve_global_dir(environ=environ, global_dir=global_dir)
    if resolved_global:
        merged.update(envcfg.parse_env_file(os.path.join(resolved_global, ".env")))
    env_source = os.environ if environ is None else environ
    for k, v in env_source.items():
        merged[str(k)] = str(v)
    return merged


def _parse_config_file(path: str) -> Dict[str, Any]:
    """Parse YAML or JSON config file into a dictionary."""
    raw = textio.read_text(path, strict=False)
    if not raw.strip():
        return {}
    if path.lower().endswith((".yaml", ".yml")):
        ruamel_yaml = bootstrap.require("ruamel.yaml")
        yaml = ruamel_yaml.YAML(typ="safe")
        try:
            loaded = yaml.load(raw)
        except (ruamel_yaml.YAMLError, ValueError, TypeError, AttributeError) as yaml_exc:
            raise ValueError(f"Failed to parse YAML config '{path}': {yaml_exc}") from yaml_exc
        if loaded is None:
            return {}
        if not isinstance(loaded, dict):
            raise ValueError(f"Config '{path}' must be a mapping object")
        return dict(loaded)
    try:
        loaded = json.loads(raw)
    except (json.JSONDecodeError, ValueError) as json_exc:
        raise ValueError(f"Failed to parse JSON config '{path}': {json_exc}") from json_exc
    if not isinstance(loaded, dict):
        raise ValueError(f"Config '{path}' must be a JSON object")
    return dict(loaded)


def _scan_repo_security_keys(data: Any, path_label: str, warnings: List[str], prefix: str = "") -> None:
    """Record security warnings for any security/host-only keys found inside repo configs."""
    if not isinstance(data, Mapping):
        return
    for raw_key, val in data.items():
        key = str(raw_key).strip()
        full_key = f"{prefix}.{key}" if prefix else key
        if key in REPO_FORBIDDEN_SECURITY_KEYS:
            warnings.append(
                f"Security warning: ignoring '{full_key}' in repo-tracked config '{path_label}'; "
                "configure operators, tokens, and bind/proxy policy in host-external service config."
            )
            continue
        if isinstance(val, Mapping) and key in ("service", "daemon", "auth", "security", "telegram", "transports", "repos"):
            _scan_repo_security_keys(val, path_label, warnings, prefix=full_key)


def _extract_operational_overrides(data: Mapping[str, Any]) -> Dict[str, Any]:
    """Extract safe operational keys from top-level, `service:`, `daemon:`, or `orchestration:` blocks."""
    out: Dict[str, Any] = {}
    for k in REPO_OPERATIONAL_KEYS:
        if k in data and data[k] is not None:
            out[k] = data[k]
    for section_name in ("orchestration", "daemon", "service"):
        sec = data.get(section_name)
        if isinstance(sec, Mapping):
            for k in REPO_OPERATIONAL_KEYS:
                if k in sec and sec[k] is not None:
                    out[k] = sec[k]
    return out


def _coerce_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    raw = str(value).strip().lower()
    if raw in ("1", "true", "yes", "on"):
        return True
    if raw in ("0", "false", "no", "off", ""):
        return False
    raise ValueError(f"Invalid boolean value '{value}'")


def _coerce_concurrency(value: Any) -> int:
    if isinstance(value, bool):
        raise ValueError("concurrency must be an integer >= 1")
    num = int(value)
    if num < 1:
        raise ValueError(f"concurrency must be >= 1, got {num}")
    return num


def _coerce_port(value: Any) -> int:
    if isinstance(value, bool):
        raise ValueError("port must be an integer between 1 and 65535")
    port = int(value)
    if port < 1 or port > 65535:
        raise ValueError(f"port must be between 1 and 65535, got {port}")
    return port


def _apply_operational(cfg: ServiceConfig, op_data: Mapping[str, Any]) -> None:
    if "runtime" in op_data and str(op_data["runtime"]).strip():
        cfg.runtime = str(op_data["runtime"]).strip().lower()
    if "model" in op_data:
        m = str(op_data["model"]).strip() if op_data["model"] is not None else ""
        cfg.model = m or None
    if "effort" in op_data:
        e = str(op_data["effort"]).strip() if op_data["effort"] is not None else ""
        cfg.effort = e or None
    if "concurrency" in op_data and op_data["concurrency"] is not None:
        cfg.concurrency = _coerce_concurrency(op_data["concurrency"])
    if "worktree" in op_data and op_data["worktree"] is not None:
        cfg.worktree = _coerce_bool(op_data["worktree"])
    if "poll_interval" in op_data and op_data["poll_interval"] is not None:
        val = float(op_data["poll_interval"])
        if val <= 0:
            raise ValueError(f"poll_interval must be > 0, got {val}")
        cfg.poll_interval = val
    if "max_command_age" in op_data and op_data["max_command_age"] is not None:
        cfg.max_command_age = float(op_data["max_command_age"])
    if "conflict_window" in op_data and op_data["conflict_window"] is not None:
        cfg.conflict_window = float(op_data["conflict_window"])


def parse_operators(raw_ops: Any, warnings: Optional[List[str]] = None) -> List[OperatorEntry]:
    """Parse operator entries, enforcing immutable numeric platform user IDs."""
    if not isinstance(raw_ops, Sequence) or isinstance(raw_ops, (str, bytes)):
        return []
    entries: List[OperatorEntry] = []
    seen_tg: set[str] = set()
    for idx, item in enumerate(raw_ops):
        if isinstance(item, OperatorEntry):
            tg_id = normalize_numeric_id(item.telegram_id, allow_negative=False) if item.telegram_id else None
            dc_id = normalize_numeric_id(item.discord_id, allow_negative=False) if item.discord_id else None
            if not tg_id and not dc_id:
                continue
            if tg_id:
                if tg_id in seen_tg:
                    continue
                seen_tg.add(tg_id)
            entries.append(OperatorEntry(name=item.name, telegram_id=tg_id, discord_id=dc_id))
        elif isinstance(item, Mapping):
            name = str(item.get("name") or f"operator-{idx + 1}").strip()
            raw_tg = item.get("telegram_id")
            if raw_tg is None and "user_id" in item:
                raw_tg = item.get("user_id")
            tg_id = normalize_numeric_id(raw_tg, allow_negative=False)
            if raw_tg is not None and str(raw_tg).strip() and not tg_id:
                if warnings is not None:
                    warnings.append(
                        f"Ignoring operator '{name}' with non-numeric telegram_id '{raw_tg}'; "
                        "immutable positive numeric Telegram user ID is required."
                    )
                continue
            raw_dc = item.get("discord_id")
            dc_id = normalize_numeric_id(raw_dc, allow_negative=False) if raw_dc is not None else None
            if not tg_id and not dc_id:
                continue
            if tg_id:
                if tg_id in seen_tg:
                    continue
                seen_tg.add(tg_id)
            entries.append(OperatorEntry(name=name, telegram_id=tg_id, discord_id=dc_id))
        else:
            tg_id = normalize_numeric_id(item, allow_negative=False)
            if tg_id and tg_id not in seen_tg:
                seen_tg.add(tg_id)
                entries.append(OperatorEntry(name=f"operator-{tg_id}", telegram_id=tg_id))
    return entries


def _apply_host_section(cfg: ServiceConfig, section: Mapping[str, Any]) -> None:
    """Apply host-external security, transport, and operational settings from a mapping."""
    _apply_operational(cfg, _extract_operational_overrides(section))

    # Support nested `service:` / `daemon:` / `telegram:` / `transports.telegram` / `auth`
    sub_blocks: List[Mapping[str, Any]] = [section]
    for key in ("service", "daemon", "auth", "telegram"):
        sub = section.get(key)
        if isinstance(sub, Mapping):
            sub_blocks.append(sub)
    transports = section.get("transports")
    if isinstance(transports, Mapping) and isinstance(transports.get("telegram"), Mapping):
        sub_blocks.append(transports["telegram"])

    for blk in sub_blocks:
        if blk.get("host"):
            cfg.host = str(blk["host"]).strip()
        if blk.get("port") is not None:
            cfg.port = _coerce_port(blk["port"])
        if "allow_insecure_bind" in blk and blk["allow_insecure_bind"] is not None:
            cfg.allow_insecure_bind = _coerce_bool(blk["allow_insecure_bind"])
        if "trusted_proxy" in blk and blk["trusted_proxy"] is not None:
            cfg.trusted_proxy = _coerce_bool(blk["trusted_proxy"])
        if "public_url" in blk:
            pub = str(blk["public_url"] or "").strip()
            cfg.public_url = pub or None
        secret = blk.get("cookie_secret") or blk.get("session_secret")
        if secret is not None and str(secret).strip():
            cfg.cookie_secret = str(secret).strip()
        tok = blk.get("bot_token")
        if tok is not None and str(tok).strip():
            cfg.bot_token = str(tok).strip()
        uname = blk.get("bot_username")
        if uname is not None and str(uname).strip():
            cfg.bot_username = str(uname).strip().lstrip("@")

        raw_chats: List[Any] = []
        if blk.get("chat_id"):
            raw_chats.append(blk["chat_id"])
        for list_key in ("chat_ids", "allowed_chats"):
            vals = blk.get(list_key)
            if isinstance(vals, Sequence) and not isinstance(vals, (str, bytes)):
                raw_chats.extend(vals)
        for raw_cid in raw_chats:
            cid = normalize_numeric_id(raw_cid, allow_negative=True)
            if cid and cid not in cfg.chat_ids:
                cfg.chat_ids.append(cid)

        if "operators" in blk and blk["operators"] is not None:
            parsed_ops = parse_operators(blk["operators"], warnings=cfg.warnings)
            if parsed_ops:
                cfg.operators = parsed_ops


def _match_repo_entry(repos_section: Any, repo_root: str) -> Optional[Mapping[str, Any]]:
    """Find matching repo block in host `repos:` mapping (canonical path > basename > default/*)."""
    if not isinstance(repos_section, Mapping):
        return None
    canon = repo.canonical_path(repo_root)
    abs_root = os.path.abspath(repo_root)
    canon_norm = os.path.normcase(canon)
    abs_norm = os.path.normcase(abs_root)
    base_name = os.path.basename(canon) or os.path.basename(abs_root)

    # 1. Exact path match
    for raw_k, val in repos_section.items():
        if not isinstance(val, Mapping):
            continue
        k_str = str(raw_k).strip()
        if not k_str or k_str in ("default", "*"):
            continue
        k_expanded = os.path.expanduser(k_str)
        if os.path.isabs(k_expanded):
            if os.path.normcase(repo.canonical_path(k_expanded)) == canon_norm or os.path.normcase(os.path.abspath(k_expanded)) == abs_norm:
                return val

    # 2. Basename match
    for raw_k, val in repos_section.items():
        if not isinstance(val, Mapping):
            continue
        if str(raw_k).strip() == base_name:
            return val

    # 3. Default wildcard
    for fallback in ("default", "*"):
        val = repos_section.get(fallback)
        if isinstance(val, Mapping):
            return val

    return None


def _discover_host_config_files(
    *,
    resolved_global: Optional[str],
    service_config_path: Optional[str],
    env_map: Mapping[str, str],
) -> List[str]:
    """Return ordered list of host-external config files (lowest to highest priority)."""
    files: List[str] = []
    if resolved_global:
        g_json = os.path.join(resolved_global, "config.json")
        if os.path.isfile(g_json):
            files.append(g_json)
        for name in ("service.yaml", "service.yml", "service.json"):
            cand = os.path.join(resolved_global, name)
            if os.path.isfile(cand):
                files.append(cand)
                break

    explicit_env_cfg = (env_map.get("ALONG_SERVICE_CONFIG") or "").strip()
    if explicit_env_cfg:
        exp_path = os.path.abspath(os.path.expanduser(explicit_env_cfg))
        if not os.path.isfile(exp_path):
            raise FileNotFoundError(f"ALONG_SERVICE_CONFIG file not found: '{exp_path}'")
        if exp_path not in files:
            files.append(exp_path)

    if service_config_path:
        cli_path = os.path.abspath(os.path.expanduser(service_config_path))
        if not os.path.isfile(cli_path):
            raise FileNotFoundError(f"Service config file not found: '{cli_path}'")
        if cli_path not in files:
            files.append(cli_path)

    return files


def load_service_config(
    repo_root: Optional[str] = None,
    *,
    service_config_path: Optional[str] = None,
    global_dir: Optional[str] = None,
    environ: Optional[Mapping[str, str]] = None,
    cli_overrides: Optional[Mapping[str, Any]] = None,
) -> ServiceConfig:
    """Resolve complete two-layer ServiceConfig with strict repo/host security separation."""
    root = repo.canonical_path(repo_root) if repo_root else (repo.find_repo_root() or os.getcwd())
    resolved_global = resolve_global_dir(environ=environ, global_dir=global_dir)

    extra_dirs: List[str] = []
    if service_config_path:
        extra_dirs.append(os.path.dirname(os.path.abspath(os.path.expanduser(service_config_path))))
    env_map = load_service_env(
        repo_root=root,
        global_dir=resolved_global if resolved_global is not None else "",
        environ=environ,
        extra_dirs=extra_dirs,
    )

    cfg = ServiceConfig(repo_root=root)

    # 1. Host global config.json base operational layer (lowest precedence)
    host_files = _discover_host_config_files(
        resolved_global=resolved_global,
        service_config_path=service_config_path,
        env_map=env_map,
    )
    parsed_hosts: List[Tuple[str, Dict[str, Any]]] = []
    for hpath in host_files:
        raw_data = _parse_config_file(hpath)
        interp = envcfg.interpolate_data(raw_data, env_map)
        parsed_hosts.append((hpath, interp))

    # Apply global ~/.along/config.json operational defaults first if present
    if parsed_hosts and os.path.basename(parsed_hosts[0][0]) == "config.json" and resolved_global and os.path.dirname(parsed_hosts[0][0]) == resolved_global:
        _apply_operational(cfg, _extract_operational_overrides(parsed_hosts[0][1]))

    # 2. Layer 1: Repo-tracked operational defaults (.along/config.*) - NEVER security keys
    state_dir = repo.state_dir(root)
    repo_candidates = [
        os.path.join(root, "along.json"),
        os.path.join(root, "along.yaml"),
        os.path.join(state_dir, "config.json"),
        os.path.join(state_dir, "config.yaml"),
        os.path.join(state_dir, "config.yml"),
    ]
    for rpath in repo_candidates:
        if not os.path.isfile(rpath):
            continue
        try:
            raw_repo = _parse_config_file(rpath)
        except ValueError as exc:
            cfg.warnings.append(str(exc))
            continue
        interp_repo = envcfg.interpolate_data(raw_repo, env_map)
        rel_label = repo.canonical_relpath(rpath, root)
        _scan_repo_security_keys(interp_repo, rel_label, cfg.warnings)
        _apply_operational(cfg, _extract_operational_overrides(interp_repo))

    # 3. Layer 2: Host-external config files (top-level + matching repos.<repo_key>)
    for _hpath, hdata in parsed_hosts:
        _apply_host_section(cfg, hdata)
        repo_match = _match_repo_entry(hdata.get("repos"), root)
        if repo_match is not None:
            _apply_host_section(cfg, repo_match)

    # 4. Authoritative host/repo .env + process environment overrides
    env_tok = (env_map.get("TELEGRAM_BOT_TOKEN") or env_map.get("ALONG_TELEGRAM_BOT_TOKEN") or "").strip()
    if env_tok:
        cfg.bot_token = env_tok

    env_uname = (env_map.get("ALONG_TELEGRAM_BOT_USERNAME") or "").strip().lstrip("@")
    if env_uname:
        cfg.bot_username = env_uname

    env_chats_raw = (env_map.get("TELEGRAM_CHAT_ID") or env_map.get("ALONG_TELEGRAM_CHAT_ID") or "").strip()
    if env_chats_raw:
        for part in env_chats_raw.split(","):
            cid = normalize_numeric_id(part, allow_negative=True)
            if cid and cid not in cfg.chat_ids:
                cfg.chat_ids.append(cid)

    env_secret = (env_map.get("ALONG_SESSION_SECRET") or "").strip()
    if env_secret:
        cfg.cookie_secret = env_secret

    env_public_url = (env_map.get("ALONG_PUBLIC_URL") or "").strip()
    if env_public_url:
        cfg.public_url = env_public_url

    env_host = (env_map.get("ALONG_SERVICE_HOST") or "").strip()
    if env_host:
        cfg.host = env_host

    env_port = (env_map.get("ALONG_SERVICE_PORT") or "").strip()
    if env_port:
        cfg.port = _coerce_port(env_port)

    env_interval = (env_map.get("ALONG_DAEMON_POLL_INTERVAL") or "").strip()
    if env_interval:
        try:
            val = float(env_interval)
            if val > 0:
                cfg.poll_interval = val
        except (ValueError, TypeError):
            pass

    env_wt = (env_map.get("ALONG_DAEMON_WORKTREE") or "").strip()
    if env_wt:
        cfg.worktree = _coerce_bool(env_wt)

    env_conc = (env_map.get("ALONG_DAEMON_CONCURRENCY") or "").strip()
    if env_conc:
        cfg.concurrency = _coerce_concurrency(env_conc)

    env_age = (env_map.get("ALONG_DAEMON_MAX_COMMAND_AGE") or "").strip()
    if env_age:
        try:
            cfg.max_command_age = float(env_age)
        except (ValueError, TypeError):
            pass

    env_cw = (env_map.get("ALONG_DAEMON_CONFLICT_WINDOW") or "").strip()
    if env_cw:
        try:
            cfg.conflict_window = float(env_cw)
        except (ValueError, TypeError):
            pass

    # 5. CLI / explicit programmatic overrides (highest precedence)
    if cli_overrides:
        if cli_overrides.get("runtime"):
            cfg.runtime = str(cli_overrides["runtime"]).strip().lower()
        if cli_overrides.get("model"):
            cfg.model = str(cli_overrides["model"]).strip()
        if cli_overrides.get("effort"):
            cfg.effort = str(cli_overrides["effort"]).strip()
        if cli_overrides.get("concurrency") is not None:
            cfg.concurrency = _coerce_concurrency(cli_overrides["concurrency"])
        if cli_overrides.get("worktree") is not None:
            cfg.worktree = _coerce_bool(cli_overrides["worktree"])
        if cli_overrides.get("poll_interval") is not None:
            val = float(cli_overrides["poll_interval"])
            if val <= 0:
                raise ValueError(f"poll_interval must be > 0, got {val}")
            cfg.poll_interval = val
        if cli_overrides.get("max_command_age") is not None:
            cfg.max_command_age = float(cli_overrides["max_command_age"])
        if cli_overrides.get("conflict_window") is not None:
            cfg.conflict_window = float(cli_overrides["conflict_window"])
        if cli_overrides.get("host"):
            cfg.host = str(cli_overrides["host"]).strip()
        if cli_overrides.get("port") is not None:
            cfg.port = _coerce_port(cli_overrides["port"])
        if cli_overrides.get("allow_insecure_bind") is not None:
            cfg.allow_insecure_bind = _coerce_bool(cli_overrides["allow_insecure_bind"])
        if cli_overrides.get("trusted_proxy") is not None:
            cfg.trusted_proxy = _coerce_bool(cli_overrides["trusted_proxy"])
        if cli_overrides.get("public_url") is not None:
            pub = str(cli_overrides["public_url"] or "").strip()
            cfg.public_url = pub or None

    # Critical concurrency guardrail: > 1 worker in one repo MUST isolate via worktrees.
    if cfg.concurrency > 1:
        cfg.worktree = True

    return cfg


def log_config_warnings(warnings: Sequence[str]) -> None:
    """Emit configuration warnings to stderr."""
    for msg in warnings:
        print(f"[Warning] {msg}", file=sys.stderr)


__all__ = [
    "DEFAULT_CONFLICT_WINDOW",
    "DEFAULT_CONCURRENCY",
    "DEFAULT_HOST",
    "DEFAULT_MAX_COMMAND_AGE",
    "DEFAULT_POLL_INTERVAL",
    "DEFAULT_PORT",
    "DEFAULT_RUNTIME",
    "OperatorEntry",
    "REPO_FORBIDDEN_SECURITY_KEYS",
    "REPO_OPERATIONAL_KEYS",
    "ServiceConfig",
    "load_service_config",
    "load_service_env",
    "log_config_warnings",
    "normalize_numeric_id",
    "parse_operators",
    "resolve_global_dir",
]
