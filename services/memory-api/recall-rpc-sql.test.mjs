import { test as nodeTest, before, beforeEach, after } from 'node:test';
import assert from 'node:assert/strict';
import { randomUUID, randomBytes, createSecretKey } from 'node:crypto';
import { setTimeout as delay } from 'node:timers/promises';
import { start, reset, bridge as readSqlBridge, networkDenials, origin, issuer, subjects, gatewayToken, apiKey,
  clients, F, S } from './sql-fixtures.mjs';
import { installWrite, setWritePolicy, writeBridge } from './write-sql-fixtures.mjs';
import { installRecall, recallBridge } from './recall-sql-fixtures.mjs';
import { request as readRequest, search as readSearch, requestContextA } from '../../contracts/identity/read-api-fixtures.mjs';
import { validateExchange } from '../../contracts/memory-api/validate.mjs';
import { createWriteFingerprinter } from '../../contracts/memory-api/idempotency/fingerprint.mjs';
import { createMemoryApiClient } from '../../clients/memory-api/client.mjs';
import { createReadRpcBackend } from './rpc-backend.mjs';
import { createWriteRpcBackend } from './write-rpc-backend.mjs';
import { createRecallRpcBackend, RPC_RECALL_PROFILE } from './recall-rpc-backend.mjs';
import { createReadRpcHttpServer } from './rpc-http-host.mjs';
import { bridge as clientBridge } from './http-client-bridge-fixture.mjs';

// "Say -> remember -> recall": official client -> TEST-ONLY in-memory HTTP bridge -> restricted host (never listening)
// -> write / recall backend (actual SDK, ES256) -> TEST-ONLY SDK/PG bridge -> fresh PostgreSQL 17 over its own Unix
// socket and observed COMMIT. The ordinary read path is used unchanged. No PostgREST, TLS, TCP, cloud or real data.
const test = (name, fn) => nodeTest(name, { timeout: 10000 }, fn);
const authority = 'memory.synthetic.invalid', serviceOrigin = 'https://' + authority;
const key = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign', 'verify']);
const publicKey = { ...await crypto.subtle.exportKey('jwk', key.publicKey), kid: 'recall-rpc-sql', alg: 'ES256', use: 'sig' };
const encode = v => Buffer.from(JSON.stringify(v)).toString('base64url');
const deferred = () => { let resolve; const promise = new Promise(r => { resolve = r; }); return { promise, resolve }; };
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
const credentials = () => ({ apiKey, gatewayToken });
const clientFor = backend => createMemoryApiClient({ origin: serviceOrigin, fetchImpl: clientBridge(createReadRpcHttpServer(backend, { authority })) });
async function writer(hooks = {}) {
  const transport = writeBridge(db, hooks);
  return { client: clientFor(await createWriteRpcBackend({ origin, enabled: true, fetchImpl: transport.fetch, identity, fingerprinter, credentials })), transport };
}
async function recaller({ hooks = {}, fetchImpl } = {}) {
  const transport = recallBridge(db, hooks);
  const backend = await createRecallRpcBackend({ origin, enabled: true, fetchImpl: fetchImpl ? fetchImpl(transport) : transport.fetch, identity, credentials });
  return { client: clientFor(backend), transport, backend };
}
async function reader() {
  return clientFor(await createReadRpcBackend({ origin, enabled: true, fetchImpl: readSqlBridge(db).fetch, identity, credentials }));
}
// What the user said, kept as said: the words, when, and in what situation. The title carries the searchable words.
const said = (title, payload, observedAt, changes = {}) => ({ domain: 'engineering', kind: 'fact', title, payload,
  scope: structuredClone(requestContextA.scope), source_refs: [], claimed_basis: 'user_stated', observed_at: observedAt,
  valid_from: null, valid_until: null, ...changes });
let keyN = 0;
const propose = record => ({ api_version: '0.1', request_id: randomUUID(), operation: 'knowledge.propose',
  context: structuredClone(requestContextA), body: { record }, idempotency_key: 'synthetic-recall-key-' + String(++keyN).padStart(4, '0') });
const recallSearch = (query, { states = ['active', 'candidate'], limit = 10, cursor = null, filter = {} } = {}) =>
  readSearch({ query, limit, cursor, requestId: randomUUID(), filter: { ...(states ? { states } : {}), ...filter } });
const recallGet = record => readRequest({ record, requestId: randomUUID() });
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
}
const admin = () => db.cluster.admin;
const count = async (sql, params = []) => (await admin().query(`SELECT count(*)::integer AS n FROM ${sql}`, params)).rows[0].n;
const grant = action => admin().query('UPDATE pi14_core.grants SET actions=array_append(actions,$2) WHERE grant_id=$1', [F.grantA, action]);
async function cleanBindings() {
  for (const table of ['pi14_fixture.bindings', 'pi15_control.bound_sessions', 'pi1_memory_rpc_control_v1.bound_clients']) {
    assert.equal(await count(`${table} WHERE session_login='authenticator'`), 0);
  }
}
async function save(client, accessToken, record) { const r = propose(record); return ok(r, await client.dispatch(r, { accessToken })); }
const coriander = {
  love: said('你说过：我超爱香菜', { words: '我超爱香菜', situation: '聊到吃的', tone: '轻松' }, '2026-03-02T12:00:00.000Z'),
  hate: said('你说过：香菜真难吃', { words: '香菜真难吃', situation: '吃午饭时', tone: '抱怨' }, '2026-05-08T04:30:00.000Z'),
  why: said('你解释过：喜欢香菜，只是那天不想吃', { words: '我确实喜欢香菜，就是今天不太想吃', situation: '被问到前后矛盾时', tone: '解释' }, '2026-05-08T04:35:00.000Z'),
};
before(async () => {
  db = await start();
  await installWrite(db); await installRecall(db);
  console.log('RECALL_RPC_SQL_META ' + JSON.stringify({ engine: db.cluster.engine, ...db.cluster.settings,
    transport: 'official client + in-memory HTTP bridge + non-listening restricted host + recall/write backend/SDK + in-process SDK/PG bridge + fresh PG Unix socket',
    operations: RPC_RECALL_PROFILE.operations, states: RPC_RECALL_PROFILE.states, postgrest_running: false, http_listener: false, cloud_run: false }));
});
beforeEach(async () => { await reset(db); await setWritePolicy(db); });
after(async () => { if (db) await db.close(); assert.equal(networkDenials(), 0); console.log('RECALL_RPC_SQL_NETWORK_DENIALS 0'); });

test('RC01 what you said is recallable without any confirmation, with its date and situation; the ordinary read path is unchanged', async () => {
  await grant('recall');
  const accessToken = await token(), { client: w } = await writer(), { client: rc, transport } = await recaller();
  const saved = await save(w, accessToken, coriander.love);
  assert.equal(saved.lifecycle_state, 'candidate'); // Contract: still saved as candidate; nothing is relabelled or activated.
  const r = recallSearch('香菜'), data = ok(r, await rc.dispatch(r, { accessToken }));
  assert.equal(data.items.length, 1); assert.equal(data.next_cursor, null);
  const m = data.items[0];
  assert.deepEqual([m.record_id, m.title, m.payload, m.observed_at, m.lifecycle_state, m.assertion_basis, m.evidence_refs],
    [saved.record_id, coriander.love.title, coriander.love.payload, '2026-03-02T12:00:00.000Z', 'candidate', 'user_stated', []]);
  assert.match(m.created_at, /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$/); // When it was remembered, besides when it was said.
  const g = recallGet(saved.record_id); assert.deepEqual(ok(g, await rc.dispatch(g, { accessToken })).item, m);
  assert.deepEqual(transport.traces.map(t => t.steps.join()), ['BEGIN,ROLE,METHOD,RPC,COMMIT', 'BEGIN,ROLE,METHOD,RPC,COMMIT']);
  assert.deepEqual(transport.traces[0].args.p_profile, RPC_RECALL_PROFILE.id);
  // The ordinary read path still serves active memories only and refuses a candidate filter before sending.
  const plain = await reader();
  assert.equal((await plain.dispatch(recallGet(saved.record_id), { accessToken })).error?.code, 'NOT_FOUND');
  const asking = recallSearch('香菜'); serviceError(await plain.dispatch(asking, { accessToken }), 'FORBIDDEN', asking);
  await cleanBindings();
});

test('RC02 contradictions are kept side by side: loving coriander, finding it awful, and the explanation all remain', async () => {
  await grant('recall');
  const accessToken = await token(), { client: w } = await writer(), { client: rc } = await recaller();
  const ids = [];
  for (const record of [coriander.love, coriander.hate, coriander.why]) ids.push((await save(w, accessToken, record)).record_id);
  const r = recallSearch('香菜'), items = ok(r, await rc.dispatch(r, { accessToken })).items;
  assert.deepEqual(items.map(i => i.record_id).sort(), [...ids].sort());
  const byWords = Object.fromEntries(items.map(i => [i.payload.words, [i.observed_at, i.payload.situation, i.version]]));
  assert.deepEqual(byWords, {
    '我超爱香菜': ['2026-03-02T12:00:00.000Z', '聊到吃的', 1],
    '香菜真难吃': ['2026-05-08T04:30:00.000Z', '吃午饭时', 1],
    '我确实喜欢香菜，就是今天不太想吃': ['2026-05-08T04:35:00.000Z', '被问到前后矛盾时', 1],
  }); // Nothing overwrote anything; each moment keeps its own date and situation.
  assert.equal(await count('pi14_core.revisions WHERE record_id=ANY($1::uuid[])', [ids]), 3);
  await cleanBindings();
});

test('RC03 an AI guess is not passed off as your words: hidden from recall until you confirm it', async () => {
  await grant('recall'); await grant('review');
  await admin().query('INSERT INTO pi1_memory_rpc_control_v1.review_clients VALUES ($1,$2)', [F.ownerA, clients.a]);
  const accessToken = await token(), { client: w } = await writer(), { client: rc } = await recaller();
  const guess = await save(w, accessToken, said('推测：你好像喜欢香菜', { guess: true }, null, { claimed_basis: 'inferred' }));
  const unknown = await save(w, accessToken, said('来源不明：香菜', { guess: true }, null, { claimed_basis: 'unknown' }));
  const seen = await save(w, accessToken, said('观察到：点了香菜', { guess: true }, null, { claimed_basis: 'observed' }));
  const r = recallSearch('香菜'); assert.deepEqual(ok(r, await rc.dispatch(r, { accessToken })).items, []);
  for (const id of [guess.record_id, unknown.record_id, seen.record_id]) {
    const g = recallGet(id); serviceError(await rc.dispatch(g, { accessToken }), 'NOT_FOUND', g);
  }
  const confirm = { api_version: '0.1', request_id: randomUUID(), operation: 'knowledge.review', context: structuredClone(requestContextA),
    body: { record_id: guess.record_id, expected_version: 1, decision: 'confirm' }, idempotency_key: 'synthetic-recall-review-0001' };
  ok(confirm, await w.dispatch(confirm, { accessToken }));
  const again = recallSearch('香菜'), items = ok(again, await rc.dispatch(again, { accessToken })).items;
  assert.deepEqual(items.map(i => [i.record_id, i.lifecycle_state, i.assertion_basis]), [[guess.record_id, 'active', 'inferred']]);
  await cleanBindings();
});

test('RC04 content you rejected is never recalled', async () => {
  await grant('recall'); await grant('review');
  await admin().query('INSERT INTO pi1_memory_rpc_control_v1.review_clients VALUES ($1,$2)', [F.ownerA, clients.a]);
  const accessToken = await token(), { client: w } = await writer(), { client: rc } = await recaller();
  const saved = await save(w, accessToken, coriander.hate);
  const reject = { api_version: '0.1', request_id: randomUUID(), operation: 'knowledge.review', context: structuredClone(requestContextA),
    body: { record_id: saved.record_id, expected_version: 1, decision: 'reject' }, idempotency_key: 'synthetic-recall-review-0002' };
  assert.equal(ok(reject, await w.dispatch(reject, { accessToken })).lifecycle_state, 'rejected');
  const r = recallSearch('香菜'); assert.deepEqual(ok(r, await rc.dispatch(r, { accessToken })).items, []);
  const g = recallGet(saved.record_id); serviceError(await rc.dispatch(g, { accessToken }), 'NOT_FOUND', g);
  await cleanBindings();
});

test('RC05 permission: without "recall" nothing unconfirmed shows; other states, other people and revoked sessions get nothing', async () => {
  const accessToken = await token(), { client: w } = await writer(), { client: rc, transport } = await recaller();
  const saved = await save(w, accessToken, coriander.love);
  const noGrant = recallSearch('香菜'); assert.deepEqual(ok(noGrant, await rc.dispatch(noGrant, { accessToken })).items, []);
  const noGrantGet = recallGet(saved.record_id); serviceError(await rc.dispatch(noGrantGet, { accessToken }), 'NOT_FOUND', noGrantGet);
  await grant('recall');
  const sends = transport.traces.length;
  for (const states of [['deprecated'], ['candidate', 'rejected'], ['superseded']]) {
    const r = recallSearch('香菜', { states }); serviceError(await rc.dispatch(r, { accessToken }), 'FORBIDDEN', r);
  }
  assert.equal(transport.traces.length, sends); // Refused before the single send.
  const readOnly = recallSearch('香菜'); // Actor A2: read/search on another scope only, no recall.
  assert.deepEqual(ok(readOnly, await rc.dispatch(readOnly, { accessToken: await token({ session_id: S.sessionA2 }) })).items, []);
  const other = recallGet(F.itemB); serviceError(await rc.dispatch(other, { accessToken }), 'NOT_FOUND', other);
  // The recall grant covers its own scope only: a statement saved elsewhere stays invisible.
  await admin().query("UPDATE pi14_core.grants SET actions=array_remove(actions,'recall') WHERE grant_id=$1", [F.grantA]);
  await admin().query("INSERT INTO pi14_core.grants VALUES ($1,$2,$3,$4,'allow','active',ARRAY['read','search','recall'],ARRAY['engineering'],ARRAY['fact'],ARRAY['standard'],'development',$5,'2000-01-01Z',NULL)",
    [F.ownerA, F.id(699), F.actorA, F.scopeBeta, F.local]);
  const elsewhere = recallSearch('香菜'); assert.deepEqual(ok(elsewhere, await rc.dispatch(elsewhere, { accessToken })).items, []);
  // The database refuses other states on its own too (replaying a genuine, still-valid identity past the backend).
  const real = transport.traces.at(-1).args;
  for (const states of [['rejected'], ['candidate', 'deprecated']]) {
    const forged = structuredClone(real); forged.p_request.request_id = randomUUID(); forged.p_request.body.filter.states = states;
    const reply = JSON.parse(await (await transport.fetch(origin + RPC_RECALL_PROFILE.path, { method: 'POST', redirect: 'error',
      headers: { 'content-profile': RPC_RECALL_PROFILE.schema, authorization: 'Bearer ' + gatewayToken, apikey: apiKey },
      body: JSON.stringify(forged) })).text());
    assert.deepEqual([reply.status, reply.error?.code], ['error', 'FORBIDDEN'], JSON.stringify(states));
  }
  // "recall" alone is not reading: without read/search nothing at all is returned, not even active memories.
  await admin().query("UPDATE pi14_core.grants SET actions=ARRAY['recall'] WHERE owner_id=$1", [F.ownerA]);
  const recallOnly = recallSearch('Read sample'); assert.deepEqual(ok(recallOnly, await rc.dispatch(recallOnly, { accessToken })).items, []);
  const recallOnlyHere = recallSearch('香菜'); assert.deepEqual(ok(recallOnlyHere, await rc.dispatch(recallOnlyHere, { accessToken })).items, []);
  await admin().query("UPDATE pi15_control.sessions SET state='revoked' WHERE issuer=$1 AND session_id=$2", [issuer, S.sessionA]);
  const revoked = recallSearch('香菜'); serviceError(await rc.dispatch(revoked, { accessToken }), 'UNAUTHENTICATED', revoked);
  await cleanBindings();
});

test('RC06 by default recall is active-only like the contract; asking for candidates only gives candidates; a correction recalls its latest wording', async () => {
  await grant('recall');
  const accessToken = await token(), { client: w } = await writer(), { client: rc } = await recaller();
  const saved = await save(w, accessToken, said('Read sample: what you said about tabs', { words: 'I like tabs' }, '2026-04-01T00:00:00.000Z'));
  const plainDefault = recallSearch('Read sample', { states: null }), d = ok(plainDefault, await rc.dispatch(plainDefault, { accessToken })).items;
  assert(d.length > 0 && d.every(i => i.lifecycle_state === 'active') && !d.some(i => i.record_id === saved.record_id));
  const onlyCandidates = recallSearch('Read sample', { states: ['candidate'] });
  assert.deepEqual(ok(onlyCandidates, await rc.dispatch(onlyCandidates, { accessToken })).items.map(i => i.record_id), [saved.record_id]);
  const fix = { api_version: '0.1', request_id: randomUUID(), operation: 'knowledge.revise', context: structuredClone(requestContextA),
    body: { record_id: saved.record_id, expected_version: 1, reason_code: 'correction',
      record: said('Read sample: what you said about tabs, corrected', { words: 'I like tabs, but spaces at work' }, '2026-04-01T00:00:00.000Z') },
    idempotency_key: 'synthetic-recall-revise-0001' };
  ok(fix, await w.dispatch(fix, { accessToken }));
  const g = recallGet(saved.record_id), item = ok(g, await rc.dispatch(g, { accessToken })).item;
  assert.deepEqual([item.version, item.payload.words, item.lifecycle_state], [2, 'I like tabs, but spaces at work', 'candidate']);
  assert.equal(await count('pi14_core.revisions WHERE record_id=$1', [saved.record_id]), 2); // The earlier wording is kept as history.
  await cleanBindings();
});

test('RC07 paging is stable and bound: a cursor continues the same recall and goes stale when memories change', async () => {
  await grant('recall');
  const accessToken = await token(), { client: w } = await writer(), { client: rc } = await recaller();
  for (const record of [coriander.love, coriander.hate, coriander.why]) await save(w, accessToken, record);
  const first = recallSearch('香菜', { limit: 2 }), page1 = ok(first, await rc.dispatch(first, { accessToken }));
  assert.equal(page1.items.length, 2); assert.match(page1.next_cursor, /^[A-Za-z0-9_-]{43}$/);
  const second = recallSearch('香菜', { limit: 2, cursor: page1.next_cursor }), page2 = ok(second, await rc.dispatch(second, { accessToken }));
  assert.equal(page2.items.length, 1); assert.equal(page2.next_cursor, null);
  assert.equal(new Set([...page1.items, ...page2.items].map(i => i.record_id)).size, 3);
  const otherQuery = recallSearch('你说过', { limit: 2, cursor: page1.next_cursor });
  serviceError(await rc.dispatch(otherQuery, { accessToken }), 'STALE_CURSOR', otherQuery); // Bound to the same recall.
  const plainCursor = readSearch({ query: '香菜', limit: 2, cursor: page1.next_cursor, requestId: randomUUID(), filter: {} });
  serviceError(await (await reader()).dispatch(plainCursor, { accessToken }), 'STALE_CURSOR', plainCursor); // Not an ordinary-read cursor.
  const again = recallSearch('香菜', { limit: 2 }), fresh = ok(again, await rc.dispatch(again, { accessToken }));
  await save(w, accessToken, said('你说过：香菜配牛肉最好', { words: '香菜配牛肉最好' }, '2026-06-01T00:00:00.000Z'));
  const stale = recallSearch('香菜', { limit: 2, cursor: fresh.next_cursor });
  serviceError(await rc.dispatch(stale, { accessToken }), 'STALE_CURSOR', stale);
  await cleanBindings();
});

test('RC08 a recall waits behind an unfinished save of the same person and then sees it whole', async () => {
  await grant('recall');
  const accessToken = await token(), entered = deferred(), held = deferred();
  const { client: w } = await writer({ async beforeCommit() { entered.resolve(); await held.promise; } });
  const { client: rc, transport } = await recaller();
  const r = propose(coriander.love), pendingSave = w.dispatch(r, { accessToken });
  await entered.promise;
  const q = recallSearch('香菜'), pendingRecall = rc.dispatch(q, { accessToken });
  for (let i = 0; i < 400 && !(transport.traces[0]?.steps.includes('METHOD')); i++) await delay(5);
  let waited = false;
  for (let i = 0; i < 400 && !waited; i++) {
    const s = await admin().query('SELECT wait_event_type FROM pg_stat_activity WHERE pid=$1', [transport.traces[0].pid]);
    waited = s.rows[0]?.wait_event_type === 'Lock'; if (!waited) await delay(5);
  }
  assert(waited, 'RECALL_NEVER_WAITED_FOR_THE_UNFINISHED_SAVE');
  held.resolve();
  const saved = ok(r, await pendingSave), items = ok(q, await pendingRecall).items;
  assert.deepEqual(items.map(i => i.record_id), [saved.record_id]);
  await cleanBindings();
});

test('RC09 the recall backend refuses a reply that passes off a guess or another state as your words (INTEGRITY_ERROR, never success)', async () => {
  await grant('recall');
  const accessToken = await token(), { client: w } = await writer();
  await save(w, accessToken, coriander.love);
  for (const tamper of [i => ({ ...i, assertion_basis: 'inferred' }), i => ({ ...i, lifecycle_state: 'rejected' }),
    i => ({ ...i, lifecycle_state: 'deprecated' })]) {
    const { client: rc } = await recaller({ fetchImpl: transport => async (url, init) => {
      const real = await transport.fetch(url, init), body = JSON.parse(await real.text());
      body.data.items = body.data.items.map(tamper);
      const text = JSON.stringify(body), headers = new Headers(real.headers);
      headers.set('content-length', String(Buffer.byteLength(text)));
      const forged = new Response(text, { status: 200, headers }); Object.defineProperty(forged, 'url', { value: url }); return forged;
    } });
    const r = recallSearch('香菜', { states: ['candidate', 'active'] });
    serviceError(await rc.dispatch(r, { accessToken }), 'INTEGRITY_ERROR', r);
  }
  await cleanBindings();
});

test('RC10 boundary: disabled by default, read-only role, nothing internal exposed to the gateway', async () => {
  let sends = 0;
  const off = await createRecallRpcBackend({ origin, identity, credentials, fetchImpl: async () => { sends++; throw new Error('no'); } });
  const r = recallSearch('香菜');
  serviceError(await off.dispatch(Buffer.from(JSON.stringify(r)), 'Bearer ' + await token()), 'UNAVAILABLE', r);
  const { backend } = await recaller(), write = propose(coriander.love);
  serviceError(await backend.dispatch(Buffer.from(JSON.stringify(write)), 'Bearer ' + await token()), 'INVALID_REQUEST', write);
  assert.equal(sends, 0);
  const q = async (sql, params) => (await admin().query(sql, params)).rows[0].v;
  assert.equal(await q('SELECT has_function_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_gateway_v1', 'pi1_memory_rpc_private_v1.apply_recall(jsonb,uuid)', 'EXECUTE']), false);
  for (const t of ['pi14_core.items', 'pi14_core.revisions', 'pi16_core.revision_metadata', 'pi1_memory_rpc_control_v1.used_keys']) {
    for (const priv of ['INSERT', 'UPDATE', 'DELETE']) {
      assert.equal(await q('SELECT has_table_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_recaller_v1', t, priv]), false, t + priv);
    }
  }
  assert.equal(await q("SELECT count(*)::integer AS v FROM pi14_core.grants WHERE 'recall'=ANY(actions)"), 0); // Nobody by default.
  assert.deepEqual([...RPC_RECALL_PROFILE.operations], ['knowledge.get', 'knowledge.search']);
});
