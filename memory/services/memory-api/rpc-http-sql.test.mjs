import { test as nodeTest, before, beforeEach, after } from 'node:test';
import assert from 'node:assert/strict';
import { Duplex } from 'node:stream';
import { setTimeout as delay } from 'node:timers/promises';
import { start, reset, bridge as sqlBridge, networkDenials, origin, issuer, subjects, gatewayToken, apiKey,
  F, S, expectedA, visibleA } from './sql-fixtures.mjs';
import { request, search } from '../../contracts/identity/read-api-fixtures.mjs';
import { requestContextB } from '../../contracts/identity/fixtures.mjs';
import { manifest, readFixtureCases, validateExchange } from '../../contracts/memory-api/validate.mjs';
import { createMemoryApiClient, MemoryApiClientError } from '../../clients/memory-api/client.mjs';
import { createReadRpcBackend } from './rpc-backend.mjs';
import { createReadRpcHttpServer } from './rpc-http-host.mjs';
import { bridge as clientBridge } from './http-client-bridge-fixture.mjs';

// Whole local read chain: official client -> TEST-ONLY in-memory HTTP bridge -> restricted host (real Node
// parser, never listening) -> RPC backend (actual SDK, ES256) -> TEST-ONLY SDK/PG bridge -> fresh PostgreSQL 17
// over its own private Unix socket, read_dispatch and observed COMMIT. No PostgREST, TLS, TCP, cloud or real data.
const test = (name, fn) => nodeTest(name, { timeout: 10000 }, fn);
const authority = 'memory.synthetic.invalid', serviceOrigin = 'https://' + authority;
const key = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign', 'verify']);
const publicKey = { ...await crypto.subtle.exportKey('jwk', key.publicKey), kid: 'rpc-http-sql', alg: 'ES256', use: 'sig' };
const encode = v => Buffer.from(JSON.stringify(v)).toString('base64url');
const deferred = () => { let resolve; const promise = new Promise(r => { resolve = r; }); return { promise, resolve }; };
const fixtures = readFixtureCases(new URL('../../contracts/memory-api/v0.1/cases.jsonl', import.meta.url));
let db;
async function token(changes = {}) {
  const now = Math.floor(Date.now() / 1000);
  const claims = { iss: issuer, sub: subjects.a, session_id: S.sessionA, iat: now - 2, exp: now + 240,
    aud: 'authenticated', role: 'authenticated', is_anonymous: false, aal: 'aal1', ...changes };
  const input = encode({ alg: 'ES256', typ: 'JWT', kid: publicKey.kid }) + '.' + encode(claims);
  return input + '.' + Buffer.from(await crypto.subtle.sign({ name: 'ECDSA', hash: 'SHA-256' }, key.privateKey, Buffer.from(input))).toString('base64url');
}
async function chain({ hooks = {}, policy = {}, clientTimeoutMs } = {}) {
  const transport = sqlBridge(db, hooks);
  const backend = await createReadRpcBackend({ origin, enabled: true, fetchImpl: transport.fetch,
    identity: { issuer, publicJWKS: { keys: [publicKey] }, maxTokenLifetimeSeconds: 600 },
    credentials: () => ({ apiKey, gatewayToken }) });
  const server = createReadRpcHttpServer(backend, { authority, ...policy });
  const client = createMemoryApiClient({ origin: serviceOrigin, fetchImpl: clientBridge(server),
    ...(clientTimeoutMs ? { timeoutMs: clientTimeoutMs } : {}) });
  return { client, server, transport };
}
function deepFrozen(value) {
  return value === null || typeof value !== 'object' || (Object.isFrozen(value) && Object.values(value).every(deepFrozen));
}
function ok(r, reply) {
  assert.equal(reply.status, 'ok'); assert(validateExchange(r, reply).valid); assert(deepFrozen(reply)); return reply.data;
}
function serviceError(reply, code, r) {
  assert.deepEqual(reply, { api_version: '0.1', request_id: r?.request_id ?? null, operation: r?.operation ?? null,
    status: 'error', error: { code, retryable: r ? code === 'UNAVAILABLE' : ['UNAVAILABLE', 'BUSY'].includes(code) } });
  assert(deepFrozen(reply));
}
const admin = () => db.cluster.admin;
async function cleanBindings() {
  for (const table of ['pi14_fixture.bindings', 'pi15_control.bound_sessions', 'pi1_memory_rpc_control_v1.bound_clients']) {
    assert.equal((await admin().query(`SELECT count(*)::integer AS n FROM ${table} WHERE session_login='authenticator'`)).rows[0].n, 0);
  }
}
async function settled(trace) {
  for (let i = 0; i < 200 && !trace.committed && !trace.rolled_back; i++) await delay(5);
  assert(trace.committed || trace.rolled_back, 'SQL_BRIDGE_DID_NOT_SETTLE');
}
before(async () => {
  db = await start();
  console.log('RPC_HTTP_SQL_META ' + JSON.stringify({ engine: db.cluster.engine, ...db.cluster.settings,
    transport: 'official client + in-memory HTTP bridge + non-listening restricted host + RPC backend/SDK + in-process SDK/PG bridge + fresh PG Unix socket',
    postgrest_running: false, http_listener: false, cloud_run: false }));
});
beforeEach(async () => { await reset(db); });
after(async () => { if (db) await db.close(); assert.equal(networkDenials(), 0); console.log('RPC_HTTP_SQL_NETWORK_DENIALS 0'); });

test('RS01 a signed client get reads the full stored Record through HTTP, RPC and one observed PG COMMIT', async () => {
  const { client, transport } = await chain(), r = request();
  const data = ok(r, await client.dispatch(r, { accessToken: await token() }));
  assert.deepEqual(data.item, expectedA()); assert.notEqual(subjects.a, data.item.owner_id);
  assert.equal(transport.traces.length, 1); assert.deepEqual(transport.traces[0].steps, ['BEGIN', 'ROLE', 'METHOD', 'RPC', 'COMMIT']);
  await cleanBindings();
});

test('RS02 database-backed pagination through the whole chain returns every visible Record once', async () => {
  const { client } = await chain(), accessToken = await token(), ids = [];
  let cursor = null, pages = 0;
  do {
    const r = search({ limit: 2, cursor, requestId: F.id(20000 + pages) }), data = ok(r, await client.dispatch(r, { accessToken }));
    ids.push(...data.items.map(i => i.record_id)); cursor = data.next_cursor; pages++; assert(pages <= 3);
  } while (cursor);
  assert.equal(pages, 3); assert.deepEqual(ids, visibleA); assert.equal(new Set(ids).size, ids.length); await cleanBindings();
});

test('RS03 Owner isolation and honest NOT_FOUND arrive as correlated HTTP service errors', async () => {
  const { client } = await chain(), accessToken = await token();
  for (const record of [F.itemB, F.other]) { const r = request({ record }); serviceError(await client.dispatch(r, { accessToken }), 'NOT_FOUND', r); }
  const b = request({ record: F.itemB, context: requestContextB });
  const data = ok(b, await client.dispatch(b, { accessToken: await token({ sub: subjects.b, session_id: S.sessionB }) }));
  assert.equal(data.item.owner_id, F.ownerB); await cleanBindings();
});

test('RS04 the same unexpired JWT stops at the database after its session is revoked', async () => {
  const { client } = await chain(), accessToken = await token(), r = request();
  ok(r, await client.dispatch(r, { accessToken }));
  await admin().query("UPDATE pi15_control.sessions SET state='revoked' WHERE issuer=$1 AND session_id=$2", [issuer, S.sessionA]);
  serviceError(await client.dispatch(r, { accessToken }), 'UNAUTHENTICATED', r); await cleanBindings();
});

test('RS05 a complete JSON body with missing framed bytes never opens a database transaction', async () => {
  const { server, transport } = await chain(), body = Buffer.from(JSON.stringify(request())), closed = deferred();
  const side = new Duplex({ read() {}, write(_chunk, _e, callback) { callback(); }, final(callback) { callback(); } });
  side.once('close', () => closed.resolve()); server.emit('connection', side);
  side.push(Buffer.concat([Buffer.from(`POST ${manifest.transport.path} HTTP/1.1\r\nHost: ${authority}\r\nContent-Type: application/json\r\n`
    + `Content-Length: ${body.length + 1}\r\nAuthorization: Bearer ${await token()}\r\nConnection: close\r\n\r\n`), body]));
  await delay(30); assert.equal(transport.traces.length, 0);
  side.push(null); await Promise.race([closed.promise, delay(3000).then(() => assert.fail('SERVER_DID_NOT_CLOSE'))]);
  assert.equal(transport.traces.length, 0); await cleanBindings();
});

test('RS06 a client deadline while PG work is held is unconfirmed: the database may still COMMIT, unpublished', async () => {
  const entered = deferred(), held = deferred();
  const { client, transport } = await chain({ hooks: { async beforeRpc() { entered.resolve(); await held.promise; } }, clientTimeoutMs: 150 });
  const r = request();
  await assert.rejects(client.dispatch(r, { accessToken: await token() }), e => e instanceof MemoryApiClientError
    && e.code === 'DEADLINE_EXCEEDED' && e.submission === 'unconfirmed');
  await entered.promise; held.resolve(); await settled(transport.traces[0]);
  assert.equal(transport.traces[0].committed, true); assert.equal(transport.traces.length, 1); // One send, no retry.
  await cleanBindings();
  const next = await chain(); ok(r, await next.client.dispatch(r, { accessToken: await token() }));
});

test('RS07 host admission returns BUSY without a second database transaction while one is held', async () => {
  const entered = deferred(), held = deferred();
  let first = true;
  const { client, transport } = await chain({ policy: { maxInFlight: 1 },
    hooks: { async beforeRpc() { if (first) { first = false; entered.resolve(); await held.promise; } } } });
  const accessToken = await token(), r = request(), pending = client.dispatch(r, { accessToken });
  await entered.promise;
  serviceError(await client.dispatch(r, { accessToken }), 'BUSY'); assert.equal(transport.traces.length, 1);
  held.resolve(); assert.deepEqual(ok(r, await pending).item, expectedA());
  ok(r, await client.dispatch(r, { accessToken })); assert.equal(transport.traces.length, 2); await cleanBindings();
});

test('RS08 the nine disabled operations never reach SQL through the whole chain', async () => {
  const { client, transport } = await chain(), accessToken = await token();
  const operations = Object.keys(manifest.operations).filter(op => !['knowledge.get', 'knowledge.search'].includes(op));
  assert.equal(operations.length, 9);
  for (const operation of operations) {
    const value = structuredClone(fixtures.find(c => c.id === operation.replace('.', '_') + '_exchange_ok').value.request);
    serviceError(await client.dispatch(value, { accessToken }), 'INVALID_REQUEST', value);
  }
  assert.equal(transport.traces.length, 0); await cleanBindings();
});

test('RS09 a valid signed request for another Host authority is rejected before any database transaction', async () => {
  const { server, transport } = await chain(), body = Buffer.from(JSON.stringify(request())), closed = deferred(), out = [];
  const side = new Duplex({ read() {}, write(chunk, _e, callback) { out.push(Buffer.from(chunk)); callback(); }, final(callback) { callback(); } });
  side.once('close', () => closed.resolve()); server.emit('connection', side);
  side.push(Buffer.concat([Buffer.from(`POST ${manifest.transport.path} HTTP/1.1\r\nHost: other.synthetic.invalid\r\nContent-Type: application/json\r\n`
    + `Content-Length: ${body.length}\r\nAuthorization: Bearer ${await token()}\r\nConnection: close\r\n\r\n`), body]));
  await Promise.race([closed.promise, delay(3000).then(() => assert.fail('SERVER_DID_NOT_CLOSE'))]);
  const raw = Buffer.concat(out), at = raw.indexOf('\r\n\r\n');
  assert(raw.subarray(0, at).toString('latin1').startsWith('HTTP/1.1 400 '));
  // Raw parser output (not a client reply), so only the fixed DTO is compared, not client-side freezing.
  assert.deepEqual(JSON.parse(raw.subarray(at + 4).toString('utf8')), { api_version: '0.1', request_id: null, operation: null,
    status: 'error', error: { code: 'INVALID_REQUEST', retryable: false } });
  assert.equal(transport.traces.length, 0); await cleanBindings();
});
