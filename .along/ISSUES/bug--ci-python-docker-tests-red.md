---
protocol: along
protocol_version: "4.9.1"
slug: ci-python-docker-tests-red
type: bug
status: open
priority: high
created: 2026-12-23
updated: 2026-12-23
agent: claude-code
tags: [ci, regression]
blocked_by: []
related: [feat--ci-job-selection, bug--dockerfile-version-check-fails, debt--release-ci-precondition-skipped-jobs]
---

# Tests on GitHub fail in every python cell and in docker while the local suite is green

`.github/workflows/tests.yml` has been red since at least 2026-12-18. The last green run is on
commit `32a94228` (2026-12-07). In the latest full runs (for example run 51381183537 on `25fba002`):

| Job | Result | Failed step |
| :--- | :--- | :--- |
| `python`, all 6 cells (3.11, 3.12, 3.13 x ubuntu, windows) | failure | Test suite (`.along/scripts/test.py`) |
| `docker` | failure | Run Docker integration test |
| `gates` | success | - |
| `dashboard-ui` | success | - |

Locally (Windows, the project venv) the same suite passes: 2885 passed, 33 skipped on 2026-12-23.
The job logs need an authenticated `gh` (`gh run view <id> --log-failed`); the public API gives only
`Process completed with exit code 1`.

Likely causes to check first:
- `docker`: `bug--dockerfile-version-check-fails` (`RUN along --version` breaks the image build).
- `python`: a difference between CI and local runs - the CI step uses `uv run --no-project` with an
  explicit `--with` list (no project venv), no global Along install, a clean home directory and Linux;
  the runner's hermeticity check (`[Error] Hermeticity violation after parallel run`) exits 1 even when
  pytest is green, so a test that writes into the checkout fails CI only.

Since `feat--ci-job-selection`, jobs run only with a `[ci: ...]` marker or a manual run, so this stays
hidden on routine pushes; it blocks the release list `[ci: python, gates, dashboard-ui]`.

## Requirements
- REQ-1: The `python` job MUST pass on all six matrix cells on GitHub for the current `main`.
- REQ-2: The root cause MUST be recorded here with evidence from the failing job logs (test names or the runner message), and a test or runner change MUST keep it from coming back silently.
- REQ-3: The `docker` job MUST pass once `bug--dockerfile-version-check-fails` is fixed; if it still fails, the remaining cause is fixed or filed separately.

## Acceptance Criteria
- [ ] Failing job logs read (`gh run view --log-failed`) and the cause written down
- [ ] Manual run `gh workflow run tests.yml --ref main -f jobs="python gates dashboard-ui"` green
- [ ] `docker` job green after the Dockerfile fix (or a follow-up issue filed)
- [ ] Automated tests passing
