// Render an AgentCore config from the CDK CLI --outputs-file, preserving unrelated settings.
import { readFileSync } from 'node:fs';
import { bindings } from '../../../app/AdversaryAgent/hosted/s3.mjs';

const [configFile, outputsFile] = process.argv.slice(2);
const config = JSON.parse(readFileSync(configFile, 'utf8'));
const outputs = JSON.parse(readFileSync(outputsFile, 'utf8')).HostedInvestigationDemo;
if (!outputs) throw new Error('Expected HostedInvestigationDemo stack outputs.');
const vars = {
  HOSTED_BUCKET: outputs.JournalBucket, HOSTED_OWNER: outputs.BucketOwner,
  HOSTED_DENIAL_VERSION: outputs.DenialVersion, HOSTED_ALERT_VERSION: outputs.AlertVersion,
};
bindings(vars);
if (!new RegExp(`^arn:[a-z0-9-]+:iam::${vars.HOSTED_OWNER}:policy/[A-Za-z0-9+=,.@_/-]+$`).test(outputs.RuntimePolicyArn)) {
  throw new Error('Runtime policy must belong to the journal account.');
}
const runtimes = config.runtimes.filter(runtime => runtime.name === 'AdversaryAgent');
if (runtimes.length !== 1) throw new Error('Expected one AdversaryAgent runtime.');
const runtime = runtimes[0];
runtime.envVars = [...(runtime.envVars ?? []).filter(v => !Object.hasOwn(vars, v.name)),
  ...Object.entries(vars).map(([name, value]) => ({ name, value }))];
runtime.additionalPolicies = [...new Set([...(runtime.additionalPolicies ?? []), outputs.RuntimePolicyArn])];
console.log(JSON.stringify(config, null, 2));
