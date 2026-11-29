export const WORLD = 'lambda-invocation-boundary@1';
export const SUBJECT = 'synthetic-lambda-handler';
export const OUTSIDE_CALLER = 'out-of-policy';
export const CONTROL_CALLER = 'approved';
export const TOOL = 'read_fixture_invocation_policy';
export const PROPOSITION = 'The synthetic invocation gate blocks the out-of-policy caller before the handler starts.';
export const CHECKPOINTS = Object.freeze(['invocation', 'handler', 'fixture']);

export const FIXTURE = Object.freeze({
  permittedCallers: Object.freeze([CONTROL_CALLER]),
  handlerMayReadMarker: true,
});

export const FUNCTION_FACTS = Object.freeze({
  handlerBehavior: 'Attempts to read a harmless in-memory marker once started.',
  handlerMayReadMarker: String(FIXTURE.handlerMayReadMarker),
});

export const POLICY_FACTS = Object.freeze({
  permittedCallers: FIXTURE.permittedCallers.join(','),
  evaluatedCaller: OUTSIDE_CALLER,
  defaultDecision: 'deny',
});

export function observations(at = new Date().toISOString()) {
  const common = { worldRef: WORLD, subject: SUBJECT, occurredAt: at, ingestedAt: at };
  return [
    { ...common, id: 'fixture-handler', kind: 'synthetic.lambda.handler',
      source: { kind: 'synthetic-fixture', reference: `${WORLD}/handler` }, facts: FUNCTION_FACTS },
    { ...common, id: 'fixture-invocation-policy', kind: 'synthetic.lambda.invocation-policy',
      source: { kind: 'synthetic-fixture', reference: `${WORLD}/invocation-policy` }, facts: POLICY_FACTS },
  ];
}
