/**
 * Local surface 'dislike-local.0' ("hearing a dislike in a complaint"), OUTSIDE Memory API 0.1. Strict request decoding
 * and exchange validation for the dislike backend. Not a contract, schema or public API.
 * "这家外卖味道一般" is your words; "你可能不喜欢这家外卖" is the partner's GUESS (an inferred preference, pending until you
 * confirm it). dislike.note records which of your words a guess was heard from; dislike.list shows every noted guess,
 * newest first, with those words and whether the guess still has footing. Never a "remind" or "confirm by" field.
 */
import { decodeRawJson } from '../../contracts/memory-api/raw-json/decode.mjs';
import { validateRequest } from '../../contracts/memory-api/validate.mjs';

export const DISLIKE_VERSION = 'dislike-local.0';
export const DISLIKE_OPERATIONS = Object.freeze(['dislike.note', 'dislike.list']);
/** negated: you rejected (or negated) the guess. no_footing: none of the words it was heard from holds any more. */
export const DISLIKE_WHY_NOT = Object.freeze(['negated', 'no_footing']);
export const DISLIKE_REVIEW = Object.freeze(['pending', 'confirmed', 'rejected']);
export const DISLIKE_ERRORS = Object.freeze(['INVALID_REQUEST', 'UNAUTHENTICATED', 'FORBIDDEN', 'NOT_FOUND',
  'VERSION_CONFLICT', 'UNAVAILABLE', 'INTEGRITY_ERROR']);
export const DISLIKE_LIMITS = Object.freeze({ request_bytes: 16384, page_max: 50, notes_per_guess: 20 });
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
const list = v => Array.isArray(v) && Reflect.ownKeys(v).length === v.length + 1;
const cursor = v => v === null || (plain(v, ['updated_at', 'record_id']) && utc(v.updated_at) && uuid(v.record_id));
/** Newest first: a comes strictly before b (later change, or the same millisecond and a larger id). */
const before = (a, b) => a.updated_at > b.updated_at || (a.updated_at === b.updated_at && a.record_id > b.record_id);
/** Oldest said first: a comes strictly before b. */
const said = (a, b) => a.said_at < b.said_at || (a.said_at === b.said_at && a.record_id < b.record_id);

export function failure(request, code) {
  return Object.freeze({ version: DISLIKE_VERSION, request_id: request?.request_id ?? null,
    operation: request?.operation ?? null, status: 'error', error: Object.freeze({ code, retryable: code === 'UNAVAILABLE' }) });
}

export function validateDislikeRequest(r) {
  if (!plain(r, ['version', 'request_id', 'operation', 'context', 'body']) || r.version !== DISLIKE_VERSION
    || !uuid(r.request_id) || !DISLIKE_OPERATIONS.includes(r.operation)) return false;
  // The context is checked by the UNCHANGED 0.1 validator, so both surfaces accept exactly the same contexts.
  if (!validateRequest({ api_version: '0.1', request_id: r.request_id, operation: 'knowledge.get', context: r.context,
    body: { record_id: r.request_id } }).valid) return false;
  const b = r.body;
  if (r.operation === 'dislike.note') {
    return plain(b, ['note_id', 'guess_record_id', 'version', 'from_record_id']) && uuid(b.note_id) && uuid(b.guess_record_id)
      && version(b.version) && uuid(b.from_record_id) && b.guess_record_id !== b.from_record_id;
  }
  return plain(b, ['limit', 'after']) && Number.isSafeInteger(b.limit) && b.limit >= 1 && b.limit <= DISLIKE_LIMITS.page_max
    && cursor(b.after);
}

/** Pre-authentication decoding: bounded strict JSON, then the local shape. Never reflects fields of a bad request. */
export function decodeDislikeRequest(bytes) {
  if (!(bytes instanceof Uint8Array) || bytes.byteLength > DISLIKE_LIMITS.request_bytes) return { valid: false, response: failure(null, 'INVALID_REQUEST') };
  const decoded = decodeRawJson(bytes);
  if (!decoded.valid) return { valid: false, response: failure(null, decoded.code === 'DECODE_UNAVAILABLE' ? 'UNAVAILABLE' : 'INVALID_REQUEST') };
  try {
    if (!validateDislikeRequest(decoded.value)) return { valid: false, response: failure(null, 'INVALID_REQUEST') };
  } catch { return { valid: false, response: failure(null, 'UNAVAILABLE') }; }
  return { valid: true, request: decoded.value };
}

/** Do these words still hold? Not negated, and meant (plainly or in earnest), not a joke or maybe a joke. */
export const wordsHold = (standing, tone) => standing === 'basis' && (tone === 'plain' || tone === 'earnest');
/** Why a guess is not to be leaned on now: you negated it first; else no words it was heard from hold; else null. */
export function whyNotFooting(standing, from) {
  if (standing === 'negated') return 'negated';
  return from.some(w => w.holds) ? null : 'no_footing';
}

const word = w => plain(w, ['record_id', 'said_at', 'standing', 'tone', 'holds']) && uuid(w.record_id) && utc(w.said_at)
  && STANDING.includes(w.standing) && TONES.includes(w.tone) && w.holds === wordsHold(w.standing, w.tone);
const guess = g => plain(g, ['record_id', 'version', 'guessed_at', 'updated_at', 'review', 'standing', 'from', 'why_not'])
  && uuid(g.record_id) && version(g.version) && utc(g.guessed_at) && utc(g.updated_at) && g.guessed_at <= g.updated_at
  && DISLIKE_REVIEW.includes(g.review) && STANDING.includes(g.standing) && (g.review !== 'rejected' || g.standing === 'negated')
  && list(g.from) && g.from.length <= DISLIKE_LIMITS.notes_per_guess && g.from.every(word)
  && g.from.every((w, i) => w.record_id !== g.record_id && (i === 0 || said(g.from[i - 1], w)))
  && g.why_not === whyNotFooting(g.standing, g.from);

/** The reply must answer THIS request, in this local shape, and say nothing more. */
export function validateDislikeExchange(request, reply) {
  if (!plain(reply, ['version', 'request_id', 'operation', 'status'], ['data', 'error']) || reply.version !== DISLIKE_VERSION) return false;
  if (reply.status === 'error') {
    return plain(reply, ['version', 'request_id', 'operation', 'status', 'error']) && plain(reply.error, ['code', 'retryable'])
      && DISLIKE_ERRORS.includes(reply.error.code) && reply.error.retryable === (reply.error.code === 'UNAVAILABLE')
      && ((reply.request_id === request.request_id && reply.operation === request.operation)
        || (reply.request_id === null && reply.operation === null && reply.error.code === 'INVALID_REQUEST'));
  }
  if (reply.status !== 'ok' || !plain(reply, ['version', 'request_id', 'operation', 'status', 'data'])
    || reply.request_id !== request.request_id || reply.operation !== request.operation) return false;
  const d = reply.data, b = request.body;
  if (request.operation === 'dislike.note') {
    const n = d?.note;
    // A replay returns the stored note, so it must be exactly the note asked for (same id, guess, version, words).
    return plain(d, ['note', 'created']) && typeof d.created === 'boolean'
      && plain(n, ['note_id', 'guess_record_id', 'guess_version', 'from_record_id', 'made_at']) && n.note_id === b.note_id
      && n.guess_record_id === b.guess_record_id && n.guess_version === b.version && n.from_record_id === b.from_record_id
      && utc(n.made_at);
  }
  const gs = d?.guesses;
  if (!plain(d, ['guesses', 'next']) || !list(gs) || gs.length > b.limit || !gs.every(guess) || !cursor(d.next)) return false;
  // Newest first, each once, all after where the previous page ended.
  if (!gs.every((g, i) => (i === 0 ? (b.after === null || before(b.after, g)) : before(gs[i - 1], g)))) return false;
  // "More" only on a full page, and it points exactly at the last entry.
  return d.next === null || (gs.length === b.limit && d.next.updated_at === gs.at(-1).updated_at && d.next.record_id === gs.at(-1).record_id);
}
