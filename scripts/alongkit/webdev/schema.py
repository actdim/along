#!/usr/bin/env python3
"""alongkit.webdev.schema - JSON Schema specification and validation for declarative scenarios (REQ-9)."""

from __future__ import annotations

import argparse
import copy
import json
import os
import sys
from typing import Any, Dict, List, Optional, Tuple, Union
import ruamel.yaml

from .. import envcfg, repo
from . import locators, steps

#: JS-carrying scenario fields preserved from Compose interpolation (list indices ignored by envcfg).
SCENARIO_PRESERVE_PATHS: Tuple[Tuple[str, ...], ...] = (
    ("checks", "steps", "eval"),
    ("checks", "steps", "expr"),
    ("checks", "steps", "wait_for", "js"),
    ("checks", "steps", "wait_for", "expr"),
    ("checks", "steps", "wait_for", "function"),
)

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


def validate_scenario_dict(data: Any, strict: bool = False) -> Tuple[bool, List[str]]:
    """Validate scenario data structure against requirements (base or strict step/locator checks)."""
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

            chk_label = chk.get("id") or f"index {idx}"
            raw_steps = chk.get("steps")
            if raw_steps is not None and not isinstance(raw_steps, list):
                errors.append(f"Check '{chk_label}' field 'steps' must be a list.")
                continue

            if strict:
                if not chk.get("not_run"):
                    if not isinstance(raw_steps, list) or len(raw_steps) == 0:
                        errors.append(
                            f"Check '{chk_label}' must declare a non-empty 'steps' list in strict mode."
                        )
                        continue
                for s_idx, step_obj in enumerate(raw_steps or []):
                    if not isinstance(step_obj, dict):
                        errors.append(f"Check '{chk_label}' step {s_idx + 1} must be a dictionary.")
                        continue
                    try:
                        locators.validate_coordinates_allowed(step_obj)
                    except ValueError as exc:
                        errors.append(f"Check '{chk_label}' step {s_idx + 1}: {exc}")
                    try:
                        steps.validate_step(step_obj)
                    except ValueError as exc:
                        errors.append(f"Check '{chk_label}' step {s_idx + 1}: {exc}")

    return len(errors) == 0, errors


def load_scenario(
    path_or_content: Union[str, Dict[str, Any]],
    repo_root: Optional[str] = None,
    env_dir: Optional[str] = None,
    strict: bool = False,
) -> Dict[str, Any]:
    """Load scenario from file path, content string, or dict (supporting YAML and JSON).

    Resolves Compose ${VAR...} expressions using os.environ,
    scenario directory .env, <repo_root>/.along/.env, and <repo_root>/.env before
    schema validation while preserving JS-carrying step fields via SCENARIO_PRESERVE_PATHS.
    """
    effective_env_dir = env_dir
    source_label = "<scenario>"
    if isinstance(path_or_content, dict):
        data = copy.deepcopy(path_or_content)
    else:
        raw_text = path_or_content
        if isinstance(path_or_content, str) and os.path.isfile(path_or_content):
            source_label = path_or_content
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
        data = envcfg.interpolate_data(
            data,
            env_map,
            preserve_paths=SCENARIO_PRESERVE_PATHS,
            source=source_label,
        )

    ok, errors = validate_scenario_dict(data, strict=strict)
    if not ok:
        raise ValueError(f"Scenario validation failed: {'; '.join(errors)}")

    return data


def handle_validate_cli(args: argparse.Namespace) -> int:
    """CLI handler for 'along webdev validate <scenario> [--strict] [--json]' (Playwright-free)."""
    repo_root = repo.find_repo_root()
    raw_target = str(getattr(args, "scenario", "") or "").strip()
    strict_mode = bool(getattr(args, "strict", False))
    json_mode = bool(getattr(args, "json", False))

    resolved_path = raw_target
    if not os.path.isfile(resolved_path) and not os.path.isabs(resolved_path):
        cand = os.path.join(repo_root, resolved_path)
        if os.path.isfile(cand):
            resolved_path = cand

    def _emit_error_or_result(valid: bool, errors: List[str], checks_count: int, exit_code: int) -> int:
        if json_mode:
            print(json.dumps({"valid": valid, "errors": errors, "checks_count": checks_count}, indent=2))
        elif valid:
            mode_label = "strict" if strict_mode else "base"
            print(f"-> Scenario valid ({mode_label}): {raw_target} ({checks_count} check(s))")
        else:
            if exit_code == 2:
                print(f"[Error] {errors[0]}", file=sys.stderr)
            else:
                print(f"[Error] Scenario validation failed ({len(errors)} error(s)):", file=sys.stderr)
                for err in errors:
                    print(f"  - {err}", file=sys.stderr)
        return exit_code

    if not raw_target or not os.path.isfile(resolved_path):
        return _emit_error_or_result(False, [f"Scenario file not found: {raw_target}"], 0, 2)

    try:
        with open(resolved_path, "r", encoding="utf-8") as handle:
            raw_text = handle.read()
    except OSError as exc:
        return _emit_error_or_result(False, [f"Failed to read scenario file '{raw_target}': {exc}"], 0, 2)

    yaml = ruamel.yaml.YAML(typ="safe")
    try:
        data = yaml.load(raw_text)
    except (ruamel.yaml.YAMLError, AttributeError, KeyError, TypeError, ValueError) as exc:
        return _emit_error_or_result(False, [f"Failed to parse scenario YAML/JSON: {exc}"], 0, 2)

    if isinstance(data, dict):
        env_dir = os.path.dirname(os.path.abspath(resolved_path))
        env_map = envcfg.load_env_vars(repo_root=repo_root, extra_dirs=(env_dir,))
        data = envcfg.interpolate_data(
            data,
            env_map,
            preserve_paths=SCENARIO_PRESERVE_PATHS,
            source=raw_target,
        )

    ok, errors = validate_scenario_dict(data, strict=strict_mode)
    checks_count = len(data.get("checks") or []) if isinstance(data, dict) and isinstance(data.get("checks"), list) else 0
    return _emit_error_or_result(ok, errors, checks_count, 0 if ok else 1)
