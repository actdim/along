#!/usr/bin/env python3
"""
along_version_bump.py - Universal Project Version Bumper & Release Pipeline for Along.

Supports:
- Execution of project-specific `.along/scripts/bump_version.py` (if present)
- Auto-detection and synthesis for Node.js (package.json), Python (pyproject.toml/setup.py),
  Rust (Cargo.toml), .NET (Directory.Build.props/*.csproj), and generic VERSION files.
- Development mode for actdim/along protocol repo.
- Interactive fallback guidance if stack is custom/ambiguous.
- Milestone reconciliation, CHANGELOG entry, release commit, and annotated tag.

Order of operations, and why it is this order
--------------------------------------------
Every gate runs BEFORE the first byte is written: the tests, the typography check, and the
Markdown link check. The engine used to bump the version, rewrite the whole tree with the
sanitizer, flip milestone files to `completed`, regenerate the dashboard, and only then run
the tests - and only when `--commit` was passed, so a plain `patch` verified nothing at all.
A failing gate printed "Release aborted" and exited 1 over a tree that was already
half-released, with no way back. See
`[bug--release-engine-mutates-before-tests-and-reinstalls-globals]`.

The mutations that follow the gates go through `alongkit.transaction.FileTransaction`, so a
failure anywhere up to the git commit restores every file byte for byte and reports what it
put back. Once the commit exists there is nothing safe to undo, so the transaction closes.

A release no longer reinstalls the machine's global agent configuration. It used to run
`install.ps1 -Target all` at the end of every bump: that deletes and recreates
`~/.claude/rules` (destroying user-authored rules), recopies skill folders for four
providers, and edits MCP configuration - with the output captured and the exit code
ignored, so the success line printed even when the install failed. Installing globally is
`/along-update` or the installer, run by a human who meant it.

The typography step verifies and aborts; it does not rewrite the tree. Pass
`--fix-typography` to opt into the rewrite, which is then applied inside the transaction so
a later abort restores it. See `[bug--typography-sanitizer-destroys-non-utf8-files]`.
"""

import sys
import os
import re
import json
import glob
import shutil
import argparse
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from alongkit import bootstrap
bootstrap.ensure_deps()


from alongkit import (bypass, enginefit, entities, frontmatter, gates, gitgates, history, migration, proc, provenance, repo,
                      sanitizer, semver, testruns, textio, transaction, version)

#: Label every gate and abort message carries, so the source of a failure is unambiguous.
GATE_LABEL = "Release Quality Gate"


class ReleaseAborted(RuntimeError):
    """A release step failed. `main` rolls the transaction back and exits non-zero.

    Nothing in this engine calls `sys.exit` past the argument parsing: an exit would
    skip the rollback and leave exactly the half-released tree this issue is about.
    """


def calculate_next_version(current_v, bump_type):
    """Next version string, or an abort the caller cannot recover from."""
    try:
        return semver.calculate_next(current_v, bump_type)
    except ValueError as exc:
        raise ReleaseAborted(str(exc)) from exc

def is_along_dev_repo(repo_root):
    return (
        os.path.exists(os.path.join(repo_root, "skills", "along-init", "protocol.md")) and
        os.path.exists(os.path.join(repo_root, "scripts", "along_update.py"))
    )


def rewrite_version_in_file(tx, path, substitutions):
    """Apply `(pattern, replacement)` pairs to `path` through the transaction.

    True when the file changed. The read is strict UTF-8 and the write adds no BOM and
    preserves the file's line endings, so a version bump never becomes an encoding
    change; a file that is not valid UTF-8 aborts the release instead of being rewritten
    lossily, which is the defect `[bug--typography-sanitizer-destroys-non-utf8-files]`
    documents for the sanitizer.
    """
    if not os.path.exists(path):
        return False
    try:
        original = textio.read_text(path, strict=True)
    except (OSError, UnicodeDecodeError) as exc:
        raise ReleaseAborted(f"cannot read {repo.safe_relpath(path, tx.root)}: {exc}") from exc

    updated = original
    for pattern, replacement in substitutions:
        updated = re.sub(pattern, replacement, updated)
    if updated == original:
        return False
    tx.write(path, updated)
    return True


def _read_version_constant(repo_root, const_name, fallback):
    """Read a version constant from `<repo_root>/scripts/alongkit/version.py`."""
    version_file = os.path.join(repo_root, "scripts", "alongkit", "version.py")
    if os.path.exists(version_file):
        content = textio.read_text(version_file, strict=True)
        m = re.search(rf'^{const_name}\s*=\s*"(\d+\.\d+\.\d+)"', content, re.MULTILINE)
        if m:
            return m.group(1)
    return fallback


def bump_along_dev_repo(repo_root, new_toolchain_version, tx, new_protocol_version=None):
    """Bump toolchain and/or protocol versions across actdim/along internal files."""
    modified_files = []

    def apply(path, substitutions):
        if rewrite_version_in_file(tx, path, substitutions):
            modified_files.append(path)

    version_py = os.path.join(repo_root, "scripts", "alongkit", "version.py")

    if new_toolchain_version:
        apply(version_py, [
            (r'CURRENT_VERSION = "\d+\.\d+\.\d+"', f'CURRENT_VERSION = "{new_toolchain_version}"'),
        ])
        apply(os.path.join(repo_root, "README.md"), [
            (r'# (?:ActDim )?Along \(v\d+\.\d+\.\d+\)', f'# ActDim Along (v{new_toolchain_version})'),
        ])
        apply(os.path.join(repo_root, "llms-full.txt"), [
            (r'(?:ActDim )?Along \(v\d+\.\d+\.\d+\)', f'ActDim Along (v{new_toolchain_version})'),
        ])
        for pkg_file in ["package.json", os.path.join("packages", "dashboard-ui", "package.json")]:
            apply(os.path.join(repo_root, pkg_file),
                  [(r'"version":\s*"\d+\.\d+\.\d+"', f'"version": "{new_toolchain_version}"')])

    if new_protocol_version:
        protocol_line = (r'# ALONG-PROTOCOL v\d+\.\d+\.\d+', f'# ALONG-PROTOCOL v{new_protocol_version}')
        protocol_mention = (r'ALONG-PROTOCOL v\d+\.\d+\.\d+', f'ALONG-PROTOCOL v{new_protocol_version}')

        apply(os.path.join(repo_root, "skills", "along-init", "protocol.md"), [protocol_line])
        apply(os.path.join(repo_root, "AGENTS.md"), [protocol_line])
        apply(os.path.join(repo_root, "README.md"), [protocol_mention])
        apply(version_py, [
            (r'CURRENT_PROTOCOL_VERSION = "\d+\.\d+\.\d+"',
             f'CURRENT_PROTOCOL_VERSION = "{new_protocol_version}"'),
        ])

        along_state_dir = os.path.join(repo_root, ".along")
        if os.path.isdir(along_state_dir):
            proto_state_file = os.path.join(along_state_dir, ".protocol-version")
            tx.write(proto_state_file, f"{new_protocol_version}\n")
            modified_files.append(proto_state_file)
            layout_file = migration.layout_revision_path(along_state_dir)
            tx.write(layout_file, migration.layout_revision_text())
            modified_files.append(layout_file)
            vision_file = os.path.join(along_state_dir, "VISION.md")
            apply(vision_file, [
                (r'(?m)^protocol_version:\s*"?\d+\.\d+\.\d+"?',
                 f'protocol_version: "{new_protocol_version}"'),
            ])

        apply(os.path.join(repo_root, "llms-full.txt"), [protocol_mention])

        docs_dir = os.path.join(repo_root, "docs")
        if os.path.isdir(docs_dir):
            for doc_file in glob.glob(os.path.join(docs_dir, "topic--*.md")):
                apply(doc_file, [protocol_mention])

    if modified_files:
        rel_mods = [repo.canonical_relpath(p, repo_root) for p in modified_files]
        drifted_by_topic = {}
        for topic_rel, src_rel, _rec, _act in provenance.drift_for(repo_root, rel_mods):
            drifted_by_topic.setdefault(topic_rel, []).append(src_rel)
        for topic_rel, src_list in drifted_by_topic.items():
            topic_full = os.path.join(repo_root, topic_rel)
            ctx_dir = os.path.dirname(os.path.dirname(topic_full))
            src_candidates = list(src_list)
            for src_rel in src_list:
                rel_ctx = os.path.relpath(os.path.join(repo_root, src_rel), ctx_dir).replace("\\", "/")
                if rel_ctx not in src_candidates:
                    src_candidates.append(rel_ctx)
            tx.protect(topic_full)
            _, accepted = provenance.accept(repo_root, topic_rel, sources=src_candidates)
            if accepted and topic_full not in modified_files:
                modified_files.append(topic_full)

    return modified_files

def synthesize_script(script_path, content, tx=None):
    if tx is not None:
        tx.protect(script_path)
    os.makedirs(os.path.dirname(script_path), exist_ok=True)
    textio.write_text(script_path, content)
    try:
        os.chmod(script_path, 0o755)
    except OSError:
        pass
    print(f"-> Generated project-specific version bumper in: {script_path}")

def detect_and_bump_project(repo_root, bump_arg, tx, protocol_bump=None):
    """Write the new version into this project's manifests. Returns the new version.

    Every write goes through `tx`, so a failure in a later release step restores the
    manifests. The one exception is a project's own `.along/scripts/bump_version.py`,
    whose writes this engine cannot see; that is recorded on the transaction and named in
    the rollback report rather than being quietly assumed to be undone.
    """
    custom_script = os.path.join(repo.state_dir(repo_root), "scripts", "bump_version.py")
    if os.path.exists(custom_script):
        if protocol_bump is not None:
            raise ReleaseAborted("--protocol is only supported in the Along development repository.")
        print(f"-> Executing custom project script: {custom_script} {bump_arg}")
        tx.mark_unrestorable(
            f"{repo.safe_relpath(custom_script, repo_root)} wrote paths this engine "
            "cannot see; inspect `git status` and revert them by hand if needed")
        res = proc.run_python([custom_script, bump_arg], cwd=repo_root)
        if res.returncode != 0:
            raise ReleaseAborted(f"custom bump script failed:\n{res.stderr.strip()}")
        print(res.stdout.strip())
        # Try extracting new version from stdout
        m = re.search(r'(?:v?(\d+\.\d+\.\d+))', res.stdout)
        return m.group(1) if m else None

    # Check Along Dev Repo
    if is_along_dev_repo(repo_root):
        new_toolchain_v = None
        new_protocol_v = None
        if bump_arg is not None:
            cur_v = _read_version_constant(repo_root, "CURRENT_VERSION", version.CURRENT_VERSION)
            new_toolchain_v = calculate_next_version(cur_v, bump_arg)
            print(f"-> [Along Dev Mode] Toolchain: v{cur_v} -> v{new_toolchain_v}")
        if protocol_bump is not None:
            cur_pv = _read_version_constant(repo_root, "CURRENT_PROTOCOL_VERSION", version.CURRENT_PROTOCOL_VERSION)
            new_protocol_v = calculate_next_version(cur_pv, protocol_bump)
            print(f"-> [Along Dev Mode] Protocol:  v{cur_pv} -> v{new_protocol_v}")
        files = bump_along_dev_repo(repo_root, new_toolchain_v, tx, new_protocol_version=new_protocol_v)
        print(f"-> [Along Dev Mode] Updated {len(files)} internal file(s).")
        return new_toolchain_v or new_protocol_v

    if protocol_bump is not None:
        raise ReleaseAborted("--protocol is only supported in the Along development repository.")

    # Node.js Project (package.json)
    pkg_json = os.path.join(repo_root, "package.json")
    if os.path.exists(pkg_json):
        try:
            with open(pkg_json, "r", encoding="utf-8") as f:
                data = json.load(f)
            cur_v = data.get("version", "1.0.0")
            new_v = calculate_next_version(cur_v, bump_arg)
            data["version"] = new_v
            tx.write(pkg_json, json.dumps(data, indent=2) + "\n")

            # package-lock.json
            pkg_lock = os.path.join(repo_root, "package-lock.json")
            if os.path.exists(pkg_lock):
                with open(pkg_lock, "r", encoding="utf-8") as f:
                    lock_data = json.load(f)
                lock_data["version"] = new_v
                if "packages" in lock_data and "" in lock_data["packages"]:
                    lock_data["packages"][""]["version"] = new_v
                tx.write(pkg_lock, json.dumps(lock_data, indent=2) + "\n")

            # Synthesize script for future runs
            synthesize_script(custom_script, f'''#!/usr/bin/env python3
import sys, json, os, re

def main():
    bump_arg = sys.argv[1] if len(sys.argv) > 1 else "patch"
    repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    pkg_json = os.path.join(repo_root, "package.json")
    with open(pkg_json, "r", encoding="utf-8") as f: data = json.load(f)
    cur_v = data.get("version", "1.0.0")
    # semver calc
    parts = [int(p) for p in cur_v.split(".")]
    if bump_arg == "patch": next_v = f"{{parts[0]}}.{{parts[1]}}.{{parts[2]+1}}"
    elif bump_arg == "minor": next_v = f"{{parts[0]}}.{{parts[1]+1}}.0"
    elif bump_arg == "major": next_v = f"{{parts[0]+1}}.0.0"
    else: next_v = bump_arg.lstrip("v")
    data["version"] = next_v
    with open(pkg_json, "w", encoding="utf-8", newline="\\n") as f: json.dump(data, f, indent=2); f.write("\\n")
    print(f"Bumped package.json: v{{cur_v}} -> v{{next_v}}")

if __name__ == "__main__":
    main()
''', tx)
            print(f"-> [Node.js] Bumped package.json: v{cur_v} -> v{new_v}")
            return new_v
        except (OSError, ValueError, KeyError) as exc:
            raise ReleaseAborted(f"failed to bump package.json: {exc}") from exc

    # Python Project (pyproject.toml)
    pyproject = os.path.join(repo_root, "pyproject.toml")
    if os.path.exists(pyproject):
        try:
            with open(pyproject, "r", encoding="utf-8") as f:
                c = f.read()
            m = re.search(r'version\s*=\s*["\'](\d+\.\d+\.\d+.*?)["\']', c)
            if m:
                cur_v = m.group(1)
                new_v = calculate_next_version(cur_v, bump_arg)
                u = re.sub(r'version\s*=\s*["\'](\d+\.\d+\.\d+.*?)["\']', f'version = "{new_v}"', c, count=1)
                tx.write(pyproject, u)
                synthesize_script(custom_script, f'''#!/usr/bin/env python3
import sys, os, re

def main():
    bump_arg = sys.argv[1] if len(sys.argv) > 1 else "patch"
    repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    pyproject = os.path.join(repo_root, "pyproject.toml")
    with open(pyproject, "r", encoding="utf-8") as f: c = f.read()
    m = re.search(r'version\\s*=\\s*["\\'](\\d+\\.\\d+\\.\\d+.*?)["\\']', c)
    cur_v = m.group(1) if m else "1.0.0"
    parts = [int(p) for p in cur_v.split("-")[0].split(".")]
    if bump_arg == "patch": next_v = f"{{parts[0]}}.{{parts[1]}}.{{parts[2]+1}}"
    elif bump_arg == "minor": next_v = f"{{parts[0]}}.{{parts[1]+1}}.0"
    elif bump_arg == "major": next_v = f"{{parts[0]+1}}.0.0"
    else: next_v = bump_arg.lstrip("v")
    u = re.sub(r'version\\s*=\\s*["\\'](\\d+\\.\\d+\\.\\d+.*?)["\\']', f'version = "{{next_v}}"', c, count=1)
    with open(pyproject, "w", encoding="utf-8", newline="\\n") as f: f.write(u)
    print(f"Bumped pyproject.toml: v{{cur_v}} -> v{{next_v}}")

if __name__ == "__main__":
    main()
''', tx)
                print(f"-> [Python] Bumped pyproject.toml: v{cur_v} -> v{new_v}")
                return new_v
        except (OSError, ValueError) as exc:
            raise ReleaseAborted(f"failed to bump pyproject.toml: {exc}") from exc

    # Rust Project (Cargo.toml)
    cargo_toml = os.path.join(repo_root, "Cargo.toml")
    if os.path.exists(cargo_toml):
        try:
            with open(cargo_toml, "r", encoding="utf-8") as f: c = f.read()
            m = re.search(r'\[package\][\s\S]*?version\s*=\s*["\'](\d+\.\d+\.\d+.*?)["\']', c)
            if m:
                cur_v = m.group(1)
                new_v = calculate_next_version(cur_v, bump_arg)
                u = re.sub(r'version\s*=\s*["\']' + re.escape(cur_v) + r'["\']', f'version = "{new_v}"', c, count=1)
                tx.write(cargo_toml, u)
                synthesize_script(custom_script, f'''#!/usr/bin/env python3
import sys, os, re

def main():
    bump_arg = sys.argv[1] if len(sys.argv) > 1 else "patch"
    repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    cargo = os.path.join(repo_root, "Cargo.toml")
    with open(cargo, "r", encoding="utf-8") as f: c = f.read()
    m = re.search(r'\\[package\\][\\s\\S]*?version\\s*=\\s*["\\'](\\d+\\.\\d+\\.\\d+.*?)["\\']', c)
    cur_v = m.group(1) if m else "1.0.0"
    parts = [int(p) for p in cur_v.split("-")[0].split(".")]
    if bump_arg == "patch": next_v = f"{{parts[0]}}.{{parts[1]}}.{{parts[2]+1}}"
    elif bump_arg == "minor": next_v = f"{{parts[0]}}.{{parts[1]+1}}.0"
    elif bump_arg == "major": next_v = f"{{parts[0]+1}}.0.0"
    else: next_v = bump_arg.lstrip("v")
    u = re.sub(r'version\\s*=\\s*["\\']' + re.escape(cur_v) + r'["\\']', f'version = "{{next_v}}"', c, count=1)
    with open(cargo, "w", encoding="utf-8", newline="\\n") as f: f.write(u)
    print(f"Bumped Cargo.toml: v{{cur_v}} -> v{{next_v}}")

if __name__ == "__main__":
    main()
''', tx)
                print(f"-> [Rust] Bumped Cargo.toml: v{cur_v} -> v{new_v}")
                return new_v
        except (OSError, ValueError) as exc:
            raise ReleaseAborted(f"failed to bump Cargo.toml: {exc}") from exc

    # Generic VERSION file
    version_file = os.path.join(repo_root, "VERSION")
    if os.path.exists(version_file):
        with open(version_file, "r", encoding="utf-8") as f: cur_v = f.read().strip()
        new_v = calculate_next_version(cur_v, bump_arg)
        tx.write(version_file, new_v + "\n")
        print(f"-> [Generic] Bumped VERSION file: v{cur_v} -> v{new_v}")
        return new_v

    # Fallback / Ambiguous guidance
    print("=" * 60)
    print("[Notice] Could not auto-detect project version manifest.")
    print("Inspected: package.json, pyproject.toml, Cargo.toml, VERSION, and Along dev files.")
    print("")
    print("To configure custom version bumping for this repository, create:")
    print(f"  {custom_script}")
    print("")
    print("Example Python Template:")
    print("------------------------------------------------------------")
    print("#!/usr/bin/env python3")
    print("import sys, os")
    print("bump_type = sys.argv[1] if len(sys.argv) > 1 else 'patch'")
    print("# Update your project-specific files here...")
    print("print('Bumped project version to vX.Y.Z')")
    print("------------------------------------------------------------")
    print("=" * 60)
    return None

typography_gate = gates.typography_gate


def check_ci_precondition(repo_root, head_sha=None, skip_ci=False, skip_reason=None):
    """Verify CI workflow status of HEAD commit before mutation.

    REQ-1: Lookup CI status of HEAD commit via `gh run list --commit <sha>`.
    REQ-2: Green -> proceed; failed -> abort with run URL; pending/missing -> abort with hint,
           unless --skip-ci with a reason is given.
    REQ-3: No gh, no remote, or no workflow files in .github/workflows/ -> warning, not a block.
    REQ-4: .along/config.yaml support: `release.require_ci` (bool) and `release.ci_workflow` (str).
    """
    from alongkit import repoconfig

    release_cfg = {}
    try:
        cfg_val = repoconfig.load_repo_config(repo_root).release
        if isinstance(cfg_val, dict):
            release_cfg = cfg_val
    except (OSError, ValueError):
        pass

    if release_cfg.get("require_ci") is False:
        return

    if skip_ci:
        if not skip_reason or not str(skip_reason).strip():
            raise ReleaseAborted("--skip-ci requires --reason \"...\": explain why CI verification is skipped")
        print(f"-> [Warning] Release CI precondition skipped: {str(skip_reason).strip()}",
              file=sys.stderr)
        if hasattr(bypass, "record"):
            bypass.record(repo_root, "release-ci", str(skip_reason), bypass.UNVERIFIED)
        return

    workflows_dir = os.path.join(repo_root, ".github", "workflows")
    workflow_files = []
    if os.path.isdir(workflows_dir):
        try:
            workflow_files = [
                f for f in os.listdir(workflows_dir)
                if f.endswith((".yml", ".yaml")) and os.path.isfile(os.path.join(workflows_dir, f))
            ]
        except OSError:
            pass

    if not workflow_files:
        print("[Warning] Release CI precondition: no workflow files in .github/workflows/; skipping CI check.",
              file=sys.stderr)
        return

    if not shutil.which("gh"):
        print("[Warning] Release CI precondition: 'gh' CLI not found; skipping CI check.",
              file=sys.stderr)
        return

    remotes = proc.git(["remote"], cwd=repo_root)
    if not remotes.ok or not remotes.out.strip():
        print("[Warning] Release CI precondition: no git remote; skipping CI check.",
              file=sys.stderr)
        return

    if not head_sha:
        git_head = proc.git(["rev-parse", "HEAD"], cwd=repo_root)
        head_sha = git_head.out.strip() if git_head.ok else None

    if not head_sha:
        print("[Warning] Release CI precondition: cannot resolve HEAD commit; skipping CI check.",
              file=sys.stderr)
        return

    short_sha = head_sha[:8]
    ci_workflow = release_cfg.get("ci_workflow")
    ci_jobs = [str(j).strip() for j in (release_cfg.get("ci_jobs") or []) if str(j).strip()]
    job_patterns = None
    workflow_file = None
    if ci_jobs:
        if not ci_workflow:
            raise ReleaseAborted("release.ci_jobs needs release.ci_workflow: the workflow whose jobs are listed")
        workflow_file, job_patterns = _workflow_job_patterns(workflows_dir, workflow_files, ci_workflow, ci_jobs)

    cmd = [
        "gh", "run", "list",
        "--commit", head_sha,
        "--json", "databaseId,status,conclusion,name,url,workflowName,createdAt,event",
    ]
    res = proc.run_capture(cmd, cwd=repo_root)
    if not res.ok:
        raise ReleaseAborted(
            f"failed to query CI status via gh ({res.returncode}): {(res.stderr or res.stdout).strip()}"
        )

    try:
        runs = json.loads(res.stdout) if res.stdout.strip() else []
    except (ValueError, TypeError) as exc:
        raise ReleaseAborted(f"invalid JSON from gh run list: {exc}")

    if not isinstance(runs, list):
        runs = []

    if ci_workflow:
        target_wf = ci_workflow.strip().lower()
        relevant_runs = [
            r for r in runs
            if (r.get("workflowName") or "").strip().lower() == target_wf
            or (r.get("name") or "").strip().lower() == target_wf
        ]
    else:
        relevant_runs = runs

    if not runs:
        raise ReleaseAborted(
            f"commit {short_sha} has no CI runs recorded (not pushed yet?). "
            "Push commit to remote or use --skip-ci --reason \"...\""
        )

    if ci_workflow and not relevant_runs:
        raise ReleaseAborted(
            f"commit {short_sha} has no CI runs for workflow '{ci_workflow}' "
            f"(found {len(runs)} other run(s)). Push commit to trigger it or use --skip-ci --reason \"...\""
        )

    if job_patterns is not None:
        _check_release_jobs(repo_root, relevant_runs, job_patterns, workflow_file, short_sha)
        return

    failed_conclusions = {"failure", "cancelled", "timed_out", "action_required", "startup_failure"}
    for run in relevant_runs:
        conclusion = (run.get("conclusion") or "").lower()
        status = (run.get("status") or "").lower()
        run_name = run.get("workflowName") or run.get("name") or "CI"
        run_url = run.get("url") or ""
        url_suffix = f": {run_url}" if run_url else ""
        if conclusion in failed_conclusions or (status == "completed" and conclusion not in {"success", "neutral", "skipped"}):
            raise ReleaseAborted(
                f"CI workflow '{run_name}' {conclusion or 'failed'} on commit {short_sha}{url_suffix}. "
                "Resolve failures or use --skip-ci --reason \"...\""
            )

    for run in relevant_runs:
        status = (run.get("status") or "").lower()
        if status != "completed":
            run_name = run.get("workflowName") or run.get("name") or "CI"
            run_url = run.get("url") or ""
            url_suffix = f": {run_url}" if run_url else ""
            raise ReleaseAborted(
                f"CI workflow '{run_name}' is {status} on commit {short_sha}{url_suffix}. "
                "Wait for CI to pass or use --skip-ci --reason \"...\""
            )

    # A green run in which every job was skipped tested nothing (job selection by commit marker).
    # [debt--release-ci-precondition-skipped-jobs]
    # Jobs other jobs `need` (a selector, a build step) gate the rest and do not count as tested.
    ran_any = False
    for run in relevant_runs:
        jobs = _run_jobs(repo_root, run)
        if jobs is None:
            ran_any = True
            break
        gating = _gating_job_patterns(workflows_dir, workflow_files,
                                      run.get("workflowName") or run.get("name") or "")
        if any((j.get("conclusion") or "").lower() != "skipped"
               and not any(p.fullmatch(str(j.get("name") or "")) for p in gating) for j in jobs):
            ran_any = True
            break
    if not ran_any:
        raise ReleaseAborted(
            f"CI ran no jobs on commit {short_sha}: every job of {len(relevant_runs)} run(s) was skipped. "
            "Start the workflow with its jobs or use --skip-ci --reason \"...\""
        )

    print(f"-> [OK] Release CI precondition satisfied: {len(relevant_runs)} run(s) green for commit {short_sha}.")


def _run_jobs(repo_root, run):
    """Jobs of a workflow run via `gh run view <id> --json jobs`; None when they cannot be read."""
    run_id = run.get("databaseId")
    if not run_id:
        return None
    res = proc.run_capture(["gh", "run", "view", str(run_id), "--json", "jobs"], cwd=repo_root)
    if not res.ok:
        raise ReleaseAborted(
            f"failed to query jobs of CI run {run_id} via gh ({res.returncode}): {(res.stderr or res.stdout).strip()}"
        )
    try:
        data = json.loads(res.stdout) if res.stdout.strip() else {}
    except (ValueError, TypeError) as exc:
        raise ReleaseAborted(f"invalid JSON from gh run view {run_id}: {exc}")
    jobs = data.get("jobs") if isinstance(data, dict) else None
    return [j for j in jobs if isinstance(j, dict)] if isinstance(jobs, list) else []


def _job_name_pattern(job_id, job_def):
    """Regex for the display names of a job: `${{ ... }}` in its `name:` matches any text."""
    name = job_def.get("name") if isinstance(job_def, dict) else None
    if not isinstance(name, str) or not name.strip():
        return re.compile(re.escape(job_id) + r"(?: \(.+\))?")
    parts = re.split(r"\$\{\{.*?\}\}", name.strip())
    return re.compile(".+".join(re.escape(p) for p in parts))


def _load_workflow(path):
    """Parsed workflow file, or None when it cannot be read or parsed."""
    from ruamel.yaml import YAML
    from ruamel.yaml.error import YAMLError

    try:
        data = YAML(typ="safe").load(textio.read_text(path))
    except (OSError, ValueError, YAMLError):
        return None
    return data if isinstance(data, dict) else None


def _workflow_job_patterns(workflows_dir, workflow_files, ci_workflow, ci_jobs):
    """(workflow file name, {job id: display-name regex}) for the listed release jobs."""
    target = ci_workflow.strip().lower()
    for fname in sorted(workflow_files):
        data = _load_workflow(os.path.join(workflows_dir, fname))
        if data is None:
            continue
        wf_name = str(data.get("name") or os.path.splitext(fname)[0]).strip().lower()
        if wf_name != target and os.path.splitext(fname)[0].lower() != target:
            continue
        jobs = data.get("jobs") if isinstance(data.get("jobs"), dict) else {}
        unknown = [j for j in ci_jobs if j not in jobs]
        if unknown:
            raise ReleaseAborted(
                f"release.ci_jobs names job(s) not in {fname}: {', '.join(unknown)} "
                f"(jobs there: {', '.join(sorted(jobs)) or 'none'})"
            )
        return fname, {j: _job_name_pattern(j, jobs[j]) for j in ci_jobs}
    raise ReleaseAborted(f"release.ci_workflow '{ci_workflow}' matches no file in .github/workflows/")


def _gating_job_patterns(workflows_dir, workflow_files, workflow_name):
    """Display-name regexes of the jobs that other jobs of the named workflow list in `needs`."""
    target = str(workflow_name).strip().lower()
    for fname in sorted(workflow_files):
        data = _load_workflow(os.path.join(workflows_dir, fname))
        if not data or str(data.get("name") or os.path.splitext(fname)[0]).strip().lower() != target:
            continue
        jobs = data.get("jobs") if isinstance(data.get("jobs"), dict) else {}
        needed = set()
        for job_def in jobs.values():
            needs = job_def.get("needs") if isinstance(job_def, dict) else None
            needed.update([needs] if isinstance(needs, str) else needs if isinstance(needs, list) else [])
        return [_job_name_pattern(j, jobs[j]) for j in sorted(needed) if j in jobs]
    return []


def _workflow_has_jobs_input(workflows_dir, workflow_file):
    data = _load_workflow(os.path.join(workflows_dir, workflow_file))
    triggers = data.get("on") if data else None
    dispatch = triggers.get("workflow_dispatch") if isinstance(triggers, dict) else None
    inputs = dispatch.get("inputs") if isinstance(dispatch, dict) else None
    return isinstance(inputs, dict) and "jobs" in inputs


def _check_release_jobs(repo_root, runs, job_patterns, workflow_file, short_sha):
    """Every listed job must have run and passed on the commit; skipped means not run.

    Over all runs of the workflow on the commit, the newest run that ran a job decides it, so a
    manual dispatch counts when the push run skipped everything. Jobs not listed do not count.
    [debt--release-ci-precondition-skipped-jobs] REQ-1..REQ-3
    """
    ordered = sorted(runs, key=lambda r: str(r.get("createdAt") or ""), reverse=True)
    run_jobs = [(run, _run_jobs(repo_root, run) or []) for run in ordered]
    missing, failed, pending = [], [], []
    for job_id, pattern in job_patterns.items():
        decided = False
        for run, jobs in run_jobs:
            ran = [j for j in jobs if pattern.fullmatch(str(j.get("name") or ""))
                   and (j.get("conclusion") or "").lower() != "skipped"]
            if not ran:
                continue
            decided = True
            for job in ran:
                status = (job.get("status") or "").lower()
                conclusion = (job.get("conclusion") or "").lower()
                url = job.get("url") or run.get("url") or ""
                label = f"{job.get('name')}{': ' + url if url else ''}"
                if status != "completed":
                    pending.append(f"{label} ({status or 'queued'})")
                elif conclusion != "success":
                    failed.append(f"{label} ({conclusion or 'failed'})")
            break
        if not decided:
            missing.append(job_id)

    if missing or failed or pending:
        lines = [f"Release CI precondition: required job(s) not green on commit {short_sha}."]
        if missing:
            lines.append(f"  Not run (skipped or absent): {', '.join(missing)}")
        for item in failed:
            lines.append(f"  Failed: {item}")
        for item in pending:
            lines.append(f"  Not finished: {item}")
        if missing:
            workflows_dir = os.path.join(repo_root, ".github", "workflows")
            branch = proc.git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=repo_root)
            ref = branch.out.strip() if branch.ok and branch.out.strip() and branch.out.strip() != "HEAD" else "<branch>"
            if _workflow_has_jobs_input(workflows_dir, workflow_file):
                names = list(job_patterns)
                if "gates" not in names:
                    names.insert(1 if names else 0, "gates")
                lines.append(f"  Start them: gh workflow run {workflow_file} --ref {ref} -f jobs=\"{' '.join(names)}\"")
            else:
                lines.append(f"  Start {workflow_file} with those jobs on {ref}.")
        lines.append("Or use --skip-ci --reason \"...\"")
        raise ReleaseAborted("\n".join(lines))

    print(f"-> [OK] Release CI precondition satisfied: {', '.join(job_patterns)} passed on commit {short_sha}.")


def release_preflight(repo_root, skip_verify=False, fix_typography=False,
                      skip_ci=False, skip_reason=None, head_sha=None):
    """Run every gate before the release writes anything.

    Returns the absolute paths the typography rule wants to rewrite, so the mutation
    stage can protect them before `--fix-typography` touches them. Raises ReleaseAborted
    on the first failing gate, at which point nothing has been written at all.

    Unconditional, not conditional on `--commit`: the previous version ran its tests only
    when it was also going to commit, so `along_version_bump.py patch` shipped a version
    number no gate had ever looked at.
    """
    # A release is cut from the engine everybody runs: the installed copy must be it.
    # Skipped, like every gate here, by the recorded --no-verify bypass.
    # [debt--installed-engine-drift] REQ-2
    lagging = enginefit.copy_state(repo_root)
    if lagging.stops and not skip_verify:
        raise ReleaseAborted(lagging.message())

    check_ci_precondition(repo_root, head_sha=head_sha,
                          skip_ci=(skip_ci or skip_verify),
                          skip_reason=(skip_reason or ("--no-verify bypass" if skip_verify else None)))

    if skip_verify:
        print("-> [Notice] --no-verify: tests, typography, and link gates skipped.")
        return []

    outcome = gates.run_test_gate(repo_root, GATE_LABEL)
    if outcome not in (gates.TESTS_PASSED, gates.TESTS_SKIPPED):
        raise ReleaseAborted(gates.test_gate_abort_reason(outcome))

    report = gates.run_sanitizer(repo_root, verbose=False)
    for skipped in report.skipped:
        print(f"-> [{GATE_LABEL}] typography: skipped {skipped.path} ({skipped.reason})")
    if report.clean:
        print(f"-> [{GATE_LABEL}] Typography clean ({report.files_scanned} files scanned).")
        pending = []
    elif fix_typography:
        print(f"-> [{GATE_LABEL}] Typography findings to repair:\n"
              f"{sanitizer.format_report(report)}")
        pending = [os.path.join(repo_root, f.path) for f in report.findings]
    else:
        print(f"[Error] {GATE_LABEL}: banned typography found.\n"
              f"{sanitizer.format_report(report)}", file=sys.stderr)
        raise ReleaseAborted("banned typography found; re-run with --fix-typography "
                             "to apply these replacements, or fix them by hand")

    if not gates.link_integrity_gate(repo_root, GATE_LABEL):
        raise ReleaseAborted("broken relative Markdown links")

    return pending


def milestone_matches_version(slug, version):
    """True when `slug` names `version` as a whole component (`v3.0.0-...`, not `v3.0.01`).

    Matching used to be `new_version in os.path.basename(path)`, a substring test over the
    filename, so a bump to `1.5.0` also claimed any milestone whose name merely contained
    those characters.
    """
    if not slug:
        return False
    wanted = {version, f"v{version}"}
    return any(part in wanted for part in str(slug).split("-"))


def carry_over_open_issues(repo_root, milestone, open_keys, carry_over, tx):
    """Reassign `open_keys` from `milestone` to the `carry_over` milestone (transactional)."""
    target = entities.resolve_milestone_by_query(repo_root, carry_over)
    if not target:
        raise ReleaseAborted(f"carry-over milestone '{carry_over}' not found in .along/MILESTONES/")
    if target["file_path"] == milestone["file_path"]:
        raise ReleaseAborted("the carry-over milestone is the milestone being released")
    for key in open_keys:
        issue = entities.find_issue_by_slug(repo_root, key)
        if not issue:
            continue
        content = textio.read_text(issue["file_path"])
        tx.write(issue["file_path"],
                 frontmatter.update(content, {"milestone": target["slug"],
                                              "updated": entities.today_iso()},
                                    path=issue["file_path"]),
                 newline="\n")
    listed = list(target["frontmatter"].get("target_issues") or [])
    merged = sorted(set(listed) | set(open_keys))
    if merged != listed:
        content = textio.read_text(target["file_path"])
        tx.write(target["file_path"],
                 frontmatter.update(content, {"target_issues": merged}, path=target["file_path"]),
                 newline="\n")
    print(f"-> Carried {len(open_keys)} open issue(s) over to milestone {target['slug']}.")


def update_along_milestones(repo_root, new_version, tx, carry_over=None):
    """Mark the milestone whose own slug carries `new_version` as completed.

    Refused (ReleaseAborted, so the transaction rolls back) while any of its issues is
    not closed, unless `carry_over` names a milestone to move the open ones to.
    `progress_pct` is closed / total over its issues, not 100 by assumption.

    Front-matter only, through `frontmatter.update`. The previous implementation ran two
    unanchored `re.sub` calls over the whole file, so a `status: open` or `progress_pct: 40`
    appearing anywhere in the body - a target-issue table, a quoted example - was rewritten
    as well. Same defect class as `[bug--issue-done-corrupts-status-and-drops-completed]`,
    fixed there and left behind here.
    """
    if not new_version:
        return []

    updated = []
    pattern = os.path.join(repo.state_dir(repo_root), "MILESTONES", "*.md")
    for path in sorted(glob.glob(pattern)):
        name = os.path.basename(path)
        try:
            content = textio.read_text(path, strict=True)
            fields, _ = frontmatter.parse(content, path=path)
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            print(f"[Warning] cannot read milestone {name}: {exc}", file=sys.stderr)
            continue

        if not milestone_matches_version(fields.get("slug"), new_version):
            continue
        if content.startswith(frontmatter.BOM):
            print(f"-> Milestone {name}: dropping a UTF-8 BOM while updating front-matter.")

        milestone = {"slug": fields.get("slug"), "file_path": path, "frontmatter": fields}
        open_keys, total = entities.milestone_open_issues(repo_root, milestone)
        closed = total - len(open_keys)
        updates = {"status": "completed"}
        if open_keys:
            if not carry_over:
                raise ReleaseAborted(
                    f"milestone {name} has {len(open_keys)} of {total} issue(s) still open: "
                    + ", ".join(open_keys)
                    + ". Close them, or pass --carry-over <milestone> to move them.")
            carry_over_open_issues(repo_root, milestone, open_keys, carry_over, tx)
            listed = fields.get("target_issues") or []
            updates["target_issues"] = [
                k for k in listed
                if str(k) not in open_keys and not any(o.endswith(f"--{k}") for o in open_keys)]
            total = closed
        pct = 100 if total == 0 else round(100 * closed / total)
        updates["progress_pct"] = pct

        rewritten = frontmatter.update(content, updates, path=path)
        if rewritten == content:
            continue
        tx.write(path, rewritten)
        updated.append(path)
        print(f"-> Reconciled milestone {name} to completed ({pct}%).")

    if not updated:
        print(f"-> No milestone slug names v{new_version}; nothing to reconcile.")
    return updated


_CHANGELOG_TYPE_TIERS = {
    "feat": 3,
    "fix": 3,
    "perf": 3,
    "refactor": 3,
    "debt": 3,
    "docs": 2,
    "test": 1,
    "chore": 1,
    "style": 1,
    "ci": 1,
    "build": 1,
}
_DOUBLE_PREFIX_RE = re.compile(
    r"^(feat|fix|perf|refactor|debt|docs|test|chore|style|ci|build|task):\s*"
    r"(feat|fix|perf|refactor|debt|docs|test|chore|style|ci|build|task)"
    r"(?:\(([^)]+)\))?(!)?:\s*(.*)",
    re.I,
)
_CONVENTIONAL_PREFIX_RE = re.compile(r"^([a-z]+)(?:\(([^)]+)\))?!?:\s*", re.I)
_ISSUE_REF_RE = re.compile(r"\((?:refs\s+)?#([a-z0-9\-]+)(?=[,\s)])", re.I)


def _entry_priority(line):
    """Rank a changelog entry by (type_tier, has_scope, subject_length)."""
    match = _CONVENTIONAL_PREFIX_RE.match(line)
    if not match:
        return (0, 0, len(line))
    commit_type, scope = match.group(1).lower(), match.group(2)
    return (_CHANGELOG_TYPE_TIERS.get(commit_type, 0), 1 if scope else 0, len(line))


def deduplicate_log_entries(lines):
    """Deduplicate commit subjects sharing the same issue reference.

    Normalizes accidental repeated prefixes (e.g. 'fix: fix(scope):') and,
    when multiple commits share the same primary issue slug (refs #<slug>),
    prefers higher commit type tier, then scoped over unscoped prefix, then
    longer subject string.
    """
    cleaned_lines = []
    for line in lines:
        m_dup = _DOUBLE_PREFIX_RE.match(line)
        if m_dup:
            _, p2, scope, bang, rest = m_dup.groups()
            scope_part = f"({scope})" if scope else ""
            bang_part = bang or ""
            line = f"{p2.lower()}{scope_part}{bang_part}: {rest}"
        cleaned_lines.append(line)

    seen_refs = {}
    deduped = []
    for line in cleaned_lines:
        ref_match = _ISSUE_REF_RE.search(line)
        if not ref_match:
            deduped.append(line)
            continue
        slug = ref_match.group(1).lower()
        if slug not in seen_refs:
            seen_refs[slug] = len(deduped)
            deduped.append(line)
            continue
        prev_idx = seen_refs[slug]
        if _entry_priority(line) > _entry_priority(deduped[prev_idx]):
            deduped[prev_idx] = line

    return deduped


def release_log_entries(repo_root, limit=200, span=None):
    """Commit subjects for `span` (default: since the most recent tag), newest first."""
    if not os.path.exists(os.path.join(repo_root, ".git")):
        return []

    if span is None:
        described = proc.git(["describe", "--tags", "--abbrev=0"], cwd=repo_root)
        span = f"{described.out}..HEAD" if described.ok and described.out else "HEAD"
    log = proc.git(["log", span, "--no-merges", f"--max-count={limit}",
                    "--pretty=format:%s"], cwd=repo_root)
    if not log.ok:
        print(f"[Warning] cannot read git log for the CHANGELOG: {log.stderr.strip()}",
              file=sys.stderr)
        return []
    raw = log.lines()
    filtered = [
        line for line in raw
        if not re.search(r'^(?:release|bump(?:\(version\))?):', line, re.I)
        and 'bump version and release reconciliation' not in line.lower()
    ]
    return deduplicate_log_entries(filtered)


def update_changelog(repo_root, new_version, tx):
    """Prepend a `## v<version>` section to CHANGELOG.md, listing commits since the last tag.

    The skill describes itself as a release orchestrator and produced neither a changelog
    nor a tag. Entries are the subjects git actually recorded rather than a generated
    summary of them, so the section is verifiable against `git log`.
    """
    path = os.path.join(repo_root, "CHANGELOG.md")
    entries = release_log_entries(repo_root)
    section = [f"## v{new_version} - {datetime.now().strftime('%Y-%m-%d')}", ""]
    section += ([f"- {entry}" for entry in entries] if entries else
               ["- No commits recorded since the previous release tag."])
    section.append("")
    block = "\n".join(section)

    newline = "\n"
    if os.path.exists(path):
        try:
            existing = textio.read_text(path, strict=True)
        except (OSError, UnicodeDecodeError) as exc:
            raise ReleaseAborted(f"cannot read CHANGELOG.md: {exc}") from exc
        newline = textio.detect_newline(existing)
        flat = existing.replace("\r\n", "\n").replace("\r", "\n")
        if re.search(r'^## v' + re.escape(new_version) + r'\b', flat, re.MULTILINE):
            print(f"-> CHANGELOG.md already carries a v{new_version} section; left as is.")
            return False
        first_section = re.search(r'^## ', flat, re.MULTILINE)
        if first_section:
            head, tail = flat[:first_section.start()], flat[first_section.start():]
        else:
            head, tail = flat.rstrip("\n") + "\n\n", ""
        updated = head + block + "\n" + tail
    else:
        updated = ("# Changelog\n\nAll notable changes to this project, newest first.\n\n"
                   + block + "\n")

    tx.write(path, updated, newline=newline)
    print(f"-> CHANGELOG.md: added the v{new_version} section ({len(entries)} commit(s)).")
    return True


def create_release_commit(repo_root, new_version, paths, tx, do_push=False,
                          commit_msg=None, create_tag=True, skip_verify=False):
    """Stage exactly `paths`, commit, and optionally create the annotated tag `v<version>`.

    Staging used to be `git add -A`, which swept the entire working tree into the release
    commit: every unrelated edit a developer happened to have open shipped inside it.
    `paths` is what this release actually wrote.

    Returns True when the release is complete. The transaction is closed the moment the
    commit exists, because after that a rollback would destroy committed work rather than
    repair anything.
    """
    if not os.path.exists(os.path.join(repo_root, ".git")):
        print("-> [Notice] Not a git work tree; skipping commit and tag.")
        return True
    if not paths:
        print("-> [Notice] The release wrote no files; nothing to commit.")
        return True

    staged = proc.git(["add", "--", *paths], cwd=repo_root)
    if not staged.ok:
        raise ReleaseAborted(f"git staging failed: {staged.stderr.strip()}")

    if not skip_verify:
        diff = proc.git(
            ["diff", "--cached", "-U0", "--no-color", "--no-ext-diff", "--", *paths],
            cwd=repo_root,
        ).stdout
        norm_paths = [p.replace("\\", "/") for p in paths if p]
        idx_reader = gitgates._index_reader(repo_root)
        violations = (
            gitgates.check_diff(diff, repo_root, "git")
            + gitgates.check_repo_state(repo_root, norm_paths, "git", idx_reader)
            + gitgates.check_rule_packs(norm_paths, "git", idx_reader)
            + gitgates.check_doc_routing(norm_paths, "git", idx_reader)
            + gitgates.check_provenance(repo_root, norm_paths, "git", idx_reader)
        )
        if violations:
            proc.git(["reset", "HEAD", "--", *paths], cwd=repo_root)
            raise ReleaseAborted(gitgates.format_report(violations, GATE_LABEL))

    commit_msg = commit_msg or f"release: v{new_version} - bump version and release reconciliation"
    committed = proc.git(["commit", "-m", commit_msg], cwd=repo_root)
    if not committed.ok:
        detail = (committed.stderr or committed.stdout).strip()
        if "nothing to commit" in detail:
            print(f"-> [Notice] Nothing staged to commit: {detail}")
            return True
        raise ReleaseAborted(f"git commit failed: {detail}")

    tx.commit()
    print(f"-> Git commit created: {commit_msg}")

    complete = True
    if create_tag:
        tag = f"v{new_version}"
        tagged = proc.git(["tag", "-a", tag, "-m", f"release: {tag}"], cwd=repo_root)
        if tagged.ok:
            print(f"-> Annotated tag created: {tag}")
        else:
            print(f"[Error] Could not create the annotated tag {tag}: "
                  f"{(tagged.stderr or tagged.stdout).strip()}", file=sys.stderr)
            complete = False

    if do_push:
        print("-> Pushing release commit and tags to remote...")
        pushed = proc.git(["push", "--follow-tags"], cwd=repo_root)
        if pushed.ok:
            print("-> Pushed successfully.")
        else:
            # Reported as an error, not a warning: the commit and the tag exist locally
            # and the remote does not have them, which is not a successful release.
            print(f"[Error] Git push failed: {(pushed.stderr or pushed.stdout).strip()}",
                  file=sys.stderr)
            complete = False

    return complete


def _build_parser():
    parser = argparse.ArgumentParser(
        prog="python along_version_bump.py",
        description="Along Universal Release & Version Bumper",
    )
    parser.add_argument(
        "bump_arg",
        nargs="?",
        default=None,
        help="Toolchain version bump: patch, minor, major, or explicit X.Y.Z (default: patch when --protocol is omitted)",
    )
    parser.add_argument(
        "--protocol",
        dest="protocol_bump",
        metavar="TYPE_OR_VER",
        default=None,
        help="Bump protocol specification version (patch, minor, major, or explicit X.Y.Z)",
    )
    parser.add_argument("-c", "--commit", action="store_true", help="Create release commit and tag")
    parser.add_argument("-p", "--push", action="store_true", help="Commit and push with tags")
    parser.add_argument("--fix-typography", action="store_true", help="Repair non-ASCII typography before release")
    parser.add_argument("-n", "--no-verify", action="store_true", help="Skip pre-flight gates (requires --reason)")
    parser.add_argument("--skip-ci", action="store_true", help="Skip CI status check (requires --reason)")
    parser.add_argument("--reason", default=None, help="Audit reason for --no-verify or --skip-ci")
    parser.add_argument("--carry-over", default=None, metavar="MILESTONE",
                        help="Carry over open issues to target milestone slug")
    return parser


def _normalize_argv(argv):
    normalized = []
    for arg in argv:
        if arg in ("-cp", "-pc"):
            normalized.extend(["-c", "-p"])
        else:
            normalized.append(arg)
    return normalized


def main():
    repo_root = repo.find_repo_root()
    parser = _build_parser()
    args = parser.parse_args(_normalize_argv(sys.argv[1:]))

    carry_over = args.carry_over
    bypass_reason = args.reason
    fix_typography = args.fix_typography
    skip_verify = args.no_verify
    skip_ci = args.skip_ci
    do_push = args.push
    do_commit = args.commit or do_push
    protocol_bump = args.protocol_bump
    bump_toolchain = (args.bump_arg is not None) or (protocol_bump is None)
    bump_arg_clean = args.bump_arg if args.bump_arg is not None else ("patch" if bump_toolchain else None)

    requested_parts = []
    if bump_arg_clean is not None:
        requested_parts.append(f"toolchain={bump_arg_clean}")
    if protocol_bump is not None:
        requested_parts.append(f"protocol={protocol_bump}")

    print("==================================================")
    print("-> Along Universal Release & Version Bumper")
    print(f"   Target Repository: {repo_root}")
    print(f"   Requested Bump:    {', '.join(requested_parts)}")
    print("==================================================")

    # A skipped release gate is the user's decision, with a reason, and it is recorded
    # [feat--gate-friction-and-bypass-accountability] REQ-3.
    if skip_verify and not bypass.guard(repo_root, bypass.RELEASE_GATES, bypass_reason):
        sys.exit(2)

    tx = transaction.FileTransaction(repo_root, "release")
    try:
        # Gates first, on the untouched tree.
        try:
            pending_typography = release_preflight(repo_root, skip_verify=skip_verify,
                                                   fix_typography=fix_typography,
                                                   skip_ci=skip_ci, skip_reason=bypass_reason)
        except ReleaseAborted:
            bypass.record_failure(repo_root, bypass.RELEASE_GATES)
            raise

        # Mutations, all of them recorded on the transaction.
        for path in pending_typography:
            tx.protect(path)
        if pending_typography and not typography_gate(repo_root, GATE_LABEL, allow_fix=True):
            raise ReleaseAborted("the typography findings could not be repaired")

        new_version = detect_and_bump_project(
            repo_root, bump_arg_clean, tx, protocol_bump=protocol_bump
        )
        if not new_version:
            raise ReleaseAborted("no version change recorded")

        if bump_toolchain:
            print("-> Reconciling .along/ milestones...")
            update_along_milestones(repo_root, new_version, tx, carry_over=carry_over)
            update_changelog(repo_root, new_version, tx)
            if os.path.isfile(os.path.join(repo.state_dir(repo_root), "HISTORY.md")) and \
                    os.path.isfile(os.path.join(repo_root, "CHANGELOG.md")):
                try:
                    history.write_changelog(repo_root, tx=tx)
                except history.HistoryEntryError as exc:
                    raise ReleaseAborted(exc.message) from exc

        written = [repo.normalize_posix(p) for p in tx.changed()]
        complete = True
        if do_commit:
            if bump_toolchain:
                complete = create_release_commit(repo_root, new_version, written, tx,
                                                 do_push=do_push, skip_verify=skip_verify)
            else:
                complete = create_release_commit(
                    repo_root, new_version, written, tx, do_push=do_push,
                    commit_msg=f"chore(protocol): ALONG-PROTOCOL v{new_version}",
                    create_tag=False, skip_verify=skip_verify,
                )
        else:
            print(f"-> Version updated on disk across {len(written)} file(s):")
            for rel in written:
                print(f"   {rel}")
            print("-> [Notice] Use --commit (-c) to create the release commit and tag.")
            tx.commit()

        if complete and not skip_verify:
            # [feat--test-gate-cost-reduction] REQ-6: record a green run on the post-bump tree
            # so along wrap can reuse it without re-running the full suite.
            post_tree = testruns.tree_hash(repo_root)
            if post_tree:
                testruns.record_run(repo_root, True, post_tree, "along bump", mode="full", scope="")
    except ReleaseAborted as exc:
        report_rollback(tx, str(exc))
        sys.exit(1)
    except Exception as exc:
        # Not swallowed: the tree is restored first, then the traceback is re-raised so
        # the defect is visible instead of being reported as a tidy release failure.
        report_rollback(tx, f"unexpected error: {exc}")
        raise

    if not complete:
        print(f"\n[Error] Release v{new_version} is incomplete; see the errors above.",
              file=sys.stderr)
        sys.exit(1)
    print(f"\n[OK] Release v{new_version} finalized successfully!")


def report_rollback(tx, reason):
    """Undo the release's file mutations and say exactly what was put back."""
    restored = tx.rollback()
    print(f"\n[Abort] Release aborted: {reason}", file=sys.stderr)
    if restored:
        print(f"-> Rolled back {len(restored)} file(s):", file=sys.stderr)
        for rel in restored:
            print(f"   {repo.normalize_posix(rel)}", file=sys.stderr)
    else:
        print("-> Nothing was written; the working tree is untouched.", file=sys.stderr)
    for note in tx.unrestorable:
        print(f"[Warning] not rolled back: {note}", file=sys.stderr)


if __name__ == "__main__":
    main()
