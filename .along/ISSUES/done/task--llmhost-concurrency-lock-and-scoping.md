---
protocol: along
protocol_version: "4.9.1"
slug: llmhost-concurrency-lock-and-scoping
type: task
status: done
completed: 2026-12-17
priority: medium
created: 2026-12-16
updated: 2026-12-17
agent: antigravity
tags: [inference, local-llm, powershell, concurrency]
blocked_by: []
related: [feat--host-local-inference-endpoint]
verify: {tests: required, scope: '', reason: '', tracked_by: '', checks: []}
read_roots: [D:/Tools/LLMHost]
write_scope: [D:/Tools/LLMHost]
plan_status: approved
---

# Add mutex lock and port-scoped stop to LLMHost scripts

## Problem
Concurrent invocations of `D:\Tools\LLMHost\ensure.ps1`, `start-server.ps1`, or `Assert-LlamaServer` (for example from parallel agent terminals or `along` workers) race during cold start: while `llama-server.exe` is still loading weights and `/health` is not returning `200`, a second caller assumes the server is not healthy and kills every `llama-server` process system-wide. In addition, `stop-server.ps1` and `start-server.ps1` stop all processes named `llama-server` without checking the configured port (`$ServerPort`) or PID file (`$PidFile`), which kills independent `llama-server.exe` instances on other ports.

Note: `D:\Tools\LLMHost` is a host directory outside the `along` repository (see `feat--host-local-inference-endpoint`). Along remains decoupled from `LLMHost` internals; all concurrency and process-scoping logic lives inside the host scripts.

## Requirements
- REQ-1: `D:\Tools\LLMHost\config.ps1` MUST provide a shared `System.Threading.Mutex` synchronization helper (`Invoke-WithLlamaServerLock`, scoped per server root/port via `Local\LLMHost-...`) that supports same-thread re-entrancy, handles `[System.Threading.AbandonedMutexException]`, enforces a bounded wait timeout exceeding cold start, and releases ownership in `finally`.
- REQ-2: `D:\Tools\LLMHost\ensure.ps1`, `D:\Tools\LLMHost\start-server.ps1`, and `Assert-LlamaServer` in `D:\Tools\LLMHost\config.ps1` MUST guard their health/profile checks and startup transitions with `Invoke-WithLlamaServerLock` using double-checked locking so concurrent cold-start callers wait and reuse the loaded server instead of killing it, while `-Foreground` releases the lock before running `llama-server.exe` inline.
- REQ-3: `D:\Tools\LLMHost\config.ps1` MUST provide a scoped target lookup (`Get-ManagedLlamaServerProcesses`) used by `start-server.ps1` and `stop-server.ps1` so only `llama-server.exe` processes matching `$ServerPort` (via command-line `--port`/`-p` or listening TCP socket) or a verified `llama-server.exe` PID in `$PidFile` are stopped, leaving `llama-server.exe` processes on other ports untouched and waiting cleanly for process exit.
- REQ-4: Concurrent `ensure.ps1` cold-start calls, same-profile re-invocations, and `stop-server.ps1` port isolation MUST be verified empirically in PowerShell on `D:\Tools\LLMHost`, alongside repository verification (`python .along/scripts/test.py -q`).

## Acceptance Criteria
- [x] `Invoke-WithLlamaServerLock` implemented in `D:\Tools\LLMHost\config.ps1` with `Global\` mutex naming (per port, so it works across RDP sessions; `Local\` was rejected in the approved plan), bounded timeout, and `AbandonedMutexException` recovery. Verified: abandoned-mutex test passed.
- [x] `ensure.ps1`, `start-server.ps1`, and `Assert-LlamaServer` perform double-checked health/profile inspection under the shared lock, preserving `-Foreground` non-blocking semantics. Verified: parser check and concurrent cold start.
- [x] `Get-ManagedLlamaServerProcesses` in `D:\Tools\LLMHost\config.ps1` scopes `start-server.ps1` and `stop-server.ps1` to `$ServerPort` and verified `$PidFile` matches while waiting for exit; an unrelated `llama-server.exe` on another port is not terminated. Verified: port 18089 test process survived `stop-server.ps1`.
- [x] Concurrent cold-start PowerShell test proves a second `ensure.ps1` waits and reuses the first server without restarting or interrupting it. Verified locally in one session; the RDP cross-session case was not tested and was accepted as not principled by the user.
- [x] Repository hygiene checks (`along sanitize`) pass; `python .along/scripts/test.py -q` has one pre-existing failure (`test_live_repo_budget_compliance`, ISSUES.md over budget, tracked by `debt--issues-md-budget-overflow`). Wrap bypass approved by the user.
