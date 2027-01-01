# Living Plan: task--pnpm-12-support

Execution Mode: Direct (small independent edits; the cause of each is already reproduced)

## Context

Facts are in the issue. Each one was checked with pnpm 12.23.0 in scratch copies on 2026-12-31. With `allowBuilds: { esbuild: false }` the install, type check, 29 UI tests and Vite build passed, and the lockfile stayed the same.

## Decisions

- `esbuild: false`: its install script stays off, as it was under pnpm 10. The build works without it, and no dependency script gets to run.
- `engines.pnpm: ">=12"` instead of `packageManager`: a minimum version, not an exact pin that needs a change for each pnpm release. pnpm 10 then refuses to install in this package.
- `pnpm/action-setup@v6` with `version: 12`: it supports pnpm 12 and keeps `actions/setup-node` and its cache as they are.

## Steps

1. `packages/dashboard-ui/pnpm-workspace.yaml` (new): `allowBuilds` with `esbuild: false`. `packages/dashboard-ui/package.json`: `engines.pnpm`.
2. `.github/workflows/tests.yml`: `pnpm/action-setup@v6`, `version: 12`.
3. `dashboard/app.py`: resolve pnpm with `shutil.which("pnpm")`; print the existing warning when it is missing.
4. `scripts/alongkit/repo.py`: one helper that says whether a `pnpm-workspace.yaml` declares `packages`; use it in `monorepo_root_markers`, `hooks/predicates.py` (`_is_workspace_root`) and `rules.py` (`detect_required_rules`).
5. `scripts/alongkit/runtime_inventory.py`: also search `<PNPM_HOME>/global/<slot>/<install>/node_modules`.
6. Tests: `tests/test_subproject_model.py`, `tests/test_rules.py`, `tests/test_worktree.py`, `tests/test_doctor_runtimes.py`, and a dev mode test.
7. Docs: `packages/dashboard-ui/docs/topic--setup-and-workflow.md` (pnpm 12), `docs/topic--architecture.md` (when `pnpm-workspace.yaml` marks a workspace); recompile generated docs.

## Verification

- Fresh copy of `packages/dashboard-ui`: clean install with the frozen lockfile, type check, tests, build; compare the lockfile.
- `npm run build` in the repository; no root lockfile appears.
- `python .along/scripts/test.py -q` after the last edit.
- The CI job itself runs only after a push with a `[ci: dashboard-ui]` marker.

## Verify policy

required: `python .along/scripts/test.py -q` after the last edit.

## Out of scope

- Dependency upgrades, a root pnpm workspace, Node.js version changes.
- The failing `Python 3.13 / windows-latest` CI job of 2026-12-29.

## Revision 2 (2026-12-31T16:41:51Z, ExitPlanMode)

# Living Plan: task--pnpm-12-support

Execution Mode: Direct (small independent edits; the cause of each is already reproduced)

## Context

The developer machine runs pnpm 12.23.0, while the repository still targets pnpm 10. Facts are in the issue. Each one was checked with pnpm 12.23.0 in scratch copies on 2026-12-31. With `allowBuilds: { esbuild: false }` the install, type check, 29 UI tests and Vite build passed, and the lockfile stayed the same.

## Decisions

- `esbuild: false`: its install script stays off, as it was under pnpm 10. The build works without it, and no dependency script gets to run.
- `engines.pnpm: ">=12"` instead of `packageManager`: a minimum version, not an exact pin that needs a change for each pnpm release. pnpm 10 then refuses to install in this package.
- `pnpm/action-setup@v6` with `version: 12`: it supports pnpm 12 and keeps `actions/setup-node` and its cache as they are.

## Steps

1. `packages/dashboard-ui/pnpm-workspace.yaml` (new): `allowBuilds` with `esbuild: false`. `packages/dashboard-ui/package.json`: `engines.pnpm`.
2. `.github/workflows/tests.yml`: `pnpm/action-setup@v6`, `version: 12`.
3. `dashboard/app.py`: resolve pnpm with `shutil.which("pnpm")`; print the existing warning when it is missing.
4. `scripts/alongkit/repo.py`: one helper that says whether a `pnpm-workspace.yaml` declares `packages`; use it in `monorepo_root_markers`, `hooks/predicates.py` (`_is_workspace_root`) and `rules.py` (`detect_required_rules`).
5. `scripts/alongkit/runtime_inventory.py`: also search `<PNPM_HOME>/global/<slot>/<install>/node_modules`.
6. Tests: `tests/test_subproject_model.py`, `tests/test_rules.py`, `tests/test_worktree.py`, `tests/test_doctor_runtimes.py`, and a dev mode test.
7. Docs: `packages/dashboard-ui/docs/topic--setup-and-workflow.md` (pnpm 12), `docs/topic--architecture.md` (when `pnpm-workspace.yaml` marks a workspace); recompile generated docs.

## Verification

- Fresh copy of `packages/dashboard-ui`: clean install with the frozen lockfile, type check, tests, build; compare the lockfile.
- `npm run build` in the repository; no root lockfile appears.
- `python .along/scripts/test.py -q` after the last edit.
- The CI job itself runs only after a push with a `[ci: dashboard-ui]` marker.

## Verify policy

required: `python .along/scripts/test.py -q` after the last edit.

## Out of scope

- Dependency upgrades, a root pnpm workspace, Node.js version changes.
- The failing `Python 3.13 / windows-latest` CI job of 2026-12-29.
