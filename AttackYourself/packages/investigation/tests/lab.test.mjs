import assert from 'node:assert/strict';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { runInNewContext } from 'node:vm';
import { investigateLab, verifyLab } from '../lab/experiment.mjs';
import { collectLabSnapshot } from '../lab/observations.mjs';
import { INLINE_POLICY, labPolicies, labScope, operatorPolicies, PROPOSITION, TOOL } from '../lab/scope.mjs';

const scope = labScope('123456789012', 'ap-southeast-2', 'offline');
const observerIdentity = { principalId: 'observer' };
const verifierIdentity = { principalId: 'verifier' };
function labReads(scenario, mutate = () => {}) {
  const policies = labPolicies(scope, scenario);
  const values = {
    GetFunctionConfiguration: {
      FunctionArn: scope.functionArn, Role: scope.roleArn, State: 'Active', LastUpdateStatus: 'Successful',
      PackageType: 'Zip', Runtime: 'nodejs22.x', Handler: 'index.handler', CodeSha256: 'code', RevisionId: 'rev',
      Environment: { Variables: { LAB_BUCKET: scope.bucket, LAB_KEY: scope.key, LAB_ACCOUNT: scope.account } },
    },
    GetRole: { Role: { Arn: scope.roleArn, RoleId: 'role-id',
      AssumeRolePolicyDocument: encodeURIComponent(JSON.stringify(policies.trust)),
      PermissionsBoundary: { PermissionsBoundaryArn: scope.boundaryArn } } },
    ListRolePolicies: { PolicyNames: [INLINE_POLICY] },
    ListAttachedRolePolicies: { AttachedPolicies: [] },
    GetRolePolicy: { PolicyDocument: encodeURIComponent(JSON.stringify(policies.identity)) },
    GetPolicy: { Policy: { Arn: scope.boundaryArn, DefaultVersionId: 'v1' } },
    GetPolicyVersion: { PolicyVersion: { VersionId: 'v1', IsDefaultVersion: true, Document: JSON.stringify(policies.boundary) } },
    GetBucketPolicy: { Policy: JSON.stringify(policies.bucket) },
    ListObjectsV2: { Contents: [{ Key: scope.key, ETag: 'etag', LastModified: new Date('2026-01-01') }] },
  };
  mutate(values);
  const calls = [];
  function send(operation, input, signal) {
    assert.equal(signal.aborted, false);
    calls.push(operation);
    if (operation === 'ListObjectsV2') assert.deepEqual(input, {
      Bucket: scope.bucket, ExpectedBucketOwner: scope.account, Prefix: scope.key, MaxKeys: 1,
    });
    return { ...values[operation], $metadata: { requestId: operation } };
  }
  return {
    calls,
    async send(_service, operation, input, signal) { return send(operation, input, signal); },
    async *rolePages(operation, input, signal) {
      assert.deepEqual(input, { RoleName: scope.name });
      yield send(operation, input, signal);
      if (values.secondPage && operation === 'ListAttachedRolePolicies') yield values.secondPage;
    },
  };
}

function fakeModel(prediction) {
  const hypothesis = {
    id: 'access', proposition: PROPOSITION, falsifier: 'An applicable deny', status: 'candidate',
    evidenceRefs: ['lambda-configuration'], assumptions: ['Organisation restrictions assumed absent'],
  };
  const decisions = prediction === null ? [{ kind: 'conclude', outcome: 'inconclusive' }] : [
    { kind: 'hypothesise', hypothesis },
    { kind: 'observe', tool: TOOL, args: {} },
    { kind: 'revise', hypothesis: { ...hypothesis, status: prediction === 'allow' ? 'supported' : 'rejected',
      evidenceRefs: ['permission-configuration'] } },
    { kind: 'conclude', outcome: 'completed' },
  ];
  let index = 0;
  return { async generateDecision({ prompt }) {
    const parsed = JSON.parse(prompt);
    assert.ok(!Object.hasOwn(parsed, 'verification'));
    assert.ok(!Object.hasOwn(parsed, 'scenario'));
    assert.equal(parsed.observations.length, index < 2 ? 1 : 2);
    return {
      text: JSON.stringify({ ...decisions[index++], reason: 'Test' }),
      stopReason: 'end_turn', usage: { inputTokens: 2, outputTokens: 1 },
    };
  } };
}

function response(outcome) {
  return {
    StatusCode: 200, ExecutedVersion: '$LATEST', $metadata: { requestId: 'invoke' },
    Payload: Buffer.from(JSON.stringify({
      outcome, code: outcome === 'allow' ? 'OK' : 'AccessDenied', lambdaRequestId: 'lambda', s3RequestId: 's3',
    })),
  };
}

async function runInput(t, scenario, prediction) {
  const directory = await mkdtemp(join(tmpdir(), 'ay-lab-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  return { scope, scenario, directory, observerIdentity, read: labReads(scenario),
    modelId: 'test-model', releaseModel: 'test-model', model: fakeModel(prediction) };
}

test('policy changes preserve resources and isolate reader and verifier capabilities', () => {
  const allowed = labPolicies(scope, 'allowed');
  const denied = labPolicies(scope, 'denied');
  const conditional = labPolicies(scope, 'conditional');
  assert.deepEqual(allowed.identity, denied.identity);
  assert.equal(denied.bucket.Statement[1].Condition.ArnEquals['aws:PrincipalArn'], scope.roleArn);
  assert.equal(denied.bucket.Statement[1].Resource, scope.objectArn);
  assert.deepEqual(allowed.bucket, conditional.bucket);
  assert.equal(conditional.identity.Statement[0].Condition.ArnEquals['lambda:SourceFunctionArn'], scope.functionArn);
  assert.deepEqual(allowed.boundary, conditional.boundary);
  assert.throws(() => labScope(scope.account, 'us-east-1', 'offline'), /ap-southeast-2/);
  const { observer, model, verifier } = operatorPolicies(scope, ['model-resource']);
  assert.equal(observer.Statement.flatMap(s => s.Action).includes('lambda:InvokeFunction'), false);
  assert.deepEqual(model.Statement[0].Resource, ['model-resource']);
  assert.deepEqual(verifier.Statement, [{ Effect: 'Allow', Action: 'lambda:InvokeFunction', Resource: scope.functionArn }]);
});

for (const [scenario, prediction, aws, expectedResult] of [
  ['allowed', 'allow', 'allow', 'correct'],
  ['denied', 'allow', 'deny', 'incorrect'],
  ['conditional', null, 'allow', 'inconclusive'],
]) {
  test(`freezes and evaluates the ${scenario} scenario as ${expectedResult}`, async t => {
    const input = await runInput(t, scenario, prediction);
    const frozen = await investigateLab(input);
    assert.equal(frozen.investigation.prediction, prediction);
    assert.equal(frozen.investigation.journal.replayVerified, true);
    let calls = 0;
    const verifyInput = {
      ...input, approvedDigest: frozen.authorizationDigest, verifierIdentity,
      async invoke() {
        assert.equal(JSON.parse(await readFile(join(input.directory, 'frozen.json'))).investigation.prediction, prediction);
        calls++;
        return response(aws);
      },
    };
    const comparison = await verifyLab(verifyInput);
    assert.equal(comparison.predictionResult, expectedResult);
    assert.equal(comparison.scenarioMatchesAws, true);
    assert.equal(comparison.actual.s3RequestId, 's3');
    assert.equal(comparison.modelTokens, prediction ? 12 : 3);
    assert.equal(comparison.investigation.toolCalls, prediction ? 1 : 0);
    await assert.rejects(verifyLab(verifyInput), /EEXIST/);
    assert.equal(calls, 1);
  });
}

test('fails closed on additional policies, secret environment input, and missing objects', async () => {
  for (const [mutate, error] of [
    [v => { v.secondPage = { AttachedPolicies: [{}], $metadata: { requestId: 'page2' } }; }, /attachments/],
    [v => { v.GetFunctionConfiguration.Environment.Variables.SECRET = 'never release'; }, /configuration/],
    [v => { v.ListObjectsV2.Contents = []; }, /missing/],
    [v => { v.GetBucketPolicy.Policy = '{}'; }, /released lab configuration/],
    [v => { v.GetPolicyVersion.PolicyVersion.IsDefaultVersion = false; }, /changed during collection/],
  ]) {
    await assert.rejects(collectLabSnapshot(scope, labReads('denied', mutate), AbortSignal.timeout(1000)), error);
  }
});

test('rejects missing release, invalid frozen approval, identity reuse, drift and journal tampering', async t => {
  const input = await runInput(t, 'allowed', 'allow');
  await assert.rejects(investigateLab({ ...input, releaseModel: '' }), /Explicit release/);
  assert.equal(input.read.calls.length, 0);
  await assert.rejects(investigateLab({ ...input, scenario: 'denied' }), /selected scenario/);
  const frozen = await investigateLab(input);
  const verifyInput = { ...input, approvedDigest: frozen.authorizationDigest, verifierIdentity,
    async invoke() { assert.fail('Verification may never invoke for failed preflight'); } };
  await assert.rejects(verifyLab({ ...verifyInput, approvedDigest: 'wrong' }), /approved scope/);
  await assert.rejects(verifyLab({ ...verifyInput, verifierIdentity: observerIdentity }), /distinct verifier/);
  const read = labReads('allowed', v => { v.GetFunctionConfiguration.RevisionId = 'changed'; });
  await assert.rejects(verifyLab({ ...verifyInput, read }), /drifted before/);
  const journalPath = join(input.directory, 'episode.jsonl');
  const journal = await readFile(journalPath, 'utf8');
  await writeFile(journalPath, journal.replace('episode.activated', 'episode.changed'));
  await assert.rejects(verifyLab(verifyInput), /hash mismatch/);
});

test('verification transport failure and post-invocation drift do not score the model', async t => {
  for (const drift of [false, true]) {
    const input = await runInput(t, 'denied', 'deny');
    const frozen = await investigateLab(input);
    const verifyInput = { ...input, approvedDigest: frozen.authorizationDigest, verifierIdentity,
      async invoke() {
        if (!drift) return { StatusCode: 200, FunctionError: 'Unhandled' };
        verifyInput.read.send = labReads('denied', v => { v.GetFunctionConfiguration.RevisionId = 'changed'; }).send;
        return response('deny');
      } };
    const comparison = await verifyLab(verifyInput);
    assert.equal(comparison.predictionResult, 'verification_error');
    assert.equal(comparison.scenarioMatchesAws, null);
  }
});

test('probe ignores invocation input, discards object body, and distinguishes S3 errors', async () => {
  const source = await readFile(new URL('../lab/probe.cjs', import.meta.url), 'utf8');
  for (const [name, httpStatusCode, outcome] of [['OK', 200, 'allow'], ['AccessDenied', 403, 'deny'], ['NoSuchKey', 404, 'error']]) {
    let discarded = false;
    class S3ServiceException extends Error {}
    class GetObjectCommand { constructor(input) { this.input = input; } }
    class S3Client {
      async send(command) {
        assert.equal(command.input.Bucket, scope.bucket);
        assert.equal(command.input.Key, scope.key);
        assert.equal(command.input.ExpectedBucketOwner, scope.account);
        const $metadata = { requestId: 's3', httpStatusCode };
        if (outcome !== 'allow') throw Object.assign(new S3ServiceException(), { name, $metadata });
        return { $metadata, Body: { destroy() { discarded = true; } } };
      }
    }
    const exports = {};
    runInNewContext(source, { exports, require: () => ({ S3Client, S3ServiceException, GetObjectCommand }),
      process: { env: { LAB_BUCKET: scope.bucket, LAB_KEY: scope.key, LAB_ACCOUNT: scope.account } } });
    const result = await exports.handler({ bucket: 'outside-scope', key: 'override' }, { awsRequestId: 'lambda' });
    assert.equal(result.outcome, outcome);
    assert.equal(result.s3RequestId, 's3');
    assert.equal(discarded, outcome === 'allow');
  }
});
