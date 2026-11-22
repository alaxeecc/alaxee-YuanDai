/** Synthetic envelopes only. No JWT, provider API, or plaintext persistence. */
const encoder = new TextEncoder();
const decoder = new TextDecoder('utf-8', { fatal: true });
export const CASES = Object.freeze([
  'happy', 'race', 'exchange_loss', 'save_commit_loss', 'save_rollback_loss',
  'publish_commit_loss', 'response_loss', 'reserve_commit_loss',
]);
export function requireThat(ok, code = 'PROBE_INVALID') { if (!ok) throw new Error(code); }
export function b64(bytes) {
  return btoa(String.fromCharCode(...bytes)).replaceAll('+', '-').replaceAll('/', '_').replaceAll('=', '');
}
export function unb64(text) {
  requireThat(typeof text === 'string' && /^[A-Za-z0-9_-]+$/.test(text) && text.length <= 4096);
  const raw = atob(text.replaceAll('-', '+').replaceAll('_', '/') + '='.repeat((4 - text.length % 4) % 4));
  const bytes = Uint8Array.from(raw, c => c.charCodeAt(0));
  requireThat(b64(bytes) === text);
  return bytes;
}
export function randomBytes(n) { return crypto.getRandomValues(new Uint8Array(n)); }
function context(run, name, version) {
  requireThat(CASES.includes(name) && Number.isInteger(version) && version >= 0 && version <= 1);
  requireThat(/^[0-9a-f-]{36}$/.test(run));
  return encoder.encode(`pi1-synthetic-envelope/v1/${run}/${name}/${version}`);
}
export async function importKeys(config) {
  const raws = ['controlKey', 'lookupKey', 'encryptionKey'].map(k => unb64(config[k]));
  requireThat(raws.every(x => x.length === 32), 'PROBE_KEY_SIZE');
  requireThat(new Set(raws.map(b64)).size === 3, 'PROBE_KEY_SEPARATION');
  const [control, lookup] = await Promise.all(raws.slice(0, 2).map(raw =>
    crypto.subtle.importKey('raw', raw, { name: 'HMAC', hash: 'SHA-256' }, false, ['sign', 'verify'])));
  const encryption = await crypto.subtle.importKey('raw', raws[2], 'AES-GCM', false, ['encrypt', 'decrypt']);
  raws.forEach(raw => raw.fill(0));
  return Object.freeze({ control, lookup, encryption });
}
export async function mac(key, text) {
  return new Uint8Array(await crypto.subtle.sign('HMAC', key, encoder.encode(text)));
}
export function controlMessage(run, step) { return `pi1-synthetic-control/v1/${run}/${step}`; }
export async function verifyControl(keys, run, step, signature) {
  try { return await crypto.subtle.verify('HMAC', keys.control, unb64(signature), encoder.encode(controlMessage(run, step))); }
  catch { return false; }
}
// Deterministic keyed fixtures allow a fresh isolate to present the ORIGINAL handle.
// This is NOT a production session issuer, nor a recovery path for unpublished handles.
export async function fixtureHandle(keys, run, name, version) {
  context(run, name, version);
  return b64(await mac(keys.lookup, `pi1-synthetic-handle/v1/${run}/${name}/${version}`));
}
export async function lookupHash(keys, handle) {
  requireThat(typeof handle === 'string' && /^[A-Za-z0-9_-]{43}$/.test(handle), 'PROBE_HANDLE');
  return mac(keys.lookup, `pi1-synthetic-lookup/v1/${handle}`);
}
export function material(name, version) {
  requireThat(CASES.includes(name) && [0, 1].includes(version));
  return Object.freeze({ kind: 'pi1-synthetic-only', case: name, version,
    material: `NOT-A-PROVIDER-CREDENTIAL:${b64(randomBytes(32))}` });
}
function validMaterial(value, name, version) {
  return value && Object.keys(value).sort().join(',') === 'case,kind,material,version' &&
    value.kind === 'pi1-synthetic-only' && value.case === name && value.version === version &&
    typeof value.material === 'string' && /^NOT-A-PROVIDER-CREDENTIAL:[A-Za-z0-9_-]{43}$/.test(value.material);
}
export async function seal(keys, run, name, version, value) {
  requireThat(validMaterial(value, name, version), 'PROBE_NOT_SYNTHETIC');
  const iv = randomBytes(12);
  const encrypted = new Uint8Array(await crypto.subtle.encrypt({ name: 'AES-GCM', iv,
    additionalData: context(run, name, version), tagLength: 128 }, keys.encryption, encoder.encode(JSON.stringify(value))));
  const result = new Uint8Array(1 + iv.length + encrypted.length);
  result[0] = 1; result.set(iv, 1); result.set(encrypted, 13);
  return result;
}
export async function open(keys, run, name, version, bytes) {
  requireThat(bytes instanceof Uint8Array && bytes.length >= 64 && bytes.length <= 1024 && bytes[0] === 1, 'PROBE_ENVELOPE');
  const clear = new Uint8Array(await crypto.subtle.decrypt({ name: 'AES-GCM', iv: bytes.slice(1, 13),
    additionalData: context(run, name, version), tagLength: 128 }, keys.encryption, bytes.slice(13)));
  try {
    const value = JSON.parse(decoder.decode(clear));
    requireThat(validMaterial(value, name, version), 'PROBE_NOT_SYNTHETIC');
    return value;
  } finally { clear.fill(0); }
}
export async function encryptionChecks(keys, run) {
  const value = material('happy', 0), bytes = await seal(keys, run, 'happy', 0, value);
  requireThat((await open(keys, run, 'happy', 0, bytes)).material === value.material);
  async function rejected(action) { try { await action(); return false; } catch { return true; } }
  const changed = bytes.slice(); changed[changed.length - 1] ^= 1;
  const wrong = await crypto.subtle.importKey('raw', randomBytes(32), 'AES-GCM', false, ['decrypt']);
  const checks = {
    round_trip: true,
    tamper_rejected: await rejected(() => open(keys, run, 'happy', 0, changed)),
    case_aad_rejected: await rejected(() => open(keys, run, 'race', 0, bytes)),
    version_aad_rejected: await rejected(() => open(keys, run, 'happy', 1, bytes)),
    run_aad_rejected: await rejected(() => open(keys, crypto.randomUUID(), 'happy', 0, bytes)),
    wrong_key_rejected: await rejected(() => open({ ...keys, encryption: wrong }, run, 'happy', 0, bytes)),
    key_material_not_sent_to_sql: true, // Code/parameter boundary, not a DB-compromise proof.
  };
  requireThat(Object.values(checks).every(Boolean), 'PROBE_ENCRYPTION_CHECK');
  return checks;
}
