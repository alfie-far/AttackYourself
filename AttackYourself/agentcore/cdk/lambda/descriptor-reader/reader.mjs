import { createHash, randomUUID } from 'node:crypto';
import { isDeepStrictEqual } from 'node:util';

const uuid = /^[a-f\d]{8}(?:-[a-f\d]{4}){3}-[a-f\d]{12}$/i;
const mappedTypes = { 'AWS::Lambda::Function': 'lambda', 'AWS::S3::Bucket': 's3' };
const stable = new Set(['CREATE_COMPLETE', 'UPDATE_COMPLETE', 'IMPORT_COMPLETE']);

function scheduleReceipt(event, config) {
  const wake = event?.requestPayload;
  const publisher = event?.requestContext;
  const sourceVersion = event?.responsePayload?.sourceVersion;
  if (event?.version !== '1.0' || publisher?.condition !== 'Success' ||
      ![config.publisherArn, config.publisherArn + ':$LATEST'].includes(publisher.functionArn) ||
      event.responseContext?.statusCode !== 200 || event.responseContext.functionError ||
      wake?.source !== 'aws.events' || wake['detail-type'] !== 'Scheduled Event' ||
      wake.account !== config.owner || wake.region !== config.region ||
      !isDeepStrictEqual(wake.resources, [config.ruleArn]) || !uuid.test(wake.id) ||
      !Number.isFinite(Date.parse(wake.time)) ||
      typeof sourceVersion !== 'string' || !sourceVersion || sourceVersion === 'null' ||
      !sourceVersion.isWellFormed() || Buffer.byteLength(sourceVersion) > 1024) {
    throw new Error('Expected a successful capture from the configured scheduled publisher');
  }
  return { sourceVersion, scheduleEventId: wake.id, scheduledAt: wake.time };
}

async function boundedText(stream, byteLimit) {
  if (!stream?.[Symbol.asyncIterator]) throw new Error('Missing response body');
  const chunks = [];
  let length = 0;
  for await (const chunk of stream) {
    const bytes = Buffer.from(chunk);
    length += bytes.length;
    if (length > byteLimit) throw new Error('Response exceeded byte limit');
    chunks.push(bytes);
  }
  return new TextDecoder('utf-8', { fatal: true }).decode(Buffer.concat(chunks));
}

function projectDescriptor(doc, stackArn, sourceVersion) {
  const { source, coverage, resources } = doc;
  if (doc.schemaVersion !== 1 || source?.stackArn !== stackArn ||
      source.operation !== 'cloudformation:ListStackResources' || source.scope !== 'direct-stack-resources' ||
      !Array.isArray(source.rows) || !Array.isArray(resources) ||
      !Number.isFinite(Date.parse(doc.capturedAt)) || coverage?.paginationComplete !== true ||
      !Number.isSafeInteger(coverage.pageCount) || coverage.pageCount < 1 ||
      !['accountAlias', 'securityControls', 'workloadConfiguration'].every(key => coverage[key] === 'unobserved')) {
    throw new Error('Invalid source or coverage');
  }
  const counts = { lambda: 0, s3: 0 };
  const logicalIds = new Set();
  let index = 0;
  for (const row of source.rows) {
    if (!Object.hasOwn(mappedTypes, row.type) || typeof row.logicalId !== 'string' || !row.logicalId ||
        logicalIds.has(row.logicalId) || typeof row.status !== 'string' || !row.status ||
        !(row.physicalId === null || typeof row.physicalId === 'string')) throw new Error('Invalid source row');
    logicalIds.add(row.logicalId);
    const disposition = !stable.has(row.status) ? 'excluded-status' : row.physicalId ? 'mapped' : 'missing-physical-id';
    if (row.disposition !== disposition) throw new Error('Invalid source mapping');
    if (disposition === 'mapped') {
      const type = mappedTypes[row.type];
      const resource = resources[index++];
      if (resource?.type !== type || resource.name !== row.physicalId) throw new Error('Inconsistent resource mapping');
      counts[type]++;
    }
  }
  if (index !== resources.length) throw new Error('Inconsistent resource count');
  return {
    sourceVersion, lambdaCount: counts.lambda, bucketCount: counts.s3,
    directStackOnly: true, paginationComplete: true, workloadConfigurationObserved: false,
  };
}

async function streamedAnswer(response) {
  if (response.statusCode !== 200 || response.contentType?.split(';')[0].trim() !== 'text/event-stream') {
    response.response?.destroy?.();
    throw new Error('Unexpected runtime response');
  }
  const wire = (await boundedText(response.response, 32768)).replace(/\r\n?/g, '\n');
  if (!wire.endsWith('\n\n')) throw new Error('Incomplete runtime stream');
  let answer = '';
  for (const frame of wire.split('\n\n')) {
    const data = [];
    for (const line of frame.split('\n')) {
      if (!line || line.startsWith(':')) continue;
      if (line === 'event: message') continue;
      if (!line.startsWith('data:')) throw new Error('Unexpected runtime event');
      data.push(line.slice(5).replace(/^ /, ''));
    }
    if (!data.length) continue;
    // The deployed Fastify SSE adapter JSON-serializes each yielded text delta.
    const delta = JSON.parse(data.join('\n'));
    if (typeof delta !== 'string') throw new Error('Unexpected runtime data');
    answer += delta;
  }
  return JSON.parse(answer);
}

export async function readScheduledVersion(event, config, { getSource, createRecord, invoke }) {
  const receipt = scheduleReceipt(event, config);
  const { sourceVersion } = receipt;
  const versionHash = createHash('sha256').update(sourceVersion).digest('hex');
  const prefix = config.resultPrefix + '/' + versionHash;
  const source = await getSource(sourceVersion);
  if (source.VersionId !== sourceVersion) {
    source.Body?.destroy?.();
    throw new Error('Source version mismatch');
  }
  const descriptor = JSON.parse(await boundedText(source.Body, 2 * 1024 * 1024));
  const evidence = projectDescriptor(descriptor, config.stackArn, sourceVersion);
  const sessionId = randomUUID();
  const provenance = {
    ...receipt, capturedAt: descriptor.capturedAt, runtimeSessionId: sessionId,
    question: 'direct-mapped-resource-counts-v1',
  };
  if (!await createRecord(prefix + '/attempt.json', {
    ...provenance, status: 'claimed', startedAt: new Date().toISOString(),
  })) return { status: 'already-claimed' };

  const prompt = [
    'How many directly mapped Lambda functions and S3 buckets does this recorded source version show?',
    'Use only the supplied evidence. Do not use tools. Reply with exactly one JSON object and no Markdown.',
    'Report the two counts, the three coverage flags and the exact sourceVersion using the field names in the evidence.',
    JSON.stringify(evidence),
  ].join('\n');
  let result;
  let failure = 'runtime-call-failed';
  try {
    const response = await invoke(sessionId, prompt);
    failure = 'invalid-runtime-stream';
    const answer = await streamedAnswer(response);
    failure = 'evidence-mismatch';
    if (!isDeepStrictEqual(answer, evidence)) throw new Error('Answer did not match evidence');
    result = { status: 'validated', answer };
  } catch {
    // A failed or ambiguous inference must never re-charge a retry for this version.
    // Persist only a bounded failure disposition. Raw model text may contain arbitrary output.
    result = { status: 'unvalidated', reason: failure };
  }
  const recorded = await createRecord(prefix + '/result.json', { ...provenance, ...result, completedAt: new Date().toISOString() });
  if (!recorded) throw new Error('Result key already occupied');
  if (result.status !== 'validated') throw new Error('Descriptor answer could not be validated');
  return { status: 'validated' };
}
