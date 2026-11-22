/** Two NEW same-host owned PGs only. Protected bridge/binder/roles below are SYNTHETIC TCB, not Auth. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {setTimeout as delay} from 'node:timers/promises';
import {startSyntheticCluster} from '../cluster.mjs';
import {install as installLedger,reset as resetBase,withAdmin,fingerprinter} from '../idempotency/fixtures.mjs';
import * as J from '../outcome-journal/fixtures.mjs';
import {bytes} from '../../memory-api/raw-json/fixtures.mjs';
import {createTerminalReconciler} from './reconciler.mjs';
export const {F,contextA,contextB,bind,request,metadata,deadline,expectSql,expectSqlAction,blocked,settled,sqlError,noError,closePair,snapshot,allowSecondActor,
  apply,close,register,referenceDigest,original}=J;
export {bytes,fingerprinter};
export const fields=['owner_id','actor_id','operation','fingerprint_contract','api_version','key_version','key_digest','request_digest','scope_id',
  'history_id','local_target_id','control_target_id','generation','execution_epoch','attempt_seq','reservation_id','previous_digest',
  'state','effect_id','effect_version','closed_epoch','terminal_digest'];
export const proof=r=>Object.fromEntries(fields.map(k=>[k,r[k]]));
export const identity=(c=contextA)=>({owner_id:c.owner_id,actor_id:c.actor_id});
export async function startPair(){
  const local=await J.start();let control;try{
    await local.admin.query(fs.readFileSync(new URL('local.sql',import.meta.url),'utf8'));
    control=await startSyntheticCluster();await installLedger(control);await control.admin.query(fs.readFileSync(new URL('control.sql',import.meta.url),'utf8'));
    const stop=async()=>{try{await local.stop();}finally{await control.stop();}};return{local,control,stop};
  }catch(e){try{await local.stop();}finally{if(control)await control.stop();}throw e;}
}
export async function reset(pair){
  await J.reset(pair.local);await resetBase(pair.control);
  for(const context of [contextA,contextB])await withAdmin(pair.control,context,async c=>{
    const p=(await pair.local.admin.query('SELECT * FROM pi120_core.profiles WHERE owner_id=$1',[context.owner_id])).rows[0];
    await c.query('INSERT INTO pi121_core.profiles VALUES ($1,$2,$3,$4,1,$5)',[p.owner_id,p.history_id,p.local_target_id,p.control_target_id,p.key_version]);
    await c.query('INSERT INTO pi121_core.fences VALUES ($1,1)',[context.owner_id]);
    await c.query("INSERT INTO pi121_core.heads VALUES ($1,0,0,repeat('0',64))",[context.owner_id]);
  });
}
export async function admitControl(db,c,context,epoch){
  const b=(await c.query('SELECT pg_backend_pid() AS pid,pg_current_xact_id()::text AS xid,session_user AS login')).rows[0];
  await db.admin.query('INSERT INTO pi121_core.admissions VALUES ($1,$2,$3,$4,$5,$6::bigint)',[b.pid,b.xid,b.login,context.owner_id,context.actor_id,epoch]);return b;
}
export async function openControl(pair,{context=contextA,epoch=1,private_role=false,maintenance=false,bind_context=true,bind_admission=true}={}){
  const c=await pair.control.connect(private_role||maintenance?'pi14_admin':'pi14_api');try{
    await c.query('BEGIN ISOLATION LEVEL READ COMMITTED');await c.query('SET LOCAL idle_in_transaction_session_timeout=0');
    if(bind_context)await bind(pair.control.admin,c,context,{begin:false});
    const b=bind_admission?await admitControl(pair.control,c,context,epoch):(await c.query('SELECT pg_backend_pid() AS pid,pg_current_xact_id()::text AS xid')).rows[0];
    if(private_role)await c.query('SET LOCAL ROLE pi121_reconciler');if(maintenance)await c.query('SET LOCAL ROLE pi121_maintenance');return{client:c,...b};
  }catch(e){await c.query('ROLLBACK');await c.end();throw e;}
}
export async function openLocal(pair,{private_role=false,...options}={}){
  const out=await J.open(pair.local,{...options,maintenance:private_role||options.maintenance});
  await out.client.query('SET LOCAL idle_in_transaction_session_timeout=0');
  if(private_role)await out.client.query('SET LOCAL ROLE pi121_reconciler');return out;
}
async function transaction(open,fn,options){const {client:c}=await open(options);try{const value=await fn(c);assert.equal((await c.query('COMMIT')).command,'COMMIT');return value;}catch(e){await c.query('ROLLBACK');throw e;}finally{await c.end();}}
export const localSession=(p,fn,o)=>transaction(x=>openLocal(p,x),fn,o);
export const controlSession=(p,fn,o)=>transaction(x=>openControl(p,x),fn,o);
export async function reserve(c,{req=request(),context=contextA,fp=metadata(req,context),scope=context.owner_id===F.ownerB?F.scopeB:F.scopeA,execution_epoch=1}={}){
  return(await c.query('SELECT * FROM pi121_entry.reserve_probe($1,$2,$3,$4,$5,$6,$7,$8,$9,$10::bigint)',
    [fp.owner_id,fp.actor_id,fp.operation,fp.fingerprint_contract,fp.api_version,fp.key_version,fp.key_digest,fp.request_digest,scope,String(execution_epoch)])).rows[0];
}
// This bridge FIRST observes the original control reservation from ANOTHER transaction after COMMIT.
// It deliberately remains privileged test TCB, not an independently authenticated peer-COMMIT certificate.
export async function bridge(pair,r){
  const stored=(await pair.control.admin.query('SELECT r.* FROM pi121_core.attempts r JOIN pi121_core.heads h USING(owner_id) WHERE r.owner_id=$1 AND r.reservation_id=$2 AND r.state=\'PENDING\' AND r.attempt_seq=h.reserved_seq',[r.owner_id,r.reservation_id])).rows;
  assert.equal(stored.length,1,'COMMITTED_ORIGINAL_CONTROL_RESERVATION_REQUIRED');assert.deepEqual(original(stored[0]),original(r));
  const b=original(stored[0]),names=Object.keys(b);
  return(await pair.local.admin.query(`INSERT INTO pi120_core.issues (${names.join(',')}) VALUES (${names.map((_,i)=>'$'+(i+1)).join(',')}) RETURNING *`,Object.values(b))).rows[0];
}
export async function registered(pair,options={}){
  const r=await controlSession(pair,c=>reserve(c,options),options);await bridge(pair,r);
  assert.equal(await localSession(pair,c=>register(c,r),{...options,epoch:options.execution_epoch??options.epoch??1}),'REGISTERED_IN_CALLER_TX');return r;
}
export async function committed(pair,options={}){const r=await registered(pair,options);assert.equal((await localSession(pair,c=>apply(c,r),{...options,epoch:options.execution_epoch??1})).terminal_state,'COMMITTED');return r;}
export const advanceLocal=(pair,expected=1,o={})=>J.advance(pair.local,expected,o);
export const advanceControl=(pair,expected=1,o={})=>controlSession(pair,async c=>(await c.query('SELECT pi121_admin.advance_fence($1,$2::bigint) AS epoch',[(o.context??contextA).owner_id,expected])).rows[0].epoch,{...o,epoch:expected,maintenance:true});
export const read=(c,r)=>c.query('SELECT * FROM pi121_local.read_terminal($1)',[r.reservation_id]).then(r=>r.rows[0]);
export const confirm=(c,p)=>c.query('SELECT * FROM pi121_admin.confirm_terminal($1::jsonb)',[JSON.stringify(p)]).then(r=>r.rows[0]);
export async function closed(pair,options={}){const r=await registered(pair,options);await advanceLocal(pair,options.execution_epoch??1,options);
  assert.equal((await localSession(pair,c=>close(c,r),{...options,epoch:(options.execution_epoch??1)+1,maintenance:true})).terminal_state,'ABORTED_FENCED');return r;}
export async function state(pair){const local=await J.state(pair.local),control={};for(const t of ['profiles','fences','heads','attempts'])control[t]=(await pair.control.admin.query(`SELECT * FROM pi121_core.${t} ORDER BY owner_id${t==='attempts'?',attempt_seq':''}`)).rows;return{local,control};}
export function wrap(c,intercept){return{query:(sql,p)=>intercept(sql,p,()=>c.query(sql,p)),end:()=>c.end()};}
export function latch(){let ready,release;const entered=new Promise(r=>{ready=r;}),released=new Promise(r=>{release=r;});return{ready,release,entered,released};}
export const wait=p=>Promise.race([p,delay(2000,undefined,{ref:false}).then(()=>assert.fail('FIXTURE_LATCH_TIMEOUT'))]);
export function reconciler(pair,{local_epoch=1,control_epoch=1,bind_local=true,bind_control=true,localWrap,controlWrap,onConnect,fingerprint=fingerprinter}={}){
  const epochs={local:local_epoch,control:control_epoch};
  const connect=side=>async binding=>{
    assert(Object.isFrozen(binding)&&Object.isFrozen(binding.identity)&&Object.isFrozen(binding.context.scope));
    const context={...binding.identity,credential_epoch:1,purpose:binding.context.purpose,destination_id:binding.context.destination_id,scope_kind:binding.context.scope.kind};
    for(const k of ['project_id','device_id','task_id','agent_id','model_id','tool_id'])if(binding.context.scope[k])context[k]=binding.context.scope[k];
    const {client:c}=await(side==='local'?openLocal:openControl)(pair,{context,epoch:epochs[side],private_role:true,bind_admission:side==='local'?bind_local:bind_control});
    try{if(onConnect)await onConnect(side,c,binding);const wrapper=side==='local'?localWrap:controlWrap;return wrapper?await wrapper(c,binding):c;}
    catch(e){await c.query('ROLLBACK');await c.end();throw e;}
  };
  return createTerminalReconciler({fingerprinter:fingerprint,connect_local:connect('local'),connect_control:connect('control')});
}
export const options=r=>Object.fromEntries(['scope_id','history_id','local_target_id','control_target_id','generation','execution_epoch','attempt_seq','reservation_id','previous_digest'].map(k=>[k,r[k]]));
export const reconcile=(api,r,req=request(),who=identity(),o=options(r))=>api.reconcile(bytes(JSON.stringify(req)),who,o);
export function accepted(out,state='COMMITTED'){assert.deepEqual(out,{reconciled:true,contract:'alaxee.terminal-confirmation:0.1',outcome:state+'_CONFIRMED',authorization_granted:false});assert(Object.isFrozen(out));}
export function isolated(out,code){assert.deepEqual(out,{reconciled:false,code,authorization_granted:false});assert(Object.isFrozen(out));}
export async function counters(pair,fn){return J.withCounters(pair.local,async local=>{
  await pair.control.admin.query("CREATE SEQUENCE pi121_private.control_attempts; CREATE FUNCTION pi121_private.count_control() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$ BEGIN PERFORM nextval('pi121_private.control_attempts'); RETURN NEW; END $$; CREATE TRIGGER count_control BEFORE INSERT OR UPDATE ON pi121_core.attempts FOR EACH ROW EXECUTE FUNCTION pi121_private.count_control()");
  const count=async()=>{const r=(await pair.control.admin.query('SELECT last_value,is_called FROM pi121_private.control_attempts')).rows[0];return r.is_called?Number(r.last_value):0;};
  try{return await fn({...local,control:count,readonly:async()=>{await local.untouched();assert.equal(await local.count('journal'),0);}});}
  finally{await pair.control.admin.query('DROP TRIGGER count_control ON pi121_core.attempts; DROP FUNCTION pi121_private.count_control(); DROP SEQUENCE pi121_private.control_attempts');}
});}
export async function fault(pair,{deferred=true}={},fn){
  await pair.control.admin.query(`CREATE FUNCTION pi121_private.synthetic_fault() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS $$ BEGIN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI121_SYNTHETIC_FAULT'; END $$; ${deferred?'CREATE CONSTRAINT TRIGGER synthetic_fault AFTER UPDATE ON pi121_core.attempts DEFERRABLE INITIALLY DEFERRED':'CREATE TRIGGER synthetic_fault BEFORE UPDATE ON pi121_core.attempts'} FOR EACH ROW EXECUTE FUNCTION pi121_private.synthetic_fault()`);
  try{return await fn();}finally{await pair.control.admin.query('DROP TRIGGER synthetic_fault ON pi121_core.attempts; DROP FUNCTION pi121_private.synthetic_fault()');}
}
// Explicit privileged corruption ONLY in these disposable fixtures, not a migration/restore utility.
export async function corruptControl(pair,sql,params=[]){const c=pair.control.admin;await c.query('BEGIN');try{await c.query("SET LOCAL session_replication_role='replica'");await c.query(sql,params);await c.query('COMMIT');}catch(e){await c.query('ROLLBACK');throw e;}}
