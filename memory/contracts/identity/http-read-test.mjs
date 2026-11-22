import test, { before, beforeEach, afterEach, after } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import net from 'node:net';
import { once } from 'node:events';
import { setTimeout as delay, setImmediate as turn } from 'node:timers/promises';
import { randomBytes } from 'node:crypto';
import { SignJWT, exportJWK, generateKeyPair } from 'jose';
import { startSyntheticCluster } from '../postgres/cluster.mjs';
import { contextA, withAdmin } from '../postgres/fixtures.mjs';
import { manifest, validateRequest, validateResponse, validateExchange } from '../memory-api/validate.mjs';
import { request as contractRequest } from '../memory-api/raw-json/fixtures.mjs';
import { audience, requestContextA2, requestContextB } from './fixtures.mjs';
import { F, S, X, issuer, claims, install, reset, request, search, expectedA, visibleA, logicalState } from './read-api-fixtures.mjs';
import { createReadHttpServer, HTTP_LIMITS } from './http-read-server.mjs';

const authority = 'memory.synthetic.invalid', endpoint = '/memory/v0.1/dispatch';
const keyHeader = { alg: 'ES256', kid: 'pi112-ephemeral', typ: 'JWT' };
const encode = r => Buffer.from(JSON.stringify(r));
const deferred = () => { let resolve; const promise = new Promise(r => { resolve = r; }); return { promise, resolve }; };
let cluster, pool, keys, rogue, publicJWKS, directory, directoryIdentity, marker, serial = 0, leases = 0;
const servers = new Set(), serverSockets = new Set(), clients = new Set(), work = new Set(), gates = new Set(), intervals = new Set();
const credential = async (c = claims(), key = keys.privateKey) => 'Bearer ' + await new SignJWT(c).setProtectedHeader(keyHeader).sign(key);
function trusted(connect) { return { issuer, audience, publicJWKS, connect }; }
async function server(policy = {}, options = {}) {
  const transport = createReadHttpServer(trusted(async () => {
    leases++;
    const done = deferred(); work.add(done.promise);
    try {
      const client = await (options.connect ? options.connect() : pool.connect()), release = client.release;
      client.release = (...args) => { try { return release(...args); } finally { work.delete(done.promise); done.resolve(); } };
      return client;
    } catch (e) { work.delete(done.promise); done.resolve(); throw e; }
  }), { authority, ...policy });
  assert.equal(transport.listening, false); assert.equal(transport.address(), null);
  transport.on('connection', socket => { serverSockets.add(socket); socket.once('close', () => serverSockets.delete(socket)); });
  const socketPath = path.join(directory, 's' + ++serial);
  await new Promise((resolve, reject) => {
    transport.once('error', reject);
    transport.listen(socketPath, () => { transport.off('error', reject); fs.chmodSync(socketPath, 0o600); resolve(); });
  });
  assert.equal(typeof transport.address(), 'string'); assert.equal(transport.address(), socketPath);
  servers.add(transport); return transport;
}
function observe(transport) {
  const found = deferred();
  transport.once('request', (req, res) => {
    const firstData = deferred(), closed = deferred(), finished = deferred(), sizes = [];
    req.on('data', b => { sizes.push(b.length); firstData.resolve(); });
    res.once('close', () => closed.resolve()); res.once('finish', () => finished.resolve());
    found.resolve({ req, res, sizes, firstData: firstData.promise, closed: closed.promise, finished: finished.promise });
  });
  return found.promise;
}
async function open(transport, { paused = false, safetyMs = 3000 } = {}) {
  const socket = net.createConnection({ path: transport.address() }), chunks = [], done = deferred();
  let timedOut = false, networkError = null, received = 0;
  const timer = setTimeout(() => { timedOut = true; socket.destroy(); }, safetyMs);
  socket.on('data', b => { received += b.length; assert(received <= 2 * 1048576, 'SYNTHETIC_CLIENT_OUTPUT_BUDGET'); chunks.push(b); });
  socket.on('error', e => { networkError = e.code ?? 'NETWORK_ERROR'; });
  socket.once('close', () => { clearTimeout(timer); clients.delete(socket); done.resolve({ raw: Buffer.concat(chunks), timedOut, networkError }); });
  clients.add(socket); await once(socket, 'connect'); if (paused) socket.pause();
  return { socket, done: done.promise };
}
function frame(input, authorization, options = {}) {
  const { method = 'POST', target = endpoint, version = '1.1', host = authority, type = 'application/json',
    length = input.length, connection = 'close', extra = [] } = options;
  const fields = [...(host === null ? [] : [['Host', host]]), ...(type === null ? [] : [['Content-Type', type]]),
    ...(length === null ? [] : [['Content-Length', String(length)]]), ...(authorization === undefined ? [] : [['Authorization', authorization]]),
    ...(connection === null ? [] : [['Connection', connection]]), ...extra];
  return Buffer.concat([Buffer.from(`${method} ${target} HTTP/${version}\r\n` + fields.map(([k, v]) => `${k}: ${v}\r\n`).join('') + '\r\n'), input]);
}
function wire(result) {
  assert.equal(result.timedOut, false, 'CLIENT_SAFETY_TIMEOUT_NOT_SERVER_RESULT');
  const end = result.raw.indexOf('\r\n\r\n');
  if (end < 0) return { complete: false, raw: result.raw, bytes: Buffer.alloc(0) };
  const lines = result.raw.subarray(0, end).toString('ascii').split('\r\n'), status = /^HTTP\/1\.1 (\d{3}) [\x20-\x7e]+$/.exec(lines.shift());
  assert(status, 'HTTP_STATUS_LINE_INVALID'); const fields = {};
  for (const line of lines) { const at = line.indexOf(':'); assert(at > 0); const k = line.slice(0, at).toLowerCase(); assert(!Object.hasOwn(fields, k)); fields[k] = line.slice(at + 1).trim(); }
  const bytes = result.raw.subarray(end + 4), complete = /^[0-9]+$/.test(fields['content-length']) && Number(fields['content-length']) === bytes.length;
  return { status: Number(status[1]), headers: fields, bytes, complete, raw: result.raw, json: complete ? JSON.parse(bytes.toString('utf8')) : null };
}
function complete(result) {
  const out = wire(result); assert.equal(out.complete, true, 'WHOLE_HTTP_RESPONSE_REQUIRED'); assert.equal(validateResponse(out.json).valid, true);
  assert.equal(out.headers['content-type'], 'application/json; charset=utf-8'); assert.equal(out.headers['cache-control'], 'no-store');
  assert.equal(out.headers.pragma, 'no-cache'); assert.equal(out.headers['x-content-type-options'], 'nosniff'); assert.equal(out.headers.connection, 'close');
  assert.equal(out.headers['transfer-encoding'], undefined); assert.equal(out.headers['content-encoding'], undefined); assert.equal(out.headers['set-cookie'], undefined);
  assert.equal(out.headers['access-control-allow-origin'], undefined); assert.equal(out.headers.date, undefined); return out;
}
function rejected(r, result, code) {
  const out = complete(result); assert.equal(out.status, manifest.error_http_status[code]);
  assert.deepEqual(out.json, { api_version: '0.1', request_id: r?.request_id ?? null, operation: r?.operation ?? null,
    status: 'error', error: { code, retryable: ['UNAVAILABLE', 'BUSY'].includes(code) } });
  if (r) assert.equal(validateExchange(r, out.json).valid, true);
  if (code === 'UNAUTHENTICATED') assert.equal(out.headers['www-authenticate'], 'Bearer'); return out;
}
function success(r, result) {
  const out = complete(result); assert.equal(out.status, 200); assert.equal(out.json.status, 'ok');
  assert.equal(validateExchange(r, out.json).valid, true); return out.json.data;
}
async function exchange(transport, input, authorization, options) {
  const c = await open(transport); c.socket.write(frame(input, authorization, options)); return c.done;
}
async function read(transport, r = request(), authorization) {
  return exchange(transport, encode(r), authorization ?? await credential());
}
function gated() {
  const entered = deferred(), unblock = deferred(), released = deferred(); gates.add(unblock.resolve);
  return { entered: entered.promise, released: released.promise,
    resume() { unblock.resolve(); gates.delete(unblock.resolve); },
    async connect() {
      entered.resolve(); await unblock.promise;
      const client = await pool.connect(), release = client.release;
      client.release = (...args) => { try { return release(...args); } finally { released.resolve(); } };
      return client;
    } };
}
async function noBindings() {
  for (const table of ['pi14_fixture.bindings', 'pi15_control.bound_sessions']) {
    assert.equal((await cluster.admin.query(`SELECT count(*)::integer AS n FROM ${table} WHERE session_login='pi15_gateway'`)).rows[0].n, 0, 'REQUEST_BINDING_LEAK');
  }
}
async function revokeSession() { await cluster.admin.query("UPDATE pi15_control.sessions SET state='revoked' WHERE issuer=$1 AND subject=$2 AND session_id=$3", [issuer, S.subjectA, S.sessionA]); }
before(async () => {
  assert.equal(process.env.PI14_SQL_CONTROL, undefined);
  directory = fs.mkdtempSync(path.join(os.tmpdir(), 'pi112-http-')); fs.chmodSync(directory, 0o700); directoryIdentity = fs.lstatSync(directory); marker = randomBytes(24).toString('hex');
  fs.writeFileSync(path.join(directory, 'owned-by-this-run'), marker, { flag: 'wx', mode: 0o600 });
  cluster = await startSyntheticCluster(); pool = await install(cluster);
  keys = await generateKeyPair('ES256'); rogue = await generateKeyPair('ES256');
  publicJWKS = { keys: [{ ...await exportJWK(keys.publicKey), kid: keyHeader.kid, alg: 'ES256', use: 'sig' }] };
  console.log('PI112_META ' + JSON.stringify({ engine: cluster.engine, ...cluster.settings, jose: '6.2.17',
    transport: 'actual HTTP/1.1 over owned 0700-directory Unix sockets, no TCP/public listener',
    entry: 'Node parser -> bounded raw collector -> ES256 -> registered current identity/Grant -> controlled PostgreSQL -> complete JSON wire',
    fixtures: 'synthetic only; no real Auth, browser/client/device/model or companion experience',
    controlled_fault: 'H32 holds outbound Writable callbacks; H39/H40 block the event loop for 300 ms at release/parser/body events. These are deliberate faults, not natural backpressure, delivery acknowledgment or a performance benchmark.',
    gateway_is_trusted: true }));
});
beforeEach(async () => { await reset(cluster); leases = 0; });
afterEach(async () => {
  for (const interval of intervals) clearInterval(interval); intervals.clear();
  for (const resume of gates) resume(); gates.clear();
  for (const socket of clients) socket.destroy();
  for (const socket of serverSockets) socket.destroy();
  await Promise.all([...servers].map(s => new Promise((resolve, reject) => s.close(e => e ? reject(e) : resolve())))); servers.clear();
  await turn(); await Promise.all([...work]); await turn(); await noBindings();
});
after(async () => {
  try { if (pool) await pool.end(); } finally {
    try { if (cluster) await cluster.stop(); } finally {
      if (directory) {
        const s = fs.lstatSync(directory); assert(s.isDirectory() && s.ino === directoryIdentity.ino && s.dev === directoryIdentity.dev);
        assert.equal(fs.readFileSync(path.join(directory, 'owned-by-this-run'), 'utf8'), marker); fs.rmSync(directory, { recursive: true });
      }
    }
  }
});

test('H01 actual HTTP get returns a complete stored Record and explicit noncacheable framing', async () => {
  const s = await server(), r = request(); assert.deepEqual(success(r, await read(s, r)).item, expectedA()); assert.equal(leases, 1);
});

test('H02 actual HTTP search pages preserve authorized whole Records and opaque continuation', async () => {
  const s = await server(), items = []; let cursor = null, pages = 0;
  do {
    const r = search({ cursor, requestId: F.id(950 + pages) }), data = success(r, await read(s, r));
    items.push(...data.items); cursor = data.next_cursor; assert(++pages <= 10);
  } while (cursor !== null);
  assert.deepEqual(items.map(i => i.record_id), visibleA); assert.equal(pages, 3); assert(items.every(i => i.owner_id === F.ownerA));
});

test('H03 missing or invalid independent Authorization cannot acquire a database lease', async () => {
  const s = await server(), r = request();
  for (const auth of [undefined, '', 'Basic synthetic', 'Bearer a.b.c']) rejected(r, await exchange(s, encode(r), auth), 'UNAUTHENTICATED');
  assert.equal(leases, 0);
});

test('H04 tampered signatures and body authority claims cannot impersonate a registered identity', async () => {
  const s = await server(), r = request(), auth = await credential(), parts = auth.slice(7).split('.');
  parts[1] = encode(claims({ subject: S.subjectB, session: S.sessionB })).toString('base64url');
  for (const bad of ['Bearer ' + parts.join('.'), await credential(claims(), rogue.privateKey)]) rejected(r, await exchange(s, encode(r), bad), 'UNAUTHENTICATED');
  for (const mutate of [r => { r.authorization = auth; }, r => { r.owner_id = F.ownerB; }, r => { r.context.actor_id = F.actorB; }]) {
    const input = request(); mutate(input); rejected(null, await exchange(s, encode(input), auth), 'INVALID_REQUEST');
  }
  assert.equal(leases, 0);
});

test('H05 revoked but unexpired sessions cannot get search or continue over HTTP', async () => {
  const s = await server(), auth = await credential(), first = search(), cursor = success(first, await read(s, first, auth)).next_cursor;
  assert.notEqual(cursor, null); await revokeSession();
  for (const r of [request(), search(), search({ cursor })]) rejected(r, await read(s, r, auth), 'UNAUTHENTICATED');
});

test('H06 Owner isolation hides foreign IDs but permits a genuinely authorized other Owner', async () => {
  const s = await server();
  for (const record of [F.itemB, F.other]) { const r = request({ record }); rejected(r, await read(s, r), 'NOT_FOUND'); }
  const b = request({ context: requestContextB, record: F.itemB }), auth = await credential(claims({ subject: S.subjectB, session: S.sessionB }));
  assert.equal(success(b, await read(s, b, auth)).item.owner_id, F.ownerB);
  rejected(request(), await read(s, request(), auth), 'FORBIDDEN');
  const empty = search({ query: 'no synthetic title matches this' }); assert.deepEqual(success(empty, await read(s, empty)), { items: [], next_cursor: null });
});

test('H07 a cursor cannot be borrowed across Owner Actor session or query and maps to HTTP conflict', async () => {
  const s = await server();
  await cluster.admin.query('UPDATE pi14_core.principals b SET policy_epoch=a.policy_epoch,data_epoch=a.data_epoch FROM pi14_core.principals a WHERE a.owner_id=$1 AND b.owner_id=$2', [F.ownerA, F.ownerB]);
  const first = search(), cursor = success(first, await read(s, first)).next_cursor;
  for (const [options, c] of [[{ context: requestContextB }, claims({ subject: S.subjectB, session: S.sessionB })],
    [{ context: requestContextA2 }, claims({ session: S.sessionA2 })], [{}, claims({ session: X.sameActorSession })], [{ query: 'Read' }, claims()]]) {
    const r = search({ ...options, cursor }); rejected(r, await read(s, r, await credential(c)), 'STALE_CURSOR');
  }
});

test('H08 revocation while the actual HTTP body is buffered is checked only at framed EOF', async () => {
  const s = await server(), r = request(), bytes = encode(r), auth = await credential(), observed = observe(s), c = await open(s);
  c.socket.write(frame(bytes.subarray(0, -1), auth, { length: bytes.length })); const o = await observed; await o.firstData; assert.equal(leases, 0);
  await revokeSession(); c.socket.write(bytes.subarray(-1)); rejected(r, await c.done, 'UNAUTHENTICATED'); assert.equal(leases, 1);
});

test('H09 a Grant revoked before actual body completion cannot publish a buffered search', async () => {
  const s = await server(), r = search(), bytes = encode(r), observed = observe(s), c = await open(s);
  c.socket.write(frame(bytes.subarray(0, -1), await credential(), { length: bytes.length })); const o = await observed; await o.firstData;
  await cluster.admin.query("UPDATE pi14_core.grants SET state='revoked' WHERE grant_id=$1", [F.grantA]);
  c.socket.write(bytes.subarray(-1)); rejected(r, await c.done, 'FORBIDDEN'); assert.equal(leases, 1);
});

test('H10 all nine other valid operations stay disabled without writes or governance changes', async () => {
  const s = await server(), auth = await credential(), before = await logicalState(cluster); let n = 0;
  for (const operation of Object.keys(manifest.operations)) if (!['knowledge.get', 'knowledge.search'].includes(operation)) {
    const r = contractRequest(operation); assert.equal(validateRequest(r).valid, true); rejected(r, await exchange(s, encode(r), auth), 'INVALID_REQUEST'); n++;
  }
  assert.equal(n, 9); assert.equal(leases, 0); assert.deepEqual(await logicalState(cluster), before);
});

test('H11 duplicate and escaped duplicate JSON keys fail uncorrelated before authentication', async () => {
  const s = await server(), text = JSON.stringify(request()), auth = await credential();
  for (const bytes of [text.replace('"operation":', '"operation":"knowledge.search","operation":'),
    text.replace('"operation":', '"\\u006fperation":"knowledge.get","operation":')]) rejected(null, await exchange(s, Buffer.from(bytes), auth), 'INVALID_REQUEST');
  assert.equal(leases, 0);
});

test('H12 bad UTF8 malformed JSON and silently rounded numeric spellings never read a prefix', async () => {
  const s = await server(), text = JSON.stringify(search()), auth = await credential();
  for (const bytes of [Buffer.from([0xc3, 0x28]), Buffer.from(text + '{}'), Buffer.from(text.slice(0, -1)), Buffer.from(text.replace('"limit":2', '"limit":2.0000000000000001'))]) {
    rejected(null, await exchange(s, bytes, auth), 'INVALID_REQUEST');
  }
  assert.equal(leases, 0);
});

test('H13 invalid envelopes and unsupported versions cannot reflect unaccepted correlation fields', async () => {
  const s = await server(), auth = await credential();
  rejected(null, await exchange(s, encode({ ...request(), api_version: '9.9' }), auth), 'UNSUPPORTED_VERSION');
  for (const r of [{ ...request(), operation: 'arbitrary.execute' }, { ...request(), owner_id: F.ownerA }]) rejected(null, await exchange(s, encode(r), auth), 'INVALID_REQUEST');
  assert.equal(leases, 0);
});

test('H14 the actual byte cap accepts its exact edge and rejects larger declared bodies before collection', async () => {
  const s = await server(), r = request(), plain = encode(r), auth = await credential();
  const exact = Buffer.concat([plain, Buffer.alloc(manifest.transport.request_bytes_max - plain.length, 32)]);
  assert.deepEqual(success(r, await exchange(s, exact, auth)).item, expectedA()); assert.equal(leases, 1);
  rejected(null, await exchange(s, Buffer.alloc(0), auth, { length: manifest.transport.request_bytes_max + 1 }), 'INVALID_REQUEST'); assert.equal(leases, 1);
});

test('H15 a half closed truncated Content-Length body cannot dispatch even a valid JSON prefix', async () => {
  const s = await server(), bytes = encode(request()), c = await open(s);
  c.socket.end(frame(bytes, await credential(), { length: bytes.length + 1 })); const result = await c.done;
  assert.equal(result.timedOut, false); if (result.raw.length) rejected(null, result, 'INVALID_REQUEST'); assert.equal(leases, 0);
});

test('H16 complete JSON without the remaining declared HTTP bytes is not trusted EOF', async () => {
  const s = await server({ receiveTimeoutMs: 80 }), bytes = encode(request()), observed = observe(s), c = await open(s);
  c.socket.write(frame(bytes, await credential(), { length: bytes.length + 100 })); const o = await observed; await o.firstData; await turn();
  assert.equal(leases, 0, 'NO_DISPATCH_BEFORE_FRAMED_EOF'); assert.equal(o.req.complete, false); assert.equal(o.res.headersSent, false);
  rejected(null, await c.done, 'INVALID_REQUEST'); assert.equal(leases, 0, 'VALID_PREFIX_CANNOT_DISPATCH_BEFORE_DEADLINE');
});

test('H17 disconnect during reception terminally aborts the body without borrowing a later identity', async () => {
  const s = await server(), bytes = encode(request()), observed = observe(s), c = await open(s);
  c.socket.write(frame(bytes.subarray(0, 10), await credential(), { length: bytes.length })); const o = await observed; await o.firstData;
  c.socket.destroy(); await c.done; await o.closed; assert.equal(leases, 0);
  assert.deepEqual(success(request(), await read(s)).item, expectedA()); assert.equal(leases, 1);
});

test('H18 absent length chunked coding mixed framing and trailers are deliberately unsupported', async () => {
  const s = await server(), bytes = encode(request()), auth = await credential();
  for (const options of [{ length: null }, { length: null, extra: [['Transfer-Encoding', 'chunked']] },
    { extra: [['Transfer-Encoding', 'chunked']] }, { extra: [['Trailer', 'Authorization']] }, { extra: [['TE', 'trailers']] }]) {
    rejected(null, await exchange(s, bytes, auth, options), 'INVALID_REQUEST');
  }
  assert.equal(leases, 0);
});

test('H19 duplicate conflicting and noncanonical Content-Length are rejected by parser or adapter', async () => {
  const s = await server(), bytes = encode(request()), auth = await credential();
  for (const options of [{ extra: [['Content-Length', String(bytes.length)]] }, { extra: [['Content-Length', String(bytes.length + 1)]] },
    { length: '0' + bytes.length }, { length: '+' + bytes.length }, { length: 'NaN' }, { length: 0 }]) rejected(null, await exchange(s, bytes, auth, options), 'INVALID_REQUEST');
  assert.equal(leases, 0);
});

test('H20 duplicate Authorization Host and media headers cannot use joined or discarded values', async () => {
  const s = await server(), bytes = encode(request()), auth = await credential();
  for (const extra of [[['aUtHoRiZaTiOn', auth]], [['hOsT', authority]], [['cOnTeNt-TyPe', 'application/json']]]) {
    rejected(null, await exchange(s, bytes, auth, { extra }), 'INVALID_REQUEST');
  }
  assert.equal(leases, 0);
});

test('H21 other media types and every content encoding fail without decompression or database access', async () => {
  const s = await server(), bytes = encode(request()), auth = await credential();
  for (const type of [null, 'text/plain', 'application/json; charset=latin1', 'application/json; charset=utf-8; extra=yes']) {
    rejected(null, await exchange(s, bytes, auth, { type }), 'INVALID_REQUEST');
  }
  for (const coding of ['gzip', 'br', 'identity']) rejected(null, await exchange(s, bytes, auth, { extra: [['Content-Encoding', coding]] }), 'INVALID_REQUEST');
  assert.equal(leases, 0);
});

test('H22 only the exact POST origin form HTTP version and explicitly configured Host are accepted', async () => {
  const s = await server(), bytes = encode(request()), auth = await credential();
  for (const options of [{ method: 'GET' }, { method: 'HEAD' }, { method: 'OPTIONS' }, { target: endpoint + '?x=1' },
    { target: 'http://' + authority + endpoint }, { target: '/memory/v0.1/%64ispatch' }, { version: '1.0' }, { host: null }, { host: 'other.synthetic.invalid' }]) {
    const result = await exchange(s, bytes, auth, options);
    // Node correctly omits a HEAD response body; still no successful operation or SQL.
    if (options.method === 'HEAD') { const out = wire(result); assert.equal(out.status, 400); assert.equal(out.bytes.length, 0); }
    else rejected(null, result, 'INVALID_REQUEST');
  }
  assert.equal(leases, 0);
});

test('H23 Origin Cookie and proxy credentials do not become browser or forwarded identity support', async () => {
  const s = await server(), bytes = encode(request()), auth = await credential();
  for (const extra of [[['Origin', 'https://client.synthetic.invalid']], [['Cookie', 'synthetic=not-an-authentication-mode']],
    [['Proxy-Authorization', 'Basic synthetic']], [['Proxy-Connection', 'keep-alive']]]) rejected(null, await exchange(s, bytes, auth, { extra }), 'INVALID_REQUEST');
  assert.equal(leases, 0);
});

test('H24 Expect Upgrade and CONNECT never get automatic Continue switching or tunneled reads', async () => {
  const s = await server(), bytes = encode(request()), auth = await credential();
  for (const options of [{ extra: [['Expect', '100-continue']] }, { extra: [['Expect', 'synthetic-other']] },
    { connection: 'upgrade', extra: [['Upgrade', 'websocket']] }, { method: 'CONNECT', target: authority + ':443' }]) {
    const result = await exchange(s, bytes, auth, options); rejected(null, result, 'INVALID_REQUEST');
    assert.equal((result.raw.toString('ascii').match(/HTTP\/1\.1 /g) ?? []).length, 1);
  }
  assert.equal(leases, 0);
});

test('H25 complete raw header count and byte budgets cannot be bypassed by silent truncation', async () => {
  const s = await server(), bytes = encode(request()), auth = await credential();
  const fields = Array.from({ length: HTTP_LIMITS.header_pairs - 5 }, (_, i) => ['X-Synthetic-' + i, 'v']);
  assert.deepEqual(success(request(), await exchange(s, bytes, auth, { extra: fields })).item, expectedA());
  rejected(null, await exchange(s, bytes, auth, { extra: [...fields, ['X-One-Too-Many', 'v']] }), 'INVALID_REQUEST');
  rejected(null, await exchange(s, bytes, auth, { extra: [['X-Large-Synthetic', 'v'.repeat(HTTP_LIMITS.header_bytes)]] }), 'INVALID_REQUEST'); assert.equal(leases, 1);
});

test('H26 an incomplete header has an absolute deadline and cannot occupy admission forever', async () => {
  const s = await server({ headersTimeoutMs: 80 }), c = await open(s);
  c.socket.write('POST ' + endpoint + ' HTTP/1.1\r\nHost: ' + authority + '\r\nX-Incomplete: ');
  rejected(null, await c.done, 'INVALID_REQUEST'); assert.equal(leases, 0);
});

test('H27 trickled body bytes cannot renew the absolute receive deadline', async () => {
  const s = await server({ receiveTimeoutMs: 120 }), bytes = encode(request()), observed = observe(s), c = await open(s);
  c.socket.write(frame(bytes, await credential(), { length: bytes.length + 1000 })); const o = await observed; await o.firstData;
  const interval = setInterval(() => { if (!c.socket.destroyed) c.socket.write(' '); }, 25); intervals.add(interval);
  try {
    const result = await Promise.race([c.done, delay(600).then(() => null)]); assert.notEqual(result, null, 'ABSOLUTE_RECEIVE_DEADLINE_REQUIRED');
    rejected(null, result, 'INVALID_REQUEST'); assert(o.sizes.length >= 2); assert.equal(leases, 0);
  } finally { clearInterval(interval); intervals.delete(interval); }
});

test('H28 connection admission includes headerless sockets and recovers only after actual close', async () => {
  const s = await server({ maxConnections: 2 }), one = await open(s), two = await open(s), extra = await open(s);
  const denied = await extra.done; assert.equal(denied.timedOut, false); assert.equal(denied.raw.length, 0); assert.equal(leases, 0);
  one.socket.destroy(); two.socket.destroy(); await Promise.all([one.done, two.done]); await turn();
  assert.deepEqual(success(request(), await read(s)).item, expectedA());
});

test('H29 work deadline suppresses late output but retains scarce capacity until SQL work settles', async () => {
  const gate = gated(), s = await server({ maxInFlight: 1, workTimeoutMs: 200 }, { connect: gate.connect }), r = request();
  const first = await open(s); first.socket.write(frame(encode(r), await credential())); await gate.entered;
  rejected(null, await first.done, 'UNAVAILABLE'); assert.equal(leases, 1);
  rejected(null, await read(s), 'BUSY'); assert.equal(leases, 1, 'TIMED_OUT_WORK_MUST_RETAIN_ITS_SLOT');
  gate.resume(); await gate.released; await turn();
  assert.deepEqual(success(r, await read(s, r)).item, expectedA()); assert.equal(leases, 2);
});

test('H30 peer disconnect during started work cannot publish a late success or free work capacity early', async () => {
  const gate = gated(), s = await server({ maxInFlight: 1 }, { connect: gate.connect }), observed = observe(s), c = await open(s);
  c.socket.write(frame(encode(request()), await credential())); const o = await observed; await gate.entered;
  c.socket.destroy(); await c.done; await o.closed;
  rejected(null, await read(s), 'BUSY'); assert.equal(leases, 1);
  gate.resume(); await gate.released; await turn(); assert.equal(o.res.headersSent, false); assert.equal(o.res.writableFinished, false);
  assert.deepEqual(success(request(), await read(s)).item, expectedA());
});

test('H31 pipelined second requests and parser errors cannot dispatch a second read or append a fallback', async () => {
  for (const second of ['request', 'syntax']) {
    const gate = gated(), s = await server({}, { connect: gate.connect }), r = request(), auth = await credential(), c = await open(s);
    c.socket.write(frame(encode(r), auth, { connection: 'keep-alive' })); await gate.entered;
    c.socket.write(second === 'request' ? frame(encode(search()), auth) : Buffer.from('NOT A VALID HTTP MESSAGE\r\n\r\n'));
    const result = await c.done; rejected(null, result, 'INVALID_REQUEST'); assert.equal((result.raw.toString('ascii').match(/HTTP\/1\.1 /g) ?? []).length, 1);
    const before = leases; gate.resume(); await gate.released; await turn(); assert.equal(leases, before);
  }
  assert.equal(leases, 2);
});

test('H32 a fault stalled outbound write closes on deadline without appending a second JSON', async () => {
  const payload = Array(60).fill('s'.repeat(16384));
  await withAdmin(cluster, contextA, c => c.query('UPDATE pi14_core.revisions SET payload=$1::jsonb WHERE record_id=$2', [JSON.stringify(payload), F.itemA]));
  const s = await server({ sendTimeoutMs: 80 }), observed = observe(s);
  let held = 0, headerForwarded = false, bodyForwarded = false, unfinishedAtDrop = false, finished = false;
  // Explicit Writable fault, NOT a simulated successful API or a claim about kernel buffer capacity.
  // Retain real Writable bookkeeping; forward headers/eight body bytes but hold the underlying completion callback.
  s.on('request', (req, res) => {
    const socket = req.socket, original = socket._write, destroy = socket.destroy;
    res.once('finish', () => { finished = true; });
    socket.destroy = function (...args) {
      if (held > 0 && socket.writableLength > 0) unfinishedAtDrop = !res.writableFinished;
      return destroy.apply(socket, args);
    };
    function stalled(data, encoding, callback) {
      const bytes = typeof data === 'string' ? Buffer.from(data, encoding) : data;
      if (!headerForwarded) {
        const at = bytes.indexOf('\r\n\r\n'); assert(at >= 0, 'EXPECTED_ACTUAL_HTTP_HEADER_WRITE'); headerForwarded = true;
        if (bytes.length === at + 4) { original.call(socket, bytes, encoding, callback); return; }
        original.call(socket, bytes.subarray(0, at + 4 + 8), encoding, () => {}); bodyForwarded = true;
      } else if (!bodyForwarded && bytes.length) { original.call(socket, bytes.subarray(0, 8), encoding, () => {}); bodyForwarded = true; }
      held++; // Deliberately withhold callback: the real Writable queue must remain pending until destruction.
    }
    socket._write = stalled;
    socket._writev = (chunks, callback) => stalled(Buffer.concat(chunks.map(c => typeof c.chunk === 'string' ? Buffer.from(c.chunk, c.encoding) : c.chunk)), 'buffer', callback);
  });
  const c = await open(s, { paused: true }); c.socket.write(frame(encode(request()), await credential())); const o = await observed;
  assert.equal(await Promise.race([o.closed.then(() => true), delay(2000).then(() => false)]), true, 'SEND_DEADLINE_REQUIRED');
  assert(held > 0 && headerForwarded && bodyForwarded, 'OUTBOUND_STALL_FAULT_MUST_ACTUALLY_TRIGGER');
  assert.equal(o.res.statusCode, 200, 'STALLED_READER_FIXTURE_MUST_SELECT_A_VALID_RECORD');
  assert.equal(unfinishedAtDrop, true, 'STALLED_WRITE_MUST_REMAIN_PENDING_AT_DEADLINE');
  assert.equal(finished, false, 'STALLED_WRITE_CANNOT_EMIT_SUCCESSFUL_FINISH');
  c.socket.resume(); const result = await c.done, out = wire(result); assert.equal(out.complete, false); assert.equal(out.status, 200);
  assert(out.bytes.length < Number(out.headers['content-length'])); assert.equal((result.raw.toString('ascii').match(/HTTP\/1\.1 /g) ?? []).length, 1);
});

test('H33 connection exceptions yield only fixed HTTP errors and a later request may recover normally', async () => {
  let attempts = 0;
  const s = await server({}, { connect: async () => { if (++attempts === 1) throw new Error('SYNTHETIC_PRIVATE_CONNECTION_FRAGMENT'); return pool.connect(); } }), r = request();
  rejected(r, await read(s, r), 'UNAVAILABLE'); assert.deepEqual(success(r, await read(s, r)).item, expectedA()); assert.equal(attempts, 2);
});

test('H34 unsupported source metadata blocks whole wire results and missing metadata stays an integrity error', async () => {
  const s = await server();
  for (const column of ['source_refs', 'evidence_refs', 'verification_at']) {
    await cluster.admin.query(`UPDATE pi16_core.revision_metadata SET ${column}=${column === 'verification_at' ? "'2025-01-03Z'" : '$2::jsonb'} WHERE record_id=$1`,
      column === 'verification_at' ? [F.itemA] : [F.itemA, JSON.stringify([{ id: F.other, version: 1 }])]);
    for (const r of [request(), search()]) rejected(r, await read(s, r), 'UNAVAILABLE');
    await cluster.admin.query(`UPDATE pi16_core.revision_metadata SET ${column}=${column === 'verification_at' ? 'NULL' : "'[]'::jsonb"} WHERE record_id=$1`, [F.itemA]);
  }
  await cluster.admin.query('DELETE FROM pi16_core.revision_metadata WHERE record_id=$1', [F.itemA]);
  rejected(request(), await read(s), 'INTEGRITY_ERROR');
});

test('H35 oversized stored responses fail as one fixed error instead of truncating a Record', async () => {
  const payload = Array(64).fill('s'.repeat(16384));
  await withAdmin(cluster, contextA, c => c.query('UPDATE pi14_core.revisions SET payload=$1::jsonb WHERE record_id=$2', [JSON.stringify(payload), F.itemA]));
  const s = await server(), result = rejected(request(), await read(s), 'INTEGRITY_ERROR'); assert(result.bytes.length < 300);
});

test('H36 concurrent HTTP clients reuse one PostgreSQL backend without sharing identity bindings', async () => {
  const s = await server(), pid = (await pool.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;
  const authA = await credential(), authB = await credential(claims({ subject: S.subjectB, session: S.sessionB }));
  const requests = Array.from({ length: 8 }, (_, i) => i % 2 ? request({ context: requestContextB, record: F.itemB }) : search());
  const outputs = await Promise.all(requests.map((r, i) => read(s, r, i % 2 ? authB : authA)));
  for (let i = 0; i < requests.length; i++) {
    const data = success(requests[i], outputs[i]); if (i % 2) assert.equal(data.item.owner_id, F.ownerB); else assert(data.items.every(item => item.owner_id === F.ownerA));
  }
  assert.equal((await pool.query('SELECT pg_backend_pid() AS pid')).rows[0].pid, pid);
});

test('H37 UTF8 split inside a codepoint across actually observed HTTP data events remains intact', async () => {
  const query = '合成☃';
  await withAdmin(cluster, contextA, c => c.query('UPDATE pi14_core.revisions SET title=$1 WHERE record_id=$2', ['Read sample ' + query, F.itemA]));
  const s = await server(), r = search({ query }), bytes = encode(r), cut = bytes.indexOf(Buffer.from('合')) + 1, observed = observe(s), c = await open(s);
  assert(cut > 1); c.socket.write(frame(bytes.subarray(0, cut), await credential(), { length: bytes.length })); const o = await observed; await o.firstData;
  assert.equal(o.sizes.reduce((a, b) => a + b, 0), cut); assert.equal(leases, 0);
  c.socket.write(bytes.subarray(cut)); const data = success(r, await c.done); assert.deepEqual(data.items.map(i => i.record_id), [F.itemA]); assert(o.sizes.length >= 2);
});

test('H38 factory configuration is explicit bounded and inert until its trusted host listens', async () => {
  const config = trusted(async () => { assert.fail('FACTORY_MUST_NOT_CONNECT'); });
  for (const policy of [{}, { authority: 'https://' + authority }, { authority, maxConnections: 0 }, { authority, maxInFlight: 33 },
    { authority, receiveTimeoutMs: 0 }, { authority, sendTimeoutMs: 60001 }, { authority, unknown: true }]) assert.throws(() => createReadHttpServer(config, policy), assert.AssertionError);
  const s = createReadHttpServer(config, { authority }); assert.equal(s.listening, false); assert.equal(s.address(), null); assert.equal(s.listenerCount('clientError'), 1);
  s.close(() => {}); assert.equal(leases, 0);
});

test('H39 delayed timer callbacks cannot publish work that is already beyond its monotonic deadline', async () => {
  let blocked = false;
  const s = await server({ workTimeoutMs: 200 }, { connect: async () => {
    const client = await pool.connect(), release = client.release;
    client.release = (...args) => {
      const result = release(...args);
      // Controlled scheduler fault only: Promise continuations run before an overdue setTimeout callback.
      assert.equal(Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 300), 'timed-out'); blocked = true;
      return result;
    };
    return client;
  } });
  const result = await read(s); assert.equal(blocked, true); assert.equal(leases, 1);
  rejected(null, result, 'UNAVAILABLE');
});

test('H40 overdue header and receive callbacks cannot dispatch before their delayed timers run', async () => {
  const auth = await credential();
  for (const phase of ['headers', 'receive']) {
    let blocked = false;
    const block = () => {
      // Controlled scheduler fault on the real parser/IncomingMessage event, not a fake successful response.
      assert.equal(Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 300), 'timed-out'); blocked = true;
    };
    const s = await server({ [phase === 'headers' ? 'headersTimeoutMs' : 'receiveTimeoutMs']: 200 });
    if (phase === 'headers') s.on('connection', socket => socket.prependOnceListener('data', block));
    else s.on('request', req => req.prependOnceListener('data', block));
    const result = await exchange(s, encode(request()), auth); assert.equal(blocked, true);
    rejected(null, result, 'INVALID_REQUEST'); assert.equal(leases, 0, 'ELAPSED_RECEPTION_DEADLINE_CANNOT_ACQUIRE_A_LEASE');
  }
});
