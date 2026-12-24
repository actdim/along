"""
alongkit/decisions.py - The lifecycle decisions, one function each.

Every entry point that asks one of these questions calls the function here instead of
answering it on its own: `along wrap`, `along issue done`, `along commit`, `along start`,
`along session list` / `close`, the Stop hook, the PreToolUse gates and doctor.
[debt--unify-lifecycle-decisions]

- `close_route(status)`: which command may close an issue with `status`. `done` is a
  delivery and closes only through `along wrap`; `superseded`, `duplicate` and `cancelled`
  close without delivery (`along issue done|cancel`, or wrap when a session ran).
- `issue_stub(content)` / `issue_completion(content, status)`: is the ticket filled in, and
  is it complete enough to close as `status`. A wrap forced past unchecked criteria leaves
  `forced_close` on the ticket; every later check reads that one record.
- `plan_approval(repo_root, slug, purpose, key)`: `edit` (may this session change the
  repository now), `session` (does this session hold an approval for the slug), `close` (was
  a recorded plan approved, by any session: what closing as `done` needs).
- `uncommitted_leftovers(repo_root, target)`: which changed paths are a closed issue's
  unfinished work, which belong to other live issues, which to nobody.
- `BypassGrant`: one operation authorises and records `--force-reason` once; every check
  it forces in that operation reads the same grant.

The rules themselves stay in the modules that own the data (`entities.stubs`, `session`,
`closeout`, `bypass`); this module is the only API the entry points use for them.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

if __name__ == "__main__":
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: python .along/scripts/test.py"
    )

from . import entities, session

#: Close routes.
ROUTE_WRAP = "wrap"
ROUTE_ANY = "any"

#: Plan approval purposes.
PURPOSE_EDIT = "edit"
PURPOSE_SESSION = "session"
PURPOSE_CLOSE = "close"
PURPOSES = (PURPOSE_EDIT, PURPOSE_SESSION, PURPOSE_CLOSE)


@dataclass(frozen=True)
class Decision:
    """One answer: `ok`, why not (`reasons`), whether `--force-reason` may pass it
    (`waivable`), and the recorded reason that already waived it (`waived_by`)."""

    ok: bool
    reasons: Tuple[str, ...] = ()
    waivable: bool = False
    waived_by: str = ""


# ---------------------------------------------------------------------------
# Close route
# ---------------------------------------------------------------------------

def close_route(status: str) -> str:
    """`ROUTE_WRAP` for a delivery (`done`), `ROUTE_ANY` for the other closing statuses."""
    return ROUTE_WRAP if status in entities.DELIVERED_ISSUE_STATUSES else ROUTE_ANY


def wrap_command(slug: str) -> str:
    """The command that closes `slug` as done."""
    return f'along wrap {slug} --summary "..." (--decisions <ADR...> | --no-decisions)'


# ---------------------------------------------------------------------------
# Issue completion
# ---------------------------------------------------------------------------

def issue_stub(content: str) -> Decision:
    """The ticket still holds scaffold placeholders (refused by start, plan and commit)."""
    is_stub, reasons = entities.is_issue_stub(content)
    return Decision(ok=not is_stub, reasons=tuple(reasons))


def issue_completion(content: str, status: str = "done") -> Decision:
    """Complete enough to close as `status`. Only unchecked criteria are waivable, and a
    ticket carrying `forced_close` has them waived already."""
    from .entities import stubs
    ok, reasons = entities.validate_issue_completion(content, status)
    waived_by = ""
    if status in entities.DELIVERED_ISSUE_STATUSES:
        recorded = stubs.forced_close_reason(content)
        if recorded and _has_unchecked(content):
            waived_by = recorded
    return Decision(ok=ok, reasons=tuple(reasons),
                    waivable=(not ok) and stubs.completion_waivable(reasons), waived_by=waived_by)


def _has_unchecked(content: str) -> bool:
    from . import markdown
    return bool(markdown.extract_unchecked_checklist_items(content))


# ---------------------------------------------------------------------------
# Plan approval
# ---------------------------------------------------------------------------

def plan_approval(repo_root: str, slug: Optional[str], purpose: str,
                  key: Optional[str] = None) -> Decision:
    """Is the plan approved for `purpose`.

    - `session`: session `key` (or the current one) holds an approval for `slug`
      (`session.is_plan_approved`).
    - `edit`: `session`, and the session may edit now: execution phase, an approved issue
      plan in the default phase, no slug at all, or an autonomous run.
    - `close`: a recorded plan approved through a recorded approval, by any session
      (`session.plan_approved_for_close`); a plan approved ahead of its session counts.
      Read at close time only: tickets already in done/ are never re-judged.
    """
    if purpose not in PURPOSES:
        raise ValueError(f"unknown plan approval purpose '{purpose}'")
    if purpose == PURPOSE_CLOSE:
        if not slug:
            return Decision(ok=False, reasons=("no issue",))
        if not session.plan_recorded(repo_root, slug):
            return Decision(ok=False, waivable=True, reasons=(
                f"no plan recorded for '{slug}' (.along/ISSUES/<key>/plan.md is missing or still the scaffold)",))
        if not session.plan_approved_for_close(repo_root, slug):
            state = session.plan_status(repo_root, slug) or "none"
            return Decision(ok=False, waivable=True, reasons=(
                f"the plan of '{slug}' is not approved (plan_status: {state})",))
        return Decision(ok=True)

    if not session.is_plan_approved(repo_root, slug=slug, key=key):
        return Decision(ok=False, reasons=(f"no approved plan for {slug or 'this session'}",))
    if purpose == PURPOSE_SESSION:
        return Decision(ok=True)
    phase = session.get_session_phase(repo_root, slug=slug, key=key)
    if phase in session.EDIT_PHASES or not slug:
        return Decision(ok=True)
    if phase == session.DEFAULT_PHASE and session.issue_plan_state(repo_root, slug) == session.PLAN_READY:
        return Decision(ok=True)
    from . import profiles
    if profiles.autonomous_from_env():
        return Decision(ok=True)
    return Decision(ok=False, reasons=(f"the session of '{slug}' is in phase '{phase}', not execution",))


# ---------------------------------------------------------------------------
# Uncommitted leftovers
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Leftovers:
    """Changed paths by owner, from one `closeout.closeout_status` snapshot.

    `wrapped`: {done issue key: its unfinished paths}; `others_dirty`: {in-progress issue slug:
    its changed paths} (issues other than `target` and its hierarchy); `unattributed`: changed
    paths nobody claims; `own`: changed paths that are the target's (its ledger, its entity
    files, projections). `status` is the snapshot itself.
    """

    wrapped: Dict[str, List[str]]
    others_dirty: Dict[str, List[str]]
    unattributed: List[str]
    own: List[str]
    status: Dict[str, Any] = field(default_factory=dict)


def hierarchy_of(repo_root: str, slug: str) -> Set[str]:
    """`slug`, its children and its parent, plus issues naming it as child or parent."""
    issue = entities.find_issue_by_slug(repo_root, slug)
    fm = (issue or {}).get("frontmatter") or {}
    out = {slug}
    out |= {_ref_slug(c) for c in fm.get("children") or []}
    if fm.get("parent"):
        out.add(_ref_slug(fm["parent"]))
    for other in entities.scan_issues(repo_root):
        ofm = other.get("frontmatter") or {}
        if slug in {_ref_slug(c) for c in ofm.get("children") or []} or \
                (ofm.get("parent") and _ref_slug(ofm["parent"]) == slug):
            out.add(other["slug"])
    out.discard("")
    return out


def _ref_slug(ref: Any) -> str:
    return entities.parse_key(entities._ref_key(ref)[1])[1]


def uncommitted_leftovers(repo_root: str, target: Optional[str] = None,
                          done_attr: Optional[Dict[str, Dict[str, Any]]] = None) -> Leftovers:
    """Who owns each changed path. With `target`, the target's hierarchy is "own": its done
    members are not leftovers and its live members are not "others"; its entity files
    (ticket, issue folder, session logs) and the projections count as its own too. A path is
    the target's only by those records, never because its name contains the slug."""
    from . import closeout, repo
    real_root = os.path.realpath(os.path.abspath(repo_root))
    hierarchy = hierarchy_of(real_root, target) if target else set()
    if done_attr is None:
        done_attr = closeout.done_issues_attribution(real_root)
    status = closeout.closeout_status(real_root, done_attr={})
    rep = status["repository"]
    changed = list(rep["changed"])
    top = rep["top"]

    own_keys: Set[str] = set()
    if target:
        today = entities.today_iso()
        root_prefix = repo.canonical_relpath(real_root, top)
        root_prefix = "" if root_prefix in ("", ".") else root_prefix
        for item in status["items"]:
            if item["slug"] in hierarchy:
                own_keys |= {closeout.path_key(p) for p in item["files"]}
        for h_slug in hierarchy:
            own_keys |= {closeout.path_key(p) for p in closeout._entity_files(real_root, top, h_slug, today)}
        own_keys |= {closeout.path_key(p) for p in changed if closeout._is_projection_path(p, root_prefix)}

    claimed = {closeout.path_key(p) for item in status["items"] for p in item["files"]}
    candidates = [p for p in changed if closeout.path_key(p) not in claimed and closeout.path_key(p) not in own_keys]
    live_done = {k: v for k, v in done_attr.items() if v["slug"] not in hierarchy}
    wrapped = closeout.done_leftovers(real_root, live_done, candidates)
    wrapped_keys = {closeout.path_key(p) for paths in wrapped.values() for p in paths}

    others: Dict[str, List[str]] = {}
    for item in status["items"]:
        if item["slug"] in hierarchy or item.get("status") != "in-progress":
            continue
        dirty = [p for p in item["changed_files"] if closeout.path_key(p) not in own_keys]
        if dirty:
            others[item["slug"]] = dirty

    unattributed = sorted(p for p in candidates if closeout.path_key(p) not in wrapped_keys)
    own = sorted(p for p in changed if closeout.path_key(p) in own_keys)
    rep["wrapped"] = wrapped
    rep["unattributed"] = unattributed
    return Leftovers(wrapped=wrapped, others_dirty=others, unattributed=unattributed, own=own, status=status)


# ---------------------------------------------------------------------------
# Bypass
# ---------------------------------------------------------------------------

class BypassGrant:
    """`--force-reason` for one operation: authorised and recorded on first use, then reused.

    `use()` returns True when the forced check may pass. An operation with no reason, or a
    refused authorisation, never passes; internal callers (`guarded=False`) skip the bypass
    rules (closeout runs its own gates) but still pass on a reason.
    """

    def __init__(self, repo_root: str, name: str, reason: Optional[str], slug: Optional[str] = None,
                 guarded: bool = True, dry_run: bool = False) -> None:
        self.repo_root = repo_root
        self.name = name
        self.reason = (reason or "").strip()
        self.slug = slug
        self.guarded = guarded and not dry_run
        self._state: Optional[bool] = None
        self.trailer: Optional[str] = None

    def __bool__(self) -> bool:
        return bool(self.reason)

    def failed(self) -> None:
        """A check this grant could force has failed (what a verified bypass must follow)."""
        if self.guarded:
            from . import bypass
            bypass.record_failure(self.repo_root, self.name)

    def use(self) -> bool:
        if not self.reason:
            return False
        if not self.guarded:
            return True
        if self._state is None:
            from . import bypass
            self.trailer = bypass.guard(self.repo_root, self.name, self.reason, slug=self.slug)
            self._state = self.trailer is not None
        return self._state


def bypass_for(repo_root: str, name: str, reason: Optional[str], slug: Optional[str] = None,
               guarded: bool = True, dry_run: bool = False) -> BypassGrant:
    return BypassGrant(repo_root, name, reason, slug=slug, guarded=guarded, dry_run=dry_run)


__all__: Sequence[str] = (
    "Decision", "Leftovers", "BypassGrant",
    "ROUTE_WRAP", "ROUTE_ANY", "PURPOSE_EDIT", "PURPOSE_SESSION", "PURPOSE_CLOSE",
    "close_route", "wrap_command", "issue_stub", "issue_completion", "plan_approval",
    "hierarchy_of", "uncommitted_leftovers", "bypass_for",
)
