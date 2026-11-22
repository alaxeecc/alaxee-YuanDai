/**
 * Local surface 'meaning-local.3' ("find a memory by what it means, not by its exact words"), OUTSIDE Memory API 0.1.
 * Strict request decoding and exchange validation for the meaning backend. Not a contract, schema or public API.
 * Requests carry only numbers computed on the user's own device (services/meaning-embedder); never a query's words.
 * The numbers travel as ONE text of 6-decimal numbers ("0.016801,-0.059112,..."): the shared strict JSON decoder (a
 * fixed contract) caps arrays at 128 entries, and a text of fixed-precision decimals is exact and easy to bound.
 * Replies carry only ids, versions, scores, standing (basis/negated) and tone (how the user meant it): facts the user
 * set, not relevance verdicts; never stored numbers.
 */
import { decodeRawJson } from '../../contracts/memory-api/raw-json/decode.mjs';
import { validateRequest } from '../../contracts/memory-api/validate.mjs';

export const MEANING_VERSION = 'meaning-local.3';
/** Whether a memory may serve as a basis ('negated': the user negated it; still found, never hidden). */
export const MEANING_STANDINGS = Object.freeze(['basis', 'negated']);
/** How it was meant ('plain' unless marked; only your own words make it 'joke'/'earnest'; a partner sense stays 'maybe_joke'). */
export const MEANING_TONES = Object.freeze(['plain', 'joke', 'earnest', 'maybe_joke']);
/** Whose it is (soft_use_of_guess): the 0.1 record's own words. 'inferred' is an AI guess, even once confirmed: never your words. */
export const MEANING_SOURCES = Object.freeze(['user_stated', 'inferred', 'observed', 'unknown']);
export const MEANING_OPERATIONS = Object.freeze(['meaning.index', 'meaning.search']);
export const MEANING_ERRORS = Object.freeze(['INVALID_REQUEST', 'UNAUTHENTICATED', 'FORBIDDEN', 'NOT_FOUND',
  'VERSION_CONFLICT', 'UNAVAILABLE', 'INTEGRITY_ERROR']);
export const MEANING_LIMITS = Object.freeze({ request_bytes: 32768, dims_max: 1536, search_max: 20 });
const NUMBER = /^-?[01]\.[0-9]{6}$/;
const TEXT = /^-?[01]\.[0-9]{6}(,-?[01]\.[0-9]{6})*$/;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const UTC = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$/;
const MODEL = /^[A-Za-z0-9._@:-]{1,100}$/;
const uuid = v => typeof v === 'string' && UUID.test(v);
const utc = v => typeof v === 'string' && UTC.test(v) && !Number.isNaN(Date.parse(v));
const version = v => Number.isSafeInteger(v) && v >= 1 && v <= 999999999;
function plain(value, required, optional = []) {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    && [Object.prototype, null].includes(Object.getPrototypeOf(value))
    && Reflect.ownKeys(value).every(k => typeof k === 'string' && (required.includes(k) || optional.includes(k))
      && Object.hasOwn(Object.getOwnPropertyDescriptor(value, k), 'value'))
    && required.every(k => Object.hasOwn(value, k));
}
const list = (v, max, each) => Array.isArray(v) && v.length <= max && Reflect.ownKeys(v).length === v.length + 1 && v.every(each);
/** Numbers of a vector as the local text form, or null. Each number is rounded to 6 decimals and written in full. */
export function encodeVector(v) {
  if (!Array.isArray(v) || v.length < 1 || v.length > MEANING_LIMITS.dims_max
    || Reflect.ownKeys(v).length !== v.length + 1) return null;
  const parts = [];
  for (const x of v) {
    if (typeof x !== 'number' || !Number.isFinite(x) || Math.abs(x) > 1) return null;
    const text = x.toFixed(6);
    if (!NUMBER.test(text)) return null;
    parts.push(text);
  }
  return parts.join(',');
}
/** The numbers of a well-formed local text, or null. Exact inverse of encodeVector for 6-decimal numbers. */
export function decodeVector(text) {
  if (typeof text !== 'string' || text.length > MEANING_LIMITS.dims_max * 10 - 1 || !TEXT.test(text)) return null;
  const v = text.split(',').map(Number);
  return v.length <= MEANING_LIMITS.dims_max && v.every(x => Math.abs(x) <= 1) ? v : null;
}
/** A unit-length text of numbers (the database re-checks the model's exact size). */
export function unitVector(text) {
  const v = decodeVector(text);
  if (v === null) return false;
  const squared = v.reduce((s, x) => s + x * x, 0);
  return squared >= 0.98 && squared <= 1.02;
}

export function failure(request, code) {
  return Object.freeze({ version: MEANING_VERSION, request_id: request?.request_id ?? null,
    operation: request?.operation ?? null, status: 'error', error: Object.freeze({ code, retryable: code === 'UNAVAILABLE' }) });
}

export function validateMeaningRequest(r) {
  if (!plain(r, ['version', 'request_id', 'operation', 'context', 'body']) || r.version !== MEANING_VERSION
    || !uuid(r.request_id) || !MEANING_OPERATIONS.includes(r.operation)) return false;
  // The context is checked by the UNCHANGED 0.1 validator, so both surfaces accept exactly the same contexts.
  if (!validateRequest({ api_version: '0.1', request_id: r.request_id, operation: 'knowledge.get', context: r.context,
    body: { record_id: r.request_id } }).valid) return false;
  const b = r.body;
  if (r.operation === 'meaning.index') {
    return plain(b, ['record_id', 'version', 'model_id', 'vector']) && uuid(b.record_id) && version(b.version)
      && typeof b.model_id === 'string' && MODEL.test(b.model_id) && unitVector(b.vector);
  }
  return plain(b, ['model_id', 'vector', 'limit']) && typeof b.model_id === 'string' && MODEL.test(b.model_id)
    && unitVector(b.vector) && Number.isSafeInteger(b.limit) && b.limit >= 1 && b.limit <= MEANING_LIMITS.search_max;
}

/** Pre-authentication decoding: bounded strict JSON, then the local shape. Never reflects fields of a bad request. */
export function decodeMeaningRequest(bytes) {
  if (!(bytes instanceof Uint8Array) || bytes.byteLength > MEANING_LIMITS.request_bytes) return { valid: false, response: failure(null, 'INVALID_REQUEST') };
  const decoded = decodeRawJson(bytes);
  if (!decoded.valid) return { valid: false, response: failure(null, decoded.code === 'DECODE_UNAVAILABLE' ? 'UNAVAILABLE' : 'INVALID_REQUEST') };
  try {
    if (!validateMeaningRequest(decoded.value)) return { valid: false, response: failure(null, 'INVALID_REQUEST') };
  } catch { return { valid: false, response: failure(null, 'UNAVAILABLE') }; }
  return { valid: true, request: decoded.value };
}

const match = m => plain(m, ['record_id', 'version', 'score', 'standing', 'tone', 'source']) && uuid(m.record_id) && version(m.version)
  && MEANING_STANDINGS.includes(m.standing) && MEANING_TONES.includes(m.tone) && MEANING_SOURCES.includes(m.source)
  && typeof m.score === 'number' && Number.isFinite(m.score) && m.score >= -1.0001 && m.score <= 1.0001;

/** The reply must answer THIS request, in this local shape, and say nothing more (in particular: no stored numbers). */
export function validateMeaningExchange(request, reply) {
  if (!plain(reply, ['version', 'request_id', 'operation', 'status'], ['data', 'error']) || reply.version !== MEANING_VERSION) return false;
  if (reply.status === 'error') {
    return plain(reply, ['version', 'request_id', 'operation', 'status', 'error']) && plain(reply.error, ['code', 'retryable'])
      && MEANING_ERRORS.includes(reply.error.code) && reply.error.retryable === (reply.error.code === 'UNAVAILABLE')
      && ((reply.request_id === request.request_id && reply.operation === request.operation)
        || (reply.request_id === null && reply.operation === null && reply.error.code === 'INVALID_REQUEST'));
  }
  if (reply.status !== 'ok' || !plain(reply, ['version', 'request_id', 'operation', 'status', 'data'])
    || reply.request_id !== request.request_id || reply.operation !== request.operation) return false;
  const d = reply.data, b = request.body;
  if (request.operation === 'meaning.search') {
    return plain(d, ['matches']) && list(d.matches, b.limit, match)
      && new Set(d.matches.map(m => m.record_id)).size === d.matches.length
      && d.matches.every((m, i) => i === 0 || d.matches[i - 1].score > m.score
        || (d.matches[i - 1].score === m.score && d.matches[i - 1].record_id < m.record_id));
  }
  return plain(d, ['indexed', 'created']) && typeof d.created === 'boolean'
    && plain(d.indexed, ['record_id', 'version', 'model_id', 'indexed_at']) && d.indexed.record_id === b.record_id
    && d.indexed.version === b.version && d.indexed.model_id === b.model_id && utc(d.indexed.indexed_at);
}
