/** PI-1.16: fixed-target two-store synthetic effect coordination. No HTTP/Auth/business writes. */
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { decodeMemoryRequest } from '../../memory-api/raw-json/request.mjs';
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const hex = /^[0-9a-f]{64}$/, version = /^[1-9][0-9]{0,15}$/;
const reserveSql = 'SELECT * FROM pi115_entry.reserve_probe($1,$2,$3,$4,$5,$6,$7,$8,$9,$10::bigint)';
const localSql = 'SELECT * FROM pi116_entry.apply_bound_probe($1,$2,$3,$4,$5,$6,$7,$8,$9,$10::bigint,$11::bigint,$12,$13::timestamptz,$14::boolean)';
const confirmSql = 'SELECT * FROM pi115_entry.confirm_probe($1,$2,$3,$4,$5,$6,$7,$8,$9,$10::bigint,$11::bigint,$12,$13)';
const matchSql = 'SELECT pi115_entry.matches_head($1,$2,$3,$4,$5::bigint,$6::bigint,$7) AS matches';
const reservationNames = ['disposition','generation','control_seq','reservation_id','commit_digest'];
const localNames = ['disposition','generation','control_seq','reservation_id','effect_id','effect_version','commit_digest','head_seq','head_digest'];
const failure = code => Object.freeze({ coordinated:false, code, authorization_granted:false });
class Guard extends Error { constructor(code) { super(code); this.fixedCode=code; } }
const stop = code => { throw new Guard(code); };
function data(value,names) {
  if(!value||Object.getPrototypeOf(value)!==Object.prototype)return null;
  const d=Object.getOwnPropertyDescriptors(value),keys=Reflect.ownKeys(d);
  if(keys.length!==names.length||keys.some(k=>!names.includes(k))||names.some(k=>!d[k]?.enumerable||!Object.hasOwn(d[k],'value')))return null;
  return Object.fromEntries(names.map(k=>[k,d[k].value]));
}
function immutable(value) { if(value&&typeof value==='object'){for(const v of Object.values(value))immutable(v);Object.freeze(value);}return value; }
const integer = s => typeof s==='string'&&version.test(s)&&BigInt(s)<=9007199254740991n;
function one(result,names) {
  if(!result||!Array.isArray(result.rows)||result.rows.length!==1)stop('INTEGRITY_ERROR');
  const row=data(result.rows[0],names);if(!row)stop('INTEGRITY_ERROR');return row;
}
function reservation(result,g) {
  const r=one(result,reservationNames);
  if(['BUSY','IDEMPOTENCY_CONFLICT'].includes(r.disposition)) {
    if(reservationNames.slice(1).some(k=>r[k]!==null))stop('INTEGRITY_ERROR');stop(r.disposition);
  }
  if(!['RESERVED_LOCAL','PENDING_LOCAL','CONFIRMED_LOCAL'].includes(r.disposition)||r.generation!==g||!integer(r.control_seq)
    ||typeof r.reservation_id!=='string'||!uuid.test(r.reservation_id)
    ||(r.disposition==='CONFIRMED_LOCAL'?typeof r.commit_digest!=='string'||!hex.test(r.commit_digest):r.commit_digest!==null))stop('INTEGRITY_ERROR');
  return r;
}
function digest(fp,scope,r,local) {
  // Independent of the SQL implementation: fixed, line-free ASCII field framing, final newline included.
  const fields=['alaxee.local-control-result:0.1',fp.owner_id,fp.actor_id,fp.operation,fp.fingerprint_contract,fp.api_version,
    fp.key_version,fp.key_digest,fp.request_digest,scope,r.generation,r.control_seq,r.reservation_id,local.effect_id,local.effect_version];
  return createHash('sha256').update(fields.join('\n')+'\n','utf8').digest('hex');
}
function resultCode(error) {
  if(error instanceof Guard)return error.fixedCode;
  if(error?.message==='PI116_IDEMPOTENCY_EXPIRED')return 'IDEMPOTENCY_EXPIRED';
  if(['PI116_INTEGRITY_ERROR','PI115_INTEGRITY_ERROR'].includes(error?.message)||['23503','23505','23514'].includes(error?.code))return 'INTEGRITY_ERROR';
  if(error?.code==='42501')return 'FORBIDDEN';if(error?.code==='55P03')return 'BUSY';return 'UNAVAILABLE';
}
/** Each trusted connector MUST return a fresh, already-BEGIN/bound transaction for these frozen inputs.
 * No URL/environment lookup, authentication, existing DB selection, or reservation signing occurs here.
 * Same-host test PG processes are not independent recovery/failure domains. */
export function createProbeCoordinator(config) {
  const cfg=data(config,['fingerprinter','connect_local','connect_control']);
  assert(cfg&&typeof cfg.fingerprinter?.fingerprint==='function'&&typeof cfg.connect_local==='function'&&typeof cfg.connect_control==='function','TRUSTED_FIXED_COORDINATOR_CONFIG_REQUIRED');
  const {fingerprinter,connect_local,connect_control}=cfg;
  async function transaction(connect,binding,fn) {
    let c;
    try {
      c=await connect(binding);if(!c||typeof c.query!=='function'||typeof c.end!=='function')stop('UNAVAILABLE');
      const value=await fn(c),end=await c.query('COMMIT');if(end?.command!=='COMMIT')stop('UNAVAILABLE');return value;
    } catch(e) { if(c)try{await c.query('ROLLBACK');}catch{ /* An unknown COMMIT outcome is never treated as proof of rollback. */ }throw e; }
    finally { if(c)await c.end(); }
  }
  return Object.freeze({
    async execute(bytes,trustedIdentity,trustedOptions) {
      try {
        // All capture/strict decoding/fingerprinting is synchronous before the first connector or await.
        const identity=data(trustedIdentity,['owner_id','actor_id']),options=data(trustedOptions,['scope_id','generation','receipt_deadline']);
        if(!identity||!options||typeof options.scope_id!=='string'||!uuid.test(options.scope_id)||!Number.isSafeInteger(options.generation)||options.generation<1
          ||typeof options.receipt_deadline!=='string'||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$/.test(options.receipt_deadline)
          ||!Number.isFinite(Date.parse(options.receipt_deadline))||new Date(options.receipt_deadline).toISOString()!==options.receipt_deadline
          ||Date.parse(options.receipt_deadline)<=Date.now())return failure('UNAVAILABLE');
        const decoded=decodeMemoryRequest(bytes);
        if(!decoded.valid)return failure(['UNSUPPORTED_VERSION','UNAVAILABLE'].includes(decoded.response.error.code)?decoded.response.error.code:'INVALID_REQUEST');
        const selected=fingerprinter.fingerprint(bytes,identity);
        if(!selected.valid)return failure(selected.code==='NOT_MUTATING_OPERATION'?'OPERATION_DISABLED':['UNAVAILABLE','INTEGRITY_ERROR'].includes(selected.code)?selected.code:'INVALID_REQUEST');
        if(selected.authorization_granted!==false)stop('INTEGRITY_ERROR');
        const fp=selected.fingerprint;
        if(!['knowledge.propose','knowledge.revise'].includes(fp.operation))return failure('OPERATION_DISABLED');
        const g=String(options.generation),scope=options.scope_id,deadline=options.receipt_deadline;
        const binding=immutable({identity:{...identity},context:decoded.request.context,scope_id:scope});
        const tuple=[fp.owner_id,fp.actor_id,fp.operation,fp.fingerprint_contract,fp.api_version,fp.key_version,fp.key_digest,fp.request_digest,scope,g];
        const r=await transaction(connect_control,binding,async c=>reservation(await c.query(reserveSql,tuple),g));
        const readLocal=async(c,requireExisting)=>{
          const row=one(await c.query(localSql,[...tuple,r.control_seq,r.reservation_id,deadline,requireExisting]),localNames);
          if(!['NEW_LOCAL','SAME_LOCAL'].includes(row.disposition)||row.generation!==g||row.control_seq!==r.control_seq||row.reservation_id!==r.reservation_id
            ||typeof row.effect_id!=='string'||!uuid.test(row.effect_id)||row.effect_version!=='1'||!integer(row.head_seq)||BigInt(row.head_seq)<BigInt(r.control_seq)
            ||typeof row.head_digest!=='string'||!hex.test(row.head_digest)||row.commit_digest!==digest(fp,scope,r,row)
            ||(row.head_seq===r.control_seq&&row.head_digest!==row.commit_digest)
            ||(r.disposition==='CONFIRMED_LOCAL'&&r.commit_digest!==row.commit_digest))stop('INTEGRITY_ERROR');
          return row;
        };
        const local=await transaction(connect_local,binding,c=>readLocal(c,r.disposition==='CONFIRMED_LOCAL'));
        await transaction(connect_control,binding,async c=>{
          const row=one(await c.query(confirmSql,[...tuple,r.control_seq,r.reservation_id,local.commit_digest]),reservationNames);
          if(row.disposition!=='CONFIRMED_LOCAL'||row.generation!==g||row.control_seq!==r.control_seq||row.reservation_id!==r.reservation_id||row.commit_digest!==local.commit_digest)stop('INTEGRITY_ERROR');
        });
        // Reauthorize the DATA side after confirmation, holding its Owner lock while checking
        // the live CONTROL head. Cooperating local revocation cannot slip through that gate.
        // This is a logical gate for fixed targets, NOT atomic network delivery or failover fencing.
        await transaction(connect_local,binding,async c=>{
          const latest=await readLocal(c,true);
          if(latest.effect_id!==local.effect_id||latest.effect_version!==local.effect_version||latest.commit_digest!==local.commit_digest)stop('INTEGRITY_ERROR');
          await transaction(connect_control,binding,async control=>{
            const row=one(await control.query(matchSql,[fp.owner_id,fp.actor_id,fp.operation,scope,g,latest.head_seq,latest.head_digest]),['matches']);
            if(row.matches!==true)stop('UNAVAILABLE');
          });
        });
        return Object.freeze({coordinated:true,authorization_granted:false,metadata:Object.freeze({
          contract:'alaxee.coordinated-probe:0.1',owner_id:fp.owner_id,actor_id:fp.actor_id,operation:fp.operation,
          generation:g,control_seq:r.control_seq,reservation_id:r.reservation_id,effect_id:local.effect_id,effect_version:local.effect_version,commit_digest:local.commit_digest,
        })});
      } catch(e) { return failure(resultCode(e)); }
    },
  });
}
