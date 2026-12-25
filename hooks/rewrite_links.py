"""MkDocs hook: universal link resolver for Along documentation.

Classifies every relative Markdown link into one of three spatial zones:
1. Inside `docs/`: internal site page (preserves relative doc link; applies PAGE_ALIASES).
2. Inside repo root: repository file (maps to GitHub blob URL for this repo).
   - If inside `node_modules/@<org>/<pkg>`, maps to that package's GitHub repo.
3. Sibling directory in workspace: maps to `https://github.com/<org>/<sibling>/blob/main/...`.
"""

import os
from pathlib import Path
import re

from mkdocs.structure.files import File

REPO_ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = REPO_ROOT / "docs"

GITHUB_ORG = "actdim"
DEFAULT_BRANCH = "main"

# Explicit alias map for file names that differ between repo and docs site
PAGE_ALIASES = {
    "LICENSE": "topic--license.md",
    "license.md": "topic--license.md",
}


def on_files(files, config):
    """Inject repo root README.md as virtual root index.md and site-extra assets."""
    readme_path = REPO_ROOT / "README.md"
    if readme_path.is_file():
        readme_file = File(
            path="index.md",
            src_dir=str(REPO_ROOT),
            dest_dir=config.site_dir,
            use_directory_urls=config.use_directory_urls,
        )
        readme_file.abs_src_path = str(readme_path)
        files.append(readme_file)

    site_extra_dir = REPO_ROOT / "site-extra"
    if site_extra_dir.is_dir():
        for root, _, filenames in os.walk(site_extra_dir):
            for filename in filenames:
                full_path = Path(root) / filename
                rel_path = full_path.relative_to(site_extra_dir)
                extra_file = File(
                    path=str(rel_path).replace("\\", "/"),
                    src_dir=str(site_extra_dir),
                    dest_dir=config.site_dir,
                    use_directory_urls=False,
                )
                extra_file.abs_src_path = str(full_path)
                files.append(extra_file)

    return files


def resolve_link(target: str, src_path: str, base_dir=None) -> str:
    """Universally resolve any markdown link target given the source file path.

    `base_dir` is the directory the source file really lives in, when that is not its
    place under `docs/` (README.md, served as `index.md`, lives at the repository root).
    Targets are normalized against it; site-relative paths are still computed from the
    page's location under `docs/`. [bug--site-readme-links-resolve-wrong]
    """
    clean_target = target.strip()

    # 1. Ignore web URLs, anchors, mailto, etc.
    if clean_target.startswith(("#", "http://", "https://", "mailto:", "javascript:")):
        return target

    # Separate target file and anchor (#section)
    path_part, hash_char, anchor = clean_target.partition("#")
    if not path_part:
        return target

    current_dir = os.path.dirname(os.path.join(str(DOCS_DIR), src_path))

    # Normalize path syntactically without resolving symlinks
    if path_part.startswith(("./docs/", "docs/")):
        rel_from_root = path_part[7:] if path_part.startswith("./docs/") else path_part[5:]
        norm_full = os.path.normpath(os.path.join(str(DOCS_DIR), rel_from_root))
    else:
        norm_full = os.path.normpath(os.path.join(str(base_dir) if base_dir else current_dir, path_part))

    norm_path = Path(norm_full)

    # Zone 1: Inside docs/ directory (internal documentation site)
    try:
        rel_to_docs = norm_path.relative_to(DOCS_DIR)

        # Check explicit filename alias (e.g. LICENSE -> topic--license.md)
        filename = norm_path.name
        if filename in PAGE_ALIASES:
            aliased = PAGE_ALIASES[filename]
            target_path = norm_path.parent / aliased
        else:
            target_path = norm_path

        # Relative link from current document to target document
        rel_to_current = os.path.relpath(str(target_path), current_dir)
        rel_str = rel_to_current.replace("\\", "/")
        if not rel_str.startswith((".", "/")):
            rel_str = f"./{rel_str}"

        res = rel_str
        if hash_char:
            res += f"#{anchor}"
        return res
    except ValueError:
        pass

    # Zone 2: Inside this repository (non-doc files: scripts, tests, config, .along)
    try:
        rel_to_repo = norm_path.relative_to(REPO_ROOT)
        parts = rel_to_repo.parts

        # Check if target is a file in node_modules/@org/package/...
        if "node_modules" in parts:
            nm_idx = parts.index("node_modules")
            rest = parts[nm_idx + 1:]
            if rest and rest[0].startswith("@"):
                org_name = rest[0][1:]
                pkg_name = rest[1]
                subpath = "/".join(rest[2:])
                res = f"https://github.com/{org_name}/{pkg_name}/blob/{DEFAULT_BRANCH}/{subpath}"
                if hash_char:
                    res += f"#{anchor}"
                return res

        # Check if target is LICENSE at repo root
        if rel_to_repo.name in PAGE_ALIASES:
            target_page = DOCS_DIR / PAGE_ALIASES[rel_to_repo.name]
            rel_to_current = os.path.relpath(str(target_page), current_dir).replace("\\", "/")
            if not rel_to_current.startswith((".", "/")):
                rel_to_current = f"./{rel_to_current}"
            if hash_char:
                rel_to_current += f"#{anchor}"
            return rel_to_current

        # Standard file inside this repository
        repo_rel_str = "/".join(parts)
        res = f"https://github.com/{GITHUB_ORG}/along/blob/{DEFAULT_BRANCH}/{repo_rel_str}"
        if hash_char:
            res += f"#{anchor}"
        return res
    except ValueError:
        pass

    # Zone 3: Sibling repository in workspace (e.g. ../../dynstruct/...)
    try:
        rel_to_workspace = norm_path.relative_to(REPO_ROOT.parent)
        parts = rel_to_workspace.parts
        sibling_repo = parts[0]
        sibling_subpath = "/".join(parts[1:])
        res = f"https://github.com/{GITHUB_ORG}/{sibling_repo}/blob/{DEFAULT_BRANCH}/{sibling_subpath}"
        if hash_char:
            res += f"#{anchor}"
        return res
    except ValueError:
        pass

    # Fallback: leave as-is
    return target


_HTML_IMAGE_TAG = re.compile(r"<(?:img|source)\b[^>]*>", re.IGNORECASE)
_SRC_ATTR = re.compile(r"""\b(src|srcset)=(["'])(.*?)\2""", re.IGNORECASE)


def _resolve_srcset(value: str, src_path: str, base_dir=None) -> str:
    """Resolve every candidate URL of a `srcset` (`a.svg 1x, b.svg 2x`), keeping descriptors."""
    candidates = []
    for candidate in value.split(","):
        parts = candidate.strip().split(None, 1)
        if not parts:
            continue
        parts[0] = resolve_link(parts[0], src_path, base_dir)
        candidates.append(" ".join(parts))
    return ", ".join(candidates)


def rewrite_html_images(markdown: str, src_path: str, base_dir=None) -> str:
    """Resolve `src`/`srcset` of inline `<img>` and `<source>` tags like Markdown links.

    README.md opens with `<picture>` blocks whose paths (`docs/assets/...`) are right on
    GitHub; on the site the same file is `index.md`, so they need the site path.
    [docs--readme-branding-and-diagrams]
    """
    def _tag(match: re.Match) -> str:
        def _attr(attr: re.Match) -> str:
            name, quote, value = attr.group(1), attr.group(2), attr.group(3)
            if name.lower() == "srcset":
                resolved = _resolve_srcset(value, src_path, base_dir)
            else:
                resolved = resolve_link(value, src_path, base_dir)
            return f"{name}={quote}{resolved}{quote}"
        return _SRC_ATTR.sub(_attr, match.group(0))

    return _HTML_IMAGE_TAG.sub(_tag, markdown)


def on_page_markdown(markdown: str, page, config, files) -> str:
    """Pre-process markdown before MkDocs builds HTML and navigation."""
    src_path = page.file.src_path
    # README.md is served as index.md but its links are written from the repository root.
    abs_src = getattr(page.file, "abs_src_path", None)
    is_readme = bool(abs_src) and os.path.normcase(os.path.abspath(str(abs_src))) == \
        os.path.normcase(str(REPO_ROOT / "README.md"))
    base_dir = REPO_ROOT if is_readme else None

    def _replace_link(match: re.Match) -> str:
        text = match.group(1)
        target = match.group(2)
        resolved = resolve_link(target, src_path, base_dir)
        return f"[{text}]({resolved})"

    markdown = rewrite_html_images(markdown, src_path, base_dir)
    return re.sub(r'\[([^\]]+)\]\(([^)]+)\)', _replace_link, markdown)
