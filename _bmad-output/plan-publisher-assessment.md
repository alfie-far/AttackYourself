---
title: Maintain the inventory publisher assessment
type: feature
ticket: ''
created: 2026-12-28
status: in-progress
baseline_revision: '628e76a2a5e99011fa490961e06e3e000b2bb6fa'
route: full
route_source: auto
risk: high
review: ''
review_source: ''
lenses_ran: []
review_loop_iteration: 0
context:
  - docs/architecture/AttackYourself-Perceive-Correlate.md
  - docs/architecture/correlation/v0.1/README.md
  - docs/domain/GLOSSARY.md
---

<frozen-after-approval reason="Owner intent from the five milestones">

## Intent

Can a reviewer tell whether the hourly publisher still uses its approved role and destination, and whether that role's identity policies grant s3:PutObject only on the approved inventory object?

[PR 25](../docs/architecture/correlation/v0.1/README.md) assumes the diff. Compare scoped facts instead. Success means a second observation consults the validated successor, and a fresh reader can explain both decisions and every remaining gap.

## Boundaries & constraints

Pin a reviewed World, publisher stack, function, role identity and object separately from observed configuration. Use a second question about the approved role's trust document as a control. Preserve provenance and decision time. Assess the shape of grants and report limits. [Terms](../docs/domain/GLOSSARY.md) and [project record](../docs/architecture/AttackYourself-Perceive-Correlate.md) apply.

Never infer effective access, a complete history from point reads, permission from a draft, or approval from live state. No remediation, publisher mutations, public account data or model use in deterministic paths. Live trials need explicit scope, isolation and spend authority.

## Milestone 1 acceptance contract

| Given | When | Then |
|---|---|---|
| Independent approval and complete scoped facts | Establish v1 | Preserve evidence, conclusion, dependencies and limits for each question |
| Current v1 | Only the description changes | Retain both and cite the comparison |
| Current v1 | Grant broadens, disappears, or destination and grant move together | Reopen writes only, preserve approval |
| Current v1 | Function rebinds or approved role is replaced | Reopen affected premises including identity, never follow an arbitrary role |
| Current v1 | Only trust changes | Reopen the control alone |
| Role status without changed fields | Correlate | Record the missing comparison for potentially affected questions |
| No assessment | Verified trigger and healthy index arrive | Propose one baseline, no execution. Unverified identity or missing index stays a gap |
| Required evidence is stale, incomplete or unsupported | Evaluate reliance | Suspend affected reliance. Never treat a missing policy page as empty |
| Another World or conflicting receipt | Consume | Reject visibly, preserve original |

</frozen-after-approval>

## Code map

- `perceive/observations.py` supplies World, verify, digest and UTC helpers. Preserve the two existing readers and the v0.1 contract.
- `AttackYourself/agentcore/cdk/lib/stack-description-stack.ts` defines the object and role. The publisher stack differs from the stack in its inventory.
- `AttackYourself/app/AdversaryAgent/hosted/runtime.ts` routes synthetic cases. Keep publisher traffic separate from prompts and synthetic fixtures.

## Tasks & acceptance

- [ ] M1. In `correlate/` and `correlate/tests/`, implement scoped comparison, independent approval, indexed SQLite evidence and the matrix above with zero inference.
- [ ] M2. In `correlate/`, append decisions, explicit resolutions and successors. Given open decisions, when fresh evidence resolves their exact set, then retain v1, index v2 and route the next event to v2. Stale resolutions, late events and rollback alone cannot clear newer work.
- [ ] M3. In `correlate/`, consume verified journal records in shadow mode and reconcile periodic scoped reads. Given duplicate, delayed, conflicting or missing signals, when replayed across restarts, then retain distinct receipts, coalesce outstanding work and surface coverage gaps.
- [ ] M4. In `correlate/` and the hosted runtime, gate a typed, bounded investigation. Given a consequential uncertainty with an authorised evidence path, when admitted, then reserve at most one attempt and validate citations independently. Quiet windows, closed cases, missing sources and budget refusal earn zero calls.
- [ ] M5. In `correlate/` and the [project record](../docs/architecture/AttackYourself-Perceive-Correlate.md), exercise recovery and export a reviewable history. Given a trial, when auditing it, then distinguish simulated time from an actual 24 hours, report missed slots, failure recovery, latency and cost. Require live traces, an isolated subject and fresh retrieval for operational acceptance.

## Implementation notes

## Plan change log

## Review triage log

## Design notes

Keep the original executable example reproducible. Use a single durable writer per local trial, append-only records and reverse lookups by World, entity and fact. Separate a historical gap from current reliance. Document the operational limits of this choice before any multi-writer deployment.

Use sanitised fixtures, Python 3.11+ standard library and injectable AWS clients. Require an independent approval file and a private store. Require complete pagination for inline and attached default policy versions, compare role ARN and RoleId, handle broad grants and unknown policy syntax conservatively. Track the separate inline policy resource. Use exact stack identities including the observed stack. Reuse Perceive verification on actual journal rows. Include a runnable read-only shadow path with scheduled reconciliation, not just test data. Use a configurable 15 minute freshness limit for a five minute demonstration cadence. No writes to AWS or Git operations during the build.

For M4 allow a narrow new typed hosted operation only, disabled by default. Keep the model away from raw policies, prompts and tools. Use a genuine unresolved evidence question, scoped read, deterministic validation and a durable single-use reservation across timeouts. Include actual caller/handler contract tests. Rehearse 288 five-minute intervals with missed, late and duplicate observations, timeout and lost reply recovery. Distinguish actual and unknown spend. Record a verification command and a real trial runbook. Local orchestration suffices for the first proof. Never mark a simulated run as live. Use the already installed agent dependencies for local build/tests.

## Verification

- `python3 -B -m unittest discover -s correlate/tests -v` plus the existing observation, correlation, Perceive, inventory and release checks.
- Run the documented rehearsal and read back its history in a second process. Validate the agent build and hosted tests from the agent package.
