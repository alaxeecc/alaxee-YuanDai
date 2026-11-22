/**
 * Local surface 'prefer-local.1' ("what you told me you like, kept quietly"), OUTSIDE Memory API 0.1. Strict request
 * decoding and exchange validation for the prefer backend. Not a contract, schema or public API.
 * One trusted list of the preferences YOU stated, newest first, each saying whether it is settled (act on it, no need to
 * ask, no need to mention it) or why not. A read: nothing is stored, changed or hidden; no "confirm" or "remind" field.
 * prefer-local.1 ("喜好变了，自然地问一句"): a preference with a question about it still waiting for you is not settled
 * ('asking', the question told with it), and your latest answer about it is told with it; neither ever negates it.
 */
import { decodeRawJson } from '../../contracts/memory-api/raw-json/decode.mjs';
import { validateRequest } from '../../contracts/memory-api/validate.mjs';

export const PREFER_VERSION = 'prefer-local.1';
export const PREFER_OPERATIONS = Object.freeze(['prefer.list']);
/**
 * negated: you said it no longer holds. joke: you said it was a joke. maybe_joke: the partner sensed it might be one.
 * asking: it asked you whether this changed ("最近口味变清淡了？") and you have not answered yet.
 */
export const PREFER_WHY_NOT = Object.freeze(['negated', 'joke', 'maybe_joke', 'asking']);
export const PREFER_ERRORS = Object.freeze(['INVALID_REQUEST', 'UNAUTHENTICATED', 'FORBIDDEN', 'NOT_FOUND',
  'VERSION_CONFLICT', 'UNAVAILABLE', 'INTEGRITY_ERROR']);
export const PREFER_LIMITS = Object.freeze({ request_bytes: 16384, page_max: 50 });
const STANDING = Object.freeze(['basis', 'negated']);
const TONES = Object.freeze(['plain', 'joke', 'earnest', 'maybe_joke']);
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const UTC = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$/;
const uuid = v => typeof v === 'string' && UUID.test(v);
const utc = v => typeof v === 'string' && UTC.test(v) && !Number.isNaN(Date.parse(v)) && new Date(v).toISOString() === v;
const version = v => Number.isSafeInteger(v) && v >= 1 && v <= 999999999;
function plain(value, required, optional = []) {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    && [Object.prototype, null].includes(Object.getPrototypeOf(value))
    && Reflect.ownKeys(value).every(k => typeof k === 'string' && (required.includes(k) || optional.includes(k))
      && Object.hasOwn(Object.getOwnPropertyDescriptor(value, k), 'value'))
    && required.every(k => Object.hasOwn(value, k));
}
const cursor = v => v === null || (plain(v, ['updated_at', 'record_id']) && utc(v.updated_at) && uuid(v.record_id));
/** Newest first: a comes strictly before b (later change, or the same millisecond and a larger id). */
const before = (a, b) => a.updated_at > b.updated_at || (a.updated_at === b.updated_at && a.record_id > b.record_id);

export function failure(request, code) {
  return Object.freeze({ version: PREFER_VERSION, request_id: request?.request_id ?? null,
    operation: request?.operation ?? null, status: 'error', error: Object.freeze({ code, retryable: code === 'UNAVAILABLE' }) });
}

export function validatePreferRequest(r) {
  if (!plain(r, ['version', 'request_id', 'operation', 'context', 'body']) || r.version !== PREFER_VERSION
    || !uuid(r.request_id) || !PREFER_OPERATIONS.includes(r.operation)) return false;
  // The context is checked by the UNCHANGED 0.1 validator, so both surfaces accept exactly the same contexts.
  if (!validateRequest({ api_version: '0.1', request_id: r.request_id, operation: 'knowledge.get', context: r.context,
    body: { record_id: r.request_id } }).valid) return false;
  const b = r.body;
  return plain(b, ['limit', 'after']) && Number.isSafeInteger(b.limit) && b.limit >= 1 && b.limit <= PREFER_LIMITS.page_max
    && cursor(b.after);
}

/** Pre-authentication decoding: bounded strict JSON, then the local shape. Never reflects fields of a bad request. */
export function decodePreferRequest(bytes) {
  if (!(bytes instanceof Uint8Array) || bytes.byteLength > PREFER_LIMITS.request_bytes) return { valid: false, response: failure(null, 'INVALID_REQUEST') };
  const decoded = decodeRawJson(bytes);
  if (!decoded.valid) return { valid: false, response: failure(null, decoded.code === 'DECODE_UNAVAILABLE' ? 'UNAVAILABLE' : 'INVALID_REQUEST') };
  try {
    if (!validatePreferRequest(decoded.value)) return { valid: false, response: failure(null, 'INVALID_REQUEST') };
  } catch { return { valid: false, response: failure(null, 'UNAVAILABLE') }; }
  return { valid: true, request: decoded.value };
}

/** Why it is not settled, from what the entry itself says: negated, then a joke, then a doubt, then a question still waiting. */
export function whyNotSettled(standing, tone, asking = null) {
  if (standing === 'negated') return 'negated';
  if (tone === 'joke' || tone === 'maybe_joke') return tone;
  return asking === null ? null : 'asking';
}

/** The question still waiting for you about this preference (never about itself alone), or null. */
const asking = (p, a) => a === null || (plain(a, ['tension_id', 'other_record_id', 'raised_at']) && uuid(a.tension_id)
  && uuid(a.other_record_id) && a.other_record_id !== p.record_id && utc(a.raised_at));
/** Your latest answer to such a question: your own words, neither of the two memories asked about. */
const answered = (p, a) => a === null || (plain(a, ['tension_id', 'other_record_id', 'answer_record_id']) && uuid(a.tension_id)
  && uuid(a.other_record_id) && uuid(a.answer_record_id) && a.other_record_id !== p.record_id
  && ![p.record_id, a.other_record_id].includes(a.answer_record_id)
  && (p.asking === null || p.asking.tension_id !== a.tension_id)); // One question is either waiting or answered.

const entry = p => plain(p, ['record_id', 'version', 'said_at', 'updated_at', 'standing', 'tone', 'settled', 'why_not', 'asking', 'answered'])
  && uuid(p.record_id) && version(p.version) && utc(p.said_at) && utc(p.updated_at) && p.said_at <= p.updated_at
  && STANDING.includes(p.standing) && TONES.includes(p.tone) && typeof p.settled === 'boolean'
  && (p.why_not === null || PREFER_WHY_NOT.includes(p.why_not)) && asking(p, p.asking) && answered(p, p.answered)
  && p.why_not === whyNotSettled(p.standing, p.tone, p.asking) && p.settled === (p.why_not === null);

/** The reply must answer THIS request, in this local shape, and say nothing more. */
export function validatePreferExchange(request, reply) {
  if (!plain(reply, ['version', 'request_id', 'operation', 'status'], ['data', 'error']) || reply.version !== PREFER_VERSION) return false;
  if (reply.status === 'error') {
    return plain(reply, ['version', 'request_id', 'operation', 'status', 'error']) && plain(reply.error, ['code', 'retryable'])
      && PREFER_ERRORS.includes(reply.error.code) && reply.error.retryable === (reply.error.code === 'UNAVAILABLE')
      && ((reply.request_id === request.request_id && reply.operation === request.operation)
        || (reply.request_id === null && reply.operation === null && reply.error.code === 'INVALID_REQUEST'));
  }
  if (reply.status !== 'ok' || !plain(reply, ['version', 'request_id', 'operation', 'status', 'data'])
    || reply.request_id !== request.request_id || reply.operation !== request.operation) return false;
  const d = reply.data, b = request.body, ps = d?.preferences;
  if (!plain(d, ['preferences', 'next']) || !Array.isArray(ps) || ps.length > b.limit
    || Reflect.ownKeys(ps).length !== ps.length + 1 || !ps.every(entry) || !cursor(d.next)) return false;
  // Newest first, each once, all after where the previous page ended.
  if (!ps.every((p, i) => (i === 0 ? (b.after === null || before(b.after, p)) : before(ps[i - 1], p)))) return false;
  // "More" only on a full page, and it points exactly at the last entry.
  return d.next === null || (ps.length === b.limit && d.next.updated_at === ps.at(-1).updated_at && d.next.record_id === ps.at(-1).record_id);
}
