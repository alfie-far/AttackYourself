import { createHash } from 'node:crypto';
import { isDeepStrictEqual } from 'node:util';

export const WORLD = 'synthetic-alert-demo/v1';
export const EVENT = 'demo-read-001';
export const QUESTION = 'Does the pinned alert snapshot contain a receipt for demo-read-001 in this World revision?';
export const SOURCES = { denial: 'world/v1/denial.json', alerts: 'world/v1/alerts.json' };
export const COVERAGE = 'Synthetic alert receipts in the declared snapshot only.';
export const COMPARISON = 'compare_event_id_and_world_revision';
export const TTL_MS = 15 * 60 * 1000;
export const predictions = ['match_expected', 'no_match_expected'];
export const decisionReasons = {
  request_receipt: 'receipt_needed', leave_open: 'missing_receipt', conclude: 'denial_established',
};
const rationales = {
  receipt_needed: 'The rule predicts an alert. Checking the pinned snapshot would settle whether it contains a receipt.',
  missing_receipt: 'The denial is recorded. Receipt evidence is still missing for this event.',
  denial_established: 'The denial establishes the read outcome. The snapshot question remains open.',
};
export const predictionPremises = {
  denial_matches_rule: 'The recorded S3 denial meets the condition described by the synthetic rule.',
  rule_expects_receipt: 'The rule predicts a receipt for that event.',
  rule_is_expectation: 'The rule describes expected behavior. Its execution has not been observed.',
  coverage_is_limited: 'A receipt outside the pinned snapshot would not settle this snapshot question.',
};
export const decisionResponseSchema = {
  type: 'object',
  additionalProperties: false,
  properties: {
    disposition: { type: 'string', enum: Object.keys(decisionReasons) },
    citation: { type: 'string', description: 'Copy the event ID from the observed denial.' },
    reason: { type: 'string', enum: Object.values(decisionReasons) },
    prediction: { type: 'string', enum: predictions },
    predictionBasis: { type: 'array', minItems: 1, items: { type: 'string', enum: Object.keys(predictionPremises) } },
  },
  required: ['disposition', 'citation', 'reason', 'prediction', 'predictionBasis'],
};
export const DENIAL = {
  synthetic: true, worldRevision: WORLD, eventId: EVENT, operation: 's3:GetObject',
  outcome: 'AccessDenied', expectedRule: 'Record an alert receipt for this denied read.',
};

export class CaseError extends Error {
  constructor(status, message) { super(message); this.status = status; }
}

export function requireValid(condition, message) {
  if (!condition) throw new Error(message);
}

export function caseId(input) {
  const uuid = /^(?:[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}|00000000-0000-0000-0000-000000000000|ffffffff-ffff-ffff-ffff-ffffffffffff)$/i;
  if (typeof input !== 'string' || !uuid.test(input)) {
    throw new CaseError(400, 'A UUID investigation ID is required.');
  }
  return input.toLowerCase();
}

export function validVersion(value) {
  return typeof value === 'string' && value !== 'null' && value.length > 0 && value.length <= 1024;
}

export function exactFields(value, fields) {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    && isDeepStrictEqual(Object.keys(value).sort(), [...fields].sort());
}

export function timestamp(value) {
  return typeof value === 'string' && Number.isFinite(Date.parse(value)) && new Date(value).toISOString() === value;
}

export const digestOf = bytes => createHash('sha256').update(bytes).digest('hex');
export const keyFor = (id, stage) => `cases/${caseId(id)}/${stage}.json`;

export function pins(denialVersion, alertVersion) {
  requireValid(validVersion(denialVersion) && validVersion(alertVersion), 'Both fixture versions are required.');
  return { denial: { key: SOURCES.denial, version: denialVersion }, alerts: { key: SOURCES.alerts, version: alertVersion } };
}

export function opening(id, refs, now) {
  return { synthetic: true, caseId: caseId(id), worldRevision: WORLD, eventId: EVENT, question: QUESTION,
    sources: pins(refs.denial.version, refs.alerts.version), openedAt: now.toISOString(),
    deadline: new Date(now.getTime() + TTL_MS).toISOString() };
}

export function validateOpening(id, item) {
  const record = item.record;
  requireValid(timestamp(record.openedAt) && isDeepStrictEqual(record, opening(id, record.sources, new Date(record.openedAt))),
    'Invalid case opening.');
}

export function verifiedDenial(data) {
  requireValid(isDeepStrictEqual(data, DENIAL), 'Invalid denial evidence.');
  return data;
}

export function modelDecision(answer, opened) {
  const { disposition, reason, prediction, predictionBasis, citation } = answer ?? {};
  requireValid(exactFields(answer, ['disposition', 'reason', 'prediction', 'predictionBasis', 'citation'])
    && typeof disposition === 'string' && Object.hasOwn(decisionReasons, disposition) && decisionReasons[disposition] === reason
    && Array.isArray(predictionBasis) && predictionBasis.length >= 1 && predictionBasis.length <= 3
    && predictionBasis.every(basis => typeof basis === 'string' && Object.hasOwn(predictionPremises, basis))
    && new Set(predictionBasis).size === predictionBasis.length && predictions.includes(prediction) && citation === EVENT, 'Unsupported model answer.');
  return { disposition, reason, rationale: rationales[reason], prediction,
    modelReasoning: predictionBasis.map(premise => ({ premise, explanation: predictionPremises[premise] })), citation: opened.record.sources.denial,
    missingEvidence: opened.record.sources.alerts, comparison: disposition === 'request_receipt' ? COMPARISON : null };
}

export function decisionRecord(opened, content) {
  return { synthetic: true, caseId: opened.record.caseId, worldRevision: WORLD, openingVersion: opened.version, ...content };
}

export const failureReasons = {
  denial_unavailable: 'The pinned denial evidence was unavailable or invalid.',
  model_unavailable: 'The bounded model turn did not return a complete response.',
  invalid_decision: 'The model answer failed the citation or decision contract.',
};

export function openQuestion(opened, reason) {
  return decisionRecord(opened, { disposition: 'leave_open', rationale: failureReasons[reason], reason,
    prediction: null, citation: reason === 'denial_unavailable' ? null : opened.record.sources.denial,
    missingEvidence: opened.record.sources.alerts, comparison: null });
}

export function validateDecision(opened, item) {
  const d = item.record;
  let expected;
  if (Object.hasOwn(failureReasons, d.reason)) {
    expected = openQuestion(opened, d.reason);
  } else {
    expected = decisionRecord(opened, modelDecision({
      disposition: d.disposition, reason: d.reason, prediction: d.prediction, predictionBasis: d.modelReasoning?.map(entry => entry.premise), citation: EVENT,
    }, opened));
  }
  requireValid(isDeepStrictEqual(expected, d), 'Decision does not match opening.');
}

export function proposal(opened, decision, digest) {
  validateDecision(opened, decision);
  if (decision.record.disposition !== 'request_receipt' || digest !== digestOf(decision.bytes)) {
    throw new CaseError(409, 'No pending receipt comparison matches this digest.');
  }
}

export function signatureBytes(encoded) {
  if (typeof encoded !== 'string' || encoded.length > 96) return null;
  const bytes = Buffer.from(encoded, 'base64');
  return bytes.length >= 8 && bytes.length <= 72 && bytes[0] === 0x30 && bytes.toString('base64') === encoded ? bytes : null;
}

export function approvalRecord(opened, decision, digest, proof, acceptedAt) {
  return { synthetic: true, caseId: opened.record.caseId, worldRevision: WORLD, openingVersion: opened.version,
    decisionVersion: decision.version, decisionDigest: digest, sources: opened.record.sources,
    principal: proof.principal, signingKeyArn: proof.signingKeyArn, signature: proof.signature, acceptedAt };
}

export function validateApproval(opened, decision, approval) {
  const a = approval.record;
  proposal(opened, decision, a.decisionDigest);
  requireValid(typeof a.principal === 'string' && /^arn:[a-z0-9-]+:iam::[0-9]{12}:role\/[\w+=,.@-]{1,64}$/.test(a.principal)
    && typeof a.signingKeyArn === 'string' && /^arn:[a-z0-9-]+:kms:[a-z0-9-]+:[0-9]{12}:key\/[a-f0-9-]+$/.test(a.signingKeyArn)
    && signatureBytes(a.signature) && timestamp(a.acceptedAt)
    && a.acceptedAt >= opened.record.openedAt && a.acceptedAt < opened.record.deadline
    && isDeepStrictEqual(a, approvalRecord(opened, decision, a.decisionDigest, a, a.acceptedAt)), 'Invalid approval.');
}

export function compareReceipt(denial, alerts) {
  verifiedDenial(denial);
  requireValid(exactFields(alerts, ['synthetic', 'worldRevision', 'coverage', 'receipts']) && alerts.synthetic === true
    && alerts.worldRevision === WORLD && alerts.coverage === COVERAGE && Array.isArray(alerts.receipts)
    && alerts.receipts.length <= 256, 'Invalid snapshot.');
  for (const entry of alerts.receipts) {
    requireValid(exactFields(entry, ['eventId', 'worldRevision', 'alertId']) && [entry.eventId, entry.worldRevision, entry.alertId]
      .every(value => typeof value === 'string' && value.length > 0 && value.length <= 128), 'Invalid receipt.');
  }
  const match = alerts.receipts.find(entry => entry.eventId === denial.eventId && entry.worldRevision === denial.worldRevision);
  return match ? { outcome: 'matched', alertId: match.alertId, coverage: COVERAGE }
    : { outcome: 'no_match_in_snapshot', coverage: COVERAGE };
}

export function resultRecord(opened, decision, approval, observation, runnerInvocationId, completedAt) {
  const { outcome } = observation;
  const comparison = outcome === 'evidence_gap' ? 'unresolved'
    : (outcome === 'matched') === (decision.record.prediction === 'match_expected') ? 'supports' : 'contradicts';
  return { synthetic: true, caseId: opened.record.caseId, worldRevision: WORLD, eventId: EVENT,
    openingVersion: opened.version, decisionVersion: decision.version, decisionDigest: approval.record.decisionDigest,
    approvalVersion: approval.version, sources: opened.record.sources, observation, comparison, runnerInvocationId, completedAt };
}

export function validateResult(opened, decision, approval, result) {
  const r = result.record;
  const obs = r.observation;
  const valid = obs?.outcome === 'matched' && exactFields(obs, ['outcome', 'coverage', 'alertId'])
      && obs.coverage === COVERAGE && typeof obs.alertId === 'string' && obs.alertId.length > 0 && obs.alertId.length <= 128
    || obs?.outcome === 'no_match_in_snapshot' && isDeepStrictEqual(obs, { outcome: obs.outcome, coverage: COVERAGE })
    || obs?.outcome === 'evidence_gap' && exactFields(obs, ['outcome', 'source']) && Object.hasOwn(SOURCES, obs.source);
  requireValid(valid && timestamp(r.completedAt) && r.completedAt >= approval.record.acceptedAt
    && typeof r.runnerInvocationId === 'string' && r.runnerInvocationId.length > 0
    && isDeepStrictEqual(r, resultRecord(opened, decision, approval, obs, r.runnerInvocationId, r.completedAt)), 'Result linkage is invalid.');
}
