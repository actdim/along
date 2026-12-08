---
protocol: along
protocol_version: "3.7.0"
slug: pi-harness-support
type: feat
status: done
completed: 2026-12-08
priority: medium
created: 2026-09-18
updated: 2026-12-08
agent: antigravity
tags: [pi, providers, installer, runtime, hooks, orchestrator, documentation]
milestone: v5.2.0-external-harness-expansion
blocked_by: [feat--universal-pipeline-orchestrator]
related: [feat--orchestrator-webdev-pipeline]
plan_status: approved
---

# Pi Coding Agent Runtime & Skill Integration

## Problem
The Pi coding agent (`@earendil-works/pi-coding-agent`, created by Mario Zechner and maintained by Earendil Works) has established itself as an open-source, hackable agent harness. While Pi natively searches for `AGENTS.md` and supports the Agent Skills specification (`SKILL.md`), Along does not yet recognize Pi as a supported provider:
1. Installer and manifest gaps:
   - `scripts/alongkit/install.py` does not include `pi` in `PROVIDERS` or `FOLDER_PROVIDERS`.
   - `install.ps1` and `install.sh` do not install skills into Pi's global agent directory (`~/.pi/agent/skills/`, overridable via `PI_CODING_AGENT_DIR` or `-PiHome` / `--pi-home`).
   - `scripts/install_manifest.py` and `scripts/along_update.py` do not track or sync Pi skill files, preventing transactional verification, global updates, and clean uninstallation.
2. Hook and mechanical gate integration:
   - Pi uses in-process TypeScript extensions (`~/.pi/agent/extensions/` and `.pi/extensions/`) hooking `tool_call`, `tool_result`, and `agent_end` rather than the shell-based `hooks.json` format used by Claude Code and Codex.
   - Along's mechanical gates (`TypographyGate`, `ProjectionProtectionGate`, `CliSafetyGate`) need a verified execution path in Pi via a lightweight TypeScript extension bridge calling `along_hook.py --runtime pi` plus a dedicated `PiAdapter` normalizing Pi's `read`/`write`/`edit`/`bash` tools.
3. Documentation gaps:
   - Pi is not documented in `docs/topic--runtime-hooks-and-gates.md`, `docs/topic--setup-and-workflow.md`, or `README.md`.

## Requirements
1. Provider and Installer Registration:
   - Define `Homes.pi` pointing to `PI_CODING_AGENT_DIR` or `~/.pi/agent` (so `os.path.join(homes.pi, "skills")` resolves to `~/.pi/agent/skills/`, matching upstream Pi skill discovery) in `scripts/alongkit/install.py`, and add an unverified/informational `mcp_target("pi", homes)` branch so `install.ps1 -RegisterMcp` never raises `ValueError("unknown provider: pi")`.
   - Register `pi` in `alongkit.install.PROVIDERS` and `alongkit.install.FOLDER_PROVIDERS`.
   - Update `install.ps1`, `install.sh`, `scripts/install_manifest.py`, and `scripts/along_update.py` to support `-Target pi` / `--target pi` / `--pi-home` (and include `pi` in `all`).
   - Ensure `scripts/install_manifest.py` records installed Pi skill files in `install-manifest.json`.
   - Add installer parity tests in `tests/test_installers.py`.
2. Runtime Gate, Headless Runner & Orchestrator Integration:
   - Verify native `AGENTS.md` and `SKILL.md` progressive discovery in Pi project sessions.
   - Implement `PiRunner` in `scripts/alongkit/runner/pi.py` supporting headless JSON streaming (`pi -p --mode json --no-session`), `allow_adhoc`, `RunResult.text`, and native `--thinking <effort>` mapping, and register `pi` in `alongkit.runner.RUNNER_MAP`, `alongkit.orchestration_profiles.VALID_RUNTIMES`, and `alongkit.orchestrator.ORCHESTRATOR_RUNTIMES` so orchestration profiles and `stages:` pipelines can select Pi with any configured model/provider.
   - Implement `PiAdapter` in `scripts/alongkit/hooks/adapters/pi.py` (mapping `read`/`write`/`edit`/`bash` to Along canonical tools), `install_pi_hooks()` in `scripts/alongkit/hooks/config.py`, `--runtime pi` in `scripts/along_hook.py`, and a lightweight TypeScript extension bridge (`.pi/extensions/along-gates.ts` / `~/.pi/agent/extensions/along-gates.ts`) calling `along_hook.py` for mechanical `PreToolUse`, `PostToolUse`, and `Stop` gate enforcement.
3. Documentation & Knowledge Base:
   - Document Pi setup, skill discovery, and gate enforcement in `docs/topic--runtime-hooks-and-gates.md` and `docs/topic--setup-and-workflow.md`.
   - Add concise overview mention in `README.md` (keeping technical contracts in `docs/topic--*.md` per `[gate: doc-routing-compliance]`) and recompile `docs/INDEX.md` via `along kb-sync` (never hand-editing `docs/INDEX.md` per `[gate: projection-protection]`).

## Acceptance Criteria
- [x] `pi` is registered in `alongkit.install.PROVIDERS` and `FOLDER_PROVIDERS`.
- [x] `install.ps1 -Target pi` and `install.sh --target pi` successfully deploy `along-*` skills to Pi's skill path.
- [x] `install-manifest.json` tracks Pi artifacts and supports clean `--uninstall`.
- [x] Tests in `tests/test_installers.py` pass with zero parity drift.
- [x] Pi workflow and gate enforcement paths are documented in `docs/`.
- [x] `python scripts/along_kb_sync.py --check` passes without broken links.
