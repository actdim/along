#!/usr/bin/env python3
"""
alongkit.orchestration_profiles - Declarative orchestration profile loader and schema validator.

Loads and validates named orchestration profiles from .along/orchestration/<name>.yaml
supporting direct, team-native, and cross-runtime execution modes across heterogeneous
agent harnesses (Claude Code, Codex, OpenCode, Antigravity).
"""

from __future__ import annotations

if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along --help   (or: python scripts/along_exec.py --help)"
    )

import copy
import json
import os
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from . import envcfg, repo, service_config

MODE_DIRECT: str = "direct"
MODE_TEAM_NATIVE: str = "team-native"
MODE_CROSS_RUNTIME: str = "cross-runtime"
VALID_MODES: Tuple[str, ...] = (MODE_DIRECT, MODE_TEAM_NATIVE, MODE_CROSS_RUNTIME)

WORKSPACE_INHERIT: str = "inherit"
WORKSPACE_WORKTREE: str = "worktree"
VALID_WORKSPACES: Tuple[str, ...] = (WORKSPACE_INHERIT, WORKSPACE_WORKTREE)

SUPPORTED_ROLES: Tuple[str, ...] = ("scout", "architect", "implementer", "reviewer")
VALID_RUNTIMES: Tuple[str, ...] = (
    "claude",
    "claude-code",
    "codex",
    "deepseek",
    "deepseek-harness",
    "dsh",
    "opencode",
    "pi",
    "generic",
)

PROFILES_DIR_NAME: str = "orchestration"
DEFAULT_TIMEOUT: int = 1800
VALID_EXTRACTS: Tuple[str, ...] = ("raw", "markdown", "yaml", "json")
DEFAULT_STAGE_MAX_RETRIES: int = 2
_VAR_REF_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")

#: Pipeline fields preserved from Compose interpolation so shell vars and inline {var} prompts stay literal.
PIPELINE_PRESERVE_PATHS: Tuple[Tuple[str, ...], ...] = (
    ("stages", "run"),
    ("stages", "command"),
    ("stages", "prompt"),
)

PIPELINE_ALIASES: Dict[str, str] = {
    "webdev-compile-and-verify": "webdev-verify",
}

BUILTIN_PIPELINES: Dict[str, Dict[str, Any]] = {
    "webdev-verify": {
        "name": "webdev-verify",
        "description": "Compile a Markdown checklist into a strict WebDev scenario and execute browser verification.",
        "vars": {
            "input": "checklist.md",
            "out": "scenario.yaml",
            "issue": "unbound",
            "headless_flags": "",
        },
        "defaults": {
            "runtime": "${ALONG_PIPELINE_RUNTIME:-}",
            "timeout": 600,
        },
        "stages": [
            {
                "id": "scaffold",
                "run": 'along webdev checklist compile "{input}" --issue "{issue}" --out "{out}.skeleton.yaml"',
            },
            {
                "id": "compile_scenario",
                "skills": ["along-webdev"],
                "context_files": ["{input}", "{out}.skeleton.yaml"],
                "prompt": (
                    "Read the verification checklist in `{input}` and the compiled scenario skeleton in "
                    "`{out}.skeleton.yaml`. Populate deterministic `steps` for every check according to the "
                    "`along-webdev` skill DSL (avoid fixed sleeps; use `wait_for`, auto-retrying assertions, "
                    "and `allow_coordinates: true` only when coordinate clicks are unavoidable). Output ONLY "
                    "valid scenario YAML inside a single ```yaml fenced block."
                ),
                "output_file": "{out}",
                "extract": "yaml",
                "validate": 'along webdev validate "{out}" --strict',
                "on_fail": "compile_scenario",
                "max_retries": 2,
            },
            {
                "id": "verify_browser",
                "run": 'along webdev run "{out}" {headless_flags} --json',
                "on_fail": "compile_scenario",
                "max_retries": 2,
                "interactive": True,
            },
        ],
    },
    "team-loop": {
        "name": "team-loop",
        "description": "Sequential implement -> test -> review rework pipeline for repository tasks.",
        "vars": {
            "task": "Complete the assigned repository task.",
            "test_cmd": "along test",
            "out_dir": "testing/team-loop",
            "review_out": "{out_dir}/review.md",
        },
        "defaults": {
            "runtime": "${ALONG_PIPELINE_RUNTIME:-}",
            "timeout": 900,
        },
        "stages": [
            {
                "id": "implement",
                "role": "implementer",
                "prompt": (
                    "Implement the following task in the repository workspace:\n\n"
                    "{task}\n\n"
                    "Keep changes focused, preserve existing interfaces, and summarize modified files."
                ),
            },
            {
                "id": "test",
                "run": "{test_cmd}",
                "on_fail": "implement",
                "max_retries": 2,
            },
            {
                "id": "review",
                "role": "reviewer",
                "prompt": (
                    "Review the implementation and test results for:\n\n"
                    "{task}\n\n"
                    "Verify correctness, edge cases, and test coverage. End your review with "
                    "`VERDICT: PASS` or `VERDICT: FAIL`."
                ),
                "output_file": "{review_out}",
                "extract": "markdown",
                "expect_verdict": True,
                "on_fail": "implement",
                "max_retries": 2,
            },
        ],
    },
}

BUILTIN_PROFILES: Dict[str, Dict[str, Any]] = {
    "direct": {
        "name": "direct",
        "description": "Default single-agent fast path",
        "mode": MODE_DIRECT,
        "workspace": WORKSPACE_INHERIT,
        "timeout": DEFAULT_TIMEOUT,
        "roles": {
            "scout": {},
            "architect": {},
            "implementer": {},
            "reviewer": {},
        },
    },
    "team-native": {
        "name": "team-native",
        "description": "Role-based state machine executing inside a single harness",
        "mode": MODE_TEAM_NATIVE,
        "workspace": WORKSPACE_INHERIT,
        "timeout": DEFAULT_TIMEOUT,
        "roles": {
            "scout": {},
            "architect": {},
            "implementer": {},
            "reviewer": {},
        },
    },
    "cross-tiered": {
        "name": "cross-tiered",
        "description": "Heterogeneous cross-runtime orchestration across multiple CLIs",
        "mode": MODE_CROSS_RUNTIME,
        "workspace": WORKSPACE_INHERIT,
        "timeout": DEFAULT_TIMEOUT,
        "roles": {
            "scout": {"runtime": "claude-code", "timeout": 600},
            "architect": {"runtime": "claude-code", "timeout": 900},
            "implementer": {"runtime": "opencode", "timeout": 1800},
            "reviewer": {"runtime": "claude-code", "timeout": 600},
        },
    },
}


def get_profiles_dir(repo_root: str) -> str:
    """Return the filesystem directory path for repository orchestration profiles."""
    return os.path.join(os.path.abspath(repo_root), ".along", PROFILES_DIR_NAME)


def list_profile_names(repo_root: Optional[str] = None) -> List[str]:
    """List available profile names, combining repository directory profiles and builtins."""
    names: Set[str] = set(BUILTIN_PROFILES.keys())
    if repo_root and os.path.isdir(repo_root):
        pdir = get_profiles_dir(repo_root)
        if os.path.isdir(pdir):
            for entry in os.listdir(pdir):
                if entry.endswith((".yaml", ".yml", ".json")):
                    base = os.path.splitext(entry)[0]
                    if base:
                        names.add(base)
    return sorted(names)


def list_pipeline_names(repo_root: Optional[str] = None) -> List[str]:
    """List available pipeline template names (built-ins, aliases, and .along/orchestration/ pipelines)."""
    names: Set[str] = set(BUILTIN_PIPELINES.keys()) | set(PIPELINE_ALIASES.keys())
    if repo_root and os.path.isdir(repo_root):
        pdir = get_profiles_dir(repo_root)
        if os.path.isdir(pdir):
            for entry in os.listdir(pdir):
                if not entry.endswith((".yaml", ".yml", ".json")):
                    continue
                base = os.path.splitext(entry)[0]
                if not base:
                    continue
                full_path = os.path.join(pdir, entry)
                if not os.path.isfile(full_path):
                    continue
                try:
                    parsed = _parse_yaml_or_json(full_path)
                except (OSError, ValueError):
                    continue
                if is_pipeline_dict(parsed):
                    names.add(base)
    return sorted(names)


def validate_profile_dict(data: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """Validate a parsed profile dictionary against Along schema rules."""
    errors: List[str] = []
    if not isinstance(data, dict):
        return False, ["Profile must be a dictionary/mapping object"]

    name = data.get("name")
    if not name or not isinstance(name, str):
        errors.append("Profile missing required non-empty string 'name'")

    mode = data.get("mode", MODE_DIRECT)
    if mode not in VALID_MODES:
        errors.append(f"Invalid mode '{mode}'. Expected one of: {list(VALID_MODES)}")

    workspace = data.get("workspace", WORKSPACE_INHERIT)
    if workspace not in VALID_WORKSPACES:
        errors.append(f"Invalid workspace '{workspace}'. Expected one of: {list(VALID_WORKSPACES)}")

    roles = data.get("roles")
    runner = data.get("runner")

    if not roles and runner and isinstance(runner, dict):
        # Allow shorthand runner config for direct mode
        roles = {r: dict(runner) for r in SUPPORTED_ROLES}
        data["roles"] = roles

    if not isinstance(roles, dict):
        errors.append("Profile must specify a 'roles' mapping (or 'runner' mapping)")
    else:
        for r_name in SUPPORTED_ROLES:
            r_cfg = roles.get(r_name)
            if r_cfg is None or not isinstance(r_cfg, dict):
                # Allow missing/empty role config in direct and team-native modes
                if mode in (MODE_DIRECT, MODE_TEAM_NATIVE):
                    roles[r_name] = {}
                    continue
                errors.append(f"Missing configuration for required role '{r_name}'")
                continue
            rt = str(r_cfg.get("runtime") or "").strip().lower()
            if not rt:
                if mode not in (MODE_DIRECT, MODE_TEAM_NATIVE):
                    errors.append(f"Role '{r_name}' missing required 'runtime'")
            elif rt not in VALID_RUNTIMES:
                errors.append(f"Role '{r_name}' specifies invalid runtime '{rt}'. Expected one of: {list(VALID_RUNTIMES)}")

    return len(errors) == 0, errors


def is_pipeline_dict(data: Any) -> bool:
    """Return True if data represents a declarative stages pipeline configuration."""
    return isinstance(data, dict) and "stages" in data


def substitute_vars(obj: Any, vars_map: Mapping[str, str]) -> Any:
    """Replace {var} placeholders matching keys in vars_map while leaving all other braces intact.

    Never uses Python str.format(), so JSON literals, shell braces, and JS snippets survive.
    """
    if not vars_map:
        return copy.deepcopy(obj)

    def _sub_str(text: str) -> str:
        if "{" not in text:
            return text
        return _VAR_REF_RE.sub(
            lambda m: str(vars_map[m.group(1)]) if m.group(1) in vars_map else m.group(0),
            text,
        )

    def _walk(node: Any) -> Any:
        if isinstance(node, str):
            return _sub_str(node)
        if isinstance(node, dict):
            return {k: _walk(v) for k, v in node.items()}
        if isinstance(node, list):
            return [_walk(item) for item in node]
        if isinstance(node, tuple):
            return tuple(_walk(item) for item in node)
        return node

    return _walk(obj)


def _normalize_opt_str(value: Any) -> Optional[str]:
    """Return stripped non-empty string or None when unset/blank."""
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned or None


def _normalize_stage_dict(raw_stage: Dict[str, Any], idx: int, defaults: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize a stage entry (run: or agent:) into a flat canonical stage dictionary."""
    stage = copy.deepcopy(raw_stage)
    agent_block = stage.pop("agent", None)
    if isinstance(agent_block, dict):
        merged = copy.deepcopy(agent_block)
        for k, v in stage.items():
            merged[k] = v
        stage = merged

    stage_id = str(stage.get("id") or f"stage-{idx + 1}").strip()
    stage["id"] = stage_id

    raw_interactive = stage.get("interactive")
    if raw_interactive is None:
        raw_interactive = stage.get("allow_needs_input")
    if raw_interactive is None:
        raw_interactive = defaults.get("interactive")
    if raw_interactive is None:
        raw_interactive = defaults.get("allow_needs_input")
    stage["interactive"] = bool(raw_interactive) if raw_interactive is not None else False
    stage.pop("allow_needs_input", None)

    if "run" in stage or str(stage.get("type") or "").strip().lower() == "run":
        stage["kind"] = "run"
        if "run" not in stage and "command" in stage:
            stage["run"] = stage["command"]
        if stage.get("timeout") is None and defaults.get("timeout") is not None:
            stage["timeout"] = defaults.get("timeout")
        if stage.get("working_dir") is None and defaults.get("working_dir") is not None:
            stage["working_dir"] = defaults.get("working_dir")
        return stage

    stage["kind"] = "agent"
    raw_rt = _normalize_opt_str(stage.get("runtime"))
    if raw_rt is None:
        raw_rt = _normalize_opt_str(defaults.get("runtime"))
    stage["runtime"] = raw_rt.lower() if raw_rt else None

    stage_model = _normalize_opt_str(stage.get("model"))
    stage["model"] = stage_model if stage_model is not None else _normalize_opt_str(defaults.get("model"))
    stage_effort = _normalize_opt_str(stage.get("effort"))
    stage["effort"] = stage_effort if stage_effort is not None else _normalize_opt_str(defaults.get("effort"))
    if stage.get("timeout") is None and defaults.get("timeout") is not None:
        stage["timeout"] = defaults.get("timeout")
    if stage.get("working_dir") is None and defaults.get("working_dir") is not None:
        stage["working_dir"] = defaults.get("working_dir")

    default_args = list(defaults.get("args") or []) if isinstance(defaults.get("args"), list) else []
    stage_args = list(stage.get("args") or []) if isinstance(stage.get("args"), list) else []
    stage["args"] = default_args + stage_args

    default_env = list(defaults.get("env_passthrough") or []) if isinstance(defaults.get("env_passthrough"), list) else []
    stage_env = list(stage.get("env_passthrough") or []) if isinstance(stage.get("env_passthrough"), list) else []
    combined_env: List[str] = []
    for item in default_env + stage_env:
        s_item = str(item)
        if s_item not in combined_env:
            combined_env.append(s_item)
    stage["env_passthrough"] = combined_env
    return stage


def validate_pipeline_dict(data: Any) -> Tuple[bool, List[str]]:
    """Validate a declarative stages: pipeline configuration dictionary."""
    errors: List[str] = []
    if not isinstance(data, dict):
        return False, ["Pipeline must be a dictionary/mapping object"]

    if "name" in data and (not isinstance(data["name"], str) or not data["name"].strip()):
        errors.append("Pipeline 'name' must be a non-empty string when provided")

    defaults = data.get("defaults")
    if defaults is not None:
        if not isinstance(defaults, dict):
            errors.append("Pipeline 'defaults' must be a dictionary")
            defaults = {}
        else:
            def_rt = defaults.get("runtime")
            def_rt_norm = str(def_rt).strip().lower() if def_rt is not None else ""
            if def_rt_norm and def_rt_norm not in VALID_RUNTIMES:
                errors.append(
                    f"Pipeline defaults specifies invalid runtime '{def_rt}'. "
                    f"Expected one of: {list(VALID_RUNTIMES)}"
                )
            def_to = defaults.get("timeout")
            if def_to is not None:
                if isinstance(def_to, bool) or not isinstance(def_to, (int, float)) or float(def_to) <= 0:
                    errors.append("Pipeline defaults.timeout must be a positive number")
            for list_field in ("args", "env_passthrough"):
                val = defaults.get(list_field)
                if val is not None and not isinstance(val, list):
                    errors.append(f"Pipeline defaults.{list_field} must be a list")
            for bool_field in ("interactive", "allow_needs_input"):
                bval = defaults.get(bool_field)
                if bval is not None and not isinstance(bval, bool):
                    errors.append(f"Pipeline defaults.{bool_field} must be a boolean")
    else:
        defaults = {}

    stages = data.get("stages")
    if not isinstance(stages, list) or len(stages) == 0:
        errors.append("Pipeline must declare a non-empty list under 'stages'")
        return False, errors

    seen_ids: Set[str] = set()
    for idx, raw_stage in enumerate(stages):
        if not isinstance(raw_stage, dict):
            errors.append(f"Stage at index {idx} must be a dictionary")
            continue

        raw_id = raw_stage.get("id")
        if raw_id is not None and (not isinstance(raw_id, str) or not raw_id.strip()):
            errors.append(f"Stage at index {idx} has invalid empty 'id'")
            stage_id = f"stage-{idx + 1}"
        else:
            stage_id = str(raw_id).strip() if raw_id is not None else f"stage-{idx + 1}"

        if stage_id in seen_ids:
            errors.append(f"Duplicate stage id '{stage_id}' at index {idx}")
        seen_ids.add(stage_id)

        agent_sub = raw_stage.get("agent")
        if agent_sub is not None and not isinstance(agent_sub, dict):
            errors.append(f"Stage '{stage_id}' field 'agent' must be a mapping")
            continue

        stage_type = str(raw_stage.get("type") or "").strip().lower()
        has_run = "run" in raw_stage or stage_type == "run"
        has_agent_keys = bool(
            agent_sub is not None
            or stage_type == "agent"
            or "prompt" in raw_stage
            or "prompt_file" in raw_stage
        )
        if has_run and has_agent_keys:
            errors.append(f"Stage '{stage_id}' cannot specify both 'run' and agent stage fields")
            continue

        if has_run:
            run_cmd = raw_stage.get("run") if "run" in raw_stage else raw_stage.get("command")
            if isinstance(run_cmd, str):
                if not run_cmd.strip():
                    errors.append(f"Stage '{stage_id}' has empty 'run' command")
            elif isinstance(run_cmd, list):
                if not run_cmd or not all(isinstance(t, str) and t.strip() for t in run_cmd):
                    errors.append(f"Stage '{stage_id}' 'run' list must contain non-empty strings")
            else:
                errors.append(f"Stage '{stage_id}' missing valid 'run' command string or list")
        else:
            merged_agent: Dict[str, Any] = {}
            if isinstance(agent_sub, dict):
                merged_agent.update(agent_sub)
            merged_agent.update(raw_stage)

            raw_rt = merged_agent.get("runtime")
            if raw_rt is None or not str(raw_rt).strip():
                raw_rt = defaults.get("runtime")
            rt_norm = str(raw_rt).strip().lower() if raw_rt is not None else ""
            if rt_norm and rt_norm not in VALID_RUNTIMES:
                errors.append(
                    f"Stage '{stage_id}' specifies invalid runtime '{raw_rt}'. Expected one of: {list(VALID_RUNTIMES)}"
                )

            prompt_val = merged_agent.get("prompt")
            prompt_file = merged_agent.get("prompt_file")
            if not (isinstance(prompt_val, str) and prompt_val.strip()) and not (
                isinstance(prompt_file, str) and prompt_file.strip()
            ):
                errors.append(f"Agent stage '{stage_id}' must declare 'prompt' or 'prompt_file'")

            extract_val = merged_agent.get("extract")
            if extract_val is not None:
                if not isinstance(extract_val, str) or extract_val.strip().lower() not in VALID_EXTRACTS:
                    errors.append(
                        f"Stage '{stage_id}' has invalid extract='{extract_val}'. "
                        f"Expected one of: {list(VALID_EXTRACTS)}"
                    )

            for list_field in ("skills", "context_files", "args", "env_passthrough"):
                val = merged_agent.get(list_field)
                if val is not None and (not isinstance(val, list) or not all(isinstance(x, str) for x in val)):
                    errors.append(f"Stage '{stage_id}' field '{list_field}' must be a list of strings")

            if "expect_verdict" in merged_agent and not isinstance(merged_agent["expect_verdict"], bool):
                errors.append(f"Stage '{stage_id}' field 'expect_verdict' must be a boolean")

        validate_cmd = raw_stage.get("validate")
        if validate_cmd is not None:
            if not isinstance(validate_cmd, str) or not validate_cmd.strip():
                errors.append(f"Stage '{stage_id}' field 'validate' must be a non-empty command string")

        timeout_val = raw_stage.get("timeout")
        if timeout_val is not None:
            if isinstance(timeout_val, bool) or not isinstance(timeout_val, (int, float)) or float(timeout_val) <= 0:
                errors.append(f"Stage '{stage_id}' field 'timeout' must be a positive number")

        on_fail = raw_stage.get("on_fail")
        if on_fail is not None:
            if not isinstance(on_fail, str) or not on_fail.strip():
                errors.append(f"Stage '{stage_id}' field 'on_fail' must be a non-empty stage id")
            elif on_fail.strip() not in seen_ids:
                errors.append(
                    f"Stage '{stage_id}' on_fail target '{on_fail}' must reference the current stage "
                    "or an earlier stage id"
                )

        max_retries = raw_stage.get("max_retries")
        if max_retries is not None:
            if isinstance(max_retries, bool) or not isinstance(max_retries, int) or max_retries < 0:
                errors.append(f"Stage '{stage_id}' field 'max_retries' must be a non-negative integer")

        for bool_field in ("interactive", "allow_needs_input"):
            bval = raw_stage.get(bool_field)
            if bval is None and isinstance(agent_sub, dict):
                bval = agent_sub.get(bool_field)
            if bval is not None and not isinstance(bval, bool):
                errors.append(f"Stage '{stage_id}' field '{bool_field}' must be a boolean")

    return len(errors) == 0, errors


def _parse_yaml_or_json(file_path: str) -> Any:
    """Parse a YAML or JSON configuration file."""
    with open(file_path, "r", encoding="utf-8") as f:
        raw = f.read()

    if file_path.endswith((".yaml", ".yml")):
        from . import bootstrap
        ruamel_yaml = bootstrap.require("ruamel.yaml")
        yaml = ruamel_yaml.YAML(typ="safe")
        try:
            return yaml.load(raw)
        except (ruamel_yaml.YAMLError, OSError, ValueError, TypeError, AttributeError) as yaml_exc:
            try:
                return json.loads(raw)
            except (json.JSONDecodeError, ValueError) as json_exc:
                raise ValueError(f"Failed to parse YAML profile '{file_path}': {yaml_exc}") from json_exc
    return json.loads(raw)


def resolve_pipeline_path(config_or_template: str, repo_root: Optional[str] = None) -> str:
    """Resolve a pipeline file path or named template under .along/orchestration/."""
    raw = str(config_or_template or "").strip()
    if not raw:
        raise FileNotFoundError("Pipeline path or template name is empty")

    if os.path.isfile(raw):
        return repo.canonical_path(raw)

    if repo_root:
        rel_candidate = os.path.join(repo_root, raw)
        if os.path.isfile(rel_candidate):
            return repo.canonical_path(rel_candidate)

        pdir = get_profiles_dir(repo_root)
        candidates = [raw]
        canonical = PIPELINE_ALIASES.get(raw)
        if canonical and canonical not in candidates:
            candidates.append(canonical)
        for cand_name in candidates:
            for ext in ("", ".yaml", ".yml", ".json"):
                tpl_candidate = os.path.join(pdir, f"{cand_name}{ext}")
                if os.path.isfile(tpl_candidate):
                    return repo.canonical_path(tpl_candidate)

    raise FileNotFoundError(f"Pipeline configuration not found: '{config_or_template}'")


def _resolve_pipeline_source(
    source: Any,
    repo_root: Optional[str] = None,
) -> Tuple[Dict[str, Any], Optional[str], Optional[str]]:
    """Resolve a pipeline source (dict, filesystem path, repo template, or built-in template)."""
    if isinstance(source, dict):
        return copy.deepcopy(source), None, None

    if not isinstance(source, str):
        raise ValueError(f"Unsupported pipeline source type: {type(source).__name__}")

    raw = str(source or "").strip()
    if not raw:
        raise FileNotFoundError("Pipeline path or template name is empty")

    try:
        config_path = resolve_pipeline_path(raw, repo_root=repo_root)
        parsed = _parse_yaml_or_json(config_path)
        return parsed, config_path, None
    except FileNotFoundError:
        canonical = PIPELINE_ALIASES.get(raw, raw)
        if canonical in BUILTIN_PIPELINES:
            return copy.deepcopy(BUILTIN_PIPELINES[canonical]), None, canonical
        raise


def resolve_pipeline_config(
    source: Any,
    repo_root: Optional[str] = None,
    overrides: Optional[Dict[str, Any]] = None,
    set_vars: Optional[Mapping[str, str]] = None,
) -> Dict[str, Any]:
    """Resolve, .env-interpolate, {var}-substitute, and validate a stages: pipeline config.

    Resolution order for string names:
    1. Direct or repo-relative filesystem path
    2. Repo override under .along/orchestration/<name>.{yaml,yml,json} (including canonical aliases)
    3. Built-in template in BUILTIN_PIPELINES (including PIPELINE_ALIASES)
    """
    data, config_path, builtin_name = _resolve_pipeline_source(source, repo_root=repo_root)

    if not isinstance(data, dict):
        raise ValueError("Pipeline configuration must be a YAML/JSON mapping")

    config_dir = (
        os.path.dirname(config_path)
        if config_path
        else (repo.canonical_path(repo_root) if repo_root else os.getcwd())
    )
    effective_root = repo.canonical_path(repo_root) if repo_root else repo.find_repo_root(config_dir)

    env_map = envcfg.load_env_vars(repo_root=effective_root, extra_dirs=(config_dir,))
    pipeline_source = config_path or builtin_name or "<pipeline>"
    data = envcfg.interpolate_data(
        data,
        env_map,
        preserve_paths=PIPELINE_PRESERVE_PATHS,
        source=pipeline_source,
    )

    vars_map: Dict[str, str] = {
        "workspace": effective_root,
        "config_dir": config_dir,
    }
    raw_var_specs: Dict[str, str] = {}
    raw_vars = data.get("vars")
    if isinstance(raw_vars, dict):
        for k, v in raw_vars.items():
            if v is not None:
                raw_var_specs[str(k)] = str(v)
    if set_vars:
        for k, v in set_vars.items():
            raw_var_specs[str(k)] = envcfg.resolve_env_string(
                str(v),
                env_map,
                key_path=f"vars.{k}",
                source=pipeline_source,
            )
    for k, v in raw_var_specs.items():
        vars_map[k] = v
    for _ in range(5):
        changed = False
        for k, v in raw_var_specs.items():
            resolved_v = substitute_vars(v, vars_map)
            if resolved_v != vars_map.get(k):
                vars_map[k] = resolved_v
                changed = True
        if not changed:
            break

    data = substitute_vars(data, vars_map)

    if config_path and not data.get("name"):
        data["name"] = os.path.splitext(os.path.basename(config_path))[0]
    elif builtin_name and not data.get("name"):
        data["name"] = builtin_name
    elif not data.get("name"):
        data["name"] = "pipeline"

    valid, errors = validate_pipeline_dict(data)
    if not valid:
        label = config_path or data.get("name", "inline")
        raise ValueError(f"Invalid pipeline in '{label}': {'; '.join(errors)}")

    defaults = copy.deepcopy(data.get("defaults") or {})
    norm_def_rt = _normalize_opt_str(defaults.get("runtime"))
    defaults["runtime"] = norm_def_rt.lower() if norm_def_rt else None
    if "model" in defaults:
        defaults["model"] = _normalize_opt_str(defaults.get("model"))
    if "effort" in defaults:
        defaults["effort"] = _normalize_opt_str(defaults.get("effort"))

    top_resolved = service_config.resolve_operational_defaults(
        effective_root,
        cli_overrides=overrides,
    )

    normalized_stages: List[Dict[str, Any]] = []
    for idx, raw_stage in enumerate(data["stages"]):
        stage = _normalize_stage_dict(raw_stage, idx, defaults)
        if stage["kind"] == "agent":
            stage_role = _normalize_opt_str(stage.get("role"))
            stage_resolved = (
                service_config.resolve_operational_defaults(
                    effective_root,
                    role=stage_role,
                    cli_overrides=overrides,
                )
                if stage_role
                else top_resolved
            )
            if stage.get("runtime") is None:
                stage["runtime"] = stage_resolved.runtime
            if stage.get("model") is None and stage.get("runtime") == stage_resolved.runtime:
                stage["model"] = stage_resolved.model
            if stage.get("effort") is None and stage.get("runtime") == stage_resolved.runtime:
                stage["effort"] = stage_resolved.effort
        if overrides:
            if stage["kind"] == "agent":
                if overrides.get("runtime"):
                    stage["runtime"] = str(overrides["runtime"]).strip().lower()
                if overrides.get("model"):
                    stage["model"] = str(overrides["model"]).strip()
                if overrides.get("effort"):
                    stage["effort"] = str(overrides["effort"]).strip()
            if overrides.get("timeout") is not None:
                stage["timeout"] = int(overrides["timeout"])
        normalized_stages.append(stage)

    if defaults.get("runtime") is None:
        defaults["runtime"] = top_resolved.runtime
    if defaults.get("model") is None and defaults.get("runtime") == top_resolved.runtime:
        defaults["model"] = top_resolved.model
    if defaults.get("effort") is None and defaults.get("runtime") == top_resolved.runtime:
        defaults["effort"] = top_resolved.effort
    if overrides:
        if overrides.get("runtime"):
            defaults["runtime"] = str(overrides["runtime"]).strip().lower()
        if overrides.get("model"):
            defaults["model"] = str(overrides["model"]).strip()
        if overrides.get("effort"):
            defaults["effort"] = str(overrides["effort"]).strip()
        if overrides.get("timeout") is not None:
            defaults["timeout"] = int(overrides["timeout"])

    data["defaults"] = defaults
    data["stages"] = normalized_stages
    data["_config_dir"] = config_dir
    data["_config_path"] = config_path
    data["_vars"] = vars_map
    if builtin_name:
        data["_template"] = builtin_name
        data["_source"] = "builtin"
    elif config_path:
        data["_source"] = "file"
    else:
        data["_source"] = "inline"
    return data


def load_pipeline_config(
    source: Any,
    repo_root: Optional[str] = None,
    overrides: Optional[Dict[str, Any]] = None,
    set_vars: Optional[Mapping[str, str]] = None,
) -> Dict[str, Any]:
    """Load, .env-interpolate, {var}-substitute, and validate a stages: pipeline config."""
    return resolve_pipeline_config(
        source=source,
        repo_root=repo_root,
        overrides=overrides,
        set_vars=set_vars,
    )


def load_profile_from_file(file_path: str, repo_root: Optional[str] = None) -> Dict[str, Any]:
    """Parse a profile or pipeline from a YAML or JSON file with .env interpolation."""
    if not os.path.isfile(file_path):
        raise FileNotFoundError(f"Profile file not found: {file_path}")

    data = _parse_yaml_or_json(file_path)
    if not isinstance(data, dict):
        raise ValueError(f"Profile content in '{file_path}' must be a YAML/JSON mapping")

    file_dir = os.path.dirname(os.path.abspath(file_path))
    effective_root = repo_root or repo.find_repo_root(file_dir)
    env_map = envcfg.load_env_vars(repo_root=effective_root, extra_dirs=(file_dir,))
    data = envcfg.interpolate_data(
        data,
        env_map,
        preserve_paths=PIPELINE_PRESERVE_PATHS,
        source=file_path,
    )

    base_name = os.path.splitext(os.path.basename(file_path))[0]
    if "name" not in data:
        data["name"] = base_name

    if is_pipeline_dict(data):
        return load_pipeline_config(file_path, repo_root=effective_root)

    valid, errors = validate_profile_dict(data)
    if not valid:
        raise ValueError(f"Invalid profile in '{file_path}': {'; '.join(errors)}")

    return data


def resolve_orchestration_profile(
    name: Optional[str] = None,
    repo_root: Optional[str] = None,
    overrides: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Resolve an orchestration profile by name from repository files, builtins, or defaults.
    Applies any CLI or execution overrides.
    """
    profile_data: Optional[Dict[str, Any]] = None
    clean_name = str(name).strip() if name else ""

    # Check repository default in along.yaml / config.yaml if name is not explicitly passed
    if not clean_name and repo_root and os.path.isdir(repo_root):
        candidates = [
            os.path.join(repo_root, ".along", "config.yml"),
            os.path.join(repo_root, ".along", "config.yaml"),
            os.path.join(repo_root, ".along", "config.json"),
            os.path.join(repo_root, "along.yaml"),
            os.path.join(repo_root, "along.json"),
        ]
        for cpath in candidates:
            if not os.path.isfile(cpath):
                continue
            try:
                with open(cpath, "r", encoding="utf-8") as f:
                    content = f.read()
                data: Optional[Dict[str, Any]] = None
                if cpath.endswith((".yaml", ".yml")):
                    from . import bootstrap
                    ruamel = bootstrap.require("ruamel.yaml")
                    yaml = ruamel.YAML(typ="safe")
                    data = yaml.load(content)
                else:
                    data = json.loads(content)
                if isinstance(data, dict):
                    env_map = envcfg.load_env_vars(repo_root=repo_root, extra_dirs=(os.path.dirname(cpath),))
                    data = envcfg.interpolate_data(
                        data,
                        env_map,
                        preserve_paths=PIPELINE_PRESERVE_PATHS,
                        source=cpath,
                    )
                    orch = data.get("orchestration") or data.get("orchestrator")
                    if isinstance(orch, str) and orch.strip():
                        clean_name = orch.strip()
                        break
                    elif isinstance(orch, dict):
                        norm_roles: Dict[str, Dict[str, Any]] = {}
                        for r_name in SUPPORTED_ROLES:
                            val = orch.get(r_name)
                            if isinstance(val, str):
                                norm_roles[r_name] = {"runtime": val.strip(), "args": []}
                            elif isinstance(val, dict):
                                r_cfg = dict(val)
                                if "runtime" in r_cfg:
                                    r_cfg["runtime"] = str(r_cfg["runtime"]).strip()
                                if "args" in r_cfg and not isinstance(r_cfg["args"], list):
                                    r_cfg["args"] = [str(r_cfg["args"])]
                                norm_roles[r_name] = r_cfg
                        profile_data = {
                            "name": "config-custom",
                            "mode": MODE_CROSS_RUNTIME,
                            "workspace": WORKSPACE_INHERIT,
                            "roles": norm_roles,
                        }
                        break
            except (ValueError, OSError, KeyError, TypeError):
                continue

    if profile_data is None:
        if not clean_name:
            clean_name = "direct"

        # Search in .along/orchestration/
        if repo_root and os.path.isdir(repo_root):
            pdir = get_profiles_dir(repo_root)
            for ext in (".yaml", ".yml", ".json"):
                candidate = os.path.join(pdir, f"{clean_name}{ext}")
                if os.path.isfile(candidate):
                    profile_data = load_profile_from_file(candidate, repo_root=repo_root)
                    break

        # Search in built-ins
        if profile_data is None:
            if clean_name in BUILTIN_PROFILES:
                profile_data = copy.deepcopy(BUILTIN_PROFILES[clean_name])
            else:
                profile_data = copy.deepcopy(BUILTIN_PROFILES["direct"])
                profile_data["name"] = clean_name

    # Fill unset role runtime/model/effort from operational defaults (before explicit overrides)
    roles_section = profile_data.setdefault("roles", {})
    if isinstance(roles_section, dict):
        for r_name in SUPPORTED_ROLES:
            r_cfg = roles_section.setdefault(r_name, {})
            if not isinstance(r_cfg, dict):
                r_cfg = {}
                roles_section[r_name] = r_cfg
            resolved_role = service_config.resolve_operational_defaults(repo_root, role=r_name)
            if not _normalize_opt_str(r_cfg.get("runtime")):
                r_cfg["runtime"] = resolved_role.runtime
            if not _normalize_opt_str(r_cfg.get("model")) and r_cfg.get("runtime") == resolved_role.runtime:
                if resolved_role.model is not None:
                    r_cfg["model"] = resolved_role.model
            if not _normalize_opt_str(r_cfg.get("effort")) and r_cfg.get("runtime") == resolved_role.runtime:
                if resolved_role.effort is not None:
                    r_cfg["effort"] = resolved_role.effort

    # Apply overrides
    if overrides:
        for r_name in SUPPORTED_ROLES:
            val = overrides.get(r_name)
            if val:
                if isinstance(val, str):
                    profile_data.setdefault("roles", {}).setdefault(r_name, {})["runtime"] = val.strip().lower()
                elif isinstance(val, dict):
                    profile_data.setdefault("roles", {}).setdefault(r_name, {}).update(val)
        if overrides.get("model"):
            model_val = str(overrides["model"]).strip()
            for r_name in SUPPORTED_ROLES:
                profile_data.setdefault("roles", {}).setdefault(r_name, {})["model"] = model_val
        if overrides.get("effort"):
            effort_val = str(overrides["effort"]).strip()
            for r_name in SUPPORTED_ROLES:
                profile_data.setdefault("roles", {}).setdefault(r_name, {})["effort"] = effort_val
        if overrides.get("timeout"):
            try:
                t_val = int(overrides["timeout"])
                profile_data["timeout"] = t_val
                for r_name in SUPPORTED_ROLES:
                    profile_data.setdefault("roles", {}).setdefault(r_name, {})["timeout"] = t_val
            except (ValueError, TypeError):
                pass
        if overrides.get("workspace"):
            ws_val = str(overrides["workspace"]).strip().lower()
            if ws_val in VALID_WORKSPACES:
                profile_data["workspace"] = ws_val
        if overrides.get("mode"):
            mode_val = str(overrides["mode"]).strip().lower()
            if mode_val in VALID_MODES:
                profile_data["mode"] = mode_val
        role_overrides = overrides.get("roles")
        if isinstance(role_overrides, dict):
            for r_name, r_cfg in role_overrides.items():
                if r_name in SUPPORTED_ROLES and isinstance(r_cfg, dict):
                    profile_data.setdefault("roles", {}).setdefault(r_name, {}).update(r_cfg)

    roles_map = profile_data.get("roles")
    if isinstance(roles_map, dict):
        for r_cfg in roles_map.values():
            if isinstance(r_cfg, dict):
                if "model" in r_cfg:
                    r_cfg["model"] = _normalize_opt_str(r_cfg.get("model"))
                if "effort" in r_cfg:
                    r_cfg["effort"] = _normalize_opt_str(r_cfg.get("effort"))

    return profile_data
