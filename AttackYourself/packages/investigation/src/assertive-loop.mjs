/**
 * Deterministic assertion-lifecycle checks for an investigative episode.
 * These checks establish *procedural discipline*, not semantic truth of an
 * IAM/S3 proposition. Ground truth belongs to independent World evaluators.
 */
import { requireNonEmpty } from './contracts.mjs';

/** A hypothesis is inspectable only when it says what could falsify it. */
export function checkHypothesisAssertion({kind,hypothesis,previous,acquiredEvidenceIds}) {
  if (typeof hypothesis?.falsifier !== 'string' || !hypothesis.falsifier.trim()) {
    return {ok:false,reason:'Assertion needs an explicit falsifier'};
  }
  // Preserve exactly the falsifiable claim being evaluated across revisions.
  if (kind === 'hypothesise') {
    if (hypothesis.status !== 'candidate') return {ok:false,reason:'Initial assertion must start as a candidate'};
    return {ok:true,reason:'New falsifiable candidate assertion recorded'};
  }
  if (kind !== 'revise' || !previous) return {ok:false,reason:'Revision needs a prior assertion'};
  if (previous.falsifier !== hypothesis.falsifier) {
    return {ok:false,reason:'Revision changed the declared falsifier; preserve the original test'};
  }
  if (hypothesis.status === previous.status) {
    return {ok:false,reason:'Revision must change the assertion status'};
  }
  if (!hypothesis.evidenceRefs.some(id => acquiredEvidenceIds.has(id))) {
    return {ok:false,reason:'Revision requires at least one acquired observation'};
  }
  return {ok:true,reason:'Assertion revised with newly acquired evidence'};
}

/** Completion is not a model privilege; it is checked by the controller. */
export function checkAssertionCompletion({outcome,hypotheses,acquiredEvidenceIds}) {
  if (outcome === 'inconclusive') return {ok:true,reason:'Uncertainty may be reported without resolving every assertion'};
  if (outcome !== 'completed') return {ok:false,reason:'Unsupported conclusion outcome'};
  if (hypotheses.length === 0) return {ok:false,reason:'Cannot complete without an investigated assertion'};
  if (hypotheses.some(h => !['rejected','supported'].includes(h.status))) {
    return {ok:false,reason:'Cannot complete while assertions remain candidate or contested'};
  }
  if (acquiredEvidenceIds.size === 0 || hypotheses.some(h => !h.evidenceRefs.some(id => acquiredEvidenceIds.has(id)))) {
    return {ok:false,reason:'Completed assertions require an acquired observation, not just an initial premise'};
  }
  return {ok:true,reason:'All assertions resolved with acquired observation references; semantic truth remains unverified'};
}
