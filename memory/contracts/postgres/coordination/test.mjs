import test,{before,beforeEach,after} from 'node:test';
import assert from 'node:assert/strict';
import {reserve as reserveControl} from '../governance/fixtures.mjs';
import {F,contextA,contextB,withAdmin,withContext,expectSql,expectSqlAction,request,metadata,deadline,allowSecondActor,snapshot,
  identityA,identityB,optionsA,optionsB,startPair,reset,resetLocal,resetControl,wrapClient,coordinator,execute,accepted,rejected,state,bytes,
  breakOnce,latch,wait,blocked,unboundEffect} from './fixtures.mjs';
let pair;
before(async()=>{
  pair=await startPair();console.log('PI116_META '+JSON.stringify({local:{engine:pair.local.engine,...pair.local.settings},control:{engine:pair.control.engine,...pair.control.settings},
    authority:'synthetic fixture only; not Auth/session',topology:'two fresh PG processes on ONE host; not independent failure/recovery domains',
    scope:'non-content effect probe, fixed target/generation/key version, no cancel/failover/recovery or HTTP/business writes'}));
});
beforeEach(async()=>reset(pair));
after(async()=>{if(pair)await pair.stop();});
const key2=()=>request({key:'synthetic_coordination_key_0002'});
async function checkCounts({effects,attempts=1,control='pending'}){
  const s=await state(pair);assert.equal(s.local.effects.length,effects);assert.equal(s.local.keys.length,effects);assert.equal(s.local.bindings.length,effects);
  assert.equal(s.control.attempts.length,attempts);if(attempts===1)assert.equal(s.control.attempts[0].state,control);return s;
}
async function faults(stage,points){
  for(const point of points){await reset(pair);const fault=breakOnce(stage,point);rejected(await execute(coordinator(pair,fault.options)),'UNAVAILABLE');assert.equal(fault.fired(),true);
    const effects=stage==='reserve'?0:stage==='local'&&point!=='commit_after'?0:1;
    const attempts=stage==='reserve'&&point!=='commit_after'?0:1;
    const done=(stage==='confirm'&&point==='commit_after')||stage==='gate';
    const before=await checkCounts({effects,attempts,control:done?'confirmed':'pending'}),r=accepted(await execute(coordinator(pair)));
    const after=await checkCounts({effects:1,control:'confirmed'});if(effects===1)assert.equal(r.effect_id,before.local.effects[0].effect_id);assert.equal(after.local.heads[0].last_seq,'1');
  }
}

test('T01 two actual fresh PG processes use separate system identifiers and no TCP',async()=>{
  for(const c of [pair.local,pair.control]){assert.equal(c.settings.version,'170011');assert.equal(c.settings.tcp,'');assert.equal(c.settings.fsync,'on');assert.equal(c.settings.sync,'on');}
  const local=(await pair.local.admin.query('SELECT system_identifier::text AS id FROM pg_control_system()')).rows[0].id;
  const control=(await pair.control.admin.query('SELECT system_identifier::text AS id FROM pg_control_system()')).rows[0].id;assert.notEqual(local,control);
});

test('T02 normal two-store coordination commits once and the same raw retry returns the same result',async()=>{
  const api=coordinator(pair),first=accepted(await execute(api));assert.equal(first.control_seq,'1');assert.deepEqual(accepted(await execute(api)),first);
  const s=await checkCounts({effects:1,control:'confirmed'});assert.equal(s.local.bindings[0].commit_digest,s.control.attempts[0].commit_digest);
});

test('T03 recursive object order whitespace and a new correlation ID do not create another effect',async()=>{
  const api=coordinator(pair),r=request(),first=accepted(await execute(api,r));r.request_id=F.id(8765);
  const reverse=v=>Array.isArray(v)?v.map(reverse):v&&typeof v==='object'?Object.fromEntries(Object.entries(v).reverse().map(([k,x])=>[k,reverse(x)])):v;
  assert.deepEqual(accepted(await api.execute(bytes('\n'+JSON.stringify(reverse(r),null,2)+'\t'),identityA,optionsA())),first);await checkCounts({effects:1,control:'confirmed'});
});

test('T04 a same-key different raw body conflicts before leasing a local transaction',async()=>{
  const clean=coordinator(pair);await execute(clean);const before=await state(pair);let local=0;
  const api=coordinator(pair,{onConnect:side=>{if(side==='local')local++;}});rejected(await execute(api,request({payload:'different'})),'IDEMPOTENCY_CONFLICT');
  assert.equal(local,0);assert.deepEqual(await state(pair),before);
});

test('T05 old receipts remain stable after later keys and use the latest head for the final match',async()=>{
  const api=coordinator(pair),first=accepted(await execute(api)),second=accepted(await execute(api,key2()));assert.equal(second.control_seq,'2');assert.notEqual(first.effect_id,second.effect_id);
  assert.deepEqual(accepted(await execute(api)),first);await checkCounts({effects:2,attempts:2});
});

test('T06 operation Actor and Owner namespaces keep independent effects without borrowing a receipt',async()=>{
  const api=coordinator(pair),a=accepted(await execute(api)),rev=accepted(await execute(api,request({operation:'knowledge.revise'})));assert.notEqual(a.effect_id,rev.effect_id);
  for(const c of [pair.local,pair.control])await allowSecondActor(c);
  const actor=accepted(await execute(api,request(),{owner_id:F.ownerA,actor_id:F.actorA2}));assert.equal(actor.control_seq,'3');assert.notEqual(actor.effect_id,a.effect_id);
  const b=accepted(await execute(api,request({context:contextB}),identityB,optionsB()));assert.equal(b.control_seq,'1');assert.equal(b.owner_id,F.ownerB);assert.equal((await state(pair)).local.effects.length,4);
});

test('T07 strict full raw rejection occurs before either connector including duplicate keys and unsafe numbers',async()=>{
  let calls=0;const api=coordinator(pair,{onConnect:()=>{calls++;}}),normal=JSON.stringify(request());assert(normal.includes('"payload":{"sample":"synthetic-probe"}'));
  const inputs=[bytes('{'),bytes(normal.replace('"api_version":"0.1"','"api_version":"0.1","api_version":"0.1"')),
    bytes(normal.replace('"payload":{"sample":"synthetic-probe"}','"payload":9007199254740993')),Buffer.from([0xff]),Buffer.alloc(262145,0x20)];
  for(const b of inputs)rejected(await api.execute(b,identityA,optionsA()),'INVALID_REQUEST');assert.equal(calls,0);await checkCounts({effects:0,attempts:0});
});

test('T08 every other contract operation remains disabled without database leases',async()=>{
  let calls=0;const api=coordinator(pair,{onConnect:()=>{calls++;}});
  for(const op of ['knowledge.get','knowledge.search','knowledge.history','knowledge.review','knowledge.deprecate','knowledge.delete','consent.revoke','source.pause','operation.get']){
    const r=request({operation:op});if(['knowledge.get','knowledge.search','knowledge.history','operation.get'].includes(op))delete r.idempotency_key;
    rejected(await execute(api,r),'OPERATION_DISABLED');
  }
  assert.equal(calls,0);await checkCounts({effects:0,attempts:0});
});

test('T09 malformed trusted options or unregistered identities cannot turn fingerprints into authority',async()=>{
  let calls=0;const api=coordinator(pair,{onConnect:()=>{calls++;}});
  for(const patch of [{scope_id:'bad'},{generation:0},{receipt_deadline:'2050-02-30T00:00:00.000Z'},{extra:true}])rejected(await execute(api,request(),identityA,{...optionsA(),...patch}),'UNAVAILABLE');
  assert.equal(calls,0);rejected(await execute(api,request(),{owner_id:F.ownerA,actor_id:F.actorB}),'UNAVAILABLE');await checkCounts({effects:0,attempts:0});
});

test('T10 reservation statement and COMMIT boundary faults never claim an effect and retry the same pending',async()=>{
  await faults('reserve',['statement_before','commit_before','commit_after']);
});

test('T11 local statement and COMMIT response faults preserve the reservation and never duplicate an effect',async()=>{
  await faults('local',['statement_before','statement_after','commit_before','commit_after']);
});

test('T12 confirmation statement and COMMIT response faults retry the already committed local result',async()=>{
  await faults('confirm',['statement_before','statement_after','commit_before','commit_after']);
});

test('T13 a missing final live-head result cannot be replaced by a cached prior confirmation',async()=>{
  await faults('gate',['statement_before','commit_after']);
});

test('T14 malformed local driver rows are integrity errors before local COMMIT or control confirmation',async()=>{
  for(const change of [r=>({...r,commit_digest:'b'.repeat(64)}),r=>({...r,body:'SYNTHETIC_PRIVATE_UNEXPECTED_COLUMN'}),r=>({...r,commit_digest:'b'.repeat(64),head_digest:'b'.repeat(64)})]){
    await reset(pair);const api=coordinator(pair,{localWrap:c=>wrapClient(c,async(sql,p,next)=>{const r=await next();return sql.includes('apply_bound_probe(')?{...r,rows:[change(r.rows[0])]}:r;})});
    rejected(await execute(api),'INTEGRITY_ERROR');await checkCounts({effects:0});accepted(await execute(coordinator(pair)));await checkCounts({effects:1,control:'confirmed'});
  }
});

test('T15 malformed control reservation or confirmation rows cannot escape the output gates',async()=>{
  for(const phase of ['reserve_probe(','confirm_probe(']){await reset(pair);const api=coordinator(pair,{controlWrap:c=>wrapClient(c,async(sql,p,next)=>{const r=await next();return sql.includes(phase)?{...r,rows:[{...r.rows[0],generation:'2'}]}:r;})});
    rejected(await execute(api),'INTEGRITY_ERROR');await checkCounts({effects:phase==='reserve_probe('?0:1,attempts:phase==='reserve_probe('?0:1});accepted(await execute(coordinator(pair)));
  }
});

test('T16 a new real pending after confirmation blocks publication and old-key retries until it resolves',async()=>{
  let injected=false;const api=coordinator(pair,{controlWrap:c=>{let phase;return wrapClient(c,async(sql,p,next)=>{if(sql.includes('confirm_probe('))phase='confirm';const r=await next();
    if(sql==='COMMIT'&&phase==='confirm'&&!injected){injected=true;await withContext(pair.control,contextA,x=>reserveControl(x,metadata(key2())));}return r;
  });}});
  rejected(await execute(api),'UNAVAILABLE');rejected(await execute(coordinator(pair)),'UNAVAILABLE');assert.equal((await state(pair)).local.effects.length,1);
  const two=accepted(await execute(coordinator(pair),key2()));assert.equal(two.control_seq,'2');assert.equal(accepted(await execute(coordinator(pair))).control_seq,'1');await checkCounts({effects:2,attempts:2});
});

test('T17 independent coordinators actually contend on the same local Owner lock then return one effect',async()=>{
  const held=latch(),entered=latch();let pidA,pidB,a,b,once=false;
  const first=coordinator(pair,{localWrap:c=>wrapClient(c,async(sql,p,next)=>{if(sql.includes('apply_bound_probe(')&&!once){once=true;pidA=(await c.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;const r=await next();held.ready();await held.held;return r;}return next();})});
  const second=coordinator(pair,{localWrap:c=>wrapClient(c,async(sql,p,next)=>{if(sql.includes('apply_bound_probe(')){pidB=(await c.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;entered.ready();}return next();})});
  try{a=execute(first);await wait(held.entered);b=execute(second);await wait(entered.entered);await blocked(pair.local,pidB,pidA);held.release();
    const [x,y]=await Promise.all([a,b]);assert.deepEqual(accepted(x),accepted(y));await checkCounts({effects:1,control:'confirmed'});
  }finally{held.release();await Promise.all([a,b].filter(Boolean));}
});

test('T18 a committed unresolved reservation makes another key BUSY without starting its local work',async()=>{
  const held=latch();let a;
  const first=coordinator(pair,{onConnect:async side=>{if(side==='local'){held.ready();await held.held;}}});
  try{a=execute(first);await wait(held.entered);let local=0;const second=coordinator(pair,{onConnect:side=>{if(side==='local')local++;}});
    rejected(await execute(second,key2()),'BUSY');assert.equal(local,0);await checkCounts({effects:0});held.release();accepted(await a);
  }finally{held.release();if(a)await a;}
});

test('T19 local Grant revocation after reservation refuses the effect and leaves pending for the same retry',async()=>{
  let once=false;const api=coordinator(pair,{localWrap:c=>wrapClient(c,async(sql,p,next)=>{if(sql.includes('apply_bound_probe(')&&!once){once=true;await pair.local.admin.query("UPDATE pi14_core.grants SET state='revoked' WHERE grant_id=$1",[F.grantA]);}return next();})});
  rejected(await execute(api),'FORBIDDEN');await checkCounts({effects:0});await pair.local.admin.query("UPDATE pi14_core.grants SET state='active' WHERE grant_id=$1",[F.grantA]);accepted(await execute(coordinator(pair)));await checkCounts({effects:1,control:'confirmed'});
});

test('T20 current control Grant is required again after the local effect commits before confirmation',async()=>{
  let once=false;const api=coordinator(pair,{localWrap:c=>wrapClient(c,async(sql,p,next)=>{const r=await next();if(sql==='COMMIT'&&!once){once=true;await pair.control.admin.query("UPDATE pi14_core.grants SET state='revoked' WHERE grant_id=$1",[F.grantA]);}return r;})});
  rejected(await execute(api),'FORBIDDEN');await checkCounts({effects:1});await pair.control.admin.query("UPDATE pi14_core.grants SET state='active' WHERE grant_id=$1",[F.grantA]);accepted(await execute(coordinator(pair)));await checkCounts({effects:1,control:'confirmed'});
});

test('T21 either local or control Grant revoked after confirmation blocks the final publication gate',async()=>{
  for(const target of [pair.local,pair.control]){await reset(pair);let once=false;
    const api=coordinator(pair,{controlWrap:c=>{let confirm=false;return wrapClient(c,async(sql,p,next)=>{if(sql.includes('confirm_probe('))confirm=true;const r=await next();if(sql==='COMMIT'&&confirm&&!once){once=true;await target.admin.query("UPDATE pi14_core.grants SET state='revoked' WHERE grant_id=$1",[F.grantA]);}return r;});}});
    rejected(await execute(api),'FORBIDDEN');await checkCounts({effects:1,control:'confirmed'});
  }
});

test('T22 an expired original receipt never executes again or returns its old reference',async()=>{
  const api=coordinator(pair);await execute(api);await pair.local.admin.query("UPDATE pi114_core.used_keys SET receipt_deadline='2000-01-01Z'");const before=await state(pair);
  rejected(await execute(api),'IDEMPOTENCY_EXPIRED');assert.deepEqual(await state(pair),before);
});

test('T23 confirmed control with missing local proof never even attempts a new transactional effect',async()=>{
  const api=coordinator(pair);accepted(await execute(api));await resetLocal(pair);
  await pair.local.admin.query("CREATE SEQUENCE pi116_private.effect_attempts; CREATE FUNCTION pi116_private.count_effect() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$ BEGIN PERFORM nextval('pi116_private.effect_attempts'); RETURN NEW; END $$; CREATE TRIGGER count_effect BEFORE INSERT ON pi114_core.effects FOR EACH ROW EXECUTE FUNCTION pi116_private.count_effect()");
  try{rejected(await execute(api),'INTEGRITY_ERROR');assert.equal((await pair.local.admin.query('SELECT is_called FROM pi116_private.effect_attempts')).rows[0].is_called,false);await checkCounts({effects:0,control:'confirmed'});
  }finally{await pair.local.admin.query('DROP TRIGGER count_effect ON pi114_core.effects; DROP FUNCTION pi116_private.count_effect(); DROP SEQUENCE pi116_private.effect_attempts');}
});

test('T24 an old used key lacking a reservation binding is quarantined rather than attached to a new attempt',async()=>{
  await withAdmin(pair.local,contextA,c=>unboundEffect(c));rejected(await execute(coordinator(pair)),'INTEGRITY_ERROR');const s=await state(pair);
  assert.equal(s.local.effects.length,1);assert.equal(s.local.keys.length,1);assert.equal(s.local.bindings.length,0);assert.equal(s.control.attempts[0].state,'pending');
});

test('T25 controlled loss of only control history cannot rebind an existing local effect to a fresh reservation',async()=>{
  const api=coordinator(pair),first=accepted(await execute(api));await resetControl(pair.control);rejected(await execute(api),'INTEGRITY_ERROR');
  const s=await checkCounts({effects:1});assert.equal(s.local.effects[0].effect_id,first.effect_id);assert.notEqual(s.control.attempts[0].reservation_id,first.reservation_id);
});

test('T26 controlled loss of both synthetic histories demonstrates the missing external recovery anchor',async()=>{
  const api=coordinator(pair),first=accepted(await execute(api));await reset(pair);const second=accepted(await execute(api));
  assert.notEqual(first.reservation_id,second.reservation_id);assert.notEqual(first.effect_id,second.effect_id); // Missing safety facility, NOT safe restore/replay certification.
});

test('T27 local API privileges RLS and deferred mirrors protect the bound result metadata',async()=>{
  const api=coordinator(pair);accepted(await execute(api));accepted(await execute(api,request({context:contextB}),identityB,optionsB()));
  for(const c of [pair.local,pair.control])await allowSecondActor(c);accepted(await execute(api,request(),{owner_id:F.ownerA,actor_id:F.actorA2}));
  await withContext(pair.local,contextA,async c=>{for(const sql of ['SELECT * FROM pi116_core.bindings','DELETE FROM pi116_core.bindings','TRUNCATE pi116_core.heads','SET ROLE pi116_executor','SET ROLE pi116_checker','SELECT * FROM pi114_entry.apply_probe(NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL)'])await expectSql(c,sql,[],'42501');});
  await withAdmin(pair.local,contextA,async c=>{await c.query('SET LOCAL ROLE pi116_executor');
    assert.deepEqual((await c.query('SELECT owner_id,actor_id FROM pi116_core.bindings')).rows,[{owner_id:F.ownerA,actor_id:F.actorA}]);
    assert.deepEqual((await c.query('SELECT owner_id FROM pi116_core.heads')).rows,[{owner_id:F.ownerA}]);
  });
  await withAdmin(pair.local,contextA,async c=>{
    for(const sql of ["UPDATE pi116_core.heads SET commit_digest=repeat('e',64) WHERE owner_id=$1",
      "UPDATE pi116_core.bindings SET commit_digest=repeat('e',64) WHERE owner_id=$1 AND actor_id='"+F.actorA+"'"])
      await expectSqlAction(c,async()=>{await c.query(sql,[F.ownerA]);await c.query('SET CONSTRAINTS ALL IMMEDIATE');},'23514','PI116_MIRROR_INVALID');
  });
});

test('T28 an actual deferred local COMMIT failure cannot be promoted to control confirmation',async()=>{
  await pair.local.admin.query("CREATE FUNCTION pi116_private.synthetic_commit_fault() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS $$ BEGIN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='SYNTHETIC_PRIVATE_COMMIT_FAULT'; END $$; CREATE CONSTRAINT TRIGGER synthetic_commit_fault AFTER INSERT ON pi116_core.bindings DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION pi116_private.synthetic_commit_fault()");
  try{rejected(await execute(coordinator(pair)),'UNAVAILABLE');await checkCounts({effects:0});}finally{await pair.local.admin.query('DROP TRIGGER synthetic_commit_fault ON pi116_core.bindings; DROP FUNCTION pi116_private.synthetic_commit_fault()');}
  accepted(await execute(coordinator(pair)));await checkCounts({effects:1,control:'confirmed'});
});

test('T29 targeted local backend termination before COMMIT leaves the committed control pending intact',async()=>{
  let once=false;const api=coordinator(pair,{localWrap:c=>wrapClient(c,async(sql,p,next)=>{const r=await next();if(sql.includes('apply_bound_probe(')&&!once){once=true;const pid=(await c.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;assert.equal((await pair.local.admin.query('SELECT pg_terminate_backend($1) AS killed',[pid])).rows[0].killed,true);}return r;})});
  rejected(await execute(api),'UNAVAILABLE');await checkCounts({effects:0});accepted(await execute(coordinator(pair)));await checkCounts({effects:1,control:'confirmed'});
});

test('T30 mutable caller bytes identity and trusted options cannot drift after the first await',async()=>{
  const held=latch();let once=false,work;const who={...identityA},options=optionsA(),raw=bytes(JSON.stringify(request())),expected=metadata();
  const api=coordinator(pair,{onConnect:async side=>{if(side==='control'&&!once){once=true;held.ready();await held.held;}}});
  try{work=api.execute(raw,who,options);await wait(held.entered);Object.assign(who,identityB);Object.assign(options,optionsB());raw.fill(0x20);held.release();const r=accepted(await work);assert.equal(r.owner_id,F.ownerA);
    const s=await state(pair);assert.equal(s.local.bindings[0].request_digest,expected.request_digest);assert.equal(s.control.attempts[0].owner_id,F.ownerA);
  }finally{held.release();if(work)await work;}
});

test('T31 body-free frozen outcomes and stored metadata do not mutate knowledge or expose exception fragments',async()=>{
  const before={local:await snapshot(pair.local),control:await snapshot(pair.control)},r=request({payload:'SYNTHETIC_BODY_NEVER_PERSISTED'}),api=coordinator(pair),out=await execute(api,r);accepted(out);
  const s=JSON.stringify({out,state:await state(pair)});for(const needle of [r.request_id,r.idempotency_key,r.body.record.title,r.body.record.payload,'Bearer '])assert(!s.includes(needle));
  assert.deepEqual({local:await snapshot(pair.local),control:await snapshot(pair.control)},before);
  const bad=coordinator(pair,{onConnect:()=>{throw new Error('SYNTHETIC_PRIVATE_EXCEPTION_TEXT');}});const result=await execute(bad);rejected(result,'UNAVAILABLE');assert(!JSON.stringify(result).includes('SYNTHETIC_PRIVATE'));
});

test('T32 control unavailability refuses an old successful retry without leasing a local transaction',async()=>{
  accepted(await execute(coordinator(pair)));const before=await state(pair);let local=0;
  const api=coordinator(pair,{onConnect:side=>{if(side==='local')local++;else throw new Error('SYNTHETIC_CONTROL_UNREACHABLE');}});
  rejected(await execute(api),'UNAVAILABLE');assert.equal(local,0);assert.deepEqual(await state(pair),before);
});

test('T33 the final data Owner lock is actually held while the live control-head gate runs',async()=>{
  const gate=latch();let dataPid,work,writer,locking;
  const api=coordinator(pair,{localWrap:c=>wrapClient(c,async(sql,p,next)=>{if(sql.includes('apply_bound_probe(')&&p[13]===true)dataPid=(await c.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;return next();}),
    controlWrap:c=>wrapClient(c,async(sql,p,next)=>{if(sql.includes('matches_head(')){gate.ready();await gate.held;}return next();})});
  try{work=execute(api);await wait(gate.entered);assert.equal(typeof dataPid,'number');writer=await pair.local.connect('pi14_admin');await writer.query('BEGIN');
    const pid=(await writer.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;
    locking=writer.query('SELECT 1 FROM pi14_core.principals WHERE owner_id=$1 FOR UPDATE',[F.ownerA]).then(value=>({value}),error=>({error}));
    await blocked(pair.local,pid,dataPid);gate.release();accepted(await work);assert.equal((await locking).error,undefined);
  }finally{gate.release();if(work)await work;if(locking)await locking;if(writer){await writer.query('ROLLBACK');await writer.end();}}
});

test('T34 local proof lost after this calls confirmation cannot trigger even a rolled-back new effect at the final gate',async()=>{
  let injected=false;const api=coordinator(pair,{controlWrap:c=>{let confirming=false;return wrapClient(c,async(sql,p,next)=>{if(sql.includes('confirm_probe('))confirming=true;const r=await next();
    if(sql==='COMMIT'&&confirming&&!injected){injected=true;await resetLocal(pair);
      await pair.local.admin.query("CREATE SEQUENCE pi116_private.effect_attempts; CREATE FUNCTION pi116_private.count_effect() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$ BEGIN PERFORM nextval('pi116_private.effect_attempts'); RETURN NEW; END $$; CREATE TRIGGER count_effect BEFORE INSERT ON pi114_core.effects FOR EACH ROW EXECUTE FUNCTION pi116_private.count_effect()");
    }return r;
  });}});
  try{rejected(await execute(api),'INTEGRITY_ERROR');assert.equal(injected,true);assert.equal((await pair.local.admin.query('SELECT is_called FROM pi116_private.effect_attempts')).rows[0].is_called,false);await checkCounts({effects:0,control:'confirmed'});
  }finally{await pair.local.admin.query('DROP TRIGGER IF EXISTS count_effect ON pi114_core.effects; DROP FUNCTION IF EXISTS pi116_private.count_effect(); DROP SEQUENCE IF EXISTS pi116_private.effect_attempts');}
});
