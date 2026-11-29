import assert from 'node:assert/strict';
import { access, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { replayJournal } from '../src/journal.mjs';
import { JOURNAL_FILE, REQUEST_FILE, RESULT_FILE } from '../simulation/approval.mjs';
import { investigateInvocation, scriptedDecisionModel } from '../simulation/episode.mjs';
import { simulateInvocation } from '../simulation/replay.mjs';
import { TOOL, WORLD } from '../simulation/scenario.mjs';

async function episodeDirectory(t) {
  const parent = await mkdtemp(join(tmpdir(), 'ay-invocation-test-'));
  t.after(() => rm(parent, { recursive: true, force: true }));
  return join(parent, 'episode');
}

function changeDecision(modify, inspect = () => {}) {
  const script = scriptedDecisionModel();
  return {
    async generateDecision(input) {
      inspect(JSON.parse(input.prompt));
      const response = await script.generateDecision(input);
      const decision = JSON.parse(response.text);
      return { ...response, text: JSON.stringify(modify(decision)) };
    },
  };
}

test('investigation ends with an evidence-bound request; an approved replay traces both callers', async t => {
  const directory = await episodeDirectory(t);
  const captured = [];
  const model = changeDecision(decision => decision, prompt => {
    captured.push(prompt);
    assert.deepEqual(prompt.allowedTools.map(tool => tool.name), [TOOL]);
    assert.ok(!JSON.stringify(prompt).includes('positiveControl'));
    assert.ok(!JSON.stringify(prompt).includes('checkpoints'));
  });
  const episode = await investigateInvocation({ directory, model });
  assert.equal(episode.conclusion.status, 'completed');
  assert.equal(episode.replayVerified, true);
  assert.equal(episode.decisions, 4);
  assert.equal(episode.observationCalls, 1);
  assert.equal(episode.modelTokens, 0);
  assert.equal(captured[0].observations.length, 1);
  assert.equal(captured.at(-1).observations.length, 2);
  const { request, digest } = episode.approval;
  assert.equal(request.worldRef, WORLD);
  assert.equal(request.status, 'awaiting-approval');
  assert.deepEqual(request.hypothesis.evidenceRefs, ['fixture-handler', 'fixture-invocation-policy']);
  assert.deepEqual(request.prediction, { invocation: 'denied', handler: 'not-reached' });
  const { events } = await replayJournal(episode.journalPath);
  assert.equal(request.journalHead, events.at(-1).hash);
  assert.equal(events.at(-1).type, 'episode.terminated');
  await assert.rejects(access(join(directory, RESULT_FILE)), { code: 'ENOENT' });

  await assert.rejects(simulateInvocation({ directory }), /Operator approval/);
  await assert.rejects(simulateInvocation({ directory, approvedDigest: '0'.repeat(64) }), /must match/);
  await assert.rejects(access(join(directory, RESULT_FILE)), { code: 'ENOENT' });

  const result = await simulateInvocation({ directory, approvedDigest: digest });
  assert.equal(result.outcome, 'prediction-matched');
  assert.equal(result.requestDigest, digest);
  assert.equal(result.journalHead, request.journalHead);
  assert.deepEqual(result.simulated.checkpoints, { invocation: 'denied', handler: 'not-reached', fixture: 'not-reached' });
  assert.deepEqual(result.positiveControl.checkpoints, { invocation: 'accepted', handler: 'started', fixture: 'reached' });
  await assert.rejects(simulateInvocation({ directory, approvedDigest: digest }), { code: 'EEXIST' });
  assert.deepEqual(JSON.parse(await readFile(join(directory, RESULT_FILE), 'utf8')), result);
});

test('the same replay contradicts an incorrect prediction', async t => {
  const directory = await episodeDirectory(t);
  const model = changeDecision(decision => {
    if (decision.kind === 'revise') decision.hypothesis.status = 'rejected';
    return decision;
  });
  const episode = await investigateInvocation({ directory, model });
  assert.deepEqual(episode.approval.request.prediction, { invocation: 'accepted', handler: 'started' });
  assert.equal((await simulateInvocation({ directory, approvedDigest: episode.approval.digest })).outcome,
    'prediction-contradicted');
});

test('a modified request or journal cannot be approved against the frozen digest', async t => {
  const directory = await episodeDirectory(t);
  const episode = await investigateInvocation({ directory });
  const input = { directory, approvedDigest: episode.approval.digest };
  const requestPath = join(directory, REQUEST_FILE);
  const original = await readFile(requestPath, 'utf8');
  const changed = JSON.parse(original);
  changed.request.subject = 'different-subject';
  await writeFile(requestPath, JSON.stringify(changed));
  await assert.rejects(simulateInvocation(input), /must match/);
  await writeFile(requestPath, original);

  const journalPath = join(directory, JOURNAL_FILE);
  const journal = await readFile(journalPath, 'utf8');
  await writeFile(journalPath, journal.replace('episode.terminated', 'episode.changed'));
  await assert.rejects(simulateInvocation(input), /hash mismatch/);
  await assert.rejects(access(join(directory, RESULT_FILE)), { code: 'ENOENT' });
});

test('inconclusive episodes and predictions missing required evidence cannot request a replay', async t => {
  const inconclusive = await investigateInvocation({
    directory: await episodeDirectory(t),
    model: changeDecision(() => ({ kind: 'conclude', outcome: 'inconclusive', reason: 'Insufficient evidence.' })),
  });
  assert.equal(inconclusive.conclusion.status, 'inconclusive');
  assert.equal(inconclusive.approval, null);

  const directory = await episodeDirectory(t);
  const unsupported = await investigateInvocation({ directory, model: changeDecision(decision => {
    if (decision.kind === 'revise') decision.hypothesis.evidenceRefs = ['fixture-invocation-policy'];
    return decision;
  }) });
  assert.equal(unsupported.conclusion.status, 'completed');
  assert.equal(unsupported.approval, null);
  await assert.rejects(access(join(directory, REQUEST_FILE)), { code: 'ENOENT' });
  await assert.rejects(simulateInvocation({ directory, approvedDigest: '0'.repeat(64) }), /no eligible/);
});

test('the investigator has no simulation capability', async t => {
  const directory = await episodeDirectory(t);
  const episode = await investigateInvocation({ directory, model: changeDecision(decision =>
    decision.kind === 'observe' ? { ...decision, tool: 'simulate' } : decision) });
  assert.equal(episode.conclusion.status, 'policy_denied');
  assert.equal(episode.approval, null);
  const { events } = await replayJournal(episode.journalPath);
  assert.ok(events.some(event => event.type === 'capability.denied'));
  await assert.rejects(access(join(directory, REQUEST_FILE)), { code: 'ENOENT' });
});
