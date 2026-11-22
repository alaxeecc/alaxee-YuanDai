/**
 * PI-1 local Supabase-shaped ES256 assertion experiment.
 * NOT a login service, an authorization decision, or a deployable gateway.
 * Trusted configuration only; no environment, network, database, or storage adapter.
 */
import { importJWK } from 'jose/key/import';
import { jwtVerify } from 'jose/jwt/verify';
import { decodeProtectedHeader } from 'jose/decode/protected_header';

const AUDIENCE = 'authenticated';
const MAX_TOKEN_BYTES = 8192;
const MAX_NUMERIC_DATE = 253402300799;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const KEY_ID = /^[A-Za-z0-9_-]{1,128}$/;
const NOT_PERMISSION = Object.freeze({
  currentness_proven: false,
  authorization_granted: false,
  service_allowed: false,
});
const REJECTED = Object.freeze({
  status: 'rejected',
  error: Object.freeze({ code: 'UNVERIFIED_IDENTITY' }),
  ...NOT_PERMISSION,
});

const own = (value, name) => Object.hasOwn(value, name);
function dataObject(value, allowed, required = allowed) {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    && [Object.prototype, null].includes(Object.getPrototypeOf(value))
    && Reflect.ownKeys(value).every(name => typeof name === 'string'
      && allowed.includes(name)
      && own(Object.getOwnPropertyDescriptor(value, name), 'value'))
    && required.every(name => own(value, name));
}
function dataArray(value, min, max) {
  return Array.isArray(value) && value.length >= min && value.length <= max
    && Reflect.ownKeys(value).length === value.length + 1
    && Array.from({ length: value.length }, (_, index) => String(index)).every(name => {
      const descriptor = Object.getOwnPropertyDescriptor(value, name);
      return descriptor && own(descriptor, 'value');
    });
}
function trusted(condition) {
  if (!condition) throw new TypeError('INVALID_TRUSTED_PROFILE');
}
function numericDate(value) {
  return Number.isSafeInteger(value) && value > 0 && value <= MAX_NUMERIC_DATE;
}
function canonicalBase64url(value) {
  return typeof value === 'string' && /^[A-Za-z0-9_-]+$/.test(value)
    && Buffer.from(value, 'base64url').toString('base64url') === value;
}
function validIssuer(issuer) {
  if (typeof issuer !== 'string' || issuer.length > 256) return false;
  try {
    const url = new URL(issuer);
    return url.protocol === 'https:' && url.username === '' && url.password === ''
      && url.search === '' && url.hash === '' && url.port === ''
      && issuer === `${url.origin}/auth/v1`;
  } catch {
    return false;
  }
}

/**
 * An async factory: imports only a bounded, explicitly supplied PUBLIC JWKS snapshot.
 * maxTokenLifetimeSeconds is mandatory trusted policy (1..3600), not a provider fact.
 * clock is a trusted epoch-seconds function; injection exists for deterministic tests.
 * This is not a sandbox against malicious code/Proxies in the same process.
 */
export async function createSupabaseEs256Verifier(options) {
  let issuer, lifetime, clock, snapshots;
  try {
    trusted(dataObject(options,
      ['issuer', 'publicJWKS', 'maxTokenLifetimeSeconds', 'clock'],
      ['issuer', 'publicJWKS', 'maxTokenLifetimeSeconds']));
    issuer = options.issuer;
    lifetime = options.maxTokenLifetimeSeconds;
    clock = own(options, 'clock') ? options.clock : () => Math.floor(Date.now() / 1000);
    trusted(validIssuer(issuer));
    trusted(Number.isSafeInteger(lifetime) && lifetime >= 1 && lifetime <= 3600);
    trusted(typeof clock === 'function');
    trusted(dataObject(options.publicJWKS, ['keys']));
    trusted(dataArray(options.publicJWKS.keys, 1, 4));

    const keyIds = new Set();
    // Snapshot ALL keys before the first await; caller mutations cannot change this profile.
    snapshots = options.publicJWKS.keys.map(key => {
      trusted(dataObject(key,
        ['kty', 'crv', 'x', 'y', 'kid', 'alg', 'use', 'key_ops', 'ext'],
        ['kty', 'crv', 'x', 'y', 'kid']));
      trusted(key.kty === 'EC' && key.crv === 'P-256');
      trusted(!own(key, 'alg') || key.alg === 'ES256');
      trusted(!own(key, 'use') || key.use === 'sig');
      trusted(!own(key, 'ext') || typeof key.ext === 'boolean');
      trusted(!own(key, 'key_ops') || (dataArray(key.key_ops, 1, 1) && key.key_ops[0] === 'verify'));
      trusted(typeof key.kid === 'string' && KEY_ID.test(key.kid) && !keyIds.has(key.kid));
      keyIds.add(key.kid);
      for (const coordinate of ['x', 'y']) {
        trusted(typeof key[coordinate] === 'string' && key[coordinate].length === 43
          && canonicalBase64url(key[coordinate])
          && Buffer.from(key[coordinate], 'base64url').length === 32);
      }
      return {
        kty: 'EC', crv: 'P-256', x: key.x, y: key.y, kid: key.kid,
        ...(own(key, 'alg') ? { alg: key.alg } : {}),
        ...(own(key, 'use') ? { use: key.use } : {}),
        ...(own(key, 'ext') ? { ext: key.ext } : {}),
        ...(own(key, 'key_ops') ? { key_ops: ['verify'] } : {}),
      };
    });
  } catch {
    throw new TypeError('INVALID_TRUSTED_PROFILE');
  }

  const keys = new Map();
  try {
    for (const snapshot of snapshots) {
      const key = await importJWK(snapshot, 'ES256');
      trusted(key.type === 'public' && key.algorithm.name === 'ECDSA'
        && key.algorithm.namedCurve === 'P-256' && key.usages.length === 1
        && key.usages[0] === 'verify');
      keys.set(snapshot.kid, key);
    }
  } catch {
    throw new TypeError('INVALID_TRUSTED_PROFILE');
  }

  return Object.freeze({
    async verifyAuthorization(authorization) {
      // There is no per-request issuer, audience, key, clock, Owner, or grant override.
      if (arguments.length !== 1 || typeof authorization !== 'string'
        || authorization.length > MAX_TOKEN_BYTES + 7 || !authorization.startsWith('Bearer ')) {
        return REJECTED;
      }
      const token = authorization.slice(7);
      if (token.length > MAX_TOKEN_BYTES) return REJECTED;
      const parts = token.split('.');
      if (parts.length !== 3 || parts[0].length > 1024 || parts[2].length !== 86
        || !parts.every(canonicalBase64url)) return REJECTED;

      try {
        const header = decodeProtectedHeader(token);
        if (!dataObject(header, ['alg', 'kid', 'typ']) || header.alg !== 'ES256'
          || header.typ !== 'JWT' || typeof header.kid !== 'string' || !keys.has(header.kid)) {
          return REJECTED;
        }
        const startedAt = clock();
        if (!numericDate(startedAt)) return REJECTED;
        const verified = await jwtVerify(token, keys.get(header.kid), {
          algorithms: ['ES256'],
          issuer,
          audience: AUDIENCE,
          typ: 'JWT',
          requiredClaims: ['iss', 'aud', 'sub', 'iat', 'exp', 'session_id', 'role', 'is_anonymous', 'aal'],
          currentDate: new Date(startedAt * 1000),
          clockTolerance: 0,
          maxTokenAge: lifetime,
        });
        const claims = verified.payload;
        if (claims.iss !== issuer || claims.aud !== AUDIENCE
          || typeof claims.sub !== 'string' || !UUID.test(claims.sub)
          || typeof claims.session_id !== 'string' || !UUID.test(claims.session_id)
          || claims.role !== 'authenticated' || claims.is_anonymous !== false
          || !['aal1', 'aal2'].includes(claims.aal)) return REJECTED;
        if (!numericDate(claims.iat) || !numericDate(claims.exp)
          || claims.iat > startedAt || claims.exp <= startedAt
          || claims.exp <= claims.iat || claims.exp - claims.iat > lifetime) return REJECTED;
        // Supabase documents nbf as OPTIONAL. Absence is not replaced with a fabricated claim.
        if (own(claims, 'nbf') && (!numericDate(claims.nbf) || claims.nbf < claims.iat
          || claims.nbf > startedAt || claims.nbf >= claims.exp)) return REJECTED;
        const finishedAt = clock();
        if (!numericDate(finishedAt) || finishedAt < startedAt || claims.exp <= finishedAt) return REJECTED;

        return Object.freeze({
          status: 'verified_identity_assertion',
          assertion: Object.freeze({
            issuer: claims.iss,
            subject: claims.sub,
            session_id: claims.session_id,
            issued_at: claims.iat,
            expires_at: claims.exp,
          }),
          ...NOT_PERMISSION,
        });
      } catch {
        // Do not echo JWTs, claims, key material, library errors, or diagnostic details.
        return REJECTED;
      }
    },
  });
}
