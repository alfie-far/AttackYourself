import test from 'node:test';
import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { mkdtemp, readFile, readdir, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { fixture, run } from '../successor/fixture.mjs';
import { deliver, start, step } from '../successor/executive.mjs';
import { assess, confirmsRemoval } from '../successor/evidence.mjs';
import { createTrace, replay } from '../successor/trace.mjs';

const exec = promisify(execFile);
const r1 = 'lambda-descriptor-lab@1';
const r2 = 'lambda-descriptor-lab@2';
const opening = '2026-11-22T00:03:00.000Z';
const returnedAt = '2026-11-24T00:00:00.000Z';

async function directory(t) {
  const root = await mkdtemp(join(tmpdir(), 'question-test-'));
  t.after(() => rm(root, { recursive: true, force: true }));
  return join(root, 'trace');
}

async function begin(t) {
  const dir = await directory(t);
  const f = await fixture();
  await createTrace(dir);
  const episode = await start(dir, f.contract, opening);
  return { ...f, dir, episode };
}

test('the two-revision run retains a qualified denial and links the confirmed removal', async t => {
  const dir = await directory(t);
  const live = await run(dir);
  const [first, second] = live.episodes;
  assert.equal(live.episodes.length, 2);
  assert.notEqual(first.id, second.id);
  assert.equal(first.worldRef, r1);
  assert.equal(second.worldRef, r2);
  assert.equal(second.predecessorId, first.id);
  assert.equal(first.closure.prediction, 'denied');
  assert.match(first.closure.reason, /fixture assumption/);
  assert.deepEqual(first.closure.citations.map(c => c.observationId), ['obs-identity-allow-001', 'obs-scp-deny-002']);
  assert.deepEqual(live.decisions.map(d => d.reason), ['impact-unknown', 'cited-deny-removed']);
  assert.equal(live.decisions[0].admitted, false);
  assert.equal(live.decisions[0].previousReassessment, '2026-11-29T00:03:15.000Z');
  assert.equal(first.closure.reassessAt, live.decisions[0].previousReassessment);
  assert.deepEqual(second.closure.removed, { worldRef: r1, observationId: 'obs-scp-deny-002' });
  assert.equal(second.closure.prediction, 'unresolved');
  assert.match(second.closure.gap, /Bucket policy coverage and required request context/);
  assert.deepEqual(second.closure.citations.map(c => c.worldRef), [r2, r2, r2]);
  assert.deepEqual(live.spend, { fixtureReads: 4, modelCalls: 0 });
  const files = await readdir(dir);
  const redelivered = await deliver(dir, live.decisions[1].event, returnedAt);
  assert.deepEqual(redelivered, live.decisions[1]);
  assert.deepEqual(await readdir(dir), files);
  const cli = fileURLToPath(new URL('../successor/replay.mjs', import.meta.url));
  assert.deepEqual(JSON.parse((await exec(process.execPath, [cli, dir])).stdout), live);
  await assert.rejects(run(dir), { code: 'EEXIST' });
});

test('a fresh worker resumes a committed observation with its deadline and original spend', async t => {
  const {dir, episode, readSource} = await begin(t);
  const firstRead = await step(dir, episode.id, '2026-11-22T00:03:20.000Z', readSource);
  const before = (await replay(dir)).episodes[0];
  assert.deepEqual(before.evidence, [firstRead.observation]);
  assert.equal(before.spend.fixtureReads, 1);
  const fileBefore = await readFile(join(dir, '000003.json'));
  const cli = fileURLToPath(new URL('../successor/run.mjs', import.meta.url));
  const { stdout } = await exec(process.execPath, [cli, '--resume', dir]);
  const after = JSON.parse(stdout).episodes[0];
  assert.equal(after.id, before.id);
  assert.equal(after.deadline, before.deadline);
  assert.deepEqual(after.evidence[0], before.evidence[0]);
  assert.deepEqual(after.spend, { fixtureReads: 2, modelCalls: 0 });
  assert.deepEqual(await readFile(join(dir, '000003.json')), fileBefore);
  assert.equal(after.closure.closedAt, '2026-11-22T00:03:30.000Z');
  assert.equal(after.reads.length, 2);
});

test('scope, source and time checks exclude invalid evidence and preserve the spent attempt', async t => {
  for (const [name, change] of Object.entries({
    role: obs => { obs.subject += '-other'; }, revision: obs => { obs.worldRef = r2; },
    action: obs => { obs.facts.action = 's3:PutObject'; }, resource: obs => { obs.facts.resource = '*'; },
    capture: obs => { obs.ingestedAt = returnedAt; }, applicability: obs => { delete obs.facts.applicability; },
    source: obs => { obs.source.reference = 'invented'; }, missing: () => { throw Error('unavailable'); },
  })) {
    await t.test(name, async t => {
      const {dir, episode, readSource} = await begin(t);
      await step(dir, episode.id, opening, readSource);
      await step(dir, episode.id, opening, async id => {
        const obs = await readSource(id);
        change(obs);
        return obs;
      });
      const closure = await step(dir, episode.id, opening, () => assert.fail());
      assert.equal(closure.prediction, 'unresolved');
      const [record] = (await replay(dir)).episodes;
      assert.equal(record.spend.fixtureReads, 2);
      assert.equal(record.evidence.length, 1);
      assert.ok(record.reads[1].failure);
    });
  }
});

test('closure checks policy meaning independently of source IDs and retained citations', async () => {
  const { readSource, contract } = await fixture();
  const [allow, deny] = await Promise.all(contract.policy.sources[r1].map(readSource));
  const episode = {id: 'example', worldRef: r1, evidence: [allow, deny]};
  assert.equal(assess(episode, contract.question).prediction, 'denied');
  deny.facts.applicability = 'unknown';
  assert.equal(assess(episode, contract.question).prediction, 'unresolved');
  assert.equal(assess({...episode, evidence: [allow]}, contract.question).prediction, 'unresolved');
});

test('the fixture clock expires an interrupted episode before another inquiry', async t => {
  const {dir, episode, readSource} = await begin(t);
  await step(dir, episode.id, opening, readSource);
  const result = await step(dir, episode.id, episode.deadline, () => assert.fail());
  assert.equal(result.stop, 'deadline');
  assert.equal(result.prediction, 'unresolved');
  assert.equal((await replay(dir)).spend.fixtureReads, 1);
});

test('early timer is durably declined and the due timer admits once within the World budget', async t => {
  const dir = await directory(t);
  const { event } = await fixture();
  const original = await run(dir);
  const [,second] = original.episodes;
  const early = event('early', 'reassess', second.id, r2);
  const rejection = await deliver(dir, early, returnedAt);
  assert.equal(rejection.reason, 'reassessment-early');
  assert.deepEqual(await deliver(dir, early, second.closure.reassessAt), rejection);
  const due = event('due', 'reassess', second.id, r2);
  const [a, b] = await Promise.all([deliver(dir, due, second.closure.reassessAt), deliver(dir, due, second.closure.reassessAt)]);
  assert.deepEqual(a, b);
  assert.equal(a.reason, 'reassessment-due');
  assert.equal((await replay(dir)).episodes.length, 3);
  const beforeResume = await replay(dir);
  const resumed = await run(dir, {resume: true});
  assert.deepEqual(resumed.decisions, beforeResume.decisions);
  assert.deepEqual(resumed.episodes.slice(0, 2), original.episodes);
  const last = resumed.episodes.at(-1);
  assert.equal(last.id, a.episodeId);
  assert.equal(last.closure.prediction, 'unresolved');
  assert.equal((await deliver(dir, event('over-budget', 'reassess', last.id, r2), last.closure.reassessAt)).reason,
    'world-episode-budget');
});

test('only the scoped return fulfilling the recorded request opens an early successor', async t => {
  const dir = await directory(t);
  const {event, readSource} = await fixture();
  const [,second] = (await run(dir)).episodes;
  const observation = JSON.parse(await readFile(new URL('../fixtures/bucket-policy-return.json', import.meta.url)));
  const returned = event('return', 'evidence-return', second.id, r2, {
    requestId: second.closure.evidenceRequest.id, observation,
  });
  for (const [id, patch] of Object.entries({
    request: {requestId:'different'}, question: {questionId:'different'}, revision: {worldRef:r1},
    scope: {subject:{...returned.subject,functionId:'different'}}, source: {observation: {...observation,source:{kind:'owner',reference:'promise'}}},
    report: {observation:{...observation,facts:{...observation.facts,sourceRecord:'promised'}}}, missing: {observation:null},
  })) {
    assert.equal((await deliver(dir, {...returned, ...patch, id}, returnedAt)).admitted, false);
  }
  const decision = await deliver(dir, returned, returnedAt);
  assert.equal(decision.reason, 'evidence-request-fulfilled');
  assert.deepEqual(await deliver(dir, returned, returnedAt), decision);
  await step(dir, decision.episodeId, returnedAt, readSource);
  const beforeResume = await replay(dir);
  const resumed = await run(dir, {resume: true});
  assert.deepEqual(resumed.decisions, beforeResume.decisions);
  assert.deepEqual(resumed.episodes.slice(0, 2), beforeResume.episodes.slice(0, 2));
  const third = resumed.episodes.at(-1);
  assert.equal(third.closure.prediction, 'unresolved');
  assert.equal(third.closure.gap, 'Required request context is unverified.');
  assert.equal(third.closure.evidenceRequest, null);
  assert.ok(third.closure.citations.some(c => c.observationId === observation.id));
});

test('a revision notice, an uncited denial and a changed event payload cannot admit a successor', async t => {
  const {dir, episode, event, revisionTwo, readSource} = await begin(t);
  await step(dir, episode.id, opening, readSource);
  await step(dir, episode.id, opening, () => { throw Error('source unavailable'); });
  await step(dir, episode.id, opening, readSource);
  const notice = event('notice', 'revision-notice', episode.id, r2);
  assert.equal((await deliver(dir, notice, returnedAt)).reason, 'impact-unknown');
  const removal = event('removal', 'removal', episode.id, r2, {observation:revisionTwo.removal});
  assert.equal((await deliver(dir, removal, returnedAt)).reason, 'cited-deny-removal-unconfirmed');
  await assert.rejects(deliver(dir, {...removal, id:notice.id}, returnedAt), /Conflicting payload/);
  assert.equal((await replay(dir)).episodes.length, 1);
  assert.equal(confirmsRemoval({worldRef:r1, closure:{prediction:'denied', denyRef:'other'}}, revisionTwo.removal), false);
});

test('replay detects a modified entry', async t => {
  const {dir} = await begin(t);
  const path = join(dir, '000001.json');
  const entry = JSON.parse(await readFile(path));
  entry.data.episode.deadline = opening;
  await writeFile(path, JSON.stringify(entry));
  await assert.rejects(replay(dir), /Invalid trace entry/);
});

test('workers charge one reservation before a competing source read', async t => {
  const {dir, episode, readSource} = await begin(t);
  let calls = 0;
  let release;
  let started;
  const gate = new Promise(resolve => { release = resolve; });
  const reading = new Promise(resolve => { started = resolve; });
  async function counted(id) {
    calls++;
    if (calls === 1) {
      started();
      await gate;
    }
    return readSource(id);
  }
  const winner = step(dir, episode.id, opening, counted);
  await reading;
  try {
    const pending = await replay(dir);
    assert.equal(pending.spend.fixtureReads, 1);
    assert.equal(pending.episodes[0].reads[0].status, 'pending');
    const competitors = await Promise.all([step(dir, episode.id, opening, counted), step(dir, episode.id, opening, counted)]);
    assert.ok(competitors.every(result => result.pending));
    assert.equal(calls, 1);
  } finally {
    release();
    await winner;
  }
  await step(dir, episode.id, opening, counted);
  assert.equal(calls, 2);
  assert.equal((await replay(dir)).spend.fixtureReads, calls);
});

test('invalid and decreasing clocks fail before any inquiry or budget charge', async t => {
  const {dir, episode} = await begin(t);
  let calls = 0;
  for (const clock of ['invalid', '2026-11-22T00:02:59Z']) {
    await assert.rejects(step(dir, episode.id, clock, () => { calls++; }), /clock/);
  }
  assert.equal(calls, 0);
  assert.equal((await replay(dir)).spend.fixtureReads, 0);
});

test('recovery preserves an indeterminate charge and the CLI reports a declined removal', async t => {
  const {dir, episode, readSource} = await begin(t);
  let started;
  let release;
  const reading = new Promise(resolve => { started = resolve; });
  const gate = new Promise(resolve => { release = resolve; });
  const original = step(dir, episode.id, opening, async id => {
    started();
    await gate;
    return readSource(id);
  });
  await reading;
  try {
    const cli = fileURLToPath(new URL('../successor/run.mjs', import.meta.url));
    const {stdout} = await exec(process.execPath, [cli, '--resume', dir]);
    const result = JSON.parse(stdout);
    assert.equal(result.episodes.length, 1);
    const [first] = result.episodes;
    assert.equal(first.closure.stop, 'indeterminate-read');
    assert.equal(first.reads[0].status, 'indeterminate');
    assert.equal(result.spend.fixtureReads, 1);
    assert.equal(first.closure.prediction, 'unresolved');
    assert.equal(result.decisions.at(-1).reason, 'cited-deny-removal-unconfirmed');
    assert.deepEqual(await replay(dir), result);
    assert.deepEqual(await run(dir, {resume: true}), result);
  } finally {
    release();
    await original;
  }
  assert.equal((await replay(dir)).episodes[0].evidence.length, 0);
});

test('a missing identity Allow preserves the scoped Deny and names the missing evidence', async t => {
  const {dir, episode, readSource} = await begin(t);
  await step(dir, episode.id, opening, () => { throw Error('identity source unavailable'); });
  await step(dir, episode.id, opening, readSource);
  const state = await run(dir, {resume: true});
  const first = state.episodes[0];
  assert.equal(first.closure.prediction, 'unresolved');
  assert.match(first.closure.gap, /identity Allow/);
  assert.deepEqual(first.closure.citations.map(c => c.observationId), ['obs-scp-deny-002']);
  assert.equal(state.decisions.at(-1).reason, 'cited-deny-removed');
  assert.deepEqual(await replay(dir), state);
});
