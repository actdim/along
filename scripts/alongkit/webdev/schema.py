#!/usr/bin/env python3
"""alongkit.webdev.schema - JSON Schema specification and validation for declarative scenarios (REQ-9)."""

from __future__ import annotations

import copy
import json
import os
from typing import Any, Dict, List, Optional, Tuple, Union
import ruamel.yaml

from .. import envcfg, repo

SCENARIO_JSON_SCHEMA: Dict[str, Any] = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "title": "Along WebDev Scenario",
    "type": "object",
    "properties": {
        "meta": {
            "type": "object",
            "properties": {
                "issue": {"type": "string"},
                "title": {"type": "string"},
            },
            "required": ["issue", "title"],
        },
        "services": {
            "type": "array",
            "items": {"type": "string"},
        },
        "auth": {
            "type": "object",
            "additionalProperties": {
                "type": "array",
                "items": {"type": "object"},
            },
        },
        "defaults": {
            "type": "object",
            "properties": {
                "origins": {
                    "type": "array",
                    "items": {"type": "string"},
                },
                "storage": {"type": "object"},
                "viewport": {"type": ["string", "object"]},
                "theme": {"type": "string", "enum": ["light", "dark", "system"]},
            },
        },
        "checks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "title": {"type": "string"},
                    "ac": {"type": "string"},
                    "matrix": {
                        "type": "object",
                        "properties": {
                            "viewport": {"type": "array", "items": {"type": "string"}},
                            "theme": {"type": "array", "items": {"type": "string"}},
                        },
                    },
                    "not_run": {"type": "string"},
                    "steps": {
                        "type": "array",
                        "description": (
                            "Declarative browser steps supporting canonical {action: ...} or concise shorthand keys: "
                            "goto, click, dblclick, hover, fill, type, press, scroll (to/position/delta_x/delta_y), "
                            "wait_for (selector+state, js, load_state, network_idle, url, sleep_ms), "
                            "wait_for_user / pause (message, until_js, until_selector, timeout_ms), "
                            "eval (expr + expect JSON-path), assert_visible, assert_hidden, assert_text, "
                            "assert_no_console_errors, assert_no_failed_requests, route, upload, viewport, screenshot."
                        ),
                        "items": {"type": "object"},
                    },
                },
                "required": ["id", "title"],
            },
        },
    },
    "required": ["meta", "checks"],
}


def get_scenario_schema() -> Dict[str, Any]:
    """Return scenario JSON Schema dictionary."""
    return SCENARIO_JSON_SCHEMA


def get_scenario_schema_json(indent: int = 2) -> str:
    """Return scenario JSON Schema as formatted JSON string."""
    return json.dumps(SCENARIO_JSON_SCHEMA, indent=indent)


def validate_scenario_dict(data: Any) -> Tuple[bool, List[str]]:
    """Validate scenario data structure against requirements."""
    errors: List[str] = []
    if not isinstance(data, dict):
        return False, ["Scenario root must be a dictionary / object."]

    meta = data.get("meta")
    if not isinstance(meta, dict) or not meta.get("issue") or not meta.get("title"):
        errors.append("Scenario must declare 'meta' with 'issue' and 'title'.")

    checks = data.get("checks")
    if not isinstance(checks, list) or len(checks) == 0:
        errors.append("Scenario must declare at least one check under 'checks'.")
    else:
        for idx, chk in enumerate(checks):
            if not isinstance(chk, dict):
                errors.append(f"Check at index {idx} must be a dictionary.")
                continue
            if not chk.get("id"):
                errors.append(f"Check at index {idx} missing mandatory 'id'.")
            if not chk.get("title"):
                errors.append(f"Check at index {idx} missing mandatory 'title'.")

    return len(errors) == 0, errors


def load_scenario(
    path_or_content: Union[str, Dict[str, Any]],
    repo_root: Optional[str] = None,
    env_dir: Optional[str] = None,
) -> Dict[str, Any]:
    """Load scenario from file path, content string, or dict (supporting YAML and JSON).

    Resolves ${env:VAR} and ${env:VAR:-default} expressions using os.environ,
    scenario directory .env, <repo_root>/.along/.env, and <repo_root>/.env before
    schema validation while leaving JS ${...} template literals untouched.
    """
    effective_env_dir = env_dir
    if isinstance(path_or_content, dict):
        data = copy.deepcopy(path_or_content)
    else:
        raw_text = path_or_content
        if isinstance(path_or_content, str) and os.path.isfile(path_or_content):
            if not effective_env_dir:
                effective_env_dir = os.path.dirname(os.path.abspath(path_or_content))
            with open(path_or_content, "r", encoding="utf-8") as handle:
                raw_text = handle.read()

        yaml = ruamel.yaml.YAML(typ="safe")
        try:
            data = yaml.load(raw_text)
        except (ruamel.yaml.YAMLError, AttributeError, KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"Failed to parse scenario YAML/JSON: {exc}")

    if isinstance(data, dict):
        effective_root = repo_root
        if not effective_root and effective_env_dir:
            effective_root = repo.find_repo_root(effective_env_dir)
        extra_dirs = (effective_env_dir,) if effective_env_dir else ()
        env_map = envcfg.load_env_vars(repo_root=effective_root, extra_dirs=extra_dirs)
        data = envcfg.interpolate_data(data, env_map)

    ok, errors = validate_scenario_dict(data)
    if not ok:
        raise ValueError(f"Scenario validation failed: {'; '.join(errors)}")

    return data
