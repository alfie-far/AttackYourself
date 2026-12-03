import { readFile } from 'node:fs/promises';
import { isDeepStrictEqual } from 'node:util';
import { deliver, start, step } from './executive.mjs';
import { createTrace, replay } from './trace.mjs';

const load = async name => JSON.parse(await readFile(new URL('../fixtures/' + name, import.meta.url), 'utf8'));

export async function fixture() {
  const [world, question, manifest, revisionTwo] = await Promise.all([
    load('lambda-iam-world.json'), load('standing-question.json'),
    load('standing-policy.json'), load('policy-revision-two.json'),
  ]);
  const initialWorld = world.world.id + '@' + world.world.revision;
  if (world.world.id !== question.worldId ||
      !world.entities.some(item => item.id === question.subject.functionId && item.executionRole === question.subject.role) ||
      !world.entities.some(item => item.type === 'AWS::S3::Bucket' && item.arn + '/*' === question.subject.resource) ||
      initialWorld !== revisionTwo.previousWorldRef ||
      !isDeepStrictEqual(manifest.worldRevisions, [initialWorld, revisionTwo.worldRef])) {
    throw new Error('Fixture World descriptor or revision mismatch');
  }
  const { pins, ...policy } = manifest;
  const contract = { question, policy, pins };
  const [allow, deny] = policy.sources[initialWorld];
  async function readSource(id) {
    if (id === allow) return load('identity-allow.json');
    if (id === deny) return load('scp-deny.json');
    return [revisionTwo.allow, revisionTwo.coverage].find(obs => obs.id === id);
  }
  const event = (id, kind, predecessorId, worldRef, extra = {}) => ({
    id, kind, questionId: question.id, subject: question.subject, worldRef, predecessorId, ...extra,
  });
  return { contract, readSource, event, revisionTwo };
}

async function finish(directory, checkpoint, readSource, recoverSourceId) {
  let current = checkpoint;
  while (!current.episodes.at(-1).closure) {
    const at = new Date(Date.parse(current.clock) + 5000).toISOString();
    const episode = current.episodes.at(-1);
    const result = await step(directory, episode.id, at, readSource, { recoverSourceId });
    current = await replay(directory);
    if (result.pending) break;
  }
  return current;
}

export async function run(directory, { resume = false } = {}) {
  const { contract, readSource, event, revisionTwo } = await fixture();
  if (!resume) {
    await createTrace(directory);
    await start(directory, contract, '2026-11-22T00:03:00.000Z');
  }
  let state = await replay(directory);
  if (!isDeepStrictEqual(contract, state.contract)) throw new Error('Fixture contract changed since activation');
  const pending = state.episodes.at(-1).reads.find(read => read.status === 'pending');
  state = await finish(directory, state, readSource, resume ? pending?.sourceId : undefined);
  const first = state.episodes[0];
  if (state.episodes.length > 1 || !first.closure) return state;

  const notice = event('notice-2', 'revision-notice', first.id, revisionTwo.worldRef);
  const noticeTime = new Date(Math.max(Date.parse(state.clock), Date.parse('2026-11-23T00:00:00Z'))).toISOString();
  await deliver(directory, notice, noticeTime);
  const removal = event('confirmed-2', 'removal', first.id, revisionTwo.worldRef, { observation: revisionTwo.removal });
  const removalTime = new Date(Math.max(Date.parse(noticeTime), Date.parse('2026-11-23T00:03:00Z'))).toISOString();
  const decision = await deliver(directory, removal, removalTime);
  const redelivery = await deliver(directory, removal, removalTime);
  if (!isDeepStrictEqual(decision, redelivery)) throw new Error('Removal decision differs on redelivery');
  return finish(directory, await replay(directory), readSource);
}
