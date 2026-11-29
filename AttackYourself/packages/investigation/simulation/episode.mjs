import { mkdir } from 'node:fs/promises';
import { dirname, join } from 'node:path';
import { isDeepStrictEqual } from 'node:util';
import { ActivationController } from '../src/activation.mjs';
import { EpisodeController } from '../src/episode.mjs';
import { EpisodeJournal, replayJournal } from '../src/journal.mjs';
import { labelObservation } from '../src/labelling.mjs';
import { ModelInvestigationStrategy } from '../src/model-strategy.mjs';
import { deriveRequest, JOURNAL_FILE, REQUEST_FILE, requestDigest, writeNewJson } from './approval.mjs';
import { observations, PROPOSITION, TOOL, WORLD } from './scenario.mjs';

const activation = {
  id: 'synthetic-lambda-invocation', version: 1, triggerLabel: 'question.lambda-invocation',
  mandate: `Evaluate this exact proposition: "${PROPOSITION}" Cite the handler and invocation policy observations. The fixture is synthetic and the simulation result has yet to be observed. State a falsifier and ask the operator for approval to run the fixed offline simulation in your conclusion if the evidence supports a prediction.`,
  permittedTools: [TOOL],
  limits: { maxDecisions: 6, maxToolCalls: 1, maxDurationMs: 120_000 },
};

const ruleset = {
  id: 'synthetic-lambda-invocation', version: 1,
  rules: [{ id: 'fixture-handler', match: { kind: 'synthetic.lambda.handler' }, labels: [activation.triggerLabel] }],
};

export function scriptedDecisionModel() {
  return {
    async generateDecision({ prompt }) {
      const state = JSON.parse(prompt);
      const [handler, policy] = state.observations;
      const [previous] = state.hypotheses;
      let decision;
      if (!previous) {
        decision = {
          kind: 'hypothesise', reason: 'The handler can reach the marker once started. Caller admission is unknown.',
          hypothesis: {
            id: 'caller-admission', proposition: PROPOSITION,
            falsifier: 'The out-of-policy caller starts the handler in the synthetic simulation.',
            status: 'candidate', evidenceRefs: [handler.id], assumptions: ['The fixture describes the handler.'],
          },
        };
      } else if (!policy) {
        decision = { kind: 'observe', tool: TOOL, args: {}, reason: 'Read the admission rules for the fixture caller.' };
      } else if (previous.status === 'candidate') {
        const denied = !policy.facts.permittedCallers.split(',').includes(policy.facts.evaluatedCaller) &&
          policy.facts.defaultDecision === 'deny';
        decision = {
          kind: 'revise', reason: 'The admission policy gives the basis for a prediction about handler execution.',
          hypothesis: {
            id: previous.id, proposition: previous.proposition, falsifier: previous.falsifier,
            status: denied ? 'supported' : 'rejected', evidenceRefs: [handler.id, policy.id],
            assumptions: ['The simulation is configured to apply the authored admission policy.'],
          },
        };
      } else {
        decision = {
          kind: 'conclude', outcome: 'completed',
          reason: 'Approval requested for the fixed offline invocation simulation and its positive control.',
        };
      }
      return {
        text: JSON.stringify(decision), modelId: 'scripted-fixture',
        stopReason: 'end_turn', usage: { inputTokens: 0, outputTokens: 0 },
      };
    },
  };
}

export async function investigateInvocation({ directory, model = scriptedDecisionModel() }) {
  const [handler, policy] = observations();
  const mandate = new ActivationController(activation).consider(labelObservation(handler, ruleset));
  const approved = new Map([handler, policy].map(observation => [observation.id, observation]));
  const strategy = new ModelInvestigationStrategy({
    model,
    allowModelData: state => isDeepStrictEqual(state.mandate, mandate) && state.memories.length === 0 &&
      state.observations.every(observation => isDeepStrictEqual(approved.get(observation.id), observation)),
    toolCatalog: { [TOOL]: { description: 'Read the authored invocation policy for this synthetic fixture.', argNames: [] } },
  });

  await mkdir(dirname(directory), { recursive: true, mode: 0o700 });
  await mkdir(directory, { mode: 0o700 });
  const journalPath = join(directory, JOURNAL_FILE);
  const outcome = await new EpisodeController({
    journal: new EpisodeJournal(journalPath),
    assertiveLoop: true,
    strategy,
    tools: { [TOOL]: { async observe(args, context) {
      if (context.worldRef !== WORLD || context.signal.aborted || Object.keys(args).length) {
        throw new Error('Only the fixture invocation policy can be requested with empty arguments');
      }
      return structuredClone(policy);
    } } },
  }).run(mandate, [handler]);

  const replay = await replayJournal(journalPath);
  if (!isDeepStrictEqual(outcome, replay.projection)) throw new Error('Investigation journal replay mismatch');
  const request = deriveRequest(replay);
  const approval = request ? { digest: requestDigest(request), request } : null;
  if (approval) await writeNewJson(join(directory, REQUEST_FILE), approval);
  return {
    journalPath, episodeId: outcome.episodeId, conclusion: outcome.termination,
    decisions: outcome.decisions, observationCalls: outcome.toolCalls,
    modelTokens: strategy.totalTokens, journalEvents: replay.events.length, replayVerified: true,
    approval,
  };
}
