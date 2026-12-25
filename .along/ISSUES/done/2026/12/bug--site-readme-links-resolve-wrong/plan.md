# Plan: README links resolve against the repository root on the docs site

Issue: `bug--site-readme-links-resolve-wrong`

Execution Mode: Direct

Why Direct: one function in `hooks/rewrite_links.py` plus its test file; no engine, gate or skill code.

## Cause (checked 2026-12-25)
- `on_files` injects `README.md` as the virtual page `index.md`; `on_page_markdown` passes `src_path` `index.md` to `resolve_link`, which normalizes every relative target against `docs/`.
- `scripts/bench_kb_search.py` (README lines 116 and 175) becomes `docs/scripts/bench_kb_search.py`, lands in the "inside docs/" zone and is emitted as a missing page: two warnings, `mkdocs build --strict` aborts.
- `docs/...` links work only because `resolve_link` strips the `docs/` prefix; `./LICENSE` works only because the docs-zone alias catches it.

## Change
1. `resolve_link(target, src_path, base_dir=None)`: normalize the target against `base_dir` when given (the directory the source file really lives in), still compute the site-relative path from the page's location under `docs/`. Default stays the page's own directory, so every other page is unchanged.
2. `on_page_markdown`: when the page is the injected README (`page.file.abs_src_path` is `README.md` at the repo root), pass `base_dir=REPO_ROOT` for Markdown links and for the `src`/`srcset` rewrite.

Result for README on the site: `scripts/bench_kb_search.py` -> `https://github.com/actdim/along/blob/main/scripts/bench_kb_search.py`; `./docs/topic--x.md` -> `./topic--x.md` (unchanged); `./LICENSE` -> `./topic--license.md` (unchanged); `docs/assets/...` images unchanged.

## Verification
- `tests/test_mkdocs_link_hook.py`: README repo-file link becomes the GitHub blob URL; `docs/` links, `LICENSE` and images keep their site paths; a link on a normal docs page resolves as before (REQ-1).
- `uv run --group docs mkdocs build --strict` succeeds (REQ-2).
- Full suite `python .along/scripts/test.py -q`.

## Close
- `along commit` on `main`, `along wrap site-readme-links-resolve-wrong --no-decisions`, push.
