/** One-shot LOCAL crypto primitive verifier. No target, credential lookup, install, cloud, Auth or storage runtime. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { randomBytes } from 'node:crypto';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

assert.equal(process.argv.length, 2, 'REGISTRY_POLICY_NO_ARGUMENTS');
const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'registry-policy-local-')); fs.chmodSync(dir, 0o700);
const original = fs.lstatSync(dir), marker = randomBytes(24).toString('hex'), markerName = 'owned-by-registry-policy-runner';
const markerPath = path.join(dir, markerName); fs.writeFileSync(markerPath, marker, { mode: 0o600, flag: 'wx' });
let child, timer, hardStop, timedOut = false, overflow = false, cleaned = false, exitCode = 1, stdout = '', stderr = '', failureTag;
function kill(signal) { try { process.kill(-child.pid, signal); } catch (e) { if (e.code !== 'ESRCH') throw e; } }
try {
  child = spawn(process.execPath, ['--test', '--test-concurrency=1', '--test-reporter=tap', '--test-timeout=20000',
    fileURLToPath(new URL('./registry-policy.test.mjs', import.meta.url))], {
    cwd: fileURLToPath(new URL('.', import.meta.url)), detached: true, stdio: ['ignore', 'pipe', 'pipe'],
    env: { PATH: '/usr/local/bin:/usr/bin:/bin', HOME: dir, TMPDIR: dir, LANG: 'C', LC_ALL: 'C', TZ: 'UTC',
      NODE_OPTIONS: '', NODE_DISABLE_COMPILE_CACHE: '1', PI1_REGISTRY_POLICY_TEST: 'fresh-synthetic-registry-policy-v1' },
  });
  for (const [stream, isError] of [[child.stdout, false], [child.stderr, true]]) {
    stream.setEncoding('utf8');
    stream.on('data', text => {
      if (Buffer.byteLength(isError ? stderr : stdout) + Buffer.byteLength(text) > 65536) { overflow = true; kill('SIGKILL'); return; }
      if (isError) { stderr += text; process.stderr.write(text); } else { stdout += text; process.stdout.write(text); }
    });
  }
  timer = setTimeout(() => { timedOut = true; kill('SIGTERM'); hardStop = setTimeout(() => kill('SIGKILL'), 1000); }, 30000);
  const ended = await new Promise((resolve, reject) => {
    child.once('error', reject); child.once('close', (code, signal) => resolve({ code, signal }));
  });
  clearTimeout(timer); clearTimeout(hardStop);
  assert(!timedOut && !overflow && ended.signal === null && Number.isInteger(ended.code), 'REGISTRY_POLICY_EXIT_UNKNOWN');
  let alive = true;
  try { process.kill(-child.pid, 0); } catch (e) { if (e.code === 'ESRCH') alive = false; else throw e; }
  assert(!alive, 'REGISTRY_POLICY_PROCESS_GROUP_REMAINS');
  const current = fs.lstatSync(dir), owned = fs.lstatSync(markerPath);
  assert(current.isDirectory() && current.dev === original.dev && current.ino === original.ino && (current.mode & 0o777) === 0o700);
  assert(owned.isFile() && (owned.mode & 0o777) === 0o600);
  assert.equal(fs.readFileSync(markerPath, 'utf8'), marker, 'REGISTRY_POLICY_MARKER_CHANGED');
  assert.deepEqual(fs.readdirSync(dir), [markerName], 'REGISTRY_POLICY_ARTIFACTS_REMAIN');
  fs.rmSync(dir, { recursive: true }); cleaned = true;
  assert.equal(ended.code, 0, 'REGISTRY_POLICY_TESTS_FAILED');
  const count = (name, expected) => {
    const matches = [...stdout.matchAll(new RegExp('^# ' + name + ' ([0-9]+)$', 'gm'))];
    assert.equal(matches.length, 1, 'REGISTRY_POLICY_TAP_SUMMARY_MISSING'); assert.equal(Number(matches[0][1]), expected);
  };
  for (const [name, expected] of Object.entries({ tests: 16, suites: 0, pass: 16, fail: 0, cancelled: 0, skipped: 0, todo: 0 })) count(name, expected);
  assert.deepEqual([...stdout.matchAll(/^# Subtest: (RP[0-9]{2}) /gm)].map(m => m[1]),
    Array.from({ length: 16 }, (_, i) => 'RP' + String(i + 1).padStart(2, '0')), 'REGISTRY_POLICY_DISCOVERY_MISMATCH');
  const facts = prefix => {
    const matches = [...stdout.matchAll(new RegExp('^# ' + prefix + ' (\\{.*\\})$', 'gm'))];
    assert.equal(matches.length, 1, 'REGISTRY_POLICY_FACTS_MISSING'); return JSON.parse(matches[0][1]);
  };
  const meta = facts('REGISTRY_POLICY_LOCAL_META'), clean = facts('REGISTRY_POLICY_LOCAL_CLEAN');
  for (const fact of [meta, clean]) {
    assert.equal(fact.profile, 'supabase-auth-registry-read.v1-local-candidate'); assert.equal(fact.authority, 'project_registry');
    assert.equal(fact.dependency, 'jose@6.2.17'); assert.equal(fact.local_synthetic_signatures, true);
    for (const flag of ['auth_started', 'do_runtime_started', 'postgrest_started', 'http_tested', 'cloud_access',
      'registration_checked', 'authorization_granted', 'handoff_implemented', 'management_implemented',
      'production_profile_wired', 'hosted_admission', 'independent_currentness_established']) {
      assert.equal(fact[flag], false, 'REGISTRY_POLICY_SCOPE_FLAG');
    }
  }
  assert.equal(clean.network_attempts, 0); assert.equal(stderr, ''); exitCode = 0;
} catch (error) {
  failureTag = error.code === 'ERR_ASSERTION' ? error.message.split('\n')[0] : 'REGISTRY_POLICY_RUNNER_FAILED';
  if (child?.pid) try { kill('SIGKILL'); } catch {}
  // Retain only this owned directory when settlement/cleanup is unknown; no scan, automatic retry or other-state cleanup.
} finally {
  clearTimeout(timer); clearTimeout(hardStop);
  console.log(JSON.stringify({ status: 'REGISTRY_POLICY_LOCAL_VERIFICATION_EXIT', exit_code: exitCode,
    cryptographic_candidate_verified: exitCode === 0, handoff_implemented: false, hosted_admission: false,
    cleanup_confirmed: cleaned, timed_out: timedOut, output_overflow: overflow, ...(failureTag ? { failure_tag: failureTag } : {}) }));
  process.exitCode = exitCode;
}
