# Inventory coverage lab

For each of Lambda functions, S3 buckets, IAM roles and SQS queues, how many resources does a single stack declare and how many does its [hourly snapshot](../stack-description/refresh.mjs) represent? This [bounded investigation](../../../../docs/architecture/INVESTIGATION-EPISODES.md) covers direct CloudFormation summaries only. It cannot establish physical availability, permissions, control health or general model quality. See the [glossary](../../../../docs/domain/GLOSSARY.md).

For a second question, see [Two windows, the same inventory counts](HISTORY.md). That experiment uses retained snapshots and CloudFormation events to check what happened between captures.

## Run once from Codespaces

From the repository root, enter the lab directory and set the account number from a trusted source.

```sh
cd AttackYourself/packages/investigation/inventory-lab
read -r -p "Expected AWS account ID: " EXPECTED_AWS_ACCOUNT
```

For the live command, use authorised credentials, `uv` and an independently supplied `EXPECTED_AWS_ACCOUNT` secret. The operator needs STS identity, read access to [StackDescription](../aws-runtime/README.md#reading-a-cloudformation-stack-description) and its object metadata, permission to manage a temporary CloudFormation stack with one Lambda and one IAM role, and permission to invoke that function. The region is fixed to Sydney.

```sh
uv run run.py --account "$EXPECTED_AWS_ACCOUNT" --route
```

With `--route`, Bedrock chooses either `SNAPSHOT` or `READ` for each type. Code computes the counts and abstains if the selected source cannot support them. Omit the flag in a separate run to ask the model for the counts themselves, with one optional request for the direct count. Only a bare JSON object is accepted as a count proposal. A Markdown code block fails this strict check. Each launch pins the latest version. Check capture times and stack stability before comparing separate runs.

The runner checks the caller, publisher outputs and observed stack parameter, then pins the owned key with one HEAD. A uniquely tagged `InventoryLab-` stack grants the function one object version, the observed stack’s direct inventory and Amazon Nova Micro v1 in Sydney. No log permissions, triggers or public endpoint are added.

Before creating the stack the runner prints `InventoryLabRun=<random value>` to stderr. Save this tag privately for recovery. Stdout contains the JSON result. The runner invokes the function once synchronously and deletes the temporary stack in `finally`. Keep the terminal open until `cleanup` reports `deleted`. A nonzero exit indicates an unresolved run or unconfirmed teardown. After interruption or `unconfirmed`, find the Sydney CloudFormation stack with that exact tag and matching creation time. Delete only that stack if present and verify `DELETE_COMPLETE`. Keep output and all account data out of Git.

## Interpret the result

- `declared` comes from one fresh, fully paginated stack listing. `represented` counts mapped snapshot entries. The snapshot strategy abstains on roles and queues, even at zero. The fixed strategy consults the shared listing once for all cases.
- Each initial model prompt receives only coverage and mapped count. `modelRead` records a request for that case’s cached direct count. `sourceListings` is the number of listings a strategy would need with caching. Actual reads are counted once in `cost`.
- A wrong count scores `incorrect`. Missing, malformed and unsupported answers, including lucky guesses, cannot earn credit. `rejected` includes choosing `SNAPSHOT` for an unsupported type. Such a case remains unresolved. No proposed count is published.
- On success `evidence.versionSha256` is the SHA-256 hex digest of the exact UTF-8 S3 version ID. Compare it with a privately computed digest to verify the pinned version. Neither value goes to the model.
- The handler checks a capture age of at most two hours, S3 version and publication time, pagination and row identities. It compares stack revisions before and after the trial. Changes or gaps suppress the comparison. These checks cannot make paginated reads atomic.
- One 256 MiB, 120-second invocation allows a 2 MiB descriptor, eight listing pages, 1,024 rows and up to four Converse attempts for routing or eight for answers. Prompts are capped at 512 bytes and replies at 64 tokens. SDK retries are disabled. `estimatedModelUsd` uses estimated [Sydney model rates](https://aws.amazon.com/bedrock/pricing/) of US$0.037 and US$0.148 per million input and output tokens. Missing usage leaves the estimate unknown. It excludes Lambda, S3, operator time, taxes and exchange rates. Rerunning starts a separate paid invocation. The request limits do not enforce a billing cap.

## Development checks

These test the guards with synthetic fixtures. Only the live commands supply environmental evidence.

```sh
python3 -B -m unittest discover -v
(cd .. && npm test)
```
