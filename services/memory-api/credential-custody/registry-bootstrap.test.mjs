/** New LOCAL bootstrap-journal checks: actual workerd/SQLite, synthetic sessions, NO seed or production handoff. */
import { test as nodeTest, after } from 'node:test';
import assert from 'node:assert/strict';
import { setTimeout as delay } from 'node:timers/promises';
import { fixture, runtime, jsonResponse, rawResponse, tokenResponse, counters, disposeAll, assertEncrypted } from './registry-bootstrap-fixtures.mjs';
import { createLocalRegistryBootstrap } from './registry-bootstrap.mjs';
import { UNAVAILABLE } from './policy.mjs';
const test = (name, fn) => nodeTest(name, { timeout: 20000 }, fn);
const rejected = promise => assert.rejects(promise, e => e instanceof Error && e.message === UNAVAILABLE && e.cause === undefined);
const deferred = () => { let resolve; const promise = new Promise(r => { resolve = r; }); return { promise, resolve }; };
const outcome = p => p.then(value => ({ value }), error => ({ error }));
const enteredOrFailed = (entered, result) => Promise.race([entered.promise, result.then(() => { throw new Error('BOOTSTRAP_EXPECTED_PENDING_DISPATCH'); })]);
const receipt = (value, phase) => {
  assert.equal(value.phase, phase);
  assert.deepEqual(Object.keys(value).sort(), ['phase', 'revision', 'credentialVersion', 'operationId', 'binding', 'expiresAt',
    'credentialsPublished', 'authorizationGranted', 'registryCommitConfirmed'].sort());
  for (const flag of ['credentialsPublished', 'authorizationGranted', 'registryCommitConfirmed']) assert.equal(value[flag], false);
};
const scope = Object.freeze({ profile: 'supabase-auth-registry-read.v1-local-candidate', authority: 'project_registry',
  miniflare: '4.20260730.0', workerd: '1.20260730.1', storage: 'actual local DO SQLite',
  local_journal_implemented: true, initial_host_seed: false, real_auth: false, registry_transaction: false,
  credentials_published: false, production_entry_wired: false, control_authentication_established: false,
  independent_currentness_established: false, hosted_admission: false, cloud_access: false });
console.log('REGISTRY_BOOTSTRAP_LOCAL_META ' + JSON.stringify(scope));
after(async () => {
  await disposeAll(); const clean = counters();
  assert.equal(clean.network_denials, 0); assert.equal(clean.unexpected_outbound, 0); assert.equal(clean.open_runtimes, 0);
  console.log('REGISTRY_BOOTSTRAP_LOCAL_CLEAN ' + JSON.stringify({ ...scope, ...clean }));
});

test('RB01 default closed touches no input capability; only the unrouted local fixture can reach the new empty journal', async () => {
  const poison = new Proxy({}, { get() { assert.fail('DISABLED_BOOTSTRAP_INPUT_TOUCHED'); } });
  assert.equal(await createLocalRegistryBootstrap(poison, undefined, poison, poison, poison), null);
  assert.equal(await createLocalRegistryBootstrap(poison, '{"enabled":false}', poison, poison, poison), null);
  const before = counters().synthetic_refresh_calls, disabled = await runtime(undefined);
  try {
    await rejected(disabled.stub.status()); await rejected(disabled.stub.stage('synthetic-not-stored')); await rejected(disabled.stub.attempt());
    assert.deepEqual(await disabled.storage.exec("SELECT name FROM sqlite_master WHERE name='registry_bootstrap_v1'"), []);
    assert.equal((await disabled.fetch('https://unrouted.synthetic.invalid/stage')).status, 404);
    assert.equal((await disabled.mf.dispatchFetch('https://unrouted.synthetic.invalid/credentials')).status, 404);
  } finally { await disabled.close(); }
  const f = await fixture(), r = await runtime(f);
  try {
    receipt(await r.stub.status(), 'empty'); const row = await r.row();
    assert.equal(row.revision, 0); assert.equal(row.credential_version, 0); assert.equal(row.envelope, null);
    await rejected(r.otherStatus('not-the-registry-singleton')); await rejected(r.stub.attempt());
    for (const method of ['credentials', 'enrol', 'reset']) await assert.rejects(r.stub[method]());
    assert.equal((await r.fetch('https://unrouted.synthetic.invalid/attempt')).status, 404);
    assert.equal((await r.mf.dispatchFetch('https://unrouted-registry-driver.synthetic.invalid/', { method: 'POST', body: '{}' })).status, 404);
    assert.deepEqual(await r.row(), row);
  } finally { await r.close(); }
  assert.equal(counters().synthetic_refresh_calls, before);
});

test('RB02 trusted synthetic initial-session refresh material is staged encrypted, not promoted or resumed after runtime recreation', async () => {
  const f = await fixture(), ordinary = await f.ordinaryAccess(), before = counters().synthetic_refresh_calls;
  let r = await runtime(f); const directory = r.directory;
  try {
    await rejected((await r.policy()).verifyAccess(ordinary)); // Ordinary login token is NOT a new-profile bearer.
    const staged = await r.stub.stage(f.refreshToken); receipt(staged, 'staged');
    assert.equal(staged.revision, 1); assert.equal(staged.credentialVersion, 0); assert.equal(staged.expiresAt, 0);
    const row = await r.row(); assert.match(row.op_id, /^[0-9a-f-]{36}$/); await r.assertInitial();
    assert.deepEqual((await r.stub.syncTrace()).map(x => x.phase), ['empty', 'staged']);
    await r.close(); assertEncrypted(directory, [ordinary, f.refreshToken, f.wrappingKey]);
    r = await runtime(f, { directory }); receipt(await r.stub.status(), 'staged'); assert.deepEqual(await r.row(), row);
    await r.assertInitial(); await rejected(r.stub.attempt()); await rejected(r.stub.stage(f.refreshToken));
    assert.deepEqual(await r.row(), row); assert.equal(counters().synthetic_refresh_calls, before);
  } finally { await r.close(); }
});

test('RB03 complete pending and real sync precede the ONE exchange; concurrent attempts release nothing; full new set stays sealed-unreleased across recreation', async () => {
  const f = await fixture(), entered = deferred(), release = deferred(), exp = Math.floor(Date.now() / 1000) + 240;
  let attempts = 0, next, pending, original;
  let r = await runtime(f, { handler: async (input, meta) => {
    attempts++; assert.equal(input.refresh_token === f.refreshToken, true, 'INITIAL_REFRESH_CHANGED');
    pending = await r.row(); assert.equal(pending.phase, 'pending'); assert.equal(pending.op_id, meta.operationId);
    assert.deepEqual(pending, { ...original, phase: 'pending', revision: 2, reason: 'initial_refresh_pending' });
    assert.deepEqual((await r.stub.syncTrace()).map(x => x.phase), ['empty', 'staged', 'pending']);
    entered.resolve(); await release.promise; next = await f.token({ exp }); return jsonResponse(tokenResponse(f, next));
  } }); const directory = r.directory;
  try {
    receipt(await r.stub.stage(f.refreshToken), 'staged'); original = await r.row();
    const result = outcome(r.stub.attempt()); await enteredOrFailed(entered, result);
    receipt(await r.stub.status(), 'pending'); await r.assertInitial();
    await Promise.all(Array.from({ length: 12 }, () => rejected(r.stub.attempt())));
    await rejected(r.stub.stage(f.refreshToken)); assert.equal(attempts, 1); assert.deepEqual(await r.row(), pending);
    release.resolve(); const done = await result; assert.equal(done.error === undefined, true, 'LOCAL_COMPLETION_FAILED');
    receipt(done.value, 'sealed_unreleased'); assert.equal(done.value.credentialVersion, 1); assert.equal(done.value.expiresAt, exp);
    const stored = await r.row(); assert.equal(stored.revision, 3); assert.equal(stored.op_id, original.op_id);
    await r.assertStoredSet(next); await rejected(r.stub.attempt()); await assert.rejects(r.stub.credentials());
    await r.close(); assertEncrypted(directory, [f.refreshToken, f.nextRefresh, next, f.wrappingKey]);
    r = await runtime(f, { directory }); receipt(await r.stub.status(), 'sealed_unreleased');
    assert.deepEqual(await r.row(), stored); await r.assertStoredSet(next);
    await rejected(r.stub.attempt()); await rejected(r.stub.stage(f.refreshToken)); assert.equal(attempts, 1);
  } finally { release.resolve(); await r.close(); }
});

test('RB04 malformed calls cannot mutate or consume a valid stage; two concurrent valid stages have one winner; expired configuration cannot stage', async () => {
  const f = await fixture(), before = counters().synthetic_refresh_calls, r = await runtime(f);
  try {
    receipt(await r.stub.status(), 'empty'); const empty = await r.row();
    for (const value of [null, {}, [], '', 'not printable\n', 'x'.repeat(2049)]) await rejected(r.stub.stage(value));
    await rejected(r.stub.stage(f.refreshToken, 'extra')); await rejected(r.stub.status('extra'));
    await rejected(r.stub.attempt('extra')); await rejected(r.stub.isolateLocally('extra')); assert.deepEqual(await r.row(), empty);
    const results = await Promise.allSettled([r.stub.stage(f.refreshToken), r.stub.stage(f.refreshToken)]);
    assert.equal(results.filter(x => x.status === 'fulfilled').length, 1);
    assert.equal(results.filter(x => x.status === 'rejected' && x.reason.message === UNAVAILABLE).length, 1);
    receipt(await r.stub.status(), 'staged'); await r.assertInitial();
    assert.equal((await r.stub.syncTrace()).filter(x => x.phase === 'staged').length, 1);
  } finally { await r.close(); }
  const expired = await runtime(f, { configuration: { ...f.config, validUntil: Math.floor(Date.now() / 1000) - 1 } });
  try { receipt(await expired.stub.status(), 'empty'); await rejected(expired.stub.stage(f.refreshToken)); receipt(await expired.stub.status(), 'empty'); }
  finally { await expired.close(); }
  assert.equal(counters().synthetic_refresh_calls, before);
});

async function writeFault(r, phase, mode) {
  const previous = { staged: 'empty', pending: 'staged', sealed_unreleased: 'pending' }[phase];
  const condition = `OLD.phase='${previous}' AND NEW.phase='${phase}'`;
  const body = mode === 'abort' ? "SELECT RAISE(ABORT,'SYNTHETIC_BOOTSTRAP_ABORT');"
    : mode === 'fail' ? "SELECT RAISE(FAIL,'SYNTHETIC_BOOTSTRAP_AFTER_FAIL');"
    : `UPDATE registry_bootstrap_v1 SET ${mode}=(CASE substr(NEW.${mode},1,1) WHEN 'A' THEN 'B' ELSE 'A' END)||substr(NEW.${mode},2) WHERE slot=NEW.slot;`;
  await r.storage.exec(`CREATE TRIGGER local_bootstrap_write_fault ${mode === 'abort' ? 'BEFORE' : 'AFTER'} UPDATE ON registry_bootstrap_v1
    WHEN ${condition} BEGIN ${body} END;`);
}

test('RB05 actual stage ABORT, AFTER FAIL and successful nonce/envelope rewrites all roll back and latch blank isolation without exchange', async () => {
  const f = await fixture(), before = counters().synthetic_refresh_calls;
  for (const mode of ['abort', 'fail', 'nonce', 'envelope']) {
    let r = await runtime(f); const directory = r.directory;
    try {
      await r.stub.status(); const empty = await r.row(); await writeFault(r, 'staged', mode);
      await rejected(r.stub.stage(f.refreshToken)); const isolated = { ...empty, phase: 'isolated', revision: 1, reason: 'stage_unavailable' };
      assert.deepEqual(await r.row(), isolated); await rejected(r.stub.attempt()); await rejected(r.stub.stage(f.refreshToken));
      await r.close(); r = await runtime(f, { directory }); receipt(await r.stub.status(), 'isolated');
      assert.deepEqual(await r.row(), isolated); await rejected(r.stub.attempt()); await rejected(r.stub.stage(f.refreshToken));
    } finally { await r.close(); }
  }
  assert.equal(counters().synthetic_refresh_calls, before);
});

test('RB06 actual pending ABORT, AFTER FAIL and nonce/envelope rewrites preserve the exact initial cipher, isolate and never dispatch, including after restart', async () => {
  const f = await fixture(), before = counters().synthetic_refresh_calls;
  for (const mode of ['abort', 'fail', 'nonce', 'envelope']) {
    let r = await runtime(f); const directory = r.directory;
    try {
      await r.stub.stage(f.refreshToken); const staged = await r.row(); await writeFault(r, 'pending', mode);
      await rejected(r.stub.attempt()); const isolated = { ...staged, phase: 'isolated', revision: 2, reason: 'pending_unavailable' };
      assert.deepEqual(await r.row(), isolated); await r.assertInitial(); await rejected(r.stub.attempt());
      await r.close(); r = await runtime(f, { directory }); receipt(await r.stub.status(), 'isolated');
      assert.deepEqual(await r.row(), isolated); await r.assertInitial(); await rejected(r.stub.attempt()); await rejected(r.stub.stage(f.refreshToken));
    } finally { await r.close(); }
  }
  assert.equal(counters().synthetic_refresh_calls, before);
});

test('RB07 after the external result, actual completion ABORT, AFTER FAIL and nonce/envelope rewrites leave the same entire pending row across recreation without retry', async () => {
  const f = await fixture();
  for (const mode of ['abort', 'fail', 'nonce', 'envelope']) {
    let attempts = 0, pending;
    let r = await runtime(f, { handler: async () => {
      attempts++; pending = await r.row(); return jsonResponse(tokenResponse(f, await f.token()));
    } }); const directory = r.directory;
    try {
      await r.stub.stage(f.refreshToken); await writeFault(r, 'sealed_unreleased', mode);
      await rejected(r.stub.attempt()); assert.equal(attempts, 1); assert.deepEqual(await r.row(), pending); await r.assertInitial();
      await rejected(r.stub.attempt()); assert.deepEqual(await r.row(), pending);
      await r.close(); r = await runtime(f, { directory }); receipt(await r.stub.status(), 'pending');
      assert.deepEqual(await r.row(), pending); await r.assertInitial(); await rejected(r.stub.attempt());
      await rejected(r.stub.stage(f.refreshToken)); assert.equal(attempts, 1);
    } finally { await r.close(); }
  }
});

test('RB08 invalid complete responses, ordinary/foreign proof, nonrotation and insufficient signed lifetime never complete or retry', async () => {
  const f = await fixture();
  const cases = [
    () => jsonResponse('{"token_type":"bearer","token_type":"bearer"}'),
    () => jsonResponse('{"access_token":'),
    async () => jsonResponse(tokenResponse(f, await f.ordinaryAccess())),
    async () => jsonResponse(tokenResponse(f, await f.token({ session_id: '00000000-0000-4000-8000-000000007099' }))),
    async () => jsonResponse(tokenResponse(f, await f.token({ pi1_registry_gateway: { profile: scope.profile, authority: 'project_registry',
      generation: f.config.generation, credential_epoch: 2 } }))),
    async () => jsonResponse(tokenResponse(f, await f.token(), f.refreshToken)),
    async () => jsonResponse(tokenResponse(f, await f.token({ exp: Math.floor(Date.now() / 1000) + 30 }))),
  ];
  for (const make of cases) {
    let attempts = 0, pending;
    const r = await runtime(f, { handler: async () => { attempts++; pending = await r.row(); return make(); } });
    try {
      await r.stub.stage(f.refreshToken); await rejected(r.stub.attempt()); receipt(await r.stub.status(), 'pending');
      assert.deepEqual(await r.row(), pending); await r.assertInitial();
      await rejected(r.stub.attempt()); await rejected(r.stub.stage(f.refreshToken)); assert.equal(attempts, 1);
    } finally { await r.close(); }
  }
});

test('RB09 timeout preserves the exact pending operation after a late synthetic response and runtime recreation, with no new exchange', async () => {
  const f = await fixture(); f.config.timeoutMs = 250;
  let attempts = 0, pending;
  let r = await runtime(f, { handler: async () => {
    attempts++; pending = await r.row(); await delay(600); return jsonResponse(tokenResponse(f, await f.token()));
  } }); const directory = r.directory;
  try {
    await r.stub.stage(f.refreshToken); await rejected(r.stub.attempt()); assert.equal(attempts, 1);
    assert.deepEqual(await r.row(), pending); await delay(650); assert.deepEqual(await r.row(), pending);
    await rejected(r.stub.attempt()); await r.close(); r = await runtime(f, { directory });
    receipt(await r.stub.status(), 'pending'); assert.deepEqual(await r.row(), pending); await r.assertInitial();
    await rejected(r.stub.attempt()); await rejected(r.stub.stage(f.refreshToken)); assert.equal(attempts, 1);
  } finally { await r.close(); }
});

test('RB10 local isolation can finish while exchange waits; a late valid result cannot overwrite it or claim a registry stop', async () => {
  const f = await fixture(), entered = deferred(), release = deferred(); let attempts = 0;
  let r = await runtime(f, { handler: async () => {
    attempts++; entered.resolve(); await release.promise; return jsonResponse(tokenResponse(f, await f.token()));
  } }); const directory = r.directory;
  try {
    await r.stub.stage(f.refreshToken); const result = outcome(r.stub.attempt()); await enteredOrFailed(entered, result);
    const pending = await r.row(); const stopped = await r.stub.isolateLocally(); receipt(stopped, 'isolated');
    const isolated = { ...pending, phase: 'isolated', revision: 3, reason: 'local_isolation' }; assert.deepEqual(await r.row(), isolated);
    release.resolve(); const done = await result; assert.equal(done.error?.message, UNAVAILABLE); assert.equal(done.value, undefined);
    assert.deepEqual(await r.row(), isolated); await r.assertInitial(); await r.close(); r = await runtime(f, { directory });
    receipt(await r.stub.status(), 'isolated'); assert.deepEqual(await r.row(), isolated); await rejected(r.stub.attempt()); assert.equal(attempts, 1);
  } finally { release.resolve(); await r.close(); }
});

test('RB11 terminating the real workerd during exchange loses the response but preserves the identical pending row in recreated runtime', async () => {
  const f = await fixture(), entered = deferred(), release = deferred(); let attempts = 0;
  let r = await runtime(f, { handler: async () => {
    attempts++; entered.resolve(); await release.promise; return jsonResponse(tokenResponse(f, await f.token()));
  } }); const directory = r.directory;
  try {
    await r.stub.stage(f.refreshToken); const result = outcome(r.stub.attempt()); await enteredOrFailed(entered, result);
    const pending = await r.row(); const start = performance.now(); await r.close();
    assert(performance.now() - start < 3000, 'FIXTURE_TERMINATION_DID_NOT_INTERRUPT');
    const done = await result; assert.equal(done.error instanceof Error, true); assert.equal(done.value, undefined); assert.equal(attempts, 1);
    assertEncrypted(directory, [f.refreshToken]); release.resolve(); r = await runtime(f, { directory });
    receipt(await r.stub.status(), 'pending'); assert.deepEqual(await r.row(), pending); await r.assertInitial();
    await rejected(r.stub.attempt()); await rejected(r.stub.stage(f.refreshToken)); assert.equal(attempts, 1);
  } finally { release.resolve(); await r.close(); }
});

test('RB12 synthetic lost ACK AFTER actual sync cannot authorize progress: stage isolates, pending never dispatches, completed set isolates, all survive recreation', async () => {
  for (const phase of ['staged', 'pending', 'sealed_unreleased']) {
    const f = await fixture(); let attempts = 0, next;
    let r = await runtime(f, { syncAckLoss: phase, handler: async () => {
      attempts++; next = await f.token(); return jsonResponse(tokenResponse(f, next));
    } }); const directory = r.directory;
    try {
      if (phase === 'staged') await rejected(r.stub.stage(f.refreshToken));
      else { await r.stub.stage(f.refreshToken); await rejected(r.stub.attempt()); }
      const row = await r.row(); assert.equal(row.phase, phase === 'pending' ? 'pending' : 'isolated');
      assert.equal(attempts, phase === 'sealed_unreleased' ? 1 : 0);
      assert.equal(row.reason, phase === 'staged' ? 'stage_unavailable' : phase === 'pending' ? 'initial_refresh_pending' : 'completion_unavailable');
      assert.equal((await r.stub.syncTrace()).some(x => x.phase === phase), true);
      if (next) await r.assertStoredSet(next); else await r.assertInitial();
      await rejected(r.stub.attempt()); await rejected(r.stub.stage(f.refreshToken));
      await r.close(); assertEncrypted(directory, [f.refreshToken, f.nextRefresh, ...(next ? [next] : [])]);
      r = await runtime(f, { directory }); receipt(await r.stub.status(), row.phase); assert.deepEqual(await r.row(), row);
      if (next) await r.assertStoredSet(next); else await r.assertInitial();
      await rejected(r.stub.attempt()); assert.equal(attempts, phase === 'sealed_unreleased' ? 1 : 0);
    } finally { await r.close(); }
  }
});

test('RB13 tamper/config mismatch isolates durably; disabled configuration cannot revive a dispatch lease; missing row is never reseeded', async () => {
  const f = await fixture(), before = counters().synthetic_refresh_calls;
  for (const cause of ['nonce', 'binding', 'disabled', 'missing-row']) {
    let r = await runtime(f); const directory = r.directory;
    try {
      await r.stub.stage(f.refreshToken); const staged = await r.row();
      if (cause === 'nonce') await r.storage.exec("UPDATE registry_bootstrap_v1 SET nonce=(CASE substr(nonce,1,1) WHEN 'A' THEN 'B' ELSE 'A' END)||substr(nonce,2)");
      if (cause === 'missing-row') await r.storage.exec('DELETE FROM registry_bootstrap_v1'); // Trusted LOCAL corruption, not a supported API.
      await r.close();
      const configuration = cause === 'binding' ? { ...f.config, credentialEpoch: 2 } : cause === 'disabled' ? { enabled: false } : f.config;
      r = await runtime(f, { directory, configuration });
      if (['missing-row', 'disabled'].includes(cause)) await rejected(r.stub.status());
      else { receipt(await r.stub.status(), 'isolated'); assert.equal((await r.row()).reason, 'startup_rejected'); }
      await rejected(r.stub.attempt()); await rejected(r.stub.stage(f.refreshToken)); await r.close();
      r = await runtime(f, { directory });
      if (cause === 'missing-row') {
        await rejected(r.stub.status()); await rejected(r.stub.stage(f.refreshToken));
        assert.deepEqual(await r.storage.exec('SELECT * FROM registry_bootstrap_v1'), []);
      } else {
        receipt(await r.stub.status(), cause === 'disabled' ? 'staged' : 'isolated');
        if (cause === 'disabled') assert.deepEqual(await r.row(), staged);
        await rejected(r.stub.attempt()); await rejected(r.stub.stage(f.refreshToken));
      }
    } finally { await r.close(); }
  }
  assert.equal(counters().synthetic_refresh_calls, before);
});

test('RB14 fixture transport requires complete bounded EOF and original HTTP success; valid prefixes, overflow, stalled EOF, redirects and errors remain pending', async () => {
  for (const mode of ['trailing', 'overflow', 'stalled-eof', 'redirect', 'non200', 'mime']) {
    const f = await fixture(); f.config.timeoutMs = 250; let attempts = 0, pending;
    const r = await runtime(f, { handler: async () => {
      attempts++; pending = await r.row();
      if (mode === 'redirect') return rawResponse(null, { status: 302, headers: { location: 'https://must-not-follow.synthetic.invalid/' } });
      if (mode === 'non200') return rawResponse('synthetic-private-error', { status: 503, headers: { 'content-type': 'application/json' } });
      if (mode === 'mime') return rawResponse('{}', { status: 200, headers: { 'content-type': 'text/plain' } });
      const prefix = mode === 'overflow' ? 'x'.repeat(65000) : JSON.stringify(tokenResponse(f, await f.token())); let timer;
      return rawResponse(new ReadableStream({
        start(controller) {
          controller.enqueue(new TextEncoder().encode(prefix));
          timer = setTimeout(() => { try {
            if (mode !== 'stalled-eof') controller.enqueue(new TextEncoder().encode(mode === 'overflow' ? 'x'.repeat(1000) : 'x'));
            controller.close();
          } catch {} }, mode === 'stalled-eof' ? 600 : 20);
        }, cancel() { clearTimeout(timer); },
      }), { status: 200, headers: { 'content-type': 'application/json' } });
    } });
    try {
      await r.stub.stage(f.refreshToken); const start = performance.now(); await rejected(r.stub.attempt());
      if (mode === 'stalled-eof') assert(performance.now() - start >= 150, 'COMPLETED_FROM_PREFIX_BEFORE_EOF');
      assert.deepEqual(await r.row(), pending); await r.assertInitial(); await rejected(r.stub.attempt()); assert.equal(attempts, 1);
    } finally { await r.close(); }
  }
});

test('RB15 an isolation ACK loss is not settled by a later in-memory read: an explicit repeated local isolation must reconfirm sync without reopening anything', async () => {
  const f = await fixture(), before = counters().synthetic_refresh_calls;
  let r = await runtime(f, { syncAckLoss: 'isolated' }); const directory = r.directory;
  try {
    await r.stub.stage(f.refreshToken); await rejected(r.stub.isolateLocally());
    const isolated = await r.row(); assert.equal(isolated.phase, 'isolated');
    const confirmations = async () => (await r.stub.syncTrace()).filter(x => x.phase === 'isolated').length;
    assert.equal(await confirmations(), 1);
    await rejected(r.stub.attempt()); await rejected(r.stub.stage(f.refreshToken));
    receipt(await r.stub.isolateLocally(), 'isolated');
    assert.equal(await confirmations(), 2, 'ISOLATION_UNKNOWN_ACK_REPORTED_SETTLED_WITHOUT_RECONFIRMING_SYNC');
    assert.deepEqual(await r.row(), isolated); await r.assertInitial();
    await r.close(); r = await runtime(f, { directory }); receipt(await r.stub.status(), 'isolated');
    assert.deepEqual(await r.row(), isolated); await rejected(r.stub.attempt()); await rejected(r.stub.stage(f.refreshToken));
  } finally { await r.close(); }
  assert.equal(counters().synthetic_refresh_calls, before);
});
