import test from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { resolve } from 'node:path';
import { BedrockRuntimeClient, ConverseCommand } from '@aws-sdk/client-bedrock-runtime';
import { dispatchPublisher, publisherRequest, runPublisher } from '../publisher.js';
import { requestSchema } from '../runtime.js';

function python(objects?: unknown) {
  const args = ['-B', '-m', 'correlate.tests.bridge'];
  if (objects) args.push('recover');
  return JSON.parse(execFileSync('python3', args, { cwd: resolve('../../..'), encoding: 'utf8',
    input: objects ? JSON.stringify(objects) : '' }));
}

const example = python();
function fixture() {
  const { input, scope, time, objects } = structuredClone(example);
  const prefix = 'publisher/' + input.caseId + '/';
  const store = {
    async read(key: string) { return objects[key] ?? null; },
    async source({ key, version }: { key: string; version: string }) {
      assert.equal(objects[key].version, version);
      return objects[key].record;
    },
    async create(key: string, record: unknown) {
      if (objects[key]) return null;
      const item = { version: 'server-' + Object.keys(objects).length, record, bytes: Buffer.from(JSON.stringify(record)) };
      objects[key] = item;
      return item;
    },
  };
  return { input, scope, time, objects, prefix, store };
}

test('Python admission → isolated handler → independent Python validation, even after a lost reply', async t => {
  const { input, scope, time, objects, prefix, store } = fixture();
  const send = t.mock.method(BedrockRuntimeClient.prototype, 'send', async (command: ConverseCommand) => {
    assert.equal(command.input.toolConfig, undefined);
    assert.equal(command.input.inferenceConfig?.maxTokens, 256);
    assert.equal(command.input.modelId, 'amazon.nova-lite-v1:0');
    const text = command.input.messages?.[0].content?.[0].text!;
    assert.doesNotMatch(text, /arn:|000000000000|Statement|control\/unused|example-inventory/);
    const { signalPin, notePin } = JSON.parse(text);
    const answer = { lead: 'verify_rollback', reason: 'temporary_intent', next: 'check_operation_ancestry',
      citation: signalPin, noteCitation: notePin };
    return { stopReason: 'end_turn', usage: { inputTokens: 100, outputTokens: 50 },
      output: { message: { content: [{ text: JSON.stringify(answer) }] } } };
  });
  const dispatch = () => dispatchPublisher(input, op => runPublisher(op, scope, store, undefined, () => time));
  await dispatch().next(); // discard the reply
  const duplicate = await dispatch().next();
  assert.equal(duplicate.value?.data.status, 'proposed');
  assert.equal(send.mock.callCount(), 1);
  const checked = python(objects);
  assert.equal(checked.status, 'checked');
  assert.equal(checked.operationOutcome, 'UPDATE_COMPLETE');
  assert.deepEqual(checked.usage, { inputTokens: 100, outputTokens: 50 });
  objects[prefix + 'outcome.json'].record.proposal.noteCitation = '0'.repeat(64);
  assert.equal(python(objects).status, 'ambiguous');
});

test('publisher requests cannot select a prompt, fixture, source or budget, and default off', async () => {
  const { input } = fixture();
  for (const extra of [{ prompt: 'x' }, { requestId: 'x' }, { source: 'other' }, { budget: 2 },
    { caseId: '../bad' }, { operation: 'startInvestigation' }])
    assert.equal(publisherRequest.safeParse({ ...input, ...extra }).success, false);
  assert.equal(requestSchema.safeParse(input).success, false);
  const enabled = process.env.PUBLISHER_ENABLED;
  delete process.env.PUBLISHER_ENABLED;
  try { await assert.rejects(dispatchPublisher(input).next(), /disabled/); }
  finally { if (enabled) process.env.PUBLISHER_ENABLED = enabled; }
});

test('closed, missing, expired or changed sources cannot spend an attempt', async () => {
  for (const fault of ['expired', 'closed', 'missing', 'changed', 'scope', 'budget']) {
    const { input, scope, time, objects, prefix, store } = fixture();
    const mandate = objects[prefix + 'mandate.json'].record;
    if (fault === 'expired') mandate.deadlineMs = time;
    if (fault === 'closed') objects[prefix + 'closed.json'] = {};
    if (fault === 'missing') delete objects[prefix + 'evidence.json'];
    if (fault === 'changed') objects['publisher-control/change-note.json'].record.text = 'Injected';
    if (fault === 'scope') mandate.scope = '0'.repeat(64);
    if (fault === 'budget') mandate.maxCalls = 2;
    let calls = 0;
    const result = await runPublisher(input, scope, store, async () => {
      calls++; throw new Error();
    }, () => time).catch(() => ({ status: 'refused' }));
    assert.equal(result.status, 'refused');
    assert.equal(calls, 0);
    assert.equal(objects[prefix + 'attempt.json'], undefined);
  }
});

test('a timeout or false citation leaves one durable attempt over repeat invocations', async () => {
  for (const fault of ['timeout', 'wrong-pin']) {
    const { input, scope, time, store, objects, prefix } = fixture();
    let calls = 0;
    const operation = () => runPublisher(input, scope, store, async evidence => {
      calls++;
      if (fault === 'timeout') throw new Error('timeout');
      return { answer: { lead: 'verify_rollback', reason: 'temporary_intent', citation: '0'.repeat(64),
        noteCitation: evidence.notePin, next: 'check_operation_ancestry' }, usage: null };
    }, () => time);
    assert.equal((await operation()).status, 'inconclusive');
    delete objects[prefix + 'outcome.json']; // runtime died after reserving
    assert.equal((await operation()).status, 'ambiguous');
    assert.equal(calls, 1);
  }
});
