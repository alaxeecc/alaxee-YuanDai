/**
 * Local surface 'tension-local.4' ("a gentle question about two things you said"), OUTSIDE Memory API 0.1.
 * .1 (Companion §4.6): when and how often to ask is judgement; only the irreversible-trust floors are enforced.
 * Strict request decoding and exchange validation for the tension backend. Not a contract, schema or public API:
 * if this becomes a real interface it needs its own contract version.
 */
import { decodeRawJson } from '../../contracts/memory-api/raw-json/decode.mjs';
import { validateRequest } from '../../contracts/memory-api/validate.mjs';

export const TENSION_VERSION = 'tension-local.4';
// tension-local.2: every question says whether each of its memories, and your answer, is still a basis ("standing").
const STANDING = Object.freeze(['basis', 'negated']);
// tension-local.3: ...and how each was meant ("tone"): a side you said as a joke is told as one.
const TONE = Object.freeze(['plain', 'joke', 'earnest', 'maybe_joke']);
// tension-local.4: ...and whose each is ("source"): a side that is an AI guess is never asked about as something you said.
const SOURCE = Object.freeze(['user_stated', 'inferred', 'observed', 'unknown']);
export const TENSION_OPERATIONS = Object.freeze(['tension.raise', 'tension.resolve', 'tension.list']);
export const TENSION_STATES = Object.freeze(['open', 'unanswered', 'answered', 'dismissed']);
export const TENSION_ERRORS = Object.freeze(['INVALID_REQUEST', 'UNAUTHENTICATED', 'FORBIDDEN', 'NOT_FOUND',
  'VERSION_CONFLICT', 'UNAVAILABLE', 'INTEGRITY_ERROR']);
/**
 * REFERENCE ONLY, NOT ENFORCED anywhere: the restraint tension-local.0 used to hard-code, kept as a starting point the
 * conversation layer / model may consult and then adjust from how the user actually responds (moment-local.0).
 * The service accepts asking again, several questions at once, and answers at any later time.
 */
export const TENSION_SUGGESTED_DEFAULTS = Object.freeze({ enforced: false, pending_questions_at_once: 1,
  ask_same_pair_again: false, consider_unanswered_after_hours: 24 });
export const TENSION_LIMITS = Object.freeze({ request_bytes: 16384, question_chars: 300, list_max: 20 });
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const UTC = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$/;
const uuid = v => typeof v === 'string' && UUID.test(v);
const utc = v => typeof v === 'string' && UTC.test(v) && !Number.isNaN(Date.parse(v));
function plain(value, required, optional = []) {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    && [Object.prototype, null].includes(Object.getPrototypeOf(value))
    && Reflect.ownKeys(value).every(k => typeof k === 'string' && (required.includes(k) || optional.includes(k))
      && Object.hasOwn(Object.getOwnPropertyDescriptor(value, k), 'value'))
    && required.every(k => Object.hasOwn(value, k));
}
// A natural, single question: non-blank, bounded, no control characters.
const question = v => typeof v === 'string' && [...v].length >= 1 && [...v].length <= TENSION_LIMITS.question_chars
  && /\S/u.test(v) && !/\p{Cc}/u.test(v) && v.length <= TENSION_LIMITS.question_chars;

export function failure(request, code) {
  return Object.freeze({ version: TENSION_VERSION, request_id: request?.request_id ?? null,
    operation: request?.operation ?? null, status: 'error',
    error: Object.freeze({ code, retryable: code === 'UNAVAILABLE' }) });
}

export function validateTensionRequest(r) {
  if (!plain(r, ['version', 'request_id', 'operation', 'context', 'body']) || r.version !== TENSION_VERSION
    || !uuid(r.request_id) || !TENSION_OPERATIONS.includes(r.operation)) return false;
  // The context is checked by the UNCHANGED 0.1 validator, so both surfaces accept exactly the same contexts.
  if (!validateRequest({ api_version: '0.1', request_id: r.request_id, operation: 'knowledge.get', context: r.context,
    body: { record_id: r.request_id } }).valid) return false;
  const b = r.body;
  if (r.operation === 'tension.raise') {
    return plain(b, ['tension_id', 'record_ids', 'question']) && uuid(b.tension_id) && Array.isArray(b.record_ids) && b.record_ids.length === 2
      && Reflect.ownKeys(b.record_ids).length === 3 && b.record_ids.every(uuid) && b.record_ids[0] !== b.record_ids[1]
      && question(b.question);
  }
  if (r.operation === 'tension.resolve') {
    if (b?.outcome === 'answered') return plain(b, ['tension_id', 'outcome', 'answer_record_id']) && uuid(b.tension_id) && uuid(b.answer_record_id);
    return plain(b, ['tension_id', 'outcome']) && (b.outcome === 'unanswered' || b.outcome === 'dismissed') && uuid(b.tension_id);
  }
  return plain(b, ['record_id']) && (b.record_id === null || uuid(b.record_id));
}

/** Pre-authentication decoding: bounded strict JSON, then the local shape. Never reflects fields of a bad request. */
export function decodeTensionRequest(bytes) {
  if (!(bytes instanceof Uint8Array) || bytes.byteLength > TENSION_LIMITS.request_bytes) return { valid: false, response: failure(null, 'INVALID_REQUEST') };
  const decoded = decodeRawJson(bytes);
  if (!decoded.valid) return { valid: false, response: failure(null, decoded.code === 'DECODE_UNAVAILABLE' ? 'UNAVAILABLE' : 'INVALID_REQUEST') };
  try {
    if (!validateTensionRequest(decoded.value)) return { valid: false, response: failure(null, 'INVALID_REQUEST') };
  } catch { return { valid: false, response: failure(null, 'UNAVAILABLE') }; }
  return { valid: true, request: decoded.value };
}

function tension(t) {
  if (!plain(t, ['tension_id', 'record_ids', 'question', 'state', 'raised_at', 'resolved_at', 'answer_record_id',
    'record_standing', 'answer_standing', 'record_tone', 'answer_tone', 'record_source', 'answer_source'])
    || !uuid(t.tension_id) || !Array.isArray(t.record_ids) || t.record_ids.length !== 2 || !t.record_ids.every(uuid)
    || !(t.record_ids[0] < t.record_ids[1]) || !question(t.question) || !TENSION_STATES.includes(t.state)
    || !utc(t.raised_at)) return false;
  if (t.state !== 'open' ? !utc(t.resolved_at) || Date.parse(t.resolved_at) < Date.parse(t.raised_at) : t.resolved_at !== null) return false;
  const answer = uuid(t.answer_record_id) && !t.record_ids.includes(t.answer_record_id);
  if (t.state === 'answered' ? !answer : t.state === 'dismissed' ? !(answer || t.answer_record_id === null) : t.answer_record_id !== null) return false;
  return Array.isArray(t.record_standing) && t.record_standing.length === 2
    && t.record_standing.every(s => STANDING.includes(s))
    && (t.answer_record_id === null ? t.answer_standing === null : STANDING.includes(t.answer_standing))
    && Array.isArray(t.record_tone) && t.record_tone.length === 2 && t.record_tone.every(s => TONE.includes(s))
    && (t.answer_record_id === null ? t.answer_tone === null : TONE.includes(t.answer_tone))
    && Array.isArray(t.record_source) && t.record_source.length === 2 && t.record_source.every(s => SOURCE.includes(s))
    && (t.answer_record_id === null ? t.answer_source === null : SOURCE.includes(t.answer_source));
}

/** The reply must answer THIS request, in this local shape, and say nothing more. */
export function validateTensionExchange(request, reply) {
  if (!plain(reply, ['version', 'request_id', 'operation', 'status'], ['data', 'error']) || reply.version !== TENSION_VERSION) return false;
  if (reply.status === 'error') {
    return plain(reply, ['version', 'request_id', 'operation', 'status', 'error']) && plain(reply.error, ['code', 'retryable'])
      && TENSION_ERRORS.includes(reply.error.code) && reply.error.retryable === (reply.error.code === 'UNAVAILABLE')
      && ((reply.request_id === request.request_id && reply.operation === request.operation)
        || (reply.request_id === null && reply.operation === null && reply.error.code === 'INVALID_REQUEST'));
  }
  if (reply.status !== 'ok' || !plain(reply, ['version', 'request_id', 'operation', 'status', 'data'])
    || reply.request_id !== request.request_id || reply.operation !== request.operation) return false;
  const d = reply.data, b = request.body;
  if (request.operation === 'tension.list') {
    return plain(d, ['tensions']) && Array.isArray(d.tensions) && d.tensions.length <= TENSION_LIMITS.list_max
      && d.tensions.every(tension) && new Set(d.tensions.map(t => t.tension_id)).size === d.tensions.length
      && (b.record_id === null || d.tensions.every(t => t.record_ids.includes(b.record_id) || t.answer_record_id === b.record_id));
  }
  if (request.operation === 'tension.raise') {
    return plain(d, ['tension', 'created']) && typeof d.created === 'boolean' && tension(d.tension)
      && d.tension.tension_id === b.tension_id && d.tension.question === b.question
      && JSON.stringify(d.tension.record_ids) === JSON.stringify([...b.record_ids].sort())
      && (!d.created || d.tension.state === 'open');
  }
  return plain(d, ['tension']) && tension(d.tension) && d.tension.tension_id === b.tension_id && d.tension.state === b.outcome
    && (b.outcome !== 'answered' || d.tension.answer_record_id === b.answer_record_id);
}
