import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { resolve } from 'node:path';
import { INLINE_POLICY, labPolicies, labScope } from './scope.mjs';

const require = createRequire(new URL('../../../agentcore/cdk/package.json', import.meta.url));
const { App, Stack, BootstraplessSynthesizer, CfnOutput, Tags, aws_s3, aws_iam, aws_lambda } = require('aws-cdk-lib');

export function createLabStack(app, scope, scenario) {
  const policies = labPolicies(scope, scenario);
  const stack = new Stack(app, scope.name, {
    env: { account: scope.account, region: scope.region },
    synthesizer: new BootstraplessSynthesizer(),
  });
  Tags.of(stack).add('Project', 'AttackYourselfPermissionLab');
  Tags.of(stack).add('LabId', scope.labId);
  const bucket = new aws_s3.CfnBucket(stack, 'Bucket', {
    bucketName: scope.bucket,
    publicAccessBlockConfiguration: {
      blockPublicAcls: true, blockPublicPolicy: true, ignorePublicAcls: true, restrictPublicBuckets: true,
    },
    ownershipControls: { rules: [{ objectOwnership: 'BucketOwnerEnforced' }] },
    bucketEncryption: { serverSideEncryptionConfiguration: [
      { serverSideEncryptionByDefault: { sseAlgorithm: 'AES256' } },
    ] },
  });
  new aws_s3.CfnBucketPolicy(stack, 'BucketPolicy', {
    bucket: bucket.ref,
    policyDocument: policies.bucket,
  });
  const boundary = new aws_iam.CfnManagedPolicy(stack, 'Boundary', {
    managedPolicyName: `${scope.name}-boundary`,
    policyDocument: policies.boundary,
  });
  const role = new aws_iam.CfnRole(stack, 'ExecutionRole', {
    roleName: scope.name,
    assumeRolePolicyDocument: policies.trust,
    permissionsBoundary: boundary.ref,
    policies: [{ policyName: INLINE_POLICY, policyDocument: policies.identity }],
  });
  new aws_lambda.CfnFunction(stack, 'Probe', {
    functionName: scope.name,
    role: role.attrArn,
    runtime: 'nodejs22.x',
    handler: 'index.handler',
    timeout: 10,
    memorySize: 128,
    description: 'AttackYourself permission lab fixed S3 probe',
    environment: { variables: { LAB_BUCKET: bucket.ref, LAB_KEY: scope.key, LAB_ACCOUNT: scope.account } },
    code: { zipFile: readFileSync(new URL('./probe.cjs', import.meta.url), 'utf8') },
  });
  for (const [id, value] of Object.entries({
    Scenario: scenario, BucketName: bucket.ref, ObjectKey: scope.key,
    FunctionArn: scope.functionArn, RoleArn: scope.roleArn, BoundaryArn: scope.boundaryArn,
  })) new CfnOutput(stack, id, { value });
  return stack;
}

if (process.argv[1] && fileURLToPath(import.meta.url) === resolve(process.argv[1])) {
  const app = new App();
  const scope = labScope(...['account', 'region', 'labId'].map(key => app.node.tryGetContext(key)));
  createLabStack(app, scope, app.node.tryGetContext('scenario'));
  app.synth();
}
