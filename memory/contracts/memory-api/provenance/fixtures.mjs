/** Fictional metadata only, never extracted from data/ or a user's conversations. */
export const id = n => `22222222-2222-4222-8222-${String(n).padStart(12, '0')}`;
export const T0 = '2026-01-01T00:00:00.000Z';
export const NOW = '2026-01-15T00:00:00.000Z';
export const SOURCE_END = '2026-02-01T00:00:00.000Z';
export const USE_END = '2026-03-01T00:00:00.000Z';
export const MEMORY_END = '2026-04-01T00:00:00.000Z';
const scope = () => ({ kind: 'restricted', project_id: id(90) });
export function window(kind, ref, endsAt = MEMORY_END, objectScope = scope()) {
  return {
    decision_ref: { id: id(100), version: 1 }, owner_id: id(1),
    target: { kind, id: ref.id, version: ref.version }, scope: structuredClone(objectScope),
    state: 'active', starts_at: T0, ends_at: endsAt,
  };
}
export function source() {
  const ref = { id: id(4), version: 1 };
  return { source_ref: ref, owner_id: id(1), scope: scope(), availability: 'available',
    retention: window('source', ref, SOURCE_END), use: window('source', ref, USE_END) };
}
export function memory({ independent = false, longTerm = false } = {}) {
  const s = source(), ref = { id: id(2), version: 2 }, evidence = { id: id(5), version: 1 };
  return {
    record: {
      record_id: ref.id, owner_id: id(1), revision_id: id(3), version: ref.version,
      domain: 'personal', kind: 'episode', title: 'Fictional garden discussion', payload: { summary: 'A synthetic discussion about a garden.' },
      scope: scope(), sensitivity: 'standard', source_refs: [structuredClone(s.source_ref)],
      evidence_refs: independent ? [structuredClone(evidence)] : [], assertion_basis: independent ? 'user_confirmed' : 'user_stated',
      lifecycle_state: 'active', created_at: T0, updated_at: T0, observed_at: null, valid_from: null, valid_until: null, verification_at: null,
    },
    retention_class: longTerm ? 'selected_long_term' : 'temporary',
    retention: window('knowledge', ref, longTerm ? null : MEMORY_END),
    use: window('knowledge', ref, longTerm ? null : USE_END), sources: [s],
    independent_confirmation: independent ? {
      evidence_ref: evidence, owner_id: id(1), scope: scope(), record_ref: ref, revision_id: id(3),
      method: 'user_review', outcome: 'confirmed', reviewed_at: T0, source_refs: [],
      retention: window('evidence', evidence, null), use: window('evidence', evidence, null),
    } : null,
  };
}
export function derived({ directSource = false } = {}) {
  const ref = { id: id(30), version: 1 }, m = memory(), s = source();
  return {
    artifact_ref: ref, owner_id: id(1), scope: scope(), retention_class: 'temporary',
    retention: window('artifact', ref), use: window('artifact', ref),
    generated_at: '2026-01-02T00:00:00.000Z', generator: { name: 'synthetic-summary', version: '1' },
    dependencies: directSource ? [{ kind: 'source', ref: structuredClone(s.source_ref), snapshot: s }]
      : [{ kind: 'knowledge', ref: { id: m.record.record_id, version: m.record.version }, revision_id: m.record.revision_id, snapshot: m }],
  };
}
export const assessment = (snapshot = memory(), kind = 'memory', at = NOW) => ({ contract_version: '0.1', at, kind, snapshot });
