/** PI-1.13: raw API 0.1 mutation -> protected request/key fingerprints. No authority or ledger. */
import assert from 'node:assert/strict';
import { KeyObject, createHash, createHmac } from 'node:crypto';
import { decodeMemoryRequest } from '../raw-json/request.mjs';
import { manifest } from '../validate.mjs';

export const FINGERPRINT_CONTRACT = 'alaxee.idempotency-fingerprint:0.1';
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const hex256 = /^[0-9a-f]{64}$/;
const reject = code => Object.freeze({ valid: false, code, authorization_granted: false });
function dataObject(value, names) {
  if (!value || Object.getPrototypeOf(value) !== Object.prototype) return null;
  const descriptors = Object.getOwnPropertyDescriptors(value), keys = Reflect.ownKeys(descriptors);
  if (keys.length !== names.length || keys.some(k => !names.includes(k))) return null;
  if (names.some(k => !descriptors[k]?.enumerable || !Object.hasOwn(descriptors[k], 'value'))) return null;
  return Object.fromEntries(names.map(k => [k, descriptors[k].value]));
}
function canonicalDigest(value) {
  const hash = createHash('sha256');
  function write(v) {
    if (v === null || typeof v !== 'object') { hash.update(JSON.stringify(v), 'utf8'); return; }
    if (Array.isArray(v)) {
      hash.update('[');
      for (let i = 0; i < v.length; i++) { if (i) hash.update(','); write(v[i]); }
      hash.update(']'); return;
    }
    hash.update('{');
    // RFC 8785 uses raw UTF-16 code-unit order, not locale, code-point or numeric-key enumeration order.
    const keys = Object.keys(v).sort();
    for (let i = 0; i < keys.length; i++) {
      if (i) hash.update(',');
      hash.update(JSON.stringify(keys[i]), 'utf8'); hash.update(':'); write(v[keys[i]]);
    }
    hash.update('}');
  }
  write(value); return hash.digest('hex');
}

/** Config and identity are trusted host inputs, NOT authenticated by this module. */
export function createWriteFingerprinter(config) {
  const selected = dataObject(config, ['key_version', 'hmac_key']);
  assert(selected && typeof selected.key_version === 'string' && /^[a-z0-9][a-z0-9._-]{0,31}$/.test(selected.key_version), 'TRUSTED_FINGERPRINT_CONFIG_REQUIRED');
  const { key_version, hmac_key } = selected;
  assert(hmac_key instanceof KeyObject && hmac_key.type === 'secret' && hmac_key.symmetricKeySize === 32, 'HMAC_SHA256_SECRET_KEY_OBJECT_REQUIRED');
  // Node KeyObject holds immutable material; capture it, never export it or read keys from requests/environment.
  return Object.freeze({
    fingerprint(bytes, trustedIdentity) {
      try {
        const decoded = decodeMemoryRequest(bytes);
        if (!decoded.valid) return reject(['UNSUPPORTED_VERSION', 'UNAVAILABLE'].includes(decoded.response.error.code) ? decoded.response.error.code : 'INVALID_REQUEST');
        const request = decoded.request;
        if (!manifest.operations[request.operation].mutation) return reject('NOT_MUTATING_OPERATION');
        const identity = dataObject(trustedIdentity, ['owner_id', 'actor_id']);
        if (!identity || !['owner_id', 'actor_id'].every(k => typeof identity[k] === 'string' && uuid.test(identity[k]))) return reject('IDENTITY_CONTEXT_INVALID');
        // Exact API 0.1 projection. Correlation ID and raw idempotency key are deliberately excluded.
        const request_digest = canonicalDigest({ api_version: request.api_version, operation: request.operation,
          context: request.context, body: request.body });
        const key_digest = createHmac('sha256', hmac_key).update(request.idempotency_key, 'utf8').digest('hex');
        if (!hex256.test(request_digest) || !hex256.test(key_digest)) return reject('INTEGRITY_ERROR');
        return Object.freeze({ valid: true, authorization_granted: false, fingerprint: Object.freeze({
          fingerprint_contract: FINGERPRINT_CONTRACT, api_version: request.api_version,
          owner_id: identity.owner_id, actor_id: identity.actor_id, operation: request.operation,
          key_version, key_digest, request_digest,
        }) });
      } catch { return reject('UNAVAILABLE'); } // No arbitrary exception text, raw body, key or correlation fields.
    },
  });
}
