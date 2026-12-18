#!/usr/bin/env python3
"""alongkit.webdev.config - Configuration loading, validation, and secret masking for webdev."""

from __future__ import annotations

import os
from typing import Any, Dict, List, Mapping, Optional, Tuple

from .. import envcfg, repo

CONFIG_FILENAME = "webdev.yaml"


def load_env_file(repo_root: str) -> Dict[str, str]:
    """Parse local .env files in .along/.env and host ~/.along/.env if present."""
    return envcfg.load_dotenv_vars(repo_root)


def resolve_env_val(val: Any, env_dict: Mapping[str, str]) -> Tuple[Any, bool]:
    """Resolve ${KEY} and Compose ${KEY...} expressions against env_dict and os.environ.

    Returns (resolved_value, is_secret).
    """
    if not isinstance(val, str):
        return val, False
    if envcfg.has_env_ref(val):
        merged = dict(env_dict)
        for k, v in os.environ.items():
            merged[k] = v
        return envcfg.resolve_env_string(val, merged), True
    return val, False


def mask_secret(key: str) -> str:
    """Mask reference name for safe logging and output."""
    return f"***{key}***"


def mask_env_dict(env_spec: Dict[str, Any]) -> Dict[str, str]:
    """Return dictionary with Compose ${KEY...} references replaced by ***KEY***."""
    masked: Dict[str, str] = {}
    for k, v in env_spec.items():
        if isinstance(v, str) and envcfg.has_env_ref(v):
            masked[k] = envcfg.mask_env_refs(v.strip())
            continue
        masked[k] = str(v)
    return masked


class ServiceConfig:
    """Parsed and validated service configuration."""

    def __init__(
        self,
        name: str,
        command: Optional[str] = None,
        cwd: Optional[str] = None,
        env: Optional[Dict[str, Any]] = None,
        probe: Optional[Dict[str, Any]] = None,
        noise: Optional[List[str]] = None,
        fatal: Optional[List[str]] = None,
        kind: str = "default",
        static_root: Optional[str] = None,
        static_port: Optional[int] = None,
    ):
        self.name = name
        self.command = command or ""
        self.cwd = cwd or ""
        self.raw_env = env or {}
        self.probe = probe or {}
        self.noise = noise or []
        self.fatal = fatal or []
        self.kind = kind
        self.static_root = static_root
        self.static_port = static_port


class WebdevConfig:
    """Parsed .along/webdev.yaml configuration."""

    def __init__(
        self,
        services: Dict[str, ServiceConfig],
        defaults: Dict[str, Any],
        raw: Dict[str, Any],
    ):
        self.services = services
        self.defaults = defaults
        self.raw = raw
        self.origins: List[str] = list(defaults.get("origins") or [])


#: Paths preserved from Compose interpolation in webdev config (services.*.env stays raw for masking).
WEBDEV_PRESERVE_PATHS: Tuple[Tuple[str, ...], ...] = (("services", "*", "env"),)


def parse_webdev_config(
    data: Dict[str, Any],
    repo_root: str,
    env_dir: Optional[str] = None,
    source: str = "webdev.yaml",
) -> WebdevConfig:
    """Validate and construct WebdevConfig from parsed YAML dictionary.

    Interpolates Compose ${VAR...} expressions in defaults and service command/cwd/probe
    (write $${VAR} for a literal shell variable) while preserving services.*.env
    (ServiceConfig.raw_env) uninterpolated so secret masking remains active until
    services.serve_up().
    """
    extra_dirs = (env_dir,) if env_dir else ()
    env_map = envcfg.load_env_vars(repo_root=repo_root, extra_dirs=extra_dirs)
    resolved_data = envcfg.interpolate_data(
        data,
        env_map,
        preserve_paths=WEBDEV_PRESERVE_PATHS,
        source=source,
    )

    services_dict: Dict[str, ServiceConfig] = {}
    raw_services = resolved_data.get("services") or {}

    for name, s_data in raw_services.items():
        if not isinstance(s_data, dict):
            continue
        kind = str(s_data.get("kind") or "default").lower()
        cmd = s_data.get("command")
        cwd = s_data.get("cwd")
        env_map_raw = s_data.get("env") or {}
        probe = s_data.get("probe") or {}
        noise = list(s_data.get("noise") or [])
        fatal = list(s_data.get("fatal") or [])

        static_root = s_data.get("root")
        static_port = s_data.get("port")
        if kind == "static" and static_port is not None:
            try:
                static_port = int(static_port)
            except (ValueError, TypeError):
                static_port = None

        svc = ServiceConfig(
            name=name,
            command=cmd,
            cwd=cwd,
            env=env_map_raw,
            probe=probe,
            noise=noise,
            fatal=fatal,
            kind=kind,
            static_root=static_root,
            static_port=static_port,
        )
        services_dict[name] = svc

    defaults = resolved_data.get("defaults") or {}
    return WebdevConfig(services=services_dict, defaults=defaults, raw=resolved_data)


def load_config(repo_root: Optional[str] = None) -> WebdevConfig:
    """Load webdev configuration from .along/webdev.yaml or .along/config.yaml (`webdev:`)."""
    root = repo_root or repo.find_repo_root()
    from .. import repoconfig, yamlcfg

    state_cfg = os.path.join(repo.state_dir(root), CONFIG_FILENAME)
    if os.path.isfile(state_cfg):
        ruamel_yaml = yamlcfg._require_yaml()
        try:
            yaml = ruamel_yaml.YAML(typ="safe")
            with open(state_cfg, "r", encoding="utf-8") as handle:
                parsed = yaml.load(handle) or {}
                if isinstance(parsed, dict):
                    return parse_webdev_config(parsed, root, source=state_cfg)
        except (OSError, ValueError, ruamel_yaml.YAMLError):
            pass

    try:
        rcfg = repoconfig.load_repo_config(root)
        if rcfg.source == "yaml":
            raw_repo = repoconfig.read_raw_repo_config(root) or {}
            wb = raw_repo.get("webdev")
            if isinstance(wb, dict) and wb:
                return parse_webdev_config(wb, root, source=rcfg.path or "config.yaml")
        elif rcfg.source == "legacy-unmigrated" and rcfg.webdev:
            return parse_webdev_config(rcfg.webdev, root, source=rcfg.path or "legacy")
    except (OSError, ValueError):
        pass

    return WebdevConfig(services={}, defaults={}, raw={})
