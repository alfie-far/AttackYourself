import { BedrockAgentCoreClient, InvokeAgentRuntimeCommand } from '@aws-sdk/client-bedrock-agentcore';
import { GetObjectCommand, PutObjectCommand, S3Client } from '@aws-sdk/client-s3';
import { addAbortSignal } from 'node:stream';
import { readScheduledVersion } from './reader.mjs';

const { DESCRIPTOR_BUCKET: Bucket, BUCKET_OWNER: ExpectedBucketOwner } = process.env;
const s3 = new S3Client({ maxAttempts: 3 });
const runtime = new BedrockAgentCoreClient({ maxAttempts: 1 });
const config = {
  region: process.env.AWS_REGION, owner: ExpectedBucketOwner, publisherArn: process.env.PUBLISHER_ARN,
  ruleArn: process.env.SCHEDULE_RULE_ARN, stackArn: process.env.OBSERVED_STACK_ARN, resultPrefix: process.env.RESULT_PREFIX,
};

export async function handler(event) {
  return readScheduledVersion(event, config, {
    async getSource(VersionId) {
      const signal = AbortSignal.timeout(15000);
      const source = await s3.send(new GetObjectCommand({
        Bucket, ExpectedBucketOwner, Key: process.env.DESCRIPTOR_KEY, VersionId,
      }), { abortSignal: signal });
      if (source.Body) addAbortSignal(signal, source.Body);
      return source;
    },
    async createRecord(Key, record) {
      try {
        await s3.send(new PutObjectCommand({
          Bucket, Key, ExpectedBucketOwner, IfNoneMatch: '*', ContentType: 'application/json', Body: JSON.stringify(record),
        }), { abortSignal: AbortSignal.timeout(15000) });
        return true;
      } catch (error) {
        if (error.$metadata?.httpStatusCode === 412) return false;
        throw error;
      }
    },
    async invoke(runtimeSessionId, prompt) {
      const signal = AbortSignal.timeout(90000);
      const result = await runtime.send(new InvokeAgentRuntimeCommand({
        agentRuntimeArn: process.env.RUNTIME_ARN, qualifier: 'DEFAULT', runtimeSessionId,
        contentType: 'application/json', accept: 'text/event-stream', payload: Buffer.from(JSON.stringify({ prompt })),
      }), { abortSignal: signal });
      if (result.response) addAbortSignal(signal, result.response);
      return result;
    },
  });
}
