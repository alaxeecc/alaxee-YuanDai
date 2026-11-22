#!/usr/bin/env node
/** Offline JSON contract validation only. No HTTP, credentials, DB or memory root. */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import Ajv2020 from 'ajv/dist/2020.js';
import addFormats from 'ajv-formats';

const schema = JSON.parse(readFileSync(new URL('./v0.1/schema.json', import.meta.url), 'utf8'));
export const manifest = JSON.parse(readFileSync(new URL('./v0.1/operations.json', import.meta.url), 'utf8'));
const ajv = new Ajv2020({ strict: true, allErrors: false, validateFormats: true,
  coerceTypes: false, useDefaults: false, removeAdditional: false });
addFormats(ajv, { mode: 'full' });
ajv.addSchema(schema);
const validators = Object.fromEntries(['Request', 'Response'].map(name => [name,
  ajv.compile({ $ref: `${schema.$id}#/$defs/${name}` })]));
const ok = Object.freeze({ valid: true });
const fail = code => ({ valid: false, code });
const MAX_NODES = 20000;
const MAX_DEPTH = 32;

// Guard JS callers as well as JSON fixtures, without evaluating getters/toJSON.
// Raw JSON parsing (duplicate keys, lossless number lexemes) is NOT implemented.
function preflight(value, byteLimit) {
  let nodes = 0;
  const ancestors = new Set();
  const stringOK = s => !s.includes('\u0000') && s.isWellFormed();
  function walk(v, depth) {
    if (++nodes > MAX_NODES || depth > MAX_DEPTH) return 'LIMIT_EXCEEDED';
    if (v === null || typeof v === 'boolean') return null;
    if (typeof v === 'string') return stringOK(v) ? null : 'JSON_VALUE_INVALID';
    if (typeof v === 'number') return Number.isFinite(v) ? null : 'JSON_VALUE_INVALID';
    if (typeof v !== 'object' || ancestors.has(v)) return 'JSON_VALUE_INVALID';
    if (!Array.isArray(v) && ![Object.prototype, null].includes(Object.getPrototypeOf(v))) return 'JSON_VALUE_INVALID';
    if (Object.getOwnPropertySymbols(v).length) return 'JSON_VALUE_INVALID';
    const descriptors = Object.getOwnPropertyDescriptors(v);
    const entries = Object.entries(descriptors);
    if (entries.some(([,p]) => 'get' in p || 'set' in p)) return 'JSON_VALUE_INVALID';
    if (Array.isArray(v) && (entries.length !== v.length + 1 || entries.some(([key]) => key !== 'length' && !/^(0|[1-9]\d*)$/.test(key)))) {
      return 'JSON_VALUE_INVALID';
    }
    ancestors.add(v);
    for (const [key, p] of entries) {
      if (Array.isArray(v) && key === 'length') continue;
      if (!p.enumerable || !stringOK(key)) return 'JSON_VALUE_INVALID';
      const error = walk(p.value, depth + 1);
      if (error) return error;
    }
    ancestors.delete(v);
    return null;
  }
  const error = walk(value, 0);
  if (error) return error;
  return Buffer.byteLength(JSON.stringify(value), 'utf8') > byteLimit ? 'LIMIT_EXCEEDED' : null;
}
function validRange(v) {
  return v.valid_from === null || v.valid_until === null || Date.parse(v.valid_from) < Date.parse(v.valid_until);
}
function validRecord(v) {
  return validRange(v) && Date.parse(v.created_at) <= Date.parse(v.updated_at)
    && (v.verification_at === null || Date.parse(v.verification_at) <= Date.parse(v.updated_at));
}
function uniqueRecords(items) {
  return new Set(items.map(v => v.record_id)).size === items.length
    && new Set(items.map(v => v.revision_id)).size === items.length;
}
function semanticRequest(v) {
  return !['knowledge.propose', 'knowledge.revise'].includes(v.operation) || validRange(v.body.record);
}
function semanticResponse(v) {
  if (v.status === 'error') return v.operation === null || manifest.operations[v.operation].error_codes.includes(v.error.code);
  const d = v.data;
  if (v.operation === 'knowledge.get') return validRecord(d.item);
  if (v.operation === 'knowledge.search') {
    return d.items.every(validRecord) && uniqueRecords(d.items) && (!d.next_cursor || d.items.length > 0)
      && d.items.every((v, i, a) => !i || a[i - 1].record_id < v.record_id);
  }
  if (v.operation === 'knowledge.history') {
    return d.revisions.every(validRecord) && (!d.next_cursor || d.revisions.length > 0)
      && new Set(d.revisions.map(v => v.revision_id)).size === d.revisions.length
      && d.revisions.every((v, i, a) => v.record_id === d.record_id && (!i || (a[i-1].version < v.version && a[0].owner_id === v.owner_id)));
  }
  return true;
}
function validate(direction, value) {
  const error = preflight(value, direction === 'Request' ? manifest.transport.request_bytes_max : manifest.transport.response_bytes_max);
  if (error) return fail(error);
  if (!validators[direction](value)) return fail('SCHEMA_INVALID');
  if (!(direction === 'Request' ? semanticRequest(value) : semanticResponse(value))) return fail('SEMANTIC_INVALID');
  return ok;
}
export const validateRequest = value => validate('Request', value);
export const validateResponse = value => validate('Response', value);

export function validateExchange(request, response) {
  const r = validateRequest(request);
  if (!r.valid) return r;
  const s = validateResponse(response);
  if (!s.valid) return s;
  if (request.request_id !== response.request_id || request.operation !== response.operation) return fail('EXCHANGE_INVALID');
  const op = manifest.operations[request.operation];
  if (response.status === 'error') return op.error_codes.includes(response.error.code) ? ok : fail('EXCHANGE_INVALID');
  const b = request.body, d = response.data;
  if (request.operation === 'knowledge.get' && d.item.record_id !== b.record_id) return fail('EXCHANGE_INVALID');
  if (request.operation === 'knowledge.history' && d.record_id !== b.record_id) return fail('EXCHANGE_INVALID');
  if (['knowledge.search', 'knowledge.history'].includes(request.operation)) {
    const items = d.items ?? d.revisions;
    if (items.length > b.page.limit) return fail('EXCHANGE_INVALID');
    if (request.operation === 'knowledge.search') {
      const f = b.filter;
      if (items.some(i => !i.title.includes(b.query) || (f.domains && !f.domains.includes(i.domain)) || (f.kinds && !f.kinds.includes(i.kind))
        || !(f.states ?? ['active']).includes(i.lifecycle_state))) return fail('EXCHANGE_INVALID');
    }
  }
  if (op.expected_version) {
    const target = request.operation === 'consent.revoke' ? 'grant_id' : request.operation === 'source.pause' ? 'connection_id' : 'record_id';
    if (b[target] !== d[target]) return fail('EXCHANGE_INVALID');
    const version = d.resource_version ?? d.version;
    if (version !== b.expected_version + (d.outcome === 'unchanged' ? 0 : 1)) return fail('EXCHANGE_INVALID');
  }
  if (request.operation === 'knowledge.review' && d.outcome !== (b.decision === 'confirm' ? 'confirmed' : 'rejected')) return fail('EXCHANGE_INVALID');
  if (request.operation === 'operation.get' && b.operation_id !== d.operation_id) return fail('EXCHANGE_INVALID');
  return ok;
}

const fixtureKeys = ['id', 'type', 'expect', 'error', 'value'];
function suiteError(code) { throw Object.assign(new Error(code), { code }); }
function requireFixtureEnvelope(c) {
  if (!c || typeof c !== 'object' || Array.isArray(c) || Object.keys(c).length !== fixtureKeys.length
    || !fixtureKeys.every(k => Object.hasOwn(c,k)) || typeof c.id !== 'string' || !/^[a-z][a-z0-9_-]{2,79}$/.test(c.id)
    || !['request','response','exchange'].includes(c.type) || !['valid','invalid'].includes(c.expect)
    || (c.expect === 'valid' ? c.error !== null : !['SCHEMA_INVALID','SEMANTIC_INVALID','EXCHANGE_INVALID','JSON_VALUE_INVALID','LIMIT_EXCEEDED'].includes(c.error))) {
    suiteError('FIXTURE_ENVELOPE_INVALID');
  }
  if (c.type === 'exchange' && (!c.value || typeof c.value !== 'object'
    || Object.keys(c.value).sort().join(',') !== 'request,response')) suiteError('FIXTURE_ENVELOPE_INVALID');
}
export function readFixtureCases(path) {
  const lines = readFileSync(path, 'utf8').split(/\r?\n/).filter(line => line.trim());
  if (!lines.length) suiteError('EMPTY_FIXTURE_SUITE');
  const cases = lines.map(line => {
    let c;
    try { c = JSON.parse(line); } catch { suiteError('FIXTURE_PARSE_ERROR'); }
    requireFixtureEnvelope(c);
    return c;
  });
  if (new Set(cases.map(c => c.id)).size !== cases.length) suiteError('DUPLICATE_CASE_ID');
  return cases;
}
export function runFixtureSuite(cases) {
  if (!Array.isArray(cases) || !cases.length) suiteError('EMPTY_FIXTURE_SUITE');
  for (const c of cases) requireFixtureEnvelope(c);
  if (new Set(cases.map(c => c.id)).size !== cases.length) suiteError('DUPLICATE_CASE_ID');
  const summary = { unit: 'synthetic_contract_cases', total: cases.length, valid: 0, invalid: 0, passed: 0, skipped: 0, by_type: {}, by_rejection: {} };
  for (const c of cases) {
    const actual = c.type === 'request' ? validateRequest(c.value) : c.type === 'response' ? validateResponse(c.value)
      : validateExchange(c.value.request, c.value.response);
    if (actual.valid !== (c.expect === 'valid') || (!actual.valid && actual.code !== c.error)) suiteError('FIXTURE_EXPECTATION_MISMATCH');
    summary[c.expect]++;
    summary.by_type[c.type] = (summary.by_type[c.type] ?? 0) + 1;
    if (!actual.valid) summary.by_rejection[actual.code] = (summary.by_rejection[actual.code] ?? 0) + 1;
    summary.passed++;
  }
  if (!summary.valid || !summary.invalid) suiteError('FIXTURE_POLARITY_MISSING');
  return summary;
}
if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  try {
    let path = new URL('./v0.1/cases.jsonl', import.meta.url);
    if (process.argv.length === 4 && process.argv[2] === '--cases') path = resolve(process.argv[3]);
    else if (process.argv.length !== 2) suiteError('USAGE_ERROR');
    console.log(JSON.stringify(runFixtureSuite(readFixtureCases(path))));
  } catch (error) {
    // No fixture bodies, arbitrary exception text or filesystem paths in diagnostics.
    const code = ['EMPTY_FIXTURE_SUITE','FIXTURE_PARSE_ERROR','FIXTURE_ENVELOPE_INVALID','DUPLICATE_CASE_ID',
      'FIXTURE_EXPECTATION_MISMATCH','FIXTURE_POLARITY_MISSING','USAGE_ERROR'].includes(error.code) ? error.code : 'VALIDATION_RUNNER_ERROR';
    console.error(JSON.stringify({ status: 'failed', code })); process.exitCode = 1;
  }
}
