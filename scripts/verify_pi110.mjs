#!/usr/bin/env node
/** PI-1.10 offline raw-JSON verification. Public synthetic inputs only; no server. */
import assert from 'node:assert/strict';
import { accessSync, constants, copyFileSync, existsSync, lstatSync, mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';

const root = fileURLToPath(new URL('../', import.meta.url)), base = 'contracts/memory-api/', unit = base + 'raw-json/';
const files = [...['decode.mjs', 'request.mjs', 'fixtures.mjs', 'test.mjs'].map(f => unit + f),
  base + 'validate.mjs', base + 'v0.1/schema.json', base + 'v0.1/operations.json', base + 'package.json', base + 'package-lock.json', 'scripts/verify_pi110.mjs'];
const read = p => readFileSync(p, 'utf8');
const digest = p => createHash('sha256').update(readFileSync(p)).digest('hex');
const fingerprint = (where, paths) => Object.fromEntries(paths.map(p => {
  assert.ok(lstatSync(join(where, p)).isFile(), 'NONREGULAR_INPUT'); return [p, digest(join(where, p))];
}));
const ids = Array.from({ length: 48 }, (_, i) => `J${String(i + 1).padStart(2, '0')}`);
function inventory(source) {
  const found = [...source.matchAll(/^test\('(J\d{2}) [^']+', \(\) => \{/gm)].map(m => m[1]);
  assert.ok(found.length, 'EMPTY_INVENTORY'); assert.equal(new Set(found).size, found.length, 'DUPLICATE_INVENTORY');
  assert.deepEqual(found, ids, 'INVENTORY_DRIFT'); return found;
}
function summary(text, expected = ids, allowFailures = false) {
  const count = name => {
    const matches = [...text.matchAll(new RegExp(`^# ${name} (\\d+)$`, 'gm'))];
    assert.equal(matches.length, 1, 'MISSING_TAP_SUMMARY'); return Number(matches[0][1]);
  };
  const s = { unit: 'node_test_methods', total: count('tests'), passed: count('pass'), failed: count('fail'),
    cancelled: count('cancelled'), skipped: count('skipped'), todo: count('todo') };
  assert.equal(s.total, expected.length, 'TEST_COUNT_MISMATCH'); assert.equal(s.cancelled + s.skipped + s.todo, 0, 'NONPASS_TESTS');
  assert.deepEqual([...text.matchAll(/^# Subtest: (J\d{2}) /gm)].map(m => m[1]), expected, 'DISCOVERY_MISMATCH');
  assert.equal(s.passed + s.failed, s.total, 'INCOMPLETE_TESTS'); if (!allowFailures) assert.equal(s.failed, 0, 'TEST_SUITE_FAILED'); return s;
}
const report = {
  scope: 'PI-1.10 bounded raw JSON decoding and API 0.1 pre-auth request validation; synthetic offline, not HTTP/Auth or dispatch',
  status: 'running', started_utc: new Date().toISOString(), environment: { platform: process.platform, arch: process.arch, node: process.version },
  input_policy: 'Ten named public files and six existing pinned development package manifests; package code reused, not a hermetic or security sandbox.',
  runner_controls: [], exclusions: ['real memory/private checkpoint/user computer', 'cloud/DB/ports/HTTP/MCP/model calls',
    'HTTP framing/headers/Content-Length/Transfer-Encoding/content encoding/decompression/TLS', 'slow-client timeout, connection/concurrency/rate/process memory limits',
    'authentication/authorization/sensitive-content detection', 'operation dispatch, writes/receipts/canonical request digests',
    'current Source/Evidence permissions, provenance integration or final publication', 'persistence/deletion/backup/restore', 'Windows/client acceptance'],
};
let staged, reportPath;
function run(args, expectedExit = 0) {
  const env = { PATH: dirname(process.execPath), LANG: 'C.UTF-8', TZ: 'UTC', NODE_OPTIONS: '', NODE_DISABLE_COMPILE_CACHE: '1' };
  const c = spawnSync(process.execPath, args, { cwd: staged, env, encoding: 'utf8', timeout: 30000, maxBuffer: 4 * 1024 * 1024 });
  assert.ifError(c.error); assert.equal(c.signal, null, 'CHILD_SIGNAL'); assert.equal(c.status, expectedExit, 'CHILD_EXIT_MISMATCH'); return c;
}
try {
  if (process.argv.length === 4 && process.argv[2] === '--report') {
    const proposed = resolve(process.argv[3]); assert.equal(proposed, join(root, 'docs/verification/pi110-validation.json'), 'REPORT_PATH_NOT_ALLOWED'); reportPath = proposed;
  } else assert.equal(process.argv.length, 2, 'USAGE_ERROR');
  accessSync(process.execPath, constants.X_OK);
  const pkg = JSON.parse(read(join(root, base, 'package.json'))), lock = JSON.parse(read(join(root, base, 'package-lock.json')));
  assert.equal(pkg.private, true); assert.equal(pkg.dependencies, undefined);
  assert.deepEqual(pkg.devDependencies, { ajv: '8.20.0', 'ajv-formats': '3.0.1' }); assert.deepEqual(lock.packages[''].devDependencies, pkg.devDependencies);
  const installedPaths = [], versions = {};
  for (const [p, spec] of Object.entries(lock.packages)) {
    if (!p) continue;
    assert.match(p, /^node_modules\/(?:@[^/]+\/)?[^/]+$/); assert.equal(spec.dev, true); assert.ok(!spec.hasInstallScript);
    assert.ok(spec.resolved.startsWith('https://registry.npmjs.org/')); assert.ok(spec.integrity.startsWith('sha512-'));
    const f = base + p + '/package.json', installed = JSON.parse(read(join(root, f)));
    assert.equal(installed.version, spec.version); installedPaths.push(f); versions[installed.name] = installed.version;
  }
  assert.equal(installedPaths.length, 6, 'DEPENDENCY_INVENTORY_DRIFT'); report.environment.existing_development_dependencies = versions;
  assert.equal(files.length, 10); report.inputs_sha256 = fingerprint(root, files); report.installed_manifest_sha256 = fingerprint(root, installedPaths);
  const scratch = join(root, base, '.scratch'); mkdirSync(scratch, { recursive: true }); assert.ok(lstatSync(scratch).isDirectory(), 'SCRATCH_SYMLINK_NOT_ALLOWED');
  staged = mkdtempSync(join(scratch, 'pi110-'));
  for (const f of files) { const destination = join(staged, f); mkdirSync(dirname(destination), { recursive: true }); copyFileSync(join(root, f), destination); }
  symlinkSync(join(root, base, 'node_modules'), join(staged, base, 'node_modules'), 'dir');
  const syntaxFiles = files.filter(f => f.endsWith('.mjs')); for (const f of syntaxFiles) run(['--check', f]); report.syntax = { checked_modules: syntaxFiles.length };
  const source = read(join(staged, unit, 'test.mjs')); inventory(source);
  report.suites = { raw_json_request: summary(run(['--test', '--test-reporter=tap', unit + 'test.mjs']).stdout) };
  const controls = report.runner_controls;
  function tiny(name, contents, expectedExit, expectedError, expectedIds = ids) {
    const f = join(staged, name + '.test.mjs'); writeFileSync(f, contents);
    const c = run(['--test', '--test-reporter=tap', f], expectedExit);
    assert.throws(() => summary(c.stdout, expectedIds), e => e instanceof assert.AssertionError && e.message.includes(expectedError));
    controls.push({ name, kind: 'actual_node_process', observed_exit: c.status, detected: expectedError });
  }
  tiny('empty_test_discovery', '', 0, 'TEST_COUNT_MISMATCH');
  assert.throws(() => inventory(source + "\ntest('J01 duplicate synthetic method', () => {});\n"), e => e.message.includes('DUPLICATE_INVENTORY'));
  controls.push({ name: 'duplicate_literal_inventory', kind: 'inventory_check_only', detected: 'DUPLICATE_INVENTORY' });
  tiny('unexpected_test_count', "import test from 'node:test';test('synthetic one',()=>{});\n", 0, 'TEST_COUNT_MISMATCH');
  tiny('failed_assertion_is_not_pass', "import test from 'node:test';import assert from 'node:assert/strict';test('J01 synthetic fail',()=>assert.fail());\n", 1, 'TEST_SUITE_FAILED', ['J01']);
  tiny('skip_is_not_pass', "import test from 'node:test';test.skip('J01 synthetic skip',()=>{});\n", 0, 'NONPASS_TESTS', ['J01']);
  function mutation(name, file, from, to, requiredFailures) {
    const path = join(staged, unit, file), original = read(path); assert.equal(original.split(from).length, 2, 'MUTATION_TARGET_DRIFT');
    try {
      writeFileSync(path, original.replace(from, to));
      const c = run(['--test', '--test-reporter=tap', unit + 'test.mjs'], 1), s = summary(c.stdout, ids, true); assert.ok(s.failed > 0, 'MUTATION_SURVIVED');
      for (const id of requiredFailures) {
        const block = c.stdout.match(new RegExp(`^not ok \\d+ - ${id} [\\s\\S]*?(?=^# Subtest:|^1\\.\\.)`, 'm'))?.[0];
        assert.ok(block?.includes('ERR_ASSERTION'), 'EXPECTED_ASSERTION_NOT_OBSERVED');
      }
      controls.push({ name, kind: 'temporary_source_mutation', observed_exit: c.status, expected_assertion_tests: requiredFailures, failed_methods: s.failed });
    } finally { writeFileSync(path, original); }
  }
  mutation('ignore_decoded_duplicate_keys', 'decode.mjs', "if (keys.has(key)) stop('DUPLICATE_KEY');", '', ['J09', 'J10', 'J11']);
  mutation('allow_silent_decimal_rounding', 'decode.mjs', "if (decimal(lexeme) !== decimal(JSON.stringify(value))) stop('NUMBER_INVALID');", '', ['J15', 'J18', 'J19']);
  mutation('ignore_raw_snapshot_byte_limit', 'decode.mjs', "if (length > LIMITS.raw_bytes) stop('RAW_BYTES_EXCEEDED');", '', ['J20', 'J21', 'J45']);
  mutation('replace_invalid_utf8', 'decode.mjs', 'fatal: true, ignoreBOM: true', 'fatal: false, ignoreBOM: true', ['J05', 'J41']);
  mutation('skip_frozen_request_validation', 'request.mjs', 'const checked = validateRequest(request);', 'const checked = { valid: true };', ['J28', 'J29', 'J31']);
  mutation('ignore_cumulative_collection_limit', 'decode.mjs', "if (length > LIMITS.raw_bytes - used) stop('RAW_BYTES_EXCEEDED');", '', ['J38']);
  function fault(name, file, from, to, diagnostic) {
    const path = join(staged, unit, file), original = read(path); assert.equal(original.split(from).length, 2, 'FAULT_TARGET_DRIFT');
    const probe = join(staged, 'fault-probe.mjs');
    writeFileSync(probe, `import assert from 'node:assert/strict';\nimport {decodeMemoryRequest} from './${unit}request.mjs';\nimport {bytes,request} from './${unit}fixtures.mjs';\nconst result=decodeMemoryRequest(bytes(JSON.stringify(request())));\nassert.deepEqual(result,{valid:false,diagnostic:${JSON.stringify(diagnostic)},authorization_granted:false,http_status:503,response:{api_version:'0.1',request_id:null,operation:null,status:'error',error:{code:'UNAVAILABLE',retryable:true}}});\n`);
    try {
      writeFileSync(path, original.replace(from, to)); const c = run([probe]);
      controls.push({ name, kind: 'temporary_source_fault', observed_exit: c.status, observed_diagnostic: diagnostic });
    } finally { writeFileSync(path, original); }
  }
  fault('decoder_exception_is_body_free_unavailable', 'decode.mjs', 'const bytes = snapshot(input);', "throw new Error('synthetic-private-fragment'); const bytes = snapshot(input);", 'DECODE_UNAVAILABLE');
  fault('validator_exception_is_body_free_unavailable', 'request.mjs', 'const checked = validateRequest(request);', "throw new Error('synthetic-private-fragment'); const checked = validateRequest(request);", 'VALIDATION_UNAVAILABLE');
  assert.equal(controls.length, 13, 'CONTROL_INVENTORY_DRIFT');
  assert.deepEqual(fingerprint(root, files), report.inputs_sha256, 'SOURCE_CHANGED_DURING_RUN');
  assert.deepEqual(fingerprint(staged, files), report.inputs_sha256, 'STAGED_INPUT_CHANGED');
  assert.deepEqual(fingerprint(root, installedPaths), report.installed_manifest_sha256, 'INSTALLED_MANIFEST_CHANGED');
  report.input_fingerprints_unchanged = true; report.status = 'passed';
} catch (e) {
  report.status = 'failed'; report.failure = e instanceof assert.AssertionError ? 'VALIDATION_ASSERTION_FAILED' : 'VALIDATION_RUNNER_ERROR'; process.exitCode = 1;
} finally {
  if (staged) { rmSync(staged, { recursive: true, force: true }); report.disposable_copy_removed = !existsSync(staged); }
  report.finished_utc = new Date().toISOString();
  if (reportPath) {
    assert.ok(lstatSync(dirname(reportPath)).isDirectory(), 'REPORT_PARENT_SYMLINK_NOT_ALLOWED');
    if (existsSync(reportPath)) assert.ok(lstatSync(reportPath).isFile(), 'REPORT_SYMLINK_NOT_ALLOWED');
    writeFileSync(reportPath, JSON.stringify(report, null, 2) + '\n');
  }
  console.log(JSON.stringify(report, null, 2));
}
