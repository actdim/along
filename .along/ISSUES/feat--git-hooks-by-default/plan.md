# Plan: install the git hooks with the repository setup

Execution Mode: Role-Based
Order: 1
Depends on: none
Touches: `scripts/alongkit/gitgates.py`, `scripts/along_init.py`, `scripts/along_update.py`, `scripts/along_hook.py`, `scripts/alongkit/commands/doctor.py`, `tests/test_git_gate_enforcement.py`, `tests/test_git_hooks_by_default.py` (new), docs, one new ADR

## Problem & Root Cause (verified in code)
- `gitgates.install_hooks` is called only from `scripts/along_hook.py:116` (`along hooks install --git`). `along_init.run_pipeline`
  and `along_update.apply_migration_to_context` set up merge drivers and never the git hooks. This is by decision:
  ADR-2026-09-29--opt-in-git-hooks-supersede-zero-git-hooks.
- `gitgates.hook_script` writes the absolute path of the current Python and of `along_exec.py`, then calls `exec`. A missing
  path ends the hook with an error, so git refuses the commit.

Checked on 2026-12-28 on Windows in a throwaway repository, with the hooks installed by hand:
- A commit without an issue reference is refused, also from a linked worktree; one with `(refs #slug)` passes.
- A merge commit and a `fixup!` commit pass (`EXEMPT_SUBJECT_RE`; it also lists `Revert "`, not tested).
- With a missing Python path every commit fails.
- Time: about 1 second per commit there. In the Along repository `gates check --hook pre-commit` alone takes 2.7 seconds.

Not checked: Linux, submodules, and commits made from an IDE or another git client.

## Design / Decisions
- **Default on**: `along init` and `along update` call `gitgates.install_hooks` for the root of the git repository, next to
  `along git setup`. A global install (`install.py`) still touches no repository, and nothing is set through the global
  git configuration.
- **Existing hooks**: the current behaviour stays. A foreign hook is kept as `<hook>.pre-along` and runs first. With
  `core.hooksPath` nothing is written and the commands for the hook manager are printed.
- **Opting out**, checked in this order:
  1. `--no-git-hooks` for one run. `--no-hooks` implies it; `--no-git` in `along init` as well.
  2. One clone: git config `along.hooks=false`. `along hooks install --git --uninstall` sets it, so an update does not
     bring the hooks back; `along hooks install --git` clears it.
  3. The whole repository: `git: {hooks: false}` in `.along/config.yaml`.
- **Missing engine**: the hook checks that its Python and engine files exist. If not, it prints one warning with the repair
  command and exits 0. Blocking every commit after Along was removed or Python was updated does more harm than one
  unchecked commit, and CI still checks it. A real gate violation still blocks.
- **Not a full barrier**: `git commit --no-verify` skips git hooks. The docs must say so and keep CI as the layer that
  covers every commit. Reading command text to stop it is ruled out by ADR-2026-12-23--gates-never-read-command-text.
- A new ADR records this and supersedes ADR-2026-09-29--opt-in-git-hooks-supersede-zero-git-hooks.

## Steps

### Step 1: Record the decision
- Write the ADR through `along decision create` and mark the old one as superseded the way the CLI supports it.

### Step 2: Failing tests
**Files**: `tests/test_git_hooks_by_default.py`, `tests/test_git_gate_enforcement.py`
- `along init` in a new repository: both hooks present; a raw `git commit` without a reference is refused, one with a
  reference passes.
- `along update` in a repository without the hooks installs them; a second run reports no change.
- Each way of opting out, and an update after `--uninstall`: no hooks.
- An existing foreign `pre-commit` runs first, and its failure blocks the commit. `core.hooksPath`: nothing written.
- `--dry-run` writes nothing and reports the plan. `along init --json` still prints valid JSON only.
- A folder without git, a nested context, a linked worktree and a submodule: one set of hooks in the right place, no error.
- Missing Python and missing engine: the commit succeeds with a warning. A path with a space works.
- Merge, revert and `fixup!` commits pass.
- Tests use throwaway repositories and an isolated home, and never the hooks of the Along checkout.

### Step 3: The hook script and the opt-out
**Files**: `scripts/alongkit/gitgates.py`, `scripts/along_hook.py`
- `hook_script`: test both paths before `exec`, warn on stderr and exit 0 when one is missing. Plain POSIX `sh`, LF line
  ends, no `bash` features: Git for Windows runs it with its own `sh`.
- `hooks_opt_out(repo_root)` returns the reason or None. `install_hooks` stays the single writer.
- `--uninstall` sets the clone's opt-out, `install --git` clears it. Neither changes `.along/config.yaml`.

### Step 4: Init and update
**Files**: `scripts/along_init.py`, `scripts/along_update.py`
- Add the step to `run_pipeline` after `git setup`, and in `apply_migration_to_context` next to `along_merge.setup`, only
  at a git boundary. Honour `--dry-run`.
- Report one line: installed, updated, already up to date, kept the existing hook, or skipped with the reason. On a first
  install, say that commits now need an issue reference and how to opt out.
- A failure to write the hooks is a warning and does not stop init or update.

### Step 5: Doctor
**Files**: `scripts/alongkit/commands/doctor.py`
- Hooks missing without an opt-out: keep the warning and name `along update`. With an opt-out: an info line with its source.
- Warn when the paths inside an installed hook no longer exist, because its commits are not checked.

### Step 6: Documentation
**Files**: `docs/topic--runtime-hooks-and-gates.md` (invariant 1 and the "Advisory runtimes" paragraph), `docs/topic--cli-reference.md` (`along git`, `along hook install --git`, init and update flags), `docs/topic--declarative-gates-and-traceability.md`, `docs/topic--setup-and-workflow.md`, `README.md`, `skills/along-init/SKILL.md`, `skills/along-update/SKILL.md`, `CHANGELOG.md`
- Replace "opt-in" with the new default, the opt-outs, and the `--no-verify` limit.
- State that hooks belong to one clone: colleagues who do not run Along get none, and their commits are checked in CI.

## Verification
- `python .along/scripts/test.py tests/test_git_hooks_by_default.py -q` and
  `python .along/scripts/test.py tests/test_git_gate_enforcement.py -q`, then the full suite.
- Manual on Windows and Linux: `along init` in an empty repository, then a raw `git commit` with and without a reference.
- In the Along repository: run `along update`, then commit through `along commit` and compare the time with before.
- Windows and Linux: the `python` CI job (`[ci: python]`).

## Out of scope
- Refusing an issue reference that names no existing issue: `debt--commit-binding-unknown-issue`.
- Removing hooks from repositories when Along is uninstalled from the machine. `bug--uninstall-leaves-runtime-hooks` leaves
  them out as well; with this change they no longer block commits.
- Adding the CI job to other repositories, and making the checks faster.
