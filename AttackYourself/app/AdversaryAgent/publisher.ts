// Isolated runtime entrypoint. No conversational handler, tools or synthetic cases.
import { BedrockAgentCoreApp } from 'bedrock-agentcore/runtime';
import { dispatchPublisher, publisherRequest } from './hosted/publisher.js';

const app = new BedrockAgentCoreApp({
  invocationHandler: {
    requestSchema: publisherRequest,
    process: input => dispatchPublisher(input),
  },
});
app.run({ port: parseInt(process.env.PORT ?? '8080') });
