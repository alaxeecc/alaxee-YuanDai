import { networkAttemptCount } from '../../contracts/identity/supabase-es256/network-guard.mjs';
import test, { after } from 'node:test';
import assert from 'node:assert/strict';
import { setImmediate as settle } from 'node:timers/promises';
import { createReadRpcBackend, RPC_READ_LIMITS as LIMITS, RPC_READ_PROFILE as PROFILE } from './rpc-backend.mjs';
import { manifest, readFixtureCases, validateExchange } from '../../contracts/memory-api/validate.mjs';

// Actual SDK, strict decoder, validator and jose. Only HTTP and host credentials are synthetic.
// No listeners, PG, account access, persisted keys, real tokens, or private data.
const origin = 'https://rpc-stream.synthetic.invalid', epoch = 1800000000;
const subject = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', session = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const bytes = value => Buffer.from(typeof value === 'string' ? value : JSON.stringify(value));
const encode = value => bytes(value).toString('base64url');
const keys = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign', 'verify']);
const jwk = { ...await crypto.subtle.exportKey('jwk', keys.publicKey), kid: 'rpc-stream-fixture', alg: 'ES256', use: 'sig' };
const signed = encode({ alg: 'ES256', typ: 'JWT', kid: jwk.kid }) + '.' + encode({ iss: origin + '/auth/v1', aud: 'authenticated',
  sub: subject, session_id: session, iat: epoch - 10, exp: epoch + 300, role: 'authenticated', is_anonymous: false, aal: 'aal1' });
const signature = await crypto.subtle.sign({ name: 'ECDSA', hash: 'SHA-256' }, keys.privateKey, bytes(signed));
const authorization = 'Bearer ' + signed + '.' + Buffer.from(signature).toString('base64url');
const apiKey = 'sb_publishable_rpc_stream_fixture';
// Deliberately unsigned gateway shape, usable only by the injected transport.
const gateway = n => encode({ alg: 'ES256' }) + '.' + encode({ role: PROFILE.gateway_role, synthetic_sequence: n }) + '.' + encode('unsigned-fixture');
const fixtures = readFixtureCases(new URL('../../contracts/memory-api/v0.1/cases.jsonl', import.meta.url));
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
async function boot(expected = example().response, { enabled = true, timeoutMs = 10000, maxInFlight = 4,
  clock = () => epoch, onFetch } = {}) {
  const stats = { sends: 0, secrets: 0, inputs: [], issued: [], sentCredentials: [] };
  const api = await createReadRpcBackend({ origin, enabled, timeoutMs, maxInFlight,
    identity: { issuer: origin + '/auth/v1', publicJWKS: { keys: [jwk] }, maxTokenLifetimeSeconds: 600, clock },
    credentials() { stats.secrets++; const token = gateway(stats.secrets); stats.issued.push(token); return { apiKey, gatewayToken: token }; },
    fetchImpl(url, init) {
      stats.sends++; assert.equal(url, origin + PROFILE.path); assert.equal(init.method, 'POST');
      assert.equal(init.redirect, 'error'); assert.equal(init.credentials, 'omit');
      const sentCredential = new Headers(init.headers).get('authorization');
      assert(stats.issued.some(token => sentCredential === 'Bearer ' + token)); stats.sentCredentials.push(sentCredential);
      assert(!init.body.includes(authorization));
      const args = JSON.parse(init.body); stats.inputs.push(args.p_request);
      return onFetch ? onFetch(args, init, stats) : reply(expected);
    },
  });
  return { api, stats };
}
function rejected(value, code, request) {
  assert.deepEqual(value, { api_version: '0.1', request_id: request?.request_id ?? null,
    operation: request?.operation ?? null, status: 'error', error: { code, retryable: code === 'UNAVAILABLE' } });
  assert(Object.isFrozen(value)); assert(Object.isFrozen(value.error));
  for (const secret of [authorization, apiKey, origin, 'SYNTHETIC_PRIVATE_FAILURE']) assert(!JSON.stringify(value).includes(secret));
}
function receiving(value) {
  assert.deepEqual(value, { valid: true, state: 'receiving', authorization_granted: false });
  assert(Object.isFrozen(value));
}
after(() => assert.equal(networkAttemptCount(), 0));

test('RB01 factory and bounded collectors are inert, frozen and expose no parsed dispatch hook', async () => {
  const { api, stats } = await boot();
  assert(Object.isFrozen(api)); assert.equal(api.dispatch.length, 2);
  const body = api.createBody(); assert(Object.isFrozen(body));
  assert.deepEqual(Object.keys(body).sort(), ['abort', 'finish', 'write']);
  receiving(body.write(new Uint8Array()));
  assert.equal(stats.secrets, 0); assert.equal(stats.sends, 0);
  const aborted = body.abort(); assert.equal(aborted.diagnostic, 'BODY_ABORTED');
  rejected(aborted.response, 'INVALID_REQUEST');
});

test('RB02 get and search preserve split UTF8, escapes and copied input through the real SDK', async () => {
  for (const operation of ['knowledge.get', 'knowledge.search']) {
    const { request, response } = example(operation);
    if (operation === 'knowledge.search') {
      request.body.query = '中文😀'; response.data.items = [response.data.items[0]];
      response.data.items[0].title = '合成 中文😀 条目'; response.data.next_cursor = null;
    }
    assert(validateExchange(request, response).valid);
    const encoded = bytes(JSON.stringify(request).replace('中文😀', '中\\u6587\\ud83d\\ude00'));
    const cuts = new Set([0, 1, Math.floor(encoded.length / 2), encoded.length - 1, encoded.length]);
    if (operation === 'knowledge.search') { cuts.add(encoded.indexOf(bytes('中')) + 1); cuts.add(encoded.indexOf(bytes('\\u6587')) + 3); }
    for (const cut of cuts) {
      const { api, stats } = await boot(response), body = api.createBody();
      const a = Buffer.from(encoded.subarray(0, cut)), b = Buffer.from(encoded.subarray(cut));
      receiving(body.write(a)); a.fill(0); receiving(body.write(b)); b.fill(0);
      assert.equal(stats.secrets, 0); assert.equal(stats.sends, 0);
      assert.deepEqual(await body.finish(authorization), response);
      assert.deepEqual(stats.inputs, [request]); assert.equal(stats.sends, 1); assert.equal(stats.secrets, 1);
    }
  }
});

test('RB03 one-byte collection never authenticates, reads credentials or sends before explicit finish', async () => {
  const { request, response } = example(), { api, stats } = await boot(response), body = api.createBody();
  for (const byte of bytes(request)) {
    receiving(body.write(Uint8Array.of(byte))); assert.equal(stats.secrets, 0); assert.equal(stats.sends, 0);
  }
  await settle(); assert.equal(stats.sends, 0);
  assert.deepEqual(await body.finish(authorization), response); assert.equal(stats.sends, 1);
});

test('RB04 an apparently complete JSON prefix can be aborted without dispatch or reusable state', async () => {
  const { request } = example(), { api, stats } = await boot(), body = api.createBody();
  receiving(body.write(bytes(request))); await settle();
  assert.equal(stats.secrets, 0); assert.equal(stats.sends, 0);
  assert.equal(body.abort().diagnostic, 'BODY_ABORTED');
  rejected(await body.finish(authorization), 'INVALID_REQUEST');
  assert.equal(body.write(bytes(' ')).diagnostic, 'BODY_STATE_INVALID');
  assert.equal(body.abort().diagnostic, 'BODY_STATE_INVALID'); assert.equal(stats.sends, 0);
});

test('RB05 exact 256 KiB is accepted but cumulative overflow is terminal and uncorrelated', async () => {
  assert.equal(LIMITS.request_bytes, 262144); assert.equal(LIMITS.response_bytes, 1048576);
  const { request, response } = example(), raw = bytes(request);
  const exact = Buffer.concat([raw, Buffer.alloc(LIMITS.request_bytes - raw.length, 32)]);
  const { api, stats } = await boot(response), body = api.createBody();
  receiving(body.write(exact.subarray(0, 131072))); receiving(body.write(exact.subarray(131072)));
  assert.deepEqual(await body.finish(authorization), response); assert.equal(stats.sends, 1);
  for (const whole of [false, true]) {
    const h = await boot(), b = h.api.createBody({ raw_bytes: Infinity });
    if (!whole) receiving(b.write(exact));
    const bad = b.write(whole ? Buffer.alloc(LIMITS.request_bytes + 1) : bytes(' '));
    assert.equal(bad.diagnostic, 'RAW_BYTES_EXCEEDED'); rejected(bad.response, 'INVALID_REQUEST');
    rejected(await b.finish(authorization), 'INVALID_REQUEST');
    assert.equal(h.stats.secrets, 0); assert.equal(h.stats.sends, 0);
  }
});

test('RB06 finish consumes synchronously and cannot replay while the first SDK call is pending', async () => {
  const { request, response } = example(); let ready, resolveFetch;
  const entered = new Promise(resolve => { ready = resolve; });
  const { api, stats } = await boot(response, { onFetch() { ready(); return new Promise(resolve => { resolveFetch = resolve; }); } });
  const body = api.createBody(); body.write(bytes(request)); const first = body.finish(authorization);
  rejected(await body.finish(authorization), 'INVALID_REQUEST');
  assert.equal(body.write(bytes(' ')).diagnostic, 'BODY_STATE_INVALID'); assert.equal(body.abort().diagnostic, 'BODY_STATE_INVALID');
  await entered; assert.equal(stats.sends, 1); assert.equal(stats.secrets, 1);
  resolveFetch(reply(response)); assert.deepEqual(await first, response);
  rejected(await body.finish(authorization), 'INVALID_REQUEST'); assert.equal(stats.sends, 1);
});

test('RB07 malformed UTF8, duplicate names, lossy numbers, BOM, truncation and extra documents never send', async () => {
  const { request } = example(), text = JSON.stringify(request), search = example('knowledge.search').request;
  search.body.page.limit = 1; const valid = JSON.stringify(search), rounded = valid.replace('"limit":1', '"limit":1.0000000000000001');
  assert.notEqual(rounded, valid);
  const duplicate = text.slice(0, -1) + ',"oper\\u0061tion":"knowledge.get"}';
  for (const input of [bytes(duplicate), bytes(rounded), bytes('\ufeff' + text), bytes(text.slice(0, -1)), bytes(text + '{}'), Buffer.from([0x22, 0xc0, 0xaf, 0x22])]) {
    const { api, stats } = await boot(), body = api.createBody();
    receiving(body.write(input.subarray(0, 3))); receiving(body.write(input.subarray(3)));
    rejected(await body.finish(authorization), 'INVALID_REQUEST'); assert.equal(stats.secrets, 0); assert.equal(stats.sends, 0);
  }
});

test('RB08 all nine unsupported valid operations still fail before credentials or SDK work', async () => {
  const { api, stats } = await boot();
  const operations = Object.keys(manifest.operations).filter(op => !['knowledge.get', 'knowledge.search'].includes(op));
  assert.equal(operations.length, 9);
  for (const operation of operations) {
    const { request } = example(operation), body = api.createBody(); body.write(bytes(request));
    rejected(await body.finish(authorization), 'INVALID_REQUEST', request);
  }
  assert.equal(stats.secrets, 0); assert.equal(stats.sends, 0);
});

test('RB09 disabled, invalid identity/options and pre-abort stay closed; exotic byte chunks fail before finish', async () => {
  const { request } = example();
  for (const [extra, auth, options, code] of [
    [{ enabled: false }, authorization, {}, 'UNAVAILABLE'], [{}, undefined, {}, 'UNAUTHENTICATED'],
    [{}, 'Bearer invalid.synthetic.signature', {}, 'UNAUTHENTICATED'], [{}, authorization, { signal: {} }, 'INVALID_REQUEST'],
    [{}, authorization, { signal: AbortSignal.abort() }, 'UNAVAILABLE'],
  ]) {
    const { api, stats } = await boot(undefined, extra), body = api.createBody(); body.write(bytes(request));
    rejected(await body.finish(auth, options), code, request); assert.equal(stats.secrets, 0); assert.equal(stats.sends, 0);
  }
  for (const input of ['{}', {}, new Uint16Array(2), new Uint8Array(new SharedArrayBuffer(2))]) {
    const { api, stats } = await boot(), body = api.createBody(); const invalid = body.write(input);
    assert.equal(invalid.diagnostic, 'RAW_INPUT_INVALID'); rejected(invalid.response, 'INVALID_REQUEST');
    rejected(await body.finish(authorization), 'INVALID_REQUEST'); assert.equal(stats.secrets, 0); assert.equal(stats.sends, 0);
  }
});

test('RB10 identity is verified at finish, not cached while a request body is being received', async () => {
  const { request } = example(); let time = epoch;
  const { api, stats } = await boot(undefined, { clock: () => time }), body = api.createBody();
  receiving(body.write(bytes(request))); assert.equal(stats.secrets, 0);
  time = epoch + 300; rejected(await body.finish(authorization), 'UNAUTHENTICATED', request);
  assert.equal(stats.secrets, 0); assert.equal(stats.sends, 0);
});

test('RB11 streamed and complete calls share capacity until timed-out local work actually settles', async () => {
  const { request, response } = example(); let ready, resolveFetch, cancelled = false;
  const entered = new Promise(resolve => { ready = resolve; });
  const { api, stats } = await boot(response, { timeoutMs: 80, maxInFlight: 1, onFetch(_args, _init, counts) {
    if (counts.sends > 1) return reply(response);
    ready(); return new Promise(resolve => { resolveFetch = resolve; });
  } });
  const body = api.createBody(); body.write(bytes(request)); const pending = body.finish(authorization);
  await entered;
  rejected(await api.dispatch(bytes(request), authorization), 'UNAVAILABLE', request);
  const blocked = api.createBody(); blocked.write(bytes(request)); rejected(await blocked.finish(authorization), 'UNAVAILABLE', request);
  assert.equal(stats.secrets, 1); assert.equal(stats.sends, 1);
  rejected(await pending, 'UNAVAILABLE', request);
  const stillBlocked = api.createBody(); stillBlocked.write(bytes(request)); rejected(await stillBlocked.finish(authorization), 'UNAVAILABLE', request);
  resolveFetch(reply(response, new ReadableStream({ cancel() { cancelled = true; } })));
  await settle(); assert.equal(cancelled, true);
  const next = api.createBody(); next.write(bytes(request)); assert.deepEqual(await next.finish(authorization), response);
  assert.equal(stats.secrets, 2); assert.equal(stats.sends, 2);
});

test('RB12 finish forwards AbortSignal without retry or treating abort as remote rollback', async () => {
  const { request, response } = example(); const controller = new AbortController(); let ready, cancelled = false, signal;
  const entered = new Promise(resolve => { ready = resolve; });
  const stream = new ReadableStream({ cancel() { cancelled = true; } });
  const { api, stats } = await boot(response, { onFetch(_args, init) { signal = init.signal; ready(); return reply(response, stream); } });
  const body = api.createBody(); body.write(bytes(request)); const pending = body.finish(authorization, { signal: controller.signal });
  await entered; controller.abort(new Error('SYNTHETIC_PRIVATE_FAILURE'));
  rejected(await pending, 'UNAVAILABLE', request); await settle();
  assert.equal(signal.aborted, true); assert.equal(cancelled, true); assert.equal(stats.sends, 1);
});

test('RB13 independent interleaved collectors cannot exchange request IDs or cached credentials', async () => {
  const a = example(), b = example(); b.request.request_id = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc'; b.response.request_id = b.request.request_id;
  const expected = new Map([[a.request.request_id, a.response], [b.request.request_id, b.response]]);
  const { api, stats } = await boot(undefined, { onFetch(args) { return reply(expected.get(args.p_request.request_id)); } });
  const left = api.createBody(), right = api.createBody(), x = bytes(a.request), y = bytes(b.request);
  left.write(x.subarray(0, 13)); right.write(y.subarray(0, 71)); left.write(x.subarray(13)); right.write(y.subarray(71));
  assert.equal(stats.secrets, 0); assert.equal(stats.sends, 0);
  const result = await Promise.all([left.finish(authorization), right.finish(authorization)]);
  assert.deepEqual(result, [a.response, b.response]); assert.equal(stats.sends, 2); assert.equal(stats.secrets, 2);
  assert.deepEqual(new Set(stats.inputs.map(r => r.request_id)), new Set(expected.keys()));
  assert.equal(new Set(stats.sentCredentials).size, 2);
});

test('RB14 streamed request completion retains strict full-size response validation and immutable DTOs', async () => {
  const { request, response } = example();
  response.data.item.payload = { chunks: Array(62).fill('x'.repeat(16384)), late: 1 };
  const text = JSON.stringify(response); assert(Buffer.byteLength(text) > 1000000 && Buffer.byteLength(text) < LIMITS.response_bytes);
  const { api, stats } = await boot(response), body = api.createBody(); body.write(bytes(request));
  const result = await body.finish(authorization); assert.deepEqual(result, response);
  assert(Object.isFrozen(result)); assert(Object.isFrozen(result.data.item.payload.chunks)); assert.equal(stats.sends, 1);
  const h = await boot(response, { onFetch() { return reply(response, text.replace('"late":1', '"late":1.0000000000000001')); } });
  const bad = h.api.createBody(); bad.write(bytes(request));
  rejected(await bad.finish(authorization), 'INTEGRITY_ERROR', request); assert.equal(h.stats.sends, 1);
});
