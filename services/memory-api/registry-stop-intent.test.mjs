/** NEW LOCAL intent checks ONLY: actual workerd/SQLite -> synthetic bridge -> actual fresh local PG stop SQL. */
import { test as nodeTest, before, beforeEach, afterEach, after } from 'node:test';
import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';
import { setTimeout as delay } from 'node:timers/promises';
import { createLocalRegistryStopIntent } from './registry-stop-intent.mjs';
import { database, runtime, jsonResponse, rawResponse, counters, disposeAll, scope } from './registry-stop-intent-fixtures.mjs';
const test = (name, fn) => nodeTest(name, { timeout: 20000 }, fn);
const UNAVAILABLE = 'REGISTRY_STOP_INTENT_UNAVAILABLE';
const rejected = promise => assert.rejects(promise, e => e instanceof Error && e.message === UNAVAILABLE && e.cause === undefined);
const deferred = () => { let resolve; const promise = new Promise(r => { resolve = r; }); return { promise, resolve }; };
const outcome = p => p.then(value => ({ value }), error => ({ error }));
const enteredOrFailed = (entered, result) => Promise.race([entered.promise, result.then(() => { throw new Error('RGI_EXPECTED_PENDING_DISPATCH'); })]);
const flags = value => { for (const flag of ['registryStopConfirmed', 'authorizationGranted', 'credentialsPublished', 'hostedAdmission']) assert.equal(value[flag], false); return value; };
const receipt = (value, phase) => {
  flags(value); assert.equal(value.phase, phase); assert.equal(value.revision, { empty: 0, staged: 1, pending: 2, isolated: 1 }[phase]);
  assert.deepEqual(Object.keys(value).sort(), ['phase', 'revision', 'operationId', 'registryStopConfirmed', 'authorizationGranted', 'credentialsPublished', 'hostedAdmission'].sort());
};
const original = (value, image, operationId) => {
  flags(value); assert.equal(value.targetId, f.targetId); assert.equal(value.operationId, operationId); assert.deepEqual(value.beforeImage, image);
  assert.deepEqual(value.afterImage, { ...image, credential_epoch: image.credential_epoch + 1, enabled: false, state: 'revoked' });
  assert.deepEqual(Object.keys(value).sort(), ['targetId', 'operationId', 'beforeImage', 'afterImage', 'registryStopConfirmed', 'authorizationGranted', 'credentialsPublished', 'hostedAdmission'].sort());
};
async function cannotResume(r, image, row) {
  await rejected(r.stub.dispatch()); await rejected(r.stub.prepare(image)); assert.deepEqual(await r.row(), row);
}
let f;
before(async () => {
  f = await database();
  console.log('REGISTRY_STOP_INTENT_LOCAL_META ' + JSON.stringify({ ...scope, engine: f.cluster.engine, ...f.cluster.settings, install_enrolled_nothing: true }));
});
beforeEach(async () => { await f.activate(); }); // Explicit trusted synthetic reactivation BETWEEN independent test cases, never journal behavior.
afterEach(() => { assert.equal(counters().open_connections, 0, 'RGI_OWNED_CONNECTION_LEAK'); assert.equal(counters().open_runtimes, 0, 'RGI_OWNED_RUNTIME_LEAK'); });
after(async () => {
  await disposeAll(); if (f) await f.close();
  const clean = counters();
  assert.equal(clean.network_denials, 0); assert.equal(clean.unexpected_outbound, 0); assert.equal(clean.open_runtimes, 0); assert.equal(clean.open_connections, 0);
  console.log('REGISTRY_STOP_INTENT_LOCAL_CLEAN ' + JSON.stringify({ ...scope, ...clean }));
});

test('RGI01 default closed touches no storage/sender; strict configuration and unrouted singleton expose no management or credential API', async () => {
  const poison = new Proxy({}, { get() { assert.fail('RGI_DISABLED_CAPABILITY_TOUCHED'); } });
  for (const configuration of [undefined, null, { enabled: false }, { enabled: 1 }])
    assert.equal(await createLocalRegistryStopIntent(poison, configuration, poison, poison), null);
  let getters = 0;
  const accessor = Object.defineProperty({}, 'enabled', { get() { getters++; return true; } });
  for (const configuration of [accessor, { enabled: true }, { enabled: true, targetId: f.targetId, timeoutMs: 49 },
    { enabled: true, targetId: f.targetId, timeoutMs: 3001 }, { enabled: true, targetId: f.targetId, extra: true }])
    await rejected(createLocalRegistryStopIntent(poison, configuration, 'a'.repeat(64), () => assert.fail('RGI_INVALID_SEND')));
  assert.equal(getters, 0);
  const calls = counters().dispatch_calls, disabled = await runtime(f, { configuration: null });
  try {
    await rejected(disabled.stub.status()); await rejected(disabled.stub.prepare(await f.registration())); await rejected(disabled.stub.dispatch());
    assert.deepEqual(await disabled.storage.exec("SELECT name FROM sqlite_master WHERE name='registry_stop_intent_v1'"), []);
    assert.equal((await disabled.fetch('https://unrouted.synthetic.invalid/prepare')).status, 404);
  } finally { await disabled.close(); }
  const r = await runtime(f);
  try {
    receipt(await r.stub.status(), 'empty'); assert.equal(await r.stub.readOriginal(), null); const row = await r.row();
    assert.equal(row.profile, scope.profile); assert.equal(row.target_id, f.targetId); assert.equal(row.operation_id, null);
    assert.equal(row.before_image, null); assert.equal(row.after_image, null); assert.match(row.object_id, /^[0-9a-f]{64}$/);
    await rejected(r.otherStatus('not-the-registry-stop-singleton')); await rejected(r.stub.dispatch());
    for (const method of ['reset', 'enrol', 'credentials']) await rejected(r.stub[method]());
    assert.equal((await r.mf.dispatchFetch('https://unrouted.synthetic.invalid/stop')).status, 404);
    assert.equal((await r.fetch('https://unrouted.synthetic.invalid/dispatch')).status, 404); assert.deepEqual(await r.row(), row);
  } finally { await r.close(); }
  assert.equal(counters().dispatch_calls, calls);
});

test('RGI02 complete original images and one op are durably staged before dispatch, snapshotted before await and never resumed by real runtime recreation', async () => {
  const image = await f.registration(), calls = counters().dispatch_calls;
  let r = await runtime(f); const directory = r.directory;
  try {
    const staged = await r.stub.prepareAndMutate(image); receipt(staged, 'staged'); assert.match(staged.operationId, /^[0-9a-f-]{36}$/);
    const row = await r.row(); original(await r.stub.readOriginal(), image, staged.operationId);
    assert.deepEqual(JSON.parse(row.before_image), image); assert.equal(row.operation_id, staged.operationId);
    assert.deepEqual((await r.stub.syncTrace()).map(x => x.phase), ['empty', 'staged']);
    await r.close(); r = await runtime(f, { directory }); receipt(await r.stub.status(), 'staged');
    original(await r.stub.readOriginal(), image, staged.operationId); await cannotResume(r, image, row);
  } finally { await r.close(); }
  assert.equal(counters().dispatch_calls, calls);
});

test('RGI03 one concurrent prepare winner; full pending plus real sync precede ONE actual stop; parallel dispatches and successful transport never clear the original', async () => {
  const image = await f.registration(), entered = deferred(), release = deferred(), calls = counters().dispatch_calls;
  let stagedRow, pending, r = await runtime(f, { handler: async expected => {
    pending = await r.row(); assert.deepEqual(pending, { ...stagedRow, phase: 'pending', revision: 2, reason: 'dispatch_unconfirmed' });
    assert.deepEqual((await r.stub.syncTrace()).map(x => x.phase), ['empty', 'staged', 'pending']); entered.resolve();
    await release.promise; return f.stop(expected);
  } }); const directory = r.directory;
  try {
    const prepares = await Promise.allSettled([r.stub.prepare(image), r.stub.prepare(image)]);
    assert.equal(prepares.filter(x => x.status === 'fulfilled').length, 1);
    assert.equal(prepares.filter(x => x.status === 'rejected' && x.reason.message === UNAVAILABLE).length, 1);
    stagedRow = await r.row(); const result = outcome(r.stub.dispatch()); await enteredOrFailed(entered, result);
    receipt(await r.stub.status(), 'pending'); await Promise.all(Array.from({ length: 12 }, () => rejected(r.stub.dispatch())));
    await rejected(r.stub.prepare(image)); assert.equal(counters().dispatch_calls, calls + 1);
    release.resolve(); const done = await result; assert.equal(done.error, undefined); receipt(done.value, 'pending');
    const op = await r.stub.readOriginal(); original(op, image, stagedRow.operation_id);
    assert.deepEqual(await f.registration(), op.afterImage); assert.equal(flags(await f.observe(op)).outcome, 'EXACT_COMMITTED_CURRENT_MATCH');
    assert.deepEqual(await r.row(), pending); await cannotResume(r, image, pending);
    await r.close(); r = await runtime(f, { directory }); receipt(await r.stub.status(), 'pending'); await cannotResume(r, image, pending);
    assert.equal(counters().dispatch_calls, calls + 1);
  } finally { release.resolve(); await r.close(); }
});

test('RGI04 malformed/non-data/full-image calls cannot mutate or consume an otherwise valid prepare; no caller-supplied op or after image is accepted', async () => {
  const image = await f.registration(), calls = counters().dispatch_calls, r = await runtime(f);
  try {
    await r.stub.status(); const empty = await r.row();
    for (const value of [null, [], {}, { ...image, extra: true }, { ...image, operationId: randomUUID() }, { ...image, afterImage: image },
      { ...image, issuer: 'http://not-https.synthetic.invalid/auth/v1' }, { ...image, subject: 'not-a-uuid' }, { ...image, singleton: false },
      { ...image, enabled: 1 }, { ...image, state: 'unknown' }, { ...image, max_token_seconds: 301 },
      { ...image, credential_epoch: Number.MAX_SAFE_INTEGER }, { ...image, credential_epoch: 0 }, { ...image, credential_epoch: '1' },
      { ...image, valid_until: image.valid_from }, { ...image, enabled: false, state: 'revoked' }]) await rejected(r.stub.prepare(value));
    for (const mode of ['getter', 'toJSON', 'hidden', 'symbol', 'prototype'])
      assert.deepEqual(await r.stub.probeMalformed(image, mode), { rejected: true, reads: 0 });
    await rejected(r.stub.prepare(image, 'extra')); await rejected(r.stub.status('extra')); await rejected(r.stub.readOriginal('extra')); await rejected(r.stub.dispatch('extra'));
    assert.deepEqual(await r.row(), empty); receipt(await r.stub.prepare(image), 'staged');
  } finally { await r.close(); }
  assert.equal(counters().dispatch_calls, calls);
});

async function writeFault(r, phase, mode) {
  assert(['staged', 'pending'].includes(phase)); const previous = phase === 'staged' ? 'empty' : 'staged';
  const body = mode === 'abort' ? "SELECT RAISE(ABORT,'SYNTHETIC_INTENT_ABORT');"
    : mode === 'fail' ? "SELECT RAISE(FAIL,'SYNTHETIC_INTENT_AFTER_FAIL');"
    : mode === 'operation_id' ? "UPDATE registry_stop_intent_v1 SET operation_id='00000000-0000-4000-8000-000000009999' WHERE slot=NEW.slot;"
    : `UPDATE registry_stop_intent_v1 SET ${mode}=json_set(NEW.${mode},'$.max_token_seconds',299) WHERE slot=NEW.slot;`;
  await r.storage.exec(`CREATE TRIGGER local_intent_write_fault ${mode === 'abort' ? 'BEFORE' : 'AFTER'} UPDATE ON registry_stop_intent_v1
    WHEN OLD.phase='${previous}' AND NEW.phase='${phase}' BEGIN ${body} END;`);
}

test('RGI05 a failed prepare transaction must not recreate an empty reusable slot: ABORT/AFTER FAIL/full-image or op rewrites retain the original in durable non-dispatchable isolation', async () => {
  const image = await f.registration(), calls = counters().dispatch_calls;
  for (const mode of ['abort', 'fail', 'operation_id', 'before_image', 'after_image']) {
    let r = await runtime(f); const directory = r.directory;
    try {
      await r.stub.status(); await writeFault(r, 'staged', mode); await rejected(r.stub.prepare(image));
      const row = await r.row(); assert.equal(row.phase, 'isolated', 'RGI_FAILED_PREPARE_LEFT_REUSABLE_EMPTY_SLOT');
      assert.equal(row.reason, 'prepare_unconfirmed'); receipt(await r.stub.status(), 'isolated'); original(await r.stub.readOriginal(), image, row.operation_id);
      await cannotResume(r, image, row); await r.close(); r = await runtime(f, { directory }); receipt(await r.stub.status(), 'isolated');
      await cannotResume(r, image, row); original(await r.stub.readOriginal(), image, row.operation_id);
    } finally { await r.close(); }
  }
  assert.equal(counters().dispatch_calls, calls);
});

test('RGI06 actual pending ABORT/AFTER FAIL/full-image or op rewrite rolls back the entire transition and consumes its lease without any dispatch, including after recreation', async () => {
  const image = await f.registration(), calls = counters().dispatch_calls;
  for (const mode of ['abort', 'fail', 'operation_id', 'before_image', 'after_image']) {
    let r = await runtime(f); const directory = r.directory;
    try {
      await r.stub.prepare(image); const staged = await r.row(); await writeFault(r, 'pending', mode); await rejected(r.stub.dispatch());
      await cannotResume(r, image, staged); await r.close(); r = await runtime(f, { directory }); receipt(await r.stub.status(), 'staged');
      await cannotResume(r, image, staged); original(await r.stub.readOriginal(), image, staged.operation_id);
    } finally { await r.close(); }
  }
  assert.equal(counters().dispatch_calls, calls);
});

test('RGI07 synthetic ACK loss AFTER actual staged or pending sync allows NO dispatch; later status/original reads and real recreation never retroactively acknowledge it', async () => {
  const image = await f.registration(), calls = counters().dispatch_calls;
  for (const phase of ['staged', 'pending']) {
    let r = await runtime(f, { syncAckLoss: phase }); const directory = r.directory;
    try {
      if (phase === 'staged') await rejected(r.stub.prepare(image));
      else { await r.stub.prepare(image); await rejected(r.stub.dispatch()); }
      const row = await r.row(); receipt(await r.stub.status(), phase); assert.equal(row.phase, phase);
      original(await r.stub.readOriginal(), image, row.operation_id); assert.equal((await r.stub.syncTrace()).filter(x => x.phase === phase).length, 1);
      await cannotResume(r, image, row); await r.close(); r = await runtime(f, { directory }); receipt(await r.stub.status(), phase); await cannotResume(r, image, row);
    } finally { await r.close(); }
  }
  assert.equal(counters().dispatch_calls, calls);
});

test('RGI08 actual stop COMMIT followed by synthetic lost ACK preserves exact pending; a separate exact read-only observation never settles/clears the control journal or resends it', async () => {
  const image = await f.registration(), calls = counters().dispatch_calls, count = await f.receipts();
  let r = await runtime(f, { handler: expected => f.stop(expected, { loseAck: true }) }); const directory = r.directory;
  try {
    await r.stub.prepare(image); await rejected(r.stub.dispatch()); const row = await r.row(), op = await r.stub.readOriginal();
    receipt(await r.stub.status(), 'pending'); original(op, image, row.operation_id); assert.equal(await f.receipts(), count + 1);
    assert.deepEqual(await f.registration(), op.afterImage); const before = counters();
    const observed = flags(await f.observe(op)); assert.equal(observed.outcome, 'EXACT_COMMITTED_CURRENT_MATCH'); assert.equal(observed.localExactCommitObserved, true);
    assert.equal(counters().sql_stop_calls, before.sql_stop_calls); await cannotResume(r, image, row);
    await r.close(); r = await runtime(f, { directory }); await cannotResume(r, image, row); assert.equal(counters().dispatch_calls, calls + 1);
  } finally { await r.close(); }
});

test('RGI09 actual ROLLBACK with a complete HTTP200 still leaves original pending; absence is UNRESOLVED and cannot reopen a slot', async () => {
  const image = await f.registration(), calls = counters().dispatch_calls, count = await f.receipts();
  let r = await runtime(f, { handler: expected => f.stop(expected, { rollback: true }) }); const directory = r.directory;
  try {
    await r.stub.prepare(image); receipt(await r.stub.dispatch(), 'pending'); const row = await r.row(), op = await r.stub.readOriginal();
    assert.deepEqual(await f.registration(), image); assert.equal(await f.receipts(), count); assert.equal(flags(await f.observe(op)).outcome, 'UNRESOLVED');
    await cannotResume(r, image, row); await r.close(); r = await runtime(f, { directory }); await cannotResume(r, image, row);
    assert.equal(counters().dispatch_calls, calls + 1);
  } finally { await r.close(); }
});

test('RGI10 a stale full preimage is rejected by the REAL stop transaction, not overwritten or regenerated; exact original intent stays pending across recreation', async () => {
  const image = await f.registration(), calls = counters().dispatch_calls, count = await f.receipts(); let sqlRejected = false;
  let r = await runtime(f, { handler: async expected => {
    try { return await f.stop(expected); } catch (error) { assert.equal(error.code, '40001'); assert.equal(error.message, 'RGC_STOP_PREIMAGE_MISMATCH'); sqlRejected = true; return jsonResponse({}, 503); }
  } }); const directory = r.directory;
  try {
    await r.stub.prepare(image); await f.activate(); const changed = await f.registration(); await rejected(r.stub.dispatch()); assert.equal(sqlRejected, true);
    const row = await r.row(); original(await r.stub.readOriginal(), image, row.operation_id); assert.deepEqual(await f.registration(), changed); assert.equal(await f.receipts(), count);
    await cannotResume(r, image, row); await r.close(); r = await runtime(f, { directory }); await cannotResume(r, image, row);
    assert.equal(counters().dispatch_calls, calls + 1);
  } finally { await r.close(); }
});

test('RGI11 timeout does NOT mean SQL rollback: a deliberately late actual COMMIT and response cannot overwrite original pending or authorize retry/publication', async () => {
  const image = await f.registration(), calls = counters().dispatch_calls, bridgeDone = deferred();
  let r = await runtime(f, { configuration: { enabled: true, targetId: f.targetId, timeoutMs: 250 }, handler: async expected => {
    await delay(600); try { return await f.stop(expected); } finally { bridgeDone.resolve(); }
  } }); const directory = r.directory;
  try {
    await r.stub.prepare(image); await rejected(r.stub.dispatch()); const row = await r.row(), op = await r.stub.readOriginal();
    assert.deepEqual(await f.registration(), image); await bridgeDone.promise; await delay(25);
    assert.deepEqual(await f.registration(), op.afterImage); assert.deepEqual(await r.row(), row); await cannotResume(r, image, row);
    await r.close(); r = await runtime(f, { directory }); receipt(await r.stub.status(), 'pending'); await cannotResume(r, image, row);
    assert.equal(flags(await f.observe(op)).outcome, 'EXACT_COMMITTED_CURRENT_MATCH'); assert.equal(counters().dispatch_calls, calls + 1);
  } finally { await bridgeDone.promise; await r.close(); }
});

test('RGI12 terminating the real workerd DURING an open actual stop transaction then recreating on the same SQLite preserves original pending before/after the old bridge commits', async () => {
  const image = await f.registration(), entered = deferred(), release = deferred(), bridgeDone = deferred(), calls = counters().dispatch_calls;
  let r = await runtime(f, { handler: async expected => {
    try { return await f.stop(expected, { beforeCommit: async () => { entered.resolve(); await release.promise; } }); }
    finally { bridgeDone.resolve(); }
  } }); const directory = r.directory;
  try {
    await r.stub.prepare(image); const result = outcome(r.stub.dispatch()); await enteredOrFailed(entered, result);
    const row = await r.row(), op = await r.stub.readOriginal(); assert.deepEqual(await f.registration(), image);
    const start = performance.now(); await r.close(); assert(performance.now() - start < 3000, 'RGI_REAL_TERMINATION_DID_NOT_INTERRUPT');
    const done = await result; assert.equal(done.error instanceof Error, true); assert.equal(done.value, undefined);
    r = await runtime(f, { directory }); receipt(await r.stub.status(), 'pending'); await cannotResume(r, image, row);
    release.resolve(); await bridgeDone.promise; await delay(25); assert.deepEqual(await f.registration(), op.afterImage);
    assert.deepEqual(await r.row(), row); assert.equal(flags(await f.observe(op)).outcome, 'EXACT_COMMITTED_CURRENT_MATCH');
    await cannotResume(r, image, row); assert.equal(counters().dispatch_calls, calls + 1);
  } finally { release.resolve(); await bridgeDone.promise; await r.close(); }
});

test('RGI13 fixture rejects redirects/errors/overflow/stalled EOF without SQL; no transport failure allows clearing pending or redispatch', async () => {
  const image = await f.registration(), sql = counters().sql_stop_calls;
  for (const mode of ['redirect', 'non200', 'overflow', 'stalled-eof']) {
    const calls = counters().dispatch_calls;
    let r = await runtime(f, { configuration: { enabled: true, targetId: f.targetId, timeoutMs: 250 }, handler: () => {
      if (mode === 'redirect') return rawResponse(null, { status: 302, headers: { location: 'https://must-not-follow.synthetic.invalid/' } });
      if (mode === 'non200') return jsonResponse({ ignored: 'synthetic-error' }, 503);
      if (mode === 'overflow') return rawResponse('x'.repeat(16385), { status: 200 });
      let timer;
      return rawResponse(new ReadableStream({ start(controller) {
        controller.enqueue(new TextEncoder().encode('{"committed":true}')); timer = setTimeout(() => { try { controller.close(); } catch {} }, 600);
      }, cancel() { clearTimeout(timer); } }), { status: 200 });
    } }); const directory = r.directory;
    try {
      await r.stub.prepare(image); await rejected(r.stub.dispatch()); const row = await r.row(); receipt(await r.stub.status(), 'pending');
      await cannotResume(r, image, row); await r.close(); r = await runtime(f, { directory }); await cannotResume(r, image, row);
      assert.equal(counters().dispatch_calls, calls + 1);
    } finally { await r.close(); }
  }
  assert.equal(counters().sql_stop_calls, sql);
});

test('RGI14 transport-supplied success flags are ignored; later current-row changes remain separate from exact historical COMMIT and cannot release/replace intent', async () => {
  const image = await f.registration(), calls = counters().dispatch_calls;
  const fake = await runtime(f, { handler: () => jsonResponse({ registryStopConfirmed: true, authorizationGranted: true, credentialsPublished: true, hostedAdmission: true }) });
  try {
    await fake.stub.prepare(image); receipt(await fake.stub.dispatch(), 'pending'); assert.deepEqual(await f.registration(), image);
    assert.equal(flags(await f.observe(await fake.stub.readOriginal())).outcome, 'UNRESOLVED');
  } finally { await fake.close(); }
  let r = await runtime(f); const directory = r.directory;
  try {
    await r.stub.prepare(image); receipt(await r.stub.dispatch(), 'pending'); const row = await r.row(), op = await r.stub.readOriginal();
    await f.activate(); const observed = flags(await f.observe(op)); assert.equal(observed.outcome, 'EXACT_COMMITTED_CURRENT_DIFFERS');
    assert.equal(observed.localExactCommitObserved, true); assert.equal(observed.localCurrentRowMatches, false);
    await cannotResume(r, image, row); await r.close(); r = await runtime(f, { directory }); await cannotResume(r, image, row);
    original(await r.stub.readOriginal(), image, row.operation_id); assert.equal(counters().dispatch_calls, calls + 2);
  } finally { await r.close(); }
});

test('RGI15 malformed stored row/target mismatch/disabled configuration/missing existing row fail closed without reseeding or recreating any dispatch lease', async () => {
  const image = await f.registration(), calls = counters().dispatch_calls;
  for (const cause of ['corrupt-op', 'binding', 'disabled', 'missing-row']) {
    let r = await runtime(f); const directory = r.directory;
    try {
      await r.stub.prepare(image); const staged = await r.row();
      if (cause === 'corrupt-op') await r.storage.exec("UPDATE registry_stop_intent_v1 SET operation_id='invalid-op'");
      if (cause === 'missing-row') await r.storage.exec('DELETE FROM registry_stop_intent_v1'); // LOCAL trusted corruption ONLY.
      const stored = await r.row(); await r.close();
      const configuration = cause === 'binding' ? { enabled: true, targetId: randomUUID() } : cause === 'disabled' ? { enabled: false } : { enabled: true, targetId: f.targetId };
      r = await runtime(f, { directory, configuration }); await rejected(r.stub.status()); await rejected(r.stub.dispatch()); await rejected(r.stub.prepare(image));
      assert.deepEqual(await r.row(), stored); await r.close(); r = await runtime(f, { directory });
      if (['corrupt-op', 'missing-row'].includes(cause)) { await rejected(r.stub.status()); await rejected(r.stub.prepare(image)); }
      else { receipt(await r.stub.status(), 'staged'); await cannotResume(r, image, staged); }
      if (cause === 'missing-row') assert.deepEqual(await r.storage.exec('SELECT * FROM registry_stop_intent_v1'), []);
      assert.deepEqual(await r.row(), stored);
    } finally { await r.close(); }
  }
  assert.equal(counters().dispatch_calls, calls);
});

test('RGI16 actual sync with a synthetically late ACK past the monotonic deadline never creates/retains a dispatch lease, even if the row is later readable after recreation', async () => {
  const image = await f.registration(), calls = counters().dispatch_calls;
  for (const phase of ['staged', 'pending']) {
    let r = await runtime(f, { configuration: { enabled: true, targetId: f.targetId, timeoutMs: 250 }, syncDelayPhase: phase }); const directory = r.directory;
    try {
      if (phase === 'staged') await rejected(r.stub.prepare(image));
      else { await r.stub.prepare(image); await rejected(r.stub.dispatch()); }
      const row = await r.row(); receipt(await r.stub.status(), phase); original(await r.stub.readOriginal(), image, row.operation_id);
      await cannotResume(r, image, row); await r.close(); r = await runtime(f, { directory }); await cannotResume(r, image, row);
    } finally { await r.close(); }
  }
  assert.equal(counters().dispatch_calls, calls);
});

test('RGI17 if even the failure marker cannot be written, a recreated EMPTY journal must not allocate a replacement op; an untouched old empty row is equally non-admissible', async () => {
  const image = await f.registration(), calls = counters().dispatch_calls;
  for (const cause of ['failed-marker', 'untouched-empty']) {
    let r = await runtime(f); const directory = r.directory;
    try {
      receipt(await r.stub.status(), 'empty'); const empty = await r.row();
      if (cause === 'failed-marker') {
        await r.storage.exec(`CREATE TRIGGER reject_all_intent_writes BEFORE UPDATE ON registry_stop_intent_v1
          BEGIN SELECT RAISE(ABORT,'SYNTHETIC_INTENT_AND_MARKER_UNWRITABLE'); END;`);
        await rejected(r.stub.prepare(image)); assert.deepEqual(await r.row(), empty); // No original was durably recorded; absolutely NO outbound action occurred.
        await r.storage.exec('DROP TRIGGER reject_all_intent_writes'); // Trusted LOCAL fault removal, NOT a reset or recovery API.
        await cannotResume(r, image, empty);
      }
      await r.close(); r = await runtime(f, { directory }); receipt(await r.stub.status(), 'empty'); assert.equal(await r.stub.readOriginal(), null);
      await assert.rejects(r.stub.prepare(image), e => e instanceof Error && e.message === UNAVAILABLE, 'RGI_EMPTY_RECREATION_ALLOCATED_REPLACEMENT_OP');
      await rejected(r.stub.dispatch()); assert.deepEqual(await r.row(), empty);
    } finally { await r.close(); }
  }
  assert.equal(counters().dispatch_calls, calls);
});
