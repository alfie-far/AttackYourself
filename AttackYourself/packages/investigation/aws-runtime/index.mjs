import { DynamoDBClient, GetItemCommand, TransactWriteItemsCommand, UpdateItemCommand } from '@aws-sdk/client-dynamodb';
import { classify } from './records.mjs';
import { persist } from './store.mjs';

const scope = {
  roleArn: process.env.OBSERVED_ROLE_ARN, bucket: process.env.OBSERVED_BUCKET, region: process.env.AWS_REGION,
  account: process.env.OBSERVED_ACCOUNT, dailyRuleArn: process.env.DAILY_RULE_ARN,
};
const client = new DynamoDBClient({ region: scope.region });
const store = {
  get: input => client.send(new GetItemCommand(input)),
  transact: input => client.send(new TransactWriteItemsCommand(input)),
  update: input => client.send(new UpdateItemCommand(input)),
};

export async function handler(event) {
  const batchItemFailures = [];
  for (const message of event.Records) {
    try {
      if (message.eventSource !== 'aws:sqs' || message.eventSourceARN !== process.env.INTAKE_ARN) {
        throw new Error('Unexpected queue');
      }
      const record = classify(JSON.parse(message.body), scope);
      if (record) await persist(store, process.env.FINDINGS_TABLE, record);
    } catch (error) {
      console.error('Failed investigation intake', { messageId: message.messageId, error: error.name });
      batchItemFailures.push({ itemIdentifier: message.messageId });
    }
  }
  return { batchItemFailures };
}
