/**
 * Local surface 'feedback-local.0' ("taking your joke"), OUTSIDE Memory API 0.1. Strict request decoding and exchange
 * validation for the feedback backend. Not a contract, schema or public API.
 * One trusted list of what you said back to what the partner did (moment-local), newest first, each saying whether it
 * counts as feedback to act on or why not: "我又胖了，都怪你提醒我吃饭" said as a joke never counts. A read: nothing is
 * stored, changed or hidden; no score, mood or frequency field.
 */
import { decodeRawJson } from '../../contracts/memory-api/raw-json/decode.mjs';
import { validateRequest } from '../../contracts/memory-api/validate.mjs';

export const FEEDBACK_VERSION = 'feedback-local.0';
export const FEEDBACK_OPERATIONS = Object.freeze(['feedback.list']);
export const FEEDBACK_KINDS = Object.freeze(['question', 'suggestion', 'joke', 'gift', 'reminder', 'comfort', 'other']);
/** negated: you said that reply no longer holds. joke: you said it was a joke. maybe_joke: the partner sensed it might be one. */
export const FEEDBACK_WHY_NOT = Object.freeze(['negated', 'joke', 'maybe_joke']);
export const FEEDBACK_ERRORS = Object.freeze(['INVALID_REQUEST', 'UNAUTHENTICATED', 'FORBIDDEN', 'NOT_FOUND',
  'VERSION_CONFLICT', 'UNAVAILABLE', 'INTEGRITY_ERROR']);
export const FEEDBACK_LIMITS = Object.freeze({ request_bytes: 16384, page_max: 50 });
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
const cursor = v => v === null || (plain(v, ['noted_at', 'moment_id', 'record_id']) && utc(v.noted_at) && uuid(v.moment_id) && uuid(v.record_id));
/** Newest first: a comes strictly before b (noted later; then larger moment id; then larger words id). */
const before = (a, b) => a.noted_at > b.noted_at || (a.noted_at === b.noted_at
  && (a.moment_id > b.moment_id || (a.moment_id === b.moment_id && a.record_id > b.record_id)));

export function failure(request, code) {
  return Object.freeze({ version: FEEDBACK_VERSION, request_id: request?.request_id ?? null,
    operation: request?.operation ?? null, status: 'error', error: Object.freeze({ code, retryable: code === 'UNAVAILABLE' }) });
}

export function validateFeedbackRequest(r) {
  if (!plain(r, ['version', 'request_id', 'operation', 'context', 'body']) || r.version !== FEEDBACK_VERSION
    || !uuid(r.request_id) || !FEEDBACK_OPERATIONS.includes(r.operation)) return false;
  // The context is checked by the UNCHANGED 0.1 validator, so both surfaces accept exactly the same contexts.
  if (!validateRequest({ api_version: '0.1', request_id: r.request_id, operation: 'knowledge.get', context: r.context,
    body: { record_id: r.request_id } }).valid) return false;
  const b = r.body;
  return plain(b, ['kind', 'limit', 'after']) && (b.kind === null || FEEDBACK_KINDS.includes(b.kind)) && Number.isSafeInteger(b.limit) && b.limit >= 1 && b.limit <= FEEDBACK_LIMITS.page_max
    && cursor(b.after);
}

/** Pre-authentication decoding: bounded strict JSON, then the local shape. Never reflects fields of a bad request. */
export function decodeFeedbackRequest(bytes) {
  if (!(bytes instanceof Uint8Array) || bytes.byteLength > FEEDBACK_LIMITS.request_bytes) return { valid: false, response: failure(null, 'INVALID_REQUEST') };
  const decoded = decodeRawJson(bytes);
  if (!decoded.valid) return { valid: false, response: failure(null, decoded.code === 'DECODE_UNAVAILABLE' ? 'UNAVAILABLE' : 'INVALID_REQUEST') };
  try {
    if (!validateFeedbackRequest(decoded.value)) return { valid: false, response: failure(null, 'INVALID_REQUEST') };
  } catch { return { valid: false, response: failure(null, 'UNAVAILABLE') }; }
  return { valid: true, request: decoded.value };
}

/** Why a reply does not count, from what the entry itself says: negated first, then a joke, then a doubt; else it counts. */
export function whyNotCounts(standing, tone) {
  if (standing === 'negated') return 'negated';
  return tone === 'joke' || tone === 'maybe_joke' ? tone : null;
}

const entry = (p, kind) => plain(p, ['moment_id', 'kind', 'text', 'recorded_at', 'record_id', 'noted_at', 'standing', 'tone', 'counts', 'why_not'])
  && uuid(p.moment_id) && FEEDBACK_KINDS.includes(p.kind) && (kind === null || p.kind === kind)
  && typeof p.text === 'string' && p.text.length >= 1 && p.text.length <= 300
  && utc(p.recorded_at) && uuid(p.record_id) && utc(p.noted_at) && p.recorded_at <= p.noted_at
  && STANDING.includes(p.standing) && TONES.includes(p.tone) && typeof p.counts === 'boolean'
  && (p.why_not === null || FEEDBACK_WHY_NOT.includes(p.why_not))
  && p.why_not === whyNotCounts(p.standing, p.tone) && p.counts === (p.why_not === null);

/** The reply must answer THIS request, in this local shape, and say nothing more. */
export function validateFeedbackExchange(request, reply) {
  if (!plain(reply, ['version', 'request_id', 'operation', 'status'], ['data', 'error']) || reply.version !== FEEDBACK_VERSION) return false;
  if (reply.status === 'error') {
    return plain(reply, ['version', 'request_id', 'operation', 'status', 'error']) && plain(reply.error, ['code', 'retryable'])
      && FEEDBACK_ERRORS.includes(reply.error.code) && reply.error.retryable === (reply.error.code === 'UNAVAILABLE')
      && ((reply.request_id === request.request_id && reply.operation === request.operation)
        || (reply.request_id === null && reply.operation === null && reply.error.code === 'INVALID_REQUEST'));
  }
  if (reply.status !== 'ok' || !plain(reply, ['version', 'request_id', 'operation', 'status', 'data'])
    || reply.request_id !== request.request_id || reply.operation !== request.operation) return false;
  const d = reply.data, b = request.body, ps = d?.replies;
  if (!plain(d, ['replies', 'next']) || !Array.isArray(ps) || ps.length > b.limit
    || Reflect.ownKeys(ps).length !== ps.length + 1 || !ps.every(p => entry(p, b.kind)) || !cursor(d.next)) return false;
  // Newest first, each once, all after where the previous page ended.
  if (!ps.every((p, i) => (i === 0 ? (b.after === null || before(b.after, p)) : before(ps[i - 1], p)))) return false;
  // "More" only on a full page, and it points exactly at the last entry.
  return d.next === null || (ps.length === b.limit && d.next.noted_at === ps.at(-1).noted_at
    && d.next.moment_id === ps.at(-1).moment_id && d.next.record_id === ps.at(-1).record_id);
}
