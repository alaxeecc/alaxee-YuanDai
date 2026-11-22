/** LOCAL SQL ONLY. Hook input and request.jwt.claims are explicitly synthetic, NOT Auth/PostgREST tokens. */
import { test as nodeTest, before, beforeEach, after } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { randomBytes } from 'node:crypto';
import { createRequire } from 'node:module';
import { setTimeout as delay } from 'node:timers/promises';
import { start, reset, networkDenials, issuer, subjects, F, S, expectedA } from './sql-fixtures.mjs';
import { request, search } from '../../contracts/identity/read-api-fixtures.mjs';
import { validateExchange } from '../../contracts/memory-api/validate.mjs';

assert.equal(process.env.PI1_MANAGED_GATEWAY_TEST, 'fresh-local-only-v1', 'USE_MANAGED_GATEWAY_RUNNER');
const { Client } = createRequire(new URL('../../contracts/postgres/package.json', import.meta.url))('pg');
const test = (name, fn) => nodeTest(name, { timeout: 10000 }, fn);
const profile = 'supabase-auth-managed-read.v1-candidate';
const role = 'pi1_memory_rpc_gateway_v1';
const machine = Object.freeze({ subject: F.id(20001), session: F.id(20002), nextSession: F.id(20003),
  generation: F.id(20004), nextGeneration: F.id(20005) });
const sql = fs.readFileSync(new URL('./sql/managed-gateway-fixture.sql', import.meta.url), 'utf8');
let db, hookPassword, bindingBaseline;
const bindingTables = ['pi14_fixture.bindings', 'pi15_control.bound_sessions', 'pi1_memory_rpc_control_v1.bound_clients'];
const hookClients = new Set();
const admin = () => db.cluster.admin;
const userIdentity = () => { const now = Math.floor(Date.now() / 1000); return {
  issuer, subject: subjects.a, session_id: S.sessionA, issued_at: now - 2, expires_at: now + 240 }; };
function claims(changes = {}) {
  const now = Math.floor(Date.now() / 1000);
  return { iss: issuer, sub: machine.subject, session_id: machine.session, aud: 'authenticated', role: 'authenticated',
    iat: now - 2, exp: now + 1800, email: 'service@synthetic.invalid', phone: '', aal: 'aal1', is_anonymous: false,
    app_metadata: {}, user_metadata: {}, ...changes };
}
async function hookClient() {
  const c = new Client({ host: admin().connectionParameters.host, port: 5432, database: 'postgres', user: 'supabase_auth_admin',
    password: hookPassword, ssl: false, sslnegotiation: 'postgres', replication: false, options: '-c search_path=pg_catalog',
    client_encoding: 'UTF8', application_name: 'mgw-hook-synthetic', connectionTimeoutMillis: 4000,
    statement_timeout: 8000, query_timeout: 10000 });
  c.on('error', () => {}); hookClients.add(c); c.once('end', () => hookClients.delete(c)); await c.connect(); return c;
}
async function issue(input = claims(), eventChanges = {}) {
  const c = await hookClient();
  try {
    const r = await c.query('SELECT pi1_mgw_hook_v1.custom_access_token($1::jsonb)::text AS body',
      [JSON.stringify({ user_id: input.sub, claims: input, authentication_method: 'token_refresh', ...eventChanges })]);
    return JSON.parse(r.rows[0].body).claims;
  } finally { await c.end(); }
}
async function enroll() { await admin().query("UPDATE pi1_mgw_control_v1.gateway SET enabled=true,state='active',credential_epoch=credential_epoch+1"); }
const registryEpoch = async () => Number((await admin().query('SELECT credential_epoch::text AS n FROM pi1_mgw_control_v1.gateway')).rows[0].n);
const gateError = e => e.code === '42501' && e.message === 'MGW_GATEWAY_REJECTED';
async function prepare(c, input, { asRole = role, method = 'POST', isolation = 'read committed', raw } = {}) {
  assert([role, 'authenticated', 'anon', 'service_role', null].includes(asRole));
  assert(['read committed', 'repeatable read', 'serializable'].includes(isolation));
  await c.query('BEGIN ISOLATION LEVEL ' + isolation);
  if (asRole) await c.query('SET LOCAL ROLE ' + asRole);
  await c.query("SELECT set_config('request.method',$1,true),set_config('request.jwt.claims',$2,true)",
    [method, raw ?? (input === null ? '' : JSON.stringify(input))]);
}
function readQuery(c, input, identity = userIdentity(), id = profile) {
  return c.query('SELECT pi1_mgw_rpc_v1.read_dispatch($1,$2::jsonb,$3::jsonb)::text AS body',
    [id, JSON.stringify(identity), JSON.stringify(input)]);
}
async function read(input = request(), { gateway, identity, id = profile, ...options } = {}) {
  const c = await db.client(); let commitAttempted = false;
  try {
    await prepare(c, gateway ?? await issue(), options);
    const result = await readQuery(c, input, identity ?? userIdentity(), id);
    commitAttempted = true;
    const end = await c.query('COMMIT'); assert.equal(end.command, 'COMMIT');
    return JSON.parse(result.rows[0].body); // Publication in THIS test follows the observed COMMIT, never a function flag.
  } catch (e) {
    if (!commitAttempted) await c.query('ROLLBACK'); // No retry or rollback claim after an unknown COMMIT.
    throw e;
  } finally { await c.end(); }
}
function ok(input, out) { assert.equal(out.status, 'ok'); assert(validateExchange(input, out).valid); return out.data; }
async function bindings() {
  const result = [];
  for (const t of bindingTables) result.push((await admin().query('SELECT to_jsonb(b)::text AS row FROM ' + t + ' b ORDER BY 1')).rows);
  return result;
}
async function clean() {
  for (const t of bindingTables) {
    assert.equal((await admin().query("SELECT count(*)::int AS n FROM " + t + " WHERE session_login='authenticator'")).rows[0].n, 0);
  }
  assert.deepEqual(await bindings(), bindingBaseline, 'MGW_MUST_NOT_CHANGE_ANY_FIXTURE_BINDING');
}
const cursors = async () => (await admin().query('SELECT count(*)::int AS n FROM pi1_memory_rpc_control_v1.cursors')).rows[0].n;
async function blocked(pid) {
  for (let i = 0; i < 150; i++) {
    if ((await admin().query('SELECT cardinality(pg_blocking_pids($1)) AS n', [pid])).rows[0].n > 0) return;
    await delay(5);
  }
  assert.fail('MGW_EXPECTED_OWNED_LOCK_WAIT');
}
const settled = p => p.then(value => ({ value }), error => ({ error }));
async function rejectedPending(p) { const r = await p; assert(r.error && gateError(r.error)); }

before(async () => {
  db = await start();
  await admin().query("SET pi1.managed_gateway_fixture='fresh-local-only-v1'");
  await admin().query(sql);
  hookPassword = randomBytes(24).toString('hex'); assert.match(hookPassword, /^[0-9a-f]{48}$/);
  await admin().query("ALTER ROLE supabase_auth_admin LOGIN PASSWORD '" + hookPassword + "'");
  console.log('MANAGED_GATEWAY_LOCAL_META ' + JSON.stringify({ engine: db.cluster.engine, ...db.cluster.settings,
    hook_execution: 'actual PG with synthetic Auth event', claims_source: 'test SET LOCAL, NOT JWT verification',
    auth_started: false, postgrest_started: false, http_tested: false, cloud_access: false }));
});
beforeEach(async () => {
  await reset(db);
  // The unchanged seed deliberately retains four ADMIN fixture bindings. Assert the exact baseline, not false global emptiness.
  bindingBaseline = await bindings(); assert.deepEqual(bindingBaseline.map(rows => rows.length), [4, 0, 0]);
  assert(bindingBaseline[0].every(({ row }) => JSON.parse(row).session_login === 'pi14_admin'));
  await admin().query('TRUNCATE pi1_mgw_native_fixture_v1.sessions');
  await admin().query(`INSERT INTO pi1_mgw_control_v1.gateway(singleton,issuer,subject,session_id,generation,credential_epoch,valid_from,valid_until)
    VALUES (true,$1,$2,$3,$4,1,clock_timestamp()-interval '1 minute',clock_timestamp()+interval '1 hour')
    ON CONFLICT(singleton) DO UPDATE SET issuer=excluded.issuer,subject=excluded.subject,session_id=excluded.session_id,
      generation=excluded.generation,credential_epoch=gateway.credential_epoch+1,enabled=false,state='isolated',
      valid_from=excluded.valid_from,valid_until=excluded.valid_until,max_token_seconds=300`,
    [issuer, machine.subject, machine.session, machine.generation]);
  for (const sid of [machine.session, machine.nextSession]) await admin().query(`INSERT INTO pi1_mgw_native_fixture_v1.sessions
    VALUES ($1,$2,true,clock_timestamp()+interval '1 hour')`, [sid, machine.subject]);
});
after(async () => {
  for (const c of hookClients) await c.end();
  if (db) await db.close();
  assert.equal(hookClients.size, 0); assert.equal(networkDenials(), 0);
  console.log('MANAGED_GATEWAY_LOCAL_CLEAN ' + JSON.stringify({ hook_connections: 0, network_denials: 0,
    auth_started: false, postgrest_started: false, http_tested: false, cloud_access: false }));
});

test('G01 default-isolated Hook preserves ordinary claims and only promotes the enrolled machine session', async () => {
  const ordinary = claims({ sub: subjects.a, session_id: S.sessionA,
    user_metadata: { role, pi1_gateway: { credential_epoch: 99 } }, pi1_gateway: { profile, credential_epoch: 99 } });
  const unprivileged = await issue(ordinary);
  assert.deepEqual(unprivileged, Object.fromEntries(Object.entries(ordinary).filter(([k]) => k !== 'pi1_gateway')));
  assert.equal((await issue()).role, 'authenticated');
  await assert.rejects(read(request(), { gateway: await issue() }), gateError);
  await enroll();
  const input = claims(), issued = await issue(input);
  assert.deepEqual(issued, { ...input, role, exp: input.iat + 300,
    pi1_gateway: { profile, generation: machine.generation, credential_epoch: await registryEpoch() } });
  assert.equal((await issue(claims({ session_id: machine.nextSession }))).role, 'authenticated');
  await assert.rejects(issue(claims({ role })), e => e.code === '22023' && e.message === 'MGW_HOOK_REJECTED');
  await assert.rejects(issue(claims(), { user_id: subjects.a }), e => e.code === '22023' && e.message === 'MGW_HOOK_REJECTED');
  const h = await hookClient();
  try {
    for (const isolation of ['repeatable read', 'serializable']) {
      await h.query('BEGIN ISOLATION LEVEL ' + isolation);
      await assert.rejects(h.query('SELECT pi1_mgw_hook_v1.custom_access_token($1::jsonb)',
        [JSON.stringify({ user_id: input.sub, claims: input })]),
        e => e.code === '22023' && e.message === 'MGW_HOOK_READ_COMMITTED_REQUIRED');
      await h.query('ROLLBACK');
    }
  } finally { await h.end(); }
  await clean(); assert.equal(await cursors(), 0);
});

test('G02 real role ACLs protect the Hook, registry and new entry; legacy bypasses and unsafe reinstallation are refused', async () => {
  const a = admin();
  for (const name of ['pi1_memory_rpc_gateway_v1', 'pi1_memory_rpc_executor_v1', 'pi1_mgw_hook_owner_v1']) {
    const r = (await a.query('SELECT rolcanlogin,rolsuper,rolbypassrls,rolcreaterole,rolcreatedb FROM pg_roles WHERE rolname=$1', [name])).rows[0];
    assert.deepEqual(r, { rolcanlogin: false, rolsuper: false, rolbypassrls: false, rolcreaterole: false, rolcreatedb: false });
  }
  for (const who of ['anon', 'authenticated', 'service_role']) {
    assert.equal((await a.query("SELECT pg_has_role('authenticator',$1,'SET') AS yes", [who])).rows[0].yes, true);
    assert.equal((await a.query("SELECT has_function_privilege($1,'pi1_mgw_rpc_v1.read_dispatch(text,jsonb,jsonb)','EXECUTE') AS yes", [who])).rows[0].yes, false);
  }
  for (const table of ['pi1_mgw_control_v1.gateway', 'pi1_mgw_native_fixture_v1.sessions']) {
    for (const who of [role, 'supabase_auth_admin']) assert.equal((await a.query("SELECT has_table_privilege($1,$2,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE') AS yes", [who, table])).rows[0].yes, false);
  }
  for (const fn of ['pi1_memory_rpc_v1.read_dispatch(text,jsonb,jsonb)', 'pi1_memory_rpc_private_v1.run_read(text,jsonb,jsonb)', 'pi1_mgw_hook_v1.custom_access_token(jsonb)']) {
    assert.equal((await a.query("SELECT has_function_privilege($1,$2,'EXECUTE') AS yes", [role, fn])).rows[0].yes, false);
  }
  const flags = (await a.query(`SELECT n.nspname,p.proname,p.prosecdef,p.proconfig FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
    WHERE (n.nspname,p.proname) IN (('pi1_mgw_rpc_v1','read_dispatch'),('pi1_mgw_private_v1','run_managed_read'),('pi1_mgw_hook_v1','custom_access_token')) ORDER BY n.nspname`)).rows;
  assert.equal(flags.length, 3); for (const f of flags) { assert.deepEqual(f.proconfig, ['search_path=pg_catalog']); assert.equal(f.prosecdef, f.nspname !== 'pi1_mgw_rpc_v1'); }
  assert.equal((await a.query(`SELECT count(*)::int AS n FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
    CROSS JOIN LATERAL aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) x
    WHERE n.nspname IN ('pi1_mgw_rpc_v1','pi1_mgw_private_v1','pi1_mgw_hook_v1') AND x.grantee=0 AND x.privilege_type='EXECUTE'`)).rows[0].n, 0);
  const runtime = await db.client();
  try {
    await runtime.query('SET ROLE ' + role);
    await assert.rejects(runtime.query('SELECT pi1_mgw_hook_v1.custom_access_token($1)', [JSON.stringify({})]), e => e.code === '42501');
    await assert.rejects(runtime.query('SELECT * FROM pi1_mgw_control_v1.gateway'), e => e.code === '42501');
    await assert.rejects(runtime.query('UPDATE pi1_mgw_control_v1.gateway SET enabled=true'), e => e.code === '42501');
    await assert.rejects(runtime.query('SET ROLE pi1_mgw_hook_owner_v1'), e => e.code === '42501');
  } finally { await runtime.end(); }
  await a.query('BEGIN');
  try {
    await a.query("SET LOCAL pi1.managed_gateway_fixture='not-approved'");
    await assert.rejects(a.query(sql), e => e.message === 'MGW_FRESH_LOCAL_FIXTURE_REQUIRED');
  } finally { await a.query('ROLLBACK'); }
});

test('G03 one managed entry executes the unchanged get/search business SQL and real COMMIT, without merging gateway and user', async () => {
  await enroll(); const gateway = await issue();
  const r = request(); assert.deepEqual(ok(r, await read(r, { gateway })).item, expectedA());
  assert.notEqual(machine.subject, expectedA().owner_id); assert.notEqual(machine.subject, subjects.a);
  const first = search({ limit: 2 }), page = ok(first, await read(first, { gateway }));
  assert.equal(page.items.length, 2); assert.match(page.next_cursor, /^[A-Za-z0-9_-]{43}$/); assert.equal(await cursors(), 1);
  const next = search({ limit: 2, cursor: page.next_cursor }); assert.equal(ok(next, await read(next, { gateway })).items.length, 2);
  const hidden = request({ record: F.itemB }); const denied = await read(hidden, { gateway });
  assert.equal(denied.error.code, 'NOT_FOUND'); assert(validateExchange(hidden, denied).valid);
  await clean();
});

test('G04 the same unexpired claims stop after revocation; an old service session cannot obtain the replacement epoch', async () => {
  await enroll(); const old = await issue(); ok(request(), await read(request(), { gateway: old }));
  await admin().query("UPDATE pi1_mgw_control_v1.gateway SET state='revoked',credential_epoch=credential_epoch+1");
  assert(old.exp > Date.now() / 1000); await assert.rejects(read(request(), { gateway: old }), gateError);
  assert.equal((await issue()).role, 'authenticated');
  await admin().query(`UPDATE pi1_mgw_control_v1.gateway SET state='active',session_id=$1,generation=$2,credential_epoch=credential_epoch+1`,
    [machine.nextSession, machine.nextGeneration]);
  await assert.rejects(read(request(), { gateway: old }), gateError);
  assert.equal((await issue()).role, 'authenticated');
  const replacement = await issue(claims({ session_id: machine.nextSession }));
  assert.equal(replacement.pi1_gateway.credential_epoch, old.pi1_gateway.credential_epoch + 2);
  ok(request(), await read(request(), { gateway: replacement })); await clean();
});

test('G05 missing/malformed/foreign claims, wrong SQL role/method/profile and legacy direct calls cannot bypass the gate', async () => {
  await enroll(); const good = await issue(); const without = key => { const x = structuredClone(good); delete x[key]; return x; };
  const invalid = [without('pi1_gateway'), without('iss'), { ...good, role: 'authenticated' }, { ...good, role: 'service_role' },
    { ...good, iss: 'https://other.synthetic.invalid/auth/v1' }, { ...good, sub: subjects.a }, { ...good, session_id: S.sessionA },
    { ...good, aud: ['authenticated', 'other'] }, { ...good, is_anonymous: true }, { ...good, iat: good.exp + 10 },
    { ...good, exp: 1 }, { ...good, exp: good.iat + 301 }, { ...good, exp: '9999999999' },
    { ...good, pi1_gateway: { ...good.pi1_gateway, credential_epoch: String(good.pi1_gateway.credential_epoch) } },
    { ...good, pi1_gateway: { ...good.pi1_gateway, credential_epoch: good.pi1_gateway.credential_epoch + 1 } },
    { ...good, pi1_gateway: { ...good.pi1_gateway, generation: machine.nextGeneration } },
    { ...good, pi1_gateway: { ...good.pi1_gateway, extra_authority: true } }];
  for (const gateway of invalid) await assert.rejects(read(search(), { gateway, identity: { owner_id: F.ownerB } }), gateError);
  for (const raw of ['', '{"incomplete":', 'x'.repeat(8193)]) await assert.rejects(read(search(), { gateway: good, raw }), gateError);
  for (const asRole of ['authenticated', 'anon', 'service_role', null]) await assert.rejects(read(request(), { gateway: good, asRole }), e => e.code === '42501');
  await assert.rejects(read(request(), { gateway: good, method: 'GET' }), gateError);
  for (const isolation of ['repeatable read', 'serializable']) await assert.rejects(read(request(), { gateway: good, isolation }), gateError);
  await assert.rejects(read(request(), { gateway: good, id: 'supabase-https-rpc-read.v1-candidate' }), e => e.code === '22023' && e.message === 'MGW_PROFILE_REQUIRED');
  const c = await db.client();
  try {
    await prepare(c, good);
    await assert.rejects(c.query('SELECT pi1_memory_rpc_private_v1.run_read($1,$2::jsonb,$3::jsonb)',
      ['supabase-https-rpc-read.v1-candidate', JSON.stringify(userIdentity()), JSON.stringify(request())]), e => e.code === '42501');
    await c.query('ROLLBACK');
  } finally { await c.end(); }
  assert.equal(await cursors(), 0); await clean();
});

test('G06 current registry state/epoch/window and synthetic native-session projection are required beyond the role', async () => {
  const changes = [
    ["UPDATE pi1_mgw_control_v1.gateway SET enabled=false,credential_epoch=credential_epoch+1", []],
    ["UPDATE pi1_mgw_control_v1.gateway SET state='refresh_pending',credential_epoch=credential_epoch+1", []],
    ["UPDATE pi1_mgw_control_v1.gateway SET credential_epoch=credential_epoch+1", []],
    ["UPDATE pi1_mgw_control_v1.gateway SET valid_until=clock_timestamp()-interval '1 second',credential_epoch=credential_epoch+1", []],
    ["UPDATE pi1_mgw_native_fixture_v1.sessions SET active=false WHERE session_id=$1", [machine.session]],
    ["UPDATE pi1_mgw_native_fixture_v1.sessions SET expires_at=clock_timestamp()-interval '1 second' WHERE session_id=$1", [machine.session]],
    ["UPDATE pi1_mgw_native_fixture_v1.sessions SET subject=$1 WHERE session_id=$2", [subjects.a, machine.session]],
    ['DELETE FROM pi1_mgw_native_fixture_v1.sessions WHERE session_id=$1', [machine.session]],
  ];
  for (const [sql, parameters] of changes) {
    await admin().query("UPDATE pi1_mgw_control_v1.gateway SET enabled=true,state='active',credential_epoch=credential_epoch+1,valid_until=clock_timestamp()+interval '1 hour'");
    await admin().query(`INSERT INTO pi1_mgw_native_fixture_v1.sessions VALUES ($1,$2,true,clock_timestamp()+interval '1 hour')
      ON CONFLICT(session_id) DO UPDATE SET subject=excluded.subject,active=true,expires_at=excluded.expires_at`, [machine.session, machine.subject]);
    const gateway = await issue(); await admin().query(sql, parameters);
    await assert.rejects(read(search(), { gateway }), gateError);
  }
  assert.equal(await cursors(), 0); await clean();
});

test('G07 registry revocation is observed after lock waits, and a successful read holds its registry lock through COMMIT', async () => {
  await enroll(); let gateway = await issue(); const c = await db.client(); const h = await hookClient();
  try {
    await admin().query('BEGIN'); await admin().query("UPDATE pi1_mgw_control_v1.gateway SET state='revoked',credential_epoch=credential_epoch+1");
    await prepare(c, gateway);
    const reading = settled(readQuery(c, search()));
    const hooking = settled(h.query('SELECT pi1_mgw_hook_v1.custom_access_token($1::jsonb)::text AS body',
      [JSON.stringify({ user_id: machine.subject, claims: claims(), authentication_method: 'token_refresh' })]));
    await blocked(c.processID); await blocked(h.processID);
    await admin().query('COMMIT'); await rejectedPending(reading); await c.query('ROLLBACK');
    const hookResult = await hooking; assert(!hookResult.error); assert.equal(JSON.parse(hookResult.value.rows[0].body).claims.role, 'authenticated');
    await enroll(); gateway = await issue();
    await prepare(c, gateway); const result = await readQuery(c, request()); ok(request(), JSON.parse(result.rows[0].body));
    const writer = await db.cluster.connect('pi14_admin');
    try {
      let completed = false;
      const changing = settled(writer.query("UPDATE pi1_mgw_control_v1.gateway SET state='revoked',credential_epoch=credential_epoch+1").finally(() => { completed = true; }));
      await blocked(writer.processID); assert.equal(completed, false);
      assert.equal((await c.query('COMMIT')).command, 'COMMIT');
      const written = await changing; assert(!written.error); assert.equal(written.value.rowCount, 1);
    } finally { await writer.end(); }
    await assert.rejects(read(request(), { gateway }), gateError); await clean();
  } finally { await admin().query('ROLLBACK'); await c.end(); await h.end(); }
});

test('G08 final gateway recheck rejects native revocation or expiry during business-lock waits and rolls back cursor state', async () => {
  for (const cause of ['native-revoked', 'expired']) {
    await enroll();
    await admin().query('UPDATE pi1_mgw_native_fixture_v1.sessions SET active=true');
    const exp = Math.floor(Date.now() / 1000) + 3;
    const gateway = await issue(claims(cause === 'expired' ? { exp } : {}));
    const c = await db.client();
    try {
      await admin().query('BEGIN');
      await admin().query('SELECT owner_id FROM pi14_core.principals WHERE owner_id=$1 FOR UPDATE', [F.ownerA]);
      await prepare(c, gateway); const reading = settled(readQuery(c, search({ limit: 2 })));
      await blocked(c.processID); // Initial gateway gate passed; unchanged business SQL is now waiting on Owner.
      if (cause === 'native-revoked') await admin().query('UPDATE pi1_mgw_native_fixture_v1.sessions SET active=false WHERE session_id=$1', [machine.session]);
      else await delay(Math.max(0, exp * 1000 - Date.now() + 50));
      await admin().query('COMMIT'); await rejectedPending(reading); await c.query('ROLLBACK');
      assert.equal(await cursors(), 0); await clean();
    } finally { await admin().query('ROLLBACK'); await c.end(); }
  }
});

test('G09 local control cannot reset or regress epochs, and disable/re-enable does not revive old unexpired claims', async () => {
  await enroll(); const old = await issue(), epoch = old.pi1_gateway.credential_epoch;
  const epochError = e => e.code === '22023' && e.message === 'MGW_REGISTRY_EPOCH_ADVANCE_REQUIRED';
  for (const assignment of ["enabled=false", "state='revoked'", "valid_until=valid_until+interval '1 minute'",
    "generation='" + machine.nextGeneration + "'", "session_id='" + machine.nextSession + "'", 'credential_epoch=credential_epoch-1']) {
    await assert.rejects(admin().query('UPDATE pi1_mgw_control_v1.gateway SET ' + assignment), epochError);
  }
  for (const statement of ['DELETE FROM', 'TRUNCATE']) {
    await assert.rejects(admin().query(statement + ' pi1_mgw_control_v1.gateway'),
      e => e.code === '42501' && e.message === 'MGW_REGISTRY_RESET_FORBIDDEN');
  }
  assert.equal(await registryEpoch(), epoch); ok(request(), await read(request(), { gateway: old }));
  await admin().query('UPDATE pi1_mgw_control_v1.gateway SET enabled=false,credential_epoch=credential_epoch+1');
  await assert.rejects(read(request(), { gateway: old }), gateError);
  await assert.rejects(admin().query('UPDATE pi1_mgw_control_v1.gateway SET enabled=true'), epochError);
  await enroll(); assert(old.exp > Date.now() / 1000);
  await assert.rejects(read(request(), { gateway: old }), gateError);
  const current = await issue(); assert.equal(current.pi1_gateway.credential_epoch, epoch + 2);
  ok(request(), await read(request(), { gateway: current })); await clean();
});

test('G10 unrelated Hook calls preserve ordinary claims without waiting for a registry writer or receiving authority', async () => {
  await enroll(); const epoch = await registryEpoch();
  const inputs = [
    claims({ sub: subjects.a, session_id: S.sessionA }),
    claims({ session_id: machine.nextSession }),
    claims({ iss: 'https://other.synthetic.invalid/auth/v1' }),
  ].map(input => ({ ...input, user_metadata: { role, pi1_gateway: { credential_epoch: 99 } },
    pi1_gateway: { profile, generation: machine.generation, credential_epoch: 99 } }));
  const writerLock = async () => Number((await admin().query(`SELECT count(*)::int AS n FROM pg_locks
    WHERE pid=pg_backend_pid() AND locktype='advisory' AND classid=1446972231::oid AND objid=1::oid
      AND mode='ExclusiveLock' AND granted`)).rows[0].n);
  await admin().query('BEGIN');
  try {
    await admin().query("UPDATE pi1_mgw_control_v1.gateway SET state='revoked',credential_epoch=credential_epoch+1");
    assert.equal(await writerLock(), 1);
    for (const input of inputs) {
      const h = await hookClient();
      try {
        await h.query('BEGIN');
        // No wall-clock speed assertion: a wait on the still-held writer lock must fail, never be hidden.
        await h.query("SET LOCAL lock_timeout='250ms'");
        const r = await h.query('SELECT pi1_mgw_hook_v1.custom_access_token($1::jsonb)::text AS body',
          [JSON.stringify({ user_id: input.sub, claims: input, authentication_method: 'token_refresh' })]);
        const output = JSON.parse(r.rows[0].body).claims;
        assert.deepEqual(output, Object.fromEntries(Object.entries(input).filter(([key]) => key !== 'pi1_gateway')));
        assert.equal(output.role, 'authenticated'); assert.equal(output.pi1_gateway, undefined);
        assert.equal((await h.query("SELECT count(*)::int AS n FROM pg_locks WHERE pid=pg_backend_pid() AND locktype='advisory'")).rows[0].n, 0);
        assert.equal(await writerLock(), 1, 'MGW_UNRELATED_CALL_MUST_FINISH_BEFORE_WRITER_UNLOCKS');
      } finally { await h.query('ROLLBACK'); await h.end(); }
    }
  } finally { await admin().query('ROLLBACK'); }
  assert.equal(await registryEpoch(), epoch); // Neither ordinary calls nor the rolled-back writer changed registration.
  const gateway = await issue(); assert.equal(gateway.role, role);
  ok(request(), await read(request(), { gateway }));
  assert.equal(await cursors(), 0); await clean();
});

test('G11 the refresh-token-only Hook preserves client-bound ordinary claims without promotion or registry locks', async () => {
  await enroll(); const epoch = await registryEpoch();
  for (const clientId of [machine.nextSession, '', null, { id: machine.nextSession }]) {
    const input = claims({ client_id: clientId, scope: 'openid offline_access',
      pi1_gateway: { profile, generation: machine.generation, credential_epoch: epoch } });
    const h = await hookClient();
    try {
      await h.query('BEGIN');
      const r = await h.query('SELECT pi1_mgw_hook_v1.custom_access_token($1::jsonb)::text AS body',
        [JSON.stringify({ user_id: input.sub, claims: input, authentication_method: 'token_refresh' })]);
      const output = JSON.parse(r.rows[0].body).claims;
      assert.deepEqual(output, Object.fromEntries(Object.entries(input).filter(([key]) => key !== 'pi1_gateway')));
      assert.equal(output.role, 'authenticated'); assert.equal(output.pi1_gateway, undefined);
      assert.equal((await h.query("SELECT count(*)::int AS n FROM pg_locks WHERE pid=pg_backend_pid() AND locktype='advisory'")).rows[0].n, 0);
    } finally { await h.query('ROLLBACK'); await h.end(); }
  }
  assert.equal(await registryEpoch(), epoch);
  assert.equal((await issue(claims({ user_metadata: { client_id: machine.nextSession } }))).role, role);
  assert.equal(await cursors(), 0); await clean();
});

test('G12 client_id presence cannot enter the gateway RPC, including before caller-supplied user identity is interpreted', async () => {
  await enroll(); const gateway = await issue(), epoch = await registryEpoch();
  for (const clientId of [machine.nextSession, '', null, { id: machine.nextSession }]) {
    for (const identity of [userIdentity(), { owner_id: F.ownerB }]) {
      await assert.rejects(read(search({ limit: 2 }), { gateway: { ...gateway, client_id: clientId }, identity }), gateError);
      assert.equal(await cursors(), 0); await clean();
    }
  }
  assert.equal(await registryEpoch(), epoch);
  ok(request(), await read(request(), { gateway }));
  assert.equal(await cursors(), 0); await clean();
});

test('G13 registration cannot raise the gateway lifetime ceiling above 300 seconds; smaller limits and ordinary claims remain intact', async () => {
  await enroll();
  const registry = async () => (await admin().query('SELECT to_jsonb(g)::text AS body FROM pi1_mgw_control_v1.gateway g')).rows[0].body;
  for (const ttl of [3600, 301]) {
    const before = await registry();
    const attempt = await settled(admin().query('UPDATE pi1_mgw_control_v1.gateway SET max_token_seconds=$1,credential_epoch=credential_epoch+1', [ttl]));
    if (!attempt.error) {
      // Red-path diagnostic only: legacy SQL really issues long claims AND lets them complete the RPC, then must fail.
      const input = claims(); input.exp = input.iat + 3600;
      const unsafe = await issue(input);
      ok(request(), await read(request(), { gateway: unsafe }));
      assert.fail('MGW_UNSUPPORTED_TTL_ACCEPTED_HOOK_' + (unsafe.exp - unsafe.iat) + '_SECONDS_RPC_OK');
    }
    assert.equal(attempt.error.code, '23514');
    assert.equal(attempt.error.constraint, 'gateway_max_token_seconds_check');
    assert.equal(await registry(), before, 'MGW_REJECTED_TTL_MUST_NOT_CHANGE_REGISTRATION_OR_EPOCH');
    assert.equal(await cursors(), 0); await clean();
  }
  for (const ttl of [60, 300]) {
    await admin().query('UPDATE pi1_mgw_control_v1.gateway SET max_token_seconds=$1,credential_epoch=credential_epoch+1', [ttl]);
    const epoch = await registryEpoch();
    for (const upstreamTtl of [120, 3600]) {
      const input = claims(); input.exp = input.iat + upstreamTtl;
      const gateway = await issue(input);
      assert.equal(gateway.role, role); assert.equal(gateway.exp - gateway.iat, Math.min(ttl, upstreamTtl));
      assert(gateway.exp - gateway.iat <= 300);
      assert.deepEqual(gateway.pi1_gateway, { profile, generation: machine.generation, credential_epoch: epoch });
      ok(request(), await read(request(), { gateway }));
      await assert.rejects(read(search({ limit: 2 }), { gateway: { ...gateway, exp: gateway.iat + ttl + 1 } }), gateError);
      assert.equal(await cursors(), 0); await clean();
    }
  }
  const ordinary = claims({ sub: subjects.a, session_id: S.sessionA }); ordinary.exp = ordinary.iat + 3600;
  const before = await registry(); assert.deepEqual(await issue(ordinary), ordinary);
  assert.equal(await registry(), before); assert.equal(await cursors(), 0); await clean();
});
