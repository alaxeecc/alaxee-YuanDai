import { test as nodeTest, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { randomUUID, randomBytes, createSecretKey } from 'node:crypto';
import { start, reset, networkDenials, origin, issuer, subjects, gatewayToken, apiKey, clients, F, S } from './sql-fixtures.mjs';
import { installWrite, setWritePolicy, writeBridge } from './write-sql-fixtures.mjs';
import { installRecall, recallBridge } from './recall-sql-fixtures.mjs';
import { installTension } from './tension-sql-fixtures.mjs';
import { installMoment } from './moment-sql-fixtures.mjs';
import { installMeaning } from './meaning-sql-fixtures.mjs';
import { installTimely } from './timely-sql-fixtures.mjs';
import { installCorrection, correctionBridge } from './correction-sql-fixtures.mjs';
import { installKeep } from './keep-sql-fixtures.mjs';
import { requestContextA } from '../../contracts/identity/read-api-fixtures.mjs';
import { createWriteFingerprinter } from '../../contracts/memory-api/idempotency/fingerprint.mjs';
import { createMemoryApiClient } from '../../clients/memory-api/client.mjs';
import { createWriteRpcBackend } from './write-rpc-backend.mjs';
import { createRecallRpcBackend } from './recall-rpc-backend.mjs';
import { createCorrectionRpcBackend, RPC_CORRECTION_PROFILE } from './correction-rpc-backend.mjs';
import { validateCorrectionExchange, CORRECTION_VERSION } from './correction-request.mjs';
import { createReadRpcHttpServer } from './rpc-http-host.mjs';
import { bridge as clientBridge } from './http-client-bridge-fixture.mjs';

// "Memory cannot be deleted, only corrected by later memory." Asked about a separate "erase completely", the user said no:
// nothing is deleted. keep-local.0 makes that a database fact for every role, the administrator included.
// ONE shared fresh database: the guard is installed once and never removed, so the harness's own between-test reset
// (TRUNCATE ... CASCADE) is refused as well (KP02) and every test uses fresh synthetic records instead.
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
const KEEP = 'PI1_MEMORY_NEVER_ERASED';
async function refused(sql, params = [], client = admin()) {
  await assert.rejects(client.query(sql, params), e => e.message === KEEP, sql);
}
async function snapshot() {
  const out = {};
  for (const t of ['pi14_core.items', 'pi14_core.revisions', ...lived]) out[t] = await count(t);
  out.tombstoned = await count("pi14_core.items WHERE lifecycle_state='tombstoned'");
  out.erased = await count('pi14_core.revisions WHERE body_erased_at IS NOT NULL');
  return out;
}
const lived = ['pi16_core.revision_metadata', 'pi1_memory_rpc_control_v1.review_records', 'pi1_memory_rpc_control_v1.revision_reasons',
  'pi1_memory_rpc_control_v1.tensions', 'pi1_memory_rpc_control_v1.moments', 'pi1_memory_rpc_control_v1.moment_about',
  'pi1_memory_rpc_control_v1.moment_reactions', 'pi1_memory_rpc_control_v1.timely_quiets', 'pi1_memory_rpc_control_v1.corrections',
  'pi1_memory_rpc_control_v1.guess_links'];
let story; // One small shared life: a memory, the words that negated it, and the correction.
before(async () => {
  db = await start();
  await installWrite(db); await installRecall(db); await installTension(db); await installMoment(db); await installMeaning(db);
  await installTimely(db); await installCorrection(db);
  await reset(db); await setWritePolicy(db);
  await grant('recall', 'correct', 'review'); await enrollReview();
  await installKeep(db);
  console.log('KEEP_SQL_META ' + JSON.stringify({ engine: db.cluster.engine, ...db.cluster.settings, surface: 'keep-local.0',
    guarded: ['pi14_core.items', 'pi14_core.revisions', ...lived], postgrest_running: false, http_listener: false, cloud_run: false }));
  const w = await writer(), { call } = await corrector();
  const meh = await save(w, said('你说过：这家外卖味道一般', { words: '这家外卖味道一般' }, at));
  const forget = await save(w, said('你说过：忘了外卖那件事吧', { words: '忘了外卖那件事吧' }, at));
  const made = await run(call, negate(meh, forget));
  // A guess you said no to, and the same guess said differently, linked (correction-local.3).
  const guessOf = t => said(t, { guess: t }, null, { kind: 'preference', claimed_basis: 'inferred' });
  const early = await save(w, guessOf('推测：你不爱早起'));
  await run(call, negate(early, await save(w, said('你说过：不是', { words: '不是' }, at))));
  const later = await save(w, guessOf('推测：你早上起不来'));
  await run(call, cr('correction.same', { link_id: randomUUID(), record_id: later.record_id, version: 1, same_as_record_id: early.record_id }));
  story = { meh, forget, made };
});
after(async () => { if (db) await db.close(); assert.equal(networkDenials(), 0); console.log('KEEP_SQL_NETWORK_DENIALS 0'); });

test('KP01 a memory is never deleted, tombstoned or erased, not even by the administrator; everything about it stays', async () => {
  const { meh, forget, made } = story, ids = [F.ownerA, meh.record_id];
  const before = await snapshot();
  await refused('DELETE FROM pi14_core.items WHERE owner_id=$1 AND record_id=$2', ids);
  await refused('DELETE FROM pi14_core.items WHERE false'); // Not even a statement that would remove nothing.
  await refused("UPDATE pi14_core.items SET lifecycle_state='tombstoned' WHERE owner_id=$1 AND record_id=$2", ids);
  await refused('UPDATE pi14_core.revisions SET title=$3 WHERE owner_id=$1 AND record_id=$2', [...ids, '改写过的话']);
  await refused('DELETE FROM pi14_core.revisions WHERE owner_id=$1 AND record_id=$2', ids);
  await refused(`INSERT INTO pi14_core.revisions SELECT owner_id,record_id,version+100,gen_random_uuid(),version,actor_id,scope_id,domain,kind,
    sensitivity,'tombstoned',assertion_basis,NULL,NULL,clock_timestamp() FROM pi14_core.revisions WHERE owner_id=$1 AND record_id=$2`, ids);
  // The same, the way the older overlays' tests did it: inside a transaction. The guard still refuses first.
  try { await admin().query('BEGIN'); await refused('DELETE FROM pi14_core.items WHERE owner_id=$1 AND record_id=$2', ids); }
  finally { await admin().query('ROLLBACK'); }
  assert.deepEqual(await snapshot(), before);
  for (const m of [meh, forget]) {
    const got = await recall(m.record_id);
    assert.equal(got.status, 'ok'); assert.deepEqual(got.data.item.payload, m.record.payload);
  }
  const { call } = await corrector(), s = (await run(call, of(meh))).records[0];
  assert.deepEqual([s.standing, s.corrections], ['negated', [made.correction]]); // The correction is still told, whole.
  await cleanBindings();
});

test('KP02 no wholesale wipe either: TRUNCATE (with CASCADE), the account row, and the test harness reset are refused', async () => {
  const before = await snapshot();
  for (const t of ['pi14_core.items', 'pi14_core.revisions', 'pi14_core.principals']) await refused(`TRUNCATE ${t} CASCADE`);
  await assert.rejects(admin().query('DELETE FROM pi14_core.principals WHERE owner_id=$1', [F.ownerA])); // Memories still refer to it.
  await assert.rejects(reset(db), e => e.message === KEEP); // The harness's own between-test reset is refused.
  assert.deepEqual(await snapshot(), before);
  assert.equal(await count('pi14_core.principals WHERE owner_id=$1', [F.ownerA]), 1);
});

test('KP03 what was lived through together is never deleted; numbers derived from memory may be rebuilt', async () => {
  const before = await snapshot();
  assert.deepEqual([before['pi1_memory_rpc_control_v1.corrections'], before['pi1_memory_rpc_control_v1.guess_links']], [2, 1]);
  assert(before['pi16_core.revision_metadata'] > 0);
  for (const t of lived) { await refused(`DELETE FROM ${t}`); await refused(`TRUNCATE ${t} CASCADE`); }
  assert.deepEqual(await snapshot(), before);
  // Derived, rebuildable, not memory: deleting them is allowed and touches no memory.
  for (const t of ['pi1_memory_rpc_control_v1.meaning_vectors', 'pi1_memory_rpc_control_v1.timely_anchors']) await admin().query(`DELETE FROM ${t}`);
  assert.deepEqual(await snapshot(), before);
});

test('KP04 ordinary life goes on: new memories, a new version beside the old, a rejected guess kept, negations and changes of mind', async () => {
  const w = await writer(), { call } = await corrector();
  const spicy = await save(w, said('你说过：我喜欢辣的', { words: '我喜欢辣的' }, at));
  const newer = await revise(w, spicy, said('你说过：我喜欢微辣', { words: '我喜欢微辣' }, at));
  assert.equal(newer.version, 2);
  assert.deepEqual((await admin().query('SELECT version::integer AS version,title FROM pi14_core.revisions WHERE owner_id=$1 AND record_id=$2 ORDER BY version',
    [F.ownerA, spicy.record_id])).rows, [{ version: 1, title: '你说过：我喜欢辣的' }, { version: 2, title: '你说过：我喜欢微辣' }]);
  const guess = await save(w, said('推测：你在节食', { guess: true }, null, { claimed_basis: 'inferred' }));
  await review(w, guess.record_id, 1, 'reject');
  assert.deepEqual((await admin().query(`SELECT i.lifecycle_state,r.payload FROM pi14_core.items i JOIN pi14_core.revisions r
    ON (r.owner_id,r.revision_id)=(i.owner_id,i.current_revision_id) WHERE i.owner_id=$1 AND i.record_id=$2`, [F.ownerA, guess.record_id])).rows,
    [{ lifecycle_state: 'rejected', payload: { guess: true } }]); // Rejected, and still kept as it was.
  const notSo = await save(w, said('你说过：其实不太能吃辣', { words: '其实不太能吃辣' }, at));
  const n = negate({ record_id: spicy.record_id, version: 2 }, notSo); const made = await run(call, n);
  const back = await save(w, said('你说过：微辣还是可以的', { words: '微辣还是可以的' }, at));
  const undone = await run(call, withdraw(n.body.correction_id, back));
  assert.deepEqual([made.correction.applies, undone.changed, undone.correction.state], [true, true, 'withdrawn']);
  const s = (await run(call, of({ record_id: spicy.record_id }, guess))).records;
  assert.deepEqual(s.map(x => [x.standing, x.corrections.length]), [['basis', 1], ['negated', 0]]);
  await cleanBindings();
});

test('KP05 the guard cannot be switched off from the service side: no role owns the tables, may add or disable triggers, or skip them', async () => {
  const q = async (sql, params) => (await admin().query(sql, params)).rows;
  const tables = ['pi14_core.items', 'pi14_core.revisions', ...lived];
  const triggers = await q(`SELECT c.oid::regclass::text AS t, count(*)::integer AS n, bool_and(g.tgenabled='O') AS on FROM pg_trigger g
    JOIN pg_class c ON c.oid=g.tgrelid WHERE g.tgname LIKE 'pi1_keep_%' GROUP BY 1 ORDER BY 1`);
  assert.deepEqual(triggers.map(r => [r.t, r.n, r.on]),
    tables.map(t => [t, t === 'pi14_core.items' || t === 'pi14_core.revisions' ? 3 : 2, true]).sort((a, b) => a[0] < b[0] ? -1 : 1));
  const roles = (await q("SELECT rolname FROM pg_roles WHERE (rolname LIKE 'pi14_%' OR rolname LIKE 'pi15_%' OR rolname LIKE 'pi16_%' OR rolname LIKE 'pi1_%' OR rolname='authenticator') AND rolname<>'pi14_admin' ORDER BY 1")).map(r => r.rolname);
  assert(roles.includes('pi1_memory_rpc_corrector_v1') && roles.includes('pi1_memory_rpc_gateway_v1') && roles.length > 10, roles.join());
  for (const role of roles) {
    assert.equal((await q('SELECT rolsuper OR rolbypassrls AS v FROM pg_roles WHERE rolname=$1', [role]))[0].v, false, role);
    for (const t of tables) {
      const [r] = await q(`SELECT has_table_privilege($1,$2,'TRIGGER') OR has_table_privilege($1,$2,'TRUNCATE') AS bad,
        pg_has_role($1,(SELECT relowner FROM pg_class WHERE oid=$2::regclass),'USAGE') AS owns`, [role, t]);
      if (role === 'pi14_owner') continue; // The NOLOGIN owner of the core tables itself: checked below (no login, no members).
      assert.deepEqual([r.bad, r.owns], [false, false], role + ' ' + t);
    }
    assert.equal((await q("SELECT has_function_privilege($1,'pi1_memory_rpc_private_v1.never_erased()','EXECUTE') AS v", [role]))[0].v, false, role);
  }
  assert.equal((await q("SELECT rolcanlogin AS v FROM pg_roles WHERE rolname='pi14_owner'"))[0].v, false);
  assert.equal((await q("SELECT count(*)::integer AS v FROM pg_auth_members m JOIN pg_roles r ON r.oid=m.roleid WHERE r.rolname='pi14_owner'"))[0].v, 0);
  // Trying from a service role, inside a rolled-back transaction: not the owner, and may not turn triggers off.
  for (const [role, sql] of [['pi1_memory_rpc_corrector_v1', 'ALTER TABLE pi14_core.items DISABLE TRIGGER pi1_keep_items_delete'],
    ['pi1_memory_rpc_writer_v1', 'DROP TRIGGER pi1_keep_revisions_change ON pi14_core.revisions'],
    ['pi1_memory_rpc_corrector_v1', 'ALTER TABLE pi1_memory_rpc_control_v1.corrections DISABLE TRIGGER ALL'],
    ['pi1_memory_rpc_gateway_v1', "SET session_replication_role='replica'"]]) {
    try {
      await admin().query('BEGIN'); await admin().query(`SET LOCAL ROLE ${role}`);
      await assert.rejects(admin().query(sql), e => /must be owner|permission denied/.test(e.message), role + ': ' + sql);
    } finally { await admin().query('ROLLBACK'); }
  }
});
