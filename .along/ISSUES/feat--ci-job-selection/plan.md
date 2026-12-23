# Plan: CI job selection (dispatch input, commit marker, VS Code tasks)

Execution Mode: Direct (one workflow, one editor config, one doc section; no engine or test code changes).

## 1. Facts (read 2026-12-23)

- `.github/workflows/tests.yml`: triggers `push` (main), `pull_request`, `workflow_dispatch` (no inputs).
  Jobs: `python` (matrix 2 OS x 3 Python), `gates`, `dashboard-ui`, `docker`. No `needs`, no `if`.
- `.vscode/tasks.json`: two tasks (Vite dev, FastAPI dashboard); no `inputs` block.
- `docs/topic--setup-and-workflow.md:489-500` "Continuous Integration": table lists `python`, `gates`,
  `dashboard-ui` only (no `docker`).
- `scripts/along_version_bump.py:514-521`: the release precondition treats `skipped` runs/jobs as green.
- GitHub treats a job skipped by its `if:` as passing for required status checks.

## 2. Design

Selector job `select` (ubuntu-latest), first in the graph:

1. `actions/checkout@v4` with `ref: ${{ github.event.pull_request.head.sha || github.sha }}`,
   `fetch-depth: 1`, so `git log -1 --format=%B` is the head commit message for both push and PR
   (on PR the default checkout is the merge commit, whose message is not the author's).
2. One step with `shell: python`. Inputs only via `env:` (`EVENT_NAME`, `INPUT_JOBS`), never `${{ }}`
   inside the script body (no script injection from commit text or inputs).
   - Valid names: `python`, `gates`, `dashboard-ui`, `docker`; `all` expands to every name.
   - `workflow_dispatch`: the `jobs` input decides; the commit marker is ignored.
   - `push` / `pull_request`: every `[ci: <names>]` marker in the head commit message (case-insensitive,
     names separated by commas and/or spaces) is unioned; `[ci: all]` runs everything; no marker
     means no job runs, `gates` included (user decision 2026-12-23, same rule for push and PR).
   - Unknown name: print `::error::` with the valid names, exit 2 (run fails visibly).
   - Writes `python=true|false`, `gates=...`, `dashboard_ui=...`, `docker=...` to `$GITHUB_OUTPUT`
     and a one-line summary to `$GITHUB_STEP_SUMMARY`.
3. Each existing job gets `needs: select` and `if: needs.select.outputs.<name> == 'true'`.
   Job bodies are otherwise unchanged.

`workflow_dispatch.inputs.jobs`: `type: string`, `default: all`, description listing the names
(string, not `choice`, so several jobs fit in one run).

VS Code (`.vscode/tasks.json`, existing tasks kept):

- `CI: run job on GitHub` - `gh workflow run tests.yml --ref ${input:ciRef} -f "jobs=${input:ciJob}"`,
  `ciJob` a `pickString` of `all`, `python`, `gates`, `dashboard-ui`, `docker`.
- `CI: run jobs on GitHub (list)` - same command with `ciJobList`, a `promptString` (e.g. `python docker`).
- `CI: watch latest run` - `gh run watch` (interactive pick of the in-progress run).
- `ciRef`: `promptString`, default `main`. Command quoting works in PowerShell and bash.

## 3. Steps

1. `along start ci-job-selection` (after approval and the user's go-ahead).
2. Edit `.github/workflows/tests.yml`: dispatch input, `select` job, `needs`/`if` on the four jobs,
   header comment naming the marker syntax.
3. Edit `.vscode/tasks.json`: three tasks and the `inputs` block.
4. Update `docs/topic--setup-and-workflow.md` Continuous Integration: add `docker` row, the selector,
   the dispatch input, the `[ci: ...]` marker, the VS Code tasks, and the release caveat below.
5. Verify (section 4), commit via `/along-commit`, wrap.

## 4. Verification

- `tests.yml` parses (`ruamel.yaml`), `tasks.json` parses as JSONC.
- The selector script body, extracted from the parsed YAML and run locally under scratchpad with
  fake `GITHUB_OUTPUT` and a temp git repo, gives the expected flags for: no marker (all false); `[ci: all]`; `[ci: docker]`;
  `[ci: python, gates]`; `[CI: dashboard-ui docker]`; dispatch `all`; dispatch `dashboard-ui docker`;
  and exits 2 on `[ci: nope]`.
- `along lint` clean; unit suite `python .along/scripts/test.py -q --unit` green.
- Not verifiable locally: the run on GitHub itself. After push, the user can trigger
  `gh workflow run tests.yml --ref main -f jobs=gates` to confirm.

## 5. Risks

- Release gate goes hollow: every commit without a marker gets a green `Tests` run with all jobs
  skipped, and `scripts/along_version_bump.py:514-521` accepts `success`/`skipped` as green. So the
  release precondition no longer proves anything unless the release commit was actually tested.
  Local runs (wrap/commit) still cover every commit, but only on Windows and one Python, with the
  issue's verify policy; the full matrix, `docker` and `dashboard-ui` run only in CI. User decision
  2026-12-23: releases keep a CI check, with an explicit release list that excludes `docker`
  (`docker` stays in `all`). Inside this issue: the doc tells the releaser that the commit being
  released carries `[ci: python, gates, dashboard-ui]`, or to run that list by hand
  (`gh workflow run tests.yml --ref main -f jobs="python gates dashboard-ui"`, or the `release`
  entry of the VS Code task) before `/along-version-bump`. The real fix (the bump
  gate checks that the `Tests` jobs ran, not just that the run is green) touches the release engine
  and is out of scope: filed as a separate issue tagged `risk`.
- The dispatch input works only once the new `tests.yml` is on the chosen ref (push first).
- The selector adds roughly 10-15 s before the other jobs start.

## Revision 2 (2026-12-23T17:22:50Z, along plan revise)

Reason: Release list without docker (user decision); concurrency group per event

Corrections made during the work (2026-12-23):

1. Release list (user decision): a release does not use `all`. The commit being released carries
   `[ci: python, gates, dashboard-ui]` (or a manual run with that list); `docker` stays in `all`
   but is not part of the release check. Changed: `tests.yml` header comment,
   `docs/topic--setup-and-workflow.md` release paragraph, `.vscode/tasks.json` (`ciJob` gets a
   `release` entry with the value `python gates dashboard-ui`), and REQ-1 of
   `debt--release-ci-precondition-skipped-jobs` (required: `python` matrix and `dashboard-ui`).
2. `concurrency.group` now includes `github.event_name`: with a shared group and
   `cancel-in-progress`, a push without a marker (all jobs skipped) would cancel a running manual run.
