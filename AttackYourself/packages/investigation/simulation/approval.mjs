import { createHash } from 'node:crypto';
import { writeFile } from 'node:fs/promises';
import { isDeepStrictEqual } from 'node:util';
import { CHECKPOINTS, CONTROL_CALLER, observations, OUTSIDE_CALLER, PROPOSITION, SUBJECT, TOOL, WORLD } from './scenario.mjs';

export const JOURNAL_FILE = 'episode.jsonl';
export const REQUEST_FILE = 'simulation-request.json';
export const RESULT_FILE = 'simulation-result.json';

export async function writeNewJson(path, value) {
  await writeFile(path, JSON.stringify(value, null, 2) + '\n', { flag: 'wx', mode: 0o600 });
}

export function deriveRequest({ events, projection }) {
  const [hypothesis] = projection.hypotheses;
  if (projection.status !== 'completed' || projection.worldRef !== WORLD ||
      projection.hypotheses.length !== 1 || hypothesis.proposition !== PROPOSITION ||
      !['supported', 'rejected'].includes(hypothesis.status)) {
    return null;
  }

  const acquired = events.some(event => event.type === 'observation.received' && event.data.tool === TOOL &&
    event.data.observation.id === 'fixture-invocation-policy');
  if (!acquired) return null;

  const authored = observations();
  if (projection.observations.length !== authored.length || !authored.every(expected => {
    const observed = projection.observations.find(observation => observation.id === expected.id);
    return observed && observed.worldRef === WORLD && observed.subject === SUBJECT &&
      observed.kind === expected.kind && isDeepStrictEqual(observed.source, expected.source) &&
      isDeepStrictEqual(observed.facts, expected.facts) && hypothesis.evidenceRefs.includes(expected.id);
  })) {
    return null;
  }

  const predictsDenial = hypothesis.status === 'supported';
  return {
    kind: 'synthetic-lambda-invocation-simulation',
    status: 'awaiting-approval',
    worldRef: WORLD,
    subject: SUBJECT,
    caller: OUTSIDE_CALLER,
    positiveControlCaller: CONTROL_CALLER,
    checkpoints: CHECKPOINTS,
    episodeId: projection.episodeId,
    journalHead: events.at(-1).hash,
    hypothesis,
    prediction: {
      invocation: predictsDenial ? 'denied' : 'accepted',
      handler: predictsDenial ? 'not-reached' : 'started',
    },
  };
}

export function requestDigest(request) {
  return createHash('sha256').update(JSON.stringify(request)).digest('hex');
}
