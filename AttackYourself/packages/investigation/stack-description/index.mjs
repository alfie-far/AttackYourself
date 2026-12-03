import { CloudFormationClient, paginateListStackResources } from '@aws-sdk/client-cloudformation';
import { PutObjectCommand, S3Client } from '@aws-sdk/client-s3';
import { refresh } from './refresh.mjs';

const region = process.env.AWS_REGION;
const cloudformation = new CloudFormationClient({ region });
const s3 = new S3Client({ region });
const listPages = input => paginateListStackResources({ client: cloudformation }, input);

export async function handler() {
  const stackArn = process.env.OBSERVED_STACK_ARN;
  const { VersionId } = await refresh(stackArn, region, listPages, descriptor => s3.send(new PutObjectCommand({
    Bucket: process.env.DESCRIPTOR_BUCKET,
    ExpectedBucketOwner: process.env.BUCKET_OWNER,
    Key: process.env.DESCRIPTOR_KEY,
    ContentType: 'application/json',
    Body: JSON.stringify(descriptor),
  })));
  if (!VersionId || VersionId === 'null') throw new Error('Descriptor write returned no immutable version');
  return { sourceVersion: VersionId };
}
