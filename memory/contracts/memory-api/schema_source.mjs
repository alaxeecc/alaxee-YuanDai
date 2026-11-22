#!/usr/bin/env node
/** Authoring source for a future cloud API, NOT a server or migration. */
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

export const VERSION = '0.1';
export const SCHEMA_ID = 'urn:alaxee:memory-api:0.1';
export const MAX_INTEGER = Number.MAX_SAFE_INTEGER;
export const DOMAINS = ['personal', 'project', 'agent_model', 'device', 'engineering', 'tool', 'task', 'relation'];
export const KINDS = ['fact', 'preference', 'episode', 'decision', 'experience', 'task_state', 'relation'];
export const BASES = ['unknown', 'inferred', 'user_stated', 'user_confirmed', 'observed', 'tool_verified', 'externally_verified'];
export const STATES = ['candidate', 'active', 'superseded', 'deprecated', 'rejected'];
export const ERROR_CODES = ['INVALID_REQUEST', 'UNSUPPORTED_VERSION', 'UNAUTHENTICATED', 'FORBIDDEN', 'NOT_FOUND',
  'VERSION_CONFLICT', 'IDEMPOTENCY_CONFLICT', 'IDEMPOTENCY_EXPIRED', 'STALE_CURSOR', 'BUSY', 'UNAVAILABLE', 'INTEGRITY_ERROR'];
export const OPERATIONS = [
  ['knowledge.get', 'Get', false, false],
  ['knowledge.search', 'Search', false, false],
  ['knowledge.history', 'History', false, false],
  ['knowledge.propose', 'Propose', true, false],
  ['knowledge.revise', 'Revise', true, true],
  ['knowledge.review', 'Review', true, true],
  ['knowledge.deprecate', 'Deprecate', true, true],
  ['knowledge.delete', 'Delete', true, true],
  ['consent.revoke', 'Revoke', true, true],
  ['source.pause', 'Pause', true, true],
  ['operation.get', 'Operation', false, false],
];
const ref = name => ({ $ref: `#/$defs/${name}` });
const constant = value => ({ const: value });
const text = (maxLength, minLength = 1) => ({ type: 'string', minLength, maxLength, pattern: '\\S' });
const enumeration = values => ({ type: 'string', enum: values });
const nullable = schema => ({ anyOf: [schema, { type: 'null' }] });
const array = (items, maxItems = 100, minItems = 0) => ({ type: 'array', items, minItems, maxItems, uniqueItems: true });
const object = (properties, required = Object.keys(properties), extra = {}) => ({
  type: 'object', properties, required, additionalProperties: false, ...extra,
});
const conditional = (field, values, then) => ({
  if: { type: 'object', properties: { [field]: enumeration(values) }, required: [field] },
  then: { type: 'object', properties: then },
});

export function buildSchema() {
  const d = {};
  d.Id = { type: 'string', format: 'uuid', pattern: '^[0-9a-f-]{36}$', minLength: 36, maxLength: 36 };
  d.Version = { type: 'integer', minimum: 1, maximum: MAX_INTEGER };
  d.ExpectedVersion = { type: 'integer', minimum: 1, maximum: MAX_INTEGER - 1 };
  d.Utc = { type: 'string', format: 'date-time', pattern: '^\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:[0-5]\\d(?:\\.\\d{3})?Z$' };
  d.Cursor = { type: 'string', minLength: 16, maxLength: 2048, pattern: '^[A-Za-z0-9_-]+$' };
  d.IdempotencyKey = { type: 'string', minLength: 16, maxLength: 128, pattern: '^[A-Za-z0-9_-]+$' };
  d.Json = { anyOf: [
    { type: 'null' }, { type: 'boolean' }, { type: 'string', maxLength: 16384 },
    { type: 'integer', minimum: -MAX_INTEGER, maximum: MAX_INTEGER },
    { type: 'number', not: { type: 'integer' } },
    { type: 'array', maxItems: 128, items: ref('Json') },
    { type: 'object', maxProperties: 128, additionalProperties: ref('Json') },
  ] };
  d.Scope = { oneOf: [object({ kind: constant('user') }), object({
    kind: constant('restricted'), project_id: ref('Id'), device_id: ref('Id'), task_id: ref('Id'),
    agent_id: ref('Id'), model_id: ref('Id'), tool_id: ref('Id'),
  }, ['kind'], { minProperties: 2 })] };
  d.Context = object({
    purpose: enumeration(['development', 'research', 'personal', 'maintenance']),
    scope: ref('Scope'), destination_id: ref('Id'),
  });
  d.VersionRef = object({ id: ref('Id'), version: ref('Version') });
  d.Page = object({ limit: { type: 'integer', minimum: 1, maximum: 100 }, cursor: nullable(ref('Cursor')) });
  d.Filter = object({
    domains: array(enumeration(DOMAINS), DOMAINS.length, 1), kinds: array(enumeration(KINDS), KINDS.length, 1),
    states: array(enumeration(STATES), STATES.length, 1),
  }, []);
  d.Extensions = { type: 'object', maxProperties: 16,
    propertyNames: { pattern: '^[a-z][a-z0-9_]{0,31}:[a-z][a-z0-9_]{0,31}$' }, additionalProperties: ref('Json') };
  d.Draft = object({
    domain: enumeration(DOMAINS), kind: enumeration(KINDS), title: text(200), payload: ref('Json'), scope: ref('Scope'),
    source_refs: array(ref('VersionRef')), claimed_basis: enumeration(['unknown', 'inferred', 'user_stated', 'observed']),
    observed_at: nullable(ref('Utc')), valid_from: nullable(ref('Utc')), valid_until: nullable(ref('Utc')),
    extensions: ref('Extensions'),
  }, ['domain', 'kind', 'title', 'payload', 'scope', 'source_refs', 'claimed_basis', 'observed_at', 'valid_from', 'valid_until']);
  d.Record = object({
    record_id: ref('Id'), owner_id: ref('Id'), revision_id: ref('Id'), version: ref('Version'),
    domain: enumeration(DOMAINS), kind: enumeration(KINDS), title: text(200), payload: ref('Json'), scope: ref('Scope'),
    sensitivity: enumeration(['standard', 'sensitive', 'restricted']),
    source_refs: array(ref('VersionRef')), evidence_refs: array(ref('VersionRef')), assertion_basis: enumeration(BASES),
    lifecycle_state: enumeration(STATES), created_at: ref('Utc'), updated_at: ref('Utc'),
    observed_at: nullable(ref('Utc')), valid_from: nullable(ref('Utc')), valid_until: nullable(ref('Utc')),
    verification_at: nullable(ref('Utc')), extensions: ref('Extensions'),
  }, ['record_id', 'owner_id', 'revision_id', 'version', 'domain', 'kind', 'title', 'payload', 'scope', 'sensitivity',
    'source_refs', 'evidence_refs', 'assertion_basis', 'lifecycle_state', 'created_at', 'updated_at',
    'observed_at', 'valid_from', 'valid_until', 'verification_at'], {
    allOf: [
      { ...conditional('assertion_basis', ['tool_verified', 'externally_verified'], {
        verification_at: ref('Utc'), evidence_refs: array(ref('VersionRef'), 100, 1),
      }), else: { type: 'object', properties: { verification_at: { type: 'null' } } } },
      conditional('assertion_basis', ['user_confirmed'], { evidence_refs: array(ref('VersionRef'), 100, 1) }),
    ],
  });
  d.GetBody = object({ record_id: ref('Id') });
  d.SearchBody = object({ query: text(512), filter: ref('Filter'), page: ref('Page') });
  d.HistoryBody = object({ record_id: ref('Id'), page: ref('Page') });
  d.ProposeBody = object({ record: ref('Draft') });
  d.ReviseBody = object({ record_id: ref('Id'), expected_version: ref('ExpectedVersion'), record: ref('Draft'),
    reason_code: enumeration(['correction', 'new_information', 'scope_change']) });
  d.ReviewBody = object({ record_id: ref('Id'), expected_version: ref('ExpectedVersion'), decision: enumeration(['confirm', 'reject']) });
  d.DeprecateBody = object({ record_id: ref('Id'), expected_version: ref('ExpectedVersion'), reason_code: enumeration(['obsolete', 'expired', 'user_request']) });
  d.DeleteBody = object({ record_id: ref('Id'), expected_version: ref('ExpectedVersion') });
  d.RevokeBody = object({ grant_id: ref('Id'), expected_version: ref('ExpectedVersion') });
  d.PauseBody = object({ connection_id: ref('Id'), expected_version: ref('ExpectedVersion') });
  d.OperationBody = object({ operation_id: ref('Id') });
  d.GetData = object({ item: ref('Record') });
  d.SearchData = object({ items: array(ref('Record')), next_cursor: nullable(ref('Cursor')) });
  d.HistoryData = object({ record_id: ref('Id'), revisions: array(ref('Record')), next_cursor: nullable(ref('Cursor')) });
  const receipt = (outcomes, states) => object({ record_id: ref('Id'), revision_id: ref('Id'), version: ref('Version'),
    outcome: enumeration(outcomes), lifecycle_state: enumeration(states) });
  d.ProposeData = receipt(['created'], ['candidate']);
  d.ProposeData.properties.version = constant(1);
  d.ReviseData = { ...receipt(['revised', 'unchanged'], ['candidate', 'active', 'deprecated']),
    allOf: [conditional('outcome', ['revised'], { lifecycle_state: constant('candidate') })] };
  d.ReviewData = { ...receipt(['confirmed', 'rejected'], ['active', 'rejected']), allOf: [
    conditional('outcome', ['confirmed'], { lifecycle_state: constant('active') }),
    conditional('outcome', ['rejected'], { lifecycle_state: constant('rejected') }),
  ] };
  d.DeprecateData = receipt(['deprecated', 'unchanged'], ['deprecated']);
  d.DeleteData = object({ record_id: ref('Id'), operation_id: ref('Id'), resource_version: ref('Version'),
    state: constant('accepted'), access_effect: constant('blocked') });
  d.RevokeData = object({ grant_id: ref('Id'), version: ref('Version'), outcome: enumeration(['revoked', 'unchanged']), access_effect: constant('revoked') });
  d.PauseData = object({ connection_id: ref('Id'), version: ref('Version'), outcome: enumeration(['paused', 'unchanged']), capture_effect: constant('stopped') });
  d.OperationData = object({
    operation_id: ref('Id'), kind: constant('knowledge.delete'), state: enumeration(['pending', 'running', 'succeeded', 'partial', 'failed']),
    phase: enumeration(['access_fenced', 'live_purged', 'backup_pending', 'complete']), access_effect: constant('blocked'),
    backup_status: enumeration(['not_assessed', 'pending', 'expired', 'not_present']),
    external_copy_status: enumeration(['not_assessed', 'not_recallable']),
    completion_scope: constant('managed_online_and_expired_backups'),
  }, undefined, { allOf: [
    conditional('state', ['succeeded'], { phase: constant('complete'), backup_status: enumeration(['expired', 'not_present']) }),
    conditional('phase', ['complete'], { state: constant('succeeded'), backup_status: enumeration(['expired', 'not_present']) }),
  ] });
  for (const [name, label, mutation] of OPERATIONS) {
    d[`${label}Request`] = object({
      api_version: constant(VERSION), request_id: ref('Id'), operation: constant(name), context: ref('Context'), body: ref(`${label}Body`),
      ...(mutation ? { idempotency_key: ref('IdempotencyKey') } : {}),
    });
    d[`${label}Response`] = object({
      api_version: constant(VERSION), request_id: ref('Id'), operation: constant(name), status: constant('ok'),
      policy_version: ref('Version'), data: ref(`${label}Data`),
    });
  }
  d.ErrorResponse = object({
    api_version: constant(VERSION), request_id: nullable(ref('Id')), operation: { type: ['string', 'null'], enum: [...OPERATIONS.map(o => o[0]), null] },
    status: constant('error'), error: object({ code: enumeration(ERROR_CODES), retryable: { type: 'boolean' } }, undefined, {
      allOf: [{ ...conditional('code', ['BUSY', 'UNAVAILABLE'], { retryable: constant(true) }),
        else: { type: 'object', properties: { retryable: constant(false) } } }],
    }),
  });
  d.Request = { oneOf: OPERATIONS.map(([,label]) => ref(`${label}Request`)) };
  d.Response = { oneOf: [...OPERATIONS.map(([,label]) => ref(`${label}Response`)), ref('ErrorResponse')] };
  return { $schema: 'https://json-schema.org/draft/2020-12/schema', $id: SCHEMA_ID,
    title: 'ALAXEE future cloud Memory API 0.1 — contract, not a deployed service',
    anyOf: [ref('Request'), ref('Response')], $defs: d };
}

export function buildManifest() {
  const commonErrors = ['INVALID_REQUEST', 'UNSUPPORTED_VERSION', 'UNAUTHENTICATED', 'FORBIDDEN', 'NOT_FOUND', 'UNAVAILABLE', 'INTEGRITY_ERROR'];
  return { api_version: VERSION, schema_id: SCHEMA_ID,
    transport: { method: 'POST', path: '/memory/v0.1/dispatch', content_type: 'application/json',
      authenticated_actor_required: true, request_bytes_max: 262144, response_bytes_max: 1048576 },
    error_http_status: { INVALID_REQUEST: 400, UNSUPPORTED_VERSION: 400, UNAUTHENTICATED: 401, FORBIDDEN: 403,
      NOT_FOUND: 404, VERSION_CONFLICT: 409, IDEMPOTENCY_CONFLICT: 409, IDEMPOTENCY_EXPIRED: 409,
      STALE_CURSOR: 409, BUSY: 503, UNAVAILABLE: 503, INTEGRITY_ERROR: 500 },
    operations: Object.fromEntries(OPERATIONS.map(([name,label,mutation,expected]) => [name, {
      request: `${label}Request`, response: `${label}Response`, mutation, expected_version: expected,
      success_http_status: name === 'knowledge.delete' ? 202 : 200,
      error_codes: [...commonErrors, ...(mutation ? ['IDEMPOTENCY_CONFLICT','IDEMPOTENCY_EXPIRED','BUSY'] : []),
        ...(expected ? ['VERSION_CONFLICT'] : []), ...(['knowledge.search','knowledge.history'].includes(name) ? ['STALE_CURSOR'] : [])],
    }])) };
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  const mode = process.argv[2];
  if (process.argv.length !== 3 || !['--write', '--check'].includes(mode)) {
    console.error('Usage: node contracts/memory-api/schema_source.mjs --write|--check'); process.exitCode = 2;
  } else {
    for (const [name, value] of [['schema.json', buildSchema()], ['operations.json', buildManifest()]]) {
      const url = new URL(`./v0.1/${name}`, import.meta.url);
      const expected = JSON.stringify(value, null, 2) + '\n';
      if (mode === '--write') { mkdirSync(fileURLToPath(new URL('./v0.1/', import.meta.url)), { recursive: true }); writeFileSync(url, expected); }
      else if (readFileSync(url, 'utf8') !== expected) throw new Error('Generated contract drift: ' + name);
    }
    console.log(mode === '--write' ? 'Generated the two fixed public contract artifacts.' : 'Contract artifacts match their authoring source.');
  }
}
