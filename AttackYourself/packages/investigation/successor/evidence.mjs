import { createHash } from 'node:crypto';
import { validateObservation } from '../src/contracts.mjs';

// Pinned JSON values may be delivered with their object members reordered.
export function digest(value) {
  const json = JSON.stringify(value, (_key, item) =>
    item && typeof item === 'object' && !Array.isArray(item)
      ? Object.fromEntries(Object.keys(item).sort().map(key => [key, item[key]]))
      : item);
  return createHash('sha256').update(json).digest('hex');
}

export function scopedEvidence(raw, contract, worldRef, at) {
  const obs = validateObservation(raw);
  const { question, pins } = contract;
  const { role, action, resource } = question.subject;
  const asOf = question.asOf[worldRef];
  if (!asOf || obs.worldRef !== worldRef || obs.subject !== role ||
      obs.facts.action !== action || obs.facts.resource !== resource) {
    throw new Error('Observation falls outside the question subject or World revision');
  }
  if (Date.parse(obs.occurredAt) > Date.parse(asOf) ||
      Date.parse(obs.occurredAt) > Date.parse(obs.ingestedAt) ||
      Date.parse(obs.ingestedAt) > Date.parse(at)) {
    throw new Error('Observation falls outside the effective or capture time boundary');
  }
  if (pins[obs.id] !== digest(obs)) throw new Error('Observation differs from the pinned source');
  return obs;
}

export function confirmsRemoval(episode, observation) {
  const { facts } = observation;
  return observation.kind === 'fixture.scp_change' && facts.change === 'removed' &&
    facts.previousWorldRef === episode.worldRef &&
    episode.closure?.denyRef === facts.previousObservationId &&
    episode.closure.citations.some(c => c.worldRef === episode.worldRef && c.observationId === facts.previousObservationId);
}

function fulfils(request, observation) {
  return request && observation.worldRef === request.worldRef &&
    observation.kind === 'fixture.bucket_policy_inventory' &&
    observation.source.reference === request.source &&
    observation.facts.inventory === 'bucket-policy-checked' &&
    observation.facts.sourceRecord === request.requiredRecord;
}

export function fulfilsRequest(request, event, observation) {
  return request && event.requestId === request.id && event.questionId === request.questionId &&
    fulfils(request, observation);
}

// The runner selects sources. This check independently derives the strongest
// conclusion from the evidence actually committed to the episode.
export function assess(episode, question) {
  const cite = obs => ({ worldRef: obs.worldRef, observationId: obs.id, source: obs.source.reference });
  const evidence = episode.evidence;
  const allow = evidence.find(obs => obs.kind === 'aws.iam.identity_statement' &&
    obs.facts.policyType === 'identity' && obs.facts.effect === 'Allow');
  const deny = evidence.find(obs => obs.kind === 'aws.organizations.scp_statement' &&
    obs.facts.policyType === 'scp' && obs.facts.effect === 'Deny' &&
    obs.facts.applicability === 'assumed-applicable-in-fixture');
  if (allow && deny) {
    return {
      disposition: 'answered', prediction: 'denied', denyRef: deny.id,
      reason: 'Denial is predicted under the fixture assumption that the scoped SCP Deny applies.',
      citations: [allow, deny].map(cite),
    };
  }
  if (deny) {
    return {
      disposition: 'inconclusive', prediction: 'unresolved', denyRef: deny.id,
      reason: 'The contract requires both policy statements to settle the denial prediction.',
      gap: 'Evidence of the scoped identity Allow is missing.', citations: [deny].map(cite),
    };
  }
  const removal = evidence.find(obs => obs.kind === 'fixture.scp_change' && obs.facts.change === 'removed');
  const inventory = evidence.find(obs => obs.kind === 'fixture.policy_inventory' && obs.facts.coverage === 'partial');
  const request = {
    id: episode.id + '/bucket-policy', questionId: question.id, worldRef: episode.worldRef,
    premise: 'Coverage of the bucket policy for this object scope',
    source: 'fixtures/bucket-policy-return.json', requiredRecord: 'orders-bucket-policy-inventory@2',
  };
  const returned = evidence.find(obs => fulfils(request, obs));
  const gap = returned ? 'Required request context is unverified.' :
    inventory?.facts.gap ?? question.requirements.positiveAccess;
  return {
    disposition: 'inconclusive', prediction: 'unresolved',
    reason: removal ? 'The cited SCP Deny was removed. Effective access remains unresolved.' :
      'The evidence does not settle the policy prediction.',
    removed: removal ? { worldRef: removal.facts.previousWorldRef, observationId: removal.facts.previousObservationId } : null,
    gap, citations: [removal, allow, inventory, returned].filter(Boolean).map(cite),
    evidenceRequest: inventory && !returned ? request : null,
  };
}
