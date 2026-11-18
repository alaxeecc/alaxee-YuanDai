import test, { before, beforeEach, after } from 'node:test';
import assert from 'node:assert/strict';
import { setTimeout as delay } from 'node:timers/promises';
import { startSyntheticCluster } from '../cluster.mjs';
import { F, contextA, contextB, install, reset, bind, withContext, withAdmin, expectSql, expectSqlAction, request, metadata,
  allowSecondActor, open, settled, noError, sqlError, blocked, closePair, snapshot,
  generation, zero, commitDigest, reserve, confirm, matches, state, withFault } from './fixtures.mjs';
let cluster;
const api = (fn, context = contextA) => withContext(cluster, context, fn);
const take = (fp = metadata(), scope = F.scopeA, gen = generation, context = contextA) => api(c => reserve(c, fp, scope, gen), context);
const finish = (attempt, options = {}, context = contextA) => api(c => confirm(c, attempt, options), context);
const check = (options = {}, context = contextA) => api(c => matches(c, options), context);
const rejected = (c, fn, code = 'P0001', message = 'PI115_UNAVAILABLE') => expectSqlAction(c, fn, code, message);
const emptyResult = (r, code) => assert.deepEqual(r, { disposition: code, generation: null, control_seq: null, reservation_id: null, commit_digest: null });
const pending = (r, first) => assert.deepEqual(r, { ...first, disposition: 'PENDING_LOCAL' });
const ready = r => ({ gen: r.generation, seq: r.control_seq, digest: r.commit_digest });
const second = () => metadata(request({ key: 'synthetic_control_key_0002' }));

before(async () => {
  cluster = await startSyntheticCluster(); await install(cluster);
  console.log('PI115_META ' + JSON.stringify({ engine: cluster.engine, ...cluster.settings,
    context_authority: 'admin-bound synthetic fixture, not Auth/session', storage: 'one fresh control-component PG, not an independent recovery domain',
    confirmation: 'trusted caller digest only, no local-commit proof', generation: 'fixed explicit generation; no switch/cancel/recovery API' }));
});
beforeEach(async () => reset(cluster));
after(async () => { if (cluster) await cluster.stop(); });

test('C01 real PG control roles FORCE RLS and one-pending unique index exist', async () => {
  assert.equal(cluster.settings.version, '170011'); assert.equal(cluster.settings.tcp, ''); assert.equal(cluster.settings.fsync, 'on'); assert.equal(cluster.settings.sync, 'on');
  const roles = (await cluster.admin.query("SELECT rolname,rolsuper,rolbypassrls,rolcanlogin,rolcreatedb,rolcreaterole FROM pg_roles WHERE rolname IN ('pi115_executor','pi115_checker') ORDER BY rolname")).rows;
  assert.equal(roles.length, 2); for (const r of roles) for (const k of ['rolsuper','rolbypassrls','rolcanlogin','rolcreatedb','rolcreaterole']) assert.equal(r[k], false);
  const tables = (await cluster.admin.query("SELECT relname,relrowsecurity,relforcerowsecurity FROM pg_class WHERE relnamespace='pi115_core'::regnamespace AND relkind='r' ORDER BY relname")).rows;
  assert.deepEqual(tables.map(r => r.relname), ['attempts','heads']); for (const r of tables) assert(r.relrowsecurity && r.relforcerowsecurity);
  const index = (await cluster.admin.query("SELECT indexdef FROM pg_indexes WHERE schemaname='pi115_core' AND indexname='one_pending_per_owner'")).rows[0].indexdef;
  assert(index.includes('UNIQUE INDEX') && index.includes('(owner_id)') && index.includes("WHERE (state = 'pending'::text)"));
});

test('C02 actual API cannot use control tables roles private functions or the old effect probe', async () => {
  await api(async c => {
    for (const sql of ['SELECT * FROM pi115_core.heads','SELECT * FROM pi115_core.attempts','INSERT INTO pi115_core.heads DEFAULT VALUES',
      'UPDATE pi115_core.heads SET generation=2','DELETE FROM pi115_core.attempts','TRUNCATE pi115_core.attempts','SET ROLE pi115_executor','SET ROLE pi115_checker',
      'SELECT pi115_private.require_probe(NULL,NULL,NULL,NULL,NULL)', 'SELECT * FROM pi114_entry.apply_probe(NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL)']) await expectSql(c, sql, [], '42501');
  });
  const names = (await cluster.admin.query("SELECT proname,prosecdef,proconfig FROM pg_proc WHERE pronamespace='pi115_entry'::regnamespace ORDER BY proname")).rows;
  assert.deepEqual(names.map(r => r.proname), ['confirm_probe','matches_head','reserve_probe']); for (const r of names) { assert.equal(r.prosecdef, true); assert.deepEqual(r.proconfig, ['search_path=pg_catalog']); }
});

test('C03 missing binding and self-reported GUCs cannot reserve confirm or check', async () => {
  const c = await cluster.connect();
  try {
    await c.query('BEGIN'); await c.query("SELECT set_config('alaxee.owner_id',$1,true),set_config('alaxee.actor_id',$2,true)", [F.ownerA,F.actorA]);
    await rejected(c, () => reserve(c)); await rejected(c, () => matches(c));
    await rejected(c, () => confirm(c, { control_seq:'1',reservation_id:F.id(9901) }));
  } finally { await c.query('ROLLBACK'); await c.end(); }
  assert.equal((await state(cluster)).attempts.length, 0);
});

test('C04 explicit empty genesis matches only its exact live generation sequence and digest', async () => {
  assert.equal(await check(), true); assert.equal(await check({ gen:'2' }), false); assert.equal(await check({ seq:'1' }), false); assert.equal(await check({ digest:commitDigest }), false);
  assert.deepEqual((await state(cluster)).heads.map(h => [h.generation,h.last_seq,h.confirmed_seq,h.confirmed_digest]), [['1','0','0',zero],['1','0','0',zero]]);
});

test('C05 reserve creates one durable pending and blocks even the previously matching genesis', async () => {
  const r = await take(); assert.equal(r.disposition, 'RESERVED_LOCAL'); assert.equal(r.generation, '1'); assert.equal(r.control_seq, '1'); assert.equal(r.commit_digest, null);
  assert.match(r.reservation_id, /^[0-9a-f-]{36}$/); assert.equal(await check(), false);
  const s = await state(cluster); assert.equal(s.attempts.length, 1); assert.equal(s.attempts[0].state, 'pending'); assert.equal(s.heads[0].last_seq, '1'); assert.equal(s.heads[0].confirmed_seq, '0');
});

test('C06 same key and full digest retry returns the original pending without another sequence', async () => {
  const first = await take(), r = request(); r.request_id = F.id(9111); pending(await take(metadata(r)), first);
  assert.equal((await state(cluster)).attempts.length, 1); assert.equal((await state(cluster)).heads[0].last_seq, '1');
});

test('C07 same key with another request conflicts while pending without leaking the reservation', async () => {
  await take(); const before = await state(cluster); emptyResult(await take(metadata(request({ payload:'changed' }))), 'IDEMPOTENCY_CONFLICT'); assert.deepEqual(await state(cluster), before);
});

test('C08 another key while pending is BUSY with no reference and cannot skip the unresolved sequence', async () => {
  await take(); const before = await state(cluster); emptyResult(await take(second()), 'BUSY'); assert.deepEqual(await state(cluster), before); assert.equal(await check(), false);
});

test('C09 a different independently authorized Actor is also blocked by this Owners pending', async () => {
  await allowSecondActor(cluster); await take(); const other = { ...contextA,actor_id:F.actorA2 }, fp = metadata(request(), other);
  emptyResult(await take(fp,F.scopeA,generation,other), 'BUSY'); assert.equal((await state(cluster)).attempts.length, 1);
});

test('C10 another Owner has a separate pending slot and control sequence', async () => {
  const a = await take(), fp = metadata(request({ context:contextB }),contextB), b = await take(fp,F.scopeB,generation,contextB);
  assert.equal(b.disposition, 'RESERVED_LOCAL'); assert.equal(b.control_seq, '1'); assert.notEqual(a.reservation_id,b.reservation_id); assert.equal((await state(cluster)).attempts.length,2);
});

test('C11 exact confirmation atomically advances the head and closes the pending slot', async () => {
  const r = await take(), done = await finish(r); assert.deepEqual(done,{...r,disposition:'CONFIRMED_LOCAL',commit_digest:commitDigest});
  assert.equal(await check(ready(done)), true); assert.equal(await check(), false);
  const s = await state(cluster); assert.equal(s.attempts[0].state,'confirmed'); assert.equal(s.heads[0].last_seq,'1'); assert.equal(s.heads[0].confirmed_seq,'1');
});

test('C12 repeated identical confirmation is stable and does not increment a sequence', async () => {
  const r = await take(), done = await finish(r), before = await state(cluster); assert.deepEqual(await finish(r),done); assert.deepEqual(await state(cluster),before);
});

test('C13 a conflicting confirmation digest is an integrity error and never rewrites the head', async () => {
  const r = await take(); await finish(r); const before = await state(cluster);
  await api(c => rejected(c,() => confirm(c,r,{digest:'b'.repeat(64)}),'P0001','PI115_INTEGRITY_ERROR')); assert.deepEqual(await state(cluster),before);
});

test('C14 wrong reservation sequence generation or request binding cannot confirm a pending', async () => {
  const r = await take(), before = await state(cluster);
  await api(async c => {
    for (const options of [{id:F.id(9888)},{seq:'2'},{gen:'2'},{fp:{...metadata(),request_digest:'e'.repeat(64)}},{fp:second()}]) await rejected(c,() => confirm(c,r,options));
  }); assert.deepEqual(await state(cluster),before); assert.equal(await check(),false);
});

test('C15 there is no confirmation without a corresponding durable reservation', async () => {
  await api(c => rejected(c,() => confirm(c,{control_seq:'1',reservation_id:F.id(9889)}))); assert.equal((await state(cluster)).attempts.length,0); assert.equal(await check(),true);
});

test('C16 a second reservation follows confirmation at the next monotonically increasing sequence', async () => {
  const first = await finish(await take()), fp = second(), next = await take(fp); assert.equal(next.control_seq,'2'); assert.equal(await check(ready(first)),false);
  const done = await finish(next,{fp,digest:'b'.repeat(64)}); assert.equal(await check(ready(done)),true); assert.equal(await check(ready(first)),false);
  assert.deepEqual((await state(cluster)).attempts.map(r=>[r.control_seq,r.state]),[['1','confirmed'],['2','confirmed']]);
});

test('C17 a stored old confirmation is not a live publish permit when a later pending exists', async () => {
  const first = await take(), done = await finish(first); await take(second());
  assert.deepEqual(await take(),done); assert.deepEqual(await finish(first),done); // Historical metadata may be queried by its current authorized actor.
  assert.equal(await check(ready(done)),false); assert.equal((await state(cluster)).heads[0].last_seq,'2');
});

test('C18 actual elapsed time cannot auto-clear a committed pending or free its slot', async () => {
  const r = await take(), before = await state(cluster); await delay(80); pending(await take(),r); emptyResult(await take(second()),'BUSY');
  assert.equal(await check(),false); assert.deepEqual(await state(cluster),before);
  const fields = (await cluster.admin.query("SELECT column_name FROM information_schema.columns WHERE table_schema='pi115_core' AND table_name='attempts' ORDER BY ordinal_position")).rows.map(r=>r.column_name);
  assert(!fields.some(k=>/expires|deadline|lease|timeout/.test(k)));
});

test('C19 retired Actor stale epoch and isolated Owner do not gain authority from a pending', async () => {
  await take(); const before = await state(cluster);
  await cluster.admin.query('UPDATE pi14_core.actors SET credential_epoch=2 WHERE actor_id=$1',[F.actorA]); await api(c=>rejected(c,()=>reserve(c)));
  await cluster.admin.query("UPDATE pi14_core.actors SET state='retired' WHERE actor_id=$1",[F.actorA]); await api(c=>rejected(c,()=>matches(c)),{...contextA,credential_epoch:2});
  await cluster.admin.query("UPDATE pi14_core.principals SET state='isolated' WHERE owner_id=$1",[F.ownerA]); await api(c=>rejected(c,()=>reserve(c)));
  assert.deepEqual(await state(cluster),before);
});

test('C20 revoked current Grant blocks reserve confirmation and head checking without clearing pending', async () => {
  const r = await take(), before = await state(cluster); await cluster.admin.query("UPDATE pi14_core.grants SET state='revoked' WHERE grant_id=$1",[F.grantA]);
  await api(async c=>{for(const fn of [()=>reserve(c),()=>confirm(c,r),()=>matches(c)]) await rejected(c,fn,'42501','PI115_FORBIDDEN');});
  assert.deepEqual(await state(cluster),before);
});

test('C21 wrong purpose destination or scope cannot obtain reserve metadata or a head match', async () => {
  for(const context of [{...contextA,purpose:'research'},{...contextA,destination_id:F.cloud},{...contextA,device_id:F.deviceY}])
    await api(async c=>{await rejected(c,()=>reserve(c),'42501','PI115_FORBIDDEN');await rejected(c,()=>matches(c),'42501','PI115_FORBIDDEN');},context);
  assert.equal((await state(cluster)).attempts.length,0);
});

test('C22 fixture Owner Actor parameters cannot borrow another principals authority', async () => {
  await api(async c=>{for(const patch of [{owner_id:F.ownerB},{actor_id:F.actorA2},{actor_id:F.actorB}]) await rejected(c,()=>reserve(c,{...metadata(),...patch}));});
  assert.equal((await state(cluster)).attempts.length,0);
});

test('C23 old reservations cannot borrow a newly allowed different scope', async () => {
  const r = await take(); await cluster.admin.query("INSERT INTO pi14_core.grants SELECT owner_id,$1,actor_id,$2,effect,state,actions,domains,kinds,sensitivities,purpose,destination_id,valid_from,valid_until FROM pi14_core.grants WHERE grant_id=$3",[F.other,F.scopeBeta,F.grantA]);
  const beta={...contextA,project_id:F.beta};
  await api(async c=>{await rejected(c,()=>reserve(c,metadata(),F.scopeBeta),'42501','PI115_FORBIDDEN');await rejected(c,()=>confirm(c,r,{scope:F.scopeBeta}));},beta);
  assert.equal((await state(cluster)).attempts[0].state,'pending');
});

test('C24 operation and Actor namespaces remain independent after the previous confirmation', async () => {
  const first = await take(); await finish(first); const fp = metadata(request({operation:'knowledge.revise'})), next = await take(fp); assert.equal(next.control_seq,'2'); await finish(next,{fp});
  await allowSecondActor(cluster); const other={...contextA,actor_id:F.actorA2}, otherFp=metadata(request(),other), third=await take(otherFp,F.scopeA,generation,other);
  assert.equal(third.disposition,'RESERVED_LOCAL'); assert.equal(third.control_seq,'3'); assert.notEqual(third.reservation_id,first.reservation_id);
});

test('C25 real same-key reservation competitors wait and resume on the same persistent attempt', async () => {
  const a=await open(cluster),b=await open(cluster);let work;
  try{const first=await reserve(a.client);assert.equal((await state(cluster)).attempts.length,0);work=settled(reserve(b.client));await blocked(cluster,b.pid,a.pid);
    await a.client.query('COMMIT');pending(noError(await work),first);await b.client.query('COMMIT');assert.equal((await state(cluster)).attempts.length,1);
  }finally{await closePair(a.client,b.client,work);}
});

test('C26 actual different-key competitors cannot create a second pending after lock release', async () => {
  const a=await open(cluster),b=await open(cluster);let work;
  try{await reserve(a.client);work=settled(reserve(b.client,second()));await blocked(cluster,b.pid,a.pid);await a.client.query('COMMIT');
    emptyResult(noError(await work),'BUSY');await b.client.query('COMMIT');assert.equal((await state(cluster)).attempts.length,1);
  }finally{await closePair(a.client,b.client,work);}
});

test('C27 rollback before reservation COMMIT leaves no pending or consumed sequence', async () => {
  const a=await open(cluster),b=await open(cluster);let work;
  try{const lost=await reserve(a.client);work=settled(reserve(b.client));await blocked(cluster,b.pid,a.pid);await a.client.query('ROLLBACK');const next=noError(await work);
    assert.equal(next.disposition,'RESERVED_LOCAL');assert.equal(next.control_seq,'1');assert.notEqual(next.reservation_id,lost.reservation_id);await b.client.query('COMMIT');
  }finally{await closePair(a.client,b.client,work);}
});

test('C28 concurrent identical confirmation waits then returns the one committed digest', async () => {
  const r=await take(),a=await open(cluster),b=await open(cluster);let work;
  try{const done=await confirm(a.client,r);work=settled(confirm(b.client,r));await blocked(cluster,b.pid,a.pid);await a.client.query('COMMIT');
    assert.deepEqual(noError(await work),done);await b.client.query('COMMIT');assert.equal(await check(ready(done)),true);
  }finally{await closePair(a.client,b.client,work);}
});

test('C29 a concurrent conflicting confirmation is not accepted after the first commit', async () => {
  const r=await take(),a=await open(cluster),b=await open(cluster);let work;
  try{const done=await confirm(a.client,r);work=settled(confirm(b.client,r,{digest:'b'.repeat(64)}));await blocked(cluster,b.pid,a.pid);await a.client.query('COMMIT');
    sqlError(await work,'P0001','PI115_INTEGRITY_ERROR');await b.client.query('ROLLBACK');assert.equal(await check(ready(done)),true);
  }finally{await closePair(a.client,b.client,work);}
});

test('C30 confirmation rollback preserves durable pending rather than reporting a confirmed head', async () => {
  const r=await take(),before=await state(cluster),{client:c}=await open(cluster);
  try{assert.equal((await confirm(c,r)).disposition,'CONFIRMED_LOCAL');await c.query('ROLLBACK');}finally{await c.end();}
  assert.deepEqual(await state(cluster),before);assert.equal(await check(),false);pending(await take(),r);
});

test('C31 real control-head statement faults atomically undo reserve and confirmation changes', async () => {
  await withFault(cluster,async()=>{await api(c=>rejected(c,()=>reserve(c),'P0001','PI115_SYNTHETIC_FAULT'));});assert.equal((await state(cluster)).attempts.length,0);
  const r=await take(),before=await state(cluster);await withFault(cluster,async()=>{await api(c=>rejected(c,()=>confirm(c,r),'P0001','PI115_SYNTHETIC_FAULT'));});assert.deepEqual(await state(cluster),before);
});

test('C32 targeted backend termination before confirm COMMIT preserves the earlier pending', async () => {
  const r=await take(),before=await state(cluster),a=await open(cluster),b=await open(cluster);let work;
  try{await confirm(a.client,r);work=settled(reserve(b.client));await blocked(cluster,b.pid,a.pid);
    assert.equal((await cluster.admin.query('SELECT pg_terminate_backend($1) AS terminated',[a.pid])).rows[0].terminated,true);
    pending(noError(await work),r);await b.client.query('COMMIT');assert.deepEqual(await state(cluster),before);assert.equal(await check(),false);
  }finally{await closePair(a.client,b.client,work);}
});

test('C33 FORCE RLS independently hides another Owner and Actor from the nonowner executor', async () => {
  const first=await take();await finish(first);await allowSecondActor(cluster);const other={...contextA,actor_id:F.actorA2};await take(metadata(request(),other),F.scopeA,generation,other);
  await take(metadata(request({context:contextB}),contextB),F.scopeB,generation,contextB);
  await withAdmin(cluster,contextA,async c=>{await c.query('SET LOCAL ROLE pi115_executor');
    assert.deepEqual((await c.query('SELECT reservation_id FROM pi115_core.attempts')).rows,[{reservation_id:first.reservation_id}]);
    assert.deepEqual((await c.query('SELECT owner_id FROM pi115_core.heads')).rows,[{owner_id:F.ownerA}]);
    await expectSql(c,'DELETE FROM pi115_core.attempts',[],'42501');await expectSql(c,'UPDATE pi115_core.heads SET generation=2',[],'42501');
    await expectSql(c,'UPDATE pi14_core.principals SET data_epoch=data_epoch+1',[],'42501');
  });
});

test('C34 real uniqueness checks FKs and state checks reject duplicate or contradictory attempts', async () => {
  await take();await withAdmin(cluster,contextA,async c=>{
    await expectSql(c,'INSERT INTO pi115_core.attempts SELECT * FROM pi115_core.attempts',[],'23505');
    await expectSql(c,"INSERT INTO pi115_core.attempts SELECT owner_id,actor_id,operation,fingerprint_contract,api_version,key_version,repeat('e',64),request_digest,scope_id,generation,2,gen_random_uuid(),state,commit_digest FROM pi115_core.attempts",[],'23505');
    await expectSql(c,"UPDATE pi115_core.attempts SET state='confirmed'",[],'23514');await expectSql(c,"UPDATE pi115_core.attempts SET commit_digest=repeat('a',64)",[],'23514');
    await expectSql(c,'UPDATE pi115_core.attempts SET actor_id=$1',[F.actorB],'23503');await expectSql(c,'UPDATE pi115_core.attempts SET scope_id=$1',[F.scopeB],'23503');
  });
});

test('C35 deferred mirror constraints reject a skipped head orphaned sequence or changed generation', async () => {
  await take();const before=await state(cluster);await withAdmin(cluster,contextA,async c=>{
    for(const sql of ['UPDATE pi115_core.heads SET last_seq=2,confirmed_seq=1', 'UPDATE pi115_core.attempts SET control_seq=2',
      'UPDATE pi115_core.attempts SET generation=2','DELETE FROM pi115_core.attempts'])await rejected(c,async()=>{await c.query(sql+' WHERE owner_id=$1',[F.ownerA]);await c.query('SET CONSTRAINTS ALL IMMEDIATE');},'23514','PI115_HEAD_MIRROR_INVALID');
  });assert.deepEqual(await state(cluster),before);
});

test('C36 deferred confirmation digest mirror rejects a mismatched head at actual COMMIT', async () => {
  const r=await take(),before=await state(cluster),c=await cluster.connect('pi14_admin');
  try{await c.query('BEGIN');await bind(cluster.admin,c,contextA,{begin:false});await confirm(c,r);await c.query("UPDATE pi115_core.heads SET confirmed_digest=repeat('b',64) WHERE owner_id=$1",[F.ownerA]);
    sqlError(await settled(c.query('COMMIT')),'23514','PI115_HEAD_MIRROR_INVALID');
  }finally{await c.query('ROLLBACK');await c.end();}assert.deepEqual(await state(cluster),before);assert.equal(await check(),false);
});

test('C37 malformed fingerprints confirmation digests and generation bounds do not change state', async () => {
  await api(async c=>{
    for(const patch of [{api_version:'0.2'},{fingerprint_contract:'unknown:1'},{key_digest:'bad'},{request_digest:null}])await rejected(c,()=>reserve(c,{...metadata(),...patch}),'22023','PI115_INVALID_METADATA');
    await rejected(c,()=>reserve(c,{...metadata(),key_version:'synthetic-v2'}));
    for(const g of [null,'0','9007199254740992'])await rejected(c,()=>reserve(c,metadata(),F.scopeA,g),'22023','PI115_INVALID_METADATA');
  });const r=await take(),before=await state(cluster);await api(async c=>{for(const options of [{digest:'bad'},{digest:null},{seq:null},{id:null}])await rejected(c,()=>confirm(c,r,options),'22023','PI115_INVALID_METADATA');});assert.deepEqual(await state(cluster),before);
});

test('C38 unsupported snapshot isolation and wrong generation cannot invent a reservation', async () => {
  await api(c=>rejected(c,()=>reserve(c,metadata(),F.scopeA,'2')));
  const c=await cluster.connect();try{await c.query('BEGIN ISOLATION LEVEL REPEATABLE READ');await bind(cluster.admin,c,contextA,{begin:false});await rejected(c,()=>reserve(c));}finally{await c.query('ROLLBACK');await c.end();}
  assert.equal((await state(cluster)).attempts.length,0);assert.equal(await check(),true);
});

test('C39 control storage has no bodies raw keys correlation IDs or knowledge effects', async () => {
  const knowledge=await snapshot(cluster),r=request({payload:'SYNTHETIC_CONTROL_BODY_NEVER_STORED'}),fp=metadata(r),a=await take(fp);await finish(a,{fp});const values=JSON.stringify(await state(cluster));
  for(const needle of [r.idempotency_key,r.request_id,r.body.record.title,r.body.record.payload,'Bearer '])assert(!values.includes(needle));
  assert.deepEqual(await snapshot(cluster),knowledge);assert.equal((await cluster.admin.query('SELECT count(*)::integer AS n FROM pi114_core.effects')).rows[0].n,0);
});

test('C40 any shaped caller commit digest can confirm so this is not distributed commit or currentness proof', async () => {
  const r=await take(),before=await snapshot(cluster),done=await finish(r,{digest:'f'.repeat(64)});
  assert.equal(await check(ready(done)),true);assert.deepEqual(await snapshot(cluster),before);
  assert.equal((await cluster.admin.query('SELECT count(*)::integer AS n FROM pi114_core.effects')).rows[0].n,0);
  assert(!Object.hasOwn(done,'authorization_granted')&&!Object.hasOwn(done,'policy_version')&&!Object.hasOwn(done,'status'));
});

test('C41 controlled loss of the whole synthetic control history demonstrates the missing external recovery anchor', async () => {
  const done=await finish(await take()); assert.equal(await check(ready(done)),true);
  // Deliberate admin reset of ONLY this disposable synthetic component, NOT a backup/restore implementation.
  await cluster.admin.query('TRUNCATE pi115_core.attempts,pi115_core.heads');
  for(const context of [contextA,contextB]) await withAdmin(cluster,context,c=>c.query('INSERT INTO pi115_core.heads VALUES ($1,$2,0,0,$3)',[context.owner_id,generation,zero]));
  assert.equal(await check(ready(done)),false); assert.equal(await check(),true);
  assert.equal((await take()).disposition,'RESERVED_LOCAL'); // Missing anti-rollback facility, NOT safe replay after recovery.
});

test('C42 a cooperating policy writer holding the Owner lock can revoke before reservation proceeds', async () => {
  const locker=await cluster.connect('pi14_admin'),b=await open(cluster);let work;
  try{await locker.query('BEGIN');const pid=(await locker.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;
    await locker.query('SELECT 1 FROM pi14_core.principals WHERE owner_id=$1 FOR UPDATE',[F.ownerA]);
    await locker.query("UPDATE pi14_core.grants SET state='revoked' WHERE grant_id=$1",[F.grantA]);
    work=settled(reserve(b.client));await blocked(cluster,b.pid,pid);await locker.query('COMMIT');sqlError(await work,'42501','PI115_FORBIDDEN');
    await b.client.query('ROLLBACK');assert.equal((await state(cluster)).attempts.length,0);
  }finally{await closePair(locker,b.client,work);}
});
