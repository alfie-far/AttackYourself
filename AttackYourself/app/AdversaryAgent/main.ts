import { BedrockAgentCoreApp } from 'bedrock-agentcore/runtime';
import { Agent, tool, type ToolList } from '@strands-agents/sdk';
import { z } from 'zod';
import { loadModel } from './model/load.js';
import { getStreamableHttpMcpClient } from './mcp_client/client.js';
import { dispatch, requestSchema } from './hosted/runtime.js';

// Define a simple function tool — the Zod schema gives us type inference and runtime validation for free
const addNumbers = tool({
  name: 'add_numbers',
  description: 'Return the sum of two numbers',
  inputSchema: z.object({
    a: z.number(),
    b: z.number(),
  }),
  callback: async ({ a, b }) => a + b,
});

let tools: ToolList | undefined;

function getTools(): ToolList {
  if (!tools) {
    tools = [addNumbers, getStreamableHttpMcpClient()];
  }
  return tools;
}

const SYSTEM_PROMPT = `
You are the Attack Yourself adversary agent.

Your job is to evaluate AWS security controls

using only explicitly available tools.

Never assume permissions you do not have.

Never attempt actions outside the provided tools
`;

const AGENT_CACHE_LIMIT = 128;

// Reuses one Agent per sessionId so each session keeps its own in-process
// conversation history (best-effort; resets on cold start). A Map preserves
// insertion order, so it doubles as an LRU bounded to 128 sessions — a local
// dev process serving many sessions cannot leak history between them or grow
// without bound. On AgentCore Runtime each microVM serves a single session, so
// this holds one entry. For durable history, attach memory.
const agentCache = new Map<string, Agent>();

async function getOrCreateAgent(sessionId: string): Promise<Agent> {
  const existing = agentCache.get(sessionId);
  if (existing) {
    agentCache.delete(sessionId);
    agentCache.set(sessionId, existing);
    return existing;
  }
  if (agentCache.size >= AGENT_CACHE_LIMIT) {
    const oldest = agentCache.keys().next().value;
    if (oldest !== undefined) agentCache.delete(oldest);
  }
  const model = await loadModel();
  const agent = new Agent({
    model,
    systemPrompt: SYSTEM_PROMPT,
    tools: getTools(),
  });
  agentCache.set(sessionId, agent);
  return agent;
}

async function* streamPrompt(prompt: string, sessionId: string) {
  const agent = await getOrCreateAgent(sessionId);
  // Roll back a partially streamed turn so the next turn keeps the provider's role alternation.
  const snapshot = agent.takeSnapshot({ include: ['messages'] });
  try {
    for await (const event of agent.stream(prompt)) {
      if (
        event.type === 'modelStreamUpdateEvent' &&
        event.event?.type === 'modelContentBlockDeltaEvent' &&
        event.event.delta?.type === 'textDelta'
      ) {
        yield { data: event.event.delta.text };
      }
    }
  } catch (error) {
    agent.loadSnapshot(snapshot);
    throw error;
  }
}

const app = new BedrockAgentCoreApp({
  invocationHandler: {
    requestSchema,
    process: (payload, context) => dispatch(payload, context?.sessionId ?? 'default-session', streamPrompt),
  },
});

app.run({ port: parseInt(process.env.PORT ?? '8080') });
