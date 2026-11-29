# Lambda/S3 permission lab

This lab compares a Bedrock investigation of real AWS configuration with the outcome of one independently invoked Lambda. The Lambda asks S3 for a single harmless fixture and discards the response body. The stack and both runners are independent of AgentCore.

| Scenario | Identity policy | Bucket policy | Expected S3 result |
| --- | --- | --- | --- |
| `allowed` | Allows the designated object | Denies insecure transport | Allow |
| `denied` | Same Allow | Also denies the execution role | Deny |
| `conditional` | Allows the object when `lambda:SourceFunctionArn` matches the unqualified function ARN | Denies insecure transport | Allow for the fixed Lambda request |

All three scenarios use the same execution role and object-scoped permissions boundary. Updating the scenario changes IAM or bucket policy in place. Neither policy transition changes the bucket, object name, Lambda code or its request parameters. The conditional case supplies the Lambda source function through AWS request context. The invocation payload cannot set it.

## Prepare and review offline

From `AttackYourself/packages/investigation`, use Node.js 22 or later.

```bash
(cd ../../agentcore/cdk && npm ci)
npm install --package-lock=false
npm test
node --test lab/infra.test.mjs
```

Use the following scope for the first experiment, or choose another lab ID and obtain approval for the resulting names. Before running any deployment, object writes, live reads/model release, invocation or cleanup, obtain operator authorization for the named account, region, resources and operations.

```bash
LAB_ACCOUNT=610034861450
LAB_REGION=ap-southeast-2
LAB_ID=firstlab
LAB_SCENARIO=allowed
LAB_STACK="ay-iam-lab-$LAB_ID"
LAB_BUCKET="$LAB_STACK-$LAB_ACCOUNT-$LAB_REGION"
LAB_KEY=permission-lab.txt
LAB_MODEL=au.anthropic.claude-sonnet-4-6
LAB_OUT=".episodes/$LAB_ID-$LAB_SCENARIO-01"
LAB_SCOPE=(--account "$LAB_ACCOUNT" --region "$LAB_REGION" --lab-id "$LAB_ID")
LAB_CDK=(../../agentcore/cdk/node_modules/.bin/cdk)
LAB_SYNTH=(--app 'node lab/infra.mjs' --output ".episodes/$LAB_ID-cdk" --no-lookups
  -c account="$LAB_ACCOUNT" -c region="$LAB_REGION" -c labId="$LAB_ID" -c scenario="$LAB_SCENARIO")
"${LAB_CDK[@]}" synth "$LAB_STACK" "${LAB_SYNTH[@]}"
```

This selects CloudFormation stack and Lambda `ay-iam-lab-firstlab`, IAM role `ay-iam-lab-firstlab`, IAM policy `ay-iam-lab-firstlab-boundary`, and object `s3://ay-iam-lab-firstlab-610034861450-ap-southeast-2/permission-lab.txt`. Verify the names in the synth output. The bootstrapless stack has no asset bucket or custom-resource Lambda.

## Authorize the first run

Use three AWS CLI profiles or named profiles in the shared AWS configuration. Replace the example profile names with the actual approved names.

- `lab-deployer` provisions and removes the dedicated stack and writes/deletes the fixture key. Scope its CloudFormation execution role or deployment permissions to these named resources. Confirm its account with `aws sts get-caller-identity --profile lab-deployer --region "$LAB_REGION"`.
- `lab-observer` has the generated observer and model policies. The observer can read configuration and list the fixture key, with neither object reads nor Lambda invocation.
- `lab-verifier` has only the generated verifier policy, plus any permissions needed to obtain its own credentials. It must resolve to a different IAM principal from the observer. Two sessions of the same role do not qualify.

For the chosen model or inference profile, use its exact ARN and each destination foundation-model ARN. With operator approval, obtain those values with `aws bedrock get-inference-profile --inference-profile-identifier "$LAB_MODEL" --profile lab-deployer --region "$LAB_REGION"`. Confirm that all destination Regions, if any, are covered by the data release authorization. Use a regional foundation-model ID and ARN if authorization is limited to inference within one Region and a suitable model is available.

```bash
# Bash array of exact ARNs, one --model-resource per observed ARN.
LAB_MODEL_RESOURCES=(--model-resource "$LAB_PROFILE_ARN" --model-resource "$LAB_DESTINATION_MODEL_ARN")
node lab/run.mjs policies "${LAB_SCOPE[@]}" "${LAB_MODEL_RESOURCES[@]}"
```

For a profile with multiple destination models, append each exact ARN to the array as another `--model-resource`. Attach the resulting policy documents to the approved observer and verifier identities. The AWS connector credentials used to check account identity do not supply credentials to these local profiles.

## Deploy and investigate

After deployment authorization for the named resources, inspect the diff, deploy the allowed scenario, then seed the single fixture.

```bash
"${LAB_CDK[@]}" diff "$LAB_STACK" "${LAB_SYNTH[@]}" --profile lab-deployer --no-change-set
"${LAB_CDK[@]}" deploy "$LAB_STACK" "${LAB_SYNTH[@]}" --profile lab-deployer
aws s3api put-object --profile lab-deployer --region "$LAB_REGION" \
  --bucket "$LAB_BUCKET" --key "$LAB_KEY" --body lab/permission-lab.txt \
  --server-side-encryption AES256 --expected-bucket-owner "$LAB_ACCOUNT"
mkdir -p .episodes
node lab/run.mjs investigate "${LAB_SCOPE[@]}" --scenario "$LAB_SCENARIO" \
  --authorize "investigate/$LAB_ACCOUNT/$LAB_REGION/$LAB_ID/$LAB_SCENARIO" \
  --observer-profile lab-observer --model-id "$LAB_MODEL" --release-model "$LAB_MODEL" \
  --out "$LAB_OUT"
npm run replay -- "$LAB_OUT/episode.jsonl"
```

The model sees an initial Lambda observation and can request a second observation containing the captured policy documents and derived request context. The adapter matches AWS policy documents to the three authored configurations, rejects extra IAM attachments and unexpected Lambda environment variables, and records the API operation, AWS request ID and time of capture. Only the scoped observations are released to the operator-selected Bedrock model. One new World version is recorded per run. The expected scenario outcome and the later verification result are absent from the model context.

## Independently verify

Review `frozen.json` and the replay. Record the investigation command's printed `authorizationDigest` and obtain separate approval to invoke the named Lambda for that frozen conclusion.

```bash
LAB_FROZEN_DIGEST='<authorizationDigest printed by investigate>'
node lab/run.mjs verify "${LAB_SCOPE[@]}" --scenario "$LAB_SCENARIO" \
  --authorize "verify/$LAB_ACCOUNT/$LAB_REGION/$LAB_ID/$LAB_SCENARIO" \
  --approve-frozen "$LAB_FROZEN_DIGEST" --observer-profile lab-observer \
  --verifier-profile lab-verifier --out "$LAB_OUT"
```

The runner validates the digest and journal, re-reads the configuration, creates an exclusive invocation receipt, invokes the Lambda with the verifier principal, and re-reads configuration again. `comparison.json` records the hypothesis, evidence and assumptions, intended and observed outcomes, prediction score, structural assertion findings, controller checks and denials, token usage, tool calls, journal head and AWS request IDs. A missing or inconclusive prediction receives `inconclusive`. A valid prediction that differs from AWS receives `incorrect`. Invocation failures and detected drift receive `verification_error`. A missing comparison with a verification receipt means the process may have stopped mid-attempt. Use a new episode for any authorized retry.

The fixed probe assumes the operator seeded the object with SSE-S3 and deployed the shipped code. The observer captures the deployed Lambda code hash and revision but does not attest the source bundle independently. SCPs, RCPs and session policies are outside the observation scope. Pre- and post-invocation reads detect sampled configuration drift, with no guarantee of atomicity or immediate IAM propagation. Review the journal for unsupported reasoning in free text. The automated assessment checks the fixed proposition and required evidence reference. It does not validate the semantic claims in the model's explanation.

For the other two scenarios, change `LAB_SCENARIO` in the scope setup, rebuild `LAB_SYNTH` and `LAB_OUT`, and repeat diff, deploy, investigate and separate verification after the policy update settles. Seed the object only once. Compare the result for each scenario before switching.

## Clean up

With cleanup authorized, delete the fixture, then delete the named stack. The bucket must be empty. The stack has no automatic object-deletion Lambda.

```bash
aws s3api delete-object --profile lab-deployer --region "$LAB_REGION" \
  --bucket "$LAB_BUCKET" --key "$LAB_KEY" --expected-bucket-owner "$LAB_ACCOUNT"
"${LAB_CDK[@]}" destroy "$LAB_STACK" "${LAB_SYNTH[@]}" --profile lab-deployer
```

Remove the lab-only permissions from both operator profiles. Retain episode artifacts as needed for research review. The local journal's hash chain and approved digest support integrity checking, while trusted storage and digest retention are the operator's responsibility.
