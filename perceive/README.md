# Perceive in Sydney

[Observation Contract v0.1](../docs/architecture/observation/v0.1/README.md) ·
[Architecture](../docs/architecture/AttackYourself-Perceive-Correlate.md) ·
[Glossary](../docs/domain/GLOSSARY.md)

## Acceptance criteria

1. A source produces a scoped, attributable v0.1 observation with a stable identity,
   UTC times, explicit coverage and a digest binding it to preserved evidence.
   A repeat keeps the first copy. A conflicting repeat fails visibly.
2. Read two real versioned inventory snapshots and their stack history independently.
   Also collect regional CloudFormation status changes and recent CloudTrail management
   writes. Test a new stack, a resource change and a change outside CloudFormation.
3. A durable journal distributes inserts to a timeline reader and a specialist reader.
   Replay the same evidence out of order without querying the sources or invoking a model.
4. Check duplicates, a late event, missing evidence, stale inventory, partial history,
   monitor health and recovery. Verify actual scheduled and event-driven output in AWS.
   A quiet interval must never be counted as proof that nothing changed.

This is passive observation in the configured development account and Region.
It leaves the existing hourly publisher and v1 readers intact. Case activation,
agent invocation, remediation and a 24-hour reliability trial are separate work.

## Where to look

Open [DynamoDB in Sydney](https://ap-southeast-2.console.aws.amazon.com/dynamodbv2/home?region=ap-southeast-2#item-explorer?table=AttackYourselfObservationFeed).
Choose **Explore items → Query** on `AttackYourselfObservationFeed`, enter a
`channel` below and sort descending by `position`. Times are UTC. Position uses
event time when known, otherwise capture time, then the ID. A late event can
appear further down the list. Compare `ingestedAt` with `occurredAt`.

| Channel | What to check |
| --- | --- |
| `timeline` | Every accepted observation, using only the shared fields |
| `deployments` | CloudFormation stack and resource status transitions, including rollbacks |
| `role-updates` | Recorded `AWS::IAM::Role UPDATE_COMPLETE` events, without any assertion that effective access changed |
| `cloudtrail` | Regional management write API calls, operation, named targets where available, recorded errors |
| `inventory` | Counts of mapped Lambda functions and buckets in the one configured stack |
| `health` | Per-source polling windows, new and duplicate counts, gaps and latest inventory time |

Query `AttackYourselfObservations` by the same `id` for the contract JSON in
`body` and the retained, allowlisted source projection in `evidence`. The reference
binds that projection to the World by digest. The inventory evidence carries the
exact descriptor version and document digest. Status events from the two
CloudFormation interfaces have different identities. Never add their counts
together as a count of independent changes.

## Scope and timing

- EventBridge forwards native CloudFormation stack and resource status changes
  from the configured account in Sydney. These are individual notifications.
  The account-wide feed has no historical backfill promise.
- Every five minutes the collector reads a three-hour overlap of S3 descriptor
  versions and CloudFormation events for the publisher's observed stack. Twelve
  pages per source is the limit. A snapshot older than 90 minutes, missing versions
  or history that cannot reach the left boundary produces a visible gap.
- The same poll reads the last 30 minutes of regional CloudTrail Event History
  for management writes (`ReadOnly=false` and `AwsApiCall`). It stops after ten
  pages of up to 50 events each and reports truncation. Coverage is always partial.
  Source delivery is asynchronous. An event that arrives outside the overlap,
  a read, a data event, a global service event recorded elsewhere or a change in
  another Region can be absent. Config recording and trails are left unchanged.
- Request values, user data, credentials, raw event payloads and policy contents
  are excluded from the journal. Target names are limited to selected SSM,
  CloudFormation, Lambda, SQS, S3 and DynamoDB fields. An error-free API record
  alone cannot confirm final resource state. Actor identifiers are hashed.
- The journal uses conditional writes. First receipt wins and a conflicting
  payload raises an error. DynamoDB Streams sends inserts to a single Lambda
  hosting two deterministic readers. Each has a stable channel and sort key.
  They share a retry boundary. An inserted observation is independent of AgentCore.
  Both tables use 31-day TTL from first ingestion. Expiry is asynchronous. This
  is application-level immutability within retention, not regulatory WORM storage.

## Operations

`AttackYourselfPerceiveAccess` owns the retained tables, encrypted failure queue,
log groups and scoped roles. Render it with `python3 -B ops/perceive/infra.py access`.
Use the existing `StackDescription` outputs `DescriptorBucket` and `DescriptorKey`
for `Bucket` and `ObjectKey`, and the full observed stack ARN for `Observed`.
The separately trusted GitHub workflow can manage only the runtime stack and the
two named functions. It may pass their two pre-existing roles to Lambda. It cannot
create or edit IAM roles. Runtime code changes can use those roles' permissions.

On qualifying merges [the workflow](../.github/workflows/perceive.yml) deploys
`AttackYourselfPerceiveRuntime` using CloudFormation and compares both live handlers
with the tested source. It checks each table's status. After initial deployment,
install `AttackYourselfPerceiveWiring` from `python3 -B ops/perceive/infra.py wiring`.
Updates to access and wiring use separately reviewed operator change sets.
Revert a faulty runtime through a tested PR. Check stack state and the failed
event before a retry. Local checks use Python 3.11+ with `jsonschema` 4.x and
`python3 -B -m unittest discover -s perceive/tests -v` from the repository root.

Look for `AttackYourselfPerceive` in [CloudWatch alarms](https://ap-southeast-2.console.aws.amazon.com/cloudwatch/home?region=ap-southeast-2#alarmsV2:).
Three missing five-minute success periods, Lambda errors, failed EventBridge
invocations, stream age above five minutes and visible failure messages are
monitored. Alarms have no external notifications. Logs expire after 14 days.
An async failure queue can contain original events. Restrict its readers.
Inspect `AttackYourselfPerceiveFailures` before its 14-day expiry. A failed
stream batch can contain just a locator. Use the journal for recovery.

For a missed poll, invoke `AttackYourselfPerceiveCollector` with `{"mode":"poll"}`
after resolving the cause. A bounded historical invocation accepts
`{"mode":"history","start":"2026-12-06T09:00:00Z","end":"2026-12-06T10:30:00Z"}`
for the configured stack only, up to three hours, open left and closed right.
Compare counts, references and any gaps. Replaying journal rows through
`readers.views` needs no AWS credentials or model. Keep private data outside Git.
