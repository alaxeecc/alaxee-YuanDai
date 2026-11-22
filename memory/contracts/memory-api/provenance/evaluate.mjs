/**
 * Additional, pure metadata constraints for trusted service-assembled snapshots.
 * No I/O except fixed public schemas; no DB, clock, credentials, content logging, or authorization.
 * A satisfied result NEVER grants access. Callers must authenticate, authorize and revalidate at publication.
 */
import { readFileSync } from 'node:fs';
import Ajv2020 from 'ajv/dist/2020.js';
import addFormats from 'ajv-formats';

const apiSchema = JSON.parse(readFileSync(new URL('../v0.1/schema.json', import.meta.url), 'utf8'));
const schema = JSON.parse(readFileSync(new URL('./schema.json', import.meta.url), 'utf8'));
const ajv = new Ajv2020({ strict: true, allErrors: false, coerceTypes: false, useDefaults: false, removeAdditional: false });
addFormats(ajv, { mode: 'full' });
ajv.addSchema(apiSchema);
const checkShape = ajv.compile(schema);
export const LIMITS = Object.freeze({ bytes: 1048576, nodes: 20000, depth: 32 });
const stamp = value => Date.parse(value);
const key = ref => `${ref.id}:${ref.version}`;
const sameRef = (a, b) => a.id === b.id && a.version === b.version;
const recordRef = record => ({ id: record.record_id, version: record.version });
const target = (kind, ref) => ({ kind, id: ref.id, version: ref.version });
const scopeCovers = (parent, child) => parent.kind === 'user' || (child.kind === 'restricted'
  && Object.keys(parent).every(k => k === 'kind' || parent[k] === child[k]));
const stop = code => { throw Object.assign(new Error(code), { constraintCode: code }); };

// Clone an ordinary JSON value without invoking accessors or toJSON. Not a hostile-Proxy sandbox.
function snapshotJson(value) {
  let nodes = 0;
  const ancestors = new Set();
  const validString = v => !v.includes('\u0000') && v.isWellFormed();
  function clone(v, depth) {
    if (++nodes > LIMITS.nodes || depth > LIMITS.depth) stop('LIMIT_EXCEEDED');
    if (v === null || typeof v === 'boolean') return v;
    if (typeof v === 'string') {
      if (!validString(v)) stop('JSON_VALUE_INVALID');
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
    const props = Object.getOwnPropertyDescriptors(v), entries = Object.entries(props);
    if (entries.length > LIMITS.nodes) stop('LIMIT_EXCEEDED');
    if (array && (entries.length !== v.length + 1 || entries.some(([k]) => k !== 'length' && !/^(0|[1-9]\d*)$/.test(k)))) stop('JSON_VALUE_INVALID');
    // Ajv uniqueItems uses a comparator expecting ordinary JSON object prototypes.
    // Defining own data properties preserves literal __proto__ keys without invoking setters.
    const out = array ? [] : {};
    ancestors.add(v);
    for (const [k, p] of entries) {
      if (array && k === 'length') continue;
      if (!validString(k) || !p.enumerable || 'get' in p || 'set' in p) stop('JSON_VALUE_INVALID');
      Object.defineProperty(out, k, { value: clone(p.value, depth + 1), enumerable: true, writable: true, configurable: true });
    }
    ancestors.delete(v);
    return out;
  }
  const copy = clone(value, 0);
  if (Buffer.byteLength(JSON.stringify(copy), 'utf8') > LIMITS.bytes) stop('LIMIT_EXCEEDED');
  return copy;
}

function windowBinding(w, expected, owner, scope) {
  if (w.owner_id !== owner || w.target.kind !== expected.kind || !sameRef(w.target, expected)) stop('BINDING_INVALID');
  if (!scopeCovers(w.scope, scope)) stop('SCOPE_INVALID');
  if (w.ends_at !== null && stamp(w.starts_at) >= stamp(w.ends_at)) stop('TIME_INVALID');
}
function sourceBindings(s) {
  const t = target('source', s.source_ref);
  windowBinding(s.retention, t, s.owner_id, s.scope);
  windowBinding(s.use, t, s.owner_id, s.scope);
}
function memoryBindings(m) {
  const r = m.record, ref = recordRef(r), t = target('knowledge', ref);
  if ((r.valid_from !== null && r.valid_until !== null && stamp(r.valid_from) >= stamp(r.valid_until))
    || stamp(r.created_at) > stamp(r.updated_at)
    || (r.verification_at !== null && stamp(r.verification_at) > stamp(r.updated_at))) stop('TIME_INVALID');
  windowBinding(m.retention, t, r.owner_id, r.scope);
  windowBinding(m.use, t, r.owner_id, r.scope);
  if (m.retention_class === 'temporary' && m.retention.ends_at === null) stop('TEMPORARY_REQUIRES_DEADLINE');
  if (r.kind === 'task_state' && m.retention_class !== 'temporary') stop('TASK_STATE_REQUIRES_TEMPORARY');
  if (new Set(r.source_refs.map(key)).size !== r.source_refs.length
    || new Set(r.evidence_refs.map(key)).size !== r.evidence_refs.length
    || new Set(m.sources.map(s => key(s.source_ref))).size !== m.sources.length) stop('DUPLICATE_DEPENDENCY');
  if (r.source_refs.length !== m.sources.length
    || r.source_refs.some(ref => !m.sources.some(s => sameRef(s.source_ref, ref)))) stop('SOURCE_SET_MISMATCH');
  for (const s of m.sources) {
    if (s.owner_id !== r.owner_id) stop('BINDING_INVALID');
    sourceBindings(s);
  }
  const c = m.independent_confirmation;
  if (c !== null) {
    if (c.owner_id !== r.owner_id || !sameRef(c.record_ref, ref) || c.revision_id !== r.revision_id
      || !r.evidence_refs.some(ref => sameRef(ref, c.evidence_ref)) || r.assertion_basis !== 'user_confirmed') stop('CONFIRMATION_BINDING_INVALID');
    if (!scopeCovers(c.scope, r.scope)) stop('SCOPE_INVALID');
    if (stamp(c.reviewed_at) < stamp(r.created_at) || stamp(c.reviewed_at) > stamp(r.updated_at)) stop('TIME_INVALID');
    const e = target('evidence', c.evidence_ref);
    windowBinding(c.retention, e, c.owner_id, c.scope);
    windowBinding(c.use, e, c.owner_id, c.scope);
  }
}
function bindings(v) {
  if (v.kind === 'memory') return memoryBindings(v.snapshot);
  const d = v.snapshot, t = target('artifact', d.artifact_ref);
  windowBinding(d.retention, t, d.owner_id, d.scope);
  windowBinding(d.use, t, d.owner_id, d.scope);
  if (d.retention_class === 'temporary' && d.retention.ends_at === null) stop('TEMPORARY_REQUIRES_DEADLINE');
  if (stamp(d.generated_at) > stamp(v.at)) stop('TIME_INVALID');
  const identities = d.dependencies.map(i => `${i.kind}:${i.ref.id}`);
  if (new Set(identities).size !== identities.length) stop('DUPLICATE_DEPENDENCY');
  for (const dep of d.dependencies) {
    if (dep.kind === 'knowledge') {
      const r = dep.snapshot.record;
      if (!sameRef(dep.ref, recordRef(r)) || dep.revision_id !== r.revision_id) stop('STALE_DEPENDENCY');
      if (stamp(r.updated_at) > stamp(d.generated_at)) stop('TIME_INVALID');
      if (r.owner_id !== d.owner_id) stop('BINDING_INVALID');
      if (!scopeCovers(r.scope, d.scope)) stop('SCOPE_INVALID');
      memoryBindings(dep.snapshot);
    } else {
      if (!sameRef(dep.ref, dep.snapshot.source_ref)) stop('STALE_DEPENDENCY');
      if (dep.snapshot.owner_id !== d.owner_id) stop('BINDING_INVALID');
      if (!scopeCovers(dep.snapshot.scope, d.scope)) stop('SCOPE_INVALID');
      sourceBindings(dep.snapshot);
    }
  }
}

function checkWindow(w, at, clocks, code) {
  if (w.state !== 'active' || at < stamp(w.starts_at) || (w.ends_at !== null && at >= stamp(w.ends_at))) return code;
  if (w.ends_at !== null) clocks.push(stamp(w.ends_at));
  return null;
}
function sourceState(s, at, scope) {
  const clocks = [];
  if (!scopeCovers(s.scope, scope) || s.availability !== 'available') return { code: 'SOURCE_UNAVAILABLE', clocks };
  const code = checkWindow(s.retention, at, clocks, 'SOURCE_UNAVAILABLE') ?? checkWindow(s.use, at, clocks, 'SOURCE_UNAVAILABLE');
  return { code, clocks };
}
function memoryState(m, at) {
  const r = m.record, clocks = [];
  let code = checkWindow(m.retention, at, clocks, 'RETENTION_INACTIVE') ?? checkWindow(m.use, at, clocks, 'USE_INACTIVE');
  if (code) return { code };
  if (r.lifecycle_state !== 'active') return { code: 'LIFECYCLE_INACTIVE' };
  if (stamp(r.updated_at) > at) return { code: 'NOT_YET_VALID' };
  if ((r.valid_from !== null && at < stamp(r.valid_from)) || (r.valid_until !== null && at >= stamp(r.valid_until))) return { code: 'NOT_CURRENTLY_VALID' };
  if (r.valid_until !== null) clocks.push(stamp(r.valid_until));
  const sources = m.sources.map(s => sourceState(s, at, r.scope));
  const recheckable = sources.length > 0 && sources.every(s => s.code === null);
  // Prefer a currently usable source path. Independent confirmation does not extend source access.
  if (recheckable) return { code: null, clocks: clocks.concat(...sources.map(s => s.clocks)), sourceState: 'recheckable', dto: false };
  const c = m.independent_confirmation;
  if (c === null) return { code: sources.length ? 'SOURCE_UNAVAILABLE' : 'PROVENANCE_MISSING' };
  if (stamp(c.reviewed_at) > at) return { code: 'CONFIRMATION_INACTIVE' };
  code = checkWindow(c.retention, at, clocks, 'CONFIRMATION_INACTIVE') ?? checkWindow(c.use, at, clocks, 'CONFIRMATION_INACTIVE');
  if (code) return { code };
  return { code: null, clocks, sourceState: sources.length ? 'not_recheckable' : 'none', dto: sources.length > 0 };
}
function derivedState(d, at) {
  const clocks = [];
  const code = checkWindow(d.retention, at, clocks, 'RETENTION_INACTIVE') ?? checkWindow(d.use, at, clocks, 'USE_INACTIVE');
  if (code) return { code };
  let dto = false;
  for (const dep of d.dependencies) {
    const state = dep.kind === 'knowledge' ? memoryState(dep.snapshot, at) : sourceState(dep.snapshot, at, d.scope);
    if (state.code) return { code: 'DEPENDENCY_BLOCKED' };
    clocks.push(...state.clocks);
    dto ||= Boolean(state.dto);
  }
  return { code: null, clocks, sourceState: 'dependency_checked', dto };
}

const diagnosticCodes = new Set(['JSON_VALUE_INVALID', 'LIMIT_EXCEEDED', 'BINDING_INVALID', 'SCOPE_INVALID', 'TIME_INVALID',
  'TEMPORARY_REQUIRES_DEADLINE', 'TASK_STATE_REQUIRES_TEMPORARY', 'DUPLICATE_DEPENDENCY', 'SOURCE_SET_MISMATCH',
  'CONFIRMATION_BINDING_INVALID', 'STALE_DEPENDENCY']);
export function evaluateConstraints(input) {
  let value;
  try {
    value = snapshotJson(input);
    if (!checkShape(value)) return { valid: false, code: 'SCHEMA_INVALID', authorization_granted: false };
    bindings(value);
  } catch (e) {
    return { valid: false, code: diagnosticCodes.has(e?.constraintCode) ? e.constraintCode : 'SNAPSHOT_INVALID', authorization_granted: false };
  }
  const state = value.kind === 'memory' ? memoryState(value.snapshot, stamp(value.at)) : derivedState(value.snapshot, stamp(value.at));
  if (state.code) return { valid: true, constraints: 'blocked', code: state.code, authorization_granted: false };
  return {
    valid: true, constraints: 'satisfied', authorization_granted: false,
    checked_at: value.at, recheck_at: state.clocks.length ? new Date(Math.min(...state.clocks)).toISOString() : null,
    source_state: state.sourceState, requires_provenance_dto: state.dto,
  };
}
