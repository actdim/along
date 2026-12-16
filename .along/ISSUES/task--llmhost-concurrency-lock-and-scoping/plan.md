# Plan: Add mutex lock and port-scoped stop to LLMHost scripts

Execution Mode: Direct

## Scope & Architecture

Fix cold-start concurrency races and overly broad process termination in the host launcher folder `D:\Tools\LLMHost` (outside the `along` repository; configured via host `containment.read_roots` / `write_roots` in `~/.along/config.yaml`). `along` itself stays completely decoupled from `LLMHost` internals (`feat--host-local-inference-endpoint`).

Observed facts (`D:\Tools\LLMHost`):
- `ensure.ps1` checks `Test-LlamaServer` and `Get-RunningProfile` without locking, then calls `start-server.ps1`.
- `start-server.ps1` (`stop-server.ps1` caller #1) and `Assert-LlamaServer` in `config.ps1` (used by `claude-local.ps1`, `claude-acp.ps1`, `codex-local.ps1`, `opencode-local.ps1`, `opencode-acp.ps1`, `opencode-gui.ps1`, `bench.ps1`) also call `start-server.ps1` without locking.
- During cold start (`llama-server.exe` loading model weights, `/health` not yet returning `200`), a second concurrent `ensure.ps1`, `start-server.ps1`, or `Assert-LlamaServer` call sees `Test-LlamaServer == $false` and kills the loading `llama-server.exe`.
- Both `start-server.ps1` and `stop-server.ps1` currently run `Get-Process -Name 'llama-server'` without checking `$ServerPort` or `$PidFile`, killing unrelated `llama-server.exe` instances listening on other ports.

Target files (`D:\Tools\LLMHost\` only; zero product source edits inside `D:\Src\my\actdim\public\along`):
- `D:\Tools\LLMHost\config.ps1`
- `D:\Tools\LLMHost\ensure.ps1`
- `D:\Tools\LLMHost\start-server.ps1`
- `D:\Tools\LLMHost\stop-server.ps1`

## Steps

### Step 1: Add lock and scoped process lookup helpers to `config.ps1` (REQ-1, REQ-3)
- Add `Get-LlamaServerLockName`: compute a deterministic `Local\LLMHost-<16-hex>` mutex name from normalized `$LlamaRoot` and `$BaseUrl` (`SHA256`), avoiding `Global\` privilege issues across desktop/agent shells.
- Add `Invoke-WithLlamaServerLock`:
  - Signature: `[scriptblock]$ScriptBlock`, `[int]$TimeoutSeconds = 330` (exceeding `start-server.ps1`'s 300s cold-start deadline).
  - Opens/creates named `[System.Threading.Mutex]::new($false, $lockName)` and calls `WaitOne($TimeoutSeconds * 1000)` catching `[System.Threading.AbandonedMutexException]` (marks `$acquired = $true` because ownership is still granted after a killed prior holder).
  - Throws a clear timeout error if `$acquired` is `$false`.
  - Runs `& $ScriptBlock` and releases in `finally { if ($acquired) { $mutex.ReleaseMutex() }; $mutex.Dispose() }`.
  - Captures/casts return values of .NET sync methods (`[void]` / `$null = ...`) so nothing non-intended leaks onto `stdout` (preserving `ensure.ps1`'s single-line JSON stdout contract).
  - Supports same-thread re-entrancy cleanly when `ensure.ps1` or `Assert-LlamaServer` calls `start-server.ps1` inside the same PowerShell host thread.
- Add `Get-ManagedLlamaServerProcesses`:
  - Reads valid integer PID from `$PidFile` if present.
  - Queries listening TCP PIDs on `$ServerPort` via `Get-NetTCPConnection -LocalPort $ServerPort -State Listen -ErrorAction SilentlyContinue`.
  - Queries `Get-CimInstance Win32_Process -Filter "Name = 'llama-server.exe'"` and includes a process only when:
    1. Its `ProcessId` owns the listener on `$ServerPort`, OR
    2. Its `CommandLine` specifies `--port`/`-p` equal to `$ServerPort`, OR
    3. Its `CommandLine` specifies no explicit `--port`/`-p` AND (`ProcessId` matches `$PidFile` OR (`$ServerPort -eq 8080` and `ExecutablePath` resides under `$LlamaRoot`)).
  - Processes carrying a different explicit `--port`/`-p` are never included (even on stale `$PidFile` reuse).
- Wrap `Assert-LlamaServer` in `config.ps1` with `Invoke-WithLlamaServerLock` so interactive/ACP launchers double-check `Test-LlamaServer` after any in-flight start completes instead of killing a loading server.

### Step 2: Port-scope `stop-server.ps1` and fix `start-server.ps1` & `ensure.ps1` locking (REQ-2, REQ-3)
- Update `stop-server.ps1`:
  - Replace global `Get-Process -Name 'llama-server'` with `@(Get-ManagedLlamaServerProcesses)`.
  - Terminate matched PIDs (`Stop-Process -Id ... -Force` with `Win32_Process.Terminate()` fallback), wait up to 15s for the PIDs to exit and up to 5s for `Test-LlamaServer` / port listener on `$ServerPort` to clear (erroring clearly if still alive/bound), and clean `$PidFile`.
  - Intentionally keep `stop-server.ps1` outside the 330s start mutex so an operator running `stop-server.cmd` manually can abort a slow or mis-started model load immediately (triggering `$proc.HasExited` in `start-server.ps1`).
- Update `start-server.ps1`:
  - Acquire `Invoke-WithLlamaServerLock` around profile resolution check (`Test-LlamaServer` + `Get-RunningProfile`), managed process check (`@(Get-ManagedLlamaServerProcesses).Count -gt 0`), `stop-server.ps1` invocation, port check, `$PidFile` write, spawn, and readiness wait.
  - Keep `-Foreground` execution outside the mutex: once check + stop + validation complete inside the lock block, release the mutex before blocking in `& $ServerExe @serverArgs`, otherwise background `ensure.ps1` / `stop` / checks would stall for the lifetime of a foreground server.
- Update `ensure.ps1`:
  - Wrap the health/profile check, `start-server.ps1` call, readiness verification, and `Use-LlamaProfile` selection in `Invoke-WithLlamaServerLock` (preserving `*>&1` stderr redirection so `stdout` emits only the single compact JSON line).
  - Rely on inner double-checked health/profile inspection so two concurrent cold-start callers wait sequentially and the second reuses the newly started server instead of restarting it.

### Step 3: Empirical PowerShell Verification and Wrap (REQ-4)
- Test syntax parsing of all edited `.ps1` files with `[System.Management.Automation.Language.Parser]::ParseFile`.
- Verify live against `D:\Tools\LLMHost`:
  1. Single-profile idempotency (`ensure.ps1 qwen35-9b` invoked repeatedly while healthy preserves the server PID and returns identical JSON with exit `0`).
  2. Concurrent cold-start race test: stop the server, launch two `ensure.ps1 qwen35-9b` jobs simultaneously (plus a third `Assert-LlamaServer` check), assert both exit `0`, only one `llama-server.exe` PID is spawned for port `8080`, and neither interrupts the first startup.
  3. Port-isolation test: spawn a second dummy/independent `llama-server.exe` on another port (e.g. `18089`), run `stop-server.ps1`, assert only port `8080`'s process stops while the port `18089` `llama-server.exe` stays alive (then clean up the test process).
  4. Abandoned mutex recovery test: acquire `Get-LlamaServerLockName` in a child process and kill it abruptly, then verify `ensure.ps1` acquires the abandoned mutex without error and succeeds.
- Verify `along` repository integration still works cleanly (`python scripts/along_exec.py inference ensure --json`), run `along sanitize`, run `python .along/scripts/test.py -q`, and run `along wrap llmhost-concurrency-lock-and-scoping --no-decisions`.

## Verification Plan
- PowerShell AST parse check on `D:\Tools\LLMHost\{config,ensure,start-server,stop-server}.ps1`.
- Live empirical concurrency + port-scoping verification scripts run in PowerShell against `D:\Tools\LLMHost`.
- Repository sanity & test gate: `along sanitize` and `python .along/scripts/test.py -q` before wrap.

## Risks
- Stopping only port-matched processes leaves a manually started headless `llama-server.exe` on another port alive during VRAM-heavy switches on `start-server.ps1`; this is the intended behavior of REQ-3 (isolated per port).
- PowerShell `*>&1` redirection inside `ensure.ps1` merges streams from child scripts; keeping all mutex/cleanup code inside `[void]`/`$null =` assignments prevents boolean return values (`ReleaseMutex`/`WaitOne`) from leaking before the final JSON line.
