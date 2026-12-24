---
protocol: along
protocol_version: "4.9.1"
slug: release-ci-precondition-skipped-jobs
type: debt
status: done
completed: 2026-12-24
priority: medium
created: 2026-12-23
updated: 2026-12-24
agent: claude-code
tags: [risk, ci, release]
blocked_by: [feat--ci-job-selection]
related: [feat--ci-job-selection]
plan_status: approved
---

# Release CI precondition accepts a Tests run whose jobs were all skipped

The release precondition in `scripts/along_version_bump.py:514-521` treats a workflow run with
conclusion `success`, `neutral` or `skipped` as green. Once `feat--ci-job-selection` lands, a
commit without a `[ci: ...]` marker produces a `Tests` run in which every job is skipped and the
run concludes `success`. `/along-version-bump` then releases a commit that no CI job tested.

## Requirements
- REQ-1: The release CI precondition MUST reject HEAD unless the release jobs of `Tests` ran and succeeded on it: every cell of the `python` matrix and `dashboard-ui`. A skipped job counts as not run. The message MUST name the missing jobs and give the command to start the release list (`gh workflow run tests.yml --ref <branch> -f jobs="python gates dashboard-ui"`). `docker` is not a release job (user decision 2026-12-23): it is neither required nor blocking when skipped.
- REQ-2: The check MUST still pass when another run on the same commit (for example a manual dispatch) ran those jobs and they succeeded.
- REQ-3: `gates` MUST NOT be required by this check: it checks commits, not code, and runs locally at commit time.

## Acceptance Criteria
- [x] Unit tests cover: all-skipped run rejected; run with only `gates` and `python` rejected (names `dashboard-ui`); run with `python`, `gates`, `dashboard-ui` and skipped `docker` accepted; skipped push run plus successful dispatch run accepted; failed job rejected. Evidence: `tests/test_release_ci_check.py` `TestReleaseCiJobs` (12 tests, also failed docker accepted, gates not required, newest run decides, running job, config errors, all-skipped guard without `ci_jobs`). Real check with `gh` against this repository: all-skipped `cec0d26f` rejected with the dispatch command, red `25fba002` rejected naming the six python cells, green `32a94228` accepted.
- [x] Automated tests passing. Evidence: full suite in the commit gate.
