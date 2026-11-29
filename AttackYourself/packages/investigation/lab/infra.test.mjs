import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import test from 'node:test';
import { createLabStack } from './infra.mjs';
import { labScope, labPolicies, INLINE_POLICY } from './scope.mjs';

const require = createRequire(new URL('../../../agentcore/cdk/package.json', import.meta.url));
const { App } = require('aws-cdk-lib');
const { Template, Match } = require('aws-cdk-lib/assertions');
const scope = labScope('123456789012', 'ap-southeast-2', 'offline');
const templates = {};

for (const scenario of ['allowed', 'denied', 'conditional']) {
  test(`synthesizes the ${scenario} stack with one fixed Lambda, one private bucket, and scoped IAM`, () => {
    const template = Template.fromStack(createLabStack(new App(), scope, scenario));
    const policy = labPolicies(scope, scenario);
    template.resourceCountIs('AWS::Lambda::Function', 1);
    template.resourceCountIs('AWS::S3::Bucket', 1);
    template.resourceCountIs('AWS::IAM::Role', 1);
    template.resourceCountIs('AWS::IAM::ManagedPolicy', 1);
    template.resourceCountIs('AWS::Lambda::Permission', 0);
    template.hasResourceProperties('AWS::S3::Bucket', {
      BucketName: scope.bucket, PublicAccessBlockConfiguration: {
        BlockPublicAcls: true, BlockPublicPolicy: true, IgnorePublicAcls: true, RestrictPublicBuckets: true,
      },
      BucketEncryption: { ServerSideEncryptionConfiguration: [{ ServerSideEncryptionByDefault: { SSEAlgorithm: 'AES256' } }] },
    });
    template.hasResourceProperties('AWS::S3::BucketPolicy', { PolicyDocument: Match.exact(policy.bucket) });
    template.hasResourceProperties('AWS::IAM::ManagedPolicy', { PolicyDocument: Match.exact(policy.boundary) });
    template.hasResourceProperties('AWS::IAM::Role', {
      AssumeRolePolicyDocument: Match.exact(policy.trust), PermissionsBoundary: { Ref: 'Boundary' },
      Policies: Match.exact([{ PolicyName: INLINE_POLICY, PolicyDocument: policy.identity }]),
    });
    template.hasResourceProperties('AWS::Lambda::Function', {
      FunctionName: scope.name, Handler: 'index.handler', Role: { 'Fn::GetAtt': ['ExecutionRole', 'Arn'] },
      Environment: { Variables: { LAB_BUCKET: { Ref: 'Bucket' }, LAB_KEY: scope.key, LAB_ACCOUNT: scope.account } },
    });
    templates[scenario] = template.toJSON();
  });
}

test('scenario transitions update policy in place and preserve physical lab configuration', () => {
  const { allowed, denied, conditional } = templates;
  const before = structuredClone(allowed.Resources);
  before.BucketPolicy.Properties.PolicyDocument = denied.Resources.BucketPolicy.Properties.PolicyDocument;
  assert.deepEqual(before, denied.Resources);
  before.BucketPolicy.Properties.PolicyDocument = allowed.Resources.BucketPolicy.Properties.PolicyDocument;
  before.ExecutionRole.Properties.Policies = conditional.Resources.ExecutionRole.Properties.Policies;
  assert.deepEqual(before, conditional.Resources);
});
