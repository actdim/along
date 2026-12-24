---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-24
slug: dockerfile-version-check-fails
agent: claude-code
branch: main
commit: 4bc469b4
summary: 'along --version / -V now work through along_exec.py (file-install shims), so the docker/Dockerfile build check passes; image builds on a clean archive copy. Static Dockerfile-vs-router test added; .dockerignore skips .pytest_cache; cli reference updated. Container suite: 14 pass, 1 unrelated failure filed as bug--docker-test-endpoint-list-shape; GitHub docker job not checked (no gh, not pushed).'
issues_advanced: []
issues_completed: [bug--dockerfile-version-check-fails]
decisions: []
files: [.along/ISSUES/bug--docker-test-endpoint-list-shape.md, .along/ISSUES/bug--dockerfile-version-check-fails.md, docs/topic--cli-reference.md, scripts/along_exec.py, scripts/alongkit/cli.py, scripts/alongkit/version.py, tests/test_along_exec.py, tests/test_docker_scripts.py]
---

# Session: Dockerfile version check fails

## Summary
along --version / -V now work through along_exec.py (file-install shims), so the docker/Dockerfile build check passes; image builds on a clean archive copy. Static Dockerfile-vs-router test added; .dockerignore skips .pytest_cache; cli reference updated. Container suite: 14 pass, 1 unrelated failure filed as bug--docker-test-endpoint-list-shape; GitHub docker job not checked (no gh, not pushed).

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: direct; plan revision 1; approved: true.

Archived without completing: Wrapped with uncompleted issue criteria (Found 2 uncompleted checklist item(s) (- [ ]): '- [ ] Opt-in container suite passes locally: `ALONG_DOCKER_TESTS=1` with `tests/test_docker_image_integration.py` (the live-inference class stays skipped without `ALONG_LIVE_INFERENCE=1`)'; '- [ ] After push, the `docker` job of `.github/workflows/tests.yml` is green on GitHub (needs `gh`, not installed on this machine yet; once `feat--ci-job-selection` lands, start it with `[ci: docker]` or `-f jobs=docker`)'): User approved closing on 2026-12-24: the container-suite criterion moved to bug--docker-test-endpoint-list-shape (unrelated test/CLI shape mismatch); the GitHub docker job needs gh and a push, not available in this session.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: dockerfile-version-check-fails
- 2026-12-23T23:15:50Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-23T23:16:09Z edit scripts/alongkit/version.py
- 2026-12-23T23:16:35Z edit scripts/alongkit/cli.py (x3)
- 2026-12-23T23:16:44Z edit scripts/along_exec.py (x3)
- 2026-12-23T23:17:21Z edit tests/test_docker_scripts.py
- 2026-12-23T23:17:25Z edit tests/test_along_exec.py
- 2026-12-23T23:18:06Z denied [destructive_command] run_command: DESTRUCTIVE [gate: destructive-command]: 'rm -rf $D': '$D' holds a variable that cannot be expanded here (an empty one deletes from the parent). Fix: delete ...
- 2026-12-23T23:19:21Z resolved denial d-323c87 [destructive_command] by retry
- 2026-12-23T23:19:57Z edit docs/topic--cli-reference.md
- 2026-12-23T23:32:00Z edit .along/ISSUES/bug--docker-test-endpoint-list-shape.md
- 2026-12-23T23:32:13Z edit .along/ISSUES/bug--dockerfile-version-check-fails.md
- 2026-12-24T10:51:13Z bypass [wrap-checks] (verified): User approved closing on 2026-12-24: the container-suite criterion moved to bug--docker-test-endpoint-list-shape (unrelated test/CLI shape mismatch); the GitHub docker job needs gh and a push, not available in this session.
- 2026-12-24T10:51:20Z Wrapped with uncompleted issue criteria (Found 2 uncompleted checklist item(s) (- [ ]): '- [ ] Opt-in container suite passes locally: `ALONG_DOCKER_TESTS=1` with `tests/test_docker_image_integration.py` (the live-inference class stays skipped without `ALONG_LIVE_INFERENCE=1`)'; '- [ ] After push, the `docker` job of `.github/workflows/tests.yml` is green on GitHub (needs `gh`, not installed on this machine yet; once `feat--ci-job-selection` lands, start it with `[ci: docker]` or `-f jobs=docker`)'): User approved closing on 2026-12-24: the container-suite criterion moved to bug--docker-test-endpoint-list-shape (unrelated test/CLI shape mismatch); the GitHub docker job needs gh and a push, not available in this session.
