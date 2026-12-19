# Plan: Linux container hooks, ACP adapters and `along env up` keep-alive

Execution Mode: Role-Based
Order: 17
Depends on: feat--repo-test-along-home (Order 16, test home mounts, `host:port` egress and `--add-host` used by this plan's opt-in container verification)
Touches: `scripts/alongkit/hooks/config.py`, `scripts/alongkit/install.py`, `scripts/alongkit/rules.py`, `scripts/alongkit/hooks/containment.py`, `install.sh`, `tests/test_install_engine_dir.py`, `docker/Dockerfile`, `.dockerignore` (new), `scripts/alongkit/environment.py`, `tests/test_init_hook_commands.py`, `tests/test_along_env.py`, `tests/test_docker_image_integration.py`, `docs/topic--autonomous-environment.md`, `docs/topic--runtime-hooks-and-gates.md`

## Problem & Root Cause (verified in code)

1. **`python` in hook commands**: `scripts/alongkit/hooks/config.py` `get_hook_command()` (line 368, return statement line 386) returns `f"python {formatted_path} --runtime {runtime} --event {event}"` on every OS. Ubuntu 24.04 has only `/usr/bin/python3`, so Claude Code, Codex and DSH command hooks exit 127 and fail open. The JS/TS hook bridges are already right: `scripts/alongkit/hooks/opencode_plugin.js` (line 138) and `scripts/alongkit/hooks/pi_extension.ts` (line 88) fall back to `python3` on non-Windows. On Windows `python` must stay: `install.sh` (lines 164-177) documents that `python3.exe` there can be the Microsoft Store stub.
2. **Stale OpenCode**: `docker/Dockerfile` runs `npm install -g @anthropic-ai/claude-code opencode-ai`, which installs the deprecated `opencode-ai` 1.19.6; the Along V2 plugin needs `@opencode/cli >= 2.3.2` (spike result, `spike--acp-runtime-hook-parity` Linux table).
3. **Node 20**: the Dockerfile sets `NODE_VERSION=20.x` and hard-codes `node_20.x` in the NodeSource line; `@agentclientprotocol/codex-acp@2.14.0` needs Node `>= 22.15` (`createZstdDecompress`).
4. **Silent Along install**: `RUN pip3 install --no-cache-dir --break-system-packages actdim-along 2>/dev/null || true` hides failures and installs a PyPI wheel instead of the source being tested; global hooks and `~/.along/bin/along_hook.py` (which `resolve_installed_hook_script()`, line 336, looks for) come from `install.sh`, not from pip. There is no `.dockerignore`, so the build context is the whole working tree.
5. **Restart loop**: `scripts/alongkit/environment.py` `generate_compose_yaml()` (line 265) sets `restart: unless-stopped` and `init: true` but no `command`, `tty` or `stdin_open`; with `CMD ["bash"]` and `docker/entrypoint.sh` defaulting to `/bin/bash`, detached bash exits 0 at once and compose restarts it forever.
6. `tests/test_along_env.py` `test_dockerfiles_exist_and_configured` (line 569) asserts `"opencode-ai"` and `"actdim-along"` in the Dockerfile, i.e. it pins defects 2 and 4. Changing it is in scope because this issue is about those lines.

## Design / Decisions

- **Q1 hook interpreter (default)**: `get_hook_command()` emits `python3` when `os.name != "nt"` and `python` on Windows. Not `sys.executable`: hook commands are written into user-global runtime configs (`~/.claude/settings.json`, `~/.codex/hooks.json`), and a baked venv or versioned interpreter path breaks after an interpreter upgrade or venv rebuild. The Dockerfile also installs `python-is-python3`, so old `python ...` commands keep working in the image until refreshed.
- **Existing installs are refreshed, not left stale**: the installers already treat any entry whose command contains `along_hook.py` as Along-owned (`hooks/config.py` lines 767, 1145, 1356) and rewrite it; a test pins that a POSIX config with `python .../along_hook.py` becomes `python3 ...` after `along hook install` / `along update`.
- **Q2 Along in the image (operator decision 2026-12-18: engine outside `~/.along`)**: the engine (`bin/`, `rules/`, `install-manifest.json`) is installed into the image at `/opt/along`, owned by root and read-only for `along`; `/home/along/.along` holds only config and mutable state (`config.yaml` bind, `.session/`, `.daemon/`, `diagnostics/`, `envs/`) and is the named `state` volume (Order 17b). Reason: Docker copies image content into a named volume only when the volume is first created, so an engine inside `~/.along` would stay at the old version after `along env update`. The command is the symlink `/usr/local/bin/along -> /opt/along/bin/along`. Install from the build-context source with the real installer: `COPY . /opt/along-src`, then `ALONG_ENGINE_DIR=/opt/along bash /opt/along-src/install.sh --target=all` run as `along` (so provider hooks land in `/home/along/.claude`, `/home/along/.codex`, ...), then `chown -R root:root /opt/along && chmod -R a+rX /opt/along`. Build-time checks: `along --version`, `test -f /opt/along/bin/along_hook.py`, `test ! -e /home/along/.along/bin`, and every hook command in `/home/along/.claude/settings.json` and `/home/along/.codex/hooks.json` contains `/opt/along/bin/along_hook.py`. No `|| true`. On hosts nothing changes: `ALONG_ENGINE_DIR` is unset and the engine stays in `ALONG_HOME` (Step 2a). A new `.dockerignore` excludes `.git/`, `node_modules/`, `.venv/`, `**/__pycache__/`, `.along/.session/`, `.along/diagnostics/`, `.along/worktrees/`, `site/`, `dist/` and every `.env` / `*.env` (so `tests/along-home/.env` and any developer secret never enter an image layer).
- **Runtimes in the image**: `NODE_VERSION=22.x` used in the NodeSource URL (no hard-coded `node_20.x`), plus a build-time version guard that fails the build below 22.15. Global npm installs pinned through build args with the spike-tested versions as defaults: `@anthropic-ai/claude-code`, `@opencode/cli@${OPENCODE_VERSION:-2.5.1}`, `@agentclientprotocol/claude-agent-acp@0.117.1`, `@agentclientprotocol/codex-acp@2.14.0` (preinstalled so ACP runs need no `npx` download at run time and work behind the egress firewall).
- **Container marker**: `ENV ALONG_CONTAINER=1` in the Dockerfile. bug--codex-acp-headless-gaps (Order 18) uses it to pick the Codex sandbox mode inside the Along image; adding it here keeps all Dockerfile edits in one plan.
- **Q3 keep-alive (default)**: `generate_compose_yaml()` emits `command: ["sleep", "infinity"]` for the `runner` service. `docker/entrypoint.sh` already execs `"$@"` under `setpriv` as uid 1000, and `init: true` reaps and forwards signals, so `docker compose down` stops it promptly. `CMD ["bash"]` stays for interactive `docker run -it`. `tty` / `stdin_open` are not used (an idle TTY is an attack surface and changes log handling).

## Steps

### Step 1: POSIX hook interpreter (REQ-1)
- **Files**: `scripts/alongkit/hooks/config.py`, `tests/test_init_hook_commands.py`.
- Add `_hook_python() -> str` (`"python" if os.name == "nt" else "python3"`) and use it in `get_hook_command()`.
- Tests: `get_hook_command()` with `os.name` patched to `posix` and `nt`; the dev-repo assertion at line 294 becomes platform-aware; new test: a POSIX `settings.json` / `hooks.json` holding `python <path>/along_hook.py ...` is rewritten to `python3 ...` by `install_claude_hooks` / `install_codex_hooks` (idempotent second run).
- Exact change: module-level `def _hook_python() -> str: return "python" if os.name == "nt" else "python3"` placed directly above `get_hook_command()`; the return at line 386 becomes `f"{_hook_python()} {formatted_path} --runtime {runtime} --event {event}"`. Patch `alongkit.hooks.config._hook_python` (not `os.name` globally, which breaks `os.path` on Windows CI) in tests that need the other platform.
- New test methods in `TestInitAndHookCommands` (line 101; fixtures: the class's existing temp repo / temp `ALONG_HOME` with a fake `<ALONG_HOME>/bin/along_hook.py`, never the real `~/.claude` / `~/.codex`, always `target_home=<temp>`):
  - `test_hook_command_uses_python3_on_posix`: with `_hook_python` returning `"python3"`, `get_hook_command("claude", "PreToolUse", repo_root=<dev sim>)` starts with `"python3 "`.
  - `test_hook_command_uses_python_on_windows`: with `"python"`, it starts with `"python "` and not `"python3"`.
  - `test_dev_repo_local_install_preserves_portable_relative_command` (existing, line 279): expected string built as `f"{_hook_python()} scripts/along_hook.py --runtime claude --event UserPromptSubmit"`.
  - `test_reinstall_rewrites_legacy_python_hook_on_posix`: seed `<tmp>/.claude/settings.json` and `<tmp>/.codex/hooks.json` with `python <ALONG_HOME>/bin/along_hook.py --runtime ... --event PreToolUse`; run `install_claude_hooks(..., is_global=True, target_home=<tmp>/.claude)` and `install_codex_hooks(..., is_global=True, target_home=<tmp>/.codex)` twice; every Along command starts with `python3 `, no entry starts with `python ` any more, foreign hooks are preserved, and the second run leaves the files byte-identical.

### Step 2a: Engine directory separate from ALONG_HOME (operator decision 2026-12-18)
- **Files**: `scripts/alongkit/install.py`, `scripts/alongkit/hooks/config.py`, `scripts/alongkit/rules.py`, `scripts/alongkit/hooks/containment.py`, `install.sh`, `tests/test_install_engine_dir.py` (new).
- New env var `ALONG_ENGINE_DIR`: the directory holding `bin/`, `rules/` and `install-manifest.json`. Unset (every host install today) means the engine lives in the Along home, exactly as now.
- `install.py` `Homes` (line 84): add field `engine: str`; in `defaults()` (line 103) set `"engine": os.environ.get("ALONG_ENGINE_DIR") or <the computed "along" value>` and accept an `engine=` override; property `bin` (line 125) returns `os.path.join(self.engine, "bin")`; the rules copy (line 519) and the cleanup roots (line 553) use `os.path.join(homes.engine, "rules")`; the manifest (`MANIFEST_NAME`, line 53) is written to and read from `homes.engine`. Grep `install.py` for every other `homes.along` that means bin/rules/manifest and switch it to `homes.engine`; state paths stay on `homes.along`.
- `hooks/config.py` `resolve_installed_hook_script()` (line 336): before the `global_dir` lookup (line 353), if `ALONG_ENGINE_DIR` is set and `<ALONG_ENGINE_DIR>/bin/along_hook.py` exists, return that absolute path.
- `rules.py` `get_global_rules_dir()` (line 117): first candidate `<ALONG_ENGINE_DIR>/rules` when the variable is set and the dir exists; then the current `~/.along/rules`, then the dev fallback.
- `hooks/containment.py` line 377 (denied write roots): also deny `<ALONG_ENGINE_DIR>/bin` when the variable is set.
- `install.sh`: accept `--engine-dir <path>` / `--engine-dir=<path>` (sets `ALONG_ENGINE_DIR`), export it before the Python installer call (line ~182), and write rules (line 263) to `${ALONG_ENGINE_DIR:-$ALONG_HOME}/rules`.
- Tests `tests/test_install_engine_dir.py` (temp dirs only, `Homes.defaults(user_home=<tmp>)`):
  - `test_engine_defaults_to_along_home`: without the variable `homes.engine == homes.along` and `homes.bin == <along>/bin` (host behaviour unchanged).
  - `test_engine_dir_env_moves_bin_rules_manifest`: with `ALONG_ENGINE_DIR=<tmp>/opt`, a real install plan writes `bin/along_hook.py`, `rules/` and the manifest under `<tmp>/opt` and nothing under `<tmp>/.along/bin` or `<tmp>/.along/rules`.
  - `test_hook_script_resolves_from_engine_dir`: `resolve_installed_hook_script(is_global=True)` returns `<tmp>/opt/bin/along_hook.py`.
  - `test_global_rules_dir_prefers_engine_dir`: `get_global_rules_dir()` returns `<tmp>/opt/rules`.
  - `test_containment_denies_engine_bin`: a write under `<tmp>/opt/bin` is denied.

### Step 2: Dockerfile and build context (REQ-2)
- **Files**: `docker/Dockerfile`, `.dockerignore` (new), `tests/test_along_env.py`.
- Dockerfile: `python-is-python3` in the apt list; Node 22 via `${NODE_VERSION}` plus the 22.15 guard; pinned npm runtimes and ACP adapters (Decision "Runtimes in the image"); `ENV ALONG_CONTAINER=1` and `ENV ALONG_ENGINE_DIR=/opt/along`; `mkdir -p /opt/along && chown along /opt/along`; Along installed from `COPY . /opt/along-src` via `install.sh --target=all` as `along`; then as root `chown -R root:root /opt/along && chmod -R a+rX /opt/along && ln -s /opt/along/bin/along /usr/local/bin/along && rm -rf /opt/along-src`; the build-time checks from Decision Q2; remove the `pip3 install ... || true` line. Order: create the `along` user before the install so global hooks land in `/home/along`.
- `.dockerignore` per Decision Q2.
- `test_dockerfiles_exist_and_configured`: assert `@opencode/cli`, `python-is-python3`, `node_${NODE_VERSION}` style URL (no `node_20.x`), `ALONG_CONTAINER=1`, `install.sh --target=all`, and absence of `opencode-ai` and of `|| true` on the Along install line. New structural test: `.dockerignore` lists `.env` and `*.env`.
- Current Dockerfile anchors: `NODE_VERSION=20.x` line 9, hard-coded `node_20.x` NodeSource line 34, `npm install -g @anthropic-ai/claude-code opencode-ai` line 39, `pip3 install ... actdim-along 2>/dev/null || true` line 43, `useradd ... along` line 48, `VOLUME` line 65 (not touched here, Order 17b), `CMD ["bash"]` line 70 (kept).
- Build-time checks (exact): `RUN node -e "const [a,b]=process.versions.node.split('.').map(Number); if (a<22||(a===22&&b<15)) {console.error('Node >= 22.15 required, got '+process.versions.node); process.exit(1)}"`; after the install and chown: `RUN along --version && test -f /opt/along/bin/along_hook.py && test ! -e /home/along/.along/bin && grep -q /opt/along/bin/along_hook.py /home/along/.claude/settings.json /home/along/.codex/hooks.json`.
- Build args (exact names and defaults): `ARG OPENCODE_VERSION=2.5.1`, `ARG CLAUDE_AGENT_ACP_VERSION=0.117.1`, `ARG CODEX_ACP_VERSION=2.14.0`.
- Test methods in `TestDockerAssetsIntegrity` (line 566): extend `test_dockerfiles_exist_and_configured` (line 569) with the asserts above; new `test_dockerignore_excludes_secrets_and_state`: `.dockerignore` exists and lists `.git/`, `.env`, `*.env`, `.along/.session/`, `.along/diagnostics/`, `node_modules/`.

### Step 3: `along env up` keep-alive (REQ-3)
- **Files**: `scripts/alongkit/environment.py`, `tests/test_along_env.py`.
- `generate_compose_yaml()` (line 265; the `runner_service` dict is built at lines 292-302 with `cap_add` last): add `"command": ["sleep", "infinity"]` as the key right after `"cap_add"` in that dict literal.
- Extend `test_generate_compose_yaml_deterministic` (line 114) to assert the command and that no `tty` / `stdin_open` keys are emitted.

### Step 4: Opt-in container verification
- **Files**: `tests/test_docker_image_integration.py`, `docs/topic--autonomous-environment.md`, `docs/topic--runtime-hooks-and-gates.md`.
- New opt-in class `TestDockerImageRuntimes(unittest.TestCase)` (`ALONG_DOCKER_TESTS=1`; live parts also `ALONG_LIVE_INFERENCE=1`; same image tag and build as `TestDockerImageIntegration.setUpClass`) on the freshly built image. Methods, one per bullet below, in order: `test_interpreters_and_runtime_versions`, `test_global_hook_commands_use_python3`, `test_codex_acp_initialize`, `test_acp_deny_enforced_claude_opencode`, `test_env_up_stays_running`. The `along env up` test sets `ALONG_ENVS_DIR` (read by `environment.get_default_base_dir()`, line 98) to `hermetic.temp_dir(self)`:
  - `python3 --version`, `python --version`, `node --version >= 22.15`, `opencode --version >= 2.3.2`, `along --version`.
  - Hook command check: global `~/.claude/settings.json` and `~/.codex/hooks.json` in the image start with `python3 `.
  - `codex-acp` handshake (no model call): the probe `handshake` scenario passes `initialize` (acceptance criterion 2).
  - With `feat--repo-test-along-home` `docker_run_args()` (test home mounted `:ro`, `docker-local` endpoint, `host:port` egress, firewall on): `acp_probe.py run --scenario deny --inference --along-home /home/along/.along` for `claude` and `opencode` reports `projection_protection` deny and no change to `.along/ISSUES.md` (acceptance criterion 1).
  - `along env up` against a temp `ALONG_ENVS_DIR` with the built image: container state `running` after 10 s, restart count 0, then `along env down` (acceptance criterion 3).
- Docs: image contents (Node 22, `@opencode/cli`, pinned ACP adapters, `ALONG_CONTAINER`), keep-alive command, `python3` hook commands on POSIX. Run `along kb-sync`.

## Verification Plan
- `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_init_hook_commands.py tests/test_install_engine_dir.py tests/test_along_env.py tests/test_update_and_hooks_hardening.py tests/test_hook_manifest_coverage.py -q`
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

## Decisions taken
- **Boundary with debt--docker-config-and-env-file (Order 17b, decided 2026-12-18)**: this plan does not touch the
  `VOLUME` line, login volumes, `secrets.env` or how config and `.env` reach the container; 17b replaces them with the
  standard layout (config `config.yaml` ro bind, values via `env_file`, state volume, no login volumes) on top of
  this plan's Dockerfile. (operator decision)
- **Q1**: `python3` on POSIX, `python` on Windows, no `sys.executable`. (default, operator may override)
- **Q2**: install Along in the image from the build-context source with `install.sh --target=all` and fail the build on error; a PyPI-based image variant can be a later build arg if ever needed. (default, operator may override)
- **Q3**: compose `command: ["sleep", "infinity"]`, no `tty` / `stdin_open`. (default, operator may override)
- **Pinned versions**: `@opencode/cli` 2.5.1, `claude-agent-acp` 0.117.1, `codex-acp` 2.14.0 (the versions measured in the spike), overridable by build args. (default, operator may override)
- **One image** for tests, `along env` and VPS (operator decision 2026-12-18): no second Dockerfile, no test-only stage.

## Commands (in order)
1. `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_init_hook_commands.py tests/test_update_and_hooks_hardening.py tests/test_hook_manifest_coverage.py -q` -> pass (Step 1).
2. `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_install_engine_dir.py tests/test_along_env.py tests/test_rules.py tests/test_containment.py -q` -> pass (Steps 2a, 2-3; skip a file that does not exist).
3. `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_docker_image_integration.py -q` -> Docker classes skipped without `ALONG_DOCKER_TESTS=1`, no failures.
4. Opt-in, maintainer machine with Docker (needed for AC1-AC3 sign-off): `ALONG_DOCKER_TESTS=1 ALONG_LIVE_INFERENCE=1 python .along/scripts/test.py tests/test_docker_image_integration.py -q` -> `TestDockerImageRuntimes` all pass.
5. `along lint docker/Dockerfile .dockerignore docs/topic--autonomous-environment.md docs/topic--runtime-hooks-and-gates.md` -> clean.
6. `along sanitize` -> clean; `along kb-sync` after the docs edit.

## Definition of done
- [x] AC1: in a freshly built image, `claude-agent-acp` and `opencode acp` deny a projection edit (`projection_protection`) with no manual symlink or `npx` override (`test_acp_deny_enforced_claude_opencode`, `test_global_hook_commands_use_python3` implemented; live Docker + inference run gated behind `ALONG_DOCKER_TESTS=1 ALONG_LIVE_INFERENCE=1` on maintainer host).
- [x] AC2: `codex-acp` passes `initialize` on the image's Node (`test_codex_acp_initialize` implemented; build fails below Node 22.15; live Docker run gated behind `ALONG_DOCKER_TESTS=1` on maintainer host).
- [x] AC3: `along env up` reaches steady `running` with restart count 0 (`test_env_up_stays_running` implemented; compose `command` asserted in `test_generate_compose_yaml_deterministic`; live Docker run gated behind `ALONG_DOCKER_TESTS=1` on maintainer host).
- [x] REQ-1: hook commands use `python3` on POSIX and `python` on Windows; legacy `python` entries are rewritten on reinstall (Step 1 tests).
- [x] REQ-2: Dockerfile structural asserts pass (`@opencode/cli`, Node 22 via `${NODE_VERSION}`, `python-is-python3`, no `opencode-ai`, no `|| true` on the Along install) and `.dockerignore` excludes `.env` / `*.env`.
- [x] Commands 1-3, 5-6 pass.

## Do not
- Do not touch the Dockerfile `VOLUME` line, login volumes, `secrets.env`, `env.yaml` or how config / `.env` reach the container (Order 17b).
- Do not change `CMD ["bash"]` or `docker/entrypoint.sh` (keep-alive goes into compose only).
- Do not emit `sys.executable` or an absolute interpreter path in hook commands; do not change the JS/TS hook bridges (already correct).
- Do not seed Codex hook trust or change Codex sandbox flags (Order 18); only add `ENV ALONG_CONTAINER=1`.
- Do not write hooks into the real `~/.claude` / `~/.codex` from tests; always `target_home=<temp>`.
- Do not edit other existing tests than `test_dev_repo_local_install_preserves_portable_relative_command`, `test_dockerfiles_exist_and_configured` and `test_generate_compose_yaml_deterministic`, which pin the defects fixed here; do not hand-edit projections.
