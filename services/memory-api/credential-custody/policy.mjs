/** Internal candidate policy. No discovery, environment access, login, or authorization verdict. */
import { importJWK } from 'jose/key/import';
import { compactVerify } from 'jose/jws/compact/verify';
import { decodeRawJson } from '../../../contracts/memory-api/raw-json/decode.mjs';

export const PROFILE = 'supabase-auth-managed-read.v1-candidate';
export const SINGLETON = 'managed-gateway-credentials.v1';
export const UNAVAILABLE = 'GATEWAY_CREDENTIALS_UNAVAILABLE';
export const MAX_VERSION = 9007199254740990;
export const REFRESH_MARGIN_SECONDS = 30;
export const TOKEN_MAX = 8192;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const ID = /^[A-Za-z0-9_-]{1,128}$/;
const encoder = new TextEncoder();
export const requireValue = condition => { if (!condition) throw new Error(UNAVAILABLE); };
const object = v => v !== null && typeof v === 'object' && !Array.isArray(v);
const exact = (v, required, optional = []) => object(v) && required.every(k => Object.hasOwn(v, k))
  && Object.keys(v).every(k => required.includes(k) || optional.includes(k));
const date = n => Number.isSafeInteger(n) && n > 0 && n <= 253402300799;
export const opaqueRefresh = s => typeof s === 'string' && /^[\x21-\x7e]{1,2048}$/.test(s);
export function from64(s) {
  requireValue(typeof s === 'string' && s.length > 0 && /^[A-Za-z0-9_-]+$/.test(s));
  const bytes = Uint8Array.from(atob(s.replaceAll('-', '+').replaceAll('_', '/')), c => c.charCodeAt(0));
  requireValue(to64(bytes) === s); return bytes;
}
export function to64(bytes) { return btoa(String.fromCharCode(...bytes)).replaceAll('+', '-').replaceAll('/', '_').replace(/=+$/, ''); }
export function jsonBytes(bytes) { const decoded = decodeRawJson(bytes); requireValue(decoded.valid); return decoded.value; }

export function parseConfiguration(raw) {
  if (raw === undefined) return null;
  requireValue(typeof raw === 'string' && raw.length <= 16384);
  const c = jsonBytes(encoder.encode(raw));
  requireValue(object(c));
  if (c.enabled !== true) return null; // No wrapping-key access is needed by the default-closed path.
  requireValue(exact(c, ['enabled','origin','apiKey','subject','sessionId','generation','credentialEpoch','validUntil','publicJWKS','wrapKeyId'], ['timeoutMs']));
  const url = new URL(c.origin);
  requireValue(url.protocol === 'https:' && url.origin === c.origin && !url.username && !url.password && !url.port
    && url.pathname === '/' && !url.search && !url.hash && c.origin.length <= 240);
  requireValue(typeof c.apiKey === 'string' && /^sb_publishable_[A-Za-z0-9_-]{1,200}$/.test(c.apiKey));
  for (const k of ['subject','sessionId','generation']) requireValue(typeof c[k] === 'string' && UUID.test(c[k]));
  requireValue(Number.isSafeInteger(c.credentialEpoch) && c.credentialEpoch >= 1 && c.credentialEpoch <= MAX_VERSION);
  requireValue(date(c.validUntil) && typeof c.wrapKeyId === 'string' && ID.test(c.wrapKeyId));
  requireValue(c.timeoutMs === undefined || (Number.isInteger(c.timeoutMs) && c.timeoutMs >= 10 && c.timeoutMs <= 10000));
  requireValue(exact(c.publicJWKS, ['keys']) && Array.isArray(c.publicJWKS.keys) && c.publicJWKS.keys.length >= 1 && c.publicJWKS.keys.length <= 4);
  const kids = new Set();
  for (const key of c.publicJWKS.keys) {
    requireValue(exact(key, ['kty','crv','x','y','kid'], ['alg','use','ext','key_ops']));
    requireValue(key.kty === 'EC' && key.crv === 'P-256' && (key.alg === undefined || key.alg === 'ES256')
      && (key.use === undefined || key.use === 'sig') && (key.ext === undefined || typeof key.ext === 'boolean')
      && (key.key_ops === undefined || (Array.isArray(key.key_ops) && key.key_ops.length === 1 && key.key_ops[0] === 'verify')));
    requireValue(typeof key.kid === 'string' && ID.test(key.kid) && !kids.has(key.kid)); kids.add(key.kid);
    for (const name of ['x','y']) requireValue(typeof key[name] === 'string' && key[name].length === 43 && from64(key[name]).length === 32);
  }
  return c; // The reused decoder already returns frozen JSON data, with no getters or duplicate keys.
}

export async function completeProfile(c, wrappingKey, objectId) {
  requireValue(c !== null && typeof wrappingKey === 'string' && wrappingKey.length === 43);
  const raw = from64(wrappingKey); requireValue(raw.length === 32 && raw.some(b => b !== 0));
  let key;
  try { key = await crypto.subtle.importKey('raw', raw, 'AES-GCM', false, ['encrypt','decrypt']); }
  finally { raw.fill(0); }
  const keys = new Map();
  for (const item of c.publicJWKS.keys) {
    const k = await importJWK(item, 'ES256');
    requireValue(k.type === 'public' && k.algorithm.name === 'ECDSA' && k.algorithm.namedCurve === 'P-256'
      && k.usages.length === 1 && k.usages[0] === 'verify'); keys.set(item.kid, k);
  }
  const identity = [PROFILE, SINGLETON, objectId, c.origin, c.apiKey, c.subject, c.sessionId, c.generation,
    c.credentialEpoch, c.validUntil, c.wrapKeyId, c.publicJWKS];
  const binding = to64(new Uint8Array(await crypto.subtle.digest('SHA-256', encoder.encode(JSON.stringify(identity)))));
  return Object.freeze({ ...c, issuer: c.origin + '/auth/v1', binding, key, keys, timeoutMs: c.timeoutMs ?? 10000 });
}

/** Verifies signatures and the exact gateway tuple, NOT the database's current registration or native session. */
export async function verifyAccess(token, p, historical = false) {
  requireValue(typeof token === 'string' && token.length <= TOKEN_MAX);
  const parts = token.split('.');
  requireValue(parts.length === 3 && parts[0].length <= 1024 && parts[2].length === 86);
  const decoded = parts.map(from64), header = jsonBytes(decoded[0]);
  requireValue(exact(header, ['alg','kid','typ']) && header.alg === 'ES256' && header.typ === 'JWT' && p.keys.has(header.kid));
  const verified = await compactVerify(token, p.keys.get(header.kid), { algorithms: ['ES256'] });
  const c = jsonBytes(verified.payload), now = Math.floor(Date.now() / 1000);
  requireValue(object(c) && c.iss === p.issuer && c.sub === p.subject && c.session_id === p.sessionId
    && (c.aud === 'authenticated' || (Array.isArray(c.aud) && c.aud.length === 1 && c.aud[0] === 'authenticated'))
    && c.role === 'pi1_memory_rpc_gateway_v1' && c.is_anonymous === false && ['aal1','aal2'].includes(c.aal));
  // This transport has no OAuth client authentication, including when inspecting a historical stored set.
  requireValue(!Object.hasOwn(c, 'client_id'));
  requireValue(exact(c.pi1_gateway, ['profile','generation','credential_epoch']) && c.pi1_gateway.profile === PROFILE
    && c.pi1_gateway.generation === p.generation && c.pi1_gateway.credential_epoch === p.credentialEpoch);
  requireValue(date(c.iat) && date(c.exp) && c.iat <= now && c.exp > c.iat && c.exp - c.iat <= 300 && c.exp <= p.validUntil);
  if (Object.hasOwn(c, 'nbf')) requireValue(date(c.nbf) && c.nbf >= c.iat && c.nbf <= now && c.nbf < c.exp);
  requireValue(historical || c.exp > now);
  return Object.freeze({ expiresAt: c.exp, issuedAt: c.iat });
}

const aad = (p, version, expiresAt) => encoder.encode(JSON.stringify(['custody-envelope.v1', p.binding, version, expiresAt]));
export async function seal(p, credentials, version, expiresAt) {
  requireValue(Number.isSafeInteger(version) && version >= 1 && version <= MAX_VERSION && date(expiresAt));
  requireValue(exact(credentials, ['accessToken','refreshToken']) && typeof credentials.accessToken === 'string'
    && credentials.accessToken.length <= TOKEN_MAX && opaqueRefresh(credentials.refreshToken));
  const nonce = crypto.getRandomValues(new Uint8Array(12)), plain = encoder.encode(JSON.stringify(credentials));
  try {
    const data = await crypto.subtle.encrypt({ name:'AES-GCM', iv:nonce, additionalData:aad(p, version, expiresAt) }, p.key, plain);
    return Object.freeze({ nonce:to64(nonce), envelope:to64(new Uint8Array(data)) });
  } finally { plain.fill(0); }
}
export async function unseal(p, row) {
  requireValue(typeof row.nonce === 'string' && row.nonce.length === 16 && typeof row.envelope === 'string' && row.envelope.length <= 20000);
  const nonce = from64(row.nonce); requireValue(nonce.length === 12);
  const plain = new Uint8Array(await crypto.subtle.decrypt({ name:'AES-GCM', iv:nonce,
    additionalData:aad(p, row.version, row.expires_at) }, p.key, from64(row.envelope)));
  try {
    const c = jsonBytes(plain);
    requireValue(exact(c, ['accessToken','refreshToken']) && typeof c.accessToken === 'string'
      && c.accessToken.length <= TOKEN_MAX && opaqueRefresh(c.refreshToken));
    return c;
  } finally { plain.fill(0); }
}
