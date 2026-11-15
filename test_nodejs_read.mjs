// PI-0.1 Regression Tests for Node.js readJsonl
// Uses node:assert/strict for full result assertions.
// Imports the ACTUAL readJsonl from mcp/server.mjs.
import assert from 'node:assert/strict';
import { readFileSync, writeFileSync, unlinkSync, appendFileSync, readdirSync, existsSync, rmdirSync, mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { readJsonl } from './mcp/server.mjs';

// ===========================
// Temp directory with cleanup
// ===========================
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


// ===========================
// Format 1: Single prettified JSON object
// ===========================
const prettifiedSingle = testPath('prettified_single_object');
writeFileSync(prettifiedSingle, JSON.stringify({ name: 'test', value: 42 }, null, 2));
const r1 = readJsonl(prettifiedSingle);
assert.strictEqual(r1.length, 1, 'prettified single object count');
assert.deepStrictEqual(r1[0], { name: 'test', value: 42 }, 'prettified single object');

// ===========================
// Format 2: JSON array of objects
// ===========================
const jsonArray = testPath('json_array_of_objects');
writeFileSync(jsonArray, JSON.stringify([{ a: 1 }, { b: 2 }]));
const r2 = readJsonl(jsonArray);
assert.strictEqual(r2.length, 2, 'JSON array count');
assert.deepStrictEqual(r2, [{ a: 1 }, { b: 2 }], 'JSON array content');

// ===========================
// Format 3: Standard JSONL
// ===========================
const jsonlSingle = testPath('single_jsonl_line');
writeFileSync(jsonlSingle, JSON.stringify({ x: 1 }));
const r3 = readJsonl(jsonlSingle);
assert.strictEqual(r3.length, 1, 'single JSONL count');
assert.deepStrictEqual(r3[0], { x: 1 }, 'single JSONL content');

const jsonlThree = testPath('jsonl_3_lines');
writeFileSync(jsonlThree, '{"a":1}\n{"b":2}\n{"c":3}');
const r4 = readJsonl(jsonlThree);
assert.strictEqual(r4.length, 3, 'JSONL 3 lines count');
assert.deepStrictEqual(r4, [{ a: 1 }, { b: 2 }, { c: 3 }], 'JSONL 3 lines content');

const jsonlEmptyLines = testPath('jsonl_with_empty_lines');
writeFileSync(jsonlEmptyLines, '{"a":1}\n\n{"b":2}\n\n');
const r5 = readJsonl(jsonlEmptyLines);
assert.strictEqual(r5.length, 2, 'JSONL with empty lines count');
assert.deepStrictEqual(r5, [{ a: 1 }, { b: 2 }], 'JSONL with empty lines content');

// ===========================
// Format 4: Multiple prettified objects
// ===========================
const prettifiedMulti = testPath('two_prettified_objects');
writeFileSync(prettifiedMulti, JSON.stringify({ id: 1 }, null, 2) + '\n' + JSON.stringify({ id: 2 }, null, 2));
const r6 = readJsonl(prettifiedMulti);
assert.strictEqual(r6.length, 2, 'two prettified objects count');
assert.deepStrictEqual(r6, [{ id: 1 }, { id: 2 }], 'two prettified objects content');

// ===========================
// Empty / whitespace files
// ===========================
const emptyFile = testPath('empty_file');
writeFileSync(emptyFile, '');
const r7 = readJsonl(emptyFile);
assert.deepStrictEqual(r7, [], 'empty file returns empty array');

const whitespaceOnly = testPath('whitespace_only');
writeFileSync(whitespaceOnly, '   \n\n  ');
const r8 = readJsonl(whitespaceOnly);
assert.deepStrictEqual(r8, [], 'whitespace only returns empty array');

// ===========================
// Unicode & escape characters
// ===========================
const unicodeInJsonl = testPath('unicode_in_jsonl');
writeFileSync(unicodeInJsonl, JSON.stringify({ text: '\u4f60\u597d\u4e16\u754c\u{1f30d}', emoji: '\u{1f389}' }));
const r9 = readJsonl(unicodeInJsonl);
assert.strictEqual(r9.length, 1, 'unicode count');
assert.strictEqual(r9[0].text, '\u4f60\u597d\u4e16\u754c\u{1f30d}', 'unicode text');
assert.strictEqual(r9[0].emoji, '\u{1f389}', 'unicode emoji');

const escapeChars = testPath('escape_chars');
writeFileSync(escapeChars, JSON.stringify({ msg: 'line1\\nline2', path: 'C:\\Users\\test' }));
const r10 = readJsonl(escapeChars);
assert.strictEqual(r10.length, 1, 'escape chars count');
assert.deepStrictEqual(r10[0], { msg: 'line1\\nline2', path: 'C:\\Users\\test' }, 'escape chars content');

// ===========================
// Edge cases: empty object, nested, arrays
// ===========================
const emptyObject = testPath('empty_object');
writeFileSync(emptyObject, '{}');
const r11 = readJsonl(emptyObject);
assert.strictEqual(r11.length, 1, 'empty object count');
assert.deepStrictEqual(r11[0], {}, 'empty object content');

const nestedWithBrace = testPath('nested_with_brace_string');
writeFileSync(nestedWithBrace, JSON.stringify({ text: '{not json}', nested: { deep: 'value' } }));
const r12 = readJsonl(nestedWithBrace);
assert.strictEqual(r12.length, 1, 'nested with brace string count');
assert.deepStrictEqual(r12[0], { text: '{not json}', nested: { deep: 'value' } }, 'nested with brace string content');

const arrayMixed = testPath('array_mixed_types');
writeFileSync(arrayMixed, '[1, "two", true, null, {"five": 5}]');
const r13 = readJsonl(arrayMixed);
assert.strictEqual(r13.length, 5, 'array mixed types count');
assert.deepStrictEqual(r13, [1, 'two', true, null, { five: 5 }], 'array mixed types content');

const nestedArray = testPath('nested_array');
writeFileSync(nestedArray, JSON.stringify({ data: [[1, 2], [3, 4]], meta: 'test' }));
const r14 = readJsonl(nestedArray);
assert.strictEqual(r14.length, 1, 'nested array count');
assert.deepStrictEqual(r14[0], { data: [[1, 2], [3, 4]], meta: 'test' }, 'nested array content');

const deeplyNested = testPath('deeply_nested');
writeFileSync(deeplyNested, JSON.stringify({ a: { b: { c: { d: { e: 'deep' } } } } }));
const r15 = readJsonl(deeplyNested);
assert.strictEqual(r15.length, 1, 'deeply nested count');
assert.deepStrictEqual(r15[0], { a: { b: { c: { d: { e: 'deep' } } } } }, 'deeply nested content');

const trailingNewline = testPath('trailing_newline');
writeFileSync(trailingNewline, JSON.stringify({ key: 'value' }) + '\n');
const r16 = readJsonl(trailingNewline);
assert.strictEqual(r16.length, 1, 'trailing newline count');
assert.deepStrictEqual(r16[0], { key: 'value' }, 'trailing newline content');

const jsonlTrailingNewline = testPath('jsonl_trailing_newline');
writeFileSync(jsonlTrailingNewline, '{"a":1}\n{"b":2}\n');
const r17 = readJsonl(jsonlTrailingNewline);
assert.strictEqual(r17.length, 2, 'JSONL trailing newline count');
assert.deepStrictEqual(r17, [{ a: 1 }, { b: 2 }], 'JSONL trailing newline content');

const arraySingleElement = testPath('array_single_element');
writeFileSync(arraySingleElement, '[{"only": 1}]');
const r18 = readJsonl(arraySingleElement);
assert.strictEqual(r18.length, 1, 'array single element count');
assert.deepStrictEqual(r18[0], { only: 1 }, 'array single element content');

const objectWithArrayVal = testPath('object_with_array_val');
writeFileSync(objectWithArrayVal, JSON.stringify({ items: [1, 2, 3], name: 'list' }));
const r19 = readJsonl(objectWithArrayVal);
assert.strictEqual(r19.length, 1, 'object with array val count');
assert.deepStrictEqual(r19[0], { items: [1, 2, 3], name: 'list' }, 'object with array val content');

const multiPrettifiedNoTrailing = testPath('multi_prettified_no_trailing');
writeFileSync(multiPrettifiedNoTrailing, JSON.stringify({ id: 1 }, null, 2) + '\n' + JSON.stringify({ id: 2 }, null, 2));
const r20 = readJsonl(multiPrettifiedNoTrailing);
assert.strictEqual(r20.length, 2, 'multi prettified no trailing count');
assert.deepStrictEqual(r20, [{ id: 1 }, { id: 2 }], 'multi prettified no trailing content');

const factsStyle = testPath('facts_jsonl_style');
writeFileSync(factsStyle, JSON.stringify({ fact_id: 'f1', value: 'test', timestamp: '2024-01-01T00:00:00Z' }));
const r21 = readJsonl(factsStyle);
assert.strictEqual(r21.length, 1, 'facts.jsonl style count');
assert.deepStrictEqual(r21[0], { fact_id: 'f1', value: 'test', timestamp: '2024-01-01T00:00:00Z' }, 'facts.jsonl style content');

// ===========================
// Append mode
// ===========================
const appendFile = testPath('append_mode');
writeFileSync(appendFile, JSON.stringify({ first: 1 }));
appendFileSync(appendFile, JSON.stringify({ second: 2 }));
const r22 = readJsonl(appendFile);
assert.strictEqual(r22.length, 2, 'append mode two objects count');
assert.deepStrictEqual(r22, [{ first: 1 }, { second: 2 }], 'append mode two objects content');

// ===========================
// Boundary: top-level scalars
// ===========================
const scalarNumber = testPath('scalar_number');
writeFileSync(scalarNumber, '42');
const r23 = readJsonl(scalarNumber);
assert.strictEqual(r23.length, 1, 'scalar number count');
assert.deepStrictEqual(r23[0], 42, 'scalar number content');

const scalarString = testPath('scalar_string');
writeFileSync(scalarString, '"hello"');
const r24 = readJsonl(scalarString);
assert.strictEqual(r24.length, 1, 'scalar string count');
assert.deepStrictEqual(r24[0], 'hello', 'scalar string content');

const scalarBoolean = testPath('scalar_boolean');
writeFileSync(scalarBoolean, 'true');
const r25 = readJsonl(scalarBoolean);
assert.strictEqual(r25.length, 1, 'scalar boolean count');
assert.deepStrictEqual(r25[0], true, 'scalar boolean content');

const scalarNull = testPath('scalar_null');
writeFileSync(scalarNull, 'null');
const r26 = readJsonl(scalarNull);
assert.strictEqual(r26.length, 1, 'scalar null count');
assert.deepStrictEqual(r26[0], null, 'scalar null content');

// ===========================
// Boundary: corrupted objects
// ===========================
const corruptedOuter = '{"broken": value}';
const mixedCorrupted = corruptedOuter + '\n' + JSON.stringify({ valid: true });
writeFileSync(testPath('corrupted_outer_valid_object'), mixedCorrupted);
const r27 = readJsonl(testPath('corrupted_outer_valid_object'));
assert.strictEqual(r27.length, 1, 'corrupted outer + valid object count');
assert.deepStrictEqual(r27[0], { valid: true }, 'corrupted outer + valid object content');

const corruptedMixed = corruptedOuter + ' ' + JSON.stringify({ nested: { deep: 'value' } });
writeFileSync(testPath('corrupted_outer_nested'), corruptedMixed);
const r28 = readJsonl(testPath('corrupted_outer_nested'));
assert.strictEqual(r28.length, 1, 'corrupted outer + nested object count');
assert.deepStrictEqual(r28[0], { nested: { deep: 'value' } }, 'corrupted outer + nested object content');

// ===========================
// Boundary: nested objects in text
// ===========================
const nestedInText = 'prefix { "id": 1 } suffix';
writeFileSync(testPath('nested_object_in_text'), nestedInText);
const r29 = readJsonl(testPath('nested_object_in_text'));
assert.strictEqual(r29.length, 1, 'nested object in text count');
assert.deepStrictEqual(r29[0], { id: 1 }, 'nested object in text content');

const multiNested = JSON.stringify({ a: 1 }, null, 2) + '\nRANDOM TEXT\n' + JSON.stringify({ b: 2 }, null, 2);
writeFileSync(testPath('multiple_nested_non_json'), multiNested);
const r30 = readJsonl(testPath('multiple_nested_non_json'));
assert.strictEqual(r30.length, 2, 'multiple nested with non-JSON between count');
assert.deepStrictEqual(r30, [{ a: 1 }, { b: 2 }], 'multiple nested with non-JSON between content');

const onlyNonJson = 'this is just plain text with no json';
writeFileSync(testPath('only_non_json_text'), onlyNonJson);
const r31 = readJsonl(testPath('only_non_json_text'));
assert.deepStrictEqual(r31, [], 'only non-JSON text returns empty array');

const trailingText = JSON.stringify({ key: 'value' }) + ' garbage after';
writeFileSync(testPath('object_trailing_non_json'), trailingText);
const r32 = readJsonl(testPath('object_trailing_non_json'));
assert.strictEqual(r32.length, 1, 'object with trailing non-JSON count');
assert.deepStrictEqual(r32[0], { key: 'value' }, 'object with trailing non-JSON content');

const emptyBracesTrailing = '{}' + ' more stuff';
writeFileSync(testPath('empty_object_trailing'), emptyBracesTrailing);
const r33 = readJsonl(testPath('empty_object_trailing'));
assert.strictEqual(r33.length, 1, 'empty object with trailing count');
assert.deepStrictEqual(r33[0], {}, 'empty object with trailing content');

// Malformed unclosed outer brace swallows subsequent content
const malformed = '{ "incomplete": true' + '\n' + '{"a":1}\n{"b":2}';
writeFileSync(testPath('malformed_object_valid_jsonl'), malformed);
const r34 = readJsonl(testPath('malformed_object_valid_jsonl'));
assert.deepStrictEqual(r34, [], 'malformed object + valid JSONL returns empty (unclosed brace swallows)');

const corruptedUnicode = '{"broken": \u00e9}';
const unicodeMixed = corruptedUnicode + ' ' + JSON.stringify({ text: '\u4f60\u597d' });
writeFileSync(testPath('corrupted_unicode_object'), unicodeMixed);
const r35 = readJsonl(testPath('corrupted_unicode_object'));
assert.strictEqual(r35.length, 1, 'corrupted + unicode object count');
assert.deepStrictEqual(r35[0], { text: '\u4f60\u597d' }, 'corrupted + unicode object content');

const emptyLineMixed = JSON.stringify({ x: 1 }) + '\n\n' + JSON.stringify({ y: 2 });
writeFileSync(testPath('objects_empty_lines_scan'), emptyLineMixed);
const r36 = readJsonl(testPath('objects_empty_lines_scan'));
assert.strictEqual(r36.length, 2, 'objects with empty lines (scan) count');
assert.deepStrictEqual(r36, [{ x: 1 }, { y: 2 }], 'objects with empty lines (scan) content');

// ===========================
// Summary
// ===========================
console.log('All 36 tests passed.');
cleanup();
