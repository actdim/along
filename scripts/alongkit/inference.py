#!/usr/bin/env python3
"""
alongkit.inference - Host local inference endpoint resolution, readiness, and runtime launch wiring.

Reads endpoint descriptors from `~/.along/config.yaml` (`inference:`), resolves secrets only
from `api_key` Compose references against process environment or `~/.along/.env`, checks or starts
servers idempotently via opaque `ensure` argv commands, and builds non-guessing runtime launch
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
import re
import time
from typing import Any, Dict, FrozenSet, Iterable, List, Mapping, Optional, Sequence, Tuple
import urllib.error
import urllib.request

from . import envcfg, hostconfig, proc, service_config, session
from .exceptions import AlongError
from .telemetry.redactor import Redactor

VALID_APIS: Tuple[str, ...] = hostconfig.INFERENCE_APIS
DEFAULT_HEALTH_PATH: str = "/health"
DEFAULT_ENSURE_TIMEOUT: float = 300.0
NON_SECRET_PLACEHOLDER_KEY: str = "local-no-key"
DEFAULT_CODEX_KEY_ENV: str = "ALONG_LOCAL_INFERENCE_KEY"

ROUTED_RUNTIMES: Tuple[str, ...] = ("claude", "codex", "opencode", "pi", "dsh")

ROUTING_SCRUB_VARS: FrozenSet[str] = frozenset({
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "ANTHROPIC_BASE_URL",
    "CLAUDE_CODE_OAUTH_TOKEN",
    "CLAUDE_CONFIG_DIR",
    "OPENAI_API_KEY",
    "OPENAI_BASE_URL",
    "CODEX_HOME",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "OPENROUTER_API_KEY",
    "DEEPSEEK_API_KEY",
    "DEEPSEEK_BASE_URL",
    "DEEPSEEK_MODEL",
})

#: Environment variables that would tie a child runtime to the parent agent session.
PARENT_SESSION_VARS: Tuple[str, ...] = tuple(session.SESSION_ENV_VARS) + (
    "CLAUDECODE",
    "CLAUDE_CODE_ENTRYPOINT",
    "CLAUDE_CODE_SSE_PORT",
)

#: Variables a host agent (Claude Code CLI or desktop app) sets for its own child processes:
#: session ids, host auth refresh, messaging sockets. User settings such as
#: CLAUDE_CODE_SUBAGENT_MODEL or CLAUDE_CODE_MAX_CONTEXT_TOKENS are not listed and pass through.
HOST_AGENT_VAR_PREFIXES: Tuple[str, ...] = (
    "CLAUDE_AGENT_SDK_",
    "CLAUDE_PREVIEW_",
    "CLAUDE_CODE_HOST_",
    "CLAUDE_CODE_CHILD_",
    "CLAUDE_CODE_MESSAGING_",
    "CLAUDE_CODE_SESSION_",
    "CLAUDE_CODE_STARTUP_",
    "CLAUDE_CODE_EMIT_",
    "CLAUDE_CODE_ENABLE_",
)

HOST_AGENT_VARS: Tuple[str, ...] = (
    "CLAUDE_PID",
    "CLAUDE_EFFORT",
    "CLAUDE_CODE_ACCOUNT_UUID",
    "CLAUDE_CODE_ORGANIZATION_UUID",
    "CLAUDE_CODE_USER_EMAIL",
    "CLAUDE_CODE_SDK_HAS_HOST_AUTH_REFRESH",
    "CLAUDE_CODE_EAGER_FLUSH",
    "CLAUDE_CODE_REPORT_FINDINGS",
    "CLAUDE_CODE_SIMPLE",
    "CLAUDE_CODE_DISABLE_CRON",
    "CLAUDE_CODE_DISABLE_TERMINAL_TITLE",
    "CLAUDE_CODE_TERMINAL_MCP_TOOLS",
    "CLAUDE_CODE_STARTER_READS_FOLDER_SETTINGS",
    "CLAUDE_CODE_DESKTOP_APP_VERSION",
    "CLAUDE_CODE_EXECPATH",
)

PROVIDER_KEY_VARS: Tuple[str, ...] = ("ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_API_KEY")

_CODEX_INTERACTIVE_HOOK_TRUST_CACHE: Dict[str, bool] = {}

RUNTIME_ALIASES: Dict[str, str] = {
    "claude": "claude",
    "claude-code": "claude",
    "codex": "codex",
    "deepseek": "dsh",
    "deepseek-harness": "dsh",
    "dsh": "dsh",
    "opencode": "opencode",
    "open-code": "opencode",
    "pi": "pi",
    "pi-coding-agent": "pi",
}

RUNTIME_API_MAP: Dict[str, str] = {
    "claude": "anthropic-messages",
    "codex": "openai-responses",
    "dsh": "openai-chat",
    "opencode": "openai-chat",
    "pi": "openai-chat",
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
    api_key_ref: Optional[str] = None
    health_path: str = DEFAULT_HEALTH_PATH
    ensure: Tuple[str, ...] = ()
    ensure_timeout: float = DEFAULT_ENSURE_TIMEOUT
    source_path: Optional[str] = None
    profile: Optional[str] = None
    health_check: bool = True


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
    home_files: Dict[str, str] = field(repr=False, default_factory=dict)
    home_env: str = ""

    def __repr__(self) -> str:
        masked = {k: "<redacted>" for k in self.secret_env}
        home_names = sorted(self.home_files)
        return (
            f"Launch(runtime={self.runtime!r}, endpoint_name={self.endpoint_name!r}, "
            f"model={self.model!r}, env={self.env!r}, secret_env={masked!r}, "
            f"secret_refs={self.secret_refs!r}, args={self.args!r}, "
            f"home_env={self.home_env!r}, home_files={home_names!r})"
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


def _is_host_agent_var(name: str, env: Mapping[str, str]) -> bool:
    if name in PARENT_SESSION_VARS or name in HOST_AGENT_VARS:
        return True
    if name.startswith(HOST_AGENT_VAR_PREFIXES):
        return True
    # The desktop app points its children at a local auth proxy with no key of its own; a
    # provider configured by the user (local llama.cpp, DeepSeek) comes with a key and stays.
    return name == "ANTHROPIC_BASE_URL" and not any(k in env for k in PROVIDER_KEY_VARS)


def scrub_host_agent_env(env: Mapping[str, str]) -> Dict[str, str]:
    """Return a copy of `env` with parent-session and host-agent variables removed."""
    return {k: v for k, v in env.items() if not _is_host_agent_var(k, env)}


def supports_codex_interactive_hook_trust(binary: str) -> bool:
    """Return True when interactive `<binary> --help` advertises `--dangerously-bypass-hook-trust`."""
    if binary in _CODEX_INTERACTIVE_HOOK_TRUST_CACHE:
        return _CODEX_INTERACTIVE_HOOK_TRUST_CACHE[binary]
    result = proc.run_capture([binary, "--help"], timeout=10)
    combined = f"{result.stdout or ''}\n{result.stderr or ''}"
    supported = "--dangerously-bypass-hook-trust" in combined
    _CODEX_INTERACTIVE_HOOK_TRUST_CACHE[binary] = supported
    return supported


def interactive_argv(
    runtime: str,
    launch: Launch,
    *,
    binary: str,
    model_override: Optional[str] = None,
    extra_args: Sequence[str] = (),
    patch_path: Optional[str] = None,
) -> List[str]:
    """Build interactive CLI argv (no headless automation flags) for a configured `Launch`.

    Verified on Windows host (2026-12-20):
    - `claude` (2.1.346): starts interactive TUI by default without a prompt; supports
      `--model <id>` (applied only when `model_override` is passed; otherwise `Launch.env`
      carries `ANTHROPIC_MODEL` and family variables).
    - `codex` (0.178.0): starts interactive TUI with no subcommand; accepts `-m <model>` and
      `Launch.args` (`-c ...`); top-level `codex --help` advertises
      `--dangerously-bypass-hook-trust` (probed at runtime; raises `InferenceUnsupported`
      when absent so Codex never starts with skipped Along hooks).
    - `opencode` (v2.4.2): starts interactive TUI with no subcommand; top-level `opencode`
      rejects both `-m` and `--model` (`Unrecognized flag`). Passes `--standalone` so a
      private server reads `OPENCODE_CONFIG_CONTENT` (`model: along-local/<model>`).
    - `pi` (1.8.0): starts interactive TUI by default without a prompt; `--provider <name>`
      requires `--model <pattern>`. Uses isolated `PI_CODING_AGENT_DIR/models.json`.
    - `dsh` (0.2.2-rc.5): requires `--profile <name>`, rejects `--model` on both `headless`
      and `web`, ships no `tui` profile, and restricts `desktop` to Electron. Passes
      `--profile web` (and `--patch <path>` when provided, placed before extra app flags)
      so `llm-pi-ai` and `agent-default-model` route requests to the configured endpoint.
    """
    rt = canonical_runtime_name(runtime)
    override = (model_override or "").strip()
    model = override or launch.model
    tail = list(extra_args)

    if rt == "claude":
        cmd = [binary]
        if override:
            cmd.extend(["--model", override])
        cmd.extend(tail)
        return cmd
    if rt == "codex":
        if not supports_codex_interactive_hook_trust(binary):
            raise InferenceUnsupported(
                "interactive codex cannot trust Along hooks in an isolated CODEX_HOME; "
                "use along run codex"
            )
        return [binary, "-m", model, *launch.args, "--dangerously-bypass-hook-trust", *tail]
    if rt == "opencode":
        return [binary, "--standalone", *tail]
    if rt == "pi":
        return [binary, "--provider", "along-local", "--model", model, *tail]
    if rt == "dsh":
        cmd = [binary, "--profile", "web"]
        if patch_path:
            cmd.extend(["--patch", patch_path])
        cmd.extend(tail)
        return cmd

    raise InferenceUnsupported(f"runtime '{runtime}' has no interactive inference launch support")


def redact_secrets_in_text(text: str, secrets: Iterable[str] = ()) -> str:
    """Mask regex-detected credentials and explicit `secrets` literals in text."""
    return scrub_literal_secrets(Redactor().sanitize_text(text or ""), secrets)


def generated_key_env_name(endpoint_name: str) -> str:
    """Derive deterministic env var name for composite/defaulted inference api_key expressions."""
    sanitized = re.sub(r"[^A-Z0-9]", "_", (endpoint_name or "").upper())
    return f"ALONG_INFERENCE_KEY_{sanitized}"


def _endpoint_from_raw(
    name: str,
    raw_ep: Mapping[str, Any],
    source_path: Optional[str],
    *,
    raw_api_key_ref: Optional[Any] = None,
) -> Endpoint:
    health_path = str(raw_ep.get("health_path") or DEFAULT_HEALTH_PATH).strip() or DEFAULT_HEALTH_PATH
    if not health_path.startswith("/"):
        health_path = "/" + health_path
    raw_ensure = raw_ep.get("ensure")
    ensure_tuple = tuple(str(a) for a in raw_ensure) if isinstance(raw_ensure, Sequence) and not isinstance(raw_ensure, (str, bytes)) else ()
    raw_timeout = raw_ep.get("ensure_timeout")
    ensure_timeout = float(raw_timeout) if raw_timeout is not None else DEFAULT_ENSURE_TIMEOUT
    candidate_key = raw_api_key_ref if raw_api_key_ref is not None else raw_ep.get("api_key")
    api_key_ref = str(candidate_key).strip() if isinstance(candidate_key, str) and candidate_key.strip() else None
    raw_profile = raw_ep.get("profile")
    profile = str(raw_profile).strip() if isinstance(raw_profile, str) and raw_profile.strip() else None
    raw_hc = raw_ep.get("health_check")
    health_check = True if raw_hc is None else bool(raw_hc)
    return Endpoint(
        name=name,
        base_url=str(raw_ep["base_url"]).strip().rstrip("/"),
        model=str(raw_ep["model"]).strip(),
        context=int(raw_ep["context"]),
        apis=tuple(str(a).strip() for a in raw_ep["apis"]),
        api_key_ref=api_key_ref,
        health_path=health_path,
        ensure=ensure_tuple,
        ensure_timeout=ensure_timeout,
        source_path=source_path,
        profile=profile,
        health_check=health_check,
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
    raw_inf_uninterp = cfg.inference_raw if isinstance(cfg.inference_raw, Mapping) else {}
    raw_eps_uninterp = raw_inf_uninterp.get("endpoints") if isinstance(raw_inf_uninterp.get("endpoints"), Mapping) else {}
    endpoints_out: Dict[str, Endpoint] = {}
    for name, ep in raw_eps.items():
        s_name = str(name)
        orig_ep = raw_eps_uninterp.get(s_name)
        orig_key = orig_ep.get("api_key") if isinstance(orig_ep, Mapping) else None
        endpoints_out[s_name] = _endpoint_from_raw(
            s_name,
            ep,
            cfg.path,
            raw_api_key_ref=orig_key,
        )
    return endpoints_out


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
    if endpoint.api_key_ref:
        try:
            val = envcfg.resolve_env_string(
                endpoint.api_key_ref,
                env_map,
                key_path=f"inference.endpoints.{endpoint.name}.api_key",
                source=endpoint.source_path or "",
            )
            if val:
                vals.append(val)
        except envcfg.EnvInterpolationError:
            pass
    return tuple(vals)


def ensure(
    endpoint: Endpoint,
    *,
    global_dir: Optional[str] = None,
    environ: Optional[Mapping[str, str]] = None,
    poll_interval: float = 2.0,
) -> Endpoint:
    """Ensure `endpoint` is healthy, invoking `endpoint.ensure` argv if needed."""
    if not endpoint.health_check:
        return endpoint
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
    if endpoint.api_key_ref:
        val = envcfg.resolve_env_string(
            endpoint.api_key_ref,
            env_map,
            key_path=f"inference.endpoints.{endpoint.name}.api_key",
            source=endpoint.source_path or "~/.along/config.yaml",
        )
        if val is not None and val != "":
            single_var = envcfg.extract_single_env_var(endpoint.api_key_ref)
            if single_var:
                return val, single_var, True
            return val, generated_key_env_name(endpoint.name), True
    return NON_SECRET_PLACEHOLDER_KEY, DEFAULT_CODEX_KEY_ENV, False


def canonical_runtime_name(runtime: str) -> str:
    """Normalize runtime alias for inference mapping lookups."""
    raw = (runtime or "").strip().lower()
    return RUNTIME_ALIASES.get(raw, raw)


def is_routed(runtime: str) -> bool:
    """Return True when `runtime` must always route through host inference config."""
    return canonical_runtime_name(runtime) in ROUTED_RUNTIMES


def dsh_patch_yaml(endpoint: Endpoint, *, model_override: Optional[str] = None) -> str:
    """Build a non-secret Cordis `--patch` YAML overlay for `dsh` (`llm-pi-ai`)."""
    model_id = (model_override or "").strip() or endpoint.model
    max_tokens = max(1, int(endpoint.context) // 4)
    label = f"along: {endpoint.profile or model_id}"
    lines = [
        "- id: llm-deepseek-account",
        "  disabled: true",
        "- id: llm-pi-ai",
        "  config:",
        "    providers:",
        "      along-local:",
        "        api: openai-completions",
        f"        baseURL: {json.dumps(endpoint.base_url.rstrip('/') + '/v1')}",
        '        apiKeyEnv: "DEEPSEEK_API_KEY"',
        "        models:",
        f"          - id: {json.dumps(model_id)}",
        f"            name: {json.dumps(label)}",
        f"            contextWindow: {int(endpoint.context)}",
        f"            maxTokens: {max_tokens}",
        "            input: [text]",
        "- id: agent-default-model",
        "  config:",
        "    provider: along-local",
        f"    model: {json.dumps(model_id)}",
    ]
    return "\n".join(lines) + "\n"


def override_dsh_patch_model(patch_text: str, model_override: str) -> str:
    """Return `patch_text` with `llm-pi-ai` and `agent-default-model` model ids updated."""
    override = (model_override or "").strip()
    if not override:
        return patch_text
    import io
    from ruamel.yaml import YAML

    yaml = YAML(typ="safe")
    data = yaml.load(patch_text)
    if not isinstance(data, list):
        return patch_text
    for entry in data:
        if not isinstance(entry, dict):
            continue
        eid = entry.get("id")
        cfg = entry.get("config")
        if eid == "llm-pi-ai" and isinstance(cfg, dict):
            prov = ((cfg.get("providers") or {}).get("along-local") or {})
            models = prov.get("models")
            if isinstance(models, list) and models and isinstance(models[0], dict):
                models[0]["id"] = override
                models[0]["name"] = f"along: {override}"
        elif eid == "agent-default-model" and isinstance(cfg, dict):
            cfg["model"] = override
    buf = io.StringIO()
    dumper = YAML()
    dumper.default_flow_style = False
    dumper.dump(data, buf)
    return buf.getvalue()


def runtime_launch(
    runtime: str,
    endpoint: Endpoint,
    env_map: Optional[Mapping[str, str]] = None,
    *,
    global_dir: Optional[str] = None,
) -> Launch:
    """Build `Launch` env, secret_env, refs, args, and model targeting `endpoint` for `runtime`.

    Verified against installed `dsh` (`0.2.2-rc.5`):
    - `dsh --profile headless --help` rejects `--model` (`unknown option '--model'`).
    - Setting `DEEPSEEK_BASE_URL` and `DEEPSEEK_MODEL` does not redirect the default
      `deepseek-official` Messages transport (`DeepSeek Messages transport failed`).
    - Routing `dsh` through an OpenAI-compatible endpoint requires a Cordis `--patch`
      overlay (placed before app flags like `--json`) disabling `llm-deepseek-account`,
      configuring `llm-pi-ai` provider `along-local` (`api: openai-completions`,
      `baseURL: <base_url>/v1`, `apiKeyEnv: DEEPSEEK_API_KEY`), and setting
      `agent-default-model` to `along-local` / `<model>`.
    - `DEEPSEEK_BASE_URL`, `DEEPSEEK_MODEL`, and `DEEPSEEK_API_KEY` remain populated in
      `Launch.env` / `Launch.secret_env` for REQ-2 compatibility.
    - Verified against installed `pi` (`1.8.0`): `models.json` uses `api: "openai-completions"`
      and requires `"apiKey": "$<VAR>"` (bare var names are treated as literal keys).
    """
    rt = canonical_runtime_name(runtime)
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
    home_files: Dict[str, str] = {}
    home_env = ""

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
    elif rt == "dsh":
        env = {
            "DEEPSEEK_BASE_URL": f"{endpoint.base_url}/v1",
            "DEEPSEEK_MODEL": endpoint.model,
        }
        if is_secret:
            secret_env["DEEPSEEK_API_KEY"] = key_val
            secret_refs["DEEPSEEK_API_KEY"] = source_var
        else:
            env["DEEPSEEK_API_KEY"] = key_val
        home_files["along-patch.yml"] = dsh_patch_yaml(endpoint)
    elif rt == "pi":
        if is_secret:
            secret_env[source_var] = key_val
            secret_refs[source_var] = source_var
        else:
            env[source_var] = key_val
        # Pi 1.8.0 treats bare apiKey strings as literals; "$VAR" resolves from process env.
        pi_models = {
            "providers": {
                "along-local": {
                    "baseUrl": f"{endpoint.base_url.rstrip('/')}/v1",
                    "api": "openai-completions",
                    "apiKey": f"${source_var}",
                    "models": [
                        {
                            "id": endpoint.model,
                            "name": f"along: {endpoint.profile or endpoint.model}",
                            "contextWindow": int(endpoint.context),
                            "maxTokens": max(1, int(endpoint.context) // 4),
                            "reasoning": True,
                        }
                    ],
                }
            }
        }
        home_files["models.json"] = json.dumps(pi_models, indent=2, sort_keys=True) + "\n"
        home_env = "PI_CODING_AGENT_DIR"
        args = ("--provider", "along-local")

    return Launch(
        env=env,
        secret_env=secret_env,
        secret_refs=secret_refs,
        args=args,
        model=model,
        runtime=rt,
        endpoint_name=endpoint.name,
        home_files=home_files,
        home_env=home_env,
    )


def prepare_launch(
    runtime: str,
    name: Optional[str] = None,
    *,
    ensure_endpoint: bool = True,
    host: Optional[hostconfig.HostConfig] = None,
    env_map: Optional[Mapping[str, str]] = None,
    global_dir: Optional[str] = None,
    environ: Optional[Mapping[str, str]] = None,
) -> Tuple[Endpoint, Launch]:
    """Resolve endpoint, optionally ensure readiness, and build a runtime `Launch`."""
    cfg = host if host is not None else hostconfig.load_host_config(global_dir=global_dir, environ=environ)
    if name is None:
        raw_inf = cfg.inference if isinstance(cfg.inference, Mapping) else {}
        raw_eps = raw_inf.get("endpoints") if isinstance(raw_inf, Mapping) else None
        raw_default = raw_inf.get("default") if isinstance(raw_inf, Mapping) else None
        if not raw_eps or not isinstance(raw_default, str) or not raw_default.strip():
            raise InferenceNotConfigured(
                f"runtime '{runtime}' is routed through ~/.along/config.yaml; "
                "set inference.default or pass --inference <name>"
            )
    ep = resolve(name, host=cfg)
    if ensure_endpoint:
        ep = ensure(ep, global_dir=global_dir, environ=environ)
    resolved_env = env_map if env_map is not None else service_config.load_service_env(global_dir=global_dir, environ=environ)
    launch = runtime_launch(runtime, ep, env_map=resolved_env)
    return ep, launch


__all__ = [
    "DEFAULT_CODEX_KEY_ENV",
    "DEFAULT_ENSURE_TIMEOUT",
    "DEFAULT_HEALTH_PATH",
    "Endpoint",
    "HOST_AGENT_VARS",
    "HOST_AGENT_VAR_PREFIXES",
    "InferenceError",
    "InferenceNotConfigured",
    "InferenceUnavailable",
    "InferenceUnsupported",
    "Launch",
    "NON_SECRET_PLACEHOLDER_KEY",
    "PARENT_SESSION_VARS",
    "PROVIDER_KEY_VARS",
    "ROUTED_RUNTIMES",
    "ROUTING_SCRUB_VARS",
    "RUNTIME_API_MAP",
    "VALID_APIS",
    "canonical_runtime_name",
    "dsh_patch_yaml",
    "ensure",
    "generated_key_env_name",
    "health",
    "interactive_argv",
    "is_routed",
    "load_endpoints",
    "override_dsh_patch_model",
    "prepare_launch",
    "redact_secrets_in_text",
    "resolve",
    "resolve_endpoint_key",
    "runtime_launch",
    "scrub_host_agent_env",
    "scrub_literal_secrets",
    "supports_codex_interactive_hook_trust",
]
