# Plan: Along CLI commands under auto mode without classifier false positives

Execution Mode: Role-Based
Order: 6a (after feat--plan-approval-denial-storm, before debt--compose-style-env-references)
Depends on: none
Touches: scripts/alongkit/permissions.py (new), scripts/alongkit/commands/permissions.py (new), scripts/alongkit/commands/__init__.py, scripts/along_exec.py, config/claude-permissions.along.json (new), skills/along-init/protocol.md, skills/along-init/protocol-reference.md, AGENTS.md (regenerated managed block only), .along/PROTOCOL.md (regenerated), skills/along-wrap/SKILL.md, skills/along-issue-sync/SKILL.md, skills/along-decision-sync/SKILL.md, skills/along-commit/SKILL.md, skills/along-team/SKILL.md, docs/topic--cli-reference.md, tests/test_permissions.py (new), tests/test_subcommand_help.py, .along/ISSUES/feat--along-command-permission-allowlist.md (Reproduction section)

Why Order 6a: it is a Step 0 friction fix like 5 and 6 (every later ticket runs `along issue`, `along plan`, `along wrap`
under auto mode). It touches no file that tickets 1-6 touch. Its only shared file with a later ticket is
`scripts/along_exec.py`, where it edits the `native_routers` dict and `print_help()`, while
bug--nested-subproject-test-run (Order 11) edits the lifecycle branch (lines ~451-491); the hunks do not overlap.
No repo config is read, so the Order 8 rule (no new `.along/config.json` readers) is respected.

## Problem & Root Cause (verified in code)

1. On 2026-12-16 the Claude Code auto mode classifier blocked `along issue create feat history-typed-entries ...`
   (category "Destructive or Unwanted Actions") although the user had asked for the ticket in chat. The classifier
   is outside this repo; Along controls only (a) what agents are told, (b) how skills phrase command use, and
   (c) which permission rules the user can apply.
2. Agent guidance: `skills/along-init/protocol.md` (source of the `AGENTS.md` managed block, 55 lines, 6126 bytes)
   has no word on auto mode or on running state commands one per call. Its size budget is 6144 bytes
   (`tests/test_context_budget.py` `test_protocol_md_hard_size_limit`, line ~89), so only 18 bytes are free: the core
   can carry one short rule and a pointer; the list of commands goes to `skills/along-init/protocol-reference.md`
   (rendered to `.along/PROTOCOL.md`; `tests/test_skills_and_scripts.py` `test_03b2_protocol_reference_matches_its_source`
   line ~336 keeps them in sync).
3. `AGENTS.md` is generated: its managed block must equal `scaffold.render_protocol_block(protocol.md, profile="standard")`
   (`tests/test_skills_and_scripts.py` `test_03b_managed_block_matches_its_source`, line ~299). Edit the template,
   then regenerate; never edit `AGENTS.md` by hand.
4. Skills: no skill chains state commands today (`git grep` over `skills/*/SKILL.md` for `&& along` / `; along` finds
   nothing). State commands appear in `skills/along-wrap/SKILL.md` (lines 22-27, 64), `skills/along-issue-sync/SKILL.md`
   (line 16), `skills/along-decision-sync/SKILL.md` (lines 39-44), `skills/along-commit/SKILL.md` (lines 25-26),
   `skills/along-team/SKILL.md` (line 189: `along start <slug>` "then" `along scratch init`). They need the explicit
   one-per-call rule and a test that keeps chaining out.
5. CLI: `scripts/along_exec.py` dispatches through the `native_routers` dict in `main()` (lines ~327-360) to
   `handle_*_command(repo_root, args)` functions exported from `scripts/alongkit/commands/__init__.py` (lines 16-74).
   There is no command that names the permission rule an along command needs (REQ-5).
6. Claude Code permission rule syntax in use: `Bash(git *)` (see `tests/fixtures/runtimes/claude/2.1.228/help.txt`
   lines 23 and 70). Settings support `allow` and `ask` arrays; `ask` takes precedence over `allow`.
7. `config/` holds reviewed repo files (`along-host-config.example.yaml`, `along-host-config.schema.json`); it is not
   installed into consumer repos, so consumers get the snippet from the CLI, not from the file.

## Design / Decisions

### D1. One source of truth: `scripts/alongkit/permissions.py`

```python
@dataclass(frozen=True)
class CommandRule:
    words: Tuple[str, ...]   # subcommand words after "along", e.g. ("plan", "draft")
    tier: str                # "allow" or "ask"
    reason: str              # one line, ASCII

RULES: Tuple[CommandRule, ...]          # order below is the render order
PUSH_ASK_PATTERNS: Tuple[str, ...]      # raw patterns (without the tool prefix) for `along commit` push
TIERS = ("allow", "ask", "none")

@dataclass(frozen=True)
class Classification:
    tier: str                    # "allow" | "ask" | "none"
    patterns: Tuple[str, ...]    # e.g. ("along issue", "along issue *"), empty for "none"
    reason: str

def rule_patterns(rule: CommandRule) -> Tuple[str, str]
def classify(words: Sequence[str]) -> Classification
def render_claude_settings(tool: str = "Bash") -> str
def render_table() -> str
```

`RULES` content (exact, in this order):

| words | tier | reason |
| --- | --- | --- |
| `("issue",)` | allow | `Issue entities in .along/ISSUES (create, update, show, find, sync, done, rename, supersede).` |
| `("issue", "delete")` | ask | `Deleting an issue is the user's decision.` |
| `("plan", "draft")` | allow | `Writes plan_status: needs-approval for an issue plan.` |
| `("plan", "status")` | allow | `Read-only plan and binding status.` |
| `("plan", "revise")` | allow | `Appends a correction to an approved plan.` |
| `("plan", "approve")` | ask | `Plan approval is the user's decision.` |
| `("start",)` | ask | `Binds this session to an issue; the user confirms.` |
| `("wrap",)` | allow | `Closes the bound issue: session log, HISTORY, projections, commit.` |
| `("history",)` | allow | `Appends or updates a .along/HISTORY.md line.` |
| `("commit",)` | allow | `Issue-bound commit through the typography and lint gates (no push).` |
| `("lint",)` | allow | `Commit-time checks on demand; read-only.` |

`PUSH_ASK_PATTERNS = ("along commit *--push*", "along commit -p*", "along commit * -p", "along commit * -p *")`.

`rule_patterns(rule)` returns `("along " + " ".join(words), "along " + " ".join(words) + " *")`: the bare form and the
form with arguments.

`classify(words)`:
1. Drop a leading `"along"` word if present; lower-case only the subcommand words used for matching.
2. If the first word is `commit` and any word equals `--push` or `-p` (or starts with `--push=`): return
   `Classification("ask", PUSH_ASK_PATTERNS, "Pushing to a remote is the user's decision.")`.
3. Otherwise pick the rule with the LONGEST `words` tuple that is a prefix of the input words (so
   `issue delete` wins over `issue`, `plan approve` over nothing). Return its tier, `rule_patterns(rule)`, reason.
4. No rule matches (also for an empty input): `Classification("none", (), "Not pre-approved; the runtime asks as usual.")`.

`render_claude_settings(tool="Bash")` returns `json.dumps(obj, indent=2) + "\n"` of:

```json
{
  "permissions": {
    "allow": ["Bash(along issue)", "Bash(along issue *)", "..."],
    "ask": ["Bash(along issue delete)", "Bash(along issue delete *)", "...", "Bash(along commit *--push*)"]
  }
}
```

`allow` = patterns of every `allow` rule in `RULES` order; `ask` = patterns of every `ask` rule in `RULES` order,
then `PUSH_ASK_PATTERNS`. Each pattern is wrapped as `f"{tool}({pattern})"`. `tool` must be `"Bash"` or `"PowerShell"`,
else `ValueError("tool must be Bash or PowerShell")`. No `Bash(along *)` wildcard is ever emitted.

`render_table()` returns one line per rule: `f"{tier:<6} {pattern_with_args:<28} {reason}"` (pattern with args is
`rule_patterns(rule)[1]`), then the push patterns as `ask` lines with the push reason.

Module header follows the alongkit convention (docstring, `from __future__ import annotations`, the
`if __name__ == "__main__": raise SystemExit(...)` library guard as in `scripts/alongkit/commands/common.py` lines 7-13).

### D2. CLI: `along permissions`

`scripts/alongkit/commands/permissions.py` with `build_parser()` (for `list`) and
`handle_permissions_command(repo_root: str, args: List[str]) -> int`:

- `along permissions` / `--help` / `-h` / `help`: print usage (below) and return 0.
- `along permissions list [--format table|claude-settings|json] [--tool Bash|PowerShell]`
  - `table` (default): `permissions.render_table()`.
  - `claude-settings`: `permissions.render_claude_settings(tool)`, printed with `sys.stdout.write` (no extra newline).
  - `json`: `json.dumps([{"words": " ".join(r.words), "tier": r.tier, "patterns": list(rule_patterns(r)), "reason": r.reason} for r in RULES] + [{"words": "commit --push", "tier": "ask", "patterns": list(PUSH_ASK_PATTERNS), "reason": ...}], indent=2)`.
- `along permissions rule [--json] [--] <along words...>`: parsed by hand (no argparse, the words may look like
  flags): strip a leading `--json` (sets json output), then a leading `--`; the rest are the words. With no words:
  raise `ValidationError("along permissions rule needs the command words, e.g. 'along permissions rule -- issue create'.")`.
  Output (text): `f"{c.tier}: {', '.join(tool_wrap(p) for p in c.patterns) or '(no rule)'} - {c.reason}"` with tool
  `Bash`; with `--json`: `{"tier", "patterns", "reason"}`.
- Unknown subcommand: raise `ValidationError(f"Unknown permissions subcommand '{sub}'. Run 'along permissions --help'.")`.
- The command reads and writes no file, needs no installation, and is NOT added to `_BOARD_COMMANDS`
  (`scripts/along_exec.py` line ~100).

Usage text (exact):

```text
Usage: along permissions <list|rule> [options]
  list [--format table|claude-settings|json] [--tool Bash|PowerShell]  Print the permission rules along commands need
  rule [--json] [--] <along words...>  Name the rule one along command needs (allow, ask or none)
```

### D3. Reviewed snippet file

`config/claude-permissions.along.json` = exact output of `along permissions list --format claude-settings` (LF line
endings, trailing newline). A test keeps file and render equal. The user copies the arrays into their own Claude Code
settings; the agent never writes `.claude/settings*.json` or any user/global settings, and `along update` / `along init`
are NOT changed to apply it.

### D4. Agent guidance

Core line in `skills/along-init/protocol.md` line 36 (exact replacement):

```markdown
- [gate: cli_safety] - file content via file tools, never heredocs or `python -c`; no global installs; one state-changing `along` command per call (see Auto Mode in `.along/PROTOCOL.md`).
```

To stay under 6144 bytes, two existing lines are shortened (exact replacements; meaning unchanged):
- line 8: `They reflect the state WHEN WRITTEN - verify named files/APIs/flags against the code.` ->
  `They may be stale: verify named files/APIs/flags against the code.`
- line 11: `Projections are compiled overviews and may lag or omit subproject details. Before reporting an entity as missing, search all nested contexts with `along issue find <slug>`.` ->
  `Projections may lag or omit subproject details: run `along issue find <slug>` before reporting an entity as missing.`

Net change +10 bytes: 6126 -> 6136 (<= 6144). Verified byte counts: old line-36 tail +85, line 8 -19, line 11 -56.

New section in `skills/along-init/protocol-reference.md`, inserted directly before `## Testing Invariants`
(line 168), exact text:

```markdown
## Auto Mode & Permission Rules

- Auto-mode classifiers (Claude Code auto mode and similar) judge each shell call on its own. When the user asked for the work, these `along` commands are expected and write only Along state: `along issue ...` (create, update, sync, done, rename, supersede), `along plan draft|status|revise`, `along wrap`, `along history append`, `along commit` (without `--push`), `along lint`.
- `along start`, `along plan approve`, `along issue delete` and `along commit --push` stay behind the user's confirmation.
- Run each state-changing `along` command alone, one per shell call: never chain it with `&&`, `;` or `||` to another command, and never chain it with `along start`.
- If a classifier still blocks a command the user asked for, report the block verbatim and ask the user; do not retry it through another tool or a hand edit of `.along/` files.
- `along permissions list --format claude-settings` prints the allow/ask rules for these commands; `along permissions rule -- <along words>` names the rule one command needs. The user applies the rules to their own settings; agents never edit permission settings.
```

### D5. Skills (REQ-2)

Add this exact line to each skill listed (position given per step):

```markdown
- Run each state-changing `along` command in its own shell call (no `&&`, `;` or `||` chaining); see Auto Mode in `.along/PROTOCOL.md`.
```

`skills/along-team/SKILL.md` line 189: replace `then \`along scratch init <slug> [--title <title>] [--steps <N>]\`,`
with `then, in a separate shell call, \`along scratch init <slug> [--title <title>] [--steps <N>]\`,`.

## Steps

### Step 1: Reproduction note (REQ-4)

**Files**: `.along/ISSUES/feat--along-command-permission-allowlist.md`

Append after `## Acceptance Criteria`:

```markdown
## Reproduction (2026-12-16)

- Runtime: Claude Code, auto mode. The user asked in chat for a ticket for typed HISTORY entries.
- Call: `along issue create feat history-typed-entries --title "..."` in one shell call that also chained a status update and `along start`.
- Result: blocked by the auto mode classifier, category "Destructive or Unwanted Actions"; no reason given.
- Regression guard: `tests/test_permissions.py` `test_issue_create_is_allowed_repro_2026_12_16` keeps `along issue create` in the allow tier; the one-call rule is checked by `test_skills_and_protocol_never_chain_state_commands`.
```

### Step 2: Rule table module (REQ-5)

**Files**: `scripts/alongkit/permissions.py` (new)

Implement D1 exactly: `CommandRule`, `Classification`, `RULES`, `PUSH_ASK_PATTERNS`, `TIERS`, `rule_patterns`,
`classify`, `render_claude_settings`, `render_table`. Standard library only (`dataclasses`, `json`, `typing`).

### Step 3: CLI router (REQ-5)

**Files**: `scripts/alongkit/commands/permissions.py` (new), `scripts/alongkit/commands/__init__.py`,
`scripts/along_exec.py`

- New module per D2.
- `commands/__init__.py`: add `from .permissions import handle_permissions_command` (after the `.orchestrator`
  import, line ~39) and `"handle_permissions_command"` to `__all__` (alphabetical, after `"handle_patch_command"`).
- `along_exec.py`:
  - import list (lines 21-50): add `handle_permissions_command` after `handle_patch_command`.
  - `native_routers` in `main()` (lines ~327-360): add `"permissions": handle_permissions_command,` after `"patch"`.
  - `print_help()` (lines 107-205), in "Entity Management Commands" after the `budget`/`context-budget` lines, add:
    `  permissions    Permission rules along commands need under auto mode (list [--format claude-settings], rule -- <words>)`
  - Do NOT add `permissions` to `_BOARD_COMMANDS`.

### Step 4: Reviewed snippet (REQ-3)

**Files**: `config/claude-permissions.along.json` (new)

Run `python scripts/along_exec.py permissions list --format claude-settings` and save its stdout as this file with
the Write tool (copy the text; no shell redirection). It must parse as JSON and equal the render (Step 6 test).

### Step 5: Guidance in the protocol and skills (REQ-1, REQ-2)

**Files**: `skills/along-init/protocol.md`, `skills/along-init/protocol-reference.md`, `skills/along-wrap/SKILL.md`,
`skills/along-issue-sync/SKILL.md`, `skills/along-decision-sync/SKILL.md`, `skills/along-commit/SKILL.md`,
`skills/along-team/SKILL.md`, then regenerated `AGENTS.md` and `.along/PROTOCOL.md`

1. `protocol.md`: the three exact replacements of D4 (lines 8, 11, 36). Then check `wc -c skills/along-init/protocol.md`
   prints 6136 (must be <= 6144).
2. `protocol-reference.md`: insert the D4 section before `## Testing Invariants`.
3. Skills, D5 line placement:
   - `along-wrap/SKILL.md`: as the first bullet under `## Mandatory Execution Flow` (line 43) before the numbered list.
   - `along-issue-sync/SKILL.md`: directly after the fenced `along issue sync` block under `## Usage` (line ~16).
   - `along-decision-sync/SKILL.md`: directly after the fallback line under `## CLI Helper` (line ~44).
   - `along-commit/SKILL.md`: directly after the usage fence under `## Usage` (line ~27).
   - `along-team/SKILL.md`: the line-189 replacement of D5.
4. Regenerate the projections: `along init . --no-hooks --no-migrate --no-rules --no-git` from the repo root.
   Then `git diff --stat`: only `AGENTS.md` (managed block) and `.along/PROTOCOL.md` may change besides the files you
   edited. If anything else changed (for example `CLAUDE.md`, `.gitattributes`, `.cursor/`), restore it with
   `git checkout -- <path>` and report it.

### Step 6: Tests

**Files**: `tests/test_permissions.py` (new), `tests/test_subcommand_help.py`

`tests/test_permissions.py` starts with the standard runner guard (copy lines 1-28 pattern of
`tests/test_subcommand_help.py`: `ALONG_TEST_RUNNER` check, `TESTS_DIR` on `sys.path`, `import hermetic`,
`from alongkit import permissions, proc`). `REPO_ROOT` = parent of `tests/`. Tests:

| Test | Asserts |
| --- | --- |
| `test_issue_create_is_allowed_repro_2026_12_16` | `classify(["issue","create","feat","history-typed-entries","--title","X"])` -> tier `allow`, patterns `("along issue", "along issue *")` |
| `test_start_plan_approve_issue_delete_ask` | `["start","x"]`, `["plan","approve","x"]`, `["issue","delete","x"]` -> tier `ask` |
| `test_plan_draft_status_revise_allow` | each -> `allow`; `["plan","rework","x"]` -> `none` |
| `test_commit_push_asks_plain_commit_allows` | `["commit","msg","--push"]`, `["commit","-p","msg"]` -> `ask` with `PUSH_ASK_PATTERNS`; `["commit","msg"]` -> `allow` |
| `test_leading_along_word_is_ignored` | `classify(["along","wrap","x"]).tier == "allow"` |
| `test_unlisted_and_empty_are_none` | `["config","set","--runtime","x"]`, `["env","up"]`, `[]` -> `none`, patterns `()` |
| `test_render_never_emits_global_wildcard` | parsed `render_claude_settings()`: no entry equals `Bash(along *)` or `Bash(along)`; every entry starts with `Bash(along ` |
| `test_ask_contains_every_ask_rule_and_push` | every `ask` rule's two patterns and all `PUSH_ASK_PATTERNS` are in `ask`; no `ask` pattern is in `allow` |
| `test_render_powershell_tool_and_rejects_other` | `render_claude_settings("PowerShell")` entries start with `PowerShell(along `; `render_claude_settings("Shell")` raises `ValueError` |
| `test_snippet_file_matches_render` | `json.load(config/claude-permissions.along.json) == json.loads(render_claude_settings())` and the file text equals the render with `\r\n` normalized |
| `test_cli_list_claude_settings_and_writes_nothing` | in `tmp = hermetic.make_repo_fixture(prefix="along-permissions-test-")` with `env = hermetic.isolated_home_env()`, run `[sys.executable, ALONG_EXEC, "permissions", "list", "--format", "claude-settings"]` via `proc.run_capture(..., cwd=tmp, env=env, timeout=60)`: exit 0, stdout parses and equals the render; a sha256 snapshot of `tmp` (same helper as `_snapshot` in `test_subcommand_help.py`) is unchanged; `shutil.rmtree(tmp)` in `tearDown` |
| `test_cli_rule_reports_tier` | same fixture: `permissions rule -- issue create feat x` -> exit 0, stdout starts with `allow: Bash(along issue), Bash(along issue *)`; `permissions rule --json -- start x` -> JSON `tier == "ask"`; `permissions rule` -> exit 2 |
| `test_skills_and_protocol_never_chain_state_commands` | for `skills/*/SKILL.md`, `skills/along-init/protocol.md`, `skills/along-init/protocol-reference.md`: no line matches `CHAIN_RE` (below) |

```python
STATE_CMD = r"along\s+(?:issue\s+(?:create|update|done|delete|rename|supersede|sync)|plan\s+(?:draft|approve|revise|rework)|start|wrap|history\s+append|session\s+(?:create|wrap)|decision\s+(?:create|sync)|milestone\s+(?:create|sync)|commit)\b"
CHAIN_RE = re.compile(STATE_CMD + r"[^\n`]*?(?:&&|\|\||;)\s*along\s+")
```

The test reports offending `path:line` pairs in the failure message.

`tests/test_subcommand_help.py`: add `"permissions": ["list", "rule"],` to `ROUTERS` (after `"patch"`, line ~46), so
`--help` after each subcommand prints usage and writes nothing.

### Step 7: CLI reference

**Files**: `docs/topic--cli-reference.md`

Add `### \`along permissions\`` after the `### \`along patch\`` section (before `---` at line ~417), same shape as the
patch section: one sentence ("Prints the permission rules along commands need under auto mode; reads and writes no
file."), a `- **Subcommands**:` list with `list` and `rule` (D2 wording), and a `- **Usage**:` bash fence:

```bash
along permissions list
along permissions list --format claude-settings
along permissions rule -- issue create feat my-slug
```

Mention that the user applies the rules to their own settings and that `config/claude-permissions.along.json` is the
reviewed copy in the Along repo. Bump the front matter `updated:` to the implementation date.

## Verification Plan

Run in order from the repo root; each must pass before the next:

1. `python -m compileall -q scripts/alongkit/permissions.py scripts/alongkit/commands/permissions.py` -> no output.
2. `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_permissions.py tests/test_subcommand_help.py tests/test_context_budget.py tests/test_skills_and_scripts.py tests/test_gates_traceability.py tests/test_cli_argparse.py tests/test_scaffold_profiles.py -q` -> all pass.
3. `along permissions list --format claude-settings` -> same text as `config/claude-permissions.along.json`.
4. `along lint --worktree` -> no findings in the changed files.
5. `along sanitize` -> clean.
6. `git diff --stat` -> only the Touches files changed.

Manual check (user, not the executor): apply the snippet to the user's own Claude Code settings, open a new auto mode
session, ask for a test ticket: `along issue create` runs without a classifier block. Record the result in the ticket.

## Requirement -> Step map

| Requirement | Step |
| --- | --- |
| REQ-1 AGENTS.md documents expected commands | 5 (core line + PROTOCOL.md section, regenerated AGENTS.md) |
| REQ-2 one state command per call in instructions and skills | 5, 6 (`test_skills_and_protocol_never_chain_state_commands`) |
| REQ-3 snippet proposed, user applies | 4, 6 (`test_snippet_file_matches_render`), D3 |
| REQ-4 reproduction captured | 1, 6 (`test_issue_create_is_allowed_repro_2026_12_16`) |
| REQ-5 CLI names the rules | 2, 3, 6, 7 |

## Definition of done

- [ ] `AGENTS.md` (regenerated) carries the one-call rule and points to `Auto Mode & Permission Rules` in `.along/PROTOCOL.md`, which lists the expected commands (REQ-1, REQ-2)
- [ ] The five skills carry the one-call line; the chaining test passes (REQ-2)
- [ ] `config/claude-permissions.along.json` exists, equals the render, and no settings file was edited (REQ-3)
- [ ] Reproduction section is in the ticket (REQ-4)
- [ ] `along permissions list` and `along permissions rule` work and are documented (REQ-5)
- [ ] `skills/along-init/protocol.md` is <= 6144 bytes; affected tests pass; `along lint` and `along sanitize` are clean

## Decisions taken

1. Snippet scope: allow `along issue`, `along plan draft|status|revise`, `along wrap`, `along history`, `along commit`,
   `along lint` (`along issue sync` is covered by `along issue`). (default, operator may override)
2. `along start` and `along plan approve` stay behind confirmation as `ask` rules. (default, operator may override)
3. Added beyond the default list, as `ask`: `along issue delete` (the allow rule for `along issue` would otherwise
   cover it) and `along commit --push` / `-p` (remote side effect). (default, operator may override)
4. Snippet location: `config/claude-permissions.along.json`, generated from `alongkit.permissions`; the user applies
   it; `along update` does not. (default, operator may override)
5. Tool prefix: the reviewed file uses `Bash(...)`; `--tool PowerShell` prints the same rules for the PowerShell tool,
   unverified against Claude Code's PowerShell rule matching, so it is not in the reviewed file. (default, operator may override)
6. Guidance placement: one rule in the core (`protocol.md`, budget-bound), the command list in `.along/PROTOCOL.md`.
   (default, operator may override)

## Do not

- Do not edit `AGENTS.md` or `.along/PROTOCOL.md` by hand; regenerate them (Step 5.4).
- Do not write `.claude/settings.json`, `.claude/settings.local.json`, `~/.claude/*` or any permission setting, and do
  not make `along update`/`along init` apply the snippet.
- Do not emit a global `Bash(along *)` rule.
- Do not touch files of other tickets (`scripts/alongkit/lifecycle.py`, `scripts/alongkit/gates.py`, the lifecycle
  branch of `along_exec.py`), projections by hand, or existing tests other than adding the `ROUTERS` entry.
- Do not raise the 6144-byte budget in `tests/test_context_budget.py`.

## Risks & Edge Cases

- The classifier may still block despite allow rules or guidance: Along cannot change it; the ticket records the
  manual check, and a remaining block is reported to the user verbatim.
- Claude Code pattern matching: `Bash(along issue *)` needs the bare form too for `along lint`/`along wrap`-style calls
  without arguments, hence both patterns per rule.
- `along permissions rule commit --help` is intercepted by the router help (`_wants_help`, `along_exec.py` line ~212);
  words after `--` are not, so the usage text and docs use `--`.
- Dev invocations (`python scripts/along_exec.py ...`) are not covered by the rules; skills and agents use `along`.
- Protocol budget: 8 bytes headroom after this change; a later ticket that adds core text must shorten other lines.
