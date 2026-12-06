import { App } from 'aws-cdk-lib';
import { Match, Template } from 'aws-cdk-lib/assertions';
import { HostedInvestigationStack } from '../lib/hosted-investigation-stack';

const template = Template.fromStack(new HostedInvestigationStack(new App(), 'HostedInvestigationDemo'));
const resources = template.toJSON().Resources;
function resource(name: string, type: string) {
  const matches = Object.keys(resources).filter(id => id.startsWith(name) && resources[id].Type === type);
  expect(matches).toHaveLength(1);
  return resources[matches[0]].Properties;
}

test('only approval creations enter the queue and failed deliveries are retained and alarmed', () => {
  template.hasResource('AWS::S3::Bucket', { DeletionPolicy: 'Retain', Properties: {
    VersioningConfiguration: { Status: 'Enabled' }, PublicAccessBlockConfiguration: { BlockPublicAcls: true,
      BlockPublicPolicy: true, IgnorePublicAcls: true, RestrictPublicBuckets: true } } });
  const notification = resource('JournalNotifications', 'Custom::S3BucketNotifications').NotificationConfiguration;
  expect(Object.keys(notification)).toEqual(['QueueConfigurations']);
  expect(notification.QueueConfigurations).toHaveLength(1);
  const entry = notification.QueueConfigurations[0];
  expect(entry.Events).toEqual(['s3:ObjectCreated:Put']);
  expect(entry.Filter.Key.FilterRules).toHaveLength(2);
  expect(entry.Filter.Key.FilterRules).toEqual(expect.arrayContaining([{ Name: 'prefix', Value: 'cases/' }, { Name: 'suffix', Value: '/approval.json' }]));
  const policy = resource('ApprovedChecksPolicy', 'AWS::SQS::QueuePolicy').PolicyDocument.Statement.filter((s: {Effect: string}) => s.Effect === 'Allow');
  expect(policy).toEqual([{ Effect: 'Allow', Action: 'sqs:SendMessage', Resource: entry.QueueArn,
    Principal: { Service: 's3.amazonaws.com' }, Condition: { ArnEquals: { 'aws:SourceArn': expect.anything() },
      StringEquals: { 'aws:SourceAccount': { Ref: 'AWS::AccountId' } } } }]);
  const queue = resource('ApprovedChecks', 'AWS::SQS::Queue');
  expect(queue.RedrivePolicy.maxReceiveCount).toBe(5);
  const timeout = resource('Checker', 'AWS::Lambda::Function').Timeout;
  expect(timeout).toBe(100);
  expect(queue.VisibilityTimeout).toBeGreaterThanOrEqual(6 * timeout);
  template.hasResource('AWS::SQS::Queue', { DeletionPolicy: 'Retain', Properties: { MessageRetentionPeriod: 1209600 } });
  template.hasResourceProperties('AWS::CloudWatch::Alarm', { MetricName: 'ApproximateNumberOfMessagesVisible', Threshold: 1 });
  template.hasResourceProperties('AWS::Lambda::EventSourceMapping', { FunctionResponseTypes: ['ReportBatchItemFailures'], BatchSize: 1, EventSourceArn: entry.QueueArn });
});

test('reviewer is the sole signed route principal and outputs bind the actual versioned fixture writes', () => {
  template.resourceCountIs('AWS::ApiGateway::Method', 1);
  template.hasResourceProperties('AWS::ApiGateway::Method', { AuthorizationType: 'AWS_IAM', HttpMethod: 'POST' });
  const reviewer = resource('Approval', 'AWS::Lambda::Function').Environment.Variables.HOSTED_REVIEWER_ARN;
  const statements = resource('ReviewApi', 'AWS::ApiGateway::RestApi').Policy.Statement;
  expect(statements).toContainEqual({ Effect: 'Deny', Action: 'execute-api:Invoke',
    Resource: 'execute-api:/*/POST/investigations/*/approval', Condition: { ArnNotEquals: { 'aws:PrincipalArn': reviewer } }, Principal: { AWS: '*' } });
  const invoke = resource('ReviewerInvoke', 'AWS::IAM::Policy');
  expect(invoke.Roles).toEqual([{ Ref: 'ReviewerRoleName' }]);
  expect(invoke.PolicyDocument.Statement).toHaveLength(2);
  expect(JSON.stringify(invoke.PolicyDocument.Statement)).toContain('/demo/POST/investigations/*/approval');
  const key = resource('ReviewerSigningKey', 'AWS::KMS::Key');
  const keyArn = template.toJSON().Outputs.ReviewerSigningKeyArn.Value;
  expect(key.KeySpec).toBe('ECC_NIST_P256');
  expect(key.KeyUsage).toBe('SIGN_VERIFY');
  expect(key.KeyPolicy.Statement).toContainEqual({ Effect: 'Deny', Principal: { AWS: '*' }, Action: 'kms:Sign',
    Resource: '*', Condition: { ArnNotEquals: { 'aws:PrincipalArn': reviewer } } });
  expect(invoke.PolicyDocument.Statement).toContainEqual({ Effect: 'Allow', Action: 'kms:Sign', Resource: keyArn });
  expect(resource('Approval', 'AWS::Lambda::Function').Environment.Variables.HOSTED_SIGNING_KEY_ARN).toEqual(keyArn);
  const kmsStatements = (document: {Statement: {Action: string | string[]}[]}) =>
    document.Statement.filter(s => [s.Action].flat().some(a => a.startsWith('kms:')));
  expect(kmsStatements(resource('ApprovalRoleDefault', 'AWS::IAM::Policy').PolicyDocument)).toEqual([
    { Effect: 'Allow', Action: 'kms:Verify', Resource: keyArn },
  ]);
  expect(kmsStatements(resource('CheckerRoleDefault', 'AWS::IAM::Policy').PolicyDocument)).toEqual([]);
  expect(kmsStatements(resource('RuntimeAccess', 'AWS::IAM::ManagedPolicy').PolicyDocument)).toEqual([]);
  template.resourceCountIs('Custom::HostedFixture', 2);
  const outputs = template.toJSON().Outputs;
  for (const name of ['Denial', 'Alert']) {
    const env = resource('Checker', 'AWS::Lambda::Function').Environment.Variables;
    const version = outputs[name + 'Version'].Value;
    expect(version['Fn::GetAtt'][1]).toBe('VersionId');
    expect(env['HOSTED_' + name.toUpperCase() + '_VERSION']).toEqual(version);
    const fixture = resources[version['Fn::GetAtt'][0]];
    expect(fixture.Type).toBe('Custom::HostedFixture');
    expect(fixture.Properties.Fixture).toBe(name === 'Denial' ? 'denial' : 'alerts');
    expect(fixture.Properties.ContentHash).toMatch(/^[a-f0-9]{64}$/);
  }
  template.hasOutput('RuntimePolicyArn', { Value: { Ref: Match.anyValue() } });
});

test('each role can create only its own journal stages and read its permitted evidence', () => {
  const actors = [
    { policy: resource('RuntimeAccess', 'AWS::IAM::ManagedPolicy'), writes: ['opened', 'decision'], evidence: ['denial'] },
    { policy: resource('ApprovalRoleDefault', 'AWS::IAM::Policy'), writes: ['approval'], evidence: [] },
    { policy: resource('CheckerRoleDefault', 'AWS::IAM::Policy'), writes: ['result'], evidence: ['denial', 'alerts'] },
  ];
  for (const { policy, writes, evidence } of actors) {
    type Statement = { Action: string | string[], Resource: unknown, Condition?: Record<string, unknown> };
    const stmts: Statement[] = policy.PolicyDocument.Statement;
    const actions = stmts.flatMap(s => s.Action).filter(a => a.startsWith('s3:')).sort();
    const expected = ['s3:GetObject', 's3:ListBucket', 's3:PutObject'];
    if (evidence.length) expected.push('s3:GetObjectVersion');
    expect(actions).toEqual(expected.sort());
    const list = stmts.find(s => s.Action === 's3:ListBucket')!;
    expect(list.Condition).toMatchObject({ NumericEquals: { 's3:max-keys': 1 } });
    const write = stmts.find(s => s.Action === 's3:PutObject')!;
    expect(write.Condition).toEqual({ StringEquals: { 's3:if-none-match': '*' } });
    const objectPaths = (s?: Statement) => [...JSON.stringify(s?.Resource ?? []).matchAll(/"(\/(?:cases|world)\/[^"]+)"/g)].map(m => m[1]).sort();
    expect(objectPaths(write)).toEqual(writes.map(s => '/cases/*/' + s + '.json').sort());
    expect(objectPaths(stmts.find(s => s.Action === 's3:GetObjectVersion'))).toEqual(evidence.map(s => '/world/v1/' + s + '.json').sort());
    expect(objectPaths(stmts.find(s => s.Action === 's3:GetObject')).every(path => path.startsWith('/cases/*/'))).toBe(true);
  }
  const denied = resource('JournalPolicy', 'AWS::S3::BucketPolicy').PolicyDocument.Statement;
  expect(denied).toEqual(expect.arrayContaining([expect.objectContaining({ Effect: 'Deny', Action: 's3:PutObject',
    Condition: { StringNotEquals: { 's3:if-none-match': '*' } } })]));
});
