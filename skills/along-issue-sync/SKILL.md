---
name: along-issue-sync
description: "Reconcile the nearest .along/ issue board (ISSUES.md) and per-issue files (ISSUES/<type>--<slug>.md) for the target subproject/area - create/update issue files with status/priority and protocol: along in the nearest .along/, keep the board accurate, and move completed issues to ISSUES/done/. Use when invoking /along-issue-sync."
---

# Along Issue Sync
Maintains `.along/ISSUES.md` and `.along/ISSUES/<type>--<slug>.md` files with strict YAML front-matter (`protocol: along`).

## Scope & Placement
- Always create and update issues in the **NEAREST** `.along/ISSUES/` folder corresponding to the subproject, module, or submodule being modified.
- Never dump subproject-specific issues into the root workspace board if that subproject has or should have its own `.along/` context.
- Closed issues live in `.along/ISSUES/done/YYYY/MM/` (month of `completed`); the closing commands (`along wrap <slug>`, `along issue done <slug> --status cancelled`, `along issue supersede <old-key> --by <new-key>`) move them there and `along issue reopen <slug>` moves them back. Never move a ticket by hand. Legacy flat `ISSUES/done/<key>.md` entries are read as well until `along update` partitions them.

## Usage
- Command: `/along-issue-sync`
```bash
along issue sync
```
- Run each state-changing `along` command in its own shell call (no `&&`, `;` or `||` chaining); see Auto Mode in `.along/PROTOCOL.md`.
*(Or fallback: `python ~/.along/bin/along_exec.py issue sync` or `/along-issue-sync`)*
