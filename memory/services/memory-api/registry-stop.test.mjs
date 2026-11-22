/** LOCAL actual PG receipts/settlement observation ONLY. No real control identity, target-currentness proof or release. */
import { test as nodeTest, before, beforeEach, afterEach, after } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { randomUUID } from 'node:crypto';
import { setTimeout as delay } from 'node:timers/promises';
import { createLocalRegistryStopObserver } from './registry-stop-observer.mjs';
import { startLocalStopFixture, scope, PROFILE, STOP, OBSERVE, extensionSql, machine, issuer, F } from './registry-stop-fixtures.mjs';
import { subjects, S } from './sql-fixtures.mjs';
import { request, search } from '../../contracts/identity/read-api-fixtures.mjs';
import { validateExchange } from '../../contracts/memory-api/validate.mjs';

assert.equal(process.env.PI1_REGISTRY_STOP_TEST, 'fresh-registry-stop-only-v1', 'USE_REGISTRY_STOP_RUNNER');
assert.equal(process.env.HOME, os.tmpdir());
const owned = os.tmpdir(), markerPath = path.join(owned, 'owned-by-registry-stop-runner');
assert.match(path.basename(owned), /^memory-rgc-[A-Za-z0-9]+$/);
const stat = fs.lstatSync(owned), marker = fs.lstatSync(markerPath);
assert(stat.isDirectory() && stat.uid === process.getuid() && (stat.mode & 0o777) === 0o700);
assert(marker.isFile() && marker.uid === process.getuid() && (marker.mode & 0o777) === 0o600);
assert.match(fs.readFileSync(markerPath, 'utf8'), /^[0-9a-f]{48}$/);
const test = (name, fn) => nodeTest(name, { timeout: 15000 }, fn);
const settled = promise => promise.then(value => ({ value }), error => ({ error }));
const latch = () => { let resolve; const promise = new Promise(r => { resolve = r; }); return { promise, resolve }; };
const sqlError = (code, message) => error => error.code === code && (!message || error.message === message);
let f;
const flags = out => {
  assert(Object.isFrozen(out));
  for (const name of ['registryStopConfirmed', 'authorizationGranted', 'credentialsPublished', 'hostedAdmission']) assert.equal(out[name], false);
  assert.deepEqual(Object.keys(out), ['outcome', 'localExactCommitObserved', 'localCurrentRowMatches',
    'registryStopConfirmed', 'authorizationGranted', 'credentialsPublished', 'hostedAdmission']);
  return out;
};
const outcome = (out, status, exact = false, matches = false) => {
  flags(out); assert.equal(out.outcome, status); assert.equal(out.localExactCommitObserved, exact); assert.equal(out.localCurrentRowMatches, matches);
};
async function rejectedStop(expected, code, message, target) {
  const c = await f.connection(STOP);
  try {
    await c.query('BEGIN ISOLATION LEVEL READ COMMITTED');
    await assert.rejects(f.apply(c, expected, target), sqlError(code, message));
    assert.equal((await c.query('ROLLBACK')).command, 'ROLLBACK');
  } finally { await c.end(); }
}
async function gatewayRead(c, g, input = request()) {
  const now = Math.floor(Date.now() / 1000);
  const claims = { iss: issuer, sub: machine.subject, session_id: machine.session, aud: 'authenticated',
    role: 'pi1_memory_rpc_gateway_v1', iat: now - 2, exp: now + 240, is_anonymous: false,
    pi1_registry_gateway: { profile: PROFILE, authority: 'project_registry', generation: g.generation, credential_epoch: g.credential_epoch } };
  await c.query('BEGIN ISOLATION LEVEL READ COMMITTED'); await c.query('SET LOCAL ROLE pi1_memory_rpc_gateway_v1');
  await c.query("SELECT set_config('request.method','POST',true),set_config('request.jwt.claims',$1,true)", [JSON.stringify(claims)]);
  const identity = { issuer, subject: subjects.a, session_id: S.sessionA, issued_at: now - 2, expires_at: now + 240 };
  const out = await c.query('SELECT pi1_rgw_rpc_v1.read_dispatch($1,$2::jsonb,$3::jsonb)::text AS body',
    [PROFILE, JSON.stringify(identity), JSON.stringify(input)]);
  return JSON.parse(out.rows[0].body);
}
before(async () => {
  f = await startLocalStopFixture();
  console.log('REGISTRY_STOP_LOCAL_META ' + JSON.stringify({ ...scope, engine: f.db.cluster.engine, ...f.db.cluster.settings,
    source: 'new owned local primary / synthetic control callers', install_enrolled_nothing: true }));
});
beforeEach(async () => { await f.activate(); });
afterEach(async () => { assert.equal(f.openConnections(), 0, 'RGC_OWNED_CONNECTION_LEAK'); });
after(async () => {
  if (f) console.log('REGISTRY_STOP_LOCAL_CLEAN ' + JSON.stringify({ ...scope, ...await f.close() }));
});

test('RS01 default closed and strict exact expectations reject before any connector call or getter', async () => {
  let connects = 0, getters = 0;
  const connect = () => { connects++; throw new Error('DO_NOT_CONNECT'); };
  for (const config of [undefined, null, { enabled: false }, { enabled: 1 }]) assert.equal(createLocalRegistryStopObserver(config, connect), null);
  const configGetter = Object.defineProperty({}, 'enabled', { get() { getters++; return true; } });
  for (const config of [configGetter, { enabled: true }, { enabled: true, targetId: f.targetId, timeoutMs: 49 },
    { enabled: true, targetId: f.targetId, timeoutMs: 3001 }, { enabled: true, targetId: f.targetId, extra: true }]) {
    assert.throws(() => createLocalRegistryStopObserver(config, connect), /REGISTRY_STOP_OBSERVER_UNAVAILABLE/);
  }
  const component = createLocalRegistryStopObserver({ enabled: true, targetId: f.targetId }, connect), good = await f.expectation();
  const getter = Object.defineProperty({ ...good }, 'beforeImage', { get() { getters++; return good.beforeImage; } });
  const hidden = Object.defineProperty({ ...good }, 'hidden', { value: true });
  for (const input of [null, [], getter, hidden, { ...good, [Symbol('x')]: true }, Object.assign(Object.create({}), good),
    { ...good, operationId: '00000000-0000-4000-8000-00000000000A' }, { ...good, operationId: '' },
    { ...good, beforeImage: { ...good.beforeImage, extra: 1 } },
    { ...good, afterImage: { ...good.afterImage, credential_epoch: good.afterImage.credential_epoch + 1 } },
    { ...good, beforeImage: { ...good.beforeImage, max_token_seconds: 301 } }]) outcome(await component.observe(input), 'INVALID_EXPECTATION');
  assert.equal(connects, 0); assert.equal(getters, 0);
});

test('RS02 actual LOCAL ACLs, fixed definer context and FORCE RLS separate stop, observe, gateway and table owners', async () => {
  for (const who of ['pi1_rgc_writer_v1', 'pi1_rgc_reader_v1']) {
    assert.deepEqual((await f.a.query('SELECT rolcanlogin,rolsuper,rolbypassrls,rolcreaterole,rolcreatedb FROM pg_roles WHERE rolname=$1', [who])).rows[0],
      { rolcanlogin: false, rolsuper: false, rolbypassrls: false, rolcreaterole: false, rolcreatedb: false });
  }
  for (const table of ['pi1_rgc_control_v1.target', 'pi1_rgc_control_v1.receipts']) assert.deepEqual((await f.a.query(
    'SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE oid=$1::regclass', [table])).rows[0], { relrowsecurity: true, relforcerowsecurity: true });
  for (const who of [STOP, OBSERVE, 'pi1_memory_rpc_gateway_v1', 'authenticated', 'anon', 'service_role', 'supabase_auth_admin']) {
    for (const table of ['pi1_rgc_control_v1.target', 'pi1_rgc_control_v1.receipts', 'pi1_rgw_control_v1.gateway']) {
      for (const privilege of ['SELECT', 'INSERT', 'UPDATE', 'DELETE', 'TRUNCATE']) assert.equal((await f.a.query(
        'SELECT has_table_privilege($1,$2,$3) AS yes', [who, table, privilege])).rows[0].yes, false);
    }
    for (const privateRole of ['pi1_rgc_writer_v1', 'pi1_rgc_reader_v1']) assert.equal((await f.a.query(
      'SELECT pg_has_role($1,$2,\'MEMBER\') AS yes', [who, privateRole])).rows[0].yes, false);
  }
  const stopSignature = 'pi1_rgc_private_v1.stop_gateway(uuid,uuid,jsonb)', observeSignature = 'pi1_rgc_private_v1.observe_stop(uuid,uuid,jsonb,jsonb)';
  for (const [who, canStop, canRead] of [[STOP, true, false], [OBSERVE, false, true], ['pi1_memory_rpc_gateway_v1', false, false],
    ['authenticated', false, false], ['anon', false, false], ['service_role', false, false], ['supabase_auth_admin', false, false]]) {
    assert.equal((await f.a.query('SELECT has_function_privilege($1,$2,\'EXECUTE\') AS yes', [who, stopSignature])).rows[0].yes, canStop);
    assert.equal((await f.a.query('SELECT has_function_privilege($1,$2,\'EXECUTE\') AS yes', [who, observeSignature])).rows[0].yes, canRead);
  }
  const functions = (await f.a.query(`SELECT prosecdef,proconfig FROM pg_proc WHERE oid IN ($1::regprocedure,$2::regprocedure)`, [stopSignature, observeSignature])).rows;
  for (const fn of functions) { assert.equal(fn.prosecdef, true); assert.deepEqual(fn.proconfig, ['search_path=pg_catalog', 'TimeZone=UTC']); }
  assert.equal((await f.a.query(`SELECT count(*)::int AS n FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
    CROSS JOIN LATERAL aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) x
    WHERE n.nspname='pi1_rgc_private_v1' AND x.grantee=0 AND x.privilege_type='EXECUTE'`)).rows[0].n, 0);
  const c = await f.connection(OBSERVE), expected = await f.expectation();
  try {
    await assert.rejects(c.query('SELECT * FROM pi1_rgc_control_v1.receipts'), sqlError('42501'));
    await assert.rejects(f.apply(c, expected), sqlError('42501'));
    await c.query('BEGIN READ WRITE');
    await assert.rejects(c.query('SELECT pi1_rgc_private_v1.observe_stop($1,$2,$3,$4)',
      [f.targetId, expected.operationId, expected.beforeImage, expected.afterImage]), sqlError('42501', 'RGC_OBSERVER_CALLER_REQUIRED'));
    await c.query('ROLLBACK');
  } finally { await c.end(); }
  for (const mark of ['not-approved', 'fresh-registry-stop-only-v1']) {
    await f.a.query('BEGIN');
    try { await f.a.query("SELECT set_config('pi1.registry_stop_fixture',$1,true)", [mark]);
      await assert.rejects(f.a.query(extensionSql), sqlError('P0001', 'RGC_FRESH_LOCAL_FIXTURE_REQUIRED'));
    } finally { await f.a.query('ROLLBACK'); }
  }
});

test('RS03 function return leaves both real changes uncommitted; actual rollback leaves no receipt and observation unresolved', async () => {
  const expected = await f.expectation(), beforeCount = await f.receipts(), attempts = await f.attempts(), c = await f.connection(STOP);
  try {
    await c.query('BEGIN'); const out = JSON.parse((await f.apply(c, expected)).rows[0].body);
    assert.equal(out.disposition, 'STOP_APPLIED_IN_CALLER_TX'); assert.equal(out.authorization_granted, false);
    assert.deepEqual(await f.registration(), expected.beforeImage); assert.equal(await f.receipts(), beforeCount);
    assert.equal((await c.query('ROLLBACK')).command, 'ROLLBACK');
  } finally { await c.end(); }
  assert.deepEqual(await f.registration(), expected.beforeImage); assert.equal(await f.receipts(), beforeCount);
  assert.deepEqual(await f.attempts(), { gateway_updates: attempts.gateway_updates + 1, receipt_inserts: attempts.receipt_inserts + 1 });
  const afterRollback = await f.attempts(); outcome(await f.observer().component.observe(expected), 'UNRESOLVED');
  assert.deepEqual(await f.attempts(), afterRollback);
});

test('RS04 actual stop COMMIT publishes the exact immutable receipt; repeated observation is read-only and writing same op is rejected', async () => {
  const expected = await f.expectation(), count = await f.receipts(); await f.committedStop(expected);
  assert.deepEqual(await f.registration(), expected.afterImage); assert.equal(await f.receipts(), count + 1);
  const row = (await f.a.query('SELECT before_image::text,after_image::text,operation_xid::text FROM pi1_rgc_control_v1.receipts WHERE operation_id=$1', [expected.operationId])).rows[0];
  assert.deepEqual(JSON.parse(row.before_image), expected.beforeImage); assert.deepEqual(JSON.parse(row.after_image), expected.afterImage); assert.match(row.operation_xid, /^[1-9][0-9]*$/);
  const attempts = await f.attempts(), { component, traces } = f.observer();
  for (let i = 0; i < 2; i++) outcome(await component.observe(expected), 'EXACT_COMMITTED_CURRENT_MATCH', true, true);
  assert.equal(traces.length, 2);
  for (const trace of traces) { assert.deepEqual(trace.steps, ['BEGIN ISOLATION LEVEL READ COMMITTED READ ONLY',
    "SET LOCAL lock_timeout='500ms'", "SET LOCAL statement_timeout='1000ms'", 'OBSERVE', 'COMMIT']); assert.equal(trace.endCalls, 1); }
  await rejectedStop(expected, '23505', 'RGC_OPERATION_ALREADY_RECORDED');
  for (const table of ['receipts', 'target']) {
    for (const action of ['UPDATE pi1_rgc_control_v1.' + table + ' SET profile=profile', 'DELETE FROM pi1_rgc_control_v1.' + table]) {
      await assert.rejects(f.a.query(action), sqlError('42501', 'RGC_HISTORY_REWRITE_FORBIDDEN'));
    }
  }
  // PG rejects a referenced target's solo TRUNCATE before firing its trigger. Verify that exact guard, THEN the joint trigger path.
  await assert.rejects(f.a.query('TRUNCATE pi1_rgc_control_v1.target'), sqlError('0A000'));
  for (const tables of ['pi1_rgc_control_v1.receipts', 'pi1_rgc_control_v1.target,pi1_rgc_control_v1.receipts']) {
    await assert.rejects(f.a.query('TRUNCATE ' + tables), sqlError('42501', 'RGC_HISTORY_REWRITE_FORBIDDEN'));
  }
  assert.deepEqual(await f.attempts(), attempts); assert.equal(await f.receipts(), count + 1);
});

test('RS05 an identical revoked row with NO original receipt is still UNRESOLVED, never rollback evidence or a stop confirmation', async () => {
  const expected = await f.expectation(), count = await f.receipts();
  await f.a.query("UPDATE pi1_rgw_control_v1.gateway SET enabled=false,state='revoked',credential_epoch=credential_epoch+1");
  assert.deepEqual(await f.registration(), expected.afterImage); const attempts = await f.attempts();
  outcome(await f.observer().component.observe(expected), 'UNRESOLVED');
  assert.equal(await f.receipts(), count); assert.deepEqual(await f.attempts(), attempts);
});

test('RS06 real receipt statement failure rolls back stop; actual aborted COMMIT returns ROLLBACK, not success', async () => {
  const expected = await f.expectation(), count = await f.receipts(), c = await f.connection(STOP);
  await f.a.query(`CREATE FUNCTION pi1_rgc_faults.fail_receipt() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'RGC_SYNTHETIC_RECEIPT_FAILURE'; END $$;
    CREATE TRIGGER rs_fault AFTER INSERT ON pi1_rgc_control_v1.receipts FOR EACH ROW EXECUTE FUNCTION pi1_rgc_faults.fail_receipt();`);
  try {
    await c.query('BEGIN'); await assert.rejects(f.apply(c, expected), sqlError('P0001', 'RGC_SYNTHETIC_RECEIPT_FAILURE'));
    assert.equal((await c.query('COMMIT')).command, 'ROLLBACK');
    assert.deepEqual(await f.registration(), expected.beforeImage); assert.equal(await f.receipts(), count);
  } finally { await c.end(); await f.a.query('DROP TRIGGER rs_fault ON pi1_rgc_control_v1.receipts; DROP FUNCTION pi1_rgc_faults.fail_receipt();'); }
  const attempts = await f.attempts(); outcome(await f.observer().component.observe(expected), 'UNRESOLVED'); assert.deepEqual(await f.attempts(), attempts);
});

test('RS07 actual AFTER gateway/receipt trigger changes are detected by full stored-row rechecks and roll back together', async () => {
  for (const table of ['gateway', 'receipts']) {
    const expected = await f.expectation(), count = await f.receipts();
    await f.a.query(`CREATE FUNCTION pi1_rgc_faults.rewrite_gateway() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$ BEGIN
      IF pg_trigger_depth()=1 THEN UPDATE pi1_rgw_control_v1.gateway SET max_token_seconds=299,credential_epoch=credential_epoch+1; END IF; RETURN NEW; END $$;
      CREATE TRIGGER rs_fault AFTER ${table === 'gateway' ? 'UPDATE' : 'INSERT'} ON ${table === 'gateway' ? 'pi1_rgw_control_v1.gateway' : 'pi1_rgc_control_v1.receipts'}
      FOR EACH ROW EXECUTE FUNCTION pi1_rgc_faults.rewrite_gateway();`);
    try { await rejectedStop(expected, '40001', 'RGC_STOP_POSTCONDITION_FAILED');
      assert.deepEqual(await f.registration(), expected.beforeImage); assert.equal(await f.receipts(), count);
    } finally { await f.a.query('DROP TRIGGER rs_fault ON ' + (table === 'gateway' ? 'pi1_rgw_control_v1.gateway' : 'pi1_rgc_control_v1.receipts') + '; DROP FUNCTION pi1_rgc_faults.rewrite_gateway();'); }
  }
});

test('RS08 concurrent stop operations serialize on the original registry lock; stale loser does zero UPDATE/receipt attempts', async () => {
  const first = await f.expectation(), second = { ...first, operationId: randomUUID() }, count = await f.receipts(), attempts = await f.attempts();
  const a = await f.connection(STOP), b = await f.connection(STOP);
  try {
    await a.query('BEGIN'); await f.apply(a, first); await b.query('BEGIN'); const pending = settled(f.apply(b, second));
    await f.blockedBy(b.processID, a.processID); assert.equal(await f.receipts(), count);
    assert.equal((await a.query('COMMIT')).command, 'COMMIT');
    const loser = await pending; assert(loser.error && sqlError('40001', 'RGC_STOP_PREIMAGE_MISMATCH')(loser.error));
    assert.equal((await b.query('ROLLBACK')).command, 'ROLLBACK');
  } finally { await a.query('ROLLBACK'); await b.query('ROLLBACK'); await a.end(); await b.end(); }
  assert.equal(await f.receipts(), count + 1); assert.deepEqual(await f.attempts(), { gateway_updates: attempts.gateway_updates + 1, receipt_inserts: attempts.receipt_inserts + 1 });
  outcome(await f.observer().component.observe(first), 'EXACT_COMMITTED_CURRENT_MATCH', true, true);
  outcome(await f.observer().component.observe(second), 'UNRESOLVED');
});

test('RS09 new stop respects existing business-read lock through real reader COMMIT; old claims fail after stop COMMIT', async () => {
  const expected = await f.expectation(), c = await f.db.client(), writer = await f.connection(STOP), input = search({ limit: 2 });
  const cursors = async () => (await f.a.query('SELECT count(*)::int AS n FROM pi1_memory_rpc_control_v1.cursors')).rows[0].n;
  try {
    const page = await gatewayRead(c, expected.beforeImage, input); assert.equal(page.status, 'ok'); assert(validateExchange(input, page).valid);
    assert.match(page.data.next_cursor, /^[A-Za-z0-9_-]{43}$/); assert.equal(await cursors(), 0);
    await writer.query('BEGIN'); const stopping = settled(f.apply(writer, expected)); await f.blockedBy(writer.processID, c.processID);
    assert.deepEqual(await f.registration(), expected.beforeImage); assert.equal((await c.query('COMMIT')).command, 'COMMIT'); assert.equal(await cursors(), 1);
    assert(!(await stopping).error); assert.deepEqual(await f.registration(), expected.beforeImage, 'RGC_FUNCTION_RETURN_IS_NOT_STOP_COMMIT');
    assert.equal((await writer.query('COMMIT')).command, 'COMMIT');
    await assert.rejects(gatewayRead(c, expected.beforeImage), sqlError('42501', 'RGW_GATEWAY_REJECTED'));
    assert.equal((await c.query('ROLLBACK')).command, 'ROLLBACK'); assert.equal(await cursors(), 1);
  } finally { await c.query('ROLLBACK'); await writer.query('ROLLBACK'); await c.end(); await writer.end(); }
});

test('RS10 synthetic writer ACK loss AFTER actual successful COMMIT is reconciled by a new read-only observer, without write replay', async () => {
  const expected = await f.expectation(), c = await f.connection(STOP); let commitAttempted = false, ackObserved = false;
  try {
    await c.query('BEGIN'); await f.apply(c, expected); commitAttempted = true;
    await assert.rejects((async () => {
      assert.equal((await c.query('COMMIT')).command, 'COMMIT');
      throw new Error('RGC_SYNTHETIC_COMMIT_ACK_LOST');
    })(), /RGC_SYNTHETIC_COMMIT_ACK_LOST/);
  } finally { await c.end(); }
  assert.equal(commitAttempted, true); assert.equal(ackObserved, false); const attempts = await f.attempts();
  outcome(await f.observer().component.observe(expected), 'EXACT_COMMITTED_CURRENT_MATCH', true, true);
  assert.deepEqual(await f.attempts(), attempts); assert.deepEqual(await f.registration(), expected.afterImage);
});

test('RS11 bounded read-only observation waits behind the exact unresolved writer; timeout never clears, retries or settles that writer', async () => {
  const expected = await f.expectation(), c = await f.connection(STOP), entered = latch(), count = await f.receipts();
  const { component, traces } = f.observer({ beforeQuery(text, parameters, client) { if (text.startsWith('SELECT')) entered.resolve(client.processID); } });
  try {
    await c.query('BEGIN'); await f.apply(c, expected); const attempts = await f.attempts();
    const pending = component.observe(expected), pid = await entered.promise; await f.blockedBy(pid, c.processID);
    outcome(await pending, 'UNAVAILABLE');
    assert.equal(traces.length, 1); assert.equal(traces[0].endCalls, 1); assert(!traces[0].steps.includes('COMMIT'));
    assert.deepEqual(await f.attempts(), attempts); assert.equal(await f.receipts(), count); assert.deepEqual(await f.registration(), expected.beforeImage);
    assert.equal((await f.a.query('SELECT state FROM pg_stat_activity WHERE pid=$1', [c.processID])).rows[0].state, 'idle in transaction');
    const connections = f.observationConnections(); outcome(await component.observe(expected), 'UNAVAILABLE'); assert.equal(f.observationConnections(), connections);
    assert.equal((await c.query('ROLLBACK')).command, 'ROLLBACK');
  } finally { await c.end(); }
  outcome(await f.observer().component.observe(expected), 'UNRESOLVED');
});

test('RS12 actual termination of the owned uncommitted writer rolls back but receipt absence remains unresolved to the observer', async () => {
  const expected = await f.expectation(), c = await f.connection(STOP), count = await f.receipts();
  try {
    await c.query('BEGIN'); await f.apply(c, expected); const ended = new Promise(resolve => c.once('end', resolve));
    assert.equal((await f.a.query('SELECT pg_terminate_backend($1) AS yes', [c.processID])).rows[0].yes, true); await ended;
    assert.deepEqual(await f.registration(), expected.beforeImage); assert.equal(await f.receipts(), count);
  } finally { await c.end(); }
  const attempts = await f.attempts(); outcome(await f.observer().component.observe(expected), 'UNRESOLVED'); assert.deepEqual(await f.attempts(), attempts);
});

test('RS13 original COMMIT survives a later registration change but is not a current stop; target/op/preimage substitutions never confirm it', async () => {
  const expected = await f.expectation(); await f.committedStop(expected);
  await f.a.query("UPDATE pi1_rgw_control_v1.gateway SET enabled=true,state='active',credential_epoch=credential_epoch+1");
  const attempts = await f.attempts(); outcome(await f.observer().component.observe(expected), 'EXACT_COMMITTED_CURRENT_DIFFERS', true, false);
  const altered = structuredClone(expected); altered.beforeImage.issuer = 'https://other.invalid/auth/v1'; altered.afterImage.issuer = altered.beforeImage.issuer;
  outcome(await f.observer().component.observe(altered), 'UNAVAILABLE');
  outcome(await f.observer().component.observe({ ...expected, operationId: randomUUID() }), 'UNRESOLVED');
  const foreign = createLocalRegistryStopObserver({ enabled: true, targetId: randomUUID() }, () => f.connection(OBSERVE));
  outcome(await foreign.observe(expected), 'UNAVAILABLE');
  await rejectedStop(await f.expectation(), '22023', 'RGC_STOP_TARGET_REQUIRED', randomUUID());
  assert.deepEqual(await f.attempts(), attempts);
  // target_id is an in-DB label, NOT an independent current-primary stamp or rollback/recovery proof.
  assert.equal(flags(await f.observer().component.observe(expected)).hostedAdmission, false);
});

test('RS14 observer rejects malformed exact projections, lost observation ACK and a genuine aborted observation COMMIT', async () => {
  const expected = await f.expectation(); await f.committedStop(expected); const attempts = await f.attempts();
  const variants = [
    out => ({ ...out, rowCount: 0 }), out => ({ ...out, rows: [...out.rows, out.rows[0]] }),
    out => ({ ...out, rows: [{ ...out.rows[0], extra: true }] }),
    out => ({ ...out, rows: [{ body: '{"profile":"x","profile":"x"}' }] }),
    out => ({ ...out, rows: [{ body: ' '.repeat(16385) }] }),
    ...[row => { row.operation_id = randomUUID(); }, row => { row.target_id = randomUUID(); }, row => { row.profile = 'old'; },
      row => { row.operation_xid = '0'; }, row => { row.before_image.session_id = randomUUID(); },
      row => { row.after_image.max_token_seconds = 299; }, row => { row.current_image.credential_epoch++; },
      row => { row.status = 'EXACT_COMMITTED_CURRENT_DIFFERS'; }, row => { row.extra = true; }].map(change => out => {
      const row = JSON.parse(out.rows[0].body); change(row); return { ...out, rows: [{ body: JSON.stringify(row) }] };
    }),
  ];
  for (const change of variants) {
    const { component, traces } = f.observer({ afterQuery: (text, out) => text.startsWith('SELECT') ? change(out) : out });
    outcome(await component.observe(expected), 'UNAVAILABLE'); assert.equal(traces.length, 1); assert(!traces[0].steps.includes('COMMIT'));
  }
  const lost = f.observer({ afterQuery(text, out) { if (text === 'COMMIT') throw new Error('PRIVATE_SYNTHETIC_ACK'); return out; } });
  outcome(await lost.component.observe(expected), 'UNAVAILABLE'); assert(lost.traces[0].steps.includes('COMMIT'));
  let actualCommand;
  const aborted = f.observer({ async beforeQuery(text, parameters, c) {
    if (text === 'COMMIT') await assert.rejects(c.query('SELECT 1/0'), sqlError('22012'));
  }, afterQuery(text, out) { if (text === 'COMMIT') actualCommand = out.command; return out; } });
  outcome(await aborted.component.observe(expected), 'UNAVAILABLE'); assert.equal(actualCommand, 'ROLLBACK');
  assert.deepEqual(await f.attempts(), attempts);
});

test('RS15 synchronous capture, one-flight admission and late connection/result retirement cannot turn timeout into success', async () => {
  const original = await f.expectation(); await f.committedStop(original); const expected = structuredClone(original), release = latch();
  const { component, traces } = f.observer({ beforeConnect: () => release.promise });
  const pending = component.observe(expected); expected.operationId = randomUUID(); expected.beforeImage.issuer = 'https://mutated.invalid'; expected.afterImage.enabled = true;
  outcome(await component.observe(original), 'BUSY'); release.resolve(); outcome(await pending, 'EXACT_COMMITTED_CURRENT_MATCH', true, true); assert.equal(traces.length, 1);
  const attempts = await f.attempts();
  const lateConnect = f.observer({ timeoutMs: 50, beforeConnect: () => delay(150) });
  outcome(await lateConnect.component.observe(original), 'UNAVAILABLE'); const connections = f.observationConnections();
  outcome(await lateConnect.component.observe(original), 'UNAVAILABLE'); assert.equal(f.observationConnections(), connections);
  await delay(170); assert.equal(lateConnect.traces.length, 1); assert.deepEqual(lateConnect.traces[0].steps, []); assert.equal(lateConnect.traces[0].endCalls, 1);
  const lateResult = f.observer({ timeoutMs: 50, afterQuery: async (text, out) => { if (text.startsWith('SELECT')) await delay(150); return out; } });
  outcome(await lateResult.component.observe(original), 'UNAVAILABLE'); await delay(170);
  assert(!lateResult.traces[0].steps.includes('COMMIT')); assert.equal(lateResult.traces[0].endCalls, 1); assert.equal(f.openConnections(), 0);
  assert.deepEqual(await f.attempts(), attempts);
});

test('RS16 deferred mutation after stop function return must abort COMMIT, never retain an exact receipt for a nonfinal intermediate image', async () => {
  // Retain the original aa regression AND run after the original receipt check (zz): the later gateway mutation must queue another check.
  for (const triggerName of ['aa_rs_deferred_rewrite', 'zz_rs_deferred_rewrite']) {
    const expected = await f.expectation(), count = await f.receipts(), c = await f.connection(STOP);
    // Real deferred PG triggers installed only by this trusted fault harness, not ordinary-caller capabilities.
    await f.a.query(`CREATE FUNCTION pi1_rgc_faults.deferred_rewrite() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$ BEGIN
      UPDATE pi1_rgw_control_v1.gateway SET max_token_seconds=299,credential_epoch=credential_epoch+1; RETURN NEW; END $$;
      CREATE CONSTRAINT TRIGGER ${triggerName} AFTER INSERT ON pi1_rgc_control_v1.receipts DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW EXECUTE FUNCTION pi1_rgc_faults.deferred_rewrite();`);
    let end;
    try {
      await c.query('BEGIN'); await f.apply(c, expected); assert.deepEqual(await f.registration(), expected.beforeImage);
      end = await settled(c.query('COMMIT'));
    } finally {
      await c.query('ROLLBACK'); await c.end();
      await f.a.query('DROP TRIGGER ' + triggerName + ' ON pi1_rgc_control_v1.receipts; DROP FUNCTION pi1_rgc_faults.deferred_rewrite();');
    }
    assert(end.error && sqlError('40001', 'RGC_STOP_COMMIT_POSTCONDITION_FAILED')(end.error),
      'RGC_INTERMEDIATE_STOP_IMAGE_COMMITTED_WITH_EXACT_RECEIPT');
    assert.deepEqual(await f.registration(), expected.beforeImage); assert.equal(await f.receipts(), count);
    outcome(await f.observer().component.observe(expected), 'UNRESOLVED');
  }
});

test('RS17 exact SQL/Node safe-integer boundary permits last reserved stop, then refuses exhausted epoch without UPDATE or new receipt', async () => {
  await f.a.query('UPDATE pi1_rgw_control_v1.gateway SET credential_epoch=9007199254740990');
  const expected = await f.expectation(); assert.equal(expected.afterImage.credential_epoch, Number.MAX_SAFE_INTEGER);
  await f.committedStop(expected); outcome(await f.observer().component.observe(expected), 'EXACT_COMMITTED_CURRENT_MATCH', true, true);
  // Reopening at the final epoch is already forbidden by the unchanged monotone epoch guard.
  await assert.rejects(f.a.query("UPDATE pi1_rgw_control_v1.gateway SET enabled=true,state='active'"), sqlError('22023', 'RGW_REGISTRY_EPOCH_ADVANCE_REQUIRED'));
  const count = await f.receipts(), attempts = await f.attempts(), exhausted = await f.expectation();
  await rejectedStop(exhausted, '40001', 'RGC_STOP_PREIMAGE_MISMATCH'); // Already revoked stays closed; never a new operation.
  const connections = f.observationConnections(); outcome(await f.observer().component.observe(exhausted), 'INVALID_EXPECTATION');
  assert.equal(f.observationConnections(), connections); assert.equal(await f.receipts(), count); assert.deepEqual(await f.attempts(), attempts);
});
