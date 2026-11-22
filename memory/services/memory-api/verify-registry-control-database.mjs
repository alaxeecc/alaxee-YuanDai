/** One-shot owned LOCAL native pg/Hyperdrive-model integration verifier. NO cloud, real account, install, deployment or hosted admission. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createHash, randomBytes } from 'node:crypto';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
assert.equal(process.argv.length, 2, 'REGISTRY_CONTROL_DATABASE_RUNNER_NO_ARGUMENTS');
const sources = ['./registry-control-database.mjs', './registry-control-database-worker-fixture.mjs', './registry-control-database-fixtures.mjs',
  './registry-control-database.test.mjs', './verify-registry-control-database.mjs', './registry-control-journal-worker-fixture.mjs',
  './registry-control-journal-driver-fixture.mjs', './registry-control-rpc-value.mjs', './registry-control-entry.mjs', './registry-stop-intent.mjs',
  './registry-stop-settlement.mjs', './registry-stop-observer.mjs', '../../contracts/identity/cloudflare-access-local/verifier.mjs',
  '../../contracts/memory-api/raw-json/decode.mjs', '../../contracts/postgres/cluster.mjs', '../../contracts/postgres/prepare.mjs',
  '../../contracts/postgres/fixtures.mjs', '../../contracts/postgres/sql/context_fixture.sql', '../../contracts/postgres/sql/baseline.sql',
  '../../contracts/identity/sql/identity_fixture.sql', '../../contracts/identity/sql/read_api_fixture.sql',
  './sql/read-fixture.sql', './sql/registry-gateway-fixture.sql', './sql/registry-stop-fixture.sql',
  '../../contracts/postgres/node_modules/pg/lib/stream.js', '../../contracts/postgres/node_modules/pg/lib/connection.js',
  '../../contracts/postgres/node_modules/pg/lib/client.js', '../../contracts/postgres/node_modules/pg/lib/connection-parameters.js',
  '../../contracts/postgres/node_modules/pg-cloudflare/dist/index.js', './credential-custody/node_modules/miniflare/dist/src/index.js'];
const hashes = () => sources.map(p => createHash('sha256').update(fs.readFileSync(new URL(p, import.meta.url))).digest('hex'));
const before = hashes();
for (const [p, version] of [['./credential-custody/node_modules/miniflare/package.json', '4.20260730.0'],
  ['./credential-custody/node_modules/workerd/package.json', '1.20260730.1'], ['./credential-custody/node_modules/esbuild/package.json', '0.28.2'],
  ['../../contracts/identity/node_modules/jose/package.json', '6.2.17'], ['../../contracts/postgres/node_modules/pg/package.json', '8.23.1'],
  ['../../contracts/postgres/node_modules/pg-cloudflare/package.json', '1.4.1'], ['../../contracts/postgres/node_modules/@embedded-postgres/linux-x64/package.json', '17.11.0-beta.19']])
  assert.equal(JSON.parse(fs.readFileSync(new URL(p, import.meta.url), 'utf8')).version, version, 'RCD_DEPENDENCY_CHANGED');
const parent = fs.mkdtempSync(path.join(os.tmpdir(), 'memory-rcd-')); fs.chmodSync(parent, 0o700);
const parentIdentity = fs.lstatSync(parent), marker = randomBytes(24).toString('hex'), markerPath = path.join(parent, 'owned-runner');
fs.writeFileSync(markerPath, marker, { flag: 'wx', mode: 0o600 });
const root = fs.mkdtempSync(path.join(parent, 'control-database-state-')); fs.chmodSync(root, 0o700);
const rootIdentity = fs.lstatSync(root), stateMarker = path.join(root, 'owned-state'); fs.writeFileSync(stateMarker, marker, { flag: 'wx', mode: 0o600 });
let child, timer, hardStop, timedOut = false, overflow = false, cleaned = false, exitCode = 1, testExit = null, stdout = '', stderr = '', failureTag, testCounts;
function kill(signal) { try { process.kill(-child.pid, signal); } catch (e) { if (e.code !== 'ESRCH') throw e; } }
try {
  child = spawn(process.execPath, ['--test', '--test-concurrency=1', '--test-reporter=tap', '--test-timeout=100000',
    fileURLToPath(new URL('./registry-control-database.test.mjs', import.meta.url))], { cwd: fileURLToPath(new URL('.', import.meta.url)),
    detached: true, stdio: ['ignore', 'pipe', 'pipe'], env: { PATH: '/usr/local/bin:/usr/bin:/bin', HOME: parent, TMPDIR: parent,
      LANG: 'C', LC_ALL: 'C', TZ: 'UTC', NODE_OPTIONS: '', NODE_DISABLE_COMPILE_CACHE: '1',
      PI1_REGISTRY_CONTROL_DATABASE_TEST: 'fresh-local-control-database-v1', REGISTRY_CONTROL_DATABASE_ROOT: root } });
  for (const [stream, isError] of [[child.stdout, false], [child.stderr, true]]) {
    stream.setEncoding('utf8'); stream.on('data', text => { if (Buffer.byteLength(isError ? stderr : stdout) + Buffer.byteLength(text) > 131072) {
      overflow = true; kill('SIGKILL'); return; }
    if (isError) { stderr += text; process.stderr.write(text); } else { stdout += text; process.stdout.write(text); } });
  }
  timer = setTimeout(() => { timedOut = true; kill('SIGTERM'); hardStop = setTimeout(() => kill('SIGKILL'), 1000); }, 120000);
  const ended = await new Promise((resolve, reject) => { child.once('error', reject); child.once('close', (code, signal) => resolve({ code, signal })); });
  clearTimeout(timer); clearTimeout(hardStop); testExit = ended.code;
  assert(!timedOut && !overflow && ended.signal === null && Number.isInteger(ended.code), 'RCD_EXIT_UNKNOWN');
  let alive = true; try { process.kill(-child.pid, 0); } catch (e) { if (e.code === 'ESRCH') alive = false; else throw e; }
  assert(!alive, 'RCD_PROCESS_GROUP_REMAINS'); assert.deepEqual(hashes(), before, 'RCD_SOURCE_CHANGED_DURING_RUN');
  for (const [dir, original] of [[parent, parentIdentity], [root, rootIdentity]]) { const s = fs.lstatSync(dir);
    assert(s.isDirectory() && !s.isSymbolicLink() && s.uid === process.getuid() && s.dev === original.dev && s.ino === original.ino && (s.mode & 0o777) === 0o700); }
  for (const p of [markerPath, stateMarker]) { const s = fs.lstatSync(p); assert(s.isFile() && !s.isSymbolicLink() && s.uid === process.getuid() && (s.mode & 0o777) === 0o600); assert.equal(fs.readFileSync(p, 'utf8'), marker); }
  assert.deepEqual(fs.readdirSync(parent).sort(), [path.basename(root), 'owned-runner'].sort(), 'RCD_ARTIFACTS_OUTSIDE_STATE');
  fs.rmSync(parent, { recursive: true }); cleaned = true;
  const count = name => { const m = [...stdout.matchAll(new RegExp('^# ' + name + ' ([0-9]+)$', 'gm'))]; assert.equal(m.length, 1, 'RCD_TAP_SUMMARY_MISSING'); return Number(m[0][1]); };
  testCounts = Object.fromEntries(['tests', 'suites', 'pass', 'fail', 'cancelled', 'skipped', 'todo'].map(k => [k, count(k)]));
  assert.equal(testCounts.tests, 9); assert.equal(testCounts.pass + testCounts.fail + testCounts.cancelled + testCounts.skipped + testCounts.todo, 9);
  assert.deepEqual([...stdout.matchAll(/^# Subtest: (RCD[0-9]{2}) /gm)].map(m => m[1]), Array.from({ length: 9 }, (_, i) => 'RCD' + String(i + 1).padStart(2, '0')), 'RCD_DISCOVERY_MISMATCH');
  const facts = prefix => { const m = [...stdout.matchAll(new RegExp('^# ' + prefix + ' (\\{.*\\})$', 'gm'))]; assert.equal(m.length, 1, 'RCD_FACTS_MISSING'); return JSON.parse(m[0][1]); };
  const meta = facts('REGISTRY_CONTROL_DATABASE_LOCAL_META'), clean = facts('REGISTRY_CONTROL_DATABASE_LOCAL_CLEAN');
  for (const f of [meta, clean]) {
    assert.equal(f.profile, 'cloudflare-access-registry-control.v1-local-candidate'); assert.equal(f.registry_profile, 'supabase-auth-registry-read.v1-local-candidate');
    for (const [k, v] of Object.entries({ pg: '8.23.1', pg_cloudflare: '1.4.1', miniflare: '4.20260730.0', workerd: '1.20260730.1', esbuild: '0.28.2', jose: '6.2.17' })) assert.equal(f[k], v);
    for (const k of ['actual_control_worker', 'actual_original_journals', 'actual_local_pg', 'local_hyperdrive_binding_model', 'raw_byte_relay_not_sql_mock', 'synthetic_access_identity']) assert.equal(f[k], true);
    for (const k of ['database_transport_mocked', 'cloud_hyperdrive', 'cloud_cache_disabled_verified', 'cloud_tls_verified', 'cloud_pool_or_no_replay_verified',
      'real_auth', 'cloud_access', 'production_control_authenticated', 'registry_stop_confirmed', 'credentials_published', 'authorization_granted',
      'independent_currentness', 'hosted_admission', 'duration_bound_proven']) assert.equal(f[k], false, 'RCD_SCOPE_FLAG');
  }
  for (const k of ['open_runtimes', 'open_databases', 'open_relays', 'network_denials', 'unexpected_outbound']) assert.equal(clean[k], 0, 'RCD_CLEANUP_COUNTER');
  assert.equal(stderr, '', 'RCD_TEST_STDERR'); assert.equal(ended.code, 0, 'RCD_TESTS_FAILED');
  for (const k of ['runtime_starts', 'pg_starts', 'native_socket_connections', 'wire_commit_tags', 'synthetic_wire_commit_ack_drops']) assert(Number.isSafeInteger(clean[k]) && clean[k] > 0, 'RCD_POSITIVE_COUNTER_MISSING_' + k);
  assert.deepEqual(clean.pg_settings, { version: '170011', tcp: '', fsync: 'on', sync: 'on' }); assert.equal(testCounts.pass, 9); assert.equal(testCounts.fail, 0);
  for (const k of ['suites', 'cancelled', 'skipped', 'todo']) assert.equal(testCounts[k], 0); exitCode = 0;
} catch (error) {
  failureTag = error.code === 'ERR_ASSERTION' ? error.message.split('\n')[0] : 'REGISTRY_CONTROL_DATABASE_RUNNER_FAILED';
  if (child?.pid) try { kill('SIGKILL'); } catch {} // Unknown ownership/exit keeps ONLY this run's directory, never a sweep, retry or recovery.
} finally {
  clearTimeout(timer); clearTimeout(hardStop);
  console.log(JSON.stringify({ status: 'REGISTRY_CONTROL_DATABASE_LOCAL_VERIFICATION_EXIT', exit_code: exitCode, test_exit_code: testExit,
    local_pg_model_integration_verified: exitCode === 0, hosted_hyperdrive_verified: false, production_control_authenticated: false,
    hosted_admission: false, cleanup_confirmed: cleaned, timed_out: timedOut, output_overflow: overflow,
    ...(testCounts ? { test_counts: testCounts } : {}), ...(failureTag ? { failure_tag: failureTag } : {}) }));
  process.exitCode = exitCode;
}
