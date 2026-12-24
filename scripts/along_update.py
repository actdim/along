#!/usr/bin/env python3
"""
along_update.py - Automated one-liner updater engine for ALONG-PROTOCOL.

Recursively discovers and updates existing agent contexts in repository root and subdirectories:
  1. Checks protocol versions across local repo, global installations, and GitHub.
  2. Updates global skills installation if a newer release exists and purges legacy un-namespaced skills.
  3. Walks repository tree from root to find all folders that contain AGENTS.md, .along/, or .agents/.
  4. Selectively refreshes protocol blocks and runs migration engine only where contexts are already present.
  5. Leaves clean directories untouched (anti-pollution guarantee).
  6. Optionally executes or proposes post-update sync engines (/along-kb-sync, /along-dep-scan, /along-history-sync).

Usage:
    python scripts/along_update.py [TARGET_REPO_ROOT] [OPTIONS]
    Options:
      --check-only      Only inspect versions and print report without making changes.
      --dry-run         Simulate updates and migrations without writing files.
      --force           Force reinstall/refresh even if versions match.
      --local-only      Skip remote GitHub check, use only local global installation.
      --global          Synchronize global skills installation (dev repo -> host, or GitHub -> host).
      --kb-sync         Run Knowledge Base sync after updating protocol.
      --dep-scan        Run AI dependencies and submodules scan after updating protocol.
      --history-sync    Run Git history reconciliation after updating protocol.
      --graph-sync      Run AST code graph sync (code-review-graph) after updating protocol.
      --all-sync        Run all post-update sync operations (kb-sync, dep-scan, history-sync, graph-sync).
      --recursive, -r   Recursively align all nested subprojects and submodules.
      --no-hooks        Skip automatic installation of runtime lifecycle hooks.
      --commit          Auto-commit protocol updates in dirty submodules with chore(along): protocol vX.Y.Z.
"""

import os
import re
import sys
import shutil
import tempfile
import urllib.request
import zipfile
from datetime import datetime
from typing import Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from alongkit import bootstrap
bootstrap.ensure_deps()


from alongkit import entities, lifecycle, proc, repo, scaffold, semver

REMOTE_GIT_URL = "https://github.com/actdim/along.git"
REMOTE_RAW_URL = "https://raw.githubusercontent.com/actdim/along/main/AGENTS.md"
REMOTE_ARCHIVE_URL = "https://github.com/actdim/along/archive/refs/heads/main.zip"
NETWORK_TIMEOUT_SECS = 4

LEGACY_SKILLS = [
    "init-agents", "update-agents", "dashboard", "repo-dashboard",
    "bump-version", "check-graph", "wrap-session", "wrap-stage",
    "sync-context", "sync-issues", "sync-tasks", "sync-decisions",
    "sync-history", "init-kb", "sync-kb", "sync-wiki", "search-kb", "search-wiki",
    "along-wrap-session", "along-wrap-stage",
    "along-sync-issues", "along-sync-context", "along-sync-decisions", "along-sync-history",
    "along-check-graph", "along-scan-deps", "along-bump-version",
    "along-init-kb", "along-sync-kb", "along-search-kb"
]

parse_semver = semver.parse
semver_to_str = semver.to_str

def detect_repo_version(repo_root, verbose=False):
    agents_md = os.path.join(repo_root, "AGENTS.md")
    if os.path.exists(agents_md):
        try:
            with open(agents_md, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
            m = re.search(r"(?:ALONG-PROTOCOL|ACTDIM-AGENTS-PROTOCOL) v(\d+\.\d+\.\d+)", content)
            if m:
                return m.group(1)
        except OSError as exc:
            if verbose:
                print(f"[Warning] cannot read {agents_md}: {exc}", file=sys.stderr)
    return None

def get_source_protocol_paths():
    """Protocol sources that do not depend on the user's home directory.

    Checked after the target repository's own `skills/` and before global skills, so an
    updater run from a checkout (or with `ALONG_PROTOCOL_SOURCE` set) applies the protocol
    it ships with, and a machine without a global Along install still works. Tests rely on
    this to stay hermetic. See [bug--non-hermetic-global-skill-tests].
    """
    paths = []
    explicit = os.environ.get("ALONG_PROTOCOL_SOURCE")
    if explicit:
        paths.append(os.path.abspath(explicit))
    engine_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    paths.append(os.path.join(engine_root, "skills", "along-init", "protocol.md"))
    return paths

def get_global_skill_paths():
    user_home = os.path.expanduser("~")
    dsh_home = os.environ.get("DSH_HOME") or os.path.join(user_home, ".dsh")
    pi_home = os.environ.get("PI_CODING_AGENT_DIR") or os.path.join(user_home, ".pi", "agent")
    paths = [
        os.path.join(user_home, ".gemini", "config", "skills", "along-init", "protocol.md"),
        os.path.join(user_home, ".claude", "skills", "along-init", "protocol.md"),
        os.path.join(user_home, ".codex", "skills", "along-init", "protocol.md"),
        os.path.join(dsh_home, "skills", "along-init", "protocol.md"),
        os.path.join(user_home, ".cursor", "skills", "along-init", "protocol.md"),
        os.path.join(pi_home, "skills", "along-init", "protocol.md"),
        os.path.join(user_home, ".config", "opencode", "actdim-along", "protocol.md"),
        # Legacy fallbacks
        os.path.join(user_home, ".gemini", "config", "skills", "init-agents", "protocol.md"),
        os.path.join(user_home, ".claude", "skills", "init-agents", "protocol.md"),
        os.path.join(user_home, ".codex", "skills", "init-agents", "protocol.md"),
        os.path.join(user_home, ".config", "opencode", "actdim-agents", "protocol.md"),
    ]
    return paths

def detect_global_version(verbose=False):
    highest = (0, 0, 0)
    for p in get_global_skill_paths():
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8", errors="ignore") as f:
                    c = f.read()
                m = re.search(r"(?:ALONG-PROTOCOL|ACTDIM-AGENTS-PROTOCOL) v(\d+\.\d+\.\d+)", c)
                if m:
                    ver = parse_semver(m.group(1))
                    if ver > highest:
                        highest = ver
            except OSError as exc:
                if verbose:
                    print(f"[Warning] cannot read {p}: {exc}", file=sys.stderr)
    return semver_to_str(highest) if highest > (0, 0, 0) else None

def detect_remote_version(verbose=False):
    res = proc.git(["ls-remote", "--tags", "--refs", REMOTE_GIT_URL],
                   timeout=NETWORK_TIMEOUT_SECS)
    if res.ok and res.stdout:
        tags = re.findall(r"refs/tags/v?(\d+\.\d+\.\d+)", res.stdout)
        if tags:
            return sorted(tags, key=parse_semver, reverse=True)[0]

    try:
        req = urllib.request.Request(
            REMOTE_RAW_URL,
            headers={"User-Agent": "along-updater/2.0"}
        )
        with urllib.request.urlopen(req, timeout=NETWORK_TIMEOUT_SECS) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
            m = re.search(r"(?:ALONG-PROTOCOL|ACTDIM-AGENTS-PROTOCOL) v(\d+\.\d+\.\d+)", raw)
            if m:
                return m.group(1)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        if verbose:
            print(f"[Warning] remote version check failed: {exc}", file=sys.stderr)

    return None

is_dev_repo = repo.is_dev_repo

def purge_legacy_global_skills():
    user_home = os.path.expanduser("~")
    dsh_home = os.environ.get("DSH_HOME") or os.path.join(user_home, ".dsh")
    pi_home = os.environ.get("PI_CODING_AGENT_DIR") or os.path.join(user_home, ".pi", "agent")
    skill_roots = [
        os.path.join(user_home, ".gemini", "config", "skills"),
        os.path.join(user_home, ".gemini", "antigravity", "skills"),
        os.path.join(user_home, ".claude", "skills"),
        os.path.join(user_home, ".codex", "skills"),
        os.path.join(dsh_home, "skills"),
        os.path.join(user_home, ".cursor", "skills"),
        os.path.join(pi_home, "skills"),
        os.path.join(user_home, ".config", "opencode", "skills"),
    ]
    purged = 0
    for sroot in skill_roots:
        if not os.path.exists(sroot):
            continue
        for legacy in LEGACY_SKILLS:
            target = os.path.join(sroot, legacy)
            if os.path.exists(target):
                shutil.rmtree(target, ignore_errors=True)
                purged += 1
    if purged > 0:
        print(f"   Purged {purged} legacy un-namespaced skill directories from global environments.")

def _download_and_extract_archive(cache_dir):
    print(f"-> Downloading Along archive from {REMOTE_ARCHIVE_URL}...")
    req = urllib.request.Request(REMOTE_ARCHIVE_URL, headers={"User-Agent": "along-updater/2.0"})
    with tempfile.TemporaryDirectory() as tmpdir:
        zip_path = os.path.join(tmpdir, "along.zip")
        with urllib.request.urlopen(req, timeout=30) as resp, open(zip_path, "wb") as f:
            shutil.copyfileobj(resp, f)
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(tmpdir)
        entries = [os.path.join(tmpdir, e) for e in os.listdir(tmpdir) if os.path.isdir(os.path.join(tmpdir, e))]
        inner_dir = entries[0] if entries else tmpdir
        os.makedirs(cache_dir, exist_ok=True)
        for item in os.listdir(inner_dir):
            s = os.path.join(inner_dir, item)
            d = os.path.join(cache_dir, item)
            if os.path.isdir(s):
                shutil.rmtree(d, ignore_errors=True)
                shutil.copytree(s, d)
            else:
                shutil.copy2(s, d)

def update_global_from_git(dry_run=False):
    print("-> Synchronizing global skills from remote GitHub repository (actdim/along)...")
    cache_dir = os.path.expanduser("~/.cache/actdim-along/repo")
    if dry_run:
        print(f"   [DRY-RUN] Would git clone/pull {REMOTE_GIT_URL} into {cache_dir} and run install script.")
        return True

    try:
        git_ok = False
        if shutil.which("git"):
            try:
                if os.path.exists(os.path.join(cache_dir, ".git")):
                    proc.git(["-C", cache_dir, "fetch", "--all", "--tags"], check=True, timeout=15)
                    proc.git(["-C", cache_dir, "reset", "--hard", "origin/main"], check=True, timeout=10)
                    git_ok = True
                else:
                    os.makedirs(os.path.dirname(cache_dir), exist_ok=True)
                    if os.path.exists(cache_dir):
                        shutil.rmtree(cache_dir, ignore_errors=True)
                    proc.git(["clone", "--depth", "1", REMOTE_GIT_URL, cache_dir], check=True, timeout=20)
                    git_ok = True
            except (OSError, RuntimeError) as exc:
                print(f"   [Warning] git sync failed: {exc}; falling back to archive download...")

        if not git_ok:
            _download_and_extract_archive(cache_dir)

        if sys.platform == "win32":
            ps1_script = os.path.join(cache_dir, "install.ps1")
            cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps1_script, "-Target", "all"]
        else:
            sh_script = os.path.join(cache_dir, "install.sh")
            cmd = ["bash", sh_script]

        code = proc.run_passthrough(cmd)
        purge_legacy_global_skills()
        return code == 0
    except (OSError, RuntimeError) as e:
        print(f"   [ERROR] Failed to update global skills from GitHub: {e}")
        return False

def install_global_from_local(repo_root, dry_run=False):
    print("-> Installing skills locally from dev repository...")
    if dry_run:
        print("   [DRY-RUN] Would run install.ps1/install.sh from current dev repo.")
        return True
    try:
        if sys.platform == "win32":
            ps1_script = os.path.join(repo_root, "install.ps1")
            cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps1_script, "-Target", "all"]
        else:
            sh_script = os.path.join(repo_root, "install.sh")
            cmd = ["bash", sh_script]

        code = proc.run_passthrough(cmd)
        purge_legacy_global_skills()
        return code == 0
    except (OSError, RuntimeError) as e:
        print(f"   [ERROR] Local installer failed: {e}")
        return False

safe_relpath = repo.safe_relpath


def find_existing_agent_contexts(repo_root):
    """Installed contexts below `repo_root` (`repo.find_agent_contexts`), plus `repo_root`
    itself when its AGENTS.md carries the managed protocol block: an early install that kept
    no `.along/` state is still refreshed. A nested AGENTS.md is a folder guide, never a
    context. [bug--along-install-marker-ambiguous]
    """
    contexts = repo.find_agent_contexts(repo_root)
    root = os.path.abspath(repo_root)
    agents_md = os.path.join(root, "AGENTS.md")
    if root not in contexts and os.path.isfile(agents_md):
        with open(agents_md, "r", encoding="utf-8", errors="replace") as handle:
            if "BEGIN ALONG-PROTOCOL" in handle.read():
                contexts.insert(0, root)
    return contexts

def refresh_protocol_reference(ctx_dir, reference_text, profile):
    """Refresh the managed `.along/PROTOCOL.md`; False only on a write error.

    A hand-written file at that path (no managed marker) is left alone with a warning.
    Also cleans up legacy docs/topic--along-protocol.md if it carries the Along managed marker.
    [debt--agents-md-core-slimming, bug--protocol-leaks-into-docs]
    """
    path = os.path.join(ctx_dir, *scaffold.REFERENCE_DOC_RELPATH)
    existing = None
    if os.path.isfile(path):
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            existing = f.read()
    rendered = scaffold.render_protocol_reference(reference_text, profile)
    action = scaffold.reference_action(existing, rendered)
    if action == "foreign":
        print(f"   [WARN] {path} has no Along managed marker; protocol reference not written.", file=sys.stderr)
    elif action != "untouched":
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(rendered)
            rel_disp = repo.safe_relpath(path, ctx_dir)
            print(f"   [OK] {'Created' if action == 'create' else 'Refreshed'} protocol reference {rel_disp}.")
        except OSError as exc:
            print(f"   [WARN] Could not write {path}: {exc}", file=sys.stderr)
            return False

    # Prune legacy docs/topic--along-protocol.md if present and managed [bug--protocol-leaks-into-docs]
    legacy_path = os.path.join(ctx_dir, "docs", "topic--along-protocol.md")
    if os.path.isfile(legacy_path):
        try:
            with open(legacy_path, "r", encoding="utf-8", errors="ignore") as f:
                legacy_text = f.read()
            if scaffold.is_managed_reference(legacy_text):
                os.remove(legacy_path)
                print(f"   [OK] Pruned legacy protocol reference docs/topic--along-protocol.md (migrated to .along/PROTOCOL.md).")
            else:
                print(f"   [WARN] docs/topic--along-protocol.md has no Along managed marker; left untouched.", file=sys.stderr)
        except OSError as exc:
            print(f"   [WARN] Could not remove legacy {legacy_path}: {exc}", file=sys.stderr)

    return True


def apply_migration_to_context(ctx_dir, protocol_text, migrate_script, is_root=True, ancestor_root=None, dry_run=False, no_hooks=False, reference_text=None):
    context_ok = True
    rel_display = safe_relpath(ctx_dir, ancestor_root or ctx_dir)
    if rel_display in (".", ""):
        rel_display = "repository root"

    print(f"-> Updating agent context: {rel_display} ({ctx_dir})")
    if dry_run:
        print(f"   [DRY-RUN] Would refresh protocol block and run migration engine on {ctx_dir}.")
        return True


    ctx_dir = os.path.normpath(ctx_dir.strip())
    agents_md = os.path.join(ctx_dir, "AGENTS.md")

    # FULL at an architecture root, REF inside a nested folder of the same git working
    # tree; a submodule root is its own architecture root (alongkit.scaffold). The
    # active gate strictness profile shapes both the block and the reference article.
    from alongkit import profiles
    profile = profiles.resolve_active_profile(ctx_dir)
    block_info = scaffold.protocol_block_for(ctx_dir, protocol_text, profile=profile)
    block = block_info["block"]
    if block_info["variant"] == "FULL" and reference_text:
        if not refresh_protocol_reference(ctx_dir, reference_text, profile):
            context_ok = False

    if os.path.islink(agents_md) and not os.path.exists(agents_md):
        print(f"   [WARN] Broken symlink detected: {agents_md}; skipping AGENTS.md update for this context.", file=sys.stderr)
        context_ok = False
    elif os.path.isdir(agents_md):
        print(f"   [WARN] AGENTS.md is a directory, not a file: {agents_md}; skipping.", file=sys.stderr)
        context_ok = False
    elif os.path.exists(agents_md):
        try:
            with open(agents_md, "r", encoding="utf-8", errors="ignore") as f:
                existing = f.read()
            # Replaces the managed block in place; a hand-written file without markers
            # gets the block on top and keeps its text under `## Project specifics`.
            new_content = scaffold.merge_protocol_block(existing, block)
            with open(agents_md, "w", encoding="utf-8", newline="\n") as f:
                f.write(new_content)
            print(f"   [OK] Refreshed managed protocol block in {os.path.basename(agents_md)}.")
        except OSError as exc:
            print(f"   [WARN] Could not update {agents_md}: {exc}", file=sys.stderr)
            context_ok = False
    elif is_root:
        try:
            with open(agents_md, "w", encoding="utf-8", newline="\n") as f:
                f.write(scaffold.new_agents_md(block))
            print("   [OK] Created root AGENTS.md with managed protocol block.")
        except OSError as exc:
            print(f"   [WARN] Could not create {agents_md}: {exc}", file=sys.stderr)
            context_ok = False

    along_dir = os.path.join(ctx_dir, ".along")
    agents_dir = os.path.join(ctx_dir, ".agents")
    if os.path.isdir(along_dir) or os.path.isdir(agents_dir):
        if migrate_script:
            # The mode is stated explicitly. The migration engine defaults to a dry run
            # for any caller that is not a human at a terminal, precisely so that an
            # engine invoking it has to say which one it means
            # (`[bug--migration-deletes-destination-without-backup]`).
            mode_flag = "--dry-run" if dry_run else "--apply"
            print(f"   Executing migration engine in {rel_display} ({mode_flag})...")
            code = proc.run_passthrough([sys.executable, migrate_script, ctx_dir, mode_flag])
            if code != 0:
                print(f"   [WARN] Migration engine returned code {code} for {ctx_dir}")
                context_ok = False
        else:
            print("   [WARN] migrate_protocol.py not found; skipping entity structure migration.")

    # Unconditionally rewrite legacy inbound links in README.md and all Markdown files
    kb_script = locate_skill_script(ctx_dir, "along-kb-sync", "along_kb_sync.py")
    if kb_script:
        try:
            import along_kb_sync
            along_kb_sync.rewrite_inbound_links(ctx_dir, dry_run=dry_run)
        except (ImportError, AttributeError, OSError, RuntimeError):
            res_kb = proc.run_capture([sys.executable, kb_script, ctx_dir, *(["--check"] if dry_run else [])])
            if not res_kb.ok:
                print(f"   [WARN] Inbound link rewriting failed for {ctx_dir}: {res_kb.stderr.strip()}")
                context_ok = False

    # Recompile .along/ISSUES.md projection deterministically if entity issues exist
    along_issues_dir = os.path.join(ctx_dir, ".along", "ISSUES")
    if os.path.isdir(along_issues_dir) and not dry_run:
        exec_script = locate_skill_script(ctx_dir, "along-issue-sync", "along_exec.py")
        if exec_script:
            sync_res = proc.run_capture([sys.executable, exec_script, "issue", "sync"], cwd=ctx_dir)
            if not sync_res.ok:
                print(f"   [WARN] Issue sync failed for {ctx_dir}: {sync_res.stderr.strip()}")
                context_ok = False

    # Recompile .along/CONSTRAINTS.md from DECISIONS.md if it exists
    decisions_file = os.path.join(ctx_dir, ".along", "DECISIONS.md")
    if os.path.isfile(decisions_file) and not dry_run:
        try:
            from alongkit import entities
            out_path = entities.sync_constraints(ctx_dir)
            if out_path:
                print(f"   Recompiled {os.path.relpath(out_path, ctx_dir)}")
        except (OSError, ValueError) as e:
            print(f"   [WARN] Could not recompile CONSTRAINTS.md: {e}")

    # Automatically attach or prune language rule packs for the context
    if not dry_run:
        try:
            from alongkit import rules
            rules.attach_rules(ctx_dir)
        except (OSError, ValueError) as e:
            print(f"   [WARN] Could not attach rule packs for {ctx_dir}: {e}")

    # Register Along merge drivers (idempotent). Root context only: the managed
    # `**/` patterns in the root .gitattributes already cover subproject .along/ folders.
    if is_root and not dry_run:
        try:
            from alongkit import merge as along_merge, textio
            attr_path = os.path.join(ctx_dir, ".gitattributes")
            before_attrs = textio.read_text(attr_path, strict=False) if os.path.isfile(attr_path) else ""
            report = along_merge.setup(ctx_dir)
            if report["git"] and (report["config_changed"] or report["gitattributes_changed"]
                                  or report.get("info_attributes_changed")):
                print("   [OK] Refreshed Git auto-merge protection (.gitattributes -merge) "
                      "and merge driver bindings (along git setup)")
                if report.get("gitattributes_changed"):
                    after_attrs = textio.read_text(attr_path, strict=False) if os.path.isfile(attr_path) else ""
                    if "along-projection" in before_attrs or "along-frontmatter" in before_attrs:
                        print("   [Notice] Updated .gitattributes merge drivers from custom merge driver (merge=along-*) "
                              "to -merge (fail-closed protection). Rationale: Projections and structured state must "
                              "be regenerated via Along CLI sync engines (e.g. 'along kb sync') rather than Git "
                              "auto-merges to prevent syntax corruption.")
                    else:
                        print("   [Notice] Configured -merge protection in .gitattributes for .along/ state and "
                              "projections to guarantee file integrity across branches.")
        except (OSError, ValueError) as e:
            print(f"   [WARN] Could not register Along merge drivers: {e}")

    # Purge any legacy spurious local hooks or workaround scripts from consumer context
    if not dry_run:
        try:
            from alongkit.hooks.config import purge_local_along_hooks
            purged = purge_local_along_hooks(ctx_dir)
            for item in purged:
                print(f"   [OK] Cleaned legacy hook: {item}")
        except (ImportError, OSError, ValueError) as e:
            print(f"   [WARN] Could not clean legacy local hooks for {ctx_dir}: {e}")

    return context_ok


def find_uninitialized_subprojects(repo_root, contexts):
    """Nested git repositories (repository, submodule, worktree) without an Along context.

    A package manifest is not a subproject: only a nested `.git` can be one without the user
    saying so. [ADR-2026-10-06--subproject-boundary-is-git-or-explicit-init]
    """
    context_set = set(os.path.abspath(c) for c in contexts)
    abs_repo = os.path.abspath(repo_root)
    nested = repo.find_nested_git_roots(repo_root)
    uninit = [p for p in nested if p != abs_repo and p not in context_set]
    uninit.sort(key=lambda p: (len(p.split(os.sep)), p))
    return uninit

def locate_skill_script(repo_root: str, skill_folder: str, script_name: str) -> Optional[str]:
    """Locate an engine in the repository, next to this file, or in a global install."""
    return repo.resolve_tool_script(script_name, repo_root, skill_folder=skill_folder)


def execute_post_update_syncs(contexts: list, repo_root: str, do_kb: bool, do_dep: bool, do_hist: bool, do_graph: bool = False) -> bool:
    """Executes requested post-update sync engines across all discovered contexts."""
    all_ok = True
    if do_kb:
        kb_script = locate_skill_script(repo_root, "along-kb-sync", "along_kb_sync.py")
        if kb_script:
            for ctx in contexts:
                rel = safe_relpath(ctx, repo_root)
                print(f"\n-> Running Knowledge Base sync (/along-kb-sync) in {rel if rel not in ('.', '') else '<root>'}...")
                code = proc.run_passthrough([sys.executable, kb_script, ctx])
                if code != 0:
                    print(f"   [WARN] KB sync returned exit code {code}", file=sys.stderr)
                    all_ok = False

    if do_dep:
        dep_script = locate_skill_script(repo_root, "along-dep-scan", "along_dep_scan.py")
        if dep_script:
            print(f"\n-> Running Dependencies & Submodules scan (/along-dep-scan)...")
            code = proc.run_passthrough([sys.executable, dep_script, "--root", repo_root])
            if code != 0:
                print(f"   [WARN] Dependency scan returned exit code {code}", file=sys.stderr)
                all_ok = False

    if do_hist:
        hist_script = locate_skill_script(repo_root, "along-history-sync", "along_history_sync.py")
        if hist_script:
            print(f"\n-> Running Git History reconciliation (/along-history-sync)...")
            code = proc.run_passthrough([sys.executable, hist_script, repo_root, "--synthesize"])
            if code != 0:
                print(f"   [WARN] History sync returned exit code {code}", file=sys.stderr)
                all_ok = False

    if do_graph:
        graph_script = locate_skill_script(repo_root, "along-graph-sync", "along_graph_sync.py")
        if graph_script:
            print(f"\n-> Running Code Intelligence Graph sync (/along-graph-sync)...")
            code = proc.run_passthrough([sys.executable, graph_script, "--repo", repo_root, "--optional"])
            if code != 0:
                print(f"   [WARN] Graph sync returned exit code {code}", file=sys.stderr)
                all_ok = False
    return all_ok


def run_update(repo_root, check_only=False, dry_run=False, force=False, local_only=False,
               sync_global=False,
               do_kb_sync=False, do_dep_scan=False, do_history_sync=False, do_graph_sync=False,
               verbose=False, no_hooks=False, recursive=False, auto_commit=False):
    repo_root = os.path.abspath(repo_root)
    print("==================================================")
    print("-> ALONG One-Liner Updater (/along-update)")
    print(f"   Target Repository: {repo_root}")
    print("==================================================")

    v_repo_str = detect_repo_version(repo_root, verbose=verbose)
    v_global_str = detect_global_version(verbose=verbose)
    v_remote_str = None if local_only else detect_remote_version(verbose=verbose)

    v_repo = parse_semver(v_repo_str) if v_repo_str else (0, 0, 0)
    v_global = parse_semver(v_global_str) if v_global_str else (0, 0, 0)
    v_remote = parse_semver(v_remote_str) if v_remote_str else (0, 0, 0)

    print(f"   Repository Version: v{v_repo_str or 'none'}")
    print(f"   Global Version:     v{v_global_str or 'none'}")
    print(f"   Remote Git Version: v{v_remote_str or ('skipped' if local_only else 'unreachable')}")
    print("--------------------------------------------------")

    if check_only:
        print("-> [Check-Only Mode] No modifications made.")
        return True

    # Pre-flight: recursively purge legacy local hooks across repository and subprojects
    if not dry_run:
        try:
            from alongkit.hooks.config import purge_local_along_hooks
            purged = purge_local_along_hooks(repo_root, recursive=True)
            for p in purged:
                if verbose:
                    print(f"   [Pre-flight] Cleaned legacy hook: {p}")
        except (OSError, ValueError, RuntimeError) as exc:
            if verbose:
                print(f"   [Warning] Pre-flight hook purge: {exc}", file=sys.stderr)

    is_dev = is_dev_repo(repo_root)

    if sync_global:
        if is_dev:
            print("-> [Global Sync Requested] Installing skills locally from dev repository...")
            install_global_from_local(repo_root, dry_run=dry_run)
        else:
            if v_remote > v_global or (force and v_remote > (0, 0, 0)):
                print(f"-> Remote version (v{v_remote_str}) is newer than global (v{v_global_str}).")
                success = update_global_from_git(dry_run=dry_run)
                if not success:
                    print("   [WARN] Falling back to existing global installation.")
                elif not dry_run and os.environ.get("ALONG_UPDATE_SELF_EXEC") != "1":
                    print("-> [Self-Exec] Re-executing updater with newly installed global tools...")
                    env = dict(os.environ)
                    env["ALONG_UPDATE_SELF_EXEC"] = "1"
                    os.execve(sys.executable, [sys.executable] + sys.argv, env)
            elif v_global > (0, 0, 0):
                print(f"-> Global installation (v{v_global_str}) is up-to-date.")
            else:
                if v_remote > (0, 0, 0):
                    print("-> No global installation detected. Installing from remote git...")
                    update_global_from_git(dry_run=dry_run)
                    if not dry_run and os.environ.get("ALONG_UPDATE_SELF_EXEC") != "1":
                        print("-> [Self-Exec] Re-executing updater with newly installed global tools...")
                        env = dict(os.environ)
                        env["ALONG_UPDATE_SELF_EXEC"] = "1"
                        os.execve(sys.executable, [sys.executable] + sys.argv, env)
                else:
                    print("   [ERROR] No global installation and remote is unreachable.")
                    return False
    else:
        if is_dev:
            print("-> [Dev Repo Detected] Operating in isolated repository mode (global skills untouched).")
        else:
            print("-> [Isolated Mode] Updating repository context (pass --global to synchronize host skills).")

    # Runs on every update, not only when a newer release is installed: an up-to-date
    # install still has to keep AI co-author trailers off [gate: commit-no-ai-coauthor].
    if not no_hooks:
        try:
            from alongkit.hooks.config import reconcile_attribution
            for status, msg in reconcile_attribution(dry_run=dry_run, repo_root=repo_root):
                if status != "present" or verbose:
                    print(f"-> [Attribution] {msg}")
        except (ImportError, OSError, ValueError) as exc:
            print(f"   [Warning] Attribution reconcile skipped: {exc}", file=sys.stderr)

    protocol_src = None
    local_proto = os.path.join(repo_root, "skills", "along-init", "protocol.md")
    if not os.path.exists(local_proto):
        local_proto = os.path.join(repo_root, "skills", "init-agents", "protocol.md")
        
    if os.path.exists(local_proto):
        protocol_src = local_proto
    else:
        for p in get_source_protocol_paths() + get_global_skill_paths():
            if os.path.exists(p):
                protocol_src = p
                break

    if not protocol_src:
        print("   [ERROR] Could not locate protocol.md in local repo, ALONG_PROTOCOL_SOURCE, the updater checkout, or global skills.", file=sys.stderr)
        return False

    with open(protocol_src, "r", encoding="utf-8") as f:
        protocol_text = f.read().strip()
    reference_text = None
    reference_src = scaffold.reference_source_for(protocol_src)
    if reference_src:
        with open(reference_src, "r", encoding="utf-8") as f:
            reference_text = f.read()

    migrate_script = None
    local_mig = os.path.join(repo_root, "scripts", "migrate_protocol.py")
    if os.path.exists(local_mig):
        migrate_script = local_mig
    else:
        user_home = os.path.expanduser("~")
        cand_scripts = [
            os.path.join(user_home, ".along", "bin", "migrate_protocol.py"),
            os.path.join(user_home, ".gemini", "config", "skills", "along-init", "migrate_protocol.py"),
            os.path.join(user_home, ".claude", "skills", "along-init", "migrate_protocol.py"),
            os.path.join(user_home, ".codex", "skills", "along-init", "migrate_protocol.py"),
            os.path.join(user_home, ".config", "opencode", "actdim-along", "migrate_protocol.py"),
        ]
        for c in cand_scripts:
            if os.path.exists(c):
                migrate_script = c
                break
    migrate_script = repo.resolve_tool_script("migrate_protocol.py", repo_root, skill_folder="along-init")

    print("-> Discovering active agent contexts in repository...")
    contexts = find_existing_agent_contexts(repo_root)

    if not contexts:
        print("   [Note] No existing AGENTS.md, .along/, or .agents/ found in repository.")
        print("   Run /along-init to scaffold agent context.")
        return True

    print(f"   Found {len(contexts)} active agent context(s):")
    for c in contexts:
        rel = safe_relpath(c, repo_root)
        print(f"     - {rel if rel not in ('.', '') else '<root>'}")

    root_context = repo_root if repo_root in contexts else contexts[0]

    all_contexts_ok = True
    for ctx in contexts:
        is_root = (ctx == root_context)
        ancestor = root_context if not is_root else None
        try:
            ok = apply_migration_to_context(
                ctx_dir=ctx,
                protocol_text=protocol_text,
                migrate_script=migrate_script,
                is_root=is_root,
                ancestor_root=ancestor,
                dry_run=dry_run,
                no_hooks=no_hooks,
                reference_text=reference_text
            )
            if not ok:
                all_contexts_ok = False
        except (OSError, RuntimeError, ValueError, KeyError, AttributeError) as exc:
            rel = safe_relpath(ctx, repo_root)
            print(f"   [ERROR] Context update failed for {rel if rel not in ('.', '') else '<root>'}: {exc}", file=sys.stderr)
            all_contexts_ok = False

    # Post-update sync execution: interactive prompt if in terminal, or follow CLI flags
    if not (do_kb_sync or do_dep_scan or do_history_sync) and sys.stdin.isatty() and not (check_only or dry_run):
        print("\n==================================================")
        print("-> Interactive Post-Update Operations:")
        try:
            ans_kb = input("   [?] Compile Knowledge Base in docs/ (/along-kb-sync)? [y/N]: ").strip().lower()
            if ans_kb in ('y', 'yes'):
                do_kb_sync = True

            ans_dep = input("   [?] Scan project dependencies for AI guidelines (/along-dep-scan)? [y/N]: ").strip().lower()
            if ans_dep in ('y', 'yes'):
                do_dep_scan = True

            ans_hist = input("   [?] Reconcile Git history into .along/ (/along-history-sync)? [y/N]: ").strip().lower()
            if ans_hist in ('y', 'yes'):
                do_history_sync = True
        except (EOFError, KeyboardInterrupt):
            pass
        print("==================================================")

    sync_ok = True
    if do_kb_sync or do_dep_scan or do_history_sync or do_graph_sync:
        sync_ok = execute_post_update_syncs(contexts, repo_root, do_kb_sync, do_dep_scan, do_history_sync, do_graph_sync)
    else:
        print("\n==================================================")
        print("-> Recommended Next Steps (Optional Onboarding & Sync):")
        print("   1. /along-kb-sync      : Ingest & compile Knowledge Base in docs/ with in-place provenance and llms.txt")
        print("   2. /along-dep-scan     : Discover multi-project AI guidelines into docs/topic--dependencies.md")
        print("   3. /along-history-sync : Reconcile unmapped Git commit history into .along/ entities")
        print("   4. /along-graph-sync   : Build or update code intelligence graph (code-review-graph)")
        print("   5. /along-dash         : Launch executive dashboard & dependency graph")
        print("==================================================")

    # Nested git repositories without a context: informational only. The update never
    # creates a context, and a package manifest alone is not a subproject.
    uninit = find_uninitialized_subprojects(repo_root, contexts)
    if uninit:
        print(f"\n-> Note: {len(uninit)} nested git repositor(y/ies) without an Along context:")
        for u in uninit:
            rel = safe_relpath(u, repo_root)
            print(f"     - {rel} (run 'along init' there only if it should keep its own board)")

    # Scan for empty scaffold stubs or incomplete criteria across updated contexts
    try:
        stub_issues = entities.audit_stub_issues(repo_root)
        if stub_issues:
            print(f"\n-> [Notice] Detected {len(stub_issues)} stub or incomplete issue(s) across .along/ISSUES/:")
            for si in stub_issues:
                print(f"     - {si['path']} ({si['status']}): {si['reasons'][0]}")
            print("   Remediation advice:")
            print("     - Reopen and populate: along issue reopen <slug>")
            print("     - Cancel unneeded stubs: along issue done <slug> --status cancelled")
    except (OSError, ValueError, KeyError):
        pass

    if not dry_run and recursive:
        from alongkit import version, migration, textio
        for ctx in contexts:
            sdir = repo.state_dir(ctx)
            if os.path.isdir(sdir):
                pv_path = os.path.join(sdir, migration.STATE_FILENAME)
                try:
                    textio.write_text(pv_path, f"{version.CURRENT_PROTOCOL_VERSION}\n", newline="\n")
                    migration.write_layout_revision(sdir)
                except OSError:
                    pass

    if auto_commit and not dry_run:
        from alongkit import version
        print("\n-> Auto-committing protocol updates across submodules...")
        committed = lifecycle.auto_commit_submodule_protocol_updates(repo_root, contexts, version.CURRENT_PROTOCOL_VERSION)
        if committed:
            print(f"-> [OK] Successfully auto-committed protocol updates across {len(committed)} submodule(s).")
        else:
            print("-> [Notice] No dirty submodules required protocol auto-commit.")

    if not all_contexts_ok or not sync_ok:
        print("\n[Error] Update completed with errors.\n", file=sys.stderr)
        return False

    print(f"-> [OK] Successfully updated {len(contexts)} agent context(s) across repository!\n")
    return True

if __name__ == "__main__":
    if any(a in sys.argv for a in ("-h", "--help")):
        print(__doc__.strip())
        sys.exit(0)

    target = os.getcwd()
    check_only_flag = "--check-only" in sys.argv
    dry_run_flag = "--dry-run" in sys.argv
    force_flag = "--force" in sys.argv
    local_only_flag = "--local-only" in sys.argv
    global_flag = "--global" in sys.argv or "--sync-global" in sys.argv
    verbose_flag = any(a in sys.argv for a in ("-v", "--verbose", "--debug"))
    recursive_flag = "--recursive" in sys.argv or "-r" in sys.argv
    commit_flag = "--commit" in sys.argv
    
    all_sync_flag = "--all-sync" in sys.argv
    kb_sync_flag = "--kb-sync" in sys.argv or all_sync_flag
    dep_scan_flag = "--dep-scan" in sys.argv or all_sync_flag
    history_sync_flag = "--history-sync" in sys.argv or all_sync_flag
    graph_sync_flag = ("--graph-sync" in sys.argv or "--graph-build" in sys.argv) or all_sync_flag
    no_hooks_flag = "--no-hooks" in sys.argv

    args = [a for a in sys.argv[1:] if not a.startswith("--") and not a.startswith("-")]
    if args:
        target = args[0]

    success = run_update(
        target,
        check_only=check_only_flag,
        dry_run=dry_run_flag,
        force=force_flag,
        local_only=local_only_flag,
        sync_global=global_flag,
        do_kb_sync=kb_sync_flag,
        do_dep_scan=dep_scan_flag,
        do_history_sync=history_sync_flag,
        do_graph_sync=graph_sync_flag,
        verbose=verbose_flag,
        no_hooks=no_hooks_flag,
        recursive=recursive_flag,
        auto_commit=commit_flag,
    )
    if check_only_flag:
        sys.exit(0)
    sys.exit(0 if success else 1)
