---
protocol: along
slug: closed-issues-archived-by-completion-month
type: decision
title: "Closed issues are archived by completion month; no numeric ids"
date: 2026-12-24
status: accepted
tags: [adr, architecture, decision]
---

# ADR-2026-12-24--closed-issues-archived-by-completion-month - Closed issues are archived by completion month; no numeric ids

- Date: 2026-12-24
- Status: accepted
- Context: ISSUES/done/ held 477 flat tickets and kept growing: directory listings, full scans and agent search (rg, code-review-graph, kb-search) all paid for every closed issue, and a closed-key lookup parsed the whole archive. Numeric ids were proposed as a fix for lookup and ordering.
- Decision: A closed issue and its folder live in .along/ISSUES/done/YYYY/MM/ by its completed date; active issues stay flat in .along/ISSUES/. The folder keeps the name done/. Keys stay <type>--<slug> with no number or date: the key is the identity and the folder is placement only, so references never change on close or reopen. One module (alongkit.entities.archive) owns every archive path; moves rebase relative links; key lookup goes through archive.locate (one parse); full scans use an untracked front-matter index cache .along/.cache/issues-index.json keyed by mtime and size; legacy flat done/ stays readable and migration Step 19 partitions it (git mv, link rewrite, undated entries placed by last commit). Archived issues are out of default search scope (.rgignore, .code-review-graph-ignore, kb-search without --archive). Rejected: a quarter level (YYYY/Qn: coarser for no gain, months are what completed already records); renaming done/ to archive/ (breaks every tool, doc and link for a cosmetic name); a numeric counter in keys (merge races between branches, renumbering on rename, and keys stop being readable on their own).
- Consequences: Tools must not join done paths by hand (a test pins it). Closing or reopening rewrites links inside the moved files; the migration rewrites links elsewhere once. The index cache is a per-machine read optimisation: without .along/.cache/ every scan parses as before. Old protocol tools that only know flat done/ do not see newly closed issues until updated.
