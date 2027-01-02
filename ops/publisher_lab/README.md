# Isolated publisher trial

Use this only for a separately authorised, tagged Sydney lab. Nothing in this
directory modifies the existing publisher, agent, schedules, journal or readers.
The comparison and admission rules live in [Correlate](../../correlate/README.md).
The [acceptance contract](../../_bmad-output/plan-publisher-assessment.md)
precedes the implementation.

## Release gates

Run the following at the repository root with a private directory outside Git.
The build creates local packages. The CloudFormation templates default to a
disabled clock, zero investigation budget and a disabled agent.

```sh
umask 077
lab=$(mktemp -d)
python3 -B -m unittest discover -s correlate/tests
python3 -B -m unittest discover -s ops/publisher_lab
(cd AttackYourself/app/AdversaryAgent && npm ci && npm run build && npm run test:hosted)
bash ops/publisher_lab/package_agent.sh "$lab/agent-node.zip"
python3 -B -m ops.publisher_lab.package_controller "$lab/consumer.zip"
python3 -B -m ops.publisher_lab.infra agent > "$lab/agent.json"
python3 -B -m ops.publisher_lab.infra controller > "$lab/controller.json"
cfn-lint -r ap-southeast-2 -t "$lab/agent.json" "$lab/controller.json" ops/publisher_lab/{storage,replica}.json
```

1. Verify the owner with STS, the exact region and world, test authority, spend
   ceiling, stop time and cleanup plan. Tag every stack with a unique trial,
   environment, project and expiry. Use a short prefix like
   `AYPublisher-YYMMDD-HHMM`, substituting digits. Never promote lab stacks.
2. Create two [versioned private buckets](storage.json) in separate stacks.
   Use the **Store** stack as the observed stack. Its bucket holds the unchanged
   [observer package](../observer/release.py) at `releases/replica.zip` and the
   replica inventory only. The **Cases** stack holds the controller and agent
   releases, pinned change note, ledger, slots and case records. Keep the two
   buckets distinct. Check each object version, owner, size and checksum.
3. Deploy [Replica](replica.json) at baseline with the observed stack ARN,
   inventory bucket, package version and exact object key. Build private
   `approval.json` from reviewed deployment intent, stack outputs and the
   separately verified policy resource identity. Use logical names Refresh,
   RefreshRole and RefreshGrant. Compare the role ID with IAM, stack membership,
   package hash, binding, function environment, policy and schedule independently.
   Preserve the canonical approval digest outside the ledger. Never accept drift
   as a new approval.
4. Supply the [fixed, synthetic note](../../correlate/investigate.py) in Cases
   at `publisher-control/change-note.json`. It supplies context for one review
   question. It cannot authorise a grant. Upload the isolated Node package at
   `releases/agent-node.zip` and use the digest key printed by the Python
   packager for the consumer. Pin all three object versions. The agent stack
   uses a distinct runtime name with underscores. Verify the DEFAULT endpoint,
   live version, code, environment and execution role. Only a separately
   authorised case permits Enabled=true on the agent and Budget=1 on the consumer.
5. Bind controller parameters to the two stacks, release versions, approval JSON
   and digest, replica code SHA-256 (base64), specific role, function, object
   and runtime ARNs. Set Start to a future UTC five-minute boundary and End to
   one second before the following day's boundary, both with millisecond precision.
   Set State=ENABLED only for the timed run. Verify the named schedule, its
   group, target, dates, retry limits, function hash and concurrency. Before
   Start invoke the consumer once with `{"shadow":true}`. Check slot -1,
   complete evidence, approved facts and zero dispatches. Stop on a mismatch.

## Observe and exercise

The scheduler passes its scheduled time to the consumer. There are 288 distinct
windows. Each can complete once. Every twelfth slot checks code, binding,
destination and the allowed grant shapes before invoking the replica. A versioned
read of the exact object supplies the inventory receipt. Preflight checks and
invocation are separate operations, so keep external writers out of this lab.
Do not claim a continuous history from these point comparisons.

The consumer queries only deployments and role-updates. It follows in-scope
native event links back to the original observation and verifies the projection.
It resumes each bounded pass and rewinds for late events. It deliberately
withholds new function notices for one pass and repeats verified deliveries
locally. Missing feed data is recorded separately from direct read quality.
Read-only polling cannot show that an unobserved intermediate state was safe.

Confirm the baseline and first real inventory version before changing only the
replica's Stage parameter. First choose **description**. Wait for a complete
comparison that retains v1. Then choose **additional-key**. This grants the same
role one additional, unused object in Store. It must never write there. Only an
eligible and unresolved review of this exact change can earn one proposal. The
case budget is single use, including failed or ambiguous dispatches. Confirm the
next comparison actually uses v2 and the independent trust control stays on v1.
If a signal is late or the model fails, preserve the failure. Never manufacture
a second paid attempt to complete the exercise.

The checkpoint is a single-writer SQLite file in versioned S3 with conditional
writes. The controller checkpoints before waking AgentCore. It deliberately
discards a successful transport reply and then validates records in private
storage. This exercises a lost acknowledgement, not an actual service outage.
An unconfirmed claim remains uncertain. A versioned closure fences later calls.
A hard crash may leave the checkpoint without a matching slot file. Inspect both.
The authorisation limit is enforced with a finite schedule, scoped calls,
timeouts, maximum output tokens, a durable reservation and a conditional claim.
These controls do not impose a billing-service dollar limit.

## Audit and retire

From a fresh process, verify the external pin, get the latest version and checksum
of `trial/ledger.sqlite`, and use a new local copy with owner-only permissions.
Keep its original bytes. Compare against independent scheduler and Lambda
traces, versioned manifests, the Perceive source and projections, and case records.

```sh
python3 -B -m ops.publisher_lab.audit "$lab/approval.json" "$lab/ledger.sqlite" "$start" "$pin"
python3 -B -m correlate report --mode trial --approval "$lab/approval.json" \
  --store "$lab/ledger.sqlite" --export "$lab/history.json"
```

Read `results` as durable outcome records. Only `checked` counts accepted proposals.
`inconclusive` counts a result without a validated proposal. A cancelled case
can coexist with a supported deterministic assessment. The first deployed
runtime did not record the exact rejection cause. Newer code stores one of
seven bounded reason codes for a rejected response, without provider text.
Never infer the original cause from its token count.

Check 288 elapsed slots and 24 distinct inventory versions. Investigate every
gap, late or duplicated receipt, open question, missing slot artefact and
unvalidated proposal. Check model usage against the actual receipt. Reconcile
attributable charges with the agreed cap, leaving missing charges unknown.
A completed schedule alone cannot satisfy operational acceptance.

At the authorised end, preserve a private audit export before removing evidence.
Confirm the STS account, region, original stack IDs and trial tags again. Stop
the controller first. Remove only the trial runtime and replica. Check for
trial-owned logs and schedules and remove any leftovers after archiving them.
List all versions and delete markers in both verified lab buckets. Stop if
unrelated objects appear. Remove only lab objects and their versions, then the
two storage stacks. Verify removal independently. Never delete from Perceive.
