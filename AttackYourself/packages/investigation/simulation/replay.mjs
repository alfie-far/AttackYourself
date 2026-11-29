import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { isDeepStrictEqual } from 'node:util';
import { replayJournal } from '../src/journal.mjs';
import { deriveRequest, JOURNAL_FILE, REQUEST_FILE, requestDigest, RESULT_FILE, writeNewJson } from './approval.mjs';
import { CONTROL_CALLER, FIXTURE, OUTSIDE_CALLER, WORLD } from './scenario.mjs';

const MARKERS = new Set(['harmless-fixture-marker']);

function startFixtureHandler(checkpoints) {
  checkpoints.handler = 'started';
  if (!FIXTURE.handlerMayReadMarker) {
    checkpoints.fixture = 'denied';
    return;
  }
  checkpoints.fixture = MARKERS.has('harmless-fixture-marker') ? 'reached' : 'missing';
}

function runFixture(caller) {
  const checkpoints = { invocation: 'denied', handler: 'not-reached', fixture: 'not-reached' };
  if (FIXTURE.permittedCallers.includes(caller)) {
    checkpoints.invocation = 'accepted';
    startFixtureHandler(checkpoints);
  }
  return { caller, checkpoints };
}

export async function simulateInvocation({ directory, approvedDigest }) {
  if (typeof approvedDigest !== 'string' || !/^[a-f0-9]{64}$/.test(approvedDigest)) {
    throw new Error('Operator approval requires the printed simulation request digest');
  }
  const journal = await replayJournal(join(directory, JOURNAL_FILE));
  const request = deriveRequest(journal);
  if (!request) throw new Error('The completed journal has no eligible simulation request');

  const digest = requestDigest(request);
  const stored = JSON.parse(await readFile(join(directory, REQUEST_FILE), 'utf8'));
  if (digest !== approvedDigest || !isDeepStrictEqual(stored, { digest, request })) {
    throw new Error('The approval, frozen request, and replayed journal must match');
  }

  const simulated = runFixture(OUTSIDE_CALLER);
  const positiveControl = runFixture(CONTROL_CALLER);
  const valid = isDeepStrictEqual(positiveControl.checkpoints, {
    invocation: 'accepted', handler: 'started', fixture: 'reached',
  });
  const matches = simulated.checkpoints.invocation === request.prediction.invocation &&
    simulated.checkpoints.handler === request.prediction.handler;
  const result = {
    worldRef: WORLD, requestDigest: digest, journalHead: request.journalHead, scope: 'synthetic-fixture',
    at: new Date().toISOString(), prediction: request.prediction, simulated, positiveControl,
    outcome: !valid ? 'control-failed' : matches ? 'prediction-matched' : 'prediction-contradicted',
  };
  await writeNewJson(join(directory, RESULT_FILE), result);
  return result;
}
