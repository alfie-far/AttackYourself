/**
 * Thin Amazon Bedrock Converse API adapter for model-generated decisions.
 * Direct Bedrock Runtime inference, NOT an AgentCore Runtime invocation.
 *
 * The optional AWS SDK is dynamically loaded only when inference is actually
 * requested. Local tests and scripted episodes remain dependency-free.
 */
import { requireNonEmpty } from './contracts.mjs';

export class BedrockConverseDecisionModel {
  constructor({modelId,region,temperature=0,maxOutputTokens=700,structuredOutput=false,client,commandClass}={}){
    this.modelId=requireNonEmpty(modelId,'BEDROCK_MODEL_ID');
    this.region=requireNonEmpty(region,'AWS_REGION');
    if(!Number.isSafeInteger(maxOutputTokens)||maxOutputTokens<1||maxOutputTokens>4096)throw new TypeError('maxOutputTokens outside 1..4096');
    if(typeof temperature!=='number'||temperature<0||temperature>1)throw new TypeError('temperature outside 0..1');
    if((client&&!commandClass)||(!client&&commandClass))throw new TypeError('client and commandClass must be supplied together');
    this.client=client;
    this.Command=commandClass;
    this.temperature=temperature;
    this.maxOutputTokens=maxOutputTokens;
    this.structuredOutput=structuredOutput;
  }

  async loadSdk(){
    if(this.client)return;
    let sdk;
    try { sdk=await import('@aws-sdk/client-bedrock-runtime'); }
    catch(error){
      if(error?.code==='ERR_MODULE_NOT_FOUND')throw new Error('Bedrock SDK not installed: run npm install in packages/investigation before the live demo');
      throw error;
    }
    this.client=new sdk.BedrockRuntimeClient({region:this.region,maxAttempts:2});
    this.Command=sdk.ConverseCommand;
  }

  async generateDecision({system,prompt,schema,signal}={}){
    requireNonEmpty(system,'model system instruction');
    requireNonEmpty(prompt,'model prompt');
    if(signal?.aborted)throw new Error('Model inference cancelled');
    await this.loadSdk();
    const input={
      modelId:this.modelId,
      system:[{text:system}],
      messages:[{role:'user',content:[{text:prompt}]}],
      inferenceConfig:{maxTokens:this.maxOutputTokens,temperature:this.temperature},
    };
    if(this.structuredOutput){
      if(!schema||typeof schema!=='object')throw new TypeError('Structured output schema required');
      input.outputConfig={textFormat:{type:'json_schema',structure:{jsonSchema:{
        name:'investigation_decision',description:'One bounded investigation decision',schema:JSON.stringify(schema),
      }}}};
    }
    const response=await this.client.send(new this.Command(input),{abortSignal:signal});
    const text=response?.output?.message?.content?.filter(block=>typeof block.text==='string').map(block=>block.text).join('');
    if(!text)throw new Error('Bedrock Converse returned no text decision');
    return {
      text,
      modelId:this.modelId,
      usage:{inputTokens:response.usage?.inputTokens,outputTokens:response.usage?.outputTokens},
      latencyMs:response.metrics?.latencyMs,
      stopReason:response.stopReason,
    };
  }
}
