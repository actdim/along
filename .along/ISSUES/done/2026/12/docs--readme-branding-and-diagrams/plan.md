# Plan: emblem, banner and diagrams for README and the docs site

Issue: `docs--readme-branding-and-diagrams`

Execution Mode: Direct

Why Direct: the change is static assets plus three text files (README, mkdocs config, the site
link hook) and one line in the dashboard. No engine, gate or skill code changes; one author keeps
the visual language consistent.

## Context found in the code

- The docs site home page is `README.md` itself: `hooks/rewrite_links.py` (`on_files`) injects it
  as the virtual `index.md`. One edit to README updates both GitHub and the site.
- The same hook rewrites Markdown links `[..](docs)` to site paths, but not HTML attributes.
  A `<picture>` / `<img src="docs/assets/...">` block in README would break on the site, so the
  hook needs to rewrite `src`/`srcset` too.
- `mkdocs.yml` uses Material with `custom_dir: overrides`, palette deep purple / amber, no
  `logo`, no `favicon`. `docs/assets/` does not exist yet.
- `docs/INDEX.md` is a compiled projection: it is not edited by hand.
- Dashboard favicon: an inline data-URI stack icon in `packages/dashboard-ui/index.html` line 6.
- Drafts approved by the user: `drafts/emblem-d1.svg` and `drafts/preview.html` in this folder.

## Steps

1. Brand assets in `docs/assets/brand/`:
   - `along-mark.svg` (D1 mark, transparent), `along-mark-mono.svg` (single color,
     `currentColor`), `favicon.svg` (D1 tuned for 16-32 px: thicker dots, fewer dashes),
     `along-lockup-dark.svg` and `along-lockup-light.svg` (mark plus wordmark as outlined paths,
     no web font dependency).
   - `banner-dark.svg` and `banner-light.svg` (about 1200x360): mark, wordmark, tagline
     "Shared state and guardrails for every coding agent, in your Git repository", subtle grid.
   - `social-preview.png` 1280x640 rendered from the dark banner (plus its SVG source).
2. Diagrams in `docs/assets/diagrams/`, dark and light variant each, plain SVG with icons
   inlined as paths (Tabler Icons, MIT, attribution in `docs/assets/README.md`), no CDN:
   - `structure-*.svg`: named blocks and their benefits (from the approved draft).
   - `process-human-*.svg`: human flow with WebDev and CI loops.
   - `process-daemon-*.svg`: daemon flow, titled "Autonomous mode (preview)".
   Block names: Agent runtime, Daemon, Gates, Knowledge base, Project state, Code graph,
   Git history, KB search, Verification, WebDev, Agent team, Human, Dashboard.
3. `hooks/rewrite_links.py`: also rewrite `src="..."` and `srcset="..."` in inline HTML through
   the existing `resolve_link`, so `<picture>` blocks work on GitHub and on the site. Add a test
   for the new rewrite next to the existing hook tests (or create one in `tests/` if none).
4. `README.md` top section rewritten:
   banner (`<picture>` dark/light) -> badges -> one-paragraph pitch -> three value points
   (state lives in Git, gates agents cannot bypass, one protocol for every runtime) ->
   structure diagram -> process diagram -> install commands (kept as they are) -> daemon diagram
   inside the existing orchestration part -> rest of README unchanged. Every claim keeps a link
   to its `docs/topic--*.md`. ASCII typography only.
5. `mkdocs.yml`: `theme.logo: assets/brand/along-mark.svg`, `theme.favicon:
   assets/brand/favicon.svg`; palette changed to the brand colors through a small
   `docs/assets/brand/extra.css` (`extra_css`) so the site matches the emblem.
6. `packages/dashboard-ui/index.html`: favicon switched to the D1 mark (inline data URI, so the
   build needs no new asset handling).
7. Docs: add a "Brand assets" paragraph to `docs/topic--setup-and-workflow.md` (where files live,
   how to regenerate the social preview, where the maintainer uploads it in GitHub settings).
   Run `along kb-sync` so `docs/INDEX.md` picks up changes.

## Verification

- `python .along/scripts/test.py` (full suite) after the last edit.
- `mkdocs build --strict` locally; open the built home page and check logo, favicon, banner,
  three diagrams in dark and light scheme.
- README on GitHub renders the right banner per theme (checked on the pushed branch view).
- `along lint` and `along gates check --worktree` clean.
- Favicon checked at 16 px and 32 px in a browser tab.

## Out of scope

- Uploading the social preview in GitHub settings (maintainer action; the file and instructions
  are delivered).
- Rewriting the rest of README below the new top section, and `docs/topic--system-comparisons.md`
  (`write_policy: manual`).
- Use-case card diagrams (possible follow-up issue).

## Revision 2 (2026-12-25T16:31:57Z, along plan revise)

Reason: own icons, generator with the ticket, softened claims, strict-build warning predates the issue

Deviations found while doing the work:
- Icons: no Tabler Icons copy is available offline (no CDN allowed in the assets), so the diagrams use a small set of stroke icons drawn for this project; no third-party attribution file (`docs/assets/README.md`) is needed.
- The SVGs come from one generator kept with the ticket (`drafts/generate_assets.py`), so the dark and light variants share geometry and text; the committed SVGs are the deliverable.
- Claims softened to what the docs support: the CI node is labeled "tests and gates" (not a replayed WebDev scenario); the daemon edge from the operator is "run, answers" and the whole diagram is labeled preview.
- `mkdocs build --strict` stops on a warning that predates this issue (README link `scripts/bench_kb_search.py` resolved into `docs/`); verification uses the plain build CI runs, and that link bug is filed as its own issue.
