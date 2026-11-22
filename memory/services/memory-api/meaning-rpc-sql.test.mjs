import { test as nodeTest, before, beforeEach, after } from 'node:test';
import assert from 'node:assert/strict';
import { randomUUID, randomBytes, createSecretKey } from 'node:crypto';
import { setTimeout as delay } from 'node:timers/promises';
import { start, reset, networkDenials, origin, issuer, subjects, gatewayToken, apiKey, clients, F, S } from './sql-fixtures.mjs';
import { installWrite, setWritePolicy, writeBridge } from './write-sql-fixtures.mjs';
import { installRecall, recallBridge } from './recall-sql-fixtures.mjs';
import { installTension } from './tension-sql-fixtures.mjs';
import { installMoment } from './moment-sql-fixtures.mjs';
import { installMeaning, meaningBridge } from './meaning-sql-fixtures.mjs';
import { request as readRequest, search as readSearch, requestContextA } from '../../contracts/identity/read-api-fixtures.mjs';
import { createWriteFingerprinter } from '../../contracts/memory-api/idempotency/fingerprint.mjs';
import { createMemoryApiClient } from '../../clients/memory-api/client.mjs';
import { createWriteRpcBackend } from './write-rpc-backend.mjs';
import { createRecallRpcBackend } from './recall-rpc-backend.mjs';
import { createMeaningRpcBackend, RPC_MEANING_PROFILE } from './meaning-rpc-backend.mjs';
import { validateMeaningExchange, MEANING_VERSION, encodeVector } from './meaning-request.mjs';
import { createReadRpcHttpServer } from './rpc-http-host.mjs';
import { bridge as clientBridge } from './http-client-bridge-fixture.mjs';
import { createEmbedder, textOfMemory, MODEL_ID } from '../meaning-embedder/embedder.mjs';

// "外卖" should also find "点的那家饭". The meaning of each memory is computed by the REAL local model
// (bge-small-zh-v1.5 int8, services/meaning-embedder) in this process, on CPU, offline; only its numbers travel through the
// LOCAL meaning backend (actual SDK, ES256) -> TEST-ONLY SDK/PG bridge -> fresh PostgreSQL 17 over its own Unix socket.
// Memories are saved/recalled through the official client + restricted host + write/recall backends.
const test = (name, fn) => nodeTest(name, { timeout: 20000 }, fn);
const authority = 'memory.synthetic.invalid', serviceOrigin = 'https://' + authority;
const key = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign', 'verify']);
const publicKey = { ...await crypto.subtle.exportKey('jwk', key.publicKey), kid: 'meaning-rpc-sql', alg: 'ES256', use: 'sig' };
const encode = v => Buffer.from(JSON.stringify(v)).toString('base64url');
const deferred = () => { let resolve; const promise = new Promise(r => { resolve = r; }); return { promise, resolve }; };
const fingerprinter = createWriteFingerprinter({ key_version: 'synthetic-1', hmac_key: createSecretKey(randomBytes(32)) });
let db, embedder;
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
async function memory() {
  const w = clientFor(await createWriteRpcBackend({ origin, enabled: true, fetchImpl: writeBridge(db).fetch, identity, fingerprinter, credentials }));
  const rc = clientFor(await createRecallRpcBackend({ origin, enabled: true, fetchImpl: recallBridge(db).fetch, identity, credentials }));
  return { w, rc };
}
async function finder({ hooks = {}, fetchImpl } = {}) {
  const transport = meaningBridge(db, hooks);
  const backend = await createMeaningRpcBackend({ origin, enabled: true, fetchImpl: fetchImpl ? fetchImpl(transport) : transport.fetch, identity, credentials });
  return { backend, transport, call: async r => backend.dispatch(Buffer.from(JSON.stringify(r)), 'Bearer ' + await token()) };
}
const said = (title, payload, observedAt, changes = {}) => ({ domain: 'engineering', kind: 'fact', title, payload,
  scope: structuredClone(requestContextA.scope), source_refs: [], claimed_basis: 'user_stated', observed_at: observedAt,
  valid_from: null, valid_until: null, ...changes });
let keyN = 0;
const wreq = (operation, body) => ({ api_version: '0.1', request_id: randomUUID(), operation, context: structuredClone(requestContextA),
  body, idempotency_key: 'synthetic-meaning-key-' + String(++keyN).padStart(4, '0') });
async function save(w, record) {
  const r = wreq('knowledge.propose', { record }), reply = await w.dispatch(r, { accessToken: await token() });
  assert.equal(reply.status, 'ok', JSON.stringify(reply)); return { ...reply.data, record };
}
async function review(w, id, decision) {
  const r = wreq('knowledge.review', { record_id: id, expected_version: 1, decision }), reply = await w.dispatch(r, { accessToken: await token() });
  assert.equal(reply.status, 'ok', JSON.stringify(reply)); return reply.data;
}
const meaningOf = async words => encodeVector(await embedder.embed(words));
const nr = (operation, body) => ({ version: MEANING_VERSION, request_id: randomUUID(), operation, context: structuredClone(requestContextA), body });
// The memory's meaning, computed on this device from its own words.
const index = async (m, { model = MODEL_ID, vector, version = m.version } = {}) =>
  nr('meaning.index', { record_id: m.record_id, version, model_id: model, vector: vector ?? await meaningOf(textOfMemory(m.record)) });
const query = async (words, { limit = 5, model = MODEL_ID } = {}) => nr('meaning.search', { model_id: model, vector: await meaningOf(words), limit });
function deepFrozen(value) {
  return value === null || typeof value !== 'object' || (Object.isFrozen(value) && Object.values(value).every(deepFrozen));
}
function ok(r, reply) {
  assert.equal(reply.status, 'ok', JSON.stringify(reply)); assert(validateMeaningExchange(r, reply)); assert(deepFrozen(reply));
  assert.equal(reply.request_id, r.request_id); return reply.data;
}
function fails(reply, code, r) {
  assert.deepEqual(reply, { version: MEANING_VERSION, request_id: r?.request_id ?? null, operation: r?.operation ?? null,
    status: 'error', error: { code, retryable: code === 'UNAVAILABLE' } });
}
const ids = matches => matches.map(m => m.record_id);
const admin = () => db.cluster.admin;
const count = async (sql, params = []) => (await admin().query(`SELECT count(*)::integer AS n FROM ${sql}`, params)).rows[0].n;
const grant = (...actions) => admin().query('UPDATE pi14_core.grants SET actions=actions||$2::text[] WHERE grant_id=$1', [F.grantA, actions]);
const revoke = action => admin().query('UPDATE pi14_core.grants SET actions=array_remove(actions,$2) WHERE grant_id=$1', [F.grantA, action]);
const enrollReview = () => admin().query('INSERT INTO pi1_memory_rpc_control_v1.review_clients VALUES ($1,$2)', [F.ownerA, clients.a]);
const epochs = async () => (await admin().query('SELECT policy_epoch::text,data_epoch::text FROM pi14_core.principals WHERE owner_id=$1', [F.ownerA])).rows[0];
async function cleanBindings() {
  for (const table of ['pi14_fixture.bindings', 'pi15_control.bound_sessions', 'pi1_memory_rpc_control_v1.bound_clients']) {
    assert.equal(await count(`${table} WHERE session_login='authenticator'`), 0);
  }
}
const life = {
  meh: said('你说过：这家外卖味道一般', { words: '这家外卖味道一般', situation: '吃晚饭时' }, '2026-04-10T11:00:00.000Z'),
  meal: said('你说过：昨晚点的那家饭不太好吃', { words: '昨晚点的那家饭不太好吃', situation: '早上聊天' }, '2026-04-12T01:00:00.000Z'),
  mouse: said('你说过：鼠标不灵敏了', { words: '鼠标不灵敏了', situation: '工作时抱怨' }, '2026-05-01T09:00:00.000Z'),
  sea: said('你说过：周末想去海边走走', { words: '周末想去海边走走', situation: '周五晚上' }, '2026-05-08T12:00:00.000Z'),
  clinic: said('你说过：下周三要去医院复查', { words: '下周三要去医院复查', situation: '提到身体时' }, '2026-05-10T08:00:00.000Z'),
};
async function saveAll(w, call, names = Object.keys(life)) {
  const out = {};
  for (const n of names) { out[n] = await save(w, life[n]); const r = await index(out[n]); assert.equal(ok(r, await call(r)).created, true); }
  return out;
}
before(async () => {
  embedder = await createEmbedder();
  db = await start();
  await installWrite(db); await installRecall(db); await installTension(db); await installMoment(db); await installMeaning(db);
  console.log('MEANING_RPC_SQL_META ' + JSON.stringify({ engine: db.cluster.engine, ...db.cluster.settings, surface: MEANING_VERSION,
    model: MODEL_ID, embedder: 'local onnxruntime-node CPU, in-process, offline',
    transport: 'meaning backend/SDK + in-process SDK/PG bridge + fresh PG Unix socket; memories via official client + restricted host',
    operations: RPC_MEANING_PROFILE.operations, postgrest_running: false, http_listener: false, cloud_run: false }));
});
beforeEach(async () => { await reset(db); await setWritePolicy(db); });
after(async () => { await embedder?.close(); if (db) await db.close(); assert.equal(networkDenials(), 0); console.log('MEANING_RPC_SQL_NETWORK_DENIALS 0'); });

test('MN01 "点的那家饭" finds the takeout you complained about, though they share no words; only numbers travel', async () => {
  await grant('recall', 'meaning');
  const { w, rc } = await memory(), { call, transport } = await finder();
  const e0 = await epochs();
  const m = await saveAll(w, call);
  assert.deepEqual((await epochs()).policy_epoch, e0.policy_epoch);
  const dataEpoch = (await epochs()).data_epoch;
  const r = await query('点的那家饭', { limit: 3 }), found = ok(r, await call(r)).matches;
  assert.deepEqual(ids(found).slice(0, 2).sort(), [m.meh.record_id, m.meal.record_id].sort());
  assert(found.every(x => x.version === 1 && typeof x.score === 'number' && x.standing === 'basis' && x.tone === 'plain')); // Nothing negated or marked here.
  assert.equal((await epochs()).data_epoch, dataEpoch); // Indexing and finding never change memory data.
  // The words, by contrast, only find the exact phrase.
  const literal = await rc.dispatch(readSearch({ query: '点的那家饭', limit: 10, cursor: null, requestId: randomUUID(),
    filter: { states: ['active', 'candidate'] } }), { accessToken: await token() });
  assert.deepEqual(literal.data.items.map(i => i.record_id), [m.meal.record_id]);
  // What was said is then recalled the usual way, unchanged.
  const got = await rc.dispatch(readRequest({ record: m.meh.record_id, requestId: randomUUID() }), { accessToken: await token() });
  assert.equal(got.data.item.payload.words, '这家外卖味道一般');
  for (const [words, top] of [['外卖', [m.meh, m.meal]], ['电脑配件', [m.mouse]], ['旅行', [m.sea]]]) {
    const q = await query(words), res = ok(q, await call(q)).matches;
    assert.deepEqual(ids(res).slice(0, top.length).sort(), top.map(x => x.record_id).sort(), words);
  }
  // The database never received a query's or a memory's words, and never sent numbers back.
  const sent = JSON.stringify(transport.traces.map(t => t.args));
  for (const words of ['点的那家饭', '外卖', '这家外卖味道一般', '鼠标']) assert.equal(sent.includes(words), false, words);
  assert.deepEqual(transport.traces.map(x => x.steps.join()), Array(transport.traces.length).fill('BEGIN,ROLE,METHOD,RPC,COMMIT'));
  assert.equal(transport.traces[0].args.p_profile, RPC_MEANING_PROFILE.id);
  await cleanBindings();
});

test('MN02 only memories you can recall, and only with permission: never a guess, another person\'s, or without a Grant', async () => {
  await grant('recall');
  const { w } = await memory(), { call } = await finder();
  const meh = await save(w, life.meh);
  const noGrant = await index(meh); fails(await call(noGrant), 'FORBIDDEN', noGrant); // No 'meaning' Grant yet.
  await grant('meaning');
  const guess = await save(w, said('推测：你不喜欢那家外卖', { guess: true }, null, { claimed_basis: 'inferred' }));
  for (const other of [guess, { record_id: F.itemB, version: 1, record: life.meh }, { record_id: F.id(777), version: 1, record: life.meh }]) {
    const r = await index(other); fails(await call(r), 'NOT_FOUND', r);
  }
  const r = await index(meh); ok(r, await call(r));
  const theirs = await meaningOf('外卖');
  await admin().query(`INSERT INTO pi1_memory_rpc_control_v1.meaning_vectors
    SELECT i.owner_id,i.record_id,$2,i.current_version,string_to_array($3,',')::real[],c.client_id,now()
    FROM pi14_core.items i JOIN pi1_memory_rpc_control_v1.clients c ON c.owner_id=i.owner_id WHERE i.record_id=$1 LIMIT 1`,
  [F.itemB, MODEL_ID, theirs]);
  assert.equal(await count('pi1_memory_rpc_control_v1.meaning_vectors WHERE owner_id<>$1', [F.ownerA]), 1);
  const q = await query('外卖'); assert.deepEqual(ids(ok(q, await call(q)).matches), [meh.record_id]);
  await revoke('meaning'); // Permission withdrawn: found by meaning no more (the numbers stay until forgotten).
  const q2 = await query('外卖'); assert.deepEqual(ok(q2, await call(q2)).matches, []);
  await grant('meaning'); await revoke('recall'); // Unconfirmed words are not recallable without 'recall': not findable either.
  const q3 = await query('外卖'); assert.deepEqual(ok(q3, await call(q3)).matches, []);
  const again = await index(meh); fails(await call(again), 'NOT_FOUND', again);
  await cleanBindings();
});

test('MN03 a rejected memory is no longer found by meaning, and cannot be indexed', async () => {
  await grant('recall', 'meaning', 'review'); await enrollReview();
  const { w } = await memory(), { call } = await finder();
  const m = await saveAll(w, call, ['meh', 'meal']);
  await review(w, m.meal.record_id, 'reject');
  const q = await query('点的那家饭'); assert.deepEqual(ids(ok(q, await call(q)).matches), [m.meh.record_id]);
  const r = await index(m.meal); fails(await call(r), 'NOT_FOUND', r);
  await cleanBindings();
});

test('MN04 numbers belong to one revision: stale text is refused, and numbers of another revision are not used', async () => {
  await grant('recall', 'meaning');
  const { w } = await memory(), { call } = await finder();
  const m = await saveAll(w, call, ['meh', 'meal']);
  const stale = await index(m.meh, { version: 2 }); fails(await call(stale), 'VERSION_CONFLICT', stale);
  // Simulate numbers that were computed from a different revision than the memory's current one.
  await admin().query('UPDATE pi1_memory_rpc_control_v1.meaning_vectors SET version=2 WHERE record_id=$1', [m.meal.record_id]);
  const q = await query('点的那家饭'); assert.deepEqual(ids(ok(q, await call(q)).matches), [m.meh.record_id]);
  const back = await index(m.meal); fails(await call(back), 'VERSION_CONFLICT', back); // Never regresses newer numbers.
  await cleanBindings();
});

test('MN05 numbers of different models are never compared; wrong size or non-unit numbers are refused by the database too', async () => {
  await grant('recall', 'meaning');
  const { w } = await memory(), { call, transport } = await finder();
  const m = await saveAll(w, call, ['meh', 'mouse']);
  await admin().query("INSERT INTO pi1_memory_rpc_control_v1.meaning_models VALUES ('other-model@1',512)");
  const unitList = Array.from({ length: 512 }, (_, i) => (i === 7 ? 1 : 0)), unit = encodeVector(unitList);
  const other = await index(m.mouse, { model: 'other-model@1', vector: unit }); assert.equal(ok(other, await call(other)).created, true);
  const qo = nr('meaning.search', { model_id: 'other-model@1', vector: unit, limit: 5 });
  assert.deepEqual(ids(ok(qo, await call(qo)).matches), [m.mouse.record_id]); // Only that model's numbers.
  const qb = await query('鼠标'); assert.deepEqual(ids(ok(qb, await call(qb)).matches).sort(), [m.meh.record_id, m.mouse.record_id].sort());
  for (const bad of [await index(m.meh, { model: 'unknown-model@1' }), await index(m.meh, { vector: encodeVector(Array.from({ length: 384 }, (_, i) => (i ? 0 : 1))) }),
    nr('meaning.search', { model_id: MODEL_ID, vector: '1.000000', limit: 3 })]) {
    fails(await call(bad), 'INVALID_REQUEST', bad);
  }
  // Non-unit numbers: refused before sending, and by the database on its own (replaying a genuine identity).
  const sends = transport.traces.length, long = await index(m.meh, { vector: encodeVector(unitList.map(x => x * 0.5)) });
  fails(await call(long), 'INVALID_REQUEST', null); assert.equal(transport.traces.length, sends);
  const direct = async (operation, body) => {
    const forged = structuredClone(transport.traces.at(-1).args);
    forged.p_request = { ...forged.p_request, request_id: randomUUID(), operation, body };
    return JSON.parse(await (await transport.fetch(origin + RPC_MEANING_PROFILE.path, { method: 'POST', redirect: 'error',
      headers: { 'content-profile': RPC_MEANING_PROFILE.schema, authorization: 'Bearer ' + gatewayToken, apikey: apiKey },
      body: JSON.stringify(forged) })).text());
  };
  const even = (n, sign = 1) => Array(n).fill((sign < 0 ? '-' : '') + (1 / Math.sqrt(n)).toFixed(6)).join(',');
  const control = await direct('meaning.index', { record_id: m.meh.record_id, version: 1, model_id: MODEL_ID, vector: even(512) });
  assert.equal(control.status, 'ok', JSON.stringify(control)); // The direct path itself works...
  for (const vector of [encodeVector(unitList.map(x => x * 0.5)), // ...but not with: not unit length;
    even(511, -1), even(513), // one number too few or too many (lengths that a size estimate alone would let through);
    Array(512).fill((1 / Math.sqrt(512)).toFixed(7)).join(','), // more than 6 decimals;
    even(512).replace(',', ', '), even(512).replace(/^0\./, '+0.'), even(512).replace(/^0\.(\d{6})/, '4.4e-2')]) { // other spellings.
    for (const [op, body] of [['meaning.search', { model_id: MODEL_ID, vector, limit: 3 }],
      ['meaning.index', { record_id: m.meh.record_id, version: 1, model_id: MODEL_ID, vector }]]) {
      const reply = await direct(op, body);
      assert.deepEqual([reply.status, reply.error?.code], ['error', 'INVALID_REQUEST'], op + ' ' + vector.slice(0, 30) + ' ' + vector.length);
    }
  }
  await cleanBindings();
});

test('MN06 re-indexing the same revision replaces the derived numbers; results are bounded and ordered', async () => {
  await grant('recall', 'meaning');
  const { w } = await memory(), { call } = await finder();
  const m = await saveAll(w, call);
  const again = await index(m.mouse), first = ok(again, await call(again));
  assert.deepEqual([first.created, first.indexed.version, first.indexed.model_id], [false, 1, MODEL_ID]);
  assert.equal(await count('pi1_memory_rpc_control_v1.meaning_vectors WHERE record_id=$1', [m.mouse.record_id]), 1);
  // Replaced numbers are what is used from now on (here: the numbers of a takeout complaint).
  const swap = await index(m.mouse, { vector: await meaningOf(textOfMemory(life.meh)) }); ok(swap, await call(swap));
  const q = await query('外卖', { limit: 2 }), top = ok(q, await call(q)).matches;
  assert(ids(top).includes(m.mouse.record_id));
  const all = await query('今天', { limit: 20 }), res = ok(all, await call(all)).matches;
  assert.equal(res.length, 5); assert(res.every((x, i) => i === 0 || res[i - 1].score >= x.score));
  const one = await query('今天', { limit: 1 }); assert.equal(ok(one, await call(one)).matches.length, 1);
  await cleanBindings();
});

// The user decided nothing is erased. The core's tombstone is not offered; were it run (here inside a rolled-back admin
// transaction), nothing here would go with it. Deleting a memory this overlay refers to is refused by the database itself.
async function nothingGoes(rid, tables, read, before) {
  try {
    await admin().query('BEGIN');
    await admin().query("UPDATE pi14_core.items SET lifecycle_state='tombstoned' WHERE owner_id=$1 AND record_id=$2", [F.ownerA, rid]);
    assert.deepEqual(await read(), before);
  } finally { await admin().query('ROLLBACK'); }
  try {
    await admin().query('BEGIN');
    await assert.rejects(admin().query('DELETE FROM pi14_core.items WHERE owner_id=$1 AND record_id=$2', [F.ownerA, rid]),
      e => e.code === '23503' && tables.includes(e.table), rid);
  } finally { await admin().query('ROLLBACK'); }
  assert.deepEqual(await read(), before);
}
async function noEraser(role, tables, fn) {
  for (const t of tables) {
    for (const priv of ['DELETE', 'TRUNCATE']) {
      assert.equal((await admin().query('SELECT has_table_privilege($1,$2,$3) AS v', [role, 'pi1_memory_rpc_control_v1.' + t, priv])).rows[0].v, false, t + priv);
    }
  }
  assert.equal((await admin().query('SELECT to_regprocedure($1) IS NULL AS v', [fn])).rows[0].v, true, fn);
  assert.equal((await admin().query(`SELECT count(*)::integer AS v FROM pg_trigger WHERE tgrelid='pi14_core.items'::regclass AND NOT tgisinternal
    AND (tgname LIKE 'rpc_forget%' OR tgname LIKE 'rpc_erase%')`)).rows[0].v, 0);
}
const rows = (...tables) => async () => {
  const out = [];
  for (const t of tables) out.push((await admin().query(`SELECT to_jsonb(x) AS r FROM pi1_memory_rpc_control_v1.${t} x ORDER BY to_jsonb(x)::text`)).rows.map(r => r.r));
  return out;
};

test('MN07 nothing is deleted: were a memory tombstoned, its numbers would stay; a memory with numbers cannot be deleted', async () => {
  await grant('recall', 'meaning');
  const { w } = await memory(), { call } = await finder();
  const m = await saveAll(w, call, ['meh', 'meal']);
  const read = rows('meaning_vectors'), before = await read();
  assert.equal(before[0].length, 2);
  for (const x of [m.meh, m.meal]) await nothingGoes(x.record_id, ['meaning_vectors'], read, before);
  await noEraser('pi1_memory_rpc_meaning_v1', ['meaning_vectors'], 'pi1_memory_rpc_private_v1.forget_meaning()');
  await cleanBindings();
});

test('MN08 the same memory indexed twice at the same moment: decided one after the other, one row', async () => {
  await grant('recall', 'meaning');
  const { w } = await memory();
  const meh = await save(w, life.meh);
  const entered = deferred(), held = deferred();
  const first = await finder({ hooks: { async beforeCommit() { entered.resolve(); await held.promise; } } }), second = await finder();
  const r1 = await index(meh), p1 = first.call(r1);
  await entered.promise;
  const r2 = await index(meh), p2 = second.call(r2);
  let waited = false;
  for (let i = 0; i < 400 && !waited; i++) {
    const pid = second.transport.traces[0]?.pid;
    if (pid) waited = (await admin().query('SELECT wait_event_type FROM pg_stat_activity WHERE pid=$1', [pid])).rows[0]?.wait_event_type === 'Lock';
    if (!waited) await delay(5);
  }
  assert(waited, 'SECOND_INDEX_NEVER_WAITED');
  held.resolve();
  assert.equal(ok(r1, await p1).created, true); assert.equal(ok(r2, await p2).created, false);
  assert.equal(await count('pi1_memory_rpc_control_v1.meaning_vectors'), 1);
  await cleanBindings();
});

test('MN09 backend: disabled by default, strict before sending, never reports a forged reply as success', async () => {
  await grant('recall', 'meaning');
  let sends = 0;
  const off = await createMeaningRpcBackend({ origin, identity, credentials, fetchImpl: async () => { sends++; throw new Error('no'); } });
  const r0 = await query('外卖'); fails(await off.dispatch(Buffer.from(JSON.stringify(r0)), 'Bearer ' + await token()), 'UNAVAILABLE', r0);
  const { call, transport } = await finder(), { w } = await memory();
  const meh = await save(w, life.meh), list = await embedder.embed('外卖'), v = encodeVector(list);
  for (const bad of [wreq('knowledge.propose', { record: life.meh }), { ...r0, extra: 1 },
    nr('meaning.search', { model_id: MODEL_ID, vector: v, limit: 21 }), nr('meaning.search', { model_id: MODEL_ID, vector: v, limit: 0 }),
    nr('meaning.search', { model_id: MODEL_ID, vector: encodeVector(list.map(() => 0)), limit: 3 }), nr('meaning.search', { model_id: MODEL_ID, vector: '', limit: 3 }),
    nr('meaning.search', { model_id: MODEL_ID, vector: list, limit: 3 }), nr('meaning.search', { model_id: MODEL_ID, vector: v.replace(',', ', '), limit: 3 }),
    nr('meaning.search', { model_id: MODEL_ID, vector: v.replace(/^(-?)0\.(\d{6})/, '$10.$2e0'), limit: 3 }),
    nr('meaning.search', { model_id: MODEL_ID, vector: v + ',' + v, limit: 3 }),
    nr('meaning.search', { model_id: MODEL_ID, vector: v, limit: 3, text: '外卖' }), nr('meaning.search', { model_id: 'bad id', vector: v, limit: 3 }),
    nr('meaning.index', { record_id: meh.record_id, version: 0, model_id: MODEL_ID, vector: v }),
    nr('meaning.index', { record_id: meh.record_id, version: 1, model_id: MODEL_ID, vector: list.map(x => x.toFixed(4)).join(',') }),
    nr('meaning.forget', { record_id: meh.record_id }), { ...r0, version: '0.1' }, { ...r0, version: 'meaning-local.1' }]) {
    fails(await call(bad), 'INVALID_REQUEST', null);
  }
  assert.deepEqual([sends, transport.traces.length], [0, 0]);
  const ri = await index(meh); ok(ri, await call(ri));
  const forge = change => finder({ fetchImpl: t => async (url, init) => {
    const real = await t.fetch(url, init), body = change(JSON.parse(await real.text())), text = JSON.stringify(body), headers = new Headers(real.headers);
    headers.set('content-length', String(Buffer.byteLength(text)));
    const forged = new Response(text, { status: 200, headers }); Object.defineProperty(forged, 'url', { value: url }); return forged;
  } });
  const extra = { record_id: F.id(901), version: 1, score: -0.5, standing: 'basis', tone: 'plain' };
  for (const [change, req] of [
    [b => ({ ...b, data: { matches: b.data.matches.map(x => ({ ...x, vector: v })) } }), () => query('外卖')], // Never stored numbers.
    [b => ({ ...b, data: { matches: b.data.matches.map(x => ({ ...x, score: 2 })) } }), () => query('外卖')],
    [b => ({ ...b, data: { matches: b.data.matches.map(({ standing, ...x }) => x) } }), () => query('外卖')], // Standing missing.
    [b => ({ ...b, data: { matches: b.data.matches.map(x => ({ ...x, standing: 'hidden' })) } }), () => query('外卖')],
    [b => ({ ...b, data: { matches: b.data.matches.map(({ tone, ...x }) => x) } }), () => query('外卖')], // Tone missing.
    [b => ({ ...b, data: { matches: b.data.matches.map(x => ({ ...x, tone: 'kidding' })) } }), () => query('外卖')],
    [b => ({ ...b, data: { matches: [extra, ...b.data.matches] } }), () => query('外卖')], // Out of order.
    [b => ({ ...b, data: { matches: [...b.data.matches, extra] } }), () => query('外卖', { limit: 1 })], // Over the limit.
    [b => ({ ...b, data: { ...b.data, indexed: { ...b.data.indexed, version: 2 } } }), () => index(meh)],
    [b => ({ ...b, request_id: randomUUID() }), () => query('外卖')]]) {
    const r = await req(); fails(await (await forge(change)).call(r), 'INTEGRITY_ERROR', r);
  }
  await admin().query("UPDATE pi15_control.sessions SET state='revoked' WHERE issuer=$1 AND session_id=$2", [issuer, S.sessionA]);
  const revoked = await query('外卖'); fails(await call(revoked), 'UNAUTHENTICATED', revoked);
  await cleanBindings();
});

test('MN10 boundary: numbers only (no text column), only derived numbers writable, nobody by default, internals unreachable', async () => {
  const q = async (sql, params) => (await admin().query(sql, params)).rows[0].v;
  for (const t of ['pi14_core.items', 'pi14_core.revisions', 'pi16_core.revision_metadata', 'pi1_memory_rpc_control_v1.used_keys',
    'pi1_memory_rpc_control_v1.review_records', 'pi14_core.grants', 'pi1_memory_rpc_control_v1.meaning_models',
    'pi1_memory_rpc_control_v1.tensions', 'pi1_memory_rpc_control_v1.moments']) {
    for (const priv of ['INSERT', 'UPDATE', 'DELETE']) {
      assert.equal(await q('SELECT has_table_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_meaning_v1', t, priv]), false, t + priv);
    }
  }
  for (const t of ['meaning_vectors', 'meaning_models']) {
    for (const priv of ['SELECT', 'INSERT', 'UPDATE', 'DELETE']) {
      assert.equal(await q('SELECT has_table_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_gateway_v1', 'pi1_memory_rpc_control_v1.' + t, priv]), false, t + priv);
    }
  }
  assert.deepEqual(await q(`SELECT array_agg(column_name::text ORDER BY column_name) AS v FROM information_schema.columns
    WHERE table_schema='pi1_memory_rpc_control_v1' AND table_name='meaning_vectors'`),
  ['indexed_at', 'indexed_by_client', 'model_id', 'owner_id', 'record_id', 'vector', 'version']);
  for (const fn of ['pi1_memory_rpc_private_v1.apply_meaning(jsonb)',
    'pi1_memory_rpc_private_v1.meaning_vector(jsonb,text)', 'pi1_memory_rpc_private_v1.standing(uuid,uuid)',
    'pi1_memory_rpc_private_v1.tone_now(uuid,uuid)']) {
    assert.equal(await q('SELECT has_function_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_gateway_v1', fn, 'EXECUTE']), false, fn);
  }
  // Without the correction overlay nothing can be negated: every memory found stands as a basis.
  assert.equal(await q("SELECT pi1_memory_rpc_private_v1.standing(gen_random_uuid(),gen_random_uuid()) AS v"), 'basis');
  assert.equal(await q("SELECT has_function_privilege('pi1_memory_rpc_meaning_v1','pi1_memory_rpc_private_v1.standing(uuid,uuid)','EXECUTE') AS v"), true);
  // ...and without the tone overlay nothing has been marked: every memory found is plain.
  assert.equal(await q("SELECT pi1_memory_rpc_private_v1.tone_now(gen_random_uuid(),gen_random_uuid()) AS v"), 'plain');
  assert.equal(await q("SELECT has_function_privilege('pi1_memory_rpc_meaning_v1','pi1_memory_rpc_private_v1.tone_now(uuid,uuid)','EXECUTE') AS v"), true);
  assert.equal(await q("SELECT count(*)::integer AS v FROM pi14_core.grants WHERE 'meaning'=ANY(actions)"), 0);
  assert.deepEqual([...RPC_MEANING_PROFILE.operations], ['meaning.index', 'meaning.search']);
});
