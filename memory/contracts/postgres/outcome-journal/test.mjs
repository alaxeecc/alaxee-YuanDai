import test,{before,beforeEach,after} from 'node:test';
import assert from 'node:assert/strict';
import {start,reset,F,contextA,contextB,bind,admit,request,metadata,deadline,expectSql,expectSqlAction,blocked,settled,sqlError,noError,closePair,snapshot,allowSecondActor,
  ZERO,open,session,host,issue,register,apply,close,read,registered,committed,advance,state,original,referenceDigest,outcome,withCounters,withFault,corrupt} from './fixtures.mjs';
let db;
before(async()=>{db=await start();console.log('PI120_META '+JSON.stringify({local:{engine:db.engine,...db.settings},
  authority:'synthetic admin-issued original tuple and backend/xid/login admission; NOT Auth or a control database',
  topology:'ONE fresh PG on one host, no TCP; no independent failure/recovery/permission domain or current-head anchor',
  scope:'bounded eight-attempt local terminal journal; immutable original execution epoch, no control confirmation/pending clearance/client cancel/restore'}));});
beforeEach(async()=>reset(db));
after(async()=>{if(db)await db.stop();});

test('J01 ordinary API lacks tables roles maintenance issuer and all installed legacy effect entries',async()=>{
  const roles=(await db.admin.query("SELECT rolname,rolsuper,rolbypassrls,rolcanlogin,rolcreatedb,rolcreaterole FROM pg_roles WHERE rolname LIKE 'pi120_%' ORDER BY rolname")).rows;
  assert.equal(roles.length,4);for(const r of roles)for(const k of ['rolsuper','rolbypassrls','rolcanlogin','rolcreatedb','rolcreaterole'])assert.equal(r[k],false);
  const tables=(await db.admin.query("SELECT relname,relrowsecurity,relforcerowsecurity FROM pg_class WHERE relnamespace='pi120_core'::regnamespace AND relkind='r' ORDER BY relname")).rows;
  assert.deepEqual(tables.map(r=>r.relname),['admissions','fences','heads','issues','journal','profiles']);for(const r of tables)assert(r.relrowsecurity&&r.relforcerowsecurity);
  const entries=(await db.admin.query("SELECT p.proname,p.prosecdef,p.proconfig,r.rolname FROM pg_proc p JOIN pg_roles r ON r.oid=p.proowner WHERE p.pronamespace IN ('pi120_entry'::regnamespace,'pi120_admin'::regnamespace) ORDER BY p.proname")).rows;
  assert.equal(entries.length,5);for(const p of entries){assert.equal(p.prosecdef,true);assert.deepEqual(p.proconfig,['search_path=pg_catalog']);assert(['pi120_executor','pi120_maintenance'].includes(p.rolname));}
  await session(db,async c=>{for(const sql of ['SELECT * FROM pi120_core.journal','INSERT INTO pi120_core.issues DEFAULT VALUES','UPDATE pi120_core.fences SET admission_epoch=2',
    'DELETE FROM pi120_core.journal','TRUNCATE pi120_core.heads','SELECT * FROM pi120_core.admissions','SELECT * FROM pi14_fixture.bindings',
    'SET ROLE pi120_guard','SET ROLE pi120_auditor','SET ROLE pi120_executor','SET ROLE pi120_maintenance',
    'SELECT pi120_admin.close_intent(NULL)','SELECT pi120_admin.advance_fence(NULL,1)','SELECT * FROM pi120_admin.read_terminal(NULL)',
    'SELECT pi120_private.lock_current(NULL,NULL)','SELECT * FROM pi114_entry.apply_probe(NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL)',
    'SELECT * FROM pi14_entry.propose(NULL,NULL,NULL,NULL,NULL)','SELECT * FROM pi14_entry.revise(NULL,NULL,NULL,NULL,NULL,NULL,NULL)'])await expectSql(c,sql,[],'42501');});
});

test('J02 registration must COMMIT before one atomic effect key journal and head terminal transaction',async()=>{
  const r=await registered(db),before=await state(db);assert.equal(before.journal[0].state,'PENDING');assert.equal(before.effects.length,0);
  let writer;try{writer=await open(db);outcome(await apply(writer.client,r),'COMMITTED','NEW_TERMINAL_IN_CALLER_TX');assert.deepEqual(await state(db),before,'FUNCTION_RETURN_IS_NOT_COMMIT');
    assert.equal((await writer.client.query('COMMIT')).command,'COMMIT');
  }finally{await closePair(writer?.client);}
  const s=await state(db);assert.equal(s.effects.length,1);assert.equal(s.used_keys.length,1);assert.equal(s.journal[0].state,'COMMITTED');
  assert.deepEqual(original(s.journal[0]),original(r));assert.equal(s.journal[0].terminal_digest,referenceDigest(s.journal[0]));
  assert.equal(s.heads[0].registered_seq,'1');assert.equal(s.heads[0].terminal_seq,'1');assert.equal(s.heads[0].tail_digest,s.journal[0].terminal_digest);
  assert.deepEqual(await session(db,c=>read(c,r),{maintenance:true}),s.journal[0]);
  outcome(await session(db,c=>apply(c,r)),'COMMITTED','EXISTING_TERMINAL');assert.deepEqual(await state(db),s);
});

const unavailable=action=>assert.rejects(action,e=>e.code==='P0001'&&e.message==='PI120_UNAVAILABLE');
const failure=(message,code='P0001')=>e=>e.code===code&&e.message===message;
async function rawHolder(){const h=await open(db,{maintenance:true});await h.client.query('RESET ROLE');await h.client.query('SELECT 1 FROM pi14_core.principals WHERE owner_id=$1 FOR UPDATE',[F.ownerA]);return h;}

test('J03 strict close requires a committed successor fence and its own COMMIT before a private proof',async()=>{
  const r=await registered(db);
  await withCounters(db,async({untouched})=>{
    await assert.rejects(()=>session(db,c=>close(c,r),{maintenance:true}),failure('PI120_NOT_FENCED'));
    assert.equal(await advance(db),'2');const before=await state(db);let m;
    try{m=await open(db,{epoch:2,maintenance:true});outcome(await close(m.client,r),'ABORTED_FENCED','CLOSED_IN_CALLER_TX');assert.deepEqual(await state(db),before);
      await expectSqlAction(m.client,()=>read(m.client,r),'P0001','PI120_TERMINAL_NOT_SETTLED');await m.client.query('ROLLBACK');
    }finally{await closePair(m?.client);}
    assert.deepEqual(await state(db),before);
    outcome(await session(db,c=>close(c,r),{epoch:2,maintenance:true}),'ABORTED_FENCED','CLOSED_IN_CALLER_TX');
    const s=await state(db),j=s.journal[0];assert.deepEqual(original(j),original(r));assert.equal(j.closed_epoch,'2');assert.equal(j.effect_id,null);assert.equal(j.effect_version,null);
    assert.equal(j.terminal_digest,referenceDigest(j));assert.equal(s.effects.length,0);assert.equal(s.used_keys.length,0);assert.equal(s.heads[0].terminal_seq,'1');
    assert.deepEqual(await session(db,c=>read(c,r),{epoch:2,maintenance:true}),j);outcome(await session(db,c=>close(c,r),{epoch:2,maintenance:true}),'ABORTED_FENCED','EXISTING_TERMINAL');
    assert.deepEqual(await state(db),s);await untouched();
  });
});

test('J04 commit abort commit uses three immutable attempt sequences but only two effects',async()=>{
  const a=await committed(db),b=await registered(db,{n:2});assert.equal(await advance(db),'2');
  outcome(await session(db,c=>close(c,b),{epoch:2,maintenance:true}),'ABORTED_FENCED');const c=await committed(db,{n:3,epoch:2});
  const s=await state(db);assert.deepEqual(s.journal.map(j=>[j.attempt_seq,j.state]),[['1','COMMITTED'],['2','ABORTED_FENCED'],['3','COMMITTED']]);
  assert.equal(s.effects.length,2);assert.equal(s.used_keys.length,2);assert.equal(s.heads[0].registered_seq,'3');assert.equal(s.heads[0].terminal_seq,'3');
  let tail=ZERO;for(const [i,r]of [a,b,c].entries()){const j=s.journal[i];assert.deepEqual(original(j),original(r));assert.equal(j.previous_digest,tail);assert.equal(j.terminal_digest,referenceDigest(j));tail=j.terminal_digest;}
  assert.equal(s.heads[0].tail_digest,tail);assert.equal(s.journal[1].execution_epoch,'1');assert.equal(s.journal[2].execution_epoch,'2');
});

test('J05 missing original registration cannot execute close or be backfilled after a fence switch',async()=>{
  const r=await issue(db);assert.equal(await advance(db),'2');
  await withCounters(db,async({untouched,count})=>{
    await unavailable(()=>session(db,c=>register(c,r)));
    await assert.rejects(()=>session(db,c=>register(c,r),{epoch:2}),failure('PI120_FENCED'));
    await assert.rejects(()=>session(db,c=>apply(c,r),{epoch:2}),failure('PI120_INTEGRITY_ERROR'));
    await assert.rejects(()=>session(db,c=>close(c,r),{epoch:2,maintenance:true}),failure('PI120_INTEGRITY_ERROR'));
    await unavailable(()=>session(db,c=>register(c,{reservation_id:F.other}),{epoch:2}));
    await untouched();assert.equal(await count('journal'),0);
  });const s=await state(db);assert.equal(s.journal.length,0);assert.equal(s.heads[0].registered_seq,'0');assert.equal(s.heads[0].terminal_seq,'0');
});

test('J06 uncommitted or rolled back registration is not durable original intent evidence',async()=>{
  const r=await issue(db);await withCounters(db,async({untouched})=>{let c;
    try{c=await open(db);assert.equal(await register(c.client,r),'REGISTERED_IN_CALLER_TX');assert.equal((await state(db)).journal.length,0);
      await expectSqlAction(c.client,()=>apply(c.client,r),'P0001','PI120_REGISTRATION_NOT_SETTLED');await c.client.query('ROLLBACK');
    }finally{await closePair(c?.client);}
    assert.equal((await state(db)).journal.length,0);await untouched();
  });assert.equal(await advance(db),'2');await assert.rejects(()=>session(db,c=>close(c,r),{epoch:2,maintenance:true}),failure('PI120_INTEGRITY_ERROR'));
});

test('J07 a newly admitted host cannot upgrade the immutable original execution epoch',async()=>{
  const r=await registered(db),old=host(db,{epoch:1}),current=host(db,{epoch:2});assert.equal(await advance(db),'2');
  await withCounters(db,async({untouched})=>{
    await unavailable(()=>old(c=>apply(c,r)));await assert.rejects(()=>current(c=>apply(c,r)),failure('PI120_FENCED'));
    assert.equal(await current(c=>register(c,r)),'EXISTING_INTENT');assert.equal((await state(db)).journal[0].execution_epoch,'1');
    outcome(await session(db,c=>close(c,r),{epoch:2,maintenance:true}),'ABORTED_FENCED');outcome(await current(c=>apply(c,r)),'ABORTED_FENCED','EXISTING_TERMINAL');await untouched();
  });
});

test('J08 aborted keys and original reservations remain consumed even with a different request digest',async()=>{
  const req=request({key:'synthetic_aborted_reuse_0001'}),r=await registered(db,{req});await advance(db);await session(db,c=>close(c,r),{epoch:2,maintenance:true});
  await withCounters(db,async({untouched})=>{
    for(const [i,q]of [req,request({key:req.idempotency_key,payload:{sample:'different'}})].entries()){
      const other=await issue(db,{n:10+i,epoch:2,req:q});await assert.rejects(()=>session(db,c=>register(c,other),{epoch:2}),failure('PI120_KEY_REUSED'));
    }
    const before=await state(db);outcome(await session(db,c=>apply(c,r),{epoch:2}),'ABORTED_FENCED','EXISTING_TERMINAL');assert.deepEqual(await state(db),before);await untouched();
  });
});

test('J09 committed keys cannot become new writes and terminal retries never reissue a receipt or effect reference',async()=>{
  const req=request({key:'synthetic_committed_reuse_0001'}),r=await committed(db,{req});await advance(db);
  await withCounters(db,async({untouched})=>{
    const other=await issue(db,{n:2,epoch:2,req:request({key:req.idempotency_key,payload:{sample:'conflicting'}})});
    await assert.rejects(()=>session(db,c=>register(c,other),{epoch:2}),failure('PI120_KEY_REUSED'));
    const before=await state(db);const out=await session(db,c=>apply(c,r,'2000-01-01Z'),{epoch:2});outcome(out,'COMMITTED','EXISTING_TERMINAL');
    assert.equal(Object.hasOwn(out,'effect_id'),false);assert.equal(Object.hasOwn(out,'receipt_deadline'),false);assert.deepEqual(await state(db),before);await untouched();
  });
});

test('J10 GUC claims and a protected admission without independently bound context cannot authenticate',async()=>{
  const r=await registered(db);await withCounters(db,async({untouched})=>{
    for(const options of [{bind_admission:false},{bind_context:false}])await session(db,async c=>{
      await c.query("SELECT set_config('alaxee.admission_epoch','1',true),set_config('alaxee.owner_id',$1,true),set_config('alaxee.actor_id',$2,true)",[F.ownerA,F.actorA]);
      await expectSqlAction(c,()=>apply(c,r),'P0001','PI120_UNAVAILABLE');
    },options);await untouched();
  });
});

test('J11 protected admissions bind exact backend xid login Owner and Actor not transferable fields',async()=>{
  const r=await registered(db);await withCounters(db,async({untouched})=>{
    for(const [column,value]of [['backend_pid',999999],['transaction_id','1'],['session_login','pi14_admin'],['owner_actor',null],['actor_id',F.actorA2]]){
      await session(db,async c=>{const b=(await c.query('SELECT pg_backend_pid() AS pid,pg_current_xact_id()::text AS xid')).rows[0];
        if(column==='owner_actor')await db.admin.query('UPDATE pi120_core.admissions SET owner_id=$3,actor_id=$4 WHERE backend_pid=$1 AND transaction_id=$2',[b.pid,b.xid,F.ownerB,F.actorB]);
        else{assert(['backend_pid','transaction_id','session_login','actor_id'].includes(column));await db.admin.query(`UPDATE pi120_core.admissions SET ${column}=$3 WHERE backend_pid=$1 AND transaction_id=$2`,[b.pid,b.xid,value]);}
        await expectSqlAction(c,()=>apply(c,r),'P0001','PI120_UNAVAILABLE');
      });
    }await untouched();
  });
});

test('J12 backend reuse after real COMMIT or ROLLBACK cannot reuse its old transaction admission',async()=>{
  const r=await registered(db);await withCounters(db,async({untouched})=>{let opened;
    try{opened=await open(db);const c=opened.client;
      for(const command of ['COMMIT','ROLLBACK']){
        if(command==='ROLLBACK'){await bind(db.admin,c,contextA);await admit(db,c,contextA,1);}
        const old=(await c.query('SELECT pg_current_xact_id()::text AS xid')).rows[0].xid;await c.query(command);await bind(db.admin,c,contextA);
        const now=(await c.query('SELECT pg_current_xact_id()::text AS xid')).rows[0].xid;assert.notEqual(now,old);
        await expectSqlAction(c,()=>apply(c,r),'P0001','PI120_UNAVAILABLE');await c.query('ROLLBACK');
      }await untouched();
    }finally{await closePair(opened?.client);} // Settle before DROP of counter triggers on assertion failure.
  });
});

test('J13 an old waiting statement reads current fence only after acquiring Owner not a cached snapshot',async()=>{
  const r=await registered(db);await withCounters(db,async({untouched})=>{let holder,old,pending;
    try{holder=await rawHolder();old=await open(db);pending=settled(apply(old.client,r));await blocked(db,old.pid,holder.pid);
      assert.equal((await state(db)).fences[0].admission_epoch,'1');await holder.client.query("SET LOCAL lock_timeout='500ms'");
      assert.equal((await holder.client.query('SELECT pi120_admin.advance_fence($1,1) AS epoch',[F.ownerA])).rows[0].epoch,'2');
      await holder.client.query('COMMIT');sqlError(await pending,'P0001','PI120_UNAVAILABLE');await untouched();
    }finally{await closePair(holder?.client,old?.client,pending);}
  });
});

test('J14 old execution holder COMMIT forces maintenance to wait for settlement and never becomes aborted',async()=>{
  const r=await registered(db);let old,m,pending;
  try{old=await open(db);outcome(await apply(old.client,r),'COMMITTED');m=await open(db,{maintenance:true});
    pending=settled(m.client.query('SELECT pi120_admin.advance_fence($1,1) AS epoch',[F.ownerA]));await blocked(db,m.pid,old.pid);
    assert.equal((await state(db)).journal[0].state,'PENDING');await old.client.query('SELECT 1');await blocked(db,m.pid,old.pid);
    assert.equal((await old.client.query('COMMIT')).command,'COMMIT');assert.equal(noError(await pending).rows[0].epoch,'2');
    assert.equal((await state(db)).fences[0].admission_epoch,'1');await m.client.query('COMMIT');
    const before=await state(db);outcome(await session(db,c=>close(c,r),{epoch:2,maintenance:true}),'COMMITTED','EXISTING_TERMINAL');assert.deepEqual(await state(db),before);assert.equal(before.effects.length,1);
  }finally{await closePair(old?.client,m?.client,pending);}
});

test('J15 old execution holder ROLLBACK only leaves the registered intent until fenced closure COMMIT',async()=>{
  const r=await registered(db);let old,m,pending;
  try{old=await open(db);outcome(await apply(old.client,r),'COMMITTED');m=await open(db,{maintenance:true});
    pending=settled(m.client.query('SELECT pi120_admin.advance_fence($1,1) AS epoch',[F.ownerA]));await blocked(db,m.pid,old.pid);
    await old.client.query('ROLLBACK');assert.equal(noError(await pending).rows[0].epoch,'2');await m.client.query('COMMIT');
    let s=await state(db);assert.equal(s.effects.length,0);assert.equal(s.journal[0].state,'PENDING');assert.equal(s.heads[0].terminal_seq,'0');
    outcome(await session(db,c=>close(c,r),{epoch:2,maintenance:true}),'ABORTED_FENCED');s=await state(db);assert.equal(s.effects.length,0);assert.deepEqual(original(s.journal[0]),original(r));
  }finally{await closePair(old?.client,m?.client,pending);}
});

test('J16 maintenance also waits for uncommitted registration and cannot invent rolled back registration',async()=>{
  for(const decision of ['COMMIT','ROLLBACK']){await reset(db);const r=await issue(db);let writer,m,pending;
    try{writer=await open(db);await register(writer.client,r);m=await open(db,{maintenance:true});pending=settled(m.client.query('SELECT pi120_admin.advance_fence($1,1) AS epoch',[F.ownerA]));
      await blocked(db,m.pid,writer.pid);await writer.client.query(decision);assert.equal(noError(await pending).rows[0].epoch,'2');await m.client.query('COMMIT');
      if(decision==='COMMIT')outcome(await session(db,c=>close(c,r),{epoch:2,maintenance:true}),'ABORTED_FENCED');
      else await assert.rejects(()=>session(db,c=>close(c,r),{epoch:2,maintenance:true}),failure('PI120_INTEGRITY_ERROR'));
      assert.equal((await state(db)).effects.length,0);
    }finally{await closePair(writer?.client,m?.client,pending);}
  }
});

test('J17 a fence function return followed by actual ROLLBACK does not fence a waiting old execution',async()=>{
  const r=await registered(db);let m,old,pending;
  try{m=await open(db,{maintenance:true});await m.client.query('SELECT pi120_admin.advance_fence($1,1)',[F.ownerA]);old=await open(db);
    pending=settled(apply(old.client,r));await blocked(db,old.pid,m.pid);await m.client.query('ROLLBACK');outcome(noError(await pending),'COMMITTED');await old.client.query('COMMIT');
    const s=await state(db);assert.equal(s.fences[0].admission_epoch,'1');assert.equal(s.effects.length,1);assert.equal(s.journal[0].state,'COMMITTED');
  }finally{await closePair(m?.client,old?.client,pending);}
});

test('J18 targeted synthetic backend termination rolls back before waiting maintenance may advance',async()=>{
  const r=await registered(db);let old,m,pending;
  try{old=await open(db);await apply(old.client,r);m=await open(db,{maintenance:true});pending=settled(m.client.query('SELECT pi120_admin.advance_fence($1,1) AS epoch',[F.ownerA]));
    await blocked(db,m.pid,old.pid);assert.equal((await db.admin.query('SELECT pg_terminate_backend($1) AS killed',[old.pid])).rows[0].killed,true);
    assert.equal(noError(await pending).rows[0].epoch,'2');await m.client.query('COMMIT');const s=await state(db);assert.equal(s.effects.length,0);assert.equal(s.journal[0].state,'PENDING');
    outcome(await session(db,c=>close(c,r),{epoch:2,maintenance:true}),'ABORTED_FENCED');
  }finally{await closePair(old?.client,m?.client,pending);}
});

test('J19 a real lock timeout or reported rollback does not establish a terminal outcome',async()=>{
  const r=await registered(db);let old,m;
  try{old=await open(db);await apply(old.client,r);m=await open(db,{maintenance:true});await m.client.query("SET LOCAL lock_timeout='80ms'");
    await assert.rejects(()=>m.client.query('SELECT pi120_admin.advance_fence($1,1)',[F.ownerA]),e=>e.code==='55P03');await m.client.query('ROLLBACK');
    assert.equal((await state(db)).journal[0].state,'PENDING');await old.client.query('ROLLBACK');assert.equal((await state(db)).journal[0].state,'PENDING');
    await assert.rejects(()=>session(db,c=>close(c,r),{maintenance:true}),failure('PI120_NOT_FENCED'));
  }finally{await closePair(old?.client,m?.client);}
  assert.equal((await state(db)).effects.length,0);
});

test('J20 private proof waits for closure COMMIT or ROLLBACK rather than treating its function return as durable',async()=>{
  for(const decision of ['COMMIT','ROLLBACK']){await reset(db);const r=await registered(db);await advance(db);let m,reader,pending;
    try{m=await open(db,{epoch:2,maintenance:true});await close(m.client,r);reader=await open(db,{epoch:2,maintenance:true});pending=settled(read(reader.client,r));
      await blocked(db,reader.pid,m.pid);assert.equal((await state(db)).journal[0].state,'PENDING');await m.client.query(decision);
      if(decision==='COMMIT'){const j=noError(await pending);assert.equal(j.state,'ABORTED_FENCED');assert.equal(j.terminal_digest,referenceDigest(j));}
      else sqlError(await pending,'P0001','PI120_PENDING');
    }finally{await closePair(m?.client,reader?.client,pending);}
  }
});

test('J21 private proof waits for actual execution settlement and never turns rollback into a proof',async()=>{
  for(const decision of ['COMMIT','ROLLBACK']){await reset(db);const r=await registered(db);let old,reader,pending;
    try{old=await open(db);await apply(old.client,r);reader=await open(db,{maintenance:true});pending=settled(read(reader.client,r));await blocked(db,reader.pid,old.pid);
      await old.client.query(decision);if(decision==='COMMIT')assert.equal(noError(await pending).state,'COMMITTED');else sqlError(await pending,'P0001','PI120_PENDING');
    }finally{await closePair(old?.client,reader?.client,pending);}
  }
});

test('J22 statement and deferred COMMIT failures atomically roll back effect key terminal and head not registration',async()=>{
  for(const action of ['apply','close'])for(const deferred of [false,true]){await reset(db);const r=await registered(db);if(action==='close')await advance(db);
    const before=await state(db);await withFault(db,{deferred},async()=>{
      await assert.rejects(()=>session(db,c=>(action==='apply'?apply:close)(c,r),{epoch:action==='apply'?1:2,maintenance:action==='close'}),failure('PI120_SYNTHETIC_FAULT'));
    });assert.deepEqual(await state(db),before);assert.equal(before.journal[0].state,'PENDING');
  }
});

test('J23 deliberately discarded COMMIT acknowledgments keep the same terminal and never repeat an effect',async()=>{
  for(const action of ['apply','close']){await reset(db);const r=await registered(db);if(action==='close')await advance(db);
    const options={epoch:action==='apply'?1:2,maintenance:action==='close'};
    // Controlled driver boundary: COMMIT really completes, then this harness discards its result.
    await assert.rejects(async()=>{await session(db,c=>(action==='apply'?apply:close)(c,r),options);throw new Error('SYNTHETIC_ACK_DISCARDED');},/SYNTHETIC_ACK_DISCARDED/);
    const before=await state(db);await withCounters(db,async({untouched})=>{outcome(await session(db,c=>(action==='apply'?apply:close)(c,r),options),action==='apply'?'COMMITTED':'ABORTED_FENCED','EXISTING_TERMINAL');await untouched();});
    assert.deepEqual(await state(db),before);assert.equal(before.effects.length,action==='apply'?1:0);
  }
});

test('J24 current Grant credential and original scope authorization remain mandatory for execution and private closure',async()=>{
  for(const action of ['apply','close'])for(const change of ['grant','credential','scope']){await reset(db);const r=await registered(db);if(action==='close')await advance(db);
    if(change==='grant')await db.admin.query("UPDATE pi14_core.grants SET state='revoked' WHERE grant_id=$1",[F.grantA]);
    if(change==='credential')await db.admin.query('UPDATE pi14_core.actors SET credential_epoch=2 WHERE owner_id=$1 AND actor_id=$2',[F.ownerA,F.actorA]);
    const context=change==='scope'?{...contextA,project_id:F.beta}:contextA;const before=await state(db);
    await withCounters(db,async({untouched})=>{await assert.rejects(()=>session(db,c=>(action==='apply'?apply:close)(c,r),{context,epoch:action==='apply'?1:2,maintenance:action==='close'}),
      change==='credential'?failure('PI120_UNAVAILABLE'):failure('PI120_FORBIDDEN','42501'));await untouched();});assert.deepEqual(await state(db),before);
  }
});

test('J25 a private proof retains Owner through its caller settlement and excludes a cooperating policy writer',async()=>{
  const r=await committed(db);let reader,writer,pending;
  try{reader=await open(db,{maintenance:true});assert.equal((await read(reader.client,r)).state,'COMMITTED');writer=await open(db,{maintenance:true});await writer.client.query('RESET ROLE');
    pending=settled(writer.client.query('SELECT 1 FROM pi14_core.principals WHERE owner_id=$1 FOR UPDATE',[F.ownerA]));await blocked(db,writer.pid,reader.pid);
    await reader.client.query('COMMIT');noError(await pending);await writer.client.query("UPDATE pi14_core.grants SET state='revoked' WHERE grant_id=$1",[F.grantA]);await writer.client.query('COMMIT');
    await assert.rejects(()=>session(db,c=>read(c,r),{maintenance:true}),failure('PI120_FORBIDDEN','42501'));
  }finally{await closePair(reader?.client,writer?.client,pending);}
});

test('J26 Owner Actor and operation namespaces share ordered Owner history without borrowing an original key',async()=>{
  const req=request({key:'synthetic_namespace_key_0001'});await committed(db,{req});await allowSecondActor(db);
  const actor2={...contextA,actor_id:F.actorA2};await committed(db,{n:2,context:actor2,req});await committed(db,{n:3,req:request({key:req.idempotency_key,operation:'knowledge.revise'})});
  await committed(db,{n:4,context:contextB,req:request({key:req.idempotency_key,context:contextB})});
  const s=await state(db);assert.equal(s.effects.length,4);assert.deepEqual(s.heads.map(h=>h.terminal_seq),['3','1']);
  assert.equal(new Set(s.journal.map(j=>j.effect_id)).size,4);for(const j of s.journal)assert.equal(j.terminal_digest,referenceDigest(j));
});

test('J27 corrupted terminal or head digest quarantines every entry before any effect attempt',async()=>{
  for(const kind of ['terminal','head']){await reset(db);const r=await committed(db),next=await issue(db,{n:2});
    if(kind==='terminal')await corrupt(db,"UPDATE pi120_core.journal SET terminal_digest=repeat('f',64) WHERE owner_id=$1",[F.ownerA]);
    // A forged terminal also gets a matching forged head, so the SQL recomputation itself is required.
    await db.admin.query('ALTER TABLE pi120_core.heads DISABLE TRIGGER head_transition');try{await db.admin.query("UPDATE pi120_core.heads SET tail_digest=repeat('f',64) WHERE owner_id=$1",[F.ownerA]);}finally{await db.admin.query('ALTER TABLE pi120_core.heads ENABLE TRIGGER head_transition');}
    const before=await state(db);await withCounters(db,async({untouched})=>{for(const [action,options]of [[c=>register(c,next),{}],[c=>apply(c,r),{}],[c=>close(c,r),{maintenance:true}],[c=>read(c,r),{maintenance:true}]])
      await assert.rejects(()=>session(db,action,options),failure('PI120_INTEGRITY_ERROR'));await untouched();});assert.deepEqual(await state(db),before);
  }
});

test('J28 a resealed locally consistent terminal still must match its protected original issue tuple',async()=>{
  const r=await committed(db),s=await state(db),j={...s.journal[0],request_digest:'e'.repeat(64)};j.terminal_digest=referenceDigest(j);
  // Privileged synthetic corruption deliberately repairs local hash/head/key mirror, NOT original issue.
  await corrupt(db,'UPDATE pi120_core.journal SET request_digest=$2,terminal_digest=$3 WHERE owner_id=$1',[F.ownerA,j.request_digest,j.terminal_digest]);
  await db.admin.query('UPDATE pi114_core.used_keys SET request_digest=$2 WHERE owner_id=$1',[F.ownerA,j.request_digest]);
  await db.admin.query('ALTER TABLE pi120_core.heads DISABLE TRIGGER head_transition');try{await db.admin.query('UPDATE pi120_core.heads SET tail_digest=$2 WHERE owner_id=$1',[F.ownerA,j.terminal_digest]);}finally{await db.admin.query('ALTER TABLE pi120_core.heads ENABLE TRIGGER head_transition');}
  await withCounters(db,async({untouched})=>{await assert.rejects(()=>session(db,c=>apply(c,r)),failure('PI120_INTEGRITY_ERROR'));await assert.rejects(()=>session(db,c=>read(c,r),{maintenance:true}),failure('PI120_INTEGRITY_ERROR'));await untouched();});
});

test('J29 missing effect key mirrors or mismatching original metadata cannot be silently repaired',async()=>{
  for(const kind of ['both_missing','orphan_key','wrong_request']){await reset(db);const r=await committed(db);
    if(kind==='both_missing'){await db.admin.query('DELETE FROM pi114_core.used_keys');await db.admin.query('DELETE FROM pi114_core.effects');}
    else if(kind==='orphan_key'){
      // Explicit superuser-only referential-integrity bypass in the owned synthetic target.
      await db.admin.query('ALTER TABLE pi114_core.effects DISABLE TRIGGER ALL');try{await db.admin.query('DELETE FROM pi114_core.effects');}finally{await db.admin.query('ALTER TABLE pi114_core.effects ENABLE TRIGGER ALL');}
    }else await db.admin.query("UPDATE pi114_core.used_keys SET request_digest=repeat('b',64)");
    const before=await state(db);await withCounters(db,async({untouched})=>{await assert.rejects(()=>session(db,c=>apply(c,r)),failure('PI120_INTEGRITY_ERROR'));await assert.rejects(()=>session(db,c=>close(c,r),{maintenance:true}),failure('PI120_INTEGRITY_ERROR'));await untouched();});assert.deepEqual(await state(db),before);
  }
});

test('J30 lost registered or committed history is not recreated from issue or effect absence',async()=>{
  for(const terminal of [false,true]){await reset(db);const r=terminal?await committed(db):await registered(db);await corrupt(db,'DELETE FROM pi120_core.journal WHERE owner_id=$1',[F.ownerA]);await advance(db);
    await withCounters(db,async({untouched,count})=>{await assert.rejects(()=>session(db,c=>register(c,r),{epoch:2}),failure('PI120_INTEGRITY_ERROR'));
      await assert.rejects(()=>session(db,c=>close(c,r),{epoch:2,maintenance:true}),failure('PI120_INTEGRITY_ERROR'));await untouched();assert.equal(await count('journal'),0);});
  }
});

test('J31 immutable tuple terminal input and monotonic fence guards reject direct privileged lab mutations',async()=>{
  const r=await committed(db);const c=await db.connect('pi14_admin');try{await c.query('BEGIN');
    for(const sql of ["UPDATE pi120_core.journal SET execution_epoch=2", "UPDATE pi120_core.journal SET state='PENDING',effect_id=NULL,effect_version=NULL,terminal_digest=NULL,terminal_xid=NULL",
      'DELETE FROM pi120_core.journal','UPDATE pi120_core.issues SET attempt_seq=2','DELETE FROM pi120_core.issues','UPDATE pi120_core.profiles SET generation=1',
      'UPDATE pi120_core.heads SET registered_seq=registered_seq','UPDATE pi120_core.fences SET admission_epoch=1','UPDATE pi120_core.fences SET admission_epoch=3','DELETE FROM pi120_core.fences'])
      await expectSql(c,sql,[],'23514');
  }finally{await c.query('ROLLBACK');await c.end();}
  await session(db,async m=>{for(const sql of ['INSERT INTO pi120_core.journal DEFAULT VALUES','INSERT INTO pi120_core.issues DEFAULT VALUES','SELECT * FROM pi120_core.admissions',
    'UPDATE pi120_core.journal SET effect_id=NULL','DELETE FROM pi120_core.journal','TRUNCATE pi120_core.heads','INSERT INTO pi114_core.effects DEFAULT VALUES',
    'SELECT * FROM pi114_entry.apply_probe(NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL)','SELECT * FROM pi120_entry.apply_registered_probe(NULL,NULL)'])await expectSql(m,sql,[],'42501');
    assert.equal((await read(m,r)).state,'COMMITTED');
  },{maintenance:true});
});

test('J32 bounded eight-attempt profile and epoch overflow reject without wraparound or forgetting old keys',async()=>{
  let first;for(let n=1;n<=8;n++){const r=await committed(db,{n});first??=r;}const before=await state(db);assert.equal(before.heads[0].terminal_seq,'8');assert.equal(before.effects.length,8);
  await assert.rejects(()=>issue(db,{n:9}),e=>e.code==='23514');outcome(await session(db,c=>apply(c,first)),'COMMITTED','EXISTING_TERMINAL');assert.deepEqual(await state(db),before);
  // Explicit test-admin initialization of the numeric boundary, not a reset/restore API.
  await db.admin.query('ALTER TABLE pi120_core.fences DISABLE TRIGGER monotonic_fence');try{await db.admin.query('UPDATE pi120_core.fences SET admission_epoch=9007199254740991 WHERE owner_id=$1',[F.ownerA]);}finally{await db.admin.query('ALTER TABLE pi120_core.fences ENABLE TRIGGER monotonic_fence');}
  await assert.rejects(()=>advance(db,'9007199254740991'),failure('PI120_INVALID_EPOCH','22023'));assert.equal((await state(db)).fences[0].admission_epoch,'9007199254740991');
});

test('J33 unsupported transaction isolation read only and missing current fence fail before any effect attempt',async()=>{
  const r=await registered(db);await withCounters(db,async({untouched})=>{
    for(const begin of ['BEGIN ISOLATION LEVEL REPEATABLE READ','BEGIN ISOLATION LEVEL SERIALIZABLE','BEGIN READ ONLY']){const c=await db.connect();try{await c.query(begin);await assert.rejects(()=>apply(c,r),failure('PI120_UNAVAILABLE'));}finally{await c.query('ROLLBACK');await c.end();}}
    await db.admin.query('ALTER TABLE pi120_core.fences DISABLE TRIGGER monotonic_fence');try{await db.admin.query('DELETE FROM pi120_core.fences WHERE owner_id=$1',[F.ownerA]);}finally{await db.admin.query('ALTER TABLE pi120_core.fences ENABLE TRIGGER monotonic_fence');}
    await unavailable(()=>session(db,c=>apply(c,r)));await untouched();
  });
});

test('J34 conditional maintenance callers serialize reject stale permits and cannot advance twice',async()=>{
  let first,second,pending;try{first=await open(db,{maintenance:true});second=await open(db,{maintenance:true});
    assert.equal((await first.client.query('SELECT pi120_admin.advance_fence($1,1) AS epoch',[F.ownerA])).rows[0].epoch,'2');
    pending=settled(second.client.query('SELECT pi120_admin.advance_fence($1,1)',[F.ownerA]));await blocked(db,second.pid,first.pid);await first.client.query('COMMIT');sqlError(await pending,'P0001','PI120_UNAVAILABLE');
  }finally{await closePair(first?.client,second?.client,pending);}
  await assert.rejects(()=>advance(db,1,{epoch:2}),failure('PI120_FENCE_CONFLICT'));assert.equal((await state(db)).fences[0].admission_epoch,'2');
  await session(db,async c=>{await expectSql(c,'SELECT pi120_admin.advance_fence($1,2)',[F.ownerB],'P0001','PI120_UNAVAILABLE');},{epoch:2,maintenance:true});
});

test('J35 privileged whole synthetic history reset demonstrates missing external currentness not safe restore',async()=>{
  const a=await committed(db),old=(await state(db)).journal[0];await reset(db);const b=await committed(db),now=(await state(db)).journal[0];
  assert.deepEqual(original(a),original(b));assert.notEqual(old.effect_id,now.effect_id);assert.equal(old.terminal_digest,referenceDigest(old));assert.equal(now.terminal_digest,referenceDigest(now));
  outcome(await session(db,c=>apply(c,b)),'COMMITTED','EXISTING_TERMINAL');assert.equal((await state(db)).effects.length,1);
  // Test administrator can reset ALL synthetic evidence. Hash/RLS cannot independently detect that.
});

test('J36 independent Node recomputation binds every terminal framing field in actual SQL',async()=>{
  await committed(db);const j=(await state(db)).journal[0];
  const patches={owner_id:F.ownerB,actor_id:F.actorA2,operation:'knowledge.revise',fingerprint_contract:'synthetic-other',api_version:'synthetic-other',key_version:'synthetic-other',
    key_digest:'c'.repeat(64),request_digest:'d'.repeat(64),scope_id:F.scopeBeta,history_id:F.id(12901),local_target_id:F.id(12902),control_target_id:F.id(12903),
    generation:'2',execution_epoch:'2',attempt_seq:'2',reservation_id:F.id(12904),previous_digest:'a'.repeat(64),state:'ABORTED_FENCED',effect_id:F.id(12905),effect_version:'2',closed_epoch:'2'};
  for(const [key,value]of Object.entries(patches)){const probe={...j,[key]:value};const digest=(await db.admin.query('SELECT pi120_private.terminal_digest(jsonb_populate_record(NULL::pi120_core.journal,$1::jsonb)) AS digest',[JSON.stringify(probe)])).rows[0].digest;
    assert.equal(digest,referenceDigest(probe),'SQL_NODE_FRAMING_DRIFT_'+key);assert.notEqual(digest,j.terminal_digest,'UNBOUND_TERMINAL_FIELD_'+key);
  }
});

test('J37 maintenance joins Owner even before any fence read while another Owner proceeds independently',async()=>{
  let holder,m,pending;try{holder=await rawHolder();m=await open(db,{maintenance:true});pending=settled(m.client.query('SELECT pi120_admin.advance_fence($1,1) AS epoch',[F.ownerA]));
    await blocked(db,m.pid,holder.pid);const b=await committed(db,{n:10,context:contextB,req:request({context:contextB})});assert.equal(b.owner_id,F.ownerB);
    assert.equal(await advance(db,1,{context:contextB}),'2');await blocked(db,m.pid,holder.pid);await holder.client.query('ROLLBACK');assert.equal(noError(await pending).rows[0].epoch,'2');await m.client.query('COMMIT');
    assert.deepEqual((await state(db)).fences.map(f=>f.admission_epoch),['2','2']);
  }finally{await closePair(holder?.client,m?.client,pending);}
});

test('J38 another pending or wrong original sequence and prefix cannot obtain a new journal slot',async()=>{
  const r=await registered(db),other=await issue(db,{n:2,seq:2});
  await withCounters(db,async({untouched,count})=>{await assert.rejects(()=>session(db,c=>register(c,other)),failure('PI120_BUSY'));assert.equal(await session(db,c=>register(c,r)),'EXISTING_INTENT');assert.equal(await count('journal'),0);await untouched();});
  await advance(db);await session(db,c=>close(c,r),{epoch:2,maintenance:true});
  for(const options of [{seq:4},{seq:2,previous:ZERO}]){const invalid=await issue(db,{n:10+options.seq,epoch:2,...options});
    await withCounters(db,async({untouched,count})=>{await assert.rejects(()=>session(db,c=>register(c,invalid),{epoch:2}),failure('PI120_INTEGRITY_ERROR'));assert.equal(await count('journal'),0);await untouched();});
  }
});

test('J39 even the synthetic issuer cannot register its still uncommitted original issue in that transaction',async()=>{
  let issuer;await withCounters(db,async({untouched,count})=>{try{issuer=await open(db,{maintenance:true});await issuer.client.query('RESET ROLE');
    // Same caller transaction really INSERTs the issue; only a fixture superuser can simulate this.
    const r=await issue({...db,admin:issuer.client});assert.equal(r.issued_xid,issuer.xid);assert.equal((await state(db)).issues.length,0);
    await issuer.client.query('SET LOCAL ROLE pi14_api');await expectSqlAction(issuer.client,()=>register(issuer.client,r),'P0001','PI120_FENCED');assert.equal(await count('journal'),0);await untouched();
  }finally{await closePair(issuer?.client);}});
});
