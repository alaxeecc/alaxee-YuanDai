// PI-0.1 Data-Driven Cross-Language JSONL Read Tests
import assert from 'node:assert/strict';
import { readFileSync, writeFileSync, unlinkSync, readdirSync, existsSync, rmdirSync, mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { readJsonl } from './mcp/server.mjs';

const testTmpDir = join(tmpdir(), `pi-0.1-dd-test-${Date.now()}-${Math.random().toString(36).slice(2)}`);
mkdirSync(testTmpDir, { recursive: true });

function cleanup() {
  try {
    if (existsSync(testTmpDir)) {
      for (const entry of readdirSync(testTmpDir, { withFileTypes: true })) {
        const fp = join(testTmpDir, entry.name);
        if (entry.isDirectory()) rmdirSync(fp, { recursive: true, force: true });
        else unlinkSync(fp);
      }
      rmdirSync(testTmpDir, { recursive: true, force: true });
    }
  } catch {}
}

process.on('exit', cleanup);
process.on('SIGINT', () => { cleanup(); process.exit(130); });
process.on('SIGTERM', () => { cleanup(); process.exit(143); });

function makePath(name) {
  const s = name.replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '').slice(0, 60);
  return join(testTmpDir, `${s}.jsonl`);
}

const tdPath = join(process.cwd(), 'test_data.jsonl');
const lines = readFileSync(tdPath, 'utf-8').split('\n').filter(l => l.trim());
const cases = lines.map(l => JSON.parse(l));

console.log(`Loaded ${cases.length} test cases from test_data.jsonl`);

let passed = 0, failed = 0, hadException = false;
for (const tc of cases) {
  const p = makePath(tc.name);
  try {
    writeFileSync(p, tc.content, 'utf-8');
    if (tc.expected_error) {
      // This test expects an error to be thrown
      const result = readJsonl(p);
      console.error(`  FAIL: ${tc.name}`);
      console.error(`    Expected error: ${tc.expected_error}`);
      console.error(`    Got result: ${JSON.stringify(result)}`);
      failed++;
    } else {
      const result = readJsonl(p);
      assert.deepStrictEqual(result, tc.expected);
      console.log(`  PASS: ${tc.name}`);
      passed++;
    }
  } catch (e) {
    if (tc.expected_error) {
      // Exception was thrown as expected - check error type
      const isMatch =
        (tc.expected_error === "NUMERIC_CONTRACT" && e.constructor.name === "NumericContractError") ||
        (tc.expected_error === "FILE_DECODE_ERROR" && e.constructor.name === "FileDecodeError") ||
        (tc.expected_error === "FILE_READ_ERROR" && e.constructor.name === "FileReadError") ||
        e.message.includes(tc.expected_error);
      if (isMatch) {
        console.log(`  PASS: ${tc.name}`);
        passed++;
      } else {
        console.error(`  FAIL: ${tc.name}`);
        console.error(`    Expected error containing: ${tc.expected_error}`);
        console.error(`    Got exception: ${e.message}`);
        hadException = true;
        failed++;
      }
    } else {
      console.error(`  FAIL: ${tc.name}`);
      console.error(`    Expected: ${JSON.stringify(tc.expected)}`);
      if (e instanceof assert.AssertionError) {
        console.error(`    Got:      ${JSON.stringify(e.actual)}`);
      } else {
        console.error(`    Exception: ${e.message}`);
        hadException = true;
      }
      failed++;
    }
  } finally {
    try { unlinkSync(p); } catch {}
  }
}

console.log(`\n${passed}/${cases.length} tests passed`);
if (failed > 0) process.exit(1);
