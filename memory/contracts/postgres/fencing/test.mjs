import test,{before,beforeEach,after} from 'node:test';
import assert from 'node:assert/strict';
import {reserve as reserveControl} from '../governance/fixtures.mjs';
import {F,contextA,contextB,identityA,identityB,optionsA,optionsB,request,metadata,execute,accepted,rejected,state,withContext,withAdmin,
  expectSql,expectSqlAction,latch,wait,blocked,bind,deadline,allowSecondActor,snapshot,wrapClient,startPair,reset,admit,coordinator,
  maintenanceConnection,advance,withAdmitted,apply,fences,settled,sqlError,openAdmitted,withEffectCounter,closePair} from './fixtures.mjs';
let pair;
before(async()=>{pair=await startPair();console.log('PI117_META '+JSON.stringify({local:{engine:pair.local.engine,...pair.local.settings},control:{engine:pair.control.engine,...pair.control.settings},
  authority:'synthetic admin-bound transaction admission only; not Auth or enrollment',scope:'local admission epoch/Owner lock fence; fixed-target coordinator, not deployment generation switch, cancel or restore',
  topology:'two fresh PG processes on one host; overlay installed before any API work, not online legacy cutover'}));});
beforeEach(async()=>reset(pair));
after(async()=>{if(pair)await pair.stop();});
const reserve=()=>withContext(pair.control,contextA,c=>reserveControl(c));

test('E01 nonlogin roles FORCE RLS and ordinary API cannot manage or self-issue an admission',async()=>{
  const roles=(await pair.local.admin.query("SELECT rolname,rolsuper,rolbypassrls,rolcanlogin,rolcreatedb,rolcreaterole FROM pg_roles WHERE rolname IN ('pi117_gate','pi117_maintenance') ORDER BY rolname")).rows;
  assert.equal(roles.length,2);for(const r of roles)for(const k of ['rolsuper','rolbypassrls','rolcanlogin','rolcreatedb','rolcreaterole'])assert.equal(r[k],false);
  const tables=(await pair.local.admin.query("SELECT relname,relrowsecurity,relforcerowsecurity FROM pg_class WHERE relnamespace='pi117_core'::regnamespace AND relkind='r' ORDER BY relname")).rows;
  assert.deepEqual(tables.map(r=>r.relname),['admissions','fences']);for(const r of tables)assert(r.relrowsecurity&&r.relforcerowsecurity);
  await withContext(pair.local,contextA,async c=>{for(const sql of ['SELECT * FROM pi117_core.admissions','INSERT INTO pi117_core.admissions DEFAULT VALUES','SELECT * FROM pi117_core.fences',
    'UPDATE pi117_core.fences SET admission_epoch=2','DELETE FROM pi117_core.fences','TRUNCATE pi117_core.fences','SET ROLE pi117_gate','SET ROLE pi117_maintenance',
    'SELECT pi117_admin.advance_fence(NULL,1)','SELECT * FROM pi116_entry.apply_bound_probe(NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL)',
    'SELECT * FROM pi114_entry.apply_probe(NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL)','SELECT * FROM pi14_entry.propose(NULL,NULL,NULL,NULL,NULL)',
    'SELECT * FROM pi14_entry.revise(NULL,NULL,NULL,NULL,NULL,NULL,NULL)'])await expectSql(c,sql,[],'42501');});
});

test('E02 the explicit admitted adapter preserves normal two-store coordination and the original receipt',async()=>{
  const api=coordinator(pair),first=accepted(await execute(api));assert.deepEqual(accepted(await execute(api)),first);
  const s=await state(pair);assert.equal(s.local.effects.length,1);assert.equal(s.control.attempts[0].state,'confirmed');
});

test('E03 advancing the local fence rejects an old host epoch while a newly admitted host reuses the one effect',async()=>{
  const old=coordinator(pair),first=accepted(await execute(old));assert.equal(await advance(pair),'2');rejected(await execute(old),'UNAVAILABLE');
  const current=coordinator(pair,{admission_epoch:2});assert.deepEqual(accepted(await execute(current)),first);
  const s=await state(pair);assert.equal(s.local.effects.length,1);assert.equal(s.control.attempts[0].state,'confirmed');
  assert.deepEqual((await fences(pair)).map(r=>r.admission_epoch),['2','1']);assert.equal(s.local.heads[0].generation,'1');assert.equal(s.control.heads[0].generation,'1');
});

test('E04 a forged GUC or a missing transaction admission cannot enter the underlying effect function',async()=>{
  const r=await reserve();await withEffectCounter(pair,async untouched=>{await withAdmitted(pair,async c=>{
    await c.query("SELECT set_config('alaxee.admission_epoch','1',true)");
    await expectSqlAction(c,()=>apply(c,r),'P0001','PI117_UNAVAILABLE');
  },{bind_admission:false});await untouched();});
  const s=await state(pair);assert.equal(s.local.effects.length,0);assert.equal(s.control.attempts[0].state,'pending');
});

test('E05 even a trusted admission without an independently bound context cannot self-authenticate using GUCs',async()=>{
  const r=await reserve(),c=await pair.local.connect();
  try{await c.query('BEGIN');await admit(pair.local,c,contextA,1);await c.query("SELECT set_config('alaxee.owner_id',$1,true),set_config('alaxee.actor_id',$2,true)",[F.ownerA,F.actorA]);
    await expectSqlAction(c,()=>apply(c,r),'P0001','PI117_UNAVAILABLE');
  }finally{await c.query('ROLLBACK');await c.end();}assert.equal((await state(pair)).local.effects.length,0);
});

test('E06 COMMIT and ROLLBACK on a reused backend never carry the old transaction admission forward',async()=>{
  const r=await reserve(),c=await pair.local.connect();
  try{await withEffectCounter(pair,async untouched=>{try{for(const settlement of ['COMMIT','ROLLBACK']){
    await bind(pair.local.admin,c,contextA);const first=await admit(pair.local,c,contextA,1);await c.query(settlement);
    await bind(pair.local.admin,c,contextA);const now=(await c.query('SELECT pg_backend_pid() AS pid,pg_current_xact_id()::text AS xid')).rows[0];
    assert.equal(now.pid,first.pid);assert.notEqual(now.xid,first.xid);await expectSqlAction(c,()=>apply(c,r),'P0001','PI117_UNAVAILABLE');await c.query('ROLLBACK');
  }await untouched();}finally{await c.query('ROLLBACK');} // Release relation locks BEFORE counter-trigger cleanup, including on an assertion failure.
  });}finally{await c.query('ROLLBACK');await c.end();}
});

test('E07 another backend cannot borrow a still-open admission for the same Owner and Actor',async()=>{
  const r=await reserve();await withAdmitted(pair,async first=>{
    const pid=(await first.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;
    await withContext(pair.local,contextA,async second=>{const other=(await second.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;assert.notEqual(other,pid);
      await expectSqlAction(second,()=>apply(second,r),'P0001','PI117_UNAVAILABLE');
      // Additional admin-controlled malformed binding: exact first xid/login, WRONG backend.
      // This is a tuple-isolation probe, not evidence an ordinary caller can transplant permits.
      await pair.local.admin.query('UPDATE pi117_core.admissions SET backend_pid=$2 WHERE backend_pid=$1',[pid,other]);
      await expectSqlAction(first,()=>apply(first,r),'P0001','PI117_UNAVAILABLE');});
  });assert.equal((await state(pair)).local.effects.length,0);
});

test('E08 an admission for the wrong session login cannot match even the exact current backend and xid',async()=>{
  const r=await reserve();await withAdmitted(pair,async c=>{
    const b=(await c.query('SELECT pg_backend_pid() AS pid,pg_current_xact_id()::text AS xid,session_user AS login')).rows[0];assert.equal(b.login,'pi14_api');
    await pair.local.admin.query("UPDATE pi117_core.admissions SET session_login='pi14_admin' WHERE backend_pid=$1 AND transaction_id=$2",[b.pid,b.xid]);
    await expectSqlAction(c,()=>apply(c,r),'P0001','PI117_UNAVAILABLE');
  });assert.equal((await state(pair)).local.effects.length,0);
});

test('E09 a different Owner or Actor in the protected admission cannot be substituted for the current context',async()=>{
  const r=await reserve();await withAdmitted(pair,async c=>{
    const b=(await c.query('SELECT pg_backend_pid() AS pid,pg_current_xact_id()::text AS xid')).rows[0];
    for(const who of [identityB,{owner_id:F.ownerA,actor_id:F.actorA2}]){
      await pair.local.admin.query('UPDATE pi117_core.admissions SET owner_id=$3,actor_id=$4 WHERE backend_pid=$1 AND transaction_id=$2',[b.pid,b.xid,who.owner_id,who.actor_id]);
      await expectSqlAction(c,()=>apply(c,r),'P0001','PI117_UNAVAILABLE');
    }
  });assert.equal((await state(pair)).local.effects.length,0);
});

test('E10 a future permit is not permission to run before the matching current fence exists',async()=>{
  const r=await reserve();await withEffectCounter(pair,async untouched=>{await withAdmitted(pair,c=>expectSqlAction(c,()=>apply(c,r),'P0001','PI117_UNAVAILABLE'),{epoch:2});await untouched();});
  assert.deepEqual((await fences(pair)).map(r=>r.admission_epoch),['1','1']);
});

test('E11 fence-first COMMIT blocks the late old writer and rejects it before any attempted effect INSERT',async()=>{
  const r=await reserve();let old,m,pending;
  await withEffectCounter(pair,async untouched=>{try{
    old=await openAdmitted(pair);m=await maintenanceConnection(pair);
    assert.equal((await m.client.query('SELECT pi117_admin.advance_fence($1,1) AS epoch',[F.ownerA])).rows[0].epoch,'2');
    pending=settled(apply(old.client,r));await blocked(pair.local,old.pid,m.pid);
    assert.equal((await fences(pair))[0].admission_epoch,'1');assert.equal((await state(pair)).local.effects.length,0);
    assert.equal((await m.client.query('COMMIT')).command,'COMMIT');sqlError(await pending,'P0001','PI117_UNAVAILABLE');await untouched();
    const s=await state(pair);assert.equal(s.local.effects.length,0);assert.equal(s.control.attempts[0].state,'pending');assert.equal(s.control.attempts[0].reservation_id,r.reservation_id);
    assert.equal((await fences(pair))[0].admission_epoch,'2');
  }finally{await closePair(m?.client,old?.client,pending);}});
});

test('E12 rolling back the fence-first transaction lets the waiting old writer see the unchanged epoch',async()=>{
  const r=await reserve();let old,m,pending;
  try{old=await openAdmitted(pair);m=await maintenanceConnection(pair);await m.client.query('SELECT pi117_admin.advance_fence($1,1)',[F.ownerA]);
    pending=settled(apply(old.client,r));await blocked(pair.local,old.pid,m.pid);await m.client.query('ROLLBACK');const result=await pending;
    assert.equal(result.error,undefined);assert.equal(result.value.disposition,'NEW_LOCAL');assert.equal((await old.client.query('COMMIT')).command,'COMMIT');
    assert.equal((await fences(pair))[0].admission_epoch,'1');assert.equal((await state(pair)).control.attempts[0].state,'pending');
    assert.equal(accepted(await execute(coordinator(pair))).effect_id,result.value.effect_id);
  }finally{await closePair(m?.client,old?.client,pending);}
});

test('E13 an old statement waiting on Owner must read the fence only after acquiring that lock',async()=>{
  const r=await reserve();let old,m,pending;
  await withEffectCounter(pair,async untouched=>{try{
    old=await openAdmitted(pair);m=await maintenanceConnection(pair);
    await m.client.query('SELECT 1 FROM pi14_core.principals WHERE owner_id=$1 FOR UPDATE',[F.ownerA]);await m.client.query("SET LOCAL lock_timeout='600ms'");
    // The fence is still 1 when this old statement starts; a pre-lock cached read is unsafe.
    pending=settled(apply(old.client,r));await blocked(pair.local,old.pid,m.pid);
    const changed=await settled(m.client.query('SELECT pi117_admin.advance_fence($1,1) AS epoch',[F.ownerA]));
    assert.equal(changed.error,undefined,'FENCER_MUST_NOT_WAIT_ON_LATE_OLD_FENCE_READER');assert.equal(changed.value.rows[0].epoch,'2');
    await m.client.query('COMMIT');sqlError(await pending,'P0001','PI117_UNAVAILABLE');await untouched();
  }finally{await closePair(m?.client,old?.client,pending);}});
});

test('E14 old-holder-first COMMIT forces maintenance to wait for true settlement and preserves the committed effect',async()=>{
  const r=await reserve();let old,m,pending;
  try{old=await openAdmitted(pair);const result=await apply(old.client,r);assert.equal(result.disposition,'NEW_LOCAL');m=await maintenanceConnection(pair);
    pending=settled(m.client.query('SELECT pi117_admin.advance_fence($1,1) AS epoch',[F.ownerA]));await blocked(pair.local,m.pid,old.pid);
    // Function return is not COMMIT: its effect is invisible and its Owner lock still excludes maintenance.
    assert.equal((await state(pair)).local.effects.length,0);await old.client.query('SELECT 1');await blocked(pair.local,m.pid,old.pid);
    assert.equal((await old.client.query('COMMIT')).command,'COMMIT');const changed=await pending;assert.equal(changed.error,undefined);assert.equal(changed.value.rows[0].epoch,'2');
    assert.equal((await state(pair)).local.effects[0].effect_id,result.effect_id);assert.equal((await fences(pair))[0].admission_epoch,'1');
    assert.equal((await m.client.query('COMMIT')).command,'COMMIT');rejected(await execute(coordinator(pair)),'UNAVAILABLE');
    let s=await state(pair);assert.equal(s.control.attempts[0].state,'pending');assert.equal(s.local.effects[0].effect_id,result.effect_id);
    assert.equal(accepted(await execute(coordinator(pair,{admission_epoch:2}))).effect_id,result.effect_id);
    s=await state(pair);assert.equal(s.local.effects.length,1);assert.equal(s.control.attempts[0].reservation_id,r.reservation_id);assert.equal(s.control.attempts[0].state,'confirmed');
  }finally{await closePair(old?.client,m?.client,pending);}
});

test('E15 old-holder-first ROLLBACK settles the attempt before maintenance and preserves the original pending reservation',async()=>{
  const r=await reserve();let old,m,pending;
  try{old=await openAdmitted(pair);const rolledBack=await apply(old.client,r);m=await maintenanceConnection(pair);
    pending=settled(m.client.query('SELECT pi117_admin.advance_fence($1,1) AS epoch',[F.ownerA]));await blocked(pair.local,m.pid,old.pid);
    await old.client.query('ROLLBACK');const changed=await pending;assert.equal(changed.error,undefined);assert.equal(changed.value.rows[0].epoch,'2');await m.client.query('COMMIT');
    const s=await state(pair);assert.equal(s.local.effects.length,0);assert.equal(s.control.attempts[0].state,'pending');assert.equal(s.control.attempts[0].reservation_id,r.reservation_id);
    const done=accepted(await execute(coordinator(pair,{admission_epoch:2})));assert.equal(done.reservation_id,r.reservation_id);assert.notEqual(done.effect_id,rolledBack.effect_id);
    assert.equal((await state(pair)).local.effects.length,1);
  }finally{await closePair(old?.client,m?.client,pending);}
});

test('E16 a targeted old backend termination causes real rollback before waiting maintenance can advance',async()=>{
  const r=await reserve();let old,m,pending;
  try{old=await openAdmitted(pair);await apply(old.client,r);m=await maintenanceConnection(pair);
    pending=settled(m.client.query('SELECT pi117_admin.advance_fence($1,1) AS epoch',[F.ownerA]));await blocked(pair.local,m.pid,old.pid);
    assert.equal((await pair.local.admin.query('SELECT pg_terminate_backend($1) AS killed',[old.pid])).rows[0].killed,true);
    const changed=await pending;assert.equal(changed.error,undefined);assert.equal(changed.value.rows[0].epoch,'2');await m.client.query('COMMIT');
    const s=await state(pair);assert.equal(s.local.effects.length,0);assert.equal(s.control.attempts[0].state,'pending');
    assert.equal(accepted(await execute(coordinator(pair,{admission_epoch:2}))).reservation_id,r.reservation_id);
  }finally{await closePair(old?.client,m?.client,pending);}
});

test('E17 invalid and stale expected epochs cannot advance or reset the current fence',async()=>{
  const m=await maintenanceConnection(pair);try{
    for(const e of [null,'0','-1','9007199254740991','9007199254740992'])await expectSql(m.client,'SELECT pi117_admin.advance_fence($1,$2::bigint)',[F.ownerA,e],'22023','PI117_INVALID_EPOCH');
    await expectSql(m.client,'SELECT pi117_admin.advance_fence($1,2)',[F.ownerA],'P0001','PI117_FENCE_CONFLICT');
  }finally{await m.client.query('ROLLBACK');await m.client.end();}
  assert.equal(await advance(pair),'2');await assert.rejects(()=>advance(pair,1),e=>e.code==='P0001'&&e.message==='PI117_FENCE_CONFLICT');
  assert.deepEqual((await fences(pair)).map(r=>r.admission_epoch),['2','1']);
});

test('E18 two conditional maintenance callers serialize and only one expected-epoch transition can commit',async()=>{
  let first,second,pending;try{first=await maintenanceConnection(pair);second=await maintenanceConnection(pair);
    assert.equal((await first.client.query('SELECT pi117_admin.advance_fence($1,1) AS epoch',[F.ownerA])).rows[0].epoch,'2');
    pending=settled(second.client.query('SELECT pi117_admin.advance_fence($1,1) AS epoch',[F.ownerA]));await blocked(pair.local,second.pid,first.pid);
    await first.client.query('COMMIT');sqlError(await pending,'P0001','PI117_FENCE_CONFLICT');assert.equal((await fences(pair))[0].admission_epoch,'2');
  }finally{await closePair(first?.client,second?.client,pending);}
});

test('E19 maintenance with missing or another Owner context cannot advance that Owner or read its fences',async()=>{
  const c=await pair.local.connect('pi14_admin');try{await c.query('BEGIN');await c.query('SET LOCAL ROLE pi117_maintenance');
    await expectSql(c,'SELECT pi117_admin.advance_fence($1,1)',[F.ownerA],'P0001','PI117_UNAVAILABLE');
  }finally{await c.query('ROLLBACK');await c.end();}
  const m=await maintenanceConnection(pair);try{
    await expectSql(m.client,'SELECT pi117_admin.advance_fence($1,1)',[F.ownerB],'P0001','PI117_UNAVAILABLE');
    assert.deepEqual((await m.client.query('SELECT owner_id FROM pi117_core.fences')).rows,[{owner_id:F.ownerA}]);
    assert.equal((await m.client.query('UPDATE pi117_core.fences SET admission_epoch=2 WHERE owner_id=$1',[F.ownerB])).rowCount,0);
  }finally{await m.client.query('ROLLBACK');await m.client.end();}
  assert.deepEqual((await fences(pair)).map(r=>r.admission_epoch),['1','1']);
});

test('E20 maintenance joins the Owner lock even before any fence read while another Owner remains independent',async()=>{
  let holder,m,pending;try{holder=await maintenanceConnection(pair);m=await maintenanceConnection(pair);
    await holder.client.query('SELECT 1 FROM pi14_core.principals WHERE owner_id=$1 FOR UPDATE',[F.ownerA]);
    pending=settled(m.client.query('SELECT pi117_admin.advance_fence($1,1) AS epoch',[F.ownerA]));await blocked(pair.local,m.pid,holder.pid);
    const b=accepted(await execute(coordinator(pair),request({context:contextB}),identityB,optionsB()));assert.equal(b.owner_id,F.ownerB);
    assert.equal(await advance(pair,1,contextB),'2');assert.equal((await fences(pair))[0].admission_epoch,'1');await blocked(pair.local,m.pid,holder.pid);
    await holder.client.query('ROLLBACK');const result=await pending;assert.equal(result.error,undefined);assert.equal(result.value.rows[0].epoch,'2');await m.client.query('COMMIT');
    assert.deepEqual((await fences(pair)).map(r=>r.admission_epoch),['2','2']);
  }finally{await closePair(holder?.client,m?.client,pending);}
});

test('E21 fencing after reservation refuses old execution without clearing pending or admitting a different key',async()=>{
  let once=false;const api=coordinator(pair,{onConnect:async side=>{if(side==='local'&&!once){once=true;await advance(pair);}}});
  await withEffectCounter(pair,async untouched=>{rejected(await execute(api),'UNAVAILABLE');await untouched();});assert.equal(once,true);
  const before=await state(pair);assert.equal(before.local.effects.length,0);assert.equal(before.control.attempts[0].state,'pending');
  const current=coordinator(pair,{admission_epoch:2});rejected(await execute(current,request({key:'synthetic_fence_other_key_0002'})),'BUSY');
  assert.deepEqual(await state(pair),before);const done=accepted(await execute(current));assert.equal(done.reservation_id,before.control.attempts[0].reservation_id);
  assert.equal((await state(pair)).local.effects.length,1);
});

test('E22 fencing after a real local COMMIT never cancels that effect or pretends it rolled back',async()=>{
  let once=false;const api=coordinator(pair,{localWrap:c=>wrapClient(c,async(sql,p,next)=>{const r=await next();if(sql==='COMMIT'&&!once){once=true;await advance(pair);}return r;})});
  rejected(await execute(api),'UNAVAILABLE');assert.equal(once,true);const before=await state(pair);
  assert.equal(before.local.effects.length,1);assert.equal(before.control.attempts[0].state,'confirmed');
  const done=accepted(await execute(coordinator(pair,{admission_epoch:2})));assert.equal(done.effect_id,before.local.effects[0].effect_id);assert.deepEqual(await state(pair),before);
});

test('E23 confirmation before fencing does not exempt the final admitted local recheck',async()=>{
  let once=false;const api=coordinator(pair,{controlWrap:c=>{let confirm=false;return wrapClient(c,async(sql,p,next)=>{
    if(sql.includes('confirm_probe('))confirm=true;const r=await next();if(sql==='COMMIT'&&confirm&&!once){once=true;await advance(pair);}return r;
  });}});rejected(await execute(api),'UNAVAILABLE');assert.equal(once,true);
  const before=await state(pair);assert.equal(before.control.attempts[0].state,'confirmed');assert.equal(before.local.effects.length,1);
  assert.equal(accepted(await execute(coordinator(pair,{admission_epoch:2}))).effect_id,before.local.effects[0].effect_id);assert.deepEqual(await state(pair),before);
});

test('E24 maintenance waits through the already admitted final paired gate not through network delivery',async()=>{
  const gate=latch();let dataPid,work,m,pending;
  const api=coordinator(pair,{localWrap:c=>wrapClient(c,async(sql,p,next)=>{if(sql.includes('apply_bound_probe(')&&p[13]===true)dataPid=(await c.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;return next();}),
    controlWrap:c=>wrapClient(c,async(sql,p,next)=>{if(sql.includes('matches_head(')){gate.ready();await gate.held;}return next();})});
  try{work=execute(api);await wait(gate.entered);assert.equal(typeof dataPid,'number');m=await maintenanceConnection(pair);
    pending=settled(m.client.query('SELECT pi117_admin.advance_fence($1,1) AS epoch',[F.ownerA]));await blocked(pair.local,m.pid,dataPid);gate.release();
    const done=accepted(await work),changed=await pending;assert.equal(changed.error,undefined);assert.equal(changed.value.rows[0].epoch,'2');
    await m.client.query('COMMIT');rejected(await execute(coordinator(pair)),'UNAVAILABLE');assert.equal((await state(pair)).local.effects[0].effect_id,done.effect_id);
  }finally{gate.release();if(work)await work;await closePair(m?.client,undefined,pending);}
});

test('E25 a matching admission never overrides current Grant revocation before the effect or after confirmation',async()=>{
  for(const phase of ['before_local','after_confirm']){await reset(pair);let once=false;
    const revoke=async()=>{if(!once){once=true;await pair.local.admin.query("UPDATE pi14_core.grants SET state='revoked' WHERE grant_id=$1",[F.grantA]);}};
    const api=coordinator(pair,phase==='before_local'?{localWrap:c=>wrapClient(c,async(sql,p,next)=>{if(sql.includes('apply_bound_probe('))await revoke();return next();})}:
      {controlWrap:c=>{let confirm=false;return wrapClient(c,async(sql,p,next)=>{if(sql.includes('confirm_probe('))confirm=true;const r=await next();if(sql==='COMMIT'&&confirm)await revoke();return r;});}});
    rejected(await execute(api),'FORBIDDEN');assert.equal(once,true);const s=await state(pair);assert.equal(s.local.effects.length,phase==='before_local'?0:1);
    assert.equal(s.control.attempts[0].state,phase==='before_local'?'pending':'confirmed');
  }
});

test('E26 the stored fence rejects backwards same-value skipped-value changed-Owner and delete mutations',async()=>{
  await withAdmin(pair.local,contextA,async c=>{
    for(const next of ['1','3','0'])await expectSql(c,'UPDATE pi117_core.fences SET admission_epoch=$2::bigint WHERE owner_id=$1',[F.ownerA,next],'23514','PI117_FENCE_NOT_MONOTONIC');
    await expectSql(c,'UPDATE pi117_core.fences SET owner_id=$2 WHERE owner_id=$1',[F.ownerA,F.ownerB],'23514','PI117_FENCE_NOT_MONOTONIC');
    await expectSql(c,'DELETE FROM pi117_core.fences WHERE owner_id=$1',[F.ownerA],'23514','PI117_FENCE_IMMUTABLE');
  });assert.deepEqual((await fences(pair)).map(r=>r.admission_epoch),['1','1']);
});

test('E27 unsupported isolation and read-only transactions fail closed at both new entry functions',async()=>{
  const r=await reserve();for(const maintenance of [false,true])for(const mode of ['ISOLATION LEVEL REPEATABLE READ','ISOLATION LEVEL SERIALIZABLE','READ ONLY']){
    const c=await pair.local.connect(maintenance?'pi14_admin':'pi14_api');try{await c.query('BEGIN '+mode);
      if(mode!=='READ ONLY'){await bind(pair.local.admin,c,contextA,{begin:false});if(!maintenance)await admit(pair.local,c,contextA,1);}
      if(maintenance)await c.query('SET LOCAL ROLE pi117_maintenance');
      await expectSqlAction(c,()=>maintenance?c.query('SELECT pi117_admin.advance_fence($1,1)',[F.ownerA]):apply(c,r),'P0001','PI117_UNAVAILABLE');
    }finally{await c.query('ROLLBACK');await c.end();}
  }assert.equal((await state(pair)).local.effects.length,0);assert.equal((await fences(pair))[0].admission_epoch,'1');
});

test('E28 a missing live fence is unknown rather than a fresh admission epoch or permission to clear pending',async()=>{
  const r=await reserve();await pair.local.admin.query('TRUNCATE pi117_core.fences'); // Controlled synthetic metadata loss only, not a restore implementation.
  await withEffectCounter(pair,async untouched=>{await withAdmitted(pair,c=>expectSqlAction(c,()=>apply(c,r),'P0001','PI117_UNAVAILABLE'));await untouched();});
  await assert.rejects(()=>advance(pair),e=>e.code==='P0001'&&e.message==='PI117_FENCE_CONFLICT');
  const s=await state(pair);assert.equal(s.local.effects.length,0);assert.equal(s.control.attempts[0].state,'pending');assert.equal((await fences(pair)).length,0);
});

test('E29 request JSON and trusted per-call option additions cannot upgrade the hosts captured admission epoch',async()=>{
  const r=request();r.context.admission_epoch=2;let leases=0;const api=coordinator(pair,{onConnect:()=>{leases++;}});
  rejected(await execute(api,r),'INVALID_REQUEST');rejected(await execute(api,request(),identityA,{...optionsA(),admission_epoch:2}),'UNAVAILABLE');assert.equal(leases,0);
  await advance(pair);const body=request({payload:{admission_epoch:2,claim:'SYNTHETIC_NOT_AUTHORITY'}});
  await withEffectCounter(pair,async untouched=>{rejected(await execute(api,body),'UNAVAILABLE');await untouched();});
  assert.equal((await state(pair)).local.effects.length,0);accepted(await execute(coordinator(pair,{admission_epoch:2}),body));
});

test('E30 the last safe admission epoch is reachable once without overflow wraparound or reuse',async()=>{
  // Bootstrap a NEW synthetic edge-case fixture; this is not an authorized way to reset live fences.
  await pair.local.admin.query('TRUNCATE pi117_core.fences');await pair.local.admin.query('INSERT INTO pi117_core.fences VALUES ($1,9007199254740990),($2,1)',[F.ownerA,F.ownerB]);
  assert.equal(await advance(pair,'9007199254740990'),'9007199254740991');
  await assert.rejects(()=>advance(pair,'9007199254740991'),e=>e.code==='22023'&&e.message==='PI117_INVALID_EPOCH');
  assert.equal((await fences(pair))[0].admission_epoch,'9007199254740991');assert.equal((await state(pair)).control.attempts.length,0);
});

test('E31 a new admission epoch does not make an expired used key fresh or reexecute its effect',async()=>{
  accepted(await execute(coordinator(pair)));await advance(pair);await pair.local.admin.query("UPDATE pi114_core.used_keys SET receipt_deadline='2000-01-01Z'");const before=await state(pair);
  rejected(await execute(coordinator(pair,{admission_epoch:2})),'IDEMPOTENCY_EXPIRED');assert.deepEqual(await state(pair),before);assert.equal(before.local.effects.length,1);
});

test('E32 confirmed control with missing local proof stays blocked without even a rolled-back INSERT under a new epoch',async()=>{
  accepted(await execute(coordinator(pair)));await advance(pair);
  // Controlled DATA-only logical metadata loss. Preserve live fence/control; no backup/restore claim.
  await pair.local.admin.query('TRUNCATE pi114_core.effects,pi116_core.heads CASCADE');
  for(const c of [contextA,contextB])await withAdmin(pair.local,c,x=>x.query("INSERT INTO pi116_core.heads VALUES ($1,1,0,repeat('0',64))",[c.owner_id]));
  await withEffectCounter(pair,async untouched=>{rejected(await execute(coordinator(pair,{admission_epoch:2})),'INTEGRITY_ERROR');await untouched();});
  const s=await state(pair);assert.equal(s.local.effects.length,0);assert.equal(s.control.attempts[0].state,'confirmed');assert.equal((await fences(pair))[0].admission_epoch,'2');
});

test('E33 an actual deferred maintenance COMMIT failure rolls the fence back and leaves pending untouched',async()=>{
  const r=await reserve();await pair.local.admin.query("CREATE FUNCTION pi117_private.synthetic_commit_fault() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS $$ BEGIN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI117_SYNTHETIC_COMMIT_FAULT'; END $$; CREATE CONSTRAINT TRIGGER synthetic_commit_fault AFTER UPDATE ON pi117_core.fences DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION pi117_private.synthetic_commit_fault()");
  let m;try{m=await maintenanceConnection(pair);assert.equal((await m.client.query('SELECT pi117_admin.advance_fence($1,1) AS epoch',[F.ownerA])).rows[0].epoch,'2');
    sqlError(await settled(m.client.query('COMMIT')),'P0001','PI117_SYNTHETIC_COMMIT_FAULT');
    assert.equal((await fences(pair))[0].admission_epoch,'1');const s=await state(pair);assert.equal(s.local.effects.length,0);assert.equal(s.control.attempts[0].reservation_id,r.reservation_id);assert.equal(s.control.attempts[0].state,'pending');
  }finally{await closePair(m?.client);await pair.local.admin.query('DROP TRIGGER synthetic_commit_fault ON pi117_core.fences; DROP FUNCTION pi117_private.synthetic_commit_fault()');}
  accepted(await execute(coordinator(pair)));
});

test('E34 FORCE RLS restricts the gate to its exact bound transaction and minimal rows never persist request bodies',async()=>{
  const before={local:await snapshot(pair.local),control:await snapshot(pair.control)},r=request({payload:'SYNTHETIC_FENCE_BODY_NEVER_STORED'});
  const out=await execute(coordinator(pair),r);accepted(out);accepted(await execute(coordinator(pair),request({context:contextB}),identityB,optionsB()));
  await withAdmin(pair.local,contextA,async c=>{const b=await admit(pair.local,c,contextA,1);await c.query('SET LOCAL ROLE pi117_gate');
    assert.deepEqual((await c.query('SELECT owner_id FROM pi117_core.fences')).rows,[{owner_id:F.ownerA}]);
    assert.deepEqual((await c.query('SELECT backend_pid,transaction_id::text AS xid,session_login,owner_id,actor_id FROM pi117_core.admissions')).rows,
      [{backend_pid:b.pid,xid:b.xid,session_login:b.login,owner_id:F.ownerA,actor_id:F.actorA}]);
    await expectSql(c,'UPDATE pi117_core.fences SET admission_epoch=2 WHERE owner_id=$1',[F.ownerA],'42501');
    await expectSql(c,'UPDATE pi14_core.principals SET data_epoch=data_epoch+1 WHERE owner_id=$1',[F.ownerA],'42501');
    await expectSql(c,'INSERT INTO pi117_core.admissions DEFAULT VALUES',[],'42501');
  });
  const columns=(await pair.local.admin.query("SELECT table_name,column_name FROM information_schema.columns WHERE table_schema='pi117_core' ORDER BY table_name,ordinal_position")).rows;
  assert.deepEqual(columns.filter(x=>x.table_name==='admissions').map(x=>x.column_name),['backend_pid','transaction_id','session_login','owner_id','actor_id','admission_epoch']);
  assert.deepEqual(columns.filter(x=>x.table_name==='fences').map(x=>x.column_name),['owner_id','admission_epoch']);
  const values=JSON.stringify({out,state:await state(pair),fences:await fences(pair),admissions:(await pair.local.admin.query('SELECT * FROM pi117_core.admissions')).rows});
  for(const needle of [r.request_id,r.idempotency_key,r.body.record.title,r.body.record.payload,'Bearer '])assert(!values.includes(needle));
  assert.deepEqual({local:await snapshot(pair.local),control:await snapshot(pair.control)},before);
});
