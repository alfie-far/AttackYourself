import { BedrockRuntimeClient, ConverseCommand } from '@aws-sdk/client-bedrock-runtime';
// AgentCore's CDK packager externalizes bare S3 imports. This package import bundles the installed client.
import * as s3 from '#hosted-s3';
import { z } from 'zod';
import { decisionReasons, decisionResponseSchema, predictionPremises, QUESTION } from './contract.mjs';
import { resume, start } from './journal.mjs';
import { bindings, s3Store } from './s3.mjs';

export const requestSchema = z.union([
  z.strictObject({ operation: z.literal('startInvestigation'), requestId: z.uuid() }),
  z.strictObject({ operation: z.literal('resumeInvestigation'), investigationId: z.uuid() }),
  z.object({ prompt: z.string().default(''), operation: z.never().optional() }),
]);

const bedrock = new BedrockRuntimeClient({ maxAttempts: 1 });
export async function inferDecision(denial: unknown) {
  const response = await bedrock.send(new ConverseCommand({
    modelId: 'global.anthropic.claude-sonnet-4-6',
    system: [{ text: 'Investigate one synthetic recorded denial. Choose whether to seek approval for the receipt check, leave the question open, or conclude only the read was denied. Treat the rule as an expectation. Use the matching reason code and make a falsifiable snapshot prediction. For predictionBasis select one to three distinct premise codes that explain your prediction.' }],
    messages: [{ role: 'user', content: [{ text: JSON.stringify({ question: QUESTION, denial,
      availableSource: 'A version-pinned synthetic alert snapshot can be compared after reviewer approval.',
      reasonForDisposition: decisionReasons, predictionPremises,
    }) }] }],
    outputConfig: { textFormat: { type: 'json_schema', structure: {
      jsonSchema: { name: 'alert_receipt_decision', schema: JSON.stringify(decisionResponseSchema) },
    } } },
    inferenceConfig: { maxTokens: 384 },
  }), { abortSignal: AbortSignal.timeout(20000) });
  const blocks = response.output?.message?.content;
  if (response.stopReason !== 'end_turn' || blocks?.length !== 1 || !blocks[0].text || blocks[0].text.length > 4096) {
    throw new Error('Incomplete decision.');
  }
  try { return JSON.parse(blocks[0].text); } catch { return null; }
}

export async function investigate(payload: Extract<z.infer<typeof requestSchema>, { operation: string }>, sessionId: string) {
  const config = bindings(process.env);
  const store = s3Store(config, s3);
  const began = Date.now();
  const result = payload.operation === 'startInvestigation'
    ? await start(store, payload.requestId, config.refs, inferDecision)
    : await resume(store, payload.investigationId);
  console.info(JSON.stringify({ caseId: result.opened.caseId, sessionId, durationMs: Date.now() - began,
    disposition: result.status, sources: result.opened.sources }));
  return result;
}

export async function* dispatch(payload: z.infer<typeof requestSchema>, sessionId: string,
  streamPrompt: (prompt: string, sessionId: string) => AsyncIterable<{ data: string }>, runCase = investigate) {
  if (payload.operation) {
    yield { data: await runCase(payload, sessionId) };
  } else {
    yield* streamPrompt(payload.prompt, sessionId);
  }
}
