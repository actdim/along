# Plan: shared-checkout branch guard

Issue: `feat--shared-checkout-branch-guard` (priority high, tags gates, risk, git).
Status: draft, awaiting operator approval.

Execution Mode: Direct (revised at start, 2026-12-21). The change crosses hooks, session
state, the commit engine, git hooks and the protocol text, but every step depends on the
previous one (gate -> drift check -> protocol -> docs), so one agent ran them in sequence
with the full suite as the review gate.

Implementation notes (revised): linked worktrees are detected with `git rev-parse
--git-dir --git-common-dir` (they differ in a linked worktree) instead of
`containment._worktree_main_checkout`, which needs the worktree toplevel first. The core
`protocol.md` trim removed duplicates only (the bypass clause repeated in "Stay in scope",
"provider-agnostically", "no stubs", the doubled `along issue find`).
`head_switch_protection` is tier `process` (like `destructive_command`), not `invariant`:
an invariant cannot be shadowed per repo or bypassed with the user's consent, and a
single-agent repo may legitimately turn the gate off. `head_switch_drift` is `advisory`
for the Stop warning; the commit-time refusal does not depend on the tier.

## 1. Current state (verified in code, 2026-12-20)

- No gate looks at commands that move HEAD. `shellparse.py` gives the parsing pieces:
  `split_segments()` (quote-aware, `;` `&&` `||` `|` chains), `words()`, `git_subcommand()`
  (strips `git -C <dir>`, `-c k=v` and other global options, returns the effective cwd).
- The closest existing gate is `destructive_command` (`default_gates.yaml:90`,
  `predicates.check_destructive_command` at `predicates.py:1365`, logic in
  `hooks/deletion.py`). It holds a command with `GateDecision.ASK` in interactive sessions
  and `GateDecision.DENY` in autonomous ones (`containment.is_autonomous`). The new gate
  copies this shape: one module with a `find_problem(command, cwd, repo_root)` function,
  one predicate, one catalogue entry.
- `predicates.py` already tracks `cd` / `Set-Location` between segments
  (`_command_base_cwd`, `_CD_COMMANDS`) and unwraps `bash -c` / `pwsh -Command` / `cmd /c`
  (`_extract_nested_shell_script`).
- Worktree detection exists: `containment._worktree_main_checkout(root)` reads the `.git`
  file of a linked worktree. `alongkit/worktree.py:516-519` creates worktrees with
  `git worktree add [-b]`; that never moves HEAD of the main checkout.
- Session binding: `session.bind_session()` (`session.py:429`), called by `along start`
  (`commands/lifecycle.py:277`). Per-slug state: `session.load_state` / `save_state`
  (`session.py:202`, `.along/.session/<slug>/state.json`). Neither records a branch.
  `lifecycle.py:876` already reads the branch with `git rev-parse --abbrev-ref HEAD`.
- Commit paths: `scripts/along_commit.py` (`main()`, gates at lines 175-205) and the git
  hooks `along gates check --hook pre-commit|commit-msg` (`commands/gates.py:176-181`,
  `gitgates.check_commit_msg`). The commit-msg hook sees the message, so it can read the
  `(refs #slug)` binding even for a raw `git commit`.
- Stop advisories exist with `tier: advisory`, `warn` in every profile
  (`wrapped_work_uncommitted`, `default_gates.yaml:259`).
- The gate catalogue is checked both ways against `[gate: <id>]` badges in the prose
  (`along hook verify`); `docs/topic--runtime-hooks-and-gates.md:107` states the gate count
  (35).
- Size limit: `skills/along-init/protocol.md` (the `AGENTS.md` core block) is 6136 bytes;
  `tests/test_context_budget.py:90` fails above 6144. Only 8 bytes are free.

## 2. Design

### 2.1 Gate `head_switch_protection` (PreToolUse, shell tools)
New module `scripts/alongkit/hooks/headswitch.py` with
`find_problem(command, cwd, repo_root) -> Optional[str]`, segment by segment.

Held (moves HEAD of the checkout the command runs in to another branch or commit):
- `git switch ...` in any form except `git switch <current-branch>` (no-op).
- `git checkout -b|-B|--orphan <name> [start]`, `git checkout --detach [ref]`,
  `git checkout -` (previous branch).
- `git checkout <ref>` where `<ref>` resolves to a commit (`git rev-parse --verify --quiet
  <ref>^{commit}` in the effective cwd) and no pathspec follows; `<ref>` equal to the current
  branch or `HEAD` is a no-op and passes.
- `git branch -m|-M <new>` (one argument: renames the current branch) and
  `git branch -m|-M <current> <new>`.
- `git bisect start` (detaches HEAD).
- `gh pr checkout <n>` (switches the branch).

Allowed:
- File restores: `git checkout -- <paths>`, `git checkout <ref> -- <paths>`,
  `git checkout <ref> <path...>`, `git checkout -p`, `git restore ...`.
- `git checkout <name>` when `<name>` does not resolve to a commit (git treats it as a path).
- Read-only forms: `git branch`, `git branch -vv|-a|--list|--show-current`, `git log <ref>`,
  `git show <ref>`, `git switch --help`.
- `git branch <name> [start]` (creates without switching), `git branch -d|-D <other>`,
  `git branch -m <other> <new>` (not the current branch).
- `git worktree add [-b <name>] <path> [start]` (a separate checkout).
- Any command whose effective cwd is inside a linked worktree
  (`containment._worktree_main_checkout` returns a path): the worktree is its own checkout.

Unwrapping and cwd: reuse `_command_base_cwd`, the `cd` tracking and nested shell unwrap
from `predicates.py`; resolve `git -C <dir>` through `shellparse.git_subcommand`. A segment
that cannot be parsed (`words()` returns None) or whose ref is a command substitution
(`SUBST`) is held, as `destructive_command` does for unexpandable targets.

Decision: ASK in interactive sessions (the runtime shows the user a permission prompt),
DENY in autonomous ones. Message:
`HEAD SWITCH [gate: head-switch-protection]: '<segment>' moves <checkout> from <current>
to <target>. The checkout is shared with other agents. Commit on the current branch, or
use 'along worktree create <slug>' for branch work.`

Predicate `check_head_switch` in `predicates.py` next to `check_destructive_command`;
catalogue entry in `default_gates.yaml` after `destructive_command`: `tier: invariant`,
profiles strict/standard/light `block`, `enforcement: [runtime]`, tools
`[run_command, execute_command, bash, shell]`.

### 2.2 Branch drift check (all runtimes, including ones without hooks)
- `along start <slug>` records `branch` and `head` in the per-slug state
  (`session.save_state`) and in the session binding. Inside a worktree it records the
  worktree's branch.
- New helper `session.branch_drift(repo_root, slug) -> Optional[Tuple[str, str]]`
  returns `(recorded, current)` when they differ; None when nothing is recorded (old
  sessions) or the branches match.
- `along_commit.py`: after the active issue is resolved and before staging, refuse on drift:
  `[Error] Branch drift: issue <slug> started on '<recorded>', the checkout is now on
  '<current>'. Switch back, or re-run 'along start <slug>' to accept the new branch.`
  Exit code 2. `-n --reason` does not skip this check (it is not a quality gate).
- `gitgates.check_commit_msg`: same check for the slug named in the message, so a raw
  `git commit` gets it too when the hooks are installed.
- Stop advisory `head_switch_drift` (`tier: advisory`, `warn` in all profiles, event
  Stop): warns when the bound session's slug shows drift. It names both branches; it does
  not block.

### 2.3 Protocol text
- `skills/along-init/protocol-reference.md` (becomes `.along/PROTOCOL.md`): new subsection
  "Branches in a shared checkout": commit on the branch that is checked out; never create
  and switch, or switch, a branch in a shared checkout unless the user asks in chat; use
  `along worktree create <slug>` / `along start --worktree` for branch work; this overrides
  generic runtime advice such as "branch first on the default branch"; drift is refused at
  commit time.
- `skills/along-init/protocol.md` (core): add `[gate: head-switch-protection]` to the gate
  list, one short line pointing to the reference section. The 8 free bytes are not enough:
  shorten existing wording in the same file by the needed amount without dropping any rule
  or badge (candidates: the Gates intro sentence, duplicated words in the cli_safety line).
  Raising the 6144 B ceiling is not part of this plan; if trimming is not possible without
  losing meaning, stop and ask the operator.
- Refresh the repo copies through `along init` (managed block of `AGENTS.md`,
  `.along/PROTOCOL.md`); never hand-edit the managed block.

### 2.4 Docs
- `docs/topic--runtime-hooks-and-gates.md`: new section next to 2.11 (destructive command)
  describing held and allowed forms, ASK/DENY, worktree exemption and the drift check;
  add a row to the gate table (line ~341); update the gate count at line 107 (35 -> 37:
  `head_switch_protection` and `head_switch_drift`).
- `docs/topic--declarative-gates-and-traceability.md` if it lists gates by id.

## 3. Steps
1. `headswitch.py` + table-driven tests `tests/test_head_switch_gate.py` (held list,
   allowed list, chains, `git -C`, `cd x &&`, `bash -c`, `pwsh -Command`, `Set-Location`,
   SUBST, broken quoting). Real temp git repos via the hermetic helpers for the
   ref-resolution cases and the linked-worktree exemption.
2. Predicate + catalogue entry; `along hook verify` passes with the new badge.
3. Branch recording in `along start`; `session.branch_drift`; refusal in `along_commit.py`
   and `gitgates.check_commit_msg`; tests (start on main, switch, commit refused; re-start
   accepts; no recorded branch passes; worktree session passes).
4. Stop advisory `head_switch_drift` + test.
5. Protocol text (2.3) and `along init` refresh; `tests/test_context_budget.py` stays green.
6. Docs (2.4); `along kb sync --check`; `along sanitize`.
7. Full test run `python .along/scripts/test.py`; `along doctor` lists both gates and
   shows no new warnings.

## 4. Risks and open points
- `git checkout <name>` is ambiguous between a branch and a path; the plan follows git's own
  rule (ref wins when it resolves and no `--` is given). A file and a branch with the same
  name are held; the user can answer the prompt.
- Interactive ASK depends on the runtime: on runtimes without a permission prompt the
  adapter maps ASK to DENY (as for `destructive_command`); check each adapter in
  `hooks/adapters/` during step 2.
- Drift refusal can surprise a user who switched branches on purpose. The message gives
  the one-command way out (`along start <slug>`).
- Protocol size: trimming `protocol.md` touches every repo on the next `along init`; keep
  the trim minimal and review the diff.
- Out of scope: commands that move a branch tip without switching (`reset`, `rebase`,
  `merge`, `pull`); `destructive_command` already covers `reset --hard`.

## 5. Done when
All acceptance criteria of the issue are checked, both gates appear in `along doctor`,
`along hook verify`, `test_context_budget`, `kb sync --check` and the full test run pass.
