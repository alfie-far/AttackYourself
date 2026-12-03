import test from 'node:test';
import assert from 'node:assert/strict';
import { classify } from '../aws-runtime/records.mjs';
import { persist } from '../aws-runtime/store.mjs';

const scope = {
  account: '111122223333', region: 'us-east-1', bucket: 'orders-fixture',
  roleArn: 'arn:aws:iam::111122223333:role/production/orders', dailyRuleArn: 'arn:aws:events:us-east-1:111122223333:rule/daily',
};
const observed = {
  source: 'aws.s3', 'detail-type': 'AWS API Call via CloudTrail', account: scope.account, region: scope.region,
  time: '2026-12-03T04:00:00Z', detail: {
    eventCategory: 'Data', eventType: 'AwsApiCall', eventSource: 's3.amazonaws.com', eventName: 'GetObject',
    eventID: '11223344-0000-4000-9000-000011112222', eventTime: '2026-12-01T23:59:59Z', requestID: 'request-01',
    awsRegion: scope.region, recipientAccountId: scope.account, requestParameters: { bucketName: scope.bucket, key: 'orders/1' },
    userIdentity: { type: 'AssumedRole', accountId: scope.account, principalId: 'ROLEID:session',
      arn: 'arn:aws:sts::111122223333:assumed-role/orders/session', sessionContext: { sessionIssuer: { arn: scope.roleArn } } },
  },
};
const wake = {
  source: 'aws.events', 'detail-type': 'Scheduled Event', account: scope.account, region: scope.region,
  resources: [scope.dailyRuleArn], time: '2026-12-02T00:05:01Z',
};

test('scope is enforced again for CloudTrail intake and the scheduled source', () => {
  for (const change of [
    e => { e.account = '222222222222'; }, e => { e.region = 'other'; },
    e => { e.detail.requestParameters.bucketName = 'other'; }, e => { e.detail.eventCategory = 'Management'; },
    e => { e.detail.requestParameters.versionId = 'specific-version'; },
    e => { e.detail.eventName = 'PutObject'; }, e => { e.detail.userIdentity.sessionContext.sessionIssuer.arn += '-other'; },
    e => { e.detail.recipientAccountId = '222222222222'; }, e => { e.detail.awsRegion = 'other'; },
  ]) {
    const event = structuredClone(observed);
    change(event);
    assert.equal(classify(event, scope), null);
  }
  assert.equal(classify({...wake, resources:['another-rule']}, scope), null);
  assert.throws(() => classify({...observed, detail:{...observed.detail, eventID:null}}, scope), /Incomplete/);
});

test('request evidence retains identity, original completion time, and reported error details', () => {
  const first = classify(observed, scope);
  assert.equal(first.evidence.cloudTrailEventId, observed.detail.eventID);
  assert.equal(first.evidence.apiOperation, 'GetObject');
  assert.equal(first.evidence.sessionArn, observed.detail.userIdentity.arn);
  assert.equal(first.evidence.principalId, observed.detail.userIdentity.principalId);
  assert.equal(first.evidence.requestId, observed.detail.requestID);
  assert.equal(first.evidence.outcome, 'no-error-reported');
  assert.equal(first.evidence.occurredAt, '2026-12-01T23:59:59.000Z');
  const error = classify({...observed, detail:{...observed.detail, errorCode:'AccessDenied', errorMessage:'Denied'}}, scope);
  assert.equal(error.evidence.outcome, 'error-reported');
  assert.equal(error.evidence.errorCode, 'AccessDenied');
  assert.equal(error.evidence.errorMessage, 'Denied');
  assert.equal(first.evidence.episodeId, first.daily.episodeId);
  assert.equal(first.daily.windowStart, '2026-12-01T00:00:00.000Z');
  assert.equal(first.daily.windowEnd, '2026-12-02T00:00:00.000Z');
  assert.match(first.daily.limitations, /invoking function/);
});

test('scheduled snapshot survives late evidence, duplicate delivery and a repeated wake', async () => {
  const event = classify(observed, scope);
  const schedule = classify(wake, scope);
  assert.deepEqual(event.daily, schedule.daily);
  let assessed = false;
  let stored;
  let assessedCount;
  let count = 0;
  const store = {
    async update(input) {
      assert.equal(input.Key.recordId.S, 'DAY#2026-12-01');
      assert.equal(input.ConditionExpression, 'attribute_not_exists(#scheduled)');
      assert.equal(input.ExpressionAttributeValues[':status'].S, 'inconclusive-no-delivered-evidence');
      assert.match(input.UpdateExpression, /#snapshotStatus = if_not_exists\(#status, :status\)/);
      assert.match(input.UpdateExpression, /#snapshotCount = if_not_exists\(#count, :zero\)/);
      assert.match(input.UpdateExpression, /#snapshotErrors = if_not_exists\(#errors, :zero\)/);
      if (assessed) throw Object.assign(new Error('duplicate wake'), {name:'ConditionalCheckFailedException'});
      assessedCount = count;
      assessed = true;
    },
    async transact({ TransactItems: [{ Put }, { Update }] }) {
      assert.equal(Put.ConditionExpression, 'attribute_not_exists(questionId)');
      assert.equal(Update.Key.recordId.S, 'DAY#2026-12-01');
      assert.equal(Update.ConditionExpression, 'attribute_exists(#scheduled)');
      assert.equal(Put.Item.deliveryPhase.S, 'after-reassessment');
      assert.match(Update.UpdateExpression, /ADD #count :one, #outcome :one/);
      assert.doesNotMatch(Update.UpdateExpression, /snapshot|scheduled/);
      assert.equal(Update.ExpressionAttributeValues[':status'].S, 'scoped-requests-observed');
      if (stored) throw Object.assign(new Error('duplicate'), {name:'TransactionCanceledException'});
      stored = Put.Item;
      count++;
    },
    async get({Key, ConsistentRead}) {
      assert.equal(ConsistentRead, true);
      if (Key.recordId.S === 'DAY#2026-12-01') return {Item:{reassessedAt:{S:wake.time}}};
      assert.equal(Key.recordId.S, 'EVENT#' + observed.detail.eventID);
      return {Item: stored};
    },
  };
  await persist(store, 'Findings', schedule);
  await persist(store, 'Findings', event);
  await persist(store, 'Findings', classify({...observed, id:'new-envelope'}, scope));
  await persist(store, 'Findings', schedule);
  assert.equal(assessedCount, 0);
  assert.equal(count, 1);
  const conflicting = classify({...observed, detail:{...observed.detail, errorCode:'AccessDenied'}}, scope);
  await assert.rejects(persist(store, 'Findings', conflicting), /duplicate/);
});

test('a request racing the scheduled cutoff retries, while an earlier committed duplicate stays attributed', async () => {
  const record = classify(observed, scope);
  let prior;
  let assessed = false;
  let won = false;
  const cancellation = Object.assign(new Error('conflict'), {name:'TransactionCanceledException'});
  const store = {
    async get({Key}) {
      if (Key.recordId.S.startsWith('DAY#')) return assessed ? {Item:{reassessedAt:{S:wake.time}}} : {};
      return {Item:prior};
    },
    async transact({TransactItems:[{Put},{Update}]}) {
      if (!assessed) {
        assert.equal(Update.ConditionExpression, 'attribute_not_exists(#scheduled)');
        assert.equal(Put.Item.deliveryPhase.S, 'before-reassessment');
        if (won) { prior = Put.Item; return; }
      }
      throw cancellation;
    },
  };
  await assert.rejects(persist(store, 'Findings', record), /conflict/);
  won = true;
  await persist(store, 'Findings', record);
  assessed = true;
  await persist(store, 'Findings', record);
  assert.equal(prior.deliveryPhase.S, 'before-reassessment');
});
