/** PI-1.17 synthetic admission binder/explicit query adapter; not production enrollment or online cutover. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {closePair} from '../idempotency/fixtures.mjs';
export {closePair};
import {startPair as startBase,reset as resetBase,coordinator as baseCoordinator,wrapClient,F,contextA,contextB,identityA,identityB,
  optionsA,optionsB,request,metadata,execute,accepted,rejected,state,withContext,withAdmin,expectSql,expectSqlAction,latch,wait,blocked,bind,deadline,allowSecondActor,snapshot} from '../coordination/fixtures.mjs';
export {F,contextA,contextB,identityA,identityB,optionsA,optionsB,request,metadata,execute,accepted,rejected,state,withContext,withAdmin,expectSql,expectSqlAction,latch,wait,blocked,bind,deadline,allowSecondActor,snapshot,wrapClient};
export async function startPair(){
  const pair=await startBase();
  try{await pair.local.admin.query(fs.readFileSync(new URL('fence.sql',import.meta.url),'utf8'));return pair;}
  catch(e){await pair.stop();throw e;}
}
export async function reset(pair){
  await resetBase(pair);
  for(const c of [contextA,contextB])await withAdmin(pair.local,c,client=>client.query('INSERT INTO pi117_core.fences VALUES ($1,1)',[c.owner_id]));
}
export async function admit(cluster,c,identity,epoch){
  const b=(await c.query('SELECT pg_backend_pid() AS pid,pg_current_xact_id()::text AS xid,session_user AS login')).rows[0];
  await cluster.admin.query('INSERT INTO pi117_core.admissions VALUES ($1,$2,$3,$4,$5,$6::bigint)',[b.pid,b.xid,b.login,identity.owner_id,identity.actor_id,epoch]);return b;
}
export function coordinator(pair,{admission_epoch=1,bind_admission=true,localWrap,controlWrap,onConnect}={}){
  // The synthetic trusted host captures this independently of the user's JSON or options.
  const selected=admission_epoch;
  return baseCoordinator(pair,{controlWrap,onConnect,localWrap:async(c,binding)=>{
    if(bind_admission)await admit(pair.local,c,binding.identity,selected);
    const adapted=wrapClient(c,(sql,params,next)=>{
      if(sql.includes('pi116_entry.apply_bound_probe(')){
        assert.equal(sql.split('pi116_entry.apply_bound_probe(').length,2,'SYNTHETIC_ADAPTER_QUERY_DRIFT');
        return c.query(sql.replace('pi116_entry.apply_bound_probe(','pi117_entry.apply_admitted_probe('),params);
      }
      return next();
    });
    return localWrap?await localWrap(adapted,binding):adapted;
  }});
}
export async function maintenanceConnection(pair,context=contextA){
  const c=await pair.local.connect('pi14_admin');
  try{await c.query('BEGIN ISOLATION LEVEL READ COMMITTED');const pid=await bind(pair.local.admin,c,context,{begin:false});await c.query('SET LOCAL ROLE pi117_maintenance');return {client:c,pid};}
  catch(e){await c.query('ROLLBACK');await c.end();throw e;}
}
export async function advance(pair,expected=1,context=contextA){
  const {client:c}=await maintenanceConnection(pair,context);
  try{const value=(await c.query('SELECT pi117_admin.advance_fence($1,$2::bigint) AS epoch',[context.owner_id,expected])).rows[0].epoch;
    assert.equal((await c.query('COMMIT')).command,'COMMIT');return value;
  }catch(e){await c.query('ROLLBACK');throw e;}finally{await c.end();}
}
export async function openAdmitted(pair,{context=contextA,epoch=1,bind_admission=true}={}){
  const c=await pair.local.connect();
  try{const pid=await bind(pair.local.admin,c,context);if(bind_admission)await admit(pair.local,c,context,epoch);return {client:c,pid};}
  catch(e){await c.query('ROLLBACK');await c.end();throw e;}
}
export async function withAdmitted(pair,fn,options){
  const {client:c}=await openAdmitted(pair,options);
  try{const value=await fn(c);assert.equal((await c.query('COMMIT')).command,'COMMIT');return value;}
  catch(e){await c.query('ROLLBACK');throw e;}finally{await c.end();}
}
export async function withEffectCounter(pair,fn){
  // Nontransactional sequence detects even an INSERT subsequently rolled back by a late gate.
  // Only the test admin installs/removes this trigger in this fresh owned synthetic cluster.
  await pair.local.admin.query("CREATE SEQUENCE pi117_private.effect_attempts; CREATE FUNCTION pi117_private.count_effect() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$ BEGIN PERFORM nextval('pi117_private.effect_attempts'); RETURN NEW; END $$; CREATE TRIGGER count_effect BEFORE INSERT ON pi114_core.effects FOR EACH ROW EXECUTE FUNCTION pi117_private.count_effect()");
  try{return await fn(async()=>assert.equal((await pair.local.admin.query('SELECT is_called FROM pi117_private.effect_attempts')).rows[0].is_called,false,'FENCED_CALL_MUST_NOT_ATTEMPT_EFFECT_INSERT'));}
  finally{await pair.local.admin.query('DROP TRIGGER count_effect ON pi114_core.effects; DROP FUNCTION pi117_private.count_effect(); DROP SEQUENCE pi117_private.effect_attempts');}
}
export async function apply(c,r,fp=metadata(),scope=F.scopeA,requireExisting=false){
  return (await c.query('SELECT * FROM pi117_entry.apply_admitted_probe($1,$2,$3,$4,$5,$6,$7,$8,$9,$10::bigint,$11::bigint,$12,$13::timestamptz,$14::boolean)',[
    fp.owner_id,fp.actor_id,fp.operation,fp.fingerprint_contract,fp.api_version,fp.key_version,fp.key_digest,fp.request_digest,scope,r.generation,r.control_seq,r.reservation_id,deadline,requireExisting,
  ])).rows[0];
}
export async function fences(pair){return (await pair.local.admin.query('SELECT * FROM pi117_core.fences ORDER BY owner_id')).rows;}
export const settled=p=>p.then(value=>({value}),error=>({error}));
export function sqlError(result,code,message){assert(result.error,'EXPECTED_SQL_REJECTION');assert.equal(result.error.code,code);if(message)assert.equal(result.error.message,message);}
