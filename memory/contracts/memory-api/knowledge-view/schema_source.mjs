#!/usr/bin/env node
/** PI-1.9 standalone view contract; not an API version, endpoint, or authorization mechanism. */
import { readFileSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

export const SCHEMA_ID = 'urn:alaxee:knowledge-view:0.1';
const api = name => ({ $ref: `urn:alaxee:memory-api:0.1#/$defs/${name}` });
const ref = name => ({ $ref: `#/$defs/${name}` });
const object = properties => ({ type: 'object', properties, required: Object.keys(properties), additionalProperties: false });
const list = (items, maxItems) => ({ type: 'array', items, maxItems });
const choice = values => ({ type: 'string', enum: values });
const nullable = value => ({ anyOf: [value, { type: 'null' }] });

export function buildSchema() {
  const d = {};
  d.ReferenceDecision = object({ ref: api('VersionRef'), decision: choice(['permitted', 'denied', 'unknown']) });
  // Trusted upstream metadata-disclosure decisions. Selectors/labels are NOT proof of authority.
  d.Release = object({
    assessed_at: api('Utc'), owner_id: api('Id'), record_ref: api('VersionRef'), revision_id: api('Id'),
    record_read: choice(['permitted', 'denied', 'unknown']),
    source_metadata: list(ref('ReferenceDecision'), 32), evidence_metadata: list(ref('ReferenceDecision'), 100),
  });
  d.ProjectionInput = object({
    view_contract: { const: 'alaxee.knowledge-view' }, view_version: { const: '0.1' },
    assessment: object({ contract_version: { const: '0.1' }, at: api('Utc'), kind: { const: 'memory' },
      snapshot: { $ref: 'urn:alaxee:provenance-constraints:0.1#/$defs/Memory' } }),
    release: ref('Release'),
  });
  d.Support = { oneOf: [object({ kind: { const: 'sources' } }),
    object({ kind: { const: 'independent_user_review' }, evidence_ref: api('VersionRef') })] };
  d.Provenance = object({
    retention_class: choice(['temporary', 'selected_long_term']), source_state: choice(['recheckable', 'not_recheckable', 'none']),
    support: ref('Support'),
  });
  d.KnowledgeView = object({
    view_contract: { const: 'alaxee.knowledge-view' }, view_version: { const: '0.1' },
    assessed_at: api('Utc'), recheck_at: nullable(api('Utc')), record: api('Record'), provenance: ref('Provenance'),
  });
  return {
    $schema: 'https://json-schema.org/draft/2020-12/schema', $id: SCHEMA_ID,
    title: 'Standalone knowledge view 0.1; NOT a Memory API response or authorization',
    $ref: '#/$defs/KnowledgeView', $defs: d,
  };
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  if (process.argv.length !== 3 || !['--write', '--check'].includes(process.argv[2])) {
    console.error('Usage: node contracts/memory-api/knowledge-view/schema_source.mjs --write|--check'); process.exitCode = 2;
  } else {
    const url = new URL('./schema.json', import.meta.url), expected = JSON.stringify(buildSchema(), null, 2) + '\n';
    if (process.argv[2] === '--write') writeFileSync(url, expected, { flag: 'wx' });
    else if (readFileSync(url, 'utf8') !== expected) throw new Error('KNOWLEDGE_VIEW_SCHEMA_DRIFT');
    console.log(process.argv[2] === '--write' ? 'Created the new knowledge view schema.' : 'Knowledge view schema matches authoring source.');
  }
}
