/** NEW local integration: synthetic identity -> actual isolated control Worker -> native private DO -> unchanged original journals. */
import assert from 'node:assert/strict';
import { test as nodeTest, before, afterEach, after } from 'node:test';
import { randomUUID } from 'node:crypto';
import { runtime, scope, counters, disposeAll, image, jsonResponse, observationEnvelope } from './registry-control-journal-fixtures.mjs';
const test = (name, fn) => nodeTest(name, { timeout: 15000 }, fn);
const deferred = () => { let resolve; const promise = new Promise(r => { resolve = r; }); return { promise, resolve }; };
const zeroCounts = { intentStatus: 0, dispatch: 0, observationStatus: 0, observe: 0, fullIdentityReads: 0 };
const unavailable = promise => assert.rejects(promise, e => e.message === 'REGISTRY_CONTROL_JOURNAL_FIXTURE_UNAVAILABLE');
async function within(promise, tag) {
  let timer; try { return await Promise.race([promise, new Promise((_, reject) => { timer = setTimeout(() => reject(new Error(tag)), 4000); })]); }
  finally { clearTimeout(timer); }
}
async function enteredOrFailed(entered, running) { await within(Promise.race([entered.promise, running.then(() => { throw new Error('RCJ_EXPECTED_HELD_PRIVATE_CALL'); })]), 'RCJ_PRIVATE_CALL_NOT_ENTERED'); }
function bodyOf(r, result) {
  const h = new Headers(result.headers), body = JSON.parse(result.body);
  for (const [k, v] of Object.entries({ 'cache-control': 'no-store', pragma: 'no-cache', 'content-type': 'application/json',
    'x-content-type-options': 'nosniff', 'referrer-policy': 'no-referrer', 'x-frame-options': 'DENY' })) assert.equal(h.get(k), v);
  assert.equal(h.has('access-control-allow-origin'), false); assert.equal(h.has('set-cookie'), false);
  for (const k of ['registryStopConfirmed', 'authorizationGranted', 'credentialsPublished', 'hostedAdmission', 'independentCurrentnessEstablished', 'productionControlAuthenticated']) assert.equal(body[k], false);
  for (const secret of [r.token, r.config.accountId, r.config.controllerId, r.config.audience, r.config.objectId, r.targetId]) assert.equal(result.body.includes(secret), false, 'RCJ_PRIVATE_RESPONSE_LEAK');
  return body;
}
function denied(r, result) { assert.equal(result.status, 503, 'RCJ_EXPECTED_COARSE_DENIAL'); assert.equal(bodyOf(r, result).code, 'REGISTRY_CONTROL_UNAVAILABLE'); }
async function confirm(r) {
  const result = await r.call('stop/confirmation'); assert.equal(result.status, 200, 'RCJ_CONFIRM_FAILED'); const body = bodyOf(r, result);
  assert.equal(body.disposition, 'LOCAL_STOP_CONFIRMATION'); assert.match(body.confirmation, /^[A-Za-z0-9_-]{43}$/); return body.confirmation;
}
async function stop(r) { const nonce = await confirm(r), result = await r.call('stop', { confirmation: nonce }); return { nonce, result }; }
async function status(r, phase, count = 0) {
  const result = await r.call('status'); assert.equal(result.status, 200, 'RCJ_STATUS_FAILED'); const body = bodyOf(r, result);
  assert.equal(body.intent.phase, phase); assert.equal(body.observation.observationCount, count); assert.equal(body.observation.observationWriteAcknowledged, false); return body;
}
async function staged(r) { const before = image(); assert.equal(Object.keys(before).length, 11); await r.prepare(before);
  const s = await r.snapshot(); assert.equal(s.intent.phase, 'staged'); assert.deepEqual(JSON.parse(s.intent.before_image), before);
  assert.deepEqual(JSON.parse(s.intent.after_image), { ...before, enabled: false, state: 'revoked', credential_epoch: before.credential_epoch + 1 }); return s;
}
async function pending(r) { const before = await staged(r), dispatched = await stop(r); assert.equal(dispatched.result.status, 200, 'RCJ_STOP_NOT_RETURNED');
  const body = bodyOf(r, dispatched.result); assert.equal(body.disposition, 'DISPATCH_UNCONFIRMED');
  const s = await r.snapshot(); assert.equal(s.intent.phase, 'pending'); assert.equal(s.intent.revision, 2);
  for (const k of ['operation_id', 'before_image', 'after_image', 'profile', 'object_id', 'target_id']) assert.equal(s.intent[k], before.intent[k]); return s;
}
async function reopen(r, change = {}) { const { directory, targetId } = r; await r.close(); return runtime({ directory, targetId, ...change }); }
const sameIntent = async (r, expected) => assert.deepEqual((await r.snapshot()).intent, expected);
before(() => console.log('REGISTRY_CONTROL_JOURNAL_LOCAL_META ' + JSON.stringify(scope)));
afterEach(() => assert.equal(counters().open_runtimes, 0, 'RCJ_RUNTIME_LEAK'));
after(async () => { await disposeAll(); const c = counters(); for (const k of ['open_runtimes', 'network_denials', 'unexpected_outbound']) assert.equal(c[k], 0);
  console.log('REGISTRY_CONTROL_JOURNAL_LOCAL_CLEAN ' + JSON.stringify({ ...scope, ...c })); });

test('RCJ01 disabled or absent direct context and rejected request cannot reach actual private journals; ordinary HTTP stays 404', async () => {
  for (const options of [{ enabled: false }, { context: 'missing' }, {}]) {
    const r = await runtime(options);
    try {
      const original = await staged(r), counts = await r.counts(); assert.deepEqual(counts, zeroCounts);
      if (options.enabled === false) { const result = await r.call('status'); assert.equal(result.status, 503); assert.deepEqual(JSON.parse(result.body), { code: 'LOCAL_ENTRY_CLOSED' }); }
      else denied(r, await r.call('status', {}, options.context ? {} : { origin: 'https://cross-site.synthetic.invalid' }));
      assert.deepEqual(await r.counts(), counts); assert.deepEqual(await r.snapshot(), original); assert.deepEqual(r.bridgeCalls, { stop: 0, observe: 0 });
      for (const fetch of [r.publicFetch, r.controlFetch, r.journalFetch]) assert.equal((await fetch('https://unrouted.synthetic.invalid/registry-control/stop', { method: 'POST' })).status, 404);
    } finally { await r.close(); }
  }
});

test('RCJ02 actual Worker RS256 and narrow RPC -> real pending sync BEFORE synthetic send -> separate explicit observation write', async () => {
  const r = await runtime();
  try {
    const p = await pending(r); assert.deepEqual(r.bridgeCalls, { stop: 1, observe: 0 }); await status(r, 'pending'); await sameIntent(r, p.intent);
    const result = await r.call('observe-original'); assert.equal(result.status, 200); const body = bodyOf(r, result);
    assert.equal(body.observation.observationWriteAcknowledged, true); assert.equal(body.observation.history[0].observationOutcome, 'UNRESOLVED');
    assert.equal(body.observation.history[0].currentRowMatchedWhenObserved, null); const s = await r.snapshot();
    assert.deepEqual(s.intent, p.intent); assert.equal(s.history[0].phase, 'recorded'); assert.equal(s.history[0].intent_image, JSON.stringify(p.intent));
    assert.deepEqual(s.trace.filter(x => x.kind === 'intent').map(x => x.phase), ['empty', 'staged', 'pending']);
    assert.deepEqual(s.trace.filter(x => x.kind === 'observation').map(x => x.phase), ['startup', 'observing', 'recorded']);
    assert.deepEqual(r.bridgeCalls, { stop: 1, observe: 1 }); assert.equal((await r.counts()).fullIdentityReads, 0); await status(r, 'pending', 1);
    const tables = await r.storage.exec("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'registry_%' ORDER BY name");
    assert.deepEqual(tables.map(x => x.name), ['registry_stop_intent_v1', 'registry_stop_observation_v1']);
  } finally { await r.close(); }
});

test('RCJ03 SAME confirmation concurrently cannot re-enter real DO dispatch while the one synthetic send is held', async () => {
  const entered = deferred(), release = deferred(); const r = await runtime({ timeoutMs: 3000, stopHandler: async () => { entered.resolve(); await release.promise; return jsonResponse({ synthetic_transport_completed: true }); } });
  let running;
  try {
    await staged(r); const nonce = await confirm(r); running = r.call('stop', { confirmation: nonce }); await enteredOrFailed(entered, running);
    const original = (await r.snapshot()).intent, counts = await r.counts();
    for (const [action, body] of [['stop', { confirmation: nonce }], ['stop/confirmation', {}], ['status', {}]]) denied(r, await r.call(action, body));
    assert.deepEqual(await r.counts(), counts); assert.equal(r.bridgeCalls.stop, 1); release.resolve();
    const result = await running; assert.equal(result.status, 200); bodyOf(r, result); await sameIntent(r, original);
    denied(r, await r.call('stop', { confirmation: nonce })); assert.equal(r.bridgeCalls.stop, 1);
  } finally { release.resolve(); if (running) await running; await r.close(); }
});

test('RCJ04 real pending sync with synthetic ACK loss sends nothing; actual runtime recreation preserves original and permits only explicit observation', async () => {
  let r = await runtime({ loseSyncAck: 'intent:pending' });
  try {
    await staged(r); const { result } = await stop(r); denied(r, result); const s = await r.snapshot();
    assert.equal(s.intent.phase, 'pending'); assert.equal(r.bridgeCalls.stop, 0); assert.equal(s.trace.filter(x => x.kind === 'intent').at(-1).phase, 'pending');
    r = await reopen(r); await status(r, 'pending'); await sameIntent(r, s.intent); denied(r, await r.call('stop/confirmation'));
    const observation = await r.call('observe-original'); assert.equal(observation.status, 200); bodyOf(r, observation); await sameIntent(r, s.intent);
    assert.deepEqual(r.bridgeCalls, { stop: 0, observe: 1 });
  } finally { await r.close(); }
});

test('RCJ05 actual empty staged and pending SQLite recreation restores neither confirmation nor allocation/dispatch lease', async () => {
  for (const phase of ['empty', 'staged', 'pending']) {
    let r = await runtime();
    try {
      let nonce = 'A'.repeat(43);
      if (phase === 'staged') { await staged(r); nonce = await confirm(r); }
      else if (phase === 'pending') { await pending(r); }
      else await r.snapshot();
      const s = await r.snapshot(); r = await reopen(r); await status(r, phase); await sameIntent(r, s.intent);
      denied(r, await r.call('stop', { confirmation: nonce }));
      if (phase === 'staged') { const fresh = await confirm(r); denied(r, await r.call('stop', { confirmation: fresh })); }
      else denied(r, await r.call('stop/confirmation'));
      await unavailable(r.prepare(image())); await sameIntent(r, s.intent); assert.deepEqual(r.bridgeCalls, { stop: 0, observe: 0 });
    } finally { await r.close(); }
  }
});

test('RCJ06 mismatched synthetic observation envelope leaves real observing history, no replacement or replay after full recreation', async () => {
  let r = await runtime({ observeHandler: bound => jsonResponse({ ...observationEnvelope(bound), operationId: randomUUID() }) });
  try {
    const p = await pending(r); denied(r, await r.call('observe-original')); const s = await r.snapshot();
    assert.deepEqual(s.intent, p.intent); assert.equal(s.history.length, 1); assert.equal(s.history[0].phase, 'observing'); assert.equal(s.history[0].intent_image, JSON.stringify(p.intent));
    denied(r, await r.call('observe-original')); assert.equal(r.bridgeCalls.observe, 1); await sameIntent(r, p.intent);
    r = await reopen(r); const b = await status(r, 'pending', 1); assert.equal(b.observation.disposition, 'OBSERVATION_PENDING');
    denied(r, await r.call('observe-original')); assert.deepEqual((await r.snapshot()).history, s.history); await sameIntent(r, p.intent); assert.deepEqual(r.bridgeCalls, { stop: 0, observe: 0 });
  } finally { await r.close(); }
});

test('RCJ07 synthetic MATCH then DIFF facts persist separately in actual SQLite; reconstruction and status never re-ACK or grant current authority', async () => {
  let next = 'EXACT_COMMITTED_CURRENT_MATCH', r = await runtime({ observeHandler: bound => jsonResponse(observationEnvelope(bound, next)) });
  try {
    const p = await pending(r); const first = await r.call('observe-original'); assert.equal(first.status, 200); bodyOf(r, first); const old = (await r.snapshot()).history;
    next = 'EXACT_COMMITTED_CURRENT_DIFFERS'; const second = await r.call('observe-original'); assert.equal(second.status, 200); const b = bodyOf(r, second);
    assert.equal(b.observation.everHistoricalCommitObserved, true); assert.deepEqual(b.observation.history.map(h => h.currentRowMatchedWhenObserved), [true, false]);
    const s = await r.snapshot(); assert.deepEqual(s.history[0], old[0]); assert.equal(s.history[1].operation_id, p.intent.operation_id); await sameIntent(r, p.intent);
    r = await reopen(r); const statusBody = await status(r, 'pending', 2); assert.equal(statusBody.observation.everHistoricalCommitObserved, true);
    assert.deepEqual((await r.snapshot()).history, s.history); await sameIntent(r, p.intent); assert.deepEqual(r.bridgeCalls, { stop: 0, observe: 0 });
  } finally { await r.close(); }
});

test('RCJ08 control timeout seals while actual DO observation continues; late recorded sync is not a returned ACK or cancellation proof', async () => {
  const entered = deferred(), release = deferred(); let r = await runtime({ timeoutMs: 150, observeHandler: async bound => { entered.resolve(); await release.promise; return jsonResponse(observationEnvelope(bound)); } });
  let running;
  try {
    const p = await pending(r); running = r.call('observe-original'); await enteredOrFailed(entered, running);
    const counts = await r.counts(); denied(r, await running); denied(r, await r.call('status')); assert.deepEqual(await r.counts(), counts);
    release.resolve(); await within(r.drain(), 'RCJ_LATE_OBSERVATION_NOT_SETTLED'); const s = await r.snapshot();
    assert.equal(s.history[0].phase, 'recorded'); assert.deepEqual(s.intent, p.intent); denied(r, await r.call('observe-original')); assert.deepEqual(await r.counts(), counts);
    r = await reopen(r); await status(r, 'pending', 1); assert.deepEqual((await r.snapshot()).history, s.history); await sameIntent(r, p.intent); assert.deepEqual(r.bridgeCalls, { stop: 0, observe: 0 });
  } finally { release.resolve(); if (running) await running; await r.close(); }
});

test('RCJ09 timeout during native private status cannot dispatch later; original staged lease is not resurrected by runtime recreation', async () => {
  let r = await runtime({ timeoutMs: 100, delayIntentStatus: 'after-first' });
  try {
    const s = await staged(r), nonce = await confirm(r); denied(r, await r.call('stop', { confirmation: nonce })); const counts = await r.counts();
    await within(r.drain(), 'RCJ_LATE_STATUS_NOT_SETTLED'); denied(r, await r.call('status')); assert.deepEqual(await r.counts(), counts); await sameIntent(r, s.intent);
    assert.equal(counts.dispatch, 0); assert.deepEqual(r.bridgeCalls, { stop: 0, observe: 0 }); r = await reopen(r);
    const fresh = await confirm(r); denied(r, await r.call('stop', { confirmation: fresh })); await sameIntent(r, s.intent); assert.equal(r.bridgeCalls.stop, 0);
  } finally { await r.close(); }
});

test('RCJ10 server fixed-target/object binding mismatch is rejected before an original method; browser selectors cannot retarget journals', async () => {
  const r = await runtime({ controlTargetId: randomUUID() });
  try {
    const s = await staged(r); denied(r, await r.call('stop/confirmation')); await sameIntent(r, s.intent);
    assert.deepEqual((await r.snapshot()).trace, s.trace);
    await unavailable(r.probeBinding({ profile: scope.registry_profile, objectId: 'a'.repeat(64), targetId: r.targetId }));
    denied(r, await r.call('status', { targetId: r.targetId })); assert.deepEqual(await r.snapshot(), s); assert.deepEqual(r.bridgeCalls, { stop: 0, observe: 0 });
  } finally { await r.close(); }
});

test('RCJ11 timeout during real pending sync ACK delay is not cancellation: already-invoked original dispatch may send ONCE later, never replay after recreation', async () => {
  let r = await runtime({ timeoutMs: 150, delaySync: 'intent:pending' });
  try {
    const s = await staged(r), nonce = await confirm(r); denied(r, await r.call('stop', { confirmation: nonce }));
    assert.equal(r.bridgeCalls.stop, 0); const c = await r.counts(); denied(r, await r.call('status')); assert.deepEqual(await r.counts(), c);
    await within(r.drain(), 'RCJ_DELAYED_PENDING_NOT_SETTLED'); const p = await r.snapshot(); assert.equal(p.intent.phase, 'pending');
    assert.equal(p.intent.operation_id, s.intent.operation_id); assert.equal(p.intent.before_image, s.intent.before_image); assert.equal(p.intent.after_image, s.intent.after_image); assert.equal(r.bridgeCalls.stop, 1);
    denied(r, await r.call('stop', { confirmation: nonce })); r = await reopen(r); await status(r, 'pending'); denied(r, await r.call('stop/confirmation')); await sameIntent(r, p.intent); assert.equal(r.bridgeCalls.stop, 0);
  } finally { await r.close(); }
});

test('RCJ12 actual recorded observation sync followed by synthetic ACK loss stays unacknowledged; new runtime only reads or explicitly appends SAME original', async () => {
  let r = await runtime({ loseSyncAck: 'observation:recorded' });
  try {
    const p = await pending(r); denied(r, await r.call('observe-original')); const s = await r.snapshot(); assert.equal(s.history[0].phase, 'recorded');
    await status(r, 'pending', 1); denied(r, await r.call('observe-original')); assert.equal(r.bridgeCalls.observe, 1); await sameIntent(r, p.intent);
    r = await reopen(r); await status(r, 'pending', 1); assert.deepEqual((await r.snapshot()).history, s.history); assert.deepEqual(r.bridgeCalls, { stop: 0, observe: 0 });
    const explicit = await r.call('observe-original'); assert.equal(explicit.status, 200); const b = bodyOf(r, explicit); assert.equal(b.observation.observationWriteAcknowledged, true);
    const h = (await r.snapshot()).history; assert.equal(h.length, 2); assert.deepEqual(h[0], s.history[0]); assert.equal(h[1].operation_id, p.intent.operation_id); await sameIntent(r, p.intent); assert.deepEqual(r.bridgeCalls, { stop: 0, observe: 1 });
  } finally { await r.close(); }
});

test('RCJ13 ONLY trusted root RPC lifetime metadata is removed and disposed once; business extras stay visible, getters/symbols/functions/limits fail closed', async () => {
  const { snapshotLocalRegistryControlRpcValue: snapshot } = await import('./registry-control-rpc-value.mjs');
  const fixture = () => {
    const counts = { disposed: 0, getter: 0, nestedDispose: 0 }, raw = { phase: 'staged', revision: 1, history: [{ phase: 'recorded', match: null }] };
    Object.defineProperty(raw, Symbol.dispose, { value: function () { assert.equal(this, raw); assert.equal(arguments.length, 0); counts.disposed++; }, configurable: true });
    return { raw, counts };
  };
  const a = fixture(), copied = snapshot(a.raw); assert.equal(a.counts.disposed, 1);
  assert.equal(Object.isFrozen(copied) && Object.isFrozen(copied.history) && Object.isFrozen(copied.history[0]), true);
  assert.equal(Reflect.ownKeys(copied).includes(Symbol.dispose), false); a.raw.history[0].phase = 'changed'; assert.equal(copied.history[0].phase, 'recorded');
  const extra = fixture(); extra.raw.authorizationGranted = true; extra.raw.unexpected = 'do-not-silently-strip-business-fields';
  const kept = snapshot(extra.raw); assert.equal(kept.authorizationGranted, true); assert.equal(kept.unexpected, extra.raw.unexpected); // Entry must still reject this, not a normalization-to-success shortcut.
  const deny = raw => assert.throws(() => snapshot(raw), e => e.message === 'REGISTRY_CONTROL_UNAVAILABLE' && e.cause === undefined && Object.keys(e).length === 0);
  for (const mode of ['symbol', 'getter', 'nested-getter', 'function', 'nested-dispose', 'cycle', 'array', 'bytes', 'hidden', 'dispose-throws']) {
    const f = fixture();
    if (mode === 'symbol') f.raw[Symbol('unexpected')] = true;
    if (mode === 'getter') Object.defineProperty(f.raw, 'unexpected', { enumerable: true, get() { f.counts.getter++; return true; } });
    if (mode === 'nested-getter') Object.defineProperty(f.raw.history[0], 'unexpected', { enumerable: true, get() { f.counts.getter++; return true; } });
    if (mode === 'function') f.raw.toJSON = () => { f.counts.getter++; return {}; };
    if (mode === 'nested-dispose') f.raw.history[0][Symbol.dispose] = () => { f.counts.nestedDispose++; };
    if (mode === 'cycle') f.raw.self = f.raw;
    if (mode === 'array') f.raw.history = Array.from({ length: 65 }, () => null);
    if (mode === 'bytes') f.raw.oversized = 'x'.repeat(32769);
    if (mode === 'hidden') Object.defineProperty(f.raw, 'hidden', { value: true });
    if (mode === 'dispose-throws') Object.defineProperty(f.raw, Symbol.dispose, { value() { f.counts.disposed++; throw new Error('SYNTHETIC_PRIVATE_ERROR'); } });
    deny(f.raw); assert.equal(f.counts.disposed, 1); assert.equal(f.counts.getter, 0); assert.equal(f.counts.nestedDispose, 0);
  }
  const accessor = fixture(); Object.defineProperty(accessor.raw, Symbol.dispose, { get() { accessor.counts.getter++; return () => {}; } });
  deny(accessor.raw); assert.equal(accessor.counts.getter, 0); assert.equal(accessor.counts.disposed, 0);
  const rootArray = []; let rootArrayDisposals = 0;
  Object.defineProperty(rootArray, Symbol.dispose, { value() { rootArrayDisposals++; } });
  deny(rootArray); assert.equal(rootArrayDisposals, 1);
  deny({ phase: 'staged' });
});
