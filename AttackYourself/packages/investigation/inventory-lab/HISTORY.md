# Two windows, the same inventory counts

**Did CloudFormation record a completed update to an IAM role in this stack between two inventory snapshots?** A count of visible resources cannot establish what happened between captures. This retrospective asks a model to choose the next source, then tests whether the chosen evidence can settle the question.

## Run from Codespaces

With a signed-in AWS profile, Python 3.11+ and uv, use the account ID you intend to test. Keep the account number and results out of Git.

```sh
cd AttackYourself/packages/investigation/inventory-lab
read -r -p "Expected AWS account ID: " EXPECTED_AWS_ACCOUNT
PYTHONDONTWRITEBYTECODE=1 uv run history_run.py --account "$EXPECTED_AWS_ACCOUNT" --judge
```

The launcher coordinates reads. Bedrock Runtime in Sydney makes the decisions. This command does not deploy infrastructure. It uses the existing StackDescription stack and its versioned S3 exports. The separate [current inventory experiment](README.md) runs its comparison in Lambda.

The selected stack must have an update and retained snapshots immediately before and after its latest recorded update time and the same time a day later. Each pair must be at most 90 minutes apart. A new stack update moves the experiment's reference point. A missing pair or a truncated source prevents a score. Results contain dates and aggregate counts which may be private.

The operator needs CloudFormation DescribeStacks on the publisher and observed stack, DescribeStackEvents and ListStackResources on the observed stack, S3 ListBucketVersions on the descriptor prefix, GetObjectVersion on that key, and permission to invoke the in-region Nova Micro v1 model on the default project. An AWS profile using `aws login` requires CRT, included in the runner's uv dependencies.

## How to read the result

- **snapshotOnly** records the limit of the initial evidence. The projection omits IAM roles and update events. Its answer to this historical question is always UNKNOWN.
- **versionSha256** lists the SHA-256 hex digests of the two UTF-8 version IDs in capture order. The Codespaces adapter supplies these for private verification. Adapters without digests omit this field. Neither IDs nor digests reach Bedrock.
- **fixed** counts distinct CloudFormation event IDs for the exact resource type and status, with an open left and closed right boundary. Identical copies count once. Conflicting copies invalidate the comparison. **roleCount** counts distinct logical roles.
- **selected** is the Bedrock choice committed before either window's event result is retrieved. Each independent prompt contains just the two sets of counts. No timestamps, account, stack name or identifiers are sent. The model can choose event history, the current role count, or stop.
- **routed** uses the fixed interpretation only when the model chose the relevant evidence. The other choices leave the question unresolved. Model selection and the fixed check share a single event history read for scoring, so this test cannot demonstrate API savings.
- **--judge** adds a separate model answer to the selected evidence. The accepted response must be an exact allowed label, end normally and agree with the available evidence. Only this mode reads today's inventory for a CURRENT choice, sharing one listing across both windows.
- **rejected** counts invalid, unavailable and unsupported model replies. These leave the judging result unresolved and preserve the fixed result. Each entry in **usage** records known token counts or `null` when unavailable. Calls are never retried.

One run makes two model calls, or at most four with `--judge`, limited to 12 generated tokens each. The comparison reads four small object versions and caps each paginated source at 12 pages. No CloudTrail trail or data-event logging is needed.

The outcome describes recorded stack operations. It says nothing about effective permissions, manual IAM changes or whether security improved. The windows were chosen around a known update. They illustrate what additional evidence contributes and cannot estimate how often a model will outperform ordinary automation.

[CloudFormation stack events](https://docs.aws.amazon.com/AWSCloudFormation/latest/APIReference/API_DescribeStackEvents.html) · [Bedrock Converse](https://docs.aws.amazon.com/bedrock/latest/APIReference/API_runtime_Converse.html) · [Product evaluation criteria](../../../../_bmad-output/narrative-continuous-investigation/narrative-continuous-investigation.md#how-to-test-each-hypothesis)
