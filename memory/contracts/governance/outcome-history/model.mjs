/** PI-1.19 ONLY: bounded, synchronous IN-MEMORY protocol model. No database, Auth, IO or cancel API.
 * Atomic actions, current original targets and cooperative Owner locks are MODEL ASSUMPTIONS,
 * not mechanisms implemented by this module. Object handles are not cross-process evidence.
 */
import {createHash} from 'node:crypto';

export const CONTRACT='alaxee.terminal-outcome-model:0.1';
export const CHAIN_CONTRACT='alaxee.terminal-outcome-chain:0.1';
export const MAX_ATTEMPTS=8;
export const ZERO='0'.repeat(64);
const MAX=Number.MAX_SAFE_INTEGER;
const configFields=['owner_id','history_id','local_target_id','control_target_id','generation','initial_local_epoch','initial_control_epoch'];
const identityFields=['owner_id','history_id','local_target_id','control_target_id','generation'];
const fingerprintFields=['owner_id','actor_id','operation','fingerprint_contract','api_version','key_version','key_digest','request_digest','scope_id'];
const baseFields=[...fingerprintFields,'history_id','local_target_id','control_target_id','generation','execution_epoch','attempt_seq','reservation_id','previous_digest'];
const resultFields=['state','effect_id','effect_version','closed_epoch','terminal_digest'];
const rowFields=[...baseFields,...resultFields];
const admissionFields=[...identityFields,'actor_id','local_epoch','control_epoch'];
const uuidPattern=/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const digestPattern=/^[0-9a-f]{64}$/;

export class ModelFault extends Error {
  constructor(code){super(code);this.name='OutcomeHistoryModelFault';this.code=code;}
}
const stop=code=>{throw new ModelFault(code);};
const requireModel=(condition,code='MODEL_INTEGRITY_ERROR')=>{if(!condition)stop(code);};
function record(value,fields){
  requireModel(value!==null&&typeof value==='object'&&!Array.isArray(value),'MODEL_INVALID_METADATA');
  const prototype=Object.getPrototypeOf(value);
  requireModel(prototype===Object.prototype||prototype===null,'MODEL_INVALID_METADATA');
  const keys=Reflect.ownKeys(value);
  requireModel(keys.length===fields.length&&keys.every(k=>typeof k==='string'&&fields.includes(k)),'MODEL_INVALID_METADATA');
  return Object.fromEntries(fields.map(k=>{
    const d=Object.getOwnPropertyDescriptor(value,k);
    requireModel(d&&Object.hasOwn(d,'value')&&d.enumerable,'MODEL_INVALID_METADATA');return[k,d.value];
  }));
}
const pick=(value,fields)=>Object.fromEntries(fields.map(k=>[k,value[k]]));
const equal=(a,b,fields)=>fields.every(k=>a[k]===b[k]);
const integer=(v,min=1,max=MAX)=>typeof v==='number'&&Number.isSafeInteger(v)&&!Object.is(v,-0)&&v>=min&&v<=max;
const uuid=v=>typeof v==='string'&&uuidPattern.test(v);
const digest=v=>typeof v==='string'&&digestPattern.test(v);
const lookup=r=>[r.owner_id,r.actor_id,r.operation,r.key_digest].join('/');
function immutable(value){
  const copy=structuredClone(value);
  function freeze(v){if(v&&typeof v==='object'){for(const x of Object.values(v))freeze(x);Object.freeze(v);}return v;}
  return freeze(copy);
}
function readConfig(value){
  const c=record(value,configFields);
  requireModel(['owner_id','history_id','local_target_id','control_target_id'].every(k=>uuid(c[k]))
    &&c.local_target_id!==c.control_target_id&&['generation','initial_local_epoch','initial_control_epoch'].every(k=>integer(c[k])),'MODEL_INVALID_METADATA');return c;
}
function readFingerprint(value){
  const f=record(value,fingerprintFields);
  requireModel(['owner_id','actor_id','scope_id'].every(k=>uuid(f[k]))&&['knowledge.propose','knowledge.revise'].includes(f.operation)
    &&f.fingerprint_contract==='alaxee.idempotency-fingerprint:0.1'&&f.api_version==='0.1'
    &&typeof f.key_version==='string'&&/^[a-z0-9][a-z0-9._-]{0,31}$/.test(f.key_version)
    &&digest(f.key_digest)&&digest(f.request_digest),'MODEL_INVALID_METADATA');return f;
}
function readBase(value,config){
  const r=record(value,baseFields);readFingerprint(pick(r,fingerprintFields));
  requireModel(equal(r,config,identityFields)&&integer(r.execution_epoch)&&integer(r.attempt_seq,1,MAX_ATTEMPTS)
    &&uuid(r.reservation_id)&&digest(r.previous_digest),'MODEL_INVALID_METADATA');return r;
}
// Fixed typed ASCII line framing, NOT JCS, a request fingerprint, signature or anti-rollback anchor.
function terminalDigest(row){
  const fields=[CHAIN_CONTRACT,...baseFields.map(k=>String(row[k])),row.state,row.effect_id??'none',
    row.effect_version===null?'none':String(row.effect_version),row.closed_epoch===null?'none':String(row.closed_epoch)];
  return createHash('sha256').update(fields.join('\n')+'\n','utf8').digest('hex');
}
function readRow(value,config){
  const r=record(value,rowFields);readBase(pick(r,baseFields),config);
  if(r.state==='PENDING')requireModel(resultFields.slice(1).every(k=>r[k]===null));
  else{
    requireModel(r.state==='COMMITTED'||r.state==='ABORTED_FENCED');
    if(r.state==='COMMITTED')requireModel(uuid(r.effect_id)&&r.effect_version===1&&r.closed_epoch===null);
    else requireModel(r.effect_id===null&&r.effect_version===null&&integer(r.closed_epoch)&&r.closed_epoch>r.execution_epoch);
    requireModel(digest(r.terminal_digest)&&r.terminal_digest===terminalDigest(r));
  }
  return r;
}
const pending=base=>({...base,state:'PENDING',effect_id:null,effect_version:null,closed_epoch:null,terminal_digest:null});
function terminal(base,state,effect_id=null,closed_epoch=null){
  const r={...pick(base,baseFields),state,effect_id,effect_version:effect_id===null?null:1,closed_epoch,terminal_digest:null};
  r.terminal_digest=terminalDigest(r);return r;
}
function rows(value,config){
  requireModel(Array.isArray(value)&&value.length<=MAX_ATTEMPTS,'MODEL_INVALID_METADATA');
  // No sparse arrays, index getters, custom properties or symbol decorations.
  requireModel(Reflect.ownKeys(value).length===value.length+1,'MODEL_INVALID_METADATA');
  return Array.from({length:value.length},(_,i)=>{
    const d=Object.getOwnPropertyDescriptor(value,String(i));
    requireModel(d&&Object.hasOwn(d,'value')&&d.enumerable,'MODEL_INVALID_METADATA');return readRow(d.value,config);
  });
}
function prefix(items,terminalSeq,tail){
  requireModel(integer(terminalSeq,0,MAX_ATTEMPTS)&&digest(tail));
  const keys=new Set(),reservations=new Set(),effects=new Set();let previous=ZERO,complete=0,pend=0;
  for(let i=0;i<items.length;i++){
    const r=items[i];
    requireModel(r.attempt_seq===i+1&&r.previous_digest===previous);
    requireModel(!keys.has(lookup(r))&&!reservations.has(r.reservation_id));keys.add(lookup(r));reservations.add(r.reservation_id);
    if(r.state==='PENDING'){pend++;requireModel(i===items.length-1);}
    else{
      requireModel(pend===0);complete++;previous=r.terminal_digest;
      if(r.effect_id!==null){requireModel(!effects.has(r.effect_id));effects.add(r.effect_id);}
    }
  }
  requireModel(complete===terminalSeq&&pend<=1&&tail===previous);return{complete,pend};
}

/** Structural comparison ONLY. Even an aligned, hash-valid old pair returns currentness_proven=false. */
export function auditOutcomeHistory(value){
  try{
    const s=record(value,['contract','config','epochs','control','local']);requireModel(s.contract===CONTRACT,'MODEL_INVALID_METADATA');
    const c=readConfig(s.config),e=record(s.epochs,['local','control']);
    requireModel(integer(e.local,c.initial_local_epoch)&&integer(e.control,c.initial_control_epoch),'MODEL_INVALID_METADATA');
    const h=record(s.control,['reserved_seq','settled_seq','tail_digest','attempts']),l=record(s.local,['terminal_seq','tail_digest','intents']);
    const control=rows(h.attempts,c),local=rows(l.intents,c);
    requireModel(integer(h.reserved_seq,0,MAX_ATTEMPTS)&&h.reserved_seq===control.length);
    const cp=prefix(control,h.settled_seq,h.tail_digest),lp=prefix(local,l.terminal_seq,l.tail_digest);
    requireModel(h.reserved_seq-h.settled_seq===cp.pend&&local.length<=control.length
      &&l.terminal_seq>=h.settled_seq&&l.terminal_seq<=h.settled_seq+cp.pend);
    for(let i=0;i<local.length;i++){
      const a=control[i],b=local[i];requireModel(equal(a,b,baseFields)&&b.execution_epoch<=e.local);
      if(b.state==='ABORTED_FENCED')requireModel(b.closed_epoch<=e.local);
      if(a.state!=='PENDING')requireModel(equal(a,b,resultFields));
    }
    requireModel(control.slice(local.length).every(r=>r.state==='PENDING'));
    const aligned=cp.pend===0&&lp.pend===0&&h.settled_seq===l.terminal_seq&&h.tail_digest===l.tail_digest;
    return immutable({valid:true,model_alignment:aligned?'ALIGNED':'PENDING',settled_seq:h.settled_seq,local_terminal_seq:l.terminal_seq,
      committed_effects:local.filter(r=>r.state==='COMMITTED').length,aborted_attempts:local.filter(r=>r.state==='ABORTED_FENCED').length,
      currentness_proven:false,authorization_granted:false});
  }catch(e){
    if(!(e instanceof ModelFault))return immutable({valid:false,code:'MODEL_INVALID_METADATA',currentness_proven:false,authorization_granted:false});
    return immutable({valid:false,code:e.code,currentness_proven:false,authorization_granted:false});
  }
}

/** A single Owner's bounded abstract history. NO import/restore, clock, networking, SQL or release API. */
export function createOutcomeHistoryModel(configuration){
  const config=readConfig(configuration),epochs={local:config.initial_local_epoch,control:config.initial_control_epoch};
  const control={reserved_seq:0,settled_seq:0,tail_digest:ZERO,attempts:[]},local={terminal_seq:0,tail_digest:ZERO,intents:[]};
  const executions=new WeakMap(),proofs=new WeakMap(),confirmations=new WeakMap();let localOwner=null,controlOwner=null;
  const statistics={effect_attempts:0,effect_commits:0,execution_rollbacks:0,closed_attempts:0,control_terminal_commits:0};
  const snapshot=()=>immutable({contract:CONTRACT,config,epochs,control,local});
  function admit(value,actor,side){
    const a=record(value,admissionFields);
    requireModel(equal(a,config,identityFields)&&a.actor_id===actor&&uuid(a.actor_id)
      &&integer(a.local_epoch)&&integer(a.control_epoch),'MODEL_ADMISSION_REJECTED');
    // Check only THIS side's live epoch. A captured peer epoch is not an atomic cross-target fence.
    requireModel(a[side+'_epoch']===epochs[side],'MODEL_ADMISSION_REJECTED');return a;
  }
  const freeLocal=()=>requireModel(localOwner===null,'MODEL_BUSY');
  const freeControl=()=>requireModel(controlOwner===null,'MODEL_BUSY');
  function original(value){
    const r=readBase(value,config),found=control.attempts.find(x=>x.attempt_seq===r.attempt_seq);
    requireModel(found&&equal(found,r,baseFields));return found;
  }
  function intent(r){const x=local.intents.find(x=>x.attempt_seq===r.attempt_seq);requireModel(x&&equal(x,r,baseFields));return x;}
  function nextLocal(r){requireModel(r.attempt_seq===local.terminal_seq+1&&r.previous_digest===local.tail_digest);}
  function saveLocal(row){
    nextLocal(row);local.intents[row.attempt_seq-1]=row;local.terminal_seq=row.attempt_seq;local.tail_digest=row.terminal_digest;
  }
  function handle(kind,map,value){const h=Object.freeze({model_handle:kind});map.set(h,value);return h;}
  function execution(h){const t=executions.get(h);requireModel(t&&localOwner===h,'MODEL_HANDLE_REJECTED');return t;}
  function proof(h){const p=proofs.get(h);requireModel(p&&localOwner===h,'MODEL_HANDLE_REJECTED');return p;}
  const decision=d=>requireModel(d==='COMMIT'||d==='ROLLBACK','MODEL_INVALID_METADATA');
  function reserve(fingerprint,admission,reservation_id){
    const f=readFingerprint(fingerprint),a=admit(admission,f.actor_id,'control');freeControl();
    requireModel(f.owner_id===config.owner_id&&uuid(reservation_id),'MODEL_INVALID_METADATA');
    const old=control.attempts.find(r=>lookup(r)===lookup(f));
    if(old){
      requireModel(old.request_digest===f.request_digest,'MODEL_IDEMPOTENCY_CONFLICT');
      requireModel(equal(old,f,fingerprintFields));return immutable(pick(old,baseFields));
    }
    requireModel(control.reserved_seq===control.settled_seq,'MODEL_BUSY');
    requireModel(control.reserved_seq<MAX_ATTEMPTS,'MODEL_BOUND_EXCEEDED');
    requireModel(!control.attempts.some(r=>r.reservation_id===reservation_id));
    const r=pending({...f,...pick(config,identityFields),execution_epoch:a.local_epoch,attempt_seq:control.reserved_seq+1,
      reservation_id,previous_digest:control.tail_digest});
    control.attempts.push(r);control.reserved_seq=r.attempt_seq;return immutable(pick(r,baseFields));
  }
  function register(value,admission){
    const r=original(value),a=admit(admission,r.actor_id,'local');freeLocal();
    const old=local.intents.find(x=>lookup(x)===lookup(r));
    if(old){requireModel(equal(old,r,baseFields));return immutable(old);}
    requireModel(a.local_epoch===r.execution_epoch,'MODEL_ADMISSION_REJECTED');
    requireModel(r.state==='PENDING');nextLocal(r);
    requireModel(!local.intents.some(x=>x.state==='PENDING'));
    local.intents.push(pending(pick(r,baseFields)));return immutable(local.intents.at(-1));
  }
  function beginExecution(value,admission,effect_id){
    const r=original(value),a=admit(admission,r.actor_id,'local');freeLocal();const x=intent(r);
    requireModel(x.state==='PENDING','MODEL_TERMINAL_ATTEMPT');
    requireModel(a.local_epoch===r.execution_epoch,'MODEL_ADMISSION_REJECTED');nextLocal(r);
    requireModel(uuid(effect_id)&&!local.intents.some(x=>x.effect_id===effect_id),'MODEL_INVALID_METADATA');
    statistics.effect_attempts++;
    const h=handle('EXECUTION',executions,{base:pick(r,baseFields),effect_id});localOwner=h;return h;
  }
  function finishExecution(h,d){
    const t=execution(h);decision(d);const x=intent(t.base);requireModel(x.state==='PENDING');
    if(d==='COMMIT'){saveLocal(terminal(t.base,'COMMITTED',t.effect_id));statistics.effect_commits++;}
    else statistics.execution_rollbacks++;
    executions.delete(h);localOwner=null;return immutable({model_only:true,decision:d,authorization_granted:false});
  }
  function advance(side,expected_epoch){
    requireModel(integer(expected_epoch),'MODEL_INVALID_METADATA');
    if((side==='local'?localOwner:controlOwner)!==null)return immutable({model_only:true,disposition:'WAIT',epoch:epochs[side]});
    requireModel(epochs[side]===expected_epoch,'MODEL_FENCE_CONFLICT');
    requireModel(expected_epoch<MAX,'MODEL_BOUND_EXCEEDED');epochs[side]=expected_epoch+1;
    return immutable({model_only:true,disposition:'ADVANCED',epoch:epochs[side]});
  }
  function closeLocal(value,admission){
    const r=original(value),a=admit(admission,r.actor_id,'local');freeLocal();const x=intent(r);
    if(x.state==='COMMITTED')stop('MODEL_COMMITTED_MUST_RECONCILE');
    if(x.state==='ABORTED_FENCED')return immutable(x);
    requireModel(a.local_epoch>r.execution_epoch,'MODEL_NO_CLOSURE_EVIDENCE');nextLocal(r);
    // ABSTRACT ATOMIC LOCAL COMMIT: a durable registered original intent, authoritative current
    // original target/prefix, Owner exclusion of prior transactions, and a later committed fence.
    // This is NOT a procedure that infers rollback from a query returning no row.
    const row=terminal(pick(r,baseFields),'ABORTED_FENCED',null,a.local_epoch);saveLocal(row);statistics.closed_attempts++;
    return immutable(row);
  }
  function beginReconciliation(value,admission){
    const r=original(value);admit(admission,r.actor_id,'local');freeLocal();const x=intent(r);
    requireModel(x.state!=='PENDING','MODEL_NO_TERMINAL_PROOF');
    requireModel(x.attempt_seq===local.terminal_seq&&x.terminal_digest===local.tail_digest);
    const h=handle('LOCAL_PROOF',proofs,{row:{...x}});localOwner=h;return h;
  }
  function beginConfirmation(h,admission){
    const p=proof(h),r=original(pick(p.row,baseFields));admit(admission,r.actor_id,'control');freeControl();
    requireModel(equal(intent(r),p.row,rowFields));
    requireModel(control.reserved_seq===r.attempt_seq);
    if(r.state==='PENDING')requireModel(control.settled_seq===r.attempt_seq-1);
    else requireModel(control.settled_seq===r.attempt_seq&&equal(r,p.row,resultFields));
    const c=handle('CONTROL_TRANSACTION',confirmations,{proof:h,row:{...p.row}});controlOwner=c;return c;
  }
  function finishConfirmation(h,d){
    const c=confirmations.get(h);requireModel(c&&controlOwner===h,'MODEL_HANDLE_REJECTED');decision(d);
    const p=proof(c.proof);requireModel(equal(p.row,c.row,rowFields));
    if(d==='COMMIT'){
      const old=control.attempts[c.row.attempt_seq-1];
      if(old.state==='PENDING')statistics.control_terminal_commits++;
      control.attempts[c.row.attempt_seq-1]={...c.row};control.settled_seq=c.row.attempt_seq;control.tail_digest=c.row.terminal_digest;
    }
    confirmations.delete(h);controlOwner=null;return immutable({model_only:true,decision:d,authorization_granted:false});
  }
  function endReconciliation(h){
    proof(h);requireModel(controlOwner===null,'MODEL_BUSY');proofs.delete(h);localOwner=null;
  }
  function observe(kind){
    requireModel(['TIMEOUT','ABSENT_SNAPSHOT','ROLLBACK_REPORTED','DELIVERY_UNKNOWN'].includes(kind),'MODEL_INVALID_METADATA');
    return immutable({model_only:true,disposition:'NO_SETTLEMENT_EVIDENCE',authorization_granted:false});
  }
  return Object.freeze({reserve,register,beginExecution,finishExecution,closeLocal,beginReconciliation,beginConfirmation,finishConfirmation,endReconciliation,
    advanceLocal:expected=>advance('local',expected),advanceControl:expected=>advance('control',expected),observe,snapshot,
    statistics:()=>immutable(statistics),audit:()=>auditOutcomeHistory(snapshot())});
}
