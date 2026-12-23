---
protocol: along
protocol_version: "4.9.1"
slug: dockerfile-version-check-fails
type: bug
status: open
priority: high
created: 2026-12-23
updated: 2026-12-23
agent: claude-code
tags: [docker, regression]
blocked_by: []
related: [bug--linux-container-acp-hook-gaps]
---

# docker/Dockerfile build check runs along --version, which the CLI does not support

The stock container image does not build. `docker/Dockerfile:78` runs `RUN along --version` as a build-time check, and the CLI has no `--version` command:

```text
$ python scripts/along_exec.py --version
[Error] Unknown command: '--version'. Run 'python scripts/along_exec.py --help' for available commands.
(rc=1)
```

`docker build -f docker/Dockerfile .` therefore exits 1 at that step. The line came in with the fix of `bug--linux-container-acp-hook-gaps` (commit 291f74e5), so the "freshly built container" acceptance criteria of that issue were never met on a stock build. The docker tests are opt-in and skip by default, so nothing caught it.

Found while re-verifying the bugs fixed between 2026-12-09 and 2026-12-23. With that one line changed to `along --help` in a scratch copy, the image builds and the rest of the container fix works (python3 hook commands, codex-acp handshake, gates deny in the container, keep-alive compose).

Side note: building from the working tree also failed on `open .pytest_cache: Access is denied`; `.dockerignore` may need `.pytest_cache`.

## Requirements
- REQ-1: The build check in `docker/Dockerfile` MUST run a command the `along` CLI supports, so `docker build -f docker/Dockerfile .` succeeds from a clean checkout (either change the check, or add a `--version` command to the CLI that prints the version and exits 0).
- REQ-2: A non-opt-in test MUST fail when `docker/Dockerfile` invokes an `along` subcommand or flag the CLI does not accept, so this cannot regress silently while docker tests skip.

## Acceptance Criteria
- [ ] `docker build -f docker/Dockerfile .` succeeds on a `git archive HEAD` copy
- [ ] Static test covers the Dockerfile's `along` invocations
- [ ] Automated tests passing
