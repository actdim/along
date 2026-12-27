# Plan: signed plan approvals that work on every machine of the user

Execution Mode: Role-Based
Order: 1
Depends on: none
Touches: `scripts/alongkit/plansign.py` (new), `scripts/alongkit/session.py`, `scripts/alongkit/hostconfig.py`, `config/along-host-config.example.yaml`, `scripts/alongkit/commands/lifecycle.py`, `scripts/alongkit/orchestrator.py`, `scripts/alongkit/hooks/predicates.py`, `scripts/alongkit/commands/doctor.py`, `tests/test_portable_plan_approval.py` (new), docs, one new ADR

## Problem & Root Cause (verified in code)
- `issue_plan_state` returns `ready` only when `plan_approval_confirmed` finds an event in
  `.along/.session/plan-approvals.jsonl`. That log is git-ignored, so another machine reports `unconfirmed`,
  `along start` stays in planning and the orchestrator stops with `needs-input`.
- The local log has a reason: `plan_status: approved` is plain text that an agent can write.
- The log is not tied to the plan text. ADR-2026-10-23--issue-plans-approved-ahead accepts that a plan edited
  after approval stays approved.

## Design / Decisions
- **Signature**: `ssh-keygen -Y sign` and `-Y verify`, namespace `along-plan-approval`. No new dependency. Checked
  on 2026-12-27 on Windows: a signature made by Git's OpenSSH 10.5 is accepted by Windows' own 9.5, changed
  content is refused by both, and signing with a protected key fails without the passphrase. Signing with
  Windows' own `ssh-keygen` and the whole flow on Linux were not checked.
- **What is signed**: for each issue its key, the SHA-256 of the approved plan text, the verify policy and the write
  scope that the approval grants, plus the time. Changing any of them in the ticket voids the portable approval.
- **Where it lives**: `.along/ISSUES/<key>/approval.json`, committed and moved with the plan. It holds the exact signed
  text and the signature. One signature may cover several issues; each folder then holds the same signed text, so
  the user types the passphrase once per batch.
- **Who is trusted**: public keys in `~/.along/config.yaml` on each machine. Never keys from the repository: an agent
  could commit its own. An untrusted key found next to an approval is reported, not used.
- **The agent must not be able to sign**: only a key protected by a passphrase, or a hardware key that asks for a
  touch, is accepted at setup. Signing never uses a key loaded in an SSH agent, because any process could use it.
- **Two steps stay separate**: `along plan approve` works as today and needs no key. `along plan sign` makes approvals
  portable and is run by the user in a terminal. An agent has no terminal for the passphrase, so after an approval it
  prints this command for the user.
- **Revisions stay possible**: agents append `## Revision N` during the work. The signed text must be the unchanged
  beginning of the plan, followed only by such sections. A `## Rework requested` section voids the approval.
- **Limit, stated in the docs**: this protects against a forged approval arriving through git. An agent with an
  unrestricted shell on a machine can still change that machine's trusted keys or its local log. The existing ADR
  accepts the same limit.
- A new ADR records this and supersedes the parts "does not travel between machines" and "no hashes" of
  ADR-2026-10-23--issue-plans-approved-ahead.

## Steps

### Step 1: Record the decision
- Write the ADR through `along decision create`; do not edit the old one.

### Step 2: Failing tests
**Files**: `tests/test_portable_plan_approval.py`
- Two clones of one fixture repository with separate isolated homes stand for two machines. Keys are generated in the
  test. Skip with a clear reason when `ssh-keygen` does not support `-Y sign`.
- Approve and sign in clone A, commit, pull in clone B, which trusts the key: `ready`, and `along start` goes to
  execution without a question. The orchestrator starts the run as well.
- `unconfirmed` in clone B for: an untrusted key, changed plan text, a changed verify policy, a changed write scope, an
  approval file copied to another issue, a broken file, a missing `ssh-keygen`, `approved` without an approval file.
- An appended `## Revision 2` keeps `ready`; an edit inside the signed part or a rework request does not.
- A checkout with CRLF line ends gives the same result as one with LF.
- An unprotected key is refused at setup. Signing without a terminal fails without writing a file.
- The passphrase is supplied in tests through `SSH_ASKPASS` with `SSH_ASKPASS_REQUIRE=force`; on Windows use a
  small `.cmd` helper and skip only the native-signing case if that build does not support it.

### Step 3: Signing module and host configuration
**Files**: `scripts/alongkit/plansign.py`, `scripts/alongkit/hostconfig.py`, `config/along-host-config.example.yaml`
- Config section `approvals: {signing_key: <path>, trusted_keys: [{name, key}]}`; validate it, and store only public keys.
- `plansign`: build the signed text (sorted JSON, LF, UTF-8), `sign`, `verify`, and `plan_matches(plan, digest)` with the
  revision rule. Normalise CRLF to LF before hashing.
- Find `ssh-keygen` on `PATH`; on Windows also look in `System32\OpenSSH` and next to `git`. Treat every non-zero exit
  as a failure, because the code differs between builds. Never print the passphrase prompt's input or key contents.
- Clear `SSH_AUTH_SOCK` for the signing process. Windows' own OpenSSH agent uses a named pipe: verify that signing with
  the private key file does not use it, and if it does, refuse that build for signing and name Git's `ssh-keygen`.
- Write files atomically; use a temp folder outside the repository for the signing input.

### Step 4: Commands
**Files**: `scripts/alongkit/commands/lifecycle.py`
- `along plan trust --setup [--key <path>]`: check that the key is protected, save its path and trust its public key.
- `along plan trust <public key file> [--name <name>]`, `--list`, `--remove`: for the other machines.
- `along plan sign [<slug>...] [--ready]`: sign plans approved on this machine. It refuses a plan without a local approval,
  lists what will be signed, and writes `approval.json` for each.
- `trust` and `sign` refuse to run inside an agent session (`entities.detect_agent`) and print the command for the user.
- `along plan approve` prints the `sign` command when a signing key is configured. `along plan status` shows
  `approved (signed by <name>)`, or why a signature was not accepted.

### Step 5: Accept a signed approval
**Files**: `scripts/alongkit/session.py`, `scripts/alongkit/orchestrator.py`, `scripts/alongkit/hooks/predicates.py`
- `plan_approval_confirmed`: a local event decides first. A later local rework is final. Without a local event, a valid
  signed approval confirms the plan.
- `predicates.py:1644` passes `since` to detect a status set by hand in the current session. A signed approval must satisfy
  this check too, otherwise a `git pull` during a session is reported as tampering.
- `approved_verify_snapshot` returns the signed verify policy when there is no local event.
- Cache the result per file content and trusted keys: hooks call this often, and each check starts a process.
- Deny file-tool writes to `approval.json`, as for `plan-approvals.jsonl`.

### Step 6: Doctor and documentation
**Files**: `scripts/alongkit/commands/doctor.py`, `docs/topic--domain-model.md`, `docs/topic--runtime-hooks-and-gates.md`, `docs/topic--cli-reference.md`, `docs/topic--autonomous-environment.md`, the "Approved elsewhere" rule in `skills/along-init/protocol-reference.md`
- Doctor reports a missing or unprotected signing key, and signed approvals it cannot accept.
- Document the setup: once on the user's computer, once per other machine. For a temporary cloud machine, put
  `along plan trust <public key file>` into its setup script, which runs before the agent starts.
- State the limit from the design section.

## Windows and Linux
- Compare plan text after normalising line ends; `.gitattributes` keeps `.json` as LF.
- Key paths may contain spaces and `~`; pass arguments as a list, never through a shell.

## Verification
- `python .along/scripts/test.py tests/test_portable_plan_approval.py -q` and
  `python .along/scripts/test.py tests/test_issue_plans.py -q`, then the full suite.
- Manual: approve and sign on Windows, pull on the Linux cloud machine, `along start` without a question.
- Windows and Linux: the `python` CI job (`[ci: python]`).

## Out of scope
- Portable close-out approvals (`along plan approve --closeout`) and approvals through Telegram.
- Approval by several people, key expiry and central key management. Removing a trusted key ends its approvals.
