import { networkAttemptCount } from '../../contracts/identity/supabase-es256/network-guard.mjs';
import test, { after } from 'node:test';
import assert from 'node:assert/strict';
import { Duplex } from 'node:stream';
import { setTimeout as delay } from 'node:timers/promises';
import { createMemoryApiClient, MemoryApiClientError } from '../../clients/memory-api/client.mjs';
import { createReadRpcBackend, RPC_READ_PROFILE as PROFILE } from './rpc-backend.mjs';
import { createReadRpcHttpServer } from './rpc-http-host.mjs';
import { manifest, readFixtureCases, validateExchange } from '../../contracts/memory-api/validate.mjs';

// Local composition only: official API client -> restricted HTTP host -> RPC backend -> actual SDK.
// The client's fetchImpl is a TEST-ONLY bridge that serializes the fetch call into HTTP/1.1 bytes on an
// in-memory Duplex and parses the host's bytes back into a Response. It is NOT Node/undici's wire
// encoder, TLS, DNS or a network. The upstream PostgREST response is also synthetic. No listener/socket.
const authority = 'memory.synthetic.invalid', serviceOrigin = 'https://' + authority;
const upstream = 'https://rpc-e2e.synthetic.invalid', epoch = 1800000000;
const subject = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', session = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const bytes = value => Buffer.from(typeof value === 'string' ? value : JSON.stringify(value));
const encode = value => bytes(value).toString('base64url');
const keys = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign', 'verify']);
const jwk = { ...await crypto.subtle.exportKey('jwk', keys.publicKey), kid: 'rpc-e2e-fixture', alg: 'ES256', use: 'sig' };
const signed = encode({ alg: 'ES256', typ: 'JWT', kid: jwk.kid }) + '.' + encode({ iss: upstream + '/auth/v1', aud: 'authenticated',
  sub: subject, session_id: session, iat: epoch - 10, exp: epoch + 300, role: 'authenticated', is_anonymous: false, aal: 'aal1' });
const signature = await crypto.subtle.sign({ name: 'ECDSA', hash: 'SHA-256' }, keys.privateKey, bytes(signed));
const accessToken = signed + '.' + Buffer.from(signature).toString('base64url');
const sig = accessToken.lastIndexOf('.') + 1;
const forgedToken = accessToken.slice(0, sig) + (accessToken[sig] === 'A' ? 'B' : 'A') + accessToken.slice(sig + 1);
const apiKey = 'sb_publishable_rpc_e2e_fixture';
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
function upstreamReply(value, body = JSON.stringify(value)) {
  const headers = { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' };
  if (typeof body === 'string') headers['content-length'] = String(Buffer.byteLength(body));
  const response = new Response(body, { status: 200, headers });
  Object.defineProperty(response, 'url', { value: upstream + PROFILE.path });
  return response;
}
// Bytes the bridge adds beyond the client's explicit headers. These model common Node fetch request
// metadata to prove the host tolerates it; they are not a capture of undici's actual output.
const fetchMetadata = [['connection', 'keep-alive'], ['accept-language', '*'], ['sec-fetch-mode', 'cors'], ['user-agent', 'node']];
function bridge(server, { metadata = fetchMetadata, split = 7, log = [] } = {}) {
  return async function fetchImpl(url, init) {
    const request = new Request(url, init), target = new URL(request.url);
    const body = Buffer.from(await request.arrayBuffer());
    const fields = [['host', target.host], ...metadata, ...[...request.headers].filter(([k]) => k !== 'content-length'),
      ['content-length', String(body.length)]];
    const raw = Buffer.concat([Buffer.from(`${request.method} ${target.pathname}${target.search} HTTP/1.1\r\n`
      + fields.map(([k, v]) => `${k}: ${v}\r\n`).join('') + '\r\n'), body]);
    log.push({ url: request.url, fields, raw });
    const out = [], closed = deferred();
    const side = new Duplex({ read() {}, write(chunk, _e, callback) { out.push(Buffer.from(chunk)); callback(); }, final(callback) { callback(); } });
    side.once('close', () => closed.resolve());
    const onAbort = () => side.destroy();
    init.signal?.addEventListener('abort', onAbort, { once: true });
    server.emit('connection', side);
    for (let i = 0; i < raw.length; i += split) side.push(raw.subarray(i, i + split));
    await Promise.race([closed.promise, new Promise((_, reject) => init.signal?.addEventListener('abort',
      () => reject(new DOMException('aborted', 'AbortError')), { once: true }))]);
    init.signal?.removeEventListener('abort', onAbort);
    const wire = Buffer.concat(out), end = wire.indexOf('\r\n\r\n');
    if (end < 0) throw new TypeError('fetch failed');
    const lines = wire.subarray(0, end).toString('latin1').split('\r\n'), status = /^HTTP\/1\.1 (\d{3}) /.exec(lines.shift());
    if (!status) throw new TypeError('fetch failed');
    const headers = new Headers();
    for (const line of lines) { const at = line.indexOf(':'); headers.append(line.slice(0, at), line.slice(at + 1).trim()); }
    const payload = wire.subarray(end + 4);
    if (headers.get('content-length') !== String(payload.length)) throw new TypeError('fetch failed');
    const response = new Response(payload, { status: Number(status[1]), headers });
    Object.defineProperty(response, 'url', { value: request.url });
    return response;
  };
}
async function chain(expected = example().response, { enabled = true, backendInFlight = 4, onFetch } = {}, policy = {}, bridgeOptions = {}, clientTimeoutMs) {
  const stats = { sends: 0, secrets: 0, inputs: [], identities: [], signals: [] };
  const backend = await createReadRpcBackend({ origin: upstream, enabled, maxInFlight: backendInFlight,
    identity: { issuer: upstream + '/auth/v1', publicJWKS: { keys: [jwk] }, maxTokenLifetimeSeconds: 600, clock: () => epoch },
    credentials() { stats.secrets++; return { apiKey, gatewayToken: gateway(stats.secrets) }; },
    fetchImpl(url, init) {
      stats.sends++; assert.equal(url, upstream + PROFILE.path); assert(!init.body.includes(accessToken));
      const args = JSON.parse(init.body); stats.inputs.push(args.p_request); stats.identities.push(args.p_identity); stats.signals.push(init.signal);
      return onFetch ? onFetch(args, init, stats) : upstreamReply(expected);
    },
  });
  const server = createReadRpcHttpServer(backend, { authority, ...policy });
  const log = [];
  const client = createMemoryApiClient({ origin: serviceOrigin, fetchImpl: bridge(server, { ...bridgeOptions, log }),
    ...(clientTimeoutMs ? { timeoutMs: clientTimeoutMs } : {}) });
  return { client, stats, log, server };
}
function deepFrozen(value) {
  if (value === null || typeof value !== 'object') return true;
  return Object.isFrozen(value) && Object.values(value).every(deepFrozen);
}
function serviceError(reply, code, request) {
  assert.deepEqual(reply, { api_version: '0.1', request_id: request?.request_id ?? null, operation: request?.operation ?? null,
    status: 'error', error: { code, retryable: request ? code === 'UNAVAILABLE' : ['UNAVAILABLE', 'BUSY'].includes(code) } });
  assert(deepFrozen(reply));
}
after(() => assert.equal(networkAttemptCount(), 0));

test('RE01 get and search complete the whole local chain and return frozen validated DTOs', async () => {
  for (const operation of ['knowledge.get', 'knowledge.search']) {
    const { request, response } = example(operation), { client, stats, log } = await chain(response);
    const reply = await client.dispatch(request, { accessToken });
    assert.deepEqual(reply, response); assert(deepFrozen(reply));
    assert.deepEqual(stats.inputs, [request]); assert.equal(stats.sends, 1); assert.equal(stats.secrets, 1);
    assert.equal(stats.identities[0].subject, subject); assert.equal(log.length, 1);
    assert.equal(log[0].url, serviceOrigin + manifest.transport.path);
  }
});

test('RE02 the client header set passes the strict host profile with and without fetch metadata', async () => {
  const { request, response } = example();
  for (const metadata of [[], fetchMetadata]) {
    const { client, stats, log } = await chain(response, {}, {}, { metadata, split: 1 });
    assert.deepEqual(await client.dispatch(request, { accessToken }), response); assert.equal(stats.sends, 1);
    const names = log[0].fields.map(([k]) => k);
    assert.equal(new Set(names).size, names.length, 'NO_DUPLICATE_REQUEST_HEADERS');
    for (const name of ['host', 'content-type', 'content-length', 'authorization', 'accept', 'accept-encoding']) assert(names.includes(name));
    for (const name of ['origin', 'cookie', 'transfer-encoding', 'content-encoding', 'expect', 'upgrade']) assert(!names.includes(name));
    assert.equal(log[0].fields.find(([k]) => k === 'accept-encoding')[1], 'identity');
  }
});

test('RE03 identity, disabled backend and unsupported operations arrive as correlated service errors', async () => {
  const { request } = example(), { client, stats } = await chain();
  const unauthenticated = await client.dispatch(request, { accessToken: forgedToken });
  serviceError(unauthenticated, 'UNAUTHENTICATED', request);
  const operations = Object.keys(manifest.operations).filter(op => !['knowledge.get', 'knowledge.search'].includes(op));
  assert.equal(operations.length, 9);
  for (const operation of operations) {
    const value = example(operation).request; serviceError(await client.dispatch(value, { accessToken }), 'INVALID_REQUEST', value);
  }
  assert.equal(stats.secrets, 0); assert.equal(stats.sends, 0);
  const disabled = await chain(undefined, { enabled: false });
  serviceError(await disabled.client.dispatch(request, { accessToken }), 'UNAVAILABLE', request); assert.equal(disabled.stats.sends, 0);
});

test('RE04 host-level BUSY and work-deadline failures stay uncorrelated and are accepted, not retried', async () => {
  const { request, response } = example(), entered = deferred(), held = deferred();
  const { client, stats } = await chain(response, { onFetch(_args, _init, counts) {
    if (counts.sends > 1) return upstreamReply(response);
    entered.resolve(); return held.promise;
  } }, { maxInFlight: 1, workTimeoutMs: 150 });
  const first = client.dispatch(request, { accessToken }); await entered.promise;
  serviceError(await client.dispatch(request, { accessToken }), 'BUSY');
  serviceError(await first, 'UNAVAILABLE'); assert.equal(stats.signals[0].aborted, true);
  assert.equal(stats.sends, 1); assert.equal(stats.secrets, 1);
  held.resolve(upstreamReply(response)); await delay(10);
  assert.deepEqual(await client.dispatch(request, { accessToken }), response); assert.equal(stats.sends, 2);
});

test('RE05 a client deadline disconnects, aborts backend work locally and reports unconfirmed submission', async () => {
  const { request, response } = example(), entered = deferred(), held = deferred();
  const { client, stats } = await chain(response, { onFetch(_args, _init, counts) {
    if (counts.sends > 1) return upstreamReply(response);
    entered.resolve(); return held.promise;
  } }, {}, {}, 120);
  await assert.rejects(client.dispatch(request, { accessToken }), error => error instanceof MemoryApiClientError
    && error.code === 'DEADLINE_EXCEEDED' && error.submission === 'unconfirmed');
  await entered.promise; await delay(10);
  assert.equal(stats.signals[0].aborted, true); assert.equal(stats.sends, 1);
  held.resolve(upstreamReply(response)); await delay(10);
  assert.deepEqual(await client.dispatch(request, { accessToken }), response); assert.equal(stats.sends, 2);
});

test('RE06 a mismatched trusted authority fails closed as an uncorrelated error before any backend work', async () => {
  const { request } = example(), { client, stats } = await chain(undefined, {}, { authority: 'other.synthetic.invalid' });
  serviceError(await client.dispatch(request, { accessToken }), 'INVALID_REQUEST');
  assert.equal(stats.secrets, 0); assert.equal(stats.sends, 0);
});

test('RE07 a response over 1,000,000 bytes crosses host and client intact within the fixed 1 MiB profile', async () => {
  const { request, response } = example();
  response.data.item.payload = { chunks: Array(62).fill('x'.repeat(16384)), late: 1 };
  const size = Buffer.byteLength(JSON.stringify(response)); assert(size > 1000000 && size < manifest.transport.response_bytes_max);
  const { client, stats } = await chain(response, {}, {}, { split: 65536 });
  const reply = await client.dispatch(request, { accessToken });
  assert.deepEqual(reply, response); assert(deepFrozen(reply)); assert.equal(stats.sends, 1);
});

test('RE08 invalid client input and token shapes never reach the host or backend', async () => {
  const { request } = example(), { client, stats, log } = await chain();
  await assert.rejects(client.dispatch({ ...request, operation: 'knowledge.export_all' }, { accessToken }), { code: 'INVALID_REQUEST', submission: 'not_sent' });
  await assert.rejects(client.dispatch(request, { accessToken: 'not-a-jwt' }), { code: 'INVALID_ACCESS_TOKEN', submission: 'not_sent' });
  await assert.rejects(client.dispatch(request, { accessToken, extra: 1 }), { code: 'INVALID_OPTIONS', submission: 'not_sent' });
  assert.equal(log.length, 0); assert.equal(stats.secrets, 0); assert.equal(stats.sends, 0);
});
