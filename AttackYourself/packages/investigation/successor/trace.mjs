import { link, mkdir, mkdtemp, readFile, readdir, rm, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { digest } from './evidence.mjs';

const entryName = seq => String(seq).padStart(6, '0') + '.json';

export async function createTrace(directory) {
  await mkdir(directory, { recursive: false });
}

async function readEvents(directory) {
  const names = (await readdir(directory)).filter(name => !name.startsWith('.pending-')).sort();
  const events = [];
  for (const name of names) {
    const seq = events.length + 1;
    if (name !== entryName(seq)) throw new Error('Trace sequence mismatch: ' + name);
    const { hash, ...entry } = JSON.parse(await readFile(join(directory, name), 'utf8'));
    if (entry.seq !== seq || entry.previous !== (events.at(-1)?.hash ?? null) || digest(entry) !== hash) {
      throw new Error('Invalid trace entry: ' + name);
    }
    events.push({ ...entry, hash });
  }
  return events;
}

// A decision and its effects occupy one entry. A hard link publishes only a
// fully written file and cannot overwrite a concurrent worker's decision.
export async function transition(directory, decide) {
  for (;;) {
    const events = await readEvents(directory);
    const state = project(events);
    const { entry, result } = await decide(state);
    if (!entry) return result;
    if (!Number.isFinite(Date.parse(entry.at)) ||
        (events.length && Date.parse(entry.at) < Date.parse(events.at(-1).at))) {
      throw new Error('Invalid or decreasing fixture clock');
    }
    const seq = events.length + 1;
    const record = { seq, previous: events.at(-1)?.hash ?? null, ...entry };
    const pending = await mkdtemp(join(directory, '.pending-'));
    try {
      const path = join(pending, 'entry');
      await writeFile(path, JSON.stringify({ ...record, hash: digest(record) }) + '\n', { flush: true });
      try {
        await link(path, join(directory, entryName(seq)));
      } catch (error) {
        if (error.code === 'EEXIST') continue;
        throw error;
      }
      return result;
    } finally {
      await rm(pending, { recursive: true, force: true });
    }
  }
}

function project(events) {
  const state = { clock: events.at(-1)?.at ?? null, contract: null, episodes: [], decisions: [], spend: { fixtureReads: 0, modelCalls: 0 } };
  for (const { type, data } of events) {
    if (type === 'question.opened') {
      state.contract = data.contract;
      state.episodes.push(data.episode);
    } else if (type === 'trigger.decided') {
      state.decisions.push(data.decision);
      if (data.episode) state.episodes.push(data.episode);
    } else {
      const episode = state.episodes.at(-1);
      if (!episode || episode.id !== data.episodeId || episode.closure) throw new Error('Invalid episode transition');
      if (type === 'observation.reserved') {
        episode.reads.push({ sourceId: data.sourceId, status: 'pending', failure: null });
        episode.spend.fixtureReads++;
        state.spend.fixtureReads++;
      } else if (type === 'observation.checked') {
        const read = episode.reads.at(-1);
        if (read?.status === 'pending' && read.sourceId === data.sourceId) {
          Object.assign(read, { status: 'finished', failure: data.failure });
        } else {
          // Earlier traces charged each read in the observation entry itself.
          if (episode.reads.some(item => item.sourceId === data.sourceId || item.status === 'pending')) {
            throw new Error('Observation does not match reservation');
          }
          episode.reads.push({ sourceId: data.sourceId, status: 'finished', failure: data.failure });
          episode.spend.fixtureReads++;
          state.spend.fixtureReads++;
        }
        if (data.observation) episode.evidence.push(data.observation);
      } else if (type === 'episode.closed') {
        const read = episode.reads.at(-1);
        if (read?.status === 'pending') {
          read.status = 'indeterminate';
          read.failure = 'The reserved read has no committed result.';
        }
        episode.closure = data.closure;
      } else throw new Error('Unknown trace entry: ' + type);
    }
  }
  return state;
}

export async function replay(directory) {
  const events = await readEvents(directory);
  if (!events.length) throw new Error('Empty standing-question trace');
  return project(events);
}
