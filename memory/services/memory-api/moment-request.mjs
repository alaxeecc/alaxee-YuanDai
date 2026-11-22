/**
 * Local surface 'moment-local.3' ("what the companion did, and how you actually reacted"), OUTSIDE Memory API 0.1.
 * Strict request decoding and exchange validation for the moment backend. Not a contract, schema or public API.
 * By construction there is no field for an interpretation ("annoyed", "liked", a score): only experiences.
 */
import { decodeRawJson } from '../../contracts/memory-api/raw-json/decode.mjs';
import { validateRequest } from '../../contracts/memory-api/validate.mjs';

export const MOMENT_VERSION = 'moment-local.3';
// moment-local.1: every memory a moment is about, and every reply in your words, says whether it is still a basis.
const STANDING = Object.freeze(['basis', 'negated']);
// moment-local.2: ...and how it was meant ("tone"); "no reply" is not words, so it has neither.
const TONE = Object.freeze(['plain', 'joke', 'earnest', 'maybe_joke']);
// moment-local.3: ...and whose it is ("source"): a moment about an AI guess is not about something you said.
const SOURCE = Object.freeze(['user_stated', 'inferred', 'observed', 'unknown']);
export const MOMENT_OPERATIONS = Object.freeze(['moment.record', 'moment.react', 'moment.list']);
export const MOMENT_KINDS = Object.freeze(['question', 'suggestion', 'joke', 'gift', 'reminder', 'comfort', 'other']);
export const MOMENT_ERRORS = Object.freeze(['INVALID_REQUEST', 'UNAUTHENTICATED', 'FORBIDDEN', 'NOT_FOUND',
  'VERSION_CONFLICT', 'UNAVAILABLE', 'INTEGRITY_ERROR']);
export const MOMENT_LIMITS = Object.freeze({ request_bytes: 16384, text_chars: 300, about_max: 5, reactions_max: 20, list_max: 20 });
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
const list = (v, max, each) => Array.isArray(v) && v.length <= max && Reflect.ownKeys(v).length === v.length + 1 && v.every(each);
const text = v => typeof v === 'string' && v.length >= 1 && v.length <= MOMENT_LIMITS.text_chars && /\S/u.test(v) && !/\p{Cc}/u.test(v);
const aboutIds = v => list(v, MOMENT_LIMITS.about_max, uuid) && v.length >= 1 && new Set(v).size === v.length;

export function failure(request, code) {
  return Object.freeze({ version: MOMENT_VERSION, request_id: request?.request_id ?? null,
    operation: request?.operation ?? null, status: 'error', error: Object.freeze({ code, retryable: code === 'UNAVAILABLE' }) });
}

export function validateMomentRequest(r) {
  if (!plain(r, ['version', 'request_id', 'operation', 'context', 'body']) || r.version !== MOMENT_VERSION
    || !uuid(r.request_id) || !MOMENT_OPERATIONS.includes(r.operation)) return false;
  // The context is checked by the UNCHANGED 0.1 validator, so both surfaces accept exactly the same contexts.
  if (!validateRequest({ api_version: '0.1', request_id: r.request_id, operation: 'knowledge.get', context: r.context,
    body: { record_id: r.request_id } }).valid) return false;
  const b = r.body;
  if (r.operation === 'moment.record') {
    return plain(b, ['moment_id', 'kind', 'text', 'about_record_ids']) && uuid(b.moment_id) && MOMENT_KINDS.includes(b.kind)
      && text(b.text) && aboutIds(b.about_record_ids);
  }
  if (r.operation === 'moment.react') {
    if (!plain(b, ['moment_id', 'reaction']) || !uuid(b.moment_id)) return false;
    if (b.reaction?.type === 'words') return plain(b.reaction, ['type', 'record_id']) && uuid(b.reaction.record_id);
    return plain(b.reaction, ['type']) && b.reaction.type === 'no_reply';
  }
  return plain(b, ['about_record_id', 'kind']) && (b.about_record_id === null || uuid(b.about_record_id))
    && (b.kind === null || MOMENT_KINDS.includes(b.kind));
}

/** Pre-authentication decoding: bounded strict JSON, then the local shape. Never reflects fields of a bad request. */
export function decodeMomentRequest(bytes) {
  if (!(bytes instanceof Uint8Array) || bytes.byteLength > MOMENT_LIMITS.request_bytes) return { valid: false, response: failure(null, 'INVALID_REQUEST') };
  const decoded = decodeRawJson(bytes);
  if (!decoded.valid) return { valid: false, response: failure(null, decoded.code === 'DECODE_UNAVAILABLE' ? 'UNAVAILABLE' : 'INVALID_REQUEST') };
  try {
    if (!validateMomentRequest(decoded.value)) return { valid: false, response: failure(null, 'INVALID_REQUEST') };
  } catch { return { valid: false, response: failure(null, 'UNAVAILABLE') }; }
  return { valid: true, request: decoded.value };
}

const reaction = r => plain(r, ['type', 'record_id', 'standing', 'tone', 'source', 'noted_at']) && utc(r.noted_at)
  && ((r.type === 'words' && uuid(r.record_id) && STANDING.includes(r.standing) && TONE.includes(r.tone) && SOURCE.includes(r.source))
    || (r.type === 'no_reply' && r.record_id === null && r.standing === null && r.tone === null && r.source === null));
function moment(m) {
  if (!plain(m, ['moment_id', 'kind', 'text', 'about_record_ids', 'about_standing', 'about_tone', 'about_source', 'recorded_at', 'reactions']) || !uuid(m.moment_id)
    || !MOMENT_KINDS.includes(m.kind) || !text(m.text) || !aboutIds(m.about_record_ids)
    || m.about_record_ids.some((id, i) => i > 0 && !(m.about_record_ids[i - 1] < id)) || !utc(m.recorded_at)
    || !list(m.reactions, MOMENT_LIMITS.reactions_max + 1, reaction)
    || !Array.isArray(m.about_standing) || m.about_standing.length !== m.about_record_ids.length || !m.about_standing.every(s => STANDING.includes(s))
    || !Array.isArray(m.about_tone) || m.about_tone.length !== m.about_record_ids.length || !m.about_tone.every(s => TONE.includes(s))
    || !Array.isArray(m.about_source) || m.about_source.length !== m.about_record_ids.length || !m.about_source.every(s => SOURCE.includes(s))) return false;
  const words = m.reactions.filter(r => r.type === 'words').map(r => r.record_id);
  return new Set(words).size === words.length && m.reactions.filter(r => r.type === 'no_reply').length <= 1
    && !words.some(id => m.about_record_ids.includes(id))
    && m.reactions.every((r, i) => Date.parse(r.noted_at) >= Date.parse(m.recorded_at)
      && (i === 0 || Date.parse(m.reactions[i - 1].noted_at) <= Date.parse(r.noted_at)));
}

/** The reply must answer THIS request, in this local shape, and say nothing more. */
export function validateMomentExchange(request, reply) {
  if (!plain(reply, ['version', 'request_id', 'operation', 'status'], ['data', 'error']) || reply.version !== MOMENT_VERSION) return false;
  if (reply.status === 'error') {
    return plain(reply, ['version', 'request_id', 'operation', 'status', 'error']) && plain(reply.error, ['code', 'retryable'])
      && MOMENT_ERRORS.includes(reply.error.code) && reply.error.retryable === (reply.error.code === 'UNAVAILABLE')
      && ((reply.request_id === request.request_id && reply.operation === request.operation)
        || (reply.request_id === null && reply.operation === null && reply.error.code === 'INVALID_REQUEST'));
  }
  if (reply.status !== 'ok' || !plain(reply, ['version', 'request_id', 'operation', 'status', 'data'])
    || reply.request_id !== request.request_id || reply.operation !== request.operation) return false;
  const d = reply.data, b = request.body;
  if (request.operation === 'moment.list') {
    return plain(d, ['moments']) && list(d.moments, MOMENT_LIMITS.list_max, moment)
      && new Set(d.moments.map(m => m.moment_id)).size === d.moments.length
      && (b.about_record_id === null || d.moments.every(m => m.about_record_ids.includes(b.about_record_id)))
      && (b.kind === null || d.moments.every(m => m.kind === b.kind));
  }
  if (!plain(d, ['moment', 'created']) || typeof d.created !== 'boolean' || !moment(d.moment) || d.moment.moment_id !== b.moment_id) return false;
  if (request.operation === 'moment.record') {
    return d.moment.kind === b.kind && d.moment.text === b.text
      && JSON.stringify(d.moment.about_record_ids) === JSON.stringify([...b.about_record_ids].sort())
      && (!d.created || d.moment.reactions.length === 0);
  }
  return b.reaction.type === 'no_reply' ? d.moment.reactions.some(r => r.type === 'no_reply')
    : d.moment.reactions.some(r => r.type === 'words' && r.record_id === b.reaction.record_id);
}
