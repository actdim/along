# Plan: along --version works through every entry point

Issue: `bug--dockerfile-version-check-fails`.
Execution Mode: Direct (one subsystem: the CLI entry points; small, no core engine refactor).

## 1. Facts (2026-12-23)
- `docker/Dockerfile:78` runs `RUN along --version` after `install.sh --target=all`; `/usr/local/bin/along` links to the file shim `/opt/along/bin/along`.
- `scripts/along` (and `along.cmd`, `along.ps1`) `exec python along_exec.py "$@"`.
- `scripts/alongkit/cli.py:57` handles `--version` / `-V` (`along {CURRENT_VERSION} (protocol v{CURRENT_PROTOCOL_VERSION})`) before running the router; that is the wheel entry point (`pyproject.toml:74`, `along = "alongkit.cli:main"`).
- `scripts/along_exec.py:main()` handles only `-h/--help/help`, then `[Error] Unknown command: '--version'`, rc 1.
- `alongkit/version.py` holds `CURRENT_VERSION` and `CURRENT_PROTOCOL_VERSION`.
- Docker tests (`tests/test_docker_image_integration.py`) are opt-in (`skipUnless`), so the build break went unnoticed; `tests/test_docker_scripts.py` holds non-opt-in structural checks of `docker/Dockerfile`.

## 2. Steps
1. `alongkit/version.py`: add `version_line() -> str` returning the existing text; `alongkit/cli.py` uses it (no behaviour change there).
2. `along_exec.py:main()`: next to the help check, if `remaining[0]` is `--version` or `-V`, print `version_line()` and exit 0. List `-V, --version` in `print_help()`.
3. Tests (new cases in the test file that covers `along_exec.py` routing, or a new `tests/test_cli_version.py`): `along_exec.py --version` and `-V` exit 0 and print `along <CURRENT_VERSION> (protocol v<CURRENT_PROTOCOL_VERSION>)`; `alongkit.cli.main(["--version"])` prints the same line.
4. `tests/test_docker_scripts.py`: structural test that every `along <first-arg>` in a `RUN` line of `docker/Dockerfile` is accepted by the router: a flag must exit 0 when passed to `along_exec.py`, a word must be a `TOOL_MAPPINGS` key or a built-in command.
5. `.dockerignore`: add `.pytest_cache/` (REQ-3; a build from the working tree failed on `open .pytest_cache: Access is denied`).
6. `docs/topic--cli-reference.md`: mention `along --version`. That file has uncommitted edits from another session right now: do this step only after they land, or leave it to a follow-up.

## 3. Verification
- New tests and `tests/test_docker_scripts.py` green; full suite (`python .along/scripts/test.py`) green.
- Real check: `docker build -f docker/Dockerfile .` on a `git archive HEAD` copy succeeds (Docker 29.9 is available on this machine).
- Container suite: `ALONG_DOCKER_TESTS=1 python .along/scripts/test.py tests/test_docker_image_integration.py`
  (what the CI `docker` job runs) passes locally; the live-inference class stays skipped.
- GitHub: after push, the `docker` job of `tests.yml` is green. Needs `gh` (not installed here yet);
  if it cannot be checked in this session, say so at wrap and leave the criterion open.

## 4. Risks
- `-V` was unclaimed in `along_exec.py`; no subcommand is named `-V`, so no clash.
- The installed global copy in `~/.along/bin` stays stale until reinstalled; not part of this issue.
