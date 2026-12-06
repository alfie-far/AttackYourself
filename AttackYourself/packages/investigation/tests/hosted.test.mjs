import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createHash, generateKeyPairSync, sign, verify as verifyEc } from 'node:crypto';
import {
  compareReceipt, decisionReasons, EVENT, keyFor, opening, pins, TTL_MS, WORLD,
} from '../../../app/AdversaryAgent/hosted/contract.mjs';
import { approve, check, resume, start } from '../../../app/AdversaryAgent/hosted/journal.mjs';
import { handleApproval, handleDelivery } from '../../../agentcore/cdk/lambda/hosted/handlers.mjs';

const id = '778588ed-065d-4ae9-a34a-f9cd8b09521d';
const refs = pins('denial-version-1', 'alert-version-7');
const config = { refs, bucket: 'test-journal', reviewerArn: 'arn:aws:iam::111122223333:role/Reviewer',
  signingKeyArn: 'arn:aws:kms:us-east-1:111122223333:key/00000000-0000-4000-8000-000000000001' };
const reviewerKeys = generateKeyPairSync('ec', { namedCurve: 'prime256v1' });
// Stand-in for KMS Verify, binding the signature to the same byte sequence sent by the handler.
const verify = (digest, sig) => verifyEc('sha256', digest, reviewerKeys.publicKey, sig);
const signDigest = (digest, key = reviewerKeys.privateKey) => sign('sha256', Buffer.from(digest, 'hex'), key).toString('base64');
const proof = digest => ({ principal: config.reviewerArn, signingKeyArn: config.signingKeyArn, signature: signDigest(digest) });
const principal = 'arn:aws:sts::111122223333:assumed-role/Reviewer/local-session';
const started = Date.parse('2026-12-06T15:00:00Z');
const clock = () => new Date(started);
const late = () => new Date(started + TTL_MS);
const fixture = name => JSON.parse(readFileSync(new URL(`../fixtures/hosted/${name}.json`, import.meta.url)));
const answer = { disposition: 'request_receipt', reason: 'receipt_needed', citation: EVENT, prediction: 'match_expected',
  predictionBasis: ['denial_matches_rule', 'rule_expects_receipt'] };

function database() {
  const records = new Map(), reads = [];
  const sources = { denial: fixture('denial'), alerts: fixture('alerts') };
  let counter = 0;
  return { records, sources, reads, async read(key) { return records.get(key) ?? null; },
    async source(ref) {
      const source = Object.keys(refs).find(name => refs[name].key === ref.key && refs[name].version === ref.version);
      assert.ok(source);
      reads.push(source);
      if (!sources[source]) throw new Error('Evidence inaccessible.');
      return sources[source];
    },
    async create(key, record) {
      if (records.has(key)) return null;
      const item = { bytes: Buffer.from(JSON.stringify(record)), record, version: `v${++counter}` };
      records.set(key, item);
      return item;
    } };
}

const approvalEvent = digest => ({ httpMethod: 'POST', resource: '/investigations/{id}/approval', pathParameters: { id },
  requestContext: { identity: { userArn: principal } }, body: JSON.stringify({ digest, signature: signDigest(digest) }) });
const sqs = (version, attempt = 1, key = keyFor(id, 'approval')) => ({ Records: [{ messageId: 'message-1',
  attributes: { ApproximateReceiveCount: String(attempt) }, body: JSON.stringify({ Records: [{
    eventSource: 'aws:s3', eventName: 'ObjectCreated:Put', s3: { bucket: { name: config.bucket }, object: { key, versionId: version } },
  }] }) }] });

test('approval survives disconnect, duplicate delivery and a fresh session with original evidence', async () => {
  const db = database();
  let calls = 0;
  const infer = denial => { assert.deepEqual(denial, db.sources.denial); calls++; return answer; };
  const states = await Promise.all(Array.from({ length: 8 }, () => start(db, id, refs, infer, clock)));
  const state = await resume(db, id, clock);
  assert.equal(calls, 1);
  assert.deepEqual(db.reads, ['denial']);
  assert.ok(states.every(s => ['pending_decision', 'pending_approval'].includes(s.status)));
  assert.equal(state.status, 'pending_approval');
  // The model selects the reason by meaning. Displayed prose is rendered by the controller.
  assert.equal(state.decision.reason, 'receipt_needed');
  assert.match(state.decision.rationale, /pinned snapshot/);
  assert.equal(state.decision.digest, createHash('sha256').update(db.records.get(keyFor(id, 'decision')).bytes).digest('hex'));
  assert.deepEqual(state.decision.citation, refs.denial);
  assert.deepEqual(state.decision.missingEvidence, refs.alerts);
  const event = approvalEvent(state.decision.digest);
  const responses = await Promise.all([handleApproval(event, config, db, verify, clock), handleApproval(event, config, db, verify, clock)]);
  const receipt = JSON.parse(responses[0].body);
  assert.equal(receipt.principal, config.reviewerArn);
  assert.equal(receipt.signingKeyArn, config.signingKeyArn);
  assert.deepEqual(receipt.sources, refs);
  assert.deepEqual(responses[0], responses[1]);
  assert.equal(responses[0].statusCode, 200);
  assert.equal((await resume(db, id, late)).status, 'pending_check');
  // Only the queue consumer runs between acceptance and reopening the case.
  for (const runnerId of ['checker-one', 'checker-two']) {
    assert.deepEqual(await handleDelivery(sqs(receipt.version), { awsRequestId: runnerId }, config, db, late), { batchItemFailures: [] });
  }
  const reopened = await resume({ ...db }, id, late);
  assert.deepEqual(reopened.opened, state.opened);
  assert.deepEqual(reopened.decision, state.decision);
  assert.deepEqual(reopened.approval, receipt);
  assert.equal(reopened.status, 'matched');
  assert.equal(reopened.result.observation.alertId, 'demo-alert-001');
  assert.equal(reopened.result.comparison, 'supports');
  assert.equal(reopened.result.runnerInvocationId, 'checker-one');
  assert.equal(reopened.result.approvalVersion, receipt.version);
  assert.equal(reopened.result.decisionDigest, state.decision.digest);
  assert.deepEqual(reopened.result.sources, refs);
  assert.deepEqual(await handleApproval(event, config, db, verify, late), responses[0]);
  assert.deepEqual(await start(db, id, refs, infer, late), reopened);
  assert.deepEqual(db.reads, ['denial', 'denial', 'alerts']);
  assert.equal(calls, 1);
});

test('orphan reservation expires, duplicate start never spends another call', async () => {
  const db = database();
  await db.create(keyFor(id, 'opened'), opening(id, refs, clock()));
  assert.equal((await start(db, id, refs, assert.fail, clock)).status, 'pending_decision');
  assert.equal((await start(db, id, refs, assert.fail, late)).status, 'inconclusive');
  const res = await handleApproval(approvalEvent('a'.repeat(64)), config, db, verify, clock);
  assert.equal(res.statusCode, 409);
  assert.equal(db.records.size, 1);
});

test('invalid citations, unsupported claims, malformed answers and service failures leave the question open', async () => {
  for (const [infer, reason] of [
    [() => ({ ...answer, citation: 'unseen-alert' }), 'invalid_decision'],
    [() => ({ ...answer, reason: 'monitoring_detected_the_read' }), 'invalid_decision'],
    [() => ({ ...answer, rationale: 'Monitoring detected the read.' }), 'invalid_decision'],
    [() => ({ ...answer, operation: 'other' }), 'invalid_decision'],
    [() => null, 'invalid_decision'], [() => { throw Error(); }, 'model_unavailable'],
  ]) {
    const db = database();
    const state = await start(db, id, refs, infer, clock);
    assert.equal(state.status, 'leave_open');
    assert.equal(state.decision.reason, reason);
    assert.equal(state.decision.prediction, null);
    assert.deepEqual(state.decision.citation, refs.denial);
    await assert.rejects(approve(db, id, state.decision.digest, proof(state.decision.digest), refs, clock), { status: 409 });
  }
  const db = database();
  db.sources.denial = null;
  const state = await start(db, id, refs, assert.fail, clock);
  assert.equal(state.decision.reason, 'denial_unavailable');
  assert.equal(state.decision.citation, null);
});

test('stopping dispositions preserve the prediction and cannot be approved', async () => {
  for (const disposition of ['conclude', 'leave_open']) {
    const db = database();
    const state = await start(db, id, refs, () => ({ ...answer, disposition, reason: decisionReasons[disposition] }), clock);
    assert.equal(state.status, disposition);
    assert.equal(state.decision.prediction, answer.prediction);
    await assert.rejects(approve(db, id, state.decision.digest, proof(state.decision.digest), refs, clock), { status: 409 });
  }
});

test('review rejects unexpected identities, stale/missing/expired proposals, mutated bytes, sources and input fields', async () => {
  const db = database();
  const missing = await handleApproval(approvalEvent('0'.repeat(64)), config, db, verify, clock);
  assert.equal(missing.statusCode, 404);
  const { decision } = await start(db, id, refs, () => answer, clock);
  const event = approvalEvent(decision.digest);
  assert.equal((await handleApproval({ ...event, requestContext: { identity: { userArn: principal.replace('Reviewer', 'Other') } } }, config, db, verify, clock)).statusCode, 403);
  assert.equal((await handleApproval({ ...event, body: JSON.stringify({ digest: decision.digest, principal }) }, config, db, verify, clock)).statusCode, 400);
  assert.equal((await handleApproval(approvalEvent('0'.repeat(64)), config, db, verify, clock)).statusCode, 409);
  assert.equal((await handleApproval(event, config, db, verify, late)).statusCode, 409);
  assert.equal((await handleApproval(event, { ...config, refs: pins('new', 'pins') }, db, verify, clock)).statusCode, 409);
  const item = db.records.get(keyFor(id, 'decision'));
  item.bytes = Buffer.concat([item.bytes, Buffer.from('\n')]);
  assert.equal((await handleApproval(event, config, db, verify, clock)).statusCode, 409);
  assert.equal(db.records.size, 2);
});

test('comparison checks both fields, limits negative claims to coverage and reconciles both predictions', async () => {
  for (const prediction of ['match_expected', 'no_match_expected']) {
    for (const matched of [true, false]) {
      const db = database();
      if (!matched) db.sources.alerts.receipts = [
        { eventId: 'other', worldRevision: WORLD, alertId: 'unrelated' },
        { eventId: EVENT, worldRevision: 'other-revision', alertId: 'unrelated' },
      ];
      const { decision } = await start(db, id, refs, () => ({ ...answer, prediction }), clock);
      const receipt = await approve(db, id, decision.digest, proof(decision.digest), refs, clock);
      const results = await Promise.all(['runner-1', 'runner-2'].map(runner => check(db, id, receipt.version, runner, late)));
      assert.deepEqual(results[0], results[1]);
      assert.equal(results[0].observation.outcome, matched ? 'matched' : 'no_match_in_snapshot');
      assert.equal(results[0].observation.coverage, db.sources.alerts.coverage);
      assert.equal(results[0].comparison, matched === (prediction === 'match_expected') ? 'supports' : 'contradicts');
    }
  }
});

test('unavailable or invalid evidence is retried then recorded as an unresolved gap', async () => {
  for (const source of ['denial', 'alerts']) {
    const db = database();
    const { decision } = await start(db, id, refs, () => answer, clock);
    const receipt = await approve(db, id, decision.digest, proof(decision.digest), refs, clock);
    db.sources[source] = source === 'denial' ? null : { ...db.sources.alerts, receipts: [{}] };
    db.reads.length = 0;
    assert.deepEqual(await handleDelivery(sqs(receipt.version, 1), { awsRequestId: 'one' }, config, db, late),
      { batchItemFailures: [] });
    const { result } = await resume(db, id, late);
    assert.equal(db.reads.filter(name => name === source).length, 3);
    assert.deepEqual(result.observation, { outcome: 'evidence_gap', source });
    assert.equal(result.comparison, 'unresolved');
  }
});

test('worker rejects unrelated notifications, stale approval versions, and tampered journal linkage', async () => {
  const db = database();
  const { decision } = await start(db, id, refs, () => answer, clock);
  const receipt = await approve(db, id, decision.digest, proof(decision.digest), refs, clock);
  for (const event of [sqs('wrong-version'), sqs(receipt.version, 1, keyFor(id, 'decision'))]) {
    assert.deepEqual(await handleDelivery(event, { awsRequestId: 'worker' }, config, db, late), { batchItemFailures: [{ itemIdentifier: 'message-1' }] });
  }
  assert.deepEqual(db.reads, ['denial']);
  await check(db, id, receipt.version, 'worker', late);
  db.records.get(keyFor(id, 'result')).record.approvalVersion = 'wrong-version';
  await assert.rejects(check(db, id, receipt.version, 'retry', late), /linkage/);
  assert.throws(() => compareReceipt(db.sources.denial, { ...db.sources.alerts, worldRevision: 'elsewhere' }), /snapshot/);
});

test('a forged proxy event cannot create or retrieve approval without the reviewer signature of the exact digest', async () => {
  const db = database();
  const { decision } = await start(db, id, refs, () => answer, clock);
  const event = approvalEvent(decision.digest);
  const otherKeys = generateKeyPairSync('ec', { namedCurve: 'prime256v1' });
  const forged = [signDigest(decision.digest, otherKeys.privateKey), signDigest('0'.repeat(64)), 'not-a-signature'];
  const send = signature => handleApproval({ ...event, body: JSON.stringify({ digest: decision.digest, signature }) },
    config, db, verify, clock);
  for (const signature of forged) assert.equal((await send(signature)).statusCode, 403);
  assert.equal(db.records.size, 2);
  assert.equal((await handleApproval(event, config, db, verify, clock)).statusCode, 200);
  for (const signature of forged) assert.equal((await send(signature)).statusCode, 403);
  assert.equal(db.records.size, 3);
});

test('model-selected prediction premises survive review and can differ for the same disposition and prediction', async () => {
  for (const basis of [['rule_expects_receipt'], ['denial_matches_rule', 'rule_is_expectation']]) {
    const db = database();
    const state = await start(db, id, refs, () => ({ ...answer, predictionBasis: basis }), clock);
    assert.equal(state.status, 'pending_approval');
    assert.deepEqual(state.decision.modelReasoning.map(entry => entry.premise), basis);
    assert.ok(state.decision.modelReasoning.every(entry => entry.explanation.length > 0));
    const approval = await handleApproval(approvalEvent(state.decision.digest), config, db, verify, clock);
    assert.equal(approval.statusCode, 200);
    assert.deepEqual((await resume(db, id, clock)).decision, state.decision);
  }
  for (const invalid of [[], ['receipt_observed'], ['rule_is_expectation', 'rule_is_expectation']]) {
    const state = await start(database(), id, refs, () => ({ ...answer, predictionBasis: invalid }), clock);
    assert.equal(state.decision.reason, 'invalid_decision');
  }
});

test('a high queue receive count does not exhaust the actual evidence-read budget', async () => {
  const db = database();
  const { decision } = await start(db, id, refs, () => answer, clock);
  const receipt = await approve(db, id, decision.digest, proof(decision.digest), refs, clock);
  const source = db.source;
  let attempts = 0;
  db.source = async ref => {
    if (ref.key === refs.alerts.key && ++attempts === 1) throw new Error('Transient evidence service error.');
    return source(ref);
  };
  const response = await handleDelivery(sqs(receipt.version, 5), { awsRequestId: 'fifth-delivery' }, config, db, late);
  assert.deepEqual(response, { batchItemFailures: [] });
  assert.equal(attempts, 2);
  assert.equal((await resume(db, id, late)).status, 'matched');
});

test('replay logs attribute frozen sources and original writer independently of the current delivery', async t => {
  const db = database();
  const log = t.mock.method(console, 'info', () => {});
  const { decision } = await start(db, id, refs, () => answer, clock);
  const event = approvalEvent(decision.digest);
  const accepted = await handleApproval(event, config, db, verify, clock);
  const nextConfig = { ...config, refs: pins('next-denial', 'next-alerts') };
  assert.deepEqual(await handleApproval(event, nextConfig, db, verify, late), accepted);
  const approvalLog = JSON.parse(log.mock.calls.at(-1).arguments[0]);
  assert.deepEqual(approvalLog.sources, refs);
  const version = JSON.parse(accepted.body).version;
  for (const invocation of ['writer', 'replay']) await handleDelivery(sqs(version), { awsRequestId: invocation }, nextConfig, db, late);
  const resultLog = JSON.parse(log.mock.calls.at(-1).arguments[0]);
  assert.equal(resultLog.runnerInvocationId, 'writer');
  assert.equal(resultLog.deliveryInvocationId, 'replay');
  assert.equal(resultLog.messageId, 'message-1');
  assert.deepEqual(resultLog.sources, refs);
});
