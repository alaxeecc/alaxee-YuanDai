/** Public synthetic input only. No runtime records, credentials or private paths. */
export const bytes = text => Buffer.from(text, 'utf8');
export const id = n => `33333333-3333-4333-8333-${String(n).padStart(12, '0')}`;
export function request(operation = 'knowledge.get') {
  const draft = { domain: 'engineering', kind: 'experience', title: 'Synthetic raw JSON boundary', payload: null,
    scope: { kind: 'restricted', project_id: id(1) }, source_refs: [], claimed_basis: 'user_stated',
    observed_at: null, valid_from: null, valid_until: null };
  const bodies = {
    'knowledge.get': { record_id: id(2) },
    'knowledge.search': { query: '合成', filter: {}, page: { limit: 10, cursor: null } },
    'knowledge.history': { record_id: id(2), page: { limit: 10, cursor: null } },
    'knowledge.propose': { record: draft },
    'knowledge.revise': { record_id: id(2), expected_version: 1, record: draft, reason_code: 'correction' },
    'knowledge.review': { record_id: id(2), expected_version: 1, decision: 'confirm' },
    'knowledge.deprecate': { record_id: id(2), expected_version: 1, reason_code: 'obsolete' },
    'knowledge.delete': { record_id: id(2), expected_version: 1 },
    'consent.revoke': { grant_id: id(3), expected_version: 1 },
    'source.pause': { connection_id: id(4), expected_version: 1 },
    'operation.get': { operation_id: id(5) },
  };
  const mutating = ['knowledge.propose', 'knowledge.revise', 'knowledge.review', 'knowledge.deprecate', 'knowledge.delete', 'consent.revoke', 'source.pause'];
  return { api_version: '0.1', request_id: id(6), operation,
    context: { purpose: 'development', scope: { kind: 'restricted', project_id: id(1) }, destination_id: id(7) },
    body: bodies[operation], ...(mutating.includes(operation) ? { idempotency_key: 'synthetic_raw_key_0001' } : {}) };
}
export function rawPayload(text) {
  const r = request('knowledge.propose');
  return bytes(JSON.stringify(r).replace('"payload":null', '"payload":' + text));
}
// Produce an exact number of value nodes without exceeding entries/depth.
// Each branch itself consumes one node; keys are not value nodes.
export function nodeTree(count) {
  if (count === 1) return 0;
  const children = [], remaining = count - 1;
  const width = Math.min(128, remaining);
  const perChild = Math.floor(remaining / width), extra = remaining % width;
  for (let i = 0; i < width; i++) children.push(nodeTree(perChild + (i < extra ? 1 : 0)));
  return children;
}
export function requestWithNodes(count) {
  const r = request('knowledge.propose');
  const visit = v => 1 + (v && typeof v === 'object' ? Object.values(v).reduce((sum, child) => sum + visit(child), 0) : 0);
  r.body.record.payload = nodeTree(count - visit(r) + 1);
  return r;
}
