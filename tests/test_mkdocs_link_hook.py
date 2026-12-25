#!/usr/bin/env python3
"""
tests/test_mkdocs_link_hook.py - the docs-site link hook resolves inline HTML images.

Covers [docs--readme-branding-and-diagrams]: README.md is served as the site's
`index.md`, and its `<picture>` banner and diagrams use `docs/assets/...` paths that are
right on GitHub. `hooks/rewrite_links.py` must rewrite `src` and `srcset` of `<img>` and
`<source>` tags to site paths, leave web URLs alone and keep Markdown links working.
MkDocs is not a test dependency: a stub stands in for `mkdocs.structure.files`.
"""

from __future__ import annotations

import importlib.util
import os
import sys
import types
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

import hermetic  # noqa: E402,F401  (enforces the official test runner)


def _load_hook() -> types.ModuleType:
    """Import hooks/rewrite_links.py with a stub for the one MkDocs name it needs."""
    stubs = {}
    if "mkdocs" not in sys.modules:
        for name in ("mkdocs", "mkdocs.structure", "mkdocs.structure.files"):
            stubs[name] = types.ModuleType(name)
        stubs["mkdocs.structure.files"].File = object  # type: ignore[attr-defined]
    saved = {name: sys.modules.get(name) for name in stubs}
    sys.modules.update(stubs)
    try:
        spec = importlib.util.spec_from_file_location(
            "rewrite_links_under_test", os.path.join(REPO_ROOT, "hooks", "rewrite_links.py"))
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        for name, previous in saved.items():
            if previous is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = previous


HOOK = _load_hook()


class TestHtmlImageRewrite(unittest.TestCase):

    def test_picture_block_in_readme_gets_site_paths(self):
        html = ('<picture>\n'
                '  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/brand/banner-dark.svg">\n'
                '  <img src="docs/assets/brand/banner-light.svg" alt="Along" width="100%">\n'
                '</picture>')
        out = HOOK.rewrite_html_images(html, "index.md")
        self.assertIn('srcset="./assets/brand/banner-dark.svg"', out)
        self.assertIn('src="./assets/brand/banner-light.svg"', out)
        self.assertIn('media="(prefers-color-scheme: dark)"', out)
        self.assertIn('alt="Along" width="100%"', out)

    def test_srcset_candidates_keep_their_descriptors(self):
        out = HOOK.rewrite_html_images(
            "<img srcset='docs/assets/a.svg 1x, docs/assets/b.svg 2x' src='docs/assets/a.svg'>", "index.md")
        self.assertIn("srcset='./assets/a.svg 1x, ./assets/b.svg 2x'", out)
        self.assertIn("src='./assets/a.svg'", out)

    def test_web_urls_and_other_tags_are_left_alone(self):
        html = ('<img src="https://github.com/actdim/along/actions/workflows/tests.yml/badge.svg">'
                '<script src="docs/assets/x.js"></script>')
        self.assertEqual(HOOK.rewrite_html_images(html, "index.md"), html)

    def test_page_markdown_rewrites_images_and_links_together(self):
        page = types.SimpleNamespace(file=types.SimpleNamespace(src_path="index.md"))
        md = ('<img src="docs/assets/diagrams/structure-light.svg" alt="Structure">\n\n'
              'See [setup](./docs/topic--setup-and-workflow.md).')
        out = HOOK.on_page_markdown(md, page, None, None)
        self.assertIn('src="./assets/diagrams/structure-light.svg"', out)
        self.assertIn("[setup](./topic--setup-and-workflow.md)", out)


if __name__ == "__main__":
    unittest.main()
