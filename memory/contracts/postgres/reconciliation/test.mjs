import test,{before,beforeEach,after} from 'node:test';
import assert from 'node:assert/strict';
import {allowSecondActor} from '../idempotency/fixtures.mjs';
import {F,contextA,contextB,identityA,identityB,optionsA,optionsB,request,metadata,execute,accepted,rejected,state,withContext,withAdmin,
  expectSql,expectSqlAction,latch,wait,blocked,bind,deadline,snapshot,wrapClient,maintenanceConnection,openAdmitted,withAdmitted,
  apply,settled,sqlError,withEffectCounter,closePair,advanceLocal,bytes,startPair,reset,coordinator,openControl,withControl,reserve,confirm,matches,
  controlMaintenance,advanceControl,advanceBoth,controlFences,privateConnection,reconciler,reconciliationOptions,reconcile,reconciled,isolated,
  committedPending,readProof,inspect,withControlCounter,admitControl} from './fixtures.mjs';
let pair;
before(async()=>{pair=await startPair();console.log('PI118_META '+JSON.stringify({local:{engine:pair.local.engine,...pair.local.settings},control:{engine:pair.control.engine,...pair.control.settings},
  authority:'synthetic admin-bound private reconciler/context/admissions, not Auth/enrollment or remote commit attestation',
  scope:'control admission barrier and existing-commit-only reconciliation; no cancellation, new reservation or effect execution',
  topology:'two fresh same-host PG processes, overlays before requests; not independent recovery domains or online cutover'}));});
beforeEach(async()=>reset(pair));
after(async()=>{if(pair)await pair.stop();});

test('R01 private proof roles have no effect execution or DML and old control entries cannot bypass FORCE RLS gates',async()=>{
  for(const [side,names]of [['local',['pi118_reader','pi118_reconciler']],['control',['pi118_gate','pi118_inspector','pi118_maintenance','pi118_reconciler']]]){
    const roles=(await pair[side].admin.query('SELECT rolname,rolsuper,rolbypassrls,rolcanlogin,rolcreatedb,rolcreaterole FROM pg_roles WHERE rolname=ANY($1::name[]) ORDER BY rolname',[names])).rows;
    assert.equal(roles.length,names.length);for(const r of roles)for(const k of ['rolsuper','rolbypassrls','rolcanlogin','rolcreatedb','rolcreaterole'])assert.equal(r[k],false);
  }
  const tables=(await pair.control.admin.query("SELECT relname,relrowsecurity,relforcerowsecurity FROM pg_class WHERE relnamespace='pi118_core'::regnamespace AND relkind='r' ORDER BY relname")).rows;
  assert.deepEqual(tables.map(r=>r.relname),['admissions','fences']);for(const t of tables)assert(t.relrowsecurity&&t.relforcerowsecurity);
  await withContext(pair.control,contextA,async c=>{for(const sql of ['SELECT * FROM pi118_core.admissions','INSERT INTO pi118_core.admissions DEFAULT VALUES','UPDATE pi118_core.fences SET admission_epoch=2','TRUNCATE pi118_core.fences',
    'SET ROLE pi118_gate','SET ROLE pi118_maintenance','SET ROLE pi118_inspector','SET ROLE pi118_reconciler','SELECT pi118_admin.advance_fence(NULL,1)',
    'SELECT * FROM pi118_admin.inspect_attempt(NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL)',
    'SELECT * FROM pi115_entry.reserve_probe(NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL)',
    'SELECT * FROM pi115_entry.confirm_probe(NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL)',
    'SELECT pi115_entry.matches_head(NULL,NULL,NULL,NULL,NULL,NULL,NULL)'])await expectSql(c,sql,[],'42501');});
  await withContext(pair.local,contextA,async c=>{await expectSql(c,'SELECT * FROM pi118_admin.read_committed_probe(NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL)',[],'42501');await expectSql(c,'SET ROLE pi118_reconciler',[],'42501');});
  const rights=(await pair.local.admin.query("SELECT has_function_privilege('pi118_reader','pi116_entry.apply_bound_probe(uuid,uuid,text,text,text,text,text,text,uuid,bigint,bigint,uuid,timestamptz,boolean)','EXECUTE') AS execute,has_table_privilege('pi118_reader','pi114_core.effects','INSERT') AS insert,has_table_privilege('pi118_reader','pi114_core.used_keys','DELETE') AS delete,has_table_privilege('pi118_reader','pi116_core.bindings','UPDATE') AS update")).rows[0];
  assert.deepEqual(rights,{execute:false,insert:false,delete:false,update:false});
});

test('R02 explicit dual-side adapters preserve ordinary coordination without changing its original effect or generation',async()=>{
  const api=coordinator(pair),first=accepted(await execute(api));assert.deepEqual(accepted(await execute(api)),first);
  const s=await state(pair);assert.equal(s.local.effects.length,1);assert.equal(s.control.attempts[0].state,'confirmed');assert.equal(s.local.heads[0].generation,'1');assert.equal(s.control.heads[0].generation,'1');
});

test('R03 after both committed barriers a committed pending is exactly confirmed with no new effect or client receipt',async()=>{
  const {r,proof}=await committedPending(pair);await advanceBoth(pair);const before=await state(pair);
  assert.equal(before.control.attempts[0].state,'pending');
  await withEffectCounter(pair,async untouched=>{reconciled(await reconcile(reconciler(pair),r));await untouched();reconciled(await reconcile(reconciler(pair),r));await untouched();});
  const s=await state(pair);assert.deepEqual(s.local,before.local);assert.equal(s.control.attempts[0].state,'confirmed');assert.equal(s.control.attempts[0].reservation_id,r.reservation_id);
  assert.equal(s.control.attempts[0].commit_digest,proof.commit_digest);assert.equal(s.control.heads[0].last_seq,'1');assert.equal(s.control.heads[0].confirmed_seq,'1');assert.equal(s.local.effects.length,1);
});

test('R04 missing local proof never rents control or attempts execution confirmation or a new reservation',async()=>{
  const r=await withControl(pair,c=>reserve(c));await advanceBoth(pair);const before=await state(pair);let control=0;
  await withEffectCounter(pair,async untouched=>{await withControlCounter(pair,async unmodified=>{
    isolated(await reconcile(reconciler(pair,{onConnect:side=>{if(side==='control')control++;}}),r),'INTEGRITY_ERROR');await untouched();await unmodified();
  });});assert.equal(control,0);assert.deepEqual(await state(pair),before);assert.equal(before.control.attempts[0].state,'pending');
});

test('R05 control fence-first COMMIT rejects an old waiting reservation before any control INSERT attempt',async()=>{
  let old,m,pending;await withControlCounter(pair,async untouched=>{try{
    old=await openControl(pair);m=await controlMaintenance(pair);assert.equal((await m.client.query('SELECT pi118_admin.advance_fence($1,1) AS epoch',[F.ownerA])).rows[0].epoch,'2');
    pending=settled(reserve(old.client));await blocked(pair.control,old.pid,m.pid);assert.equal((await controlFences(pair))[0].admission_epoch,'1');
    await m.client.query('COMMIT');sqlError(await pending,'P0001','PI118_UNAVAILABLE');await untouched();assert.equal((await state(pair)).control.attempts.length,0);
  }finally{await closePair(m?.client,old?.client,pending);}});
});

test('R06 rollback of the uncommitted control barrier lets the old waiting reservation use the unchanged epoch',async()=>{
  let old,m,pending;try{old=await openControl(pair);m=await controlMaintenance(pair);await m.client.query('SELECT pi118_admin.advance_fence($1,1)',[F.ownerA]);
    pending=settled(reserve(old.client));await blocked(pair.control,old.pid,m.pid);await m.client.query('ROLLBACK');const result=await pending;
    assert.equal(result.error,undefined);assert.equal(result.value.disposition,'RESERVED_LOCAL');assert.equal((await old.client.query('COMMIT')).command,'COMMIT');
    assert.equal((await controlFences(pair))[0].admission_epoch,'1');assert.equal((await state(pair)).control.attempts[0].state,'pending');
  }finally{await closePair(m?.client,old?.client,pending);}
});

test('R07 an old reservation holder keeps maintenance waiting until its real COMMIT and pending remains durable',async()=>{
  let old,m,pending;try{old=await openControl(pair);const r=await reserve(old.client);m=await controlMaintenance(pair);
    pending=settled(m.client.query('SELECT pi118_admin.advance_fence($1,1) AS epoch',[F.ownerA]));await blocked(pair.control,m.pid,old.pid);
    assert.equal((await state(pair)).control.attempts.length,0);await old.client.query('SELECT 1');await blocked(pair.control,m.pid,old.pid);
    await old.client.query('COMMIT');assert.equal((await pending).value.rows[0].epoch,'2');await m.client.query('COMMIT');
    const s=await state(pair);assert.equal(s.control.attempts[0].state,'pending');assert.equal(s.control.attempts[0].reservation_id,r.reservation_id);assert.equal(s.local.effects.length,0);
  }finally{await closePair(old?.client,m?.client,pending);}
});

test('R08 an old confirmer already holding Owner may COMMIT before maintenance which must preserve its exact confirmation',async()=>{
  const {r,proof}=await committedPending(pair);let old,m,pending;try{old=await openControl(pair);const confirmed=await confirm(old.client,r,{digest:proof.commit_digest});
    assert.equal(confirmed.disposition,'CONFIRMED_LOCAL');m=await controlMaintenance(pair);pending=settled(m.client.query('SELECT pi118_admin.advance_fence($1,1) AS epoch',[F.ownerA]));
    await blocked(pair.control,m.pid,old.pid);assert.equal((await state(pair)).control.attempts[0].state,'pending');
    await old.client.query('COMMIT');assert.equal((await pending).value.rows[0].epoch,'2');await m.client.query('COMMIT');
    const s=await state(pair);assert.equal(s.control.attempts[0].state,'confirmed');assert.equal(s.control.attempts[0].commit_digest,proof.commit_digest);assert.equal(s.local.effects[0].effect_id,proof.effect_id);
    await advanceLocal(pair);reconciled(await reconcile(reconciler(pair),r));
  }finally{await closePair(old?.client,m?.client,pending);}
});

test('R09 actual ROLLBACK of an old confirmer releases maintenance but does not erase the original pending or local COMMIT',async()=>{
  const {r,proof}=await committedPending(pair);let old,m,pending;try{old=await openControl(pair);await confirm(old.client,r,{digest:proof.commit_digest});
    m=await controlMaintenance(pair);pending=settled(m.client.query('SELECT pi118_admin.advance_fence($1,1) AS epoch',[F.ownerA]));await blocked(pair.control,m.pid,old.pid);
    await old.client.query('ROLLBACK');assert.equal((await pending).value.rows[0].epoch,'2');await m.client.query('COMMIT');
    const s=await state(pair);assert.equal(s.control.attempts[0].state,'pending');assert.equal(s.control.attempts[0].reservation_id,r.reservation_id);assert.equal(s.local.effects[0].effect_id,proof.effect_id);
    await advanceLocal(pair);reconciled(await reconcile(reconciler(pair),r));
  }finally{await closePair(old?.client,m?.client,pending);}
});

test('R10 a control statement starting before maintenance changes the fence must read it after Owner acquisition',async()=>{
  let old,m,pending;await withControlCounter(pair,async untouched=>{try{
    old=await openControl(pair);m=await controlMaintenance(pair);await m.client.query('SELECT 1 FROM pi14_core.principals WHERE owner_id=$1 FOR UPDATE',[F.ownerA]);await m.client.query("SET LOCAL lock_timeout='600ms'");
    pending=settled(reserve(old.client));await blocked(pair.control,old.pid,m.pid);
    const changed=await settled(m.client.query('SELECT pi118_admin.advance_fence($1,1) AS epoch',[F.ownerA]));assert.equal(changed.error,undefined,'CONTROL_FENCER_MUST_NOT_WAIT_ON_LATE_OLD_READER');
    assert.equal(changed.value.rows[0].epoch,'2');await m.client.query('COMMIT');sqlError(await pending,'P0001','PI118_UNAVAILABLE');await untouched();
  }finally{await closePair(m?.client,old?.client,pending);}});
});

test('R11 missing forged future or wrong backend xid login Owner and Actor control admissions cannot authorize DML',async()=>{
  await withControlCounter(pair,async untouched=>{
    for(const variant of ['missing','future','backend','xid','login','owner','actor'])await withControl(pair,async c=>{
      const b=(await c.query('SELECT pg_backend_pid() AS pid,pg_current_xact_id()::text AS xid')).rows[0];
      if(variant==='missing')await c.query("SELECT set_config('alaxee.admission_epoch','1',true)");
      if(variant==='backend')await pair.control.admin.query('UPDATE pi118_core.admissions SET backend_pid=$3 WHERE backend_pid=$1 AND transaction_id=$2',[b.pid,b.xid,b.pid+100000]);
      if(variant==='xid')await pair.control.admin.query('UPDATE pi118_core.admissions SET transaction_id=$3 WHERE backend_pid=$1 AND transaction_id=$2',[b.pid,b.xid,String(BigInt(b.xid)+1n)]);
      if(variant==='login')await pair.control.admin.query("UPDATE pi118_core.admissions SET session_login='pi14_admin' WHERE backend_pid=$1 AND transaction_id=$2",[b.pid,b.xid]);
      if(variant==='owner')await pair.control.admin.query('UPDATE pi118_core.admissions SET owner_id=$3,actor_id=$4 WHERE backend_pid=$1 AND transaction_id=$2',[b.pid,b.xid,F.ownerB,F.actorB]);
      if(variant==='actor')await pair.control.admin.query('UPDATE pi118_core.admissions SET actor_id=$3 WHERE backend_pid=$1 AND transaction_id=$2',[b.pid,b.xid,F.actorA2]);
      await expectSqlAction(c,()=>reserve(c),'P0001','PI118_UNAVAILABLE');
    },{bind_admission:variant!=='missing',epoch:variant==='future'?2:1});
    await untouched();
  });assert.equal((await state(pair)).control.attempts.length,0);
});

test('R12 a reused backend needs a new control admission after either COMMIT or ROLLBACK',async()=>{
  const c=await pair.control.connect();try{await withControlCounter(pair,async untouched=>{try{
    for(const end of ['COMMIT','ROLLBACK']){await bind(pair.control.admin,c,contextA);const b=await admitControl(pair.control,c,contextA,1);await c.query(end);
      await bind(pair.control.admin,c,contextA);const now=(await c.query('SELECT pg_backend_pid() AS pid,pg_current_xact_id()::text AS xid')).rows[0];assert.equal(now.pid,b.pid);assert.notEqual(now.xid,b.xid);
      await expectSqlAction(c,()=>reserve(c),'P0001','PI118_UNAVAILABLE');await c.query('ROLLBACK');}
    await untouched();
  }finally{await c.query('ROLLBACK');}});}finally{await c.query('ROLLBACK');await c.end();}
});

test('R13 control maintenance is conditional monotonic rollback safe and cannot use another Owner context',async()=>{
  const m=await controlMaintenance(pair);try{
    for(const n of [null,'0','-1','9007199254740991','9007199254740992'])await expectSql(m.client,'SELECT pi118_admin.advance_fence($1,$2::bigint)',[F.ownerA,n],'22023','PI118_INVALID_EPOCH');
    await expectSql(m.client,'SELECT pi118_admin.advance_fence($1,2)',[F.ownerA],'P0001','PI118_FENCE_CONFLICT');
    await expectSql(m.client,'SELECT pi118_admin.advance_fence($1,1)',[F.ownerB],'P0001','PI118_UNAVAILABLE');
  }finally{await m.client.query('ROLLBACK');await m.client.end();}
  await withAdmin(pair.control,contextA,async c=>{
    for(const n of ['1','3','0'])await expectSql(c,'UPDATE pi118_core.fences SET admission_epoch=$2::bigint WHERE owner_id=$1',[F.ownerA,n],'23514','PI118_FENCE_NOT_MONOTONIC');
    await expectSql(c,'DELETE FROM pi118_core.fences WHERE owner_id=$1',[F.ownerA],'23514','PI118_FENCE_IMMUTABLE');
    await expectSql(c,'UPDATE pi118_core.fences SET owner_id=$2 WHERE owner_id=$1',[F.ownerA,F.ownerB],'23514','PI118_FENCE_NOT_MONOTONIC');
  });assert.equal(await advanceControl(pair),'2');await assert.rejects(()=>advanceControl(pair),e=>e.code==='P0001'&&e.message==='PI118_FENCE_CONFLICT');assert.equal((await controlFences(pair))[0].admission_epoch,'2');
});

test('R14 competing control maintenance serializes conditionally while an unrelated Owner continues normally',async()=>{
  let first,second,pending;try{first=await controlMaintenance(pair);second=await controlMaintenance(pair);
    assert.equal((await first.client.query('SELECT pi118_admin.advance_fence($1,1) AS epoch',[F.ownerA])).rows[0].epoch,'2');
    pending=settled(second.client.query('SELECT pi118_admin.advance_fence($1,1) AS epoch',[F.ownerA]));await blocked(pair.control,second.pid,first.pid);
    accepted(await execute(coordinator(pair),request({context:contextB}),identityB,optionsB()));await blocked(pair.control,second.pid,first.pid);
    await first.client.query('COMMIT');sqlError(await pending,'P0001','PI118_FENCE_CONFLICT');assert.deepEqual((await controlFences(pair)).map(r=>r.admission_epoch),['2','1']);
  }finally{await closePair(first?.client,second?.client,pending);}
});

test('R15 a partial two-side epoch advance is not atomic cutover and cannot silently upgrade either captured host',async()=>{
  const {r}=await committedPending(pair),old=coordinator(pair);await advanceLocal(pair);const before=await state(pair);
  rejected(await execute(old),'UNAVAILABLE');isolated(await reconcile(reconciler(pair),r),'UNAVAILABLE');assert.deepEqual(await state(pair),before);
  await advanceControl(pair);rejected(await execute(coordinator(pair,{admission_epoch:2,control_epoch:1})),'UNAVAILABLE');
  reconciled(await reconcile(reconciler(pair),r));assert.equal((await state(pair)).local.effects.length,1);
});

test('R16 current local Grant is required before any existing proof disclosure or control connection',async()=>{
  const {r}=await committedPending(pair);await advanceBoth(pair);await pair.local.admin.query("UPDATE pi14_core.grants SET state='revoked' WHERE grant_id=$1",[F.grantA]);const before=await state(pair);let control=0;
  await withEffectCounter(pair,async untouched=>{isolated(await reconcile(reconciler(pair,{onConnect:side=>{if(side==='control')control++;}}),r),'FORBIDDEN');await untouched();});
  assert.equal(control,0);assert.deepEqual(await state(pair),before);
});

test('R17 current control Grant is independently required and cannot be borrowed from valid local proof',async()=>{
  const {r}=await committedPending(pair);await advanceBoth(pair);await pair.control.admin.query("UPDATE pi14_core.grants SET state='revoked' WHERE grant_id=$1",[F.grantA]);const before=await state(pair);
  await withControlCounter(pair,async untouched=>{isolated(await reconcile(reconciler(pair),r),'FORBIDDEN');await untouched();});assert.deepEqual(await state(pair),before);
});

test('R18 full original fingerprint Actor generation sequence scope and reservation remain bound without execution',async()=>{
  const {r}=await committedPending(pair);await advanceBoth(pair);for(const s of ['local','control'])await allowSecondActor(pair[s]);const before=await state(pair);
  const cases=[{req:request({payload:{changed:'SYNTHETIC_DIFFERENT_RAW'}})},{options:{generation:2}},{options:{control_seq:'2'}},{options:{reservation_id:F.extra}},
    {identity:{owner_id:F.ownerA,actor_id:F.actorA2}},{req:request({operation:'knowledge.revise'})}];
  await withEffectCounter(pair,async untouched=>{for(const item of cases){isolated(await reconcile(reconciler(pair),r,item.req??request(),item.identity??identityA,{...reconciliationOptions(r),...item.options}),'INTEGRITY_ERROR');await untouched();}
    isolated(await reconcile(reconciler(pair),r,request(),identityA,{...reconciliationOptions(r),scope_id:F.scopeBeta}),'FORBIDDEN');await untouched();});
  assert.deepEqual(await state(pair),before);
});

test('R19 expired receipts do not block private committed-marker reconciliation or become fresh client receipts',async()=>{
  const {r}=await committedPending(pair);await advanceBoth(pair);await pair.local.admin.query("UPDATE pi114_core.used_keys SET receipt_deadline='2000-01-01Z'");const before=await state(pair);
  await withEffectCounter(pair,async untouched=>{reconciled(await reconcile(reconciler(pair),r));await untouched();rejected(await execute(coordinator(pair,{admission_epoch:2,control_epoch:2})),'IDEMPOTENCY_EXPIRED');await untouched();});
  const s=await state(pair);assert.deepEqual(s.local,before.local);assert.equal(s.control.attempts[0].state,'confirmed');assert.equal(s.local.effects.length,1);
});

test('R20 private proof waits for the original local transaction actual COMMIT rather than its function return',async()=>{
  const r=await withControl(pair,c=>reserve(c));const gate=latch();let old,work,pid;
  try{old=await openAdmitted(pair);const original=await apply(old.client,r);
    work=reconcile(reconciler(pair,{local_epoch:1,control_epoch:1,localWrap:async c=>{pid=(await c.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;gate.ready();return c;}}),r);
    await wait(gate.entered);await blocked(pair.local,pid,old.pid);assert.equal((await state(pair)).local.effects.length,0);await old.client.query('SELECT 1');await blocked(pair.local,pid,old.pid);
    await old.client.query('COMMIT');reconciled(await work);const s=await state(pair);assert.equal(s.local.effects[0].effect_id,original.effect_id);assert.equal(s.control.attempts[0].state,'confirmed');
  }finally{await closePair(old?.client);if(work)await work;}
});

test('R21 actual local ROLLBACK is not permission to clear pending or execute a replacement during proof-only reconciliation',async()=>{
  const r=await withControl(pair,c=>reserve(c));const gate=latch();let old,work,pid,control=0;
  try{old=await openAdmitted(pair);await apply(old.client,r);
    work=reconcile(reconciler(pair,{local_epoch:1,control_epoch:1,onConnect:side=>{if(side==='control')control++;},localWrap:async c=>{pid=(await c.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;gate.ready();return c;}}),r);
    await wait(gate.entered);await blocked(pair.local,pid,old.pid);await old.client.query('ROLLBACK');isolated(await work,'INTEGRITY_ERROR');assert.equal(control,0);
    const s=await state(pair);assert.equal(s.local.effects.length,0);assert.equal(s.control.attempts[0].state,'pending');assert.equal(s.control.attempts[0].reservation_id,r.reservation_id);
    rejected(await execute(coordinator(pair),request({key:'synthetic_rollback_pending_blocks_other'})),'BUSY');
  }finally{await closePair(old?.client);if(work)await work;}
});

test('R22 local and control maintenance both wait through the real control confirmation COMMIT',async()=>{
  const {r}=await committedPending(pair);await advanceBoth(pair);const gate=latch();let work,localPid,controlPid,lm,cm,lp,cp;
  try{work=reconcile(reconciler(pair,{localWrap:async c=>{localPid=(await c.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;return c;},
    controlWrap:async c=>{controlPid=(await c.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;return wrapClient(c,async(sql,p,next)=>{if(sql==='COMMIT'){gate.ready();await gate.held;}return next();});}}),r);
    await wait(gate.entered);assert.equal((await state(pair)).control.attempts[0].state,'pending');lm=await maintenanceConnection(pair);cm=await controlMaintenance(pair);
    lp=settled(lm.client.query('SELECT pi117_admin.advance_fence($1,2) AS epoch',[F.ownerA]));cp=settled(cm.client.query('SELECT pi118_admin.advance_fence($1,2) AS epoch',[F.ownerA]));
    await blocked(pair.local,lm.pid,localPid);await blocked(pair.control,cm.pid,controlPid);gate.release();reconciled(await work);
    assert.equal((await lp).value.rows[0].epoch,'3');assert.equal((await cp).value.rows[0].epoch,'3');await lm.client.query('COMMIT');await cm.client.query('COMMIT');
    const s=await state(pair);assert.equal(s.control.attempts[0].state,'confirmed');assert.equal(s.local.effects.length,1);
  }finally{gate.release();if(work)await work;await closePair(lm?.client,undefined,lp);await closePair(cm?.client,undefined,cp);}
});

test('R23 a cooperating local revoker cannot slip between proof authorization and control COMMIT',async()=>{
  const {r}=await committedPending(pair);await advanceBoth(pair);const gate=latch();let work,writer,pending,readerPid;
  try{work=reconcile(reconciler(pair,{localWrap:async c=>{readerPid=(await c.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;return c;},
    controlWrap:c=>wrapClient(c,async(sql,p,next)=>{if(sql==='COMMIT'){gate.ready();await gate.held;}return next();})}),r);
    await wait(gate.entered);writer=await pair.local.connect('pi14_admin');await writer.query('BEGIN');const pid=(await writer.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;
    pending=settled(writer.query('SELECT 1 FROM pi14_core.principals WHERE owner_id=$1 FOR UPDATE',[F.ownerA]));await blocked(pair.local,pid,readerPid);
    gate.release();reconciled(await work);assert.equal((await pending).error,undefined);await writer.query("UPDATE pi14_core.grants SET state='revoked' WHERE grant_id=$1",[F.grantA]);await writer.query('COMMIT');
    isolated(await reconcile(reconciler(pair),r),'FORBIDDEN');assert.equal((await state(pair)).control.attempts[0].state,'confirmed');
  }finally{gate.release();if(work)await work;await closePair(writer,undefined,pending);}
});

test('R24 a later control pending prevents treating an old confirmed record as the current reconciled head',async()=>{
  const {r}=await committedPending(pair);await advanceBoth(pair);reconciled(await reconcile(reconciler(pair),r));
  const other=await withControl(pair,c=>reserve(c,metadata(request({key:'synthetic_later_pending_key_0002'}))),{epoch:2});assert.equal(other.control_seq,'2');const before=await state(pair);
  await withEffectCounter(pair,async untouched=>{await withControlCounter(pair,async unmodified=>{isolated(await reconcile(reconciler(pair),r),'INTEGRITY_ERROR');await untouched();await unmodified();});});
  assert.deepEqual(await state(pair),before);assert.equal(before.control.attempts[0].state,'confirmed');assert.equal(before.control.attempts[1].state,'pending');
});

test('R25 confirmed control with synthetically lost local proof stays isolated without attempting any effect INSERT',async()=>{
  const out=accepted(await execute(coordinator(pair))),r={generation:out.generation,control_seq:out.control_seq,reservation_id:out.reservation_id};await advanceBoth(pair);
  // Controlled local logical metadata loss, NOT backup restore or permission to clear live state.
  await pair.local.admin.query('TRUNCATE pi114_core.effects,pi116_core.heads CASCADE');
  for(const c of [contextA,contextB])await withAdmin(pair.local,c,x=>x.query("INSERT INTO pi116_core.heads VALUES ($1,1,0,repeat('0',64))",[c.owner_id]));const before=await state(pair);
  await withEffectCounter(pair,async untouched=>{await withControlCounter(pair,async unmodified=>{isolated(await reconcile(reconciler(pair),r),'INTEGRITY_ERROR');await untouched();await unmodified();});});assert.deepEqual(await state(pair),before);
});

test('R26 the private SQL reader itself rejects corrupt key effect result digest and head proof even before Node verification',async()=>{
  const corruptions=["UPDATE pi114_core.used_keys SET request_digest=repeat('e',64)","DELETE FROM pi114_core.effects",
    "UPDATE pi116_core.bindings SET commit_digest=repeat('d',64);UPDATE pi116_core.heads SET commit_digest=repeat('d',64) WHERE last_seq=1",
    "UPDATE pi116_core.heads SET commit_digest=repeat('c',64) WHERE last_seq=1"];
  for(const corruption of corruptions){await reset(pair);const {r}=await committedPending(pair);await advanceBoth(pair);
    // The synthetic superuser explicitly bypasses old integrity triggers to manufacture corruption.
    // This is not an ordinary client's capability, migration, backup or safe recovery procedure.
    try{await pair.local.admin.query("SET session_replication_role='replica'");await pair.local.admin.query(corruption);}finally{await pair.local.admin.query("SET session_replication_role='origin'");}
    const before=await state(pair),c=await privateConnection(pair,'local');try{await expectSqlAction(c.client,()=>readProof(c.client,r),'P0001','PI118_INTEGRITY_ERROR');}finally{await closePair(c.client);}
    await withEffectCounter(pair,async untouched=>{isolated(await reconcile(reconciler(pair),r),'INTEGRITY_ERROR');await untouched();});assert.deepEqual(await state(pair),before);
  }
});

test('R27 strict raw framing disabled operations and non-data options are rejected before any database lease',async()=>{
  let leases=0,getters=0;const api=reconciler(pair,{onConnect:()=>{leases++;}}),r={generation:'1',control_seq:'1',reservation_id:F.extra},o=reconciliationOptions(r);
  for(const raw of [bytes('{'),bytes('{"api_version":"0.1","api_version":"0.1"}'),bytes(JSON.stringify(request())+'x')])isolated(await api.reconcile(raw,identityA,o),'INVALID_REQUEST');
  for(const operation of ['knowledge.review','knowledge.deprecate','knowledge.delete','consent.revoke','source.pause'])isolated(await reconcile(api,r,request({operation})),'OPERATION_DISABLED');
  for(const override of [{control_seq:1},{control_seq:'01'},{generation:0},{reservation_id:'not-a-uuid'},{scope_id:F.scopeA,admission_epoch:2}])isolated(await reconcile(api,r,request(),identityA,{...o,...override}),'UNAVAILABLE');
  const evil={...o};Object.defineProperty(evil,'scope_id',{enumerable:true,get(){getters++;return F.scopeA;}});isolated(await reconcile(api,r,request(),identityA,evil),'UNAVAILABLE');assert.equal(leases,0);assert.equal(getters,0);
});

test('R28 request bytes identity and reservation options are synchronously captured before the first await',async()=>{
  const {r}=await committedPending(pair);await advanceBoth(pair);const identity={...identityA},options=reconciliationOptions(r),raw=bytes(JSON.stringify(request()));
  const work=reconciler(pair).reconcile(raw,identity,options);raw.fill(0);identity.owner_id=F.ownerB;options.reservation_id=F.extra;options.control_seq='9';reconciled(await work);
  const s=await state(pair);assert.equal(s.control.attempts[0].reservation_id,r.reservation_id);assert.equal(s.control.attempts[0].state,'confirmed');assert.equal(s.local.effects.length,1);
});

test('R29 controlled driver before and after faults never claim rollback of a real confirmation COMMIT',async()=>{
  const cases=[['local','read_committed_probe(',false],['local','read_committed_probe(',true],['control','inspect_attempt(',false],['control','inspect_attempt(',true],
    ['control','confirm_admitted_probe(',false],['control','confirm_admitted_probe(',true],['control','COMMIT',false],['control','COMMIT',true],['local','COMMIT',false],['local','COMMIT',true]];
  for(const [side,stage,afterQuery]of cases){await reset(pair);const {r,proof}=await committedPending(pair);await advanceBoth(pair);let fired=false;
    const wrapper=c=>wrapClient(c,async(sql,p,next)=>{const chosen=!fired&&(stage==='COMMIT'?sql===stage:sql.includes(stage));if(chosen&&!afterQuery){fired=true;throw new Error('SYNTHETIC_PRIVATE_DRIVER_FAULT_BODY_KEY_CORRELATION');}
      const out=await next();if(chosen&&afterQuery){fired=true;throw new Error('SYNTHETIC_PRIVATE_DRIVER_FAULT_BODY_KEY_CORRELATION');}return out;});
    await withEffectCounter(pair,async untouched=>{isolated(await reconcile(reconciler(pair,{[side+'Wrap']:wrapper}),r),'UNAVAILABLE');await untouched();});assert.equal(fired,true);
    let s=await state(pair);const committed=(stage==='COMMIT'&&side==='local')||(stage==='COMMIT'&&side==='control'&&afterQuery);
    assert.equal(s.control.attempts[0].state,committed?'confirmed':'pending');assert.equal(s.local.effects[0].effect_id,proof.effect_id);assert.equal(s.control.attempts[0].reservation_id,r.reservation_id);
    reconciled(await reconcile(reconciler(pair),r));s=await state(pair);assert.equal(s.local.effects.length,1);assert.equal(s.control.attempts[0].state,'confirmed');
  }
});

test('R30 projected driver rows must satisfy independent result digest exact shape and original control binding',async()=>{
  const cases=[['local','read_committed_probe(',r=>({...r,commit_digest:'d'.repeat(64)})],['local','read_committed_probe(',r=>({...r,effect_id:F.extra})],
    ['control','inspect_attempt(',r=>({...r,reservation_id:F.extra})],['control','inspect_attempt(',r=>({...r,commit_digest:'a'.repeat(64)})],
    ['control','inspect_attempt(',r=>({...r,unexpected:'SYNTHETIC_PRIVATE_DRIVER_FIELD'})],['control','confirm_admitted_probe(',r=>({...r,commit_digest:'a'.repeat(64)})]];
  for(const [side,stage,project]of cases){await reset(pair);const {r}=await committedPending(pair);await advanceBoth(pair);const before=await state(pair);let fired=false;
    const wrapper=c=>wrapClient(c,async(sql,p,next)=>{const out=await next();if(sql.includes(stage)){fired=true;return{...out,rows:out.rows.map(project)};}return out;});
    isolated(await reconcile(reconciler(pair,{[side+'Wrap']:wrapper}),r),'INTEGRITY_ERROR');assert.equal(fired,true);assert.deepEqual(await state(pair),before);
  }
});

test('R31 an actual deferred control COMMIT failure rolls confirmation back without touching committed local proof',async()=>{
  const {r}=await committedPending(pair);await advanceBoth(pair);const before=await state(pair);
  await pair.control.admin.query("CREATE FUNCTION pi118_private.synthetic_commit_fault() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS $$ BEGIN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI118_SYNTHETIC_COMMIT_FAULT'; END $$; CREATE CONSTRAINT TRIGGER synthetic_commit_fault AFTER UPDATE ON pi115_core.attempts DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION pi118_private.synthetic_commit_fault()");
  try{await withEffectCounter(pair,async untouched=>{isolated(await reconcile(reconciler(pair),r),'UNAVAILABLE');await untouched();});assert.deepEqual(await state(pair),before);}
  finally{await pair.control.admin.query('DROP TRIGGER synthetic_commit_fault ON pi115_core.attempts; DROP FUNCTION pi118_private.synthetic_commit_fault()');}
  reconciled(await reconcile(reconciler(pair),r));assert.equal((await state(pair)).local.effects.length,1);
});

test('R32 a real aborted transaction returning ROLLBACK instead of COMMIT is never reported as reconciliation success',async()=>{
  for(const side of ['local','control']){await reset(pair);const {r}=await committedPending(pair);await advanceBoth(pair);let command;
    const wrapper=c=>wrapClient(c,async(sql,p,next)=>{if(sql==='COMMIT'){await assert.rejects(()=>c.query('SELECT 1/0'),e=>e.code==='22012');const out=await next();command=out.command;return out;}return next();});
    isolated(await reconcile(reconciler(pair,{[side+'Wrap']:wrapper}),r),'UNAVAILABLE');assert.equal(command,'ROLLBACK');
    const s=await state(pair);assert.equal(s.control.attempts[0].state,side==='local'?'confirmed':'pending');assert.equal(s.local.effects.length,1);reconciled(await reconcile(reconciler(pair),r));
  }
});

test('R33 missing current fences and unsupported transaction modes are unknown not permission to reconcile',async()=>{
  for(const side of ['local','control']){await reset(pair);const {r}=await committedPending(pair);await advanceBoth(pair);
    await pair[side].admin.query('TRUNCATE '+(side==='local'?'pi117_core.fences':'pi118_core.fences'));const before=await state(pair);isolated(await reconcile(reconciler(pair),r),'UNAVAILABLE');assert.deepEqual(await state(pair),before);
  }
  await reset(pair);const {r}=await committedPending(pair);await advanceBoth(pair);
  for(const side of ['local','control'])for(const mode of ['ISOLATION LEVEL REPEATABLE READ','ISOLATION LEVEL SERIALIZABLE','READ ONLY']){
    const c=await pair[side].connect('pi14_admin');try{await c.query('BEGIN '+mode);await c.query('SET LOCAL ROLE pi118_reconciler');
      await expectSqlAction(c,()=>side==='local'?readProof(c,r):inspect(c,r),'P0001','PI118_UNAVAILABLE');
    }finally{await closePair(c);}
  }
});

test('R34 private proof RLS sees only its bound Owner Actor and persists no body raw key or correlation',async()=>{
  const baseline={local:await snapshot(pair.local),control:await snapshot(pair.control)},req=request({payload:'SYNTHETIC_RECONCILE_BODY_NEVER_STORED'}),{r}=await committedPending(pair,{req});
  const b=await committedPending(pair,{req:request({context:contextB}),context:contextB,scope:F.scopeB});await advanceBoth(pair);await advanceBoth(pair,contextB);
  reconciled(await reconcile(reconciler(pair),r,req));reconciled(await reconcile(reconciler(pair),b.r,request({context:contextB}),identityB,reconciliationOptions(b.r,F.scopeB)));
  const local=await privateConnection(pair,'local');try{await local.client.query('SET LOCAL ROLE pi118_reader');
    assert.deepEqual((await local.client.query('SELECT owner_id,actor_id FROM pi116_core.bindings')).rows,[{owner_id:F.ownerA,actor_id:F.actorA}]);
    await expectSql(local.client,'UPDATE pi14_core.principals SET data_epoch=data_epoch+1 WHERE owner_id=$1',[F.ownerA],'42501');
    await expectSql(local.client,'INSERT INTO pi114_core.effects DEFAULT VALUES',[],'42501');
  }finally{await closePair(local.client);}
  const control=await privateConnection(pair,'control');try{await control.client.query('SET LOCAL ROLE pi118_inspector');assert.deepEqual((await control.client.query('SELECT owner_id,actor_id FROM pi115_core.attempts')).rows,[{owner_id:F.ownerA,actor_id:F.actorA}]);
    await control.client.query('SET LOCAL ROLE pi118_gate');assert.deepEqual((await control.client.query('SELECT owner_id FROM pi118_core.fences')).rows,[{owner_id:F.ownerA}]);
    assert.deepEqual((await control.client.query('SELECT owner_id,actor_id FROM pi118_core.admissions')).rows,[{owner_id:F.ownerA,actor_id:F.actorA}]);
    await expectSql(control.client,'UPDATE pi118_core.fences SET admission_epoch=3 WHERE owner_id=$1',[F.ownerA],'42501');
    await expectSql(control.client,'UPDATE pi14_core.principals SET data_epoch=data_epoch+1 WHERE owner_id=$1',[F.ownerA],'42501');
    await expectSql(control.client,'INSERT INTO pi118_core.admissions DEFAULT VALUES',[],'42501');
  }finally{await closePair(control.client);}
  const s=await state(pair),stored=JSON.stringify(s);for(const text of [req.body.record.payload,req.idempotency_key,req.request_id])assert.equal(stored.includes(text),false);
  assert.deepEqual({local:await snapshot(pair.local),control:await snapshot(pair.control)},baseline);assert.equal(s.local.effects.length,2);
});

test('R35 captured old control hosts cannot auto-upgrade and request fields cannot issue reconciliation admissions',async()=>{
  const {r}=await committedPending(pair);await advanceBoth(pair);const before=await state(pair);
  rejected(await execute(coordinator(pair,{admission_epoch:2,control_epoch:1})),'UNAVAILABLE');
  isolated(await reconcile(reconciler(pair,{local_epoch:1,control_epoch:1}),r),'UNAVAILABLE');
  isolated(await reconcile(reconciler(pair),r,request(),identityA,{...reconciliationOptions(r),admission_epoch:2}),'UNAVAILABLE');
  const bad=request();bad.context.admission_epoch=2;isolated(await reconcile(reconciler(pair),r,bad),'INVALID_REQUEST');assert.deepEqual(await state(pair),before);
  reconciled(await reconcile(reconciler(pair),r));
});

test('R36 private proof and inspection still require an independent current context and exact current transaction admission',async()=>{
  const {r}=await committedPending(pair);await advanceBoth(pair);const before=await state(pair);
  for(const options of [{bind_local:false},{bind_control:false},{local_epoch:1},{control_epoch:1}])isolated(await reconcile(reconciler(pair,options),r),'UNAVAILABLE');
  for(const options of [{epoch:1},{bind_admission:false}]){const c=await privateConnection(pair,'control',options);try{await expectSqlAction(c.client,()=>inspect(c.client,r),'P0001','PI118_UNAVAILABLE');}finally{await closePair(c.client);}}
  for(const side of ['local','control']){const c=await privateConnection(pair,side,{bind_context:false});try{
    await c.client.query("SELECT set_config('alaxee.owner_id',$1,true),set_config('alaxee.actor_id',$2,true)",[F.ownerA,F.actorA]);
    await expectSqlAction(c.client,()=>side==='local'?readProof(c.client,r):inspect(c.client,r),'P0001','PI118_UNAVAILABLE');
  }finally{await closePair(c.client);}}
  for(const variant of ['backend','xid','login','actor']){const c=await privateConnection(pair,'local');try{const b=(await c.client.query('SELECT pg_backend_pid() AS pid,pg_current_xact_id()::text AS xid')).rows[0];
    if(variant==='backend')await pair.local.admin.query('UPDATE pi117_core.admissions SET backend_pid=$3 WHERE backend_pid=$1 AND transaction_id=$2',[b.pid,b.xid,b.pid+100000]);
    if(variant==='xid')await pair.local.admin.query('UPDATE pi117_core.admissions SET transaction_id=$3 WHERE backend_pid=$1 AND transaction_id=$2',[b.pid,b.xid,String(BigInt(b.xid)+1n)]);
    if(variant==='login')await pair.local.admin.query("UPDATE pi117_core.admissions SET session_login='pi14_api' WHERE backend_pid=$1 AND transaction_id=$2",[b.pid,b.xid]);
    if(variant==='actor')await pair.local.admin.query('UPDATE pi117_core.admissions SET actor_id=$3 WHERE backend_pid=$1 AND transaction_id=$2',[b.pid,b.xid,F.actorA2]);
    await expectSqlAction(c.client,()=>readProof(c.client,r),'P0001','PI118_UNAVAILABLE');
  }finally{await closePair(c.client);}}
  assert.deepEqual(await state(pair),before);
});

test('R37 fence-first blocks late old confirmation and live-head access even for an already confirmed reservation',async()=>{
  const {r,proof}=await committedPending(pair);await advanceBoth(pair);
  for(const alreadyConfirmed of [false,true]){if(alreadyConfirmed)reconciled(await reconcile(reconciler(pair),r));const before=await state(pair);
    await withControlCounter(pair,async untouched=>{await withControl(pair,async c=>{
      await expectSqlAction(c,()=>confirm(c,r,{digest:proof.commit_digest}),'P0001','PI118_UNAVAILABLE');await expectSqlAction(c,()=>matches(c),'P0001','PI118_UNAVAILABLE');
    });await untouched();});assert.deepEqual(await state(pair),before);
  }
});

test('R38 control inspection never creates missing attempts or accepts a mismatched original fingerprint sequence and reservation',async()=>{
  const {r}=await committedPending(pair);await advanceBoth(pair);const c=await privateConnection(pair,'control');try{
    for(const changed of [{...r,control_seq:'2'},{...r,reservation_id:F.extra},{...r,generation:'2'}])await expectSqlAction(c.client,()=>inspect(c.client,changed),'P0001','PI118_INTEGRITY_ERROR');
    await expectSqlAction(c.client,()=>inspect(c.client,r,metadata(request({payload:'SYNTHETIC_CONTROL_DIFFERENT_RAW'}))),'P0001','PI118_INTEGRITY_ERROR');
  }finally{await closePair(c.client);}
  // Controlled control-only loss; local proof cannot authorize inventing a replacement reservation.
  await pair.control.admin.query('TRUNCATE pi115_core.attempts,pi115_core.heads');
  for(const x of [contextA,contextB])await withAdmin(pair.control,x,q=>q.query("INSERT INTO pi115_core.heads VALUES ($1,1,0,0,repeat('0',64))",[x.owner_id]));const before=await state(pair);
  await withControlCounter(pair,async untouched=>{isolated(await reconcile(reconciler(pair),r),'INTEGRITY_ERROR');await untouched();});assert.deepEqual(await state(pair),before);
});

test('R39 control maintenance joins Owner before even reading a fence while another Owner can progress',async()=>{
  let holder,m,pending;try{holder=await controlMaintenance(pair);m=await controlMaintenance(pair);
    await holder.client.query('SELECT 1 FROM pi14_core.principals WHERE owner_id=$1 FOR UPDATE',[F.ownerA]);
    pending=settled(m.client.query('SELECT pi118_admin.advance_fence($1,1) AS epoch',[F.ownerA]));await blocked(pair.control,m.pid,holder.pid);
    assert.equal(await advanceControl(pair,1,contextB),'2');assert.equal((await controlFences(pair))[0].admission_epoch,'1');await blocked(pair.control,m.pid,holder.pid);
    await holder.client.query('ROLLBACK');const changed=await pending;assert.equal(changed.error,undefined);assert.equal(changed.value.rows[0].epoch,'2');await m.client.query('COMMIT');
    assert.deepEqual((await controlFences(pair)).map(r=>r.admission_epoch),['2','2']);
  }finally{await closePair(holder?.client,m?.client,pending);}
});
