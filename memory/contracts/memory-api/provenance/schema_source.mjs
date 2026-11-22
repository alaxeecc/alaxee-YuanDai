#!/usr/bin/env node
/** PI-1.8 metadata contract authoring source. Never an ingestion or authorization endpoint. */
import { readFileSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

export const SCHEMA_ID = 'urn:alaxee:provenance-constraints:0.1';
const api = 'urn:alaxee:memory-api:0.1';
const ref = name => ({ $ref: `#/$defs/${name}` });
const base = name => ({ $ref: `${api}#/$defs/${name}` });
const object = properties => ({ type: 'object', properties, required: Object.keys(properties), additionalProperties: false });
const list = (items, maxItems, minItems = 0) => ({ type: 'array', items, minItems, maxItems });
const choice = values => ({ type: 'string', enum: values });
const text = maxLength => ({ type: 'string', minLength: 1, maxLength, pattern: '\\S' });
const nullable = value => ({ anyOf: [value, { type: 'null' }] });

export function buildSchema() {
  const d = {};
  d.Target = object({ kind: choice(['knowledge', 'source', 'evidence', 'artifact']), id: base('Id'), version: base('Version') });
  // These windows constrain use; decision_ref is a selector, never proof of consent.
  d.Window = object({
    decision_ref: base('VersionRef'), owner_id: base('Id'), target: ref('Target'), scope: base('Scope'),
    state: choice(['active', 'revoked', 'unknown']), starts_at: base('Utc'), ends_at: nullable(base('Utc')),
  });
  d.Source = object({
    source_ref: base('VersionRef'), owner_id: base('Id'), scope: base('Scope'),
    availability: choice(['available', 'expired', 'deleted', 'unavailable']),
    retention: ref('Window'), use: ref('Window'),
  });
  d.Confirmation = object({
    evidence_ref: base('VersionRef'), owner_id: base('Id'), scope: base('Scope'),
    record_ref: base('VersionRef'), revision_id: base('Id'),
    method: { const: 'user_review' }, outcome: { const: 'confirmed' }, reviewed_at: base('Utc'),
    source_refs: { type: 'array', maxItems: 0 }, retention: ref('Window'), use: ref('Window'),
  });
  d.Memory = object({
    record: base('Record'), retention_class: choice(['temporary', 'selected_long_term']),
    retention: ref('Window'), use: ref('Window'), sources: list(ref('Source'), 32),
    independent_confirmation: nullable(ref('Confirmation')),
  });
  d.Dependency = { oneOf: [
    object({ kind: { const: 'knowledge' }, ref: base('VersionRef'), revision_id: base('Id'), snapshot: ref('Memory') }),
    object({ kind: { const: 'source' }, ref: base('VersionRef'), snapshot: ref('Source') }),
  ] };
  d.Derived = object({
    artifact_ref: base('VersionRef'), owner_id: base('Id'), scope: base('Scope'),
    retention_class: choice(['temporary', 'selected_long_term']), retention: ref('Window'), use: ref('Window'),
    generated_at: base('Utc'), generator: object({ name: text(80), version: text(80) }),
    dependencies: list(ref('Dependency'), 16, 1),
  });
  d.Assessment = { oneOf: [
    object({ contract_version: { const: '0.1' }, at: base('Utc'), kind: { const: 'memory' }, snapshot: ref('Memory') }),
    object({ contract_version: { const: '0.1' }, at: base('Utc'), kind: { const: 'derived' }, snapshot: ref('Derived') }),
  ] };
  return {
    $schema: 'https://json-schema.org/draft/2020-12/schema', $id: SCHEMA_ID,
    title: 'Internal provenance constraints 0.1; NOT Memory API 0.2, consent, or a transport DTO',
    $ref: '#/$defs/Assessment', $defs: d,
  };
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  const mode = process.argv[2];
  if (process.argv.length !== 3 || !['--write', '--check'].includes(mode)) {
    console.error('Usage: node contracts/memory-api/provenance/schema_source.mjs --write|--check');
    process.exitCode = 2;
  } else {
    const url = new URL('./schema.json', import.meta.url), expected = JSON.stringify(buildSchema(), null, 2) + '\n';
    if (mode === '--write') writeFileSync(url, expected, { flag: 'wx' });
    else if (readFileSync(url, 'utf8') !== expected) throw new Error('PROVENANCE_SCHEMA_DRIFT');
    console.log(mode === '--write' ? 'Created the new provenance schema.' : 'Provenance schema matches authoring source.');
  }
}
