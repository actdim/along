#!/usr/bin/env python3
"""
alongkit.commands.inference - Modular CLI router for `along inference [show|ensure|env]`.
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
from typing import Any, Dict, List, Optional, Tuple

from alongkit import envcfg, hostconfig, inference, runtime_home, service_config


def build_parser() -> argparse.ArgumentParser:
    """Build argparse parser for `along inference`."""
    parser = argparse.ArgumentParser(
        prog="along inference",
        description="Inspect, ensure, and export environment for host local inference endpoints.",
        allow_abbrev=False,
    )
    sub = parser.add_subparsers(dest="subcmd")

    p_show = sub.add_parser("show", help="Show configured local inference endpoints with provenance")
    p_show.add_argument("name", nargs="?", default=None, help="Optional endpoint name")
    p_show.add_argument("--health", action="store_true", help="Probe endpoint health_path")
    p_show.add_argument("--json", action="store_true", help="Output result as JSON")

    p_ensure = sub.add_parser("ensure", help="Ensure local inference endpoint is healthy (start if needed)")
    p_ensure.add_argument("name", nargs="?", default=None, help="Endpoint name (defaults to inference.default)")
    p_ensure.add_argument("--json", action="store_true", help="Output resolved endpoint as JSON")

    p_env = sub.add_parser("env", help="Emit runtime environment overrides and CLI args for an endpoint")
    p_env.add_argument("--runtime", required=True, help="Target runtime (claude, codex, opencode, pi, dsh)")
    p_env.add_argument("name", nargs="?", default=None, help="Endpoint name (defaults to inference.default)")
    p_env.add_argument(
        "--format",
        dest="fmt",
        choices=("json", "sh", "ps1"),
        default="json",
        help="Output format (default: json)",
    )
    p_env.add_argument("--no-ensure", action="store_true", help="Skip ensure/health check before emitting env")

    return parser


def _print_help() -> None:
    print("Usage: along inference [show|ensure|env] [options]")
    print("Subcommands:")
    print("  show    [<name>] [--health] [--json]")
    print("  ensure  [<name>] [--json]")
    print("  env     --runtime <claude|codex|opencode|pi|dsh> [<name>] [--format json|sh|ps1] [--no-ensure]")


def _subparser_for(name: str) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog=f"along inference {name}", allow_abbrev=False)
    if name == "show":
        p.add_argument("name", nargs="?", default=None, help="Optional endpoint name")
        p.add_argument("--health", action="store_true", help="Probe endpoint health_path")
        p.add_argument("--json", action="store_true", help="Output result as JSON")
    elif name == "ensure":
        p.add_argument("name", nargs="?", default=None, help="Endpoint name (defaults to inference.default)")
        p.add_argument("--json", action="store_true", help="Output resolved endpoint as JSON")
    elif name == "env":
        p.add_argument("--runtime", required=True, help="Target runtime (claude, codex, opencode, pi, dsh)")
        p.add_argument("name", nargs="?", default=None, help="Endpoint name (defaults to inference.default)")
        p.add_argument(
            "--format",
            dest="fmt",
            choices=("json", "sh", "ps1"),
            default="json",
            help="Output format (default: json)",
        )
        p.add_argument("--no-ensure", action="store_true", help="Skip ensure/health check before emitting env")
    return p


def _parse_subcmd(name: str, args: List[str]) -> Tuple[Optional[argparse.Namespace], int]:
    subparser = _subparser_for(name)
    try:
        return subparser.parse_args(args), 0
    except SystemExit as exc:
        code = int(exc.code) if exc.code is not None else 2
        return None, code


def _endpoint_payload(
    ep: inference.Endpoint,
    default_name: Optional[str],
    env_map: Dict[str, str],
    source_fallback: str,
    probe_health: Optional[bool],
) -> Dict[str, Any]:
    if not ep.api_key_ref:
        key_status = "none"
    else:
        try:
            resolved_key = envcfg.resolve_env_string(
                ep.api_key_ref,
                env_map,
                key_path=f"inference.endpoints.{ep.name}.api_key",
                source=ep.source_path or source_fallback,
            )
            key_status = "set" if resolved_key else "unset"
        except envcfg.EnvInterpolationError:
            key_status = "unset"
    data: Dict[str, Any] = {
        "name": ep.name,
        "default": ep.name == default_name,
        "base_url": ep.base_url,
        "model": ep.model,
        "context": ep.context,
        "apis": list(ep.apis),
        "api_key": ep.api_key_ref,
        "api_key_status": key_status,
        "health_path": ep.health_path,
        "health_check": ep.health_check,
        "ensure": list(ep.ensure),
        "ensure_timeout": ep.ensure_timeout,
        "source": ep.source_path or source_fallback,
    }
    if ep.profile:
        data["profile"] = ep.profile
    if probe_health is not None:
        data["healthy"] = probe_health
    return data


def _handle_show(args: List[str]) -> int:
    parsed, code = _parse_subcmd("show", args)
    if parsed is None:
        return code

    try:
        cfg = hostconfig.load_host_config()
        endpoints = inference.load_endpoints(cfg)
    except (hostconfig.HostConfigError, inference.InferenceError) as exc:
        print(f"[Error] {exc}", file=sys.stderr)
        return 2

    env_map = service_config.load_service_env()
    default_name = cfg.inference.get("default") if isinstance(cfg.inference, dict) else None
    source_label = cfg.path or "~/.along/config.yaml"

    if parsed.name:
        if parsed.name not in endpoints:
            print(
                f"[Error] Inference endpoint '{parsed.name}' is not configured in {source_label}.",
                file=sys.stderr,
            )
            return 2
        selected = [endpoints[parsed.name]]
    else:
        selected = [endpoints[k] for k in sorted(endpoints)]

    items: List[Dict[str, Any]] = []
    for ep in selected:
        healthy = (inference.health(ep) if ep.health_check else None) if parsed.health else None
        items.append(_endpoint_payload(ep, default_name, env_map, source_label, healthy))

    if parsed.json:
        print(
            json.dumps(
                {
                    "default": default_name,
                    "source": source_label,
                    "endpoints": items,
                },
                indent=2,
            )
        )
        return 0

    if not items:
        print(f"No inference endpoints configured ({source_label}).")
        return 0

    print(f"Host config: {source_label}")
    for item in items:
        marker = " (default)" if item["default"] else ""
        print(f"- {item['name']}{marker}")
        print(f"  base_url:       {item['base_url']}")
        print(f"  model:          {item['model']}")
        print(f"  context:        {item['context']}")
        print(f"  apis:           {', '.join(item['apis'])}")
        print(f"  api_key:        {item['api_key'] or '(none)'} ({item['api_key_status']})")
        print(f"  health_path:    {item['health_path']}")
        print(f"  health_check:   {item['health_check']}")
        print(f"  ensure:         {json.dumps(item['ensure'])}")
        print(f"  ensure_timeout: {item['ensure_timeout']}")
        print(f"  source:         {item['source']}")
        if "healthy" in item:
            print(f"  healthy:        {item['healthy']}")
        elif parsed.health and not item["health_check"]:
            print("  healthy:        skipped (health_check: false)")
    return 0


def _handle_ensure(args: List[str]) -> int:
    parsed, code = _parse_subcmd("ensure", args)
    if parsed is None:
        return code

    try:
        cfg = hostconfig.load_host_config()
        ep = inference.resolve(parsed.name, host=cfg)
    except (hostconfig.HostConfigError, inference.InferenceNotConfigured) as exc:
        print(f"[Error] {exc}", file=sys.stderr)
        return 2

    try:
        resolved = inference.ensure(ep)
    except inference.InferenceUnavailable as exc:
        print(f"[Error] {exc}", file=sys.stderr)
        return 1

    env_map = service_config.load_service_env()
    default_name = cfg.inference.get("default") if isinstance(cfg.inference, dict) else None
    source_label = cfg.path or "~/.along/config.yaml"
    payload = _endpoint_payload(
        resolved,
        default_name,
        env_map,
        source_label,
        True if resolved.health_check else None,
    )

    if parsed.json:
        print(json.dumps(payload, indent=2))
        return 0

    print(f"Endpoint '{resolved.name}' ready: {resolved.base_url} (model={resolved.model}, context={resolved.context})")
    if resolved.profile:
        print(f"  profile: {resolved.profile}")
    print(f"  apis:    {', '.join(resolved.apis)}")
    print(f"  source:  {payload['source']}")
    return 0


def _format_sh_single(val: str) -> str:
    return "'" + val.replace("'", "'\"'\"'") + "'"


def _format_ps1_single(val: str) -> str:
    return "'" + val.replace("'", "''") + "'"


def _handle_env(args: List[str]) -> int:
    parsed, code = _parse_subcmd("env", args)
    if parsed is None:
        return code

    env_map = service_config.load_service_env()
    try:
        cfg = hostconfig.load_host_config()
        _ep, launch = inference.prepare_launch(
            parsed.runtime,
            parsed.name,
            ensure_endpoint=not parsed.no_ensure,
            host=cfg,
            env_map=env_map,
        )
    except (
        hostconfig.HostConfigError,
        inference.InferenceNotConfigured,
        inference.InferenceUnsupported,
    ) as exc:
        print(f"[Error] {exc}", file=sys.stderr)
        return 2
    except inference.InferenceUnavailable as exc:
        print(f"[Error] {exc}", file=sys.stderr)
        return 1

    home_dir: Optional[str] = None
    out_env = dict(launch.env)
    if launch.home_files:
        global_dir = service_config.resolve_global_dir()
        if not global_dir:
            print("[Error] Cannot resolve ALONG_HOME for runtime home files.", file=sys.stderr)
            return 2
        home_dir = os.path.join(global_dir, "inference", launch.runtime, _ep.name)
        try:
            runtime_home.prepare_pi_home(home_dir, launch, repo_root=None)
        except (OSError, RuntimeError, ValueError) as exc:
            print(f"[Error] {exc}", file=sys.stderr)
            return 1
        if launch.home_env:
            out_env[launch.home_env] = home_dir

    secrets = launch.secret_values()
    if parsed.fmt == "json":
        payload: Dict[str, Any] = {
            "env": out_env,
            "secret_refs": dict(launch.secret_refs),
            "args": list(launch.args),
            "model": launch.model,
        }
        if home_dir:
            payload["home_dir"] = home_dir
        out = json.dumps(payload, indent=2)
        print(inference.scrub_literal_secrets(out, secrets))
        return 0

    for target_var, source_var in launch.secret_refs.items():
        if source_var and source_var not in os.environ and env_map.get(source_var):
            print(
                f"[Note] '{source_var}' is resolved from ~/.along/.env and is not set in the current shell; "
                f"load ~/.along/.env before using ${source_var} for {target_var}.",
                file=sys.stderr,
            )

    lines: List[str] = []
    if parsed.fmt == "sh":
        for k, v in out_env.items():
            lines.append(f"export {k}={_format_sh_single(v)}")
        for target_var, source_var in launch.secret_refs.items():
            lines.append(f'export {target_var}="${source_var}"')
    else:
        for k, v in out_env.items():
            lines.append(f"$env:{k} = {_format_ps1_single(v)}")
        for target_var, source_var in launch.secret_refs.items():
            lines.append(f"$env:{target_var} = $env:{source_var}")

    args_hint = list(launch.args)
    if launch.home_files and launch.model and "--model" not in args_hint:
        args_hint.extend(["--model", launch.model])
    if args_hint:
        joined_args = " ".join(args_hint)
        lines.append(f"# args: {joined_args}")
        print(
            f"[Note] Runtime '{launch.runtime}' requires extra CLI args: {joined_args}",
            file=sys.stderr,
        )

    out_text = "\n".join(lines)
    if out_text:
        print(inference.scrub_literal_secrets(out_text, secrets))
    return 0


def handle_inference_command(repo_root: Optional[str], args: List[str]) -> int:
    """CLI handler for `along inference [show|ensure|env] [options]`."""
    del repo_root
    if not args or args[0] in ("-h", "--help", "help"):
        _print_help()
        return 0

    subcmd = args[0].lower().strip()
    rest = args[1:]
    if subcmd == "show":
        return _handle_show(rest)
    if subcmd == "ensure":
        return _handle_ensure(rest)
    if subcmd == "env":
        return _handle_env(rest)

    if subcmd.startswith("-"):
        print(f"[Error] Unknown option '{args[0]}' for 'along inference'.", file=sys.stderr)
        _print_help()
        return 2

    print(
        f"[Error] Unknown inference subcommand '{subcmd}'. Expected show, ensure, or env.",
        file=sys.stderr,
    )
    return 2


__all__ = [
    "build_parser",
    "handle_inference_command",
]
