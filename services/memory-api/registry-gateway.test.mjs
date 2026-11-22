/** SEPARATELY APPROVED LOCAL CANDIDATE. Actual PG, synthetic claims; NOT Auth, HTTP or B evidence. */
import { test as nodeTest, before, beforeEach, afterEach, after } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { randomBytes } from 'node:crypto';
import { createRequire } from 'node:module';
import { setTimeout as delay } from 'node:timers/promises';
import { start, reset, networkDenials, issuer, subjects, clients, F, S, expectedA } from './sql-fixtures.mjs';
import { request, search } from '../../contracts/identity/read-api-fixtures.mjs';
import { validateExchange } from '../../contracts/memory-api/validate.mjs';

assert.equal(process.env.PI1_REGISTRY_GATEWAY_TEST, 'fresh-registry-authority-only-v1', 'USE_REGISTRY_GATEWAY_RUNNER');
assert.equal(process.env.HOME, os.tmpdir());
const owned = os.tmpdir(), markerPath = path.join(owned, 'owned-by-registry-gateway-runner');
assert.match(path.basename(owned), /^memory-rgw-[A-Za-z0-9]+$/);
const ownedStat = fs.lstatSync(owned), markerStat = fs.lstatSync(markerPath);
assert(ownedStat.isDirectory() && ownedStat.uid === process.getuid() && (ownedStat.mode & 0o777) === 0o700);
assert(markerStat.isFile() && markerStat.uid === process.getuid() && (markerStat.mode & 0o777) === 0o600);
assert.match(fs.readFileSync(markerPath, 'utf8'), /^[0-9a-f]{48}$/);
const { Client } = createRequire(new URL('../../contracts/postgres/package.json', import.meta.url))('pg');
const test = (name, fn) => nodeTest(name, { timeout: 15000 }, fn);
const profile = 'supabase-auth-registry-read.v1-local-candidate', role = 'pi1_memory_rpc_gateway_v1';
const oldProfile = 'supabase-auth-managed-read.v1-candidate';
const machine = Object.freeze({ subject: F.id(26001), session: F.id(26002), generation: F.id(26003),
  nextSession: F.id(26004), nextGeneration: F.id(26005) });
const sql = fs.readFileSync(new URL('./sql/registry-gateway-fixture.sql', import.meta.url), 'utf8');
const bindingTables = ['pi14_fixture.bindings', 'pi15_control.bound_sessions', 'pi1_memory_rpc_control_v1.bound_clients'];
const hookClients = new Set();
const scope = Object.freeze({ profile, authority: 'project_registry', native_eligibility_checked: false,
  gateway_jwt_signature_verified: false, user_jwt_signature_verified: false, auth_signed: false,
  auth_started: false, postgrest_started: false, http_tested: false, cloud_access: false,
  production_profile_wired: false, hosted_admission: false, duration_bound_proven: false, old_b_repaired: false });
let db, hookPassword, bindingBaseline;
const admin = () => db.cluster.admin;
const clock = async () => Number((await admin().query('SELECT extract(epoch FROM clock_timestamp())::text AS n')).rows[0].n);
const registry = async () => (await admin().query('SELECT to_jsonb(g)::text AS body FROM pi1_rgw_control_v1.gateway g')).rows[0]?.body ?? null;
const epoch = async () => JSON.parse(await registry()).credential_epoch;
const cursors = async () => (await admin().query('SELECT count(*)::int AS n FROM pi1_memory_rpc_control_v1.cursors')).rows[0].n;
const gateError = e => e.code === '42501' && e.message === 'RGW_GATEWAY_REJECTED';
const hookError = e => e.code === '22023' && e.message === 'RGW_HOOK_REJECTED';
const settled = p => p.then(value => ({ value }), error => ({ error }));
function userIdentity() {
  const now = Math.floor(Date.now() / 1000);
  return { issuer, subject: subjects.a, session_id: S.sessionA, issued_at: now - 2, expires_at: now + 240 };
}
function claims(changes = {}) {
  const now = Math.floor(Date.now() / 1000);
  return { iss: issuer, sub: machine.subject, session_id: machine.session, aud: 'authenticated', role: 'authenticated',
    iat: now - 2, exp: now + 1800, aal: 'aal1', is_anonymous: false, app_metadata: {}, user_metadata: {}, ...changes };
}
async function hookClient() {
  const c = new Client({ host: admin().connectionParameters.host, port: 5432, database: 'postgres', user: 'supabase_auth_admin',
    password: hookPassword, ssl: false, sslnegotiation: 'postgres', replication: false, options: '-c search_path=pg_catalog',
    client_encoding: 'UTF8', application_name: 'rgw-hook-synthetic', connectionTimeoutMillis: 4000,
    statement_timeout: 8000, query_timeout: 10000 });
  c.on('error', () => {}); hookClients.add(c); c.once('end', () => hookClients.delete(c)); await c.connect(); return c;
}
const hookQuery = (c, input, eventChanges = {}) => c.query('SELECT pi1_rgw_hook_v1.custom_access_token($1::jsonb)::text AS body',
  [JSON.stringify({ user_id: input.sub, claims: input, authentication_method: 'token_refresh', ...eventChanges })]);
async function issueClaims(input = claims(), eventChanges) {
  const c = await hookClient();
  try { return JSON.parse((await hookQuery(c, input, eventChanges)).rows[0].body).claims; }
  finally { await c.end(); }
}
async function register({ enabled = false, state = 'isolated' } = {}) {
  await admin().query(`INSERT INTO pi1_rgw_control_v1.gateway(issuer,subject,session_id,generation,credential_epoch,enabled,state,valid_from,valid_until)
    VALUES ($1,$2,$3,$4,1,$5,$6,clock_timestamp()-interval '1 minute',clock_timestamp()+interval '1 hour')
    ON CONFLICT(singleton) DO UPDATE SET issuer=excluded.issuer,subject=excluded.subject,session_id=excluded.session_id,
      generation=excluded.generation,credential_epoch=gateway.credential_epoch+1,enabled=excluded.enabled,state=excluded.state,
      valid_from=excluded.valid_from,valid_until=excluded.valid_until,max_token_seconds=300`,
    [issuer, machine.subject, machine.session, machine.generation, enabled, state]);
}
const activate = () => register({ enabled: true, state: 'active' });
async function prepare(c, input, { asRole = role, method = 'POST', isolation = 'read committed', raw } = {}) {
  assert([role, 'authenticated', 'anon', 'service_role', null].includes(asRole));
  assert(['read committed', 'repeatable read', 'serializable'].includes(isolation));
  await c.query('BEGIN ISOLATION LEVEL ' + isolation);
  if (asRole) await c.query('SET LOCAL ROLE ' + asRole);
  await c.query("SELECT set_config('request.method',$1,true),set_config('request.jwt.claims',$2,true)",
    [method, raw !== undefined ? raw : (input === null ? '' : JSON.stringify(input))]);
}
const readQuery = (c, input, identity = userIdentity(), id = profile) => c.query(
  'SELECT pi1_rgw_rpc_v1.read_dispatch($1,$2::jsonb,$3::jsonb)::text AS body',
  [id, JSON.stringify(identity), JSON.stringify(input)]);
async function read(input = request(), { gateway, identity, id = profile, ...options } = {}) {
  const c = await db.client(); let commitAttempted = false;
  try {
    await prepare(c, gateway === undefined ? await issueClaims() : gateway, options);
    const result = await readQuery(c, input, identity ?? userIdentity(), id);
    commitAttempted = true;
    assert.equal((await c.query('COMMIT')).command, 'COMMIT');
    return JSON.parse(result.rows[0].body); // THIS local test returns only after an observed real COMMIT.
  } catch (e) {
    if (!commitAttempted) assert.equal((await c.query('ROLLBACK')).command, 'ROLLBACK');
    throw e; // No retry, success or rollback claim after an unknown COMMIT.
  } finally { await c.end(); }
}
function ok(input, out) { assert.equal(out.status, 'ok'); assert(validateExchange(input, out).valid); return out.data; }
function businessError(input, out, code) {
  assert.equal(out.status, 'error'); assert.equal(out.error.code, code); assert(validateExchange(input, out).valid);
}
async function bindings() {
  const rows = [];
  for (const table of bindingTables) rows.push((await admin().query('SELECT to_jsonb(b)::text AS body FROM ' + table + ' b ORDER BY 1')).rows);
  return rows;
}
async function resetBusiness() {
  await reset(db); bindingBaseline = await bindings(); assert.deepEqual(bindingBaseline.map(rows => rows.length), [4, 0, 0]);
  assert(bindingBaseline[0].every(({ body }) => JSON.parse(body).session_login === 'pi14_admin'));
}
async function cleanBindings() {
  assert.deepEqual(await bindings(), bindingBaseline, 'RGW_ALL_ORIGINAL_BINDINGS_MUST_BE_UNCHANGED');
  for (const table of bindingTables) assert.equal((await admin().query("SELECT count(*)::int AS n FROM " + table + " WHERE session_login='authenticator'")).rows[0].n, 0);
}
async function blockedBy(pid, blocker) {
  const until = performance.now() + 1500;
  while (performance.now() < until) {
    if ((await admin().query('SELECT $2::int=ANY(pg_blocking_pids($1::int)) AS yes', [pid, blocker])).rows[0].yes) return;
    await delay(5);
  }
  assert.fail('RGW_EXPECTED_SPECIFIC_OWNED_LOCK_WAIT');
}
const lockHeld = async c => (await admin().query(`SELECT EXISTS(SELECT 1 FROM pg_locks
  WHERE pid=$1 AND locktype='advisory' AND classid=1446972231::oid AND objid=2::oid AND objsubid=2
    AND mode='ShareLock' AND granted) AS yes`, [c.processID])).rows[0].yes;
async function expire(exp) {
  await admin().query('SELECT pg_sleep(GREATEST(0,$1::numeric-extract(epoch FROM clock_timestamp())+0.05)::double precision)', [exp]);
  assert(await clock() >= exp, 'RGW_PG_CLOCK_EXPIRY_NOT_OBSERVED');
}

before(async () => {
  db = await start();
  await admin().query("SET pi1.registry_gateway_fixture='fresh-registry-authority-only-v1'");
  await admin().query(sql);
  hookPassword = randomBytes(24).toString('hex'); assert.match(hookPassword, /^[0-9a-f]{48}$/);
  await admin().query("ALTER ROLE supabase_auth_admin LOGIN PASSWORD '" + hookPassword + "'");
  console.log('REGISTRY_GATEWAY_LOCAL_META ' + JSON.stringify({ ...scope, engine: db.cluster.engine, ...db.cluster.settings,
    claims_source: 'synthetic Hook event and SET LOCAL; NOT JWT verification', native_schema_installed: false }));
});
beforeEach(async () => { await resetBusiness(); if (await registry()) await register(); });
afterEach(cleanBindings);
after(async () => {
  for (const c of hookClients) await c.end();
  if (db) await db.close();
  assert.equal(hookClients.size, 0); assert.equal(networkDenials(), 0);
  console.log('REGISTRY_GATEWAY_LOCAL_CLEAN ' + JSON.stringify({ ...scope, hook_connections: 0, network_denials: networkDenials() }));
});

test('RG01 no registration and default-isolated registration cannot promote; ordinary metadata is not authority', async () => {
  assert.equal(await registry(), null, 'FRESH_INSTALL_MUST_HAVE_NO_REGISTRATION');
  assert.equal((await issueClaims()).role, 'authenticated'); await assert.rejects(read(), gateError);
  // Exercise actual column defaults rather than a helper that explicitly supplies disabled/isolated.
  await admin().query(`INSERT INTO pi1_rgw_control_v1.gateway(issuer,subject,session_id,generation,credential_epoch,valid_from,valid_until)
    VALUES ($1,$2,$3,$4,1,clock_timestamp()-interval '1 minute',clock_timestamp()+interval '1 hour')`,
    [issuer, machine.subject, machine.session, machine.generation]);
  const g = JSON.parse(await registry()); assert.equal(g.enabled, false); assert.equal(g.state, 'isolated'); assert.equal(g.max_token_seconds, 300);
  assert.equal((await issueClaims()).role, 'authenticated'); await assert.rejects(read(), gateError);
  await activate();
  const ordinary = claims({ sub: subjects.a, session_id: S.sessionA, pi1_gateway: { profile: oldProfile },
    pi1_registry_gateway: { profile, authority: 'project_registry' },
    user_metadata: { role, pi1_registry_gateway: { profile } }, app_metadata: { role } });
  const expected = structuredClone(ordinary); delete expected.pi1_registry_gateway; delete expected.pi1_gateway;
  assert.deepEqual(await issueClaims(ordinary), expected);
  for (const change of [{ sub: subjects.a }, { session_id: machine.nextSession }, { iss: 'https://foreign.invalid/auth/v1' }]) {
    assert.equal((await issueClaims(claims(change))).role, 'authenticated');
  }
  assert.equal(await cursors(), 0);
});

test('RG02 Hook binds a distinct profile and registry tuple; lifetime is capped by 300, tighter TTL and registration', async () => {
  await activate(); const input = claims(), out = await issueClaims(input);
  assert.deepEqual(out, { ...input, role, exp: input.iat + 300,
    pi1_registry_gateway: { profile, authority: 'project_registry', generation: machine.generation, credential_epoch: await epoch() } });
  for (const ttl of [59, 301, 3600]) {
    const before = await registry();
    await assert.rejects(admin().query('UPDATE pi1_rgw_control_v1.gateway SET max_token_seconds=$1,credential_epoch=credential_epoch+1', [ttl]), e => e.code === '23514');
    assert.equal(await registry(), before);
  }
  await admin().query('UPDATE pi1_rgw_control_v1.gateway SET max_token_seconds=60,credential_epoch=credential_epoch+1');
  const shorter = claims(); assert.equal((await issueClaims(shorter)).exp, shorter.iat + 60);
  await admin().query("UPDATE pi1_rgw_control_v1.gateway SET valid_until=clock_timestamp()+interval '25 seconds',credential_epoch=credential_epoch+1");
  const capped = await issueClaims();
  assert.equal(capped.exp, Math.floor(Date.parse(JSON.parse(await registry()).valid_until) / 1000));
  ok(request(), await read(request(), { gateway: capped }));
  for (const change of [{ role }, { is_anonymous: true }, { aud: ['authenticated', 'other'] }, { exp: 1 }, { iat: input.exp + 1 }, { exp: '9999999999' }]) {
    await assert.rejects(issueClaims(claims(change)), hookError);
  }
  await assert.rejects(issueClaims(claims(), { user_id: subjects.a }), hookError);
  for (const client_id of ['', null, false, 0, {}, [], F.id(26009)]) {
    const client = claims({ client_id }); assert.deepEqual(await issueClaims(client), client);
  }
});

test('RG03 local ACLs isolate control and Hook; no native/B schemas or ungated legacy entry are available', async () => {
  const a = admin();
  for (const name of [role, 'pi1_memory_rpc_executor_v1', 'pi1_rgw_hook_owner_v1']) {
    assert.deepEqual((await a.query('SELECT rolcanlogin,rolsuper,rolbypassrls,rolcreaterole,rolcreatedb FROM pg_roles WHERE rolname=$1', [name])).rows[0],
      { rolcanlogin: false, rolsuper: false, rolbypassrls: false, rolcreaterole: false, rolcreatedb: false });
  }
  for (const who of ['anon', 'authenticated', 'service_role', 'supabase_auth_admin']) {
    assert.equal((await a.query("SELECT has_function_privilege($1,'pi1_rgw_rpc_v1.read_dispatch(text,jsonb,jsonb)','EXECUTE') AS yes", [who])).rows[0].yes, false);
  }
  for (const who of [role, 'supabase_auth_admin', 'pi1_rgw_hook_owner_v1', 'pi1_memory_rpc_executor_v1']) {
    for (const privilege of ['INSERT', 'UPDATE', 'DELETE', 'TRUNCATE']) assert.equal((await a.query(
      "SELECT has_table_privilege($1,'pi1_rgw_control_v1.gateway',$2) AS yes", [who, privilege])).rows[0].yes, false);
  }
  assert.equal((await a.query("SELECT has_table_privilege($1,'pi1_rgw_control_v1.gateway','SELECT') AS yes", [role])).rows[0].yes, false);
  for (const fn of ['pi1_memory_rpc_v1.read_dispatch(text,jsonb,jsonb)', 'pi1_memory_rpc_private_v1.run_read(text,jsonb,jsonb)',
    'pi1_rgw_hook_v1.custom_access_token(jsonb)', 'pi1_rgw_private_v1.assert_gateway()']) {
    assert.equal((await a.query("SELECT has_function_privilege($1,$2,'EXECUTE') AS yes", [role, fn])).rows[0].yes, false);
  }
  assert.deepEqual((await a.query("SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE oid='pi1_rgw_control_v1.gateway'::regclass")).rows[0],
    { relrowsecurity: true, relforcerowsecurity: true });
  const functions = (await a.query(`SELECT n.nspname,p.prosecdef,p.proconfig FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
    WHERE (n.nspname,p.proname) IN (('pi1_rgw_rpc_v1','read_dispatch'),('pi1_rgw_private_v1','run_registry_read'),('pi1_rgw_hook_v1','custom_access_token'))`)).rows;
  assert.equal(functions.length, 3);
  for (const f of functions) { assert.deepEqual(f.proconfig, ['search_path=pg_catalog']); assert.equal(f.prosecdef, f.nspname !== 'pi1_rgw_rpc_v1'); }
  assert.equal((await a.query(`SELECT count(*)::int AS n FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
    CROSS JOIN LATERAL aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) x
    WHERE n.nspname IN ('pi1_rgw_rpc_v1','pi1_rgw_private_v1','pi1_rgw_hook_v1') AND x.grantee=0 AND x.privilege_type='EXECUTE'`)).rows[0].n, 0);
  for (const name of ['auth', 'pi1_mgw_rpc_v1', 'pi1_mgw_native_fixture_v1']) assert.equal((await a.query('SELECT to_regnamespace($1) AS n', [name])).rows[0].n, null);
  const c = await db.client();
  try {
    await c.query('SET ROLE ' + role);
    for (const query of ['SELECT * FROM pi1_rgw_control_v1.gateway', 'UPDATE pi1_rgw_control_v1.gateway SET enabled=true',
      "SELECT pi1_rgw_hook_v1.custom_access_token('{}')", 'SET ROLE pi1_rgw_hook_owner_v1']) await assert.rejects(c.query(query), e => e.code === '42501');
  } finally { await c.end(); }
  for (const mark of ['not-approved', 'fresh-registry-authority-only-v1']) {
    await a.query('BEGIN');
    try {
      await a.query("SELECT set_config('pi1.registry_gateway_fixture',$1,true)", [mark]);
      await assert.rejects(a.query(sql), e => e.message === 'RGW_FRESH_LOCAL_FIXTURE_REQUIRED');
    } finally { await a.query('ROLLBACK'); }
  }
});

test('RG04 new entry reuses unchanged get/search, pagination and Owner isolation without merging service and user', async () => {
  await activate(); const gateway = await issueClaims(), r = request();
  assert.deepEqual(ok(r, await read(r, { gateway })).item, expectedA());
  assert.notEqual(machine.subject, subjects.a); assert.notEqual(machine.subject, expectedA().owner_id);
  const first = search({ limit: 2 }), page = ok(first, await read(first, { gateway }));
  assert.equal(page.items.length, 2); assert.match(page.next_cursor, /^[A-Za-z0-9_-]{43}$/); assert.equal(await cursors(), 1);
  const next = search({ limit: 2, cursor: page.next_cursor }); assert.equal(ok(next, await read(next, { gateway })).items.length, 2);
  const hidden = request({ record: F.itemB }); businessError(hidden, await read(hidden, { gateway }), 'NOT_FOUND');
  businessError(r, await read(r, { gateway, identity: { ...userIdentity(), subject: machine.subject, session_id: machine.session } }), 'UNAUTHENTICATED');
  await admin().query('UPDATE pi14_core.grants SET actions=ARRAY[\'read\'] WHERE grant_id=$1', [F.grantA]);
  const find = search(); businessError(find, await read(find, { gateway }), 'FORBIDDEN');
});

test('RG05 malformed/mixed-profile claims, unsupported clients, wrong transport or unavailable registry fail closed before identity', async () => {
  await activate(); const good = await issueClaims();
  const without = key => { const out = structuredClone(good); delete out[key]; return out; };
  const invalid = [null, without('iss'), without('sub'), without('session_id'), without('pi1_registry_gateway'),
    { ...good, iss: 'https://other.invalid/auth/v1' }, { ...good, sub: subjects.a }, { ...good, session_id: machine.nextSession },
    { ...good, role: 'service_role' }, { ...good, aud: ['authenticated', 'other'] }, { ...good, is_anonymous: true },
    { ...good, iat: good.exp + 1 }, { ...good, exp: 1 }, { ...good, exp: good.iat + 301 }, { ...good, exp: '9999999999' },
    { ...good, pi1_gateway: { profile: oldProfile } },
    ...['', null, false, 0, {}, [], F.id(26009)].map(client_id => ({ ...good, client_id })),
    ...[{ profile: oldProfile }, { authority: 'native_final_check' }, { generation: machine.nextGeneration },
      { credential_epoch: String(await epoch()) }, { credential_epoch: await epoch() + 1 }, { extra: true }]
      .map(proof => ({ ...good, pi1_registry_gateway: { ...good.pi1_registry_gateway, ...proof } }))];
  for (const gateway of invalid) await assert.rejects(read(search(), { gateway, identity: { owner_id: F.ownerB } }), gateError);
  for (const raw of ['', '{"incomplete":', 'null', '[]', 'x'.repeat(8193)]) await assert.rejects(read(search(), { gateway: good, raw }), gateError);
  for (const asRole of [null, 'anon', 'authenticated', 'service_role']) await assert.rejects(read(request(), { gateway: good, asRole }), e => e.code === '42501');
  await assert.rejects(read(request(), { gateway: good, method: 'GET' }), gateError);
  for (const isolation of ['repeatable read', 'serializable']) await assert.rejects(read(request(), { gateway: good, isolation }), gateError);
  for (const id of [oldProfile, 'supabase-https-rpc-read.v1-candidate', null]) await assert.rejects(read(request(), { gateway: good, id }),
    e => e.code === '22023' && e.message === 'RGW_PROFILE_REQUIRED');
  await admin().query('REVOKE SELECT ON pi1_rgw_control_v1.gateway FROM pi1_memory_rpc_executor_v1');
  try { await assert.rejects(read(search(), { gateway: good }), e => e.code === '42501'); }
  finally { await admin().query('GRANT SELECT ON pi1_rgw_control_v1.gateway TO pi1_memory_rpc_executor_v1'); }
  assert.equal(await cursors(), 0);
});

test('RG06 trusted registry revocation/replacement rejects old unexpired claims; epochs cannot regress or revive', async () => {
  await activate(); const old = await issueClaims(); ok(request(), await read(request(), { gateway: old }));
  const guardError = e => e.code === '22023' && e.message === 'RGW_REGISTRY_EPOCH_ADVANCE_REQUIRED';
  for (const assignment of ["enabled=false", "state='revoked'", "valid_until=valid_until+interval '1 minute'",
    'max_token_seconds=60', "generation='" + machine.nextGeneration + "'", 'credential_epoch=credential_epoch-1']) {
    const before = await registry(); await assert.rejects(admin().query('UPDATE pi1_rgw_control_v1.gateway SET ' + assignment), guardError);
    assert.equal(await registry(), before);
  }
  for (const query of ['DELETE FROM pi1_rgw_control_v1.gateway', 'TRUNCATE pi1_rgw_control_v1.gateway']) {
    await assert.rejects(admin().query(query), e => e.code === '42501' && e.message === 'RGW_REGISTRY_RESET_FORBIDDEN');
  }
  await admin().query("UPDATE pi1_rgw_control_v1.gateway SET state='revoked',credential_epoch=credential_epoch+1");
  assert(await clock() < old.exp); await assert.rejects(read(request(), { gateway: old }), gateError);
  assert.equal((await issueClaims()).role, 'authenticated');
  await admin().query(`UPDATE pi1_rgw_control_v1.gateway SET state='active',session_id=$1,generation=$2,credential_epoch=credential_epoch+1`,
    [machine.nextSession, machine.nextGeneration]);
  assert.equal((await issueClaims()).role, 'authenticated'); await assert.rejects(read(request(), { gateway: old }), gateError);
  const replacement = await issueClaims(claims({ session_id: machine.nextSession }));
  assert.equal(replacement.pi1_registry_gateway.credential_epoch, old.pi1_registry_gateway.credential_epoch + 2);
  ok(request(), await read(request(), { gateway: replacement }));
  for (const assignment of ["enabled=false", "state='isolated'", "state='refresh_pending'", "state='revoked'",
    "valid_from=clock_timestamp()+interval '10 minutes'", "valid_until=clock_timestamp()-interval '1 second'"]) {
    await activate(); const current = await issueClaims();
    await admin().query('UPDATE pi1_rgw_control_v1.gateway SET ' + assignment + ',credential_epoch=credential_epoch+1');
    await assert.rejects(read(request(), { gateway: current }), gateError);
    // Host-only synthetic fault input: match the NEW epoch so the state/window checks are independently necessary.
    // This is neither a newly signed JWT nor an authority available to a real caller.
    const matchingEpoch = { ...current, pi1_registry_gateway: { ...current.pi1_registry_gateway, credential_epoch: await epoch() } };
    await assert.rejects(read(search(), { gateway: matchingEpoch }), gateError);
    assert.equal((await issueClaims()).role, 'authenticated'); assert.equal(await cursors(), 0);
  }
  await activate(); await assert.rejects(read(request(), { gateway: old }), gateError); assert(await clock() < old.exp);
});

test('RG07 a registry writer that commits first makes waiting RPC and matching Hook reread and reject', async () => {
  await activate(); const gateway = await issueClaims(), before = await registry();
  const writer = await db.cluster.connect('pi14_admin'), c = await db.client(), h = await hookClient();
  try {
    await writer.query('BEGIN');
    await writer.query("UPDATE pi1_rgw_control_v1.gateway SET state='revoked',credential_epoch=credential_epoch+1");
    await prepare(c, gateway); const reading = settled(readQuery(c, search({ limit: 2 })));
    const hooking = settled(hookQuery(h, claims()));
    await blockedBy(c.processID, writer.processID); await blockedBy(h.processID, writer.processID);
    assert.equal(await registry(), before); assert.equal(await cursors(), 0);
    assert.equal((await writer.query('COMMIT')).command, 'COMMIT');
    const rejected = await reading; assert(rejected.error && gateError(rejected.error));
    assert.equal((await c.query('ROLLBACK')).command, 'ROLLBACK');
    const hook = await hooking; assert(!hook.error); assert.equal(JSON.parse(hook.value.rows[0].body).claims.role, 'authenticated');
    await assert.rejects(read(request(), { gateway }), gateError); assert.equal(await cursors(), 0);
  } finally { await writer.end(); await c.end(); await h.end(); }
});

test('RG08 a reader retains its registry lock after function return; revocation becomes effective only after its COMMIT', async () => {
  await activate(); const gateway = await issueClaims(), before = JSON.parse(await registry());
  const c = await db.client(), writer = await db.cluster.connect('pi14_admin'), input = search({ limit: 2 });
  try {
    await prepare(c, gateway); const page = ok(input, JSON.parse((await readQuery(c, input)).rows[0].body));
    assert.match(page.next_cursor, /^[A-Za-z0-9_-]{43}$/); assert.equal(await cursors(), 0); assert.equal(await lockHeld(c), true);
    await writer.query('BEGIN');
    const changing = settled(writer.query("UPDATE pi1_rgw_control_v1.gateway SET state='revoked',credential_epoch=credential_epoch+1"));
    await blockedBy(writer.processID, c.processID); assert.deepEqual(JSON.parse(await registry()), before);
    assert.equal((await c.query('COMMIT')).command, 'COMMIT'); assert.equal(await cursors(), 1);
    const written = await changing; assert(!written.error); assert.equal(written.value.rowCount, 1);
    assert.deepEqual(JSON.parse(await registry()), before, 'UNCOMMITTED_REVOCATION_IS_NOT_A_STOP_RECEIPT');
    assert.equal((await writer.query('COMMIT')).command, 'COMMIT');
    assert.deepEqual(JSON.parse(await registry()), { ...before, state: 'revoked', credential_epoch: before.credential_epoch + 1 });
    await assert.rejects(read(request(), { gateway }), gateError); assert.equal(await lockHeld(c), false); assert.equal(await cursors(), 1);
  } finally { await c.end(); await writer.end(); }
});

test('RG09 changing gateway authority does not bypass user session, Client or Grant revocation during business lock waits', async () => {
  await activate(); const gateway = await issueClaims();
  for (const [change, parameters, code] of [
    ["UPDATE pi15_control.sessions SET state='revoked' WHERE issuer=$1 AND session_id=$2", [issuer, S.sessionA], 'UNAUTHENTICATED'],
    ["UPDATE pi1_memory_rpc_control_v1.clients SET state='retired' WHERE client_id=$1", [clients.a], 'UNAUTHENTICATED'],
    ["UPDATE pi14_core.grants SET state='revoked' WHERE grant_id=$1", [F.grantA], 'FORBIDDEN'],
  ]) {
    await resetBusiness(); const c = await db.client(), writer = await db.cluster.connect('pi14_admin'), input = search({ limit: 2 });
    try {
      await writer.query('BEGIN'); await writer.query('SELECT 1 FROM pi14_core.principals WHERE owner_id=$1 FOR UPDATE', [F.ownerA]);
      await prepare(c, gateway); const reading = settled(readQuery(c, input));
      await blockedBy(c.processID, writer.processID); assert.equal(await lockHeld(c), true);
      await writer.query(change, parameters); assert.equal((await writer.query('COMMIT')).command, 'COMMIT');
      const result = await reading; assert(!result.error); businessError(input, JSON.parse(result.value.rows[0].body), code);
      assert.equal((await c.query('COMMIT')).command, 'COMMIT'); assert.equal(await cursors(), 0); await cleanBindings();
    } finally { await c.end(); await writer.end(); }
  }
});

test('RG10 expiry during business work still fails the final gateway check and rolls back the unpublished cursor', async () => {
  await activate(); const exp = Math.floor(await clock()) + 3, gateway = await issueClaims(claims({ exp }));
  const c = await db.client(), writer = await db.cluster.connect('pi14_admin');
  try {
    await writer.query('BEGIN'); await writer.query('SELECT 1 FROM pi14_core.principals WHERE owner_id=$1 FOR UPDATE', [F.ownerA]);
    await prepare(c, gateway); const reading = settled(readQuery(c, search({ limit: 2 })));
    await blockedBy(c.processID, writer.processID); assert.equal(await lockHeld(c), true); assert(await clock() < exp);
    await expire(exp); assert.equal((await writer.query('COMMIT')).command, 'COMMIT');
    const result = await reading; assert(result.error && gateError(result.error));
    assert.equal((await c.query('ROLLBACK')).command, 'ROLLBACK'); assert.equal(await cursors(), 0);
    await assert.rejects(read(request(), { gateway }), gateError);
  } finally { await c.end(); await writer.end(); }
});

test('RG11 post-final-check expiry is an explicitly permitted in-flight window, NOT currentness through COMMIT', async () => {
  await activate(); const exp = Math.floor(await clock()) + 3, gateway = await issueClaims(claims({ exp }));
  const c = await db.client(), input = search({ limit: 2 });
  try {
    await prepare(c, gateway); const page = ok(input, JSON.parse((await readQuery(c, input)).rows[0].body));
    assert.match(page.next_cursor, /^[A-Za-z0-9_-]{43}$/); assert(await clock() < exp);
    assert.equal(await cursors(), 0); assert.equal(await lockHeld(c), true);
    await expire(exp); assert.equal((await c.query('COMMIT')).command, 'COMMIT'); assert.equal(await cursors(), 1);
    await assert.rejects(read(request(), { gateway }), gateError); assert.equal(await cursors(), 1);
  } finally { await c.end(); }
});

test('RG12 unrelated ordinary Hook events do not wait behind a registry write or acquire gateway authority', async () => {
  await activate(); const writer = await db.cluster.connect('pi14_admin'), h = await hookClient();
  try {
    await writer.query('BEGIN');
    await writer.query("UPDATE pi1_rgw_control_v1.gateway SET state='revoked',credential_epoch=credential_epoch+1");
    await h.query('SET statement_timeout=750');
    for (const input of [claims({ sub: subjects.a, session_id: S.sessionA }), claims({ client_id: null })]) {
      const result = JSON.parse((await hookQuery(h, input)).rows[0].body).claims;
      assert.deepEqual(result, input); assert.equal(result.role, 'authenticated'); assert.equal(await lockHeld(h), false);
    }
    assert.equal((await writer.query('ROLLBACK')).command, 'ROLLBACK');
    const input = claims();
    for (const isolation of ['repeatable read', 'serializable']) {
      await h.query('BEGIN ISOLATION LEVEL ' + isolation);
      await assert.rejects(hookQuery(h, input), e => e.code === '22023' && e.message === 'RGW_HOOK_READ_COMMITTED_REQUIRED');
      assert.equal((await h.query('ROLLBACK')).command, 'ROLLBACK');
    }
  } finally { await writer.end(); await h.end(); }
});
