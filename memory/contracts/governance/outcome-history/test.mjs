import test,{after} from 'node:test';
import assert from 'node:assert/strict';
import {CONTRACT,MAX_ATTEMPTS,ZERO,createOutcomeHistoryModel,auditOutcomeHistory,ModelFault} from './model.mjs';
import {CONFIG,F,id,create,fingerprint,permit,current,attempt,confirm,committed,aborted,fault,unchanged,aligned,
  referenceFrame,referenceDigest,reseal,invalid,exploreSchedules} from './fixtures.mjs';
let schedules;
const clone=structuredClone;
function mixed(){const m=create();committed(m,1);aborted(m,2);committed(m,3);return m;}

test('O01 genesis is a frozen bounded model, never an authorization or release',()=>{
  const m=create();aligned(m,0,0,0);assert.equal(m.snapshot().contract,CONTRACT);assert.equal(MAX_ATTEMPTS,8);
  assert(Object.isFrozen(m)&&Object.isFrozen(m.snapshot())&&Object.isFrozen(m.snapshot().control.attempts));
  assert.deepEqual(m.statistics(),{effect_attempts:0,effect_commits:0,execution_rollbacks:0,closed_attempts:0,control_terminal_commits:0});
  for(const absent of ['cancel','publish','release','restore','authenticate','executeSql','issueReceipt'])assert.equal(m[absent],undefined);
});
test('O02 committed local result remains pending until a separate control COMMIT',()=>{
  const m=create(),a=attempt(m),t=m.beginExecution(a.reservation,a.admission,id(201));
  assert.equal(m.snapshot().local.terminal_seq,0);assert.equal(m.statistics().effect_commits,0);
  assert.deepEqual(m.finishExecution(t,'COMMIT'),{model_only:true,decision:'COMMIT',authorization_granted:false});
  assert.equal(m.audit().model_alignment,'PENDING');assert.equal(m.snapshot().control.settled_seq,0);assert.equal(m.snapshot().local.terminal_seq,1);
  assert.equal(m.snapshot().control.attempts[0].state,'PENDING');confirm(m,a.reservation);aligned(m,1,1,0);
  assert.equal(m.statistics().effect_attempts,1);assert.equal(m.statistics().control_terminal_commits,1);
});
test('O03 fenced terminal is durable in the model, body-free and effect-free',()=>{
  const m=create(),a=attempt(m);assert.equal(m.advanceLocal(1).epoch,2);
  const row=m.closeLocal(a.reservation,current(m));assert.equal(row.state,'ABORTED_FENCED');assert.equal(row.execution_epoch,1);assert.equal(row.closed_epoch,2);
  assert.equal(row.effect_id,null);assert.equal(row.effect_version,null);assert.equal(m.statistics().effect_attempts,0);
  assert.equal(m.snapshot().control.settled_seq,0);assert.equal(m.audit().model_alignment,'PENDING');
  confirm(m,a.reservation);aligned(m,1,0,1);assert.equal(m.statistics().effect_commits,0);
  assert(!JSON.stringify(m.snapshot()).includes('receipt'));assert(!JSON.stringify(m.snapshot()).includes('body'));
});
test('O04 mixed outcomes occupy contiguous attempt sequence independently of effect count',()=>{
  const m=mixed();aligned(m,3,2,1);
  assert.deepEqual(m.snapshot().control.attempts.map(x=>[x.attempt_seq,x.state]),[[1,'COMMITTED'],[2,'ABORTED_FENCED'],[3,'COMMITTED']]);
  assert.deepEqual(m.snapshot().local.intents.map(x=>x.attempt_seq),[1,2,3]);assert.equal(m.statistics().effect_attempts,2);
  for(let i=1;i<3;i++)assert.equal(m.snapshot().control.attempts[i].previous_digest,m.snapshot().control.attempts[i-1].terminal_digest);
  assert.notEqual(m.snapshot().control.tail_digest,ZERO);
});
test('O05 absence timeout reported rollback and unknown delivery never settle a reservation',()=>{
  const m=create(),r=m.reserve(fingerprint(),permit(),id(101));
  for(const observation of ['TIMEOUT','ABSENT_SNAPSHOT','ROLLBACK_REPORTED','DELIVERY_UNKNOWN'])unchanged(m,()=>{
    assert.deepEqual(m.observe(observation),{model_only:true,disposition:'NO_SETTLEMENT_EVIDENCE',authorization_granted:false});
  });
  m.advanceLocal(1);unchanged(m,()=>fault('MODEL_INTEGRITY_ERROR',()=>m.closeLocal(r,current(m))));
  unchanged(m,()=>fault('MODEL_BUSY',()=>m.reserve(fingerprint(2),current(m),id(102))));assert.equal(m.snapshot().control.settled_seq,0);
});
test('O06 execution ROLLBACK alone is not a terminal closure or a reusable key',()=>{
  const m=create(),a=attempt(m),t=m.beginExecution(a.reservation,a.admission,id(201));m.finishExecution(t,'ROLLBACK');
  assert.equal(m.snapshot().local.intents[0].state,'PENDING');assert.equal(m.statistics().execution_rollbacks,1);
  unchanged(m,()=>fault('MODEL_NO_CLOSURE_EVIDENCE',()=>m.closeLocal(a.reservation,current(m))));
  unchanged(m,()=>fault('MODEL_NO_TERMINAL_PROOF',()=>m.beginReconciliation(a.reservation,current(m))));
  unchanged(m,()=>fault('MODEL_BUSY',()=>m.reserve(fingerprint(2),current(m),id(102))));assert.equal(m.statistics().effect_commits,0);
});
test('O07 old execution owns the abstract lock until COMMIT, then cannot be aborted',()=>{
  const m=create(),a=attempt(m),t=m.beginExecution(a.reservation,a.admission,id(201));
  assert.deepEqual(m.advanceLocal(1),{model_only:true,disposition:'WAIT',epoch:1});
  unchanged(m,()=>fault('MODEL_BUSY',()=>m.beginExecution(a.reservation,a.admission,id(202))));
  unchanged(m,()=>fault('MODEL_BUSY',()=>m.closeLocal(a.reservation,a.admission)));
  m.finishExecution(t,'COMMIT');assert.equal(m.advanceLocal(1).epoch,2);
  unchanged(m,()=>fault('MODEL_COMMITTED_MUST_RECONCILE',()=>m.closeLocal(a.reservation,current(m))));
  confirm(m,a.reservation);aligned(m,1,1,0);assert.equal(m.statistics().closed_attempts,0);
});
test('O08 old execution ROLLBACK releases the abstract lock before a fenced closure',()=>{
  const m=create(),a=attempt(m),t=m.beginExecution(a.reservation,a.admission,id(201));assert.equal(m.advanceLocal(1).disposition,'WAIT');
  m.finishExecution(t,'ROLLBACK');assert.equal(m.advanceLocal(1).epoch,2);m.closeLocal(a.reservation,current(m));
  unchanged(m,()=>fault('MODEL_HANDLE_REJECTED',()=>m.finishExecution(t,'COMMIT')));confirm(m,a.reservation);aligned(m,1,0,1);
  assert.equal(m.statistics().effect_attempts,1);assert.equal(m.statistics().effect_commits,0);
});
test('O09 committed fence rejects late old execution before even a modeled effect attempt',()=>{
  const m=create(),a=attempt(m);m.advanceLocal(1);
  unchanged(m,()=>fault('MODEL_ADMISSION_REJECTED',()=>m.beginExecution(a.reservation,a.admission,id(201))));
  unchanged(m,()=>fault('MODEL_ADMISSION_REJECTED',()=>m.beginExecution(a.reservation,current(m),id(201))));
  assert.equal(a.reservation.execution_epoch,1);assert.equal(m.statistics().effect_attempts,0);
  m.closeLocal(a.reservation,current(m));
  unchanged(m,()=>fault('MODEL_TERMINAL_ATTEMPT',()=>m.beginExecution(a.reservation,current(m),id(201))));
});
test('O10 every immutable original reservation field binds registration execution and closure',()=>{
  const m=create(),a=attempt(m);
  const patches={owner_id:id(40),actor_id:id(41),operation:'knowledge.revise',fingerprint_contract:'wrong',api_version:'0.2',key_version:'other',
    key_digest:'a'.repeat(64),request_digest:'b'.repeat(64),scope_id:id(42),history_id:id(43),local_target_id:id(44),control_target_id:id(45),
    generation:2,execution_epoch:2,attempt_seq:2,reservation_id:id(46),previous_digest:'c'.repeat(64)};
  for(const [field,value]of Object.entries(patches))unchanged(m,()=>{
    assert.throws(()=>m.beginExecution({...a.reservation,[field]:value},a.admission,id(201)),e=>e instanceof ModelFault);
    assert.throws(()=>m.register({...a.reservation,[field]:value},a.admission),e=>e instanceof ModelFault);
  });
  assert.equal(m.statistics().effect_attempts,0);
});
test('O11 context target history generation Actor and live side epoch must match',()=>{
  const m=create(),a=attempt(m);
  const patches={owner_id:id(40),actor_id:F.actor2,history_id:id(41),local_target_id:id(42),control_target_id:id(43),generation:2,local_epoch:2};
  for(const [field,value]of Object.entries(patches))unchanged(m,()=>fault('MODEL_ADMISSION_REJECTED',()=>m.beginExecution(a.reservation,{...a.admission,[field]:value},id(201))));
  unchanged(m,()=>fault('MODEL_ADMISSION_REJECTED',()=>m.reserve(fingerprint(2),permit({control_epoch:2}),id(102))));
  assert.equal(m.statistics().effect_attempts,0);
});
test('O12 the two live epochs are independent and old hosts do not upgrade themselves',()=>{
  const m=create(),old=permit();m.advanceControl(1);
  unchanged(m,()=>fault('MODEL_ADMISSION_REJECTED',()=>m.reserve(fingerprint(),old,id(101))));
  const partial=permit({control_epoch:2}),r=m.reserve(fingerprint(),partial,id(101));m.register(r,partial);m.advanceLocal(1);
  assert.deepEqual(m.snapshot().epochs,{local:2,control:2});assert.equal(r.execution_epoch,1);
  unchanged(m,()=>fault('MODEL_ADMISSION_REJECTED',()=>m.beginExecution(r,partial,id(201))));
  m.closeLocal(r,current(m));confirm(m,r);aligned(m,1,0,1);
  const other=create(),a=attempt(other);other.advanceLocal(1);other.closeLocal(a.reservation,current(other));
  confirm(other,a.reservation,'COMMIT',permit());aligned(other,1,0,1);assert.deepEqual(other.snapshot().epochs,{local:2,control:1});
});
test('O13 opaque model proofs cannot be cloned transplanted or used after release',()=>{
  const m=create(),a=attempt(m);m.advanceLocal(1);m.closeLocal(a.reservation,current(m));const p=m.beginReconciliation(a.reservation,current(m));
  unchanged(m,()=>fault('MODEL_HANDLE_REJECTED',()=>m.beginConfirmation({...p},current(m))));
  const other=create();unchanged(other,()=>fault('MODEL_HANDLE_REJECTED',()=>other.beginConfirmation(p,permit())));
  const c=m.beginConfirmation(p,current(m));m.finishConfirmation(c,'COMMIT');m.endReconciliation(p);
  unchanged(m,()=>fault('MODEL_HANDLE_REJECTED',()=>m.beginConfirmation(p,current(m))));
  unchanged(m,()=>fault('MODEL_HANDLE_REJECTED',()=>m.finishConfirmation({...c},'COMMIT')));aligned(m,1,0,1);
});
test('O14 a confirmation function handle is not COMMIT and local ownership cannot end early',()=>{
  const m=create(),a=attempt(m),t=m.beginExecution(a.reservation,a.admission,id(201));m.finishExecution(t,'COMMIT');
  const p=m.beginReconciliation(a.reservation,current(m)),c=m.beginConfirmation(p,current(m));
  assert.equal(m.snapshot().control.settled_seq,0);assert.equal(m.advanceLocal(1).disposition,'WAIT');assert.equal(m.advanceControl(1).disposition,'WAIT');
  unchanged(m,()=>fault('MODEL_BUSY',()=>m.endReconciliation(p)));
  m.finishConfirmation(c,'ROLLBACK');assert.equal(m.advanceLocal(1).disposition,'WAIT');m.endReconciliation(p);
  assert.equal(m.snapshot().control.settled_seq,0);confirm(m,a.reservation);aligned(m,1,1,0);
});
test('O15 ignoring a committed confirmation result does not undo it or repeat an effect',()=>{
  const m=create(),a=committed(m);const before=m.snapshot();
  // Ignore the already-COMMIT result, then retry with the same original reservation.
  confirm(m,a.reservation);assert.deepEqual(m.snapshot(),before);aligned(m,1,1,0);
  assert.equal(m.statistics().effect_attempts,1);assert.equal(m.statistics().control_terminal_commits,1);
  const r=m.reserve(fingerprint(),current(m),id(999));assert.deepEqual(r,a.reservation);
});
test('O16 aborted keys and committed keys remain bound forever within this bounded history',()=>{
  const m=create(),a=aborted(m);const stats=m.statistics();
  assert.deepEqual(m.reserve(fingerprint(),current(m),id(999)),a.reservation);
  unchanged(m,()=>fault('MODEL_TERMINAL_ATTEMPT',()=>m.beginExecution(a.reservation,current(m),id(201))));
  unchanged(m,()=>fault('MODEL_IDEMPOTENCY_CONFLICT',()=>m.reserve(fingerprint(1,{request_digest:'f'.repeat(64)}),current(m),id(888))));
  unchanged(m,()=>fault('MODEL_INTEGRITY_ERROR',()=>m.reserve(fingerprint(1,{key_version:'synthetic-v2'}),current(m),id(888))));
  assert.deepEqual(m.statistics(),stats);const b=committed(m,2);
  unchanged(m,()=>fault('MODEL_TERMINAL_ATTEMPT',()=>m.beginExecution(b.reservation,current(m),id(202))));aligned(m,2,1,1);
});
test('O17 control ROLLBACK preserves a local terminal and blocks another key until exact retry',()=>{
  const m=create(),a=attempt(m);m.advanceLocal(1);m.closeLocal(a.reservation,current(m));confirm(m,a.reservation,'ROLLBACK');
  assert.equal(m.snapshot().local.terminal_seq,1);assert.equal(m.snapshot().control.settled_seq,0);
  unchanged(m,()=>fault('MODEL_BUSY',()=>m.reserve(fingerprint(2),current(m),id(102))));
  for(const kind of ['TIMEOUT','ABSENT_SNAPSHOT','ROLLBACK_REPORTED','DELIVERY_UNKNOWN'])unchanged(m,()=>m.observe(kind));
  confirm(m,a.reservation);committed(m,2);aligned(m,2,1,1);
});
test('O18 exact data-property profiles reject getters unknown fields bodies and receipts',()=>{
  let getters=0;const getter=()=>{getters++;throw new Error('SYNTHETIC_GETTER_MUST_NOT_RUN');};
  for(const [base,key,fn]of [[{...CONFIG},'owner_id',createOutcomeHistoryModel],[fingerprint(),'request_digest',x=>create().reserve(x,permit(),id(101))],
    [permit(),'local_epoch',x=>create().reserve(fingerprint(),x,id(101))]]){
    Object.defineProperty(base,key,{get:getter,enumerable:true});fault('MODEL_INVALID_METADATA',()=>fn(base));
  }
  for(const field of ['body','receipt','receipt_deadline','request_id','authorization_granted'])fault('MODEL_INVALID_METADATA',()=>create().reserve({...fingerprint(),[field]:'synthetic-disallowed'},permit(),id(101)));
  const s=clone(create().snapshot());Object.defineProperty(s,'contract',{get:getter,enumerable:true});invalid(s);assert.equal(getters,0);
});
test('O19 constructor and actions synchronously capture scalar metadata and return frozen copies',()=>{
  const cfg={...CONFIG},m=createOutcomeHistoryModel(cfg);cfg.owner_id=id(90);
  const fp=fingerprint(),admission=permit(),r=m.reserve(fp,admission,id(101));fp.request_digest='f'.repeat(64);admission.local_epoch=4;
  assert.equal(m.snapshot().config.owner_id,F.owner);assert.notEqual(r.request_digest,fp.request_digest);assert.equal(r.execution_epoch,1);
  assert.throws(()=>{r.execution_epoch=2;},TypeError);assert.throws(()=>{m.snapshot().control.attempts.length=0;},TypeError);
  m.register(r,permit());const tx=m.beginExecution(r,permit(),id(201));assert(Object.isFrozen(tx));m.finishExecution(tx,'COMMIT');confirm(m,r);aligned(m,1,1,0);
});
test('O20 even rehashed histories reject sequence gaps duplicate keys IDs and missing local results',()=>{
  const good=mixed().snapshot();
  const edits=[s=>{for(const rs of [s.control.attempts,s.local.intents])rs.splice(1,1);},
    s=>{for(const rs of [s.control.attempts,s.local.intents])rs[1].key_digest=rs[0].key_digest;},
    s=>{for(const rs of [s.control.attempts,s.local.intents])rs[1].reservation_id=rs[0].reservation_id;},
    s=>{for(const rs of [s.control.attempts,s.local.intents])[rs[0],rs[1]]=[rs[1],rs[0]];},
    s=>{s.local.intents.pop();},
    s=>{for(const rs of [s.control.attempts,s.local.intents])rs[2].effect_id=rs[0].effect_id;}];
  for(const edit of edits){const s=clone(good);edit(s);invalid(reseal(s));}
  const wrongTail=clone(good);wrongTail.local.tail_digest=ZERO;invalid(wrongTail);
});
test('O21 independent typed framing binds outcome original tuple target and previous digest',()=>{
  const m=mixed(),s=m.snapshot();
  for(const row of s.local.intents){assert.equal(row.terminal_digest,referenceDigest(row));assert.equal(referenceFrame(row).split('\n').length,23);}
  const row=s.local.intents[0],expected=referenceDigest(row);
  for(const [field,value]of Object.entries({owner_id:id(90),actor_id:id(91),operation:'knowledge.revise',fingerprint_contract:'other',api_version:'0.2',key_version:'v2',
    key_digest:'a'.repeat(64),request_digest:'b'.repeat(64),scope_id:id(92),history_id:id(93),local_target_id:id(94),control_target_id:id(95),generation:2,
    execution_epoch:2,attempt_seq:2,reservation_id:id(96),previous_digest:'c'.repeat(64),state:'ABORTED_FENCED',effect_id:id(97),effect_version:2,closed_epoch:2})){
    assert.notEqual(referenceDigest({...row,[field]:value}),expected,field);
  }
});
test('O22 two aligned hash-valid old histories still do not prove currentness or permit release',()=>{
  const m=create(),genesis=m.snapshot();committed(m,1);const prefix=m.snapshot();aborted(m,2);committed(m,3);
  for(const old of [genesis,prefix,m.snapshot()]){const a=auditOutcomeHistory(old);assert.equal(a.valid,true);assert.equal(a.model_alignment,'ALIGNED');assert.equal(a.currentness_proven,false);assert.equal(a.authorization_granted,false);}
  const asymmetric=clone(m.snapshot());asymmetric.local=clone(prefix.local);invalid(asymmetric);
  const other=clone(prefix);other.control=clone(m.snapshot().control);invalid(other);
});
test('O23 an old terminal cannot confirm past a later unresolved control reservation',()=>{
  const m=create(),a=committed(m);m.reserve(fingerprint(2),current(m),id(102));
  const p=m.beginReconciliation(a.reservation,current(m));
  unchanged(m,()=>fault('MODEL_INTEGRITY_ERROR',()=>m.beginConfirmation(p,current(m))));m.endReconciliation(p);
  unchanged(m,()=>fault('MODEL_BUSY',()=>m.reserve(fingerprint(3),current(m),id(103))));assert.equal(m.snapshot().control.attempts[1].state,'PENDING');
});
test('O24 paired proof metadata must match, while self-relabeling is never authentication',()=>{
  const good=mixed().snapshot();
  for(const [field,value]of Object.entries({actor_id:id(80),operation:'knowledge.revise',key_version:'v2',key_digest:'a'.repeat(64),request_digest:'b'.repeat(64),
    scope_id:id(81),execution_epoch:2,reservation_id:id(82),local_target_id:id(83),generation:2})){
    const s=clone(good);s.local.intents[0][field]=value;invalid(reseal(s));
  }
  const relabeled=clone(good);relabeled.config.history_id=id(90);
  for(const rs of [relabeled.control.attempts,relabeled.local.intents])for(const r of rs)r.history_id=id(90);
  const a=auditOutcomeHistory(reseal(relabeled));assert.equal(a.valid,true);assert.equal(a.currentness_proven,false);assert.equal(a.authorization_granted,false);
});
test('O25 finite journal and safe-integer epoch bounds do not wrap reuse or silently truncate',()=>{
  const m=create();for(let i=1;i<=MAX_ATTEMPTS;i++)aborted(m,i);aligned(m,8,0,8);
  unchanged(m,()=>fault('MODEL_BOUND_EXCEEDED',()=>m.reserve(fingerprint(9),current(m),id(109))));
  assert.equal(m.reserve(fingerprint(),current(m),id(999)).attempt_seq,1);
  const maximum=Number.MAX_SAFE_INTEGER,edge=create({initial_local_epoch:maximum,initial_control_epoch:maximum,generation:maximum});
  unchanged(edge,()=>fault('MODEL_BOUND_EXCEEDED',()=>edge.advanceLocal(maximum)));
  unchanged(edge,()=>fault('MODEL_BOUND_EXCEEDED',()=>edge.advanceControl(maximum)));
  for(const value of [0,-0,-1,1.5,NaN,Infinity,maximum+1,'1',1n])fault('MODEL_INVALID_METADATA',()=>create().advanceLocal(value));
  const last=create({initial_local_epoch:maximum-1});assert.equal(last.advanceLocal(maximum-1).epoch,maximum);
  unchanged(last,()=>fault('MODEL_FENCE_CONFLICT',()=>last.advanceLocal(maximum-1)));
});
test('O26 Owner Actor operation and key digest form the namespace, not the version label',()=>{
  const m=create(),first=aborted(m),same=fingerprint();
  committed(m,2,{fp:fingerprint(1,{actor_id:F.actor2}),admission:current(m,F.actor2)});
  committed(m,3,{fp:fingerprint(1,{operation:'knowledge.revise'}),admission:current(m)});aligned(m,3,2,1);
  assert.deepEqual(m.reserve(same,current(m),id(999)),first.reservation);
  unchanged(m,()=>fault('MODEL_INTEGRITY_ERROR',()=>m.reserve({...same,key_version:'relabelled'},current(m),id(999))));
  const other=create({owner_id:id(50),history_id:id(51),local_target_id:id(52),control_target_id:id(53)});
  const a=attempt(other,1,{fp:fingerprint(1,{owner_id:id(50)}),admission:current(other)});assert.equal(a.reservation.attempt_seq,1);
  unchanged(other,()=>fault('MODEL_INVALID_METADATA',()=>other.register(first.reservation,current(other))));
});
test('O27 snapshot profiles reject sparse arrays accessors symbols prototypes and half outcomes',()=>{
  const good=mixed().snapshot();let getters=0;
  const sparse=clone(good);delete sparse.local.intents[1];invalid(sparse);
  const accessor=clone(good);Object.defineProperty(accessor.local.intents,'0',{get:()=>{getters++;throw new Error('PRIVATE_GETTER');},enumerable:true});invalid(accessor);assert.equal(getters,0);
  const decorated=clone(good);decorated.control.attempts[Symbol('synthetic')]=1;invalid(decorated);
  const prototype=clone(good);Object.setPrototypeOf(prototype.local,{});invalid(prototype);
  for(const patch of [{state:'CANCELLED'},{effect_id:null},{effect_version:2},{closed_epoch:1},{state:'ABORTED_FENCED',closed_epoch:2},
    {state:'PENDING'},{terminal_digest:'a'.repeat(64)}]){const s=clone(good);Object.assign(s.local.intents[0],patch);invalid(s);}
});
test('O28 invalid decisions and transaction handles reject without changing history or releasing locks',()=>{
  const m=create(),a=attempt(m),t=m.beginExecution(a.reservation,a.admission,id(201));
  unchanged(m,()=>fault('MODEL_INVALID_METADATA',()=>m.finishExecution(t,'FUNCTION_RETURNED')));
  assert.equal(m.advanceLocal(1).disposition,'WAIT');m.finishExecution(t,'COMMIT');
  unchanged(m,()=>fault('MODEL_HANDLE_REJECTED',()=>m.finishExecution(t,'ROLLBACK')));
  const p=m.beginReconciliation(a.reservation,current(m)),c=m.beginConfirmation(p,current(m));
  unchanged(m,()=>fault('MODEL_INVALID_METADATA',()=>m.finishConfirmation(c,'UNKNOWN')));
  unchanged(m,()=>fault('MODEL_HANDLE_REJECTED',()=>m.finishConfirmation(p,'COMMIT')));
  assert.equal(m.advanceControl(1).disposition,'WAIT');m.finishConfirmation(c,'COMMIT');m.endReconciliation(p);aligned(m,1,1,0);
});
test('O29 explicit finite two-attempt schedule enumeration preserves safety invariants',()=>{
  schedules=exploreSchedules();assert.equal(schedules.schedules,9216);assert.equal(schedules.aligned_final+schedules.pending_final,9216);
});
test('O30 an unregistered old reservation cannot acquire a retroactive execution or closure proof',()=>{
  const m=create(),r=m.reserve(fingerprint(),permit(),id(101));m.advanceLocal(1);
  unchanged(m,()=>fault('MODEL_ADMISSION_REJECTED',()=>m.register(r,current(m))));
  unchanged(m,()=>fault('MODEL_INTEGRITY_ERROR',()=>m.closeLocal(r,current(m))));
  unchanged(m,()=>fault('MODEL_INTEGRITY_ERROR',()=>m.beginReconciliation(r,current(m))));
  assert.equal(m.snapshot().local.intents.length,0);assert.equal(m.snapshot().control.settled_seq,0);assert.equal(m.audit().model_alignment,'PENDING');
  unchanged(m,()=>fault('MODEL_BUSY',()=>m.reserve(fingerprint(2),current(m),id(102))));
});
after(()=>{
  // Reporting must not mask a deliberate mutation's O29 assertion with an extra hook failure.
  console.log('PI119_MODEL '+JSON.stringify({kind:'offline_synchronous_in_memory_model_only',max_attempts:MAX_ATTEMPTS,
    enumeration:{attempts_at_most:2,per_attempt_action_permutations:24,execution_decisions:2,control_decisions:2,local_epoch_range:[1,3],...(schedules??{failed:true})},
    actual_postgres_methods:0,actual_cancellation_or_recovery:false,currentness_proven:false,authorization_granted:false}));
});
