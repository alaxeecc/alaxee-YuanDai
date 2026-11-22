/** Public SYNTHETIC model labels only. Digests here are shaped SHA-256 fixtures, NOT HMAC/Auth proof. */
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {createOutcomeHistoryModel,ModelFault,auditOutcomeHistory} from './model.mjs';
export const id=n=>'00000000-0000-4000-8000-'+String(n).padStart(12,'0');
export const F=Object.freeze({owner:id(1),actor:id(2),actor2:id(3),history:id(4),local:id(5),control:id(6),scope:id(7)});
export const CONFIG=Object.freeze({owner_id:F.owner,history_id:F.history,local_target_id:F.local,control_target_id:F.control,
  generation:1,initial_local_epoch:1,initial_control_epoch:1});
export const create=(patch={})=>createOutcomeHistoryModel({...CONFIG,...patch});
const hash=s=>createHash('sha256').update(s,'utf8').digest('hex');
export const fingerprint=(n=1,patch={})=>({owner_id:F.owner,actor_id:F.actor,operation:'knowledge.propose',
  fingerprint_contract:'alaxee.idempotency-fingerprint:0.1',api_version:'0.1',key_version:'synthetic-v1',
  key_digest:hash('PI119 shaped lookup '+n),request_digest:hash('PI119 shaped request '+n),scope_id:F.scope,...patch});
export const permit=(patch={})=>({owner_id:F.owner,history_id:F.history,local_target_id:F.local,control_target_id:F.control,
  generation:1,actor_id:F.actor,local_epoch:1,control_epoch:1,...patch});
// Privileged SYNTHETIC scheduler. Original execution always keeps the separately captured permit.
// This helper is NOT a production issuer or permission for an old host to auto-upgrade epochs.
export function current(m,actor=F.actor){
  const s=m.snapshot(),{owner_id,history_id,local_target_id,control_target_id,generation}=s.config;
  return{owner_id,history_id,local_target_id,control_target_id,generation,actor_id:actor,local_epoch:s.epochs.local,control_epoch:s.epochs.control};
}
export function attempt(m,n=1,{fp=fingerprint(n),admission=current(m,fp.actor_id)}={}){
  const reservation=m.reserve(fp,admission,id(100+n));m.register(reservation,admission);return{reservation,admission};
}
export function confirm(m,r,decision='COMMIT',admission=current(m,r.actor_id)){
  const p=m.beginReconciliation(r,current(m,r.actor_id)),c=m.beginConfirmation(p,admission);
  const out=m.finishConfirmation(c,decision);m.endReconciliation(p);return out;
}
export function committed(m,n=1,options){const a=attempt(m,n,options),t=m.beginExecution(a.reservation,a.admission,id(200+n));m.finishExecution(t,'COMMIT');confirm(m,a.reservation);return a;}
export function aborted(m,n=1,options){const a=attempt(m,n,options);m.advanceLocal(m.snapshot().epochs.local);m.closeLocal(a.reservation,current(m,a.reservation.actor_id));confirm(m,a.reservation);return a;}
export function fault(code,fn){assert.throws(fn,e=>e instanceof ModelFault&&e.code===code,'EXPECTED_MODEL_FAULT_'+code);}
export function unchanged(m,fn){const before=m.snapshot(),stats=m.statistics();fn();assert.deepEqual(m.snapshot(),before);assert.deepEqual(m.statistics(),stats);}
export function aligned(m,seq,effects,closed){assert.deepEqual(m.audit(),{valid:true,model_alignment:'ALIGNED',settled_seq:seq,local_terminal_seq:seq,
  committed_effects:effects,aborted_attempts:closed,currentness_proven:false,authorization_granted:false});}
// Independent explicit fixture framing; not a third-party conformance vector or cryptographic audit.
export function referenceFrame(r){return ['alaxee.terminal-outcome-chain:0.1',r.owner_id,r.actor_id,r.operation,r.fingerprint_contract,r.api_version,
  r.key_version,r.key_digest,r.request_digest,r.scope_id,r.history_id,r.local_target_id,r.control_target_id,String(r.generation),String(r.execution_epoch),
  String(r.attempt_seq),r.reservation_id,r.previous_digest,r.state,r.effect_id??'none',r.effect_version===null?'none':String(r.effect_version),
  r.closed_epoch===null?'none':String(r.closed_epoch)].join('\n')+'\n';}
export const referenceDigest=r=>hash(referenceFrame(r));
export function reseal(s){
  for(const [rows,head,seq]of [[s.control.attempts,s.control,'settled_seq'],[s.local.intents,s.local,'terminal_seq']]){
    let previous='0'.repeat(64),count=0;
    for(const r of rows){r.previous_digest=previous;if(r.state!=='PENDING'){r.terminal_digest=referenceDigest(r);previous=r.terminal_digest;count++;}}
    head[seq]=count;head.tail_digest=previous;
  }
  s.control.reserved_seq=s.control.attempts.length;return s;
}
export function invalid(s){const a=auditOutcomeHistory(s);assert.equal(a.valid,false,'CORRUPTED_MODEL_HISTORY_MUST_FAIL');assert.equal(a.authorization_granted,false);assert.equal(a.currentness_proven,false);return a;}
export function permutations(items){if(items.length===0)return[[]];return items.flatMap((x,i)=>permutations(items.filter((_,j)=>j!==i)).map(t=>[x,...t]));}

/** Exhausts ONLY this explicit finite Cartesian set, not all protocol states, schedules or failures. */
export function exploreSchedules(){
  const orders=permutations(['start','finish','advance','close']);
  const choices=orders.flatMap(order=>['COMMIT','ROLLBACK'].flatMap(execution=>['COMMIT','ROLLBACK'].map(control=>({order,execution,control}))));
  const counts={schedules:0,attempts_registered:0,accepted_steps:0,rejected_steps:0,waits:0,second_attempt_blocked:0,aligned_final:0,pending_final:0};
  for(const first of choices)for(const second of choices){
    const m=create();counts.schedules++;
    for(const [index,choice]of [first,second].entries()){
      const n=index+1;
      if(m.snapshot().control.reserved_seq!==m.snapshot().control.settled_seq){
        unchanged(m,()=>fault('MODEL_BUSY',()=>m.reserve(fingerprint(n),current(m),id(100+n))));counts.second_attempt_blocked++;break;
      }
      const a=attempt(m,n);counts.attempts_registered++;let transaction;
      for(const event of choice.order){
        const before=m.snapshot(),stats=m.statistics();
        try{
          let result;
          if(event==='start')transaction=m.beginExecution(a.reservation,a.admission,id(200+n));
          if(event==='finish'){m.finishExecution(transaction,choice.execution);transaction=undefined;}
          if(event==='advance')result=m.advanceLocal(m.snapshot().epochs.local);
          if(event==='close')result=m.closeLocal(a.reservation,current(m));
          counts.accepted_steps++;if(result?.disposition==='WAIT')counts.waits++;
        }catch(e){assert(e instanceof ModelFault);counts.rejected_steps++;assert.deepEqual(m.snapshot(),before,'REJECTED_STEP_CHANGED_HISTORY');assert.deepEqual(m.statistics(),stats,'REJECTED_STEP_ATTEMPTED_EFFECT');}
        const audit=m.audit();assert.equal(audit.valid,true,'SCHEDULE_BROKE_HISTORY');assert.equal(audit.currentness_proven,false);assert.equal(audit.authorization_granted,false);
        assert.equal(audit.committed_effects,m.statistics().effect_commits);assert.equal(audit.aborted_attempts,m.statistics().closed_attempts);
      }
      const row=m.snapshot().local.intents.at(-1);
      if(row.state!=='PENDING')confirm(m,a.reservation,choice.control);
      assert.equal(m.audit().valid,true);
      unchanged(m,()=>m.observe('DELIVERY_UNKNOWN'));
    }
    const final=m.audit();counts[final.model_alignment==='ALIGNED'?'aligned_final':'pending_final']++;
  }
  assert.equal(counts.schedules,9216);assert(counts.aligned_final>0&&counts.pending_final>0&&counts.rejected_steps>0&&counts.waits>0&&counts.second_attempt_blocked>0);
  return counts;
}
