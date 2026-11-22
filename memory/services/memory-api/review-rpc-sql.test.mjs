import { test as nodeTest, before, beforeEach, after } from 'node:test';
import assert from 'node:assert/strict';
import { randomUUID, randomBytes, createSecretKey } from 'node:crypto';
import { setTimeout as delay } from 'node:timers/promises';
import { start, reset, bridge as readSqlBridge, networkDenials, origin, issuer, subjects, gatewayToken, apiKey,
  clients, F, S } from './sql-fixtures.mjs';
import { installWrite, setWritePolicy, writeBridge } from './write-sql-fixtures.mjs';
import { request as readRequest, search as readSearch, requestContextA, X } from '../../contracts/identity/read-api-fixtures.mjs';
import { validateExchange } from '../../contracts/memory-api/validate.mjs';
import { createWriteFingerprinter } from '../../contracts/memory-api/idempotency/fingerprint.mjs';
import { createMemoryApiClient } from '../../clients/memory-api/client.mjs';
import { createReadRpcBackend } from './rpc-backend.mjs';
import { createWriteRpcBackend, RPC_WRITE_PROFILE } from './write-rpc-backend.mjs';
import { createReadRpcHttpServer } from './rpc-http-host.mjs';
import { bridge as clientBridge } from './http-client-bridge-fixture.mjs';

// Local "save -> confirm -> read" chain: official client -> TEST-ONLY in-memory HTTP bridge -> restricted host (never
// listening) -> write backend (actual SDK, ES256, PI-1.13 digests) -> TEST-ONLY SDK/PG bridge -> fresh PostgreSQL 17 over
// its own Unix socket, write_dispatch and observed COMMIT; then the UNCHANGED read path. No PostgREST, TLS, TCP, cloud,
// real account or real data.
const test = (name, fn) => nodeTest(name, { timeout: 10000 }, fn);
const authority = 'memory.synthetic.invalid', serviceOrigin = 'https://' + authority;
const key = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign', 'verify']);
const publicKey = { ...await crypto.subtle.exportKey('jwk', key.publicKey), kid: 'review-rpc-sql', alg: 'ES256', use: 'sig' };
const encode = v => Buffer.from(JSON.stringify(v)).toString('base64url');
const deferred = () => { let resolve; const promise = new Promise(r => { resolve = r; }); return { promise, resolve }; };
// Synthetic per-run HMAC key held only in memory; never logged, persisted or read from the environment.
const fingerprinter = createWriteFingerprinter({ key_version: 'synthetic-1', hmac_key: createSecretKey(randomBytes(32)) });
// A second, separately enrolled Client of the SAME Actor, standing in for an agent/model working on the user's behalf.
const AGENT = F.id(9904);
let db;
async function token(changes = {}) {
  const now = Math.floor(Date.now() / 1000);
  const claims = { iss: issuer, sub: subjects.a, session_id: S.sessionA, iat: now - 2, exp: now + 240,
    aud: 'authenticated', role: 'authenticated', is_anonymous: false, aal: 'aal1', ...changes };
  const input = encode({ alg: 'ES256', typ: 'JWT', kid: publicKey.kid }) + '.' + encode(claims);
  return input + '.' + Buffer.from(await crypto.subtle.sign({ name: 'ECDSA', hash: 'SHA-256' }, key.privateKey, Buffer.from(input))).toString('base64url');
}
const agentToken = () => token({ session_id: X.sameActorSession });
const identity = { issuer, publicJWKS: { keys: [publicKey] }, maxTokenLifetimeSeconds: 600 };
async function chain({ hooks = {}, fetchImpl } = {}) {
  const transport = writeBridge(db, hooks);
  const backend = await createWriteRpcBackend({ origin, enabled: true, fetchImpl: fetchImpl ? fetchImpl(transport) : transport.fetch, identity,
    fingerprinter, credentials: () => ({ apiKey, gatewayToken }) });
  const client = createMemoryApiClient({ origin: serviceOrigin, fetchImpl: clientBridge(createReadRpcHttpServer(backend, { authority })) });
  return { client, transport, backend };
}
async function readClient() {
  const backend = await createReadRpcBackend({ origin, enabled: true, fetchImpl: readSqlBridge(db).fetch, identity,
    credentials: () => ({ apiKey, gatewayToken }) });
  return createMemoryApiClient({ origin: serviceOrigin, fetchImpl: clientBridge(createReadRpcHttpServer(backend, { authority })) });
}
const draft = (changes = {}) => ({ domain: 'engineering', kind: 'fact', title: 'Synthetic note: prefers tabs', payload: { sample: 'review' },
  scope: structuredClone(requestContextA.scope), source_refs: [], claimed_basis: 'user_stated', observed_at: null,
  valid_from: null, valid_until: null, ...changes });
const envelope = (operation, body, idempotencyKey) => ({ api_version: '0.1', request_id: randomUUID(),
  operation, context: structuredClone(requestContextA), body, idempotency_key: idempotencyKey });
const propose = ({ key: k = 'synthetic-propose-key-0001', record = draft() } = {}) => envelope('knowledge.propose', { record }, k);
const revise = (recordId, expectedVersion, { key: k = 'synthetic-revise-key-0001', record = draft({ title: 'Synthetic note: prefers spaces' }) } = {}) =>
  envelope('knowledge.revise', { record_id: recordId, expected_version: expectedVersion, record, reason_code: 'correction' }, k);
const review = (recordId, expectedVersion, decision = 'confirm', { key: k = 'synthetic-review-key-0001' } = {}) =>
  envelope('knowledge.review', { record_id: recordId, expected_version: expectedVersion, decision }, k);
const resend = r => ({ ...structuredClone(r), request_id: randomUUID() });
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
    reviews: await count('pi1_memory_rpc_control_v1.review_records'),
    states: (await admin().query("SELECT coalesce(string_agg(record_id::text||':'||current_version||':'||lifecycle_state,',' ORDER BY record_id),'') AS s FROM pi14_core.items")).rows[0].s };
}
async function cleanBindings() {
  for (const table of ['pi14_fixture.bindings', 'pi15_control.bound_sessions', 'pi1_memory_rpc_control_v1.bound_clients']) {
    assert.equal(await count(`${table} WHERE session_login='authenticator'`), 0);
  }
}
// Synthetic enrollment, done by the test administrator (no endpoint can enroll anything).
const enrollReviewer = (client = clients.a) => admin().query('INSERT INTO pi1_memory_rpc_control_v1.review_clients VALUES ($1,$2)', [F.ownerA, client]);
const grantReview = () => admin().query("UPDATE pi14_core.grants SET actions=array_append(actions,'review') WHERE grant_id=$1", [F.grantA]);
async function waitingOnLock(pid) {
  for (let i = 0; i < 400; i++) {
    const r = await admin().query('SELECT wait_event_type FROM pg_stat_activity WHERE pid=$1', [pid]);
    if (r.rows[0]?.wait_event_type === 'Lock') return;
    await delay(5);
  }
  assert.fail('SECOND_REVIEW_NEVER_WAITED_ON_THE_OWNER_LOCK');
}
async function traceStarted(transport, n) {
  for (let i = 0; i < 400 && (transport.traces.length < n || !transport.traces[n - 1].steps.includes('METHOD')); i++) await delay(5);
  assert(transport.traces.length >= n, 'SECOND_TRANSACTION_NEVER_STARTED');
}
before(async () => {
  db = await start();
  await installWrite(db);
  console.log('REVIEW_RPC_SQL_META ' + JSON.stringify({ engine: db.cluster.engine, ...db.cluster.settings,
    transport: 'official client + in-memory HTTP bridge + non-listening restricted host + write backend/SDK + in-process SDK/PG bridge + fresh PG Unix socket',
    operations: RPC_WRITE_PROFILE.operations, postgrest_running: false, http_listener: false, cloud_run: false }));
});
beforeEach(async () => {
  await reset(db); await setWritePolicy(db);
  // The agent Client: same Owner/Actor/destination as the user's Client, bound to its own session; never a reviewer.
  await admin().query("INSERT INTO pi1_memory_rpc_control_v1.clients VALUES ($1,$2,$3,$4,'active',1)", [F.ownerA, AGENT, F.actorA, F.local]);
  await admin().query('UPDATE pi1_memory_rpc_control_v1.session_clients SET client_id=$1 WHERE session_id=$2', [AGENT, X.sameActorSession]);
});
after(async () => { if (db) await db.close(); assert.equal(networkDenials(), 0); console.log('REVIEW_RPC_SQL_NETWORK_DENIALS 0'); });

test('WR01 save -> confirm -> read: the confirmed candidate becomes active and get/search show it', async () => {
  await enrollReviewer(); await grantReview();
  const { client, transport } = await chain(), reader = await readClient(), accessToken = await token();
  const p = propose(), created = ok(p, await client.dispatch(p, { accessToken: await agentToken() }));
  const hidden = await reader.dispatch(readRequest({ record: created.record_id }), { accessToken });
  assert.equal(hidden.error?.code, 'NOT_FOUND'); // Saved but unconfirmed: not an active memory yet.
  const before = await state(), r = review(created.record_id, 1), data = ok(r, await client.dispatch(r, { accessToken }));
  assert.equal(data.record_id, created.record_id); assert.equal(data.version, 2); assert.equal(data.outcome, 'confirmed');
  assert.equal(data.lifecycle_state, 'active'); assert.notEqual(data.revision_id, created.revision_id);
  assert.deepEqual(transport.traces.at(-1).steps, ['BEGIN', 'ROLE', 'METHOD', 'RPC', 'COMMIT']);
  assert.equal((await state()).revisions, before.revisions + 1); assert.equal((await state()).keys, before.keys + 1);
  const got = await reader.dispatch(readRequest({ record: created.record_id, requestId: randomUUID() }), { accessToken });
  assert.equal(got.status, 'ok', JSON.stringify(got));
  const m = got.data.item;
  assert.deepEqual([m.record_id, m.version, m.revision_id, m.lifecycle_state, m.title, m.payload],
    [created.record_id, 2, data.revision_id, 'active', p.body.record.title, { sample: 'review' }]);
  // Honest gap: the stated basis is kept; it is NOT relabelled user_confirmed while no Evidence can be served.
  assert.equal(m.assertion_basis, 'user_stated'); assert.deepEqual(m.evidence_refs, []); assert.equal(m.verification_at, null);
  const found = await reader.dispatch(readSearch({ query: 'Synthetic note', limit: 10, requestId: randomUUID() }), { accessToken });
  assert.equal(found.status, 'ok', JSON.stringify(found));
  assert(found.data.items.some(x => x.record_id === created.record_id && x.version === 2));
  // The server-bound review record: who, through which Client, which revision; digests only, no content.
  const rows = (await admin().query('SELECT decision,reviewer_actor_id,client_id,version,revision_id,content_digest FROM pi1_memory_rpc_control_v1.review_records')).rows;
  assert.equal(rows.length, 1);
  assert.deepEqual({ ...rows[0], content_digest: undefined }, { decision: 'confirm', reviewer_actor_id: F.actorA, client_id: clients.a,
    version: '2', revision_id: data.revision_id, content_digest: undefined });
  assert.match(rows[0].content_digest, /^[0-9a-f]{64}$/);
  await cleanBindings();
});

test('WR02 reject: the record becomes rejected, stays unreadable, and identical content is not re-proposed automatically', async () => {
  await enrollReviewer(); await grantReview();
  const { client } = await chain(), reader = await readClient(), accessToken = await token(), agent = await agentToken();
  const p = propose(), created = ok(p, await client.dispatch(p, { accessToken: agent }));
  const r = review(created.record_id, 1, 'reject'), data = ok(r, await client.dispatch(r, { accessToken }));
  assert.deepEqual([data.version, data.outcome, data.lifecycle_state], [2, 'rejected', 'rejected']);
  assert.equal((await reader.dispatch(readRequest({ record: created.record_id }), { accessToken })).error?.code, 'NOT_FOUND');
  const correct = revise(created.record_id, 2); // Terminal: a rejected record cannot be revised back into the queue.
  serviceError(await client.dispatch(correct, { accessToken: agent }), 'NOT_FOUND', correct);
  const again = propose({ key: 'synthetic-propose-key-0002' }), snapshot = await state();
  serviceError(await client.dispatch(again, { accessToken: agent }), 'FORBIDDEN', again); // The agent cannot re-propose it.
  assert.deepEqual(await state(), snapshot);
  const other = propose({ key: 'synthetic-propose-key-0003', record: draft({ title: 'Synthetic note: a different claim' }) });
  assert.equal(ok(other, await client.dispatch(other, { accessToken: agent })).outcome, 'created');
  const deliberate = propose({ key: 'synthetic-propose-key-0004' }); // The user's own review surface may save it again on purpose.
  assert.equal(ok(deliberate, await client.dispatch(deliberate, { accessToken })).lifecycle_state, 'candidate');
  await cleanBindings();
});

test('WR03 a model self-assessment is not a confirmation: an un-enrolled Client cannot review even with the review grant', async () => {
  await grantReview();
  const { client } = await chain(), agent = await agentToken();
  const p = propose(), created = ok(p, await client.dispatch(p, { accessToken: agent })), snapshot = await state();
  const self = review(created.record_id, 1);
  serviceError(await client.dispatch(self, { accessToken: agent }), 'FORBIDDEN', self); // Same Actor, agent Client.
  const user = review(created.record_id, 1, 'confirm', { key: 'synthetic-review-key-0002' });
  serviceError(await client.dispatch(user, { accessToken: await token() }), 'FORBIDDEN', user); // Nobody enrolled yet.
  await enrollReviewer(clients.a2); // Enrolling ANOTHER Client gives neither of these any power.
  const still = review(created.record_id, 1, 'confirm', { key: 'synthetic-review-key-0003' });
  serviceError(await client.dispatch(still, { accessToken: agent }), 'FORBIDDEN', still);
  // A body cannot smuggle a confirmation claim: the official client refuses extra fields before anything is sent.
  const smuggled = review(created.record_id, 1, 'confirm', { key: 'synthetic-review-key-0004' });
  smuggled.body.claimed_basis = 'user_confirmed';
  const sendsBefore = (await state()).keys;
  await assert.rejects(client.dispatch(smuggled, { accessToken: agent }), e => e.code === 'INVALID_REQUEST'); // Refused locally.
  assert.equal((await state()).keys, sendsBefore);
  const { backend } = await chain(); // Raw bytes straight to the backend: refused before the single send.
  assert.deepEqual(await backend.dispatch(Buffer.from(JSON.stringify(smuggled)), 'Bearer ' + agent), { api_version: '0.1', request_id: null,
    operation: null, status: 'error', error: { code: 'INVALID_REQUEST', retryable: false } }); // An invalid envelope is not echoed.
  // Even if a confirmation claim were injected after the backend (in transit), the database refuses it.
  const injected = await chain({ fetchImpl: transport => async (url, init) => {
    const args = JSON.parse(init.body); args.p_request.body.claimed_basis = 'user_confirmed';
    return transport.fetch(url, { ...init, body: JSON.stringify(args) });
  } });
  const inTransit = review(created.record_id, 1, 'confirm', { key: 'synthetic-review-key-0005' });
  // The DB refuses it; the backend cannot match that unechoed refusal to its request, so it says UNKNOWN, never success.
  serviceError(await injected.client.dispatch(inTransit, { accessToken: agent }), 'UNAVAILABLE', inTransit);
  assert.equal(JSON.parse(injected.transport.traces.at(-1).body).error.code, 'INVALID_REQUEST');
  assert.deepEqual(await state(), snapshot);
  assert.equal(await count('pi1_memory_rpc_control_v1.review_records'), 0); await cleanBindings();
});

test('WR04 a resend replays the original receipt; there is no unchanged path; the same key with another decision conflicts', async () => {
  await enrollReviewer(); await grantReview();
  const { client } = await chain(), accessToken = await token();
  const p = propose(), created = ok(p, await client.dispatch(p, { accessToken }));
  const r = review(created.record_id, 1), original = ok(r, await client.dispatch(r, { accessToken })), snapshot = await state();
  for (let i = 0; i < 2; i++) { const again = resend(r); assert.deepEqual(ok(again, await client.dispatch(again, { accessToken })), original); }
  const flipped = review(created.record_id, 1, 'reject');
  serviceError(await client.dispatch(flipped, { accessToken }), 'IDEMPOTENCY_CONFLICT', flipped);
  const twice = review(created.record_id, 2, 'confirm', { key: 'synthetic-review-key-0002' }); // Already active: not "unchanged".
  serviceError(await client.dispatch(twice, { accessToken }), 'VERSION_CONFLICT', twice);
  const stale = review(created.record_id, 1, 'confirm', { key: 'synthetic-review-key-0003' });
  serviceError(await client.dispatch(stale, { accessToken }), 'VERSION_CONFLICT', stale);
  assert.deepEqual(await state(), snapshot);
  // The replay of a REJECT still works although the record itself is now terminal.
  const q = propose({ key: 'synthetic-propose-key-0002', record: draft({ title: 'Synthetic note: to be rejected' }) });
  const second = ok(q, await client.dispatch(q, { accessToken }));
  const no = review(second.record_id, 1, 'reject', { key: 'synthetic-review-key-0004' }), rejected = ok(no, await client.dispatch(no, { accessToken }));
  const afterReject = await state(), replay = resend(no);
  assert.deepEqual(ok(replay, await client.dispatch(replay, { accessToken })), rejected); assert.deepEqual(await state(), afterReject);
  await cleanBindings();
});

test('WR05 only the exact current candidate can be confirmed: a stale version conflicts, the current one confirms the corrected text', async () => {
  await enrollReviewer(); await grantReview();
  const { client } = await chain(), accessToken = await token(), reader = await readClient();
  const p = propose(), created = ok(p, await client.dispatch(p, { accessToken }));
  const fix = revise(created.record_id, 1); ok(fix, await client.dispatch(fix, { accessToken })); // Version 2 candidate.
  const snapshot = await state(), stale = review(created.record_id, 1);
  serviceError(await client.dispatch(stale, { accessToken }), 'VERSION_CONFLICT', stale); // The user saw version 1, not 2.
  assert.deepEqual(await state(), snapshot);
  const current = review(created.record_id, 2, 'confirm', { key: 'synthetic-review-key-0002' });
  assert.equal(ok(current, await client.dispatch(current, { accessToken })).version, 3);
  const got = await reader.dispatch(readRequest({ record: created.record_id }), { accessToken });
  assert.equal(got.data.item.title, fix.body.record.title); await cleanBindings();
});

test('WR06 an already active memory is not reviewable; correcting it returns it to candidate and it can be confirmed again', async () => {
  await enrollReviewer(); await grantReview();
  const { client } = await chain(), accessToken = await token(), reader = await readClient(), snapshot = await state();
  const active = review(F.itemA, 1);
  serviceError(await client.dispatch(active, { accessToken }), 'VERSION_CONFLICT', active);
  assert.deepEqual(await state(), snapshot);
  const fix = revise(F.itemA, 1, { record: draft({ title: 'Read sample Alpha corrected' }) });
  assert.equal(ok(fix, await client.dispatch(fix, { accessToken })).lifecycle_state, 'candidate');
  const confirm = review(F.itemA, 2, 'confirm', { key: 'synthetic-review-key-0002' });
  assert.equal(ok(confirm, await client.dispatch(confirm, { accessToken })).lifecycle_state, 'active');
  const got = await reader.dispatch(readRequest({ requestId: randomUUID() }), { accessToken });
  assert.equal(got.data.item.title, 'Read sample Alpha corrected'); assert.equal(got.data.item.version, 3);
  await cleanBindings();
});

test('WR07 authorization: missing grant, other Owner, unknown record, read-only Client and revoked session review nothing', async () => {
  await enrollReviewer();
  const { client } = await chain(), accessToken = await token();
  const p = propose(), created = ok(p, await client.dispatch(p, { accessToken })), snapshot = await state();
  const noGrant = review(created.record_id, 1); // Enrolled Client, but no 'review' grant: indistinguishable from absent.
  serviceError(await client.dispatch(noGrant, { accessToken }), 'NOT_FOUND', noGrant);
  await grantReview();
  const otherOwner = review(F.itemB, 1, 'confirm', { key: 'synthetic-review-key-0002' });
  serviceError(await client.dispatch(otherOwner, { accessToken }), 'NOT_FOUND', otherOwner);
  const unknown = review(randomUUID(), 1, 'confirm', { key: 'synthetic-review-key-0003' });
  serviceError(await client.dispatch(unknown, { accessToken }), 'NOT_FOUND', unknown);
  const readOnly = review(created.record_id, 1, 'confirm', { key: 'synthetic-review-key-0004' });
  serviceError(await client.dispatch(readOnly, { accessToken: await token({ session_id: S.sessionA2 }) }), 'FORBIDDEN', readOnly);
  const badToken = review(created.record_id, 1, 'confirm', { key: 'synthetic-review-key-0005' });
  serviceError(await client.dispatch(badToken, { accessToken: accessToken.slice(0, -2) + 'AA' }), 'UNAUTHENTICATED', badToken);
  await admin().query("UPDATE pi15_control.sessions SET state='revoked' WHERE issuer=$1 AND session_id=$2", [issuer, S.sessionA]);
  const revoked = review(created.record_id, 1, 'confirm', { key: 'synthetic-review-key-0006' });
  serviceError(await client.dispatch(revoked, { accessToken }), 'UNAUTHENTICATED', revoked);
  const after = await state();
  assert.equal(after.items, snapshot.items); assert.equal(after.revisions, snapshot.revisions); assert.equal(after.states, snapshot.states);
  assert.equal(after.keys, snapshot.keys); assert.equal(after.reviews, 0); await cleanBindings();
});

test('WR08 a replay re-checks CURRENT authority and enrollment; an expired receipt is never re-executed', async () => {
  await enrollReviewer(); await grantReview();
  const { client } = await chain(), accessToken = await token();
  const p = propose(), created = ok(p, await client.dispatch(p, { accessToken }));
  const r = review(created.record_id, 1); ok(r, await client.dispatch(r, { accessToken }));
  const snapshot = await state();
  await admin().query("UPDATE pi14_core.grants SET actions=array_remove(actions,'review') WHERE grant_id=$1", [F.grantA]);
  const noGrant = resend(r); serviceError(await client.dispatch(noGrant, { accessToken }), 'NOT_FOUND', noGrant);
  await grantReview();
  await admin().query('DELETE FROM pi1_memory_rpc_control_v1.review_clients');
  const unenrolled = resend(r); serviceError(await client.dispatch(unenrolled, { accessToken }), 'FORBIDDEN', unenrolled);
  await enrollReviewer();
  await admin().query("UPDATE pi1_memory_rpc_control_v1.used_keys SET receipt_deadline=clock_timestamp()-interval '1 second' WHERE operation='knowledge.review'");
  const expired = resend(r); serviceError(await client.dispatch(expired, { accessToken }), 'IDEMPOTENCY_EXPIRED', expired);
  assert.deepEqual(await state(), snapshot); await cleanBindings();
});

test('WR09 confirm and reject racing on the same candidate: one wins, the other waits on the Owner lock and conflicts', async () => {
  await enrollReviewer(); await grantReview();
  const setup = await chain(), accessToken = await token(), p = propose();
  const created = ok(p, await setup.client.dispatch(p, { accessToken }));
  const entered = deferred(), held = deferred();
  let first = true;
  const { client, transport } = await chain({ hooks: { async beforeCommit() { if (first) { first = false; entered.resolve(); await held.promise; } } } });
  const a = review(created.record_id, 1, 'confirm', { key: 'synthetic-review-key-000A' });
  const b = review(created.record_id, 1, 'reject', { key: 'synthetic-review-key-000B' });
  const pendingA = client.dispatch(a, { accessToken }); await entered.promise;
  const pendingB = client.dispatch(b, { accessToken });
  await traceStarted(transport, 2); await waitingOnLock(transport.traces[1].pid);
  held.resolve();
  assert.equal(ok(a, await pendingA).lifecycle_state, 'active'); serviceError(await pendingB, 'VERSION_CONFLICT', b);
  assert.deepEqual((await admin().query('SELECT decision FROM pi1_memory_rpc_control_v1.review_records')).rows, [{ decision: 'confirm' }]);
  await cleanBindings();
});

test('WR10 a response lost after COMMIT is UNAVAILABLE (never "confirmed"); the retry returns the same receipt once', async () => {
  await enrollReviewer(); await grantReview();
  let lose = false;
  const { client, transport } = await chain({ hooks: { async afterCommit() { if (lose) { lose = false; throw new Error('lost'); } } } });
  const accessToken = await token(), p = propose(), created = ok(p, await client.dispatch(p, { accessToken }));
  lose = true;
  const r = review(created.record_id, 1), before = await state();
  serviceError(await client.dispatch(r, { accessToken }), 'UNAVAILABLE', r);
  assert.equal(transport.traces.at(-1).committed, true); assert.equal(transport.traces.length, 2); // One send, no automatic retry.
  const stored = JSON.parse(transport.traces.at(-1).body).data, retry = resend(r);
  assert.deepEqual(ok(retry, await client.dispatch(retry, { accessToken })), stored);
  const after = await state();
  assert.equal(after.revisions, before.revisions + 1); assert.equal(after.reviews, 1); assert.equal(after.keys, before.keys + 1);
  await cleanBindings();
});

test('WR11 the backend refuses a reply whose receipt does not match the decision or version (UNKNOWN, never success)', async () => {
  await enrollReviewer(); await grantReview();
  const setup = await chain(), accessToken = await token();
  const tamperings = [d => ({ ...d, outcome: 'rejected', lifecycle_state: 'rejected' }), d => ({ ...d, version: d.version + 1 }),
    d => ({ ...d, lifecycle_state: 'candidate' }), d => ({ ...d, lifecycle_state: 'rejected' })];
  for (const [n, tamper] of tamperings.entries()) {
    const p = propose({ key: 'synthetic-propose-key-01' + n, record: draft({ title: 'Synthetic note: tamper ' + n }) });
    const created = ok(p, await setup.client.dispatch(p, { accessToken }));
    let sends = 0;
    const { client } = await chain({ fetchImpl: transport => async (url, init) => {
      sends++;
      const real = await transport.fetch(url, init), body = JSON.parse(await real.text());
      body.data = tamper(body.data);
      const text = JSON.stringify(body), headers = new Headers(real.headers);
      headers.set('content-length', String(Buffer.byteLength(text)));
      const forged = new Response(text, { status: 200, headers }); Object.defineProperty(forged, 'url', { value: url }); return forged;
    } });
    const r = review(created.record_id, 1, 'confirm', { key: 'synthetic-review-key-01' + n });
    serviceError(await client.dispatch(r, { accessToken }), 'UNAVAILABLE', r); assert.equal(sends, 1);
  }
  await cleanBindings();
});

test('WR12 privilege boundary: only the reviewer path activates; enrollment is authority data; nothing is exposed to the gateway', async () => {
  const q = async (sql, params) => (await admin().query(sql, params)).rows[0].v;
  for (const fn of ['pi1_memory_rpc_private_v1.apply_review(jsonb,jsonb)', 'pi1_memory_rpc_private_v1.apply_write(jsonb,jsonb)',
    'pi1_memory_rpc_private_v1.bound_client_id()']) {
    assert.equal(await q('SELECT has_function_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_gateway_v1', fn, 'EXECUTE']), false, fn);
  }
  for (const t of ['pi1_memory_rpc_control_v1.review_records', 'pi1_memory_rpc_control_v1.review_clients']) {
    for (const priv of ['SELECT', 'INSERT', 'UPDATE', 'DELETE']) {
      assert.equal(await q('SELECT has_table_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_gateway_v1', t, priv]), false, t + priv);
    }
    assert.equal(await q('SELECT has_table_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_writer_v1', t, 'INSERT']), false, t);
  }
  // The writer's own item policies can never produce active/rejected; review has no UPDATE/DELETE on its records.
  assert.equal(await q("SELECT count(*)::integer AS v FROM pg_policies WHERE schemaname='pi14_core' AND tablename='items' AND 'pi1_memory_rpc_writer_v1'=ANY(roles) AND (coalesce(with_check,'') ~ 'active' OR coalesce(with_check,'') ~ 'rejected')"), 0);
  assert.equal(await q('SELECT has_table_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_reviewer_v1', 'pi1_memory_rpc_control_v1.review_records', 'UPDATE']), false);
  assert.equal(await q('SELECT has_table_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_reviewer_v1', 'pi14_core.items', 'INSERT']), false);
  const epoch = await q('SELECT policy_epoch AS v FROM pi14_core.principals WHERE owner_id=$1', [F.ownerA]);
  await enrollReviewer();
  assert.equal(BigInt(await q('SELECT policy_epoch AS v FROM pi14_core.principals WHERE owner_id=$1', [F.ownerA])), BigInt(epoch) + 1n);
  assert.deepEqual(RPC_WRITE_PROFILE.operations, ['knowledge.propose', 'knowledge.revise', 'knowledge.review']);
});
