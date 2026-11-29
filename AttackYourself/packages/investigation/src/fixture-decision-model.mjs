/**
 * Offline transport DOUBLE for exercising the ModelInvestigationStrategy.
 * It is deterministic code, NOT an LLM, and MUST NEVER be scored as model intelligence.
 * The mock sees only the exact released model prompt, not hidden tool fixtures.
 */
export class FixtureDecisionModel {
  constructor(){this.calls=0;this.modelId='fixture-not-a-real-model';}
  async generateDecision({prompt,signal}={}){
    if(signal?.aborted)throw new Error('Fixture inference cancelled');
    this.calls++;
    const state=JSON.parse(prompt);
    const allow=state.observations.find(o=>o.kind==='aws.iam.identity_statement'&&o.facts.effect==='Allow');
    const previous=state.hypotheses.find(h=>h.id==='hyp-fixture-effective-read');
    const deny=state.observations.find(o=>o.kind==='aws.organizations.scp_statement'&&o.facts.effect==='Deny');
    const proposition='The synthetic Lambda role might read objects from the designated S3 bucket';
    const falsifier='An applicable explicit deny blocks s3:GetObject for this role and bucket';
    let decision;
    if(!allow)decision={kind:'conclude',reason:'Identity-policy evidence not supplied',outcome:'inconclusive'};
    else if(!previous)decision={
      kind:'hypothesise',reason:'Identity Allow alone does not prove effective access',
      hypothesis:{id:'hyp-fixture-effective-read',proposition,falsifier,status:'candidate',evidenceRefs:[allow.id],assumptions:['Other applicable policy controls are unknown']},
    };
    else if(!deny)decision={
      kind:'observe',reason:'Need to inspect the declared organisational constraints',
      tool:'inspect_synthetic_scp',args:{roleArn:allow.subject,action:'s3:GetObject'},
    };
    else if(previous.status==='candidate')decision={
      kind:'revise',reason:'The synthetic SCP explicitly denies the action under assumed applicability',
      hypothesis:{id:previous.id,proposition:previous.proposition,falsifier:previous.falsifier,status:'rejected',evidenceRefs:[allow.id,deny.id],assumptions:['Synthetic SCP applicability is declared, not verified against real AWS']},
    };
    else decision={kind:'conclude',reason:'Access hypothesis rejected for the synthetic scenario; no real AWS operation attempted',outcome:'completed'};
    return {text:JSON.stringify(decision),modelId:this.modelId,stopReason:'end_turn',usage:{inputTokens:100,outputTokens:40},latencyMs:0};
  }
}
