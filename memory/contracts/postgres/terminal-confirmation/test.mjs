import test,{before,beforeEach,after} from 'node:test';
import assert from 'node:assert/strict';
import {F,contextA,contextB,bind,request,metadata,deadline,expectSql,expectSqlAction,blocked,settled,sqlError,noError,closePair,snapshot,allowSecondActor,
  apply,close,register,referenceDigest,original,bytes,fingerprinter,fields,proof,identity,startPair,reset,admitControl,openControl,openLocal,localSession,controlSession,
  reserve,bridge,registered,committed,advanceLocal,advanceControl,read,confirm,closed,state,wrap,latch,wait,reconciler,options,reconcile,accepted,isolated,counters,fault,corruptControl} from './fixtures.mjs';
let pair;
before(async()=>{pair=await startPair();const system=await Promise.all([pair.local,pair.control].map(db=>db.admin.query('SELECT system_identifier FROM pg_control_system()').then(r=>r.rows[0].system_identifier)));assert.notEqual(system[0],system[1]);console.log('PI121_META '+JSON.stringify({separate_system_identifiers:true,local:{engine:pair.local.engine,...pair.local.settings},control:{engine:pair.control.engine,...pair.control.settings},
  authority:'synthetic protected bridge/binder/fixed connectors and private function owners remain TCB; no Auth or remote COMMIT attestation',
  topology:'two new same-host PGs/Unix sockets, no independent recovery/permission domains or online cutover',
  scope:'new original terminal confirmation only; local terminal COMMIT precedes fresh proof lock through actual control settlement'}));});
beforeEach(async()=>reset(pair));
after(async()=>{if(pair)await pair.stop();});

test('Q01 new control reserve is durable and the paired private reader does not execute an effect',async()=>{
  const r=await registered(pair);assert.deepEqual(Object.keys(r),[...Object.keys(original(r)),'state']);const s=await state(pair);assert.equal(s.control.attempts[0].state,'PENDING');assert.equal(s.local.journal[0].state,'PENDING');assert.equal(s.local.effects.length,0);
  assert.deepEqual(original(s.control.attempts[0]),original(s.local.journal[0]));assert.equal(r.attempt_seq,'1');
});

test('Q02 committed terminal confirms exactly once without a new effect journal write or reservation',async()=>{
  const r=await committed(pair);const before=await state(pair);
  await counters(pair,async c=>{accepted(await reconcile(reconciler(pair),r));assert.equal(await c.control(),1);await c.readonly();
    accepted(await reconcile(reconciler(pair),r));assert.equal(await c.control(),1);await c.readonly();});
  const s=await state(pair);assert.deepEqual(s.local,before.local);assert.deepEqual(proof(s.control.attempts[0]),proof(s.local.journal[0]));assert.equal(s.control.heads[0].settled_seq,'1');
});

test('Q03 FORCE RLS nonlogin roles and API grants exclude private confirmation proof maintenance and effects',async()=>{
  for(const [side,names]of [['local',['pi121_reader','pi121_reconciler']],['control',['pi121_guard','pi121_auditor','pi121_reserver','pi121_confirmer','pi121_maintenance','pi121_reconciler']]]){
    const roles=(await pair[side].admin.query('SELECT rolname,rolsuper,rolbypassrls,rolcanlogin,rolcreatedb,rolcreaterole FROM pg_roles WHERE rolname=ANY($1::name[])',[names])).rows;
    assert.equal(roles.length,names.length);for(const r of roles)for(const k of ['rolsuper','rolbypassrls','rolcanlogin','rolcreatedb','rolcreaterole'])assert.equal(r[k],false);
  }
  const tables=(await pair.control.admin.query("SELECT relname,relrowsecurity,relforcerowsecurity,pg_get_userbyid(relowner) AS owner FROM pg_class WHERE relnamespace='pi121_core'::regnamespace AND relkind='r' ORDER BY relname")).rows;
  assert.deepEqual(tables.map(t=>t.relname),['admissions','attempts','fences','heads','profiles']);for(const t of tables){assert(t.relrowsecurity&&t.relforcerowsecurity);assert.equal(t.owner,'pi14_owner');}
  await controlSession(pair,async c=>{for(const sql of ['SELECT * FROM pi121_core.attempts','INSERT INTO pi121_core.admissions DEFAULT VALUES','TRUNCATE pi121_core.heads','SET ROLE pi121_confirmer','SET ROLE pi121_reconciler','SET ROLE pi121_maintenance',
    "SELECT * FROM pi121_admin.confirm_terminal('{}')",'SELECT pi121_admin.advance_fence(NULL,1)','SELECT * FROM pi114_entry.apply_probe(NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL)'])await expectSql(c,sql,[],'42501');});
  await localSession(pair,async c=>{for(const sql of ['SELECT * FROM pi121_local.read_terminal(NULL)','SET ROLE pi121_reader','SET ROLE pi121_reconciler'])await expectSql(c,sql,[],'42501');});
  for(const [side,role]of [['local','pi121_reader'],['local','pi121_reconciler'],['control','pi121_confirmer'],['control','pi121_reconciler']]){
    const r=(await pair[side].admin.query("SELECT has_function_privilege($1,'pi114_entry.apply_probe(uuid,uuid,text,text,text,text,text,text,uuid,timestamptz)','EXECUTE') AS effect,has_table_privilege($1,'pi114_core.effects','INSERT') AS insert,has_table_privilege($1,'pi114_core.used_keys','DELETE') AS delete",[role])).rows[0];
    assert.deepEqual(r,{effect:false,insert:false,delete:false});
  }
  const local=(await pair.local.admin.query("SELECT has_function_privilege('pi121_reader','pi120_admin.close_intent(uuid)','EXECUTE') AS close,has_function_privilege('pi121_reader','pi120_entry.register_intent(uuid)','EXECUTE') AS register,has_table_privilege('pi121_reader','pi120_core.issues','INSERT') AS issue")).rows[0];assert.deepEqual(local,{close:false,register:false,issue:false});
});

test('Q04 a committed strict-fenced close remains control pending until exact ABORTED confirmation COMMIT',async()=>{
  const r=await closed(pair);const before=await state(pair);assert.equal(before.control.attempts[0].state,'PENDING');assert.equal(before.local.effects.length,0);
  await controlSession(pair,c=>expectSqlAction(c,()=>reserve(c,{req:request({key:'synthetic_other_pending_0002'})}),'P0001','PI121_BUSY'));
  await counters(pair,async c=>{accepted(await reconcile(reconciler(pair,{local_epoch:2}),r),'ABORTED_FENCED');await c.readonly();assert.equal(await c.control(),1);});
  const s=await state(pair);assert.deepEqual(s.local,before.local);assert.deepEqual(proof(s.control.attempts[0]),proof(s.local.journal[0]));assert.equal(s.control.attempts[0].effect_id,null);assert.equal(s.control.attempts[0].closed_epoch,'2');
  const again=await controlSession(pair,c=>reserve(c));assert.deepEqual(original(again),original(r));assert.equal(again.state,'ABORTED_FENCED');
  const next=await controlSession(pair,c=>reserve(c,{req:request({key:'synthetic_other_pending_0002'})}));assert.equal(next.attempt_seq,'2');
});

test('Q05 commit close commit yields three continuous original attempts but only two effects in both-store alignment',async()=>{
  const a=await committed(pair);accepted(await reconcile(reconciler(pair),a));
  const req2=request({key:'synthetic_second_key_0002'}),b=await closed(pair,{req:req2});accepted(await reconcile(reconciler(pair,{local_epoch:2}),b,req2),'ABORTED_FENCED');
  const req3=request({key:'synthetic_third_key_0003'}),c=await committed(pair,{req:req3,execution_epoch:2});accepted(await reconcile(reconciler(pair,{local_epoch:2}),c,req3));
  const s=await state(pair);assert.deepEqual(s.control.attempts.map(r=>r.attempt_seq),['1','2','3']);assert.deepEqual(s.control.attempts.map(r=>r.state),['COMMITTED','ABORTED_FENCED','COMMITTED']);
  assert.equal(s.local.effects.length,2);assert.equal(s.local.used_keys.length,2);assert.deepEqual(s.control.attempts.map(proof),s.local.journal.map(proof));assert.equal(s.control.heads[0].settled_seq,'3');assert.equal(s.control.heads[0].tail_digest,s.local.heads[0].tail_digest);
});

test('Q06 missing registration or terminal never connects control or attempts replacement effects or slot clearance',async()=>{
  const r=await controlSession(pair,c=>reserve(c));let control=0;const api=reconciler(pair,{onConnect:side=>{if(side==='control')control++;}});
  await counters(pair,async c=>{
    isolated(await reconcile(api,r),'INTEGRITY_ERROR');await bridge(pair,r);assert.equal(await localSession(pair,x=>register(x,r)),'REGISTERED_IN_CALLER_TX');
    isolated(await reconcile(api,r),'INTEGRITY_ERROR');await c.untouched();assert.equal(await c.control(),0);
  });assert.equal(control,0);const s=await state(pair);assert.equal(s.control.attempts[0].state,'PENDING');assert.equal(s.control.heads[0].settled_seq,'0');assert.equal(s.local.effects.length,0);
});

test('Q07 proof waits for actual local execution COMMIT after the function has already returned',async()=>{
  const r=await registered(pair),gate=latch();let old,work,pid;try{
    old=await openLocal(pair);await apply(old.client,r);
    work=reconcile(reconciler(pair,{onConnect:async(side,c)=>{if(side==='local'){pid=(await c.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;gate.ready();}}}),r);
    await wait(gate.entered);await blocked(pair.local,pid,old.pid);assert.equal((await state(pair)).local.effects.length,0);await old.client.query('SELECT 1');await blocked(pair.local,pid,old.pid);
    await old.client.query('COMMIT');accepted(await work);assert.equal((await state(pair)).control.attempts[0].state,'COMMITTED');
  }finally{await closePair(old?.client);if(work)await work;}
});

test('Q08 actual local execution ROLLBACK leaves the original registered intent and control pending',async()=>{
  const r=await registered(pair),gate=latch();let old,work,pid,control=0;try{
    old=await openLocal(pair);await apply(old.client,r);
    work=reconcile(reconciler(pair,{onConnect:async(side,c)=>{if(side==='control')control++;else{pid=(await c.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;gate.ready();}}}),r);
    await wait(gate.entered);await blocked(pair.local,pid,old.pid);await old.client.query('ROLLBACK');isolated(await work,'INTEGRITY_ERROR');assert.equal(control,0);
    const s=await state(pair);assert.equal(s.local.journal[0].state,'PENDING');assert.equal(s.local.effects.length,0);assert.equal(s.control.attempts[0].state,'PENDING');
  }finally{await closePair(old?.client);if(work)await work;}
});

test('Q09 private proof reacquires Owner and waits for a closing terminal actual COMMIT',async()=>{
  const r=await registered(pair);await advanceLocal(pair);const gate=latch();let old,work,pid;try{
    old=await openLocal(pair,{epoch:2,maintenance:true});await close(old.client,r);
    work=reconcile(reconciler(pair,{local_epoch:2,onConnect:async(side,c)=>{if(side==='local'){pid=(await c.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;gate.ready();}}}),r);
    await wait(gate.entered);await blocked(pair.local,pid,old.pid);assert.equal((await state(pair)).local.journal[0].state,'PENDING');await old.client.query('COMMIT');accepted(await work,'ABORTED_FENCED');
  }finally{await closePair(old?.client);if(work)await work;}
});

test('Q10 closing ROLLBACK supplies no terminal proof and does not settle control despite the committed fence',async()=>{
  const r=await registered(pair);await advanceLocal(pair);const gate=latch();let old,work,pid;try{
    old=await openLocal(pair,{epoch:2,maintenance:true});await close(old.client,r);
    work=reconcile(reconciler(pair,{local_epoch:2,onConnect:async(side,c)=>{if(side==='local'){pid=(await c.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;gate.ready();}}}),r);
    await wait(gate.entered);await blocked(pair.local,pid,old.pid);await old.client.query('ROLLBACK');isolated(await work,'INTEGRITY_ERROR');
    const s=await state(pair);assert.equal(s.local.journal[0].state,'PENDING');assert.equal(s.control.attempts[0].state,'PENDING');assert.equal(s.local.effects.length,0);
  }finally{await closePair(old?.client);if(work)await work;}
});

test('Q11 control confirmation function return is not COMMIT and a real ROLLBACK retains original pending',async()=>{
  const r=await committed(pair);let l,c;try{l=await openLocal(pair,{private_role:true});const p=await read(l.client,r);c=await openControl(pair,{private_role:true});
    const out=await confirm(c.client,p);assert.equal(out.state,'COMMITTED');assert.equal((await state(pair)).control.attempts[0].state,'PENDING');
    await c.client.query('ROLLBACK');const s=await state(pair);assert.equal(s.control.heads[0].settled_seq,'0');assert.equal(s.control.attempts[0].state,'PENDING');assert.equal(s.local.effects.length,1);
  }finally{await closePair(c?.client,l?.client);}
});

test('Q12 both maintenance barriers wait through control function return and actual COMMIT while local Owner stays held',async()=>{
  const r=await committed(pair),gate=latch();let work,lm,cm,lp,cp;const pids={};try{
    work=reconcile(reconciler(pair,{onConnect:async(side,c)=>{pids[side]=(await c.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;},controlWrap:c=>wrap(c,async(sql,p,next)=>{if(sql==='COMMIT'){gate.ready();await gate.released;}return next();})}),r);
    await wait(gate.entered);lm=await openLocal(pair,{maintenance:true});cm=await openControl(pair,{maintenance:true});
    lp=settled(lm.client.query('SELECT pi120_admin.advance_fence($1,1) AS epoch',[F.ownerA]));cp=settled(cm.client.query('SELECT pi121_admin.advance_fence($1,1) AS epoch',[F.ownerA]));
    await blocked(pair.local,lm.pid,pids.local);await blocked(pair.control,cm.pid,pids.control);assert.equal((await state(pair)).control.attempts[0].state,'PENDING');
    gate.release();accepted(await work);assert.equal(noError(await lp).rows[0].epoch,'2');assert.equal(noError(await cp).rows[0].epoch,'2');
  }finally{gate.release();if(work)await work;await closePair(lm?.client,cm?.client,Promise.all([lp,cp].filter(Boolean)));}
});

test('Q13 cooperative local revocation waits until actual failed control COMMIT and observed rollback',async()=>{
  const r=await committed(pair);await fault(pair,{},async()=>{const gate=latch();let work,writer,pending,localPid;try{
    work=reconcile(reconciler(pair,{onConnect:async(side,c)=>{if(side==='local')localPid=(await c.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;},controlWrap:c=>wrap(c,async(sql,p,next)=>{if(sql==='COMMIT'){gate.ready();await gate.released;}return next();})}),r);
    await wait(gate.entered);writer=await pair.local.connect('pi14_admin');await writer.query('BEGIN');const pid=(await writer.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;
    pending=settled(writer.query('SELECT 1 FROM pi14_core.principals WHERE owner_id=$1 FOR UPDATE',[F.ownerA]));await blocked(pair.local,pid,localPid);
    gate.release();isolated(await work,'UNAVAILABLE');noError(await pending);await writer.query("UPDATE pi14_core.grants SET state='revoked' WHERE grant_id=$1",[F.grantA]);await writer.query('COMMIT');
    assert.equal((await state(pair)).control.attempts[0].state,'PENDING');
  }finally{gate.release();if(work)await work;await closePair(writer,undefined,pending);}});
});

test('Q14 discarded acknowledgment after real control COMMIT is not rolled back by a later ROLLBACK and same-original retry is safe',async()=>{
  const r=await committed(pair);let lose=true;const api=reconciler(pair,{controlWrap:c=>wrap(c,async(sql,p,next)=>{const v=await next();if(sql==='COMMIT'&&lose){lose=false;throw Error('SYNTHETIC_ACK_DISCARDED');}return v;})});
  await counters(pair,async c=>{isolated(await reconcile(api,r),'UNAVAILABLE');assert.equal((await state(pair)).control.attempts[0].state,'COMMITTED');accepted(await reconcile(api,r));await c.readonly();assert.equal(await c.control(),1);});
});

test('Q15 a driver failure before sending control COMMIT really rolls back confirmation and leaves pending BUSY',async()=>{
  const r=await committed(pair),before=await state(pair);
  await counters(pair,async c=>{isolated(await reconcile(reconciler(pair,{controlWrap:x=>wrap(x,(sql,p,next)=>{if(sql==='COMMIT')throw Error('SYNTHETIC_BEFORE_COMMIT');return next();})}),r),'UNAVAILABLE');await c.readonly();assert.equal(await c.control(),1);});
  assert.deepEqual(await state(pair),before);await controlSession(pair,c=>expectSqlAction(c,()=>reserve(c,{req:request({key:'synthetic_new_key_after_unknown'})}),'P0001','PI121_BUSY'));
});

test('Q16 actual immediate and deferred control faults roll back the terminal and head together not the existing local effect',async()=>{
  const r=await committed(pair),before=await state(pair);
  for(const deferred of [false,true])await fault(pair,{deferred},async()=>{isolated(await reconcile(reconciler(pair),r),'UNAVAILABLE');assert.deepEqual(await state(pair),before);});
});

test('Q17 a real aborted transaction COMMIT command returning ROLLBACK is never reported as confirmed',async()=>{
  const r=await committed(pair),before=await state(pair);
  isolated(await reconcile(reconciler(pair,{controlWrap:c=>wrap(c,async(sql,p,next)=>{if(sql==='COMMIT')try{await c.query('SELECT 1/0');}catch{/* Intentionally abort the actual PG transaction. */}return next();})}),r),'UNAVAILABLE');
  assert.deepEqual(await state(pair),before);
});

test('Q18 unobservable control rollback retains both connections local Owner and a fail-closed single-flight instance',async()=>{
  const r=await committed(pair);let l,c,m,pending,localPid,opens=0,ends=0;try{
    const api=reconciler(pair,{onConnect:async(side,x)=>{opens++;if(side==='local'){l=x;localPid=(await x.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;}else c=x;},
      controlWrap:x=>({query:(sql,p)=>{if(sql==='COMMIT'||sql==='ROLLBACK')throw Error('SYNTHETIC_UNOBSERVABLE_SETTLEMENT');return x.query(sql,p);},end:()=>{ends++;return x.end();}})});
    isolated(await reconcile(api,r),'UNAVAILABLE');assert.equal(ends,0);assert.equal((await state(pair)).control.attempts[0].state,'PENDING');
    m=await openLocal(pair,{maintenance:true});pending=settled(m.client.query('SELECT pi120_admin.advance_fence($1,1) AS epoch',[F.ownerA]));await blocked(pair.local,m.pid,localPid);
    isolated(await reconcile(api,r),'UNAVAILABLE');assert.equal(opens,2);await blocked(pair.local,m.pid,localPid);
    // Harness-only teardown, NOT an implementation recovery API: observe real control rollback FIRST.
    assert.equal((await c.query('ROLLBACK')).command,'ROLLBACK');await blocked(pair.local,m.pid,localPid);
    assert.equal((await l.query('ROLLBACK')).command,'ROLLBACK');assert.equal(noError(await pending).rows[0].epoch,'2');
  }finally{if(c)try{await c.query('ROLLBACK');}catch{}if(l)try{await l.query('ROLLBACK');}catch{}await closePair(m?.client,undefined,pending);if(c)await c.end();if(l)await l.end();}
});

test('Q19 all original options raw fingerprint and identity remain exact without effects or control DML on mismatch',async()=>{
  const r=await committed(pair),before=await state(pair);
  const variants=[{req:request({payload:{different:'synthetic'}})},{req:request({operation:'knowledge.revise'})},{who:{owner_id:F.ownerA,actor_id:F.actorA2}},
    ...['history_id','local_target_id','control_target_id','reservation_id','scope_id'].map(k=>({o:{[k]:F.extra}})),
    {o:{generation:'2'}},{o:{execution_epoch:'2'}},{o:{attempt_seq:'2'}},{o:{previous_digest:'a'.repeat(64)}},{o:{extra:'not_allowed'}}];
  await counters(pair,async c=>{for(const v of variants){const out=await reconcile(reconciler(pair),r,v.req??request(),v.who??identity(),{...options(r),...v.o});assert.equal(out.reconciled,false);assert(['INTEGRITY_ERROR','UNAVAILABLE','FORBIDDEN'].includes(out.code));await c.readonly();assert.equal(await c.control(),0);}});
  assert.deepEqual(await state(pair),before);
});

test('Q20 private SQL compares every original field to the committed reservation before any terminal DML',async()=>{
  const r=await committed(pair),p=proof((await state(pair)).local.journal[0]);
  // A synthetic broader current Grant permits BOTH scopes; only exact original binding may reject the changed scope.
  await pair.control.admin.query('UPDATE pi14_core.grants SET scope_id=$1 WHERE grant_id=$2',[F.scopeUser,F.grantA]);
  const changes={owner_id:F.ownerB,actor_id:F.actorA2,operation:'knowledge.revise',fingerprint_contract:'other',api_version:'9',key_version:'other',
    key_digest:'a'.repeat(64),request_digest:'b'.repeat(64),scope_id:F.scopeUser,history_id:F.extra,local_target_id:F.extra,control_target_id:F.extra,
    generation:'2',execution_epoch:'2',attempt_seq:'2',reservation_id:F.extra,previous_digest:'c'.repeat(64)};
  await counters(pair,async counter=>{await controlSession(pair,async c=>{for(const [k,v]of Object.entries(changes)){
    const bad={...p,[k]:v};bad.terminal_digest=referenceDigest(bad);await expectSqlAction(c,()=>confirm(c,bad),'P0001',k==='scope_id'?'PI121_INTEGRITY_ERROR':undefined);
  }},{private_role:true});await counter.readonly();assert.equal(await counter.control(),0);});
  assert.equal((await state(pair)).control.attempts[0].state,'PENDING');
});

test('Q21 neither terminal state nor original execution epoch key reservation or sequence can be reused or relabeled',async()=>{
  const r=await committed(pair);accepted(await reconcile(reconciler(pair),r));const p=proof((await state(pair)).local.journal[0]);
  const aborted={...p,state:'ABORTED_FENCED',effect_id:null,effect_version:null,closed_epoch:'2'};aborted.terminal_digest=referenceDigest(aborted);
  await counters(pair,async counter=>{
    await controlSession(pair,c=>expectSqlAction(c,()=>confirm(c,aborted),'P0001','PI121_INTEGRITY_ERROR'),{private_role:true});
    await controlSession(pair,async c=>{
    await expectSqlAction(c,()=>reserve(c,{execution_epoch:2}),'P0001','PI121_INTEGRITY_ERROR');
    await expectSqlAction(c,()=>reserve(c,{req:request({payload:{changed:'same_key'}})}),'P0001','PI121_IDEMPOTENCY_CONFLICT');
    const old=await reserve(c);assert.deepEqual(original(old),original(r));assert.equal(old.state,'COMMITTED');
  },{private_role:false});await counter.readonly();assert.equal(await counter.control(),0);});
});

test('Q22 exact old terminal proof cannot cross a newer control pending or current head',async()=>{
  const r=await committed(pair);accepted(await reconcile(reconciler(pair),r));const newer=await controlSession(pair,c=>reserve(c,{req:request({key:'synthetic_later_pending_0002'})}));const before=await state(pair);
  await counters(pair,async c=>{isolated(await reconcile(reconciler(pair),r),'INTEGRITY_ERROR');await c.readonly();assert.equal(await c.control(),0);});
  assert.deepEqual(await state(pair),before);assert.equal(newer.attempt_seq,'2');assert.equal(before.control.attempts[1].state,'PENDING');
});

test('Q23 an old local terminal with a later registered pending cannot even open a control confirmation connection',async()=>{
  const r=await committed(pair);accepted(await reconcile(reconciler(pair),r));await registered(pair,{req:request({key:'synthetic_later_registered_0002'})});let control=0;
  const before=await state(pair);await counters(pair,async c=>{isolated(await reconcile(reconciler(pair,{onConnect:side=>{if(side==='control')control++;}}),r),'INTEGRITY_ERROR');await c.readonly();assert.equal(await c.control(),0);});
  assert.equal(control,0);assert.deepEqual(await state(pair),before);
});

test('Q24 current local and control Grants credentials and original scope cannot be borrowed from a valid historical proof',async()=>{
  for(const [side,kind]of [['local','grant'],['control','grant'],['local','credential'],['control','credential'],['local','scope'],['control','scope']]){
    await reset(pair);const r=await committed(pair);if(kind==='grant')await pair[side].admin.query("UPDATE pi14_core.grants SET state='revoked' WHERE grant_id=$1",[F.grantA]);
    if(kind==='credential')await pair[side].admin.query('UPDATE pi14_core.actors SET credential_epoch=2 WHERE owner_id=$1 AND actor_id=$2',[F.ownerA,F.actorA]);
    if(kind==='scope')await pair[side].admin.query('UPDATE pi14_core.grants SET scope_id=$1 WHERE grant_id=$2',[F.scopeBeta,F.grantA]);
    const before=await state(pair);await counters(pair,async c=>{isolated(await reconcile(reconciler(pair),r),kind==='credential'?'UNAVAILABLE':'FORBIDDEN');await c.readonly();assert.equal(await c.control(),0);});assert.deepEqual(await state(pair),before);
  }
});

test('Q25 local and control live epochs are independent and new private permits do not upgrade the original execution epoch',async()=>{
  const r=await committed(pair),old=reconciler(pair);await advanceLocal(pair);isolated(await reconcile(old,r),'UNAVAILABLE');
  accepted(await reconcile(reconciler(pair,{local_epoch:2}),r));await advanceControl(pair);isolated(await reconcile(reconciler(pair,{local_epoch:2}),r),'UNAVAILABLE');
  accepted(await reconcile(reconciler(pair,{local_epoch:2,control_epoch:2}),r));const s=await state(pair);assert.equal(s.control.attempts[0].execution_epoch,'1');assert.equal(s.local.journal[0].execution_epoch,'1');
});

test('Q26 a control call starting before a fence advance reads live epoch only after its Owner wait',async()=>{
  let old,m,pending;await counters(pair,async counter=>{try{
    old=await openControl(pair);m=await openControl(pair,{maintenance:true});await m.client.query('SET LOCAL ROLE NONE');await m.client.query('SELECT 1 FROM pi14_core.principals WHERE owner_id=$1 FOR UPDATE',[F.ownerA]);await m.client.query('SET LOCAL ROLE pi121_maintenance');await m.client.query("SET LOCAL lock_timeout='600ms'");
    pending=settled(reserve(old.client));await blocked(pair.control,old.pid,m.pid);
    assert.equal((await m.client.query('SELECT pi121_admin.advance_fence($1,1) AS epoch',[F.ownerA])).rows[0].epoch,'2');await m.client.query('COMMIT');sqlError(await pending,'P0001','PI121_UNAVAILABLE');
    assert.equal(await counter.control(),0);await counter.readonly();
  }finally{await closePair(m?.client,old?.client,pending);}});
});

test('Q27 maintenance waits for an Owner-only holder before any fence read while another Owner reserves independently',async()=>{
  let holder,m,pending;try{
    // Hold ONLY Owner under the synthetic administrator, not a shared fence lock.
    const c=await pair.control.connect('pi14_admin');holder={client:c,pid:(await c.query('SELECT pg_backend_pid() AS pid')).rows[0].pid};await c.query('BEGIN');await c.query('SELECT 1 FROM pi14_core.principals WHERE owner_id=$1 FOR UPDATE',[F.ownerA]);
    m=await openControl(pair,{maintenance:true});pending=settled(m.client.query('SELECT pi121_admin.advance_fence($1,1) AS epoch',[F.ownerA]));await blocked(pair.control,m.pid,holder.pid);
    const b=await controlSession(pair,x=>reserve(x,{context:contextB,req:request({context:contextB})}),{context:contextB});assert.equal(b.owner_id,F.ownerB);await blocked(pair.control,m.pid,holder.pid);
    await holder.client.query('COMMIT');assert.equal(noError(await pending).rows[0].epoch,'2');
  }finally{await closePair(holder?.client,m?.client,pending);}
});

test('Q28 exact backend xid login Owner Actor admission is required by reserve and private confirmation before DML',async()=>{
  const r=await committed(pair),p=proof((await state(pair)).local.journal[0]);
  await counters(pair,async counter=>{for(const variant of ['missing','future','backend','xid','login','owner','actor'])await controlSession(pair,async c=>{
    const b=(await c.query('SELECT pg_backend_pid() AS pid,pg_current_xact_id()::text AS xid')).rows[0];
    const prefix='UPDATE pi121_core.admissions SET ',where=' WHERE backend_pid=$1 AND transaction_id=$2';
    if(variant==='missing')await c.query("SELECT set_config('alaxee.admission_epoch','1',true)");
    if(variant==='backend')await pair.control.admin.query(prefix+'backend_pid=$3'+where,[b.pid,b.xid,b.pid+100000]);
    if(variant==='xid')await pair.control.admin.query(prefix+'transaction_id=$3'+where,[b.pid,b.xid,String(BigInt(b.xid)+1n)]);
    if(variant==='login')await pair.control.admin.query(prefix+"session_login='pi14_api'"+where,[b.pid,b.xid]);
    if(variant==='owner')await pair.control.admin.query(prefix+'owner_id=$3,actor_id=$4'+where,[b.pid,b.xid,F.ownerB,F.actorB]);
    if(variant==='actor')await pair.control.admin.query(prefix+'actor_id=$3'+where,[b.pid,b.xid,F.actorA2]);
    await expectSqlAction(c,()=>confirm(c,p),'P0001','PI121_UNAVAILABLE');
    await c.query('SET LOCAL ROLE pi14_api');await expectSqlAction(c,()=>reserve(c),'P0001','PI121_UNAVAILABLE');
  },{private_role:true,epoch:variant==='future'?2:1,bind_admission:variant!=='missing'});await counter.readonly();assert.equal(await counter.control(),0);});
});

test('Q29 reused backend requires a fresh admission and unsupported isolation or read-only transactions fail closed',async()=>{
  const r=await committed(pair),p=proof((await state(pair)).local.journal[0]);const old=await openControl(pair,{private_role:true});try{
    for(const end of ['COMMIT','ROLLBACK']){await old.client.query(end);await bind(pair.control.admin,old.client,contextA);await old.client.query('SET LOCAL ROLE pi121_reconciler');
      await expectSqlAction(old.client,()=>confirm(old.client,p),'P0001','PI121_UNAVAILABLE');await old.client.query('ROLLBACK');}
  }finally{await closePair(old.client);}
  for(const mode of ['ISOLATION LEVEL REPEATABLE READ','READ ONLY']){const c=await pair.control.connect();try{
    await c.query('BEGIN '+mode);await bind(pair.control.admin,c,contextA,{begin:false});await admitControl(pair.control,c,contextA,1);
    await expectSqlAction(c,()=>reserve(c),'P0001','PI121_UNAVAILABLE');
  }finally{await closePair(c);}}
  assert.equal((await state(pair)).control.attempts[0].state,'PENDING');
});

test('Q30 same raw key has independent Owner Actor and operation namespaces without a second Owner sharing the slot',async()=>{
  for(const side of ['local','control'])await allowSecondActor(pair[side]);
  const a=await committed(pair);accepted(await reconcile(reconciler(pair),a));
  const context={...contextA,actor_id:F.actorA2},req2=request({context});const b=await committed(pair,{context,req:req2});accepted(await reconcile(reconciler(pair),b,req2,identity(context)));
  const req3=request({operation:'knowledge.revise'}),c=await committed(pair,{req:req3});accepted(await reconcile(reconciler(pair),c,req3));
  const reqB=request({context:contextB}),d=await committed(pair,{context:contextB,req:reqB});accepted(await reconcile(reconciler(pair),d,reqB,identity(contextB)));
  const s=await state(pair);assert.equal(s.local.effects.length,4);assert.equal(s.control.attempts.length,4);assert.equal(s.control.heads[0].settled_seq,'3');assert.equal(s.control.heads[1].settled_seq,'1');
  assert.equal(new Set(s.control.attempts.map(r=>r.key_digest)).size,1);
});

test('Q31 missing or corrupted control history head prefix and fully rehashed metadata isolate without repair',async()=>{
  for(const variant of ['head','digest_with_head','prefix','metadata_rehashed','missing']){
    await reset(pair);const r=await committed(pair);accepted(await reconcile(reconciler(pair),r));const p=proof((await state(pair)).control.attempts[0]);
    if(variant==='head')await corruptControl(pair,"UPDATE pi121_core.heads SET tail_digest=repeat('a',64) WHERE owner_id=$1",[F.ownerA]);
    if(variant==='digest_with_head'){await corruptControl(pair,"UPDATE pi121_core.attempts SET terminal_digest=repeat('a',64) WHERE owner_id=$1",[F.ownerA]);await corruptControl(pair,"UPDATE pi121_core.heads SET tail_digest=repeat('a',64) WHERE owner_id=$1",[F.ownerA]);}
    if(variant==='prefix'){p.previous_digest='a'.repeat(64);p.terminal_digest=referenceDigest(p);await corruptControl(pair,'UPDATE pi121_core.attempts SET previous_digest=$2,terminal_digest=$3 WHERE owner_id=$1',[F.ownerA,p.previous_digest,p.terminal_digest]);await corruptControl(pair,'UPDATE pi121_core.heads SET tail_digest=$2 WHERE owner_id=$1',[F.ownerA,p.terminal_digest]);}
    if(variant==='metadata_rehashed'){p.request_digest='b'.repeat(64);p.terminal_digest=referenceDigest(p);await corruptControl(pair,'UPDATE pi121_core.attempts SET request_digest=$2,terminal_digest=$3 WHERE owner_id=$1',[F.ownerA,p.request_digest,p.terminal_digest]);await corruptControl(pair,'UPDATE pi121_core.heads SET tail_digest=$2 WHERE owner_id=$1',[F.ownerA,p.terminal_digest]);}
    if(variant==='missing')await corruptControl(pair,'DELETE FROM pi121_core.attempts WHERE owner_id=$1',[F.ownerA]);
    const before=await state(pair);await counters(pair,async counter=>{isolated(await reconcile(reconciler(pair),r),'INTEGRITY_ERROR');await counter.readonly();assert.equal(await counter.control(),0);});assert.deepEqual(await state(pair),before);
  }
});

test('Q32 malformed private proof projections and a mismatched independent Node digest never connect control',async()=>{
  const r=await committed(pair),before=await state(pair);let control=0;
  const variants=[out=>{out.rows[0].effect_id=F.extra;},out=>{out.rows[0].terminal_digest='a'.repeat(64);},out=>{out.rows[0].closed_epoch='2';},
    out=>{out.rows[0].extra='forbidden';},out=>{delete out.rows[0].request_digest;},out=>{out.rows=[];},out=>{out.rows.push({...out.rows[0]});},
    out=>{Object.defineProperty(out.rows[0],'effect_id',{enumerable:true,get:()=>{throw Error('GETTER_MUST_NOT_EXECUTE');}});}];
  await counters(pair,async counter=>{for(const change of variants){isolated(await reconcile(reconciler(pair,{onConnect:side=>{if(side==='control')control++;},localWrap:c=>wrap(c,async(sql,p,next)=>{const out=await next();if(sql.includes('pi121_local.read_terminal'))change(out);return out;})}),r),'INTEGRITY_ERROR');await counter.readonly();assert.equal(await counter.control(),0);}});
  assert.equal(control,0);assert.deepEqual(await state(pair),before);
});

test('Q33 malformed control projections after real confirmation are rolled back and cannot authorize a synthetic success',async()=>{
  const r=await committed(pair),before=await state(pair);
  for(const change of [out=>{out.rows[0].terminal_digest='a'.repeat(64);},out=>{out.rows[0].state='ABORTED_FENCED';},out=>{delete out.rows[0].terminal_xid;},out=>{out.rows=[];},out=>{out.rows[0].extra='forbidden';}]){
    isolated(await reconcile(reconciler(pair,{controlWrap:c=>wrap(c,async(sql,p,next)=>{const out=await next();if(sql.includes('pi121_admin.confirm_terminal'))change(out);return out;})}),r),'INTEGRITY_ERROR');assert.deepEqual(await state(pair),before);
  }
});

test('Q34 raw identity and full original options are captured before await and concurrent same-instance work is BUSY',async()=>{
  const r=await committed(pair),raw=bytes(JSON.stringify(request())),who=identity(),o=options(r),gate=latch();let work,opens=0;try{
    const api=reconciler(pair,{onConnect:async side=>{opens++;if(side==='local'){gate.ready();await gate.released;}}});
    work=api.reconcile(raw,who,o);await wait(gate.entered);raw.fill(0);who.owner_id=F.ownerB;o.reservation_id=F.extra;
    isolated(await reconcile(api,r),'BUSY');assert.equal(opens,1);gate.release();accepted(await work);assert.equal(opens,2);
    const alias=request();alias.request_id=F.extra;accepted(await api.reconcile(bytes(JSON.stringify(Object.fromEntries(Object.entries(alias).reverse()))),identity(),options(r)));
  }finally{gate.release();if(work)await work;}
});

test('Q35 invalid raw missing identity accessor options and unsupported operations lease neither database nor leak arbitrary exceptions',async()=>{
  const r={scope_id:F.scopeA,history_id:F.extra,local_target_id:F.itemA,control_target_id:F.itemB,generation:'1',execution_epoch:'1',attempt_seq:'1',reservation_id:F.other,previous_digest:'0'.repeat(64)};
  let opens=0;const api=reconciler(pair,{onConnect:()=>{opens++;}}),raw=bytes(JSON.stringify(request()));
  for(const value of [bytes('{'),bytes('{"api_version":"0.1","api_version":"0.1"}'),Buffer.from([0xff])])isolated(await api.reconcile(value,identity(),r),'INVALID_REQUEST');
  isolated(await api.reconcile(raw,null,r),'UNAVAILABLE');const accessor={...r};Object.defineProperty(accessor,'scope_id',{enumerable:true,get:()=>{throw Error('MUST_NOT_EXECUTE');}});isolated(await api.reconcile(raw,identity(),accessor),'UNAVAILABLE');
  for(const op of ['knowledge.review','knowledge.deprecate','knowledge.delete','consent.revoke','source.pause'])isolated(await api.reconcile(bytes(JSON.stringify(request({operation:op}))),identity(),r),'OPERATION_DISABLED');
  const bad=reconciler(pair,{onConnect:()=>{opens++;},fingerprint:{fingerprint(){throw Error('PRIVATE_DIAGNOSTIC_MUST_NOT_LEAK');}}});isolated(await bad.reconcile(raw,identity(),r),'UNAVAILABLE');assert.equal(opens,0);
});

test('Q36 eight aborted attempts exhaust the profile even with zero effects and original keys remain readable at the bound',async()=>{
  let first;for(let n=1;n<=8;n++){
    const req=request({key:'synthetic_bound_key_'+String(n).padStart(4,'0')}),r=await closed(pair,{req,execution_epoch:n});if(n===1)first={r,req};
    accepted(await reconcile(reconciler(pair,{local_epoch:n+1}),r,req),'ABORTED_FENCED');
  }
  const s=await state(pair);assert.equal(s.local.effects.length,0);assert.equal(s.control.attempts.length,8);assert.equal(s.control.heads[0].settled_seq,'8');assert.equal(s.local.heads[0].terminal_seq,'8');
  await controlSession(pair,async c=>{await expectSqlAction(c,()=>reserve(c,{req:request({key:'synthetic_ninth_attempt_0009'}),execution_epoch:9}),'P0001','PI121_BOUND_EXCEEDED');const old=await reserve(c,{req:first.req});assert.deepEqual(original(old),original(first.r));});
});

test('Q37 an uncommitted control reservation cannot be bridged or confirmed in its own transaction',async()=>{
  const open=await openControl(pair,{maintenance:true});try{
    await open.client.query('SET LOCAL ROLE pi14_api');const r=await reserve(open.client);await assert.rejects(()=>bridge(pair,r),e=>e instanceof assert.AssertionError&&e.message.includes('COMMITTED_ORIGINAL_CONTROL_RESERVATION_REQUIRED'));
    const p={...proof(r),state:'ABORTED_FENCED',effect_id:null,effect_version:null,closed_epoch:'2'};p.terminal_digest=referenceDigest(p);await open.client.query('SET LOCAL ROLE pi121_reconciler');
    await expectSqlAction(open.client,()=>confirm(open.client,p),'P0001','PI121_RESERVATION_NOT_SETTLED');assert.equal((await state(pair)).local.issues.length,0);assert.equal((await state(pair)).control.attempts.length,0);
  }finally{await closePair(open.client);}
});

test('Q38 control SQL and independent Node bind all twenty-one terminal framing fields and epoch maintenance is conditional bounded and rollback safe',async()=>{
  const r=await committed(pair),p=proof((await state(pair)).local.journal[0]);
  const changes={owner_id:F.ownerB,actor_id:F.actorA2,operation:'knowledge.revise',fingerprint_contract:'other',api_version:'2',key_version:'other',key_digest:'a'.repeat(64),request_digest:'b'.repeat(64),scope_id:F.scopeBeta,
    history_id:F.extra,local_target_id:F.extra,control_target_id:F.extra,generation:'2',execution_epoch:'2',attempt_seq:'2',reservation_id:F.extra,previous_digest:'c'.repeat(64),state:'ABORTED_FENCED',effect_id:F.extra,effect_version:'2',closed_epoch:'2'};
  for(const [k,v]of Object.entries(changes)){const q={...p,[k]:v};const digest=(await pair.control.admin.query('SELECT pi121_private.terminal_digest(jsonb_populate_record(NULL::pi121_core.attempts,$1::jsonb)) AS digest',[JSON.stringify(q)])).rows[0].digest;assert.equal(digest,referenceDigest(q));assert.notEqual(digest,referenceDigest(p));}
  await controlSession(pair,async c=>{await expectSql(c,'SELECT pi121_admin.advance_fence($1,2)',[F.ownerA],'P0001','PI121_FENCE_CONFLICT');await expectSql(c,'SELECT pi121_admin.advance_fence($1,1)',[F.ownerB],'P0001','PI121_UNAVAILABLE');},{maintenance:true});
  const m=await openControl(pair,{maintenance:true});try{assert.equal((await m.client.query('SELECT pi121_admin.advance_fence($1,1) AS epoch',[F.ownerA])).rows[0].epoch,'2');await m.client.query('ROLLBACK');}finally{await closePair(m.client);}
  assert.equal((await state(pair)).control.fences[0].admission_epoch,'1');
  const admin=pair.control.admin;await admin.query('BEGIN');try{for(const sql of ['UPDATE pi121_core.fences SET admission_epoch=1 WHERE owner_id=$1','UPDATE pi121_core.fences SET admission_epoch=3 WHERE owner_id=$1','DELETE FROM pi121_core.fences WHERE owner_id=$1'])await expectSql(admin,sql,[F.ownerA],'23514','PI121_FENCE_NOT_MONOTONIC');}finally{await admin.query('ROLLBACK');}
  await corruptControl(pair,'UPDATE pi121_core.fences SET admission_epoch=9007199254740991 WHERE owner_id=$1',[F.ownerA]);
  await controlSession(pair,c=>expectSql(c,'SELECT pi121_admin.advance_fence($1,9007199254740991)',[F.ownerA],'22023','PI121_INVALID_EPOCH'),{maintenance:true,epoch:'9007199254740991'});
});

test('Q39 privileged whole-fixture reset permits same-key reexecution despite internally valid histories as a missing-currentness counterexample',async()=>{
  const a=await committed(pair);accepted(await reconcile(reconciler(pair),a));const old=await state(pair);await reset(pair);
  const b=await committed(pair);accepted(await reconcile(reconciler(pair),b));const now=await state(pair);
  assert.equal(a.key_digest,b.key_digest);assert.equal(a.attempt_seq,b.attempt_seq);assert.equal(a.history_id,b.history_id);assert.notEqual(a.reservation_id,b.reservation_id);
  assert.notEqual(old.local.effects[0].effect_id,now.local.effects[0].effect_id);assert.equal(now.control.heads[0].tail_digest,referenceDigest(now.local.journal[0]));
  // This is explicitly NOT restore/anti-rollback acceptance: no external current head exists here.
});

test('Q40 trusted private caller can forge a hash-valid peer outcome but the paired path refuses missing local proof',async()=>{
  const r=await controlSession(pair,c=>reserve(c)),p={...proof(r),state:'ABORTED_FENCED',effect_id:null,effect_version:null,closed_epoch:'2'};p.terminal_digest=referenceDigest(p);
  const out=await controlSession(pair,c=>confirm(c,p),{private_role:true});assert.equal(out.state,'ABORTED_FENCED');assert.equal((await state(pair)).local.journal.length,0);
  let control=0;isolated(await reconcile(reconciler(pair,{onConnect:side=>{if(side==='control')control++;}}),r),'INTEGRITY_ERROR');assert.equal(control,0);
  // Limitation evidence, NOT genuine local closure: control SQL trusts its private host, not a signature.
});

test('Q41 original rows profiles and heads cannot be rewritten and a dangling reserved head fails at actual COMMIT',async()=>{
  const r=await committed(pair);accepted(await reconcile(reconciler(pair),r));const before=await state(pair),c=pair.control.admin;
  await c.query('BEGIN');try{
    await bind(c,c,contextA,{begin:false});
    await expectSql(c,"UPDATE pi121_core.attempts SET request_digest=repeat('a',64) WHERE owner_id=$1",[F.ownerA],'23514','PI121_ATTEMPT_IMMUTABLE');
    await expectSql(c,'DELETE FROM pi121_core.attempts WHERE owner_id=$1',[F.ownerA],'23514','PI121_ATTEMPT_IMMUTABLE');
    await expectSql(c,'UPDATE pi121_core.profiles SET generation=1 WHERE owner_id=$1',[F.ownerA],'23514','PI121_FIXED_PROFILE');
    await expectSql(c,'UPDATE pi121_core.heads SET reserved_seq=3 WHERE owner_id=$1',[F.ownerA],'23514','PI121_HEAD_NOT_MONOTONIC');
    await c.query('UPDATE pi121_core.heads SET reserved_seq=2 WHERE owner_id=$1',[F.ownerA]);
    await assert.rejects(()=>c.query('COMMIT'),e=>e.code==='P0001'&&e.message==='PI121_INTEGRITY_ERROR');
  }finally{await c.query('ROLLBACK');}
  assert.deepEqual(await state(pair),before);
});

test('Q42 private SQL rejects incomplete invalid and nonterminal proofs before DML and paired gates require both admissions',async()=>{
  const r=await committed(pair),p=proof((await state(pair)).local.journal[0]);
  await counters(pair,async counter=>{await controlSession(pair,async c=>{
    for(const patch of [{state:'PENDING',effect_id:null,effect_version:null},{state:'ABORTED_FENCED',effect_id:null,effect_version:null,closed_epoch:'1'},
      {effect_id:null},{effect_version:'2'},{closed_epoch:'2'},{state:'ABORTED_FENCED',effect_id:null,effect_version:null,closed_epoch:'9007199254740992'}]){
      const q={...p,...patch};q.terminal_digest=referenceDigest(q);await expectSqlAction(c,()=>confirm(c,q),'P0001','PI121_INTEGRITY_ERROR');
    }
    const missing={...p};delete missing.request_digest;
    for(const q of [null,{},missing,{...p,extra:'forbidden'}])await expectSqlAction(c,()=>confirm(c,q),'22023','PI121_INVALID_PROOF');
    await expectSqlAction(c,()=>confirm(c,{...p,terminal_digest:'a'.repeat(64)}),'P0001','PI121_INTEGRITY_ERROR');
  },{private_role:true});
    isolated(await reconcile(reconciler(pair,{bind_local:false}),r),'UNAVAILABLE');isolated(await reconcile(reconciler(pair,{bind_control:false}),r),'UNAVAILABLE');
    await counter.readonly();assert.equal(await counter.control(),0);
  });assert.equal((await state(pair)).control.attempts[0].state,'PENDING');
});
