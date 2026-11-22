/** Fresh in-memory synthetic ES256/AEAD checks. NOT Auth, DO, registration, handoff, authorization or recovery. */
import assert from 'node:assert/strict';
import { test as nodeTest, after } from 'node:test';
import { randomBytes, randomUUID } from 'node:crypto';
import net from 'node:net';
import tls from 'node:tls';
import dns from 'node:dns';

assert.equal(process.env.PI1_REGISTRY_POLICY_TEST, 'fresh-synthetic-registry-policy-v1', 'USE_REGISTRY_POLICY_RUNNER');
assert.equal(process.argv.length, 2, 'REGISTRY_POLICY_TEST_NO_ARGUMENTS');
let networkAttempts = 0;
const noNetwork = () => { networkAttempts++; throw new Error('REGISTRY_POLICY_NETWORK_FORBIDDEN'); };
globalThis.fetch = noNetwork;
net.Socket.prototype.connect = noNetwork; net.Server.prototype.listen = noNetwork;
tls.connect = noNetwork; dns.lookup = noNetwork; dns.resolve = noNetwork;
// Install the tripwire BEFORE loading the crypto dependency. It is not an OS sandbox.
const { generateKeyPair, exportJWK, SignJWT } = await import('jose');
const { createRegistryCredentialPolicy: createPolicy, REGISTRY_PROFILE, REGISTRY_SINGLETON } = await import('./registry-policy.mjs');
const legacy = await import('./policy.mjs');
const { UNAVAILABLE, MAX_VERSION, TOKEN_MAX } = legacy;
const test = (name, fn) => nodeTest(name, { timeout: 5000 }, fn);
const now = () => Math.floor(Date.now() / 1000), encoder = new TextEncoder();
const clone = value => structuredClone(value);
const rejected = promise => assert.rejects(promise, error => error instanceof Error && error.message === UNAVAILABLE
  && error.cause === undefined && Object.keys(error).length === 0);
const flip = text => (text[0] === 'A' ? 'B' : 'A') + text.slice(1);
const scope = Object.freeze({ profile: REGISTRY_PROFILE, authority: 'project_registry', dependency: 'jose@6.2.17',
  local_synthetic_signatures: true, auth_started: false, do_runtime_started: false, postgrest_started: false,
  http_tested: false, cloud_access: false, registration_checked: false, authorization_granted: false,
  handoff_implemented: false, management_implemented: false, production_profile_wired: false,
  hosted_admission: false, independent_currentness_established: false });
console.log('REGISTRY_POLICY_LOCAL_META ' + JSON.stringify(scope));
after(() => {
  assert.equal(networkAttempts, 0, 'REGISTRY_POLICY_NETWORK_ATTEMPTED');
  console.log('REGISTRY_POLICY_LOCAL_CLEAN ' + JSON.stringify({ ...scope, network_attempts: networkAttempts }));
});

async function fixture() {
  const key = await generateKeyPair('ES256', { extractable: false });
  const header = { alg: 'ES256', typ: 'JWT', kid: 'synthetic-registry-auth' };
  const config = { enabled: true, origin: 'https://registry-custody.synthetic.invalid', apiKey: 'sb_publishable_synthetic_registry',
    subject: randomUUID(), sessionId: randomUUID(), generation: randomUUID(), credentialEpoch: 1, validUntil: now() + 7200,
    wrapKeyId: 'synthetic-registry-envelope', publicJWKS: { keys: [{ ...await exportJWK(key.publicKey), kid: header.kid, alg: 'ES256', use: 'sig' }] } };
  const wrappingKey = randomBytes(32).toString('base64url'), objectId = randomBytes(32).toString('hex');
  const refreshToken = 'synthetic-registry-refresh-' + randomBytes(24).toString('hex');
  const claims = (changes = {}) => ({ iss: config.origin + '/auth/v1', sub: config.subject, session_id: config.sessionId,
    aud: 'authenticated', role: 'pi1_memory_rpc_gateway_v1', is_anonymous: false, aal: 'aal1', iat: now() - 2, exp: now() + 240,
    pi1_registry_gateway: { profile: REGISTRY_PROFILE, authority: 'project_registry', generation: config.generation,
      credential_epoch: config.credentialEpoch }, ...changes });
  async function sign(value, protectedHeader = header) {
    return new SignJWT(value).setProtectedHeader(protectedHeader).sign(key.privateKey);
  }
  async function rawToken(rawClaims, rawHeader = JSON.stringify(header), privateKey = key.privateKey) {
    const h = Buffer.from(rawHeader).toString('base64url'), b = Buffer.from(rawClaims).toString('base64url');
    const signature = await crypto.subtle.sign({ name: 'ECDSA', hash: 'SHA-256' }, privateKey, encoder.encode(h + '.' + b));
    return h + '.' + b + '.' + Buffer.from(signature).toString('base64url');
  }
  return { config, wrappingKey, objectId, refreshToken, key, header, claims, sign, rawToken,
    token: (changes = {}) => sign(claims(changes)),
    policy: (c = config, w = wrappingKey, id = objectId) => createPolicy(JSON.stringify(c), w, id),
    async rawEnvelope(policy, plaintext, version, expiresAt) {
      // Trusted synthetic test owner only: create correctly authenticated BAD plaintext, not a product import/seed API.
      const k = await crypto.subtle.importKey('raw', Buffer.from(wrappingKey, 'base64url'), 'AES-GCM', false, ['encrypt']);
      const iv = crypto.getRandomValues(new Uint8Array(12));
      const aad = encoder.encode(JSON.stringify(['custody-envelope.v1', policy.binding, version, expiresAt]));
      const bytes = await crypto.subtle.encrypt({ name: 'AES-GCM', iv, additionalData: aad }, k, encoder.encode(plaintext));
      return { version, expires_at: expiresAt, nonce: Buffer.from(iv).toString('base64url'), envelope: Buffer.from(bytes).toString('base64url') };
    },
  };
}
const envelopeFor = async (f, p, token = undefined, version = 1) => {
  token ??= await f.token();
  const expiresAt = (await p.verifyAccess(token)).expiresAt;
  const encrypted = await p.seal({ accessToken: token, refreshToken: f.refreshToken }, version, expiresAt);
  return { token, expiresAt, row: { version, expires_at: expiresAt, ...encrypted } };
};
const assertSet = (set, token, refresh) => {
  assert.equal(set.accessToken === token, true, 'REGISTRY_POLICY_ACCESS_SET_MISMATCH');
  assert.equal(set.refreshToken === refresh, true, 'REGISTRY_POLICY_REFRESH_SET_MISMATCH');
  assert.equal(Object.isFrozen(set), true); assert.deepEqual(Object.keys(set), ['accessToken', 'refreshToken']);
};

test('RP01 absent or disabled configuration is closed without evaluating either key input', async () => {
  const poison = { toString() { assert.fail('REGISTRY_POLICY_DISABLED_INPUT_TOUCHED'); } };
  assert.equal(await createPolicy(undefined, poison, poison), null);
  for (const enabled of [false, null, 0, 1, 'true']) assert.equal(await createPolicy(JSON.stringify({ enabled }), poison, poison), null);
  assert.equal(await createPolicy('{}', poison, poison), null);
  await rejected(createPolicy('{"enabled":true,"enabled":false}', poison, poison));
  await rejected(createPolicy('{', poison, poison));
});

test('RP02 enabled configuration is strict, public-key-only, bounded and explicit', async () => {
  const f = await fixture(), missing = clone(f.config); delete missing.sessionId;
  const c = f.config, jwk = c.publicJWKS.keys[0];
  for (const bad of [missing, { ...c, extra: true }, { ...c, origin: c.origin + '/' }, { ...c, origin: c.origin + ':443' },
    { ...c, origin: 'http://registry-custody.synthetic.invalid' }, { ...c, origin: 'https://user@registry-custody.synthetic.invalid' },
    { ...c, apiKey: 'not-a-publishable-routing-key' }, { ...c, subject: 'ABCDEF01-2345-4ABC-8DEF-0123456789AB' },
    { ...c, credentialEpoch: 0 }, { ...c, credentialEpoch: MAX_VERSION + 1 }, { ...c, validUntil: 0 }, { ...c, timeoutMs: 0 },
    { ...c, publicJWKS: { keys: [] } }, { ...c, publicJWKS: { keys: [jwk, jwk] } },
    ...[{ d: 'A'.repeat(43) }, { alg: 'HS256' }, { key_ops: ['sign'] }, { use: 'enc' }, { x: 'bad' },
      { kty: 'RSA' }, { unexpected: true }].map(change => ({ ...c, publicJWKS: { keys: [{ ...jwk, ...change }] } }))]) {
    await rejected(f.policy(bad));
  }
  for (const wrap of [undefined, '', 'A'.repeat(43), f.wrappingKey + '=', 42]) await rejected(createPolicy(JSON.stringify(c), wrap, f.objectId));
  for (const id of [undefined, '', 'x'.repeat(64), 'AB'.repeat(32), 42]) await rejected(createPolicy(JSON.stringify(c), f.wrappingKey, id));
  await rejected(createPolicy(JSON.stringify(c).replace('"enabled":true', '"enabled":true,"enabled":true'), f.wrappingKey, f.objectId));
});

test('RP03 valid ES256 facts are immutable and contain no authorization, credentials or key handle', async () => {
  const f = await fixture(), p = await f.policy();
  assert(Object.isFrozen(p)); assert.equal(p.profile, REGISTRY_PROFILE); assert.equal(p.authority, 'project_registry');
  assert.equal(p.singleton, REGISTRY_SINGLETON); assert.match(p.binding, /^[A-Za-z0-9_-]{43}$/);
  for (const aud of ['authenticated', ['authenticated']]) for (const aal of ['aal1', 'aal2']) {
    const c = f.claims({ aud, aal }), fact = await p.verifyAccess(await f.sign(c));
    assert.deepEqual(fact, { expiresAt: c.exp, issuedAt: c.iat }); assert(Object.isFrozen(fact));
  }
  assert.deepEqual(Object.keys(p).sort(), ['authority', 'binding', 'profile', 'seal', 'singleton', 'unseal', 'verifyAccess']);
});

test('RP04 every configured tuple component and the closed registry authority proof are required', async () => {
  const f = await fixture(), p = await f.policy(), proof = f.claims().pi1_registry_gateway;
  const changes = [{ iss: f.config.origin }, { sub: randomUUID() }, { session_id: randomUUID() }, { role: 'authenticated' },
    { aud: 'other' }, { aud: ['authenticated', 'other'] }, { is_anonymous: true }, { is_anonymous: 'false' }, { aal: 'aal3' },
    { pi1_registry_gateway: undefined }, { pi1_registry_gateway: null }, { pi1_registry_gateway: [] },
    ...[{ profile: legacy.PROFILE }, { authority: 'native_session' }, { authority: null }, { generation: randomUUID() },
      { credential_epoch: 2 }, { credential_epoch: '1' }, { credential_epoch: true }, { extra: true }]
      .map(change => ({ pi1_registry_gateway: { ...proof, ...change } }))];
  for (const name of Object.keys(proof)) { const partial = { ...proof }; delete partial[name]; changes.push({ pi1_registry_gateway: partial }); }
  for (const change of changes) await rejected(p.verifyAccess(await f.token(change)));
});

test('RP05 new and old profiles are not interchangeable, and mixed reserved proofs are refused', async () => {
  const f = await fixture(), p = await f.policy();
  const old = await legacy.completeProfile(legacy.parseConfiguration(JSON.stringify(f.config)), f.wrappingKey, f.objectId);
  const c = f.claims(); delete c.pi1_registry_gateway;
  c.pi1_gateway = { profile: legacy.PROFILE, generation: f.config.generation, credential_epoch: 1 };
  const oldToken = await f.sign(c), newToken = await f.token();
  await legacy.verifyAccess(oldToken, old); await rejected(p.verifyAccess(oldToken));
  await rejected(legacy.verifyAccess(newToken, old));
  for (const oldProof of [c.pi1_gateway, null, false, {}]) await rejected(p.verifyAccess(await f.token({ pi1_gateway: oldProof })));
});

test('RP06 any top-level client_id is refused even for historical inspection', async () => {
  const f = await fixture(), p = await f.policy();
  for (const client_id of [randomUUID(), '', null, false, 0, {}, []]) {
    await rejected(p.verifyAccess(await f.token({ client_id })));
    await rejected(p.verifyAccess(await f.token({ client_id, iat: now() - 200, exp: now() - 1 }), true));
  }
  await rejected(p.verifyAccess(await f.token(), 'historical'));
});

test('RP07 correctly signed duplicate, escaped-duplicate, malformed and invalid UTF-8 JSON is refused', async () => {
  const f = await fixture(), p = await f.policy(), text = JSON.stringify(f.claims()), issuer = JSON.stringify(f.claims().iss);
  for (const raw of [text.slice(0, -1) + ',"iss":' + issuer + '}', text.slice(0, -1) + ',"\\u0069ss":' + issuer + '}',
    text.replace('"authority":"project_registry"', '"authority":"project_registry","authority":"project_registry"'),
    text + '{}', text.slice(0, -1), text.slice(0, -1) + ',"extra":"\\ud800"}',
    text.slice(0, -1) + ',"extra":"\\u0000"}', text.slice(0, -1) + ',"extra":9007199254740993}',
    Buffer.from([0x7b, 0x22, 0xc0, 0x80, 0x22, 0x3a, 0x31, 0x7d]), 'null', '[]']) {
    await rejected(p.verifyAccess(await f.rawToken(raw)));
  }
  const h = JSON.stringify(f.header);
  for (const raw of [h.slice(0, -1) + ',"alg":"ES256"}', h.slice(0, -1) + ',"\\u0061lg":"ES256"}', h + '{}']) {
    await rejected(p.verifyAccess(await f.rawToken(text, raw)));
  }
});

test('RP08 signatures, protected headers and canonical compact encoding are checked without key discovery', async () => {
  const f = await fixture(), foreign = await fixture(), p = await f.policy(), text = JSON.stringify(f.claims());
  await rejected(p.verifyAccess(await f.rawToken(text, JSON.stringify(f.header), foreign.key.privateKey)));
  for (const header of [{ ...f.header, kid: 'unknown' }, { ...f.header, alg: 'none' }, { ...f.header, alg: 'HS256' },
    { ...f.header, typ: 'at+jwt' }, { alg: 'ES256', kid: f.header.kid }, { ...f.header, jku: 'https://never-fetch.synthetic.invalid/' },
    { ...f.header, jwk: f.config.publicJWKS.keys[0] }, { ...f.header, crit: ['extra'], extra: true }, { ...f.header, b64: false }]) {
    await rejected(p.verifyAccess(await f.rawToken(text, JSON.stringify(header))));
  }
  const token = await f.token(), [h, b, s] = token.split('.'), alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_';
  const noncanonical = s.slice(0, -1) + alphabet[alphabet.indexOf(s.at(-1)) | 1];
  assert.notEqual(noncanonical, s); assert(Buffer.from(noncanonical, 'base64url').equals(Buffer.from(s, 'base64url')));
  for (const bad of ['', token + '.', h + '=.' + b + '.' + s, h + '.' + b + '=.' + s,
    h + '.' + b + '.' + noncanonical, h + '.' + b + '.' + s.slice(1), token + ' ', 'x'.repeat(TOKEN_MAX + 1), 42, {}]) {
    await rejected(p.verifyAccess(bad));
  }
});

test('RP09 numeric dates, not-before, the 300-second ceiling and configured cutoff are independent constraints', async t => {
  t.mock.method(Date, 'now', () => 1800000000000);
  const f = await fixture(), p = await f.policy(), n = now();
  await p.verifyAccess(await f.token({ iat: n - 100, exp: n + 200, nbf: n - 100 }));
  for (const change of [{ iat: n + 1 }, { iat: 0 }, { iat: n + 0.5 }, { iat: String(n) }, { exp: n }, { exp: n - 2 },
    { exp: String(n + 200) }, { exp: n + 0.5 }, { iat: n - 100, exp: n + 201 }, { exp: 253402300800 },
    { nbf: n + 1 }, { nbf: n - 3 }, { nbf: 'now' }, { nbf: null }]) await rejected(p.verifyAccess(await f.token(change)));
  const capped = await f.policy({ ...f.config, validUntil: n + 200 });
  await capped.verifyAccess(await f.token({ iat: n, exp: n + 200 }));
  await rejected(capped.verifyAccess(await f.token({ iat: n, exp: n + 201 })));
  await rejected(p.verifyAccess(await f.token({ iat: n + 1 }), true));
});

test('RP10 sealing verifies the signed set and atomically encrypts both tokens with fresh nonces', async () => {
  const f = await fixture(), p = await f.policy(), token = await f.token(), exp = (await p.verifyAccess(token)).expiresAt;
  for (const version of [1, MAX_VERSION]) {
    const a = await p.seal({ accessToken: token, refreshToken: f.refreshToken }, version, exp);
    const b = await p.seal({ accessToken: token, refreshToken: f.refreshToken }, version, exp);
    assert(Object.isFrozen(a)); assert.deepEqual(Object.keys(a), ['nonce', 'envelope']); assert.match(a.nonce, /^[A-Za-z0-9_-]{16}$/);
    assert.notEqual(a.nonce, b.nonce); assert.notEqual(a.envelope, b.envelope);
    const serialized = JSON.stringify(a); assert(!serialized.includes(token)); assert(!serialized.includes(f.refreshToken));
    assertSet(await p.unseal({ version, expires_at: exp, ...a }), token, f.refreshToken);
  }
  await rejected(p.seal({ accessToken: token, refreshToken: f.refreshToken }, 1, exp - 1));
  await rejected(p.seal({ accessToken: 'unverified', refreshToken: f.refreshToken }, 1, exp));
  for (const refreshToken of ['', 'has whitespace', 'x'.repeat(2049), null]) await rejected(p.seal({ accessToken: token, refreshToken }, 1, exp));
});

test('RP11 altered ciphertext, nonce, version or expiry never decrypts as an accepted complete set', async () => {
  const f = await fixture(), p = await f.policy(), { row } = await envelopeFor(f, p);
  for (const change of [{ nonce: flip(row.nonce) }, { envelope: flip(row.envelope) }, { nonce: row.nonce + '=' },
    { nonce: 'short' }, { envelope: 'x'.repeat(20001) }, { envelope: '' }, { version: 2 }, { expires_at: row.expires_at - 1 },
    { version: 0 }, { version: MAX_VERSION + 1 }, { version: '1' }, { expires_at: 'expired' }, { state: 'active' }]) {
    await rejected(p.unseal({ ...row, ...change }));
  }
  for (const version of [0, -1, MAX_VERSION + 1, 1.5, '1']) {
    await rejected(p.seal({ accessToken: await f.token(), refreshToken: f.refreshToken }, version, row.expires_at));
  }
});

test('RP12 authority/profile, object and every configured identity component separate envelopes', async () => {
  const f = await fixture(), p = await f.policy(), { row, token } = await envelopeFor(f, p), other = await fixture();
  for (const change of [{ origin: 'https://other.synthetic.invalid' }, { apiKey: 'sb_publishable_synthetic_other' },
    { subject: randomUUID() }, { sessionId: randomUUID() }, { generation: randomUUID() }, { credentialEpoch: 2 },
    { validUntil: f.config.validUntil + 1 }, { wrapKeyId: 'synthetic-other-wrap-id' }, { publicJWKS: other.config.publicJWKS }]) {
    const changed = await f.policy({ ...f.config, ...change }); assert.notEqual(changed.binding, p.binding);
    await rejected(changed.unseal(row));
  }
  const otherObject = await f.policy(f.config, f.wrappingKey, other.objectId); assert.notEqual(otherObject.binding, p.binding);
  await rejected(otherObject.unseal(row));
  const otherKey = await f.policy(f.config, other.wrappingKey); assert.equal(otherKey.binding, p.binding);
  await rejected(otherKey.unseal(row)); // Key bytes need not appear in the public binding to authenticate ciphertext.
  const timeoutOnly = await f.policy({ ...f.config, timeoutMs: 10 }); assert.equal(timeoutOnly.binding, p.binding);
  assertSet(await timeoutOnly.unseal(row), token, f.refreshToken); // Transport budget is not an authorization identity.
  const old = await legacy.completeProfile(legacy.parseConfiguration(JSON.stringify(f.config)), f.wrappingKey, f.objectId);
  assert.notEqual(old.binding, p.binding); await assert.rejects(legacy.unseal(old, row));
  const oldEnvelope = await legacy.seal(old, { accessToken: token, refreshToken: f.refreshToken }, row.version, row.expires_at);
  await rejected(p.unseal({ version: row.version, expires_at: row.expires_at, ...oldEnvelope }));
});

test('RP13 valid AEAD is insufficient: decrypted claims, complete-set shape and signed expiry are rechecked', async () => {
  const f = await fixture(), p = await f.policy(), token = await f.token(), exp = (await p.verifyAccess(token)).expiresAt;
  for (const badToken of [await f.token({ client_id: null }), await f.token({ pi1_gateway: {} }),
    await f.token({ pi1_registry_gateway: { ...f.claims().pi1_registry_gateway, authority: 'other' } }), 'not-a-jwt']) {
    const row = await f.rawEnvelope(p, JSON.stringify({ accessToken: badToken, refreshToken: f.refreshToken }), 1, exp);
    await rejected(p.unseal(row));
  }
  const valid = JSON.stringify({ accessToken: token, refreshToken: f.refreshToken });
  for (const plaintext of [valid.slice(0, -1) + ',"extra":true}', valid.slice(0, -1) + ',"refreshToken":' + JSON.stringify(f.refreshToken) + '}',
    valid + '{}', JSON.stringify({ accessToken: token }), JSON.stringify({ accessToken: token, refreshToken: 'bad whitespace' }),
    JSON.stringify({ accessToken: 42, refreshToken: f.refreshToken })]) {
    await rejected(p.unseal(await f.rawEnvelope(p, plaintext, 1, exp)));
  }
  await rejected(p.unseal(await f.rawEnvelope(p, valid, 1, exp - 1)));
});

test('RP14 input records are snapshotted before await; accessors, extra keys and custom prototypes are refused', async () => {
  const f = await fixture(), p = await f.policy(), token = await f.token(), exp = (await p.verifyAccess(token)).expiresAt;
  const set = { accessToken: token, refreshToken: f.refreshToken }, sealing = p.seal(set, 1, exp);
  set.accessToken = 'caller-mutated'; set.refreshToken = 'caller-mutated';
  const row = { version: 1, expires_at: exp, ...await sealing }, opening = p.unseal(row);
  row.version = 99; row.nonce = 'caller-mutated';
  assertSet(await opening, token, f.refreshToken);
  let getters = 0;
  const accessor = { get accessToken() { getters++; return token; }, refreshToken: f.refreshToken };
  const toJSON = { accessToken: token, refreshToken: f.refreshToken, toJSON() { getters++; return {}; } };
  const hidden = { accessToken: token, refreshToken: f.refreshToken }; Object.defineProperty(hidden, 'extra', { value: true });
  for (const bad of [accessor, toJSON, hidden, { accessToken: token, refreshToken: f.refreshToken, [Symbol('extra')]: true },
    Object.assign(Object.create({ inherited: true }), { accessToken: token, refreshToken: f.refreshToken }), [], null]) {
    await rejected(p.seal(bad, 1, exp));
  }
  const validRow = (await envelopeFor(f, p)).row;
  const rowAccessor = { ...validRow }; Object.defineProperty(rowAccessor, 'nonce', { get() { getters++; return validRow.nonce; } });
  await rejected(p.unseal(rowAccessor)); assert.equal(getters, 0);
});

test('RP15 expired historical inspection never permits sealing or supplies a publication verdict', async t => {
  t.mock.method(Date, 'now', () => 1800000000000);
  const f = await fixture(), p = await f.policy(), token = await f.token({ iat: now() - 200, exp: now() - 1 });
  await rejected(p.verifyAccess(token));
  const facts = await p.verifyAccess(token, true); assert.deepEqual(Object.keys(facts), ['expiresAt', 'issuedAt']);
  await rejected(p.seal({ accessToken: token, refreshToken: f.refreshToken }, 1, facts.expiresAt));
  const row = await f.rawEnvelope(p, JSON.stringify({ accessToken: token, refreshToken: f.refreshToken }), 1, facts.expiresAt);
  assertSet(await p.unseal(row), token, f.refreshToken); // Private inspection only; NO runtime publishes this result.
});

test('RP16 replay remains possible without an independent current head; no management or publication API exists', async () => {
  const f = await fixture(), p = await f.policy(), first = await envelopeFor(f, p, undefined, 1);
  const second = await envelopeFor(f, p, await f.token({ iat: now() - 1 }), 2);
  assertSet(await p.unseal(second.row), second.token, f.refreshToken);
  assertSet(await p.unseal(first.row), first.token, f.refreshToken); // INTENTIONAL limitation observation, NOT an anti-rollback pass.
  const recreated = await f.policy(); assert.equal(recreated.binding, p.binding);
  assertSet(await recreated.unseal(first.row), first.token, f.refreshToken);
  for (const name of ['credentials', 'fetch', 'enrol', 'reset', 'recover', 'revoke', 'activate']) assert.equal(Object.hasOwn(p, name), false);
  for (const flag of ['registration_checked', 'authorization_granted', 'handoff_implemented', 'management_implemented',
    'production_profile_wired', 'hosted_admission', 'independent_currentness_established']) assert.equal(scope[flag], false);
});
