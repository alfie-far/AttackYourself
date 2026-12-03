import { App } from 'aws-cdk-lib';
import { Match, Template } from 'aws-cdk-lib/assertions';
import { StackDescriptionStack } from '../lib/stack-description-stack';

test('stack pins one source identity, writes one versioned object and exposes only an authenticated S3 read', () => {
  const template = Template.fromStack(new StackDescriptionStack(new App(), 'StackDescription'));
  const parameters = Object.keys(template.toJSON().Parameters).filter(name => name !== 'BootstrapVersion');
  expect(parameters).toEqual(['ObservedStack']);
  const pattern = new RegExp(`^(?:${template.toJSON().Parameters.ObservedStack.AllowedPattern})$`);
  expect(pattern.test('Example/a23ec384-c47e-4ff1-8912-c3070df1e43d')).toBe(true);
  expect(pattern.test('Example/*')).toBe(false);
  expect(pattern.test('Example')).toBe(false);

  template.hasResource('AWS::S3::Bucket', {
    DeletionPolicy: 'Retain', UpdateReplacePolicy: 'Retain',
    Properties: {
      VersioningConfiguration: { Status: 'Enabled' }, OwnershipControls: { Rules: [{ ObjectOwnership: 'BucketOwnerEnforced' }] },
      PublicAccessBlockConfiguration: { BlockPublicAcls: true, BlockPublicPolicy: true, IgnorePublicAcls: true, RestrictPublicBuckets: true },
    },
  });
  template.hasResourceProperties('AWS::S3::BucketPolicy', {
    PolicyDocument: { Statement: [Match.objectLike({ Effect: 'Deny', Condition: { Bool: { 'aws:SecureTransport': 'false' } } })] },
  });
  template.resourceCountIs('AWS::Lambda::Function', 1);
  template.resourceCountIs('AWS::Lambda::Url', 0);
  template.resourceCountIs('AWS::ApiGateway::RestApi', 0);
  template.hasResourceProperties('AWS::Events::Rule', { ScheduleExpression: 'rate(1 hour)', Targets: [Match.anyValue()] });
  template.hasResourceProperties('AWS::Lambda::Permission', {
    Action: 'lambda:InvokeFunction', Principal: 'events.amazonaws.com', SourceArn: Match.anyValue(),
  });
  const env = Object.values(template.findResources('AWS::Lambda::Function'))[0].Properties.Environment.Variables;
  const outputs = template.toJSON().Outputs;
  expect(env.DESCRIPTOR_KEY).toEqual(outputs.DescriptorKey.Value);
  expect(env.DESCRIPTOR_BUCKET).toEqual(outputs.DescriptorBucket.Value);
  expect(env.BUCKET_OWNER).toEqual({ Ref: 'AWS::AccountId' });
  expect(env.OBSERVED_STACK_ARN).toEqual({ 'Fn::Join': ['', [
    'arn:', { Ref: 'AWS::Partition' }, ':cloudformation:', { Ref: 'AWS::Region' }, ':', { Ref: 'AWS::AccountId' },
    ':stack/', { Ref: 'ObservedStack' },
  ]] });
  expect(env.DESCRIPTOR_KEY).toEqual({ 'Fn::Join': ['', ['stack-descriptions/', { Ref: 'ObservedStack' }, '/environment.json']] });
  const policies = Object.values(template.findResources('AWS::IAM::Policy'));
  const statements = policies.flatMap(policy => policy.Properties.PolicyDocument.Statement);
  expect(statements).toEqual(expect.arrayContaining([
    { Effect: 'Allow', Action: 'cloudformation:ListStackResources', Resource: env.OBSERVED_STACK_ARN },
    { Effect: 'Allow', Action: 's3:PutObject', Resource: outputs.DescriptorObjectArn.Value },
  ]));
  const actions = statements.flatMap(statement => statement.Action).sort();
  expect(actions).toEqual(['cloudformation:ListStackResources', 'logs:CreateLogStream', 'logs:PutLogEvents', 's3:PutObject']);
});

test('optional reader accepts the scheduled destination and grants access only to its evidence and runtime', () => {
  const template = Template.fromStack(new StackDescriptionStack(new App({ context: { descriptorReader: 'true' } }), 'StackDescription'));
  template.resourceCountIs('AWS::Lambda::Function', 2);
  template.resourceCountIs('AWS::Lambda::Url', 0);
  template.resourceCountIs('AWS::ApiGateway::RestApi', 0);
  template.hasResourceProperties('AWS::Lambda::EventInvokeConfig', {
    DestinationConfig: { OnSuccess: { Destination: Match.anyValue() } },
    MaximumRetryAttempts: 1, MaximumEventAgeInSeconds: 900, Qualifier: '$LATEST',
  });
  const definitions = Object.values(template.findResources('AWS::Lambda::Function'));
  const reader = definitions.find(fn => fn.Properties.Environment.Variables.RUNTIME_ARN);
  const env = reader!.Properties.Environment.Variables;
  const outputs = template.toJSON().Outputs;
  expect(env.DESCRIPTOR_KEY).toEqual(outputs.DescriptorKey.Value);
  expect(env.DESCRIPTOR_BUCKET).toEqual(outputs.DescriptorBucket.Value);
  expect(env.RESULT_PREFIX).toEqual(outputs.ReaderResultPrefix.Value);
  const statements = Object.values(template.findResources('AWS::IAM::Policy')).flatMap(policy => policy.Properties.PolicyDocument.Statement);
  expect(statements).toContainEqual({ Effect: 'Allow', Action: 's3:GetObjectVersion', Resource: outputs.DescriptorObjectArn.Value });
  const invoke = statements.find(statement => statement.Action === 'bedrock-agentcore:InvokeAgentRuntime');
  expect(invoke.Resource[0]).toEqual(env.RUNTIME_ARN);
  expect(JSON.stringify(invoke.Resource[1])).toContain('/runtime-endpoint/DEFAULT');
  expect(JSON.stringify(invoke.Resource)).not.toContain('*');
  const answerWrites = statements.find(statement => statement.Condition?.StringEquals?.['s3:if-none-match'] === '*');
  expect(answerWrites.Action).toBe('s3:PutObject');
  expect(answerWrites.Resource).toHaveLength(2);
  expect(JSON.stringify(answerWrites.Resource)).toContain('/*/result.json');
  expect(JSON.stringify(answerWrites.Resource)).toContain('/*/attempt.json');
  expect(statements.flatMap(statement => statement.Action)).not.toEqual(expect.arrayContaining(['s3:GetObject']));
});
