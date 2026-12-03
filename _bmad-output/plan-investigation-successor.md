---
title: Model-disabled successor experiment
type: feature
ticket: ''
created: '2026-12-03'
status: built
baseline_revision: '05f984f299de7c55c0b05b975fa101c8300d9a1a'
route: full
route_source: auto
risk: low
review: quick
review_source: pinned
lenses_ran: [quick]
review_loop_iteration: 0
context:
  - _bmad-output/investigation-cognitive-kernel-v0.1.md
  - docs/architecture/INVESTIGATION-EPISODES.md
---

<frozen-after-approval>

## Intent

Run a local experiment around one standing policy-prediction question for a synthetic Lambda role. The user accepted the proposed two-revision sequence. Success means a reader can follow the original denial prediction, the notice that leaves reassessment unchanged, exactly one successor for confirmed removal, and the narrower conclusion supported by incomplete evidence.

## Boundaries and constraints

Keep scope, evidence, successor admission, budget and conclusions deterministic. Use frozen local inputs, an explicit fixture clock and a replayable trace. Keep each predecessor record attributable to its revision. Limit the experiment to the fixed subject and a small per-World episode budget. Model quality and cost comparison require a later experiment.

## I/O and edge cases

| Input | Observable result |
| --- | --- |
| Scoped applicable Deny and identity Allow at revision 1 | Predict denial under the fixture assumption and retain both citations. |
| Notice with unknown impact | Record the decision and retain the due date measured from closure. |
| Confirmed removal of the cited Deny at revision 2 | Open a new linked episode. A duplicate delivery after restart returns the original admission. |
| Partial coverage at revision 2 | Record removal and the outstanding premise. Effective access stays unresolved. |
| Due reassessment or evidence fulfilling a recorded request | Admit once subject to fixture policy. Reject early reassessment and mismatched returns. |

</frozen-after-approval>

## Code map

Paths below are relative to AttackYourself/packages/investigation. The existing fixtures supply the World, Allow and Deny. src/contracts.mjs validates observations. The existing episode demo owns a single run and src/journal.mjs replays single-episode records. Keep its file format and callers working. Put the new standing-question timeline beside the current demo and document its replay entry point.

## Tasks and acceptance

- [x] Add pinned revision-two inputs and a question with explicit scope and evidence requirements.
- [x] Add the deterministic local executive, admission decisions, independent fixture closure check, and durable episode evidence and spend.
- [x] Expose run and replay through the package CLI and describe the experiment in README.md.
- [x] Exercise the success sequence, restart and deduplication, invalid or incomplete evidence, timer and evidence-return decisions.

Given a new run, when executing the fixture sequence, then the trace shows two linked episodes with different IDs, the correct World on each, a qualified original prediction, a recorded removal, and a named coverage gap.

Given a committed observation, when the worker resumes, then the episode ID, deadline, evidence and spend survive. Given a recorded trigger decision, when the event is delivered again, then the same decision is returned.

Given a completed trace, when replaying without the fixture runner, then the reconstructed results match and replay performs no inquiry.

## Implementation Notes

The local package verifies the two-revision policy prediction with fixed inputs. The separate CDK app implements a continuously available, passive request-outcome unit. Its daily wake is at 00:05 UTC. Its DynamoDB projection preserves the scheduled assessment and labels evidence delivered after reassessment. The output includes a stream ARN for downstream consumers.

Local verification passed 82 investigation tests and three CDK tests. The CDK package installed and built, and the separate stack synthesized with lookups disabled. A complete fixture run and independent replay returned identical results. Live deployment, CloudTrail delivery and a 24-hour observation remain unverified.

## Plan Change Log

## Review Triage Log

The quick review found five reproducible edge cases in the first implementation. Corrections and regression checks were requested for all five.

| Impact | Observation | Correction |
| --- | --- | --- |
| High | Competing workers invoked the source before acquiring a trace position. | Reserve the attempt before reading and account for interrupted reservations. |
| Medium | Resuming an off-cadence observation could reconstruct a timestamp earlier than the recorded observation. | Advance from persisted fixture time. |
| Medium | A declined removal caused the demo to throw after an inconclusive predecessor. | Return the recorded conclusion and admission decision. |
| Medium | Timer and external-return entries broke the runner's two-episode resume assumption. | Continue the current episode and preserve the longer trace. |
| Medium | With only the scoped Deny, closure omitted its citation and named the wrong gap. | Retain the citation and identify the missing Allow premise. |

The AWS review also found that version-specific GetObject requests have distinct permission semantics. Both the EventBridge rule and the worker now exclude requests carrying a version ID, and the runtime tests exercise this boundary. The intake queue restricts senders to the two configured rules.

## Design Notes

Use fixture-only policy settings for reassessment time and episode budgets. Keep versioned evidence and closure reasons visible in the output. Share existing pure validation where it fits.

## Verification

Run the dedicated Node tests, the package test suite, the new demo and replay, and inspect the measured outcomes.

## AWS runtime delivery

The user clarified that the unit must operate independently inside the deployment account and run around the clock. The local fixture remains an acceptance harness. Ship a separately selectable CDK stack using the existing CDK package and a dedicated entrypoint. Keep the default AgentCore stack lifecycle intact. Interpret 24h as continuous availability with a recurring daily UTC reassessment. Provision in-account event intake, processing, persistent evidence-qualified findings, and a reusable output for downstream consumers.

The first live evidence adapter addresses the existing S3 read question from its observed-outcome side. Ingest only existing CloudTrail S3 GetObject data events on the default EventBridge bus for one deployment-configured role and bucket in this account and Region. Validate scope again in the worker and preserve the original CloudTrail event ID, request identity, time, and error or success classification. An observed request under a role cannot establish a specific invoking function, a general policy prediction, or successful content consumption. Name coverage limitations. A daily scheduled wake must create a durable daily record even without observations; missing telemetry stays inconclusive. Link records using a stable standing-question identity, explicit daily windows, and an episode or predecessor reference. Preserve event evidence on late and duplicate delivery. Use AWS-managed durable state (e.g. DynamoDB) and an AWS-native findings distribution interface (e.g. a findings stream with its ARN exported) without caller paths, daemons, or caller-managed checkpoints. Keep resource permissions narrow. Do not deploy resources or invoke live targets. Document the CloudTrail input prerequisite, portability and how to verify 24h operation after deployment. Verify local package checks, CDK install, build, tests, and offline synth. Provide at least one negative scope test and one duplicate or ordering test.
