---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-21
slug: autonomous-multi-runtime-mvp
agent: antigravity
branch: main
commit: eb9d8033
summary: 'Completed Steps 1-4 of autonomous-multi-runtime-mvp: daemon default and git identity env vars (G3, G4), local image build via --build-context (G5), pinned @openai/codex 0.176.1 in docker/Dockerfile (G6), and VPS quick-start docs; Step 5 live VPS acceptance and Step 6 epic closure remain open.'
milestone: v5.0.0-agent-run-protocol-and-observability
issues_advanced: []
issues_completed: []
decisions: []
files: [config/along-host-config.schema.json, docker/Dockerfile, docs/topic--autonomous-environment.md, docs/topic--vps-service-and-access.md, scripts/alongkit/commands/env.py, scripts/alongkit/environment.py, tests/test_along_env.py, tests/test_docker_image_integration.py]
---

# Session: Autonomous multi runtime mvp

## Summary
Completed Steps 1-4 of autonomous-multi-runtime-mvp: daemon default and git identity env vars (G3, G4), local image build via --build-context (G5), pinned @openai/codex 0.176.1 in docker/Dockerfile (G6), and VPS quick-start docs; Step 5 live VPS acceptance and Step 6 epic closure remain open.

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

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: autonomous-multi-runtime-mvp
- 2026-12-20T23:42:47Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-20T23:43:26Z plan approved (along scratch; approved_via: cli-unverified)
- 2026-12-20T23:43:42Z step 1: pending -> in-progress
- 2026-12-20T23:44:06Z edit scripts/alongkit/environment.py
- 2026-12-20T23:44:07Z edit config/along-host-config.schema.json
- 2026-12-20T23:44:08Z edit tests/test_along_env.py
- 2026-12-20T23:44:36Z step 1: in-progress -> passed
- 2026-12-20T23:44:40Z step 2: pending -> in-progress
- 2026-12-20T23:45:03Z edit scripts/alongkit/environment.py
- 2026-12-20T23:45:04Z edit scripts/alongkit/commands/env.py
- 2026-12-20T23:45:05Z edit config/along-host-config.schema.json
- 2026-12-20T23:45:06Z edit tests/test_along_env.py
- 2026-12-20T23:45:35Z step 2: in-progress -> passed
- 2026-12-20T23:45:39Z step 3: pending -> in-progress
- 2026-12-20T23:45:50Z edit docker/Dockerfile
- 2026-12-20T23:45:51Z edit tests/test_along_env.py
- 2026-12-20T23:45:52Z edit tests/test_docker_image_integration.py
- 2026-12-20T23:46:13Z step 3: in-progress -> passed
- 2026-12-20T23:46:16Z step 4: pending -> in-progress
- 2026-12-20T23:46:29Z edit docs/topic--autonomous-environment.md
- 2026-12-20T23:46:30Z edit docs/topic--vps-service-and-access.md
- 2026-12-20T23:46:49Z step 4: in-progress -> passed
- 2026-12-20T23:50:52Z test pass (Wrap Quality Gate)

### Review step-1

#### Step 1 Review: Environment runs the daemon and has a git identity (G3, G4)

##### Verdict

VERDICT: PASS

##### Changes Reviewed

- `scripts/alongkit/environment.py`:
  - Added `_validate_git_author()` enforcing `{name: <text>, email: <address>}` with exact keys `{"name", "email"}`, non-empty strings, and `@` in `email`.
  - Updated `load_env_config()` to parse and validate `daemon` (bool, default `True`) and `git_author` (dict, default `{}`) and include both in the returned dictionary.
  - Updated `save_env_config()` to validate `daemon` / `git_author`, persist `daemon`, and write `git_author` in block style when non-empty (removing it if cleared).
  - Updated `env_up()` fresh-config dictionary to set `"daemon": True`.
  - Updated `generate_compose_yaml()` to emit `GIT_AUTHOR_NAME`, `GIT_AUTHOR_EMAIL`, `GIT_COMMITTER_NAME`, `GIT_COMMITTER_EMAIL` in order (defaulting to `Along Runner (<name>)` and `along-<name>@localhost`), and to emit `command: ["along", "daemon", "start", "--foreground"]` plus `working_dir: "/workspace"` right after `cap_add` when `daemon` is true and `repo` is non-empty, otherwise `command: ["sleep", "infinity"]` with no `working_dir`.
- `config/along-host-config.schema.json`:
  - Added `environment.daemon` (`boolean`) and `environment.git_author` (`object`, `additionalProperties: false`, required `name` and `email`, `string`, `minLength: 1`).
- `tests/test_along_env.py`:
  - Updated `test_generate_compose_yaml_deterministic` and `test_compose_standard_layout` for daemon default when `repo` is set.
  - Added `test_compose_daemon_command_when_repo_set`, `test_compose_keepalive_without_repo_or_with_daemon_false`, `test_compose_git_identity_default_and_custom`, and `test_load_env_config_rejects_bad_daemon_and_git_author`.

##### Out-of-Plan Observations (Unchanged)

- `scripts/alongkit/hostconfig.py` (`_validate_environment`) and `config/along-host-config.example.yaml` are outside `plan.md` Touches. `config/along-host-config.example.yaml` is also locked byte-for-byte to `hostconfig.EXAMPLE_TEMPLATE` by `tests/test_hostconfig.py`. Neither file was modified.

##### Verification

- `$env:ALONG_TEST_MODE="affected"; python .along/scripts/test.py tests/test_along_env.py tests/test_hostconfig.py -q` -> `Ran 66 tests in 9.910s`, `OK`.
- `along graph-impact scripts/alongkit/environment.py` -> `0 nodes impacted`, `0 additional files affected`.

##### Gate Execution Manifest

- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [tests/test_along_env.py, tests/test_hostconfig.py: 66/66]
- Diff Scope Audit: EXECUTED (PASS) [only plan Step 1 files modified]
- Requirement Traceability: EXECUTED (PASS) [G3, G4]
- Blast Radius: EXECUTED (PASS) [code-review-graph: 0 impacted nodes]
- Documentation Parity: SKIPPED (Step 4 handles docs)
- Clean Typography: EXECUTED (PASS) [ASCII only]

### Review step-2

#### Step 2 Review: Local image build for a fresh VPS (G5)

##### Verdict

VERDICT: PASS

##### Changes Reviewed

- `scripts/alongkit/environment.py`:
  - Added `LOCAL_IMAGE = "along-autonomous:local"` next to `DEFAULT_IMAGE`.
  - Added `_check_build_context(path)` checking `os.path.isfile(os.path.join(path, "docker", "Dockerfile"))` and raising `EnvConfigError(f"build_context '{path}' has no docker/Dockerfile")`.
  - Updated `load_env_config()` and `save_env_config()` to validate `build_context` (string, empty or absolute path), return it from `load_env_config()`, and persist it when non-empty (deleting when cleared).
  - Updated `generate_compose_yaml()` to insert `build: {context: <abs>, dockerfile: "docker/Dockerfile"}` right after `image` when `build_context` is non-empty, and swap `DEFAULT_IMAGE` to `LOCAL_IMAGE` while keeping any custom `image`.
  - Updated `env_up()` to accept `build_context: Optional[str] = None`, normalize non-empty values via `os.path.abspath`, initialize `"build_context": ""` on fresh configs, and validate via `_check_build_context()` before saving config or writing compose.
  - Updated `env_update()` to call `_check_build_context()` when `build_context` is non-empty and execute `compose build` instead of `compose pull` (never passing `--build`), followed by `compose up -d`.
- `scripts/alongkit/commands/env.py`:
  - Added `--build-context` argument to `along env up` and forwarded `build_context=parsed.build_context` to `environment.env_up()`.
  - Updated usage strings in help text, `up --help`, and `require_entity_name`.
- `config/along-host-config.schema.json`:
  - Added `environment.build_context` (`string`).
- `tests/test_along_env.py`:
  - Added `test_compose_build_context_sets_build_and_local_image`, `test_env_up_build_context_without_dockerfile_raises`, `test_env_update_with_build_context_builds_not_pulls`, and `test_cli_up_build_context_flag`.

##### Verification

- `$env:ALONG_TEST_MODE="affected"; python .along/scripts/test.py tests/test_along_env.py -q` -> `Ran 48 tests in 6.663s`, `OK`.
- `along graph-impact scripts/alongkit/commands/env.py` -> 2 nodes directly changed, 9 nodes impacted, 2 additional files affected (expected callers via CLI dispatcher).

##### Gate Execution Manifest

- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [tests/test_along_env.py: 48/48]
- Diff Scope Audit: EXECUTED (PASS) [only plan Step 2 files modified]
- Requirement Traceability: EXECUTED (PASS) [G5]
- Blast Radius: EXECUTED (PASS) [code-review-graph: commands/env.py + environment.py]
- Documentation Parity: SKIPPED (Step 4 handles docs)
- Clean Typography: EXECUTED (PASS) [ASCII only]

### Review step-3

#### Step 3 Review: Codex CLI in the image (G6)

##### Verdict

VERDICT: PASS

##### Check & Changes Reviewed

- Pre-check: `git grep -n "@openai/codex" docker/` returned zero matches (exit 1), confirming Orders 17/18 had not installed `@openai/codex` in `docker/Dockerfile`.
- `docker/Dockerfile`:
  - Added `ARG CODEX_VERSION=0.176.1` alongside `OPENCODE_VERSION`, `CLAUDE_AGENT_ACP_VERSION`, and `CODEX_ACP_VERSION`.
  - Added `"@openai/codex@${CODEX_VERSION}"` to the existing global `npm install -g` layer.
- `tests/test_along_env.py`:
  - Updated `TestDockerAssetsIntegrity.test_dockerfiles_exist_and_configured` to assert `ARG CODEX_VERSION=` and `@openai/codex@${CODEX_VERSION}`.
- `tests/test_docker_image_integration.py`:
  - Added opt-in `TestDockerImageRuntimes.test_codex_cli_present` verifying `codex --version` exits 0 and prints `CODEX_VERSION` (default `0.176.1`).

##### Note on Live Docker Verification

- `TestDockerImageRuntimes.test_codex_cli_present` is gated by `ALONG_DOCKER_TESTS=1` and was skipped as expected without faking the opt-in env var. Live Docker image build and runtime verification belong to Step 5 / operator Docker host.

##### Verification

- `$env:ALONG_TEST_MODE="affected"; python .along/scripts/test.py tests/test_along_env.py tests/test_docker_image_integration.py -q` -> `Ran 68 tests in 6.774s`, `OK (skipped=20)`.

##### Gate Execution Manifest

- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [tests/test_along_env.py: 48/48; tests/test_docker_image_integration.py: 20 skipped as expected]
- Diff Scope Audit: EXECUTED (PASS) [only plan Step 3 files modified]
- Requirement Traceability: EXECUTED (PASS) [G6]
- Blast Radius: SKIPPED (Dockerfile and test-only changes; verified by targeted test suite)
- Documentation Parity: SKIPPED (Step 4 handles docs)
- Clean Typography: EXECUTED (PASS) [ASCII only]

### Review step-4

#### Step 4 Review: Docs - VPS quick start

##### Verdict

VERDICT: PASS

##### Changes Reviewed

- `docs/topic--autonomous-environment.md`:
  - Updated `updated` front-matter date to `2026-12-21`.
  - Updated sections 3.1, 3.3, and 4 to reflect `daemon: true`, optional `git_author` and `build_context`, default `command: ["along", "daemon", "start", "--foreground"]` in `working_dir: "/workspace"` with `["sleep", "infinity"]` fallback, `GIT_AUTHOR_*` / `GIT_COMMITTER_*` env vars, and `@openai/codex` (`CODEX_VERSION=0.176.1`).
  - Updated section 6 `along env up` with `--build-context <along-checkout>` and documentation of `daemon`, `git_author`, and `build_context`.
  - Added section 6 `### Fresh Ubuntu VPS` covering prerequisites, `config.yaml` + `.env` pair, and one-command `along env up <name> --repo <url> --build-context /opt/along-src`.
  - Updated section 6 `along env update` to describe `compose build` when `build_context` is set.
- `docs/topic--vps-service-and-access.md`:
  - Added `### Container Variant (along env)` in section 6 explaining that the container runs `along daemon start --foreground` directly in `/workspace` (no `systemd` unit) and linking to `./topic--autonomous-environment.md#fresh-ubuntu-vps`.
- `llms-full.txt`:
  - Recompiled automatically by `python scripts/along_kb_sync.py`.

##### Verification

- `python scripts/along_kb_sync.py` -> exit 0, 845 relative Markdown links verified, `docs/INDEX.md` unchanged, `llms-full.txt` compiled (22 documents).

##### Gate Execution Manifest

- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: SKIPPED (doc-only step; full verification runs next)
- Diff Scope Audit: EXECUTED (PASS) [only plan Step 4 docs + compiled llms-full.txt modified]
- Requirement Traceability: EXECUTED (PASS) [Step 4 VPS quick start]
- Blast Radius: EXECUTED (PASS) [along_kb_sync link integrity gate]
- Documentation Parity: EXECUTED (PASS)
- Clean Typography: EXECUTED (PASS) [ASCII only]
