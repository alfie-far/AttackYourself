import { Aws, CfnOutput, CfnParameter, Duration, RemovalPolicy, Stack } from 'aws-cdk-lib';
import * as db from 'aws-cdk-lib/aws-dynamodb';
import * as events from 'aws-cdk-lib/aws-events';
import * as targets from 'aws-cdk-lib/aws-events-targets';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as lambda from 'aws-cdk-lib/aws-lambda';
import { SqsEventSource } from 'aws-cdk-lib/aws-lambda-event-sources';
import * as logs from 'aws-cdk-lib/aws-logs';
import * as sqs from 'aws-cdk-lib/aws-sqs';
import { Construct } from 'constructs';
import { resolve } from 'node:path';

export class InvestigationUnitStack extends Stack {
  constructor(scope: Construct, id: string) {
    super(scope, id);
    const rolePath = new CfnParameter(this, 'ObservedRolePath', {
      type: 'String', description: 'Existing IAM role path and name, without a leading slash.',
      allowedPattern: '([A-Za-z0-9+=,.@_-]+/)*[A-Za-z0-9+=,.@_-]{1,64}', maxLength: 576,
    });
    const bucket = new CfnParameter(this, 'ObservedBucketName', {
      type: 'String', description: 'Existing general purpose S3 bucket in this account and Region.',
      allowedPattern: '[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]',
    }).valueAsString;
    const roleArn = this.formatArn({ service: 'iam', region: '', resource: 'role', resourceName: rolePath.valueAsString });
    const table = new db.Table(this, 'Findings', {
      partitionKey: { name: 'questionId', type: db.AttributeType.STRING },
      sortKey: { name: 'recordId', type: db.AttributeType.STRING },
      billingMode: db.BillingMode.PAY_PER_REQUEST,
      stream: db.StreamViewType.NEW_IMAGE,
      pointInTimeRecoverySpecification: { pointInTimeRecoveryEnabled: true },
      removalPolicy: RemovalPolicy.RETAIN,
    });
    const failures = new sqs.Queue(this, 'FailedDeliveries', {
      retentionPeriod: Duration.days(14), enforceSSL: true, encryption: sqs.QueueEncryption.SQS_MANAGED,
    });
    const intake = new sqs.Queue(this, 'Intake', {
      retentionPeriod: Duration.days(14), visibilityTimeout: Duration.minutes(3),
      enforceSSL: true, encryption: sqs.QueueEncryption.SQS_MANAGED,
      deadLetterQueue: { queue: failures, maxReceiveCount: 5 },
    });
    const observed = new events.Rule(this, 'ScopedGetObject', {
      eventPattern: {
        source: ['aws.s3'], detailType: ['AWS API Call via CloudTrail'], account: [Aws.ACCOUNT_ID], region: [Aws.REGION],
        detail: {
          eventCategory: ['Data'], eventType: ['AwsApiCall'], eventName: ['GetObject'], eventSource: ['s3.amazonaws.com'],
          recipientAccountId: [Aws.ACCOUNT_ID], awsRegion: [Aws.REGION], requestParameters: { bucketName: [bucket], versionId: [{ exists: false }] },
          userIdentity: { type: ['AssumedRole'], accountId: [Aws.ACCOUNT_ID], sessionContext: { sessionIssuer: { arn: [roleArn] } } },
        },
      },
    });
    const daily = new events.Rule(this, 'DailyReassessment', { schedule: events.Schedule.cron({ hour: '0', minute: '5' }) });
    for (const rule of [observed, daily]) rule.addTarget(new targets.SqsQueue(intake, { deadLetterQueue: failures }));
    intake.addToResourcePolicy(new iam.PolicyStatement({
      effect: iam.Effect.DENY, principals: [new iam.AnyPrincipal()], actions: ['sqs:SendMessage'], resources: [intake.queueArn],
      conditions: { ArnNotEquals: { 'aws:SourceArn': [observed.ruleArn, daily.ruleArn] } },
    }));
    const logGroup = new logs.LogGroup(this, 'WorkerLogs', { retention: logs.RetentionDays.ONE_MONTH });
    const workerRole = new iam.Role(this, 'WorkerRole', { assumedBy: new iam.ServicePrincipal('lambda.amazonaws.com') });
    logGroup.grantWrite(workerRole);
    workerRole.addToPolicy(new iam.PolicyStatement({
      // DynamoDB authorizes each operation inside a transaction on its table.
      actions: ['dynamodb:PutItem', 'dynamodb:UpdateItem', 'dynamodb:GetItem'], resources: [table.tableArn],
    }));
    const worker = new lambda.Function(this, 'RecordFindings', {
      runtime: lambda.Runtime.NODEJS_22_X, handler: 'index.handler', timeout: Duration.seconds(30), role: workerRole, logGroup,
      code: lambda.Code.fromAsset(resolve(process.cwd(), '../../packages/investigation/aws-runtime'), { exclude: ['README.md'] }),
      environment: {
        FINDINGS_TABLE: table.tableName, OBSERVED_ROLE_ARN: roleArn, OBSERVED_BUCKET: bucket,
        OBSERVED_ACCOUNT: Aws.ACCOUNT_ID, DAILY_RULE_ARN: daily.ruleArn, INTAKE_ARN: intake.queueArn,
      },
    });
    worker.addEventSource(new SqsEventSource(intake, { batchSize: 5, reportBatchItemFailures: true }));
    new CfnOutput(this, 'FindingsStreamArn', { value: table.tableStreamArn!, exportName: `${Aws.STACK_NAME}-FindingsStreamArn` });
    new CfnOutput(this, 'FindingsTableName', { value: table.tableName });
    new CfnOutput(this, 'FailedDeliveriesQueue', { value: failures.queueName });
    new CfnOutput(this, 'DailyRuleName', { value: daily.ruleName });
  }
}
