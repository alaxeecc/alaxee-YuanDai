/** Two NEW owned synthetic PGs only. Private admin-bound role simulation, not Auth/enrollment or recovery. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {startPair as startBase,reset as resetBase,coordinator as baseCoordinator,admit as admitLocal,advance as advanceLocal,
  F,contextA,contextB,identityA,identityB,optionsA,optionsB,request,metadata,execute,accepted,rejected,state,withContext,withAdmin,
  expectSql,expectSqlAction,latch,wait,blocked,bind,deadline,snapshot,wrapClient,maintenanceConnection,openAdmitted,withAdmitted,
  apply,settled,sqlError,withEffectCounter,closePair} from '../fencing/fixtures.mjs';
import {fingerprinter} from '../idempotency/fixtures.mjs';
import {bytes} from '../../memory-api/raw-json/fixtures.mjs';
import {createCommittedReconciler} from './reconciler.mjs';
export {F,contextA,contextB,identityA,identityB,optionsA,optionsB,request,metadata,execute,accepted,rejected,state,withContext,withAdmin,
  expectSql,expectSqlAction,latch,wait,blocked,bind,deadline,snapshot,wrapClient,maintenanceConnection,openAdmitted,withAdmitted,
  apply,settled,sqlError,withEffectCounter,closePair,advanceLocal,bytes,fingerprinter};
export async function startPair(){
  const pair=await startBase();try{
    await pair.local.admin.query(fs.readFileSync(new URL('local.sql',import.meta.url),'utf8'));
    await pair.control.admin.query(fs.readFileSync(new URL('control.sql',import.meta.url),'utf8'));return pair;
  }catch(e){await pair.stop();throw e;}
}
export async function reset(pair){await resetBase(pair);for(const c of [contextA,contextB])await withAdmin(pair.control,c,x=>x.query('INSERT INTO pi118_core.fences VALUES ($1,1)',[c.owner_id]));}
export async function admitControl(cluster,c,context,epoch){
  const b=(await c.query('SELECT pg_backend_pid() AS pid,pg_current_xact_id()::text AS xid,session_user AS login')).rows[0];
  await cluster.admin.query('INSERT INTO pi118_core.admissions VALUES ($1,$2,$3,$4,$5,$6::bigint)',[b.pid,b.xid,b.login,context.owner_id,context.actor_id,epoch]);return b;
}
export function coordinator(pair,{control_epoch=1,bind_control=true,controlWrap,...options}={}){
  const captured=control_epoch;
  return baseCoordinator(pair,{...options,controlWrap:async(c,binding)=>{
    if(bind_control)await admitControl(pair.control,c,binding.identity,captured);
    const adapted=wrapClient(c,(sql,p,next)=>{
      for(const [from,to] of [['pi115_entry.reserve_probe(','pi118_entry.reserve_admitted_probe('],['pi115_entry.confirm_probe(','pi118_entry.confirm_admitted_probe('],['pi115_entry.matches_head(','pi118_entry.matches_admitted_head(']]){
        if(sql.includes(from)){assert.equal(sql.split(from).length,2,'SYNTHETIC_CONTROL_ADAPTER_QUERY_DRIFT');return c.query(sql.replace(from,to),p);}
      }return next();
    });return controlWrap?await controlWrap(adapted,binding):adapted;
  }});
}
export async function openControl(pair,{context=contextA,epoch=1,bind_admission=true}={}){
  const client=await pair.control.connect();try{const pid=await bind(pair.control.admin,client,context);if(bind_admission)await admitControl(pair.control,client,context,epoch);return{client,pid};}
  catch(e){await client.query('ROLLBACK');await client.end();throw e;}
}
export async function withControl(pair,fn,options){const {client:c}=await openControl(pair,options);try{const v=await fn(c);assert.equal((await c.query('COMMIT')).command,'COMMIT');return v;}catch(e){await c.query('ROLLBACK');throw e;}finally{await c.end();}}
const tuple=(fp,scope,g)=>[fp.owner_id,fp.actor_id,fp.operation,fp.fingerprint_contract,fp.api_version,fp.key_version,fp.key_digest,fp.request_digest,scope,g];
export async function reserve(c,fp=metadata(),scope=F.scopeA,g='1'){return(await c.query('SELECT * FROM pi118_entry.reserve_admitted_probe($1,$2,$3,$4,$5,$6,$7,$8,$9,$10::bigint)',tuple(fp,scope,g))).rows[0];}
export async function confirm(c,r,{fp=metadata(),scope=F.scopeA,digest='a'.repeat(64)}={}){return(await c.query('SELECT * FROM pi118_entry.confirm_admitted_probe($1,$2,$3,$4,$5,$6,$7,$8,$9,$10::bigint,$11::bigint,$12,$13)',[...tuple(fp,scope,r.generation),r.control_seq,r.reservation_id,digest])).rows[0];}
export async function matches(c){return(await c.query("SELECT pi118_entry.matches_admitted_head($1,$2,$3,$4,1,0,repeat('0',64)) AS matches",[F.ownerA,F.actorA,'knowledge.propose',F.scopeA])).rows[0].matches;}
export async function controlMaintenance(pair,context=contextA){
  const client=await pair.control.connect('pi14_admin');try{await client.query('BEGIN');const pid=await bind(pair.control.admin,client,context,{begin:false});await client.query('SET LOCAL ROLE pi118_maintenance');return{client,pid};}
  catch(e){await client.query('ROLLBACK');await client.end();throw e;}
}
export async function advanceControl(pair,expected=1,context=contextA){const m=await controlMaintenance(pair,context);try{const r=(await m.client.query('SELECT pi118_admin.advance_fence($1,$2::bigint) AS epoch',[context.owner_id,expected])).rows[0].epoch;assert.equal((await m.client.query('COMMIT')).command,'COMMIT');return r;}catch(e){await m.client.query('ROLLBACK');throw e;}finally{await m.client.end();}}
export async function advanceBoth(pair,context=contextA){assert.equal(await advanceLocal(pair,1,context),'2');assert.equal(await advanceControl(pair,1,context),'2');}
export const controlFences=async pair=>(await pair.control.admin.query('SELECT * FROM pi118_core.fences ORDER BY owner_id')).rows;
export async function privateConnection(pair,side,{context=contextA,epoch=2,bind_context=true,bind_admission=true}={}){
  const cluster=pair[side],client=await cluster.connect('pi14_admin');try{await client.query('BEGIN');let pid;
    if(bind_context)pid=await bind(cluster.admin,client,context,{begin:false});
    if(bind_admission){const b=await(side==='local'?admitLocal:admitControl)(cluster,client,context,epoch);pid=b.pid;}
    await client.query('SET LOCAL ROLE pi118_reconciler');return{client,pid};
  }catch(e){await client.query('ROLLBACK');await client.end();throw e;}
}
export function reconciler(pair,{local_epoch=2,control_epoch=2,bind_local=true,bind_control=true,localWrap,controlWrap,onConnect}={}){
  const selected={local:local_epoch,control:control_epoch};
  function connector(side,wrapper,admission){return async binding=>{
    assert(Object.isFrozen(binding)&&Object.isFrozen(binding.identity)&&Object.isFrozen(binding.context)&&Object.isFrozen(binding.context.scope));
    const context={...binding.identity,credential_epoch:1,purpose:binding.context.purpose,destination_id:binding.context.destination_id,scope_kind:binding.context.scope.kind};
    for(const k of ['project_id','device_id','task_id','agent_id','model_id','tool_id'])if(binding.context.scope[k])context[k]=binding.context.scope[k];
    const {client:c}=await privateConnection(pair,side,{context,epoch:selected[side],bind_admission:admission});
    try{if(onConnect)await onConnect(side,binding);return wrapper?await wrapper(c,binding):c;}catch(e){await c.query('ROLLBACK');await c.end();throw e;}
  };}
  return createCommittedReconciler({fingerprinter,connect_local:connector('local',localWrap,bind_local),connect_control:connector('control',controlWrap,bind_control)});
}
export const reconciliationOptions=(r,scope=F.scopeA)=>({scope_id:scope,generation:Number(r.generation),control_seq:r.control_seq,reservation_id:r.reservation_id});
export const reconcile=(api,r,req=request(),identity=identityA,options=reconciliationOptions(r))=>api.reconcile(bytes(JSON.stringify(req)),identity,options);
export function reconciled(out){assert.deepEqual(out,{reconciled:true,contract:'alaxee.committed-reconciliation:0.1',outcome:'COMMITTED_CONFIRMED',authorization_granted:false});assert(Object.isFrozen(out));}
export function isolated(out,code){assert.deepEqual(out,{reconciled:false,code,authorization_granted:false});assert(Object.isFrozen(out));}
export async function committedPending(pair,{req=request(),context=contextA,scope=F.scopeA}={}){
  const fp=metadata(req,context),r=await withControl(pair,c=>reserve(c,fp,scope),{context});
  const proof=await withAdmitted(pair,c=>apply(c,r,fp,scope),{context});return{r,proof};
}
export async function readProof(c,r,fp=metadata(),scope=F.scopeA){return(await c.query('SELECT * FROM pi118_admin.read_committed_probe($1,$2,$3,$4,$5,$6,$7,$8,$9,$10::bigint,$11::bigint,$12)',[...tuple(fp,scope,r.generation),r.control_seq,r.reservation_id])).rows[0];}
export async function inspect(c,r,fp=metadata(),scope=F.scopeA){return(await c.query('SELECT * FROM pi118_admin.inspect_attempt($1,$2,$3,$4,$5,$6,$7,$8,$9,$10::bigint,$11::bigint,$12)',[...tuple(fp,scope,r.generation),r.control_seq,r.reservation_id])).rows[0];}
export async function withControlCounter(pair,fn){
  await pair.control.admin.query("CREATE SEQUENCE pi118_private.control_attempts; CREATE FUNCTION pi118_private.count_control() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$ BEGIN PERFORM nextval('pi118_private.control_attempts'); RETURN NEW; END $$; CREATE TRIGGER count_control BEFORE INSERT OR UPDATE ON pi115_core.attempts FOR EACH ROW EXECUTE FUNCTION pi118_private.count_control()");
  try{return await fn(async()=>assert.equal((await pair.control.admin.query('SELECT is_called FROM pi118_private.control_attempts')).rows[0].is_called,false,'FENCED_CALL_MUST_NOT_ATTEMPT_CONTROL_DML'));}
  finally{await pair.control.admin.query('DROP TRIGGER count_control ON pi115_core.attempts; DROP FUNCTION pi118_private.count_control(); DROP SEQUENCE pi118_private.control_attempts');}
}
