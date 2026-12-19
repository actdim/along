---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-20
slug: linux-container-acp-hook-gaps
agent: antigravity
branch: feat/release-5-0-planning
commit: '66501280'
summary: POSIX python3 hook commands, ALONG_ENGINE_DIR engine separation, Dockerfile Node 22 / @opencode/cli / pinned ACP adapters / ruamel.yaml / .dockerignore / symlink-safe scripts/along, compose sleep infinity keep-alive, opt-in TestDockerImageRuntimes and docs. Live Docker + inference checks remain gated behind ALONG_DOCKER_TESTS=1 and ALONG_LIVE_INFERENCE=1 for maintainer host sign-off.
milestone: v5.0.0-agent-run-protocol-and-observability
issues_advanced: []
issues_completed: [bug--linux-container-acp-hook-gaps]
decisions: []
files: [.along/ISSUES/bug--linux-container-acp-hook-gaps.md, .along/ISSUES/bug--linux-container-acp-hook-gaps/plan.md, .dockerignore, docker/Dockerfile, docs/topic--autonomous-environment.md, docs/topic--runtime-hooks-and-gates.md, install.sh, scripts/along, scripts/alongkit/environment.py, scripts/alongkit/hooks/config.py, scripts/alongkit/hooks/containment.py, scripts/alongkit/install.py, scripts/alongkit/rules.py, scripts/install_manifest.py, tests/test_along_env.py, tests/test_docker_image_integration.py, tests/test_init_hook_commands.py, tests/test_install_engine_dir.py]
---

# Session: Linux container acp hook gaps

## Summary
POSIX python3 hook commands, ALONG_ENGINE_DIR engine separation, Dockerfile Node 22 / @opencode/cli / pinned ACP adapters / ruamel.yaml / .dockerignore / symlink-safe scripts/along, compose sleep infinity keep-alive, opt-in TestDockerImageRuntimes and docs. Live Docker + inference checks remain gated behind ALONG_DOCKER_TESTS=1 and ALONG_LIVE_INFERENCE=1 for maintainer host sign-off.

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: role-based; plan revision 2; approved: true.

| Step | Title | Status | Retries | Review |
| --- | --- | --- | --- | --- |
| 1 | Step 1 | passed | 0 | yes |
| 2 | Step 2 | passed | 0 | yes |
| 3 | Step 3 | passed | 0 | yes |
| 4 | Step 4 | passed | 0 | yes |
| 5 | Step 5 | passed | 0 | yes |

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: linux-container-acp-hook-gaps
- 2026-12-19T02:11:08Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-19T02:11:40Z step 1: pending -> in-progress
- 2026-12-19T02:12:06Z edit scripts/alongkit/hooks/config.py
- 2026-12-19T02:12:07Z edit tests/test_init_hook_commands.py
- 2026-12-19T02:13:30Z step 1: in-progress -> passed
- 2026-12-19T02:13:37Z step 2: pending -> in-progress
- 2026-12-19T02:14:12Z edit scripts/alongkit/install.py
- 2026-12-19T02:14:13Z edit scripts/install_manifest.py
- 2026-12-19T02:14:14Z edit scripts/alongkit/hooks/config.py
- 2026-12-19T02:14:15Z edit scripts/alongkit/rules.py
- 2026-12-19T02:14:16Z edit scripts/alongkit/hooks/containment.py
- 2026-12-19T02:14:17Z edit install.sh
- 2026-12-19T02:14:33Z edit tests/test_install_engine_dir.py (x2)
- 2026-12-19T02:15:18Z step 2: in-progress -> passed
- 2026-12-19T02:15:32Z step 3: pending -> in-progress
- 2026-12-19T02:15:34Z edit docker/Dockerfile
- 2026-12-19T02:15:35Z edit .dockerignore
- 2026-12-19T02:15:36Z edit scripts/along
- 2026-12-19T02:15:37Z edit tests/test_along_env.py
- 2026-12-19T02:16:04Z step 3: in-progress -> passed
- 2026-12-19T02:16:11Z step 4: pending -> in-progress
- 2026-12-19T02:16:12Z edit scripts/alongkit/environment.py
- 2026-12-19T02:16:13Z edit tests/test_along_env.py
- 2026-12-19T02:16:35Z step 4: in-progress -> passed
- 2026-12-19T02:16:47Z step 5: pending -> in-progress
- 2026-12-19T02:17:22Z edit tests/test_docker_image_integration.py
- 2026-12-19T02:17:23Z edit docs/topic--autonomous-environment.md
- 2026-12-19T02:17:25Z edit docs/topic--runtime-hooks-and-gates.md
- 2026-12-19T02:18:39Z step 5: in-progress -> passed
- 2026-12-19T02:19:11Z edit .along/ISSUES/bug--linux-container-acp-hook-gaps.md
- 2026-12-19T02:19:25Z edit .along/ISSUES/bug--linux-container-acp-hook-gaps/plan.md
- 2026-12-19T02:23:10Z test FAIL (Wrap Quality Gate)
- 2026-12-19T02:23:20Z denied [team_step_active] edit_file: along-team Step Violation [gate: team-step-active]: 'linux-container-acp-hook-gaps' runs the along-team step loop, but no step is in progress, so 'install.sh...
- 2026-12-19T02:23:24Z step 2: passed -> in-progress
- 2026-12-19T02:23:29Z resolved denial d-d7e48f [team_step_active] by retry
- 2026-12-19T02:23:29Z edit install.sh
- 2026-12-19T02:23:48Z step 2: in-progress -> passed
- 2026-12-19T02:29:23Z test FAIL (Wrap Quality Gate)
- 2026-12-19T02:33:12Z test FAIL (Wrap Quality Gate)
- 2026-12-19T02:37:44Z test FAIL (Wrap Quality Gate)
- 2026-12-19T22:30:45Z plan approved (along start --approved; approved_via: cli-unverified)
- 2026-12-19T22:35:05Z test FAIL (Wrap Quality Gate)
- 2026-12-19T22:38:56Z test FAIL (Wrap Quality Gate)
- 2026-12-19T23:05:52Z test pass (Wrap Quality Gate)

### Review step-1

#### Review: Step 1 (POSIX hook interpreter)

VERDICT: PASS

##### Changes Reviewed
- `scripts/alongkit/hooks/config.py`: added `_hook_python()` returning `"python" if os.name == "nt" else "python3"` directly above `get_hook_command()`, and updated `get_hook_command()` return string to use `{_hook_python()}`.
- `tests/test_init_hook_commands.py`: updated `test_dev_repo_local_install_preserves_portable_relative_command` to use `_hook_python()`; added `test_hook_command_uses_python3_on_posix`, `test_hook_command_uses_python_on_windows`, and `test_reinstall_rewrites_legacy_python_hook_on_posix` (patching `alongkit.hooks.config._hook_python`, never global `os.name`, using temp `target_home` only).

##### Verification
- Ran `$env:ALONG_TEST_MODE="affected"; python .along/scripts/test.py tests/test_init_hook_commands.py tests/test_update_and_hooks_hardening.py tests/test_hook_manifest_coverage.py -q`.
- Result: exit 0 (`Ran 52 tests in 52.495s`, `OK`).

##### Notes
- No absolute interpreter path or `sys.executable` emitted.
- JS/TS hook bridges untouched.
- Foreign hooks preserved and second reinstall returns `present` with byte-identical manifests.

### Review step-2

#### Review: Step 2 (Plan Step 2a: ALONG_ENGINE_DIR separation)

VERDICT: PASS

##### Changes Reviewed
- `scripts/alongkit/install.py`: added `Homes.engine`, defaulted to `os.environ.get("ALONG_ENGINE_DIR") or along_val` (so overriding `along=` without `ALONG_ENGINE_DIR` still keeps `engine == along`), updated `Homes.bin`, `planned_files()`, `owned_roots()`, and `sync_manifest()` (manifest location and `homes.engine` entry).
- `scripts/install_manifest.py`: updated `show` and `uninstall` to use `resolved_homes.engine` so manifest lookup matches `sync_manifest()` when `ALONG_ENGINE_DIR` is set.
- `scripts/alongkit/hooks/config.py`: `resolve_installed_hook_script()` checks `<ALONG_ENGINE_DIR>/bin/along_hook.py` before `global_dir`.
- `scripts/alongkit/rules.py`: `get_global_rules_dir()` prefers `<ALONG_ENGINE_DIR>/rules` when configured and present.
- `scripts/alongkit/hooks/containment.py`: denied write roots (now lines 478-483, shifted from line 377 cited in plan) also deny `<ALONG_ENGINE_DIR>/bin` using `(os.environ if env is None else env)`.
- `install.sh`: added `ALONG_ENGINE_DIR`, `--engine-dir <path>` / `--engine-dir=<path>`, exported `ALONG_ENGINE_DIR` before invoking Python engines, and routed both `rules/` (line 263) and `bin/` (line 272, missing from plan text) to `${ALONG_ENGINE_DIR:-$ALONG_HOME}`. Preserved LF line endings (`CR=0`).
- `tests/test_install_engine_dir.py` (new): added all 5 tests using `hermetic.temp_dir(self)` with zero `shutil.rmtree(..., ignore_errors=True)`.

##### Verification
- Ran `$env:ALONG_TEST_MODE="affected"; python .along/scripts/test.py tests/test_install_engine_dir.py tests/test_installers.py tests/test_rules.py tests/test_workspace_containment.py -q`.
- Result: exit 0 (`Ran 97 tests in 35.042s`, `OK (skipped=5)`).
- Confirmed `install.sh` has `CR=0`.

##### Notes
- Host behavior is unchanged when `ALONG_ENGINE_DIR` is unset.
- Re-checked after full-suite gate flagged `test_09_installer_artifact_parity`: changed `install.sh` `install_along_scripts()` to keep `local along_bin="$along_home/bin"` followed by `if [ -n "$ALONG_ENGINE_DIR" ]; then along_bin="$ALONG_ENGINE_DIR/bin"; fi`, preserving the `\$along_home/bin` parity probe without touching `tests/test_skills_and_scripts.py`. Confirmed `CR=0` and `test_09_installer_artifact_parity` OK (1 test in 0.001s) and `along lint install.sh` passed.
- Known gap flagged for follow-up: `opencode_plugin.js` and `pi_extension.ts` do not check `ALONG_ENGINE_DIR` (left untouched per plan "Do not"); Step 2 sets `ENV ALONG_HOOK_SCRIPT=/opt/along/bin/along_hook.py` in `docker/Dockerfile` so the container image stays functional without modifying JS/TS bridges.

### Review step-3

#### Review: Step 3 (Plan Step 2: Dockerfile and build context)

VERDICT: PASS

##### Changes Reviewed
- `docker/Dockerfile` (LF, `CR=0`):
  - `NODE_VERSION=22.x`, NodeSource URL uses `node_${NODE_VERSION}` (no `node_20.x`), build-time guard requires Node >= 22.15.
  - Added `python-is-python3` to apt packages.
  - Added build args `OPENCODE_VERSION=2.5.1`, `CLAUDE_AGENT_ACP_VERSION=0.117.1`, `CODEX_ACP_VERSION=2.14.0` and pinned npm install for `@anthropic-ai/claude-code`, `@opencode/cli@${OPENCODE_VERSION}`, `@agentclientprotocol/claude-agent-acp@${CLAUDE_AGENT_ACP_VERSION}`, `@agentclientprotocol/codex-acp@${CODEX_ACP_VERSION}`.
  - Removed silent `pip3 install ... actdim-along 2>/dev/null || true`; added explicit `pip3 install --no-cache-dir --break-system-packages "ruamel.yaml>=0.18"` so `along_exec.py` (`bootstrap.ensure_deps()`) and `along_hook.py` run without runtime download or silent fail-open.
  - Added `ENV ALONG_CONTAINER=1`, `ENV ALONG_ENGINE_DIR=/opt/along`, `ENV ALONG_HOOK_SCRIPT=/opt/along/bin/along_hook.py` (so unmodified JS/TS bridges locate `/opt/along/bin/along_hook.py` on consumer repos).
  - Installed Along from `COPY . /opt/along-src` via `setpriv --reuid=1000 --regid=1000 --init-groups env HOME=/home/along ALONG_HOME=/home/along/.along ALONG_ENGINE_DIR=/opt/along bash /opt/along-src/install.sh --target=all`, then `chown -R root:root /opt/along && chmod -R a+rX /opt/along && ln -s /opt/along/bin/along /usr/local/bin/along && rm -rf /opt/along-src`.
  - Build-time checks verify `along --version`, `/opt/along/bin/along_hook.py`, absence of `/home/along/.along/bin`, and separate `grep -q` checks on both `/home/along/.claude/settings.json` and `/home/along/.codex/hooks.json` (fixing the multi-file `grep -q` OR semantics from the plan snippet).
  - Preserved `VOLUME` line and `CMD ["bash"]` untouched.
- `.dockerignore` (new, LF, `CR=0`): excludes `.git/`, `node_modules/`, `.venv/`, `**/__pycache__/`, `.along/.session/`, `.along/diagnostics/`, `.along/worktrees/`, `site/`, `dist/`, `.env`, `*.env`, `**/.env`, `**/*.env`.
- `scripts/along` (LF, `CR=0`): resolved symlinks via POSIX `readlink` loop so `/usr/local/bin/along -> /opt/along/bin/along` finds `/opt/along/bin/along_exec.py`.
- `tests/test_along_env.py`: updated `test_dockerfiles_exist_and_configured` and added `test_dockerignore_excludes_secrets_and_state`.

##### Verification
- Ran `$env:ALONG_TEST_MODE="affected"; python .along/scripts/test.py tests/test_along_env.py -q`.
- Result: exit 0 (`Ran 34 tests in 9.355s`, `OK`).
- Confirmed LF endings (`CR=0`) on `docker/Dockerfile`, `.dockerignore`, and `scripts/along`.

##### Notes
- `docker build` itself is gated for a maintainer host with Docker (not invoked in default hermetic suite).

### Review step-4

#### Review: Step 4 (Plan Step 3: along env up keep-alive)

VERDICT: PASS

##### Changes Reviewed
- `scripts/alongkit/environment.py`: added `"command": ["sleep", "infinity"]` immediately after `"cap_add"` in `generate_compose_yaml()` `runner_service`. Left `CMD ["bash"]` and `docker/entrypoint.sh` untouched; did not add `tty` or `stdin_open`.
- `tests/test_along_env.py`: extended `test_generate_compose_yaml_deterministic` to assert `runner["command"] == ["sleep", "infinity"]` and absence of `tty` and `stdin_open`.

##### Verification
- Ran `$env:ALONG_TEST_MODE="affected"; python .along/scripts/test.py tests/test_along_env.py -q`.
- Result: exit 0 (`Ran 34 tests in 6.574s`, `OK`).

### Review step-5

#### Review: Step 5 (Plan Step 4: opt-in container verification and docs)

VERDICT: PASS

##### Changes Reviewed
- `tests/test_docker_image_integration.py`: added `TestDockerImageRuntimes` gated behind `ALONG_DOCKER_TESTS=1` (and `ALONG_LIVE_INFERENCE=1` for `test_acp_deny_enforced_claude_opencode`), reusing `TestDockerImageIntegration.image_tag`, using `hermetic.temp_dir(self, "envs")` for `ALONG_ENVS_DIR`, mounting `tests/conformance/acp_probe.py:ro` with `PYTHONPATH=/opt/along/bin`, and testing preinstalled `codex-acp` and `claude-agent-acp` without `npx` downloads. Added all 5 methods: `test_interpreters_and_runtime_versions`, `test_global_hook_commands_use_python3`, `test_codex_acp_initialize`, `test_acp_deny_enforced_claude_opencode`, `test_env_up_stays_running`.
- `docs/topic--autonomous-environment.md`: updated `compose.yaml` example with `command: ["sleep", "infinity"]` and updated Section 4 for Node.js 22 (>= 22.15), `python-is-python3`, `ruamel.yaml>=0.18`, `@opencode/cli` 2.5.1, pinned ACP adapters, `ALONG_CONTAINER=1`, `ALONG_ENGINE_DIR=/opt/along`, `ALONG_HOOK_SCRIPT=/opt/along/bin/along_hook.py`, `/usr/local/bin/along` symlink resolution, and `.dockerignore`.
- `docs/topic--runtime-hooks-and-gates.md`: documented `_hook_python()` (`python3` on POSIX, `python` on Windows, legacy rewrite on reinstall) and `ALONG_ENGINE_DIR` separation across install, hook resolution, rules lookup, and containment.

##### Verification
- `python scripts/along_kb_sync.py` -> exit 0.
- `python scripts/along_kb_sync.py --check` -> exit 0 (39 + 826 links verified).
- `python scripts/along_exec.py lint docker/Dockerfile .dockerignore docs/topic--autonomous-environment.md docs/topic--runtime-hooks-and-gates.md` -> exit 0 (all checks passed).
- `python scripts/along_exec.py sanitize` -> exit 0 (`1694 files scanned, no banned characters`).
- `$env:ALONG_TEST_MODE="affected"; python .along/scripts/test.py -n auto tests/test_init_hook_commands.py tests/test_update_and_hooks_hardening.py tests/test_hook_manifest_coverage.py tests/test_install_engine_dir.py tests/test_along_env.py tests/test_rules.py tests/test_workspace_containment.py tests/test_docker_image_integration.py tests/test_zz_hermetic_suite.py tests/test_alongkit.py -q` -> exit 0 (`248 passed, 19 skipped, 34 warnings, 26 subtests passed in 32.23s`).

##### Notes
- Live Docker + inference checks (`ALONG_DOCKER_TESTS=1 ALONG_LIVE_INFERENCE=1`) remain opt-in and unexecuted on this Windows host; must be run on a maintainer host with Docker and local inference for final AC1-AC3 runtime sign-off.
