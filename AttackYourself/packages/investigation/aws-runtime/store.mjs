import { isDeepStrictEqual } from 'node:util';

const strings = fields => Object.fromEntries(Object.entries(fields).map(([key, value]) => [key, { S: value }]));

function dailyUpdate(table, { daily, evidence, scheduledAt }, processingStartedAt) {
  const { questionId, recordId, ...metadata } = daily;
  const names = { '#status': 'disposition', '#count': 'observationCount', '#scheduled': 'reassessedAt' };
  const values = {};
  const assignments = [];
  for (const [key, value] of Object.entries({ ...metadata, recordType: 'daily-finding' })) {
    names['#' + key] = key;
    values[':' + key] = { S: value };
    assignments.push('#' + key + ' = :' + key);
  }
  let increments = '';
  if (evidence) {
    names['#outcome'] = evidence.outcome === 'error-reported' ? 'errorCount' : 'noErrorCount';
    values[':one'] = { N: '1' };
    values[':status'] = { S: 'scoped-requests-observed' };
    assignments.push('#status = :status');
    increments = ' ADD #count :one, #outcome :one';
  } else {
    Object.assign(names, {
      '#snapshotStatus': 'assessedDisposition', '#snapshotCount': 'assessedObservationCount',
      '#snapshotErrors': 'assessedErrorCount', '#snapshotNoError': 'assessedNoErrorCount',
      '#errors': 'errorCount', '#noError': 'noErrorCount', '#processing': 'reassessmentProcessingStartedAt',
    });
    values[':processing'] = { S: processingStartedAt };
    values[':wake'] = { S: scheduledAt };
    values[':zero'] = { N: '0' };
    values[':status'] = { S: 'inconclusive-no-delivered-evidence' };
    assignments.push(
      '#scheduled = :wake', '#processing = :processing',
      '#count = if_not_exists(#count, :zero)', '#status = if_not_exists(#status, :status)',
      '#snapshotCount = if_not_exists(#count, :zero)', '#snapshotStatus = if_not_exists(#status, :status)',
      '#snapshotErrors = if_not_exists(#errors, :zero)', '#snapshotNoError = if_not_exists(#noError, :zero)',
    );
  }
  return {
    TableName: table, Key: strings({ questionId, recordId }),
    UpdateExpression: 'SET ' + assignments.join(', ') + increments,
    ExpressionAttributeNames: names, ExpressionAttributeValues: values,
    ...(!evidence && { ConditionExpression: 'attribute_not_exists(#scheduled)' }),
  };
}

// The transaction makes each new CloudTrail ID count once, including after
// a timeout or a retry beyond DynamoDB's client-request-token lifetime.
export async function persist(store, table, record) {
  const update = dailyUpdate(table, record, new Date().toISOString());
  if (!record.evidence) {
    try {
      await store.update(update);
    } catch (error) {
      if (error.name !== 'ConditionalCheckFailedException') throw error;
    }
    return;
  }
  // Bind the evidence to the side of the reassessment on which it commits.
  // If the daily wake wins the race, the failed transaction retries via SQS.
  const day = await store.get({
    TableName: table, Key: update.Key, ConsistentRead: true,
    ProjectionExpression: '#scheduled', ExpressionAttributeNames: { '#scheduled': 'reassessedAt' },
  });
  const assessed = Boolean(day.Item?.reassessedAt);
  update.ConditionExpression = assessed ? 'attribute_exists(#scheduled)' : 'attribute_not_exists(#scheduled)';
  const item = strings({ ...record.evidence, deliveryPhase: assessed ? 'after-reassessment' : 'before-reassessment' });
  const put = { TableName: table, Item: item, ConditionExpression: 'attribute_not_exists(questionId)' };
  try {
    await store.transact({ TransactItems: [{ Put: put }, { Update: update }] });
  } catch (error) {
    if (error.name !== 'TransactionCanceledException') throw error;
    const { Item } = await store.get({
      TableName: table, ConsistentRead: true, Key: { questionId: item.questionId, recordId: item.recordId },
    });
    // A duplicate may arrive on the other side of the daily reassessment.
    if (!Item) throw error;
    const { deliveryPhase, ...storedEvidence } = Item;
    if (!deliveryPhase || !isDeepStrictEqual(storedEvidence, strings(record.evidence))) throw error;
  }
}
