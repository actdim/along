#!/usr/bin/env python3
"""
alongkit.hooks.headswitch - Hold shell commands that move HEAD of a shared checkout.

Several agents can work in one checkout. A `git checkout -b <name>` run by one of them moves
every other agent to that branch without telling them; their commits then land there
instead of on the branch they started from. [feat--shared-checkout-branch-guard]

Held, segment by segment (`shellparse.split_segments`), when the command runs in a checkout
inside the workspace that is not a linked worktree:

- `git switch ...` (any form except a switch to the current branch);
- `git checkout -b|-B|--orphan <name>`, `git checkout --detach`, `git checkout -`;
- `git checkout <ref>` when `<ref>` resolves to a commit, no pathspec follows and it is not
  the current branch or `HEAD`;
- `git branch -m|-M <new>` and `git branch -m|-M <current> <new>` (renames the current branch);
- `git bisect start`; `gh pr checkout <n>`.

Passed: file restores (`git checkout [<ref>] -- <paths>`, `git checkout <ref> <path>...`,
`git checkout -p`, `git restore`), `git checkout <name>` that is no commit (a path), read-only
`git branch` forms, `git branch <name>` (creates without switching), `git worktree add`, and
any command run inside a linked worktree (its own checkout) or outside the workspace.

`cd` / `Set-Location` between segments, `git -C <dir>` and `bash -c` / `pwsh -Command` /
`cmd /c` wrappers are followed. A segment that cannot be parsed is held when it names one of
the forms above.
"""

from __future__ import annotations

import os
import re
from typing import List, Optional, Sequence, Tuple

from .. import proc, repo
from . import shellparse

_MAX_DEPTH = 3

#: Crude match used only when a command cannot be split into words.
_UNPARSED_RE = re.compile(r"\b(?:git(?:\.exe)?\b.*\b(?:checkout|switch|bisect)\b|gh(?:\.exe)?\s+pr\s+checkout\b)",
                          re.IGNORECASE | re.DOTALL)

_CHECKOUT_CREATE = frozenset({"-b", "-B", "--orphan"})
_SWITCH_CREATE = frozenset({"-c", "-C", "--create", "--force-create", "--orphan"})
_BRANCH_MOVE = frozenset({"-m", "-M", "--move"})
_SWITCH_VALUE_OPTS = frozenset({"--conflict"})


def _git_output(cwd: str, *args: str) -> Optional[str]:
    """stdout of `git <args>` in `cwd`, None when git fails or `cwd` is unusable."""
    try:
        result = proc.run_capture(["git", *args], cwd=cwd, check=False)
    except (OSError, ValueError):
        return None
    return result.stdout if result.ok else None


def _checkout_of(cwd: str, repo_root: str) -> Optional[Tuple[str, str]]:
    """(toplevel, current branch) of the shared checkout `cwd` is in, or None when it is not
    one: not a git work tree, a linked worktree, or outside the workspace."""
    if not cwd or not os.path.isdir(cwd):
        return None
    out = _git_output(cwd, "rev-parse", "--show-toplevel", "--git-dir", "--git-common-dir")
    lines = [ln.strip() for ln in (out or "").splitlines() if ln.strip()]
    if len(lines) < 3:
        return None
    top, git_dir, common_dir = lines[0], lines[1], lines[2]
    if not repo._same_path(os.path.join(cwd, git_dir), os.path.join(cwd, common_dir)):
        return None
    root = os.path.realpath(repo_root) if repo_root else ""
    if not root or not repo.is_within(os.path.realpath(top), root):
        return None
    branch = (_git_output(cwd, "symbolic-ref", "--short", "-q", "HEAD") or "").strip()
    if not branch:
        sha = (_git_output(cwd, "rev-parse", "--short", "HEAD") or "").strip()
        branch = f"detached HEAD {sha}".strip()
    return top, branch


def _is_commit(cwd: str, ref: str) -> bool:
    return _git_output(cwd, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}") is not None


def _short_clusters(arg: str) -> str:
    return arg[1:] if arg.startswith("-") and not arg.startswith("--") and len(arg) > 1 else ""


def _checkout_target(args: Sequence[str], cwd: str, current: str) -> Optional[str]:
    """Target description when `git checkout <args>` moves HEAD, else None."""
    positional: List[str] = []
    create: Optional[str] = None
    detach = False
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--":
            return f"new branch '{create}'" if create else None
        if arg in _CHECKOUT_CREATE:
            create = args[i + 1] if i + 1 < len(args) else "<unnamed>"
            i += 2
            continue
        if arg.startswith("--orphan="):
            create = arg.split("=", 1)[1]
        elif arg == "--detach":
            detach = True
        elif arg in ("-p", "--patch") or arg.startswith("--pathspec-from-file"):
            if not create:
                return None
        elif arg.startswith("--"):
            pass
        elif arg == "-":
            positional.append(arg)
        elif arg.startswith("-"):
            letters = _short_clusters(arg)
            for idx, ch in enumerate(letters):
                if ch in ("b", "B"):
                    rest = letters[idx + 1:]
                    if rest:
                        create = rest
                    else:
                        create = args[i + 1] if i + 1 < len(args) else "<unnamed>"
                        i += 1
                    break
                if ch == "p" and not create:
                    return None
        else:
            positional.append(arg)
        i += 1
    if create:
        return f"new branch '{create}'"
    if not positional:
        return "a detached HEAD" if detach else None
    first = positional[0]
    if first == "-":
        return "the previous branch ('-')"
    if shellparse.SUBSTITUTION in first:
        return f"'{first}' (a command substitution, unknown before the command runs)"
    if len(positional) > 1:
        return None
    if not _is_commit(cwd, first):
        return None
    if first in (current, "HEAD") and not detach:
        return None
    return f"'{first}'" + (" (detached)" if detach else "")


def _switch_target(args: Sequence[str], current: str) -> Optional[str]:
    """Target description when `git switch <args>` moves HEAD, else None."""
    if any(a in ("-h", "--help") for a in args):
        return None
    positional: List[str] = []
    create: Optional[str] = None
    detach = False
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in _SWITCH_CREATE:
            create = args[i + 1] if i + 1 < len(args) else "<unnamed>"
            i += 2
            continue
        if any(arg.startswith(f"{opt}=") for opt in _SWITCH_CREATE if opt.startswith("--")):
            create = arg.split("=", 1)[1]
        elif arg in ("-d", "--detach"):
            detach = True
        elif arg in _SWITCH_VALUE_OPTS:
            i += 1
        elif arg == "-" or not arg.startswith("-"):
            positional.append(arg)
        i += 1
    if create:
        return f"new branch '{create}'"
    if not positional:
        return "a detached HEAD" if detach else None
    first = positional[0]
    if first == "-":
        return "the previous branch ('-')"
    if first == current and not detach:
        return None
    return f"'{first}'" + (" (detached)" if detach else "")


def _branch_rename_target(args: Sequence[str], current: str) -> Optional[str]:
    """Target description when `git branch <args>` renames the current branch, else None."""
    if not any(a in _BRANCH_MOVE for a in args):
        return None
    positional = [a for a in args if not a.startswith("-")]
    if len(positional) == 1:
        return f"'{positional[0]}' (renames the current branch)"
    if len(positional) >= 2 and positional[0] == current:
        return f"'{positional[1]}' (renames the current branch)"
    return None


def _segment_problem(words: List[str], cwd: str, repo_root: str, seg: str) -> Optional[str]:
    exe = os.path.basename(words[0]).lower()
    if exe.endswith(".exe"):
        exe = exe[:-4]
    if exe == "gh":
        if len(words) >= 3 and words[1] == "pr" and words[2] == "checkout":
            checkout = _checkout_of(cwd, repo_root)
            if checkout:
                return _message(seg, checkout, f"the branch of pull request {words[3] if len(words) > 3 else ''}".strip())
        return None
    if exe != "git":
        return None
    git_cwd, sub = shellparse.git_subcommand(words, cwd)
    if not sub or sub[0] not in ("checkout", "switch", "branch", "bisect"):
        return None
    name, args = sub[0], sub[1:]
    if name == "bisect" and (not args or args[0] != "start"):
        return None
    checkout = _checkout_of(git_cwd, repo_root)
    if not checkout:
        return None
    current = checkout[1]
    if name == "checkout":
        target = _checkout_target(args, git_cwd, current)
    elif name == "switch":
        target = _switch_target(args, current)
    elif name == "branch":
        target = _branch_rename_target(args, current)
    else:
        target = "a detached HEAD (bisect)"
    return _message(seg, checkout, target) if target else None


def _message(seg: str, checkout: Tuple[str, str], target: str) -> str:
    top, current = checkout
    return (f"HEAD SWITCH [gate: head-switch-protection]: '{seg[:120]}' moves the checkout {top} "
            f"from '{current}' to {target}. Other agents may share this checkout; their work would "
            "follow the switch. Fix: commit on the current branch, or use 'along worktree create <slug>' "
            "for branch work; switch only when the user asks.")


def _unwrap(words: List[str]) -> Tuple[int, str]:
    """(index of the executable word, executable name) after shell keywords and VAR=value."""
    from .predicates import _ENV_ASSIGNMENT_RE, _SHELL_LEAD_KEYWORDS
    idx = 0
    while idx < len(words) and (words[idx].lower() in _SHELL_LEAD_KEYWORDS or _ENV_ASSIGNMENT_RE.match(words[idx])):
        idx += 1
    if idx >= len(words):
        return idx, ""
    exe = os.path.basename(words[idx]).lower()
    return idx, exe[:-4] if exe.endswith(".exe") else exe


def find_problem(command: str, cwd: str, repo_root: str, _depth: int = 0) -> Optional[str]:
    """One-line reason the command is held, or None when it moves no shared HEAD."""
    if not command or _depth >= _MAX_DEPTH:
        return None
    from .predicates import _CD_COMMANDS, _SHELL_WRAPPER_NAMES, _extract_nested_shell_script
    segments = shellparse.split_segments(command)
    if segments is None:
        if _UNPARSED_RE.search(command) and _checkout_of(cwd, repo_root):
            return (f"HEAD SWITCH [gate: head-switch-protection]: '{command[:120]}' cannot be parsed and may "
                    "switch the branch of a shared checkout. Fix: write the command without unbalanced quotes, "
                    "or use 'along worktree create <slug>' for branch work.")
        return None
    cur_cwd = cwd
    for seg in segments:
        words = shellparse.words(seg)
        if words is None:
            if _UNPARSED_RE.search(seg) and _checkout_of(cur_cwd, repo_root):
                return (f"HEAD SWITCH [gate: head-switch-protection]: '{seg[:120]}' cannot be parsed and may "
                        "switch the branch of a shared checkout. Fix: quote it plainly, or use "
                        "'along worktree create <slug>' for branch work.")
            continue
        if not words:
            continue
        if words[0].lower() in _CD_COMMANDS:
            target_arg = next((a for a in words[1:] if not a.startswith("-") and a.lower() != "/d"), None)
            if target_arg:
                expanded = os.path.expanduser(target_arg)
                cur_cwd = os.path.normpath(os.path.join(cur_cwd, expanded)) if cur_cwd else os.path.normpath(expanded)
            continue
        idx, exe = _unwrap(words)
        if not exe:
            continue
        if exe in _SHELL_WRAPPER_NAMES:
            nested = _extract_nested_shell_script(exe, words[idx + 1:])
            if nested:
                found = find_problem(nested, cur_cwd, repo_root, _depth + 1)
                if found:
                    return found
            continue
        found = _segment_problem(words[idx:], cur_cwd, repo_root, seg)
        if found:
            return found
    return None


__all__: Sequence[str] = ("find_problem",)
