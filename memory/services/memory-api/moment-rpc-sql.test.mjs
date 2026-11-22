import { test as nodeTest, before, beforeEach, after } from 'node:test';
import assert from 'node:assert/strict';
import { randomUUID, randomBytes, createSecretKey } from 'node:crypto';
import { setTimeout as delay } from 'node:timers/promises';
import { start, reset, networkDenials, origin, issuer, subjects, gatewayToken, apiKey, clients, F, S } from './sql-fixtures.mjs';
import { installWrite, setWritePolicy, writeBridge } from './write-sql-fixtures.mjs';
import { installRecall, recallBridge } from './recall-sql-fixtures.mjs';
import { installTension } from './tension-sql-fixtures.mjs';
import { installMoment, momentBridge } from './moment-sql-fixtures.mjs';
import { search as readSearch, requestContextA } from '../../contracts/identity/read-api-fixtures.mjs';
import { createWriteFingerprinter } from '../../contracts/memory-api/idempotency/fingerprint.mjs';
import { createMemoryApiClient } from '../../clients/memory-api/client.mjs';
import { createWriteRpcBackend } from './write-rpc-backend.mjs';
import { createRecallRpcBackend } from './recall-rpc-backend.mjs';
import { createMomentRpcBackend, RPC_MOMENT_PROFILE } from './moment-rpc-backend.mjs';
import { validateMomentExchange, MOMENT_VERSION } from './moment-request.mjs';
import { createReadRpcHttpServer } from './rpc-http-host.mjs';
import { bridge as clientBridge } from './http-client-bridge-fixture.mjs';

// "The companion did something -> you reacted -> that reaction is an experience too." Memories go through the official
// client + restricted host + write/recall backends; moments through the LOCAL moment backend (actual SDK, ES256) ->
// TEST-ONLY SDK/PG bridge -> fresh PostgreSQL 17 over its own Unix socket and observed COMMIT. No interpretation is stored.
const test = (name, fn) => nodeTest(name, { timeout: 10000 }, fn);
const authority = 'memory.synthetic.invalid', serviceOrigin = 'https://' + authority;
const key = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign', 'verify']);
const publicKey = { ...await crypto.subtle.exportKey('jwk', key.publicKey), kid: 'moment-rpc-sql', alg: 'ES256', use: 'sig' };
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
async function companion({ hooks = {}, fetchImpl } = {}) {
  const transport = momentBridge(db, hooks);
  const backend = await createMomentRpcBackend({ origin, enabled: true, fetchImpl: fetchImpl ? fetchImpl(transport) : transport.fetch, identity, credentials });
  return { backend, transport, call: async r => backend.dispatch(Buffer.from(JSON.stringify(r)), 'Bearer ' + await token()) };
}
const said = (title, payload, observedAt, changes = {}) => ({ domain: 'engineering', kind: 'fact', title, payload,
  scope: structuredClone(requestContextA.scope), source_refs: [], claimed_basis: 'user_stated', observed_at: observedAt,
  valid_from: null, valid_until: null, ...changes });
let keyN = 0;
const wreq = (operation, body) => ({ api_version: '0.1', request_id: randomUUID(), operation, context: structuredClone(requestContextA),
  body, idempotency_key: 'synthetic-moment-key-' + String(++keyN).padStart(4, '0') });
async function save(w, record) {
  const r = wreq('knowledge.propose', { record }), reply = await w.dispatch(r, { accessToken: await token() });
  assert.equal(reply.status, 'ok', JSON.stringify(reply)); return reply.data;
}
async function review(w, id, decision) {
  const r = wreq('knowledge.review', { record_id: id, expected_version: 1, decision }), reply = await w.dispatch(r, { accessToken: await token() });
  assert.equal(reply.status, 'ok', JSON.stringify(reply)); return reply.data;
}
const mr = (operation, body) => ({ version: MOMENT_VERSION, request_id: randomUUID(), operation, context: structuredClone(requestContextA), body });
const record = (about, { kind = 'suggestion', text = '要不要再点上次那家外卖？', id = randomUUID() } = {}) =>
  mr('moment.record', { moment_id: id, kind, text, about_record_ids: about });
const words = (mid, rid) => mr('moment.react', { moment_id: mid, reaction: { type: 'words', record_id: rid } });
const noReply = mid => mr('moment.react', { moment_id: mid, reaction: { type: 'no_reply' } });
const list = (about = null, kind = null) => mr('moment.list', { about_record_id: about, kind });
function deepFrozen(value) {
  return value === null || typeof value !== 'object' || (Object.isFrozen(value) && Object.values(value).every(deepFrozen));
}
function ok(r, reply) {
  assert.equal(reply.status, 'ok', JSON.stringify(reply)); assert(validateMomentExchange(r, reply)); assert(deepFrozen(reply));
  assert.equal(reply.request_id, r.request_id); return reply.data;
}
function fails(reply, code, r) {
  assert.deepEqual(reply, { version: MOMENT_VERSION, request_id: r?.request_id ?? null, operation: r?.operation ?? null,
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
const takeout = {
  meh: said('你说过：这家外卖味道一般', { words: '这家外卖味道一般', situation: '吃晚饭时', tone: '有点失望' }, '2026-04-10T11:00:00.000Z'),
  nope: said('你说过：别了，换一家吧', { words: '别了，换一家吧', situation: '被问要不要再点那家时' }, '2026-04-20T10:00:00.000Z'),
  laugh: said('你说过：哈哈哈你还记得', { words: '哈哈哈你还记得', situation: '被开玩笑时' }, '2026-04-21T10:00:00.000Z'),
  mouse: said('你说过：鼠标不灵敏了', { words: '鼠标不灵敏了', situation: '工作时抱怨' }, '2026-05-01T09:00:00.000Z'),
};
before(async () => {
  db = await start();
  await installWrite(db); await installRecall(db); await installTension(db); await installMoment(db);
  console.log('MOMENT_RPC_SQL_META ' + JSON.stringify({ engine: db.cluster.engine, ...db.cluster.settings, surface: MOMENT_VERSION,
    transport: 'moment backend/SDK + in-process SDK/PG bridge + fresh PG Unix socket; memories via official client + restricted host',
    operations: RPC_MOMENT_PROFILE.operations, postgrest_running: false, http_listener: false, cloud_run: false }));
});
beforeEach(async () => { await reset(db); await setWritePolicy(db); });
after(async () => { if (db) await db.close(); assert.equal(networkDenials(), 0); console.log('MOMENT_RPC_SQL_NETWORK_DENIALS 0'); });

test('MO01 what the companion did and what you actually said back are kept as experiences, never as a verdict', async () => {
  await grant('recall', 'moment');
  const { w, rc } = await memory(), { call, transport } = await companion();
  const meh = await save(w, takeout.meh), e0 = await epochs();
  const r = record([meh.record_id]), m = ok(r, await call(r));
  assert.equal(m.created, true);
  assert.deepEqual([m.moment.kind, m.moment.text, m.moment.about_record_ids, m.moment.reactions],
    ['suggestion', '要不要再点上次那家外卖？', [meh.record_id], []]);
  assert.deepEqual(await epochs(), e0); // Noting a moment changes no memory.
  const nope = await save(w, takeout.nope), e1 = await epochs();
  const a = words(m.moment.moment_id, nope.record_id), reacted = ok(a, await call(a));
  assert.deepEqual(await epochs(), e1);
  assert.equal(reacted.created, true);
  // No "feeling" field exists; standing only says whether your words are still a basis (moment-local.1), and tone only
  // how you meant them (moment-local.2; nothing can be marked without the tone overlay: plain), and source only whose
  // they are (moment-local.3: your own words, user_stated).
  assert.deepEqual(reacted.moment.reactions.map(x => Object.keys(x).sort()), [['noted_at', 'record_id', 'source', 'standing', 'tone', 'type']]);
  assert.deepEqual([reacted.moment.about_source, reacted.moment.reactions[0].source], [['user_stated'], 'user_stated']);
  assert.deepEqual([reacted.moment.about_standing, reacted.moment.reactions[0].standing], [['basis'], 'basis']);
  assert.deepEqual([reacted.moment.about_tone, reacted.moment.reactions[0].tone], [['plain'], 'plain']);
  assert.deepEqual(reacted.moment.reactions.map(x => [x.type, x.record_id]), [['words', nope.record_id]]);
  const l = list(meh.record_id); assert.deepEqual(ok(l, await call(l)).moments, [reacted.moment]);
  // The companion's words never become "something you said": recall finds only the user's own two remarks.
  for (const query of ['外卖', '要不要再点']) {
    const q = readSearch({ query, limit: 10, cursor: null, requestId: randomUUID(), filter: { states: ['active', 'candidate'] } });
    const items = (await rc.dispatch(q, { accessToken: await token() })).data.items;
    assert.deepEqual(items.map(i => i.record_id).sort(), query === '外卖' ? [meh.record_id] : []);
  }
  assert.deepEqual(transport.traces.map(x => x.steps.join()), Array(3).fill('BEGIN,ROLE,METHOD,RPC,COMMIT'));
  assert.equal(transport.traces[0].args.p_profile, RPC_MOMENT_PROFILE.id);
  await cleanBindings();
});

test('MO02 a retry is the same experience; the same id with different content is refused, never overwritten', async () => {
  await grant('recall', 'moment');
  const { w } = await memory(), { call } = await companion();
  const meh = await save(w, takeout.meh), mouse = await save(w, takeout.mouse), id = randomUUID();
  const r = record([meh.record_id], { id }), first = ok(r, await call(r));
  const again = record([meh.record_id], { id }); assert.deepEqual(ok(again, await call(again)), { ...first, created: false });
  for (const changed of [record([meh.record_id], { id, text: '要不要换一家？' }), record([meh.record_id], { id, kind: 'joke' }),
    record([meh.record_id, mouse.record_id], { id })]) fails(await call(changed), 'VERSION_CONFLICT', changed);
  const nope = await save(w, takeout.nope);
  const a = words(id, nope.record_id); assert.equal(ok(a, await call(a)).created, true);
  const a2 = words(id, nope.record_id), repeat = ok(a2, await call(a2));
  assert.equal(repeat.created, false); assert.equal(repeat.moment.reactions.length, 1);
  assert.deepEqual([await count('pi1_memory_rpc_control_v1.moments'), await count('pi1_memory_rpc_control_v1.moment_reactions')], [1, 1]);
  await cleanBindings();
});

test('MO03 "no reply" is a plain fact: it can be followed by a later reply, but never recorded after you did reply', async () => {
  await grant('recall', 'moment');
  const { w } = await memory(), { call } = await companion();
  const meh = await save(w, takeout.meh);
  const r = record([meh.record_id]), mid = ok(r, await call(r)).moment.moment_id;
  const n = noReply(mid); assert.equal(ok(n, await call(n)).created, true);
  const n2 = noReply(mid); assert.equal(ok(n2, await call(n2)).created, false);
  const nope = await save(w, takeout.nope), a = words(mid, nope.record_id), later = ok(a, await call(a)).moment;
  assert.deepEqual(later.reactions.map(x => x.type), ['no_reply', 'words']); // "Didn't answer then, answered later."
  const n3 = noReply(mid); fails(await call(n3), 'VERSION_CONFLICT', n3);
  const r2 = record([meh.record_id], { kind: 'joke', text: '这家外卖又上新了哦' }), m2 = ok(r2, await call(r2)).moment.moment_id;
  const laugh = await save(w, takeout.laugh), a2 = words(m2, laugh.record_id); ok(a2, await call(a2));
  const n4 = noReply(m2); fails(await call(n4), 'VERSION_CONFLICT', n4); // They laughed: "no reply" would be false.
  await cleanBindings();
});

test('MO04 a reaction is only your own words said after the moment, never an impression or an older remark', async () => {
  await grant('recall', 'moment', 'review'); await enrollReview();
  const { w } = await memory(), { call } = await companion();
  const older = await save(w, said('你说过：外卖都差不多', { words: '外卖都差不多' }, '2026-01-01T00:00:00.000Z'));
  const meh = await save(w, takeout.meh);
  const r = record([meh.record_id]), mid = ok(r, await call(r)).moment.moment_id;
  const impression = await save(w, said('印象：他好像不太高兴', { guess: true }, null, { claimed_basis: 'inferred' }));
  const confirmedImpression = await save(w, said('印象：他不喜欢被推荐', { guess: true }, null, { claimed_basis: 'inferred' }));
  await review(w, confirmedImpression.record_id, 'confirm');
  for (const [rid, code] of [[impression.record_id, 'NOT_FOUND'], [confirmedImpression.record_id, 'FORBIDDEN'],
    [older.record_id, 'FORBIDDEN'], [meh.record_id, 'INVALID_REQUEST'], [F.id(779), 'NOT_FOUND']]) {
    const a = words(mid, rid); fails(await call(a), code, a);
  }
  assert.equal(await count('pi1_memory_rpc_control_v1.moment_reactions'), 0);
  await cleanBindings();
});

test('MO05 moments only about memories you can recall, and only with permission', async () => {
  await grant('recall', 'review'); await enrollReview();
  const { w } = await memory(), { call } = await companion();
  const meh = await save(w, takeout.meh), rejected = await save(w, takeout.mouse);
  const guess = await save(w, said('推测：你不爱吃辣', { guess: true }, null, { claimed_basis: 'inferred' }));
  await review(w, rejected.record_id, 'reject');
  const noGrant = record([meh.record_id]); fails(await call(noGrant), 'FORBIDDEN', noGrant);
  await grant('moment');
  for (const about of [[guess.record_id], [rejected.record_id], [meh.record_id, F.itemB], [F.id(780)]]) {
    const r = record(about); fails(await call(r), 'NOT_FOUND', r);
  }
  const ghost = noReply(randomUUID()); fails(await call(ghost), 'NOT_FOUND', ghost);
  await admin().query("UPDATE pi14_core.grants SET actions=array_remove(actions,'recall') WHERE grant_id=$1", [F.grantA]);
  const noRecall = record([meh.record_id]); fails(await call(noRecall), 'NOT_FOUND', noRecall);
  assert.equal(await count('pi1_memory_rpc_control_v1.moments'), 0);
  await cleanBindings();
});

test('MO06 looking back: the companion can see what it tried before around a memory and how you responded', async () => {
  await grant('recall', 'moment');
  const { w } = await memory(), { call } = await companion();
  const meh = await save(w, takeout.meh), mouse = await save(w, takeout.mouse);
  const tried = [];
  for (const [kind, text] of [['suggestion', '要不要再点上次那家外卖？'], ['joke', '这家外卖又上新了哦'], ['gift', '送你一张别家外卖的虚拟优惠券']]) {
    const r = record([meh.record_id], { kind, text }); tried.push(ok(r, await call(r)).moment.moment_id); await delay(3);
  }
  const g = record([mouse.record_id], { kind: 'gift', text: '节日快乐，送你一个虚拟新鼠标' }); ok(g, await call(g));
  const around = list(meh.record_id); assert.deepEqual(ok(around, await call(around)).moments.map(m => m.moment_id), [...tried].reverse());
  const gifts = list(null, 'gift'); assert.deepEqual(ok(gifts, await call(gifts)).moments.map(m => m.text), ['节日快乐，送你一个虚拟新鼠标', '送你一张别家外卖的虚拟优惠券']);
  const all = list(); assert.equal(ok(all, await call(all)).moments.length, 4);
  await cleanBindings();
});

test('MO07 a rejected reply is no longer used; a rejected memory hides the moments about it', async () => {
  await grant('recall', 'moment', 'review'); await enrollReview();
  const { w } = await memory(), { call } = await companion();
  const meh = await save(w, takeout.meh);
  const r = record([meh.record_id]), mid = ok(r, await call(r)).moment.moment_id;
  const n = noReply(mid); ok(n, await call(n));
  const nope = await save(w, takeout.nope), a = words(mid, nope.record_id); ok(a, await call(a));
  await review(w, nope.record_id, 'reject');
  const l = list(); assert.deepEqual(ok(l, await call(l)).moments[0].reactions.map(x => x.type), ['no_reply']);
  await review(w, meh.record_id, 'reject');
  const l2 = list(); assert.deepEqual(ok(l2, await call(l2)).moments, []);
  const late = noReply(mid); fails(await call(late), 'NOT_FOUND', late);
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

test('MO08 nothing is deleted: were a memory tombstoned, the moments about it and the reaction it was would stay; it cannot be deleted', async () => {
  await grant('recall', 'moment');
  const { w } = await memory(), { call } = await companion();
  const meh = await save(w, takeout.meh), mouse = await save(w, takeout.mouse);
  const r = record([meh.record_id]), mid = ok(r, await call(r)).moment.moment_id;
  const nope = await save(w, takeout.nope), a = words(mid, nope.record_id); ok(a, await call(a));
  const g = record([mouse.record_id], { kind: 'gift', text: '节日快乐，送你一个虚拟新鼠标' }), gid = ok(g, await call(g)).moment.moment_id;
  const laugh = await save(w, takeout.laugh), a2 = words(gid, laugh.record_id); ok(a2, await call(a2));
  const read = rows('moments', 'moment_about', 'moment_reactions'), before = await read();
  assert.deepEqual(before.map(x => x.length), [2, 2, 2]);
  assert.equal(before[0].filter(m => m.text.includes('外卖')).length, 1); // The companion's own words stay too.
  for (const m of [meh, nope, mouse, laugh]) await nothingGoes(m.record_id, ['moment_about', 'moment_reactions'], read, before);
  await noEraser('pi1_memory_rpc_momenter_v1', ['moments', 'moment_about', 'moment_reactions'], 'pi1_memory_rpc_private_v1.forget_moments()');
  await cleanBindings();
});

test('MO09 "replied" and "did not reply" are never decided at the same time', async () => {
  await grant('recall', 'moment');
  const { w } = await memory(), plain = await companion();
  const meh = await save(w, takeout.meh), r = record([meh.record_id]), mid = ok(r, await plain.call(r)).moment.moment_id;
  const nope = await save(w, takeout.nope);
  const entered = deferred(), held = deferred();
  const replying = await companion({ hooks: { async beforeCommit() { entered.resolve(); await held.promise; } } }), silent = await companion();
  const a = words(mid, nope.record_id), pa = replying.call(a);
  await entered.promise;
  const n = noReply(mid), pn = silent.call(n);
  let waited = false;
  for (let i = 0; i < 400 && !waited; i++) {
    const pid = silent.transport.traces[0]?.pid;
    if (pid) waited = (await admin().query('SELECT wait_event_type FROM pg_stat_activity WHERE pid=$1', [pid])).rows[0]?.wait_event_type === 'Lock';
    if (!waited) await delay(5);
  }
  assert(waited, 'NO_REPLY_NEVER_WAITED');
  held.resolve();
  assert.equal(ok(a, await pa).created, true); fails(await pn, 'VERSION_CONFLICT', n);
  assert.equal(await count("pi1_memory_rpc_control_v1.moment_reactions WHERE type='no_reply'"), 0);
  await cleanBindings();
});

test('MO10 backend: disabled by default, strict before sending (no field for a verdict), never reports a forged reply as success', async () => {
  await grant('recall', 'moment');
  let sends = 0;
  const off = await createMomentRpcBackend({ origin, identity, credentials, fetchImpl: async () => { sends++; throw new Error('no'); } });
  const r0 = list(); fails(await off.dispatch(Buffer.from(JSON.stringify(r0)), 'Bearer ' + await token()), 'UNAVAILABLE', r0);
  const { call, transport } = await companion(), { w } = await memory();
  const meh = await save(w, takeout.meh), id = randomUUID();
  for (const bad of [mr('moment.react', { moment_id: id, reaction: { type: 'words', record_id: meh.record_id, feeling: 'annoyed' } }),
    mr('moment.react', { moment_id: id, reaction: { type: 'annoyed' } }), record([meh.record_id], { kind: 'rule' }),
    record([meh.record_id], { text: '第一行\n第二行' }), record([meh.record_id], { text: ' ' }), record([]),
    record([meh.record_id, meh.record_id]), record([1, 2, 3, 4, 5, 6].map(n => F.id(800 + n))),
    { ...list(), score: 1 }, { ...list(), version: 'moment-local.1' }, wreq('knowledge.propose', { record: takeout.meh }), mr('moment.delete', { moment_id: id })]) {
    fails(await call(bad), 'INVALID_REQUEST', null);
  }
  assert.deepEqual([sends, transport.traces.length], [0, 0]);
  const forge = change => companion({ fetchImpl: t => async (url, init) => {
    const real = await t.fetch(url, init), body = change(JSON.parse(await real.text())), text = JSON.stringify(body), headers = new Headers(real.headers);
    headers.set('content-length', String(Buffer.byteLength(text)));
    const forged = new Response(text, { status: 200, headers }); Object.defineProperty(forged, 'url', { value: url }); return forged;
  } });
  const base = record([meh.record_id], { id }); ok(base, await call(base));
  const nope = await save(w, takeout.nope); // Said after the moment, so a genuine reply.
  for (const [change, req] of [
    [b => ({ ...b, data: { ...b.data, moment: { ...b.data.moment, reactions: b.data.moment.reactions.map(x => ({ ...x, feeling: 'annoyed' })) } } }), () => words(id, nope.record_id)],
    [b => ({ ...b, data: { ...b.data, moment: { ...b.data.moment, text: '别的话' } } }), () => record([meh.record_id], { id })],
    [b => ({ ...b, data: { ...b.data, moment: { ...b.data.moment, reactions: [] } } }), () => words(id, nope.record_id)],
    [b => ({ ...b, request_id: randomUUID() }), () => list()],
    // A missing, short, unknown or invented standing is never passed on as a basis or a negation.
    [b => ({ ...b, data: { ...b.data, moment: { ...b.data.moment, about_standing: [] } } }), () => record([meh.record_id], { id })],
    [b => ({ ...b, data: { ...b.data, moment: { ...b.data.moment, about_standing: ['confirmed'] } } }), () => record([meh.record_id], { id })],
    [b => { const { about_standing: _, ...m } = b.data.moment; return { ...b, data: { ...b.data, moment: m } }; }, () => record([meh.record_id], { id })],
    [b => ({ ...b, data: { ...b.data, moment: { ...b.data.moment, reactions: b.data.moment.reactions.map(x => ({ ...x, standing: 'confirmed' })) } } }), () => words(id, nope.record_id)],
    [b => ({ ...b, data: { ...b.data, moment: { ...b.data.moment, reactions: b.data.moment.reactions.map(x => ({ ...x, standing: null })) } } }), () => words(id, nope.record_id)],
    [b => ({ ...b, data: { ...b.data, moment: { ...b.data.moment, about_standing: 'b' } } }), () => record([meh.record_id], { id })],
    // ...nor a missing, short, unknown or invented tone.
    [b => ({ ...b, data: { ...b.data, moment: { ...b.data.moment, about_tone: [] } } }), () => record([meh.record_id], { id })],
    [b => ({ ...b, data: { ...b.data, moment: { ...b.data.moment, about_tone: ['kidding'] } } }), () => record([meh.record_id], { id })],
    [b => { const { about_tone: _, ...m } = b.data.moment; return { ...b, data: { ...b.data, moment: m } }; }, () => record([meh.record_id], { id })],
    [b => ({ ...b, data: { ...b.data, moment: { ...b.data.moment, reactions: b.data.moment.reactions.map(x => ({ ...x, tone: 'kidding' })) } } }), () => words(id, nope.record_id)],
    [b => ({ ...b, data: { ...b.data, moment: { ...b.data.moment, reactions: b.data.moment.reactions.map(x => ({ ...x, tone: null })) } } }), () => words(id, nope.record_id)]]) {
    const r = req(); fails(await (await forge(change)).call(r), 'INTEGRITY_ERROR', r);
  }
  // "No reply" is a plain fact, not words that could be negated: it never carries a standing.
  const quiet = randomUUID(), q0 = record([meh.record_id], { id: quiet }); ok(q0, await call(q0));
  const q = noReply(quiet);
  fails(await (await forge(b => ({ ...b, data: { ...b.data, moment: { ...b.data.moment, reactions: b.data.moment.reactions.map(x => ({ ...x, standing: 'basis' })) } } }))).call(q), 'INTEGRITY_ERROR', q);
  fails(await (await forge(b => ({ ...b, data: { ...b.data, moment: { ...b.data.moment, reactions: b.data.moment.reactions.map(x => ({ ...x, tone: 'plain' })) } } }))).call(q), 'INTEGRITY_ERROR', q); // ...nor a tone.
  await admin().query("UPDATE pi15_control.sessions SET state='revoked' WHERE issuer=$1 AND session_id=$2", [issuer, S.sessionA]);
  const revoked = list(); fails(await call(revoked), 'UNAUTHENTICATED', revoked);
  await cleanBindings();
});

test('MO11 boundary: experiences only (no verdict column), insert-only, nobody by default, internals unreachable', async () => {
  const q = async (sql, params) => (await admin().query(sql, params)).rows[0].v;
  for (const t of ['pi14_core.items', 'pi14_core.revisions', 'pi16_core.revision_metadata', 'pi1_memory_rpc_control_v1.used_keys',
    'pi1_memory_rpc_control_v1.review_records', 'pi14_core.grants', 'pi1_memory_rpc_control_v1.tensions']) {
    for (const priv of ['INSERT', 'UPDATE', 'DELETE']) {
      assert.equal(await q('SELECT has_table_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_momenter_v1', t, priv]), false, t + priv);
    }
  }
  for (const t of ['moments', 'moment_about', 'moment_reactions']) {
    assert.equal(await q('SELECT has_table_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_momenter_v1', 'pi1_memory_rpc_control_v1.' + t, 'UPDATE']), false, t);
    for (const priv of ['SELECT', 'INSERT', 'UPDATE', 'DELETE']) {
      assert.equal(await q('SELECT has_table_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_gateway_v1', 'pi1_memory_rpc_control_v1.' + t, priv]), false, t + priv);
    }
  }
  assert.deepEqual(await q(`SELECT array_agg(column_name::text ORDER BY column_name) AS v FROM information_schema.columns
    WHERE table_schema='pi1_memory_rpc_control_v1' AND table_name='moment_reactions'`),
  ['moment_id', 'noted_at', 'owner_id', 'reaction_id', 'record_id', 'type']);
  for (const fn of ['pi1_memory_rpc_private_v1.apply_moment(jsonb)', 'pi1_memory_rpc_private_v1.tone_now(uuid,uuid)']) {
    assert.equal(await q('SELECT has_function_privilege($1,$2,$3) AS v', ['pi1_memory_rpc_gateway_v1', fn, 'EXECUTE']), false, fn);
  }
  assert.equal(await q("SELECT has_function_privilege('pi1_memory_rpc_momenter_v1','pi1_memory_rpc_private_v1.tone_now(uuid,uuid)','EXECUTE') AS v"), true);
  assert.equal(await q("SELECT count(*)::integer AS v FROM pi14_core.grants WHERE 'moment'=ANY(actions)"), 0);
  assert.deepEqual([...RPC_MOMENT_PROFILE.operations], ['moment.record', 'moment.react', 'moment.list']);
});
