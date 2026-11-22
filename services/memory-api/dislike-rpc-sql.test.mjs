import { test as nodeTest, before, beforeEach, after } from 'node:test';
import assert from 'node:assert/strict';
import { randomUUID, randomBytes, createSecretKey } from 'node:crypto';
import { start, reset, networkDenials, origin, issuer, subjects, gatewayToken, apiKey, clients, F, S } from './sql-fixtures.mjs';
import { installWrite, setWritePolicy, writeBridge } from './write-sql-fixtures.mjs';
import { installRecall } from './recall-sql-fixtures.mjs';
import { installTension } from './tension-sql-fixtures.mjs';
import { installMoment } from './moment-sql-fixtures.mjs';
import { installMeaning } from './meaning-sql-fixtures.mjs';
import { installTimely } from './timely-sql-fixtures.mjs';
import { installCorrection, correctionBridge } from './correction-sql-fixtures.mjs';
import { installTone, toneBridge } from './tone-sql-fixtures.mjs';
import { installDislike, dislikeBridge } from './dislike-sql-fixtures.mjs';
import { requestContextA } from '../../contracts/identity/read-api-fixtures.mjs';
import { createWriteFingerprinter } from '../../contracts/memory-api/idempotency/fingerprint.mjs';
import { createMemoryApiClient } from '../../clients/memory-api/client.mjs';
import { createWriteRpcBackend } from './write-rpc-backend.mjs';
import { createCorrectionRpcBackend } from './correction-rpc-backend.mjs';
import { CORRECTION_VERSION } from './correction-request.mjs';
import { createToneRpcBackend } from './tone-rpc-backend.mjs';
import { TONE_VERSION } from './tone-request.mjs';
import { createDislikeRpcBackend, RPC_DISLIKE_PROFILE } from './dislike-rpc-backend.mjs';
import { validateDislikeExchange, DISLIKE_VERSION } from './dislike-request.mjs';
import { createReadRpcHttpServer } from './rpc-http-host.mjs';
import { bridge as clientBridge } from './http-client-bridge-fixture.mjs';

// "这家外卖味道一般": your words (an experience). "你可能不喜欢这家外卖": the partner's GUESS, pending until you confirm it.
// dislike.note records which of your words a guess was heard from; dislike.list shows each noted guess with those words
// and whether it still has footing. Whether to act on a guess, how softly, and whether to ask is the model's judgement.
// Dislike backend (actual SDK, ES256) -> TEST-ONLY SDK/PG bridge -> fresh PostgreSQL 17 over its own Unix socket.
const test = (name, fn) => nodeTest(name, { timeout: 60000 }, fn);
const authority = 'memory.synthetic.invalid', serviceOrigin = 'https://' + authority;
const key = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign', 'verify']);
const publicKey = { ...await crypto.subtle.exportKey('jwk', key.publicKey), kid: 'dislike-rpc-sql', alg: 'ES256', use: 'sig' };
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
async function disliker({ fetchImpl } = {}) {
  const transport = dislikeBridge(db);
  const backend = await createDislikeRpcBackend({ origin, enabled: true, fetchImpl: fetchImpl ? fetchImpl(transport) : transport.fetch, identity, credentials });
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
const words = (w, changes = {}) => said('你说过：' + w, { words: w }, at, changes);
const guess = (g, changes = {}) => said('推测：' + g, { guess: g }, null, { kind: 'preference', claimed_basis: 'inferred', ...changes });
let keyN = 0;
const wreq = (operation, body) => ({ api_version: '0.1', request_id: randomUUID(), operation, context: structuredClone(requestContextA),
  body, idempotency_key: 'synthetic-dislike-key-' + String(++keyN).padStart(4, '0') });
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
const dl = env(DISLIKE_VERSION);
const note = (g, from, { id = randomUUID(), version = g.version } = {}) =>
  dl('dislike.note', { note_id: id, guess_record_id: g.record_id, version, from_record_id: from.record_id });
const list = (limit = 50, after = null) => dl('dislike.list', { limit, after });
function deepFrozen(value) {
  return value === null || typeof value !== 'object' || (Object.isFrozen(value) && Object.values(value).every(deepFrozen));
}
function ok(r, reply) {
  assert.equal(reply.status, 'ok', JSON.stringify(reply)); assert(validateDislikeExchange(r, reply)); assert(deepFrozen(reply));
  assert.equal(reply.request_id, r.request_id); return reply.data;
}
const run = async (call, r) => ok(r, await call(r));
const all = async call => (await run(call, list())).guesses;
function fails(reply, code, r) {
  assert.deepEqual(reply, { version: DISLIKE_VERSION, request_id: r?.request_id ?? null, operation: r?.operation ?? null,
    status: 'error', error: { code, retryable: code === 'UNAVAILABLE' } });
}
const admin = () => db.cluster.admin;
const count = async (sql, params = []) => (await admin().query(`SELECT count(*)::integer AS n FROM ${sql}`, params)).rows[0].n;
const grant = (...actions) => admin().query('UPDATE pi14_core.grants SET actions=actions||$2::text[] WHERE grant_id=$1', [F.grantA, actions]);
const revoke = action => admin().query('UPDATE pi14_core.grants SET actions=array_remove(actions,$2) WHERE grant_id=$1', [F.grantA, action]);
const enrollReview = () => admin().query('INSERT INTO pi1_memory_rpc_control_v1.review_clients VALUES ($1,$2)', [F.ownerA, clients.a]);
const epochs = async () => (await admin().query('SELECT policy_epoch::text,data_epoch::text FROM pi14_core.principals WHERE owner_id=$1', [F.ownerA])).rows[0];
const NOTES = 'pi1_memory_rpc_control_v1.dislike_notes';
async function cleanBindings() {
  for (const table of ['pi14_fixture.bindings', 'pi15_control.bound_sessions', 'pi1_memory_rpc_control_v1.bound_clients']) {
    assert.equal(await count(`${table} WHERE session_login='authenticator'`), 0);
  }
}
async function marker() {
  const tone = await side(createToneRpcBackend, toneBridge), corrector = await side(createCorrectionRpcBackend, correctionBridge);
  return {
    mark: async (about, t, by) => {
      const reply = await tone(env(TONE_VERSION)('tone.mark', { tone_id: randomUUID(), about_record_id: about.record_id, version: about.version, tone: t, said_record_id: by ? by.record_id : null }));
      assert.equal(reply.status, 'ok', JSON.stringify(reply));
    },
    negate: async (about, by) => {
      const reply = await corrector({ version: CORRECTION_VERSION, request_id: randomUUID(), operation: 'correction.record', context: structuredClone(requestContextA),
        body: { correction_id: randomUUID(), about_record_id: about.record_id, version: about.version, said_record_id: by.record_id } });
      assert.equal(reply.status, 'ok', JSON.stringify(reply));
    },
  };
}
before(async () => {
  db = await start();
  await installWrite(db); await installRecall(db); await installTension(db); await installMoment(db); await installMeaning(db);
  await installTimely(db); await installCorrection(db); await installTone(db); await installDislike(db);
  console.log('DISLIKE_RPC_SQL_META ' + JSON.stringify({ engine: db.cluster.engine, ...db.cluster.settings, surface: DISLIKE_VERSION,
    transport: 'dislike backend/SDK + in-process SDK/PG bridge + fresh PG Unix socket; memories via official client',
    operations: RPC_DISLIKE_PROFILE.operations, postgrest_running: false, http_listener: false, cloud_run: false }));
});
beforeEach(async () => { await reset(db); await setWritePolicy(db); });
after(async () => { if (db) await db.close(); assert.equal(networkDenials(), 0); console.log('DISLIKE_RPC_SQL_NETWORK_DENIALS 0'); });

test('DL01 "这家外卖味道一般": the guess is heard from your words and stays a pending guess; noting touches no memory; only your own words are footing', async () => {
  await grant('recall', 'dislike', 'review'); await enrollReview();
  const w = await writer(), { call } = await disliker();
  const meh = await save(w, words('这家外卖味道一般'));
  const g = await save(w, guess('你可能不喜欢这家外卖'));
  const before = { epochs: await epochs(), revisions: await count('pi14_core.revisions') };
  const r1 = note(g, meh), n1 = await run(call, r1);
  assert.deepEqual([n1.created, n1.note.guess_version], [true, 1]);
  const again = await run(call, { ...r1, request_id: randomUUID() }); // A retry: the same answer.
  assert.deepEqual([again.created, again.note], [false, n1.note]);
  assert.deepEqual({ epochs: await epochs(), revisions: await count('pi14_core.revisions') }, before); // No memory touched.
  const d = await run(call, list());
  assert.deepEqual([d.next, d.guesses.map(x => [x.record_id, x.version, x.review, x.standing,
    x.from.map(f => [f.record_id, f.standing, f.tone, f.holds]), x.why_not])],
  [null, [[g.record_id, 1, 'pending', 'basis', [[meh.record_id, 'basis', 'plain', true]], null]]]);
  // Said again another day: more footing, each word once, oldest said first.
  const worse = await save(w, words('又是这家，真难吃'));
  await run(call, note(g, worse));
  assert.deepEqual((await all(call))[0].from.map(f => f.record_id), [meh.record_id, worse.record_id]);
  // Not footing: another guess (even one you confirmed), someone else's memory. Not a guess: your words, a guessed fact.
  const other = await save(w, guess('你可能喜欢清淡的'));
  await review(w, other.record_id, 1, 'confirm');
  const fact = await save(w, guess('你可能住在仁川', { kind: 'fact' }));
  const stated = await save(w, words('我不吃香菜', { kind: 'preference' })); // Something you said yourself is no guess.
  for (const [r, code] of [[note(g, other), 'FORBIDDEN'], [note(g, { record_id: F.itemB }), 'NOT_FOUND'],
    [note(meh, worse), 'NOT_FOUND'], [note(stated, meh), 'NOT_FOUND'], [note(fact, meh), 'NOT_FOUND'], [note(g, meh, { version: 2 }), 'VERSION_CONFLICT'],
    [{ ...r1, request_id: randomUUID(), body: { ...r1.body, from_record_id: worse.record_id } }, 'VERSION_CONFLICT'], // Same id, other words.
    [note(g, meh), 'VERSION_CONFLICT']]) { // Already noted, under another id.
    fails(await call(r), code, r);
  }
  const snap = { epochs: await epochs(), notes: await count(NOTES) };
  assert.equal(snap.notes, 2);
  await all(call);
  assert.deepEqual({ epochs: await epochs(), notes: await count(NOTES) }, snap); // Listing is a read.
  await cleanBindings();
});

test('DL02 a complaint said as a joke, maybe a joke, or negated is no footing; "我是认真的" is; you decide the guess; a rewritten guess starts without footing', async () => {
  await grant('recall', 'dislike', 'tone', 'correct', 'review'); await enrollReview();
  const w = await writer(), { call } = await disliker(), { mark, negate } = await marker();
  const hotpot = await save(w, words('这家火锅难吃死了')), haha = await save(w, words('哈哈开玩笑的'));
  const movie = await save(w, words('这电影有点闷'));
  const app = await save(w, words('这个软件太难用了')), serious = await save(w, words('我是认真的'));
  const cilantro = await save(w, words('我不爱吃香菜')), nowLike = await save(w, words('其实我现在爱吃香菜了'));
  const noodles = await save(w, words('这家面馆一般般'));
  await mark(hotpot, 'joke', haha); await mark(movie, 'maybe_joke', null); await mark(app, 'earnest', serious);
  await negate(cilantro, nowLike);
  const gHotpot = await save(w, guess('你可能不喜欢这家火锅')), gMovie = await save(w, guess('你可能不喜欢这部电影'));
  const gApp = await save(w, guess('你可能不喜欢这个软件')), gCilantro = await save(w, guess('你可能不喜欢香菜'));
  const gHeavy = await save(w, guess('你可能不喜欢重口味'));
  for (const [g, from] of [[gHotpot, hotpot], [gMovie, movie], [gApp, app], [gCilantro, cilantro], [gHeavy, noodles], [gHeavy, hotpot]]) {
    await run(call, note(g, from));
  }
  const by = gs => new Map(gs.map(x => [x.record_id, [x.review, x.standing, x.from.map(f => [f.tone, f.standing, f.holds]), x.why_not]]));
  assert.deepEqual(by(await all(call)), new Map([
    [gHeavy.record_id, ['pending', 'basis', [['joke', 'basis', false], ['plain', 'basis', true]], null]], // One complaint still holds.
    [gCilantro.record_id, ['pending', 'basis', [['plain', 'negated', false]], 'no_footing']],
    [gApp.record_id, ['pending', 'basis', [['earnest', 'basis', true]], null]],
    [gMovie.record_id, ['pending', 'basis', [['maybe_joke', 'basis', false]], 'no_footing']],
    [gHotpot.record_id, ['pending', 'basis', [['joke', 'basis', false]], 'no_footing']]]));
  // You decide: "对，那软件真不好用" confirms; "没有啊，我挺喜欢重口味的" rejects. Both keep what they were heard from.
  await review(w, gApp.record_id, 1, 'confirm'); await review(w, gHeavy.record_id, 1, 'reject');
  await review(w, gMovie.record_id, 1, 'reject'); // Rejected and without footing: what you said comes first.
  const decided = by(await all(call));
  assert.deepEqual(decided.get(gMovie.record_id), ['rejected', 'negated', [['maybe_joke', 'basis', false]], 'negated']);
  const twice = note({ record_id: gApp.record_id, version: 2 }, app); fails(await call(twice), 'VERSION_CONFLICT', twice); // Still noted.
  assert.deepEqual(decided.get(gApp.record_id), ['confirmed', 'basis', [['earnest', 'basis', true]], null]);
  assert.deepEqual(decided.get(gHeavy.record_id), ['rejected', 'negated', [['joke', 'basis', false], ['plain', 'basis', true]], 'negated']);
  const late = note({ record_id: gHeavy.record_id, version: 2 }, app); fails(await call(late), 'FORBIDDEN', late); // No new footing.
  // Confirmed, it is still the partner's guess, never your words: not footing for another guess.
  const viaGuess = note(gHotpot, gApp); fails(await call(viaGuess), 'FORBIDDEN', viaGuess);
  // The partner rewrites its guess: the old footing does not carry over by itself; the old note and version stay.
  const first = (await all(call)).find(x => x.record_id === gHotpot.record_id);
  const v2 = await revise(w, gHotpot, guess('你可能不喜欢火锅'));
  const rewritten = (await all(call))[0];
  assert.deepEqual([rewritten.record_id, rewritten.version, rewritten.from, rewritten.why_not], [gHotpot.record_id, v2.version, [], 'no_footing']);
  assert(rewritten.guessed_at === first.guessed_at && rewritten.updated_at > first.updated_at); // Guessed then, rewritten now.
  const old = note(gHotpot, noodles); fails(await call(old), 'VERSION_CONFLICT', old); // About the old wording.
  const now = { record_id: gHotpot.record_id, version: v2.version };
  await run(call, note(now, hotpot)); await run(call, note(now, noodles)); // The same words may be noted for the new wording.
  const after = (await all(call))[0];
  assert.deepEqual([after.from.map(f => f.record_id), after.why_not], [[hotpot.record_id, noodles.record_id], null]);
  assert.equal(await count(NOTES), 8); // Nothing removed: every note, old wording included, stays.
  assert.equal(await count(`${NOTES} WHERE guess_record_id=$1 AND guess_version=1`, [gHotpot.record_id]), 1);
  await cleanBindings();
});

test('DL03 newest first, paged without gaps; only guesses heard from something; only with the Grant; only words you can recall now', async () => {
  await grant('recall', 'dislike');
  const w = await writer(), { call } = await disliker();
  const meh = await save(w, words('这家外卖味道一般'));
  const ids = [];
  for (const g of ['你可能不喜欢这家外卖', '你可能不喜欢送餐慢', '你可能不喜欢油腻', '你可能不喜欢太甜', '你可能不喜欢排队']) {
    const s = await save(w, guess(g)); ids.push(s.record_id); await run(call, note(s, meh));
  }
  await save(w, guess('你可能不喜欢下雨天')); // Heard from nothing: not listed here.
  // Changed within the same millisecond (as can happen): still paged without gaps, by record_id within that moment.
  await admin().query('UPDATE pi16_core.revision_metadata SET updated_at=(SELECT max(updated_at) FROM pi16_core.revision_metadata WHERE record_id=ANY($1::uuid[])) WHERE record_id=ANY($1::uuid[])', [ids]);
  const full = await all(call);
  assert.deepEqual(full.map(x => x.record_id), [...ids].sort().reverse());
  assert.equal(new Set(full.map(x => x.updated_at)).size, 1);
  const pages = [], seen = [];
  for (let after = null, d; !d || d.next; after = d.next) {
    d = await run(call, list(2, after)); pages.push(d.guesses.length); seen.push(...d.guesses.map(x => x.record_id));
  }
  assert.deepEqual([pages, seen], [[2, 2, 1], full.map(x => x.record_id)]); // Same order, nothing missing, nothing twice.
  assert.equal((await run(call, list(5))).next, null); // Exactly full: no "more".
  assert.deepEqual((await run(call, list(4))).next, { updated_at: full[3].updated_at, record_id: full[3].record_id });
  // Only with the Grant: 'dislike' denied for the personal domain hides that guess, and those words as footing.
  const tired = await save(w, words('周末还要加班，好烦', { domain: 'personal' }));
  const gWeekend = await save(w, guess('你可能不喜欢周末加班', { domain: 'personal' }));
  await run(call, note(gWeekend, tired)); await run(call, note({ record_id: ids[0], version: 1 }, tired));
  const shown = async () => new Map((await all(call)).map(x => [x.record_id, x.from.map(f => f.record_id)]));
  assert.deepEqual([(await shown()).get(gWeekend.record_id), (await shown()).get(ids[0])], [[tired.record_id], [meh.record_id, tired.record_id]]);
  await admin().query("INSERT INTO pi14_core.grants SELECT owner_id,$1,actor_id,scope_id,'deny',state,ARRAY['dislike'],ARRAY['personal'],kinds,sensitivities,purpose,destination_id,valid_from,valid_until FROM pi14_core.grants WHERE grant_id=$2", [F.extra, F.grantA]);
  const denied = await shown();
  assert.deepEqual([denied.has(gWeekend.record_id), denied.get(ids[0]), denied.size], [false, [meh.record_id], 5]);
  const unheard = note({ record_id: ids[1], version: 1 }, tired); fails(await call(unheard), 'FORBIDDEN', unheard);
  await admin().query("UPDATE pi14_core.grants SET actions=ARRAY['read'] WHERE grant_id=$1", [F.extra]); // A guess you may not read.
  assert.deepEqual([(await shown()).has(gWeekend.record_id), (await shown()).size], [false, 5]);
  await admin().query('DELETE FROM pi14_core.grants WHERE grant_id=$1', [F.extra]);
  assert.equal((await shown()).size, 6);
  // Words you cannot recall now are not shown as footing: the guess stays listed, with no footing.
  await revoke('recall');
  const forgot = await all(call);
  assert.deepEqual([forgot.length, forgot.every(x => x.from.length === 0 && x.why_not === 'no_footing')], [6, true]);
  await grant('recall'); await revoke('dislike');
  assert.deepEqual(await all(call), []);
  const r = note({ record_id: ids[1], version: 1 }, tired); fails(await call(r), 'NOT_FOUND', r);
  await cleanBindings();
});

test('DL04 the same note arriving twice at once is stored once; the same words twice once; never silently replaced; at most 20 per guess', async () => {
  await grant('recall', 'dislike');
  const w = await writer(), a = await disliker(), b = await disliker();
  const meh = await save(w, words('这家外卖味道一般')), g = await save(w, guess('你可能不喜欢这家外卖'));
  const id = randomUUID(), r1 = note(g, meh, { id }), r2 = note(g, meh, { id });
  const [x, y] = await Promise.all([a.call(r1), b.call(r2)]);
  assert.deepEqual([ok(r1, x).created, ok(r2, y).created].sort(), [false, true]);
  const worse = await save(w, words('又是这家，真难吃')), r3 = note(g, worse), r4 = note(g, worse);
  const both = await Promise.all([a.call(r3), b.call(r4)]);
  assert.deepEqual(both.map(z => z.status).sort(), ['error', 'ok']);
  const lost = both.findIndex(z => z.status === 'error');
  fails(both[lost], 'VERSION_CONFLICT', [r3, r4][lost]);
  assert.equal(await count(NOTES), 2);
  for (let i = 0; i < 18; i++) await run(a.call, note(g, await save(w, words('这家又一般，第' + i + '次'))));
  const extra = await save(w, words('这家我真的不点了')), full = note(g, extra);
  fails(await a.call(full), 'VERSION_CONFLICT', full); // Storage bound, not a judgement.
  assert.deepEqual([await count(NOTES), (await all(a.call))[0].from.length], [20, 20]);
  await cleanBindings();
});

test('DL05 backend: disabled by default, strict before sending, never reports a forged reply as success', async () => {
  await grant('recall', 'dislike', 'tone');
  let sends = 0;
  const off = await createDislikeRpcBackend({ origin, identity, credentials, fetchImpl: async () => { sends++; throw new Error('no'); } });
  const w = await writer(), { call, transport } = await disliker(), { mark } = await marker();
  const meh = await save(w, words('这家外卖味道一般')), hotpot = await save(w, words('这家火锅难吃死了')), haha = await save(w, words('哈哈开玩笑的'));
  await mark(hotpot, 'joke', haha);
  const gFood = await save(w, guess('你可能不喜欢重口味')), gHotpot = await save(w, guess('你可能不喜欢这家火锅'));
  const made = await run(call, note(gFood, meh));
  await run(call, note(gFood, hotpot)); await run(call, note(gHotpot, hotpot));
  const r0 = list(); fails(await off.dispatch(Buffer.from(JSON.stringify(r0)), 'Bearer ' + await token()), 'UNAVAILABLE', r0);
  const nb = { note_id: randomUUID(), guess_record_id: gFood.record_id, version: 1, from_record_id: meh.record_id };
  const cur = { updated_at: '2026-06-12T22:30:00.000Z', record_id: gFood.record_id };
  const sentBefore = transport.traces.length;
  for (const bad of [dl('dislike.note', { ...nb, from_record_id: gFood.record_id }), dl('dislike.note', { ...nb, version: 0 }),
    dl('dislike.note', { ...nb, version: '1' }), dl('dislike.note', { ...nb, from_record_id: null }), dl('dislike.note', { ...nb, remind: true }),
    dl('dislike.note', { note_id: nb.note_id, guess_record_id: nb.guess_record_id, version: 1 }), dl('dislike.note', { ...nb, from_record_ids: [meh.record_id] }),
    dl('dislike.list', { limit: 0, after: null }), dl('dislike.list', { limit: 51, after: null }), dl('dislike.list', { limit: 2 }),
    dl('dislike.list', { limit: 2, after: { ...cur, updated_at: '2026-02-30T00:00:00.000Z' } }), dl('dislike.list', { limit: 2, after: null, confirm_by: at }),
    dl('dislike.confirm', { record_id: gFood.record_id }), { ...r0, version: 'prefer-local.0' }, { ...r0, version: 'dislike-local.1' }]) {
    fails(await call(bad), 'INVALID_REQUEST', null);
  }
  assert.deepEqual([sends, transport.traces.length], [0, sentBefore]); // Refused before anything is sent.
  const sent = transport.traces.length;
  const real = await all(call);
  assert.deepEqual(real.map(x => [x.record_id, x.why_not]), [[gHotpot.record_id, 'no_footing'], [gFood.record_id, null]]);
  const forge = change => disliker({ fetchImpl: t => async (url, init) => {
    const reply = await t.fetch(url, init), b = change(JSON.parse(await reply.text())), text = JSON.stringify(b), headers = new Headers(reply.headers);
    headers.set('content-length', String(Buffer.byteLength(text)));
    const forged = new Response(text, { status: 200, headers }); Object.defineProperty(forged, 'url', { value: url }); return forged;
  } });
  const each = f => b => ({ ...b, data: { ...b.data, guesses: b.data.guesses.map(f) } });
  const food = x => x.record_id === gFood.record_id, joke = f => f.record_id === hotpot.record_id;
  const fromOf = f => each(x => (food(x) ? { ...x, from: f(x.from) } : x));
  for (const [change, req] of [
    [each(x => (food(x) ? x : { ...x, why_not: null })), () => list()], // A guess with no footing passed off as standing.
    [fromOf(fs => fs.map(f => (joke(f) ? { ...f, holds: true } : f))), () => list()], // A joke passed off as a real complaint.
    [fromOf(fs => fs.map(f => (joke(f) ? { ...f, tone: 'plain' } : f))), () => list()],
    [each(x => (food(x) ? { ...x, why_not: 'no_footing' } : x)), () => list()],
    [each(x => (food(x) ? { ...x, review: 'rejected' } : x)), () => list()], // Rejected yet still a basis.
    [each(x => (food(x) ? { ...x, review: 'maybe' } : x)), () => list()], [each(x => ({ ...x, remind: true })), () => list()],
    [fromOf(fs => [...fs].reverse()), () => list()], [fromOf(fs => [fs[0], fs[0]]), () => list()], // Order; each word once.
    [fromOf(fs => [...fs, { record_id: gFood.record_id, said_at: '2099-01-01T00:00:00.000Z', standing: 'basis', tone: 'plain', holds: true }]), () => list()], // Its own footing.
    [fromOf(fs => fs.map((f, i) => (i === fs.length - 1 ? { ...f, said_at: '2099-02-30T00:00:00.000Z' } : f))), () => list()], // No such day.
    [each(x => ({ ...x, guessed_at: '2099-01-01T00:00:00.000Z' })), () => list()],
    [b => ({ ...b, data: { ...b.data, guesses: [...b.data.guesses].reverse() } }), () => list()],
    [b => ({ ...b, data: { ...b.data, next: { updated_at: real[1].updated_at, record_id: real[1].record_id } } }), () => list()], // "More" on a short page.
    [b => ({ ...b, data: { guesses: real, next: null } }), () => list(1)], // More than asked for.
    [b => ({ ...b, data: { ...b.data, next: { updated_at: b.data.next.updated_at, record_id: randomUUID() } } }), () => list(1)],
    [b => ({ ...b, data: { ...b.data, guesses: [real[0]] } }), () => list(1, { updated_at: real[0].updated_at, record_id: real[0].record_id })],
    [b => ({ ...b, data: { ...b.data, note: { ...b.data.note, note_id: randomUUID() } } }), () => note(gFood, meh, { id: made.note.note_id })],
    [b => ({ ...b, data: { ...b.data, note: { ...b.data.note, guess_version: 2 } } }), () => note(gFood, meh, { id: made.note.note_id })],
    [b => ({ ...b, data: { ...b.data, note: { ...b.data.note, from_record_id: hotpot.record_id } } }), () => note(gFood, meh, { id: made.note.note_id })],
    [b => ({ ...b, data: { ...b.data, note: { ...b.data.note, holds: true } } }), () => note(gFood, meh, { id: made.note.note_id })],
    [b => ({ ...b, request_id: randomUUID() }), () => list()]]) {
    const r = req(); fails(await (await forge(change)).call(r), 'INTEGRITY_ERROR', r);
  }
  // The database checks the shape itself, not trusting the device (a replay straight to the database).
  const base = structuredClone(transport.traces[sent].args); // A genuine call; every replay below starts from it.
  const direct = async (operation, b, profile, version = DISLIKE_VERSION) => {
    const forged = structuredClone(base);
    forged.p_request = { ...forged.p_request, version, request_id: randomUUID(), operation, body: b };
    if (profile) forged.p_profile = profile;
    return JSON.parse(await (await transport.fetch(origin + RPC_DISLIKE_PROFILE.path, { method: 'POST', redirect: 'error',
      headers: { 'content-profile': RPC_DISLIKE_PROFILE.schema, authorization: 'Bearer ' + gatewayToken, apikey: apiKey },
      body: JSON.stringify(forged) })).text());
  };
  assert.equal((await direct('dislike.list', { limit: 1, after: cur })).status, 'ok'); // The direct path itself works...
  assert.equal((await direct('dislike.note', { ...nb, note_id: made.note.note_id })).status, 'ok');
  const invalid = { version: DISLIKE_VERSION, request_id: null, operation: null, status: 'error', error: { code: 'INVALID_REQUEST', retryable: false } };
  for (const [op, b] of [['dislike.note', { ...nb, version: 0 }], ['dislike.note', { ...nb, version: '1' }], ['dislike.note', { ...nb, version: 1.5 }],
    ['dislike.note', { ...nb, from_record_id: 'x' }], ['dislike.note', { ...nb, guess_record_id: null }], ['dislike.note', { ...nb, note_id: 7 }],
    ['dislike.note', { ...nb, remind: true }], ['dislike.note', { note_id: nb.note_id, guess_record_id: nb.guess_record_id, version: 1 }],
    ['dislike.list', { limit: 0, after: null }], ['dislike.list', { limit: 51, after: null }], ['dislike.list', { limit: '2', after: null }],
    ['dislike.list', { limit: 2 }], ['dislike.list', { limit: 2, after: null, extra: 1 }],
    ['dislike.list', { limit: 2, after: { ...cur, updated_at: '2026-02-30T00:00:00.000Z' } }], ['dislike.list', { limit: 2, after: { ...cur, updated_at: '2026-06-12T22:30:00Z' } }],
    ['dislike.list', { limit: 2, after: { ...cur, extra: 1 } }], ['dislike.list', { limit: 2, after: { ...cur, record_id: 'x' } }],
    ['dislike.confirm', { limit: 2, after: null }]]) {
    assert.deepEqual(await direct(op, b), invalid, op + JSON.stringify(b)); // ...but not these.
  }
  // A guess cannot be its own footing: it is not your words.
  const self = await direct('dislike.note', { ...nb, note_id: randomUUID(), from_record_id: gFood.record_id });
  assert.equal(self.error.code, 'NOT_FOUND');
  assert.deepEqual(await direct('dislike.list', { limit: 2, after: null }, 'supabase-https-rpc-prefer.local-0-candidate'), invalid);
  assert.deepEqual(await direct('dislike.list', { limit: 2, after: null }, null, 'dislike-local.1'), invalid);
  await admin().query("UPDATE pi15_control.sessions SET state='revoked' WHERE issuer=$1 AND session_id=$2", [issuer, S.sessionA]);
  const revoked = list(); fails(await call(revoked), 'UNAUTHENTICATED', revoked);
  await cleanBindings();
});

test('DL06 boundary: notes are only ever added (never changed or deleted); no "remind" column; nobody by default; internals unreachable', async () => {
  const q = async (sql, params) => (await admin().query(sql, params)).rows[0].v;
  const tables = (await admin().query(`SELECT schemaname||'.'||tablename AS t FROM pg_tables
    WHERE schemaname IN ('pi14_core','pi16_core','pi14_fixture','pi15_control','pi1_memory_rpc_control_v1') ORDER BY 1`)).rows.map(r => r.t);
  assert(tables.includes(NOTES) && tables.length > 20);
  for (const t of tables) {
    for (const priv of ['INSERT', 'UPDATE', 'DELETE', 'TRUNCATE']) {
      const want = t === NOTES && priv === 'INSERT';
      assert.equal(await q('SELECT has_table_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_disliker_v1', t, priv]), want, t + priv);
    }
  }
  assert.equal(await q("SELECT count(*)::integer AS v FROM pg_class c JOIN pg_roles r ON r.oid=c.relowner WHERE r.rolname='pi1_memory_rpc_disliker_v1' AND c.relkind IN ('r','p','v','m')"), 0);
  for (const role of ['pi1_memory_rpc_gateway_v1', 'pi1_memory_rpc_toner_v1', 'pi1_memory_rpc_writer_v1']) {
    for (const priv of ['SELECT', 'INSERT', 'UPDATE', 'DELETE']) {
      assert.equal(await q('SELECT has_table_privilege($1,$2,$3) AS v', [role, NOTES, priv]), false, role + priv);
    }
  }
  const columns = await q(`SELECT array_agg(column_name::text ORDER BY column_name) AS v FROM information_schema.columns
    WHERE table_schema='pi1_memory_rpc_control_v1' AND table_name='dislike_notes'`);
  assert.deepEqual(columns, ['from_record_id', 'guess_record_id', 'guess_version', 'made_at', 'made_by_client', 'note_id', 'owner_id']);
  // Nothing about a memory is ever deleted: plain foreign keys (no cascade, no set-null) and no triggers.
  assert.deepEqual(await q(`SELECT array_agg(confdeltype::text ORDER BY conname) AS v FROM pg_constraint
    WHERE conrelid='${NOTES}'::regclass AND contype='f'`), ['a', 'a', 'a', 'a']);
  assert.equal(await q(`SELECT count(*)::integer AS v FROM pg_trigger WHERE tgrelid='${NOTES}'::regclass AND NOT tgisinternal`), 0);
  const internals = ['pi1_memory_rpc_private_v1.apply_dislike(jsonb)', 'pi1_memory_rpc_private_v1.may_dislike(uuid,uuid)',
    'pi1_memory_rpc_private_v1.dislike_guess(uuid,uuid)', 'pi1_memory_rpc_private_v1.dislike_same_guess(uuid,uuid,integer)',
    'pi1_memory_rpc_private_v1.dislike_from(uuid,uuid)', `pi1_memory_rpc_private_v1.dislike_note_document(${NOTES})`,
    'pi1_memory_rpc_private_v1.valid_dislike_request(jsonb)'];
  for (const fn of internals) {
    for (const role of ['pi1_memory_rpc_gateway_v1', 'public']) {
      assert.equal(await q('SELECT has_function_privilege($1,$2,$3) AS v', [role, fn, 'EXECUTE']), false, role + fn);
    }
  }
  for (const fn of ['pi1_memory_rpc_v1.dislike_dispatch(text,jsonb,jsonb)', 'pi1_memory_rpc_private_v1.run_dislike(text,jsonb,jsonb)']) {
    assert.equal(await q('SELECT has_function_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_gateway_v1', fn, 'EXECUTE']), true, fn);
    assert.equal(await q('SELECT has_function_privilege($1,$2,$3) AS v', ['public', fn, 'EXECUTE']), false, fn);
  }
  assert.equal(await q("SELECT count(*)::integer AS v FROM pi14_core.grants WHERE 'dislike'=ANY(actions)"), 0);
  assert.deepEqual([...RPC_DISLIKE_PROFILE.operations], ['dislike.note', 'dislike.list']);
});

test('DL07 "没有啊，我挺喜欢重口味的" said in chat to a guess still waiting: negated, still listed, no new footing, even reworded; your later confirmation lifts it', async () => {
  await grant('recall', 'dislike', 'review', 'correct'); await enrollReview();
  const w = await writer(), { call } = await disliker(), m = await marker();
  const salty = await save(w, words('这家菜太咸了'));
  const g = await save(w, guess('你可能不喜欢重口味')); await run(call, note(g, salty));
  const no = await save(w, words('没有啊，我挺喜欢重口味的'));
  await m.negate(g, no); // "不是" in chat, recorded as your words: not a review.
  const seen = async () => (await all(call)).find(x => x.record_id === g.record_id);
  const a = await seen();
  assert.deepEqual([a.review, a.standing, a.why_not, a.from.map(f => f.record_id)], ['pending', 'negated', 'negated', [salty.record_id]]);
  const spicy = await save(w, words('这家也好咸'));
  const more = note(g, spicy); fails(await call(more), 'FORBIDDEN', more); // You said no: no new footing for it.
  // Reworded while it waits: still your "不是", still no new footing.
  const v2 = await revise(w, g, guess('你可能不太喜欢太咸的'));
  const b = await seen();
  assert.deepEqual([b.version, b.review, b.standing, b.why_not], [v2.version, 'pending', 'negated', 'negated']);
  const again = note({ record_id: g.record_id, version: v2.version }, spicy); fails(await call(again), 'FORBIDDEN', again);
  assert.equal(await count(NOTES), 1);
  // You confirm it yourself in review afterwards: your later decision. A basis again, and footing may be added.
  const c = await review(w, g.record_id, v2.version, 'confirm');
  const d = await seen();
  assert.deepEqual([d.review, d.standing], ['confirmed', 'basis']);
  await run(call, note({ record_id: g.record_id, version: c.version }, spicy));
  await cleanBindings();
});

test('DL08 the same guess said differently ("你可能不爱吃咸的") after your "不是": once linked it is negated, still listed, and gets no new footing', async () => {
  await grant('recall', 'dislike', 'review', 'correct'); await enrollReview();
  const w = await writer(), { call } = await disliker(), m = await marker(), correct = await side(createCorrectionRpcBackend, correctionBridge);
  const salty = await save(w, words('这家菜太咸了'));
  const g = await save(w, guess('你可能不喜欢重口味')); await run(call, note(g, salty));
  await m.negate(g, await save(w, words('没有啊，我挺喜欢重口味的')));
  const g2 = await save(w, guess('你可能不爱吃咸的')); await run(call, note(g2, salty)); // Heard again, said differently.
  const seen = async () => (await all(call)).find(x => x.record_id === g2.record_id);
  assert.deepEqual([(await seen()).standing, (await seen()).why_not], ['basis', null]);
  const linked = await correct({ version: CORRECTION_VERSION, request_id: randomUUID(), operation: 'correction.same', context: structuredClone(requestContextA),
    body: { link_id: randomUUID(), record_id: g2.record_id, version: g2.version, same_as_record_id: g.record_id } });
  assert.equal(linked.status, 'ok', JSON.stringify(linked));
  const a = await seen();
  assert.deepEqual([a.review, a.standing, a.why_not, a.from.map(f => f.record_id)], ['pending', 'negated', 'negated', [salty.record_id]]);
  const more = note(g2, await save(w, words('这家也好咸'))); fails(await call(more), 'FORBIDDEN', more);
  // Proposed again word for word: recognised by itself, no link needed -- it gets no footing at all.
  const g3 = await save(w, guess('你可能不喜欢重口味')), n3 = note(g3, salty); fails(await call(n3), 'FORBIDDEN', n3);
  await cleanBindings();
});
