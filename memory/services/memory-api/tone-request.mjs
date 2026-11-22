/**
 * Local surface 'tone-local.0' ("how you said it"), OUTSIDE Memory API 0.1. Strict request decoding and exchange
 * validation for the tone backend. Not a contract, schema or public API.
 * A joke is remembered as a joke ("那次你开玩笑说……"), a doubt as a doubt ("可能是玩笑"); neither is a negation and nothing
 * is hidden or deleted. Only your own words settle "joke" or "I meant it"; the partner may only sense "maybe a joke".
 */
import { decodeRawJson } from '../../contracts/memory-api/raw-json/decode.mjs';
import { validateRequest } from '../../contracts/memory-api/validate.mjs';

export const TONE_VERSION = 'tone-local.0';
export const TONE_OPERATIONS = Object.freeze(['tone.mark', 'tone.of']);
/** joke / earnest: your own words said so. maybe_joke: the partner sensed it, no words; it stays a doubt. */
export const TONE_MARKS = Object.freeze(['joke', 'earnest', 'maybe_joke']);
/** How it was meant, now: plain when nothing applies. */
export const TONES = Object.freeze(['plain', ...TONE_MARKS]);
export const TONE_ERRORS = Object.freeze(['INVALID_REQUEST', 'UNAUTHENTICATED', 'FORBIDDEN', 'NOT_FOUND',
  'VERSION_CONFLICT', 'UNAVAILABLE', 'INTEGRITY_ERROR']);
export const TONE_LIMITS = Object.freeze({ request_bytes: 16384, of_max: 20, per_memory_max: 20 });
const STANDING = Object.freeze(['basis', 'negated']);
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const UTC = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$/;
const uuid = v => typeof v === 'string' && UUID.test(v);
const utc = v => typeof v === 'string' && UTC.test(v) && !Number.isNaN(Date.parse(v));
const version = v => Number.isSafeInteger(v) && v >= 1 && v <= 999999999;
const nullable = (v, check) => v === null || check(v);
function plain(value, required, optional = []) {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    && [Object.prototype, null].includes(Object.getPrototypeOf(value))
    && Reflect.ownKeys(value).every(k => typeof k === 'string' && (required.includes(k) || optional.includes(k))
      && Object.hasOwn(Object.getOwnPropertyDescriptor(value, k), 'value'))
    && required.every(k => Object.hasOwn(value, k));
}
const list = (v, max, each) => Array.isArray(v) && v.length <= max && Reflect.ownKeys(v).length === v.length + 1 && v.every(each);

export function failure(request, code) {
  return Object.freeze({ version: TONE_VERSION, request_id: request?.request_id ?? null,
    operation: request?.operation ?? null, status: 'error', error: Object.freeze({ code, retryable: code === 'UNAVAILABLE' }) });
}

export function validateToneRequest(r) {
  if (!plain(r, ['version', 'request_id', 'operation', 'context', 'body']) || r.version !== TONE_VERSION
    || !uuid(r.request_id) || !TONE_OPERATIONS.includes(r.operation)) return false;
  // The context is checked by the UNCHANGED 0.1 validator, so both surfaces accept exactly the same contexts.
  if (!validateRequest({ api_version: '0.1', request_id: r.request_id, operation: 'knowledge.get', context: r.context,
    body: { record_id: r.request_id } }).valid) return false;
  const b = r.body;
  if (r.operation === 'tone.mark') {
    return plain(b, ['tone_id', 'about_record_id', 'version', 'tone', 'said_record_id']) && uuid(b.tone_id)
      && uuid(b.about_record_id) && version(b.version) && TONE_MARKS.includes(b.tone)
      // Your words settle it; the partner only ever senses a doubt, without words.
      && (b.tone === 'maybe_joke' ? b.said_record_id === null : uuid(b.said_record_id));
  }
  return plain(b, ['record_ids']) && list(b.record_ids, TONE_LIMITS.of_max, uuid) && b.record_ids.length >= 1
    && new Set(b.record_ids).size === b.record_ids.length;
}

/** Pre-authentication decoding: bounded strict JSON, then the local shape. Never reflects fields of a bad request. */
export function decodeToneRequest(bytes) {
  if (!(bytes instanceof Uint8Array) || bytes.byteLength > TONE_LIMITS.request_bytes) return { valid: false, response: failure(null, 'INVALID_REQUEST') };
  const decoded = decodeRawJson(bytes);
  if (!decoded.valid) return { valid: false, response: failure(null, decoded.code === 'DECODE_UNAVAILABLE' ? 'UNAVAILABLE' : 'INVALID_REQUEST') };
  try {
    if (!validateToneRequest(decoded.value)) return { valid: false, response: failure(null, 'INVALID_REQUEST') };
  } catch { return { valid: false, response: failure(null, 'UNAVAILABLE') }; }
  return { valid: true, request: decoded.value };
}

const markDoc = m => plain(m, ['tone_id', 'about_record_id', 'about_version', 'tone', 'by', 'said_record_id', 'applies', 'made_at'])
  && uuid(m.tone_id) && uuid(m.about_record_id) && version(m.about_version) && TONE_MARKS.includes(m.tone)
  && (m.by === 'partner' ? m.tone === 'maybe_joke' && m.said_record_id === null : m.by === 'you' && m.tone !== 'maybe_joke')
  && nullable(m.said_record_id, uuid) && typeof m.applies === 'boolean' && utc(m.made_at);
const after = (a, b) => a.made_at < b.made_at || (a.made_at === b.made_at && a.tone_id < b.tone_id);

/** How it was meant, from the marks (oldest first): your latest applying words, else an applying doubt, else plain. */
export function toneOf(marks) {
  const yours = marks.filter(m => m.applies && m.by === 'you');
  if (yours.length) return yours.at(-1).tone;
  return marks.some(m => m.applies && m.by === 'partner') ? 'maybe_joke' : 'plain';
}

function story(s, id) {
  if (!plain(s, ['record_id', 'version', 'standing', 'tone', 'marks']) || s.record_id !== id || !version(s.version)
    || !STANDING.includes(s.standing) || !TONES.includes(s.tone) || !list(s.marks, TONE_LIMITS.per_memory_max, markDoc)) return false;
  return s.marks.every(m => m.about_record_id === id && m.about_version <= s.version && (!m.applies || m.about_version === s.version))
    && new Set(s.marks.map(m => m.tone_id)).size === s.marks.length && s.marks.every((m, i) => i === 0 || after(s.marks[i - 1], m))
    && s.tone === toneOf(s.marks);
}

/** The reply must answer THIS request, in this local shape, and say nothing more. */
export function validateToneExchange(request, reply) {
  if (!plain(reply, ['version', 'request_id', 'operation', 'status'], ['data', 'error']) || reply.version !== TONE_VERSION) return false;
  if (reply.status === 'error') {
    return plain(reply, ['version', 'request_id', 'operation', 'status', 'error']) && plain(reply.error, ['code', 'retryable'])
      && TONE_ERRORS.includes(reply.error.code) && reply.error.retryable === (reply.error.code === 'UNAVAILABLE')
      && ((reply.request_id === request.request_id && reply.operation === request.operation)
        || (reply.request_id === null && reply.operation === null && reply.error.code === 'INVALID_REQUEST'));
  }
  if (reply.status !== 'ok' || !plain(reply, ['version', 'request_id', 'operation', 'status', 'data'])
    || reply.request_id !== request.request_id || reply.operation !== request.operation) return false;
  const d = reply.data, b = request.body;
  if (request.operation === 'tone.mark') {
    return plain(d, ['mark', 'created']) && typeof d.created === 'boolean' && markDoc(d.mark)
      && d.mark.tone_id === b.tone_id && d.mark.about_record_id === b.about_record_id && d.mark.about_version === b.version
      && d.mark.tone === b.tone && d.mark.said_record_id === b.said_record_id
      && (d.created ? d.mark.applies : true); // A resend tells the truth as it is now.
  }
  return plain(d, ['records']) && Array.isArray(d.records) && d.records.length === b.record_ids.length
    && Reflect.ownKeys(d.records).length === d.records.length + 1 && d.records.every((s, i) => story(s, b.record_ids[i]));
}
