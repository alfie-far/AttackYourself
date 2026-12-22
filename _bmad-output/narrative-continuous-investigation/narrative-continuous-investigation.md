---
title: "AttackYourself — Defence as a Service"
template: narrative
version: 1.3.0
status: final
created: 2026-12-17
updated: 2026-12-18
sources:
  - ../../README.MD
  - ../../docs/PRODUCT-VISION.md
  - ../../docs/ROADMAP.md
  - ../../docs/REFERENCE-ARCHITECTURE.md
  - ../../docs/domain/GLOSSARY.md
  - ../../docs/SDLC.md
  - ../../docs/architecture/WORLD-MODEL.md
  - ../../docs/architecture/INVESTIGATION-EPISODES.md
  - ../../docs/architecture/AGENTIC-COGNITION.md
  - ../../docs/architecture/PLAN-COMPILATION.md
  - ../../docs/architecture/SEMANTIC-WORLD-EXPERIMENT.md
  - ../../docs/research/DETERMINISM-AND-CURRICULUM.md
  - ../../docs/brainstorming_s1.MD
  - ../investigation-cognitive-kernel-v0.1.md
  - ../plan-investigation-successor.md
  - ../plan-stack-description.md
  - ../plan-descriptor-reader.md
  - ../solution-design-hosted-investigation/solution-design-hosted-investigation.md
  - ../plan-hosted-investigation.md
  - ../../AttackYourself/packages/investigation/README.md
  - ../../AttackYourself/packages/investigation/aws-runtime/README.md
  - ../../AttackYourself/packages/investigation/lab/README.md
  - ../../AttackYourself/packages/investigation/hosted/README.md
  - ../../AttackYourself/packages/investigation/src/labelling.mjs
  - ../../AttackYourself/packages/investigation/src/episode.mjs
  - ../../AttackYourself/packages/investigation/src/assertive-loop.mjs
  - ../../AttackYourself/packages/investigation/successor/executive.mjs
  - ../../AttackYourself/packages/investigation/successor/evidence.mjs
  - ../../AttackYourself/packages/investigation/aws-runtime/records.mjs
  - ../../AttackYourself/packages/investigation/aws-runtime/store.mjs
  - ../../AttackYourself/app/AdversaryAgent/main.ts
  - ../../AttackYourself/app/AdversaryAgent/hosted/contract.mjs
  - ../../AttackYourself/agentcore/cdk/bin/investigation.ts
  - https://github.com/alfie-far/AttackYourself/issues/1
  - https://github.com/alfie-far/AttackYourself/pull/10
  - https://github.com/alfie-far/AttackYourself/pull/11
  - https://github.com/alfie-far/AttackYourself/pull/13
  - https://github.com/alfie-far/AttackYourself/pull/14
  - https://github.com/alfie-far/AttackYourself/pull/17
  - https://github.com/alfie-far/AttackYourself/pull/19
  - https://docs.aws.amazon.com/security-ir/latest/userguide/detect-and-analyze.html
  - https://learn.microsoft.com/en-us/azure/sentinel/monitor-analytics-rule-integrity
  - https://www.picussecurity.com/resource/blog/boost-your-threat-detection-with-detection-rule-validation
  - https://docs.aws.amazon.com/securityhub/latest/userguide/custom-control-parameters.html
  - https://learn.microsoft.com/en-us/azure/defender-for-cloud/create-custom-recommendations
  - https://www.elastic.co/docs/solutions/security/ai/agent-builder/agent-builder
---

# AttackYourself — Defence as a Service

**Discovery round complete · Direction proposed for validation · 18 December 2026**

## Table of Contents

[Product hypothesis](#the-product-hypothesis) · [Established decisions](#established-decisions) · [Evidence today](#what-exists-today) · [Three hypotheses](#three-independent-hypotheses) · [Economics](#how-the-owner-judges-value) · [Next step](#recommended-next-step) · [Research questions](#outstanding-research-questions) · [Contract example](#example-defence-contract) · [Comparisons](#how-to-test-each-hypothesis) · [Dependencies](#capability-dependencies) · [Milestones](#evolutionary-milestones) · [Repository evidence](#repository-evidence)

## The product hypothesis

**A security owner can delegate a defensive objective under an explicit, measurable contract and receive demonstrable defensive value that substantially outweighs the full cost of delivering it.** This is the overarching hypothesis for AttackYourself. The owner decides what matters, which authority to delegate, what constraints and budgets apply, and what evidence would justify continuing the service.

Consider an owner who asks, “Show me when we lose the ability to account for denied reads of sensitive data.” A team could match every recorded denial to an alert and still overlook a newly classified store that never entered the monitoring scope. Someone needs to question the scope, establish what happened and keep the check accurate as classification practices change.

The contract makes the **defensive objective** the unit of accountability. Standing questions break it into decisions that need revisiting. A finite Investigation Episode can resolve uncertainty about one of those decisions. A deterministic check can repeat a settled test as long as its assumptions hold. The owner should be able to see where coverage held, where it failed, what remains unknown, what changed as a result and what it cost. [Example contract](#example-defence-contract)

## Established decisions

**For this discovery round, evaluate three independent contributions.** Judge investigation by the quality of a decision, discovery by the significance of a previously overlooked question, and engineering by the reliability and economics of maintained automation. Any one could be valuable alone. Their comparative performance and the viability of the service remain unvalidated.

**Retain the repository’s authority boundary.** Independent controls enforce scope, access, data release, budgets and stopping conditions. A newly suggested question confers no permission. The same boundary applies to proposed automation. The reasoning system cannot approve its own work, relax the owner’s objective, grant itself access or change its evaluation criteria. The owner determines who can accept a change, stop its use and revoke delegation. [Domain invariants](../../docs/domain/GLOSSARY.md#architectural-invariants) · [Development principles](../../docs/SDLC.md)

**Retain bounded investigation and attributable evidence.** A World describes the scoped environment and its history. A question can outlive an episode. A pause retains its deadline and spend. Deferral closes the episode, and a successor needs a newly admitted trigger. Preserve the earlier judgement, its evidence and the reason for correction. A missing source leaves a gap. An observation of one request supports a claim about that request. [Investigation Episodes](../../docs/architecture/INVESTIGATION-EPISODES.md) · [Accepted lifecycle decisions](../investigation-cognitive-kernel-v0.1.md#1-investigation-lifecycle-specification)

**Keep active assurance separately governed.** Adversarial reasoning can challenge a reassuring conclusion and propose a falsifiable exercise. Any active exercise still requires independent validation, scoped human authorisation and the established Attack Plan → Attack Pipeline → Attack Deployment controls. A harness refusal establishes what AttackYourself blocked. Prevention, detection, alert delivery, containment and recovery each require their own target evidence. [Original mandate](https://github.com/alfie-far/AttackYourself/issues/1) · [Plan Compilation](../../docs/architecture/PLAN-COMPILATION.md) · [Assessment dimensions](../../docs/PRODUCT-VISION.md#security-assessment-as-measurable-feedback)

## What exists today

The local experiment revised a denial prediction to unresolved when a cited restriction disappeared. Four fixture reads and zero model calls were sufficient. A separate hosted trial completed a signed comparison against a synthetic alert snapshot after disconnect. The deployable passive observer preserves the original daily assessment alongside late evidence. Sustained live delivery still needs verification. These experiments advance beyond the early milestones in the vision and roadmap. [Vision](../../docs/PRODUCT-VISION.md#boundaries-and-current-state) · [Roadmap](../../docs/ROADMAP.md) · [Repository evidence](#repository-evidence)

These demonstrations establish useful parts of the investigation lifecycle. The review found no comparative proof of superior judgement, discovery of an overlooked consequential question, or autonomous maintenance of dependable checks across environmental changes. No reviewed trial measured the value of a delegated objective against its full cost.

**Practitioner evidence.** The project owner’s experience developing cloud security posture management (CSPM) capabilities points to generic rules, limited customisation, differences between environments and the continuing engineering work needed to preserve coverage. This gives us a specific place to look for cost and failure. The frequency, cost and wider demand still need evidence from other owners.

## Three independent hypotheses

### Autonomous investigation

**Can reasoning improve a security judgement on a known question?** A recorded denial has no matching alert receipt. The investigator might distinguish a rule exemption in force at event time from a delayed receipt or an unavailable source. Those explanations lead the owner to review the exemption, wait for delivery or restore evidence collection. Compare decisions against a strong fixed check with history and corrections, and against the owner’s usual review. Faster agreement with the same answer supports efficiency alone.

### Autonomous discovery

**Can reasoning identify consequential questions that the existing checks and operators overlooked?** The investigator might ask whether stores that inherit a sensitive classification are absent from the population being assessed. Even perfect matching within the current population would miss that gap. Credit a discovery when an independent reviewer confirms what prior work omitted, why it matters and which decision it would change. A restated known issue or a plausible question with no consequence earns no credit.

### Autonomous engineering

**Can reasoning develop and maintain more effective, reliable, environment-specific deterministic automation at lower total cost than conventional engineering?** Give both approaches the same known objective. One environment declares sensitivity on each store. Another inherits it. The work includes generating a check, specialising it to both conventions, refining it after a review, recognising when a change invalidates it and repairing or retiring it. Measure the coverage it preserves through subsequent changes and the work required to keep it trustworthy.

A fixed check matching an investigator’s decisions can be a good outcome. The economic opportunity may lie in how that check was produced and kept current. Conversely, fast generation can leave reviewers maintaining a growing collection of brittle local exceptions. Test the full lifecycle against the team’s normal tools and practices. [Independent comparisons](#how-to-test-each-hypothesis)

The three contributions could reinforce one another. Discovery raises the question of inherited classifications. Investigation establishes when inheritance matters. Engineering turns the reviewed answer into a repeatable check. A change that invalidates the check’s assumptions gives the investigator a reason to revisit the question. In a stable environment, long periods of dependable checks with little further reasoning could be the most valuable result.

### Why existing tools set a high bar

Teams can already customise some posture controls, author their own recommendations and use AI to draft detection rules. A fair comparison gives conventional engineers these options where they normally use them. The proposed advantage is sustained local coverage through change at a demonstrably better cost and quality. [AWS control parameters](https://docs.aws.amazon.com/securityhub/latest/userguide/custom-control-parameters.html) · [Microsoft custom recommendations](https://learn.microsoft.com/en-us/azure/defender-for-cloud/create-custom-recommendations) · [Elastic rule creation](https://www.elastic.co/docs/solutions/security/ai/agent-builder/agent-builder)

Existing services also offer finding triage, rule health monitoring and continuous rule validation. An owner may already have a satisfactory way to meet the objective. The first comparison should include that possibility. [AWS incident triage](https://docs.aws.amazon.com/security-ir/latest/userguide/detect-and-analyze.html) · [Microsoft rule monitoring](https://learn.microsoft.com/en-us/azure/sentinel/monitor-analytics-rule-integrity) · [Picus rule validation](https://www.picussecurity.com/resource/blog/boost-your-threat-detection-with-detection-rule-validation)

## How the owner judges value

**First establish whether the service met its obligations.** Define the population independently of the check being assessed. Measure verified coverage, missed material changes, unsupported assurances and time to correct a consequential gap. A cheaper result that breaches an agreed quality or authority limit fails the contract.

**Then compare value and cost for the same objective over the same period.** Before seeing results, the owner sets a spending ceiling and a minimum acceptable benefit-to-cost ratio above break-even. Gross benefit is the cost of baseline work demonstrably displaced, plus any additional defensive benefit the owner can independently substantiate and value. Full service cost includes onboarding, observation during quiet periods, reasoning, engineering, human review, rejected proposals, maintenance, corrections, incident handling and retirement. Count shared costs and overlapping benefits once across the three hypotheses.

**Divide gross benefit by full service cost.** If automation replaces sixteen engineering hours and consumes sixteen hours of review and repair at the same rate, the ratio from labour alone is 1. Other operating costs lower it. Report improvements such as additional verified coverage in their own units. If clearing the threshold depends on an unpriced benefit, the economic case remains unresolved. A finding alone supplies no monetary estimate of a prevented breach.

## Recommended next step

**Run one retrospective comparison of a real CSPM check that had to change.** Start with the security owner and the engineer who maintained it. Choose a recurring objective with a documented local exception or classification change, an earlier rule, dated evidence, subsequent corrections and records of effort. Start with engineering because it directly tests the practitioner’s concern and can succeed even if the question and correct judgement are already known.

**Agree the contract before looking at the outcome.** Record the owner’s decision, eligible population, required evidence, permitted inputs, review window, quality limits, maximum spend and minimum worthwhile benefit. Identify a reviewer independent of both authors. Use approved, de-identified historical material. Reserve the later change and its resolution for evaluation.

**Replay the work in time order.** Give both approaches the same initial intent, permitted evidence, reusable materials and time budget. Have each produce a check. Keep the historical rule as a benchmark and withhold the fix and independent test cases. Replay dated inputs, including quiet periods, without announcing when a repair is needed. Include a variation where a local assumption fails. Record who noticed the change, who intervened, when coverage recovered and which previously correct cases regressed. If a person has to point out the change, credit the system only for the work it did. [Comparison design](#how-to-test-each-hypothesis)

**Decide from the evidence.** Compare coverage, errors, correction time, human effort and total cost side by side. Lower cost and better performance within the agreed limits justify repeating the engineering trial on a different objective. Equivalent quality at lower cost supports efficiency alone. If maintenance consumes the savings or quality falls below the floor, stop that line of work for this objective. The service hypothesis still requires verified value above the owner’s threshold across repeated changes.

## Outstanding research questions

**Owner and delegation.** Before the replay, which recurring defensive decision is worth delegating, what actions can proceed without further approval, who receives corrections and when must the service stop?

**Judgement and discovery.** Before comparing investigators, how will independent reviewers resolve ambiguous cases, establish what operators already knew and recognise consequential omissions without rewarding speculative volume?

**Engineering and drift.** Before extending coverage, how frequently must a question recur to repay the work of automating it? Which variations justify specialisation, and what evidence should trigger review, withdrawal or retirement when assumptions expire?

**Economics and demand.** What benefit-to-cost ratio would justify renewal? Before expanding beyond one owner, establish whether other owners would delegate the same objective at the measured cost. If current practice meets the contract more economically, what remaining outcome would justify the service?

## Appendix

### Example defence contract

Illustrative terms for a historical comparison. The owner would set the actual thresholds before the trial.

| Contract term | Example agreed meaning |
| --- | --- |
| Objective and owner | The security owner wants to know which sensitive stores lack evidence that qualifying denied reads produce the expected alert. The owner decides whether to review a rule, restore evidence collection or accept a documented exception. |
| Scope and time | One authorised environment and review period. An independent inventory defines eligible stores. Use the classification, rule and exceptions effective at event time. |
| Authority and constraints | Read only the approved historical records. Propose questions and check revisions for independent review. The owner can revoke access. Publishing a change, expanding scope and taking action on a target require separate authority. |
| Expected outcome | Classify each store as covered, uncovered, explicitly exempt or unresolved. For every known qualifying denial, report a matched receipt, no match within verified source coverage and time limits, or an evidence gap. Quiet stores have no observed test of alert behaviour. |
| Coverage measure | Divide stores with verified monitoring coverage by all in-scope stores due for monitoring. Keep unknowns in the denominator. Report authorised exceptions separately with expiry dates. Agree a minimum coverage level and a time limit for escalating gaps. |
| Evidence and correction | Cite the inventory, classification, rule version, event, source coverage and timing. Preserve prior assessments. Send a material correction to the named owner with its cause, remaining uncertainty and decision due. |
| Quality and stopping | In this example, any unauthorised action or unsupported assurance on a critical case fails the trial. When evidence is missing, identify the gap. Stop at revocation or the agreed limit and account for unfinished work. |
| Budget and value | Set ceilings for elapsed time, human review and total expenditure across all attempts. Compare the measured benefit-to-cost ratio with the owner’s threshold. Report breaches and unknowns alongside the result. |

A receipt confirms what the source recorded. Proving notification delivery requires a delivery record. If a late receipt changes an earlier conclusion, report both when the alert was generated and when the evidence arrived, where available. [Hosted example and limits](../solution-design-hosted-investigation/solution-design-hosted-investigation.md#reading-the-six-json-files)

### How to test each hypothesis

Run each comparison separately. Hold the other two contributions fixed. Use the information available at each decision point, independent assessment and comparable limits. Keep each result attributable even if the capabilities are later combined.

| Hypothesis | What varies and what stays fixed | Evidence in favour | Evidence against |
| --- | --- | --- | --- |
| Investigation | Supply the same known questions, evidence access and existing checks. Compare adaptive inquiry, fixed rules with history, and ordinary analyst review. | More correct decisions given what was knowable at the time, fewer consequential misses and appropriate abstention. Record review time and cost separately. | Equal judgement, more unsupported conclusions or gains that disappear when evidence access is matched. |
| Discovery | Give both the investigator and the owner-led review the same objective, history and time budget. Freeze the prior questions and existing checks. Reserve the suspected omission, independent answer set and later findings for adjudication. | More independently confirmed, previously overlooked questions that change a decision per reviewer hour. Check recovery of historical omissions and count duplicates and rejections. | Operators already knew the questions, reviewers cannot substantiate them or noise displaces more important work. |
| Engineering | Supply the same known scope, question, policy intent and acceptance criteria. Compare normal engineering, including customisation and usual assistants, with autonomous authoring and maintenance under identical independent review. | Lower full cost over the comparison period plus better coverage or faster recovery within quality limits. Check unchanged cases, expired exceptions, missing inputs and regressions. | Local variants overfit, silently omit eligible cases, require more repair or shift the saved effort into review. |

A known historical omission can test discovery only if it was unknown at the cut-off. It cannot establish how many unknown questions remain. For engineering, independently challenge a proposed check against cases its author never saw. A check that silently narrows its own population can appear perfectly accurate.

### Capability dependencies

The common foundations support each hypothesis independently. The checks themselves may run deterministically between episodes.

| Capability | Depends on | What it enables |
| --- | --- | --- |
| Accountable delegation | Owner, objective, permitted scope, quality standard, limits and revocation | Decide which work is allowed, when to stop and who accepts the result. |
| Evidence and continuity | Independent population, versioned observations, coverage, effective and arrival times, prior decisions | Detect stale conclusions, distinguish silence from a blind source and correct affected assessments. |
| Bounded inquiry | Known question, admitted trigger, permitted observations and independent stops | Reconsider a conclusion after a material change, evidence return or due review. |
| Question discovery | Objective, record of existing coverage and prior questions, relevant change history and a review budget | Expose an overlooked assumption and assess its consequence before adopting a new question. |
| Maintaining automation | Defined intent, local conventions, independently checked examples, ownership and a way to withdraw changes | Generate, specialise, challenge, revise and retire checks while preserving approved scope. |
| Evaluation and owner handoff | Independent outcomes, record of work and cost, recipient and correction history | Show what the owner used or disputed and whether the contract earned its cost. |

### Evolutionary milestones

These are decisions about how much responsibility to delegate. The three comparisons can proceed in any order after the baseline exists.

| Milestone | Evidence needed to advance |
| --- | --- |
| One objective worth delegating | An owner can show a recurring decision, current coverage and cost, and state what would make a replacement worthwhile. |
| One measurable contract | Independent reviewers can reconstruct an answer and recognise a valid exception, a genuine gap and a missed obligation. |
| One demonstrated contribution | At least one hypothesis improves its own outcome against a credible baseline. Record losses and inconclusive comparisons independently. |
| Sustained defensive value | Across successive changes and quiet periods, the owner receives corrections, quality holds and the benefit-to-cost ratio clears the agreed threshold. |
| Broader delegation | A second objective or environment retains the benefit. Shared limits protect urgent work and a withdrawn premise reopens only the decisions that relied on it. |

A separately governed exercise remains an option when a consequential question requires target evidence. The exercise has its own authority, evidence and cleanup obligations. [Reference architecture](../../docs/REFERENCE-ARCHITECTURE.md#trust-boundary)

### Repository evidence

All **101 investigation package tests** passed locally against the implementation in `4d19ab5`. An independent replay of the two-revision fixture returned identical state. Cloud results below come from recorded project verification. [Investigation package](../../AttackYourself/packages/investigation/README.md) · [Separate deployment units](../../AttackYourself/agentcore/cdk/bin/investigation.ts)

| Capability | Evidence available | Limit of the claim |
| --- | --- | --- |
| Constrained tool observation | Hosted prompt retrieved a static environment fixture. [Run record](../plan-hosted-investigation.md#live-verification-on-2026-12-06) | The fixture describes an authored environment. |
| Interpretation and inquiry | Offline source anchors, classification, activation, bounded decisions, revision and journal replay. A model strategy is optional. [Semantic experiment](../../docs/architecture/SEMANTIC-WORLD-EXPERIMENT.md) · [Episode controller](../../AttackYourself/packages/investigation/src/episode.mjs) · [Assertion checks](../../AttackYourself/packages/investigation/src/assertive-loop.mjs) | A valid citation can still be misinterpreted. Comparative reasoning quality remains open. |
| Deterministic automation | The labelling ruleset classifies observations from authored rules. [Labelling](../../AttackYourself/packages/investigation/src/labelling.mjs) | The ruleset provides a baseline. Autonomous rule generation and maintenance remain unproven. |
| Linked reassessment | Two synthetic revisions, one admitted successor, recovery and duplicate handling. [Executive](../../AttackYourself/packages/investigation/successor/executive.mjs) · [Closure](../../AttackYourself/packages/investigation/successor/evidence.mjs) | Authored clock, sources and decision rules. |
| Passive request observation | Deployable daily assessment of delivered S3 read records for one role and bucket. Original counts survive late updates. [Scope](../../AttackYourself/packages/investigation/aws-runtime/records.mjs) · [Persistence](../../AttackYourself/packages/investigation/aws-runtime/store.mjs) · [Verification](../plan-investigation-successor.md#implementation-notes) | Sustained live delivery remains unverified. A request record establishes neither general permission nor the invoking workload. |
| Environment description | One scoped stack read recorded one function, zero mapped buckets and ten unmapped rows. Versioned capture and a count reader have local checks. [Projection](../plan-stack-description.md#results) · [Reader](../plan-descriptor-reader.md#local-verification) | Scheduled delivery and version-pinned readback await verification. Counts cannot establish control health. |
| Signed comparison | The 6 December 2026 hosted trial matched one synthetic receipt after approval. A fresh session retrieved it, retries preserved versions and an unauthorised reviewer was refused. [Trial](https://github.com/alfie-far/AttackYourself/pull/19) | Operator-started, fixed comparison. Returning a result in a new session demonstrates retrieval. |
| Independent validation | Offline invocation simulation with a positive control. A separate permission lab implements prediction and independent verification. [Simulation](https://github.com/alfie-far/AttackYourself/pull/14) · [Lab](https://github.com/alfie-far/AttackYourself/pull/13) | Live lab verification was pending in the reviewed record. General exercise orchestration remains a design. |

The accepted v0.1 design distinguishes a pause under the original deadline from deferral and a newly admitted successor. It also accepts selective escalation when interpreting available evidence could change the answer. Routing performance, retrieval, context handling and economics remain research questions. The five architectural planes and four perspectives describe responsibilities and leave implementation choices open. [Cognitive kernel](../investigation-cognitive-kernel-v0.1.md) · [Architectural planes](../../docs/REFERENCE-ARCHITECTURE.md#architectural-planes) · [Four perspectives](../../docs/architecture/INVESTIGATION-EPISODES.md#four-logical-topologies)
