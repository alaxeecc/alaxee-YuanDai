/**
 * Local surface 'recall-local.2' ("recall what you said, whether it is still a basis, and how you meant it"), OUTSIDE
 * Memory API 0.1. The same knowledge.get / knowledge.search as the 0.1 recall, with 'version' in place of 'api_version'.
 * Each memory comes back as { memory: <the 0.1 record>, standing: 'basis' | 'negated', tone }: negated is still recalled
 * (not taboo, not hidden), only no longer a basis; a joke is still recalled, as a joke (tone 'joke' / 'maybe_joke'). Checked by turning the exchange back into 0.1 and running the UNCHANGED 0.1
 * validator, plus the standing and tone. Not a contract, schema or public API: a real interface needs its own contract version.
 */
import { decodeRawJson } from '../../contracts/memory-api/raw-json/decode.mjs';
import { manifest, validateRequest, validateExchange } from '../../contracts/memory-api/validate.mjs';

export const RECALL_MARKED_VERSION = 'recall-local.2';
export const RECALL_MARKED_OPERATIONS = Object.freeze(['knowledge.get', 'knowledge.search']);
const STANDING = Object.freeze(['basis', 'negated']);
/** How it was meant ('plain' unless marked; only your own words make it 'joke'/'earnest'; a partner sense stays 'maybe_joke'). */
const TONE = Object.freeze(['plain', 'joke', 'earnest', 'maybe_joke']);
export const RECALL_MARKED_LIMITS = Object.freeze({ request_bytes: manifest.transport.request_bytes_max });
function plain(value, required, optional = []) {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    && [Object.prototype, null].includes(Object.getPrototypeOf(value))
    && Reflect.ownKeys(value).every(k => typeof k === 'string' && (required.includes(k) || optional.includes(k))
      && Object.hasOwn(Object.getOwnPropertyDescriptor(value, k), 'value'))
    && required.every(k => Object.hasOwn(value, k));
}
const as01 = r => ({ api_version: '0.1', request_id: r.request_id, operation: r.operation, context: r.context, body: r.body });

export function failure(request, code) {
  return Object.freeze({ version: RECALL_MARKED_VERSION, request_id: request?.request_id ?? null,
    operation: request?.operation ?? null, status: 'error',
    error: Object.freeze({ code, retryable: code === 'UNAVAILABLE' }) });
}

/** Exactly a 0.1 knowledge.get / knowledge.search request (checked by the UNCHANGED 0.1 validator), relabelled. */
export function validateRecallMarkedRequest(r) {
  return plain(r, ['version', 'request_id', 'operation', 'context', 'body']) && r.version === RECALL_MARKED_VERSION
    && RECALL_MARKED_OPERATIONS.includes(r.operation) && validateRequest(as01(r)).valid;
}

/** Pre-authentication decoding: bounded strict JSON, then the local shape. Never reflects fields of a bad request. */
export function decodeRecallMarkedRequest(bytes) {
  if (!(bytes instanceof Uint8Array) || bytes.byteLength > RECALL_MARKED_LIMITS.request_bytes) return { valid: false, response: failure(null, 'INVALID_REQUEST') };
  const decoded = decodeRawJson(bytes);
  if (!decoded.valid) return { valid: false, response: failure(null, decoded.code === 'DECODE_UNAVAILABLE' ? 'UNAVAILABLE' : 'INVALID_REQUEST') };
  try {
    if (!validateRecallMarkedRequest(decoded.value)) return { valid: false, response: failure(null, 'INVALID_REQUEST') };
  } catch { return { valid: false, response: failure(null, 'UNAVAILABLE') }; }
  return { valid: true, request: decoded.value };
}

const entry = e => plain(e, ['memory', 'standing', 'tone']) && STANDING.includes(e.standing) && TONE.includes(e.tone);
/**
 * The reply must answer THIS request: with standing and tone set aside, it must be a valid 0.1 reply to the same 0.1
 * request (unchanged exchange check), and every memory must say, in known words, whether it is still a basis and how
 * it was meant.
 */
export function validateRecallMarkedExchange(request, reply) {
  if (!plain(reply, ['version', 'request_id', 'operation', 'status'], ['policy_version', 'data', 'error'])
    || reply.version !== RECALL_MARKED_VERSION) return false;
  const { version: _, ...rest } = reply;
  if (reply.status === 'ok') {
    const d = reply.data;
    if (request.operation === 'knowledge.get') {
      if (!plain(d, ['item']) || !entry(d.item)) return false;
      rest.data = { item: d.item.memory };
    } else {
      if (!plain(d, ['items', 'next_cursor']) || !Array.isArray(d.items) || !d.items.every(entry)) return false;
      rest.data = { items: d.items.map(e => e.memory), next_cursor: d.next_cursor };
    }
  }
  return validateExchange(as01(request), { api_version: '0.1', ...rest }).valid;
}
