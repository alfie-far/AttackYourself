import { createHash } from 'node:crypto';

const dayMs = 86_400_000;
const limitations = 'Coverage is limited to delivered CloudTrail GetObject data events. The evidence does not identify an invoking function, establish a general policy prediction, or prove that object content was consumed.';
const text = value => typeof value === 'string' && value.length > 0;
const uuid = /^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/i;

function eventTime(value) {
  if (!text(value) || !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z$/.test(value) || !Number.isFinite(Date.parse(value))) {
    throw new Error('Missing or invalid UTC event time');
  }
  return new Date(value).toISOString();
}

function dayRecord(scope, at, offsetDays) {
  const questionId = 'get-object-outcomes-v1#' + createHash('sha256')
    .update(JSON.stringify([scope.account, scope.region, scope.roleArn, scope.bucket])).digest('hex');
  const start = Date.parse(at.slice(0, 10) + 'T00:00:00Z') + offsetDays * dayMs;
  const windowStart = new Date(start).toISOString();
  const windowEnd = new Date(start + dayMs).toISOString();
  const recordId = 'DAY#' + windowStart.slice(0, 10);
  return {
    questionId, recordId, episodeId: questionId + '/' + recordId, windowStart, windowEnd,
    roleArn: scope.roleArn, bucket: scope.bucket, region: scope.region, account: scope.account, limitations,
  };
}

// Ignore events outside the contract. Reject incomplete, in-scope evidence so
// it can be retried and inspected in the dead-letter queue.
export function classify(event, scope) {
  if (event?.account !== scope.account || event?.region !== scope.region) return null;
  if (event.source === 'aws.events' && event['detail-type'] === 'Scheduled Event' &&
      Array.isArray(event.resources) && event.resources.includes(scope.dailyRuleArn)) {
    const scheduledAt = eventTime(event.time);
    return { daily: dayRecord(scope, scheduledAt, -1), scheduledAt };
  }
  const d = event.detail;
  const identity = d?.userIdentity;
  if (event.source !== 'aws.s3' || event['detail-type'] !== 'AWS API Call via CloudTrail' ||
      d?.eventCategory !== 'Data' || d.eventType !== 'AwsApiCall' || d.eventSource !== 's3.amazonaws.com' ||
      d.eventName !== 'GetObject' || d.awsRegion !== scope.region || d.recipientAccountId !== scope.account ||
      d.requestParameters?.bucketName !== scope.bucket || Object.hasOwn(d.requestParameters, 'versionId') || identity?.type !== 'AssumedRole' ||
      identity.accountId !== scope.account || identity.sessionContext?.sessionIssuer?.arn !== scope.roleArn) return null;
  const arnPrefix = scope.roleArn.split(':iam::')[0] + ':sts::' + scope.account + ':assumed-role/' + scope.roleArn.split('/').at(-1) + '/';
  if (!text(identity.arn) || !identity.arn.startsWith(arnPrefix) || !text(identity.arn.slice(arnPrefix.length)) ||
      !text(identity.principalId) || !uuid.test(d.eventID) || !text(d.requestParameters.key)) {
    throw new Error('Incomplete in-scope CloudTrail request identity or object');
  }
  const occurredAt = eventTime(d.eventTime);
  const daily = dayRecord(scope, occurredAt, 0);
  const errorCode = d.errorCode ?? d.responseElements?.errorCode;
  const errorMessage = d.errorMessage ?? d.responseElements?.errorMessage;
  if ([errorCode, errorMessage, d.requestID].some(value => value != null && !text(value))) {
    throw new Error('Malformed CloudTrail request result');
  }
  const evidence = {
    questionId: daily.questionId, recordId: 'EVENT#' + d.eventID, episodeId: daily.episodeId,
    recordType: 'request-evidence', cloudTrailEventId: d.eventID, occurredAt, account: scope.account,
    region: scope.region, roleArn: scope.roleArn, sessionArn: identity.arn, principalId: identity.principalId,
    apiOperation: d.eventName, bucket: scope.bucket, key: d.requestParameters.key,
    outcome: errorCode || errorMessage ? 'error-reported' : 'no-error-reported',
    ...(d.requestID && { requestId: d.requestID }), ...(errorCode && { errorCode }), ...(errorMessage && { errorMessage }),
  };
  return { daily, evidence };
}
