#!/usr/bin/env node
/** PI-1.12: reviewed public copy + pinned dependencies + fresh synthetic PG and Unix HTTP sockets only. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createHash, randomBytes } from 'node:crypto';
import { spawn } from 'node:child_process';

const root = fileURLToPath(new URL('../', import.meta.url));
const inputs = [
  ...['package.json', 'package-lock.json', 'prepare.mjs', 'cluster.mjs', 'fixtures.mjs', 'sql/context_fixture.sql', 'sql/baseline.sql'].map(f => 'contracts/postgres/' + f),
  ...['package.json', 'package-lock.json', 'fixtures.mjs', 'sql/identity_fixture.sql', 'read-api.mjs', 'read-api-fixtures.mjs', 'sql/read_api_fixture.sql', 'raw-read-api.mjs', 'restricted-http-host.mjs', 'http-read-server.mjs', 'http-read-test.mjs'].map(f => 'contracts/identity/' + f),
  ...['package.json', 'package-lock.json', 'validate.mjs', 'v0.1/schema.json', 'v0.1/operations.json', 'raw-json/decode.mjs', 'raw-json/request.mjs', 'raw-json/fixtures.mjs'].map(f => 'contracts/memory-api/' + f),
  'scripts/verify_pi112.mjs',
];
const groups = [['contracts/postgres', { '@embedded-postgres/linux-x64': '17.11.0-beta.19', pg: '8.23.1' }],
  ['contracts/identity', { jose: '6.2.17' }], ['contracts/memory-api', { ajv: '8.20.0', 'ajv-formats': '3.0.1' }]];
// Source mutations target the shared restricted core that now implements the PI-1.12 framing/deadline/admission profile.
const unit = 'contracts/identity/http-read-test.mjs', adapter = 'contracts/identity/restricted-http-host.mjs';
const ids = Array.from({ length: 40 }, (_, i) => 'H' + String(i + 1).padStart(2, '0'));
const hash = p => createHash('sha256').update(fs.readFileSync(p)).digest('hex');
const fingerprints = where => Object.fromEntries(inputs.map(f => { const p = path.join(where, f); assert(fs.lstatSync(p).isFile(), 'NONREGULAR_PUBLIC_INPUT'); return [f, hash(p)]; }));
const report = { scope: 'PI-1.12 restricted HTTP/1.1 -> existing raw/authenticated API 0.1 get/search; actual Unix socket and synthetic database integration only',
  status: 'running', started_utc: new Date().toISOString(), environment: { platform: process.platform, arch: process.arch, node: process.version },
  input_policy: 'Twenty-seven named public inputs (the shared restricted HTTP core was extracted after the original report); three unchanged private development package/lock pairs and existing dependency directories. No install, real data, TCP or cloud. Not a hermetic/OS sandbox or dependency-source audit.',
  runner_controls: [], exclusions: ['real memory/private checkpoint/user device, model or companion experience',
    'public/TCP listener, TLS, reverse proxy/framing compatibility, HTTP/2, browser/cookie/CORS authentication, keep-alive, transfer coding, decompression or MCP',
    'real Auth provider, login/pairing/refresh or remote keys', 'cloud resources, existing databases, installation/spending',
    'nine other contract operations, writes/receipts/idempotency/independent governance', 'nonempty Source/Evidence/verification metadata support or Knowledge View integration',
    'underlying SQL cancellation, final-send/revocation atomicity, client receipt acknowledgment, preemptive CPU/RSS/OS or multi-process resource protection',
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
  const names = [...source.matchAll(/^test\('(H\d{2}) [^']+', async \(\) => \{/gm)].map(m => m[1]);
  assert(names.length, 'EMPTY_INVENTORY'); assert.equal(new Set(names).size, names.length, 'DUPLICATE_INVENTORY');
  assert.deepEqual(names, ids, 'INVENTORY_DRIFT'); return names;
}
function summary(text, expected = ids, allowFailures = false) {
  const count = name => {
    const found = [...text.matchAll(new RegExp(`^# ${name} (\\d+)$`, 'gm'))];
    assert.equal(found.length, 1, 'MISSING_TAP_SUMMARY'); return Number(found[0][1]);
  };
  const s = { unit: 'node_http_read_integration_methods', total: count('tests'), passed: count('pass'), failed: count('fail'),
    cancelled: count('cancelled'), skipped: count('skipped'), todo: count('todo') };
  assert.equal(s.total, expected.length, 'TEST_COUNT_MISMATCH'); assert.equal(s.cancelled + s.skipped + s.todo, 0, 'NONPASS_TESTS');
  assert.deepEqual([...text.matchAll(/^# Subtest: (H\d{2}) /gm)].map(m => m[1]), expected, 'DISCOVERY_MISMATCH');
  assert.equal(s.passed + s.failed, s.total, 'INCOMPLETE_TESTS'); if (!allowFailures) assert.equal(s.failed, 0, 'TEST_SUITE_FAILED'); return s;
}
function metadata(text) {
  const m = [...text.matchAll(/^# PI112_META (.+)$/gm)]; assert.equal(m.length, 1, 'ENGINE_METADATA_MISSING'); return JSON.parse(m[0][1]);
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
  if (result.signal || result.status !== expected) process.stderr.write(out + err); // Reviewed synthetic inputs only, never runtime data.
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
    assert.equal(path.resolve(process.argv[3]), path.join(root, 'docs/verification/pi112-validation.json'), 'REPORT_PATH_NOT_ALLOWED'); reportPath = path.resolve(process.argv[3]);
  } else assert.equal(process.argv.length, 2, 'USAGE_ERROR');
  assert.equal(process.platform, 'linux'); assert.equal(process.arch, 'x64'); assert(Number(process.versions.node.split('.')[0]) >= 22); assert(process.getuid() !== 0, 'NONROOT_REQUIRED'); fs.accessSync(process.execPath, fs.constants.X_OK);
  for (const dir of ['scripts', 'contracts', ...groups.flatMap(([base]) => [base, base + '/node_modules']), 'contracts/postgres/sql', 'contracts/identity/sql', 'contracts/memory-api/v0.1', 'contracts/memory-api/raw-json']) assert(fs.lstatSync(path.join(root, dir)).isDirectory(), 'NONREGULAR_INPUT_DIRECTORY');
  assert.equal(inputs.length, 27); report.inputs_sha256 = fingerprints(root);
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
  staged = fs.mkdtempSync('/tmp/pi112-verify-'); fs.chmodSync(staged, 0o700); identity = fs.lstatSync(staged); marker = randomBytes(24).toString('hex');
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
  assert.throws(() => inventory(source + "\ntest('H01 duplicate synthetic method', async () => {});\n"), e => e.message.includes('DUPLICATE_INVENTORY'));
  report.runner_controls.push({ name: 'duplicate_literal_inventory', kind: 'inventory_check_only', detected: 'DUPLICATE_INVENTORY' });
  await tiny('unexpected_test_count', "import test from 'node:test';test('synthetic one',()=>{});\n", 0, 'TEST_COUNT_MISMATCH');
  await tiny('failed_assertion_is_not_pass', "import test from 'node:test';import assert from 'node:assert/strict';test('H01 synthetic fail',()=>assert.fail());\n", 1, 'TEST_SUITE_FAILED', ['H01']);
  await tiny('skip_is_not_pass', "import test from 'node:test';test.skip('H01 synthetic skip',()=>{});\n", 0, 'NONPASS_TESTS', ['H01']);
  async function negative(name, change, required) {
    const child = await mutated([[adapter, change]], () => run(args, 1)), s = summary(child.stdout, ids, true); assert(s.failed > 0, 'MUTATION_SURVIVED'); assert.deepEqual(metadata(child.stdout), report.database);
    const failedIds = [...child.stdout.matchAll(/^not ok \d+ - (H\d{2}) /gm)].map(m => m[1]);
    for (const id of required) { const block = child.stdout.match(new RegExp(`^not ok \\d+ - ${id} [\\s\\S]*?(?=^# Subtest:|^1\\.\\.)`, 'm'))?.[0]; assert(block?.includes("code: 'ERR_ASSERTION'"), 'EXPECTED_CONTENT_ASSERTION_MISSING'); }
    report.runner_controls.push({ name, kind: 'temporary_source_mutation', observed_exit: child.status, failed_methods: s.failed, failed_method_ids: failedIds, required_assertion_failures: required });
  }
  await negative('dispatch_on_first_data_instead_of_trusted_framed_eof', s => replaceOnce(replaceOnce(s,
    "req.once('end', async () => {", "req.once('data', async () => {"),
    'if (performance.now() >= ctx.receiveDeadline || !req.complete || req.aborted || received !== selected.length || req.rawTrailers.length !== 0) {', 'if (false) {'), ['H16']);
  await negative('discard_duplicate_identity_and_header_gate', s => replaceOnce(s,
    "if (values.has(name)) return null; // Never use Node's joined/discarded duplicate identity or framing headers.", ''), ['H20']);
  await negative('allow_content_encoding_without_a_verified_decoder', s => replaceOnce(s, "'transfer-encoding', 'content-encoding', 'trailer'", "'transfer-encoding', 'trailer'"), ['H21']);
  await negative('ignore_explicit_http_host_binding', s => replaceOnce(s, "if (values.get('host')?.toLowerCase() !== authority) return null;", ''), ['H22']);
  await negative('release_inflight_capacity_before_underlying_work_settles', s => replaceOnce(replaceOnce(s,
    "ctx.phase = 'working'; inFlight++;", "ctx.phase = 'working'; inFlight++; inFlight--;"),
    'actually settles.\n        inFlight--;', 'actually settles.\n'), ['H29', 'H30']);
  const withoutReceiveClock = s => replaceOnce(replaceOnce(replaceOnce(s,
    "if (ctx.phase === 'receiving' && now >= ctx.receiveDeadline) return fixed.INVALID_REQUEST;", ''),
    "if (performance.now() >= ctx.receiveDeadline) { send(ctx, failure('INVALID_REQUEST')); return; }", ''),
    'performance.now() >= ctx.receiveDeadline || ', '');
  await negative('remove_absolute_receive_deadline', s => replaceOnce(withoutReceiveClock(s),
    "ctx.receiveTimer = setTimeout(() => send(ctx, failure('INVALID_REQUEST')), receiveTimeoutMs);", 'ctx.receiveTimer = undefined;'), ['H27']);
  await negative('rely_only_on_delayed_timers_for_completed_work', s => replaceOnce(s,
    "if (ctx.phase === 'working' && now >= ctx.workDeadline) return fixed.UNAVAILABLE;", ''), ['H39']);
  await negative('ignore_monotonic_reception_deadlines', s => replaceOnce(withoutReceiveClock(s),
    "if (!selected || performance.now() >= ctx.headerDeadline) {", 'if (!selected) {'), ['H40']);
  const probe = 'http-fault-probe.mjs';
  async function fault(name, replacement, code, expectedLeases) {
    fs.writeFileSync(path.join(staged, probe), `import assert from 'node:assert/strict';
import fs from 'node:fs';import os from 'node:os';import path from 'node:path';import net from 'node:net';import {once} from 'node:events';
import {SignJWT,exportJWK,generateKeyPair} from './contracts/identity/node_modules/jose/dist/webapi/index.js';
import {startSyntheticCluster} from './contracts/postgres/cluster.mjs';
import {install,reset,issuer,claims,request} from './contracts/identity/read-api-fixtures.mjs';
import {audience} from './contracts/identity/fixtures.mjs';
import {createReadHttpServer} from './contracts/identity/http-read-server.mjs';
let cluster,pool,server,client,dir,identity,leases=0;
try{cluster=await startSyntheticCluster();pool=await install(cluster);await reset(cluster);
const keys=await generateKeyPair('ES256'),kid='pi112-fault';
const publicJWKS={keys:[{...await exportJWK(keys.publicKey),kid,alg:'ES256',use:'sig'}]};
server=createReadHttpServer({issuer,audience,publicJWKS,connect:async()=>{leases++;return pool.connect();}},{authority:'memory.synthetic.invalid'});
dir=fs.mkdtempSync(path.join(os.tmpdir(),'pi112-fault-'));fs.chmodSync(dir,0o700);identity=fs.lstatSync(dir);
await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(path.join(dir,'s'),resolve);});
const token=await new SignJWT(claims()).setProtectedHeader({alg:'ES256',kid,typ:'JWT'}).sign(keys.privateKey),r=request(),body=Buffer.from(JSON.stringify(r));
client=net.createConnection({path:server.address()});client.on('error',()=>{});const chunks=[];client.on('data',b=>chunks.push(b));
let timed=false;const timer=setTimeout(()=>{timed=true;client.destroy();},3000);const closed=new Promise(resolve=>client.once('close',resolve));await once(client,'connect');
client.write(Buffer.concat([Buffer.from('POST /memory/v0.1/dispatch HTTP/1.1\\r\\nHost: memory.synthetic.invalid\\r\\nContent-Type: application/json\\r\\nContent-Length: '+body.length+'\\r\\nAuthorization: Bearer '+token+'\\r\\nConnection: close\\r\\n\\r\\n'),body]));
await closed;clearTimeout(timer);assert.equal(timed,false);const raw=Buffer.concat(chunks),text=raw.toString('utf8');
assert(!text.includes('SYNTHETIC_PRIVATE_'));assert((text.match(/HTTP\\/1\\.1 /g)??[]).length<=1);
const code=${JSON.stringify(code)};
if(code!==null){const at=raw.indexOf('\\r\\n\\r\\n');assert(at>0);const head=raw.subarray(0,at).toString('ascii'),bytes=raw.subarray(at+4);
assert(head.startsWith('HTTP/1.1 '+(code==='UNAVAILABLE'?503:500)+' '));assert(head.includes('Content-Length: '+bytes.length));
assert.deepEqual(JSON.parse(bytes.toString('utf8')),{api_version:'0.1',request_id:null,operation:null,status:'error',error:{code,retryable:code==='UNAVAILABLE'}});
}else{assert(!text.includes('INTEGRITY_ERROR')&&!text.includes('UNAVAILABLE'));const at=raw.indexOf('\\r\\n\\r\\n');if(at>=0){const m=/Content-Length: (\\d+)/i.exec(text.slice(0,at));assert(m);assert(raw.length-at-4<Number(m[1]));}}
assert.equal(leases,${expectedLeases});
}finally{if(client)client.destroy();if(server)await new Promise(resolve=>{server.closeAllConnections();server.close(()=>resolve());});
try{if(pool)await pool.end();}finally{if(cluster)await cluster.stop();if(dir){const s=fs.lstatSync(dir);assert(s.isDirectory()&&s.dev===identity.dev&&s.ino===identity.ino);fs.rmSync(dir,{recursive:true});}}}
`);
    const child = await mutated([[adapter, replacement]], () => run([probe]));
    report.runner_controls.push({ name, kind: 'temporary_source_fault', observed_exit: child.status,
      observed_code: code, observed_database_leases: expectedLeases, transport: 'actual Unix HTTP socket',
      ...(code === null ? { post_header_send_failure: 'closed without appended fallback; delivery not acknowledged' } : {}) });
  }
  await fault('unexpected_work_exception_is_fixed_and_uncorrelated', s => replaceOnce(s,
    'const response = await body.finish(authorization, { signal: ctx.controller.signal });', "throw new Error('SYNTHETIC_PRIVATE_WORK_FRAGMENT');"), 'UNAVAILABLE', 0);
  await fault('invalid_inner_response_never_crosses_transport_output_gate', s => replaceOnce(s,
    'const response = await body.finish(authorization, { signal: ctx.controller.signal });', "const response = {status:'ok',data:'SYNTHETIC_PRIVATE_OUTPUT_FRAGMENT'};"), 'INTEGRITY_ERROR', 0);
  await fault('send_exception_after_headers_cannot_append_a_second_response', s => replaceOnce(s,
    'ctx.res.writeHead(wire.status, headers(wire)); ctx.res.end(wire.bytes);',
    "ctx.res.writeHead(wire.status, headers(wire)); ctx.res.write(wire.bytes.subarray(0,8)); throw new Error('SYNTHETIC_PRIVATE_SEND_FRAGMENT');"), null, 1);
  assert.equal(report.runner_controls.length, 16); assert.deepEqual(fingerprints(root), report.inputs_sha256, 'SOURCE_CHANGED_DURING_VALIDATION'); assert.deepEqual(fingerprints(staged), report.inputs_sha256, 'STAGED_INPUT_CHANGED');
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
