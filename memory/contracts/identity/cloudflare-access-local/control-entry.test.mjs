/** Fresh synthetic RS256 + Request/Response + explicit MOCK private capabilities. No HTTP listener, Access, DO, PG or Hyperdrive. */
import assert from 'node:assert/strict';
import { test as nodeTest, after } from 'node:test';
import { randomBytes, randomUUID } from 'node:crypto';
import dns from 'node:dns';
import { syncBuiltinESMExports } from 'node:module';

assert.equal(process.env.PI1_REGISTRY_CONTROL_ENTRY_TEST, 'fresh-synthetic-registry-control-entry-v1', 'USE_REGISTRY_CONTROL_ENTRY_RUNNER');
assert.equal(process.argv.length, 2, 'REGISTRY_CONTROL_TEST_NO_ARGUMENTS');
const { networkAttemptCount } = await import('../supabase-es256/network-guard.mjs');
let dnsAttempts = 0, identityReads = 0, privateCalls = 0;
const noDNS = () => { dnsAttempts++; throw new Error('REGISTRY_CONTROL_DNS_FORBIDDEN'); };
for (const module of [dns, dns.promises]) for (const k of Object.keys(module)) if (k === 'lookup' || k.startsWith('resolve') || k === 'reverse') module[k] = noDNS;
syncBuiltinESMExports(); // Tripwires BEFORE jose/product imports; NOT an OS sandbox.
const { generateKeyPair, exportJWK, SignJWT } = await import('jose');
const { CONTROL_PROFILE, CONTROL_UNAVAILABLE, createLocalControlAccessProfile: accessProfile, parseLocalControlConfiguration }
  = await import('./verifier.mjs');
const { createLocalRegistryControlEntry: entry } = await import('../../../services/memory-api/registry-control-entry.mjs');
const test = (name, fn) => nodeTest(name, { timeout: 5000 }, fn);
const now = () => Math.floor(Date.now() / 1000), clone = value => structuredClone(value);
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
const deferred = () => { let resolve; const promise = new Promise(r => { resolve = r; }); return { promise, resolve }; };
const hex = n => randomBytes(n).toString('hex');
const flags = Object.freeze({ registryStopConfirmed: false, authorizationGranted: false, credentialsPublished: false, hostedAdmission: false });
const outFlags = Object.freeze({ ...flags, independentCurrentnessEstablished: false, productionControlAuthenticated: false });
const obsFlags = Object.freeze({ ...flags, currentMatchEstablished: false, independentCurrentnessEstablished: false });
const root = '/registry-control/', paths = { status: root + 'status', confirm: root + 'stop/confirmation', stop: root + 'stop', observe: root + 'observe-original' };
const scope = Object.freeze({ profile: CONTROL_PROFILE, dependency: 'jose@6.2.17', local_synthetic_signatures: true,
  request_response_only: true, private_capabilities_mocked: true, auth_started: false, http_listener_started: false,
  do_runtime_started: false, database_started: false, hyperdrive_started: false, cloud_access: false,
  production_control_authenticated: false, registry_stop_confirmed: false, authorization_granted: false,
  credentials_published: false, hosted_admission: false, independent_currentness_established: false });
console.log('REGISTRY_CONTROL_LOCAL_META ' + JSON.stringify(scope));
after(() => {
  assert.equal(networkAttemptCount() + dnsAttempts, 0, 'REGISTRY_CONTROL_NETWORK_ATTEMPTED');
  assert.equal(identityReads, 0, 'REGISTRY_CONTROL_FULL_IDENTITY_READ');
  console.log('REGISTRY_CONTROL_LOCAL_CLEAN ' + JSON.stringify({ ...scope, network_attempts: networkAttemptCount() + dnsAttempts,
    full_identity_reads: identityReads, mock_private_calls: privateCalls }));
});
const pair = await generateKeyPair('RS256', { modulusLength: 2048, extractable: false });
const other = await generateKeyPair('RS256', { modulusLength: 2048, extractable: false });
const publicJWK = { ...await exportJWK(pair.publicKey), kid: 'synthetic-control-rsa', alg: 'RS256', use: 'sig', key_ops: ['verify'] };
const header = Object.freeze({ alg: 'RS256', kid: publicJWK.kid, typ: 'JWT' });
const rejected = promise => assert.rejects(promise, e => e instanceof Error && e.message === CONTROL_UNAVAILABLE
  && e.cause === undefined && Object.keys(e).length === 0);
async function rawSign(payload, protectedHeader = JSON.stringify(header), key = pair.privateKey) {
  const h = Buffer.from(protectedHeader).toString('base64url'), b = Buffer.from(payload).toString('base64url');
  const signature = await crypto.subtle.sign('RSASSA-PKCS1-v1_5', key, new TextEncoder().encode(h + '.' + b));
  return h + '.' + b + '.' + Buffer.from(signature).toString('base64url');
}
function config(change = {}) { return { enabled: true, controlOrigin: 'https://control.synthetic.invalid', accountId: hex(16),
  issuer: 'https://synthetic-registry-control.cloudflareaccess.com', audience: hex(32), controllerId: randomUUID(),
  objectId: hex(32), targetId: randomUUID(), validUntil: now() + 3600, publicJWKS: { keys: [clone(publicJWK)] }, ...change }; }
const claims = (c, change = {}) => ({ iss: c.issuer, sub: c.controllerId, aud: [c.audience], type: 'app', iat: now() - 2, exp: now() + 240, ...change });
const sign = (c, change = {}) => new SignJWT(claims(c, change)).setProtectedHeader(header).sign(pair.privateKey);
const context = c => ({ access: { aud: c.audience, getIdentity() { identityReads++; throw new Error('FULL_IDENTITY_NOT_ALLOWED'); } } });
function mock(c) {
  const count = { intentStatus: 0, dispatch: 0, observationStatus: 0, observe: 0 };
  const state = { intent: { phase: 'staged', revision: 1, operationId: randomUUID(), ...flags }, history: [], nextOutcome: 'UNRESOLVED' };
  const summary = acknowledged => ({ disposition: state.history.length ? state.history.at(-1).phase === 'observing' ? 'OBSERVATION_PENDING' : 'STORED_HISTORY' : 'NO_OBSERVATIONS',
    observationCount: state.history.length, everHistoricalCommitObserved: state.history.some(h => h.historicalCommitObserved),
    observationWriteAcknowledged: acknowledged, history: clone(state.history), ...obsFlags });
  const counted = (k, fn) => async function () { assert.equal(arguments.length, 0, 'REGISTRY_CONTROL_CAPABILITY_ARGUMENTS'); count[k]++; privateCalls++; return fn(); };
  const caps = { profile: 'supabase-auth-registry-read.v1-local-candidate', objectId: c.objectId, targetId: c.targetId,
    intent: { status: counted('intentStatus', () => clone(state.intent)), dispatch: counted('dispatch', () => {
      assert.equal(state.intent.phase, 'staged', 'MOCK_STOP_NOT_STAGED'); state.intent = { ...state.intent, phase: 'pending', revision: 2 }; return clone(state.intent);
    }) },
    settlement: { status: counted('observationStatus', () => summary(false)), observe: counted('observe', () => {
      assert.equal(state.intent.phase, 'pending', 'MOCK_OBSERVATION_NOT_PENDING'); const outcome = state.nextOutcome;
      state.history.push({ observationSequence: state.history.length + 1, phase: 'recorded', observationOutcome: outcome,
        historicalCommitObserved: outcome !== 'UNRESOLVED', currentRowMatchedWhenObserved: outcome === 'UNRESOLVED' ? null : outcome === 'EXACT_COMMITTED_CURRENT_MATCH' });
      return summary(true);
    }) } };
  return { caps, count, state, summary };
}
function request(c, token, path, body = {}, change = {}) {
  const h = { origin: c.controlOrigin, 'sec-fetch-site': 'same-origin', 'sec-fetch-mode': 'same-origin', 'sec-fetch-dest': 'empty',
    'x-registry-control': '1', 'content-type': 'application/json', 'cf-access-jwt-assertion': token, ...change.headers };
  for (const k of Object.keys(h)) if (h[k] === null) delete h[k];
  const init = { method: 'POST', body: typeof body === 'string' ? body : JSON.stringify(body), ...change, headers: h };
  if (init.method === 'GET' || init.method === 'HEAD') delete init.body;
  return new Request(change.url ?? c.controlOrigin + path, init);
}
async function fixture(change = {}, adjust = () => {}) {
  const c = config(change), m = mock(c); adjust(m); const raw = JSON.stringify(c), e = await entry(raw, m.caps), token = await sign(c), ctx = context(c);
  return { c, raw, e, token, ctx, ...m, call: (path, body = {}, change = {}, givenCtx = ctx) => e.fetch(request(c, change.token ?? token, path, body, change), givenCtx) };
}
async function bodyOf(f, response) {
  for (const [key, value] of Object.entries({ 'content-type': 'application/json', 'cache-control': 'no-store', pragma: 'no-cache',
    'x-content-type-options': 'nosniff', 'referrer-policy': 'no-referrer', 'x-frame-options': 'DENY',
    'content-security-policy': "default-src 'none'; frame-ancestors 'none'" })) assert.equal(response.headers.get(key), value);
  for (const k of ['access-control-allow-origin', 'access-control-allow-credentials', 'set-cookie', 'location']) assert.equal(response.headers.has(k), false);
  const text = await response.text(), body = JSON.parse(text); assert.equal(body.profile, CONTROL_PROFILE);
  for (const [k, v] of Object.entries(outFlags)) assert.equal(body[k], v, 'REGISTRY_CONTROL_PRODUCTION_FLAG');
  for (const secret of [f.token, f.c.accountId, f.c.audience, f.c.controllerId, f.c.targetId, f.c.objectId, f.state.intent.operationId, publicJWK.n]) {
    if (typeof secret === 'string') assert.equal(text.includes(secret), false, 'REGISTRY_CONTROL_PRIVATE_VALUE_LEAK');
  }
  return body;
}
async function denied(f, response) {
  assert.equal(response.status, 503, 'REGISTRY_CONTROL_DID_NOT_DENY');
  assert.deepEqual(await bodyOf(f, response), { profile: CONTROL_PROFILE, code: CONTROL_UNAVAILABLE, ...outFlags });
}
async function confirmation(f, token = f.token) {
  const response = await f.call(paths.confirm, {}, { token }); assert.equal(response.status, 200, 'REGISTRY_CONTROL_CONFIRMATION_FAILED');
  const body = await bodyOf(f, response); assert.equal(body.disposition, 'LOCAL_STOP_CONFIRMATION');
  assert.match(body.confirmation, /^[A-Za-z0-9_-]{43}$/); assert(body.expiresInMs > 0 && body.expiresInMs <= (f.c.confirmationMs ?? 30000));
  return body.confirmation;
}
const noCalls = f => assert.deepEqual(f.count, { intentStatus: 0, dispatch: 0, observationStatus: 0, observe: 0 });

test('RC01 absent and non-true configuration stays off without touching private capabilities', async () => {
  const poison = new Proxy({}, { get() { assert.fail('DISABLED_CAPABILITY_READ'); }, ownKeys() { assert.fail('DISABLED_CAPABILITY_ENUMERATION'); } });
  assert.equal(await entry(undefined, poison), null); assert.equal(await entry(null, poison), null); assert.equal(await entry(), null);
  for (const enabled of [false, null, 0, 1, 'true']) assert.equal(await entry(JSON.stringify({ enabled }), poison), null);
  assert.equal(await entry('{}', poison), null); assert.equal(await accessProfile(), null);
  for (const raw of ['{', 'null', '[]', '{"enabled":false,"enabled":true}', '{"enabled":false,"x":1,"x":2}', ' '.repeat(16385), {}, 1]) await rejected(entry(raw, poison));
});

test('RC02 enabled control configuration is fixed, explicit, canonical and bounded', async () => {
  const c = config(), missing = clone(c); delete missing.accountId;
  for (const wrong of [missing, { ...c, extra: true }, { ...c, enabled: true, currentness: true }, { ...c, accountId: 'not-an-account' },
    ...['http://control.synthetic.invalid', c.controlOrigin + '/', c.controlOrigin + ':443', 'https://u@control.synthetic.invalid'].map(controlOrigin => ({ ...c, controlOrigin })),
    ...[c.issuer + '/', 'https://other.synthetic.invalid', c.issuer + ':443'].map(issuer => ({ ...c, issuer })),
    { ...c, audience: 'my-app' }, { ...c, controllerId: c.controllerId.toUpperCase() }, { ...c, targetId: '' }, { ...c, objectId: 'a' },
    { ...c, validUntil: 0 }, { ...c, timeoutMs: 49 }, { ...c, timeoutMs: 3001 }, { ...c, confirmationMs: 99 }, { ...c, confirmationMs: 30001 }]) await rejected(accessProfile(JSON.stringify(wrong)));
  assert.throws(() => parseLocalControlConfiguration('{'), e => e.message === CONTROL_UNAVAILABLE);
});

test('RC03 only explicit small public RSA verification sets are imported; private, weak and remote key inputs deny', async () => {
  const c = config(), k = c.publicJWKS.keys[0];
  for (const publicJWKS of [{ keys: [] }, { keys: [k, k] }, { keys: [k], url: 'https://no-network.synthetic.invalid' },
    ...[{ d: 'synthetic-not-a-private-key' }, { kty: 'oct' }, { alg: 'HS256' }, { use: 'enc' }, { key_ops: ['sign'] },
      { e: 'Aw' }, { n: k.n + '=' }, { n: Buffer.alloc(128, 255).toString('base64url') }, { kid: '' }, { jku: c.issuer }]
      .map(change => ({ keys: [{ ...k, ...change }] }))]) await rejected(accessProfile(JSON.stringify({ ...c, publicJWKS })));
});

test('RC04 valid synthetic signed tuple yields immutable time facts, never identity ownership or authorization', async () => {
  const c = config(), raw = JSON.stringify(c), p = await accessProfile(raw), value = claims(c);
  const fact = await p.verifyToken(await new SignJWT(value).setProtectedHeader(header).sign(pair.privateKey));
  assert.deepEqual(fact, { issuedAt: value.iat, expiresAt: value.exp }); assert(Object.isFrozen(fact) && Object.isFrozen(p));
  c.audience = hex(32); c.publicJWKS.keys.length = 0;
  assert.deepEqual(await p.verifyToken(await rawSign(JSON.stringify(value))), fact);
  assert.equal('publicJWKS' in p, false); assert.equal('privateKey' in p, false); assert.equal('authorizationGranted' in fact, false);
});

test('RC05 signature, algorithm, kid, remote headers and signature encoding are not trusted declarations', async () => {
  const c = config(), p = await accessProfile(JSON.stringify(c)), payload = JSON.stringify(claims(c));
  const differentKey = await rawSign(payload, JSON.stringify(header), other.privateKey);
  for (const token of [differentKey, await rawSign(payload, JSON.stringify({ ...header, kid: 'unknown' })),
    await rawSign(payload, JSON.stringify({ ...header, alg: 'none' })), await rawSign(payload, JSON.stringify({ ...header, alg: 'HS256' })),
    await rawSign(payload, JSON.stringify({ ...header, alg: 'ES256' })), await rawSign(payload, JSON.stringify({ ...header, jku: c.issuer + '/certs' })),
    await rawSign(payload, JSON.stringify({ ...header, jwk: publicJWK })), await rawSign(payload, JSON.stringify({ ...header, crit: ['b64'], b64: false })),
    await rawSign(payload, JSON.stringify({ ...header, typ: 'other' })), (await rawSign(payload)) + '=', 'a.b.c']) await rejected(p.verifyToken(token));
});

test('RC06 issuer audience unique human sub app kind and all time constraints are mandatory; service identity is not human', async () => {
  const c = config(), p = await accessProfile(JSON.stringify(c)), t = now();
  for (const change of [{ iss: c.issuer + '/' }, { sub: randomUUID() }, { sub: '' }, { aud: c.audience }, { aud: [hex(32)] },
    { aud: [c.audience, hex(32)] }, { type: 'service' }, { common_name: 'synthetic-machine' }, { service_token_id: randomUUID() },
    { service_token_status: 'active' }, { exp: t }, { iat: t + 10 }, { iat: t - 901, exp: t + 10 }, { exp: c.validUntil + 1 },
    { iat: '1' }, { exp: 1.5 }, { nbf: t + 10 }, { nbf: t - 10 }]) await rejected(p.verifyToken(await sign(c, change)));
  const userClaims = claims(c, { email: 'irrelevant@synthetic.invalid', owner: true, role: 'owner', account_id: hex(16), groups: ['owner'] });
  assert(Object.isFrozen(await p.verifyToken(await rawSign(JSON.stringify(userClaims))))); // Extra untrusted claims NEVER grant authority or enter the output.
});

test('RC07 duplicate JSON, noncanonical compact segments, UTF-8 and size limits fail without discovery', async () => {
  const c = config(), p = await accessProfile(JSON.stringify(c)), payload = JSON.stringify(claims(c));
  const duplicates = payload.replace('"type":"app"', '"type":"app","type":"app"');
  const hDuplicate = JSON.stringify(header).replace('"alg":"RS256"', '"alg":"RS256","alg":"RS256"');
  const good = await rawSign(payload), parts = good.split('.');
  for (const token of [await rawSign(duplicates), await rawSign(payload, hDuplicate), await rawSign('{"x":'),
    await rawSign(payload.replace('"type":"app"', '"type":"app","oversized":"' + 'a'.repeat(8200) + '"')),
    parts[0] + '=.' + parts[1] + '.' + parts[2], parts[0] + '.' + Buffer.from([255]).toString('base64url') + '.' + parts[2],
    good + '.extra', good + '\n', null, 42]) await rejected(p.verifyToken(token));
  await rejected(p.verifyToken(good, true));
});

test('RC08 matching directly supplied runtime context AND signed header are required; getIdentity is never called', async () => {
  const f = await fixture();
  for (const ctx of [undefined, {}, { authenticated: true }, { access: { aud: hex(32), getIdentity() {} } }, { access: { aud: f.c.audience } },
    { access: { aud: [f.c.audience], getIdentity() {} } }]) await denied(f, await f.e.fetch(request(f.c, f.token, paths.status), ctx));
  await denied(f, await f.call(paths.status, {}, { headers: { 'cf-access-jwt-assertion': null, authorization: 'Bearer synthetic-not-access', 'cf-access-authenticated-user-email': 'owner@synthetic.invalid' } }));
  await denied(f, await f.call(paths.status, {}, { headers: { 'cf-access-client-id': 'synthetic-service' } }));
  await denied(f, await f.e.fetch(request(f.c, f.token, paths.status), f.ctx, true)); noCalls(f);
});

test('RC09 exact fixed POST origins paths and browser CSRF signals are checked before private calls', async () => {
  const f = await fixture();
  for (const change of [{ method: 'GET' }, { method: 'OPTIONS' }, { method: 'PUT' }, { url: f.c.controlOrigin + paths.status + '?target=other' },
    { url: f.c.controlOrigin + paths.status + '#' }, { url: 'https://other.synthetic.invalid' + paths.status },
    ...[{ origin: null }, { origin: 'null' }, { origin: 'https://other.synthetic.invalid' }, { 'sec-fetch-site': 'cross-site' },
      { 'sec-fetch-mode': 'cors' }, { 'sec-fetch-dest': 'document' }, { 'x-registry-control': null }, { 'content-type': 'text/plain' }].map(headers => ({ headers }))]) {
    await denied(f, await f.call(paths.status, {}, change));
  }
  for (const path of [paths.status + '/', root + '%73tatus', root + 'activate', root + 'reset', root + 'release', root + 'enrol', root + 'recovery']) await denied(f, await f.call(path));
  noCalls(f);
});

test('RC10 request bytes and exact body fields reject selectors duplicate flags malformed framing and incomplete inputs', async () => {
  const f = await fixture();
  for (const body of ['{', '{} {}', '{"x":1,"x":1}', 'null', '[]', ' '.repeat(513), { targetId: f.c.targetId }, { operationId: randomUUID() },
    { sql: 'SELECT 1' }, { method: 'observe' }, { authenticated: true }, { beforeImage: {} }, { session_id: randomUUID() }]) await denied(f, await f.call(paths.status, body));
  for (const headers of [{ 'content-encoding': 'gzip' }, { 'transfer-encoding': 'chunked' }, { 'content-length': '3' },
    { 'content-length': '02' }, { 'content-length': '513' }]) await denied(f, await f.call(paths.status, {}, { headers }));
  await denied(f, await f.call(paths.stop, { confirmation: 'A'.repeat(43), targetId: f.c.targetId }));
  await denied(f, await f.call(paths.stop, { confirmation: 'A'.repeat(44) })); noCalls(f);
});

test('RC11 explicit status uses only fixed zero-arg status closures and safe historical projection', async () => {
  const f = await fixture(), response = await f.call(paths.status); assert.equal(response.status, 200);
  const body = await bodyOf(f, response); assert.equal(body.disposition, 'LOCAL_STATUS');
  assert.deepEqual(body.intent, { phase: 'staged', revision: 1 });
  assert.deepEqual(body.observation, { disposition: 'NO_OBSERVATIONS', observationCount: 0, everHistoricalCommitObserved: false, observationWriteAcknowledged: false, history: [] });
  assert.deepEqual(f.count, { intentStatus: 1, dispatch: 0, observationStatus: 1, observe: 0 });
});

test('RC12 stop confirmation is only for an existing staged original op; it never prepares or observes', async () => {
  const f = await fixture(); await confirmation(f); assert.deepEqual(f.count, { intentStatus: 1, dispatch: 0, observationStatus: 0, observe: 0 });
  for (const [phase, revision] of [['empty', 0], ['pending', 2], ['isolated', 1]]) {
    const g = await fixture({}, m => { m.state.intent = { ...m.state.intent, phase, revision, ...(phase === 'empty' ? { operationId: null } : {}) }; });
    await denied(g, await g.call(paths.confirm)); assert.equal(g.count.dispatch, 0); assert.equal(g.count.observe, 0);
  }
  await denied(f, await f.call(paths.stop, { confirmation: randomBytes(32).toString('base64url') })); assert.equal(f.count.dispatch, 0);
});

test('RC13 one explicit confirmation dispatches once; success transport stays ORIGINAL pending and production flags false', async () => {
  const f = await fixture(), original = f.state.intent.operationId, nonce = await confirmation(f);
  const response = await f.call(paths.stop, { confirmation: nonce }); assert.equal(response.status, 200);
  const body = await bodyOf(f, response); assert.equal(body.disposition, 'DISPATCH_UNCONFIRMED'); assert.deepEqual(body.intent, { phase: 'pending', revision: 2 });
  assert.equal(f.state.intent.operationId, original); assert.equal(f.count.dispatch, 1);
  await denied(f, await f.call(paths.stop, { confirmation: nonce })); await denied(f, await f.call(paths.confirm)); assert.equal(f.count.dispatch, 1);
  const status = await f.call(paths.status); assert.equal(status.status, 200); assert.equal((await bodyOf(f, status)).intent.phase, 'pending');
});

test('RC14 concurrent reuse of the SAME confirmation cannot overlap dispatch or create another private operation', async () => {
  const latch = deferred(), started = deferred(); let dispatch = 0;
  const f = await fixture({}, m => { const real = m.caps.intent.dispatch; m.caps.intent.dispatch = async function () {
    assert.equal(arguments.length, 0); dispatch++; started.resolve(); await latch.promise; return real();
  }; });
  const nonce = await confirmation(f), first = f.call(paths.stop, { confirmation: nonce }); await started.promise;
  await denied(f, await f.call(paths.stop, { confirmation: nonce })); await denied(f, await f.call(paths.confirm));
  assert.equal(dispatch, 1); latch.resolve(); const response = await first; assert.equal(response.status, 200); await bodyOf(f, response);
  assert.equal(f.count.dispatch, 1);
});

test('RC15 confirmations expire replace bind exact token and original op and do not survive entry recreation', async () => {
  const f = await fixture({ confirmationMs: 100 }), old = await confirmation(f), next = await confirmation(f);
  assert.equal(old === next, false); await denied(f, await f.call(paths.stop, { confirmation: old }));
  const rotated = await sign(f.c, { iat: now() - 3 }); await denied(f, await f.call(paths.stop, { confirmation: next }, { token: rotated }));
  await wait(130); await denied(f, await f.call(paths.stop, { confirmation: next })); assert.equal(f.count.dispatch, 0);
  const fresh = await confirmation(f); f.state.intent.operationId = randomUUID();
  await denied(f, await f.call(paths.stop, { confirmation: fresh })); await denied(f, await f.call(paths.confirm)); assert.equal(f.count.dispatch, 0);
  const g = await fixture(), nonce = await confirmation(g), recreated = await entry(g.raw, g.caps);
  await denied(g, await recreated.fetch(request(g.c, g.token, paths.stop, { confirmation: nonce }), g.ctx)); assert.equal(g.count.dispatch, 0);
});

test('RC16 thrown or lying private dispatch consumes confirmation; errors and fake true flags never escape', async () => {
  for (const kind of ['throw', 'true', 'wrong-op', 'extra']) {
    let count = 0;
    const f = await fixture({}, m => { const real = m.caps.intent.dispatch; m.caps.intent.dispatch = async function () {
      assert.equal(arguments.length, 0); count++; const out = await real();
      if (kind === 'throw') throw new Error('synthetic-upstream-secret-not-for-response');
      return kind === 'true' ? { ...out, registryStopConfirmed: true } : kind === 'wrong-op' ? { ...out, operationId: randomUUID() } : { ...out, secret: 'synthetic-secret' };
    }; });
    const nonce = await confirmation(f); await denied(f, await f.call(paths.stop, { confirmation: nonce }));
    await denied(f, await f.call(paths.stop, { confirmation: nonce })); await denied(f, await f.call(paths.confirm));
    assert.equal(count, 1); assert.equal(f.state.intent.phase, 'pending');
    const status = await f.call(paths.status); assert.equal(status.status, 200); await bodyOf(f, status); // Explicit read only, no retry/clear.
  }
});

test('RC17 timeout after dispatch and request abort never accept late results reopen or invoke private work again', async () => {
  for (const byAbort of [false, true]) {
    const latch = deferred(), done = deferred(), started = deferred(); let calls = 0;
    const f = await fixture({ timeoutMs: 100 }, m => { const real = m.caps.intent.dispatch; m.caps.intent.dispatch = async function () {
      calls++; started.resolve(); await latch.promise; try { return await real(); } finally { done.resolve(); }
    }; });
    const nonce = await confirmation(f), controller = new AbortController();
    const pending = f.call(paths.stop, { confirmation: nonce }, { signal: controller.signal }); await started.promise;
    if (byAbort) controller.abort(); await denied(f, await pending);
    const before = clone(f.count); await denied(f, await f.call(paths.status)); assert.deepEqual(f.count, before);
    latch.resolve(); await done.promise; await wait(0);
    await denied(f, await f.call(paths.status)); await denied(f, await f.call(paths.confirm)); await denied(f, await f.call(paths.stop, { confirmation: nonce }));
    assert.equal(calls, 1); assert.equal(f.state.intent.phase, 'pending');
  }
});

test('RC18 original-op observation is explicit read-only capability only; old COMMIT and match snapshots are not current authority', async () => {
  const f = await fixture({}, m => { m.state.intent = { ...m.state.intent, phase: 'pending', revision: 2 }; });
  const original = clone(f.state.intent);
  for (const outcome of ['UNRESOLVED', 'EXACT_COMMITTED_CURRENT_MATCH', 'EXACT_COMMITTED_CURRENT_DIFFERS']) {
    f.state.nextOutcome = outcome; const response = await f.call(paths.observe); assert.equal(response.status, 200);
    const body = await bodyOf(f, response); assert.equal(body.disposition, 'LOCAL_ORIGINAL_OBSERVATION');
    assert.equal(body.observation.observationWriteAcknowledged, true);
    const last = body.observation.history.at(-1); assert.equal(last.observationOutcome, outcome);
    assert.equal(last.currentRowMatchedWhenObserved, outcome === 'UNRESOLVED' ? null : outcome === 'EXACT_COMMITTED_CURRENT_MATCH');
    assert.deepEqual(f.state.intent, original);
  }
  const status = await f.call(paths.status); assert.equal(status.status, 200); const body = await bodyOf(f, status);
  assert.equal(body.observation.everHistoricalCommitObserved, true); assert.equal(body.observation.observationWriteAcknowledged, false);
  assert.equal(f.count.observe, 3); assert.equal(f.count.dispatch, 0);
  const g = await fixture(); await denied(g, await g.call(paths.observe)); assert.equal(g.count.observe, 0);
  for (const change of [{ hostedAdmission: true }, { observationWriteAcknowledged: true }, { observationCount: 65 }, { secret: 'synthetic-secret' }]) {
    const h = await fixture({}, m => { m.caps.settlement.status = async () => ({ ...m.summary(false), ...change }); });
    await denied(h, await h.call(paths.status)); assert.equal(h.count.dispatch, 0);
  }
});

test('RC19 capability target profile exact methods and data properties are snapshotted before the first key await', async () => {
  const c = config(), raw = JSON.stringify(c);
  for (const change of [{ targetId: randomUUID() }, { objectId: hex(32) }, { profile: CONTROL_PROFILE }, { extra: true },
    { intent: { status() {}, dispatch() {}, prepare() {} } }]) { const m = mock(c); await rejected(entry(raw, { ...m.caps, ...change })); }
  let getter = 0; const m = mock(c); Object.defineProperty(m.caps.intent, 'dispatch', { enumerable: true, get() { getter++; return () => {}; } });
  await rejected(entry(raw, m.caps)); assert.equal(getter, 0);
  const n = mock(c), creating = entry(raw, n.caps); n.caps.intent.status = () => { assert.fail('MUTATED_CAPABILITY_CALLED'); }; n.caps.targetId = randomUUID();
  const e = await creating, token = await sign(c), response = await e.fetch(request(c, token, paths.status), context(c)); assert.equal(response.status, 200);
  await bodyOf({ c, token, ...n }, response); assert.equal(n.count.intentStatus, 1);
});

test('RC20 slow body and expiry during a private status cannot lead to a late dispatch; invalid private projections stay coarse', async () => {
  let cancelled = 0; const f = await fixture({ timeoutMs: 75 });
  const stream = new ReadableStream({ pull() {}, cancel() { cancelled++; } });
  await denied(f, await f.e.fetch(request(f.c, f.token, paths.status, {}, { body: stream, duplex: 'half' }), f.ctx));
  assert.equal(cancelled, 1); noCalls(f);
  const controller = new AbortController(); controller.abort(); await denied(f, await f.call(paths.status, {}, { signal: controller.signal })); noCalls(f);
  for (const mode of ['expired', 'backwards', 'bad-receipt', 'getter-history']) {
    const c = config(), m = mock(c), raw = JSON.stringify(c); let advance = false, getter = 0;
    const real = m.caps.intent.status, wall = Date.now;
    if (mode === 'getter-history') m.caps.settlement.status = async () => {
      const s = m.summary(false); s.observationCount = 1; Object.defineProperty(s.history, '0', { enumerable: true, get() { getter++; throw new Error('GETTER_READ'); } }); return s;
    };
    else m.caps.intent.status = async function () {
      const out = await real(); if (advance) Date.now = () => wall() + (mode === 'expired' ? 300000 : -10000);
      return mode === 'bad-receipt' ? { ...out, authorizationGranted: true } : out;
    };
    const e = await entry(raw, m.caps), token = await sign(c), ctx = context(c), g = { c, token, ...m };
    try {
      if (['expired', 'backwards'].includes(mode)) {
        const conf = await e.fetch(request(c, token, paths.confirm), ctx); assert.equal(conf.status, 200); const nonce = (await bodyOf(g, conf)).confirmation;
        advance = true; await denied(g, await e.fetch(request(c, token, paths.stop, { confirmation: nonce }), ctx));
      } else await denied(g, await e.fetch(request(c, token, paths.status), ctx));
    } finally { Date.now = wall; }
    assert.equal(m.count.dispatch, 0); assert.equal(getter, 0);
  }
});
