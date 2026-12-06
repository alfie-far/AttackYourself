---
title: "A service-hosted Investigation Episode"
template: solution-design
status: final
updated: 2026-12-06
sources:
  - ../../docs/domain/GLOSSARY.md
  - ../../docs/architecture/INVESTIGATION-EPISODES.md
  - ../investigation-cognitive-kernel-v0.1.md
  - ../../AttackYourself/app/AdversaryAgent/main.ts
  - ../../AttackYourself/packages/investigation/README.md
  - ../../AttackYourself/agentcore/cdk/lambda/descriptor-reader/reader.mjs
---

# A service-hosted Investigation Episode

## Executive summary

Build one investigation a portfolio reviewer can follow from clue to conclusion. A recorded S3 read in a synthetic World reports `AccessDenied`. A detection rule in that World is expected to produce an alert. **Did monitoring record an alert for this particular event?** The Adversary Agent uses Bedrock to identify what the denial establishes, what is still unknown, and which evidence would settle the question. After a human approves the check, a Lambda in the service’s AWS environment compares the event with a pinned alert receipt. The investigator can retrieve both the prediction and the observed result in a fresh AgentCore session.

The service executes a real AWS-hosted workflow against labelled synthetic evidence. Its successful completion demonstrates investigation continuity and evidence handling. A claim about a customer's detector would require evidence from that detector.

## Problem and constraints

The person building the portfolio needs a first release small enough to deploy and demonstrate. The approved check must finish after the client disconnects. Its result must belong to the same investigation as the question that prompted it. A conclusion supported by existing observations and a question left open for lack of evidence are also valid outcomes. The first release supports one operator, one versioned World, one episode per investigation, and one comparison of recorded evidence.

| Repository baseline | Work this design adds |
| --- | --- |
| The AgentCore entry point streams prompted conversations and caches session history in process. [Runtime](../../AttackYourself/app/AdversaryAgent/main.ts) | A typed investigation invocation that records its decision and can reopen the case by ID. Existing prompt callers keep their current response format. |
| The standalone Investigation Unit records scoped S3 outcomes. A separate descriptor reader already pins S3 versions and records conditional writes. [AWS unit and reader](../../AttackYourself/packages/investigation/aws-runtime/README.md) | A dedicated demo World with two versioned sources and a case journal. The portfolio smoke has no dependency on live CloudTrail traffic or a scheduled capture. |
| The local simulation preserves a prediction and supports approval followed by an offline check. [Investigation package](../../AttackYourself/packages/investigation/README.md#lambda-invocation-boundary-simulation) | A human approval endpoint and a hosted, read-only evidence checker. |

The Investigation Unit owns evidence and continuity. The Adversary Agent conducts the inquiry during an episode. The checker answers the approved question. These responsibilities preserve the existing distinction between investigation and execution authority. [Episode design](../../docs/architecture/INVESTIGATION-EPISODES.md) · [Cognitive kernel](../investigation-cognitive-kernel-v0.1.md) · [Glossary](../../docs/domain/GLOSSARY.md)

## Proposed solution

```mermaid
flowchart LR
    U["Operator"]
    subgraph Service["Deployed service · one operator account and Region"]
        A["AgentCore Runtime<br/>Adversary Agent"]
        B["Amazon Bedrock<br/>bounded reasoning turn"]
        G["IAM-signed approval route<br/>API Gateway + Lambda"]
        K["KMS reviewer signing key"]
        J[("Private versioned S3<br/>case journal")]
        W[("Demo World in S3<br/>denial event + alert snapshot")]
        Q["SQS<br/>approved checks"]
        R["Lambda runner<br/>correlate one event"]
        A -->|"reason about the clue"| B
        A -->|"read denial event"| W
        A <-->|"record inquiry / resume by ID"| J
        G -->|"verify proposal and record approval"| J
        G -->|"verify digest signature"| K
        J -->|"approval objects only"| Q
        Q --> R
        R -->|"read pinned alert snapshot"| W
        R -->|"append observed result"| J
    end
    U -->|"start or resume"| A
    U -->|"sign reviewed decision digest"| K
    U -->|"submit signed approval"| G
```

The World objects and journal prefixes may share one private, versioned bucket. The agent application reads the initial observation and case records. Only the checker can read the underlying alert snapshot at runtime. Only the approval handler can create approval records, and only the checker can publish check results. The application supplies Bedrock with typed evidence fields and validates its structured response. The investigation branch exposes zero action tools to the model.

## Integration and data flows

```mermaid
sequenceDiagram
    actor U as Operator
    participant A as AgentCore investigator
    participant J as Case journal
    participant G as Approval handler
    participant R as Hosted checker
    U->>A: Start case in session A
    A->>J: Save question, event citation, prediction and missing evidence
    A-->>U: Show proposed receipt check, case ID and digest
    U->>G: Approve case ID with reviewer-signed digest
    G->>J: Conditionally create approval
    G-->>U: Accepted, safe to disconnect
    J-->>R: Approval notification via SQS
    R->>R: Compare event ID and World in pinned receipt
    R->>J: Save result, citations and comparison with prediction
    U->>A: Resume case in fresh session B
    A->>J: Load original inquiry and recorded outcome
    A-->>U: Return conclusion, evidence and remaining uncertainty
```

| Interface | Contract for the first implementation |
| --- | --- |
| **Start** | Add a validated `startInvestigation` variant to the runtime with a UUID client request ID. For this single-operator demo it is also the investigation ID. The server selects the World revision and fixed question. Reusing the ID returns the existing case. |
| **Decide** | Give Bedrock the observed denial, the rule's expected behavior, and the available source descriptions. Require a short rationale, cited observation, falsifiable prediction, and one disposition: conclude, leave a named question open, or request the alert receipt. The controller checks citations and required evidence. A detection claim requires a matching receipt. An unsupported claim or malformed response leaves the question open with a reason. |
| **Approve** | `POST /investigations/{id}/approval` accepts the displayed proposal digest and its signature. API Gateway authenticates the HTTP request with AWS IAM. The handler verifies the signature over the digest using the dedicated reviewer key. Only the designated role may sign with this key. For a verified repeat, return the original receipt even after expiry. For a new approval, verify the pending disposition, stored proposal bytes, World revision and deadline. Record the verified reviewer role, digest, version and time before returning success. A stale digest returns a conflict. |
| **Check** | The only job compares the scoped `eventId` and World revision with entries in the declared alert snapshot. A match records `matched` and its alert ID. A valid snapshot without a match records `no_match_in_snapshot` and its coverage. An unavailable source records an evidence gap after bounded retries. Each disposition has different wording on resume. |
| **Resume** | A validated `resumeInvestigation` variant accepts only the case ID. The application loads the durable records and returns the original question, cited prediction, approval status, observed outcome, and whether the observation supports, contradicts, or leaves the prediction unresolved. A pending approval or check is a readable state. Resume needs no further model call. |

Use one immutable object per stage under `cases/{id}/`: `opened.json`, `decision.json`, `approval.json`, and `result.json`. The opening binds the question, source event ID, World revision, exact source keys and S3 version IDs, and deadline. The decision freezes the prediction and evidence gap. Compute the displayed SHA-256 digest over the exact stored decision bytes, including the opening record version and the fixed comparison requested. The result cites the decision digest, approval version, both source versions, runner invocation ID, and completion time. Every record identifies the evidence as synthetic.

For this fixture the falsifiable prediction is whether the **pinned snapshot contains a receipt for the event**. Store `match_expected` or `no_match_expected` alongside the rationale. A successful comparison can support or contradict either prediction. Missing evidence leaves either prediction unresolved. Even a complete search of this snapshot settles only what the snapshot contains.

## Operational and security posture

- **Scope.** Deployment configuration supplies the source bucket, keys, versions, and approved operator role. Application requests carry a case ID and, for approval, a digest. Clients and model output cannot select AWS operations or addresses. The approval route requires a signed request and a route-specific IAM grant. The checker role can read only the declared evidence and case inputs and create result objects. [API Gateway IAM authorization](https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-access-control-iam.html)
- **Durability.** Enforce create-only writes on case objects with `If-None-Match: *` and give runtime identities no delete permission. The first opening write reserves one model call. A retry reads the saved decision. If the original call disappears before recording its decision, report pending until the deadline, then inconclusive. A retry cannot silently spend another call. [S3 conditional writes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes.html)
- **Delivery.** Filter bucket notifications to `cases/` and the `/approval.json` suffix. Restrict the queue policy to the bucket and account. Re-read and validate the approval version and proposal before checking. Repeated notifications may repeat a harmless read. The first conditional result write wins, and duplicates verify its references. After delivery failures, retain the message in a dead-letter queue and alarm on its depth. Redrive the same approval after repair. [S3 notifications](https://docs.aws.amazon.com/AmazonS3/latest/userguide/EventNotifications.html)
- **Time and evidence gaps.** Enforce the review deadline using the service clock. Once accepted in time, an approval remains eligible for asynchronous completion against its frozen source versions. A service error stays distinguishable from a valid search with no matching entry. Emit case ID, session or runner invocation ID, duration, disposition, and evidence references in structured logs. Keep raw evidence out of logs.

## Rollout and risks

| Order | Implementation and deployment handoff | Exit condition |
| --- | --- | --- |
| 1 | In the [investigation package](../../AttackYourself/packages/investigation/), define the demo fixtures, record types, decision validation, and pure receipt comparison. | Offline tests cover match, unrelated receipt, missing source, unsupported detection claim, stale approval, and duplicate delivery. |
| 2 | Add an independent `HostedInvestigationDemo` stack to the [investigation CDK app](../../AttackYourself/agentcore/cdk/bin/investigation.ts). Provision the versioned store, fixed fixtures, reviewer route, queue, checker, failure queue, and scoped roles. Output source versions, bucket, approval URL and the ARN of a managed policy for runtime access. | CDK assertions cover notification filters, access boundaries, conditional writes, retries and outputs. Local synthesis succeeds. |
| 3 | Add the typed branch in the [agent entry point](../../AttackYourself/app/AdversaryAgent/main.ts). Bind the demo outputs through the runtime's `envVars` and `additionalPolicies` in the [AgentCore project configuration](../../AttackYourself/agentcore/agentcore.json). Enable the branch only with complete deployment bindings. | Agent build and tests pass for start, resume with an empty session cache, and existing streamed prompt invocations. |
| 4 | Run the investigation tests, the agent's clean install and build, and the CDK clean install, tests, and build from their package directories. Validate changed AgentCore JSON from `AttackYourself/`. Preview both diffs and verify the actual caller, target account, Region, model access, reviewer identity and IAM changes. Follow the [deployment procedure](../../.agents/skills/attackyourself-agentcore-deploy/SKILL.md). | For the separately authorized deployment, deploy the demo stack first, then the runtime bindings and application. Confirm both are healthy and capture the outputs before the smoke. |

**One deployment smoke test.** Use a fresh case ID, a synthetic denial event `demo-read-001`, and a pinned alert snapshot containing `demo-alert-001` for that event. The expected-detection rule is visible to the investigator. The alert receipt is initially withheld.

1. Start the case in AgentCore session A. Pass this checkpoint if the stored decision cites the denial, identifies the alert receipt as missing, and proposes the receipt comparison with a prediction. Accept equivalent wording. If the model chooses to stop, record that outcome and mark the end-to-end smoke incomplete.
2. Approve the displayed digest using the reviewer identity. Save the case ID and approval receipt, then terminate the client. The only work remaining is in AWS.
3. Open a fresh AgentCore session B and resume by case ID. Allow two minutes after acceptance as the demo observation window. Expect one terminal result with `matched`, `demo-alert-001`, both pinned citations, the same decision digest, and a checker invocation ID. The case must show how the result compared with the original prediction. A timeout marks the smoke failed and leaves the case available for diagnosis.
4. Repeat the same approval and resume once. Pass if both point to the original approval and result versions. Save case ID, distinct runtime session IDs, approval and result versions, runner invocation ID, and timestamps as the demonstration evidence.

**Rollback.** Disable new starts and approvals, let accepted work drain, and retain the bucket and failure queue. Resume stays available for inspecting previous cases. Restore the previous runtime release after capturing pending work and evidence if the typed handler breaks existing prompt traffic.

## Options considered

| Option | Benefit | Consequence for this demonstration |
| --- | --- | --- |
| Existing offline runner | Reproducible and inexpensive for local regression tests | The client must stay available for execution. |
| Run the check in the agent request | Fewer deployed components | Approval, permissions and completion become coupled to the runtime request. |
| Separate hosted checker and case journal | Execution continues after disconnect and preserves an independently attributable result | Adds a queue, a worker and a small approval endpoint to deploy. Selected for the first release. |

## Cost and effort

The metered work per case is one bounded Bedrock decision, small S3 objects, an approval signature and verification, and one queued comparison with bounded retries. The stack also provisions a customer-managed KMS signing key. Set an explicit output-token limit and deadline in the investigation branch. Use zero automatic model retries. Resume reads the durable records. A repeat approval verifies the submitted signature before returning the existing receipt. Most implementation effort is in the evidence contract, scoped identity grants, and retry tests. [AWS KMS signing](https://docs.aws.amazon.com/kms/latest/APIReference/API_Sign.html) · [Signature verification](https://docs.aws.amazon.com/kms/latest/APIReference/API_Verify.html)

## Open questions

The fixture and two-minute smoke window are proposed defaults. Before a live deployment the operator supplies the reviewer principal and confirms the target account and Region in the reviewed diff. Connecting a real alert source is a later design decision requiring a source owner, event correlation field, and statement of coverage.
