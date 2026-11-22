import { networkAttemptCount } from './network-guard.mjs';
import assert from 'node:assert/strict';
import test from 'node:test';
import { generateKeyPair } from 'jose/key/generate/keypair';
import { exportJWK } from 'jose/key/export';
import { SignJWT } from 'jose/jwt/sign';
import { createSupabaseEs256Verifier } from './verifier.mjs';

// All identities are invented. No provider URL, key, token, environment, or data is read.
const NOW = 1800000000;
const ISSUER = 'https://identity-fixture.invalid/auth/v1';
const OTHER_ISSUER = 'https://other-identity-fixture.invalid/auth/v1';
const SUBJECT = '11111111-1111-4111-8111-111111111111';
const SESSION = '22222222-2222-4222-8222-222222222222';
const OTHER_SUBJECT = '33333333-3333-4333-8333-333333333333';
const OTHER_SESSION = '44444444-4444-4444-8444-444444444444';
const KID = 'fixture-current';
const HEADER = { alg: 'ES256', typ: 'JWT', kid: KID };
const first = await generateKeyPair('ES256', { extractable: false });
const second = await generateKeyPair('ES256', { extractable: false });
const firstPublic = { ...await exportJWK(first.publicKey), kid: KID, alg: 'ES256', use: 'sig' };
const secondPublic = { ...await exportJWK(second.publicKey), kid: 'fixture-next', alg: 'ES256', use: 'sig' };
const expectedRejection = {
  status: 'rejected', error: { code: 'UNVERIFIED_IDENTITY' },
  currentness_proven: false, authorization_granted: false, service_allowed: false,
};

function profile(overrides = {}) {
  return {
    issuer: ISSUER,
    publicJWKS: { keys: [structuredClone(firstPublic)] },
    maxTokenLifetimeSeconds: 3600,
    clock: () => NOW,
    ...overrides,
  };
}
function payload(overrides = {}) {
  return {
    iss: ISSUER, aud: 'authenticated', sub: SUBJECT, session_id: SESSION,
    iat: NOW - 60, exp: NOW + 300, role: 'authenticated', is_anonymous: false, aal: 'aal1',
    email: 'fixture@example.invalid', phone: '',
    app_metadata: { provider: 'synthetic' }, user_metadata: { display_name: 'not returned' },
    ...overrides,
  };
}
async function mint(overrides = {}, { header = HEADER, key = first.privateKey, remove = [] } = {}) {
  const claims = payload(overrides);
  for (const name of remove) delete claims[name];
  return new SignJWT(claims).setProtectedHeader(header).sign(key);
}
const encode = text => Buffer.from(text).toString('base64url');
// Only malformed-fixture minting uses low-level signing; the verifier always uses jose.
async function rawSigned(headerText, payloadText, key = first.privateKey) {
  const input = `${encode(headerText)}.${encode(payloadText)}`;
  const signature = await crypto.subtle.sign({ name: 'ECDSA', hash: 'SHA-256' }, key, Buffer.from(input));
  return `${input}.${Buffer.from(signature).toString('base64url')}`;
}
async function rejected(verifier, token) {
  const result = await verifier.verifyAuthorization(`Bearer ${token}`);
  assert.deepEqual(result, expectedRejection);
  assert(Object.isFrozen(result));
  assert(Object.isFrozen(result.error));
}
function assertion(result, subject = SUBJECT, session = SESSION, issuer = ISSUER) {
  assert.equal(result.status, 'verified_identity_assertion');
  assert.deepEqual(Object.keys(result).sort(),
    ['status', 'assertion', 'currentness_proven', 'authorization_granted', 'service_allowed'].sort());
  assert.deepEqual(Object.keys(result.assertion).sort(),
    ['issuer', 'subject', 'session_id', 'issued_at', 'expires_at'].sort());
  assert.equal(result.assertion.issuer, issuer);
  assert.equal(result.assertion.subject, subject);
  assert.equal(result.assertion.session_id, session);
  for (const field of ['currentness_proven', 'authorization_granted', 'service_allowed']) {
    assert.equal(result[field], false);
  }
  assert(Object.isFrozen(result));
  assert(Object.isFrozen(result.assertion));
}
async function invalidProfile(options) {
  await assert.rejects(createSupabaseEs256Verifier(options), {
    name: 'TypeError', message: 'INVALID_TRUSTED_PROFILE',
  });
}

test('S01 verifies a session-bearing user without optional nbf', async () => {
  const verifier = await createSupabaseEs256Verifier(profile());
  const result = await verifier.verifyAuthorization(`Bearer ${await mint()}`);
  assertion(result);
  assert.equal(result.assertion.issued_at, NOW - 60);
  assert.equal(result.assertion.expires_at, NOW + 300);
  assert(!Object.hasOwn(result.assertion, 'nbf'));
});

test('S02 validates optional nbf at the exact current boundary', async () => {
  const verifier = await createSupabaseEs256Verifier(profile());
  for (const nbf of [NOW - 60, NOW]) {
    assertion(await verifier.verifyAuthorization(`Bearer ${await mint({ nbf })}`));
  }
  assertion(await verifier.verifyAuthorization(`Bearer ${await mint({ iat: NOW, nbf: NOW, exp: NOW + 1 })}`));
});

test('S03 enforces bounded lifetime and interval ordering', async () => {
  const verifier = await createSupabaseEs256Verifier(profile());
  assertion(await verifier.verifyAuthorization(`Bearer ${await mint({ iat: NOW, exp: NOW + 3600 })}`));
  for (const interval of [
    { iat: NOW, exp: NOW + 3601 }, { iat: NOW, exp: NOW },
    { iat: NOW - 1, exp: NOW - 2 }, { iat: NOW - 3600, exp: NOW + 1 },
  ]) await rejected(verifier, await mint(interval));
});

test('S04 rejects tampered signed payload and signature', async () => {
  const verifier = await createSupabaseEs256Verifier(profile());
  const token = await mint();
  const parts = token.split('.');
  const changedClaims = JSON.parse(Buffer.from(parts[1], 'base64url').toString('utf8'));
  changedClaims.sub = OTHER_SUBJECT;
  await rejected(verifier, [parts[0], encode(JSON.stringify(changedClaims)), parts[2]].join('.'));
  const signature = Buffer.from(parts[2], 'base64url'); signature[0] ^= 1;
  await rejected(verifier, [parts[0], parts[1], signature.toString('base64url')].join('.'));
});

test('S05 rejects a different signing key under a trusted kid', async () => {
  const verifier = await createSupabaseEs256Verifier(profile());
  await rejected(verifier, await mint({}, { key: second.privateKey }));
});

test('S06 rejects unknown or absent kid without discovery', async () => {
  const verifier = await createSupabaseEs256Verifier(profile());
  for (const kid of ['unregistered', '', null, 7]) {
    await rejected(verifier, await rawSigned(JSON.stringify({ ...HEADER, kid }), JSON.stringify(payload())));
  }
  const header = { ...HEADER }; delete header.kid;
  await rejected(verifier, await rawSigned(JSON.stringify(header), JSON.stringify(payload())));
  assert.equal(networkAttemptCount(), 0);
});

test('S07 rejects none HMAC RSA and unexpected algorithm headers', async () => {
  const verifier = await createSupabaseEs256Verifier(profile());
  const hmac = await crypto.subtle.importKey('raw', crypto.getRandomValues(new Uint8Array(32)),
    { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  await rejected(verifier, await mint({}, { header: { ...HEADER, alg: 'HS256' }, key: hmac }));
  const rsa = await generateKeyPair('RS256', { modulusLength: 2048, extractable: false });
  await rejected(verifier, await mint({}, { header: { ...HEADER, alg: 'RS256' }, key: rsa.privateKey }));
  for (const alg of ['none', 'ES384', 'es256', null, 1]) {
    await rejected(verifier, await rawSigned(JSON.stringify({ ...HEADER, alg }), JSON.stringify(payload())));
  }
  await rejected(verifier, `${encode(JSON.stringify({ ...HEADER, alg: 'none' }))}.${encode(JSON.stringify(payload()))}.`);
});

test('S08 rejects embedded keys URLs and unsupported headers', async () => {
  const verifier = await createSupabaseEs256Verifier(profile());
  for (const extra of [
    { jku: 'https://key-fixture.invalid/keys' }, { x5u: 'https://key-fixture.invalid/cert' },
    { jwk: firstPublic }, { x5c: [] }, { crit: [] }, { b64: true }, { extra: 'ignored-is-not-allowed' },
  ]) await rejected(verifier, await rawSigned(JSON.stringify({ ...HEADER, ...extra }), JSON.stringify(payload())));
  assert.equal(networkAttemptCount(), 0);
});

test('S09 requires exact header types and canonical compact form', async () => {
  const verifier = await createSupabaseEs256Verifier(profile());
  for (const header of [
    { ...HEADER, typ: 'jwt' }, { ...HEADER, typ: 'at+jwt' }, { ...HEADER, typ: null },
    { alg: 'ES256', kid: KID }, { typ: 'JWT', kid: KID }, [], null,
  ]) await rejected(verifier, await rawSigned(JSON.stringify(header), JSON.stringify(payload())));
  const parts = (await mint()).split('.');
  for (const token of [
    parts.join('.').concat('.extra'), parts.slice(0, 2).join('.'),
    [parts[0] + '=', parts[1], parts[2]].join('.'),
    [parts[0], parts[1] + '\n', parts[2]].join('.'),
    ['A', parts[1], parts[2]].join('.'),
    [parts[0], parts[1], parts[2].slice(1)].join('.'),
  ]) await rejected(verifier, token);
  // Alter unused base64url bits without altering decoded signature bytes.
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_';
  const alias = parts[2].slice(0, -1) + alphabet[alphabet.indexOf(parts[2].at(-1)) + 1];
  assert(Buffer.from(alias, 'base64url').equals(Buffer.from(parts[2], 'base64url')));
  await rejected(verifier, [parts[0], parts[1], alias].join('.'));
});

test('S10 pins the exact trusted issuer', async () => {
  const verifier = await createSupabaseEs256Verifier(profile());
  for (const iss of [OTHER_ISSUER, ISSUER + '/', ISSUER + '?trusted=true', ISSUER.replace('https:', 'http:'),
    'https://identity-fixture.invalid.attacker.invalid/auth/v1']) {
    await rejected(verifier, await mint({ iss }));
  }
});

test('S11 pins a single authenticated audience', async () => {
  const verifier = await createSupabaseEs256Verifier(profile());
  for (const aud of ['anon', 'other', '', ['authenticated'], ['other', 'authenticated'], null, 1]) {
    await rejected(verifier, await mint({ aud }));
  }
});

test('S12 rejects non-user roles', async () => {
  const verifier = await createSupabaseEs256Verifier(profile());
  for (const role of ['anon', 'service_role', 'postgres', 'supabase_admin', 'owner', '', null, ['authenticated']]) {
    await rejected(verifier, await mint({ role }));
  }
});

test('S13 requires explicit non-anonymous flag and known assurance', async () => {
  const verifier = await createSupabaseEs256Verifier(profile());
  for (const is_anonymous of [true, 'false', 0, null]) await rejected(verifier, await mint({ is_anonymous }));
  for (const aal of ['aal0', 'aal3', '', null, 2]) await rejected(verifier, await mint({ aal }));
  // A signed aal2 claim is accepted as a user-profile shape, NOT a recent MFA decision.
  assertion(await verifier.verifyAuthorization(`Bearer ${await mint({ aal: 'aal2' })}`));
});

test('S14 requires canonical non-nil subject and session UUIDs', async () => {
  const verifier = await createSupabaseEs256Verifier(profile());
  for (const field of ['sub', 'session_id']) {
    for (const value of ['', null, 12, [], '00000000-0000-0000-0000-000000000000',
      '11111111-1111-4111-7111-111111111111', 'AAAAAAAA-AAAA-4AAA-8AAA-AAAAAAAAAAAA', SUBJECT + '\u0000']) {
      await rejected(verifier, await mint({ [field]: value }));
    }
  }
});

test('S15 requires all identity and user-profile claims', async () => {
  const verifier = await createSupabaseEs256Verifier(profile());
  for (const field of ['iss', 'aud', 'sub', 'iat', 'exp', 'session_id', 'role', 'is_anonymous', 'aal']) {
    await rejected(verifier, await mint({}, { remove: [field] }));
  }
});

test('S16 requires finite integral positive bounded numeric dates', async () => {
  const verifier = await createSupabaseEs256Verifier(profile());
  for (const field of ['iat', 'exp', 'nbf']) {
    for (const value of [null, '1800000000', NOW + 0.5, 0, -1, {}, Number.MAX_SAFE_INTEGER + 1, 253402300800]) {
      await rejected(verifier, await mint({ [field]: value }));
    }
  }
});

test('S17 rejects future issue time and expired boundary without leeway', async () => {
  const verifier = await createSupabaseEs256Verifier(profile());
  for (const times of [
    { iat: NOW + 1 }, { exp: NOW }, { exp: NOW - 1 },
    { iat: NOW - 3600, exp: NOW },
  ]) await rejected(verifier, await mint(times));
});

test('S18 validates every present nbf and its ordering', async () => {
  const verifier = await createSupabaseEs256Verifier(profile());
  for (const nbf of [NOW + 1, NOW - 61, NOW + 300]) await rejected(verifier, await mint({ nbf }));
  await rejected(verifier, await mint({ iat: NOW - 60, nbf: NOW - 30, exp: NOW - 30 }));
});

test('S19 rechecks expiration after asynchronous verification', async () => {
  let calls = 0;
  const verifier = await createSupabaseEs256Verifier(profile({ clock: () => calls++ === 0 ? NOW : NOW + 300 }));
  await rejected(verifier, await mint());
  assert.equal(calls, 2);
});

test('S20 rejects clock rollback failure and invalid readings', async () => {
  const token = await mint();
  for (const value of [0, -1, NaN, Infinity, NOW + 0.1, '1800000000', null, 253402300800]) {
    await rejected(await createSupabaseEs256Verifier(profile({ clock: () => value })), token);
  }
  for (const mode of ['rollback', 'throw', 'invalid-second-read']) {
    let calls = 0;
    const verifier = await createSupabaseEs256Verifier(profile({ clock: () => {
      if (calls++ === 0) return NOW;
      if (mode === 'throw') throw new Error('fixture diagnostic must not be echoed');
      return mode === 'rollback' ? NOW - 1 : NaN;
    } }));
    await rejected(verifier, token);
  }
  await rejected(await createSupabaseEs256Verifier(profile({ clock: () => { throw new Error('private diagnostic'); } })), token);
});

test('S21 requires explicit bounded trusted configuration', async () => {
  for (const options of [undefined, null, [], {}, profile({ clock: 3 }), profile({ unexpected: true }),
    ...[0, -1, 3601, 1.5, '3600', null].map(maxTokenLifetimeSeconds => profile({ maxTokenLifetimeSeconds }))]) {
    await invalidProfile(options);
  }
  const absentLifetime = profile(); delete absentLifetime.maxTokenLifetimeSeconds;
  await invalidProfile(absentLifetime);
  const accessors = profile(); let accessed = false;
  Object.defineProperty(accessors, 'issuer', { get() { accessed = true; return ISSUER; } });
  await invalidProfile(accessors); assert.equal(accessed, false);
  const verifier = await createSupabaseEs256Verifier(profile({ maxTokenLifetimeSeconds: 1 }));
  assertion(await verifier.verifyAuthorization(`Bearer ${await mint({ iat: NOW, exp: NOW + 1 })}`));
});

test('S22 validates canonical HTTPS auth issuer configuration', async () => {
  const userInfoIssuer = new URL(ISSUER);
  userInfoIssuer.username = 'fixture-user'; userInfoIssuer.password = 'not-a-credential';
  for (const issuer of [null, 1, '', 'http://identity-fixture.invalid/auth/v1',
    ISSUER + '/', ISSUER + '?x=1', ISSUER + '#fragment',
    userInfoIssuer.href,
    'https://identity-fixture.invalid:444/auth/v1',
    'https://identity-fixture.invalid/auth/%76%31',
    'https://identity-fixture.invalid', 'https://IDENTITY-FIXTURE.invalid/auth/v1',
    'https://' + 'a'.repeat(250) + '.invalid/auth/v1']) await invalidProfile(profile({ issuer }));
});

test('S23 accepts only bounded unique public key snapshots', async () => {
  for (const publicJWKS of [null, [], {}, { keys: [] }, { keys: new Array(1) },
    { keys: Array.from({ length: 5 }, (_, index) => ({ ...firstPublic, kid: `fixture-${index}` })) },
    { keys: [firstPublic, { ...firstPublic }] }, { keys: [firstPublic], url: 'https://keys.invalid' }]) {
    await invalidProfile(profile({ publicJWKS }));
  }
  const extra = [firstPublic]; extra.unexpected = true;
  await invalidProfile(profile({ publicJWKS: { keys: extra } }));
  let accessed = false;
  const keys = []; Object.defineProperty(keys, '0', { get() { accessed = true; return firstPublic; } });
  await invalidProfile(profile({ publicJWKS: { keys } })); assert.equal(accessed, false);
  const four = Array.from({ length: 4 }, (_, index) => ({ ...firstPublic, kid: `fixture-${index}` }));
  const verifier = await createSupabaseEs256Verifier(profile({ publicJWKS: { keys: four } }));
  assertion(await verifier.verifyAuthorization(`Bearer ${await mint({}, { header: { ...HEADER, kid: 'fixture-3' } })}`));
});

test('S24 rejects private symmetric or foreign key metadata', async () => {
  for (const patch of [
    { d: 'forbidden-private-field' }, { k: 'forbidden-symmetric-field' },
    { kty: 'oct' }, { kty: 'RSA' }, { crv: 'P-384' }, { alg: 'HS256' }, { use: 'enc' },
    { jku: 'https://keys.invalid' }, { x5c: [] }, { x5u: 'https://cert.invalid' },
    { kid: '' }, { kid: 12 }, { kid: '../not-a-key-id' }, { kid: 'x'.repeat(129) },
  ]) await invalidProfile(profile({ publicJWKS: { keys: [{ ...firstPublic, ...patch }] } }));
  let accessed = false;
  const key = { ...firstPublic };
  Object.defineProperty(key, 'x', { get() { accessed = true; return firstPublic.x; } });
  await invalidProfile(profile({ publicJWKS: { keys: [key] } })); assert.equal(accessed, false);
});

test('S25 rejects noncanonical coordinates and invalid curve points', async () => {
  for (const coordinate of ['x', 'y']) {
    for (const value of ['', null, 1, firstPublic[coordinate] + '=', 'A'.repeat(42), '*'.repeat(43)]) {
      await invalidProfile(profile({ publicJWKS: { keys: [{ ...firstPublic, [coordinate]: value }] } }));
    }
  }
  await invalidProfile(profile({ publicJWKS: { keys: [{ ...firstPublic, x: 'A'.repeat(43), y: 'A'.repeat(43) }] } }));
});

test('S26 accepts only optional verification metadata of allowed types', async () => {
  for (const patch of [{ key_ops: ['sign'] }, { key_ops: ['verify', 'verify'] }, { key_ops: [] },
    { key_ops: 'verify' }, { ext: 'true' }, { alg: null }, { use: null }]) {
    await invalidProfile(profile({ publicJWKS: { keys: [{ ...firstPublic, ...patch }] } }));
  }
  const bare = { ...firstPublic }; delete bare.alg; delete bare.use; delete bare.ext; delete bare.key_ops;
  for (const key of [bare, { ...bare, key_ops: ['verify'], ext: true }, { ...bare, ext: false }]) {
    const verifier = await createSupabaseEs256Verifier(profile({ publicJWKS: { keys: [key] } }));
    assertion(await verifier.verifyAuthorization(`Bearer ${await mint()}`));
  }
});

test('S27 snapshots all trusted settings before asynchronous imports', async () => {
  const options = profile({ publicJWKS: { keys: [structuredClone(firstPublic), structuredClone(secondPublic)] } });
  const promise = createSupabaseEs256Verifier(options);
  options.issuer = OTHER_ISSUER; options.maxTokenLifetimeSeconds = 1; options.clock = () => 0;
  for (const key of options.publicJWKS.keys) { key.kid = 'untrusted'; key.x = 'A'.repeat(43); }
  options.publicJWKS.keys.length = 0;
  const verifier = await promise;
  assertion(await verifier.verifyAuthorization(`Bearer ${await mint()}`));
  assertion(await verifier.verifyAuthorization(`Bearer ${await mint({}, {
    header: { ...HEADER, kid: 'fixture-next' }, key: second.privateKey,
  })}`));
  assert(Object.isFrozen(verifier));
});

test('S28 trusts only explicit immutable rotation snapshots', async () => {
  const both = await createSupabaseEs256Verifier(profile({ publicJWKS: { keys: [firstPublic, secondPublic] } }));
  const nextOnly = await createSupabaseEs256Verifier(profile({ publicJWKS: { keys: [secondPublic] } }));
  const oldToken = await mint();
  const nextToken = await mint({}, { header: { ...HEADER, kid: 'fixture-next' }, key: second.privateKey });
  assertion(await both.verifyAuthorization(`Bearer ${oldToken}`));
  assertion(await both.verifyAuthorization(`Bearer ${nextToken}`));
  await rejected(nextOnly, oldToken);
  assertion(await nextOnly.verifyAuthorization(`Bearer ${nextToken}`));
  // This tests supplied snapshots, not remote JWKS freshness or real key revocation.
});

test('S29 rejects bearer and API-key envelopes without coercion', async () => {
  const verifier = await createSupabaseEs256Verifier(profile());
  const token = await mint(); let coerced = false;
  for (const authorization of [undefined, null, 1, [], { toString() { coerced = true; return `Bearer ${token}`; } },
    '', token, `bearer ${token}`, ` Bearer ${token}`, `Bearer  ${token}`, `Bearer ${token}\r\n`,
    `Bearer ${token}, Bearer ${token}`, ['sb', 'publishable', 'fixture'].join('_'),
    `Bearer ${['sb', 'secret', 'fixture'].join('_')}`]) {
    assert.deepEqual(await verifier.verifyAuthorization(authorization), expectedRejection);
  }
  assert.equal(coerced, false);
  await rejected(verifier, await mint({ user_metadata: { padding: 'x'.repeat(9000) } }));
  await rejected(verifier, await rawSigned(JSON.stringify({ ...HEADER, extra: 'x'.repeat(1100) }), JSON.stringify(payload())));
});

test('S30 never promotes metadata or identity privilege claims', async () => {
  const verifier = await createSupabaseEs256Verifier(profile());
  const token = await mint({
    owner_id: OTHER_SUBJECT, actor_id: OTHER_SESSION, credential_epoch: 999,
    grant: { all: true }, authorization_granted: true, service_allowed: true, currentness_proven: true,
    app_metadata: { owner_id: OTHER_SUBJECT, role: 'service_role' },
    user_metadata: { owner_id: OTHER_SUBJECT, session_id: OTHER_SESSION },
  });
  const result = await verifier.verifyAuthorization(`Bearer ${token}`);
  assertion(result);
  const serialized = JSON.stringify(result);
  assert(!serialized.includes(token)); assert(!serialized.includes(OTHER_SUBJECT));
  assert(!serialized.includes(OTHER_SESSION)); assert(!serialized.includes('service_role'));
});

test('S31 freezes assertions and never reports authorization', async () => {
  const verifier = await createSupabaseEs256Verifier(profile());
  const result = await verifier.verifyAuthorization(`Bearer ${await mint()}`);
  assertion(result);
  assert.throws(() => { result.service_allowed = true; }, TypeError);
  assert.throws(() => { result.assertion.subject = OTHER_SUBJECT; }, TypeError);
  const failure = await verifier.verifyAuthorization('not a bearer');
  assert.throws(() => { failure.error.code = 'OK'; }, TypeError);
  assertion(await verifier.verifyAuthorization(`Bearer ${await mint()}`));
});

test('S32 cannot override trust settings on individual requests', async () => {
  const verifier = await createSupabaseEs256Verifier(profile());
  const token = await mint();
  assert.deepEqual(await verifier.verifyAuthorization(`Bearer ${token}`, { issuer: OTHER_ISSUER }), expectedRejection);
  let callbackCalled = false;
  for (const option of ['connect', 'authorize', 'resolveOwner', 'fetch', 'jwksUrl', 'audience']) {
    await invalidProfile(profile({ [option]: () => { callbackCalled = true; } }));
  }
  assert.equal(callbackCalled, false);
  const noArgs = await verifier.verifyAuthorization(); assert.deepEqual(noArgs, expectedRejection);
});

test('S33 rejects signed non-object or malformed JSON payloads', async () => {
  const verifier = await createSupabaseEs256Verifier(profile());
  for (const text of ['null', '[]', '"string"', '42', '{', '']) {
    await rejected(verifier, await rawSigned(JSON.stringify(HEADER), text));
  }
});

test('S34 keeps independent issuer and subject assertions separate', async () => {
  const firstVerifier = await createSupabaseEs256Verifier(profile());
  const otherVerifier = await createSupabaseEs256Verifier(profile({ issuer: OTHER_ISSUER }));
  const a = await mint();
  const b = await mint({ iss: OTHER_ISSUER, sub: OTHER_SUBJECT, session_id: OTHER_SESSION });
  const [ra, rb] = await Promise.all([
    firstVerifier.verifyAuthorization(`Bearer ${a}`), otherVerifier.verifyAuthorization(`Bearer ${b}`),
  ]);
  assertion(ra); assertion(rb, OTHER_SUBJECT, OTHER_SESSION, OTHER_ISSUER);
  await rejected(firstVerifier, b); await rejected(otherVerifier, a);
  assert.notEqual(ra.assertion, rb.assertion);
});

test('S35 reports one generic failure without diagnostic material', async () => {
  const verifier = await createSupabaseEs256Verifier(profile());
  const token = await mint({ iss: OTHER_ISSUER });
  const result = await verifier.verifyAuthorization(`Bearer ${token}`);
  assert.deepEqual(result, expectedRejection);
  const serialized = JSON.stringify(result);
  for (const forbidden of [token, OTHER_ISSUER, SUBJECT, SESSION, KID, 'JWTClaimValidationFailed', 'stack', 'cause']) {
    assert(!serialized.includes(forbidden));
  }
  await assert.rejects(createSupabaseEs256Verifier(profile({ publicJWKS: { keys: [{ ...firstPublic, d: 'fixture' }] } })),
    error => error.message === 'INVALID_TRUSTED_PROFILE' && !Object.hasOwn(error, 'cause'));
});

test('S36 uses nonextractable memory-only signing keys and no network', async () => {
  assert.equal(first.privateKey.extractable, false);
  assert.equal(second.privateKey.extractable, false);
  await assert.rejects(crypto.subtle.exportKey('jwk', first.privateKey));
  await assert.rejects(crypto.subtle.exportKey('pkcs8', second.privateKey));
  assert.equal(networkAttemptCount(), 0);
});
