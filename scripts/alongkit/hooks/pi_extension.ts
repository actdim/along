/**
 * along-gates.ts - Along runtime lifecycle extension bridge for Pi Coding Agent.
 *
 * Subscribes to Pi extension events:
 * - tool_call -> PreToolUse (returns { block: true, reason } on gate denial)
 * - tool_result -> PostToolUse (records edits and ledger attribution)
 * - agent_end -> Stop (evaluates end-of-turn gates such as test_before_stop)
 * - before_agent_start -> UserPromptSubmit (snapshots turn baseline)
 */

import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

let cachedPython: { cmd: string; extraArgs: string[] } | null = null;

function resolveAlongHomeDir(): string {
  const envHome = process.env.ALONG_HOME;
  if (envHome && typeof envHome === "string" && envHome.trim()) {
    return path.resolve(envHome.trim());
  }
  return path.join(os.homedir(), ".along");
}

function findAlongHook(projectDir: string): string | null {
  if (projectDir) {
    const local = path.join(projectDir, "scripts", "along_hook.py");
    if (fs.existsSync(local)) return local;
    const dotAlong = path.join(projectDir, ".along", "scripts", "along_hook.py");
    if (fs.existsSync(dotAlong)) return dotAlong;
  }
  const cwd = process.cwd();
  const cwdLocal = path.join(cwd, "scripts", "along_hook.py");
  if (fs.existsSync(cwdLocal)) return cwdLocal;
  const cwdDotAlong = path.join(cwd, ".along", "scripts", "along_hook.py");
  if (fs.existsSync(cwdDotAlong)) return cwdDotAlong;

  const envHome = process.env.ALONG_HOME;
  if (envHome && typeof envHome === "string" && envHome.trim()) {
    const envHook = path.join(path.resolve(envHome.trim()), "bin", "along_hook.py");
    if (fs.existsSync(envHook)) return envHook;
  }

  const globalHook = path.join(os.homedir(), ".along", "bin", "along_hook.py");
  if (fs.existsSync(globalHook)) return globalHook;

  const fallbackHook = process.env.ALONG_HOOK_SCRIPT;
  if (fallbackHook && typeof fallbackHook === "string" && fallbackHook.trim()) {
    const resolvedFallback = path.resolve(fallbackHook.trim());
    if (fs.existsSync(resolvedFallback)) return resolvedFallback;
  }
  return null;
}

function resolvePythonCommand(projectDir: string): { cmd: string; extraArgs: string[] } {
  if (cachedPython) return cachedPython;

  if (process.env.ALONG_PYTHON && fs.existsSync(process.env.ALONG_PYTHON)) {
    return (cachedPython = { cmd: process.env.ALONG_PYTHON, extraArgs: [] });
  }

  const isWin = process.platform === "win32";
  const pyExe = isWin ? path.join("Scripts", "python.exe") : path.join("bin", "python");
  const candidates = [
    projectDir ? path.join(projectDir, ".along", "venv", pyExe) : null,
    path.join(resolveAlongHomeDir(), "venv", pyExe),
    path.join(os.homedir(), ".along", "venv", pyExe),
  ].filter((p): p is string => Boolean(p));

  for (const cand of candidates) {
    if (fs.existsSync(cand)) {
      return (cachedPython = { cmd: cand, extraArgs: [] });
    }
  }

  if (isWin) {
    try {
      const check = spawnSync("py", ["-3", "-V"], { timeout: 2000, windowsHide: true });
      if (check.status === 0) {
        return (cachedPython = { cmd: "py", extraArgs: ["-3"] });
      }
    } catch {
      // py launcher unavailable
    }
  }

  return (cachedPython = { cmd: isWin ? "python" : "python3", extraArgs: [] });
}

function logDiagnostic(msg: string): void {
  try {
    const diagDir = path.join(resolveAlongHomeDir(), "diagnostics");
    fs.mkdirSync(diagDir, { recursive: true });
    const logFile = path.join(diagDir, "pi-hook.log");
    fs.appendFileSync(logFile, `[${new Date().toISOString()}] ${msg}\n`, "utf8");
  } catch {
    // Fail silently on diagnostic logging errors
  }
}

function resolveSessionId(ctx: any): string | null {
  try {
    const mgrId = ctx?.sessionManager?.getSessionId?.();
    if (typeof mgrId === "string" && mgrId.trim()) return mgrId.trim();
  } catch {
    // Ignore session manager lookup issues
  }
  const direct = ctx?.sessionId || process.env.PI_SESSION_ID || "";
  return typeof direct === "string" && direct.trim() ? direct.trim() : null;
}

function runAlongHook(
  hookScript: string,
  eventName: string,
  payload: Record<string, unknown>,
  projectDir: string,
  sessionId: string | null,
): { status: number; stdout: string; stderr: string } {
  const { cmd, extraArgs } = resolvePythonCommand(projectDir);
  const args = [...extraArgs, hookScript, "--runtime", "pi", "--event", eventName];
  const childEnv: Record<string, string | undefined> = {
    ...process.env,
    PI_CLI: "1",
    PI_AGENT: "1",
  };
  if (sessionId) {
    childEnv.PI_SESSION_ID = sessionId;
  }

  let res: ReturnType<typeof spawnSync>;
  try {
    res = spawnSync(cmd, args, {
      input: JSON.stringify(payload),
      encoding: "utf-8",
      maxBuffer: 10 * 1024 * 1024,
      timeout: 10000,
      windowsHide: true,
      env: childEnv,
    });
  } catch (err) {
    const message = err instanceof Error ? err.message : String(err);
    logDiagnostic(`Spawn failed for event ${eventName}: ${message}`);
    return { status: -1, stdout: "", stderr: message };
  }

  if (res.error) {
    const errText = res.error.message || String(res.error);
    logDiagnostic(`Process error for event ${eventName}: ${errText}`);
    return { status: res.status ?? -1, stdout: String(res.stdout || ""), stderr: errText };
  }

  return {
    status: res.status ?? 0,
    stdout: String(res.stdout || ""),
    stderr: String(res.stderr || ""),
  };
}

export default function alongGatesExtension(pi: any): void {
  if (!pi || typeof pi.on !== "function") {
    return;
  }

  pi.on("before_agent_start", async (event: any, ctx: any) => {
    const projectDir = String(ctx?.cwd || process.cwd());
    const hookScript = findAlongHook(projectDir);
    if (!hookScript) return;

    const sid = resolveSessionId(ctx);
    const payload = {
      hook_event_name: "UserPromptSubmit",
      tool_name: "UserPromptSubmit",
      tool_input: { prompt: String(event?.prompt || "") },
      cwd: projectDir,
      session_id: sid,
      runtime: "pi",
    };
    runAlongHook(hookScript, "UserPromptSubmit", payload, projectDir, sid);
  });

  pi.on("tool_call", async (event: any, ctx: any) => {
    const projectDir = String(ctx?.cwd || process.cwd());
    const hookScript = findAlongHook(projectDir);
    if (!hookScript) return;

    const sid = resolveSessionId(ctx);
    const payload = {
      hook_event_name: "PreToolUse",
      tool_name: String(event?.toolName || event?.tool_name || ""),
      tool_input: event?.input || event?.tool_input || {},
      toolCallId: event?.toolCallId || null,
      cwd: projectDir,
      session_id: sid,
      runtime: "pi",
    };
    const result = runAlongHook(hookScript, "PreToolUse", payload, projectDir, sid);
    if (result.status !== 0) {
      const reason = (result.stderr || result.stdout || "Operation blocked by Along protocol gate.").trim();
      return { block: true, reason };
    }
  });

  pi.on("tool_result", async (event: any, ctx: any) => {
    const projectDir = String(ctx?.cwd || process.cwd());
    const hookScript = findAlongHook(projectDir);
    if (!hookScript) return;

    const sid = resolveSessionId(ctx);
    const payload = {
      hook_event_name: "PostToolUse",
      tool_name: String(event?.toolName || event?.tool_name || ""),
      tool_input: event?.input || event?.tool_input || {},
      toolCallId: event?.toolCallId || null,
      isError: Boolean(event?.isError),
      cwd: projectDir,
      session_id: sid,
      runtime: "pi",
    };
    const result = runAlongHook(hookScript, "PostToolUse", payload, projectDir, sid);
    if (result.status !== 0 && result.stderr) {
      logDiagnostic(`PostToolUse warning for ${payload.tool_name}: ${result.stderr.trim()}`);
    }
  });

  pi.on("agent_end", async (_event: any, ctx: any) => {
    const projectDir = String(ctx?.cwd || process.cwd());
    const hookScript = findAlongHook(projectDir);
    if (!hookScript) return;

    const sid = resolveSessionId(ctx);
    const payload = {
      hook_event_name: "Stop",
      tool_name: "Stop",
      tool_input: {},
      cwd: projectDir,
      session_id: sid,
      runtime: "pi",
    };
    const result = runAlongHook(hookScript, "Stop", payload, projectDir, sid);
    if (result.status !== 0) {
      const reason = (result.stderr || result.stdout || "Session stop blocked by Along protocol gate.").trim();
      logDiagnostic(`Stop gate denial: ${reason}`);
      if (ctx?.hasUI && ctx?.ui?.notify) {
        ctx.ui.notify(reason, "warning");
      } else {
        process.stderr.write(`${reason}\n`);
      }
    }
  });
}
