const { S3Client, GetObjectCommand, S3ServiceException } = require('@aws-sdk/client-s3');

const client = new S3Client({ maxAttempts: 1 });
exports.handler = async (_event, context) => {
  try {
    const response = await client.send(new GetObjectCommand({
      Bucket: process.env.LAB_BUCKET,
      Key: process.env.LAB_KEY,
      ExpectedBucketOwner: process.env.LAB_ACCOUNT,
    }));
    response.Body.destroy();
    return {
      outcome: 'allow', lambdaRequestId: context.awsRequestId,
      s3RequestId: response.$metadata.requestId, code: 'OK',
    };
  } catch (error) {
    if (!(error instanceof S3ServiceException) || !error.$metadata.requestId) throw error;
    const denied = error.name === 'AccessDenied' && error.$metadata.httpStatusCode === 403;
    return {
      outcome: denied ? 'deny' : 'error',
      lambdaRequestId: context.awsRequestId,
      s3RequestId: error.$metadata.requestId, code: denied ? 'AccessDenied' : 'S3ServiceError',
    };
  }
};
