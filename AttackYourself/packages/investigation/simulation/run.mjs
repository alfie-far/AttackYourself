import { parseArgs } from 'node:util';

async function main() {
  const [phase, ...args] = process.argv.slice(2);
  const { values } = parseArgs({
    args,
    options: { out: { type: 'string' }, approve: { type: 'string' }, 'bedrock-model': { type: 'string' } },
  });
  if (!values.out) throw new Error('Supply an episode directory with --out');

  if (phase === 'investigate' && values.approve === undefined) {
    const { investigateInvocation } = await import('./episode.mjs');
    let model;
    if (values['bedrock-model'] !== undefined) {
      const { BedrockConverseDecisionModel } = await import('../src/bedrock-converse.mjs');
      model = new BedrockConverseDecisionModel({
        modelId: values['bedrock-model'], region: process.env.AWS_REGION ?? 'ap-southeast-2',
      });
    }
    return investigateInvocation({ directory: values.out, model });
  }
  if (phase === 'simulate' && values['bedrock-model'] === undefined) {
    const { simulateInvocation } = await import('./replay.mjs');
    return simulateInvocation({ directory: values.out, approvedDigest: values.approve });
  }
  throw new Error('Use investigate [--bedrock-model ID] or simulate --approve DIGEST');
}

try {
  console.log(JSON.stringify(await main(), null, 2));
} catch (error) {
  console.error(error instanceof Error ? error.message : String(error));
  process.exitCode = 1;
}
