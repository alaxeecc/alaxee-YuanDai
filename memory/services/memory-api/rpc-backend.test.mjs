import { networkAttemptCount } from '../../contracts/identity/supabase-es256/network-guard.mjs';
import test, { after } from 'node:test';
import assert from 'node:assert/strict';
import { setImmediate as settle } from 'node:timers/promises';
import { createReadRpcBackend, RPC_READ_PROFILE as PROFILE, RPC_READ_LIMITS as LIMITS } from './rpc-backend.mjs';
import { manifest, readFixtureCases, validateExchange } from '../../contracts/memory-api/validate.mjs';

// Actual official SDK + existing strict decoder/validator/jose verifier. Only HTTP is injected.
// No listener, native HTTP, PG harness, cloud, real JWT, or private data is used.
const origin = 'https://rpc-fixture.invalid', endpoint = origin + PROFILE.path;
const epoch = 1800000000, subject = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', session = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const key = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign', 'verify']);
const jwk = { ...await crypto.subtle.exportKey('jwk', key.publicKey), kid: 'rpc-fixture', alg: 'ES256', use: 'sig' };
const encode = value => Buffer.from(typeof value === 'string' ? value : JSON.stringify(value)).toString('base64url');
const bytes = value => Buffer.from(typeof value === 'string' ? value : JSON.stringify(value));
async function mint(changes = {}) {
  const payload = { iss: origin + '/auth/v1', aud: 'authenticated', sub: subject, session_id: session,
    iat: epoch - 10, exp: epoch + 300, role: 'authenticated', is_anonymous: false, aal: 'aal1', ...changes };
  const data = encode({ alg: 'ES256', typ: 'JWT', kid: 'rpc-fixture' }) + '.' + encode(payload);
  // Test-only signing; production verification is performed by the unchanged jose-based verifier.
  const signature = await crypto.subtle.sign({ name: 'ECDSA', hash: 'SHA-256' }, key.privateKey, bytes(data));
  return data + '.' + Buffer.from(signature).toString('base64url');
}
const userToken = await mint(), authorization = 'Bearer ' + userToken;
// Intentionally unsigned credential SHAPES for the injected transport; no usable gateway credential is created.
const gateway = (role = PROFILE.gateway_role, n = 1) => encode({ alg: 'ES256', typ: 'JWT' }) + '.'
  + encode({ role, synthetic_sequence: n }) + '.' + encode('not-a-signature');
const apiKey = 'sb_publishable_synthetic_fixture_only', privateText = 'SYNTHETIC_DO_NOT_ECHO';
const fixtures = readFixtureCases(new URL('../../contracts/memory-api/v0.1/cases.jsonl', import.meta.url));
function example(operation = 'knowledge.get') {
  const value = structuredClone(fixtures.find(c => c.id === operation.replace('.', '_') + '_exchange_ok').value);
  if (['knowledge.get', 'knowledge.search'].includes(operation)) {
    // Explicit public-fixture adaptation to the EXISTING active/empty-provenance read profile, not a DB projection.
    for (const item of value.response.data.items ?? [value.response.data.item]) {
      item.lifecycle_state = 'active'; item.assertion_basis = 'observed';
      item.source_refs = []; item.evidence_refs = []; item.verification_at = null;
    }
  }
  assert(validateExchange(value.request, value.response).valid);
  return value;
}
function response(value, settings = {}) {
  const body = Object.hasOwn(settings, 'body') ? settings.body : JSON.stringify(value);
  const headers = new Headers({ 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' });
  if (typeof body === 'string') headers.set('content-length', String(Buffer.byteLength(body)));
  for (const [k, v] of Object.entries(settings.headers ?? {})) v === null ? headers.delete(k) : headers.set(k, v);
  const result = new Response(body, { status: settings.status ?? 200, headers });
  Object.defineProperty(result, 'url', { value: settings.url ?? endpoint });
  if (settings.redirected) Object.defineProperty(result, 'redirected', { value: true });
  return result;
}
function configuration(fetchImpl, extras = {}) {
  return { origin, enabled: true, fetchImpl,
    identity: { issuer: origin + '/auth/v1', publicJWKS: { keys: [structuredClone(jwk)] }, maxTokenLifetimeSeconds: 600, clock: () => epoch },
    credentials: () => ({ apiKey, gatewayToken: gateway() }), ...extras };
}
const backend = (fetchImpl, extras) => createReadRpcBackend(configuration(fetchImpl, extras));
function rejected(result, code, request) {
  assert.deepEqual(result, { api_version: '0.1', request_id: request?.request_id ?? null,
    operation: request?.operation ?? null, status: 'error', error: { code, retryable: code === 'UNAVAILABLE' } });
  assert(Object.isFrozen(result)); assert(Object.isFrozen(result.error));
  for (const text of [privateText, userToken, gateway(), apiKey, origin]) assert(!JSON.stringify(result).includes(text));
}
after(() => { assert.equal(networkAttemptCount(), 0); }); // Process tripwire, not an OS sandbox.

test('R01 construction is inert and activation is explicit; trusted configuration is pinned', async () => {
  let sends = 0, secrets = 0;
  const config = configuration(() => { sends++; }, { credentials: () => { secrets++; } });
  delete config.enabled;
  const api = await createReadRpcBackend(config);
  assert(Object.isFrozen(api));
  const { request } = example();
  rejected(await api.dispatch(bytes(request), authorization), 'UNAVAILABLE', request);
  assert.equal(sends, 0); assert.equal(secrets, 0);
  for (const extras of [{ origin: 'http://rpc-fixture.invalid' }, { origin: origin + '/' }, { origin: origin + '?x=1' },
    { origin: 'https://user:pass@rpc-fixture.invalid' }, { origin: 'https://RPC-fixture.invalid' },
    { enabled: 'true' }, { fetchImpl: null }, { timeoutMs: 0 }, { timeoutMs: 60001 }, { maxInFlight: 0 },
    { maxInFlight: 17 }, { credentials: null }, { headers: {} },
    { identity: { ...config.identity, issuer: 'https://another-fixture.invalid/auth/v1' } }]) {
    await assert.rejects(createReadRpcBackend({ ...config, ...extras }), { name: 'TypeError', message: 'INVALID_RPC_CONFIGURATION' });
  }
  await assert.rejects(createReadRpcBackend({ get origin() { throw new Error(privateText); } }), { message: 'INVALID_RPC_CONFIGURATION' });
});

test('R02 get/search use the actual SDK to make exactly one fixed POST with separate gateway and user identities', async () => {
  for (const operation of ['knowledge.get', 'knowledge.search']) {
    const { request, response: expected } = example(operation);
    if (operation === 'knowledge.search') request.body.page.cursor = 'A'.repeat(43); // Forwarded only; not an exercised DB cursor.
    let sends = 0;
    const api = await backend((url, init) => {
      sends++;
      assert.equal(url, endpoint); assert.equal(init.method, 'POST');
      assert.equal(init.redirect, 'error'); assert.equal(init.credentials, 'omit'); assert.equal(init.cache, 'no-store');
      assert.equal(init.referrerPolicy, 'no-referrer'); assert(init.signal instanceof AbortSignal);
      const h = new Headers(init.headers);
      assert.equal(h.get('authorization'), 'Bearer ' + gateway()); assert.notEqual(h.get('authorization'), authorization);
      assert.equal(h.get('apikey'), apiKey); assert.equal(h.get('content-profile'), PROFILE.schema);
      assert.equal(h.get('content-type'), 'application/json'); assert.equal(h.get('accept'), 'application/json');
      assert.equal(h.get('accept-encoding'), 'identity'); assert.equal(h.get('content-length'), String(Buffer.byteLength(init.body)));
      assert(!h.has('prefer')); assert(!h.has('cookie')); assert(!h.has('x-retry-count'));
      const args = JSON.parse(init.body);
      assert.deepEqual(Object.keys(args).sort(), ['p_identity', 'p_profile', 'p_request']);
      assert.equal(args.p_profile, PROFILE.id); assert.deepEqual(args.p_request, request);
      assert.deepEqual(args.p_identity, { issuer: origin + '/auth/v1', subject, session_id: session, issued_at: epoch - 10, expires_at: epoch + 300 });
      assert(!init.body.includes(userToken)); assert(!init.body.includes(gateway()));
      assert(!Object.hasOwn(args.p_identity, 'owner_id')); assert(!Object.hasOwn(args.p_identity, 'authorization_granted'));
      return response(expected);
    });
    const actual = await api.dispatch(bytes(request), authorization);
    assert.deepEqual(actual, expected); assert(Object.isFrozen(actual)); assert(Object.isFrozen(actual.data));
    assert.equal(sends, 1);
  }
});

test('R03 strict raw decoding and all nine unsupported operations fail before credentials or HTTP', async () => {
  let sends = 0, secrets = 0;
  const api = await backend(() => { sends++; }, { credentials: () => { secrets++; } });
  const { request } = example(), text = JSON.stringify(request);
  for (const body of [text.slice(0, -1), text + '{}', text.slice(0, -1) + ',"operation":"knowledge.get"}',
    JSON.stringify({ ...request, owner_id: subject }), new Uint8Array([0x22, 0xc0, 0xaf, 0x22]),
    bytes(' '.repeat(LIMITS.request_bytes + 1))]) {
    rejected(await api.dispatch(body instanceof Uint8Array ? body : bytes(body), authorization), 'INVALID_REQUEST');
  }
  const others = Object.keys(manifest.operations).filter(op => !['knowledge.get', 'knowledge.search'].includes(op));
  assert.equal(others.length, 9);
  for (const op of others) {
    const r = example(op).request;
    rejected(await api.dispatch(bytes(r), authorization), 'INVALID_REQUEST', r);
  }
  assert.equal(sends, 0); assert.equal(secrets, 0);
});

test('R04 a Bearer shape, context or valid signature from the wrong identity profile grants nothing', async () => {
  const { request } = example(); let sends = 0, secrets = 0;
  const api = await backend(() => { sends++; }, { credentials: () => { secrets++; } });
  const parts = userToken.split('.'), signature = Buffer.from(parts[2], 'base64url'); signature[0] ^= 1;
  const tampered = parts.slice(0, 2).join('.') + '.' + signature.toString('base64url');
  for (const auth of [undefined, '', 'Bearer synthetic.header.signature', 'Bearer ' + tampered,
    'Bearer ' + await mint({ exp: epoch }), 'Bearer ' + await mint({ role: 'service_role' }),
    'Bearer ' + await mint({ iss: 'https://other-fixture.invalid/auth/v1' })]) {
    rejected(await api.dispatch(bytes(request), auth), 'UNAUTHENTICATED', request);
  }
  assert.equal(sends, 0); assert.equal(secrets, 0);
});

test('R05 broad/invalid gateway credentials and secret-provider failures never reach transport', async () => {
  const { request } = example(); let sends = 0;
  const duplicateRole = encode({ alg: 'ES256' }) + '.' + encode('{"role":"service_role","role":"' + PROFILE.gateway_role + '"}') + '.' + encode('unsigned');
  for (const supplied of [{ apiKey, gatewayToken: gateway('service_role') }, { apiKey, gatewayToken: gateway('authenticated') },
    { apiKey, gatewayToken: gateway('anon') }, { apiKey, gatewayToken: 'not-a-token' }, { apiKey, gatewayToken: duplicateRole },
    { apiKey: 'sb_secret_synthetic_only', gatewayToken: gateway() }, { apiKey, gatewayToken: gateway(), extra: privateText },
    { get apiKey() { throw new Error(privateText); }, gatewayToken: gateway() }]) {
    const api = await backend(() => { sends++; }, { credentials: () => supplied });
    rejected(await api.dispatch(bytes(request), authorization), 'UNAVAILABLE', request);
  }
  const api = await backend(() => { sends++; }, { credentials: () => { throw new Error(privateText); } });
  rejected(await api.dispatch(bytes(request), authorization), 'UNAVAILABLE', request);
  assert.equal(sends, 0);
});

test('R06 only correlated domain-error envelopes from a complete HTTP 200 are forwarded', async () => {
  for (const [operation, codes] of [['knowledge.get', ['UNAUTHENTICATED', 'FORBIDDEN', 'NOT_FOUND', 'UNAVAILABLE', 'INTEGRITY_ERROR']],
    ['knowledge.search', ['STALE_CURSOR']]]) {
    const { request } = example(operation);
    for (const code of codes) {
      const expected = { api_version: '0.1', request_id: request.request_id, operation, status: 'error', error: { code, retryable: code === 'UNAVAILABLE' } };
      let sends = 0;
      const api = await backend(() => { sends++; return response(expected); });
      assert.deepEqual(await api.dispatch(bytes(request), authorization), expected);
      assert.equal(sends, 1); // Forwarding an error is not evidence that SQL enforced it.
    }
  }
});

test('R07 HTTP 404/empty/redirect/503/520 and transport errors cannot become NOT_FOUND, empty search or a retry', async () => {
  const { request, response: expected } = example('knowledge.search');
  for (const settings of [{ status: 404, body: '[]' }, { status: 404, body: '' }, { status: 204, body: null },
    { status: 503 }, { status: 520 }, { status: 302 }, { redirected: true }, { url: origin + '/other' },
    { url: 'https://other-fixture.invalid' + PROFILE.path }]) {
    let sends = 0;
    const api = await backend(() => { sends++; return response(expected, settings); });
    rejected(await api.dispatch(bytes(request), authorization), 'UNAVAILABLE', request);
    assert.equal(sends, 1);
  }
  let sends = 0;
  const api = await backend(() => { sends++; throw new Error(privateText + userToken); });
  rejected(await api.dispatch(bytes(request), authorization), 'UNAVAILABLE', request);
  assert.equal(sends, 1);
});

test('R08 malformed JSON, precision loss, bad correlation, missing metadata and changed target fail closed', async () => {
  const { request, response: expected } = example(), text = JSON.stringify(expected);
  const wrongTarget = structuredClone(expected); wrongTarget.data.item.record_id = subject;
  const missing = structuredClone(expected); delete missing.data.item.created_at;
  const wrongId = { ...expected, request_id: subject };
  const rounded = text.replace('"version":1', '"version":1.0000000000000001'); assert.notEqual(rounded, text);
  for (const body of [text.slice(0, -1), text + '{}', text.slice(0, -1) + ',"status":"ok"}', rounded,
    new Uint8Array([0x22, 0xc0, 0xaf, 0x22]), '[]', JSON.stringify(wrongTarget), JSON.stringify(missing), JSON.stringify(wrongId),
    JSON.stringify({ api_version: '0.1', request_id: null, operation: null, status: 'error', error: { code: 'UNAVAILABLE', retryable: true } })]) {
    const api = await backend(() => response(expected, { body }));
    rejected(await api.dispatch(bytes(request), authorization), 'INTEGRITY_ERROR', request);
  }
  const search = example('knowledge.search'); search.response.data.items[0].title = 'Wrong query';
  const api = await backend(() => response(search.response));
  rejected(await api.dispatch(bytes(search.request), authorization), 'INTEGRITY_ERROR', search.request);
});

test('R09 wrong media/cache/encoding/cookies/transaction preferences and invalid lengths are not accepted', async () => {
  const { request, response: expected } = example();
  for (const settings of [{ body: null }, { headers: { 'content-type': 'text/html' } },
    { headers: { 'cache-control': null } }, { headers: { 'content-encoding': 'identity' } },
    { headers: { 'set-cookie': 'synthetic=not-a-session' } }, { headers: { 'preference-applied': 'tx=rollback' } },
    { headers: { 'content-length': '00' } }, { headers: { 'content-length': '1' } },
    { headers: { 'content-length': String(LIMITS.response_bytes + 1) } }]) {
    const api = await backend(() => response(expected, settings));
    rejected(await api.dispatch(bytes(request), authorization), 'INTEGRITY_ERROR', request);
  }
});

test('R10 strict streaming accepts split UTF8 and the exact cap; excess, declared mismatch and stream failure reject', async () => {
  const { request, response: expected } = example(); expected.data.item.payload = { text: '中文😀' };
  const encoded = bytes(expected), at = encoded.indexOf(bytes('😀')) + 1;
  const split = new ReadableStream({ start(c) { c.enqueue(encoded.subarray(0, at)); c.enqueue(encoded.subarray(at)); c.close(); } });
  assert.deepEqual(await (await backend(() => response(expected, { body: split }))).dispatch(bytes(request), authorization), expected);
  const exact = encoded.toString() + ' '.repeat(LIMITS.response_bytes - encoded.length);
  assert.equal(Buffer.byteLength(exact), LIMITS.response_bytes);
  assert.deepEqual(await (await backend(() => response(expected, { body: exact }))).dispatch(bytes(request), authorization), expected);
  for (const settings of [{ body: exact + ' ', headers: { 'content-length': null } },
    { headers: { 'content-length': String(encoded.length + 1) } }]) {
    rejected(await (await backend(() => response(expected, settings))).dispatch(bytes(request), authorization), 'INTEGRITY_ERROR', request);
  }
  let pulls = 0, cancelled = false;
  const over = new ReadableStream({ pull() { pulls++; }, cancel() { cancelled = true; } }, { highWaterMark: 0 });
  const api = await backend(() => response(expected, { body: over, headers: { 'content-length': String(LIMITS.response_bytes + 1) } }));
  rejected(await api.dispatch(bytes(request), authorization), 'INTEGRITY_ERROR', request);
  await settle(); assert.equal(pulls, 0); assert.equal(cancelled, true);
  const broken = new ReadableStream({ start(c) { c.error(new Error(privateText)); } });
  rejected(await (await backend(() => response(expected, { body: broken }))).dispatch(bytes(request), authorization), 'UNAVAILABLE', request);
});

test('R11 a complete JSON prefix without EOF never publishes a result', async () => {
  const { request, response: expected } = example(); let cancelled = false, sends = 0;
  const stream = new ReadableStream({ start(c) { c.enqueue(bytes(expected)); }, cancel() { cancelled = true; } });
  const api = await backend(() => { sends++; return response(expected, { body: stream }); }, { timeoutMs: 60 });
  rejected(await api.dispatch(bytes(request), authorization), 'UNAVAILABLE', request);
  await settle(); assert.equal(cancelled, true); assert.equal(sends, 1);
});

test('R12 timeout retains capacity until an uncooperative local fetch actually settles, then cancels its late body', async () => {
  const { request, response: expected } = example();
  let sends = 0, resolveFetch, cancelled = false, transportSignal;
  const api = await backend((_url, init) => {
    sends++; transportSignal = init.signal;
    return sends === 1 ? new Promise(resolve => { resolveFetch = resolve; }) : response(expected);
  }, { timeoutMs: 60, maxInFlight: 1 });
  rejected(await api.dispatch(bytes(request), authorization), 'UNAVAILABLE', request);
  assert.equal(sends, 1); assert.equal(transportSignal.aborted, true);
  rejected(await api.dispatch(bytes(request), authorization), 'UNAVAILABLE', request);
  assert.equal(sends, 1);
  const late = new ReadableStream({ cancel() { cancelled = true; } });
  resolveFetch(response(expected, { body: late }));
  await settle(); assert.equal(cancelled, true);
  assert.deepEqual(await api.dispatch(bytes(request), authorization), expected); assert.equal(sends, 2);
});

test('R13 abort and an overdue event-loop callback cannot publish a successful result', async () => {
  const { request, response: expected } = example(); let sends = 0;
  const api = await backend(() => { sends++; return response(expected); });
  const early = new AbortController(); early.abort(new Error(privateText));
  rejected(await api.dispatch(bytes(request), authorization, { signal: early.signal }), 'UNAVAILABLE', request);
  assert.equal(sends, 0);
  const controller = new AbortController(); let ready;
  const invoked = new Promise(resolve => { ready = resolve; });
  const pending = await backend(() => { sends++; ready(); return response(expected, { body: new ReadableStream() }); });
  const work = pending.dispatch(bytes(request), authorization, { signal: controller.signal });
  await invoked; controller.abort(new Error(privateText));
  rejected(await work, 'UNAVAILABLE', request); assert.equal(sends, 1);
  const overdue = await backend(() => {
    const end = performance.now() + 90;
    while (performance.now() < end) { /* Explicit controlled event-loop fault, not a performance test. */ }
    return response(expected);
  }, { timeoutMs: 60 });
  rejected(await overdue.dispatch(bytes(request), authorization), 'UNAVAILABLE', request);
});

test('R14 body/config snapshots precede awaits; credentials are obtained anew, not accepted from request JSON', async () => {
  const { request, response: expected } = example(); let secrets = 0, sends = 0;
  const config = configuration((_url, init) => {
    sends++; assert.equal(new Headers(init.headers).get('authorization'), 'Bearer ' + gateway(PROFILE.gateway_role, sends));
    assert.deepEqual(JSON.parse(init.body).p_request, request); return response(expected);
  }, { credentials: () => ({ apiKey, gatewayToken: gateway(PROFILE.gateway_role, ++secrets) }) });
  const creating = createReadRpcBackend(config);
  config.origin = 'https://wrong-fixture.invalid'; config.enabled = false; config.identity.publicJWKS.keys[0].x = 'A'.repeat(43);
  const api = await creating;
  const input = bytes(request), call = api.dispatch(input, authorization); input.fill(0);
  assert.deepEqual(await call, expected);
  assert.deepEqual(await api.dispatch(bytes(request), authorization), expected);
  assert.equal(secrets, 2); assert.equal(sends, 2);
});

test('R15 unsupported provenance and lifecycle are rejected whole, and management search never sends', async () => {
  const { request, response: expected } = example();
  for (const field of ['source_refs', 'evidence_refs', 'verification_at', 'lifecycle_state']) {
    const result = structuredClone(expected);
    result.data.item[field] = field === 'verification_at' ? result.data.item.created_at
      : field === 'lifecycle_state' ? 'candidate' : [{ id: subject, version: 1 }];
    if (field === 'verification_at') {
      result.data.item.assertion_basis = 'tool_verified';
      result.data.item.evidence_refs = [{ id: subject, version: 1 }];
    }
    assert(validateExchange(request, result).valid);
    const api = await backend(() => response(result));
    rejected(await api.dispatch(bytes(request), authorization), field === 'lifecycle_state' ? 'INTEGRITY_ERROR' : 'UNAVAILABLE', request);
  }
  const search = example('knowledge.search'); search.request.body.filter.states = ['candidate'];
  let sends = 0, secrets = 0;
  const api = await backend(() => { sends++; }, { credentials: () => { secrets++; } });
  rejected(await api.dispatch(bytes(search.request), authorization), 'FORBIDDEN', search.request);
  assert.equal(sends, 0); assert.equal(secrets, 0);
});

test('R16 identity expiry during a backend call is rechecked before publication', async () => {
  const { request, response: expected } = example(); let time = epoch, sends = 0;
  const config = configuration(() => { sends++; time = epoch + 300; return response(expected); });
  config.identity.clock = () => time;
  const api = await createReadRpcBackend(config);
  rejected(await api.dispatch(bytes(request), authorization), 'UNAUTHENTICATED', request);
  assert.equal(sends, 1);
});

// Full-response extension: original R01-R16 above are preserved verbatim.
function largeRpcExample(operation = 'knowledge.get') {
  const value = example(operation), item = value.response.data.item ?? value.response.data.items[0];
  item.payload = { chunks: Array.from({ length: 62 }, (_, i) => String.fromCharCode(65 + i % 26).repeat(16384)), late: 1 };
  assert(validateExchange(value.request, value.response).valid);
  const size = bytes(value.response).length;
  assert(size > 1000000 && size < LIMITS.response_bytes);
  return value;
}

test('R17 genuine large get/search DTOs traverse the actual SDK once and remain complete', async () => {
  assert.equal(LIMITS.request_bytes, 262144); assert.equal(LIMITS.rpc_request_bytes, 266240);
  assert.equal(LIMITS.response_bytes, 1048576);
  for (const operation of ['knowledge.get', 'knowledge.search']) {
    const { request, response: expected } = largeRpcExample(operation), encoded = bytes(expected);
    for (const declared of [String(encoded.length), null]) {
      let sends = 0;
      const stream = new ReadableStream({ start(c) {
        for (const part of [encoded.subarray(0, 262143), encoded.subarray(262143, 262145), encoded.subarray(262145)]) c.enqueue(part);
        c.close();
      } });
      const api = await backend(() => { sends++; return response(expected, { body: stream, headers: { 'content-length': declared } }); });
      const actual = await api.dispatch(bytes(request), authorization);
      assert.deepEqual(actual, expected); assert.equal(sends, 1);
      assert(Object.isFrozen((actual.data.item ?? actual.data.items[0]).payload.chunks));
    }
  }
});

test('R18 the real SDK never sees malformed JSON or lossy numbers hidden beyond 256 KiB', async () => {
  const { request, response: expected } = largeRpcExample(), text = JSON.stringify(expected);
  assert(text.indexOf('"late":1') > 262144);
  const duplicate = text.slice(0, -1) + ',"sta\\u0074us":"ok"}';
  const rounded = text.replace('"late":1', '"late":1.0000000000000001');
  for (const body of [duplicate, rounded, text + '{}', Buffer.concat([bytes(text), Buffer.from([0xe2, 0x82])])]) {
    let sends = 0;
    const api = await backend(() => { sends++; return response(expected, { body }); });
    rejected(await api.dispatch(bytes(request), authorization), 'INTEGRITY_ERROR', request); assert.equal(sends, 1);
  }
});

test('R19 a large complete JSON prefix without EOF cannot bypass the original deadline or no-retry rule', async () => {
  const { request, response: expected } = largeRpcExample(); let sends = 0, cancelled = false;
  const stream = new ReadableStream({ start(c) { c.enqueue(bytes(expected)); }, cancel() { cancelled = true; } });
  const api = await backend(() => { sends++; return response(expected, { body: stream }); }, { timeoutMs: 60 });
  rejected(await api.dispatch(bytes(request), authorization), 'UNAVAILABLE', request);
  await settle(); assert.equal(sends, 1); assert.equal(cancelled, true);
});

test('R20 request raw bytes remain capped before identity, credentials or SDK transport', async () => {
  const { request } = example(); const text = JSON.stringify(request);
  const oversized = bytes(text + ' '.repeat(LIMITS.request_bytes + 1 - Buffer.byteLength(text)));
  let sends = 0, secrets = 0;
  const api = await backend(() => { sends++; }, { credentials: () => { secrets++; return { apiKey, gatewayToken: gateway() }; } });
  rejected(await api.dispatch(oversized, authorization), 'INVALID_REQUEST');
  assert.equal(secrets, 0); assert.equal(sends, 0);
  await assert.rejects(backend(() => {}, { response_bytes: Infinity }), { message: 'INVALID_RPC_CONFIGURATION' });
});

test('R21 bounded seven-digit lengths still reject malformed, mismatched and oversized declarations', async () => {
  const { request, response: expected } = example();
  for (const length of ['01048576', '+1048576', '1048576.0', '1e6', '1048576,1048576', '1048576', '1048577', '9999999']) {
    let sends = 0;
    const api = await backend(() => { sends++; return response(expected, { headers: { 'content-length': length } }); });
    rejected(await api.dispatch(bytes(request), authorization), 'INTEGRITY_ERROR', request); assert.equal(sends, 1);
  }
});
