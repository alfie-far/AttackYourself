import { CaseError, exactFields, requireValid, signatureBytes } from '../../../../app/AdversaryAgent/hosted/contract.mjs';
import { approve, check, parseNotification } from '../../../../app/AdversaryAgent/hosted/journal.mjs';

export async function handleApproval(event, config, store, verify, clock) {
  const began = Date.now();
  try {
    const principal = event.requestContext?.identity?.userArn;
    const sessionPrefix = config.reviewerArn.replace(':iam:', ':sts:').replace(':role/', ':assumed-role/') + '/';
    if (principal !== config.reviewerArn && !(typeof principal === 'string' && principal.startsWith(sessionPrefix)
        && /^[\w+=,.@-]{1,64}$/.test(principal.slice(sessionPrefix.length)))) {
      throw new CaseError(403, 'The configured reviewer is required.');
    }
    if (event.httpMethod !== 'POST' || event.resource !== '/investigations/{id}/approval' || event.isBase64Encoded
        || typeof event.body !== 'string' || event.body.length > 256) throw new CaseError(400, 'Invalid approval request.');
    let input;
    try { input = JSON.parse(event.body); } catch { throw new CaseError(400, 'Invalid JSON.'); }
    if (!exactFields(input, ['digest', 'signature']) || typeof input.digest !== 'string' || !/^[a-f0-9]{64}$/.test(input.digest)) {
      throw new CaseError(400, 'A decision digest and signature are required.');
    }
    const signature = signatureBytes(input.signature);
    if (!signature || !await verify(Buffer.from(input.digest, 'hex'), signature)) {
      throw new CaseError(403, 'The reviewer signature did not verify.');
    }
    const proof = { principal: config.reviewerArn, signingKeyArn: config.signingKeyArn, signature: input.signature };
    const receipt = await approve(store, event.pathParameters?.id, input.digest, proof, config.refs, clock);
    console.info(JSON.stringify({ caseId: receipt.caseId, requestId: event.requestContext.requestId,
      durationMs: Date.now() - began, disposition: 'approved', approvalVersion: receipt.version, sources: receipt.sources }));
    return { statusCode: 200, body: JSON.stringify(receipt) };
  } catch (error) {
    if (!(error instanceof CaseError)) throw error;
    return { statusCode: error.status, body: JSON.stringify({ error: error.message }) };
  }
}

export async function handleDelivery(event, context, config, store, clock) {
  const failures = [];
  for (const message of event.Records) {
    const began = Date.now();
    let id, version;
    try {
      const body = JSON.parse(message.body);
      // S3 sends this envelope while validating the notification destination.
      if (body.Event === 's3:TestEvent' && body.Service === 'Amazon S3' && body.Bucket === config.bucket) continue;
      requireValid(Array.isArray(body.Records) && body.Records.length > 0, 'Missing S3 event.');
      for (const record of body.Records) {
        ({ id, version } = parseNotification(record, config.bucket));
        const result = await check(store, id, version, context.awsRequestId, clock);
        console.info(JSON.stringify({ caseId: id, runnerInvocationId: result.runnerInvocationId, deliveryInvocationId: context.awsRequestId,
          messageId: message.messageId, resultVersion: result.version,
          disposition: result.observation.outcome, durationMs: Date.now() - began, sources: result.sources }));
      }
    } catch {
      console.error(JSON.stringify({ caseId: id, approvalVersion: version, deliveryInvocationId: context.awsRequestId,
        messageId: message.messageId, durationMs: Date.now() - began, disposition: 'retry_delivery' }));
      failures.push({ itemIdentifier: message.messageId });
    }
  }
  return { batchItemFailures: failures };
}
