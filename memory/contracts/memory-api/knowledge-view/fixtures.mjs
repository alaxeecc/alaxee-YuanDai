/** Explicit synthetic disclosure plans over the public fictional garden fixtures; no runtime data. */
import { assessment, memory, source, derived, id, T0, NOW, SOURCE_END, MEMORY_END } from '../provenance/fixtures.mjs';
export { assessment, memory, source, derived, id, T0, NOW, SOURCE_END, MEMORY_END };
export function releaseFor(a) {
  const r = a.snapshot.record;
  return {
    assessed_at: a.at, owner_id: r.owner_id, record_ref: { id: r.record_id, version: r.version }, revision_id: r.revision_id,
    record_read: 'permitted', source_metadata: r.source_refs.map(ref => ({ ref: structuredClone(ref), decision: 'permitted' })),
    evidence_metadata: r.evidence_refs.map(ref => ({ ref: structuredClone(ref), decision: 'permitted' })),
  };
}
export function input(m = memory(), at = NOW) {
  const a = assessment(m, 'memory', at);
  return { view_contract: 'alaxee.knowledge-view', view_version: '0.1', assessment: a, release: releaseFor(a) };
}
export function twoSources() {
  const m = memory({ independent: true }), s = source(); s.source_ref.id = id(6);
  s.retention.target.id = id(6); s.use.target.id = id(6);
  m.sources.push(s); m.record.source_refs.push(structuredClone(s.source_ref));
  const extra = { id: id(7), version: 3 }; m.record.evidence_refs.push(extra);
  return m;
}
