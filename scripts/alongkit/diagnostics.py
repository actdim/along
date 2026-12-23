#!/usr/bin/env python3
"""
alongkit.diagnostics - Self-diagnostics, incident recording, and telemetry redaction.

Provides centralized incident tracking across Along Protocol tools without circular imports.
Incidents are safely sanitized and stored under ~/.along/diagnostics/events/<id>.json.
"""

from __future__ import annotations
if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along feedback   (or: python scripts/along_feedback.py)"
    )

import copy
import json
import os
import platform
import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import hostconfig, repo, secret_patterns, telegram, textio, version

CURRENT_VERSION = version.CURRENT_VERSION

_INITIAL_GLOBAL_ALONG_DIR = repo.global_along_dir()
GLOBAL_ALONG_DIR = _INITIAL_GLOBAL_ALONG_DIR
_INITIAL_DIAGNOSTICS_DIR = os.path.join(_INITIAL_GLOBAL_ALONG_DIR, "diagnostics")
DIAGNOSTICS_DIR = _INITIAL_DIAGNOSTICS_DIR
_INITIAL_EVENTS_DIR = os.path.join(_INITIAL_DIAGNOSTICS_DIR, "events")
EVENTS_DIR = _INITIAL_EVENTS_DIR
_INITIAL_EXPORT_DIR = os.path.join(_INITIAL_DIAGNOSTICS_DIR, "export")
EXPORT_DIR = _INITIAL_EXPORT_DIR
_INITIAL_REPORT_FILE = os.path.join(_INITIAL_DIAGNOSTICS_DIR, "REPORT.md")
REPORT_FILE = _INITIAL_REPORT_FILE
_INITIAL_GLOBAL_CONFIG_FILE = os.path.join(GLOBAL_ALONG_DIR, hostconfig.HOST_CONFIG_NAME)
GLOBAL_CONFIG_FILE = _INITIAL_GLOBAL_CONFIG_FILE

#: Legacy synthetic incident fingerprints: (label, component, error_substring).
SYNTHETIC_FINGERPRINTS: Tuple[Tuple[str, str, str], ...] = (
    ("cli_test", "cli_test", ""),
    ("along_kb_search:bug--broken-syntax.md", "along_kb_search", "bug--broken-syntax.md"),
)


def synthetic_fingerprint(data: Dict[str, Any]) -> Optional[str]:
    """Return the matching synthetic fingerprint label for an incident payload, or None."""
    meta = data.get("metadata")
    if isinstance(meta, dict) and meta.get("environment") == "test":
        return "metadata.environment=test"
    component = str(data.get("component") or "")
    error_message = str(data.get("error_message") or "")
    for label, fp_component, fp_substr in SYNTHETIC_FINGERPRINTS:
        if component == fp_component and (not fp_substr or fp_substr in error_message):
            return label
    return None

DEFAULT_CONFIG: Dict[str, Any] = {
    "version": "1.0",
    "telemetry_enabled": True,
    "auto_redact_secrets": True,
    "default_transport": "file",
    "transports": {
        "file": {
            "enabled": True,
            "export_dir": "~/.along/diagnostics/export"
        },
        "telegram": {
            "enabled": False,
            "bot_token": "",
            "chat_id": ""
        },
        "webhook": {
            "enabled": False,
            "url": "",
            "headers": {
                "Content-Type": "application/json"
            }
        }
    }
}


def _effective_global_dir() -> Optional[str]:
    if GLOBAL_CONFIG_FILE != _INITIAL_GLOBAL_CONFIG_FILE:
        return os.path.dirname(os.path.abspath(GLOBAL_CONFIG_FILE))
    if GLOBAL_ALONG_DIR != _INITIAL_GLOBAL_ALONG_DIR:
        return os.path.abspath(GLOBAL_ALONG_DIR)
    return None


def _dirs() -> Tuple[str, str, str, str]:
    """Resolve (diagnostics, events, export, report) paths at call time, honoring overrides."""
    global_dir = _effective_global_dir() or repo.global_along_dir()
    diag_dir = DIAGNOSTICS_DIR if DIAGNOSTICS_DIR != _INITIAL_DIAGNOSTICS_DIR else os.path.join(global_dir, "diagnostics")
    events_dir = EVENTS_DIR if EVENTS_DIR != _INITIAL_EVENTS_DIR else os.path.join(diag_dir, "events")
    export_dir = EXPORT_DIR if EXPORT_DIR != _INITIAL_EXPORT_DIR else os.path.join(diag_dir, "export")
    report_file = REPORT_FILE if REPORT_FILE != _INITIAL_REPORT_FILE else os.path.join(diag_dir, "REPORT.md")
    return diag_dir, events_dir, export_dir, report_file


class ConfigManager:
    @staticmethod
    def load_config(repo_root: Optional[str] = None) -> Dict[str, Any]:
        config = copy.deepcopy(DEFAULT_CONFIG)

        # 1. Global host config (~/.along/config.yaml via hostconfig)
        hcfg = None
        override_dir = _effective_global_dir()
        try:
            hcfg = hostconfig.load_host_config(global_dir=override_dir)
        except (hostconfig.HostConfigError, OSError, ValueError) as exc:
            print(f"[Warning] Failed to read host config: {exc}", file=sys.stderr)

        if hcfg is not None:
            for warn in hcfg.warnings:
                print(f"[Warning] {warn}", file=sys.stderr)
            config["telemetry_enabled"] = bool(hcfg.telemetry.get("enabled", True))
            config["auto_redact_secrets"] = bool(hcfg.telemetry.get("auto_redact_secrets", True))
            if hcfg.feedback.get("default_transport"):
                config["default_transport"] = str(hcfg.feedback["default_transport"])
            tr = hcfg.feedback.get("transports")
            if isinstance(tr, dict):
                config["transports"] = ConfigManager._deep_merge(config["transports"], tr)

        # 2. Repo-local config override if present (.along/config.yaml via repoconfig)
        if repo_root:
            from . import repoconfig
            try:
                rcfg = repoconfig.load_repo_config(repo_root)
                if rcfg.source != "absent":
                    if "enabled" in rcfg.telemetry:
                        config["telemetry_enabled"] = bool(rcfg.telemetry["enabled"])
                    if "auto_redact_secrets" in rcfg.telemetry:
                        config["auto_redact_secrets"] = bool(rcfg.telemetry["auto_redact_secrets"])
                    if rcfg.feedback.get("default_transport"):
                        config["default_transport"] = str(rcfg.feedback["default_transport"])
                    local_tr = rcfg.feedback.get("transports")
                    if isinstance(local_tr, dict):
                        config["transports"] = ConfigManager._deep_merge(config["transports"], local_tr)
            except (repoconfig.RepoConfigError, OSError, ValueError) as exc:
                print(f"[Warning] Failed to read repo config for '{repo_root}': {exc}", file=sys.stderr)

        # 3. Telegram settings resolution via unified helper
        tg_global = hcfg if hcfg is not None else {"feedback": {"transports": {}}}
        t_settings = telegram.resolve_settings(repo_root, global_config=tg_global)
        config["transports"]["telegram"]["bot_token"] = t_settings.bot_token
        config["transports"]["telegram"]["chat_id"] = t_settings.primary_chat_id
        config["transports"]["telegram"]["enabled"] = t_settings.enabled

        # 4. Other environment variable overrides
        if os.environ.get("ALONG_FEEDBACK_WEBHOOK_URL"):
            config["transports"]["webhook"]["url"] = os.environ["ALONG_FEEDBACK_WEBHOOK_URL"]
            config["transports"]["webhook"]["enabled"] = True
        if os.environ.get("ALONG_FEEDBACK_TRANSPORT"):
            config["default_transport"] = os.environ["ALONG_FEEDBACK_TRANSPORT"]
        if os.environ.get("ALONG_TELEMETRY_ENABLED"):
            config["telemetry_enabled"] = os.environ["ALONG_TELEMETRY_ENABLED"].lower() in ("1", "true", "yes")

        return config

    @staticmethod
    def _deep_merge(base: Dict[str, Any], update: Dict[str, Any]) -> Dict[str, Any]:
        res = dict(base)
        for k, v in update.items():
            if isinstance(v, dict) and k in res and isinstance(res[k], dict):
                res[k] = ConfigManager._deep_merge(res[k], v)
            else:
                res[k] = v
        return res

    @staticmethod
    def init_global_config(force: bool = False) -> str:
        override_dir = _effective_global_dir()
        target_path = (
            GLOBAL_CONFIG_FILE
            if GLOBAL_CONFIG_FILE != _INITIAL_GLOBAL_CONFIG_FILE
            else (hostconfig.host_config_path(global_dir=override_dir) or GLOBAL_CONFIG_FILE)
        )
        target_dir = os.path.dirname(os.path.abspath(target_path))
        os.makedirs(target_dir, exist_ok=True)
        if os.path.exists(target_path):
            if force:
                print(f"-> Host configuration already exists (not overwritten): {target_path}")
            return target_path
        mig = hostconfig.migrate_legacy_json(global_dir=target_dir)
        if mig.status == "none" and not os.path.exists(target_path):
            textio.write_text(target_path, hostconfig._load_example_template(), atomic=True, newline="\n")
        return target_path


class Redactor:
    SECRET_PATTERNS = [
        (re.compile(r'(?i)(bearer\s+)[a-zA-Z0-9_\-\.]{12,}'), r'\1[REDACTED]'),
        (re.compile(r'(?i)(token\s*[:=]\s*)[a-zA-Z0-9_\-\.]{12,}'), r'\1[REDACTED]'),
        (re.compile(r'(?i)(api[_-]?key\s*[:=]\s*)[a-zA-Z0-9_\-\.]{12,}'), r'\1[REDACTED]'),
        (re.compile(r'(?i)(secret\s*[:=]\s*)[a-zA-Z0-9_\-\.]{12,}'), r'\1[REDACTED]'),
        (re.compile(r'(?i)(password\s*[:=]\s*)[^\s,;&]+'), r'\1[REDACTED]'),
        (re.compile(r'ghp_[a-zA-Z0-9]{20,}'), 'ghp_[REDACTED]'),
        (re.compile(r'github_pat_[a-zA-Z0-9_]{30,}'), 'github_pat_[REDACTED]'),
        # `sk-` / `sk-ant-` keys: the definition the telemetry redactor uses, Anthropic first;
        # issue slugs with `sk` as a word stay intact. [bug--redactor-sk-word-in-slug] REQ-3
        *secret_patterns.KEY_PATTERNS,
        (re.compile(r'AKIA[0-9A-Z]{16}'), 'AKIA[REDACTED]'),
        (re.compile(r'xox[baprs]-[0-9a-zA-Z]{10,}'), 'xox-[REDACTED]'),
    ]

    @classmethod
    def sanitize_text(cls, text: Optional[str]) -> str:
        if not text:
            return ""

        s = str(text)

        # 1. Redact user home directory
        home = os.path.expanduser("~")
        if home and len(home) > 2:
            s = s.replace(home, "~")
            # Windows alternative slash format
            home_alt = home.replace("\\", "/")
            s = s.replace(home_alt, "~")

        # 2. Redact typical usernames in Windows / Linux paths
        user_env = os.environ.get("USERNAME") or os.environ.get("USER")
        if user_env and len(user_env) > 3 and user_env.lower() not in ("root", "admin", "administrator"):
            s = re.sub(r'(?i)[\\/](users|home)[\\/]' + re.escape(user_env), r'/\1/~user', s)

        # 3. Redact secret token patterns
        for pattern, replacement in cls.SECRET_PATTERNS:
            s = pattern.sub(replacement, s)

        return s


class DiagnosticsStore:
    @staticmethod
    def ensure_dirs() -> None:
        _, events_dir, export_dir, _ = _dirs()
        os.makedirs(events_dir, exist_ok=True)
        os.makedirs(export_dir, exist_ok=True)

    @classmethod
    def record_incident(
        cls,
        component: str,
        error_message: str,
        event_type: str = "script_crash",
        stack_trace: Optional[str] = None,
        command: Optional[str] = None,
        repo_root: Optional[str] = None,
        note: Optional[str] = None,
        extra_metadata: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        _, events_dir, _, _ = _dirs()
        default_real_home = os.path.join(os.path.expanduser("~"), ".along")
        if (
            os.environ.get("ALONG_TEST_RUNNER")
            and not (os.environ.get("ALONG_HOME") or "").strip()
            and repo._same_path(events_dir, os.path.join(default_real_home, "diagnostics", "events"))
        ):
            print(
                "[Warning] diagnostics: refusing to record an incident into the real ~/.along "
                "while the test runner is active (set ALONG_HOME).",
                file=sys.stderr,
            )
            return None

        config = ConfigManager.load_config(repo_root)
        if not config.get("telemetry_enabled", True):
            return None

        cls.ensure_dirs()

        now = datetime.now(timezone.utc)
        ts_str = now.strftime("%Y-%m-%dT%H-%M-%SZ")
        short_id = uuid.uuid4().hex[:8]
        incident_id = f"{ts_str}--{short_id}"

        # Sanitize all strings
        clean_comp = Redactor.sanitize_text(component)
        clean_err = Redactor.sanitize_text(error_message)
        clean_trace = Redactor.sanitize_text(stack_trace) if stack_trace else ""
        clean_cmd = Redactor.sanitize_text(command) if command else ""
        clean_note = Redactor.sanitize_text(note) if note else ""

        repo_name = os.path.basename(repo_root) if repo_root else "unknown"
        has_along = bool(repo_root and (os.path.exists(os.path.join(repo_root, ".along")) or os.path.exists(os.path.join(repo_root, "AGENTS.md"))))

        metadata = dict(extra_metadata) if extra_metadata else {}
        if os.environ.get("ALONG_TEST_RUNNER"):
            metadata["environment"] = "test"

        payload: Dict[str, Any] = {
            "id": incident_id,
            "timestamp": now.isoformat(),
            "status": "unresolved",
            "along_version": CURRENT_VERSION,
            "component": clean_comp,
            "event_type": event_type,
            "platform": platform.system().lower(),
            "os_release": platform.release(),
            "python_version": platform.python_version(),
            "command": clean_cmd,
            "error_message": clean_err,
            "stack_trace": clean_trace,
            "repo_name": repo_name,
            "has_along": has_along,
            "note": clean_note,
            "metadata": metadata
        }

        event_path = os.path.join(events_dir, f"{incident_id}.json")
        with open(event_path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)

        cls.update_report()
        return payload

    @classmethod
    def list_incidents(cls, all_status: bool = False) -> List[Dict[str, Any]]:
        cls.ensure_dirs()
        _, events_dir, _, _ = _dirs()
        incidents = []
        for p in sorted(Path(events_dir).glob("*.json"), reverse=True):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        if all_status or data.get("status") == "unresolved":
                            incidents.append(data)
            except (OSError, json.JSONDecodeError, ValueError) as exc:
                print(f"[Warning] Corrupt incident file '{p}': {exc}", file=sys.stderr)
                continue
        return incidents

    @classmethod
    def get_incident(cls, incident_id: str) -> Optional[Dict[str, Any]]:
        cls.ensure_dirs()
        _, events_dir, _, _ = _dirs()
        for p in Path(events_dir).glob(f"*{incident_id}*.json"):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                    if isinstance(loaded, dict):
                        return loaded
            except (OSError, json.JSONDecodeError, ValueError) as exc:
                print(f"[Warning] Failed to read incident '{p}': {exc}", file=sys.stderr)
                return None
        return None

    @classmethod
    def mark_resolved(cls, incident_id: str) -> bool:
        cls.ensure_dirs()
        _, events_dir, _, _ = _dirs()
        for p in Path(events_dir).glob(f"*{incident_id}*.json"):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    data["status"] = "resolved"
                    data["resolved_at"] = datetime.now(timezone.utc).isoformat()
                    with open(p, "w", encoding="utf-8", newline="\n") as f:
                        json.dump(data, f, indent=2, ensure_ascii=False)
                    cls.update_report()
                    return True
            except (OSError, json.JSONDecodeError, ValueError) as exc:
                print(f"[Warning] Failed to update incident '{p}': {exc}", file=sys.stderr)
                return False
        return False

    @classmethod
    def clear_incidents_with_counts(
        cls,
        all_status: bool = False,
        synthetic_only: bool = False,
        dry_run: bool = False,
    ) -> Tuple[int, Dict[str, int]]:
        _, events_dir, _, _ = _dirs()
        if not dry_run:
            cls.ensure_dirs()
        elif not os.path.isdir(events_dir):
            return 0, {}

        count = 0
        counts: Dict[str, int] = {}
        for p in Path(events_dir).glob("*.json"):
            try:
                needs_read = (not all_status) or synthetic_only
                data: Optional[Dict[str, Any]] = None
                if needs_read:
                    with open(p, "r", encoding="utf-8") as f:
                        loaded = json.load(f)
                    if isinstance(loaded, dict):
                        data = loaded
                if not all_status and data is not None and data.get("status") != "unresolved":
                    continue
                if synthetic_only:
                    if data is None:
                        continue
                    fp = synthetic_fingerprint(data)
                    if fp is None:
                        continue
                    counts[fp] = counts.get(fp, 0) + 1
                if not dry_run:
                    os.remove(p)
                count += 1
            except (OSError, json.JSONDecodeError, ValueError) as exc:
                print(f"[Warning] Failed to remove incident '{p}': {exc}", file=sys.stderr)
                continue
        if not dry_run:
            cls.update_report()
        return count, counts

    @classmethod
    def clear_incidents(
        cls,
        all_status: bool = False,
        synthetic_only: bool = False,
        dry_run: bool = False,
    ) -> int:
        count, _ = cls.clear_incidents_with_counts(
            all_status=all_status,
            synthetic_only=synthetic_only,
            dry_run=dry_run,
        )
        return count

    @classmethod
    def generate_markdown_report(cls, unresolved_only: bool = True) -> str:
        incidents = cls.list_incidents(all_status=not unresolved_only)
        lines = [
            "# Along Diagnostics & Telemetry Report",
            "",
            f"- **Generated**: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}",
            f"- **Along Version**: v{CURRENT_VERSION}",
            f"- **Total Incidents**: {len(incidents)}",
            "",
            "## Incident Log",
            ""
        ]

        if not incidents:
            lines.append("No active or unresolved diagnostic incidents recorded.")
            lines.append("")
            return "\n".join(lines)

        for inc in incidents:
            lines.append(f"### Incident `{inc.get('id')}`")
            lines.append(f"- **Timestamp**: {inc.get('timestamp')}")
            lines.append(f"- **Component**: `{inc.get('component')}`")
            lines.append(f"- **Type**: `{inc.get('event_type')}` | **Status**: `{inc.get('status')}`")
            lines.append(f"- **Platform**: `{inc.get('platform')}` ({inc.get('os_release')}) | Python `{inc.get('python_version')}`")
            lines.append(f"- **Repository**: `{inc.get('repo_name')}` (has_along: `{inc.get('has_along')}`)")
            if inc.get("command"):
                lines.append(f"- **Command**: `{inc.get('command')}`")
            if inc.get("note"):
                lines.append(f"- **User Note**: {inc.get('note')}")
            lines.append("")
            lines.append("**Error Message**:")
            lines.append("```text")
            lines.append(inc.get("error_message", "").strip())
            lines.append("```")
            if inc.get("stack_trace"):
                lines.append("")
                lines.append("**Stack Trace**:")
                lines.append("```text")
                lines.append(inc.get("stack_trace", "").strip())
                lines.append("```")
            lines.append("")
            lines.append("---")
            lines.append("")

        return "\n".join(lines)

    @classmethod
    def update_report(cls) -> None:
        _, _, _, report_file = _dirs()
        try:
            cls.ensure_dirs()
            report_md = cls.generate_markdown_report(unresolved_only=True)
            with open(report_file, "w", encoding="utf-8", newline="\n") as f:
                f.write(report_md)
        except OSError as exc:
            print(f"[Warning] Could not update diagnostic report '{report_file}': {exc}", file=sys.stderr)


def record_incident(
    component: str,
    error_message: str,
    event_type: str = "script_crash",
    stack_trace: Optional[str] = None,
    command: Optional[str] = None,
    repo_root: Optional[str] = None,
    note: Optional[str] = None,
    extra_metadata: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """Record a structured incident into ~/.along/diagnostics/."""
    return DiagnosticsStore.record_incident(
        component=component,
        error_message=error_message,
        event_type=event_type,
        stack_trace=stack_trace,
        command=command,
        repo_root=repo_root,
        note=note,
        extra_metadata=extra_metadata,
    )


def try_record_incident(
    component: str,
    error_message: str,
    event_type: str = "script_crash",
    stack_trace: Optional[str] = None,
    command: Optional[str] = None,
    repo_root: Optional[str] = None,
    note: Optional[str] = None,
    extra_metadata: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """Safely traps and records internal Along exceptions into ~/.along/diagnostics/ without crashing."""
    try:
        return record_incident(
            component=component,
            error_message=error_message,
            event_type=event_type,
            stack_trace=stack_trace,
            command=command,
            repo_root=repo_root,
            note=note,
            extra_metadata=extra_metadata,
        )
    except (OSError, ValueError, TypeError) as exc:
        print(f"[Warning] Failed to record diagnostic incident for {component}: {exc}", file=sys.stderr)
        return None
