import { test as nodeTest, before, beforeEach, after } from 'node:test';
import assert from 'node:assert/strict';
import { randomUUID, randomBytes, createSecretKey } from 'node:crypto';
import { start, reset, networkDenials, origin, issuer, subjects, gatewayToken, apiKey, clients, F, S } from './sql-fixtures.mjs';
import { installWrite, setWritePolicy, writeBridge } from './write-sql-fixtures.mjs';
import { installRecall } from './recall-sql-fixtures.mjs';
import { installTension } from './tension-sql-fixtures.mjs';
import { installMoment, momentBridge } from './moment-sql-fixtures.mjs';
import { installMeaning } from './meaning-sql-fixtures.mjs';
import { installTimely } from './timely-sql-fixtures.mjs';
import { installCorrection, correctionBridge } from './correction-sql-fixtures.mjs';
import { installTone, toneBridge } from './tone-sql-fixtures.mjs';
import { installBanter, banterBridge } from './banter-sql-fixtures.mjs';
import { requestContextA } from '../../contracts/identity/read-api-fixtures.mjs';
import { createWriteFingerprinter } from '../../contracts/memory-api/idempotency/fingerprint.mjs';
import { createMemoryApiClient } from '../../clients/memory-api/client.mjs';
import { createWriteRpcBackend } from './write-rpc-backend.mjs';
import { createCorrectionRpcBackend } from './correction-rpc-backend.mjs';
import { CORRECTION_VERSION } from './correction-request.mjs';
import { createToneRpcBackend } from './tone-rpc-backend.mjs';
import { TONE_VERSION } from './tone-request.mjs';
import { createMomentRpcBackend } from './moment-rpc-backend.mjs';
import { MOMENT_VERSION, validateMomentExchange } from './moment-request.mjs';
import { createBanterRpcBackend, RPC_BANTER_PROFILE } from './banter-rpc-backend.mjs';
import { validateBanterExchange, BANTER_VERSION } from './banter-request.mjs';
import { createReadRpcHttpServer } from './rpc-http-host.mjs';
import { bridge as clientBridge } from './http-client-bridge-fixture.mjs';

// "A small joke from what we went through": when you promise an early night again, the partner may say "上次你也这么说的哦".
// WHEN and HOW is the model's judgement, from experience (jokes it made and how you reacted, moment-local). This overlay
// only keeps the lines that cannot be uncrossed and your say over them: only what you said; not what you said in earnest;
// not when you said "别拿这个开玩笑" or "先别跟我开玩笑", until your own words lift it. Nothing is hidden or deleted.
// Banter backend (actual SDK, ES256) -> TEST-ONLY SDK/PG bridge -> fresh PostgreSQL 17 over its own Unix socket.
const test = (name, fn) => nodeTest(name, { timeout: 30000 }, fn);
const authority = 'memory.synthetic.invalid', serviceOrigin = 'https://' + authority;
const key = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign', 'verify']);
const publicKey = { ...await crypto.subtle.exportKey('jwk', key.publicKey), kid: 'banter-rpc-sql', alg: 'ES256', use: 'sig' };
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
async function banterer({ fetchImpl } = {}) {
  const transport = banterBridge(db);
  const backend = await createBanterRpcBackend({ origin, enabled: true, fetchImpl: fetchImpl ? fetchImpl(transport) : transport.fetch, identity, credentials });
  return { backend, transport, call: async r => backend.dispatch(Buffer.from(JSON.stringify(r)), 'Bearer ' + await token()) };
}
const side = async (create, bridge) => {
  const transport = bridge(db), backend = await create({ origin, enabled: true, fetchImpl: transport.fetch, identity, credentials });
  return async r => backend.dispatch(Buffer.from(JSON.stringify(r)), 'Bearer ' + await token());
};
const said = (title, payload, observedAt, changes = {}) => ({ domain: 'engineering', kind: 'fact', title, payload,
  scope: structuredClone(requestContextA.scope), source_refs: [], claimed_basis: 'user_stated', observed_at: observedAt,
  valid_from: null, valid_until: null, ...changes });
let keyN = 0;
const wreq = (operation, body) => ({ api_version: '0.1', request_id: randomUUID(), operation, context: structuredClone(requestContextA),
  body, idempotency_key: 'synthetic-banter-key-' + String(++keyN).padStart(4, '0') });
async function save(w, record) {
  const reply = await w.dispatch(wreq('knowledge.propose', { record }), { accessToken: await token() });
  assert.equal(reply.status, 'ok', JSON.stringify(reply)); return { ...reply.data, record };
}
async function review(w, id, version, decision) {
  const reply = await w.dispatch(wreq('knowledge.review', { record_id: id, expected_version: version, decision }), { accessToken: await token() });
  assert.equal(reply.status, 'ok', JSON.stringify(reply)); return reply.data;
}
const env = v => (operation, body) => ({ version: v, request_id: randomUUID(), operation, context: structuredClone(requestContextA), body });
const br = env(BANTER_VERSION);
const say = (about, stance, words, { id = randomUUID() } = {}) =>
  br('banter.say', { word_id: id, about_record_id: about ? about.record_id : null, stance, said_record_id: words.record_id });
const hold = (about, words, o) => say(about, 'hold', words, o);
const allow = (about, words, o) => say(about, 'allow', words, o);
const may = (...ms) => br('banter.may', { record_ids: ms.map(m => m.record_id) });
function deepFrozen(value) {
  return value === null || typeof value !== 'object' || (Object.isFrozen(value) && Object.values(value).every(deepFrozen));
}
function ok(r, reply) {
  assert.equal(reply.status, 'ok', JSON.stringify(reply)); assert(validateBanterExchange(r, reply)); assert(deepFrozen(reply));
  assert.equal(reply.request_id, r.request_id); return reply.data;
}
const run = async (call, r) => ok(r, await call(r));
const answerOf = async (call, m) => (await run(call, may(m))).records[0];
const verdict = async (call, ...ms) => (await run(call, may(...ms))).records.map(s => [s.may_joke, s.why_not]);
function fails(reply, code, r) {
  assert.deepEqual(reply, { version: BANTER_VERSION, request_id: r?.request_id ?? null, operation: r?.operation ?? null,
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
  early: said('你说过：今晚一定早睡', { words: '今晚一定早睡' }, at),
  again: said('你说过：今晚真的要早睡了', { words: '今晚真的要早睡了' }, at),
  caught: said('你说过：哈哈被你发现了', { words: '哈哈被你发现了' }, at),
  dad: said('你说过：我爸住院了', { words: '我爸住院了' }, at),
  dadHold: said('你说过：我爸住院了，别拿这个开玩笑', { words: '我爸住院了，别拿这个开玩笑' }, at),
  dont: said('你说过：别拿这个开玩笑', { words: '别拿这个开玩笑' }, at),
  okNow: said('你说过：这个现在可以开玩笑了', { words: '这个现在可以开玩笑了' }, at),
  notNow: said('你说过：今天心情不好，先别跟我开玩笑', { words: '今天心情不好，先别跟我开玩笑' }, at),
  better: said('你说过：好了，可以开玩笑了', { words: '好了，可以开玩笑了' }, at),
  serious: said('你说过：我是认真的', { words: '我是认真的' }, at),
  stillSerious: said('你说过：不，我还是认真的', { words: '不，我还是认真的' }, at),
  boss: said('你说过：我要把老板炒了', { words: '我要把老板炒了' }, at),
  forget: said('你说过：早睡那句就别当真了', { words: '早睡那句就别当真了' }, at),
};
before(async () => {
  db = await start();
  await installWrite(db); await installRecall(db); await installTension(db); await installMoment(db); await installMeaning(db);
  await installTimely(db); await installCorrection(db); await installTone(db); await installBanter(db);
  console.log('BANTER_RPC_SQL_META ' + JSON.stringify({ engine: db.cluster.engine, ...db.cluster.settings, surface: BANTER_VERSION,
    transport: 'banter backend/SDK + in-process SDK/PG bridge + fresh PG Unix socket; memories via official client',
    operations: RPC_BANTER_PROFILE.operations, postgrest_running: false, http_listener: false, cloud_run: false }));
});
beforeEach(async () => { await reset(db); await setWritePolicy(db); });
after(async () => { if (db) await db.close(); assert.equal(networkDenials(), 0); console.log('BANTER_RPC_SQL_NETWORK_DENIALS 0'); });

test('BA01 "今晚一定早睡" again: what you said may be teased about; asking changes nothing; the tease and your reaction are experiences', async () => {
  await grant('recall', 'banter', 'moment');
  const w = await writer(), { call } = await banterer(), moment = await side(createMomentRpcBackend, momentBridge);
  const early = await save(w, life.early), again = await save(w, life.again);
  // Whether and how to tease is the model's call; the tease and how you took it are kept as experience (moment-local).
  const mq = env(MOMENT_VERSION), sure = async r => { const reply = await moment(r); assert.equal(reply.status, 'ok', JSON.stringify(reply)); assert(validateMomentExchange(r, reply)); return reply.data; };
  const tease = mq('moment.record', { moment_id: randomUUID(), kind: 'joke', text: '上次你也这么说的哦', about_record_ids: [early.record_id] });
  await sure(tease);
  const caught = await save(w, life.caught);
  await sure(mq('moment.react', { moment_id: tease.body.moment_id, reaction: { type: 'words', record_id: caught.record_id } }));
  const told = (await sure(mq('moment.list', { about_record_id: early.record_id, kind: 'joke' }))).moments;
  assert.deepEqual(told.map(m => [m.text, m.reactions.map(x => [x.type, x.record_id])]), [['上次你也这么说的哦', [['words', caught.record_id]]]]);
  // Asking whether you may be teased changes nothing: no word, no memory, no epoch.
  const before = { epochs: await epochs(), revisions: await count('pi14_core.revisions') };
  const fresh = s => ({ record_id: s.record_id, standing: 'basis', tone: 'plain', may_joke: true, why_not: null, words: [], quiet: null });
  assert.deepEqual(await run(call, may(early, again)), { all_held: false, all_words: [], records: [fresh(early), fresh(again)] });
  assert.deepEqual({ epochs: await epochs(), revisions: await count('pi14_core.revisions') }, before);
  assert.equal(await count('pi1_memory_rpc_control_v1.banter_words'), 0);
  await cleanBindings();
});

test('BA02 "别拿这个开玩笑" holds that one memory; your later words lift it; every word is kept', async () => {
  await grant('recall', 'banter');
  const w = await writer(), { call } = await banterer();
  const dad = await save(w, life.dad), early = await save(w, life.early), dont = await save(w, life.dont);
  const h = hold(dad, dont), made = await run(call, h);
  assert.deepEqual([made.created, made.word.about_record_id, made.word.stance, made.word.said_record_id, made.word.applies],
    [true, dad.record_id, 'hold', dont.record_id, true]);
  assert.deepEqual(await verdict(call, dad, early), [[false, 'held'], [true, null]]); // Only that memory.
  const s = await answerOf(call, dad);
  assert.deepEqual([s.standing, s.tone, s.words], ['basis', 'plain', [made.word]]); // Still a basis: holding is not negating.
  const okNow = await save(w, life.okNow);
  await run(call, allow(dad, okNow));
  const t = await answerOf(call, dad);
  assert.deepEqual([t.may_joke, t.why_not, t.words.map(x => [x.stance, x.applies])], [true, null, [['hold', true], ['allow', true]]]);
  // The same words can say it: "我爸住院了，别拿这个开玩笑".
  const dadHold = await save(w, life.dadHold);
  await run(call, hold(dadHold, dadHold));
  assert.deepEqual(await verdict(call, dadHold), [[false, 'held']]);
  assert.equal(await count('pi1_memory_rpc_control_v1.banter_words'), 3);
  await cleanBindings();
});

test('BA03 "先别跟我开玩笑" holds everything, even what you allowed and what you say later; "好了" lifts it; one you held stays held', async () => {
  await grant('recall', 'banter');
  const w = await writer(), { call } = await banterer();
  // Someone else's "先别跟我开玩笑" is theirs, not yours, even if said later (another Owner, synthetic row).
  await admin().query("INSERT INTO pi1_memory_rpc_control_v1.banter_words VALUES ($1,gen_random_uuid(),NULL,'hold',$2,clock_timestamp()+interval '1 hour',$3)", [F.ownerB, F.itemB, clients.b]);
  const early = await save(w, life.early), dad = await save(w, life.dad), dont = await save(w, life.dont), okNow = await save(w, life.okNow);
  await run(call, allow(early, okNow)); await run(call, hold(dad, dont));
  assert.deepEqual([(await run(call, may(early))).all_held, ...await verdict(call, early)], [false, [true, null]]);
  const notNow = await save(w, life.notNow), n = await run(call, hold(null, notNow));
  assert.equal(n.word.about_record_id, null);
  const again = await save(w, life.again); // Said after "先别跟我开玩笑": held too.
  const d = await run(call, may(early, dad, again));
  assert.deepEqual([d.all_held, d.all_words, d.records.map(s => [s.may_joke, s.why_not])],
    [true, [n.word], [[false, 'all_held'], [false, 'all_held'], [false, 'all_held']]]);
  const better = await save(w, life.better);
  await run(call, allow(null, better));
  const e = await run(call, may(early, dad, again));
  assert.deepEqual([e.all_held, e.all_words.map(x => x.stance), e.records.map(s => [s.may_joke, s.why_not])],
    [false, ['hold', 'allow'], [[true, null], [false, 'held'], [true, null]]]);
  assert.equal(await count('pi1_memory_rpc_control_v1.banter_words WHERE owner_id=$1', [F.ownerA]), 4);
  await cleanBindings();
});

test('BA04 "我是认真的": not joked about until your later words say it may be; a doubt does not close anything; negating is not taboo', async () => {
  await grant('recall', 'banter', 'tone', 'correct');
  const w = await writer(), { call } = await banterer(), tone = await side(createToneRpcBackend, toneBridge);
  const tq = env(TONE_VERSION), mark = async (about, t, words) => {
    const reply = await tone(tq('tone.mark', { tone_id: randomUUID(), about_record_id: about.record_id, version: 1, tone: t, said_record_id: words ? words.record_id : null }));
    assert.equal(reply.status, 'ok', JSON.stringify(reply));
  };
  const dad = await save(w, life.dad), serious = await save(w, life.serious);
  await mark(dad, 'earnest', serious);
  const s = await answerOf(call, dad);
  assert.deepEqual([s.tone, s.may_joke, s.why_not], ['earnest', false, 'earnest']);
  const okNow = await save(w, life.okNow);
  await run(call, allow(dad, okNow));
  assert.deepEqual(await verdict(call, dad), [[true, null]]); // Your later words open it.
  await mark(dad, 'maybe_joke', null);
  assert.deepEqual(await verdict(call, dad), [[true, null]]); // A later doubt from the partner does not close it again.
  const still = await save(w, life.stillSerious);
  await mark(dad, 'earnest', still);
  assert.deepEqual(await verdict(call, dad), [[false, 'earnest']]); // ...until you say you mean it again.
  // An earlier "可以开玩笑" does not open something you only later said you meant.
  const boss = await save(w, life.boss), ok2 = await save(w, life.okNow);
  await run(call, allow(boss, ok2));
  const serious2 = await save(w, life.serious);
  await mark(boss, 'earnest', serious2);
  assert.deepEqual(await verdict(call, boss), [[false, 'earnest']]);
  // A partner's doubt ("可能是玩笑") closes nothing.
  const early = await save(w, life.early);
  await mark(early, 'maybe_joke', null);
  assert.deepEqual((await answerOf(call, early)).tone, 'maybe_joke');
  assert.deepEqual(await verdict(call, early), [[true, null]]);
  // Negated is not taboo: told beside it, still something you went through together.
  const forget = await save(w, life.forget), corrector = await side(createCorrectionRpcBackend, correctionBridge);
  const n = { version: CORRECTION_VERSION, request_id: randomUUID(), operation: 'correction.record', context: structuredClone(requestContextA),
    body: { correction_id: randomUUID(), about_record_id: early.record_id, version: 1, said_record_id: forget.record_id } };
  assert.equal((await corrector(n)).status, 'ok');
  const t = await answerOf(call, early);
  assert.deepEqual([t.standing, t.may_joke, t.why_not], ['negated', true, null]);
  await cleanBindings();
});

test('BA05 only your own words, said not before the memory, with the Grant; a guess is not shared experience; rejected words stop counting', async () => {
  await grant('recall', 'banter', 'review'); await enrollReview();
  const w = await writer(), { call } = await banterer();
  const earlyWords = await save(w, life.dont), dad = await save(w, life.dad);
  const guess = await save(w, said('推测：你最近压力很大', { guess: true }, null, { claimed_basis: 'inferred' }));
  const unconfirmed = await save(w, said('推测：你不爱早起', { guess: true }, null, { claimed_basis: 'inferred' }));
  await review(w, guess.record_id, 1, 'confirm'); // Even a confirmed AI guess is not something you went through together.
  const dont = await save(w, life.dont), okNow = await save(w, life.okNow);
  const confirmed = { record_id: guess.record_id };
  for (const [r, code] of [[hold(dad, earlyWords), 'FORBIDDEN'], // Said before the memory existed: not about it.
    [hold(dad, confirmed), 'FORBIDDEN'], [hold(null, confirmed), 'FORBIDDEN'], [hold(dad, unconfirmed), 'NOT_FOUND'],
    [hold(unconfirmed, dont), 'NOT_FOUND'], [hold({ record_id: F.itemB }, dont), 'NOT_FOUND'], [allow(null, { record_id: F.itemB }), 'NOT_FOUND']]) {
    fails(await call(r), code, r);
  }
  assert.equal(await count('pi1_memory_rpc_control_v1.banter_words'), 0);
  // Your words cannot turn a guess into shared experience.
  await run(call, allow(confirmed, okNow));
  const g = await answerOf(call, confirmed);
  assert.deepEqual([g.may_joke, g.why_not, g.words.length], [false, 'not_yours', 1]);
  const unseen = may(unconfirmed); fails(await call(unseen), 'NOT_FOUND', unseen);
  // Both the memory and the words need the Grant ('banter' denied for preferences).
  const prefMemory = await save(w, said('你说过：我最爱加班了', { words: '我最爱加班了' }, at, { kind: 'preference' }));
  const prefWords = await save(w, said('你说过：加班的事别拿来开玩笑', { words: '加班的事别拿来开玩笑' }, at, { kind: 'preference' }));
  const factWords = await save(w, life.dont);
  await admin().query("INSERT INTO pi14_core.grants SELECT owner_id,$1,actor_id,scope_id,'deny',state,ARRAY['banter'],domains,ARRAY['preference'],sensitivities,purpose,destination_id,valid_from,valid_until FROM pi14_core.grants WHERE grant_id=$2", [F.extra, F.grantA]);
  for (const r of [hold(prefMemory, factWords), hold(dad, prefWords), hold(null, prefWords)]) fails(await call(r), 'FORBIDDEN', r);
  const hidden = may(prefMemory); fails(await call(hidden), 'NOT_FOUND', hidden);
  await admin().query('DELETE FROM pi14_core.grants WHERE grant_id=$1', [F.extra]);
  assert.equal((await run(call, hold(prefMemory, factWords))).created, true);
  // Words you rejected ("I never said that") stop counting; the history still shows them, without pointing to them.
  const h = hold(dad, dont); await run(call, h);
  assert.deepEqual(await verdict(call, dad), [[false, 'held']]);
  await review(w, dont.record_id, 1, 'reject');
  const s = await answerOf(call, dad);
  assert.deepEqual([s.may_joke, s.words.map(x => [x.word_id, x.applies, x.said_record_id])], [true, [[h.body.word_id, false, null]]]);
  await revoke('banter');
  for (const [r, code] of [[hold(dad, okNow), 'FORBIDDEN'], [may(dad), 'NOT_FOUND']]) fails(await call(r), code, r);
  assert.equal(await count('pi1_memory_rpc_control_v1.banter_words'), 3);
  await cleanBindings();
});

test('BA06 the same words arriving twice at once are stored once; never silently replaced; at most 20 per memory and 20 about joking at all', async () => {
  await grant('recall', 'banter');
  const w = await writer(), a = await banterer(), b = await banterer();
  const dad = await save(w, life.dad), dont = await save(w, life.dont), okNow = await save(w, life.okNow);
  const id = randomUUID(), r1 = hold(dad, dont, { id }), r2 = hold(dad, dont, { id });
  const [x, y] = await Promise.all([a.call(r1), b.call(r2)]);
  assert.deepEqual([ok(r1, x).created, ok(r2, y).created].sort(), [false, true]);
  assert.equal(await count('pi1_memory_rpc_control_v1.banter_words'), 1);
  for (const r of [allow(dad, dont, { id }), hold(dad, okNow, { id }), hold(null, dont, { id }), hold(okNow, okNow, { id })]) {
    fails(await a.call(r), 'VERSION_CONFLICT', r);
  }
  for (let i = 1; i < 20; i++) await run(a.call, (i % 2 ? allow : hold)(dad, i % 2 ? okNow : dont));
  const full = hold(dad, dont); fails(await a.call(full), 'VERSION_CONFLICT', full);
  for (let i = 0; i < 20; i++) await run(a.call, (i % 2 ? allow : hold)(null, i % 2 ? okNow : dont));
  const fullAll = allow(null, okNow); fails(await a.call(fullAll), 'VERSION_CONFLICT', fullAll);
  const d = await run(a.call, may(dad));
  assert.deepEqual([d.all_held, d.all_words.length, d.records[0].why_not, d.records[0].words.length], [false, 20, null, 20]);
  await cleanBindings();
});

test('BA07 backend: disabled by default, strict before sending, never reports a forged reply as success', async () => {
  await grant('recall', 'banter', 'tone');
  let sends = 0;
  const off = await createBanterRpcBackend({ origin, identity, credentials, fetchImpl: async () => { sends++; throw new Error('no'); } });
  const w = await writer(), { call, transport } = await banterer();
  const dad = await save(w, life.dad), early = await save(w, life.early), dont = await save(w, life.dont);
  const r0 = may(dad); fails(await off.dispatch(Buffer.from(JSON.stringify(r0)), 'Bearer ' + await token()), 'UNAVAILABLE', r0);
  const id = dad.record_id, body = { word_id: randomUUID(), about_record_id: id, stance: 'hold', said_record_id: dont.record_id };
  for (const bad of [br('banter.say', { ...body, said_record_id: null }), // Only your words; the partner cannot hold or lift.
    br('banter.say', { ...body, stance: 'tease' }), br('banter.say', { ...body, stance: 'cooldown' }),
    br('banter.say', { word_id: body.word_id, about_record_id: id, stance: 'hold' }), br('banter.say', { ...body, mood: 'sad' }),
    br('banter.say', { ...body, about_record_id: 'all' }), br('banter.may', { record_ids: [id, id] }), br('banter.may', { record_ids: [] }),
    br('banter.may', { record_ids: Array.from({ length: 21 }, () => randomUUID()) }), br('banter.may', { record_ids: [id], score: 1 }),
    br('banter.delete', { word_id: body.word_id }), { ...r0, version: 'tone-local.0' }, { ...r0, version: 'banter-local.0' }]) {
    fails(await call(bad), 'INVALID_REQUEST', null);
  }
  assert.deepEqual([sends, transport.traces.length], [0, 0]);
  const made = await run(call, hold(dad, dont));
  const forge = change => banterer({ fetchImpl: t => async (url, init) => {
    const real = await t.fetch(url, init), b = change(JSON.parse(await real.text())), text = JSON.stringify(b), headers = new Headers(real.headers);
    headers.set('content-length', String(Buffer.byteLength(text)));
    const forged = new Response(text, { status: 200, headers }); Object.defineProperty(forged, 'url', { value: url }); return forged;
  } });
  const each = f => b => ({ ...b, data: { ...b.data, records: b.data.records.map(f) } });
  const fake = { ...made.word, word_id: F.id(972), made_at: '2026-01-01T00:00:00.000Z' };
  for (const [change, req] of [
    [each(s => ({ ...s, may_joke: true, why_not: null })), () => may(dad)], // "别拿这个开玩笑" passed off as fine.
    [each(s => ({ ...s, may_joke: true })), () => may(dad)], [each(s => ({ ...s, may_joke: false })), () => may(early)],
    [each(s => ({ ...s, may_joke: false, why_not: 'held' })), () => may(early)], // A hold nobody said.
    [each(s => ({ ...s, may_joke: false, why_not: 'earnest' })), () => may(early)], // Earnest without "我是认真的".
    [each(s => ({ ...s, may_joke: false, why_not: 'all_held' })), () => may(early)],
    [each(s => ({ ...s, may_joke: false, why_not: 'tired' })), () => may(early)], [each(s => ({ ...s, mood: 'sad' })), () => may(dad)],
    [each(s => ({ ...s, words: [] })), () => may(dad)], [each(s => ({ ...s, words: s.words.map(x => ({ ...x, applies: false })) })), () => may(dad)],
    [each(s => ({ ...s, words: s.words.map(x => ({ ...x, stance: 'allow' })) })), () => may(dad)],
    [each(s => ({ ...s, words: [...s.words, fake] })), () => may(dad)], // Out of order.
    [each(s => ({ ...s, words: s.words.map(x => ({ ...x, about_record_id: null })) })), () => may(dad)],
    [b => ({ ...b, data: { ...b.data, all_held: true } }), () => may(early)], // "先别跟我开玩笑" nobody said.
    [b => ({ ...b, data: { ...b.data, records: [...b.data.records].reverse() } }), () => may(early, dad)],
    [b => ({ ...b, data: { ...b.data, word: { ...b.data.word, stance: 'allow' } } }), () => hold(early, dont)],
    [b => ({ ...b, data: { ...b.data, word: { ...b.data.word, applies: false } } }), () => hold(early, dont)],
    [b => ({ ...b, request_id: randomUUID() }), () => may(dad)]]) {
    const r = req(); fails(await (await forge(change)).call(r), 'INTEGRITY_ERROR', r);
  }
  // "我是认真的" passed off as fine to joke about.
  const tone = await side(createToneRpcBackend, toneBridge), boss = await save(w, life.boss), serious = await save(w, life.serious);
  const meant = await tone(env(TONE_VERSION)('tone.mark', { tone_id: randomUUID(), about_record_id: boss.record_id, version: 1, tone: 'earnest', said_record_id: serious.record_id }));
  assert.equal(meant.status, 'ok', JSON.stringify(meant));
  const asked = may(boss); fails(await (await forge(each(s => ({ ...s, may_joke: true, why_not: null })))).call(asked), 'INTEGRITY_ERROR', asked);
  // "先别跟我开玩笑" passed off as over, or as being about one memory only.
  const notNow = await save(w, life.notNow); await run(call, hold(null, notNow));
  for (const change of [each(s => ({ ...s, may_joke: true, why_not: null })), b => ({ ...b, data: { ...b.data, all_held: false } }),
    b => ({ ...b, data: { ...b.data, all_words: b.data.all_words.map(x => ({ ...x, about_record_id: early.record_id })) } })]) {
    const r = may(early); fails(await (await forge(change)).call(r), 'INTEGRITY_ERROR', r);
  }
  // The database checks the shape itself, not trusting the device (a replay straight to the database).
  const base = structuredClone(transport.traces.at(-1).args); // A genuine call; every replay below starts from it.
  const direct = async (operation, b, profile, version = BANTER_VERSION) => {
    const forged = structuredClone(base);
    forged.p_request = { ...forged.p_request, version, request_id: randomUUID(), operation, body: b };
    if (profile) forged.p_profile = profile;
    return JSON.parse(await (await transport.fetch(origin + RPC_BANTER_PROFILE.path, { method: 'POST', redirect: 'error',
      headers: { 'content-profile': RPC_BANTER_PROFILE.schema, authorization: 'Bearer ' + gatewayToken, apikey: apiKey },
      body: JSON.stringify(forged) })).text());
  };
  assert.equal((await direct('banter.may', { record_ids: [id] })).status, 'ok'); // The direct path itself works...
  const invalid = { version: BANTER_VERSION, request_id: null, operation: null, status: 'error', error: { code: 'INVALID_REQUEST', retryable: false } };
  for (const [op, b] of [['banter.may', { record_ids: [id, id] }], ['banter.may', { record_ids: Array.from({ length: 21 }, () => randomUUID()) }],
    ['banter.may', { record_ids: [] }], ['banter.say', { ...body, said_record_id: null }], ['banter.say', { ...body, stance: 'tease' }],
    ['banter.say', { ...body, mood: 'sad' }], ['banter.say', { ...body, about_record_id: 'all' }], ['banter.delete', { word_id: body.word_id }]]) {
    assert.deepEqual(await direct(op, b), invalid, op); // ...but not these.
  }
  assert.deepEqual(await direct('banter.may', { record_ids: [id] }, 'supabase-https-rpc-tone.local-0-candidate'), invalid);
  assert.deepEqual(await direct('banter.may', { record_ids: [id] }, null, 'banter-local.0'), invalid); // The old shape.
  // Only the real holds and the two whose (genuine) replies were forged in transit were stored; none by the replays.
  assert.equal(await count('pi1_memory_rpc_control_v1.banter_words'), 4);
  await admin().query("UPDATE pi15_control.sessions SET state='revoked' WHERE issuer=$1 AND session_id=$2", [issuer, S.sessionA]);
  const revoked = may(dad); fails(await call(revoked), 'UNAUTHENTICATED', revoked);
  await cleanBindings();
});

test('BA08 boundary: words are only ever added (never changed or deleted), no mood or frequency columns, nobody by default, internals unreachable', async () => {
  const q = async (sql, params) => (await admin().query(sql, params)).rows[0].v;
  for (const t of ['pi14_core.items', 'pi14_core.revisions', 'pi16_core.revision_metadata', 'pi14_core.grants', 'pi14_core.scopes',
    'pi1_memory_rpc_control_v1.review_records', 'pi1_memory_rpc_control_v1.corrections', 'pi1_memory_rpc_control_v1.tensions',
    'pi1_memory_rpc_control_v1.moments', 'pi1_memory_rpc_control_v1.moment_reactions', 'pi1_memory_rpc_control_v1.meaning_vectors',
    'pi1_memory_rpc_control_v1.timely_anchors', 'pi1_memory_rpc_control_v1.tones']) {
    for (const priv of ['INSERT', 'UPDATE', 'DELETE']) {
      assert.equal(await q('SELECT has_table_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_banterer_v1', t, priv]), false, t + priv);
    }
  }
  for (const [role, priv, want] of [['pi1_memory_rpc_banterer_v1', 'UPDATE', false], ['pi1_memory_rpc_banterer_v1', 'DELETE', false],
    ['pi1_memory_rpc_banterer_v1', 'TRUNCATE', false], ['pi1_memory_rpc_banterer_v1', 'INSERT', true],
    ['pi1_memory_rpc_toner_v1', 'SELECT', false], ['pi1_memory_rpc_momenter_v1', 'SELECT', false],
    ['pi1_memory_rpc_gateway_v1', 'SELECT', false], ['pi1_memory_rpc_gateway_v1', 'INSERT', false],
    ['pi1_memory_rpc_gateway_v1', 'UPDATE', false], ['pi1_memory_rpc_gateway_v1', 'DELETE', false]]) {
    assert.equal(await q('SELECT has_table_privilege($1,$2,$3) AS v', [role, 'pi1_memory_rpc_control_v1.banter_words', priv]), want, role + priv);
  }
  const columns = await q(`SELECT array_agg(column_name::text ORDER BY column_name) AS v FROM information_schema.columns
    WHERE table_schema='pi1_memory_rpc_control_v1' AND table_name='banter_words'`);
  assert.deepEqual(columns, ['about_record_id', 'made_at', 'made_by_client', 'owner_id', 'said_record_id', 'stance', 'word_id']);
  // Nothing about a memory is ever deleted: plain foreign keys (no cascade, no set-null) and no triggers.
  assert.deepEqual(await q(`SELECT array_agg(confdeltype::text ORDER BY conname) AS v FROM pg_constraint
    WHERE conrelid='pi1_memory_rpc_control_v1.banter_words'::regclass AND contype='f'`), ['a', 'a', 'a', 'a']);
  assert.equal(await q("SELECT count(*)::integer AS v FROM pg_trigger WHERE tgrelid='pi1_memory_rpc_control_v1.banter_words'::regclass AND NOT tgisinternal"), 0);
  const internals = ['pi1_memory_rpc_private_v1.apply_banter(jsonb)', 'pi1_memory_rpc_private_v1.may_banter(uuid,uuid)',
    'pi1_memory_rpc_private_v1.banter_word_applies(pi1_memory_rpc_control_v1.banter_words)', 'pi1_memory_rpc_private_v1.banter_latest(uuid,uuid)',
    'pi1_memory_rpc_private_v1.banter_why_not(uuid,uuid)', 'pi1_memory_rpc_private_v1.banter_word_document(pi1_memory_rpc_control_v1.banter_words)',
    'pi1_memory_rpc_private_v1.banter_words_of(uuid,uuid)', 'pi1_memory_rpc_private_v1.valid_banter_request(jsonb)'];
  for (const fn of internals) {
    for (const role of ['pi1_memory_rpc_gateway_v1', 'public']) {
      assert.equal(await q('SELECT has_function_privilege($1,$2,$3) AS v', [role, fn, 'EXECUTE']), false, role + fn);
    }
  }
  for (const fn of ['pi1_memory_rpc_v1.banter_dispatch(text,jsonb,jsonb)', 'pi1_memory_rpc_private_v1.run_banter(text,jsonb,jsonb)']) {
    assert.equal(await q('SELECT has_function_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_gateway_v1', fn, 'EXECUTE']), true, fn);
    assert.equal(await q('SELECT has_function_privilege($1,$2,$3) AS v', ['public', fn, 'EXECUTE']), false, fn);
  }
  assert.equal(await q("SELECT count(*)::integer AS v FROM pi14_core.grants WHERE 'banter'=ANY(actions)"), 0);
  assert.deepEqual([...RPC_BANTER_PROFILE.operations], ['banter.say', 'banter.may']);
});
