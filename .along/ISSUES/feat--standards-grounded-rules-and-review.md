---
protocol: along
protocol_version: "4.9.1"
slug: standards-grounded-rules-and-review
type: feat
status: open
priority: medium
created: 2026-12-24
updated: 2026-12-24
agent: claude-code
tags: [rules, code-review, standards, linters, quality]
blocked_by: []
related: [feat--golang-ecosystem-support, feat--jvm-ecosystem-support, feat--cpp-ecosystem-support, feat--dart-flutter-ecosystem-support]
---

# Ground rule packs and code review in published standards

## Problem
The language and platform rule packs (`rules/languages/*.md`, `rules/platforms/*.md`) are prose written from model knowledge. They cite no source, carry no rule identifiers and no version, and say nothing about how code is reviewed. Code review itself is generic: the completion checklist item "Code Review" in `.along/PROTOCOL.md` and the `along-team` Reviewer rubric check diff, REQ coverage and blast radius, but never a language-specific checklist. In practice every reviewer verdict rests on whatever style priors the current model happens to have, so:
- findings are not traceable ("why is this wrong?" has no answer beyond "the model said so");
- verdicts drift between models and runtimes (the multi-runtime goal makes this worse);
- packs can contradict the project's own linter config (`pyproject.toml [tool.ruff]`, `.editorconfig`, `eslint.config.*`, `clippy.toml`) and nothing notices;
- packs mix deterministic rules a linter already enforces with judgment calls only a reviewer can make, so the LLM spends tokens re-checking what a tool would catch for free.

## Goal
Every rule a pack states and every finding a reviewer reports is anchored to a published standard or a concrete linter rule, the deterministic part is delegated to the ecosystem's linters, and the LLM review covers only what tools cannot check.

## Approach
1. **Source registry per pack**: each pack declares in front matter the standards it follows, with URL and version/edition, e.g.
   - Python: PEP 8, PEP 257, PEP 484/604, PEP 621; Ruff rule set (`E`, `F`, `B`, `UP`, `SIM`, ...); mypy/pyright strict.
   - TypeScript/JavaScript: TypeScript `strict` compiler options, `typescript-eslint` `strict-type-checked`, Google TypeScript Style Guide.
   - C#: .NET Framework Design Guidelines, .NET code-style (`IDE*`) and quality (`CA*`) analyzer rules, `AnalysisLevel`.
   - Rust: Rust API Guidelines (`C-*` ids), rustfmt, Clippy lint groups (`clippy::pedantic`, `clippy::unwrap_used`).
   - Cross-cutting: Google Engineering Practices (code review guide), OWASP ASVS / CWE for security findings.
2. **Rule ids instead of prose**: each pack bullet carries the id of the source rule it summarizes (`PEP8:E501`, `ruff:B006`, `CA2007`, `clippy::unwrap_used`, `C-CONV`). Bullets that encode an Along house choice (not a published rule) are tagged `along:<id>` so the opinion is explicit. Short paraphrase + link only; no copied text.
3. **Linter-first split**: each pack names the linter config that enforces its deterministic rules and a reference config snippet (`ruff`, `eslint`, `.editorconfig` + analyzers, `clippy`). `/along-init` / `along rules attach` reports which of those tools the project already configures.
4. **Precedence**: project config > rule pack > model priors. The reviewer reads the project's linter config first and never flags code the project's config explicitly allows.
5. **Review checklist per language**: each pack gets a `## Review checklist` section limited to judgment items linters cannot catch (API design, error-handling strategy, concurrency/cancellation, resource lifetime, test quality, security per ASVS/CWE). The PROTOCOL "Code Review" item and the `along-team` Reviewer rubric load the checklists of the attached packs.
6. **Finding format**: reviewer findings cite `<rule-id>` + file:line + severity, so verdicts are comparable across models and can be counted in metrics.

## Open questions
- Is this worth the cost? Expected value: reproducible verdicts across runtimes, fewer false positives on project-approved style, fewer review tokens. Cost: packs must be maintained against source versions; keep packs short and link out instead of growing them.
- Whether `along lint` should validate pack front matter (sources present, every bullet has a rule id).
- Whether to ship reference linter configs as files under `rules/` or only as snippets inside the packs.

## Requirements
- REQ-1: Every rule pack under `rules/languages/` and `rules/platforms/` MUST declare its source standards (name, URL, version) in front matter.
- REQ-2: Every normative bullet in a pack MUST carry a source rule id or an explicit `along:<id>` house-rule tag.
- REQ-3: Every language pack MUST name the linter(s) and config that enforce its deterministic rules.
- REQ-4: Every language pack MUST contain a `## Review checklist` section with judgment-only items.
- REQ-5: The PROTOCOL completion checklist and the `along-team` Reviewer rubric MUST load the review checklists of the attached packs and MUST defer to the project's own linter config on conflict.
- REQ-6: Reviewer findings MUST cite a rule id, location and severity.

## Acceptance Criteria
- [ ] All existing packs (csharp, javascript, python, rust, typescript; backend, cli, desktop, mobile, monorepo, web) carry source front matter and rule ids.
- [ ] Language packs name their linters and include a review checklist.
- [ ] Reviewer rubric and PROTOCOL Code Review item reference attached-pack checklists and project-config precedence.
- [ ] A check (lint or test) fails on a pack bullet without a rule id.
- [ ] Automated tests passing
