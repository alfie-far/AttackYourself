import { KMSClient, VerifyCommand } from '@aws-sdk/client-kms';
import * as s3 from '@aws-sdk/client-s3';
import { bindings, s3Store } from '../../../../app/AdversaryAgent/hosted/s3.mjs';
import { handleApproval, handleDelivery } from './handlers.mjs';

const config = { ...bindings(process.env), reviewerArn: process.env.HOSTED_REVIEWER_ARN, signingKeyArn: process.env.HOSTED_SIGNING_KEY_ARN };
// Count each evidence read once. The checker owns retries and SQS retries journal failures.
const store = s3Store(config, s3, 1);
const kms = new KMSClient({ maxAttempts: 1 });
async function verify(message, signature) {
  try {
    const response = await kms.send(new VerifyCommand({ KeyId: config.signingKeyArn, Message: message,
      MessageType: 'DIGEST', Signature: signature, SigningAlgorithm: 'ECDSA_SHA_256' }), { abortSignal: AbortSignal.timeout(5000) });
    return response.SignatureValid === true && response.KeyId === config.signingKeyArn && response.SigningAlgorithm === 'ECDSA_SHA_256';
  } catch (error) {
    if (error.name === 'KMSInvalidSignatureException') return false;
    throw error;
  }
}
export const approval = event => handleApproval(event, config, store, verify);
export const checker = (event, context) => handleDelivery(event, context, config, store);
