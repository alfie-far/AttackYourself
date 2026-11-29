#!/usr/bin/env node
/** Live inference, but synthetic observations and a read-only fixture tool. */
import { readFile, mkdtemp, mkdir } from 'node:fs/promises';
import { resolve, dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { ActivationController, IAM_ACTIVATION_POLICY } from './src/activation.mjs';
import { IAM_LABELLING_RULESET, labelObservation } from './src/labelling.mjs';
import { EpisodeController } from './src/episode.mjs';
import { EpisodeJournal, replayJournal } from './src/journal.mjs';
import { ModelInvestigationStrategy } from './src/model-strategy.mjs';
import { BedrockConverseDecisionModel } from './src/bedrock-converse.mjs';
import { FixtureDecisionModel } from './src/fixture-decision-model.mjs';
import { SyntheticScpTool } from './src/fixture-tools.mjs';
import { NoMemory } from './src/memory.mjs';

const root=dirname(fileURLToPath(import.meta.url));
const flags=process.argv.slice(2);
if(flags.includes('--help')){
  console.log('Usage: npm run demo:bedrock -- [--mock] [--structured] [--out /path/to/journal.jsonl]');
  console.log('Requires BEDROCK_MODEL_ID, AWS_REGION, AWS credentials and network/model access.');
  console.log('Uses ONLY synthetic observations and one synthetic read-only tool.');
  process.exit(0);
}
let structuredOutput=false,mock=false,out;
for(let i=0;i<flags.length;i++){
  if(flags[i]==='--structured'){structuredOutput=true;continue;}
  if(flags[i]==='--mock'){mock=true;continue;}
  if(flags[i]==='--out'&&!out&&flags[i+1]){out=resolve(flags[++i]);continue;}
  console.error(`Unknown or incomplete option: ${flags[i]}`);process.exit(2);
}
const modelId=process.env.BEDROCK_MODEL_ID;
if(!modelId&&!mock){console.error('Set BEDROCK_MODEL_ID to a Bedrock model or inference profile available to your AWS identity.');process.exit(2);}
const region=process.env.AWS_REGION||'ap-southeast-2';
const load=async name=>JSON.parse(await readFile(join(root,'fixtures',name),'utf8'));
const [fixture,allow,scp]=await Promise.all([
  load('lambda-iam-world.json'),load('identity-allow.json'),load('scp-deny.json'),
]);
const worldRef=`${fixture.world.id}@${fixture.world.revision}`;
if(worldRef!==allow.worldRef||worldRef!==scp.worldRef||fixture.scope.mode!=='simulation-only')throw new Error('Unsafe or inconsistent demo fixtures');
const labelled=labelObservation(allow,IAM_LABELLING_RULESET);
const mandate=new ActivationController(IAM_ACTIVATION_POLICY).consider(labelled);
if(!mandate)throw new Error('Synthetic episode did not activate');
if(!out){
  const directory=join(root,'.episodes');await mkdir(directory,{recursive:true});
  out=join(await mkdtemp(join(directory,'model-run-')),'episode.jsonl');
}
const model=mock?new FixtureDecisionModel():new BedrockConverseDecisionModel({modelId,region,structuredOutput});
const strategy=new ModelInvestigationStrategy({
  model,
  maxTotalTokens:8000,
  toolCatalog:{inspect_synthetic_scp:{
    description:'Read the synthetic, already-authored SCP statement for a Lambda role; returns a sourced observation. This is not a real AWS API.',
    argNames:['roleArn','action'],
    argumentInstructions:'Use roleArn from the identity Allow observation subject and action s3:GetObject.',
  }},
  // Explicitly authorise release of this synthetic fixture, NOTHING ELSE.
  allowModelData:state=>state.mandate.worldRef===worldRef &&
    state.observations.every(o=>o.worldRef===worldRef&&o.source.kind.startsWith('synthetic-'))&&
    state.memories.length===0,
});
console.log(mock?'\nATTACKYOURSELF: OFFLINE MODEL-PORT MOCK (NOT AN LLM)':'\nATTACKYOURSELF: BEDROCK MODEL INVESTIGATOR (SYNTHETIC WORLD)');
console.log('='.repeat(72));
console.log(`World:       ${worldRef}`);
console.log(`Model:       ${mock?'DETERMINISTIC MOCK — NO BEDROCK CALL':modelId}`);
console.log(`Region:      ${region}`);
console.log(`JSON schema: ${structuredOutput&&!mock?'enabled (model support required)':'prompt + strict local validation'}`);
console.log(`Journal:     ${out}`);
console.log('All tool results are synthetic; no IAM/S3 APIs will be called.');
const tool=new SyntheticScpTool(scp);
const controller=new EpisodeController({
  journal:new EpisodeJournal(out),
  assertiveLoop:true,
  strategy,
  tools:{inspect_synthetic_scp:tool},
  memory:new NoMemory(),
});
const result=await controller.run(mandate,[allow]);
const replay=await replayJournal(out);
if(JSON.stringify(result)!==JSON.stringify(replay.projection))throw new Error('Journal replay mismatch');
console.log('\nRECORDED INVESTIGATION (ACTUAL EVENTS)');
for(const {seq,type,data} of replay.events){
  const detail=type==='decision.proposed'
    ? `${data.decision.kind.toUpperCase()}: ${data.decision.reason} [model tokens: ${data.decision.modelUsage?.totalTokens??'n/a'}]`
    :type==='observation.received'?`${data.observation.id}`
    :type==='assertion.checked'||type==='assertion.denied'?data.reason
    :type==='hypothesis.recorded'?`${data.hypothesis.id} revision ${data.hypothesis.revision}: ${data.hypothesis.status}`
    :type==='observation.requested'?data.tool
    :type==='episode.terminated'?`${data.status}: ${data.reason}`
    :'';
  console.log(`${String(seq).padStart(2,'0')} ${type.padEnd(25)} ${detail}`);
}
console.log('\nMEASURED RESULT');
console.log(JSON.stringify({
  status:result.status,modelCalls:strategy.modelCalls,modelTokens:strategy.totalTokens,
  toolCalls:result.toolCalls,decisions:result.decisions,hypotheses:result.hypotheses,
  journalEvents:replay.events.length,assertionChecks:replay.events.filter(e=>e.type==='assertion.checked').length,
  assertionDenials:replay.events.filter(e=>e.type==='assertion.denied').length,
  replayVerified:true,syntheticScpCalls:tool.calls,
  realAwsResourceQueries:0,
},null,2));
// An inconclusive model result is valuable research data, but signal it to CI.
if(result.status!=='completed'||result.hypotheses[0]?.status!=='rejected')process.exitCode=1;
