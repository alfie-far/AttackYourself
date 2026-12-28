---
title: Maintain the inventory publisher assessment
type: feature
ticket: ''
created: 2026-12-28
status: built
baseline_revision: '628e76a2a5e99011fa490961e06e3e000b2bb6fa'
route: full
route_source: auto
risk: high
review: quick
review_source: pinned
lenses_ran: [quick]
review_loop_iteration: 1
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

- [x] M1. In `correlate/` and `correlate/tests/`, implement scoped comparison, independent approval, indexed SQLite evidence and the matrix above with zero inference.
- [x] M2. In `correlate/`, append decisions, explicit resolutions and successors. Given open decisions, when fresh evidence resolves their exact set, then retain v1, index v2 and route the next event to v2. Stale resolutions, late events and rollback alone cannot clear newer work.
- [x] M3. In `correlate/`, consume verified journal records in shadow mode and reconcile periodic scoped reads. Given duplicate, delayed, conflicting or missing signals, when replayed across restarts, then retain distinct receipts, coalesce outstanding work and surface coverage gaps.
- [x] M4. In `correlate/` and the hosted runtime, gate a typed, bounded investigation. Given a consequential uncertainty with an authorised evidence path, when admitted, then reserve at most one attempt and validate citations independently. Quiet windows, closed cases, missing sources and budget refusal earn zero calls.
- [ ] M5. In `correlate/` and the [project record](../docs/architecture/AttackYourself-Perceive-Correlate.md), exercise recovery and export a reviewable history. Given a trial, when auditing it, then distinguish simulated time from an actual 24 hours, report missed slots, failure recovery, latency and cost. Require live traces, an isolated subject and fresh retrieval for operational acceptance.

## Implementation notes

The scoped contracts were committed first. M1 to M4 have passing automated
checks. The original PR #25 example still runs unchanged. This work adds a
separate Python package, an isolated typed AgentCore entry point and a
[trial controller](../ops/publisher_lab/README.md). The second question
tracks the approved role's trust document. A supported assessment can describe
an out-of-approval grant. Reliance concerns evidence quality.

Replay with `python3 -B -m correlate rehearse` and reopen the private history
in a second process following [the guide](../correlate/README.md). A separate
24-hour operational review remains necessary. Do not merge or deploy to the
ordinary publisher as part of the experiment.

## Plan change log

- 28 Dec 2026. After the design, the owner authorised a tagged, isolated
  Sydney replica, scoped IAM and a journal consumer, a single bounded
  AgentCore case and cleanup within A$50. The no-write boundary continues
  to apply to existing workloads. The separate operator steps supersede the
  local-only build note below for this trial.
- 28 Dec 2026. Express the extra question as review priority for a pinned
  temporary proposal and an observed grant. A model cannot determine approval.
  A fresh, complete comparison validates the grant independently.

## Review triage log

| Finding | Resolution |
|---|---|
| Replica could run after drift | Check code digest, binding, role ID, membership, allowed targets and full environment before invocation. |
| Evidence shared the tested destination | Split inventory and case buckets. Reject coincident buckets. |
| Default activation | Require explicit schedule enablement, runtime enablement and one-case budget. |
| Missing completed role notifications | Query both specialist channels and verify journal originals. |
| Bounded scans could starve later rows | Persist per-channel cursors, then rewind for late delivery. |
| Delayed outcome could lose its candidate | Recover before ingesting new inputs. Keep the admitted point through the first retry. |
| Local closure alone could allow a later call | Require a versioned remote closure and reconcile lost acknowledgements. An existing claim can still finish. |
| Newer signal could precede stale dispatch | Block admission until another fresh comparison. |
| Grant matching could pool policies | Require both grants in the same sole named inline policy and unchanged other sources. |
| Rejected proposals lost usage | Preserve available provider counts on durable inconclusive results. |
| First trigger preceded binding | Read the approved identity before discovery. |
| Conflicting reads at one instant | Keep both records, suspend affected questions and reject the conflict. |
| Role could change while listing policies | Recheck its identity after the final page. |
| Pagination counts could trigger reassessment | Keep them as evidence and compare substantive facts. |
| A missing final interval was invisible | Persist the timetable and account for the entire elapsed tail. |

## Design notes

Keep the original executable example reproducible. Use a single durable writer per local trial, append-only records and reverse lookups by World, entity and fact. Separate a historical gap from current reliance. Document the operational limits of this choice before any multi-writer deployment.

Use sanitised fixtures, Python 3.11+ standard library and injectable AWS clients. Require an independent approval file and a private store. Require complete pagination for inline and attached default policy versions, compare role ARN and RoleId, handle broad grants and unknown policy syntax conservatively. Track the separate inline policy resource. Use exact stack identities including the observed stack. Reuse Perceive verification on actual journal rows. Include a runnable read-only shadow path with scheduled reconciliation, not just test data. Use a configurable 15 minute freshness limit for a five minute demonstration cadence. No writes to AWS or Git operations during the build.

For M4 allow a narrow new typed hosted operation only, disabled by default. Keep the model away from raw policies, prompts and tools. Use a genuine unresolved evidence question, scoped read, deterministic validation and a durable single-use reservation across timeouts. Include actual caller/handler contract tests. Rehearse 288 five-minute intervals with missed, late and duplicate observations, timeout and lost reply recovery. Distinguish actual and unknown spend. Record a verification command and a real trial runbook. Local orchestration suffices for the first proof. Never mark a simulated run as live. Use the already installed agent dependencies for local build/tests.

## Verification

- `python3 -B -m unittest discover -s correlate/tests -v` plus the existing observation, correlation, Perceive, inventory and release checks.
- Run the documented rehearsal and read back its history in a second process. Validate the agent build and hosted tests from the agent package.

## First live finding and additional acceptance gates

At 16:10 AEDT the live case returned a durable inconclusive outcome with usage.
The initial audit counted any result as checked. Require zero validated proposals
for this record, one inconclusive result, a separate closure and an unchanged
deterministic successor. Verify this by reopening a private copy of the original
checkpoint. The first runtime recorded no detailed rejection cause. For future
attempts only, preserve a bounded reason code for failed proposals and available
usage without retaining raw model text. Accept the original shape, reject unknown
codes and forbid failure codes on accepted proposals. Test malformed JSON, a bad
schema, incorrect citations, incompatible reasons, expiry and transport errors.
Do not redeploy the lab or retry the spent case.
