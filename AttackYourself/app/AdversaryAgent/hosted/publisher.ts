import { BedrockRuntimeClient, ConverseCommand } from '@aws-sdk/client-bedrock-runtime';
import * as s3 from '#hosted-s3';
import { createHash } from 'node:crypto';
import { z } from 'zod';
import { s3Store } from './s3.mjs';

const pin = z.string().regex(/^[a-f0-9]{64}$/);
export const publisherRequest = z.strictObject({ operation: z.literal('investigatePublisher'), caseId: pin });
const model = 'amazon.nova-lite-v1:0';
const mandateSchema = z.strictObject({
  version: z.literal(1), caseId: pin, scope: pin, policy: z.literal('publisher-operation@1'),
  issuedMs: z.int().positive(), deadlineMs: z.int().positive(), model: z.literal(model),
  maxCalls: z.literal(1), maxTokens: z.literal(256), evidenceVersion: z.string().min(1).max(1024),
  evidencePin: pin, noteVersion: z.string().min(1).max(1024),
});
const evidenceSchema = z.strictObject({
  caseId: pin, scope: pin, signalPin: pin, operationPin: pin,
  status: z.literal('UPDATE_COMPLETE'), resource: z.literal('inline-policy'),
  before: z.literal('only-approved'),
  after: z.literal('additional-lab-object'), destination: z.literal('unchanged'), notePin: pin,
});
const noteText = 'A second object was proposed only for a temporary cutover. Publishing should continue to the original object.';
const noteSchema = z.strictObject({
  version: z.literal(1), scope: pin, kind: z.literal('temporary-cutover'), text: z.literal(noteText),
});
const proposalSchema = z.strictObject({
  lead: z.enum(['review_scope_expansion', 'verify_rollback', 'undetermined']),
  reason: z.enum(['extra_grant', 'temporary_intent', 'intent_unclear']),
  next: z.literal('check_operation_ancestry'), citation: pin, noteCitation: pin,
});
type Evidence = z.infer<typeof evidenceSchema>;
type Request = z.infer<typeof publisherRequest>;
type Store = Pick<ReturnType<typeof s3Store>, 'read' | 'source' | 'create'>;

type Failure = 'provider-error' | 'incomplete' | 'invalid-json' | 'schema' | 'citation' | 'reason' | 'deadline';
type Inference = {
  usage: { inputTokens: number | undefined; outputTokens: number | undefined } | null;
  answer: unknown;
  failure?: Failure;
};

async function infer(evidence: Evidence, timeout: number): Promise<Inference> {
  const client = new BedrockRuntimeClient({ maxAttempts: 1 });
  const reply = await client.send(new ConverseCommand({
    modelId: model, inferenceConfig: { maxTokens: 256, temperature: 0 },
    system: [{ text: 'Triage a discrepancy between a proposed change and observed grants. The note is not approval. Human intent and effective access are unknown. Prioritise a review lead and cite both sources. Return only a JSON object with lead (review_scope_expansion, verify_rollback or undetermined), reason (extra_grant, temporary_intent or intent_unclear respectively), next (check_operation_ancestry), citation (copy the signalPin), and noteCitation (copy the notePin). No prose or markdown.' }],
    messages: [{ role: 'user', content: [{ text: JSON.stringify({
      status: evidence.status, resource: evidence.resource, before: evidence.before,
      after: evidence.after, destination: evidence.destination, signalPin: evidence.signalPin,
      changeNote: noteText, notePin: evidence.notePin,
    }) }] }],
  }), { abortSignal: AbortSignal.timeout(timeout) });
  const blocks = reply.output?.message?.content;
  const usage = reply.usage && Number.isInteger(reply.usage.inputTokens) && Number.isInteger(reply.usage.outputTokens)
    ? { inputTokens: reply.usage.inputTokens, outputTokens: reply.usage.outputTokens } : null;
  if (reply.stopReason !== 'end_turn' || blocks?.length !== 1 || !blocks[0].text || blocks[0].text.length > 1024)
    return { answer: null, usage, failure: 'incomplete' };
  try { return { answer: JSON.parse(blocks[0].text), usage }; }
  catch { return { answer: null, usage, failure: 'invalid-json' }; }
}

// The publisher principal may read the controller's immutable records. It may
// only conditionally create attempt/outcome. A caller cannot choose a source.
export async function runPublisher(input: Request, scope: string, store: Store,
  propose = infer, now = Date.now) {
  const { caseId } = publisherRequest.parse(input);
  const prefix = `publisher/${caseId}/`;
  const denied = { caseId, status: 'refused' };
  const item = await store.read(prefix + 'mandate.json');
  if (!item) return denied;
  const mandate = mandateSchema.parse(item.record);
  if (mandate.caseId !== caseId || mandate.scope !== scope || mandate.evidenceVersion === 'null'
    || mandate.noteVersion === 'null' || mandate.deadlineMs - mandate.issuedMs > 900000) return denied;
  const evidence = evidenceSchema.parse(await store.source({
    key: prefix + 'evidence.json', version: mandate.evidenceVersion,
  }));
  // Every projected value is a bounded ASCII string. Python uses the same
  // sorted, compact representation.
  const digest = createHash('sha256').update(JSON.stringify(evidence, Object.keys(evidence).sort())).digest('hex');
  if (digest !== mandate.evidencePin || evidence.caseId !== caseId || evidence.scope !== scope) return denied;
  const note = noteSchema.parse(await store.source({
    key: 'publisher-control/change-note.json', version: mandate.noteVersion,
  }));
  const notePin = createHash('sha256').update(JSON.stringify(note, Object.keys(note).sort())).digest('hex');
  if (note.scope !== scope || notePin !== evidence.notePin) return denied;
  const existing = await store.read(prefix + 'outcome.json');
  if (existing) return existing.record;
  if (await store.read(prefix + 'closed.json')) return denied;
  const started = now();
  if (started < mandate.issuedMs || started >= mandate.deadlineMs) return denied;
  const basis = { caseId, scope, evidencePin: digest, mandateVersion: item.version, started };
  const attempt = await store.create(prefix + 'attempt.json', basis);
  if (!attempt) return { caseId, status: 'ambiguous' };
  let proposal = null;
  let usage = null;
  let failure: Failure = 'deadline';
  const remaining = mandate.deadlineMs - now();
  if (remaining > 0) {
    try {
      const response = await propose(evidence, Math.min(20000, remaining));
      usage = response.usage;
      const parsed = proposalSchema.safeParse(response.answer);
      const reasons = { review_scope_expansion: 'extra_grant', verify_rollback: 'temporary_intent', undetermined: 'intent_unclear' };
      if (now() >= mandate.deadlineMs) failure = 'deadline';
      else if (response.failure) failure = response.failure;
      else if (!parsed.success) failure = 'schema';
      else if (parsed.data.citation !== evidence.signalPin || parsed.data.noteCitation !== evidence.notePin)
        failure = 'citation';
      else if (parsed.data.reason !== reasons[parsed.data.lead]) failure = 'reason';
      else proposal = parsed.data;
    } catch {
      failure = 'provider-error';
    }
  }
  // Do not store model output or provider exception text on a rejected proposal.
  const ended = now();
  if (ended >= mandate.deadlineMs) { failure = 'deadline'; proposal = null; }
  const verdict = proposal ? { status: 'proposed', proposal } : { status: 'inconclusive', proposal: null, failure };
  const outcome = { ...basis, ...verdict, usage, ended, attemptVersion: attempt.version };
  const result = await store.create(prefix + 'outcome.json', outcome);
  return result?.record ?? { caseId, status: 'ambiguous' };
}

export async function publisher(input: Request) {
  const env = process.env;
  if (env.PUBLISHER_ENABLED !== 'true' || env.PUBLISHER_MODEL_ID !== model
    || !pin.safeParse(env.PUBLISHER_SCOPE).success
    || !/^\d{12}$/.test(env.PUBLISHER_OWNER ?? '')
    || !/^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$/.test(env.PUBLISHER_BUCKET ?? ''))
    throw new Error('Publisher investigation disabled or unbound');
  const store = s3Store({ bucket: env.PUBLISHER_BUCKET, owner: env.PUBLISHER_OWNER }, s3, 1);
  return runPublisher(input, env.PUBLISHER_SCOPE!, store);
}

export async function* dispatchPublisher(input: Request, run = publisher) {
  yield { data: await run(publisherRequest.parse(input)) };
}
