/** New owned synthetic PGs ONLY. Fixed connectors, bridge, admission and administrators remain TCB. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import * as T from '../terminal-confirmation/fixtures.mjs';
import {createSettlementSupervisor} from './supervisor.mjs';
export * from '../terminal-confirmation/fixtures.mjs';
export async function startPair(){
  const p=await T.startPair();try{
    for(const side of ['local','control']){
      await p[side].admin.query(fs.readFileSync(new URL('identity.sql',import.meta.url),'utf8'));
      await p[side].admin.query(fs.readFileSync(new URL(side+'.sql',import.meta.url),'utf8'));
    }
    // Install counters BEFORE any long-lived proof transaction. Per-call DROP TRIGGER would need
    // AccessExclusiveLock and deadlock against the very retained readers we must test.
    for(const side of ['local','control']){
      const tables=side==='local'?[['effect','pi114_core.effects','INSERT'],['journal','pi120_core.journal','INSERT OR UPDATE']]:[['control','pi121_core.attempts','INSERT OR UPDATE']];
      for(const [name,table,events]of tables)await p[side].admin.query(`CREATE SEQUENCE pi122_private.${name}_attempts;
        CREATE FUNCTION pi122_private.count_${name}() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$ BEGIN PERFORM nextval('pi122_private.${name}_attempts'); RETURN NEW; END $$;
        REVOKE ALL ON FUNCTION pi122_private.count_${name}() FROM PUBLIC;
        CREATE TRIGGER pi122_count_${name} BEFORE ${events} ON ${table} FOR EACH ROW EXECUTE FUNCTION pi122_private.count_${name}()`);
    }
    return p;
  }catch(e){await p.stop();throw e;}
}
export async function localOpen(pair,options={}){
  const out=await T.openLocal(pair,{...options,private_role:true});
  try{await out.client.query('SET LOCAL ROLE pi122_pairer');return out;}catch(e){await T.closePair(out.client);throw e;}
}
export async function observerOpen(pair,options={}){
  const out=await T.openControl(pair,{...options,private_role:true});
  try{await out.client.query('SET LOCAL ROLE pi122_observer');return out;}catch(e){await T.closePair(out.client);throw e;}
}
export async function pairerOpen(pair,options={}){
  const out=await T.openControl(pair,{...options,private_role:true});
  try{await out.client.query('SET LOCAL ROLE pi122_pairer');return out;}catch(e){await T.closePair(out.client);throw e;}
}
export const captured=async c=>(await c.query('SELECT * FROM pi122_control.capture_session()')).rows[0];
export const observed=(c,p,i)=>c.query('SELECT * FROM pi122_control.observe_terminal($1::jsonb,$2::jsonb)',[JSON.stringify(p),JSON.stringify(i)]).then(r=>r.rows[0]);
export function harness(pair,{local_epoch=1,control_epoch=1,observer_epoch=1,bind_observer=true,observer_context,localHook,controlHook,observerHook,onConnect,endHook,fingerprint=T.fingerprinter}={}){
  const raw={local:[],control:[],observer:[]},opens={local:0,control:0,observer:0},ends={local:0,control:0,observer:0},queries=[];
  const epochs={local:local_epoch,control:control_epoch,observer:observer_epoch};
  const connect=side=>async binding=>{
    assert(Object.isFrozen(binding)&&Object.isFrozen(binding.identity)&&Object.isFrozen(binding.context.scope));
    const context={...binding.identity,credential_epoch:1,purpose:binding.context.purpose,destination_id:binding.context.destination_id,scope_kind:binding.context.scope.kind};
    for(const k of ['project_id','device_id','task_id','agent_id','model_id','tool_id'])if(binding.context.scope[k])context[k]=binding.context.scope[k];
    const open=side==='local'?localOpen:side==='control'?pairerOpen:observerOpen;
    const out=await open(pair,{context:side==='observer'?(observer_context??context):context,epoch:epochs[side],bind_admission:side==='observer'?bind_observer:true});
    const c=out.client;raw[side].push(out);opens[side]++;
    try{if(onConnect)await onConnect(side,c,out);}catch(e){await T.closePair(c);throw e;}
    const hook=side==='local'?localHook:side==='control'?controlHook:observerHook;
    return {query:(sql,p)=>{queries.push({side,sql});const next=()=>c.query(sql,p);return hook?hook(sql,p,next,c):next();},
      end:async()=>{ends[side]++;if(endHook)await endHook(side,c);else await c.end();}};
  };
  const api=createSettlementSupervisor({fingerprinter:fingerprint,connect_local:connect('local'),connect_control:connect('control'),connect_observer:connect('observer')});
  async function cleanup(pending){
    // HARNESS ONLY. Resolve original control FIRST to unblock any waiting observer, never local first.
    for(const side of ['control','observer'])for(const {client:c}of raw[side])try{await c.query('ROLLBACK');}catch{/* May be deliberately terminated/ended. */}
    if(pending)await pending;
    for(const {client:c}of raw.local)try{await c.query('ROLLBACK');}catch{/* Explicitly injected session loss. */}
    for(const side of ['observer','control','local'])for(const {client:c}of raw[side])await c.end();
  }
  return{api,raw,opens,ends,queries,cleanup};
}
// Driver fault BEFORE commands: real transaction stays live until an explicit harness settlement.
export const unknownBefore=(sql,p,next)=>{if(sql==='COMMIT'||sql==='ROLLBACK')throw Error('SYNTHETIC_SETTLEMENT_NOT_SENT');return next();};
// Both ACKs discarded, but COMMIT really executes. Later ROLLBACK does not undo the committed terminal.
export const unknownAfter=async(sql,p,next)=>{const out=await next();if(sql==='COMMIT'||sql==='ROLLBACK')throw Error('SYNTHETIC_SETTLEMENT_ACK_DISCARDED');return out;};
export const unavailable=(out,code='UNAVAILABLE')=>assert.deepEqual(out,{retired:false,code,authorization_granted:false});
export function retired(out,tx='ABORTED',state='PENDING'){
  assert.deepEqual(out,{retired:true,contract:'alaxee.settlement-observation:0.1',control_transaction:tx,reservation_state:state,authorization_granted:false});assert(Object.isFrozen(out));
}
export async function attemptCounts(pair){
  const result={};for(const[side,names]of [['local',['effect','journal']],['control',['control']]])for(const name of names){
    const r=(await pair[side].admin.query(`SELECT last_value,is_called FROM pi122_private.${name}_attempts`)).rows[0];result[name]=r.is_called?Number(r.last_value):0;
  }
  return result;
}
export async function observationCounters(pair,fn){
  const start=await attemptCounts(pair);
  return fn({unchanged:async()=>assert.deepEqual(await attemptCounts(pair),start,'OBSERVATION_MUST_NOT_ATTEMPT_EFFECT_JOURNAL_OR_CONTROL_DML'),count:async()=>(await attemptCounts(pair)).control});
}
