const mappedStatuses = new Set(['CREATE_COMPLETE', 'UPDATE_COMPLETE', 'IMPORT_COMPLETE']);

function projectRow(summary) {
  const { LogicalResourceId: logicalId, PhysicalResourceId: physicalId, ResourceType: type, ResourceStatus: status } = summary;
  if (![logicalId, type, status].every(value => typeof value === 'string' && value.length > 0)) {
    throw new Error('Incomplete CloudFormation resource summary');
  }
  if (physicalId != null && typeof physicalId !== 'string') throw new Error('Invalid physical ID');

  let disposition = 'mapped';
  if (type !== 'AWS::Lambda::Function' && type !== 'AWS::S3::Bucket') disposition = 'unsupported-type';
  else if (!mappedStatuses.has(status)) disposition = 'excluded-status';
  else if (!physicalId) disposition = 'missing-physical-id';
  return { logicalId, physicalId: physicalId || null, type, status, disposition };
}

export async function refresh(stackArn, region, listPages, publish) {
  const rows = new Map();
  const tokens = new Set();
  let pageCount = 0;
  let nextToken;
  for await (const page of listPages({ StackName: stackArn })) {
    if (!Array.isArray(page.StackResourceSummaries) || (pageCount && nextToken == null)) {
      throw new Error('Unexpected CloudFormation page');
    }
    pageCount++;
    for (const summary of page.StackResourceSummaries) {
      const row = projectRow(summary);
      if (rows.has(row.logicalId)) throw new Error('Repeated logical resource ID during capture');
      rows.set(row.logicalId, row);
    }
    nextToken = page.NextToken;
    if (nextToken != null) {
      if (typeof nextToken !== 'string' || !nextToken || tokens.has(nextToken)) {
        throw new Error('Invalid or repeated CloudFormation continuation token');
      }
      tokens.add(nextToken);
    }
  }
  if (pageCount === 0 || nextToken != null) throw new Error('Incomplete CloudFormation pagination');

  const sourceRows = [...rows.keys()].sort().map(id => rows.get(id)).filter(row => row.disposition !== 'unsupported-type');
  const resources = sourceRows.filter(row => row.disposition === 'mapped').map(row =>
    row.type === 'AWS::Lambda::Function'
      ? { type: 'lambda', name: row.physicalId, purpose: 'unknown' }
      : { type: 's3', name: row.physicalId, classification: 'unknown' });
  return publish({
    schemaVersion: 1, capturedAt: new Date().toISOString(),
    accountAlias: 'unknown', region, resources, securityControls: [],
    source: { operation: 'cloudformation:ListStackResources', stackArn, scope: 'direct-stack-resources', rows: sourceRows },
    coverage: {
      paginationComplete: true, pageCount, unsupportedRowCount: rows.size - sourceRows.length,
      accountAlias: 'unobserved', securityControls: 'unobserved', workloadConfiguration: 'unobserved',
    },
  });
}
