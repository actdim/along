---
protocol: along
slug: autonomous-environment
title: Autonomous Environment Architecture & Docker Isolation
type: topic
category: architecture
status: active
created: 2026-10-23
updated: 2026-12-28
tags: [architecture, docker, isolation, autonomous, environment, security, vps]
---

# Autonomous Environment Architecture & Docker Isolation

Comprehensive operational guide and architecture specification for isolated autonomous agent execution environments using Docker and Along Protocol.

---

## 1. Architectural Motivation & Threat Model

When executing autonomous AI agents without human confirmation on remote servers or VPS instances, host environments face substantial operational risks:
- Unbounded Command Execution: Arbitrary commands (e.g. bash scripts, package installers, build hooks) executed by agents cannot be verified as safe purely from static command text.
- Runtime Sandbox Asymmetry: Proprietary sandbox mechanisms (such as Claude Code bubblewrap sandboxes) cover only a single runtime, leaving other tools (OpenCode, Codex, custom scripts) uncontained.
- Host Contamination: Accidental file deletion, port conflicts, host credential leaks, or runaway background processes can disrupt server integrity.

As codified in [ADR-2026-10-17--docker-isolation-now-gvisor-later](./decisions/ADR-2026-10-17--docker-isolation-now-gvisor-later.md), Along adopts a container-based isolation model:
- The VPS acts as the outer, disposable physical boundary.
- Inside the host, each project environment maps strictly to one dedicated Docker container and one isolated host filesystem directory.
- Container boundaries enforce non-root user execution, strict volume boundaries, and an egress firewall allowlist.

---

## 2. Environment Architecture & Isolation Model

Each environment managed by `along env` adheres to the single `config.yaml` + `.env` pair used across host, tests, and VPS deployments:

```text
Host / VPS (/srv/along/envs/<name>/)
|-- config.yaml     (Along host config + environment: section)
|-- .env            (Mode 600 values for ${VAR} refs, names-only template)
`-- compose.yaml    (Deterministic docker compose specification)
        |
        v
Container Boundary (along-<name>)
|-- Non-Root User: along (UID 1000, GID 1000 via setpriv)
|-- Egress Allowlist Firewall (iptables + ipset: model APIs, GitHub, PyPI, npm)
|-- Env Values: injected via env_file: [.env] (never mounted as a file)
|-- Config Bind: ./config.yaml -> /home/along/.along/config.yaml:ro
`-- Isolated Named Volumes:
    |-- state -> /home/along/.along (mutable state only; engine lives in /opt/along)
    |-- repo  -> /workspace (writable project checkout)
    `-- cache -> /home/along/.cache
```

### Container Level -> Source Mapping

| Container level / path | Source | Mechanism |
| :--- | :--- | :--- |
| `/home/along/.along/config.yaml` | Host environment folder `config.yaml` (or `tests/along-home/config.yaml` in tests) | Read-only bind mount (`:ro`) |
| Process environment (`${VAR}` values) | Host environment folder `.env` (mode `0600`) | Docker `env_file: [.env]` / `--env-file .env` (never mounted) |
| `/home/along/.along/*` (mutable state) | Docker named volume `state` | Named volume (`state:/home/along/.along`) |
| `/opt/along` (Along engine) | Unified container image (`ALONG_ENGINE_DIR=/opt/along`) | Read-only image layer; symlinked at `/usr/local/bin/along` |
| `/workspace/.along/config.yaml` | Cloned repository checkout | Tracked file in repo |
| Repo env values | Optional git-ignored `/workspace/.along/.env` | `env_file` (root `<repo>/.env` is never read) |
| `.claude`, `.opencode`, `.codex`, `.pi`, `.dsh` | Not mounted | No login volumes; routed harnesses use host-configured inference (`agy` is the Windows-only subscription exception; see [Host Local Inference Endpoints](./topic--local-inference.md)) |

### Persistent State Invariant
Mutable Along state, caches, and Git repository clones are stored in named Docker volumes (`state`, `repo`, `cache`). No runtime login volumes (`claude_auth`, `opencode_auth`, `.codex`) are mounted; harnesses use inference endpoints configured in `config.yaml` and `.env`.
- Stopping an environment with `along env down` preserves state and work in progress.
- Updating the image with `along env update` ships the new engine under `/opt/along` while sessions and diagnostics survive in the `state` volume.

### Future Hardening: gVisor Runtime
The `environment:` section in `config.yaml` includes an optional `gvisor: true` switch. When enabled on hosts with `runsc` installed, the generated `compose.yaml` appends `runtime: runsc` to provide kernel-level virtualization and protection against container escape vulnerabilities.

---

## 3. Directory Layout & Configuration Files

By default on Linux systems, environments are provisioned under `/srv/along/envs/<name>/` (configurable via `--dir` or the `ALONG_ENVS_DIR` environment variable).
Environment names are validated against `^[a-z0-9][a-z0-9_-]{0,62}$` to prevent directory traversal (`../`) and ensure container name safety.

### 3.1 config.yaml
Host-level Along configuration for the container plus a top-level `environment:` section for deployment fields (`telegram_chat_id` lives in `feedback.transports.telegram.chat_id`), serialized using comment-preserving `ruamel.yaml` round-trip editing via `alongkit.yamlcfg`:

```yaml
version: 1
environment:
  name: myproj
  repo: "https://github.com/actdim/along.git"
  branch: "main"
  runtimes:
    - claude-code
    - opencode
  egress_allowlist: []
  gvisor: false
  daemon: true
  # git_author: { name: "Along Runner (myproj)", email: "along-myproj@localhost" }
  # build_context: /opt/along-src
feedback:
  transports:
    telegram:
      chat_id: ""
```

Along inside the container validates `environment:` as a known top-level host config key and ignores it during normal operation.

### 3.2 .env
Uncommitted environment file created from a names-only template with restricted filesystem permissions (`chmod 0600` on POSIX). Template lines contain only variable names referenced as `${NAME}` in `config.yaml` plus `GITHUB_TOKEN=` and `TELEGRAM_BOT_TOKEN=` (no literal values; `ALONG_AUTONOMOUS=1` stays in `compose.yaml`):

```env
# Environment variables for config.yaml (mode 600, never commit)
GITHUB_TOKEN=
TELEGRAM_BOT_TOKEN=
```

Operators fill in values locally. Existing `.env` files are never overwritten.

### 3.3 compose.yaml
Deterministically synthesized compose specification created by `along env up` or `along env update`:

```yaml
# Generated by Along (along env) - do not edit by hand
services:
  runner:
    image: actdim/along-autonomous:latest
    container_name: along-myproj
    init: true
    restart: unless-stopped
    security_opt:
      - no-new-privileges:true
    sysctls:
      net.ipv6.conf.all.disable_ipv6: 1
    cap_add:
      - NET_ADMIN
    command:
      - along
      - daemon
      - start
      - --foreground
    working_dir: /workspace
    env_file:
      - .env
    environment:
      ALONG_ENV_NAME: myproj
      ALONG_AUTONOMOUS: "1"
      ALONG_REPO_URL: "https://github.com/actdim/along.git"
      ALONG_REPO_BRANCH: "main"
      ALONG_RUNTIMES: "claude-code,opencode"
      GIT_AUTHOR_NAME: "Along Runner (myproj)"
      GIT_AUTHOR_EMAIL: along-myproj@localhost
      GIT_COMMITTER_NAME: "Along Runner (myproj)"
      GIT_COMMITTER_EMAIL: along-myproj@localhost
    volumes:
      - ./config.yaml:/home/along/.along/config.yaml:ro
      - state:/home/along/.along
      - repo:/workspace
      - cache:/home/along/.cache

volumes:
  state:
  repo:
  cache:
```

### 3.4 Automatic Legacy Migration
Every `along env` lifecycle command (`up`, `down`, `status`, `update`) runs `yamlcfg.migrate_env_dir(env_dir)` once on folders that still contain `env.yaml` or `secrets.env`:
- Backs up originals atomically to `<ALONG_HOME>/.migration-backup/<UTC>/envs/<name>/` (outside any repository).
- Merges `env.yaml` settings into `config.yaml`'s `environment:` section (preserving existing sections and comments) and moves `telegram_chat_id` to `feedback.transports.telegram.chat_id`.
- Moves `secrets.env` to `.env` with mode `0600` (appending missing keys if `.env` already exists), removes the legacy files, and regenerates `compose.yaml`.
- Idempotent: rerunning after migration returns `False` and leaves `config.yaml` and `.env` unchanged.
- `along env update` emits a one-time notice when replacing legacy login volumes (`claude_auth`, `opencode_auth`); old named volumes are left untouched for manual removal.

---

## 4. Docker Assets & Container Hardening

The autonomous runtime container is built from a single unified `docker/Dockerfile`:
- Base System: Ubuntu 24.04 LTS (Noble Numbat).
- Non-Root User: Replaces default `ubuntu` UID/GID 1000 user (`userdel --remove ubuntu`) and provisions user `along` (UID 1000, GID 1000).
- Privilege Separation: `sudo` is completely removed from the image and no sudoers files exist. The container entrypoint starts as root to initialize networking, then drops privileges permanently to UID 1000 via `setpriv --reuid=1000 --regid=1000 --init-groups --no-new-privs`.
- Runtimes: Node.js 22 LTS (build-time guard enforces `>= 22.15` for `codex-acp` `createZstdDecompress`), Python 3.12 with `python-is-python3` so legacy `python` commands keep resolving, `ruamel.yaml>=0.18` installed explicitly, Along Protocol toolchain, `ipset`.
- Agent Tooling: Claude Code (`@anthropic-ai/claude-code`), OpenCode (`@opencode/cli`, default build arg `OPENCODE_VERSION=2.5.1` for V2 plugin compatibility `>= 2.3.2`), Codex CLI (`@openai/codex`, default build arg `CODEX_VERSION=0.176.1`), and preinstalled ACP adapters (`@agentclientprotocol/claude-agent-acp` `0.117.1`, `@agentclientprotocol/codex-acp` `2.14.0`) so ACP runs require no runtime `npx` download through the egress firewall.
- Engine Layout & Environment Markers: `ALONG_CONTAINER=1` identifies the container image; `ALONG_ENGINE_DIR=/opt/along` places `bin/`, `rules/`, and `install-manifest.json` in a root-owned read-only tree (`/usr/local/bin/along` symlinks to `/opt/along/bin/along`, and `scripts/along` resolves symlinks portably), keeping mutable user state in `/home/along/.along`. `docker/Dockerfile` declares `VOLUME ["/workspace", "/home/along/.along", "/home/along/.cache"]` with no login-directory volumes; one image serves tests, `along env`, and VPS deployments. If `/home/along/.along/config.yaml` is absent at startup, `docker/entrypoint.sh` prints a notice to stderr and continues with defaults. `ALONG_HOOK_SCRIPT=/opt/along/bin/along_hook.py` is exported so JS/TS hook bridges resolve the engine script without copying `bin/` into `/home/along/.along`. `.dockerignore` excludes `.git/`, `node_modules/`, `.venv/`, build outputs, `.along/.session/`, `.along/diagnostics/`, `.along/worktrees/`, and all `.env` / `*.env` files from the Docker build context.
- Daemon Default & Keep-Alive Fallback: When `environment.daemon` is `true` (default) and `environment.repo` is non-empty, `generate_compose_yaml()` emits `command: ["along", "daemon", "start", "--foreground"]` and `working_dir: "/workspace"` (no `tty` or `stdin_open`). When `repo` is empty or `daemon: false`, it emits `command: ["sleep", "infinity"]` with no `working_dir` so detached `along env up` stays running instead of exiting 0 on `CMD ["bash"]`; interactive `docker run -it` retains `CMD ["bash"]`.

---

## 5. Egress Firewall & Network Allowlist

Container network egress is strictly regulated at container startup by `docker/init-firewall.sh`:
- Fail-Closed Architecture: The container entrypoint enforces root firewall application before any agent processes start. If the firewall fails or NET_ADMIN capability is missing, the container exits immediately with an error, preventing open fallback. The firewall can only be bypassed with explicit `ALONG_FIREWALL=off`.
- Preserved Docker DNS: The `nat` table is never modified, preserving Docker's embedded DNS (127.0.0.11) DNAT rules in `DOCKER_OUTPUT` and `DOCKER_POSTROUTING`.
- Nameserver Scoping: Outbound DNS traffic on port 53 (UDP/TCP) is permitted exclusively to nameservers configured in `/etc/resolv.conf` (or `ALONG_RESOLV_CONF`). Generic outbound queries to arbitrary destinations (e.g. 1.1.1.1, 8.8.8.8) are blocked to prevent DNS tunnelling.
- IPv6 Traffic Blocking: IPv6 INPUT, FORWARD, and OUTPUT chains are set to default DROP policy with fast ICMP rejection.
- Dynamic IP Refresh: An in-container background daemon periodically resolves allowlisted hosts and swaps the active `along-allow` ipset table every `ALONG_FIREWALL_REFRESH` seconds (default: 300 s).
- Mandatory Endpoints:
  - `api.anthropic.com` (Anthropic Claude API)
  - `api.openai.com` (OpenAI API)
  - `generativelanguage.googleapis.com` (Google Gemini API)
  - `github.com` (Git repository clone and push via HTTPS and SSH)
  - `pypi.org` and `files.pythonhosted.org` (Python package installation)
  - `registry.npmjs.org` (Node.js package installation)
  - `api.telegram.org` (Telegram alerts and long-polling supervisor gateway)

Custom host additions can be specified in `config.yaml` under `environment.egress_allowlist` (or via `ALONG_EXTRA_EGRESS` comma-separated values) and are injected into the firewall via root-owned file `/run/along/egress.list`:

- **Bare host or CIDR** (`api.example.com`, `10.0.0.0/8`): added to the `along-allow` (`hash:net`) ipset, permitting outbound TCP ports `80,443` only.
- **Explicit `host:port` or `CIDR:port`** (`host.docker.internal:8080`, `10.0.0.0/8:5432`): port must be an integer in `1..65535` (invalid entries fail closed via `lockdown`). Resolved entries are added as `<ip>,tcp:<port>` (or `<cidr>,tcp:<port>`) to a separate `along-allow-port` (`hash:net,port`) ipset matched with `--match-set along-allow-port dst,dst` before the final `REJECT` rule, refreshed atomically via tmp + `ipset swap` alongside `along-allow`. This opens a single destination IP/port without disabling the firewall globally with `ALONG_FIREWALL=off`.
- **`extra_hosts` and `host.docker.internal` on Linux**: `config.yaml` `environment:` accepts an optional `extra_hosts` list of validated `name:host-gateway` or `name:IPv4` entries (emitted only when non-empty to keep default `config.yaml` files concise) and forwards them to `compose.yaml`. Passing `host.docker.internal:host-gateway` (or `docker run --add-host=host.docker.internal:host-gateway`) registers the host gateway in `/etc/hosts`, which `getent ahostsv4` in `docker/init-firewall.sh` resolves directly when populating `along-allow-port`.

---

## 6. CLI Command Reference

The `along env` toolchain provides six operational subcommands:

### along env up
Create and start an isolated Docker environment:
```bash
along env up myproj --repo https://github.com/actdim/along.git --branch main --build-context /opt/along-src
```
Flags:
- `<name>`: Environment name (required, must match `^[a-z0-9][a-z0-9_-]{0,62}$`).
- `--repo <url>`: Target Git repository clone URL.
- `--branch <branch>`: Target branch (default: `main`).
- `--build-context <along-checkout>`: Optional path to an Along checkout containing `docker/Dockerfile` (stored as an absolute path in `environment.build_context`).
- `--dir <path>`: Base environments directory or custom environment path.

Relevant `environment:` keys in `config.yaml`:
- `daemon` (`boolean`, default `true`): When `true` and `repo` is non-empty, `compose.yaml` runs `command: ["along", "daemon", "start", "--foreground"]` in `working_dir: "/workspace"`. Without a Telegram bot token the daemon idles in standby instead of exiting. When `repo` is empty or `daemon: false`, `compose.yaml` falls back to `command: ["sleep", "infinity"]` with no `working_dir`.
- `git_author` (`{name: <text>, email: <address>}`, optional): Sets `GIT_AUTHOR_NAME`, `GIT_AUTHOR_EMAIL`, `GIT_COMMITTER_NAME`, and `GIT_COMMITTER_EMAIL` inside the container. When omitted, defaults are `Along Runner (<name>)` and `along-<name>@localhost`.
- `build_context` (`string`, optional absolute path): Must point to a directory containing `docker/Dockerfile`. Adds `build: {context: <abs path>, dockerfile: "docker/Dockerfile"}` right after `image` and switches the default `actdim/along-autonomous:latest` image tag to `along-autonomous:local` (custom `image` values remain unchanged).

When docker or compose fails, `along env up` exits with non-zero exit code 1.

### Fresh Ubuntu VPS
To bring up an isolated autonomous environment on a fresh Ubuntu VPS without a published container registry image:

1. **Prerequisites**: Docker Engine with the compose plugin, `git`, `python3` >= 3.11, and Along installed from a local checkout:
   ```bash
   git clone https://github.com/actdim/along.git /opt/along-src
   cd /opt/along-src
   bash install.sh
   ```
2. **Environment folder pair**: Prepare `/srv/along/envs/<name>/config.yaml` (inference endpoint, Telegram bot token reference `"${TELEGRAM_BOT_TOKEN}"`, numeric `operators`, and optional `git_author` / `egress_allowlist` / `extra_hosts`) and `/srv/along/envs/<name>/.env` (mode `0600`, values for referenced `${VAR}` entries such as `GITHUB_TOKEN` and `TELEGRAM_BOT_TOKEN`).
3. **One command**:
   ```bash
   along env up <name> --repo <url> --build-context /opt/along-src
   ```
   Compose builds `along-autonomous:local` from `/opt/along-src/docker/Dockerfile` and starts the container running `along daemon start --foreground` in `/workspace`.

### along env down
Stop running container while keeping persistent volumes intact:
```bash
along env down myproj
```
When docker stop or compose down fails, `along env down` exits with non-zero exit code 1.

### along env status
Display environment details or list all configured environments:
```bash
# Show summary of a specific environment
along env status myproj

# Show machine-readable JSON status
along env status myproj --json

# List all configured environments on host
along env status
```

### along env logs
View or stream live logs from the runner container:
```bash
# Follow logs
along env logs myproj -f

# View last 50 lines
along env logs myproj --tail 50
```

### along env shell
Launch an interactive bash session inside the isolated container as non-root user `along`:
```bash
along env shell myproj
```

### along env update
Refresh the container image and restart the runner container (without passing `--build` to `up`). When `environment.build_context` is set, `along env update` runs `docker compose build` instead of `docker compose pull`, then runs `docker compose up -d`:
```bash
along env update myproj
```
When docker build/pull or compose up fails, `along env update` reports the error and exits with non-zero exit code 1.

### Runner daemon (`along daemon` and `along serve`)

`along daemon start` (background headless) or `--foreground` (systemd), as well as the unified authenticated dashboard service `along serve` / `along daemon --web`, poll the Telegram Bot API and dispatch worker subprocesses through the orchestrator (`CrossRuntimeOrchestrator`). For full host configuration, fail-closed auth, and remote Windows/Linux VPS deployment guides, see [VPS Service Mode, Operator Auth & Remote Dashboard Access](./topic--vps-service-and-access.md).

To give the daemon a task from the terminal, a launch file, the REST API or Telegram, see [Give the Daemon a Task](./topic--daemon-tasks.md).

Runtime files live in git-ignored `.along/.daemon/`:

- `daemon.pid`: PID on line 1 and the process start-time token on line 2, created exclusively. `status` and `stop` act only on the process that wrote it; live PIDs whose identity token mismatches (`PID` reuse or legacy file) report `stale-pid` and are never signalled.
- `daemon.json`: Supervisor summary status (`concurrency`, active run list/count) and `telegram_offset` saved before each update runs so restarts never replay accepted commands.
- `runs/<run_id>.json`, `runs/<run_id>.events.jsonl`, `runs/<run_id>.checkpoint.json`: Disk-backed isolated subprocess worker state and resumable NDJSON stage telemetry.
- `daemon.log`: Rotated to `daemon.log.1` above 5 MB.

#### Two-Layer Configuration & Operator Authorization

Security settings and secrets are loaded exclusively from host-external config (`~/.along/config.yaml` `service:` / `repos:`, `~/.along/.env`, `--config`) while non-secret operational defaults (`runtime`, `model`, `concurrency`, `worktree`, `poll_interval`, etc.) come from `.along/config.yaml` via `envcfg`:
- Security keys (`operators`, `cookie_secret`, `bot_token`, `allowed_chats`, `public_url`, `host`, `port`) placed in repo-tracked `.along/config.*` are ignored with a warning.
- Telegram ingress (`/task`, `/pipeline`, `/stop`, `/resume`, `/start login_<nonce>`, `/login <nonce>`) strictly authorizes immutable numeric `user_id` entries configured under `operators`; a group `chat_id` alone never grants operator privileges.

#### Execution, Concurrency & Telegram Live Cards

Each run executes in an isolated process group spawned via `proc.spawn_group_kwargs()` and killed via `proc.kill_process_tree()`. When `concurrency > 1`, `--worktree` isolation is forced automatically with exclusive per-issue locks (rejecting duplicate active issue runs) and unique ephemeral worktrees (`run-<run_id>`) for ad-hoc pipelines. On clean completion, clean worktrees are removed while branches are kept; dirty or paused (`needs-input`) worktrees remain intact for inspection or `/resume` / Dashboard continuation.

Telegram notifications post and update secret-redacted (`alongkit.telemetry.redactor.Redactor`) Live Status Cards in-place via `editMessageText`, deduplicated by message hash, throttled to `>= 1.5s`, and honoring `HTTP 429 retry_after`. Polling transient errors back off exponentially with jitter up to 300 s; persistent HTTP `409 Conflict` outlasting `conflict_window` or HTTP `401/404` exits with code 78 (`RestartPreventExitStatus=78`).

Architect self-approval: Multi-agent orchestration requires human operator plan approval by default. When running headless in an autonomous environment without human operators, setting `ALONG_ARCHITECT_SELF_APPROVAL=1` enables the architect phase to self-approve the living plan and transition directly to the implementer phase. If unset or `0`, the orchestrator marks `plan_status: needs-approval`, updates session state to `needs-input`, and halts for external review.

---

## 7. Accepted Operational Risks

1. Model API Key Exposure: Agents executing inside the container have access to model keys injected via `.env` (`env_file`). Operators should use per-VPS keys with strict budget limits.
2. Fine-Grained Git Permissions: Git credentials are handled via the ephemeral credential helper (`/usr/local/bin/git-credential-along`), ensuring tokens are supplied in-memory and never written to `/workspace/.git/config`.
3. DNS Tunnelling Through Docker Resolver: While outbound port 53 is restricted to the Docker embedded resolver (127.0.0.11), queries forwarded upstream could theoretically be abused for low-bandwidth DNS data exfiltration. Operators requiring air-gapped isolation should use explicit private upstream resolvers.
4. Telegram Bot Token: In the MVP, supervisor notifications share the environment credentials. Future milestones separate orchestrator and worker containers.
