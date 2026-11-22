/** LOCAL synthetic HTTPS only. PG connect/end/query are intercepted; no database is started or contacted. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import net from 'node:net';
import tls from 'node:tls';
import https from 'node:https';
import { once } from 'node:events';
import { spawnSync } from 'node:child_process';
import pg from 'pg';
import { createNodeHttpsServer, SERVER_LIMITS } from './server.mjs';
import { createNodeListener } from './listener.mjs';
import { b64, randomBytes, importKeys, mac, controlMessage } from '../src/crypto.mjs';

const ORIGIN = 'https://pi1-boundary.invalid', ROUTE = '/__pi1_synthetic_probe/v1';
const IDS = Array.from({ length: 11 }, (_, i) => `B${String(i + 1).padStart(2, '0')}`);
const results = [], observations = [], tasks = new Set(), servers = new Set(), ports = new Set();
const serverSockets = new Set(), clientSockets = new Set();
const counts = { servers_started: 0, servers_closed: 0, handlers_started: 0, handlers_settled: 0,
  allowed_loopback_connections: 0, blocked_outbound_attempts: 0, provider_fetch_attempts: 0,
  pg_connect_interceptions: 0, pg_end_interceptions: 0, pg_query_interceptions: 0,
  tls12_handshakes: 0, tls13_handshakes: 0, late_header_rejections: 0, boundary_positive_controls: 0 };
const originals = { connect: net.Socket.prototype.connect, pgConnect: pg.Client.prototype.connect,
  pgEnd: pg.Client.prototype.end, pgQuery: pg.Client.prototype.query, fetch: globalThis.fetch };
let cert, key, protectedServer, listener, signature, baseline, failure = null, serverFailure = false;
let cleaned = false, guardsRestored = false;

function code(error) { return /^BOUNDARY_[A-Z0-9_]+$/.test(error?.message ?? '') ? error.message : 'BOUNDARY_ASSERTION'; }
function check(ok, message) { if (!ok) throw new Error(message); }
async function test(id, name, action) {
  try { await action(); results.push({ id, name, status: 'passed' }); }
  catch (error) { results.push({ id, name, status: 'failed', code: code(error) }); }
}
async function bounded(promise, ms, message) {
  let timer;
  try { return await Promise.race([promise, new Promise((_, reject) => { timer = setTimeout(() => reject(new Error(message)), ms); })]); }
  finally { clearTimeout(timer); }
}
function tracked(fn) {
  return (req, res) => {
    counts.handlers_started++;
    const names = req.rawHeaders.filter((_, i) => i % 2 === 0).map(name => name.toLowerCase());
    observations.push({ header_count: names.length, mac_count: names.filter(name => name === 'x-pi1-probe-mac').length,
      forwarded: names.some(name => name === 'forwarded' || name.startsWith('x-forwarded-')) });
    const task = (async () => fn(req, res))(); tasks.add(task);
    return task.finally(() => { tasks.delete(task); counts.handlers_settled++; });
  };
}
async function listen(server) {
  server.on('connection', socket => { serverSockets.add(socket); socket.once('close', () => serverSockets.delete(socket)); });
  server.on('secureConnection', socket => {
    if (socket.getProtocol() === 'TLSv1.2') counts.tls12_handshakes++;
    if (socket.getProtocol() === 'TLSv1.3') counts.tls13_handshakes++;
  });
  server.on('error', () => { serverFailure = true; });
  server.listen(0, '127.0.0.1'); await once(server, 'listening');
  servers.add(server); ports.add(server.address().port); counts.servers_started++;
  return server;
}
async function stop(server) {
  if (!servers.has(server)) return;
  const port = server.address()?.port;
  await bounded(new Promise((resolve, reject) => server.close(error => error ? reject(error) : resolve())), 4000, 'BOUNDARY_SERVER_CLOSE');
  servers.delete(server); ports.delete(port); counts.servers_closed++;
}
function request({ filler = 0, tail = [], target = ROUTE, body = Buffer.from('{"step":1}') } = {}) {
  const lines = [`POST ${target} HTTP/1.1`, 'Host: pi1-boundary.invalid', 'Content-Type: application/json',
    `Content-Length: ${body.length}`, `X-PI1-Probe-MAC: ${signature}`, ...Array(filler).fill('a:'), ...tail];
  const head = Buffer.from(lines.join('\r\n') + '\r\n\r\n');
  return { wire: Buffer.concat([head, body]), head, body, count: lines.length - 1 };
}
async function exchange(server, bytes, { fragment = false, version, plaintext = false } = {}) {
  return new Promise((resolve, reject) => {
    let size = 0, authorized = false, protocol = null, settled = false;
    const parts = [];
    const options = { host: '127.0.0.1', port: server.address().port };
    const client = plaintext ? net.connect(options) : tls.connect({ ...options, servername: 'pi1-boundary.invalid',
      ca: cert, rejectUnauthorized: true, minVersion: version ?? 'TLSv1.2', ...(version ? { maxVersion: version } : {}) });
    clientSockets.add(client);
    const timer = setTimeout(() => { finish(new Error('BOUNDARY_CLIENT_TIMEOUT')); client.destroy(); }, 6000);
    function finish(error) {
      if (settled) return; settled = true; clearTimeout(timer);
      if (error) reject(error); else resolve({ text: Buffer.concat(parts, size).toString('utf8'), authorized, protocol });
    }
    client.once(plaintext ? 'connect' : 'secureConnect', () => {
      if (!plaintext) { authorized = client.authorized === true; protocol = client.getProtocol(); }
      const point = Math.min(2500, Math.max(1, Math.floor(bytes.length / 2)));
      client.write(fragment ? bytes.subarray(0, point) : bytes);
      if (fragment) setImmediate(() => { if (!client.destroyed) client.write(bytes.subarray(point)); });
    });
    client.on('data', chunk => {
      if ((size += chunk.length) > 16384) { finish(new Error('BOUNDARY_RESPONSE_LIMIT')); client.destroy(); }
      else parts.push(chunk);
    });
    client.on('error', () => {}); // Only closed diagnostics; never print TLS/request values.
    client.once('close', () => { clientSockets.delete(client); finish(); });
  });
}
function denied(response, statuses = [503]) {
  assert.ok(response.authorized);
  const status = Number(/^HTTP\/1\.1 ([0-9]{3})/.exec(response.text)?.[1]);
  assert.ok(statuses.includes(status));
  assert.ok(!/^set-cookie:/im.test(response.text));
  assert.ok(!/HTTP\/1\.1 100 Continue/i.test(response.text));
}
function positive(response, before) {
  denied(response);
  assert.equal(counts.pg_connect_interceptions - before, 1);
  const value = JSON.parse(response.text.split('\r\n\r\n')[1]);
  assert.equal(value.code, 'STOP_AND_DISABLE');
  assert.equal(value.failure.stage, 'connect');
  assert.equal(value.service_allowed, false);
  counts.boundary_positive_controls++;
}

// This is an accidental-egress guard, not an OS sandbox. Only already-owned loopback ports can connect.
net.Socket.prototype.connect = function (...args) {
  let options = args[0]; if (Array.isArray(options)) options = options[0];
  if (!options || typeof options !== 'object' || options.path !== undefined || options.host !== '127.0.0.1' ||
    !ports.has(Number(options.port))) { counts.blocked_outbound_attempts++; throw new Error('BOUNDARY_NON_LOOPBACK_CONNECT'); }
  counts.allowed_loopback_connections++; return originals.connect.apply(this, args);
};
pg.Client.prototype.connect = async function () { counts.pg_connect_interceptions++; throw new Error('BOUNDARY_PG_CONNECT_INTERCEPTED'); };
pg.Client.prototype.end = async function () { counts.pg_end_interceptions++; };
pg.Client.prototype.query = async function () { counts.pg_query_interceptions++; throw new Error('BOUNDARY_SQL_FORBIDDEN'); };
globalThis.fetch = async () => { counts.provider_fetch_attempts++; throw new Error('BOUNDARY_FETCH_FORBIDDEN'); };

try {
  check(process.versions.node.startsWith('22.'), 'BOUNDARY_NODE22_REQUIRED');
  const home = process.env.HOME;
  check(typeof home === 'string' && /^server-boundary-home-[A-Za-z0-9]{6}$/.test(path.basename(home)) &&
    path.basename(path.dirname(home)) === '.local', 'BOUNDARY_PRIVATE_HOME');
  const stat = fs.lstatSync(home);
  check(stat.isDirectory() && !stat.isSymbolicLink() && stat.uid === process.getuid() && (stat.mode & 0o777) === 0o700, 'BOUNDARY_PRIVATE_HOME');
  process.umask(0o077);
  const keyPath = path.join(home, 'key.pem'), certPath = path.join(home, 'cert.pem');
  const generated = spawnSync('/usr/bin/openssl', ['req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-keyout', keyPath,
    '-out', certPath, '-subj', '/CN=pi1-boundary.invalid', '-addext', 'subjectAltName=DNS:pi1-boundary.invalid', '-days', '1', '-sha256'],
    { env: { PATH: '/usr/bin:/bin', HOME: home, LANG: 'C', LC_ALL: 'C', TZ: 'UTC' }, timeout: 10000, maxBuffer: 65536 });
  check(generated.status === 0 && !generated.error && generated.signal === null, 'BOUNDARY_CERT_GENERATION');
  for (const file of [keyPath, certPath]) check((fs.statSync(file).mode & 0o777) === 0o600, 'BOUNDARY_PRIVATE_CERT_MODE');
  key = fs.readFileSync(keyPath); cert = fs.readFileSync(certPath);
  const config = { origin: ORIGIN, runTag: crypto.randomUUID(), windowUntil: new Date(Date.now() + 1800000).toISOString(),
    controlKey: b64(randomBytes(32)), lookupKey: b64(randomBytes(32)), encryptionKey: b64(randomBytes(32)),
    database: { host: 'pi1-database.invalid', port: 65432, name: 'probe_fixture', user: 'pi1_probe_runtime_v1',
      password: b64(randomBytes(32)), ca: cert.toString('utf8') } };
  const keys = await importKeys(config);
  signature = b64(await mac(keys.control, controlMessage(config.runTag, 1)));
  listener = createNodeListener({ origin: ORIGIN, env: { PROBE_ENABLED: 'true', PROBE_CONFIG: JSON.stringify(config) } });

  await test('B01', 'Original server options reproduce silent collection truncation below the byte limit', async () => {
    let seen;
    const server = await listen(https.createServer({ key, cert, minVersion: 'TLSv1.2', maxHeaderSize: 8192,
      requestTimeout: 3000, headersTimeout: 2000, connectionsCheckingInterval: 250 }, tracked((req, res) => {
      seen = observations.at(-1); req.resume(); res.writeHead(204, { Connection: 'close' }); res.end();
    })));
    server.on('tlsClientError', () => {});
    const sample = request({ filler: 1300, tail: [`X-PI1-Probe-MAC: ${signature}`, 'Forwarded: synthetic'] });
    assert.ok(sample.wire.length < 8192);
    const before = counts.pg_connect_interceptions, response = await exchange(server, sample.wire, { fragment: true });
    assert.match(response.text, /^HTTP\/1\.1 204/);
    assert.ok(seen.header_count < sample.count); assert.equal(seen.mac_count, 1); assert.equal(seen.forwarded, false);
    assert.equal(counts.pg_connect_interceptions, before);
    baseline = { sent_headers: sample.count, sent_bytes_including_body: sample.wire.length,
      observed_headers: seen.header_count, late_duplicate_mac_visible: false, late_forwarded_visible: false,
      application_admission_tested: false };
    await stop(server);
  });
  protectedServer = await listen(createNodeHttpsServer({ key, cert, listener: tracked(listener) }));

  await test('B02', 'The fixed factory retains the full large benign list and reaches only the intercepted connector', async () => {
    const sample = request({ filler: 1300 }), before = counts.pg_connect_interceptions;
    positive(await exchange(protectedServer, sample.wire, { fragment: true }), before);
    assert.equal(observations.at(-1).header_count, sample.count);
    assert.equal(observations.at(-1).mac_count, 1);
  });
  await test('B03', 'Late critical duplicates and forbidden headers are rejected before any PG connect call', async () => {
    const tails = [
      ['Host: pi1-boundary.invalid'], ['Content-Type: application/json'], ['Content-Length: 10'],
      ['Content-Encoding: gzip'], ['Transfer-Encoding: chunked'], ['Cookie: x=a', 'Cookie: x=b'],
      ['Origin: https://other.invalid'], ['Expect: 100-continue'], ['Expect: synthetic'],
      [`x-Pi1-PrObE-MaC: ${signature}`], ['Forwarded: synthetic'], ['X-Forwarded-Proto: https'],
    ];
    for (const tail of tails) {
      const before = counts.pg_connect_interceptions;
      denied(await exchange(protectedServer, request({ filler: 1300, tail }).wire, { fragment: true }), [400, 503]);
      assert.equal(counts.pg_connect_interceptions, before); counts.late_header_rejections++;
    }
  });
  await test('B04', 'Collection-boundary and fragmented controls distinguish complete acceptance from late duplicate rejection', async () => {
    for (const filler of [990, 996, 1000, 1300]) {
      const benign = request({ filler }), before = counts.pg_connect_interceptions;
      positive(await exchange(protectedServer, benign.wire, { fragment: filler % 2 === 0 }), before);
      assert.equal(observations.at(-1).header_count, benign.count);
      const rejectionBefore = counts.pg_connect_interceptions;
      denied(await exchange(protectedServer, request({ filler, tail: [`X-PI1-Probe-MAC: ${signature}`] }).wire, { fragment: true }));
      assert.equal(counts.pg_connect_interceptions, rejectionBefore); assert.equal(observations.at(-1).mac_count, 2);
    }
  });
  await test('B05', 'Expect, CONNECT and Upgrade do not dispatch the application or send interim success', async () => {
    const before = counts.handlers_started, pgBefore = counts.pg_connect_interceptions;
    const wires = [request({ tail: ['Expect: 100-continue'] }).wire, request({ tail: ['Expect: synthetic'] }).wire,
      Buffer.from('CONNECT pi1-boundary.invalid:443 HTTP/1.1\r\nHost: pi1-boundary.invalid\r\n\r\n'),
      Buffer.from(`GET ${ROUTE} HTTP/1.1\r\nHost: pi1-boundary.invalid\r\nConnection: Upgrade\r\nUpgrade: websocket\r\n\r\n`)];
    for (const wire of wires) denied(await exchange(protectedServer, wire));
    assert.equal(counts.handlers_started, before); assert.equal(counts.pg_connect_interceptions, pgBefore);
  });
  await test('B06', 'The factory is non-listening, requires an explicit handler and pins finite parser invariants', async () => {
    const server = createNodeHttpsServer({ key, cert, listener });
    assert.equal(server.listening, false); assert.equal(server.address(), null);
    for (const [name, expected] of Object.entries({ maxHeadersCount: 0, maxHeaderSize: 8192,
      headersTimeout: 2000, requestTimeout: 3000, connectionsCheckingInterval: 250, maxRequestsPerSocket: 1 })) {
      assert.equal(server[name], expected); assert.equal(Reflect.set(server, name, 1), false);
      assert.equal(Object.getOwnPropertyDescriptor(server, name).configurable, false);
    }
    assert.equal(Object.isFrozen(SERVER_LIMITS), true);
    for (const config of [{}, { key, cert }, { key: 'invalid', cert, listener }, { key, cert, listener: true }])
      assert.throws(() => createNodeHttpsServer(config), { message: 'PROBE_NODE_SERVER_CONFIG' });
  });
  await test('B07', 'Oversized headers, header stall and incomplete TLS fail before handler dispatch', async () => {
    const before = counts.handlers_started, pgBefore = counts.pg_connect_interceptions;
    denied(await exchange(protectedServer, request({ tail: [`X-Pad: ${'a'.repeat(9000)}`] }).wire), [400]);
    const start = performance.now();
    denied(await exchange(protectedServer, Buffer.from(`POST ${ROUTE} HTTP/1.1\r\nHost: pi1-boundary.invalid\r\n`)), [400]);
    assert.ok(performance.now() - start >= 1500);
    const tlsStart = performance.now();
    const incomplete = await exchange(protectedServer, Buffer.from([0x16, 0x03, 0x01, 0x00, 0x10, 0x01]), { plaintext: true });
    assert.equal(incomplete.text, ''); assert.ok(performance.now() - tlsStart >= 1500);
    assert.equal(counts.handlers_started, before); assert.equal(counts.pg_connect_interceptions, pgBefore);
  });
  await test('B08', 'The unchanged listener still enforces body bounds and exact path through the new factory', async () => {
    const before = counts.pg_connect_interceptions;
    denied(await exchange(protectedServer, request({ body: Buffer.alloc(33, 120) }).wire));
    denied(await exchange(protectedServer, request({ target: ROUTE + '?step=1' }).wire));
    const sample = request(), start = performance.now();
    denied(await exchange(protectedServer, Buffer.concat([sample.head, sample.body.subarray(0, 3)])));
    assert.ok(performance.now() - start >= 800);
    assert.equal(counts.pg_connect_interceptions, before);
  });
  await test('B09', 'One request per socket prevents a pipelined second application dispatch', async () => {
    const before = counts.pg_connect_interceptions, handlersBefore = counts.handlers_started;
    const wire = request().wire;
    positive(await exchange(protectedServer, Buffer.concat([wire, wire])), before);
    assert.equal(counts.handlers_started - handlersBefore, 1);
  });
  await test('B10', 'Sync and async handler errors use a fixed denial without prepared Cookies or raw errors', async () => {
    for (const asynchronous of [false, true]) {
      const fail = (_req, res) => { res.setHeader('Set-Cookie', 'NOT-A-REAL-COOKIE');
        if (asynchronous) return Promise.reject(new Error('SYNTHETIC_ERROR_NOT_FOR_OUTPUT'));
        throw new Error('SYNTHETIC_ERROR_NOT_FOR_OUTPUT'); };
      const server = await listen(createNodeHttpsServer({ key, cert, listener: tracked(fail) }));
      const response = await exchange(server, request().wire); denied(response);
      assert.ok(!response.text.includes('SYNTHETIC_ERROR_NOT_FOR_OUTPUT'));
      assert.equal(response.text.split('\r\n\r\n')[1], 'Intelligence entry is not enabled.');
      await stop(server);
    }
  });
  await test('B11', 'TLS 1.2 and 1.3 controls work while an explicitly disabled original listener stays disabled', async () => {
    for (const version of ['TLSv1.2', 'TLSv1.3']) {
      const before = counts.pg_connect_interceptions, response = await exchange(protectedServer, request().wire, { version });
      positive(response, before); assert.equal(response.protocol, version);
    }
    const before = counts.pg_connect_interceptions;
    const disabled = await listen(createNodeHttpsServer({ key, cert,
      listener: tracked(createNodeListener({ origin: ORIGIN, env: { PROBE_ENABLED: 'false', PROBE_CONFIG: '{}' } })) }));
    const response = await exchange(disabled, request().wire); denied(response);
    assert.equal(response.text.split('\r\n\r\n')[1], 'Intelligence entry is not enabled.');
    assert.equal(counts.pg_connect_interceptions, before); await stop(disabled);
  });
} catch (error) { failure = code(error); }
finally {
  try {
    for (const client of clientSockets) client.destroy();
    for (const socket of serverSockets) socket.destroy();
    await bounded(Promise.allSettled([...tasks]), 4000, 'BOUNDARY_HANDLERS_DRAIN');
    for (const server of [...servers]) await stop(server);
    await new Promise(resolve => setImmediate(resolve));
    cleaned = servers.size === 0 && serverSockets.size === 0 && clientSockets.size === 0 && tasks.size === 0 &&
      counts.handlers_started === counts.handlers_settled && counts.servers_started === counts.servers_closed;
    check(cleaned, 'BOUNDARY_OWNED_CLEANUP');
  } catch (error) { failure ??= code(error); }
  net.Socket.prototype.connect = originals.connect; pg.Client.prototype.connect = originals.pgConnect;
  pg.Client.prototype.end = originals.pgEnd; pg.Client.prototype.query = originals.pgQuery; globalThis.fetch = originals.fetch;
  guardsRestored = net.Socket.prototype.connect === originals.connect && pg.Client.prototype.connect === originals.pgConnect &&
    pg.Client.prototype.end === originals.pgEnd && pg.Client.prototype.query === originals.pgQuery && globalThis.fetch === originals.fetch;
}
if (serverFailure || counts.blocked_outbound_attempts || counts.provider_fetch_attempts || counts.pg_query_interceptions ||
  counts.pg_end_interceptions !== counts.pg_connect_interceptions || !guardsRestored) failure ??= 'BOUNDARY_SCOPE_OR_LIFECYCLE';
const notRun = IDS.filter(id => !results.some(result => result.id === id));
console.log(JSON.stringify({ results, not_run: notRun, failure, counts, truncation_reproduction: baseline,
  owned_servers_closed: cleaned, owned_handlers_remaining: tasks.size, owned_server_sockets_remaining: serverSockets.size,
  owned_client_sockets_remaining: clientSockets.size, test_interceptors_restored: guardsRestored,
  actual_database_connections: 0, external_target_requests: 0, application_enabled_for_real_service: false,
  pg_authentication_or_sql_verified: false, currentness_proven: false, authorization_granted: false, service_allowed: false }));
if (failure || notRun.length || results.some(result => result.status !== 'passed') || !cleaned) process.exitCode = 1;
