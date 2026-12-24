# Plan: debt--release-ci-precondition-skipped-jobs

Execution Mode: Direct

## 1. Problem
`check_ci_precondition` (`scripts/along_version_bump.py`) judges whole workflow runs from
`gh run list --commit <sha>`: a run with conclusion `success`, `neutral` or `skipped` is green.
Since `feat--ci-job-selection`, a commit without a `[ci: ...]` marker gets a `Tests` run where
every test job is skipped and the run concludes `success`, so the release passes untested. The
reverse also holds: with `docker` red, the release list run (`python gates dashboard-ui`) can
be green while a full run on the same commit fails only because of `docker`, which is not a
release job.

## 2. Design
Judge jobs, not runs, when the repository names its release jobs.

- New config key `release.ci_jobs`: list of job ids of the `release.ci_workflow` workflow
  (validated in `repoconfig.py` as a list of strings; documented in the config template comment).
  This repository sets `release: {ci_workflow: Tests, ci_jobs: [python, dashboard-ui]}` in a new
  `.along/config.yaml` (REQ-1, REQ-3: `gates` and `docker` are not listed).
- Job id -> display-name pattern: read the workflow file whose `name:` equals `ci_workflow`
  (ruamel.yaml, already a dependency); a job's `name:` template becomes a regex where each
  `${{ ... }}` matches any text (`Python ${{ matrix.python }} / ${{ matrix.os }}` ->
  `^Python .+ / .+$`); a job without `name:` matches its id. A listed id missing from the file
  aborts with a config error.
- Runs: `gh run list --commit <sha> --json databaseId,status,conclusion,name,url,workflowName,createdAt,event`;
  for each relevant run, `gh run view <databaseId> --json jobs` (name, status, conclusion, url).
- Verdict per listed id, over all relevant runs on the commit (REQ-2):
  - jobs that match the pattern and were not skipped are "ran";
  - none ran -> missing;
  - the newest run (by `createdAt`) that ran the id decides: any matching job still
    queued/in progress -> pending; any matching job not `success` -> failed (names the job and
    its URL); otherwise passed.
  - Abort lists all missing ids, then failed, then pending ones. For missing ids the message gives
    the dispatch command when the workflow declares `workflow_dispatch.inputs.jobs`:
    `gh workflow run <file> --ref <branch> -f jobs="python gates dashboard-ui"` (the listed ids
    plus `gates`, the release list of `docs/topic--setup-and-workflow.md`); otherwise "run the
    workflow with those jobs". `--skip-ci --reason` still works as today.
  - Jobs not listed (docker, gates, select) do not affect the verdict, and with `ci_jobs` set the
    run-level conclusion is not used.
- Without `ci_jobs`: today's run-level check stays, plus one guard: a completed `success` run in
  which every job was skipped does not count as green; if no relevant run ran any job, abort
  "CI ran no jobs on <sha>". This protects other repositories that adopt job selection.

## 3. Steps
1. `scripts/alongkit/repoconfig.py`: validate `release.ci_jobs`; template comment.
2. `scripts/along_version_bump.py`: job-pattern reader, jobs fetch, per-job verdict, all-skipped
   guard, messages.
3. `.along/config.yaml` (new): `release.ci_workflow: Tests`, `release.ci_jobs: [python, dashboard-ui]`.
4. `tests/test_release_ci_check.py` (mocked `gh` as today): all-skipped run rejected; run with
   only `gates` and `python` rejected naming `dashboard-ui`; `python` + `gates` + `dashboard-ui`
   with skipped `docker` accepted; `python` + `dashboard-ui` green with failed `docker` accepted;
   skipped push run plus successful dispatch run accepted; failed `python` cell rejected naming
   it; pending job rejected; unknown id in `ci_jobs` -> config error; without `ci_jobs`:
   all-skipped run rejected and today's green/failed cases unchanged.
5. Docs: `docs/topic--setup-and-workflow.md` release paragraph (the check now enforces the
   release list); the doc that describes `/along-version-bump` CI precondition (found via
   `along kb search "skip-ci"`): `release.ci_jobs` and the per-job rule.

## 4. Verification
- `tests/test_release_ci_check.py` and `tests/test_repoconfig*.py` green; full suite in the commit
  gate; `along lint`.
- Real check is not possible here (`gh` is not installed); noted in the issue.

## 5. Risks
- One `gh run view` call per relevant run (usually 1-3 per commit).
- Job display names come from the workflow file at the release commit; renaming a job's `name:`
  keeps working because the pattern is read from the same file.
- While `bug--ci-python-docker-tests-red` is open, the python cells are red, so releases stay
  blocked until that is fixed or `--skip-ci --reason` is used. This is the intended effect.

## Revision 2 (2026-12-24T00:17:00Z, along plan revise)

Reason: schema and example config must carry the new key; gating jobs excluded from the all-skipped guard; real gh check results

Corrections made during the work (2026-12-24):

1. `release.ci_jobs` is also added to `config/along-repo-config.schema.json` and
   `config/along-repo-config.example.yaml`: `tests/test_repoconfig.py` requires the example file
   to equal `repoconfig.EXAMPLE_TEMPLATE` and the schema to cover the validated keys.
2. The all-skipped guard used without `ci_jobs` ignores gating jobs: jobs that another job of the
   same workflow lists in `needs` (in this repository `select`, which always runs). Without that
   the guard never fires, because the selector job succeeds in every run.
3. Real check with `gh` (installed during the work), read-only, against this repository:
   all-skipped run on `cec0d26f` and failed `select` on `297eda08` -> "Not run: python,
   dashboard-ui" with the dispatch command; full red run on `25fba002` -> the six failed python
   cells with job URLs; last green commit `32a94228` -> accepted.
