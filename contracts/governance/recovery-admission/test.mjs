import test,{after} from 'node:test';
import assert from 'node:assert/strict';
import {CONTRACT,MAX_REVISIONS,createRecoveryAuthorityModel,createRecoveryAdmissionModel} from './model.mjs';
import {create,committed,aborted,attempt,reseal,F,CONFIG,id,clone,safe,blocked,prepared,met,fault,setup,histories,valid,unchanged,exploreAdmissionSchedules} from './fixtures.mjs';
let enumeration;

test('A01 every fresh authority starts unverified and every output forbids real service',()=>{
  const {authority,gate,snapshot}=setup(undefined,{establish:false});assert.equal(CONTRACT,'alaxee.recovery-admission-model:0.1');assert.equal(MAX_REVISIONS,16);
  blocked(gate.prepare(snapshot),'MODEL_UNVERIFIED');safe(authority.inspect());assert.equal(authority.inspect().revision,0);
  assert(Object.isFrozen(authority)&&Object.isFrozen(gate)&&Object.isFrozen(authority.reader));
  for(const name of ['clear','resume','restore','cancel','execute','publish','settlePending','authenticate','issueReceipt']){assert.equal(authority[name],undefined);assert.equal(gate[name],undefined);}
});
test('A02 an explicit synthetic premise enables only a one use model check never permission',()=>{
  const {authority,gate,snapshot}=setup();const ticket=prepared(gate.prepare(snapshot));met(gate.finish(ticket,snapshot));blocked(gate.finish(ticket,snapshot),'MODEL_TICKET_REJECTED');
  assert.equal(authority.inspect().phase,'CLEAN');assert.equal(authority.inspect().revision,1);
});
test('A03 malformed bootstrap metadata cannot establish a clean authority',()=>{
  const s=create().snapshot();for(const bad of [null,{},[],{...s,contract:'invented'}, {...s,current:true}])fault('MODEL_INVALID_HISTORY',()=>createRecoveryAuthorityModel(bad));
  const {authority}=setup();unchanged(authority,()=>fault('MODEL_BOOTSTRAP_REJECTED',()=>authority.establishSyntheticPremise()));
});
test('A04 internally valid matching old genesis cannot override a later independent model checkpoint',()=>{
  const h=histories(),{authority,gate}=setup(h.zero);authority.advanceCheckpoint(h.one);valid(h.zero);blocked(gate.prepare(h.zero),'MODEL_CHECKPOINT_MISMATCH');
  met(gate.finish(prepared(gate.prepare(h.one)),h.one));
});
test('A05 two matching old complete prefixes are not proof of the latest head',()=>{
  const h=histories(),{gate}=setup(h.three);for(const old of [h.zero,h.one,h.two]){valid(old);blocked(gate.prepare(old),'MODEL_CHECKPOINT_MISMATCH');}
});
test('A06 Owner history targets generation and initial epoch bindings cannot be relabeled',()=>{
  const {snapshot,gate,authority}=setup();for(const [k,v]of [['owner_id',id(91)],['history_id',id(92)],['local_target_id',id(93)],['control_target_id',id(94)],['generation',2],['initial_local_epoch',2],['initial_control_epoch',2]]){
    const s=clone(snapshot);s.config[k]=v;if(k==='initial_local_epoch')s.epochs.local=2;if(k==='initial_control_epoch')s.epochs.control=2;
    valid(s);blocked(gate.prepare(s),'MODEL_CHECKPOINT_MISMATCH');unchanged(authority,()=>fault('MODEL_BINDING_CHANGED',()=>authority.advanceCheckpoint(s)));
  }
});
test('A07 strict captured histories reject getters sparse arrays extra fields and invalid chains',()=>{
  const h=histories(),{gate}=setup(h.one);let called=0;const getter={...h.one};Object.defineProperty(getter,'local',{enumerable:true,get(){called++;throw Error('must not execute');}});
  const sparse=clone(h.one);delete sparse.local.intents[0];const bad=clone(h.one);bad.local.intents[0].request_digest='a'.repeat(64);
  for(const value of [getter,sparse,bad,{...h.one,body:'not permitted'},Object.assign(Object.create({}),h.one)])blocked(gate.prepare(value));
  assert.equal(called,0);assert.equal(gate.prepare(h.one).model_gate,'PREPARED');
});
test('A08 any unresolved pending blocks admission without changing its key or sequence',()=>{
  const m=create(),base=m.snapshot(),{gate,authority}=setup(base);attempt(m);const snapshot=m.snapshot(),stats=m.statistics();valid(snapshot);
  blocked(gate.prepare(snapshot),'MODEL_PENDING');assert.deepEqual(m.snapshot(),snapshot);assert.deepEqual(m.statistics(),stats);
  fault('MODEL_PENDING',()=>createRecoveryAuthorityModel(snapshot));unchanged(authority,()=>fault('MODEL_PENDING',()=>authority.advanceCheckpoint(snapshot)));
});
test('A09 unavailable authority blocks all new gates and does not turn absence into clean',()=>{
  const {authority,snapshot}=setup();authority.setAvailable(false);
  for(let i=0;i<3;i++)blocked(createRecoveryAdmissionModel(authority.reader).prepare(snapshot),'MODEL_AUTHORITY_UNAVAILABLE');
  assert.equal(authority.inspect().phase,'CLEAN');
});
test('A10 pre entry in flight state survives model instance reconstruction',()=>{
  const {authority,gate,snapshot}=setup();const ticket=prepared(gate.prepare(snapshot));authority.beginInFlight();
  blocked(gate.finish(ticket,snapshot),'MODEL_IN_FLIGHT');blocked(createRecoveryAdmissionModel(authority.reader).prepare(snapshot),'MODEL_IN_FLIGHT');
  unchanged(authority,()=>fault('MODEL_IN_FLIGHT',()=>authority.advanceCheckpoint(snapshot)));
});
test('A11 quarantine cannot clear through restart timeout old signature free lock absence or a new stamp',()=>{
  const {authority,snapshot}=setup();authority.beginInFlight();authority.quarantine();
  for(const event of ['TIMEOUT','LOCK_FREE','OLD_SIGNATURE','ABSENT_RECORD','PID_REUSED','NEW_STAMP','ROLLBACK_REPORTED']){
    unchanged(authority,()=>blocked(authority.observe(event),'MODEL_NO_CONTINUITY_EVIDENCE'));
    blocked(createRecoveryAdmissionModel(authority.reader).prepare(snapshot),'MODEL_QUARANTINED');
  }
  authority.setAvailable(false);authority.setAvailable(true);blocked(createRecoveryAdmissionModel(authority.reader).prepare(snapshot),'MODEL_QUARANTINED');
  unchanged(authority,()=>fault('MODEL_BOOTSTRAP_REJECTED',()=>authority.establishSyntheticPremise()));
});
test('A12 lost continuity is terminal and a replacement empty authority is not automatically trusted',()=>{
  const {authority,gate,snapshot}=setup();authority.loseContinuity();blocked(gate.prepare(snapshot),'MODEL_LOST');
  blocked(createRecoveryAdmissionModel(authority.reader).prepare(snapshot),'MODEL_LOST');unchanged(authority,()=>fault('MODEL_BOOTSTRAP_REJECTED',()=>authority.establishSyntheticPremise()));
  const replacement=createRecoveryAuthorityModel(snapshot);blocked(createRecoveryAdmissionModel(replacement.reader).prepare(snapshot),'MODEL_UNVERIFIED');
});
test('A13 JSON copied readers and caller freshness or signature claims are not authority capabilities',()=>{
  const {authority}=setup();for(const value of [null,{},clone(authority.reader),{...authority.reader,current:true},{current:true,signature:'valid',nonce:'fresh'}])fault('MODEL_AUTHORITY_HANDLE_REQUIRED',()=>createRecoveryAdmissionModel(value));
});
test('A14 availability loss then return invalidates an old check even with the same history',()=>{
  const {authority,gate,snapshot}=setup();const ticket=prepared(gate.prepare(snapshot));authority.setAvailable(false);authority.setAvailable(true);
  blocked(gate.finish(ticket,snapshot),'MODEL_STALE_CHECK');met(gate.finish(prepared(gate.prepare(snapshot)),snapshot));
});
test('A15 authority head advancement between prepare and finish invalidates the old check',()=>{
  const h=histories(),{authority,gate}=setup(h.zero);const ticket=prepared(gate.prepare(h.zero));authority.advanceCheckpoint(h.one);
  blocked(gate.finish(ticket,h.zero),'MODEL_STALE_CHECK');met(gate.finish(prepared(gate.prepare(h.one)),h.one));
});
test('A16 the final candidate must be captured and checked again rather than trusting prepare',()=>{
  const h=histories(),{gate}=setup(h.one);const ticket=prepared(gate.prepare(h.one));blocked(gate.finish(ticket,h.zero),'MODEL_CHECKPOINT_MISMATCH');
  const other=prepared(gate.prepare(h.one));blocked(gate.finish(other,{...h.one,current:true}),'MODEL_INVALID_HISTORY');
});
test('A17 check tickets are bound to a single instance and cannot be forged copied or replayed',()=>{
  const {authority,gate,snapshot}=setup(),ticket=prepared(gate.prepare(snapshot)),other=createRecoveryAdmissionModel(authority.reader);
  for(const fake of [null,{},clone(ticket)])blocked(gate.finish(fake,snapshot),'MODEL_TICKET_REJECTED');
  blocked(other.finish(ticket,snapshot),'MODEL_TICKET_REJECTED');met(gate.finish(ticket,snapshot));blocked(gate.finish(ticket,snapshot),'MODEL_TICKET_REJECTED');
});
test('A18 a failed final use consumes the original check instead of making it reusable',()=>{
  const h=histories(),{gate}=setup(h.one);const ticket=prepared(gate.prepare(h.one));blocked(gate.finish(ticket,h.zero));blocked(gate.finish(ticket,h.one),'MODEL_TICKET_REJECTED');
});
test('A19 a modeled authority cannot roll a complete checkpoint back or truncate used keys',()=>{
  const h=histories(),{authority}=setup(h.two),stale=clone(h.one);stale.epochs=clone(h.two.epochs);valid(stale);
  // Preserve current epoch labels so this case reaches the sequence/prefix gate, not the earlier epoch guard.
  unchanged(authority,()=>fault('MODEL_ROLLBACK_OR_FORK',()=>authority.advanceCheckpoint(stale)));
  assert.equal(h.one.control.attempts[0].key_digest,h.two.control.attempts[0].key_digest);
});
test('A20 a fully rehashed fork is still rejected against the retained complete prefix',()=>{
  const h=histories(),fork=clone(h.one);fork.control.attempts[0].request_digest='b'.repeat(64);fork.local.intents[0].request_digest='b'.repeat(64);valid(reseal(fork));
  const {authority}=setup(h.one);unchanged(authority,()=>fault('MODEL_ROLLBACK_OR_FORK',()=>authority.advanceCheckpoint(fork)));
});
test('A21 epoch rollback is rejected and a valid epoch advance invalidates an old check',()=>{
  const m=create();m.advanceLocal(1);m.advanceControl(1);const current=m.snapshot(),{authority,gate}=setup(current),ticket=prepared(gate.prepare(current)),lower=clone(current);lower.epochs.local=1;
  valid(lower);unchanged(authority,()=>fault('MODEL_EPOCH_ROLLBACK',()=>authority.advanceCheckpoint(lower)));
  m.advanceLocal(2);authority.advanceCheckpoint(m.snapshot());blocked(gate.finish(ticket,current),'MODEL_STALE_CHECK');
});
test('A22 the finite revision bound never wraps resets or partially changes state',()=>{
  const {authority}=setup();for(let revision=2;revision<=MAX_REVISIONS;revision++){
    authority.setAvailable(!authority.inspect().available);assert.equal(authority.inspect().revision,revision,'REVISION_MUST_ADVANCE');
  }
  unchanged(authority,()=>fault('MODEL_BOUND_EXCEEDED',()=>authority.setAvailable(!authority.inspect().available)));
  unchanged(authority,()=>fault('MODEL_BOUND_EXCEEDED',()=>authority.loseContinuity()));
});
test('A23 bootstrap and check inputs are captured and neither histories nor effect counters are modified',()=>{
  const m=create();committed(m,1);const original=m.snapshot(),stats=m.statistics(),input=clone(original),{authority,gate}=setup(input);
  input.control.attempts.length=0;input.control.reserved_seq=0;const candidate=clone(original),ticket=prepared(gate.prepare(candidate));candidate.local.intents[0].key_digest='c'.repeat(64);
  blocked(gate.finish(ticket,candidate));met(gate.finish(prepared(gate.prepare(original)),original));
  assert.deepEqual(m.snapshot(),original);assert.deepEqual(m.statistics(),stats);assert(Object.isFrozen(authority.inspect()));
});
test('A24 another modeled Owner is independent of a quarantined authority',()=>{
  const a=setup();a.authority.quarantine();const m=create({owner_id:id(71)}),b=setup(m.snapshot());met(b.gate.finish(prepared(b.gate.prepare(b.snapshot)),b.snapshot));blocked(a.gate.prepare(a.snapshot),'MODEL_QUARANTINED');
});
test('A25 diagnostics contain no history IDs digests receipts exception text or actual success claims',()=>{
  const {authority,gate,snapshot}=setup();const outs=[authority.inspect(),gate.prepare(snapshot),gate.finish({},snapshot),gate.prepare({body:'private-marker-do-not-echo'})];
  for(const out of outs){safe(out);assert(Object.isFrozen(out));const text=JSON.stringify(out);for(const value of [F.owner,F.history,'private-marker-do-not-echo','key_digest','request_digest','receipt','stack','effect_id'])assert(!text.includes(value),'DIAGNOSTIC_LEAK');}
});
test('A26 arity invalid metadata no change and illegal transitions fail without partial updates',()=>{
  const {authority,gate,snapshot}=setup();for(const args of [[],[snapshot,{}]])blocked(gate.prepare(...args),'MODEL_INVALID_METADATA');
  const ticket=prepared(gate.prepare(snapshot));blocked(gate.finish(ticket,snapshot,{current:true}),'MODEL_INVALID_METADATA');met(gate.finish(ticket,snapshot));
  unchanged(authority,()=>fault('MODEL_NO_CHANGE',()=>authority.advanceCheckpoint(snapshot)));
  unchanged(authority,()=>fault('MODEL_INVALID_METADATA',()=>authority.setAvailable('true')));
  unchanged(authority,()=>fault('MODEL_INVALID_METADATA',()=>authority.beginInFlight('caller claim')));
  authority.quarantine();unchanged(authority,()=>fault('MODEL_TRANSITION_REJECTED',()=>authority.quarantine()));
});
test('A27 bounded schedule enumeration agrees with an independent decision oracle',()=>{
  enumeration=exploreAdmissionSchedules();assert.equal(enumeration.schedules,120);assert.equal(enumeration.prepared+enumeration.blocked_prepare,120);assert.equal(enumeration.met+enumeration.blocked_finish,120);
});
test('A28 a lying replacement synthetic premise demonstrates the missing real authority not safe recovery',()=>{
  const h=histories(),latest=setup(h.three);blocked(latest.gate.prepare(h.zero),'MODEL_CHECKPOINT_MISMATCH');
  // A privileged test scheduler can assume an obsolete root. The model cannot authenticate its truth.
  const fabricated=setup(h.zero);met(fabricated.gate.finish(prepared(fabricated.gate.prepare(h.zero)),h.zero));
  safe(fabricated.authority.inspect());assert.equal(fabricated.authority.inspect().currentness_proven,false);
});
after(()=>console.log('PI123_MODEL '+JSON.stringify({kind:'offline_recovery_admission_reference_model_only',max_revisions:MAX_REVISIONS,
  actual_postgres_methods:0,actual_process_restart:false,actual_durable_quarantine:false,actual_recovery:false,currentness_proven:false,authorization_granted:false,service_allowed:false,enumeration:enumeration??null})));
