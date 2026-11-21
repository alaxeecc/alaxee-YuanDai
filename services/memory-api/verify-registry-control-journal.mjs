/** One-shot owned LOCAL workerd/journal integration verifier. No target, credential lookup, install, cloud, PG, Hyperdrive or deployment. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createHash, randomBytes } from 'node:crypto';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
assert.equal(process.argv.length, 2, 'REGISTRY_CONTROL_JOURNAL_RUNNER_NO_ARGUMENTS');
const sources = ['./registry-control-journal-worker-fixture.mjs', './registry-control-journal-driver-fixture.mjs', './registry-control-journal-fixtures.mjs',
  './registry-control-journal.test.mjs', './verify-registry-control-journal.mjs', './registry-control-rpc-value.mjs', './registry-control-entry.mjs', './registry-stop-intent.mjs',
  './registry-stop-settlement.mjs', '../../contracts/identity/cloudflare-access-local/verifier.mjs', '../../contracts/memory-api/raw-json/decode.mjs'];
const hashes = () => sources.map(p => createHash('sha256').update(fs.readFileSync(new URL(p, import.meta.url))).digest('hex'));
const before = hashes();
for (const [relative, version] of [['./credential-custody/node_modules/miniflare/package.json', '4.20260730.0'],
  ['./credential-custody/node_modules/workerd/package.json', '1.20260730.1'], ['./credential-custody/node_modules/esbuild/package.json', '0.28.2'],
  ['../../contracts/identity/node_modules/jose/package.json', '6.2.17']]) assert.equal(JSON.parse(fs.readFileSync(new URL(relative, import.meta.url), 'utf8')).version, version, 'RCJ_DEPENDENCY_CHANGED');
const parent = fs.mkdtempSync(path.join(os.tmpdir(), 'memory-rcj-')); fs.chmodSync(parent, 0o700);
const identity = fs.lstatSync(parent), marker = randomBytes(24).toString('hex'), markerPath = path.join(parent, 'owned-runner');
fs.writeFileSync(markerPath, marker, { mode: 0o600, flag: 'wx' });
const root = fs.mkdtempSync(path.join(parent, 'control-journal-state-')); fs.chmodSync(root, 0o700);
const rootIdentity = fs.lstatSync(root), stateMarker = path.join(root, 'owned-state'); fs.writeFileSync(stateMarker, marker, { mode: 0o600, flag: 'wx' });
let child, timer, hardStop, timedOut = false, overflow = false, cleaned = false, exitCode = 1, testExit = null, stdout = '', stderr = '', failureTag;
function kill(signal) { try { process.kill(-child.pid, signal); } catch (e) { if (e.code !== 'ESRCH') throw e; } }
try {
  child = spawn(process.execPath, ['--test', '--test-concurrency=1', '--test-reporter=tap', '--test-timeout=90000',
    fileURLToPath(new URL('./registry-control-journal.test.mjs', import.meta.url))], {
    cwd: fileURLToPath(new URL('.', import.meta.url)), detached: true, stdio: ['ignore', 'pipe', 'pipe'],
    env: { PATH: '/usr/local/bin:/usr/bin:/bin', HOME: parent, TMPDIR: parent, LANG: 'C', LC_ALL: 'C', TZ: 'UTC',
      NODE_OPTIONS: '', NODE_DISABLE_COMPILE_CACHE: '1', PI1_REGISTRY_CONTROL_JOURNAL_TEST: 'fresh-local-control-journal-v1', REGISTRY_CONTROL_JOURNAL_ROOT: root },
  });
  for (const [stream, isError] of [[child.stdout, false], [child.stderr, true]]) {
    stream.setEncoding('utf8'); stream.on('data', text => {
      if (Buffer.byteLength(isError ? stderr : stdout) + Buffer.byteLength(text) > 131072) { overflow = true; kill('SIGKILL'); return; }
      if (isError) { stderr += text; process.stderr.write(text); } else { stdout += text; process.stdout.write(text); }
    });
  }
  timer = setTimeout(() => { timedOut = true; kill('SIGTERM'); hardStop = setTimeout(() => kill('SIGKILL'), 1000); }, 120000);
  const ended = await new Promise((resolve, reject) => { child.once('error', reject); child.once('close', (code, signal) => resolve({ code, signal })); });
  clearTimeout(timer); clearTimeout(hardStop); testExit = ended.code;
  assert(!timedOut && !overflow && ended.signal === null && Number.isInteger(ended.code), 'RCJ_EXIT_UNKNOWN');
  let alive = true; try { process.kill(-child.pid, 0); } catch (e) { if (e.code === 'ESRCH') alive = false; else throw e; }
  assert(!alive, 'RCJ_PROCESS_GROUP_REMAINS'); assert.deepEqual(hashes(), before, 'RCJ_SOURCE_CHANGED_DURING_RUN');
  for (const [directory, original] of [[parent, identity], [root, rootIdentity]]) {
    const s = fs.lstatSync(directory); assert(s.isDirectory() && !s.isSymbolicLink() && s.dev === original.dev && s.ino === original.ino
      && s.uid === process.getuid() && (s.mode & 0o777) === 0o700);
  }
  for (const file of [markerPath, stateMarker]) { const s = fs.lstatSync(file); assert(s.isFile() && !s.isSymbolicLink() && s.uid === process.getuid() && (s.mode & 0o777) === 0o600); assert.equal(fs.readFileSync(file, 'utf8'), marker); }
  assert.deepEqual(fs.readdirSync(parent).sort(), ['owned-runner', path.basename(root)].sort(), 'RCJ_ARTIFACTS_OUTSIDE_STATE');
  fs.rmSync(parent, { recursive: true }); cleaned = true;
  const count = name => { const m = [...stdout.matchAll(new RegExp('^# ' + name + ' ([0-9]+)$', 'gm'))]; assert.equal(m.length, 1, 'RCJ_TAP_SUMMARY_MISSING'); return Number(m[0][1]); };
  assert.equal(count('tests'), 13); assert.equal(count('pass') + count('fail'), 13);
  for (const name of ['suites', 'cancelled', 'skipped', 'todo']) assert.equal(count(name), 0);
  assert.deepEqual([...stdout.matchAll(/^# Subtest: (RCJ[0-9]{2}) /gm)].map(m => m[1]), Array.from({ length: 13 }, (_, i) => 'RCJ' + String(i + 1).padStart(2, '0')), 'RCJ_DISCOVERY_MISMATCH');
  const facts = prefix => { const m = [...stdout.matchAll(new RegExp('^# ' + prefix + ' (\\{.*\\})$', 'gm'))]; assert.equal(m.length, 1, 'RCJ_FACTS_MISSING'); return JSON.parse(m[0][1]); };
  const meta = facts('REGISTRY_CONTROL_JOURNAL_LOCAL_META'), clean = facts('REGISTRY_CONTROL_JOURNAL_LOCAL_CLEAN');
  for (const f of [meta, clean]) {
    assert.equal(f.profile, 'cloudflare-access-registry-control.v1-local-candidate'); assert.equal(f.registry_profile, 'supabase-auth-registry-read.v1-local-candidate');
    assert.equal(f.miniflare, '4.20260730.0'); assert.equal(f.workerd, '1.20260730.1'); assert.equal(f.esbuild, '0.28.2'); assert.equal(f.jose, '6.2.17'); assert.equal(f.storage, 'actual local DO SQLite');
    for (const k of ['actual_isolated_control_worker', 'actual_original_journals', 'synthetic_access_identity', 'external_transport_mocked']) assert.equal(f[k], true);
    for (const k of ['private_capabilities_mocked', 'public_http_entry', 'real_auth', 'database_started', 'hyperdrive_started', 'cloud_access',
      'production_control_authentication', 'registry_stop_confirmed', 'credentials_published', 'authorization_granted', 'hosted_admission', 'independent_currentness', 'duration_bound_proven']) assert.equal(f[k], false, 'RCJ_SCOPE_FLAG');
  }
  for (const k of ['open_runtimes', 'network_denials', 'unexpected_outbound']) assert.equal(clean[k], 0);
  assert.equal(stderr, '', 'RCJ_TEST_STDERR'); assert.equal(ended.code, 0, 'RCJ_TESTS_FAILED');
  for (const k of ['runtime_starts', 'synthetic_stop_bridge_calls', 'synthetic_observation_bridge_calls']) assert(Number.isSafeInteger(clean[k]) && clean[k] > 0, 'RCJ_POSITIVE_COUNTER_MISSING_' + k);
  assert.equal(count('pass'), 13); assert.equal(count('fail'), 0); exitCode = 0;
} catch (error) {
  failureTag = error.code === 'ERR_ASSERTION' ? error.message.split('\n')[0] : 'REGISTRY_CONTROL_JOURNAL_RUNNER_FAILED';
  if (child?.pid) try { kill('SIGKILL'); } catch {}
  // Unknown ownership/process exit retains only this run's owned directory; no sweep, replay or recovery.
} finally {
  clearTimeout(timer); clearTimeout(hardStop);
  console.log(JSON.stringify({ status: 'REGISTRY_CONTROL_JOURNAL_LOCAL_VERIFICATION_EXIT', exit_code: exitCode, test_exit_code: testExit,
    local_journal_integration_verified: exitCode === 0, production_control_authenticated: false, hosted_admission: false,
    cleanup_confirmed: cleaned, timed_out: timedOut, output_overflow: overflow, ...(failureTag ? { failure_tag: failureTag } : {}) }));
  process.exitCode = exitCode;
}
