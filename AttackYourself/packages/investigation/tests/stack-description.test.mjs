import assert from 'node:assert/strict';
import test from 'node:test';
import { refresh } from '../stack-description/refresh.mjs';

const region = 'ap-southeast-2';
const stackArn = 'arn:aws:cloudformation:ap-southeast-2:123456789012:stack/example/cd1778b0-7146-11ef-a450-0123456789ab';
const fn = { LogicalResourceId: 'Worker', ResourceType: 'AWS::Lambda::Function', PhysicalResourceId: 'worker-123', ResourceStatus: 'UPDATE_COMPLETE' };
const bucket = { LogicalResourceId: 'Data', ResourceType: 'AWS::S3::Bucket', PhysicalResourceId: 'data-123', ResourceStatus: 'CREATE_COMPLETE' };
const page = (rows, nextToken) => ({ StackResourceSummaries: rows, NextToken: nextToken });

async function capture(pages, versions) {
  return refresh(stackArn, region, input => {
    assert.deepEqual(input, { StackName: stackArn });
    return pages;
  }, descriptor => versions.push(descriptor));
}

test('complete refreshes publish deterministic, sourced legacy fields across pages and row orders', async () => {
  const versions = [];
  await capture([page([fn], 'second'), page([bucket])], versions);
  await capture([page([bucket, fn])], versions);
  assert.equal(versions.length, 2);
  const first = versions[0];
  assert.deepEqual(first.resources, [
    { type: 's3', name: 'data-123', classification: 'unknown' },
    { type: 'lambda', name: 'worker-123', purpose: 'unknown' },
  ]);
  assert.deepEqual(first.resources, versions[1].resources);
  assert.deepEqual(first.source, versions[1].source);
  assert.equal(first.schemaVersion, 1);
  assert.equal(first.source.stackArn, stackArn);
  assert.equal(first.region, region);
  assert.equal(first.accountAlias, 'unknown');
  assert.deepEqual(first.securityControls, []);
  assert.deepEqual(first.coverage, {
    paginationComplete: true, pageCount: 2, unsupportedRowCount: 0, accountAlias: 'unobserved',
    securityControls: 'unobserved', workloadConfiguration: 'unobserved',
  });
  assert.equal(first.capturedAt, new Date(first.capturedAt).toISOString());
  assert.deepEqual(first.source.rows[0], {
    logicalId: 'Data', physicalId: 'data-123', type: 'AWS::S3::Bucket', status: 'CREATE_COMPLETE', disposition: 'mapped',
  });
  assert.deepEqual(first.source.rows[1], {
    logicalId: 'Worker', physicalId: 'worker-123', type: 'AWS::Lambda::Function', status: 'UPDATE_COMPLETE', disposition: 'mapped',
  });
});

test('only stable named supported resources project into the legacy list', async () => {
  const versions = [];
  await capture([page([
    fn,
    { ...bucket, LogicalResourceId: 'Starting', ResourceStatus: 'CREATE_IN_PROGRESS' },
    { ...bucket, LogicalResourceId: 'Deleted', ResourceStatus: 'DELETE_COMPLETE' },
    { ...bucket, LogicalResourceId: 'Nested', ResourceType: 'AWS::CloudFormation::Stack' },
    { ...bucket, LogicalResourceId: 'Unnamed', PhysicalResourceId: undefined },
  ])], versions);
  assert.deepEqual(versions[0].resources, [{ type: 'lambda', name: fn.PhysicalResourceId, purpose: 'unknown' }]);
  assert.deepEqual(versions[0].source.rows.map(row => [row.logicalId, row.disposition]), [
    ['Deleted', 'excluded-status'], ['Starting', 'excluded-status'],
    ['Unnamed', 'missing-physical-id'], ['Worker', 'mapped'],
  ]);
  assert.equal(versions[0].coverage.unsupportedRowCount, 1);
  assert.ok(!JSON.stringify(versions[0]).includes('Nested'));
  await capture([page([])], versions);
  assert.deepEqual(versions[1].resources, []);
  assert.deepEqual(versions[1].source.rows, []);
});

test('failed, missing, cyclic and inconsistent pages preserve the previous complete description', async () => {
  async function* failingRead() {
    yield page([fn], 'next');
    throw new Error('read failed');
  }
  const versions = [];
  await capture([page([fn])], versions);
  const original = structuredClone(versions);
  for (const pages of [
    failingRead(), [], [{}], [page([fn], 'next')], [page([fn], 'again'), page([], 'again')],
    [page([fn], 'next'), page([{ ...fn, PhysicalResourceId: 'replacement' }])], [page([{}])],
  ]) {
    await assert.rejects(capture(pages, versions));
    assert.deepEqual(versions, original);
  }
});
