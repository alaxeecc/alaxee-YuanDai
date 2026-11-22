// Fixed synthetic inspection cases. Never opens an existing runtime store.
import { mkdtempSync, mkdirSync, writeFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { inspectMemory } from '../mcp/inspect.mjs';

export const INSPECTION_EXAMPLES = Object.freeze(['healthy', 'conflict', 'locked', 'invalid', 'legacy']);
export function runInspectionExample(name) {
  if (!INSPECTION_EXAMPLES.includes(name)) throw Object.assign(new Error('Built-in examples only'), { code: 'INVALID_PARAMS' });
  const root = mkdtempSync(join(tmpdir(), 'pi-readiness-example-'));
  try {
    const memory = join(root, 'memory'); mkdirSync(memory);
    const first = { fact_id: 'synthetic-only', value: '示例 A', history: [] };
    if (name === 'conflict') {
      writeFileSync(join(memory, 'a.jsonl'), JSON.stringify(first) + '\n');
      writeFileSync(join(memory, 'z.jsonl'), JSON.stringify({ ...first, value: '示例 B' }) + '\n');
    } else if (name === 'invalid') writeFileSync(join(memory, 'facts.jsonl'), Buffer.from([0xff, 0xfe]));
    else if (name === 'legacy') writeFileSync(join(memory, 'facts.jsonl'), JSON.stringify([first]));
    else {
      const next = { ...first, value: '示例 B', history: [{ old_value: first.value, new_value: '示例 B', timestamp: '2026-11-01T00:00:00Z', source: 'synthetic' }] };
      writeFileSync(join(memory, 'facts.jsonl'), JSON.stringify(first) + '\n' + JSON.stringify(next) + '\n');
      if (name === 'locked') mkdirSync(join(memory, '.pi-write.lock'));
    }
    return inspectMemory({ dataDir: root });
  } finally { rmSync(root, { recursive: true, force: true }); }
}
