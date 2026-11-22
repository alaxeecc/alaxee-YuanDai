/** One-shot owned LOCAL candidate verifier. No target, installation, credentials, Auth, HTTP, CI or deployment. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { randomBytes } from 'node:crypto';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

assert.equal(process.argv.length, 2, 'REGISTRY_GATEWAY_NO_ARGUMENTS');
const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'memory-rgw-')); fs.chmodSync(dir, 0o700);
const identity = fs.lstatSync(dir), marker = randomBytes(24).toString('hex'), markerPath = path.join(dir, 'owned-by-registry-gateway-runner');
fs.writeFileSync(markerPath, marker, { mode: 0o600, flag: 'wx' });
let child, timer, hardStop, timedOut = false, overflow = false, cleaned = false, exitCode = 1, stdout = '', stderr = '', failureTag;
function kill(signal) { try { process.kill(-child.pid, signal); } catch (e) { if (e.code !== 'ESRCH') throw e; } }
try {
  child = spawn(process.execPath, ['--test', '--test-concurrency=1', '--test-reporter=tap', '--test-timeout=60000',
    fileURLToPath(new URL('./registry-gateway.test.mjs', import.meta.url))], {
    cwd: fileURLToPath(new URL('.', import.meta.url)), detached: true, stdio: ['ignore', 'pipe', 'pipe'],
    env: { PATH: '/usr/local/bin:/usr/bin:/bin', HOME: dir, TMPDIR: dir, LANG: 'C', LC_ALL: 'C', TZ: 'UTC',
      NODE_OPTIONS: '', NODE_DISABLE_COMPILE_CACHE: '1', PI1_MEMORY_RPC_SQL_TEST: 'fresh-local-only',
      PI1_REGISTRY_GATEWAY_TEST: 'fresh-registry-authority-only-v1' },
  });
  for (const [stream, isError] of [[child.stdout, false], [child.stderr, true]]) {
    stream.setEncoding('utf8');
    stream.on('data', text => {
      const previous = isError ? stderr : stdout;
      if (Buffer.byteLength(previous) + Buffer.byteLength(text) > 65536) { overflow = true; kill('SIGKILL'); return; }
      if (isError) { stderr += text; process.stderr.write(text); } else { stdout += text; process.stdout.write(text); }
    });
  }
  timer = setTimeout(() => { timedOut = true; kill('SIGTERM'); hardStop = setTimeout(() => kill('SIGKILL'), 1000); }, 90000);
  const ended = await new Promise((resolve, reject) => {
    child.once('error', reject); child.once('close', (code, signal) => resolve({ code, signal }));
  });
  clearTimeout(timer); clearTimeout(hardStop);
  assert(!timedOut && !overflow && ended.signal === null && Number.isInteger(ended.code), 'REGISTRY_GATEWAY_EXIT_UNKNOWN');
  let alive = true;
  try { process.kill(-child.pid, 0); } catch (e) { if (e.code === 'ESRCH') alive = false; else throw e; }
  assert(!alive, 'REGISTRY_GATEWAY_PROCESS_GROUP_REMAINS');
  const current = fs.lstatSync(dir), markerStat = fs.lstatSync(markerPath);
  assert(current.isDirectory() && current.dev === identity.dev && current.ino === identity.ino && (current.mode & 0o777) === 0o700);
  assert(markerStat.isFile() && (markerStat.mode & 0o777) === 0o600);
  assert.equal(fs.readFileSync(markerPath, 'utf8'), marker, 'REGISTRY_GATEWAY_MARKER_CHANGED');
  assert.deepEqual(fs.readdirSync(dir), ['owned-by-registry-gateway-runner'], 'REGISTRY_GATEWAY_ARTIFACTS_REMAIN');
  fs.rmSync(dir, { recursive: true }); cleaned = true;
  assert.equal(ended.code, 0, 'REGISTRY_GATEWAY_TESTS_FAILED');
  const count = (name, expected) => {
    const matches = [...stdout.matchAll(new RegExp('^# ' + name + ' ([0-9]+)$', 'gm'))];
    assert.equal(matches.length, 1, 'REGISTRY_GATEWAY_TAP_SUMMARY_MISSING'); assert.equal(Number(matches[0][1]), expected);
  };
  for (const [name, expected] of Object.entries({ tests: 12, suites: 0, pass: 12, fail: 0, cancelled: 0, skipped: 0, todo: 0 })) count(name, expected);
  assert.deepEqual([...stdout.matchAll(/^# Subtest: (RG[0-9]{2}) /gm)].map(m => m[1]),
    Array.from({ length: 12 }, (_, i) => 'RG' + String(i + 1).padStart(2, '0')), 'REGISTRY_GATEWAY_DISCOVERY_MISMATCH');
  const facts = prefix => {
    const matches = [...stdout.matchAll(new RegExp('^# ' + prefix + ' (\\{.*\\})$', 'gm'))];
    assert.equal(matches.length, 1, 'REGISTRY_GATEWAY_FACTS_MISSING'); return JSON.parse(matches[0][1]);
  };
  const meta = facts('REGISTRY_GATEWAY_LOCAL_META'), clean = facts('REGISTRY_GATEWAY_LOCAL_CLEAN');
  for (const fact of [meta, clean]) {
    assert.equal(fact.profile, 'supabase-auth-registry-read.v1-local-candidate'); assert.equal(fact.authority, 'project_registry');
    for (const flag of ['native_eligibility_checked', 'gateway_jwt_signature_verified', 'user_jwt_signature_verified', 'auth_signed',
      'auth_started', 'postgrest_started', 'http_tested', 'cloud_access', 'production_profile_wired', 'hosted_admission', 'duration_bound_proven', 'old_b_repaired']) {
      assert.equal(fact[flag], false, 'REGISTRY_GATEWAY_SCOPE_FLAG');
    }
  }
  assert.equal(meta.engine, 'postgres (PostgreSQL) 17.11'); assert.equal(meta.version, '170011');
  assert.equal(meta.tcp, ''); assert.equal(meta.fsync, 'on'); assert.equal(meta.sync, 'on'); assert.equal(meta.native_schema_installed, false);
  assert.equal(clean.hook_connections, 0); assert.equal(clean.network_denials, 0); assert.equal(stderr, '');
  exitCode = 0;
} catch (error) {
  failureTag = error.code === 'ERR_ASSERTION' ? error.message.split('\n')[0] : 'REGISTRY_GATEWAY_RUNNER_FAILED';
  if (child?.pid) { try { kill('SIGKILL'); } catch {} }
  // Unknown cleanup state retains only this runner's directory. No retry, sweep or recovery of other state.
} finally {
  clearTimeout(timer); clearTimeout(hardStop);
  console.log(JSON.stringify({ status: 'REGISTRY_GATEWAY_LOCAL_VERIFICATION_EXIT', exit_code: exitCode,
    local_candidate_verified: exitCode === 0, hosted_admission: false, old_b_repaired: false,
    cleanup_confirmed: cleaned, timed_out: timedOut, output_overflow: overflow, ...(failureTag ? { failure_tag: failureTag } : {}) }));
  process.exitCode = exitCode;
}
