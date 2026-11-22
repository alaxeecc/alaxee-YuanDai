#!/usr/bin/env node
/** PI-1.14: owned disposable PG/Unix socket and non-content effect probe, never a business write service. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createHash, randomBytes } from 'node:crypto';
import { spawn } from 'node:child_process';

const root = fileURLToPath(new URL('../', import.meta.url)), pg = 'contracts/postgres/', api = 'contracts/memory-api/';
const sql = pg + 'idempotency/ledger.sql', tests = pg + 'idempotency/test.mjs';
const inputs = [...['package.json', 'package-lock.json', 'prepare.mjs', 'cluster.mjs', 'fixtures.mjs', 'sql/context_fixture.sql', 'sql/baseline.sql',
  'idempotency/ledger.sql', 'idempotency/fixtures.mjs', 'idempotency/test.mjs'].map(f => pg + f),
  ...['package.json', 'package-lock.json', 'validate.mjs', 'v0.1/schema.json', 'v0.1/operations.json', 'raw-json/decode.mjs', 'raw-json/request.mjs', 'raw-json/fixtures.mjs', 'idempotency/fingerprint.mjs'].map(f => api + f),
  'scripts/verify_pi114.mjs'];
const groups = [[pg, { '@embedded-postgres/linux-x64': '17.11.0-beta.19', pg: '8.23.1' }], [api, { ajv: '8.20.0', 'ajv-formats': '3.0.1' }]];
const ids = Array.from({ length: 44 }, (_, i) => 'L' + String(i + 1).padStart(2, '0'));
const hash = p => createHash('sha256').update(fs.readFileSync(p)).digest('hex');
const fingerprints = where => Object.fromEntries(inputs.map(f => { const p = path.join(where, f); assert(fs.lstatSync(p).isFile(), 'NONREGULAR_PUBLIC_INPUT'); return [f, hash(p)]; }));
const report = { scope: 'PI-1.14 local used-key/minimal-reference transaction prerequisite; actual fresh synthetic PostgreSQL with a non-content effect probe only',
  status: 'running', started_utc: new Date().toISOString(), environment: { platform: process.platform, arch: process.arch, node: process.version },
  input_policy: 'Twenty named public inputs and two unchanged development package/lock pairs; existing locked manifests/JS/JSON and three native fingerprints. No install, real data, existing DB, TCP or cloud. Allowlisted copy/environment are not a hermetic/OS sandbox or security/supply-chain audit.',
  runner_controls: [], exclusions: ['real memory/private checkpoint/user device/conversations, models or companion experience',
    'real Auth/current sessions, trusted production raw-request-to-database binding or HMAC verification inside SQL',
    'Memory API wire/HTTP/MCP/write dispatch, real business effects, expected-version/full no-op/history/review/source/delete/revoke semantics',
    'independent pending/current-head/high-water/generation/confirmation, distributed commit or recovery/old-backup anti-resurrection',
    'production retention window/default, receipt erasure/marker retirement, encryption, key custody or cross-version/material rotation continuity',
    'crash/restart/WAL recovery, storage/hardware durability or provider/version certification, response delivery acknowledgment',
    'cloud resources, installation/spending, public TCP ports, merge/Ready/deploy/sync/Actions, M01-M10 or whole PI-1 acceptance'] };
let staged, identity, marker, reportPath, activeChild, interrupted = false;
for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, () => {
  interrupted = true;
  if (activeChild?.pid) try { process.kill(-activeChild.pid, 'SIGKILL'); } catch (e) { if (e.code !== 'ESRCH') process.exitCode = 1; }
});
function owned() {
  const s = fs.lstatSync(staged); assert(s.isDirectory() && s.dev === identity.dev && s.ino === identity.ino, 'RUNNER_TEMP_CHANGED');
  assert.equal(fs.readFileSync(path.join(staged, 'owned-by-this-run'), 'utf8'), marker, 'RUNNER_MARKER_CHANGED');
}
function inventory(source) {
  const found = [...source.matchAll(/^test\('(L\d{2}) [^']+', async \(\) => \{/gm)].map(m => m[1]);
  assert(found.length, 'EMPTY_INVENTORY'); assert.equal(new Set(found).size, found.length, 'DUPLICATE_INVENTORY');
  assert.deepEqual(found, ids, 'INVENTORY_DRIFT'); return found;
}
function summary(text, expected = ids, allowFailures = false) {
  const count = name => { const found = [...text.matchAll(new RegExp(`^# ${name} (\\d+)$`, 'gm'))]; assert.equal(found.length, 1, 'MISSING_TAP_SUMMARY'); return Number(found[0][1]); };
  const s = { unit: 'node_local_ledger_actual_postgresql_methods', total: count('tests'), passed: count('pass'), failed: count('fail'),
    cancelled: count('cancelled'), skipped: count('skipped'), todo: count('todo') };
  assert.equal(s.total, expected.length, 'TEST_COUNT_MISMATCH'); assert.equal(s.cancelled + s.skipped + s.todo, 0, 'NONPASS_TESTS');
  assert.deepEqual([...text.matchAll(/^# Subtest: (L\d{2}) /gm)].map(m => m[1]), expected, 'DISCOVERY_MISMATCH');
  assert.equal(s.passed + s.failed, s.total, 'INCOMPLETE_TESTS'); if (!allowFailures) assert.equal(s.failed, 0, 'TEST_SUITE_FAILED'); return s;
}
function metadata(text) { const found = [...text.matchAll(/^# PI114_META (.+)$/gm)]; assert.equal(found.length, 1, 'ENGINE_METADATA_MISSING'); return JSON.parse(found[0][1]); }
async function run(args, expected = 0) {
  owned(); assert(!interrupted, 'VERIFICATION_INTERRUPTED');
  // Never inherit PG*, HOME/passfiles, NODE_OPTIONS/loaders, proxy or cloud variables.
  const env = { PATH: path.dirname(process.execPath) + ':/usr/bin:/bin', HOME: path.join(staged, 'home'), TMPDIR: staged,
    LANG: 'C', LC_ALL: 'C', TZ: 'UTC', NODE_OPTIONS: '', NODE_DISABLE_COMPILE_CACHE: '1' };
  const child = spawn(process.execPath, args, { cwd: staged, env, detached: true, stdio: ['ignore', 'pipe', 'pipe'] }); activeChild = child;
  let stdout = '', stderr = '', fault;
  const kill = () => { if (child.pid) try { process.kill(-child.pid, 'SIGKILL'); } catch (e) { if (e.code !== 'ESRCH') fault = 'PROCESS_GROUP_CLEANUP_FAILED'; } };
  const timer = setTimeout(() => { fault = 'CHILD_TIMEOUT'; kill(); }, 90000);
  const collect = (out, b) => { if (out) stdout += b.toString('utf8'); else stderr += b.toString('utf8');
    if (stdout.length + stderr.length > 4 * 1024 * 1024) { fault = 'CHILD_OUTPUT_BUDGET'; kill(); } };
  child.stdout.on('data', b => collect(true, b)); child.stderr.on('data', b => collect(false, b));
  const result = await new Promise(resolve => { child.once('error', () => { fault = 'CHILD_SPAWN_FAILED'; resolve({ status: null, signal: null }); }); child.once('close', (status, signal) => resolve({ status, signal })); });
  clearTimeout(timer); activeChild = undefined;
  if (child.pid) try { process.kill(-child.pid, 0); fault ??= 'CHILD_LEFT_PROCESS_GROUP'; kill(); } catch (e) { if (e.code !== 'ESRCH') fault ??= 'PROCESS_GROUP_INSPECTION_FAILED'; }
  assert(!interrupted, 'VERIFICATION_INTERRUPTED'); assert.equal(fault, undefined, fault);
  if (result.signal || result.status !== expected) process.stderr.write(stdout + stderr); // Only reviewed public synthetic inputs.
  assert.equal(result.signal, null, 'CHILD_SIGNAL'); assert.equal(result.status, expected, 'CHILD_EXIT_MISMATCH'); assert.equal(stderr, '', 'UNEXPECTED_CHILD_STDERR'); return { ...result, stdout };
}
function replaceOnce(text, from, to) { assert.equal(text.split(from).length, 2, 'MUTATION_ANCHOR_DRIFT'); return text.replace(from, to); }
async function mutated(change, fn) {
  owned(); const file = path.join(staged, sql), original = fs.readFileSync(file, 'utf8'), next = change(original); assert.notEqual(original, next);
  try { fs.writeFileSync(file, next); return await fn(); } finally { owned(); fs.writeFileSync(file, original); }
}
const installedPaths = [];
function runtimeHashes() {
  const result = {};
  function walk(dir) {
    for (const name of fs.readdirSync(dir).sort()) {
      const p = path.join(dir, name), s = fs.lstatSync(p); assert(!s.isSymbolicLink(), 'DEPENDENCY_RUNTIME_LINK');
      if (s.isDirectory()) walk(p); else if (s.isFile() && /\.(?:js|mjs|cjs|json)$/.test(name)) {
        result[path.relative(root, p)] = hash(p); assert(Object.keys(result).length <= 4096, 'DEPENDENCY_FILE_BUDGET');
      }
    }
  }
  for (const f of installedPaths) if (!f.includes('/@embedded-postgres/linux-x64/')) walk(path.dirname(path.join(root, f)));
  assert(Object.keys(result).length, 'DEPENDENCY_RUNTIME_EMPTY'); return result;
}
try {
  if (process.argv.length === 4 && process.argv[2] === '--report') {
    assert.equal(path.resolve(process.argv[3]), path.join(root, 'docs/verification/pi114-validation.json'), 'REPORT_PATH_NOT_ALLOWED'); reportPath = path.resolve(process.argv[3]);
  } else assert.equal(process.argv.length, 2, 'USAGE_ERROR');
  assert.equal(process.platform, 'linux'); assert.equal(process.arch, 'x64'); assert(Number(process.versions.node.split('.')[0]) >= 22); assert(process.getuid() !== 0, 'NONROOT_REQUIRED'); fs.accessSync(process.execPath, fs.constants.X_OK);
  for (const dir of ['scripts', 'contracts', ...groups.flatMap(([base]) => [base, base + 'node_modules']), pg + 'sql', pg + 'idempotency', api + 'v0.1', api + 'raw-json', api + 'idempotency']) assert(fs.lstatSync(path.join(root, dir)).isDirectory(), 'NONREGULAR_INPUT_DIRECTORY');
  assert.equal(inputs.length, 20); report.inputs_sha256 = fingerprints(root);
  report.environment.existing_development_dependencies = {}; report.environment.installed_manifests_sha256 = {};
  for (const [base, pins] of groups) {
    const pkg = JSON.parse(fs.readFileSync(path.join(root, base, 'package.json'), 'utf8')), lock = JSON.parse(fs.readFileSync(path.join(root, base, 'package-lock.json'), 'utf8'));
    assert.equal(pkg.private, true); assert.equal(pkg.dependencies, undefined); assert.deepEqual(pkg.devDependencies, pins); assert.deepEqual(lock.packages[''].devDependencies, pins);
    for (const [relative, spec] of Object.entries(lock.packages)) if (relative) {
      assert.match(relative, /^node_modules\/(?:@[^/]+\/)?[^/]+$/); assert.equal(spec.dev, true); assert(spec.resolved.startsWith('https://registry.npmjs.org/') && spec.integrity.startsWith('sha512-'));
      assert.equal(Boolean(spec.hasInstallScript), relative === 'node_modules/@embedded-postgres/linux-x64', 'UNREVIEWED_INSTALL_SCRIPT');
      const file = base + relative + '/package.json'; assert(fs.lstatSync(path.join(root, file)).isFile()); const installed = JSON.parse(fs.readFileSync(path.join(root, file), 'utf8'));
      assert.equal(installed.name, relative.slice('node_modules/'.length)); assert.equal(installed.version, spec.version);
      installedPaths.push(file); report.environment.existing_development_dependencies[installed.name] = installed.version; report.environment.installed_manifests_sha256[file] = hash(path.join(root, file));
      if (installed.name === '@embedded-postgres/linux-x64') assert.deepEqual(installed.scripts, { start: 'tsc -w', build: 'tsc', lint: 'eslint ./src', download: 'node scripts/download.js', postinstall: 'node scripts/hydrate-symlinks.js' });
    }
  }
  assert.equal(installedPaths.length, 21); report.environment.dependency_runtime_sha256 = runtimeHashes();
  const native = path.join(root, pg, 'node_modules/@embedded-postgres/linux-x64/native'); report.environment.native_files_sha256 = {};
  for (const f of ['bin/initdb', 'bin/postgres', 'pg-symlinks.json']) { assert(fs.lstatSync(path.join(native, f)).isFile()); report.environment.native_files_sha256[f] = hash(path.join(native, f)); }
  staged = fs.mkdtempSync('/tmp/pi114-verify-'); fs.chmodSync(staged, 0o700); identity = fs.lstatSync(staged); marker = randomBytes(24).toString('hex');
  fs.writeFileSync(path.join(staged, 'owned-by-this-run'), marker, { mode: 0o600, flag: 'wx' }); fs.mkdirSync(path.join(staged, 'home'), { mode: 0o700 });
  for (const file of inputs) { const dest = path.join(staged, file); fs.mkdirSync(path.dirname(dest), { recursive: true }); fs.copyFileSync(path.join(root, file), dest); }
  for (const [base] of groups) fs.symlinkSync(path.join(root, base, 'node_modules'), path.join(staged, base, 'node_modules'), 'dir');
  const syntax = inputs.filter(f => f.endsWith('.mjs')); for (const file of syntax) await run(['--check', file]); report.syntax = { checked_modules: syntax.length };
  const source = fs.readFileSync(path.join(staged, tests), 'utf8'); inventory(source);
  const args = ['--test', '--test-concurrency=1', '--test-reporter=tap', tests], formal = await run(args);
  report.suite = summary(formal.stdout); report.database = metadata(formal.stdout); assert.equal(report.database.version, '170011'); assert.equal(report.database.tcp, '');
  async function tiny(name, contents, expectedExit, expectedError, expectedIds = ids) {
    const file = name + '.test.mjs'; fs.writeFileSync(path.join(staged, file), contents); const child = await run(['--test', '--test-reporter=tap', file], expectedExit);
    assert.throws(() => summary(child.stdout, expectedIds), e => e instanceof assert.AssertionError && e.message.includes(expectedError));
    report.runner_controls.push({ name, kind: 'actual_node_process', observed_exit: child.status, detected: expectedError });
  }
  await tiny('empty_test_discovery', '', 0, 'TEST_COUNT_MISMATCH');
  assert.throws(() => inventory(source + "\ntest('L01 duplicate method', async () => {});\n"), e => e.message.includes('DUPLICATE_INVENTORY'));
  report.runner_controls.push({ name: 'duplicate_literal_inventory', kind: 'inventory_check_only', detected: 'DUPLICATE_INVENTORY' });
  await tiny('unexpected_test_count', "import test from 'node:test';test('synthetic one',()=>{});\n", 0, 'TEST_COUNT_MISMATCH');
  await tiny('failed_assertion_is_not_pass', "import test from 'node:test';import assert from 'node:assert/strict';test('L01 synthetic fail',()=>assert.fail());\n", 1, 'TEST_SUITE_FAILED', ['L01']);
  await tiny('skip_is_not_pass', "import test from 'node:test';test.skip('L01 synthetic skip',()=>{});\n", 0, 'NONPASS_TESTS', ['L01']);
  async function negative(name, change, required) {
    const child = await mutated(change, () => run(args, 1)), s = summary(child.stdout, ids, true); assert(s.failed > 0, 'MUTATION_SURVIVED'); assert.deepEqual(metadata(child.stdout), report.database, 'MUTATION_ENGINE_DRIFT');
    const failedIds = [...child.stdout.matchAll(/^not ok \d+ - (L\d{2}) /gm)].map(m => m[1]);
    for (const id of required) {
      const block = child.stdout.match(new RegExp(`^not ok \\d+ - ${id} [\\s\\S]*?(?=^# Subtest:|^1\\.\\.)`, 'm'))?.[0];
      assert(block?.includes("code: 'ERR_ASSERTION'"), 'EXPECTED_CONTENT_ASSERTION_MISSING');
    }
    report.runner_controls.push({ name, kind: 'temporary_sql_source_mutation_actual_database', observed_exit: child.status, failed_methods: s.failed, failed_method_ids: failedIds, required_assertion_failures: required });
  }
  await negative('ignore_different_request_conflict', s => replaceOnce(s, 'IF prior.request_digest<>p_request_digest THEN', 'IF false THEN'), ['L06', 'L20', 'L22']);
  await negative('replay_expired_receipt_as_live', s => replaceOnce(s, 'IF prior.receipt_deadline<=clock_timestamp() THEN', 'IF false THEN'), ['L19']);
  await negative('remove_owner_first_lock', s => replaceOnce(s, 'PERFORM 1 FROM pi14_core.principals p WHERE p.owner_id=p_owner FOR UPDATE;', ''), ['L24']);
  await negative('omit_current_grant_checks_before_new_and_replayed_results', s => replaceOnce(replaceOnce(s,
    'IF NOT pi114_private.probe_allowed(p_owner,p_scope,act) THEN', 'IF false THEN'),
    'prior.scope_id IS DISTINCT FROM p_scope OR NOT pi114_private.probe_allowed(p_owner,prior.scope_id,act)', 'prior.scope_id IS DISTINCT FROM p_scope'), ['L13', 'L14']);
  await negative('ignore_independent_fixture_identity_binding', s => replaceOnce(s,
    'c.owner_id IS DISTINCT FROM p_owner OR c.actor_id IS DISTINCT FROM p_actor', 'false'), ['L11']);
  await negative('disable_probe_table_rls', s => replaceOnce(s,
    "EXECUTE format('ALTER TABLE pi114_core.%I ENABLE ROW LEVEL SECURITY',n);", "EXECUTE format('ALTER TABLE pi114_core.%I DISABLE ROW LEVEL SECURITY',n);"), ['L32']);
  await negative('substitute_new_scope_for_original_receipt', s => replaceOnce(s,
    'prior.scope_id IS DISTINCT FROM p_scope OR NOT pi114_private.probe_allowed(p_owner,prior.scope_id,act)', 'false'), ['L38']);
  await negative('remove_known_key_version_gate', s => replaceOnce(s,
    'IF NOT EXISTS (SELECT 1 FROM pi114_core.key_policy k WHERE k.key_version=p_key_version) THEN', 'IF false THEN'), ['L34']);
  await negative('omit_operation_from_lookup', s => replaceOnce(s,
    '(k.owner_id,k.actor_id,k.operation,k.key_digest)=(p_owner,p_actor,p_operation,p_key_digest)', '(k.owner_id,k.actor_id,k.key_digest)=(p_owner,p_actor,p_key_digest)'), ['L08']);
  await negative('use_pre_wait_statement_clock_for_grant_time', s => replaceOnce(s,
    't timestamptz:=clock_timestamp();', 't timestamptz:=statement_timestamp();'), ['L35', 'L36']);
  await negative('omit_used_key_registration', s => replaceOnce(s,
    '  INSERT INTO pi114_core.used_keys VALUES (p_owner,p_actor,p_operation,p_contract,p_api,p_key_version,\n    p_key_digest,p_request_digest,p_scope,new_effect,1,p_deadline);\n', ''), ['L04', 'L27', 'L28']);
  assert.equal(report.runner_controls.length, 16, 'CONTROL_INVENTORY_DRIFT');
  assert.deepEqual(fingerprints(root), report.inputs_sha256, 'SOURCE_CHANGED_DURING_VALIDATION'); assert.deepEqual(fingerprints(staged), report.inputs_sha256, 'STAGED_INPUT_CHANGED');
  assert.deepEqual(runtimeHashes(), report.environment.dependency_runtime_sha256, 'DEPENDENCY_RUNTIME_CHANGED');
  for (const [f, digest] of Object.entries(report.environment.native_files_sha256)) assert.equal(hash(path.join(native, f)), digest, 'NATIVE_INPUT_CHANGED');
  for (const [f, digest] of Object.entries(report.environment.installed_manifests_sha256)) assert.equal(hash(path.join(root, f)), digest, 'INSTALLED_MANIFEST_CHANGED');
  report.input_fingerprints_unchanged = true; report.status = 'passed';
} catch (e) {
  report.status = 'failed'; report.failure = e instanceof assert.AssertionError ? e.message.split('\n')[0] : 'VALIDATION_RUNNER_ERROR'; process.exitCode = 1;
} finally {
  try { if (staged) { owned(); fs.rmSync(staged, { recursive: true }); report.temporary_cluster_and_runner_cleanup = 'completed'; } else report.temporary_cluster_and_runner_cleanup = 'not_started'; }
  catch { report.status = 'failed'; report.failure = 'TEMPORARY_CLEANUP_FAILED'; process.exitCode = 1; }
  report.finished_utc = new Date().toISOString();
  if (reportPath) {
    assert(fs.lstatSync(path.dirname(reportPath)).isDirectory(), 'REPORT_PARENT_LINK_NOT_ALLOWED'); if (fs.existsSync(reportPath)) assert(fs.lstatSync(reportPath).isFile(), 'REPORT_LINK_NOT_ALLOWED');
    fs.writeFileSync(reportPath, JSON.stringify(report, null, 2) + '\n');
  }
  console.log(JSON.stringify(report, null, 2));
}
