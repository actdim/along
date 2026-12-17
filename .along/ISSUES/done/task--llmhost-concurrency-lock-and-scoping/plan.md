# Plan: Add mutex lock and port-scoped stop to LLMHost scripts

Execution Mode: Direct

## Scope & Architecture

Fix cold-start concurrency races and overly broad process termination in the host launcher folder `D:\Tools\LLMHost` (outside the `along` repository; configured via host `containment.read_roots` / `write_roots` in `~/.along/config.yaml`). `along` itself stays completely decoupled from `LLMHost` internals (`feat--host-local-inference-endpoint`, done).

Observed facts (`D:\Tools\LLMHost`, verified against the files):
- `ensure.ps1` checks `Test-LlamaServer` and `Get-RunningProfile` without locking, then calls `start-server.ps1` (lines 18-25).
- `start-server.ps1` checks health/profile (lines 15-18), then runs `Get-Process -Name 'llama-server'` and stops everything (lines 21-25). It has two early `return` statements (lines 17 and 42, the latter in the `-Foreground` branch).
- `Assert-LlamaServer` in `config.ps1` (lines 41-52) calls `start-server.ps1` without locking. Callers: `claude-local.ps1`, `claude-acp.ps1`, `codex-local.ps1`, `opencode-local.ps1`, `opencode-acp.ps1`, `opencode-gui.ps1`, `bench.ps1`.
- `stop-server.ps1` runs `Get-Process -Name 'llama-server'` without checking `$ServerPort` or `$PidFile` (line 5).
- `update-llamacpp.ps1` (lines 142-149) also runs `Get-Process -Name 'llama-server'` and stops every instance before replacing `bin\llama-server.exe`. It is not in the original target list and has the same defect.
- During cold start (weights loading, `/health` not yet `200`), a second caller sees `Test-LlamaServer == $false` and kills the loading `llama-server.exe`.

Shared resource: the TCP port `$ServerPort` (default 8080), not the install root. The lock and the process scope are both keyed by port.

Target files (`D:\Tools\LLMHost\` only; zero product source edits inside `D:\Src\my\actdim\public\along`):
- `D:\Tools\LLMHost\config.ps1`
- `D:\Tools\LLMHost\ensure.ps1`
- `D:\Tools\LLMHost\start-server.ps1`
- `D:\Tools\LLMHost\stop-server.ps1`
- `D:\Tools\LLMHost\update-llamacpp.ps1`

Protocol bookkeeping (`along wrap`, `along sanitize`, test gate) writes `.along/` state of the repository this session runs in. It is not product source and needs no `write_scope` change.

## Design Decisions

- **Lock name keyed by port, machine-wide:** `Global\LLMHost-port-<ServerPort>`. The callers run mostly in one logon session, but an RDP login is a separate session, and `Local\` would not serialize against it. `Global\` covers all sessions on the machine. Creating a `Global\` mutex without elevation is expected to work for a standard user; Step 4 verifies it, and the fallback is noted under Risks.
- **Timeout derived from constants:** `config.ps1` defines `$LlamaReadyTimeoutSec = 300` (readiness wait used by `start-server.ps1` and `ensure.ps1`) and `$LlamaStopTimeoutSec = 20`. Lock wait = ready + stop + 120 s margin = 440 s. A waiter that times out throws a clear error and `ensure.ps1` exits 1.
- **No `return` inside a scriptblock:** the lock helper runs a scriptblock that returns a status object. The script body branches on that object. Script-level `return` and `exit` stay outside the lock.
- **Foreground release:** `start-server.ps1 -Foreground` takes the lock only for check, stop, and validation. The lock is released before `& $ServerExe @serverArgs` runs.
- **Re-entrancy:** a Win32 mutex is re-entrant on the owning thread, so `Assert-LlamaServer` -> `start-server.ps1` (same process, `&` invocation) nests without deadlock. Every `WaitOne` is paired with exactly one `ReleaseMutex` in `finally`.
- **Scriptblock state:** the scriptblock reads caller variables but does not assign them. All values leave through the returned object.
- **Output contract:** `WaitOne` and `ReleaseMutex` results are discarded (`$null =`), so stdout stays a single JSON line from `ensure.ps1`.

## Steps

### Step 1: Helpers in `config.ps1` (REQ-1, REQ-3)
- Add constants `$LlamaReadyTimeoutSec`, `$LlamaStopTimeoutSec`, and derived `$LlamaLockTimeoutSec`.
- Add `Get-LlamaServerLockName`: returns `Global\LLMHost-port-$ServerPort`.
- Add `Invoke-WithLlamaServerLock -ScriptBlock <sb>`:
  - Creates or opens `[System.Threading.Mutex]::new($false, $name)`. If creation throws `UnauthorizedAccessException`, rethrow with a message naming the lock and the required privilege.
  - `$null = $mutex.WaitOne($LlamaLockTimeoutSec * 1000)`. Catches `[System.Threading.AbandonedMutexException]` and sets `$acquired = $true`, because ownership is granted after a killed holder.
  - If not acquired, throws `Timed out after ${LlamaLockTimeoutSec}s waiting for llama-server lock $name`.
  - Runs `& $ScriptBlock` and returns its output.
  - `finally { if ($acquired) { $mutex.ReleaseMutex() }; $mutex.Dispose() }`.
- Add `Get-ManagedLlamaServerProcesses`, returns objects with `ProcessId`, `ExecutablePath`, `CommandLine`:
  - Reads the PID from `$PidFile` if the file exists and holds an integer.
  - Listener PIDs on `$ServerPort` via `Get-NetTCPConnection -LocalPort $ServerPort -State Listen -ErrorAction SilentlyContinue`.
  - Candidates from `Get-CimInstance Win32_Process -Filter "Name = 'llama-server.exe'"`. A candidate is included only when:
    1. Its PID owns the listener on `$ServerPort`, OR
    2. Its command line has `--port N` or `--port=N` or `-p N` with `N == $ServerPort`, OR
    3. It has no explicit port option AND (its PID equals the `$PidFile` PID OR (`$ServerPort -eq 8080` AND `ExecutablePath` is under `$LlamaRoot`)).
  - Port regex: `(?:^|\s)(?:--port|-p)(?:=|\s+)(\d+)(?=\s|$)`.
  - A process with a different explicit port is never included, even when the PID file is stale.
- Wrap `Assert-LlamaServer` body in `Invoke-WithLlamaServerLock`. The inner `Test-LlamaServer` check runs again under the lock (double-checked).

### Step 2: Scoped stop and locked start (REQ-2, REQ-3)
- `stop-server.ps1`:
  - Replace the global lookup with `Get-ManagedLlamaServerProcesses`.
  - Stop the matched PIDs (`Stop-Process -Force`, fallback `Win32_Process.Terminate()`).
  - Wait up to `$LlamaStopTimeoutSec` for those PIDs to exit and for the port listener and `Test-LlamaServer` to clear. Error clearly if either is still present.
  - Remove `$PidFile` only when the PID it names has exited.
  - Stays outside the start lock, so an operator can abort a slow load with `stop-server.cmd`. Such an abort makes the waiting `start-server.ps1` see `HasExited` and throw, which is intended.
- `start-server.ps1`:
  - Lock section (scriptblock returns `[pscustomobject]@{ Action = 'reused' | 'ready-to-spawn'; Profile = ... }`): profile check, managed-process check, `stop-server.ps1` call if needed, port-free check, `Use-LlamaProfile` and file validation, `ProfileFile` write, `$serverArgs` build.
  - Outside the lock, the script branches on `Action`:
    - `reused`: print the "already running" message and finish with `if/else`, no `return`.
    - `ready-to-spawn` + `-Foreground`: `& $ServerExe @serverArgs` runs with the lock released.
    - `ready-to-spawn` (background): spawn with `Start-Process`, write `$PidFile`, then wait for readiness (up to `$LlamaReadyTimeoutSec`). The readiness wait stays inside the lock so concurrent callers queue until the server is ready. Only the `-Foreground` path releases before blocking.
- `ensure.ps1`:
  - Wrap check, `start-server.ps1` call (with `*>&1` redirection kept), readiness loop, and `Use-LlamaProfile` in one `Invoke-WithLlamaServerLock`. The lock scriptblock returns `$payload` and `$targetProfile`.
  - `exit 0` and `throw` stay outside the scriptblock. Errors propagate through `Invoke-WithLlamaServerLock` and reach the existing `catch`.
  - Two concurrent cold-start callers run sequentially. The second sees a healthy server and reuses it.

### Step 3: `update-llamacpp.ps1` (REQ-3)
- Replace the global `Get-Process` (lines 142-149) with `Get-ManagedLlamaServerProcesses` and stop via the scoped path.
- After the scoped stop, check that no `llama-server.exe` under `$BinDir` is still running. If one is, abort the binary replacement with a message naming the PID and port. This keeps unmanaged servers on other ports from being silently affected by an overwrite.

### Step 4: Verification (REQ-4)
- Parse all five edited `.ps1` files with `[System.Management.Automation.Language.Parser]::ParseFile`; zero errors.
- Lock creation: from a non-elevated shell, create `Global\LLMHost-port-8080` and confirm it works. Record the result.
- Live tests on `D:\Tools\LLMHost`:
  1. **Idempotency:** `ensure.ps1 qwen35-9b` run twice while healthy keeps the server PID and returns identical JSON with exit `0`.
  2. **Concurrent cold start:** stop the server, start two `ensure.ps1 qwen35-9b` jobs and one `Assert-LlamaServer` call at the same time. All exit `0`. Exactly one `llama-server.exe` with `--port 8080` exists afterward. The first start is not interrupted.
  3. **Cross-session serialization:** repeat test 2 with one caller in the local desktop session and one over RDP (a second session). The RDP caller waits and reuses the server. This is the test that justifies `Global\`.
  4. **Port isolation:** start a second `llama-server.exe` on port `18089` using the smallest model file in `models\` with `-ngl 0` (CPU). Run `stop-server.ps1`. Assert that port `8080` stops and the `18089` process is still alive. Then stop the `18089` process.
  5. **Abandoned mutex:** in a child PowerShell, acquire `Global\LLMHost-port-8080` via `WaitOne` and kill the child. Then run `ensure.ps1` and assert it succeeds without error.
  6. **`update-llamacpp` guard:** with an unmanaged server on port `18089`, the update step aborts before replacing a binary still in use. Test with a dry-run flag or by reading the code path; do not overwrite a real binary.
- Repository gates: `along sanitize`, `python .along/scripts/test.py -q`, and `python scripts/along_exec.py inference ensure --json` (must exit `0` and print one JSON line).
- Close with `along wrap llmhost-concurrency-lock-and-scoping --summary "<one-line summary>" --no-decisions`.

## Verification Plan
- PowerShell AST parse check on all five edited files.
- Lock creation check from a non-elevated shell.
- Live concurrency, cross-session, and port-scoping checks, Step 4 items 1-6.
- Repository gates: `along sanitize`, `python .along/scripts/test.py -q`, and the `along_exec.py inference ensure` check.

## Acceptance Criteria
- [ ] `Invoke-WithLlamaServerLock` in `config.ps1` uses a port-keyed `Global\` mutex, a derived timeout, `AbandonedMutexException` recovery, and `finally` release. Its scriptblock returns values and assigns no caller variables.
- [ ] `ensure.ps1`, `start-server.ps1`, and `Assert-LlamaServer` run double-checked health/profile inspection under the lock. `start-server.ps1` contains no `return` inside the lock. `-Foreground` releases the lock before `llama-server.exe` runs.
- [ ] `Get-ManagedLlamaServerProcesses` scopes `start-server.ps1`, `stop-server.ps1`, and `update-llamacpp.ps1` to `$ServerPort`, including `--port=N`. A `llama-server.exe` on another port is not terminated.
- [ ] Live test 2 shows a second `ensure.ps1` waits and reuses the first server without restarting it.
- [ ] Live test 3 shows an RDP-session caller serializes against the local session.
- [ ] Live test 4 shows port `18089` survives `stop-server.ps1`.
- [ ] `along sanitize` and `python .along/scripts/test.py -q` pass before wrap.

## Risks
- Stopping only port-matched processes leaves a manually started headless `llama-server.exe` on another port alive during VRAM-heavy switches. This is intended (REQ-3).
- If a non-elevated `Global\` mutex cannot be created (Step 4 lock check fails), the fallback is a file lock in `$StateDir` (`llama-server.lock`, opened with `FileShare.None`), which is machine-wide and needs no privilege. Switch to it only if the check fails.
- Lock wait 440 s holds waiters for up to ~7 min if a load hangs. The 300 s readiness deadline still bounds the holder.
- `*>&1` in `ensure.ps1` merges streams from child scripts. Keeping all mutex and cleanup code in `$null =` assignments and returning values from the scriptblock keeps stdout to one JSON line.
