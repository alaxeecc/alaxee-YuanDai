#!/usr/bin/env node
/** PI-1.8 isolated offline verification. Fixed public inputs only; never data/, DB, env credentials or network. */
import assert from 'node:assert/strict';
import { accessSync, constants, copyFileSync, existsSync, lstatSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';

const root = fileURLToPath(new URL('../', import.meta.url)), base = 'contracts/memory-api/', unit = base + 'provenance/';
const own = ['schema_source.mjs', 'schema.json', 'evaluate.mjs', 'fixtures.mjs', 'test.mjs'].map(f => unit + f);
const files = [...own, base + 'package.json', base + 'package-lock.json', base + 'validate.mjs',
  base + 'v0.1/schema.json', base + 'v0.1/operations.json', 'scripts/verify_pi18.mjs'];
const read = p => readFileSync(p, 'utf8');
const digest = p => createHash('sha256').update(readFileSync(p)).digest('hex');
const fingerprint = (where, paths) => Object.fromEntries(paths.map(p => {
  assert.ok(lstatSync(join(where, p)).isFile(), 'NONREGULAR_INPUT'); return [p, digest(join(where, p))];
}));
const ids = Array.from({ length: 40 }, (_, i) => `P${String(i + 1).padStart(2, '0')}`);
function inventory(source) {
  const found = [...source.matchAll(/^test\('(P\d{2}) [^']+', \(\) => \{/gm)].map(m => m[1]);
  assert.ok(found.length, 'EMPTY_INVENTORY');
  assert.equal(new Set(found).size, found.length, 'DUPLICATE_INVENTORY');
  assert.deepEqual(found, ids, 'INVENTORY_DRIFT'); return found;
}
function summary(text, expected = ids, allowFailures = false) {
  const count = name => {
    const matches = [...text.matchAll(new RegExp(`^# ${name} (\\d+)$`, 'gm'))];
    assert.equal(matches.length, 1, 'MISSING_TAP_SUMMARY'); return Number(matches[0][1]);
  };
  const s = { unit: 'node_test_methods', total: count('tests'), passed: count('pass'), failed: count('fail'),
    cancelled: count('cancelled'), skipped: count('skipped'), todo: count('todo') };
  assert.equal(s.total, expected.length, 'TEST_COUNT_MISMATCH');
  assert.equal(s.cancelled + s.skipped + s.todo, 0, 'NONPASS_TESTS');
  assert.deepEqual([...text.matchAll(/^# Subtest: (P\d{2}) /gm)].map(m => m[1]), expected, 'DISCOVERY_MISMATCH');
  assert.equal(s.passed + s.failed, s.total, 'INCOMPLETE_TESTS');
  if (!allowFailures) assert.equal(s.failed, 0, 'TEST_SUITE_FAILED');
  return s;
}
const report = {
  scope: 'PI-1.8 source and memory provenance constraints; pure synthetic metadata, not authorization or persistence',
  status: 'running', started_utc: new Date().toISOString(),
  environment: { platform: process.platform, arch: process.arch, node: process.version },
  input_policy: 'Eleven named public source/schema/package files and six existing pinned development package manifests only.',
  runner_controls: [],
  exclusions: ['real memory/private checkpoint/user computer', 'cloud resources/DB/SQL/HTTP/MCP/model calls',
    'actual consent or Evidence authentication', 'authoritative snapshot freshness/dependency completeness',
    'atomic revocation/publication/concurrency', 'physical retention/deletion/backup/restore',
    'raw JSON parser/credential detection', 'Profile/Card/Runtime/Companion application', 'Windows/client acceptance'],
};
let staged, reportPath;
function run(args, expected = 0) {
  const env = { ...process.env, NODE_OPTIONS: '', NODE_DISABLE_COMPILE_CACHE: '1' }; delete env.NODE_PATH;
  const c = spawnSync(process.execPath, args, { cwd: staged, env, encoding: 'utf8', timeout: 30000, maxBuffer: 4 * 1024 * 1024 });
  assert.ifError(c.error); assert.equal(c.signal, null, 'CHILD_SIGNAL'); assert.equal(c.status, expected, 'CHILD_EXIT_MISMATCH'); return c;
}
try {
  if (process.argv.length === 4 && process.argv[2] === '--report') {
    const proposed = resolve(process.argv[3]); assert.equal(proposed, join(root, 'docs/verification/pi18-validation.json'), 'REPORT_PATH_NOT_ALLOWED'); reportPath = proposed;
  } else assert.equal(process.argv.length, 2, 'USAGE_ERROR');
  accessSync(process.execPath, constants.X_OK);
  const pkg = JSON.parse(read(join(root, base, 'package.json'))), lock = JSON.parse(read(join(root, base, 'package-lock.json')));
  assert.equal(pkg.private, true); assert.equal(pkg.dependencies, undefined);
  assert.deepEqual(pkg.devDependencies, { ajv: '8.20.0', 'ajv-formats': '3.0.1' });
  assert.deepEqual(lock.packages[''].devDependencies, pkg.devDependencies);
  const installedPaths = [], versions = {};
  for (const [p, spec] of Object.entries(lock.packages)) {
    if (!p) continue;
    assert.match(p, /^node_modules\/(?:@[^/]+\/)?[^/]+$/);
    assert.equal(spec.dev, true); assert.ok(!spec.hasInstallScript); assert.ok(spec.resolved.startsWith('https://registry.npmjs.org/'));
    assert.ok(spec.integrity.startsWith('sha512-'));
    const f = base + p + '/package.json', installed = JSON.parse(read(join(root, f)));
    assert.equal(installed.version, spec.version); installedPaths.push(f); versions[installed.name] = installed.version;
  }
  assert.equal(installedPaths.length, 6, 'DEPENDENCY_INVENTORY_DRIFT');
  report.environment.existing_development_dependencies = versions;
  report.inputs_sha256 = fingerprint(root, files);
  report.installed_manifest_sha256 = fingerprint(root, installedPaths);
  const scratch = join(root, base, '.scratch'); mkdirSync(scratch, { recursive: true });
  assert.ok(lstatSync(scratch).isDirectory(), 'SCRATCH_SYMLINK_NOT_ALLOWED'); staged = mkdtempSync(join(scratch, 'pi18-'));
  for (const f of files) { const destination = join(staged, f); mkdirSync(dirname(destination), { recursive: true }); copyFileSync(join(root, f), destination); }
  const syntaxFiles = files.filter(f => f.endsWith('.mjs'));
  for (const f of syntaxFiles) run(['--check', f]);
  report.syntax = { checked_modules: syntaxFiles.length };
  run([unit + 'schema_source.mjs', '--check']);
  const source = read(join(staged, unit, 'test.mjs')); inventory(source);
  report.suites = { provenance: summary(run(['--test', '--test-reporter=tap', unit + 'test.mjs']).stdout) };
  const controls = report.runner_controls;
  function tiny(name, contents, expectedExit, expectedError) {
    const f = join(staged, name + '.test.mjs'); writeFileSync(f, contents);
    const c = run(['--test', '--test-reporter=tap', f], expectedExit);
    assert.throws(() => summary(c.stdout), e => e instanceof assert.AssertionError && e.message.includes(expectedError));
    controls.push({ name, kind: 'actual_node_process', observed_exit: c.status, detected: expectedError });
  }
  tiny('empty_test_discovery', '', 0, 'TEST_COUNT_MISMATCH');
  assert.throws(() => inventory(source + "\ntest('P01 duplicate synthetic method', () => {});\n"), e => e.message.includes('DUPLICATE_INVENTORY'));
  controls.push({ name: 'duplicate_literal_inventory', kind: 'inventory_check_only', detected: 'DUPLICATE_INVENTORY' });
  tiny('unexpected_test_count', "import test from 'node:test';test('synthetic only one',()=>{});\n", 0, 'TEST_COUNT_MISMATCH');
  // Check fail and skip independently of inventory/count rejection.
  const failFile = join(staged, 'fail-summary.test.mjs');
  writeFileSync(failFile, "import test from 'node:test';import assert from 'node:assert/strict';test('P01 synthetic fail',()=>assert.fail());\n");
  const failed = run(['--test', '--test-reporter=tap', failFile], 1);
  assert.throws(() => summary(failed.stdout, ['P01']), e => e.message.includes('TEST_SUITE_FAILED'));
  controls.push({ name: 'failed_assertion_is_not_pass', kind: 'actual_node_process', observed_exit: 1, detected: 'TEST_SUITE_FAILED' });
  const skipFile = join(staged, 'skip-summary.test.mjs');
  writeFileSync(skipFile, "import test from 'node:test';test.skip('P01 synthetic skip',()=>{});\n");
  const skipped = run(['--test', '--test-reporter=tap', skipFile]);
  assert.throws(() => summary(skipped.stdout, ['P01']), e => e.message.includes('NONPASS_TESTS'));
  controls.push({ name: 'skip_is_not_pass', kind: 'actual_node_process', observed_exit: 0, detected: 'NONPASS_TESTS' });
  const engine = join(staged, unit, 'evaluate.mjs'), original = read(engine);
  function mutation(name, from, to, requiredFailures) {
    assert.equal(original.split(from).length, 2, 'MUTATION_TARGET_DRIFT');
    try {
      writeFileSync(engine, original.replace(from, to));
      const c = run(['--test', '--test-reporter=tap', unit + 'test.mjs'], 1), s = summary(c.stdout, ids, true);
      assert.ok(s.failed > 0, 'MUTATION_SURVIVED');
      for (const id of requiredFailures) {
        const block = c.stdout.match(new RegExp(`^not ok \\d+ - ${id} [\\s\\S]*?(?=^# Subtest:|^1\\.\\.)`, 'm'))?.[0];
        assert.ok(block?.includes('ERR_ASSERTION'), 'EXPECTED_ASSERTION_NOT_OBSERVED');
      }
      controls.push({ name, kind: 'temporary_source_mutation', observed_exit: c.status, expected_assertion_tests: requiredFailures, failed_methods: s.failed });
    } finally { writeFileSync(engine, original); }
  }
  mutation('ignore_source_availability', "if (!scopeCovers(s.scope, scope) || s.availability !== 'available') return { code: 'SOURCE_UNAVAILABLE', clocks };",
    "if (false) return { code: 'SOURCE_UNAVAILABLE', clocks };", ['P06', 'P11']);
  mutation('ignore_confirmation_record_version', '!sameRef(c.record_ref, ref)', 'false', ['P07']);
  mutation('ignore_derived_version_binding', "if (!sameRef(dep.ref, recordRef(r)) || dep.revision_id !== r.revision_id) stop('STALE_DEPENDENCY');",
    "if (false) stop('STALE_DEPENDENCY');", ['P30']);
  mutation('ignore_window_expiry', '(w.ends_at !== null && at >= stamp(w.ends_at))', 'false', ['P03']);
  assert.equal(controls.length, 9, 'CONTROL_INVENTORY_DRIFT');
  assert.deepEqual(fingerprint(root, files), report.inputs_sha256, 'SOURCE_CHANGED_DURING_RUN');
  assert.deepEqual(fingerprint(staged, files), report.inputs_sha256, 'STAGED_INPUT_CHANGED');
  assert.deepEqual(fingerprint(root, installedPaths), report.installed_manifest_sha256, 'INSTALLED_MANIFEST_CHANGED');
  report.input_fingerprints_unchanged = true; report.status = 'passed';
} catch (e) {
  report.status = 'failed';
  report.failure = e instanceof assert.AssertionError ? e.message.split('\n')[0].slice(0, 120) : 'VALIDATION_RUNNER_ERROR';
  process.exitCode = 1;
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
