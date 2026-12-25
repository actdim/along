---
protocol: along
protocol_version: "4.9.1"
slug: readme-branding-and-diagrams
type: docs
status: done
completed: 2026-12-25
priority: medium
created: 2026-12-25
updated: 2026-12-25
agent: claude-code
tags: [branding, readme, docs-site, diagrams]
blocked_by: []
related: []
plan_status: approved
---

# Emblem, banner and how-it-works diagrams for README and the docs site

People decide whether to adopt Along by opening the GitHub page or the docs site, and today
both start with dense agent-oriented text: there is no emblem, no banner and no picture of how
the system works. This issue gives Along a visual identity and three diagrams that show the
strongest points at a glance: one Git repository as the single source of truth (no vector
database, no hidden state), gates that agents cannot bypass, a knowledge base shared by humans
and agents, verification through WebDev and CI, and the autonomous daemon mode with local LLMs.

Direction agreed with the user (2026-12-25, drafts in `drafts/` next to this file):
- Emblem D1: a letter A whose left leg is a dotted path of gold milestones and whose right leg
  is a solid teal line, no crossbar; wordmark `along` in a bold rounded sans.
- Palette: teal `#1FB7A6`, cyan `#2EC5E8`, gold `#F2B33D`, violet `#8B7CF6`, navy `#0E1621`.
  Gold = human decision, teal = agent and gates, violet = repository state and docs.
- Block names used in all diagrams: Agent runtime, Daemon, Gates, Knowledge base (`docs/`),
  Project state (`.along/`, not "memory": that word suggests a vector store), Code graph,
  Git history, KB search, Verification, WebDev, Agent team, Human, Dashboard.
- Three diagrams, English: structure (named blocks with their benefits), process with a human,
  process through the daemon (marked preview).

## Requirements
- REQ-1: The repository MUST contain the D1 emblem as SVG files (full mark, favicon-size mark, mark with wordmark) under `docs/assets/brand/`.
- REQ-2: `README.md` MUST open with a banner that shows the emblem, the wordmark and a one-line tagline, in dark and light variants selected by `prefers-color-scheme`.
- REQ-3: The docs site MUST show the emblem as the header logo and as the browser favicon through `theme.logo` and `theme.favicon` in `mkdocs.yml`.
- REQ-4: The repository MUST contain the structure diagram, the human process diagram and the daemon process diagram as static SVG files in dark and light variants under `docs/assets/diagrams/`.
- REQ-5: `README.md` and `docs/index.md` MUST embed the three diagrams with the block names listed above and a short caption each.
- REQ-6: Every diagram claim MUST trace to an existing topic in `docs/` (no feature shown that the code does not have; the daemon diagram MUST be labeled preview).
- REQ-7: The dashboard UI MUST use the emblem as its favicon.
- REQ-8: The 1280x640 social preview image MUST exist under `docs/assets/brand/` so the maintainer can upload it in the GitHub repository settings.

## Acceptance Criteria
- [x] `docs/assets/brand/` holds the emblem SVGs, the banner (dark and light) and the social preview; the 16 px favicon stays legible.
- [x] `docs/assets/diagrams/` holds structure, process-human and process-daemon diagrams in dark and light variants, rendering without external fonts or icon CDNs.
- [x] `README.md` shows the banner first, then the tagline, the three diagrams and the existing install section; links stay relative and resolve on GitHub.
- [x] `mkdocs build` succeeds and the built site shows the logo, favicon and diagrams on the home page.
- [x] `along lint` and the commit-time gates pass (ASCII typography, relative links, Windows-safe names).
- [x] The full test suite passes after the last edit.
