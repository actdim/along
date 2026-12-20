#!/usr/bin/env python3
"""alongkit.runtime_home - Isolated runtime home directories for headless agent runs."""

from __future__ import annotations

if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along --help   (or: python scripts/along_exec.py --help)"
    )

import contextlib
import json
import os
import shutil
import tempfile
from typing import Final, Iterator, Mapping, Optional

from . import inference, textio
from .hooks import config as hooks_config

#: Contract read by ACP orchestration: upstream codex-acp filters hooks on
#: source == "sessionFlags" and skips user hooks in an isolated CODEX_HOME.
CODEX_ACP_HOOKS_TRUSTED: Final[bool] = False


@contextlib.contextmanager
def temp_runtime_home(prefix: str) -> Iterator[str]:
    """Create a temporary runtime home directory and remove it unconditionally on exit."""
    path = tempfile.mkdtemp(prefix=prefix)
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


def codex_config_toml(endpoint: inference.Endpoint, launch: inference.Launch) -> str:
    """Build isolated CODEX_HOME config.toml referencing an env var name, never a secret value."""
    key_env = (
        next(iter(launch.secret_refs.values()), None)
        or next(iter(launch.env), None)
        or inference.DEFAULT_CODEX_KEY_ENV
    )
    base_url = f"{endpoint.base_url.rstrip('/')}/v1"
    return (
        f"model = {json.dumps(endpoint.model)}\n"
        'model_provider = "along-local"\n'
        f"model_context_window = {int(endpoint.context)}\n\n"
        "[model_providers.along-local]\n"
        'name = "along-local"\n'
        f"base_url = {json.dumps(base_url)}\n"
        'wire_api = "responses"\n'
        f"env_key = {json.dumps(key_env)}\n"
    )


def prepare_codex_home(
    home: str,
    endpoint: inference.Endpoint,
    launch: inference.Launch,
    *,
    repo_root: str,
) -> None:
    """Write config.toml and install Along hooks into an isolated CODEX_HOME (fail closed)."""
    config_path = os.path.join(home, "config.toml")
    textio.write_text(config_path, codex_config_toml(endpoint, launch), newline="\n")
    status, msg = hooks_config.install_codex_hooks(
        repo_root=repo_root,
        is_global=True,
        target_home=home,
    )
    if status == "failed":
        raise RuntimeError(f"cannot install Along hooks into isolated CODEX_HOME: {msg}")


def prepare_pi_home(
    home: str,
    launch: inference.Launch,
    *,
    repo_root: Optional[str] = None,
) -> None:
    """Write Pi `home_files` and install the Along gate extension into an isolated agent dir.

    Verified against installed `pi` (`1.8.0`):
    - `providers.<id>` keys: `baseUrl` (`<base_url>/v1`), `api` (`"openai-completions"`),
      `apiKey`, and `models[]` (`id`, `name`, `contextWindow`, `maxTokens`, `reasoning`).
    - `apiKey`: bare identifiers are treated as literal API keys by `pi 1.8.0`; `"$<VAR>"`
      dynamically resolves the environment variable (verified via `pi auth print-api-key`,
      `pi auth check --json`, and a local mock HTTP server receiving `Authorization: Bearer`).
    - CLI flags: `--provider <name>` (requires `--model`), `--model <pattern>`, `--mode json`,
      `-p`/`--print`, `--no-session`, `--thinking <level>`, `--agent-dir <dir>`, `--offline`.
    - Isolation: `PI_CODING_AGENT_DIR` redirects config, auth, models, and extensions without
      reading or writing `~/.pi/agent/`.

    Raises RuntimeError if `install_pi_hooks()` does not return `installed` or `present`.
    """
    os.makedirs(home, exist_ok=True)
    for name, content in sorted(launch.home_files.items()):
        if not name or os.path.basename(name) != name or name in (".", ".."):
            raise ValueError(f"Invalid runtime home file name: {name!r}")
        dest = os.path.join(home, name)
        textio.write_text(dest, content, newline="\n")
    status, msg = hooks_config.install_pi_hooks(
        repo_root=repo_root,
        is_global=True,
        target_home=home,
    )
    if status not in ("installed", "present"):
        raise RuntimeError(f"Pi gate extension could not be installed into the run home: {msg}")


def prepare_dsh_home(
    home: str,
    launch: inference.Launch,
    endpoint: Optional[inference.Endpoint] = None,
    *,
    model_override: Optional[str] = None,
) -> str:
    """Write DSH non-secret Cordis `--patch` overlay files into `home` and return patch path."""
    os.makedirs(home, exist_ok=True)
    override = (model_override or "").strip()
    written_patch = ""
    for name, content in sorted(launch.home_files.items()):
        if not name or os.path.basename(name) != name or name in (".", ".."):
            raise ValueError(f"Invalid runtime home file name: {name!r}")
        if name == "along-patch.yml" and override:
            if endpoint is not None:
                content = inference.dsh_patch_yaml(endpoint, model_override=override)
            else:
                content = inference.override_dsh_patch_model(content, override)
        dest = os.path.join(home, name)
        textio.write_text(dest, content, newline="\n")
        if name == "along-patch.yml":
            written_patch = dest
    return written_patch or os.path.join(home, "along-patch.yml")


def needs_home(runtime: str) -> bool:
    """Return True when `runtime` requires an isolated temporary runtime directory."""
    return inference.canonical_runtime_name(runtime) in ("codex", "pi", "dsh")


def prepare_for(
    runtime: str,
    home: str,
    launch: inference.Launch,
    endpoint: inference.Endpoint,
    *,
    repo_root: Optional[str],
    model_override: Optional[str] = None,
) -> None:
    """Populate an isolated runtime home/patch directory for `codex`, `pi`, or `dsh`."""
    rt = inference.canonical_runtime_name(runtime)
    if rt == "codex":
        if not repo_root:
            raise ValueError("repo_root is required for preparing isolated CODEX_HOME")
        prepare_codex_home(home, endpoint, launch, repo_root=repo_root)
        return
    if rt == "pi":
        prepare_pi_home(home, launch, repo_root=repo_root)
        return
    if rt == "dsh":
        prepare_dsh_home(home, launch, endpoint, model_override=model_override)
        return
    raise ValueError(f"runtime {runtime!r} does not use an isolated runtime home")


def codex_sandbox_mode(environ: Mapping[str, str], *, transport: str = "oneshot") -> str:
    """Select Codex sandbox/ACP mode without ever returning Auto review (`agent`)."""
    if transport not in ("oneshot", "acp"):
        raise ValueError(f"unsupported Codex transport: {transport!r} (expected 'oneshot' or 'acp')")
    if environ.get("ALONG_CONTAINER") == "1":
        return "danger-full-access" if transport == "oneshot" else "agent-full-access"
    return "workspace-write"


__all__ = [
    "CODEX_ACP_HOOKS_TRUSTED",
    "codex_config_toml",
    "codex_sandbox_mode",
    "needs_home",
    "prepare_codex_home",
    "prepare_dsh_home",
    "prepare_for",
    "prepare_pi_home",
    "temp_runtime_home",
]
