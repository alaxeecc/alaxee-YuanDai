import { test as nodeTest, before, beforeEach, after } from 'node:test';
import assert from 'node:assert/strict';
import { randomUUID, randomBytes, createSecretKey } from 'node:crypto';
import { start, reset, networkDenials, origin, issuer, subjects, gatewayToken, apiKey, clients, F, S } from './sql-fixtures.mjs';
import { installWrite, setWritePolicy, writeBridge } from './write-sql-fixtures.mjs';
import { installRecall } from './recall-sql-fixtures.mjs';
import { installTension } from './tension-sql-fixtures.mjs';
import { installMoment, momentBridge } from './moment-sql-fixtures.mjs';
import { installMeaning, meaningBridge } from './meaning-sql-fixtures.mjs';
import { installTimely, timelyBridge } from './timely-sql-fixtures.mjs';
import { requestContextA } from '../../contracts/identity/read-api-fixtures.mjs';
import { createWriteFingerprinter } from '../../contracts/memory-api/idempotency/fingerprint.mjs';
import { createMemoryApiClient } from '../../clients/memory-api/client.mjs';
import { createWriteRpcBackend } from './write-rpc-backend.mjs';
import { createMomentRpcBackend } from './moment-rpc-backend.mjs';
import { MOMENT_VERSION } from './moment-request.mjs';
import { createMeaningRpcBackend } from './meaning-rpc-backend.mjs';
import { MEANING_VERSION, encodeVector } from './meaning-request.mjs';
import { createTimelyRpcBackend, RPC_TIMELY_PROFILE } from './timely-rpc-backend.mjs';
import { validateTimelyExchange, TIMELY_VERSION } from './timely-request.mjs';
import { resolveDateWords, occasionsBetween, addDays } from './timely-cues.mjs';
import { createReadRpcHttpServer } from './rpc-http-host.mjs';
import { bridge as clientBridge } from './http-client-bridge-fixture.mjs';
import { createEmbedder, textOfMemory, MODEL_ID } from '../meaning-embedder/embedder.mjs';

// "Bring it up at the right time": a check-up you said is next Wednesday; before Mother's Day, that your mum loves orchids.
// Dates are read from YOUR words on the device (timely-cues.mjs); occasions give names only and are matched by meaning
// with the REAL local model; the database offers candidates with cues and history and never decides to speak.
// Timely backend (actual SDK, ES256) -> TEST-ONLY SDK/PG bridge -> fresh PostgreSQL 17 over its own Unix socket.
const test = (name, fn) => nodeTest(name, { timeout: 20000 }, fn);
const authority = 'memory.synthetic.invalid', serviceOrigin = 'https://' + authority;
const key = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign', 'verify']);
const publicKey = { ...await crypto.subtle.exportKey('jwk', key.publicKey), kid: 'timely-rpc-sql', alg: 'ES256', use: 'sig' };
const encode = v => Buffer.from(JSON.stringify(v)).toString('base64url');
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
const writer = async () => clientFor(await createWriteRpcBackend({ origin, enabled: true, fetchImpl: writeBridge(db).fetch, identity, fingerprinter, credentials }));
async function overlay(create, bridge, { hooks = {}, fetchImpl } = {}) {
  const transport = bridge(db, hooks);
  const backend = await create({ origin, enabled: true, fetchImpl: fetchImpl ? fetchImpl(transport) : transport.fetch, identity, credentials });
  return { backend, transport, call: async r => backend.dispatch(Buffer.from(JSON.stringify(r)), 'Bearer ' + await token()) };
}
const timely = options => overlay(createTimelyRpcBackend, timelyBridge, options);
const said = (title, payload, observedAt, changes = {}) => ({ domain: 'engineering', kind: 'fact', title, payload,
  scope: structuredClone(requestContextA.scope), source_refs: [], claimed_basis: 'user_stated', observed_at: observedAt,
  valid_from: null, valid_until: null, ...changes });
let keyN = 0;
const wreq = (operation, body) => ({ api_version: '0.1', request_id: randomUUID(), operation, context: structuredClone(requestContextA),
  body, idempotency_key: 'synthetic-timely-key-' + String(++keyN).padStart(4, '0') });
async function save(w, record) {
  const reply = await w.dispatch(wreq('knowledge.propose', { record }), { accessToken: await token() });
  assert.equal(reply.status, 'ok', JSON.stringify(reply)); return { ...reply.data, record };
}
async function review(w, id, decision) {
  const reply = await w.dispatch(wreq('knowledge.review', { record_id: id, expected_version: 1, decision }), { accessToken: await token() });
  assert.equal(reply.status, 'ok', JSON.stringify(reply)); return reply.data;
}
const envelope = v => (operation, body) => ({ version: v, request_id: randomUUID(), operation, context: structuredClone(requestContextA), body });
const tr = envelope(TIMELY_VERSION), mr = envelope(MOMENT_VERSION), nr = envelope(MEANING_VERSION);
const today = () => new Date().toISOString().slice(0, 10); // The user's calendar day (UTC in this test).
const meaningOf = async words => encodeVector(await embedder.embed(words));
// The device reads a time phrase the user said, relative to the day they said it.
const anchor = (m, words, { on = resolveDateWords(words, today()), yearly = false, version = m.version } = {}) =>
  tr('timely.anchor', { record_id: m.record_id, version, words, on, yearly });
const candidates = async ({ situation = null, horizon = 14, limit = 10, day = today() } = {}) =>
  tr('timely.candidates', { today: day, horizon_days: horizon, limit,
    meaning: situation === null ? null : { model_id: MODEL_ID, vector: await meaningOf(situation) } });
const quiet = (saidM, { about = null, until = null, id = randomUUID() } = {}) =>
  tr('timely.quiet', { quiet_id: id, about_record_id: about?.record_id ?? null, said_record_id: saidM.record_id, until });
const lift = (quietId, saidM) => tr('timely.lift', { quiet_id: quietId, said_record_id: saidM.record_id });
function deepFrozen(value) {
  return value === null || typeof value !== 'object' || (Object.isFrozen(value) && Object.values(value).every(deepFrozen));
}
function ok(r, reply) {
  assert.equal(reply.status, 'ok', JSON.stringify(reply)); assert(validateTimelyExchange(r, reply)); assert(deepFrozen(reply));
  assert.equal(reply.request_id, r.request_id); return reply.data;
}
const run = async (call, r) => ok(r, await call(r));
function fails(reply, code, r) {
  assert.deepEqual(reply, { version: TIMELY_VERSION, request_id: r?.request_id ?? null, operation: r?.operation ?? null,
    status: 'error', error: { code, retryable: code === 'UNAVAILABLE' } });
}
const ids = list => list.map(c => c.record_id);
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
const at = '2026-05-10T08:00:00.000Z';
const life = {
  clinic: said('你说过：下周三要去医院复查', { words: '下周三要去医院复查', situation: '提到身体时' }, at),
  orchid: said('你说过：我妈很喜欢兰花', { words: '我妈很喜欢兰花', situation: '聊到家里时' }, at),
  meh: said('你说过：这家外卖味道一般', { words: '这家外卖味道一般', situation: '吃晚饭时' }, at),
  mouse: said('你说过：鼠标不灵敏了', { words: '鼠标不灵敏了', situation: '工作时抱怨' }, at),
};
// Index the meaning of each memory (meaning-local.2), computed on this device.
async function remember(w, names = Object.keys(life)) {
  const n = await overlay(createMeaningRpcBackend, meaningBridge), out = {};
  for (const k of names) {
    out[k] = await save(w, life[k]);
    const r = nr('meaning.index', { record_id: out[k].record_id, version: 1, model_id: MODEL_ID, vector: await meaningOf(textOfMemory(life[k])) });
    assert.equal((await n.call(r)).status, 'ok');
  }
  return out;
}
before(async () => {
  embedder = await createEmbedder();
  db = await start();
  await installWrite(db); await installRecall(db); await installTension(db); await installMoment(db); await installMeaning(db); await installTimely(db);
  console.log('TIMELY_RPC_SQL_META ' + JSON.stringify({ engine: db.cluster.engine, ...db.cluster.settings, surface: TIMELY_VERSION,
    model: MODEL_ID, transport: 'timely backend/SDK + in-process SDK/PG bridge + fresh PG Unix socket; memories via official client',
    operations: RPC_TIMELY_PROFILE.operations, postgrest_running: false, http_listener: false, cloud_run: false }));
});
beforeEach(async () => { await reset(db); await setWritePolicy(db); });
after(async () => { await embedder?.close(); if (db) await db.close(); assert.equal(networkDenials(), 0); console.log('TIMELY_RPC_SQL_NETWORK_DENIALS 0'); });

test('TM01 a time you said becomes a date cue: "下周三要去医院复查" is offered as the day approaches, nothing invented', async () => {
  await grant('recall', 'timely');
  const w = await writer(), { call } = await timely();
  const clinic = await save(w, life.clinic), meh = await save(w, life.meh);
  const e0 = await epochs();
  const a = anchor(clinic, '下周三'), first = ok(a, await call(a));
  assert.deepEqual([first.created, first.anchor.on], [true, resolveDateWords('下周三', today())]);
  const again = anchor(clinic, '下周三'); assert.equal(ok(again, await call(again)).created, false);
  // Never an invented reason: the words must be in what you said; a different reading of them is not silently replaced.
  for (const [r, code] of [[anchor(clinic, '明天'), 'FORBIDDEN'], [anchor(meh, '下周三'), 'FORBIDDEN'],
    [anchor(clinic, '下周三', { on: addDays(first.anchor.on, 1) }), 'VERSION_CONFLICT'], [anchor(clinic, '下周三', { version: 2 }), 'VERSION_CONFLICT'],
    [anchor({ record_id: F.itemB, version: 1 }, '下周三', { on: today() }), 'NOT_FOUND']]) {
    fails(await call(r), code, r);
  }
  const c = await candidates(), got = ok(c, await call(c));
  assert.equal(got.quiet, null);
  assert.deepEqual(got.candidates.map(x => [x.record_id, x.cues]), [[clinic.record_id, [{ type: 'date', words: '下周三',
    on: first.anchor.on, days_away: Math.round((Date.parse(first.anchor.on) - Date.parse(today())) / 86400000) }]]]);
  assert.deepEqual([got.candidates[0].brought_up, got.candidates[0].standing, got.candidates[0].tone], [[], 'basis', 'plain']);
  const far = await candidates({ horizon: 0 }); assert.deepEqual(ok(far, await call(far)).candidates, []); // Not yet.
  assert.deepEqual(await epochs(), e0); // Your memories are untouched.
  await revoke('timely');
  const none = await candidates(); assert.deepEqual(ok(none, await call(none)).candidates, []);
  const no = anchor(clinic, '下周三'); fails(await call(no), 'FORBIDDEN', no); // Even the same, already-read words.
  await cleanBindings();
});

test('TM02 occasions give only names; meaning finds what matters: before 母亲节, "我妈很喜欢兰花"', async () => {
  await grant('recall', 'timely', 'meaning');
  const w = await writer(), { call } = await timely();
  const m = await remember(w);
  const near = occasionsBetween('2027-05-05', 7).occasions.map(o => o.name);
  assert.deepEqual(near, ['母亲节']);
  const c = await candidates({ situation: near.join(' '), limit: 2 }), got = ok(c, await call(c)).candidates;
  assert.equal(got[0].record_id, m.orchid.record_id);
  assert.deepEqual(got.map(x => x.cues.map(y => y.type)), [['meaning'], ['meaning']]);
  // A date you said and a closeness in meaning are both shown; dated ones come first (an order, not a verdict).
  await run(call, anchor(m.clinic, '下周三'));
  const both = await candidates({ situation: '去医院复查', limit: 3 }), list = ok(both, await call(both)).candidates;
  assert.equal(list[0].record_id, m.clinic.record_id); assert.deepEqual(list[0].cues.map(y => y.type), ['date', 'meaning']);
  assert.equal(new Set(ids(list)).size, list.length);
  // Even when another memory is far closer in meaning, a date you said comes first: sooner dates, then meaning.
  const mum = await candidates({ situation: '我妈很喜欢兰花', limit: 2 }), order = ok(mum, await call(mum)).candidates;
  assert.deepEqual(ids(order), [m.clinic.record_id, m.orchid.record_id]);
  assert.deepEqual([order[0].cues[0].type, order[1].cues.map(x => x.type)], ['date', ['meaning']]);
  // Without the 'meaning' Grant, closeness in meaning is not used at all.
  await revoke('meaning');
  const plain = await candidates({ situation: '母亲节' }); assert.deepEqual(ids(ok(plain, await call(plain)).candidates), [m.clinic.record_id]);
  await cleanBindings();
});

test('TM03 "别再提复查了" holds: only your own words can quiet, and a quiet resting on words you rejected no longer applies', async () => {
  await grant('recall', 'timely', 'review'); await enrollReview();
  const w = await writer(), { call } = await timely();
  const clinic = await save(w, life.clinic);
  await run(call, anchor(clinic, '下周三'));
  const guess = await save(w, said('推测：你不想被提醒复查', { guess: true }, null, { claimed_basis: 'inferred' }));
  await review(w, guess.record_id, 'confirm'); // Even a confirmed AI inference is not your words.
  const byGuess = quiet(guess, { about: clinic }); fails(await call(byGuess), 'FORBIDDEN', byGuess);
  const stop = await save(w, said('你说过：别再提复查的事了', { words: '别再提复查的事了' }, at));
  const q = quiet(stop, { about: clinic }), set = ok(q, await call(q));
  assert.deepEqual([set.created, set.quiet.state, set.quiet.said_record_id], [true, 'on', stop.record_id]);
  const c = await candidates(); assert.deepEqual(ok(c, await call(c)).candidates, []);
  const repeat = quiet(stop, { about: clinic, id: q.body.quiet_id }); assert.equal(ok(repeat, await call(repeat)).created, false);
  const changed = quiet(stop, { about: clinic, id: q.body.quiet_id, until: today() }); fails(await call(changed), 'VERSION_CONFLICT', changed);
  // A permission change never ends a quiet; rejecting the words it rests on ("I never said that") does.
  await revoke('timely'); await grant('timely');
  const still = await candidates(); assert.deepEqual(ok(still, await call(still)).candidates, []);
  await review(w, stop.record_id, 'reject');
  const back = await candidates(); assert.deepEqual(ids(ok(back, await call(back)).candidates), [clinic.record_id]);
  await review(w, clinic.record_id, 'reject'); // "I never said that": its date is not offered any more.
  const gone = await candidates(); assert.deepEqual(ok(gone, await call(gone)).candidates, []);
  await cleanBindings();
});

test('TM04 "这几天别提醒我了": nothing is offered until the day you named; you can see every quiet', async () => {
  await grant('recall', 'timely');
  const w = await writer(), { call, transport } = await timely();
  const clinic = await save(w, life.clinic);
  await run(call, anchor(clinic, '下周三'));
  const pause = await save(w, said('你说过：这几天别提醒我了', { words: '这几天别提醒我了' }, at));
  const past = quiet(pause, { until: addDays(today(), -1) }); ok(past, await call(past)); // Already over: no effect.
  const c0 = await candidates(); assert.deepEqual(ids(ok(c0, await call(c0)).candidates), [clinic.record_id]);
  const q = quiet(pause, { until: addDays(today(), 3) }), set = ok(q, await call(q));
  const c = await candidates(), got = ok(c, await call(c));
  assert.deepEqual(got, { quiet: { quiet_id: set.quiet.quiet_id, until: addDays(today(), 3) }, candidates: [] });
  const later = await candidates({ day: addDays(today(), 1) }); assert.equal(ok(later, await call(later)).quiet.quiet_id, set.quiet.quiet_id);
  const list = tr('timely.quiets', { today: today() }), seen = ok(list, await call(list)).quiets;
  assert.deepEqual(seen.map(x => x.quiet_id), [q.body.quiet_id, past.body.quiet_id]);
  for (const bad of [quiet(pause, { until: addDays(today(), -5) }), await candidates({ day: addDays(today(), 5) })]) {
    fails(await call(bad), 'INVALID_REQUEST', null); // Refused on the device, before anything is sent.
  }
  const ghost = quiet({ record_id: F.itemB }); fails(await call(ghost), 'NOT_FOUND', ghost);
  await revoke('timely'); // Words without the 'timely' Grant cannot set a quiet.
  const unpermitted = quiet(pause); fails(await call(unpermitted), 'FORBIDDEN', unpermitted);
  await grant('timely');
  // The database checks the days itself, not trusting the device (a replay straight to the database).
  const direct = async (operation, body) => {
    const forged = structuredClone(transport.traces.at(-1).args);
    forged.p_request = { ...forged.p_request, request_id: randomUUID(), operation, body };
    return JSON.parse(await (await transport.fetch(origin + RPC_TIMELY_PROFILE.path, { method: 'POST', redirect: 'error',
      headers: { 'content-profile': RPC_TIMELY_PROFILE.schema, authorization: 'Bearer ' + gatewayToken, apikey: apiKey },
      body: JSON.stringify(forged) })).text());
  };
  assert.equal((await direct('timely.quiets', { today: today() })).status, 'ok'); // The direct path itself works...
  for (const [op, body] of [['timely.quiets', { today: addDays(today(), 5) }], // ...but not with another day,
    ['timely.candidates', { today: addDays(today(), -3), horizon_days: 1, meaning: null, limit: 1 }],
    ['timely.quiet', { quiet_id: randomUUID(), about_record_id: null, said_record_id: pause.record_id, until: addDays(today(), -5) }]]) {
    assert.deepEqual((await direct(op, body)).error, { code: 'INVALID_REQUEST', retryable: false }, op);
  }
  await cleanBindings();
});

test('TM05 you may change your mind, in words said later: "还是提醒我吧" lifts it; older words never undo a later request', async () => {
  await grant('recall', 'timely');
  const w = await writer(), { call } = await timely();
  const clinic = await save(w, life.clinic);
  await run(call, anchor(clinic, '下周三'));
  const old = await save(w, said('你说过：还是提醒我吧', { words: '还是提醒我吧' }, at));
  const stop = await save(w, said('你说过：别再提复查的事了', { words: '别再提复查的事了' }, at));
  const q = quiet(stop, { about: clinic }); ok(q, await call(q));
  const early = lift(q.body.quiet_id, old); fails(await call(early), 'FORBIDDEN', early);
  const ghost = lift(randomUUID(), old); fails(await call(ghost), 'NOT_FOUND', ghost);
  const yes = await save(w, said('你说过：还是提醒我吧，复查别忘了', { words: '还是提醒我吧，复查别忘了' }, at));
  const l = lift(q.body.quiet_id, yes), done = ok(l, await call(l));
  assert.deepEqual([done.changed, done.quiet.state, done.quiet.lifted_by_record_id], [true, 'lifted', yes.record_id]);
  const again = lift(q.body.quiet_id, yes); assert.equal(ok(again, await call(again)).changed, false);
  const other = await save(w, said('你说过：提醒我', { words: '提醒我' }, at));
  const conflict = lift(q.body.quiet_id, other); fails(await call(conflict), 'VERSION_CONFLICT', conflict);
  const c = await candidates(); assert.deepEqual(ids(ok(c, await call(c)).candidates), [clinic.record_id]);
  await cleanBindings();
});

test('TM06 what happened the last times is shown as facts: the moments about it and whether you replied', async () => {
  await grant('recall', 'timely', 'moment');
  const w = await writer(), { call } = await timely(), mo = await overlay(createMomentRpcBackend, momentBridge);
  const clinic = await save(w, life.clinic);
  await run(call, anchor(clinic, '下周三'));
  const mids = [];
  for (const [kind, text] of [['reminder', '复查别忘了带病历'], ['question', '复查约好时间了吗？'], ['reminder', '明天复查哦'], ['comfort', '复查会顺利的']]) {
    const id = randomUUID(); mids.push(id);
    assert.equal((await mo.call(mr('moment.record', { moment_id: id, kind, text, about_record_ids: [clinic.record_id] }))).status, 'ok');
  }
  assert.equal((await mo.call(mr('moment.react', { moment_id: mids[2], reaction: { type: 'no_reply' } }))).status, 'ok');
  const reply = await save(w, said('你说过：知道啦', { words: '知道啦' }, at));
  assert.equal((await mo.call(mr('moment.react', { moment_id: mids[3], reaction: { type: 'words', record_id: reply.record_id } }))).status, 'ok');
  const c = await candidates(), [only] = ok(c, await call(c)).candidates;
  assert.deepEqual(only.brought_up.map(x => [x.moment_id, x.kind, x.reaction]),
    [[mids[3], 'comfort', 'words'], [mids[2], 'reminder', 'no_reply'], [mids[1], 'question', null]]); // Latest three.
  assert.equal(only.brought_up.every(x => Object.keys(x).sort().join() === 'at,kind,moment_id,reaction'), true); // No verdicts.
  await revoke('moment'); // Moments you have not permitted are not shown.
  const hidden = await candidates(); assert.deepEqual(ok(hidden, await call(hidden)).candidates[0].brought_up, []);
  await cleanBindings();
});

test('TM07 dates belong to the current text; yearly dates come round again', async () => {
  await grant('recall', 'timely');
  const w = await writer(), { call } = await timely();
  const clinic = await save(w, life.clinic);
  const soon = addDays(today(), 4), [, mo, d] = soon.split('-').map(Number), phrase = `${mo}月${d}号`;
  const bday = await save(w, said(`你说过：我妈生日是${phrase}`, { words: `我妈生日是${phrase}` }, at));
  const y = anchor(bday, phrase, { on: `2020-${soon.slice(5)}`.replace('2020-02-29', '2020-02-29'), yearly: true });
  ok(y, await call(y));
  await run(call, anchor(clinic, '下周三'));
  const c = await candidates(), got = ok(c, await call(c)).candidates;
  const b = got.find(x => x.record_id === bday.record_id);
  assert.deepEqual(b.cues, [{ type: 'date', words: phrase, on: soon, days_away: 4 }]);
  const one = await candidates({ limit: 1 }), first = ok(one, await call(one)).candidates; // Two dated, one asked for.
  assert.deepEqual(ids(first), [got[0].record_id]); assert.equal(got.length, 2);
  // The memory's text changed (simulated: the anchor now belongs to an older revision): not used until read again.
  await admin().query('UPDATE pi1_memory_rpc_control_v1.timely_anchors SET version=version+1 WHERE record_id=$1', [clinic.record_id]);
  const c2 = await candidates(); assert.deepEqual(ids(ok(c2, await call(c2)).candidates), [bday.record_id]);
  const max = [];
  for (const words of ['你', '说', '过', '我妈']) { const r = anchor(bday, words, { on: today() }); max.push(ok(r, await call(r)).created); }
  assert.deepEqual(max, [true, true, true, true]);
  const sixth = anchor(bday, '生日', { on: today() }); fails(await call(sixth), 'VERSION_CONFLICT', sixth); // Storage bound: 5.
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

test('TM08 nothing is deleted: were a memory tombstoned, its dates and quiets would stay, linked; it cannot be deleted', async () => {
  await grant('recall', 'timely');
  const w = await writer(), { call } = await timely();
  const clinic = await save(w, life.clinic), meh = await save(w, life.meh);
  const trip = await save(w, said('你说过：下周五要出差', { words: '下周五要出差' }, at)); // A date, and no quiet about it.
  await run(call, anchor(clinic, '下周三')); await run(call, anchor(trip, '下周五'));
  const stop = await save(w, said('你说过：别再提复查的事了', { words: '别再提复查的事了' }, at));
  const pause = await save(w, said('你说过：最近别提醒我', { words: '最近别提醒我' }, at));
  await run(call, quiet(stop, { about: clinic }));
  const g = quiet(pause); ok(g, await call(g));
  const read = rows('timely_anchors', 'timely_quiets'), before = await read();
  assert.deepEqual(before.map(x => x.length), [2, 2]);
  assert(before[1].every(q => q.said_record_id !== null)); // Still linked to your words.
  for (const m of [clinic, trip, stop, pause]) await nothingGoes(m.record_id, ['timely_anchors', 'timely_quiets'], read, before);
  await noEraser('pi1_memory_rpc_timely_v1', ['timely_anchors', 'timely_quiets'], 'pi1_memory_rpc_private_v1.forget_timely()');
  assert.equal(meh.version, 1);
  await cleanBindings();
});

test('TM09 backend: disabled by default, strict before sending, never reports a forged reply as success', async () => {
  await grant('recall', 'timely');
  let sends = 0;
  const off = await createTimelyRpcBackend({ origin, identity, credentials, fetchImpl: async () => { sends++; throw new Error('no'); } });
  const r0 = await candidates(); fails(await off.dispatch(Buffer.from(JSON.stringify(r0)), 'Bearer ' + await token()), 'UNAVAILABLE', r0);
  const w = await writer(), { call, transport } = await timely();
  const clinic = await save(w, life.clinic);
  const base = { today: today(), horizon_days: 14, meaning: null, limit: 3 };
  for (const bad of [tr('timely.candidates', { ...base, horizon_days: 31 }), tr('timely.candidates', { ...base, limit: 11 }),
    tr('timely.candidates', { ...base, today: '2026-02-30' }), tr('timely.candidates', { ...base, verdict: 'remind' }),
    tr('timely.candidates', { ...base, meaning: { model_id: MODEL_ID, vector: '0.5' } }),
    tr('timely.anchor', { record_id: clinic.record_id, version: 1, words: '下周\n三', on: today(), yearly: false }),
    tr('timely.anchor', { record_id: clinic.record_id, version: 1, words: 'x'.repeat(41), on: today(), yearly: false }),
    tr('timely.anchor', { record_id: clinic.record_id, version: 1, words: '下周三', on: today(), yearly: 'no' }),
    tr('timely.quiet', { quiet_id: randomUUID(), about_record_id: null, said_record_id: clinic.record_id, until: null, rule: 'never' }),
    tr('timely.remind', { record_id: clinic.record_id }), { ...r0, version: 'meaning-local.0' }, { ...r0, version: 'timely-local.1' }]) {
    fails(await call(bad), 'INVALID_REQUEST', null);
  }
  assert.deepEqual([sends, transport.traces.length], [0, 0]);
  await run(call, anchor(clinic, '下周三'));
  const forge = change => timely({ fetchImpl: t => async (url, init) => {
    const real = await t.fetch(url, init), body = change(JSON.parse(await real.text())), text = JSON.stringify(body), headers = new Headers(real.headers);
    headers.set('content-length', String(Buffer.byteLength(text)));
    const forged = new Response(text, { status: 200, headers }); Object.defineProperty(forged, 'url', { value: url }); return forged;
  } });
  const ghost = { record_id: F.id(901), version: 1, cues: [{ type: 'date', words: '明天', on: addDays(today(), 1), days_away: 1 }], brought_up: [], standing: 'basis', tone: 'plain' };
  const moment = i => ({ moment_id: F.id(950 + i), kind: 'reminder', at: `2026-01-0${9 - i}T00:00:00.000Z`, reaction: null });
  const each = f => b => ({ ...b, data: { ...b.data, candidates: b.data.candidates.map(f) } });
  for (const [change, req] of [
    [each(x => ({ ...x, cues: x.cues.map(y => ({ ...y, days_away: y.days_away + 1 })) })), () => candidates()], // Inconsistent date.
    [each(x => ({ ...x, cues: [...x.cues, { type: 'meaning', score: 0.9 }] })), () => candidates()], // Meaning not asked for.
    [each(x => ({ ...x, decision: 'remind_now' })), () => candidates()], // A verdict field.
    [each(({ standing, ...x }) => x), () => candidates()], // Standing missing.
    [each(x => ({ ...x, standing: 'taboo' })), () => candidates()],
    [each(({ tone, ...x }) => x), () => candidates()], // Tone missing.
    [each(x => ({ ...x, tone: 'kidding' })), () => candidates()],
    [each(x => ({ ...x, brought_up: [0, 1, 2, 3].map(moment) })), () => candidates()], // More than three.
    [b => ({ ...b, data: { ...b.data, candidates: [...b.data.candidates, ghost] } }), () => candidates()], // Out of order.
    [b => ({ ...b, data: { quiet: { quiet_id: F.id(960), until: null }, candidates: b.data.candidates } }), () => candidates()],
    [b => ({ ...b, data: { ...b.data, anchor: { ...b.data.anchor, on: addDays(b.data.anchor.on, 1) } } }), () => anchor(clinic, '下周三')],
    [b => ({ ...b, request_id: randomUUID() }), () => candidates()]]) {
    const r = await req(); fails(await (await forge(change)).call(r), 'INTEGRITY_ERROR', r);
  }
  await admin().query("UPDATE pi15_control.sessions SET state='revoked' WHERE issuer=$1 AND session_id=$2", [issuer, S.sessionA]);
  const revoked = await candidates(); fails(await call(revoked), 'UNAUTHENTICATED', revoked);
  await cleanBindings();
});

test('TM10 boundary: only cues and quiets writable, nobody by default, internals unreachable, no verdict columns', async () => {
  const q = async (sql, params) => (await admin().query(sql, params)).rows[0].v;
  for (const t of ['pi14_core.items', 'pi14_core.revisions', 'pi16_core.revision_metadata', 'pi14_core.grants',
    'pi1_memory_rpc_control_v1.meaning_vectors', 'pi1_memory_rpc_control_v1.moments', 'pi1_memory_rpc_control_v1.moment_reactions',
    'pi1_memory_rpc_control_v1.tensions', 'pi1_memory_rpc_control_v1.used_keys']) {
    for (const priv of ['INSERT', 'UPDATE', 'DELETE']) {
      assert.equal(await q('SELECT has_table_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_timely_v1', t, priv]), false, t + priv);
    }
  }
  for (const t of ['timely_anchors', 'timely_quiets']) {
    for (const priv of ['SELECT', 'INSERT', 'UPDATE', 'DELETE']) {
      assert.equal(await q('SELECT has_table_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_gateway_v1', 'pi1_memory_rpc_control_v1.' + t, priv]), false, t + priv);
    }
  }
  const columns = t => q(`SELECT array_agg(column_name::text ORDER BY column_name) AS v FROM information_schema.columns
    WHERE table_schema='pi1_memory_rpc_control_v1' AND table_name=$1`, [t]);
  assert.deepEqual(await columns('timely_anchors'), ['anchored_at', 'anchored_by_client', 'on_date', 'owner_id', 'record_id', 'version', 'words', 'yearly']);
  assert.deepEqual(await columns('timely_quiets'), ['about_record_id', 'lifted_at', 'lifted_by_record_id', 'owner_id', 'quiet_id', 'said_record_id', 'set_at', 'state', 'until']);
  for (const fn of ['pi1_memory_rpc_private_v1.apply_timely(jsonb)',
    'pi1_memory_rpc_private_v1.user_words(uuid,uuid)', 'pi1_memory_rpc_private_v1.timely_eligible(uuid,uuid,date)',
    'pi1_memory_rpc_private_v1.standing(uuid,uuid)', 'pi1_memory_rpc_private_v1.tone_now(uuid,uuid)']) {
    assert.equal(await q('SELECT has_function_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_gateway_v1', fn, 'EXECUTE']), false, fn);
  }
  assert.equal(await q("SELECT has_function_privilege('pi1_memory_rpc_timely_v1','pi1_memory_rpc_private_v1.tone_now(uuid,uuid)','EXECUTE') AS v"), true);
  assert.equal(await q("SELECT count(*)::integer AS v FROM pi14_core.grants WHERE 'timely'=ANY(actions)"), 0);
  assert.deepEqual([...RPC_TIMELY_PROFILE.operations], ['timely.anchor', 'timely.candidates', 'timely.quiet', 'timely.lift', 'timely.quiets']);
});
