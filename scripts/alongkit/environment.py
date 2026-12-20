#!/usr/bin/env python3
"""
alongkit.environment - Isolated Docker Environment Manager for Along Protocol.

Manages dedicated Docker containers for autonomous agent runs on a VPS or host:
- Provisions host folder structure under /srv/along/envs/<name>/ (or --dir)
- Stores deployment settings in config.yaml (environment: section) and values in .env
- Generates deterministic compose.yaml with config ro-bind, env_file, and state volume
- Enforces egress firewall allowlist and restart: unless-stopped lifecycle
- Dispatches docker compose commands for up, down, status, logs, shell, update
"""

from __future__ import annotations
if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along env --help   (or: python scripts/along_exec.py env --help)"
    )

import io
import os
import re
import shutil
import sys
from typing import Any, Dict, List, Optional, Union

from . import bootstrap, proc, textio, yamlcfg

DEFAULT_IMAGE = "actdim/along-autonomous:latest"
LOCAL_IMAGE = "along-autonomous:local"
DEFAULT_RUNTIMES = ["claude-code", "opencode"]

CONFIG_NAME = "config.yaml"
DOTENV_NAME = ".env"
COMPOSE_YAML_NAME = "compose.yaml"

ENV_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")
HOST_RE = re.compile(r"^[A-Za-z0-9.-]+$")
CIDR_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+(/[0-9]+)?$")
HOSTPORT_RE = re.compile(r"^[A-Za-z0-9.-]+:([0-9]{1,5})$")
CIDRPORT_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+(/[0-9]+)?:([0-9]{1,5})$")
EXTRA_HOST_RE = re.compile(r"^[A-Za-z0-9.-]+:(host-gateway|[0-9]{1,3}(?:\.[0-9]{1,3}){3})$")
RUNTIME_RE = re.compile(r"^[a-z0-9-]+$")
_ENV_REF_NAME_RE = re.compile(r"\$\{([A-Z][A-Z0-9_]*)(?::[-?]|[-?]|})")
DEFAULT_DOTENV_VARS: tuple[str, ...] = ("GITHUB_TOKEN", "TELEGRAM_BOT_TOKEN")


class EnvConfigError(ValueError):
    """Raised when an environment config.yaml file is malformed or invalid."""


def validate_env_name(name: str) -> str:
    """Validate environment name for compose project, directory, and container safety."""
    if not name or not isinstance(name, str):
        raise ValueError("Environment name cannot be empty.")
    if not ENV_NAME_RE.match(name):
        raise ValueError(
            f"Invalid environment name '{name}'. Must match ^[a-z0-9][a-z0-9_-]{{0,62}}$ "
            "(lowercase alphanumeric, hyphens, underscores; max 63 chars)."
        )
    return name


def validate_egress_host(host: str) -> str:
    """Validate host, IPv4 CIDR, host:port, or CIDR:port for firewall allowlist."""
    if not host or not isinstance(host, str):
        raise ValueError("Egress host cannot be empty.")
    h = host.strip()
    if HOST_RE.match(h) or CIDR_RE.match(h):
        return h
    port_match = HOSTPORT_RE.match(h) or CIDRPORT_RE.match(h)
    if port_match:
        port_str = port_match.group(port_match.lastindex)
        port_num = int(port_str)
        if 1 <= port_num <= 65535:
            return h
        raise ValueError(f"Invalid egress port in '{host}' (must be 1..65535)")
    raise ValueError(f"Invalid egress host or CIDR: '{host}'")


def validate_extra_host(entry: str) -> str:
    """Validate compose extra_hosts entry (`name:host-gateway` or `name:IPv4`)."""
    if not entry or not isinstance(entry, str):
        raise ValueError("extra_hosts entry cannot be empty.")
    item = entry.strip()
    match = EXTRA_HOST_RE.match(item)
    if not match:
        raise ValueError(
            f"Invalid extra_hosts entry '{entry}' (expected name:host-gateway or name:IPv4)"
        )
    target = match.group(1)
    if target != "host-gateway":
        octets = [int(part) for part in target.split(".")]
        if any(o < 0 or o > 255 for o in octets):
            raise ValueError(f"Invalid IPv4 address in extra_hosts entry '{entry}'")
    return item


def _dump_yaml(data: Any) -> str:
    """Dump data structure to clean YAML using ruamel.yaml round-trip mode."""
    ruamel = bootstrap.require("ruamel.yaml")
    yaml = ruamel.YAML(typ="rt")
    yaml.default_flow_style = False
    yaml.indent(mapping=2, sequence=4, offset=2)
    stream = io.StringIO()
    yaml.dump(data, stream)
    return stream.getvalue()


def get_default_base_dir() -> str:
    """Return default base directory for along environments."""
    env_override = os.environ.get("ALONG_ENVS_DIR")
    if env_override:
        return os.path.abspath(env_override)
    if os.name == "nt":
        return os.path.join(os.path.expanduser("~"), ".along", "envs")
    if os.path.exists("/srv/along/envs") or (os.path.exists("/srv") and os.access("/srv", os.W_OK)):
        return "/srv/along/envs"
    return os.path.join(os.path.expanduser("~"), ".along", "envs")


def resolve_env_dir(name: str, base_dir: Optional[str] = None) -> str:
    """Resolve absolute directory for an environment by name."""
    validate_env_name(name)
    if base_dir:
        norm = os.path.normpath(os.path.abspath(base_dir))
        if os.path.basename(norm) == name:
            return norm
        return os.path.join(norm, name)
    return os.path.join(get_default_base_dir(), name)


def load_env_config(env_dir: str) -> Dict[str, Any]:
    """Load the `environment:` section from `config.yaml`, strictly validating fields."""
    config_file = os.path.join(env_dir, CONFIG_NAME)
    if not os.path.exists(config_file):
        raise FileNotFoundError(f"Missing {CONFIG_NAME} in {env_dir}")

    ruamel = bootstrap.require("ruamel.yaml")
    try:
        yaml = ruamel.YAML(typ="safe")
        content = textio.read_text(config_file, strict=False)
        root_data = yaml.load(content)
    except ruamel.error.YAMLError as exc:
        raise EnvConfigError(f"Malformed {CONFIG_NAME} in {config_file}: {exc}") from exc
    except (OSError, ValueError) as exc:
        raise EnvConfigError(f"Error reading {CONFIG_NAME} in {config_file}: {exc}") from exc

    if not isinstance(root_data, dict):
        raise EnvConfigError(f"Invalid {CONFIG_NAME} in {config_file}: document must be a mapping")

    raw_section = root_data.get("environment")
    if raw_section is None:
        data: Dict[str, Any] = {}
    elif not isinstance(raw_section, dict):
        raise EnvConfigError(f"Invalid 'environment' section in {config_file}: must be a mapping")
    else:
        data = raw_section

    name = data.get("name") or os.path.basename(os.path.normpath(env_dir))
    try:
        name = validate_env_name(str(name))
    except ValueError as exc:
        raise EnvConfigError(f"Invalid 'name' in {config_file}: {exc}") from exc

    repo_url = data.get("repo")
    if repo_url is None:
        repo_url = ""
    elif not isinstance(repo_url, str):
        raise EnvConfigError(f"Invalid 'repo' in {config_file}: must be a string")

    branch = data.get("branch")
    if branch is None:
        branch = "main"
    elif not isinstance(branch, str):
        raise EnvConfigError(f"Invalid 'branch' in {config_file}: must be a string")

    runtimes = data.get("runtimes")
    if runtimes is None:
        runtimes = list(DEFAULT_RUNTIMES)
    elif not isinstance(runtimes, list) or not all(isinstance(r, str) for r in runtimes):
        raise EnvConfigError(f"Invalid 'runtimes' in {config_file}: must be a list of strings")

    telegram_chat_id = ""
    fb = root_data.get("feedback")
    if isinstance(fb, dict):
        transports = fb.get("transports")
        if isinstance(transports, dict):
            tg = transports.get("telegram")
            if isinstance(tg, dict):
                raw_chat = tg.get("chat_id")
                if raw_chat is not None:
                    if isinstance(raw_chat, bool) or not isinstance(raw_chat, (str, int)):
                        raise EnvConfigError(
                            f"Invalid 'feedback.transports.telegram.chat_id' in {config_file}: must be a string or integer"
                        )
                    telegram_chat_id = str(raw_chat)

    raw_egress = data.get("egress_allowlist")
    if raw_egress is None:
        egress_allowlist = []
    elif not isinstance(raw_egress, list) or not all(isinstance(h, str) for h in raw_egress):
        raise EnvConfigError(f"Invalid 'egress_allowlist' in {config_file}: must be a list of strings")
    else:
        egress_allowlist = []
        for h in raw_egress:
            try:
                egress_allowlist.append(validate_egress_host(h))
            except ValueError as exc:
                raise EnvConfigError(f"Invalid egress host in {config_file}: {exc}") from exc

    raw_extra_hosts = data.get("extra_hosts")
    if raw_extra_hosts is None:
        extra_hosts = []
    elif not isinstance(raw_extra_hosts, list) or not all(isinstance(e, str) for e in raw_extra_hosts):
        raise EnvConfigError(f"Invalid 'extra_hosts' in {config_file}: must be a list of strings")
    else:
        extra_hosts = []
        for entry in raw_extra_hosts:
            try:
                extra_hosts.append(validate_extra_host(entry))
            except ValueError as exc:
                raise EnvConfigError(f"Invalid extra_hosts entry in {config_file}: {exc}") from exc

    image = data.get("image")
    if image is None:
        image = DEFAULT_IMAGE
    elif not isinstance(image, str):
        raise EnvConfigError(f"Invalid 'image' in {config_file}: must be a string")

    gvisor = data.get("gvisor")
    if gvisor is None:
        gvisor = False
    elif not isinstance(gvisor, bool):
        raise EnvConfigError(f"Invalid 'gvisor' in {config_file}: must be a boolean")

    daemon = data.get("daemon")
    if daemon is None:
        daemon = True
    elif not isinstance(daemon, bool):
        raise EnvConfigError(f"Invalid 'daemon' in {config_file}: must be a boolean")

    raw_git_author = data.get("git_author")
    if raw_git_author is None:
        git_author: Dict[str, str] = {}
    else:
        git_author = _validate_git_author(raw_git_author, config_file)

    build_context = data.get("build_context")
    if build_context is None:
        build_context = ""
    elif not isinstance(build_context, str):
        raise EnvConfigError(f"Invalid 'build_context' in {config_file}: must be a string")
    elif build_context and not os.path.isabs(build_context):
        raise EnvConfigError(f"Invalid 'build_context' in {config_file}: must be an absolute path")

    return {
        "name": name,
        "repo": repo_url,
        "branch": branch,
        "runtimes": runtimes,
        "telegram_chat_id": telegram_chat_id,
        "egress_allowlist": egress_allowlist,
        "extra_hosts": extra_hosts,
        "image": image,
        "gvisor": gvisor,
        "daemon": daemon,
        "git_author": git_author,
        "build_context": build_context,
    }


def _validate_git_author(value: Any, config_file: str) -> Dict[str, str]:
    """Validate git_author mapping `{name: <text>, email: <address>}`."""
    msg = (
        f"Invalid 'git_author' in {config_file}: "
        "expected {name: <text>, email: <address>}"
    )
    if not isinstance(value, dict) or set(value.keys()) != {"name", "email"}:
        raise EnvConfigError(msg)
    author_name = value.get("name")
    author_email = value.get("email")
    if (
        not isinstance(author_name, str)
        or not author_name.strip()
        or not isinstance(author_email, str)
        or not author_email.strip()
        or "@" not in author_email
    ):
        raise EnvConfigError(msg)
    return {"name": author_name.strip(), "email": author_email.strip()}


def _check_build_context(path: str) -> None:
    """Ensure build_context points to a directory containing docker/Dockerfile."""
    dockerfile = os.path.join(path, "docker", "Dockerfile")
    if not os.path.isfile(dockerfile):
        raise EnvConfigError(f"build_context '{path}' has no docker/Dockerfile")


def save_env_config(env_dir: str, config: Dict[str, Any]) -> str:
    """Save the `environment:` section in `config.yaml`, preserving existing comments and sections."""
    os.makedirs(env_dir, exist_ok=True)
    config_file = os.path.join(env_dir, CONFIG_NAME)

    name = validate_env_name(config.get("name") or os.path.basename(os.path.normpath(env_dir)))
    repo_url = str(config.get("repo") or "")
    branch = str(config.get("branch") or "main")

    runtimes = config.get("runtimes")
    if runtimes is None:
        runtimes = list(DEFAULT_RUNTIMES)
    elif not isinstance(runtimes, list):
        raise ValueError("runtimes must be a list")

    has_chat_key = "telegram_chat_id" in config
    telegram_chat_id = str(config.get("telegram_chat_id") or "")

    raw_egress = config.get("egress_allowlist")
    if raw_egress is None:
        egress_allowlist = []
    elif not isinstance(raw_egress, list):
        raise ValueError("egress_allowlist must be a list")
    else:
        egress_allowlist = [validate_egress_host(h) for h in raw_egress]

    raw_extra_hosts = config.get("extra_hosts")
    if raw_extra_hosts is None:
        extra_hosts = []
    elif not isinstance(raw_extra_hosts, list):
        raise ValueError("extra_hosts must be a list")
    else:
        extra_hosts = [validate_extra_host(e) for e in raw_extra_hosts]

    image = str(config.get("image") or DEFAULT_IMAGE)
    gvisor = bool(config.get("gvisor", False))

    raw_daemon = config.get("daemon", True)
    if raw_daemon is None:
        daemon = True
    elif isinstance(raw_daemon, bool):
        daemon = raw_daemon
    else:
        raise EnvConfigError(f"Invalid 'daemon' in {config_file}: must be a boolean")

    raw_git_author = config.get("git_author")
    if raw_git_author is None or raw_git_author == {}:
        git_author: Dict[str, str] = {}
    else:
        git_author = _validate_git_author(raw_git_author, config_file)

    raw_build_context = config.get("build_context")
    if raw_build_context is None:
        build_context = ""
    elif not isinstance(raw_build_context, str):
        raise EnvConfigError(f"Invalid 'build_context' in {config_file}: must be a string")
    elif raw_build_context and not os.path.isabs(raw_build_context):
        raise EnvConfigError(f"Invalid 'build_context' in {config_file}: must be an absolute path")
    else:
        build_context = raw_build_context

    ruamel = bootstrap.require("ruamel.yaml")

    def _mutate(doc: Any) -> None:
        if "version" not in doc:
            if hasattr(doc, "insert"):
                doc.insert(0, "version", 1)
            else:
                doc["version"] = 1

        env_sec = doc.get("environment")
        if not isinstance(env_sec, dict):
            env_sec = ruamel.comments.CommentedMap()
            doc["environment"] = env_sec
        if hasattr(env_sec, "fa"):
            env_sec.fa.set_block_style()

        env_sec["name"] = name
        env_sec["repo"] = repo_url
        env_sec["branch"] = branch
        env_sec["runtimes"] = list(runtimes)
        env_sec["egress_allowlist"] = list(egress_allowlist)
        if extra_hosts:
            env_sec["extra_hosts"] = list(extra_hosts)
        elif "extra_hosts" in env_sec:
            del env_sec["extra_hosts"]
        if image != DEFAULT_IMAGE:
            env_sec["image"] = image
        elif "image" in env_sec:
            del env_sec["image"]
        env_sec["gvisor"] = gvisor
        env_sec["daemon"] = daemon
        if git_author:
            ga_map = ruamel.comments.CommentedMap(git_author)
            ga_map.fa.set_block_style()
            env_sec["git_author"] = ga_map
        elif "git_author" in env_sec:
            del env_sec["git_author"]
        if build_context:
            env_sec["build_context"] = build_context
        elif "build_context" in env_sec:
            del env_sec["build_context"]

        if has_chat_key and telegram_chat_id:
            fb = doc.get("feedback")
            if not isinstance(fb, dict):
                fb = ruamel.comments.CommentedMap()
                doc["feedback"] = fb
            if hasattr(fb, "fa"):
                fb.fa.set_block_style()
            transports = fb.get("transports")
            if not isinstance(transports, dict):
                transports = ruamel.comments.CommentedMap()
                fb["transports"] = transports
            if hasattr(transports, "fa"):
                transports.fa.set_block_style()
            tg = transports.get("telegram")
            if not isinstance(tg, dict):
                tg = ruamel.comments.CommentedMap()
                transports["telegram"] = tg
            if hasattr(tg, "fa"):
                tg.fa.set_block_style()
            tg["chat_id"] = telegram_chat_id
        elif has_chat_key:
            fb = doc.get("feedback")
            if isinstance(fb, dict):
                transports = fb.get("transports")
                if isinstance(transports, dict):
                    tg = transports.get("telegram")
                    if isinstance(tg, dict) and "chat_id" in tg:
                        del tg["chat_id"]

    return yamlcfg.edit_yaml_config(
        config_file,
        _mutate,
        error_cls=EnvConfigError,
        label="environment config",
    )


def _extract_dotenv_vars(config_text: str) -> List[str]:
    """Return sorted unique env var names referenced as `${NAME...}` plus standard defaults."""
    cleaned = config_text.replace("$$", "")
    found = set(_ENV_REF_NAME_RE.findall(cleaned))
    found.update(DEFAULT_DOTENV_VARS)
    return sorted(found)


def ensure_dotenv_file(env_dir: str, config_text: str) -> str:
    """Create `.env` from a names-only template (mode 600 on POSIX) if it does not exist."""
    os.makedirs(env_dir, exist_ok=True)
    dotenv_file = os.path.join(env_dir, DOTENV_NAME)
    if not os.path.exists(dotenv_file):
        header = "# Environment variables for config.yaml (mode 600, never commit)\n"
        body = "".join(f"{var_name}=\n" for var_name in _extract_dotenv_vars(config_text))
        textio.write_text(dotenv_file, header + body, newline="\n")
        if os.name != "nt":
            try:
                os.chmod(dotenv_file, 0o600)
            except OSError:
                pass
    return dotenv_file


def _maybe_migrate_env_dir(env_dir: str) -> bool:
    """Run one-time legacy environment migration and regenerate compose.yaml if anything moved."""
    if not yamlcfg.has_legacy_env_files(env_dir):
        return False
    migrated = yamlcfg.migrate_env_dir(env_dir)
    if migrated and os.path.isfile(os.path.join(env_dir, CONFIG_NAME)):
        cfg = load_env_config(env_dir)
        write_compose_file(env_dir, cfg)
    return migrated


def generate_compose_yaml(config: Dict[str, Any]) -> str:
    """Deterministically generate compose.yaml specification from configuration."""
    name = validate_env_name(config.get("name") or "env")
    image = str(config.get("image") or DEFAULT_IMAGE)
    repo_url = str(config.get("repo") or "")
    branch = str(config.get("branch") or "main")
    runtimes = config.get("runtimes") or list(DEFAULT_RUNTIMES)
    telegram_chat_id = str(config.get("telegram_chat_id") or "")
    raw_egress = config.get("egress_allowlist") or []
    egress_allowlist = [validate_egress_host(h) for h in raw_egress]
    raw_extra_hosts = config.get("extra_hosts") or []
    extra_hosts = [validate_extra_host(e) for e in raw_extra_hosts]
    gvisor = bool(config.get("gvisor", False))
    build_context = str(config.get("build_context") or "")
    effective_image = LOCAL_IMAGE if (build_context and image == DEFAULT_IMAGE) else image
    raw_daemon = config.get("daemon", True)
    daemon = True if raw_daemon is None else bool(raw_daemon)
    raw_git_author = config.get("git_author")
    if isinstance(raw_git_author, dict) and raw_git_author.get("name") and raw_git_author.get("email"):
        author_name = str(raw_git_author["name"])
        author_email = str(raw_git_author["email"])
    else:
        author_name = f"Along Runner ({name})"
        author_email = f"along-{name}@localhost"

    runtimes_csv = ",".join(runtimes)
    egress_csv = ",".join(egress_allowlist)

    env_mapping: Dict[str, str] = {
        "ALONG_ENV_NAME": name,
        "ALONG_AUTONOMOUS": "1",
        "ALONG_REPO_URL": repo_url,
        "ALONG_REPO_BRANCH": branch,
        "ALONG_RUNTIMES": runtimes_csv,
    }
    if egress_csv:
        env_mapping["ALONG_EXTRA_EGRESS"] = egress_csv
    if telegram_chat_id:
        env_mapping["TELEGRAM_CHAT_ID"] = telegram_chat_id
    env_mapping["GIT_AUTHOR_NAME"] = author_name
    env_mapping["GIT_AUTHOR_EMAIL"] = author_email
    env_mapping["GIT_COMMITTER_NAME"] = author_name
    env_mapping["GIT_COMMITTER_EMAIL"] = author_email

    runner_service: Dict[str, Any] = {
        "image": effective_image,
    }
    if build_context:
        runner_service["build"] = {
            "context": build_context,
            "dockerfile": "docker/Dockerfile",
        }
    runner_service.update({
        "container_name": f"along-{name}",
        "init": True,
        "restart": "unless-stopped",
        "security_opt": ["no-new-privileges:true"],
        "sysctls": {
            "net.ipv6.conf.all.disable_ipv6": 1,
        },
        "cap_add": ["NET_ADMIN"],
    })
    if daemon and repo_url:
        runner_service["command"] = ["along", "daemon", "start", "--foreground"]
        runner_service["working_dir"] = "/workspace"
    else:
        runner_service["command"] = ["sleep", "infinity"]
    if gvisor:
        runner_service["runtime"] = "runsc"
    if extra_hosts:
        runner_service["extra_hosts"] = extra_hosts

    runner_service["env_file"] = [DOTENV_NAME]
    runner_service["environment"] = env_mapping
    runner_service["volumes"] = [
        f"./{CONFIG_NAME}:/home/along/.along/{CONFIG_NAME}:ro",
        "state:/home/along/.along",
        "repo:/workspace",
        "cache:/home/along/.cache",
    ]

    compose_dict: Dict[str, Any] = {
        "services": {
            "runner": runner_service,
        },
        "volumes": {
            "state": None,
            "repo": None,
            "cache": None,
        },
    }

    yaml_str = _dump_yaml(compose_dict)
    header = "# Generated by Along (along env) - do not edit by hand\n"
    return header + yaml_str


def write_compose_file(env_dir: str, config: Dict[str, Any]) -> str:
    """Write compose.yaml in target environment directory."""
    os.makedirs(env_dir, exist_ok=True)
    compose_file = os.path.join(env_dir, COMPOSE_YAML_NAME)
    content = generate_compose_yaml(config)
    textio.write_text(compose_file, content)
    return compose_file


def get_docker_cmd() -> Optional[str]:
    """Find docker executable if present in PATH."""
    return shutil.which("docker")


def get_docker_compose_cmd() -> Optional[List[str]]:
    """Determine available docker compose invocation command."""
    docker_bin = shutil.which("docker")
    if docker_bin:
        res = proc.run_capture([docker_bin, "compose", "version"])
        if res.returncode == 0:
            return [docker_bin, "compose"]

    compose_bin = shutil.which("docker-compose")
    if compose_bin:
        return [compose_bin]

    return None


def get_container_status(container_name: str) -> str:
    """Inspect running container status using docker CLI."""
    docker_bin = shutil.which("docker")
    if not docker_bin:
        return "configured (docker not found)"

    res = proc.run_capture(
        [docker_bin, "ps", "-a", "--filter", f"name=^/{container_name}$", "--format", "{{.State}}"]
    )
    if res.returncode != 0:
        return "unknown"
    out = res.stdout.strip().lower()
    if not out:
        return "not_created"
    if out in ("exited", "dead"):
        return "stopped"
    return out


def env_up(
    name: str,
    repo_url: Optional[str] = None,
    branch: Optional[str] = None,
    base_dir: Optional[str] = None,
    run_compose: bool = True,
    build_context: Optional[str] = None,
) -> Dict[str, Any]:
    """Create and start isolated environment."""
    validate_env_name(name)
    env_dir = resolve_env_dir(name, base_dir)
    os.makedirs(env_dir, exist_ok=True)

    _maybe_migrate_env_dir(env_dir)

    config_path = os.path.join(env_dir, CONFIG_NAME)
    if os.path.exists(config_path):
        config = load_env_config(env_dir)
        if repo_url:
            config["repo"] = repo_url
        if branch:
            config["branch"] = branch
    else:
        config = {
            "name": name,
            "repo": repo_url or "",
            "branch": branch or "main",
            "runtimes": list(DEFAULT_RUNTIMES),
            "telegram_chat_id": "",
            "egress_allowlist": [],
            "image": DEFAULT_IMAGE,
            "gvisor": False,
            "daemon": True,
            "build_context": "",
        }

    if build_context is not None:
        config["build_context"] = os.path.abspath(build_context) if build_context else ""
    if config.get("build_context"):
        _check_build_context(config["build_context"])

    saved_config_path = save_env_config(env_dir, config)
    config_text = textio.read_text(saved_config_path, strict=False)
    ensure_dotenv_file(env_dir, config_text)
    write_compose_file(env_dir, config)

    compose_cmd = get_docker_compose_cmd()
    compose_file = os.path.join(env_dir, COMPOSE_YAML_NAME)
    container_name = f"along-{name}"

    started = False
    error_msg = None

    if run_compose:
        if compose_cmd:
            cmd = compose_cmd + ["-f", compose_file, "up", "-d"]
            res = proc.run_capture(cmd, cwd=env_dir)
            if res.returncode == 0:
                started = True
            else:
                error_msg = res.stderr.strip() or f"docker compose up failed with code {res.returncode}"
        else:
            error_msg = "Docker or docker compose not found in PATH."

    container_status = get_container_status(container_name) if started else ("error" if error_msg else "configured")

    return {
        "name": name,
        "path": env_dir,
        "container_name": container_name,
        "started": started,
        "status": container_status,
        "error": error_msg,
    }


def env_down(
    name: str,
    base_dir: Optional[str] = None,
    run_compose: bool = True,
) -> Dict[str, Any]:
    """Stop isolated environment container while preserving persistent files and volumes."""
    validate_env_name(name)
    env_dir = resolve_env_dir(name, base_dir)
    if not os.path.exists(env_dir):
        raise FileNotFoundError(f"Environment directory not found: {env_dir}")

    _maybe_migrate_env_dir(env_dir)

    container_name = f"along-{name}"
    compose_file = os.path.join(env_dir, COMPOSE_YAML_NAME)
    compose_cmd = get_docker_compose_cmd()
    stopped = False
    error_msg = None

    if run_compose:
        if compose_cmd and os.path.exists(compose_file):
            cmd = compose_cmd + ["-f", compose_file, "down"]
            res = proc.run_capture(cmd, cwd=env_dir)
            if res.returncode == 0:
                stopped = True
            else:
                error_msg = res.stderr.strip() or f"docker compose down failed with exit code {res.returncode}"
        else:
            docker_bin = shutil.which("docker")
            if docker_bin:
                res = proc.run_capture([docker_bin, "stop", container_name])
                if res.returncode == 0:
                    stopped = True
                else:
                    error_msg = res.stderr.strip() or f"docker stop failed with exit code {res.returncode}"
            else:
                error_msg = "Docker or docker compose not found in PATH."

    return {
        "name": name,
        "path": env_dir,
        "container_name": container_name,
        "stopped": stopped,
        "status": "stopped" if stopped else "unknown",
        "error": error_msg,
    }


def env_status(
    name: Optional[str] = None,
    base_dir: Optional[str] = None,
) -> Union[Dict[str, Any], List[Dict[str, Any]]]:
    """Return status dictionary for a specific environment or list all environments."""
    if name:
        validate_env_name(name)
        env_dir = resolve_env_dir(name, base_dir)
        container_name = f"along-{name}"
        if not os.path.exists(env_dir):
            return {
                "name": name,
                "path": env_dir,
                "status": "missing_directory",
                "container_name": container_name,
                "repo": "",
                "branch": "",
                "runtimes": [],
                "gvisor": False,
                "has_dotenv": False,
                "has_compose": False,
            }

        try:
            _maybe_migrate_env_dir(env_dir)
        except (OSError, ValueError) as exc:
            sys.stderr.write(f"[Warning] Failed to migrate legacy environment '{env_dir}': {exc}\n")

        has_dotenv = os.path.exists(os.path.join(env_dir, DOTENV_NAME))
        has_compose = os.path.exists(os.path.join(env_dir, COMPOSE_YAML_NAME))

        try:
            config = load_env_config(env_dir)
        except (OSError, ValueError, FileNotFoundError):
            config = {"repo": "", "branch": "", "runtimes": [], "gvisor": False}

        status = get_container_status(container_name)

        return {
            "name": name,
            "path": env_dir,
            "status": status,
            "container_name": container_name,
            "repo": config.get("repo", ""),
            "branch": config.get("branch", ""),
            "runtimes": config.get("runtimes", []),
            "gvisor": config.get("gvisor", False),
            "has_dotenv": has_dotenv,
            "has_compose": has_compose,
        }

    # Scan base directory for all environments
    root = os.path.abspath(base_dir) if base_dir else get_default_base_dir()
    results: List[Dict[str, Any]] = []

    if not os.path.isdir(root):
        return results

    for entry in sorted(os.listdir(root)):
        sub = os.path.join(root, entry)
        if os.path.isdir(sub) and (
            os.path.exists(os.path.join(sub, CONFIG_NAME))
            or yamlcfg.has_legacy_env_files(sub)
        ):
            try:
                env_res = env_status(name=entry, base_dir=root)
                if isinstance(env_res, dict):
                    results.append(env_res)
            except ValueError:
                continue

    return results


def env_logs(
    name: str,
    follow: bool = False,
    tail: Optional[int] = None,
    base_dir: Optional[str] = None,
) -> int:
    """Stream container logs using docker compose logs."""
    validate_env_name(name)
    env_dir = resolve_env_dir(name, base_dir)
    compose_file = os.path.join(env_dir, COMPOSE_YAML_NAME)
    compose_cmd = get_docker_compose_cmd()

    if not compose_cmd or not os.path.exists(compose_file):
        docker_bin = shutil.which("docker")
        if docker_bin:
            cmd = [docker_bin, "logs"]
            if follow:
                cmd.append("-f")
            if tail is not None:
                cmd.extend(["--tail", str(tail)])
            cmd.append(f"along-{name}")
            return proc.run_passthrough(cmd, cwd=env_dir)
        sys.stderr.write("[Error] Docker or docker compose not found in PATH.\n")
        return 1

    cmd = compose_cmd + ["-f", compose_file, "logs"]
    if follow:
        cmd.append("-f")
    if tail is not None:
        cmd.extend(["--tail", str(tail)])

    return proc.run_passthrough(cmd, cwd=env_dir)


def env_shell(
    name: str,
    base_dir: Optional[str] = None,
) -> int:
    """Open interactive shell inside running container."""
    validate_env_name(name)
    env_dir = resolve_env_dir(name, base_dir)
    compose_file = os.path.join(env_dir, COMPOSE_YAML_NAME)
    compose_cmd = get_docker_compose_cmd()

    if not compose_cmd or not os.path.exists(compose_file):
        docker_bin = shutil.which("docker")
        if docker_bin:
            cmd = [docker_bin, "exec", "-it", "-u", "along", f"along-{name}", "/bin/bash"]
            return proc.run_passthrough(cmd, cwd=env_dir)
        sys.stderr.write("[Error] Docker or docker compose not found in PATH.\n")
        return 1

    cmd = compose_cmd + ["-f", compose_file, "exec", "-u", "along", "runner", "/bin/bash"]
    return proc.run_passthrough(cmd, cwd=env_dir)


def env_update(
    name: str,
    base_dir: Optional[str] = None,
    run_compose: bool = True,
) -> Dict[str, Any]:
    """Pull latest container image and refresh running environment."""
    validate_env_name(name)
    env_dir = resolve_env_dir(name, base_dir)
    if not os.path.exists(env_dir):
        raise FileNotFoundError(f"Environment directory not found: {env_dir}")

    compose_file = os.path.join(env_dir, COMPOSE_YAML_NAME)
    had_legacy_volumes = False
    if os.path.isfile(compose_file):
        prev_compose = textio.read_text(compose_file, strict=False)
        had_legacy_volumes = "claude_auth" in prev_compose or "opencode_auth" in prev_compose

    migrated = _maybe_migrate_env_dir(env_dir)

    config = load_env_config(env_dir)
    build_context = config.get("build_context") or ""
    if build_context:
        _check_build_context(build_context)
    write_compose_file(env_dir, config)

    if migrated or had_legacy_volumes:
        sys.stderr.write(
            "[Notice] Runtime login volumes (claude_auth, opencode_auth) are no longer mounted; "
            "harnesses use host-configured inference from config.yaml/.env. "
            "Existing named volumes were left in place for manual cleanup.\n"
        )

    compose_cmd = get_docker_compose_cmd()
    updated = False
    error_msg = None

    if run_compose:
        if compose_cmd and os.path.exists(compose_file):
            prep_action = "build" if build_context else "pull"
            prep_cmd = compose_cmd + ["-f", compose_file, prep_action]
            up_cmd = compose_cmd + ["-f", compose_file, "up", "-d"]
            res_prep = proc.run_capture(prep_cmd, cwd=env_dir)
            if res_prep.returncode != 0:
                error_msg = (
                    res_prep.stderr.strip()
                    or f"docker compose {prep_action} failed with exit code {res_prep.returncode}"
                )
            else:
                res = proc.run_capture(up_cmd, cwd=env_dir)
                if res.returncode == 0:
                    updated = True
                else:
                    error_msg = res.stderr.strip() or f"docker compose up failed with exit code {res.returncode}"
        else:
            error_msg = "Docker or docker compose not found in PATH."

    return {
        "name": name,
        "path": env_dir,
        "updated": updated,
        "status": "running" if updated else "unknown",
        "error": error_msg,
    }
