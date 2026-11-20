/** ONE fresh owned synthetic PG. Private issue/admission binder is test TCB, NOT Auth/control DB. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {createHash} from 'node:crypto';
import {startSyntheticCluster} from '../cluster.mjs';
import {install as installLedger,reset as resetBase,F,contextA,contextB,bind,request,metadata,deadline,
  expectSql,expectSqlAction,blocked,settled,sqlError,noError,closePair,snapshot,allowSecondActor} from '../idempotency/fixtures.mjs';
export {F,contextA,contextB,bind,request,metadata,deadline,expectSql,expectSqlAction,blocked,settled,sqlError,noError,closePair,snapshot,allowSecondActor};
export const ZERO='0'.repeat(64);
export async function start(){const db=await startSyntheticCluster();try{await installLedger(db);await db.admin.query(fs.readFileSync(new URL('journal.sql',import.meta.url),'utf8'));return db;}catch(e){await db.stop();throw e;}}
export async function reset(db){
  await resetBase(db);
  for(const [i,c]of [contextA,contextB].entries()){
    await db.admin.query("INSERT INTO pi120_core.profiles VALUES ($1,$2,$3,$4,1,'synthetic-v1');",[c.owner_id,F.id(12001+i),F.id(12011+i),F.id(12021+i)]);
    await db.admin.query('INSERT INTO pi120_core.fences VALUES ($1,1)',[c.owner_id]);
    await db.admin.query("INSERT INTO pi120_core.heads VALUES ($1,0,0,repeat('0',64))",[c.owner_id]);
  }
}
// Epoch is explicitly captured by the synthetic host. NEVER look up the live fence to upgrade it.
export async function admit(db,client,context,epoch){
  const b=(await client.query('SELECT pg_backend_pid() AS pid,pg_current_xact_id()::text AS xid,session_user AS login')).rows[0];
  await db.admin.query('INSERT INTO pi120_core.admissions VALUES ($1,$2,$3,$4,$5,$6::bigint)',[b.pid,b.xid,b.login,context.owner_id,context.actor_id,epoch]);return b;
}
export async function open(db,{context=contextA,epoch=1,maintenance=false,bind_context=true,bind_admission=true}={}){
  const client=await db.connect(maintenance?'pi14_admin':'pi14_api');
  try{
    await client.query('BEGIN ISOLATION LEVEL READ COMMITTED');
    if(bind_context)await bind(db.admin,client,context,{begin:false});
    const b=bind_admission?await admit(db,client,context,epoch):(await client.query('SELECT pg_backend_pid() AS pid,pg_current_xact_id()::text AS xid')).rows[0];
    if(maintenance)await client.query('SET LOCAL ROLE pi120_maintenance');return{client,...b};
  }catch(e){await client.query('ROLLBACK');await client.end();throw e;}
}
export async function session(db,fn,options){const {client:c}=await open(db,options);try{const out=await fn(c);assert.equal((await c.query('COMMIT')).command,'COMMIT','CALLER_TRANSACTION_DID_NOT_COMMIT');return out;}catch(e){await c.query('ROLLBACK');throw e;}finally{await c.end();}}
export function host(db,options={}){const captured={...options};return fn=>session(db,fn,captured);}
// Protected synthetic issuer, not reserve/confirm/cancel. Can deliberately issue malformed test tuples.
export async function issue(db,{n=1,context=contextA,epoch=1,req=request({key:'synthetic_terminal_key_'+String(n).padStart(4,'0')}),
  fp=metadata(req,context),scope=context===contextB?F.scopeB:F.scopeA,seq,previous,reservation=F.id(12100+n),patch={}}={}){
  const p=(await db.admin.query('SELECT p.*,h.registered_seq,h.tail_digest FROM pi120_core.profiles p JOIN pi120_core.heads h USING(owner_id) WHERE p.owner_id=$1',[context.owner_id])).rows[0];
  const row={owner_id:fp.owner_id,actor_id:fp.actor_id,operation:fp.operation,fingerprint_contract:fp.fingerprint_contract,api_version:fp.api_version,key_version:fp.key_version,
    key_digest:fp.key_digest,request_digest:fp.request_digest,scope_id:scope,history_id:p.history_id,local_target_id:p.local_target_id,control_target_id:p.control_target_id,
    generation:'1',execution_epoch:String(epoch),attempt_seq:String(seq??Number(p.registered_seq)+1),reservation_id:reservation,previous_digest:previous??p.tail_digest,...patch};
  const names=Object.keys(row);assert.equal(names.length,17);return(await db.admin.query(`INSERT INTO pi120_core.issues (${names.join(',')}) VALUES (${names.map((_,i)=>'$'+(i+1)).join(',')}) RETURNING *`,Object.values(row))).rows[0];
}
export const register=async(c,r)=>(await c.query('SELECT pi120_entry.register_intent($1) AS disposition',[r.reservation_id])).rows[0].disposition;
export const apply=async(c,r,until=deadline)=>(await c.query('SELECT * FROM pi120_entry.apply_registered_probe($1,$2::timestamptz)',[r.reservation_id,until])).rows[0];
export const close=async(c,r)=>(await c.query('SELECT * FROM pi120_admin.close_intent($1)',[r.reservation_id])).rows[0];
export async function read(c,r){const rows=(await c.query('SELECT * FROM pi120_admin.read_terminal($1)',[r.reservation_id])).rows;assert.equal(rows.length,1);return rows[0];}
export async function registered(db,options={}){const r=await issue(db,options);assert.equal(await session(db,c=>register(c,r),options),'REGISTERED_IN_CALLER_TX');return r;}
export async function committed(db,options={}){const r=await registered(db,options);const out=await session(db,c=>apply(c,r),options);assert.equal(out.terminal_state,'COMMITTED');return r;}
export async function advance(db,expected=1,options={}){return session(db,async c=>(await c.query('SELECT pi120_admin.advance_fence($1,$2::bigint) AS epoch',[(options.context??contextA).owner_id,expected])).rows[0].epoch,{epoch:expected,...options,maintenance:true});}
export async function state(db){const out={};for(const t of ['profiles','fences','issues','heads','journal'])out[t]=(await db.admin.query(`SELECT * FROM pi120_core.${t} ORDER BY owner_id${['issues','journal'].includes(t)?',attempt_seq,reservation_id':''}`)).rows;
  for(const t of ['effects','used_keys'])out[t]=(await db.admin.query(`SELECT * FROM pi114_core.${t} ORDER BY owner_id,actor_id,${t==='effects'?'effect_id':'operation,key_digest'}`)).rows;return out;}
export const original=r=>Object.fromEntries(['owner_id','actor_id','operation','fingerprint_contract','api_version','key_version','key_digest','request_digest','scope_id','history_id','local_target_id','control_target_id','generation','execution_epoch','attempt_seq','reservation_id','previous_digest'].map(k=>[k,r[k]]));
// Independent explicit Node framing, identical profile to PI119 but not importing its implementation.
export function referenceDigest(j){return createHash('sha256').update(['alaxee.terminal-outcome-chain:0.1',j.owner_id,j.actor_id,j.operation,
  j.fingerprint_contract,j.api_version,j.key_version,j.key_digest,j.request_digest,j.scope_id,j.history_id,j.local_target_id,j.control_target_id,
  String(j.generation),String(j.execution_epoch),String(j.attempt_seq),j.reservation_id,j.previous_digest,j.state,j.effect_id??'none',
  j.effect_version===null?'none':String(j.effect_version),j.closed_epoch===null?'none':String(j.closed_epoch)].join('\n')+'\n','utf8').digest('hex');}
export function outcome(out,state,disposition){assert.deepEqual(Object.keys(out),['disposition','terminal_state','terminal_digest','authorization_granted']);assert.equal(out.terminal_state,state);if(disposition)assert.equal(out.disposition,disposition);assert.match(out.terminal_digest,/^[0-9a-f]{64}$/);assert.equal(out.authorization_granted,false);}
export async function withCounters(db,fn){
  await db.admin.query("CREATE SEQUENCE pi120_private.effect_attempts; CREATE SEQUENCE pi120_private.journal_attempts; CREATE FUNCTION pi120_private.count_attempt() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$ BEGIN IF TG_TABLE_NAME='effects' THEN PERFORM nextval('pi120_private.effect_attempts'); ELSE PERFORM nextval('pi120_private.journal_attempts'); END IF; RETURN NEW; END $$; REVOKE ALL ON FUNCTION pi120_private.count_attempt() FROM PUBLIC; CREATE TRIGGER count_effect BEFORE INSERT ON pi114_core.effects FOR EACH ROW EXECUTE FUNCTION pi120_private.count_attempt(); CREATE TRIGGER count_journal BEFORE INSERT OR UPDATE ON pi120_core.journal FOR EACH ROW EXECUTE FUNCTION pi120_private.count_attempt()");
  const count=async which=>{assert(['effect','journal'].includes(which));const r=(await db.admin.query(`SELECT last_value,is_called FROM pi120_private.${which}_attempts`)).rows[0];return r.is_called?Number(r.last_value):0;};
  try{return await fn({count,untouched:async()=>assert.equal(await count('effect'),0,'REJECTION_MUST_NOT_EVEN_ATTEMPT_EFFECT_INSERT')});}
  finally{await db.admin.query('DROP TRIGGER count_effect ON pi114_core.effects; DROP TRIGGER count_journal ON pi120_core.journal; DROP FUNCTION pi120_private.count_attempt(); DROP SEQUENCE pi120_private.effect_attempts,pi120_private.journal_attempts');}
}
export async function withFault(db,{deferred=false}={},fn){
  await db.admin.query(`CREATE FUNCTION pi120_private.synthetic_fault() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS $$ BEGIN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI120_SYNTHETIC_FAULT'; END $$; ${deferred?'CREATE CONSTRAINT TRIGGER synthetic_fault AFTER UPDATE ON pi120_core.journal DEFERRABLE INITIALLY DEFERRED':'CREATE TRIGGER synthetic_fault BEFORE UPDATE ON pi120_core.journal'} FOR EACH ROW EXECUTE FUNCTION pi120_private.synthetic_fault()`);
  try{return await fn();}finally{await db.admin.query('DROP TRIGGER synthetic_fault ON pi120_core.journal; DROP FUNCTION pi120_private.synthetic_fault()');}
}
// Privileged, explicit corruption of THIS disposable fixture only, never a migration/restore utility.
export async function corrupt(db,sql,params=[]){await db.admin.query('ALTER TABLE pi120_core.journal DISABLE TRIGGER journal_transition');try{await db.admin.query(sql,params);}finally{await db.admin.query('ALTER TABLE pi120_core.journal ENABLE TRIGGER journal_transition');}}
