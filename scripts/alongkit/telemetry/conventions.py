#!/usr/bin/env python3
"""
alongkit.telemetry.conventions - Standard semantic attribute keys for telemetry.
"""

from __future__ import annotations

if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along --help   (or: python scripts/along_exec.py --help)"
    )

# ---------------------------------------------------------------------------
# Standard OpenInference Semantic Conventions
# ---------------------------------------------------------------------------
SPAN_KIND = "openinference.span.kind"
LLM_MODEL_NAME = "llm.model_name"
INPUT_VALUE = "input.value"
OUTPUT_VALUE = "output.value"

# ---------------------------------------------------------------------------
# Standard OpenTelemetry GenAI Semantic Conventions
# ---------------------------------------------------------------------------
GEN_AI_SYSTEM = "gen_ai.system"
GEN_AI_REQUEST_MODEL = "gen_ai.request.model"
GEN_AI_USAGE_INPUT_TOKENS = "gen_ai.usage.input_tokens"
GEN_AI_USAGE_OUTPUT_TOKENS = "gen_ai.usage.output_tokens"

# ---------------------------------------------------------------------------
# Standard Process Semantic Conventions
# ---------------------------------------------------------------------------
PROCESS_COMMAND_LINE = "process.command_line"
PROCESS_PID = "process.pid"
PROCESS_EXIT_CODE = "process.exit.code"

# ---------------------------------------------------------------------------
# Tool Semantic Conventions
# ---------------------------------------------------------------------------
TOOL_NAME = "tool.name"
TOOL_PARAMETERS = "tool.parameters"

# ---------------------------------------------------------------------------
# Along Protocol Semantic Conventions
# ---------------------------------------------------------------------------
ALONG_RUN_ID = "along.run.id"
ALONG_REPO_ROOT = "along.repo.root"
ALONG_REPO_NAME = "along.repo.name"
ALONG_ISSUE_SLUG = "along.issue.slug"
ALONG_AGENT_NAME = "along.agent.name"
ALONG_OBSERVABILITY_LEVEL = "along.observability.level"
ALONG_OBSERVABILITY_SOURCES = "along.observability.sources"
ALONG_TURN_SEQ = "along.turn.seq"
ALONG_TURN_TITLE = "along.turn.title"
ALONG_TURN_PHASE = "along.turn.phase"
ALONG_TURN_RETRIES = "along.turn.retries"
ALONG_ARTIFACT_OFFLOADED = "along.artifact.offloaded"
ALONG_ARTIFACT_REF = "along.artifact.ref"
ALONG_ARTIFACT_SHA256 = "along.artifact.sha256"
# Session event ledger record (ADR-2026-10-05--session-event-ledger-feeds-telemetry): the same
# record the ledger keeps, projected onto a span event.
ALONG_SESSION_KEY = "along.session.key"
ALONG_EVENT_SCHEMA = "along.event.schema"
ALONG_EVENT_KIND = "along.event.kind"
ALONG_EVENT_PATH = "along.event.path"
ALONG_EVENT_PATH_KIND = "along.event.path_kind"
ALONG_EVENT_OK = "along.event.ok"
ALONG_HOOK_PHASE = "along.hook.phase"
ALONG_HOOK_RUNTIME = "along.hook.runtime"
ALONG_HOOK_DECISION = "along.hook.decision"
TOOL_DURATION_MS = "tool.duration_ms"


def ledger_event_attributes(record: dict) -> dict:
    """Span-event attributes of a session ledger record (unset fields left out)."""
    pairs = ((ALONG_EVENT_SCHEMA, record.get("schema")), (ALONG_SESSION_KEY, record.get("session")),
             (ALONG_ISSUE_SLUG, record.get("slug")), (ALONG_EVENT_KIND, record.get("kind")),
             (ALONG_EVENT_PATH, record.get("path")), (ALONG_EVENT_PATH_KIND, record.get("path_kind")),
             (ALONG_EVENT_OK, record.get("ok")),
             # tool-call records of orchestrated runs [bug--hook-otel-export-noop]
             (TOOL_NAME, record.get("tool")), (ALONG_HOOK_PHASE, record.get("phase")),
             (ALONG_HOOK_RUNTIME, record.get("runtime")), (ALONG_HOOK_DECISION, record.get("decision")),
             (PROCESS_EXIT_CODE, record.get("exit_code")), (TOOL_DURATION_MS, record.get("duration_ms")),
             (ALONG_RUN_ID, record.get("run_id")))
    return {name: value for name, value in pairs if value is not None}


# ---------------------------------------------------------------------------
# Prompt Footprint and Attention Leak Semantic Conventions
# ---------------------------------------------------------------------------
ALONG_PROMPT_BYTES = "along.prompt.bytes"
ALONG_PROMPT_TOKENS = "along.prompt.tokens"
ALONG_PROMPT_STATUS = "along.prompt.status"
ALONG_PROMPT_LEAKS = "along.prompt.leaks"

# ---------------------------------------------------------------------------
# Standard Resource Attributes
# ---------------------------------------------------------------------------
SERVICE_NAME = "service.name"
