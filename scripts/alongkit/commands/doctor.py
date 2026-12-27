#!/usr/bin/env python3
"""
alongkit.commands.doctor - Diagnostic validation of repository structure, runtime and entities.
[debt--split-along-exec-and-entities]
"""

from __future__ import annotations
if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: python .along/scripts/test.py"
    )

import json
import os
import re
import shutil
import sys
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from .. import entities, frontmatter, lifecycle, proc, repo, session, textio

DOCTOR_GIT_TIMEOUT = 5.0


def _doctor_git_timeout() -> float:
    """Read ALONG_DOCTOR_GIT_TIMEOUT (seconds), clamped to [0.1, 60.0]."""
    raw = os.environ.get("ALONG_DOCTOR_GIT_TIMEOUT", "").strip()
    if not raw:
        return DOCTOR_GIT_TIMEOUT
    try:
        value = float(raw)
    except ValueError:
        return DOCTOR_GIT_TIMEOUT
    if value != value:  # NaN
        return DOCTOR_GIT_TIMEOUT
    return max(0.1, min(60.0, value))


def _doctor_git_budget_report(warnings: int) -> int:
    """Print the git subprocess budget section and return updated warning count."""
    budget = proc.active_git_budget()
    if budget is None:
        return warnings
    limit_label = f"{budget.timeout:g}s"
    print("\n--- Git subprocesses ---")
    if not budget.failures:
        print(f"[OK] All git subprocesses finished within {limit_label}.")
        return warnings
    skipped_count = 0
    for item in budget.failures:
        kind = item.get("kind")
        if kind == "timeout":
            cwd = item.get("cwd") or ""
            cwd_part = f" in {cwd}" if cwd else ""
            print(
                f"[WARN] {item.get('cmd', 'git')}{cwd_part} timed out after {limit_label}; "
                "result skipped. Override with ALONG_DOCTOR_GIT_TIMEOUT."
            )
            warnings += 1
        elif kind == "dubious-ownership":
            path = item.get("path") or item.get("cwd") or "<unknown>"
            print(
                f"[WARN] git refused '{path}': detected dubious ownership. "
                f"Fix the owner, or run: git config --global --add safe.directory '{path}'"
            )
            warnings += 1
        elif kind == "skipped":
            skipped_count += 1
    if skipped_count:
        print(
            f"[WARN] Skipped {skipped_count} additional git subprocess(es) after "
            f"{budget.max_timeouts} timeout(s) (budget exhausted; override with ALONG_DOCTOR_GIT_TIMEOUT)."
        )
        warnings += 1
    return warnings


def _doctor_runtime_checks(repo_root: str, errors: int, warnings: int, *, fix: bool = False) -> Tuple[int, int]:
    """Runtime section of along doctor: who runs, what is enforced, environment hazards."""
    from alongkit import runtime

    agent = entities.detect_agent()
    report = runtime.runtime_report(repo_root, agent)
    print(f"\n--- Runtime: {agent} ---")
    probes = runtime.probe_registered_hooks(repo_root)
    failed_probes = [p for p in probes if p["ok"] is False]
    passed = sorted({p["runtime"] for p in probes if p["ok"]})
    hook_name = runtime.HOOK_RUNTIME_NAMES.get(agent, agent)
    gates_off = (report["enforcement"] == runtime.MECHANICAL
                 and hook_name not in passed
                 and any(p["runtime"] == hook_name for p in failed_probes))
    if gates_off:
        print(f"[FAIL] Gate enforcement: none. Along hooks are registered for {agent}, "
              "but a test call did not reach the gates (see below).")
    else:
        tag = "[OK]" if report["enforcement"] == runtime.MECHANICAL else "[WARN]"
        print(f"{tag} Gate enforcement: {report['enforcement']}. {report['explanation']}")
    if passed:
        print(f"[OK] Hook probe ({', '.join(passed)}): a test write from a subfolder is denied.")
    for probe in failed_probes:
        print(f"[FAIL] Hook probe ({probe['runtime']}, {probe['source']}): a test write from a "
              f"subfolder did not reach the gates: {probe['reason']}")
        errors += 1
    for probe in probes:
        if probe["ok"] is None:
            print(f"[WARN] Hook probe ({probe['runtime']}, {probe['source']}): not called: {probe['reason']}.")
            warnings += 1
    if agent == "opencode":
        oc_audit = runtime.opencode_plugin_audit(repo_root)
        if oc_audit["duplicate_paths"]:
            print(f"[WARN] Duplicate OpenCode along-gates plugin copies detected: {', '.join(oc_audit['duplicate_paths'])}")
            warnings += 1
        if oc_audit["stale_paths"]:
            print(f"[WARN] Stale OpenCode along-gates plugin copy differs from template: {', '.join(oc_audit['stale_paths'])}")
            warnings += 1

    from alongkit.hooks import config as hook_config
    for broken in (report.get("hook_command_audits") or []):
        print(
            f"[FAIL] {broken['runtime']} hook ({broken['event']}) in {broken['manifest_path']} "
            f"points to missing or invalid script '{broken['missing_script']}'. "
            f"Run '{broken['remediation']}'."
        )
        errors += 1

    for cx_audit in (report.get("codex_hook_audits") or []):
        path = cx_audit["path"]
        remediation = cx_audit["remediation"]
        if cx_audit.get("flat_entries"):
            evs = ", ".join(cx_audit["flat_entries"])
            print(
                f"[FAIL] codex hooks in {path} use flat schema ignored by Codex (events: {evs}). "
                f"Run '{remediation}'."
            )
            errors += 1
        if cx_audit.get("wrong_runtime"):
            details = ", ".join(f"{w['event']}=--runtime {w['runtime']}" for w in cx_audit["wrong_runtime"])
            print(
                f"[FAIL] codex hooks in {path} call non-codex runtime ({details}). "
                f"Run '{remediation}'."
            )
            errors += 1
        if cx_audit.get("root_level_events"):
            evs = ", ".join(cx_audit["root_level_events"])
            print(
                f"[FAIL] codex hooks in {path} place events at top level instead of under 'hooks' ({evs}). "
                f"Run '{remediation}'."
            )
            errors += 1
        if cx_audit.get("missing_events"):
            evs = ", ".join(cx_audit["missing_events"])
            print(
                f"[FAIL] codex hooks in {path} are missing required Codex hook event(s) ({evs}). "
                f"Run '{remediation}'."
            )
            errors += 1
        if cx_audit.get("untrusted_local"):
            print(
                f"[WARN] Local .codex/hooks.json at {path} is untrusted in ~/.codex/config.toml; "
                "Codex skips local hooks until trusted (prefer global ~/.codex/hooks.json)."
            )
            warnings += 1

    manifest_audits = report.get("manifest_audits") or []
    cursor_manifest_present = False
    for audit in manifest_audits:
        if audit.get("runtime") == "cursor":
            cursor_manifest_present = True
        if audit.get("explicit_missing_matcher"):
            print(f"[WARN] {audit['runtime']} hook manifest at {audit['path']} has no preToolUse matcher. "
                  f"Run '{audit['remediation']}'.")
            warnings += 1
        elif audit.get("missing_tools"):
            missing = audit["missing_tools"]
            sample = ", ".join(missing[:6]) + ("..." if len(missing) > 6 else "")
            print(f"[WARN] {audit['runtime']} hook matcher in {audit['path']} excludes {len(missing)} "
                  f"runtime gate tool(s) ({sample}). Run '{audit['remediation']}'.")
            warnings += 1
        elif audit.get("unmatched_aliases"):
            aliases = audit["unmatched_aliases"]
            sample = ", ".join(aliases[:6]) + ("..." if len(aliases) > 6 else "")
            print(f"[WARN] {audit['runtime']} hook matcher in {audit['path']} excludes {len(aliases)} "
                  f"runtime tool alias(es) ({sample}). Run '{audit['remediation']}'.")
            warnings += 1

    narrowing = report.get("narrowing") or (
        hook_config.get_runtime_hook_narrowing("cursor") if cursor_manifest_present else None
    )
    if narrowing:
        narrow_rt = "cursor" if (cursor_manifest_present and not report.get("narrowing")) else agent
        unexpressible = ", ".join(narrowing.get("unexpressible_tools") or ())
        print(f"[WARN] Runtime hook narrowing ({narrow_rt}): unexpressible tools [{unexpressible}]. "
              f"{narrowing.get('notes', '')}")
        warnings += 1

    if report["enforcement"] != runtime.MECHANICAL:
        warnings += 1
    else:
        beat = runtime.last_heartbeat(repo_root, agent)
        if beat:
            is_stale = False
            age_desc = ""
            try:
                from datetime import timezone
                ts_str = beat.replace("Z", "+00:00")
                beat_dt = datetime.fromisoformat(ts_str)
                now_dt = datetime.now(timezone.utc) if beat_dt.tzinfo else datetime.now()
                delta_sec = (now_dt - beat_dt).total_seconds()
                hours = delta_sec / 3600.0
                if hours >= 24:
                    is_stale = True
                    age_desc = f"{int(hours)}h ago"
                elif hours >= 1:
                    age_desc = f"{int(hours)}h ago"
                else:
                    age_desc = f"{int(delta_sec / 60)}m ago"
            except (ValueError, TypeError):
                pass

            if is_stale:
                print(f"[WARN] Stale {agent} hook heartbeat ({beat}, {age_desc}). "
                      "If this session already used tools, the runtime is not currently loading the hooks.")
                warnings += 1
            else:
                extra = f" ({age_desc})" if age_desc else ""
                print(f"[OK] Last {agent} hook run in this repository: {beat}{extra}.")
        else:
            print(f"[WARN] No {agent} hook run recorded in this repository yet "
                  "(.along/diagnostics/hook_heartbeat.json). If this session already used tools, "
                  "the runtime is not loading the hooks; restart it or check its hook settings.")
            warnings += 1

    if report["python_supported"]:
        print(f"[OK] Python {report['python']} is supported (>= 3.11).")
    else:
        print(f"[FAIL] Python {report['python']} is below the supported minimum 3.11.")
        errors += 1

    if report["stale_index_lock"]:
        print("[WARN] .git/index.lock exists: git writes will fail. If no git process is running, the "
              "folder likely forbids deletes (Claude Cowork without delete permission): grant delete "
              "permission for the folder, then remove the lock.")
        warnings += 1

    symlinks = proc.git(["config", "--get", "core.symlinks"], cwd=repo_root)
    core_symlinks = symlinks.stdout.strip() if symlinks.ok else None
    if runtime.is_cross_os_mount(repo_root, fs_type=report["fs_type"], core_symlinks=core_symlinks):
        fs = report["fs_type"] or "unknown fs"
        print(f"[WARN] Repository is on a cross-OS or VM-mounted filesystem ({fs}, core.symlinks="
              f"{core_symlinks or 'unset'}): do not run 'along worktree' from this environment.")
        warnings += 1

    from alongkit import hostconfig, service_config
    errors, warnings = _doctor_host_config_checks(errors, warnings)
    errors, warnings = _doctor_repo_config_checks(repo_root, errors, warnings, fix=fix)
    errors = _doctor_legacy_env_refs_checks(repo_root, errors)

    print("\n--- Execution runtime ---")
    try:
        op = service_config.resolve_operational_defaults(repo_root)
    except hostconfig.HostConfigError:
        print("[WARN] Execution runtime skipped: host config ~/.along/config.yaml has errors above.")
        return errors, warnings + 1
    if not op.runtime:
        print(
            "[WARN] Execution runtime: unset (source: unset). "
            "Configure one with: along config set --runtime <name> [--scope repo|host] "
            "(read-only Dashboard/KB/git commands work without one)."
        )
        warnings += 1
    else:
        model_desc = f"{op.model} (source: {op.model_source})" if op.model else "unset"
        effort_desc = f"{op.effort} (source: {op.effort_source})" if op.effort else "unset"
        if op.binary:
            print(
                f"[OK] Execution runtime: {op.runtime} "
                f"(source: {op.runtime_source}, binary: {op.binary})."
            )
        else:
            print(
                f"[WARN] Execution runtime: {op.runtime} (source: {op.runtime_source}), "
                "but CLI binary was not found on PATH. Install it or run: "
                "along config set --runtime <name> [--scope repo|host]."
            )
            warnings += 1
        print(f"     Model: {model_desc} | Effort: {effort_desc}")

    return errors, warnings


def _doctor_host_config_checks(errors: int, warnings: int) -> Tuple[int, int]:
    """Validate `~/.along/config.yaml`, secret boundaries, and legacy file migration warnings."""
    from alongkit import hostconfig, service_config

    print("\n--- Host Configuration ---")
    gdir = service_config.resolve_global_dir()
    if not gdir:
        print("[WARN] Host configuration directory is unset (ALONG_HOME / HOME missing).")
        return errors, warnings + 1

    yaml_target = os.path.join(gdir, hostconfig.HOST_CONFIG_NAME)
    for legacy_svc in ("service.yaml", "service.yml", "service.json"):
        svc_path = os.path.join(gdir, legacy_svc)
        if os.path.isfile(svc_path):
            print(
                f"[WARN] Legacy '{svc_path}' is ignored (service.yaml support removed); "
                f"move its keys under 'service:' / 'repos:' in '{yaml_target}' and remove '{svc_path}'."
            )
            warnings += 1

    mig = hostconfig.migrate_legacy_json(global_dir=gdir)
    for rk in mig.rewritten_keys:
        print(f"[INFO] Migrated legacy env ref in '{mig.yaml_path}': {rk}")

    seen_warnings: set[str] = set()
    for warn in mig.warnings:
        if warn not in seen_warnings:
            seen_warnings.add(warn)
            print(f"[WARN] {warn}")
            warnings += 1

    try:
        hcfg = hostconfig.load_host_config(global_dir=gdir, migrate=False)
    except hostconfig.HostConfigError as exc:
        print(f"[FAIL] {exc}")
        return errors + 1, warnings

    src_label = "absent (using defaults)" if hcfg.source == "absent" else hcfg.source
    print(f"[OK] Host config: {hcfg.path} (source: {src_label}).")

    for warn in hcfg.warnings:
        if warn not in seen_warnings:
            seen_warnings.add(warn)
            print(f"[WARN] {warn}")
            warnings += 1

    legacy_block = hcfg.raw.get("legacy")
    if isinstance(legacy_block, dict) and legacy_block:
        legacy_keys = ", ".join(sorted(str(k) for k in legacy_block.keys()))
        print(f"[WARN] Unmapped legacy keys in '{hcfg.path}' under 'legacy:': {legacy_keys}.")
        warnings += 1

    for val_err in hostconfig.validate_host_config(hcfg.raw):
        print(f"[FAIL] Host config validation: {val_err}")
        errors += 1

    return errors, warnings


def _doctor_repo_config_checks(
    repo_root: str,
    errors: int,
    warnings: int,
    *,
    fix: bool = False,
) -> Tuple[int, int]:
    """Validate `.along/config.yaml`, security boundaries, `.along/.env` safety, and legacy repo files."""
    from alongkit import repoconfig, yamlcfg

    print("\n--- Repository Configuration ---")
    along_dir = os.path.join(repo_root, ".along")
    if fix and os.path.isdir(along_dir):
        try:
            mig = repoconfig.migrate_repo_config(repo_root)
            print(f"[INFO] Repo config migration status: {mig.status}" + (f" ({mig.yaml_path})" if mig.yaml_path else ""))
            for mv in mig.moved_env_vars:
                print(f"[INFO] Moved secret env var to .along/.env: {mv}")
            for warn in mig.warnings:
                print(f"[WARN] {warn}")
                warnings += 1
        except repoconfig.RepoConfigError as exc:
            print(f"[FAIL] Repo config migration failed: {exc}")
            errors += 1

    env_safe, env_reason = yamlcfg.check_env_git_safety(repo_root)
    if not env_safe:
        print(f"[FAIL] {env_reason}")
        errors += 1

    try:
        rcfg = repoconfig.load_repo_config(repo_root)
    except repoconfig.RepoConfigError as exc:
        print(f"[FAIL] {exc}")
        return errors + 1, warnings

    if rcfg.source == "absent":
        print(f"[OK] Repo config: {rcfg.path} (source: absent).")
        return errors, warnings

    print(f"[OK] Repo config: {rcfg.path} (source: {rcfg.source}).")
    for viol in rcfg.security_violations:
        print(f"[FAIL] {viol}")
        errors += 1
    for warn in rcfg.warnings:
        print(f"[WARN] {warn}")
        warnings += 1

    if rcfg.source == "yaml":
        raw_plain = repoconfig.read_raw_repo_config(repo_root)
        if raw_plain is not None:
            for val_err in repoconfig.validate_repo_config(raw_plain):
                print(f"[FAIL] Repo config validation: {val_err}")
                errors += 1
        if rcfg.legacy:
            legacy_keys = ", ".join(sorted(str(k) for k in rcfg.legacy.keys()))
            print(f"[WARN] Unmapped legacy keys in '{rcfg.path}' under 'legacy:': {legacy_keys}.")
            warnings += 1
        for root_var in repoconfig.find_root_dotenv_only_vars(repo_root):
            print(
                f"[WARN] {root_var} is defined only in {repo_root}/.env, which Along no longer reads; "
                "move it to .along/.env"
            )
            warnings += 1

    return errors, warnings


def _find_legacy_api_key_env(obj: Any, prefix: str = "") -> List[Tuple[str, Any]]:
    """Walk parsed config data and return (dotted_path, value) for leftover 'api_key_env' keys."""
    hits: List[Tuple[str, Any]] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            ks = str(k)
            dotted = f"{prefix}.{ks}" if prefix else ks
            if ks == "api_key_env":
                hits.append((dotted, v))
            else:
                hits.extend(_find_legacy_api_key_env(v, dotted))
    elif isinstance(obj, (list, tuple)):
        for idx, item in enumerate(obj):
            hits.extend(_find_legacy_api_key_env(item, f"{prefix}[{idx}]"))
    return hits


def _doctor_legacy_env_refs_checks(repo_root: str, errors: int) -> int:
    """Flag leftover '${env:...}' or 'api_key_env' in tracked repo config, orchestration, and webdev files."""
    from alongkit import envcfg, yamlcfg

    candidates: List[str] = [
        os.path.join(repo_root, ".along", "config.yaml"),
        *(os.path.join(repo_root, *rel.split("/")) for rel in yamlcfg.LEGACY_REPO_FILES),
        os.path.join(repo_root, ".along", "webdev.yaml"),
        os.path.join(repo_root, ".along", "webdev.yml"),
        os.path.join(repo_root, ".along", "webdev.json"),
    ]
    orch_dir = os.path.join(repo_root, ".along", "orchestration")
    if os.path.isdir(orch_dir):
        for fname in sorted(os.listdir(orch_dir)):
            if fname.endswith((".yaml", ".yml", ".json")):
                candidates.append(os.path.join(orch_dir, fname))
    webdev_dir = os.path.join(repo_root, "tests", "webdev")
    if os.path.isdir(webdev_dir):
        for root, _dirs, files in os.walk(webdev_dir):
            for fname in sorted(files):
                if fname.endswith((".yaml", ".yml", ".json")):
                    candidates.append(os.path.join(root, fname))

    ruamel_yaml = None
    for fpath in candidates:
        if not os.path.isfile(fpath):
            continue
        try:
            raw_text = textio.read_text(fpath, strict=False)
        except OSError:
            continue
        if "${env:" not in raw_text and "api_key_env" not in raw_text:
            continue
        data = None
        if fpath.endswith(".json"):
            try:
                data = json.loads(raw_text)
            except (json.JSONDecodeError, ValueError):
                continue
        else:
            if ruamel_yaml is None:
                from alongkit import bootstrap
                ruamel_yaml = bootstrap.require("ruamel.yaml")
            yaml = ruamel_yaml.YAML(typ="safe")
            try:
                data = yaml.load(raw_text)
            except (ruamel_yaml.YAMLError, ValueError, TypeError, AttributeError):
                continue
        rel = repo.safe_relpath(fpath, repo_root).replace("\\", "/")
        for key_path, old_expr, new_expr in envcfg.find_legacy_env_refs(data):
            print(f"[FAIL] Legacy env ref in '{rel}' at '{key_path}': Replace '{old_expr}' with '{new_expr}'.")
            errors += 1
        for key_path, val in _find_legacy_api_key_env(data):
            val_str = val.strip() if isinstance(val, str) and val.strip() else "<NAME>"
            print(
                f"[FAIL] Legacy key 'api_key_env' in '{rel}' at '{key_path}': "
                f"Replace with 'api_key: \"${{{val_str}}}\"'."
            )
            errors += 1
    return errors


def _doctor_zombie_docs_checks(repo_root: str, warnings: int) -> Tuple[int, List[dict]]:
    """Scan docs/ directories for abandoned zombie stubs."""
    zombies = []
    today = datetime.now().date()
    ignored = set(repo.IGNORED_DIRS) | set(repo.PROVIDER_DIRS)

    for root, dirs, files in os.walk(repo_root):
        dirs[:] = [d for d in dirs if d not in ignored]
        if os.path.basename(root) != "docs":
            continue
        for f in files:
            if not f.endswith(".md") or f.lower() in ("index.md", "readme.md"):
                continue
            fpath = os.path.join(root, f)
            try:
                content = textio.read_text(fpath, strict=False)
                fm, body, _ = frontmatter.try_parse(content)
                if not fm or fm.get("protocol") != "along":
                    continue
                created_str = str(fm.get("created", ""))
                age_days = None
                if created_str:
                    try:
                        c_date = datetime.strptime(created_str[:10], "%Y-%m-%d").date()
                        age_days = (today - c_date).days
                    except ValueError:
                        pass
                body_lines = [
                    line.strip()
                    for line in (body or "").splitlines()
                    if line.strip() and not line.strip().startswith("#")
                ]
                is_placeholder = (
                    "Document system components and engineering guidelines here" in (body or "")
                    or len(body_lines) < 3
                )
                if is_placeholder and (age_days is None or age_days >= 7):
                    rel = repo.safe_relpath(fpath, repo_root).replace("\\", "/")
                    zombies.append({
                        "path": rel,
                        "lines": len(body_lines),
                        "created": created_str or "unknown",
                        "age_days": age_days,
                    })
            except (OSError, UnicodeDecodeError, ValueError, KeyError, AttributeError):
                continue

    if zombies:
        print(f"\n[WARN: zombie-stub] Detected {len(zombies)} abandoned zombie stub(s) in documentation:")
        for z in zombies:
            age_disp = f"{z['age_days']}d old" if z['age_days'] is not None else "unknown age"
            print(f"  - {z['path']}: {z['lines']} content line(s), created {z['created']} ({age_disp}). Populate with real content or prune.")
        warnings += len(zombies)
    else:
        print("[OK] Knowledge Base articles clean: no abandoned zombie stubs detected.")

    return warnings, zombies


#: Legacy location of the protocol reference, moved to `.along/PROTOCOL.md` [bug--protocol-leaks-into-docs].
PROTOCOL_LEAK_DOC = "topic--along-protocol.md"
#: Compiled indexes that list or inline Knowledge Base articles.
PROTOCOL_LEAK_INDEXES = ("llms.txt", "llms-full.txt")
#: An index leaks the reference when it links to it or inlines it as a document; a prose
#: mention of the slug (for example in a migration guide) is not a leak.
PROTOCOL_LEAK_INDEX_RE = re.compile(
    r"\]\((?:\./)?(?:docs/)?topic--along-protocol\.md\)"
    r"|^## Document: docs/topic--along-protocol\.md"
    r"|\[Along Protocol Reference\]\(",
    re.MULTILINE,
)
PROTOCOL_LEAK_FIX = "Fix: run `along update` (prunes the managed file), then `along kb-sync` (recompiles the indexes)."


def _doctor_protocol_leak_checks(repo_root: str, warnings: int) -> Tuple[int, List[dict]]:
    """Report the Along protocol reference leaked into consumer docs [feat--doctor-detect-protocol-leak]."""
    from .. import scaffold

    findings: List[dict] = []
    ignored = set(repo.IGNORED_DIRS) | set(repo.PROVIDER_DIRS)

    for root, dirs, files in os.walk(repo_root):
        dirs[:] = sorted(d for d in dirs if d not in ignored)
        in_docs = os.path.basename(root) == "docs"
        for name in sorted(files):
            fpath = os.path.join(root, name)
            rel = repo.safe_relpath(fpath, repo_root).replace("\\", "/")
            if in_docs and name == PROTOCOL_LEAK_DOC:
                try:
                    managed = scaffold.is_managed_reference(textio.read_text(fpath, strict=False))
                except (OSError, UnicodeDecodeError):
                    continue
                findings.append({"path": rel, "kind": "managed-doc" if managed else "unmarked-doc"})
            elif (in_docs and name == "INDEX.md") or name in PROTOCOL_LEAK_INDEXES:
                try:
                    text = textio.read_text(fpath, strict=False)
                except (OSError, UnicodeDecodeError):
                    continue
                if PROTOCOL_LEAK_INDEX_RE.search(text):
                    findings.append({"path": rel, "kind": "index-entry"})

    if not findings:
        print("[OK] No Along protocol reference leaked into docs/ or the compiled indexes.")
        return warnings, findings

    print(f"\n[WARN: protocol-leak] Found {len(findings)} Along protocol reference leak(s) in documentation:")
    for item in findings:
        if item["kind"] == "managed-doc":
            print(f"  - {item['path']}: legacy protocol reference (managed by Along).")
        elif item["kind"] == "unmarked-doc":
            print(f"  - {item['path']}: protocol reference without the Along managed marker; "
                  "not managed by Along, review it by hand.")
        else:
            print(f"  - {item['path']}: lists or inlines the protocol reference.")
    if any(item["kind"] != "unmarked-doc" for item in findings):
        print(f"  {PROTOCOL_LEAK_FIX}")
    return warnings + len(findings), findings


def _doctor_install_checks(repo_root: str, errors: int, warnings: int) -> Tuple[int, int]:
    """The installed engine: where it is, what it was installed from, and whether it is still
    that code. Every comparison is `alongkit.enginefit`'s. [debt--installed-engine-drift]"""
    from .. import enginefit
    print("\n--- Installed Engine ---")
    info = enginefit.describe_install()
    if info["source_state"] == enginefit.NOT_INSTALLED:
        print(f"[INFO] No install record for {info['copy']} (a package install or a checkout).")
        return errors, warnings
    print(f"[INFO] Copy:   {info['copy']} (v{info['version'] or 'unknown'})")
    commit = str(info["commit"])[:8] or "commit not recorded"
    dirty = ", with uncommitted engine changes" if info["dirty"] else ""
    print(f"[INFO] Source: {info['source'] or 'not recorded'} ({commit}{dirty})")
    if info["source_state"] == enginefit.SOURCE_NOT_FOUND:
        print("[INFO] Source not found: the copy cannot be compared with it.")
    elif info["source_state"] == enginefit.COPY_CURRENT:
        print("[OK] The installed engine matches its source.")
    else:
        here = enginefit.copy_state(repo_root)
        if here.stops:
            print("[FAIL] " + here.message().replace("\n", "\n       "))
            errors += 1
        else:
            print(f"[INFO] The installed engine lags behind its source. Fix: {info['remedy']}")
    for link in enginefit.linked_skills():
        print(f"[WARN] Installed as a link into a checkout, not a copy: {link}")
        warnings += 1
    for item in enginefit.foreign_registrations(repo_root):
        print(f"[WARN] Registered outside the installed engine: {item}. "
              "Run 'along git setup' with the installed engine.")
        warnings += 1
    return errors, warnings


def audit_subproject_protocol_versions(repo_root: str) -> List[dict]:
    """Audit .protocol-version across all subproject contexts under repo_root."""
    from .. import enginefit, migration, version
    root_sdir = repo.state_dir(repo_root)
    root_ver = migration.read_state(root_sdir) or version.CURRENT_PROTOCOL_VERSION
    results: List[dict] = []
    contexts = repo.find_agent_contexts(repo_root)
    for ctx in contexts:
        rel = repo.canonical_relpath(ctx, repo_root)
        is_root = repo._same_path(ctx, repo_root)
        ctx_sdir = repo.state_dir(ctx)
        ver = migration.read_state(ctx_sdir) or (root_ver if is_root else "unknown")
        results.append({
            "path": "." if is_root else rel,
            "version": ver,
            "root_version": root_ver,
            "is_root": str(is_root),
            "mismatch": str(not is_root and ver != root_ver),
            "supported": str(not enginefit.repo_fit(ctx_sdir).stops),
        })
    return results


def _doctor_stub_issues_checks(repo_root: str, warnings: int) -> Tuple[int, List[dict]]:
    """Scan .along/ISSUES/ for stubs, boilerplate placeholders, or uncompleted criteria."""
    findings = entities.audit_stub_issues(repo_root)
    if findings:
        print(f"\n[WARN: stub-issues] Detected {len(findings)} stub or incomplete issue(s) across .along/ISSUES/:")
        for f in findings:
            reasons_str = "; ".join(f["reasons"])
            print(f"  - {f['path']} ({f['status']}): {reasons_str}")
        print("Remediation advice:")
        print("  - To reopen and populate with real context: along issue reopen <slug>")
        print("  - To cancel unneeded stubs: along issue done <slug> --status cancelled")
        warnings += len(findings)
    else:
        print("[OK] Issue entity quality clean: zero scaffold stubs or incomplete criteria detected.")
    return warnings, findings


def _doctor_worktree_checks(repo_root: str, warnings: int) -> int:
    from alongkit import worktree
    zombies = []
    for wt in worktree.list_worktrees(repo_root):
        slug = wt.get("slug")
        if not slug:
            continue
        iss = entities.find_issue_by_slug(repo_root, slug)
        if not iss or iss.get("done") or (iss.get("frontmatter") or {}).get("status") in entities.CLOSED_ISSUE_STATUSES:
            zombies.append(slug)
    if zombies:
        print(f"[WARN] {len(zombies)} dangling worktree(s): {', '.join(zombies)}. "
              f"Run 'along worktree remove <slug>' (or 'along worktree gc').")
        warnings += len(zombies)
    return warnings


def removed_gate_references(repo_root: str) -> List[Tuple[str, str]]:
    """(gate id, file) for every removed gate id still named in `.along/config.yaml`,
    `~/.along/config.yaml` (`hooks.gates`) or `.along/rules/gates.yaml` (`gates[].id`)."""
    from alongkit import bootstrap, hostconfig, repoconfig, textio
    from alongkit.hooks.declarative import REMOVED_GATE_IDS
    yaml = bootstrap.require("ruamel.yaml").YAML(typ="safe")
    found: List[Tuple[str, str]] = []

    def load(path: str) -> Any:
        try:
            return yaml.load(textio.read_text(path, strict=False)) if os.path.isfile(path) else None
        except (OSError, ValueError):
            return None

    for path in (repoconfig.repo_config_path(repo_root), hostconfig.host_config_path() or ""):
        data = load(path)
        hooks = data.get("hooks") if isinstance(data, dict) else None
        gates = hooks.get("gates") if isinstance(hooks, dict) else None
        if isinstance(gates, dict):
            found += [(str(g), path) for g in gates if str(g) in REMOVED_GATE_IDS]
    path = os.path.join(repo.state_dir(repo_root), "rules", "gates.yaml")
    data = load(path)
    entries = data.get("gates") if isinstance(data, dict) else None
    if isinstance(entries, list):
        found += [(str(e.get("id")), path) for e in entries
                  if isinstance(e, dict) and str(e.get("id")) in REMOVED_GATE_IDS]
    return list(dict.fromkeys(found))


def _doctor_removed_gate_checks(repo_root: str, warnings: int) -> int:
    from alongkit.hooks.declarative import REMOVED_GATE_IDS
    for gate_id, path in removed_gate_references(repo_root):
        print(f"[WARN: removed-gate] '{gate_id}' in {path} is ignored: the gate was removed "
              f"({REMOVED_GATE_IDS[gate_id]}). Delete the entry.")
        warnings += 1
    return warnings


def _doctor_git_hooks_checks(repo_root: str, warnings: int) -> int:
    """Commit gates run at git and CI only: without the git hooks a raw `git commit` is checked
    only by `along commit` and CI. [debt--gates-drop-command-parsing] D3"""
    from alongkit import gitgates
    if not os.path.exists(os.path.join(repo_root, ".git")):
        return warnings
    missing = [name for name, ok in gitgates.hooks_status(repo_root).items() if not ok]
    enabled = [g for g in ("commit_issue_binding", "commit_no_conflict_markers", "commit_no_ai_coauthor")
               if g in gitgates._definitions("git")]
    if missing and enabled:
        print(f"[WARN: git-hooks] git hook(s) not installed ({', '.join(missing)}): a raw 'git commit' "
              "is checked only by 'along commit' and CI. Install with 'along hooks install --git'.")
        warnings += 1
    return warnings


def _doctor_drafts_checks(repo_root: str, warnings: int) -> int:
    from alongkit import drafts
    cutoff = time.time() - (7 * 86400)
    old = []
    for d in drafts.list_drafts(repo_root):
        if d.get("mtime", 0) < cutoff:
            slug = d.get("key", "")
            if "--" in slug:
                slug = slug.split("--", 1)[1]
            old.append(slug)
    if old:
        print(f"[WARN] {len(old)} draft(s) older than 7 days in .along/.drafts/: {', '.join(old)}. "
              f"Promote ('along issue promote <slug>') or delete.")
        warnings += len(old)
    return warnings


def _doctor_webdev_checks(repo_root: str, warnings: int) -> int:
    """Doctor check for Along WebDev substrate (runtime, CfT browser, services)."""
    try:
        from alongkit.webdev import cft
        b_status = cft.status(repo_root=repo_root)
        if b_status.get("available"):
            print(f"[OK] WebDev Chrome for Testing browser ready ({b_status.get('version')}).")
        else:
            print("[INFO] WebDev CfT browser not cached locally. Run 'along webdev bootstrap --download'.")
    except (ImportError, OSError, ValueError, AttributeError):
        pass
    return warnings


def _doctor_runner_telemetry_checks(repo_root: str, warnings: int) -> int:
    """Report runner token usage and cache hit ratio when active run records exist."""
    sess_root = os.path.join(repo.state_dir(repo_root), ".session")
    if not os.path.isdir(sess_root):
        return warnings

    from .. import handoff
    from ..runner import format_usage_summary

    all_records: List[Dict[str, Any]] = []
    session_slugs: List[str] = []
    try:
        entries = sorted(os.scandir(sess_root), key=lambda e: e.name)
    except OSError:
        return warnings

    for entry in entries:
        if not entry.is_dir() or entry.name.startswith(".") or entry.name in session.RESERVED_SESSION_DIRS:
            continue
        recs = handoff.list_run_records(repo_root, entry.name)
        agg_s, runs_s = handoff.aggregate_run_usage(recs)
        if agg_s and runs_s:
            all_records.extend(runs_s)
            session_slugs.append(entry.name)

    agg_all, runs_all = handoff.aggregate_run_usage(all_records)
    if not agg_all or not runs_all:
        return warnings

    print(
        f"[OK] Runner token usage ({len(runs_all)} run(s) across {len(session_slugs)} session(s)): "
        f"{format_usage_summary(agg_all)}"
    )
    return warnings


def _doctor_runtime_cli_checks(warnings: int) -> int:
    """Print installed runtime CLI versions, package variants, and cached codex-acp."""
    from .. import runtime_inventory

    data = runtime_inventory.inventory()
    print("\n--- Runtime CLIs ---")
    for entry in data.get("runtimes") or []:
        rt = entry["runtime"]
        if not entry.get("found"):
            print(f"[INFO] {rt}: not installed")
            continue
        ver_desc = entry.get("version") or "unknown"
        pkg = entry.get("package")
        pkg_ver = entry.get("package_version")
        pkg_desc = f", package: {pkg}@{pkg_ver}" if (pkg and pkg_ver) else (f", package: {pkg}" if pkg else "")
        hints = entry.get("hints") or []
        tag = "[WARN]" if hints else "[OK]"
        print(f"{tag} {rt}: {ver_desc}{pkg_desc} ({entry.get('binary')})")
        for hint in hints:
            print(f"       {hint}")
            warnings += 1
    codex_acp = data.get("codex_acp")
    if codex_acp:
        print(f"[INFO] codex-acp (cached): {codex_acp.get('version') or 'unknown'} ({codex_acp.get('dir')})")
    return warnings


def handle_doctor_command(repo_root: str, args: List[str]):
    with proc.git_budget(timeout=_doctor_git_timeout()):
        return _doctor_main(repo_root, args)


def _doctor_main(repo_root: str, args: List[str]):
    if args and args[0] in ("-h", "--help", "help"):
        print("Usage: along doctor [entities|docs|issues|runtimes|--entities|--docs|--issues|--runtimes] [--fix] [--json]")
        print("  (no args)            Report protocol, config, hooks, runtime, bindings, doc quality, issue stubs and blackboard health; --fix migrates legacy repo config")
        print("  entities [--fix]     Validate entity schemas and references; --fix drops dangling milestone fields")
        print("  docs                 Validate documentation quality and detect abandoned zombie stubs")
        print("  issues               Validate issue quality and detect empty scaffold stubs or incomplete criteria")
        print("  runtimes [--json]    Report installed runtime CLI versions, package variants, and cached codex-acp")
        print("  Note: git subprocesses are bounded (ALONG_DOCTOR_GIT_TIMEOUT, default 5s).")
        return 0
    check_entities = "--entities" in args or (bool(args) and args[0].lower() == "entities")
    if check_entities:
        print("=== Along Entity Graph Validation (Doctor) ===")
        if "--fix" in args:
            fixed = entities.drop_dangling_milestones(repo_root)
            if fixed:
                print(f"-> Removed {len(fixed)} dangling milestone field(s):")
                for rel in fixed:
                    print(f"  - {rel}")
            else:
                print("-> No dangling milestone fields to remove.")
        report = entities.validate_entities(repo_root)
        print(f"Scanned {report['scanned']} entities across .along/.")
        errs = report["errors"]
        warns = report["warnings"]
        if errs:
            print(f"\n[FAIL] Found {len(errs)} entity schema error(s):")
            for path, msg in errs:
                print(f"  - {path}: {msg}")
        else:
            print("\n[OK] All entity schemas, enums, mandatory fields, and graph references valid.")

        if warns:
            print(f"\n[WARN] Found {len(warns)} entity warning(s):")
            for path, msg in warns:
                print(f"  - {path}: {msg}")

        print(f"\nEntity Doctor Summary: {len(errs)} errors, {len(warns)} warnings.")
        return 1 if len(errs) > 0 else 0

    check_docs = "--docs" in args or (bool(args) and args[0].lower() == "docs")
    if check_docs:
        print("=== Along Knowledge Base Quality Validation (Doctor) ===")
        warns, zombies = _doctor_zombie_docs_checks(repo_root, 0)
        warns, leaks = _doctor_protocol_leak_checks(repo_root, warns)
        print(f"\nDocs Doctor Summary: 0 errors, {len(zombies) + len(leaks)} warning(s).")
        return 0

    check_issues = "--issues" in args or (bool(args) and args[0].lower() == "issues")
    if check_issues:
        print("=== Along Issue Quality & Stub Validation (Doctor) ===")
        warns, findings = _doctor_stub_issues_checks(repo_root, 0)
        print(f"\nIssues Doctor Summary: 0 errors, {len(findings)} warning(s).")
        return 0

    check_runtimes = "--runtimes" in args or (bool(args) and args[0].lower() == "runtimes")
    if check_runtimes:
        from .. import runtime_inventory
        if "--json" in args:
            print(json.dumps(runtime_inventory.inventory(), indent=2))
            return 0
        _doctor_runtime_cli_checks(0)
        return 0

    print("=== Along Protocol Diagnostics (Doctor) ===")
    errors = 0
    warnings = 0

    along_dir = os.path.join(repo_root, ".along")
    if not os.path.exists(along_dir):
        print("[FAIL] Missing .along/ directory.")
        errors += 1
    else:
        print("[OK] .along/ directory exists.")

    # Check .gitattributes
    gitattributes_file = os.path.join(repo_root, ".gitattributes")
    if not os.path.exists(gitattributes_file):
        print("[WARN] Missing .gitattributes (line endings, merge=union logs and -merge protection).")
        warnings += 1
    else:
        ga_content = textio.read_text(gitattributes_file, strict=False)
        if "merge=union" in ga_content:
            print("[OK] .gitattributes configured with merge=union.")
        else:
            print("[WARN] .gitattributes exists but lacks merge=union for .along/ files.")
            warnings += 1

    # Check Along merge drivers (along git setup)
    from alongkit import merge as along_merge
    driver_info = along_merge.status(repo_root)
    if driver_info["git"]:
        protection = along_merge.protection_status(repo_root)
        if protection["active"]:
            print("[OK] Git auto-merge protection: active (.gitattributes blocks silent line-merge).")
        else:
            weak = [p for p, v in protection["paths"].items() if v["verdict"] == "unprotected"]
            detail = "managed -merge block missing or stale" if not protection["baseline"] else \
                "line-merged: " + ", ".join(weak)
            print(f"[WARN] Git auto-merge protection: missing ({detail}). "
                  "Run `along git setup` or `along update`.")
            warnings += 1
        if along_merge.is_configured(driver_info):
            print("[OK] Along merge drivers registered (projection, frontmatter).")
        else:
            print("[WARN] Along merge drivers not fully registered. Run `along git setup`.")
            warnings += 1
        if driver_info["pending_resync"]:
            print("[WARN] Projections kept as 'ours' in a merge; run `along git sync`: "
                  + ", ".join(driver_info["pending_resync"]))
            warnings += 1

        # Check Git release tag push configuration and release tag integrity
        follow_tags = proc.git(["config", "--local", "--get", "push.followTags"], cwd=repo_root)
        if not follow_tags.ok or follow_tags.stdout.strip().lower() != "true":
            print("[WARN] Git push.followTags is not configured (release tags will not be pushed by default). "
                  "Run `along git setup` (or `git config push.followTags true`).")
            warnings += 1
        else:
            print("[OK] Git push.followTags is configured.")

        remote_origin = proc.git(["remote", "get-url", "origin"], cwd=repo_root)
        if remote_origin.ok:
            remote_tags_res = proc.git(["ls-remote", "--tags", "origin"], cwd=repo_root, check=False)
            if remote_tags_res.ok:
                remote_tag_lines = remote_tags_res.stdout.splitlines()
                remote_tags = set()
                for rline in remote_tag_lines:
                    rparts = rline.split()
                    if len(rparts) >= 2 and rparts[1].startswith("refs/tags/"):
                        rtag = rparts[1][len("refs/tags/"):].split("^{}")[0]
                        remote_tags.add(rtag)

                local_tags_res = proc.git(
                    ["for-each-ref", "--format=%(refname:short) %(objecttype)", "refs/tags/v*"],
                    cwd=repo_root,
                    check=False,
                )
                if local_tags_res.ok:
                    local_release_tags = [
                        tline.split()[0]
                        for tline in local_tags_res.stdout.splitlines()
                        if tline.strip() and tline.split()[-1] == "tag"
                    ]
                    unpushed_tags = [t for t in local_release_tags if t not in remote_tags]
                    if unpushed_tags:
                        print(f"[WARN] Local release tag(s) not present on origin: {', '.join(unpushed_tags)}. "
                              "Push with: git push origin --tags")
                        warnings += 1

        release_commits = proc.git(["log", "--grep=^release: v", "--format=%H %s"], cwd=repo_root, check=False)
        if release_commits.ok:
            for rline in release_commits.stdout.splitlines():
                if not rline.strip():
                    continue
                rparts = rline.split(maxsplit=1)
                if len(rparts) < 2:
                    continue
                sha, subject = rparts
                m = re.match(r"^release:\s+(v\d+\.\d+\.\d+)\b", subject)
                if m:
                    expected_tag = m.group(1)
                    tag_check = proc.git(
                        ["tag", "-l", "--format=%(refname:short) %(objecttype)", expected_tag],
                        cwd=repo_root,
                        check=False,
                    )
                    has_tag = tag_check.ok and tag_check.stdout.strip().startswith(expected_tag)
                    if not has_tag:
                        print(f"[WARN] Release commit {sha[:7]} ({subject}) has no matching annotated tag '{expected_tag}'. "
                              f"Create with: git tag -a {expected_tag} -m \"release: {expected_tag}\" {sha[:7]}")
                        warnings += 1

    # Check per-machine diagnostics committed before the directory ignored itself
    from alongkit import gitgates
    tracked_diag = gitgates.tracked_diagnostics(repo_root)
    if tracked_diag:
        print(f"[WARN] {len(tracked_diag)} per-machine diagnostics file(s) tracked in git "
              f"({', '.join(tracked_diag[:3])}{', ...' if len(tracked_diag) > 3 else ''}). "
              "Run `along migrate --apply` (or `git rm --cached` them) and commit.")
        warnings += 1

    # Orphan blackboards
    orphans = lifecycle.orphan_blackboards(repo_root)
    if orphans:
        print(f"[WARN] {len(orphans)} orphan blackboard(s) in .along/.session/: "
              + ", ".join(f"{slug} ({why})" for slug, why in orphans)
              + ". Run `along session gc` (closed issues) or `along scratch purge <slug>`: both archive "
              "the record into the session log first.")
        warnings += 1
    else:
        print("[OK] No orphan blackboards.")

    # Empty untracked non-ignored directories in repo root (invisible to git status)
    empty_root_dirs = lifecycle.empty_untracked_root_dirs(repo_root)
    if empty_root_dirs:
        sample = ", ".join(empty_root_dirs[:5]) + (", ..." if len(empty_root_dirs) > 5 else "")
        print(f"[WARN] {len(empty_root_dirs)} empty untracked director(y/ies) in repository root: {sample}. "
              "Git status hides empty directories; remove leftover temp dirs if unintended.")
        warnings += 1

    # Stale bindings and in-progress issues nobody is bound to
    stale = session.gc_bindings(repo_root, dry_run=True)
    if stale:
        print(f"[WARN] {len(stale)} stale session binding(s) (older than {session.BINDING_MAX_AGE_HOURS} h "
              f"or without a blackboard): {', '.join(stale)}. Run `along session gc`.")
        warnings += 1
    bound = {str(b.get("slug")) for b in session.list_bindings(repo_root) if b.get("slug")}
    unbound = [i["slug"] for i in entities.scan_issues(repo_root) if i.get("status") == "in-progress"
               and i["slug"] not in bound]
    if unbound:
        print(f"[WARN] {len(unbound)} issue(s) in progress with no session bound: {', '.join(unbound)}. "
              "Resume with `along start <slug>`, close them out (`along session list`), or set them back "
              "to open (`along issue update <slug> --status open`).")
        warnings += 1

    # Check uncommitted changes belonging to wrapped issues
    from alongkit import closeout
    c_status = closeout.closeout_status(repo_root)
    wrapped_work = c_status["repository"].get("wrapped", {})
    if wrapped_work:
        total_wrapped_files = sum(len(files) for files in wrapped_work.values())
        print(f"[WARN] {total_wrapped_files} uncommitted file(s) belong to wrapped issue(s):")
        for wkey, wfiles in sorted(wrapped_work.items()):
            wslug = entities.parse_key(wkey)[1]
            print(f"  - {wkey} ({len(wfiles)} file(s)):")
            for wf in wfiles:
                print(f"      {wf}")
            paths_arg = " ".join(wfiles)
            print(f"    Commit with: along commit -i {wslug} --paths {paths_arg}")
            print(f"    Or close out: along session close {wslug}")
        warnings += 1

    # Check dangling worktrees
    warnings = _doctor_worktree_checks(repo_root, warnings)

    # Check stale drafts
    warnings = _doctor_drafts_checks(repo_root, warnings)

    # Removed gate ids still named in config [debt--gates-drop-command-parsing]
    warnings = _doctor_removed_gate_checks(repo_root, warnings)
    warnings = _doctor_git_hooks_checks(repo_root, warnings)
    errors, warnings = _doctor_install_checks(repo_root, errors, warnings)

    # Check DECISIONS
    dec_dir = os.path.join(along_dir, "DECISIONS")
    dec_file = os.path.join(along_dir, "DECISIONS.md")
    if os.path.isdir(dec_dir):
        adr_count = len([f for f in os.listdir(dec_dir) if f.endswith(".md")])
        print(f"[OK] .along/DECISIONS/ modular ADR directory exists ({adr_count} records).")
    elif os.path.exists(dec_file):
        dec_content = textio.read_text(dec_file, strict=False)
        if "## ADR-" in dec_content:
            print("[OK] .along/DECISIONS.md uses decentralized ADR-YYYY-MM-DD--<slug> format.")
        else:
            print("[WARN] .along/DECISIONS.md uses legacy sequential numbering.")
            warnings += 1

    # Check obsolete CONTEXT.md
    context_file = os.path.join(along_dir, "CONTEXT.md")
    if os.path.exists(context_file):
        print("[WARN] .along/CONTEXT.md detected (deprecated in v2.2.0, recommend removal).")
        warnings += 1

    # Check AGENTS.md
    agents_file = os.path.join(repo_root, "AGENTS.md")
    if os.path.exists(agents_file):
        print("[OK] AGENTS.md exists.")
    else:
        print("[FAIL] Missing AGENTS.md at repository root.")
        errors += 1

    # Nested contexts outside any nested git repository
    nested = repo.find_unmarked_nested_contexts(repo_root)
    if nested:
        shown = ", ".join(repo.normalize_posix(repo.safe_relpath(p, repo_root)) for p in nested[:10])
        more = f" (+{len(nested) - 10} more)" if len(nested) > 10 else ""
        print(f"[WARN] {len(nested)} nested .along/ without .git found (possibly created by older Along "
              f"versions): {shown}{more}. Consolidate them into the root by hand, or mark an intentional "
              "one with 'subproject: { intentional: true }' in its .along/config.yaml.")
        warnings += 1

    # Audit protocol version across root and nested subprojects
    from .. import enginefit
    sub_contexts = audit_subproject_protocol_versions(repo_root)
    root_info = next((c for c in sub_contexts if c["is_root"] == "True"), None)
    root_v = root_info["version"] if root_info else "unknown"
    fit = enginefit.context_fit(repo_root)
    if fit.stops:
        print("[FAIL] " + fit.message().replace("\n", "\n       "))
        errors += 1

    if len(sub_contexts) > 1:
        mismatches = [c for c in sub_contexts if c["mismatch"] == "True"]
        print("\n--- Subproject Protocol Versions ---")
        print(f"[OK] . (root): v{root_v}")
        for c in sub_contexts:
            if c["is_root"] == "True":
                continue
            if c["mismatch"] == "True":
                print(f"[WARN] {c['path']}: v{c['version']} (mismatch with root v{root_v}; run 'along update --recursive')")
                warnings += 1
            else:
                print(f"[OK] {c['path']}: v{c['version']}")
        if mismatches:
            print(f"[WARN] Detected {len(mismatches)} subproject(s) with mismatched protocol version.")
        else:
            print(f"[OK] All {len(sub_contexts) - 1} subproject context(s) align with root protocol v{root_v}.")

    # Check VISION
    from alongkit import scaffold
    if scaffold.find_root_file(repo_root, scaffold.VISION_FILENAME) and os.path.isdir(along_dir):
        print("[WARN] Root VISION.md coexists with .along/. Run `along migrate --apply` to reconcile.")
        warnings += 1
    if scaffold.find_imported_vision_markers(repo_root):
        print("[WARN] .along/VISION.md has an unresolved 'along:imported-vision needs-restructure' "
              "section. Decompose it (scope/non-goals/roadmap stay; architecture -> docs/; "
              "backlog -> ISSUES/MILESTONES) and remove the markers.")
        warnings += 1
    for note in scaffold.find_root_notes(repo_root):
        print(f"[WARN] Root note {os.path.basename(note)} duplicates the Knowledge Base; route it "
              "into docs/topic--*.md, .along/VISION.md or entities (see /along-init).")
        warnings += 1

    # Check along CLI availability on PATH
    along_cmd = shutil.which("along") or (shutil.which("along.cmd") if sys.platform == "win32" else None)
    if along_cmd:
        print(f"[OK] 'along' CLI executable found on PATH: {along_cmd}")
    else:
        user_along_bin = os.path.join(os.path.expanduser("~"), ".along", "bin")
        print("[WARN] 'along' CLI is not found on PATH.")
        if sys.platform == "win32":
            print(f"       To fix: re-run install.ps1, or add '{user_along_bin}' to your User PATH.")
        else:
            print(f"       To fix: add 'export PATH=\"{user_along_bin}:$PATH\"' to your shell profile (~/.bashrc or ~/.zshrc).")
        warnings += 1

    # Check code-review-graph MCP server
    try:
        from along_graph_check import run_graph_check
        gc = run_graph_check(repo_root)
        if gc["status"] == "healthy":
            print(f"[OK] code-review-graph MCP server ready ({gc['package']}).")
        elif gc["status"] == "degraded":
            print(f"[WARN] code-review-graph MCP server: {gc['summary']}")
            warnings += 1
        else:
            print(f"[FAIL] code-review-graph MCP server: {gc['summary']}")
            errors += 1
    except (OSError, ValueError, AttributeError, RuntimeError) as exc:
        print(f"[WARN] Could not run MCP health check: {exc}")
        warnings += 1

    # Check global user pack repository (~/.along/user-pack/)
    user_pack_dir = os.path.expanduser("~/.along/user-pack")
    if os.path.isdir(user_pack_dir):
        if os.path.isdir(os.path.join(user_pack_dir, ".git")):
            remote_check = proc.git(["remote", "get-url", "origin"], cwd=user_pack_dir, check=False)
            if not remote_check.ok or not remote_check.stdout.strip():
                print("[WARN] Global user pack (~/.along/user-pack) has no git remote configured.")
                warnings += 1
            st_check = proc.git(["status", "--porcelain"], cwd=user_pack_dir, check=False)
            if st_check.ok and st_check.stdout.strip():
                print("[WARN] Global user pack (~/.along/user-pack) has uncommitted changes.")
                warnings += 1
            else:
                print("[OK] Global user pack (~/.along/user-pack) repository clean.")
        else:
            print("[WARN] Global user pack (~/.along/user-pack) is not a git repository.")
            warnings += 1

    # Declared test policy
    from alongkit import verify
    policy = verify.load_policy(repo_root)
    problems = verify.policy_problems(repo_root, policy)
    if problems:
        print("[FAIL] Verify policy invalid: " + "; ".join(problems))
        errors += 1
    elif policy.tests == verify.TESTS_NONE:
        print(f"[WARN] Verify: {policy.describe()}")
        warnings += 1
    else:
        print(f"[OK] Verify: {policy.describe()}")

    # Validate verify.scopes in .along/config.yaml
    from alongkit import repoconfig
    try:
        verify_block = repoconfig.load_repo_config(repo_root).verify
    except (OSError, ValueError):
        verify_block = {}
    if isinstance(verify_block, dict) and "scopes" in verify_block and verify_block.get("scopes") is not None:
        scopes = verify_block.get("scopes")
        if not isinstance(scopes, dict):
            print("[FAIL] verify.scopes in .along/config.yaml must be a mapping of scope names to lists of globs.")
            errors += 1
        else:
            for sname, sglobs in scopes.items():
                if not isinstance(sname, str) or not sname.strip():
                    print(f"[FAIL] verify.scopes has invalid scope name: {sname!r}")
                    errors += 1
                elif not isinstance(sglobs, list) or not sglobs:
                    print(f"[FAIL] verify.scopes.{sname} must be a non-empty list of glob patterns.")
                    errors += 1
                else:
                    for g in sglobs:
                        if not isinstance(g, str) or not g.strip():
                            print(f"[FAIL] verify.scopes.{sname} contains an empty or non-string glob pattern: {g!r}")
                            errors += 1

    # Validate ignore_paths in gates.yaml
    raw_ignore = verify.test_gate_option(repo_root, "ignore_paths", default=None)
    if raw_ignore is not None:
        if not isinstance(raw_ignore, list):
            print("[FAIL] ignore_paths under test_before_stop in gates.yaml must be a list of non-empty strings.")
            errors += 1
        else:
            for item in raw_ignore:
                if not isinstance(item, str) or not item.strip():
                    print(f"[FAIL] ignore_paths under test_before_stop contains an empty or non-string entry: {item!r}")
                    errors += 1

    # Open issues with verify blocks
    open_issues = entities.scan_issues(repo_root, include_done=False)
    for iss in open_issues:
        fm = iss.get("frontmatter") or {}
        v_block = fm.get("verify")
        if not v_block:
            continue
        slug = iss.get("slug") or ""
        itype = iss.get("type") or fm.get("type")
        pol = verify.policy_from_block(v_block, source="issue", issue=slug)
        iss_problems = verify.policy_problems(repo_root, pol, issue_type=itype)
        if iss_problems:
            print(f"[FAIL] Issue '{slug}' verify policy invalid: " + "; ".join(iss_problems))
            errors += 1
        else:
            snapshot = session.approved_verify_snapshot(repo_root, slug)
            if snapshot is None:
                print(f"[WARN] Issue '{slug}' has verify policy '{pol.describe()}' not yet approved in plan.")
                warnings += 1

    # Gate friction
    from alongkit import gatestats
    from alongkit.hooks import config as hook_config
    shadowed = hook_config.load_config(repo_root).overridden_gates()
    if shadowed:
        print(f"[WARN] Gates set to shadow by config: {', '.join(shadowed)}")
        warnings += 1
    for row in gatestats.most_bypassed(gatestats.collect(repo_root)):
        print(f"[WARN] Gate '{row.gate}' bypassed {row.bypassed}x vs blocked {row.blocked}x "
              f"({row.bypass_ratio * 100:.0f}%): review whether it is wrong or too strict ('along gates stats').")
        warnings += 1

    # Gate strictness profiles
    from alongkit import profiles
    active_prof, prof_source = profiles.resolve_active_profile_with_source(repo_root)
    cfg_prof = profiles.load_config_profile(repo_root)
    if cfg_prof == profiles.PROFILE_AUTONOMOUS:
        print("[WARN] Repository configuration (.along/config.yaml) specifies 'profile: autonomous', "
              "which is ignored. The autonomous profile is set only by operator environment (ALONG_PROFILE / ALONG_AUTONOMOUS).")
        warnings += 1
    sess_prof = session.get_session_profile(repo_root)
    if sess_prof == profiles.PROFILE_AUTONOMOUS:
        print("[WARN] Active session specifies 'profile: autonomous', which is ignored. "
              "The autonomous profile is set only by operator environment (ALONG_PROFILE / ALONG_AUTONOMOUS).")
        warnings += 1
    h_config = hook_config.load_config(repo_root)
    gate_table = hook_config.load_gate_profiles_table(repo_root)
    counts = {"block": 0, "warn": 0, "off": 0}
    matrix_rows = []
    width = max((len(gid) for gid in gate_table), default=20)
    for gid in sorted(gate_table.keys()):
        mode = h_config.get_gate_mode(gid)
        sev = "block" if mode == hook_config.HookMode.ENFORCE else ("off" if mode == hook_config.HookMode.OFF else "warn")
        counts[sev] += 1
        matrix_rows.append((gid, sev))
    print(f"\n--- Gate Strictness Profile: {active_prof} (source: {prof_source}) ---")
    print(f"[OK] Gate strictness profile: {active_prof} (source: {prof_source}) - "
          f"{counts['block']} block, {counts['warn']} warn, {counts['off']} off.")
    print(f"Gate strictness matrix ({len(matrix_rows)} gates):")
    for gid, sev in matrix_rows:
        print(f"  {gid.ljust(width)}  [{sev.upper()}]")

    # Documentation Routing Tree Compliance
    from alongkit import repochecks
    doc_candidates = []
    for d_root, dirs, files in os.walk(repo_root):
        dirs[:] = [d for d in dirs if d not in repo.IGNORED_DIRS and not d.startswith(".")]
        for f in files:
            if f.lower() in ("readme.md", "agents.md"):
                doc_candidates.append(repo.canonical_relpath(os.path.join(d_root, f), repo_root))
    doc_findings = repochecks.check_doc_routing_compliance(
        doc_candidates,
        lambda p: textio.read_text(os.path.join(repo_root, p), strict=False),
        {},
    )
    if doc_findings:
        print(f"[WARN] Documentation Routing Tree: {len(doc_findings)} issue(s) detected [gate: doc-routing-compliance]:")
        for loc, msg in doc_findings:
            print(f"       - {loc}: {msg}")
        warnings += 1
    else:
        print("[OK] Documentation Routing Tree: README.md overview boundaries and AGENTS.md references clean.")

    warnings, _ = _doctor_zombie_docs_checks(repo_root, warnings)
    warnings, _ = _doctor_protocol_leak_checks(repo_root, warnings)
    warnings, _ = _doctor_stub_issues_checks(repo_root, warnings)
    warnings = _doctor_webdev_checks(repo_root, warnings)

    errors, warnings = _doctor_runtime_checks(repo_root, errors, warnings, fix=("--fix" in args))
    warnings = _doctor_runtime_cli_checks(warnings)
    warnings = _doctor_runner_telemetry_checks(repo_root, warnings)
    warnings = _doctor_git_budget_report(warnings)

    print(f"\nDoctor Summary: {errors} errors, {warnings} warnings.")
    return 1 if errors > 0 else 0
