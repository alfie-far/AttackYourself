---
title: "Investigation Cognitive Kernel — Technical Design v0.1"
status: draft
---

# Investigation Cognitive Kernel — Technical Design v0.1

**Status:** Draft. The episode boundary is accepted for v0.1. The remaining design decisions are proposals.

An episode owns a finite contract and its execution history. A standing question can outlive that episode. Model routing, retrieval and context compaction must preserve that distinction. The lifecycle follows the bounded episode model and the distinction between working checkpoints and episodic memory. [Investigation Episodes](../docs/architecture/INVESTIGATION-EPISODES.md) · [Agentic Cognition](../docs/architecture/AGENTIC-COGNITION.md) · [Domain Glossary](../docs/domain/GLOSSARY.md)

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

## 2. Cognitive routing ADR

**Proposed decision.** The executive owns lifecycle transitions and budget enforcement. A small model handles routine evidence synthesis. A deep model is eligible when a recorded contradiction or ambiguity matters to the question and requires reasoning over evidence already available.

The routing decision turns on the source of uncertainty. A deep model may help reconcile two sources that appear to disagree. If both omit the policy revision needed to answer the question, a larger model has the same gap. The episode should request an eligible source or conclude with that limitation.

Allow one bounded escalation per decision. Record the reason, model version, cost ceiling, actual usage and result. If escalation is unavailable or unaffordable, preserve the narrower supported conclusion or close as inconclusive. The evaluation in section 5 compares the quality and cost of this proposal with simpler routing choices.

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

| Scenario | Expected result |
| --- | --- |
| Worker interruption after an observation commits | Same episode resumes. The observation is used once and spend is preserved. |
| Contradiction inside the episode’s evidence window | The episode retains both observations and revises or qualifies the hypothesis. |
| Contradiction outside the window after closure | The original as-of conclusion remains attributable. An admitted trigger creates one linked successor. |
| Deadline expires while review is pending | The episode closes as expired. A late review cannot resume it. |
| Required source is missing or inaccessible | The conclusion identifies the gap. A model escalation cannot manufacture an observation. |

**Model-disabled acceptance criterion.** Given the same durable episode state, contract, policy, clock, and incoming event, the executive makes the same resume, stop, or successor decision with the model disabled.

Report lifecycle correctness separately from reasoning quality. For reasoning, measure supported conclusions, unsupported claims, material contradictions retained and appropriate inconclusive outcomes. For cost, report retrieval and model calls, input and output tokens, latency, and total cost per episode **and per standing question across successors**. The second denominator makes repeated deferral and reopening visible.

## Questions for review

1. **Escalation policy.** Is one deep-model escalation per decision the right starting cap, and what improvement on the evaluation scenarios would justify its extra cost?
2. **Compaction under a tight limit.** If all material contradictions cannot be represented within the context budget, should the episode narrow the question or conclude with an explicit limitation?
