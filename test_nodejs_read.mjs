// PI-0.1 Regression Tests for Node.js readJsonl
// Imports the ACTUAL readJsonl from mcp/server.mjs — no copy-paste of production code.
import { readFileSync, writeFileSync, unlinkSync, appendFileSync, readdirSync, existsSync, rmdirSync, mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { readJsonl } from './mcp/server.mjs';

const testTmpDir = join(tmpdir(), `pi-0.1-readjsonl-test-${Date.now()}-${Math.random().toString(36).slice(2)}`);
mkdirSync(testTmpDir, { recursive: true });

function cleanup() {
  try {
    if (existsSync(testTmpDir)) {
      for (const entry of readdirSync(testTmpDir, { withFileTypes: true })) {
        const fullPath = join(testTmpDir, entry.name);
        if (entry.isDirectory()) {
          const subEntries = readdirSync(fullPath);
          for (const sub of subEntries) unlinkSync(join(fullPath, sub));
          rmdirSync(fullPath, { recursive: true, force: true });
        } else { unlinkSync(fullPath); }
      }
      rmdirSync(testTmpDir, { recursive: true, force: true });
    }
  } catch {}
}

const originalExit = process.exit;
process.on('exit', cleanup);
process.on('SIGINT', () => { cleanup(); originalExit(130); });
process.on('SIGTERM', () => { cleanup(); originalExit(143); });

function testPath(name) {
  const safeName = name.replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '').slice(0, 60);
  return join(testTmpDir, `${safeName}.jsonl`);
}

function test(name, content, expectLen, expectCheck) {
  const f = testPath(name);
  writeFileSync(f, content);
  try {
    const result = readJsonl(f);
    const lenOk = result.length === expectLen;
    const checkOk = !expectCheck || expectCheck(result);
    if (lenOk && checkOk) { console.log(`\u2713 ${name}: got ${result.length} (expected ${expectLen})`); return true; }
    else { console.log(`\u2717 ${name}: got ${result.length} (expected ${expectLen})`); if (!lenOk) console.log(`  result=${JSON.stringify(result.slice(0, 3))}${result.length > 3 ? '...' : ''}`); if (!checkOk) console.log('  expectCheck failed'); return false; }
  } finally { try { unlinkSync(f); } catch {} }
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

// Empty / whitespace files
if (test('empty file', '', 0)) passed++; else failed++;
if (test('whitespace only', '   \n\n  ', 0)) passed++; else failed++;

// Unicode & escape characters
if (test('unicode in JSONL', JSON.stringify({ text: '你好世界🌍', emoji: '🎉' }), 1, r => r[0].text === '你好世界🌍')) passed++; else failed++;
if (test('escape chars', JSON.stringify({ msg: 'line1\\nline2', path: 'C:\\Users\\test' }), 1, r => r[0].msg.includes('line1'))) passed++; else failed++;

// Edge cases: empty object, nested, arrays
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
const appendFile = testPath('append_mode');
appendFileSync(appendFile, JSON.stringify({ step: 1 }, null, 2) + '\n');
appendFileSync(appendFile, JSON.stringify({ step: 2 }, null, 2) + '\n');
try {
  const appendResult = readJsonl(appendFile);
  const appendOk = appendResult.length === 2 && appendResult[0].step === 1 && appendResult[1].step === 2;
  if (appendOk) { passed++; console.log(`\u2713 append mode (two objects): got ${appendResult.length} (expected 2)`); }
  else { failed++; console.log(`\u2717 append mode (two objects): got ${appendResult.length} (expected 2), result=${JSON.stringify(appendResult)}`); }
} finally { try { unlinkSync(appendFile); } catch {} }

// ===========================
// Boundary compatibility tests
// ===========================

// B1: Top-level JSON scalar (number)
if (test('scalar number', '42', 1, r => r[0] === 42)) passed++; else failed++;

// B2: Top-level JSON scalar (string)
if (test('scalar string', '"hello"', 1, r => r[0] === 'hello')) passed++; else failed++;

// B3: Top-level JSON scalar (boolean)
if (test('scalar boolean', 'true', 1, r => r[0] === true)) passed++; else failed++;

// B4: Top-level JSON scalar (null)
if (test('scalar null', 'null', 1, r => r[0] === null)) passed++; else failed++;

// B5: Corrupted outer object followed by valid object
// The scanner should skip corrupted and find the valid object.
const corruptedOuter = '{"broken": value}';
const mixedCorrupted = corruptedOuter + '\n' + JSON.stringify({ valid: true });
if (test('corrupted outer + valid object', mixedCorrupted, 1, r => r[0].valid === true)) passed++; else failed++;

// B6: Corrupted outer object followed by nested object (scanner should find nested)
const corruptedMixed = corruptedOuter + ' ' + JSON.stringify({ nested: { deep: 'value' } });
if (test('corrupted outer + nested object', corruptedMixed, 1, r => r[0].nested.deep === 'value')) passed++; else failed++;

// B7: Nested object embedded within text (scanner should extract it)
const nestedInText = 'prefix { "id": 1 } suffix';
if (test('nested object in text', nestedInText, 1, r => r[0].id === 1)) passed++; else failed++;

// B8: Multiple nested objects with non-JSON between them
const multiNested = JSON.stringify({ a: 1 }, null, 2) + '\nRANDOM TEXT\n' + JSON.stringify({ b: 2 }, null, 2);
if (test('multiple nested with non-JSON between', multiNested, 2, r => r[0].a === 1 && r[1].b === 2)) passed++; else failed++;

// B9: Only non-JSON text (scanner finds no objects)
if (test('only non-JSON text', 'this is just plain text with no json', 0)) passed++; else failed++;

// B10: Object with trailing non-JSON after closing brace
const trailingText = JSON.stringify({ key: 'value' }) + ' garbage after';
if (test('object with trailing non-JSON', trailingText, 1, r => r[0].key === 'value')) passed++; else failed++;

// B11: Empty braces with trailing non-JSON
const emptyBracesTrailing = '{}' + ' more stuff';
if (test('empty object with trailing', emptyBracesTrailing, 1, r => typeof r[0] === 'object' && Object.keys(r[0]).length === 0)) passed++; else failed++;

// B12: Malformed JSON object followed by valid JSONL
// Note: unclosed outer `{` swallows all subsequent content in scan mode.
// Expected: 0 records (scanner cannot recover from unclosed outer brace).
const malformed = '{ "incomplete": true' + '\n' + '{"a":1}\n{"b":2}';
if (test('malformed object + valid JSONL', malformed, 0)) passed++; else failed++;

// B13: Unicode in corrupted context
const corruptedUnicode = '{"broken": \u00e9}';
const unicodeMixed = corruptedUnicode + ' ' + JSON.stringify({ text: '你好' });
if (test('corrupted + unicode object', unicodeMixed, 1, r => r[0].text === '你好')) passed++; else failed++;

// B14: Empty lines between objects in scan mode
const emptyLineMixed = JSON.stringify({ x: 1 }) + '\n\n' + JSON.stringify({ y: 2 });
if (test('objects with empty lines (scan)', emptyLineMixed, 2, r => r[0].x === 1 && r[1].y === 2)) passed++; else failed++;

console.log(`\n${passed}/${passed + failed} tests passed`);
if (failed > 0) {
  console.log(`${failed} test(s) FAILED`);
  process.exit(1);
} else {
  console.log('All tests passed.');
}
cleanup();