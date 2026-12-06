# Hosted synthetic alert investigation

A start reserves one Bedrock Converse call for a UUID. The model sees the recorded denial and the rule's expected behavior. It returns a cited disposition, a reason code, a snapshot prediction and the premises the model selected for that prediction. The journal preserves those premises and their explanations separately from the observed denial. Only a request for the fixed comparison can reach review. A reviewer signs the displayed SHA-256 digest of the stored decision bytes. S3 delivers that approval to SQS, and the checker writes the observation even after the client disconnects.

The journal retains the opening, decision, approval and result as separate versioned objects. The 15-minute deadline applies to new approvals. Accepted checks and their retries use the frozen evidence versions. A lost model reservation becomes inconclusive at the deadline. Bedrock returns the five decision fields through a JSON response schema. The controller checks the event citation, reason and premises before exposing a proposal. The model has a 20-second deadline, a 384-token output cap and one attempt. A cold schema compilation that exceeds the deadline leaves the question open. A negative observation covers only this synthetic snapshot. See the [episode design](../../../../docs/architecture/INVESTIGATION-EPISODES.md) and [domain glossary](../../../../docs/domain/GLOSSARY.md).

## Build and package

Use Node 22 or newer and the repository's AgentCore CLI. From the repository root, run the following local checks.

```bash
(cd AttackYourself/app/AdversaryAgent && npm ci && npm run build && npm run test:world && npm run test:hosted)
(cd AttackYourself/packages/investigation && npm test)
(cd AttackYourself/agentcore/cdk && npm ci && npm test -- --runInBand && npm run build)
(cd AttackYourself/agentcore/cdk && npm run cdk:investigation -- synth HostedInvestigationDemo --quiet --lookups=false)
(cd AttackYourself && agentcore validate && agentcore package --runtime AdversaryAgent)
```

The runtime's CodeZip source is `app/AdversaryAgent/`. CDK packages it independently of `agentcore package`. The runtime uses the `#hosted-s3` package import so CDK bundles the S3 client. After the runtime diff, find the runtime ZIP in `agentcore/cdk/cdk.out/AgentCore-AttackYourself-default.assets.json` under `Application/AgentAdversaryAgent/CodeAsset/ZipAsset`. Extract its `source.path` from the assembly into an empty temporary directory outside the repository. From that directory, run `PORT=18080 node main.js` with Node 22 and confirm `curl --fail http://127.0.0.1:18080/ping` succeeds before deploying.

The Lambda assets bundle the same contract and journal with the CDK package's installed esbuild. The fixture publisher packages the synthetic inputs separately. The ordinary prompt interface still streams each text chunk. Typed operations return one JSON case view in the SSE data field.

## Deploy and bind real outputs

Deployment requires separate authorization. Check the caller account, target Region, existing reviewer role and runtime model access using the [deployment procedure](../../../../.agents/skills/attackyourself-agentcore-deploy/SKILL.md). The reviewer parameter is the name of an existing same-account role at IAM path `/`. The runtime uses its existing Bedrock access to `global.anthropic.claude-sonnet-4-6`. The additional managed policy grants journal and denial-fixture access.

Set `AWS_REGION`, `AWS_PROFILE` and `REVIEWER_ROLE_NAME` for the reviewed environment. Run these commands in `AttackYourself/agentcore/cdk/` to review and deploy the demo stack first.

```bash
aws sts get-caller-identity
npm run cdk:investigation -- diff HostedInvestigationDemo
npm run cdk:investigation -- deploy HostedInvestigationDemo \
  --parameters "HostedInvestigationDemo:ReviewerRoleName=$REVIEWER_ROLE_NAME" \
  --outputs-file /tmp/hosted-investigation-outputs.json
```

From `AttackYourself/`, render the bindings from the deployed outputs. Inspect the diff, including any older managed-policy attachments when replacing a previous stack. Apply the reviewed file, validate, package, and preview the runtime diff before deploying.

```bash
node packages/investigation/hosted/bind.mjs agentcore/agentcore.json /tmp/hosted-investigation-outputs.json > /tmp/agentcore.hosted.json
diff -u agentcore/agentcore.json /tmp/agentcore.hosted.json
cp /tmp/agentcore.hosted.json agentcore/agentcore.json
agentcore validate
agentcore package --runtime AdversaryAgent
agentcore deploy --diff
agentcore deploy
agentcore status
```

The binding requires the bucket, owner, both S3 version IDs and the runtime policy ARN. The stack outputs the approval base URL, reviewer signing key ARN and failure queue URL separately. Only the reviewer role can use the dedicated P-256 KMS key to sign. The handler verifies with that key before creating or returning an approval, including on retries. Confirm the stack and runtime are healthy before starting the smoke.

## Signed disconnect and resume smoke

Use AWS CLI v2, jq, curl with SigV4 support, and Node. Set `RUNTIME_ARN`, `AWS_REGION`, the invoking `AWS_PROFILE` and a separate `REVIEWER_PROFILE` that assumes the configured reviewer role. In a directory for this smoke's saved evidence, start session A.

```bash
uuid() { node -p 'crypto.randomUUID()'; }
CASE_ID=$(uuid)
SESSION_A=$(uuid)
SESSION_B=$(uuid)
jq -n --arg id "$CASE_ID" --arg a "$SESSION_A" --arg b "$SESSION_B" \
  '{investigationId:$id,sessionA:$a,sessionB:$b}' > sessions.json
jq -n --arg id "$CASE_ID" '{operation:"startInvestigation",requestId:$id}' > start.json
jq -n --arg id "$CASE_ID" '{operation:"resumeInvestigation",investigationId:$id}' > resume.json
aws bedrock-agentcore invoke-agent-runtime --agent-runtime-arn "$RUNTIME_ARN" --qualifier DEFAULT \
  --runtime-session-id "$SESSION_A" --content-type application/json --accept text/event-stream \
  --payload fileb://start.json start.sse
sed -n 's/^data: *//p' start.sse | jq . > start-view.json
jq '{status,opened,decision}' start-view.json
```

Review the displayed World, denial citation, missing alert source, prediction and its model-selected premises, deadline and proposed comparison. If the decision concludes or leaves the question open, retain its evidence and mark the approval smoke incomplete. For the displayed pending proposal, save the exact digest and submit it as the reviewer.

```bash
DIGEST=$(jq -er 'select(.status == "pending_approval") | .decision.digest' start-view.json)
node -e 'const h = process.argv[1]; if (!/^[0-9a-f]{64}$/.test(h)) process.exit(1); process.stdout.write(Buffer.from(h, "hex"))' "$DIGEST" > decision.sha256
SIGNING_KEY=$(jq -er '.HostedInvestigationDemo.ReviewerSigningKeyArn' /tmp/hosted-investigation-outputs.json)
BASE_URL=$(jq -er '.HostedInvestigationDemo.ApprovalBaseUrl' /tmp/hosted-investigation-outputs.json)
aws sts get-caller-identity --profile "$REVIEWER_PROFILE"
aws kms sign --profile "$REVIEWER_PROFILE" --region "$AWS_REGION" --key-id "$SIGNING_KEY" \
  --message fileb://decision.sha256 --message-type DIGEST --signing-algorithm ECDSA_SHA_256 \
  --query Signature --output text > signature.b64
jq -n --arg digest "$DIGEST" --arg signature "$(cat signature.b64)" '{digest:$digest,signature:$signature}' > approval-request.json
aws configure export-credentials --profile "$REVIEWER_PROFILE" --format process |
  jq -er '"user = \"" + .AccessKeyId + ":" + .SecretAccessKey + "\"\nheader = \"x-amz-security-token: " + .SessionToken + "\""' |
  curl --config - --aws-sigv4 "aws:amz:$AWS_REGION:execute-api" --fail-with-body --silent --show-error \
    --header 'Content-Type: application/json' --data-binary @approval-request.json \
    "${BASE_URL}investigations/$CASE_ID/approval" > approval.json
jq '{caseId,decisionDigest,version,acceptedAt,principal}' approval.json
```

After the accepted receipt, terminate the client. Open a fresh client and return to the evidence directory. Restore the invoking profile, Region and runtime ARN. Resume with session B and the same case ID. Poll for up to two minutes from acceptance and retain the SSE and JSON result.

```bash
SESSION_B=$(jq -er .sessionB sessions.json)
until_epoch=$(jq -er '.acceptedAt | sub("\\.[0-9]+Z$";"Z") | fromdateiso8601 + 120' approval.json)
while [ "$(date +%s)" -le "$until_epoch" ]; do
  aws bedrock-agentcore invoke-agent-runtime --agent-runtime-arn "$RUNTIME_ARN" --qualifier DEFAULT \
    --runtime-session-id "$SESSION_B" --content-type application/json --accept text/event-stream \
    --payload fileb://resume.json resume.sse || break
  sed -n 's/^data: *//p' resume.sse | jq . > resume-view.json
  jq -e '.result != null' resume-view.json >/dev/null && break
  sleep 5
done
jq -e --slurpfile start start-view.json --slurpfile receipt approval.json '
  .status == "matched" and .result.observation.alertId == "demo-alert-001"
  and .opened == $start[0].opened and .decision == $start[0].decision
  and .approval.version == $receipt[0].version and .result.approvalVersion == .approval.version
  and .result.decisionDigest == .decision.digest and .result.sources == .opened.sources
  and (.result.runnerInvocationId | length > 0)
  and .result.comparison == (if .decision.prediction == "match_expected" then "supports" else "contradicts" end)
' resume-view.json
```

Repeat the same signed approval and resume once. Restore `CASE_ID` from `sessions.json` and save the repeat responses under new filenames. Verify identical approval and result versions, and retain the session IDs, prediction, both citations, digest, runner invocation ID and timestamps. A timeout marks the hosted smoke failed. Inspect the checker logs, queue, retained failure queue and alarm. Each delivery makes up to three bounded reads of each required evidence source. A source that remains unavailable becomes an `evidence_gap`. A later delivery starts with its own evidence-read budget. Persistent journal or delivery errors can reach the failure queue after five receives. Redrive the same message after repair. [KMS digest signing](https://docs.aws.amazon.com/kms/latest/APIReference/API_Sign.html) · [AWS runtime invocation](https://docs.aws.amazon.com/cli/latest/reference/bedrock-agentcore/invoke-agent-runtime.html) · [S3 notification envelope](https://docs.aws.amazon.com/AmazonS3/latest/userguide/notification-content-structure.html)

For rollback, deny new opening writes and new reviewer invocation, leave case reads and checker access enabled while accepted work drains, and retain the journal bucket and failure queue. Preserve the prior runtime release and the outputs with the demonstration evidence. Local acceptance checks verify fixture behavior. AWS signature enforcement, actual Bedrock choices, delivery latency, alarm state and durable S3 version receipts require a deployment.
