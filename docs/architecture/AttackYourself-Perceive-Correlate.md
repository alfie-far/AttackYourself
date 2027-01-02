# AttackYourself | Perceive, Correlate and the handoff to Investigate

**Project record · 27 December 2026 · Sydney**

[Start here](#start-here) · [Decisions](#decisions-and-open-choices) · [Observation v0.1](./observation/v0.1/README.md) · [Memory](#how-the-investigator-uses-memory) · [AWS baseline](#sydney-deployment-record) · [Acceptance](#evidence-required-before-we-call-it-ready) · [Next session](#next-session)

## Start here

**28 December isolated AWS trial.** The [lab runbook](../../ops/publisher_lab/README.md)
covers a separate publisher, storage, consumer and typed runtime. A new read-only
check matched the existing publisher to its expected role and destination,
one inline grant and no attached policies. Only the replica is a test subject.
A pre-start shadow invocation established both v1 assessments. A fresh process
retrieved the versioned checkpoint, verified the approval pin and found zero
dispatches. The scheduled window runs from 16:00 AEDT on 28 December to 16:00
AEDT on 29 December. Operational acceptance remains open.

**28 December local proof.** [The publisher assessment](../../correlate/README.md)
now compares scoped configuration against independent approval. Its two questions
separate the publisher’s role binding, destination and identity-policy grants from
the approved role’s trust document. The [offline rehearsal](../../correlate/README.md#reproduce-the-offline-day)
uses synthetic time. The [trial runbook](../../correlate/README.md#runbook-for-a-separate-authorised-lab-trial)
identifies the live evidence still required for operational acceptance.

**27 December design.** [Correlate v0.1](./correlation/v0.1/README.md) introduces
Assessment, Dependency, Correlation decision and Investigation mandate together.
The example uses a local dependency index. It does not consume the live feed.

**27 December implementation.** [Perceive](../../perceive/README.md) now has
v0.1 producers for versioned inventories, observed stack history, regional
CloudFormation notifications and CloudTrail management writes. The journal
feeds two deterministic readers. This addresses observation and replay. The
assessment, case and investigation stages below are separate acceptance tests.

**Our standing question** — When should a security owner revisit a conclusion they previously trusted?

**Perceive → Correlate → Investigate → Validate → Respond → Learn → Perceive**

The [field notes](./AttackYourself-Field-Notes.md#the-six-stage-loop) illustrate the agentic security operating model. Security cognition sits at its centre. Knowledge gives observations meaning. Context fixes the subject and time. Memory recalls earlier work. Evidence supports or challenges a claim. Policy and governance determine what the system may do.

**26 December design decision.** Reconnaissance uses [Observation Contract v0.1](./observation/v0.1/README.md). Its schema and local examples cover snapshots and events. The 27 December replay verified two readers on pinned CloudFormation evidence with the investigator offline. The deployed publisher and its `environment.json` v1 format are unchanged.

**Current milestone.** After the operator disconnects, two consumers can use the same versioned observations. A deterministic rule can connect a material change to an earlier assessment and decide whether to open one bounded AgentCore investigation. A reviewer can reconstruct the decision from its inputs and retrieve the outcome in a fresh session without another inference.

**Status on 25 December.** The hourly collector and versioned S3 history are live. The correlation experiment runs on demand. Automated handoff of real observations to the investigator remains unfinished. The full milestone ends at a durable outcome ready for Validate. Broader discovery, autonomous engineering, active response and automated learning stay outside this milestone.

## Decisions and open choices

The observation contract and the memory responsibilities below are accepted design choices. The [deployment record](#sydney-deployment-record) reports the last AWS inspection. Other service choices, budgets and activation thresholds remain open.

| Topic | Direction | What to revisit |
|---|---|---|
| 1 · Planning | Start each planning session with what is deployed, what runs on demand, what exists only in code and what is missing. | Record the date, Region, code revision and evidence for any status change. |
| 2 · Perceive | **Reconnaissance** preserves the same core fields across sources. A versioned detail profile carries specialist meaning. | Prove the contract on pinned stack inventories and events, including incomplete captures. |
| 3 · Correlate | Centre the analysis on critical resources and the assumptions behind existing conclusions. | Prove that a meaningful change triggers reassessment while an unrelated edit does not. |
| 4 · Investigate | Use an explicit, bounded workflow first. The existing count reader is a connectivity experiment. | Choose orchestration according to branching, recovery and review needs. |
| 5 · Security cognition | Use versioned S3 evidence, a case journal and dependency index, DynamoDB checkpoints and optional AgentCore Memory for recall. | Evaluate episodic recall against `NoMemory` before enabling it. |
| 6 · Readiness | Use one repeatable demonstration for engineering acceptance, lectures and community updates. | Keep measured behaviour separate from proposals. |
| 7 · Focus | Finish the path through the handoff to Investigate. | Defer features that do not improve that path or its verification. |

## How the first three stages fit together

### Perceive owns Reconnaissance

**Reconnaissance** collects defensive observations from authorised sources. The existing CloudFormation publisher supplies the first inventory input. A community adapter should be able to supply new evidence without knowing which investigations will eventually consume it.

> An observation is an immutable, time-bound, attributable record of something a source reported about one or more identifiable entities, within a known scope and subject to known limitations.

The [shared fields](./observation/v0.1/README.md#what-producers-supply) let a general reader connect records using the World revision and entity references. A specialist reads `detail.schema` and `detail.data` and can verify them against the pinned source. Classifications, correlations, inferences and conclusions live in their own records. A new rule can reinterpret yesterday's evidence without rewriting it.

| Planned source | Question it can help answer |
|---|---|
| [AWS Config](https://docs.aws.amazon.com/config/latest/developerguide/config-concepts.html) | What configuration or relationship was recorded for this supported resource at a given time? |
| [AWS CloudTrail](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-events.html) | Which principal and action did the service record? Check whether the relevant event category and resource were covered. |
| [API Gateway access logs](https://docs.aws.amazon.com/apigateway/latest/developerguide/set-up-logging.html), optional | Which requests and outcomes were logged at the API boundary? |
| [AWS WAF logs](https://docs.aws.amazon.com/waf/latest/developerguide/logging.html), optional | Which web requests did a rule match and what action was recorded? |

The [three-source exercise](./observation/v0.1/README.md#run-the-three-source-check) uses synthetic CloudFormation, CloudTrail and Config records. Config, API Gateway and WAF remain proposals.

### Correlate connects changes to earlier conclusions

**Owner expectation.** Tell me when a conclusion I rely on deserves another look, explain why and preserve the evidence behind the earlier decision.

Use a critical resource as the point of reference. Track how workloads, principals, policies and controls relate to it over time. Separately record which specific facts, assumptions and source coverage each conclusion depends on. An ontology can give these relationships shared meaning. The choice of storage engine remains open.

For example, a previous assessment found that a reporting workload had read-only access to a particular bucket. A recorded change to its role prompts a check of the relevant dependencies. A description-only edit can be dismissed if the assessment did not use it. A change to a relied-upon policy can mark the assessment **due for review**. Whether write access actually became possible remains a separate question. Keep the original assessment and link any successor to it.

Three graphs answer different questions. An **environmental graph** connects resources, principals and controls. An **evidence graph** connects a conclusion to its premises and observations. An **execution graph** describes which step can follow another during an investigation. LangGraph addresses the third. A graph database is optional for this first milestone.

**First decision rule.** Continue relying on a conclusion while its premises
remain supported and coverage is adequate for that question. A potentially
relevant change puts reliance in doubt. Record which premise is affected and
what evidence would settle it. If a standing question has no assessment, a
matching discovery rule can propose a first investigation.

The [local exercise](./correlation/v0.1/example.py) demonstrates selective
review, evidence gaps, replay and initial assessment proposals. A live trigger
still needs a verified identity binding, a comparison of the relevant facts
and an independent admission decision.

### Investigate follows a bounded workflow

Start with explicit steps. Verify the mandate and budget, load the prior conclusion and pinned evidence, assess the changed premise, allow a scoped follow-up when warranted, then record the proposed judgement, citations, gaps and stopping reason for Validate. Keep the workflow checkpoint separate from the evidence journal.

The repository uses [Strands for the prompt route](https://github.com/alfie-far/AttackYourself/blob/2a4b7b7dcef1516bd0c8de1c9ec3047280b66d5a/AttackYourself/app/AdversaryAgent/main.ts#L50-L98) and [direct Bedrock Converse for the typed synthetic investigation](https://github.com/alfie-far/AttackYourself/blob/2a4b7b7dcef1516bd0c8de1c9ec3047280b66d5a/AttackYourself/app/AdversaryAgent/hosted/runtime.ts#L9-L55). The current count reader remains a connectivity experiment.

**Proposed workflow choice.** Begin with a small TypeScript state machine in [AgentCore Runtime](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agents-tools-runtime.html) and durable case records. Evaluate [LangGraph](https://docs.langchain.com/oss/javascript/langgraph/overview) if conditional branches, repeated evidence requests or interruptions become difficult to manage. [LangChain](https://docs.langchain.com/oss/javascript/langchain/overview) offers higher-level agent and tool abstractions. [Step Functions](https://docs.aws.amazon.com/step-functions/latest/dg/welcome.html) is an option for coordination across AWS services. Choose one owner for each transition and retry.

## How the investigator uses memory

**Accepted design · 26 December 2026.** A previous assessment tells us what we concluded under particular conditions. A later investigation must establish whether those conditions still hold. Start with explicit history and `NoMemory`. AgentCore Memory is the choice for an optional episodic recall trial. This decision leaves the running configuration unchanged.

| Question | Selected source | How it is used |
|---|---|---|
| What did we observe then? | Versioned S3 evidence with source identity, capture time, scope and coverage | Read the cited version. If it cannot be retrieved, record the gap. |
| What did we conclude, and why? | The case journal and an index of conclusions and dependencies | Find affected assessments by resource, fact or control. Preserve the original and link any revision. |
| Where did this investigation stop? | A durable checkpoint in DynamoDB | Resume the same case with its budget, deadline and completed operations intact. |
| Have we seen a similar situation? | Optional AgentCore Memory behind the recall interface | Suggest earlier cases and useful lines of inquiry. Verify cited evidence and current applicability independently. |
| What may the investigator do? | Current policy, IAM controls and any required independent approval | Check at the time of the action. Historical approval cannot authorise new work. |

### What the repository already gives us

The [memory interface](https://github.com/alfie-far/AttackYourself/blob/b8001e2c7121a84cf1e31f47a3bf745734d87fc8/AttackYourself/packages/investigation/src/memory.mjs#L1-L8) defaults to `NoMemory`, which returns an empty list. The [episode controller](https://github.com/alfie-far/AttackYourself/blob/b8001e2c7121a84cf1e31f47a3bf745734d87fc8/AttackYourself/packages/investigation/src/episode.mjs#L37-L90) calls `recall()` under a deadline, checks the returned scope and records context separately from observations. This is an extension point in the investigation package. The [AgentCore project configuration](https://github.com/alfie-far/AttackYourself/blob/b8001e2c7121a84cf1e31f47a3bf745734d87fc8/AttackYourself/agentcore/agentcore.json#L10-L22) declares no memories. The [cognition design](https://github.com/alfie-far/AttackYourself/blob/b8001e2c7121a84cf1e31f47a3bf745734d87fc8/docs/architecture/AGENTIC-COGNITION.md#L54-L65) already distinguishes working, episodic, semantic and procedural memory.

The existing controller treats a failed recall as **inconclusive**. An explicitly selected no-memory run is different from a failed lookup. Keep that distinction visible if the hosted workflow adopts this interface.

### Proposed memory evaluation

1. **Start with explicit history.** Given a resource and an earlier assessment ID, retrieve the exact journal entry, evidence versions and dependencies. This is enough to ask which conclusion is due for review. It must work without semantic search.
2. **Trial optional episodic recall.** Use [AgentCore Memory](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/episodic-memory-strategy.html) to suggest a similar closed case. A prior rollback might suggest checking the deployment outcome. Only the new case’s evidence can establish that a rollback occurred this time.
3. **Govern retrieval.** Restrict reads to the authorised environment and subject. Apply access checks independently of [memory namespaces](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/memory-organization.html). Store only approved summaries with source references, age and retention rules. Mark superseded conclusions. Keep raw logs and secrets out of recall.
4. **Test usefulness.** Compare the same held-out cases with recall off and on. Include a stale conclusion, a similar case from another scope, an unavailable memory service and a missing source. Measure unsupported claims, missed contradictions, unnecessary reads, cost and time. Retain recall only if it improves decisions within the agreed budget and respects isolation.

[AgentCore observability](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/observability.html) is a candidate for tracing runtime behaviour and latency. Link traces to case and decision IDs. Use the journal to explain what was decided, including any uncertainty.

## Sydney deployment record

**25 December 2026, 4.32 pm AEDT · ap-southeast-2.** The read-only check found the hourly rule enabled and **523 distinct S3 versions across 523 consecutive hourly slots**, from 3 December at 10.16 pm to 25 December at 4.15 pm. The collector’s deployment hash still matched the package examined on 23 December. Its stack had one Lambda and no asynchronous destination. The AgentCore `DEFAULT` endpoint served version 12 in `READY` state. The account’s Sydney AgentCore Memory listing was empty. The separate `InvestigationUnit` stack was absent.

The table preserves the [23 December code baseline](https://github.com/alfie-far/AttackYourself/commit/2a4b7b7dcef1516bd0c8de1c9ec3047280b66d5a) and the findings from that inspection. The memory review above uses [the 25 December revision](https://github.com/alfie-far/AttackYourself/commit/b8001e2c7121a84cf1e31f47a3bf745734d87fc8). Newer source on GitHub does not establish what is running in AWS.

**Keep the observer and the subject separate.** `StackDescription` owns the hourly collector. In this deployment it observes the CloudFormation stack hosting the AgentCore runtime. The agent needs a separate path to receive observations.

| Part | AWS and code | What we can defend |
|---|---|---|
| Perceive | An EventBridge scheduled rule invokes a Node.js Lambda. Its role permits listing the selected stack, writing one S3 key and logging. [CDK wiring](https://github.com/alfie-far/AttackYourself/blob/2a4b7b7dcef1516bd0c8de1c9ec3047280b66d5a/AttackYourself/agentcore/cdk/lib/stack-description-stack.ts#L15-L44) · [Collector](https://github.com/alfie-far/AttackYourself/blob/2a4b7b7dcef1516bd0c8de1c9ec3047280b66d5a/AttackYourself/packages/investigation/stack-description/refresh.mjs#L17-L55) | Live hourly polling. CloudFormation supplies direct resource summaries. The collector maps stable named Lambda functions and S3 buckets. Manual resources elsewhere, nested contents, IAM policy details and control effectiveness remain outside this view. |
| Evidence | The publisher writes `environment.json` under the stack name and UUID. S3 Versioning preserves each write. [Publisher at the review revision](https://github.com/alfie-far/AttackYourself/blob/2a4b7b7dcef1516bd0c8de1c9ec3047280b66d5a/AttackYourself/packages/investigation/stack-description/index.mjs#L10-L21) | Live. The version listing covered 467 consecutive hourly slots through 8.15 am AEDT on 23 December. We retrieved samples by ID. `schemaVersion` identifies the JSON format. The S3 version ID identifies a capture. The capture time says when we looked. None of these proves a change occurred. |
| Correlate | [PR 21’s historical experiment](https://github.com/alfie-far/AttackYourself/blob/2a4b7b7dcef1516bd0c8de1c9ec3047280b66d5a/AttackYourself/packages/investigation/inventory-lab/history.py#L79-L105) combines two snapshots with CloudFormation stack events. [Experiment record](https://github.com/alfie-far/AttackYourself/blob/2a4b7b7dcef1516bd0c8de1c9ec3047280b66d5a/_bmad-output/plan-inventory-evidence.md#L77-L82) | A useful on-demand comparison with a deterministic baseline. The model experiment uses Bedrock Runtime directly. No deployed continuous correlator feeds this AgentCore runtime. |
| Optional count reader | [CDK conditional](https://github.com/alfie-far/AttackYourself/blob/2a4b7b7dcef1516bd0c8de1c9ec3047280b66d5a/AttackYourself/agentcore/cdk/lib/stack-description-stack.ts#L45-L93) · [Reader](https://github.com/alfie-far/AttackYourself/blob/2a4b7b7dcef1516bd0c8de1c9ec3047280b66d5a/AttackYourself/agentcore/cdk/lambda/descriptor-reader/reader.mjs#L98-L142) · [AgentCore call](https://github.com/alfie-far/AttackYourself/blob/2a4b7b7dcef1516bd0c8de1c9ec3047280b66d5a/AttackYourself/agentcore/cdk/lambda/descriptor-reader/index.mjs#L35-L43) | Implemented and tested locally. The deployed stack has no reader or Lambda success destination. The live publisher writes S3 but omits the version receipt that the reviewed code returns. Its deployment ZIP matched Lambda’s code hash. |
| Investigate | AgentCore `DEFAULT` served runtime v12. `HostedInvestigationDemo` has a versioned S3 journal, review API, KMS signing key, queue and checker. [Runtime contract](https://github.com/alfie-far/AttackYourself/blob/2a4b7b7dcef1516bd0c8de1c9ec3047280b66d5a/AttackYourself/app/AdversaryAgent/hosted/runtime.ts#L9-L55) · [Journal](https://github.com/alfie-far/AttackYourself/blob/2a4b7b7dcef1516bd0c8de1c9ec3047280b66d5a/AttackYourself/app/AdversaryAgent/hosted/journal.mjs#L44-L72) | The infrastructure exists. The checked-in start operation takes a request ID and uses configured synthetic evidence. The separate prompt route can answer a question. Neither defines a typed investigation of a real correlated observation. |
| Other reusable work | [InvestigationUnit CDK](https://github.com/alfie-far/AttackYourself/blob/2a4b7b7dcef1516bd0c8de1c9ec3047280b66d5a/AttackYourself/agentcore/cdk/lib/investigation-unit-stack.ts#L25-L76) · [Persistence](https://github.com/alfie-far/AttackYourself/blob/2a4b7b7dcef1516bd0c8de1c9ec3047280b66d5a/AttackYourself/packages/investigation/aws-runtime/store.mjs) · [Activation policy](https://github.com/alfie-far/AttackYourself/blob/2a4b7b7dcef1516bd0c8de1c9ec3047280b66d5a/AttackYourself/packages/investigation/src/activation.mjs#L4-L37) | The separate `InvestigationUnit` stack targets CloudTrail S3 read events for one role and bucket. It has queue, retry and DynamoDB patterns. It was absent in Sydney. The local activation controller keeps a process-local seen set. Reuse the ideas, with durable state for cloud execution. |

**Where to look in the AWS console.** In CloudFormation, open the `StackDescription` stack in the deployment Region. Compare its `ObservedStack` parameter with the stack hosting the investigator. Follow the EventBridge rule in **Resources** to the publisher Lambda. Use the `DescriptorBucket` and `DescriptorKey` outputs to find the document in S3 and open **Versions**. In Lambda, **Configuration → Destinations** is where the optional reader would be connected. In AgentCore, look for **AdversaryAgent** under runtimes. The **SimulationEnvironment** gateway target serves the existing simulation.

**The reader’s precise job.** It calculates the counts itself, sends that small projection and the source version through the ordinary prompt interface, then checks that the answer exactly matches. That can test transport and citation. It gives the investigator no unresolved security question. Enabling this reader alone would leave the milestone open.

## How to explain the first real question

**What happened to the AgentCore execution role during a stack deployment, and what does that let us say about an earlier assessment?**

1. **Perceive** records the inventory and the stack’s deployment history separately. Capture identities, timestamps and coverage. A role update is evidence of a recorded operation. A change to effective permissions would require different evidence.
2. **Correlate** joins observations for the same account, Region, stack UUID, resource identity and time window. Group events by operation when the source identifies it. Preserve uncertainty when identity or operation boundaries are ambiguous.
3. **Decide whether to investigate.** A versioned rule links a relevant change to a standing question or prior assessment. With complete evidence and no relevant change, record that decision and stop. With missing input, record a gap and arrange recovery. Where a material question remains, issue a bounded mandate.
4. **Investigate** uses the cited evidence to distinguish a completed operation, a rollback or an unresolved outcome. For example, ask whether an existing conclusion still has sufficient support and what authorised evidence could resolve the uncertainty. If a deterministic rule already answers the question, keep that answer and skip inference.

This separation is the key design decision. The observations remain useful when a different question, policy or model arrives. The agent can be offline without interrupting collection. For a walk-through, imagine an hourly capture with the same resource counts as the previous one. A deployment event shows that the runtime role was updated. The counts answer “How many?” The event answers “Was there a recorded update?” The question “Did access expand?” stays open without additional evidence.

## Proposed AWS design for this milestone

Keep the hourly cadence and the current stack selection. Direct stack inventory and stack events are two views of CloudFormation. They cannot corroborate independent claims about real-world access. They do let us prove the observation and handoff path without adding a second cloud domain.

| Step | AWS component and responsibility | What passes to the next step |
|---|---|---|
| 1. Capture | Extend the scheduled Lambda with two small adapters. Keep `ListStackResources`, add scoped `DescribeStackEvents` with pagination, overlap and event ID deduplication. Preserve the existing v1 document. Record role identity and status in the new evidence where needed. | Versioned, allowlisted S3 evidence per source. Use a stable capture ID for each scheduled window so retries cannot create a second logical capture. Keep event time, capture time, ingestion time and explicit coverage. Exclude raw resource properties and secrets. |
| 2. Publish | Write a small manifest to a dedicated S3 prefix after the source writes. It lists exact version IDs and any coverage gaps for that window. Send only manifest creation notifications to a standard SQS queue with a dead-letter queue. | One reference to a specific manifest version. No polling for “latest” during replay. The existing count reader stays optional. |
| 3. Correlate | A Lambda consumes the queue and reads the evidence by version. DynamoDB holds progress per scope, event IDs, decision records and outstanding work. Apply versioned rules. Distinguish a late correction from a duplicate and preserve the old decision. | A decision to stop, wait for evidence or start one case. Commit the decision and pending work together. Keep the reason and evidence references for all three. |
| 4. Hand off | A dispatcher Lambda processes newly admitted decisions from DynamoDB Streams and claims pending cases using conditional writes and calls `InvokeAgentRuntime`. Extend the typed handler with a proposed `startObservationInvestigation` operation. Check scope, evidence eligibility and budget before inference. | A stable case ID and a versioned mandate. The runtime resolves authorised evidence server-side. A caller cannot supply arbitrary bucket keys, tools or authority. |
| 5. Close and recover | Reuse the hosted journal pattern for opening, decision and outcome. Keep live records separate from synthetic fixtures. Reconcile missed manifests and pending claims on a schedule. Alert on stale captures, backlog, dead letters and cases without outcomes. | A result linked to supporting and conflicting evidence, unresolved gaps, policy version, actual cost where known and a stopping reason. A new session can retrieve it. |

**Why the queue helps.** The collector can finish when the agent is unavailable. A second consumer can replay the same S3 evidence independently. Two consumers sharing one queue would compete for messages. Add separate delivery for a second live subscriber if needed. SQS can redeliver. A stable case ID and a durable check inside the runtime must protect the paid operation even if the caller loses the response. Reconcile an ambiguous attempt before retrying it.

### Contracts for the handoff

| Contract | Minimum useful contents |
|---|---|
| [Observation v0.1](./observation/v0.1/README.md) · accepted | Shared fields, exact source reference and optional versioned detail. See the [JSON Schema](./observation/v0.1/observation.schema.json) and [conformance tests](./observation/v0.1/test_contract.py). |
| Correlation decision | Stable question and subject, interval, input observation IDs, rule version, decision, rationale and any superseded decision. Distinguish an unavailable source from a source that returned zero matches. |
| Investigation mandate and receipt | Stable case and decision IDs, question, scope, pinned evidence, permitted reads, model release policy, deadline and cost limits. Return the case ID, outcome, citations, remaining uncertainty and stop reason. |

Start from the [existing observation and mandate types](https://github.com/alfie-far/AttackYourself/blob/2a4b7b7dcef1516bd0c8de1c9ec3047280b66d5a/AttackYourself/packages/investigation/src/contracts.mjs#L6-L17), [labelling logic](https://github.com/alfie-far/AttackYourself/blob/2a4b7b7dcef1516bd0c8de1c9ec3047280b66d5a/AttackYourself/packages/investigation/src/labelling.mjs#L1-L36), [episode design](https://github.com/alfie-far/AttackYourself/blob/2a4b7b7dcef1516bd0c8de1c9ec3047280b66d5a/docs/architecture/INVESTIGATION-EPISODES.md#L49-L94) and [context package](https://github.com/alfie-far/AttackYourself/blob/2a4b7b7dcef1516bd0c8de1c9ec3047280b66d5a/_bmad-output/investigation-cognitive-kernel-v0.1.md#L74-L86). Preserve the [product’s evidence and authority boundaries](https://github.com/alfie-far/AttackYourself/blob/2a4b7b7dcef1516bd0c8de1c9ec3047280b66d5a/_bmad-output/narrative-continuous-investigation/narrative-continuous-investigation.md#L73-L81). The design document describes intent. Use the running services and replayable evidence to judge delivery.

## Evidence required before we call it ready

Use these checks for the future Codex goal and for the demonstration. The full end-to-end path remains unproven. A deployed resource is one piece of evidence. Completion requires the behaviour below.

- **Autonomy.** Disconnect the operator. Account for every expected interval across a 24-hour trial. A failed or partial capture must be visible, and a stale source must raise an alarm. Treat a clean trial as the first reliability baseline.
- **Reusability.** Run a deterministic inventory report and a correlation rule from the same pinned evidence with no second collection. Replaying the same evidence and rule yields the same decision without inference.
- **Selectivity.** A quiet window makes zero model calls. An authorised, relevant test change with an unresolved question produces one admitted case. Missing or truncated history yields an explicit gap. Test duplicate, reversed and late delivery.
- **Real integration.** Trace a scheduled AWS capture through manifest version, correlation decision, case ID, AgentCore invocation and journalled outcome. Retrieve it from a fresh session. A synthetic case or a count echoed by a model cannot pass this test.
- **Recovery and cost.** Demonstrate missed-notification recovery, queue retry, runtime timeout and lost acknowledgement. Show that duplicates cannot trigger a second paid investigation. An ambiguous outcome stays visible. Report volume, latency and spend against the agreed limits.
- **Audit and memory.** Reconstruct the previous conclusion, the dependency that changed and the new decision from pinned records. A stale recollection must never override current evidence.
- **Boundaries.** Reject cross-scope evidence and unsupported claims. Keep collection read-only on the subject. No active response, remediation or automatic expansion of permissions.

## How to teach and demonstrate this

Use the [field notes](./AttackYourself-Field-Notes.md) for the two-minute version. They pair the operating model and historical comparison with a proposed decision exercise.

**Opening question.** Two hourly inventories show exactly the same resources. Can we conclude nothing relevant happened?

**What happened in AWS.** On 6 December, the captures around 8.15 pm and 9.15 pm Sydney time both mapped one Lambda and zero S3 buckets. CloudFormation recorded an IAM role update and a rollback during that interval. The inventory omitted IAM role details. The recorded events establish that deployment activity occurred. They do not establish whether effective access expanded.

**Walk the audience through the loop.**

1. **Perceive.** Show the two observations and their coverage. Ask what the inventory can establish and what remains unknown.
2. **Correlate.** Add the deployment events. Connect the affected role to a previously assessed workload. Explain which premise may need review.
3. **Investigate.** Contrast a harmless description edit with a policy revision that the assessment depended on. Explain how prior cases could guide an authorised follow-up. A missing policy version leaves the access question unresolved.
4. **Validate, Respond and Learn.** Describe the downstream handoff. A reviewer checks the evidence and decides what action is justified. Any reusable lesson should carry its scope and limitations into future perception. These later stages remain part of the target model.

**Community update, grounded in the trial**

> I built an hourly AWS collector that keeps a versioned history of a CloudFormation stack’s Lambda functions and S3 buckets. Two snapshots an hour apart showed identical inventory. Between them, CloudFormation recorded an IAM role update and a rollback. The question I’m working on now is which past security conclusions deserve another look when the environment changes.

Use only sanitised evidence in a public talk or post. Keep account identifiers, physical names, raw logs, object keys and private links out of examples. The 6 December comparison was retrospective. Describe automatic reassessment as work in progress until its acceptance checks pass.

## Publisher assessment proof

The [scoped reader](../../correlate/scope.py) checks the full publisher stack
identity separately from the stack named in its inventory. Status events can
identify a potentially affected premise, but a status cannot show which policy
fields changed. Periodic reads cover the function, approved role, trust
document, separate inline policy resource and complete identity-policy listings.
The result describes grant shape only. Effective access and changes between
reads remain outside the assessment.

The [local writer](../../correlate/store.py) stores immutable inputs and
versioned conclusions with a reverse index. It keeps uncovered intervals
visible even after a fresh comparison settles current reliance. Explicit
resolution names the exact open set and links the successor. A later event
uses the successor’s dependencies. This single-writer design avoids a
distributed workflow for the local proof. Multiple writers would require
shared transactional revision, admission and recovery controls.

The [shadow consumer](../../correlate/shadow.py) verifies Perceive journal
items without changing the two existing readers. It continues checking the
approved subject when notifications are quiet. The separate, default-off
[typed investigation](../../correlate/investigate.py) is restricted to a
specific lab discrepancy between an observed additional grant and a pinned
temporary change proposal. The model can suggest which review to prioritise.
Code checks the cited evidence and parent operation independently. A note,
recommendation or deployment status cannot establish approval or human intent.

**Local evidence on 28 December.** A second process reopened the rehearsal’s
private history and reproduced the summary of 288 simulated slots, two missed
slots, one incomplete policy read and one simulated reservation. Recovery
after a timeout and lost reply took 11 simulated seconds. There were zero
real model calls in this rehearsal. The separate caller and handler contract
test used a mocked provider. Neither result establishes a deployed 24-hour run.

## First live decisions on 28 December

The scheduled 16:00 AEDT poll produced an independently retrieved inventory
version. At 16:05 a description-only edit retained both v1 assessments without
inference. At 16:10 the policy comparison matched the permissions dependency.
A confirming read supported a v2 conclusion that the grant now included a second
lab object outside the approved scope. Trust stayed at v1. Both changes matched
the original journal records and both reader projections. Two deliberately
withheld function receipts were recovered. At 16:15 the next scheduled
comparison explicitly used and retained writes v2 and trust v1. No additional
model attempt occurred. A separate reviewer replay reached the same result.

One authorised model attempt used 290 input and 172 output tokens. The
controller deliberately discarded the reply, then recovered an **inconclusive**
outcome from versioned storage. The elapsed time from dispatch to receipt was
5.91 seconds. The exact reason for rejection was not recorded. No proposal
was accepted and no second attempt was made. The revised assessment rests on
the scoped reads. The revised audit separates outcomes from checked
proposals. The new handler records bounded failure codes for future runs. The trial remains on
the originally pinned packages.

## Trial evidence to retrieve

The [trial source](https://github.com/alfie-far/AttackYourself/commit/933546cb0751a7b0aa85e0e3a67df81afa023efa)
has separate releases for the consumer, replica and typed runtime. The existing
Perceive journal and feed remain read-only for this consumer. Use the original
observation after each specialist lookup. The two application roles cannot
change the approval, and the replica cannot write to the case bucket.

Review the [audit output](../../ops/publisher_lab/audit.py) from a private copy.
Its response includes the previous and current conclusions, the affected
premises and evidence references, suggested owner review, outstanding work
and the first later decision. The live exercise deliberately delays a function
notice, repeats receipts locally and discards a successful investigation reply
before checking the durable result. A failed or missing result is a gap.

## Next session

Use the [trial runbook](../../correlate/README.md#runbook-for-a-separate-authorised-lab-trial)
to review real scheduler traces, missed intervals, the isolated subject,
source-to-outcome linkage, independent retrieval and spend. Keep operational
acceptance open until those records are available.

### Previous correlation exercise

**Prove selective review.** Bind one verified workload, role and bucket to a
standing question. Store a baseline assessment with its supporting evidence.
Use one complete description-only edit and one permissions change to test the
reverse lookup. Replay a status-only event to confirm the missing comparison
stays visible. Keep AgentCore invocation disabled for this proof.

### Previous observation exercise

The [Perceive release](https://github.com/alfie-far/AttackYourself/pull/24)
verified the two-reader replay and uses regional CloudTrail management writes.
The original acceptance steps were as follows.

1. Project two pinned `environment.json` versions and the matching CloudFormation event history into v0.1. Verify the account, Region and full stack ID. Preserve unknown event times as `null`.
2. Give the same stored records to a general inventory reader and a specialist checking for completed role updates. Neither should collect again or invoke a model. Cite the exact evidence behind both answers.
3. Replay duplicate, reversed and late deliveries. Check empty, partial and failed captures. A negative answer about the interval needs evidence of complete history.
4. Compare AWS Config and CloudTrail for the next source. Choose according to which missing fact is material to the standing question. Confirm required recording coverage, permitted reads and cost before deployment.

**First suggested question.** Did CloudFormation record a completed role update in this stack between two captures? If so, which prior assessment depends on that role, and what evidence would settle the impact? Start with the AgentCore execution role if its identity and relationship can be established. A role update alone cannot establish a permissions change.

**Still to agree before a Codex implementation goal.** Confirm the first subject and sources, exact activation threshold, expected cadence, time to detect a missed run, allowable test changes, retention and spend ceiling. The current document records the design discussion. It does not authorise deployment.

### Keep this record useful

At the end of each milestone, add a dated line with the scope, source revision, deployed revision, demonstration, limitation and next decision. For each new component, explain the problem it solves, the simpler option considered and the evidence that would make us revisit that choice.

| Date | What changed | What remains open |
|---|---|---|
| 23 Dec 2026 | Compared the live publisher with the repository and verified versioned hourly collection. | Correlation and automatic AgentCore intake. |
| 25 Dec 2026 | Named Reconnaissance, recorded the reassessment principle and checked the existing recall interface and AWS deployment. | Define the observation contract and prove independent reuse. |
| 26 Dec 2026 | Accepted [Observation v0.1](./observation/v0.1/README.md) and the memory design. Checked synthetic examples against the [70453fc baseline](https://github.com/alfie-far/AttackYourself/commit/70453fc4bf72100d3966c5b01a842e9783cc2ffd). No deployment. | Demonstrate two readers on pinned AWS evidence. |
| 27 Dec 2026 | [Perceive release](https://github.com/alfie-far/AttackYourself/commit/a6ae9c9456371a4e8a6d4cd77a8353487ad340f1) matched 32 historical records across both readers. The [Correlate exercise](./correlation/v0.1/README.md) uses synthetic inputs only. | Prove selective review against an evidenced baseline and trusted comparisons. |
| 28 Dec 2026 | The [publisher assessment](../../correlate/README.md) established an isolated AWS baseline and passed the local comparison, successor, shadow replay, typed handoff and simulated recovery exercises. | Independently establish live coverage, isolation, fresh retrieval and actual costs. |

AWS references · [Stack event history](https://docs.aws.amazon.com/AWSCloudFormation/latest/APIReference/API_DescribeStackEvents.html) · [S3 event versions](https://docs.aws.amazon.com/AmazonS3/latest/userguide/notification-content-structure.html) · [Lambda with SQS](https://docs.aws.amazon.com/lambda/latest/dg/with-sqs.html) · [DynamoDB conditions](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Expressions.ConditionExpressions.html) · [AgentCore invocation](https://docs.aws.amazon.com/bedrock-agentcore/latest/APIReference/API_InvokeAgentRuntime.html)
