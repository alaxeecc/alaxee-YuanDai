import test,{before,beforeEach,after} from 'node:test';
import assert from 'node:assert/strict';
import {F,contextA,contextB,request,bytes,fingerprinter,identity,options,reconcile,accepted,isolated,proof,fields,original,
  startPair,reset,committed,closed,registered,state,controlSession,reserve,openLocal,openControl,closePair,blocked,settled,noError,
  advanceControl,advanceLocal,localSession,apply,register,bridge,referenceDigest,latch,wait,expectSqlAction,expectSql,corruptControl,
  harness,localOpen,observerOpen,pairerOpen,captured,observed,unknownBefore,unknownAfter,unavailable,retired,observationCounters,attemptCounts} from './fixtures.mjs';
let pair;
before(async()=>{
  pair=await startPair();const ids=await Promise.all([pair.local,pair.control].map(db=>db.admin.query('SELECT system_identifier FROM pg_control_system()').then(r=>r.rows[0].system_identifier)));
  assert.notEqual(ids[0],ids[1]);console.log('PI122_META '+JSON.stringify({separate_system_identifiers:true,local:{engine:pair.local.engine,...pair.local.settings},control:{engine:pair.control.engine,...pair.control.settings},
    topology:'two new same-host synthetic PGs / Unix sockets; not independent recovery or permission domains',
    authority:'trusted fixed live connectors, protected admissions, private function owners and synthetic bridge remain TCB',
    scope:'new supervisor owns new PI121 instance; exact original xid status plus current original reservation; local session must survive'}));
});
beforeEach(async()=>reset(pair));
after(async()=>{if(pair)await pair.stop();});

test('S01 supervised ordinary pairing reuses frozen PI121 and has no arbitrary reobservation input or adoption API',async()=>{
  const r=await committed(pair),h=harness(pair);try{
    assert.deepEqual(Object.keys(h.api),['reconcile','reobserve']);assert(Object.isFrozen(h.api));unavailable(await h.api.reobserve());
    accepted(await reconcile(h.api,r));assert.deepEqual(h.opens,{local:1,control:1,observer:0});assert.deepEqual(h.ends,{local:1,control:1,observer:0});
    unavailable(await h.api.reobserve({reservation_id:r.reservation_id}));assert.equal((await state(pair)).local.effects.length,1);
  }finally{await h.cleanup();}
});

test('S02 exact original rollback retires resources but retains pending old key and BUSY slot without observation DML',async()=>{
  const r=await committed(pair),h=harness(pair,{controlHook:unknownBefore});try{
    isolated(await reconcile(h.api,r),'UNAVAILABLE');assert.deepEqual(h.ends,{local:0,control:0,observer:0});
    assert.equal((await h.raw.control[0].client.query('ROLLBACK')).command,'ROLLBACK');const before=await state(pair);
    await observationCounters(pair,async c=>{retired(await h.api.reobserve());await c.unchanged();});assert.deepEqual(await state(pair),before);
    assert.deepEqual(h.ends,{local:1,control:1,observer:1});isolated(await reconcile(h.api,r),'UNAVAILABLE');unavailable(await h.api.reobserve());
    await controlSession(pair,c=>expectSqlAction(c,()=>reserve(c,{req:request({key:'synthetic_after_retirement_0002'})}),'P0001','PI121_BUSY'));
    assert.equal((await state(pair)).control.attempts[0].reservation_id,r.reservation_id);
  }finally{await h.cleanup();}
});

test('S03 real committed control with discarded ACKs is observed committed and never rolled back or reexecuted',async()=>{
  const r=await committed(pair),h=harness(pair,{controlHook:unknownAfter});try{
    isolated(await reconcile(h.api,r),'UNAVAILABLE');assert.equal((await state(pair)).control.attempts[0].state,'COMMITTED');const before=await state(pair);
    await observationCounters(pair,async c=>{retired(await h.api.reobserve(),'COMMITTED','COMMITTED');await c.unchanged();});assert.deepEqual(await state(pair),before);
  }finally{await h.cleanup();}
});

test('S04 aborted real COMMIT transaction is distinct from both local committed effect and original pending reservation',async()=>{
  const r=await committed(pair),h=harness(pair,{controlHook:async(sql,p,next,c)=>{
    if(sql==='COMMIT'){try{await c.query('SELECT 1/0');}catch{/* Actual PG transaction is now aborted. */}const out=await next();assert.equal(out.command,'ROLLBACK');throw Error('SYNTHETIC_ABORTED_ACK_DISCARDED');}
    if(sql==='ROLLBACK')throw Error('SYNTHETIC_ROLLBACK_NOT_OBSERVED');return next();
  }});try{
    isolated(await reconcile(h.api,r),'UNAVAILABLE');await observationCounters(pair,async c=>{retired(await h.api.reobserve());await c.unchanged();});
    const s=await state(pair);assert.equal(s.local.journal[0].state,'COMMITTED');assert.equal(s.local.effects.length,1);assert.equal(s.control.attempts[0].state,'PENDING');
  }finally{await h.cleanup();}
});

test('S05 aborted repeat confirmation transaction leaves a previously committed terminal intact',async()=>{
  const r=await committed(pair),first=harness(pair);try{accepted(await reconcile(first.api,r));}finally{await first.cleanup();}
  const h=harness(pair,{controlHook:unknownBefore});try{
    isolated(await reconcile(h.api,r),'UNAVAILABLE');await h.raw.control[0].client.query('ROLLBACK');const before=await state(pair);
    await observationCounters(pair,async c=>{retired(await h.api.reobserve(),'ABORTED','COMMITTED');await c.unchanged();});assert.deepEqual(await state(pair),before);
  }finally{await h.cleanup();}
});

test('S06 strict-fenced local terminal is observed exactly with no third state or synthesized effect',async()=>{
  const r=await closed(pair),h=harness(pair,{local_epoch:2,controlHook:unknownAfter});try{
    isolated(await reconcile(h.api,r),'UNAVAILABLE');await observationCounters(pair,async c=>{retired(await h.api.reobserve(),'COMMITTED','ABORTED_FENCED');await c.unchanged();});
    const s=await state(pair);assert.equal(s.local.effects.length,0);assert.equal(s.control.attempts[0].closed_epoch,'2');assert.equal(s.control.attempts[0].execution_epoch,'1');
  }finally{await h.cleanup();}
});

test('S07 new observer really waits for original control settlement while maintenance stays behind local Owner',async()=>{
  const r=await committed(pair),h=harness(pair,{controlHook:unknownBefore}),gate=latch();let work,m,pending;try{
    isolated(await reconcile(h.api,r),'UNAVAILABLE');work=h.api.reobserve();
    // Connect callback is unnecessary: pg_stat_activity identifies only the newly owned observer here.
    const until=performance.now()+1800;let observerPid;
    while(performance.now()<until){const row=(await pair.control.admin.query("SELECT pid FROM pg_stat_activity WHERE pid<>$1 AND wait_event_type='Lock' AND query LIKE '%pi122_control.capture_session%'",[h.raw.control[0].pid])).rows[0];if(row){observerPid=row.pid;break;}await new Promise(r=>setTimeout(r,10));}
    assert(observerPid,'EXPECTED_REAL_OBSERVER_WAIT');await blocked(pair.control,observerPid,h.raw.control[0].pid);
    m=await openLocal(pair,{maintenance:true});pending=settled(m.client.query('SELECT pi120_admin.advance_fence($1,1)',[F.ownerA]));await blocked(pair.local,m.pid,h.raw.local[0].pid);assert.equal(h.ends.local,0);
    await h.raw.control[0].client.query('ROLLBACK');retired(await work);noError(await pending);await m.client.query('ROLLBACK');
  }finally{gate.release();await h.cleanup(work);await closePair(m?.client,undefined,pending);}
});

test('S08 free Owner lock is not original xid settlement after a real savepoint lock release',async()=>{
  const r=await committed(pair),h=harness(pair,{controlHook:unknownBefore,onConnect:async(side,c)=>{if(side==='control')await c.query('SAVEPOINT synthetic_before_owner');}});try{
    isolated(await reconcile(h.api,r),'UNAVAILABLE');await h.raw.control[0].client.query('ROLLBACK TO SAVEPOINT synthetic_before_owner');
    await observationCounters(pair,async c=>{unavailable(await h.api.reobserve());assert.equal(h.ends.local,0);assert.equal(h.ends.control,0);await c.unchanged();});
    assert.equal((await state(pair)).control.attempts[0].state,'PENDING');await h.raw.control[0].client.query('ROLLBACK');retired(await h.api.reobserve());
  }finally{await h.cleanup();}
});

test('S09 observation function return does not release either Owner before actual observer COMMIT',async()=>{
  const r=await committed(pair),gate=latch(),h=harness(pair,{controlHook:unknownAfter,observerHook:async(sql,p,next)=>{if(sql==='COMMIT'){gate.ready();await gate.released;}return next();}});let work,lm,cm,lp,cp;try{
    isolated(await reconcile(h.api,r),'UNAVAILABLE');work=h.api.reobserve();await wait(gate.entered);
    lm=await openLocal(pair,{maintenance:true});cm=await openControl(pair,{maintenance:true});lp=settled(lm.client.query('SELECT pi120_admin.advance_fence($1,1)',[F.ownerA]));cp=settled(cm.client.query('SELECT pi121_admin.advance_fence($1,1)',[F.ownerA]));
    await blocked(pair.local,lm.pid,h.raw.local[0].pid);await blocked(pair.control,cm.pid,h.raw.observer[0].pid);assert.equal(h.ends.local,0);
    gate.release();retired(await work,'COMMITTED','COMMITTED');noError(await lp);noError(await cp);
  }finally{gate.release();await h.cleanup(work);await closePair(lm?.client,cm?.client,Promise.all([lp,cp].filter(Boolean)));}
});

test('S10 unknown observer settlement retains its connection and local lock without allocating another observer',async()=>{
  const r=await committed(pair);let faults=true;const h=harness(pair,{controlHook:unknownAfter,observerHook:(sql,p,next)=>faults?unknownBefore(sql,p,next):next()});try{
    isolated(await reconcile(h.api,r),'UNAVAILABLE');unavailable(await h.api.reobserve());assert.equal(h.ends.local,0);assert.equal(h.ends.observer,0);
    for(let n=0;n<3;n++)unavailable(await h.api.reobserve());assert.equal(h.opens.observer,1);assert.equal(h.ends.control,0);
    faults=false;await observationCounters(pair,async c=>{retired(await h.api.reobserve(),'COMMITTED','COMMITTED');await c.unchanged();});assert.equal(h.opens.observer,2);
  }finally{await h.cleanup();}
});

test('S11 real aborted observer COMMIT returning ROLLBACK never reports safe retirement',async()=>{
  const r=await committed(pair);let abort=true;const h=harness(pair,{controlHook:unknownAfter,observerHook:async(sql,p,next,c)=>{if(sql==='COMMIT'&&abort){abort=false;try{await c.query('SELECT 1/0');}catch{/* Abort actual observation transaction. */}}return next();}});try{
    isolated(await reconcile(h.api,r),'UNAVAILABLE');unavailable(await h.api.reobserve());assert.equal(h.ends.local,0);assert.equal(h.ends.control,0);retired(await h.api.reobserve(),'COMMITTED','COMMITTED');
  }finally{await h.cleanup();}
});

test('S12 actual local backend loss is not a recovery window and cannot authorize retirement or reconnect',async()=>{
  const r=await committed(pair),h=harness(pair,{controlHook:unknownAfter});try{
    isolated(await reconcile(h.api,r),'UNAVAILABLE');assert.equal((await pair.local.admin.query('SELECT pg_terminate_backend($1) AS done',[h.raw.local[0].pid])).rows[0].done,true);
    unavailable(await h.api.reobserve());unavailable(await h.api.reobserve());assert.equal(h.opens.local,1);assert.equal(h.opens.observer,0);assert.equal(h.ends.control,0);
    assert.equal((await advanceLocal(pair)), '2');
  }finally{await h.cleanup();}
});

test('S13 same local backend in a newly rebound transaction does not preserve the original held xid',async()=>{
  const r=await committed(pair),h=harness(pair,{controlHook:unknownAfter});try{
    isolated(await reconcile(h.api,r),'UNAVAILABLE');const c=h.raw.local[0].client;await c.query('ROLLBACK');await c.query('BEGIN');
    const {bind}=await import('../outcome-journal/fixtures.mjs');const {admit}=await import('../outcome-journal/fixtures.mjs');await bind(pair.local.admin,c,contextA,{begin:false});await admit(pair.local,c,contextA,1);await c.query('SET LOCAL ROLE pi122_pairer');
    unavailable(await h.api.reobserve());assert.equal(h.opens.observer,0);assert.equal(h.ends.local,0);
  }finally{await h.cleanup();}
});

async function originalForSql(){const c=await pairerOpen(pair);try{const i=await captured(c.client);await c.client.query('ROLLBACK');return i;}finally{await c.client.end();}}

test('S14 SQL rejects changed system identifier server incarnation or database even with matching logical profile',async()=>{
  const r=await committed(pair),p=proof((await state(pair)).local.journal[0]),i=await originalForSql();let c;try{
    c=await observerOpen(pair);
    for(const [k,v]of [['system_identifier','1'],['server_started','1.000000'],['database_oid','1']])await expectSqlAction(c.client,()=>observed(c.client,p,{...i,[k]:v}),'P0001','PI122_TARGET_CHANGED');
    const out=await observed(c.client,p,i);assert.equal(out.transaction_status,'aborted');assert.equal(out.reservation.state,'PENDING');
  }finally{await closePair(c?.client);}
});

test('S15 original protected admission binds exact backend xid login Owner and Actor independently of current permission',async()=>{
  const r=await committed(pair),p=proof((await state(pair)).local.journal[0]),i=await originalForSql();let c;try{
    c=await observerOpen(pair);
    for(const v of [{backend_pid:i.backend_pid+1},{transaction_id:String(BigInt(i.transaction_id)-1n)},{session_login:'pi14_api'}])
      await expectSqlAction(c.client,()=>observed(c.client,p,{...i,...v}),'P0001','PI122_INTEGRITY_ERROR');
    const own=(await c.client.query('SELECT pg_current_xact_id()::text AS xid')).rows[0].xid;
    await expectSqlAction(c.client,()=>observed(c.client,p,{...i,transaction_id:own}),'P0001','PI122_UNAVAILABLE');
    await pair.control.admin.query('UPDATE pi121_core.admissions SET actor_id=$1 WHERE backend_pid=$2 AND transaction_id=$3',[F.actorA2,i.backend_pid,i.transaction_id]);
    await expectSqlAction(c.client,()=>observed(c.client,p,i),'P0001','PI122_INTEGRITY_ERROR');
    await pair.control.admin.query('UPDATE pi121_core.admissions SET owner_id=$1,actor_id=$2 WHERE backend_pid=$3 AND transaction_id=$4',[F.ownerB,F.actorB,i.backend_pid,i.transaction_id]);
    await expectSqlAction(c.client,()=>observed(c.client,p,i),'P0001','PI122_INTEGRITY_ERROR');
  }finally{await closePair(c?.client);}
});

test('S16 SQL checks all original fields full proof digest shape and exact terminal without DML',async()=>{
  const r=await committed(pair),p=proof((await state(pair)).local.journal[0]),i=await originalForSql();let c;try{
    await pair.control.admin.query('UPDATE pi14_core.grants SET scope_id=$1 WHERE grant_id=$2',[F.scopeUser,F.grantA]);c=await observerOpen(pair);
    const changes={owner_id:F.ownerB,actor_id:F.actorA2,operation:'knowledge.revise',fingerprint_contract:'other',api_version:'9',key_version:'other',
      key_digest:'a'.repeat(64),request_digest:'b'.repeat(64),scope_id:F.scopeUser,history_id:F.extra,local_target_id:F.extra,control_target_id:F.extra,
      generation:'2',execution_epoch:'2',attempt_seq:'2',reservation_id:F.extra,previous_digest:'c'.repeat(64)};
    await observationCounters(pair,async count=>{
      for(const[k,v]of Object.entries(changes)){const changed={...p,[k]:v};changed.terminal_digest=referenceDigest(changed);await expectSqlAction(c.client,()=>observed(c.client,changed,i),'P0001');}
      for(const k of fields){const changed={...p};delete changed[k];await expectSqlAction(c.client,()=>observed(c.client,changed,i),'22023','PI122_INVALID_PROOF');}
      for(const changed of [{...p,terminal_digest:'d'.repeat(64)},{...p,state:'PENDING'},{...p,effect_id:null},{...p,effect_version:'2'},{...p,closed_epoch:'2'}])
        await expectSqlAction(c.client,()=>observed(c.client,changed,i),'P0001','PI122_INTEGRITY_ERROR');
      const extra={...p,extra:'not-allowed'};await expectSqlAction(c.client,()=>observed(c.client,extra,i),'22023','PI122_INVALID_PROOF');
      await count.unchanged();
    });
  }finally{await closePair(c?.client);}
});

test('S17 an old captured terminal cannot cross a later committed control pending head',async()=>{
  const r=await committed(pair),h=harness(pair,{controlHook:unknownAfter});try{
    isolated(await reconcile(h.api,r),'UNAVAILABLE');const later=await controlSession(pair,c=>reserve(c,{req:request({key:'synthetic_later_pending_0002'})}));assert.equal(later.attempt_seq,'2');
    const before=await state(pair);await observationCounters(pair,async c=>{unavailable(await h.api.reobserve());await c.unchanged();});assert.equal(h.ends.local,0);assert.equal(h.ends.control,0);assert.deepEqual(await state(pair),before);
  }finally{await h.cleanup();}
});

test('S18 absent original row after privileged synthetic history loss is not rollback evidence',async()=>{
  const r=await committed(pair),h=harness(pair,{controlHook:unknownAfter});try{
    isolated(await reconcile(h.api,r),'UNAVAILABLE');await pair.control.admin.query('TRUNCATE pi121_core.attempts,pi121_core.heads');
    await corruptControl(pair,"INSERT INTO pi121_core.heads VALUES ($1,0,0,repeat('0',64)),($2,0,0,repeat('0',64))",[F.ownerA,F.ownerB]);
    await observationCounters(pair,async c=>{unavailable(await h.api.reobserve());await c.unchanged();});assert.equal(h.ends.local,0);assert.equal(h.ends.control,0);assert.equal((await state(pair)).control.attempts.length,0);
  }finally{await h.cleanup();}
});

test('S19 a new observation requires its own current transaction bound admission not origin permit or JSON',async()=>{
  const r=await committed(pair);
  for(const opts of [{bind_observer:false},{observer_epoch:2},{observer_context:contextB}]){
    const h=harness(pair,{...opts,controlHook:unknownAfter});try{
      isolated(await reconcile(h.api,r),'UNAVAILABLE');await observationCounters(pair,async c=>{unavailable(await h.api.reobserve());await c.unchanged();});assert.equal(h.ends.local,0);assert.equal(h.ends.control,0);
    }finally{await h.cleanup();}
  }
});

test('S20 current control and local authorization are rechecked rather than inherited from the old pairing',async()=>{
  const r=await committed(pair);
  for(const side of ['control','local']){
    const h=harness(pair,{controlHook:unknownAfter});try{
      isolated(await reconcile(h.api,r),'UNAVAILABLE');
      // Explicit privileged fault; normal cooperative writers must take Owner, tested separately.
      await pair[side].admin.query("UPDATE pi14_core.grants SET state='revoked' WHERE grant_id=$1",[F.grantA]);
      unavailable(await h.api.reobserve(),'FORBIDDEN');assert.equal(h.ends.local,0);assert.equal(h.ends.control,0);
    }finally{await h.cleanup();await pair[side].admin.query("UPDATE pi14_core.grants SET state='active' WHERE grant_id=$1",[F.grantA]);}
  }
});

test('S21 captured observer epoch is never automatically upgraded and a separately captured current permit preserves original execution epoch',async()=>{
  const r=await committed(pair),h=harness(pair,{controlHook:unknownAfter});try{
    isolated(await reconcile(h.api,r),'UNAVAILABLE');assert.equal(await advanceControl(pair),'2');unavailable(await h.api.reobserve());assert.equal(h.ends.local,0);
  }finally{await h.cleanup();}
  const current=harness(pair,{control_epoch:2,observer_epoch:2,controlHook:unknownAfter});try{
    isolated(await reconcile(current.api,r),'UNAVAILABLE');retired(await current.api.reobserve(),'COMMITTED','COMMITTED');assert.equal((await state(pair)).control.attempts[0].execution_epoch,'1');
  }finally{await current.cleanup();}
});

test('S22 observer API and function owners have least privilege no effect confirm reserve fence or adoption grants',async()=>{
  for(const [side,names]of [['local',['pi122_identity','pi122_reader','pi122_pairer']],['control',['pi122_identity','pi122_reader','pi122_pairer','pi122_observer']]]){
    const rows=(await pair[side].admin.query('SELECT rolname,rolsuper,rolbypassrls,rolcanlogin,rolcreatedb,rolcreaterole FROM pg_roles WHERE rolname=ANY($1::name[])',[names])).rows;assert.equal(rows.length,names.length);
    for(const r of rows)for(const k of ['rolsuper','rolbypassrls','rolcanlogin','rolcreatedb','rolcreaterole'])assert.equal(r[k],false);
  }
  for(const role of ['pi122_observer','pi122_reader']){
    const r=(await pair.control.admin.query("SELECT has_table_privilege($1,'pi121_core.attempts','UPDATE') AS update,has_table_privilege($1,'pi121_core.attempts','INSERT') AS insert,has_table_privilege($1,'pi121_core.attempts','DELETE') AS delete,has_function_privilege($1,'pi121_admin.confirm_terminal(jsonb)','EXECUTE') AS confirm,has_function_privilege($1,'pi121_entry.reserve_probe(uuid,uuid,text,text,text,text,text,text,uuid,bigint)','EXECUTE') AS reserve,has_function_privilege($1,'pi121_admin.advance_fence(uuid,bigint)','EXECUTE') AS fence,has_function_privilege($1,'pi114_entry.apply_probe(uuid,uuid,text,text,text,text,text,text,uuid,timestamptz)','EXECUTE') AS effect",[role])).rows[0];
    assert.deepEqual(r,{update:false,insert:false,delete:false,confirm:false,reserve:false,fence:false,effect:false});
  }
  await controlSession(pair,async c=>{
    for(const sql of ['SET ROLE pi122_observer','SET ROLE pi122_pairer','SELECT * FROM pi122_control.capture_session()',"SELECT * FROM pi122_control.observe_terminal('{}','{}')"])
      await expectSql(c,sql,[],'42501');
  });
  await localSession(pair,c=>expectSql(c,'SELECT * FROM pi122_local.held_terminal(NULL)',[],'42501'));
  assert.equal((await pair.control.admin.query("SELECT pg_has_role('pi122_observer','pi122_pairer','MEMBER') AS member")).rows[0].member,false);
  // SET ROLE by a superuser session_login is an administrator ability, not observer membership.
  let c;try{c=await observerOpen(pair);for(const sql of ["SELECT * FROM pi121_admin.confirm_terminal('{}')",'TRUNCATE pi121_core.heads','UPDATE pi121_core.attempts SET state=state','SELECT * FROM pi121_entry.reserve_probe(NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL)'])await expectSql(c.client,sql,[],'42501');}finally{await closePair(c?.client);}
  for(const side of ['local','control']){
    const functions=(await pair[side].admin.query("SELECT p.prosecdef,p.proconfig,pg_get_userbyid(p.proowner) AS owner FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname IN ('pi122_local','pi122_control','pi122_private') AND p.proname NOT LIKE 'count_%'")).rows;
    assert.equal(functions.length,side==='local'?2:3);for(const f of functions){assert(f.prosecdef);assert.deepEqual(f.proconfig,['search_path=pg_catalog']);assert(['pi122_identity','pi122_reader'].includes(f.owner));}
  }
});

test('S23 independent Node digest rejects a projected local proof before any control connection',async()=>{
  const r=await committed(pair),h=harness(pair,{localHook:async(sql,p,next)=>{const out=await next();if(sql.includes('pi122_local.held_terminal'))out.rows[0].terminal.terminal_digest='a'.repeat(64);return out;}});try{
    await observationCounters(pair,async c=>{isolated(await reconcile(h.api,r),'INTEGRITY_ERROR');await c.unchanged();});assert.equal(h.opens.control,0);unavailable(await h.api.reobserve());
  }finally{await h.cleanup();}
});

test('S24 malformed or transplanted observation projections never release local or original control resources',async()=>{
  const r=await committed(pair),changes=[o=>({...o,transaction_status:null}),o=>({...o,transaction_status:'in progress'}),o=>({...o,extra:'not-allowed'}),
    o=>({...o,origin_identity:{...o.origin_identity,backend_pid:o.origin_identity.backend_pid+1}}),
    o=>({...o,observer_identity:{...o.observer_identity,transaction_id:String(BigInt(o.observer_identity.transaction_id)+1n)}}),
    o=>({...o,reservation:{...o.reservation,request_digest:'c'.repeat(64)}}),
    o=>{const reservation={...o.reservation,request_digest:'e'.repeat(64)};reservation.terminal_digest=referenceDigest(reservation);return {...o,reservation};},
    o=>({...o,reservation:{...o.reservation,terminal_digest:'d'.repeat(64)}}),
    o=>({...o,reservation:{...o.reservation,terminal_xid:null}}),o=>({...o,reservation:{...o.reservation,state:'PENDING'}}),
    o=>({...o,reservation:{...o.reservation,receipt:'not-allowed'}})];
  for(const change of changes){const h=harness(pair,{controlHook:unknownAfter,observerHook:async(sql,p,next)=>{const out=await next();if(sql.includes('pi122_control.observe_terminal'))out.rows=[change(out.rows[0])];return out;}});try{
    isolated(await reconcile(h.api,r),'UNAVAILABLE');await observationCounters(pair,async c=>{unavailable(await h.api.reobserve(),'INTEGRITY_ERROR');await c.unchanged();});assert.equal(h.ends.local,0);assert.equal(h.ends.control,0);
  }finally{await h.cleanup();}}
});

test('S25 same local transaction is rechecked after observer settlement before releasing its Owner',async()=>{
  const r=await committed(pair);let checks=0;const h=harness(pair,{controlHook:unknownAfter,localHook:async(sql,p,next)=>{const out=await next();if(sql.includes('pi122_local.held_terminal')&&++checks===3)out.rows[0].transaction_id=String(BigInt(out.rows[0].transaction_id)+1n);return out;}});try{
    isolated(await reconcile(h.api,r),'UNAVAILABLE');unavailable(await h.api.reobserve());assert.equal(checks,3);assert.equal(h.ends.local,0);assert.equal(h.ends.control,1);unavailable(await h.api.reobserve());assert.equal(h.opens.observer,1);
  }finally{await h.cleanup();}
});

test('S26 actual observer SQL error rolls back only observation and permits a fresh bounded retry without DML',async()=>{
  const r=await committed(pair);let fault=true;const h=harness(pair,{controlHook:unknownAfter,observerHook:(sql,p,next,c)=>sql.includes('pi122_control.observe_terminal')&&fault?c.query('SELECT 1/0'):next()});try{
    isolated(await reconcile(h.api,r),'UNAVAILABLE');await observationCounters(pair,async c=>{unavailable(await h.api.reobserve());assert.equal(h.ends.local,0);assert.equal(h.ends.observer,1);fault=false;retired(await h.api.reobserve(),'COMMITTED','COMMITTED');await c.unchanged();});assert.equal(h.opens.observer,2);
  }finally{await h.cleanup();}
});

test('S27 raw identity and original options are synchronously captured not imported or reread during observation',async()=>{
  const r=await committed(pair),raw=bytes(JSON.stringify(request())),who=identity(),o=options(r),h=harness(pair,{controlHook:unknownAfter,onConnect:async side=>{if(side==='local'){raw.fill(32);who.owner_id=F.ownerB;o.reservation_id=F.extra;}}});try{
    isolated(await h.api.reconcile(raw,who,o),'UNAVAILABLE');unavailable(await h.api.reobserve({claimed_rollback:true}));assert.equal(h.opens.observer,0);
    retired(await h.api.reobserve(),'COMMITTED','COMMITTED');assert.equal(h.opens.observer,1);assert.equal((await state(pair)).control.attempts[0].reservation_id,r.reservation_id);
  }finally{await h.cleanup();}
});

test('S28 one in-flight operation spans reobservation settlement and blocks concurrent pair or observe allocation',async()=>{
  const r=await committed(pair),gate=latch(),h=harness(pair,{controlHook:unknownAfter,observerHook:async(sql,p,next)=>{if(sql.includes('pi122_control.observe_terminal')){gate.ready();await gate.released;}return next();}});let work;try{
    isolated(await reconcile(h.api,r),'UNAVAILABLE');work=h.api.reobserve();await wait(gate.entered);unavailable(await h.api.reobserve(),'BUSY');isolated(await reconcile(h.api,r),'BUSY');assert.equal(h.opens.observer,1);
    gate.release();retired(await work,'COMMITTED','COMMITTED');isolated(await reconcile(h.api,r),'UNAVAILABLE');
  }finally{gate.release();await h.cleanup(work);}
});

test('S29 another Owner remains independent of an isolated original pair rather than global serialization',async()=>{
  const r=await committed(pair),h=harness(pair,{controlHook:unknownBefore});let other;try{
    isolated(await reconcile(h.api,r),'UNAVAILABLE');const req=request({context:contextB}),b=await committed(pair,{context:contextB,req});other=harness(pair);
    accepted(await reconcile(other.api,b,req,identity(contextB)));assert.equal(h.ends.local,0);assert.equal(h.ends.control,0);
    await h.raw.control[0].client.query('ROLLBACK');retired(await h.api.reobserve());
  }finally{await h.cleanup();if(other)await other.cleanup();}
});

test('S30 exact original control backend termination is real rollback evidence only while the local window survives',async()=>{
  const r=await committed(pair),h=harness(pair,{controlHook:unknownBefore});try{
    isolated(await reconcile(h.api,r),'UNAVAILABLE');assert.equal((await pair.control.admin.query('SELECT pg_terminate_backend($1) AS done',[h.raw.control[0].pid])).rows[0].done,true);
    await observationCounters(pair,async c=>{retired(await h.api.reobserve());await c.unchanged();});assert.equal((await state(pair)).local.effects.length,1);assert.equal((await state(pair)).control.attempts[0].state,'PENDING');
  }finally{await h.cleanup();}
});

test('S31 close errors or unobservable local retirement never report safe resource retirement',async()=>{
  const r=await committed(pair);
  for(const failSide of ['observer','control','local']){let broken=true;const h=harness(pair,{controlHook:unknownAfter,endHook:async(side,c)=>{if(side===failSide&&broken)throw Error('SYNTHETIC_END_UNOBSERVABLE');await c.end();}});try{
    isolated(await reconcile(h.api,r),'UNAVAILABLE');unavailable(await h.api.reobserve());broken=false;
    if(failSide==='local'){unavailable(await h.api.reobserve());assert.equal(h.opens.observer,1);}else retired(await h.api.reobserve(),'COMMITTED','COMMITTED');
  }finally{await h.cleanup();}}
  let rollback=true;const h=harness(pair,{controlHook:unknownAfter,localHook:async(sql,p,next)=>{const out=await next();if(sql==='ROLLBACK'&&rollback)throw Error('SYNTHETIC_LOCAL_ROLLBACK_ACK_DISCARDED');return out;}});try{
    isolated(await reconcile(h.api,r),'UNAVAILABLE');unavailable(await h.api.reobserve());rollback=false;unavailable(await h.api.reobserve());assert.equal(h.opens.observer,1);assert.equal(h.ends.local,0);
  }finally{await h.cleanup();}
});

test('S32 missing original admission cannot be replaced by matching row and free lock',async()=>{
  const r=await committed(pair),h=harness(pair,{controlHook:unknownAfter});try{
    isolated(await reconcile(h.api,r),'UNAVAILABLE');await pair.control.admin.query('DELETE FROM pi121_core.admissions WHERE backend_pid=$1 AND transaction_id=$2',[h.raw.control[0].pid,h.raw.control[0].xid]);
    await observationCounters(pair,async c=>{unavailable(await h.api.reobserve());await c.unchanged();});assert.equal(h.ends.local,0);assert.equal(h.ends.control,0);
  }finally{await h.cleanup();}
});

test('S33 a committed empty original transaction is settled but does not imply reservation confirmation',async()=>{
  const r=await committed(pair),h=harness(pair,{controlHook:(sql,p,next)=>{if(sql.includes('pi121_admin.confirm_terminal')||sql==='ROLLBACK')throw Error('SYNTHETIC_CONFIRM_NOT_SENT');return next();}});try{
    isolated(await reconcile(h.api,r),'UNAVAILABLE');assert.equal((await h.raw.control[0].client.query('COMMIT')).command,'COMMIT');
    await observationCounters(pair,async c=>{retired(await h.api.reobserve(),'COMMITTED','PENDING');await c.unchanged();});assert.equal((await state(pair)).control.attempts[0].state,'PENDING');assert.equal((await state(pair)).local.effects.length,1);
  }finally{await h.cleanup();}
});

test('S34 missing committed local terminal cannot create an isolation record backfill intent close or effect',async()=>{
  const r=await registered(pair),h=harness(pair,{controlHook:unknownBefore});try{
    const before=await state(pair);await observationCounters(pair,async c=>{isolated(await reconcile(h.api,r),'INTEGRITY_ERROR');unavailable(await h.api.reobserve());await c.unchanged();});assert.equal(h.opens.control,0);assert.equal(h.opens.observer,0);assert.deepEqual(await state(pair),before);
  }finally{await h.cleanup();}
});

test('S35 nontransactional counter guard detects a real rolled back confirmation attempt even with unchanged final history',async()=>{
  const r=await committed(pair),p=proof((await state(pair)).local.journal[0]),before=await state(pair),start=await attemptCounts(pair);let c;try{
    assert(start.effect>0&&start.journal>0&&start.control>0);c=await pairerOpen(pair);
    await observationCounters(pair,async count=>{
      await c.client.query('SELECT * FROM pi121_admin.confirm_terminal($1::jsonb)',[JSON.stringify(p)]);await c.client.query('ROLLBACK');
      const end=await attemptCounts(pair);assert.deepEqual(end,{...start,control:start.control+1});
      await assert.rejects(()=>count.unchanged(),e=>e.code==='ERR_ASSERTION'&&e.message.includes('OBSERVATION_MUST_NOT_ATTEMPT'));
    });
    assert.deepEqual(await state(pair),before);
  }finally{await closePair(c?.client);}
});

test('S36 private observation itself requires current admission and current scope even without the capture helper',async()=>{
  const r=await committed(pair),p=proof((await state(pair)).local.journal[0]),i=await originalForSql();let c;try{
    c=await observerOpen(pair,{bind_admission:false});await expectSqlAction(c.client,()=>observed(c.client,p,i),'P0001','PI121_UNAVAILABLE');await closePair(c.client);c=undefined;
    c=await observerOpen(pair);await pair.control.admin.query("UPDATE pi14_core.grants SET state='revoked' WHERE grant_id=$1",[F.grantA]);
    await expectSqlAction(c.client,()=>observed(c.client,p,i),'42501','PI121_FORBIDDEN');
  }finally{await closePair(c?.client);}
});
