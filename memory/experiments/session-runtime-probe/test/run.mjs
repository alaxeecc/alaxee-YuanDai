import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import pg from 'pg';
import { fileURLToPath } from 'node:url';
import { spawn } from 'node:child_process';
import { Miniflare, Log, LogLevel } from 'miniflare';
import { freshCluster } from './cluster.mjs';
import worker from '../src/worker.mjs';
import { b64, randomBytes, importKeys, mac, controlMessage, requireThat as check } from '../src/crypto.mjs';
import { readConfig, connectDatabase } from '../src/database.mjs';
import { COOKIE_NAME, readSyntheticCookie } from '../src/protocol.mjs';
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const source = name => fs.readFileSync(path.join(root, 'sql', name), 'utf8');
const results = [];
const observations = {};
let clustersStarted = 0, clustersStopped = 0, workersDisposed = true;
let nodeChildrenStarted = 0, nodeChildrenStopped = 0, peakNodeChildren = 0;
async function isolatedNodeDispatch(request, env) {
  const input = { url: request.url, method: request.method, headers: [...request.headers],
    body: await request.text(), env };
  const value = await new Promise((resolve,reject) => {
    const child = spawn(process.execPath,[path.join(root,'test/handle-once.mjs')],{
      cwd: root, stdio: ['pipe','pipe','pipe'],
      env: { PATH:'/usr/local/bin:/usr/bin:/bin', HOME:process.env.HOME, TMPDIR:'/tmp',
        LANG:'C.UTF-8', LC_ALL:'C.UTF-8', TZ:'UTC', NODE_DISABLE_COMPILE_CACHE:'1', NODE_OPTIONS:'' },
    });
    nodeChildrenStarted++; peakNodeChildren = Math.max(peakNodeChildren,nodeChildrenStarted-nodeChildrenStopped);
    let output = '', failed = false;
    const timer = setTimeout(() => { failed = true; child.kill('SIGKILL'); },15000);
    child.on('error',() => { failed = true; });
    child.stdin.on('error',() => {});
    child.stderr.resume(); // NEVER expose the private IPC input/driver diagnostics.
    child.stdout.on('data',chunk => {
      if (Buffer.byteLength(output) + chunk.length > 65536) { failed = true; child.kill('SIGKILL'); return; }
      output += chunk.toString('utf8');
    });
    child.once('close',(code,signal) => {
      clearTimeout(timer); nodeChildrenStopped++;
      if (failed || code !== 0 || signal) { reject(new Error('TEST_CHILD_EXECUTION_FAILED')); return; }
      try { const result = JSON.parse(output); check(!result.error && result.connections === 1 && result.providerFetches === 0,'TEST_CHILD_ISOLATION'); resolve(result); }
      catch { reject(new Error('TEST_CHILD_OUTPUT_INVALID')); }
    });
    child.stdin.end(JSON.stringify(input));
  });
  return { response:new Response(value.body,{ status:value.status,headers:value.headers }), connections:value.connections };
}
function safeError(error) {
  const text = String(error?.message ?? '');
  const out = { code: /^(?:TEST|PROBE|PI1_PROBE)_[A-Z0-9_]+$/.test(text) ? text :
    /^[A-Z0-9_]{1,48}$/.test(String(error?.code)) ? String(error.code) : 'TEST_REDACTED_FAILURE' };
  if (/^\d{1,8}$/.test(String(error?.position))) out.sql_position = Number(error.position);
  if (error?.safeDiagnostics) out.diagnostics = error.safeDiagnostics;
  if (error?.cleanupUnconfirmed) out.cleanup_unconfirmed = true;
  return out;
}
async function test(id, name, action) {
  try { await action(); results.push({ id, name, status: 'passed' }); }
  catch (error) { results.push({ id, name, status: 'failed', error: safeError(error) }); throw error; }
}
async function reject(action, expectedCode, message) {
  let failed;
  try { await action(); } catch (e) { failed = e; }
  check(failed && (!expectedCode || failed.code === expectedCode), message);
}
function configFor(cluster) {
  return { origin: 'https://pi1-synthetic.invalid', runTag: crypto.randomUUID(), windowUntil: new Date(Date.now() + 1800000).toISOString(),
    controlKey: b64(randomBytes(32)), lookupKey: b64(randomBytes(32)), encryptionKey: b64(randomBytes(32)), database: cluster.configDatabase };
}
async function prepare(cluster, config, prefix) {
  const { maintenance, admin } = cluster;
  await test(prefix + '01', 'Default PUBLIC TEMP blocks installation without creating roles', async () => {
    const batch = await maintenance.query(source('000_preflight.sql'));
    const gates = batch.find(r => r.rows?.[0]?.gates)?.rows[0].gates;
    check(gates?.public_temp_absent === false && gates.new_names_absent, 'TEST_PREFLIGHT_BLOCKS_PUBLIC_TEMP');
    await reject(() => maintenance.query(source('001_install.sql')), 'P0001', 'TEST_INSTALL_MUST_REFUSE');
    await maintenance.query('ROLLBACK');
    const absent = (await admin.query("SELECT NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname IN ('pi1_probe_owner_v1','pi1_probe_runtime_v1')) AND NOT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname='pi1_session_probe_v1') AS ok")).rows[0].ok;
    check(absent, 'TEST_INSTALL_NO_PARTIAL_ROLE');
  });
  await test(prefix + '02', 'Restricted install, missing/NULL control refusal and transaction-local synchronous commit', async () => {
    // ONLY this run's fresh local database: emulate the gate, never repair target ACLs.
    await admin.query('REVOKE TEMPORARY ON DATABASE probe_fixture FROM PUBLIC');
    const batch = await maintenance.query(source('000_preflight.sql'));
    const gates = batch.find(r => r.rows?.[0]?.gates)?.rows[0].gates;
    check(Object.values(gates).every(v => v === true), 'TEST_FIXTURE_PREFLIGHT');
    await maintenance.query(source('001_install.sql'));
    // Generated ephemeral LOCAL fixture password, no raw password/query output or persistence.
    // Login-before-initialize and an unsafe role default are deliberate LOCAL negative fixtures.
    await admin.query(`ALTER ROLE pi1_probe_runtime_v1 LOGIN PASSWORD '${cluster.passwords.runtime}'`);
    await admin.query("ALTER ROLE pi1_probe_runtime_v1 SET synchronous_commit='off'");
    const raw = await cluster.connect('runtime');
    try {
      await reject(() => raw.query('SELECT pi1_session_probe_v1.claim(NULL::uuid,1)'), 'P0001', 'TEST_NULL_UNINITIALIZED_RUN');
      await maintenance.query('SELECT pi1_session_probe_v1.initialize($1::uuid,$2::timestamptz)', [config.runTag, config.windowUntil]);
      check((await raw.query('SHOW synchronous_commit')).rows[0].synchronous_commit === 'off', 'TEST_UNSAFE_DEFAULT_FIXTURE');
      await raw.query('BEGIN');
      await raw.query('SELECT pi1_session_probe_v1.claim($1::uuid,99)',[config.runTag]);
      check((await raw.query('SHOW synchronous_commit')).rows[0].synchronous_commit === 'on', 'TEST_COMMIT_NOT_FORCED_DURABLE');
      await raw.query('ROLLBACK');
      check((await raw.query('SHOW synchronous_commit')).rows[0].synchronous_commit === 'off', 'TEST_CROSS_TRANSACTION_GUC_DEPENDENCY');
    } finally { await raw.end(); }
    const db = await connectDatabase(config);
    try { check(Object.values(await db.diagnostics()).every(Boolean), 'TEST_RESTRICTED_ROLE'); }
    finally { await db.close(); }
  });
}
async function privilegeNegatives(cluster, config, prefix) {
  await test(prefix + '03', 'Runtime cannot directly read/write/truncate new tables, DDL, SET ROLE or initialize', async () => {
    const client = await cluster.connect('runtime');
    try {
      for (const sql of [
        'SELECT * FROM pi1_session_probe_v1.sessions',
        'UPDATE pi1_session_probe_v1.control SET enabled=true',
        'TRUNCATE pi1_session_probe_v1.sessions',
        'CREATE TABLE pi1_session_probe_v1.not_allowed (x integer)',
        'CREATE SCHEMA pi1_probe_forbidden_schema',
        'CREATE TEMP TABLE pi1_probe_forbidden_temp (x integer)',
        'CREATE ROLE pi1_probe_forbidden_role',
        'SET ROLE pi1_probe_owner_v1',
        "SELECT pi1_session_probe_v1.guard('00000000-0000-4000-8000-000000000000'::uuid,false)",
        "SELECT pi1_session_probe_v1.initialize('00000000-0000-4000-8000-000000000000'::uuid,clock_timestamp())",
      ]) await reject(() => client.query(sql), '42501', 'TEST_FORBIDDEN_SQL_ACCEPTED');
      const noLeaks = (await client.query("SELECT current_user='pi1_probe_runtime_v1' AS ok")).rows[0].ok;
      check(noLeaks, 'TEST_RUNTIME_ROLE_CHANGED');
    } finally { await client.end(); }
  });
  await test(prefix + '04', 'Untrusted CA, unknown run, unsupported SQL and out-of-range slot fail closed', async () => {
    let certificateFailure;
    try { const bad = await connectDatabase({ ...config, database: { ...config.database, ca: cluster.untrustedCA } }); await bad.close(); }
    catch (error) { certificateFailure = error; }
    check(certificateFailure?.connectionClosed && certificateFailure.identityChecks === 0 &&
      ['SELF_SIGNED_CERT_IN_CHAIN','UNABLE_TO_VERIFY_LEAF_SIGNATURE','UNABLE_TO_GET_ISSUER_CERT_LOCALLY','DEPTH_ZERO_SELF_SIGNED_CERT']
        .includes(certificateFailure.safeDiagnostics?.driver_code), 'TEST_UNTRUSTED_CA_ACCEPTED');
    const db = await connectDatabase(config);
    try {
      await reject(() => db.call('claim', [crypto.randomUUID(), 1]), undefined, 'TEST_FOREIGN_RUN');
      await reject(() => db.call('arbitrary_sql', []), undefined, 'TEST_ARBITRARY_QUERY');
      check((await db.call('claim', [config.runTag, 99])).ok === false, 'TEST_CLAIM_STEP_BOUND');
    } finally { await db.close(); }
  });
}
async function signed(config, step, cookie) {
  const keys = await importKeys(config);
  const headers = { 'Content-Type': 'application/json',
    'X-PI1-Probe-MAC': b64(await mac(keys.control, controlMessage(config.runTag, step))) };
  if (cookie) headers.Cookie = cookie;
  return new Request(config.origin + '/__pi1_synthetic_probe/v1', { method: 'POST', headers, body: JSON.stringify({ step }) });
}
function verifyResponsePrivacy(config, text, response, step) {
  for (const secret of [config.controlKey, config.lookupKey, config.encryptionKey, config.database.password, config.runTag]) {
    check(!text.includes(secret), 'TEST_RESPONSE_SECRET_LEAK');
  }
  check(!text.includes('NOT-A-PROVIDER-CREDENTIAL:') && !text.includes('ciphertext') && !text.includes('pending_operation'), 'TEST_RESPONSE_MATERIAL_LEAK');
  check(response.headers.get('Cache-Control') === 'no-store', 'TEST_NO_CACHE');
  const value = JSON.parse(text);
  check(value.currentness_proven === false && value.authorization_granted === false && value.service_allowed === false, 'TEST_FALSE_SECURITY_CLAIM');
  check(!Object.hasOwn(value, 'cookie'), 'TEST_COOKIE_IN_JSON');
  if (value.fatal) {
    const error = new Error('TEST_WORKER_FATAL');
    error.safeDiagnostics = { step, code: value.code, unresolved_call: value.unresolved_call === true, failure: value.failure };
    throw error;
  }
  check(response.status === (step === 15 ? 503 : 200), 'TEST_HTTP_STATUS');
  return value;
}
async function boundaryTests(config, prefix, dispatch, countConnections) {
  await test(prefix + '05', 'Public/wrong-origin/unauthenticated/malformed requests stay blank without a DB connection', async () => {
    const before = countConnections?.();
    const env = { PROBE_ENABLED: 'true', PROBE_CONFIG: JSON.stringify(config) };
    const good = await signed(config, 1);
    const headers = Object.fromEntries(good.headers);
    const requests = [
      new Request(config.origin + '/'),
      new Request(config.origin + '/__pi1_synthetic_probe/v1', { method: 'OPTIONS' }),
      new Request(config.origin + '/__pi1_synthetic_probe/v1', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{"step":1}' }),
      new Request(config.origin + '/__pi1_synthetic_probe/v1', { method: 'POST', headers: { ...headers, 'X-PI1-Probe-MAC': b64(randomBytes(32)) }, body: '{"step":1}' }),
      new Request('https://other.invalid/__pi1_synthetic_probe/v1', { method: 'POST', headers, body: '{"step":1}' }),
      new Request(config.origin + '/__pi1_synthetic_probe/v1?step=1', { method: 'POST', headers, body: '{"step":1}' }),
      new Request(config.origin + '/__pi1_synthetic_probe/v1', { method: 'POST', headers, body: '{"step":1,"sql":"anything"}' }),
      new Request(config.origin + '/__pi1_synthetic_probe/v1', { method: 'POST', headers, body: 'x'.repeat(33) }),
      new Request(config.origin + '/__pi1_synthetic_probe/v1', { method: 'POST', headers, body: '{"step":1' }),
    ];
    for (const request of requests) {
      const response = await dispatch(request, env);
      check(response.status === 503 && await response.text() === 'Intelligence entry is not enabled.' && !response.headers.has('Set-Cookie'), 'TEST_PUBLIC_NOT_DISABLED');
    }
    const response = await dispatch(await signed(config, 1), { ...env, PROBE_ENABLED: 'false' });
    check(await response.text() === 'Intelligence entry is not enabled.', 'TEST_DISABLED_BINDING');
    if (countConnections) {
      const stalled = new Request(config.origin + '/__pi1_synthetic_probe/v1', { method: 'POST', headers,
        body: new ReadableStream({ start() {} }), duplex: 'half' });
      const stopped = await dispatch(stalled, env);
      check(await stopped.text() === 'Intelligence entry is not enabled.', 'TEST_BODY_DEADLINE');
      check(countConnections() === before, 'TEST_UNAUTH_DB_CONNECTION');
    }
  });
  await test(prefix + '06', 'Bad config, repeated keys, expired window and duplicate Cookie parser are rejected', async () => {
    for (const bad of [
      { ...config, database: { ...config.database, user: 'postgres' } },
      { ...config, database: { ...config.database, sslmode: 'require' } },
      { ...config, origin: config.origin + '/path' },
      { ...config, windowUntil: new Date(Date.now() - 1).toISOString() },
      { ...config, windowUntil: new Date(Date.now() + 7200000).toISOString() },
      { ...config, extra: true },
    ]) await reject(async () => readConfig({ PROBE_CONFIG: JSON.stringify(bad) }), undefined, 'TEST_UNTRUSTED_CONFIG');
    await reject(() => importKeys({ ...config, encryptionKey: config.lookupKey }), undefined, 'TEST_KEYS_NOT_SEPARATE');
    const h = b64(randomBytes(32));
    check(readSyntheticCookie(`${COOKIE_NAME}=${h}; ${COOKIE_NAME}=${h}`) === null &&
      readSyntheticCookie(`${COOKIE_NAME}=${h}junk`) === null && readSyntheticCookie(`${COOKIE_NAME}=${h}`) === h, 'TEST_COOKIE_PARSER');
  });
}
async function adversarialState(cluster, config, prefix) {
  await test(prefix + '08', 'PG constraint prevents old-handle revival and operation substitution', async () => {
    const s = (await cluster.admin.query("SELECT pending_operation,retired_lookup,material_cipher FROM pi1_session_probe_v1.sessions WHERE case_key='exchange_loss'")).rows[0];
    const db = await connectDatabase(config);
    try {
      await reject(() => db.call('save', [config.runTag,'exchange_loss',s.pending_operation,s.retired_lookup,s.material_cipher]), undefined, 'TEST_OLD_LOOKUP_REVIVED');
      check((await db.call('publish', [config.runTag,'save_commit_loss',crypto.randomUUID()])).ok === false, 'TEST_OPERATION_SUBSTITUTION');
      check((await db.call('note_exchange', [config.runTag,'exchange_loss',s.pending_operation])).ok === false, 'TEST_EXCHANGE_REPEATED');
      check((await db.call('reserve', [config.runTag,'exchange_loss',s.retired_lookup,0,crypto.randomUUID()])).ok === false, 'TEST_PENDING_RECLAIMED');
    } finally { await db.close(); }
    const remaining = (await cluster.admin.query("SELECT phase='in_flight' AND active_lookup IS NULL AND exchange_markers=1 AS ok FROM pi1_session_probe_v1.sessions WHERE case_key='exchange_loss'")).rows[0].ok;
    check(remaining, 'TEST_UNKNOWN_STATE_MUTATED');
  });
}
async function cleanupTests(cluster, config, prefix) {
  await test(prefix + '09', 'Encrypted rows contain no plaintext/keys; pending is durable after all handlers finish', async () => {
    const rows = (await cluster.admin.query('SELECT phase,version,exchange_markers,material_cipher,active_lookup,candidate_lookup,retired_lookup,pending_operation FROM pi1_session_probe_v1.sessions')).rows;
    check(rows.length === 8 && rows.filter(r => r.pending_operation !== null).length === 4, 'TEST_PENDING_NOT_PRESERVED');
    for (const row of rows) {
      const cipherText = row.material_cipher.toString('utf8');
      for (const value of [config.controlKey, config.lookupKey, config.encryptionKey, 'NOT-A-PROVIDER-CREDENTIAL:', 'pi1-synthetic-only']) check(!cipherText.includes(value), 'TEST_PLAINTEXT_IN_DB');
      if (row.retired_lookup && row.active_lookup) check(!row.retired_lookup.equals(row.active_lookup), 'TEST_RETIRED_ACTIVE');
      if (row.retired_lookup && row.candidate_lookup) check(!row.retired_lookup.equals(row.candidate_lookup), 'TEST_RETIRED_CANDIDATE');
    }
    const ledger = (await cluster.admin.query("SELECT (SELECT calls FROM pi1_session_probe_v1.control) AS calls, count(*) FILTER (WHERE state='done')::integer AS done, count(*) FILTER (WHERE state='reserved_tls_negative')::integer AS reserved, count(*) FILTER (WHERE state='started')::integer AS opened FROM pi1_session_probe_v1.calls")).rows[0];
    check(ledger.calls === 20 && ledger.done === 19 && ledger.reserved === 1 && ledger.opened === 0, 'TEST_CALL_LEDGER');
  });
  await test(prefix + '10', 'RLS still hides new synthetic rows if table SELECT is accidentally granted', async () => {
    await cluster.admin.query('GRANT SELECT ON pi1_session_probe_v1.sessions TO pi1_probe_runtime_v1');
    const client = await cluster.connect('runtime');
    try { check((await client.query('SELECT count(*)::integer AS n FROM pi1_session_probe_v1.sessions')).rows[0].n === 0, 'TEST_RLS_LEAK'); }
    finally { await client.end(); await cluster.admin.query('REVOKE SELECT ON pi1_session_probe_v1.sessions FROM pi1_probe_runtime_v1'); }
  });
  await test(prefix + '11', 'Disabled/expired control refuses further operations without clearing pending', async () => {
    const db = await connectDatabase(config);
    try { await reject(() => db.call('claim', [config.runTag,1]), undefined, 'TEST_DISABLED_REOPENED'); }
    finally { await db.close(); }
    // This is an irreversible advance AFTER all requests; never extend a window or restore a snapshot.
    await cluster.admin.query("UPDATE pi1_session_probe_v1.control SET window_until=clock_timestamp()-interval '1 hour'");
    check((await cluster.admin.query('SELECT count(*)::integer AS n FROM pi1_session_probe_v1.sessions WHERE pending_operation IS NOT NULL')).rows[0].n === 4, 'TEST_TIMEOUT_CLEARED_PENDING');
  });
  await test(prefix + '12', 'Revocation barrier retains pending and exact cleanup refuses absent external proof', async () => {
    const batch = await cluster.maintenance.query(source('090_disable_runtime.sql'));
    const summary = batch.find(r => r.rows?.[0]?.bounded_cleanup_state)?.rows[0].bounded_cleanup_state;
    check(summary?.disabled && summary.open_calls === 0 && summary.unresolved_sessions_preserved === 4, 'TEST_REVOKE_STATE');
    await reject(() => cluster.connect('runtime'), '28000', 'TEST_REVOKED_RUNTIME_LOGIN');
    await reject(() => cluster.maintenance.query(source('091_drop_exact.sql')), 'P0001', 'TEST_CLEANUP_WITHOUT_PROOF');
    await cluster.maintenance.query('ROLLBACK');
    check((await cluster.admin.query('SELECT count(*)::integer AS n FROM pi1_session_probe_v1.sessions')).rows[0].n === 8, 'TEST_PREMATURE_DROP');
  });
  await test(prefix + '13', 'After proven local worker/request disposal, exact RESTRICT cleanup removes only new objects', async () => {
    // All Node promises / every owned Miniflare process were awaited/disposed by recipe.
    // This is a LOCAL fixture lifecycle proof, NOT proof about a deployed Cloudflare Worker.
    await cluster.maintenance.query("SET pi1_probe.worker_quiescent='externally-proven'");
    await cluster.maintenance.query(source('091_drop_exact.sql'));
    const state = (await cluster.admin.query("SELECT NOT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname='pi1_session_probe_v1') AND NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname IN ('pi1_probe_owner_v1','pi1_probe_runtime_v1')) AS removed, EXISTS (SELECT 1 FROM pg_roles WHERE rolname='probe_fixture_maintenance' AND NOT rolsuper AND NOT rolbypassrls) AS maintenance_unchanged")).rows[0];
    check(state.removed && state.maintenance_unchanged, 'TEST_EXACT_CLEANUP');
  });
}
async function recipe(config, prefix, dispatch, extraAfter18, countConnections) {
  await test(prefix + '07', '20-call fixed recipe, independent requests, race and all classified loss boundaries', async () => {
    const env = { PROBE_ENABLED: 'true', PROBE_CONFIG: JSON.stringify(config) };
    let requests = 0, cookie;
    const rows = [];
    const observation = { protected_local_calls_attempted: 0, recipe_completed: false, rows,
      actual_transaction_pool_proven: false, actual_cloudflare_free_cpu_proven: false };
    observations[prefix === 'N' ? 'node_recipe' : 'workerd_recipe'] = observation;
    async function send(step) {
      const request = await signed(config, step, step === 4 ? cookie : undefined);
      const before = countConnections?.();
      requests++; observation.protected_local_calls_attempted = requests; observation.last_step_attempted = step;
      const response = await dispatch(request, env);
      const after = countConnections?.();
      const text = await response.text();
      const value = verifyResponsePrivacy(config, text, response, step);
      if (countConnections && ![5,6].includes(step)) check(after - before === 1, 'TEST_NOT_ONE_CONNECTION');
      if (step === 3) {
        const header = response.headers.get('Set-Cookie');
        check(header && /^__Host-PI1SyntheticProbe=[A-Za-z0-9_-]{43}; Path=\/; Secure; HttpOnly; SameSite=Strict$/.test(header), 'TEST_COOKIE_ATTRIBUTES');
        cookie = header.split(';')[0];
      }
      if ([8,10,11,13,15,17].includes(step)) check(value.status === 'unknown' && value.injected && !response.headers.has('Set-Cookie'), 'TEST_UNKNOWN_PUBLISHED_COOKIE');
      if (step === 19) check(value.tls_hostname_rejected && value.sql_sent === false, 'TEST_TLS_NEGATIVE');
      if (step === 20) check(value.disabled && value.calls_accounted === 20 && value.pending_preserved === 4 && value.open_calls === 0, 'TEST_FINAL_DISABLED');
      rows.push({ step, status: value.status ?? (step === 19 ? 'expected_tls_rejection' : 'checked'),
        injected: value.injected === true, cookie_published: response.headers.has('Set-Cookie') });
      return value;
    }
    for (const n of [1,2,3,4]) await send(n);
    const beforePair = countConnections?.();
    const settledPair = await Promise.allSettled([send(5),send(6)]);
    const failed = settledPair.find(r => r.status === 'rejected');
    if (failed) throw failed.reason;
    const pair = settledPair.map(r => r.value);
    check(pair.filter(r => r.status === 'published').length === 1 && pair.filter(r => r.status === 'closed').length === 1, 'TEST_RACE_DUPLICATE_EXCHANGE');
    if (countConnections) check(countConnections() - beforePair === 2, 'TEST_PAIR_CONNECTIONS');
    for (let n=7; n<=18; n++) await send(n);
    if (extraAfter18) await extraAfter18();
    await send(19); await send(20);
    check(requests === 20, 'TEST_RECIPE_CALL_COUNT');
    if (prefix === 'N') check(nodeChildrenStarted === 20 && nodeChildrenStopped === 20 && peakNodeChildren >= 2, 'TEST_CROSS_PROCESS_REQUESTS');
    Object.assign(observation, { recipe_completed: true, request_isolation: prefix === 'N' ? 'fresh_node_process' : 'fresh_workerd_instance', protected_local_calls: requests,
      concurrent_calls: 2, pending_preserved: 4, rows: rows.sort((a,b) => a.step-b.step) });
  });
}
async function suite(kind) {
  let cluster;
  const prefix = kind === 'node' ? 'N' : 'W';
  const originalFetch = globalThis.fetch;
  const originalConnect = pg.Client.prototype.connect;
  let connects = 0, forbiddenFetches = 0;
  const activeMiniflares = new Set();
  try {
    cluster = await freshCluster(); clustersStarted++;
    const config = configFor(cluster);
    await prepare(cluster, config, prefix);
    await privilegeNegatives(cluster, config, prefix);
    let dispatch, recipeDispatch;
    if (kind === 'node') {
      globalThis.fetch = async () => { forbiddenFetches++; throw new Error('TEST_NO_PROVIDER_FETCH_ALLOWED'); };
      pg.Client.prototype.connect = function (...args) { if (this.user === 'pi1_probe_runtime_v1') connects++; return originalConnect.apply(this, args); };
      dispatch = (request, env) => worker.fetch(request, env);
      recipeDispatch = async (request, env) => {
        const child = await isolatedNodeDispatch(request,env); connects += child.connections;
        return child.response;
      };
    } else {
      dispatch = async (request, env) => {
        const mf = new Miniflare({ modules: true, scriptPath: path.join(root,'bundle/worker.mjs'),
          compatibilityDate: '2026-07-30', compatibilityFlags: ['nodejs_compat','nodejs_compat_do_not_populate_process_env'],
          bindings: env, log: new Log(LogLevel.NONE) });
        activeMiniflares.add(mf);
        try {
          const remote = await mf.dispatchFetch(request.url, { method: request.method, headers: request.headers,
            body: request.body ? await request.arrayBuffer() : undefined, redirect: 'error' });
          // A response body still belongs to its workerd process until drained.
          const bytes = await remote.arrayBuffer();
          return new Response(bytes, { status: remote.status, headers: remote.headers });
        } finally { await mf.dispose(); activeMiniflares.delete(mf); }
      };
    }
    await boundaryTests(config, prefix, dispatch, kind === 'node' ? () => connects : undefined);
    await recipe(config, prefix, recipeDispatch ?? dispatch, () => adversarialState(cluster,config,prefix), kind === 'node' ? () => connects : undefined);
    check(activeMiniflares.size === 0 && forbiddenFetches === 0, 'TEST_PROCESS_OR_PROVIDER_LEAK');
    await cleanupTests(cluster, config, prefix);
  } finally {
    globalThis.fetch = originalFetch; pg.Client.prototype.connect = originalConnect;
    for (const mf of activeMiniflares) {
      try { await mf.dispose(); activeMiniflares.delete(mf); } catch { workersDisposed = false; }
    }
    if (cluster) { await cluster.stop(); clustersStopped++; }
  }
}
async function unknownAdmission() {
  await test('N14', 'Lost admission COMMIT ACK retains an open call, sends no exchange and blocks exact drop', async () => {
    let cluster;
    const original = pg.Client.prototype.query;
    try {
      cluster = await freshCluster(); clustersStarted++;
      const config = configFor(cluster);
      await cluster.admin.query('REVOKE TEMPORARY ON DATABASE probe_fixture FROM PUBLIC');
      await cluster.maintenance.query(source('001_install.sql'));
      await cluster.maintenance.query('SELECT pi1_session_probe_v1.initialize($1::uuid,$2::timestamptz)', [config.runTag,config.windowUntil]);
      await cluster.admin.query(`ALTER ROLE pi1_probe_runtime_v1 LOGIN PASSWORD '${cluster.passwords.runtime}'`);
      let isAdmission = false, hidden = false;
      const submitted = [];
      pg.Client.prototype.query = async function (...args) {
        if (this.user !== 'pi1_probe_runtime_v1') return original.apply(this,args);
        const sql = typeof args[0] === 'string' ? args[0] : args[0].text;
        submitted.push(sql); // SQL constants only, never values/passwords.
        if (sql.includes('pi1_session_probe_v1.claim(')) isAdmission = true;
        const result = await original.apply(this,args);
        if (sql === 'COMMIT' && isAdmission && !hidden) {
          hidden = true;
          const error = new Error('TEST_INJECTED_TRANSPORT_LOSS'); error.code = 'ECONNRESET'; throw error;
        }
        return result;
      };
      const response = await worker.fetch(await signed(config,1), { PROBE_ENABLED:'true', PROBE_CONFIG:JSON.stringify(config) });
      pg.Client.prototype.query = original;
      const value = await response.json();
      check(response.status === 503 && value.fatal && value.unresolved_call && !response.headers.has('Set-Cookie'), 'TEST_UNKNOWN_ADMISSION_FORGOTTEN');
      check(hidden && !submitted.some(s => /note_exchange|seed\(|complete\(/.test(s)), 'TEST_ADMISSION_RETRIED_OR_COMPLETED');
      const state = (await cluster.admin.query("SELECT (SELECT count(*) FROM pi1_session_probe_v1.sessions)::integer AS sessions,(SELECT count(*) FROM pi1_session_probe_v1.calls WHERE state='started')::integer AS opened")).rows[0];
      check(state.sessions === 0 && state.opened === 1, 'TEST_ADMISSION_NOT_DURABLE');
      const batch = await cluster.maintenance.query(source('090_disable_runtime.sql'));
      check(batch.find(r => r.rows?.[0]?.bounded_cleanup_state)?.rows[0].bounded_cleanup_state.open_calls === 1, 'TEST_REVOCATION_CLEARED_OPEN_CALL');
      await cluster.maintenance.query("SET pi1_probe.worker_quiescent='externally-proven'");
      await reject(() => cluster.maintenance.query(source('091_drop_exact.sql')), 'P0001', 'TEST_OPEN_CALL_DROPPED');
      await cluster.maintenance.query('ROLLBACK');
      check((await cluster.admin.query("SELECT count(*)::integer AS n FROM pi1_session_probe_v1.calls WHERE state='started'")).rows[0].n === 1, 'TEST_UNKNOWN_CLEARED');
      observations.unknown_admission = { protected_local_calls_attempted: 1, commit_ack_deliberately_hidden: true, no_exchange: true, open_call_retained: true, exact_sql_drop_refused: true };
    } finally {
      pg.Client.prototype.query = original;
      // The ENTIRE throwaway fixture may be removed only after all its actual
      // connections/server have exited; this is NOT application recovery or clearing pending.
      if (cluster) { await cluster.stop(); clustersStopped++; }
    }
  });
}
let failure;
const mode = process.argv[2] ?? '--all';
if (!['--all','--node','--workerd'].includes(mode) || process.argv.length > 3) failure = { code: 'TEST_RUN_MODE' };
if (!failure && mode !== '--workerd') { try { await suite('node'); await unknownAdmission(); } catch (error) { failure = safeError(error); } }
if (!failure && mode !== '--node') { try { await suite('workerd'); } catch (error) { failure = safeError(error); } }
if (!failure && (clustersStarted !== clustersStopped || !workersDisposed || nodeChildrenStarted !== nodeChildrenStopped)) failure = { code: 'TEST_LOCAL_CLEANUP_UNCONFIRMED' };
const planned = [
  ...(mode !== '--workerd' ? Array.from({length:14},(_,i) => 'N'+String(i+1).padStart(2,'0')) : []),
  ...(mode !== '--node' ? Array.from({length:13},(_,i) => 'W'+String(i+1).padStart(2,'0')) : []),
];
const notRun = planned.filter(id => !results.some(r => r.id === id)).map(id => ({ id, status: 'not_run', reason: 'stopped_after_prerequisite_failure' }));
process.stdout.write(JSON.stringify({ mode, results, not_run: notRun, observations, failure: failure ?? null,
  local_clusters_started: clustersStarted, local_clusters_stopped: clustersStarted === clustersStopped && !failure?.cleanup_unconfirmed,
  local_workers_disposed: workersDisposed,
  local_node_processes_started: nodeChildrenStarted, local_node_processes_stopped: nodeChildrenStopped,
  local_node_processes_disposed: nodeChildrenStarted === nodeChildrenStopped, peak_concurrent_node_processes: peakNodeChildren,
  target_cloud_protected_calls: 0,
  currentness_proven: false, authorization_granted: false, service_allowed: false }));
if (failure) process.exitCode = 1;
