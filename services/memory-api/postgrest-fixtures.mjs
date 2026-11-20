/** TEST ONLY. Real PostgREST + fresh PG + private Unix-socket HTTPS forwarding fixture. Not a deployable ingress. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import net from 'node:net';
import http from 'node:http';
import https from 'node:https';
import dgram from 'node:dgram';
import { spawn, spawnSync } from 'node:child_process';
import { once } from 'node:events';
import { setTimeout as delay } from 'node:timers/promises';
import { randomBytes, createHash } from 'node:crypto';
import { syncBuiltinESMExports } from 'node:module';
import { startSyntheticCluster } from '../../contracts/postgres/cluster.mjs';
import { install as installCore } from '../../contracts/postgres/fixtures.mjs';
import { reset as resetRead, F, S, X, expectedA, visibleA } from '../../contracts/identity/read-api-fixtures.mjs';
import { RPC_READ_PROFILE as PROFILE, RPC_READ_LIMITS as LIMITS } from './rpc-backend.mjs';
export { F, S, expectedA, visibleA };

assert.equal(process.env.PI1_MEMORY_POSTGREST_TEST, 'fresh-ci-once', 'USE_GUARDED_POSTGREST_CI_LAUNCHER');
assert(!Object.keys(process.env).some(k => k.startsWith('PG') || k.startsWith('PGRST') || k === 'NODE_PG_FORCE_NATIVE'));
const binary = process.env.PI1_SYNTHETIC_POSTGREST_BINARY;
assert.equal(path.basename(binary ?? ''), 'postgrest');
assert(fs.lstatSync(binary).isFile()); fs.accessSync(binary, fs.constants.X_OK);

export const hostname = 'memory-postgrest.synthetic.invalid';
export const origin = 'https://' + hostname;
export const issuer = origin + '/auth/v1';
export const subjects = { a: F.id(9801), b: F.id(9802) };
export const clients = { a: F.id(9901), a2: F.id(9902), b: F.id(9903) };
export const apiKey = 'sb_publishable_synthetic_postgrest_only';
const encode = v => Buffer.from(JSON.stringify(v)).toString('base64url');
const gatewayKey = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign', 'verify']);
export const userKey = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign', 'verify']);
export const userPublicKey = { ...await crypto.subtle.exportKey('jwk', userKey.publicKey), kid: 'synthetic-user', alg: 'ES256', use: 'sig' };
const gatewayPublicKey = { ...await crypto.subtle.exportKey('jwk', gatewayKey.publicKey), kid: 'synthetic-gateway', alg: 'ES256', use: 'sig' };
async function sign(key, kid, claims) {
  const input = encode({ alg: 'ES256', typ: 'JWT', kid }) + '.' + encode(claims);
  return input + '.' + Buffer.from(await crypto.subtle.sign({ name: 'ECDSA', hash: 'SHA-256' }, key.privateKey, Buffer.from(input))).toString('base64url');
}
export async function gatewayToken(changes = {}, key = gatewayKey, kid = 'synthetic-gateway') {
  const now = Math.floor(Date.now() / 1000);
  return sign(key, kid, { role: PROFILE.gateway_role, aud: 'synthetic-rpc-gateway', iat: now - 2, exp: now + 300, ...changes });
}
export function assertion(changes = {}) {
  const now = Math.floor(Date.now() / 1000);
  return { issuer, subject: subjects.a, session_id: S.sessionA, issued_at: now - 2, expires_at: now + 240, ...changes };
}
export async function userToken(changes = {}) {
  const a = assertion();
  return sign(userKey, 'synthetic-user', { iss: issuer, sub: a.subject, session_id: a.session_id, iat: a.issued_at,
    exp: a.expires_at, aud: 'authenticated', role: 'authenticated', is_anonymous: false, aal: 'aal1', ...changes });
}
export function rpcBody(request, identity = assertion()) {
  return JSON.stringify({ p_profile: PROFILE.id, p_identity: identity, p_request: request });
}
export function rpcHeaders(token, extra = {}) {
  return { authorization: 'Bearer ' + token, 'content-profile': PROFILE.schema, 'accept-profile': PROFILE.schema,
    'content-type': 'application/json', accept: 'application/json', ...extra };
}

// Test-process tripwire only, not an OS firewall. PostgREST/PG are separate trusted processes.
// Only our fresh PG socket and two exact, owned HTTP/TLS Unix sockets can be connected/listened to.
const sockets = new Set(); let denials = 0;
const forbidden = () => { denials++; throw new Error('POSTGREST_SYNTHETIC_EXTERNAL_NETWORK_FORBIDDEN'); };
const connect = net.Socket.prototype.connect, listen = net.Server.prototype.listen;
function allowedSocket(p) {
  if (sockets.has(p)) return true;
  if (typeof p !== 'string' || path.basename(p) !== '.s.PGSQL.5432') return false;
  const root = path.dirname(path.dirname(p));
  if (path.dirname(root) !== os.tmpdir() || !/^pi14-[A-Za-z0-9]+$/.test(path.basename(root))) return false;
  try {
    for (const d of [root, path.dirname(p)]) { const s = fs.lstatSync(d); assert(s.isDirectory() && s.uid === process.getuid() && (s.mode & 0o777) === 0o700); }
    const m = fs.lstatSync(path.join(root, 'owned-by-this-run')); return m.isFile() && (m.mode & 0o777) === 0o600;
  } catch { return false; }
}
net.Socket.prototype.connect = function (...args) {
  const first = Array.isArray(args[0]) ? args[0][0] : args[0];
  const p = typeof first === 'string' ? first : first?.path;
  if (!allowedSocket(p)) return forbidden(); return connect.apply(this, args);
};
net.Server.prototype.listen = function (...args) {
  const first = Array.isArray(args[0]) ? args[0][0] : args[0];
  const p = typeof first === 'string' ? first : first?.path;
  if (!sockets.has(p)) return forbidden(); return listen.apply(this, args);
};
dgram.createSocket = forbidden; globalThis.fetch = forbidden;
if ('WebSocket' in globalThis) globalThis.WebSocket = class { constructor() { forbidden(); } };
syncBuiltinESMExports();
export const networkDenials = () => denials;

/** Collect REAL, complete HTTP bytes. Never fabricates an SQL result or repairs an incomplete reply. */
export function wire(socket, { secure = false, ca, servername = hostname, method = 'POST', target = '/rpc/read_dispatch', headers = {}, body = '', signal } = {}) {
  assert(sockets.has(socket));
  return new Promise((resolve, reject) => {
    let settled = false;
    const fail = () => { if (!settled) { settled = true; reject(new Error('SYNTHETIC_HTTP_UNAVAILABLE')); } };
    const request = (secure ? https : http).request({ socketPath: socket, hostname, servername, path: target, method,
      ca, rejectUnauthorized: true, agent: false, signal,
      headers: Array.isArray(headers) ? headers : { host: hostname, ...headers } }, response => {
      const chunks = []; let size = 0;
      response.on('data', chunk => { size += chunk.length; if (size > LIMITS.response_bytes + 4096) { response.destroy(); fail(); } else chunks.push(chunk); });
      response.on('aborted', fail); response.on('error', fail);
      response.on('end', () => {
        if (settled) return;
        if (!response.complete) return fail();
        settled = true; resolve({ status: response.statusCode, headers: response.headers, bytes: Buffer.concat(chunks), complete: true });
      });
    });
    request.on('error', fail); request.setTimeout(9000, () => { request.destroy(); fail(); });
    request.end(body);
  });
}

export async function start() {
  const cluster = await startSyntheticCluster();
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'pgrst-')); fs.chmodSync(dir, 0o700);
  const identity = fs.lstatSync(dir), marker = randomBytes(24).toString('hex'), markerPath = path.join(dir, 'owned-by-pgrst-test');
  fs.writeFileSync(markerPath, marker, { mode: 0o600, flag: 'wx' });
  const pgrstSocket = path.join(dir, 'rpc.sock'), ingressSocket = path.join(dir, 'tls.sock');
  sockets.add(pgrstSocket); sockets.add(ingressSocket);
  const password = randomBytes(24).toString('hex'); let server, ingress, closed = false;
  const traces = [], controls = { dropReply: false };
  async function close() {
    if (closed) return;
    if (ingress) { ingress.closeAllConnections(); await new Promise(resolve => ingress.close(resolve)); }
    if (server?.pid && server.exitCode === null && server.signalCode === null) {
      server.kill('SIGTERM');
      const stopped = await Promise.race([once(server, 'exit').then(() => true), delay(8000, undefined, { ref: false }).then(() => false)]);
      assert(stopped, 'POSTGREST_PROCESS_DID_NOT_STOP');
    }
    await cluster.stop();
    const now = fs.lstatSync(dir); assert(now.isDirectory() && now.ino === identity.ino && now.dev === identity.dev);
    assert.equal(fs.readFileSync(markerPath, 'utf8'), marker); fs.rmSync(dir, { recursive: true });
    sockets.delete(pgrstSocket); sockets.delete(ingressSocket); closed = true;
  }
  try {
    await installCore(cluster);
    for (const name of ['identity_fixture.sql', 'read_api_fixture.sql']) await cluster.admin.query(fs.readFileSync(new URL('../../contracts/identity/sql/' + name, import.meta.url), 'utf8'));
    await cluster.admin.query("SET pi1.memory_rpc_fixture='fresh-synthetic-only'");
    await cluster.admin.query(fs.readFileSync(new URL('./sql/read-fixture.sql', import.meta.url), 'utf8'));
    await cluster.admin.query("ALTER ROLE authenticator LOGIN PASSWORD '" + password + "'");
    const env = { PATH: '/usr/bin:/bin', HOME: dir, TMPDIR: dir, LANG: 'C', LC_ALL: 'C', TZ: 'UTC',
      PGRST_DB_URI: 'postgresql://authenticator:' + password + '@/postgres?host=' + encodeURIComponent(cluster.admin.connectionParameters.host) + '&port=5432',
      PGRST_DB_SCHEMAS: PROFILE.schema, PGRST_DB_EXTRA_SEARCH_PATH: '', PGRST_DB_CONFIG: 'false',
      PGRST_DB_CHANNEL_ENABLED: 'false', PGRST_DB_POOL: '1', PGRST_DB_POOL_MAX_IDLETIME: '300', PGRST_DB_POOL_MAX_LIFETIME: '600',
      PGRST_DB_TX_END: 'commit', PGRST_JWT_SECRET: JSON.stringify({ keys: [gatewayPublicKey] }),
      PGRST_JWT_AUD: 'synthetic-rpc-gateway', PGRST_JWT_CACHE_MAX_ENTRIES: '0',
      PGRST_SERVER_UNIX_SOCKET: pgrstSocket, PGRST_SERVER_UNIX_SOCKET_MODE: '600', PGRST_LOG_LEVEL: 'crit' };
    const version = spawnSync(binary, ['--version'], { env, encoding: 'utf8', timeout: 10000 });
    assert.equal(version.status, 0, 'POSTGREST_VERSION_COMMAND_FAILED'); assert.match(version.stdout, /^PostgREST 14\.18(?:\s|$)/i);
    server = spawn(binary, [], { env, stdio: ['ignore', 'pipe', 'pipe'] });
    let spawnFailed = false; server.on('error', () => { spawnFailed = true; }); server.stdout.resume(); server.stderr.resume();
    const readyToken = await gatewayToken(); let ready = false, readinessProbes = 0;
    for (let n = 0; n < 150; n++) {
      assert(!spawnFailed && server.exitCode === null && server.signalCode === null, 'POSTGREST_START_FAILED');
      if (fs.existsSync(pgrstSocket)) {
        const st = fs.lstatSync(pgrstSocket); assert(st.isSocket() && st.uid === process.getuid() && (st.mode & 0o777) === 0o600);
        readinessProbes++;
        const r = await wire(pgrstSocket, { method: 'OPTIONS', headers: rpcHeaders(readyToken) });
        if ([200, 204].includes(r.status)) { ready = true; break; }
      }
      await delay(50);
    }
    assert(ready, 'POSTGREST_SCHEMA_NOT_READY');
    const keyFile = path.join(dir, 'tls.key'), certFile = path.join(dir, 'tls.pem');
    const cert = spawnSync('/usr/bin/openssl', ['req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-keyout', keyFile,
      '-out', certFile, '-subj', '/CN=' + hostname, '-addext', 'subjectAltName=DNS:' + hostname, '-days', '1', '-sha256'],
    { env: { PATH: '/usr/bin:/bin', HOME: dir, TMPDIR: dir, LANG: 'C' }, encoding: 'utf8', timeout: 10000 });
    assert.equal(cert.status, 0, 'SYNTHETIC_CERT_GENERATION_FAILED'); fs.chmodSync(keyFile, 0o600); fs.chmodSync(certFile, 0o600);
    const ca = fs.readFileSync(certFile);
    ingress = https.createServer({ key: fs.readFileSync(keyFile), cert: ca, minVersion: 'TLSv1.2', maxHeaderSize: 8192, requestTimeout: 10000, headersTimeout: 10000 }, async (req, res) => {
      const reject = status => { req.resume(); res.writeHead(status, { 'content-length': '0', 'cache-control': 'no-store', connection: 'close' }); res.end(); };
      if (req.method !== 'POST') return reject(405);
      if (req.url !== PROFILE.path) return reject(404);
      const allowed = ['host', 'connection', 'authorization', 'apikey', 'content-profile', 'content-type', 'content-length', 'accept', 'accept-encoding', 'x-client-info'];
      const seen = new Set();
      for (let i = 0; i < req.rawHeaders.length; i += 2) {
        const h = req.rawHeaders[i].toLowerCase(); if (!allowed.includes(h) || seen.has(h)) return reject(400); seen.add(h);
      }
      const h = req.headers;
      if (h.host !== hostname || h['content-profile'] !== PROFILE.schema || h['content-type'] !== 'application/json'
        || h.accept !== 'application/json' || h.apikey !== apiKey || !/^Bearer [A-Za-z0-9_.-]+$/.test(h.authorization ?? '')
        || !/^[1-9][0-9]{0,5}$/.test(h['content-length'] ?? '') || Number(h['content-length']) > LIMITS.rpc_request_bytes) return reject(400);
      try {
        const chunks = []; let received = 0;
        for await (const chunk of req) { received += chunk.length; if (received > LIMITS.rpc_request_bytes) return reject(413); chunks.push(chunk); }
        if (!req.complete || received !== Number(h['content-length'])) return reject(400);
        const upstream = await wire(pgrstSocket, { headers: rpcHeaders(h.authorization.slice(7)), body: Buffer.concat(chunks) });
        traces.push({ status: upstream.status, complete: upstream.complete, content_type: upstream.headers['content-type'],
          cache_control: upstream.headers['cache-control'] ?? null, preference_applied: upstream.headers['preference-applied'] ?? null });
        if (controls.dropReply) { controls.dropReply = false; res.destroy(); return; } // Explicit AFTER-HTTP-COMMIT fault injection.
        const headers = { ...upstream.headers, 'content-length': String(upstream.bytes.length), connection: 'close' };
        delete headers['transfer-encoding']; res.writeHead(upstream.status, headers); res.end(upstream.bytes);
      } catch { if (!res.headersSent && !res.destroyed) reject(502); else res.destroy(); }
    });
    ingress.on('tlsClientError', () => {}); ingress.on('clientError', (_e, socket) => socket.destroy());
    await new Promise((resolve, reject) => { ingress.once('error', reject); ingress.listen(ingressSocket, resolve); }); fs.chmodSync(ingressSocket, 0o600);
    const fetch = async (url, init) => {
      assert.equal(url, origin + PROFILE.path); assert.equal(init.method, 'POST'); assert.equal(init.redirect, 'error');
      const r = await wire(ingressSocket, { secure: true, ca, target: PROFILE.path, headers: Object.fromEntries(new Headers(init.headers)), body: init.body, signal: init.signal });
      const response = new Response(r.bytes, { status: r.status, headers: r.headers });
      // Logical fixed HTTPS origin over an owned Unix socket, with real CA + hostname verification.
      Object.defineProperty(response, 'url', { value: url }); return response;
    };
    return { cluster, close, fetch, traces, controls, ca, pgrstSocket, ingressSocket,
      metadata: { postgrest: version.stdout.trim(), binary_sha256: createHash('sha256').update(fs.readFileSync(binary)).digest('hex'),
        engine: cluster.engine, ...cluster.settings, db_pool: 1, db_tx_end: 'commit', db_config: false,
        anonymous_role: null, jwt_algorithm: 'ES256', readiness_probes: readinessProbes, transport: 'real HTTPS and HTTP over private Unix sockets', cloud_database: false } };
  } catch (error) { await close(); throw error; }
}

export async function reset(db) {
  // Same explicit enrollment as the SQL slice; do not import its in-process bridge/tripwire or alter old fixtures.
  const a = db.cluster.admin; await resetRead(db.cluster); db.traces.length = 0; db.controls.dropReply = false;
  await a.query('INSERT INTO pi15_control.identities VALUES ($1,$2,$3),($1,$4,$5)', [issuer, subjects.a, F.ownerA, subjects.b, F.ownerB]);
  for (const [sub, sid, owner, actor, dest] of [[subjects.a, S.sessionA, F.ownerA, F.actorA, F.local],
    [subjects.a, S.sessionA2, F.ownerA, F.actorA2, F.local], [subjects.a, X.sameActorSession, F.ownerA, F.actorA, F.local],
    [subjects.b, S.sessionB, F.ownerB, F.actorB, F.bLocal]]) {
    await a.query("INSERT INTO pi15_control.sessions VALUES ($1,$2,$3,$4,$5,1,$6,'active',clock_timestamp()+interval '1 hour')", [issuer, sub, sid, owner, actor, dest]);
  }
  for (const [owner, cid, actor, dest] of [[F.ownerA, clients.a, F.actorA, F.local], [F.ownerA, clients.a2, F.actorA2, F.local], [F.ownerB, clients.b, F.actorB, F.bLocal]]) {
    await a.query("INSERT INTO pi1_memory_rpc_control_v1.clients VALUES ($1,$2,$3,$4,'active',1)", [owner, cid, actor, dest]);
  }
  for (const [sub, sid, owner, cid] of [[subjects.a, S.sessionA, F.ownerA, clients.a], [subjects.a, S.sessionA2, F.ownerA, clients.a2],
    [subjects.a, X.sameActorSession, F.ownerA, clients.a], [subjects.b, S.sessionB, F.ownerB, clients.b]]) {
    await a.query('INSERT INTO pi1_memory_rpc_control_v1.session_clients VALUES ($1,$2,$3,$4,$5,1)', [issuer, sub, sid, owner, cid]);
  }
  for (const owner of [F.ownerA, F.ownerB]) await a.query("INSERT INTO pi1_memory_rpc_control_v1.authorities VALUES ($1,$2,gen_random_uuid(),1,'synthetic_only')", [owner, issuer]);
}
