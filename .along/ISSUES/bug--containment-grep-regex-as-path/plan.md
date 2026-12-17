# Plan: workspace-containment stops reading a content-search regex as a path

Execution Mode: Role-Based
Order: 3
Depends on: none
Touches: scripts/alongkit/hooks/adapters/normalize.py, scripts/alongkit/hooks/containment.py, scripts/alongkit/hookpreflight.py, tests/test_workspace_containment.py, tests/test_hook_activation.py

## Problem & Root Cause (verified in code)

- `containment.touched_paths()` (~lines 426-469) adds a `read` path for every tool in `SEARCH_TOOLS` from
  `pattern` / `Pattern` through `_glob_base()` (~lines 416-423). `_glob_base()` returns a path whenever
  `os.path.isabs(os.path.expanduser(pattern))` is true. On Windows a string starting with `\` is absolute
  (root-relative), so the Grep regex `\.along\.env|along-home|\.env` became `d:\.along\.env|along-home|\.env`, and
  `check_workspace_containment()` (`predicates.py` ~lines 2742-2779) asked for `read_roots` for a path that does
  not exist. Any regex starting with `\`, `/` or `X:` is affected (POSIX: a regex starting with `/`).
- `SEARCH_TOOLS` (`adapters/normalize.py` line 90) mixes two kinds of tools under one tuple:
  content search `grep_search`, `grep` (pattern = regex over file contents) and path-glob search `find_by_name`,
  `find_files`, `file_search` (pattern = path glob). The adapters already map runtime names onto exactly these
  canonical names (one place per runtime): Claude `Grep -> grep_search`, `Glob -> find_by_name`
  (`adapters/claude.py` ~lines 42-43); Codex `Grep/GrepSearch/grep -> grep_search`, `Glob -> find_by_name`,
  `FindFiles -> find_files`, `FileSearch -> file_search` (`codex.py` ~lines 67-76); generic/OpenCode
  `grep/ripgrep/codebase_search -> grep_search`, `glob/Glob -> find_by_name`, `glob_file_search -> file_search`
  (`generic.py` ~lines 45-74; `opencode.py` subclasses it); Antigravity `grep_search`, `find_by_name`
  (`antigravity.py` ~lines 31-32); dsh the same (`dsh.py`). So the one table REQ-3 asks for is the canonical split
  in `normalize.py`; no adapter map changes.
- The same mix exists in `hookpreflight.py` (`_SEARCH_TOOLS` ~lines 61-64, used by `is_workspace_read()` ~lines
  163-166): a leading-backslash Grep regex disables the preflight fast path (not a denial, a slower path). It works on
  raw runtime names (`Grep`, `Glob`) because it runs before any adapter.

## Design / Decisions

- D1. `normalize.py` gets the single classification table (REQ-3):
  `CONTENT_SEARCH_TOOLS = ("grep_search", "grep")`, `PATH_SEARCH_TOOLS = ("find_by_name", "find_files", "file_search")`,
  and `SEARCH_TOOLS = CONTENT_SEARCH_TOOLS + PATH_SEARCH_TOOLS` (same members and order as today, so
  `CANONICAL_TOOLS`, gate `tools:` lists in `default_gates.yaml` and `tests/test_hook_manifest_coverage.py` keep
  working). A raw-name map for the preflight, `RAW_PATH_GLOB_SEARCH_TOOLS = frozenset({"Glob", "find_by_name",
  "find_files", "file_search", "glob", "FindFiles", "FileSearch", "glob_file_search"})`, lives next to it with a
  comment pointing at the adapter maps; a test asserts every raw name in it maps to a `PATH_SEARCH_TOOLS` member
  through the adapters.
- D2. Content-search tools: `pattern` / `Pattern` / `Query` are never read as paths (REQ-1). Their search path is
  already checked through `PATH_ARG_KEYS` (`path`, `SearchPath`, `SearchDirectory`, ...). Their file filter
  (`glob` / `Includes`) is checked through `_glob_base()` only when it is an absolute glob (REQ-1 "glob base when
  absolute"); a relative filter such as `*.py` adds nothing.
- D3. Path-glob tools keep today's behaviour: `pattern` / `Pattern` through `_glob_base()` (REQ-2).
- D4. Scope boundary: this plan changes only the search branch of `touched_paths()` (~lines 464-468) and the preflight
  search check. The shell branch of `touched_paths()` (~lines 432-444) and the denial hint in
  `check_workspace_containment()` belong to `debt--external-runtime-inspection-gaps` (Order 15, run_command
  containment and cache-path hints); they are not edited here.

## Steps

### Step 1: Split the search tools in the canonical table
**Files**: scripts/alongkit/hooks/adapters/normalize.py
- Add `CONTENT_SEARCH_TOOLS`, `PATH_SEARCH_TOOLS`, redefine `SEARCH_TOOLS` as their concatenation (D1), add
  `RAW_PATH_GLOB_SEARCH_TOOLS`. Docstring line: "pattern of a content search is a regex, never a path".

### Step 2: Containment reads paths only from path arguments
**Files**: scripts/alongkit/hooks/containment.py
- Import the new tuples. In `touched_paths()` replace the block at ~lines 464-468:
  - `tool in PATH_SEARCH_TOOLS`: unchanged loop over `("pattern", "Pattern")` with `_glob_base()`.
  - `tool in CONTENT_SEARCH_TOOLS`: loop over `("glob", "Glob", "Includes")`; for a list value (Antigravity
    `Includes` may be a list) check each string; add `("read", base)` only when `_glob_base()` returns one.
- Fix the existing dedupe slip on the way: the glob-base branch checks `base not in seen` but never adds it; add it.

### Step 3: Preflight uses the same split
**Files**: scripts/alongkit/hookpreflight.py
- Replace `_SEARCH_TOOLS` with an import of `RAW_PATH_GLOB_SEARCH_TOOLS` from `alongkit.hooks.adapters.normalize`
  (that module imports only `..models` and the standard library; verify the preflight import time stays flat with
  `python -X importtime` once). In `is_workspace_read()` apply the absolute-pattern bail-out only to those tools;
  for content-search tools check an absolute `glob` the same way.

### Step 4: Tests
**Files**: tests/test_workspace_containment.py, tests/test_hook_activation.py
- `test_grep_regex_with_leading_backslash_is_not_a_path`: `grep_search` with in-workspace `path` and
  `pattern` = backslash-dot regex (built with `chr(92)` to keep the source ASCII and unambiguous) -> allowed; run on
  every OS (on POSIX also a pattern starting with `/`) (acceptance 1).
- `test_grep_absolute_glob_filter_outside_is_checked`: `grep_search` with `glob` = absolute sibling glob -> ASK.
- Keep `test_search_tools_checked` as is: Glob with an absolute outside pattern still asks/denies (acceptance 2),
  Grep with an outside `path` still asks (acceptance 3).
- Through the Claude adapter end to end: raw `Grep` payload with the incident shape (path inside, regex starting
  with a backslash) -> engine allows.
- `test_search_tool_split_covers_adapters`: every adapter `TOOL_NAME_MAP` value that is in `SEARCH_TOOLS` is in
  exactly one of the two tuples; every raw name in `RAW_PATH_GLOB_SEARCH_TOOLS` maps to `PATH_SEARCH_TOOLS` in at
  least one adapter.
- Preflight: `is_workspace_read()` returns True for the incident Grep payload inside the workspace.

## Verification Plan

- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_workspace_containment.py tests/test_hook_activation.py tests/test_hook_manifest_coverage.py tests/test_hooks_tool_coverage.py tests/test_opencode_runtime.py -q`
- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_hooks_claude.py tests/test_hooks_codex.py tests/test_hooks_generic.py tests/test_hooks_dsh.py tests/test_hooks_pi.py -q`
- Full suite before wrap.

## Requirement -> Step map

- REQ-1 -> Step 2 (content-search branch), Step 4 tests 1, 2, 4.
- REQ-2 -> Step 2 (path-glob branch unchanged), Step 4 existing `test_search_tools_checked`.
- REQ-3 -> Step 1 (one table), Step 3 (preflight uses it), Step 4 split-coverage test.

## Risks & Edge Cases

- A runtime that sends a path glob under a content-search name would lose the pattern check; none of the mapped
  adapters does (Step 4 coverage test guards the maps).
- Antigravity `grep_search` argument names (`SearchPath`, `Query`, `Includes`) are taken from the existing
  `PATH_ARG_KEYS`; `Query` is a regex and is deliberately not read.
- Order 15 will extend the shell branch of `touched_paths()`; the two edits are in different branches of the same
  function and merge cleanly in either order.

## Open questions for the operator

- None blocking. Default taken: preflight imports the shared table rather than keeping its own copy.
