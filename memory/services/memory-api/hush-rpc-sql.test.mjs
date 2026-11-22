import { test as nodeTest, before, beforeEach, after } from 'node:test';
import assert from 'node:assert/strict';
import { randomUUID, randomBytes, createSecretKey } from 'node:crypto';
import { start, reset, networkDenials, origin, issuer, subjects, gatewayToken, apiKey, clients, F, S } from './sql-fixtures.mjs';
import { installWrite, setWritePolicy, writeBridge } from './write-sql-fixtures.mjs';
import { installRecall } from './recall-sql-fixtures.mjs';
import { installTension, tensionBridge } from './tension-sql-fixtures.mjs';
import { installMoment } from './moment-sql-fixtures.mjs';
import { installMeaning } from './meaning-sql-fixtures.mjs';
import { installTimely, timelyBridge } from './timely-sql-fixtures.mjs';
import { installCorrection } from './correction-sql-fixtures.mjs';
import { installTone, toneBridge } from './tone-sql-fixtures.mjs';
import { installBanter, banterBridge } from './banter-sql-fixtures.mjs';
import { requestContextA } from '../../contracts/identity/read-api-fixtures.mjs';
import { createWriteFingerprinter } from '../../contracts/memory-api/idempotency/fingerprint.mjs';
import { createMemoryApiClient } from '../../clients/memory-api/client.mjs';
import { createWriteRpcBackend } from './write-rpc-backend.mjs';
import { createTimelyRpcBackend } from './timely-rpc-backend.mjs';
import { TIMELY_VERSION, validateTimelyExchange } from './timely-request.mjs';
import { createTensionRpcBackend } from './tension-rpc-backend.mjs';
import { TENSION_VERSION, validateTensionExchange } from './tension-request.mjs';
import { createToneRpcBackend } from './tone-rpc-backend.mjs';
import { TONE_VERSION } from './tone-request.mjs';
import { createBanterRpcBackend, RPC_BANTER_PROFILE } from './banter-rpc-backend.mjs';
import { validateBanterExchange, BANTER_VERSION } from './banter-request.mjs';
import { createReadRpcHttpServer } from './rpc-http-host.mjs';
import { bridge as clientBridge } from './http-client-bridge-fixture.mjs';

// "别再提复查了", said ONCE (timely.quiet about that memory), holds wherever the partner would bring it up on its own:
// no reminder (timely-local, TM03), no new gentle question about it (tension-local, enforced on the questions table), and
// no joke about it (banter-local.1, why_not 'quiet'). Only your own later words lift it (timely.lift). Nothing is deleted.
// Backends (actual SDK, ES256) -> TEST-ONLY SDK/PG bridges -> fresh PostgreSQL 17 over its own Unix socket.
const test = (name, fn) => nodeTest(name, { timeout: 60000 }, fn);
const authority = 'memory.synthetic.invalid', serviceOrigin = 'https://' + authority;
const key = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign', 'verify']);
const publicKey = { ...await crypto.subtle.exportKey('jwk', key.publicKey), kid: 'hush-rpc-sql', alg: 'ES256', use: 'sig' };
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
async function backendOf(create, bridge, { fetchImpl } = {}) {
  const transport = bridge(db);
  const backend = await create({ origin, enabled: true, fetchImpl: fetchImpl ? fetchImpl(transport) : transport.fetch, identity, credentials });
  return { backend, transport, call: async r => backend.dispatch(Buffer.from(JSON.stringify(r)), 'Bearer ' + await token()) };
}
const at = '2026-06-12T22:30:00.000Z';
const words = (w, changes = {}) => ({ domain: 'engineering', kind: 'fact', title: '你说过：' + w, payload: { words: w },
  scope: structuredClone(requestContextA.scope), source_refs: [], claimed_basis: 'user_stated', observed_at: at,
  valid_from: null, valid_until: null, ...changes });
let keyN = 0;
const wreq = (operation, body) => ({ api_version: '0.1', request_id: randomUUID(), operation, context: structuredClone(requestContextA),
  body, idempotency_key: 'synthetic-hush-key-' + String(++keyN).padStart(4, '0') });
async function save(w, record) {
  const reply = await w.dispatch(wreq('knowledge.propose', { record }), { accessToken: await token() });
  assert.equal(reply.status, 'ok', JSON.stringify(reply)); return { ...reply.data, record };
}
async function review(w, id, version, decision) {
  const reply = await w.dispatch(wreq('knowledge.review', { record_id: id, expected_version: version, decision }), { accessToken: await token() });
  assert.equal(reply.status, 'ok', JSON.stringify(reply)); return reply.data;
}
const env = v => (operation, body) => ({ version: v, request_id: randomUUID(), operation, context: structuredClone(requestContextA), body });
const br = env(BANTER_VERSION), tr = env(TIMELY_VERSION), tn = env(TENSION_VERSION);
const today = () => new Date().toISOString().slice(0, 10);
const addDays = (d, n) => new Date(Date.parse(d + 'T00:00:00.000Z') + n * 86400000).toISOString().slice(0, 10);
function deepFrozen(value) {
  return value === null || typeof value !== 'object' || (Object.isFrozen(value) && Object.values(value).every(deepFrozen));
}
function fails(reply, code, r, version = BANTER_VERSION) {
  assert.deepEqual(reply, { version, request_id: r?.request_id ?? null, operation: r?.operation ?? null,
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
// The three ways the partner could bring something up on its own, and your words about it.
async function partner() {
  const banter = await backendOf(createBanterRpcBackend, banterBridge), timely = await backendOf(createTimelyRpcBackend, timelyBridge);
  const tension = await backendOf(createTensionRpcBackend, tensionBridge), tone = await backendOf(createToneRpcBackend, toneBridge);
  const sure = async (call, r, check) => { const reply = await call(r); assert.equal(reply.status, 'ok', JSON.stringify(reply)); if (check) assert(check(r, reply)); assert(deepFrozen(reply)); return reply.data; };
  return {
    banter, tension,
    may: async (...ms) => (await sure(banter.call, br('banter.may', { record_ids: ms.map(m => m.record_id) }), validateBanterExchange)).records,
    joke: async (...ms) => (await sure(banter.call, br('banter.may', { record_ids: ms.map(m => m.record_id) }), validateBanterExchange)).records.map(s => [s.may_joke, s.why_not]),
    banterSay: (about, stance, by) => sure(banter.call, br('banter.say', { word_id: randomUUID(), about_record_id: about ? about.record_id : null, stance, said_record_id: by.record_id }), validateBanterExchange),
    hush: async (by, { about = null, until = null } = {}) => (await sure(timely.call, tr('timely.quiet', { quiet_id: randomUUID(), about_record_id: about?.record_id ?? null, said_record_id: by.record_id, until }), validateTimelyExchange)).quiet,
    lift: (q, by) => timely.call(tr('timely.lift', { quiet_id: q.quiet_id, said_record_id: by.record_id })),
    ask: (a, b, { id = randomUUID(), question = '你之前不是说要去复查吗？' } = {}) => {
      const r = tn('tension.raise', { tension_id: id, record_ids: [a.record_id, b.record_id], question });
      return tension.call(r).then(reply => { assert(validateTensionExchange(r, reply), JSON.stringify(reply)); return reply; });
    },
    settle: (t, outcome, by) => {
      const r = tn('tension.resolve', outcome === 'answered' ? { tension_id: t, outcome, answer_record_id: by.record_id } : { tension_id: t, outcome });
      return tension.call(r).then(reply => { assert(validateTensionExchange(r, reply), JSON.stringify(reply)); return reply; });
    },
    meant: (m, t, by) => sure(tone.call, env(TONE_VERSION)('tone.mark', { tone_id: randomUUID(), about_record_id: m.record_id, version: m.version, tone: t, said_record_id: by ? by.record_id : null })),
  };
}
const QUESTIONS = 'pi1_memory_rpc_control_v1.tensions';
const forbidden = reply => assert.deepEqual([reply.status, reply.error?.code], ['error', 'FORBIDDEN'], JSON.stringify(reply));
const okay = reply => { assert.equal(reply.status, 'ok', JSON.stringify(reply)); return reply.data; };
before(async () => {
  db = await start();
  await installWrite(db); await installRecall(db); await installTension(db); await installMoment(db); await installMeaning(db);
  await installTimely(db); await installCorrection(db); await installTone(db); await installBanter(db);
  console.log('HUSH_RPC_SQL_META ' + JSON.stringify({ engine: db.cluster.engine, ...db.cluster.settings,
    surfaces: [TIMELY_VERSION, TENSION_VERSION, BANTER_VERSION],
    transport: 'timely/tension/banter backends/SDK + in-process SDK/PG bridges + fresh PG Unix socket; memories via official client',
    postgrest_running: false, http_listener: false, cloud_run: false }));
});
beforeEach(async () => { await reset(db); await setWritePolicy(db); });
after(async () => { if (db) await db.close(); assert.equal(networkDenials(), 0); console.log('HUSH_RPC_SQL_NETWORK_DENIALS 0'); });

test('HU01 "别再提复查了" said once: no joke about it, no new question about it; everything else as before; memories untouched', async () => {
  await grant('recall', 'timely', 'ask', 'banter');
  const w = await writer(), p = await partner();
  const checkup = await save(w, words('下周三要去医院复查')), coffee = await save(w, words('我喝咖啡不加糖'));
  const tea = await save(w, words('下午不喝咖啡'));
  assert.deepEqual(await p.joke(checkup, coffee), [[true, null], [true, null]]);
  const stop = await save(w, words('别再提复查的事了'));
  const q = await p.hush(stop, { about: checkup });
  const [c, k] = await p.may(checkup, coffee);
  assert.deepEqual([c.may_joke, c.why_not, c.quiet], [false, 'quiet', { quiet_id: q.quiet_id, said_record_id: stop.record_id, until: null, set_at: q.set_at }]);
  assert.deepEqual([k.may_joke, k.why_not, k.quiet], [true, null, null]); // Only that one.
  // A question is kept as an ordered pair; the hushed memory is refused on either side of it.
  const others = [coffee, tea];
  while (!others.some(m => m.record_id < checkup.record_id) || !others.some(m => m.record_id > checkup.record_id)) {
    others.push(await save(w, words('第' + others.length + '件小事')));
  }
  const before = { epochs: await epochs(), revisions: await count('pi14_core.revisions') };
  forbidden(await p.ask(checkup, others.find(m => m.record_id < checkup.record_id)));
  forbidden(await p.ask(others.find(m => m.record_id > checkup.record_id), checkup));
  assert.equal(await count(QUESTIONS), 0); // Refused before anything was kept.
  assert.equal(okay(await p.ask(coffee, tea, { question: '你不是说喝咖啡吗？' })).created, true);
  assert.deepEqual({ epochs: await epochs(), revisions: await count('pi14_core.revisions') }, before); // Your memories stay as they were.
  const stop2 = await save(w, words('复查的事真的别再提了')), q2 = await p.hush(stop2, { about: checkup });
  assert.deepEqual([(await p.may(checkup))[0].quiet.quiet_id, q2.quiet_id === q.quiet_id], [q2.quiet_id, false]); // Your latest words.
  // Words you cannot recall right now are not pointed to, but what they asked still holds.
  const exam = await save(w, words('上个月体检了')), quietly = await save(w, words('别再提那次体检了', { domain: 'personal' }));
  const q3 = await p.hush(quietly, { about: exam });
  await admin().query("INSERT INTO pi14_core.grants SELECT owner_id,$1,actor_id,scope_id,'deny',state,ARRAY['recall'],ARRAY['personal'],kinds,sensitivities,purpose,destination_id,valid_from,valid_until FROM pi14_core.grants WHERE grant_id=$2", [F.extra, F.grantA]);
  const [e] = await p.may(exam);
  assert.deepEqual([e.why_not, e.quiet.quiet_id, e.quiet.said_record_id], ['quiet', q3.quiet_id, null]);
  await admin().query('DELETE FROM pi14_core.grants WHERE grant_id=$1', [F.extra]);
  await cleanBindings();
});

test('HU02 only your own LATER words lift it; it outlives a permission change; words you rejected stop counting; a few days means a few days', async () => {
  await grant('recall', 'timely', 'ask', 'banter', 'review'); await enrollReview();
  const w = await writer(), p = await partner();
  const checkup = await save(w, words('下周三要去医院复查')), coffee = await save(w, words('我喝咖啡不加糖'));
  const earlier = await save(w, words('复查的事随便聊'));
  const stop = await save(w, words('别再提复查的事了')), q = await p.hush(stop, { about: checkup });
  forbidden(await p.lift(q, earlier)); // Older words never undo a later request.
  assert.deepEqual(await p.joke(checkup), [[false, 'quiet']]);
  await revoke('timely'); // Taking away the partner's permission does not make it forget what you asked.
  assert.deepEqual(await p.joke(checkup), [[false, 'quiet']]); forbidden(await p.ask(checkup, coffee));
  await grant('timely');
  const okAgain = await save(w, words('复查的事可以提了'));
  assert.equal(okay(await p.lift(q, okAgain)).changed, true);
  assert.deepEqual(await p.joke(checkup), [[true, null]]);
  const t = okay(await p.ask(checkup, coffee)).tension.tension_id;
  okay(await p.settle(t, 'unanswered'));
  // Words you later say you never said ("这句不是我说的") no longer hold anything back.
  const notMine = await save(w, words('别提复查了')), q2 = await p.hush(notMine, { about: checkup });
  assert.deepEqual(await p.joke(checkup), [[false, 'quiet']]);
  await review(w, notMine.record_id, 1, 'reject');
  assert.deepEqual(await p.joke(checkup), [[true, null]]);
  assert.equal(await count('pi1_memory_rpc_control_v1.timely_quiets WHERE quiet_id=$1', [q2.quiet_id]), 1); // Still kept.
  // "这几天别提醒我了" is about reminders, not a hush on any one memory.
  await p.hush(await save(w, words('这几天别提醒我了')), { until: addDays(today(), 3) });
  assert.deepEqual(await p.joke(checkup, coffee), [[true, null], [true, null]]);
  // "这几天别提复查了": your day; with no "today" from the device, kept one day longer, never one day shorter.
  const few = await p.hush(await save(w, words('这几天先别提复查了')), { about: checkup, until: today() });
  const ends = d => admin().query('UPDATE pi1_memory_rpc_control_v1.timely_quiets SET until=$2 WHERE quiet_id=$1', [few.quiet_id, d]);
  assert.deepEqual([(await p.may(checkup))[0].quiet?.until, (await p.joke(checkup))[0]], [today(), [false, 'quiet']]);
  forbidden(await p.ask(checkup, coffee, { question: '复查那天定了吗？' }));
  await ends(addDays(today(), -1)); assert.deepEqual(await p.joke(checkup), [[false, 'quiet']]);
  await ends(addDays(today(), -2)); assert.deepEqual(await p.joke(checkup), [[true, null]]);
  assert.equal(okay(await p.ask(checkup, coffee, { question: '复查那天定了吗？' })).created, true);
  await cleanBindings();
});

test('HU03 what was already asked stays and can still be answered or closed; your words about joking come first; a guess stays a guess', async () => {
  await grant('recall', 'timely', 'ask', 'banter', 'tone', 'review'); await enrollReview();
  const w = await writer(), p = await partner();
  const checkup = await save(w, words('下周三要去医院复查')), coffee = await save(w, words('我喝咖啡不加糖'));
  const tea = await save(w, words('下午不喝咖啡'));
  const id1 = randomUUID(), t1 = okay(await p.ask(checkup, coffee, { id: id1 })).tension.tension_id;
  const t2 = okay(await p.ask(checkup, tea, { question: '下午那杯算吗？' })).tension.tension_id;
  const stop = await save(w, words('别再提复查的事了')); await p.hush(stop, { about: checkup });
  assert.equal(okay(await p.ask(checkup, coffee, { id: id1 })).created, false); // A resend is the question already asked.
  const answer = await save(w, words('复查改到下个月了'));
  assert.equal(okay(await p.settle(t1, 'answered', answer)).tension.state, 'answered'); // You can still answer...
  assert.equal(okay(await p.settle(t2, 'dismissed')).tension.state, 'dismissed'); // ...or say "别问了".
  assert.equal(await count(QUESTIONS), 2);
  // Your words about joking are told first; "我是认真的" is behind the hush; a guess is not yours to begin with.
  const boss = await save(w, words('我要把老板炒了')), serious = await save(w, words('我是认真的'));
  await p.meant(boss, 'earnest', serious); assert.deepEqual(await p.joke(boss), [[false, 'earnest']]);
  await p.hush(await save(w, words('老板的事别提了')), { about: boss });
  assert.deepEqual(await p.joke(boss), [[false, 'quiet']]);
  const dont = await save(w, words('别拿复查开玩笑')); await p.banterSay(checkup, 'hold', dont);
  assert.deepEqual(await p.joke(checkup), [[false, 'held']]);
  const guess = await save(w, words('可能怕去医院', { kind: 'preference', claimed_basis: 'inferred', observed_at: null }));
  await review(w, guess.record_id, 1, 'confirm');
  await p.hush(await save(w, words('这个也别提了')), { about: guess });
  assert.deepEqual(await p.joke(guess), [[false, 'not_yours']]);
  const notNow = await save(w, words('先别跟我开玩笑')); await p.banterSay(null, 'hold', notNow);
  assert.deepEqual(await p.joke(checkup, boss, coffee), [[false, 'all_held'], [false, 'all_held'], [false, 'all_held']]);
  await cleanBindings();
});

test('HU04 the device never takes a joke about a hushed memory as allowed; the old banter shape is refused', async () => {
  await grant('recall', 'timely', 'banter');
  const w = await writer(), p = await partner();
  const checkup = await save(w, words('下周三要去医院复查')), coffee = await save(w, words('我喝咖啡不加糖'));
  const dad = await save(w, words('我爸住院了')), dont = await save(w, words('别拿这个开玩笑'));
  await p.banterSay(dad, 'hold', dont);
  const stop = await save(w, words('别再提复查的事了')); await p.hush(stop, { about: checkup }); await p.hush(stop, { about: dad });
  const real = await p.may(checkup, coffee, dad);
  assert.deepEqual(real.map(s => [s.why_not, s.quiet === null]), [['quiet', false], [null, true], ['held', false]]);
  const forge = change => backendOf(createBanterRpcBackend, banterBridge, { fetchImpl: t => async (url, init) => {
    const reply = await t.fetch(url, init), b = change(JSON.parse(await reply.text())), text = JSON.stringify(b), headers = new Headers(reply.headers);
    headers.set('content-length', String(Buffer.byteLength(text)));
    const forged = new Response(text, { status: 200, headers }); Object.defineProperty(forged, 'url', { value: url }); return forged;
  } });
  const at0 = f => b => ({ ...b, data: { ...b.data, records: b.data.records.map((s, i) => (i === 0 ? f(s) : s)) } });
  const at1 = f => b => ({ ...b, data: { ...b.data, records: b.data.records.map((s, i) => (i === 1 ? f(s) : s)) } });
  const req = () => br('banter.may', { record_ids: [checkup.record_id, coffee.record_id, dad.record_id] });
  for (const change of [
    at0(s => ({ ...s, may_joke: true, why_not: null })), // "别再提了" passed off as fine.
    at0(s => ({ ...s, why_not: 'earnest' })), at0(s => ({ ...s, quiet: null })), // A quiet answer without the hush behind it.
    at1(s => ({ ...s, may_joke: false, why_not: 'quiet' })), // A hush that is not there.
    at0(s => ({ ...s, quiet: { ...s.quiet, until: '2026-02-30' } })), at0(s => ({ ...s, quiet: { ...s.quiet, until: '2026-6-1' } })),
    at0(s => ({ ...s, quiet: { ...s.quiet, set_at: '2026-02-30T00:00:00.000Z' } })), at0(s => ({ ...s, quiet: { ...s.quiet, quiet_id: 'x' } })),
    at0(s => ({ ...s, quiet: { ...s.quiet, said_record_id: 7 } })), at0(s => ({ ...s, quiet: { ...s.quiet, reason: 'annoyed' } })),
    at0(s => { const { quiet, ...rest } = s; return rest; }), at0(s => ({ ...s, quiet: true })),
    b => ({ ...b, data: { ...b.data, records: b.data.records.map((s, i) => (i === 2 ? { ...s, why_not: 'quiet' } : s)) } }), // Your "别拿这个开玩笑" comes first.
    b => ({ ...b, version: 'banter-local.0' })]) {
    const r = req(); fails(await (await forge(change)).call(r), 'INTEGRITY_ERROR', r);
  }
  // The old request shape is refused by the device and by the database.
  const old = { ...req(), version: 'banter-local.0' };
  fails(await p.banter.call(old), 'INVALID_REQUEST', null);
  const base = structuredClone(p.banter.transport.traces.at(-1).args);
  base.p_request = { ...base.p_request, version: 'banter-local.0', request_id: randomUUID() };
  const reply = JSON.parse(await (await p.banter.transport.fetch(origin + RPC_BANTER_PROFILE.path, { method: 'POST', redirect: 'error',
    headers: { 'content-profile': RPC_BANTER_PROFILE.schema, authorization: 'Bearer ' + gatewayToken, apikey: apiKey },
    body: JSON.stringify(base) })).text());
  fails(reply, 'INVALID_REQUEST', null);
  await cleanBindings();
});

test('HU05 boundary: the hush is read through narrow functions only; nobody else can reach them; one guard on new questions, nothing that deletes', async () => {
  const q = async (sql, params) => (await admin().query(sql, params)).rows[0].v;
  for (const fn of ['pi1_memory_rpc_private_v1.hush_of(uuid,uuid)', 'pi1_memory_rpc_private_v1.hush_document(uuid,uuid)',
    'pi1_memory_rpc_private_v1.hush_question()']) {
    for (const role of ['pi1_memory_rpc_gateway_v1', 'pi1_memory_rpc_asker_v1', 'public']) {
      assert.equal(await q('SELECT has_function_privilege($1,$2,$3) AS v', [role, fn, 'EXECUTE']), false, role + fn);
    }
    assert.equal(await q(`SELECT r.rolname AS v FROM pg_proc p JOIN pg_roles r ON r.oid=p.proowner WHERE p.oid=$1::regprocedure`, [fn]), 'pi1_memory_rpc_timely_v1');
  }
  for (const fn of ['pi1_memory_rpc_private_v1.hush_of(uuid,uuid)', 'pi1_memory_rpc_private_v1.hush_document(uuid,uuid)']) {
    assert.equal(await q('SELECT has_function_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_banterer_v1', fn, 'EXECUTE']), true, fn);
  }
  for (const role of ['pi1_memory_rpc_banterer_v1', 'pi1_memory_rpc_asker_v1', 'pi1_memory_rpc_gateway_v1']) {
    for (const priv of ['SELECT', 'INSERT', 'UPDATE', 'DELETE', 'TRUNCATE']) {
      assert.equal(await q('SELECT has_table_privilege($1,$2,$3) AS v', [role, 'pi1_memory_rpc_control_v1.timely_quiets', priv]), false, role + priv);
    }
  }
  const guards = (await admin().query(`SELECT tgname,tgenabled,tgtype::integer AS t,tgfoid::regprocedure::text AS f FROM pg_trigger
    WHERE tgrelid='pi1_memory_rpc_control_v1.tensions'::regclass AND NOT tgisinternal`)).rows;
  // BEFORE (2) + ROW (1) + INSERT (4) only: never on update or delete, so answering and "别问了" are never stopped.
  assert.deepEqual(guards, [{ tgname: 'pi1_hush_question', tgenabled: 'O', t: 7, f: 'pi1_memory_rpc_private_v1.hush_question()' }]);
  for (const t of ['pi1_memory_rpc_control_v1.timely_quiets', 'pi1_memory_rpc_control_v1.banter_words']) {
    assert.equal(await q(`SELECT count(*)::integer AS v FROM pg_trigger WHERE tgrelid=$1::regclass AND NOT tgisinternal`, [t]), 0, t);
  }
  assert.equal(await q("SELECT count(*)::integer AS v FROM pi14_core.grants WHERE actions && ARRAY['timely','banter','ask']"), 0);
});
