# AttackYourself | Field notes

**26 December 2026 · Security operating model**

[Architecture and decisions](./AttackYourself-Perceive-Correlate.md) · [Investigation episodes](./INVESTIGATION-EPISODES.md) · [Agentic cognition](./AGENTIC-COGNITION.md)

## When should we revisit a security conclusion?

A deployment can change what we know about a workload while its inventory stays the same.

### The six-stage loop

```mermaid
flowchart TD
    P["Perceive"] --> C["Correlate"]
    C --> I["Investigate"]
    I --> V["Validate"]
    V --> R["Respond"]
    R --> L["Learn"]
    L --> P
    classDef current fill:#006B61,stroke:#006B61,color:#ffffff
    class P,C,I current
```

**Security cognition** sits at the centre of the loop. It brings together knowledge and context, memory and evidence, policy and governance.

The current focus is **Perceive, Correlate and Investigate**.

### Observed in Sydney on 6 December 2026

| Time (AEDT) | Observation |
|---|---|
| 8.15 pm · First capture | One mapped Lambda function and no mapped S3 buckets. |
| Between captures | CloudFormation recorded an IAM role update and a stack rollback. |
| 9.15 pm · Next capture | The inventory still showed the same function and no mapped buckets. |

**What the evidence supports.** The collector tracked two resource types in one stack. The event history established that a deployment took place. Whether effective permissions changed remained an open question.

The [comparison](../../AttackYourself/packages/investigation/inventory-lab/HISTORY.md) was retrospective. Continuous reassessment is the proposed next capability.

## One observation, two readers

Try the [Observation Contract v0.1 exercise](./observation/v0.1/README.md#run-the-three-source-check) with synthetic records from three services.

1. Hide the specialist details. A session was denied one read of an object. Its bucket reference connects the request to both an inventory and a configuration record.
2. Reveal the source details. CloudTrail recorded `GetObject` with `AccessDenied`. The configuration record contains no bucket policy.
3. Ask whether the earlier role update caused the denial. The evidence identifies neither the responsible policy nor a link between that role and the session. Leave the cause open.

## One role, three possible decisions

Suppose an earlier review found that a reporting workload had read-only access to a bucket. The following examples are a proposed test.

| New observation | Decision | Why |
|---|---|---|
| Only the role description changed. | **Keep the assessment.** | The earlier conclusion did not depend on the description. |
| A policy used in the assessment has a new revision. | **Reopen the question.** | The previous evidence may no longer support the conclusion. |
| The source cannot supply the relevant policy version. | **Record a gap.** | The investigator cannot settle the question from the available evidence. |

### What each part contributes

1. **Reconnaissance.** Collect inventory and activity. Retain the scope, source, time and exact evidence version in S3.
2. **Correlation.** Link the change to the resource and the premise behind a prior decision. Record why a review is due.
3. **Investigation.** Give AgentCore a specific question and a limit. Use prior experience to choose checks. Cite the evidence for the answer.

> Memory guides the next question. Evidence supports the answer. Policy determines what is allowed.

[Acceptance](./AttackYourself-Perceive-Correlate.md#evidence-required-before-we-call-it-ready) requires one trace from capture to case outcome, plus a replay with no new inference.
