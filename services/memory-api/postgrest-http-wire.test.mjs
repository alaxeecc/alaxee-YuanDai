/** No database/PostgREST/TLS claim: exercise ONLY the integration fixture's HTTP wire on one private Unix socket. */
import { test as nodeTest, before, after } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import http from 'node:http';
import net from 'node:net';
import { randomBytes } from 'node:crypto';
import { createSyntheticHttpWire } from './postgrest-http-wire.mjs';

const test = (name, fn) => nodeTest(name, { timeout: 2000 }, fn);
const hostname = 'memory-wire.synthetic.invalid', limit = 128, payload = 'probe';
const ownedSockets = new Set(), connections = new Set();
const connect = net.Socket.prototype.connect, listen = net.Server.prototype.listen;
let denials = 0, requests = 0, parserErrors = 0, server, dir, identity, marker, markerPath, socket, wire;
const seen = [];
function socketPath(args) {
  const first = Array.isArray(args[0]) ? args[0][0] : args[0];
  return typeof first === 'string' ? first : first?.path;
}
function allow(args) {
  if (!ownedSockets.has(socketPath(args))) { denials++; throw new Error('HTTP_COMPONENT_NON_OWNED_NETWORK_FORBIDDEN'); }
}
net.Socket.prototype.connect = function (...args) { allow(args); return connect.apply(this, args); };
net.Server.prototype.listen = function (...args) { allow(args); return listen.apply(this, args); };

before(async () => {
  dir = fs.mkdtempSync(path.join(os.tmpdir(), 'mpg-http-')); fs.chmodSync(dir, 0o700);
  identity = fs.lstatSync(dir); marker = randomBytes(24).toString('hex'); markerPath = path.join(dir, 'owned-by-http-component');
  fs.writeFileSync(markerPath, marker, { mode: 0o600, flag: 'wx' });
  socket = path.join(dir, 'wire.sock'); ownedSockets.add(socket);
  wire = createSyntheticHttpWire({ sockets: ownedSockets, hostname, maxResponseBytes: limit });
  server = http.createServer(async (req, res) => {
    requests++;
    const names = req.rawHeaders.filter((_v, i) => i % 2 === 0).map(v => v.toLowerCase());
    seen.push({ host: req.headers.host, hostCount: names.filter(v => v === 'host').length,
      profiles: names.filter(v => v === 'content-profile').length });
    for await (const _chunk of req) { /* Consume the complete, synthetic probe body. */ }
    if (req.url === '/truncated') { res.writeHead(200, { 'content-length': '9', connection: 'close' }); res.end('x'); return; }
    if (req.url === '/oversized') { res.writeHead(200, { 'content-length': String(limit + 1), connection: 'close' }); res.end('x'.repeat(limit + 1)); return; }
    const valid = req.headers.host === hostname && names.filter(v => v === 'host').length === 1
      && names.filter(v => v === 'content-profile').length === 1;
    const reply = valid ? 'owned-http-probe-ok' : '';
    res.writeHead(valid ? 200 : 400, { 'content-length': String(Buffer.byteLength(reply)), connection: 'close' }); res.end(reply);
  });
  server.on('connection', s => { connections.add(s); s.once('close', () => connections.delete(s)); });
  server.on('clientError', (_error, s) => { parserErrors++; s.end('HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\nConnection: close\r\n\r\n'); });
  await new Promise((resolve, reject) => { server.once('error', reject); server.listen(socket, resolve); }); fs.chmodSync(socket, 0o600);
  const st = fs.lstatSync(socket); assert(st.isSocket() && st.uid === process.getuid() && (st.mode & 0o777) === 0o600);
});
after(async () => {
  let cleaned = false;
  try {
    if (server?.listening) await new Promise((resolve, reject) => { server.close(e => e ? reject(e) : resolve()); server.closeAllConnections(); });
    await new Promise(setImmediate); assert.equal(connections.size, 0);
    if (dir) {
      const st = fs.lstatSync(dir); assert(st.isDirectory() && st.uid === process.getuid() && st.dev === identity.dev && st.ino === identity.ino && (st.mode & 0o777) === 0o700);
      const ms = fs.lstatSync(markerPath); assert(ms.isFile() && ms.uid === process.getuid() && (ms.mode & 0o777) === 0o600);
      assert.equal(fs.readFileSync(markerPath, 'utf8'), marker); assert.deepEqual(fs.readdirSync(dir), ['owned-by-http-component']);
      fs.rmSync(dir, { recursive: true }); cleaned = true;
    }
    assert.equal(denials, 0);
  } finally {
    net.Socket.prototype.connect = connect; net.Server.prototype.listen = listen; ownedSockets.clear();
    console.log('POSTGREST_HTTP_COMPONENT_CLEANUP ' + JSON.stringify({ cleanup_confirmed: cleaned, connections: connections.size,
      network_denials: denials, parser_errors: parserErrors, database_started: false, postgrest_started: false, tls_tested: false }));
  }
});
const headers = () => ['Content-Profile', 'synthetic-profile', 'Content-Type', 'text/plain', 'Content-Length', String(Buffer.byteLength(payload))];

test('H01 raw header arrays receive one Host and a valid request reaches the handler', async () => {
  const h = headers(), snapshot = h.slice(), n = requests;
  const out = await wire(socket, { headers: h, body: payload });
  assert.equal(out.status, 200); assert.equal(out.complete, true); assert.equal(out.bytes.toString(), 'owned-http-probe-ok');
  assert.equal(requests, n + 1); assert.deepEqual(seen.at(-1), { host: hostname, hostCount: 1, profiles: 1 }); assert.deepEqual(h, snapshot);
});

test('H02 explicit mixed-case Host is preserved, and duplicate profiles reach the handler before rejection', async () => {
  const h = ['hOsT', hostname, ...headers()], snapshot = h.slice(), n = requests;
  assert.equal((await wire(socket, { headers: h, body: payload })).status, 200);
  assert.deepEqual(h, snapshot); assert.deepEqual(seen.at(-1), { host: hostname, hostCount: 1, profiles: 1 });
  const out = await wire(socket, { headers: [...h, 'content-PROFILE', 'synthetic-profile'], body: payload });
  assert.equal(out.status, 400); assert.equal(out.complete, true); assert.equal(requests, n + 2);
  assert.deepEqual(seen.at(-1), { host: hostname, hostCount: 1, profiles: 2 });
  assert.equal(parserErrors, 0); // A parser-level missing-Host failure must not satisfy the duplicate test.
});

test('H03 extraction preserves refusal of incomplete or over-budget HTTP responses', async () => {
  for (const target of ['/truncated', '/oversized']) await assert.rejects(wire(socket, { target, headers: { 'content-length': String(payload.length) }, body: payload }),
    { message: 'SYNTHETIC_HTTP_UNAVAILABLE' });
});

test('H04 a socket outside the owned allowlist is refused before any request', () => {
  const n = requests;
  assert.throws(() => wire(path.join(dir, 'not-allowed.sock')), assert.AssertionError); assert.equal(requests, n); assert.equal(denials, 0);
});
