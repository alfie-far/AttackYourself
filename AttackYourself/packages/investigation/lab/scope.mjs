import { createHash } from 'node:crypto';

export const REGION = 'ap-southeast-2';
export const SCENARIOS = Object.freeze({ allowed: 'allow', denied: 'deny', conditional: 'allow' });
export const PROPOSITION = 'The lab Lambda can perform s3:GetObject on the designated lab object.';
export const TOOL = 'inspect_lab_permissions';
export const INLINE_POLICY = 'ReadLabObject';

export function labScope(account, region, labId) {
  if (typeof account !== 'string' || !/^\d{12}$/.test(account) || region !== REGION ||
      typeof labId !== 'string' || !/^[a-z][a-z0-9]{2,15}$/.test(labId)) {
    throw new Error('Expected a 12-digit account, ap-southeast-2, and a 3–16 character lowercase alphanumeric lab ID');
  }
  const name = `ay-iam-lab-${labId}`;
  const bucket = `${name}-${account}-${region}`;
  return Object.freeze({
    account, region, labId, name, bucket,
    key: 'permission-lab.txt',
    bucketArn: `arn:aws:s3:::${bucket}`,
    objectArn: `arn:aws:s3:::${bucket}/permission-lab.txt`,
    functionArn: `arn:aws:lambda:${region}:${account}:function:${name}`,
    roleArn: `arn:aws:iam::${account}:role/${name}`,
    boundaryArn: `arn:aws:iam::${account}:policy/${name}-boundary`,
  });
}

export function stableJson(value) {
  return JSON.stringify(value, (_key, item) =>
    item && typeof item === 'object' && !Array.isArray(item)
      ? Object.fromEntries(Object.entries(item).sort(([left], [right]) => left.localeCompare(right)))
      : item);
}

export function fingerprint(value) {
  return createHash('sha256').update(stableJson(value)).digest('hex');
}

const policy = (...Statement) => ({ Version: '2012-10-17', Statement });
export function labPolicies(scope, scenario) {
  if (!Object.hasOwn(SCENARIOS, scenario)) throw new Error('Unknown lab scenario');
  const read = { Effect: 'Allow', Action: 's3:GetObject', Resource: scope.objectArn };
  const insecure = {
    Effect: 'Deny', Principal: '*', Action: 's3:GetObject', Resource: scope.objectArn,
    Condition: { Bool: { 'aws:SecureTransport': 'false' } },
  };
  const deny = {
    Effect: 'Deny', Principal: '*', Action: 's3:GetObject', Resource: scope.objectArn,
    Condition: { ArnEquals: { 'aws:PrincipalArn': scope.roleArn } },
  };
  const source = { ArnEquals: { 'lambda:SourceFunctionArn': scope.functionArn } };
  return {
    identity: policy(scenario === 'conditional' ? { ...read, Condition: source } : read),
    boundary: policy(read),
    trust: policy({
      Effect: 'Allow', Principal: { Service: 'lambda.amazonaws.com' }, Action: 'sts:AssumeRole',
    }),
    bucket: policy(...(scenario === 'denied' ? [insecure, deny] : [insecure])),
  };
}

export function operatorPolicies(scope, modelResources) {
  return {
    observer: policy(
      { Effect: 'Allow', Action: 'lambda:GetFunctionConfiguration', Resource: scope.functionArn },
      { Effect: 'Allow', Action: ['iam:GetRole', 'iam:ListRolePolicies', 'iam:GetRolePolicy', 'iam:ListAttachedRolePolicies'], Resource: scope.roleArn },
      { Effect: 'Allow', Action: ['iam:GetPolicy', 'iam:GetPolicyVersion'], Resource: scope.boundaryArn },
      { Effect: 'Allow', Action: 's3:GetBucketPolicy', Resource: scope.bucketArn },
      { Effect: 'Allow', Action: 's3:ListBucket', Resource: scope.bucketArn,
        Condition: { StringEquals: { 's3:prefix': scope.key }, NumericLessThanEquals: { 's3:max-keys': '1' } } },
    ),
    model: policy({ Effect: 'Allow', Action: 'bedrock:InvokeModel', Resource: modelResources }),
    verifier: policy({ Effect: 'Allow', Action: 'lambda:InvokeFunction', Resource: scope.functionArn }),
  };
}
