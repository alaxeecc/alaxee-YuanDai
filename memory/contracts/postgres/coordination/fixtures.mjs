/** Two fresh owned synthetic PG processes only, on the same host. Not independent failure/recovery domains. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { startSyntheticCluster } from '../cluster.mjs';
import { F,contextA,contextB,install as installData,reset as resetData,bind,withAdmin,withContext,expectSql,expectSqlAction,
  request,metadata,fingerprinter,deadline,allowSecondActor,snapshot,apply as unboundEffect,blocked } from '../idempotency/fixtures.mjs';
import { install as installControl,reset as resetControl,state as controlState,zero } from '../governance/fixtures.mjs';
import { bytes } from '../../memory-api/raw-json/fixtures.mjs';
import { createProbeCoordinator } from './coordinator.mjs';
export {F,contextA,contextB,bind,withAdmin,withContext,expectSql,expectSqlAction,request,metadata,deadline,allowSecondActor,snapshot,controlState,zero,bytes,unboundEffect,blocked,resetControl};
export const identityA=Object.freeze({owner_id:F.ownerA,actor_id:F.actorA}),identityB=Object.freeze({owner_id:F.ownerB,actor_id:F.actorB});
export const optionsA=()=>({scope_id:F.scopeA,generation:1,receipt_deadline:deadline});
export const optionsB=()=>({scope_id:F.scopeB,generation:1,receipt_deadline:deadline});
export async function startPair(){
  let local,control;
  const stop=async()=>{try{if(local)await local.stop();}finally{if(control)await control.stop();}};
  try{
    local=await startSyntheticCluster();await installData(local);await local.admin.query(fs.readFileSync(new URL('local.sql',import.meta.url),'utf8'));
    control=await startSyntheticCluster();await installControl(control);
    return {local,control,stop};
  }catch(e){await stop();throw e;}
}
export async function resetLocal(pair){
  await resetData(pair.local);
  for(const context of [contextA,contextB])await withAdmin(pair.local,context,c=>c.query('INSERT INTO pi116_core.heads VALUES ($1,1,0,$2)',[context.owner_id,zero]));
}
export async function reset(pair){await resetLocal(pair);await resetControl(pair.control);}
export function wrapClient(c,query){return {query:(sql,params)=>query(sql,params,()=>c.query(sql,params)),end:()=>c.end()};}
export function coordinator(pair,{localWrap,controlWrap,onConnect}={}){
  function connector(cluster,wrap,side){return async binding=>{
    assert(Object.isFrozen(binding)&&Object.isFrozen(binding.identity)&&Object.isFrozen(binding.context)&&Object.isFrozen(binding.context.scope));
    const c=await cluster.connect();
    try{
      const context={...binding.identity,credential_epoch:1,purpose:binding.context.purpose,destination_id:binding.context.destination_id,
        scope_kind:binding.context.scope.kind};
      for(const k of ['project_id','device_id','task_id','agent_id','model_id','tool_id'])if(binding.context.scope[k])context[k]=binding.context.scope[k];
      await bind(cluster.admin,c,context);if(onConnect)await onConnect(side,binding);
      return wrap?await wrap(c,binding):c;
    }catch(e){try{await c.query('ROLLBACK');}finally{await c.end();}throw e;}
  };}
  return createProbeCoordinator({fingerprinter,connect_local:connector(pair.local,localWrap,'local'),connect_control:connector(pair.control,controlWrap,'control')});
}
// Controlled driver-boundary response/exception faults; SQL/COMMIT is real, not a mock database.
export function breakOnce(stage,point){
  let fired=false;
  const wrapper=c=>{let current;return wrapClient(c,async(sql,params,next)=>{
    if(sql.includes('reserve_probe('))current='reserve';else if(sql.includes('apply_bound_probe('))current='local';
    else if(sql.includes('confirm_probe('))current='confirm';else if(sql.includes('matches_head('))current='gate';
    const commit=sql==='COMMIT',selected=!fired&&current===stage&&(point.startsWith('commit_')?commit:sql.startsWith('SELECT'));
    if(selected&&point.endsWith('_before')){fired=true;throw new Error('SYNTHETIC_PRIVATE_DRIVER_FAULT');}
    const result=await next();if(selected&&point.endsWith('_after')){fired=true;throw new Error('SYNTHETIC_PRIVATE_DRIVER_FAULT');}return result;
  });};
  return {options:stage==='local'?{localWrap:wrapper}:{controlWrap:wrapper},fired:()=>fired};
}
export function latch(){let release,ready;const entered=new Promise(r=>{ready=r;}),held=new Promise(r=>{release=r;});return {entered,held,release,ready};}
export async function wait(p){let timer;try{return await Promise.race([p,new Promise((_,reject)=>{timer=setTimeout(()=>reject(new assert.AssertionError({message:'EXPECTED_SYNTHETIC_HANDOFF_NOT_OBSERVED'})),2200);})]);}finally{clearTimeout(timer);}}
export const execute=(api,r=request(),identity=identityA,options=optionsA())=>api.execute(bytes(JSON.stringify(r)),identity,options);
export function accepted(result){
  assert.equal(result.coordinated,true,'EXPECTED_COORDINATED_SYNTHETIC_PROBE');assert.equal(result.authorization_granted,false);
  assert(Object.isFrozen(result)&&Object.isFrozen(result.metadata));assert.equal(result.metadata.contract,'alaxee.coordinated-probe:0.1');
  assert.equal(result.metadata.effect_version,'1');return result.metadata;
}
export function rejected(result,code){assert.deepEqual(result,{coordinated:false,code,authorization_granted:false});assert(Object.isFrozen(result));}
export async function state(pair){return {control:await controlState(pair.control),local:{
  heads:(await pair.local.admin.query('SELECT * FROM pi116_core.heads ORDER BY owner_id')).rows,
  bindings:(await pair.local.admin.query('SELECT * FROM pi116_core.bindings ORDER BY owner_id,control_seq')).rows,
  effects:(await pair.local.admin.query('SELECT * FROM pi114_core.effects ORDER BY owner_id,actor_id,effect_id')).rows,
  keys:(await pair.local.admin.query('SELECT * FROM pi114_core.used_keys ORDER BY owner_id,actor_id,operation,key_digest')).rows,
}};}
