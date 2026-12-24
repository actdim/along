#!/usr/bin/env python3
"""
migrate_protocol.py - Version-aware migration engine for ALONG-PROTOCOL.

Executes sequential, version-specific migration steps on target repository's structure:
  - v1.0.0 -> v1.1.0: Tasks -> Issues directory & kebab-case renaming
  - v1.1.0 -> v1.3.0: Knowledge Base (.agents/KB/) & .code-review-graph-ignore scaffolding
  - v1.3.3 -> v1.5.0: Entity Ecosystem (MILESTONES) and complete YAML front-matter
                     enrichment (RISKS, SPIKES, CHECKLISTS are no longer scaffolded).
  - v1.5.7 -> v2.0.0: Transition to Along ecosystem:
                     - Migrates verified protocol files from .agents/ to .along/
                     - Injects `protocol: along` into all entity YAML front-matters
                     - Updates AGENTS.md protocol markers and path references to .along/
                     - Cleans up empty .agents/ while preserving foreign files
                     - Migrates ~/.config/opencode/actdim-agents to actdim-along and ~/.cache
  - v2.2.27 -> v3.0.0: Version SSOT cleanup & KB schema decoupling:
                     - Strips legacy `protocol_version` from docs/*.md front-matter
                     - Strips ` [vX.Y.Z]` title suffixes from local skills/*/SKILL.md
  - v4.5.1 (Step 16): RISKS/ -> `debt` issues tagged `risk`, SPIKES/ -> `spike--<slug>`
                     issues, scaffolded CHECKLISTS/ removed, custom ones -> docs/

Usage:
    python scripts/migrate_protocol.py [TARGET_REPO_ROOT] [--dry-run|--apply] [--force]
                                       [--no-backup]

The engine never deletes a destination file. On a collision it merges (append-only
files), keeps the destination (projections, recompiled later), or preserves the legacy
copy beside it, and it copies the whole state directory into
`.along/.migration-backup/<timestamp>/` before the first modification. All of that is
implemented once in `alongkit.migration`; see
`[bug--migration-deletes-destination-without-backup]`.

Dry-run is the default whenever the engine is not talking to a human terminal, so a
tool that invokes it (an installer, a test, another engine) gets a plan and has to ask
for the mutation explicitly with `--apply`.
"""

import argparse
import os
import re
import sys
import glob
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from alongkit import bootstrap

# This engine reads entity front-matter, so it needs ruamel.yaml. Resolve it before
# anything imports it: an engine invoked as `python <path>/<engine>.py` may start
# under an interpreter that has no dependencies prepared, which is exactly how the
# installers and the documented skill commands invoke it.
bootstrap.ensure_deps()
from alongkit import enginefit, frontmatter, migration, proc, repo, sanitizer, scaffold, semver, textio
from alongkit.version import CURRENT_PROTOCOL_VERSION, V2_0_0, V2_2_9, V2_2_26, V3_0_0


def repair_unquoted_frontmatter_scalars(content, path=None):
    """Attempt to repair unquoted colons in scalar fields (title, summary, description).

    Returns (repaired_content, fields) if repair succeeded and verified by ruamel.yaml,
    or (None, None) if unrepairable.
    """
    block = frontmatter.split(content)
    if block is None:
        return None, None
    lines = block.raw.splitlines(keepends=True)
    repaired_lines = []
    modified = False
    scalar_re = re.compile(r'^([ \t]*(?:title|summary|description):[ \t]+)(.*?)(\r?\n?)$')
    for line in lines:
        m = scalar_re.match(line)
        if m:
            prefix, val, end = m.group(1), m.group(2).strip(), m.group(3)
            # If value contains ': ' and is not quoted with " or '
            if (': ' in val or val.endswith(':')) and not ((val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'"))):
                escaped_val = val.replace('"', '\\"')
                repaired_lines.append(f'{prefix}"{escaped_val}"{end}')
                modified = True
                continue
        repaired_lines.append(line)

    if not modified:
        return None, None

    new_raw = "".join(repaired_lines)
    candidate = block.bom + block.open_delim + new_raw + block.close_delim + block.body
    try:
        fields, _ = frontmatter.parse(candidate, path=path)
        return candidate, fields
    except frontmatter.FrontmatterError:
        return None, None


def parse_yaml_frontmatter(content, path=None, allow_repair=False):
    """Front-matter of a file this engine is about to rewrite.

    Tolerant on purpose: a migration must not abort a whole repository because one
    file is malformed. The caller must skip any file this reports on, never rewrite
    it from a partial parse, which is how the earlier hand-rolled parser destroyed
    block sequences.
    """
    fields, body, error = frontmatter.try_parse(content, path=path)
    if error and allow_repair:
        repaired_content, repaired_fields = repair_unquoted_frontmatter_scalars(content, path=path)
        if repaired_content is not None:
            return repaired_fields, body
    if error:
        print(f"   [WARN] {error}", file=sys.stderr)
        return None, body
    return fields, body



def dump_yaml_frontmatter(fm, body):
    """Render a NEW entity file. Never use on a file that already exists: use
    frontmatter.update, which preserves comments, key order, and line endings.
    """
    return frontmatter.render(fm, body)


def detect_protocol_version(repo_root):
    """The protocol version the repository declares, from its AGENTS.md marker.

    Read strictly. The previous `errors="ignore"` silently dropped undecodable bytes,
    and a version detected from a mangled read decides which migration steps run.
    """
    agents_md = os.path.join(repo_root, "AGENTS.md")
    if os.path.exists(agents_md):
        try:
            content = textio.read_text(agents_md)
        except UnicodeDecodeError as exc:
            print(f"   [WARN] AGENTS.md is not valid UTF-8 ({exc.reason}); "
                  "assuming the oldest protocol version.", file=sys.stderr)
            return "1.0.0"
        m = re.search(r"(?:ALONG-PROTOCOL|ACTDIM-AGENTS-PROTOCOL) v(\d+\.\d+\.\d+)", content)
        if m:
            return m.group(1)
    return "1.0.0"

# ----------------------------------------------------------------------
# Step 1: v1.0.0 -> v1.1.0 (Tasks -> Issues)
# ----------------------------------------------------------------------
def step_migrate_v1_1_tasks_to_issues(mig, working_dir):
    updated = False
    tasks_md = os.path.join(working_dir, "TASKS.md")
    issues_md = os.path.join(working_dir, "ISSUES.md")
    if os.path.exists(tasks_md) and not os.path.exists(issues_md):
        try:
            c = textio.read_text(tasks_md)
        except UnicodeDecodeError as exc:
            mig.note_skipped(tasks_md, f"not valid UTF-8 ({exc.reason})")
            c = None
        if c is not None:
            c = re.sub(r"# Tasks", "# Issues", c)
            c = re.sub(r"TASKS", "ISSUES", c)
            mig.write(issues_md, c, announce=True)
            mig.discard(tasks_md, "renamed to ISSUES.md")
            updated = True

    tasks_dir = os.path.join(working_dir, "TASKS")
    issues_dir = os.path.join(working_dir, "ISSUES")
    if os.path.exists(tasks_dir) and not os.path.exists(issues_dir):
        mig.move(tasks_dir, issues_dir, "TASKS/ renamed to ISSUES/")
        updated = True
    return updated

# ----------------------------------------------------------------------
# Step 2: v1.1.0 -> v1.3.0 (KB & Code Review Graph Scaffolding)
# ----------------------------------------------------------------------
def step_migrate_v1_3_kb_scaffolding(mig, repo_root, working_dir):
    # .code-review-graph-ignore
    crg_ignore = os.path.join(repo_root, ".code-review-graph-ignore")
    created = 0
    if not os.path.exists(crg_ignore):
        mig.write(crg_ignore,
                  "# Code Review Graph Exclusions\nnode_modules/\ndist/\nbuild/\nout/\n"
                  ".git/\n.along/SESSIONS/\n.agents/SESSIONS/\n*.min.js\n*.bundle.js\n"
                  "*.pyc\n__pycache__/\n",
                  announce=True)
        created += 1
    return created

# ----------------------------------------------------------------------
# Step 3: v1.3.3 -> v1.5.0 (Entity Ecosystem, Retro-Synthesis & Checklists)
# ----------------------------------------------------------------------
def _v1_5_ensure_directory_skeleton(working_dir, today_year, mig):
    """Folders every context uses. RISKS/, SPIKES/ and CHECKLISTS/ are no longer scaffolded
    and the standard checklists are no longer synthesized [debt--entity-model-slimming]."""
    dirs = [
        os.path.join(working_dir, "ISSUES", "done"),
        os.path.join(working_dir, "SESSIONS", today_year),
        os.path.join(working_dir, "MILESTONES"),
    ]
    for d in dirs:
        mig.makedirs(d)
        gitkeep = os.path.join(d, ".gitkeep")
        if not os.path.isdir(d) or len(os.listdir(d)) == 0:
            mig.touch(gitkeep)


#: Milestone slugs older migrations synthesized (from Along's own release history) and
#: assigned to issues and session logs whether or not the milestone file existed.
TEMPLATE_MILESTONES = ("v1.3.0-knowledge-base-and-graph", "v2.0.0-along-transition")


def _v1_5_drop_unresolved_template_milestones(working_dir, mig):
    """Remove template `milestone` values whose milestone file does not exist.

    Migration no longer synthesizes or assigns milestones; this repairs the references
    earlier runs left behind. A template milestone that exists is kept, and so is any
    other value. Idempotent. [bug--migration-dangling-template-milestones]
    """
    existing = {os.path.basename(p)[:-3]
                for p in glob.glob(os.path.join(working_dir, "MILESTONES", "**", "*.md"),
                                   recursive=True)}
    dangling = {slug for slug in TEMPLATE_MILESTONES if slug not in existing}
    if not dangling:
        return
    files = (glob.glob(os.path.join(working_dir, "ISSUES", "**", "*.md"), recursive=True)
             + glob.glob(os.path.join(working_dir, "SESSIONS", "**", "*.md"), recursive=True))
    for filepath in files:
        if os.path.basename(filepath) in ("ISSUES.md", "README.md"):
            continue
        try:
            content = textio.read_text(filepath)
        except UnicodeDecodeError as exc:
            mig.note_skipped(filepath, f"not valid UTF-8 ({exc.reason})")
            continue
        fields, _ = parse_yaml_frontmatter(content, path=filepath)
        if not fields or str(fields.get('milestone') or '').strip() not in dangling:
            continue
        new_content = frontmatter.update(content, {}, remove=['milestone'], path=filepath)
        mig.write(filepath, new_content, detail="dangling template milestone removed")


def _v1_5_enrich_issues_frontmatter(all_issue_files, today_str, mig):
    for filepath in all_issue_files:
        is_done = "done" in os.path.dirname(filepath).replace("\\", "/").split("/")
        filename = os.path.basename(filepath)
        raw_slug = filename.replace(".md", "")
        clean_slug = raw_slug.split("--", 1)[1] if "--" in raw_slug else raw_slug
        issue_type = filename.split("--", 1)[0] if "--" in filename else "feat"

        try:
            content = textio.read_text(filepath)
        except UnicodeDecodeError as exc:
            mig.note_skipped(filepath, f"not valid UTF-8 ({exc.reason})")
            continue
        fields, _ = parse_yaml_frontmatter(content, path=filepath)
        if fields is None:
            continue

        updates = {}
        removals = []
        slug = fields.get('slug') or clean_slug
        if fields.get('protocol') != 'along':
            updates['protocol'] = 'along'
        for key, value in (('slug', slug),
                           ('type', fields.get('type') or issue_type),
                           ('priority', fields.get('priority') or 'medium'),
                           ('created', fields.get('created') or today_str),
                           ('agent', fields.get('agent') or 'antigravity')):
            if not fields.get(key):
                updates[key] = value
        created = fields.get('created') or updates.get('created') or today_str
        if not fields.get('updated'):
            updates['updated'] = created
        updated = fields.get('updated') or updates.get('updated') or created

        if is_done:
            if fields.get('status') not in ('done', 'superseded', 'cancelled', 'duplicate'):
                updates['status'] = 'done'
            if not fields.get('completed'):
                updates['completed'] = updated
        else:
            if not fields.get('status'):
                updates['status'] = 'open'
            if 'completed' in fields:
                removals.append('completed')

        if not fields.get('tags'):
            tags = []
            if 'mcp' in slug: tags.append('mcp')
            if 'kb' in slug or 'knowledge' in slug: tags.append('kb')
            if 'dashboard' in slug or 'analytics' in slug or 'dash' in slug: tags.append('dashboard')
            updates['tags'] = tags

        if 'blocked_by' not in fields:
            updates['blocked_by'] = []
        if 'related' not in fields:
            updates['related'] = []
        if 'parent' in fields and not fields['parent']:
            removals.append('parent')

        if updates or removals:
            new_content = frontmatter.update(
                content, updates, remove=removals, path=filepath,
                place_after={'completed': 'status', 'updated': 'created'})
            mig.write(filepath, new_content, detail="front-matter normalized")


def _v1_5_enrich_sessions_frontmatter(working_dir, today_str, mig):
    session_files = glob.glob(os.path.join(working_dir, "SESSIONS", "**", "*.md"), recursive=True)
    for filepath in session_files:
        try:
            content = textio.read_text(filepath)
        except UnicodeDecodeError as exc:
            mig.note_skipped(filepath, f"not valid UTF-8 ({exc.reason})")
            continue
        fields, _ = parse_yaml_frontmatter(content, path=filepath)
        if fields is None:
            continue

        updates = {}
        if fields.get('protocol') != 'along':
            updates['protocol'] = 'along'
        defaults = (
            ('date', today_str),
            ('slug', os.path.basename(filepath).replace('.md', '')),
            ('agent', 'antigravity'),
            ('branch', 'main'),
            ('commit', 'unknown'),
            ('summary', 'Work session log.'),
        )
        for key, value in defaults:
            if key not in fields:
                updates[key] = value
        for key in ('issues_advanced', 'issues_completed', 'decisions'):
            if key not in fields:
                updates[key] = []

        if updates:
            new_content = frontmatter.update(content, updates, path=filepath)
            mig.write(filepath, new_content, detail="front-matter normalized")


def step_migrate_v1_5_entity_ecosystem(mig, repo_root, working_dir):
    today_str = datetime.now().strftime("%Y-%m-%d")
    today_year = datetime.now().strftime("%Y")

    _v1_5_ensure_directory_skeleton(working_dir, today_year, mig)

    done_issues = glob.glob(os.path.join(working_dir, "ISSUES", "done", "*.md"))
    active_issues = glob.glob(os.path.join(working_dir, "ISSUES", "*.md"))

    _v1_5_enrich_issues_frontmatter(done_issues + active_issues, today_str, mig)
    _v1_5_enrich_sessions_frontmatter(working_dir, today_str, mig)
    _v1_5_drop_unresolved_template_milestones(working_dir, mig)
    return True

# ----------------------------------------------------------------------
# Step 4: v1.5.7 -> v2.0.0 (Transition to Along & .along/ Directory)
# ----------------------------------------------------------------------
#: What a legacy `.agents/` can hold that is Along's and moves to `.along/`. Anything else in
#: that folder belongs to another tool (`.agents/` is also a third-party convention).
LEGACY_AGENTS_FILES = (
    "ISSUES.md", "DECISIONS.md", "HISTORY.md", "CONTEXT.md",
    "GLOSSARY.md", "VISION.md", "DASHBOARD.md", "dashboard.html", "TASKS.md",
)
LEGACY_AGENTS_DIRS = (
    "ISSUES", "MILESTONES", "RISKS", "SPIKES", "CHECKLISTS", "SESSIONS", "KB", "TASKS",
)


def legacy_agents_entries(agents_dir):
    """Names in `agents_dir` the migration would move. An `.agents/` with none of them is
    left where it is and is no reason to run the version chain again."""
    return [name for name in LEGACY_AGENTS_FILES + LEGACY_AGENTS_DIRS
            if os.path.exists(os.path.join(agents_dir, name))]


def _v2_0_adopt_agents_directory(mig, agents_dir, along_dir):
    recognized_files = LEGACY_AGENTS_FILES
    recognized_dirs = LEGACY_AGENTS_DIRS

    moved_count = 0
    if os.path.exists(agents_dir):
        mig.makedirs(along_dir)

        # 1. Adopt recognised top-level files
        for fname in recognized_files:
            src = os.path.join(agents_dir, fname)
            dst = os.path.join(along_dir, fname)
            if os.path.exists(src):
                if mig.adopt(src, dst) != "absent":
                    moved_count += 1

        # 2. Adopt recognised subdirectories, file by file on a collision
        for dname in recognized_dirs:
            src = os.path.join(agents_dir, dname)
            dst = os.path.join(along_dir, dname)
            if os.path.exists(src):
                mig.adopt_tree(src, dst)
                moved_count += 1

        # 3. Clean up .agents/ only when nothing of the user's is left in it
        mig.rmdir_if_empty(agents_dir)
    return moved_count


def _read_or_skip(mig, path):
    """The text of `path`, or None when it cannot be read: the file is recorded as skipped
    and the migration goes on. One unreadable file (a path over the platform limit, a lock,
    bytes that are not UTF-8) never ends a run. [bug--migration-walks-worktrees]"""
    try:
        return textio.read_text(path)
    except UnicodeDecodeError as exc:
        reason = f"not valid UTF-8 ({exc.reason})"
    except OSError as exc:
        reason = f"cannot be read ({exc.strerror or type(exc).__name__})"
    mig.note_skipped(path, reason)
    print(f"   [WARN] {path}: {reason}; skipped.", file=sys.stderr)
    return None


def _v2_0_inject_protocol_frontmatter(along_dir, mig):
    if os.path.exists(along_dir):
        for fpath in migration.state_files(along_dir):
            content = _read_or_skip(mig, fpath)
            if content is None:
                continue
            fields, _ = parse_yaml_frontmatter(content, path=fpath)
            if fields and fields.get('protocol') != 'along':
                updated = frontmatter.update(content, {'protocol': 'along'}, path=fpath)
                mig.write(fpath, updated, detail="protocol: along injected")


def _v2_0_update_agents_protocol_markers(repo_root, mig):
    for amd in migration.context_files(repo_root, "AGENTS.md"):
        content = _read_or_skip(mig, amd)
        if content is None:
            continue
        original = content

        # Replace markers and deduplicate
        content = re.sub(
            r"<!-- BEGIN ACTDIM-AGENTS-PROTOCOL (.*?) -->",
            r"<!-- BEGIN ALONG-PROTOCOL \1 -->",
            content
        )
        content = re.sub(r"<!-- END ACTDIM-AGENTS-PROTOCOL -->", r"<!-- END ALONG-PROTOCOL -->", content)
        newline = textio.detect_newline(content)
        content = re.sub(r"(?:<!-- BEGIN ALONG-PROTOCOL (.*?) -->\s*){2,}",
                         f"<!-- BEGIN ALONG-PROTOCOL \\1 -->{newline}", content)
        content = re.sub(r"(?:<!-- END ALONG-PROTOCOL -->\s*){2,}",
                         f"<!-- END ALONG-PROTOCOL -->{newline}", content)
        content = re.sub(r"# ACTDIM-AGENTS-PROTOCOL v\d+\.\d+\.\d+", f"# ALONG-PROTOCOL v{CURRENT_PROTOCOL_VERSION}", content)
        content = re.sub(r"# ALONG-PROTOCOL v\d+\.\d+\.\d+", f"# ALONG-PROTOCOL v{CURRENT_PROTOCOL_VERSION}", content)

        needs_legacy_rename = (
            "ACTDIM-AGENTS-PROTOCOL" in original
            or (".agents/" in original and ".along/" not in original)
            or re.search(r"(?<![\w/-])/(init-agents|update-agents|repo-dashboard)(?![\w-])",
                         original) is not None
        )
        if needs_legacy_rename:
            content = content.replace(".agents/", ".along/")
            for legacy, current in (("init-agents", "along-init"),
                                    ("update-agents", "along-update"),
                                    ("init-kb", "along-init-kb"),
                                    ("sync-kb", "along-sync-kb"),
                                    ("search-kb", "along-search-kb"),
                                    ("repo-dashboard", "along-dash"),
                                    ("dashboard", "along-dash")):
                content = re.sub(rf"(?<![\w/-])/{legacy}(?![\w-])", f"/{current}", content)

        if content != original:
            mig.write(amd, content, detail="protocol markers and legacy names updated",
                      announce=True)


def _v2_0_update_crg_ignore(repo_root, mig):
    crg_ignore = os.path.join(repo_root, ".code-review-graph-ignore")
    if os.path.exists(crg_ignore):
        try:
            c = textio.read_text(crg_ignore)
        except UnicodeDecodeError as exc:
            mig.note_skipped(crg_ignore, f"not valid UTF-8 ({exc.reason})")
            c = None
        if c is not None and ".agents/" in c and ".along/" not in c:
            mig.write(crg_ignore, c.replace(".agents/", ".along/"),
                      detail=".agents/ -> .along/", announce=True)


def _v2_0_migrate_home_directories(mig):
    user_home = os.path.expanduser("~")
    for label, old, new in (
            ("config", os.path.join(user_home, ".config", "opencode", "actdim-agents"),
             os.path.join(user_home, ".config", "opencode", "actdim-along")),
            ("cache", os.path.join(user_home, ".cache", "actdim-agents"),
             os.path.join(user_home, ".cache", "actdim-along"))):
        if os.path.exists(old) and not os.path.exists(new):
            try:
                mig.move(old, new, f"legacy {label} directory renamed")
            except OSError as exc:
                print(f"   [WARN] could not rename the legacy {label} directory "
                      f"{old}: {exc}", file=sys.stderr)


def step_migrate_v2_0_along_directory(mig, repo_root):
    """Bring legacy `.agents/` content into `.along/` without losing either side."""
    agents_dir = os.path.join(repo_root, ".agents")
    along_dir = os.path.join(repo_root, ".along")

    moved_count = _v2_0_adopt_agents_directory(mig, agents_dir, along_dir)
    _v2_0_inject_protocol_frontmatter(along_dir, mig)
    _v2_0_update_agents_protocol_markers(repo_root, mig)
    _v2_0_update_crg_ignore(repo_root, mig)
    _v2_0_migrate_home_directories(mig)

    return moved_count

def sanitize_markdown_typography(mig, target_dir):
    """Repair banned typography under `target_dir`, returning the file count.

    A migration is an explicitly requested rewrite, so write mode is correct here -
    unlike the commit and release paths, which only verify. What is not correct, and
    was the previous behaviour, is reading each candidate with `errors="ignore"` and
    then overwriting it: that deleted every undecodable byte in any file that was not
    valid UTF-8. `alongkit.sanitizer` reads strictly, skips and reports such a file,
    and preserves the line endings of the ones it does rewrite. It also applies the
    whole forbidden-character table rather than only the two dashes this function
    used to know about.
    """
    # Looked at before it is touched, so a clean tree neither takes a backup nor
    # reports an operation it did not perform.
    report = sanitizer.run(target_dir, mode=sanitizer.Mode.DRY_RUN)
    for skipped in report.skipped:
        mig.note_skipped(skipped.path, f"typography: {skipped.reason}")
        print(f"   [Warning] typography: skipped {skipped.path} ({skipped.reason})")
    if not report.files_with_findings:
        return 0
    if not mig.dry_run:
        mig.ensure_backup()
        report = sanitizer.run(target_dir, mode=sanitizer.Mode.WRITE)
    mig.record("sanitize typography", target_dir,
               f"{report.files_with_findings} file(s)")
    return report.files_with_findings

def validate_and_build_entity_graph(along_dir):
    """
    Builds entity dependency graph from .along/ (or fallback .agents/) and checks for cycles & dangling references.
    """
    nodes = {}
    edges = []
    errors = []
    warnings = []

    # Collect entity files
    entity_patterns = [
        ("issue", os.path.join(along_dir, "ISSUES", "**", "*.md")),
        ("risk", os.path.join(along_dir, "RISKS", "*.md")),
        ("spike", os.path.join(along_dir, "SPIKES", "*.md")),
        ("milestone", os.path.join(along_dir, "MILESTONES", "*.md")),
    ]

    for etype, pattern in entity_patterns:
        for fpath in glob.glob(pattern, recursive=True):
            fname = os.path.basename(fpath)
            if fname in ["ISSUES.md", "README.md"]:
                continue
            key = fname.replace(".md", "")
            clean_slug = key.split("--", 1)[1] if "--" in key else key
            fields, _ = parse_yaml_frontmatter(textio.read_text(fpath, strict=False), path=fpath)
            fm = fields or {}
            node_data = {
                "key": key,
                "slug": fm.get("slug", clean_slug),
                "type": etype,
                "status": fm.get("status", "open"),
                "fm": fm,
                "file": fpath
            }
            nodes[key] = node_data
            if clean_slug != key:
                nodes[clean_slug] = node_data

    # Dangling references come from the shared validator (ancestor contexts included);
    # the migration reports them as warnings, not errors.
    from alongkit import entities
    try:
        report = entities.validate_entities(os.path.dirname(os.path.abspath(along_dir)))
    except (UnicodeDecodeError, ValueError) as exc:
        report = {"errors": []}
        warnings.append(f"Entity reference validation skipped: {exc}")
    for rel, message in report["errors"]:
        if message.startswith("dangling "):
            warnings.append(f"Dangling link in {repo.normalize_posix(rel)}: {message}")

    # Collect edges for the blocked_by cycle check
    adj_blocked = {}
    visited_keys = set()
    for key, data in nodes.items():
        if data["key"] in visited_keys:
            continue
        visited_keys.add(data["key"])
        fm = data["fm"]
        k = data["key"]
        adj_blocked[k] = []

        # blocked_by
        blocked_by = fm.get("blocked_by") or []
        if isinstance(blocked_by, str):
            blocked_by = [blocked_by]
        for b in blocked_by:
            if not b:
                continue
            edges.append({"source": b, "target": k, "type": "blocks"})
            adj_blocked[k].append(b)

        # related
        related = fm.get("related") or []
        if isinstance(related, str):
            related = [related]
        for r in related:
            if r:
                edges.append({"source": k, "target": r, "type": "related"})

        # parent
        parent = fm.get("parent")
        if parent:
            edges.append({"source": parent, "target": k, "type": "parent_of"})


    # Cycle detection in blocked_by DAG
    state = {}  # 0=unvisited, 1=visiting, 2=visited
    def dfs(n, path):
        state[n] = 1
        for neighbor in adj_blocked.get(n, []):
            if neighbor not in state or state[neighbor] == 0:
                if neighbor in adj_blocked and dfs(neighbor, path + [neighbor]):
                    return True
            elif state[neighbor] == 1:
                cycle_str = " -> ".join(path + [neighbor])
                errors.append(f"Dependency cycle detected in blocked_by graph: {cycle_str}")
                return True
        state[n] = 2
        return False

    for n in list(adj_blocked.keys()):
        if state.get(n, 0) == 0:
            dfs(n, [n])

    return nodes, edges, errors, warnings

# ----------------------------------------------------------------------

# ----------------------------------------------------------------------
# ----------------------------------------------------------------------
# ----------------------------------------------------------------------
# ----------------------------------------------------------------------
# Step 7: v2.0 -> v2.1 (Knowledge Base -> docs/)
# ----------------------------------------------------------------------
def step_migrate_v2_1_docs_wiki_and_archive(mig, repo_root, interactive=True):
    # Locate along_kb_sync.py via shared resolver
    kb_script = repo.resolve_tool_script("along_kb_sync.py", repo_root, skill_folder="along-kb-sync")

    # The KB engine owns its own dry-run: `--check` inspects and reports without
    # writing, so a migration plan covers the KB step too instead of stopping at it.
    kb_args = ["--check"] if mig.dry_run else []
    if kb_script:
        res = proc.run_python([kb_script, repo_root, *kb_args])
        if res.ok:
            verb = "would be migrated" if mig.dry_run else "migrated"
            print(f"   [OK] Knowledge Base {verb} to docs/.")
        else:
            err_msg = f"along_kb_sync returned code {res.returncode}: {res.stderr.strip()}"
            print(f"   [WARN] {err_msg}")
            mig.record_error(err_msg)
    else:
        # Fallback: import if in sys.path
        try:
            import along_kb_sync
            along_kb_sync.sync_kb(repo_root, check_only=mig.dry_run)
            print("   [OK] Knowledge Base migrated to docs/ via import.")
        except (ImportError, AttributeError, OSError, ValueError) as e:
            err_msg = f"Step 7 Knowledge Base migration fallback error: {e}"
            print(f"   [WARN] {err_msg}")
            mig.record_error(err_msg)

    # Final cleanup: purge legacy .along/KB and .agents/KB. Both
    # are backed up first; their content has already been ingested into docs/, but a
    # deletion the user cannot undo is not the migration's call to make.
    for old_kb in [os.path.join(repo_root, ".along", "KB"), os.path.join(repo_root, ".agents", "KB")]:
        mig.discard(old_kb, "Knowledge Base now lives in docs/")

    # Explicitly evaluate CONTEXT.md to salvage substantive documentation into docs/
    context_file = os.path.join(repo_root, ".along", "CONTEXT.md")
    if os.path.exists(context_file):
        try:
            content = textio.read_text(context_file, strict=False)
        except (OSError, UnicodeDecodeError):
            content = ""
            
        lines = [l.strip() for l in content.splitlines() if l.strip()]
        is_substantive = len(lines) > 2
        if is_substantive and len(lines) <= 4:
            text = " ".join(lines).lower()
            if "context" in text and ("add" in text or "project" in text or "replace" in text):
                is_substantive = False
                
        if is_substantive:
            today_str = datetime.now().strftime("%Y-%m-%d")
            fm = {
                "protocol": "along",
                "slug": "legacy-context",
                "title": "Legacy Project Context",
                "type": "topic",
                "created": today_str,
                "updated": today_str,
                "tags": ["legacy", "context"]
            }
            docs_dir = os.path.join(repo_root, "docs")
            mig.makedirs(docs_dir)
            wiki_path = os.path.join(docs_dir, "topic--legacy-context.md")
            
            if not os.path.exists(wiki_path):
                mig.write(wiki_path, dump_yaml_frontmatter(fm, content), 
                          detail="synthesized from legacy CONTEXT.md", announce=True)
            
            mig.discard(context_file, "CONTEXT.md synthesized into docs/")
        else:
            mig.discard(context_file, "empty or boilerplate CONTEXT.md discarded")


def step_repair_legacy_frontmatter_colons(mig, target_dir, detected_version):
    """Safely repair unquoted colons in legacy front-matter scalar fields.

    Active ONLY when detected_version < 2.2.9 (prior to ruamel.yaml integration).
    """
    if semver.parse(detected_version) >= V2_2_9 or not os.path.exists(target_dir):
        return 0

    repaired_count = 0
    for fpath in migration.state_files(target_dir):
        content = _read_or_skip(mig, fpath)
        if content is None:
            continue

        fields, _, error = frontmatter.try_parse(content, path=fpath)
        if error:
            repaired_content, _ = repair_unquoted_frontmatter_scalars(content, path=fpath)
            if repaired_content is not None:
                mig.write(fpath, repaired_content, detail="repaired unquoted front-matter colons", announce=True)
                repaired_count += 1
    if repaired_count > 0:
        verb = "would repair" if mig.dry_run else "Repaired"
        print(f"   {verb} unquoted front-matter colons in {repaired_count} entity file(s).")
    return repaired_count


def scan_shell_escape_artifacts_in_docs(repo_root, detected_version):
    """Advisory diagnostic scan for shell-escaping artifacts in docs/ when migrating from v2.0.0 <= v < v2.2.9.

    Reports warnings for manual review without modifying any files on disk.
    """
    if not (semver.parse(detected_version) >= V2_0_0 and semver.parse(detected_version) < V2_2_9):
        return []

    docs_dir = os.path.join(repo_root, "docs")
    if not os.path.isdir(docs_dir):
        return []

    warnings = []
    paired_backslash_re = re.compile(r'(?<![A-Za-z0-9_/\\])\\([A-Za-z0-9_.]+(?:\([^)]*\))?)\\(?![A-Za-z0-9_/\\])')
    escaped_quote_re = re.compile(r'\\"')

    for f in sorted(os.listdir(docs_dir)):
        if not f.endswith(".md"):
            continue
        fpath = os.path.join(docs_dir, f)
        try:
            content = textio.read_text(fpath, strict=False)
        except (OSError, UnicodeDecodeError):
            continue

        in_fence = False
        for line_idx, line in enumerate(content.splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith("```") or stripped.startswith("~~~"):
                in_fence = not in_fence
                continue
            if in_fence:
                continue

            line_no_inline = re.sub(r'`[^`]+`', '', line)

            for match in paired_backslash_re.finditer(line_no_inline):
                matched_str = match.group(0)
                rel_f = os.path.relpath(fpath, repo_root).replace('\\', '/')
                warnings.append(f"{rel_f}:{line_idx}: Suspicious paired backslashes '{matched_str}' (possible shell-escaped backticks; manual review recommended)")

            if escaped_quote_re.search(line_no_inline):
                rel_f = os.path.relpath(fpath, repo_root).replace('\\', '/')
                warnings.append(f"{rel_f}:{line_idx}: Suspicious escaped quote '\\\"' in prose (manual review recommended)")

    return warnings


def _should_run_migrations(repo_root, along_dir, agents_dir, recorded_version, force):
    dec_file = os.path.join(along_dir, "DECISIONS.md")
    dec_dir = os.path.join(along_dir, "DECISIONS")
    needs_modular_decisions = False
    if os.path.isfile(dec_file) and not os.path.isdir(dec_dir):
        try:
            with open(dec_file, "r", encoding="utf-8", errors="ignore") as _df:
                _head = _df.read(200)
            if "<!-- Generated projection from .along/DECISIONS" not in _head:
                needs_modular_decisions = True
        except OSError:
            pass

    has_spurious_hooks = False
    if not repo.is_dev_repo(repo_root):
        for candidate in [
            os.path.join(repo_root, ".agents", "hooks.json"),
            os.path.join(repo_root, "scripts", "along_hook.py"),
            os.path.join(repo_root, ".along", "scripts", "along_hook.py"),
        ]:
            if os.path.exists(candidate):
                has_spurious_hooks = True
                break

    if (recorded_version == CURRENT_PROTOCOL_VERSION
            and not legacy_agents_entries(agents_dir)
            and not needs_modular_decisions
            and not has_spurious_hooks
            and not force):
        return False
    return True


# Main Migration Controller
# ----------------------------------------------------------------------
def run_migrations(repo_root, dry_run=True, force=False, backup=True, verbose=False):
    """Run every migration step against `repo_root` and return a process exit code.


    In dry-run mode no step writes anything: each one reports what it would do, and
    the plan is printed in full at the end. This is the default for any caller that is
    not a human at a terminal, because the two ways this engine used to run - from the
    installer and from the test suite - were both invocations nobody asked for.
    """
    along_dir = os.path.join(repo_root, ".along")
    agents_dir = os.path.join(repo_root, ".agents")

    if not os.path.exists(along_dir) and not os.path.exists(agents_dir):
        print(f"No .along/ or .agents/ directory found in {repo_root}. Run /along-init first.")
        return 0

    detected_version = detect_protocol_version(repo_root)
    recorded_version = migration.read_state(along_dir)
    print("==================================================")
    print("-> ALONG Migration Engine")
    print(f"   Target: {repo_root}")
    print(f"   Mode:   {'dry run (nothing is written)' if dry_run else 'apply'}")
    print(f"   Detected Protocol Version: v{detected_version}")
    print(f"   Recorded Migration State:  {'v' + recorded_version if recorded_version else 'none'}")
    print(f"   Target Protocol Version:   v{CURRENT_PROTOCOL_VERSION}")
    print("==================================================")

    if not _should_run_migrations(repo_root, along_dir, agents_dir, recorded_version, force):
        # The VISION check and the diagnostics untrack are standalone passes: a root
        # VISION.md can reappear at any time, and a repository already at the current
        # version can still carry diagnostics committed long ago. Healing either must not
        # re-run the whole version chain.
        from alongkit import gitgates, yamlcfg
        heal_vision = bool(scaffold.find_root_file(repo_root, scaffold.VISION_FILENAME)
                           and os.path.isdir(along_dir))
        heal_diagnostics = bool(gitgates.tracked_diagnostics(repo_root))
        heal_retired = bool(retired_gate_artifacts(repo_root))
        heal_entities = bool(legacy_entity_dirs(repo_root))
        heal_legacy_protocol = bool(legacy_protocol_reference_exists(repo_root))
        heal_repo_config = bool(yamlcfg.find_legacy_repo_files(repo_root))
        heal_done_archive = done_archive_needs_partition(repo_root)
        heal_revision = os.path.isdir(along_dir) and not migration.layout_revision_recorded(along_dir)
        if (heal_revision or heal_vision or heal_diagnostics or heal_retired or heal_entities
                or heal_legacy_protocol or heal_repo_config or heal_done_archive):
            mig = migration.Migration(repo_root, dry_run=dry_run, state_dir=along_dir, backup=backup)
            if heal_vision:
                step_reconcile_root_vision_and_notes(mig, repo_root)
            if heal_diagnostics:
                step_untrack_diagnostics(mig, repo_root)
            if heal_retired:
                step_remove_retired_gate_artifacts(mig, repo_root)
            if heal_entities:
                step_slim_entity_model(mig, repo_root)
            if heal_legacy_protocol:
                step_relocate_protocol_reference(mig, repo_root)
            if heal_repo_config:
                step_migrate_repo_config(mig, repo_root)
            if heal_done_archive:
                step_partition_done_archive(mig, repo_root)
            if not mig.errors:
                mig.record_layout_revision()
            for line in mig.summary():
                print(line)
            return 1 if mig.errors else 0
        _report_root_notes(repo_root)
        print(f"-> Already at v{CURRENT_PROTOCOL_VERSION}; nothing to do. "
              "Use --force to re-run every step.")
        return 0

    mig = migration.Migration(repo_root, dry_run=dry_run, state_dir=along_dir,
                              backup=backup)

    # Initial target directory for legacy steps
    target_working_dir = along_dir if os.path.exists(along_dir) else agents_dir

    # Step 1
    print("-> Step 1 [v1.0 -> v1.1]: Verifying ISSUES directory structure...")
    step_migrate_v1_1_tasks_to_issues(mig, target_working_dir)

    # Step 2
    print("-> Step 2 [v1.1 -> v1.3]: Scaffolding Knowledge Base (KB) & Code Graph ignore...")
    step_migrate_v1_3_kb_scaffolding(mig, repo_root, target_working_dir)

    # Step 2b: Repair legacy front-matter colons before entity enrichment
    if semver.parse(detected_version) < V2_2_9:
        print("-> Step 2b [v1.5 -> v2.2.8]: Repairing unquoted front-matter colons...")
        step_repair_legacy_frontmatter_colons(mig, target_working_dir, detected_version)

    # Step 3
    print("-> Step 3 [v1.3 -> v1.5]: Upgrading Entity Ecosystem, Milestones & Relationships...")
    step_migrate_v1_5_entity_ecosystem(mig, repo_root, target_working_dir)

    # Step 4: Along v2.0.0 Migration
    print("-> Step 4 [v1.5 -> v2.0]: Migrating to .along/ directory & injecting protocol: along metadata...")
    step_migrate_v2_0_along_directory(mig, repo_root)

    active_along_dir = os.path.join(repo_root, ".along")
    if semver.parse(detected_version) < V2_2_9 and os.path.exists(active_along_dir):
        step_repair_legacy_frontmatter_colons(mig, active_along_dir, detected_version)

    # Step 5: Typography sanitation
    print("-> Step 5: Sanitizing Markdown typography (replacing banned characters with ASCII)...")
    sanitized_count = (sanitize_markdown_typography(mig, active_along_dir)
                       if os.path.exists(active_along_dir) else 0)
    if sanitized_count > 0:
        verb = "would sanitize" if dry_run else "Sanitized"
        print(f"   {verb} typography in {sanitized_count} Markdown files.")

    # Step 6: Validate entity graph
    errors = []
    if os.path.exists(active_along_dir):
        print("-> Step 6: Validating Entity Relationships & Dependency Graph...")
        nodes, edges, errors, warnings = validate_and_build_entity_graph(active_along_dir)
        print(f"   Entities parsed: {len(set(d['key'] for d in nodes.values()))}, Total links: {len(edges)}")
        for w in warnings:
            print(f"   [WARN] {w}")
        for e in errors:
            print(f"   [ERROR] {e}")

        if errors:
            print("-> [FAIL] Migration completed with graph validation errors.")

    # Step 7: v2.1.0 Docs & LLM-Wiki migration
    print("-> Step 7 [v2.0 -> v2.1]: Migrating Knowledge Base to docs/...")
    step_migrate_v2_1_docs_wiki_and_archive(mig, repo_root)

    # Step 8: v2.2.x -> v2.2.6 Inbound Link Rewriting & Integrity Verification
    print("-> Step 8 [v2.2.x -> v2.2.6]: Retroactively repairing broken README links & verifying integrity...")
    step_migrate_v2_2_5_link_rewriting_and_integrity(mig, repo_root, detected_version)

    # Step 8b: Advisory scan for shell-escaping artifacts in docs/ (gated to v2.0.0 <= v < v2.2.9)
    if semver.parse(detected_version) >= V2_0_0 and semver.parse(detected_version) < V2_2_9:
        print("-> Step 8b [v2.0 -> v2.2.8]: Advisory scan for potential shell-escaping artifacts in docs/...")
        shell_warnings = scan_shell_escape_artifacts_in_docs(repo_root, detected_version)
        if shell_warnings:
            print(f"   [Notice] Found {len(shell_warnings)} potential shell-escaping artifact(s) in docs/:")
            for sw in shell_warnings:
                print(f"      [WARN] {sw}")
            mig.record("advisory shell scan", repo_root, f"{len(shell_warnings)} warning(s)", announce=False)
        else:
            print("   [OK] No suspicious shell-escaping artifacts detected in docs/.")

    # Step 9: v2.2.26+ Generate .along/CONSTRAINTS.md projection from DECISIONS.md
    decisions_file = os.path.join(repo_root, ".along", "DECISIONS.md")
    constraints_file = os.path.join(repo_root, ".along", "CONSTRAINTS.md")
    if (os.path.isfile(decisions_file)
            and not os.path.isfile(constraints_file)
            and semver.parse(detected_version) < V2_2_26):
        print("-> Step 9 [< v2.2.26]: Generating .along/CONSTRAINTS.md from DECISIONS.md...")
        if not dry_run:
            try:
                from alongkit import entities
                out_path = entities.sync_constraints(repo_root)
                mig.record("constraints projection", out_path, "generated")
            except (OSError, ValueError) as e:
                print(f"   [WARN] Could not generate CONSTRAINTS.md: {e}")
        else:
            print("   [DRY-RUN] Would generate .along/CONSTRAINTS.md")

    # Step 10: v3.0.0 Version SSOT cleanup & KB schema decoupling
    if semver.parse(detected_version) < V3_0_0 or force:
        print("-> Step 10 [< v3.0.0]: Cleaning up version declarations in docs/ and skills/...")
        step_migrate_v3_0_version_ssot_cleanup(mig, repo_root, detected_version)

    # Step 11: v3.1.0+ Modular Decisions Architecture
    print("-> Step 11 [v3.1.0+]: Checking modular decisions architecture (.along/DECISIONS/)...")
    step_migrate_v3_1_modular_decisions(mig, repo_root, detected_version, force=force)

    # Step 12: Clean legacy local hook artifacts and workarounds from consumer repositories
    print("-> Step 12: Checking legacy local hook artifacts in consumer repositories...")
    from alongkit.hooks.config import purge_local_along_hooks
    purged = purge_local_along_hooks(repo_root, dry_run=dry_run)
    for p in purged:
        action_verb = "Would clean" if dry_run else "Cleaned"
        mig.record("legacy hook cleanup", p, "would purge" if dry_run else "purged")
        print(f"   [{'DRY-RUN' if dry_run else 'OK'}] {action_verb} legacy local hook artifact: {p}")

    # Step 13: one VISION per context, root notes surfaced for the agent
    step_reconcile_root_vision_and_notes(mig, repo_root)

    # Step 14: per-machine diagnostics leave the git index
    step_untrack_diagnostics(mig, repo_root)

    # Step 15: state and config of the retired circuit breaker and tool-nature classifier
    step_remove_retired_gate_artifacts(mig, repo_root)

    # Step 16: risks and spikes become issues, scaffolded checklists go
    step_slim_entity_model(mig, repo_root)

    # Step 17: relocate protocol reference from docs/ to .along/PROTOCOL.md
    step_relocate_protocol_reference(mig, repo_root)

    # Step 18: migrate legacy repo config files into .along/config.yaml
    step_migrate_repo_config(mig, repo_root)

    # Step 19: closed issues move from flat ISSUES/done/ into ISSUES/done/YYYY/MM/
    step_partition_done_archive(mig, repo_root)

    # The state marker is written last, so a run that died halfway is not recorded as
    # a completed migration.
    if not dry_run and not errors and not mig.errors:
        mig.record_state(CURRENT_PROTOCOL_VERSION)
        mig.record_layout_revision()


    print("--------------------------------------------------")
    for line in mig.summary():
        print(line)
    print("--------------------------------------------------")

    has_failures = bool(errors or mig.errors)

    if dry_run:
        status_msg = "[WARN] Dry run complete with errors." if has_failures else "[OK] Dry run complete; no file was written."
        print(f"-> {status_msg} Re-run with --apply to "
              f"perform the Along v{CURRENT_PROTOCOL_VERSION} migrations & validations.")
        return 1 if has_failures else 0

    if has_failures:
        print(f"-> [FAIL] Along v{CURRENT_PROTOCOL_VERSION} migration completed with errors.")
        return 1

    print(f"-> [OK] All Along v{CURRENT_PROTOCOL_VERSION} migrations & validations completed successfully!")
    return 0

def _report_root_notes(repo_root):
    notes = scaffold.find_root_notes(repo_root)
    for note in notes:
        print(f"   [AGENT ACTION] Route root note {os.path.basename(note)} into docs/topic--*.md, "
              ".along/VISION.md or entities, then delete it.")
    return notes


def step_reconcile_root_vision_and_notes(mig, repo_root):
    """Step 13 [v4.4.4]: a folder's own root VISION.md ends up only in `.along/VISION.md`.

    Mechanical part only (see `alongkit.scaffold.reconcile_root_vision`): move,
    deduplicate, or merge under an `along:imported-vision needs-restructure` marker,
    with links repointed. Decomposing a merged section is the agent's job; `along
    doctor` reports a marker that is still there.
    """
    print("-> Step 13 [v4.4.4]: Reconciling root VISION.md into .along/VISION.md...")
    result = scaffold.reconcile_root_vision(repo_root, mig)
    action = result["action"]
    if action == "none":
        print("   [OK] No root VISION.md outside .along/.")
    elif action == "merged-needs-restructure":
        print("   [AGENT ACTION] .along/VISION.md has an imported section; decompose it "
              "(scope/non-goals/roadmap stay; architecture -> docs/; backlog -> ISSUES/MILESTONES) "
              "and remove its markers.")
    _report_root_notes(repo_root)
    return action


def step_untrack_diagnostics(mig, repo_root):
    """Step 14 [v4.4.5]: per-machine `.along/diagnostics/` files leave the git index.

    `repo.ensure_diagnostics_dir` makes the directory ignore itself, which does not untrack
    files committed before that. `git rm --cached` keeps them on disk and stages the
    removal for the next commit; a second run finds nothing, outside git it is a no-op.
    See [bug--diagnostics-files-stay-tracked].
    """
    from alongkit import gitgates
    print("-> Step 14 [v4.4.5]: Untracking per-machine .along/diagnostics/ files...")
    paths = gitgates.untrack_diagnostics(repo_root, dry_run=mig.dry_run)
    if not paths:
        print("   [OK] No tracked diagnostics files.")
    for path in paths:
        mig.record("untrack diagnostics", path, "git rm --cached (kept on disk)")
    return paths


#: Files only the circuit breaker (`alongkit.circuit`) and the tool-nature classifier
#: (`alongkit.hooks.toolnature`) read; both were removed in `debt--gate-simplification`.
RETIRED_DIAGNOSTICS = ("circuit_breaker.json", "syntax_churn.json")
RETIRED_STATE_FILES = ("tool_rules.yaml",)


def retired_gate_artifacts(repo_root):
    """Existing retired breaker/classifier files under `repo_root` (absolute paths)."""
    along_dir = os.path.join(repo_root, repo.STATE_DIR)
    if not os.path.isdir(along_dir):
        return []
    diag = os.path.join(along_dir, "diagnostics")
    candidates = [os.path.join(diag, name) for name in RETIRED_DIAGNOSTICS]
    candidates += [os.path.join(along_dir, name) for name in RETIRED_STATE_FILES]
    return [p for p in candidates if os.path.isfile(p)]


def _gates_yaml_has_tool_rules(repo_root):
    """True when `.along/rules/gates.yaml` still carries a top-level `tools:` section."""
    path = os.path.join(repo_root, repo.STATE_DIR, "rules", "gates.yaml")
    if not os.path.isfile(path):
        return False
    try:
        text = textio.read_text(path, strict=False)
    except (OSError, UnicodeDecodeError):
        return False
    return re.search(r"^tools\s*:", text, re.MULTILINE) is not None


def step_remove_retired_gate_artifacts(mig, repo_root):
    """Step 15 [v4.5.1]: remove what the retired circuit breaker and tool-nature classifier left.

    `circuit_breaker.json` / `syntax_churn.json` (per-machine breaker state) and
    `.along/tool_rules.yaml` (classifier rules) are read by nothing since
    `debt--gate-simplification`; they are discarded with a backup. A `tools:` section in
    the repository-owned `.along/rules/gates.yaml` is reported, never rewritten. The live
    activity traces (`activity_trace.json`, `activity/`) stay. A second run is a no-op.
    See [bug--wrap-misses-engine-writes].
    """
    print("-> Step 15 [v4.5.1]: Removing retired circuit-breaker and tool-classifier artifacts...")
    removed = retired_gate_artifacts(repo_root)
    for path in removed:
        mig.discard(path, "retired with the circuit breaker / tool-nature classifier (debt--gate-simplification)")
    if _gates_yaml_has_tool_rules(repo_root):
        gates_yaml = os.path.join(repo_root, repo.STATE_DIR, "rules", "gates.yaml")
        mig.record("review", gates_yaml, "top-level 'tools:' section is ignored since the tool-nature "
                   "classifier was removed; delete it by hand")
        print("   [WARN] .along/rules/gates.yaml has a 'tools:' section the engine no longer reads; "
              "remove it by hand.")
    if not removed:
        print("   [OK] No retired gate artifacts.")
    return removed


#: Risk/spike statuses that close the converted issue (it goes to `ISSUES/done/`).
_CLOSED_RISK_STATUSES = ("resolved", "mitigated", "closed", "done")
_CLOSED_SPIKE_STATUSES = ("concluded", "done", "closed")
#: Checklists migration Step 3 used to synthesize; the AGENTS.md checklist replaced them.
SCAFFOLD_CHECKLISTS = ("pre-commit.md", "stage-completion.md")
_REFERENCE_FIELDS = ("parent", "blocked_by", "related", "superseded_by", "duplicate_of", "target_issues")


def legacy_entity_dirs(repo_root):
    """Existing `.along/RISKS|SPIKES|CHECKLISTS/` folders under `repo_root` (absolute paths)."""
    from alongkit import entities
    along_dir = os.path.join(repo_root, repo.STATE_DIR)
    return [os.path.join(along_dir, d) for d in entities.LEGACY_ENTITY_DIRS
            if os.path.isdir(os.path.join(along_dir, d))]


def _legacy_records(directory):
    return sorted(os.path.join(directory, f) for f in os.listdir(directory)
                  if f.endswith(".md") and os.path.isfile(os.path.join(directory, f)))


def _existing_issue_keys(along_dir):
    from alongkit.entities import archive
    return {os.path.basename(p)[:-3] for p, _archived in archive.iter_issue_files(along_dir, include_done=True)}


def _front_matter_list(value):
    if value is None:
        return []
    return [str(v) for v in value] if isinstance(value, (list, tuple)) else [str(value)]


def _converted_issue(fm, body, *, itype, slug, closed, criterion, sections, extra_tags=(),
                     extra_related=(), drop=()):
    """Front matter and body of an issue converted from a legacy RISKS/SPIKES record.

    Unknown front-matter keys are carried over, so nothing the record held is lost.
    """
    from alongkit import entities
    from alongkit.version import CURRENT_PROTOCOL_VERSION
    today = datetime.now().strftime("%Y-%m-%d")
    priority = str(fm.get("priority") or fm.get("severity") or "medium").lower()
    if priority not in entities.PRIORITIES:
        priority = "medium"
    out = {
        "protocol": "along",
        "protocol_version": frontmatter.quoted(fm.get("protocol_version") or CURRENT_PROTOCOL_VERSION),
        "slug": slug,
        "type": itype,
        "status": "done" if closed else "open",
        "priority": priority,
        "created": str(fm.get("created") or today),
        "updated": str(fm.get("updated") or today),
    }
    if closed:
        out["completed"] = str(fm.get("completed") or fm.get("updated") or today)
    tags = _front_matter_list(fm.get("tags"))
    out["tags"] = tags + [t for t in extra_tags if t not in tags]
    out["blocked_by"] = _front_matter_list(fm.get("blocked_by"))
    related = _front_matter_list(fm.get("related"))
    out["related"] = related + [r for r in extra_related if r not in related]
    skip = set(out) | {"title", "status", "severity", "priority", "type", "tags", "blocked_by", "related"} | set(drop)
    for key, value in fm.items():
        if key not in skip:
            out[key] = value
    text = body.strip("\n")
    title = str(fm.get("title") or slug.replace("-", " ").capitalize())
    if not re.search(r"^# ", text, re.MULTILINE):
        text = f"# {title}\n\n{text}" if text else f"# {title}"
    for heading, content in sections:
        if f"## {heading}" not in text:
            text += f"\n\n## {heading}\n" + (f"\n{content}\n" if content else "")
    if "## Acceptance Criteria" not in text:
        text += f"\n\n## Acceptance Criteria\n- [{'x' if closed else ' '}] {criterion}\n"
    return out, text.rstrip("\n") + "\n"


def _convert_legacy_record(mig, src, along_dir, taken, *, kind):
    """Write one RISKS/SPIKES record as an issue; return (old_keys, new_key) or None when kept."""
    from alongkit import entities
    try:
        fm, body, err = frontmatter.try_parse(textio.read_text(src, strict=False), path=src)
    except (OSError, UnicodeDecodeError) as exc:
        mig.record("keep", src, f"unreadable: {exc}")
        return None
    if err is not None or not fm:
        mig.record("keep", src, "no parseable front matter; convert by hand")
        print(f"   [AGENT ACTION] {mig.rel(src)} has no parseable front matter; turn it into an issue by hand.")
        return None
    stem = os.path.basename(src)[:-3]
    raw_slug = str(fm.get("slug") or stem)
    status = str(fm.get("status") or "").lower()
    if kind == "risk":
        slug = raw_slug[len("risk--"):] if raw_slug.startswith("risk--") else raw_slug
        itype, closed = "debt", status in _CLOSED_RISK_STATUSES
        sections = [("Mitigation", str(fm.get("mitigation") or "").strip())]
        criterion = f"Risk resolved (migrated from RISKS/, status: {status or 'unknown'})" if closed \
            else "Risk mitigated, accepted or resolved"
        new_fm, new_body = _converted_issue(fm, body, itype=itype, slug=slug, closed=closed,
                                            criterion=criterion, sections=sections,
                                            extra_tags=("risk",), drop=("mitigation",))
        old_keys = {raw_slug, slug, f"risk--{slug}"}
    else:
        slug = entities.parse_key(raw_slug)[1]
        itype, closed = "spike", status in _CLOSED_SPIKE_STATUSES
        sections = [("Hypothesis", str(fm.get("hypothesis") or "").strip()),
                    ("Outcome", str(fm.get("outcome") or "").strip())]
        if not fm.get("hypothesis"):
            sections = sections[1:]
        adr = str(fm.get("resulting_adr") or "").strip()
        criterion = "Outcome recorded"
        new_fm, new_body = _converted_issue(fm, body, itype=itype, slug=slug, closed=closed,
                                            criterion=criterion, sections=sections,
                                            extra_related=(adr,) if adr else (),
                                            drop=("hypothesis", "outcome", "resulting_adr"))
        old_keys = {raw_slug, f"spike--{slug}"}
    key = entities.canonical_key(itype, slug)
    if key in taken:
        mig.record("keep", src, f"issue {key} already exists; merge by hand")
        print(f"   [AGENT ACTION] {mig.rel(src)} collides with existing issue {key}; merge it by hand.")
        return None
    dst = os.path.normpath(os.path.join(along_dir, "ISSUES", "done" if closed else "", f"{key}.md"))
    mig.makedirs(os.path.dirname(dst))
    mig.write(dst, frontmatter.render(new_fm, new_body),
              detail=f"converted from {mig.rel(src)}", announce=True)
    mig.discard(src, f"converted to issue {key}")
    taken.add(key)
    return old_keys, key


def _rewrite_references(mig, along_dir, mapping):
    """Point front-matter references at the converted issue keys."""
    if not mapping:
        return
    paths = []
    for sub in ("ISSUES", "MILESTONES", "DECISIONS"):
        paths += glob.glob(os.path.join(along_dir, sub, "**", "*.md"), recursive=True)
    for path in sorted(set(paths)):
        try:
            content = textio.read_text(path, strict=False)
        except (OSError, UnicodeDecodeError):
            continue
        fm, _body, err = frontmatter.try_parse(content, path=path)
        if err is not None or not fm:
            continue
        updates = {}
        for field in _REFERENCE_FIELDS:
            value = fm.get(field)
            if isinstance(value, (list, tuple)):
                new = [mapping.get(str(v), str(v)) for v in value]
                if new != [str(v) for v in value]:
                    updates[field] = new
            elif value is not None and str(value) in mapping:
                updates[field] = mapping[str(value)]
        if updates:
            mig.write(path, frontmatter.update(content, updates, path=path),
                      detail="references to converted risk/spike records")


def step_slim_entity_model(mig, repo_root):
    """Step 16 [v4.6.0]: RISKS/, SPIKES/ and CHECKLISTS/ leave the entity model.

    A risk becomes a `debt` issue tagged `risk` (severity -> priority, `mitigation` -> a
    `## Mitigation` section); a spike becomes a `spike--<slug>` issue (`hypothesis` /
    `outcome` -> sections, `resulting_adr` -> `related`). Resolved risks and concluded
    spikes land in `ISSUES/done/`. Front-matter references to the old keys are rewritten.
    The two synthesized checklists are discarded; any other checklist moves to
    `docs/topic--<slug>.md`. Every removal is backed up, a collision is kept and reported,
    and a second run is a no-op. See [debt--entity-model-slimming].
    """
    print("-> Step 16 [v4.6.0]: Converting legacy RISKS/, SPIKES/ and CHECKLISTS/ records...")
    along_dir = os.path.join(repo_root, repo.STATE_DIR)
    dirs = legacy_entity_dirs(repo_root)
    if not dirs:
        print("   [OK] No legacy entity folders.")
        return []
    taken = _existing_issue_keys(along_dir)
    mapping, converted = {}, []
    issue_slugs = {k.split("--", 1)[-1] for k in taken}
    for kind, dirname in (("risk", "RISKS"), ("spike", "SPIKES")):
        d = os.path.join(along_dir, dirname)
        if not os.path.isdir(d):
            continue
        for src in _legacy_records(d):
            result = _convert_legacy_record(mig, src, along_dir, taken, kind=kind)
            if result is None:
                continue
            old_keys, key = result
            converted.append(key)
            for old in old_keys:
                # A bare slug that also names an existing issue stays with that issue.
                if old != key and not (old == key.split("--", 1)[1] and old in issue_slugs):
                    mapping[old] = key
    _rewrite_references(mig, along_dir, mapping)

    checklists = os.path.join(along_dir, "CHECKLISTS")
    if os.path.isdir(checklists):
        for src in _legacy_records(checklists):
            name = os.path.basename(src)
            if name in SCAFFOLD_CHECKLISTS:
                mig.discard(src, "scaffolded checklist; the AGENTS.md completion checklist replaces it")
                continue
            dst = os.path.join(repo_root, "docs", f"topic--{name[:-3]}.md")
            if os.path.exists(dst):
                mig.record("keep", src, f"{mig.rel(dst)} exists; merge by hand")
                print(f"   [AGENT ACTION] Merge checklist {mig.rel(src)} into {mig.rel(dst)} by hand.")
                continue
            mig.write(dst, textio.read_text(src, strict=False), detail=f"checklist moved from {mig.rel(src)}",
                      announce=True)
            mig.discard(src, f"moved to {mig.rel(dst)}")
            print(f"   [AGENT ACTION] Review the front matter of {mig.rel(dst)} as a docs topic (`along kb sync`).")

    for d in dirs:
        gitkeep = os.path.join(d, ".gitkeep")
        if os.path.isfile(gitkeep) and len(os.listdir(d)) == 1:
            mig.discard(gitkeep, "legacy entity folder emptied")
        if mig.dry_run:
            continue
        mig.rmdir_if_empty(d)
    return converted


def legacy_protocol_reference_exists(repo_root: str) -> bool:
    """True when docs/topic--along-protocol.md exists."""
    legacy_path = os.path.join(repo_root, "docs", "topic--along-protocol.md")
    return os.path.isfile(legacy_path)


def step_relocate_protocol_reference(mig, repo_root):
    """Step 17 [v4.6.1]: relocate protocol reference from docs/ to .along/PROTOCOL.md.

    docs/topic--along-protocol.md leaked into public docs/INDEX.md and static site generators.
    If it exists with Along's managed marker, it is removed and regenerated at .along/PROTOCOL.md.
    A hand-edited file without the marker is left alone with a warning.
    See [bug--protocol-leaks-into-docs].
    """
    print("-> Step 17 [v4.6.1]: Relocating protocol reference to .along/PROTOCOL.md...")
    legacy_path = os.path.join(repo_root, "docs", "topic--along-protocol.md")
    target_path = os.path.join(repo_root, *scaffold.REFERENCE_DOC_RELPATH)
    if os.path.isfile(legacy_path):
        try:
            legacy_text = textio.read_text(legacy_path)
            if scaffold.is_managed_reference(legacy_text):
                mig.discard(legacy_path, "relocated to .along/PROTOCOL.md to prevent public docs leak (bug--protocol-leaks-into-docs)")
                print("   [OK] Pruned legacy docs/topic--along-protocol.md.")
            else:
                print("   [WARN] docs/topic--along-protocol.md has no Along managed marker; left untouched.", file=sys.stderr)
        except (OSError, UnicodeDecodeError) as exc:
            print(f"   [WARN] Could not inspect legacy {legacy_path}: {exc}", file=sys.stderr)
    else:
        print("   [OK] No legacy docs/topic--along-protocol.md found.")

    if not os.path.isfile(target_path):
        from alongkit import profiles
        from along_init import load_protocol_reference_text
        ref_text = load_protocol_reference_text(repo_root)
        if ref_text:
            profile = profiles.resolve_active_profile(repo_root)
            rendered = scaffold.render_protocol_reference(ref_text, profile)
            mig.write(target_path, rendered)
            print(f"   [OK] Created {repo.safe_relpath(target_path, repo_root)}.")


def step_migrate_v2_2_5_link_rewriting_and_integrity(mig, repo_root, detected_version="1.0.0"):
    """
    Step 8 [v2.2.x -> v2.2.6]:
    Retroactively repairs broken inbound links in README.md and all project Markdown files
    caused by premature deletion of .along/KB/ without inbound link rewriting in versions 2.1.0 - 2.2.4.
    """
    scripts_dir = os.path.join(repo_root, "scripts")
    exec_dir = os.path.dirname(os.path.abspath(__file__))
    user_home = os.path.expanduser("~")
    for p in [scripts_dir, exec_dir, os.path.join(user_home, ".along", "bin")]:
        if os.path.isdir(p) and p not in sys.path:
            sys.path.insert(0, p)

    try:
        import along_kb_sync
        # Counted on a dry pass first, so a repository with nothing to repair is
        # neither backed up nor rewritten.
        rewritten_files, total_rewrites = along_kb_sync.rewrite_inbound_links(
            repo_root, dry_run=True)
        if total_rewrites > 0 and not mig.dry_run:
            mig.ensure_backup()
            rewritten_files, total_rewrites = along_kb_sync.rewrite_inbound_links(
                repo_root, dry_run=False)
        broken_links, total_checked = along_kb_sync.validate_repo_link_integrity(repo_root)
        if total_rewrites > 0:
            verb = "would repair" if mig.dry_run else "Retroactively repaired"
            print(f"   [OK] {verb} {total_rewrites} broken link(s) across {rewritten_files} file(s).")
            mig.record("rewrite inbound links", repo_root,
                       f"{total_rewrites} link(s) in {rewritten_files} file(s)",
                       announce=False)
        else:
            print("   [OK] Inbound links clean; verified all relative Markdown links on disk.")
    except (ImportError, AttributeError, OSError, ValueError) as e:
        kb_script = repo.resolve_tool_script("along_kb_sync.py", repo_root, skill_folder="along-kb-sync")
        if kb_script:
            res = proc.run_python([kb_script, repo_root, *(["--check"] if mig.dry_run else [])])
            if res.ok:
                print("   [OK] Inbound links repaired via along_kb_sync.py.")
            else:
                err_msg = f"along_kb_sync returned code {res.returncode}: {res.stderr.strip()}"
                print(f"   [WARN] {err_msg}")
                mig.record_error(err_msg)
        else:
            mig.record_error(f"Inbound link repair failed: {e}")

def step_migrate_v3_0_version_ssot_cleanup(mig, repo_root, detected_version="1.0.0"):
    """
    Step 10 [< v3.0.0]:
    Cleans up scattered version metadata across repository files:
    1. Strips legacy `protocol_version` from docs/*.md (topic--*.md and INDEX.md)
       front-matter while preserving mandatory `protocol: along`.
    2. Strips ` [vX.Y.Z]` title suffixes from local skills/*/SKILL.md manifests.
    """
    # 1. Clean up docs/*.md front-matter
    docs_dir = os.path.join(repo_root, "docs")
    if os.path.isdir(docs_dir):
        cleaned_docs = 0
        for root, _, files in os.walk(docs_dir):
            for fname in sorted(files):
                if not fname.endswith(".md"):
                    continue
                fpath = os.path.join(root, fname)
                try:
                    content = textio.read_text(fpath)
                except (OSError, UnicodeDecodeError) as e:
                    mig.note_skipped(fpath, f"unreadable ({e})")
                    continue

                fields, _ = parse_yaml_frontmatter(content, path=fpath)
                if not fields:
                    continue

                if "protocol_version" in fields:
                    try:
                        new_content = frontmatter.update(
                            content, {}, remove=["protocol_version"], path=fpath)
                        if new_content != content:
                            mig.write(fpath, new_content,
                                      detail="removed legacy protocol_version from front-matter")
                            cleaned_docs += 1
                    except frontmatter.FrontmatterError as e:
                        mig.record_error(f"Failed to strip protocol_version from {fpath}: {e}")

        verb = "would strip" if mig.dry_run else "Stripped"
        if cleaned_docs > 0:
            print(f"   [OK] {verb} protocol_version from {cleaned_docs} document(s) in docs/.")
        else:
            print("   [OK] docs/ front-matter is clean; no protocol_version churn detected.")

    # 2. Clean up skills/*/SKILL.md titles
    skills_dirs = [
        os.path.join(repo_root, "skills"),
        os.path.join(repo_root, ".along", "skills"),
    ]
    cleaned_skills = 0
    for s_dir in skills_dirs:
        if not os.path.isdir(s_dir):
            continue
        for skill_file in sorted(glob.glob(os.path.join(s_dir, "*", "SKILL.md"))):
            try:
                content = textio.read_text(skill_file)
            except (OSError, UnicodeDecodeError) as e:
                mig.note_skipped(skill_file, f"unreadable ({e})")
                continue

            new_content = re.sub(
                r"^(#\s+.*?)\s+\[v\d+\.\d+\.\d+\]\s*$",
                r"\1",
                content,
                flags=re.MULTILINE
            )
            if new_content != content:
                mig.write(skill_file, new_content,
                          detail="stripped legacy version suffix from title")
                cleaned_skills += 1

    verb = "would strip" if mig.dry_run else "Stripped"
    if cleaned_skills > 0:
        print(f"   [OK] {verb} version suffixes from {cleaned_skills} skill manifest(s).")
    else:
        print("   [OK] Skill manifests are clean; no legacy version suffixes found.")


def step_migrate_v3_1_modular_decisions(mig, repo_root, detected_version="1.0.0", force=False):
    """
    Step 11 [v3.1.0+]:
    Migrates monolithic .along/DECISIONS.md into individual .along/DECISIONS/ADR-*.md files,
    recompiles .along/DECISIONS.md as a lean projection board, and syncs docs/decisions/.
    """
    along_dir = os.path.join(repo_root, ".along")
    dec_file = os.path.join(along_dir, "DECISIONS.md")
    dec_dir = os.path.join(along_dir, "DECISIONS")

    if not os.path.isfile(dec_file):
        return

    from alongkit import entities, textio

    try:
        raw = textio.read_text(dec_file)
    except OSError as e:
        print(f"   [WARN] Could not read {dec_file}: {e}")
        return

    is_projection = "<!-- Generated projection from .along/DECISIONS" in raw
    existing_adrs = [f for f in os.listdir(dec_dir) if f.endswith(".md")] if os.path.isdir(dec_dir) else []

    if is_projection and len(existing_adrs) > 0 and not force:
        return

    entries = entities.parse_decision_entries(raw)
    if not entries and os.path.isdir(dec_dir):
        return

    if not entries:
        return

    if len(existing_adrs) >= len(entries) and not force:
        return

    print(f"   -> Migrating {len(entries)} ADR(s) to modular files in .along/DECISIONS/...")
    if mig.dry_run:
        print(f"   [DRY-RUN] Would create {len(entries)} ADR files in {dec_dir}")
        print(f"   [DRY-RUN] Would recompile {dec_file} as a projection board (< 6 KB)")
        mig.record("modular decisions", dec_dir, f"would migrate {len(entries)} ADRs")
        return

    mig.ensure_backup()
    os.makedirs(dec_dir, exist_ok=True)

    migrated_count = 0
    for e in entries:
        lines = e["body"].splitlines()
        heading = lines[0].strip()
        m = entities.ADR_HEADER_RE.match(heading)
        key = m.group("key") if m else None
        title = m.group("title").strip() if m and m.group("title") else ""
        date_m = re.search(r"-\s*Date:\s*(\d{4}-\d{2}-\d{2})", e["body"])
        date_str = date_m.group(1) if date_m else "2026-01-01"
        status_m = re.search(r"-\s*Status:\s*([^\n]+)", e["body"])
        status_line = status_m.group(1).strip() if status_m else "accepted"

        is_superseded = "superseded" in status_line.lower()
        status = "superseded" if is_superseded else "accepted"
        sup_target = None
        if is_superseded:
            sup_m = re.search(r"superseded\s+by\s+(?:ADR-\d{4}-\d{2}-\d{2}--)?(?P<target>[A-Za-z0-9._-]+)", status_line, re.IGNORECASE)
            if sup_m:
                sup_target = sup_m.group("target")

        if key and "--" in key:
            slug = key.split("--", 1)[1]
        else:
            slug = e["slug"]

        body_lines = lines[1:]
        while body_lines and not body_lines[0].strip():
            body_lines.pop(0)
        rest_body = "\n".join(body_lines)

        fm_lines = [
            "---",
            "protocol: along",
            f"slug: {slug}",
            f'title: "{title}"',
            f"date: {date_str}",
            f"status: {status}",
        ]
        if sup_target:
            fm_lines.append(f"superseded_by: {sup_target}")
        fm_lines.extend([
            "tags: [adr, architecture, decision]",
            "---",
            "",
            f"# ADR-{date_str}--{slug} - {title}",
            "",
            rest_body,
            "",
        ])
        adr_content = "\n".join(fm_lines)
        adr_file = os.path.join(dec_dir, f"ADR-{date_str}--{slug}.md")
        textio.write_text(adr_file, adr_content)
        migrated_count += 1

    # Recompile projections
    entities.compile_decisions_board(repo_root)
    entities.sync_constraints(repo_root)

    # Export to docs/decisions if docs exists
    try:
        import along_kb_sync
    except ImportError:
        along_kb_sync = None
    if along_kb_sync is not None and hasattr(along_kb_sync, "sync_decisions_to_docs"):
        try:
            along_kb_sync.sync_decisions_to_docs(repo_root)
        except (OSError, ValueError, AttributeError, RuntimeError) as exc:
            mig.record_error(f"Failed to sync decisions to docs: {exc}")

    print(f"   [OK] Successfully migrated {migrated_count} ADR(s) to .along/DECISIONS/.")
    mig.record("modular decisions", dec_dir, f"{migrated_count} ADRs migrated")


def done_archive_needs_partition(repo_root) -> bool:
    """True while flat `ISSUES/done/<key>.md` entries remain: Step 19 then runs as a heal
    pass even on a repository already at the current version."""
    from alongkit.entities import archive
    state_dir = os.path.join(repo_root, ".along")
    return os.path.isdir(state_dir) and bool(archive.legacy_entries(state_dir))


def step_partition_done_archive(mig, repo_root):
    """Closed issues are archived by completion month: every flat `ISSUES/done/<key>.md` (and
    its `<key>/` folder) moves to `ISSUES/done/YYYY/MM/` by `completed` (else last commit date,
    else mtime; reported), with `git mv` for tracked files. Links to the moved files are
    rewritten and the board is recompiled. A second run finds nothing to move.
    [debt--done-archive-month-partition] REQ-3, REQ-4"""
    from alongkit import entities
    from alongkit.entities import archive

    state_dir = os.path.join(repo_root, ".along")
    if os.path.isdir(state_dir) and not mig.dry_run:
        archive.ensure_cache(state_dir)  # turns the issue index cache on (REQ-5)
    if os.path.isdir(state_dir):
        for path in archive.ensure_search_ignores(repo_root, dry_run=mig.dry_run):
            mig.record("update", path, "closed issues out of default search scope", announce=False)
    if not archive.legacy_entries(state_dir):
        return
    print("-> Step 19: Partitioning ISSUES/done/ by completion month (done/YYYY/MM/)...")
    report = archive.partition_legacy(repo_root, state_dir, dry_run=mig.dry_run, before_change=mig.ensure_backup)
    for src, dest, _date, _source in report["moves"]:
        mig.record("move", dest, f"from {mig.rel(src)}", announce=False)
    for path in report["files"]:
        mig.record("update", path, "links to archived issues", announce=False)
    for src, date, source in report["undated"]:
        print(f"   [placed by {source}] {mig.rel(src)} -> {date[:7]} (no parseable 'completed')")
    for dest in report["collisions"]:
        mig.record_error(f"archive collision: {mig.rel(dest)} already exists; merge by hand")
    verb = "would move" if mig.dry_run else "moved"
    print(f"   {verb} {len(report['moves'])} closed issue(s); {report['links']} link(s) rewritten "
          f"in {len(report['files'])} file(s) outside the archive.")
    if not mig.dry_run and report["moves"]:
        try:
            entities.sync_issues_board(repo_root)
        except (OSError, ValueError) as exc:
            print(f"   [WARN] Could not recompile .along/ISSUES.md: {exc}")


def step_migrate_repo_config(mig, repo_root):
    """Migrate legacy repository config files into `.along/config.yaml` via `alongkit.repoconfig`."""
    from alongkit import repoconfig, yamlcfg

    legacy = yamlcfg.find_legacy_repo_files(repo_root)
    if not legacy:
        return
    try:
        res = repoconfig.migrate_repo_config(repo_root, dry_run=mig.dry_run)
    except repoconfig.RepoConfigError as exc:
        mig.record_error(f"Repo config migration failed: {exc}")
        print(f"   [FAIL] Repo config migration failed: {exc}")
        return
    for warn in res.warnings:
        print(f"   [WARN] {warn}")
    if res.status == "migrated":
        verb = "would migrate" if mig.dry_run else "migrated"
        mig.record("repo config", res.yaml_path or repo_root, f"{verb} from {', '.join(legacy)}")
        print(f"   [{'DRY-RUN' if mig.dry_run else 'OK'}] {verb.capitalize()} repo config to {res.yaml_path}")
    elif res.status == "stale-legacy":
        mig.record("repo config", res.yaml_path or repo_root, f"stale legacy present: {', '.join(legacy)}")


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="migrate_protocol.py",
        description="Migrate a repository's Along protocol structure to "
                    f"v{CURRENT_PROTOCOL_VERSION}, without ever deleting content.")
    parser.add_argument("repo_root", nargs="?", default=os.getcwd(),
                        help="repository to migrate (default: current directory)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("-n", "--dry-run", action="store_true",
                      help="print the full planned operation list and write nothing")
    mode.add_argument("-y", "--apply", action="store_true",
                      help="perform the migration (required for a non-interactive caller)")
    parser.add_argument("--force", action="store_true",
                        help="re-run every step even when the recorded state is current")
    parser.add_argument("--no-backup", action="store_true",
                        help="skip the pre-migration copy of the state directory")
    parser.add_argument("--clean-backups", action="store_true",
                        help="prune older migration snapshots from .along/.migration-backup/")
    parser.add_argument("--keep-backups", type=int, default=migration.BACKUP_KEEP,
                        help=f"number of migration snapshots to keep (default: {migration.BACKUP_KEEP})")
    parser.add_argument("-v", "--verbose", "--debug", action="store_true",
                        help="enable verbose output on errors")
    args = parser.parse_args(argv)

    along_dir = os.path.join(os.path.abspath(args.repo_root), ".along")
    if args.clean_backups:
        if os.path.isdir(along_dir):
            removed = migration.prune_backups(along_dir, keep=args.keep_backups)
            print(f"   [backup] Pruned {len(removed)} snapshot(s) from .along/.migration-backup/ (kept {args.keep_backups})")
        else:
            print(f"No .along directory found in {args.repo_root}.")
        if not args.apply and not args.force:
            return 0

    # Dry-run unless a human asked for the mutation, either by passing --apply or by
    # running the engine at a terminal. The installer and the test suite both used to
    # migrate repositories nobody had pointed at this engine.
    interactive = sys.stdin.isatty() and sys.stdout.isatty()
    dry_run = args.dry_run or not (args.apply or interactive)
    if dry_run and not args.dry_run:
        print("-> [Notice] Not attached to a terminal; running as a dry run. "
              "Pass --apply to perform the migration.")

    refused = enginefit.guard_script(os.path.abspath(args.repo_root), "migrate")
    if refused is not None:
        return refused
    return run_migrations(os.path.abspath(args.repo_root), dry_run=dry_run,
                          force=args.force, backup=not args.no_backup,
                          verbose=args.verbose)


if __name__ == "__main__":
    sys.exit(main())

