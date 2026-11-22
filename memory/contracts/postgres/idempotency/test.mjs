import test, { before, beforeEach, after } from 'node:test';
import assert from 'node:assert/strict';
import { createSecretKey } from 'node:crypto';
import { startSyntheticCluster } from '../cluster.mjs';
import { createWriteFingerprinter } from '../../memory-api/idempotency/fingerprint.mjs';
import { bytes } from '../../memory-api/raw-json/fixtures.mjs';
import { F, contextA, contextB, install, reset, bind, withContext, withAdmin, expectSql, expectSqlAction, snapshot,
  keyVersion, deadline, past, request, metadata, apply, counts, stored, allowSecondActor, open, settled, noError, sqlError,
  blocked, startedBefore, pastDatabaseTime, closePair, withFault } from './fixtures.mjs';

let cluster;
const api = (fn, context = contextA) => withContext(cluster, context, fn);
const call = (fp = metadata(), scope = F.scopeA, until = deadline, context = contextA) => api(c => apply(c, fp, scope, until), context);
const empty = async () => assert.deepEqual(await counts(cluster), { effects: 0, keys: 0 });
const rejected = (c, fp, code, message, scope = F.scopeA, until = deadline) => expectSqlAction(c, () => apply(c, fp, scope, until), code, message);
const unavailable = (c, fp = metadata()) => rejected(c, fp, 'P0001', 'PI114_UNAVAILABLE');
const forbidden = (c, fp = metadata(), scope = F.scopeA) => rejected(c, fp, '42501', 'PI114_FORBIDDEN', scope);
const same = (row, first) => assert.deepEqual(row, { ...first, disposition: 'SAME_LOCAL' });
const noReceipt = (row, code) => assert.deepEqual(row, { disposition: code, effect_id: null, effect_version: null });
const grantBeta = async () => cluster.admin.query("INSERT INTO pi14_core.grants SELECT owner_id,$1,actor_id,$2,effect,state,actions,domains,kinds,sensitivities,purpose,destination_id,valid_from,valid_until FROM pi14_core.grants WHERE grant_id=$3", [F.other, F.scopeBeta, F.grantA]);

before(async () => {
  cluster = await startSyntheticCluster(); await install(cluster);
  console.log('PI114_META ' + JSON.stringify({ engine: cluster.engine, ...cluster.settings,
    context_authority: 'admin-bound synthetic backend/transaction/login only; not Auth/session',
    effect: 'non-content transaction probe; not a Memory API mutation', key_policy: 'one explicit version; no rotation continuity' }));
});
beforeEach(async () => reset(cluster));
after(async () => { if (cluster) await cluster.stop(); });

test('L01 real engine roles FORCE RLS and complete unique key are present', async () => {
  assert.equal(cluster.settings.version, '170011'); assert.equal(cluster.settings.tcp, '');
  assert.equal(cluster.settings.fsync, 'on'); assert.equal(cluster.settings.sync, 'on');
  const role = (await cluster.admin.query("SELECT rolsuper,rolbypassrls,rolcanlogin,rolcreatedb,rolcreaterole FROM pg_roles WHERE rolname='pi114_executor'")).rows;
  assert.deepEqual(role, [{ rolsuper: false, rolbypassrls: false, rolcanlogin: false, rolcreatedb: false, rolcreaterole: false }]);
  const tables = (await cluster.admin.query("SELECT relname,relrowsecurity,relforcerowsecurity FROM pg_class WHERE relnamespace='pi114_core'::regnamespace AND relkind='r' ORDER BY relname")).rows;
  assert.deepEqual(tables.map(r => r.relname), ['effects', 'key_policy', 'used_keys']); for (const r of tables) assert(r.relrowsecurity && r.relforcerowsecurity);
  const pk = (await cluster.admin.query("SELECT pg_get_constraintdef(oid) AS definition FROM pg_constraint WHERE conrelid='pi114_core.used_keys'::regclass AND contype='p'")).rows;
  assert.deepEqual(pk, [{ definition: 'PRIMARY KEY (owner_id, actor_id, operation, key_digest)' }]);
});

test('L02 actual API login cannot bypass entry through tables roles or old writes', async () => {
  await api(async c => {
    assert.equal((await c.query('SELECT session_user AS login')).rows[0].login, 'pi14_api');
    for (const sql of ['SELECT * FROM pi114_core.used_keys', 'SELECT * FROM pi114_core.effects', 'SELECT * FROM pi114_core.key_policy',
      'INSERT INTO pi114_core.used_keys DEFAULT VALUES', 'UPDATE pi114_core.used_keys SET receipt_deadline=now()', 'DELETE FROM pi114_core.used_keys',
      'TRUNCATE pi114_core.used_keys', 'SET ROLE pi114_executor', 'SELECT pi114_private.probe_allowed(NULL,NULL,NULL)',
      "SELECT * FROM pi14_entry.propose('engineering','fact','synthetic','{}',NULL)",
      "SELECT * FROM pi14_entry.revise(NULL,1,'engineering','fact','synthetic','{}',NULL)", 'CREATE TABLE public.forbidden_probe (n integer)']) await expectSql(c, sql, [], '42501');
  });
  const entry = (await cluster.admin.query("SELECT prosecdef,proconfig FROM pg_proc WHERE oid='pi114_entry.apply_probe(uuid,uuid,text,text,text,text,text,text,uuid,timestamptz)'::regprocedure")).rows[0];
  assert.equal(entry.prosecdef, true); assert.deepEqual(entry.proconfig, ['search_path=pg_catalog']);
  await empty();
});

test('L03 missing context and forged custom GUCs never establish authority', async () => {
  const c = await cluster.connect();
  try {
    await c.query('BEGIN'); await c.query("SELECT set_config('alaxee.owner_id',$1,true),set_config('alaxee.actor_id',$2,true)", [F.ownerA, F.actorA]);
    await unavailable(c);
  } finally { await c.query('ROLLBACK'); await c.end(); }
  await empty();
});

test('L04 a returned local probe is invisible outside until actual caller COMMIT', async () => {
  const { client: c } = await open(cluster);
  try {
    const first = await apply(c); assert.equal(first.disposition, 'NEW_LOCAL'); assert.equal(first.effect_version, '1'); assert.match(first.effect_id, /^[0-9a-f-]{36}$/);
    await empty(); same(await apply(c), first); await empty();
    assert.equal((await c.query('COMMIT')).command, 'COMMIT');
    assert.deepEqual(await counts(cluster), { effects: 1, keys: 1 }); same(await call(), first);
  } finally { await c.query('ROLLBACK'); await c.end(); }
});

test('L05 reordered raw members and a new correlation ID replay the same local effect', async () => {
  const r = request(), first = await call(metadata(r)); r.request_id = F.id(9090);
  const reversed = v => Array.isArray(v) ? v.map(reversed) : v && typeof v === 'object' ? Object.fromEntries(Object.entries(v).reverse().map(([k, x]) => [k, reversed(x)])) : v;
  const api113 = createWriteFingerprinter({ key_version: keyVersion, hmac_key: createSecretKey(Buffer.alloc(32, 0x58)) });
  const result = api113.fingerprint(bytes(' \n' + JSON.stringify(reversed(r), null, 2) + '\t'), { owner_id: F.ownerA, actor_id: F.actorA });
  assert.equal(result.valid, true); same(await call(result.fingerprint), first);
  assert.deepEqual(await counts(cluster), { effects: 1, keys: 1 });
});

test('L06 same selector with a different full request is conflict without a result reference', async () => {
  await call(); const before = await stored(cluster);
  noReceipt(await call(metadata(request({ payload: { sample: 'different' } }))), 'IDEMPOTENCY_CONFLICT');
  assert.deepEqual(await stored(cluster), before); assert.deepEqual(await counts(cluster), { effects: 1, keys: 1 });
});

test('L07 distinct raw keys create distinct transaction effects even for the same request', async () => {
  const first = await call(), second = await call(metadata(request({ key: 'synthetic_ledger_key_0002' })));
  assert.equal(second.disposition, 'NEW_LOCAL'); assert.notEqual(second.effect_id, first.effect_id);
  assert.deepEqual(await counts(cluster), { effects: 2, keys: 2 });
});

test('L08 operation is an independent used-key namespace not a global hash lookup', async () => {
  const a = metadata(), b = metadata(request({ operation: 'knowledge.revise' })); assert.equal(a.key_digest, b.key_digest);
  const first = await call(a), second = await call(b); assert.equal(second.disposition, 'NEW_LOCAL'); assert.notEqual(first.effect_id, second.effect_id);
  same(await call(b), second); assert.deepEqual(await counts(cluster), { effects: 2, keys: 2 });
});

test('L09 same Owner different independently allowed Actors never borrow receipts', async () => {
  await allowSecondActor(cluster); const other = { ...contextA, actor_id: F.actorA2 };
  const first = await call(), fp = metadata(request(), other); assert.equal(fp.key_digest, metadata().key_digest);
  const second = await call(fp, F.scopeA, deadline, other); assert.equal(second.disposition, 'NEW_LOCAL'); assert.notEqual(first.effect_id, second.effect_id);
  same(await call(fp, F.scopeA, deadline, other), second); assert.deepEqual(await counts(cluster), { effects: 2, keys: 2 });
});

test('L10 different Owners with the same key are separate registered namespaces', async () => {
  const first = await call(), r = request({ context: contextB }), fp = metadata(r, contextB);
  assert.equal(fp.key_digest, metadata().key_digest);
  const second = await call(fp, F.scopeB, deadline, contextB); assert.equal(second.disposition, 'NEW_LOCAL'); assert.notEqual(first.effect_id, second.effect_id);
  same(await call(fp, F.scopeB, deadline, contextB), second); assert.deepEqual(await counts(cluster), { effects: 2, keys: 2 });
});

test('L11 supplied Owner and Actor must exactly match independent fixture binding', async () => {
  await api(async c => {
    for (const patch of [{ owner_id: F.ownerB }, { actor_id: F.actorA2 }, { actor_id: F.actorB }]) await unavailable(c, { ...metadata(), ...patch });
  }); await empty();
});

test('L12 retired Actor isolated Owner and stale epoch reject new local effects', async () => {
  await cluster.admin.query("UPDATE pi14_core.actors SET state='retired' WHERE actor_id=$1", [F.actorA]); await api(c => unavailable(c));
  await cluster.admin.query("UPDATE pi14_core.actors SET state='active',credential_epoch=2 WHERE actor_id=$1", [F.actorA]); await api(c => unavailable(c));
  await cluster.admin.query("UPDATE pi14_core.principals SET state='isolated' WHERE owner_id=$1", [F.ownerA]);
  await api(c => unavailable(c), { ...contextA, credential_epoch: 2 }); await empty();
});

test('L13 current purpose destination scope and context registration precede insertion', async () => {
  for (const context of [{ ...contextA, purpose: 'research' }, { ...contextA, destination_id: F.cloud },
    { ...contextA, device_id: F.deviceY }, { ...contextA, project_id: F.beta }]) await api(c => forbidden(c), context);
  await cluster.admin.query("UPDATE pi14_core.contexts SET state='retired' WHERE context_id=$1", [F.deviceX]); await api(c => forbidden(c)); await empty();
});

test('L14 revoked Grant blocks same different and expired-key replay before any key result', async () => {
  await call(); await cluster.admin.query("UPDATE pi114_core.used_keys SET receipt_deadline=$1", [past]); const before = await stored(cluster);
  await cluster.admin.query("UPDATE pi14_core.grants SET state='revoked' WHERE grant_id=$1", [F.grantA]);
  await api(async c => { await forbidden(c); await forbidden(c, metadata(request({ payload: 'different' }))); });
  assert.deepEqual(await stored(cluster), before); assert.deepEqual(await counts(cluster), { effects: 1, keys: 1 });
});

test('L15 used keys do not preserve authority after Actor epoch or Owner state changes', async () => {
  await call(); const before = await stored(cluster);
  await cluster.admin.query('UPDATE pi14_core.actors SET credential_epoch=2 WHERE actor_id=$1', [F.actorA]); await api(c => unavailable(c));
  await cluster.admin.query("UPDATE pi14_core.actors SET state='retired' WHERE actor_id=$1", [F.actorA]); await api(c => unavailable(c), { ...contextA, credential_epoch: 2 });
  await cluster.admin.query("UPDATE pi14_core.principals SET state='isolated' WHERE owner_id=$1", [F.ownerA]); await api(c => unavailable(c));
  assert.deepEqual(await stored(cluster), before);
});

test('L16 an applicable explicit deny wins and a nonmatching deny never grants access', async () => {
  await cluster.admin.query("INSERT INTO pi14_core.grants SELECT owner_id,$1,actor_id,scope_id,'deny',state,actions,domains,kinds,sensitivities,purpose,destination_id,valid_from,valid_until FROM pi14_core.grants WHERE grant_id=$2", [F.extra, F.grantA]);
  await api(c => forbidden(c)); await empty();
  await cluster.admin.query("UPDATE pi14_core.grants SET purpose='research' WHERE grant_id=$1", [F.extra]); assert.equal((await call()).disposition, 'NEW_LOCAL');
  await api(c => forbidden(c), { ...contextA, purpose: 'research' });
});

test('L17 a new key requires an explicit finite future receipt deadline', async () => {
  await api(async c => {
    for (const until of [null, 'infinity', '-infinity', past]) await rejected(c, metadata(), '22023', 'PI114_INVALID_FINGERPRINT', F.scopeA, until);
  }); await empty();
});

test('L18 retries cannot extend shorten or replace the original receipt deadline', async () => {
  const first = await call(), before = await stored(cluster);
  same(await call(metadata(), F.scopeA, past), first); same(await call(metadata(), F.scopeA, '3000-01-01T00:00:00.000Z'), first);
  assert.deepEqual(await stored(cluster), before); assert.deepEqual(await counts(cluster), { effects: 1, keys: 1 });
});

test('L19 an expired receipt retains the used key and cannot be made fresh by a new deadline', async () => {
  await call(); await cluster.admin.query('UPDATE pi114_core.used_keys SET receipt_deadline=$1', [past]); const before = await stored(cluster);
  noReceipt(await call(), 'IDEMPOTENCY_EXPIRED'); noReceipt(await call(), 'IDEMPOTENCY_EXPIRED');
  assert.deepEqual(await stored(cluster), before); assert.deepEqual(await counts(cluster), { effects: 1, keys: 1 });
});

test('L20 an expired key with a different digest still conflicts and exposes no reference', async () => {
  await call(); await cluster.admin.query('UPDATE pi114_core.used_keys SET receipt_deadline=$1', [past]); const before = await stored(cluster);
  noReceipt(await call(metadata(request({ payload: ['changed'] }))), 'IDEMPOTENCY_CONFLICT');
  assert.deepEqual(await stored(cluster), before); assert.deepEqual(await counts(cluster), { effects: 1, keys: 1 });
});

test('L21 actual same-key competitors wait then observe one committed effect', async () => {
  const a = await open(cluster), b = await open(cluster); let pending;
  try {
    const first = await apply(a.client); pending = settled(apply(b.client)); await blocked(cluster, b.pid, a.pid); await empty();
    await a.client.query('COMMIT'); same(noError(await pending), first); await b.client.query('COMMIT');
    assert.deepEqual(await counts(cluster), { effects: 1, keys: 1 });
  } finally { await closePair(a.client, b.client, pending); }
});

test('L22 actual competing different request waits then conflicts without a second effect', async () => {
  const a = await open(cluster), b = await open(cluster); let pending;
  try {
    await apply(a.client); pending = settled(apply(b.client, metadata(request({ payload: 'competing-body' })))); await blocked(cluster, b.pid, a.pid);
    await a.client.query('COMMIT'); noReceipt(noError(await pending), 'IDEMPOTENCY_CONFLICT'); await b.client.query('COMMIT');
    assert.deepEqual(await counts(cluster), { effects: 1, keys: 1 });
  } finally { await closePair(a.client, b.client, pending); }
});

test('L23 rollback of the first competitor permits a genuinely new second transaction', async () => {
  const a = await open(cluster), b = await open(cluster); let pending;
  try {
    const abandoned = await apply(a.client); pending = settled(apply(b.client)); await blocked(cluster, b.pid, a.pid); await empty();
    await a.client.query('ROLLBACK'); const next = noError(await pending); assert.equal(next.disposition, 'NEW_LOCAL'); assert.notEqual(next.effect_id, abandoned.effect_id);
    await b.client.query('COMMIT'); same(await call(), next); assert.deepEqual(await counts(cluster), { effects: 1, keys: 1 });
  } finally { await closePair(a.client, b.client, pending); }
});

test('L24 different keys of one Owner still use the documented Owner-first lock', async () => {
  const a = await open(cluster), b = await open(cluster); let pending;
  try {
    const first = await apply(a.client); pending = settled(apply(b.client, metadata(request({ key: 'synthetic_independent_key' }))));
    await blocked(cluster, b.pid, a.pid); await empty(); await a.client.query('COMMIT');
    const next = noError(await pending); assert.equal(next.disposition, 'NEW_LOCAL'); assert.notEqual(first.effect_id, next.effect_id); await b.client.query('COMMIT');
    assert.deepEqual(await counts(cluster), { effects: 2, keys: 2 });
  } finally { await closePair(a.client, b.client, pending); }
});

test('L25 a different Owner can commit while the first Owner transaction remains open', async () => {
  const a = await open(cluster), b = await open(cluster, contextB);
  try {
    await apply(a.client); await b.client.query("SET LOCAL lock_timeout='700ms'");
    const second = await apply(b.client, metadata(request({ context: contextB }), contextB), F.scopeB); assert.equal(second.disposition, 'NEW_LOCAL');
    await b.client.query('COMMIT'); assert.deepEqual(await counts(cluster), { effects: 1, keys: 1 }); await a.client.query('ROLLBACK');
    assert.deepEqual((await stored(cluster)).map(r => r.owner_id), [F.ownerB]);
  } finally { await closePair(a.client, b.client); }
});

test('L26 ordinary caller rollback leaves neither a used key nor a synthetic effect', async () => {
  const { client: c } = await open(cluster); let discarded;
  try { discarded = await apply(c); await c.query('ROLLBACK'); } finally { await c.end(); }
  await empty(); const next = await call(); assert.equal(next.disposition, 'NEW_LOCAL'); assert.notEqual(next.effect_id, discarded.effect_id);
});

test('L27 an actual INSERT trigger fault rolls back an effect created earlier in the statement', async () => {
  await withFault(cluster, {}, async () => {
    await api(c => rejected(c, metadata(), 'P0001', 'PI114_SYNTHETIC_FAULT')); await empty();
  }); assert.equal((await call()).disposition, 'NEW_LOCAL'); assert.deepEqual(await counts(cluster), { effects: 1, keys: 1 });
});

test('L28 a deferred COMMIT fault invalidates the earlier NEW_LOCAL result atomically', async () => {
  await withFault(cluster, { deferred: true }, async () => {
    const { client: c } = await open(cluster);
    try {
      assert.equal((await apply(c)).disposition, 'NEW_LOCAL'); await empty();
      sqlError(await settled(c.query('COMMIT')), 'P0001', 'PI114_SYNTHETIC_FAULT'); await empty();
    } finally { await c.query('ROLLBACK'); await c.end(); }
  }); assert.equal((await call()).disposition, 'NEW_LOCAL');
});

test('L29 closing a connection before COMMIT releases its uncommitted probe and key', async () => {
  const a = await open(cluster), b = await open(cluster); let pending;
  try {
    const abandoned = await apply(a.client); pending = settled(apply(b.client)); await blocked(cluster, b.pid, a.pid);
    await a.client.end(); const next = noError(await pending); assert.equal(next.disposition, 'NEW_LOCAL'); assert.notEqual(next.effect_id, abandoned.effect_id);
    await b.client.query('COMMIT'); assert.deepEqual(await counts(cluster), { effects: 1, keys: 1 });
  } finally { await closePair(a.client, b.client, pending); }
});

test('L30 targeted termination of a real backend rolls back the blocker before the waiter proceeds', async () => {
  const a = await open(cluster), b = await open(cluster); let pending;
  try {
    const abandoned = await apply(a.client); pending = settled(apply(b.client)); await blocked(cluster, b.pid, a.pid);
    assert.equal((await cluster.admin.query('SELECT pg_terminate_backend($1) AS terminated', [a.pid])).rows[0].terminated, true);
    const next = noError(await pending); assert.equal(next.disposition, 'NEW_LOCAL'); assert.notEqual(next.effect_id, abandoned.effect_id);
    await b.client.query('COMMIT'); same(await call(), next); assert.deepEqual(await counts(cluster), { effects: 1, keys: 1 });
  } finally { await closePair(a.client, b.client, pending); }
});

test('L31 a real lock timeout does not invent a receipt or release the other transaction', async () => {
  const a = await open(cluster), b = await open(cluster);
  try {
    await apply(a.client); await b.client.query("SET LOCAL lock_timeout='100ms'");
    sqlError(await settled(apply(b.client)), '55P03'); await b.client.query('ROLLBACK'); await empty();
    await a.client.query('ROLLBACK'); await bind(cluster.admin, b.client, contextA);
    assert.equal((await apply(b.client)).disposition, 'NEW_LOCAL'); await b.client.query('COMMIT'); assert.deepEqual(await counts(cluster), { effects: 1, keys: 1 });
  } finally { await closePair(a.client, b.client); }
});

test('L32 FORCE RLS independently confines the nonowner executor to one Owner and Actor', async () => {
  const first = await call(); await allowSecondActor(cluster); const other = { ...contextA, actor_id: F.actorA2 };
  await call(metadata(request(), other), F.scopeA, deadline, other); await call(metadata(request({ context: contextB }), contextB), F.scopeB, deadline, contextB);
  await withAdmin(cluster, contextA, async c => {
    await c.query('SET LOCAL ROLE pi114_executor');
    assert.deepEqual((await c.query('SELECT effect_id FROM pi114_core.effects')).rows, [{ effect_id: first.effect_id }]);
    assert.deepEqual((await c.query('SELECT effect_id FROM pi114_core.used_keys')).rows, [{ effect_id: first.effect_id }]);
    await expectSql(c, 'UPDATE pi114_core.used_keys SET receipt_deadline=$1', [past], '42501');
    await expectSql(c, 'UPDATE pi14_core.principals SET data_epoch=data_epoch+1', [], '42501');
    await expectSql(c, "INSERT INTO pi114_core.effects VALUES ($1,$2,'knowledge.propose',$3,$4,1)", [F.ownerB, F.actorB, F.scopeB, F.id(8800)], '42501');
  });
});

test('L33 actual primary checks and complete effect-reference FKs reject invalid rows', async () => {
  await call(); const before = await stored(cluster);
  await withAdmin(cluster, contextA, async c => {
    await expectSql(c, 'INSERT INTO pi114_core.used_keys SELECT * FROM pi114_core.used_keys', [], '23505');
    await expectSql(c, 'UPDATE pi114_core.used_keys SET effect_id=$1', [F.id(9998)], '23503');
    await expectSql(c, 'UPDATE pi114_core.used_keys SET actor_id=$1', [F.actorA2], '23503');
    await expectSql(c, 'UPDATE pi114_core.used_keys SET scope_id=$1', [F.scopeBeta], '23503');
    await expectSql(c, "UPDATE pi114_core.used_keys SET operation='knowledge.revise'", [], '23503');
    for (const sql of ["UPDATE pi114_core.used_keys SET key_digest='bad'", "UPDATE pi114_core.used_keys SET request_digest='bad'",
      "UPDATE pi114_core.used_keys SET receipt_deadline='infinity'", 'UPDATE pi114_core.used_keys SET effect_version=2']) await expectSql(c, sql, [], '23514');
    await expectSql(c, 'DELETE FROM pi114_core.effects', [], '23503');
  }); assert.deepEqual(await stored(cluster), before);
});

test('L34 unknown key versions fail closed and the single selected version cannot be relabelled', async () => {
  await api(c => unavailable(c, { ...metadata(), key_version: 'synthetic-v2' })); await empty();
  await call(); await api(c => unavailable(c, { ...metadata(), key_version: 'synthetic-v2' }));
  await withAdmin(cluster, contextA, async c => {
    await expectSql(c, "UPDATE pi114_core.key_policy SET key_version='synthetic-v2'", [], '23514', 'PI114_KEY_POLICY_IMMUTABLE');
    await expectSql(c, 'DELETE FROM pi114_core.key_policy', [], '23514', 'PI114_KEY_POLICY_IMMUTABLE');
    await expectSql(c, "INSERT INTO pi114_core.key_policy VALUES (true,'synthetic-v2')", [], '23505');
  }); assert.deepEqual(await counts(cluster), { effects: 1, keys: 1 });
});

test('L35 a Grant expiring during an observed lock wait is denied on resumption', async () => {
  const until = (await cluster.admin.query("UPDATE pi14_core.grants SET valid_until=clock_timestamp()+interval '500 milliseconds' WHERE grant_id=$1 RETURNING valid_until::text AS valid_until", [F.grantA])).rows[0].valid_until;
  const locker = await cluster.connect('pi14_admin'), b = await open(cluster); let pending;
  try {
    await locker.query('BEGIN'); const pid = (await locker.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;
    await locker.query('SELECT 1 FROM pi14_core.principals WHERE owner_id=$1 FOR UPDATE', [F.ownerA]);
    pending = settled(apply(b.client)); await blocked(cluster, b.pid, pid); await startedBefore(cluster, b.pid, until); await pastDatabaseTime(cluster, until);
    await locker.query('COMMIT'); sqlError(await pending, '42501', 'PI114_FORBIDDEN'); await b.client.query('ROLLBACK'); await empty();
  } finally { await closePair(locker, b.client, pending); }
});

test('L36 a deny becoming effective during a lock wait cannot use the old statement timestamp', async () => {
  const at = (await cluster.admin.query("INSERT INTO pi14_core.grants SELECT owner_id,$1,actor_id,scope_id,'deny',state,actions,domains,kinds,sensitivities,purpose,destination_id,clock_timestamp()+interval '500 milliseconds',NULL FROM pi14_core.grants WHERE grant_id=$2 RETURNING valid_from::text AS valid_from", [F.extra, F.grantA])).rows[0].valid_from;
  const locker = await cluster.connect('pi14_admin'), b = await open(cluster); let pending;
  try {
    await locker.query('BEGIN'); const pid = (await locker.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;
    await locker.query('SELECT 1 FROM pi14_core.principals WHERE owner_id=$1 FOR UPDATE', [F.ownerA]);
    pending = settled(apply(b.client)); await blocked(cluster, b.pid, pid); await startedBefore(cluster, b.pid, at); await pastDatabaseTime(cluster, at);
    await locker.query('COMMIT'); sqlError(await pending, '42501', 'PI114_FORBIDDEN'); await b.client.query('ROLLBACK'); await empty();
  } finally { await closePair(locker, b.client, pending); }
});

test('L37 a cooperating policy revocation committed before gate lock acquisition wins', async () => {
  const locker = await cluster.connect('pi14_admin'), b = await open(cluster); let pending;
  try {
    await locker.query('BEGIN'); const pid = (await locker.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;
    await locker.query('SELECT 1 FROM pi14_core.principals WHERE owner_id=$1 FOR UPDATE', [F.ownerA]);
    await locker.query("UPDATE pi14_core.grants SET state='revoked' WHERE grant_id=$1", [F.grantA]);
    pending = settled(apply(b.client)); await blocked(cluster, b.pid, pid); await locker.query('COMMIT');
    sqlError(await pending, '42501', 'PI114_FORBIDDEN'); await b.client.query('ROLLBACK'); await empty();
  } finally { await closePair(locker, b.client, pending); }
});

test('L38 a caller cannot substitute a newly allowed scope to borrow an old receipt', async () => {
  await call(); await grantBeta(); await cluster.admin.query("UPDATE pi14_core.grants SET state='revoked' WHERE grant_id=$1", [F.grantA]);
  const beta = { ...contextA, project_id: F.beta };
  await api(c => forbidden(c, metadata(), F.scopeBeta), beta); assert.deepEqual(await counts(cluster), { effects: 1, keys: 1 });
});

test('L39 malformed or unsupported trusted metadata never inserts a local result', async () => {
  await api(async c => {
    for (const patch of [{ owner_id: null }, { actor_id: null }, { operation: null }, { operation: 'knowledge.review' },
      { fingerprint_contract: 'unknown:1' }, { api_version: '0.2' }, { key_version: null }, { key_version: 'UPPER' },
      { key_digest: 'x'.repeat(64) }, { request_digest: null }, { request_digest: 'A'.repeat(64) }])
      await rejected(c, { ...metadata(), ...patch }, '22023', 'PI114_INVALID_FINGERPRINT');
    await rejected(c, metadata(), '22023', 'PI114_INVALID_FINGERPRINT', null);
  }); await empty();
});

test('L40 unsupported snapshot isolation and read-only transactions fail closed', async () => {
  for (const clause of ['ISOLATION LEVEL REPEATABLE READ', 'ISOLATION LEVEL SERIALIZABLE', 'READ ONLY']) {
    const c = await cluster.connect();
    try {
      await c.query('BEGIN ' + clause); if (clause !== 'READ ONLY') await bind(cluster.admin, c, contextA, { begin: false });
      await unavailable(c);
    } finally { await c.query('ROLLBACK'); await c.end(); }
  } await empty();
});

test('L41 stored schema and all returned dispositions contain no bodies raw keys or correlation IDs', async () => {
  const r = request({ payload: 'SYNTHETIC_BODY_MUST_NOT_PERSIST' }), first = await call(metadata(r)); same(await call(metadata(r)), first);
  const schema = (await cluster.admin.query("SELECT table_name,column_name FROM information_schema.columns WHERE table_schema='pi114_core' ORDER BY table_name,ordinal_position")).rows;
  assert.deepEqual(schema.filter(x => x.table_name === 'used_keys').map(x => x.column_name), ['owner_id', 'actor_id', 'operation', 'fingerprint_contract', 'api_version', 'key_version', 'key_digest', 'request_digest', 'scope_id', 'effect_id', 'effect_version', 'receipt_deadline']);
  const values = JSON.stringify({ keys: await stored(cluster), effects: (await cluster.admin.query('SELECT * FROM pi114_core.effects')).rows, first });
  for (const needle of [r.idempotency_key, r.request_id, r.body.record.payload, r.body.record.title, 'authorization_granted', 'Bearer ']) assert(!values.includes(needle), 'PROBE_METADATA_MUST_NOT_CACHE_REQUEST_OR_AUTHORITY');
});

test('L42 probe new replay conflict and expiry never mutate knowledge versions or epochs', async () => {
  const before = await snapshot(cluster); await call(); await call(); await call(metadata(request({ payload: 'conflict' })));
  await cluster.admin.query('UPDATE pi114_core.used_keys SET receipt_deadline=$1', [past]); await call();
  assert.deepEqual(await snapshot(cluster), before); assert.deepEqual(await counts(cluster), { effects: 1, keys: 1 });
});

test('L43 replacing key material under the same label demonstrates the missing custody continuity boundary', async () => {
  const r = request(), first = await call(metadata(r));
  const misconfigured = createWriteFingerprinter({ key_version: keyVersion, hmac_key: createSecretKey(Buffer.alloc(32, 0x59)) });
  const fp = metadata(r, contextA, misconfigured); assert.notEqual(fp.key_digest, metadata(r).key_digest);
  const second = await call(fp); assert.equal(second.disposition, 'NEW_LOCAL'); assert.notEqual(second.effect_id, first.effect_id);
  assert.deepEqual(await counts(cluster), { effects: 2, keys: 2 }); // Evidence of a missing host guarantee, NOT safe rotation.
});

test('L44 shaped caller digests and an arbitrary revise target prove this is not Auth or business execution', async () => {
  const r = request({ operation: 'knowledge.revise' }); r.body.record_id = F.id(9922); r.body.expected_version = 123;
  const fp = { ...metadata(r), key_digest: 'c'.repeat(64), request_digest: 'd'.repeat(64) }, before = await snapshot(cluster);
  const row = await call(fp); assert.equal(row.disposition, 'NEW_LOCAL'); assert.equal(row.effect_version, '1');
  assert.deepEqual(await snapshot(cluster), before); assert.deepEqual(await counts(cluster), { effects: 1, keys: 1 });
  assert(!Object.hasOwn(row, 'status') && !Object.hasOwn(row, 'authorization_granted') && !Object.hasOwn(row, 'policy_version'));
});
