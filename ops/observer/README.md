# Releasing the inventory collector

This pilot updates the code of the existing `StackDescription` refresh Lambda in
the project's Sydney development account. It leaves the hourly schedule, execution
role, bucket and AgentCore configuration in place. The collector publishes a
versioned inventory of one stack. [Observation Contract v0.1](../../docs/architecture/observation/v0.1/README.md)
defines a separate record format. A successful capture proves only this inventory path.

## One-time setup

1. Obtain explicit approval for IAM setup and the first live merge. Verify the
   [configured target](../../AttackYourself/agentcore/aws-targets.json) against
   STS. Check existing GitHub federation and role names before creating anything.
   If a provider already exists, review how to reuse it before proceeding.
2. With a separately authorised operator, create the `AttackYourselfObserverDelivery`
   CloudFormation stack in `ap-southeast-2` from [github-role.json](./github-role.json)
   with `CAPABILITY_NAMED_IAM`. Supply the full `StackDescription` stack ID as
   `StackArn` and the physical name of its `Refresh684FB233` Lambda as `PublisherName`.
   Check the live trust and permissions against the reviewed template.
3. Keep `main` protected. Confirm checks and reviews on the intended PR revision
   and check which changes will deploy. Merging the initial workflow triggers the
   first release. Future qualifying merges deploy automatically.

The role trusts GitHub OIDC for this repository's immutable subject, owner,
repository IDs, `main` ref and reusable deployment workflow. The job requests
15 minutes. No AWS keys go into GitHub. The role can resolve the stack resource,
read one function's configuration, update its code and invoke it. A code update
can use the function's existing execution permissions. Review changes to the
collector, workflows and anything executed in the credentialled job accordingly.
The job has no direct S3 or IAM permissions. Changes to trust, resources or the
deployment boundary require their own approval.

## Release and verification

- PRs to `main` run offline tests without AWS credentials. The
  [workflow](../../.github/workflows/observer.yml) repeats them for pushes to
  `main` that change a collector source, either workflow or `release.py`.
  Documentation-only merges skip deployment.
- The [deployment job](../../.github/workflows/deploy-observer.yml) serialises
  releases, checks the merged PR and current head, verifies the AWS identity
  and resolves the existing Lambda. It updates only a changed ZIP, guarded by
  the Lambda revision ID. It checks the deployed digest, invokes the collector
  once and requires a version receipt. Each successful invocation writes one
  new inventory version, including on a rerun.
- Record the merge SHA, Actions run, Lambda `CodeSha256` and SHA-256 of the S3
  version ID from the job. Keep raw inventory and version IDs out of public logs.
- Using a separate authorised AWS connection, verify the account, region,
  function, active state, successful update and matching code digest. Resolve
  the expected bucket, object key and observed stack from the live configuration.
  Find the exact object version by hashing its version ID and matching the
  receipt. Read that version, even if the hourly schedule has written a newer one.
  Check capture time against the run window, schema version 1, region, stack ARN,
  direct resource scope, complete pagination and expected mapped rows. Report
  the result and the evidence for this release before moving on.

## Failure and recovery

Stop progression if a check fails or evidence is missing. Inspect the failed
step and current AWS state before retrying. A stale commit cannot deploy.
If a later unrelated merge has overtaken the release, reconcile the current
tree through a reviewed PR that triggers delivery. Correct or revert code
through a PR within the authorised scope and repeat the runtime checks.
An unsuccessful invocation can leave the new code active. There is no automatic
rollback. A subsequent CDK deployment can replace this code because the direct
Lambda update does not change the CloudFormation template. Reconcile the CDK
asset before that deployment and repeat verification afterwards.
