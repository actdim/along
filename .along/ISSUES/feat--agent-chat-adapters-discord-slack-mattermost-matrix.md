---
protocol: along
protocol_version: "4.0.1"
slug: agent-chat-adapters-discord-slack-mattermost-matrix
type: feat
status: open
priority: medium
created: 2026-09-23
updated: 2026-12-07
agent: antigravity
tags: [chat-adapters, discord, slack, mattermost, matrix, omnichannel, on-prem, semi-autonomous]
milestone: v5.3.0-omnichannel-chat-expansion
blocked_by: [feat--agent-execution-gate-telegram, feat--unified-daemon-dashboard-service]
related: []
parent: feat--multi-runtime-and-omnichannel-expansion
plan_status: needs-approval
---

# Omnichannel Chat Adapters: Discord, Slack, Mattermost & Matrix

## Goal
Implement omnichannel messaging adapters behind the unified `OperationalChatGateway` interface, bringing bidirectional semi-autonomous task dispatch, project-channel routing, Live Status Cards, and interactive approval callbacks to Discord, Slack, Mattermost, and Matrix/Element.

## Problem Statement
While Telegram is ideal for individual developers and cloud workflows, enterprise teams require integration with corporate tools (Slack), developer communities require Discord, and security-conscious organizations require strictly self-hosted messengers (Mattermost, Matrix) that operate inside air-gapped corporate firewalls without public internet egress. Furthermore, all adapters must share the same architectural contract established for Telegram: acting as a semi-autonomous operational gateway rather than a conversational ping-pong chatbot.

## Technical Specifications

### 1. Abstract Gateway Interface (`OperationalChatGateway`)
Define a unified bidirectional interface:
- **Outbound / Observation**:
  - `create_run_card(run_id, title, metadata) -> card_id`
  - `update_progress(card_id, step_name, status, details)`
  - `prompt_approval(card_id, action_description, options) -> Promise<decision>`
  - `finalize_run(card_id, final_status, summary)`
- **Inbound / Dispatch & Context**:
  - `resolve_project_context(channel_id, thread_id) -> repo_path`
  - `dispatch_task(channel_id, user_id, command_args) -> run_id`
  - `render_issue_picker(channel_id, query) -> card_id`

### 2. Platform-Specific Adapters
- **Discord (Priority 2, Deferred Behind Telegram MVP)**:
  - **Shared Operator Allowlist & Auth (`OperatorAuthProvider`)**: Uses immutable Discord Snowflake `user_id` (`discord_id`) configured in the same host-external `operators` allowlist defined by `feat--unified-daemon-dashboard-service` (all operators are admins; `guild_id`/`channel_id` only scope workspace routing and MUST NOT grant access without `user_id` match). Supports **Discord Bot-challenge** login (`/login <code>` / DM nonce verification for localhost/NAT without domain) and optional HTTPS **Discord OAuth2** (`redirect_uri` callback when a public `public_url` is configured).
  - **Transport & Packaging (`ADR-2026-10-29`)**: Unlike Telegram's stdlib HTTP `getUpdates`, Discord requires either a persistent **WebSocket Gateway** (`wss://gateway.discord.gg/` with heartbeats, intents, and resume/reconnect) OR public HTTPS **Interactions Webhook** with Ed25519 signature verification (`PyNaCl`). External WebSocket/Ed25519 dependencies MUST remain inside optional `[dash]`/`[chat]` extras, keeping Along Core (`ruamel.yaml` only) zero-dep.
  - **UX & Commands**: Rich Embeds with color status indicators updated in-place as runs progress, Interactive Message Components (Buttons and Select Menus for approvals/stop/resume), dedicated run threads per execution to maintain channel hygiene, and Slash commands (`/along run`, `/along task`, `/along issues`, `/login`).
- **Slack (Enterprise Cloud)**:
  - Block Kit cards with sections, progress fields, and action buttons.
  - In-place message updates via `chat.update`.
  - Channel / Canvas integration for active issue lists.
- **Mattermost (Self-Hosted On-Premise)**:
  - REST API post updates (`PUT /posts/{post_id}`) with interactive action buttons.
  - 100% internal network operation without outbound cloud connections.
- **Matrix / Element (Decentralized Open Protocol)**:
  - Message replacement (`m.replace`) for in-place card updates.
  - Matrix Widgets support: embedding live Along trace dashboards directly into the chat client.

## Acceptance Criteria
- [ ] `OperationalChatGateway` and `OperatorAuthProvider` integrations verified for Discord against the unified host service (`feat--unified-daemon-dashboard-service`).
- [ ] Discord adapter verified with Embeds, Buttons, run threads, slash commands, immutable `user_id` allowlist, Bot-challenge login, and optional OAuth2 (dependencies isolated from Core per `ADR-2026-10-29`).
- [ ] Slack adapter verified with Block Kit, interactive callbacks, and channel-to-repo routing.
- [ ] Mattermost adapter verified in an isolated on-premise Docker environment.
- [ ] Matrix adapter verified with message edits and room widget embedding.
