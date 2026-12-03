---
title: Version-cited descriptor reader
status: in-progress
route: full
context:
  - AttackYourself/packages/investigation/aws-runtime/README.md
  - AttackYourself/AGENTS.md
---
## Intent

Complete one verifiable loop in the operator's AWS account before updating PR 17. A scheduled CloudFormation capture leads to a version-cited answer for the fixed defensive question of how many directly mapped Lambda functions and S3 buckets the recorded source shows. The reader must work without a caller or workstation after deployment.

## Acceptance and implementation

Extend the existing StackDescription deployment with a narrow AWS-native automatic handoff. Prefer the publisher Lambda's asynchronous success destination to a separate reader Lambda: the publisher returns the immutable S3 VersionId after PutObject, and the AWS scheduler already invokes asynchronously. The reader is configured for exactly one account-owned descriptor key and reads that version with GetObjectVersion. It invokes only the deployment-selected existing AgentCore runtime, with a fresh session and a fixed descriptive task. Release only the two counts, coverage flags and opaque source version. Never release resource names, stack inventory, infrastructure identifiers or raw documents to inference. There are no model-selected AWS targets or actions. Record a validated answer citing that version for audited replay. Accept only the agreed structured fields when they match recorded evidence. Handle actual AgentCore streamed responses, bounded size, errors and retries. Persist results under a separate, immutable, version-keyed S3 key; keep original reader state/results and avoid repeat charges for ordinary duplicates. Limit model calls, processing duration, and retries. Implement a local test with fake AWS boundaries for successful and failed citations and duplicate delivery. Keep runtime and publisher IAM least-privilege, S3 private and both existing stack selections functional. No public interfaces, no publishing raw identifiers in the PR. The base StackDescription deployment should remain usable on its own. Document how to enable and verify this feature.

## Verification and publication

Run affected package tests, CDK install/build/test/synth and a reviewed scoped update in Sydney. Do not update PR #17 until a real scheduled descriptor version exists, the AWS-side reader records its validated result, and a version-pinned readback verifies the evidence and finding. Existing uncommitted investigation code is the preceding work within this PR. Deployment and PR publication are managed by the primary agent.

## Local verification

The investigation package passed 89 tests. All five CDK tests and the TypeScript build passed after a clean install. Offline synthesis succeeded for InvestigationUnit, StackDescription and StackDescription with the reader enabled. These checks cover the implementation submitted for review. Live acceptance still requires the scheduled capture, the validated reader result and version-pinned readback in the deployment account.
