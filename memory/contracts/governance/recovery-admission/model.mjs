/** PI-1.23 ONLY: synchronous OFFLINE recovery-admission reference model.
 * An independent, non-rollbackable, linearizable authority is a SYNTHETIC PREMISE, NOT implemented.
 * Retained JS state / WeakMap tickets are not persistence, attestation, authentication or fencing.
 * No database, network, file, clock, effect, actual service admission or recovery path exists here.
 */
import {isDeepStrictEqual as equal} from 'node:util';
import {auditOutcomeHistory} from '../outcome-history/model.mjs';

export const CONTRACT='alaxee.recovery-admission-model:0.1';
export const MAX_REVISIONS=16;
const safety=Object.freeze({model_only:true,currentness_proven:false,authorization_granted:false,service_allowed:false});
const readers=new WeakMap();
export class AdmissionModelFault extends Error {
  constructor(code){super(code);this.name='RecoveryAdmissionModelFault';this.code=code;}
}
const requireModel=(ok,code)=>{if(!ok)throw new AdmissionModelFault(code);};
function frozen(value){if(value&&typeof value==='object'){for(const v of Object.values(value))frozen(v);Object.freeze(value);}return value;}
const output=(model_gate,extra={})=>frozen({contract:CONTRACT,model_gate,...extra,...safety});
const denied=e=>output('BLOCKED',{code:e instanceof AdmissionModelFault?e.code:'MODEL_INVALID_METADATA'});
// Capture ordinary data properties once, without invoking getters; this is NOT a Proxy/OS sandbox.
function capture(value,depth=0){
  requireModel(depth<=8,'MODEL_INVALID_METADATA');
  if(value===null||typeof value==='boolean')return value;
  if(typeof value==='string'){requireModel(value.length<=128,'MODEL_INVALID_METADATA');return value;}
  if(typeof value==='number'){requireModel(Number.isSafeInteger(value)&&!Object.is(value,-0),'MODEL_INVALID_METADATA');return value;}
  requireModel(value&&typeof value==='object','MODEL_INVALID_METADATA');
  const array=Array.isArray(value),proto=Object.getPrototypeOf(value),keys=Reflect.ownKeys(value);
  requireModel((array?proto===Array.prototype:proto===Object.prototype||proto===null)&&keys.length<=32,'MODEL_INVALID_METADATA');
  if(array){
    requireModel(value.length<=8&&keys.length===value.length+1,'MODEL_INVALID_METADATA');
    return Array.from({length:value.length},(_,i)=>{
      const d=Object.getOwnPropertyDescriptor(value,String(i));requireModel(d&&d.enumerable&&Object.hasOwn(d,'value'),'MODEL_INVALID_METADATA');return capture(d.value,depth+1);
    });
  }
  return Object.fromEntries(keys.map(k=>{const d=Object.getOwnPropertyDescriptor(value,k);
    requireModel(typeof k==='string'&&d?.enumerable&&Object.hasOwn(d,'value'),'MODEL_INVALID_METADATA');return[k,capture(d.value,depth+1)];}));
}
function history(value){
  const snapshot=capture(value),audit=auditOutcomeHistory(snapshot);
  requireModel(audit.valid===true,'MODEL_INVALID_HISTORY');
  return frozen({snapshot,aligned:audit.model_alignment==='ALIGNED'});
}
function aligned(value){const h=history(value);requireModel(h.aligned,'MODEL_PENDING');return h.snapshot;}
function ready(state){
  requireModel(state.available,'MODEL_AUTHORITY_UNAVAILABLE');
  requireModel(state.phase==='CLEAN','MODEL_'+state.phase);
}
function bump(state){requireModel(state.revision<MAX_REVISIONS,'MODEL_BOUND_EXCEEDED');state.revision++;}
function extendsCheckpoint(previous,next){
  requireModel(equal(previous.config,next.config),'MODEL_BINDING_CHANGED');
  requireModel(next.epochs.local>=previous.epochs.local&&next.epochs.control>=previous.epochs.control,'MODEL_EPOCH_ROLLBACK');
  // Previous checkpoints contain ONLY complete terminals. They must remain an exact prefix, not just a count or hash label.
  requireModel(next.control.attempts.length>=previous.control.attempts.length
    &&previous.control.attempts.every((r,i)=>equal(r,next.control.attempts[i]))
    &&previous.local.intents.every((r,i)=>equal(r,next.local.intents[i])),'MODEL_ROLLBACK_OR_FORK');
}

/** Explicit TEST scheduler/controller. Possession represents trusted model premises, NOT a real issuer.
 * A new authority ALWAYS starts UNVERIFIED. Only establishSyntheticPremise() introduces the assumed
 * external continuity. Calling that on a stale bootstrap is a limitation counterexample, NOT evidence.
 * No quarantine clear, pending settlement, executor, retry, restore, resume or real persistence method.
 */
export function createRecoveryAuthorityModel(bootstrap){
  const state={checkpoint:aligned(bootstrap),phase:'UNVERIFIED',available:true,revision:0};
  const reader=Object.freeze({model_reader:CONTRACT});readers.set(reader,state);
  const inspect=()=>output('DIAGNOSTIC',{phase:state.phase,available:state.available,revision:state.revision});
  return Object.freeze({reader,inspect,
    establishSyntheticPremise(...args){
      requireModel(args.length===0&&state.phase==='UNVERIFIED'&&state.revision===0,'MODEL_BOOTSTRAP_REJECTED');
      bump(state);state.phase='CLEAN';return inspect();
    },
    advanceCheckpoint(...args){
      requireModel(args.length===1,'MODEL_INVALID_METADATA');ready(state);const next=aligned(args[0]);extendsCheckpoint(state.checkpoint,next);
      requireModel(!equal(next,state.checkpoint),'MODEL_NO_CHANGE');bump(state);state.checkpoint=next;return inspect();
    },
    beginInFlight(...args){
      requireModel(args.length===0,'MODEL_INVALID_METADATA');ready(state);bump(state);state.phase='IN_FLIGHT';return inspect();
    },
    quarantine(...args){
      requireModel(args.length===0&&['CLEAN','IN_FLIGHT'].includes(state.phase),'MODEL_TRANSITION_REJECTED');
      bump(state);state.phase='QUARANTINED';return inspect();
    },
    loseContinuity(...args){
      requireModel(args.length===0&&state.phase!=='LOST','MODEL_TRANSITION_REJECTED');bump(state);state.phase='LOST';return inspect();
    },
    setAvailable(...args){
      requireModel(args.length===1&&typeof args[0]==='boolean'&&args[0]!==state.available,'MODEL_INVALID_METADATA');
      bump(state);state.available=args[0];return inspect();
    },
    observe(...args){
      requireModel(args.length===1&&['TIMEOUT','LOCK_FREE','OLD_SIGNATURE','ABSENT_RECORD','PID_REUSED','NEW_STAMP','ROLLBACK_REPORTED'].includes(args[0]),'MODEL_INVALID_METADATA');
      return output('BLOCKED',{code:'MODEL_NO_CONTINUITY_EVIDENCE'});
    }
  });
}

/** A fresh gate is pinned to ONE retained synthetic authority, never to caller-supplied 'current:true'.
 * prepare/finish are two abstract check points; the real adapter would need atomic use/fencing over
 * the protected operation. No claim is made about any time AFTER finish, or actual publication.
 */
export function createRecoveryAdmissionModel(reader){
  const state=readers.get(reader);
  requireModel(state!==undefined,'MODEL_AUTHORITY_HANDLE_REQUIRED');
  const tickets=new WeakMap();
  function candidate(value){ready(state);const s=aligned(value);
    requireModel(equal(s,state.checkpoint),'MODEL_CHECKPOINT_MISMATCH');return s;
  }
  return Object.freeze({
    prepare(...args){
      try{
        requireModel(args.length===1,'MODEL_INVALID_METADATA');const snapshot=candidate(args[0]);
        const ticket=Object.freeze({model_ticket:'check_only_not_a_permit'});
        tickets.set(ticket,{revision:state.revision,snapshot});
        return output('PREPARED',{ticket});
      }catch(e){return denied(e);}
    },
    finish(...args){
      try{
        requireModel(args.length===2,'MODEL_INVALID_METADATA');const [ticket,value]=args,original=tickets.get(ticket);
        requireModel(original!==undefined,'MODEL_TICKET_REJECTED');
        tickets.delete(ticket); // Consume even when the final check fails; no replay after a failed use.
        ready(state);
        requireModel(original.revision===state.revision,'MODEL_STALE_CHECK');
        const snapshot=candidate(value);
        requireModel(equal(snapshot,original.snapshot),'MODEL_CANDIDATE_CHANGED');
        return output('MODEL_PRECONDITIONS_MET');
      }catch(e){return denied(e);}
    }
  });
}
