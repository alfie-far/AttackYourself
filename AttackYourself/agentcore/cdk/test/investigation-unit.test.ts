import { App } from 'aws-cdk-lib';
import { Match, Template } from 'aws-cdk-lib/assertions';
import { InvestigationUnitStack } from '../lib/investigation-unit-stack';

test('independent scoped intake, scheduled reassessment, durable processing and findings stream', () => {
  const template = Template.fromStack(new InvestigationUnitStack(new App(), 'InvestigationUnit'));
  template.resourceCountIs('AWS::Events::Rule', 2);
  template.hasResourceProperties('AWS::Events::Rule', {
    EventPattern: {
      source: ['aws.s3'], 'detail-type': ['AWS API Call via CloudTrail'],
      account: [{Ref:'AWS::AccountId'}], region: [{Ref:'AWS::Region'}],
      detail: {
        eventName: ['GetObject'], eventCategory: ['Data'], requestParameters: {bucketName: [{Ref:'ObservedBucketName'}], versionId: [{exists:false}]},
        userIdentity: {type:['AssumedRole'], sessionContext:{sessionIssuer:{arn:[Match.anyValue()]}}},
      },
    },
  });
  template.hasResourceProperties('AWS::Events::Rule', { ScheduleExpression: 'cron(5 0 * * ? *)' });
  template.hasResourceProperties('AWS::DynamoDB::Table', { BillingMode: 'PAY_PER_REQUEST', StreamSpecification: { StreamViewType: 'NEW_IMAGE' } });
  const rules = Object.keys(template.findResources('AWS::Events::Rule'));
  template.hasResourceProperties('AWS::SQS::QueuePolicy', {
    PolicyDocument: { Statement: Match.arrayWith([Match.objectLike({
      Effect: 'Deny', Action: 'sqs:SendMessage', Principal: { AWS: '*' },
      Condition: { ArnNotEquals: { 'aws:SourceArn': rules.map(rule => ({ 'Fn::GetAtt': [rule, 'Arn'] })) } },
    })]) },
  });
  template.hasResourceProperties('AWS::Lambda::EventSourceMapping', { FunctionResponseTypes: ['ReportBatchItemFailures'] });
  template.hasOutput('FindingsStreamArn', {Export:{Name:Match.anyValue()}});
  const policies = JSON.stringify(template.findResources('AWS::IAM::Policy'));
  expect(policies).toContain('dynamodb:PutItem');
  expect(policies).not.toMatch(/"s3:|"iam:|"sts:AssumeRole|dynamodb:\*/i);
});
