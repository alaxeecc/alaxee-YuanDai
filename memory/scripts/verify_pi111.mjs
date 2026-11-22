#!/usr/bin/env node
/** PI-1.11: copied public inputs, reused pins, new owned synthetic PostgreSQL only. No listener. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createHash, randomBytes } from 'node:crypto';
import { spawn } from 'node:child_process';

const root = fileURLToPath(new URL('../', import.meta.url));
const inputs = [
  ...['package.json', 'package-lock.json', 'prepare.mjs', 'cluster.mjs', 'fixtures.mjs', 'sql/context_fixture.sql', 'sql/baseline.sql'].map(f => 'contracts/postgres/' + f),
  ...['package.json', 'package-lock.json', 'fixtures.mjs', 'sql/identity_fixture.sql', 'read-api.mjs', 'read-api-fixtures.mjs', 'sql/read_api_fixture.sql', 'raw-read-api.mjs', 'raw-read-api-test.mjs'].map(f => 'contracts/identity/' + f),
  ...['package.json', 'package-lock.json', 'validate.mjs', 'v0.1/schema.json', 'v0.1/operations.json', 'raw-json/decode.mjs', 'raw-json/request.mjs', 'raw-json/fixtures.mjs'].map(f => 'contracts/memory-api/' + f),
  'scripts/verify_pi111.mjs',
];
const groups = [['contracts/postgres', { '@embedded-postgres/linux-x64': '17.11.0-beta.19', pg: '8.23.1' }],
  ['contracts/identity', { jose: '6.2.17' }], ['contracts/memory-api', { ajv: '8.20.0', 'ajv-formats': '3.0.1' }]];
const unit = 'contracts/identity/raw-read-api-test.mjs', ids = Array.from({ length: 36 }, (_, i) => 'Q' + String(i + 1).padStart(2, '0'));
const hash = p => createHash('sha256').update(fs.readFileSync(p)).digest('hex');
const fingerprints = where => Object.fromEntries(inputs.map(f => { const p = path.join(where, f); assert(fs.lstatSync(p).isFile(), 'NONREGULAR_PUBLIC_INPUT'); return [f, hash(p)]; }));
const report = { scope: 'PI-1.11 bounded raw JSON -> existing authenticated controlled API 0.1 get/search; synthetic integration only',
  status: 'running', started_utc: new Date().toISOString(), environment: { platform: process.platform, arch: process.arch, node: process.version },
  input_policy: 'Twenty-five named public inputs and three unchanged private development package/lock pairs; copied source and existing dependency directories. Not a hermetic/OS sandbox or dependency-source security audit.',
  runner_controls: [], exclusions: ['real memory/private checkpoint/user device, model or companion experience', 'HTTP/MCP wire, framing/headers/decompression/TLS and public listeners',
    'real Auth provider, login/pairing/refresh or remote keys', 'cloud resources, existing databases, installation/spending',
    'nine other contract operations, application writes/receipts/idempotency/independent governance', 'nonempty Source/Evidence/verification metadata support or Knowledge View integration',
    'network final-send/revocation atomicity, streaming response cancellation, production pools or durable cursors',
    'retention/deletion/backup/restore/migration, whole PI-1 acceptance and Windows/real clients'] };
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
  const names = [...source.matchAll(/^test\('(Q\d{2}) [^']+', async \(\) => \{/gm)].map(m => m[1]);
  assert(names.length, 'EMPTY_INVENTORY'); assert.equal(new Set(names).size, names.length, 'DUPLICATE_INVENTORY');
  assert.deepEqual(names, ids, 'INVENTORY_DRIFT'); return names;
}
function summary(text, expected = ids, allowFailures = false) {
  const count = name => {
    const found = [...text.matchAll(new RegExp(`^# ${name} (\\d+)$`, 'gm'))];
    assert.equal(found.length, 1, 'MISSING_TAP_SUMMARY'); return Number(found[0][1]);
  };
  const s = { unit: 'node_raw_read_integration_methods', total: count('tests'), passed: count('pass'), failed: count('fail'),
    cancelled: count('cancelled'), skipped: count('skipped'), todo: count('todo') };
  assert.equal(s.total, expected.length, 'TEST_COUNT_MISMATCH'); assert.equal(s.cancelled + s.skipped + s.todo, 0, 'NONPASS_TESTS');
  assert.deepEqual([...text.matchAll(/^# Subtest: (Q\d{2}) /gm)].map(m => m[1]), expected, 'DISCOVERY_MISMATCH');
  assert.equal(s.passed + s.failed, s.total, 'INCOMPLETE_TESTS'); if (!allowFailures) assert.equal(s.failed, 0, 'TEST_SUITE_FAILED'); return s;
}
function metadata(text) {
  const m = [...text.matchAll(/^# PI111_META (.+)$/gm)]; assert.equal(m.length, 1, 'ENGINE_METADATA_MISSING'); return JSON.parse(m[0][1]);
}
async function run(args, expected = 0) {
  owned(); assert(!interrupted, 'VERIFICATION_INTERRUPTED');
  const env = { PATH: path.dirname(process.execPath) + ':/usr/bin:/bin', HOME: path.join(staged, 'home'), TMPDIR: staged,
    LANG: 'C', LC_ALL: 'C', TZ: 'UTC', NODE_OPTIONS: '', NODE_DISABLE_COMPILE_CACHE: '1' };
  const child = spawn(process.execPath, args, { cwd: staged, env, detached: true, stdio: ['ignore', 'pipe', 'pipe'] }); activeChild = child;
  let out = '', err = '', fault;
  const kill = () => { if (child.pid) try { process.kill(-child.pid, 'SIGKILL'); } catch (e) { if (e.code !== 'ESRCH') fault = 'PROCESS_GROUP_CLEANUP_FAILED'; } };
  const timer = setTimeout(() => { fault = 'CHILD_TIMEOUT'; kill(); }, 90000);
  const collect = (stream, bytes) => { if (stream === 'out') out += bytes.toString('utf8'); else err += bytes.toString('utf8'); if (out.length + err.length > 4 * 1024 * 1024) { fault = 'CHILD_OUTPUT_BUDGET'; kill(); } };
  child.stdout.on('data', b => collect('out', b)); child.stderr.on('data', b => collect('err', b));
  const result = await new Promise(resolve => {
    child.once('error', () => { fault = 'CHILD_SPAWN_FAILED'; resolve({ status: null, signal: null }); });
    child.once('close', (status, signal) => resolve({ status, signal }));
  });
  clearTimeout(timer); activeChild = undefined;
  if (child.pid) try { process.kill(-child.pid, 0); fault ??= 'CHILD_LEFT_PROCESS_GROUP'; kill(); } catch (e) { if (e.code !== 'ESRCH') fault ??= 'PROCESS_GROUP_INSPECTION_FAILED'; }
  assert(!interrupted, 'VERIFICATION_INTERRUPTED'); assert.equal(fault, undefined, fault);
  if (result.signal || result.status !== expected) process.stderr.write(out + err); // synthetic inputs only
  assert.equal(result.signal, null, 'CHILD_SIGNAL'); assert.equal(result.status, expected, 'CHILD_EXIT_MISMATCH'); assert.equal(err, '', 'UNEXPECTED_CHILD_STDERR');
  return { ...result, stdout: out };
}
function replaceOnce(text, from, to) { assert.equal(text.split(from).length, 2, 'MUTATION_ANCHOR_DRIFT'); return text.replace(from, to); }
async function mutated(changes, fn) {
  const originals = [];
  try {
    for (const [file, change] of changes) { const p = path.join(staged, file), text = fs.readFileSync(p, 'utf8'); originals.push([p, text]); const next = change(text); assert.notEqual(next, text); fs.writeFileSync(p, next); }
    return await fn();
  } finally { for (const [p, text] of originals) fs.writeFileSync(p, text); }
}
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
  for (const [base] of groups) for (const relative of Object.keys(JSON.parse(fs.readFileSync(path.join(root, base, 'package-lock.json'), 'utf8')).packages).sort()) {
    if (relative && relative !== 'node_modules/@embedded-postgres/linux-x64') walk(path.join(root, base, relative));
  }
  assert(Object.keys(result).length, 'DEPENDENCY_RUNTIME_EMPTY'); return result;
}
try {
  if (process.argv.length === 4 && process.argv[2] === '--report') {
    assert.equal(path.resolve(process.argv[3]), path.join(root, 'docs/verification/pi111-validation.json'), 'REPORT_PATH_NOT_ALLOWED'); reportPath = path.resolve(process.argv[3]);
  } else assert.equal(process.argv.length, 2, 'USAGE_ERROR');
  assert.equal(process.platform, 'linux'); assert.equal(process.arch, 'x64'); assert(Number(process.versions.node.split('.')[0]) >= 22); assert(process.getuid() !== 0, 'NONROOT_REQUIRED'); fs.accessSync(process.execPath, fs.constants.X_OK);
  for (const dir of ['scripts', 'contracts', ...groups.flatMap(([base]) => [base, base + '/node_modules']), 'contracts/postgres/sql', 'contracts/identity/sql', 'contracts/memory-api/v0.1', 'contracts/memory-api/raw-json']) assert(fs.lstatSync(path.join(root, dir)).isDirectory(), 'NONREGULAR_INPUT_DIRECTORY');
  assert.equal(inputs.length, 25); report.inputs_sha256 = fingerprints(root);
  report.environment.development_dependencies = {}; report.environment.installed_manifests_sha256 = {};
  for (const [base, pins] of groups) {
    const pkg = JSON.parse(fs.readFileSync(path.join(root, base, 'package.json'), 'utf8')), lock = JSON.parse(fs.readFileSync(path.join(root, base, 'package-lock.json'), 'utf8'));
    assert.equal(pkg.private, true); assert.equal(pkg.dependencies, undefined); assert.deepEqual(pkg.devDependencies, pins); assert.deepEqual(lock.packages[''].devDependencies, pins);
    for (const [relative, spec] of Object.entries(lock.packages)) if (relative) {
      assert.match(relative, /^node_modules\/(?:@[^/]+\/)?[^/]+$/); assert.equal(spec.dev, true); assert(spec.resolved.startsWith('https://registry.npmjs.org/') && spec.integrity.startsWith('sha512-'));
      assert.equal(Boolean(spec.hasInstallScript), relative === 'node_modules/@embedded-postgres/linux-x64', 'UNREVIEWED_INSTALL_SCRIPT');
      const file = path.join(base, relative, 'package.json'); assert(fs.lstatSync(path.join(root, file)).isFile()); const installed = JSON.parse(fs.readFileSync(path.join(root, file), 'utf8'));
      assert.equal(installed.name, relative.slice('node_modules/'.length)); assert.equal(installed.version, spec.version);
      report.environment.development_dependencies[installed.name] = installed.version; report.environment.installed_manifests_sha256[file] = hash(path.join(root, file));
      if (installed.name === 'jose') { assert.deepEqual(installed.dependencies ?? {}, {}); assert.deepEqual(installed.scripts ?? {}, {}); assert.equal(spec.integrity, 'sha512-wOuK9V1yujQFH5S0ZWmLcDZN7+IKh9bUCC2ZPCf2HDlol3WWHy+PPyNjEI75FXRLMp3vDKQcupP59xhVU95hcg=='); }
      if (installed.name === '@embedded-postgres/linux-x64') assert.deepEqual(installed.scripts, { start: 'tsc -w', build: 'tsc', lint: 'eslint ./src', download: 'node scripts/download.js', postinstall: 'node scripts/hydrate-symlinks.js' });
    }
  }
  assert.equal(Object.keys(report.environment.installed_manifests_sha256).length, 22); report.environment.dependency_runtime_sha256 = runtimeHashes();
  const native = path.join(root, 'contracts/postgres/node_modules/@embedded-postgres/linux-x64/native'); report.environment.native_files_sha256 = {};
  for (const file of ['bin/initdb', 'bin/postgres', 'pg-symlinks.json']) { assert(fs.lstatSync(path.join(native, file)).isFile()); report.environment.native_files_sha256[file] = hash(path.join(native, file)); }
  staged = fs.mkdtempSync('/tmp/pi111-verify-'); fs.chmodSync(staged, 0o700); identity = fs.lstatSync(staged); marker = randomBytes(24).toString('hex');
  fs.writeFileSync(path.join(staged, 'owned-by-this-run'), marker, { mode: 0o600, flag: 'wx' }); fs.mkdirSync(path.join(staged, 'home'), { mode: 0o700 });
  for (const file of inputs) { const dest = path.join(staged, file); fs.mkdirSync(path.dirname(dest), { recursive: true }); fs.copyFileSync(path.join(root, file), dest); }
  for (const [base] of groups) fs.symlinkSync(path.join(root, base, 'node_modules'), path.join(staged, base, 'node_modules'), 'dir');
  const syntax = inputs.filter(f => f.endsWith('.mjs')); for (const file of syntax) await run(['--check', file]); report.syntax = { checked_modules: syntax.length };
  const source = fs.readFileSync(path.join(staged, unit), 'utf8'); inventory(source);
  const args = ['--test', '--test-concurrency=1', '--test-reporter=tap', unit], formal = await run(args);
  report.suite = summary(formal.stdout); report.database = metadata(formal.stdout); assert.equal(report.database.version, '170011'); assert.equal(report.database.tcp, '');
  async function tiny(name, contents, expectedExit, expectedError, expectedIds = ids) {
    const file = name + '.test.mjs'; fs.writeFileSync(path.join(staged, file), contents);
    const child = await run(['--test', '--test-reporter=tap', file], expectedExit);
    assert.throws(() => summary(child.stdout, expectedIds), e => e instanceof assert.AssertionError && e.message.includes(expectedError));
    report.runner_controls.push({ name, kind: 'actual_node_process', observed_exit: child.status, detected: expectedError });
  }
  await tiny('empty_test_discovery', '', 0, 'TEST_COUNT_MISMATCH');
  assert.throws(() => inventory(source + "\ntest('Q01 duplicate synthetic method', async () => {});\n"), e => e.message.includes('DUPLICATE_INVENTORY'));
  report.runner_controls.push({ name: 'duplicate_literal_inventory', kind: 'inventory_check_only', detected: 'DUPLICATE_INVENTORY' });
  await tiny('unexpected_test_count', "import test from 'node:test';test('synthetic one',()=>{});\n", 0, 'TEST_COUNT_MISMATCH');
  await tiny('failed_assertion_is_not_pass', "import test from 'node:test';import assert from 'node:assert/strict';test('Q01 synthetic fail',()=>assert.fail());\n", 1, 'TEST_SUITE_FAILED', ['Q01']);
  await tiny('skip_is_not_pass', "import test from 'node:test';test.skip('Q01 synthetic skip',()=>{});\n", 0, 'NONPASS_TESTS', ['Q01']);
  async function negative(name, changes, required) {
    const child = await mutated(changes, () => run(args, 1)), s = summary(child.stdout, ids, true); assert(s.failed > 0, 'MUTATION_SURVIVED'); assert.deepEqual(metadata(child.stdout), report.database);
    const failedIds = [...child.stdout.matchAll(/^not ok \d+ - (Q\d{2}) /gm)].map(m => m[1]);
    for (const id of required) { const block = child.stdout.match(new RegExp(`^not ok \\d+ - ${id} [\\s\\S]*?(?=^# Subtest:|^1\\.\\.)`, 'm'))?.[0]; assert(block?.includes("code: 'ERR_ASSERTION'"), 'EXPECTED_CONTENT_ASSERTION_MISSING'); }
    report.runner_controls.push({ name, kind: 'temporary_source_mutation', observed_exit: child.status, failed_methods: s.failed, failed_method_ids: failedIds, required_assertion_failures: required });
  }
  await negative('ignore_raw_duplicate_keys_in_composed_path', [['contracts/memory-api/raw-json/decode.mjs', s => replaceOnce(s, "if (keys.has(key)) stop('DUPLICATE_KEY');", '')]], ['Q18']);
  await negative('bypass_signature_in_composed_path', [['contracts/identity/read-api.mjs', s => replaceOnce(s, 'const verified=await jwtVerify(token,jwks,verificationOptions);', "const verified={payload:JSON.parse(Buffer.from(token.split('.')[1],'base64url').toString('utf8'))};")]], ['Q05']);
  await negative('disable_current_session_revocation_in_composed_database', [['contracts/identity/sql/identity_fixture.sql', s => replaceOnce(replaceOnce(s, "OR s.state<>'active' ", ''), "s.state='active' AND s.expires_at", 's.expires_at')]], ['Q07', 'Q30']);
  await negative('disable_cursor_identity_and_parameter_binding', [['contracts/identity/read-api.mjs', s => replaceOnce(s, '||entry.binding!==binding', '')]], ['Q09', 'Q10', 'Q11', 'Q13']);
  await negative('disable_both_readonly_operation_gates', [
    ['contracts/identity/raw-read-api.mjs', s => replaceOnce(s, "if (!['knowledge.get', 'knowledge.search'].includes(request.operation)) return failure(request, 'INVALID_REQUEST');", '')],
    ['contracts/identity/read-api.mjs', s => replaceOnce(s, "if(!['knowledge.get','knowledge.search'].includes(r.operation))return failure(r,'INVALID_REQUEST');", '')],
  ], ['Q21']);
  await negative('ignore_cumulative_body_limit_at_composed_entry', [['contracts/memory-api/raw-json/decode.mjs', s => replaceOnce(s, "if (length > LIMITS.raw_bytes - used) stop('RAW_BYTES_EXCEEDED');", '')]], ['Q26']);
  const probe = 'fault-probe.mjs';
  async function fault(name, from, to, code, expectedLeases) {
    fs.writeFileSync(path.join(staged, probe), `import assert from 'node:assert/strict';
import {SignJWT,exportJWK,generateKeyPair} from './contracts/identity/node_modules/jose/dist/webapi/index.js';
import {startSyntheticCluster} from './contracts/postgres/cluster.mjs';
import {install,reset,issuer,claims,request} from './contracts/identity/read-api-fixtures.mjs';
import {audience} from './contracts/identity/fixtures.mjs';
import {createRawReadApi} from './contracts/identity/raw-read-api.mjs';
let cluster,pool,leases=0;
try{cluster=await startSyntheticCluster();pool=await install(cluster);await reset(cluster);
const keys=await generateKeyPair('ES256'),kid='pi111-fault-key';
const publicJWKS={keys:[{...await exportJWK(keys.publicKey),kid,alg:'ES256',use:'sig'}]};
const api=createRawReadApi({issuer,audience,publicJWKS,connect:async()=>{leases++;return pool.connect();}}),r=request();
const token=await new SignJWT(claims()).setProtectedHeader({alg:'ES256',kid,typ:'JWT'}).sign(keys.privateKey);
for(const chunked of [false,true]){let out;if(chunked){const body=api.createBody();body.write(Buffer.from(JSON.stringify(r)));out=await body.finish('Bearer '+token);}else out=await api.dispatch(Buffer.from(JSON.stringify(r)),'Bearer '+token);
assert.deepEqual(out,{api_version:'0.1',request_id:r.request_id,operation:r.operation,status:'error',error:{code:${JSON.stringify(code)},retryable:${code === 'UNAVAILABLE'}}});}
assert.equal(leases,${expectedLeases});
}finally{try{if(pool)await pool.end();}finally{if(cluster)await cluster.stop();}}
`);
    const child = await mutated([['contracts/identity/read-api.mjs', s => replaceOnce(s, from, to)]], () => run([probe]));
    report.runner_controls.push({ name, kind: 'temporary_source_fault', observed_exit: child.status, observed_code: code, observed_database_leases: expectedLeases, entries: ['raw', 'chunked'] });
  }
  await fault('unexpected_dispatch_exception_is_body_free', 'async dispatch(request,authorization){', "async dispatch(request,authorization){throw new Error('SYNTHETIC_PRIVATE_OUTPUT_FRAGMENT');", 'UNAVAILABLE', 0);
  await fault('invalid_inner_exchange_cannot_escape_new_output_gate', 'return out;', "return {...out,request_id:'synthetic-wrong-correlation'};", 'INTEGRITY_ERROR', 2);
  assert.equal(report.runner_controls.length, 13); assert.deepEqual(fingerprints(root), report.inputs_sha256, 'SOURCE_CHANGED_DURING_VALIDATION'); assert.deepEqual(fingerprints(staged), report.inputs_sha256, 'STAGED_INPUT_CHANGED');
  assert.deepEqual(runtimeHashes(), report.environment.dependency_runtime_sha256, 'DEPENDENCY_RUNTIME_CHANGED');
  for (const [file, digest] of Object.entries(report.environment.native_files_sha256)) assert.equal(hash(path.join(native, file)), digest, 'NATIVE_INPUT_CHANGED');
  for (const [file, digest] of Object.entries(report.environment.installed_manifests_sha256)) assert.equal(hash(path.join(root, file)), digest, 'INSTALLED_MANIFEST_CHANGED');
  report.input_fingerprints_unchanged = true; report.status = 'passed';
} catch (e) {
  report.status = 'failed'; report.failure = e instanceof assert.AssertionError ? e.message.split('\n')[0] : 'VALIDATION_RUNNER_ERROR'; process.exitCode = 1;
} finally {
  try { if (staged) { owned(); fs.rmSync(staged, { recursive: true }); report.temporary_cluster_and_runner_cleanup = 'completed'; } else report.temporary_cluster_and_runner_cleanup = 'not_started'; }
  catch { report.status = 'failed'; report.failure = 'TEMPORARY_CLEANUP_FAILED'; process.exitCode = 1; }
  report.finished_utc = new Date().toISOString();
  if (reportPath) { assert(fs.lstatSync(path.dirname(reportPath)).isDirectory()); if (fs.existsSync(reportPath)) assert(fs.lstatSync(reportPath).isFile()); fs.writeFileSync(reportPath, JSON.stringify(report, null, 2) + '\n'); }
  console.log(JSON.stringify(report, null, 2));
}
