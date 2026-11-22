/** PI-1.22 live-window supervision of its OWN new PI121 instance. NOT process-loss recovery. */
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {createTerminalReconciler} from '../terminal-confirmation/reconciler.mjs';
const base=['owner_id','actor_id','operation','fingerprint_contract','api_version','key_version','key_digest','request_digest','scope_id',
  'history_id','local_target_id','control_target_id','generation','execution_epoch','attempt_seq','reservation_id','previous_digest'];
const fields=[...base,'state','effect_id','effect_version','closed_epoch','terminal_digest'];
const stamps=['system_identifier','server_started','database_oid','backend_pid','transaction_id','session_login'];
const fail=code=>Object.freeze({retired:false,code,authorization_granted:false});
const pairFail=code=>Object.freeze({reconciled:false,code,authorization_granted:false});
class Guard extends Error {constructor(code){super(code);this.fixedCode=code;}}
const stop=code=>{throw new Guard(code);};
function data(v,names){
  if(!v||Object.getPrototypeOf(v)!==Object.prototype)return null;
  const d=Object.getOwnPropertyDescriptors(v),keys=Reflect.ownKeys(d);
  if(keys.length!==names.length||keys.some(k=>!names.includes(k))||names.some(k=>!d[k]?.enumerable||!Object.hasOwn(d[k],'value')))return null;
  return Object.fromEntries(names.map(k=>[k,d[k].value]));
}
function one(v,names){if(!v||!Array.isArray(v.rows)||v.rows.length!==1)stop('INTEGRITY_ERROR');const r=data(v.rows[0],names);if(!r)stop('INTEGRITY_ERROR');return r;}
function frozen(v){for(const x of Object.values(v))if(x&&typeof x==='object')frozen(x);return Object.freeze(v);}
const equal=(a,b,names)=>names.every(k=>a[k]===b[k]);
const integer=v=>typeof v==='string'&&/^[1-9][0-9]{0,19}$/.test(v)&&BigInt(v)<=18446744073709551615n;
const hex=v=>typeof v==='string'&&/^[0-9a-f]{64}$/.test(v);
const uuid=v=>typeof v==='string'&&/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(v);
function stamp(v){
  const r=data(v,stamps);
  if(!r||!integer(r.system_identifier)||typeof r.server_started!=='string'||!/^\d{1,16}\.\d{6}$/.test(r.server_started)
    ||!integer(r.database_oid)||BigInt(r.database_oid)>4294967295n||!Number.isInteger(r.backend_pid)||r.backend_pid<=0||r.backend_pid>2147483647
    ||!integer(r.transaction_id)||typeof r.session_login!=='string'||!/^[a-z_][a-z0-9_]{0,62}$/.test(r.session_login))stop('INTEGRITY_ERROR');
  return frozen(r);
}
function terminal(v){
  const r=data(v,fields);
  if(!r||!['owner_id','actor_id','scope_id','history_id','local_target_id','control_target_id','reservation_id'].every(k=>uuid(r[k]))
    ||r.local_target_id===r.control_target_id||r.generation!=='1'||!integer(r.execution_epoch)||BigInt(r.execution_epoch)>9007199254740991n
    ||!integer(r.attempt_seq)||BigInt(r.attempt_seq)>8n||!['knowledge.propose','knowledge.revise'].includes(r.operation)
    ||r.fingerprint_contract!=='alaxee.idempotency-fingerprint:0.1'||r.api_version!=='0.1'
    ||typeof r.key_version!=='string'||!/^[a-z0-9][a-z0-9._-]{0,31}$/.test(r.key_version)
    ||!['key_digest','request_digest','previous_digest','terminal_digest'].every(k=>hex(r[k])))stop('INTEGRITY_ERROR');
  if(r.state==='COMMITTED'){
    if(!uuid(r.effect_id)||r.effect_version!=='1'||r.closed_epoch!==null)stop('INTEGRITY_ERROR');
  }else if(r.state==='ABORTED_FENCED'){
    if(r.effect_id!==null||r.effect_version!==null||!integer(r.closed_epoch)||BigInt(r.closed_epoch)>9007199254740991n||BigInt(r.closed_epoch)<=BigInt(r.execution_epoch))stop('INTEGRITY_ERROR');
  }else stop('INTEGRITY_ERROR');
  const digest=createHash('sha256').update(['alaxee.terminal-outcome-chain:0.1',...base.map(k=>r[k]),r.state,r.effect_id??'none',
    r.effect_version??'none',r.closed_epoch??'none'].join('\n')+'\n','utf8').digest('hex');
  if(r.terminal_digest!==digest)stop('INTEGRITY_ERROR');
  return frozen(r);
}
function code(e){if(e instanceof Guard)return e.fixedCode;if(e?.code==='42501')return 'FORBIDDEN';return 'UNAVAILABLE';}
function record(raw){
  if(!raw||typeof raw.query!=='function'||typeof raw.end!=='function')stop('UNAVAILABLE');
  const r={raw,settled:false,ended:false};
  r.query=async(sql,p)=>{const out=await raw.query(sql,p);if((sql==='COMMIT'||sql==='ROLLBACK')&&['COMMIT','ROLLBACK'].includes(out?.command))r.settled=true;return out;};
  r.end=async()=>{if(!r.ended){await raw.end();r.ended=true;}};
  return r;
}
/** Trusted fixed connectors return fresh dedicated BEGIN/context/admission-bound transactions.
 * Setup failures remain the connector's cleanup responsibility, as in PI121. No pools/local reconnect,
 * imported records, target discovery or automatic epoch upgrade. At most original local+control plus
 * ONE observer retained. A permanently unobservable observer blocks further allocation.
 * Target stamps assume the SAME live trusted servers/connector window, not independent current heads,
 * rollback-resistant storage, hostile administrator resistance or lock survival after session loss.
 */
export function createSettlementSupervisor(config){
  const cfg=data(config,['fingerprinter','connect_local','connect_control','connect_observer']);
  assert(cfg&&typeof cfg.fingerprinter?.fingerprint==='function'&&['connect_local','connect_control','connect_observer'].every(k=>typeof cfg[k]==='function'),'TRUSTED_FIXED_SETTLEMENT_CONFIG_REQUIRED');
  const {fingerprinter,connect_local,connect_control,connect_observer}=cfg;
  let mode='idle',active=false,local,control,observer,binding,captureFailure;
  // Frozen PI121 intentionally knows only its own Guard class. Preserve OUR fixed diagnostics after
  // its normal finally has settled/retained the real transactions; never bypass that cleanup.
  const capture=fn=>async(...args)=>{try{return await fn(...args);}catch(e){if(e instanceof Guard)captureFailure=e.fixedCode;throw e;}};
  async function held(){
    if(!local||local.settled||local.ended){mode='window_lost';stop('UNAVAILABLE');}
    const row=one(await local.query('SELECT * FROM pi122_local.held_terminal($1)',[local.proof.reservation_id]),['terminal',...stamps]);
    const now=stamp(Object.fromEntries(stamps.map(k=>[k,row[k]]))),p=terminal(row.terminal);
    if(!equal(now,local.identity,stamps)){mode='window_lost';stop('UNAVAILABLE');}
    if(!equal(p,local.proof,fields))stop('INTEGRITY_ERROR');
  }
  const inner=createTerminalReconciler({fingerprinter,connect_local:async b=>{
    binding=b;local=record(await connect_local(b));const r=local;
    return {query:capture(async(sql,p)=>{
      const out=await r.query(sql,p);
      if(sql==='SELECT * FROM pi121_local.read_terminal($1)'){
        const proof=terminal(one(out,fields));
        const row=one(await r.query('SELECT * FROM pi122_local.held_terminal($1)',[proof.reservation_id]),['terminal',...stamps]);
        const captured=terminal(row.terminal);if(!equal(captured,proof,fields))stop('INTEGRITY_ERROR');
        r.proof=proof;r.identity=stamp(Object.fromEntries(stamps.map(k=>[k,row[k]])));
      }
      return out;
    }),end:()=>r.end()};
  },connect_control:async b=>{
    control=record(await connect_control(b));const r=control;
    return {query:capture(async(sql,p)=>{
      if(sql==='SELECT * FROM pi121_admin.confirm_terminal($1::jsonb)'){
        r.identity=stamp(one(await r.query('SELECT * FROM pi122_control.capture_session()'),stamps));
        if(!local?.identity||r.identity.system_identifier===local.identity.system_identifier)stop('INTEGRITY_ERROR');
      }
      return r.query(sql,p);
    }),end:()=>r.end()};
  }});
  async function settleObserver(){
    if(!observer)return true;
    if(!observer.settled){try{if((await observer.query('ROLLBACK'))?.command!=='ROLLBACK')return false;}catch{return false;}}
    try{await observer.end();observer=undefined;return true;}catch{return false;}
  }
  return Object.freeze({
    async reconcile(...args){
      if(active)return pairFail('BUSY');if(mode!=='idle')return pairFail('UNAVAILABLE');
      if(args.length!==3)return pairFail('UNAVAILABLE');
      active=true;local=undefined;control=undefined;captureFailure=undefined;
      try{const out=await inner.reconcile(...args);return !out.reconciled&&captureFailure?pairFail(captureFailure):out;}
      finally{if(control&&!control.settled)mode='quarantined';active=false;}
    },
    async reobserve(...args){
      if(active)return fail('BUSY');
      if(args.length||mode!=='quarantined'||!local?.proof||!local.identity||!control?.identity)return fail('UNAVAILABLE');
      active=true;
      try{
        // Never release/reconnect local to make an observation possible. Same original xid+session ONLY.
        await held();
        if(!await settleObserver())stop('UNAVAILABLE');
        observer=record(await connect_observer(binding));
        observer.identity=stamp(one(await observer.query('SELECT * FROM pi122_control.capture_session()'),stamps));
        if(!equal(observer.identity,control.identity,['system_identifier','server_started','database_oid'])
          ||observer.identity.transaction_id===control.identity.transaction_id||observer.identity.backend_pid===control.identity.backend_pid)stop('INTEGRITY_ERROR');
        const out=one(await observer.query('SELECT * FROM pi122_control.observe_terminal($1::jsonb,$2::jsonb)',
          [JSON.stringify(local.proof),JSON.stringify(control.identity)]),['transaction_status','reservation','origin_identity','observer_identity']);
        if(!['committed','aborted'].includes(out.transaction_status)||!equal(stamp(out.origin_identity),control.identity,stamps)
          ||!equal(stamp(out.observer_identity),observer.identity,stamps))stop('INTEGRITY_ERROR');
        const r=data(out.reservation,[...fields,'reserved_xid','terminal_xid']);
        if(!r||!equal(r,local.proof,base)||!integer(r.reserved_xid)||BigInt(r.reserved_xid)>=BigInt(control.identity.transaction_id))stop('INTEGRITY_ERROR');
        if(r.state==='PENDING'){
          if(['effect_id','effect_version','closed_epoch','terminal_digest','terminal_xid'].some(k=>r[k]!==null))stop('INTEGRITY_ERROR');
        }else{
          const p=terminal(Object.fromEntries(fields.map(k=>[k,r[k]])));
          if(!equal(p,local.proof,fields)||!integer(r.terminal_xid))stop('INTEGRITY_ERROR');
        }
        // A read function result is not observer settlement. Even aborted COMMIT is NOT accepted here.
        if((await observer.query('COMMIT'))?.command!=='COMMIT')stop('UNAVAILABLE');
        control.settled=true; // Independent exact-xid status, accepted only after observer really settled.
        await observer.end();observer=undefined;
        await control.end();
        await held(); // Reject local session/transaction loss even AFTER valid control observation.
        if((await local.query('ROLLBACK'))?.command!=='ROLLBACK'){mode='window_lost';stop('UNAVAILABLE');}
        await local.end();mode='retired';
        return Object.freeze({retired:true,contract:'alaxee.settlement-observation:0.1',control_transaction:out.transaction_status.toUpperCase(),
          reservation_state:r.state,authorization_granted:false});
      }catch(e){return fail(code(e));}
      finally{
        // Unknown observation settlement retains its connection too; no additional observer until settled.
        await settleObserver();active=false;
      }
    }
  });
}
