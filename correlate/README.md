# Maintaining the publisher assessment

[Project record](../docs/architecture/AttackYourself-Perceive-Correlate.md) ·
[Correlation v0.1](../docs/architecture/correlation/v0.1/README.md) ·
[Glossary](../docs/domain/GLOSSARY.md) · [Perceive](../perceive/README.md)

A reviewer can ask whether the publisher still uses the approved execution role
and inventory destination, and whether the role's positive identity-policy grants
for `s3:PutObject` name only that object. A second assessment tracks the approved
role's trust document digest. The first question assumes the role has already
been assumed. Neither conclusion establishes effective access.

## Reproduce the offline day

Use Python 3.11+ on a local POSIX filesystem. From the repository root, run the
following commands. The two CLI processes share only the private directory.
Neither requires cloud credentials, a model or third-party Python modules.

```sh
python3 -B -m unittest discover -s correlate/tests -v
trial=$(mktemp -d)
python3 -B -m correlate rehearse "$trial"
python3 -B -m correlate report --mode simulated --approval "$trial/approval.json" \
  --store "$trial/trial.sqlite" --export "$trial/history.json"
(cd AttackYourself/app/AdversaryAgent && npm run build && npm run test:hosted)
```

The agent tests use the package's installed dependencies. The contract test runs
the Python controller with simulated service clients, sends its actual payload
and pinned records through the TypeScript handler with a mocked Converse call,
then has Python validate the resulting records. The original example still runs
with `(cd docs/architecture/correlation/v0.1 && python3 -B example.py && python3 -B -m unittest -v test_example)`.

Expect **288 simulated five-minute slots**, 286 reads, two missed slots, one
incomplete IAM page, a delayed event, duplicate deliveries and one simulated
reservation. The caller times out after the mock runtime writes its outcome.
After a failed retrieval and restart it reads that outcome without retrying
inference. The simulated recovery takes 11 seconds. A separate test leaves an
attempt with no outcome ambiguous indefinitely. Actual offline spend is zero.
The rehearsal does not run for 24 hours and cannot demonstrate unattended service.

## Follow a decision

The full export is private. It contains subject identifiers and facts. Keep it,
the approval file, source records and the SQLite store outside the repository.
The CLI creates a new export only. Use a fresh filename on subsequent runs.

1. Start with `history.trial` and `history.assessment`. Check the reviewed scope,
   question, revision, predecessor, evidence ID, decision time and limitations.
   The trust conclusion records a digest. It does not interpret principals.
2. Follow `history.dependency` by question and revision to each relied-upon
   value. The reverse index uses World, entity and fact across revisions.
   `current` selects the head per question. Search by the stable entity and
   fact even when the observed value changed.
3. Join `decision.input` to `receipt.id`. For journal records inspect the
   original source reference, proof, occurrence, observation and ingestion
   times. Arrival at the local writer and decision time are separate. For
   scoped reads inspect `started`, `as_of`, `facts` and `gaps`. Selected grants,
   document digests, managed default versions and pagination counts are retained.
   Raw policy documents, unrelated environment variables, caller prompts and
   model text are excluded.
4. Compare `outstanding`, `resolution` and `current`. An unchanged comparison
   explains just that input. A revision advances only through an explicit
   resolution covering every open decision on that question with a fresh,
   complete scoped read. Historical gaps survive. A rollback notification
   cannot close a decision. A missing reverse index blocks discovery.
5. For an admitted case, inspect `case_log` in order. The reservation links the
   current revision, exact decision IDs, before and after point digests, journal
   pin, operation evidence, reviewed note version, read capability and deadline.
   The dispatch identifies the runtime session and mandate version. A checked
   result separates the untrusted recommendation from the verified operation
   and grant facts. Neither the note nor the result can modify approval.
   `activity` includes delivery gaps, missed slots and failed retrievals.

For the offline day, compare the first two write revisions after the missing
page was resolved. The later policy event is evaluated against revision 2.
The changed permission is published as a scoped negative conclusion in
revision 3. It remains distinct from the control and from the subsequent
return to the original grant. A supported assessment may describe drift.

## Prepare a reviewed scope

The authority file is independently prepared by the reviewer. Do not generate
approval from discovery, a reported destination, or the latest observation.
The rehearsal's example uses fictitious data and has no authority. Supply a JSON
object with exactly the fields below. The approval pin is the SHA-256 of the
canonical JSON used by Perceive. Compare it with the independently reviewed pin
before each run. A changed approval requires a new trial.

| Keys | Reviewed meaning |
| --- | --- |
| `review`, `account`, `region`, `world` | Review reference, 12-digit account string, Region and `aws-<account>-<region>@1` |
| `publisher_stack`, `observed_stack` | Two different full CloudFormation ARNs, including each stack UUID |
| `function_arn`, `function_logical` | Exact unqualified publisher Lambda ARN and its publisher-stack logical ID |
| `role_arn`, `role_id`, `role_logical` | Approved IAM ARN, immutable RoleId and publisher-stack logical ID |
| `policy_logical`, `policy_physical` | Separate `AWS::IAM::Policy` resource's logical and physical IDs |
| `object_arn` | Exact `arn:aws:s3:::<bucket>/stack-descriptions/<observed-name>/<observed-uuid>/environment.json` |

A role name can be reused. The read adapter requests only the approved role and
checks both its ARN and RoleId before and after reading its policies.
A failed recheck discards the role evidence. Page counts describe provenance
and do not change a premise. Conflicting simultaneous reads suspend affected
reliance until a later read and explicit resolution. It compares the four
publisher environment fields, including the observed stack ARN and owner. The
reader requires complete, nonrepeating inline and attached pagination, checks
each attached default version, and stops at 64 pages per listing. It recognises
case-insensitive positive action patterns, wildcard targets, other named
objects, the approved object and absent grants. Conditions, negated elements,
denies and unsupported syntax cause a gap. It cannot prove an atomic snapshot,
S3 behaviour, policy evaluation, or continuity between reads.

## Read-only shadow run

Use only an explicitly approved isolated account, journal and read budget. Put
the approval in an owner-only directory on a private volume (directory mode
0700, files 0600). Use an approved profile and a Python environment with
`boto3` for the live adapter. Scope the client to the reviewed Region, account,
table, publisher stack, function, role and relevant policy versions. It needs
caller identity, DynamoDB table description and scan, CloudFormation
ListStackResources, Lambda GetFunctionConfiguration, IAM GetRole,
ListRolePolicies, GetRolePolicy, ListAttachedRolePolicies, GetPolicy and
GetPolicyVersion. The adapter can scan at most twelve 100-item pages per
poll. Confirm scanning this journal is permitted. Start with one slot.

```sh
python3 -B -m correlate shadow --approval "$private/approval.json" \
  --store "$private/shadow.sqlite" --journal "$journal_table" \
  --reviewed-scope "$reviewed_pin" --authorised-isolated-reads \
  --slots 1 --freshness 900 --establish
python3 -B -m correlate report --mode shadow --approval "$private/approval.json" \
  --store "$private/shadow.sqlite" --freshness 900 --export "$private/first-review.json"
```

An established baseline requires a verified binding and complete evidence.
Without `--establish` an eligible trigger can propose a baseline only. Inspect
`failed`, `journal-scan` and `journal-gap` activity even when the command exits
normally. A scan cursor survives restarts. Each completed pass rewinds because
a time watermark can skip late deliveries. A scan is neither a point-in-time
table snapshot nor a promise of complete notification coverage. An unavailable
journal does not prevent an independent scoped read.

For an approved observation period, rerun the shadow command without
`--establish`, using `--slots` from 1 through 288. Slots start five minutes
apart. The default freshness limit is 900 seconds, frozen per trial.
Overdue slots and failed calls remain visible. An external supervisor must
also check for complete process loss. The shadow path cannot dispatch a case.

To review or promote a successor from a single trusted controller, load
`Approval.load(path)`, open `Store(path, approval)` and inspect `db.report()`.
Retain the reviewed IDs from `db.open("writes")` or `db.open("trust")`.
After the new point is observed, verify its comparison and the **entire** open
set, including any new review decision. Pass the exact reviewed list and
point ID to `db.resolve(question, reviewed_ids, point_id)`. Publication,
successor dependencies and resolution links commit together. A stale list,
a newer unresolved input or an unsupported read blocks publication. Keep a
human decision separate from collection and model output.

## Runbook for a separate authorised lab trial

See the [isolated AWS trial](../ops/publisher_lab/README.md) for packaging, scheduling, independent audit and cleanup.

1. Obtain written scope, isolated replica identifiers, independently reviewed
   approval, named journal and private case storage, test window, permitted
   changes, cleanup owner, retention, model release and spend ceilings. Keep
   the ordinary publisher and its inventory untouched. Stop on identity drift,
   incomplete reads, uncontrolled retries or expired authority.
2. Use a single supervised writer with durable private storage. Record the
   intended UTC start, 288 expected slots and end boundary. Call
   `db.activity("schedule", start=utc_start, slots=288)` once. The report
   counts an unobserved slot as pending until its five-minute window ends.
   Enable independent alarms for stale reads, missed schedules, delivery failures, unresolved
   reservations and budget exhaustion. Capture a verified v1 before any test.
   Preserve a real scheduled capture version, both reader projections and the
   exact Perceive journal item. Verify the journal owner and table or stream
   source independently of the item. Retain all traces privately.
3. Prove selectivity with a quiet window and a description comparison. Have
   the separately authorised operator perform only the approved lab exercise.
   The one optional triage case requires an inline policy UPDATE_COMPLETE
   signal, the original role and destination, and a change from only the
   approved object to exactly that object plus `control/unused.json` in the
   same inventory bucket. The same sole inline policy, `InventoryObject`,
   must account for that grant at both reads. A newer relevant receipt
   requires another comparison. The controller must match a unique policy
   event in the publisher's DescribeStackEvents history within 30 seconds.
   It reads at most six pages, links parent statuses by operation ID or client
   request token and leaves an ambiguous terminal status unresolved.
4. Use a separate versioned case bucket with owner checks, restricted readers
   and conditional create-only writers. Pin an independently supplied note
   at `publisher-control/change-note.json` with numeric `version` 1, `scope`
   equal to the approval pin, `kind` equal to `temporary-cutover` and `text`
   exactly matching `NOTE` in [investigate.py](investigate.py). This fixed
   sanitised proposal never authorises the extra object. Other inputs cannot
   select the evidence key or introduce free text.
5. Use the isolated [publisher entrypoint](../AttackYourself/app/AdversaryAgent/publisher.ts).
   The ordinary prompt and synthetic routes do not accept this operation.
   Leave it disabled unless separately authorised. Bind `PUBLISHER_ENABLED=true`,
   `PUBLISHER_OWNER`, `PUBLISHER_BUCKET`, `PUBLISHER_SCOPE` and
   `PUBLISHER_MODEL_ID=amazon.nova-lite-v1:0`. Restrict the runtime principal
   to pinned note and evidence reads, exact per-case reads and listings for
   mandate, closed and outcome, conditional creation of attempt and outcome,
   and the approved regional model. The controller writes the evidence,
   mandate and conditional closure marker under `publisher/<caseId>/`.
   It reads the pinned attempt, outcome and closure marker. Enforce a single
   trusted controller and no overwrites or deletes.
6. Use an explicitly authorised `Store(..., mode="trial")`, and consume
   verified journal rows before each new point. A trusted controller may call
   `correlate.investigate.run(db, clients, s3, runtime, bucket=..., runtime_arn=..., model_id=MODEL, budget=1, deadline=..., note_version=...)`
   before any resolution. Use a timezone-aware UTC deadline within 15 minutes
   and service clients with one attempt and bounded timeouts. A draft has no
   call budget. One local reservation and one durable runtime claim guard the
   single case. The model sees only a fixed projection and note. It can
   prioritise a review of the extra grant, request rollback verification, or
   remain undecided. Its reason, citations and proposed ancestry check must
   match the contract. Deterministic validation independently checks the
   exact current scope, grant, source pins, open decisions and operation.
   Human intent remains unknown.
7. After an uncertain response, keep the reservation. Use
   `recover(db, s3, bucket=..., case_id=...)` to read the durable records.
   An in-deadline result can be recovered later against unchanged evidence
   and open work. A durable inconclusive outcome retains any token counts.
   Missing or invalid records remain ambiguous. Before a local resolution
   call `close(db, s3, bucket=..., case_id=..., status="resolved")` from
   `correlate.investigate` and require its versioned receipt. The marker
   prevents future dispatch. A claim already in flight can still complete.
   Never retry a paid operation
   on the basis of a lost reply. Reconcile notification loss, redelivery,
   timeout and acknowledgement loss within the authorised failure exercise.
   Preserve failed evidence and separately review any resolution.
8. Use a new process and the matching report mode to export the private
   history. Reconstruct the original premise and successor, replay a later
   event against the successor and retrieve the outcome without inference.
   Match every expected slot to independent schedule traces. Report actual
   elapsed time, missed and partial slots, duplicate and delayed arrivals,
   recovery latency, invocation IDs, token receipts and billed spend against
   the ceiling. Tokens alone do not establish a dollar amount. Unbilled or
   unattributed costs stay unknown. Follow the approved cleanup plan.

Operational acceptance requires the isolated subject, complete real 24-hour
trace review and independent fresh retrieval. The local report cannot attest
to these external facts and always leaves operational acceptance false.

## Storage boundary

The POSIX advisory lock protects one local database. The application appends
records and derives current heads, outstanding work and coalesced drafts.
This is neither tamper-proof storage nor a distributed lease. An interrupted
writer can leave an ambiguous remote attempt. Never run independent writers
on copies of the same store. Before expanding, require transactional conditional
writes for heads and open decision sets, shared admission and budget ownership,
immutable evidence retention, a recoverable delivery cursor and measured
concurrency, crash and replay tests.
