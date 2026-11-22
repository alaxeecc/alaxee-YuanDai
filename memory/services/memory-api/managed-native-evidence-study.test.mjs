/** Pure local necessary-evidence tests. No Auth, JWT, PG, HTTP, target data or authority. */
import test from 'node:test';
import assert from 'node:assert/strict';
import { assessSyntheticNativeEvidence as assess, STUDY, SEMANTICS, AUTH_REFERENCE, OBLIGATIONS } from './managed-native-evidence-study.mjs';

const bytes = v => new TextEncoder().encode(JSON.stringify(v));
const clone = v => structuredClone(v);
const conditional = ['timebox','inactivity','low_aal','mfa_consistency','single_session'];
const dependencies = {
  user_usable:['user'], user_unbanned:['user'], session_bound_current:['session'], session_non_oauth:['session'],
  session_not_after:['session'], timebox:['session','policy'], inactivity:['session','policy'],
  low_aal:['user','session','factors','policy'], mfa_consistency:['session','factors','policy'],
  single_session:['session','peer_sessions','policy'], revocation_mapping:['revocation','policy'],
};
const noAuthority = r => {
  for (const k of ['source_authority_established','reference_coverage_complete','authorization_granted','real_native_eligibility',
    'hosted_admission','operational_profile_added','strict_currentness_through_commit','duration_bound_proven']) assert.equal(r[k],false,k);
  assert.equal(r.study,STUDY); assert.equal(r.semantics,SEMANTICS); assert(Object.isFrozen(r)); return r;
};
const run = (c,e) => noAuthority(assess(bytes(c),bytes(e)));
function blocked(c,e,reason,disposition) {
  const r = run(c,e); assert.equal(r.synthetic_requirements_satisfied,false); assert.notEqual(r.disposition,'synthetic_requirements_satisfied');
  if (reason) assert.equal(r.reason,reason); if (disposition) assert.equal(r.disposition,disposition); return r;
}
function satisfied(c,e) {
  const r = run(c,e); assert.equal(r.synthetic_requirements_satisfied,true); assert.equal(r.reason,'SYNTHETIC_ASSUMPTIONS_ONLY'); return r;
}
function fixture(phase = 'final') {
  const c = { study:STUDY, semantics:SEMANTICS, kind:'synthetic_assumption', request_id:'study-request-1',
    checkpoint_id:'study-'+phase+'-1', phase, business_barrier_id:phase === 'final' ? 'study-business-1' : null,
    binding:{ issuer:'https://native-evidence.example.invalid/auth/v1', subject:'00000000-0000-4000-8000-000000000001',
      session_id:'00000000-0000-4000-8000-000000000002', generation:'00000000-0000-4000-8000-000000000003', credential_epoch:1 },
    observation:{ id:'study-observation-1', data_snapshot_id:'study-snapshot-1', policy_revision:'study-policy-1', evaluated_at:1794873600 } };
  const e = { study:STUDY, kind:'synthetic_assumption', mapping_reference:AUTH_REFERENCE, checkpoint:clone(c),
    policy:{ revision:c.observation.policy_revision, applicability:Object.fromEntries(conditional.map(k => [k,'required'])) },
    sources:Object.fromEntries(['user','session','factors','peer_sessions','policy','revocation'].map(k => [k,
      {kind:'synthetic_assumption',status:'complete',checkpoint:clone(c)}])),
    assertions:Object.fromEntries(Object.entries(dependencies).map(([k,deps]) => [k,{state:'satisfied',dependencies:clone(deps)}])) };
  return {c,e};
}
function disable(e, keys) {
  for (const k of keys) { e.policy.applicability[k] = 'disabled'; e.assertions[k] = {state:'not_applicable',dependencies:['policy']}; }
  const used = new Set(Object.values(e.assertions).flatMap(a => a.dependencies));
  for (const k of Object.keys(e.sources)) if (!used.has(k)) delete e.sources[k];
}

test('N01 scoped obligations and positive synthetic assumptions never establish authority', () => {
  assert.equal(OBLIGATIONS.length,11); assert(Object.isFrozen(OBLIGATIONS));
  assert.deepEqual(OBLIGATIONS.map(o => [o.id,[...o.dependencies],o.conditional]),
    Object.entries(dependencies).map(([k,v]) => [k,v,conditional.includes(k)]));
  assert(OBLIGATIONS.every(o => Object.isFrozen(o) && Object.isFrozen(o.dependencies)));
  const {c,e} = fixture(), before = JSON.stringify([c,e]); satisfied(c,e); assert.equal(JSON.stringify([c,e]),before);
  const entry = fixture('entry'); satisfied(entry.c,entry.e);
});

test('N02 bounded bytes reject invalid JSON UTF8 duplicate keys and hostile object entry points', () => {
  const {c,e} = fixture(); let touched = false;
  const bad = [undefined,null,'{}',{},[],new Uint8Array([0xff]),new TextEncoder().encode('{"x":1,"x":2}'),
    new TextEncoder().encode('{"n":9007199254740993}'),new Uint8Array(262145),new Uint8Array(new SharedArrayBuffer(8)),
    Object.defineProperty({},'toJSON',{get() { touched = true; throw Error('MUST_NOT_RUN'); }}),
    Object.defineProperty(new Uint8Array(),'byteLength',{get() { touched = true; throw Error('MUST_NOT_RUN'); }})];
  for (const v of bad) for (const [a,b] of [[v,bytes(e)],[bytes(c),v]]) {
    const r = noAuthority(assess(a,b)); assert.equal(r.synthetic_requirements_satisfied,false); assert.equal(r.disposition,'invalid');
  }
  assert.equal(touched,false);
});

test('N03 shapes are closed and asserted roles metadata scopes cannot confer eligibility', () => {
  for (const edit of [e => { e.authority = true; },e => { e.role = 'service_role'; },e => { e.app_metadata = {active:true}; },
    e => { e.scopes = ['memory.read']; },e => { delete e.kind; },e => { e.kind = 'live'; },
    e => { e.checkpoint.extra = true; },e => { e.policy.extra = true; },e => { e.assertions.extra = {state:'satisfied',dependencies:[]}; }]) {
    const {c,e} = fixture(); edit(e); blocked(c,e);
  }
  const {c,e} = fixture(); c.kind = 'live'; blocked(c,e,'EXPECTED_CHECKPOINT_INVALID');
});

test('N04 binding requires exact issuer subject session generation and registry epoch', () => {
  for (const [k,v] of [['issuer','https://other.example.invalid/auth/v1'],['subject','00000000-0000-4000-8000-000000000011'],
    ['session_id','00000000-0000-4000-8000-000000000012'],['generation','00000000-0000-4000-8000-000000000013'],['credential_epoch',2]]) {
    const {c,e} = fixture(); e.checkpoint.binding[k] = v; blocked(c,e,'CHECKPOINT_BINDING_MISMATCH');
  }
  for (const [k,v] of [['issuer','https://not-a-study.example.com/auth/v1'],['subject','bad'],['credential_epoch',0]]) {
    const {c,e} = fixture(); c.binding[k] = v; blocked(c,e,'EXPECTED_CHECKPOINT_INVALID');
  }
});

test('N05 final observations cannot reuse another request checkpoint entry phase or business barrier', () => {
  for (const edit of [x => { x.request_id = 'study-request-2'; },x => { x.checkpoint_id = 'study-final-2'; },
    x => { x.business_barrier_id = 'study-business-2'; },x => { x.phase = 'entry'; x.business_barrier_id = null; }]) {
    const {c,e} = fixture(); edit(e.checkpoint); blocked(c,e,'CHECKPOINT_BINDING_MISMATCH');
    const f = fixture(); edit(f.e.sources.user.checkpoint); blocked(f.c,f.e,'SOURCE_CHECKPOINT_MISMATCH');
  }
  const {c,e} = fixture(); c.business_barrier_id = null; blocked(c,e,'EXPECTED_CHECKPOINT_INVALID');
});

test('N06 all dependency receipts bind the same modeled observation snapshot policy and evaluation time', () => {
  const changes = [['id','study-observation-2'],['data_snapshot_id','study-snapshot-2'],['policy_revision','study-policy-2'],['evaluated_at',1794873601]];
  for (const [k,v] of changes) {
    const {c,e} = fixture(); e.checkpoint.observation[k] = v; blocked(c,e,'CHECKPOINT_BINDING_MISMATCH');
    for (const source of ['user','session','factors','peer_sessions','policy','revocation']) {
      const f = fixture(); f.e.sources[source].checkpoint.observation[k] = v; blocked(f.c,f.e,'SOURCE_CHECKPOINT_MISMATCH');
    }
  }
  const {c,e} = fixture(); e.policy.revision = 'study-policy-2'; blocked(c,e,'POLICY_REVISION_MISMATCH');
});

test('N07 every known obligation remains mandatory and missing unknown rejected or unjustified NA blocks', () => {
  for (const key of Object.keys(dependencies)) {
    const missing = fixture(); delete missing.e.assertions[key]; blocked(missing.c,missing.e,'ASSERTION_SET_INVALID');
    for (const state of ['unknown','not_applicable','rejected']) {
      const {c,e} = fixture(); e.assertions[key].state = state;
      const r = blocked(c,e,state === 'rejected' ? 'NATIVE_PREDICATE_REJECTED' : 'NATIVE_PREDICATE_UNVERIFIED',
        state === 'rejected' ? 'blocked_denied' : 'blocked_unverified'); assert.equal(r.obligation,key);
    }
  }
});

test('N08 unavailable evidence and console health claims metadata or cached receipts cannot stand in for native authority', () => {
  for (const source of ['user','session','factors','peer_sessions','policy','revocation']) {
    for (const status of ['unknown','unavailable']) { const {c,e} = fixture(); e.sources[source].status = status; blocked(c,e,'SOURCE_UNAVAILABLE'); }
    for (const kind of ['jwt_claims','console_display','auth_health','cached_entry','metadata','trusted_because_client_says_so']) {
      const {c,e} = fixture(); e.sources[source].kind = kind; blocked(c,e,'SOURCE_RECEIPT_INVALID');
    }
    const {c,e} = fixture(); delete e.sources[source]; blocked(c,e,'SOURCE_SET_INVALID');
  }
});

test('N09 incomplete duplicate swapped or invented dependency closure never silently drops a source', () => {
  for (const key of Object.keys(dependencies)) for (const edit of [a => { a.dependencies = []; },
    a => { a.dependencies.push(a.dependencies[0]); },a => { a.dependencies[0] = 'invented'; },a => { a.extra = true; }]) {
    const {c,e} = fixture(); edit(e.assertions[key]); blocked(c,e,'ASSERTION_SHAPE_INVALID');
  }
  const {c,e} = fixture(); e.sources.extra = clone(e.sources.user); blocked(c,e,'SOURCE_SET_INVALID');
});

test('N10 disabled policies require explicit correlated policy evidence and cannot disable unconditional obligations', () => {
  const {c,e} = fixture(); disable(e,conditional); satisfied(c,e);
  assert.deepEqual(Object.keys(e.sources).sort(),['policy','revocation','session','user']); // No unnecessary factors/peers read in this hypothetical disabled case.
  delete e.sources.policy; blocked(c,e,'SOURCE_SET_INVALID');
  for (const key of ['user_usable','user_unbanned','session_bound_current','session_non_oauth','session_not_after','revocation_mapping']) {
    const f = fixture(); f.e.policy.applicability[key] = 'disabled'; blocked(f.c,f.e,'POLICY_SHAPE_INVALID');
  }
  for (const key of conditional) {
    const f = fixture(); f.e.policy.applicability[key] = 'unknown'; blocked(f.c,f.e,'POLICY_APPLICABILITY_UNKNOWN');
    const g = fixture(); g.e.assertions[key] = {state:'not_applicable',dependencies:['policy']}; blocked(g.c,g.e);
  }
});

test('N11 positive entry assumptions cannot conceal revocation or missing evidence after business waiting', () => {
  const entry = fixture('entry'); satisfied(entry.c,entry.e);
  const final = fixture(); blocked(final.c,entry.e,'CHECKPOINT_BINDING_MISMATCH');
  for (const key of ['user_unbanned','session_bound_current','session_not_after','timebox','mfa_consistency','single_session']) {
    const {c,e} = fixture(); e.assertions[key].state = 'rejected'; blocked(c,e,'NATIVE_PREDICATE_REJECTED','blocked_denied');
  }
  const {c,e} = fixture(); e.sources.policy.status = 'unavailable'; blocked(c,e,'SOURCE_UNAVAILABLE');
});

test('N12 identical labels remain replayable SYNTHETIC assumptions not fresh authority or a COMMIT guarantee', () => {
  const {c,e} = fixture(), first = satisfied(c,e); assert.deepEqual(satisfied(c,e),first);
  // This pure checker has no nonce consumption, trusted clock or live read; do not claim otherwise.
  c.checkpoint_id = 'study-final-2'; blocked(c,e,'CHECKPOINT_BINDING_MISMATCH');
  assert.equal(first.strict_currentness_through_commit,false); assert.equal(first.duration_bound_proven,false);
  assert.equal(first.source_authority_established,false); assert.equal(first.reference_coverage_complete,false);
});

test('N13 partial active-expiry projections and absence of client_id do not prove non-OAuth or full native eligibility', () => {
  const {c,e} = fixture(); blocked(c,{active:true,expires_at:1794873900});
  e.assertions.session_non_oauth.state = 'unknown'; blocked(c,e,'NATIVE_PREDICATE_UNVERIFIED');
  e.assertions.session_non_oauth.state = 'rejected'; blocked(c,e,'NATIVE_PREDICATE_REJECTED');
  const f = fixture(); f.e.mapping_reference = '0'.repeat(40); blocked(f.c,f.e,'EVIDENCE_SHAPE_INVALID');
  const g = fixture(); g.e.assertions.revocation_mapping.state = 'unknown'; blocked(g.c,g.e,'NATIVE_PREDICATE_UNVERIFIED');
});

test('N14 assessment is deterministic immutable non-publishing and never echoes identifiers or rejected input', () => {
  const {c,e} = fixture(), before = JSON.stringify([c,e]); const r = satisfied(c,e);
  assert.equal(JSON.stringify([c,e]),before); assert.deepEqual(satisfied(c,e),r);
  assert.throws(() => { r.authorization_granted = true; },TypeError);
  e.unexpected_payload = 'DO_NOT_ECHO_PRIVATE_INPUT'; const failed = blocked(c,e);
  const out = JSON.stringify([r,failed]); assert(!out.includes('DO_NOT_ECHO_PRIVATE_INPUT'));
  assert(!out.includes(c.binding.subject)); assert(!out.includes(c.binding.issuer)); assert(!out.includes('accessToken'));
  for (const forbidden of ['allow','credentials','binding','checkpoint','retry','recover','publish']) assert(!Object.hasOwn(r,forbidden));
});
