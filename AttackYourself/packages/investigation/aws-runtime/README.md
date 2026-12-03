# AWS Investigation Unit

The standalone `InvestigationUnit` stack continuously accepts recorded S3 request outcomes and reassesses the preceding UTC day at 00:05 UTC. EventBridge routes matching events into SQS. Lambda processes the queue and DynamoDB stores evidence and findings. Downstream consumers can subscribe to the table’s stream or read the retained records. Once deployed, the unit runs inside its deployment account independently of a workstation or AgentCore.

## Reading a CloudFormation stack description

The same CDK app offers a separately deployable `StackDescription` stack. Its hourly EventBridge rule asks a dedicated Lambda to read the selected stack’s direct CloudFormation resource summaries. After the last page it writes one JSON object to a private, account-owned, versioned S3 bucket. The CloudTrail unit and its role and bucket parameters are independent. AgentCore’s simulation tool continues to return its authored fixture.

From `AttackYourself/agentcore/cdk`, synthesize the description stack locally.

```sh
npm ci
npm run cdk:investigation -- synth StackDescription --no-lookups
```

For a separately authorized deployment, select the account through the deployment credentials and the Region through the environment. Read the selected stack’s ID once and pass its name and UUID to the description stack.

```sh
export AWS_REGION=ap-southeast-2
stack_id=$(aws cloudformation describe-stacks --region "$AWS_REGION" \
  --stack-name AgentCore-AttackYourself-default --query 'Stacks[0].StackId' --output text)
npm run cdk:investigation -- deploy StackDescription \
  --parameters ObservedStack="${stack_id##*:stack/}"
```

Deploy into the selected stack’s bootstrapped account and Region with one unit of Lambda concurrency available to reserve. The reservation serializes refreshes. The worker passes the unique stack ARN on every page and has permission for `cloudformation:ListStackResources` on that ARN, `s3:PutObject` on the exact descriptor key, and log writes to its own group. The S3 key includes the stack UUID. Selecting a replacement stack requires updating the parameter and gives the replacement its own key. The previous key and its versions remain in the retained bucket.

Use the deployment outputs `DescriptorBucket`, `DescriptorKey` and `DescriptorObjectArn`. Grant a reader `s3:GetObject` and, for replay, `s3:GetObjectVersion` on that exact object ARN. Supply the bucket and key outputs as `DESCRIPTOR_BUCKET` and `DESCRIPTOR_KEY` below. The first signed request downloads the latest JSON and returns its version ID. The second downloads that same version even after another refresh.

```sh
version_id=$(aws s3api get-object --region "$AWS_REGION" --bucket "$DESCRIPTOR_BUCKET" \
  --key "$DESCRIPTOR_KEY" --query VersionId --output text environment.json)
aws s3api get-object --region "$AWS_REGION" --bucket "$DESCRIPTOR_BUCKET" \
  --key "$DESCRIPTOR_KEY" --version-id "$version_id" environment-replay.json
```

The first object becomes available after a successful scheduled refresh. Each successful capture creates a version, including a capture with zero mapped resources. A failed or interrupted listing leaves the prior object available. Use `capturedAt` to assess freshness and the Lambda Errors metric and log group to investigate missed publications.

### Interpreting the descriptor

- `source.stackArn` identifies the stack incarnation. `capturedAt` records the UTC completion of the read. `coverage.paginationComplete` and `pageCount` describe traversal of the CloudFormation result. A stack can change between pages. A repeated logical ID, repeated continuation token, missing page or read error aborts publication.
- `resources` lists direct, named Lambda functions and S3 buckets in logical ID order. Only `CREATE_COMPLETE`, `UPDATE_COMPLETE` and `IMPORT_COMPLETE` rows enter this projection. Each Lambda has an unknown purpose and each bucket has an unknown classification. Zero buckets means zero matching rows in this projection.
- `source.rows` preserves the logical ID, physical ID when available, CloudFormation type, status and mapping disposition of every direct Lambda or bucket row. This makes physical replacements visible across versions. Transitional, failed, deleted and other excluded statuses stay in these rows, as do rows missing a physical ID. `coverage.unsupportedRowCount` counts all other types, including nested stacks, whose contents are outside the selection. CloudFormation can retain resource summaries for deleted stacks for up to 90 days. [ListStackResources](https://docs.aws.amazon.com/AWSCloudFormation/latest/APIReference/API_ListStackResources.html)
- `accountAlias: "unknown"` and `securityControls: []` preserve the legacy field types. The corresponding coverage fields mark both unobserved. This source provides no evidence of permissions, workload availability, deployed controls or live resource configuration.

### Scheduled, version-cited resource counts

Enable the reader when deploying `StackDescription` with an existing account-local AgentCore runtime that accepts the project's `{"prompt":"…"}` HTTP request and streams text deltas. Set `READER_RUNTIME_ID` to its ID and use the same observed stack selection as above. The base deployment omits the reader by default.

```sh
npm run cdk:investigation -- synth StackDescription --no-lookups -c descriptorReader=true
npm run cdk:investigation -- deploy StackDescription -c descriptorReader=true \
  --parameters ObservedStack="${stack_id##*:stack/}" \
  --parameters ReaderRuntimeId="$READER_RUNTIME_ID"
```

After a successful hourly capture, Lambda sends the publisher's invocation record to the reader. The reader checks the original event's account, Region, event kind and rule ARN and the publisher's identity, then reads the returned version of the configured descriptor. It checks the projection against the recorded source rows and sends only the counts, direct-stack and coverage flags, and opaque S3 version in a fixed question to the selected runtime's DEFAULT endpoint. A fresh session gets one runtime invocation per claimed source version. The runtime retains its existing behavior and may use more than one model turn internally. The reader accepts only a structured response whose fields and values match the projection exactly. [Lambda destinations](https://docs.aws.amazon.com/lambda/latest/dg/invocation-async-retain-records.html) · [AgentCore invocation](https://docs.aws.amazon.com/bedrock-agentcore/latest/APIReference/API_InvokeAgentRuntime.html)

Each processed version has an immutable attempt record under the `ReaderResultPrefix` stack output. The key contains the SHA-256 hex digest of the raw S3 version ID. The adjacent result records either the validated answer or a failure disposition. Both include the captured and scheduled times, EventBridge event ID, source version and runtime session ID. The reader role can create either record only with `If-None-Match: *`. A duplicate delivery that loses the attempt write stops before inference. A termination or storage failure after the attempt write can leave an attempt without a result. That version has an indeterminate outcome. Subsequent scheduled captures get their own attempts.

The reader limits the descriptor to 2 MiB, the wire response to 32 KiB, the runtime request including streaming to 90 seconds, and its Lambda execution to 150 seconds. Both publisher and reader allow one asynchronous function-error retry with a 15-minute maximum event age. The reader issues one SDK runtime request. A rejected model response raises a Lambda error after recording the terminal disposition. Check the publisher's `DestinationDeliveryFailures`, the reader's `Errors` and `AsyncEventsDropped`, and the `ReaderLogGroup` output to investigate absent results. Use the event ID, session ID and timestamps from private records for tracing.

For a private replay, set `RESULT_PREFIX` from `ReaderResultPrefix` and use `DESCRIPTOR_BUCKET` and `DESCRIPTOR_KEY` from the same deployment. Select an existing scheduled descriptor's `version_id` as described above. The first result read captures its version. The next two reads pin both source and finding for independent comparison.

```sh
version_hash=$(printf %s "$version_id" | sha256sum | cut -d' ' -f1)
result_key="$RESULT_PREFIX/$version_hash/result.json"
result_version=$(aws s3api get-object --region "$AWS_REGION" --bucket "$DESCRIPTOR_BUCKET" \
  --key "$result_key" --query VersionId --output text result-initial.json)
aws s3api get-object --region "$AWS_REGION" --bucket "$DESCRIPTOR_BUCKET" \
  --key "$result_key" --version-id "$result_version" result-replay.json
aws s3api get-object --region "$AWS_REGION" --bucket "$DESCRIPTOR_BUCKET" \
  --key "$DESCRIPTOR_KEY" --version-id "$version_id" environment-replay.json
jq -e --arg v "$version_id" --slurpfile d environment-replay.json '
  .status == "validated" and .sourceVersion == $v and .answer.sourceVersion == $v and
  .capturedAt == $d[0].capturedAt and (.scheduleEventId | length > 0) and
  .answer.directStackOnly == ($d[0].source.scope == "direct-stack-resources") and
  .answer.paginationComplete == $d[0].coverage.paginationComplete and
  .answer.workloadConfigurationObserved == ($d[0].coverage.workloadConfiguration != "unobserved") and
  .answer.lambdaCount == ([$d[0].resources[] | select(.type == "lambda")] | length) and
  .answer.bucketCount == ([$d[0].resources[] | select(.type == "s3")] | length)
' result-replay.json
```

## Account prerequisites and configuration

Use an existing logging CloudTrail trail with read data events enabled for `AWS::S3::Object` on the selected general purpose bucket. The trail must cover this Region and the object scope of interest. Confirm the deployment account owns the bucket and role. Only events delivered to the default EventBridge bus after intake is enabled are available to this unit. CloudTrail data-event delivery can be delayed or incomplete. [S3 data events](https://docs.aws.amazon.com/AmazonS3/latest/userguide/cloudtrail-logging-s3-info.html) · [CloudTrail delivery to EventBridge](https://docs.aws.amazon.com/eventbridge/latest/userguide/eb-service-event-cloudtrail.html)

From `AttackYourself/agentcore/cdk`, synthesize the dedicated app offline.

```sh
npm ci
npm run cdk:investigation -- synth InvestigationUnit --no-lookups
```

For an authorized deployment, select a CDK-bootstrapped AWS account and Region and supply both CloudFormation parameters to this app.

```sh
npm run cdk:investigation -- deploy InvestigationUnit \
  --parameters ObservedRolePath=production/order-worker \
  --parameters ObservedBucketName=your-orders-bucket
```

`ObservedRolePath` is the role path and name after `role/` in its ARN. The stack resolves the partition, account and Region at deployment. Each scope has a stable question ID derived from its role, bucket, account and Region. Changing that scope starts a separate history. IAM and the intake queue policy restrict event publication to the two stack rules. The worker can consume the queue, write its log and access its findings table.

## Findings and coverage

| Record | Meaning |
| --- | --- |
| `EVENT#<CloudTrail event ID>` | One scoped `GetObject` request, including completion time, principal and session, object identity, request ID when present, and the reported error or absence of a reported error. The episode ID identifies its UTC day and `deliveryPhase` distinguishes evidence committed before and after reassessment. |
| `DAY#YYYY-MM-DD` | A daily episode for one standing question. Its window includes the start and excludes the end. `reassessedAt` identifies the scheduled wake. The first successful wake freezes `assessedDisposition`, `assessedObservationCount`, `assessedErrorCount` and `assessedNoErrorCount` using the evidence committed at processing time. `reassessmentProcessingStartedAt` records when the worker began that write. |
| Daily `disposition`, `observationCount`, `errorCount`, `noErrorCount` | The current view of evidence for the window. An absent outcome counter means zero. A late request updates this view atomically with its evidence record. Its original assessed values remain available in the same row. |

The intake rule and worker both exclude requests with an explicit `versionId` because those require the separate `s3:GetObjectVersion` permission. The evidence records the CloudTrail API operation as `apiOperation`. [S3 GetObject permissions](https://docs.aws.amazon.com/AmazonS3/latest/API/API_GetObject.html)

An empty daily window receives an inconclusive finding. An error records the specific request outcome. A request without a reported error supplies evidence about that individual call. Neither outcome establishes which function invoked the role, general effective access, or whether object content was consumed. The stack issues no policy queries or test requests to the role or bucket.

## Reading findings and checking operation

Use the stack outputs `FindingsTableName` and `FindingsStreamArn`. A stream consumer can filter on `NewImage.recordType.S` equal to `daily-finding` or `request-evidence` and deduplicate processing by stream event ID. Grant each consumer read access independently. Stream records expire after 24 hours. The table retains the evidence and original assessed values and supports point-in-time recovery. [DynamoDB Streams](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Streams.html)

After deployment, check the `DailyRuleName` invocation metric across consecutive UTC days. In DynamoDB, verify that each elapsed daily window has its own episode ID, scheduled wake time and assessed counts, including days with zero observations. For a naturally occurring request already recorded by CloudTrail, match its event ID to an evidence row and confirm the linked window and role. An observation alone cannot verify continuous input coverage. Check the intake queue’s oldest-message age, the worker logs and the `FailedDeliveriesQueue` backlog for delivery or processing failures. Stream consumers can recover historical findings directly from the table.
