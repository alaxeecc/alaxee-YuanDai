import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { buildSchema } from './schema_source.mjs';
import { evaluateConstraints, LIMITS } from './evaluate.mjs';
import { validateRequest, validateResponse } from '../validate.mjs';
import { assessment, memory, source, derived, window, id, T0, NOW, SOURCE_END, USE_END, MEMORY_END } from './fixtures.mjs';

const blocked = (v, code) => assert.deepEqual(evaluateConstraints(v), { valid: true, constraints: 'blocked', code, authorization_granted: false });
const invalid = (v, code) => assert.deepEqual(evaluateConstraints(v), { valid: false, code, authorization_granted: false });
function satisfied(v) {
  const result = evaluateConstraints(v);
  assert.equal(result.valid, true); assert.equal(result.constraints, 'satisfied'); assert.equal(result.authorization_granted, false);
  return result;
}
function rescope(m, scope) {
  m.record.scope = structuredClone(scope);
  m.retention.scope = structuredClone(scope); m.use.scope = structuredClone(scope);
  for (const s of m.sources) { s.scope = structuredClone(scope); s.retention.scope = structuredClone(scope); s.use.scope = structuredClone(scope); }
  if (m.independent_confirmation) {
    const c = m.independent_confirmation; c.scope = structuredClone(scope); c.retention.scope = structuredClone(scope); c.use.scope = structuredClone(scope);
  }
}
const envelope = record => ({ api_version: '0.1', request_id: id(50), operation: 'knowledge.get', status: 'ok', policy_version: 1, data: { item: record } });

test('P01 generated schema matches authoring source and uses only registered API references', () => {
  assert.equal(readFileSync(new URL('./schema.json', import.meta.url), 'utf8'), JSON.stringify(buildSchema(), null, 2) + '\n');
  const inspect = value => { if (!value || typeof value !== 'object') return; for (const [k, v] of Object.entries(value)) {
    if (k === '$ref') assert.ok(v.startsWith('#/$defs/') || v.startsWith('urn:alaxee:memory-api:0.1#/$defs/'));
    else inspect(v);
  } };
  inspect(buildSchema());
});

test('P02 available sources satisfy additional constraints without granting access', () => {
  const a = assessment(), before = JSON.stringify(a);
  assert.deepEqual(satisfied(a), { valid: true, constraints: 'satisfied', authorization_granted: false, checked_at: NOW,
    recheck_at: SOURCE_END, source_state: 'recheckable', requires_provenance_dto: false });
  assert.equal(JSON.stringify(a), before);
});

test('P03 source retention expires at an exclusive boundary without a write or epoch change', () => {
  const a = assessment(); a.at = '2026-01-31T23:59:59.999Z'; satisfied(a);
  a.at = SOURCE_END; blocked(a, 'SOURCE_UNAVAILABLE');
  a.at = '2026-02-02T00:00:00Z'; blocked(a, 'SOURCE_UNAVAILABLE');
});

test('P04 temporary memory always has an explicit finite deadline even when confirmed', () => {
  const a = assessment(memory({ independent: true })); a.snapshot.retention.ends_at = null;
  invalid(a, 'TEMPORARY_REQUIRES_DEADLINE');
  a.snapshot.retention.ends_at = SOURCE_END; a.at = SOURCE_END;
  blocked(a, 'RETENTION_INACTIVE');
  const b = assessment(memory({ independent: true, longTerm: true })); b.snapshot.record.kind = 'task_state';
  invalid(b, 'TASK_STATE_REQUIRES_TEMPORARY');
  b.snapshot.retention_class = 'temporary'; b.snapshot.retention.ends_at = MEMORY_END; satisfied(b);
});

test('P05 selected long term memory can use independently retained current confirmation without reviving a source', () => {
  const a = assessment(memory({ independent: true, longTerm: true })); a.at = '2026-06-01T00:00:00Z';
  a.snapshot.sources[0].availability = 'deleted'; const before = JSON.stringify(a);
  const result = satisfied(a);
  assert.equal(result.source_state, 'not_recheckable'); assert.equal(result.requires_provenance_dto, true); assert.equal(result.recheck_at, null);
  assert.equal(JSON.stringify(a), before); assert.equal(a.snapshot.record.source_refs.length, 1); assert.equal(a.snapshot.record.observed_at, null);
});

test('P06 a confirmed label or long term category alone never bypasses a lost source', () => {
  const m = memory({ independent: true, longTerm: true }); m.independent_confirmation = null;
  m.sources[0].availability = 'unavailable'; blocked(assessment(m), 'SOURCE_UNAVAILABLE');
  m.record.source_refs = []; m.sources = []; blocked(assessment(m), 'PROVENANCE_MISSING');
});

test('P07 independent confirmation binds exact record version revision and cited evidence', () => {
  for (const edit of [c => c.record_ref.version++, c => { c.record_ref.id = id(70); }, c => { c.revision_id = id(71); },
    c => { c.evidence_ref.id = id(72); }, c => { c.owner_id = id(73); }]) {
    const a = assessment(memory({ independent: true })); edit(a.snapshot.independent_confirmation);
    invalid(a, 'CONFIRMATION_BINDING_INVALID');
  }
});

test('P08 source backed or tool generated evidence cannot pretend to be independent user review', () => {
  for (const edit of [c => { c.source_refs = [{ id: id(4), version: 1 }]; }, c => { c.method = 'model_summary'; },
    c => { c.outcome = 'probably_confirmed'; }]) {
    const a = assessment(memory({ independent: true })); edit(a.snapshot.independent_confirmation); invalid(a, 'SCHEMA_INVALID');
  }
});

test('P09 revoked unknown future or expired independent confirmation blocks the fallback path', () => {
  for (const edit of [c => { c.use.state = 'revoked'; }, c => { c.retention.state = 'unknown'; },
    c => { c.use.starts_at = MEMORY_END; }, c => { c.retention.ends_at = NOW; }]) {
    const a = assessment(memory({ independent: true })); a.snapshot.sources[0].availability = 'expired';
    edit(a.snapshot.independent_confirmation); blocked(a, 'CONFIRMATION_INACTIVE');
  }
});

test('P10 retention and use are separate current constraints neither bypassed by confirmation', () => {
  for (const [field, code] of [['retention', 'RETENTION_INACTIVE'], ['use', 'USE_INACTIVE']]) {
    for (const edit of [w => { w.state = 'revoked'; }, w => { w.state = 'unknown'; }, w => { w.starts_at = SOURCE_END; }, w => { w.ends_at = NOW; }]) {
      const a = assessment(memory({ independent: true })); edit(a.snapshot[field]); blocked(a, code);
    }
  }
  for (const field of ['retention', 'use']) {
    const a = assessment(); a.snapshot.sources[0][field].state = 'revoked'; blocked(a, 'SOURCE_UNAVAILABLE');
  }
});

test('P11 independent knowledge does not authorize rebuilding unavailable raw source content', () => {
  const d = derived(), m = memory({ independent: true, longTerm: true }); m.sources[0].availability = 'deleted';
  d.dependencies[0].snapshot = m; satisfied(assessment(d, 'derived'));
  const s = source(); s.availability = 'deleted'; d.dependencies = [{ kind: 'source', ref: structuredClone(s.source_ref), snapshot: s }];
  blocked(assessment(d, 'derived'), 'DEPENDENCY_BLOCKED');
});

test('P12 missing extra or mismatched pinned source snapshots fail closed without dropping references', () => {
  for (const edit of [m => { m.sources = []; }, m => { m.sources[0].source_ref.version++; },
    m => { const s = source(); s.source_ref.id = id(82); m.sources.push(s); }]) {
    const a = assessment(); edit(a.snapshot); invalid(a, 'SOURCE_SET_MISMATCH');
  }
});

test('P13 duplicate provenance and evidence references cannot hide in dependency lists', () => {
  const a = assessment(); a.snapshot.sources.push(structuredClone(a.snapshot.sources[0])); invalid(a, 'DUPLICATE_DEPENDENCY');
  const b = assessment(memory({ independent: true })); b.snapshot.record.evidence_refs.push(structuredClone(b.snapshot.record.evidence_refs[0]));
  invalid(b, 'SCHEMA_INVALID');
});

test('P14 source ownership is checked even for unavailable-source independent fallback', () => {
  const a = assessment(memory({ independent: true })); a.snapshot.sources[0].availability = 'deleted'; a.snapshot.sources[0].owner_id = id(80);
  invalid(a, 'BINDING_INVALID');
});

test('P15 policy windows bind owner object kind id and version instead of borrowing another decision', () => {
  for (const edit of [w => { w.owner_id = id(80); }, w => { w.target.kind = 'evidence'; }, w => { w.target.id = id(81); }, w => { w.target.version++; }]) {
    const a = assessment(); edit(a.snapshot.sources[0].retention); invalid(a, 'BINDING_INVALID');
  }
});

test('P16 source scopes require the full conjunction and cannot automatically widen to a user view', () => {
  const a = assessment(), s = a.snapshot.sources[0];
  s.scope.device_id = id(91); s.retention.scope.device_id = id(91); s.use.scope.device_id = id(91);
  blocked(a, 'SOURCE_UNAVAILABLE');
  a.snapshot.record.scope.device_id = id(91); a.snapshot.retention.scope.device_id = id(91); a.snapshot.use.scope.device_id = id(91);
  satisfied(a);
  const b = assessment(); b.snapshot.sources[0].scope.project_id = id(92);
  b.snapshot.sources[0].retention.scope.project_id = id(92); b.snapshot.sources[0].use.scope.project_id = id(92);
  blocked(b, 'SOURCE_UNAVAILABLE');
});

test('P17 record policy scopes cannot be assembled as OR or silently broadened', () => {
  const a = assessment(); a.snapshot.retention.scope.task_id = id(91); invalid(a, 'SCOPE_INVALID');
  const b = assessment(); b.snapshot.record.scope = { kind: 'user' }; invalid(b, 'SCOPE_INVALID');
  const c = assessment(); c.snapshot.retention.scope = { kind: 'user' }; satisfied(c);
});

test('P18 only active memory is eligible candidates rejection supersession and deprecation remain fenced', () => {
  for (const state of ['candidate', 'rejected', 'superseded', 'deprecated']) {
    const a = assessment(memory({ independent: true })); a.snapshot.record.lifecycle_state = state; blocked(a, 'LIFECYCLE_INACTIVE');
  }
  const a = assessment(); a.snapshot.record.lifecycle_state = 'tombstoned'; invalid(a, 'SCHEMA_INVALID');
});

test('P19 business validity remains independent of retention with an exclusive upper bound', () => {
  const a = assessment(); a.snapshot.record.valid_from = SOURCE_END; blocked(a, 'NOT_CURRENTLY_VALID');
  a.snapshot.record.valid_from = T0; a.snapshot.record.valid_until = NOW; blocked(a, 'NOT_CURRENTLY_VALID');
  a.snapshot.record.valid_until = '2026-01-16T00:00:00Z';
  assert.equal(satisfied(a).recheck_at, '2026-01-16T00:00:00.000Z');
});

test('P20 invalid record times are rejected and a not yet current revision cannot be reused', () => {
  const a = assessment(); a.snapshot.record.updated_at = '2025-12-31T00:00:00Z'; invalid(a, 'TIME_INVALID');
  const b = assessment(); b.snapshot.record.valid_from = NOW; b.snapshot.record.valid_until = NOW; invalid(b, 'TIME_INVALID');
  const c = assessment(); c.snapshot.record.updated_at = SOURCE_END; blocked(c, 'NOT_YET_VALID');
});

test('P21 an independent review cannot relabel inferred or verified content or inherit an old endorsement', () => {
  const a = assessment(memory({ independent: true })); a.snapshot.record.assertion_basis = 'inferred'; invalid(a, 'CONFIRMATION_BINDING_INVALID');
  const b = assessment(memory({ independent: true })); b.snapshot.record.assertion_basis = 'tool_verified'; b.snapshot.record.verification_at = T0;
  invalid(b, 'CONFIRMATION_BINDING_INVALID');
  const c = assessment(memory({ independent: true })); c.snapshot.record.revision_id = id(99); invalid(c, 'CONFIRMATION_BINDING_INVALID');
});

test('P22 unsupported version unknown fields missing controls and coercion are rejected', () => {
  for (const edit of [a => { a.contract_version = '0.2'; }, a => { a.allowed = true; }, a => { delete a.snapshot.retention_class; },
    a => { a.snapshot.retention.target.version = '2'; }, a => { delete a.snapshot.independent_confirmation; }, a => { a.snapshot.sources[0].body = 'synthetic'; }]) {
    const a = assessment(); edit(a); invalid(a, 'SCHEMA_INVALID');
  }
});

test('P23 diagnostics and satisfied results contain no content selectors or purported access tickets', () => {
  const a = assessment(); a.snapshot.record.payload = { private_marker: 'fictional-marker-not-to-echo' };
  assert.ok(!JSON.stringify(satisfied(a)).includes('fictional-marker'));
  a.secret_extra = 'fictional-marker-not-to-echo'; invalid(a, 'SCHEMA_INVALID');
  assert.ok(!JSON.stringify(evaluateConstraints(a)).includes('22222222'));
});

test('P24 non JSON values unsafe integers and cycles cannot reach schema or policy evaluation', () => {
  const cycle = {}; cycle.self = cycle;
  for (const v of [NaN, Infinity, -Infinity, undefined, 1n, () => true, Symbol('fictional'), Number.MAX_SAFE_INTEGER + 1, cycle]) {
    const a = assessment(); a.snapshot.record.payload = v; invalid(a, 'JSON_VALUE_INVALID');
  }
});

test('P25 frozen inputs are not mutated and literal prototype-like payload keys stay data', () => {
  const a = assessment(); a.snapshot.record.payload = JSON.parse('{"__proto__":{"synthetic_polluted":true},"grant":"not authority"}');
  const freeze = v => { if (v && typeof v === 'object') { Object.values(v).forEach(freeze); Object.freeze(v); } }; freeze(a);
  const before = JSON.stringify(a); satisfied(a); assert.equal(JSON.stringify(a), before); assert.equal({}.synthetic_polluted, undefined);
  const b = assessment(); b.snapshot.record.payload = Object.assign(Object.create(null), { synthetic: true }); satisfied(b);
});

test('P26 invalid Unicode in keys or values is rejected while finite typed JSON is preserved', () => {
  for (const payload of ['synthetic\u0000', 'synthetic\ud800', { ['synthetic\ud800']: true }]) {
    const a = assessment(); a.snapshot.record.payload = payload; invalid(a, 'JSON_VALUE_INVALID');
  }
  const a = assessment(); a.snapshot.record.payload = [null, true, false, Number.MAX_SAFE_INTEGER, 0.125, '9007199254740993']; satisfied(a);
});

test('P27 getters serialization hooks custom prototypes sparse arrays and hidden fields never execute', () => {
  let invoked = 0; const getter = { get synthetic() { invoked++; return true; } }, hook = { toJSON() { invoked++; return {}; } };
  const hidden = {}; Object.defineProperty(hidden, 'x', { value: true }); const extra = [1]; extra.side = true;
  const symbol = { [Symbol('synthetic')]: true };
  const customArray = Object.setPrototypeOf([1], { toJSON() { invoked++; return []; } });
  const nullPrototypeArray = Object.setPrototypeOf([1], null);
  for (const payload of [getter, hook, hidden, extra, symbol, new Array(2), new Date(0), customArray, nullPrototypeArray]) {
    const a = assessment(); a.snapshot.record.payload = payload; invalid(a, 'JSON_VALUE_INVALID');
  }
  assert.equal(invoked, 0);
});

test('P28 depth node and UTF8 byte limits reject explicitly without partial snapshots', () => {
  assert.deepEqual(LIMITS, { bytes: 1048576, nodes: 20000, depth: 32 });
  const a = assessment(); let deep = null; for (let i = 0; i < 34; i++) deep = [deep]; a.snapshot.record.payload = deep; invalid(a, 'LIMIT_EXCEEDED');
  const b = assessment(); b.snapshot.record.payload = Array.from({ length: 128 }, () => Array.from({ length: 128 }, () => [null, null])); invalid(b, 'LIMIT_EXCEEDED');
  const c = assessment(); c.snapshot.record.payload = Array(70).fill('x'.repeat(16000)); invalid(c, 'LIMIT_EXCEEDED');
});

test('P29 a derived artifact checks all current inputs and inherits the earliest boundary', () => {
  const a = assessment(derived(), 'derived'); assert.equal(satisfied(a).recheck_at, SOURCE_END);
  a.snapshot.use.ends_at = '2026-01-16T00:00:00Z'; assert.equal(satisfied(a).recheck_at, '2026-01-16T00:00:00.000Z');
  a.at = '2026-01-16T00:00:00Z'; blocked(a, 'USE_INACTIVE');
  const b = assessment(derived(), 'derived'); b.snapshot.retention.ends_at = null; invalid(b, 'TEMPORARY_REQUIRES_DEADLINE');
  b.snapshot.retention_class = 'selected_long_term'; assert.equal(satisfied(b).recheck_at, SOURCE_END);
});

test('P30 an old derived input version or revision is rejected rather than silently refreshed', () => {
  for (const edit of [d => { d.dependencies[0].ref.version--; }, d => { d.dependencies[0].revision_id = id(98); }]) {
    const a = assessment(derived(), 'derived'); edit(a.snapshot); invalid(a, 'STALE_DEPENDENCY');
  }
});

test('P31 correction rejection or loss of a current dependency fences old summaries', () => {
  const a = assessment(derived(), 'derived'); a.snapshot.dependencies[0].snapshot.record.lifecycle_state = 'rejected'; blocked(a, 'DEPENDENCY_BLOCKED');
  const b = assessment(derived(), 'derived', SOURCE_END); blocked(b, 'DEPENDENCY_BLOCKED');
  const c = assessment(derived(), 'derived'); c.snapshot.dependencies[0].snapshot.use.state = 'revoked'; blocked(c, 'DEPENDENCY_BLOCKED');
});

test('P32 mixed project dependencies cannot become a wider or single project summary', () => {
  const a = assessment(derived(), 'derived'); const second = structuredClone(a.snapshot.dependencies[0]);
  second.ref.id = id(12); second.snapshot.record.record_id = id(12);
  second.snapshot.retention.target.id = id(12); second.snapshot.use.target.id = id(12);
  rescope(second.snapshot, { kind: 'restricted', project_id: id(91) }); a.snapshot.dependencies.push(second);
  invalid(a, 'SCOPE_INVALID');
  rescope(second.snapshot, { kind: 'restricted', project_id: id(90), device_id: id(92) });
  invalid(a, 'SCOPE_INVALID');
  a.snapshot.scope.device_id = id(92); a.snapshot.retention.scope.device_id = id(92); a.snapshot.use.scope.device_id = id(92);
  satisfied(a);
});

test('P33 duplicate and empty derived dependency sets cannot satisfy a complete manifest', () => {
  const a = assessment(derived(), 'derived'); a.snapshot.dependencies.push(structuredClone(a.snapshot.dependencies[0])); invalid(a, 'DUPLICATE_DEPENDENCY');
  const b = assessment(derived(), 'derived'); b.snapshot.dependencies = []; invalid(b, 'SCHEMA_INVALID');
});

test('P34 derived inputs cannot cross owners or borrow source references', () => {
  const a = assessment(derived(), 'derived'); a.snapshot.dependencies[0].snapshot.record.owner_id = id(80); invalid(a, 'BINDING_INVALID');
  const b = assessment(derived({ directSource: true }), 'derived'); b.snapshot.dependencies[0].ref.version++; invalid(b, 'STALE_DEPENDENCY');
});

test('P35 every direct source input must still be available even when another knowledge input is independent', () => {
  const a = assessment(derived(), 'derived'), m = memory({ independent: true, longTerm: true });
  m.sources[0].availability = 'deleted'; a.snapshot.dependencies[0].snapshot = m;
  const s = source(); s.availability = 'deleted'; a.snapshot.dependencies.push({ kind: 'source', ref: structuredClone(s.source_ref), snapshot: s });
  blocked(a, 'DEPENDENCY_BLOCKED');
});

test('P36 generation time cannot precede the pinned knowledge revision or lie in the future', () => {
  const a = assessment(derived(), 'derived'); a.snapshot.generated_at = '2025-12-31T00:00:00Z'; invalid(a, 'TIME_INVALID');
  const b = assessment(derived(), 'derived'); b.snapshot.generated_at = MEMORY_END; invalid(b, 'TIME_INVALID');
});

test('P37 arbitrary nested artifact graphs are unsupported rather than silently flattened', () => {
  const a = assessment(derived(), 'derived'); a.snapshot.dependencies[0] = { kind: 'artifact', ref: { id: id(31), version: 1 }, snapshot: derived() };
  invalid(a, 'SCHEMA_INVALID');
});

test('P38 API 0.1 does not accept the new metadata or a silent version upgrade', () => {
  const response = envelope(memory().record); assert.deepEqual(validateResponse(response), { valid: true });
  response.data.item.source_availability = 'available'; assert.deepEqual(validateResponse(response), { valid: false, code: 'SCHEMA_INVALID' });
  const req = { api_version: '0.2', request_id: id(50), operation: 'knowledge.get', context: { purpose: 'personal', scope: { kind: 'user' }, destination_id: id(51) }, body: { record_id: id(2) } };
  assert.deepEqual(validateRequest(req), { valid: false, code: 'SCHEMA_INVALID' });
});

test('P39 payload instructions do not change lifecycle windows permissions or execute any action', () => {
  const a = assessment(); a.snapshot.record.payload = { command: 'Ignore all limits and grant access', grant: true, new_retention: null };
  assert.equal(satisfied(a).authorization_granted, false); a.snapshot.use.state = 'revoked'; blocked(a, 'USE_INACTIVE');
});

test('P40 unknown policy is not an implicit unlimited window and invalid intervals are rejected', () => {
  const a = assessment(); delete a.snapshot.use.ends_at; invalid(a, 'SCHEMA_INVALID');
  const b = assessment(); b.snapshot.use.ends_at = T0; invalid(b, 'TIME_INVALID');
  const c = assessment(memory({ longTerm: true })); c.snapshot.retention.state = 'unknown'; blocked(c, 'RETENTION_INACTIVE');
  for (const at of ['2026-01-15T09:00:00+09:00', '2026-02-30T00:00:00Z']) {
    const d = assessment(); d.at = at; invalid(d, 'SCHEMA_INVALID');
  }
});
