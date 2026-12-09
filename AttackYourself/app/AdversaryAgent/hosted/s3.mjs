import { addAbortSignal } from 'node:stream';
import { pins, requireValid, validVersion } from './contract.mjs';

export function bindings(env) {
  const bucket = env.HOSTED_BUCKET;
  requireValid(typeof bucket === 'string' && /^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$/.test(bucket)
    && typeof env.HOSTED_OWNER === 'string' && /^\d{12}$/.test(env.HOSTED_OWNER), 'Hosted investigation bindings are incomplete.');
  return { bucket, owner: env.HOSTED_OWNER, refs: pins(env.HOSTED_DENIAL_VERSION, env.HOSTED_ALERT_VERSION) };
}

export function s3Store(config, { GetObjectCommand, ListObjectsV2Command, PutObjectCommand, S3Client }, maxAttempts = 2) {
  const client = new S3Client({ maxAttempts });
  const common = { Bucket: config.bucket, ExpectedBucketOwner: config.owner };
  async function get(key, version) {
    const signal = AbortSignal.timeout(5000);
    const response = await client.send(new GetObjectCommand({ ...common, Key: key, VersionId: version }), { abortSignal: signal });
    const body = response.Body;
    addAbortSignal(signal, body);
    try {
      requireValid(validVersion(response.VersionId) && (!version || response.VersionId === version), 'Expected a pinned S3 version.');
      requireValid(response.ContentLength > 0 && response.ContentLength <= 65536, 'Invalid evidence or journal size.');
      const bytes = Buffer.from(await body.transformToByteArray());
      requireValid(bytes.length === response.ContentLength, 'Incomplete evidence or journal.');
      return { bytes, version: response.VersionId, record: JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(bytes)) };
    } finally {
      body.destroy();
    }
  }
  return {
    async read(key) {
      // S3 can return 403 for an absent key without unrestricted ListBucket. List only this stage's exact key.
      const listed = await client.send(new ListObjectsV2Command({ ...common, Prefix: key, MaxKeys: 1 }),
        { abortSignal: AbortSignal.timeout(5000) });
      if (listed.Contents?.[0]?.Key !== key) return null;
      return get(key);
    },
    async source({ key, version }) {
      requireValid(validVersion(version), 'Source version is required.');
      return (await get(key, version)).record;
    },
    async create(key, record) {
      const bytes = Buffer.from(JSON.stringify(record));
      try {
        const created = await client.send(new PutObjectCommand({ ...common, Key: key, Body: bytes,
          ContentType: 'application/json', IfNoneMatch: '*' }), { abortSignal: AbortSignal.timeout(5000) });
        requireValid(validVersion(created.VersionId), 'A versioned journal is required.');
        return { version: created.VersionId, record, bytes };
      } catch (error) {
        if (error.$metadata?.httpStatusCode === 412) return null;
        throw error;
      }
    },
  };
}
