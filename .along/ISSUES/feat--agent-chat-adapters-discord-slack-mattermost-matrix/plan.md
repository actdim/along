# Execution Plan: Omnichannel Chat Adapters (Discord First, Slack, Mattermost, Matrix)

Execution Mode: Role-Based

Order in Roadmap: #8 (Deferred after `#6: feat--unified-daemon-dashboard-service` and `#7: feat--agent-execution-gate-telegram`)

## Goal

Implement the pluggable `OperationalChatGateway` and `OperatorAuthProvider` integrations beyond Telegram, prioritizing **Discord** (Embed Live Cards, Interactive Buttons, Slash Commands, Dedicated Run Threads, WebSocket/Interactions transport outside Core, and Bot-challenge / optional OAuth2 login over the shared `operators` allowlist) followed by modular Slack, Mattermost, and Matrix adapters in later stages.

## Architecture Design

1. **Packaging & Transport Separation (`ADR-2026-10-29`)**:
   - Along Core (`ruamel.yaml` only) MUST stay free of third-party WebSocket or crypto packages.
   - Gateway runtime dependencies (Discord WebSocket Gateway client e.g. `websockets`/`aiohttp`, or Ed25519 signature verification via `PyNaCl` for HTTPS Interactions webhooks) live strictly in optional extras (`[dash]` / `[chat]`), checked gracefully at runtime.

2. **Phase 1: Discord Adapter (`scripts/alongkit/chat/discord.py`, `dashboard/api/auth_api.py`)**:
   - **Shared `operators` Allowlist**: Authenticate strictly by immutable Discord Snowflake `user_id` (`discord_id` in host `~/.along/service.yaml`), using `guild_id` / `channel_id` only for room-to-repo routing (`room_bindings`), never bypassing `user_id` checks.
   - **Auth Provider (`OperatorAuthProvider`)**: Implement Discord **Bot-challenge** (`/login <code>` / DM nonce for localhost/SSH-tunnel VPS usage without a domain) and optional HTTPS **Discord OAuth2** callback (`redirect_uri` + `CLIENT_ID`/`CLIENT_SECRET` via `.env`) when `public_url` is HTTPS.
   - **Gateway Implementation (`OperationalChatGateway`)**:
     - Receive commands/interactions via outbound Discord **WebSocket Gateway** (`wss://gateway.discord.gg/` with heartbeats, intents, resume/reconnect) OR optional HTTPS Interactions endpoint with Ed25519 validation.
     - Render and edit color-coded **Discord Embed** Live Status Cards (`create_run_card`, `update_progress`, `finalize_run`) with secret redaction and rate-limit awareness.
     - Support dedicated per-run Discord **Threads** (`runs` noise isolation), **Interactive Components** (Approve / Reject / Stop / Resume buttons matching `#6`/`#7` semantics), and **Slash commands** (`/along run`, `/along task`, `/along issues`, `/along login`).

3. **Phase 2: Enterprise & Self-Hosted Adapters (`slack.py`, `mattermost.py`, `matrix.py`)**:
   - **Slack**: Socket Mode / Block Kit cards (`chat.update`), button callbacks, channel-to-repo mapping.
   - **Mattermost**: Self-hosted REST + WebSocket (`PUT /posts/{post_id}`), interactive action buttons on internal networks.
   - **Matrix / Element**: Sync loop + `m.replace` card updates and Widget links to local Dashboard views.

## Steps

### Step 1: Gateway Package & Discord Core Adapter (`REQ`: Discord Embeds, Threads, Commands, Allowlist)
1. Extract shared `OperationalChatGateway` base contracts (`scripts/alongkit/chat/base.py`) so Telegram (`#6`/`#7`) and future platforms share unified run card, approval, and dispatch models.
2. Implement `DiscordGateway` supporting WebSocket Gateway reconnects, optional Ed25519 Interactions validation, Embed Live Status Cards, run thread creation/updates, interactive `[Approve]`/`[Reject]`/`[Stop]` buttons, and `/along` slash command registration.
3. Enforce strict Snowflake `discord_id` allowlist verification + `guild_id`/`channel_id` room routing + secret redaction.

### Step 2: Discord Authentication Provider (`Bot-challenge` + Optional OAuth2)
1. Wire Discord into `OperatorAuthProvider` (`auth_api.py`): DM/command nonce challenge for zero-domain SSH/localhost access plus optional HTTPS Discord OAuth2 flow cleanly gated behind configured credentials + `public_url`.
2. Add Discord login option to `packages/dashboard-ui/` login view when Discord provider is enabled.

### Step 3: Verification & Docs for Discord, Followed by Phase 2 Adapters
1. Add hermetic mocked unit tests (`tests/test_discord_gateway.py`, `tests/test_discord_auth.py`) covering Snowflake `user_id` fail-closed auth, Ed25519 verification, Embed live-card edits, rate-limit backoff, thread isolation, Bot-challenge nonce binding, and graceful `[Core]` import error handling when `[chat]` deps are absent.
2. Document Discord bot/OAuth2/Gateway configuration and optional `[chat]` dependencies in `docs/topic--vps-service-and-access.md` and `docs/topic--dependencies.md`.
3. Deliver Slack, Mattermost, and Matrix adapters incrementally in Phase 2 against the verified `OperationalChatGateway` contract suite.

## Verification Plan
- `python .along/scripts/test.py tests/test_discord_gateway.py tests/test_discord_auth.py -q`
- Verify Core remains importable without `[chat]` optional deps (`tests/test_core_extras_isolation.py` / `tests/test_daemon.py`)
- `python .along/scripts/test.py -q`
