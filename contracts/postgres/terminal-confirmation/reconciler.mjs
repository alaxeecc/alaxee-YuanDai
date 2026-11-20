/** PI-1.21 private fixed-target pairing. NO reserve, effect, close, fence, receipt, cancel or recovery path. */
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {decodeMemoryRequest} from '../../memory-api/raw-json/request.mjs';
const base=['owner_id','actor_id','operation','fingerprint_contract','api_version','key_version','key_digest','request_digest','scope_id',
  'history_id','local_target_id','control_target_id','generation','execution_epoch','attempt_seq','reservation_id','previous_digest'];
const results=['state','effect_id','effect_version','closed_epoch','terminal_digest'],fields=[...base,...results];
const optionFields=['scope_id','history_id','local_target_id','control_target_id','generation','execution_epoch','attempt_seq','reservation_id','previous_digest'];
const fpFields=['owner_id','actor_id','operation','fingerprint_contract','api_version','key_version','key_digest','request_digest'];
const uuid=v=>typeof v==='string'&&/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(v);
const hex=v=>typeof v==='string'&&/^[0-9a-f]{64}$/.test(v);
const integer=v=>typeof v==='string'&&/^[1-9][0-9]{0,15}$/.test(v)&&BigInt(v)<=9007199254740991n;
const failure=code=>Object.freeze({reconciled:false,code,authorization_granted:false});
class Guard extends Error{constructor(code){super(code);this.fixedCode=code;}}
const stop=code=>{throw new Guard(code);};
function data(value,names){
  if(!value||Object.getPrototypeOf(value)!==Object.prototype)return null;
  const d=Object.getOwnPropertyDescriptors(value),keys=Reflect.ownKeys(d);
  if(keys.length!==names.length||keys.some(k=>!names.includes(k))||names.some(k=>!d[k]?.enumerable||!Object.hasOwn(d[k],'value')))return null;
  return Object.fromEntries(names.map(k=>[k,d[k].value]));
}
function freeze(v){if(v&&typeof v==='object'){for(const x of Object.values(v))freeze(x);Object.freeze(v);}return v;}
function one(out,names){if(!out||!Array.isArray(out.rows)||out.rows.length!==1)stop('INTEGRITY_ERROR');const r=data(out.rows[0],names);if(!r)stop('INTEGRITY_ERROR');return r;}
function validBase(r){return ['owner_id','actor_id','scope_id','history_id','local_target_id','control_target_id','reservation_id'].every(k=>uuid(r[k]))
  &&r.local_target_id!==r.control_target_id&&r.generation==='1'&&integer(r.execution_epoch)&&integer(r.attempt_seq)&&BigInt(r.attempt_seq)<=8n
  &&['knowledge.propose','knowledge.revise'].includes(r.operation)&&r.fingerprint_contract==='alaxee.idempotency-fingerprint:0.1'&&r.api_version==='0.1'
  &&typeof r.key_version==='string'&&/^[a-z0-9][a-z0-9._-]{0,31}$/.test(r.key_version)&&['key_digest','request_digest','previous_digest'].every(k=>hex(r[k]));}
function digest(r){return createHash('sha256').update(['alaxee.terminal-outcome-chain:0.1',...base.map(k=>r[k]),r.state,r.effect_id??'none',
  r.effect_version??'none',r.closed_epoch??'none'].join('\n')+'\n','utf8').digest('hex');}
function terminal(r){
  if(!validBase(r)||!hex(r.terminal_digest))stop('INTEGRITY_ERROR');
  if(r.state==='COMMITTED'){if(!uuid(r.effect_id)||r.effect_version!=='1'||r.closed_epoch!==null)stop('INTEGRITY_ERROR');}
  else if(r.state==='ABORTED_FENCED'){if(r.effect_id!==null||r.effect_version!==null||!integer(r.closed_epoch)||BigInt(r.closed_epoch)<=BigInt(r.execution_epoch))stop('INTEGRITY_ERROR');}
  else stop('INTEGRITY_ERROR');
  if(r.terminal_digest!==digest(r))stop('INTEGRITY_ERROR');
}
function code(e){if(e instanceof Guard)return e.fixedCode;if(e?.code==='42501')return 'FORBIDDEN';if(e?.code==='55P03'||e?.message==='PI121_BUSY')return 'BUSY';
  if(/^(?:PI120|PI121)_(?:INTEGRITY_ERROR|PENDING)$/.test(e?.message??'')||['23503','23505','23514'].includes(e?.code))return 'INTEGRITY_ERROR';return 'UNAVAILABLE';}
/** Trusted connectors return dedicated fresh BEGIN/context/admission-bound PRIVATE transactions.
 * Connection setup may not issue a confirm/effect. If setup throws it owns cleanup. No target discovery,
 * automatic epoch upgrade, pooling, Auth, remote attestation or independent recovery-currentness proof.
 * One in-flight pair per instance. If control ROLLBACK cannot be observed, retain BOTH connections and
 * fail this instance closed, with NO automatic release/recovery API. This sacrifices availability.
 * Retention is in-process only: no guarantee through process/session loss, OS failure or forced timeout.
 */
export function createTerminalReconciler(config){
  const cfg=data(config,['fingerprinter','connect_local','connect_control']);
  assert(cfg&&typeof cfg.fingerprinter?.fingerprint==='function'&&typeof cfg.connect_local==='function'&&typeof cfg.connect_control==='function','TRUSTED_FIXED_TERMINAL_CONFIG_REQUIRED');
  const {fingerprinter,connect_local,connect_control}=cfg;let active=false,retained;
  const connection=c=>{if(!c||typeof c.query!=='function'||typeof c.end!=='function')stop('UNAVAILABLE');return c;};
  return Object.freeze({async reconcile(bytes,trustedIdentity,trustedOptions){
    if(retained)return failure('UNAVAILABLE');if(active)return failure('BUSY');
    let local,control,controlSettled=false,paired=false;
    try{
      // All untrusted raw/identity/options are captured synchronously before ANY await or connector.
      const identity=data(trustedIdentity,['owner_id','actor_id']),options=data(trustedOptions,optionFields);
      if(!identity||!options||!uuid(identity.owner_id)||!uuid(identity.actor_id))return failure('UNAVAILABLE');
      const decoded=decodeMemoryRequest(bytes);
      if(!decoded.valid)return failure(['UNSUPPORTED_VERSION','UNAVAILABLE'].includes(decoded.response.error.code)?decoded.response.error.code:'INVALID_REQUEST');
      const selected=fingerprinter.fingerprint(bytes,identity);
      if(!selected.valid)return failure(selected.code==='NOT_MUTATING_OPERATION'?'OPERATION_DISABLED':['UNAVAILABLE','INTEGRITY_ERROR'].includes(selected.code)?selected.code:'INVALID_REQUEST');
      const fp=data(selected.fingerprint,fpFields);
      if(!fp||selected.authorization_granted!==false)stop('INTEGRITY_ERROR');
      if(!['knowledge.propose','knowledge.revise'].includes(fp.operation))return failure('OPERATION_DISABLED');
      const expected={...fp,...options};if(!validBase(expected)||fp.owner_id!==identity.owner_id||fp.actor_id!==identity.actor_id)return failure('UNAVAILABLE');
      const binding=freeze({identity,context:decoded.request.context,scope_id:options.scope_id});active=true;
      local=connection(await connect_local(binding));
      const proof=one(await local.query('SELECT * FROM pi121_local.read_terminal($1)',[expected.reservation_id]),fields);
      if(base.some(k=>proof[k]!==expected[k]))stop('INTEGRITY_ERROR');terminal(proof);freeze(proof);
      control=connection(await connect_control(binding));
      const row=one(await control.query('SELECT * FROM pi121_admin.confirm_terminal($1::jsonb)',[JSON.stringify(proof)]),[...fields,'reserved_xid','terminal_xid']);
      if(fields.some(k=>row[k]!==proof[k])||!integer(row.reserved_xid)||!integer(row.terminal_xid))stop('INTEGRITY_ERROR');
      const end=await control.query('COMMIT');
      if(end?.command==='COMMIT')controlSettled=true;
      else {if(end?.command==='ROLLBACK')controlSettled=true;stop('UNAVAILABLE');}
      // Never release local Owner before this REAL control COMMIT (or error-path observed ROLLBACK).
      const localEnd=await local.query('COMMIT');if(localEnd?.command!=='COMMIT')stop('UNAVAILABLE');paired=true;
      return Object.freeze({reconciled:true,contract:'alaxee.terminal-confirmation:0.1',outcome:proof.state+'_CONFIRMED',authorization_granted:false});
    }catch(e){return failure(code(e));}
    finally{
      if(control&&!controlSettled){try{controlSettled=(await control.query('ROLLBACK'))?.command==='ROLLBACK';}catch{/* Unknown is NOT settlement. */}}
      if(control&&!controlSettled){
        // Do not run end()/ROLLBACK on local here: they release the Owner while control may still run.
        retained={local,control};
      }else{
        if(local&&!paired)try{await local.query('ROLLBACK');}catch{/* Control is already settled or was never connected. */}
        if(control)try{await control.end();}catch{/* Closed only AFTER observed settlement. */}
        if(local)try{await local.end();}catch{/* Read-only local cleanup, not a remote outcome assertion. */}
      }
      active=false;
    }
  }});
}
