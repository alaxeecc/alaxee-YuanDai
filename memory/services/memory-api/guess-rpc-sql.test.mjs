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
import { requestContextA } from '../../contracts/identity/read-api-fixtures.mjs';
import { createWriteFingerprinter } from '../../contracts/memory-api/idempotency/fingerprint.mjs';
import { createMemoryApiClient } from '../../clients/memory-api/client.mjs';
import { createWriteRpcBackend } from './write-rpc-backend.mjs';
import { createRecallRpcBackend } from './recall-rpc-backend.mjs';
import { createCorrectionRpcBackend } from './correction-rpc-backend.mjs';
import { CORRECTION_VERSION } from './correction-request.mjs';
import { createRecallMarkedRpcBackend } from './recall-marked-rpc-backend.mjs';
import { RECALL_MARKED_VERSION, validateRecallMarkedExchange } from './recall-marked-request.mjs';
import { createTensionRpcBackend, RPC_TENSION_PROFILE } from './tension-rpc-backend.mjs';
import { TENSION_VERSION, validateTensionExchange } from './tension-request.mjs';
import { createMomentRpcBackend, RPC_MOMENT_PROFILE } from './moment-rpc-backend.mjs';
import { MOMENT_VERSION, validateMomentExchange } from './moment-request.mjs';
import { createMeaningRpcBackend, RPC_MEANING_PROFILE } from './meaning-rpc-backend.mjs';
import { MEANING_VERSION, encodeVector, validateMeaningExchange } from './meaning-request.mjs';
import { createTimelyRpcBackend, RPC_TIMELY_PROFILE } from './timely-rpc-backend.mjs';
import { TIMELY_VERSION, validateTimelyExchange } from './timely-request.mjs';
import { addDays } from './timely-cues.mjs';
import { createReadRpcHttpServer } from './rpc-http-host.mjs';
import { bridge as clientBridge } from './http-client-bridge-fixture.mjs';

// "猜的事情，用得小心点" (user choice `soft_use_of_guess`, Companion §4.6 item 1: passing a guess off as something you
// said is a trust error that cannot be taken back). "你好像不爱早起" is the partner's guess, even after you said "对":
// wherever a memory is handed out -- recalled, found by meaning, offered at the right time, asked about, or a moment is
// about it -- it says whose it is ('source': user_stated / inferred / observed / unknown, the 0.1 record's own words),
// so it can be used as a reference, with room in the wording ("我猜你可能……"), never as "你说过". One "不是" from you
// and it is no longer used as a basis (told, marked negated, never hidden); a guess you never confirmed, or rejected,
// is handed out nowhere. How to word a guess is the model's judgement; only "whose it is" is a fact told everywhere.
// Backends (actual SDK, ES256) -> TEST-ONLY SDK/PG bridges -> fresh PostgreSQL 17 over its own Unix socket.
const test = (name, fn) => nodeTest(name, { timeout: 30000 }, fn);
const authority = 'memory.synthetic.invalid', serviceOrigin = 'https://' + authority;
const key = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign', 'verify']);
const publicKey = { ...await crypto.subtle.exportKey('jwk', key.publicKey), kid: 'guess-rpc-sql', alg: 'ES256', use: 'sig' };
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
const at = '2026-06-12T22:30:00.000Z';
const said = (title, payload, changes = {}) => ({ domain: 'engineering', kind: 'fact', title, payload,
  scope: structuredClone(requestContextA.scope), source_refs: [], claimed_basis: 'user_stated', observed_at: at,
  valid_from: null, valid_until: null, ...changes });
const words = w => said('你说过：' + w, { words: w });
const guessOf = g => said('推测：' + g, { guess: g }, { kind: 'preference', claimed_basis: 'inferred', observed_at: null });
let keyN = 0;
const wreq = (operation, body) => ({ api_version: '0.1', request_id: randomUUID(), operation, context: structuredClone(requestContextA),
  body, idempotency_key: 'synthetic-guess-key-' + String(++keyN).padStart(4, '0') });
async function save(w, record) {
  const reply = await w.dispatch(wreq('knowledge.propose', { record }), { accessToken: await token() });
  assert.equal(reply.status, 'ok', JSON.stringify(reply)); return { ...reply.data, record };
}
async function review(w, m, decision) {
  const reply = await w.dispatch(wreq('knowledge.review', { record_id: m.record_id, expected_version: await current(m), decision }), { accessToken: await token() });
  assert.equal(reply.status, 'ok', JSON.stringify(reply)); return reply.data;
}
const env = v => (operation, body) => ({ version: v, request_id: randomUUID(), operation, context: structuredClone(requestContextA), body });
const rm = env(RECALL_MARKED_VERSION), tq = env(TENSION_VERSION), mq = env(MOMENT_VERSION), nq = env(MEANING_VERSION), sq = env(TIMELY_VERSION);
const admin = () => db.cluster.admin;
const count = async (sql, params = []) => (await admin().query(`SELECT count(*)::integer AS n FROM ${sql}`, params)).rows[0].n;
const current = async m => (await admin().query('SELECT current_version::integer AS v FROM pi14_core.items WHERE record_id=$1', [m.record_id])).rows[0].v;
const grant = (...actions) => admin().query('UPDATE pi14_core.grants SET actions=actions||$2::text[] WHERE grant_id=$1', [F.grantA, actions]);
const enrollReview = () => admin().query('INSERT INTO pi1_memory_rpc_control_v1.review_clients VALUES ($1,$2)', [F.ownerA, clients.a]);
const epochs = async () => (await admin().query('SELECT policy_epoch::text,data_epoch::text FROM pi14_core.principals WHERE owner_id=$1', [F.ownerA])).rows[0];
function deepFrozen(value) {
  return value === null || typeof value !== 'object' || (Object.isFrozen(value) && Object.values(value).every(deepFrozen));
}
async function cleanBindings() {
  for (const table of ['pi14_fixture.bindings', 'pi15_control.bound_sessions', 'pi1_memory_rpc_control_v1.bound_clients']) {
    assert.equal(await count(`${table} WHERE session_login='authenticator'`), 0);
  }
}
const MODEL = 'synthetic-unit@3';
const today = () => new Date().toISOString().slice(0, 10);
async function side(create, bridge, { fetchImpl } = {}) {
  const transport = bridge(db);
  const backend = await create({ origin, enabled: true, fetchImpl: fetchImpl ? fetchImpl(transport) : transport.fetch, identity, credentials });
  const call = async r => backend.dispatch(Buffer.from(JSON.stringify(r)), 'Bearer ' + await token());
  return Object.assign(call, { transport });
}
// Everything that can hand a memory out to the partner, and what each says about it.
async function surfaces() {
  const sure = async (send, validate, r) => {
    const reply = await send(r); assert.equal(reply.status, 'ok', JSON.stringify(reply)); assert(validate(r, reply), JSON.stringify(reply));
    assert(deepFrozen(reply)); return reply.data;
  };
  const s = {
    recall: await side(createRecallMarkedRpcBackend, recallMarkedBridge), ask: await side(createTensionRpcBackend, tensionBridge),
    note: await side(createMomentRpcBackend, momentBridge), find: await side(createMeaningRpcBackend, meaningBridge),
    soon: await side(createTimelyRpcBackend, timelyBridge), correct: await side(createCorrectionRpcBackend, correctionBridge),
  };
  return {
    ...s, sure,
    index: async (m, v) => sure(s.find, validateMeaningExchange, nq('meaning.index', { record_id: m.record_id, version: await current(m), model_id: MODEL, vector: encodeVector(v) })),
    // The time words must be words in that memory itself (never an invented reason), read on the device.
    anchor: async (m, w) => sure(s.soon, validateTimelyExchange, sq('timely.anchor', { record_id: m.record_id, version: await current(m), words: w, on: addDays(today(), 1), yearly: false })),
    raise: (a, b, question = '你之前不是说喜欢早起吗？') => sure(s.ask, validateTensionExchange, tq('tension.raise', { tension_id: randomUUID(), record_ids: [a.record_id, b.record_id], question })),
    moment: (...ms) => sure(s.note, validateMomentExchange, mq('moment.record', { moment_id: randomUUID(), kind: 'suggestion', text: '周末要不要早点出门？', about_record_ids: ms.map(m => m.record_id) })),
    look: async () => {
      const found = (await sure(s.recall, validateRecallMarkedExchange, rm('knowledge.search', { query: '：', filter: { states: ['active', 'candidate'] }, page: { limit: 20, cursor: null } }))).items;
      const ts = (await sure(s.ask, validateTensionExchange, tq('tension.list', { record_id: null }))).tensions;
      const ms = (await sure(s.note, validateMomentExchange, mq('moment.list', { about_record_id: null, kind: null }))).moments;
      const meant = (await sure(s.find, validateMeaningExchange, nq('meaning.search', { model_id: MODEL, vector: encodeVector([1, 0, 0]), limit: 10 }))).matches;
      const offered = (await sure(s.soon, validateTimelyExchange, sq('timely.candidates', { today: today(), horizon_days: 14, limit: 10, meaning: null }))).candidates;
      const pairs = (ids, xs) => Object.fromEntries(ids.map((id, i) => [id, xs[i]]));
      return {
        recalled: Object.fromEntries(found.map(e => [e.memory.record_id, [e.memory.assertion_basis, e.standing]])),
        asked: Object.assign({}, ...ts.map(t => pairs(t.record_ids, t.record_ids.map((_, i) => [t.record_source[i], t.record_standing[i]])))),
        answers: ts.map(t => t.answer_source), about: Object.assign({}, ...ms.map(m => pairs(m.about_record_ids, m.about_record_ids.map((_, i) => [m.about_source[i], m.about_standing[i]])))),
        replies: ms.flatMap(m => m.reactions.map(r => r.source)),
        found: Object.fromEntries(meant.map(x => [x.record_id, [x.source, x.standing]])),
        offered: Object.fromEntries(offered.map(x => [x.record_id, [x.source, x.standing]])),
      };
    },
  };
}
before(async () => {
  db = await start();
  await installWrite(db); await installRecall(db); await installTension(db); await installMoment(db); await installMeaning(db);
  await installTimely(db); await installCorrection(db);
  console.log('GUESS_RPC_SQL_META ' + JSON.stringify({ engine: db.cluster.engine, ...db.cluster.settings,
    surfaces: [RECALL_MARKED_VERSION, MEANING_VERSION, TIMELY_VERSION, TENSION_VERSION, MOMENT_VERSION],
    transport: 'surface backends/SDK + in-process SDK/PG bridges + fresh PG Unix socket; memories via official client',
    postgrest_running: false, http_listener: false, cloud_run: false }));
});
beforeEach(async () => {
  await reset(db); await setWritePolicy(db);
  await admin().query(`INSERT INTO pi1_memory_rpc_control_v1.meaning_models VALUES ('${MODEL}',3) ON CONFLICT DO NOTHING`);
});
after(async () => { if (db) await db.close(); assert.equal(networkDenials(), 0); console.log('GUESS_RPC_SQL_NETWORK_DENIALS 0'); });

test('GS01 "你好像不爱早起" (its guess, even after you said "对") is told as a guess everywhere; your own words as yours', async () => {
  await grant('recall', 'review', 'ask', 'moment', 'meaning', 'timely'); await enrollReview();
  const w = await writer(), s = await surfaces();
  const guess = await save(w, guessOf('你好像不爱早起'));
  await review(w, guess, 'confirm'); // "对": now usable, still a guess.
  const sleepIn = await save(w, words('周末我想睡到自然醒'));
  await s.index(guess, [1, 0, 0]); await s.index(sleepIn, [0, 1, 0]);
  await s.anchor(guess, '早起'); await s.anchor(sleepIn, '周末');
  const t = await s.raise(guess, sleepIn); await s.moment(guess, sleepIn);
  const answer = await save(w, words('其实周末才想睡懒觉，平时还好'));
  await s.sure(s.ask, validateTensionExchange, tq('tension.resolve', { tension_id: t.tension.tension_id, outcome: 'answered', answer_record_id: answer.record_id }));
  const m = (await s.sure(s.note, validateMomentExchange, mq('moment.list', { about_record_id: null, kind: null }))).moments[0];
  await s.sure(s.note, validateMomentExchange, mq('moment.react', { moment_id: m.moment_id, reaction: { type: 'words', record_id: answer.record_id } }));
  const before = { epochs: await epochs(), revisions: await count('pi14_core.revisions') };
  const G = ['inferred', 'basis'], U = ['user_stated', 'basis'];
  const both = { [guess.record_id]: G, [sleepIn.record_id]: U };
  assert.deepEqual(await s.look(), { recalled: { ...both, [answer.record_id]: U }, asked: both, answers: ['user_stated'], about: both,
    replies: ['user_stated'], found: both, offered: both });
  assert.deepEqual({ epochs: await epochs(), revisions: await count('pi14_core.revisions') }, before); // Telling changes nothing.
  // The 0.1 recall is unchanged: no added field (its record already carries assertion_basis).
  const plain = await (await recaller()).dispatch({ api_version: '0.1', request_id: randomUUID(), operation: 'knowledge.get', context: structuredClone(requestContextA), body: { record_id: guess.record_id } }, { accessToken: await token() });
  assert.deepEqual([plain.status, plain.data.item.assertion_basis, Object.hasOwn(plain.data.item, 'source')], ['ok', 'inferred', false]);
  await cleanBindings();
});

test('GS02 one "不是" and it is no longer used as a basis, still told as a guess; unconfirmed or rejected guesses are handed out nowhere', async () => {
  await grant('recall', 'review', 'ask', 'moment', 'meaning', 'timely', 'correct'); await enrollReview();
  const w = await writer(), s = await surfaces();
  const guess = await save(w, guessOf('你好像不爱早起')); await review(w, guess, 'confirm');
  const run = await save(w, words('我每天早上跑步'));
  await s.index(guess, [1, 0, 0]); await s.index(run, [0, 1, 0]); await s.anchor(guess, '早起'); await s.raise(guess, run); await s.moment(guess);
  // "不是，我其实挺喜欢早起的": your words, said after the guess was confirmed.
  const no = await save(w, words('不是，我其实挺喜欢早起的'));
  const c = await s.correct({ version: CORRECTION_VERSION, request_id: randomUUID(), operation: 'correction.record', context: structuredClone(requestContextA),
    body: { correction_id: randomUUID(), about_record_id: guess.record_id, version: await current(guess), said_record_id: no.record_id } });
  assert.equal(c.status, 'ok', JSON.stringify(c));
  const N = ['inferred', 'negated'], U = ['user_stated', 'basis'];
  const seen = await s.look();
  // Not hidden, not deleted, not taboo: still told, as a guess, no longer a basis -- in every place.
  assert.deepEqual([seen.recalled[guess.record_id], seen.asked[guess.record_id], seen.about[guess.record_id], seen.found[guess.record_id], seen.offered[guess.record_id]], [N, N, N, N, N]);
  assert.deepEqual([seen.recalled[no.record_id], seen.asked[run.record_id], seen.found[run.record_id]], [U, U, U]);
  // A guess you never confirmed ("你可能不喝咖啡"), or one you rejected, is not handed out anywhere.
  const pending = await save(w, guessOf('你可能不喝咖啡')), rejected = await save(w, guessOf('你可能不爱运动'));
  await review(w, rejected, 'reject');
  for (const g of [pending, rejected]) {
    for (const [send, r] of [
      [s.find, nq('meaning.index', { record_id: g.record_id, version: await current(g), model_id: MODEL, vector: encodeVector([1, 0, 0]) })],
      [s.soon, sq('timely.anchor', { record_id: g.record_id, version: await current(g), words: '明天', on: addDays(today(), 1), yearly: false })],
      [s.ask, tq('tension.raise', { tension_id: randomUUID(), record_ids: [g.record_id, run.record_id], question: '你不喝咖啡吗？' })],
      [s.note, mq('moment.record', { moment_id: randomUUID(), kind: 'suggestion', text: '给你点杯茶？', about_record_ids: [g.record_id] })]]) {
      const reply = await send(r); assert.equal(reply.error?.code, 'NOT_FOUND', JSON.stringify(reply));
    }
  }
  const again = await s.look();
  for (const g of [pending, rejected]) assert(!Object.values(again).some(v => v && typeof v === 'object' && Object.hasOwn(v, g.record_id)), 'nowhere');
  // (A confirmed guess is no longer up for review; your "不是" to it is the correction above.)
  await cleanBindings();
});

test('GS03 the device checks "whose it is" is told, in known words, for each memory; old versions refused by device and database', async () => {
  await grant('recall', 'review', 'ask', 'moment', 'meaning', 'timely'); await enrollReview();
  const w = await writer(), s = await surfaces();
  const guess = await save(w, guessOf('你好像不爱早起')); await review(w, guess, 'confirm');
  const run = await save(w, words('我每天早上跑步'));
  await s.index(guess, [1, 0, 0]); await s.anchor(guess, '早起'); const t = await s.raise(guess, run);
  const m = await s.moment(guess);
  const no = await save(w, words('没有，我起得挺早'));
  await s.sure(s.note, validateMomentExchange, mq('moment.react', { moment_id: m.moment.moment_id, reaction: { type: 'words', record_id: no.record_id } }));
  const m2 = await s.moment(run); // Another moment, where you did not reply: "no reply" is not words, so it has no source.
  await s.sure(s.note, validateMomentExchange, mq('moment.react', { moment_id: m2.moment.moment_id, reaction: { type: 'no_reply' } }));
  const forge = (create, bridge, change) => side(create, bridge, { fetchImpl: tr => async (url, init) => {
    const r = await tr.fetch(url, init), b = JSON.parse(await r.text());
    if (b.status === 'ok') b.data = change(b.data);
    const text = JSON.stringify(b), headers = new Headers(r.headers); headers.set('content-length', String(Buffer.byteLength(text)));
    const forged = new Response(text, { status: 200, headers }); Object.defineProperty(forged, 'url', { value: url }); return forged;
  } });
  const integrity = async (create, bridge, change, r) => {
    const reply = await (await forge(create, bridge, change))(r);
    assert.deepEqual([reply.status, reply.error?.code], ['error', 'INTEGRITY_ERROR'], JSON.stringify(change.toString()));
  };
  const search = () => nq('meaning.search', { model_id: MODEL, vector: encodeVector([1, 0, 0]), limit: 5 });
  const mapM = f => d => ({ ...d, matches: d.matches.map(f) });
  for (const f of [x => { const { source: _, ...rest } = x; return rest; }, x => ({ ...x, source: 'yours' }), x => ({ ...x, source: null }), x => ({ ...x, source: ['inferred'] })]) {
    await integrity(createMeaningRpcBackend, meaningBridge, mapM(f), search());
  }
  const cands = () => sq('timely.candidates', { today: today(), horizon_days: 14, limit: 10, meaning: null });
  const mapC = f => d => ({ ...d, candidates: d.candidates.map(f) });
  for (const f of [x => { const { source: _, ...rest } = x; return rest; }, x => ({ ...x, source: 'guess' }), x => ({ ...x, source: null })]) {
    await integrity(createTimelyRpcBackend, timelyBridge, mapC(f), cands());
  }
  const tlist = () => tq('tension.list', { record_id: null });
  const mapT = f => d => ({ ...d, tensions: d.tensions.map(f) });
  for (const f of [x => { const { record_source: _, ...rest } = x; return rest; }, x => ({ ...x, record_source: [x.record_source[0]] }),
    x => ({ ...x, record_source: [x.record_source[0], 'you'] }), x => ({ ...x, answer_source: 'user_stated' }), x => ({ ...x, record_source: 'inferred' })]) {
    await integrity(createTensionRpcBackend, tensionBridge, mapT(f), tlist());
  }
  const mlist = () => mq('moment.list', { about_record_id: null, kind: null });
  const mapMo = f => d => ({ ...d, moments: d.moments.map(f) });
  for (const f of [x => { const { about_source: _, ...rest } = x; return rest; }, x => ({ ...x, about_source: [] }), x => ({ ...x, about_source: ['mine'] }),
    x => ({ ...x, reactions: x.reactions.map(r => (r.type === 'no_reply' ? { ...r, source: 'user_stated' } : r)) }),
    x => ({ ...x, reactions: x.reactions.map(r => (r.type === 'words' ? { ...r, source: null } : r)) }),
    x => ({ ...x, reactions: x.reactions.map(r => { const { source: _, ...rest } = r; return rest; }) })]) {
    await integrity(createMomentRpcBackend, momentBridge, mapMo(f), mlist());
  }
  assert.deepEqual([t.tension.answer_source, t.tension.record_source.length], [null, 2]); // Unanswered: no answer, no source.
  // The versions before "whose it is" are refused: by the device before sending, and by the database itself.
  const invalid = v => ({ version: v, request_id: null, operation: null, status: 'error', error: { code: 'INVALID_REQUEST', retryable: false } });
  for (const [send, r, old, profile] of [[s.find, search(), 'meaning-local.2', RPC_MEANING_PROFILE], [s.soon, cands(), 'timely-local.2', RPC_TIMELY_PROFILE],
    [s.ask, tlist(), 'tension-local.3', RPC_TENSION_PROFILE], [s.note, mlist(), 'moment-local.2', RPC_MOMENT_PROFILE]]) {
    const sends = send.transport.traces.length;
    assert.deepEqual(await send({ ...r, version: old }), invalid(r.version));
    assert.equal(send.transport.traces.length, sends); // Never sent.
    assert.equal((await send(r)).status, 'ok');
    const forged = structuredClone(send.transport.traces.at(-1).args);
    forged.p_request = { ...forged.p_request, version: old, request_id: randomUUID() };
    const direct = JSON.parse(await (await send.transport.fetch(origin + profile.path, { method: 'POST', redirect: 'error',
      headers: { 'content-profile': profile.schema, authorization: 'Bearer ' + gatewayToken, apikey: apiKey }, body: JSON.stringify(forged) })).text());
    assert.deepEqual(direct, invalid(r.version), old);
  }
  await cleanBindings();
});

test('GS04 boundary: "whose it is" is read with each surface\'s own rights; the gateway and others cannot call it', async () => {
  const q = async (sql, params) => (await admin().query(sql, params)).rows[0].v;
  const fn = 'pi1_memory_rpc_private_v1.source_now(uuid,uuid)';
  const may = role => q('SELECT has_function_privilege($1,$2,$3) AS v', [role, fn, 'EXECUTE']);
  assert.deepEqual(await Promise.all(['pi1_memory_rpc_asker_v1', 'pi1_memory_rpc_momenter_v1', 'pi1_memory_rpc_meaning_v1', 'pi1_memory_rpc_timely_v1',
    'pi1_memory_rpc_gateway_v1', 'pi1_memory_rpc_executor_v1', 'pi1_memory_rpc_corrector_v1', 'public'].map(may)), [true, true, true, true, false, false, false, false]);
  // Not a definer: it reads with the caller's own row rules (only that person's memories) and changes nothing.
  assert.deepEqual(await q(`SELECT jsonb_build_array(p.prosecdef,p.provolatile) AS v FROM pg_proc p WHERE p.oid=$1::regprocedure`, [fn]), [false, 's']);
  // As a surface role but outside any request (no bound person), it sees nobody's memories.
  const rid = (await admin().query('SELECT record_id FROM pi14_core.items WHERE owner_id=$1 LIMIT 1', [F.ownerA])).rows[0].record_id;
  assert.notEqual(await q(`SELECT ${fn.replace('(uuid,uuid)', '')}($1,$2) AS v`, [F.ownerA, rid]), null); // The admin sees it...
  try {
    await admin().query('BEGIN'); await admin().query('SET LOCAL ROLE pi1_memory_rpc_meaning_v1');
    assert.equal(await q(`SELECT ${fn.replace('(uuid,uuid)', '')}($1,$2) AS v`, [F.ownerA, rid]), null); // ...the role alone does not.
  } finally { await admin().query('ROLLBACK'); }
});
