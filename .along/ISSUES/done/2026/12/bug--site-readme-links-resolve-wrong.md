---
protocol: along
protocol_version: "4.9.1"
slug: site-readme-links-resolve-wrong
type: bug
status: done
completed: 2026-12-25
priority: low
created: 2026-12-25
updated: 2026-12-25
agent: claude-code
tags: [docs-site, mkdocs, links]
blocked_by: []
related: [readme-branding-and-diagrams]
plan_status: approved
---

# Docs site resolves README links to repository files into docs/

The docs site serves `README.md` as `index.md` with `src_path` `index.md`, so
`hooks/rewrite_links.py::resolve_link` takes `docs/` as the current directory. A README link
to a repository file such as `[benchmarks](../../../scripts/bench_kb_search.py)` is right on GitHub but
resolves to `docs/scripts/bench_kb_search.py`, falls into the "inside docs/" zone and comes out
as `./scripts/bench_kb_search.py`, a page that does not exist. `mkdocs build` warns twice and
`mkdocs build --strict` aborts. Found while verifying `docs--readme-branding-and-diagrams`;
the link predates that issue (present at HEAD 6527495b).

## Requirements
- REQ-1: For the virtual `index.md` built from `README.md`, `resolve_link` MUST resolve relative targets against the repository root, so a link to a repository file becomes its GitHub blob URL and a `docs/...` link stays a site page.
- REQ-2: `mkdocs build --strict` MUST succeed on the current README.

## Acceptance Criteria
- [x] `[benchmarks](../../../scripts/bench_kb_search.py)` in README builds to `https://github.com/actdim/along/blob/main/scripts/bench_kb_search.py` on the site (REQ-1)
- [x] `mkdocs build --strict` passes (REQ-2)
- [x] Automated tests passing
