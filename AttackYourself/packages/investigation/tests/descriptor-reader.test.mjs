import assert from 'node:assert/strict';
import { Readable } from 'node:stream';
import test from 'node:test';
import { readScheduledVersion } from '../../../agentcore/cdk/lambda/descriptor-reader/reader.mjs';
import { refresh } from '../stack-description/refresh.mjs';

const config = {
  publisherArn: 'test-publisher', ruleArn: 'test-rule', region: 'test-region',
  owner: '000000000000', stackArn: 'private-stack-identity', resultPrefix: 'test-results',
};
const version = 'opaque.version/one+%7Eé';
const wake = {
  id: '78fbef6a-706f-4ee3-98ac-9b76b3478d75', source: 'aws.events', 'detail-type': 'Scheduled Event',
  account: config.owner, region: config.region, time: '2026-01-01T00:00:00Z', resources: [config.ruleArn],
};
const event = {
  version: '1.0', requestPayload: wake, requestContext: { functionArn: config.publisherArn + ':$LATEST', condition: 'Success' },
  responseContext: { statusCode: 200 }, responsePayload: { sourceVersion: version },
};
const descriptor = await refresh(config.stackArn, config.region, () => [{
  StackResourceSummaries: [
    { LogicalResourceId: 'PrivateResource', PhysicalResourceId: 'private-name', ResourceStatus: 'CREATE_COMPLETE', ResourceType: 'AWS::Lambda::Function' },
    { LogicalResourceId: 'Starting', PhysicalResourceId: 'private-bucket', ResourceStatus: 'CREATE_IN_PROGRESS', ResourceType: 'AWS::S3::Bucket' },
  ],
}], document => document);
const expected = {
  sourceVersion: version, lambdaCount: 1, bucketCount: 0,
  directStackOnly: true, paginationComplete: true, workloadConfigurationObserved: false,
};

function sse(answer) {
  const json = JSON.stringify(answer);
  return ': heartbeat\r\n\r\n' + [json.slice(0, 11), json.slice(11)].map(delta => 'data: ' + JSON.stringify(delta) + '\r\n\r\n').join('');
}

function boundaries(wire = sse(expected)) {
  const records = new Map();
  const sessions = [];
  return {
    records, sessions,
    async getSource(requestedVersion) {
      assert.equal(requestedVersion, version);
      return { VersionId: version, Body: Readable.from([JSON.stringify(descriptor)]) };
    },
    async createRecord(key, value) {
      if (records.has(key)) return false;
      records.set(key, structuredClone(value));
      return true;
    },
    async invoke(sessionId, prompt) {
      assert.ok(sessionId.length >= 33);
      sessions.push(sessionId);
      assert.deepEqual(JSON.parse(prompt.split('\n').at(-1)), expected);
      for (const secret of [config.stackArn, config.owner, wake.id, config.ruleArn, 'private-name', 'PrivateResource', 'Starting']) {
        assert.ok(!prompt.includes(secret));
      }
      return { statusCode: 200, contentType: 'text/event-stream; charset=utf-8', response: Readable.from([wire.slice(0, 23), wire.slice(23)]) };
    },
  };
}

test('concurrent deliveries preserve one claim and one version-cited scheduled finding', async () => {
  const io = boundaries();
  const deliveries = await Promise.all([readScheduledVersion(event, config, io), readScheduledVersion(event, config, io)]);
  assert.deepEqual(deliveries.map(x => x.status).sort(), ['already-claimed', 'validated']);
  assert.equal(io.sessions.length, 1);
  const [[attemptKey, attempt], [resultKey, result]] = io.records;
  assert.match(attemptKey, /^test-results\/[a-f0-9]{64}\/attempt\.json$/);
  assert.equal(resultKey, attemptKey.replace('attempt.json', 'result.json'));
  assert.equal(attempt.status, 'claimed');
  assert.equal(result.status, 'validated');
  assert.deepEqual(result.answer, expected);
  assert.equal(result.scheduleEventId, wake.id);
  assert.equal(result.capturedAt, descriptor.capturedAt);
  assert.equal(result.runtimeSessionId, attempt.runtimeSessionId);
});

test('wrong citations, unsupported claims, stream errors and oversized output retain an immutable failure', async () => {
  for (const wire of [
    sse({ ...expected, sourceVersion: 'different' }), sse({ ...expected, lambdaCount: 0 }),
    sse({ ...expected, resourceName: 'invented-name' }), 'event: error\ndata: {"error":"secret"}\n\n',
    sse(expected) + 'event: error\ndata: {"error":"secret"}\n\n', 'data: ' + 'A'.repeat(32768), sse(expected).trimEnd(),
  ]) {
    const io = boundaries(wire);
    await assert.rejects(readScheduledVersion(event, config, io), /could not be validated/);
    const result = [...io.records.values()].at(-1);
    assert.equal(result.status, 'unvalidated');
    assert.equal(result.answer, undefined);
    assert.ok(!JSON.stringify(result).includes('secret'));
    const original = [...io.records];
    await readScheduledVersion(event, config, io);
    assert.deepEqual([...io.records], original);
    assert.equal(io.sessions.length, 1);
  }
});

test('reject other invocation sources, mutable versions and inconsistent descriptors before inference', async () => {
  const io = boundaries();
  for (const bad of [
    { ...event, responsePayload: { sourceVersion: 'null' } },
    { ...event, responsePayload: { sourceVersion: 'é'.repeat(513) } },
    { ...event, requestContext: { ...event.requestContext, functionArn: 'other' } },
    { ...event, requestPayload: { ...wake, source: 'manual' } },
    { ...event, requestPayload: { ...wake, resources: ['other-rule'] } },
    { ...event, requestContext: { ...event.requestContext, condition: 'RetriesExhausted' } },
  ]) await assert.rejects(readScheduledVersion(bad, config, io));
  for (const [VersionId, body] of [
    ['other-version', descriptor], [version, { ...descriptor, resources: [] }],
    [version, { ...descriptor, source: { ...descriptor.source, stackArn: 'other' } }], [version, 'a'.repeat(2 * 1024 * 1024)],
  ]) {
    io.getSource = async () => ({ VersionId, Body: Readable.from([JSON.stringify(body)]) });
    await assert.rejects(readScheduledVersion(event, config, io));
  }
  assert.equal(io.records.size, 0);
  assert.equal(io.sessions.length, 0);
});

test('a lost result write leaves the attempt intact and a redelivery cannot repeat inference', async () => {
  const io = boundaries();
  const createRecord = io.createRecord;
  io.createRecord = async (key, value) => {
    if (key.endsWith('/result.json')) throw new Error('result store unavailable');
    return createRecord(key, value);
  };
  await assert.rejects(readScheduledVersion(event, config, io), /store unavailable/);
  assert.deepEqual(await readScheduledVersion(event, config, io), { status: 'already-claimed' });
  assert.equal(io.records.size, 1);
  assert.equal(io.sessions.length, 1);
});
