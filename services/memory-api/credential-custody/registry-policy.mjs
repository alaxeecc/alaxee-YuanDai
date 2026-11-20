/** Independent LOCAL registry-authority credential primitive. NOT a DO, issuer, handoff, recovery or access gate. */
import { importJWK } from 'jose/key/import';
import { compactVerify } from 'jose/jws/compact/verify';
import { parseConfiguration, from64, to64, jsonBytes, requireValue, MAX_VERSION, TOKEN_MAX, UNAVAILABLE,
  seal as sealStored, unseal as unsealStored } from './policy.mjs';

export const REGISTRY_PROFILE = 'supabase-auth-registry-read.v1-local-candidate';
export const REGISTRY_SINGLETON = 'registry-gateway-credentials.v1-local-candidate';
const AUTHORITY = 'project_registry';
const encoder = new TextEncoder();
const date = n => Number.isSafeInteger(n) && n > 0 && n <= 253402300799;
const exact = (o, names) => o !== null && typeof o === 'object' && !Array.isArray(o)
  && Object.keys(o).length === names.length && names.every(k => Object.hasOwn(o, k));
function snapshot(value, names) {
  requireValue(value !== null && typeof value === 'object' && [Object.prototype, null].includes(Object.getPrototypeOf(value)));
  const keys = Reflect.ownKeys(value);
  requireValue(keys.length === names.length && keys.every(k => typeof k === 'string' && names.includes(k)));
  const copy = {};
  for (const name of names) {
    const field = Object.getOwnPropertyDescriptor(value, name);
    requireValue(field !== undefined && Object.hasOwn(field, 'value')); // No getter/toJSON or caller mutation across await.
    copy[name] = field.value;
  }
  return Object.freeze(copy);
}
const unavailable = () => new Error(UNAVAILABLE);

/** Explicit trusted inputs only. Disabled/missing configuration returns null without touching either key input. */
export async function createRegistryCredentialPolicy(rawConfiguration, wrappingKey, objectId) {
  try {
    const c = parseConfiguration(rawConfiguration); // Reuse unchanged strict decoder/config shape, NOT its old profile binding.
    if (c === null) return null;
    requireValue(typeof objectId === 'string' && /^[0-9a-f]{64}$/.test(objectId));
    requireValue(typeof wrappingKey === 'string' && wrappingKey.length === 43);
    const raw = from64(wrappingKey); requireValue(raw.length === 32 && raw.some(b => b !== 0));
    let key;
    try { key = await crypto.subtle.importKey('raw', raw, 'AES-GCM', false, ['encrypt', 'decrypt']); }
    finally { raw.fill(0); }
    const keys = new Map();
    for (const jwk of c.publicJWKS.keys) {
      const k = await importJWK(jwk, 'ES256');
      requireValue(k.type === 'public' && k.algorithm.name === 'ECDSA' && k.algorithm.namedCurve === 'P-256'
        && k.usages.length === 1 && k.usages[0] === 'verify'); keys.set(jwk.kid, k);
    }
    const identity = ['registry-custody-binding.v1-local-candidate', REGISTRY_PROFILE, AUTHORITY, REGISTRY_SINGLETON,
      objectId, c.origin, c.apiKey, c.subject, c.sessionId, c.generation, c.credentialEpoch, c.validUntil, c.wrapKeyId, c.publicJWKS];
    const binding = to64(new Uint8Array(await crypto.subtle.digest('SHA-256', encoder.encode(JSON.stringify(identity)))));
    const p = Object.freeze({ ...c, issuer: c.origin + '/auth/v1', binding, key });
    async function verify(token, historical = false) {
      requireValue(typeof historical === 'boolean' && typeof token === 'string' && token.length <= TOKEN_MAX);
      const parts = token.split('.');
      requireValue(parts.length === 3 && parts[0].length <= 1024 && parts[2].length === 86);
      const decoded = parts.map(from64), header = jsonBytes(decoded[0]);
      requireValue(exact(header, ['alg', 'kid', 'typ']) && header.alg === 'ES256' && header.typ === 'JWT' && keys.has(header.kid));
      const signed = await compactVerify(token, keys.get(header.kid), { algorithms: ['ES256'] });
      const claim = jsonBytes(signed.payload), now = Math.floor(Date.now() / 1000), proof = claim?.pi1_registry_gateway;
      requireValue(claim !== null && typeof claim === 'object' && !Array.isArray(claim)
        && claim.iss === p.issuer && claim.sub === p.subject && claim.session_id === p.sessionId
        && (claim.aud === 'authenticated' || (Array.isArray(claim.aud) && claim.aud.length === 1 && claim.aud[0] === 'authenticated'))
        && claim.role === 'pi1_memory_rpc_gateway_v1' && claim.is_anonymous === false && ['aal1', 'aal2'].includes(claim.aal));
      requireValue(!Object.hasOwn(claim, 'client_id') && !Object.hasOwn(claim, 'pi1_gateway'));
      requireValue(exact(proof, ['profile', 'authority', 'generation', 'credential_epoch'])
        && proof.profile === REGISTRY_PROFILE && proof.authority === AUTHORITY
        && proof.generation === p.generation && proof.credential_epoch === p.credentialEpoch);
      requireValue(date(claim.iat) && date(claim.exp) && claim.iat <= now && claim.exp > claim.iat
        && claim.exp - claim.iat <= 300 && claim.exp <= p.validUntil);
      if (Object.hasOwn(claim, 'nbf')) requireValue(date(claim.nbf) && claim.nbf >= claim.iat && claim.nbf <= now && claim.nbf < claim.exp);
      requireValue(historical || claim.exp > now);
      return Object.freeze({ expiresAt: claim.exp, issuedAt: claim.iat }); // Cryptographic facts only, NEVER current authorization.
    }
    return Object.freeze({ profile: REGISTRY_PROFILE, authority: AUTHORITY, singleton: REGISTRY_SINGLETON, binding,
      async verifyAccess(token, historical = false) {
        try { return await verify(token, historical); } catch { throw unavailable(); }
      },
      async seal(credentials, version, expiresAt) {
        try {
          const set = snapshot(credentials, ['accessToken', 'refreshToken']);
          requireValue(Number.isSafeInteger(version) && version >= 1 && version <= MAX_VERSION && date(expiresAt));
          const claim = await verify(set.accessToken);
          requireValue(claim.expiresAt === expiresAt);
          return await sealStored(p, set, version, expiresAt); // Existing AEAD/AAD format; distinct profile/authority/object binding.
        } catch { throw unavailable(); }
      },
      async unseal(envelope) {
        try {
          // Crypto metadata only. A FUTURE runtime must separately validate the full persisted row/state and current registration.
          const row = snapshot(envelope, ['version', 'expires_at', 'nonce', 'envelope']);
          requireValue(Number.isSafeInteger(row.version) && row.version >= 1 && row.version <= MAX_VERSION && date(row.expires_at));
          const set = await unsealStored(p, row), claim = await verify(set.accessToken, true);
          requireValue(claim.expiresAt === row.expires_at);
          return set; // Private historical inspection, NOT publication/refresh permission; there is no credentials() API here.
        } catch { throw unavailable(); }
      },
    });
  } catch { throw unavailable(); }
}
