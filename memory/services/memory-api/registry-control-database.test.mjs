/** NEW local-only integration. Actual Worker pg-cloudflare/native local binding/PG protocol, NOT hosted Hyperdrive or human authentication. */
import assert from 'node:assert/strict';
import { test as nodeTest, before, afterEach, after } from 'node:test';
import { randomUUID } from 'node:crypto';
import { createLocalRegistryControlDatabase } from './registry-control-database.mjs';
import { database, runtime, counters, scope, disposeAll } from './registry-control-database-fixtures.mjs';
let mayStart = true;
const test = (name, fn) => nodeTest(name, { timeout: 20000 }, async t => {
  if (!mayStart) { t.skip('RCD_STOPPED_AFTER_FIRST_FAILURE_NO_TRANSPORT_FALLBACK_OR_RETRY'); return; }
  mayStart = false; // Also stays closed if this callback is cancelled/times out before its own catch can run.
  try { await fn(); if (!t.signal.aborted) mayStart = true; }
  catch (error) { console.log('RCD_STOPPED_AFTER_FAILURE ' + name.slice(0, 5)); throw error; }
});
const flags = { registryStopConfirmed: false, authorizationGranted: false, credentialsPublished: false, hostedAdmission: false };
async function within(promise, tag) { let timer; try { return await Promise.race([promise,
  new Promise((_, reject) => { timer = setTimeout(() => reject(new Error(tag)), 5000); })]); } finally { clearTimeout(timer); } }
function body(r, response) {
  const h = new Headers(response.headers), b = JSON.parse(response.body); assert.equal(h.get('cache-control'), 'no-store'); assert.equal(h.has('set-cookie'), false);
  assert.equal(h.has('access-control-allow-origin'), false); assert.equal(h.get('referrer-policy'), 'no-referrer');
  for (const k of [...Object.keys(flags), 'independentCurrentnessEstablished', 'productionControlAuthenticated']) assert.equal(b[k], false);
  for (const v of [r.token, r.targetId, r.config.accountId, r.config.controllerId, r.config.audience, r.config.objectId]) assert.equal(response.body.includes(v), false, 'RCD_PRIVATE_RESPONSE_LEAK');
  return b;
}
function denied(r, response) { assert.equal(response.status, 503); assert.equal(body(r, response).code, 'REGISTRY_CONTROL_UNAVAILABLE'); }
async function confirm(r) { const result = await r.call('stop/confirmation'); assert.equal(result.status, 200, 'RCD_CONFIRM_FAILED'); return body(r, result).confirmation; }
async function staged(r, d) { const before = await d.registration(); await r.prepare(before); const s = await r.snapshot(); assert.equal(s.intent.phase, 'staged');
  assert.deepEqual(JSON.parse(s.intent.before_image), before); return s; }
async function dispatch(r, d) { const s = await staged(r, d), nonce = await confirm(r), result = await r.call('stop', { confirmation: nonce }); return { before: s, nonce, result }; }
async function pending(r, d) { const v = await dispatch(r, d); assert.equal(v.result.status, 200, 'RCD_STOP_FAILED'); assert.equal(body(r, v.result).disposition, 'DISPATCH_UNCONFIRMED');
  const s = await r.snapshot(); assert.equal(s.intent.phase, 'pending'); for (const k of ['operation_id', 'before_image', 'after_image', 'profile', 'object_id', 'target_id']) assert.equal(s.intent[k], v.before.intent[k]); return s; }
async function observed(r, outcome) { const result = await r.call('observe-original'); assert.equal(result.status, 200, 'RCD_OBSERVATION_FAILED'); const b = body(r, result);
  assert.equal(b.observation.observationWriteAcknowledged, true); assert.equal(b.observation.history.at(-1).observationOutcome, outcome); return b; }
async function status(r, count) { const result = await r.call('status'); assert.equal(result.status, 200, 'RCD_STATUS_FAILED'); const b = body(r, result);
  assert.equal(b.intent.phase, 'pending'); assert.equal(b.observation.observationCount, count); assert.equal(b.observation.observationWriteAcknowledged, false); return b; }
async function reopen(r, d, options = {}) { const directory = r.directory; await r.close(); return runtime(d, { directory, ...options }); }
const sameIntent = async (r, s) => assert.deepEqual((await r.snapshot()).intent, s.intent);
before(() => console.log('REGISTRY_CONTROL_DATABASE_LOCAL_META ' + JSON.stringify(scope)));
afterEach(() => { try { const c = counters(); for (const k of ['open_runtimes', 'open_databases', 'open_relays', 'network_denials', 'unexpected_outbound']) assert.equal(c[k], 0, k); }
  catch (error) { mayStart = false; throw error; } });
after(async () => { await disposeAll(); console.log('REGISTRY_CONTROL_DATABASE_LOCAL_CLEAN ' + JSON.stringify({ ...scope, ...counters() })); });

test('RCD01 default-off protocol never inspects private connectors; exact binding/getter rejection and invalid send cannot allocate a retry', async () => {
  let reads = 0, connections = 0;
  const trap = new Proxy({}, { ownKeys() { reads++; throw new Error('PRIVATE'); }, get() { reads++; throw new Error('PRIVATE'); } });
  assert.equal(createLocalRegistryControlDatabase(undefined, trap), null); assert.equal(createLocalRegistryControlDatabase({ enabled: false }, trap), null); assert.equal(reads, 0);
  const c = { enabled: true, profile: scope.registry_profile, objectId: 'a'.repeat(64), targetId: randomUUID(), timeoutMs: 1000 };
  const caps = { profile: c.profile, objectId: c.objectId, targetId: c.targetId, connectStop() { connections++; throw new Error('PRIVATE'); }, connectObserve() { connections++; throw new Error('PRIVATE'); } };
  const coarse = e => e.message === 'REGISTRY_CONTROL_DATABASE_UNAVAILABLE' && e.cause === undefined && Object.keys(e).length === 0;
  assert.throws(() => createLocalRegistryControlDatabase(c, { ...caps, targetId: randomUUID() }), coarse);
  const getter = { ...caps }; Object.defineProperty(getter, 'connectStop', { get() { reads++; return caps.connectStop; } });
  assert.throws(() => createLocalRegistryControlDatabase(c, getter), coarse); assert.equal(reads, 0);
  const p = createLocalRegistryControlDatabase(c, caps); assert.deepEqual(Object.keys(p), ['send', 'observe']); assert.equal(Object.isFrozen(p), true);
  await assert.rejects(p.send({ sql: 'NOT_A_CAPABILITY' }), coarse); await assert.rejects(p.send({}), coarse); assert.equal(connections, 0);
});

test('RCD02 actual synthetic signed control -> SQLite pending -> native CloudflareSocket/dual local binding -> stop COMMIT -> own read-only COMMIT -> recorded history', async () => {
  const d = await database(); let r;
  try {
    r = await runtime(d); const s = await pending(r, d); assert.equal(await d.receipts(), 1); assert.deepEqual(await d.registration(), JSON.parse(s.intent.after_image));
    assert.deepEqual(d.stop.tags, ['BEGIN', 'SET', 'SET', 'SELECT', 'COMMIT']); await status(r, 0);
    const b = await observed(r, 'EXACT_COMMITTED_CURRENT_MATCH'); assert.equal(b.observation.history[0].currentRowMatchedWhenObserved, true);
    const p = await r.snapshot(); assert.equal(p.history[0].phase, 'recorded'); assert.equal(p.history[0].intent_image, JSON.stringify(s.intent));
    assert.deepEqual(d.observe.tags, ['BEGIN', 'SET', 'SET', 'SELECT', 'COMMIT']); await sameIntent(r, s); await status(r, 1);
    assert.equal(p.openDriverClients, 0); assert.deepEqual(p.trace.filter(x => x.kind === 'driver' && x.action === 'connected').map(x => x.transport), ['CloudflareSocket', 'CloudflareSocket']);
    assert.equal((await r.counts()).fullIdentityReads, 0); assert.equal(d.stop.counts().connections, 1); assert.equal(d.observe.counts().connections, 1);
  } finally { if (r) await r.close(); await d.close(); }
});

test('RCD03 real writer COMMIT tag then synthetic wire ACK drop keeps original pending; explicit exact observation and real recreation never reconnect or replay stop', async () => {
  const d = await database({ dropStopCommitAck: true }); let r;
  try {
    r = await runtime(d); const v = await dispatch(r, d); denied(r, v.result); const s = await r.snapshot(); assert.equal(s.intent.phase, 'pending');
    assert.equal(await d.receipts(), 1); assert.deepEqual(await d.registration(), JSON.parse(s.intent.after_image)); assert.equal(d.stop.counts().drops, 1); assert.equal(d.stop.counts().connections, 1);
    assert.equal(d.stop.tags.filter(x => x === 'COMMIT').length, 1);
    assert.equal(s.trace.some(x => x.kind === 'driver' && x.capability === 'stop' && x.action === 'returned' && x.command === 'COMMIT'), false);
    denied(r, await r.call('stop', { confirmation: v.nonce })); await status(r, 0);
    await observed(r, 'EXACT_COMMITTED_CURRENT_MATCH'); await sameIntent(r, s);
    r = await reopen(r, d); await status(r, 1); denied(r, await r.call('stop/confirmation')); await sameIntent(r, s);
    assert.equal(d.stop.counts().connections, 1); assert.equal(await d.receipts(), 1);
  } finally { if (r) await r.close(); await d.close(); }
});

test('RCD04 real observer own COMMIT tag then wire ACK loss is NOT a recorded observation; original observing history excludes reobservation across recreation', async () => {
  const d = await database({ dropObserveCommitAck: true }); let r;
  try {
    r = await runtime(d); const s = await pending(r, d); denied(r, await r.call('observe-original')); const p = await r.snapshot();
    assert.equal(p.history.length, 1); assert.equal(p.history[0].phase, 'observing'); assert.equal(d.observe.counts().drops, 1); assert.equal(d.observe.tags.filter(x => x === 'COMMIT').length, 1);
    assert.equal(p.trace.some(x => x.kind === 'driver' && x.capability === 'observe' && x.action === 'returned' && x.command === 'COMMIT'), false);
    await status(r, 1); denied(r, await r.call('observe-original')); assert.equal(d.observe.counts().connections, 1); await sameIntent(r, s);
    r = await reopen(r, d); await status(r, 1); denied(r, await r.call('observe-original')); assert.deepEqual((await r.snapshot()).history, p.history);
    assert.equal(d.observe.counts().connections, 1); await sameIntent(r, s); assert.equal(await d.receipts(), 1);
  } finally { if (r) await r.close(); await d.close(); }
});

test('RCD05 actual deferred database COMMIT rejection does not promote function return to success; pending stays and independent read-only observation is UNRESOLVED', async () => {
  const d = await database(); let r;
  try {
    await d.rejectCommit(); const before = await d.registration(); r = await runtime(d); const v = await dispatch(r, d); denied(r, v.result);
    const s = await r.snapshot(); assert.equal(s.intent.phase, 'pending'); assert(d.stop.tags.includes('SELECT')); assert.equal(d.stop.tags.includes('COMMIT'), false);
    assert.equal(await d.receipts(), 0); assert.deepEqual(await d.registration(), before); await observed(r, 'UNRESOLVED'); await sameIntent(r, s);
    denied(r, await r.call('stop', { confirmation: v.nonce })); assert.equal(d.stop.counts().connections, 1);
  } finally { if (r) await r.close(); await d.close(); }
});

test('RCD06 swapped real local bindings cannot use observe caller to execute stop; original PG ACL is not broadened and no COMMIT or receipt appears', async () => {
  const d = await database(); let r;
  try {
    const before = await d.registration(); r = await runtime(d, { swapped: true }); const v = await dispatch(r, d); denied(r, v.result); const s = await r.snapshot();
    assert.equal(s.intent.phase, 'pending'); assert(s.trace.some(x => x.kind === 'driver' && x.capability === 'stop' && x.action === 'connected' && x.transport === 'CloudflareSocket'));
    assert(s.trace.some(x => x.kind === 'driver' && x.action === 'query' && x.command === 'SELECT'));
    assert.equal(d.stop.counts().connections, 0); assert.equal(d.observe.counts().connections, 1); assert.equal(d.observe.tags.includes('COMMIT'), false);
    assert.deepEqual(await d.registration(), before); assert.equal(await d.receipts(), 0);
  } finally { if (r) await r.close(); await d.close(); }
});

test('RCD07 private DB deadline while actual SELECT ACK is held cannot issue a late COMMIT; result remains pending, no retry lease after real runtime recreation', async () => {
  const d = await database({ holdStopSelect: true }); let r, running;
  try {
    const before = await d.registration(); r = await runtime(d, { databaseTimeoutMs: 400 }); await staged(r, d); const nonce = await confirm(r);
    running = r.call('stop', { confirmation: nonce }); await within(Promise.race([d.stop.heldPromise, running.then(() => { throw new Error('RCD_EXPECTED_HELD_SELECT'); })]), 'RCD_SELECT_NOT_ENTERED');
    denied(r, await running); d.stop.release(); await within(r.drain(), 'RCD_DATABASE_CALL_NOT_DRAINED'); const s = await r.snapshot();
    assert.equal(s.intent.phase, 'pending'); assert.equal(d.stop.tags.includes('COMMIT'), false); assert.equal(d.stop.counts().connections, 1);
    assert.equal(await d.receipts(), 0); assert.deepEqual(await d.registration(), before); denied(r, await r.call('stop', { confirmation: nonce }));
    r = await reopen(r, d); await status(r, 0); await observed(r, 'UNRESOLVED'); await sameIntent(r, s); denied(r, await r.call('stop/confirmation')); assert.equal(d.stop.counts().connections, 1);
  } finally { d.stop.release(); if (running) await running; if (r) await r.close(); await d.close(); }
});

test('RCD08 actual PG historical COMMIT with later current-row change yields MATCH then DIFF, separate committed read-only sessions and immutable old SQLite facts', async () => {
  const d = await database(); let r;
  try {
    r = await runtime(d); const s = await pending(r, d); await observed(r, 'EXACT_COMMITTED_CURRENT_MATCH'); const first = (await r.snapshot()).history[0];
    await d.advance(); const b = await observed(r, 'EXACT_COMMITTED_CURRENT_DIFFERS'); assert.equal(b.observation.everHistoricalCommitObserved, true);
    assert.deepEqual(b.observation.history.map(x => x.currentRowMatchedWhenObserved), [true, false]); assert.deepEqual((await r.snapshot()).history[0], first);
    await sameIntent(r, s); assert.equal(d.observe.counts().connections, 2); assert.equal(d.observe.tags.filter(x => x === 'COMMIT').length, 2);
    r = await reopen(r, d); await status(r, 2); assert.deepEqual((await r.snapshot()).history[0], first); await sameIntent(r, s);
    assert.equal(d.stop.counts().connections, 1); assert.equal(d.observe.counts().connections, 2);
  } finally { if (r) await r.close(); await d.close(); }
});

test('RCD09 missing fixed native binding or disabled database candidate fails before any Worker PG connection, without fallback discovery', async () => {
  const d = await database(); let r;
  try {
    for (const options of [{ databaseEnabled: false }, { missingStopBinding: true }]) {
      r = await runtime(d, options); denied(r, await r.call('status')); assert.equal((await r.snapshot()).ready, false); await r.close(); r = null;
    }
    assert.equal(d.stop.counts().connections, 0); assert.equal(d.observe.counts().connections, 0); assert.equal(await d.receipts(), 0);
  } finally { if (r) await r.close(); await d.close(); }
});
