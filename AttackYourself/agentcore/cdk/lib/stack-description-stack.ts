import { ArnFormat, Aws, CfnOutput, CfnParameter, Duration, RemovalPolicy, Stack } from 'aws-cdk-lib';
import * as events from 'aws-cdk-lib/aws-events';
import * as targets from 'aws-cdk-lib/aws-events-targets';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as lambda from 'aws-cdk-lib/aws-lambda';
import * as nodejs from 'aws-cdk-lib/aws-lambda-nodejs';
import * as logs from 'aws-cdk-lib/aws-logs';
import * as s3 from 'aws-cdk-lib/aws-s3';
import { Construct } from 'constructs';
import { resolve } from 'node:path';

export class StackDescriptionStack extends Stack {
  constructor(scope: Construct, id: string) {
    super(scope, id);
    const selection = new CfnParameter(this, 'ObservedStack', {
      type: 'String',
      description: 'The name/UUID following stack/ in the observed stack ID in this account and Region.',
      allowedPattern: '[A-Za-z][A-Za-z0-9-]{0,127}/[a-fA-F0-9]{8}(-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}',
    }).valueAsString;
    const stackArn = this.formatArn({
      service: 'cloudformation', resource: 'stack', resourceName: selection, arnFormat: ArnFormat.SLASH_RESOURCE_NAME,
    });
    const key = `stack-descriptions/${selection}/environment.json`;
    const bucket = new s3.Bucket(this, 'Descriptions', {
      versioned: true, blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL, enforceSSL: true,
      objectOwnership: s3.ObjectOwnership.BUCKET_OWNER_ENFORCED, encryption: s3.BucketEncryption.S3_MANAGED,
      removalPolicy: RemovalPolicy.RETAIN,
    });
    const logGroup = new logs.LogGroup(this, 'RefreshLogs', { retention: logs.RetentionDays.ONE_MONTH });
    const role = new iam.Role(this, 'RefreshRole', { assumedBy: new iam.ServicePrincipal('lambda.amazonaws.com') });
    logGroup.grantWrite(role);
    role.addToPolicy(new iam.PolicyStatement({ actions: ['cloudformation:ListStackResources'], resources: [stackArn] }));
    role.addToPolicy(new iam.PolicyStatement({ actions: ['s3:PutObject'], resources: [bucket.arnForObjects(key)] }));
    const worker = new lambda.Function(this, 'Refresh', {
      runtime: lambda.Runtime.NODEJS_22_X, handler: 'index.handler', role, logGroup,
      timeout: Duration.minutes(2), reservedConcurrentExecutions: 1,
      code: lambda.Code.fromAsset(resolve(process.cwd(), '../../packages/investigation/stack-description')),
      environment: {
        OBSERVED_STACK_ARN: stackArn, DESCRIPTOR_BUCKET: bucket.bucketName, DESCRIPTOR_KEY: key,
        BUCKET_OWNER: Aws.ACCOUNT_ID,
      },
    });
    const rule = new events.Rule(this, 'HourlyRefresh', { schedule: events.Schedule.rate(Duration.hours(1)) });
    rule.addTarget(new targets.LambdaFunction(worker));
    if (String(this.node.tryGetContext('descriptorReader')) === 'true') {
      const runtimeId = new CfnParameter(this, 'ReaderRuntimeId', {
        type: 'String', description: 'Existing AgentCore runtime ID in this account and Region.',
        allowedPattern: '[A-Za-z][A-Za-z0-9_]{0,47}-[A-Za-z0-9]{10}',
      }).valueAsString;
      const runtimeArn = this.formatArn({
        service: 'bedrock-agentcore', resource: 'runtime', resourceName: runtimeId, arnFormat: ArnFormat.SLASH_RESOURCE_NAME,
      });
      const prefix = `stack-description-answers/${selection}`;
      const readerLogs = new logs.LogGroup(this, 'ReaderLogs', { retention: logs.RetentionDays.ONE_MONTH });
      const readerRole = new iam.Role(this, 'ReaderRole', { assumedBy: new iam.ServicePrincipal('lambda.amazonaws.com') });
      readerLogs.grantWrite(readerRole);
      readerRole.addToPolicy(new iam.PolicyStatement({
        actions: ['s3:GetObjectVersion'], resources: [bucket.arnForObjects(key)],
      }));
      readerRole.addToPolicy(new iam.PolicyStatement({
        actions: ['s3:PutObject'], resources: ['attempt', 'result'].map(name => bucket.arnForObjects(`${prefix}/*/${name}.json`)),
        conditions: { StringEquals: { 's3:if-none-match': '*' } },
      }));
      readerRole.addToPolicy(new iam.PolicyStatement({
        actions: ['bedrock-agentcore:InvokeAgentRuntime'], resources: [runtimeArn, `${runtimeArn}/runtime-endpoint/DEFAULT`],
      }));
      const reader = new nodejs.NodejsFunction(this, 'Reader', {
        entry: resolve(process.cwd(), 'lambda/descriptor-reader/index.mjs'), projectRoot: process.cwd(),
        depsLockFilePath: resolve(process.cwd(), 'package-lock.json'), bundling: { bundleAwsSDK: true, minify: true },
        handler: 'handler', runtime: lambda.Runtime.NODEJS_22_X, role: readerRole, logGroup: readerLogs,
        timeout: Duration.seconds(150), memorySize: 256, retryAttempts: 1, maxEventAge: Duration.minutes(15),
        environment: {
          RUNTIME_ARN: runtimeArn, OBSERVED_STACK_ARN: stackArn, DESCRIPTOR_BUCKET: bucket.bucketName,
          DESCRIPTOR_KEY: key, BUCKET_OWNER: Aws.ACCOUNT_ID, RESULT_PREFIX: prefix,
          PUBLISHER_ARN: worker.functionArn, SCHEDULE_RULE_ARN: rule.ruleArn,
        },
      });
      // Keep the destination grant independent of the publisher's creation. The
      // reader receives the identities of both the publisher and its rule.
      const deliveryPolicy = new iam.Policy(this, 'ReaderDelivery', {
        roles: [role], statements: [new iam.PolicyStatement({
          actions: ['lambda:InvokeFunction'], resources: [reader.functionArn],
        })],
      });
      const delivery = new lambda.CfnEventInvokeConfig(this, 'DeliverCapture', {
        functionName: worker.functionName, qualifier: '$LATEST', maximumRetryAttempts: 1, maximumEventAgeInSeconds: 900,
        destinationConfig: { onSuccess: { destination: reader.functionArn } },
      });
      delivery.node.addDependency(deliveryPolicy);
      new CfnOutput(this, 'ReaderResultPrefix', { value: prefix });
      new CfnOutput(this, 'ReaderFunctionName', { value: reader.functionName });
      new CfnOutput(this, 'ReaderLogGroup', { value: readerLogs.logGroupName });
    }
    new CfnOutput(this, 'DescriptorBucket', { value: bucket.bucketName });
    new CfnOutput(this, 'DescriptorKey', { value: key });
    new CfnOutput(this, 'DescriptorObjectArn', { value: bucket.arnForObjects(key) });
  }
}
