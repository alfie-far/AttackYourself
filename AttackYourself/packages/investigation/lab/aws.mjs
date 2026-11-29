import * as iam from '@aws-sdk/client-iam';
import * as lambda from '@aws-sdk/client-lambda';
import * as s3 from '@aws-sdk/client-s3';
import { STSClient, GetCallerIdentityCommand } from '@aws-sdk/client-sts';
import { BedrockRuntimeClient, ConverseCommand } from '@aws-sdk/client-bedrock-runtime';
import { fromIni } from '@aws-sdk/credential-providers';
import { BedrockConverseDecisionModel } from '../src/bedrock-converse.mjs';

export function awsConfig(region, profile) {
  return { region, credentials: fromIni({ profile }), maxAttempts: 1, ignoreConfiguredEndpointUrls: true };
}

export async function caller(config, scope) {
  const result = await new STSClient(config).send(new GetCallerIdentityCommand({}), {
    abortSignal: AbortSignal.timeout(15_000),
  });
  if (result.Account !== scope.account || !result.Arn || !result.UserId) {
    throw new Error('AWS identity does not match the authorised account');
  }
  return { arn: result.Arn, principalId: result.UserId.split(':')[0] };
}

export function observer(config) {
  const iamClient = new iam.IAMClient(config);
  const lambdaClient = new lambda.LambdaClient(config);
  const s3Client = new s3.S3Client(config);
  const operations = {
    GetFunctionConfiguration: [lambdaClient, lambda.GetFunctionConfigurationCommand],
    GetRole: [iamClient, iam.GetRoleCommand],
    GetRolePolicy: [iamClient, iam.GetRolePolicyCommand],
    GetPolicy: [iamClient, iam.GetPolicyCommand],
    GetPolicyVersion: [iamClient, iam.GetPolicyVersionCommand],
    GetBucketPolicy: [s3Client, s3.GetBucketPolicyCommand],
    ListObjectsV2: [s3Client, s3.ListObjectsV2Command],
  };
  const paginators = {
    ListRolePolicies: iam.paginateListRolePolicies,
    ListAttachedRolePolicies: iam.paginateListAttachedRolePolicies,
  };
  return {
    send(_service, operation, input, abortSignal) {
      const [client, Command] = operations[operation];
      return client.send(new Command(input), { abortSignal });
    },
    rolePages(operation, input, abortSignal) {
      return paginators[operation]({ client: iamClient, stopOnSameToken: true }, input, { abortSignal });
    },
  };
}

export function decisionModel(config, modelId) {
  return new BedrockConverseDecisionModel({
    modelId, region: config.region, client: new BedrockRuntimeClient(config), commandClass: ConverseCommand,
  });
}

export function lambdaInvoker(config, scope) {
  const client = new lambda.LambdaClient(config);
  return () => client.send(new lambda.InvokeCommand({
    FunctionName: scope.functionArn, InvocationType: 'RequestResponse', Payload: Buffer.from('{}'),
  }), { abortSignal: AbortSignal.timeout(20_000) });
}
