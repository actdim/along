---
protocol: along
protocol_version: "4.9.1"
slug: dockerfile-version-check-fails
type: bug
status: done
completed: 2026-12-24
priority: high
created: 2026-12-23
updated: 2026-12-24
agent: claude-code
tags: [docker, regression]
blocked_by: []
related: [bug--linux-container-acp-hook-gaps]
plan_status: approved
---

# docker/Dockerfile build check runs along --version, which the CLI does not support

The stock container image does not build. `docker/Dockerfile:78` runs `RUN along --version` as a build-time check, and the CLI has no `--version` command:

```text
$ python scripts/along_exec.py --version
[Error] Unknown command: '--version'. Run 'python scripts/along_exec.py --help' for available commands.
(rc=1)
```

`docker build -f docker/Dockerfile .` therefore exits 1 at that step.

Root cause: `--version` / `-V` is handled only by the wheel entry point `alongkit.cli:main`. The file-install shims (`scripts/along`, `along.cmd`, `along.ps1`), which `install.sh` links into the image, exec `along_exec.py` directly, and the router has no version flag. So `along --version` works after `uv tool install` and fails after a file install. The line came in with the fix of `bug--linux-container-acp-hook-gaps` (commit 291f74e5), so the "freshly built container" acceptance criteria of that issue were never met on a stock build. The docker tests are opt-in and skip by default, so nothing caught it.

Found while re-verifying the bugs fixed between 2026-12-09 and 2026-12-23. With that one line changed to `along --help` in a scratch copy, the image builds and the rest of the container fix works (python3 hook commands, codex-acp handshake, gates deny in the container, keep-alive compose).

Side note: building from the working tree also failed on `open .pytest_cache: Access is denied`; `.dockerignore` may need `.pytest_cache`.

## Requirements
- REQ-1: `along --version` and `along -V` MUST print `along <version> (protocol v<protocol>)` and exit 0 through every entry point (wheel, file-install shims, `python along_exec.py`), so the `docker/Dockerfile` build check passes and `docker build -f docker/Dockerfile .` succeeds from a clean checkout.
- REQ-2: A non-opt-in test MUST fail when `docker/Dockerfile` invokes an `along` subcommand or flag the CLI does not accept, so this cannot regress silently while docker tests skip.
- REQ-3: `.dockerignore` MUST exclude `.pytest_cache/`, so `docker build` from the working tree does not fail on unreadable cache files.

## Acceptance Criteria
- [x] `docker build -f docker/Dockerfile .` succeeds on a `git archive HEAD` copy
- Moved to `bug--docker-test-endpoint-list-shape` (closed with the user's approval, 2026-12-24): Opt-in container suite passes locally: `ALONG_DOCKER_TESTS=1` with `tests/test_docker_image_integration.py` (the live-inference class stays skipped without `ALONG_LIVE_INFERENCE=1`)
- [x] Static test covers the Dockerfile's `along` invocations
- [x] `.dockerignore` lists `.pytest_cache/`
- Not checked (closed with the user's approval, 2026-12-24; no `gh` here, nothing pushed): After push, the `docker` job of `.github/workflows/tests.yml` is green on GitHub (needs `gh`, not installed on this machine yet; once `feat--ci-job-selection` lands, start it with `[ci: docker]` or `-f jobs=docker`)
- [x] Automated tests passing

## Outcome (2026-12-24)
- `along --version` / `-V` now work in `along_exec.py`, so the file-install shims print the same line as the wheel entry point (`version.version_line()`, shared with `alongkit.cli`). Help lists the flag; `docs/topic--cli-reference.md` documents it.
- Image build: `docker build -f docker/Dockerfile .` on a `git archive HEAD` copy plus these changes exits 0; the build step prints `along 4.9.5 (protocol v4.9.1)`.
- Container suite: 14 passed, 5 live-inference skipped, 1 failed. The failure is `test_config_mount_and_env_file_config_show`, which reads `inference show --json` endpoints as a map while the CLI prints a list. It is unrelated to this fix and could not run before because the image did not build; filed as `bug--docker-test-endpoint-list-shape`, which carries that criterion.
- GitHub `docker` job: not checked; this machine has no `gh`, and nothing was pushed.
- Tests: `tests/test_along_exec.py` (`TestAlongVersionFlag`), `tests/test_docker_scripts.py` (`test_dockerfile_along_invocations_accepted_by_router`); full suite 2915 passed, 24 skipped.
