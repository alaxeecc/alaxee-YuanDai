/**
 * Local surface 'timely-local.3' ("bring something up at the right time"), OUTSIDE Memory API 0.1.
 * Strict request decoding and exchange validation for the timely backend. Not a contract, schema or public API.
 * The surface offers candidates with their cues and history; it never decides to speak (that is the model's judgement).
 * Meaning cues carry only numbers computed on the user's device (same text form as meaning-local.2).
 */
import { decodeRawJson } from '../../contracts/memory-api/raw-json/decode.mjs';
import { validateRequest } from '../../contracts/memory-api/validate.mjs';
import { unitVector } from './meaning-request.mjs';

export const TIMELY_VERSION = 'timely-local.3';
/** Whether a candidate may serve as a basis ('negated': the user negated it; still offered, not taboo). */
export const TIMELY_STANDINGS = Object.freeze(['basis', 'negated']);
/** How it was meant ('plain' unless marked; only your own words make it 'joke'/'earnest'; a partner sense stays 'maybe_joke'). */
export const TIMELY_TONES = Object.freeze(['plain', 'joke', 'earnest', 'maybe_joke']);
/** Whose it is (soft_use_of_guess): the 0.1 record's own words. 'inferred' is an AI guess, even once confirmed: never your words. */
export const TIMELY_SOURCES = Object.freeze(['user_stated', 'inferred', 'observed', 'unknown']);
export const TIMELY_OPERATIONS = Object.freeze(['timely.anchor', 'timely.candidates', 'timely.quiet', 'timely.lift', 'timely.quiets']);
export const TIMELY_ERRORS = Object.freeze(['INVALID_REQUEST', 'UNAUTHENTICATED', 'FORBIDDEN', 'NOT_FOUND',
  'VERSION_CONFLICT', 'UNAVAILABLE', 'INTEGRITY_ERROR']);
export const TIMELY_LIMITS = Object.freeze({ request_bytes: 32768, words_max: 40, horizon_max: 30, candidates_max: 10,
  brought_up_max: 3, quiets_max: 20 });
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const UTC = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$/;
const DAY = /^\d{4}-\d\d-\d\d$/;
const MODEL = /^[A-Za-z0-9._@:-]{1,100}$/;
const KINDS = ['question', 'suggestion', 'joke', 'gift', 'reminder', 'comfort', 'other'];
const uuid = v => typeof v === 'string' && UUID.test(v);
const utc = v => typeof v === 'string' && UTC.test(v) && !Number.isNaN(Date.parse(v));
const day = v => typeof v === 'string' && DAY.test(v) && new Date(v + 'T00:00:00Z').toISOString().slice(0, 10) === v;
const version = v => Number.isSafeInteger(v) && v >= 1 && v <= 999999999;
const int = (v, lo, hi) => Number.isSafeInteger(v) && v >= lo && v <= hi;
const words = v => typeof v === 'string' && v.length >= 1 && v.length <= TIMELY_LIMITS.words_max && /\S/u.test(v) && !/\p{Cc}/u.test(v);
const nullable = (v, check) => v === null || check(v);
const daysBetween = (a, b) => Math.round((Date.parse(b + 'T00:00:00Z') - Date.parse(a + 'T00:00:00Z')) / 86400000);
function plain(value, required, optional = []) {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    && [Object.prototype, null].includes(Object.getPrototypeOf(value))
    && Reflect.ownKeys(value).every(k => typeof k === 'string' && (required.includes(k) || optional.includes(k))
      && Object.hasOwn(Object.getOwnPropertyDescriptor(value, k), 'value'))
    && required.every(k => Object.hasOwn(value, k));
}
const list = (v, max, each) => Array.isArray(v) && v.length <= max && Reflect.ownKeys(v).length === v.length + 1 && v.every(each);

export function failure(request, code) {
  return Object.freeze({ version: TIMELY_VERSION, request_id: request?.request_id ?? null,
    operation: request?.operation ?? null, status: 'error', error: Object.freeze({ code, retryable: code === 'UNAVAILABLE' }) });
}

export function validateTimelyRequest(r) {
  if (!plain(r, ['version', 'request_id', 'operation', 'context', 'body']) || r.version !== TIMELY_VERSION
    || !uuid(r.request_id) || !TIMELY_OPERATIONS.includes(r.operation)) return false;
  // The context is checked by the UNCHANGED 0.1 validator, so both surfaces accept exactly the same contexts.
  if (!validateRequest({ api_version: '0.1', request_id: r.request_id, operation: 'knowledge.get', context: r.context,
    body: { record_id: r.request_id } }).valid) return false;
  const b = r.body;
  switch (r.operation) {
    case 'timely.anchor':
      return plain(b, ['record_id', 'version', 'words', 'on', 'yearly']) && uuid(b.record_id) && version(b.version)
        && words(b.words) && day(b.on) && typeof b.yearly === 'boolean';
    case 'timely.candidates':
      return plain(b, ['today', 'horizon_days', 'meaning', 'limit']) && day(b.today)
        && int(b.horizon_days, 0, TIMELY_LIMITS.horizon_max) && int(b.limit, 1, TIMELY_LIMITS.candidates_max)
        && nullable(b.meaning, m => plain(m, ['model_id', 'vector']) && typeof m.model_id === 'string' && MODEL.test(m.model_id)
          && unitVector(m.vector));
    case 'timely.quiet':
      return plain(b, ['quiet_id', 'about_record_id', 'said_record_id', 'until']) && uuid(b.quiet_id)
        && nullable(b.about_record_id, uuid) && uuid(b.said_record_id) && nullable(b.until, day);
    case 'timely.lift':
      return plain(b, ['quiet_id', 'said_record_id']) && uuid(b.quiet_id) && uuid(b.said_record_id);
    default:
      return plain(b, ['today']) && day(b.today);
  }
}

/** Pre-authentication decoding: bounded strict JSON, then the local shape. Never reflects fields of a bad request. */
// The days a request names are the user's days: "today" may differ from this device's UTC day by at most one (time
// zones), and an end day for a quiet may not lie further back. The database checks the same bounds again.
export function currentDays(r, now = Date.now()) {
  const server = new Date(now).toISOString().slice(0, 10), lo = daysBetween(server, r.body.today ?? server);
  return Math.abs(lo) <= 1 && (typeof r.body.until !== 'string' || daysBetween(server, r.body.until) >= -1);
}
export function decodeTimelyRequest(bytes) {
  if (!(bytes instanceof Uint8Array) || bytes.byteLength > TIMELY_LIMITS.request_bytes) return { valid: false, response: failure(null, 'INVALID_REQUEST') };
  const decoded = decodeRawJson(bytes);
  if (!decoded.valid) return { valid: false, response: failure(null, decoded.code === 'DECODE_UNAVAILABLE' ? 'UNAVAILABLE' : 'INVALID_REQUEST') };
  try {
    if (!validateTimelyRequest(decoded.value) || !currentDays(decoded.value)) return { valid: false, response: failure(null, 'INVALID_REQUEST') };
  } catch { return { valid: false, response: failure(null, 'UNAVAILABLE') }; }
  return { valid: true, request: decoded.value };
}

const quietDoc = q => plain(q, ['quiet_id', 'about_record_id', 'said_record_id', 'until', 'state', 'set_at', 'lifted_at', 'lifted_by_record_id'])
  && uuid(q.quiet_id) && nullable(q.about_record_id, uuid) && nullable(q.said_record_id, uuid) && nullable(q.until, day)
  && ['on', 'lifted'].includes(q.state) && utc(q.set_at) && nullable(q.lifted_at, utc) && nullable(q.lifted_by_record_id, uuid)
  && (q.state === 'on') === (q.lifted_at === null) && (q.state === 'on' ? q.lifted_by_record_id === null : true);
const brought = m => plain(m, ['moment_id', 'kind', 'at', 'reaction']) && uuid(m.moment_id) && KINDS.includes(m.kind)
  && utc(m.at) && [null, 'words', 'no_reply'].includes(m.reaction);
const score = s => typeof s === 'number' && Number.isFinite(s) && s >= -1.0001 && s <= 1.0001;

function candidate(c, b) {
  if (!plain(c, ['record_id', 'version', 'cues', 'brought_up', 'standing', 'tone', 'source']) || !uuid(c.record_id) || !version(c.version)
    || !TIMELY_STANDINGS.includes(c.standing) || !TIMELY_TONES.includes(c.tone) || !TIMELY_SOURCES.includes(c.source)
    || !list(c.cues, 6, x => x !== null && typeof x === 'object') || c.cues.length < 1
    || !list(c.brought_up, TIMELY_LIMITS.brought_up_max, brought)
    || !c.brought_up.every((m, i) => i === 0 || c.brought_up[i - 1].at > m.at
      || (c.brought_up[i - 1].at === m.at && c.brought_up[i - 1].moment_id < m.moment_id))) return false;
  const dates = c.cues.filter(x => x.type === 'date'), meaning = c.cues.filter(x => x.type === 'meaning');
  if (dates.length + meaning.length !== c.cues.length || meaning.length > 1 || (meaning.length && b.meaning === null)) return false;
  if (meaning.length && (!plain(meaning[0], ['type', 'score']) || !score(meaning[0].score) || c.cues.at(-1) !== meaning[0])) return false;
  return dates.every((x, i) => plain(x, ['type', 'words', 'on', 'days_away']) && words(x.words) && day(x.on)
    && int(x.days_away, 0, b.horizon_days) && daysBetween(b.today, x.on) === x.days_away
    && (i === 0 || dates[i - 1].on < x.on || (dates[i - 1].on === x.on && dates[i - 1].words < x.words)));
}
// Sooner dates first, then closer meaning, then record id: an order, not a ranking of what is worth saying.
const key = c => {
  const d = c.cues.filter(x => x.type === 'date').map(x => x.days_away), m = c.cues.find(x => x.type === 'meaning');
  return [d.length ? Math.min(...d) : Infinity, m ? -m.score : Infinity, c.record_id];
};
const before = (a, b) => a[0] < b[0] || (a[0] === b[0] && (a[1] < b[1] || (a[1] === b[1] && a[2] < b[2])));

/** The reply must answer THIS request, in this local shape, and say nothing more. */
export function validateTimelyExchange(request, reply) {
  if (!plain(reply, ['version', 'request_id', 'operation', 'status'], ['data', 'error']) || reply.version !== TIMELY_VERSION) return false;
  if (reply.status === 'error') {
    return plain(reply, ['version', 'request_id', 'operation', 'status', 'error']) && plain(reply.error, ['code', 'retryable'])
      && TIMELY_ERRORS.includes(reply.error.code) && reply.error.retryable === (reply.error.code === 'UNAVAILABLE')
      && ((reply.request_id === request.request_id && reply.operation === request.operation)
        || (reply.request_id === null && reply.operation === null && reply.error.code === 'INVALID_REQUEST'));
  }
  if (reply.status !== 'ok' || !plain(reply, ['version', 'request_id', 'operation', 'status', 'data'])
    || reply.request_id !== request.request_id || reply.operation !== request.operation) return false;
  const d = reply.data, b = request.body;
  switch (request.operation) {
    case 'timely.anchor':
      return plain(d, ['anchor', 'created']) && typeof d.created === 'boolean'
        && plain(d.anchor, ['record_id', 'version', 'words', 'on', 'yearly', 'anchored_at']) && utc(d.anchor.anchored_at)
        && d.anchor.record_id === b.record_id && d.anchor.version === b.version && d.anchor.words === b.words
        && d.anchor.on === b.on && d.anchor.yearly === b.yearly;
    case 'timely.candidates': {
      if (!plain(d, ['quiet', 'candidates'])) return false;
      if (d.quiet !== null) {
        return plain(d.quiet, ['quiet_id', 'until']) && uuid(d.quiet.quiet_id) && nullable(d.quiet.until, day)
          && (d.quiet.until === null || d.quiet.until >= b.today) && Array.isArray(d.candidates) && d.candidates.length === 0;
      }
      return list(d.candidates, b.limit, c => candidate(c, b))
        && new Set(d.candidates.map(c => c.record_id)).size === d.candidates.length
        && d.candidates.every((c, i) => i === 0 || before(key(d.candidates[i - 1]), key(c)));
    }
    case 'timely.quiet':
      return plain(d, ['quiet', 'created']) && typeof d.created === 'boolean' && quietDoc(d.quiet)
        && d.quiet.quiet_id === b.quiet_id && d.quiet.about_record_id === b.about_record_id && d.quiet.until === b.until
        && d.quiet.state === 'on' && [b.said_record_id, null].includes(d.quiet.said_record_id);
    case 'timely.lift':
      return plain(d, ['quiet', 'changed']) && typeof d.changed === 'boolean' && quietDoc(d.quiet)
        && d.quiet.quiet_id === b.quiet_id && d.quiet.state === 'lifted' && d.quiet.lifted_by_record_id === b.said_record_id;
    default:
      return plain(d, ['quiets']) && list(d.quiets, TIMELY_LIMITS.quiets_max, quietDoc)
        && new Set(d.quiets.map(q => q.quiet_id)).size === d.quiets.length
        && d.quiets.every((q, i) => i === 0 || d.quiets[i - 1].set_at > q.set_at
          || (d.quiets[i - 1].set_at === q.set_at && d.quiets[i - 1].quiet_id < q.quiet_id));
  }
}
