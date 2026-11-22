import { test as nodeTest, before, beforeEach, after } from 'node:test';
import assert from 'node:assert/strict';
import { randomUUID, randomBytes, createSecretKey } from 'node:crypto';
import { setTimeout as delay } from 'node:timers/promises';
import { start, reset, networkDenials, origin, issuer, subjects, gatewayToken, apiKey, clients, F, S } from './sql-fixtures.mjs';
import { installWrite, setWritePolicy, writeBridge } from './write-sql-fixtures.mjs';
import { installRecall, recallBridge } from './recall-sql-fixtures.mjs';
import { installTension, tensionBridge } from './tension-sql-fixtures.mjs';
import { search as readSearch, requestContextA } from '../../contracts/identity/read-api-fixtures.mjs';
import { createWriteFingerprinter } from '../../contracts/memory-api/idempotency/fingerprint.mjs';
import { createMemoryApiClient } from '../../clients/memory-api/client.mjs';
import { createWriteRpcBackend } from './write-rpc-backend.mjs';
import { createRecallRpcBackend } from './recall-rpc-backend.mjs';
import { createTensionRpcBackend, RPC_TENSION_PROFILE } from './tension-rpc-backend.mjs';
import { validateTensionExchange, TENSION_VERSION, TENSION_SUGGESTED_DEFAULTS } from './tension-request.mjs';
import { createReadRpcHttpServer } from './rpc-http-host.mjs';
import { bridge as clientBridge } from './http-client-bridge-fixture.mjs';

// "Two things you said seem to disagree -> ask gently -> your explanation becomes a new memory." (tension-local.1: when and
// how often to ask is the companion's judgement; only the irreversible-trust floors are enforced.)
// Memories are saved/recalled through the official client + restricted host + write/recall backends; questions go
// through the LOCAL tension backend (actual SDK, ES256) -> TEST-ONLY SDK/PG bridge -> fresh PostgreSQL 17 over its own
// Unix socket and observed COMMIT. Detecting the disagreement (the model's job) is simulated by the test.
const test = (name, fn) => nodeTest(name, { timeout: 10000 }, fn);
const authority = 'memory.synthetic.invalid', serviceOrigin = 'https://' + authority;
const key = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign', 'verify']);
const publicKey = { ...await crypto.subtle.exportKey('jwk', key.publicKey), kid: 'tension-rpc-sql', alg: 'ES256', use: 'sig' };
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
async function memory() {
  const w = clientFor(await createWriteRpcBackend({ origin, enabled: true, fetchImpl: writeBridge(db).fetch, identity, fingerprinter, credentials }));
  const rc = clientFor(await createRecallRpcBackend({ origin, enabled: true, fetchImpl: recallBridge(db).fetch, identity, credentials }));
  return { w, rc };
}
async function asker({ hooks = {}, fetchImpl } = {}) {
  const transport = tensionBridge(db, hooks);
  const backend = await createTensionRpcBackend({ origin, enabled: true, fetchImpl: fetchImpl ? fetchImpl(transport) : transport.fetch, identity, credentials });
  return { backend, transport, call: async (r, accessToken) => backend.dispatch(Buffer.from(JSON.stringify(r)), 'Bearer ' + (accessToken ?? await token())) };
}
const said = (title, payload, observedAt, changes = {}) => ({ domain: 'engineering', kind: 'fact', title, payload,
  scope: structuredClone(requestContextA.scope), source_refs: [], claimed_basis: 'user_stated', observed_at: observedAt,
  valid_from: null, valid_until: null, ...changes });
let keyN = 0;
const wreq = (operation, body) => ({ api_version: '0.1', request_id: randomUUID(), operation, context: structuredClone(requestContextA),
  body, idempotency_key: 'synthetic-tension-key-' + String(++keyN).padStart(4, '0') });
async function save(w, record) {
  const r = wreq('knowledge.propose', { record }), reply = await w.dispatch(r, { accessToken: await token() });
  assert.equal(reply.status, 'ok', JSON.stringify(reply)); return reply.data;
}
async function review(w, id, decision, expected = 1) {
  const r = wreq('knowledge.review', { record_id: id, expected_version: expected, decision }), reply = await w.dispatch(r, { accessToken: await token() });
  assert.equal(reply.status, 'ok', JSON.stringify(reply)); return reply.data;
}
const tr = (operation, body) => ({ version: TENSION_VERSION, request_id: randomUUID(), operation, context: structuredClone(requestContextA), body });
const raise = (ids, question = '你之前不是说超爱香菜吗？', tension_id = randomUUID()) => tr('tension.raise', { tension_id, record_ids: ids, question });
const answer = (tid, aid) => tr('tension.resolve', { tension_id: tid, outcome: 'answered', answer_record_id: aid });
const dismiss = tid => tr('tension.resolve', { tension_id: tid, outcome: 'dismissed' });
const noReply = tid => tr('tension.resolve', { tension_id: tid, outcome: 'unanswered' });
const list = (rid = null) => tr('tension.list', { record_id: rid });
function deepFrozen(value) {
  return value === null || typeof value !== 'object' || (Object.isFrozen(value) && Object.values(value).every(deepFrozen));
}
function ok(r, reply) {
  assert.equal(reply.status, 'ok', JSON.stringify(reply)); assert(validateTensionExchange(r, reply)); assert(deepFrozen(reply));
  assert.equal(reply.request_id, r.request_id); return reply.data;
}
function fails(reply, code, r) {
  assert.deepEqual(reply, { version: TENSION_VERSION, request_id: r?.request_id ?? null, operation: r?.operation ?? null,
    status: 'error', error: { code, retryable: code === 'UNAVAILABLE' } });
}
const admin = () => db.cluster.admin;
const count = async (sql, params = []) => (await admin().query(`SELECT count(*)::integer AS n FROM ${sql}`, params)).rows[0].n;
const grant = (...actions) => admin().query('UPDATE pi14_core.grants SET actions=actions||$2::text[] WHERE grant_id=$1', [F.grantA, actions]);
const enrollReview = () => admin().query('INSERT INTO pi1_memory_rpc_control_v1.review_clients VALUES ($1,$2)', [F.ownerA, clients.a]);
const epochs = async () => (await admin().query('SELECT policy_epoch::text,data_epoch::text FROM pi14_core.principals WHERE owner_id=$1', [F.ownerA])).rows[0];
async function cleanBindings() {
  for (const table of ['pi14_fixture.bindings', 'pi15_control.bound_sessions', 'pi1_memory_rpc_control_v1.bound_clients']) {
    assert.equal(await count(`${table} WHERE session_login='authenticator'`), 0);
  }
}
const coriander = {
  love: said('你说过：我超爱香菜', { words: '我超爱香菜', situation: '聊到吃的' }, '2026-03-02T12:00:00.000Z'),
  hate: said('你说过：香菜真难吃', { words: '香菜真难吃', situation: '吃午饭时' }, '2026-05-08T04:30:00.000Z'),
  why: said('你解释过：喜欢香菜，只是那天不想吃', { words: '我确实喜欢香菜，就是今天不太想吃', situation: '被问到前后矛盾时' }, '2026-05-08T04:35:00.000Z'),
  beef: said('你说过：香菜配牛肉最好', { words: '香菜配牛肉最好', situation: '做饭时' }, '2026-06-01T10:00:00.000Z'),
};
before(async () => {
  db = await start();
  await installWrite(db); await installRecall(db); await installTension(db);
  console.log('TENSION_RPC_SQL_META ' + JSON.stringify({ engine: db.cluster.engine, ...db.cluster.settings, surface: TENSION_VERSION,
    transport: 'tension backend/SDK + in-process SDK/PG bridge + fresh PG Unix socket; memories via official client + restricted host',
    operations: RPC_TENSION_PROFILE.operations, postgrest_running: false, http_listener: false, cloud_run: false }));
});
beforeEach(async () => { await reset(db); await setWritePolicy(db); });
after(async () => { if (db) await db.close(); assert.equal(networkDenials(), 0); console.log('TENSION_RPC_SQL_NETWORK_DENIALS 0'); });

test('TN01 asked, answered in your own words: the explanation is a new memory and nothing is overwritten', async () => {
  await grant('recall', 'ask');
  const { w, rc } = await memory(), { call, transport } = await asker();
  const love = await save(w, coriander.love), hate = await save(w, coriander.hate);
  const beforeRaise = await epochs();
  const r = raise([hate.record_id, love.record_id]), raised = ok(r, await call(r));
  assert.deepEqual(await epochs(), beforeRaise); // Asking never changes memory data or policy.
  assert.equal(raised.created, true);
  const t = raised.tension;
  assert.deepEqual([t.state, t.question, t.record_ids, t.resolved_at, t.answer_record_id],
    ['open', '你之前不是说超爱香菜吗？', [love.record_id, hate.record_id].sort(), null, null]);
  assert.equal(t.tension_id, r.body.tension_id); assert.equal(Object.hasOwn(t, 'closes_at'), false); // No built-in deadline.
  const why = await save(w, coriander.why); // What the user answered, saved as their own words.
  const beforeAnswer = await epochs();
  const a = answer(t.tension_id, why.record_id), answered = ok(a, await call(a)).tension;
  assert.deepEqual(await epochs(), beforeAnswer); // Linking the answer changes no memory either.
  assert.deepEqual([answered.state, answered.answer_record_id], ['answered', why.record_id]);
  // tension-local.2: whether each side and the answer are still a basis (nothing can be negated without the correction overlay).
  assert.deepEqual([t.record_standing, t.answer_standing, answered.record_standing, answered.answer_standing], [['basis', 'basis'], null, ['basis', 'basis'], 'basis']);
  // tension-local.3: and how each was meant (nothing can be marked without the tone overlay: all plain).
  assert.deepEqual([t.record_tone, t.answer_tone, answered.record_tone, answered.answer_tone], [['plain', 'plain'], null, ['plain', 'plain'], 'plain']);
  for (const rid of [love.record_id, hate.record_id, why.record_id, null]) {
    const l = list(rid); assert.deepEqual(ok(l, await call(l)).tensions, [answered]);
  }
  // All three remain, as said: unchanged versions, still the user's words, nothing deprecated or turned into a rule.
  const q = readSearch({ query: '香菜', limit: 10, cursor: null, requestId: randomUUID(), filter: { states: ['active', 'candidate'] } });
  const items = (await rc.dispatch(q, { accessToken: await token() })).data.items;
  assert.deepEqual(items.map(i => [i.record_id, i.version, i.lifecycle_state, i.assertion_basis]).sort(),
    [love, hate, why].map(m => [m.record_id, 1, 'candidate', 'user_stated']).sort());
  assert.deepEqual(transport.traces.map(x => x.steps.join()), Array(6).fill('BEGIN,ROLE,METHOD,RPC,COMMIT'));
  assert.equal(transport.traces[0].args.p_profile, RPC_TENSION_PROFILE.id);
  await cleanBindings();
});

test('TN02 a retry is the same question; the same id with other content is refused; the same question is never pending twice', async () => {
  await grant('recall', 'ask');
  const { w } = await memory(), { call } = await asker();
  const love = await save(w, coriander.love), hate = await save(w, coriander.hate), beef = await save(w, coriander.beef);
  const first = raise([love.record_id, hate.record_id]), t = ok(first, await call(first)).tension;
  const retry = raise([hate.record_id, love.record_id], first.body.question, t.tension_id), repeat = ok(retry, await call(retry));
  assert.deepEqual([repeat.created, repeat.tension], [false, t]); // Either order, same question: no second one.
  for (const changed of [raise([love.record_id, hate.record_id], '香菜到底喜不喜欢？', t.tension_id),
    raise([love.record_id, beef.record_id], first.body.question, t.tension_id)]) {
    fails(await call(changed), 'VERSION_CONFLICT', changed); // Same id, other content: never overwritten.
  }
  const twice = raise([hate.record_id, love.record_id], '香菜到底喜不喜欢？'); fails(await call(twice), 'VERSION_CONFLICT', twice); // Still pending.
  assert.equal(await count('pi1_memory_rpc_control_v1.tensions'), 1);
  assert.deepEqual(ok(first, await call(first)).tension, t); // The very first request replayed: still the same question.
  await cleanBindings();
});

test('TN03 asking again later, or several things at once, is the companion\'s judgement; earlier questions stay visible', async () => {
  await grant('recall', 'ask');
  const { w } = await memory(), { call } = await asker();
  const love = await save(w, coriander.love), hate = await save(w, coriander.hate), beef = await save(w, coriander.beef);
  const first = raise([love.record_id, hate.record_id]), t = ok(first, await call(first)).tension;
  const other = raise([hate.record_id, beef.record_id], '你不是说香菜难吃吗？'), t2 = ok(other, await call(other));
  assert.deepEqual([t2.created, t2.tension.state], [true, 'open']); // No "one at a time" rule.
  assert.equal(await count("pi1_memory_rpc_control_v1.tensions WHERE state='open'"), 2);
  const why = await save(w, coriander.why), a = answer(t.tension_id, why.record_id), answered = ok(a, await call(a)).tension;
  const later = raise([hate.record_id, love.record_id], '最近还爱吃香菜吗？'), again = ok(later, await call(later));
  assert.deepEqual([again.created, again.tension.state, again.tension.question], [true, 'open', '最近还爱吃香菜吗？']); // Asked again later.
  const l = list(love.record_id), shown = ok(l, await call(l)).tensions;
  assert.deepEqual(shown, [again.tension, answered]); // Newest first: it can see it asked before and what you said.
  assert.equal(await count('pi1_memory_rpc_control_v1.tensions'), 3);
  await cleanBindings();
});

test('TN04 "别问了" is permanent for that pair, honoured whenever said, and no later question about it is accepted', async () => {
  await grant('recall', 'ask');
  const { w } = await memory(), { call } = await asker();
  const love = await save(w, coriander.love), hate = await save(w, coriander.hate), beef = await save(w, coriander.beef);
  const r = raise([love.record_id, hate.record_id]), t = ok(r, await call(r)).tension;
  const d = dismiss(t.tension_id), dismissed = ok(d, await call(d)).tension;
  assert.deepEqual([dismissed.state, dismissed.answer_record_id], ['dismissed', null]); assert.notEqual(dismissed.resolved_at, null);
  const d2 = dismiss(t.tension_id); assert.deepEqual(ok(d2, await call(d2)).tension, dismissed); // Same outcome again: no change.
  const why = await save(w, coriander.why);
  for (const after of [answer(t.tension_id, why.record_id), noReply(t.tension_id)]) fails(await call(after), 'VERSION_CONFLICT', after);
  for (const ids of [[hate.record_id, love.record_id], [love.record_id, hate.record_id]]) {
    const again = raise(ids, '香菜现在还爱吃吗？'); fails(await call(again), 'FORBIDDEN', again); // Never asked about again.
  }
  const retry = raise([love.record_id, hate.record_id], r.body.question, t.tension_id), back = ok(retry, await call(retry));
  assert.deepEqual([back.created, back.tension], [false, dismissed]); // Replaying the original is not a new question.
  // Said after having answered (or after not replying): still honoured, the answer is kept.
  const r2 = raise([hate.record_id, beef.record_id], '你不是说香菜难吃吗？'), t2 = ok(r2, await call(r2)).tension;
  const said2 = await save(w, said('你说过：配牛肉另当别论', { words: '配牛肉另当别论' }, null)), a2 = answer(t2.tension_id, said2.record_id); ok(a2, await call(a2));
  const d3 = dismiss(t2.tension_id), late = ok(d3, await call(d3)).tension;
  assert.deepEqual([late.state, late.answer_record_id], ['dismissed', said2.record_id]);
  const again2 = raise([hate.record_id, beef.record_id], '香菜配牛肉呢？'); fails(await call(again2), 'FORBIDDEN', again2);
  await cleanBindings();
});

test('TN05 "did not reply" is a plain fact, not a deadline: nothing closes by itself, and a late answer still counts', async () => {
  await grant('recall', 'ask');
  const { w } = await memory(), { call } = await asker();
  const love = await save(w, coriander.love), hate = await save(w, coriander.hate);
  const r = raise([love.record_id, hate.record_id]), t = ok(r, await call(r)).tension;
  await admin().query("UPDATE pi1_memory_rpc_control_v1.tensions SET raised_at=now()-interval '25 days' WHERE tension_id=$1", [t.tension_id]);
  const l = list(), [shown] = ok(l, await call(l)).tensions;
  assert.deepEqual([shown.tension_id, shown.state, shown.resolved_at], [t.tension_id, 'open', null]); // No auto-close.
  const n = noReply(t.tension_id), quiet = ok(n, await call(n)).tension;
  assert.deepEqual([quiet.state, quiet.answer_record_id], ['unanswered', null]); assert.notEqual(quiet.resolved_at, null);
  const n2 = noReply(t.tension_id); assert.deepEqual(ok(n2, await call(n2)).tension, quiet); // Same fact again: no change.
  const why = await save(w, coriander.why), a = answer(t.tension_id, why.record_id), late = ok(a, await call(a)).tension;
  assert.deepEqual([late.state, late.answer_record_id], ['answered', why.record_id]); // They answered later after all.
  const n3 = noReply(t.tension_id); fails(await call(n3), 'VERSION_CONFLICT', n3); // Never "did not reply" after a reply.
  await cleanBindings();
});

test('TN06 only about memories you can recall: never a guess, a rejected remark, another person\'s, or without permission', async () => {
  await grant('recall', 'review'); await enrollReview();
  const { w } = await memory(), { call, transport } = await asker();
  const love = await save(w, coriander.love), hate = await save(w, coriander.hate), rejected = await save(w, coriander.beef);
  const guess = await save(w, said('推测：你讨厌香菜', { guess: true }, null, { claimed_basis: 'inferred' }));
  await review(w, rejected.record_id, 'reject');
  const noAsk = raise([love.record_id, hate.record_id]); fails(await call(noAsk), 'FORBIDDEN', noAsk); // No 'ask' Grant yet.
  await grant('ask');
  for (const other of [guess.record_id, rejected.record_id, F.itemB, F.id(777)]) {
    const r = raise([love.record_id, other]); fails(await call(r), 'NOT_FOUND', r);
  }
  // Without 'recall', unconfirmed statements are not recallable, so they cannot be asked about either.
  await admin().query("UPDATE pi14_core.grants SET actions=array_remove(actions,'recall') WHERE grant_id=$1", [F.grantA]);
  const noRecall = raise([love.record_id, hate.record_id]); fails(await call(noRecall), 'NOT_FOUND', noRecall);
  // Same memory twice: refused before sending, and by the database on its own (replaying a genuine identity).
  const sends = transport.traces.length, same = raise([love.record_id, love.record_id]);
  fails(await call(same), 'INVALID_REQUEST', null); assert.equal(transport.traces.length, sends);
  const forged = structuredClone(transport.traces.at(-1).args);
  forged.p_request.request_id = randomUUID(); forged.p_request.body.record_ids = [love.record_id, love.record_id];
  const reply = JSON.parse(await (await transport.fetch(origin + RPC_TENSION_PROFILE.path, { method: 'POST', redirect: 'error',
    headers: { 'content-profile': RPC_TENSION_PROFILE.schema, authorization: 'Bearer ' + gatewayToken, apikey: apiKey },
    body: JSON.stringify(forged) })).text());
  assert.deepEqual([reply.status, reply.error.code], ['error', 'INVALID_REQUEST']);
  assert.equal(await count('pi1_memory_rpc_control_v1.tensions'), 0);
  await cleanBindings();
});

test('TN07 the answer must be your own words, given after being asked; it is recorded once', async () => {
  await grant('recall', 'ask', 'review'); await enrollReview();
  const { w } = await memory(), { call } = await asker();
  const older = await save(w, said('你说过：香菜还行', { words: '香菜还行' }, '2026-01-01T00:00:00.000Z'));
  const love = await save(w, coriander.love), hate = await save(w, coriander.hate);
  const r = raise([love.record_id, hate.record_id]), t = ok(r, await call(r)).tension;
  const guess = await save(w, said('推测：你只是那天不想吃香菜', { guess: true }, null, { claimed_basis: 'inferred' }));
  await review(w, guess.record_id, 'confirm'); // Confirmed and recallable, but still a guess, not the user's answer.
  for (const [aid, code] of [[guess.record_id, 'FORBIDDEN'], [older.record_id, 'FORBIDDEN'], [love.record_id, 'INVALID_REQUEST'], [F.id(778), 'NOT_FOUND']]) {
    const a = answer(t.tension_id, aid); fails(await call(a), code, a);
  }
  const why = await save(w, coriander.why), a = answer(t.tension_id, why.record_id), done = ok(a, await call(a)).tension;
  const same = answer(t.tension_id, why.record_id); assert.deepEqual(ok(same, await call(same)).tension, done); // Retry: same result.
  const beef = await save(w, coriander.beef), other = answer(t.tension_id, beef.record_id); fails(await call(other), 'VERSION_CONFLICT', other);
  const n = noReply(t.tension_id); fails(await call(n), 'VERSION_CONFLICT', n);
  await cleanBindings();
});

test('TN08 once a mentioned memory is rejected, the question about it is no longer shown or usable', async () => {
  await grant('recall', 'ask', 'review'); await enrollReview();
  const { w } = await memory(), { call } = await asker();
  const love = await save(w, coriander.love), hate = await save(w, coriander.hate);
  const r = raise([love.record_id, hate.record_id]), t = ok(r, await call(r)).tension;
  const why = await save(w, coriander.why), a = answer(t.tension_id, why.record_id); ok(a, await call(a));
  await review(w, why.record_id, 'reject'); // Rejecting the answer hides the question too.
  for (const rid of [null, love.record_id]) { const l = list(rid); assert.deepEqual(ok(l, await call(l)).tensions, []); }
  await review(w, love.record_id, 'reject');
  const again = raise([love.record_id, hate.record_id]); fails(await call(again), 'NOT_FOUND', again);
  const d = dismiss(t.tension_id); fails(await call(d), 'NOT_FOUND', d);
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

test('TN09 nothing is deleted: were a memory tombstoned, every question about it would stay; a memory asked about cannot be deleted', async () => {
  await grant('recall', 'ask');
  const { w } = await memory(), { call } = await asker();
  const love = await save(w, coriander.love), hate = await save(w, coriander.hate), beef = await save(w, coriander.beef);
  const r = raise([love.record_id, hate.record_id]), t = ok(r, await call(r)).tension;
  const why = await save(w, coriander.why), a = answer(t.tension_id, why.record_id); ok(a, await call(a));
  const r2 = raise([hate.record_id, beef.record_id], '你说香菜难吃，又说配牛肉最好？'); ok(r2, await call(r2));
  const read = rows('tensions'), before = await read();
  assert.equal(before[0].length, 2);
  for (const m of [why, love, hate, beef]) await nothingGoes(m.record_id, ['tensions'], read, before); // The answer, either side.
  await noEraser('pi1_memory_rpc_asker_v1', ['tensions'], 'pi1_memory_rpc_private_v1.forget_tensions()');
  await cleanBindings();
});

test('TN10 the same question raised twice at the same moment: decided one after the other, asked exactly once', async () => {
  await grant('recall', 'ask');
  const { w } = await memory();
  const love = await save(w, coriander.love), hate = await save(w, coriander.hate), beef = await save(w, coriander.beef);
  const entered = deferred(), held = deferred();
  const first = await asker({ hooks: { async beforeCommit() { entered.resolve(); await held.promise; } } }), second = await asker();
  const r1 = raise([love.record_id, hate.record_id]), p1 = first.call(r1);
  await entered.promise;
  const r2 = raise([hate.record_id, love.record_id], '香菜到底喜不喜欢？'), p2 = second.call(r2);
  let waited = false;
  for (let i = 0; i < 400 && !waited; i++) {
    const pid = second.transport.traces[0]?.pid;
    if (pid) waited = (await admin().query('SELECT wait_event_type FROM pg_stat_activity WHERE pid=$1', [pid])).rows[0]?.wait_event_type === 'Lock';
    if (!waited) await delay(5);
  }
  assert(waited, 'SECOND_QUESTION_NEVER_WAITED');
  held.resolve();
  assert.equal(ok(r1, await p1).created, true); fails(await p2, 'VERSION_CONFLICT', r2);
  assert.equal(await count("pi1_memory_rpc_control_v1.tensions WHERE state='open'"), 1);
  const r3 = raise([hate.record_id, beef.record_id], '你不是说香菜难吃吗？'); assert.equal(ok(r3, await second.call(r3)).created, true); // Other pairs: fine.
  await cleanBindings();
});

test('TN11 backend: disabled by default, strict before sending, never reports a forged reply as success', async () => {
  await grant('recall', 'ask');
  let sends = 0;
  // No 'enabled' key at all: the default must be off.
  const off = await createTensionRpcBackend({ origin, identity, credentials, fetchImpl: async () => { sends++; throw new Error('no'); } });
  const r0 = list(); fails(await off.dispatch(Buffer.from(JSON.stringify(r0)), 'Bearer ' + await token()), 'UNAVAILABLE', r0);
  const { call, transport } = await asker(), { w } = await memory();
  const love = await save(w, coriander.love), hate = await save(w, coriander.hate);
  const memoryRequest = wreq('knowledge.propose', { record: coriander.love });
  for (const bad of [memoryRequest, { ...list(), extra: 1 }, raise([love.record_id, hate.record_id], '   '),
    raise([love.record_id, hate.record_id], '你不是说\n喜欢香菜吗？'), raise([love.record_id, hate.record_id], 'x'.repeat(301)),
    tr('tension.resolve', { tension_id: randomUUID(), outcome: 'answered' }), tr('tension.resolve', { tension_id: randomUUID(), outcome: 'forgot' }),
    tr('tension.resolve', { tension_id: randomUUID(), outcome: 'expired' }), tr('tension.raise', { record_ids: [love.record_id, hate.record_id], question: '香菜？' }),
    tr('tension.raise', { tension_id: 'nope', record_ids: [love.record_id, hate.record_id], question: '香菜？' }),
    { ...list(), version: '0.1' }, { ...list(), version: 'tension-local.2' }, tr('knowledge.get', { record_id: love.record_id })]) {
    fails(await call(bad), 'INVALID_REQUEST', null);
  }
  assert.deepEqual([sends, transport.traces.length], [0, 0]);
  const forge = change => asker({ fetchImpl: t => async (url, init) => {
    const real = await t.fetch(url, init), body = change(JSON.parse(await real.text())), text = JSON.stringify(body), headers = new Headers(real.headers);
    headers.set('content-length', String(Buffer.byteLength(text)));
    const forged = new Response(text, { status: 200, headers }); Object.defineProperty(forged, 'url', { value: url }); return forged;
  } });
  const forgedId = randomUUID();
  for (const change of [b => ({ ...b, data: { ...b.data, tension: { ...b.data.tension, question: '别的问题' } } }),
    b => ({ ...b, data: { ...b.data, tension: { ...b.data.tension, state: 'answered' } } }),
    b => ({ ...b, data: { ...b.data, tension: { ...b.data.tension, tension_id: randomUUID() } } }),
    b => ({ ...b, data: { ...b.data, tension: { ...b.data.tension, closes_at: b.data.tension.raised_at } } }),
    b => ({ version: b.version, request_id: b.request_id, operation: b.operation, status: 'error', error: { code: 'BUSY', retryable: true } }),
    b => ({ version: b.version, request_id: b.request_id, operation: b.operation, status: 'error', error: { code: 'BUSY', retryable: false } }),
    b => ({ ...b, request_id: randomUUID() }), b => ({ ...b, data: { ...b.data, created: 'yes' } }),
    // A missing, short, unknown or invented standing is never passed on as a basis or a negation.
    b => { const { record_standing: _, ...t } = b.data.tension; return { ...b, data: { ...b.data, tension: t } }; },
    b => ({ ...b, data: { ...b.data, tension: { ...b.data.tension, record_standing: ['basis'] } } }),
    b => ({ ...b, data: { ...b.data, tension: { ...b.data.tension, record_standing: ['basis', 'confirmed'] } } }),
    b => ({ ...b, data: { ...b.data, tension: { ...b.data.tension, answer_standing: 'basis' } } }),
    // ...nor a missing, short, invented or premature tone.
    b => { const { record_tone: _, ...t } = b.data.tension; return { ...b, data: { ...b.data, tension: t } }; },
    b => ({ ...b, data: { ...b.data, tension: { ...b.data.tension, record_tone: ['plain'] } } }),
    b => ({ ...b, data: { ...b.data, tension: { ...b.data.tension, record_tone: ['plain', 'kidding'] } } }),
    b => ({ ...b, data: { ...b.data, tension: { ...b.data.tension, answer_tone: 'plain' } } })]) {
    // One fixed id: after the first (really committed) attempt, each later one is a genuine replay of the same question.
    const r = raise([love.record_id, hate.record_id], undefined, forgedId); fails(await (await forge(change)).call(r), 'INTEGRITY_ERROR', r);
  }
  // An answered question must say whether your answer is still a basis, in one of the two known words.
  const why = await save(w, coriander.why);
  for (const answerStanding of [null, 'confirmed']) {
    const r = answer(forgedId, why.record_id);
    fails(await (await forge(b => ({ ...b, data: { ...b.data, tension: { ...b.data.tension, answer_standing: answerStanding } } }))).call(r), 'INTEGRITY_ERROR', r);
  }
  for (const answerTone of [null, 'kidding']) { // ...and how it was meant, in a known word.
    const r = answer(forgedId, why.record_id);
    fails(await (await forge(b => ({ ...b, data: { ...b.data, tension: { ...b.data.tension, answer_tone: answerTone } } }))).call(r), 'INTEGRITY_ERROR', r);
  }
  await admin().query("UPDATE pi15_control.sessions SET state='revoked' WHERE issuer=$1 AND session_id=$2", [issuer, S.sessionA]);
  const revoked = list(); fails(await call(revoked), 'UNAUTHENTICATED', revoked);
  await cleanBindings();
});

test('TN12 boundary: the asking role can change nothing but questions; nobody may ask by default; internals unreachable', async () => {
  const q = async (sql, params) => (await admin().query(sql, params)).rows[0].v;
  for (const t of ['pi14_core.items', 'pi14_core.revisions', 'pi16_core.revision_metadata', 'pi1_memory_rpc_control_v1.used_keys',
    'pi1_memory_rpc_control_v1.review_records', 'pi14_core.grants']) {
    for (const priv of ['INSERT', 'UPDATE', 'DELETE']) {
      assert.equal(await q('SELECT has_table_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_asker_v1', t, priv]), false, t + priv);
    }
  }
  for (const fn of ['pi1_memory_rpc_private_v1.apply_tension(jsonb)', 'pi1_memory_rpc_private_v1.recallable(uuid,uuid)',
    'pi1_memory_rpc_private_v1.valid_tension_request(jsonb)', 'pi1_memory_rpc_private_v1.standing(uuid,uuid)',
    'pi1_memory_rpc_private_v1.tone_now(uuid,uuid)']) {
    assert.equal(await q('SELECT has_function_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_gateway_v1', fn, 'EXECUTE']), false, fn);
  }
  assert.equal(await q("SELECT has_function_privilege('pi1_memory_rpc_asker_v1','pi1_memory_rpc_private_v1.tone_now(uuid,uuid)','EXECUTE') AS v"), true);
  for (const priv of ['SELECT', 'INSERT', 'UPDATE', 'DELETE']) {
    assert.equal(await q('SELECT has_table_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_gateway_v1', 'pi1_memory_rpc_control_v1.tensions', priv]), false, priv);
  }
  assert.equal(await q("SELECT count(*)::integer AS v FROM pi14_core.grants WHERE 'ask'=ANY(actions)"), 0);
  assert.deepEqual([...RPC_TENSION_PROFILE.operations], ['tension.raise', 'tension.resolve', 'tension.list']);
  // The old restraint survives only as frozen, explicitly unenforced reference defaults; no deadline column exists.
  assert(Object.isFrozen(TENSION_SUGGESTED_DEFAULTS)); assert.equal(TENSION_SUGGESTED_DEFAULTS.enforced, false);
  assert.equal(await q("SELECT count(*)::integer AS v FROM information_schema.columns WHERE table_schema='pi1_memory_rpc_control_v1' AND table_name='tensions' AND column_name='closes_at'"), 0);
});
