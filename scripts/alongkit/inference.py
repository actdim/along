#!/usr/bin/env python3
"""
alongkit.inference - Host local inference endpoint resolution, readiness, and runtime launch wiring.

Reads endpoint descriptors from `~/.along/config.yaml` (`inference:`), resolves secrets only
from `api_key_env` against process environment or `~/.along/.env`, checks or starts servers
idempotently via opaque `ensure` argv commands, and builds non-guessing runtime launch
environments/arguments per wire API.
"""

from __future__ import annotations

if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along --help   (or: python scripts/along_exec.py inference --help)"
    )

from dataclasses import dataclass, field, replace
import json
import time
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple
import urllib.error
import urllib.request

from . import hostconfig, proc, service_config
from .exceptions import AlongError
from .telemetry.redactor import Redactor

VALID_APIS: Tuple[str, ...] = hostconfig.INFERENCE_APIS
DEFAULT_HEALTH_PATH: str = "/health"
DEFAULT_ENSURE_TIMEOUT: float = 300.0
NON_SECRET_PLACEHOLDER_KEY: str = "local-no-key"
DEFAULT_CODEX_KEY_ENV: str = "ALONG_LOCAL_INFERENCE_KEY"

RUNTIME_ALIASES: Dict[str, str] = {
    "claude": "claude",
    "claude-code": "claude",
    "codex": "codex",
    "opencode": "opencode",
    "open-code": "opencode",
    "pi": "pi",
    "pi-coding-agent": "pi",
}

RUNTIME_API_MAP: Dict[str, str] = {
    "claude": "anthropic-messages",
    "codex": "openai-responses",
    "opencode": "openai-chat",
}


class InferenceError(AlongError):
    """Base error for host local inference operations."""


class InferenceNotConfigured(InferenceError):
    """Raised when no matching inference endpoint is configured in `~/.along/config.yaml`."""


class InferenceUnavailable(InferenceError):
    """Raised when an inference endpoint is unreachable or fails its `ensure` command."""


class InferenceUnsupported(InferenceError):
    """Raised when a runtime lacks custom endpoint support or the endpoint lacks its API."""


@dataclass(frozen=True)
class Endpoint:
    """Resolved host-level local inference endpoint descriptor."""

    name: str
    base_url: str
    model: str
    context: int
    apis: Tuple[str, ...]
    api_key_env: Optional[str] = None
    health_path: str = DEFAULT_HEALTH_PATH
    ensure: Tuple[str, ...] = ()
    ensure_timeout: float = DEFAULT_ENSURE_TIMEOUT
    source_path: Optional[str] = None
    profile: Optional[str] = None


@dataclass(frozen=True)
class Launch:
    """Environment and CLI overrides mapping an Endpoint onto one runtime adapter."""

    env: Dict[str, str]
    secret_env: Dict[str, str] = field(repr=False, default_factory=dict)
    secret_refs: Dict[str, str] = field(default_factory=dict)
    args: Tuple[str, ...] = ()
    model: str = ""
    runtime: str = ""
    endpoint_name: str = ""

    def __repr__(self) -> str:
        masked = {k: "<redacted>" for k in self.secret_env}
        return (
            f"Launch(runtime={self.runtime!r}, endpoint_name={self.endpoint_name!r}, "
            f"model={self.model!r}, env={self.env!r}, secret_env={masked!r}, "
            f"secret_refs={self.secret_refs!r}, args={self.args!r})"
        )

    def __str__(self) -> str:
        return repr(self)

    def redacted_env(self) -> Dict[str, str]:
        """Return combined `env` + `secret_env` with secret values masked as `<redacted>`."""
        merged = dict(self.env)
        for key in self.secret_env:
            merged[key] = "<redacted>"
        return merged

    def secret_values(self) -> Tuple[str, ...]:
        """Return non-empty secret strings carried by this launch (for output scrubbing)."""
        return tuple(v for v in self.secret_env.values() if v)


def scrub_literal_secrets(text: str, secrets: Iterable[str] = ()) -> str:
    """Replace explicit secret literals in `text` without altering non-secret var names."""
    cleaned = text or ""
    for secret in secrets:
        if secret and len(secret) >= 3:
            cleaned = cleaned.replace(secret, "<redacted>")
    return cleaned


def redact_secrets_in_text(text: str, secrets: Iterable[str] = ()) -> str:
    """Mask regex-detected credentials and explicit `secrets` literals in text."""
    return scrub_literal_secrets(Redactor().sanitize_text(text or ""), secrets)


def _endpoint_from_raw(name: str, raw_ep: Mapping[str, Any], source_path: Optional[str]) -> Endpoint:
    health_path = str(raw_ep.get("health_path") or DEFAULT_HEALTH_PATH).strip() or DEFAULT_HEALTH_PATH
    if not health_path.startswith("/"):
        health_path = "/" + health_path
    raw_ensure = raw_ep.get("ensure")
    ensure_tuple = tuple(str(a) for a in raw_ensure) if isinstance(raw_ensure, Sequence) and not isinstance(raw_ensure, (str, bytes)) else ()
    raw_timeout = raw_ep.get("ensure_timeout")
    ensure_timeout = float(raw_timeout) if raw_timeout is not None else DEFAULT_ENSURE_TIMEOUT
    raw_key_env = raw_ep.get("api_key_env")
    api_key_env = str(raw_key_env).strip() if isinstance(raw_key_env, str) and raw_key_env.strip() else None
    raw_profile = raw_ep.get("profile")
    profile = str(raw_profile).strip() if isinstance(raw_profile, str) and raw_profile.strip() else None
    return Endpoint(
        name=name,
        base_url=str(raw_ep["base_url"]).strip().rstrip("/"),
        model=str(raw_ep["model"]).strip(),
        context=int(raw_ep["context"]),
        apis=tuple(str(a).strip() for a in raw_ep["apis"]),
        api_key_env=api_key_env,
        health_path=health_path,
        ensure=ensure_tuple,
        ensure_timeout=ensure_timeout,
        source_path=source_path,
        profile=profile,
    )


def _host_source_label(host: hostconfig.HostConfig) -> str:
    return host.path or "~/.along/config.yaml"


def load_endpoints(
    host: Optional[hostconfig.HostConfig] = None,
    *,
    global_dir: Optional[str] = None,
    environ: Optional[Mapping[str, str]] = None,
) -> Dict[str, Endpoint]:
    """Load and validate all `inference.endpoints` entries from host config."""
    cfg = host if host is not None else hostconfig.load_host_config(global_dir=global_dir, environ=environ)
    raw_inf = cfg.inference or {}
    if not raw_inf:
        return {}
    errors: List[str] = []
    hostconfig._validate_inference(raw_inf, errors)
    if errors:
        raise InferenceNotConfigured(
            f"Invalid inference configuration in {_host_source_label(cfg)}: {'; '.join(errors)}"
        )
    raw_eps = raw_inf.get("endpoints") or {}
    return {
        str(name): _endpoint_from_raw(str(name), ep, cfg.path)
        for name, ep in raw_eps.items()
    }


def resolve(
    name: Optional[str] = None,
    *,
    host: Optional[hostconfig.HostConfig] = None,
    global_dir: Optional[str] = None,
    environ: Optional[Mapping[str, str]] = None,
) -> Endpoint:
    """Resolve `name` (or `inference.default` when `name` is None) to an `Endpoint`."""
    cfg = host if host is not None else hostconfig.load_host_config(global_dir=global_dir, environ=environ)
    endpoints = load_endpoints(cfg)
    src = _host_source_label(cfg)
    if not endpoints:
        raise InferenceNotConfigured(
            f"No inference endpoints configured in {src} (add an 'inference.endpoints' section in ~/.along/config.yaml)."
        )

    target = name
    if target is None:
        raw_default = (cfg.inference or {}).get("default")
        if not isinstance(raw_default, str) or not raw_default.strip():
            raise InferenceNotConfigured(
                f"No default inference endpoint ('inference.default') set in {src}; "
                f"pass an explicit name (available: {', '.join(sorted(endpoints))})."
            )
        target = raw_default.strip()

    if target not in endpoints:
        raise InferenceNotConfigured(
            f"Inference endpoint '{target}' not found in {src} "
            f"(configured: {', '.join(sorted(endpoints))})."
        )
    return endpoints[target]


def health(endpoint: Endpoint, timeout: float = 3.0) -> bool:
    """Return True when HTTP GET `<base_url><health_path>` returns 2xx."""
    url = f"{endpoint.base_url.rstrip('/')}{endpoint.health_path}"
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return 200 <= getattr(resp, "status", resp.getcode()) < 300
    except (urllib.error.HTTPError, urllib.error.URLError, OSError, TimeoutError, ValueError):
        return False


def _apply_ensure_overrides(endpoint: Endpoint, stdout_text: str) -> Endpoint:
    """Parse optional JSON descriptor on the last non-empty stdout line and override static fields."""
    lines = [ln.strip() for ln in (stdout_text or "").splitlines() if ln.strip()]
    if not lines:
        return endpoint
    last = lines[-1]
    if not last.startswith("{"):
        return endpoint
    try:
        data = json.loads(last)
    except (json.JSONDecodeError, ValueError):
        return endpoint
    if not isinstance(data, dict):
        return endpoint

    updates: Dict[str, Any] = {}
    if isinstance(data.get("base_url"), str) and data["base_url"].strip():
        updates["base_url"] = data["base_url"].strip().rstrip("/")
    if isinstance(data.get("model"), str) and data["model"].strip():
        updates["model"] = data["model"].strip()
    ctx = data.get("context")
    if isinstance(ctx, int) and not isinstance(ctx, bool) and ctx > 0:
        updates["context"] = ctx
    apis = data.get("apis")
    if isinstance(apis, list) and apis and all(isinstance(a, str) and a in VALID_APIS for a in apis):
        updates["apis"] = tuple(apis)
    if isinstance(data.get("profile"), str) and data["profile"].strip():
        updates["profile"] = data["profile"].strip()
    return replace(endpoint, **updates) if updates else endpoint


def _collect_known_secrets(endpoint: Endpoint, env_map: Mapping[str, str], extra: Sequence[str] = ()) -> Tuple[str, ...]:
    vals: List[str] = [s for s in extra if s]
    if endpoint.api_key_env:
        val = env_map.get(endpoint.api_key_env)
        if val:
            vals.append(val)
    return tuple(vals)


def ensure(
    endpoint: Endpoint,
    *,
    global_dir: Optional[str] = None,
    environ: Optional[Mapping[str, str]] = None,
    poll_interval: float = 2.0,
) -> Endpoint:
    """Ensure `endpoint` is healthy, invoking `endpoint.ensure` argv if needed."""
    if health(endpoint):
        return endpoint

    if not endpoint.ensure:
        raise InferenceUnavailable(
            f"Inference endpoint '{endpoint.name}' ({endpoint.base_url}{endpoint.health_path}) "
            "is not reachable and has no 'ensure' command configured."
        )

    env_map = service_config.load_service_env(global_dir=global_dir, environ=environ)
    known_secrets = _collect_known_secrets(endpoint, env_map)
    cmd_env = dict(environ) if environ is not None else None
    result = proc.run_capture(list(endpoint.ensure), timeout=endpoint.ensure_timeout, env=cmd_env)

    err_tail = redact_secrets_in_text((result.stderr or "").strip(), known_secrets)
    if len(err_tail) > 800:
        err_tail = err_tail[-800:]

    if result.returncode == 124:
        raise InferenceUnavailable(
            f"Ensure command for '{endpoint.name}' timed out after {endpoint.ensure_timeout}s"
            + (f": {err_tail}" if err_tail else ".")
        )
    if result.returncode != 0:
        raise InferenceUnavailable(
            f"Ensure command for '{endpoint.name}' failed (exit {result.returncode})"
            + (f": {err_tail}" if err_tail else ".")
        )

    updated = _apply_ensure_overrides(endpoint, result.stdout or "")
    deadline = time.monotonic() + max(0.1, float(updated.ensure_timeout))
    while not health(updated):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise InferenceUnavailable(
                f"Inference endpoint '{updated.name}' did not pass health check "
                f"{updated.base_url}{updated.health_path} within {updated.ensure_timeout}s"
                + (f" ({err_tail})" if err_tail else ".")
            )
        time.sleep(min(poll_interval, remaining))
    return updated


def resolve_endpoint_key(
    endpoint: Endpoint,
    env_map: Mapping[str, str],
) -> Tuple[str, str, bool]:
    """Return `(key_value, source_var_name, is_secret)` for `endpoint`."""
    if endpoint.api_key_env:
        val = env_map.get(endpoint.api_key_env)
        if val is not None and val != "":
            return val, endpoint.api_key_env, True
    return NON_SECRET_PLACEHOLDER_KEY, DEFAULT_CODEX_KEY_ENV, False


def canonical_runtime_name(runtime: str) -> str:
    """Normalize runtime alias for inference mapping lookups."""
    raw = (runtime or "").strip().lower()
    return RUNTIME_ALIASES.get(raw, raw)


def runtime_launch(
    runtime: str,
    endpoint: Endpoint,
    env_map: Optional[Mapping[str, str]] = None,
    *,
    global_dir: Optional[str] = None,
) -> Launch:
    """Build `Launch` env, secret_env, refs, args, and model targeting `endpoint` for `runtime`."""
    rt = canonical_runtime_name(runtime)
    if rt == "pi":
        raise InferenceUnsupported(
            f"runtime '{runtime}' has no custom endpoint support yet "
            "(installed Pi ignores OPENAI_BASE_URL for custom models; see feat--pi-custom-endpoint-support)"
        )
    if rt not in RUNTIME_API_MAP:
        raise InferenceUnsupported(f"runtime '{runtime}' has no custom endpoint support")

    needed_api = RUNTIME_API_MAP[rt]
    if needed_api not in endpoint.apis:
        raise InferenceUnsupported(
            f"endpoint '{endpoint.name}' does not declare required API '{needed_api}' for runtime '{rt}' "
            f"(declared: {', '.join(endpoint.apis)})"
        )

    resolved_env = env_map if env_map is not None else service_config.load_service_env(global_dir=global_dir)
    key_val, source_var, is_secret = resolve_endpoint_key(endpoint, resolved_env)

    env: Dict[str, str] = {}
    secret_env: Dict[str, str] = {}
    secret_refs: Dict[str, str] = {}
    args: Tuple[str, ...] = ()
    model = endpoint.model

    if rt == "claude":
        env = {
            "ANTHROPIC_BASE_URL": endpoint.base_url,
            "ANTHROPIC_API_KEY": "",
            "ANTHROPIC_MODEL": endpoint.model,
            "ANTHROPIC_DEFAULT_OPUS_MODEL": endpoint.model,
            "ANTHROPIC_DEFAULT_SONNET_MODEL": endpoint.model,
            "ANTHROPIC_DEFAULT_HAIKU_MODEL": endpoint.model,
            "ANTHROPIC_SMALL_FAST_MODEL": endpoint.model,
            "CLAUDE_CODE_SUBAGENT_MODEL": endpoint.model,
            "CLAUDE_CODE_MAX_CONTEXT_TOKENS": str(endpoint.context),
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
            "API_TIMEOUT_MS": "600000",
        }
        if is_secret:
            secret_env["ANTHROPIC_AUTH_TOKEN"] = key_val
            secret_refs["ANTHROPIC_AUTH_TOKEN"] = source_var
        else:
            env["ANTHROPIC_AUTH_TOKEN"] = key_val
    elif rt == "codex":
        if is_secret:
            secret_env[source_var] = key_val
            secret_refs[source_var] = source_var
        else:
            env[source_var] = key_val
        # Omit inner double quotes around values: Codex falls back to plain strings for
        # URLs/names and inner quotes would be mangled by cmd.exe/npx.cmd shims on Windows.
        args = (
            "-c", "model_provider=along-local",
            "-c", "model_providers.along-local.name=along-local",
            "-c", f"model_providers.along-local.base_url={endpoint.base_url}/v1",
            "-c", "model_providers.along-local.wire_api=responses",
            "-c", f"model_providers.along-local.env_key={source_var}",
            "-c", f"model_context_window={endpoint.context}",
        )
    elif rt == "opencode":
        if is_secret:
            secret_env[source_var] = key_val
            secret_refs[source_var] = source_var
        else:
            env[source_var] = key_val
        oc_cfg = {
            "provider": {
                "along-local": {
                    "npm": "@ai-sdk/openai-compatible",
                    "name": "Along local inference",
                    "options": {
                        "baseURL": f"{endpoint.base_url}/v1",
                        "apiKey": f"{{env:{source_var}}}",
                    },
                    "models": {
                        endpoint.model: {
                            "name": f"local: {endpoint.profile or endpoint.model}",
                            "tool_call": True,
                            "reasoning": True,
                            "limit": {
                                "context": endpoint.context,
                                "output": max(1, endpoint.context // 4),
                            },
                        }
                    },
                }
            },
            "model": f"along-local/{endpoint.model}",
            "small_model": f"along-local/{endpoint.model}",
        }
        env["OPENCODE_CONFIG_CONTENT"] = json.dumps(oc_cfg, separators=(",", ":"))
        model = f"along-local/{endpoint.model}"

    return Launch(
        env=env,
        secret_env=secret_env,
        secret_refs=secret_refs,
        args=args,
        model=model,
        runtime=rt,
        endpoint_name=endpoint.name,
    )


__all__ = [
    "DEFAULT_CODEX_KEY_ENV",
    "DEFAULT_ENSURE_TIMEOUT",
    "DEFAULT_HEALTH_PATH",
    "Endpoint",
    "InferenceError",
    "InferenceNotConfigured",
    "InferenceUnavailable",
    "InferenceUnsupported",
    "Launch",
    "NON_SECRET_PLACEHOLDER_KEY",
    "RUNTIME_API_MAP",
    "VALID_APIS",
    "canonical_runtime_name",
    "ensure",
    "health",
    "load_endpoints",
    "redact_secrets_in_text",
    "resolve",
    "resolve_endpoint_key",
    "runtime_launch",
    "scrub_literal_secrets",
]
