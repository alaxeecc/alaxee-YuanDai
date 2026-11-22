import { test as nodeTest, before, beforeEach, after } from 'node:test';
import assert from 'node:assert/strict';
import { randomUUID, randomBytes, createSecretKey } from 'node:crypto';
import { start, reset, networkDenials, origin, issuer, subjects, gatewayToken, apiKey, clients, F, S } from './sql-fixtures.mjs';
import { installWrite, setWritePolicy, writeBridge } from './write-sql-fixtures.mjs';
import { installRecall, recallBridge, recallMarkedBridge } from './recall-sql-fixtures.mjs';
import { installTension, tensionBridge } from './tension-sql-fixtures.mjs';
import { installMoment, momentBridge } from './moment-sql-fixtures.mjs';
import { installMeaning, meaningBridge } from './meaning-sql-fixtures.mjs';
import { installTimely, timelyBridge } from './timely-sql-fixtures.mjs';
import { installCorrection, correctionBridge } from './correction-sql-fixtures.mjs';
import { installTone, toneBridge } from './tone-sql-fixtures.mjs';
import { requestContextA } from '../../contracts/identity/read-api-fixtures.mjs';
import { createWriteFingerprinter } from '../../contracts/memory-api/idempotency/fingerprint.mjs';
import { createMemoryApiClient } from '../../clients/memory-api/client.mjs';
import { createWriteRpcBackend } from './write-rpc-backend.mjs';
import { createRecallRpcBackend } from './recall-rpc-backend.mjs';
import { createCorrectionRpcBackend } from './correction-rpc-backend.mjs';
import { CORRECTION_VERSION } from './correction-request.mjs';
import { createToneRpcBackend, RPC_TONE_PROFILE } from './tone-rpc-backend.mjs';
import { validateToneExchange, TONE_VERSION } from './tone-request.mjs';
import { createRecallMarkedRpcBackend } from './recall-marked-rpc-backend.mjs';
import { RECALL_MARKED_VERSION, validateRecallMarkedExchange } from './recall-marked-request.mjs';
import { createTensionRpcBackend } from './tension-rpc-backend.mjs';
import { TENSION_VERSION, validateTensionExchange } from './tension-request.mjs';
import { createMomentRpcBackend } from './moment-rpc-backend.mjs';
import { MOMENT_VERSION, validateMomentExchange } from './moment-request.mjs';
import { createMeaningRpcBackend } from './meaning-rpc-backend.mjs';
import { MEANING_VERSION, encodeVector, validateMeaningExchange } from './meaning-request.mjs';
import { createTimelyRpcBackend } from './timely-rpc-backend.mjs';
import { TIMELY_VERSION, validateTimelyExchange } from './timely-request.mjs';
import { addDays } from './timely-cues.mjs';
import { createReadRpcHttpServer } from './rpc-http-host.mjs';
import { bridge as clientBridge } from './http-client-bridge-fixture.mjs';

// "Jokes are remembered as jokes": "那次你开玩笑说……", or "可能是玩笑" when unsure, never as plain fact. A tone is not a
// negation and hides nothing: the memory, its standing and every other overlay stay as they were. Only your own words
// settle "it was a joke" or "I meant it"; the partner may only sense "maybe a joke", and your words always outweigh it.
// Tone backend (actual SDK, ES256) -> TEST-ONLY SDK/PG bridge -> fresh PostgreSQL 17 over its own Unix socket.
const test = (name, fn) => nodeTest(name, { timeout: 20000 }, fn);
const authority = 'memory.synthetic.invalid', serviceOrigin = 'https://' + authority;
const key = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign', 'verify']);
const publicKey = { ...await crypto.subtle.exportKey('jwk', key.publicKey), kid: 'tone-rpc-sql', alg: 'ES256', use: 'sig' };
const encode = v => Buffer.from(JSON.stringify(v)).toString('base64url');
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
const writer = async () => clientFor(await createWriteRpcBackend({ origin, enabled: true, fetchImpl: writeBridge(db).fetch, identity, fingerprinter, credentials }));
const recaller = async () => clientFor(await createRecallRpcBackend({ origin, enabled: true, fetchImpl: recallBridge(db).fetch, identity, credentials }));
async function toner({ fetchImpl } = {}) {
  const transport = toneBridge(db);
  const backend = await createToneRpcBackend({ origin, enabled: true, fetchImpl: fetchImpl ? fetchImpl(transport) : transport.fetch, identity, credentials });
  return { backend, transport, call: async r => backend.dispatch(Buffer.from(JSON.stringify(r)), 'Bearer ' + await token()) };
}
const said = (title, payload, observedAt, changes = {}) => ({ domain: 'engineering', kind: 'fact', title, payload,
  scope: structuredClone(requestContextA.scope), source_refs: [], claimed_basis: 'user_stated', observed_at: observedAt,
  valid_from: null, valid_until: null, ...changes });
let keyN = 0;
const wreq = (operation, body) => ({ api_version: '0.1', request_id: randomUUID(), operation, context: structuredClone(requestContextA),
  body, idempotency_key: 'synthetic-tone-key-' + String(++keyN).padStart(4, '0') });
async function save(w, record) {
  const reply = await w.dispatch(wreq('knowledge.propose', { record }), { accessToken: await token() });
  assert.equal(reply.status, 'ok', JSON.stringify(reply)); return { ...reply.data, record };
}
async function review(w, id, version, decision) {
  const reply = await w.dispatch(wreq('knowledge.review', { record_id: id, expected_version: version, decision }), { accessToken: await token() });
  assert.equal(reply.status, 'ok', JSON.stringify(reply)); return reply.data;
}
async function revise(w, m, record) {
  const reply = await w.dispatch(wreq('knowledge.revise', { record_id: m.record_id, expected_version: m.version, record, reason_code: 'new_information' }), { accessToken: await token() });
  assert.equal(reply.status, 'ok', JSON.stringify(reply)); return reply.data;
}
async function recall(id) {
  const r = { api_version: '0.1', request_id: randomUUID(), operation: 'knowledge.get', context: structuredClone(requestContextA), body: { record_id: id } };
  return (await recaller()).dispatch(r, { accessToken: await token() });
}
const tr = (operation, body) => ({ version: TONE_VERSION, request_id: randomUUID(), operation, context: structuredClone(requestContextA), body });
const mark = (about, tone, words, { id = randomUUID(), version = about.version } = {}) =>
  tr('tone.mark', { tone_id: id, about_record_id: about.record_id, version, tone, said_record_id: words ? words.record_id : null });
const joke = (about, words, o) => mark(about, 'joke', words, o);
const earnest = (about, words, o) => mark(about, 'earnest', words, o);
const doubt = (about, o) => mark(about, 'maybe_joke', null, o);
const of = (...ms) => tr('tone.of', { record_ids: ms.map(m => m.record_id) });
function deepFrozen(value) {
  return value === null || typeof value !== 'object' || (Object.isFrozen(value) && Object.values(value).every(deepFrozen));
}
function ok(r, reply) {
  assert.equal(reply.status, 'ok', JSON.stringify(reply)); assert(validateToneExchange(r, reply)); assert(deepFrozen(reply));
  assert.equal(reply.request_id, r.request_id); return reply.data;
}
const run = async (call, r) => ok(r, await call(r));
const toneNow = async (call, m) => (await run(call, of(m))).records[0];
function fails(reply, code, r) {
  assert.deepEqual(reply, { version: TONE_VERSION, request_id: r?.request_id ?? null, operation: r?.operation ?? null,
    status: 'error', error: { code, retryable: code === 'UNAVAILABLE' } });
}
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
const at = '2026-06-12T22:30:00.000Z';
const life = {
  boss: said('你说过：我要把老板炒了', { words: '我要把老板炒了', situation: '加班到很晚时' }, at),
  kidding: said('你说过：哈哈开玩笑的', { words: '哈哈开玩笑的' }, at),
  serious: said('你说过：我是认真的', { words: '我是认真的' }, at),
  kiddingAgain: said('你说过：好吧，其实还是开玩笑', { words: '好吧，其实还是开玩笑' }, at),
  mars: said('你说过：哈哈，开玩笑的，我明天就搬去火星', { words: '哈哈，开玩笑的，我明天就搬去火星' }, at),
  forget: said('你说过：老板那句话就别记着了', { words: '老板那句话就别记着了' }, at),
};
before(async () => {
  db = await start();
  await installWrite(db); await installRecall(db); await installTension(db); await installMoment(db); await installMeaning(db);
  await installTimely(db); await installCorrection(db); await installTone(db);
  console.log('TONE_RPC_SQL_META ' + JSON.stringify({ engine: db.cluster.engine, ...db.cluster.settings, surface: TONE_VERSION,
    transport: 'tone backend/SDK + in-process SDK/PG bridge + fresh PG Unix socket; memories via official client',
    operations: RPC_TONE_PROFILE.operations, postgrest_running: false, http_listener: false, cloud_run: false }));
});
beforeEach(async () => { await reset(db); await setWritePolicy(db); });
after(async () => { if (db) await db.close(); assert.equal(networkDenials(), 0); console.log('TONE_RPC_SQL_NETWORK_DENIALS 0'); });

test('TO01 "我要把老板炒了" … "哈哈开玩笑的": remembered as a joke, still a basis, nothing changed or hidden', async () => {
  await grant('recall', 'tone');
  const w = await writer(), { call } = await toner();
  const boss = await save(w, life.boss), kidding = await save(w, life.kidding);
  const recalled = await recall(boss.record_id); assert.equal(recalled.status, 'ok');
  const before = { epochs: await epochs(), revisions: await count('pi14_core.revisions') };
  assert.deepEqual((await run(call, of(boss))).records[0], { record_id: boss.record_id, version: 1, standing: 'basis', tone: 'plain', marks: [] });
  const j = joke(boss, kidding), made = await run(call, j);
  assert.deepEqual([made.created, made.mark.tone, made.mark.by, made.mark.said_record_id, made.mark.applies, made.mark.about_version],
    [true, 'joke', 'you', kidding.record_id, true, 1]);
  const s = await run(call, of(boss, kidding));
  assert.deepEqual(s.records.map(x => [x.record_id, x.tone, x.standing, x.marks.length]),
    [[boss.record_id, 'joke', 'basis', 1], [kidding.record_id, 'plain', 'basis', 0]]); // A joke is not a negation.
  assert.deepEqual(s.records[0].marks[0], made.mark);
  // Nothing about the memory changed: same versions, epochs, and the same record when recalled.
  assert.deepEqual({ epochs: await epochs(), revisions: await count('pi14_core.revisions') }, before);
  assert.deepEqual((await recall(boss.record_id)).data, recalled.data);
  assert.equal(await count('pi1_memory_rpc_control_v1.corrections'), 0);
  await cleanBindings();
});

test('TO02 a doubt stays a doubt; your own words decide and always outweigh it; every mark is kept', async () => {
  await grant('recall', 'tone');
  const w = await writer(), { call } = await toner();
  // The same words can say it: "哈哈，开玩笑的，我明天就搬去火星".
  const mars = await save(w, life.mars);
  assert.equal((await run(call, joke(mars, mars))).mark.applies, true);
  assert.equal((await toneNow(call, mars)).tone, 'joke');
  const boss = await save(w, life.boss);
  const d1 = await run(call, doubt(boss));
  assert.deepEqual([d1.mark.by, d1.mark.said_record_id, (await toneNow(call, boss)).tone], ['partner', null, 'maybe_joke']);
  const serious = await save(w, life.serious);
  await run(call, earnest(boss, serious));
  assert.equal((await toneNow(call, boss)).tone, 'earnest'); // "我是认真的" outweighs the partner's doubt.
  await run(call, doubt(boss));
  assert.equal((await toneNow(call, boss)).tone, 'earnest'); // A later doubt never overrides your words.
  const again = await save(w, life.kiddingAgain);
  await run(call, joke(boss, again));
  const s = await toneNow(call, boss);
  assert.deepEqual([s.tone, s.standing, s.marks.map(m => [m.tone, m.by, m.applies])],
    ['joke', 'basis', [['maybe_joke', 'partner', true], ['earnest', 'you', true], ['maybe_joke', 'partner', true], ['joke', 'you', true]]]);
  assert.equal(await count('pi1_memory_rpc_control_v1.tones'), 5);
  await cleanBindings();
});

test('TO03 only what you said has a tone, only your own words (same or later) settle it, only with the Grant', async () => {
  await grant('recall', 'tone', 'review'); await enrollReview();
  const w = await writer(), { call } = await toner();
  const early = await save(w, life.kidding), boss = await save(w, life.boss);
  const guess = await save(w, said('推测：你对工作很不满', { guess: true }, null, { claimed_basis: 'inferred' }));
  const unconfirmed = await save(w, said('推测：你想换工作', { guess: true }, null, { claimed_basis: 'inferred' }));
  await review(w, guess.record_id, 1, 'confirm'); // Even a confirmed AI guess is not something you said.
  const later = await save(w, life.serious);
  const confirmed = { record_id: guess.record_id, version: 2 };
  for (const [r, code] of [[joke(boss, early), 'FORBIDDEN'], // Said before: earlier words never decide what later words meant.
    [joke(boss, confirmed), 'FORBIDDEN'], [doubt(confirmed), 'FORBIDDEN'], [joke(confirmed, later), 'FORBIDDEN'],
    [doubt(unconfirmed), 'NOT_FOUND'], [doubt({ record_id: F.itemB, version: 1 }), 'NOT_FOUND'],
    [joke(boss, { record_id: unconfirmed.record_id }), 'NOT_FOUND'], [joke(boss, later, { version: 2 }), 'VERSION_CONFLICT'],
    [doubt(boss, { version: 2 }), 'VERSION_CONFLICT']]) {
    fails(await call(r), code, r);
  }
  assert.equal(await count('pi1_memory_rpc_control_v1.tones'), 0);
  const unseen = of(unconfirmed); fails(await call(unseen), 'NOT_FOUND', unseen); // Not remembered: no story either.
  // Both sides need the Grant: what was said, and the words that say how it was meant ('tone' denied for preferences).
  const prefMemory = await save(w, said('你说过：我最爱加班了', { words: '我最爱加班了' }, at, { kind: 'preference' }));
  const prefWords = await save(w, said('你说过：加班那句是反话', { words: '加班那句是反话' }, at, { kind: 'preference' }));
  const factWords = await save(w, said('你说过：最爱加班是开玩笑', { words: '最爱加班是开玩笑' }, at));
  await admin().query("INSERT INTO pi14_core.grants SELECT owner_id,$1,actor_id,scope_id,'deny',state,ARRAY['tone'],domains,ARRAY['preference'],sensitivities,purpose,destination_id,valid_from,valid_until FROM pi14_core.grants WHERE grant_id=$2", [F.extra, F.grantA]);
  for (const r of [joke(prefMemory, factWords), joke(boss, prefWords), doubt(prefMemory)]) fails(await call(r), 'FORBIDDEN', r);
  const hidden = of(prefMemory); fails(await call(hidden), 'NOT_FOUND', hidden);
  await admin().query('DELETE FROM pi14_core.grants WHERE grant_id=$1', [F.extra]);
  assert.equal((await run(call, joke(prefMemory, factWords))).created, true);
  await revoke('tone');
  for (const [r, code] of [[doubt(boss), 'FORBIDDEN'], [of(boss), 'NOT_FOUND']]) fails(await call(r), code, r);
  assert.equal(await count('pi1_memory_rpc_control_v1.tones'), 1);
  await cleanBindings();
});

test('TO04 a tone binds the version it was about: when you revise what you said, the new version starts plain', async () => {
  await grant('recall', 'tone');
  const w = await writer(), { call } = await toner();
  const boss = await save(w, life.boss), kidding = await save(w, life.kidding);
  await run(call, joke(boss, kidding)); await run(call, doubt(boss));
  const v2 = await revise(w, boss, said('你说过：我想和老板好好谈谈', { words: '我想和老板好好谈谈' }, at));
  const s = await toneNow(call, boss);
  assert.deepEqual([s.version, s.tone, s.marks.map(m => [m.about_version, m.applies])], [v2.version, 'plain', [[1, false], [1, false]]]);
  for (const r of [joke(boss, kidding), doubt(boss)]) fails(await call(r), 'VERSION_CONFLICT', r); // Not what was meant.
  const now = { record_id: boss.record_id, version: v2.version };
  const stale = joke(now, kidding); fails(await call(stale), 'FORBIDDEN', stale); // Older words never decide the new version.
  const serious = await save(w, life.serious);
  await run(call, earnest(now, serious));
  assert.equal((await toneNow(call, boss)).tone, 'earnest');
  assert.equal(await count('pi14_core.revisions WHERE record_id=$1', [boss.record_id]), 2); // Every version kept.
  await cleanBindings();
});

test('TO05 a tone resting on words you rejected ("I never said that") no longer applies; the history still shows it', async () => {
  await grant('recall', 'tone', 'review'); await enrollReview();
  const w = await writer(), { call } = await toner();
  const boss = await save(w, life.boss), kidding = await save(w, life.kidding);
  const j = joke(boss, kidding); await run(call, j);
  const d = doubt(boss); await run(call, d);
  assert.equal((await toneNow(call, boss)).tone, 'joke');
  await review(w, kidding.record_id, 1, 'reject');
  const s = await toneNow(call, boss);
  assert.deepEqual([s.tone, s.marks.map(m => [m.tone_id, m.by, m.applies, m.said_record_id])],
    ['maybe_joke', [[j.body.tone_id, 'you', false, null], [d.body.tone_id, 'partner', true, null]]]);
  await cleanBindings();
});

test('TO06 the same mark arriving twice at once is stored once; nothing is silently replaced; at most 20 per memory', async () => {
  await grant('recall', 'tone');
  const w = await writer(), a = await toner(), b = await toner();
  const boss = await save(w, life.boss), kidding = await save(w, life.kidding), serious = await save(w, life.serious);
  const id = randomUUID(), r1 = joke(boss, kidding, { id }), r2 = joke(boss, kidding, { id });
  const [x, y] = await Promise.all([a.call(r1), b.call(r2)]);
  assert.deepEqual([ok(r1, x).created, ok(r2, y).created].sort(), [false, true]);
  assert.equal(await count('pi1_memory_rpc_control_v1.tones'), 1);
  for (const r of [earnest(boss, kidding, { id }), earnest(boss, serious, { id }), joke(boss, serious, { id }), doubt(boss, { id })]) fails(await a.call(r), 'VERSION_CONFLICT', r);
  for (let i = 1; i < 20; i++) await run(a.call, doubt(boss));
  const full = doubt(boss); fails(await a.call(full), 'VERSION_CONFLICT', full);
  const s = await toneNow(a.call, boss);
  assert.deepEqual([s.tone, s.marks.length], ['joke', 20]);
  await cleanBindings();
});

test('TO07 a joke is not a negation: negating it later is told beside it, and neither hides the other', async () => {
  await grant('recall', 'tone', 'correct');
  const w = await writer(), { call } = await toner();
  const transport = correctionBridge(db);
  const corrector = await createCorrectionRpcBackend({ origin, enabled: true, fetchImpl: transport.fetch, identity, credentials });
  const boss = await save(w, life.boss), kidding = await save(w, life.kidding);
  await run(call, joke(boss, kidding));
  const forget = await save(w, life.forget);
  const n = { version: CORRECTION_VERSION, request_id: randomUUID(), operation: 'correction.record', context: structuredClone(requestContextA),
    body: { correction_id: randomUUID(), about_record_id: boss.record_id, version: 1, said_record_id: forget.record_id } };
  assert.equal((await corrector.dispatch(Buffer.from(JSON.stringify(n)), 'Bearer ' + await token())).status, 'ok');
  const s = await toneNow(call, boss);
  assert.deepEqual([s.standing, s.tone, s.marks.length], ['negated', 'joke', 1]);
  assert.equal((await recall(boss.record_id)).status, 'ok'); // Still remembered.
  await cleanBindings();
});

test('TO08 backend: disabled by default, strict before sending, never reports a forged reply as success', async () => {
  await grant('recall', 'tone');
  let sends = 0;
  const off = await createToneRpcBackend({ origin, identity, credentials, fetchImpl: async () => { sends++; throw new Error('no'); } });
  const w = await writer(), { call, transport } = await toner();
  const boss = await save(w, life.boss), kidding = await save(w, life.kidding);
  const r0 = of(boss); fails(await off.dispatch(Buffer.from(JSON.stringify(r0)), 'Bearer ' + await token()), 'UNAVAILABLE', r0);
  const id = boss.record_id, body = { tone_id: randomUUID(), about_record_id: id, version: 1 };
  for (const bad of [tr('tone.mark', { ...body, tone: 'maybe_joke', said_record_id: kidding.record_id }), // A doubt has no words.
    tr('tone.mark', { ...body, tone: 'joke', said_record_id: null }), tr('tone.mark', { ...body, tone: 'earnest', said_record_id: null }),
    tr('tone.mark', { ...body, tone: 'sarcasm', said_record_id: kidding.record_id }), tr('tone.mark', { ...body, tone: 'joke' }),
    tr('tone.mark', { ...body, tone: 'joke', said_record_id: kidding.record_id, hide: true }),
    tr('tone.mark', { ...body, version: 0, tone: 'maybe_joke', said_record_id: null }),
    tr('tone.of', { record_ids: [id, id] }), tr('tone.of', { record_ids: [] }), tr('tone.of', { record_ids: Array.from({ length: 21 }, () => randomUUID()) }),
    tr('tone.delete', { record_id: id }), { ...r0, version: 'correction-local.1' }, { ...r0, version: 'tone-local.1' }]) {
    fails(await call(bad), 'INVALID_REQUEST', null);
  }
  assert.deepEqual([sends, transport.traces.length], [0, 0]);
  const made = await run(call, joke(boss, kidding));
  const forge = change => toner({ fetchImpl: t => async (url, init) => {
    const real = await t.fetch(url, init), b = change(JSON.parse(await real.text())), text = JSON.stringify(b), headers = new Headers(real.headers);
    headers.set('content-length', String(Buffer.byteLength(text)));
    const forged = new Response(text, { status: 200, headers }); Object.defineProperty(forged, 'url', { value: url }); return forged;
  } });
  const story = f => b => ({ ...b, data: { records: b.data.records.map(f) } });
  const fake = { ...made.mark, tone_id: F.id(971), tone: 'maybe_joke', by: 'partner', said_record_id: null, made_at: '2026-01-01T00:00:00.000Z' };
  for (const [change, req] of [
    [story(s => ({ ...s, tone: 'plain' })), () => of(boss)], // A joke passed off as plain fact.
    [story(s => ({ ...s, tone: 'joke' })), () => of(kidding)], // Plain words passed off as a joke.
    [story(s => ({ ...s, marks: s.marks.map(m => ({ ...m, tone: 'maybe_joke' })) })), () => of(boss)], // Your words turned into a doubt.
    [story(s => ({ ...s, tone: 'maybe_joke', marks: s.marks.map(m => ({ ...m, by: 'partner' })) })), () => of(boss)], // Your words passed off as a guess.
    [story(s => ({ ...s, standing: 'joke' })), () => of(boss)], [story(s => ({ ...s, hidden: true })), () => of(boss)],
    [story(s => ({ ...s, marks: [...s.marks, fake] })), () => of(boss)], // Out of order.
    [story(s => ({ ...s, marks: s.marks.map(m => ({ ...m, applies: false })) })), () => of(boss)],
    [story(s => ({ ...s, marks: s.marks.map(m => ({ ...m, about_version: 2 })) })), () => of(boss)],
    [b => ({ ...b, data: { records: [...b.data.records].reverse() } }), () => of(kidding, boss)], // Not in the order asked.
    [b => ({ ...b, data: { ...b.data, mark: { ...b.data.mark, applies: false } } }), () => doubt(boss)],
    [b => ({ ...b, data: { ...b.data, mark: { ...b.data.mark, tone: 'joke', by: 'you', said_record_id: kidding.record_id } } }), () => doubt(boss)],
    [b => ({ ...b, request_id: randomUUID() }), () => of(boss)]]) {
    const r = req(); fails(await (await forge(change)).call(r), 'INTEGRITY_ERROR', r);
  }
  // The database checks the shape itself, not trusting the device (a replay straight to the database).
  const base = structuredClone(transport.traces.at(-1).args); // A genuine call; every replay below starts from it.
  const direct = async (operation, b, profile, version = TONE_VERSION) => {
    const forged = structuredClone(base);
    forged.p_request = { ...forged.p_request, version, request_id: randomUUID(), operation, body: b };
    if (profile) forged.p_profile = profile;
    return JSON.parse(await (await transport.fetch(origin + RPC_TONE_PROFILE.path, { method: 'POST', redirect: 'error',
      headers: { 'content-profile': RPC_TONE_PROFILE.schema, authorization: 'Bearer ' + gatewayToken, apikey: apiKey },
      body: JSON.stringify(forged) })).text());
  };
  assert.equal((await direct('tone.of', { record_ids: [id] })).status, 'ok'); // The direct path itself works...
  const invalid = { version: TONE_VERSION, request_id: null, operation: null, status: 'error', error: { code: 'INVALID_REQUEST', retryable: false } };
  for (const [op, b] of [['tone.of', { record_ids: [id, id] }], ['tone.of', { record_ids: Array.from({ length: 21 }, () => randomUUID()) }],
    ['tone.of', { record_ids: [] }], ['tone.mark', { ...body, tone: 'maybe_joke', said_record_id: kidding.record_id }],
    ['tone.mark', { ...body, tone: 'joke', said_record_id: null }], ['tone.mark', { ...body, tone: 'sarcasm', said_record_id: kidding.record_id }],
    ['tone.mark', { ...body, tone: 'joke', said_record_id: kidding.record_id, hide: true }], ['tone.delete', { record_id: id }]]) {
    assert.deepEqual(await direct(op, b), invalid, op); // ...but not these.
  }
  assert.deepEqual(await direct('tone.of', { record_ids: [id] }, 'supabase-https-rpc-correction.local-0-candidate'), invalid);
  assert.deepEqual(await direct('tone.of', { record_ids: [id] }, null, 'tone-local.1'), invalid);
  // Only the real mark and the two doubts whose (genuine) replies were forged in transit were stored; none by the database replays.
  assert.equal(await count('pi1_memory_rpc_control_v1.tones'), 3);
  await admin().query("UPDATE pi15_control.sessions SET state='revoked' WHERE issuer=$1 AND session_id=$2", [issuer, S.sessionA]);
  const revoked = of(boss); fails(await call(revoked), 'UNAUTHENTICATED', revoked);
  await cleanBindings();
});

test('TO09 boundary: marks are only ever added (never changed or deleted), nobody by default, internals unreachable', async () => {
  const q = async (sql, params) => (await admin().query(sql, params)).rows[0].v;
  for (const t of ['pi14_core.items', 'pi14_core.revisions', 'pi16_core.revision_metadata', 'pi14_core.grants', 'pi14_core.scopes',
    'pi1_memory_rpc_control_v1.review_records', 'pi1_memory_rpc_control_v1.corrections', 'pi1_memory_rpc_control_v1.tensions',
    'pi1_memory_rpc_control_v1.moments', 'pi1_memory_rpc_control_v1.meaning_vectors', 'pi1_memory_rpc_control_v1.timely_anchors']) {
    for (const priv of ['INSERT', 'UPDATE', 'DELETE']) {
      assert.equal(await q('SELECT has_table_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_toner_v1', t, priv]), false, t + priv);
    }
  }
  for (const [role, priv, want] of [['pi1_memory_rpc_toner_v1', 'UPDATE', false], ['pi1_memory_rpc_toner_v1', 'DELETE', false],
    ['pi1_memory_rpc_toner_v1', 'TRUNCATE', false], ['pi1_memory_rpc_toner_v1', 'INSERT', true],
    ['pi1_memory_rpc_gateway_v1', 'SELECT', false], ['pi1_memory_rpc_gateway_v1', 'INSERT', false],
    ['pi1_memory_rpc_gateway_v1', 'UPDATE', false], ['pi1_memory_rpc_gateway_v1', 'DELETE', false]]) {
    assert.equal(await q('SELECT has_table_privilege($1,$2,$3) AS v', [role, 'pi1_memory_rpc_control_v1.tones', priv]), want, role + priv);
  }
  const columns = await q(`SELECT array_agg(column_name::text ORDER BY column_name) AS v FROM information_schema.columns
    WHERE table_schema='pi1_memory_rpc_control_v1' AND table_name='tones'`);
  assert.deepEqual(columns, ['about_record_id', 'about_version', 'made_at', 'made_by_client', 'owner_id', 'said_record_id', 'tone', 'tone_id']);
  // Nothing about a memory is ever deleted: plain foreign keys (no cascade, no set-null) and no triggers.
  assert.deepEqual(await q(`SELECT array_agg(confdeltype::text ORDER BY conname) AS v FROM pg_constraint
    WHERE conrelid='pi1_memory_rpc_control_v1.tones'::regclass AND contype='f'`), ['a', 'a', 'a', 'a']);
  assert.equal(await q("SELECT count(*)::integer AS v FROM pg_trigger WHERE tgrelid='pi1_memory_rpc_control_v1.tones'::regclass AND NOT tgisinternal"), 0);
  const internals = ['pi1_memory_rpc_private_v1.apply_tone(jsonb)', 'pi1_memory_rpc_private_v1.your_words(uuid,uuid)',
    'pi1_memory_rpc_private_v1.may_tone(uuid,uuid)', 'pi1_memory_rpc_private_v1.tone_now(uuid,uuid)',
    'pi1_memory_rpc_private_v1.tone_applies(pi1_memory_rpc_control_v1.tones)', 'pi1_memory_rpc_private_v1.tone_document(pi1_memory_rpc_control_v1.tones)',
    'pi1_memory_rpc_private_v1.valid_tone_request(jsonb)', 'pi1_memory_rpc_private_v1.standing(uuid,uuid)'];
  for (const fn of internals) {
    for (const role of ['pi1_memory_rpc_gateway_v1', 'public']) {
      assert.equal(await q('SELECT has_function_privilege($1,$2,$3) AS v', [role, fn, 'EXECUTE']), false, role + fn);
    }
  }
  for (const fn of ['pi1_memory_rpc_v1.tone_dispatch(text,jsonb,jsonb)', 'pi1_memory_rpc_private_v1.run_tone(text,jsonb,jsonb)']) {
    assert.equal(await q('SELECT has_function_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_gateway_v1', fn, 'EXECUTE']), true, fn);
    assert.equal(await q('SELECT has_function_privilege($1,$2,$3) AS v', ['public', fn, 'EXECUTE']), false, fn);
  }
  assert.equal(await q("SELECT count(*)::integer AS v FROM pi14_core.grants WHERE 'tone'=ANY(actions)"), 0);
  assert.deepEqual([...RPC_TONE_PROFILE.operations], ['tone.mark', 'tone.of']);
});

test('TO10 every memory handed out says how it was meant: recalled, found, offered, asked about or replied to, a joke is told as a joke', async () => {
  await grant('recall', 'tone', 'ask', 'moment', 'meaning', 'timely');
  await admin().query("INSERT INTO pi1_memory_rpc_control_v1.meaning_models VALUES ('synthetic-unit@3',3) ON CONFLICT DO NOTHING");
  const side = async (create, bridge) => {
    const transport = bridge(db), backend = await create({ origin, enabled: true, fetchImpl: transport.fetch, identity, credentials });
    return async r => backend.dispatch(Buffer.from(JSON.stringify(r)), 'Bearer ' + await token());
  };
  const env = v => (operation, body) => ({ version: v, request_id: randomUUID(), operation, context: structuredClone(requestContextA), body });
  const rm = env(RECALL_MARKED_VERSION), tq = env(TENSION_VERSION), mq = env(MOMENT_VERSION), nq = env(MEANING_VERSION), sq = env(TIMELY_VERSION);
  const sure = async (send, validate, r) => {
    const reply = await send(r); assert.equal(reply.status, 'ok', JSON.stringify(reply)); assert(validate(r, reply)); return reply.data;
  };
  const w = await writer(), { call } = await toner();
  const recallM = await side(createRecallMarkedRpcBackend, recallMarkedBridge), ask = await side(createTensionRpcBackend, tensionBridge);
  const note = await side(createMomentRpcBackend, momentBridge), finder = await side(createMeaningRpcBackend, meaningBridge);
  const soon = await side(createTimelyRpcBackend, timelyBridge);
  const boss = await save(w, said('你说过：明天我就把老板炒了', { words: '明天我就把老板炒了', situation: '加班到很晚时' }, at));
  const work = await save(w, said('你说过：我挺喜欢现在的工作', { words: '我挺喜欢现在的工作' }, at));
  for (const [m, v] of [[boss, [1, 0, 0]], [work, [0, 1, 0]]]) {
    await sure(finder, validateMeaningExchange, nq('meaning.index', { record_id: m.record_id, version: 1, model_id: 'synthetic-unit@3', vector: encodeVector(v) }));
  }
  const day = new Date().toISOString().slice(0, 10);
  await sure(soon, validateTimelyExchange, sq('timely.anchor', { record_id: boss.record_id, version: 1, words: '明天', on: addDays(day, 1), yearly: false }));
  const tid = randomUUID(), mid = randomUUID();
  await sure(ask, validateTensionExchange, tq('tension.raise', { tension_id: tid, record_ids: [boss.record_id, work.record_id], question: '你说要炒老板，又说喜欢现在的工作？' }));
  await sure(note, validateMomentExchange, mq('moment.record', { moment_id: mid, kind: 'suggestion', text: '要不要帮你写辞职信？', about_record_ids: [boss.record_id] }));
  const reply = await save(w, said('你说过：哈哈开玩笑的，别写', { words: '哈哈开玩笑的，别写' }, at)); // Said after both: a genuine reply.
  await sure(note, validateMomentExchange, mq('moment.react', { moment_id: mid, reaction: { type: 'words', record_id: reply.record_id } }));
  await sure(ask, validateTensionExchange, tq('tension.resolve', { tension_id: tid, outcome: 'answered', answer_record_id: reply.record_id }));
  const look = async () => {
    const found = (await sure(recallM, validateRecallMarkedExchange, rm('knowledge.search', { query: '你说过', filter: { states: ['active', 'candidate'] }, page: { limit: 10, cursor: null } }))).items;
    const one = (await sure(recallM, validateRecallMarkedExchange, rm('knowledge.get', { record_id: boss.record_id }))).item;
    const t = (await sure(ask, validateTensionExchange, tq('tension.list', { record_id: null }))).tensions[0];
    const m = (await sure(note, validateMomentExchange, mq('moment.list', { about_record_id: null, kind: null }))).moments[0];
    const meant = (await sure(finder, validateMeaningExchange, nq('meaning.search', { model_id: 'synthetic-unit@3', vector: encodeVector([1, 0, 0]), limit: 5 }))).matches;
    const offered = (await sure(soon, validateTimelyExchange, sq('timely.candidates', { today: day, horizon_days: 14, limit: 10, meaning: null }))).candidates;
    return { recalled: Object.fromEntries(found.map(e => [e.memory.record_id, [e.standing, e.tone]])), one: [one.standing, one.tone],
      sides: Object.fromEntries(t.record_ids.map((id, i) => [id, t.record_tone[i]])), answer: t.answer_tone,
      about: m.about_tone, reply: m.reactions.map(r => r.tone),
      found: Object.fromEntries(meant.map(x => [x.record_id, x.tone])), offered: offered.map(x => [x.record_id, x.tone]) };
  };
  // A joke is not a negation: the memory stays a basis throughout (standing 'basis').
  const expect = (b, r, more = {}) => ({ recalled: { [boss.record_id]: ['basis', b], [work.record_id]: ['basis', 'plain'], [reply.record_id]: ['basis', r], ...more }, one: ['basis', b],
    sides: { [boss.record_id]: b, [work.record_id]: 'plain' }, answer: r, about: [b], reply: [r],
    found: { [boss.record_id]: b, [work.record_id]: 'plain' }, offered: [[boss.record_id, b]] });
  assert.deepEqual(await look(), expect('plain', 'plain'));
  await run(call, doubt(boss)); // The partner only senses it: a doubt, told as one, everywhere.
  assert.deepEqual(await look(), expect('maybe_joke', 'plain'));
  await run(call, joke(boss, reply)); // "哈哈开玩笑的": your words settle it.
  assert.deepEqual(await look(), expect('joke', 'plain'));
  await run(call, joke(reply, reply)); // The reply itself was said laughing, too.
  assert.deepEqual(await look(), expect('joke', 'joke'));
  // Told without the 'tone' Grant: hiding it would let a joke be taken as plain fact ('tone' still gates marking).
  await revoke('tone'); assert.deepEqual(await look(), expect('joke', 'joke')); await grant('tone');
  const serious = await save(w, life.serious); await run(call, earnest(boss, serious)); // Later: "我是认真的".
  assert.deepEqual(await look(), expect('earnest', 'joke', { [serious.record_id]: ['basis', 'plain'] }));
  // The 0.1 recall is unchanged: no tone, no standing.
  const plain = await recall(boss.record_id); assert.equal(plain.status, 'ok');
  assert.equal(Object.hasOwn(plain.data.item, 'tone') || Object.hasOwn(plain.data.item, 'standing'), false);
  // Replaced in place: the five surfaces keep asking; the gateway never can. It reads as the tone role, nobody else.
  const q = async (sql, params) => (await admin().query(sql, params)).rows[0].v;
  const may = role => q("SELECT has_function_privilege($1,'pi1_memory_rpc_private_v1.tone_now(uuid,uuid)','EXECUTE') AS v", [role]);
  assert.deepEqual(await Promise.all(['pi1_memory_rpc_recaller_v1', 'pi1_memory_rpc_asker_v1', 'pi1_memory_rpc_momenter_v1',
    'pi1_memory_rpc_meaning_v1', 'pi1_memory_rpc_timely_v1', 'pi1_memory_rpc_gateway_v1', 'public'].map(may)), [true, true, true, true, true, false, false]);
  assert.deepEqual(await q(`SELECT jsonb_build_array(p.prosecdef,pg_get_userbyid(p.proowner)) AS v FROM pg_proc p
    WHERE p.oid='pi1_memory_rpc_private_v1.tone_now(uuid,uuid)'::regprocedure`), [true, 'pi1_memory_rpc_toner_v1']);
  await cleanBindings();
});
