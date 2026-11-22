#!/usr/bin/env node
/** PI-1.13 offline request fingerprints: reviewed public inputs, synthetic keys, no dispatch or persistence. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { createHash, randomBytes } from 'node:crypto';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../', import.meta.url)), base = 'contracts/memory-api/', unit = base + 'idempotency/';
const inputs = [...['fingerprint.mjs', 'test.mjs', 'jcs-vectors.json', 'JCS-LICENSE.txt'].map(f => unit + f),
  ...['raw-json/decode.mjs', 'raw-json/request.mjs', 'raw-json/fixtures.mjs', 'validate.mjs', 'v0.1/schema.json', 'v0.1/operations.json', 'package.json', 'package-lock.json'].map(f => base + f),
  'scripts/verify_pi113.mjs'];
const ids = Array.from({ length: 30 }, (_, i) => 'K' + String(i + 1).padStart(2, '0'));
const testFile = unit + 'test.mjs', adapter = unit + 'fingerprint.mjs';
const hash = p => createHash('sha256').update(fs.readFileSync(p)).digest('hex');
const fingerprints = where => Object.fromEntries(inputs.map(f => {
  const p = path.join(where, f); assert(fs.lstatSync(p).isFile(), 'NONREGULAR_PUBLIC_INPUT'); return [f, hash(p)];
}));
const report = { scope: 'PI-1.13 strictly decoded API 0.1 mutation canonical SHA-256 and versioned-key HMAC metadata; synthetic offline only, never authority/receipt/replay arbitration',
  status: 'running', started_utc: new Date().toISOString(), environment: { platform: process.platform, arch: process.arch, node: process.version },
  input_policy: 'Thirteen named public inputs, six existing pinned development manifests and their distributed JS/JSON files. No install or upstream implementation execution. Allowlisted copy/environment are not a hermetic or OS sandbox or dependency security audit.',
  runner_controls: [], exclusions: ['real memory/private checkpoint/user device or conversation, cloud/model/companion calls',
    'DB, ports, HTTP integration, operation dispatch or business writes', 'authentication/current authorization, credentials, grants or deletion barriers',
    'receipt/used-key storage, uniqueness/locks/transactions/concurrency/replay conflict decisions, expiry or retention timers',
    'secret store, real key generation/custody, rotation continuity or cross-version ledger lookup',
    'independent governance/head/currentness/generations/distributed commit/recovery', 'sensitive-content detection, provenance disclosure, generic unrestricted JCS conformance or the 100-million-number corpus',
    'retention/deletion/backup/restore/migration, Windows/real clients, M01-M10 or whole PI-1 acceptance'] };
let staged, stagedIdentity, marker, reportPath, activeChild, interrupted = false;
for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, () => {
  interrupted = true;
  if (activeChild?.pid) try { process.kill(-activeChild.pid, 'SIGKILL'); } catch (e) { if (e.code !== 'ESRCH') process.exitCode = 1; }
});
function owned() {
  const s = fs.lstatSync(staged); assert(s.isDirectory() && s.dev === stagedIdentity.dev && s.ino === stagedIdentity.ino, 'RUNNER_TEMP_CHANGED');
  assert.equal(fs.readFileSync(path.join(staged, 'owned-by-this-run'), 'utf8'), marker, 'RUNNER_MARKER_CHANGED');
}
function inventory(source) {
  const found = [...source.matchAll(/^test\('(K\d{2}) [^']+', \(\) => \{/gm)].map(m => m[1]);
  assert(found.length, 'EMPTY_INVENTORY'); assert.equal(new Set(found).size, found.length, 'DUPLICATE_INVENTORY');
  assert.deepEqual(found, ids, 'INVENTORY_DRIFT'); return found;
}
function summary(text, expected = ids, allowFailures = false) {
  const count = name => { const found = [...text.matchAll(new RegExp(`^# ${name} (\\d+)$`, 'gm'))];
    assert.equal(found.length, 1, 'MISSING_TAP_SUMMARY'); return Number(found[0][1]); };
  const s = { unit: 'node_fingerprint_test_methods', total: count('tests'), passed: count('pass'), failed: count('fail'),
    cancelled: count('cancelled'), skipped: count('skipped'), todo: count('todo') };
  assert.equal(s.total, expected.length, 'TEST_COUNT_MISMATCH'); assert.equal(s.cancelled + s.skipped + s.todo, 0, 'NONPASS_TESTS');
  assert.deepEqual([...text.matchAll(/^# Subtest: (K\d{2}) /gm)].map(m => m[1]), expected, 'DISCOVERY_MISMATCH');
  assert.equal(s.passed + s.failed, s.total, 'INCOMPLETE_TESTS'); if (!allowFailures) assert.equal(s.failed, 0, 'TEST_SUITE_FAILED'); return s;
}
async function run(args, expected = 0) {
  owned(); assert(!interrupted, 'VERIFICATION_INTERRUPTED');
  const env = { PATH: path.dirname(process.execPath), HOME: path.join(staged, 'home'), TMPDIR: staged,
    LANG: 'C.UTF-8', TZ: 'UTC', NODE_OPTIONS: '', NODE_DISABLE_COMPILE_CACHE: '1' };
  const child = spawn(process.execPath, args, { cwd: staged, env, detached: true, stdio: ['ignore', 'pipe', 'pipe'] }); activeChild = child;
  let stdout = '', stderr = '', fault;
  const kill = () => { if (child.pid) try { process.kill(-child.pid, 'SIGKILL'); } catch (e) { if (e.code !== 'ESRCH') fault = 'PROCESS_GROUP_CLEANUP_FAILED'; } };
  const timer = setTimeout(() => { fault = 'CHILD_TIMEOUT'; kill(); }, 30000);
  const collect = (isOut, bytes) => { if (isOut) stdout += bytes.toString('utf8'); else stderr += bytes.toString('utf8');
    if (stdout.length + stderr.length > 4 * 1024 * 1024) { fault = 'CHILD_OUTPUT_BUDGET'; kill(); } };
  child.stdout.on('data', b => collect(true, b)); child.stderr.on('data', b => collect(false, b));
  const result = await new Promise(resolve => { child.once('error', () => { fault = 'CHILD_SPAWN_FAILED'; resolve({ status: null, signal: null }); });
    child.once('close', (status, signal) => resolve({ status, signal })); });
  clearTimeout(timer); activeChild = undefined;
  if (child.pid) try { process.kill(-child.pid, 0); fault ??= 'CHILD_LEFT_PROCESS_GROUP'; kill(); } catch (e) { if (e.code !== 'ESRCH') fault ??= 'PROCESS_GROUP_INSPECTION_FAILED'; }
  assert(!interrupted, 'VERIFICATION_INTERRUPTED'); assert.equal(fault, undefined, fault);
  if (result.signal || result.status !== expected) process.stderr.write(stdout + stderr); // Public synthetic inputs only.
  assert.equal(result.signal, null, 'CHILD_SIGNAL'); assert.equal(result.status, expected, 'CHILD_EXIT_MISMATCH'); assert.equal(stderr, '', 'UNEXPECTED_CHILD_STDERR');
  return { ...result, stdout };
}
function replaceOnce(text, from, to) { assert.equal(text.split(from).length, 2, 'MUTATION_ANCHOR_DRIFT'); return text.replace(from, to); }
async function changed(file, from, to, fn) {
  owned(); const p = path.join(staged, file), original = fs.readFileSync(p, 'utf8'), next = replaceOnce(original, from, to);
  try { fs.writeFileSync(p, next); return await fn(); } finally { owned(); fs.writeFileSync(p, original); }
}
const installedPaths = [], versions = {};
function runtimeHashes() {
  const result = {};
  function walk(dir) {
    for (const name of fs.readdirSync(dir).sort()) {
      const p = path.join(dir, name), s = fs.lstatSync(p); assert(!s.isSymbolicLink(), 'DEPENDENCY_RUNTIME_LINK');
      if (s.isDirectory()) walk(p); else if (s.isFile() && /\.(?:js|mjs|cjs|json)$/.test(name)) {
        result[path.relative(root, p)] = hash(p); assert(Object.keys(result).length <= 2048, 'DEPENDENCY_FILE_BUDGET');
      }
    }
  }
  for (const f of installedPaths) walk(path.dirname(path.join(root, f)));
  assert(Object.keys(result).length, 'DEPENDENCY_RUNTIME_EMPTY'); return result;
}
try {
  if (process.argv.length === 4 && process.argv[2] === '--report') {
    assert.equal(path.resolve(process.argv[3]), path.join(root, 'docs/verification/pi113-validation.json'), 'REPORT_PATH_NOT_ALLOWED'); reportPath = path.resolve(process.argv[3]);
  } else assert.equal(process.argv.length, 2, 'USAGE_ERROR');
  assert(Number(process.versions.node.split('.')[0]) >= 22); fs.accessSync(process.execPath, fs.constants.X_OK);
  for (const dir of ['scripts', 'contracts', base, base + 'node_modules', base + 'v0.1', base + 'raw-json', unit]) assert(fs.lstatSync(path.join(root, dir)).isDirectory(), 'NONREGULAR_INPUT_DIRECTORY');
  const pkg = JSON.parse(fs.readFileSync(path.join(root, base, 'package.json'), 'utf8')), lock = JSON.parse(fs.readFileSync(path.join(root, base, 'package-lock.json'), 'utf8'));
  assert.equal(pkg.private, true); assert.equal(pkg.dependencies, undefined); assert.deepEqual(pkg.devDependencies, { ajv: '8.20.0', 'ajv-formats': '3.0.1' });
  assert.deepEqual(lock.packages[''].devDependencies, pkg.devDependencies);
  for (const [relative, spec] of Object.entries(lock.packages)) if (relative) {
    assert.match(relative, /^node_modules\/(?:@[^/]+\/)?[^/]+$/); assert.equal(spec.dev, true); assert(!spec.hasInstallScript);
    assert(spec.resolved.startsWith('https://registry.npmjs.org/') && spec.integrity.startsWith('sha512-'));
    const file = base + relative + '/package.json'; assert(fs.lstatSync(path.join(root, file)).isFile());
    const installed = JSON.parse(fs.readFileSync(path.join(root, file), 'utf8')); assert.equal(installed.name, relative.slice('node_modules/'.length)); assert.equal(installed.version, spec.version);
    installedPaths.push(file); versions[installed.name] = installed.version;
  }
  assert.equal(installedPaths.length, 6); assert.equal(inputs.length, 13); report.inputs_sha256 = fingerprints(root);
  report.environment.existing_development_dependencies = versions;
  report.installed_manifests_sha256 = Object.fromEntries(installedPaths.map(f => [f, hash(path.join(root, f))])); report.dependency_runtime_sha256 = runtimeHashes();
  const vectors = JSON.parse(fs.readFileSync(path.join(root, unit, 'jcs-vectors.json'), 'utf8'));
  report.public_vector_reference = { upstream: vectors.upstream, commit: vectors.commit, input_output_pairs: vectors.vectors.length,
    accepted_by_api_profile: vectors.vectors.filter(v => v.api_profile === 'accepted_as_payload').length, rejected_by_stricter_api_profile: vectors.vectors.filter(v => v.api_profile !== 'accepted_as_payload').length,
    upstream_implementation_executed: false, number_generator_or_large_corpus_executed: false };
  const scratch = path.join(root, base, '.scratch'); fs.mkdirSync(scratch, { recursive: true }); assert(fs.lstatSync(scratch).isDirectory(), 'SCRATCH_LINK_NOT_ALLOWED');
  staged = fs.mkdtempSync(path.join(scratch, 'pi113-')); fs.chmodSync(staged, 0o700); stagedIdentity = fs.lstatSync(staged); marker = randomBytes(24).toString('hex');
  fs.writeFileSync(path.join(staged, 'owned-by-this-run'), marker, { flag: 'wx', mode: 0o600 }); fs.mkdirSync(path.join(staged, 'home'), { mode: 0o700 });
  for (const file of inputs) { const dest = path.join(staged, file); fs.mkdirSync(path.dirname(dest), { recursive: true }); fs.copyFileSync(path.join(root, file), dest); }
  fs.symlinkSync(path.join(root, base, 'node_modules'), path.join(staged, base, 'node_modules'), 'dir');
  const syntax = inputs.filter(f => f.endsWith('.mjs')); for (const file of syntax) await run(['--check', file]); report.syntax = { checked_modules: syntax.length };
  const source = fs.readFileSync(path.join(staged, testFile), 'utf8'); inventory(source);
  const args = ['--test', '--test-concurrency=1', '--test-reporter=tap', testFile]; report.suite = summary((await run(args)).stdout);
  async function tiny(name, contents, expectedExit, expectedError, expectedIds = ids) {
    const file = name + '.test.mjs'; fs.writeFileSync(path.join(staged, file), contents); const child = await run(['--test', '--test-reporter=tap', file], expectedExit);
    assert.throws(() => summary(child.stdout, expectedIds), e => e instanceof assert.AssertionError && e.message.includes(expectedError));
    report.runner_controls.push({ name, kind: 'actual_node_process', observed_exit: child.status, detected: expectedError });
  }
  await tiny('empty_test_discovery', '', 0, 'TEST_COUNT_MISMATCH');
  assert.throws(() => inventory(source + "\ntest('K01 duplicate synthetic method', () => {});\n"), e => e.message.includes('DUPLICATE_INVENTORY'));
  report.runner_controls.push({ name: 'duplicate_literal_inventory', kind: 'inventory_check_only', detected: 'DUPLICATE_INVENTORY' });
  await tiny('unexpected_test_count', "import test from 'node:test';test('synthetic one',()=>{});\n", 0, 'TEST_COUNT_MISMATCH');
  await tiny('failed_assertion_is_not_pass', "import test from 'node:test';import assert from 'node:assert/strict';test('K01 synthetic fail',()=>assert.fail());\n", 1, 'TEST_SUITE_FAILED', ['K01']);
  await tiny('skip_is_not_pass', "import test from 'node:test';test.skip('K01 synthetic skip',()=>{});\n", 0, 'NONPASS_TESTS', ['K01']);
  async function mutation(name, file, from, to, requiredFailures) {
    await changed(file, from, to, async () => {
      const child = await run(args, 1), s = summary(child.stdout, ids, true); assert(s.failed > 0, 'MUTATION_SURVIVED');
      for (const id of requiredFailures) {
        const block = child.stdout.match(new RegExp(`^not ok \\d+ - ${id} [\\s\\S]*?(?=^# Subtest:|^1\\.\\.)`, 'm'))?.[0];
        assert(block?.includes('ERR_ASSERTION'), 'EXPECTED_ASSERTION_NOT_OBSERVED');
      }
      report.runner_controls.push({ name, kind: 'temporary_source_mutation', observed_exit: child.status, expected_assertion_tests: requiredFailures, failed_methods: s.failed });
    });
  }
  await mutation('ignore_recursive_member_sort', adapter, 'const keys = Object.keys(v).sort();', 'const keys = Object.keys(v);', ['K03', 'K04', 'K29']);
  await mutation('omit_request_body', adapter, 'body: request.body', 'body: {}', ['K13', 'K25']);
  await mutation('omit_request_context', adapter, 'context: request.context', 'context: {}', ['K14']);
  await mutation('bind_correlation_id', adapter, 'api_version: request.api_version, operation: request.operation,', 'api_version: request.api_version, request_id: request.request_id, operation: request.operation,', ['K02']);
  await mutation('replace_hmac_with_unkeyed_hash', adapter, "const key_digest = createHmac('sha256', hmac_key).update(request.idempotency_key, 'utf8').digest('hex');", "const key_digest = createHash('sha256').update(request.idempotency_key, 'utf8').digest('hex');", ['K16']);
  await mutation('omit_actor_lookup_binding', adapter, 'owner_id: identity.owner_id, actor_id: identity.actor_id, operation: request.operation,', 'owner_id: identity.owner_id, actor_id: identity.owner_id, operation: request.operation,', ['K17']);
  await mutation('ignore_key_version', adapter, 'key_version, key_digest, request_digest,', "key_version: 'synthetic-v1', key_digest, request_digest,", ['K16']);
  await mutation('reverse_array_order', adapter, 'write(v[i]);', 'write([...v].reverse()[i]);', ['K07']);
  await mutation('replace_strict_decode_with_json_parse', adapter, 'const decoded = decodeMemoryRequest(bytes);', "const decoded = { valid: true, request: JSON.parse(Buffer.from(bytes).toString('utf8')) };", ['K19', 'K20', 'K23']);
  await mutation('allow_silent_decimal_rounding', base + 'raw-json/decode.mjs', "if (decimal(lexeme) !== decimal(JSON.stringify(value))) stop('NUMBER_INVALID');", '', ['K19', 'K30']);
  async function fault(name, from, to, code) {
    const probe = 'fault-probe.mjs';
    fs.writeFileSync(path.join(staged, probe), `import assert from 'node:assert/strict';\nimport {createSecretKey} from 'node:crypto';\nimport {createWriteFingerprinter} from './${adapter}';\nimport {bytes,request,id} from './${base}raw-json/fixtures.mjs';\nconst api=createWriteFingerprinter({key_version:'synthetic-v1',hmac_key:createSecretKey(Buffer.alloc(32,0x58))});\nconst result=api.fingerprint(bytes(JSON.stringify(request('knowledge.review'))),{owner_id:id(30),actor_id:id(31)});\nassert.deepEqual(result,{valid:false,code:${JSON.stringify(code)},authorization_granted:false});assert(Object.isFrozen(result));\n`);
    await changed(adapter, from, to, async () => { const child = await run([probe]); report.runner_controls.push({ name,
      kind: 'temporary_source_fault', observed_exit: child.status, observed_code: code }); });
  }
  await fault('canonical_exception_is_body_free_unavailable', "const hash = createHash('sha256');", "throw new Error('SYNTHETIC_PRIVATE_FRAGMENT'); const hash = createHash('sha256');", 'UNAVAILABLE');
  await fault('corrupt_digest_is_integrity_error', "write(value); return hash.digest('hex');", "write(value); return 'synthetic-invalid-digest';", 'INTEGRITY_ERROR');
  assert.equal(report.runner_controls.length, 17, 'CONTROL_INVENTORY_DRIFT');
  assert.deepEqual(fingerprints(root), report.inputs_sha256, 'SOURCE_CHANGED_DURING_RUN'); assert.deepEqual(fingerprints(staged), report.inputs_sha256, 'STAGED_INPUT_CHANGED');
  assert.deepEqual(Object.fromEntries(installedPaths.map(f => [f, hash(path.join(root, f))])), report.installed_manifests_sha256, 'INSTALLED_MANIFEST_CHANGED');
  assert.deepEqual(runtimeHashes(), report.dependency_runtime_sha256, 'DEPENDENCY_RUNTIME_CHANGED');
  report.input_fingerprints_unchanged = true; report.status = 'passed';
} catch (e) {
  report.status = 'failed'; report.failure = e instanceof assert.AssertionError ? 'VALIDATION_ASSERTION_FAILED' : 'VALIDATION_RUNNER_ERROR'; process.exitCode = 1;
} finally {
  if (staged) try { owned(); fs.rmSync(staged, { recursive: true }); report.disposable_copy_removed = !fs.existsSync(staged); }
  catch { report.status = 'failed'; report.cleanup_failure = 'OWNED_COPY_CLEANUP_FAILED'; process.exitCode = 1; }
  report.finished_utc = new Date().toISOString();
  if (reportPath) {
    assert(fs.lstatSync(path.dirname(reportPath)).isDirectory(), 'REPORT_PARENT_LINK_NOT_ALLOWED');
    if (fs.existsSync(reportPath)) assert(fs.lstatSync(reportPath).isFile(), 'REPORT_LINK_NOT_ALLOWED');
    fs.writeFileSync(reportPath, JSON.stringify(report, null, 2) + '\n');
  }
  console.log(JSON.stringify(report, null, 2));
}
