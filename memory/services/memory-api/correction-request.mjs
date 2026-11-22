/**
 * Local surface 'correction-local.3' ("you corrected it"), OUTSIDE Memory API 0.1. Strict request decoding and exchange
 * validation for the correction backend. Not a contract, schema or public API.
 * correction-local.1 adds correction.rejected: what the user rejected in review, told in full (the guess as it was, when
 * it was rejected, marked negated). Never a basis and never re-proposed, but not concealed either.
 * correction-local.2 ("不是" in chat counts too, user choice `guess_from_chat`): an AI guess still waiting for review may be
 * negated by the user's later words; such a negation says so (about_guess) and may still apply to a later rewording of
 * the guess. A negation of the user's own words still binds exactly the version it negated.
 * correction-local.3 ("说过不是的，别换个说法再来", user choice `no_repeat_denied_guess`): a guess waiting for review that is the
 * same as one the user said no to is negated too -- word for word automatically, otherwise when the partner records
 * correction.same. Each story tells what the guess is the same as (same_as); a link never makes anything a basis.
 * A negation never hides or deletes anything: it only says a memory is no longer a basis for judgement, and the whole
 * story (what was negated, by which words, when, and any withdrawal) stays remembered and may be told.
 */
import { decodeRawJson } from '../../contracts/memory-api/raw-json/decode.mjs';
import { validateRequest, validateResponse } from '../../contracts/memory-api/validate.mjs';

export const CORRECTION_VERSION = 'correction-local.3';
export const CORRECTION_OPERATIONS = Object.freeze(['correction.record', 'correction.withdraw', 'correction.of', 'correction.list',
  'correction.rejected', 'correction.same']);
export const CORRECTION_ERRORS = Object.freeze(['INVALID_REQUEST', 'UNAUTHENTICATED', 'FORBIDDEN', 'NOT_FOUND',
  'VERSION_CONFLICT', 'UNAVAILABLE', 'INTEGRITY_ERROR']);
export const CORRECTION_LIMITS = Object.freeze({ request_bytes: 16384, of_max: 20, list_max: 20, per_memory_max: 20, rejected_max: 20,
  links_max: 20, repeats_max: 20 });
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const UTC = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$/;
const uuid = v => typeof v === 'string' && UUID.test(v);
const utc = v => typeof v === 'string' && UTC.test(v) && !Number.isNaN(Date.parse(v));
const version = v => Number.isSafeInteger(v) && v >= 1 && v <= 999999999;
const int = (v, lo, hi) => Number.isSafeInteger(v) && v >= lo && v <= hi;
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
  return Object.freeze({ version: CORRECTION_VERSION, request_id: request?.request_id ?? null,
    operation: request?.operation ?? null, status: 'error', error: Object.freeze({ code, retryable: code === 'UNAVAILABLE' }) });
}

export function validateCorrectionRequest(r) {
  if (!plain(r, ['version', 'request_id', 'operation', 'context', 'body']) || r.version !== CORRECTION_VERSION
    || !uuid(r.request_id) || !CORRECTION_OPERATIONS.includes(r.operation)) return false;
  // The context is checked by the UNCHANGED 0.1 validator, so both surfaces accept exactly the same contexts.
  if (!validateRequest({ api_version: '0.1', request_id: r.request_id, operation: 'knowledge.get', context: r.context,
    body: { record_id: r.request_id } }).valid) return false;
  const b = r.body;
  switch (r.operation) {
    case 'correction.record':
      return plain(b, ['correction_id', 'about_record_id', 'version', 'said_record_id']) && uuid(b.correction_id)
        && uuid(b.about_record_id) && version(b.version) && uuid(b.said_record_id);
    case 'correction.same':
      return plain(b, ['link_id', 'record_id', 'version', 'same_as_record_id']) && uuid(b.link_id) && uuid(b.record_id)
        && version(b.version) && uuid(b.same_as_record_id) && b.record_id !== b.same_as_record_id;
    case 'correction.withdraw':
      return plain(b, ['correction_id', 'said_record_id']) && uuid(b.correction_id) && uuid(b.said_record_id);
    case 'correction.of':
      return plain(b, ['record_ids']) && list(b.record_ids, CORRECTION_LIMITS.of_max, uuid) && b.record_ids.length >= 1
        && new Set(b.record_ids).size === b.record_ids.length;
    case 'correction.rejected':
      return plain(b, ['record_id', 'limit']) && nullable(b.record_id, uuid) && int(b.limit, 1, CORRECTION_LIMITS.rejected_max);
    default:
      return plain(b, ['limit']) && int(b.limit, 1, CORRECTION_LIMITS.list_max);
  }
}

/** Pre-authentication decoding: bounded strict JSON, then the local shape. Never reflects fields of a bad request. */
export function decodeCorrectionRequest(bytes) {
  if (!(bytes instanceof Uint8Array) || bytes.byteLength > CORRECTION_LIMITS.request_bytes) return { valid: false, response: failure(null, 'INVALID_REQUEST') };
  const decoded = decodeRawJson(bytes);
  if (!decoded.valid) return { valid: false, response: failure(null, decoded.code === 'DECODE_UNAVAILABLE' ? 'UNAVAILABLE' : 'INVALID_REQUEST') };
  try {
    if (!validateCorrectionRequest(decoded.value)) return { valid: false, response: failure(null, 'INVALID_REQUEST') };
  } catch { return { valid: false, response: failure(null, 'UNAVAILABLE') }; }
  return { valid: true, request: decoded.value };
}

const correctionDoc = c => plain(c, ['correction_id', 'about_record_id', 'about_version', 'about_guess', 'said_record_id', 'state',
  'applies', 'made_at', 'withdrawn_at', 'withdrawn_by_record_id']) && typeof c.about_guess === 'boolean'
  && uuid(c.correction_id) && uuid(c.about_record_id) && version(c.about_version) && nullable(c.said_record_id, uuid)
  && ['on', 'withdrawn'].includes(c.state) && typeof c.applies === 'boolean' && utc(c.made_at)
  && nullable(c.withdrawn_at, utc) && nullable(c.withdrawn_by_record_id, uuid)
  && (c.state === 'on') === (c.withdrawn_at === null) && (c.state === 'on' || !c.applies)
  && (c.state === 'on' ? c.withdrawn_by_record_id === null : c.withdrawn_at >= c.made_at);
const ordered = (xs, newestFirst) => xs.every((c, i) => i === 0 || (newestFirst
  ? xs[i - 1].made_at > c.made_at || (xs[i - 1].made_at === c.made_at && xs[i - 1].correction_id < c.correction_id)
  : xs[i - 1].made_at < c.made_at || (xs[i - 1].made_at === c.made_at && xs[i - 1].correction_id < c.correction_id)));

const linkDoc = l => plain(l, ['link_id', 'record_id', 'record_version', 'same_as_record_id', 'made_at', 'holds'])
  && uuid(l.link_id) && uuid(l.record_id) && version(l.record_version) && uuid(l.same_as_record_id) && utc(l.made_at)
  && typeof l.holds === 'boolean' && l.record_id !== l.same_as_record_id;
// What a guess is the same as: links (link_id + made_at), oldest first, then word-for-word repeats (which always hold).
const sameEntry = e => plain(e, ['record_id', 'link_id', 'made_at', 'holds']) && nullable(e.record_id, uuid)
  && nullable(e.link_id, uuid) && nullable(e.made_at, utc) && typeof e.holds === 'boolean'
  && (e.link_id === null) === (e.made_at === null) && (e.link_id !== null || e.holds);
function sameAs(xs, id) {
  if (!list(xs, CORRECTION_LIMITS.links_max + CORRECTION_LIMITS.repeats_max, sameEntry)) return false;
  const links = xs.filter(e => e.link_id !== null), repeats = xs.filter(e => e.link_id === null);
  const known = xs.map(e => e.record_id).filter(r => r !== null);
  return xs.every((e, i) => i === 0 || e.link_id === null || xs[i - 1].link_id !== null) // Links before repeats.
    && links.length <= CORRECTION_LIMITS.links_max && repeats.length <= CORRECTION_LIMITS.repeats_max
    && new Set(links.map(e => e.link_id)).size === links.length && !known.includes(id) && new Set(known).size === known.length
    && links.every((e, i) => i === 0 || links[i - 1].made_at < e.made_at || (links[i - 1].made_at === e.made_at && links[i - 1].link_id < e.link_id));
}

function story(s, id) {
  if (!plain(s, ['record_id', 'version', 'standing', 'rejected_at', 'corrections', 'same_as']) || s.record_id !== id || !version(s.version)
    || !['basis', 'negated'].includes(s.standing) || !nullable(s.rejected_at, utc)
    || !list(s.corrections, CORRECTION_LIMITS.per_memory_max, correctionDoc) || !sameAs(s.same_as, id)) return false;
  return s.corrections.every(c => c.about_record_id === id && c.about_version <= s.version
    // Only a "不是" to a guess may still apply to a later version (a rewording while it waits for review).
    && (!c.applies || c.about_version === s.version || c.about_guess))
    && new Set(s.corrections.map(c => c.correction_id)).size === s.corrections.length && ordered(s.corrections, false)
    // A memory is a basis unless the user negated it: an applying correction, or a rejection in review.
    && (s.standing === 'negated') === (s.rejected_at !== null || s.corrections.some(c => c.applies) || s.same_as.some(e => e.holds));
}

// A rejected guess, told in full: the memory exactly as the UNCHANGED 0.1 validator accepts a knowledge.get item, still
// rejected, at the version the rejection made, and never passed off as a basis.
function rejectedGuess(g, requestId) {
  return plain(g, ['record_id', 'version', 'standing', 'rejected_at', 'memory']) && uuid(g.record_id) && version(g.version)
    && g.standing === 'negated' && utc(g.rejected_at)
    && validateResponse({ api_version: '0.1', request_id: requestId, operation: 'knowledge.get', status: 'ok', policy_version: 1,
      data: { item: g.memory } }).valid
    && g.memory.record_id === g.record_id && g.memory.version === g.version && g.memory.lifecycle_state === 'rejected';
}

/** The reply must answer THIS request, in this local shape, and say nothing more. */
export function validateCorrectionExchange(request, reply) {
  if (!plain(reply, ['version', 'request_id', 'operation', 'status'], ['data', 'error']) || reply.version !== CORRECTION_VERSION) return false;
  if (reply.status === 'error') {
    return plain(reply, ['version', 'request_id', 'operation', 'status', 'error']) && plain(reply.error, ['code', 'retryable'])
      && CORRECTION_ERRORS.includes(reply.error.code) && reply.error.retryable === (reply.error.code === 'UNAVAILABLE')
      && ((reply.request_id === request.request_id && reply.operation === request.operation)
        || (reply.request_id === null && reply.operation === null && reply.error.code === 'INVALID_REQUEST'));
  }
  if (reply.status !== 'ok' || !plain(reply, ['version', 'request_id', 'operation', 'status', 'data'])
    || reply.request_id !== request.request_id || reply.operation !== request.operation) return false;
  const d = reply.data, b = request.body;
  switch (request.operation) {
    case 'correction.record':
      return plain(d, ['correction', 'created']) && typeof d.created === 'boolean' && correctionDoc(d.correction)
        && d.correction.correction_id === b.correction_id && d.correction.about_record_id === b.about_record_id
        && d.correction.about_version === b.version && (d.created ? d.correction.state === 'on' : true) // A resend tells the truth.
        && d.correction.applies === (d.correction.state === 'on')
        && d.correction.said_record_id === b.said_record_id;
    case 'correction.same':
      return plain(d, ['link', 'created']) && typeof d.created === 'boolean' && linkDoc(d.link) && d.link.link_id === b.link_id
        && d.link.record_id === b.record_id && d.link.record_version === b.version && d.link.same_as_record_id === b.same_as_record_id
        && (!d.created || d.link.holds); // A new link holds: you said no, and have not confirmed it since.
    case 'correction.withdraw':
      return plain(d, ['correction', 'changed']) && typeof d.changed === 'boolean' && correctionDoc(d.correction)
        && d.correction.correction_id === b.correction_id && d.correction.state === 'withdrawn'
        && d.correction.withdrawn_by_record_id === b.said_record_id;
    case 'correction.of':
      return plain(d, ['records']) && Array.isArray(d.records) && d.records.length === b.record_ids.length
        && Reflect.ownKeys(d.records).length === d.records.length + 1 && d.records.every((s, i) => story(s, b.record_ids[i]));
    case 'correction.rejected': {
      if (!plain(d, ['rejected']) || !list(d.rejected, b.limit, g => rejectedGuess(g, request.request_id))) return false;
      const gs = d.rejected;
      return new Set(gs.map(g => g.record_id)).size === gs.length && gs.every(g => g.memory.owner_id === gs[0].memory.owner_id)
        && gs.every((g, i) => i === 0 || gs[i - 1].rejected_at > g.rejected_at
          || (gs[i - 1].rejected_at === g.rejected_at && gs[i - 1].record_id < g.record_id)) // Most recent rejection first.
        && (b.record_id === null || (gs.length === 1 && gs[0].record_id === b.record_id)); // Asked about one: that one.
    }
    default:
      return plain(d, ['corrections']) && list(d.corrections, b.limit, correctionDoc)
        && new Set(d.corrections.map(c => c.correction_id)).size === d.corrections.length && ordered(d.corrections, true);
  }
}
