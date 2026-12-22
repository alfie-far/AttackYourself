---
title: 'Measure inventory coverage against a deployed stack'
type: feature
ticket: ''
created: '2026-12-22'
status: built
review: quick
review_source: pinned
lenses_ran: [quick]
baseline_revision: '25f20cd9d44f0dfff80b257a0a9a06b7ef9b1b6b'
route: full
route_source: auto
risk: medium
context:
  - _bmad-output/narrative-continuous-investigation/narrative-continuous-investigation.md
  - docs/architecture/INVESTIGATION-EPISODES.md
  - docs/domain/GLOSSARY.md
---

<frozen-after-approval>

## Intent

Run a real, bounded AWS experiment from Codespaces. When an inventory omits a type, can an investigator establish whether the stack actually declares any of that type? Assess three strategies against a separate direct-resource listing. A successful experiment reports the evidence, unknowns, model decisions and costs even if a simple rule wins.

## Boundaries & constraints

Use the existing StackDescription publisher in Sydney, one owned versioned object and its directly observed stack. Test inventory coverage and what the inventory can establish about changes between captures. Keep account values, resource names, raw responses and observations out of Git. Give the model aggregate counts and coverage flags only. Bound runtime and requests well within the agreed budget. Do not modify the publisher or the observed stack. Any temporary test infrastructure belongs exclusively to this run and is removed afterwards.

## Cases

| Input | Expected handling |
| --- | --- |
| Authoritative projection with complete supported rows | Distinguish represented resources from a genuine empty set. |
| Type outside projection | Withhold an answer until direct inventory evidence is available. |
| Partial, stale or mismatched evidence | Stop or mark the comparison unresolved. |
| Unsupported model proposal | Reject and count it, with no extra capability. |

</frozen-after-approval>

## Code map

The [publisher](../AttackYourself/packages/investigation/stack-description/refresh.mjs) defines the direct Lambda and S3 projection. Reuse its schema and version identity. Follow the [episode mandate](../docs/architecture/INVESTIGATION-EPISODES.md) and [glossary](../docs/domain/GLOSSARY.md). Leave the AgentCore application and its deployment unchanged.

## Tasks and acceptance

- [x] Add the experiment under `AttackYourself/packages/investigation/inventory-lab/`. Keep AWS access separate from model choices.
- [x] Add tests for missing evidence, scope, fixed decisions, the model boundary and cost limits. Document launch and teardown.
- [x] Run and evaluate the three strategies on the same evidence in AWS.

Given a fresh snapshot, when each strategy runs, then score its counts against the independent stack listing and distinguish incorrect from unresolved answers. Given a changed stack or an invalid reply, when a claim lacks support, then suppress it. Given an operator in Codespaces, when the documented command finishes, then it reports the run and cleanup status.

## Implementation notes

The current inventory trial compares snapshot evidence, one fixed CloudFormation listing and a model strategy. The model either proposes counts or selects an evidence source in a separate run. The service decides which reads are authorised. The historical comparison uses the same publisher and a second question about recorded events. Both modes keep the model separate from AWS access.

## Plan change log

- Added a read-only retrospective with four retained versions of the same key. One window spans the latest stack update and another spans the same time a day later. The event baseline deduplicates completion events. The model commits both source choices before receiving any event counts.
- Added a separate source selection mode after observing that strict answer formatting can dominate the score. Keep results for both experiments separate. No production workflow or permission changes are required.

## Review triage log

All eight findings are within the lab. Each has a focused correction and a regression check.

| Finding | Assessment | Evidence and action |
| --- | --- | --- |
| Unsupported source choice | Medium | A snapshot choice for an uncovered type abstained without incrementing rejections. Count both outcomes. |
| Missing result pages | High | Substituting an empty list for a missing event page could turn incomplete evidence into a negative answer. Require complete page chains. |
| Historical descriptor shape | Medium | The historical parser admitted missing coverage declarations, duplicate keys and invalid identifiers. Check the publisher schema before presenting counts. |
| Conflicting event identities | Medium | The same event ID could yield different logical role counts across rows. Refuse conflicting evidence before scoring. |
| Incomplete model replies | Medium | Accessing message or usage fields unconditionally discarded a valid fixed comparison. Preserve the baseline and report rejections. |
| Repeated current listing | Medium | Two current-count choices could incur two page budgets. Share a single listing and skip it if unused. |
| Version provenance | Medium | Timestamps alone cannot confirm equal versions across launches. Return version digests without disclosing object references. |
| Interrupted session | Medium | Operators had no way to recover the unique tag of a disconnected run. Print the tag before creation. |

## Verification

- The package suite and the focused Python tests passed. Both uv entry points resolved with boto3 and CRT. The SDK pagination adapters were exercised with stubbed responses.
- The temporary Lambda ran both strategies for the model. A repeat with the reviewed handler verified the pinned version digest. The historical comparison used Bedrock Runtime and a separate check of the complete event list. The AWS connection handled deployment and invocation. The full launch sequence from Codespaces remains a separate operator path.
- CloudFormation reported deletion of the temporary stacks. Independent checks confirmed removal of each test function and role. The publisher and observed stack were left unchanged.
- The comparisons measure the evidence needed for two predefined questions. They cannot establish general model superiority or the economics of ongoing rule maintenance.
