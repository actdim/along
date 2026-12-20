#!/usr/bin/env python3
"""
alongkit.commands.inference - Modular CLI router for `along inference [show|ensure|env|launch]`.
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

from alongkit import envcfg, hostconfig, inference, proc, runtime_home, service_config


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

    p_launch = sub.add_parser("launch", help="Start a harness interactively on an endpoint")
    p_launch.add_argument("runtime", help="Target runtime (claude, codex, opencode, pi, dsh)")
    p_launch.add_argument("name", nargs="?", default=None, help="Endpoint name (defaults to inference.default)")
    p_launch.add_argument("--dry-run", action="store_true", help="Print redacted command and env without starting server or harness")
    p_launch.add_argument("-m", "--model", default=None, help="Optional model override")
    p_launch.add_argument("-b", "--binary", default=None, help="Optional runtime binary path override")

    return parser


def _print_help() -> None:
    print("Usage: along inference [show|ensure|env|launch] [options]")
    print("Subcommands:")
    print("  show    [<name>] [--health] [--json]")
    print("  ensure  [<name>] [--json]")
    print("  env     --runtime <claude|codex|opencode|pi|dsh> [<name>] [--format json|sh|ps1] [--no-ensure]")
    print("  launch  <runtime> [<endpoint>] [--dry-run] [-m|--model <id>] [-b|--binary <path>] [-- <extra args>]  Start a harness interactively on an endpoint")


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
    elif name == "launch":
        p.add_argument("runtime", help="Target runtime (claude, codex, opencode, pi, dsh)")
        p.add_argument("name", nargs="?", default=None, help="Endpoint name (defaults to inference.default)")
        p.add_argument("--dry-run", action="store_true", help="Print redacted command and env without starting server or harness")
        p.add_argument("-m", "--model", default=None, help="Optional model override")
        p.add_argument("-b", "--binary", default=None, help="Optional runtime binary path override")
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
    extra_args_hint: List[str] = []
    out_env = dict(launch.env)
    if launch.home_files:
        global_dir = service_config.resolve_global_dir()
        if not global_dir:
            print("[Error] Cannot resolve ALONG_HOME for runtime home files.", file=sys.stderr)
            return 2
        home_dir = os.path.join(global_dir, "inference", launch.runtime, _ep.name)
        try:
            if launch.runtime == "dsh":
                patch_path = runtime_home.prepare_dsh_home(home_dir, launch, _ep)
                extra_args_hint.extend(["--patch", patch_path])
            else:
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
            "args": [*launch.args, *extra_args_hint],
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

    args_hint = [*launch.args, *extra_args_hint]
    if launch.home_env and launch.home_files and launch.model and "--model" not in args_hint:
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


def _apply_launch_model_override(
    rt_canon: str,
    launch_env: Dict[str, str],
    model_override: Optional[str],
) -> Dict[str, str]:
    """Apply `--model` override to child env for harnesses without a top-level model flag."""
    override = (model_override or "").strip()
    env_out = dict(launch_env)
    if not override:
        return env_out
    if rt_canon == "dsh":
        env_out["DEEPSEEK_MODEL"] = override
    elif rt_canon == "opencode" and "OPENCODE_CONFIG_CONTENT" in env_out:
        try:
            cfg_obj = json.loads(env_out["OPENCODE_CONFIG_CONTENT"])
        except (json.JSONDecodeError, ValueError):
            return env_out
        if isinstance(cfg_obj, dict):
            if "/" in override:
                full_model = override
                model_id = override.split("/", 1)[1]
            else:
                full_model = f"along-local/{override}"
                model_id = override
            cfg_obj["model"] = full_model
            cfg_obj["small_model"] = full_model
            provider_cfg = ((cfg_obj.get("provider") or {}).get("along-local") or {})
            models_map = provider_cfg.get("models")
            if isinstance(models_map, dict) and model_id and model_id not in models_map:
                template = next(iter(models_map.values()), {})
                models_map[model_id] = dict(template) if isinstance(template, dict) else {}
            env_out["OPENCODE_CONFIG_CONTENT"] = json.dumps(cfg_obj, separators=(",", ":"))
    return env_out


def _handle_launch(args: List[str], *, repo_root: Optional[str] = None) -> int:
    if "--" in args:
        sep = args.index("--")
        parse_args = args[:sep]
        extra_args = args[sep + 1:]
    else:
        parse_args = list(args)
        extra_args = []

    parsed, code = _parse_subcmd("launch", parse_args)
    if parsed is None:
        return code

    env_map = service_config.load_service_env()
    try:
        cfg = hostconfig.load_host_config()
        ep, launch = inference.prepare_launch(
            parsed.runtime,
            parsed.name,
            ensure_endpoint=not parsed.dry_run,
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

    rt_canon = inference.canonical_runtime_name(parsed.runtime)
    try:
        binary = service_config.resolve_runner_binary(rt_canon, binary_override=parsed.binary)
        if not parsed.dry_run:
            resolved_defaults = service_config.OperationalDefaults(
                runtime=rt_canon,
                model=parsed.model,
                effort=None,
                binary=binary,
                role=None,
            )
            binary = service_config.preflight_runtime(resolved_defaults, binary_override=parsed.binary)
        elif not binary:
            binary = parsed.binary or rt_canon
    except service_config.RuntimeNotConfiguredError as exc:
        print(f"[Error] {exc}", file=sys.stderr)
        return 1

    dry_patch_path = "<temp, created at launch>/along-patch.yml" if rt_canon == "dsh" else None
    try:
        argv = inference.interactive_argv(
            rt_canon,
            launch,
            binary=binary,
            model_override=parsed.model,
            extra_args=extra_args,
            patch_path=dry_patch_path,
        )
    except inference.InferenceUnsupported as exc:
        print(f"[Error] {exc}", file=sys.stderr)
        return 2

    # Build child env in fixed order:
    # (a) copy os.environ -> (b) drop ROUTING_SCRUB_VARS -> (c) scrub_host_agent_env
    # -> (d) set temp runtime home (when needed) -> (e) launch.env -> (f) launch.secret_env.
    raw_env = dict(os.environ)
    after_routing = {k: v for k, v in raw_env.items() if k not in inference.ROUTING_SCRUB_VARS}
    scrubbed_names = set(raw_env) - set(after_routing)
    child_env = inference.scrub_host_agent_env(after_routing)
    scrubbed_names.update(set(after_routing) - set(child_env))

    effective_launch_env = _apply_launch_model_override(rt_canon, launch.env, parsed.model)
    cwd = os.getcwd()
    needs_home = runtime_home.needs_home(rt_canon)
    home_env_var = "CODEX_HOME" if rt_canon == "codex" else ("PI_CODING_AGENT_DIR" if rt_canon == "pi" else "")

    if parsed.dry_run:
        redacted = dict(effective_launch_env)
        for secret_key in launch.secret_env:
            redacted[secret_key] = "<redacted>"
        home_info: Optional[Dict[str, Any]] = None
        if needs_home:
            home_files = sorted(launch.home_files)
            if not home_files and rt_canon == "codex":
                home_files = ["config.toml", "hooks.json"]
            home_info = {"path": "<temp, created at launch>", "files": home_files}
        payload: Dict[str, Any] = {
            "runtime": rt_canon,
            "endpoint": ep.name,
            "cwd": cwd,
            "command": argv,
            "env": redacted,
            "scrubbed": sorted(scrubbed_names),
            "runtime_home": home_info,
        }
        out = json.dumps(payload, indent=2)
        print(inference.scrub_literal_secrets(out, launch.secret_values()))
        return 0

    effective_repo_root = repo_root or cwd
    if needs_home:
        prefix = f"along-{rt_canon}-"
        try:
            with runtime_home.temp_runtime_home(prefix) as home_dir:
                runtime_home.prepare_for(
                    rt_canon,
                    home_dir,
                    launch,
                    ep,
                    repo_root=effective_repo_root,
                    model_override=parsed.model,
                )
                run_argv = (
                    inference.interactive_argv(
                        rt_canon,
                        launch,
                        binary=binary,
                        model_override=parsed.model,
                        extra_args=extra_args,
                        patch_path=os.path.join(home_dir, "along-patch.yml"),
                    )
                    if rt_canon == "dsh"
                    else argv
                )
                if home_env_var:
                    child_env[home_env_var] = home_dir
                child_env.update(effective_launch_env)
                child_env.update(launch.secret_env)
                return proc.run_passthrough(run_argv, cwd=cwd, env=child_env)
        except KeyboardInterrupt:
            return 130
        except (OSError, RuntimeError, ValueError) as exc:
            print(f"[Error] {exc}", file=sys.stderr)
            return 1

    child_env.update(effective_launch_env)
    child_env.update(launch.secret_env)
    try:
        return proc.run_passthrough(argv, cwd=cwd, env=child_env)
    except KeyboardInterrupt:
        return 130


def handle_inference_command(repo_root: Optional[str], args: List[str]) -> int:
    """CLI handler for `along inference [show|ensure|env|launch] [options]`."""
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
    if subcmd == "launch":
        return _handle_launch(rest, repo_root=repo_root)

    if subcmd.startswith("-"):
        print(f"[Error] Unknown option '{args[0]}' for 'along inference'.", file=sys.stderr)
        _print_help()
        return 2

    print(
        f"[Error] Unknown inference subcommand '{subcmd}'. Expected show, ensure, env, or launch.",
        file=sys.stderr,
    )
    return 2


__all__ = [
    "build_parser",
    "handle_inference_command",
]
