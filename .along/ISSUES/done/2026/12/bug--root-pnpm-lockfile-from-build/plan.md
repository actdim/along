# Living Plan: bug--root-pnpm-lockfile-from-build

Execution Mode: Direct (2 small files, one subsystem: the dashboard build entry points)

## Context

Facts (verified 2026-12-22):

- `package.json:11` `build:ui` is `pnpm --filter @along/dashboard-ui build`; `package.json:8` `build` calls it.
- `.along/scripts/build.py:22` (the `/along-build` hook) runs the same `pnpm --filter @along/dashboard-ui build` with `cwd=repo_root`.
- The repo has no `pnpm-workspace.yaml`. With `--filter`, pnpm runs in recursive mode and treats the repo root as a workspace root, so it writes `pnpm-lock.yaml` there. The tracked lockfile is `packages/dashboard-ui/pnpm-lock.yaml`.
- CI (`.github/workflows/tests.yml:101,104`) already targets the package directly (`pnpm --prefix packages/dashboard-ui ...`) and caches on the package lockfile.

## Decision (REQ-2)

Run the build inside the package with `pnpm -C packages/dashboard-ui run build`. No root workspace is declared: the package keeps its own lockfile, matching CI. Recorded here and in the issue; not ADR-worthy (no new architectural rule).

## Steps

1. `package.json`: `build:ui` -> `pnpm -C packages/dashboard-ui run build`.
2. `.along/scripts/build.py`: `subprocess.run([pnpm, "-C", ui_dir, "run", "build"], cwd=repo_root)`.
3. Verify: delete any untracked root `pnpm-lock.yaml`, run `npm run build` and `python .along/scripts/build.py`; `git status --porcelain` shows no root lockfile and `packages/dashboard-ui/pnpm-lock.yaml` is unchanged; Vite build succeeds.
4. Tick acceptance criteria with evidence; note the chosen option under the issue.

## Verify policy

required: `python .along/scripts/test.py -q` after the last edit.

## Out of scope

Historical `pnpm --filter` mentions in done issues and session logs stay as written (records).

## Revision 2 (2026-12-22, found during step 3)

Steps 1-2 alone did not stop the root lockfile. pnpm 12 runs an implicit install before `pnpm run` in the directory it is called from; the root `build` script was `pnpm run build:ui`, so that install treated the root as an empty project (`importers: .: {}`) and wrote `pnpm-lock.yaml` there. The same install pruned the root `node_modules/.pnpm` that `packages/dashboard-ui/node_modules` still linked into (an old root-workspace install), which broke `tsc`.

- Added step 1b: `package.json` `build` -> `npm run build:ui`, so nothing calls `pnpm run` from the root.
- Local environment repair (not a repo change): `pnpm -C packages/dashboard-ui install --frozen-lockfile` so the package has its own `node_modules/.pnpm`; tracked lockfile unchanged.
- Known limit: typing `pnpm run <script>` by hand in the root still triggers pnpm's install there; the documented entry points (`npm run build`, `/along-build`) no longer do.
