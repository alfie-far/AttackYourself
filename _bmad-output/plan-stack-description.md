---
title: CloudFormation-backed stack description
type: feature
created: '2026-12-03'
status: built
baseline_revision: '05f984f299de7c55c0b05b975fa101c8300d9a1a'
route: full
route_source: auto
risk: low
review: quick
context:
  - AttackYourself/AGENTS.md
  - AttackYourself/agentcore/cdk/lambda/describe-simulation-environment.ts
  - AttackYourself/packages/investigation/aws-runtime/README.md
---

## Intent

Publish an AWS-owned, versioned resource description of one configured CloudFormation stack. The operator selects the stack once. The first example is AgentCore-AttackYourself-default. Inventory is for evidence review. The stored JSON should be compatible with the existing SimulationEnvironment fields, with explicit provenance and scope. The user accepted this approach; existing uncommitted changes are the previous step of the same investigation work.

## Tasks and acceptance

- Add an independently selectable description stack to the existing investigation CDK app. It must synthesize/deploy by itself with only the observed stack selection; the absent role/bucket of the CloudTrail path must not be required. Leave the generated AgentCore project intact.
- Implement a purpose-built AWS-side scheduled refresh using paginated ListStackResources restricted to the configured stack, region and account. Use qualified stack identity in source references; prevent silent merging of replacements or publishing partial reads/page failures. Do not accept a caller-selected scope, crawl nested stacks, query workloads, or export inventory to an unauthenticated endpoint. Return data only through an IAM-authenticated read interface, such as GetObject for one versioned descriptor. Document exactly how the reader consumes it.
- Given mapped direct Lambda and bucket rows, when refreshing, then the stable, deterministic resources list contains physical name, type, and unknown purpose/classification. Keep required legacy fields compatible; annotate unavailable alias and controls, absence of evidence, source stack identity, capture time, logical and physical IDs, status and completeness. Cover unsupported/transitional/deleted rows and their interpretation. Given zero matching buckets, preserve that fact without inventing one.
- Given repeated refreshes and failed/partial reads, publish complete descriptions as versions in account-owned durable storage and preserve the last successful publication. Document selection, refresh cadence, IAM, read and run/deployment boundaries. The existing simulation tool remains scoped to its authored fixture.
- Test input/output and CDK contract including restricted grants; run package tests, CDK install/build/tests, standalone synth, and verify via a scoped read-only inspection of the previously selected stack if feasible. No deployment or commit.

## Code Map

Reuse the investigation CDK entrypoint and package conventions, the legacy resource interface and the existing AWS runtime docs. Keep the descriptor worker asset independent from the CloudTrail worker.

## Verification

Run the investigation package tests and CDK build, Jest and synthesis for both stack selections.

## Results

The CDK build, all four CDK tests, all 85 investigation tests and both standalone synths passed. A pre-existing wall-clock timeout test failed once under concurrent build load and passed on the isolated full-suite rerun. A read-only check using the final projection on the selected stack returned one Lambda, zero buckets and ten unmapped direct rows. The quick review found no blocking defects. The scheduled worker and private, versioned S3 handoff await deployment and AWS verification.
