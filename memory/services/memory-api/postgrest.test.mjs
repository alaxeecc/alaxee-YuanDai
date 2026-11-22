import { test as nodeTest, before, beforeEach, after } from 'node:test';
import assert from 'node:assert/strict';
import { start, reset, wire, gatewayToken, userToken, userKey, userPublicKey, rpcBody, rpcHeaders,
  assertion, origin, issuer, hostname, subjects, clients, apiKey, networkDenials, F, S, expectedA, visibleA } from './postgrest-fixtures.mjs';
import { request, search } from '../../contracts/identity/read-api-fixtures.mjs';
import { requestContextB } from '../../contracts/identity/fixtures.mjs';
import { validateExchange } from '../../contracts/memory-api/validate.mjs';
import { createReadRpcBackend, RPC_READ_PROFILE as PROFILE } from './rpc-backend.mjs';

const test = (name, fn) => nodeTest(name, { timeout: 10000 }, fn);
let db, api;
const body = r => Buffer.from(JSON.stringify(r));
const admin = () => db.cluster.admin;
async function boundary({ token, enabled = true } = {}) {
  return createReadRpcBackend({ origin, enabled, fetchImpl: db.fetch,
    identity: { issuer, publicJWKS: { keys: [userPublicKey] }, maxTokenLifetimeSeconds: 600 },
    credentials: async () => ({ apiKey, gatewayToken: token ?? await gatewayToken() }) });
}
async function dispatch(r = request(), { backend = api, claims = {}, bearer } = {}) {
  return backend.dispatch(body(r), 'Bearer ' + (bearer ?? await userToken(claims)));
}
function ok(r, out) { assert.equal(out.status, 'ok'); assert(validateExchange(r, out).valid); return out.data; }
function error(r, out, code) {
  assert.deepEqual(out, { api_version: '0.1', request_id: r?.request_id ?? null, operation: r?.operation ?? null,
    status: 'error', error: { code, retryable: code === 'UNAVAILABLE' } });
}
const cursorCount = async () => (await admin().query('SELECT count(*)::integer AS n FROM pi1_memory_rpc_control_v1.cursors')).rows[0].n;
async function cleanBindings() {
  for (const t of ['pi14_fixture.bindings', 'pi15_control.bound_sessions', 'pi1_memory_rpc_control_v1.bound_clients']) {
    assert.equal((await admin().query(`SELECT count(*)::integer AS n FROM ${t} WHERE session_login='authenticator'`)).rows[0].n, 0);
  }
}
async function poolIdentity() {
  const rows = (await admin().query("SELECT pid,backend_start::text FROM pg_stat_activity WHERE usename='authenticator' AND backend_type='client backend' ORDER BY pid")).rows;
  assert.equal(rows.length, 1); return rows[0];
}
async function raw(r = request(), { token, headers = {}, method = 'POST', target = '/rpc/read_dispatch', payload } = {}) {
  return wire(db.pgrstSocket, { method, target, headers: rpcHeaders(token ?? await gatewayToken(), headers), body: payload ?? rpcBody(r) });
}
function ingressHeaders(token, payload, extra = {}) {
  return { authorization: 'Bearer ' + token, apikey: apiKey, 'content-profile': PROFILE.schema, 'content-type': 'application/json',
    accept: 'application/json', 'accept-encoding': 'identity', 'content-length': String(Buffer.byteLength(payload)), ...extra };
}

before(async () => {
  db = await start(); console.log('POSTGREST_SYNTHETIC_META ' + JSON.stringify(db.metadata));
});
beforeEach(async () => { await reset(db); api = await boundary(); });
after(async () => {
  if (db) await db.close(); assert.equal(networkDenials(), 0);
  console.log('POSTGREST_SYNTHETIC_NETWORK_DENIALS 0');
});

test('P01 real PostgREST verifies ES256 gateway signature, expiry, audience and role membership; no anonymous fallback', async () => {
  const good = await gatewayToken(), parts = good.split('.');
  const sig = Buffer.from(parts[2], 'base64url'); sig[0] ^= 1;
  const invalid = parts[0] + '.' + parts[1] + '.' + sig.toString('base64url');
  for (const token of [invalid, await gatewayToken({ exp: 1 }), await gatewayToken({ aud: 'other-gateway' }),
    await gatewayToken({}, userKey, 'synthetic-user')]) {
    const r = await raw(request(), { token }); assert.equal(r.status, 401); assert.equal(r.complete, true);
  }
  for (const role of ['pi1_memory_rpc_executor_v1', 'pi14_admin', 'pi14_api', 'pi15_gateway']) {
    const r = await raw(request(), { token: await gatewayToken({ role }) }); assert.equal(r.status, 403);
  }
  const headers = rpcHeaders(good); delete headers.authorization;
  const unauthenticated = await wire(db.pgrstSocket, { headers, body: rpcBody(request()) });
  assert.equal(unauthenticated.status, 401); assert.equal(await cursorCount(), 0); await cleanBindings();
});

test('P02 unchanged SDK reads the exact stored Record through actual verified HTTPS and PostgREST role checks', async () => {
  const r = request(), out = await dispatch(r); assert.deepEqual(ok(r, out).item, expectedA());
  assert.equal(db.traces.length, 1); assert.equal(db.traces[0].status, 200); assert.equal(db.traces[0].complete, true);
  assert.match(db.traces[0].cache_control, /(?:^|,)\s*no-store\s*(?:,|$)/i);
  assert.equal(db.traces[0].preference_applied, null); assert.notEqual(subjects.a, out.data.item.owner_id);
  await poolIdentity(); await cleanBindings();
});

test('P03 actual COMMIT persists cursors and a single reused DB connection retains no prior request authority', async () => {
  const ids = []; let cursor = null, identity;
  do {
    const r = search({ limit: 2, cursor }); const b = await boundary(), out = ok(r, await dispatch(r, { backend: b }));
    ids.push(...out.items.map(i => i.record_id)); cursor = out.next_cursor;
    const current = await poolIdentity(); if (identity) assert.deepEqual(current, identity); else identity = current;
    if (cursor) { assert.match(cursor, /^[A-Za-z0-9_-]{43}$/); assert((await cursorCount()) > 0); }
    await cleanBindings(); assert(ids.length <= visibleA.length);
  } while (cursor);
  assert.deepEqual(ids, visibleA); assert.equal(new Set(ids).size, ids.length);
  const b = request({ record: F.itemB, context: requestContextB });
  assert.equal(ok(b, await dispatch(b, { claims: { sub: subjects.b, session_id: S.sessionB } })).item.owner_id, F.ownerB);
  const a = request({ record: F.itemB }); error(a, await dispatch(a), 'NOT_FOUND');
  assert.deepEqual(await poolIdentity(), identity); await cleanBindings();
});

test('P04 HTTP schema selection and ACLs expose no base table, private executor or old binder', async () => {
  for (const schema of ['pi14_core', 'pi1_memory_rpc_private_v1', 'pi15_entry', 'public']) {
    const r = await raw(request(), { headers: { 'content-profile': schema } }); assert.equal(r.status, 406);
  }
  for (const target of ['/items', '/clients', '/rpc/run_read', '/rpc/bind_verified']) {
    const r = await raw(request(), { target }); assert.equal(r.status, 404);
  }
  const r = request(); ok(r, await dispatch(r)); await cleanBindings();
});

test('P05 unchanged unexpired user JWT is refused after current Session, Client or Grant revocation', async () => {
  for (const [sql, params, code] of [
    ["UPDATE pi15_control.sessions SET state='revoked' WHERE issuer=$1 AND session_id=$2", [issuer, S.sessionA], 'UNAUTHENTICATED'],
    ["UPDATE pi1_memory_rpc_control_v1.clients SET state='retired' WHERE client_id=$1", [clients.a], 'UNAUTHENTICATED'],
    ["UPDATE pi14_core.grants SET state='revoked' WHERE grant_id=$1", [F.grantA], 'FORBIDDEN'],
  ]) {
    await reset(db); const r = request(), bearer = await userToken(); ok(r, await dispatch(r, { bearer }));
    await admin().query(sql, params); error(r, await dispatch(r, { bearer }), code); await cleanBindings();
  }
});

test('P06 SQL checks caller assertions and current destination; raw Owner smuggling never crosses SDK ingress', async () => {
  const r = request(), bad = await raw(r, { payload: rpcBody(r, { ...assertion(), owner_id: F.ownerB }) });
  assert.equal(bad.status, 200); error(r, JSON.parse(bad.bytes), 'UNAUTHENTICATED');
  const destination = request({ context: { ...r.context, destination_id: F.cloud } });
  error(destination, await dispatch(destination), 'FORBIDDEN');
  const n = db.traces.length; error(null, await dispatch({ ...r, owner_id: F.ownerB }), 'INVALID_REQUEST');
  assert.equal(db.traces.length, n); await cleanBindings();
});

test('P07 configured commit mode ignores a rollback preference; GET cannot execute the POST-only SQL profile', async () => {
  const r = search({ limit: 2 }), response = await raw(r, { headers: { prefer: 'tx=rollback' } });
  assert.equal(response.status, 200); assert(ok(r, JSON.parse(response.bytes)).next_cursor);
  assert.equal(response.headers['preference-applied'], undefined); assert.equal(await cursorCount(), 1);
  const query = new URLSearchParams(Object.entries(JSON.parse(rpcBody(r))).map(([k, v]) => [k, typeof v === 'string' ? v : JSON.stringify(v)]));
  const get = await raw(r, { method: 'GET', target: '/rpc/read_dispatch?' + query, payload: '' });
  assert([400, 405].includes(get.status)); assert.equal(await cursorCount(), 1); await cleanBindings();
});

test('P08 deferred transaction-end constraint failure produces an HTTP failure, never SDK success or committed cursor', async () => {
  await admin().query(`CREATE SEQUENCE pi1_memory_rpc_private_v1.pgrst_commit_fault_seen;
    CREATE FUNCTION pi1_memory_rpc_private_v1.pgrst_commit_fault() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS $$
    BEGIN PERFORM nextval('pi1_memory_rpc_private_v1.pgrst_commit_fault_seen'); RAISE EXCEPTION 'SYNTHETIC_DEFERRED_COMMIT_FAILURE'; END $$;
    CREATE CONSTRAINT TRIGGER synthetic_pgrst_commit_failure AFTER INSERT ON pi1_memory_rpc_control_v1.cursors
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION pi1_memory_rpc_private_v1.pgrst_commit_fault();
    GRANT USAGE ON SEQUENCE pi1_memory_rpc_private_v1.pgrst_commit_fault_seen TO pi1_memory_rpc_executor_v1,pi1_memory_rpc_gateway_v1;`);
  try {
    const r = search({ limit: 2 }); error(r, await dispatch(r), 'UNAVAILABLE');
    assert.equal(db.traces.length, 1); assert.notEqual(db.traces[0].status, 200);
    assert.equal((await admin().query('SELECT is_called FROM pi1_memory_rpc_private_v1.pgrst_commit_fault_seen')).rows[0].is_called, true);
    assert.equal(await cursorCount(), 0); await cleanBindings();
  } finally {
    await admin().query('DROP TRIGGER synthetic_pgrst_commit_failure ON pi1_memory_rpc_control_v1.cursors; DROP FUNCTION pi1_memory_rpc_private_v1.pgrst_commit_fault(); DROP SEQUENCE pi1_memory_rpc_private_v1.pgrst_commit_fault_seen;');
  }
});

test('P09 losing HTTPS reply AFTER complete PostgREST success leaves committed cursor, UNAVAILABLE and zero retries', async () => {
  db.controls.dropReply = true;
  const r = search({ limit: 2 }); error(r, await dispatch(r), 'UNAVAILABLE');
  assert.equal(db.traces.length, 1); assert.equal(db.traces[0].status, 200); assert(db.traces[0].complete);
  assert.equal(await cursorCount(), 1); await cleanBindings();
});

test('P10 test HTTPS forwarding ingress refuses alternate routes, schemas, preferences and duplicate profile headers', async () => {
  const r = request(), token = await gatewayToken(), payload = rpcBody(r);
  for (const [target, headers, status] of [
    [PROFILE.path + '?select=*', {}, 404], ['/rest/v1/items', {}, 404],
    [PROFILE.path, { 'content-profile': 'pi14_core' }, 400], [PROFILE.path, { prefer: 'tx=rollback' }, 400],
    [PROFILE.path, { 'x-forwarded-host': 'untrusted.invalid' }, 400],
  ]) {
    const r = await wire(db.ingressSocket, { secure: true, ca: db.ca, target, body: payload, headers: ingressHeaders(token, payload, headers) });
    assert.equal(r.status, status);
  }
  assert.equal(db.traces.length, 0); assert.equal(await cursorCount(), 0);
  const headers = Object.entries(ingressHeaders(token, payload)).flat();
  // This exact raw-array request must first succeed, or a missing Host could falsely satisfy the 400 test.
  const accepted = await wire(db.ingressSocket, { secure: true, ca: db.ca, target: PROFILE.path, body: payload, headers });
  assert.equal(accepted.status, 200); assert.equal(accepted.complete, true); assert.deepEqual(ok(r, JSON.parse(accepted.bytes)).item, expectedA());
  assert.equal(db.traces.length, 1);
  const duplicate = await wire(db.ingressSocket, { secure: true, ca: db.ca, target: PROFILE.path, body: payload,
    headers: [...headers, 'Content-Profile', PROFILE.schema] });
  assert.equal(duplicate.status, 400); assert.equal(db.traces.length, 1); assert.equal(await cursorCount(), 0); await cleanBindings();
});

test('P11 default-disabled, unsupported operation and expired user JWT refuse before real HTTP', async () => {
  const r = request(), disabled = await boundary({ enabled: false }); error(r, await dispatch(r, { backend: disabled }), 'UNAVAILABLE');
  error(r, await dispatch(r, { claims: { exp: 1 } }), 'UNAUTHENTICATED');
  error(null, await dispatch({ ...r, operation: 'knowledge.propose' }), 'INVALID_REQUEST');
  assert.equal(db.traces.length, 0); assert.equal(await cursorCount(), 0);
});

test('P12 HTTPS requires the disposable trusted certificate and exact hostname; no insecure TLS fallback', async () => {
  const payload = rpcBody(request()), headers = ingressHeaders(await gatewayToken(), payload);
  await assert.rejects(wire(db.ingressSocket, { secure: true, target: PROFILE.path, headers, body: payload }));
  await assert.rejects(wire(db.ingressSocket, { secure: true, ca: db.ca, servername: 'wrong.synthetic.invalid', target: PROFILE.path, headers, body: payload }));
  assert.equal(db.traces.length, 0);
  const r = request(); ok(r, await dispatch(r)); assert.equal(db.traces.length, 1); await cleanBindings();
});
