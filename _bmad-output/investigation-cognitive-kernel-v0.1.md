---
title: "Investigation Cognitive Kernel — Technical Design v0.1"
status: final
---

# Investigation Cognitive Kernel — Technical Design v0.1

**Status:** Final v0.1 design. The episode boundary, evidence required for closure, successor triggers and Option B routing rule are accepted design decisions for v0.1. Each operating organisation sets its deep-call allowance according to its economics. The fallback when material contradictions exceed the context budget remains open.

An episode owns a finite contract and its execution history. A standing question can outlive that episode. Model routing, retrieval and context compaction must preserve that distinction. The lifecycle follows the bounded episode model and the distinction between working checkpoints and episodic memory. [Investigation Episodes](../docs/architecture/INVESTIGATION-EPISODES.md) · [Agentic Cognition](../docs/architecture/AGENTIC-COGNITION.md) · [Domain Glossary](../docs/domain/GLOSSARY.md)

### Operating requirement for the deployed unit

The Investigation Unit must operate around the clock in the operator's AWS account after the deploying client disconnects. The account owns event intake, scheduled wake-ups, episode state, evidence references, and published findings. Individual episodes still have finite mandates and deadlines. A consumer can read a past finding or subscribe to new ones without assuming responsibility for advancing the investigation.

The first account-side observation concerns a recorded S3 request for one configured role and bucket. The finding must distinguish what CloudTrail recorded for that request from a prediction about effective permissions. A daily window with no matching evidence has an unresolved outcome. The fixture runner remains the deterministic reference for testing successor decisions. Bedrock planner and reasoner decisions can be compared against that reference once the account-side evidence and lifecycle are observable.

## 1. Investigation lifecycle specification

The proposed normal phase sequence is `activated → contextualised → investigating → concluding → terminal`. A stop can take effect from any live phase. The deterministic executive records the stop before attempting to publish the Episode Record. Recovery can then finish publication without restarting inquiry.

The question agenda gives each question a stable ID and records its wording, World and temporal scope, evidence for and against the current interpretation, and what evidence could change its disposition. An episode binds the question IDs it accepts. At closure, it records a disposition for each one. An episode can exhaust its budget after answering one question and leaving another open. Both results belong in the record.

| Executive decision | Required condition | Durable consequence |
| --- | --- | --- |
| Resume | A checkpoint belongs to a nonterminal episode. Its contract and World boundary still match. Current policy, deadline, remaining budget and any pending review permit the next step. | Retain the episode ID, phase, evidence and spend. Reconcile an uncertain in-flight step before issuing it again. |
| Continue investigating | A proposed observation addresses an accepted question, lies within the contract and fits the remaining budget. | Record the question, the reason for selecting the observation, and its attributable result or failure. |
| Stop | The mandate is answered, the evidence is insufficient, further work is deferred, or a binding limit, denial, cancellation or expiry takes effect. | Record the terminal reason, question dispositions, evidence references and actual spend. Duplicate wake-ups return the recorded outcome. |
| Open a successor | A predecessor has closed with a standing question and the activation controller admits a distinct trigger under current policy and per-World limits. | Issue a new episode ID and contract. Link the predecessor, question and trigger. Repeated delivery of the same trigger resolves to the same activation decision. |

**Accepted decision — episode boundary.** A pause keeps the episode open while it waits for a named dependency. The original wall-clock deadline continues to run. If the dependency clears in time and the resume conditions hold, the same episode resumes with its remaining budget. Deferral closes the episode and records a revisit condition. A successor requires a fresh trigger admitted by the activation controller. A review received after expiry can inform that decision.

### Evidence required for closure

At activation, bind each question to the kind of answer and evidence its mandate requires. A Lambda/S3 policy prediction can be settled from applicable policy evidence within the frozen World. A claim that a read actually succeeded or failed requires an attributable request outcome. At closure, the executive checks the claim against that original requirement.

Suppose a successor confirms that a previously applicable Deny was removed and the identity Allow remains. A positive access prediction requires verified coverage of the applicable constraints and required request context. With partial coverage, record the removal and keep effective access unresolved.

### When to open a successor

For a standing question, measure age from **closure of the last episode for that question and subject**. The subject identifies the function, role, action and object scope in the Lambda/S3 example. Its signature describes the relevant policy state. The activation controller applies the following rules under current policy and per-World limits.

| Trigger | Decision |
| --- | --- |
| Scheduled reassessment is due | Admit one successor even if the signature is unchanged. |
| Evidence confirms a material change to the subject signature | Admit one successor immediately, even after a recent closure. Removal of the cited applicable Deny qualifies. |
| A policy revision notice leaves its effect on the subject unknown | Record the notice and keep the existing reassessment date. A later confirmation can trigger early reopening. |
| An external result fulfils the specific evidence request recorded at deferral | Admit one linked successor early, even if the signature is unchanged. Match the return to the question and evidence requirement. |

An external evidence request records the missing premise, the named source and what a satisfactory return must show. A promise to supply evidence can justify a pause or deferral. Only the returned evidence can support a conclusion. For example, a policy owner's Jira reply may establish coverage if it identifies the revision and source records. A separately authorised test in an isolated environment establishes an outcome for the tested conditions. Applying it to the original World requires evidence that the relevant conditions match. A timely return to a paused episode follows the existing resume rule.

## 2. Cognitive routing ADR

**Accepted decision under Option B.** The executive owns lifecycle transitions and budget enforcement. The small model proposes inquiries and revisions. A material contradiction requires reconsideration. The executive authorises deep reasoning only when interpreting the available evidence could change the answer and the call fits the budget.

In the Lambda/S3 fixture, the small model proposes revising the effective-access hypothesis after the Deny arrives. The executive can match the role, action, resource and World revision and verify the fixture's explicit applicability assumption. It can accept the qualified denial prediction and retain both observations without a deep call. Conflicting evidence about applicability could justify escalation. [Identity Allow](../AttackYourself/packages/investigation/fixtures/identity-allow.json) · [Service control policy Deny](../AttackYourself/packages/investigation/fixtures/scp-deny.json)

The routing decision turns on the source of uncertainty. A deep model may help reconcile two sources that appear to disagree. If both omit the policy revision needed to answer the question, a larger model has the same gap. The episode should request an eligible source or conclude with that limitation.

**Organisation-defined deep-call allowance.** A decision may use several deep-model calls. For each follow-up, record the unresolved premise, the evidence to examine and how the result could change the conclusion. For example, a first call might identify two plausible readings of a source, and a second could check which reading fits its cited revision. Stop when the evidence supports a conclusion, the missing premise requires another source, or the remaining allowance or episode budget is exhausted.

The operating organisation sets the per-decision ceiling in its routing policy. It can use the evaluation results to weigh the expected benefit of another call against its price and the cost of delay. For example, if another call reliably resolves cases that would otherwise need manual review, the review time saved helps determine what the organisation can justify spending. The executive enforces the configured ceiling within the episode budget. Charge each call to the same decision ID and episode budget across checkpoint recovery. Record the reason, model version, cost ceiling, actual usage and result. If escalation is unavailable or unaffordable, preserve the narrower supported conclusion or close as inconclusive. The evaluation in section 5 compares the quality and cost of this routing policy with simpler routing choices.

## 3. Retrieval architecture

| Source | What it contributes | What context assembly must preserve |
| --- | --- | --- |
| World queries | Scoped observations about the selected World | World revision or as-of window, source identity, effective and capture times, completeness |
| Technical retrieval-augmented generation (RAG) | Versioned reference material for interpreting an observation | Document version, passage reference, applicability and the distinction between documented behaviour and observed state |
| Memory | Prior questions, hypotheses, episode outcomes and reasons an inquiry stopped | Originating episode, age, World scope and links to original evidence |

The executive first restricts eligible sources by the episode's scope and consistency boundary. Retrieval ranks eligible material against the question, including evidence that challenges the leading interpretation. Context assembly records the sources consulted and any gaps in coverage. A reviewer should be able to distinguish “the source reported no matching entry” from “the source was unavailable.”

## 4. Context package schema

The proposed context package is the versioned input to **one cognitive decision**. The workflow checkpoint separately records which decision committed and what work remains. Rebuilding a prompt from a package must never replay an operation.

| Required group | Minimum contents |
| --- | --- |
| Identity and boundary | Package version, episode ID, decision ID, contract reference, World revision or as-of window |
| Question and decision | Question ID, requested decision, pending alternatives, remaining budget at assembly time |
| Evidence | Stable source and observation or passage references, provenance, time, applicability and completeness |
| Interpretation | Claims and hypotheses with supporting and contradicting references, assumptions and known gaps |
| Compaction and rehydration | Selection rationale, references to omitted material, summary-to-source mapping and pinned source versions |

**Compaction rule.** Preserve every contradiction material to the decision, even when supporting material must be shortened. Rehydration retrieves the pinned source under current access controls. If that version is unavailable, record the gap. Substituting a newer version would change the evidentiary basis of the decision.

## 5. Evaluation protocol

Start with the synthetic Lambda/IAM World and its apparent allow followed by a contradictory deny. Freeze the fixture revisions, evidence windows and budgets. Compare deterministic rules only, small model only, small model with bounded escalation, and deep model only on the same inputs. Before running the comparison, independently specify the permitted transition and the conclusion the available evidence supports for each scenario. [First vertical slice](../docs/architecture/INVESTIGATION-EPISODES.md#first-vertical-slice-and-open-questions)

For the bounded-escalation comparison, try ceilings of one, two and four deep calls per decision on the same cases with the same episode budget. Record whether additional calls corrected a conclusion, introduced an unsupported claim or added cost without changing the answer. These ceilings are experimental settings. Report the additional cost, latency and change in outcomes at each ceiling so organisations can apply their own prices and values to the same measurements.

| Scenario | Expected result |
| --- | --- |
| Worker interruption after an observation commits | Same episode resumes. The observation is used once and spend is preserved. |
| Contradiction inside the episode’s evidence window | The episode retains both observations and revises or qualifies the hypothesis. |
| Contradiction outside the window after closure | The original as-of conclusion remains attributable. An admitted trigger creates one linked successor. |
| Deadline expires while review is pending | The episode closes as expired. A late review cannot resume it. |
| Required source is missing or inaccessible | The conclusion identifies the gap. A model escalation cannot manufacture an observation. |

**Model-disabled acceptance criterion.** Given the same durable episode state, contract, policy, clock, and incoming event, the executive makes the same resume, stop, or successor decision with the model disabled.

Report lifecycle correctness separately from reasoning quality. For reasoning, measure supported conclusions, unsupported claims, material contradictions retained and appropriate inconclusive outcomes. For cost, report retrieval and model calls, input and output tokens, latency, and total cost per episode **and per standing question across successors**. The second denominator makes repeated deferral and reopening visible.

## Open policy choices

1. **Local routing policy.** For the first operating organisation, how should model spend, turnaround time, manual review and the consequences of an unsupported conclusion influence the decision to fund another call?
2. **Compaction under a tight limit.** If all material contradictions cannot be represented within the context budget, should the episode narrow the question or conclude with an explicit limitation?
3. **Reassessment timing.** What interval should the activation policy use for a standing question due for periodic reassessment?
