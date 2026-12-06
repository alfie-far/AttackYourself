---
title: Hosted alert-receipt investigation
type: feature
ticket: ''
created: 2026-12-06
status: built
baseline_revision: 51023cdd809680a300194536c8cdadbffdcea506
route: full
route_source: auto
risk: medium
review: quick
review_source: pinned
lenses_ran: [quick]
review_loop_iteration: 0
context:
  - _bmad-output/solution-design-hosted-investigation/solution-design-hosted-investigation.md
---

<frozen-after-approval>

## Intent

Implement the [service-hosted design](solution-design-hosted-investigation/solution-design-hosted-investigation.md). Given a recorded synthetic denial, allow one Bedrock decision to ask for its alert receipt. Accept an authenticated approval of the exact decision. One deployed checker compares two fixed fixture references and preserves a result that survives client disconnect and runtime session turnover. The original prompt invocation stays compatible.

## Boundaries & constraints

Use one synthetic World with one denial and a pinned alert snapshot. The only supported job is a read-only comparison of the fixture event ID and World revision. No user-selected target, operation, URL, command, SDK method, or runner plug-in. Decisions never authorize checks. Deploying to AWS is a later operational step. Do not commit changes.

## I/O & edge-case matrix

| Input | Result |
| --- | --- |
| Repeated UUID start, including concurrent delivery | At most one inference, stable case state |
| Missing or malformed model answer or failed inference | Recorded open question or bounded pending reservation until expiry |
| Stale digest, missing decision, expired unapproved decision | No approval accepted |
| Retry of accepted digest after expiry | Same approval version |
| Match, unrelated receipt, absent/inaccessible evidence | Matched, no match within coverage, or evidence gap |
| Duplicate queue delivery | Same result version and evidence linkage |
| Fresh runtime session | Same durable case, identifiers, citations, prediction and outcome |

</frozen-after-approval>

## Code map

- AttackYourself/app/AdversaryAgent/main.ts owns the existing AgentCore request schema and streaming entry point. Add typed dispatch ahead of the cached conversational agent.
- AttackYourself/agentcore/cdk/bin/investigation.ts registers independent stacks. Model scoped grants and conditional writes after lib/stack-description-stack.ts.
- AttackYourself/packages/investigation/ tests already use Node's test runner. Keep portable integration tests independent of credentials.
- AttackYourself/agentcore/.llm-context/agentcore.ts defines runtime envVars and additionalPolicies. Bind real outputs after the stack exists and document a reproducible binding step.

## Tasks & acceptance

- [x] Implement the fixed evidence/decision contract, immutable journal and one bounded Bedrock call in the agent package. Keep all modules the packaged runtime needs inside its deployable source.
- [x] Add the IAM-signed approval route, versioned fixtures, approval-only S3 notification, SQS queue, DLQ, alarm and hosted receipt comparison Lambda to the investigation CDK app. Restrict principals, object keys, roles and outputs independently.
- [x] Cover duplicate starts/approvals/results, approval expiry, invalid citations, model failure, evidence gaps, sources and IAM policy boundaries with focused tests.
- [x] Document packaging, binding the real stack outputs, deployment sequence and signed smoke inputs including disconnect/resume. Report deployment-dependent gaps.

Given a configured fixture, when a reviewer approves the validated proposal and disconnects, then the worker records the observation without another client call. Given a new agent session and the same UUID, when resuming, then the case returns exact prediction, disposition, evidence versions, approval and result identity. Given an existing prompt-only request, when invoked, then it retains the original streaming interface.

## Design notes

Use the same pure validation and journal contract at the runtime and checker boundaries. Keep model data distinct from canonical evidence claims. Reject unknown fields in typed investigation operations. Limit evidence reads to server-side keys and bound model calls and output. Conditional journal writes, version pins and retained failure messages make retries inspectable.

## Implementation notes

The independent demo stack publishes the two synthetic fixture objects and returns their version IDs. The output binding tool renders the runtime configuration once real outputs exist. The signed approval route uses a regional IAM-authorized API Gateway REST API and is restricted to the configured same-account reviewer role. The investigator returns a reason code, disposition, citation, prediction and the selected premises for that prediction. The controller validates those fields and renders their explanation.


## Plan change log

The acceptance review identified an additional trust boundary between the authenticated HTTP route and direct Lambda invocation. Require an independently verifiable signature over the decision digest. The decision already binds the case, opening version and approved comparison. The reviewer role signs and the handler verifies before accepting the decision.


## Review triage log

| Finding | Disposition | Verification |
| --- | --- | --- |
| High · Proxy event fields alone cannot establish reviewer identity for a direct Lambda invocation | Fix with reviewer-only signing permission and verification of the signed decision digest in the handler. | Check a forged identity and invalid signature along with a valid signed request. |
| Medium · Prior queue deliveries can exhaust the evidence budget before the first source read | Count actual evidence reads independently. | Check recovery after an initial transient source failure at a high queue delivery count. |
| Medium · A fixed rationale for each disposition loses the basis for the specific prediction | Preserve a bounded model-selected justification for its prediction while keeping the factual disposition deterministic. | Check contrasting explanations and reject unsupported evidence claims. |
| Low · Duplicate logs may describe the redelivery invocation or current configuration as the original result | Log frozen citations and distinguish writer from delivery invocation. | Check duplicate and replay attribution. |


## Verification

The agent and CDK packages passed clean installs and builds. The investigation suite passed 101 tests, the agent passed 25 tests, and CDK passed eight tests. AgentCore CLI 0.31.2 validated the config, validated a sample bound config and packaged the agent ZIP. Lookup-free synthesis built the checker asset. A loopback smoke ran the unpacked agent and bundled checker with local S3, Bedrock and KMS stand-ins, shut down the agent process before approval, delivered the approval twice, and resumed from a new process. It rejected a signature from a different case, verified a real P-256 signature over this case, and observed one model call, one approval version and one retained result version. All four review findings have regression coverage. IAM enforcement, model behavior and delivery on AWS await the authorized deployment.


Run npm ci and npm run build in both Node packages, plus CDK npm test and local synth for the new stack. Run the investigation package test suite and the agent's World tests. Validate AgentCore JSON if changed. Independently exercise the complete case flow with deterministic local fixtures. A live AWS smoke requires a deployment, reviewer role and observed receipts.

## Live verification on 2026-12-06

In account `610034861450`, Region `ap-southeast-2`, `HostedInvestigationDemo` reached `CREATE_COMPLETE` and the existing AgentCore runtime served version 12 on its `DEFAULT` endpoint. The build started from commit `14a7240`. Two follow-up changes were required. The CDK runtime ZIP now bundles its S3 client, and Bedrock receives a closed JSON response schema. Version 9 failed during startup and rolled back. Version 11 preserved an invalid model reply as an open question in case `ef1e107f-c124-4afa-ace1-bf36a4d59c23`.

In case `25576ac2-3d5a-4b73-9235-ce16a5119d8b`, the model predicted a match. The reviewer signed the decision. The checker found synthetic receipt `demo-alert-001` and recorded the result 2.190 seconds after approval. The operator observed the result in S3 before resuming in a fresh runtime session. Repeat approval and resume returned the original versions. The journal had one version each for the opening, decision, approval and result.

| Receipt | Value |
| --- | --- |
| Journal and case prefix | `s3://hostedinvestigationdemo-journalae8c44b2-3h2z89wr5bsz/cases/25576ac2-3d5a-4b73-9235-ce16a5119d8b/` |
| Approval version | `CQ9dUecPCidyCysALdIOLo9j4FoctUuS` |
| Result version | `iyuMDe25mB.TLwMG927HfY3lQny4Ecn5` |
| Checker Lambda invocation | `d17a8624-92c8-5305-9ee6-e5aba1f30081` |

The operator identity outside the reviewer role received `AccessDenied` from KMS and HTTP 403 from the approval API. The checker log recorded the result version and invocation ID. The failure queue reported zero visible and in-flight messages, and its alarm was `OK`. The ordinary prompt interface streamed successfully. A separate prompt returned the static simulation description, and the gateway Lambda logged one invocation during that request.
