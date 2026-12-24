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
  "find_files", "file_search", "glob", "FindFiles", "FileSearch", "glob_file_search", "find"})`
  (`"find"` = Pi's path-glob tool, `adapters/pi.py` line 42, added in the 2026-12-18 audit), lives next to it with a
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
- At line 90 (today: `SEARCH_TOOLS: Tuple[str, ...] = ("grep_search", "grep", "find_by_name", "find_files",
  "file_search")`) write:
  ```python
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
  ```
  `CANONICAL_TOOLS` (line 104) is unchanged (it already uses `SEARCH_TOOLS`).

### Step 2: Containment reads paths only from path arguments
**Files**: scripts/alongkit/hooks/containment.py
- Line 47: `from .adapters.normalize import CONTENT_SEARCH_TOOLS, PATH_SEARCH_TOOLS, SEARCH_TOOLS, SHELL_TOOLS,
  WRITE_TOOLS`. `_glob_base()` (line 416) is unchanged. In `touched_paths()` (line 426) replace the block at lines
  464-468 (`if tool in SEARCH_TOOLS: for key in ("pattern", "Pattern"): ...`) with:
  ```python
  if tool in PATH_SEARCH_TOOLS:
      globs = [args.get("pattern"), args.get("Pattern")]
  elif tool in CONTENT_SEARCH_TOOLS:
      globs = []
      for key in ("glob", "Glob", "Includes"):
          value = args.get(key)
          globs.extend(value if isinstance(value, (list, tuple)) else [value])
  else:
      globs = []
  for raw in globs:
      if not isinstance(raw, str):
          continue
      base = _glob_base(raw)
      if base and base not in seen:
          seen.add(base)
          out.append(("read", base))
  ```
  This also fixes the existing dedupe slip (the old branch checked `base not in seen` but never added it).
  `pattern`, `Pattern` and `Query` of a content-search tool are never read.

### Step 3: Preflight uses the same split
**Files**: scripts/alongkit/hookpreflight.py
- Delete `_SEARCH_TOOLS` (lines 61-64) and add
  `from .hooks.adapters.normalize import RAW_PATH_GLOB_SEARCH_TOOLS` next to `from . import repo` (line 33).
  Import cost measured 2026-12-18: importing `alongkit.hooks.adapters.normalize` runs `alongkit/hooks/__init__.py`
  (engine, gates, all adapters) and adds about 14 ms cumulative on top of about 150 ms for `alongkit.hookpreflight`;
  accepted (see Decisions taken). Re-measure once with
  `python -X importtime -c "import alongkit.hookpreflight"` from `scripts/` and note the number in the wrap summary.
- In `is_workspace_read()` (line 158) replace the block at lines 163-166 with:
  ```python
  if name in RAW_PATH_GLOB_SEARCH_TOOLS:
      pattern = str(args.get("pattern") or args.get("Pattern") or "")
      if pattern and os.path.isabs(os.path.expanduser(pattern)):
          return False
  else:
      for key in ("glob", "Glob"):
          flt = str(args.get(key) or "")
          if flt and os.path.isabs(os.path.expanduser(flt)):
              return False
  ```
  (`READ_TOOLS` membership is checked first, line 161, so the `else` only sees read/search tools.)

### Step 4: Tests
**Files**: tests/test_workspace_containment.py, tests/test_hook_activation.py
Fixture: `_ContainmentFixture` (tests/test_workspace_containment.py line 55): temp `base` with `ws`, `home`, `tmp`,
`sibling` dirs, `HOME`/`USERPROFILE` patched to the temp home, `tempfile.gettempdir` patched; gate called through
`self.run_gate(tool, args)` (`check_workspace_containment(_wc_event(...), repo_root=self.ws)`). Never the real home.
The regex in every test is built as `chr(92) + ".along" + chr(92) + ".env|along-home|" + chr(92) + ".env"` (ASCII
source, the exact incident shape).
- In class `TestReadWriteAsymmetry` (line 158), next to `test_search_tools_checked` (line 173):
  - `test_grep_regex_with_leading_backslash_is_not_a_path` (acceptance 1): `self.run_gate("grep_search",
    {"path": self.ws, "pattern": regex})` returns `None` (allowed); same with `"/etc|foo"` as pattern (leading `/`)
    and with `"C:" + chr(92) + "x"`; also `containment.touched_paths(_wc_event("grep_search", {"path": self.ws,
    "pattern": regex}))` equals `[("read", self.ws)]`. Runs on every OS (no skip).
  - `test_grep_absolute_glob_filter_outside_is_checked`: `self.run_gate("grep_search", {"path": self.ws,
    "pattern": "TODO", "glob": self.sibling.replace(os.sep, "/") + "/**/*.py"})` -> `res.decision ==
    GateDecision.ASK`; with `"glob": "*.py"` -> `None`; with `"Includes": [self.sibling + "/*.py"]` (list) -> ASK.
  - `test_glob_base_is_deduplicated`: `touched_paths(_wc_event("find_by_name", {"path": self.sibling, "pattern":
    self.sibling}))` has exactly one entry for `self.sibling`.
  - Keep `test_search_tools_checked` unchanged: Glob with an absolute outside pattern still ASKs (acceptance 2), Grep
    with an outside `path` still ASKs (acceptance 3). Autonomous DENY for the same is covered by
    `test_sibling_read_denied_when_autonomous`.
  - `test_claude_grep_incident_payload_allowed`: `event = ClaudeCodeAdapter().parse(json.dumps({"hook_event_name":
    "PreToolUse", "tool_name": "Grep", "cwd": self.ws, "tool_input": {"path": self.ws, "pattern": regex}}))`;
    assert `event.tool_name == "grep_search"` and `check_workspace_containment(event, repo_root=self.ws)` is `None`.
  - `test_search_tool_split_covers_adapters`: for each of `claude.TOOL_NAME_MAP`, `codex.TOOL_NAME_MAP`,
    `generic.TOOL_NAME_MAP`, `antigravity.TOOL_NAME_MAP`, `pi.TOOL_NAME_MAP`, `dsh.DSH_TOOL_NAME_MAP`: every value in
    `SEARCH_TOOLS` is in exactly one of `CONTENT_SEARCH_TOOLS` / `PATH_SEARCH_TOOLS`; every name in
    `RAW_PATH_GLOB_SEARCH_TOOLS` is either itself in `PATH_SEARCH_TOOLS` or maps to a `PATH_SEARCH_TOOLS` member in at
    least one of these maps; `set(CONTENT_SEARCH_TOOLS) & set(PATH_SEARCH_TOOLS)` is empty; `SEARCH_TOOLS ==
    ("grep_search", "grep", "find_by_name", "find_files", "file_search")`.
- In tests/test_hook_activation.py class `TestHookProcess` (line 166), next to
  `test_workspace_read_answers_without_the_pipeline` (line 203):
  - `test_preflight_grep_leading_backslash_regex_is_workspace_read`: `_along(self.root)`; payload
    `{"tool_name": "Grep", "cwd": self.root, "tool_input": {"path": os.path.join(self.root, "src"), "pattern":
    regex}}` -> `hookpreflight.preflight(json.dumps(payload), "claude", "PreToolUse") == (0, "")`; a `Glob` payload
    with `"pattern": os.path.join(os.path.dirname(self.root), "x", "*.py")` -> `None` (falls through to the pipeline).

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

## Commands (in order)

```bash
ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_workspace_containment.py tests/test_hook_activation.py -q
# expected: all pass, including the 6 new containment tests and the new preflight test
ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_hook_manifest_coverage.py tests/test_hooks_tool_coverage.py tests/test_opencode_runtime.py tests/test_hooks_claude.py tests/test_hooks_codex.py tests/test_hooks_generic.py tests/test_hooks_dsh.py tests/test_hooks_pi.py -q
# expected: all pass (SEARCH_TOOLS members and order unchanged)
along lint scripts/alongkit/hooks/adapters/normalize.py scripts/alongkit/hooks/containment.py scripts/alongkit/hookpreflight.py tests/test_workspace_containment.py tests/test_hook_activation.py
# expected: no findings
along sanitize
# expected: no typography findings
python .along/scripts/test.py -q
# expected: zero failures (acceptance 4; failures not caused by this issue are filed, not fixed)
```

## Definition of done

- [x] Acceptance 1: `test_grep_regex_with_leading_backslash_is_not_a_path` passes on Windows and POSIX (no skip),
      plus the Claude end-to-end and preflight variants.
- [x] Acceptance 2: `test_search_tools_checked` (unchanged) still ASKs for an absolute outside Glob; autonomous mode
      still DENYs (`test_sibling_read_denied_when_autonomous`).
- [x] Acceptance 3: Grep with an outside `path` still ASKs/DENYs (`test_search_tools_checked`, first assertion).
- [x] Acceptance 4: affected tests and the full suite pass.
- [x] REQ-3: one table in `searchtools.py` re-exported by `normalize.py` (`CONTENT_SEARCH_TOOLS`, `PATH_SEARCH_TOOLS`, `RAW_PATH_GLOB_SEARCH_TOOLS`),
      guarded by `test_search_tool_split_covers_adapters`; `hookpreflight.py` has no own copy.

## Decisions taken

- Preflight imports the shared table from `normalize.py` rather than keeping its own copy; the measured extra import
  cost (about 14 ms, 2026-12-18) is accepted. (default, operator may override)
- Pi's raw `find` tool is in `RAW_PATH_GLOB_SEARCH_TOOLS` (it maps to `find_by_name`). (default, operator may override)
- A content-search `Query` (Antigravity) is a regex and is never read as a path. (default, operator may override)

## Do not

- Do not change any adapter `TOOL_NAME_MAP`, the members or order of `SEARCH_TOOLS`, or `CANONICAL_TOOLS`.
- Do not touch the shell branch of `touched_paths()` (lines 432-444) or the hint text in
  `check_workspace_containment()` (`predicates.py` line 2742): Order 15 (`debt--external-runtime-inspection-gaps`).
- Do not touch `predicates.py` at all (Orders 2, 5, 6 edit it).
- Do not edit `test_search_tools_checked` or other existing tests to make them pass; tests use only the temp fixture,
  never the real home or this repo's `.along/`.

## Revision 2 (2026-12-18T21:56:36Z, along plan revise)

Reason: Step 3 importing from alongkit.hooks.adapters.normalize executes hooks/__init__.py -> config.py -> declarative.py -> bootstrap.require('ruamel.yaml'), crashing along_hook.py before bootstrap.ensure_deps() on Python without ruamel.yaml; move single table to stdlib-only scripts/alongkit/searchtools.py and re-export from normalize.py

# Plan Revision: Keep hookpreflight stdlib-only via leaf module scripts/alongkit/searchtools.py

Execution Mode: Role-Based
Touches: scripts/alongkit/searchtools.py, scripts/alongkit/hooks/adapters/normalize.py, scripts/alongkit/hooks/containment.py, scripts/alongkit/hookpreflight.py, tests/test_workspace_containment.py, tests/test_hook_activation.py

## Why Revision Was Required
Executing Step 3 as originally written (`from .hooks.adapters.normalize import RAW_PATH_GLOB_SEARCH_TOOLS` inside `scripts/alongkit/hookpreflight.py`) crashed `scripts/along_hook.py` before `bootstrap.ensure_deps()` on any Python without `ruamel.yaml` (including the default `python` on PATH in this environment):
- `along_hook.py` line 26 imports `hookpreflight` before `bootstrap.ensure_deps()`.
- Importing `alongkit.hooks.adapters.normalize` executes `alongkit/hooks/__init__.py` -> `config.py` line 1088 -> `build_pre_tool_matcher()` -> `declarative.py` line 337 -> `bootstrap.require("ruamel.yaml")`.
- Verified reproduction: piping a `Read` payload into `python scripts/along_hook.py --runtime claude --event PreToolUse` exited 1 with `alongkit.bootstrap.MissingDependency: missing required package 'ruamel.yaml'`.
- This violates `hookpreflight.py`'s stdlib-only contract (needed so hooks answer outside Along contexts and fast-allow workspace reads without loading dependencies).

## Revised Design (Within REQ-1, REQ-2, REQ-3)
- Move the single search-tool classification table (`CONTENT_SEARCH_TOOLS`, `PATH_SEARCH_TOOLS`, `SEARCH_TOOLS`, `RAW_PATH_GLOB_SEARCH_TOOLS`) into a stdlib-only leaf module `scripts/alongkit/searchtools.py` (no imports from `alongkit`).
- `scripts/alongkit/hooks/adapters/normalize.py` imports and re-exports all four constants from `...searchtools` so `normalize.CONTENT_SEARCH_TOOLS`, `normalize.PATH_SEARCH_TOOLS`, `normalize.SEARCH_TOOLS`, and `normalize.RAW_PATH_GLOB_SEARCH_TOOLS` remain the exact same single objects (`is`).
- `scripts/alongkit/hookpreflight.py` imports `RAW_PATH_GLOB_SEARCH_TOOLS` from `.searchtools` (zero `alongkit.hooks` import, zero `ruamel.yaml` dependency, zero import overhead).
- `tests/test_workspace_containment.py` additionally asserts `hookpreflight.RAW_PATH_GLOB_SEARCH_TOOLS is normalize.RAW_PATH_GLOB_SEARCH_TOOLS` and `test_hook_activation.py` tests `along_hook.py` preflight directly under the current Python without `ruamel.yaml`.
- All `Do not` constraints remain intact: no adapter `TOOL_NAME_MAP`, no `SEARCH_TOOLS` member/order change, no `CANONICAL_TOOLS` change, no shell branch of `touched_paths()`, no `predicates.py`, no edits to `test_search_tools_checked`.
