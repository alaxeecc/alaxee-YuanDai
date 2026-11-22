import { test as nodeTest, before, beforeEach, after } from 'node:test';
import assert from 'node:assert/strict';
import { randomUUID, randomBytes, createSecretKey } from 'node:crypto';
import { start, reset, networkDenials, origin, issuer, subjects, gatewayToken, apiKey, clients, F, S } from './sql-fixtures.mjs';
import { installWrite, setWritePolicy, writeBridge } from './write-sql-fixtures.mjs';
import { installRecall, recallBridge, recallMarkedBridge } from './recall-sql-fixtures.mjs';
import { createRecallMarkedRpcBackend } from './recall-marked-rpc-backend.mjs';
import { RECALL_MARKED_VERSION, validateRecallMarkedExchange } from './recall-marked-request.mjs';
import { installTension, tensionBridge } from './tension-sql-fixtures.mjs';
import { installMoment, momentBridge } from './moment-sql-fixtures.mjs';
import { createTensionRpcBackend } from './tension-rpc-backend.mjs';
import { TENSION_VERSION, validateTensionExchange } from './tension-request.mjs';
import { createMomentRpcBackend } from './moment-rpc-backend.mjs';
import { MOMENT_VERSION, validateMomentExchange } from './moment-request.mjs';
import { installMeaning, meaningBridge } from './meaning-sql-fixtures.mjs';
import { installTimely, timelyBridge } from './timely-sql-fixtures.mjs';
import { installCorrection, correctionBridge } from './correction-sql-fixtures.mjs';
import { requestContextA } from '../../contracts/identity/read-api-fixtures.mjs';
import { createWriteFingerprinter } from '../../contracts/memory-api/idempotency/fingerprint.mjs';
import { createMemoryApiClient } from '../../clients/memory-api/client.mjs';
import { createWriteRpcBackend } from './write-rpc-backend.mjs';
import { createRecallRpcBackend } from './recall-rpc-backend.mjs';
import { createCorrectionRpcBackend, RPC_CORRECTION_PROFILE } from './correction-rpc-backend.mjs';
import { validateCorrectionExchange, CORRECTION_VERSION } from './correction-request.mjs';
import { createMeaningRpcBackend } from './meaning-rpc-backend.mjs';
import { MEANING_VERSION, encodeVector, validateMeaningExchange } from './meaning-request.mjs';
import { createTimelyRpcBackend } from './timely-rpc-backend.mjs';
import { TIMELY_VERSION, validateTimelyExchange } from './timely-request.mjs';
import { addDays } from './timely-cues.mjs';
import { createReadRpcHttpServer } from './rpc-http-host.mjs';
import { bridge as clientBridge } from './http-client-bridge-fixture.mjs';

// "Memory cannot be deleted, only corrected by later memory; the correcting is memory too." When the user negates
// something ("忘了外卖那件事吧", "不是那样的"), nothing is hidden or deleted and nothing becomes taboo: the memory is still
// remembered and may be told; it is only no longer a basis for judgement. The negation and its words are kept as well.
// Correction backend (actual SDK, ES256) -> TEST-ONLY SDK/PG bridge -> fresh PostgreSQL 17 over its own Unix socket.
const test = (name, fn) => nodeTest(name, { timeout: 20000 }, fn);
const authority = 'memory.synthetic.invalid', serviceOrigin = 'https://' + authority;
const key = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign', 'verify']);
const publicKey = { ...await crypto.subtle.exportKey('jwk', key.publicKey), kid: 'correction-rpc-sql', alg: 'ES256', use: 'sig' };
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
async function corrector({ fetchImpl } = {}) {
  const transport = correctionBridge(db);
  const backend = await createCorrectionRpcBackend({ origin, enabled: true, fetchImpl: fetchImpl ? fetchImpl(transport) : transport.fetch, identity, credentials });
  return { backend, transport, call: async r => backend.dispatch(Buffer.from(JSON.stringify(r)), 'Bearer ' + await token()) };
}
const said = (title, payload, observedAt, changes = {}) => ({ domain: 'engineering', kind: 'fact', title, payload,
  scope: structuredClone(requestContextA.scope), source_refs: [], claimed_basis: 'user_stated', observed_at: observedAt,
  valid_from: null, valid_until: null, ...changes });
let keyN = 0;
const wreq = (operation, body) => ({ api_version: '0.1', request_id: randomUUID(), operation, context: structuredClone(requestContextA),
  body, idempotency_key: 'synthetic-correction-key-' + String(++keyN).padStart(4, '0') });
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
const cr = (operation, body) => ({ version: CORRECTION_VERSION, request_id: randomUUID(), operation, context: structuredClone(requestContextA), body });
const negate = (about, words, { id = randomUUID(), version = about.version } = {}) =>
  cr('correction.record', { correction_id: id, about_record_id: about.record_id, version, said_record_id: words.record_id });
const withdraw = (id, words) => cr('correction.withdraw', { correction_id: id, said_record_id: words.record_id });
const of = (...ms) => cr('correction.of', { record_ids: ms.map(m => m.record_id) });
const history = (limit = 20) => cr('correction.list', { limit });
function deepFrozen(value) {
  return value === null || typeof value !== 'object' || (Object.isFrozen(value) && Object.values(value).every(deepFrozen));
}
function ok(r, reply) {
  assert.equal(reply.status, 'ok', JSON.stringify(reply)); assert(validateCorrectionExchange(r, reply)); assert(deepFrozen(reply));
  assert.equal(reply.request_id, r.request_id); return reply.data;
}
const run = async (call, r) => ok(r, await call(r));
function fails(reply, code, r) {
  assert.deepEqual(reply, { version: CORRECTION_VERSION, request_id: r?.request_id ?? null, operation: r?.operation ?? null,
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
const at = '2026-05-10T08:00:00.000Z';
const life = {
  meh: said('你说过：这家外卖味道一般', { words: '这家外卖味道一般', situation: '吃晚饭时' }, at),
  forget: said('你说过：忘了外卖那件事吧', { words: '忘了外卖那件事吧' }, at),
  notSo: said('你说过：不是那样的，那天只是我心情不好', { words: '不是那样的，那天只是我心情不好' }, at),
  back: said('你说过：其实那家外卖确实一般', { words: '其实那家外卖确实一般' }, at),
};
before(async () => {
  db = await start();
  await installWrite(db); await installRecall(db); await installTension(db); await installMoment(db); await installMeaning(db);
  await installTimely(db); await installCorrection(db);
  console.log('CORRECTION_RPC_SQL_META ' + JSON.stringify({ engine: db.cluster.engine, ...db.cluster.settings, surface: CORRECTION_VERSION,
    transport: 'correction backend/SDK + in-process SDK/PG bridge + fresh PG Unix socket; memories via official client',
    operations: RPC_CORRECTION_PROFILE.operations, postgrest_running: false, http_listener: false, cloud_run: false }));
});
beforeEach(async () => { await reset(db); await setWritePolicy(db); });
after(async () => { if (db) await db.close(); assert.equal(networkDenials(), 0); console.log('CORRECTION_RPC_SQL_NETWORK_DENIALS 0'); });

test('CR01 "忘了外卖那件事吧": no longer a basis, yet nothing is hidden or deleted, and the negation is remembered too', async () => {
  await grant('recall', 'correct');
  const w = await writer(), { call } = await corrector();
  const meh = await save(w, life.meh), forget = await save(w, life.forget);
  const before = { epochs: await epochs(), revisions: await count('pi14_core.revisions') };
  const n = negate(meh, forget), made = await run(call, n);
  assert.deepEqual([made.created, made.correction.state, made.correction.applies, made.correction.said_record_id, made.correction.about_version],
    [true, 'on', true, forget.record_id, 1]);
  const s = await run(call, of(meh, forget));
  assert.deepEqual(s.records.map(x => [x.record_id, x.standing, x.corrections.length]), [[meh.record_id, 'negated', 1], [forget.record_id, 'basis', 0]]);
  assert.deepEqual(s.records[0].corrections[0], made.correction);
  // Not taboo: the negated memory is recalled exactly as it was, and the words of the negation are memory as well.
  for (const m of [meh, forget]) {
    const got = await recall(m.record_id);
    assert.equal(got.status, 'ok'); assert.deepEqual([got.data.item.version, got.data.item.payload], [1, m.record.payload]);
  }
  assert.deepEqual({ epochs: await epochs(), revisions: await count('pi14_core.revisions') }, before); // Nothing changed.
  const again = negate(meh, forget, { id: n.body.correction_id }); assert.equal((await run(call, again)).created, false);
  const notSo = await save(w, life.notSo);
  const other = negate(meh, notSo, { id: n.body.correction_id }); fails(await call(other), 'VERSION_CONFLICT', other);
  const second = await run(call, negate(meh, notSo)); // Saying it again is another experience, also kept.
  const all = (await run(call, history())).corrections;
  assert.deepEqual(all.map(c => c.correction_id), [second.correction.correction_id, n.body.correction_id]);
  for (let i = 0; i < 18; i++) await run(call, negate(meh, notSo)); // Storage bound: 20 corrections per memory.
  const tooMany = negate(meh, notSo); fails(await call(tooMany), 'VERSION_CONFLICT', tooMany);
  assert.equal(await count('pi1_memory_rpc_control_v1.corrections'), 20);
  await cleanBindings();
});

test('CR02 only your own later words negate, only what is remembered, only with the Grant; a changed memory is not what you negated', async () => {
  await grant('recall', 'correct', 'review'); await enrollReview();
  const w = await writer(), { call } = await corrector();
  const early = await save(w, life.forget), meh = await save(w, life.meh);
  const guess = await save(w, said('推测：你不喜欢这家外卖', { guess: true }, null, { claimed_basis: 'inferred' }));
  const unconfirmed = await save(w, said('推测：你在节食', { guess: true }, null, { claimed_basis: 'inferred' }));
  await review(w, guess.record_id, 1, 'confirm'); // Even a confirmed AI guess is not your words.
  const later = await save(w, life.notSo);
  for (const [r, code] of [[negate(meh, early), 'FORBIDDEN'], // Said before the memory: earlier never corrects later.
    [negate(meh, meh), 'FORBIDDEN'], [negate(meh, { record_id: guess.record_id }), 'FORBIDDEN'],
    [negate(unconfirmed, early), 'FORBIDDEN'], [negate({ record_id: F.itemB, version: 1 }, later), 'NOT_FOUND'], // An unconfirmed guess: CR15.
    [negate(meh, { record_id: unconfirmed.record_id }), 'NOT_FOUND'], [negate(meh, later, { version: 2 }), 'VERSION_CONFLICT']]) {
    fails(await call(r), code, r);
  }
  assert.equal(await count('pi1_memory_rpc_control_v1.corrections'), 0);
  // A confirmed guess may itself be negated by your words.
  const g = await run(call, negate({ record_id: guess.record_id, version: 2 }, later)); assert.equal(g.correction.applies, true);
  // Both sides need the Grant: the memory negated, and the words that negate it ('correct' denied for preferences).
  const prefMemory = await save(w, said('你说过：我喜欢辣的', { words: '我喜欢辣的' }, at, { kind: 'preference' }));
  const prefWords = await save(w, said('你说过：其实不太能吃辣', { words: '其实不太能吃辣' }, at, { kind: 'preference' }));
  const factWords = await save(w, said('你说过：辣的那件事不是那样的', { words: '辣的那件事不是那样的' }, at));
  await admin().query("INSERT INTO pi14_core.grants SELECT owner_id,$1,actor_id,scope_id,'deny',state,ARRAY['correct'],domains,ARRAY['preference'],sensitivities,purpose,destination_id,valid_from,valid_until FROM pi14_core.grants WHERE grant_id=$2", [F.extra, F.grantA]);
  for (const r of [negate(prefMemory, factWords), negate(meh, prefWords)]) fails(await call(r), 'FORBIDDEN', r);
  await admin().query('DELETE FROM pi14_core.grants WHERE grant_id=$1', [F.extra]);
  await revoke('correct');
  for (const r of [negate(meh, later), of(meh), history()]) {
    const reply = await call(r);
    if (r.operation === 'correction.list') assert.deepEqual(ok(r, reply).corrections, []);
    else fails(reply, r.operation === 'correction.of' ? 'NOT_FOUND' : 'FORBIDDEN', r);
  }
  await cleanBindings();
});

test('CR03 you may change your mind again, in later words: the negation is withdrawn and both stay in the story', async () => {
  await grant('recall', 'correct');
  const w = await writer(), { call } = await corrector();
  const meh = await save(w, life.meh), oldWords = await save(w, life.back), forget = await save(w, life.forget);
  const n = negate(meh, forget); await run(call, n);
  const tooEarly = withdraw(n.body.correction_id, oldWords); fails(await call(tooEarly), 'FORBIDDEN', tooEarly);
  const ghost = withdraw(randomUUID(), oldWords); fails(await call(ghost), 'NOT_FOUND', ghost);
  const back = await save(w, said('你说过：其实那家外卖确实一般，之前说得对', { words: '其实那家外卖确实一般，之前说得对' }, at));
  const wd = withdraw(n.body.correction_id, back), done = await run(call, wd);
  assert.deepEqual([done.changed, done.correction.state, done.correction.applies, done.correction.withdrawn_by_record_id], [true, 'withdrawn', false, back.record_id]);
  assert.equal((await run(call, withdraw(n.body.correction_id, back))).changed, false);
  const notSo = await save(w, life.notSo);
  const conflict = withdraw(n.body.correction_id, notSo); fails(await call(conflict), 'VERSION_CONFLICT', conflict);
  const s = (await run(call, of(meh))).records[0];
  assert.deepEqual([s.standing, s.corrections.map(c => [c.state, c.said_record_id, c.withdrawn_by_record_id])],
    ['basis', [['withdrawn', forget.record_id, back.record_id]]]);
  const resend = await run(call, negate(meh, forget, { id: n.body.correction_id })); // A resend tells the truth.
  assert.deepEqual([resend.created, resend.correction.state], [false, 'withdrawn']);
  await cleanBindings();
});

test('CR04 a negation binds the version it negated: when you revise the memory, the new version stands on its own', async () => {
  await grant('recall', 'correct');
  const w = await writer(), { call } = await corrector();
  const meh = await save(w, life.meh), forget = await save(w, life.forget);
  await run(call, negate(meh, forget));
  const v2 = await revise(w, meh, said('你说过：这家外卖的汤其实不错', { words: '这家外卖的汤其实不错' }, at));
  const s = (await run(call, of(meh))).records[0];
  assert.deepEqual([s.version, s.standing, s.corrections.map(c => [c.about_version, c.applies])], [v2.version, 'basis', [[1, false]]]);
  const stale = negate(meh, forget); fails(await call(stale), 'VERSION_CONFLICT', stale);
  const later = await save(w, life.notSo);
  await run(call, negate({ record_id: meh.record_id, version: v2.version }, later));
  assert.equal((await run(call, of(meh))).records[0].standing, 'negated');
  assert.equal(await count('pi14_core.revisions WHERE record_id=$1', [meh.record_id]), 2); // Every version kept.
  await cleanBindings();
});

test('CR05 a negation resting on words you rejected ("I never said that") no longer applies; the story still shows it', async () => {
  await grant('recall', 'correct', 'review'); await enrollReview();
  const w = await writer(), { call } = await corrector();
  const meh = await save(w, life.meh), forget = await save(w, life.forget);
  const n = negate(meh, forget); await run(call, n);
  await review(w, forget.record_id, 1, 'reject');
  const s = (await run(call, of(meh))).records[0];
  assert.deepEqual([s.standing, s.corrections.map(c => [c.correction_id, c.state, c.applies, c.said_record_id])],
    ['basis', [[n.body.correction_id, 'on', false, null]]]);
  assert.equal((await run(call, history())).corrections.length, 1);
  await cleanBindings();
});

test('CR06 a rejected AI guess is part of the story too: told, with when you rejected it, never as a basis', async () => {
  await grant('recall', 'correct', 'review'); await enrollReview();
  const w = await writer(), { call } = await corrector();
  const guess = await save(w, said('推测：你在节食', { guess: true }, null, { claimed_basis: 'inferred' }));
  // An unreviewed guess: its story may be told too (nothing negated it yet; "不是" in chat would, CR15).
  assert.deepEqual((await run(call, of(guess))).records.map(x => [x.standing, x.rejected_at, x.corrections]), [['basis', null, []]]);
  const reviewed = await review(w, guess.record_id, 1, 'reject');
  const s = (await run(call, of(guess))).records[0];
  assert.deepEqual([s.version, s.standing, s.corrections], [reviewed.version ?? s.version, 'negated', []]);
  assert.match(s.rejected_at, /^\d{4}-\d\d-\d\dT/);
  await cleanBindings();
});

test('CR07 the same negation arriving twice at once is stored once', async () => {
  await grant('recall', 'correct');
  const w = await writer(), a = await corrector(), b = await corrector();
  const meh = await save(w, life.meh), forget = await save(w, life.forget);
  const id = randomUUID(), r1 = negate(meh, forget, { id }), r2 = negate(meh, forget, { id });
  const [x, y] = await Promise.all([a.call(r1), b.call(r2)]);
  assert.deepEqual([ok(r1, x).created, ok(r2, y).created].sort(), [false, true]);
  assert.equal(await count('pi1_memory_rpc_control_v1.corrections'), 1);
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

test('CR08 nothing is deleted: were a memory tombstoned, every correction about it or by its words would stay; it cannot be deleted', async () => {
  await grant('recall', 'correct');
  const w = await writer(), { call } = await corrector();
  const meh = await save(w, life.meh), forget = await save(w, life.forget);
  const n = negate(meh, forget); await run(call, n);
  const back = await save(w, said('你说过：其实那家外卖确实一般，之前说得对', { words: '其实那家外卖确实一般，之前说得对' }, at));
  await run(call, withdraw(n.body.correction_id, back));
  const read = rows('corrections'), before = await read();
  assert.deepEqual(before[0].map(c => [c.said_record_id, c.withdrawn_by_record_id]), [[forget.record_id, back.record_id]]);
  for (const m of [meh, forget, back]) await nothingGoes(m.record_id, ['corrections'], read, before); // About, said by, withdrawn by.
  await noEraser('pi1_memory_rpc_corrector_v1', ['corrections'], 'pi1_memory_rpc_private_v1.erase_corrections()');
  assert.equal((await admin().query("SELECT count(*)::integer AS v FROM pg_roles WHERE rolname='pi1_memory_rpc_correction_eraser_v1'")).rows[0].v, 0);
  await cleanBindings();
});

test('CR09 backend: disabled by default, strict before sending, never reports a forged reply as success', async () => {
  await grant('recall', 'correct');
  let sends = 0;
  const off = await createCorrectionRpcBackend({ origin, identity, credentials, fetchImpl: async () => { sends++; throw new Error('no'); } });
  const r0 = history(); fails(await off.dispatch(Buffer.from(JSON.stringify(r0)), 'Bearer ' + await token()), 'UNAVAILABLE', r0);
  const w = await writer(), { call, transport } = await corrector();
  const meh = await save(w, life.meh), forget = await save(w, life.forget);
  const id = meh.record_id;
  for (const bad of [cr('correction.of', { record_ids: [id, id] }), cr('correction.of', { record_ids: [] }),
    cr('correction.of', { record_ids: Array.from({ length: 21 }, () => randomUUID()) }), cr('correction.list', { limit: 21 }),
    cr('correction.record', { correction_id: randomUUID(), about_record_id: id, version: 1, said_record_id: forget.record_id, hide: true }),
    cr('correction.delete', { record_id: id }), cr('correction.record', { correction_id: randomUUID(), about_record_id: id, version: 0, said_record_id: forget.record_id }),
    { ...r0, version: 'timely-local.0' }, { ...r0, version: 'correction-local.0' }, cr('correction.rejected', { limit: 5 }),
    cr('correction.rejected', { record_id: null, limit: 0 }), cr('correction.rejected', { record_id: null, limit: 21 }),
    cr('correction.rejected', { record_id: 'diet', limit: 1 }), cr('correction.rejected', { record_id: null, limit: 1, include: 'all' }),
    cr('correction.same', { link_id: randomUUID(), record_id: id, version: 1, same_as_record_id: id })]) {
    fails(await call(bad), 'INVALID_REQUEST', null);
  }
  assert.deepEqual([sends, transport.traces.length], [0, 0]);
  await run(call, negate(meh, forget));
  const forge = change => corrector({ fetchImpl: t => async (url, init) => {
    const real = await t.fetch(url, init), body = change(JSON.parse(await real.text())), text = JSON.stringify(body), headers = new Headers(real.headers);
    headers.set('content-length', String(Buffer.byteLength(text)));
    const forged = new Response(text, { status: 200, headers }); Object.defineProperty(forged, 'url', { value: url }); return forged;
  } });
  const story = f => b => ({ ...b, data: { records: b.data.records.map(f) } });
  const fake = { correction_id: F.id(970), about_record_id: id, about_version: 1, about_guess: false, said_record_id: null, state: 'on', applies: true,
    made_at: '2026-01-01T00:00:00.000Z', withdrawn_at: null, withdrawn_by_record_id: null };
  for (const [change, req] of [
    [story(s => ({ ...s, standing: 'basis' })), () => of(meh)], // A negated memory passed off as a basis.
    [story(s => ({ ...s, standing: 'negated', corrections: [] })), () => of(forget)], // A basis passed off as negated.
    [story(s => ({ ...s, hidden: true })), () => of(meh)], // A verdict / hiding field.
    [story(s => ({ ...s, corrections: [...s.corrections, fake] })), () => of(meh)], // Out of order.
    [story(s => ({ ...s, corrections: s.corrections.map(c => ({ ...c, about_version: 2 })) })), () => of(meh)],
    // correction-local.2: a negation of YOUR words never applies to a later version; whether it was a guess is told.
    [story(s => ({ ...s, version: 2 })), () => of(meh)],
    [story(s => ({ ...s, corrections: s.corrections.map(({ about_guess: _, ...c }) => c) })), () => of(meh)],
    [story(s => ({ ...s, corrections: s.corrections.map(c => ({ ...c, about_guess: 'no' })) })), () => of(meh)],
    [b => ({ ...b, data: { records: [...b.data.records].reverse() } }), () => of(forget, meh)], // Not in the order asked.
    // correction-local.3: what a guess is the same as is told, and checked.
    [story(({ same_as: _, ...s }) => s), () => of(meh)],
    [story(s => ({ ...s, same_as: [{ record_id: null, link_id: null, made_at: null, holds: true }] })), () => of(forget)], // Held back, said basis.
    [story(s => ({ ...s, same_as: [{ record_id: F.id(971), link_id: null, made_at: null, holds: false }] })), () => of(meh)], // A repeat always holds.
    [story(s => ({ ...s, same_as: [{ record_id: F.id(971), link_id: F.id(972), made_at: null, holds: true }] })), () => of(meh)],
    [story(s => ({ ...s, same_as: [{ record_id: s.record_id, link_id: F.id(972), made_at: '2026-01-01T00:00:00.000Z', holds: true }] })), () => of(meh)],
    [story(s => ({ ...s, same_as: [{ record_id: F.id(971), link_id: null, made_at: null, holds: true },
      { record_id: F.id(973), link_id: F.id(972), made_at: '2026-01-01T00:00:00.000Z', holds: true }] })), () => of(meh)], // Links first.
    [story(s => ({ ...s, same_as: [{ record_id: F.id(971), link_id: F.id(974), made_at: '2026-01-02T00:00:00.000Z', holds: true },
      { record_id: F.id(973), link_id: F.id(972), made_at: '2026-01-01T00:00:00.000Z', holds: true }] })), () => of(meh)], // Oldest link first.
    [story(s => ({ ...s, same_as: [{ record_id: F.id(971), link_id: null, made_at: null, holds: true },
      { record_id: F.id(971), link_id: null, made_at: null, holds: true }] })), () => of(meh)], // Twice.
    [b => ({ ...b, data: { ...b.data, correction: { ...b.data.correction, applies: false } } }), () => negate(meh, forget)],
    [b => ({ ...b, request_id: randomUUID() }), () => history()]]) {
    const r = req(); fails(await (await forge(change)).call(r), 'INTEGRITY_ERROR', r);
  }
  { // A new link always holds (you said no, and have not confirmed it since); every field answers the request.
    const guessOf = t => said(t, { guess: t }, null, { kind: 'preference', claimed_basis: 'inferred' });
    const d = await save(w, guessOf('推测：你不爱早起')), no = await save(w, said('你说过：不是', { words: '不是' }, at));
    await run(call, negate(d, no));
    // The forge changes only the reply: each link is really made, so each attempt links a new guess.
    const link = async i => { const g = await save(w, guessOf('推测：你早上起不来' + i));
      return cr('correction.same', { link_id: randomUUID(), record_id: g.record_id, version: 1, same_as_record_id: d.record_id }); };
    let i = 0;
    const L = f => b => ({ ...b, data: { ...b.data, link: f(b.data.link) } });
    for (const change of [L(x => ({ ...x, holds: false })), L(x => ({ ...x, same_as_record_id: F.id(975) })), L(x => ({ ...x, record_version: 2 })),
      L(x => ({ ...x, link_id: F.id(976) })), L(({ holds: _, ...x }) => x), b => ({ ...b, data: { ...b.data, hidden: true } })]) {
      const r = await link(++i); fails(await (await forge(change)).call(r), 'INTEGRITY_ERROR', r);
    }
  }
  // The database checks the ids itself, not trusting the device (a replay straight to the database).
  const direct = async (operation, body) => {
    const forged = structuredClone(transport.traces.at(-1).args);
    forged.p_request = { ...forged.p_request, request_id: randomUUID(), operation, body };
    return JSON.parse(await (await transport.fetch(origin + RPC_CORRECTION_PROFILE.path, { method: 'POST', redirect: 'error',
      headers: { 'content-profile': RPC_CORRECTION_PROFILE.schema, authorization: 'Bearer ' + gatewayToken, apikey: apiKey },
      body: JSON.stringify(forged) })).text());
  };
  assert.equal((await direct('correction.of', { record_ids: [id] })).status, 'ok'); // The direct path itself works...
  for (const body of [{ record_ids: [id, id] }, { record_ids: Array.from({ length: 21 }, () => randomUUID()) }, { record_ids: [] }]) {
    assert.deepEqual((await direct('correction.of', body)).error, { code: 'INVALID_REQUEST', retryable: false }); // ...but not these.
  }
  assert.equal((await direct('correction.rejected', { record_id: null, limit: 1 })).status, 'ok');
  for (const oldVersion of ['correction-local.1', 'correction-local.2']) { // Versions before "about_guess" / "same_as": refused by the database itself.
    const forged = structuredClone(transport.traces.at(-1).args);
    forged.p_request = { ...forged.p_request, version: oldVersion, request_id: randomUUID() };
    const old = JSON.parse(await (await transport.fetch(origin + RPC_CORRECTION_PROFILE.path, { method: 'POST', redirect: 'error',
      headers: { 'content-profile': RPC_CORRECTION_PROFILE.schema, authorization: 'Bearer ' + gatewayToken, apikey: apiKey },
      body: JSON.stringify(forged) })).text());
    assert.deepEqual([old.status, old.error], ['error', { code: 'INVALID_REQUEST', retryable: false }]);
  }
  for (const body of [{ record_id: null, limit: 21 }, { record_id: 'diet', limit: 1 }, { limit: 1 }, { record_id: null, limit: 1, include: 'all' }]) {
    assert.deepEqual((await direct('correction.rejected', body)).error, { code: 'INVALID_REQUEST', retryable: false });
  }
  await admin().query("UPDATE pi15_control.sessions SET state='revoked' WHERE issuer=$1 AND session_id=$2", [issuer, S.sessionA]);
  const revoked = history(); fails(await call(revoked), 'UNAUTHENTICATED', revoked);
  await cleanBindings();
});

test('CR10 boundary: only corrections writable (never deletable), nobody by default, internals unreachable', async () => {
  const q = async (sql, params) => (await admin().query(sql, params)).rows[0].v;
  for (const t of ['pi14_core.items', 'pi14_core.revisions', 'pi16_core.revision_metadata', 'pi14_core.grants',
    'pi1_memory_rpc_control_v1.review_records', 'pi1_memory_rpc_control_v1.meaning_vectors', 'pi1_memory_rpc_control_v1.moments',
    'pi1_memory_rpc_control_v1.timely_anchors', 'pi1_memory_rpc_control_v1.timely_quiets', 'pi1_memory_rpc_control_v1.tensions', 'pi14_core.scopes']) {
    for (const priv of ['INSERT', 'UPDATE', 'DELETE']) {
      assert.equal(await q('SELECT has_table_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_corrector_v1', t, priv]), false, t + priv);
    }
  }
  for (const priv of ['SELECT', 'INSERT', 'UPDATE', 'DELETE']) {
    assert.equal(await q('SELECT has_table_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_gateway_v1', 'pi1_memory_rpc_control_v1.corrections', priv]), false, priv);
  }
  for (const col of ['owner_id', 'correction_id', 'about_record_id', 'about_version', 'said_record_id', 'made_at', 'made_by_client']) {
    assert.equal(await q('SELECT has_column_privilege($1,$2,$3,$4) AS v', ['pi1_memory_rpc_corrector_v1', 'pi1_memory_rpc_control_v1.corrections', col, 'UPDATE']), false, col);
  }
  const columns = await q(`SELECT array_agg(column_name::text ORDER BY column_name) AS v FROM information_schema.columns
    WHERE table_schema='pi1_memory_rpc_control_v1' AND table_name='corrections'`);
  assert.deepEqual(columns, ['about_record_id', 'about_version', 'correction_id', 'made_at', 'made_by_client', 'owner_id', 'said_record_id',
    'state', 'withdrawn_at', 'withdrawn_by_record_id']);
  for (const fn of ['pi1_memory_rpc_private_v1.apply_correction(jsonb)',
    'pi1_memory_rpc_private_v1.correcting_words(uuid,uuid)', 'pi1_memory_rpc_private_v1.correctable(uuid,uuid)']) {
    assert.equal(await q('SELECT has_function_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_gateway_v1', fn, 'EXECUTE']), false, fn);
  }
  assert.equal(await q("SELECT count(*)::integer AS v FROM pi14_core.grants WHERE 'correct'=ANY(actions)"), 0);
  assert.deepEqual([...RPC_CORRECTION_PROFILE.operations], ['correction.record', 'correction.withdraw', 'correction.of', 'correction.list',
    'correction.rejected', 'correction.same']);
  // correction-local.3: "the same as one you said no to" is only ever added -- never changed or deleted; nobody else touches it.
  for (const [role, priv, may] of [['pi1_memory_rpc_corrector_v1', 'SELECT', true], ['pi1_memory_rpc_corrector_v1', 'INSERT', true],
    ['pi1_memory_rpc_corrector_v1', 'UPDATE', false], ['pi1_memory_rpc_corrector_v1', 'DELETE', false], ['pi1_memory_rpc_corrector_v1', 'TRUNCATE', false],
    ['pi1_memory_rpc_gateway_v1', 'SELECT', false], ['pi1_memory_rpc_gateway_v1', 'INSERT', false], ['pi1_memory_rpc_executor_v1', 'SELECT', false]]) {
    assert.equal(await q('SELECT has_table_privilege($1,$2,$3) AS v', [role, 'pi1_memory_rpc_control_v1.guess_links', priv]), may, role + priv);
  }
  assert.deepEqual(await q(`SELECT array_agg(column_name::text ORDER BY column_name) AS v FROM information_schema.columns
    WHERE table_schema='pi1_memory_rpc_control_v1' AND table_name='guess_links'`),
    ['link_id', 'made_at', 'made_by_client', 'owner_id', 'record_id', 'record_version', 'same_as_record_id']);
  assert.equal(await q(`SELECT count(*)::integer AS v FROM pg_constraint WHERE conrelid='pi1_memory_rpc_control_v1.guess_links'::regclass
    AND contype='f' AND confdeltype<>'a'`), 0); // No cascade: what a link points to cannot be deleted from under it.
  assert.equal(await q(`SELECT count(*)::integer AS v FROM pg_trigger WHERE tgrelid='pi1_memory_rpc_control_v1.guess_links'::regclass AND NOT tgisinternal`), 0);
  for (const fn of ['pi1_memory_rpc_private_v1.guess_no_at(uuid,uuid)', 'pi1_memory_rpc_private_v1.repeats(uuid,uuid)',
    'pi1_memory_rpc_private_v1.said_no_before(uuid,uuid)', 'pi1_memory_rpc_private_v1.same_as_document(uuid,uuid)', 'pi1_memory_rpc_private_v1.readable(uuid,uuid)']) {
    for (const role of ['pi1_memory_rpc_gateway_v1', 'public']) {
      assert.equal(await q('SELECT has_function_privilege($1,$2,$3) AS v', [role, fn, 'EXECUTE']), false, role + fn);
    }
  }
  assert.equal(await q('SELECT has_function_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_gateway_v1',
    'pi16_private.document(pi14_core.items,pi14_core.revisions,pi14_core.scopes,pi16_core.revision_metadata)', 'EXECUTE']), false);
});

test('CR11 every memory handed out says whether it is still a basis: a negated one is still found and offered, marked negated', async () => {
  await grant('recall', 'correct', 'review', 'meaning', 'timely'); await enrollReview();
  await admin().query("INSERT INTO pi1_memory_rpc_control_v1.meaning_models VALUES ('synthetic-unit@3',3) ON CONFLICT DO NOTHING");
  const side = async (create, bridge) => {
    const transport = bridge(db), backend = await create({ origin, enabled: true, fetchImpl: transport.fetch, identity, credentials });
    return async r => backend.dispatch(Buffer.from(JSON.stringify(r)), 'Bearer ' + await token());
  };
  const env = v => (operation, body) => ({ version: v, request_id: randomUUID(), operation, context: structuredClone(requestContextA), body });
  const nr = env(MEANING_VERSION), tr = env(TIMELY_VERSION);
  const sure = async (send, validate, r) => {
    const reply = await send(r); assert.equal(reply.status, 'ok', JSON.stringify(reply)); assert(validate(r, reply)); return reply.data;
  };
  const w = await writer(), { call } = await corrector();
  const finder = await side(createMeaningRpcBackend, meaningBridge), soon = await side(createTimelyRpcBackend, timelyBridge);
  // A time you said ("明天") is only ever read from your own words in that memory.
  const meh = await save(w, said('你说过：明天再点那家外卖试试', { words: '明天再点那家外卖试试' }, at)), forget = await save(w, life.forget);
  for (const [m, v] of [[meh, [1, 0, 0]], [forget, [0, 1, 0]]]) {
    await sure(finder, validateMeaningExchange, nr('meaning.index', { record_id: m.record_id, version: 1, model_id: 'synthetic-unit@3', vector: encodeVector(v) }));
  }
  const day = new Date().toISOString().slice(0, 10);
  await sure(soon, validateTimelyExchange, tr('timely.anchor', { record_id: meh.record_id, version: 1, words: '明天', on: addDays(day, 1), yearly: false }));
  const look = async () => ({
    found: Object.fromEntries((await sure(finder, validateMeaningExchange, nr('meaning.search',
      { model_id: 'synthetic-unit@3', vector: encodeVector([1, 0, 0]), limit: 5 }))).matches.map(x => [x.record_id, x.standing])),
    offered: (await sure(soon, validateTimelyExchange, tr('timely.candidates', { today: day, horizon_days: 14, limit: 10, meaning: null })))
      .candidates.map(x => [x.record_id, x.standing]),
  });
  const expect = (mehStanding) => ({ found: { [meh.record_id]: mehStanding, [forget.record_id]: 'basis' }, offered: [[meh.record_id, mehStanding]] });
  assert.deepEqual(await look(), expect('basis'));
  const n = negate(meh, forget); await run(call, n);
  assert.deepEqual(await look(), expect('negated')); // Still found and still offered (not taboo); only no longer a basis.
  // Told without the 'correct' Grant too: hiding it would let a negated memory be used as a basis.
  await revoke('correct'); assert.deepEqual(await look(), expect('negated')); await grant('correct');
  const back = await save(w, life.back); await run(call, withdraw(n.body.correction_id, back));
  assert.deepEqual(await look(), expect('basis')); // You changed your mind again.
  const notSo = await save(w, life.notSo); await run(call, negate(meh, notSo));
  assert.deepEqual(await look(), expect('negated'));
  await review(w, notSo.record_id, 1, 'reject'); // "I never said that": the negation resting on it no longer applies.
  assert.deepEqual(await look(), expect('basis'));
  const may = async (role, fn = 'pi1_memory_rpc_private_v1.standing(uuid,uuid)') =>
    (await admin().query("SELECT has_function_privilege($1,$2,'EXECUTE') AS v", [role, fn])).rows[0].v;
  assert.deepEqual([await may('pi1_memory_rpc_meaning_v1'), await may('pi1_memory_rpc_timely_v1'), await may('pi1_memory_rpc_gateway_v1')],
    [true, true, false]); // Replaced in place: the two surfaces keep asking; the gateway never can.
  await cleanBindings();
});

test('CR12 what you rejected can be told in full: the guess as it was, when you rejected it, and that it is no basis', async () => {
  await grant('recall', 'correct', 'review'); await enrollReview();
  const w = await writer(), { call } = await corrector();
  const guess = (title, why) => save(w, said(title, { guess: why }, null, { claimed_basis: 'inferred' }));
  const diet = await guess('推测：你在节食', '晚饭只点沙拉'), gym = await guess('推测：你最近在健身', '常提到跑步');
  const pending = await guess('推测：你不爱吃辣', '没点辣的'), kept = await guess('推测：你喜欢安静', '常说想一个人待着');
  const rejected = (record_id = null, limit = 20) => cr('correction.rejected', { record_id, limit });
  assert.deepEqual((await run(call, rejected())).rejected, []); // An unreviewed guess is not memory yet.
  const r1 = await review(w, diet.record_id, 1, 'reject'), r2 = await review(w, gym.record_id, 1, 'reject');
  await review(w, kept.record_id, 1, 'confirm');
  const marks = async () => [await epochs(), await count('pi1_memory_rpc_control_v1.review_records'), await count('pi14_core.revisions')];
  const meh = await save(w, life.meh), before = await marks();
  const all = (await run(call, rejected())).rejected;
  assert.deepEqual(new Set(all.map(g => g.record_id)), new Set([diet.record_id, gym.record_id])); // Not the confirmed, not the pending.
  for (const [m, r] of [[diet, r1], [gym, r2]]) {
    const g = all.find(x => x.record_id === m.record_id);
    assert.deepEqual([g.version, g.standing, g.memory.lifecycle_state, g.memory.assertion_basis, g.memory.title, g.memory.payload],
      [r.version, 'negated', 'rejected', 'inferred', m.record.title, m.record.payload]); // Exactly as it was guessed.
    assert.equal(g.rejected_at, (await run(call, of(m))).records[0].rejected_at); // The same moment the story tells.
  }
  assert.deepEqual((await run(call, rejected(null, 1))).rejected, [all[0]]); // Most recent rejection first.
  assert.deepEqual((await run(call, rejected(diet.record_id, 1))).rejected, [all.find(g => g.record_id === diet.record_id)]);
  for (const id of [pending.record_id, kept.record_id, randomUUID(), F.itemB]) {
    const r = rejected(id); fails(await call(r), 'NOT_FOUND', r); // Only what you rejected, only your own.
  }
  // Told, yet still no basis: not recalled as memory, never usable as your words.
  assert.equal((await recall(diet.record_id)).error.code, 'NOT_FOUND');
  const asWords = negate(meh, diet);
  fails(await call(asWords), 'NOT_FOUND', asWords);
  assert.deepEqual(await marks(), before); // Telling changed nothing.
  // The same Grants as the rest of the story: 'correct' and 'read'.
  for (const action of ['correct', 'read']) {
    await revoke(action);
    assert.deepEqual((await run(call, rejected())).rejected, []);
    const one = rejected(diet.record_id); fails(await call(one), 'NOT_FOUND', one);
    await grant(action);
  }
  // A rejected memory whose review decision is missing is corruption, not an empty answer.
  const row = (await admin().query('SELECT to_jsonb(v) AS r FROM pi1_memory_rpc_control_v1.review_records v WHERE owner_id=$1 AND record_id=$2', [F.ownerA, gym.record_id])).rows[0].r;
  await admin().query('DELETE FROM pi1_memory_rpc_control_v1.review_records WHERE owner_id=$1 AND record_id=$2', [F.ownerA, gym.record_id]);
  const broken = rejected(); fails(await call(broken), 'INTEGRITY_ERROR', broken);
  await admin().query('INSERT INTO pi1_memory_rpc_control_v1.review_records SELECT * FROM jsonb_populate_record(NULL::pi1_memory_rpc_control_v1.review_records,$1)', [row]);
  // A forged reply is never reported as success.
  const forge = change => corrector({ fetchImpl: t => async (url, init) => {
    const real = await t.fetch(url, init), body = change(JSON.parse(await real.text())), text = JSON.stringify(body), headers = new Headers(real.headers);
    headers.set('content-length', String(Buffer.byteLength(text)));
    const forged = new Response(text, { status: 200, headers }); Object.defineProperty(forged, 'url', { value: url }); return forged;
  } });
  const each = fn => b => ({ ...b, data: { rejected: b.data.rejected.map(fn) } });
  for (const [change, req] of [
    [each(g => ({ ...g, standing: 'basis' })), () => rejected()], // A rejected guess passed off as a basis.
    [each(g => ({ ...g, memory: { ...g.memory, lifecycle_state: 'active' } })), () => rejected()], // ...or as accepted.
    [each(g => ({ ...g, memory: { ...g.memory, record_id: randomUUID() } })), () => rejected()],
    [each(g => ({ ...g, memory: { ...g.memory, version: g.version + 1 } })), () => rejected()],
    [each(g => ({ ...g, memory: { ...g.memory, verdict: 'wrong' } })), () => rejected()], // Not a 0.1 item.
    [each(g => ({ ...g, hidden: true })), () => rejected()],
    [b => ({ ...b, data: { rejected: [...b.data.rejected].reverse() } }), () => rejected()], // Not most recent first.
    [b => ({ ...b, data: { rejected: [] } }), () => rejected(diet.record_id)], // Asked about one, told none.
    [b => ({ ...b, data: { rejected: [...b.data.rejected, ...b.data.rejected] } }), () => rejected(diet.record_id, 2)]]) {
    const r = req(); fails(await (await forge(change)).call(r), 'INTEGRITY_ERROR', r);
  }
  await cleanBindings();
});

test('CR13 a question and a moment say it too: a side, an answer or a reply you negated is still told, marked negated', async () => {
  await grant('recall', 'correct', 'ask', 'moment');
  const side = async (create, bridge) => {
    const transport = bridge(db), backend = await create({ origin, enabled: true, fetchImpl: transport.fetch, identity, credentials });
    return async r => backend.dispatch(Buffer.from(JSON.stringify(r)), 'Bearer ' + await token());
  };
  const env = v => (operation, body) => ({ version: v, request_id: randomUUID(), operation, context: structuredClone(requestContextA), body });
  const tq = env(TENSION_VERSION), mq = env(MOMENT_VERSION);
  const sure = async (send, validate, r) => {
    const reply = await send(r); assert.equal(reply.status, 'ok', JSON.stringify(reply)); assert(validate(r, reply)); return reply.data;
  };
  const w = await writer(), { call } = await corrector();
  const ask = await side(createTensionRpcBackend, tensionBridge), note = await side(createMomentRpcBackend, momentBridge);
  const meh = await save(w, life.meh), tasty = await save(w, said('你说过：那家外卖其实挺好吃', { words: '那家外卖其实挺好吃' }, at));
  const tid = randomUUID(), mid = randomUUID();
  await sure(ask, validateTensionExchange, tq('tension.raise', { tension_id: tid, record_ids: [meh.record_id, tasty.record_id], question: '你说外卖一般，又说挺好吃？' }));
  const why = await save(w, said('你说过：那天换了厨师', { words: '那天换了厨师' }, at));
  await sure(ask, validateTensionExchange, tq('tension.resolve', { tension_id: tid, outcome: 'answered', answer_record_id: why.record_id }));
  await sure(note, validateMomentExchange, mq('moment.record', { moment_id: mid, kind: 'suggestion', text: '要不要再点那家外卖？', about_record_ids: [meh.record_id] }));
  const nah = await save(w, said('你说过：别提了，烦', { words: '别提了，烦' }, at));
  await sure(note, validateMomentExchange, mq('moment.react', { moment_id: mid, reaction: { type: 'words', record_id: nah.record_id } }));
  const look = async () => {
    const t = (await sure(ask, validateTensionExchange, tq('tension.list', { record_id: null }))).tensions[0];
    const m = (await sure(note, validateMomentExchange, mq('moment.list', { about_record_id: null, kind: null }))).moments[0];
    return { sides: Object.fromEntries(t.record_ids.map((id, i) => [id, t.record_standing[i]])), answer: t.answer_standing,
      about: m.about_standing, reply: m.reactions.map(r => r.standing) };
  };
  const expect = (mehS, whyS, nahS) => ({ sides: { [meh.record_id]: mehS, [tasty.record_id]: 'basis' }, answer: whyS, about: [mehS], reply: [nahS] });
  assert.deepEqual(await look(), expect('basis', 'basis', 'basis'));
  const n = negate(meh, await save(w, life.forget)); await run(call, n);
  assert.deepEqual(await look(), expect('negated', 'basis', 'basis')); // Still told; only no longer a basis.
  await run(call, negate(why, await save(w, said('你说过：其实不是换厨师，是我那天没胃口', { words: '其实不是换厨师，是我那天没胃口' }, at))));
  await run(call, negate(nah, await save(w, said('你说过：其实那次没生气', { words: '其实那次没生气' }, at))));
  assert.deepEqual(await look(), expect('negated', 'negated', 'negated')); // Not taken as how you feel any more.
  await revoke('correct'); assert.deepEqual(await look(), expect('negated', 'negated', 'negated')); await grant('correct');
  await run(call, withdraw(n.body.correction_id, await save(w, life.back)));
  assert.deepEqual(await look(), expect('basis', 'negated', 'negated')); // You changed your mind again.
  const may = async role => (await admin().query("SELECT has_function_privilege($1,'pi1_memory_rpc_private_v1.standing(uuid,uuid)','EXECUTE') AS v", [role])).rows[0].v;
  assert.deepEqual([await may('pi1_memory_rpc_asker_v1'), await may('pi1_memory_rpc_momenter_v1'), await may('pi1_memory_rpc_gateway_v1')], [true, true, false]);
  await cleanBindings();
});

test('CR14 the marked recall says it too: a memory you negated is still recalled, whole, marked negated; the 0.1 recall is unchanged', async () => {
  await grant('recall', 'correct', 'review'); await enrollReview();
  const transport = recallMarkedBridge(db), backend = await createRecallMarkedRpcBackend({ origin, enabled: true, fetchImpl: transport.fetch, identity, credentials });
  const rm = (operation, body) => ({ version: RECALL_MARKED_VERSION, request_id: randomUUID(), operation, context: structuredClone(requestContextA), body });
  const sure = async r => {
    const reply = await backend.dispatch(Buffer.from(JSON.stringify(r)), 'Bearer ' + await token());
    assert.equal(reply.status, 'ok', JSON.stringify(reply)); assert(validateRecallMarkedExchange(r, reply)); return reply.data;
  };
  const w = await writer(), { call } = await corrector();
  const meh = await save(w, life.meh), forget = await save(w, life.forget);
  const look = async () => {
    const found = (await sure(rm('knowledge.search', { query: '外卖', filter: { states: ['active', 'candidate'] }, page: { limit: 10, cursor: null } }))).items;
    const one = (await sure(rm('knowledge.get', { record_id: meh.record_id }))).item;
    const plain = await recall(meh.record_id); assert.equal(plain.status, 'ok', JSON.stringify(plain));
    assert.deepEqual(one.memory, plain.data.item); // The memory itself is the same whole record the 0.1 recall gives.
    assert.equal(Object.hasOwn(plain.data.item, 'standing'), false);
    return { found: Object.fromEntries(found.map(e => [e.memory.record_id, e.standing])), one: one.standing };
  };
  const expect = mehS => ({ found: { [meh.record_id]: mehS, [forget.record_id]: 'basis' }, one: mehS });
  assert.deepEqual(await look(), expect('basis'));
  const n = negate(meh, forget); await run(call, n);
  assert.deepEqual(await look(), expect('negated')); // Still recalled, in full; only no longer a basis.
  await revoke('correct'); assert.deepEqual(await look(), expect('negated')); await grant('correct');
  const back = await save(w, life.back); await run(call, withdraw(n.body.correction_id, back));
  assert.deepEqual((await look()).one, 'basis'); // You changed your mind again.
  const notSo = await save(w, life.notSo); await run(call, negate(meh, notSo));
  assert.deepEqual((await look()).one, 'negated');
  await review(w, notSo.record_id, 1, 'reject'); // "I never said that": the negation resting on it no longer applies.
  assert.deepEqual((await look()).one, 'basis');
  const may = async role => (await admin().query("SELECT has_function_privilege($1,'pi1_memory_rpc_private_v1.standing(uuid,uuid)','EXECUTE') AS v", [role])).rows[0].v;
  assert.deepEqual([await may('pi1_memory_rpc_recaller_v1'), await may('pi1_memory_rpc_gateway_v1')], [true, false]); // Replaced in place.
  await cleanBindings();
});

test('CR15 "不是" in chat counts for a guess you never confirmed: no longer a basis, not rejected, holds through rewordings; only you lift it', async () => {
  await grant('recall', 'correct', 'review'); await enrollReview();
  const w = await writer(), { call } = await corrector();
  const guessOf = (title, extra = {}) => said(title, { guess: title }, null, { kind: 'preference', claimed_basis: 'inferred', ...extra });
  const early = await save(w, said('你说过：周一早上真难熬', { words: '周一早上真难熬' }, at));
  const guess = await save(w, guessOf('推测：你不爱早起')), other = await save(w, guessOf('推测：你不喝咖啡'));
  const no = await save(w, said('你说过：不是，我其实挺喜欢早起的', { words: '不是，我其实挺喜欢早起的' }, at));
  const state = async m => (await admin().query('SELECT lifecycle_state AS s FROM pi14_core.items WHERE record_id=$1', [m.record_id])).rows[0].s;
  const marks = async () => [await epochs(), await count('pi1_memory_rpc_control_v1.review_records'), await count('pi14_core.revisions'), await state(guess)];
  const before = await marks();
  for (const [r, code] of [[negate(guess, early), 'FORBIDDEN'], // Words said before the guess never deny it.
    [negate(guess, { record_id: other.record_id }), 'NOT_FOUND'], // Another guess is not your words.
    [negate(guess, no, { version: 2 }), 'VERSION_CONFLICT']]) fails(await call(r), code, r);
  const n = negate(guess, no), made = await run(call, n);
  assert.deepEqual([made.created, made.correction.state, made.correction.applies, made.correction.about_version, made.correction.about_guess,
    made.correction.said_record_id], [true, 'on', true, 1, true, no.record_id]);
  assert.deepEqual((await run(call, of(guess))).records.map(x => [x.standing, x.rejected_at, x.corrections.length]), [['negated', null, 1]]);
  // A correction, not a review: the guess is still waiting (not rejected), nothing is changed or deleted, no review is made.
  assert.deepEqual(await marks(), before);
  assert.equal((await run(call, negate(guess, no, { id: n.body.correction_id }))).created, false);
  // Rewording a guess you denied does not make it new; nor does relabelling whose it is.
  const v2 = await revise(w, guess, guessOf('推测：你不太爱早起'));
  const v3 = await revise(w, { record_id: guess.record_id, version: v2.version }, said('你说过：我不爱早起', { words: '我不爱早起' }, at));
  const s3 = (await run(call, of(guess))).records[0];
  assert.deepEqual([s3.version, s3.standing, s3.corrections.map(c => [c.about_version, c.about_guess, c.applies])], [v3.version, 'negated', [[1, true, true]]]);
  // Your later words lift it; both stay in the story.
  const back = await save(w, said('你说过：好吧，其实我确实不爱早起', { words: '好吧，其实我确实不爱早起' }, at));
  await run(call, withdraw(n.body.correction_id, back));
  assert.deepEqual((await run(call, of(guess))).records.map(x => [x.standing, x.corrections.map(c => c.state)]), [['basis', ['withdrawn']]]);
  // Confirming it yourself in review AFTER saying "不是" is your later decision: a basis again, and a later rewording
  // does not bring the old "不是" back. Rejecting it in review instead: negated, as always.
  const coffee = await save(w, said('你说过：没有，我每天都喝咖啡', { words: '没有，我每天都喝咖啡' }, at));
  const c = negate(other, coffee); await run(call, c);
  const confirmed = await review(w, other.record_id, 1, 'confirm');
  assert.deepEqual((await run(call, of(other))).records.map(x => [x.version, x.standing, x.corrections.map(y => y.applies)]), [[confirmed.version, 'basis', [false]]]);
  await revise(w, { record_id: other.record_id, version: confirmed.version }, guessOf('推测：你可能不喝美式'));
  assert.equal((await run(call, of(other))).records[0].standing, 'basis');
  const tea = await save(w, guessOf('推测：你不爱喝茶'));
  const notTea = await save(w, said('你说过：我挺爱喝茶的', { words: '我挺爱喝茶的' }, at));
  await run(call, negate(tea, notTea)); await review(w, tea.record_id, 1, 'reject');
  const st = (await run(call, of(tea))).records[0];
  assert.deepEqual([st.standing, typeof st.rejected_at, st.corrections.length], ['negated', 'string', 1]);
  // A guess you confirmed BEFORE saying "不是": rewording it while it waits again does not escape your "不是".
  const quiet = await save(w, guessOf('推测：你喜欢安静')), q2 = await review(w, quiet.record_id, 1, 'confirm');
  const loud = await save(w, said('你说过：不是，我喜欢热闹', { words: '不是，我喜欢热闹' }, at));
  await run(call, negate({ record_id: quiet.record_id, version: q2.version }, loud));
  await revise(w, { record_id: quiet.record_id, version: q2.version }, guessOf('推测：你可能喜欢安静一点'));
  assert.equal((await run(call, of(quiet))).records[0].standing, 'negated');
  // Your own words negated: told as not a guess (it binds exactly its version, CR04).
  const meh = await save(w, life.meh), forget = await save(w, life.forget);
  assert.equal((await run(call, negate(meh, forget))).correction.about_guess, false);
  // Only your own guesses still waiting, only what you may read, in their valid time, only with the Grant.
  const late = await save(w, guessOf('推测：你怕冷')), warm = await save(w, said('你说过：我一点都不怕冷', { words: '我一点都不怕冷' }, at));
  const foreign = negate({ record_id: F.itemB, version: 1 }, warm); fails(await call(foreign), 'NOT_FOUND', foreign);
  const already = negate({ record_id: tea.record_id, version: 2 }, warm); fails(await call(already), 'NOT_FOUND', already); // Rejected: done.
  const old = await save(w, guessOf('推测：你那年不爱出门', { valid_from: '2020-01-01T00:00:00.000Z', valid_until: '2021-01-01T00:00:00.000Z' }));
  const stale = negate(old, warm); fails(await call(stale), 'NOT_FOUND', stale); // Outside its valid time.
  const hidden = await save(w, guessOf('推测：你在存钱', { domain: 'personal' }));
  const hush = await save(w, said('你说过：没有，我没在存钱', { words: '没有，我没在存钱' }, at));
  await admin().query("INSERT INTO pi14_core.grants SELECT owner_id,$1,actor_id,scope_id,'deny',state,ARRAY['read'],ARRAY['personal'],kinds,sensitivities,purpose,destination_id,valid_from,valid_until FROM pi14_core.grants WHERE grant_id=$2", [F.extra, F.grantA]);
  const unread = negate(hidden, hush); fails(await call(unread), 'NOT_FOUND', unread); // Not readable: not deniable here.
  await admin().query('DELETE FROM pi14_core.grants WHERE grant_id=$1', [F.extra]);
  assert.equal((await run(call, negate(hidden, hush))).correction.applies, true); // ...and readable again, it is.
  // Your own words still waiting are not a "guess" to deny: without the 'recall' Grant they are not reachable at all.
  const swim = await save(w, said('你说过：我想学游泳', { words: '我想学游泳' }, at));
  const nah = await save(w, said('你说过：算了，不学游泳了', { words: '算了，不学游泳了' }, at)); await review(w, nah.record_id, 1, 'confirm');
  await revoke('recall');
  const notGuess = negate(swim, { record_id: nah.record_id }); fails(await call(notGuess), 'NOT_FOUND', notGuess);
  await grant('recall');
  await revoke('correct');
  const denied = negate(late, warm); fails(await call(denied), 'FORBIDDEN', denied);
  await cleanBindings();
});

test('CR16 "说过不是的，别换个说法再来": a guess that is the same as one you said no to is negated too -- word for word by itself, otherwise once linked; only you lift it', async () => {
  await grant('recall', 'correct', 'review'); await enrollReview();
  const w = await writer(), { call } = await corrector();
  const guessOf = (title, extra = {}) => said(title, { guess: title }, null, { kind: 'preference', claimed_basis: 'inferred', ...extra });
  const same = (g, d, { id = randomUUID(), version = g.version } = {}) =>
    cr('correction.same', { link_id: id, record_id: g.record_id, version, same_as_record_id: d.record_id });
  const story = async m => (await run(call, of(m))).records[0];
  const early = await save(w, guessOf('推测：你不爱早起'));
  const no = await save(w, said('你说过：不是，我其实挺喜欢早起的', { words: '不是，我其实挺喜欢早起的' }, at));
  const n = negate(early, no); await run(call, n); // You said no to "你不爱早起" in chat.
  // Proposed again word for word: recognised by itself, no link needed. Nothing is changed or deleted.
  const again = await save(w, guessOf('推测：你不爱早起')), reworded = await save(w, guessOf('推测：你早上起不来'));
  const marks = async () => [await epochs(), await count('pi1_memory_rpc_control_v1.review_records'), await count('pi14_core.revisions'),
    (await admin().query("SELECT count(*)::integer AS n FROM pi14_core.items WHERE lifecycle_state='candidate'")).rows[0].n];
  const before = await marks();
  assert.deepEqual(await story(again), { record_id: again.record_id, version: 1, standing: 'negated', rejected_at: null, corrections: [],
    same_as: [{ record_id: early.record_id, link_id: null, made_at: null, holds: true }] });
  // Said differently ("你早上起不来"): the partner's judgement records that it is the same thing.
  assert.deepEqual([(await story(reworded)).standing, (await story(reworded)).same_as], ['basis', []]);
  const l = same(reworded, early), made = await run(call, l);
  assert.deepEqual([made.created, made.link.holds, made.link.record_version, made.link.same_as_record_id], [true, true, 1, early.record_id]);
  const s1 = await story(reworded);
  assert.deepEqual([s1.standing, s1.same_as], ['negated', [{ record_id: early.record_id, link_id: l.body.link_id, made_at: made.link.made_at, holds: true }]]);
  assert.deepEqual(await marks(), before); // A link changes no memory and makes no review.
  // A word-for-word repeat that is also linked is told once, as the link.
  const twice = await save(w, guessOf('推测：你不爱早起')), lt = same(twice, early), mt = await run(call, lt);
  assert.deepEqual((await story(twice)).same_as, [{ record_id: early.record_id, link_id: lt.body.link_id, made_at: mt.link.made_at, holds: true }]);
  // Rejected in review: negated by that; not told as a repeat.
  const thrice = await save(w, guessOf('推测：你不爱早起')); await review(w, thrice.record_id, 1, 'reject');
  const s5 = await story(thrice); assert.deepEqual([s5.standing, s5.rejected_at === null, s5.same_as], ['negated', false, []]);
  // Never silently replaced, never twice.
  assert.equal((await run(call, same(reworded, early, { id: l.body.link_id }))).created, false);
  const tea = await save(w, guessOf('推测：你爱喝茶')); // Two identical guesses you never said no to: nothing to repeat.
  const tea2 = await save(w, guessOf('推测：你爱喝茶'));
  assert.deepEqual([(await story(tea2)).standing, (await story(tea2)).same_as], ['basis', []]);
  for (const [r, code] of [[same(reworded, early), 'VERSION_CONFLICT'], // Already linked.
    [same(tea2, tea), 'FORBIDDEN'], // You never said no to "你爱喝茶".
    [same(tea2, reworded), 'FORBIDDEN'], // A link points at your own no, not at another link.
    [same(tea2, early, { version: 2 }), 'VERSION_CONFLICT'],
    [same({ record_id: F.itemB, version: 1 }, early), 'NOT_FOUND'], [same(tea2, { record_id: F.itemB }), 'NOT_FOUND']]) fails(await call(r), code, r);
  const self = same(tea2, tea2); fails(await call(self), 'INVALID_REQUEST', null);
  // Your own words you negated are not a guess you said no to.
  const meh = await save(w, life.meh), forget = await save(w, life.forget); await run(call, negate(meh, forget));
  const words = same(tea2, meh); fails(await call(words), 'FORBIDDEN', words);
  // Only a guess still waiting can be linked.
  const kept = await save(w, guessOf('推测：你喜欢安静')); await review(w, kept.record_id, 1, 'confirm');
  const done = same({ record_id: kept.record_id, version: 2 }, early); fails(await call(done), 'NOT_FOUND', done);
  // You confirm the word-for-word repeat yourself afterwards: your later decision, a basis again.
  const yes = await review(w, again.record_id, 1, 'confirm');
  assert.deepEqual([(await story(again)).standing, (await story(again)).same_as], ['basis', []]);
  // Reworded and back again word for word (waiting for review once more): you confirmed it after your no, so it stays a basis.
  const away = await revise(w, { record_id: again.record_id, version: yes.version }, guessOf('推测：你可能不爱早起'));
  const home = await revise(w, { record_id: again.record_id, version: away.version }, guessOf('推测：你不爱早起'));
  assert.deepEqual([(await story(again)).version, (await story(again)).standing, (await story(again)).same_as], [home.version, 'basis', []]);
  // A linked guess you then reject in review: negated by that; the link is no longer what holds it back.
  const late = await save(w, guessOf('推测：你爱睡懒觉')); await run(call, same(late, early));
  await review(w, late.record_id, 1, 'reject');
  const s4 = await story(late);
  assert.deepEqual([s4.standing, s4.rejected_at === null, s4.same_as.map(e => e.holds)], ['negated', false, [false]]);
  // Reworded again while waiting: still the same thing you said no to.
  const v2 = await revise(w, reworded, guessOf('推测：你早上总是起不来'));
  assert.deepEqual([(await story(reworded)).version, (await story(reworded)).standing], [v2.version, 'negated']);
  // A guess you rejected in review counts too; your confirming the new guess yourself afterwards lifts it.
  const dog = await save(w, guessOf('推测：你怕狗')); await review(w, dog.record_id, 1, 'reject');
  const reused = same({ record_id: reworded.record_id, version: v2.version }, dog, { id: l.body.link_id });
  fails(await call(reused), 'VERSION_CONFLICT', reused); // The same link id with other content is never silently replaced.
  const dog2 = await save(w, guessOf('推测：你见了狗就躲')), ld = same(dog2, dog); await run(call, ld);
  assert.equal((await story(dog2)).standing, 'negated');
  const ok2 = await review(w, dog2.record_id, 1, 'confirm');
  const s2 = await story(dog2);
  assert.deepEqual([s2.version, s2.standing, s2.same_as.map(e => [e.link_id, e.holds])], [ok2.version, 'basis', [[ld.body.link_id, false]]]);
  // Reworded after your confirmation (waiting again): your later decision still stands.
  const dog3 = await revise(w, { record_id: dog2.record_id, version: ok2.version }, guessOf('推测：你见了狗会绕着走'));
  assert.deepEqual([(await story(dog2)).version, (await story(dog2)).standing], [dog3.version, 'basis']);
  // Confirmed BEFORE you said no to the other one: your no is the later word, so a link does hold it back.
  const cat = await save(w, guessOf('推测：你见了猫就躲')), okCat = await review(w, cat.record_id, 1, 'confirm');
  const catY = await save(w, guessOf('推测：你怕猫'));
  await run(call, negate(catY, await save(w, said('你说过：不是，我不怕猫', { words: '不是，我不怕猫' }, at))));
  const cat2 = await revise(w, { record_id: cat.record_id, version: okCat.version }, guessOf('推测：你一见猫就躲开'));
  const lc = await run(call, same({ record_id: cat.record_id, version: cat2.version }, catY));
  assert.deepEqual([lc.created, lc.link.holds, (await story(cat)).standing], [true, true, 'negated']);
  // Confirmed AFTER your no: a new link cannot override your later decision.
  const fox = await save(w, guessOf('推测：你怕狐狸')); await review(w, fox.record_id, 1, 'reject');
  const fox2 = await save(w, guessOf('推测：你躲着狐狸')), okFox = await review(w, fox2.record_id, 1, 'confirm');
  const fox3 = await revise(w, { record_id: fox2.record_id, version: okFox.version }, guessOf('推测：你总躲着狐狸'));
  const lf = same({ record_id: fox2.record_id, version: fox3.version }, fox); fails(await call(lf), 'FORBIDDEN', lf);
  // Your later words take back the "不是": neither the repeat nor the linked guess is held back any more (the link stays).
  const back = await save(w, said('你说过：好吧，我确实不爱早起', { words: '好吧，我确实不爱早起' }, at));
  await run(call, withdraw(n.body.correction_id, back));
  assert.deepEqual([(await story(again)).standing, (await story(again)).same_as], ['basis', []]);
  assert.deepEqual([(await story(reworded)).standing, (await story(reworded)).same_as.map(e => e.holds)], ['basis', [false]]);
  // An earlier guess you cannot read now is not pointed to, but your no still counts.
  const save1 = await save(w, guessOf('推测：你在存钱', { domain: 'personal' }));
  const nope = await save(w, said('你说过：没有，我没在存钱', { words: '没有，我没在存钱' }, at)); await run(call, negate(save1, nope));
  const save2 = await save(w, guessOf('推测：你最近很节省')); await run(call, same(save2, save1));
  await admin().query("INSERT INTO pi14_core.grants SELECT owner_id,$1,actor_id,scope_id,'deny',state,ARRAY['read'],ARRAY['personal'],kinds,sensitivities,purpose,destination_id,valid_from,valid_until FROM pi14_core.grants WHERE grant_id=$2", [F.extra, F.grantA]);
  const s3 = await story(save2);
  assert.deepEqual([s3.standing, s3.same_as.map(e => [e.record_id, e.holds])], ['negated', [[null, true]]]);
  await admin().query('DELETE FROM pi14_core.grants WHERE grant_id=$1', [F.extra]);
  // May not correct "personal" things: neither link such a guess, nor link to such an earlier one.
  await admin().query("INSERT INTO pi14_core.grants SELECT owner_id,$1,actor_id,scope_id,'deny',state,ARRAY['correct'],ARRAY['personal'],kinds,sensitivities,purpose,destination_id,valid_from,valid_until FROM pi14_core.grants WHERE grant_id=$2", [F.extra, F.grantA]);
  const g5 = await save(w, guessOf('推测：你最近在攒钱')), p5 = await save(w, guessOf('推测：你在省钱', { domain: 'personal' }));
  for (const r of [same(g5, save1), same(p5, catY)]) fails(await call(r), 'FORBIDDEN', r); // (Your no to "你怕猫" still holds.)
  await admin().query('DELETE FROM pi14_core.grants WHERE grant_id=$1', [F.extra]);
  await revoke('correct');
  const denied = same(tea2, early); fails(await call(denied), 'FORBIDDEN', denied);
  await cleanBindings();
});
