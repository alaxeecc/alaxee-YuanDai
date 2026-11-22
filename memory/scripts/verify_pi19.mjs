#!/usr/bin/env node
/** PI-1.9 fixed-input offline verification; no runtime data, credentials, DB or network. */
import assert from 'node:assert/strict';
import { accessSync, constants, copyFileSync, existsSync, lstatSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';

const root = fileURLToPath(new URL('../', import.meta.url)), base = 'contracts/memory-api/', unit = base + 'knowledge-view/';
const files = [...['schema_source.mjs', 'schema.json', 'project.mjs', 'fixtures.mjs', 'test.mjs'].map(f => unit + f),
  base + 'provenance/evaluate.mjs', base + 'provenance/schema.json', base + 'provenance/fixtures.mjs',
  base + 'package.json', base + 'package-lock.json', base + 'validate.mjs', base + 'v0.1/schema.json', base + 'v0.1/operations.json', 'scripts/verify_pi19.mjs'];
const read = p => readFileSync(p, 'utf8');
const digest = p => createHash('sha256').update(readFileSync(p)).digest('hex');
const fingerprint = (where, paths) => Object.fromEntries(paths.map(p => {
  assert.ok(lstatSync(join(where, p)).isFile(), 'NONREGULAR_INPUT'); return [p, digest(join(where, p))];
}));
const ids = Array.from({ length: 32 }, (_, i) => `V${String(i + 1).padStart(2, '0')}`);
function inventory(source) {
  const found = [...source.matchAll(/^test\('(V\d{2}) [^']+', \(\) => \{/gm)].map(m => m[1]);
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
  assert.deepEqual([...text.matchAll(/^# Subtest: (V\d{2}) /gm)].map(m => m[1]), expected, 'DISCOVERY_MISMATCH');
  assert.equal(s.passed + s.failed, s.total, 'INCOMPLETE_TESTS'); if (!allowFailures) assert.equal(s.failed, 0, 'TEST_SUITE_FAILED'); return s;
}
const report = {
  scope: 'PI-1.9 standalone knowledge view and fail-closed reference metadata projection; synthetic only, not authorization or a deployed API',
  status: 'running', started_utc: new Date().toISOString(), environment: { platform: process.platform, arch: process.arch, node: process.version },
  input_policy: 'Fourteen named public files and six existing pinned development package manifests; original package code reused, not a hermetic sandbox.',
  runner_controls: [], exclusions: ['real memory/private checkpoint/user computer', 'cloud/DB/HTTP/MCP/model calls',
    'authentic or fresh release decisions, Evidence and authoritative dependency manifests', 'same-request Actor/session/context authentication',
    'final publication/revocation/cache atomicity', 'raw JSON parser/sensitive-content filtering',
    'source content retrieval, persistence/deletion/backup/restore', 'search/pagination/derived view graphs', 'Windows/client acceptance'],
};
let staged, reportPath;
function run(args, expectedExit = 0) {
  const env = { PATH: dirname(process.execPath), LANG: 'C.UTF-8', TZ: 'UTC', NODE_OPTIONS: '', NODE_DISABLE_COMPILE_CACHE: '1' };
  const c = spawnSync(process.execPath, args, { cwd: staged, env, encoding: 'utf8', timeout: 30000, maxBuffer: 4 * 1024 * 1024 });
  assert.ifError(c.error); assert.equal(c.signal, null, 'CHILD_SIGNAL'); assert.equal(c.status, expectedExit, 'CHILD_EXIT_MISMATCH'); return c;
}
try {
  if (process.argv.length === 4 && process.argv[2] === '--report') {
    const proposed = resolve(process.argv[3]); assert.equal(proposed, join(root, 'docs/verification/pi19-validation.json'), 'REPORT_PATH_NOT_ALLOWED'); reportPath = proposed;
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
  assert.equal(files.length, 14); report.inputs_sha256 = fingerprint(root, files); report.installed_manifest_sha256 = fingerprint(root, installedPaths);
  const scratch = join(root, base, '.scratch'); mkdirSync(scratch, { recursive: true }); assert.ok(lstatSync(scratch).isDirectory(), 'SCRATCH_SYMLINK_NOT_ALLOWED');
  staged = mkdtempSync(join(scratch, 'pi19-'));
  for (const f of files) { const destination = join(staged, f); mkdirSync(dirname(destination), { recursive: true }); copyFileSync(join(root, f), destination); }
  const syntaxFiles = files.filter(f => f.endsWith('.mjs')); for (const f of syntaxFiles) run(['--check', f]); report.syntax = { checked_modules: syntaxFiles.length };
  run([unit + 'schema_source.mjs', '--check']);
  const source = read(join(staged, unit, 'test.mjs')); inventory(source);
  report.suites = { knowledge_view: summary(run(['--test', '--test-reporter=tap', unit + 'test.mjs']).stdout) };
  const controls = report.runner_controls;
  function tiny(name, contents, expectedExit, expectedError, expectedIds = ids) {
    const f = join(staged, name + '.test.mjs'); writeFileSync(f, contents);
    const c = run(['--test', '--test-reporter=tap', f], expectedExit);
    assert.throws(() => summary(c.stdout, expectedIds), e => e instanceof assert.AssertionError && e.message.includes(expectedError));
    controls.push({ name, kind: 'actual_node_process', observed_exit: c.status, detected: expectedError });
  }
  tiny('empty_test_discovery', '', 0, 'TEST_COUNT_MISMATCH');
  assert.throws(() => inventory(source + "\ntest('V01 duplicate synthetic method', () => {});\n"), e => e.message.includes('DUPLICATE_INVENTORY'));
  controls.push({ name: 'duplicate_literal_inventory', kind: 'inventory_check_only', detected: 'DUPLICATE_INVENTORY' });
  tiny('unexpected_test_count', "import test from 'node:test';test('synthetic one',()=>{});\n", 0, 'TEST_COUNT_MISMATCH');
  tiny('failed_assertion_is_not_pass', "import test from 'node:test';import assert from 'node:assert/strict';test('V01 synthetic fail',()=>assert.fail());\n", 1, 'TEST_SUITE_FAILED', ['V01']);
  tiny('skip_is_not_pass', "import test from 'node:test';test.skip('V01 synthetic skip',()=>{});\n", 0, 'NONPASS_TESTS', ['V01']);
  const engine = join(staged, unit, 'project.mjs'), original = read(engine);
  function mutation(name, from, to, requiredFailures) {
    assert.equal(original.split(from).length, 2, 'MUTATION_TARGET_DRIFT');
    try {
      writeFileSync(engine, original.replace(from, to));
      const c = run(['--test', '--test-reporter=tap', unit + 'test.mjs'], 1), s = summary(c.stdout, ids, true); assert.ok(s.failed > 0, 'MUTATION_SURVIVED');
      for (const id of requiredFailures) {
        const block = c.stdout.match(new RegExp(`^not ok \\d+ - ${id} [\\s\\S]*?(?=^# Subtest:|^1\\.\\.)`, 'm'))?.[0];
        assert.ok(block?.includes('ERR_ASSERTION'), 'EXPECTED_ASSERTION_NOT_OBSERVED');
      }
      controls.push({ name, kind: 'temporary_source_mutation', observed_exit: c.status, expected_assertion_tests: requiredFailures, failed_methods: s.failed });
    } finally { writeFileSync(engine, original); }
  }
  mutation('ignore_reference_disclosure_decisions',
    "if (p.record_read !== 'permitted' || p.source_metadata.some(d => d.decision !== 'permitted')\n    || p.evidence_metadata.some(d => d.decision !== 'permitted')) return blocked('RELEASE_BLOCKED');",
    "if (p.record_read !== 'permitted') return blocked('RELEASE_BLOCKED');", ['V10', 'V11']);
  mutation('ignore_release_record_binding', '!sameRef(p.record_ref, { id: r.record_id, version: r.version })', 'false', ['V09']);
  mutation('reuse_a_fabricated_constraint_result', 'const constraints = evaluateConstraints(value.assessment);',
    "const constraints = { valid: true, constraints: 'satisfied', source_state: 'recheckable', recheck_at: null };", ['V06', 'V17']);
  assert.equal(controls.length, 8, 'CONTROL_INVENTORY_DRIFT');
  assert.deepEqual(fingerprint(root, files), report.inputs_sha256, 'SOURCE_CHANGED_DURING_RUN');
  assert.deepEqual(fingerprint(staged, files), report.inputs_sha256, 'STAGED_INPUT_CHANGED');
  assert.deepEqual(fingerprint(root, installedPaths), report.installed_manifest_sha256, 'INSTALLED_MANIFEST_CHANGED');
  report.input_fingerprints_unchanged = true; report.status = 'passed';
} catch (e) {
  report.status = 'failed'; report.failure = e instanceof assert.AssertionError ? e.message.split('\n')[0].slice(0, 120) : 'VALIDATION_RUNNER_ERROR'; process.exitCode = 1;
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
