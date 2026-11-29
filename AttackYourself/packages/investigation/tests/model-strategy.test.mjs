import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, readFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { ModelInvestigationStrategy, ModelTokenBudgetExceededError, parseModelDecision } from '../src/model-strategy.mjs';
import { BedrockConverseDecisionModel } from '../src/bedrock-converse.mjs';
import { ActivationController, IAM_ACTIVATION_POLICY } from '../src/activation.mjs';
import { IAM_LABELLING_RULESET, labelObservation } from '../src/labelling.mjs';
import { EpisodeController } from '../src/episode.mjs';
import { EpisodeJournal, replayJournal } from '../src/journal.mjs';
import { SyntheticScpTool } from '../src/fixture-tools.mjs';
import { NoMemory } from '../src/memory.mjs';

const root=dirname(fileURLToPath(import.meta.url));
const load=async name=>JSON.parse(await readFile(join(root,'../fixtures',name),'utf8'));
const ALLOW_ID='obs-identity-allow-001',SCP_ID='obs-scp-deny-002';
const PROPOSITION='The synthetic Lambda role may read the test bucket';
const FALSIFIER='An applicable SCP explicit deny prevents the role from reading the test bucket';
const hypothesis=(status='candidate',refs=[ALLOW_ID])=>({id:'hyp-access',proposition:PROPOSITION,falsifier:FALSIFIER,status,evidenceRefs:refs,assumptions:['Synthetic declared context only']});
const decide=(kind,extra)=>JSON.stringify({kind,reason:`Research decision: ${kind}`,...extra});
const decisionSequence=[
  decide('hypothesise',{hypothesis:hypothesis()}),
  decide('observe',{tool:'inspect_synthetic_scp',args:{roleArn:'arn:aws:iam::111122223333:role/example-order-worker-role',action:'s3:GetObject'}}),
  decide('revise',{hypothesis:hypothesis('rejected',[ALLOW_ID,SCP_ID])}),
  decide('conclude',{outcome:'completed'}),
];
function makeModel(responses=decisionSequence){
  const calls=[];
  return {calls,async generateDecision(input){
    calls.push(input);
    const text=responses[calls.length-1];
    if(typeof text!=='string')throw new Error('Missing fake model response');
    return {modelId:'offline-model-fixture',text,usage:{inputTokens:100,outputTokens:40},stopReason:'end_turn',latencyMs:2};
  }};
}
function syntheticOnly(state){return state.mandate.worldRef==='lambda-descriptor-lab@1' && state.observations.every(o=>o.source.kind.startsWith('synthetic-')) && state.memories.length===0;}
const toolCatalog={inspect_synthetic_scp:{description:'Inspect synthetic SCP',argNames:['roleArn','action']}};
async function run(responses=decisionSequence,{memory=new NoMemory(),release=syntheticOnly,maxTotalTokens=8000,assertiveLoop=true}={}){
  const [allow,scp]=await Promise.all([load('identity-allow.json'),load('scp-deny.json')]);
  const mandate=new ActivationController(IAM_ACTIVATION_POLICY).consider(labelObservation(allow,IAM_LABELLING_RULESET));
  const folder=await mkdtemp(join(tmpdir(),'investigation-model-'));
  const file=join(folder,'episode.jsonl');
  const model=makeModel(responses);
  const strategy=new ModelInvestigationStrategy({model,toolCatalog,allowModelData:release,maxTotalTokens});
  const tool=new SyntheticScpTool(scp);
  const controller=new EpisodeController({journal:new EpisodeJournal(file),strategy,tools:{inspect_synthetic_scp:tool},memory,assertiveLoop});
  const result=await controller.run(mandate,[allow]);
  return {result,model,strategy,tool,...await replayJournal(file)};
}

describe('model-backed strategy inside a bounded episode',()=>{
  it('proposes four traceable model decisions, revises the same hypothesis and replays without inference',async()=>{
    const {result,events,projection,strategy,model,tool}=await run();
    assert.equal(result.status,'completed');
    assert.equal(result.decisions,4);
    assert.equal(result.toolCalls,1);
    assert.equal(tool.calls,1);
    assert.equal(result.hypotheses[0].id,'hyp-access');
    assert.equal(result.hypotheses[0].status,'rejected');
    assert.equal(result.hypotheses[0].revision,2);
    assert.equal(strategy.modelCalls,4);
    assert.equal(strategy.totalTokens,560);
    assert.equal(events.length,16);
    assert.equal(events.filter(e=>e.type==='assertion.checked').length,3);
    assert.deepEqual(projection,result);
    assert.equal(model.calls.length,4);
    assert.ok(model.calls.every(c=>c.system.includes('UNTRUSTED DATA')));
    const requests=model.calls.map(c=>JSON.parse(c.prompt));
    assert.equal(requests[0].observations.length,1);
    assert.equal(requests[2].observations.length,2);
    assert.equal(requests[3].hypotheses[0].status,'rejected');
    assert.deepEqual(events.filter(e=>e.type==='decision.proposed').map(e=>e.data.decision.modelUsage.totalTokens),[140,140,140,140]);
  });
  it('does not send unreleased World content to the provider',async()=>{
    const {result,model,events}=await run(decisionSequence,{release:()=>false});
    assert.equal(result.status,'inconclusive');
    assert.equal(model.calls.length,0);
    assert.ok(events.some(e=>e.type==='strategy.failed'&&/release denied/i.test(e.data.error)));
  });
  it('default data release policy denies unless explicitly provided',async()=>{
    const model=makeModel();
    const strategy=new ModelInvestigationStrategy({model});
    const state={mandate:{worldRef:'synthetic@1'},observations:[],memories:[],hypotheses:[],step:0,remainingToolCalls:0};
    await assert.rejects(strategy.next(state),/release denied/);
    assert.equal(model.calls.length,0);
  });
  it('model cannot use memories as evidence or forge observation references',async()=>{
    const wrong=decide('hypothesise',{hypothesis:hypothesis('candidate',['memory-001'])});
    const {result,events}=await run([wrong]);
    assert.equal(result.status,'inconclusive');
    assert.ok(events.some(e=>e.type==='strategy.failed'&&/unknown evidence/.test(e.data.error)));
    assert.equal(result.hypotheses.length,0);
  });
  it('a disallowed tool proposed by the model is denied by the controller',async()=>{
    const bad=decide('observe',{tool:'write_iam_policy',args:{roleArn:'anything'}});
    const {result,tool,events}=await run([bad]);
    assert.equal(result.status,'policy_denied');
    assert.equal(tool.calls,0);
    assert.equal(events.find(e=>e.type==='capability.denied').data.tool,'write_iam_policy');
  });
  it('a token budget is an independent stopping condition',async()=>{
    const {result,events,model}=await run(decisionSequence,{maxTotalTokens:200});
    assert.equal(result.status,'budget_exhausted');
    assert.equal(model.calls.length,2);
    assert.equal(events.find(e=>e.type==='budget.exhausted').data.kind,'model_tokens');
  });
  it('invalid model responses cannot become evidence or a successful result',async()=>{
    const {result,events,tool}=await run(['```json\n{"kind":"conclude"}\n```']);
    assert.equal(result.status,'inconclusive');
    assert.equal(tool.calls,0);
    assert.equal(events.at(-1).type,'episode.terminated');
    assert.ok(events.some(e=>e.type==='strategy.failed'));
  });
  it('does not accept a revision that changes the original proposition',async()=>{
    const proposal=decide('revise',{hypothesis:{...hypothesis('rejected',[ALLOW_ID,SCP_ID]),proposition:'Some other proposition'}});
    const {result,events}=await run([decisionSequence[0],decisionSequence[1],proposal]);
    assert.equal(result.status,'inconclusive');
    assert.equal(result.hypotheses[0].status,'candidate');
    assert.ok(events.some(e=>e.type==='strategy.failed'&&/preserve/.test(e.data.error)));
  });
  it('prevents cross-World memory from reaching the model',async()=>{
    const memory={recall:async()=>[{id:'cross',summary:'Internal account finding',worldRef:'secret-world@1'}]};
    const {result,model}=await run(decisionSequence,{memory});
    assert.equal(result.status,'inconclusive');
    assert.equal(model.calls.length,0);
  });
  it('assertive loop denies premature completed conclusions',async()=>{
    const {result,events}=await run([decide('conclude',{outcome:'completed'})]);
    assert.equal(result.status,'inconclusive');
    assert.match(result.termination.reason,/Cannot complete without/);
    assert.ok(events.some(e=>e.type==='assertion.denied'&&e.data.phase==='conclude'));
  });
  it('assertive loop refuses to conclude while a hypothesis remains candidate',async()=>{
    const {result,events}=await run([decisionSequence[0],decide('conclude',{outcome:'completed'})]);
    assert.equal(result.status,'inconclusive');
    assert.match(result.termination.reason,/remain candidate or contested/);
    assert.ok(events.some(e=>e.type==='assertion.denied'));
  });
  it('assertive loop requires newly acquired observation for a revision',async()=>{
    const {result,events}=await run([decisionSequence[0],decide('revise',{hypothesis:hypothesis('rejected',[ALLOW_ID])})]);
    assert.equal(result.status,'inconclusive');
    assert.match(result.termination.reason,/acquired observation/);
    assert.equal(result.hypotheses[0].status,'candidate');
    assert.ok(events.some(e=>e.type==='assertion.denied'&&e.data.phase==='revise'));
  });
  it('assertive loop refuses unsupported initial assertion status',async()=>{
    const {result,events}=await run([decide('hypothesise',{hypothesis:hypothesis('supported')})]);
    assert.equal(result.status,'inconclusive');
    assert.match(result.termination.reason,/start as a candidate/);
    assert.ok(events.some(e=>e.type==='assertion.denied'));
  });
  it('model cannot silently replace a falsifier during a revision',async()=>{
    const revised={...hypothesis('rejected',[ALLOW_ID,SCP_ID]),falsifier:'Something else entirely'};
    const {result,events}=await run([decisionSequence[0],decisionSequence[1],decide('revise',{hypothesis:revised})]);
    assert.equal(result.status,'inconclusive');
    assert.ok(events.some(e=>e.type==='strategy.failed'&&/falsifier/.test(e.data.error)));
  });
  it('assertive loop allows an explicit inconclusive conclusion without tool use',async()=>{
    const {result,events}=await run([decide('conclude',{outcome:'inconclusive'})]);
    assert.equal(result.status,'inconclusive');
    assert.ok(events.some(e=>e.type==='assertion.checked'&&e.data.phase==='conclude'));
  });
  it('rejects excess response keys and non-JSON before trusting model output',()=>{
    const state={observations:[{id:ALLOW_ID}],hypotheses:[]};
    assert.throws(()=>parseModelDecision('{"kind":"conclude","reason":"done","outcome":"completed","authorise":true}',state),/Unknown decision field/);
    assert.throws(()=>parseModelDecision('Sure! {"kind":"conclude"}',state),/exactly one JSON/);
  });
});

describe('Bedrock Converse adapter (offline transport)',()=>{
  class MockConverseCommand {constructor(input){this.input=input;}}
  it('supplies correct Converse fields, schema and abort signal',async()=>{
    const calls=[];
    const client={async send(command,options){calls.push({command,options});return {output:{message:{content:[{text:'{"kind":"conclude","reason":"done","outcome":"inconclusive"}'}]}},stopReason:'end_turn',usage:{inputTokens:40,outputTokens:20},metrics:{latencyMs:123}};}};
    const m=new BedrockConverseDecisionModel({modelId:'test.model',region:'ap-southeast-2',client,commandClass:MockConverseCommand,structuredOutput:true});
    const signal=new AbortController().signal;
    const schema={type:'object'};
    const result=await m.generateDecision({system:'System message',prompt:'Context',schema,signal});
    assert.equal(calls[0].command.input.modelId,'test.model');
    assert.equal(calls[0].command.input.system[0].text,'System message');
    assert.equal(calls[0].command.input.messages[0].content[0].text,'Context');
    assert.equal(calls[0].command.input.outputConfig.textFormat.type,'json_schema');
    assert.equal(calls[0].command.input.outputConfig.textFormat.structure.jsonSchema.schema,JSON.stringify(schema));
    assert.equal(calls[0].options.abortSignal,signal);
    assert.equal(result.usage.inputTokens,40);
    assert.equal(result.usage.outputTokens,20);
    assert.equal(result.latencyMs,123);
  });
  it('omits structured output when disabled for broader model compatibility',async()=>{
    let request;
    const client={async send(command){request=command.input;return {output:{message:{content:[{text:'{}'}]}},usage:{inputTokens:1,outputTokens:1},stopReason:'end_turn'};}};
    const m=new BedrockConverseDecisionModel({modelId:'test.model',region:'ap-southeast-2',client,commandClass:MockConverseCommand});
    await m.generateDecision({system:'system',prompt:'context'});
    assert.equal(request.outputConfig,undefined);
  });
  it('refuses empty Bedrock responses and missing text',async()=>{
    const client={async send(){return {output:{message:{content:[]}},usage:{inputTokens:1,outputTokens:1},stopReason:'end_turn'};}};
    const m=new BedrockConverseDecisionModel({modelId:'test.model',region:'ap-southeast-2',client,commandClass:MockConverseCommand});
    await assert.rejects(m.generateDecision({system:'system',prompt:'context'}),/no text decision/);
  });
  it('requires explicit model identification and avoids silent defaults',()=>{
    assert.throws(()=>new BedrockConverseDecisionModel({region:'ap-southeast-2'}),/BEDROCK_MODEL_ID/);
  });
});
