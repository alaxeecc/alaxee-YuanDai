/** ONE-SHOT owned LOCAL receipt verifier. Zero target arguments, installation, real identity, cloud, CI or release. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { randomBytes } from 'node:crypto';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

assert.equal(process.argv.length, 2, 'REGISTRY_STOP_NO_ARGUMENTS');
const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'memory-rgc-')); fs.chmodSync(dir, 0o700);
const identity = fs.lstatSync(dir), marker = randomBytes(24).toString('hex'), markerPath = path.join(dir, 'owned-by-registry-stop-runner');
fs.writeFileSync(markerPath, marker, { mode: 0o600, flag: 'wx' });
let child, timer, hardStop, testExit = null, timedOut = false, overflow = false, cleaned = false, exitCode = 1;
let stdout = '', stderr = '', failureTag;
function kill(signal) { try { process.kill(-child.pid, signal); } catch (error) { if (error.code !== 'ESRCH') throw error; } }
try {
  child = spawn(process.execPath, ['--test', '--test-concurrency=1', '--test-reporter=tap', '--test-timeout=60000',
    fileURLToPath(new URL('./registry-stop.test.mjs', import.meta.url))], {
    cwd: fileURLToPath(new URL('.', import.meta.url)), detached: true, stdio: ['ignore', 'pipe', 'pipe'],
    env: { PATH: '/usr/local/bin:/usr/bin:/bin', HOME: dir, TMPDIR: dir, LANG: 'C', LC_ALL: 'C', TZ: 'UTC',
      NODE_OPTIONS: '', NODE_DISABLE_COMPILE_CACHE: '1', PI1_MEMORY_RPC_SQL_TEST: 'fresh-local-only',
      PI1_REGISTRY_STOP_TEST: 'fresh-registry-stop-only-v1' },
  });
  for (const [stream, isError] of [[child.stdout, false], [child.stderr, true]]) {
    stream.setEncoding('utf8'); stream.on('data', text => {
      if (Buffer.byteLength(isError ? stderr : stdout) + Buffer.byteLength(text) > 65536) { overflow = true; kill('SIGKILL'); return; }
      if (isError) { stderr += text; process.stderr.write(text); } else { stdout += text; process.stdout.write(text); }
    });
  }
  timer = setTimeout(() => { timedOut = true; kill('SIGTERM'); hardStop = setTimeout(() => kill('SIGKILL'), 1000); }, 90000);
  const ended = await new Promise((resolve, reject) => {
    child.once('error', reject); child.once('close', (code, signal) => resolve({ code, signal }));
  });
  clearTimeout(timer); clearTimeout(hardStop); testExit = ended.code;
  assert(!timedOut && !overflow && ended.signal === null && Number.isInteger(ended.code), 'REGISTRY_STOP_TEST_EXIT_UNKNOWN');
  let alive = true;
  try { process.kill(-child.pid, 0); } catch (error) { if (error.code === 'ESRCH') alive = false; else throw error; }
  assert(!alive, 'REGISTRY_STOP_PROCESS_GROUP_REMAINS');
  const current = fs.lstatSync(dir), mark = fs.lstatSync(markerPath);
  assert(current.isDirectory() && current.dev === identity.dev && current.ino === identity.ino && (current.mode & 0o777) === 0o700);
  assert(mark.isFile() && (mark.mode & 0o777) === 0o600 && fs.readFileSync(markerPath, 'utf8') === marker);
  assert.deepEqual(fs.readdirSync(dir), ['owned-by-registry-stop-runner'], 'REGISTRY_STOP_ARTIFACTS_REMAIN');
  fs.rmSync(dir, { recursive: true }); cleaned = true;
  const count = name => {
    const found = [...stdout.matchAll(new RegExp('^# ' + name + ' ([0-9]+)$', 'gm'))];
    assert.equal(found.length, 1, 'REGISTRY_STOP_TAP_SUMMARY_MISSING'); return Number(found[0][1]);
  };
  assert.equal(count('tests'), 17); assert.equal(count('suites'), 0);
  for (const name of ['cancelled', 'skipped', 'todo']) assert.equal(count(name), 0);
  assert.equal(count('pass') + count('fail'), 17);
  assert.deepEqual([...stdout.matchAll(/^# Subtest: (RS[0-9]{2}) /gm)].map(match => match[1]),
    Array.from({ length: 17 }, (_, i) => 'RS' + String(i + 1).padStart(2, '0')), 'REGISTRY_STOP_DISCOVERY_MISMATCH');
  const facts = prefix => {
    const found = [...stdout.matchAll(new RegExp('^# ' + prefix + ' (\\{.*\\})$', 'gm'))];
    assert.equal(found.length, 1, 'REGISTRY_STOP_FACTS_MISSING'); return JSON.parse(found[0][1]);
  };
  const meta = facts('REGISTRY_STOP_LOCAL_META'), clean = facts('REGISTRY_STOP_LOCAL_CLEAN');
  for (const item of [meta, clean]) {
    assert.equal(item.profile, 'supabase-auth-registry-read.v1-local-candidate'); assert.equal(item.authority, 'project_registry');
    assert.equal(item.local_same_transaction_receipt, true);
    for (const flag of ['real_auth', 'gateway_jwt_signature_verified', 'user_jwt_signature_verified', 'production_control_wired',
      'control_authentication_established', 'durable_control_intent_implemented', 'independent_currentness_established',
      'credentials_published', 'registry_stop_confirmed', 'hosted_admission', 'cloud_access', 'old_b_repaired', 'duration_bound_proven']) assert.equal(item[flag], false);
  }
  assert.equal(meta.engine, 'postgres (PostgreSQL) 17.11'); assert.equal(meta.version, '170011');
  assert.equal(meta.tcp, ''); assert.equal(meta.fsync, 'on'); assert.equal(meta.sync, 'on'); assert.equal(meta.install_enrolled_nothing, true);
  assert.equal(clean.open_connections, 0); assert.equal(clean.network_denials, 0);
  for (const name of ['gateway_updates', 'receipt_inserts', 'observation_connections']) assert(Number.isInteger(clean[name]) && clean[name] > 0);
  assert.equal(stderr, ''); assert.equal(ended.code, 0, 'REGISTRY_STOP_TESTS_FAILED'); assert.equal(count('pass'), 17); assert.equal(count('fail'), 0);
  exitCode = 0;
} catch (error) {
  failureTag = error.code === 'ERR_ASSERTION' ? error.message.split('\n')[0] : 'REGISTRY_STOP_RUNNER_FAILED';
  if (child?.pid) try { kill('SIGKILL'); } catch {}
  // Unknown process/ownership settlement retains ONLY this run's directory. No broad sweep, retry or original-writer recovery.
} finally {
  clearTimeout(timer); clearTimeout(hardStop);
  console.log(JSON.stringify({ status: 'REGISTRY_STOP_LOCAL_VERIFICATION_EXIT', exit_code: exitCode, test_exit_code: testExit,
    local_receipt_verified: exitCode === 0, registry_stop_confirmed: false, credentials_published: false, hosted_admission: false,
    cleanup_confirmed: cleaned, timed_out: timedOut, output_overflow: overflow, ...(failureTag ? { failure_tag: failureTag } : {}) }));
  process.exitCode = exitCode;
}
