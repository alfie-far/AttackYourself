import { setTimeout as delay } from 'node:timers/promises';
import { isDeepStrictEqual } from 'node:util';
import {
  approvalRecord, CaseError, caseId, compareReceipt, decisionRecord, digestOf, keyFor, modelDecision,
  opening, openQuestion, proposal, requireValid, resultRecord, validateApproval, validateDecision,
  validateOpening, validateResult, verifiedDenial,
} from './contract.mjs';

async function loadOpening(store, id) {
  const opened = await store.read(keyFor(id, 'opened'));
  if (!opened) throw new CaseError(404, 'Investigation does not exist.');
  validateOpening(id, opened);
  return opened;
}

const visible = item => item && { version: item.version, ...item.record };

export async function resume(store, id, clock = () => new Date()) {
  const opened = await loadOpening(store, id);
  const decision = await store.read(keyFor(id, 'decision'));
  const expired = clock().toISOString() >= opened.record.deadline;
  const view = { opened: visible(opened), decision: null, approval: null, result: null, status: 'pending_decision' };
  if (!decision) return { ...view, status: expired ? 'inconclusive' : 'pending_decision' };
  validateDecision(opened, decision);
  view.decision = { ...visible(decision), digest: digestOf(decision.bytes) };
  const { disposition } = decision.record;
  if (disposition !== 'request_receipt') return { ...view, status: disposition };
  const approval = await store.read(keyFor(id, 'approval'));
  if (!approval) return { ...view, status: expired ? 'approval_expired' : 'pending_approval' };
  validateApproval(opened, decision, approval);
  view.approval = visible(approval);
  const result = await store.read(keyFor(id, 'result'));
  if (!result) return { ...view, status: 'pending_check' };
  validateResult(opened, decision, approval, result);
  const observation = result.record.observation;
  const conclusions = {
    matched: `The pinned snapshot records receipt ${observation.alertId} for this event and World revision.`,
    no_match_in_snapshot: 'The pinned snapshot contains no receipt for this event and World revision.',
    evidence_gap: `The pinned ${observation.source} evidence could not be verified. The snapshot question remains open.`,
  };
  return { ...view, status: observation.outcome, conclusion: conclusions[observation.outcome], result: visible(result) };
}

async function decide(store, opened, infer) {
  let denial;
  try {
    denial = verifiedDenial(await store.source(opened.record.sources.denial));
  } catch {
    return openQuestion(opened, 'denial_unavailable');
  }
  let answer;
  try {
    answer = await infer(denial);
  } catch {
    return openQuestion(opened, 'model_unavailable');
  }
  try {
    return decisionRecord(opened, modelDecision(answer, opened));
  } catch {
    return openQuestion(opened, 'invalid_decision');
  }
}

export async function start(store, id, refs, infer, clock = () => new Date()) {
  const opened = await store.create(keyFor(id, 'opened'), opening(id, refs, clock()));
  if (opened) {
    const decision = await decide(store, opened, infer);
    await store.create(keyFor(id, 'decision'), decision);
  }
  return resume(store, id, clock);
}

export async function approve(store, id, digest, proof, refs, clock = () => new Date()) {
  if (typeof digest !== 'string' || !/^[a-f0-9]{64}$/.test(digest)) throw new CaseError(400, 'A SHA-256 digest is required.');
  const opened = await loadOpening(store, id);
  const decision = await store.read(keyFor(id, 'decision'));
  if (!decision) throw new CaseError(409, 'No decision has been recorded.');
  proposal(opened, decision, digest);
  const key = keyFor(id, 'approval');
  const acceptExisting = item => {
    validateApproval(opened, decision, item);
    return visible(item);
  };
  const existing = await store.read(key);
  if (existing) return acceptExisting(existing);
  if (!isDeepStrictEqual(opened.record.sources, refs)) throw new CaseError(409, 'Deployment fixture versions have changed.');
  const acceptedAt = clock().toISOString();
  if (acceptedAt < opened.record.openedAt || acceptedAt >= opened.record.deadline) throw new CaseError(409, 'Review deadline expired.');
  const record = approvalRecord(opened, decision, digest, proof, acceptedAt);
  validateApproval(opened, decision, { record });
  const winner = await store.create(key, record) ?? await store.read(key);
  requireValid(winner, 'Approval write could not be confirmed.');
  return acceptExisting(winner);
}

export const EVIDENCE_ATTEMPTS = 3;

async function readEvidence(read) {
  for (let attempt = 1; attempt <= EVIDENCE_ATTEMPTS; attempt++) {
    try {
      return await read();
    } catch {
      if (attempt < EVIDENCE_ATTEMPTS) await delay(100 * attempt);
    }
  }
  return null;
}

async function observe(store, refs) {
  const denial = await readEvidence(async () => verifiedDenial(await store.source(refs.denial)));
  if (!denial) return { outcome: 'evidence_gap', source: 'denial' };
  const comparison = await readEvidence(async () => compareReceipt(denial, await store.source(refs.alerts)));
  return comparison ?? { outcome: 'evidence_gap', source: 'alerts' };
}

export async function check(store, id, approvalVersion, runnerId, clock = () => new Date()) {
  const opened = await loadOpening(store, id);
  const decision = await store.read(keyFor(id, 'decision'));
  const approval = await store.read(keyFor(id, 'approval'));
  requireValid(approval?.version === approvalVersion && decision, 'Notification does not identify the frozen approval.');
  validateApproval(opened, decision, approval);
  const key = keyFor(id, 'result');
  const verify = item => {
    requireValid(item, 'Result write could not be confirmed.');
    validateResult(opened, decision, approval, item);
    return visible(item);
  };
  const existing = await store.read(key);
  if (existing) return verify(existing);
  const observation = await observe(store, opened.record.sources);
  const record = resultRecord(opened, decision, approval, observation, runnerId, clock().toISOString());
  validateResult(opened, decision, approval, { record });
  return verify(await store.create(key, record) ?? await store.read(key));
}

export function parseNotification(event, bucket) {
  requireValid(event?.eventSource === 'aws:s3' && event.eventName === 'ObjectCreated:Put'
    && event.s3?.bucket?.name === bucket, 'Unexpected notification origin.');
  const object = event.s3.object;
  const match = /^cases\/([^/]+)\/approval\.json$/.exec(decodeURIComponent(object.key.replace(/\+/g, ' ')));
  requireValid(match && typeof object.versionId === 'string' && object.versionId !== 'null' && object.versionId.length > 0,
    'Notification must identify a versioned approval.');
  const id = caseId(match[1]);
  requireValid(id === match[1], 'Invalid approval object key.');
  return { id, version: object.versionId };
}
