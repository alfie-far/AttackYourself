import test from 'node:test';
import assert from 'node:assert/strict';
import { dispatch, requestSchema } from '../runtime.js';

const id = '08334887-218e-42af-8840-832143050164';

test('typed operations cannot fall back to prompt invocation with missing or additional fields', () => {
  for (const payload of [
    { operation: 'resumeInvestigation', investigationId: id, target: 'other' },
    { operation: 'startInvestigation', requestId: id, prompt: 'different input' },
    { operation: 'resumeInvestigation', investigationId: 'invalid' },
    { operation: 'startInvestigation', investigationId: id },
    { operation: 'other', prompt: 'text' }, { prompt: 7 },
  ]) assert.equal(requestSchema.safeParse(payload).success, false);
  assert.deepEqual(requestSchema.parse({}), { prompt: '' });
  assert.deepEqual(requestSchema.parse({ prompt: 'hello', metadata: true }), { prompt: 'hello' });
});

test('plain prompts yield the original text chunks and investigation variants bypass the conversation', async () => {
  const called: string[] = [];
  async function* prompt(text: string, session: string) {
    called.push(text, session);
    yield { data: 'first' };
    yield { data: 'second' };
  }
  const chunks = [];
  for await (const chunk of dispatch(requestSchema.parse({ prompt: 'hello' }), 'session-a', prompt)) chunks.push(chunk);
  assert.deepEqual(called, ['hello', 'session-a']);
  assert.deepEqual(chunks, [{ data: 'first' }, { data: 'second' }]);
  for (const payload of [{ operation: 'startInvestigation', requestId: id }, { operation: 'resumeInvestigation', investigationId: id }]) {
    const iterator = dispatch(requestSchema.parse(payload), 'session-b', prompt, async (op, session) => {
      assert.equal(session, 'session-b');
      assert.deepEqual(op, payload);
      throw new Error('typed branch');
    });
    await assert.rejects(iterator.next(), /typed branch/);
  }
  assert.deepEqual(called, ['hello', 'session-a']);
});
