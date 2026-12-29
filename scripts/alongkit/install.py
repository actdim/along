#!/usr/bin/env python3
"""
alongkit.install - the installed layout, the install manifest, and MCP registration.

`install.ps1` and `install.sh` are the bootstrap: they copy files and must keep working
on a machine that has no Python. Everything that needs to be *decided* rather than
copied lives here, once, so the two installers cannot drift apart and so the decisions
are testable. See `[bug--installer-parity-and-destructive-rules-overwrite]`.

Three decisions, and why each is here:

1. **The layout.** `planned_files()` derives every path an install writes from the
   source tree plus the provider homes. The installers copy; this module knows what
   the copy should have produced, which is what makes a parity test possible at all.
   The previous test compared skill folder NAMES, so `install.sh` shipped for months
   without installing `rules/` and nothing noticed.

2. **The manifest.** An install used to delete the destination directory before
   copying, which is how `~/.claude/rules/` - a directory the user also writes into -
   lost its contents on every run, including the runs the release engine triggered
   unasked. Recording what Along wrote makes the destructive step unnecessary: a file
   Along installed and no longer ships can be removed by name, and a file Along never
   wrote is never touched. It also gives `--uninstall` something exact to remove.

3. **MCP registration.** The installers wrote `code-review-graph` into five paths and
   printed success for all five; four of them are not read by any provider. A target
   is written only when its configuration contract is verified, an unverified one is
   reported with the path and the snippet, and a configuration file that does not
   parse is never overwritten - it is reported and left alone.
"""


from __future__ import annotations
if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along-init   (or: install.ps1 / install.sh)"
    )


import hashlib
import json
import os
import re
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from . import entities, repo, textio

#: Written next to the engines, in the Along user home rather than a provider home:
#: one install may touch four providers and there is exactly one manifest for it.
MANIFEST_NAME = "install-manifest.json"

#: Bumped when the manifest layout changes in a way a previous reader cannot handle.
#: A manifest from a future schema is ignored rather than misread.
MANIFEST_SCHEMA = 1

MCP_SERVER_NAME = "code-review-graph"
MCP_SERVER_VERSION = "2.3.8"
MCP_SERVER_PACKAGE = f"{MCP_SERVER_NAME}=={MCP_SERVER_VERSION}"

#: The stdio server entry, in the shape `mcpServers` uses. `uvx` resolves and caches
#: the package on first use, so no separate install step is needed.
MCP_SERVER_ENTRY = {"command": "uvx", "args": [MCP_SERVER_PACKAGE]}

WEBDEV_MCP_SERVER_NAME = "along-webdev"
WEBDEV_MCP_SERVER_ENTRY = {"command": "along", "args": ["webdev", "mcp"]}

PROVIDERS: Tuple[str, ...] = ("claude", "codex", "opencode", "antigravity", "dsh", "cursor", "pi")

#: Only `along-*` folders are skills; anything else under `skills/` is not installed.
SKILL_PREFIX = "along-"

#: Providers that take the skill folders verbatim. OpenCode takes flat commands
#: generated from the same `SKILL.md` bodies and is handled separately.
FOLDER_PROVIDERS: Tuple[str, ...] = ("claude", "codex", "antigravity", "dsh", "cursor", "pi")

#: Never copied into an install: compiled caches are interpreter-specific.
EXCLUDED_DIRS = frozenset({"__pycache__"})


@dataclass(frozen=True)
class Homes:
    """Where an install writes, with every root overridable.

    Overridable because a test must be able to run a real installer without touching
    the developer's own `~/.claude`, and because `$HOME` is not the only place a
    provider may be configured.
    """

    user: str
    along: str
    engine: str
    claude: str
    codex: str
    opencode: str
    antigravity: str
    dsh: str
    cursor: str
    pi: str

    @classmethod
    def defaults(cls, user_home: Optional[str] = None, **overrides) -> "Homes":
        home = os.path.abspath(user_home or os.path.expanduser("~"))
        along_val = (
            os.path.abspath(overrides["along"])
            if overrides.get("along")
            else (os.environ.get("ALONG_HOME") or os.path.join(home, ".along"))
        )
        engine_env = (os.environ.get("ALONG_ENGINE_DIR") or "").strip()
        values = {
            "user": home,
            "along": along_val,
            "engine": os.path.abspath(engine_env) if engine_env else along_val,
            "claude": os.path.join(home, ".claude"),
            "codex": os.path.join(home, ".codex"),
            "opencode": os.path.join(home, ".config", "opencode"),
            "antigravity": os.path.join(home, ".gemini", "config"),
            "dsh": os.environ.get("DSH_HOME") or os.path.join(home, ".dsh"),
            "cursor": os.path.join(home, ".cursor"),
            "pi": os.environ.get("PI_CODING_AGENT_DIR") or os.path.join(home, ".pi", "agent"),
        }
        for key, value in overrides.items():
            if value:
                values[key] = os.path.abspath(value)
        return cls(**values)

    def provider_home(self, provider: str) -> str:
        return getattr(self, provider)

    @property
    def bin(self) -> str:
        return os.path.join(self.engine, "bin")


# ---------------------------------------------------------------------------
# MCP registration
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class McpTarget:
    """One provider's MCP configuration file and how much we actually know about it."""

    provider: str
    path: str
    #: `mcp_servers_json` - a JSON object with an `mcpServers` map (Claude Code, Cursor).
    #: `codex_toml` - a `[mcp_servers.<name>]` table in `~/.codex/config.toml`.
    #: `opencode_json` - an `mcp` map of typed entries in `opencode.json`.
    layout: str
    #: True only where the contract has been confirmed against the running provider.
    #: An unverified target is reported, not written, unless the caller opts in.
    verified: bool
    contract: str


def mcp_target(provider: str, homes: Homes) -> McpTarget:
    """The configuration file `provider` actually reads, as far as it is known.

    The paths this replaces were `~/.claude/mcp_config.json`,
    `~/.codex/mcp_config.json`, `~/.config/opencode/mcp_config.json` and
    `~/.gemini/config/mcp_config.json`. No provider reads a file by that name; the
    installer created four inert files and reported four successes.
    """
    if provider == "claude":
        return McpTarget(
            provider="claude",
            path=os.path.join(homes.user, ".claude.json"),
            layout="mcp_servers_json",
            verified=True,
            contract="Claude Code reads user-scope MCP servers from the `mcpServers` "
                     "map in ~/.claude.json.")
    if provider == "cursor":
        return McpTarget(
            provider="cursor",
            path=os.path.join(homes.cursor, "mcp.json"),
            layout="mcp_servers_json",
            verified=True,
            contract="Cursor reads user-scope MCP servers from the `mcpServers` "
                     "map in ~/.cursor/mcp.json.")
    if provider == "codex":
        return McpTarget(
            provider="codex",
            path=os.path.join(homes.codex, "config.toml"),
            layout="codex_toml",
            verified=False,
            contract="Codex is configured by ~/.codex/config.toml, where an MCP server "
                     "is a [mcp_servers.<name>] table. Not confirmed against a running "
                     "Codex, so it is reported rather than written.")
    if provider == "opencode":
        return McpTarget(
            provider="opencode",
            path=os.path.join(homes.opencode, "opencode.json"),
            layout="opencode_json",
            verified=False,
            contract="OpenCode is configured by opencode.json, where MCP servers are "
                     "typed entries under `mcp`. Not confirmed, so it is reported "
                     "rather than written.")
    if provider == "antigravity":
        return McpTarget(
            provider="antigravity",
            path=os.path.join(os.path.dirname(homes.antigravity), "settings.json"),
            layout="mcp_servers_json",
            verified=False,
            contract="The Gemini-family settings file carries an `mcpServers` map. "
                     "Which file Antigravity reads is not confirmed, so it is reported "
                     "rather than written.")
    if provider == "dsh":
        return McpTarget(
            provider="dsh",
            path=os.path.join(homes.dsh, "profiles", "desktop", "cordis.patch.yml"),
            layout="cordis_yaml",
            verified=False,
            contract="DeepSeek Harness reads plugins from cordis.patch.yml in the profile directory.")
    if provider == "pi":
        return McpTarget(
            provider="pi",
            path=os.path.join(homes.pi, "settings.json"),
            layout="pi_skills",
            verified=False,
            contract="Pi uses skills, CLI tools, and TypeScript extensions rather than "
                     "a built-in MCP server config; reported rather than written.")
    raise ValueError(f"unknown provider: {provider}")


def mcp_snippet(target: McpTarget, server_name: Optional[str] = None, server_entry: Optional[dict] = None) -> str:
    """What a user would add by hand, in the layout that target expects."""
    s_name = server_name or MCP_SERVER_NAME
    s_entry = server_entry or MCP_SERVER_ENTRY
    if target.layout == "codex_toml":
        args_toml = ", ".join(f'"{arg}"' for arg in s_entry["args"])
        return (f"[mcp_servers.{s_name}]\n"
                f"command = \"{s_entry['command']}\"\n"
                f"args = [{args_toml}]\n")
    if target.layout == "opencode_json":
        return json.dumps({"mcp": {s_name: {
            "type": "local",
            "command": [s_entry["command"]] + list(s_entry["args"]),
            "enabled": True,
        }}}, indent=2)
    return json.dumps({"mcpServers": {s_name: s_entry}}, indent=2)


def _load_json_config(path: str) -> Tuple[Optional[dict], Optional[str]]:
    """Existing JSON at `path`, or a reason it must not be rewritten.

    An unparseable configuration file is a reason to stop, never a reason to start
    from `{}`: the previous installer did exactly that and would have replaced a
    user's whole `~/.claude.json` with a two-key document on any read hiccup.
    """
    if not os.path.isfile(path) or os.path.getsize(path) == 0:
        return {}, None
    try:
        raw = textio.read_text(path, strict=True)
    except (OSError, UnicodeDecodeError) as exc:
        return None, f"cannot read it ({exc.__class__.__name__})"
    try:
        data = json.loads(raw)
    except ValueError as exc:
        return None, f"it is not valid JSON ({exc})"
    if not isinstance(data, dict):
        return None, "its top level is not a JSON object"
    return data, None


def register_mcp(target: McpTarget, *, include_unverified: bool = False,
                 dry_run: bool = False,
                 server_name: Optional[str] = None,
                 server_entry: Optional[dict] = None) -> Tuple[str, str]:
    """Register MCP server in `target`.

    Returns `(status, message)` where status is one of `registered`, `present`,
    `skipped` or `failed`. Nothing here raises: a provider that cannot be configured
    must not abort an install, but it must also never be reported as configured.
    """
    s_name = server_name or MCP_SERVER_NAME
    s_entry = server_entry or MCP_SERVER_ENTRY
    if not target.verified and not include_unverified:
        return "skipped", (
            f"{target.provider}: not written. {target.contract}\n"
            f"      path: {target.path}\n"
            f"      add it by hand, or re-run with the unverified targets enabled.")

    if target.layout not in ("mcp_servers_json", "opencode_json", "codex_toml"):
        return "skipped", (
            f"{target.provider}: not written. {target.contract}\n"
            f"      path: {target.path}")

    data, refusal = (None, None)
    if target.layout in ("mcp_servers_json", "opencode_json"):
        data, refusal = _load_json_config(target.path)
        if refusal:
            return "failed", f"{target.provider}: left {target.path} alone - {refusal}."

    if target.layout == "codex_toml":
        return _register_codex_toml(target, dry_run=dry_run, server_name=s_name, server_entry=s_entry)

    assert data is not None
    if target.layout == "opencode_json":
        section = data.setdefault("mcp", {})
        entry = {"type": "local",
                 "command": [s_entry["command"]] + list(s_entry["args"]),
                 "enabled": True}
    else:
        section = data.setdefault("mcpServers", {})
        entry = dict(s_entry)
    if not isinstance(section, dict):
        return "failed", (f"{target.provider}: left {target.path} alone - its MCP "
                          f"section is not an object.")
    if s_name in section:
        return "present", f"{target.provider}: already configured in {target.path}."
    section[s_name] = entry
    if dry_run:
        return "registered", f"{target.provider}: would register in {target.path}."
    try:
        textio.write_text(target.path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    except OSError as exc:
        return "failed", f"{target.provider}: could not write {target.path} ({exc})."
    return "registered", f"{target.provider}: registered in {target.path}."


def _register_codex_toml(target: McpTarget, *, dry_run: bool = False,
                         server_name: Optional[str] = None,
                         server_entry: Optional[dict] = None) -> Tuple[str, str]:
    """Append a `[mcp_servers.<name>]` table, or report that one is already there.

    Appending a table header at the end of a TOML document is always valid: a header
    closes whatever table preceded it. Nothing existing is parsed or rewritten.
    """
    s_name = server_name or MCP_SERVER_NAME
    existing = ""
    if os.path.isfile(target.path):
        try:
            existing = textio.read_text(target.path, strict=True)
        except (OSError, UnicodeDecodeError) as exc:
            return "failed", (f"{target.provider}: left {target.path} alone - cannot "
                              f"read it ({exc.__class__.__name__}).")
    pattern = re.compile(r"^\s*\[mcp_servers\.[\"']?" + re.escape(s_name)
                         + r"[\"']?\]", re.MULTILINE)
    if pattern.search(existing):
        return "present", f"{target.provider}: already configured in {target.path}."
    if dry_run:
        return "registered", f"{target.provider}: would register in {target.path}."
    newline = textio.detect_newline(existing) if existing else os.linesep
    block = mcp_snippet(target, server_name=s_name, server_entry=server_entry)
    prefix = "" if (not existing or existing.endswith("\n")) else "\n"
    body = existing + prefix + "\n" + block
    try:
        textio.write_text(target.path, body, newline=newline)
    except OSError as exc:
        return "failed", f"{target.provider}: could not write {target.path} ({exc})."
    return "registered", f"{target.provider}: registered in {target.path}."


def unregister_mcp(target: McpTarget, *, dry_run: bool = False,
                   server_name: Optional[str] = None) -> Tuple[str, str]:
    """Remove named MCP server from `target` configuration file.

    Returns `(status, message)` where status is one of `cleaned`, `absent`,
    or `failed`.
    """
    s_name = server_name or MCP_SERVER_NAME
    if not os.path.exists(target.path):
        return "absent", f"{target.provider}: {target.path} does not exist."

    if target.layout in ("mcp_servers_json", "opencode_json"):
        data, refusal = _load_json_config(target.path)
        if refusal:
            return "failed", f"{target.provider}: left {target.path} alone - {refusal}."
        assert data is not None
        section = data.get("mcp", {}) if target.layout == "opencode_json" else data.get("mcpServers", {})
        if not isinstance(section, dict) or s_name not in section:
            return "absent", f"{target.provider}: {s_name} not configured in {target.path}."
        if dry_run:
            return "cleaned", f"{target.provider}: would remove {s_name} from {target.path}."
        del section[s_name]
        try:
            textio.write_text(target.path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        except OSError as exc:
            return "failed", f"{target.provider}: could not write {target.path} ({exc})."
        return "cleaned", f"{target.provider}: removed {s_name} from {target.path}."

    if target.layout == "codex_toml":
        try:
            existing = textio.read_text(target.path, strict=True)
        except (OSError, UnicodeDecodeError) as exc:
            return "failed", (f"{target.provider}: left {target.path} alone - cannot "
                              f"read it ({exc.__class__.__name__}).")
        pattern = re.compile(
            r"\n?\s*\[mcp_servers\.[\"']?" + re.escape(s_name) + r"[\"']?\](?:\n[^\[]*)*",
            re.MULTILINE
        )
        if not pattern.search(existing):
            return "absent", f"{target.provider}: {s_name} not configured in {target.path}."
        if dry_run:
            return "cleaned", f"{target.provider}: would remove {s_name} from {target.path}."
        cleaned_body = pattern.sub("", existing).strip() + "\n"
        newline = textio.detect_newline(existing) if existing else os.linesep
        try:
            textio.write_text(target.path, cleaned_body, newline=newline)
        except OSError as exc:
            return "failed", f"{target.provider}: could not write {target.path} ({exc})."
        return "cleaned", f"{target.provider}: removed {s_name} from {target.path}."

    return "absent", f"{target.provider}: unsupported configuration layout."


def configure_mcp(providers: Sequence[str], homes: Homes, *,
                  include_unverified: bool = False,
                  dry_run: bool = False,
                  clean: bool = False,
                  server_name: Optional[str] = None,
                  server_entry: Optional[dict] = None) -> List[dict]:
    """Register or unregister the MCP server for each provider."""
    report = []
    for provider in providers:
        target = mcp_target(provider, homes)
        if clean:
            status, message = unregister_mcp(target, dry_run=dry_run, server_name=server_name)
        else:
            status, message = register_mcp(target, include_unverified=include_unverified,
                                           dry_run=dry_run, server_name=server_name,
                                           server_entry=server_entry)
        report.append({"provider": provider, "path": target.path,
                       "verified": target.verified, "status": status,
                       "message": message})
    return report


# ---------------------------------------------------------------------------
# The installed layout
# ---------------------------------------------------------------------------

def walk_tree(root: str, suffixes: Iterable[str] = ()) -> List[str]:
    """Every file under `root`, sorted, skipping compiled caches.

    Deliberately not `repo.iter_files`: that walker skips `bin/` and every dot
    directory, which is precisely where an install writes.
    """
    wanted = tuple(suffixes)
    found: List[str] = []
    for current, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in EXCLUDED_DIRS)
        for name in sorted(files):
            if wanted and not name.endswith(wanted):
                continue
            found.append(os.path.join(current, name))
    return found


def source_skills(source_root: str) -> List[str]:
    """The skill folder names an install would deploy."""
    skills_dir = os.path.join(source_root, "skills")
    if not os.path.isdir(skills_dir):
        return []
    return sorted(name for name in os.listdir(skills_dir)
                  if name.startswith(SKILL_PREFIX)
                  and os.path.isdir(os.path.join(skills_dir, name)))


def _copy_pairs(source_dir: str, dest_dir: str,
                suffixes: Iterable[str] = ()) -> Dict[str, str]:
    """`{destination: source}` for a recursive copy of `source_dir` into `dest_dir`."""
    if not os.path.isdir(source_dir):
        return {}
    pairs = {}
    for path in walk_tree(source_dir, suffixes):
        rel = repo.safe_relpath(path, source_dir)
        pairs[os.path.join(dest_dir, rel)] = path
    return pairs


def engine_files(source_root: str) -> Dict[str, str]:
    """`{relative destination: source}` for the engines plus the shared package.

    The package travels with the engines because they import `alongkit` from their own
    directory; a `*.py`-only copy produces an install where every engine dies on
    ModuleNotFoundError.
    """
    scripts_dir = os.path.join(source_root, "scripts")
    if not os.path.isdir(scripts_dir):
        return {}
    pairs = {}
    for name in sorted(os.listdir(scripts_dir)):
        path = os.path.join(scripts_dir, name)
        if os.path.isfile(path) and (name.endswith(".py") or name in ("along.cmd", "along.ps1", "along")):
            pairs[name] = path
    package = os.path.join(scripts_dir, "alongkit")
    for path in walk_tree(package, (".py", ".yaml", ".json", ".js", ".ts")):
        pairs[os.path.join("alongkit", repo.safe_relpath(path, package))] = path
    dashboard_dir = os.path.join(source_root, "dashboard")
    if os.path.isdir(dashboard_dir):
        for path in walk_tree(dashboard_dir, (".py", ".json", ".html", ".css", ".js", ".svg", ".png", ".ico")):
            pairs[os.path.join("dashboard", repo.safe_relpath(path, dashboard_dir))] = path
    return pairs


def engine_script(name: str) -> str:
    """Absolute path of the engine `name` (e.g. `along_exec.py`) for THIS alongkit copy.

    Source checkout and `~/.along/bin`: the engines sit beside `alongkit/`. Installed
    wheel: pyproject force-includes them as `alongkit/engines/<name>`. Used to write
    absolute commands into `.git/config` and git hooks, which run outside any PATH.
    """
    pkg_dir = os.path.dirname(os.path.abspath(__file__))
    candidates = (os.path.join(os.path.dirname(pkg_dir), name),
                  os.path.join(pkg_dir, "engines", name))
    return next((c for c in candidates if os.path.isfile(c)), candidates[0])


def planned_files(source_root: str, homes: Homes,
                  providers: Sequence[str] = PROVIDERS) -> Dict[str, str]:
    """Every path an install of `providers` writes, mapped to what it came from.

    A generated file (an OpenCode command) maps to the `SKILL.md` it is generated
    from. `config.yaml` is absent on purpose: it is seeded once and then belongs to
    the user, so it is neither pruned nor uninstalled.
    """
    plan: Dict[str, str] = {}
    plan.update({os.path.join(homes.bin, rel): src
                 for rel, src in engine_files(source_root).items()})

    skills_dir = os.path.join(source_root, "skills")
    rules_dir = os.path.join(source_root, "rules")
    skills = source_skills(source_root)
    
    plan.update(_copy_pairs(rules_dir, os.path.join(homes.engine, "rules")))

    for provider in providers:
        if provider in FOLDER_PROVIDERS:
            home = homes.provider_home(provider)
            for skill in skills:
                plan.update(_copy_pairs(os.path.join(skills_dir, skill),
                                        os.path.join(home, "skills", skill)))
        elif provider == "opencode":
            commands = os.path.join(homes.opencode, "commands")
            helper = os.path.join(homes.opencode, "actdim-along")
            for skill in skills:
                manifest = os.path.join(skills_dir, skill, "SKILL.md")
                if os.path.isfile(manifest):
                    plan[os.path.join(commands, skill + ".md")] = manifest
            plan.update({os.path.join(helper, rel): src
                         for rel, src in engine_files(source_root).items()})
            protocol = os.path.join(skills_dir, "along-init", "protocol.md")
            if os.path.isfile(protocol):
                plan[os.path.join(helper, "protocol.md")] = protocol
            reference = os.path.join(skills_dir, "along-init", "protocol-reference.md")
            if os.path.isfile(reference):
                plan[os.path.join(helper, "protocol-reference.md")] = reference
    return plan


def owned_roots(homes: Homes, providers: Sequence[str]) -> List[str]:
    """The directories this install run is allowed to delete stale files from.

    Scoped to the providers actually being installed. Installing only Claude after a
    full install must not prune the Codex tree: from this run's point of view every
    Codex file is stale, and deleting them would uninstall a provider the user never
    mentioned.
    """
    roots = [homes.bin, os.path.join(homes.engine, "rules")]
    for provider in providers:
        if provider in FOLDER_PROVIDERS:
            home = homes.provider_home(provider)
            roots.append(os.path.join(home, "skills"))
        elif provider == "opencode":
            roots.append(os.path.join(homes.opencode, "commands"))
            roots.append(os.path.join(homes.opencode, "actdim-along"))
    return roots


# ---------------------------------------------------------------------------
# The manifest
# ---------------------------------------------------------------------------

def manifest_path(along_home: str) -> str:
    return os.path.join(along_home, MANIFEST_NAME)


def path_key(path: str) -> str:
    """A manifest key: absolute, forward slashes, readable on both platforms."""
    return os.path.abspath(path).replace("\\", "/")


def _long_form(path: str) -> str:
    """`path` absolute, with Windows 8.3 short components (`RUNNER~1`) expanded.

    Expands the longest existing prefix with `GetLongPathNameW` and re-joins the rest. Links
    are not resolved, unlike `realpath`: callers that refuse paths reached through a link keep
    their meaning. Elsewhere, and when the call fails, the absolute path is returned as is.
    [bug--installer-current-test-env-dependent]
    """
    absolute = os.path.abspath(path)
    if os.name != "nt" or "~" not in absolute:
        return absolute
    try:
        import ctypes
        get_long = ctypes.windll.kernel32.GetLongPathNameW
    except (ImportError, AttributeError, OSError):
        return absolute
    head, tail = absolute, ""
    while head and not os.path.exists(head):
        parent, name = os.path.split(head)
        if parent == head:
            return absolute
        head, tail = parent, os.path.join(name, tail) if tail else name
    buf = ctypes.create_unicode_buffer(32768)
    if not get_long(head, buf, len(buf)):
        return absolute
    return os.path.join(buf.value, tail) if tail else buf.value


def _path_key(path: str) -> str:
    return os.path.normcase(_long_form(path))


def same_path(left: str, right: str) -> bool:
    """True when both name the same location, case-folded where the platform folds and with
    Windows 8.3 short names expanded."""
    return _path_key(left) == _path_key(right)


def under(path: str, root: str) -> bool:
    """True when `path` is inside `root`, case-folded where the platform folds and with
    Windows 8.3 short names expanded."""
    return _path_key(path).startswith(_path_key(root).rstrip(os.sep) + os.sep)


def file_digest(path: str) -> str:
    """Content hash, so a re-install can say what actually changed."""
    digest = hashlib.sha256()
    try:
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(65536), b""):
                digest.update(chunk)
    except OSError:
        return ""
    return digest.hexdigest()[:16]


def same_text(path: str, other: str) -> bool:
    """True when both files exist and hold the same text, whatever their line endings."""
    try:
        with open(path, "rb") as left, open(other, "rb") as right:
            return left.read().replace(b"\r\n", b"\n") == right.read().replace(b"\r\n", b"\n")
    except OSError:
        return False


def _bridge_digests(source_root: str, homes: Homes, previous: dict) -> Dict[str, str]:
    """Digests of the OpenCode and Pi bridge files as Along wrote them, for the uninstall.

    They are recorded apart from `files`: the installers do not copy them, so the pruning of
    `sync_manifest` must not see them. A file that differs from the template of this checkout
    keeps the digest of the install that wrote it; the user may have changed it since.
    """
    from .hooks import config as hook_config

    digests = {key: value for key, value in (previous.get("hook_files") or {}).items() if os.path.isfile(key)}
    for provider, parts, template in hook_config.BRIDGE_FILES:
        path = os.path.join(homes.provider_home(provider), *parts)
        if same_text(path, os.path.join(source_root, "scripts", "alongkit", "hooks", template)):
            digests[path_key(path)] = file_digest(path)
    return dict(sorted(digests.items()))


def read_manifest(along_home: str) -> dict:
    """The manifest of the previous install, or an empty one."""
    path = manifest_path(along_home)
    if not os.path.isfile(path):
        return {}
    try:
        data = json.loads(textio.read_text(path, strict=True))
    except (OSError, ValueError, UnicodeDecodeError):
        return {}
    if not isinstance(data, dict) or data.get("schema", 0) > MANIFEST_SCHEMA:
        return {}
    return data


def write_manifest(along_home: str, payload: dict) -> str:
    path = manifest_path(along_home)
    textio.write_text(path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    return path


def is_link(path: str) -> bool:
    """True for a symlink and for a Windows directory junction.

    `os.path.islink` reports False for a junction: it is a reparse point of a
    different type. The installer's symlink fallback creates junctions (`mklink /J`
    needs no elevation, unlike a symlink), so a check that misses them would record
    the repository's own files as installed - and uninstalling would delete the
    checkout through the link.
    """
    if os.path.islink(path):
        return True
    try:
        attributes = os.lstat(path).st_file_attributes
    except (AttributeError, OSError):
        return False
    return bool(attributes & 0x400)  # FILE_ATTRIBUTE_REPARSE_POINT


def symlink_ancestor(path: str, roots: Sequence[str]) -> Optional[str]:
    """The outermost symlinked directory between `path` and the root that owns it.

    `install.sh --symlink` / `install.ps1 -Symlink` link a skill folder instead of
    copying it, so the files under the destination ARE the repository's own files.
    Recording them individually would make an uninstall delete the source checkout.
    The link is recorded instead, and removing the link removes the install.
    """
    root = next((r for r in roots if under(path, r)), None)
    if root is None:
        return None
    root_abs = os.path.abspath(root)
    current = os.path.dirname(os.path.abspath(path))
    found = None
    while under(current, root_abs) or same_path(current, root_abs):
        if is_link(current):
            found = current
        if same_path(current, root_abs):
            break
        parent = os.path.dirname(current)
        if parent == current:
            break
        current = parent
    return found


def reached_through_link(path: str, stop_at: Optional[str]) -> bool:
    """True when deleting `path` would delete something outside the root that owns it.

    A recorded file whose folder has since become a link (a copy install followed by a
    `-Symlink` one) is no longer the install's file: the path now leads into the checkout
    the link points at. So is a path with no owning root at all. The link itself, recorded
    as one, is removed normally. [debt--installed-engine-drift] REQ-7
    """
    if not stop_at:
        return True
    target = os.path.abspath(path)
    root = os.path.abspath(stop_at)
    if not under(target, root):
        return True
    current = os.path.dirname(target)
    while under(current, root):
        if is_link(current):
            return True
        current = os.path.dirname(current)
    if is_link(target):
        return False
    return not under(os.path.realpath(target), os.path.realpath(root))


def remove_file(path: str, stop_at: Optional[str] = None) -> bool:
    """Delete one file or link, and any directory it leaves empty, up to `stop_at`.

    Refuses (False) a path reached through a link or outside `stop_at`: see
    `reached_through_link`. Callers that report it check that function first.
    """
    if reached_through_link(path, stop_at):
        return False
    try:
        os.remove(path)
    except OSError:
        # A directory symlink or junction: `os.remove` refuses on Windows, `os.rmdir`
        # unlinks it without following it. Never `shutil.rmtree`, which would delete
        # whatever the link points at - here, the repository the install came from.
        if is_link(path) or os.path.isdir(path):
            try:
                os.rmdir(path)
            except OSError:
                return False
        else:
            return False
    parent = os.path.dirname(os.path.abspath(path))
    limit = os.path.abspath(stop_at) if stop_at else None
    while parent and (limit is None or under(parent, limit)):
        try:
            if os.listdir(parent):
                break
            os.rmdir(parent)
        except OSError:
            break
        parent = os.path.dirname(parent)
    return True


def sync_manifest(source_root: str, homes: Homes, providers: Sequence[str],
                  version_string: str, *, prune: bool = True,
                  dry_run: bool = False) -> dict:
    """Record what this install put on disk, and remove what it no longer ships.

    The pruning is the point. It is what makes deleting a destination directory
    unnecessary, and therefore what keeps a user's own files in `~/.claude/rules/`
    alive across an install.
    """
    from . import enginefit  # imports this module
    previous = read_manifest(homes.engine)
    previous_files: Dict[str, str] = dict(previous.get("files") or {})
    plan = planned_files(source_root, homes, providers)
    roots = owned_roots(homes, providers)

    present: Dict[str, str] = {}
    missing: List[str] = []
    for dest in sorted(plan):
        link = symlink_ancestor(dest, roots)
        if link is not None:
            present.setdefault(path_key(link), "symlink")
            continue
        key = path_key(dest)
        if os.path.isfile(dest):
            present[key] = file_digest(dest)
        elif key not in missing:
            missing.append(key)

    added = [key for key in present if key not in previous_files]
    changed = [key for key in present
               if key in previous_files and previous_files[key] != present[key]]
    unchanged = [key for key in present
                 if key in previous_files and previous_files[key] == present[key]]

    stale = [key for key in previous_files
             if key not in present
             and any(under(key, root) for root in roots)]
    removed: List[str] = []
    skipped: List[str] = []
    if prune and not dry_run:
        for key in sorted(stale):
            if os.path.lexists(key):
                root = next((r for r in roots if under(key, r)), None)
                if reached_through_link(key, root):
                    skipped.append(key)
                elif remove_file(key, stop_at=root):
                    removed.append(key)
            else:
                removed.append(key)
    elif stale:
        removed = sorted(stale)

    # Entries of providers this run did not install stay on record; entries under none of
    # the homes this machine has (another account's paths, an old layout) are not this
    # install's to track or delete, and leave the record.
    every_home = [homes.along, homes.engine] + [homes.provider_home(name) for name in PROVIDERS]
    carried = {key: digest for key, digest in previous_files.items()
               if key not in stale and key not in present}
    kept = {key: digest for key, digest in carried.items()
            if any(under(key, home) for home in every_home)}
    dropped = sorted(key for key in carried if key not in kept)
    payload = {
        "schema": MANIFEST_SCHEMA,
        "version": version_string,
        "updated": entities.today_iso(),
        "source": path_key(source_root),
        **enginefit.source_facts(source_root, homes.bin),
        "providers": list(providers),
        "homes": {"along": path_key(homes.along),
                  "engine": path_key(homes.engine),
                  **{name: path_key(homes.provider_home(name)) for name in PROVIDERS}},
        "files": dict(sorted({**kept, **present}.items())),
        "hook_files": _bridge_digests(source_root, homes, previous),
    }
    manifest = ""
    if not dry_run:
        manifest = write_manifest(homes.engine, payload)

    return {
        "manifest": manifest or manifest_path(homes.engine),
        "version": version_string,
        "providers": list(providers),
        "installed": len(present),
        "added": len(added),
        "changed": len(changed),
        "unchanged": len(unchanged),
        "removed": sorted(removed),
        "skipped": sorted(skipped),
        "dropped": dropped,
        "missing": missing,
        "dry_run": dry_run,
    }


def uninstall(along_home: str, *, dry_run: bool = False, homes: Optional[Homes] = None) -> dict:
    """Unregister Along's runtime hooks, then remove exactly the files the manifest records.

    Not a directory tree removal: the provider homes hold the user's own skills,
    rules and configuration, and an uninstall that cannot tell them apart is a
    slower version of the bug this whole change exists to fix.

    Hooks go first: an entry left behind starts a script that no longer exists, which Claude
    Code reads as "block every tool". When a provider file cannot be parsed or written, no
    file is deleted and the install keeps working. The hooks are looked up in the homes the
    manifest records, else in `homes`. [bug--uninstall-leaves-runtime-hooks]
    """
    from .hooks import config as hook_config  # before any deletion: this may be the installed copy

    manifest = read_manifest(along_home)
    files = sorted((manifest.get("files") or {}).keys())
    homes_recorded = manifest.get("homes") or {}
    stops = [value for value in homes_recorded.values() if value]

    hook_homes = {name: homes_recorded.get(name) or (homes.provider_home(name) if homes else "")
                  for name in PROVIDERS}
    hook_homes = {name: os.path.normpath(home) if home else "" for name, home in hook_homes.items()}
    hooks = hook_config.uninstall_global_hooks(
        hook_homes, along_home, source_dir=manifest.get("source") or "",
        bridge_digests=manifest.get("hook_files"), deleted_files=files, dry_run=dry_run)

    removed: List[str] = []
    absent: List[str] = []
    failed: List[str] = []
    skipped: List[str] = []
    recorded = len(files)
    if hooks["failed"]:
        files = []
    for key in files:
        if not os.path.lexists(key):
            absent.append(key)
            continue
        stop = next((s for s in stops if under(key, s)), None)
        if reached_through_link(key, stop):
            skipped.append(key)
            continue
        if dry_run:
            removed.append(key)
            continue
        if remove_file(key, stop_at=stop):
            removed.append(key)
        else:
            failed.append(key)

    path = manifest_path(along_home)
    if files and not dry_run and not failed and os.path.isfile(path):
        try:
            os.remove(path)
        except OSError:
            failed.append(path_key(path))

    return {
        "manifest": path_key(path),
        "recorded": recorded,
        "removed": removed,
        "absent": absent,
        "skipped": skipped,
        "failed": failed,
        "hooks_removed": hooks["removed"],
        "hooks_kept": hooks["kept"],
        "hooks_failed": hooks["failed"],
        "dry_run": dry_run,
    }
