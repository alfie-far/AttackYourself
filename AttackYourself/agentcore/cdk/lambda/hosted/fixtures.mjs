import { PutObjectCommand, S3Client } from '@aws-sdk/client-s3';
import denial from '../../../../packages/investigation/fixtures/hosted/denial.json' with { type: 'json' };
import alerts from '../../../../packages/investigation/fixtures/hosted/alerts.json' with { type: 'json' };
import { SOURCES, validVersion } from '../../../../app/AdversaryAgent/hosted/contract.mjs';

const fixtures = { denial, alerts };
const client = new S3Client({ maxAttempts: 2 });

export async function handler(event) {
  const name = event.ResourceProperties.Fixture;
  if (!Object.hasOwn(fixtures, name)) throw new Error('Unknown deployment fixture.');
  const Key = SOURCES[name];
  if (event.RequestType === 'Delete') return { PhysicalResourceId: Key };
  const response = await client.send(new PutObjectCommand({
    Bucket: process.env.HOSTED_BUCKET, ExpectedBucketOwner: process.env.HOSTED_OWNER, Key,
    Body: JSON.stringify(fixtures[name]), ContentType: 'application/json',
  }));
  if (!validVersion(response.VersionId)) throw new Error('Fixture store must return a version ID.');
  return { PhysicalResourceId: Key, Data: { VersionId: response.VersionId } };
}
