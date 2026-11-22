/** NEW LOCAL integration only: immutable original intent -> exact read-only observer COMMIT -> private SQLite history. */
import { test as nodeTest, before, beforeEach, afterEach, after } from 'node:test';
import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';
import { setTimeout as delay } from 'node:timers/promises';
import { createLocalRegistryStopSettlement } from './registry-stop-settlement.mjs';
import { database, runtime, jsonResponse, rawResponse, counters, disposeAll, scope } from './registry-stop-settlement-fixtures.mjs';
const test = (name, fn) => nodeTest(name, { timeout: 20000 }, fn);
const UNAVAILABLE = 'REGISTRY_STOP_SETTLEMENT_UNAVAILABLE';
const rejected = promise => assert.rejects(promise, e => e instanceof Error && e.message === UNAVAILABLE && e.cause === undefined);
const deferred = () => { let resolve; const promise = new Promise(r => { resolve = r; }); return { promise, resolve }; };
const outcome = p => p.then(value => ({ value }), error => ({ error }));
const enteredOrFailed = (entered, result) => Promise.race([entered.promise, result.then(() => { throw new Error('RGS_EXPECTED_PENDING_OBSERVATION'); })]);
async function within(promise, tag) {
  let timer; try { return await Promise.race([promise, new Promise((_, reject) => { timer = setTimeout(() => reject(new Error(tag)), 3000); })]); }
  finally { clearTimeout(timer); }
}
const flags = value => { for (const k of ['registryStopConfirmed', 'authorizationGranted', 'credentialsPublished', 'hostedAdmission',
  'currentMatchEstablished', 'independentCurrentnessEstablished']) assert.equal(value[k], false); return value; };
function summary(value, count, disposition, exact = false, acknowledged = false) {
  flags(value); assert.equal(value.observationCount, count); assert.equal(value.disposition, disposition);
  assert.equal(value.everHistoricalCommitObserved, exact); assert.equal(value.observationWriteAcknowledged, acknowledged); assert.equal(value.history.length, count);
  assert.deepEqual(Object.keys(value).sort(), ['observationCount', 'disposition', 'everHistoricalCommitObserved', 'observationWriteAcknowledged', 'history',
    'registryStopConfirmed', 'authorizationGranted', 'credentialsPublished', 'hostedAdmission', 'currentMatchEstablished', 'independentCurrentnessEstablished'].sort());
  for (const row of value.history) assert.deepEqual(Object.keys(row).sort(), ['observationSequence', 'phase', 'observationOutcome', 'historicalCommitObserved', 'currentRowMatchedWhenObserved'].sort());
}
const entry = (sequence, state, observed = null) => ({ observationSequence: sequence, phase: state === null ? 'observing' : 'recorded',
  observationOutcome: state, historicalCommitObserved: state !== null && state !== 'UNRESOLVED', currentRowMatchedWhenObserved: observed });
async function pending(r) {
  const image = await f.registration(); await r.stub.prepare(image); try { await r.stub.dispatch(); } catch (error) { assert.equal(error.message, UNAVAILABLE); }
  const row = await r.row(); assert.equal(row.phase, 'pending'); assert.equal(row.revision, 2);
  const original = await r.stub.readOriginal(); assert.deepEqual(original.beforeImage, image); assert.equal(original.operationId, row.operation_id);
  assert.equal(original.targetId, f.targetId); assert.deepEqual(original.afterImage, { ...image, enabled: false, state: 'revoked', credential_epoch: image.credential_epoch + 1 });
  return row;
}
async function preserved(r, row) {
  assert.deepEqual(await r.row(), row); await rejected(r.stub.dispatch()); await rejected(r.stub.prepare(JSON.parse(row.before_image)));
  assert.deepEqual(await r.row(), row);
}
const noSql = () => jsonResponse({ transport_completed: true });
let f;
before(async () => {
  f = await database(); console.log('REGISTRY_STOP_SETTLEMENT_LOCAL_META ' + JSON.stringify({ ...scope, engine: f.cluster.engine, ...f.cluster.settings, install_enrolled_nothing: true }));
});
beforeEach(async () => { await f.activate(); }); // Trusted synthetic setup BETWEEN independent cases, never part of the new primitive.
afterEach(() => { assert.equal(counters().open_connections, 0, 'RGS_OWNED_CONNECTION_LEAK'); assert.equal(counters().open_runtimes, 0, 'RGS_OWNED_RUNTIME_LEAK'); });
after(async () => {
  await disposeAll(); if (f) await f.close(); const clean = counters();
  for (const k of ['network_denials', 'unexpected_outbound', 'open_runtimes', 'open_connections']) assert.equal(clean[k], 0);
  console.log('REGISTRY_STOP_SETTLEMENT_LOCAL_CLEAN ' + JSON.stringify({ ...scope, ...clean }));
});

test('RGS01 default closed touches no capability; strict configuration, singleton and HTTP404 expose no settlement input/reset/release API', async () => {
  const poison = new Proxy({}, { get() { assert.fail('RGS_DISABLED_CAPABILITY_TOUCHED'); } });
  for (const c of [undefined, null, { enabled: false }, { enabled: 1 }]) assert.equal(await createLocalRegistryStopSettlement(poison, c, poison, poison), null);
  let reads = 0; const c = Object.defineProperty({}, 'enabled', { get() { reads++; return true; } });
  for (const configuration of [c, { enabled: true }, { enabled: true, targetId: f.targetId, timeoutMs: 49 },
    { enabled: true, targetId: f.targetId, timeoutMs: 3001 }, { enabled: true, targetId: f.targetId, extra: true }])
    await rejected(createLocalRegistryStopSettlement(poison, configuration, 'a'.repeat(64), () => assert.fail('RGS_INVALID_OBSERVER')));
  assert.equal(reads, 0);
  await rejected(createLocalRegistryStopSettlement(poison, { enabled: true, targetId: f.targetId }, 'bad', () => {}));
  const before = counters(), disabled = await runtime(f, { configuration: null });
  try { await rejected(disabled.stub.status()); await rejected(disabled.stub.observe());
    assert.deepEqual(await disabled.storage.exec("SELECT name FROM sqlite_master WHERE name='registry_stop_observation_v1'"), []);
    assert.equal((await disabled.fetch('https://unrouted.synthetic.invalid/observe')).status, 404);
  } finally { await disabled.close(); }
  const r = await runtime(f, { stopHandler: noSql });
  try {
    summary(await r.stub.status(), 0, 'NO_OBSERVATIONS'); await rejected(r.otherStatus('different-singleton'));
    assert.equal((await r.mf.dispatchFetch('https://unrouted.synthetic.invalid/observe')).status, 404);
    const row = await pending(r);
    for (const method of ['settle', 'reset', 'clear', 'release', 'credentials']) await rejected(r.stub[method]({ committed: true }));
    await rejected(r.stub.observe({ operationId: randomUUID(), localExactCommitObserved: true })); await rejected(r.stub.status('extra'));
    summary(await r.stub.status(), 0, 'NO_OBSERVATIONS'); await preserved(r, row);
    const observed = await r.stub.observe(); summary(observed, 1, 'STORED_HISTORY', false, true);
  } finally { await r.close(); }
  assert.equal(counters().observation_bridge_calls, before.observation_bridge_calls + 1);
});

test('RGS02 only the already durable complete original pending is observable; empty/staged rows cannot invent an operation or dispatch', async () => {
  const calls = counters().observation_bridge_calls, dispatches = counters().dispatch_calls;
  for (const phase of ['empty', 'staged']) {
    let r = await runtime(f); const directory = r.directory;
    try {
      await r.stub.intentStatus(); if (phase === 'staged') await r.stub.prepare(await f.registration()); const row = await r.row();
      await rejected(r.stub.observe()); assert.deepEqual(await r.history(), []); assert.deepEqual(await r.row(), row);
      await r.close(); r = await runtime(f, { directory }); await rejected(r.stub.observe()); assert.deepEqual(await r.row(), row);
    } finally { await r.close(); }
  }
  assert.equal(counters().observation_bridge_calls, calls); assert.equal(counters().dispatch_calls, dispatches);
});

test('RGS03 lost original stop ACK -> exact original read-only COMMIT/close -> private recorded fact/sync; real recreation never reacknowledges or clears the original', async () => {
  const before = counters(), receipts = await f.receipts();
  let r = await runtime(f, { stopHandler: expected => f.stop(expected, { loseAck: true }) }); const directory = r.directory;
  try {
    const row = await pending(r), original = await r.stub.readOriginal(); assert.equal(await f.receipts(), receipts + 1);
    const value = await r.stub.observe(); summary(value, 1, 'STORED_HISTORY', true, true);
    assert.deepEqual(value.history, [entry(1, 'EXACT_COMMITTED_CURRENT_MATCH', true)]);
    const [stored] = await r.history(); assert.equal(stored.intent_image, JSON.stringify(row)); assert.equal(stored.operation_id, row.operation_id);
    assert.equal(stored.profile, scope.profile); assert.equal(stored.target_id, f.targetId); assert.equal(stored.object_id, row.object_id);
    const trace = f.traces.at(-1); assert.deepEqual(trace.steps, ['BEGIN ISOLATION LEVEL READ COMMITTED READ ONLY', "SET LOCAL lock_timeout='500ms'", "SET LOCAL statement_timeout='1000ms'", 'OBSERVE', 'COMMIT']);
    assert.equal(trace.closed, true); assert.equal(trace.endCalls, 1); assert.equal(trace.operationId, row.operation_id);
    assert.deepEqual((await r.stub.syncTrace()).filter(x => x.kind === 'observation').map(x => x.phase), ['startup', 'observing', 'recorded']);
    assert.deepEqual(await f.registration(), original.afterImage); summary(await r.stub.status(), 1, 'STORED_HISTORY', true); await preserved(r, row);
    await r.close(); r = await runtime(f, { directory }); summary(await r.stub.status(), 1, 'STORED_HISTORY', true); await preserved(r, row);
    assert.deepEqual(await r.history(), [stored]); assert.equal(JSON.stringify(await r.stub.status()).includes(row.operation_id), false);
  } finally { await r.close(); }
  assert.equal(counters().dispatch_calls, before.dispatch_calls + 1); assert.equal(counters().sql_stop_calls, before.sql_stop_calls + 1);
  assert.equal(counters().observation_connections, before.observation_connections + 1); assert.equal(counters().observed_readonly_commits, before.observed_readonly_commits + 1);
});

test('RGS04 actual original rollback plus HTTP200 stays UNRESOLVED; each explicit reobservation uses the SAME original, never a rollback proof or automatic retry', async () => {
  const before = counters(), receipts = await f.receipts();
  let r = await runtime(f, { stopHandler: expected => f.stop(expected, { rollback: true }) }); const directory = r.directory;
  try {
    const row = await pending(r), image = JSON.parse(row.before_image);
    assert.deepEqual(await f.registration(), image); assert.equal(await f.receipts(), receipts);
    const a = await r.stub.observe(); summary(a, 1, 'STORED_HISTORY', false, true); assert.deepEqual(a.history, [entry(1, 'UNRESOLVED')]);
    const first = await r.history(), calls = counters().observation_bridge_calls; summary(await r.stub.status(), 1, 'STORED_HISTORY');
    assert.equal(counters().observation_bridge_calls, calls);
    const b = await r.stub.observe(); summary(b, 2, 'STORED_HISTORY', false, true); assert.deepEqual(b.history, [entry(1, 'UNRESOLVED'), entry(2, 'UNRESOLVED')]);
    assert.deepEqual((await r.history())[0], first[0]); assert.equal((await r.history())[1].operation_id, row.operation_id); await preserved(r, row);
    await r.close(); r = await runtime(f, { directory }); summary(await r.stub.status(), 2, 'STORED_HISTORY'); await preserved(r, row);
  } finally { await r.close(); }
  assert.equal(counters().dispatch_calls, before.dispatch_calls + 1); assert.equal(counters().sql_stop_calls, before.sql_stop_calls + 1);
  assert.equal(counters().observation_bridge_calls, before.observation_bridge_calls + 2);
});

test('RGS05 another op receipt, identical revoked row and higher epoch never settle THIS original operation', async () => {
  const replacement = randomUUID(), before = counters();
  const r = await runtime(f, { stopHandler: expected => f.stop({ ...expected, operationId: replacement }) });
  try {
    const row = await pending(r); assert.notEqual(row.operation_id, replacement);
    assert.deepEqual(await f.registration(), JSON.parse(row.after_image));
    const a = await r.stub.observe(); summary(a, 1, 'STORED_HISTORY', false, true); assert.deepEqual(a.history, [entry(1, 'UNRESOLVED')]);
    await f.activate(); await f.a.query("UPDATE pi1_rgw_control_v1.gateway SET enabled=false,state='revoked',credential_epoch=credential_epoch+1");
    assert((await f.registration()).credential_epoch > JSON.parse(row.after_image).credential_epoch);
    const b = await r.stub.observe(); summary(b, 2, 'STORED_HISTORY', false, true); assert.equal(b.history[1].currentRowMatchedWhenObserved, null); await preserved(r, row);
  } finally { await r.close(); }
  assert.equal(counters().sql_stop_calls, before.sql_stop_calls + 1);
});

test('RGS06 saved historical MATCH is not a current authorization; later DIFFERENT observation appends without erasing historical COMMIT or previous snapshot', async () => {
  const r = await runtime(f);
  try {
    const row = await pending(r), first = await r.stub.observe(); summary(first, 1, 'STORED_HISTORY', true, true); const stored = await r.history();
    await f.activate(); assert.notDeepEqual(await f.registration(), JSON.parse(row.after_image));
    const stale = await r.stub.status(); summary(stale, 1, 'STORED_HISTORY', true); assert.deepEqual(stale.history, [entry(1, 'EXACT_COMMITTED_CURRENT_MATCH', true)]);
    const second = await r.stub.observe(); summary(second, 2, 'STORED_HISTORY', true, true);
    assert.deepEqual(second.history, [entry(1, 'EXACT_COMMITTED_CURRENT_MATCH', true), entry(2, 'EXACT_COMMITTED_CURRENT_DIFFERS', false)]);
    assert.deepEqual((await r.history())[0], stored[0]); await preserved(r, row);
  } finally { await r.close(); }
});

test('RGS07 SELECT alone is not observation settlement; a held real read-only COMMIT keeps pending while parallel calls make no connector or stop', async () => {
  const entered = deferred(), release = deferred(), before = counters();
  const r = await runtime(f, { observationHandler: async expected => jsonResponse(await f.observe(expected, {
    beforeQuery: async text => { if (text === 'COMMIT') { entered.resolve(); await release.promise; } },
  })) }); let result;
  try {
    const row = await pending(r); result = outcome(r.stub.observe()); await enteredOrFailed(entered, result);
    const value = await r.stub.status(); summary(value, 1, 'OBSERVATION_PENDING'); assert.deepEqual(value.history, [entry(1, null)]);
    await Promise.all(Array.from({ length: 12 }, () => rejected(r.stub.observe()))); await preserved(r, row);
    assert.equal(counters().observation_connections, before.observation_connections + 1); assert.equal(counters().observed_readonly_commits, before.observed_readonly_commits);
    release.resolve(); const done = await result; assert.equal(done.error, undefined); summary(done.value, 1, 'STORED_HISTORY', true, true);
  } finally { release.resolve(); if (result) await result; await r.close(); }
  assert.equal(counters().dispatch_calls, before.dispatch_calls + 1); assert.equal(counters().sql_stop_calls, before.sql_stop_calls + 1);
});

test('RGS08 observer COMMIT ACK loss, actual ROLLBACK command, query error and mismatched SQL receipt never persist an exact settlement', async () => {
  for (const mode of ['lost-commit-ack', 'rollback-command', 'query-error', 'wrong-sql-operation']) {
    await f.activate(); const before = counters();
    let r = await runtime(f, { observationHandler: async expected => jsonResponse(await f.observe(expected, {
      loseCommitAck: mode === 'lost-commit-ack', beforeQuery: async (text, parameters, c) => {
        if (mode === 'query-error' && text.startsWith('SELECT')) await c.query('SELECT 1/0');
        if (mode === 'rollback-command' && text === 'COMMIT') { try { await c.query('SELECT 1/0'); } catch (error) { assert.equal(error.code, '22012'); } }
      }, afterQuery: (text, out) => {
        if (mode !== 'wrong-sql-operation' || !text.startsWith('SELECT')) return out;
        const body = JSON.parse(out.rows[0].body); body.operation_id = randomUUID(); return { ...out, rows: [{ body: JSON.stringify(body) }] };
      },
    })) }); const directory = r.directory;
    try {
      const row = await pending(r); await rejected(r.stub.observe()); summary(await r.stub.status(), 1, 'OBSERVATION_PENDING');
      assert.deepEqual((await r.stub.status()).history, [entry(1, null)]); await rejected(r.stub.observe()); await preserved(r, row);
      await r.close(); r = await runtime(f, { directory }); await rejected(r.stub.observe()); summary(await r.stub.status(), 1, 'OBSERVATION_PENDING'); await preserved(r, row);
    } finally { await r.close(); }
    assert.equal(counters().observation_bridge_calls, before.observation_bridge_calls + 1); assert.equal(counters().sql_stop_calls, before.sql_stop_calls + 1);
  }
});

test('RGS09 bare success booleans/unbound results and wrong profile/object/target/op/images/sequence or inconsistent flags are rejected, not adopted as settlement', async () => {
  const modes = ['bare-success', 'unbound', 'profile', 'objectId', 'targetId', 'operationId', 'beforeImage', 'afterImage', 'observationSequence', 'extra', 'true-flag', 'inconsistent', 'missing'];
  for (const mode of modes) {
    const r = await runtime(f, { stopHandler: noSql, observationHandler: async expected => {
      const bound = await f.observe(expected);
      if (mode === 'bare-success') return jsonResponse({ committed: true, registryStopConfirmed: true });
      if (mode === 'unbound') return jsonResponse(bound.observation);
      if (mode === 'profile') bound.profile = 'different-profile';
      if (mode === 'objectId') bound.objectId = 'f'.repeat(64);
      if (mode === 'targetId' || mode === 'operationId') bound[mode] = randomUUID();
      if (mode === 'beforeImage' || mode === 'afterImage') bound[mode].max_token_seconds = 299;
      if (mode === 'observationSequence') bound.observationSequence++;
      if (mode === 'extra') bound.committed = true;
      if (mode === 'true-flag') bound.observation.credentialsPublished = true;
      if (mode === 'inconsistent') bound.observation.localExactCommitObserved = true;
      if (mode === 'missing') delete bound.observation.localCurrentRowMatches;
      return jsonResponse(bound);
    } });
    try { const row = await pending(r); await rejected(r.stub.observe()); summary(await r.stub.status(), 1, 'OBSERVATION_PENDING'); await preserved(r, row); }
    finally { await r.close(); }
  }
});

test('RGS10 non-data results never run getters/toJSON; duplicate JSON, redirect/error/overflow and incomplete EOF cannot become observation facts', async () => {
  for (const mode of ['getter', 'toJSON', 'symbol', 'hidden', 'prototype', 'duplicate', 'redirect', 'non200', 'overflow', 'stalled-eof']) {
    const r = await runtime(f, { stopHandler: noSql, configuration: { enabled: true, targetId: f.targetId, timeoutMs: 250 },
      resultProbe: ['getter', 'toJSON', 'symbol', 'hidden', 'prototype'].includes(mode) ? mode : undefined, observationHandler: async expected => {
        if (mode === 'duplicate') return rawResponse('{"profile":"x","profile":"x"}', { status: 200 });
        if (mode === 'redirect') return rawResponse(null, { status: 302, headers: { location: 'https://must-not-follow.synthetic.invalid/' } });
        if (mode === 'non200') return jsonResponse({ committed: true }, 503);
        if (mode === 'overflow') return rawResponse('x'.repeat(16385), { status: 200 });
        if (mode === 'stalled-eof') {
          let timer; return rawResponse(new ReadableStream({ start(controller) { controller.enqueue(new TextEncoder().encode('{"committed":true}'));
            timer = setTimeout(() => { try { controller.close(); } catch {} }, 600); }, cancel() { clearTimeout(timer); } }), { status: 200 });
        }
        return jsonResponse(await f.observe(expected));
      } });
    try { const row = await pending(r); await rejected(r.stub.observe()); assert.equal(await r.stub.probeReads(), 0);
      summary(await r.stub.status(), 1, 'OBSERVATION_PENDING'); await preserved(r, row); }
    finally { await r.close(); }
  }
});

async function writeFault(r, phase, mode) {
  const kind = phase === 'observing' ? 'INSERT' : 'UPDATE', moment = mode === 'abort' ? 'BEFORE' : 'AFTER';
  const body = mode === 'abort' ? "SELECT RAISE(ABORT,'SYNTHETIC_OBSERVATION_ABORT');"
    : mode === 'fail' ? "SELECT RAISE(FAIL,'SYNTHETIC_OBSERVATION_FAIL');"
    : mode === 'operation_id' ? "UPDATE registry_stop_observation_v1 SET operation_id='00000000-0000-4000-8000-000000009999' WHERE sequence=NEW.sequence;"
    : mode === 'intent_image' ? "UPDATE registry_stop_observation_v1 SET intent_image=json_set(NEW.intent_image,'$.target_id','00000000-0000-4000-8000-000000009999') WHERE sequence=NEW.sequence;"
    : mode === 'original' ? "UPDATE registry_stop_intent_v1 SET reason='modified-by-local-fault';"
    : "UPDATE registry_stop_observation_v1 SET outcome='EXACT_COMMITTED_CURRENT_DIFFERS',match_when_observed=0 WHERE sequence=NEW.sequence;";
  await r.storage.exec(`CREATE TRIGGER local_observation_fault ${moment} ${kind} ON registry_stop_observation_v1 WHEN NEW.phase='${phase}' BEGIN ${body} END;`);
}

test('RGS11 pending observation INSERT ABORT/AFTER FAIL/full-binding or original-row rewrite rolls back the whole local transaction before ANY observer call', async () => {
  for (const mode of ['abort', 'fail', 'operation_id', 'intent_image', 'original']) {
    const before = counters(); let r = await runtime(f, { stopHandler: noSql }); const directory = r.directory;
    try {
      const row = await pending(r); await writeFault(r, 'observing', mode); await rejected(r.stub.observe());
      assert.deepEqual(await r.history(), []); assert.deepEqual(await r.row(), row); await rejected(r.stub.observe());
      await r.close(); r = await runtime(f, { directory }); summary(await r.stub.status(), 0, 'NO_OBSERVATIONS'); await preserved(r, row);
    } finally { await r.close(); }
    assert.equal(counters().observation_bridge_calls, before.observation_bridge_calls);
  }
});

test('RGS12 recording UPDATE ABORT/AFTER FAIL/op/full-intent/outcome rewrite cannot turn an exact observer result into acknowledged durable settlement', async () => {
  for (const mode of ['abort', 'fail', 'operation_id', 'intent_image', 'outcome']) {
    await f.activate(); let r = await runtime(f); const directory = r.directory;
    try {
      const row = await pending(r); await writeFault(r, 'recorded', mode); await rejected(r.stub.observe());
      summary(await r.stub.status(), 1, 'OBSERVATION_PENDING'); assert.deepEqual((await r.stub.status()).history, [entry(1, null)]); await preserved(r, row);
      await r.close(); r = await runtime(f, { directory }); summary(await r.stub.status(), 1, 'OBSERVATION_PENDING'); await rejected(r.stub.observe()); await preserved(r, row);
    } finally { await r.close(); }
  }
});

test('RGS13 synthetic lost ACK AFTER real observing/recorded sync is never retroactively acknowledged by status or actual recreation; no stop redispatch', async () => {
  for (const phase of ['observing', 'recorded']) {
    const before = counters(); let r = await runtime(f, { stopHandler: noSql, syncAckLoss: phase }); const directory = r.directory;
    try {
      const row = await pending(r); await rejected(r.stub.observe()); const stored = await r.history();
      summary(await r.stub.status(), 1, phase === 'observing' ? 'OBSERVATION_PENDING' : 'STORED_HISTORY');
      assert.equal(stored[0].phase, phase); await rejected(r.stub.observe()); await preserved(r, row);
      await r.close(); r = await runtime(f, { directory }); summary(await r.stub.status(), 1, phase === 'observing' ? 'OBSERVATION_PENDING' : 'STORED_HISTORY');
      assert.deepEqual(await r.history(), stored); if (phase === 'observing') await rejected(r.stub.observe()); await preserved(r, row);
    } finally { await r.close(); }
    assert.equal(counters().observation_bridge_calls, before.observation_bridge_calls + Number(phase === 'recorded'));
    assert.equal(counters().dispatch_calls, before.dispatch_calls + 1);
  }
});

test('RGS14 actual sync then late ACK, or observer finishing after the local deadline, cannot continue/publish/rewrite after timeout', async () => {
  for (const phase of ['observing', 'recorded', 'observer']) {
    await f.activate(); const done = deferred(), before = counters();
    let r = await runtime(f, { configuration: { enabled: true, targetId: f.targetId, timeoutMs: 250 },
      syncDelayPhase: phase === 'observer' ? undefined : phase, observationHandler: async expected => {
        try { return jsonResponse(await f.observe(expected, { beforeQuery: async text => { if (phase === 'observer' && text.startsWith('SELECT')) await delay(600); } })); }
        finally { done.resolve(); }
      } }); const directory = r.directory;
    try {
      const row = await pending(r); await within(rejected(r.stub.observe()), 'RGS_LATE_SYNC_INPUT_GATE_NOT_RELEASED');
      if (phase === 'observing') await delay(650); else { await within(done.promise, 'RGS_EXPECTED_READONLY_OBSERVATION_NOT_CALLED'); await delay(650); }
      const stored = await within(r.history(), 'RGS_LATE_SYNC_INPUT_GATE_NOT_RELEASED'), recorded = phase === 'recorded';
      summary(await within(r.stub.status(), 'RGS_LATE_SYNC_INPUT_GATE_NOT_RELEASED'), 1, recorded ? 'STORED_HISTORY' : 'OBSERVATION_PENDING', recorded); await rejected(r.stub.observe()); await preserved(r, row);
      await r.close(); r = await runtime(f, { directory }); summary(await r.stub.status(), 1, recorded ? 'STORED_HISTORY' : 'OBSERVATION_PENDING', recorded);
      assert.deepEqual(await r.history(), stored); if (!recorded) await rejected(r.stub.observe()); await preserved(r, row);
    } finally { await r.close(); }
    assert.equal(counters().observation_bridge_calls, before.observation_bridge_calls + Number(phase !== 'observing'));
    assert.equal(counters().dispatch_calls, before.dispatch_calls + 1);
  }
});

test('RGS15 terminate REAL workerd while observer COMMIT is held, recreate same SQLite, then let old read-only COMMIT/result arrive: pending remains and no lease revives', async () => {
  const entered = deferred(), release = deferred(), done = deferred(), before = counters(); let result;
  let r = await runtime(f, { observationHandler: async expected => {
    try { return jsonResponse(await f.observe(expected, { beforeQuery: async text => { if (text === 'COMMIT') { entered.resolve(); await release.promise; } } })); }
    finally { done.resolve(); }
  } }); const directory = r.directory;
  try {
    const row = await pending(r); result = outcome(r.stub.observe()); await enteredOrFailed(entered, result);
    const stored = await r.history(); assert.equal(stored[0].phase, 'observing'); const start = performance.now(); await r.close();
    assert(performance.now() - start < 3000, 'RGS_REAL_TERMINATION_DID_NOT_INTERRUPT'); assert.equal((await result).error instanceof Error, true);
    r = await runtime(f, { directory }); summary(await r.stub.status(), 1, 'OBSERVATION_PENDING'); await rejected(r.stub.observe()); await preserved(r, row);
    release.resolve(); await done.promise; await delay(25); assert.equal(f.traces.at(-1).closed, true);
    assert.deepEqual(await r.history(), stored); summary(await r.stub.status(), 1, 'OBSERVATION_PENDING'); await rejected(r.stub.observe()); await preserved(r, row);
  } finally { release.resolve(); if (result) { await result; await done.promise; } await r.close(); }
  assert.equal(counters().observation_bridge_calls, before.observation_bridge_calls + 1); assert.equal(counters().dispatch_calls, before.dispatch_calls + 1);
});

test('RGS16 corrupted original/history, wrong target and disabled configuration never reseed/clear history or the original across real recreation', async () => {
  for (const mode of ['bad-original', 'missing-original', 'bad-op', 'bad-image', 'gap', 'wrong-target', 'disabled']) {
    let r = await runtime(f, { stopHandler: noSql }); const directory = r.directory;
    try {
      await pending(r); await r.stub.observe();
      if (mode === 'bad-original') await r.storage.exec("UPDATE registry_stop_intent_v1 SET operation_id='invalid'");
      if (mode === 'missing-original') await r.storage.exec('DELETE FROM registry_stop_intent_v1');
      if (mode === 'bad-op') await r.storage.exec("UPDATE registry_stop_observation_v1 SET operation_id='00000000-0000-4000-8000-000000009999'");
      if (mode === 'bad-image') await r.storage.exec("UPDATE registry_stop_observation_v1 SET intent_image='{}'");
      if (mode === 'gap') await r.storage.exec('UPDATE registry_stop_observation_v1 SET sequence=2');
      const row = await r.row(), history = await r.history(), before = counters(); await r.close();
      r = await runtime(f, { directory, configuration: mode === 'wrong-target' ? { enabled: true, targetId: randomUUID() } : mode === 'disabled' ? { enabled: false } : { enabled: true, targetId: f.targetId } });
      await rejected(r.stub.status()); await rejected(r.stub.observe()); assert.deepEqual(await r.row(), row); assert.deepEqual(await r.history(), history);
      assert.equal(counters().observation_bridge_calls, before.observation_bridge_calls); assert.equal(counters().dispatch_calls, before.dispatch_calls);
    } finally { await r.close(); }
  }
});

test('RGS17 bounded 64 explicit read-only observations keep the same original; capacity/recreation cannot clear history or allocate/retry a stop', async () => {
  const before = counters(); let r = await runtime(f, { stopHandler: noSql }); const directory = r.directory;
  try {
    const row = await pending(r);
    for (let n = 1; n <= 64; n++) { const value = await r.stub.observe(); summary(value, n, 'STORED_HISTORY', false, true); assert.deepEqual(value.history[n - 1], entry(n, 'UNRESOLVED')); }
    const history = await r.history(); assert.equal(history.length, 64); assert(history.every(h => h.operation_id === row.operation_id && h.intent_image === JSON.stringify(row)));
    await rejected(r.stub.observe()); summary(await r.stub.status(), 64, 'STORED_HISTORY'); await preserved(r, row);
    await r.close(); r = await runtime(f, { directory }); summary(await r.stub.status(), 64, 'STORED_HISTORY'); await rejected(r.stub.observe());
    assert.deepEqual(await r.history(), history); await preserved(r, row);
  } finally { await r.close(); }
  assert.equal(counters().observation_bridge_calls, before.observation_bridge_calls + 64); assert.equal(counters().observation_connections, before.observation_connections + 64);
  assert.equal(counters().sql_stop_calls, before.sql_stop_calls); assert.equal(counters().dispatch_calls, before.dispatch_calls + 1);
});

test('RGS18 later missing receipt cannot erase a saved historical COMMIT or become rollback/currentness/recovery permission', async () => {
  let r = await runtime(f); const directory = r.directory;
  try {
    const row = await pending(r); summary(await r.stub.observe(), 1, 'STORED_HISTORY', true, true); const first = (await r.history())[0];
    // Privileged LOCAL fault injection only. This deliberately violates protected PG history; it is NOT a recovery mechanism.
    await f.a.query('ALTER TABLE pi1_rgc_control_v1.receipts DISABLE TRIGGER receipt_immutable');
    try { await f.a.query('DELETE FROM pi1_rgc_control_v1.receipts WHERE operation_id=$1', [row.operation_id]); }
    finally { await f.a.query('ALTER TABLE pi1_rgc_control_v1.receipts ENABLE TRIGGER receipt_immutable'); }
    await rejected(r.stub.observe()); const value = await r.stub.status(); summary(value, 2, 'OBSERVATION_PENDING', true);
    assert.deepEqual(value.history, [entry(1, 'EXACT_COMMITTED_CURRENT_MATCH', true), entry(2, null)]); assert.deepEqual((await r.history())[0], first); await preserved(r, row);
    await r.close(); r = await runtime(f, { directory }); summary(await r.stub.status(), 2, 'OBSERVATION_PENDING', true); await rejected(r.stub.observe()); await preserved(r, row);
  } finally { await r.close(); }
});

test('RGS19 full-history postcheck rejects an AFTER INSERT rewrite of an older valid observation, not just the newest RETURNING row', async () => {
  const before = counters(), r = await runtime(f, { stopHandler: noSql });
  try {
    const row = await pending(r); summary(await r.stub.observe(), 1, 'STORED_HISTORY', false, true); const first = await r.history();
    await r.storage.exec(`CREATE TRIGGER local_history_rewrite AFTER INSERT ON registry_stop_observation_v1 WHEN NEW.sequence=2 BEGIN
      UPDATE registry_stop_observation_v1 SET outcome='EXACT_COMMITTED_CURRENT_MATCH',match_when_observed=1 WHERE sequence=1; END;`);
    await rejected(r.stub.observe()); assert.deepEqual(await r.history(), first); summary(await r.stub.status(), 1, 'STORED_HISTORY'); await preserved(r, row);
  } finally { await r.close(); }
  assert.equal(counters().observation_bridge_calls, before.observation_bridge_calls + 1);
});

test('RGS20 original full-image mutation while a read-only observation is in flight prevents final recording, including across recreation', async () => {
  const entered = deferred(), release = deferred(); let result;
  let r = await runtime(f, { observationHandler: async expected => jsonResponse(await f.observe(expected, {
    beforeQuery: async text => { if (text === 'COMMIT') { entered.resolve(); await release.promise; } },
  })) }); const directory = r.directory;
  try {
    const row = await pending(r); result = outcome(r.stub.observe()); await enteredOrFailed(entered, result);
    const history = await r.history();
    await r.storage.exec("UPDATE registry_stop_intent_v1 SET before_image=json_set(before_image,'$.max_token_seconds',299),after_image=json_set(after_image,'$.max_token_seconds',299)");
    const changed = await r.row(); assert.notDeepEqual(changed, row); release.resolve(); assert.equal((await result).error?.message, UNAVAILABLE);
    assert.deepEqual(await r.history(), history); assert.deepEqual(await r.row(), changed); await rejected(r.stub.status()); await rejected(r.stub.observe());
    await r.close(); r = await runtime(f, { directory }); await rejected(r.stub.status()); await rejected(r.stub.observe()); assert.deepEqual(await r.history(), history); assert.deepEqual(await r.row(), changed);
  } finally { release.resolve(); if (result) await result; await r.close(); }
});
