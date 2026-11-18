/**
 * Pure projection for trusted, current service snapshots and disclosure decisions.
 * A view is data, NOT an access ticket. No authentication, consent verification, storage or transport.
 */
import { readFileSync } from 'node:fs';
import Ajv2020 from 'ajv/dist/2020.js';
import addFormats from 'ajv-formats';
import { evaluateConstraints } from '../provenance/evaluate.mjs';

const schemas = ['../v0.1/schema.json', '../provenance/schema.json', './schema.json']
  .map(p => JSON.parse(readFileSync(new URL(p, import.meta.url), 'utf8')));
const ajv = new Ajv2020({ strict: true, allErrors: false, coerceTypes: false, useDefaults: false, removeAdditional: false });
addFormats(ajv, { mode: 'full' });
for (const s of schemas) ajv.addSchema(s);
const schemaId = 'urn:alaxee:knowledge-view:0.1';
const shapeInput = ajv.compile({ $ref: schemaId + '#/$defs/ProjectionInput' });
const shapeView = ajv.compile({ $ref: schemaId + '#/$defs/KnowledgeView' });
export const LIMITS = Object.freeze({ bytes: 1048576, nodes: 20000, depth: 32 });
const fail = code => ({ valid: false, code, authorization_granted: false });
const blocked = code => ({ valid: true, disposition: 'blocked', code, authorization_granted: false });
const sameRef = (a, b) => a.id === b.id && a.version === b.version;
const key = ref => `${ref.id}:${ref.version}`;
const stamp = value => Date.parse(value);
const stop = code => { throw Object.assign(new Error(code), { viewCode: code }); };

// Deliberately local to this unit: no change to frozen PI-1.8 inputs or its report.
// Parsed ordinary JSON only, not a hostile-Proxy/global-prototype or raw-byte parser sandbox.
function snapshotJson(input) {
  let nodes = 0;
  const ancestors = new Set(), stringOK = s => !s.includes('\u0000') && s.isWellFormed();
  function clone(v, depth) {
    if (++nodes > LIMITS.nodes || depth > LIMITS.depth) stop('LIMIT_EXCEEDED');
    if (v === null || typeof v === 'boolean') return v;
    if (typeof v === 'string') {
      if (!stringOK(v)) stop('JSON_VALUE_INVALID');
      if (v.length > LIMITS.bytes) stop('LIMIT_EXCEEDED');
      return v;
    }
    if (typeof v === 'number') {
      if (!Number.isFinite(v) || (Number.isInteger(v) && !Number.isSafeInteger(v))) stop('JSON_VALUE_INVALID');
      return v;
    }
    if (typeof v !== 'object' || ancestors.has(v)) stop('JSON_VALUE_INVALID');
    const array = Array.isArray(v), prototype = Object.getPrototypeOf(v);
    if (array ? prototype !== Array.prototype : ![Object.prototype, null].includes(prototype)) stop('JSON_VALUE_INVALID');
    if (Object.getOwnPropertySymbols(v).length) stop('JSON_VALUE_INVALID');
    if (array && v.length > LIMITS.nodes) stop('LIMIT_EXCEEDED');
    const entries = Object.entries(Object.getOwnPropertyDescriptors(v));
    if (entries.length > LIMITS.nodes) stop('LIMIT_EXCEEDED');
    if (array && (entries.length !== v.length + 1 || entries.some(([k]) => k !== 'length' && !/^(0|[1-9]\d*)$/.test(k)))) stop('JSON_VALUE_INVALID');
    const out = array ? [] : {}; ancestors.add(v);
    for (const [k, p] of entries) {
      if (array && k === 'length') continue;
      if (!stringOK(k) || !p.enumerable || 'get' in p || 'set' in p) stop('JSON_VALUE_INVALID');
      Object.defineProperty(out, k, { value: clone(p.value, depth + 1), enumerable: true, configurable: true, writable: true });
    }
    ancestors.delete(v); return out;
  }
  const value = clone(input, 0);
  if (Buffer.byteLength(JSON.stringify(value), 'utf8') > LIMITS.bytes) stop('LIMIT_EXCEEDED');
  return value;
}
const diagnosticCodes = new Set(['LIMIT_EXCEEDED', 'JSON_VALUE_INVALID', 'RELEASE_BINDING_INVALID', 'REFERENCE_SET_INVALID', 'DUPLICATE_REFERENCE']);
const diagnostic = e => fail(diagnosticCodes.has(e?.viewCode) ? e.viewCode : 'SNAPSHOT_INVALID');

function referenceBindings(refs, decisions) {
  if (new Set(decisions.map(d => key(d.ref))).size !== decisions.length) stop('DUPLICATE_REFERENCE');
  if (refs.length !== decisions.length || refs.some(ref => !decisions.some(d => sameRef(d.ref, ref)))) stop('REFERENCE_SET_INVALID');
}
function releaseBindings(value) {
  const { assessment: a, release: p } = value, r = a.snapshot.record;
  if (p.owner_id !== r.owner_id || !sameRef(p.record_ref, { id: r.record_id, version: r.version })
    || p.revision_id !== r.revision_id || p.assessed_at !== a.at) stop('RELEASE_BINDING_INVALID');
  referenceBindings(r.source_refs, p.source_metadata); referenceBindings(r.evidence_refs, p.evidence_metadata);
}
function consistentView(v) {
  const r = v.record, p = v.provenance, at = stamp(v.assessed_at);
  if (r.lifecycle_state !== 'active' || stamp(r.created_at) > stamp(r.updated_at) || stamp(r.updated_at) > at
    || (r.verification_at !== null && stamp(r.verification_at) > stamp(r.updated_at))
    || (r.valid_from !== null && at < stamp(r.valid_from)) || (r.valid_until !== null && at >= stamp(r.valid_until))
    || (r.valid_from !== null && r.valid_until !== null && stamp(r.valid_from) >= stamp(r.valid_until))
    || (v.recheck_at !== null && stamp(v.recheck_at) <= at)
    || (r.valid_until !== null && (v.recheck_at === null || stamp(v.recheck_at) > stamp(r.valid_until)))
    || (r.kind === 'task_state' && p.retention_class !== 'temporary')) return false;
  if (p.source_state === 'recheckable') return r.source_refs.length > 0 && p.support.kind === 'sources';
  if ((p.source_state === 'none') !== (r.source_refs.length === 0)) return false;
  return p.support.kind === 'independent_user_review' && r.assertion_basis === 'user_confirmed'
    && r.evidence_refs.some(ref => sameRef(ref, p.support.evidence_ref));
}

/** Standalone DTO syntax/self-consistency only; never verifies current authority, references or facts. */
export function validateKnowledgeView(input) {
  try {
    const value = snapshotJson(input);
    if (!shapeView(value)) return fail('SCHEMA_INVALID');
    return consistentView(value) ? { valid: true, authorization_granted: false } : fail('VIEW_INCONSISTENT');
  } catch (e) { return diagnostic(e); }
}

/** Not an endpoint: release is assembled by a trusted same-request policy service, never a client claim. */
export function projectKnowledgeView(input) {
  let value;
  try {
    value = snapshotJson(input);
    if (!shapeInput(value)) return fail('SCHEMA_INVALID');
    releaseBindings(value);
  } catch (e) { return diagnostic(e); }
  const p = value.release;
  if (p.record_read !== 'permitted' || p.source_metadata.some(d => d.decision !== 'permitted')
    || p.evidence_metadata.some(d => d.decision !== 'permitted')) return blocked('RELEASE_BLOCKED');
  // Always recompute; no caller-supplied old "satisfied" result or prior view can replace this gate.
  const constraints = evaluateConstraints(value.assessment);
  if (!constraints.valid) return fail('CONSTRAINT_SNAPSHOT_INVALID');
  if (constraints.constraints !== 'satisfied') return blocked('CONSTRAINTS_UNAVAILABLE');
  const m = value.assessment.snapshot;
  const view = {
    view_contract: 'alaxee.knowledge-view', view_version: '0.1', assessed_at: value.assessment.at, recheck_at: constraints.recheck_at,
    record: m.record,
    provenance: {
      retention_class: m.retention_class, source_state: constraints.source_state,
      support: constraints.source_state === 'recheckable' ? { kind: 'sources' }
        : { kind: 'independent_user_review', evidence_ref: m.independent_confirmation.evidence_ref },
    },
  };
  const checked = validateKnowledgeView(view);
  if (!checked.valid) return fail('VIEW_INCONSISTENT');
  return { valid: true, disposition: 'projected', authorization_granted: false, view };
}
