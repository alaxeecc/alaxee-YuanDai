import { networkAttemptCount } from '../../contracts/identity/supabase-es256/network-guard.mjs';
import test, { after } from 'node:test';
import assert from 'node:assert/strict';
import { Duplex } from 'node:stream';
import { setTimeout as delay } from 'node:timers/promises';
import { createReadRpcBackend, RPC_READ_PROFILE as PROFILE } from './rpc-backend.mjs';
import { createReadRpcHttpServer, RPC_HTTP_LIMITS as LIMITS } from './rpc-http-host.mjs';
import { manifest, readFixtureCases, validateExchange, validateResponse } from '../../contracts/memory-api/validate.mjs';

// Actual Node HTTP/1.1 parser, RPC backend, SDK, strict decoder, validator and ES256 verification.
// Connections are in-memory Duplex objects passed to an http.Server that never listens: no socket,
// TCP/Unix listener, PG, account access, persisted key, real token or private data.
const origin = 'https://rpc-http.synthetic.invalid', authority = 'memory.synthetic.invalid', epoch = 1800000000;
const subject = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', session = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const bytes = value => Buffer.from(typeof value === 'string' ? value : JSON.stringify(value));
const encode = value => bytes(value).toString('base64url');
const keys = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign', 'verify']);
const jwk = { ...await crypto.subtle.exportKey('jwk', keys.publicKey), kid: 'rpc-http-fixture', alg: 'ES256', use: 'sig' };
const signed = encode({ alg: 'ES256', typ: 'JWT', kid: jwk.kid }) + '.' + encode({ iss: origin + '/auth/v1', aud: 'authenticated',
  sub: subject, session_id: session, iat: epoch - 10, exp: epoch + 300, role: 'authenticated', is_anonymous: false, aal: 'aal1' });
const signature = await crypto.subtle.sign({ name: 'ECDSA', hash: 'SHA-256' }, keys.privateKey, bytes(signed));
const authorization = 'Bearer ' + signed + '.' + Buffer.from(signature).toString('base64url');
const apiKey = 'sb_publishable_rpc_http_fixture';
// Deliberately unsigned gateway shape, usable only by the injected transport.
const gateway = n => encode({ alg: 'ES256' }) + '.' + encode({ role: PROFILE.gateway_role, synthetic_sequence: n }) + '.' + encode('unsigned-fixture');
const fixtures = readFixtureCases(new URL('../../contracts/memory-api/v0.1/cases.jsonl', import.meta.url));
const deferred = () => { let resolve; const promise = new Promise(r => { resolve = r; }); return { promise, resolve }; };
function example(operation = 'knowledge.get') {
  const value = structuredClone(fixtures.find(c => c.id === operation.replace('.', '_') + '_exchange_ok').value);
  if (['knowledge.get', 'knowledge.search'].includes(operation)) {
    for (const item of value.response.data.items ?? [value.response.data.item]) {
      item.lifecycle_state = 'active'; item.assertion_basis = 'observed';
      item.source_refs = []; item.evidence_refs = []; item.verification_at = null;
    }
  }
  assert(validateExchange(value.request, value.response).valid);
  return value;
}
function reply(value, body = JSON.stringify(value)) {
  const headers = { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' };
  if (typeof body === 'string') headers['content-length'] = String(Buffer.byteLength(body));
  const response = new Response(body, { status: 200, headers });
  Object.defineProperty(response, 'url', { value: origin + PROFILE.path });
  return response;
}
async function boot(expected = example().response, { enabled = true, timeoutMs = 10000, maxInFlight = 4, onFetch } = {}, policy = {}) {
  const stats = { sends: 0, secrets: 0, inputs: [], issued: [], signals: [] };
  const backend = await createReadRpcBackend({ origin, enabled, timeoutMs, maxInFlight,
    identity: { issuer: origin + '/auth/v1', publicJWKS: { keys: [jwk] }, maxTokenLifetimeSeconds: 600, clock: () => epoch },
    credentials() { stats.secrets++; const token = gateway(stats.secrets); stats.issued.push(token); return { apiKey, gatewayToken: token }; },
    fetchImpl(url, init) {
      stats.sends++; assert.equal(url, origin + PROFILE.path); assert(!init.body.includes(authorization));
      const args = JSON.parse(init.body); stats.inputs.push(args.p_request); stats.signals.push(init.signal);
      return onFetch ? onFetch(args, init, stats) : reply(expected);
    },
  });
  const server = createReadRpcHttpServer(backend, { authority, ...policy });
  return { server, stats };
}
// In-memory connection: bytes pushed here enter the real parser; server writes are collected.
function connect(server) {
  const out = [], closed = deferred(); let ended = false;
  const side = new Duplex({
    read() {},
    write(chunk, _encoding, callback) { out.push(Buffer.from(chunk)); callback(); },
    final(callback) { ended = true; callback(); },
  });
  side.once('close', () => closed.resolve());
  server.emit('connection', side);
  return {
    side,
    send(input) { if (!side.destroyed) side.push(input); },
    end() { if (!side.destroyed) side.push(null); },
    async done(safetyMs = 3000) {
      // Client-side safety bound: a server hang becomes an assertion failure, never a passing result.
      let timer; const timedOut = await Promise.race([closed.promise.then(() => false),
        new Promise(resolve => { timer = setTimeout(() => resolve(true), safetyMs); })]);
      clearTimeout(timer);
      if (timedOut) side.destroy();
      return { raw: Buffer.concat(out), ended, timedOut };
    },
  };
}
function frame(input, auth, options = {}) {
  const { method = 'POST', target = manifest.transport.path, version = '1.1', host = authority, type = 'application/json',
    length = input.length, connection = 'close', extra = [] } = options;
  const fields = [...(host === null ? [] : [['Host', host]]), ...(type === null ? [] : [['Content-Type', type]]),
    ...(length === null ? [] : [['Content-Length', String(length)]]), ...(auth === undefined ? [] : [['Authorization', auth]]),
    ...(connection === null ? [] : [['Connection', connection]]), ...extra];
  return Buffer.concat([Buffer.from(`${method} ${target} HTTP/${version}\r\n` + fields.map(([k, v]) => `${k}: ${v}\r\n`).join('') + '\r\n'), input]);
}
async function exchange(server, input, auth = authorization, options) {
  const c = connect(server); c.send(frame(input, auth, options)); return c.done();
}
function wire(result) {
  assert.equal(result.timedOut, false, 'CLIENT_SAFETY_TIMEOUT_NOT_SERVER_RESULT');
  const end = result.raw.indexOf('\r\n\r\n');
  if (end < 0) return { complete: false, raw: result.raw };
  const lines = result.raw.subarray(0, end).toString('ascii').split('\r\n'), status = /^HTTP\/1\.1 (\d{3}) [\x20-\x7e]+$/.exec(lines.shift());
  assert(status, 'HTTP_STATUS_LINE_INVALID'); const fields = {};
  for (const line of lines) { const at = line.indexOf(':'); assert(at > 0); const k = line.slice(0, at).toLowerCase(); assert(!Object.hasOwn(fields, k)); fields[k] = line.slice(at + 1).trim(); }
  const body = result.raw.subarray(end + 4), complete = /^[0-9]+$/.test(fields['content-length']) && Number(fields['content-length']) === body.length;
  return { status: Number(status[1]), headers: fields, body, complete, json: complete ? JSON.parse(body.toString('utf8')) : null };
}
function complete(result) {
  const out = wire(result); assert.equal(out.complete, true, 'WHOLE_HTTP_RESPONSE_REQUIRED'); assert.equal(validateResponse(out.json).valid, true);
  assert.deepEqual(Object.keys(out.headers).sort(), ['cache-control', 'connection', 'content-length', 'content-type', 'pragma',
    'x-content-type-options', ...(out.status === 401 ? ['www-authenticate'] : [])].sort());
  assert.equal(out.headers['content-type'], 'application/json; charset=utf-8'); assert.equal(out.headers['cache-control'], 'no-store');
  assert.equal(out.headers.pragma, 'no-cache'); assert.equal(out.headers['x-content-type-options'], 'nosniff'); assert.equal(out.headers.connection, 'close');
  for (const secret of [authorization, apiKey, origin, 'SYNTHETIC_PRIVATE_FAILURE', 'unsigned-fixture']) assert(!result.raw.includes(secret));
  return out;
}
function rejected(result, code, request) {
  const out = complete(result); assert.equal(out.status, manifest.error_http_status[code]);
  const retryable = request ? code === 'UNAVAILABLE' : ['UNAVAILABLE', 'BUSY'].includes(code);
  assert.deepEqual(out.json, { api_version: '0.1', request_id: request?.request_id ?? null, operation: request?.operation ?? null,
    status: 'error', error: { code, retryable } });
  if (code === 'UNAUTHENTICATED') assert.equal(out.headers['www-authenticate'], 'Bearer');
  return out;
}
function success(result, request, response) {
  const out = complete(result); assert.equal(out.status, 200); assert.deepEqual(out.json, response);
  assert(validateExchange(request, out.json).valid); return out;
}
function gate() {
  const entered = deferred(), held = deferred();
  return { entered: entered.promise, release: value => held.resolve(value),
    fetch(...args) { entered.resolve(args); return held.promise; } };
}
after(() => assert.equal(networkAttemptCount(), 0));

test('RH01 factory is inert, never listens and rejects untrusted backend or policy shapes', async () => {
  assert(Object.isFrozen(LIMITS));
  assert.deepEqual(LIMITS, { header_bytes: 16384, header_pairs: 32, max_connections: 8, max_in_flight: 4,
    headers_timeout_ms: 5000, receive_timeout_ms: 10000, work_timeout_ms: 15000, send_timeout_ms: 5000 });
  const { server, stats } = await boot();
  assert.equal(server.listening, false); assert.equal(server.address(), null);
  const backend = await createReadRpcBackend({ origin, credentials() { throw new Error('SYNTHETIC_PRIVATE_FAILURE'); },
    identity: { issuer: origin + '/auth/v1', publicJWKS: { keys: [jwk] }, maxTokenLifetimeSeconds: 600 } });
  const fakeBody = () => ({});
  class Policy { constructor() { this.authority = authority; } }
  for (const [value, policy] of [
    [null, { authority }], [{ createBody: fakeBody, dispatch: fakeBody }, { authority }],
    [Object.freeze({ createBody: fakeBody }), { authority }], [Object.freeze({ createBody: 1, dispatch: fakeBody }), { authority }],
    [Object.freeze({ createBody: fakeBody, dispatch: fakeBody, extra: fakeBody }), { authority }],
    [backend, undefined], [backend, {}], [backend, new Policy()], [backend, { authority: 'Memory.synthetic.invalid' }],
    [backend, { authority: 'memory.synthetic.invalid:0' }], [backend, { authority, unknown: 1 }],
    [backend, { authority, maxInFlight: 0 }], [backend, { authority, maxConnections: 33 }],
    [backend, { authority, workTimeoutMs: 0 }], [backend, { authority, receiveTimeoutMs: 60001 }],
    [backend, { authority, sendTimeoutMs: 1.5 }],
  ]) assert.throws(() => createReadRpcHttpServer(value, policy), { name: 'TypeError', message: 'INVALID_RPC_HTTP_CONFIGURATION' });
  assert.equal(stats.secrets, 0); assert.equal(stats.sends, 0);
});

test('RH02 get and search succeed through the real parser with byte-at-a-time framing', async () => {
  for (const operation of ['knowledge.get', 'knowledge.search']) {
    const { request, response } = example(operation);
    if (operation === 'knowledge.search') {
      request.body.query = '中文😀'; response.data.items = [response.data.items[0]];
      response.data.items[0].title = '合成 中文😀 条目'; response.data.next_cursor = null; // Search results must contain the query.
    }
    assert(validateExchange(request, response).valid);
    const { server, stats } = await boot(response), c = connect(server), raw = frame(bytes(request), authorization);
    for (const byte of raw) c.send(Buffer.of(byte));
    success(await c.done(), request, response);
    assert.deepEqual(stats.inputs, [request]); assert.equal(stats.sends, 1); assert.equal(stats.secrets, 1);
  }
});

test('RH03 complete JSON is not EOF: remaining Content-Length blocks work, truncation never dispatches', async () => {
  const { request, response } = example(), raw = bytes(request);
  const waiting = await boot(response), c = connect(waiting.server);
  c.send(frame(raw, authorization, { length: raw.length + 1 })); await delay(30);
  assert.equal(waiting.stats.secrets, 0); assert.equal(waiting.stats.sends, 0);
  c.send(Buffer.from(' ')); success(await c.done(), request, response); assert.equal(waiting.stats.sends, 1);
  const truncated = await boot(response), t = connect(truncated.server);
  t.send(frame(raw, authorization, { length: raw.length + 1 })); await delay(10); t.end();
  const result = await t.done(); assert.equal(result.timedOut, false); assert.equal(result.raw.includes(Buffer.from('HTTP/1.1 200')), false);
  assert.equal(result.raw.includes(bytes(response)), false);
  assert.equal(truncated.stats.secrets, 0); assert.equal(truncated.stats.sends, 0);
});

test('RH04 ambiguous, duplicated, encoded or unsupported framing gets one fixed DTO and no backend work', async () => {
  const { request } = example(), raw = bytes(request), { server, stats } = await boot();
  const cases = [
    { method: 'PUT' }, { target: manifest.transport.path + '?x=1' }, { target: 'http://' + authority + manifest.transport.path },
    { version: '1.0' }, { host: null }, { host: 'other.synthetic.invalid' }, { extra: [['Host', authority]] },
    { extra: [['Authorization', authorization]] }, { extra: [['content-type', 'application/json']] }, { type: 'text/plain' },
    { type: null }, { length: null }, { length: '0' }, { length: '0' + raw.length }, { length: String(262145) },
    { length: null, extra: [['Transfer-Encoding', 'chunked']] }, { extra: [['Transfer-Encoding', 'chunked']] },
    { extra: [['Content-Encoding', 'identity']] }, { extra: [['Trailer', 'x']] }, { extra: [['TE', 'trailers']] },
    { extra: [['Expect', '100-continue']] }, { extra: [['Expect', 'synthetic']] }, { extra: [['Upgrade', 'websocket']] },
    { connection: 'Upgrade', extra: [['Upgrade', 'websocket']] }, { connection: 'synthetic' }, { extra: [['Origin', 'https://x.invalid']] },
    { extra: [['Cookie', 'a=b']] }, { extra: [['Proxy-Authorization', 'Basic eA==']] }, { extra: [['Proxy-Connection', 'close']] },
    { extra: [['Content-Length', String(raw.length + 1)]] }, { extra: Array.from({ length: 30 }, (_, i) => ['X-Synthetic-' + i, 'v']) },
  ];
  for (const options of cases) rejected(await exchange(server, raw, authorization, options), 'INVALID_REQUEST');
  for (const garbage of ['NOT-HTTP\r\n\r\n', 'POST / HTTP/1.1\r\nHost: ' + authority + '\r\nX: \x01\r\n\r\n',
    'CONNECT ' + authority + ':443 HTTP/1.1\r\nHost: ' + authority + '\r\n\r\n']) {
    const c = connect(server); c.send(Buffer.from(garbage)); rejected(await c.done(), 'INVALID_REQUEST');
  }
  const huge = connect(server);
  huge.send(Buffer.from('POST ' + manifest.transport.path + ' HTTP/1.1\r\nX-Synthetic: ' + 'a'.repeat(LIMITS.header_bytes) + '\r\n\r\n'));
  rejected(await huge.done(), 'INVALID_REQUEST');
  assert.equal(stats.secrets, 0); assert.equal(stats.sends, 0);
});

test('RH05 exact 256 KiB framed body succeeds; strict body errors stop before identity or credentials', async () => {
  const { request, response } = example(), raw = bytes(request);
  const exact = Buffer.concat([raw, Buffer.alloc(manifest.transport.request_bytes_max - raw.length, 32)]);
  const ok = await boot(response); success(await exchange(ok.server, exact), request, response); assert.equal(ok.stats.sends, 1);
  const text = JSON.stringify(request), { server, stats } = await boot();
  for (const input of [bytes(text.slice(0, -1) + ',"oper\\u0061tion":"knowledge.get"}'), bytes('\ufeff' + text), bytes(text + '{}'),
    Buffer.from([0x22, 0xc0, 0xaf, 0x22]), bytes(text.slice(0, -1))]) {
    rejected(await exchange(server, input), 'INVALID_REQUEST');
  }
  assert.equal(stats.secrets, 0); assert.equal(stats.sends, 0);
});

test('RH06 identity, disabled operations and disabled backend keep correlated contract errors', async () => {
  const { request } = example(), { server, stats } = await boot();
  const missing = connect(server); missing.send(frame(bytes(request), undefined)); // No Authorization header at all.
  rejected(await missing.done(), 'UNAUTHENTICATED', request);
  rejected(await exchange(server, bytes(request), 'Bearer invalid.synthetic.signature'), 'UNAUTHENTICATED', request);
  const at = authorization.lastIndexOf('.') + 1, tampered = authorization.slice(0, at) + (authorization[at] === 'A' ? 'B' : 'A') + authorization.slice(at + 1);
  assert.notEqual(tampered, authorization);
  rejected(await exchange(server, bytes(request), tampered), 'UNAUTHENTICATED', request);
  const operations = Object.keys(manifest.operations).filter(op => !['knowledge.get', 'knowledge.search'].includes(op));
  assert.equal(operations.length, 9);
  for (const operation of operations) {
    const value = example(operation).request; rejected(await exchange(server, bytes(value)), 'INVALID_REQUEST', value);
  }
  assert.equal(stats.secrets, 0); assert.equal(stats.sends, 0);
  const disabled = await boot(undefined, { enabled: false });
  rejected(await exchange(disabled.server, bytes(request)), 'UNAVAILABLE', request); assert.equal(disabled.stats.sends, 0);
});

test('RH07 receive deadline is absolute: slow bytes cannot renew it and nothing is dispatched', async () => {
  const { request } = example(), raw = bytes(request), { server, stats } = await boot(undefined, {}, { receiveTimeoutMs: 120 });
  const c = connect(server), started = performance.now();
  c.send(frame(Buffer.alloc(0), authorization, { length: raw.length }));
  const drip = setInterval(() => c.send(Buffer.from(' ')), 20); // Valid leading JSON whitespace.
  try { rejected(await c.done(), 'INVALID_REQUEST'); } finally { clearInterval(drip); }
  const elapsed = performance.now() - started; assert(elapsed >= 110 && elapsed < 2000, String(elapsed));
  assert.equal(stats.secrets, 0); assert.equal(stats.sends, 0);
});

test('RH08 headerless clients consume admission and receive the header deadline failure', async () => {
  const { request, response } = example(), { server, stats } = await boot(response, {}, { maxConnections: 2, headersTimeoutMs: 80 });
  const a = connect(server), b = connect(server), extra = connect(server);
  const refused = await extra.done(); assert.equal(refused.timedOut, false); assert.equal(refused.raw.length, 0);
  a.send(Buffer.from('POST ' + manifest.transport.path));
  rejected(await a.done(), 'INVALID_REQUEST'); rejected(await b.done(), 'INVALID_REQUEST');
  success(await exchange(server, bytes(request)), request, response); assert.equal(stats.sends, 1);
});

test('RH09 work deadline returns 503, forwards abort and keeps backend capacity until local work settles', async () => {
  const { request, response } = example(), held = gate();
  let cancelled = false; const late = new ReadableStream({ cancel() { cancelled = true; } });
  const { server, stats } = await boot(response, { maxInFlight: 1, onFetch(args, init, counts) {
    return counts.sends === 1 ? held.fetch(args, init) : reply(response);
  } }, { workTimeoutMs: 80 });
  const first = exchange(server, bytes(request)); await held.entered;
  rejected(await first, 'UNAVAILABLE'); assert.equal(stats.signals[0].aborted, true);
  rejected(await exchange(server, bytes(request)), 'UNAVAILABLE', request); // Backend still holds its execution slot.
  assert.equal(stats.sends, 1); assert.equal(stats.secrets, 1);
  held.release(reply(response, late)); await delay(10); assert.equal(cancelled, true);
  success(await exchange(server, bytes(request)), request, response); assert.equal(stats.sends, 2);
});

test('RH10 host admission returns uncorrelated BUSY while a framed request is still working', async () => {
  const { request, response } = example(), held = gate();
  const { server, stats } = await boot(response, { onFetch(args, init, counts) {
    return counts.sends === 1 ? held.fetch(args, init) : reply(response);
  } }, { maxInFlight: 1 });
  const first = exchange(server, bytes(request)); await held.entered;
  rejected(await exchange(server, bytes(request)), 'BUSY'); assert.equal(stats.secrets, 1); assert.equal(stats.sends, 1);
  held.release(reply(response)); success(await first, request, response);
  success(await exchange(server, bytes(request)), request, response); assert.equal(stats.sends, 2);
});

test('RH11 client disconnect during work aborts locally, writes nothing and never retries', async () => {
  const { request, response } = example(), held = gate();
  const { server, stats } = await boot(response, { onFetch(args, init, counts) {
    return counts.sends === 1 ? held.fetch(args, init) : reply(response);
  } }, { maxInFlight: 1 });
  const c = connect(server); c.send(frame(bytes(request), authorization)); await held.entered;
  c.side.destroy(); const result = await c.done(); assert.equal(result.timedOut, false); assert.equal(result.raw.length, 0);
  await delay(10); assert.equal(stats.signals[0].aborted, true); assert.equal(stats.sends, 1);
  held.release(reply(response)); await delay(10);
  success(await exchange(server, bytes(request)), request, response); assert.equal(stats.sends, 2);
});

test('RH12 a result that completes after the work deadline is never published as success', async () => {
  const { request, response } = example();
  const { server, stats } = await boot(response, { onFetch() {
    const until = performance.now() + 120; while (performance.now() < until) { /* deliberate event-loop block */ }
    return reply(response);
  } }, { workTimeoutMs: 40 });
  rejected(await exchange(server, bytes(request)), 'UNAVAILABLE'); assert.equal(stats.sends, 1);
});

test('RH13 one request per connection and interleaved connections never exchange correlation', async () => {
  const a = example(), b = example(); b.request.request_id = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc'; b.response.request_id = b.request.request_id;
  const expected = new Map([[a.request.request_id, a.response], [b.request.request_id, b.response]]);
  const { server, stats } = await boot(undefined, { onFetch(args) { return reply(expected.get(args.p_request.request_id)); } });
  const pipelined = connect(server);
  pipelined.send(Buffer.concat([frame(bytes(a.request), authorization, { connection: 'keep-alive' }), frame(bytes(b.request), authorization)]));
  // A second request on the same connection is never dispatched and gets exactly one fixed uncorrelated response.
  const only = await pipelined.done(); assert.equal(only.raw.indexOf('HTTP/1.1', 1), -1);
  rejected(only, 'INVALID_REQUEST'); assert.equal(stats.secrets, 0); assert.equal(stats.sends, 0);
  const left = connect(server), right = connect(server), x = frame(bytes(a.request), authorization), y = frame(bytes(b.request), authorization);
  left.send(x.subarray(0, 50)); right.send(y.subarray(0, 120)); left.send(x.subarray(50)); right.send(y.subarray(120));
  success(await left.done(), a.request, a.response); success(await right.done(), b.request, b.response);
  assert.equal(stats.sends, 2); assert.equal(stats.secrets, 2);
  assert.deepEqual(new Set(stats.inputs.map(r => r.request_id)), new Set(expected.keys()));
});

test('RH14 host faults map to fixed DTOs without exception text (deliberate fake backends)', async () => {
  const { request } = example(), raw = bytes(request);
  const make = finish => createReadRpcHttpServer(Object.freeze({ dispatch() {}, createBody() {
    return Object.freeze({ write: () => ({ valid: true }), abort() {}, finish });
  } }), { authority });
  rejected(await exchange(make(() => { throw new Error('SYNTHETIC_PRIVATE_FAILURE'); }), raw), 'UNAVAILABLE');
  rejected(await exchange(make(async () => { throw new Error('SYNTHETIC_PRIVATE_FAILURE'); }), raw), 'UNAVAILABLE');
  rejected(await exchange(make(async () => ({ status: 'ok', leaked: 'SYNTHETIC_PRIVATE_FAILURE' })), raw), 'INTEGRITY_ERROR');
  const throwing = createReadRpcHttpServer(Object.freeze({ dispatch() {}, createBody() { throw new Error('SYNTHETIC_PRIVATE_FAILURE'); } }), { authority });
  rejected(await exchange(throwing, raw), 'UNAVAILABLE');
  let seen; const recording = make(async (auth, options) => { seen = { auth, options }; return { api_version: '0.1', request_id: null, operation: null, status: 'error', error: { code: 'INVALID_REQUEST', retryable: false } }; });
  rejected(await exchange(recording, raw), 'INVALID_REQUEST');
  assert.equal(seen.auth, authorization); assert.deepEqual(Object.keys(seen.options), ['signal']); assert(seen.options.signal instanceof AbortSignal);
});

test('RH15 host capacity is held until finish settles even if a backend ignores the abort signal (deliberate fake)', async () => {
  const { request } = example(), raw = bytes(request), pending = [];
  const ok = { api_version: '0.1', request_id: null, operation: null, status: 'error', error: { code: 'INVALID_REQUEST', retryable: false } };
  const server = createReadRpcHttpServer(Object.freeze({ dispatch() {}, createBody() {
    return Object.freeze({ write: () => ({ valid: true }), abort() {}, finish(_auth, { signal }) {
      const held = deferred(); pending.push({ held, signal }); return held.promise;
    } });
  } }), { authority, maxInFlight: 1, workTimeoutMs: 60 });
  rejected(await exchange(server, raw), 'UNAVAILABLE'); assert.equal(pending[0].signal.aborted, true);
  rejected(await exchange(server, raw), 'BUSY'); assert.equal(pending.length, 1);
  pending[0].held.resolve(ok); await delay(5);
  const next = exchange(server, raw); await delay(5); assert.equal(pending.length, 2);
  pending[1].held.resolve(ok); rejected(await next, 'INVALID_REQUEST');
});
