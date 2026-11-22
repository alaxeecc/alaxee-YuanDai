/**
 * Local surface 'banter-local.1' ("a small joke from what we went through"), OUTSIDE Memory API 0.1. Strict request
 * decoding and exchange validation for the banter backend. Not a contract, schema or public API.
 * WHEN and HOW to joke is the model's judgement (with past jokes and your reactions from moment-local); this surface
 * only answers whether something may be joked about at all, and keeps your own words about it ("别拿这个开玩笑",
 * "先别跟我开玩笑", "可以开玩笑了"). Nothing is hidden or deleted; there is no frequency rule, mood or score.
 */
import { decodeRawJson } from '../../contracts/memory-api/raw-json/decode.mjs';
import { validateRequest } from '../../contracts/memory-api/validate.mjs';

export const BANTER_VERSION = 'banter-local.1';
export const BANTER_OPERATIONS = Object.freeze(['banter.say', 'banter.may']);
/** hold: "别拿这个开玩笑" / "先别跟我开玩笑". allow: "这个可以开玩笑了" / "好了，可以开玩笑了". Always your own words. */
export const BANTER_STANCES = Object.freeze(['hold', 'allow']);
/**
 * Why something may not be joked about now. not_yours: an AI guess, not something you went through together.
 * all_held: you said not to joke for now, about anything. held: you said not to joke about this one.
 * quiet: you said not to bring this one up at all ("别再提复查了", timely.quiet); shown beside it as `quiet` (banter-local.1).
 * earnest: you said you meant it ("我是认真的") and have not said since that this one may be joked about.
 */
export const BANTER_WHY_NOT = Object.freeze(['not_yours', 'all_held', 'held', 'quiet', 'earnest']);
export const BANTER_ERRORS = Object.freeze(['INVALID_REQUEST', 'UNAUTHENTICATED', 'FORBIDDEN', 'NOT_FOUND',
  'VERSION_CONFLICT', 'UNAVAILABLE', 'INTEGRITY_ERROR']);
export const BANTER_LIMITS = Object.freeze({ request_bytes: 16384, may_max: 20, per_target_max: 20 });
const STANDING = Object.freeze(['basis', 'negated']);
const TONES = Object.freeze(['plain', 'joke', 'earnest', 'maybe_joke']);
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const UTC = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$/;
const uuid = v => typeof v === 'string' && UUID.test(v);
const utc = v => typeof v === 'string' && UTC.test(v) && !Number.isNaN(Date.parse(v)) && new Date(v).toISOString() === v; // No 30 February.
const DAY = /^\d{4}-\d\d-\d\d$/;
const day = v => typeof v === 'string' && DAY.test(v) && new Date(v + 'T00:00:00.000Z').toISOString().slice(0, 10) === v;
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
  return Object.freeze({ version: BANTER_VERSION, request_id: request?.request_id ?? null,
    operation: request?.operation ?? null, status: 'error', error: Object.freeze({ code, retryable: code === 'UNAVAILABLE' }) });
}

export function validateBanterRequest(r) {
  if (!plain(r, ['version', 'request_id', 'operation', 'context', 'body']) || r.version !== BANTER_VERSION
    || !uuid(r.request_id) || !BANTER_OPERATIONS.includes(r.operation)) return false;
  // The context is checked by the UNCHANGED 0.1 validator, so both surfaces accept exactly the same contexts.
  if (!validateRequest({ api_version: '0.1', request_id: r.request_id, operation: 'knowledge.get', context: r.context,
    body: { record_id: r.request_id } }).valid) return false;
  const b = r.body;
  if (r.operation === 'banter.say') {
    // about_record_id null: about joking at all. Always your own words (said_record_id), never the partner's sense.
    return plain(b, ['word_id', 'about_record_id', 'stance', 'said_record_id']) && uuid(b.word_id)
      && nullable(b.about_record_id, uuid) && BANTER_STANCES.includes(b.stance) && uuid(b.said_record_id);
  }
  return plain(b, ['record_ids']) && list(b.record_ids, BANTER_LIMITS.may_max, uuid) && b.record_ids.length >= 1
    && new Set(b.record_ids).size === b.record_ids.length;
}

/** Pre-authentication decoding: bounded strict JSON, then the local shape. Never reflects fields of a bad request. */
export function decodeBanterRequest(bytes) {
  if (!(bytes instanceof Uint8Array) || bytes.byteLength > BANTER_LIMITS.request_bytes) return { valid: false, response: failure(null, 'INVALID_REQUEST') };
  const decoded = decodeRawJson(bytes);
  if (!decoded.valid) return { valid: false, response: failure(null, decoded.code === 'DECODE_UNAVAILABLE' ? 'UNAVAILABLE' : 'INVALID_REQUEST') };
  try {
    if (!validateBanterRequest(decoded.value)) return { valid: false, response: failure(null, 'INVALID_REQUEST') };
  } catch { return { valid: false, response: failure(null, 'UNAVAILABLE') }; }
  return { valid: true, request: decoded.value };
}

const wordDoc = w => plain(w, ['word_id', 'about_record_id', 'stance', 'said_record_id', 'applies', 'made_at'])
  && uuid(w.word_id) && nullable(w.about_record_id, uuid) && BANTER_STANCES.includes(w.stance)
  && nullable(w.said_record_id, uuid) && typeof w.applies === 'boolean' && utc(w.made_at);
const after = (a, b) => a.made_at < b.made_at || (a.made_at === b.made_at && a.word_id < b.word_id);
/** Your words about one memory (or about joking at all), oldest first, each about that target, each once, in order. */
const words = (v, about) => list(v, BANTER_LIMITS.per_target_max, wordDoc) && v.every(w => w.about_record_id === about)
  && new Set(v.map(w => w.word_id)).size === v.length && v.every((w, i) => i === 0 || after(v[i - 1], w));

/** What your latest words that still count say (oldest first): 'hold', 'allow', or null when none count. */
export function stanceOf(ws) {
  const counting = ws.filter(w => w.applies);
  return counting.length ? counting.at(-1).stance : null;
}

/** "别再提这个了" that still applies to this memory (banter-local.1), or null. */
const hushDoc = q => q === null || (plain(q, ['quiet_id', 'said_record_id', 'until', 'set_at']) && uuid(q.quiet_id)
  && nullable(q.said_record_id, uuid) && nullable(q.until, day) && utc(q.set_at));

function answer(s, id, allHeld) {
  if (!plain(s, ['record_id', 'standing', 'tone', 'may_joke', 'why_not', 'words', 'quiet']) || s.record_id !== id || !hushDoc(s.quiet)
    || !STANDING.includes(s.standing) || !TONES.includes(s.tone) || typeof s.may_joke !== 'boolean'
    || !nullable(s.why_not, v => BANTER_WHY_NOT.includes(v)) || s.may_joke !== (s.why_not === null) || !words(s.words, id)) return false;
  const mine = stanceOf(s.words);
  if (s.why_not === 'not_yours') return true; // Not something you said: your words cannot open it, nothing to cross-check.
  if (allHeld) return s.why_not === 'all_held'; // "先别跟我开玩笑" outweighs "this one is fine".
  if (mine === 'hold') return s.why_not === 'held';
  if (s.why_not === 'all_held' || s.why_not === 'held') return false;
  if (s.quiet !== null) return s.why_not === 'quiet'; // "别再提了" outweighs anything but your words about joking.
  if (s.why_not === 'quiet') return false;
  if (s.why_not === 'earnest') return s.tone === 'earnest';
  return s.tone !== 'earnest' || mine === 'allow'; // Said in earnest: only your later words open it.
}

/** The reply must answer THIS request, in this local shape, and say nothing more. */
export function validateBanterExchange(request, reply) {
  if (!plain(reply, ['version', 'request_id', 'operation', 'status'], ['data', 'error']) || reply.version !== BANTER_VERSION) return false;
  if (reply.status === 'error') {
    return plain(reply, ['version', 'request_id', 'operation', 'status', 'error']) && plain(reply.error, ['code', 'retryable'])
      && BANTER_ERRORS.includes(reply.error.code) && reply.error.retryable === (reply.error.code === 'UNAVAILABLE')
      && ((reply.request_id === request.request_id && reply.operation === request.operation)
        || (reply.request_id === null && reply.operation === null && reply.error.code === 'INVALID_REQUEST'));
  }
  if (reply.status !== 'ok' || !plain(reply, ['version', 'request_id', 'operation', 'status', 'data'])
    || reply.request_id !== request.request_id || reply.operation !== request.operation) return false;
  const d = reply.data, b = request.body;
  if (request.operation === 'banter.say') {
    return plain(d, ['word', 'created']) && typeof d.created === 'boolean' && wordDoc(d.word)
      && d.word.word_id === b.word_id && d.word.about_record_id === b.about_record_id && d.word.stance === b.stance
      && d.word.said_record_id === b.said_record_id && (d.created ? d.word.applies : true); // A resend tells the truth as it is now.
  }
  return plain(d, ['all_held', 'all_words', 'records']) && typeof d.all_held === 'boolean' && words(d.all_words, null)
    && d.all_held === (stanceOf(d.all_words) === 'hold') && Array.isArray(d.records) && d.records.length === b.record_ids.length
    && Reflect.ownKeys(d.records).length === d.records.length + 1 && d.records.every((s, i) => answer(s, b.record_ids[i], d.all_held));
}
