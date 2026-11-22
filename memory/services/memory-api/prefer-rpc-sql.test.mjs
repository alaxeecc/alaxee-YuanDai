import { test as nodeTest, before, beforeEach, after } from 'node:test';
import assert from 'node:assert/strict';
import { randomUUID, randomBytes, createSecretKey } from 'node:crypto';
import { start, reset, networkDenials, origin, issuer, subjects, gatewayToken, apiKey, clients, F, S, X } from './sql-fixtures.mjs';
import { installWrite, setWritePolicy, writeBridge } from './write-sql-fixtures.mjs';
import { installRecall } from './recall-sql-fixtures.mjs';
import { installTension } from './tension-sql-fixtures.mjs';
import { installMoment } from './moment-sql-fixtures.mjs';
import { installMeaning } from './meaning-sql-fixtures.mjs';
import { installTimely } from './timely-sql-fixtures.mjs';
import { installCorrection, correctionBridge } from './correction-sql-fixtures.mjs';
import { installTone, toneBridge } from './tone-sql-fixtures.mjs';
import { installPrefer, preferBridge } from './prefer-sql-fixtures.mjs';
import { requestContextA } from '../../contracts/identity/read-api-fixtures.mjs';
import { createWriteFingerprinter } from '../../contracts/memory-api/idempotency/fingerprint.mjs';
import { createMemoryApiClient } from '../../clients/memory-api/client.mjs';
import { createWriteRpcBackend } from './write-rpc-backend.mjs';
import { createCorrectionRpcBackend } from './correction-rpc-backend.mjs';
import { CORRECTION_VERSION } from './correction-request.mjs';
import { createToneRpcBackend } from './tone-rpc-backend.mjs';
import { TONE_VERSION } from './tone-request.mjs';
import { createPreferRpcBackend, RPC_PREFER_PROFILE } from './prefer-rpc-backend.mjs';
import { validatePreferExchange, PREFER_VERSION } from './prefer-request.mjs';
import { createReadRpcHttpServer } from './rpc-http-host.mjs';
import { createTensionRpcBackend } from './tension-rpc-backend.mjs';
import { tensionBridge } from './tension-sql-fixtures.mjs';
import { TENSION_VERSION, validateTensionExchange } from './tension-request.mjs';
import { bridge as clientBridge } from './http-client-bridge-fixture.mjs';

// "我喝咖啡不加糖", said once: from then on it simply does it, without asking again or saying "我记得你不加糖哦".
// What to do with a preference, and when, is the model's judgement; this surface only gives ONE trusted list of what you
// told it you like, newest first, each said plainly to be settled or why not (negated, a joke, maybe a joke). A read:
// nothing is stored, changed or hidden; an AI guess about your taste is never listed.
// Prefer backend (actual SDK, ES256) -> TEST-ONLY SDK/PG bridge -> fresh PostgreSQL 17 over its own Unix socket.
const test = (name, fn) => nodeTest(name, { timeout: 30000 }, fn);
const authority = 'memory.synthetic.invalid', serviceOrigin = 'https://' + authority;
const key = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign', 'verify']);
const publicKey = { ...await crypto.subtle.exportKey('jwk', key.publicKey), kid: 'prefer-rpc-sql', alg: 'ES256', use: 'sig' };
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
async function preferer({ fetchImpl } = {}) {
  const transport = preferBridge(db);
  const backend = await createPreferRpcBackend({ origin, enabled: true, fetchImpl: fetchImpl ? fetchImpl(transport) : transport.fetch, identity, credentials });
  return { backend, transport, call: async r => backend.dispatch(Buffer.from(JSON.stringify(r)), 'Bearer ' + await token()) };
}
const side = async (create, bridge) => {
  const transport = bridge(db), backend = await create({ origin, enabled: true, fetchImpl: transport.fetch, identity, credentials });
  return async r => backend.dispatch(Buffer.from(JSON.stringify(r)), 'Bearer ' + await token());
};
const at = '2026-06-12T22:30:00.000Z';
const said = (title, payload, observedAt, changes = {}) => ({ domain: 'engineering', kind: 'fact', title, payload,
  scope: structuredClone(requestContextA.scope), source_refs: [], claimed_basis: 'user_stated', observed_at: observedAt,
  valid_from: null, valid_until: null, ...changes });
const likes = (words, changes = {}) => said('你说过：' + words, { words }, at, { kind: 'preference', ...changes });
let keyN = 0;
const wreq = (operation, body) => ({ api_version: '0.1', request_id: randomUUID(), operation, context: structuredClone(requestContextA),
  body, idempotency_key: 'synthetic-prefer-key-' + String(++keyN).padStart(4, '0') });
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
const env = v => (operation, body) => ({ version: v, request_id: randomUUID(), operation, context: structuredClone(requestContextA), body });
const pr = env(PREFER_VERSION);
const list = (limit = 50, after = null) => pr('prefer.list', { limit, after });
function deepFrozen(value) {
  return value === null || typeof value !== 'object' || (Object.isFrozen(value) && Object.values(value).every(deepFrozen));
}
function ok(r, reply) {
  assert.equal(reply.status, 'ok', JSON.stringify(reply)); assert(validatePreferExchange(r, reply)); assert(deepFrozen(reply));
  assert.equal(reply.request_id, r.request_id); return reply.data;
}
const run = async (call, r) => ok(r, await call(r));
const all = async call => (await run(call, list())).preferences;
const shown = ps => ps.map(p => [p.record_id, p.settled, p.why_not]);
function fails(reply, code, r) {
  assert.deepEqual(reply, { version: PREFER_VERSION, request_id: r?.request_id ?? null, operation: r?.operation ?? null,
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
before(async () => {
  db = await start();
  await installWrite(db); await installRecall(db); await installTension(db); await installMoment(db); await installMeaning(db);
  await installTimely(db); await installCorrection(db); await installTone(db); await installPrefer(db);
  console.log('PREFER_RPC_SQL_META ' + JSON.stringify({ engine: db.cluster.engine, ...db.cluster.settings, surface: PREFER_VERSION,
    transport: 'prefer backend/SDK + in-process SDK/PG bridge + fresh PG Unix socket; memories via official client',
    operations: RPC_PREFER_PROFILE.operations, postgrest_running: false, http_listener: false, cloud_run: false }));
});
beforeEach(async () => { await reset(db); await setWritePolicy(db); });
after(async () => { if (db) await db.close(); assert.equal(networkDenials(), 0); console.log('PREFER_RPC_SQL_NETWORK_DENIALS 0'); });

test('PR01 "我喝咖啡不加糖": a preference you stated is listed as settled; listing changes nothing; facts, guesses and others are not listed', async () => {
  await grant('recall', 'prefer', 'review'); await enrollReview();
  const w = await writer(), { call } = await preferer();
  const coffee = await save(w, likes('我喝咖啡不加糖'));
  await save(w, said('你说过：我住在仁川', { words: '我住在仁川' }, at)); // A fact, not a preference.
  const guess = await save(w, said('推测：你不爱吃辣', { guess: true }, null, { kind: 'preference', claimed_basis: 'inferred' }));
  await save(w, said('推测：你喜欢安静', { guess: true }, null, { kind: 'preference', claimed_basis: 'inferred' }));
  await review(w, guess.record_id, 1, 'confirm'); // Even a confirmed AI guess is not something you said.
  const before = { epochs: await epochs(), revisions: await count('pi14_core.revisions') };
  const d = await run(call, list());
  assert.deepEqual([d.next, d.preferences.map(p => [p.record_id, p.version, p.standing, p.tone, p.settled, p.why_not])],
    [null, [[coffee.record_id, 1, 'basis', 'plain', true, null]]]);
  // An observed (not stated) preference in the read sample, and another person's memories, are not listed either.
  assert(!d.preferences.some(p => [X.personal, F.itemB, guess.record_id].includes(p.record_id)));
  assert.deepEqual({ epochs: await epochs(), revisions: await count('pi14_core.revisions') }, before); // A read.
  await cleanBindings();
});

test('PR02 a joke, a doubt or a negated preference is listed but never settled; "我是认真的" is settled; changing your mind moves it to the top', async () => {
  await grant('recall', 'prefer', 'tone', 'correct');
  const w = await writer(), { call } = await preferer(), tone = await side(createToneRpcBackend, toneBridge);
  const corrector = await side(createCorrectionRpcBackend, correctionBridge);
  const mark = async (about, t, words) => {
    const reply = await tone(env(TONE_VERSION)('tone.mark', { tone_id: randomUUID(), about_record_id: about.record_id, version: about.version, tone: t, said_record_id: words ? words.record_id : null }));
    assert.equal(reply.status, 'ok', JSON.stringify(reply));
  };
  const work = await save(w, likes('我最爱加班了')), kidding = await save(w, said('你说过：哈哈开玩笑的', { words: '哈哈开玩笑的' }, at));
  const spicy = await save(w, likes('我能吃辣'));
  const sugar = await save(w, likes('我喝咖啡不加糖'));
  const tea = await save(w, likes('我只喝绿茶')), serious = await save(w, said('你说过：我是认真的', { words: '我是认真的' }, at));
  const sugarNow = await save(w, likes('其实我现在喝咖啡加糖了')); // Said as a correction of the old one: a new preference too.
  await mark(work, 'joke', kidding); await mark(spicy, 'maybe_joke', null); await mark(tea, 'earnest', serious);
  await mark(sugar, 'maybe_joke', null); // Negated AND maybe a joke: what you negated is told first.
  const n = { version: CORRECTION_VERSION, request_id: randomUUID(), operation: 'correction.record', context: structuredClone(requestContextA),
    body: { correction_id: randomUUID(), about_record_id: sugar.record_id, version: 1, said_record_id: sugarNow.record_id } };
  assert.equal((await corrector(n)).status, 'ok');
  const ps = await all(call);
  assert.deepEqual(new Map(ps.map(p => [p.record_id, [p.standing, p.tone, p.settled, p.why_not]])), new Map([
    [sugarNow.record_id, ['basis', 'plain', true, null]], [tea.record_id, ['basis', 'earnest', true, null]],
    [sugar.record_id, ['negated', 'maybe_joke', false, 'negated']], [spicy.record_id, ['basis', 'maybe_joke', false, 'maybe_joke']],
    [work.record_id, ['basis', 'joke', false, 'joke']]]));
  // Changing your mind is new experience: the revised one comes first, starting plain (the joke was about the old words).
  const v2 = await revise(w, work, likes('其实我挺喜欢加班的'));
  const after = await all(call);
  assert.deepEqual([after.length, after[0].record_id, after[0].version, after[0].tone, after[0].settled], [5, work.record_id, v2.version, 'plain', true]);
  assert(after[0].updated_at > ps[0].updated_at && after[0].said_at === ps.find(p => p.record_id === work.record_id).said_at);
  assert.equal(await count('pi14_core.revisions WHERE record_id=$1', [work.record_id]), 2); // The old words are kept.
  await cleanBindings();
});

test('PR03 newest first, paged without gaps or repeats; only while it holds; only with the Grant and what you can recall', async () => {
  await grant('recall', 'prefer');
  const w = await writer(), { call } = await preferer();
  const day = 86400000, iso = ms => new Date(ms).toISOString();
  const ids = [];
  for (const words of ['我喜欢靠窗的座位', '我不吃香菜', '我早上不喝冷的', '我喜欢安静的餐厅', '我看电影不要剧透']) ids.push((await save(w, likes(words))).record_id);
  await save(w, likes('下周开始我不喝咖啡', { valid_from: iso(Date.now() + 7 * day) })); // Not yet.
  await save(w, likes('上周我想吃清淡点', { valid_from: iso(Date.now() - 9 * day), valid_until: iso(Date.now() - 2 * day) })); // Over.
  // Saved within the same millisecond (as can happen): still paged without gaps, by record_id within that moment.
  await admin().query('UPDATE pi16_core.revision_metadata SET updated_at=(SELECT max(updated_at) FROM pi16_core.revision_metadata WHERE record_id=ANY($1::uuid[])) WHERE record_id=ANY($1::uuid[])', [ids]);
  const full = await all(call);
  assert.deepEqual(full.map(p => p.record_id), [...ids].sort().reverse());
  assert.equal(new Set(full.map(p => p.updated_at)).size, 1);
  const pages = [], seen = [];
  for (let after = null, d; !d || d.next; after = d.next) {
    d = await run(call, list(2, after)); pages.push(d.preferences.length); seen.push(...d.preferences.map(p => p.record_id));
  }
  assert.deepEqual([pages, seen], [[2, 2, 1], full.map(p => p.record_id)]); // Same order, nothing missing, nothing twice.
  assert.equal((await run(call, list(5))).next, null); // Exactly full, nothing more: no "more".
  assert.deepEqual((await run(call, list(4))).next, { updated_at: full[3].updated_at, record_id: full[3].record_id });
  // Only with the Grant ('prefer' denied for the personal domain), and only what you can recall now.
  const personal = await save(w, likes('周末我想睡懒觉', { domain: 'personal' }));
  assert.equal((await all(call))[0].record_id, personal.record_id);
  await admin().query("INSERT INTO pi14_core.grants SELECT owner_id,$1,actor_id,scope_id,'deny',state,ARRAY['prefer'],ARRAY['personal'],kinds,sensitivities,purpose,destination_id,valid_from,valid_until FROM pi14_core.grants WHERE grant_id=$2", [F.extra, F.grantA]);
  assert.deepEqual((await all(call)).map(p => p.record_id), full.map(p => p.record_id));
  await admin().query('DELETE FROM pi14_core.grants WHERE grant_id=$1', [F.extra]);
  await revoke('recall'); // What you said is still a candidate: without 'recall' it cannot be recalled, so it is not listed.
  assert.deepEqual(await all(call), []);
  await grant('recall'); await revoke('prefer');
  assert.deepEqual(await all(call), []);
  await cleanBindings();
});

// "喜好变了，自然地问一句": you once said "我爱吃辣", lately "这家太辣了". The partner asks gently (the tension overlay);
// while that waits for you, the old taste is not settled; your answer is told with it; nothing is marked wrong.
async function asker() {
  const call = await side(createTensionRpcBackend, tensionBridge), tn = env(TENSION_VERSION);
  const sure = async r => { const reply = await call(r); assert(validateTensionExchange(r, reply), JSON.stringify(reply)); return reply; };
  return {
    ask: async (a, b, question = '最近口味变清淡了？') => {
      const reply = await sure(tn('tension.raise', { tension_id: randomUUID(), record_ids: [a.record_id, b.record_id], question }));
      assert.equal(reply.status, 'ok', JSON.stringify(reply)); return reply.data.tension;
    },
    settle: async (t, outcome, by) => {
      const reply = await sure(tn('tension.resolve', outcome === 'answered' ? { tension_id: t.tension_id, outcome, answer_record_id: by.record_id } : { tension_id: t.tension_id, outcome }));
      assert.equal(reply.status, 'ok', JSON.stringify(reply)); return reply.data.tension;
    },
    raw: r => call(r), tn,
  };
}
const waiting = (t, other) => ({ tension_id: t.tension_id, other_record_id: other.record_id, raised_at: t.raised_at });
const reply = (t, other, by) => ({ tension_id: t.tension_id, other_record_id: other.record_id, answer_record_id: by.record_id });
const byId = ps => new Map(ps.map(p => [p.record_id, p]));
const view = p => [p.standing, p.tone, p.settled, p.why_not, p.asking, p.answered];

test('PR06 "我爱吃辣" then "这家太辣了": while the question waits it is not settled; your answer is told with it; never marked wrong', async () => {
  await grant('recall', 'prefer', 'ask');
  const w = await writer(), { call } = await preferer(), q = await asker();
  const spicy = await save(w, likes('我爱吃辣')), coffee = await save(w, likes('我喝咖啡不加糖'));
  const hot = await save(w, said('你说过：这家太辣了', { words: '这家太辣了' }, at)); // A remark, not a preference: not listed.
  const before = { epochs: await epochs(), revisions: await count('pi14_core.revisions') };
  const t1 = await q.ask(spicy, hot);
  let ps = byId(await all(call));
  assert.deepEqual([ps.size, view(ps.get(spicy.record_id)), view(ps.get(coffee.record_id))],
    [2, ['basis', 'plain', false, 'asking', waiting(t1, hot), null], ['basis', 'plain', true, null, null, null]]);
  assert.deepEqual({ epochs: await epochs(), revisions: await count('pi14_core.revisions') }, before); // Asking changes no memory.
  // "最近胃不好，先吃清淡的": your answer is a new memory (here a preference too, so it comes first, settled).
  const lighter = await save(w, likes('最近胃不好，先吃清淡的'));
  await q.settle(t1, 'answered', lighter);
  const list1 = await all(call); ps = byId(list1);
  assert.equal(list1[0].record_id, lighter.record_id);
  // The old taste is NOT negated, wrong or hidden: it is still a basis, version 1, and listed; your answer is told with it.
  assert.deepEqual([view(ps.get(spicy.record_id)), ps.get(spicy.record_id).version], [['basis', 'plain', true, null, null, reply(t1, hot, lighter)], 1]);
  assert.deepEqual(view(ps.get(lighter.record_id)), ['basis', 'plain', true, null, null, null]); // The answer is not "asked about".
  assert.equal(await count('pi14_core.revisions WHERE record_id=$1', [spicy.record_id]), 1);
  // Asking again later is the partner's judgement; while it waits, not settled again; the earlier answer is still told.
  const t2 = await q.ask(spicy, hot, '现在还爱吃辣吗？');
  assert.deepEqual(view(byId(await all(call)).get(spicy.record_id)), ['basis', 'plain', false, 'asking', waiting(t2, hot), reply(t1, hot, lighter)]);
  await q.settle(t2, 'unanswered'); // No reply is no conclusion: settled again, nothing inferred from silence.
  assert.deepEqual(view(byId(await all(call)).get(spicy.record_id)), ['basis', 'plain', true, null, null, reply(t1, hot, lighter)]);
  await q.settle(t1, 'dismissed'); // "别问了" after answering keeps the answer.
  assert.deepEqual(byId(await all(call)).get(spicy.record_id).answered, reply(t1, hot, lighter));
  assert.equal((await q.raw(q.tn('tension.raise', { tension_id: randomUUID(), record_ids: [spicy.record_id, hot.record_id], question: '还吃辣吗？' }))).error?.code, 'FORBIDDEN');
  assert.equal(await count('pi14_core.revisions'), before.revisions + 1); // Only your answer was added; nothing else changed.
  await cleanBindings();
});

test('PR07 which question and answer are told: newest; only while all it mentions can be recalled; a joke or negation is told first; no ask Grant needed', async () => {
  await grant('recall', 'prefer', 'ask', 'tone', 'review'); await enrollReview();
  const w = await writer(), { call } = await preferer(), q = await asker(), tone = await side(createToneRpcBackend, toneBridge);
  const spicy = await save(w, likes('我爱吃辣'));
  const hot = await save(w, said('你说过：这家太辣了', { words: '这家太辣了' }, at)), mild = await save(w, said('你说过：今天点了微辣', { words: '今天点了微辣' }, at));
  const tA = await q.ask(spicy, hot), tB = await q.ask(spicy, mild, '最近不太吃辣了？'); // Two questions waiting at once.
  const newest = [[tA, hot], [tB, mild]].sort(([x], [y]) => (x.raised_at === y.raised_at ? (x.tension_id < y.tension_id ? 1 : -1) : (x.raised_at < y.raised_at ? 1 : -1)))[0];
  assert.deepEqual(byId(await all(call)).get(spicy.record_id).asking, waiting(...newest));
  // Answers: the one you said last is told, even if it answers the older question.
  const aB = await save(w, said('你说过：微辣刚好', { words: '微辣刚好' }, at)); await q.settle(tB, 'answered', aB);
  const aA = await save(w, said('你说过：那家是真的太辣', { words: '那家是真的太辣' }, at)); await q.settle(tA, 'answered', aA);
  assert.deepEqual(view(byId(await all(call)).get(spicy.record_id)), ['basis', 'plain', true, null, null, reply(tA, hot, aA)]);
  await q.settle(tB, 'dismissed'); // "别问了" to the older answer later does not make it your latest answer.
  assert.deepEqual(byId(await all(call)).get(spicy.record_id).answered, reply(tA, hot, aA));
  // An answer you cannot recall now (its domain denied) is not told; the earlier one is.
  const tC = await q.ask(spicy, hot, '最近怎么样？');
  const aC = await save(w, said('你说过：胃不舒服', { words: '胃不舒服' }, at, { domain: 'personal' })); await q.settle(tC, 'answered', aC);
  assert.deepEqual(byId(await all(call)).get(spicy.record_id).answered, reply(tC, hot, aC));
  await admin().query("INSERT INTO pi14_core.grants SELECT owner_id,$1,actor_id,scope_id,'deny',state,ARRAY['recall'],ARRAY['personal'],kinds,sensitivities,purpose,destination_id,valid_from,valid_until FROM pi14_core.grants WHERE grant_id=$2", [F.extra, F.grantA]);
  assert.deepEqual(byId(await all(call)).get(spicy.record_id).answered, reply(tA, hot, aA));
  await admin().query('DELETE FROM pi14_core.grants WHERE grant_id=$1', [F.extra]);
  // A waiting question is told without the 'ask' Grant: hiding it would make the old taste look settled.
  const tD = await q.ask(spicy, hot, '还是怕辣？');
  await revoke('ask');
  assert.deepEqual(view(byId(await all(call)).get(spicy.record_id)).slice(2, 5), [false, 'asking', waiting(tD, hot)]);
  // A joke (or a doubt) is told before the question; so is a negation. The question is still told with it.
  const meant = await tone(env(TONE_VERSION)('tone.mark', { tone_id: randomUUID(), about_record_id: spicy.record_id, version: 1, tone: 'maybe_joke', said_record_id: null }));
  assert.equal(meant.status, 'ok', JSON.stringify(meant));
  assert.deepEqual(view(byId(await all(call)).get(spicy.record_id)).slice(1, 5), ['maybe_joke', false, 'maybe_joke', waiting(tD, hot)]);
  // When the other side is rejected (you denied saying it), the question no longer counts, as tension.list would hide it.
  const other = await save(w, likes('我只喝冰美式')), denied = await save(w, said('你说过：今天喝了热拿铁', { words: '今天喝了热拿铁' }, at));
  await grant('ask'); const tE = await q.ask(other, denied, '现在喝热的了？');
  const aE = await save(w, said('你说过：天冷了喝热的', { words: '天冷了喝热的' }, at)); await q.settle(tE, 'answered', aE);
  const tF = await q.ask(other, denied, '还喝热的吗？');
  assert.deepEqual(view(byId(await all(call)).get(other.record_id)).slice(2), [false, 'asking', waiting(tF, denied), reply(tE, denied, aE)]);
  await review(w, denied.record_id, 1, 'reject'); // Neither the waiting question nor the earlier answer counts any more.
  assert.deepEqual(view(byId(await all(call)).get(other.record_id)), ['basis', 'plain', true, null, null, null]);
  await cleanBindings();
});

test('PR08 the device checks the question and the answer it is told; old prefer-local.0 refused', async () => {
  await grant('recall', 'prefer', 'ask');
  const w = await writer(), { call } = await preferer(), q = await asker();
  const spicy = await save(w, likes('我爱吃辣')), coffee = await save(w, likes('我喝咖啡不加糖'));
  const hot = await save(w, said('你说过：这家太辣了', { words: '这家太辣了' }, at));
  const t1 = await q.ask(spicy, hot), lighter = await save(w, said('你说过：最近胃不好', { words: '最近胃不好' }, at));
  await q.settle(t1, 'answered', lighter); const t2 = await q.ask(spicy, hot, '现在呢？');
  const real = await all(call), s = byId(real).get(spicy.record_id);
  assert.deepEqual(view(s), ['basis', 'plain', false, 'asking', waiting(t2, hot), reply(t1, hot, lighter)]);
  const forge = change => preferer({ fetchImpl: t => async (url, init) => {
    const r = await t.fetch(url, init), b = change(JSON.parse(await r.text())), text = JSON.stringify(b), headers = new Headers(r.headers);
    headers.set('content-length', String(Buffer.byteLength(text)));
    const forged = new Response(text, { status: 200, headers }); Object.defineProperty(forged, 'url', { value: url }); return forged;
  } });
  const each = f => b => ({ ...b, data: { ...b.data, preferences: b.data.preferences.map(p => (p.record_id === spicy.record_id ? f(p) : p)) } });
  const others = f => b => ({ ...b, data: { ...b.data, preferences: b.data.preferences.map(p => (p.record_id === coffee.record_id ? f(p) : p)) } });
  for (const change of [
    // (Hiding the question AND its consequence together is self-consistent, so no device can tell; the database decides that.)
    each(p => ({ ...p, settled: true, why_not: null })), // The old taste passed off as settled while the question waits. each(p => ({ ...p, why_not: null })), each(p => ({ ...p, asking: null })),
    others(p => ({ ...p, settled: false, why_not: 'asking' })), // "Asking" with no question.
    each(p => ({ ...p, asking: { ...p.asking, other_record_id: p.record_id } })), each(p => ({ ...p, asking: { ...p.asking, question: '最近口味变清淡了？' } })),
    each(p => ({ ...p, asking: { ...p.asking, raised_at: '2026-02-30T00:00:00.000Z' } })), each(p => ({ ...p, asking: { tension_id: p.asking.tension_id, other_record_id: p.asking.other_record_id } })),
    each(p => ({ ...p, asking: { ...p.asking, tension_id: 'x' } })), each(p => ({ ...p, asking: true })),
    each(p => ({ ...p, answered: { ...p.answered, answer_record_id: p.record_id } })), // Your old taste passed off as your answer.
    each(p => ({ ...p, answered: { ...p.answered, answer_record_id: p.answered.other_record_id } })),
    each(p => ({ ...p, answered: { ...p.answered, other_record_id: p.record_id } })),
    each(p => ({ ...p, answered: { ...p.answered, tension_id: p.asking.tension_id } })), // One question both waiting and answered.
    each(p => ({ ...p, answered: { ...p.answered, wrong: true } })), each(p => ({ ...p, answered: 'yes' })),
    each(p => { const { answered: _, ...rest } = p; return rest; }), each(p => ({ ...p, standing: 'negated', settled: false, why_not: 'asking' }))]) {
    const r = list(); fails(await (await forge(change)).call(r), 'INTEGRITY_ERROR', r);
  }
  const old = { ...list(), version: 'prefer-local.0' };
  fails(await call(old), 'INVALID_REQUEST', null);
  await cleanBindings();
});

test('PR04 backend: disabled by default, strict before sending, never reports a forged reply as success', async () => {
  await grant('recall', 'prefer', 'tone');
  let sends = 0;
  const off = await createPreferRpcBackend({ origin, identity, credentials, fetchImpl: async () => { sends++; throw new Error('no'); } });
  const w = await writer(), { call, transport } = await preferer(), tone = await side(createToneRpcBackend, toneBridge);
  const work = await save(w, likes('我最爱加班了')), kidding = await save(w, said('你说过：哈哈开玩笑的', { words: '哈哈开玩笑的' }, at));
  const coffee = await save(w, likes('我喝咖啡不加糖'));
  const meant = await tone(env(TONE_VERSION)('tone.mark', { tone_id: randomUUID(), about_record_id: work.record_id, version: 1, tone: 'joke', said_record_id: kidding.record_id }));
  assert.equal(meant.status, 'ok', JSON.stringify(meant));
  const r0 = list(); fails(await off.dispatch(Buffer.from(JSON.stringify(r0)), 'Bearer ' + await token()), 'UNAVAILABLE', r0);
  const cur = { updated_at: '2026-06-12T22:30:00.000Z', record_id: coffee.record_id };
  for (const bad of [pr('prefer.list', { limit: 0, after: null }), pr('prefer.list', { limit: 51, after: null }),
    pr('prefer.list', { limit: 1.5, after: null }), pr('prefer.list', { limit: '2', after: null }), pr('prefer.list', { limit: 2 }),
    pr('prefer.list', { limit: 2, after: null, remind: true }), pr('prefer.list', { limit: 2, after: { ...cur, updated_at: '2026-02-30T00:00:00.000Z' } }),
    pr('prefer.list', { limit: 2, after: { ...cur, updated_at: '2026-06-12T22:30:00Z' } }), pr('prefer.list', { limit: 2, after: { ...cur, extra: 1 } }),
    pr('prefer.list', { limit: 2, after: { updated_at: cur.updated_at } }), pr('prefer.confirm', { record_id: coffee.record_id }),
    { ...r0, version: 'tone-local.0' }, { ...r0, version: 'prefer-local.0' }]) {
    fails(await call(bad), 'INVALID_REQUEST', null);
  }
  assert.deepEqual([sends, transport.traces.length], [0, 0]);
  const real = await all(call);
  assert.deepEqual(shown(real), [[coffee.record_id, true, null], [work.record_id, false, 'joke']]);
  const forge = change => preferer({ fetchImpl: t => async (url, init) => {
    const reply = await t.fetch(url, init), b = change(JSON.parse(await reply.text())), text = JSON.stringify(b), headers = new Headers(reply.headers);
    headers.set('content-length', String(Buffer.byteLength(text)));
    const forged = new Response(text, { status: 200, headers }); Object.defineProperty(forged, 'url', { value: url }); return forged;
  } });
  const each = f => b => ({ ...b, data: { ...b.data, preferences: b.data.preferences.map(f) } });
  const joke = p => p.record_id === work.record_id;
  for (const [change, req] of [
    [each(p => (joke(p) ? { ...p, settled: true, why_not: null } : p)), () => list()], // A joke passed off as your real taste.
    [each(p => (joke(p) ? { ...p, tone: 'plain' } : p)), () => list()], [each(p => (joke(p) ? { ...p, settled: true } : p)), () => list()],
    [each(p => (joke(p) ? p : { ...p, settled: false, why_not: 'negated' })), () => list()], // Settled passed off as negated.
    [each(p => (joke(p) ? p : { ...p, standing: 'negated' })), () => list()], [each(p => ({ ...p, why_not: 'stale' })), () => list()],
    [each(p => ({ ...p, remind: true })), () => list()], [each(p => ({ ...p, said_at: '2099-01-01T00:00:00.000Z' })), () => list()],
    [b => ({ ...b, data: { ...b.data, preferences: [...b.data.preferences].reverse() } }), () => list()], // Not newest first.
    [b => ({ ...b, data: { ...b.data, preferences: [b.data.preferences[0], b.data.preferences[0]] } }), () => list()],
    [b => ({ ...b, data: { ...b.data, next: { updated_at: real[1].updated_at, record_id: real[1].record_id } } }), () => list()], // "More" on a short page.
    [b => ({ ...b, data: { ...b.data, next: { updated_at: real[1].updated_at, record_id: real[1].record_id } } }), () => list(1)],
    [b => ({ ...b, data: { preferences: real, next: null } }), () => list(1)], // More than asked for.
    [b => ({ ...b, data: { ...b.data, next: { updated_at: b.data.next.updated_at, record_id: randomUUID() } } }), () => list(1)], // "More" from elsewhere.
    [b => ({ ...b, data: { ...b.data, preferences: [real[0]] } }), () => list(1, { updated_at: real[0].updated_at, record_id: real[0].record_id })],
    [b => ({ ...b, request_id: randomUUID() }), () => list()]]) {
    const r = req(); fails(await (await forge(change)).call(r), 'INTEGRITY_ERROR', r);
  }
  // The database checks the shape itself, not trusting the device (a replay straight to the database).
  const base = structuredClone(transport.traces.at(-1).args); // A genuine call; every replay below starts from it.
  const direct = async (operation, b, profile, version = PREFER_VERSION) => {
    const forged = structuredClone(base);
    forged.p_request = { ...forged.p_request, version, request_id: randomUUID(), operation, body: b };
    if (profile) forged.p_profile = profile;
    return JSON.parse(await (await transport.fetch(origin + RPC_PREFER_PROFILE.path, { method: 'POST', redirect: 'error',
      headers: { 'content-profile': RPC_PREFER_PROFILE.schema, authorization: 'Bearer ' + gatewayToken, apikey: apiKey },
      body: JSON.stringify(forged) })).text());
  };
  assert.equal((await direct('prefer.list', { limit: 1, after: cur })).status, 'ok'); // The direct path itself works...
  const invalid = { version: PREFER_VERSION, request_id: null, operation: null, status: 'error', error: { code: 'INVALID_REQUEST', retryable: false } };
  for (const [op, b] of [['prefer.list', { limit: 0, after: null }], ['prefer.list', { limit: 51, after: null }], ['prefer.list', { limit: 1.5, after: null }],
    ['prefer.list', { limit: '2', after: null }], ['prefer.list', { limit: 2 }], ['prefer.list', { limit: 2, after: null, remind: true }],
    ['prefer.list', { limit: 2, after: { ...cur, updated_at: '2026-02-30T00:00:00.000Z' } }], ['prefer.list', { limit: 2, after: { ...cur, updated_at: '2026-06-12T22:30:00Z' } }],
    ['prefer.list', { limit: 2, after: { ...cur, extra: 1 } }], ['prefer.list', { limit: 2, after: { ...cur, record_id: 'x' } }],
    ['prefer.list', { limit: 2, after: 'latest' }], ['prefer.confirm', { limit: 2, after: null }]]) {
    assert.deepEqual(await direct(op, b), invalid, JSON.stringify(b)); // ...but not these.
  }
  assert.deepEqual(await direct('prefer.list', { limit: 2, after: null }, 'supabase-https-rpc-tone.local-0-candidate'), invalid);
  assert.deepEqual(await direct('prefer.list', { limit: 2, after: null }, null, 'prefer-local.0'), invalid);
  await admin().query("UPDATE pi15_control.sessions SET state='revoked' WHERE issuer=$1 AND session_id=$2", [issuer, S.sessionA]);
  const revoked = list(); fails(await call(revoked), 'UNAUTHENTICATED', revoked);
  await cleanBindings();
});

test('PR05 boundary: a reading role that can change nothing and owns nothing; nobody by default; internals unreachable', async () => {
  const q = async (sql, params) => (await admin().query(sql, params)).rows[0].v;
  const tables = (await admin().query(`SELECT schemaname||'.'||tablename AS t FROM pg_tables
    WHERE schemaname IN ('pi14_core','pi16_core','pi14_fixture','pi15_control','pi1_memory_rpc_control_v1') ORDER BY 1`)).rows.map(r => r.t);
  assert(tables.includes('pi1_memory_rpc_control_v1.tones') && tables.length > 20);
  for (const t of tables) {
    for (const priv of ['INSERT', 'UPDATE', 'DELETE', 'TRUNCATE']) {
      assert.equal(await q('SELECT has_table_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_preferer_v1', t, priv]), false, t + priv);
    }
  }
  assert.equal(await q("SELECT count(*)::integer AS v FROM pg_class c JOIN pg_roles r ON r.oid=c.relowner WHERE r.rolname='pi1_memory_rpc_preferer_v1' AND c.relkind IN ('r','p','v','m')"), 0);
  assert.equal(await q("SELECT count(*)::integer AS v FROM pg_class WHERE relname ~ 'prefer'"), 0); // Nothing stored: no table of its own.
  const internals = ['pi1_memory_rpc_private_v1.apply_prefer(jsonb)', 'pi1_memory_rpc_private_v1.may_prefer(uuid,uuid)',
    'pi1_memory_rpc_private_v1.prefer_why_not(uuid,uuid)', 'pi1_memory_rpc_private_v1.valid_prefer_request(jsonb)',
    'pi1_memory_rpc_private_v1.prefer_asking(uuid,uuid)', 'pi1_memory_rpc_private_v1.prefer_answered(uuid,uuid)'];
  for (const fn of internals) {
    for (const role of ['pi1_memory_rpc_gateway_v1', 'public']) {
      assert.equal(await q('SELECT has_function_privilege($1,$2,$3) AS v', [role, fn, 'EXECUTE']), false, role + fn);
    }
  }
  for (const fn of ['pi1_memory_rpc_v1.prefer_dispatch(text,jsonb,jsonb)', 'pi1_memory_rpc_private_v1.run_prefer(text,jsonb,jsonb)']) {
    assert.equal(await q('SELECT has_function_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_gateway_v1', fn, 'EXECUTE']), true, fn);
    assert.equal(await q('SELECT has_function_privilege($1,$2,$3) AS v', ['public', fn, 'EXECUTE']), false, fn);
  }
  // prefer-local.1: the question and answer are read with the asker's rights; the reading role itself still cannot see the table.
  for (const fn of ['prefer_asking', 'prefer_answered']) {
    assert.deepEqual((await admin().query("SELECT r.rolname,p.prosecdef,p.provolatile FROM pg_proc p JOIN pg_roles r ON r.oid=p.proowner WHERE p.oid=('pi1_memory_rpc_private_v1.'||$1||'(uuid,uuid)')::regprocedure", [fn])).rows[0],
      { rolname: 'pi1_memory_rpc_asker_v1', prosecdef: true, provolatile: 's' });
    assert.equal(await q('SELECT has_function_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_preferer_v1', 'pi1_memory_rpc_private_v1.' + fn + '(uuid,uuid)', 'EXECUTE']), true, fn);
  }
  assert.equal(await q('SELECT has_table_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_preferer_v1', 'pi1_memory_rpc_control_v1.tensions', 'SELECT']), false);
  assert.equal(await q("SELECT count(*)::integer AS v FROM pi14_core.grants WHERE 'prefer'=ANY(actions)"), 0);
  assert.deepEqual([...RPC_PREFER_PROFILE.operations], ['prefer.list']);
});
