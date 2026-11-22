/** LOCAL control-profile cryptographic facts only. No Access login, discovery, currentness or authorization. */
import { importJWK } from 'jose/key/import';
import { compactVerify } from 'jose/jws/compact/verify';
import { decodeRawJson } from '../../memory-api/raw-json/decode.mjs';

export const CONTROL_PROFILE = 'cloudflare-access-registry-control.v1-local-candidate';
export const CONTROL_UNAVAILABLE = 'REGISTRY_CONTROL_UNAVAILABLE';
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const fail = () => { throw new Error(CONTROL_UNAVAILABLE); };
const need = value => { if (!value) fail(); };
const date = n => Number.isSafeInteger(n) && n > 0 && n <= 253402300799;
function shape(value, required, optional = []) {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    && [Object.prototype, null].includes(Object.getPrototypeOf(value))
    && Reflect.ownKeys(value).every(k => typeof k === 'string' && [...required, ...optional].includes(k)
      && Object.hasOwn(Object.getOwnPropertyDescriptor(value, k), 'value'))
    && required.every(k => Object.hasOwn(value, k));
}
function json(bytes) { const r = decodeRawJson(bytes); need(r.valid); return r.value; }
function from64(text) {
  need(typeof text === 'string' && text.length > 0 && /^[A-Za-z0-9_-]+$/.test(text));
  const bytes = Buffer.from(text, 'base64url'); need(bytes.toString('base64url') === text); return bytes;
}
/** Shared synchronous snapshot BEFORE capability/key awaits. accountId/issuer association is TRUSTED CONFIG, not a signed account claim. */
export function parseLocalControlConfiguration(raw) {
  try {
    if (raw === undefined || raw === null) return null;
    need(typeof raw === 'string' && raw.isWellFormed() && Buffer.byteLength(raw) <= 16384);
    const c = json(Buffer.from(raw)); need(c && typeof c === 'object' && !Array.isArray(c));
    if (c.enabled !== true) return null; // No key import, capability inspection or context access while closed.
    need(shape(c, ['enabled', 'controlOrigin', 'accountId', 'issuer', 'audience', 'controllerId', 'objectId', 'targetId', 'validUntil', 'publicJWKS'],
      ['timeoutMs', 'confirmationMs']));
    const u = new URL(c.controlOrigin), issuer = new URL(c.issuer);
    need(u.protocol === 'https:' && u.origin === c.controlOrigin && !u.username && !u.password && !u.port);
    need(issuer.protocol === 'https:' && issuer.origin === c.issuer && !issuer.username && !issuer.password && !issuer.port
      && /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.cloudflareaccess\.com$/.test(issuer.hostname));
    need(typeof c.accountId === 'string' && /^[0-9a-f]{32}$/.test(c.accountId)
      && typeof c.audience === 'string' && /^[0-9a-f]{64}$/.test(c.audience)
      && typeof c.controllerId === 'string' && UUID.test(c.controllerId) && typeof c.targetId === 'string' && UUID.test(c.targetId)
      && typeof c.objectId === 'string' && /^[0-9a-f]{64}$/.test(c.objectId) && date(c.validUntil));
    const timeoutMs = c.timeoutMs ?? 1000, confirmationMs = c.confirmationMs ?? 30000;
    need(Number.isInteger(timeoutMs) && timeoutMs >= 50 && timeoutMs <= 3000
      && Number.isInteger(confirmationMs) && confirmationMs >= 100 && confirmationMs <= 30000);
    need(shape(c.publicJWKS, ['keys']) && Array.isArray(c.publicJWKS.keys)
      && c.publicJWKS.keys.length >= 1 && c.publicJWKS.keys.length <= 4);
    const seen = new Set();
    for (const k of c.publicJWKS.keys) {
      need(shape(k, ['kty', 'kid', 'alg', 'use', 'n', 'e'], ['key_ops']) && k.kty === 'RSA' && k.alg === 'RS256'
        && k.use === 'sig' && /^[A-Za-z0-9._-]{1,64}$/.test(k.kid) && !seen.has(k.kid) && k.e === 'AQAB'
        && (!Object.hasOwn(k, 'key_ops') || Array.isArray(k.key_ops) && k.key_ops.length === 1 && k.key_ops[0] === 'verify'));
      const n = from64(k.n); need([256, 384, 512].includes(n.length) && n[0] >= 128 && n.at(-1) % 2 === 1); seen.add(k.kid);
    }
    return Object.freeze({ ...c, timeoutMs, confirmationMs }); // Decoder freezes all nested JSON; no network/JWKS refresh.
  } catch { fail(); }
}

/** Explicit STATIC PUBLIC inputs; this is not the existing ES256 user/gateway identity profile. */
export async function createLocalControlAccessProfile(rawConfiguration) {
  try {
    need(arguments.length <= 1);
    const c = parseLocalControlConfiguration(rawConfiguration); if (c === null) return null;
    const keys = new Map();
    for (const jwk of c.publicJWKS.keys) {
      const key = await importJWK(jwk, 'RS256');
      need(key.type === 'public' && key.algorithm.name === 'RSASSA-PKCS1-v1_5'
        && [2048, 3072, 4096].includes(key.algorithm.modulusLength) && key.usages.length === 1 && key.usages[0] === 'verify');
      keys.set(jwk.kid, key);
    }
    return Object.freeze({ profile: CONTROL_PROFILE, controlOrigin: c.controlOrigin, accountId: c.accountId,
      issuer: c.issuer, audience: c.audience, controllerId: c.controllerId, objectId: c.objectId, targetId: c.targetId,
      validUntil: c.validUntil, timeoutMs: c.timeoutMs, confirmationMs: c.confirmationMs,
      async verifyToken(token) {
        try {
          need(arguments.length === 1 && typeof token === 'string' && token.length <= 8192);
          const started = Date.now(), parts = token.split('.'); need(parts.length === 3 && parts[0].length <= 1024);
          const decoded = parts.map(from64), h = json(decoded[0]);
          need(shape(h, ['alg', 'kid', 'typ']) && h.alg === 'RS256' && h.typ === 'JWT' && keys.has(h.kid));
          const key = keys.get(h.kid); need(decoded[2].length === key.algorithm.modulusLength / 8);
          const signed = await compactVerify(token, key, { algorithms: ['RS256'] }), claim = json(signed.payload);
          const now = Math.floor(Date.now() / 1000);
          need(Date.now() >= started && claim !== null && typeof claim === 'object' && !Array.isArray(claim)
            && claim.iss === c.issuer && claim.sub === c.controllerId && claim.type === 'app'
            && Array.isArray(claim.aud) && claim.aud.length === 1 && claim.aud[0] === c.audience);
          for (const k of ['common_name', 'service_token_id', 'service_token_status']) need(!Object.hasOwn(claim, k));
          need(date(claim.iat) && date(claim.exp) && claim.iat <= now && claim.exp > now && claim.exp > claim.iat
            && claim.exp - claim.iat <= 900 && claim.exp <= c.validUntil && now < c.validUntil);
          if (Object.hasOwn(claim, 'nbf')) need(date(claim.nbf) && claim.nbf >= claim.iat && claim.nbf <= now && claim.nbf < claim.exp);
          return Object.freeze({ issuedAt: claim.iat, expiresAt: claim.exp }); // Facts only, not human provenance or current permission.
        } catch { fail(); }
      },
    });
  } catch { fail(); }
}
