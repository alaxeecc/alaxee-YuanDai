/** LOCAL TEST ONLY. Actual workerd/SQLite and fresh owned PG; private synthetic bridge, NOT source authentication. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import net from 'node:net';
import { randomUUID, randomBytes } from 'node:crypto';
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { startSyntheticCluster } from '../../contracts/postgres/cluster.mjs';
import { install as installCore } from '../../contracts/postgres/fixtures.mjs';
import { createLocalRegistryStopObserver } from './registry-stop-observer.mjs';
import { STOP_INTENT_SINGLETON } from './registry-stop-intent.mjs';
assert.equal(process.env.PI1_REGISTRY_STOP_SETTLEMENT_TEST, 'fresh-local-stop-settlement-v1', 'USE_REGISTRY_STOP_SETTLEMENT_RUNNER');
assert.equal(process.argv.length, 2, 'REGISTRY_STOP_SETTLEMENT_TEST_NO_ARGUMENTS');
export const root = process.env.REGISTRY_STOP_SETTLEMENT_ROOT;
const temporary = process.env.TMPDIR;
assert(typeof root === 'string' && typeof temporary === 'string' && path.dirname(root) === temporary
  && /^registry-stop-settlement-state-/.test(path.basename(root)) && /^memory-rgs-/.test(path.basename(temporary)));
for (const [directory, marker] of [[temporary, 'owned-runner'], [root, 'owned-state']]) {
  const s = fs.lstatSync(directory), m = fs.lstatSync(path.join(directory, marker));
  assert(s.isDirectory() && s.uid === process.getuid() && (s.mode & 0o777) === 0o700
    && m.isFile() && m.uid === process.getuid() && (m.mode & 0o777) === 0o600);
  assert.match(fs.readFileSync(path.join(directory, marker), 'utf8'), /^[0-9a-f]{48}$/);
}
assert.equal(fs.readFileSync(path.join(root, 'owned-state'), 'utf8'), fs.readFileSync(path.join(temporary, 'owned-runner'), 'utf8'));
let denials = 0, unexpected = 0, sends = 0, sqlCalls = 0, stopCommits = 0, stopRollbacks = 0, stopAckLosses = 0,
  observationCalls = 0, observationConnections = 0, observationCommits = 0, observationAckLosses = 0, starts = 0, built = false;
const open = new Set(), connections = new Set(), connect = net.Socket.prototype.connect;
net.Socket.prototype.connect = function (...args) {
  const o = Array.isArray(args[0]) ? args[0][0] : args[0], socket = typeof o === 'string' ? o : o?.path;
  const host = typeof o === 'number' ? (typeof args[1] === 'string' ? args[1] : 'localhost') : o?.host ?? o?.hostname ?? 'localhost';
  if (socket ? !path.resolve(socket).startsWith(temporary + path.sep) : !['127.0.0.1', '::1', 'localhost'].includes(host)) {
    denials++; throw new Error('REGISTRY_STOP_SETTLEMENT_EXTERNAL_NETWORK_FORBIDDEN');
  }
  return connect.apply(this, args);
}; // Process-level tripwire only, NOT an OS sandbox or protection against a malicious privileged host.
const cc = createRequire(new URL('./credential-custody/package.json', import.meta.url));
const pg = createRequire(new URL('../../contracts/postgres/package.json', import.meta.url));
const { Miniflare, Log, LogLevel, Response: LocalResponse } = await import(pathToFileURL(cc.resolve('miniflare')).href);
const { build, stop: stopCompiler } = cc('esbuild'), { Client } = pg('pg');
export const jsonResponse = (value = {}, status = 200) => new LocalResponse(JSON.stringify(value), { status, headers: { 'content-type': 'application/json' } });
export const rawResponse = (body, options) => new LocalResponse(body, options);
export const counters = () => ({ network_denials: denials, unexpected_outbound: unexpected, dispatch_calls: sends,
  sql_stop_calls: sqlCalls, observed_stop_commits: stopCommits, observed_stop_rollbacks: stopRollbacks, synthetic_stop_ack_losses: stopAckLosses,
  observation_bridge_calls: observationCalls, observation_connections: observationConnections, observed_readonly_commits: observationCommits,
  synthetic_observation_commit_ack_losses: observationAckLosses, runtime_starts: starts, open_runtimes: open.size, open_connections: connections.size });
export const scope = Object.freeze({ profile: 'supabase-auth-registry-read.v1-local-candidate', authority: 'project_registry',
  miniflare: '4.20260730.0', workerd: '1.20260730.1', storage: 'actual local DO SQLite',
  local_settlement_history: true, actual_local_readonly_pg_bridge: true, real_auth: false, production_control_authentication: false,
  independent_currentness: false, production_entry_wired: false, credentials_published: false, registry_stop_confirmed: false,
  hosted_admission: false, cloud_access: false, duration_bound_proven: false });

export async function database() {
  const cluster = await startSyntheticCluster(), a = cluster.admin, targetId = randomUUID(), passwords = new Map(), traces = [];
  const STOP = 'pi1_rgc_stop_local_v1', OBSERVE = 'pi1_rgc_observe_local_v1';
  try {
    await installCore(cluster);
    for (const file of ['identity_fixture.sql', 'read_api_fixture.sql']) await a.query(fs.readFileSync(new URL('../../contracts/identity/sql/' + file, import.meta.url), 'utf8'));
    await a.query("SET pi1.memory_rpc_fixture='fresh-synthetic-only'");
    await a.query(fs.readFileSync(new URL('./sql/read-fixture.sql', import.meta.url), 'utf8'));
    await a.query("SET pi1.registry_gateway_fixture='fresh-registry-authority-only-v1'");
    await a.query(fs.readFileSync(new URL('./sql/registry-gateway-fixture.sql', import.meta.url), 'utf8'));
    await a.query("SET pi1.registry_stop_fixture='fresh-registry-stop-only-v1'");
    await a.query(fs.readFileSync(new URL('./sql/registry-stop-fixture.sql', import.meta.url), 'utf8'));
    for (const table of ['pi1_rgw_control_v1.gateway', 'pi1_rgc_control_v1.target', 'pi1_rgc_control_v1.receipts'])
      assert.equal((await a.query('SELECT count(*)::int AS n FROM ' + table)).rows[0].n, 0, 'RGS_INSTALL_MUST_NOT_ENROLL');
    for (const role of [STOP, OBSERVE]) {
      const password = randomBytes(24).toString('hex'); passwords.set(role, password); assert.match(password, /^[0-9a-f]{48}$/);
      await a.query('ALTER ROLE ' + role + " LOGIN PASSWORD '" + password + "'");
    }
    await a.query('INSERT INTO pi1_rgc_control_v1.target(target_id,profile) VALUES($1,$2)', [targetId, scope.profile]);
    const subject = randomUUID(), session = randomUUID(), generation = randomUUID();
    async function connection(role) {
      assert([STOP, OBSERVE].includes(role));
      const c = new Client({ host: a.connectionParameters.host, port: 5432, database: 'postgres', user: role, password: passwords.get(role),
        ssl: false, sslnegotiation: 'postgres', replication: false, options: '-c search_path=pg_catalog', client_encoding: 'UTF8',
        application_name: 'rgs-owned-synthetic', connectionTimeoutMillis: 1500, statement_timeout: 4000, query_timeout: 5000 });
      c.on('error', () => {}); connections.add(c); c.once('end', () => connections.delete(c));
      try { await c.connect(); return c; } catch (error) { await c.end(); throw error; }
    }
    async function activate() {
      await a.query(`INSERT INTO pi1_rgw_control_v1.gateway(issuer,subject,session_id,generation,credential_epoch,enabled,state,valid_from,valid_until)
        VALUES('https://registry-settlement.synthetic.invalid/auth/v1',$1,$2,$3,1,true,'active',clock_timestamp()-interval '1 minute',clock_timestamp()+interval '1 hour')
        ON CONFLICT(singleton) DO UPDATE SET credential_epoch=gateway.credential_epoch+1,enabled=true,state='active',
          valid_from=excluded.valid_from,valid_until=excluded.valid_until,max_token_seconds=300`, [subject, session, generation]);
    }
    const registration = async () => JSON.parse((await a.query('SELECT to_jsonb(g)::text AS body FROM pi1_rgw_control_v1.gateway g')).rows[0].body);
    const receipts = async () => (await a.query('SELECT count(*)::int AS n FROM pi1_rgc_control_v1.receipts')).rows[0].n;
    async function stop(expected, { rollback = false, loseAck = false, beforeCommit } = {}) {
      assert.equal(expected.targetId, targetId); const c = await connection(STOP); let attempted = false;
      try {
        await c.query('BEGIN ISOLATION LEVEL READ COMMITTED'); sqlCalls++;
        await c.query('SELECT pi1_rgc_private_v1.stop_gateway($1::uuid,$2::uuid,$3::jsonb)', [targetId, expected.operationId, JSON.stringify(expected.beforeImage)]);
        if (beforeCommit) await beforeCommit(c); attempted = true;
        if (rollback) { assert.equal((await c.query('ROLLBACK')).command, 'ROLLBACK'); stopRollbacks++; }
        else { assert.equal((await c.query('COMMIT')).command, 'COMMIT'); stopCommits++; }
        if (loseAck) { stopAckLosses++; return jsonResponse({ error: 'SYNTHETIC_STOP_ACK_LOST' }, 503); }
        return jsonResponse({ transport_completed: true });
      } catch (error) { if (!attempted) { assert.equal((await c.query('ROLLBACK')).command, 'ROLLBACK'); stopRollbacks++; } throw error; }
      finally { await c.end(); }
    }
    async function observe(bound, { timeoutMs = 2000, beforeConnect, beforeQuery, afterQuery, beforeEnd, loseCommitAck = false } = {}) {
      const component = createLocalRegistryStopObserver({ enabled: true, targetId, timeoutMs }, async () => {
        observationConnections++; if (beforeConnect) await beforeConnect();
        const c = await connection(OBSERVE), trace = { operationId: bound.operationId, sequence: bound.observationSequence, steps: [], endCalls: 0, closed: false };
        traces.push(trace);
        return { async query(text, parameters) {
          trace.steps.push(text.startsWith('SELECT') ? 'OBSERVE' : text);
          if (text.startsWith('SELECT')) { assert.equal((await c.query('SHOW transaction_read_only')).rows[0].transaction_read_only, 'on');
            assert.equal(parameters[0], targetId); assert.equal(parameters[1], bound.operationId);
            assert.deepEqual(JSON.parse(parameters[2]), bound.beforeImage); assert.deepEqual(JSON.parse(parameters[3]), bound.afterImage); }
          if (beforeQuery) await beforeQuery(text, parameters, c, trace);
          const out = await c.query(text, parameters);
          if (text === 'COMMIT' && out.command === 'COMMIT') { observationCommits++;
            if (loseCommitAck) { observationAckLosses++; throw new Error('SYNTHETIC_OBSERVATION_COMMIT_ACK_LOST'); } }
          return afterQuery ? afterQuery(text, out, c, trace) : out;
        }, async end() { trace.endCalls++; if (beforeEnd) await beforeEnd(c, trace); await c.end(); trace.closed = true; } };
      });
      const observation = await component.observe({ operationId: bound.operationId, beforeImage: bound.beforeImage, afterImage: bound.afterImage });
      return { ...bound, observation: { ...observation } }; // Echo exact original/sequence only AFTER the unchanged observer has settled its own read-only session.
    }
    return { cluster, a, targetId, activate, registration, receipts, stop, observe, traces,
      async close() { for (const c of connections) await c.end(); await cluster.stop(); } };
  } catch (error) { for (const c of connections) await c.end(); await cluster.stop(); throw error; }
}

export async function runtime(db, { directory, configuration = { enabled: true, targetId: db.targetId }, intentConfiguration = { enabled: true, targetId: db.targetId },
  stopHandler, observationHandler, syncAckLoss, syncDelayPhase, resultProbe } = {}) {
  if (!built) {
    try {
      await build({ entryPoints: { worker: fileURLToPath(new URL('./registry-stop-settlement-worker-fixture.mjs', import.meta.url)),
        driver: fileURLToPath(new URL('./registry-stop-settlement-driver-fixture.mjs', import.meta.url)) }, outdir: root, outExtension: { '.js': '.mjs' },
        bundle: true, format: 'esm', platform: 'browser', target: 'es2022', conditions: ['workerd', 'worker', 'browser'],
        external: ['cloudflare:workers', 'node:buffer'], inject: [fileURLToPath(new URL('./credential-custody/worker-buffer.mjs', import.meta.url))], logLevel: 'silent' });
      for (const n of ['worker.mjs', 'driver.mjs']) fs.chmodSync(path.join(root, n), 0o600); built = true;
    } finally { stopCompiler(); }
  }
  directory ??= fs.mkdtempSync(path.join(root, 'store-')); fs.chmodSync(directory, 0o700);
  assert.equal(path.dirname(directory), root); assert.match(path.basename(directory), /^store-/); assert(!fs.lstatSync(directory).isSymbolicLink());
  const bindings = { LOCAL_INTENT_CONFIGURATION: JSON.stringify(intentConfiguration), ...(configuration === undefined ? {} : { LOCAL_CONFIGURATION: JSON.stringify(configuration) }),
    ...(syncAckLoss ? { LOCAL_SYNC_ACK_LOSS: syncAckLoss } : {}), ...(syncDelayPhase ? { LOCAL_SYNC_DELAY_PHASE: syncDelayPhase } : {}), ...(resultProbe ? { LOCAL_RESULT_PROBE: resultProbe } : {}) };
  let storage;
  const mf = new Miniflare({ host: '127.0.0.1', port: 0, inspectorPort: 0, cf: false, log: new Log(LogLevel.NONE), unsafeInspectDurableObjects: true,
    durableObjectsPersist: directory, workers: [{ name: 'registry-stop-settlement-local', modules: true, modulesRoot: root, scriptPath: path.join(root, 'worker.mjs'),
      compatibilityDate: '2026-07-30', compatibilityFlags: ['nodejs_compat'], bindings,
      durableObjects: { LOCAL_STOP_SETTLEMENT: { className: 'LocalRegistryStopSettlementFixture', useSQLite: true } },
      outboundService: async request => {
        if (!['https://registry-stop-settlement.synthetic.invalid/stop', 'https://registry-stop-settlement.synthetic.invalid/observe'].includes(request.url) || request.method !== 'POST') {
          unexpected++; throw new Error('RGS_UNEXPECTED_OUTBOUND'); }
        const expected = await request.json(), r = (await storage.exec('SELECT * FROM registry_stop_intent_v1'))[0];
        assert.equal(r.phase, 'pending'); assert.equal(r.revision, 2); assert.equal(r.operation_id, expected.operationId); assert.equal(r.target_id, expected.targetId);
        assert.deepEqual(JSON.parse(r.before_image), expected.beforeImage); assert.deepEqual(JSON.parse(r.after_image), expected.afterImage);
        if (request.url.endsWith('/stop')) {
          sends++; assert.deepEqual(Object.keys(expected), ['targetId', 'operationId', 'beforeImage', 'afterImage']);
          assert.equal(request.headers.get('x-local-pending-sync-op'), expected.operationId); return stopHandler ? stopHandler(expected) : db.stop(expected);
        }
        observationCalls++; assert.deepEqual(Object.keys(expected), ['profile', 'objectId', 'targetId', 'observationSequence', 'operationId', 'beforeImage', 'afterImage']);
        assert.equal(expected.profile, r.profile); assert.equal(expected.objectId, r.object_id);
        const h = (await storage.exec('SELECT * FROM registry_stop_observation_v1 ORDER BY sequence DESC LIMIT 1'))[0];
        assert.equal(h.sequence, expected.observationSequence); assert.equal(h.operation_id, r.operation_id); assert.equal(h.phase, 'observing');
        assert.equal(h.intent_image, JSON.stringify(r)); assert.equal(request.headers.get('x-local-observation-sync-sequence'), String(h.sequence));
        return observationHandler ? observationHandler(expected) : jsonResponse(await db.observe(expected));
      },
    }, { name: 'registry-stop-settlement-driver', modules: true, modulesRoot: root, scriptPath: path.join(root, 'driver.mjs'),
      compatibilityDate: '2026-07-30', compatibilityFlags: ['nodejs_compat'],
      durableObjects: { LOCAL_STOP_SETTLEMENT: { className: 'LocalRegistryStopSettlementFixture', scriptName: 'registry-stop-settlement-local', useSQLite: true } },
      outboundService: () => { unexpected++; throw new Error('RGS_DRIVER_OUTBOUND_FORBIDDEN'); },
    }] });
  open.add(mf); starts++;
  try { await mf.ready; } catch (error) { await mf.dispose(); open.delete(mf); throw error; }
  const ns = await mf.getDurableObjectNamespace('LOCAL_STOP_SETTLEMENT'), stub = ns.get(ns.idFromName(STOP_INTENT_SINGLETON));
  const driver = await mf.getWorker('registry-stop-settlement-driver');
  storage = await mf.unsafeGetDurableObjectStorage('registry-stop-settlement-local', 'LocalRegistryStopSettlementFixture', { name: STOP_INTENT_SINGLETON });
  async function invoke(operation, args = [], name = STOP_INTENT_SINGLETON) {
    const r = await driver.fetch('https://unrouted-stop-settlement-driver.synthetic.invalid/', { method: 'POST', body: JSON.stringify({ operation, args, name }) });
    const out = await r.json(); if (!out.ok) throw new Error(out.message); assert.equal(r.status, 200); return out.value;
  }
  return { mf, directory, storage,
    stub: Object.fromEntries(['intentStatus', 'readOriginal', 'prepare', 'dispatch', 'status', 'observe', 'syncTrace', 'probeReads', 'settle', 'reset', 'clear', 'release', 'credentials'].map(n => [n, (...args) => invoke(n, args)])),
    row: async () => (await storage.exec('SELECT * FROM registry_stop_intent_v1'))[0], history: async () => storage.exec('SELECT * FROM registry_stop_observation_v1 ORDER BY sequence'),
    fetch: (...args) => stub.fetch(...args), otherStatus: name => invoke('status', [], name),
    async close() { if (open.has(mf)) { await mf.dispose(); open.delete(mf); } } };
}
export async function disposeAll() { for (const mf of open) { await mf.dispose(); open.delete(mf); } }
