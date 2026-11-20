/** Actual loopback HTTPS -> new Node entry -> fresh TLS/SCRAM PostgreSQL. No external input. */
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import https from 'node:https';
import http from 'node:http';
import tls from 'node:tls';
import { once } from 'node:events';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import pg from 'pg';
import { createNodeListener } from './listener.mjs';
import { freshCluster } from '../test/cluster.mjs';
import { b64, randomBytes, importKeys, mac, controlMessage, requireThat as check } from '../src/crypto.mjs';
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ORIGIN = 'https://pi1-synthetic.invalid', ROUTE = '/__pi1_synthetic_probe/v1';
const results = [], states = [], activeTasks = new Set(), servers = new Set(), sockets = new Set();
const counts = { https_requests: 0, plaintext_requests: 0, provider_fetches: 0, peak_pg_connections: 0, body_deadline_observed: false };
const recipe = [];
const clients = new WeakMap();
const originals = { connect: pg.Client.prototype.connect, query: pg.Client.prototype.query, end: pg.Client.prototype.end };
let cluster, listener, port, ca, config, keys, env, cookie, failure;
let clusterStarted = false, clusterStopped = false, serversStopped = false, serverFailure = false;
function safe(error) { return { code: /^(?:TEST|PROBE|PI1_PROBE)_[A-Z0-9_]+$/.test(error?.message) ? error.message : 'TEST_NODE_ENTRY_FAILED' }; }
async function test(id, name, action) {
  try { await action(); results.push({ id, name, status: 'passed' }); }
  catch (error) { results.push({ id, name, status: 'failed', error: safe(error) }); throw error; }
}
async function bounded(promise, ms, code) {
  let timer;
  try { return await Promise.race([promise, new Promise((_, reject) => { timer = setTimeout(() => reject(new Error(code)), ms); })]); }
  finally { clearTimeout(timer); }
}
function source(name) { return fs.readFileSync(path.join(root, 'sql', name), 'utf8'); }
pg.Client.prototype.connect = function (...args) {
  if (this.user === 'pi1_probe_runtime_v1') {
    const state = { connected: false, queries: 0, end_requested: false, ended: false,
      authorized: false, genuine_peer_raw_observed: false, mechanism: null };
    states.push(state); clients.set(this, state);
    counts.peak_pg_connections = Math.max(counts.peak_pg_connections, states.filter(s => !s.ended).length);
    this.connection.on('authenticationSASLContinue', () => {
      const mechanism = this.saslSession?.mechanism;
      state.mechanism = ['SCRAM-SHA-256-PLUS', 'SCRAM-SHA-256'].includes(mechanism) ? mechanism : 'unclassified';
    });
    this.once('connect', () => {
      state.connected = true;
      const stream = this.connection.stream;
      state.authorized = stream.authorized === true && !stream.authorizationError;
      // Observe presence ONLY; no certificate bytes, nonce or SCRAM responses leave this process.
      state.genuine_peer_raw_observed = Buffer.isBuffer(stream.getPeerCertificate()?.raw) && stream.getPeerCertificate().raw.length > 0;
    });
    this.once('end', () => { state.ended = true; });
  }
  return originals.connect.apply(this, args);
};
pg.Client.prototype.query = function (...args) {
  const state = clients.get(this); if (state) state.queries++;
  return originals.query.apply(this, args);
};
pg.Client.prototype.end = function (...args) {
  const state = clients.get(this); if (state) state.end_requested = true;
  return originals.end.apply(this, args);
};
globalThis.fetch = async () => { counts.provider_fetches++; throw new Error('TEST_NODE_NO_PROVIDER_FETCH'); };
function dispatch(req, res, plaintext = false) {
  if (plaintext) counts.plaintext_requests++; else counts.https_requests++;
  const task = listener(req, res); activeTasks.add(task);
  void task.then(() => activeTasks.delete(task), () => { activeTasks.delete(task); serverFailure = true; res.destroy(); });
}
async function listen(server) {
  servers.add(server);
  server.on('connection', socket => { sockets.add(socket); socket.once('close', () => sockets.delete(socket)); });
  server.on('tlsClientError', () => {});
  server.on('clientError', (_error, socket) => { socket.end('HTTP/1.1 400 Bad Request\r\nConnection: close\r\nContent-Length: 0\r\n\r\n'); });
  server.listen(0, '127.0.0.1'); await once(server, 'listening'); return server.address().port;
}
async function stopServer(server) {
  if (!servers.has(server)) return;
  await bounded(new Promise((resolve, reject) => server.close(error => error ? reject(error) : resolve())), 8000, 'TEST_NODE_SERVER_CLOSE');
  servers.delete(server);
}
async function drain() { await bounded(Promise.allSettled([...activeTasks]), 12000, 'TEST_NODE_HANDLER_DRAIN'); check(!serverFailure && activeTasks.size === 0, 'TEST_NODE_HANDLER_FAILED'); }
async function signed(step, suppliedCookie) {
  const body = Buffer.from(JSON.stringify({ step }));
  const headers = { Host: 'pi1-synthetic.invalid', 'Content-Type': 'application/json', 'Content-Length': String(body.length),
    'X-PI1-Probe-MAC': b64(await mac(keys.control, controlMessage(config.runTag, step))) };
  if (suppliedCookie) headers.Cookie = suppliedCookie;
  return { body, headers };
}
async function request({ method = 'POST', route = ROUTE, headers, body, plainPort } = {}) {
  return bounded(new Promise((resolve, reject) => {
    const req = (plainPort ? http : https).request({ hostname: '127.0.0.1', port: plainPort ?? port,
      servername: 'pi1-synthetic.invalid', ca, rejectUnauthorized: true, minVersion: 'TLSv1.2',
      method, path: route, headers, agent: false }, res => {
      const chunks = []; let size = 0;
      res.on('data', chunk => { size += chunk.length; if (size > 32768) res.destroy(new Error('TEST_NODE_RESPONSE_SIZE')); else chunks.push(chunk); });
      res.once('error', () => reject(new Error('TEST_NODE_CLIENT_RESPONSE')));
      res.once('end', () => resolve({ status: res.statusCode, headers: res.headers, body: Buffer.concat(chunks).toString('utf8') }));
    });
    req.once('error', () => reject(new Error('TEST_NODE_CLIENT_REQUEST')));
    req.setTimeout(12000, () => req.destroy(new Error('TEST_NODE_CLIENT_DEADLINE')));
    req.end(body);
  }), 14000, 'TEST_NODE_CLIENT_TIMEOUT');
}
async function raw(lines, bytes, { abort = false } = {}) {
  return bounded(new Promise((resolve, reject) => {
    let text = '', secured = false, completed = false;
    const socket = tls.connect({ host: '127.0.0.1', port, servername: 'pi1-synthetic.invalid', ca,
      rejectUnauthorized: true, minVersion: 'TLSv1.2' });
    socket.once('secureConnect', () => {
      secured = socket.authorized === true;
      socket.write(Buffer.concat([Buffer.from(lines.join('\r\n') + '\r\n\r\n'), bytes ?? Buffer.alloc(0)]), () => { if (abort) socket.destroy(); });
    });
    socket.on('data', chunk => { if (Buffer.byteLength(text) + chunk.length > 32768) socket.destroy(); else text += chunk.toString('utf8'); });
    socket.once('end', () => { completed = true; });
    socket.once('error', () => { if (!abort) reject(new Error('TEST_NODE_RAW_CLIENT')); });
    socket.setTimeout(5000, () => socket.destroy(new Error('TEST_NODE_RAW_DEADLINE')));
    socket.once('close', () => {
      if (abort) { resolve({ aborted: true, secured }); return; }
      const split = text.indexOf('\r\n\r\n'), match = /^HTTP\/1\.1 (\d{3}) /.exec(text);
      if (!secured || !completed || split < 0 || !match) { reject(new Error('TEST_NODE_RAW_RESPONSE')); return; }
      resolve({ status: Number(match[1]), body: text.slice(split + 4), headers: {} });
    });
  }), 7000, 'TEST_NODE_RAW_TIMEOUT');
}
function disabled(value) { check(value.status === 503 && value.body === 'Intelligence entry is not enabled.' && !value.headers['set-cookie'], 'TEST_NODE_PUBLIC_NOT_DISABLED'); }
function privateResponse(value) {
  for (const secret of [config.controlKey, config.lookupKey, config.encryptionKey, config.database.password, config.runTag])
    check(!value.body.includes(secret), 'TEST_NODE_RESPONSE_SECRET');
  check(!/NOT-A-PROVIDER-CREDENTIAL:|ciphertext|pending_operation/.test(value.body), 'TEST_NODE_RESPONSE_MATERIAL');
  check(value.headers['cache-control'] === 'no-store', 'TEST_NODE_NO_CACHE');
  const parsed = JSON.parse(value.body);
  check(parsed.currentness_proven === false && parsed.authorization_granted === false && parsed.service_allowed === false &&
    !Object.hasOwn(parsed, 'cookie'), 'TEST_NODE_FALSE_SECURITY_CLAIM');
  return parsed;
}
async function step(n) {
  const before = states.length;
  const response = await request(await signed(n, n === 4 ? cookie : undefined));
  await drain(); const value = privateResponse(response);
  check(!value.fatal && response.status === (n === 15 ? 503 : 200), 'TEST_NODE_RECIPE_RESPONSE');
  if (![5, 6].includes(n)) check(states.length - before === 1, 'TEST_NODE_ONE_CONNECTION');
  if (n === 3) {
    check(response.headers['set-cookie']?.length === 1 && /^__Host-PI1SyntheticProbe=[A-Za-z0-9_-]{43}; Path=\/; Secure; HttpOnly; SameSite=Strict$/.test(response.headers['set-cookie'][0]), 'TEST_NODE_COOKIE_ATTRIBUTES');
    cookie = response.headers['set-cookie'][0].split(';')[0];
  }
  if ([8, 10, 11, 13, 15, 17].includes(n)) {
    const point = ({ 8: 'exchange', 10: 'save', 11: 'save', 13: 'publish', 15: 'response', 17: 'reserve' })[n];
    check(value.status === 'unknown' && value.injected === true && value.point === point && !response.headers['set-cookie'], 'TEST_NODE_UNKNOWN_COOKIE');
  }
  recipe.push({ step: n, status: value.status ?? (n === 19 ? 'expected_tls_rejection' : 'checked'),
    injected: value.injected === true, cookie_published: !!response.headers['set-cookie'] });
  return value;
}
try {
  check(process.versions.node.startsWith('22.') && !Object.keys(process.env).some(k => k.startsWith('PG') || k === 'NODE_PG_FORCE_NATIVE'), 'TEST_NODE_ENV');
  const home = process.env.HOME;
  check(typeof home === 'string' && path.dirname(home) === path.join(root, '.local') && /^node-entry-home-[A-Za-z0-9]{6}$/.test(path.basename(home)), 'TEST_NODE_OWNED_HOME');
  const keyPath = path.join(home, 'node-http.key'), certPath = path.join(home, 'node-http.crt');
  const certificate = spawnSync('/usr/bin/openssl', ['req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-keyout', keyPath,
    '-out', certPath, '-subj', '/CN=pi1-synthetic.invalid', '-addext', 'subjectAltName=DNS:pi1-synthetic.invalid', '-days', '1', '-sha256'],
  { env: { PATH: '/usr/bin:/bin', HOME: home, LANG: 'C', LC_ALL: 'C', TZ: 'UTC' }, timeout: 15000, maxBuffer: 128 * 1024 });
  check(certificate.status === 0, 'TEST_NODE_HTTP_CERTIFICATE');
  fs.chmodSync(keyPath, 0o600); fs.chmodSync(certPath, 0o600); ca = fs.readFileSync(certPath, 'utf8');
  cluster = await freshCluster(); clusterStarted = true;
  config = { origin: ORIGIN, runTag: crypto.randomUUID(), windowUntil: new Date(Date.now() + 1800000).toISOString(),
    controlKey: b64(randomBytes(32)), lookupKey: b64(randomBytes(32)), encryptionKey: b64(randomBytes(32)), database: cluster.configDatabase };
  env = { PROBE_ENABLED: 'true', PROBE_CONFIG: JSON.stringify(config) }; keys = await importKeys(config);
  // Only the new disposable DB is brought into compliance; never a target ACL repair.
  await cluster.admin.query('REVOKE TEMPORARY ON DATABASE probe_fixture FROM PUBLIC');
  const preflight = await cluster.maintenance.query(source('000_preflight.sql'));
  check(Object.values(preflight.find(r => r.rows?.[0]?.gates).rows[0].gates).every(v => v === true), 'TEST_NODE_FIXTURE_PREFLIGHT');
  await cluster.maintenance.query(source('001_install.sql'));
  await cluster.admin.query(`ALTER ROLE pi1_probe_runtime_v1 LOGIN PASSWORD '${cluster.passwords.runtime}'`);
  await cluster.maintenance.query('SELECT pi1_session_probe_v1.initialize($1::uuid,$2::timestamptz)', [config.runTag, config.windowUntil]);
  listener = createNodeListener({ env, origin: ORIGIN });
  const server = https.createServer({ key: fs.readFileSync(keyPath), cert: ca, minVersion: 'TLSv1.2',
    maxHeaderSize: 8192, requestTimeout: 3000, headersTimeout: 2000, connectionsCheckingInterval: 250 }, dispatch);
  server.on('checkContinue', dispatch); port = await listen(server);

  await test('H01', 'Disabled, public, unsigned, invalid MAC/config and content metadata never connect to PG', async () => {
    const good = await signed(1), before = states.length;
    for (const options of [
      { method: 'GET', route: '/' }, { method: 'OPTIONS' },
      { ...good, headers: { ...good.headers, 'X-PI1-Probe-MAC': '' } },
      { ...good, headers: { ...good.headers, 'X-PI1-Probe-MAC': b64(randomBytes(32)) } },
      { ...good, headers: { ...good.headers, 'Content-Type': 'text/plain' } },
      { ...good, headers: { ...good.headers, 'Content-Encoding': 'gzip' } },
    ]) disabled(await request(options));
    for (const variant of [{ ...env, PROBE_ENABLED: 'false' }, { ...env, PROBE_CONFIG: '{}' }]) {
      listener = createNodeListener({ env: variant, origin: ORIGIN }); disabled(await request(good));
    }
    const mutable = { ...env, PROBE_ENABLED: 'false' };
    listener = createNodeListener({ env: mutable, origin: ORIGIN }); mutable.PROBE_ENABLED = 'true';
    disabled(await request(good)); // Mutating the caller's object cannot activate the snapshot.
    listener = createNodeListener({ env, origin: ORIGIN + '/untrusted' }); disabled(await request(good));
    listener = createNodeListener({ env, origin: ORIGIN }); await drain(); check(states.length === before, 'TEST_NODE_PUBLIC_PG');
  });
  await test('H02', 'Exact raw path/Host, direct TLS and duplicate critical headers cannot be replaced by proxy claims', async () => {
    const good = await signed(1), before = states.length;
    for (const options of [
      { ...good, route: ORIGIN + ROUTE }, { ...good, route: ROUTE + '?step=1' },
      { ...good, route: '/a/..' + ROUTE }, { ...good, route: '/%5f_pi1_synthetic_probe/v1' },
      { ...good, headers: { ...good.headers, Host: 'other.invalid' } },
      { ...good, headers: { ...good.headers, Origin: 'https://other.invalid' } },
      { ...good, headers: { ...good.headers, Forwarded: 'host=pi1-synthetic.invalid;proto=https' } },
      { ...good, headers: { ...good.headers, 'X-Forwarded-Proto': 'https' } },
    ]) disabled(await request(options));
    const base = [`POST ${ROUTE} HTTP/1.1`, 'Host: pi1-synthetic.invalid', 'Content-Type: application/json',
      `Content-Length: ${good.body.length}`, `X-PI1-Probe-MAC: ${good.headers['X-PI1-Probe-MAC']}`];
    for (const duplicate of ['Host: pi1-synthetic.invalid', 'Content-Type: application/json',
      `X-PI1-Probe-MAC: ${good.headers['X-PI1-Probe-MAC']}`, 'Cookie: x=a\r\nCookie: x=b'])
      disabled(await raw([...base, duplicate], good.body));
    const plain = http.createServer((req, res) => dispatch(req, res, true));
    const plainPort = await listen(plain);
    disabled(await request({ ...good, plainPort })); // Exercise the TLS guard independently of proxy-header rejection.
    disabled(await request({ ...good, plainPort, headers: { ...good.headers, 'X-Forwarded-Proto': 'https' } }));
    await stopServer(plain); await drain(); check(states.length === before, 'TEST_NODE_ENVELOPE_PG');
  });
  await test('H03', 'Raw body bytes, 32-byte cap, one-second deadline and incomplete client abort fail before PG', async () => {
    const good = await signed(1), before = states.length;
    for (const body of [Buffer.from('{"step":1,"step":1}'), Buffer.from([0xff]), Buffer.alloc(33, 120)])
      disabled(await request({ body, headers: { ...good.headers, 'Content-Length': String(body.length) } }));
    const base = [`POST ${ROUTE} HTTP/1.1`, 'Host: pi1-synthetic.invalid', 'Content-Type: application/json',
      `X-PI1-Probe-MAC: ${good.headers['X-PI1-Probe-MAC']}`];
    disabled(await raw([...base, 'Transfer-Encoding: chunked'], Buffer.from('21\r\n' + 'x'.repeat(33) + '\r\n0\r\n\r\n')));
    const start = performance.now();
    disabled(await raw([...base, 'Content-Length: 10'], Buffer.from('{"step":')));
    const elapsed = performance.now() - start;
    check(elapsed >= 900 && elapsed < 4000, 'TEST_NODE_BODY_DEADLINE'); counts.body_deadline_observed = true;
    const aborted = await raw([...base, 'Content-Length: 10'], Buffer.from('{"step":'), { abort: true });
    check(aborted.aborted && aborted.secured, 'TEST_NODE_ABORT_FIXTURE');
    await drain(); check(states.length === before, 'TEST_NODE_BODY_PG');
  });
  await test('H04', 'Actual HTTPS diagnostic uses one fully authenticated TLS/SCRAM-PLUS PG connection', async () => {
    const value = await step(1), state = states.at(-1);
    check(value.checks.authorized && value.checks.hostname_checked && value.checks.connections_created === 1 &&
      state.connected && state.authorized && state.genuine_peer_raw_observed && state.mechanism === 'SCRAM-SHA-256-PLUS' &&
      state.end_requested && state.ended, 'TEST_NODE_TLS_PLUS_NOT_OBSERVED');
  });
  await test('H05', 'An unrelated PG CA fails before SQL and is not retried or repaired', async () => {
    const before = states.length;
    listener = createNodeListener({ env: { ...env, PROBE_CONFIG: JSON.stringify({ ...config, database: { ...config.database, ca: cluster.untrustedCA } }) }, origin: ORIGIN });
    const response = await request(await signed(1)); await drain(); listener = createNodeListener({ env, origin: ORIGIN });
    const value = privateResponse(response), state = states.at(-1);
    check(response.status === 503 && value.fatal && value.code === 'STOP_AND_DISABLE' && value.failure.identity_checks === 0 &&
      ['SELF_SIGNED_CERT_IN_CHAIN', 'UNABLE_TO_VERIFY_LEAF_SIGNATURE', 'UNABLE_TO_GET_ISSUER_CERT_LOCALLY', 'DEPTH_ZERO_SELF_SIGNED_CERT'].includes(value.failure.driver_code) &&
      states.length - before === 1 && state.queries === 0 && !state.connected && state.end_requested && state.ended, 'TEST_NODE_UNTRUSTED_CA');
  });
  await test('H06', 'Seed, publish and Cookie readback cross the real HTTPS entry without exposing material', async () => {
    check((await step(2)).synthetic_fixtures === 8, 'TEST_NODE_SEED');
    check((await step(3)).status === 'published', 'TEST_NODE_PUBLISH');
    check((await step(4)).checks.version === 1, 'TEST_NODE_COOKIE_READBACK');
  });
  await test('H07', 'Two overlapping HTTPS requests create two connections but only one publishes', async () => {
    const before = states.length;
    const pair = await Promise.allSettled([step(5), step(6)]);
    check(pair.every(r => r.status === 'fulfilled'), 'TEST_NODE_RACE_REQUEST');
    check(pair.filter(r => r.value.status === 'published').length === 1 && pair.filter(r => r.value.status === 'closed').length === 1 &&
      states.length - before === 2 && counts.peak_pg_connections === 2, 'TEST_NODE_RACE');
    await step(7);
  });
  await test('H08', 'Injected exchange loss remains in-flight and the next HTTP request does not exchange again', async () => { await step(8); await step(9); });
  await test('H09', 'Known seal COMMIT/ROLLBACK ACK suppression stays closed through HTTPS', async () => { await step(10); await step(11); await step(12); });
  await test('H10', 'Publish ACK and application-response suppression never publish an unknown Cookie', async () => { for (const n of [13, 14, 15, 16]) await step(n); });
  await test('H11', 'Reserve ACK suppression keeps zero exchange markers; AAD/tamper checks are retained', async () => {
    await step(17); const value = await step(18); check(Object.values(value.checks.encryption).every(v => v === true), 'TEST_NODE_ENCRYPTION');
  });
  await test('H12', 'Deliberately wrong PG hostname invokes the real identity callback once and sends no SQL', async () => {
    const before = states.length, value = await step(19), state = states.at(-1);
    check(value.tls_hostname_rejected && value.sql_sent === false && states.length - before === 1 &&
      state.queries === 0 && !state.connected && state.end_requested && state.ended, 'TEST_NODE_HOSTNAME');
  });
  await test('H13', 'Slot 20 disables the local run with the complete ledger and four preserved pending fixtures', async () => {
    const value = await step(20);
    check(value.disabled && value.calls_accounted === 20 && value.open_calls === 0 && value.pending_preserved === 4 && recipe.length === 20, 'TEST_NODE_FINISH');
  });
  await test('H14', 'All HTTP handlers/PG clients drain before owned fixture revocation and exact cleanup', async () => {
    await drain(); await stopServer(server);
    check(states.length === 21 && states.every(s => s.end_requested && s.ended) && counts.provider_fetches === 0 && servers.size === 0 && activeTasks.size === 0, 'TEST_NODE_CONNECTION_LEAK');
    const authenticated = states.filter(s => s.connected);
    check(authenticated.length === 19 && authenticated.every(s => s.authorized && s.genuine_peer_raw_observed && s.mechanism === 'SCRAM-SHA-256-PLUS'), 'TEST_NODE_AUTHENTICATION_DOWNGRADE');
    const live = await cluster.admin.query("SELECT count(*)::integer AS n FROM pg_stat_activity WHERE usename='pi1_probe_runtime_v1'");
    check(live.rows[0].n === 0, 'TEST_NODE_LIVE_RUNTIME_BACKEND');
    await cluster.maintenance.query(source('090_disable_runtime.sql'));
    // Only THIS owned server is stopped and every handler settled. Not a hosted drain claim.
    await cluster.maintenance.query("SET pi1_probe.worker_quiescent='externally-proven'");
    await cluster.maintenance.query(source('091_drop_exact.sql'));
    check((await cluster.admin.query("SELECT NOT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname='pi1_session_probe_v1') AS removed")).rows[0].removed, 'TEST_NODE_EXACT_CLEANUP');
  });
} catch (error) { failure = safe(error); }
finally {
  try { await drain(); for (const server of [...servers]) await stopServer(server); serversStopped = servers.size === 0; }
  catch { failure ??= { code: 'TEST_NODE_HTTP_CLEANUP' }; }
  if (cluster) { try { await cluster.stop(); clusterStopped = true; } catch { failure ??= { code: 'TEST_NODE_PG_CLEANUP' }; } }
  Object.assign(pg.Client.prototype, originals);
}
const planned = Array.from({ length: 14 }, (_, i) => `H${String(i + 1).padStart(2, '0')}`);
process.stdout.write(JSON.stringify({ results, failure: failure ?? null, not_run: planned.filter(id => !results.some(r => r.id === id)),
  observation: { ...counts, recipe_calls: recipe.length, recipe: recipe.sort((a, b) => a.step - b.step),
    runtime_connection_attempts: states.length, runtime_end_requests: states.filter(s => s.end_requested).length,
    runtime_end_events: states.filter(s => s.ended).length, authenticated_tls_plus: states.filter(s => s.connected && s.mechanism === 'SCRAM-SHA-256-PLUS').length,
    tls_rejected_before_sql: states.filter(s => !s.connected && s.queries === 0 && s.ended).length,
    request_isolation: 'new_pg_client_per_handler_same_node_process', original_worker_recipe_rerun: false },
  local_cluster_started: clusterStarted, local_cluster_stopped: clusterStopped, local_servers_stopped: serversStopped,
  local_handlers_drained: activeTasks.size === 0 && !serverFailure, local_sockets_remaining: sockets.size,
  target_calls: 0, currentness_proven: false, authorization_granted: false, service_allowed: false }));
if (failure || !clusterStopped || !serversStopped || activeTasks.size || serverFailure) process.exitCode = 1;
