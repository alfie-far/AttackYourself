# AttackYourself Observation Contract v0.1

**Accepted design · 26 December 2026**

[JSON Schema](./observation.schema.json) · [Five examples](./examples.json) · [Synthetic evidence](./evidence.json) · [Conformance tests](./test_contract.py) · [Project record](../../AttackYourself-Perceive-Correlate.md)

An observation is an immutable, time-bound, attributable record of something a source reported about one or more identifiable entities, within a known scope and subject to known limitations.

**Can a reader who knows nothing about AWS connect reports from three services about the same bucket?** Yes, if every producer identifies the bucket consistently and says what it saw. A specialist can then inspect the source details to work out how much those reports establish. This contract defines that exchange inside [Perceive](../../AttackYourself-Perceive-Correlate.md#perceive-owns-reconnaissance). The examples run locally. The hourly publisher still writes `environment.json` v1.

## Read one observation at two levels

In [`obs-102`](./examples.json), a session tried to read an object. The source reported a denial.

| Reader | Fields used | What the reader can say |
|---|---|---|
| General | `kind`, `facts`, `subject`, `related`, `coverage` | Session `p2` was denied one read of object `o7` in bucket `b1`. |
| Specialist | `detail.schema`, `detail.data` and the record at `source.reference` | CloudTrail recorded S3 `GetObject` with `AccessDenied`. |
| Investigator | Further, independently verified evidence | Which control caused the denial remains open. This record cannot establish that every read would fail. |

A **classification** might label the record “denied read”. **Correlation** can link it to the bucket inventory and configuration item. From the event times we can **infer** that the role update preceded the denied read by five minutes. A **conclusion** about why access was denied needs evidence of the relevant controls. Store each interpretation separately with its inputs and rule or assessment version. A new interpretation leaves the observation intact.

## Five design principles

1. **Source independence.** A reader can group observations by entity, time and category without branching on a service name.
2. **Progressive interpretation.** Start with the common fields. Read a known detail schema when the question needs it, then check the preserved source.
3. **Stable entity identity.** Join on the [World revision](../../WORLD-MODEL.md) and entity reference. Reuse an identity only when the mapping is established.
4. **Evidence preservation.** Keep the exact source version, timing and blind spots. Record a correction separately and link it to what it supersedes.
5. **Independent extensibility.** A producer can publish a new detail version without changing the common vocabulary or breaking existing readers.

The design borrows the separation of context and data from [CloudEvents](https://github.com/cloudevents/spec/blob/v1.0.2/cloudevents/spec.md), a common security vocabulary from [OCSF](https://github.com/ocsf/ocsf-schema), explicit references from [STIX 2.1](https://docs.oasis-open.org/cti/stix/v2.1/os/stix-v2.1-os.html) and entity relationships from the [Open Asset Model](https://github.com/owasp-amass/open-asset-model). The wire format is local to AttackYourself. It makes no compatibility claim.

## What producers supply

The [schema](./observation.schema.json) defines the closed core. Only `detail` is optional at the top level. Use UTF-8 JSON with unique property names. Validate timestamps with date-time format checks enabled.

| Fields | Meaning |
|---|---|
| `schemaVersion`, `id` | `"0.1"` and a stable observation ID. Reuse the ID when delivering the same record again. |
| `worldRef` | A pinned World such as `lab@7`. Its trusted definition binds the authorised scope. For these fixtures that means one synthetic account and Region. |
| `kind` | `state` for a snapshot, `activity` for an event, `relationship` for a reported link, `measurement` for a reading, `report` for a source assertion or collection result. |
| `subject`, `related` | One primary `type:id` and zero or more `{role, ref}` pairs. Roles are `actor`, `target`, `container`, `owner` and `dependency`. Use `[]` when there are none. |
| `occurredAt` | Event or effective time reported by the source. Use explicit `null` if unknown. A snapshot cannot tell us when the observed state began. |
| `observedAt`, `ingestedAt` | When the collector captured the record and when it first entered the observation store. All three times use UTC with `Z`. Preserve them on replay. |
| `source.kind`, `source.reference` | The reporting source and a pinned evidence reference. A trusted resolver must bind that reference to the exact record and World. |
| `facts` | Directly mapped, string-valued facts. Require `category`. For activity also require `action` and `outcome`. Keep risk, intent, confidence and decisions out. |
| `coverage` | Always state the scope. Optional `status` is `complete`, `partial`, `failed` or `unknown`. Omission makes no completeness claim. Record known `limitations`, required for partial or failed collection. |
| `detail.schema`, `detail.data` | An optional pair. The first names a versioned profile, the second contains its allowlisted source-specific fields. |

The initial categories are `identity`, `access`, `configuration`, `network`, `inventory` and `security`. Actions are `create`, `read`, `update`, `delete`, `execute` and `connect`. Outcomes are `succeeded`, `denied`, `failed` and `unknown`. If the source does not establish an outcome, use `unknown`. If the core cannot express a distinction, preserve it in the profile. Extend the core only when independent consumers need the same meaning.

### Identity and evidence

World, evidence and profile references use `name@revision` with a positive integer revision. The evidence revision is an opaque lookup key. A live resolver would map it to a specific object version and, when needed, a record within it. Never substitute the current object or treat a supplied reference as permission to read it. Refuse unknown scopes, unresolvable pins and conflicting identity mappings. Keep raw secrets and unrestricted payloads out of both layers.

For AWS, check the account, Region and source identity against the authorised World before associating records. Use the full stack ID and logical resource ID for a stack member. Distinguish replacements and reused names. A session and a role have separate identities. Where the mapping is uncertain, retain the source-local identity and leave the proposed join to Correlate.

Assign the ID once per World and source record. For CloudFormation events, match the stack ID and `EventId` across overlapping reads. For inventory, use the stack ID and pinned descriptor version. Two captures with identical contents still represent two observations. The evidence reference always points to the first preserved copy of that observation.

An unfamiliar `detail.schema` can travel with a valid core. A specialist must recognise its exact version and validate the permitted fields before interpreting it. A conflict between detail and evidence calls for review. An unsupported core version requires a compatible reader. JSON Schema alone cannot verify authorship, immutable storage or access rights.

### Coverage and replay

| Input | Treatment |
|---|---|
| Successful, empty inventory | A `state` with `complete` coverage for the named projection and zero mapped resources. No claim about omitted types. |
| Missing page or truncated history | Preserve usable facts with `partial` coverage and the gap. A negative answer needs complete coverage of the question. |
| Failed collection | Preserve the collector's failure as a `report` with failed status, failed outcome, limitations and its own receipt. Leave the previous snapshot intact. Silence alone is a missing capture. |
| Denied request | A source can successfully observe a denial. `facts.outcome` describes the request. `coverage` describes what was observed. |
| Repeated delivery | Audit each delivery. Apply an identical `(worldRef, id)` once. Flag conflicting content under the same identity. |
| Late event | Use its event time to revisit the affected interval. Preserve the prior decision and link any revision. Never substitute arrival time for a missing event time. |

## Run the three-source check

From the repository root, run `uv run docs/architecture/observation/v0.1/test_contract.py -v`. Alternatively use Python 3.11+ with `jsonschema` 4.18 or later in the 4.x series. The tests read local fixtures and make no AWS or model calls.

1. **Hide every `detail`.** Group the [examples](./examples.json) by `(worldRef, subject or related.ref)`. For `lab@7` and `storage.bucket:b1` expect inventory `obs-100` and `obs-104`, access `obs-102` and configuration `obs-103`. The role event belongs to the stack group. No link between that role and the denied session has been established.
2. **Restore the details.** Resolve each reference in [the fixture evidence](./evidence.json). This file contains two v1 descriptors and selected synthetic source fields. The aliases, timestamps, counts and records are illustrative. The [Sydney comparison](../../AttackYourself-Field-Notes.md#observed-in-sydney-on-6-december-2026) is a separate historical result.
3. **Replay in reverse and repeat.** The grouping stays the same. Both snapshots show one bucket and no mapped Lambda functions. A role event occurred at 09:15 UTC between the 09:00 and 10:00 captures. It arrived at 10:02. The example establishes one recorded role update. Whether permissions changed remains unknown.

One event cannot establish a complete history. The [retrospective scorer](../../../../AttackYourself/packages/investigation/inventory-lab/history.py) requires the event history to reach the left boundary before it scores a window. Given only `obs-101` it leaves the window unscored.

| Specialist profile | Recover from the source | Limit |
|---|---|---|
| `aws.cloudformation.inventory@1` | [v1 descriptor](../../../../AttackYourself/packages/investigation/stack-description/refresh.mjs) capture time, mapped counts and unsupported row count | An unsupported row does not identify a role. |
| `aws.cloudformation.stack-event@1` | [Stack event](https://docs.aws.amazon.com/AWSCloudFormation/latest/APIReference/API_StackEvent.html) ID, stack, logical resource, type, status and timestamp | `UPDATE_COMPLETE` applies to that resource event. A later rollback remains possible. |
| `aws.cloudtrail.get-object@1` | [S3 data event](https://docs.aws.amazon.com/AmazonS3/latest/userguide/cloudtrail-logging-s3-info.html) name, request, error and event time | One recorded request cannot establish logging coverage for an interval. |
| `aws.config.configuration-item@1` | [Configuration item](https://docs.aws.amazon.com/config/latest/APIReference/API_ConfigurationItem.html) type, status and recording time | `OK` says nothing about the bucket's compliance. Recording time does not establish change time. |

## Compatibility and next proof

The existing [experiment validator](../../../../AttackYourself/packages/investigation/src/contracts.mjs) requires a non-null `occurredAt`. Its [labelling rules](../../../../AttackYourself/packages/investigation/src/labelling.mjs) match source-specific kinds. Keep that experiment and both existing v1 readers intact. A future adapter must validate this contract separately and use versioned rules for the new vocabulary. Never manufacture a timestamp to satisfy the old validator.

The next proof is a replay from actual version-pinned evidence through two independent readers. Check an empty capture, incomplete history, conflicting duplicates and a late event against the [historical comparison](../../../../AttackYourself/packages/investigation/inventory-lab/HISTORY.md). These tests exercise the contract only. Live ingestion, correlation, case activation and managed memory remain separate work.
