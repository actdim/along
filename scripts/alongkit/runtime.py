#!/usr/bin/env python3
"""
alongkit.runtime - Which agent runtime is executing, and what it can enforce.

Along's mechanical gates run only where a runtime loads Along's PreToolUse/Stop hooks. In
any other runtime the protocol in AGENTS.md is advisory and the agent must apply it itself.
This module names the runtime, reports the resulting enforcement level, and detects the
environment hazards seen in Claude Cowork (a Linux VM with the user's folder mounted from the
host): a folder that forbids deletes, which leaves a stale `.git/index.lock` after any git
write, and a cross-OS mount on which git worktrees and symlinks break.

See [feat--cowork-runtime-support] and `docs/topic--runtime-hooks-and-gates.md`.
"""

from __future__ import annotations
if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along --help   (or: python scripts/along_exec.py --help)"
    )

import json
import os
import re
import shlex
import shutil
import sys
import tempfile
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

#: Runtime capability matrix. `runtime_hooks` means Along's own installer can register
#: PreToolUse/Stop hooks for that runtime today.
RUNTIME_MATRIX: Dict[str, Dict[str, Any]] = {
    "claude-code": {"skills": "auto (~/.claude/skills)", "runtime_hooks": True},
    "antigravity": {"skills": "auto (~/.gemini)", "runtime_hooks": True},
    "codex": {"skills": "auto (~/.codex)", "runtime_hooks": True},
    "cowork": {"skills": "not loaded (account plugins only)", "runtime_hooks": False},
    "opencode": {"skills": "auto (~/.config/opencode)", "runtime_hooks": True},
    "dsh": {"skills": "auto (~/.dsh/skills)", "runtime_hooks": True},
    "pi": {"skills": "auto (~/.pi/agent/skills)", "runtime_hooks": True},
    "cursor": {
        "skills": "rules (.cursor/rules/along.mdc) + auto (~/.cursor/skills)",
        "runtime_hooks": True,
        "unexpressible_tools": ["view_image", "send_message", "spawn_subagent"],
    },
    "unknown": {"skills": "unknown", "runtime_hooks": False},
}

MECHANICAL = "mechanical"
ADVISORY = "advisory"

OPENCODE_MIN_VERSION = "2.3.2"

#: Canonical OpenCode 2.3.2 runtime contract (mirrors tests/fixtures/runtimes/opencode/2.3.2/contract.json).
OPENCODE_CONTRACT: Dict[str, Any] = {
    "runtime": "opencode",
    "version": "2.3.2",
    "min_supported_version": OPENCODE_MIN_VERSION,
    "run_flags": [
        "--continue", "-c",
        "--session", "-s",
        "--fork",
        "--worktree", "-w",
        "--model", "-m",
        "--agent",
        "--format",
        "--file", "-f",
        "--title",
        "--archived",
        "--thinking",
        "--auto",
        "--help", "-h",
        "--version", "-v",
        "--wizard",
        "--completions",
        "--log-level",
        "--print-logs",
        "--standalone",
        "--server",
    ],
    "tool_hooks": ["execute.before", "execute.after"],
    "session_hooks": [
        "experimental.idle",
        "experimental.model.resolve",
        "experimental.ws.handshake",
        "experimental.ws.receive",
        "experimental.ws.send",
        "fork",
        "http.request",
        "http.response",
        "model.request",
        "prompt",
        "retry",
        "title",
    ],
    "shell_hooks": ["create.before"],
    "required_plugin_hooks": {
        "tool": ["execute.before", "execute.after"],
        "session": ["experimental.idle", "prompt"],
        "shell": ["create.before"],
    },
}


def load_opencode_contract(repo_root: Optional[str] = None) -> Dict[str, Any]:
    """Load the OpenCode runtime contract from fixture if available, else OPENCODE_CONTRACT."""
    candidates: List[str] = []
    if repo_root:
        candidates.append(
            os.path.join(repo_root, "tests", "fixtures", "runtimes", "opencode", OPENCODE_MIN_VERSION, "contract.json")
        )
    here = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    candidates.append(
        os.path.join(here, "tests", "fixtures", "runtimes", "opencode", OPENCODE_MIN_VERSION, "contract.json")
    )
    for path in candidates:
        try:
            with open(path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
                if isinstance(data, dict) and data.get("runtime") == "opencode":
                    return data
        except (OSError, ValueError):
            continue
    return dict(OPENCODE_CONTRACT)

#: Filesystem types that indicate a folder mounted from another OS or a VM host.
_CROSS_OS_FS_TYPES = ("9p", "drvfs", "virtiofs", "fuse", "fuse.sshfs", "vboxsf", "cifs", "smbfs")


def is_cowork_env(env: Optional[Mapping[str, str]] = None) -> bool:
    """Heuristic for the Claude Cowork VM (markers observed 2026-09-27).

    The VM sets `CLAUDE_CODE_HOST_HTTP_PROXY_PORT` and runs every session with a home under
    `/sessions/`. `ALONG_RUNTIME=cowork` forces the answer when the markers change.
    """
    env = os.environ if env is None else env
    if (env.get("ALONG_RUNTIME") or "").strip().lower() == "cowork":
        return True
    home = env.get("HOME") or ""
    return "CLAUDE_CODE_HOST_HTTP_PROXY_PORT" in env and home.startswith("/sessions/")


#: Hook events Along needs registered in Claude Code for mechanical enforcement.
CLAUDE_REQUIRED_EVENTS: Tuple[str, ...] = ("PreToolUse", "Stop")

#: Hook adapter runtime name for each `detect_agent` name, where they differ.
HOOK_RUNTIME_NAMES: Dict[str, str] = {
    "claude-code": "claude",
    "deepseek": "dsh",
    "deepseek-harness": "dsh",
    "pi-coding-agent": "pi",
}


def _claude_settings_files(repo_root: Optional[str]) -> List[str]:
    files = [os.path.join(os.path.expanduser("~"), ".claude", "settings.json")]
    if repo_root:
        files += [os.path.join(repo_root, ".claude", "settings.json"),
                  os.path.join(repo_root, ".claude", "settings.local.json")]
    return files


def claude_hook_status(repo_root: Optional[str] = None) -> Tuple[str, List[str]]:
    """('ok' | 'flat' | 'missing', files) for Along hooks in Claude Code settings.

    'ok' means every required event has an Along command in the nested schema Claude Code
    reads; 'flat' means Along entries exist only in the legacy `{matcher, command}` shape,
    which Claude Code ignores. See [bug--claude-runtime-not-detected].
    """
    from .hooks.config import is_along_hook_entry

    nested: set = set()
    flat_files: List[str] = []
    for path in _claude_settings_files(repo_root):
        try:
            with open(path, "r", encoding="utf-8") as handle:
                data = json.loads(handle.read() or "{}")
        except (OSError, ValueError):
            continue
        hooks = data.get("hooks") if isinstance(data, dict) else None
        if not isinstance(hooks, dict):
            continue
        for event in CLAUDE_REQUIRED_EVENTS:
            for item in hooks.get(event) or []:
                if not is_along_hook_entry(item, event):
                    continue
                inner = item.get("hooks") if isinstance(item, dict) else None
                if isinstance(inner, list) and any(
                        isinstance(h, dict) and "along_hook.py" in str(h.get("command", "")) for h in inner):
                    nested.add(event)
                elif path not in flat_files:
                    flat_files.append(path)
    if all(e in nested for e in CLAUDE_REQUIRED_EVENTS):
        return "ok", []
    if flat_files:
        return "flat", flat_files
    return "missing", []


def codex_hook_status(repo_root: Optional[str] = None) -> Tuple[str, List[str]]:
    """('ok' | 'flat' | 'invalid' | 'missing', files) for Along hooks in Codex hooks.json."""
    from .hooks.config import audit_codex_hook_format

    files = [os.path.join(os.path.expanduser("~"), ".codex", "hooks.json")]
    if repo_root:
        files.append(os.path.join(repo_root, ".codex", "hooks.json"))

    flat_files: List[str] = []
    invalid_files: List[str] = []
    for path in files:
        try:
            with open(path, "r", encoding="utf-8") as handle:
                data = json.loads(handle.read() or "{}")
        except (OSError, ValueError):
            continue
        fmt = audit_codex_hook_format(data)
        if not fmt["has_along_hooks"]:
            continue
        if fmt["valid"]:
            return "ok", []
        if fmt["flat_entries"]:
            flat_files.append(path)
        else:
            invalid_files.append(path)
    if flat_files:
        return "flat", flat_files
    if invalid_files:
        return "invalid", invalid_files
    return "missing", []


def heartbeat_path(repo_root: str) -> str:
    from . import repo
    return os.path.join(repo.diagnostics_dir(repo_root), "hook_heartbeat.json")


LIFECYCLE_HEARTBEAT_EVENTS = frozenset({"Stop", "experimental.idle", "UserPromptSubmit"})


def record_heartbeat(
    repo_root: Optional[str],
    runtime: str,
    now_iso: str,
    event_name: Optional[str] = None,
) -> None:
    """Remember when a hook of `runtime` last ran in this repository (best effort)."""
    if not repo_root or not runtime:
        return
    path = heartbeat_path(repo_root)
    data: Dict[str, Any] = {}
    try:
        with open(path, "r", encoding="utf-8") as handle:
            loaded = json.loads(handle.read() or "{}")
            if isinstance(loaded, dict):
                data = loaded
    except (OSError, ValueError):
        pass
    changed = False
    if data.get(runtime) != now_iso:
        data[runtime] = now_iso
        changed = True
    if event_name in LIFECYCLE_HEARTBEAT_EVENTS:
        lc_key = f"{runtime}_lifecycle"
        if data.get(lc_key) != now_iso:
            data[lc_key] = now_iso
            data[f"{runtime}_lifecycle_event"] = event_name
            changed = True
    if not changed:
        return
    try:
        from . import repo
        repo.ensure_diagnostics_dir(repo_root)
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(data, indent=2, sort_keys=True) + "\n")
    except OSError:
        pass


def last_heartbeat(repo_root: str, agent: str) -> Optional[str]:
    """ISO timestamp of the last hook run for the runtime `agent` names, or None."""
    name = HOOK_RUNTIME_NAMES.get(agent, agent)
    try:
        with open(heartbeat_path(repo_root), "r", encoding="utf-8") as handle:
            data = json.loads(handle.read() or "{}")
    except (OSError, ValueError):
        return None
    value = data.get(name) if isinstance(data, dict) else None
    return str(value) if value else None


def last_lifecycle_heartbeat(repo_root: str, agent: str) -> Optional[str]:
    """ISO timestamp of the last lifecycle hook run (Stop/experimental.idle/UserPromptSubmit) for `agent`."""
    name = HOOK_RUNTIME_NAMES.get(agent, agent)
    try:
        with open(heartbeat_path(repo_root), "r", encoding="utf-8") as handle:
            data = json.loads(handle.read() or "{}")
    except (OSError, ValueError):
        return None
    value = data.get(f"{name}_lifecycle") if isinstance(data, dict) else None
    return str(value) if value else None


def _opencode_plugin_candidates(repo_root: Optional[str] = None) -> List[str]:
    home = os.path.expanduser("~")
    candidates = [
        os.path.join(home, ".config", "opencode", "plugins", "along-gates.js"),
        os.path.join(home, ".config", "opencode", "plugins", "along-opencode-plugin.js"),
    ]
    if repo_root:
        candidates.append(os.path.join(repo_root, ".opencode", "plugins", "along-gates.js"))
    return candidates


def opencode_plugin_audit(repo_root: Optional[str] = None) -> Dict[str, Any]:
    """Validate installed OpenCode plugin files against the 2.3.2 contract and template."""
    contract = load_opencode_contract(repo_root)
    req = contract.get("required_plugin_hooks") or {}
    required_hooks = [
        ("tool", h) for h in req.get("tool", ["execute.before", "execute.after"])
    ] + [
        ("session", h) for h in req.get("session", ["experimental.idle", "prompt"])
    ] + [
        ("shell", h) for h in req.get("shell", ["create.before"])
    ]

    template_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hooks", "opencode_plugin.js")
    template_norm: Optional[str] = None
    try:
        with open(template_path, "r", encoding="utf-8") as handle:
            template_norm = handle.read().replace("\r\n", "\n")
    except OSError:
        pass

    found_paths: List[str] = []
    along_id_paths: List[str] = []
    stale_paths: List[str] = []
    first_content: Optional[str] = None

    for path in _opencode_plugin_candidates(repo_root):
        try:
            with open(path, "r", encoding="utf-8") as handle:
                content = handle.read()
        except OSError:
            continue
        found_paths.append(path)
        if "along-gates" in content and "setup" in content:
            along_id_paths.append(path)
            if first_content is None:
                first_content = content
            if template_norm is not None and content.replace("\r\n", "\n") != template_norm:
                stale_paths.append(path)

    missing_hooks: List[str] = []
    dead_hooks: List[str] = []
    if first_content is not None:
        for domain, hook_name in required_hooks:
            pat = rf'{domain}\.hook\(\s*["\']{re.escape(hook_name)}["\']'
            if not re.search(pat, first_content):
                missing_hooks.append(f"{domain}.{hook_name}")
        for domain, dead_name in (("session", "idle"), ("session", "stop"), ("shell", "env")):
            pat = rf'{domain}\.hook\(\s*["\']{re.escape(dead_name)}["\']'
            if re.search(pat, first_content):
                dead_hooks.append(f"{domain}.{dead_name}")
        if re.search(r"ctx\s*\?\.\s*event\s*\?\.\s*subscribe|event\.subscribe\s*\(", first_content):
            dead_hooks.append("event.subscribe")

    valid = bool(along_id_paths) and not missing_hooks and not dead_hooks
    return {
        "found_paths": found_paths,
        "duplicate_paths": along_id_paths if len(along_id_paths) > 1 else [],
        "stale_paths": stale_paths,
        "missing_hooks": missing_hooks,
        "dead_hooks": dead_hooks,
        "valid": valid,
    }


def along_hooks_registered(runtime: str, repo_root: Optional[str] = None) -> bool:
    """True when Along's hook entry point is registered for `runtime` (user or project)."""
    if runtime == "claude-code":
        return claude_hook_status(repo_root)[0] == "ok"
    if runtime == "codex":
        return codex_hook_status(repo_root)[0] == "ok"
    if runtime == "opencode":
        return bool(opencode_plugin_audit(repo_root)["valid"])
    home = os.path.expanduser("~")
    candidates: List[str] = []
    if runtime == "antigravity":
        candidates = [os.path.join(home, ".gemini", "config", "hooks.json")]
        if repo_root:
            candidates.append(os.path.join(repo_root, ".agents", "hooks.json"))
    elif runtime == "cursor":
        candidates = [os.path.join(home, ".cursor", "hooks.json")]
        if repo_root:
            candidates.append(os.path.join(repo_root, ".cursor", "hooks.json"))
    elif runtime in ("dsh", "deepseek", "deepseek-harness"):
        base_dsh = os.environ.get("DSH_HOME") or os.path.join(home, ".dsh")
        candidates = [
            os.path.join(base_dsh, "profiles", "desktop", "cordis.patch.yml"),
            os.path.join(base_dsh, "profiles", "headless", "cordis.patch.yml"),
        ]
        if repo_root:
            candidates.append(os.path.join(repo_root, ".dsh", "cordis.patch.yml"))
            candidates.append(os.path.join(repo_root, "cordis.patch.yml"))
    elif runtime in ("pi", "pi-coding-agent"):
        base_pi = os.environ.get("PI_CODING_AGENT_DIR") or os.path.join(home, ".pi", "agent")
        candidates = [os.path.join(base_pi, "extensions", "along-gates.ts")]
        if repo_root:
            candidates.append(os.path.join(repo_root, ".pi", "extensions", "along-gates.ts"))
    for path in candidates:
        try:
            with open(path, "r", encoding="utf-8") as handle:
                content = handle.read()
                if runtime in ("dsh", "deepseek", "deepseek-harness"):
                    if "along-hooks-bridge" in content or "dsh-hooks-claude-code" in content:
                        return True
                    continue
                if runtime in ("pi", "pi-coding-agent"):
                    if "along_hook.py" in content and "tool_call" in content:
                        return True
                    continue
                if "along_hook" in content:
                    return True
        except OSError:
            continue
    return False


def enforcement_level(runtime: str, repo_root: Optional[str] = None) -> Tuple[str, str]:
    """(level, explanation) for the runtime executing now."""
    caps = RUNTIME_MATRIX.get(runtime, RUNTIME_MATRIX["unknown"])
    if runtime == "opencode":
        audit = opencode_plugin_audit(repo_root)
        if not audit["found_paths"]:
            return ADVISORY, "opencode supports hooks, but Along hooks are not registered (run 'along hook install')."
        if not audit["valid"]:
            reasons: List[str] = []
            if audit["dead_hooks"]:
                reasons.append(f"dead hooks: {', '.join(audit['dead_hooks'])}")
            if audit["missing_hooks"]:
                reasons.append(f"missing hooks: {', '.join(audit['missing_hooks'])}")
            if not reasons:
                reasons.append("plugin does not export valid along-gates setup")
            return ADVISORY, (
                f"opencode plugin failed contract validation ({'; '.join(reasons)}). "
                "Run 'along hook install --runtime opencode --global'."
            )
        if repo_root and not last_lifecycle_heartbeat(repo_root, runtime):
            return ADVISORY, (
                "opencode plugin has valid hook names, but no lifecycle heartbeat "
                "(Stop/experimental.idle/UserPromptSubmit) has been recorded in this repository yet."
            )
        return MECHANICAL, "Along hooks are registered for opencode; gates block violations."
    if caps["runtime_hooks"] and along_hooks_registered(runtime, repo_root):
        if runtime == "cursor":
            return MECHANICAL, "Along hooks are registered for cursor; gates block violations on hooked tools."
        return MECHANICAL, f"Along hooks are registered for {runtime}; gates block violations."
    if runtime == "claude-code":
        status, files = claude_hook_status(repo_root)
        if status == "flat":
            return ADVISORY, ("Along hooks for claude-code use the legacy flat schema, which Claude Code "
                              f"ignores ({', '.join(files)}). Run 'along hook install --runtime claude --global'.")
    if runtime == "codex":
        status, files = codex_hook_status(repo_root)
        if status == "flat":
            return ADVISORY, ("Along hooks for codex use the flat schema, which Codex "
                              f"ignores ({', '.join(files)}). Run 'along hook install --runtime codex --global'.")
        if status == "invalid":
            return ADVISORY, ("Along hooks for codex are incomplete or target a non-codex runtime "
                              f"({', '.join(files)}). Run 'along hook install --runtime codex --global'.")
    if runtime == "cursor":
        return ADVISORY, (
            "cursor supports optional hooks (run 'along hook install --runtime cursor'); "
            "project rules (.cursor/rules/along.mdc, AGENTS.md) remain advisory."
        )
    if caps["runtime_hooks"]:
        return ADVISORY, f"{runtime} supports hooks, but Along hooks are not registered (run 'along hook install')."
    return ADVISORY, (f"{runtime} does not load Along hooks; the agent must self-apply the gates and use "
                      "the along CLI for tests, commits and entity changes. Git hooks and CI are the "
                      "portable enforcement baseline.")


#: Upper bound for one probe call, in seconds.
PROBE_TIMEOUT = 15.0

#: Not passed to a probe: what ties a call to the caller's session or project, and the user's own
#: switches for the gates. The probe asks whether a call reaches the pipeline at all.
_PROBE_ENV_DROP: Tuple[str, ...] = (
    "CLAUDE_PROJECT_DIR", "ALONG_RUN_ID", "ALONG_HOOK_MODE", "ALONG_HOOK_TRANSCRIPT",
    "ALONG_PROFILE", "ALONG_AUTONOMOUS",
)

_PRE_TOOL_COMMAND_RE = re.compile(r"--event[ =]PreToolUse\b")


#: Shell syntax a hand-written hook command may use; it is not started without a shell.
_SHELL_SYNTAX_RE = re.compile(r"[|&;<>$`]|^\s*\w+=")


class _NotProbed(Exception):
    """This registered command is left alone: the probe can say nothing about it."""


def _path_outside_own_env() -> str:
    """`PATH` without the virtual environment this process runs in or was started from.

    Such an environment usually has `ruamel.yaml`, while a runtime started elsewhere resolves
    `python3` to the system one, so a probe through it would report gates that do not work there.
    """
    from . import bootstrap

    path = os.environ.get("PATH", "")
    prefixes = [os.environ.get("VIRTUAL_ENV") or ""]
    if sys.prefix != sys.base_prefix:
        prefixes.append(sys.prefix)
    own = {os.path.normcase(os.path.realpath(os.path.dirname(bootstrap.venv_python(p)))) for p in prefixes if p}
    return os.pathsep.join(d for d in path.split(os.pathsep)
                           if d and os.path.normcase(os.path.realpath(d)) not in own)


def _find_interpreter(name: str) -> Optional[str]:
    return shutil.which(name, path=_path_outside_own_env()) or shutil.which(name)


def _split_hook_command(command: str) -> Tuple[List[str], str]:
    """(argv, error) of a registered hook command, to be started without a shell."""
    if _SHELL_SYNTAX_RE.search(command):
        raise _NotProbed("the command uses shell syntax")
    try:
        tokens = [t.strip("\"'") for t in shlex.split(command, posix=os.name != "nt")]
    except ValueError as exc:
        raise _NotProbed(f"the command cannot be parsed ({exc})") from exc
    at = next((i for i, t in enumerate(tokens) if t.replace("\\", "/").lower().endswith("along_hook.py")), 0)
    if not at:
        raise _NotProbed("the command does not start along_hook.py with an interpreter")
    interpreter = _find_interpreter(tokens[0])
    if not interpreter:
        return [], f"interpreter '{tokens[0]}' was not found on PATH"
    script = os.path.expanduser(tokens[at])
    if not os.path.isfile(script):
        return [], f"script '{script}' does not exist"
    return [interpreter, *tokens[1:at], script, *tokens[at + 1:]], ""


def _project_hook_argv(command: str, runtime: str, repo_root: str) -> Tuple[List[str], str]:
    """(argv, error) for a command from a manifest inside the repository.

    That file is the repository's, and `along doctor` must not run what a repository brings
    along. Nothing is taken from the command but the script path, and only the installed hook is
    started, by the interpreter Along itself registers.
    """
    from . import repo
    from .hooks import config as hook_config

    script = hook_config.extract_hook_script_path(command, base_dir=repo_root)
    installed = hook_config.resolve_installed_hook_script()
    if not script or not installed or not repo._same_path(script, installed):
        raise _NotProbed("the repository's own hook file does not start the installed along_hook.py")
    interpreter = _find_interpreter(hook_config._hook_python())
    if not interpreter:
        return [], f"interpreter '{hook_config._hook_python()}' was not found on PATH"
    return [interpreter, installed, "--runtime", runtime, "--event", "PreToolUse"], ""


def _bridge_hook_argv(runtime: str) -> Tuple[List[str], str]:
    """(argv, error) of the installed hook as the OpenCode and Pi bridges start it.

    Same order as their `findAlongHook` and `resolvePythonCommand`, without the candidates
    inside the project: `along doctor` must not run a script a repository brings along
    ([bug--bridges-run-repo-local-hook]).
    """
    from . import bootstrap, repo

    homes = [repo.global_along_dir(), os.path.join(os.path.expanduser("~"), ".along")]
    scripts = [os.path.join(h, "bin", "along_hook.py") for h in homes]
    scripts.append((os.environ.get("ALONG_HOOK_SCRIPT") or "").strip())
    script = next((os.path.abspath(p) for p in scripts if p and os.path.isfile(p)), None)
    if not script:
        return [], "no installed along_hook.py was found, so the plugin is inactive"
    pythons = [(os.environ.get("ALONG_PYTHON") or "").strip()]
    pythons += [bootstrap.venv_python(os.path.join(h, "venv")) for h in homes]
    start = next(([p] for p in pythons if p and os.path.isfile(p)), None)
    if not start:
        launcher = shutil.which("py") if os.name == "nt" else None
        python = _find_interpreter("python" if os.name == "nt" else "python3")
        start = [launcher, "-3"] if launcher else [python] if python else None
    if not start:
        return [], "no Python interpreter was found on PATH"
    return [*start, script, "--runtime", runtime, "--event", "PreToolUse"], ""


def _denies_probe(result: Any) -> bool:
    """The gate's own denial in any adapter's form. It names the file; a Python or argparse
    error, which exits 2 as well, does not."""
    if "ISSUES.md" not in result.stdout + result.stderr:
        return False
    if result.returncode == 2:
        return True
    try:
        answer = json.loads(result.stdout)
    except ValueError:
        return False
    if not isinstance(answer, dict):
        return False
    nested = answer.get("hookSpecificOutput")
    verdicts = [answer.get("decision"), answer.get("permission")]
    if isinstance(nested, dict):
        verdicts.append(nested.get("permissionDecision"))
    return any(v in ("deny", "block") for v in verdicts)


def _probe_hook_argv(argv: List[str]) -> Tuple[bool, str]:
    from . import bootstrap, proc, session

    env = dict(os.environ)
    for var in (*_PROBE_ENV_DROP, *session.SESSION_ENV_VARS, bootstrap.GUARD_ENV):
        env.pop(var, None)
    env["PATH"] = _path_outside_own_env()
    env.pop("VIRTUAL_ENV", None)
    # The first hook call on a machine builds the runtime environment and needs that long.
    built = bootstrap._venv_is_current(bootstrap.runtime_venv_dir(), bootstrap.RUNTIME_DEPENDENCIES)
    limit = PROBE_TIMEOUT if built else PROBE_TIMEOUT + bootstrap._VENV_BUILD_TIMEOUT
    with tempfile.TemporaryDirectory(prefix="along-probe-", ignore_cleanup_errors=True) as root:
        board = os.path.join(root, ".along", "ISSUES.md")
        sub = os.path.join(root, "sub", "folder")
        os.makedirs(os.path.dirname(board))
        os.makedirs(sub)
        with open(board, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("# Active Issues\n")
        payload = {
            "hook_event_name": "PreToolUse", "session_id": "along-doctor-probe",
            "cwd": sub, "workspacePaths": [sub],
            "tool_name": "Write", "tool_input": {"file_path": board, "content": "probe\n"},
            "toolCall": {"name": "write_to_file", "args": {"TargetFile": board, "CodeContent": "probe\n"}},
        }
        result = proc.run_capture(argv, cwd=sub, env=env, timeout=limit,
                                  stdin_bytes=json.dumps(payload).encode("utf-8"))
    if _denies_probe(result):
        return True, ""
    said = next((ln.strip() for ln in result.stderr.splitlines() if ln.strip()), "")
    return False, said or f"the call was not denied (exit code {result.returncode})"


def probe_hook_enforcement(command: str) -> Tuple[bool, str]:
    """(ok, reason) of one real call of a hook command registered in the user's home.

    Feeds a projection write in a throwaway repository, with the session in a subfolder of it.
    `ok` means the gate pipeline denied it; otherwise `reason` is the first line the hook printed
    on stderr, or why it could not run. Nothing is written to the user's repository. Raises
    `_NotProbed` for a command that needs a shell. [bug--hooks-fail-open-in-subfolders] REQ-3
    """
    argv, error = _split_hook_command(command)
    return _probe_hook_argv(argv) if argv else (False, error)


def probe_registered_hooks(repo_root: Optional[str] = None) -> List[Dict[str, Any]]:
    """One probe per registered PreToolUse command: `runtime`, `source`, `ok`, `reason`.

    `runtime` is the hook's name for the runtime (`HOOK_RUNTIME_NAMES`); `ok` is None for a
    command that was not called. OpenCode and Pi register a bridge file, not a command: the
    installed hook that bridge starts is probed.
    """
    from .hooks import config as hook_config

    results: List[Dict[str, Any]] = []

    def record(name: str, source: str, resolve: Callable[[], Tuple[List[str], str]]) -> None:
        try:
            argv, reason = resolve()
            ok: Optional[bool] = False
            if argv:
                ok, reason = _probe_hook_argv(argv)
        except _NotProbed as exc:
            ok, reason = None, str(exc)
        results.append({"runtime": name, "source": source, "ok": ok, "reason": reason})

    for name, path, is_project, _fix in hook_config._iter_command_manifest_candidates(repo_root):
        try:
            with open(path, "r", encoding="utf-8-sig") as handle:
                data = json.loads(handle.read() or "{}")
        except (OSError, ValueError):
            continue
        commands = dict.fromkeys(c for _event, c in hook_config._iter_manifest_event_commands(name, data)
                                 if "along_hook.py" in c and _PRE_TOOL_COMMAND_RE.search(c))
        for command in commands:
            if is_project:
                record(name, path, lambda: _project_hook_argv(command, name, repo_root or ""))
            else:
                record(name, path, lambda: _split_hook_command(command))
    for name in ("opencode", "pi"):
        if along_hooks_registered(name, repo_root):
            record(name, f"{name} plugin", lambda: _bridge_hook_argv(name))
    return results


def python_supported(version_info: Tuple[int, ...] = tuple(sys.version_info)) -> bool:
    return tuple(version_info[:2]) >= (3, 11)


def stale_index_lock(repo_root: str) -> bool:
    """True when `.git/index.lock` exists.

    Some sandboxes (the Cowork folder mount without delete permission) allow create and
    rename but not unlink, so git leaves this lock behind after any index write and every
    later git write fails. Doctor reports it instead of probing with a file of its own,
    because a probe that cannot be deleted would itself be left behind.
    """
    return os.path.exists(os.path.join(repo_root, ".git", "index.lock"))


def mount_fs_type(path: str, mounts_file: str = "/proc/mounts") -> Optional[str]:
    """Filesystem type of the mount containing `path` (Linux only), else None."""
    try:
        with open(mounts_file, "r", encoding="utf-8") as handle:
            lines = handle.read().splitlines()
    except OSError:
        return None
    real = os.path.realpath(path)
    best: Tuple[int, Optional[str]] = (-1, None)
    for line in lines:
        parts = line.split()
        if len(parts) < 3:
            continue
        mount_point = parts[1].replace("\\040", " ")
        if real == mount_point or real.startswith(mount_point.rstrip("/") + "/"):
            if len(mount_point) > best[0]:
                best = (len(mount_point), parts[2])
    return best[1]


def _is_windows_path(val: str) -> bool:
    """Check if a path string uses Windows drive letters or Windows backslashes."""
    s = val.strip().strip("'\"")
    if not s:
        return False
    if re.match(r"^[a-zA-Z]:[\\/]", s):
        return True
    if "\\" in s:
        return True
    return False


def _has_windows_git_entries(repo_root: str) -> bool:
    """Check if repository contains Windows-style core.worktree or gitdir entries in .git."""
    from . import proc
    # 1. Check core.worktree from git config
    res = proc.git(["config", "--get", "core.worktree"], cwd=repo_root)
    if res.ok and _is_windows_path(res.stdout):
        return True

    # 2. Inspect .git file or directory
    git_entry = os.path.join(repo_root, ".git")
    if os.path.isfile(git_entry):
        try:
            with open(git_entry, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("gitdir:"):
                        target = line.split(":", 1)[1].strip()
                        if _is_windows_path(target):
                            return True
        except OSError:
            pass
        return False

    if not os.path.isdir(git_entry):
        return False

    # 3. Check .git/config for worktree = ...
    cfg_file = os.path.join(git_entry, "config")
    if os.path.isfile(cfg_file):
        try:
            with open(cfg_file, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("worktree") and "=" in line:
                        target = line.split("=", 1)[1].strip()
                        if _is_windows_path(target):
                            return True
        except OSError:
            pass

    # 4. Check existing worktrees under .git/worktrees/*/gitdir
    wt_dir = os.path.join(git_entry, "worktrees")
    if os.path.isdir(wt_dir):
        try:
            for entry in os.listdir(wt_dir):
                gd_file = os.path.join(wt_dir, entry, "gitdir")
                if os.path.isfile(gd_file):
                    try:
                        with open(gd_file, "r", encoding="utf-8", errors="ignore") as gf:
                            content = gf.read().strip()
                            if _is_windows_path(content):
                                return True
                    except OSError:
                        pass
        except OSError:
            pass

    return False


def is_cross_os_mount(repo_root: str, fs_type: Optional[str] = None,
                      core_symlinks: Optional[str] = None,
                      platform: Optional[str] = None) -> bool:
    """A POSIX process working on a repository that lives on another OS's filesystem."""
    plat = platform if platform is not None else sys.platform
    if plat == "win32":
        return False
    fs = fs_type if fs_type is not None else mount_fs_type(repo_root)
    if fs and any(fs == t or fs.startswith(t + ".") or fs.startswith(t) for t in _CROSS_OS_FS_TYPES):
        return True

    # Check core.symlinks
    symlinks_val = core_symlinks
    if symlinks_val is None and os.path.exists(repo_root):
        from . import proc
        res = proc.git(["config", "--get", "core.symlinks"], cwd=repo_root)
        if res.ok and res.stdout.strip():
            symlinks_val = res.stdout.strip()
        else:
            cfg_file = os.path.join(repo_root, ".git", "config")
            if os.path.isfile(cfg_file):
                try:
                    with open(cfg_file, "r", encoding="utf-8", errors="ignore") as f:
                        for line in f:
                            line = line.strip()
                            if line.startswith("symlinks") and "=" in line:
                                symlinks_val = line.split("=", 1)[1].strip()
                                break
                except OSError:
                    pass

    if (symlinks_val or "").strip().lower() == "false":
        return True

    # Check for Windows-style core.worktree or gitdir entries in .git
    if os.path.exists(repo_root) and _has_windows_git_entries(repo_root):
        return True

    return False


def runtime_report(repo_root: str, agent: str) -> Dict[str, Any]:
    """Facts `along doctor` prints for the current runtime."""
    from .hooks import config as hook_config

    level, why = enforcement_level(agent, repo_root)
    return {
        "runtime": agent,
        "enforcement": level,
        "explanation": why,
        "narrowing": hook_config.get_runtime_hook_narrowing(agent),
        "manifest_audits": hook_config.audit_installed_hook_manifests(repo_root),
        "hook_command_audits": hook_config.audit_hook_command_paths(repo_root),
        "codex_hook_audits": hook_config.audit_installed_codex_hooks(repo_root),
        "python": ".".join(str(p) for p in sys.version_info[:3]),
        "python_supported": python_supported(),
        "stale_index_lock": stale_index_lock(repo_root),
        "fs_type": mount_fs_type(repo_root),
    }


def format_matrix() -> str:
    """The capability matrix as JSON, for tooling."""
    return json.dumps(RUNTIME_MATRIX, indent=2, sort_keys=True)
