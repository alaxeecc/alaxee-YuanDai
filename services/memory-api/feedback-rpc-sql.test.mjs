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
import { installFeedback, feedbackBridge } from './feedback-sql-fixtures.mjs';
import { requestContextA } from '../../contracts/identity/read-api-fixtures.mjs';
import { createWriteFingerprinter } from '../../contracts/memory-api/idempotency/fingerprint.mjs';
import { createMemoryApiClient } from '../../clients/memory-api/client.mjs';
import { createWriteRpcBackend } from './write-rpc-backend.mjs';
import { createCorrectionRpcBackend } from './correction-rpc-backend.mjs';
import { CORRECTION_VERSION } from './correction-request.mjs';
import { createToneRpcBackend } from './tone-rpc-backend.mjs';
import { TONE_VERSION } from './tone-request.mjs';
import { createMomentRpcBackend } from './moment-rpc-backend.mjs';
import { MOMENT_VERSION } from './moment-request.mjs';
import { createFeedbackRpcBackend, RPC_FEEDBACK_PROFILE } from './feedback-rpc-backend.mjs';
import { validateFeedbackExchange, FEEDBACK_VERSION } from './feedback-request.mjs';
import { createReadRpcHttpServer } from './rpc-http-host.mjs';
import { bridge as clientBridge } from './http-client-bridge-fixture.mjs';

// "我又胖了，都怪你提醒我吃饭", said half-jokingly: it knows you are joking and does not take it as a complaint (no earnest
// apology, no quietly giving up reminding you). feedback.list is ONE trusted answer to "of what you said back, what
// counts as feedback to act on?"; how to answer a joke is the model's judgement. A read: nothing stored, changed, hidden.
// Feedback backend (actual SDK, ES256) -> TEST-ONLY SDK/PG bridge -> fresh PostgreSQL 17 over its own Unix socket.
const test = (name, fn) => nodeTest(name, { timeout: 60000 }, fn);
const authority = 'memory.synthetic.invalid', serviceOrigin = 'https://' + authority;
const key = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign', 'verify']);
const publicKey = { ...await crypto.subtle.exportKey('jwk', key.publicKey), kid: 'feedback-rpc-sql', alg: 'ES256', use: 'sig' };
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
async function feedbacker({ fetchImpl } = {}) {
  const transport = feedbackBridge(db);
  const backend = await createFeedbackRpcBackend({ origin, enabled: true, fetchImpl: fetchImpl ? fetchImpl(transport) : transport.fetch, identity, credentials });
  return { backend, transport, call: async r => backend.dispatch(Buffer.from(JSON.stringify(r)), 'Bearer ' + await token()) };
}
const side = async (create, bridge) => {
  const transport = bridge(db), backend = await create({ origin, enabled: true, fetchImpl: transport.fetch, identity, credentials });
  return async r => backend.dispatch(Buffer.from(JSON.stringify(r)), 'Bearer ' + await token());
};
const at = '2026-06-12T22:30:00.000Z';
const words = (w, changes = {}) => ({ domain: 'engineering', kind: 'fact', title: '你说过：' + w, payload: { words: w },
  scope: structuredClone(requestContextA.scope), source_refs: [], claimed_basis: 'user_stated', observed_at: at,
  valid_from: null, valid_until: null, ...changes });
let keyN = 0;
const wreq = (operation, body) => ({ api_version: '0.1', request_id: randomUUID(), operation, context: structuredClone(requestContextA),
  body, idempotency_key: 'synthetic-feedback-key-' + String(++keyN).padStart(4, '0') });
async function save(w, record) {
  const reply = await w.dispatch(wreq('knowledge.propose', { record }), { accessToken: await token() });
  assert.equal(reply.status, 'ok', JSON.stringify(reply)); return { ...reply.data, record };
}
async function revise(w, m, record) {
  const reply = await w.dispatch(wreq('knowledge.revise', { record_id: m.record_id, expected_version: m.version, record, reason_code: 'new_information' }), { accessToken: await token() });
  assert.equal(reply.status, 'ok', JSON.stringify(reply)); return reply.data;
}
async function review(w, id, version, decision) {
  const reply = await w.dispatch(wreq('knowledge.review', { record_id: id, expected_version: version, decision }), { accessToken: await token() });
  assert.equal(reply.status, 'ok', JSON.stringify(reply)); return reply.data;
}
const env = v => (operation, body) => ({ version: v, request_id: randomUUID(), operation, context: structuredClone(requestContextA), body });
const fb = env(FEEDBACK_VERSION), mr = env(MOMENT_VERSION);
const list = (kind = null, limit = 50, after = null) => fb('feedback.list', { kind, limit, after });
function deepFrozen(value) {
  return value === null || typeof value !== 'object' || (Object.isFrozen(value) && Object.values(value).every(deepFrozen));
}
function ok(r, reply) {
  assert.equal(reply.status, 'ok', JSON.stringify(reply)); assert(validateFeedbackExchange(r, reply)); assert(deepFrozen(reply));
  assert.equal(reply.request_id, r.request_id); return reply.data;
}
const run = async (call, r) => ok(r, await call(r));
const all = async (call, kind = null) => (await run(call, list(kind))).replies;
function fails(reply, code, r) {
  assert.deepEqual(reply, { version: FEEDBACK_VERSION, request_id: r?.request_id ?? null, operation: r?.operation ?? null,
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
// The partner's side of life: what it did (moment.record), how you replied (moment.react), how you meant it (tone.mark),
// and what you later took back (correction.record).
async function life() {
  const moment = await side(createMomentRpcBackend, momentBridge), tone = await side(createToneRpcBackend, toneBridge);
  const corrector = await side(createCorrectionRpcBackend, correctionBridge);
  const must = async (call, r) => { const reply = await call(r); assert.equal(reply.status, 'ok', JSON.stringify(reply)); return reply.data; };
  return {
    did: async (about, kind, text) => (await must(moment, mr('moment.record', { moment_id: randomUUID(), kind, text, about_record_ids: about.map(m => m.record_id) }))).moment.moment_id,
    replied: (mid, m) => must(moment, mr('moment.react', { moment_id: mid, reaction: { type: 'words', record_id: m.record_id } })),
    silent: mid => must(moment, mr('moment.react', { moment_id: mid, reaction: { type: 'no_reply' } })),
    meant: (m, t, by) => must(tone, env(TONE_VERSION)('tone.mark', { tone_id: randomUUID(), about_record_id: m.record_id, version: m.version, tone: t, said_record_id: by ? by.record_id : null })),
    tookBack: (m, by) => must(corrector, { version: CORRECTION_VERSION, request_id: randomUUID(), operation: 'correction.record', context: structuredClone(requestContextA),
      body: { correction_id: randomUUID(), about_record_id: m.record_id, version: m.version, said_record_id: by.record_id } }),
  };
}
before(async () => {
  db = await start();
  await installWrite(db); await installRecall(db); await installTension(db); await installMoment(db); await installMeaning(db);
  await installTimely(db); await installCorrection(db); await installTone(db); await installFeedback(db);
  console.log('FEEDBACK_RPC_SQL_META ' + JSON.stringify({ engine: db.cluster.engine, ...db.cluster.settings, surface: FEEDBACK_VERSION,
    transport: 'feedback backend/SDK + in-process SDK/PG bridge + fresh PG Unix socket; memories via official client',
    operations: RPC_FEEDBACK_PROFILE.operations, postgrest_running: false, http_listener: false, cloud_run: false }));
});
beforeEach(async () => { await reset(db); await setWritePolicy(db); });
after(async () => { if (db) await db.close(); assert.equal(networkDenials(), 0); console.log('FEEDBACK_RPC_SQL_NETWORK_DENIALS 0'); });

test('FB01 "我又胖了，都怪你提醒我吃饭" as a joke is not feedback to act on; "别再提醒我吃饭了" is; a doubt never outweighs "我是认真的"; listing changes nothing', async () => {
  await grant('recall', 'moment', 'tone', 'correct', 'feedback');
  const w = await writer(), { call } = await feedbacker(), { did, replied, silent, meant, tookBack } = await life();
  const stomach = await save(w, words('我胃不好，要按时吃饭'));
  const lunch = await did([stomach], 'reminder', '该吃午饭啦');
  const fat = await save(w, words('我又胖了，都怪你提醒我吃饭')), haha = await save(w, words('哈哈开玩笑的'));
  const stop = await save(w, words('别再提醒我吃饭了'));
  const full = await save(w, words('这次真的吃不下'));
  const really = await save(w, words('我真的不想被提醒了')), serious = await save(w, words('我是认真的'));
  const annoyed = await save(w, words('提醒得好烦')), notReally = await save(w, words('其实那次没烦'));
  const less = await save(w, words('下次少提醒点')), fine = await save(w, words('其实提醒挺好'));
  for (const m of [fat, stop, full, really, annoyed, less]) await replied(lunch, m);
  await meant(fat, 'joke', haha); await meant(full, 'maybe_joke', null);
  await meant(really, 'maybe_joke', null); await meant(really, 'earnest', serious); // Your word outweighs its sense.
  await tookBack(annoyed, notReally);
  await meant(less, 'maybe_joke', null); await tookBack(less, fine); // Taken back: that comes first.
  const dinner = await did([stomach], 'reminder', '该吃晚饭啦'); await silent(dinner); // No reply: a fact, not your words.
  const takeout = await did([stomach], 'suggestion', '要不要点碗粥？');
  const porridge = await save(w, words('好啊')); await replied(takeout, porridge);
  const before = { epochs: await epochs(), revisions: await count('pi14_core.revisions'), reactions: await count('pi1_memory_rpc_control_v1.moment_reactions') };
  const reminders = await all(call, 'reminder');
  assert.deepEqual(new Map(reminders.map(p => [p.record_id, [p.moment_id, p.kind, p.text, p.standing, p.tone, p.counts, p.why_not]])), new Map([
    [fat.record_id, [lunch, 'reminder', '该吃午饭啦', 'basis', 'joke', false, 'joke']],
    [stop.record_id, [lunch, 'reminder', '该吃午饭啦', 'basis', 'plain', true, null]],
    [full.record_id, [lunch, 'reminder', '该吃午饭啦', 'basis', 'maybe_joke', false, 'maybe_joke']],
    [really.record_id, [lunch, 'reminder', '该吃午饭啦', 'basis', 'earnest', true, null]],
    [annoyed.record_id, [lunch, 'reminder', '该吃午饭啦', 'negated', 'plain', false, 'negated']],
    [less.record_id, [lunch, 'reminder', '该吃午饭啦', 'negated', 'maybe_joke', false, 'negated']]]));
  assert.deepEqual(reminders.map(p => p.record_id), [less, annoyed, really, full, stop, fat].map(m => m.record_id)); // Newest reply first.
  const when = (await admin().query("SELECT to_char(recorded_at AT TIME ZONE 'UTC','YYYY-MM-DD\"T\"HH24:MI:SS.MS\"Z\"') AS t FROM pi1_memory_rpc_control_v1.moments WHERE moment_id=$1", [lunch])).rows[0].t;
  assert.deepEqual([...new Set(reminders.map(p => p.recorded_at))], [when]); // When it reminded you, not when you replied.
  assert(reminders.every(p => p.noted_at > when));
  const everything = await all(call);
  assert.deepEqual([everything.length, everything[0].record_id, everything[0].kind, everything[0].counts], [7, porridge.record_id, 'suggestion', true]);
  assert(!everything.some(p => p.moment_id === dinner)); // "No reply" stays a fact in moment.list, not listed as words.
  assert.deepEqual({ epochs: await epochs(), revisions: await count('pi14_core.revisions'),
    reactions: await count('pi1_memory_rpc_control_v1.moment_reactions') }, before); // A read.
  await cleanBindings();
});

test('FB02 only what moment.list would show, only replies you can recall now, and only with the Grant', async () => {
  await grant('recall', 'moment', 'feedback', 'review', 'revise'); await enrollReview();
  const w = await writer(), { call } = await feedbacker(), { did, replied } = await life();
  const stomach = await save(w, words('我胃不好，要按时吃饭'));
  const lunch = await did([stomach], 'reminder', '该吃午饭啦');
  const stop = await save(w, words('别再提醒我吃饭了')), notMine = await save(w, words('这句不是我说的'));
  const tired = await save(w, words('周末别提醒我，想睡懒觉', { domain: 'personal' }));
  for (const m of [stop, notMine, tired]) await replied(lunch, m);
  // Another Owner's life, even under the SAME moment id, is never yours.
  await admin().query("INSERT INTO pi1_memory_rpc_control_v1.moments VALUES ($1,$2,'joke','别人的玩笑',$3,$4,clock_timestamp()),($1,$5,'joke','别人的玩笑',$3,$4,clock_timestamp())", [F.ownerB, lunch, F.actorB, clients.b, F.id(9950)]);
  for (const mid of [lunch, F.id(9950)]) {
    await admin().query('INSERT INTO pi1_memory_rpc_control_v1.moment_about VALUES ($1,$2,$3)', [F.ownerB, mid, F.itemB]);
    await admin().query("INSERT INTO pi1_memory_rpc_control_v1.moment_reactions (owner_id,moment_id,type,record_id,noted_at) VALUES ($1,$2,'words',$3,clock_timestamp()+interval '1 hour')", [F.ownerB, mid, F.itemB]);
  }
  assert(!(await all(call)).some(p => p.record_id === F.itemB || p.kind === 'joke' || p.text === '别人的玩笑'));
  const ids = async () => (await all(call)).map(p => p.record_id).sort();
  assert.deepEqual(await ids(), [stop, notMine, tired].map(m => m.record_id).sort());
  await review(w, notMine.record_id, 1, 'reject'); // "这句不是我说的": a rejected reply is not used.
  assert.deepEqual(await ids(), [stop, tired].map(m => m.record_id).sort());
  await admin().query("INSERT INTO pi14_core.grants SELECT owner_id,$1,actor_id,scope_id,'deny',state,ARRAY['feedback'],ARRAY['personal'],kinds,sensitivities,purpose,destination_id,valid_from,valid_until FROM pi14_core.grants WHERE grant_id=$2", [F.extra, F.grantA]);
  assert.deepEqual(await ids(), [stop.record_id]);
  await admin().query('DELETE FROM pi14_core.grants WHERE grant_id=$1', [F.extra]);
  // A personal memory behind the moment that 'moment' may not see hides the whole moment, as moment.list does.
  const weekend = await save(w, words('周末作息乱', { domain: 'personal' }));
  const both = await did([stomach, weekend], 'reminder', '周末也要吃早饭哦');
  const ok2 = await save(w, words('好，周末也吃')); await replied(both, ok2); // Words said after the moment.
  assert.equal((await all(call)).filter(p => p.moment_id === both).length, 1);
  await admin().query("INSERT INTO pi14_core.grants SELECT owner_id,$1,actor_id,scope_id,'deny',state,ARRAY['moment'],ARRAY['personal'],kinds,sensitivities,purpose,destination_id,valid_from,valid_until FROM pi14_core.grants WHERE grant_id=$2", [F.extra, F.grantA]);
  assert.deepEqual([(await all(call)).some(p => p.moment_id === both), await ids()], [false, [stop, tired].map(m => m.record_id).sort()]);
  await admin().query('DELETE FROM pi14_core.grants WHERE grant_id=$1', [F.extra]);
  const v = await revise(w, tired, { ...tired.record, claimed_basis: 'inferred' }); // Now only its guess, not your words.
  assert.deepEqual([v.version, await ids()], [2, [stop, ok2].map(m => m.record_id).sort()]);
  await review(w, tired.record_id, 2, 'confirm'); // Even once you agree with the guess, it is still not your words.
  assert.deepEqual(await ids(), [stop, ok2].map(m => m.record_id).sort());
  await revoke('recall'); // Your replies are still candidates: without 'recall' you cannot recall them, so none are listed.
  assert.deepEqual(await all(call), []);
  await grant('recall'); await revoke('feedback');
  assert.deepEqual(await all(call), []);
  await cleanBindings();
});

test('FB03 newest first, paged without gaps or repeats, even within the same millisecond and across moments', async () => {
  await grant('recall', 'moment', 'feedback');
  const w = await writer(), { call } = await feedbacker(), { did, replied } = await life();
  const stomach = await save(w, words('我胃不好，要按时吃饭'));
  const lunch = await did([stomach], 'reminder', '该吃午饭啦'), dinner = await did([stomach], 'reminder', '该吃晚饭啦');
  const said = [];
  for (const t of ['知道啦', '马上吃', '在吃了']) said.push(await save(w, words(t)));
  for (const mid of [lunch, dinner]) for (const m of said) await replied(mid, m);
  await admin().query('UPDATE pi1_memory_rpc_control_v1.moment_reactions SET noted_at=(SELECT max(noted_at) FROM pi1_memory_rpc_control_v1.moment_reactions)');
  const full = await all(call);
  const order = [lunch, dinner].sort().reverse().flatMap(mid => said.map(m => m.record_id).sort().reverse().map(rid => mid + rid));
  assert.deepEqual([full.map(p => p.moment_id + p.record_id), new Set(full.map(p => p.noted_at)).size], [order, 1]);
  for (const size of [2, 4]) {
    const pages = [], seen = [];
    for (let after = null, d; !d || d.next; after = d.next) {
      d = await run(call, list(null, size, after)); pages.push(d.replies.length); seen.push(...d.replies.map(p => p.moment_id + p.record_id));
    }
    assert.deepEqual([pages, seen], [size === 2 ? [2, 2, 2] : [4, 2], order]); // Same order, nothing missing, nothing twice.
  }
  assert.equal((await run(call, list(null, 6))).next, null); // Exactly full: no "more".
  assert.deepEqual((await run(call, list(null, 3))).next, { noted_at: full[2].noted_at, moment_id: full[2].moment_id, record_id: full[2].record_id });
  assert.deepEqual(await all(call, 'joke'), []);
  await cleanBindings();
});

test('FB04 backend: disabled by default, strict before sending, never reports a forged reply as success', async () => {
  await grant('recall', 'moment', 'tone', 'feedback');
  let sends = 0;
  const off = await createFeedbackRpcBackend({ origin, identity, credentials, fetchImpl: async () => { sends++; throw new Error('no'); } });
  const w = await writer(), { call, transport } = await feedbacker(), { did, replied, meant } = await life();
  const stomach = await save(w, words('我胃不好，要按时吃饭'));
  const lunch = await did([stomach], 'reminder', '该吃午饭啦'), porridge = await did([stomach], 'suggestion', '要不要点碗粥？');
  const fat = await save(w, words('我又胖了，都怪你提醒我吃饭')), haha = await save(w, words('哈哈开玩笑的'));
  const stop = await save(w, words('别再提醒我吃饭了')), yes = await save(w, words('好啊'));
  await replied(lunch, fat); await replied(lunch, stop); await replied(porridge, yes); await meant(fat, 'joke', haha);
  const r0 = list(); fails(await off.dispatch(Buffer.from(JSON.stringify(r0)), 'Bearer ' + await token()), 'UNAVAILABLE', r0);
  const cur = { noted_at: '2026-06-12T22:30:00.000Z', moment_id: lunch, record_id: stop.record_id };
  const sentBefore = transport.traces.length;
  for (const bad of [fb('feedback.list', { kind: null, limit: 0, after: null }), fb('feedback.list', { kind: null, limit: 51, after: null }),
    fb('feedback.list', { kind: 'complaint', limit: 2, after: null }), fb('feedback.list', { limit: 2, after: null }),
    fb('feedback.list', { kind: null, limit: 2, after: null, mood: 'annoyed' }), fb('feedback.list', { kind: null, limit: '2', after: null }),
    fb('feedback.list', { kind: null, limit: 2, after: { ...cur, noted_at: '2026-02-30T00:00:00.000Z' } }),
    fb('feedback.list', { kind: null, limit: 2, after: { noted_at: cur.noted_at, record_id: cur.record_id } }),
    fb('feedback.apologize', { moment_id: lunch }), { ...r0, version: 'moment-local.2' }, { ...r0, version: 'feedback-local.1' }]) {
    fails(await call(bad), 'INVALID_REQUEST', null);
  }
  assert.deepEqual([sends, transport.traces.length], [0, sentBefore]); // Refused before anything is sent.
  const real = await all(call);
  assert.deepEqual(real.map(p => [p.record_id, p.counts, p.why_not]), [[yes.record_id, true, null], [stop.record_id, true, null], [fat.record_id, false, 'joke']]);
  const forge = change => feedbacker({ fetchImpl: t => async (url, init) => {
    const reply = await t.fetch(url, init), b = change(JSON.parse(await reply.text())), text = JSON.stringify(b), headers = new Headers(reply.headers);
    headers.set('content-length', String(Buffer.byteLength(text)));
    const forged = new Response(text, { status: 200, headers }); Object.defineProperty(forged, 'url', { value: url }); return forged;
  } });
  const each = f => b => ({ ...b, data: { ...b.data, replies: b.data.replies.map(f) } });
  const joke = p => p.record_id === fat.record_id;
  const ptr = p => ({ noted_at: p.noted_at, moment_id: p.moment_id, record_id: p.record_id });
  for (const [change, req] of [
    [each(p => (joke(p) ? { ...p, counts: true, why_not: null } : p)), () => list()], // A joke passed off as a real complaint.
    [each(p => (joke(p) ? { ...p, tone: 'plain' } : p)), () => list()], [each(p => (joke(p) ? { ...p, counts: true } : p)), () => list()],
    [each(p => (joke(p) ? p : { ...p, counts: false, why_not: 'maybe_joke' })), () => list()],
    [each(p => (joke(p) ? p : { ...p, standing: 'negated' })), () => list()], [each(p => ({ ...p, why_not: 'annoyed' })), () => list()],
    [each(p => ({ ...p, mood: 'annoyed' })), () => list()], [each(p => ({ ...p, kind: 'complaint' })), () => list()],
    [each(p => ({ ...p, recorded_at: '2099-01-01T00:00:00.000Z' })), () => list()], [each(p => ({ ...p, text: '' })), () => list()],
    [b => ({ ...b, data: { ...b.data, replies: [{ ...b.data.replies[0], noted_at: '2099-02-30T00:00:00.000Z' }, ...b.data.replies.slice(1)] } }), () => list()], // A day that does not exist.
    [each(p => (joke(p) ? p : { ...p, standing: 'forgotten' })), () => list()],
    [b => ({ ...b, data: { ...b.data, replies: real } }), () => list('reminder')], // Another kind slipped in.
    [b => ({ ...b, data: { ...b.data, replies: [...b.data.replies].reverse() } }), () => list()], // Not newest first.
    [b => ({ ...b, data: { ...b.data, replies: [b.data.replies[0], b.data.replies[0]] } }), () => list()],
    [b => ({ ...b, data: { ...b.data, next: ptr(real[2]) } }), () => list()], // "More" on a short page.
    [b => ({ ...b, data: { replies: real, next: null } }), () => list(null, 1)], // More than asked for.
    [b => ({ ...b, data: { ...b.data, next: { ...b.data.next, record_id: randomUUID() } } }), () => list(null, 1)],
    [b => ({ ...b, data: { ...b.data, next: { ...b.data.next, moment_id: randomUUID() } } }), () => list(null, 1)],
    [b => ({ ...b, data: { replies: [real[0]], next: ptr(real[0]) } }), () => list(null, 1, ptr(real[0]))], // The page it already gave.
    [b => ({ ...b, request_id: randomUUID() }), () => list()]]) {
    const r = req(); fails(await (await forge(change)).call(r), 'INTEGRITY_ERROR', r);
  }
  // The database checks the shape itself, not trusting the device (a replay straight to the database).
  const base = structuredClone(transport.traces.at(-1).args); // A genuine call; every replay below starts from it.
  const direct = async (operation, b, profile, version = FEEDBACK_VERSION) => {
    const forged = structuredClone(base);
    forged.p_request = { ...forged.p_request, version, request_id: randomUUID(), operation, body: b };
    if (profile) forged.p_profile = profile;
    return JSON.parse(await (await transport.fetch(origin + RPC_FEEDBACK_PROFILE.path, { method: 'POST', redirect: 'error',
      headers: { 'content-profile': RPC_FEEDBACK_PROFILE.schema, authorization: 'Bearer ' + gatewayToken, apikey: apiKey },
      body: JSON.stringify(forged) })).text());
  };
  assert.equal((await direct('feedback.list', { kind: 'reminder', limit: 1, after: cur })).status, 'ok'); // The direct path works...
  const invalid = { version: FEEDBACK_VERSION, request_id: null, operation: null, status: 'error', error: { code: 'INVALID_REQUEST', retryable: false } };
  for (const [op, b] of [['feedback.list', { kind: null, limit: 0, after: null }], ['feedback.list', { kind: null, limit: 51, after: null }],
    ['feedback.list', { kind: null, limit: 1.5, after: null }], ['feedback.list', { kind: null, limit: '2', after: null }],
    ['feedback.list', { limit: 2, after: null }], ['feedback.list', { kind: 'complaint', limit: 2, after: null }], ['feedback.list', { kind: 3, limit: 2, after: null }],
    ['feedback.list', { kind: null, limit: 2, after: null, mood: 'annoyed' }],
    ['feedback.list', { kind: null, limit: 2, after: { ...cur, noted_at: '2026-02-30T00:00:00.000Z' } }],
    ['feedback.list', { kind: null, limit: 2, after: { ...cur, noted_at: '2026-06-12T22:30:00Z' } }],
    ['feedback.list', { kind: null, limit: 2, after: { ...cur, extra: 1 } }], ['feedback.list', { kind: null, limit: 2, after: { ...cur, moment_id: 'x' } }],
    ['feedback.list', { kind: null, limit: 2, after: { ...cur, record_id: null } }], ['feedback.list', { kind: null, limit: 2, after: { noted_at: cur.noted_at, record_id: cur.record_id } }],
    ['feedback.apologize', { kind: null, limit: 2, after: null }]]) {
    assert.deepEqual(await direct(op, b), invalid, op + JSON.stringify(b)); // ...but not these.
  }
  assert.deepEqual(await direct('feedback.list', { kind: null, limit: 2, after: null }, 'supabase-https-rpc-moment.local-0-candidate'), invalid);
  assert.deepEqual(await direct('feedback.list', { kind: null, limit: 2, after: null }, null, 'feedback-local.1'), invalid);
  await admin().query("UPDATE pi15_control.sessions SET state='revoked' WHERE issuer=$1 AND session_id=$2", [issuer, S.sessionA]);
  const revoked = list(); fails(await call(revoked), 'UNAUTHENTICATED', revoked);
  await cleanBindings();
});

test('FB05 boundary: a reading role that can change nothing and owns nothing; nobody by default; internals unreachable', async () => {
  const q = async (sql, params) => (await admin().query(sql, params)).rows[0].v;
  const tables = (await admin().query(`SELECT schemaname||'.'||tablename AS t FROM pg_tables
    WHERE schemaname IN ('pi14_core','pi16_core','pi14_fixture','pi15_control','pi1_memory_rpc_control_v1') ORDER BY 1`)).rows.map(r => r.t);
  assert(tables.includes('pi1_memory_rpc_control_v1.moment_reactions') && tables.length > 20);
  for (const t of tables) {
    for (const priv of ['INSERT', 'UPDATE', 'DELETE', 'TRUNCATE']) {
      assert.equal(await q('SELECT has_table_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_feedbacker_v1', t, priv]), false, t + priv);
    }
  }
  assert.equal(await q("SELECT count(*)::integer AS v FROM pg_class c JOIN pg_roles r ON r.oid=c.relowner WHERE r.rolname='pi1_memory_rpc_feedbacker_v1' AND c.relkind IN ('r','p','v','m')"), 0);
  assert.equal(await q("SELECT count(*)::integer AS v FROM pg_class WHERE relname ~ 'feedback'"), 0); // Nothing stored: no table of its own.
  const internals = ['pi1_memory_rpc_private_v1.apply_feedback(jsonb)', 'pi1_memory_rpc_private_v1.may_feedback(uuid,uuid)',
    'pi1_memory_rpc_private_v1.feedback_why_not(uuid,uuid)', 'pi1_memory_rpc_private_v1.valid_feedback_request(jsonb)'];
  for (const fn of internals) {
    for (const role of ['pi1_memory_rpc_gateway_v1', 'public']) {
      assert.equal(await q('SELECT has_function_privilege($1,$2,$3) AS v', [role, fn, 'EXECUTE']), false, role + fn);
    }
  }
  for (const fn of ['pi1_memory_rpc_v1.feedback_dispatch(text,jsonb,jsonb)', 'pi1_memory_rpc_private_v1.run_feedback(text,jsonb,jsonb)']) {
    assert.equal(await q('SELECT has_function_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_gateway_v1', fn, 'EXECUTE']), true, fn);
    assert.equal(await q('SELECT has_function_privilege($1,$2,$3) AS v', ['public', fn, 'EXECUTE']), false, fn);
  }
  assert.equal(await q("SELECT count(*)::integer AS v FROM pi14_core.grants WHERE 'feedback'=ANY(actions)"), 0);
  assert.deepEqual([...RPC_FEEDBACK_PROFILE.operations], ['feedback.list']);
});
