# Plan: Linux container hooks, ACP adapters and `along env up` keep-alive

Execution Mode: Role-Based
Order: 17
Depends on: feat--repo-test-along-home (Order 16, test home mounts, `host:port` egress and `--add-host` used by this plan's opt-in container verification)
Touches: `scripts/alongkit/hooks/config.py`, `docker/Dockerfile`, `.dockerignore` (new), `scripts/alongkit/environment.py`, `tests/test_init_hook_commands.py`, `tests/test_along_env.py`, `tests/test_docker_image_integration.py`, `docs/topic--autonomous-environment.md`, `docs/topic--runtime-hooks-and-gates.md`

## Problem & Root Cause (verified in code)

1. **`python` in hook commands**: `scripts/alongkit/hooks/config.py` `get_hook_command()` (line 368) returns `f"python {formatted_path} --runtime {runtime} --event {event}"` on every OS. Ubuntu 24.04 has only `/usr/bin/python3`, so Claude Code, Codex and DSH command hooks exit 127 and fail open. The JS/TS hook bridges are already right: `hooks/opencode_plugin.js` (line 138) and `hooks/pi_extension.ts` (line 88) fall back to `python3` on non-Windows. On Windows `python` must stay: `install.sh` (lines 164-177) documents that `python3.exe` there can be the Microsoft Store stub.
2. **Stale OpenCode**: `docker/Dockerfile` runs `npm install -g @anthropic-ai/claude-code opencode-ai`, which installs the deprecated `opencode-ai` 1.19.6; the Along V2 plugin needs `@opencode/cli >= 2.3.2` (spike result, `spike--acp-runtime-hook-parity` Linux table).
3. **Node 20**: the Dockerfile sets `NODE_VERSION=20.x` and hard-codes `node_20.x` in the NodeSource line; `@agentclientprotocol/codex-acp@2.14.0` needs Node `>= 22.15` (`createZstdDecompress`).
4. **Silent Along install**: `RUN pip3 install --no-cache-dir --break-system-packages actdim-along 2>/dev/null || true` hides failures and installs a PyPI wheel instead of the source being tested; global hooks and `~/.along/bin/along_hook.py` (which `resolve_installed_hook_script()`, line 336, looks for) come from `install.sh`, not from pip. There is no `.dockerignore`, so the build context is the whole working tree.
5. **Restart loop**: `scripts/alongkit/environment.py` `generate_compose_yaml()` (line 265) sets `restart: unless-stopped` and `init: true` but no `command`, `tty` or `stdin_open`; with `CMD ["bash"]` and `docker/entrypoint.sh` defaulting to `/bin/bash`, detached bash exits 0 at once and compose restarts it forever.
6. `tests/test_along_env.py` `test_dockerfiles_exist_and_configured` (line 569) asserts `"opencode-ai"` and `"actdim-along"` in the Dockerfile, i.e. it pins defects 2 and 4. Changing it is in scope because this issue is about those lines.

## Design / Decisions

- **Q1 hook interpreter (default)**: `get_hook_command()` emits `python3` when `os.name != "nt"` and `python` on Windows. Not `sys.executable`: hook commands are written into user-global runtime configs (`~/.claude/settings.json`, `~/.codex/hooks.json`), and a baked venv or versioned interpreter path breaks after an interpreter upgrade or venv rebuild. The Dockerfile also installs `python-is-python3`, so old `python ...` commands keep working in the image until refreshed.
- **Existing installs are refreshed, not left stale**: the installers already treat any entry whose command contains `along_hook.py` as Along-owned (`hooks/config.py` lines 767, 1145, 1356) and rewrite it; a test pins that a POSIX config with `python .../along_hook.py` becomes `python3 ...` after `along hook install` / `along update`.
- **Q2 Along in the image (default)**: install from the build-context source with the real installer, as the spike did: `COPY . /opt/along-src` then, as user `along`, `bash /opt/along-src/install.sh --target=all`, followed by a build-time check `along --version` and `test -f /home/along/.along/bin/along_hook.py`. No `|| true`. A new `.dockerignore` excludes `.git/`, `node_modules/`, `.venv/`, `**/__pycache__/`, `.along/.session/`, `.along/diagnostics/`, `.along/worktrees/`, `site/`, `dist/` and every `.env` / `*.env` (so `tests/along-home/.env` and any developer secret never enter an image layer).
- **Runtimes in the image**: `NODE_VERSION=22.x` used in the NodeSource URL (no hard-coded `node_20.x`), plus a build-time version guard that fails the build below 22.15. Global npm installs pinned through build args with the spike-tested versions as defaults: `@anthropic-ai/claude-code`, `@opencode/cli@${OPENCODE_VERSION:-2.5.1}`, `@agentclientprotocol/claude-agent-acp@0.117.1`, `@agentclientprotocol/codex-acp@2.14.0` (preinstalled so ACP runs need no `npx` download at run time and work behind the egress firewall).
- **Container marker**: `ENV ALONG_CONTAINER=1` in the Dockerfile. bug--codex-acp-headless-gaps (Order 18) uses it to pick the Codex sandbox mode inside the Along image; adding it here keeps all Dockerfile edits in one plan.
- **Q3 keep-alive (default)**: `generate_compose_yaml()` emits `command: ["sleep", "infinity"]` for the `runner` service. `docker/entrypoint.sh` already execs `"$@"` under `setpriv` as uid 1000, and `init: true` reaps and forwards signals, so `docker compose down` stops it promptly. `CMD ["bash"]` stays for interactive `docker run -it`. `tty` / `stdin_open` are not used (an idle TTY is an attack surface and changes log handling).

## Steps

### Step 1: POSIX hook interpreter (REQ-1)
- **Files**: `scripts/alongkit/hooks/config.py`, `tests/test_init_hook_commands.py`.
- Add `_hook_python() -> str` (`"python" if os.name == "nt" else "python3"`) and use it in `get_hook_command()`.
- Tests: `get_hook_command()` with `os.name` patched to `posix` and `nt`; the dev-repo assertion at line 294 becomes platform-aware; new test: a POSIX `settings.json` / `hooks.json` holding `python <path>/along_hook.py ...` is rewritten to `python3 ...` by `install_claude_hooks` / `install_codex_hooks` (idempotent second run).

### Step 2: Dockerfile and build context (REQ-2)
- **Files**: `docker/Dockerfile`, `.dockerignore` (new), `tests/test_along_env.py`.
- Dockerfile: `python-is-python3` in the apt list; Node 22 via `${NODE_VERSION}` plus the 22.15 guard; pinned npm runtimes and ACP adapters (Decision "Runtimes in the image"); `ENV ALONG_CONTAINER=1`; Along installed from `COPY . /opt/along-src` via `install.sh --target=all` as `along`, with the two build-time checks; remove the `pip3 install ... || true` line. Order: create the `along` user before the install so global hooks land in `/home/along`.
- `.dockerignore` per Decision Q2.
- `test_dockerfiles_exist_and_configured`: assert `@opencode/cli`, `python-is-python3`, `node_${NODE_VERSION}` style URL (no `node_20.x`), `ALONG_CONTAINER=1`, `install.sh --target=all`, and absence of `opencode-ai` and of `|| true` on the Along install line. New structural test: `.dockerignore` lists `.env` and `*.env`.

### Step 3: `along env up` keep-alive (REQ-3)
- **Files**: `scripts/alongkit/environment.py`, `tests/test_along_env.py`.
- `generate_compose_yaml()`: `runner_service["command"] = ["sleep", "infinity"]` (deterministic position after `cap_add`).
- Extend `test_generate_compose_yaml_deterministic` (line 114) to assert the command and that no `tty` / `stdin_open` keys are emitted.

### Step 4: Opt-in container verification
- **Files**: `tests/test_docker_image_integration.py`, `docs/topic--autonomous-environment.md`, `docs/topic--runtime-hooks-and-gates.md`.
- New opt-in class (`ALONG_DOCKER_TESTS=1`; live parts also `ALONG_LIVE_INFERENCE=1`) on the freshly built image:
  - `python3 --version`, `python --version`, `node --version >= 22.15`, `opencode --version >= 2.3.2`, `along --version`.
  - Hook command check: global `~/.claude/settings.json` and `~/.codex/hooks.json` in the image start with `python3 `.
  - `codex-acp` handshake (no model call): the probe `handshake` scenario passes `initialize` (acceptance criterion 2).
  - With `feat--repo-test-along-home` `docker_run_args()` (test home mounted `:ro`, `docker-local` endpoint, `host:port` egress, firewall on): `acp_probe.py run --scenario deny --inference --along-home /home/along/.along` for `claude` and `opencode` reports `projection_protection` deny and no change to `.along/ISSUES.md` (acceptance criterion 1).
  - `along env up` against a temp `ALONG_ENVS_DIR` with the built image: container state `running` after 10 s, restart count 0, then `along env down` (acceptance criterion 3).
- Docs: image contents (Node 22, `@opencode/cli`, pinned ACP adapters, `ALONG_CONTAINER`), keep-alive command, `python3` hook commands on POSIX. Run `along kb-sync`.

## Verification Plan
- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_init_hook_commands.py tests/test_along_env.py tests/test_update_and_hooks_hardening.py tests/test_hook_manifest_coverage.py -q`
- `python .along/scripts/test.py -q` (default run, no Docker).
- Opt-in on the maintainer machine with Docker: `ALONG_DOCKER_TESTS=1 ALONG_LIVE_INFERENCE=1 python .along/scripts/test.py tests/test_docker_image_integration.py -q`.
- `along lint`, `along sanitize`.

## Requirement -> Step map
| Requirement | Steps |
| :--- | :--- |
| REQ-1 `python3` (resolved Python 3) in hook commands on POSIX | 1, 4 |
| REQ-2 `@opencode/cli >= 2.3.2`, Node `>= 22.15`, `python-is-python3`, current Along installed without silent failure | 2, 4 |
| REQ-3 detached container stays running without restart loop | 3, 4 |

## Risks & Edge Cases
- **macOS / Linux hosts without `python3` on PATH** (only a pyenv `python`): rare; `along doctor` already audits hook command paths (`audit_hook_command_paths`, used in `tests/test_init_hook_commands.py`); its message should name the interpreter when the command fails to resolve. If that audit does not cover the interpreter today, file a follow-up rather than widen this issue.
- **Image size and build time** grow with the preinstalled ACP adapters; acceptable for an autonomous image, and it removes run-time `npx` downloads through the firewall.
- **Build context leaks**: without `.dockerignore`, `COPY .` would bake `tests/along-home/.env` or other local secrets into a layer; the ignore file and its structural test are part of Step 2, not optional.
- **`sleep infinity` and `along env shell`**: `env_shell()` uses `docker exec`, which is unaffected by the service command.

## Open questions for the operator
- **Boundary with debt--docker-config-and-env-file (Order 17b, decided 2026-12-18)**: this plan does not touch the
  `VOLUME` line, login volumes, `secrets.env` or how config and `.env` reach the container; 17b replaces them with the
  standard layout (config `config.yaml` ro bind, values via `env_file`, state volume, no login volumes) on top of
  this plan's Dockerfile.
- **Q1**: `python3` on POSIX, `python` on Windows, no `sys.executable`. Default: yes.
- **Q2**: install Along in the image from the build-context source with `install.sh --target=all` and fail the build on error. Default: yes; a PyPI-based image variant can be a later build arg if ever needed.
- **Q3**: compose `command: ["sleep", "infinity"]`. Default: yes (no `tty` / `stdin_open`).
- **Pinned versions**: default `@opencode/cli` 2.5.1, `claude-agent-acp` 0.117.1, `codex-acp` 2.14.0 (the versions measured in the spike), overridable by build args.
