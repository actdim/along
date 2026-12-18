#!/usr/bin/env python3
"""
alongkit.searchtools - Single classification table for search tools (stdlib-only).

Shared between `alongkit.hookpreflight` (which runs before `bootstrap.ensure_deps()`
and must not import `alongkit.hooks` or `ruamel.yaml`) and
`alongkit.hooks.adapters.normalize` (which re-exports these constants for adapters
and `containment`).
"""

from __future__ import annotations

if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along --help   (or: python scripts/along_exec.py --help)"
    )

from typing import FrozenSet, Tuple

#: Content search: `pattern` is a regex over file contents, never a path.
CONTENT_SEARCH_TOOLS: Tuple[str, ...] = ("grep_search", "grep")
#: Path-glob search: `pattern` is a path glob; an absolute one names a directory.
PATH_SEARCH_TOOLS: Tuple[str, ...] = ("find_by_name", "find_files", "file_search")
SEARCH_TOOLS: Tuple[str, ...] = CONTENT_SEARCH_TOOLS + PATH_SEARCH_TOOLS
#: Raw runtime names of path-glob search tools, for hookpreflight (runs before any adapter).
#: Keep in step with the TOOL_NAME_MAP of each adapter (claude, codex, generic, antigravity, pi, dsh).
RAW_PATH_GLOB_SEARCH_TOOLS: FrozenSet[str] = frozenset({
    "Glob", "glob", "find_by_name", "find_files", "file_search",
    "FindFiles", "FileSearch", "glob_file_search", "find",
})

__all__ = (
    "CONTENT_SEARCH_TOOLS",
    "PATH_SEARCH_TOOLS",
    "SEARCH_TOOLS",
    "RAW_PATH_GLOB_SEARCH_TOOLS",
)
