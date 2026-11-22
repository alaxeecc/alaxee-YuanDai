/** PI-1.18: fixed-target, private, existing-COMMIT-only synthetic reconciliation. No execution/cancel/HTTP. */
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {decodeMemoryRequest} from '../../memory-api/raw-json/request.mjs';
const uuid=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const hex=/^[0-9a-f]{64}$/,integer=s=>typeof s==='string'&&/^[1-9][0-9]{0,15}$/.test(s)&&BigInt(s)<=9007199254740991n;
const proofSql='SELECT * FROM pi118_admin.read_committed_probe($1,$2,$3,$4,$5,$6,$7,$8,$9,$10::bigint,$11::bigint,$12)';
const inspectSql='SELECT * FROM pi118_admin.inspect_attempt($1,$2,$3,$4,$5,$6,$7,$8,$9,$10::bigint,$11::bigint,$12)';
const confirmSql='SELECT * FROM pi118_entry.confirm_admitted_probe($1,$2,$3,$4,$5,$6,$7,$8,$9,$10::bigint,$11::bigint,$12,$13)';
const proofNames=['generation','control_seq','reservation_id','effect_id','effect_version','commit_digest'];
const controlNames=['disposition','generation','control_seq','reservation_id','commit_digest'];
const failure=code=>Object.freeze({reconciled:false,code,authorization_granted:false});
class Guard extends Error{constructor(code){super(code);this.fixedCode=code;}}
const stop=code=>{throw new Guard(code);};
function data(value,names){
  if(!value||Object.getPrototypeOf(value)!==Object.prototype)return null;
  const d=Object.getOwnPropertyDescriptors(value),keys=Reflect.ownKeys(d);
  if(keys.length!==names.length||keys.some(k=>!names.includes(k))||names.some(k=>!d[k]?.enumerable||!Object.hasOwn(d[k],'value')))return null;
  return Object.fromEntries(names.map(k=>[k,d[k].value]));
}
function immutable(value){if(value&&typeof value==='object'){for(const v of Object.values(value))immutable(v);Object.freeze(value);}return value;}
function one(result,names){if(!result||!Array.isArray(result.rows)||result.rows.length!==1)stop('INTEGRITY_ERROR');const r=data(result.rows[0],names);if(!r)stop('INTEGRITY_ERROR');return r;}
function resultDigest(tuple,proof){return createHash('sha256').update(['alaxee.local-control-result:0.1',...tuple,proof.effect_id,proof.effect_version].join('\n')+'\n','utf8').digest('hex');}
function resultCode(e){
  if(e instanceof Guard)return e.fixedCode;
  if(['PI118_INTEGRITY_ERROR','PI115_INTEGRITY_ERROR'].includes(e?.message)||['23503','23505','23514'].includes(e?.code))return 'INTEGRITY_ERROR';
  if(e?.code==='42501')return 'FORBIDDEN';if(e?.code==='55P03')return 'BUSY';return 'UNAVAILABLE';
}
/** Trusted fixed connectors return fresh BEGIN/context/admission-bound PRIVATE transactions.
 * They do not discover targets, auto-upgrade epochs, authenticate or independently attest recovery currentness.
 * The host/connector is still trusted: control SQL cannot inspect a separate PG or verify a signature. */
export function createCommittedReconciler(config){
  const cfg=data(config,['fingerprinter','connect_local','connect_control']);
  assert(cfg&&typeof cfg.fingerprinter?.fingerprint==='function'&&typeof cfg.connect_local==='function'&&typeof cfg.connect_control==='function','TRUSTED_FIXED_RECONCILER_CONFIG_REQUIRED');
  const {fingerprinter,connect_local,connect_control}=cfg;
  async function transaction(connect,binding,fn){
    let c;
    try{c=await connect(binding);if(!c||typeof c.query!=='function'||typeof c.end!=='function')stop('UNAVAILABLE');
      const value=await fn(c),end=await c.query('COMMIT');if(end?.command!=='COMMIT')stop('UNAVAILABLE');return value;
    }catch(e){if(c)try{await c.query('ROLLBACK');}catch{/* Unknown COMMIT is not rollback proof. */}throw e;}
    finally{if(c)await c.end();}
  }
  return Object.freeze({
    async reconcile(bytes,trustedIdentity,trustedOptions){
      try{
        // Capture and strict raw validation are synchronous BEFORE the first connector/await.
        const identity=data(trustedIdentity,['owner_id','actor_id']),o=data(trustedOptions,['scope_id','generation','control_seq','reservation_id']);
        if(!identity||!o||typeof o.scope_id!=='string'||!uuid.test(o.scope_id)||!Number.isSafeInteger(o.generation)||o.generation<1
          ||!integer(o.control_seq)||typeof o.reservation_id!=='string'||!uuid.test(o.reservation_id))return failure('UNAVAILABLE');
        const decoded=decodeMemoryRequest(bytes);
        if(!decoded.valid)return failure(['UNSUPPORTED_VERSION','UNAVAILABLE'].includes(decoded.response.error.code)?decoded.response.error.code:'INVALID_REQUEST');
        const selected=fingerprinter.fingerprint(bytes,identity);
        if(!selected.valid)return failure(selected.code==='NOT_MUTATING_OPERATION'?'OPERATION_DISABLED':['UNAVAILABLE','INTEGRITY_ERROR'].includes(selected.code)?selected.code:'INVALID_REQUEST');
        if(selected.authorization_granted!==false)stop('INTEGRITY_ERROR');
        const fp=selected.fingerprint;if(!['knowledge.propose','knowledge.revise'].includes(fp.operation))return failure('OPERATION_DISABLED');
        const binding=immutable({identity:{...identity},context:decoded.request.context,scope_id:o.scope_id});
        const tuple=[fp.owner_id,fp.actor_id,fp.operation,fp.fingerprint_contract,fp.api_version,fp.key_version,fp.key_digest,fp.request_digest,
          o.scope_id,String(o.generation),o.control_seq,o.reservation_id];
        // This is the SAME local Owner -> control Owner order as the ordinary final paired gate.
        // No control reservation/confirmation is attempted without committed local proof.
        await transaction(connect_local,binding,async local=>{
          const proof=one(await local.query(proofSql,tuple),proofNames);
          if(proof.generation!==tuple[9]||proof.control_seq!==tuple[10]||proof.reservation_id!==tuple[11]
            ||typeof proof.effect_id!=='string'||!uuid.test(proof.effect_id)||proof.effect_version!=='1'
            ||typeof proof.commit_digest!=='string'||!hex.test(proof.commit_digest)||proof.commit_digest!==resultDigest(tuple,proof))stop('INTEGRITY_ERROR');
          await transaction(connect_control,binding,async control=>{
            const inspected=one(await control.query(inspectSql,tuple),controlNames);
            if(!['PENDING_LOCAL','CONFIRMED_LOCAL'].includes(inspected.disposition)||inspected.generation!==tuple[9]||inspected.control_seq!==tuple[10]
              ||inspected.reservation_id!==tuple[11]||(inspected.disposition==='PENDING_LOCAL'?inspected.commit_digest!==null:inspected.commit_digest!==proof.commit_digest))stop('INTEGRITY_ERROR');
            const confirmed=one(await control.query(confirmSql,[...tuple,proof.commit_digest]),controlNames);
            if(confirmed.disposition!=='CONFIRMED_LOCAL'||confirmed.generation!==tuple[9]||confirmed.control_seq!==tuple[10]
              ||confirmed.reservation_id!==tuple[11]||confirmed.commit_digest!==proof.commit_digest)stop('INTEGRITY_ERROR');
          });
          // Local Owner remains held through the real control COMMIT, not just function return.
        });
        return Object.freeze({reconciled:true,contract:'alaxee.committed-reconciliation:0.1',outcome:'COMMITTED_CONFIRMED',authorization_granted:false});
      }catch(e){return failure(resultCode(e));}
    },
  });
}
