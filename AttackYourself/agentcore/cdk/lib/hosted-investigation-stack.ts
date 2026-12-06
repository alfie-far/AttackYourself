import { Aws, CfnOutput, CfnParameter, CustomResource, Duration, RemovalPolicy, Stack } from 'aws-cdk-lib';
import * as api from 'aws-cdk-lib/aws-apigateway';
import * as cloudwatch from 'aws-cdk-lib/aws-cloudwatch';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as kms from 'aws-cdk-lib/aws-kms';
import * as lambda from 'aws-cdk-lib/aws-lambda';
import * as events from 'aws-cdk-lib/aws-lambda-event-sources';
import * as nodejs from 'aws-cdk-lib/aws-lambda-nodejs';
import * as logs from 'aws-cdk-lib/aws-logs';
import * as s3 from 'aws-cdk-lib/aws-s3';
import * as sqs from 'aws-cdk-lib/aws-sqs';
import * as cr from 'aws-cdk-lib/custom-resources';
import { Construct } from 'constructs';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

export class HostedInvestigationStack extends Stack {
  constructor(scope: Construct, id: string) {
    super(scope, id);
    const reviewerName = new CfnParameter(this, 'ReviewerRoleName', {
      type: 'String', allowedPattern: '[A-Za-z0-9+=,.@_-]{1,64}',
      description: 'Name of the existing same-account reviewer role at IAM path /.',
    }).valueAsString;
    const reviewer = iam.Role.fromRoleName(this, 'Reviewer', reviewerName);
    const bucket = new s3.Bucket(this, 'Journal', {
      versioned: true, blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL, enforceSSL: true,
      encryption: s3.BucketEncryption.S3_MANAGED, objectOwnership: s3.ObjectOwnership.BUCKET_OWNER_ENFORCED,
      removalPolicy: RemovalPolicy.RETAIN,
    });
    const bundling = { projectRoot: process.cwd(), depsLockFilePath: resolve(process.cwd(), 'package-lock.json'),
      bundling: { bundleAwsSDK: true, minify: true } };
    const seed = new nodejs.NodejsFunction(this, 'PublishFixtures', {
      ...bundling, runtime: lambda.Runtime.NODEJS_22_X, entry: resolve(process.cwd(), 'lambda/hosted/fixtures.mjs'),
      handler: 'handler', timeout: Duration.seconds(20),
      environment: { HOSTED_BUCKET: bucket.bucketName, HOSTED_OWNER: Aws.ACCOUNT_ID },
    });
    const publisher = new cr.Provider(this, 'FixtureProvider', { onEventHandler: seed });
    const fixture = (name: string) => {
      const key = `world/v1/${name}.json`;
      const body = readFileSync(resolve(process.cwd(), '../../packages/investigation/fixtures/hosted', `${name}.json`));
      const arn = bucket.arnForObjects(key);
      seed.addToRolePolicy(new iam.PolicyStatement({ actions: ['s3:PutObject'], resources: [arn] }));
      const object = new CustomResource(this, `Fixture${name}`, { serviceToken: publisher.serviceToken,
        resourceType: 'Custom::HostedFixture', properties: { Fixture: name, ContentHash: createHash('sha256').update(body).digest('hex') } });
      return { arn, version: object.getAttString('VersionId') };
    };
    const denial = fixture('denial');
    const alerts = fixture('alerts');

    const dead = new sqs.Queue(this, 'FailedChecks', { encryption: sqs.QueueEncryption.SQS_MANAGED,
      enforceSSL: true, retentionPeriod: Duration.days(14), removalPolicy: RemovalPolicy.RETAIN });
    const queue = new sqs.Queue(this, 'ApprovedChecks', { encryption: sqs.QueueEncryption.SQS_MANAGED,
      enforceSSL: true, visibilityTimeout: Duration.minutes(10), deadLetterQueue: { queue: dead, maxReceiveCount: 5 } });
    const queueGrant = queue.addToResourcePolicy(new iam.PolicyStatement({
      principals: [new iam.ServicePrincipal('s3.amazonaws.com')], actions: ['sqs:SendMessage'], resources: [queue.queueArn],
      conditions: { ArnEquals: { 'aws:SourceArn': bucket.bucketArn }, StringEquals: { 'aws:SourceAccount': Aws.ACCOUNT_ID } },
    }));
    bucket.addEventNotification(s3.EventType.OBJECT_CREATED_PUT, { bind: () => ({
      type: s3.BucketNotificationDestinationType.QUEUE, arn: queue.queueArn,
      dependencies: [queueGrant.policyDependable!],
    }) }, { prefix: 'cases/', suffix: '/approval.json' });
    new cloudwatch.Alarm(this, 'FailedChecksAlarm', { metric: dead.metricApproximateNumberOfMessagesVisible({
      statistic: 'Maximum', period: Duration.minutes(1) }), threshold: 1, evaluationPeriods: 1,
      comparisonOperator: cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
      treatMissingData: cloudwatch.TreatMissingData.NOT_BREACHING });

    const environment = { HOSTED_BUCKET: bucket.bucketName, HOSTED_OWNER: Aws.ACCOUNT_ID,
      HOSTED_DENIAL_VERSION: denial.version, HOSTED_ALERT_VERSION: alerts.version };
    const worker = (name: string, handler: string, timeout: Duration, extraEnv: Record<string, string> = {}) => {
      const role = new iam.Role(this, `${name}Role`, { assumedBy: new iam.ServicePrincipal('lambda.amazonaws.com') });
      const logGroup = new logs.LogGroup(this, `${name}Logs`, { retention: logs.RetentionDays.ONE_MONTH });
      logGroup.grantWrite(role);
      const fn = new nodejs.NodejsFunction(this, name, {
        runtime: lambda.Runtime.NODEJS_22_X, entry: resolve(process.cwd(), 'lambda/hosted/index.mjs'), handler,
        ...bundling, timeout, memorySize: 256,
        environment: { ...environment, ...extraEnv }, role, logGroup,
      });
      return { fn, role };
    };
    const signingKey = new kms.Key(this, 'ReviewerSigningKey', {
      keySpec: kms.KeySpec.ECC_NIST_P256, keyUsage: kms.KeyUsage.SIGN_VERIFY, removalPolicy: RemovalPolicy.RETAIN,
    });
    signingKey.addToResourcePolicy(new iam.PolicyStatement({ effect: iam.Effect.DENY,
      principals: [new iam.AnyPrincipal()], actions: ['kms:Sign'], resources: ['*'],
      conditions: { ArnNotEquals: { 'aws:PrincipalArn': reviewer.roleArn } } }));
    const approval = worker('Approval', 'approval', Duration.seconds(30), {
      HOSTED_REVIEWER_ARN: reviewer.roleArn, HOSTED_SIGNING_KEY_ARN: signingKey.keyArn,
    });
    approval.role.addToPolicy(new iam.PolicyStatement({ actions: ['kms:Verify'], resources: [signingKey.keyArn] }));
    // Each of six evidence reads and all journal calls has a five-second deadline.
    const checker = worker('Checker', 'checker', Duration.seconds(100));
    checker.fn.addEventSource(new events.SqsEventSource(queue, { batchSize: 1, reportBatchItemFailures: true }));

    const journalPolicy = (read: string[], write: string[]) => {
      const keys = read.map(stage => `cases/*/${stage}.json`);
      return [
        new iam.PolicyStatement({ actions: ['s3:ListBucket'], resources: [bucket.bucketArn],
          conditions: { StringLike: { 's3:prefix': keys }, NumericEquals: { 's3:max-keys': 1 } } }),
        new iam.PolicyStatement({ actions: ['s3:GetObject'], resources: keys.map(key => bucket.arnForObjects(key)) }),
        new iam.PolicyStatement({ actions: ['s3:PutObject'], resources: write.map(stage => bucket.arnForObjects(`cases/*/${stage}.json`)),
          conditions: { StringEquals: { 's3:if-none-match': '*' } } }),
      ];
    };
    const sources = (...arns: string[]) => new iam.PolicyStatement({ actions: ['s3:GetObjectVersion'], resources: arns });
    const stages = ['opened', 'decision', 'approval', 'result'];
    const runtime = new iam.ManagedPolicy(this, 'RuntimeAccess', {
      statements: [...journalPolicy(stages, ['opened', 'decision']), sources(denial.arn)],
    });
    journalPolicy(stages.slice(0, 3), ['approval']).forEach(statement => approval.role.addToPolicy(statement));
    [...journalPolicy(stages, ['result']), sources(denial.arn, alerts.arn)].forEach(statement => checker.role.addToPolicy(statement));
    bucket.addToResourcePolicy(new iam.PolicyStatement({ effect: iam.Effect.DENY, principals: [new iam.AnyPrincipal()],
      actions: ['s3:PutObject'], resources: [bucket.arnForObjects('cases/*')],
      conditions: { StringNotEquals: { 's3:if-none-match': '*' } } }));
    for (const [stage, role] of [['approval', approval.role], ['result', checker.role]] as const) {
      bucket.addToResourcePolicy(new iam.PolicyStatement({ effect: iam.Effect.DENY, principals: [new iam.AnyPrincipal()],
        actions: ['s3:PutObject'], resources: [bucket.arnForObjects(`cases/*/${stage}.json`)],
        conditions: { ArnNotEquals: { 'aws:PrincipalArn': role.roleArn } } }));
    }
    bucket.addToResourcePolicy(new iam.PolicyStatement({ effect: iam.Effect.DENY, principals: [new iam.AnyPrincipal()],
      actions: ['s3:GetObject', 's3:GetObjectVersion'], resources: [alerts.arn],
      conditions: { ArnNotEquals: { 'aws:PrincipalArn': checker.role.roleArn } } }));

    const routeArn = 'execute-api:/*/POST/investigations/*/approval';
    const gateway = new api.RestApi(this, 'ReviewApi', { cloudWatchRole: false, deployOptions: { stageName: 'demo' },
      endpointTypes: [api.EndpointType.REGIONAL], policy: new iam.PolicyDocument({ statements: [
        new iam.PolicyStatement({ effect: iam.Effect.DENY, principals: [new iam.AnyPrincipal()],
          actions: ['execute-api:Invoke'], resources: [routeArn],
          conditions: { ArnNotEquals: { 'aws:PrincipalArn': reviewer.roleArn } } }),
        new iam.PolicyStatement({ principals: [new iam.ArnPrincipal(reviewer.roleArn)],
          actions: ['execute-api:Invoke'], resources: [routeArn] }),
      ] }) });
    const route = gateway.root.addResource('investigations').addResource('{id}').addResource('approval');
    route.addMethod('POST', new api.LambdaIntegration(approval.fn, { allowTestInvoke: false }),
      { authorizationType: api.AuthorizationType.IAM });
    new iam.Policy(this, 'ReviewerInvoke', { roles: [reviewer],
      statements: [new iam.PolicyStatement({ actions: ['kms:Sign'], resources: [signingKey.keyArn] }),
        new iam.PolicyStatement({ actions: ['execute-api:Invoke'],
        resources: [gateway.arnForExecuteApi('POST', '/investigations/*/approval', 'demo')] })] });
    for (const [name, value] of Object.entries({ JournalBucket: bucket.bucketName, BucketOwner: Aws.ACCOUNT_ID,
      DenialVersion: denial.version, AlertVersion: alerts.version, RuntimePolicyArn: runtime.managedPolicyArn,
      ApprovalBaseUrl: gateway.url, ReviewerSigningKeyArn: signingKey.keyArn, FailureQueueUrl: dead.queueUrl })) new CfnOutput(this, name, { value });
  }
}
