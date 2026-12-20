#!/usr/bin/env python3
"""alongkit.runner.pi - Pi Coding Agent headless runtime adapter."""

from __future__ import annotations

if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along --help   (or: python scripts/along_exec.py --help)"
    )

import json
from typing import Any, Dict, List, Optional, Set, Tuple

from .. import handoff, runtime_home
from .base import BaseRunner, merge_args

_WRITE_TOOL_NAMES = frozenset({"write", "edit"})
_PATH_KEYS = ("path", "file_path", "filePath", "TargetFile")


def _extract_path(args: Any) -> Optional[str]:
    if not isinstance(args, dict):
        return None
    for key in _PATH_KEYS:
        val = args.get(key)
        if val and isinstance(val, str):
            return val
    return None


def _extract_usage_fields(raw_usage: Any) -> Optional[Tuple[int, int, int, int, Optional[float]]]:
    if not isinstance(raw_usage, dict):
        return None
    try:
        in_tok = int(raw_usage.get("input") if "input" in raw_usage else (raw_usage.get("input_tokens") or 0))
        out_tok = int(raw_usage.get("output") if "output" in raw_usage else (raw_usage.get("output_tokens") or 0))
        c_read = int(
            raw_usage.get("cacheRead")
            if "cacheRead" in raw_usage
            else (raw_usage.get("cache_read_tokens") or raw_usage.get("cache_read") or 0)
        )
        c_write = int(
            raw_usage.get("cacheWrite")
            if "cacheWrite" in raw_usage
            else (raw_usage.get("cache_write_tokens") or raw_usage.get("cache_write") or 0)
        )
    except (ValueError, TypeError):
        return None

    cost_val: Optional[float] = None
    raw_cost = raw_usage.get("cost")
    if isinstance(raw_cost, dict):
        total = raw_cost.get("total")
        if total is not None:
            try:
                cost_val = float(total)
            except (ValueError, TypeError):
                cost_val = None
        else:
            component_sum = 0.0
            seen_component = False
            for ck in ("input", "output", "cacheRead", "cacheWrite"):
                if ck in raw_cost and raw_cost[ck] is not None:
                    try:
                        component_sum += float(raw_cost[ck])
                        seen_component = True
                    except (ValueError, TypeError):
                        pass
            if seen_component:
                cost_val = component_sum
    elif raw_cost is not None:
        try:
            cost_val = float(raw_cost)
        except (ValueError, TypeError):
            cost_val = None

    return in_tok, out_tok, c_read, c_write, cost_val


class PiRunner(BaseRunner):
    """Pi Coding Agent (`@earendil-works/pi-coding-agent`) headless CLI adapter."""

    runtime: str = "pi"
    runtime_label: str = "Pi Coding Agent"
    default_binary: str = "pi"
    cli_version: str = "0.55.0"
    brief_via_stdin: bool = True
    SUPPORTED_STAGE_OPTIONS = frozenset({"inference"})

    RUNTIME_ENV_ALLOW: Set[str] = {
        "ANTHROPIC_API_KEY",
        "ANTHROPIC_BASE_URL",
        "OPENAI_API_KEY",
        "OPENAI_BASE_URL",
        "GEMINI_API_KEY",
        "OPENROUTER_API_KEY",
        "PI_CODING_AGENT_DIR",
    }
    RUNTIME_ENV_ALLOW_PREFIXES: Tuple[str, ...] = ("PI_",)
    VALUE_FLAGS: Set[str] = {
        "--model",
        "--provider",
        "--thinking",
        "--mode",
        "--tools",
        "--session-dir",
    }

    def build_command(self, prompt: Optional[str] = None) -> List[str]:
        """Construct command line arguments for Pi headless JSON streaming."""
        binary = self.resolve_binary()
        cmd = [
            binary,
            "-p",
            "--mode",
            "json",
            "--no-session",
        ]
        if self.model:
            cmd.extend(["--model", str(self.model)])
        if self.effort:
            has_thinking = any(
                tok == "--thinking" or tok.startswith("--thinking=")
                for tok in self.extra_args
            )
            if not has_thinking:
                cmd.extend(["--thinking", str(self.effort)])
        role = self.role or "implementer"
        r_args = self.role_args(role)
        cmd = merge_args(cmd, r_args, self.VALUE_FLAGS)
        if self.extra_args:
            cmd = merge_args(cmd, self.extra_args, self.VALUE_FLAGS)
        inf_args = self._inference_args()
        if inf_args:
            cmd = merge_args(cmd, inf_args, self.VALUE_FLAGS)
        if not self.brief_via_stdin and prompt:
            if prompt.startswith("-"):
                cmd.append("--")
            cmd.append(prompt)
        return cmd

    def execute_run(
        self,
        brief: str,
        role: str = "implementer",
        model: Optional[str] = None,
        timeout: Optional[int] = None,
        step: Optional[int] = None,
        run_id: Optional[str] = None,
        handoff_note: Optional[str] = None,
        dry_run: Optional[bool] = None,
        effort: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Run Pi headless JSON mode, isolating PI_CODING_AGENT_DIR with models.json and Along gates."""
        home_files = getattr(self.inference, "home_files", None) if self.inference is not None else None
        if not home_files:
            return super().execute_run(
                brief,
                role=role,
                model=model,
                timeout=timeout,
                step=step,
                run_id=run_id,
                handoff_note=handoff_note,
                dry_run=dry_run,
                effort=effort,
            )

        home_env_var = getattr(self.inference, "home_env", "") or "PI_CODING_AGENT_DIR"
        is_dry_run = self.dry_run if dry_run is None else bool(dry_run)
        if is_dry_run:
            redacted_files = {
                str(name): self._scrub_secret_literals(str(content))
                for name, content in sorted(home_files.items())
            }
            self._runtime_home_env = {home_env_var: "<temp, created at run>"}
            try:
                record = super().execute_run(
                    brief,
                    role=role,
                    model=model,
                    timeout=timeout,
                    step=step,
                    run_id=run_id,
                    handoff_note=handoff_note,
                    dry_run=dry_run,
                    effort=effort,
                )
            finally:
                self._runtime_home_env.clear()
            if isinstance(record, dict):
                record["home_files"] = redacted_files
            if self.last_result is not None:
                try:
                    dry_obj = json.loads(self.last_result.stdout)
                except (json.JSONDecodeError, ValueError):
                    dry_obj = None
                if isinstance(dry_obj, dict):
                    dry_obj["home_files"] = redacted_files
                    self.last_result.stdout = json.dumps(dry_obj, indent=2)
            return record

        with runtime_home.temp_runtime_home("along-pi-") as home:
            runtime_home.prepare_pi_home(home, self.inference, repo_root=self.repo_root)
            self._runtime_home_env = {home_env_var: home}
            try:
                return super().execute_run(
                    brief,
                    role=role,
                    model=model,
                    timeout=timeout,
                    step=step,
                    run_id=run_id,
                    handoff_note=handoff_note,
                    dry_run=dry_run,
                    effort=effort,
                )
            finally:
                self._runtime_home_env.clear()

    def parse_output(self, stdout: str, stderr: str, exit_code: int) -> Dict[str, Any]:
        """Parse Pi `--mode json` JSONL event stream into outcome, text, changed_files, and usage."""
        final_messages: List[str] = []
        current_deltas: List[str] = []

        pending_tool_paths: Dict[str, str] = {}
        confirmed_paths: List[str] = []
        fallback_paths: List[Tuple[Optional[str], str]] = []
        failed_tool_ids: Set[str] = set()

        total_input_tokens = 0
        total_output_tokens = 0
        total_cache_read_tokens = 0
        total_cache_write_tokens = 0
        total_cost: Optional[float] = None
        seen_message_end_usage = False
        pending_update_usage: Optional[Tuple[int, int, int, int, Optional[float]]] = None
        turn_end_usages: List[Tuple[int, int, int, int, Optional[float]]] = []
        agent_end_usages: List[Tuple[int, int, int, int, Optional[float]]] = []

        failed = False
        handoff_note: Optional[str] = None
        events_count = 0

        def _add_usage(fields: Tuple[int, int, int, int, Optional[float]]) -> None:
            nonlocal total_input_tokens, total_output_tokens, total_cache_read_tokens, total_cache_write_tokens, total_cost
            in_tok, out_tok, c_read, c_write, cost_val = fields
            total_input_tokens += in_tok
            total_output_tokens += out_tok
            total_cache_read_tokens += c_read
            total_cache_write_tokens += c_write
            if cost_val is not None:
                total_cost = (total_cost or 0.0) + cost_val

        def _consume_assistant_message(msg: Dict[str, Any], *, from_end_event: bool) -> Tuple[str, Optional[Tuple[int, int, int, int, Optional[float]]]]:
            nonlocal failed
            role = str(msg.get("role") or "assistant").lower()
            if role != "assistant":
                return "", None
            stop_reason = str(msg.get("stopReason") or "").lower()
            if stop_reason in ("error", "aborted") or msg.get("errorMessage"):
                failed = True
            chunks: List[str] = []
            content = msg.get("content")
            if isinstance(content, str):
                chunks.append(content)
            elif isinstance(content, list):
                for block in content:
                    if not isinstance(block, dict):
                        continue
                    btype = str(block.get("type") or "")
                    if btype == "text":
                        txt = block.get("text")
                        if isinstance(txt, str) and txt:
                            chunks.append(txt)
                    elif btype in ("toolCall", "tool_call") and from_end_event:
                        tname = str(block.get("name") or block.get("toolName") or "").lower()
                        if tname in _WRITE_TOOL_NAMES:
                            path = _extract_path(block.get("arguments") or block.get("args"))
                            if path:
                                tc_id = str(block.get("id") or block.get("toolCallId") or "") or None
                                fallback_paths.append((tc_id, path))
            usage_fields = _extract_usage_fields(msg.get("usage"))
            return "".join(chunks), usage_fields

        for raw_line in stdout.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            try:
                data = json.loads(line)
            except (json.JSONDecodeError, ValueError):
                continue
            if not isinstance(data, dict):
                continue

            events_count += 1
            ev_type = str(data.get("type") or "").lower()

            if ev_type in ("error", "fatal", "turn_failed", "agent_error"):
                failed = True

            if "handoff_note" in data and data["handoff_note"]:
                handoff_note = str(data["handoff_note"])

            if ev_type == "message_start":
                msg = data.get("message")
                if not isinstance(msg, dict) or str(msg.get("role") or "assistant").lower() == "assistant":
                    current_deltas = []
                    pending_update_usage = None

            elif ev_type == "message_update":
                am_ev = data.get("assistantMessageEvent")
                if isinstance(am_ev, dict):
                    sub_type = str(am_ev.get("type") or "").lower()
                    if sub_type == "text_delta":
                        delta = am_ev.get("delta")
                        if isinstance(delta, str) and delta:
                            current_deltas.append(delta)
                    elif sub_type in ("toolcall_start", "toolcall_delta", "toolcall_end") or "toolCall" in am_ev:
                        tc = am_ev.get("toolCall") if isinstance(am_ev.get("toolCall"), dict) else am_ev
                        tname = str(tc.get("name") or tc.get("toolName") or "").lower()
                        if tname in _WRITE_TOOL_NAMES:
                            path = _extract_path(tc.get("arguments") or tc.get("args"))
                            if path:
                                tc_id = str(tc.get("id") or tc.get("toolCallId") or "") or None
                                fallback_paths.append((tc_id, path))
                upd_usage = _extract_usage_fields(data.get("usage"))
                if upd_usage is not None:
                    pending_update_usage = upd_usage

            elif ev_type == "message_end":
                msg = data.get("message")
                if isinstance(msg, dict):
                    msg_text, msg_usage = _consume_assistant_message(msg, from_end_event=True)
                    if msg_text:
                        final_messages.append(msg_text)
                    elif current_deltas:
                        final_messages.append("".join(current_deltas))
                    current_deltas = []

                    eff_usage = msg_usage or _extract_usage_fields(data.get("usage")) or pending_update_usage
                    if eff_usage is not None:
                        _add_usage(eff_usage)
                        seen_message_end_usage = True
                    pending_update_usage = None

            elif ev_type in ("tool_execution_start", "tool_execution_update"):
                tname = str(data.get("toolName") or data.get("tool") or "").strip().lower()
                if tname in _WRITE_TOOL_NAMES:
                    path = _extract_path(data.get("args") or data.get("input"))
                    if path:
                        tc_id = str(data.get("toolCallId") or "")
                        if tc_id:
                            pending_tool_paths[tc_id] = path
                        else:
                            fallback_paths.append((None, path))

            elif ev_type == "tool_execution_end":
                tc_id = str(data.get("toolCallId") or "")
                is_err = bool(data.get("isError"))
                if is_err:
                    if tc_id:
                        failed_tool_ids.add(tc_id)
                        pending_tool_paths.pop(tc_id, None)
                else:
                    if tc_id and tc_id in pending_tool_paths:
                        confirmed_paths.append(pending_tool_paths.pop(tc_id))
                    else:
                        tname = str(data.get("toolName") or data.get("tool") or "").strip().lower()
                        if tname in _WRITE_TOOL_NAMES:
                            path = _extract_path(data.get("args") or data.get("input"))
                            if path:
                                confirmed_paths.append(path)

            elif ev_type == "turn_end":
                msg = data.get("message")
                if isinstance(msg, dict):
                    _, t_usage = _consume_assistant_message(msg, from_end_event=False)
                    if t_usage is not None:
                        turn_end_usages.append(t_usage)

            elif ev_type == "agent_end":
                msgs = data.get("messages")
                if isinstance(msgs, list):
                    for msg in msgs:
                        if isinstance(msg, dict):
                            m_txt, a_usage = _consume_assistant_message(msg, from_end_event=False)
                            if not final_messages and not current_deltas and m_txt:
                                final_messages.append(m_txt)
                            if a_usage is not None:
                                agent_end_usages.append(a_usage)

            elif ev_type == "text":
                txt = data.get("text")
                if isinstance(txt, str) and txt:
                    final_messages.append(txt)

            elif "usage" in data:
                top_usage = _extract_usage_fields(data.get("usage"))
                if top_usage is not None:
                    _add_usage(top_usage)
                    seen_message_end_usage = True

        if current_deltas:
            final_messages.append("".join(current_deltas))

        if not seen_message_end_usage:
            if pending_update_usage is not None:
                _add_usage(pending_update_usage)
            elif turn_end_usages:
                for u in turn_end_usages:
                    _add_usage(u)
            elif agent_end_usages:
                for u in agent_end_usages:
                    _add_usage(u)

        all_changed: List[str] = list(confirmed_paths)
        all_changed.extend(pending_tool_paths.values())
        for tc_id, path in fallback_paths:
            if tc_id and tc_id in failed_tool_ids:
                continue
            all_changed.append(path)

        usage: Optional[Dict[str, Any]] = None
        if (
            total_input_tokens > 0
            or total_output_tokens > 0
            or total_cache_read_tokens > 0
            or total_cache_write_tokens > 0
            or total_cost is not None
        ):
            usage = {
                "input_tokens": total_input_tokens,
                "output_tokens": total_output_tokens,
                "cache_read_tokens": total_cache_read_tokens,
                "cache_write_tokens": total_cache_write_tokens,
                "total_tokens": total_input_tokens + total_output_tokens,
                "cache_hit_ratio_pct": handoff.compute_cache_hit_ratio_pct(
                    total_input_tokens, total_cache_read_tokens
                ),
            }
            if total_cost is not None:
                rounded_cost = round(total_cost, 8)
                usage["cost"] = rounded_cost
                usage["cost_usd"] = rounded_cost

        outcome = "done" if (exit_code == 0 and not failed) else "fail"
        final_text = "\n".join(final_messages) if final_messages else stdout.strip()

        return {
            "outcome": outcome,
            "usage": usage,
            "changed_files": sorted(set(all_changed)),
            "handoff_note": handoff_note,
            "text": final_text,
            "events_count": events_count,
        }
