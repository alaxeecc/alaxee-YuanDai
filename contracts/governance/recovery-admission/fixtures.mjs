/** Public SYNTHETIC schedules only; the authority controller is an explicit assumed test TCB. */
import assert from 'node:assert/strict';
import {create,committed,aborted,attempt,reseal,permutations,F,CONFIG,id} from '../outcome-history/fixtures.mjs';
import {auditOutcomeHistory} from '../outcome-history/model.mjs';
import {createRecoveryAuthorityModel,createRecoveryAdmissionModel,AdmissionModelFault} from './model.mjs';
export {create,committed,aborted,attempt,reseal,F,CONFIG,id};
export const clone=structuredClone;
export function safe(out){
  assert.equal(out.model_only,true,'MODEL_FLAG_REQUIRED');assert.equal(out.currentness_proven,false,'NO_ACTUAL_CURRENTNESS');
  assert.equal(out.authorization_granted,false,'NO_ACTUAL_AUTHORIZATION');assert.equal(out.service_allowed,false,'NO_ACTUAL_SERVICE_ADMISSION');return out;
}
export function blocked(out,code){safe(out);assert.equal(out.model_gate,'BLOCKED','UNSAFE_MODEL_ADMISSION');if(code)assert.equal(out.code,code);return out;}
export function prepared(out){safe(out);assert.equal(out.model_gate,'PREPARED');assert(Object.isFrozen(out.ticket));return out.ticket;}
export function met(out){safe(out);assert.equal(out.model_gate,'MODEL_PRECONDITIONS_MET','MODEL_CHECK_NOT_MET');return out;}
export function fault(code,fn){assert.throws(fn,e=>e instanceof AdmissionModelFault&&e.code===code,'EXPECTED_ADMISSION_MODEL_FAULT_'+code);}
export function setup(snapshot=create().snapshot(),{establish=true}={}){
  const authority=createRecoveryAuthorityModel(snapshot);if(establish)safe(authority.establishSyntheticPremise());
  return{authority,gate:createRecoveryAdmissionModel(authority.reader),snapshot};
}
export function histories(){const m=create(),zero=m.snapshot();committed(m,1);const one=m.snapshot();aborted(m,2);const two=m.snapshot();committed(m,3);return{m,zero,one,two,three:m.snapshot()};}
export function valid(snapshot){assert.equal(auditOutcomeHistory(snapshot).valid,true);return snapshot;}
export function unchanged(authority,fn){const before=authority.inspect();fn();assert.deepEqual(authority.inspect(),before,'REJECTED_ACTION_CHANGED_AUTHORITY');}

/** Exactly 24 event permutations x 5 authority changes. No real process, persistence or IO. */
export function exploreAdmissionSchedules(){
  const choices=['checkpoint','inflight','quarantine','unavailable','lost'];
  const totals={schedules:0,prepared:0,blocked_prepare:0,met:0,blocked_finish:0,restarts:0};
  for(const choice of choices)for(const order of permutations(['prepare','change','finish','restart'])){
    const m=create(),initial=m.snapshot(),{authority}=setup(initial);let gate=createRecoveryAdmissionModel(authority.reader),gateNumber=0,ticket,issued;
    // Independent tiny oracle: do NOT derive expectations from the gate output or inspect().
    let revision=1,phase='CLEAN',available=true,changedHead=false;
    totals.schedules++;
    for(const event of order){
      if(event==='prepare'){
        const expected=phase==='CLEAN'&&available&&!changedHead,out=gate.prepare(initial);safe(out);
        assert.equal(out.model_gate,expected?'PREPARED':'BLOCKED','SCHEDULE_PREPARE_MISMATCH');
        if(expected){ticket=prepared(out);issued={revision,gateNumber};totals.prepared++;}else totals.blocked_prepare++;
      }else if(event==='change'){
        if(choice==='checkpoint'){committed(m,1);authority.advanceCheckpoint(m.snapshot());changedHead=true;}
        if(choice==='inflight'){authority.beginInFlight();phase='IN_FLIGHT';}
        if(choice==='quarantine'){authority.quarantine();phase='QUARANTINED';}
        if(choice==='unavailable'){authority.setAvailable(false);available=false;}
        if(choice==='lost'){authority.loseContinuity();phase='LOST';}
        revision++;
      }else if(event==='restart'){
        gate=createRecoveryAdmissionModel(authority.reader);gateNumber++;totals.restarts++;
      }else{
        const expected=!!issued&&issued.gateNumber===gateNumber&&issued.revision===revision&&phase==='CLEAN'&&available&&!changedHead;
        const out=gate.finish(ticket,initial);safe(out);
        assert.equal(out.model_gate,expected?'MODEL_PRECONDITIONS_MET':'BLOCKED','SCHEDULE_FINISH_MISMATCH');
        totals[expected?'met':'blocked_finish']++;
      }
    }
  }
  assert.equal(totals.schedules,120);assert.equal(totals.restarts,120);assert(totals.met>0&&totals.blocked_finish>0);
  return totals;
}
