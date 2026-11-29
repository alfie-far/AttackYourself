import { parseArgs } from 'node:util';
import { mkdir } from 'node:fs/promises';
import { investigateLab, verifyLab } from './experiment.mjs';
import { labScope, operatorPolicies, SCENARIOS } from './scope.mjs';

async function main() {
  const [phase, ...args] = process.argv.slice(2);
  const { values } = parseArgs({ args, options: Object.fromEntries([
    'account', 'region', 'lab-id', 'scenario', 'authorize', 'out', 'observer-profile',
    'model-id', 'release-model', 'verifier-profile', 'approve-frozen', 'model-resource',
  ].map(name => [name, { type: 'string', multiple: name === 'model-resource' }])) });
  function required(name) {
    if (!values[name]?.length) throw new Error(`Missing --${name}`);
    return values[name];
  }

  const scope = labScope(required('account'), required('region'), required('lab-id'));
  if (phase === 'policies') {
    const resources = required('model-resource');
    if (resources.some(arn => !/^arn:aws:bedrock:[a-z0-9-]+:(?:\d{12})?:(?:foundation-model|inference-profile|application-inference-profile)\/[a-z0-9.:-]+$/.test(arn))) {
      throw new Error('Expected explicit Bedrock model or inference-profile ARNs');
    }
    return operatorPolicies(scope, resources);
  }
  if (!['investigate', 'verify'].includes(phase)) throw new Error('Expected policies, investigate, or verify');
  const scenario = required('scenario');
  if (!Object.hasOwn(SCENARIOS, scenario)) throw new Error('Unknown lab scenario');
  const authorization = [phase, scope.account, scope.region, scope.labId, scenario].join('/');
  if (required('authorize') !== authorization) throw new Error(`Scoped operator approval must equal ${authorization}`);
  const directory = required('out');
  const { awsConfig, caller, observer, decisionModel, lambdaInvoker } = await import('./aws.mjs');
  const observationConfig = awsConfig(scope.region, required('observer-profile'));
  const input = { scope, scenario, directory, observerIdentity: await caller(observationConfig, scope), read: observer(observationConfig) };

  if (phase === 'investigate') {
    const modelId = required('model-id');
    const releaseModel = required('release-model');
    await mkdir(directory, { mode: 0o700 });
    return investigateLab({ ...input, modelId, releaseModel, model: decisionModel(observationConfig, modelId) });
  }
  const approvedDigest = required('approve-frozen');
  if (!/^[a-f0-9]{64}$/.test(approvedDigest)) throw new Error('Expected a SHA-256 frozen investigation digest');
  const verificationConfig = awsConfig(scope.region, required('verifier-profile'));
  return verifyLab({ ...input, approvedDigest, verifierIdentity: await caller(verificationConfig, scope),
    invoke: lambdaInvoker(verificationConfig, scope) });
}

try {
  console.log(JSON.stringify(await main(), null, 2));
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
