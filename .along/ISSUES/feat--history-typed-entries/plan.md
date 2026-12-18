# Plan: Typed, classified and derived change journal (HISTORY, CHANGELOG)

Execution Mode: Role-Based
Order: 12a (after bug--worktree-lifecycle-context-gaps, before bug--ledger-missing-events-dir)
Depends on: bug--worktree-lifecycle-context-gaps (Order 12; both edit `lifecycle.execute_wrap`)
Touches: scripts/alongkit/history.py (new), scripts/alongkit/lifecycle.py, scripts/alongkit/closeout.py, scripts/alongkit/commands/lifecycle.py, scripts/alongkit/commands/session.py, scripts/along_wrap.py, scripts/along_history_sync.py, scripts/along_version_bump.py, scripts/along_exec.py (help text only), .along/DECISIONS/ADR-<date>--typed-history-entries.md (new, via CLI), docs/topic--domain-model.md, docs/topic--cli-reference.md, skills/along-wrap/SKILL.md, skills/along-history-sync/SKILL.md, skills/along-version-bump/SKILL.md, skills/along-init/protocol-reference.md, .along/PROTOCOL.md (regenerated), tests/test_history_entries.py (new), tests/test_lifecycle_wrap.py (test_02 expected line), tests/test_subcommand_help.py

Why Order 12a: `lifecycle.execute_wrap` (line 1495) is edited by bug--worktree-lifecycle-context-gaps (Order 12) and by
this ticket. Function-level split:
- Order 12 touches `run_lifecycle_command` (lines ~230-283), the first check of `execute_wrap` (new worktree guard
  at its top), the `execute_wrap` blocker text (line ~1610) and the attributed-files block (lines ~1741-1743).
- This ticket touches `append_history_entry` (lines 1249-1335), `execute_wrap`'s signature, a new check right after
  the closing-status validation (after line ~1553), the dry-run HISTORY lines (~1837-1841) and the
  `append_history_entry(...)` call (~1933-1946). It does not touch `run_lifecycle_command`.
The hunks are close inside one function, so land 12 first and rebase this on it. Later tickets that share files
(bug--ledger-missing-events-dir Order 13: `commands/lifecycle.py` ~280-286, `session.record_plan`; bug--doctor-hangs-on-submodules
Order 14: `closeout.py` ~38-60) edit other functions than this ticket (`handle_history_command`, `_history_slug`,
`stage_own_history`). No repo config key is added (Order 8 rule respected).

## Problem & Root Cause (verified in code)

1. One writer, untyped lines: `lifecycle.append_history_entry` (`scripts/alongkit/lifecycle.py` lines 1249-1335) builds
   `f"{today} - {clean_slug} - {effective_agent} - {effective_summary} - {link}\n"` (line ~1305). No type, no issue key.
   It is called by `execute_wrap` (line ~1935, `is_wrap=True`), by `along history append`
   (`scripts/alongkit/commands/lifecycle.py` `handle_history_command`, lines 913-929) and by `along session create`
   (`scripts/alongkit/commands/session.py` line ~299).
2. Slug matching is positional: `append_history_entry` finds an existing line by `parts[1] == clean_slug` with
   `len(parts) >= 5` (lines ~1309-1314); `closeout._history_slug` (`scripts/alongkit/closeout.py` line ~879) does the
   same for `stage_own_history` (lines ~884-915). Keeping the slug at position 2 keeps both working.
3. Explicit `along history append` on an existing slug REWRITES that line in place (lines ~1319-1325). With legacy
   lines that violates REQ-3 (existing lines must not be rewritten). `stage_own_history` would also replace a HEAD
   legacy line with a new typed line of the same slug in the staged blob (lines ~906-912).
4. Validation: none. `along history append <unknown-slug>` writes a line with an issue that does not exist.
5. Third writer: `along_history_sync.py` `synthesize_history_entities` (lines ~125-215) appends
   `f"{c_date} - {slug} - git-reconstructed - {subject} - [...]"` lines (line ~207).
6. CHANGELOG: `along_version_bump.py` `update_changelog` (lines 784-822) prepends a `## v<version>` section of commit
   subjects; nothing links it to HISTORY. Current `.along/HISTORY.md` has 344 lines in three styles (git-reconstructed,
   long descriptions, short `[Session Log]` links).
7. Gap visibility: `along_history_sync.py` `run_history_sync` (lines ~228-258) reports commits not mapped to sessions/issues,
   but not commits that name no issue and have no HISTORY line.
8. Docs: `docs/topic--domain-model.md` section 5 (line 245) shows only the untyped format.

Stale ticket text: none found; the ticket's description of three styles and the single writer matches the code
(the session-create and history-sync writers are added here).

## Design / Decisions

### D1. Line format (REQ-1)

```text
<YYYY-MM-DD> - <slug> - <type> - <issue-key> - <runtime> - <summary> - <link>
```

Example: `2026-12-20 - history-typed-entries - feat - feat--history-typed-entries - claude-code - Typed HISTORY lines and CHANGELOG journal - [Session Log](./SESSIONS/2026/2026-12-20--history-typed-entries.md)`

- `type` in `HISTORY_TYPES = ("feat", "fix", "debt", "docs", "protocol", "gate", "migration", "release", "task")`.
- `issue-key` is the canonical key of an existing issue (`<issue type>--<slug>`), checked with
  `entities.find_issue_by_slug`.
- Default type from the issue type when no `--type` is given:
  `HISTORY_TYPE_BY_ISSUE_TYPE = {"feat": "feat", "bug": "fix", "debt": "debt", "docs": "docs", "task": "task", "spike": "task"}`.
  `protocol`, `gate`, `migration`, `release` are only set explicitly.
- Legacy lines (anything else with a date and at least 5 ` - ` parts) parse as `type: unknown`, `issue: None`.

### D2. New module `scripts/alongkit/history.py`

Imports: `from . import entities, repo, textio`; `from .exceptions import ValidationError`. It must not import
`lifecycle` or `closeout` (both import it). Standard library: `dataclasses`, `re`, `os`, `typing`.

```python
HISTORY_TYPES: Tuple[str, ...]
UNKNOWN_TYPE = "unknown"
HISTORY_TYPE_BY_ISSUE_TYPE: Dict[str, str]
TYPE_TITLES = {"feat": "Features", "fix": "Fixes", "debt": "Debt", "docs": "Docs", "protocol": "Protocol",
               "gate": "Gates", "migration": "Migrations", "release": "Releases", "task": "Tasks"}
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ISSUE_KEY_RE = re.compile(r"^(?:" + "|".join(entities.ISSUE_TYPES) + r")--[a-z0-9][a-z0-9-]*$")
ISSUE_REF_RE = re.compile(r"\((?:refs\s+)?#([a-z0-9\-]+)(?=[,\s)])", re.I)
ISSUE_BRACKET_RE = re.compile(r"\[(?:" + "|".join(entities.ISSUE_TYPES) + r")--([a-z0-9\-]+)\]", re.I)
BLOCK_BEGIN = "<!-- BEGIN ALONG-HISTORY (generated by 'along history changelog' from .along/HISTORY.md - do not edit by hand) -->"
BLOCK_END = "<!-- END ALONG-HISTORY -->"

class HistoryEntryError(ValidationError): ...   # exit code 2, message without "[Error]"

@dataclass(frozen=True)
class HistoryEntry:
    date: str; slug: str; type: str; issue: Optional[str]; runtime: str
    summary: str; link: str; typed: bool

def parse_line(line: str) -> Optional[HistoryEntry]
def parse_history(text: str) -> List[HistoryEntry]
def resolve_entry_type(issue_type: Optional[str], explicit: Optional[str]) -> str
def render_line(date: str, slug: str, entry_type: Optional[str], issue_key: Optional[str],
                runtime: str, summary: str, link: str) -> str
def render_changelog_block(entries: Sequence[HistoryEntry], milestone_by_key: Mapping[str, Optional[str]],
                           newline: str = "\n") -> str
def apply_changelog_block(changelog_text: str, block: str) -> str
def write_changelog(repo_root: str, *, check: bool = False, tx: Optional[Any] = None) -> int
def commit_issue_slugs(subject: str) -> List[str]
def find_history_gaps(repo_root: str, commits: Sequence[Mapping[str, Any]]) -> Dict[str, List[Dict[str, Any]]]
```

Behavior:
- `parse_line`: `s = line.strip()`; `parts = s.split(" - ")`; return None if `len(parts) < 5` or not `DATE_RE.match(parts[0])`.
  Typed when `len(parts) >= 7 and parts[2] in HISTORY_TYPES and ISSUE_KEY_RE.match(parts[3])`: runtime `parts[4]`,
  summary `" - ".join(parts[5:-1])`, link `parts[-1]`. Else legacy: type `UNKNOWN_TYPE`, issue None, runtime `parts[2]`,
  summary `" - ".join(parts[3:-1])`, link `parts[-1]`.
- `parse_history`: `parse_line` over `text.splitlines()`, dropping None.
- `resolve_entry_type`: if `explicit` is given: `t = explicit.strip().lower()`; if `t not in HISTORY_TYPES` raise
  `HistoryEntryError(f"Unknown HISTORY type '{explicit}': expected one of {', '.join(HISTORY_TYPES)}.")`; return t.
  Else `HISTORY_TYPE_BY_ISSUE_TYPE.get((issue_type or "").lower())`; if None raise
  `HistoryEntryError(f"No HISTORY type for issue type '{issue_type}': pass --type <{'|'.join(HISTORY_TYPES)}>.")`.
- `render_line` (no trailing newline): missing `entry_type` -> `HistoryEntryError(f"A HISTORY entry needs a type: one of {', '.join(HISTORY_TYPES)}.")`;
  unknown type -> the same message as `resolve_entry_type`; `issue_key` None or not matching `ISSUE_KEY_RE` ->
  `HistoryEntryError(f"A HISTORY entry needs an issue key like feat--my-slug, got '{issue_key}'.")`; `summary` is
  whitespace-collapsed (`" ".join(summary.split())`) and must be non-empty, else
  `HistoryEntryError("A HISTORY entry needs a summary.")`; `runtime = runtime.replace(" - ", "-").strip() or "unknown"`.
  Returns `" - ".join([date, slug, entry_type, issue_key, runtime, summary, link])`.
- `render_changelog_block`: typed entries only; `legacy = count of entries with typed False`. Lines (joined with
  `newline`, no trailing newline):
  1. `BLOCK_BEGIN`
  2. `## Change journal`
  3. empty line
  4. if legacy: `_Generated from typed lines of .along/HISTORY.md; {legacy} earlier lines without a type are listed only there._` else `_Generated from typed lines of .along/HISTORY.md._`
  5. if no typed entries: empty line, `_No typed entries yet._`
  6. else per milestone group: empty line, `### {milestone}` (`milestone_by_key.get(issue) or "No milestone"`),
     groups ordered by their newest entry date descending, `"No milestone"` always last; inside a group, per type in
     `HISTORY_TYPES` order that has entries: empty line, `#### {TYPE_TITLES[type]}`, empty line, then
     `- {date} \`{issue}\` {summary}` lines ordered by date descending, ties in reverse file order (newest appended first).
  7. empty line, `BLOCK_END`
- `apply_changelog_block(text, block)`: count `BLOCK_BEGIN` and `BLOCK_END` occurrences. Both 1 and BEGIN before END:
  return `text[:begin] + block + text[end + len(BLOCK_END):]`. Both 0: `sep = "" if text.endswith(("\n", "\r")) or not text else nl`
  where `nl = textio.detect_newline(text)`; return `text + sep + nl + block + nl` (the original text is a prefix of
  the result). Any other combination: raise
  `HistoryEntryError("CHANGELOG.md has a broken ALONG-HISTORY block (markers missing, duplicated or out of order); fix the markers by hand.")`.
- `write_changelog(repo_root, check=False, tx=None)`: `path = os.path.join(repo_root, "CHANGELOG.md")`,
  `hist = os.path.join(repo.state_dir(repo_root), "HISTORY.md")`. Missing file -> print
  `[Error] CHANGELOG.md not found at <path>` (or `HISTORY.md not found at <path>`) to stderr, return 1 (never creates
  CHANGELOG.md). Read both with `textio.read_text`. `milestone_by_key` from `entities.scan_issues(repo_root, include_done=True)`:
  `{entities.canonical_key(i["type"], i["slug"]): (i["frontmatter"].get("milestone") or None)}`. New text =
  `apply_changelog_block(old, render_changelog_block(entries, milestone_by_key, textio.detect_newline(old)))`.
  Equal -> print `-> CHANGELOG.md journal block is up to date.` return 0. `check` -> print
  `[Error] CHANGELOG.md journal block is stale; run 'along history changelog'.` to stderr, return 1. Else write with
  `tx.write(path, new, newline=None)` when `tx` is given, else `textio.write_text(path, new, newline=None)`; print
  `-> CHANGELOG.md: journal block updated ({n} typed entries).`; return 0.
- `commit_issue_slugs(subject)`: lower-cased slugs from `ISSUE_REF_RE` and `ISSUE_BRACKET_RE`, de-duplicated, in order.
- `find_history_gaps(repo_root, commits)`: `entries = parse_history(HISTORY.md)` (empty list if the file is missing);
  `recorded = {e.slug for e in entries} | {entities.parse_key(e.issue)[1] for e in entries if e.issue}`;
  `issues = {i["slug"]: i for i in entities.scan_issues(repo_root, include_done=True)}`. For each commit dict
  (keys from `along_history_sync.extract_commits`: `short_hash`, `date`, `subject`, `slug`): skip subjects matching
  `^(?:release|bump(?:\(version\))?):` (re.I). `slugs = commit_issue_slugs(subject)`. No slugs: if
  `commit["slug"] not in recorded` add `{"short_hash", "date", "subject"}` to `no_issue`. With slugs: for each slug
  where `slug not in recorded` and (`slug not in issues` or `issues[slug]["done"]`), add
  `{"short_hash", "date", "subject", "issue": slug, "issue_known": slug in issues}` to `issue_not_in_history`
  (open/in-progress issues are not gaps yet). Returns `{"no_issue": [...], "issue_not_in_history": [...]}`. Writes nothing.

### D3. Writer changes in `lifecycle.append_history_entry` (REQ-1, REQ-2, REQ-3)

New keyword parameters: `entry_type: Optional[str] = None`, `issue_key: Optional[str] = None`. Flow:
1. HISTORY.md missing: unchanged (print, return 1).
2. `lookup = issue_key or slug`; `issue = issue or entities.find_issue_by_slug(repo_root, lookup)`. None ->
   print `[Error] A HISTORY entry needs an existing issue: '{lookup}' was not found (run 'along issue find {lookup}').`
   to stderr, return 2.
3. `key = entities.canonical_key(issue["type"], issue["slug"])`; `htype = history.resolve_entry_type(issue.get("type"), entry_type)`;
   `line = history.render_line(today, clean_slug, htype, key, effective_agent, effective_summary, link)`. Catch
   `history.HistoryEntryError as exc`: print `[Error] {exc.message}` to stderr, return 2.
4. Existing lines: scan with `history.parse_line`; `typed_idx` = first index whose entry has `slug == clean_slug and typed`;
   `legacy_hit` = any legacy entry with that slug.
   - `typed_idx` found: unchanged behavior (wrap without summary skips with the existing message; else replace that line).
   - only `legacy_hit`: wrap without summary skips (existing message); otherwise APPEND the typed line and print
     `-> Appended a typed history entry for '{clean_slug}'; the legacy line stays as written.`
   - nothing: append (existing message).
5. Summary resolution, link resolution, transaction protection and messages are otherwise unchanged.

### D4. Wrap, session and sync callers

- `execute_wrap` gains `history_type: Optional[str] = None` (last parameter). Right after the closing-status validation
  (after line ~1553, before `src_file = issue["file_path"]`):
  ```python
  try:
      resolved_history_type = history.resolve_entry_type(issue.get("type"), history_type)
  except history.HistoryEntryError as exc:
      print(f"[Error] {exc.message}", file=sys.stderr)
      return 2
  ```
  Dry run (~1838-1841): print `   - Append {resolved_history_type} entry to .along/HISTORY.md: {hist_sum}` (and the
  `(auto-generated from issue title)` variant). The call at ~1935 adds `entry_type=resolved_history_type`.
- `scripts/along_wrap.py` (`main`, after `--agent` at line ~65): `parser.add_argument("--history-type", default=None, choices=history.HISTORY_TYPES, help="HISTORY line type (default: from the issue type)")`; pass `history_type=args.history_type`.
- `commands/session.py` `session wrap` parser (~line 314): same `--history-type` option, passed to `execute_wrap`.
- `commands/session.py` `session create` (~lines 296-300): resolve the issue for the line: `parsed.slug` if
  `entities.find_issue_by_slug` finds it, else the first `--issues` entry that resolves. Found: call
  `append_history_entry(repo_root, slug, summary=summary, agent=agent, today=today, session_log_path=target_file, issue_key=<key>)`.
  None: print `[Notice] HISTORY line skipped: session '{slug}' names no existing issue (pass --issues <key>).` and
  return 0 (the session log is still written).
- `closeout.py`: `_history_slug(line)` returns `e.slug if (e := history.parse_line(line)) else ""`. In
  `stage_own_history` the replacement lookup (lines ~906-912) only replaces a HEAD line whose parsed entry is typed:
  `idx = next((i for i, l in enumerate(merged) if (e := history.parse_line(l)) and e.typed and e.slug == slug), -1)`;
  otherwise append (legacy HEAD lines stay byte-identical).
- `along_history_sync.py` `synthesize_history_entities` line ~207: build the line with
  `history.render_line(c_date, slug, history.HISTORY_TYPE_BY_ISSUE_TYPE[c_type], f"{c_type}--{slug}", "git-reconstructed", subject, f"[{rel_sess}]({rel_sess})")`
  (the synthesized done issue exists at that point). The duplicate check stays as is.

### D5. CLI

`handle_history_command` (`scripts/alongkit/commands/lifecycle.py` lines 913-929) is rewritten:

```text
Usage: along history <append|changelog> [options]
  append <slug> [summary...] [--type <type>] [--agent <name>]  Append or update a typed entry in .along/HISTORY.md
  changelog [--check]  Regenerate the ALONG-HISTORY block in CHANGELOG.md from typed HISTORY lines (--check: exit 1 if stale, write nothing)
```

- `append`: `argparse.ArgumentParser(prog="along history append", allow_abbrev=False)` with `slug`, `summary` (`nargs="*"`),
  `--type` (`choices=history.HISTORY_TYPES`), `--agent`; parse with `parser.parse_intermixed_args(args[1:])`;
  `require_entity_name(slug.lower(), ...)` as today; call
  `lifecycle.append_history_entry(repo_root, slug, summary=" ".join(parsed.summary).strip() or None, agent=parsed.agent, entry_type=parsed.type)`.
- `changelog`: `--check`; returns `history.write_changelog(repo_root, check=parsed.check)`; a `HistoryEntryError`
  propagates (the CLI prints `[Error] <message>`, exit 2).
- Unknown subcommand: unchanged error.
- `scripts/along_exec.py` `print_help()` line 151: replace the `history append` line with
  `  history append <slug> [summary] [--type <type>]  Append or update a typed entry in .along/HISTORY.md` and add
  `  history changelog [--check]  Regenerate the journal block in CHANGELOG.md`.

### D6. Release integration (REQ-4)

`along_version_bump.py`: `from alongkit import history`; after `update_changelog(repo_root, new_version, tx)` (line ~1002):

```python
if os.path.isfile(os.path.join(repo.state_dir(repo_root), "HISTORY.md")) and \
        os.path.isfile(os.path.join(repo_root, "CHANGELOG.md")):
    try:
        history.write_changelog(repo_root, tx=tx)
    except history.HistoryEntryError as exc:
        raise ReleaseAborted(exc.message) from exc
```

The block sits at the end of CHANGELOG.md, so `update_changelog`'s insert-before-first-`## ` logic is unaffected.

### D7. Gap report (REQ-5)

`along_history_sync.py`: new flag `--gaps` ("Report commits that name no issue, or name a closed issue, and have no
HISTORY line; writes nothing"). With `--synthesize` -> print `[Error] --gaps is a report; run it without --synthesize.`
to stderr, exit 2. `run_history_sync(repo_root, synthesize=False, limit=100, gaps=False)`: when `gaps`, adds
`results["gaps"] = history.find_history_gaps(repo_root, commits)`. Text output adds, after the existing summary,
`-> History gaps: {len(no_issue)} commit(s) name no issue, {len(issue_not_in_history)} name an issue without a HISTORY line.`
and up to 10 lines of each list as `   - [{short_hash}] {date}: {subject}` (plus ` (issue: {issue})` for the second list).

## Steps

### Step 1: ADR first (REQ-6)

**Files**: `.along/DECISIONS/ADR-<date>--typed-history-entries.md` (created by the CLI)

Run once, alone in its own shell call:
`along decision create typed-history-entries --title "Typed HISTORY entries and a managed CHANGELOG journal block" --context "HISTORY.md lines carry no type or issue key, three writers use different styles, and CHANGELOG.md is not linked to HISTORY." --decision "New HISTORY lines are 'date - slug - type - issue-key - runtime - summary - link' with type in feat|fix|debt|docs|protocol|gate|migration|release|task and an existing issue key; legacy lines are never rewritten and parse as type unknown; CHANGELOG.md gets one generated block between ALONG-HISTORY HTML comment markers, built from typed lines grouped by milestone and type; along-history-sync reports gaps without writing." --consequences "Writers reject a missing or unknown type and an unknown issue; session create skips HISTORY when no issue resolves; hand edits inside the CHANGELOG block are overwritten; legacy lines are counted, not listed, in CHANGELOG."`
Then `along decision sync` in a separate shell call. Then update `docs/topic--domain-model.md` section 5 (line 245):
replace the paragraph and example with the D1 format, the type enum, the issue-type default mapping, the legacy rule,
and one sentence on the CHANGELOG block; keep the `### 5. Project History Chronicle (\`.along/HISTORY.md\`)` heading.

### Step 2: History module

**Files**: `scripts/alongkit/history.py` (new)

Implement D2 exactly. Library guard and docstring as in `scripts/alongkit/commands/common.py` lines 1-13.

### Step 3: Writer and callers (REQ-1, REQ-2, REQ-3)

**Files**: `scripts/alongkit/lifecycle.py`, `scripts/alongkit/closeout.py`, `scripts/alongkit/commands/session.py`,
`scripts/along_wrap.py`, `scripts/along_history_sync.py`

- `lifecycle.py`: add `history` to the `from . import ...` line 32; apply D3 to `append_history_entry`; apply D4 to
  `execute_wrap` (signature, new check, dry-run lines, call).
- `closeout.py`: add `history` to the import on line 26; apply D4 (`_history_slug`, `stage_own_history`).
- `commands/session.py`, `along_wrap.py`, `along_history_sync.py` (synthesize line): apply D4.

### Step 4: CLI

**Files**: `scripts/alongkit/commands/lifecycle.py`, `scripts/along_exec.py`

Apply D5. `commands/lifecycle.py` imports `history` with `from alongkit import history` next to its existing alongkit
imports.

### Step 5: CHANGELOG block (REQ-4)

**Files**: `scripts/along_version_bump.py`

Apply D6. Do NOT run `along history changelog` on this repo's `CHANGELOG.md` as part of the implementation commit;
the first real render happens at the next release (or when the operator runs it).

### Step 6: Gap report (REQ-5)

**Files**: `scripts/along_history_sync.py`

Apply D7.

### Step 7: Tests

**Files**: `tests/test_history_entries.py` (new), `tests/test_lifecycle_wrap.py`, `tests/test_subcommand_help.py`

`tests/test_history_entries.py`: standard header (runner guard, `TESTS_DIR` on `sys.path`, `import hermetic`,
`from alongkit import history, lifecycle, closeout, textio, proc`). Fixture: `self.root = hermetic.make_repo_fixture(prefix="along-history-test-")`
(has `.along/HISTORY.md` and issue `task--fixture-sample-task`), `self.env = hermetic.isolated_home_env()`,
`shutil.rmtree(self.root, ignore_errors=True)` in `tearDown`. Never touch this repo's `.along/` or `CHANGELOG.md`.

| Test | Asserts |
| --- | --- |
| `test_parse_typed_line` | D1 example parses: typed True, type `feat`, issue `feat--history-typed-entries`, runtime `claude-code`, summary exact, link exact |
| `test_parse_legacy_lines_as_unknown` | the three real styles (a `git-reconstructed` line, a long-description line containing ` - `, a `[Session Log]` line) parse with type `unknown`, issue None, slug = 2nd field |
| `test_parse_ignores_non_entries` | `# History`, empty line, `_Index..._` -> None |
| `test_render_rejects_missing_and_unknown_type` | `render_line(..., entry_type=None, ...)` and `entry_type="chore"` raise `HistoryEntryError`; message lists the enum |
| `test_render_rejects_bad_issue_key_and_empty_summary` | `issue_key="nope"` and `summary="  "` raise |
| `test_resolve_entry_type_defaults` | bug->fix, spike->task, feat->feat; explicit `Protocol` -> `protocol`; issue type `epic` without explicit raises |
| `test_append_rejects_unknown_issue` | `lifecycle.append_history_entry(self.root, "no-such-issue", summary="x")` returns 2; HISTORY.md bytes unchanged |
| `test_append_rejects_unknown_type` | `append_history_entry(self.root, "fixture-sample-task", summary="x", entry_type="chore")` returns 2; file unchanged |
| `test_append_writes_typed_line` | returns 0; last line equals `render_line(today, "fixture-sample-task", "task", "task--fixture-sample-task", "test-agent", "x", link)` with `agent="test-agent"` |
| `test_append_keeps_legacy_line_and_appends` | HISTORY with a legacy line for `fixture-sample-task`; explicit append returns 0; legacy line still present byte-identical; one typed line added |
| `test_append_updates_typed_line_in_place` | second explicit append with new summary replaces the typed line; line count unchanged |
| `test_wrap_unknown_history_type_is_rejected_before_writes` | `lifecycle.execute_wrap(self.root, "fixture-sample-task", no_verify=True, decisions=[], history_type="chore")` returns 2; snapshot of `self.root` unchanged |
| `test_changelog_block_inserted_and_outside_text_preserved` | CHANGELOG `"# Changelog\r\n\r\nIntro.\r\n"` (CRLF): after `write_changelog`, original text is a byte prefix of the result, markers present once, block uses CRLF |
| `test_changelog_block_replaced_and_outside_text_preserved` | text `A + block_old + B`: result starts with `A`, ends with `B` exactly, contains new entries, old ones gone |
| `test_changelog_groups_by_milestone_and_type` | two typed entries (fixture issue with `milestone: m1` set in its front matter, a second issue without milestone): `### m1` before `### No milestone`, `#### Tasks` heading, legacy count sentence when a legacy line exists |
| `test_changelog_check_reports_stale_and_writes_nothing` | `write_changelog(root, check=True)` returns 1 on stale, bytes unchanged; returns 0 after a write |
| `test_changelog_broken_markers_raise` | only `BLOCK_BEGIN` present -> `HistoryEntryError` |
| `test_changelog_missing_file_returns_1` | no CHANGELOG.md -> 1, no file created |
| `test_gaps_classify_commits` | commit dicts: `fix: x` (no ref, slug not recorded) -> `no_issue`; `feat: y (refs #fixture-sample-task)` with the issue moved to `ISSUES/done/` and no HISTORY line -> `issue_not_in_history`; same with a HISTORY line -> none; `release: v1` -> skipped; ref to an in-progress issue -> none |
| `test_history_sync_gaps_cli_writes_nothing` | `git init` the fixture (helper like `_we_git` in `tests/test_wrap_engine_writes.py` lines 50-52, with `user.name`/`user.email` via `-c`), commit once with subject `fix: stray change`; run `[sys.executable, scripts/along_history_sync.py, root, "--gaps", "--json"]` with `self.env`: exit 0, JSON `gaps.no_issue` has 1 entry; snapshot of the tree (excluding `.git/`) unchanged; `--gaps --synthesize` exits 2 |
| `test_stage_own_history_keeps_legacy_head_line` | git fixture with a HEAD legacy line for `mine`; working file adds a typed `mine` line and a foreign line; `closeout.stage_own_history(root, ".along/HISTORY.md", ["mine"])`: staged blob still has the legacy line unchanged plus the typed line, not the foreign one |
| `test_history_cli_append_and_changelog` | `along_exec.py history append fixture-sample-task Some summary --type docs` exit 0 and the last line has type `docs`; `history append fixture-sample-task x --type chore` exit 2; `history changelog --check` exit 1 when CHANGELOG.md exists and the block is missing |

`tests/test_lifecycle_wrap.py` `test_02_wrap_with_history_summary` (line ~139): the expected line becomes
`f"{today} - fixture-sample-task - task - task--fixture-sample-task - test-agent - Completed fixture work cleanly - [Session Log](./SESSIONS/{year}/{today}--fixture-sample-task.md)"`.
This test is about the HISTORY format, which this ticket changes; no other existing test is edited.

`tests/test_subcommand_help.py`: add `"history": ["append", "changelog"],` to `ROUTERS` (line ~33).

### Step 8: Docs and skills

**Files**: `docs/topic--cli-reference.md`, `skills/along-wrap/SKILL.md`, `skills/along-history-sync/SKILL.md`,
`skills/along-version-bump/SKILL.md`, `skills/along-init/protocol-reference.md`, then regenerated `.along/PROTOCOL.md`

- `docs/topic--cli-reference.md`: new `### \`along history\`` section before `### \`along plan\`` (line 294) with D5 usage
  and the D1 format; `### \`along wrap\`` options (line ~429) add `--history-type <type>`; `### \`along history-sync\``
  (line 495) add `--gaps`. Bump `updated:`.
- `skills/along-wrap/SKILL.md`: flags list (line ~33) add `--history-type <type>` with the default mapping; line ~74
  says the line is typed (`date - slug - type - issue - runtime - summary - link`).
- `skills/along-history-sync/SKILL.md`: flags list add `--gaps` (report only).
- `skills/along-version-bump/SKILL.md` "What a Release Does" item 4 (line 19): add that the ALONG-HISTORY journal block
  in CHANGELOG.md is regenerated from typed HISTORY lines when both files exist.
- `skills/along-init/protocol-reference.md` line 119 checklist item: `along history append <slug> "..." [--type <type>]`
  and "typed line". Regenerate with `along init . --no-hooks --no-migrate --no-rules --no-git`; `git diff --stat`
  must show only `.along/PROTOCOL.md` (and `AGENTS.md` only if its block changed, which it should not) besides the edited files;
  restore anything else with `git checkout -- <path>`.
- `skills/along-init/protocol.md` is NOT edited (6144-byte budget).

## Verification Plan

Run in order from the repo root:

1. `python -m compileall -q scripts/alongkit/history.py scripts/alongkit/lifecycle.py scripts/alongkit/closeout.py scripts/alongkit/commands/lifecycle.py scripts/alongkit/commands/session.py scripts/along_wrap.py scripts/along_history_sync.py scripts/along_version_bump.py` -> no output.
2. `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_history_entries.py tests/test_lifecycle_wrap.py tests/test_wrap_engine_writes.py tests/test_parallel_closeout.py tests/test_session_wrap_partial.py tests/test_session_create.py tests/test_version_bump.py tests/test_release_engine.py tests/test_subcommand_help.py tests/test_skills_and_scripts.py tests/test_migration.py tests/test_merge_driver.py -q` -> all pass.
3. `along history-sync --gaps` on this repo -> prints the gap counts, `git status --porcelain` unchanged.
4. `along history changelog --check` on this repo -> exit 1 (block not there yet), nothing written.
5. `along lint --worktree` -> no findings; `along sanitize` -> clean.
6. `git diff --stat` -> only the Touches files changed; `.along/HISTORY.md` and `CHANGELOG.md` unchanged.

## Requirement -> Step map

| Requirement | Step |
| --- | --- |
| REQ-1 typed lines with issue key | 2, 3 (D1-D4), 7 |
| REQ-2 writer rejects missing/unknown type and unknown issue | 2, 3, 4, 7 |
| REQ-3 legacy lines untouched, parsed as unknown | 2, 3 (D3 step 4, `stage_own_history`), 7 |
| REQ-4 managed CHANGELOG block | 2, 4, 5, 7 |
| REQ-5 gap report, report only | 2, 6, 7 |
| REQ-6 ADR before source edits | 1 |

## Definition of done

- [ ] ADR `typed-history-entries` recorded and `along decision sync` run before any source edit (REQ-6)
- [ ] `docs/topic--domain-model.md` section 5 shows the typed format, enum, default mapping and legacy rule
- [ ] `append_history_entry`, `along wrap --history-type`, `along history append --type` reject a missing/unknown type and an unknown issue with exit 2 (REQ-2)
- [ ] Legacy lines parse as `unknown` and are never rewritten by append or by closeout staging (REQ-3)
- [ ] `along history changelog` renders the block; text outside it is byte-identical; release regenerates it (REQ-4)
- [ ] `along history-sync --gaps` lists unrecorded commits and writes nothing (REQ-5)
- [ ] All tests in Step 7 pass; no test writes to this repo's `.along/` or `CHANGELOG.md`
- [ ] Affected suites (Verification step 2), `along lint`, `along sanitize` pass

## Decisions taken

1. Type enum kept as listed in the ticket: `feat|fix|debt|docs|protocol|gate|migration|release|task`. (default, operator may override)
2. CHANGELOG: only a managed block between explicit HTML comment markers, appended at the end of the file on first
   render; the rest of CHANGELOG.md (including `update_changelog`'s version sections) stays hand/commit-written.
   (default, operator may override)
3. Milestone: the ticket's `milestone:` stays unset; no milestone is assigned by this plan. (default, operator may override)
4. Line keeps the slug in position 2 (approved format) so existing slug matching (`append_history_entry`,
   `closeout._history_slug`) and union merges keep working. (default, operator may override)
5. Default type comes from the issue type (bug->fix, spike->task); `protocol|gate|migration|release` only via
   `--type`/`--history-type`. The writer itself has no default. (default, operator may override)
6. Legacy lines are counted, not listed, in the CHANGELOG block (344 untyped lines would bury the journal). This
   narrows the approved plan's "unknown group" risk note. (default, operator may override)
7. `along session create` skips the HISTORY line with a notice when neither its slug nor `--issues` resolves to an
   issue, instead of writing an issue-less line. (default, operator may override)
8. Explicit `along history append` on a slug that has only a legacy line appends a typed line rather than rewriting
   the legacy one. (default, operator may override)
9. No `along history list` / filter command in this ticket; filtering is possible on the typed lines and the block.
   (default, operator may override)

## Do not

- Do not rewrite, re-type or delete existing lines in `.along/HISTORY.md`; do not hand-edit `.along/HISTORY.md` or
  `CHANGELOG.md` in this repo.
- Do not run `along history changelog` (write mode) or `along history-sync --synthesize` on this repo.
- Do not edit `skills/along-init/protocol.md`, `AGENTS.md` or `.along/PROTOCOL.md` by hand.
- Do not touch `run_lifecycle_command`, the worktree guard or the attributed-files block of `execute_wrap`
  (bug--worktree-lifecycle-context-gaps), `session.record_plan` (bug--ledger-missing-events-dir), or `closeout.py`
  lines ~38-60 (bug--doctor-hangs-on-submodules).
- Do not edit existing tests other than `test_02_wrap_with_history_summary` and the `ROUTERS` entry.
- Do not add repo config keys or readers of `.along/config.json`.

## Risks & Edge Cases

- A summary containing ` - ` is kept: parsing joins the middle parts; the type/issue fields are fixed positions.
- A legacy line whose 3rd and 4th fields happen to look like `<type> - <issue-key>` would parse as typed; no current
  line in `.along/HISTORY.md` does (runtime names are agent names).
- Union merges of HISTORY.md can leave a legacy and a typed line for one slug; both are valid and the typed one wins
  in the CHANGELOG.
- Hand edits inside the CHANGELOG block are overwritten on the next render; the BEGIN marker text says so.
- Concurrent appends: the writer keeps the existing transaction/append-only behavior; no new locking is added.
- Wraps of issues with a type outside `HISTORY_TYPE_BY_ISSUE_TYPE` (none exist; `ISSUE_TYPES` are all mapped) fail
  before any write with a message naming `--history-type`.
