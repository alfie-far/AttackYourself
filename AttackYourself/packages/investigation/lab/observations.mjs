import { fingerprint, INLINE_POLICY, labPolicies, SCENARIOS, stableJson } from './scope.mjs';

function policyDocument(value) {
  if (typeof value !== 'string') throw new Error('AWS policy document missing');
  return JSON.parse(value.startsWith('%') ? decodeURIComponent(value) : value);
}

export async function collectLabSnapshot(scope, read, signal) {
  const provenance = [];
  async function record(service, operation, response) {
    const requestId = response.$metadata?.requestId;
    if (!requestId) throw new Error(`Missing AWS request ID for ${operation}`);
    provenance.push({ service, operation, requestId, capturedAt: new Date().toISOString() });
    return response;
  }
  async function query(service, operation, input) {
    return record(service, operation, await read.send(service, operation, input, signal));
  }
  async function list(operation, field) {
    const items = [];
    for await (const response of read.rolePages(operation, { RoleName: scope.name }, signal)) {
      await record('iam', operation, response);
      items.push(...response[field]);
      if (items.length > 1) throw new Error('Lab role has unexpected policies');
    }
    return items;
  }

  const config = await query('lambda', 'GetFunctionConfiguration', { FunctionName: scope.functionArn });
  if (config.FunctionArn !== scope.functionArn || config.Role !== scope.roleArn ||
      config.State !== 'Active' || config.LastUpdateStatus !== 'Successful' ||
      config.PackageType !== 'Zip' || config.Runtime !== 'nodejs22.x' || config.Handler !== 'index.handler' ||
      config.VpcConfig?.VpcId || config.Layers?.length || config.FileSystemConfigs?.length ||
      !config.CodeSha256 || !config.RevisionId ||
      stableJson(config.Environment?.Variables) !== stableJson({
        LAB_BUCKET: scope.bucket, LAB_KEY: scope.key, LAB_ACCOUNT: scope.account,
      })) {
    throw new Error('Unexpected or unsettled lab Lambda configuration');
  }

  const { Role: role } = await query('iam', 'GetRole', { RoleName: scope.name });
  if (role?.Arn !== scope.roleArn || !role.RoleId ||
      role.PermissionsBoundary?.PermissionsBoundaryArn !== scope.boundaryArn) {
    throw new Error('Unexpected lab role or permissions boundary');
  }
  const inline = await list('ListRolePolicies', 'PolicyNames');
  const attached = await list('ListAttachedRolePolicies', 'AttachedPolicies');
  if (inline.length !== 1 || inline[0] !== INLINE_POLICY || attached.length) {
    throw new Error('Lab role has unexpected policy attachments');
  }
  const identity = await query('iam', 'GetRolePolicy', { RoleName: scope.name, PolicyName: INLINE_POLICY });
  const { Policy: boundary } = await query('iam', 'GetPolicy', { PolicyArn: scope.boundaryArn });
  if (boundary?.Arn !== scope.boundaryArn || !/^v\d+$/.test(boundary.DefaultVersionId)) {
    throw new Error('Unexpected permissions boundary');
  }
  const { PolicyVersion: version } = await query('iam', 'GetPolicyVersion', {
    PolicyArn: scope.boundaryArn, VersionId: boundary.DefaultVersionId,
  });
  if (version?.VersionId !== boundary.DefaultVersionId || !version.IsDefaultVersion) {
    throw new Error('Permissions boundary changed during collection');
  }
  const bucket = await query('s3', 'GetBucketPolicy', {
    Bucket: scope.bucket, ExpectedBucketOwner: scope.account,
  });
  const objectList = await query('s3', 'ListObjectsV2', {
    Bucket: scope.bucket, ExpectedBucketOwner: scope.account, Prefix: scope.key, MaxKeys: 1,
  });
  const object = objectList.Contents?.[0];
  if (object?.Key !== scope.key || !object.ETag || !object.LastModified) {
    throw new Error('Designated lab object is missing or its metadata is incomplete');
  }
  const policies = {
    identity: policyDocument(identity.PolicyDocument),
    boundary: policyDocument(version.Document),
    trust: policyDocument(role.AssumeRolePolicyDocument),
    bucket: policyDocument(bucket.Policy),
  };
  // Data release allows only the authored lab policy shapes. Unexpected policy
  // text, managed attachments, and undeclared Lambda environment variables fail closed.
  const scenario = Object.keys(SCENARIOS).find(name =>
    stableJson(labPolicies(scope, name)) === stableJson(policies));
  if (!scenario) throw new Error('AWS policies do not match a released lab configuration');
  return {
    scenario,
    provenance,
    configuration: {
      policies,
      object: { arn: scope.objectArn, eTag: object.ETag, lastModified: object.LastModified.toISOString() },
      lambda: { arn: scope.functionArn, codeSha256: config.CodeSha256, revisionId: config.RevisionId,
        executionRole: scope.roleArn, roleId: role.RoleId, boundaryArn: scope.boundaryArn,
        boundaryVersion: version.VersionId },
      requestContext: { 'aws:SecureTransport': 'true', 'aws:PrincipalArn': scope.roleArn,
        'lambda:SourceFunctionArn': scope.functionArn },
      restrictions: 'SCPs, RCPs and role session policies were not inspected. Request context is derived for the shipped probe and assumes its standard runtime and SDK configuration.',
    },
  };
}

export function labObservations(scope, worldRef, snapshot) {
  const at = new Date().toISOString();
  return {
    initial: {
      id: 'lambda-configuration', worldRef, occurredAt: at, ingestedAt: at,
      kind: 'aws.lambda.configuration', subject: scope.functionArn,
      source: { kind: 'aws-lab-configuration', reference: stableJson(snapshot.provenance.filter(p => p.service === 'lambda')) },
      facts: { executionRole: scope.roleArn, action: 's3:GetObject', objectArn: scope.objectArn },
    },
    permissions: {
      id: 'permission-configuration', worldRef, occurredAt: at, ingestedAt: at,
      kind: 'aws.lab.permissions', subject: scope.objectArn,
      source: { kind: 'aws-lab-configuration', reference: stableJson(snapshot.provenance) },
      facts: { configuration: stableJson(snapshot.configuration), digest: fingerprint(snapshot.configuration) },
    },
  };
}
