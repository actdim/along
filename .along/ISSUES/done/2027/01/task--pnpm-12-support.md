---
protocol: along
protocol_version: "4.9.1"
slug: pnpm-12-support
type: task
status: done
completed: 2027-01-01
priority: high
created: 2026-12-31
updated: 2027-01-01
agent: claude-code
tags: [pnpm, dashboard, ci]
blocked_by: []
related: []
plan_status: approved
---

# Support pnpm 12 in the dashboard build, CI and engine

## Problem
The developer machine runs pnpm 12.23.0, while the repository still targets pnpm 10. Checked on 2026-12-31 with pnpm 12.23.0 on Windows, in scratch copies:

1. A clean `pnpm --prefix packages/dashboard-ui install --frozen-lockfile` exits 1 with `ERR_PNPM_IGNORED_BUILDS` (`esbuild@0.25.12`). pnpm 12 requires an explicit decision on dependency build scripts, and the package has none.
2. `dashboard/app.py` (`run_dev_mode`) starts `pnpm.cmd` on Windows. pnpm 12 installed through mise is a native `pnpm.exe` and there is no `pnpm.cmd`, so `npm run dev` does not start Vite.
3. CI (`.github/workflows/tests.yml`) installs pnpm 10 through `pnpm/action-setup@v3`; the setup page of the dashboard asks for pnpm 10.x.
4. pnpm 12 keeps package settings in `pnpm-workspace.yaml`, also for a single package. Along takes any such file for a monorepo root (`repo.monorepo_root_markers`, `predicates._is_workspace_root`, `rules.RULE_SIGNATURES`). The settings file needed for item 1 would attach `platforms/monorepo.md` to this repository.
5. `runtime_inventory.npm_package_of` looks for global pnpm packages in `<PNPM_HOME>/global/<n>/node_modules`. pnpm 12 stores them in `<PNPM_HOME>/global/v11/<install>/node_modules`, so `along doctor runtimes` does not see them and cannot warn about the deprecated `opencode-ai` package.

The lockfile format (`9.0`) is unchanged: pnpm 12 leaves `packages/dashboard-ui/pnpm-lock.yaml` as it is.

## Requirements
- REQ-1: A clean `pnpm install --frozen-lockfile` in `packages/dashboard-ui` MUST succeed with pnpm 12 and leave the lockfile unchanged.
- REQ-2: `packages/dashboard-ui/package.json` MUST declare pnpm 12 or newer as the supported version.
- REQ-3: The `dashboard-ui` CI job MUST use pnpm 12.
- REQ-4: `run_dev_mode` MUST start pnpm through the executable found on `PATH`, both `pnpm.exe` and `pnpm.cmd`.
- REQ-5: Along MUST treat `pnpm-workspace.yaml` as a workspace root only when the file has a top-level `packages` key.
- REQ-6: `along doctor runtimes` MUST find packages installed globally by pnpm 12, and still find those of older versions.
- REQ-7: The setup documentation MUST name pnpm 12.

## Acceptance Criteria
- [x] Clean install, type check, UI tests and build pass with pnpm 12 in a fresh copy; the lockfile is unchanged. (pnpm 12.23.0, Windows: 29 UI tests passed)
- [x] The CI job is set to pnpm 12. (`.github/workflows/tests.yml`; not run on GitHub yet)
- [x] Test: dev mode starts the executable found on `PATH`, and warns when there is none. (`tests/test_dashboard_dev_mode.py`)
- [x] Test: a settings-only `pnpm-workspace.yaml` is not a workspace root and attaches no monorepo rules; one with `packages` still is and does. (`tests/test_subproject_model.py`, `tests/test_rules.py`, `tests/test_worktree.py`)
- [x] Test: a package in the pnpm 12 global layout is found; the old layout test still passes. (`tests/test_doctor_runtimes.py`)
- [x] The dashboard setup page names pnpm 12.
- [x] Automated tests passing (3220 passed, 29 skipped)
