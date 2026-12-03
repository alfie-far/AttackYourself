import { isDeepStrictEqual } from 'node:util';
import { requireNonEmpty } from '../src/contracts.mjs';
import { assess, confirmsRemoval, fulfilsRequest, scopedEvidence } from './evidence.mjs';
import { transition } from './trace.mjs';

const after = (at, milliseconds) => new Date(Date.parse(at) + milliseconds).toISOString();

function openEpisode(contract, number, worldRef, at, predecessorId, triggerId, evidence) {
  return {
    id: 'episode-' + number, questionId: contract.question.id, predecessorId, triggerId,
    worldRef, asOf: contract.question.asOf[worldRef], openedAt: at,
    deadline: after(at, contract.policy.durationMs), evidence, reads: [],
    spend: { fixtureReads: 0, modelCalls: 0 }, closure: null,
  };
}

export function start(directory, contract, at) {
  return transition(directory, state => {
    if (state.contract) throw new Error('Standing question already opened');
    const episode = openEpisode(contract, 1, contract.policy.worldRevisions[0], at, null, 'fixture-start', []);
    return { entry: { type: 'question.opened', at, data: { contract, episode } }, result: episode };
  });
}

function current(state, id) {
  const episode = state.episodes.at(-1);
  if (!episode || episode.id !== id) throw new Error('Episode is not current');
  return episode;
}

function closureEntry(state, episode, at, stop) {
  const closure = {
    ...assess(episode, state.contract.question), stop, closedAt: at,
    reassessAt: after(at, state.contract.policy.reassessAfterMs),
  };
  return { entry: { type: 'episode.closed', at, data: { episodeId: episode.id, closure } }, result: closure };
}

// Only the worker that publishes the reservation may read the source. A
// recovering worker can retire the pending attempt without repeating it.
export async function step(directory, episodeId, at, readSource, { recoverSourceId } = {}) {
  const next = await transition(directory, state => {
    const episode = current(state, episodeId);
    if (episode.closure) return { result: episode.closure };
    const { policy } = state.contract;
    if (Date.parse(at) >= Date.parse(episode.deadline)) return closureEntry(state, episode, at, 'deadline');
    const pending = episode.reads.find(read => read.status === 'pending');
    if (pending) {
      if (recoverSourceId === pending.sourceId) return closureEntry(state, episode, at, 'indeterminate-read');
      return { result: { pending: true, sourceId: pending.sourceId } };
    }
    const sourceId = policy.sources[episode.worldRef].find(id => !episode.reads.some(read => read.sourceId === id));
    if (!sourceId) return closureEntry(state, episode, at, 'sources-exhausted');
    if (episode.spend.fixtureReads >= policy.maxFixtureReads) return closureEntry(state, episode, at, 'read-budget');
    return {
      entry: { type: 'observation.reserved', at, data: { episodeId, sourceId } },
      result: { reserved: true, sourceId, worldRef: episode.worldRef, contract: state.contract },
    };
  });
  if (!next.reserved) return next;
  const { sourceId, contract, worldRef } = next;
  let observation = null;
  let failure = null;
  try {
    const raw = await readSource(sourceId);
    if (raw?.id !== sourceId) throw new Error('Requested observation is missing or mismatched');
    observation = scopedEvidence(raw, contract, worldRef, at);
  } catch (error) {
    failure = String(error.message ?? error);
  }
  return transition(directory, state => {
    const episode = state.episodes.find(record => record.id === episodeId);
    if (episode.closure) return { result: episode.closure };
    const read = episode.reads.at(-1);
    if (read.sourceId !== sourceId || read.status !== 'pending') throw new Error('Read reservation changed');
    if (Date.parse(state.clock) >= Date.parse(episode.deadline)) return closureEntry(state, episode, state.clock, 'deadline');
    const data = { episodeId, sourceId, observation, failure };
    return { entry: { type: 'observation.checked', at: state.clock, data }, result: data };
  });
}

function evaluateTrigger(state, event, at) {
  const { question, policy } = state.contract;
  const last = state.episodes.at(-1);
  if (event.predecessorId !== last.id || !last.closure) return { reason: 'predecessor-not-current-and-closed' };
  if (event.questionId !== question.id || !isDeepStrictEqual(event.subject, question.subject) ||
      !policy.worldRevisions.includes(event.worldRef)) return { reason: 'outside-question-scope' };
  const sameWorld = last.worldRef === event.worldRef;
  const nextRevision = policy.worldRevisions[policy.worldRevisions.indexOf(last.worldRef) + 1];
  if (!sameWorld && event.worldRef !== nextRevision) return { reason: 'stale-revision' };
  if (event.kind === 'revision-notice') return { reason: 'impact-unknown' };

  // Only observations effective for the new contract may seed its evidence.
  const seed = sameWorld ? last.evidence.filter(obs =>
    obs.kind === 'fixture.scp_change' || obs.kind === 'fixture.bucket_policy_inventory') : [];
  if (event.kind === 'reassess') {
    if (!sameWorld) return { reason: 'timer-world-mismatch' };
    if (Date.parse(at) < Date.parse(last.closure.reassessAt)) return { reason: 'reassessment-early' };
  } else if (event.kind === 'removal' || event.kind === 'evidence-return') {
    let observation;
    try {
      observation = scopedEvidence(event.observation, state.contract, event.worldRef, at);
    } catch (error) {
      return { reason: 'invalid-trigger-evidence', detail: error.message };
    }
    if (event.kind === 'removal') {
      if (event.worldRef !== nextRevision || !confirmsRemoval(last, observation)) {
        return { reason: 'cited-deny-removal-unconfirmed' };
      }
    } else if (!fulfilsRequest(last.closure.evidenceRequest, event, observation)) {
      return { reason: 'evidence-request-mismatch' };
    }
    seed.push(observation);
  } else return { reason: 'unknown-trigger' };

  // Both revisions belong to one World and consume the same admission budget.
  if (state.episodes.length >= policy.maxEpisodesPerWorld) return { reason: 'world-episode-budget' };
  return {
    reason: { reassess: 'reassessment-due', removal: 'cited-deny-removed', 'evidence-return': 'evidence-request-fulfilled' }[event.kind],
    episode: openEpisode(state.contract, state.episodes.length + 1, event.worldRef, at, last.id, event.id, seed),
  };
}

export function deliver(directory, event, at) {
  requireNonEmpty(event?.id, 'event.id');
  return transition(directory, state => {
    const recorded = state.decisions.find(decision => decision.event.id === event.id);
    if (recorded) {
      if (!isDeepStrictEqual(recorded.event, event)) throw new Error('Conflicting payload for recorded trigger ID');
      return { result: recorded };
    }
    const { episode = null, reason, detail } = evaluateTrigger(state, event, at);
    const decision = {
      at, event, reason, ...(detail && { detail }), admitted: Boolean(episode),
      episodeId: episode?.id ?? null, previousReassessment: state.episodes.at(-1).closure?.reassessAt ?? null,
    };
    return { entry: { type: 'trigger.decided', at, data: { decision, episode } }, result: decision };
  });
}
