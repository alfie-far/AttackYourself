# Correlate v0.1 · When does a conclusion need another look?

**27 December 2026 · design and offline example.** [Project record](../../AttackYourself-Perceive-Correlate.md) · [Glossary](../../../domain/GLOSSARY.md) · [Observation v0.1](../../observation/v0.1/README.md) · [Investigation episodes](../../INVESTIGATION-EPISODES.md)

**Continuously maintain the validity of our security knowledge about an evolving environment.**

A conclusion can guide a decision while the evidence it relies on still applies
and observation coverage is adequate for the question. Keep the original
assessment as a historical record. If a premise might have changed, suspend
reliance on that conclusion for the affected scope until the question is settled.
A new, validated assessment can reaffirm, narrow or contradict it.

## One change, two different consequences

Suppose a reporting Lambda uses role R and reads from bucket B. Yesterday we
assessed two questions. Can the function write to B? Who can assume R?
Today we receive a late CloudFormation event about R.

| Evidence available | Lambda write assessment | Role trust assessment |
| --- | --- | --- |
| Only `UPDATE_COMPLETE` on R | Need the changed fields | Need the changed fields |
| A complete comparison identifies only a description edit | No effect from this edit | No effect from this edit |
| A complete comparison identifies only a permissions policy revision | Review the write conclusion | No effect from this edit |
| A complete comparison identifies only a trust policy revision | No effect on the narrow question of permissions **once R is assumed** | Review who can assume R |
| The relevant monitoring interval is missing | Record the gap | Record the gap if that interval matters to this assessment |

These are independent examples. A harmless later edit cannot clear an earlier
review. A rollback alone cannot establish either the final policy contents or
what was possible during the interval. Record event time separately from when
we learned of it. Keep an unknown time unknown.

## Four records

| Record | What to preserve | Example |
| --- | --- | --- |
| **Assessment** | Stable question, World revision, subject and target, conclusion, as-of time, evidence pins, limitations, revision and predecessor | At 09:00, the assessed reporting role could not write to B under the stated conditions. |
| **Dependency** | Which exact premise that revision uses, the entity and fact it belongs to, the relied-upon value or version and its evidence | The write assessment relies on R's permissions policy at version 7. |
| **Correlation decision** | Rule revision, assessment revision if any, observation ID and pin, effective interval, matched premises, reason and disposition | A change to R's permissions policy warrants another check. The effect on writes is unknown. |
| **Investigation mandate** | A bounded question, affected scope, decision and evidence references, permitted capabilities, budget, deadline and stop condition | Compare the cited versions for this Lambda, role and bucket. Stop with an answer or an explicit evidence gap. |

A dependency means **this assessment used this premise**. It does not assert
that the premise alone caused the outcome. An environmental edge such as
“Lambda uses R” establishes relevance only after the identity and relationship
are evidenced. A decision to review never establishes a new permission.
A draft mandate carries no execution authority. Policy and budget admission
belong to the separate investigation boundary.

## How to persist the graph

Store each dependency as an edge from an assessment revision to a versioned
fact. Keep an index in each direction. Forward lookup explains an assessment.
Reverse lookup answers which assessments depend on the changed fact.

```mermaid
flowchart LR
    A["Write assessment v1"] --> B["Lambda role binding"]
    A --> C["Role permissions v7"]
    A --> D["Bucket policy v4"]
    E["Trust assessment v1"] --> F["Role trust policy v2"]
    G["Permissions revision observed"] --> C
```

Look up `(world, entity, fact)` using the stable fact identity. Keep its old
value on the edge. Searching only for the *new* version would miss everyone
depending on the old one. When the changed field is unknown, look up
`(world, entity)` and record the missing comparison. Never join environments
by resource name alone. Distinguish replacements from edits.

The first implementation can use indexed rows. Consider a graph database when
real questions need multi-hop traversal that these lookups cannot serve well.
A production design must retain the historical assessment, append decisions
and maintain a rebuildable view of which revisions are current. If a late
correction resolves a gap, append the new decision and link what it supersedes.

## Day one in a new environment

Start with a standing question and an evidenced relationship. For example,
an in-scope reporting Lambda has been linked to R, but its write access to B
has never been assessed. A relevant change on R can propose a **baseline**
investigation. The original conclusion is absent. Never invent a failed
assessment to explain this first inquiry.

An empty reverse lookup alone is ambiguous. A missing identity binding needs
evidence. An incomplete index needs recovery. An unrelated event needs no
case. Allow a first inquiry only when an explicit discovery rule matches a
known subject, a question and an eligible trigger. Coalesce repeated triggers
for that open question. Preserve the decision for each distinct input.

## Acceptance exercise

Run `python3 -B example.py` and `python3 -B -m unittest -v test_example` from
this directory. The example uses Python 3.11+ and SQLite. The tests check
reverse lookup, selective review, a missing baseline, missing evidence,
late and duplicate inputs, conflicting duplicates, scope and reopening the
journal. It makes no network or model calls.

The `reliance` view derives a status for each assessment. A review takes
precedence over an unresolved gap. Otherwise the status is unchanged, meaning
only that no input in this exercise challenged the stored conclusion.
The demo deliberately leaves gaps open. Evidence that rules out one change
cannot silently settle another.

The [example](./example.py) uses the synthetic `obs-101` from Perceive and
illustrative, explicitly scoped policy comparisons. The comparisons are
assumed inputs. A live adapter would have to resolve the evidence, prove the
entity binding and establish which fields actually changed. Perceive's current
status events alone cannot provide that comparison.

This is a small executable specification. It holds one assessment revision
per question for a single replay, uses a fixed, trusted fixture catalogue and
leaves mandates in draft with zero permitted calls. It does not implement a
production assessment writer, revision rollover, automatic case closure,
an AWS subscriber or an investigator.
