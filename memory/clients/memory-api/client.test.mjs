import test from 'node:test';
import assert from 'node:assert/strict';
import { setImmediate as settle } from 'node:timers/promises';
import { createMemoryApiClient, MemoryApiClientError, CLIENT_LIMITS } from './client.mjs';
import { manifest, readFixtureCases } from '../../contracts/memory-api/validate.mjs';

// Reuse only the eleven public example exchanges. Do not run or regenerate the old contract suite.
const cases = readFixtureCases(new URL('../../contracts/memory-api/v0.1/cases.jsonl', import.meta.url));
const examples = new Map(Object.keys(manifest.operations).map(operation => {
  const example = cases.find(item => item.id === operation.replace('.', '_') + '_exchange_ok');
  assert(example && example.type === 'exchange' && example.expect === 'valid');
  return [operation, example.value];
}));
const example = (operation = 'knowledge.get') => structuredClone(examples.get(operation));
const origin = 'https://memory.synthetic.invalid';
const endpoint = origin + manifest.transport.path;
const token = 'synthetic.header.signature'; // Deliberately not a verified JWT or real credential.
const options = () => ({ accessToken: token });
const privateText = 'SYNTHETIC_DO_NOT_ECHO';
const bytes = text => Buffer.from(text, 'utf8');

function reply(value, settings = {}) {
  const text = settings.body ?? JSON.stringify(value);
  const status = settings.status ?? (value.status === 'ok' ? manifest.operations[value.operation].success_http_status
    : manifest.error_http_status[value.error.code]);
  const headers = new Headers({ 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' });
  if (typeof text === 'string') headers.set('content-length', String(Buffer.byteLength(text)));
  for (const [name, v] of Object.entries(settings.headers ?? {})) v === null ? headers.delete(name) : headers.set(name, v);
  const response = new Response(text, { status, headers });
  // Response constructors have an empty URL. An injected response explicitly models the selected endpoint.
  Object.defineProperty(response, 'url', { value: settings.url ?? endpoint });
  if (settings.redirected) Object.defineProperty(response, 'redirected', { value: true });
  return response;
}
function localFailure(code, submission = 'unconfirmed') {
  return error => {
    assert(error instanceof MemoryApiClientError);
    assert.equal(error.code, code);
    assert.equal(error.message, code);
    assert.equal(error.submission, submission);
    assert(!Object.hasOwn(error, 'cause'));
    for (const secret of [privateText, token, origin]) assert(!JSON.stringify(error).includes(secret));
    return true;
  };
}
const client = (fetchImpl, timeoutMs = 30000) => createMemoryApiClient({ origin, fetchImpl, timeoutMs });

// No test starts a listener, invokes native fetch, contacts a database or uses private data.
test('C01 construction does not send; only an explicit canonical HTTPS origin is accepted', () => {
  let sends = 0;
  assert(Object.isFrozen(client(() => { sends++; })));
  assert.equal(sends, 0);
  for (const bad of ['http://memory.synthetic.invalid', origin + '/', origin + '/other', origin + '?q=1',
    origin + '#fragment', 'https://user:password@memory.synthetic.invalid', 'https://MEMORY.synthetic.invalid']) {
    assert.throws(() => createMemoryApiClient({ origin: bad }), localFailure('INVALID_CONFIGURATION', 'not_sent'));
  }
  for (const config of [{ origin, timeoutMs: 0 }, { origin, timeoutMs: 60001 }, { origin, fetchImpl: false },
    { origin, headers: { Authorization: privateText } }, { get origin() { throw new Error(privateText); } }]) {
    assert.throws(() => createMemoryApiClient(config), localFailure('INVALID_CONFIGURATION', 'not_sent'));
  }
});

test('C02 all eleven existing shapes are transported once and receive their exact validated DTO', async () => {
  assert.equal(examples.size, 11);
  for (const { request, response } of examples.values()) {
    let sends = 0;
    const api = client((url, init) => {
      sends++;
      assert.equal(url, endpoint);
      assert.equal(init.method, 'POST');
      assert.equal(init.headers.Authorization, 'Bearer ' + token);
      assert.equal(init.headers['Content-Type'], 'application/json');
      assert.equal(init.headers['Content-Length'], String(Buffer.byteLength(init.body)));
      assert.equal(init.redirect, 'error');
      assert.equal(init.credentials, 'omit');
      assert.equal(init.cache, 'no-store');
      assert.equal(init.referrerPolicy, 'no-referrer');
      assert(!Object.hasOwn(init.headers, 'Cookie'));
      assert.deepEqual(JSON.parse(init.body), request);
      return reply(response);
    });
    const result = await api.dispatch(request, options());
    assert.deepEqual(result, response);
    assert(Object.isFrozen(result));
    assert(Object.isFrozen(result.data));
    assert.equal(sends, 1);
    if (request.operation === 'knowledge.delete') assert.equal(result.data.state, 'accepted'); // Not erasure completion.
  }
});

test('C03 snapshot precedes awaits; credentials are supplied afresh and never added to knowledge JSON', async () => {
  const { request, response } = example('knowledge.propose');
  const expected = structuredClone(request), authorizations = [];
  const api = client((_url, init) => {
    authorizations.push(init.headers.Authorization);
    assert.deepEqual(JSON.parse(init.body), expected);
    assert(!init.body.includes(token));
    return reply(response);
  });
  const pending = api.dispatch(request, options());
  request.body.record.title = 'Changed after dispatch';
  request.idempotency_key = 'different_synthetic_key';
  await pending;
  await api.dispatch(expected, { accessToken: 'second.synthetic.token' });
  assert.deepEqual(authorizations, ['Bearer ' + token, 'Bearer second.synthetic.token']);
  assert.equal(expected.idempotency_key, examples.get('knowledge.propose').request.idempotency_key);
});

test('C04 invalid request, token, options and already-aborted work send nothing', async () => {
  let sends = 0;
  const api = client(() => { sends++; throw new Error(privateText); });
  const valid = example('knowledge.propose').request;
  const noKey = structuredClone(valid); delete noKey.idempotency_key;
  const spoof = { ...valid, owner_id: valid.request_id };
  for (const request of [noKey, spoof, { ...valid, operation: 'knowledge.export_all' }]) {
    await assert.rejects(api.dispatch(request, options()), localFailure('INVALID_REQUEST', 'not_sent'));
  }
  for (const accessToken of ['', 'not a JWT', token + '\r\nCookie: ' + privateText, 'x'.repeat(8193)]) {
    await assert.rejects(api.dispatch(valid, { accessToken }), localFailure('INVALID_ACCESS_TOKEN', 'not_sent'));
  }
  for (const opt of [undefined, { accessToken: token, headers: {} }, { accessToken: token, signal: {} },
    { get accessToken() { throw new Error(privateText); } }]) {
    await assert.rejects(api.dispatch(valid, opt), localFailure('INVALID_OPTIONS', 'not_sent'));
  }
  const controller = new AbortController(); controller.abort(new Error(privateText));
  await assert.rejects(api.dispatch(valid, { ...options(), signal: controller.signal }), localFailure('ABORTED', 'not_sent'));
  assert.equal(sends, 0);
});

test('C05 valid service errors remain errors, including uncorrelated gateway failures; no retry', async () => {
  const { request } = example('knowledge.revise');
  const failures = ['VERSION_CONFLICT', 'IDEMPOTENCY_CONFLICT', 'BUSY', 'UNAVAILABLE'].map(code => ({
    api_version: '0.1', request_id: request.request_id, operation: request.operation, status: 'error',
    error: { code, retryable: ['BUSY', 'UNAVAILABLE'].includes(code) },
  }));
  failures.push({ api_version: '0.1', request_id: null, operation: null, status: 'error', error: { code: 'UNAVAILABLE', retryable: true } });
  for (const response of failures) {
    let sends = 0;
    const result = await client(() => { sends++; return reply(response); }).dispatch(request, options());
    assert.deepEqual(result, response);
    assert.equal(result.status, 'error');
    assert(!Object.hasOwn(result, 'data'));
    assert.equal(sends, 1);
  }
});

test('C06 wrong correlation, target, mutation version and HTTP status cannot look successful', async () => {
  const { request, response } = example();
  const wrongId = structuredClone(response); wrongId.request_id = example('knowledge.propose').request.body.record.scope.project_id;
  const wrongTarget = structuredClone(response); wrongTarget.data.item.record_id = request.request_id;
  const halfCorrelation = { api_version: '0.1', request_id: request.request_id, operation: null,
    status: 'error', error: { code: 'UNAVAILABLE', retryable: true } };
  for (const bad of [wrongId, wrongTarget, halfCorrelation, { ...response, operation: 'knowledge.history' },
    { ...response, data: { items: [], next_cursor: null } }]) {
    await assert.rejects(client(() => reply(bad, { status: 200 })).dispatch(request, options()), localFailure('INVALID_RESPONSE'));
  }
  const deletion = example('knowledge.delete');
  await assert.rejects(client(() => reply(deletion.response, { status: 200 })).dispatch(deletion.request, options()), localFailure('INVALID_RESPONSE'));
  const revision = example('knowledge.revise'); revision.response.data.version++;
  await assert.rejects(client(() => reply(revision.response)).dispatch(revision.request, options()), localFailure('INVALID_RESPONSE'));
});

test('C07 wrong URL, redirects, HTML, compression and cacheable responses are refused', async () => {
  const { request, response } = example();
  for (const settings of [{ url: origin + '/other' }, { url: 'https://other.synthetic.invalid/memory/v0.1/dispatch' },
    { redirected: true }, { status: 302 }, { headers: { 'content-type': 'text/html' } },
    { headers: { 'content-encoding': 'gzip' } }, { headers: { 'cache-control': null } }]) {
    let sends = 0;
    await assert.rejects(client(() => { sends++; return reply(response, settings); }).dispatch(request, options()), localFailure('INVALID_RESPONSE'));
    assert.equal(sends, 1);
  }
});

test('C08 malformed UTF8, duplicate keys, numeric precision loss and trailing JSON are rejected', async () => {
  const { request, response } = example(), text = JSON.stringify(response);
  const duplicate = text.slice(0, -1) + ',"status":"ok"}';
  const rounded = text.replace('"version":1', '"version":1.0000000000000001');
  assert.notEqual(rounded, text);
  for (const body of [duplicate, rounded, text + '{}', text.slice(0, -1), new Uint8Array([0x22, 0xc0, 0xaf, 0x22])]) {
    await assert.rejects(client(() => reply(response, { body })).dispatch(request, options()), localFailure('INVALID_RESPONSE'));
  }
});

test('C09 bounded streaming accepts split UTF8 and the exact cap, but refuses declared or actual excess', async () => {
  const { request, response } = example(); response.data.item.payload = { text: '中文😀' };
  const encoded = bytes(JSON.stringify(response)), at = encoded.indexOf(bytes('😀')) + 1;
  const stream = new ReadableStream({ start(controller) {
    for (const part of [encoded.subarray(0, at), encoded.subarray(at, at + 1), encoded.subarray(at + 1)]) controller.enqueue(part);
    controller.close();
  } });
  assert.deepEqual(await client(() => reply(response, { body: stream })).dispatch(request, options()), response);
  const exact = JSON.stringify(response) + ' '.repeat(CLIENT_LIMITS.response_bytes - encoded.length);
  assert.equal(Buffer.byteLength(exact), CLIENT_LIMITS.response_bytes);
  assert.deepEqual(await client(() => reply(response, { body: exact })).dispatch(request, options()), response);
  await assert.rejects(client(() => reply(response, { body: exact + ' ', headers: { 'content-length': null } }))
    .dispatch(request, options()), localFailure('RESPONSE_TOO_LARGE'));
  let pulls = 0, cancelled = false;
  const oversized = new ReadableStream({ pull() { pulls++; }, cancel() { cancelled = true; } }, { highWaterMark: 0 });
  await assert.rejects(client(() => reply(response, { body: oversized, headers: { 'content-length': String(CLIENT_LIMITS.response_bytes + 1) } }))
    .dispatch(request, options()), localFailure('RESPONSE_TOO_LARGE'));
  assert.equal(pulls, 0); assert.equal(cancelled, true);
});

test('C10 length mismatch, broken streams and transport exceptions never become an empty successful result', async () => {
  const { request, response } = example();
  for (const length of ['1', '00', String(Buffer.byteLength(JSON.stringify(response)) + 1)]) {
    await assert.rejects(client(() => reply(response, { headers: { 'content-length': length } }))
      .dispatch(request, options()), localFailure('INVALID_RESPONSE'));
  }
  const broken = new ReadableStream({ start(controller) { controller.error(new Error(privateText)); } });
  await assert.rejects(client(() => reply(response, { body: broken })).dispatch(request, options()), localFailure('TRANSPORT_ERROR'));
  let sends = 0;
  await assert.rejects(client(() => { sends++; throw new Error(privateText + token + origin); })
    .dispatch(request, options()), localFailure('TRANSPORT_ERROR'));
  assert.equal(sends, 1);
});

test('C11 a timeout leaves submission unconfirmed, sends once and cancels a late injected response', async () => {
  const { request, response } = example('knowledge.propose');
  let sends = 0, resolveFetch, transportSignal, cancelled = false;
  const api = client((_url, init) => {
    sends++; transportSignal = init.signal;
    return new Promise(resolve => { resolveFetch = resolve; });
  }, 20);
  await assert.rejects(api.dispatch(request, options()), localFailure('DEADLINE_EXCEEDED'));
  assert.equal(sends, 1); assert.equal(transportSignal.aborted, true);
  const stream = new ReadableStream({ cancel() { cancelled = true; } });
  resolveFetch(reply(response, { body: stream }));
  await settle();
  assert.equal(cancelled, true); assert.equal(sends, 1);
});

test('C12 caller abort after transport invocation is unconfirmed, not proof of remote rollback', async () => {
  const { request, response } = example('knowledge.revise');
  const controller = new AbortController();
  let ready, cancelled = false, sends = 0;
  const invoked = new Promise(resolve => { ready = resolve; });
  const stream = new ReadableStream({ cancel() { cancelled = true; } });
  const api = client(() => { sends++; ready(); return reply(response, { body: stream }); });
  const pending = api.dispatch(request, { ...options(), signal: controller.signal });
  await invoked; controller.abort(new Error(privateText));
  await assert.rejects(pending, localFailure('ABORTED'));
  await settle();
  assert.equal(sends, 1); assert.equal(cancelled, true);
});

test('C13 a complete JSON prefix without stream EOF still times out and publishes no response', async () => {
  const { request, response } = example('knowledge.propose');
  let cancelled = false, sends = 0;
  const stream = new ReadableStream({ start(controller) { controller.enqueue(bytes(JSON.stringify(response))); },
    cancel() { cancelled = true; } });
  const api = client(() => { sends++; return reply(response, { body: stream }); }, 20);
  await assert.rejects(api.dispatch(request, options()), localFailure('DEADLINE_EXCEEDED'));
  assert.equal(sends, 1); assert.equal(cancelled, true);
});

// Full-response extension: original C01-C13 above are preserved verbatim.
function largeClientExample(operation = 'knowledge.get') {
  const value = example(operation), item = value.response.data.item ?? value.response.data.items[0];
  item.payload = { chunks: Array.from({ length: 62 }, (_, i) => String.fromCharCode(65 + i % 26).repeat(16384)), late: 1 };
  const size = Buffer.byteLength(JSON.stringify(value.response));
  assert(size > 1000000 && size < CLIENT_LIMITS.response_bytes);
  return value;
}

test('C14 genuine large get/search DTOs survive the shared strict response path intact', async () => {
  assert.equal(CLIENT_LIMITS.request_bytes, 262144); assert.equal(CLIENT_LIMITS.response_bytes, 1048576);
  for (const operation of ['knowledge.get', 'knowledge.search']) {
    const { request, response } = largeClientExample(operation), encoded = bytes(JSON.stringify(response));
    for (const declared of [String(encoded.length), null]) {
      let sends = 0;
      const stream = new ReadableStream({ start(c) {
        for (const part of [encoded.subarray(0, 262143), encoded.subarray(262143, 262145), encoded.subarray(262145)]) c.enqueue(part);
        c.close();
      } });
      const result = await client(() => { sends++; return reply(response, { body: stream, headers: { 'content-length': declared } }); })
        .dispatch(request, options());
      assert.deepEqual(result, response); assert.equal(sends, 1);
      assert(Object.isFrozen((result.data.item ?? result.data.items[0]).payload.chunks));
    }
  }
});

test('C15 duplicate keys, precision loss and bad final UTF8 beyond the old cap cannot become valid replies', async () => {
  const { request, response } = largeClientExample(), text = JSON.stringify(response);
  assert(text.indexOf('"late":1') > 262144);
  const duplicate = text.slice(0, -1) + ',"sta\\u0074us":"ok"}';
  const rounded = text.replace('"late":1', '"late":1.0000000000000001');
  for (const body of [duplicate, rounded, text + '{}', Buffer.concat([bytes(text), Buffer.from([0xe2, 0x82])])]) {
    let sends = 0;
    await assert.rejects(client(() => { sends++; return reply(response, { body }); }).dispatch(request, options()), localFailure('INVALID_RESPONSE'));
    assert.equal(sends, 1);
  }
});

test('C16 a complete large JSON prefix without EOF stays unconfirmed and is cancelled, never published', async () => {
  const { request, response } = largeClientExample(); let cancelled = false, sends = 0;
  const stream = new ReadableStream({ start(c) { c.enqueue(bytes(JSON.stringify(response))); }, cancel() { cancelled = true; } });
  await assert.rejects(client(() => { sends++; return reply(response, { body: stream }); }, 60).dispatch(request, options()), localFailure('DEADLINE_EXCEEDED'));
  await settle(); assert.equal(cancelled, true); assert.equal(sends, 1);
});

test('C17 larger responses do not permit larger requests or caller-selected capacity', async () => {
  const { request } = example('knowledge.propose');
  request.body.record.payload = { chunks: Array(48).fill('x'.repeat(10000)) };
  assert(Buffer.byteLength(JSON.stringify(request)) > CLIENT_LIMITS.request_bytes);
  let sends = 0;
  await assert.rejects(client(() => { sends++; }).dispatch(request, options()), localFailure('INVALID_REQUEST', 'not_sent'));
  assert.equal(sends, 0);
  assert.throws(() => createMemoryApiClient({ origin, response_bytes: Infinity }), localFailure('INVALID_CONFIGURATION', 'not_sent'));
});

test('C18 seven-digit Content-Length support does not accept noncanonical lengths or values above the cap', async () => {
  const { request, response } = example();
  for (const length of ['01048576', '+1048576', '1048576.0', '1e6', '1048576,1048576', '1048576']) {
    await assert.rejects(client(() => reply(response, { headers: { 'content-length': length } })).dispatch(request, options()), localFailure('INVALID_RESPONSE'));
  }
  for (const length of ['1048577', '9999999']) {
    await assert.rejects(client(() => reply(response, { headers: { 'content-length': length } })).dispatch(request, options()), localFailure('RESPONSE_TOO_LARGE'));
  }
});
