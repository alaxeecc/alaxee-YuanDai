// PI-0.1 Regression Tests for Node.js readJsonl
// Validates: single object, JSON array, standard JSONL, multiline prettified JSON,
// multiple consecutive objects, empty file, unicode, escape chars, and edge cases.
import { readFileSync, writeFileSync, unlinkSync, appendFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { mkdirSync, rmSync, existsSync } from 'node:fs';

const __dirname = fileURLToPath(new URL('.', import.meta.url));
const tmpDir = join(__dirname, 'tmp_test_jsonl');

// Inline readJsonl from server.mjs for self-contained testing
function readJsonl(path) {
  let content;
  try {
    content = readFileSync(path, 'utf-8').trim();
    if (!content) return [];
    const parsed = JSON.parse(content);
    return Array.isArray(parsed) ? parsed : [parsed];
  } catch {
    if (content === undefined) return [];
    try {
      const lines = content.split('\n').filter(l => l.trim());
      return lines.map(l => JSON.parse(l));
    } catch {
      const records = [];
      let depth = 0, inStr = false, esc = false, start = -1;
      for (let i = 0; i < content.length; i++) {
        const ch = content[i];
        if (inStr) {
          if (esc) esc = false;
          else if (ch === '\\') esc = true;
          else if (ch === '"') inStr = false;
          continue;
        }
        if (ch === '"') { inStr = true; continue; }
        if (ch === '{') { if (depth === 0) start = i; depth++; }
        else if (ch === '}') {
          depth--;
          if (depth === 0 && start >= 0) {
            try { records.push(JSON.parse(content.slice(start, i + 1))); } catch {}
            start = -1;
          }
        }
      }
      return records;
    }
  }
}

if (existsSync(tmpDir)) rmSync(tmpDir, { recursive: true });
mkdirSync(tmpDir, { recursive: true });

function test(name, content, expectLen, expectCheck) {
  const safeName = name.replace(/[^a-z0-9]/gi, '_');
  const f = join(tmpDir, `${safeName}.jsonl`);
  writeFileSync(f, content);
  const result = readJsonl(f);
  const lenOk = result.length === expectLen;
  const checkOk = !expectCheck || expectCheck(result);
  if (lenOk && checkOk) {
    console.log(`✓ ${name}: got ${result.length} (expected ${expectLen})`);
    return true;
  } else {
    console.log(`✗ ${name}: got ${result.length} (expected ${expectLen})`);
    if (!lenOk) console.log(`  result=${JSON.stringify(result.slice(0, 3))}${result.length > 3 ? '...' : ''}`);
    if (!checkOk) console.log(`  expectCheck failed`);
    return false;
  }
}

let passed = 0, failed = 0;

// Format 1: Single prettified JSON object
if (test('prettified single object', JSON.stringify({ name: 'test', value: 42 }, null, 2), 1)) passed++; else failed++;

// Format 2: JSON array of objects
if (test('JSON array of 2 objects', JSON.stringify([{ a: 1 }, { b: 2 }]), 2)) passed++; else failed++;

// Format 3: Standard JSONL
if (test('single JSONL line', JSON.stringify({ x: 1 }), 1)) passed++; else failed++;
if (test('JSONL 3 lines', '{"a":1}\n{"b":2}\n{"c":3}', 3)) passed++; else failed++;
if (test('JSONL with empty lines', '{"a":1}\n\n{"b":2}\n\n', 2)) passed++; else failed++;

// Format 4: Multiple prettified objects
if (test('two prettified objects', JSON.stringify({ id: 1 }, null, 2) + '\n' + JSON.stringify({ id: 2 }, null, 2), 2)) passed++; else failed++;

// Empty file
if (test('empty file', '', 0)) passed++; else failed++;
if (test('whitespace only', '   \n\n  ', 0)) passed++; else failed++;

// Unicode
if (test('unicode in JSONL', JSON.stringify({ text: '你好世界🌍', emoji: '🎉' }), 1, r => r[0].text === '你好世界🌍')) passed++; else failed++;

// Escape characters
if (test('escape chars', JSON.stringify({ msg: 'line1\\nline2', path: 'C:\\\\Users\\\\test' }), 1, r => r[0].msg.includes('line1'))) passed++; else failed++;

// Edge cases
if (test('empty object', '{}', 1, r => typeof r[0] === 'object' && Object.keys(r[0]).length === 0)) passed++; else failed++;
if (test('nested with brace string', JSON.stringify({ outer: { inner: '{ "nested": true }' } }, null, 2), 1)) passed++; else failed++;
if (test('array mixed types', '[1, "two", null, true, {"a":1}]', 5)) passed++; else failed++;
if (test('nested array', JSON.stringify([[1, 2], [3, 4]], null, 2), 2, r => Array.isArray(r[0]))) passed++; else failed++;
if (test('deeply nested', JSON.stringify({ l1: { l2: { l3: { l4: { l5: 'deep' } } } } }, null, 2), 1, r => r[0].l1.l2.l3.l4.l5 === 'deep')) passed++; else failed++;
if (test('trailing newline', JSON.stringify({ a: 1 }, null, 2) + '\n', 1)) passed++; else failed++;
if (test('JSONL trailing newline', '{"a":1}\n{"b":2}\n', 2)) passed++; else failed++;
if (test('array single element', '[{"only": 1}]', 1)) passed++; else failed++;
if (test('object with array val', JSON.stringify({ items: [1, 2, 3] }, null, 2), 1, r => Array.isArray(r[0].items))) passed++; else failed++;
if (test('multi prettified no trailing', JSON.stringify({ a: 1 }, null, 2) + '\n' + JSON.stringify({ b: 2 }, null, 2), 2)) passed++; else failed++;

// Real data simulation: facts.jsonl style
const factsContent = JSON.stringify({ fact_id: 'test_fact_1', content: 'The sky is blue', confidence: 0.95, recorded_at: '2026-11-15T00:00:00Z', provenance: 'user_input' }, null, 2);
if (test('facts.jsonl style', factsContent, 1, r => r[0].fact_id === 'test_fact_1')) passed++; else failed++;

// Append mode: two objects written sequentially
const appendFile = join(tmpDir, 'append_test.jsonl');
if (existsSync(appendFile)) unlinkSync(appendFile);
appendFileSync(appendFile, JSON.stringify({ step: 1 }, null, 2) + '\n');
appendFileSync(appendFile, JSON.stringify({ step: 2 }, null, 2) + '\n');
const appendResult = readJsonl(appendFile);
const appendOk = appendResult.length === 2 && appendResult[0].step === 1 && appendResult[1].step === 2;
if (appendOk) {
  passed++;
  console.log(`✓ append mode (two objects): got ${appendResult.length} (expected 2)`);
} else {
  failed++;
  console.log(`✗ append mode (two objects): got ${appendResult.length} (expected 2), result=${JSON.stringify(appendResult)}`);
}
unlinkSync(appendFile);

// Cleanup
rmSync(tmpDir, { recursive: true });

console.log(`\n${passed}/${passed + failed} tests passed`);
if (failed > 0) process.exit(1);
