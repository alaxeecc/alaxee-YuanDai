import { test as nodeTest, before, beforeEach, after } from 'node:test';
import assert from 'node:assert/strict';
import { setTimeout as delay } from 'node:timers/promises';
import { start, reset, bridge, networkDenials, origin, issuer, subjects, clients, gatewayToken, apiKey,
  F, S, X, expectedA, visibleA } from './sql-fixtures.mjs';
import { request, search } from '../../contracts/identity/read-api-fixtures.mjs';
import { requestContextA2, requestContextB } from '../../contracts/identity/fixtures.mjs';
import { contextA, withAdmin, expectSql } from '../../contracts/postgres/fixtures.mjs';
import { manifest, readFixtureCases, validateExchange } from '../../contracts/memory-api/validate.mjs';
import { createReadRpcBackend, RPC_READ_PROFILE as PROFILE } from './rpc-backend.mjs';

// Keep a 10s bound per method; the file also includes 20 resets/startup/cleanup and has a separate 60s budget.
const test = (name, fn) => nodeTest(name, { timeout: 10000 }, fn);
let db, api, transport;
const key = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign', 'verify']);
const publicKey = { ...await crypto.subtle.exportKey('jwk', key.publicKey), kid: 'sql-fixture', alg: 'ES256', use: 'sig' };
const encode = v => Buffer.from(JSON.stringify(v)).toString('base64url');
const body = r => Buffer.from(JSON.stringify(r));
const assertion = (changes = {}) => { const now = Math.floor(Date.now() / 1000); return {
  issuer, subject: subjects.a, session_id: S.sessionA, issued_at: now - 2, expires_at: now + 240, ...changes }; };
async function token(changes = {}) {
  const a = assertion();
  const claims = { iss: issuer, sub: a.subject, session_id: a.session_id, iat: a.issued_at, exp: a.expires_at,
    aud: 'authenticated', role: 'authenticated', is_anonymous: false, aal: 'aal1', ...changes };
  const input = encode({ alg: 'ES256', typ: 'JWT', kid: 'sql-fixture' }) + '.' + encode(claims);
  return input + '.' + Buffer.from(await crypto.subtle.sign({ name: 'ECDSA', hash: 'SHA-256' }, key.privateKey, Buffer.from(input))).toString('base64url');
}
async function boundary(hooks = {}) {
  const t = bridge(db, hooks);
  const b = await createReadRpcBackend({ origin, enabled: true, fetchImpl: t.fetch,
    identity: { issuer, publicJWKS: { keys: [publicKey] }, maxTokenLifetimeSeconds: 600 },
    credentials: () => ({ apiKey, gatewayToken }) });
  return { api: b, transport: t };
}
async function dispatch(r = request(), { boundary: b = api, claims = {}, bearer } = {}) {
  return b.dispatch(body(r), 'Bearer ' + (bearer ?? await token(claims)));
}
function ok(r, result) { assert.equal(result.status, 'ok'); assert(validateExchange(r, result).valid); return result.data; }
function error(r, result, code) {
  assert.deepEqual(result, { api_version: '0.1', request_id: r?.request_id ?? null, operation: r?.operation ?? null,
    status: 'error', error: { code, retryable: code === 'UNAVAILABLE' } });
  if (r) assert(validateExchange(r, result).valid);
}
const admin = () => db.cluster.admin;
async function cleanBindings() {
  for (const table of ['pi14_fixture.bindings', 'pi15_control.bound_sessions', 'pi1_memory_rpc_control_v1.bound_clients']) {
    assert.equal((await admin().query(`SELECT count(*)::integer AS n FROM ${table} WHERE session_login='authenticator'`)).rows[0].n, 0);
  }
}
const cursorCount = async () => (await admin().query('SELECT count(*)::integer AS n FROM pi1_memory_rpc_control_v1.cursors')).rows[0].n;
async function firstCursor() { const r = search({ limit: 2 }), out = await dispatch(r); return ok(r, out).next_cursor; }
async function direct(r, identity = assertion(), profile = PROFILE.id) {
  const c = await db.client();
  try {
    await c.query('BEGIN ISOLATION LEVEL READ COMMITTED'); await c.query('SET LOCAL ROLE pi1_memory_rpc_gateway_v1');
    await c.query("SET LOCAL request.method='POST'");
    const result = await c.query('SELECT pi1_memory_rpc_v1.read_dispatch($1,$2::jsonb,$3::jsonb)::text AS body', [profile, JSON.stringify(identity), JSON.stringify(r)]);
    const end = await c.query('COMMIT'); assert.equal(end.command, 'COMMIT'); return JSON.parse(result.rows[0].body);
  } catch (e) { await c.query('ROLLBACK'); throw e; } finally { await c.end(); }
}
async function waitBlocked(pid) {
  for (let i = 0; i < 150; i++) {
    if ((await admin().query('SELECT cardinality(pg_blocking_pids($1)) AS n', [pid])).rows[0].n > 0) return;
    await delay(5);
  }
  assert.fail('EXPECTED_OWNED_DATABASE_LOCK_WAIT');
}
before(async () => {
  db = await start();
  console.log('RPC_SQL_META ' + JSON.stringify({ engine: db.cluster.engine, ...db.cluster.settings,
    transport: 'actual SDK + signed user assertion + in-process bridge + fresh PG Unix socket',
    postgrest_running: false, cloud_run: false }));
});
beforeEach(async () => { await reset(db); ({ api, transport } = await boundary()); });
after(async () => { if (db) await db.close(); assert.equal(networkDenials(), 0); console.log('RPC_SQL_NETWORK_DENIALS 0'); });

test('D01 entry/role ACLs, FORCE RLS and fresh-target old-ingress exclusion are real PG checks', async () => {
  const roles = (await admin().query("SELECT rolname,rolcanlogin,rolsuper,rolbypassrls,rolcreaterole FROM pg_roles WHERE rolname IN ('pi1_memory_rpc_gateway_v1','pi1_memory_rpc_executor_v1')")).rows;
  assert.equal(roles.length, 2);
  for (const r of roles) assert(!r.rolcanlogin && !r.rolsuper && !r.rolbypassrls && !r.rolcreaterole);
  const tables = (await admin().query("SELECT relrowsecurity,relforcerowsecurity FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='pi1_memory_rpc_control_v1' AND c.relkind='r'")).rows;
  assert.equal(tables.length, 5); assert(tables.every(t => t.relrowsecurity && t.relforcerowsecurity));
  const funcs = (await admin().query("SELECT proname,prosecdef,proconfig FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='pi1_memory_rpc_v1'")).rows;
  assert.deepEqual(funcs, [{ proname: 'read_dispatch', prosecdef: false, proconfig: ['search_path=pg_catalog'] }]);
  assert.equal((await admin().query("SELECT count(*)::integer AS n FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace CROSS JOIN LATERAL aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a WHERE n.nspname IN ('pi1_memory_rpc_v1','pi1_memory_rpc_private_v1') AND a.grantee=0 AND a.privilege_type='EXECUTE'")).rows[0].n, 0);
  for (const table of ['pi14_core.items', 'pi14_core.revisions', 'pi1_memory_rpc_control_v1.clients', 'pi1_memory_rpc_control_v1.cursors']) {
    assert.equal((await admin().query("SELECT has_table_privilege('pi1_memory_rpc_gateway_v1',$1,'SELECT,INSERT,UPDATE,DELETE') AS yes", [table])).rows[0].yes, false);
  }
  assert.equal((await admin().query("SELECT pg_has_role('pi1_memory_rpc_gateway_v1','pi1_memory_rpc_executor_v1','MEMBER') AS yes")).rows[0].yes, false);
  for (const role of ['pi14_api', 'pi15_gateway']) {
    assert.equal((await admin().query("SELECT has_function_privilege($1,'pi14_entry.read_current(uuid)','EXECUTE') AS yes", [role])).rows[0].yes, false);
    assert.equal((await admin().query("SELECT has_function_privilege($1,'pi1_memory_rpc_v1.read_dispatch(text,jsonb,jsonb)','EXECUTE') AS yes", [role])).rows[0].yes, false);
  }
});

test('D02 signed SDK get reads the full stored Record through one held transaction and observed COMMIT', async () => {
  const r = request(), out = await dispatch(r); assert.deepEqual(ok(r, out).item, expectedA());
  assert.equal(transport.traces.length, 1);
  assert.deepEqual(transport.traces[0].steps, ['BEGIN', 'ROLE', 'METHOD', 'RPC', 'COMMIT']);
  assert(transport.traces[0].committed); assert.notEqual(subjects.a, out.data.item.owner_id);
  assert.equal(await cursorCount(), 0); await cleanBindings();
});

test('D03 database-backed opaque pagination survives a new backend instance without gaps or duplicates', async () => {
  let cursor = null, pages = 0; const ids = [];
  do {
    const r = search({ limit: 2, cursor, requestId: F.id(10000 + pages) });
    const b = pages ? (await boundary()).api : api;
    const out = ok(r, await dispatch(r, { boundary: b }));
    ids.push(...out.items.map(i => i.record_id)); cursor = out.next_cursor; pages++;
    if (cursor) {
      assert.match(cursor, /^[A-Za-z0-9_-]{43}$/);
      assert.equal(Buffer.from(cursor, 'base64url').length, 32);
      assert.equal(Buffer.from(cursor, 'base64url').toString('base64url'), cursor);
    }
    assert(pages <= 3);
  } while (cursor);
  assert.equal(pages, 3); assert.deepEqual(ids, visibleA); assert.equal(new Set(ids).size, ids.length);
  const columns = (await admin().query("SELECT column_name FROM information_schema.columns WHERE table_schema='pi1_memory_rpc_control_v1' AND table_name='cursors'")).rows.map(r => r.column_name);
  assert(!columns.some(c => ['query', 'payload', 'handle', 'request', 'token'].includes(c)));
  await cleanBindings();
});

test('D04 Owner/Actor/scope isolation and honest NOT_FOUND are enforced by the new SQL path', async () => {
  for (const record of [F.itemB, F.itemBeta, F.other]) { const r = request({ record }); error(r, await dispatch(r), 'NOT_FOUND'); }
  const b = request({ record: F.itemB, context: requestContextB });
  assert.equal(ok(b, await dispatch(b, { claims: { sub: subjects.b, session_id: S.sessionB } })).item.owner_id, F.ownerB);
  const a2 = request({ record: F.itemBeta, context: requestContextA2 });
  assert.equal(ok(a2, await dispatch(a2, { claims: { session_id: S.sessionA2 } })).item.record_id, F.itemBeta);
  error(a2, await dispatch(a2), 'FORBIDDEN'); await cleanBindings();
});

test('D05 the same unexpired JWT stops after current session/client/Actor/Owner/destination changes', async () => {
  const changes = [
    ["UPDATE pi15_control.sessions SET state='revoked' WHERE issuer=$1 AND session_id=$2", [issuer, S.sessionA], 'UNAUTHENTICATED'],
    ["UPDATE pi1_memory_rpc_control_v1.clients SET state='retired' WHERE client_id=$1", [clients.a], 'UNAUTHENTICATED'],
    ["UPDATE pi1_memory_rpc_control_v1.clients SET credential_epoch=credential_epoch+1 WHERE client_id=$1", [clients.a], 'UNAUTHENTICATED'],
    ["UPDATE pi14_core.actors SET credential_epoch=credential_epoch+1 WHERE actor_id=$1", [F.actorA], 'UNAUTHENTICATED'],
    ["UPDATE pi14_core.principals SET state='isolated' WHERE owner_id=$1", [F.ownerA], 'UNAUTHENTICATED'],
    ["UPDATE pi14_core.contexts SET state='retired' WHERE context_id=$1", [F.local], 'FORBIDDEN'],
  ];
  for (const [sql, params, code] of changes) {
    await reset(db); const r = request(), bearer = await token(); ok(r, await dispatch(r, { bearer }));
    await admin().query(sql, params); error(r, await dispatch(r, { bearer }), code); await cleanBindings();
  }
});

test('D06 read/search actions, purpose/destination, complete scope cover and explicit deny remain required', async () => {
  await admin().query("UPDATE pi14_core.grants SET actions=ARRAY['read'] WHERE grant_id=$1", [F.grantA]);
  const get = request(); ok(get, await dispatch(get)); const find = search(); error(find, await dispatch(find), 'FORBIDDEN');
  await reset(db);
  for (const context of [{ ...get.context, purpose: 'research' }, { ...get.context, destination_id: F.cloud },
    { ...get.context, scope: { kind: 'user' } }, { ...get.context, scope: { ...get.context.scope, device_id: F.deviceY } }]) {
    const r = request({ context }); error(r, await dispatch(r), 'FORBIDDEN');
  }
  await admin().query(`INSERT INTO pi14_core.grants SELECT owner_id,$1,actor_id,scope_id,'deny',state,actions,domains,kinds,sensitivities,purpose,destination_id,valid_from,valid_until
    FROM pi14_core.grants WHERE grant_id=$2`, [F.id(12001), F.grantA]);
  error(get, await dispatch(get), 'FORBIDDEN'); await cleanBindings();
});

test('D07 literal case-sensitive search and domain/kind filters retain the frozen semantics', async () => {
  for (const [query, filter, ids] of [['Alpha', {}, [F.itemA]], ['alpha', {}, [F.itemA2]], ['%_', {}, [F.itemA]],
    ["' OR true; --", {}, []], ['sample', { domains: ['personal'] }, [X.personal]],
    ['sample', { kinds: ['experience'] }, [X.experience]], ['sample', { domains: ['personal'], kinds: ['fact'] }, []]]) {
    const r = search({ query, filter, limit: 100 }); assert.deepEqual(ok(r, await dispatch(r)).items.map(i => i.record_id), ids);
  }
  const n = transport.traces.length, management = search({ filter: { states: ['candidate'] } });
  error(management, await dispatch(management), 'FORBIDDEN'); assert.equal(transport.traces.length, n);
});

test('D08 cursor tampering and query/filter/limit/purpose rebinding do not inherit prior authority', async () => {
  await admin().query(`INSERT INTO pi14_core.grants SELECT owner_id,$1,actor_id,scope_id,effect,state,actions,domains,kinds,sensitivities,'research',destination_id,valid_from,valid_until
    FROM pi14_core.grants WHERE grant_id=$2`, [F.id(12002), F.grantA]);
  const cursor = await firstCursor();
  for (const changes of [{ cursor: 'A'.repeat(43) }, { cursor: cursor.slice(0, -1) + (cursor.at(-1) === 'A' ? 'B' : 'A') },
    { cursor, query: 'Read' }, { cursor, filter: { domains: ['engineering'] } }, { cursor, limit: 1 },
    { cursor, context: { ...request().context, purpose: 'research' } }]) {
    const r = search({ limit: 2, ...changes }); error(r, await dispatch(r), 'STALE_CURSOR');
  }
  await cleanBindings();
});

test('D09 data/policy/time expiration invalidates a stored cursor before serving another page', async () => {
  for (const [sql, params] of [
    ["UPDATE pi14_core.revisions SET title=title||' changed' WHERE record_id=$1", [F.itemA]],
    ["UPDATE pi14_core.grants SET valid_from='2001-01-01Z' WHERE grant_id=$1", [F.grantA]],
    ["UPDATE pi1_memory_rpc_control_v1.cursors SET expires_at=clock_timestamp()-interval '1 second'", []],
  ]) {
    await reset(db); const cursor = await firstCursor(); await withAdmin(db.cluster, contextA, c => c.query(sql, params));
    const r = search({ limit: 2, cursor }); error(r, await dispatch(r), 'STALE_CURSOR');
  }
  await cleanBindings();
});

test('D10 another Actor/session/Owner cannot reuse a cursor even when epoch numbers coincide', async () => {
  const cursor = await firstCursor();
  for (const [context, claims] of [[request().context, { session_id: X.sameActorSession }],
    [requestContextA2, { session_id: S.sessionA2 }], [requestContextB, { sub: subjects.b, session_id: S.sessionB }]]) {
    await admin().query('UPDATE pi14_core.principals b SET policy_epoch=a.policy_epoch,data_epoch=a.data_epoch FROM pi14_core.principals a WHERE a.owner_id=$1 AND b.owner_id=$2', [F.ownerA, F.ownerB]);
    const r = search({ limit: 2, cursor, context }); error(r, await dispatch(r, { claims }), 'STALE_CURSOR');
  }
  const r = search({ limit: 2, cursor }); ok(r, await dispatch(r, { claims: { iat: Math.floor(Date.now() / 1000) - 1 } }));
});

test('D11 generation/admission changes cannot revive an old cursor by restoring matching local epochs', async () => {
  const cursor = await firstCursor();
  const epochs = (await admin().query('SELECT policy_epoch::text,data_epoch::text FROM pi14_core.principals WHERE owner_id=$1', [F.ownerA])).rows[0];
  await admin().query('UPDATE pi1_memory_rpc_control_v1.authorities SET generation=gen_random_uuid(),admission_epoch=admission_epoch+1 WHERE owner_id=$1', [F.ownerA]);
  await admin().query('UPDATE pi14_core.principals SET policy_epoch=$2,data_epoch=$3 WHERE owner_id=$1', [F.ownerA, epochs.policy_epoch, epochs.data_epoch]);
  const r = search({ limit: 2, cursor }); error(r, await dispatch(r), 'STALE_CURSOR');
  await admin().query("UPDATE pi1_memory_rpc_control_v1.authorities SET state='isolated' WHERE owner_id=$1", [F.ownerA]);
  const get = request(); error(get, await dispatch(get), 'UNAVAILABLE');
  // This is NOT a restore/currentness proof: an administrator restoring ALL local state still defeats local-only evidence.
});

test('D12 nine operations/raw authority smuggling never reach SQL; private SQL arguments also fail closed', async () => {
  const cases = readFixtureCases(new URL('../../contracts/memory-api/v0.1/cases.jsonl', import.meta.url));
  const others = Object.keys(manifest.operations).filter(op => !['knowledge.get', 'knowledge.search'].includes(op)); assert.equal(others.length, 9);
  for (const op of others) {
    const r = structuredClone(cases.find(c => c.id === op.replace('.', '_') + '_exchange_ok').value.request);
    error(r, await dispatch(r), 'INVALID_REQUEST');
  }
  const spoof = { ...request(), owner_id: F.ownerB }; error(null, await dispatch(spoof), 'INVALID_REQUEST'); assert.equal(transport.traces.length, 0);
  for (const r of [spoof, { ...request(), api_version: 0.1 }, { ...request(), operation: 'knowledge.propose' },
    search({ limit: 0 }), search({ filter: { domains: [true] } }), { ...request(), context: { ...request().context, actor_id: F.actorB } }]) {
    error(null, await direct(r), 'INVALID_REQUEST');
  }
  const r = request(); error(null, await direct(r, assertion(), 'wrong-profile'), 'INVALID_REQUEST');
  error(r, await direct(r, { ...assertion(), owner_id: F.ownerB }), 'UNAUTHENTICATED');
  error(r, await direct(r, assertion({ expires_at: 1 })), 'UNAUTHENTICATED'); await cleanBindings();
});

test('D13 real authenticator login cannot inherit entry access, switch to an executor, or read tables', async () => {
  const c = await db.client();
  try {
    await c.query('BEGIN');
    await expectSql(c, 'SELECT pi1_memory_rpc_v1.read_dispatch(NULL,NULL,NULL)', [], '42501');
    await expectSql(c, 'SET LOCAL ROLE pi1_memory_rpc_executor_v1', [], '42501');
    await expectSql(c, 'SET LOCAL ROLE pi15_gateway', [], '42501');
    await c.query('SET LOCAL ROLE pi1_memory_rpc_gateway_v1');
    await expectSql(c, 'SELECT * FROM pi1_memory_rpc_control_v1.clients', [], '42501');
    await expectSql(c, 'SELECT * FROM pi14_core.items', [], '42501');
    await expectSql(c, "SELECT pi16_entry.snapshot_state('read')", [], '42501');
  } finally { await c.query('ROLLBACK'); await c.end(); }
  await admin().query('BEGIN');
  try {
    await admin().query('SET LOCAL ROLE pi1_memory_rpc_gateway_v1');
    await expectSql(admin(), 'SELECT pi1_memory_rpc_v1.read_dispatch(NULL,NULL,NULL)', [], 'P0001', 'MEMORY_RPC_CALLER_REQUIRED');
  } finally { await admin().query('ROLLBACK'); }
});

test('D14 missing metadata, unsupported provenance and unsafe stored numeric lexemes cannot become successful Records', async () => {
  for (const [sql, params, code] of [
    ['DELETE FROM pi16_core.revision_metadata WHERE record_id=$1', [F.itemA], 'INTEGRITY_ERROR'],
    ["UPDATE pi16_core.revision_metadata SET source_refs=$2::jsonb WHERE record_id=$1", [F.itemA, JSON.stringify([{ id: F.id(13001), version: 1 }])], 'UNAVAILABLE'],
    ["UPDATE pi16_core.revision_metadata SET evidence_refs=$2::jsonb WHERE record_id=$1", [F.itemA, JSON.stringify([{ id: F.id(13002), version: 1 }])], 'UNAVAILABLE'],
    ["UPDATE pi14_core.revisions SET payload='{\"unsafe\":1.0000000000000001}'::jsonb WHERE record_id=$1", [F.itemA], 'INTEGRITY_ERROR'],
  ]) {
    await reset(db); await withAdmin(db.cluster, contextA, c => c.query(sql, params)); const r = request(); error(r, await dispatch(r), code); await cleanBindings();
  }
});

test('D15 whole-record budgeting resumes at the last INCLUDED key and concurrent cursor issuance stays capped', async () => {
  const payload = Object.fromEntries(Array.from({ length: 12 }, (_, i) => ['part' + i, 'x'.repeat(12000)]));
  await withAdmin(db.cluster, contextA, async c => { for (const id of [F.itemA, F.itemA2]) await c.query('UPDATE pi14_core.revisions SET payload=$1::jsonb WHERE record_id=$2', [JSON.stringify(payload), id]); });
  const r = search({ limit: 2 }), first = ok(r, await dispatch(r));
  assert.deepEqual(first.items.map(i => i.record_id), [F.itemA]); assert(first.next_cursor);
  const next = search({ limit: 2, cursor: first.next_cursor }), second = ok(next, await dispatch(next));
  assert.equal(second.items[0].record_id, F.itemA2); assert.deepEqual(second.items[0].payload, payload);
  await withAdmin(db.cluster, contextA, c => c.query('UPDATE pi14_core.revisions SET payload=$1::jsonb WHERE record_id=$2', [JSON.stringify({ huge: 'x'.repeat(262144) }), F.itemA]));
  const get = request(); error(get, await dispatch(get), 'INTEGRITY_ERROR'); await cleanBindings();

  await reset(db); await firstCursor();
  await admin().query(`INSERT INTO pi1_memory_rpc_control_v1.cursors
    SELECT c.owner_id,sha256(convert_to(gen_random_uuid()::text,'UTF8')),c.binding_hash,c.policy_epoch,c.data_epoch,
      c.next_transition,c.generation,c.admission_epoch,c.after_id,c.expires_at
    FROM pi1_memory_rpc_control_v1.cursors c CROSS JOIN generate_series(1,254)`);
  assert.equal(await cursorCount(), 255);
  let announce; const pids = [], ready = new Promise(resolve => { announce = resolve; });
  const b = await boundary({ beforeRpc: t => { pids.push(t.pid); if (pids.length === 2) announce(); } });
  let pending = [];
  await admin().query('BEGIN');
  try {
    await admin().query("SELECT pg_advisory_xact_lock(hashtextextended('pi1_memory_rpc_cursor_v1:'||$1::text,0))", [F.ownerA]);
    const requests = [search({ limit: 2, requestId: F.id(12501) }), search({ limit: 2, requestId: F.id(12502) })];
    pending = requests.map(r => dispatch(r, { boundary: b.api }));
    await ready; for (const pid of pids) await waitBlocked(pid);
    await admin().query('COMMIT');
    const results = await Promise.all(pending);
    assert.equal(results.filter(r => r.status === 'ok').length, 1);
    for (const [i, result] of results.entries()) {
      if (result.status === 'ok') assert(ok(requests[i], result).next_cursor);
      else error(requests[i], result, 'UNAVAILABLE');
    }
    assert.equal(b.transport.traces.length, 2); assert.equal(await cursorCount(), 256);
  } finally { await admin().query('ROLLBACK'); await Promise.allSettled(pending); }
  await cleanBindings();
});

test('D16 committed Grant/Client revocation wins when the RPC is waiting for its initial Owner lock', async () => {
  for (const [sql, params, code] of [
    ["UPDATE pi14_core.grants SET state='revoked' WHERE grant_id=$1", [F.grantA], 'FORBIDDEN'],
    ["UPDATE pi1_memory_rpc_control_v1.clients SET state='retired' WHERE client_id=$1", [clients.a], 'UNAUTHENTICATED'],
  ]) {
    await reset(db);
    let announce; const started = new Promise(resolve => { announce = resolve; });
    const b = await boundary({ beforeRpc: t => announce(t.pid) });
    await admin().query('BEGIN');
    try {
      await admin().query('SELECT 1 FROM pi14_core.principals WHERE owner_id=$1 FOR UPDATE', [F.ownerA]);
      await admin().query(sql, params);
      const r = request(), pending = dispatch(r, { boundary: b.api }); const pid = await started; await waitBlocked(pid);
      await admin().query('COMMIT'); error(r, await pending, code);
    } finally { await admin().query('ROLLBACK'); }
    await cleanBindings();
  }
});

test('D17 wall-clock Grant/session expiry wins after Owner/cursor-lock waits inside one RPC', async () => {
  await admin().query("UPDATE pi14_core.grants SET valid_until=clock_timestamp()+interval '600 milliseconds' WHERE grant_id=$1", [F.grantA]);
  let announce; const started = new Promise(resolve => { announce = resolve; });
  const b = await boundary({ beforeRpc: t => announce(t.pid) });
  await admin().query('BEGIN');
  try {
    await admin().query('SELECT 1 FROM pi14_core.principals WHERE owner_id=$1 FOR UPDATE', [F.ownerA]);
    const r = request(), pending = dispatch(r, { boundary: b.api }); const pid = await started; await waitBlocked(pid);
    const start = (await admin().query('SELECT query_start < g.valid_until AS before_expiry FROM pg_stat_activity a CROSS JOIN pi14_core.grants g WHERE a.pid=$1 AND g.grant_id=$2', [pid, F.grantA])).rows[0];
    assert.equal(start.before_expiry, true);
    await delay(700); await admin().query('COMMIT'); error(r, await pending, 'UNAVAILABLE');
  } finally { await admin().query('ROLLBACK'); }
  await cleanBindings();

  // A session can expire WITHOUT any write/epoch change while cursor allocation waits.
  await reset(db);
  await admin().query("UPDATE pi15_control.sessions SET expires_at=clock_timestamp()+interval '600 milliseconds' WHERE session_id=$1", [S.sessionA]);
  let announceCursor; const atCursor = new Promise(resolve => { announceCursor = resolve; });
  const delayed = await boundary({ beforeRpc: t => announceCursor(t.pid) });
  let cursorPending;
  await admin().query('BEGIN');
  try {
    await admin().query("SELECT pg_advisory_xact_lock(hashtextextended('pi1_memory_rpc_cursor_v1:'||$1::text,0))", [F.ownerA]);
    const r = search({ limit: 2 }); cursorPending = dispatch(r, { boundary: delayed.api });
    const pid = await atCursor; await waitBlocked(pid);
    const start = (await admin().query('SELECT query_start < s.expires_at AS before_expiry FROM pg_stat_activity a CROSS JOIN pi15_control.sessions s WHERE a.pid=$1 AND s.session_id=$2', [pid, S.sessionA])).rows[0];
    assert.equal(start.before_expiry, true);
    await delay(700); await admin().query('COMMIT'); error(r, await cursorPending, 'UNAUTHENTICATED');
  } finally { await admin().query('ROLLBACK'); if (cursorPending) await Promise.allSettled([cursorPending]); }
  assert.equal(await cursorCount(), 0); await cleanBindings();
});

test('D18 function return is pre-COMMIT: explicit ROLLBACK removes its unpublished cursor and all bindings', async () => {
  const c = await db.client();
  try {
    await c.query('BEGIN ISOLATION LEVEL READ COMMITTED'); await c.query('SET LOCAL ROLE pi1_memory_rpc_gateway_v1'); await c.query("SET LOCAL request.method='POST'");
    const r = search({ limit: 2 });
    const result = await c.query('SELECT pi1_memory_rpc_v1.read_dispatch($1,$2::jsonb,$3::jsonb)::text AS body', [PROFILE.id, JSON.stringify(assertion()), JSON.stringify(r)]);
    assert(ok(r, JSON.parse(result.rows[0].body)).next_cursor); assert.equal(await cursorCount(), 0);
    const end = await c.query('ROLLBACK'); assert.equal(end.command, 'ROLLBACK');
  } finally { await c.query('ROLLBACK'); await c.end(); }
  assert.equal(await cursorCount(), 0); await cleanBindings();
  const missing = request({ record: F.other }); error(missing, await dispatch(missing), 'NOT_FOUND'); await cleanBindings();
});

test('D19 losing the reply AFTER actual COMMIT yields UNAVAILABLE, no retry and no fabricated rollback', async () => {
  const b = await boundary({ afterCommit() { throw new Error('SYNTHETIC_ACK_LOST'); } });
  const r = search({ limit: 2 }); error(r, await dispatch(r, { boundary: b.api }), 'UNAVAILABLE');
  assert.equal(b.transport.traces.length, 1); assert(b.transport.traces[0].committed); assert(!b.transport.traces[0].rolled_back);
  assert.equal(await cursorCount(), 1); await cleanBindings();
});

test('D20 an actual deferred COMMIT failure never publishes the RPC success or cursor', async () => {
  await admin().query(`CREATE SEQUENCE pi1_memory_rpc_private_v1.commit_fault_seen;
    CREATE FUNCTION pi1_memory_rpc_private_v1.commit_fault() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS $$
    BEGIN PERFORM nextval('pi1_memory_rpc_private_v1.commit_fault_seen'); RAISE EXCEPTION 'SYNTHETIC_DEFERRED_COMMIT_FAILURE'; END $$;
    CREATE CONSTRAINT TRIGGER synthetic_commit_failure AFTER INSERT ON pi1_memory_rpc_control_v1.cursors
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION pi1_memory_rpc_private_v1.commit_fault();
    GRANT USAGE ON SEQUENCE pi1_memory_rpc_private_v1.commit_fault_seen TO pi1_memory_rpc_executor_v1,pi1_memory_rpc_gateway_v1;`);
  const r = search({ limit: 2 }); error(r, await dispatch(r), 'UNAVAILABLE');
  assert.equal(transport.traces.length, 1); assert(transport.traces[0].commit_attempted);
  assert(!transport.traces[0].committed); assert(transport.traces[0].rolled_back);
  assert.equal((await admin().query('SELECT is_called FROM pi1_memory_rpc_private_v1.commit_fault_seen')).rows[0].is_called, true);
  assert.equal(await cursorCount(), 0); await cleanBindings();
});
