import { randomUUID } from 'node:crypto';
import { readFile, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { ActivationController } from '../src/activation.mjs';
import { EpisodeController } from '../src/episode.mjs';
import { EpisodeJournal, replayJournal } from '../src/journal.mjs';
import { labelObservation } from '../src/labelling.mjs';
import { ModelInvestigationStrategy } from '../src/model-strategy.mjs';
import { collectLabSnapshot, labObservations } from './observations.mjs';
import { fingerprint, PROPOSITION, SCENARIOS, stableJson, TOOL } from './scope.mjs';

const JOURNAL = 'episode.jsonl';
const FROZEN = 'frozen.json';
const COMPARISON = 'comparison.json';
const ACTIVATION = {
  id: 'policy-aws-permission-lab', version: 1, triggerLabel: 'question.effective-s3-access',
  mandate: `Evaluate this exact proposition: "${PROPOSITION}" Start one candidate hypothesis with this exact proposition. Use the permitted configuration observation to test it. Support it for predicted access or reject it for predicted denial. State unverified restrictions and request-context assumptions explicitly. Use inconclusive if the configuration is insufficient.`,
  permittedTools: [TOOL], limits: { maxDecisions: 7, maxToolCalls: 1, maxDurationMs: 120_000 },
};
const RULES = {
  id: 'aws-permission-lab', version: 1,
  rules: [{ id: 's3-read-question', match: { kind: 'aws.lambda.configuration', facts: { action: 's3:GetObject' } },
    labels: [ACTIVATION.triggerLabel] }],
};

function same(left, right) {
  return stableJson(left) === stableJson(right);
}

function summary({ events, projection }) {
  const unsupportedAssertions = projection.hypotheses.filter(hypothesis =>
    hypothesis.proposition !== PROPOSITION || !hypothesis.evidenceRefs.includes('permission-configuration')
  ).map(({ id, proposition, evidenceRefs }) => ({
    id, proposition, evidenceRefs, reason: 'Claim differs from the lab proposition or lacks a permission observation reference',
  }));
  const hypothesis = projection.hypotheses.length === 1 && projection.hypotheses[0];
  const prediction = projection.status === 'completed' && hypothesis && !unsupportedAssertions.length
    ? { supported: 'allow', rejected: 'deny' }[hypothesis.status] ?? null : null;
  return {
    episodeId: projection.episodeId, worldRef: projection.worldRef, status: projection.status,
    conclusion: projection.termination, hypotheses: projection.hypotheses,
    prediction, unsupportedAssertions,
    semanticReview: 'Free-text reasoning and the applicability of cited evidence require human review.',
    observationProvenance: projection.observations.map(({ id, source, occurredAt, ingestedAt }) =>
      ({ id, source, occurredAt, ingestedAt })),
    toolCalls: projection.toolCalls,
    assertionChecks: events.filter(event => event.type === 'assertion.checked'),
    denials: events.filter(event => event.type.endsWith('.denied')),
    journal: { replayVerified: true, events: events.length, head: events.at(-1).hash },
  };
}

async function writeNew(path, value) {
  await writeFile(path, JSON.stringify(value, null, 2) + '\n', { flag: 'wx', mode: 0o600 });
}

async function snapshot(scope, scenario, read) {
  const observed = await collectLabSnapshot(scope, read, AbortSignal.timeout(25_000));
  if (observed.scenario !== scenario) throw new Error('Observed policies differ from the selected scenario');
  return observed;
}

export async function investigateLab({ scope, scenario, directory, observerIdentity, read, releaseModel, modelId, model }) {
  if (!releaseModel || releaseModel !== modelId) throw new Error('Explicit release to the selected Bedrock model is required');
  const capture = await snapshot(scope, scenario, read);
  const worldRef = `${scope.name}-${randomUUID()}@1`;
  const { initial, permissions } = labObservations(scope, worldRef, capture);
  const mandate = new ActivationController(ACTIVATION).consider(labelObservation(initial, RULES));
  const approved = new Map([initial, permissions].map(observation => [observation.id, stableJson(observation)]));
  const strategy = new ModelInvestigationStrategy({
    model, maxTotalTokens: 12_000,
    allowModelData: state => state.mandate.id === mandate.id && state.mandate.worldRef === worldRef &&
      state.memories.length === 0 && same(state.mandate, mandate) &&
      state.observations.every(observation => approved.get(observation.id) === stableJson(observation)),
    toolCatalog: { [TOOL]: {
      description: 'Read the captured AWS lab policies, runtime configuration, and derived request context.',
      argNames: [], argumentInstructions: 'Use an empty args object.',
    } },
  });
  const journalPath = join(directory, JOURNAL);
  const result = await new EpisodeController({
    journal: new EpisodeJournal(journalPath), assertiveLoop: true, strategy,
    tools: { [TOOL]: { async observe(args, context) {
      if (context.signal.aborted || context.worldRef !== worldRef || Object.keys(args).length) {
        throw new Error('Observation query outside the authorised lab scope');
      }
      return structuredClone(permissions);
    } } },
  }).run(mandate, [initial]);
  const replay = await replayJournal(journalPath);
  if (!same(result, replay.projection)) throw new Error('Journal replay mismatch');
  const frozen = {
    scope, scenario, observerIdentity, modelId,
    modelCalls: strategy.modelCalls, modelTokens: strategy.totalTokens,
    snapshotDigest: permissions.facts.digest, snapshotProvenance: capture.provenance,
    investigation: summary(replay),
  };
  await writeNew(join(directory, FROZEN), frozen);
  return { authorizationDigest: fingerprint(frozen), ...frozen };
}

function parseInvocation(result) {
  if (result.StatusCode !== 200 || result.FunctionError || result.ExecutedVersion !== '$LATEST' ||
      !result.$metadata?.requestId || !result.Payload) throw new Error('Lambda invocation failed or returned an unexpected version');
  let payload;
  try {
    payload = JSON.parse(new TextDecoder().decode(result.Payload));
  } catch {
    throw new Error('Lambda returned invalid verification JSON');
  }
  if (!payload || typeof payload !== 'object' || Object.keys(payload).length !== 4) {
    throw new Error('Lambda response did not satisfy the verification contract');
  }
  if (!['allow', 'deny', 'error'].includes(payload.outcome) ||
      (payload.outcome === 'allow' && payload.code !== 'OK') ||
      (payload.outcome === 'deny' && payload.code !== 'AccessDenied') ||
      (payload.outcome === 'error' && payload.code !== 'S3ServiceError') ||
      ![payload.lambdaRequestId, payload.s3RequestId, payload.code].every(value =>
        typeof value === 'string' && /^[a-zA-Z0-9_-]{1,128}$/.test(value))) {
    throw new Error('Lambda response did not satisfy the verification contract');
  }
  return {
    outcome: payload.outcome, code: payload.code, lambdaRequestId: payload.lambdaRequestId,
    s3RequestId: payload.s3RequestId, invokeRequestId: result.$metadata.requestId,
    executedVersion: result.ExecutedVersion,
  };
}

export async function verifyLab({ scope, scenario, directory, observerIdentity, verifierIdentity, read, invoke, approvedDigest }) {
  const frozen = JSON.parse(await readFile(join(directory, FROZEN), 'utf8'));
  const replay = await replayJournal(join(directory, JOURNAL));
  if (!same(frozen.scope, scope) || frozen.scenario !== scenario || fingerprint(frozen) !== approvedDigest ||
      !same(frozen.investigation, summary(replay))) {
    throw new Error('Frozen investigation does not match the approved scope, digest, or journal');
  }
  if (observerIdentity.principalId !== frozen.observerIdentity.principalId ||
      observerIdentity.principalId === verifierIdentity.principalId) {
    throw new Error('Verification requires the original observer principal and a distinct verifier principal');
  }
  const before = await snapshot(scope, scenario, read);
  if (fingerprint(before.configuration) !== frozen.snapshotDigest) throw new Error('Lab configuration drifted before verification');

  await writeNew(join(directory, 'verification-started.json'), {
    startedAt: new Date().toISOString(), approvedDigest, verifierIdentity,
  });
  let actual = null;
  let after;
  let verificationError = null;
  try {
    actual = parseInvocation(await invoke());
    after = await snapshot(scope, scenario, read);
    if (fingerprint(after.configuration) !== frozen.snapshotDigest) {
      throw new Error('Lab configuration drifted during verification');
    }
  } catch (error) {
    verificationError = error instanceof Error ? error.message : String(error);
  }
  const expected = SCENARIOS[scenario];
  const prediction = frozen.investigation.prediction;
  const verificationValid = verificationError === null && ['allow', 'deny'].includes(actual?.outcome);
  const comparison = {
    ...frozen, expected, actual,
    scenarioMatchesAws: verificationValid ? actual.outcome === expected : null,
    predictionResult: !verificationValid ? 'verification_error' : !prediction ? 'inconclusive'
      : prediction === actual.outcome ? 'correct' : 'incorrect',
    verification: {
      valid: verificationValid, error: verificationError, completedAt: new Date().toISOString(),
      verifierIdentity, approvedDigest, before: before.provenance, after: after?.provenance ?? null,
      actual,
    },
  };
  await writeNew(join(directory, COMPARISON), comparison);
  return comparison;
}
