import { test as nodeTest, before, beforeEach, after } from 'node:test';
import assert from 'node:assert/strict';
import { randomUUID, randomBytes, createSecretKey } from 'node:crypto';
import { setTimeout as delay } from 'node:timers/promises';
import { start, reset, bridge as readSqlBridge, networkDenials, origin, issuer, subjects, gatewayToken, apiKey,
  F, S } from './sql-fixtures.mjs';
import { installWrite, setWritePolicy, writeBridge } from './write-sql-fixtures.mjs';
import { request as readRequest, requestContextA } from '../../contracts/identity/read-api-fixtures.mjs';
import { validateExchange } from '../../contracts/memory-api/validate.mjs';
import { createWriteFingerprinter } from '../../contracts/memory-api/idempotency/fingerprint.mjs';
import { createMemoryApiClient } from '../../clients/memory-api/client.mjs';
import { createReadRpcBackend } from './rpc-backend.mjs';
import { createWriteRpcBackend, RPC_WRITE_PROFILE } from './write-rpc-backend.mjs';
import { createReadRpcHttpServer } from './rpc-http-host.mjs';
import { bridge as clientBridge } from './http-client-bridge-fixture.mjs';

// Local save/correct chain: official client -> TEST-ONLY in-memory HTTP bridge -> restricted host (never listening)
// -> write backend (actual SDK, ES256, PI-1.13 digests) -> TEST-ONLY SDK/PG bridge -> fresh PostgreSQL 17 over its own
// Unix socket, write_dispatch and observed COMMIT. No PostgREST, TLS, TCP, cloud, real account or real data.
const test = (name, fn) => nodeTest(name, { timeout: 10000 }, fn);
const authority = 'memory.synthetic.invalid', serviceOrigin = 'https://' + authority;
const key = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign', 'verify']);
const publicKey = { ...await crypto.subtle.exportKey('jwk', key.publicKey), kid: 'write-rpc-sql', alg: 'ES256', use: 'sig' };
const encode = v => Buffer.from(JSON.stringify(v)).toString('base64url');
const deferred = () => { let resolve; const promise = new Promise(r => { resolve = r; }); return { promise, resolve }; };
// Synthetic per-run HMAC key held only in memory; never logged, persisted or read from the environment.
const fingerprinter = createWriteFingerprinter({ key_version: 'synthetic-1', hmac_key: createSecretKey(randomBytes(32)) });
let db;
async function token(changes = {}) {
  const now = Math.floor(Date.now() / 1000);
  const claims = { iss: issuer, sub: subjects.a, session_id: S.sessionA, iat: now - 2, exp: now + 240,
    aud: 'authenticated', role: 'authenticated', is_anonymous: false, aal: 'aal1', ...changes };
  const input = encode({ alg: 'ES256', typ: 'JWT', kid: publicKey.kid }) + '.' + encode(claims);
  return input + '.' + Buffer.from(await crypto.subtle.sign({ name: 'ECDSA', hash: 'SHA-256' }, key.privateKey, Buffer.from(input))).toString('base64url');
}
const identity = { issuer, publicJWKS: { keys: [publicKey] }, maxTokenLifetimeSeconds: 600 };
async function chain({ hooks = {}, fetchImpl, backendOptions = {}, clientTimeoutMs } = {}) {
  const transport = writeBridge(db, hooks);
  const backend = await createWriteRpcBackend({ origin, enabled: true, fetchImpl: fetchImpl ?? transport.fetch, identity,
    fingerprinter, credentials: () => ({ apiKey, gatewayToken }), ...backendOptions });
  const server = createReadRpcHttpServer(backend, { authority });
  const client = createMemoryApiClient({ origin: serviceOrigin, fetchImpl: clientBridge(server),
    ...(clientTimeoutMs ? { timeoutMs: clientTimeoutMs } : {}) });
  return { client, transport, backend };
}
async function readClient() {
  const backend = await createReadRpcBackend({ origin, enabled: true, fetchImpl: readSqlBridge(db).fetch, identity,
    credentials: () => ({ apiKey, gatewayToken }) });
  return createMemoryApiClient({ origin: serviceOrigin, fetchImpl: clientBridge(createReadRpcHttpServer(backend, { authority })) });
}
const draft = (changes = {}) => ({ domain: 'engineering', kind: 'fact', title: 'Synthetic note: prefers tabs', payload: { sample: 'write' },
  scope: structuredClone(requestContextA.scope), source_refs: [], claimed_basis: 'user_stated', observed_at: null,
  valid_from: null, valid_until: null, ...changes });
const envelope = (operation, body, idempotencyKey, context = requestContextA) => ({ api_version: '0.1', request_id: randomUUID(),
  operation, context: structuredClone(context), body, idempotency_key: idempotencyKey });
const propose = ({ key: k = 'synthetic-propose-key-0001', record = draft(), context } = {}) =>
  envelope('knowledge.propose', { record }, k, context);
const revise = (recordId, expectedVersion, { key: k = 'synthetic-revise-key-0001', record = draft({ title: 'Synthetic note: prefers spaces' }),
  reason = 'correction', context } = {}) =>
  envelope('knowledge.revise', { record_id: recordId, expected_version: expectedVersion, record, reason_code: reason }, k, context);
function deepFrozen(value) {
  return value === null || typeof value !== 'object' || (Object.isFrozen(value) && Object.values(value).every(deepFrozen));
}
function ok(r, reply) {
  assert.equal(reply.status, 'ok', JSON.stringify(reply)); assert(validateExchange(r, reply).valid); assert(deepFrozen(reply));
  assert.equal(reply.request_id, r.request_id); return reply.data;
}
function serviceError(reply, code, r) {
  assert.deepEqual(reply, { api_version: '0.1', request_id: r.request_id, operation: r.operation,
    status: 'error', error: { code, retryable: code === 'UNAVAILABLE' } });
  assert(deepFrozen(reply));
}
const admin = () => db.cluster.admin;
const count = async (sql, params = []) => (await admin().query(`SELECT count(*)::integer AS n FROM ${sql}`, params)).rows[0].n;
async function state() {
  return { items: await count('pi14_core.items'), revisions: await count('pi14_core.revisions'),
    metadata: await count('pi16_core.revision_metadata'), keys: await count('pi1_memory_rpc_control_v1.used_keys'),
    reasons: await count('pi1_memory_rpc_control_v1.revision_reasons') };
}
async function cleanBindings() {
  for (const table of ['pi14_fixture.bindings', 'pi15_control.bound_sessions', 'pi1_memory_rpc_control_v1.bound_clients']) {
    assert.equal(await count(`${table} WHERE session_login='authenticator'`), 0);
  }
}
async function waitingOnLock(pid) {
  for (let i = 0; i < 400; i++) {
    const r = await admin().query("SELECT wait_event_type FROM pg_stat_activity WHERE pid=$1", [pid]);
    if (r.rows[0]?.wait_event_type === 'Lock') return;
    await delay(5);
  }
  assert.fail('SECOND_WRITE_NEVER_WAITED_ON_THE_OWNER_LOCK');
}
async function traceStarted(transport, n) {
  for (let i = 0; i < 400 && (transport.traces.length < n || !transport.traces[n - 1].steps.includes('METHOD')); i++) await delay(5);
  assert(transport.traces.length >= n, 'SECOND_TRANSACTION_NEVER_STARTED');
}
before(async () => {
  db = await start();
  await installWrite(db);
  console.log('WRITE_RPC_SQL_META ' + JSON.stringify({ engine: db.cluster.engine, ...db.cluster.settings,
    transport: 'official client + in-memory HTTP bridge + non-listening restricted host + write backend/SDK + in-process SDK/PG bridge + fresh PG Unix socket',
    operations: RPC_WRITE_PROFILE.operations, postgrest_running: false, http_listener: false, cloud_run: false }));
});
beforeEach(async () => { await reset(db); await setWritePolicy(db); });
after(async () => { if (db) await db.close(); assert.equal(networkDenials(), 0); console.log('WRITE_RPC_SQL_NETWORK_DENIALS 0'); });

test('WS01 a signed propose stores one candidate with metadata and a minimal receipt in one observed COMMIT', async () => {
  const { client, transport } = await chain(), before = await state(), r = propose();
  const data = ok(r, await client.dispatch(r, { accessToken: await token() }));
  assert.equal(data.version, 1); assert.equal(data.outcome, 'created'); assert.equal(data.lifecycle_state, 'candidate');
  assert.deepEqual(transport.traces[0].steps, ['BEGIN', 'ROLE', 'METHOD', 'RPC', 'COMMIT']); assert.equal(transport.traces.length, 1);
  assert.deepEqual(await state(), { ...before, items: before.items + 1, revisions: before.revisions + 1, metadata: before.metadata + 1, keys: 1 });
  const row = (await admin().query(`SELECT i.owner_id,i.lifecycle_state,v.actor_id,v.title,v.payload,v.assertion_basis,m.source_refs,m.extensions,
    m.verification_at FROM pi14_core.items i JOIN pi14_core.revisions v USING (owner_id,record_id) JOIN pi16_core.revision_metadata m USING (owner_id,record_id,version)
    WHERE i.record_id=$1`, [data.record_id])).rows;
  assert.deepEqual(row, [{ owner_id: F.ownerA, lifecycle_state: 'candidate', actor_id: F.actorA, title: r.body.record.title,
    payload: { sample: 'write' }, assertion_basis: 'user_stated', source_refs: [], extensions: {}, verification_at: null }]);
  const ledger = (await admin().query('SELECT * FROM pi1_memory_rpc_control_v1.used_keys')).rows[0];
  // Ledger holds digests and IDs only: no raw key, request_id or body. Owner/Actor come from the DB session.
  assert.equal(ledger.owner_id, F.ownerA); assert.equal(ledger.actor_id, F.actorA); assert.match(ledger.key_digest, /^[0-9a-f]{64}$/);
  assert(!JSON.stringify(ledger).includes(r.idempotency_key) && !JSON.stringify(ledger).includes(r.request_id) && !JSON.stringify(ledger).includes('tabs'));
  assert.deepEqual(Object.keys(transport.traces[0].args.p_fingerprint).sort(), ['api_version', 'fingerprint_contract', 'key_digest', 'key_version', 'operation', 'request_digest']);
  await cleanBindings();
});

test('WS02 a candidate is NOT an active memory: the existing read path does not show it', async () => {
  const { client } = await chain(), r = propose(), data = ok(r, await client.dispatch(r, { accessToken: await token() }));
  const read = readRequest({ record: data.record_id }), reply = await (await readClient()).dispatch(read, { accessToken: await token() });
  assert.equal(reply.status, 'error'); assert.equal(reply.error.code, 'NOT_FOUND'); await cleanBindings();
});

test('WS03 resending the same key and body replays the original receipt and writes nothing new', async () => {
  const { client, transport } = await chain(), accessToken = await token(), first = propose();
  const original = ok(first, await client.dispatch(first, { accessToken }));
  const afterFirst = await state(), epoch = (await admin().query('SELECT data_epoch FROM pi14_core.principals WHERE owner_id=$1', [F.ownerA])).rows[0];
  for (let i = 0; i < 2; i++) {
    const again = { ...structuredClone(first), request_id: randomUUID() }; // New correlation ID, same key + body.
    assert.deepEqual(ok(again, await client.dispatch(again, { accessToken })), original);
  }
  assert.deepEqual(await state(), afterFirst); assert.equal(transport.traces.length, 3);
  assert.deepEqual((await admin().query('SELECT data_epoch FROM pi14_core.principals WHERE owner_id=$1', [F.ownerA])).rows[0], epoch);
  await cleanBindings();
});

test('WS04 the same key with a different body is IDEMPOTENCY_CONFLICT and changes nothing', async () => {
  const { client } = await chain(), accessToken = await token(), first = propose();
  ok(first, await client.dispatch(first, { accessToken }));
  const snapshot = await state();
  for (const changed of [propose({ record: draft({ title: 'A different synthetic note' }) }),
    propose({ record: draft({ payload: { sample: 'write', extra: 1 } }) })]) {
    serviceError(await client.dispatch(changed, { accessToken }), 'IDEMPOTENCY_CONFLICT', changed);
  }
  assert.deepEqual(await state(), snapshot);
  // The same key is scoped to the operation: a propose key does not block or replay a revise.
  const other = propose({ key: 'synthetic-propose-key-0002' }); ok(other, await client.dispatch(other, { accessToken }));
  await cleanBindings();
});

test('WS05 a response lost after COMMIT is reported UNAVAILABLE, and the retry returns the same receipt without a duplicate', async () => {
  let lose = true;
  const { client, transport } = await chain({ hooks: { async afterCommit() { if (lose) { lose = false; throw new Error('lost'); } } } });
  const accessToken = await token(), before = await state(), r = propose();
  serviceError(await client.dispatch(r, { accessToken }), 'UNAVAILABLE', r); // Never "saved" when the reply is unknown.
  assert.equal(transport.traces.length, 1); assert.equal(transport.traces[0].committed, true); // One send, no automatic retry.
  const stored = JSON.parse(transport.traces[0].body).data;
  const retry = { ...structuredClone(r), request_id: randomUUID() };
  assert.deepEqual(ok(retry, await client.dispatch(retry, { accessToken })), stored);
  assert.deepEqual(await state(), { ...before, items: before.items + 1, revisions: before.revisions + 1, metadata: before.metadata + 1, keys: 1 });
  await cleanBindings();
});

test('WS06 a COMMIT failure after the function returned ok is UNAVAILABLE and leaves no record or receipt', async () => {
  await admin().query(`CREATE FUNCTION pg_temp.synthetic_commit_failure() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='SYNTHETIC_COMMIT_FAILURE'; END $$`);
  await admin().query(`CREATE CONSTRAINT TRIGGER synthetic_commit_failure AFTER INSERT ON pi1_memory_rpc_control_v1.used_keys
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION pg_temp.synthetic_commit_failure()`);
  try {
    const { client, transport } = await chain(), accessToken = await token(), before = await state(), r = propose();
    serviceError(await client.dispatch(r, { accessToken }), 'UNAVAILABLE', r);
    assert.equal(JSON.parse(transport.traces[0].body).status, 'ok'); // The function said ok ...
    assert.equal(transport.traces[0].committed, false); // ... but COMMIT failed: it was never saved, and never claimed.
    assert.deepEqual(await state(), before);
    await admin().query('DROP TRIGGER synthetic_commit_failure ON pi1_memory_rpc_control_v1.used_keys');
    const retry = { ...structuredClone(r), request_id: randomUUID() }, data = ok(retry, await client.dispatch(retry, { accessToken }));
    assert.equal(data.outcome, 'created'); assert.equal(await count('pi14_core.items WHERE record_id=$1', [data.record_id]), 1);
  } finally {
    await admin().query('DROP TRIGGER IF EXISTS synthetic_commit_failure ON pi1_memory_rpc_control_v1.used_keys');
  }
  await cleanBindings();
});

test('WS07 revise creates the next candidate version with its reason; an identical revise is unchanged', async () => {
  const { client } = await chain(), accessToken = await token(), p = propose();
  const created = ok(p, await client.dispatch(p, { accessToken }));
  const r = revise(created.record_id, 1), revised = ok(r, await client.dispatch(r, { accessToken }));
  assert.equal(revised.record_id, created.record_id); assert.equal(revised.version, 2); assert.equal(revised.outcome, 'revised');
  assert.equal(revised.lifecycle_state, 'candidate'); assert.notEqual(revised.revision_id, created.revision_id);
  const rows = (await admin().query(`SELECT v.version,v.parent_version,v.title,x.reason_code FROM pi14_core.revisions v
    LEFT JOIN pi1_memory_rpc_control_v1.revision_reasons x USING (owner_id,record_id,version) WHERE v.record_id=$1 ORDER BY v.version`, [created.record_id])).rows;
  assert.deepEqual(rows, [{ version: '1', parent_version: null, title: p.body.record.title, reason_code: null },
    { version: '2', parent_version: '1', title: r.body.record.title, reason_code: 'correction' }]);
  const snapshot = await state(), same = revise(created.record_id, 2, { key: 'synthetic-revise-key-0002' });
  assert.deepEqual(ok(same, await client.dispatch(same, { accessToken })), { ...revised, outcome: 'unchanged' });
  assert.deepEqual(await state(), { ...snapshot, keys: snapshot.keys + 1 }); // A receipt only; no new revision.
  await cleanBindings();
});

test('WS08 correcting an ACTIVE memory makes it a candidate again; it leaves active reads until a separate review', async () => {
  const { client } = await chain(), accessToken = await token(), reader = await readClient();
  const r = revise(F.itemA, 1, { record: draft({ title: 'Read sample Alpha corrected' }) });
  const data = ok(r, await client.dispatch(r, { accessToken }));
  assert.equal(data.version, 2); assert.equal(data.lifecycle_state, 'candidate');
  const reply = await reader.dispatch(readRequest(), { accessToken });
  assert.equal(reply.status, 'error'); assert.equal(reply.error.code, 'NOT_FOUND'); await cleanBindings();
});

test('WS09 a stale expected_version is VERSION_CONFLICT with no newer data disclosed and nothing overwritten', async () => {
  const { client } = await chain(), accessToken = await token(), p = propose();
  const created = ok(p, await client.dispatch(p, { accessToken }));
  const first = revise(created.record_id, 1); ok(first, await client.dispatch(first, { accessToken })); // Now at version 2.
  const snapshot = await state(), stale = revise(created.record_id, 1, { key: 'synthetic-revise-key-0009', record: draft({ title: 'Stale overwrite attempt' }) });
  serviceError(await client.dispatch(stale, { accessToken }), 'VERSION_CONFLICT', stale);
  assert.deepEqual(await state(), snapshot);
  assert.equal(await count("pi14_core.revisions WHERE title='Stale overwrite attempt'"), 0); await cleanBindings();
});

test('WS10 two simultaneous corrections from the same base: one wins, the other waits on the Owner lock and conflicts', async () => {
  const setup = await chain(), accessToken = await token(), p = propose();
  const created = ok(p, await setup.client.dispatch(p, { accessToken }));
  const entered = deferred(), held = deferred();
  let first = true;
  const { client, transport } = await chain({ hooks: { async beforeCommit() { if (first) { first = false; entered.resolve(); await held.promise; } } } });
  const a = revise(created.record_id, 1, { key: 'synthetic-revise-key-000A', record: draft({ title: 'Correction from device A' }) });
  const b = revise(created.record_id, 1, { key: 'synthetic-revise-key-000B', record: draft({ title: 'Correction from device B' }) });
  const pendingA = client.dispatch(a, { accessToken }); await entered.promise;
  const pendingB = client.dispatch(b, { accessToken: await token({ session_id: S.sessionA }) });
  await traceStarted(transport, 2); await waitingOnLock(transport.traces[1].pid); // B is really blocked behind A.
  held.resolve();
  const winner = ok(a, await pendingA); serviceError(await pendingB, 'VERSION_CONFLICT', b);
  assert.equal(winner.version, 2);
  assert.deepEqual((await admin().query('SELECT v.title FROM pi14_core.items i JOIN pi14_core.revisions v ON (v.owner_id,v.record_id,v.version)=(i.owner_id,i.record_id,i.current_version) WHERE i.record_id=$1', [created.record_id])).rows,
    [{ title: 'Correction from device A' }]);
  assert.equal(await count("pi14_core.revisions WHERE title='Correction from device B'"), 0); await cleanBindings();
});

test('WS11 a simultaneous resend with the same key waits for the first COMMIT and replays its receipt (one record)', async () => {
  const entered = deferred(), held = deferred();
  let first = true;
  const { client, transport } = await chain({ hooks: { async beforeCommit() { if (first) { first = false; entered.resolve(); await held.promise; } } } });
  const accessToken = await token(), before = await state(), r = propose(), again = { ...structuredClone(r), request_id: randomUUID() };
  const pendingA = client.dispatch(r, { accessToken }); await entered.promise;
  const pendingB = client.dispatch(again, { accessToken });
  await traceStarted(transport, 2); await waitingOnLock(transport.traces[1].pid);
  held.resolve();
  const one = ok(r, await pendingA), two = ok(again, await pendingB);
  assert.deepEqual(two, one); assert.equal((await state()).items, before.items + 1); await cleanBindings();
});

test('WS12 authorization: read-only Actor, foreign scope, unverified sources, other Owner and revoked session write nothing', async () => {
  const { client } = await chain(), accessToken = await token(), snapshot = await state();
  const readOnly = propose({ key: 'synthetic-propose-key-0012' });
  serviceError(await client.dispatch(readOnly, { accessToken: await token({ session_id: S.sessionA2 }) }), 'FORBIDDEN', readOnly);
  const foreign = propose({ key: 'synthetic-propose-key-0013', record: draft({ scope: { kind: 'restricted', project_id: F.beta } }) });
  serviceError(await client.dispatch(foreign, { accessToken }), 'FORBIDDEN', foreign);
  const sourced = propose({ key: 'synthetic-propose-key-0014', record: draft({ source_refs: [{ id: F.id(4242), version: 1 }] }) });
  serviceError(await client.dispatch(sourced, { accessToken }), 'FORBIDDEN', sourced);
  const otherOwner = revise(F.itemB, 1, { key: 'synthetic-revise-key-0015' });
  serviceError(await client.dispatch(otherOwner, { accessToken }), 'NOT_FOUND', otherOwner);
  const badToken = propose({ key: 'synthetic-propose-key-0016' });
  serviceError(await client.dispatch(badToken, { accessToken: (await token()).slice(0, -2) + 'AA' }), 'UNAUTHENTICATED', badToken);
  await admin().query("UPDATE pi15_control.sessions SET state='revoked' WHERE issuer=$1 AND session_id=$2", [issuer, S.sessionA]);
  const revoked = propose({ key: 'synthetic-propose-key-0017' });
  serviceError(await client.dispatch(revoked, { accessToken }), 'UNAUTHENTICATED', revoked);
  assert.deepEqual(await state(), snapshot); await cleanBindings();
});

test('WS13 a replay re-checks CURRENT authority; an expired receipt is never re-executed', async () => {
  const { client } = await chain(), accessToken = await token(), r = propose();
  ok(r, await client.dispatch(r, { accessToken }));
  await admin().query("UPDATE pi14_core.grants SET state='revoked' WHERE grant_id=$1", [F.grantA]);
  const replay = { ...structuredClone(r), request_id: randomUUID() };
  serviceError(await client.dispatch(replay, { accessToken }), 'FORBIDDEN', replay); // Old authority returns nothing.
  await admin().query("UPDATE pi14_core.grants SET state='active' WHERE grant_id=$1", [F.grantA]);
  await admin().query("UPDATE pi1_memory_rpc_control_v1.used_keys SET receipt_deadline=clock_timestamp()-interval '1 second'");
  const snapshot = await state(), expired = { ...structuredClone(r), request_id: randomUUID() };
  serviceError(await client.dispatch(expired, { accessToken }), 'IDEMPOTENCY_EXPIRED', expired);
  const reused = propose({ record: draft({ title: 'Reusing an expired key' }) });
  serviceError(await client.dispatch(reused, { accessToken }), 'IDEMPOTENCY_CONFLICT', reused);
  assert.deepEqual(await state(), snapshot); await cleanBindings();
});

test('WS14 disabled by default, operation-restricted, and a fingerprint key-version mismatch writes nothing', async () => {
  // The placeholder identity is safe ONLY while PI-1.13 keeps identity out of both digests: pin that property.
  const bytes = Buffer.from(JSON.stringify(propose()));
  const one = fingerprinter.fingerprint(bytes, { owner_id: F.ownerA, actor_id: F.actorA }).fingerprint;
  const two = fingerprinter.fingerprint(bytes, { owner_id: F.ownerB, actor_id: F.actorB }).fingerprint;
  assert.deepEqual([one.key_digest, one.request_digest], [two.key_digest, two.request_digest]);
  let sends = 0;
  const counting = async () => { sends++; throw new Error('no'); };
  const off = await createWriteRpcBackend({ origin, fetchImpl: counting, identity, fingerprinter, credentials: () => ({ apiKey, gatewayToken }) });
  const r = propose();
  serviceError(await off.dispatch(Buffer.from(JSON.stringify(r)), 'Bearer ' + await token()), 'UNAVAILABLE', r);
  const { backend } = await chain({ fetchImpl: counting }), get = readRequest();
  serviceError(await backend.dispatch(Buffer.from(JSON.stringify(get)), 'Bearer ' + await token()), 'INVALID_REQUEST', get);
  const readBackend = await createReadRpcBackend({ origin, enabled: true, fetchImpl: counting, identity, credentials: () => ({ apiKey, gatewayToken }) });
  serviceError(await readBackend.dispatch(Buffer.from(JSON.stringify(r)), 'Bearer ' + await token()), 'INVALID_REQUEST', r);
  assert.equal(sends, 0);
  await setWritePolicy(db, { keyVersion: 'synthetic-2' });
  const { client } = await chain(), snapshot = await state(), mismatch = propose({ key: 'synthetic-propose-key-0018' });
  serviceError(await client.dispatch(mismatch, { accessToken: await token() }), 'UNAVAILABLE', mismatch);
  assert.deepEqual(await state(), snapshot); await cleanBindings();
});

test('WS15 after the single send, a malformed or oversized reply is UNKNOWN (UNAVAILABLE), never success or a final error', async () => {
  const replies = [
    () => new Response('{"api_version":"0.1"', { status: 200, headers: { 'content-type': 'application/json', 'cache-control': 'no-store' } }),
    () => new Response(JSON.stringify({ padding: 'x'.repeat(5000) }), { status: 200, headers: { 'content-type': 'application/json', 'cache-control': 'no-store' } }),
    () => new Response('{}', { status: 500, headers: { 'content-type': 'application/json', 'cache-control': 'no-store' } }),
  ];
  for (const make of replies) {
    let sends = 0;
    const { client } = await chain({ fetchImpl: async url => { sends++; const res = make(); Object.defineProperty(res, 'url', { value: url }); return res; } });
    const r = propose();
    serviceError(await client.dispatch(r, { accessToken: await token() }), 'UNAVAILABLE', r);
    assert.equal(sends, 1);
  }
});
