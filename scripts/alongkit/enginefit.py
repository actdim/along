#!/usr/bin/env python3
"""
alongkit.enginefit - Does this engine fit what it is about to work on?

The one place that compares an engine with a repository and an installed copy with the
source it was installed from. The router, the tool scripts, the hooks, the lifecycle
commands, doctor, status and the installer call these functions; none of them compares
versions, revisions or hashes on its own (`tests/test_enginefit.py` checks that).

Three questions, one answer type (`Verdict`):

- `repo_fit(state_dir)`: is the repository newer than the engine, or below the range the
  engine supports? An engine that does not know the repository's layout must not write it.
- `copy_state(repo_root)`: in the repository the installed copy was installed from (and its
  worktrees), is the copy still the code of that repository?
- `tree_engine_on_own_repo(repo_root)`: is an engine that runs from a checkout about to
  change that same checkout while the installed copy is different code?

A record that is missing or cannot be read never stops anything: a stop must rest on a
value that was read, not on a failure to read one.
[debt--installed-engine-drift]
"""

from __future__ import annotations
if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along doctor"
    )

import hashlib
import os
import re
import sys
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence

from . import install, migration, proc, repo, semver, textio, version
from .exceptions import ValidationError

# -- verdict states -----------------------------------------------------------

FIT = "fit"
REPO_NEWER = "repo-newer"
LAYOUT_NEWER = "layout-newer"
REPO_TOO_OLD = "repo-too-old"

COPY_CURRENT = "copy-current"
COPY_BEHIND = "copy-behind"
COPY_NOT_APPLICABLE = "copy-not-applicable"

TREE_ENGINE_FREE = "tree-engine-free"
TREE_ENGINE_MIX = "tree-engine-mix"

#: `describe_install()["source_state"]` values besides COPY_CURRENT / COPY_BEHIND.
SOURCE_NOT_FOUND = "source not found"
NOT_INSTALLED = "not installed"

#: Who runs the remedy. Refreshing the global install is the user's command, with one case
#: handed to the agent: the copy lags behind committed engine code of its own source checkout
#: and that checkout holds no unfinished engine work (`copy_state`).
USER = "user"
AGENT = "agent"
ANYONE = "anyone"

_USER_LINE = ("Refreshing the global install is the user's command: an agent stops here and "
              "reports this, it does not reinstall on its own.")
_AGENT_LINE = ("An agent runs this refresh itself, as one command of its own, then repeats "
               "what was refused; it tells the user that it did.")

#: Folder of the engine inside an install (`install.Homes.bin`) and inside a checkout.
_BIN = "bin"
_SCRIPTS = "scripts"


@dataclass(frozen=True)
class Verdict:
    """The result of one check: what was found, what was compared, and what fixes it."""

    state: str
    stops: bool = False
    detail: str = ""
    remedy: str = ""
    actor: str = ANYONE

    def message(self) -> str:
        """The text every caller shows; rendered here so it reads the same everywhere."""
        if not self.stops:
            return self.detail
        lines = [self.detail]
        if self.remedy:
            lines.append(f"Fix: {self.remedy}")
        if self.actor == USER:
            lines.append(_USER_LINE)
        elif self.actor == AGENT:
            lines.append(_AGENT_LINE)
        return "\n".join(lines)


_PASS = Verdict(FIT)


# -- the install record ---------------------------------------------------------

def _engine_home() -> str:
    """The install directory whose record describes the copy `along` runs from.

    The running engine's own install when it is a file install (`<home>/bin`); otherwise
    (an engine in a checkout, a wheel, a helper copy) the configured engine home.
    """
    engines = repo.engines_dir()
    if os.path.basename(engines) == _BIN:
        home = os.path.dirname(engines)
        if os.path.isfile(install.manifest_path(home)):
            return home
    return install.Homes.defaults().engine


def install_record() -> dict:
    """The manifest of the installed copy, or `{}` when nothing is installed."""
    return install.read_manifest(_engine_home())


def _copy_dir() -> str:
    return os.path.join(_engine_home(), _BIN)


def _git_value(cwd: str, args: Sequence[str]) -> str:
    if not os.path.isdir(cwd):
        return ""
    try:
        result = proc.git(list(args), cwd=cwd)
    except OSError:
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


def _engine_relfiles(source_root: str) -> List[str]:
    """The engine's files, relative to the engine folder: what an install copies, minus the
    dashboard (a separate program whose edits do not change what the engine does)."""
    prefix = "dashboard" + os.sep
    return sorted(rel for rel in install.engine_files(source_root) if not rel.startswith(prefix))


def engine_hash(engine_dir: str, source_root: str) -> str:
    """One hash of the engine in `engine_dir`, over the files `source_root` ships.

    Both sides of a comparison use the same file list, so a file the source added and the
    copy lacks changes the hash, and a compiled cache or the dashboard does not.
    """
    digest = hashlib.sha256()
    for rel in _engine_relfiles(source_root):
        digest.update(rel.replace(os.sep, "/").encode("utf-8"))
        digest.update(b"\0")
        digest.update(install.file_digest(os.path.join(engine_dir, rel)).encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()[:16]


def _tree_id(source_root: str) -> str:
    """The git tree of the engine folder at HEAD, or `""` outside git."""
    return _git_value(source_root, ["rev-parse", "--verify", "--quiet", f"HEAD:{_SCRIPTS}"])


def _engine_folder_dirty(source_root: str) -> bool:
    """True when the engine folder of `source_root` holds uncommitted changes."""
    return bool(_git_value(source_root, ["status", "--porcelain", "--", _SCRIPTS]))


def source_facts(source_root: str, copy_dir: str) -> Dict[str, object]:
    """What an install records about its source, written by `install.sync_manifest`."""
    inside_git = bool(_git_value(source_root, ["rev-parse", "--git-dir"]))
    return {
        "source_commit": _git_value(source_root, ["rev-parse", "--verify", "--quiet", "HEAD"])
        if inside_git else "",
        "source_tree": _tree_id(source_root) if inside_git else "",
        "source_dirty": bool(inside_git and _engine_folder_dirty(source_root)),
        "engine_hash": engine_hash(copy_dir, source_root),
    }


def _source_root(record: dict) -> str:
    """The recorded source checkout when it still holds an engine, else `""`."""
    source = str(record.get("source") or "")
    if source and os.path.isdir(os.path.join(source, _SCRIPTS)):
        return os.path.abspath(source)
    return ""


def _common_dir(path: str) -> str:
    value = _git_value(path, ["rev-parse", "--git-common-dir"])
    if not value:
        return ""
    return os.path.normcase(os.path.realpath(os.path.join(path, value)))


def _same_repository(repo_root: str, source_root: str) -> bool:
    """True when `repo_root` is `source_root`, a folder inside it, or one of its worktrees."""
    if install.same_path(repo_root, source_root) or install.under(repo_root, source_root):
        return True
    mine = _common_dir(repo_root)
    return bool(mine) and mine == _common_dir(source_root)


def _refresh_command(source_root: str) -> str:
    if source_root:
        shown = source_root.replace("\\", "/")
        return (f"along -C \"{shown}\" update --global   (or run its installer: "
                "install.ps1 -Target all / bash install.sh)")
    return ("'along update --global' from a current Along source checkout (or its installer), "
            "or 'uv tool upgrade actdim-along' for a package install")


def _copy_matches(record: dict, source_root: str) -> bool:
    """The installed copy is the code of its source checkout.

    Either the files are the same, or the copy was installed from a clean commit whose engine
    folder is still the one at HEAD: unfinished work in the checkout does not make it lag.
    """
    source_engine = os.path.join(source_root, _SCRIPTS)
    if engine_hash(_copy_dir(), source_root) == engine_hash(source_engine, source_root):
        return True
    recorded_tree = str(record.get("source_tree") or "")
    if not recorded_tree or record.get("source_dirty"):
        return False
    return recorded_tree == _tree_id(source_root)


def copy_state(repo_root: str) -> Verdict:
    """The installed copy against its source, asked from `repo_root`.

    Judged only in the repository the copy was installed from and its worktrees; anywhere
    else, and when nothing is installed or the source is gone, there is nothing to compare.
    """
    record = install_record()
    source_root = _source_root(record) if record else ""
    if not source_root or not _same_repository(repo_root, source_root):
        return Verdict(COPY_NOT_APPLICABLE)
    if _copy_matches(record, source_root):
        return Verdict(COPY_CURRENT, detail="the installed engine matches its source")
    commit = str(record.get("source_commit") or "")[:8] or "an unrecorded commit"
    detail = (f"The installed Along engine ({_copy_dir()}) lags behind its source "
              f"({source_root}): it was installed from {commit} and the engine there has "
              "changed since. 'along' and the hooks still run the old code.")
    if _engine_folder_dirty(source_root):
        # A refresh now would install unfinished work, possibly another session's.
        return Verdict(
            COPY_BEHIND, stops=True, actor=USER,
            detail=detail + (f" The engine folder there ({_SCRIPTS}/) also holds uncommitted "
                             "changes, which a refresh would install."),
            remedy=_refresh_command(source_root),
        )
    return Verdict(COPY_BEHIND, stops=True, actor=AGENT, detail=detail,
                   remedy=_refresh_command(source_root))


def tree_engine_on_own_repo(repo_root: str) -> Verdict:
    """An engine run from a checkout, about to change that checkout.

    The installed copy is what `along` and the hooks run there. Tree code may change the
    same repository only while both are the same code; otherwise two engines would write
    one state. Other repositories, and a machine with no install, are not concerned.
    """
    engines = repo.engines_dir()
    record = install_record()
    if not record or os.path.basename(engines) != _SCRIPTS:
        return Verdict(TREE_ENGINE_FREE)
    if install.same_path(engines, _copy_dir()):
        return Verdict(TREE_ENGINE_FREE)
    tree_root = os.path.dirname(engines)
    if not _same_repository(repo_root, tree_root):
        return Verdict(TREE_ENGINE_FREE)
    if engine_hash(engines, tree_root) == engine_hash(_copy_dir(), tree_root):
        return Verdict(TREE_ENGINE_FREE)
    return Verdict(
        TREE_ENGINE_MIX, stops=True, actor=USER,
        detail=(f"This engine runs from the checkout ({engines}) and would change the "
                f"repository it lives in, while the installed engine ({_copy_dir()}) is "
                "different code. Two engines must not write one repository's state."),
        remedy=_refresh_command(tree_root),
    )


def lagging_copy_refusal(repo_root: str, action: str, force_reason: Optional[str] = None,
                         slug: Optional[str] = None, guarded: bool = True,
                         dry_run: bool = False) -> Optional[str]:
    """Why `action` must not go on while the installed copy lags, or None when it may.

    The one refusal `along start`, `along wrap` and `along issue done` share. A reason passes
    it under the ordinary bypass rules (`bypass.ENGINE_COPY`: the refusal was shown in this
    session and the user replied after it), and the bypass is recorded.
    """
    verdict = copy_state(repo_root)
    if not verdict.stops:
        return None
    from . import bypass, decisions
    grant = decisions.bypass_for(repo_root, bypass.ENGINE_COPY, force_reason, slug=slug,
                                 guarded=guarded, dry_run=dry_run)
    if not grant:
        grant.failed()
        return (f"{action} refused: {verdict.message()}\n"
                "  After the user's reply, --force-reason \"...\" records a bypass.")
    if not grant.use():
        return "Bypass authorization refused."
    return None


def session_notice(repo_root: Optional[str]) -> str:
    """What an agent is told at the start of a session while the copy lags, else `""`."""
    if not repo_root:
        return ""
    verdict = copy_state(repo_root)
    if not verdict.stops:
        return ""
    closing = ("Run the refresh now, before other work." if verdict.actor == AGENT
               else "Tell the user now.")
    return ("[Along] " + verdict.message() + "\nUntil then 'along start', 'along wrap', "
            "'along issue done' and 'along version-bump' refuse here. " + closing)


def describe_install() -> Dict[str, object]:
    """What doctor shows about the installed copy."""
    record = install_record()
    if not record:
        return {"source_state": NOT_INSTALLED, "copy": _copy_dir()}
    source_root = _source_root(record)
    if not source_root:
        state = SOURCE_NOT_FOUND
    else:
        state = COPY_CURRENT if _copy_matches(record, source_root) else COPY_BEHIND
    return {
        "copy": _copy_dir(),
        "version": str(record.get("version") or ""),
        "source": str(record.get("source") or ""),
        "commit": str(record.get("source_commit") or ""),
        "dirty": bool(record.get("source_dirty")),
        "source_state": state,
        "remedy": _refresh_command(source_root) if state == COPY_BEHIND else "",
        "files": dict(record.get("files") or {}),
        "homes": dict(record.get("homes") or {}),
    }


def linked_skills() -> List[str]:
    """Installed entries that are links into a checkout (`-Symlink` installs), one line per
    folder that holds them: `<folder> (N linked) -> <where they point>`."""
    groups: Dict[tuple, int] = {}
    for path, digest in sorted((install_record().get("files") or {}).items()):
        if digest == "symlink" and os.path.lexists(path):
            target = os.path.dirname(os.path.realpath(path)).replace(os.sep, "/")
            key = (os.path.dirname(path), target)
            groups[key] = groups.get(key, 0) + 1
    return [f"{folder} ({count} linked) -> {target}"
            for (folder, target), count in sorted(groups.items())]


#: Engine scripts git is told to run by absolute path: the merge driver and the git hooks.
_REGISTERED_SCRIPT = re.compile(r'"?([^"\s]*along_(?:merge_driver|exec)\.py)"?')


def foreign_registrations(repo_root: str) -> List[str]:
    """Merge drivers and git hooks of `repo_root` that start an engine other than the
    installed copy (for example the checkout's own `scripts/`), as `where: path`."""
    if not install_record():
        return []
    copy_dir = _copy_dir()
    found = []
    drivers = _git_value(repo_root, ["config", "--get-regexp", r"^merge\..*\.driver$"])
    sources = [(line.split(" ", 1)[0], line) for line in drivers.splitlines()]
    hooks_dir = _git_value(repo_root, ["rev-parse", "--git-path", "hooks"])
    if hooks_dir:
        hooks_dir = os.path.join(repo_root, hooks_dir)
        for name in sorted(os.listdir(hooks_dir)) if os.path.isdir(hooks_dir) else []:
            try:
                sources.append((f"git hook {name}", textio.read_text(os.path.join(hooks_dir, name))))
            except (OSError, UnicodeDecodeError):
                continue
    for where, text in sources:
        for script in _REGISTERED_SCRIPT.findall(text):
            if os.path.isabs(script) and not install.under(script, copy_dir):
                found.append(f"{where}: {script}")
    return sorted(set(found))


# -- engine against repository ----------------------------------------------------

def read_layout_revision(state_dir: Optional[str]) -> Optional[int]:
    """The layout revision a migration recorded in `state_dir`, or None."""
    if not state_dir:
        return None
    path = os.path.join(state_dir, migration.LAYOUT_FILENAME)
    if not os.path.isfile(path):
        return None
    try:
        text = textio.read_text(path).strip()
    except (OSError, UnicodeDecodeError):
        return None
    return int(text) if text.isdigit() and int(text) > 0 else None


def repo_fit(state_dir: Optional[str]) -> Verdict:
    """Whether this engine may write the repository whose state is in `state_dir`."""
    if not state_dir or not os.path.isdir(state_dir):
        return _PASS
    recorded = migration.read_state(state_dir) or ""
    parsed = semver.parse(recorded)
    known = parsed != (0, 0, 0)
    current = version.CURRENT_PROTOCOL_VERSION
    lowest = version.MIN_SUPPORTED_PROTOCOL_VERSION
    if known and parsed > semver.parse(current):
        return Verdict(
            REPO_NEWER, stops=True, actor=USER,
            detail=(f"This repository is at Along protocol v{recorded}; the engine in use "
                    f"implements v{current} (supported range [{lowest}, {current}]). "
                    "An older engine must not write a newer repository."),
            remedy=_refresh_command(_source_root(install_record())),
        )
    revision = read_layout_revision(state_dir)
    if revision is not None and revision > migration.MIGRATION_REVISION:
        return Verdict(
            LAYOUT_NEWER, stops=True, actor=USER,
            detail=(f"This repository's layout is at revision {revision}; the engine in use "
                    f"knows revision {migration.MIGRATION_REVISION} (protocol v{current}). "
                    "An older engine must not write a newer layout."),
            remedy=_refresh_command(_source_root(install_record())),
        )
    if known and parsed < semver.parse(lowest):
        return Verdict(
            REPO_TOO_OLD, stops=True,
            detail=(f"This repository is at Along protocol v{recorded}, below the range the "
                    f"engine supports [{lowest}, {current}]."),
            remedy="along update   (or: along migrate --apply)",
        )
    return _PASS


def context_fit(repo_root: Optional[str]) -> Verdict:
    """`repo_fit` for the Along context that `repo_root` owns; a folder without one passes."""
    if not repo_root:
        return _PASS
    return repo_fit(repo.context_state_dir(repo_root))


# -- which commands a stop lets through ---------------------------------------------

_HELP_FLAGS = frozenset({"-h", "--help", "--version", "-V"})

#: Commands that only read, whatever their arguments (flags in `_WRITE_FLAGS` excepted).
_READ_ONLY_COMMANDS = frozenset({
    "status", "doctor", "help", "lint", "budget", "context-budget", "transcript", "permissions",
    "kb-search", "kbsearch", "brief", "conflict-check", "conflictcheck",
    # Reports only; `--write` (a flag in `_WRITE_FLAGS`) is what makes it rewrite files.
    "sanitize", "typography",
    "graph-check", "graphcheck", "graph-impact", "graphimpact", "graph-arch", "grapharch",
    # The project's own scripts: they build and test the code, not Along's state.
    "build", "test", "dev", "debug",
})

#: Read-only subcommands of commands that otherwise change state.
_READ_ONLY_SUBCOMMANDS = {
    "issue": frozenset({"show", "list", "find"}),
    "plan": frozenset({"status"}),
    "milestone": frozenset({"list", "show"}),
    "milestones": frozenset({"list", "show"}),
    "decision": frozenset({"list", "show"}),
    "gates": frozenset({"stats", "denials"}),
    "config": frozenset({"show"}),
    "scratch": frozenset({"state"}),
    "session": frozenset({"bindings"}),
    "worktree": frozenset({"list", "status"}),
    "question": frozenset({"list", "show"}),
    "kb": frozenset({"search"}),
    "graph": frozenset({"check", "impact", "arch", "architecture"}),
    "git": frozenset({"status"}),
    "rules": frozenset({"list"}),
    "telemetry": frozenset({"status"}),
    # The hook entry point judges a repository itself (`hooks.engine`), event by event.
    "hook": frozenset({"verify", "run", "eval", "attribution"}),
    "hooks": frozenset({"verify", "run", "eval", "attribution"}),
}

#: Flags that turn a reading command into a writing one.
_WRITE_FLAGS = frozenset({"--fix", "--write", "--apply"})

#: The commands that bring an old repository into the supported range.
_MIGRATION_COMMANDS = frozenset({"update", "migrate"})


def is_read_only(argv: Sequence[str]) -> bool:
    """True for a command line (`along` removed) that changes no state.

    The list names what reads; a command it does not know is treated as changing state.
    """
    words = [str(word) for word in argv]
    if not words:
        return False
    if any(word in _HELP_FLAGS for word in words):
        return True
    if any(word in _WRITE_FLAGS for word in words):
        return False
    command = words[0]
    if command in _READ_ONLY_COMMANDS:
        return True
    allowed = _READ_ONLY_SUBCOMMANDS.get(command)
    return bool(allowed) and len(words) > 1 and words[1] in allowed


def is_migration_command(argv: Sequence[str]) -> bool:
    return bool(argv) and str(argv[0]) in _MIGRATION_COMMANDS


def require_fit(repo_root: Optional[str], argv: Sequence[str]) -> None:
    """Refuse a state-changing command on a repository this engine does not fit.

    Called by the router before it dispatches and by the state-changing tool scripts at
    their top. Below the supported range the migration commands still run: they are the fix.
    """
    if is_read_only(argv):
        return
    verdict = context_fit(repo_root)
    if not verdict.stops:
        return
    if verdict.state == REPO_TOO_OLD and is_migration_command(argv):
        return
    raise ValidationError(verdict.message(), exit_code=2)


def guard_script(repo_root: Optional[str], command: str) -> Optional[int]:
    """`require_fit` for a tool script started directly: print the refusal and return its exit
    code, or None when the script may go on."""
    try:
        require_fit(repo_root, [command])
        require_own_copy(repo_root, [command])
    except ValidationError as exc:
        sys.stderr.write(f"[Error] {exc.message}\n")
        return exc.exit_code
    return None


def require_own_copy(repo_root: Optional[str], argv: Sequence[str]) -> None:
    """Refuse a state-changing command from a tree engine on its own repository while the
    installed copy is different code."""
    if not repo_root or is_read_only(argv):
        return
    verdict = tree_engine_on_own_repo(repo_root)
    if verdict.stops:
        raise ValidationError(verdict.message(), exit_code=2)
