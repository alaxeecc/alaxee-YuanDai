/** B LOCAL STUDY ONLY: checks synthetic evidence obligations, NOT native Auth validity.
 * No authority issuer, I/O, clock, persistence, RPC/JWT profile or runtime integration.
 * Even a completely satisfied synthetic checklist NEVER grants access.
 */
import { decodeRawJson } from '../../contracts/memory-api/raw-json/decode.mjs';

export const STUDY = 'managed-native-evidence.v1-local-study';
export const SEMANTICS = 'managed-native-final-check.v1-local-study';
export const AUTH_REFERENCE = '387e91f37e00b64b9060352988066bbb685f6e45'; // Scoped public review, NOT a deployed-build proof.
const assumption = 'synthetic_assumption';
const definitions = [
  ['user_usable', ['user'], false],
  ['user_unbanned', ['user'], false],
  ['session_bound_current', ['session'], false],
  ['session_non_oauth', ['session'], false],
  ['session_not_after', ['session'], false],
  ['timebox', ['session','policy'], true],
  ['inactivity', ['session','policy'], true],
  ['low_aal', ['user','session','factors','policy'], true],
  ['mfa_consistency', ['session','factors','policy'], true],
  ['single_session', ['session','peer_sessions','policy'], true],
  ['revocation_mapping', ['revocation','policy'], false],
];
export const OBLIGATIONS = Object.freeze(definitions.map(([id, dependencies, conditional]) =>
  Object.freeze({ id, dependencies:Object.freeze(dependencies), conditional })));
const modes = OBLIGATIONS.filter(x => x.conditional).map(x => x.id);
const scalarKeys = ['study','semantics','kind','request_id','checkpoint_id','phase','business_barrier_id'];
const bindingKeys = ['issuer','subject','session_id','generation','credential_epoch'];
const observationKeys = ['id','data_snapshot_id','policy_revision','evaluated_at'];
const record = v => v !== null && typeof v === 'object' && !Array.isArray(v);
const exact = (v, keys) => record(v) && keys.length === Object.keys(v).length && keys.every(k => Object.hasOwn(v,k));
const id = v => typeof v === 'string' && /^study-[A-Za-z0-9_-]{1,64}$/.test(v);
const uuid = v => typeof v === 'string' && /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(v);
const sameFields = (a,b,keys) => keys.every(k => a[k] === b[k]);
const checkpointValid = c => exact(c,[...scalarKeys,'binding','observation'])
  && c.study === STUDY && c.semantics === SEMANTICS && c.kind === assumption
  && id(c.request_id) && id(c.checkpoint_id) && ['entry','final'].includes(c.phase)
  && (c.phase === 'entry' ? c.business_barrier_id === null : id(c.business_barrier_id))
  && exact(c.binding,bindingKeys) && typeof c.binding.issuer === 'string' && c.binding.issuer.length <= 256
  && /^https:\/\/[a-z0-9][a-z0-9.-]*\.invalid\/auth\/v1$/.test(c.binding.issuer)
  && ['subject','session_id','generation'].every(k => uuid(c.binding[k]))
  && Number.isSafeInteger(c.binding.credential_epoch) && c.binding.credential_epoch > 0
  && exact(c.observation,observationKeys) && ['id','data_snapshot_id','policy_revision'].every(k => id(c.observation[k]))
  && Number.isSafeInteger(c.observation.evaluated_at) && c.observation.evaluated_at > 0 && c.observation.evaluated_at <= 253402300799;
const sameCheckpoint = (a,b) => sameFields(a,b,scalarKeys) && sameFields(a.binding,b.binding,bindingKeys)
  && sameFields(a.observation,b.observation,observationKeys);
const dependenciesFor = (obligation, applicability) => obligation.conditional && applicability[obligation.id] === 'disabled'
  ? ['policy'] : obligation.dependencies;
function result(disposition, reason, obligation) {
  return Object.freeze({ study:STUDY, semantics:SEMANTICS, disposition, reason,
    ...(obligation ? { obligation } : {}), synthetic_requirements_satisfied:disposition === 'synthetic_requirements_satisfied',
    source_authority_established:false, reference_coverage_complete:false, authorization_granted:false,
    real_native_eligibility:false, hosted_admission:false, operational_profile_added:false,
    strict_currentness_through_commit:false, duration_bound_proven:false });
}
const invalid = reason => result('invalid',reason);
const unknown = (reason,obligation) => result('blocked_unverified',reason,obligation);

/** Both arguments are bounded JSON BYTES containing synthetic assumptions only.
 * expectedBytes is an independently supplied TEST-driver expectation, not a trust root.
 * Matching labels express assumptions; they do NOT authenticate a source or prove freshness.
 */
export function assessSyntheticNativeEvidence(expectedBytes, evidenceBytes) {
  const expected = decodeRawJson(expectedBytes), decoded = decodeRawJson(evidenceBytes);
  if (!expected.valid || !decoded.valid) return invalid('EVIDENCE_JSON_INVALID');
  const c = expected.value, e = decoded.value;
  if (!checkpointValid(c)) return invalid('EXPECTED_CHECKPOINT_INVALID');
  if (!exact(e,['study','kind','mapping_reference','checkpoint','policy','sources','assertions'])
    || e.study !== STUDY || e.kind !== assumption || e.mapping_reference !== AUTH_REFERENCE
    || !checkpointValid(e.checkpoint)) return invalid('EVIDENCE_SHAPE_INVALID');
  if (!sameCheckpoint(c,e.checkpoint)) return unknown('CHECKPOINT_BINDING_MISMATCH');
  if (!exact(e.policy,['revision','applicability']) || !id(e.policy.revision) || !exact(e.policy.applicability,modes)
    || !modes.every(k => ['required','disabled','unknown'].includes(e.policy.applicability[k]))) return invalid('POLICY_SHAPE_INVALID');
  if (e.policy.revision !== c.observation.policy_revision) return unknown('POLICY_REVISION_MISMATCH');
  if (modes.some(k => e.policy.applicability[k] === 'unknown')) return unknown('POLICY_APPLICABILITY_UNKNOWN');
  const needed = [...new Set(OBLIGATIONS.flatMap(o => dependenciesFor(o,e.policy.applicability)))].sort();
  if (!exact(e.sources,needed)) return invalid('SOURCE_SET_INVALID');
  for (const source of needed) {
    const receipt = e.sources[source];
    if (!exact(receipt,['kind','status','checkpoint']) || receipt.kind !== assumption
      || !['complete','unknown','unavailable'].includes(receipt.status) || !checkpointValid(receipt.checkpoint)) return invalid('SOURCE_RECEIPT_INVALID');
    if (receipt.status !== 'complete') return unknown('SOURCE_UNAVAILABLE');
    if (!sameCheckpoint(c,receipt.checkpoint)) return unknown('SOURCE_CHECKPOINT_MISMATCH');
  }
  if (!exact(e.assertions,OBLIGATIONS.map(o => o.id))) return invalid('ASSERTION_SET_INVALID');
  for (const obligation of OBLIGATIONS) {
    const a = e.assertions[obligation.id], deps = dependenciesFor(obligation,e.policy.applicability);
    if (!exact(a,['state','dependencies']) || !['satisfied','rejected','unknown','not_applicable'].includes(a.state)
      || !Array.isArray(a.dependencies) || a.dependencies.length !== deps.length
      || new Set(a.dependencies).size !== deps.length || !deps.every(s => a.dependencies.includes(s))) return invalid('ASSERTION_SHAPE_INVALID');
    if (a.state === 'rejected') return result('blocked_denied','NATIVE_PREDICATE_REJECTED',obligation.id);
    const expectedState = obligation.conditional && e.policy.applicability[obligation.id] === 'disabled' ? 'not_applicable' : 'satisfied';
    if (a.state !== expectedState) return unknown('NATIVE_PREDICATE_UNVERIFIED',obligation.id);
  }
  return result('synthetic_requirements_satisfied','SYNTHETIC_ASSUMPTIONS_ONLY');
}
