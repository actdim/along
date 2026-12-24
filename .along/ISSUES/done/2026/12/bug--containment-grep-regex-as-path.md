---
protocol: along
protocol_version: "4.9.1"
slug: containment-grep-regex-as-path
type: bug
status: done
completed: 2026-12-18
priority: high
created: 2026-12-17
updated: 2026-12-18
agent: claude-code
tags: [gates, containment, hooks, windows]
blocked_by: []
related: [feat--multi-root-workspace-and-containment, debt--external-runtime-inspection-gaps]
plan_status: approved
---

# workspace-containment reads a Grep regex pattern as a path

## Problem
`scripts/alongkit/hooks/containment.py::touched_paths()` (around lines 464-468) treats the `pattern` /
`Pattern` argument of every tool in `SEARCH_TOOLS` as a glob and passes it to `_glob_base()`. That is
correct for Glob, where `pattern` is a path glob. For Grep, `pattern` is a regular expression over file
contents, not a path.

On Windows, a regex that starts with a backslash is read by `os.path.isabs()` as a root-relative path.
Observed on 2026-12-17: Grep with `path` = `<repo>\.along\ISSUES` (inside the workspace) and `pattern` =
a regex starting with an escaped dot (`.along/.env|along-home|.env` with a leading backslash) was denied:
`Read outside the allowed scope: 'd:\.along\.env|along-home|\.env'`. The default scope (the whole
repository) already allowed the real search path; the denial is a false positive. Any Grep regex that
starts with `\`, `/` or a drive letter is affected, and the error message sends the user to declare
`read_roots` for a path that does not exist.

## Requirements
- REQ-1: The containment gate MUST NOT derive a path from the content-regex `pattern` of a Grep-style search tool; it MUST check only the search path arguments (`path`, `glob` base when absolute).
- REQ-2: The containment gate MUST keep deriving the base directory from `pattern` for path-glob tools (Glob), so an absolute glob outside the workspace is still denied.
- REQ-3: The adapter normalization MUST distinguish path-glob search tools from content-search tools per runtime (Claude `Grep`/`Glob`, Codex, OpenCode, Antigravity equivalents), with the mapping in one table.

## Acceptance Criteria
- [x] Test: Grep with an in-workspace `path` and a regex starting with a backslash is allowed on Windows and POSIX.
- [x] Test: Glob with an absolute pattern outside the workspace is still denied.
- [x] Test: Grep with an out-of-workspace `path` is still denied.
- [x] Automated tests passing
