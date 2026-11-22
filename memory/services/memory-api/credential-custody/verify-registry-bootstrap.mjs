/** Owned ONE-SHOT local bootstrap verifier. No arguments, target, account, secret lookup, install or cloud operation. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { randomBytes } from 'node:crypto';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

assert.equal(process.argv.length, 2, 'REGISTRY_BOOTSTRAP_NO_ARGUMENTS');
const parent = fs.mkdtempSync(path.join(os.tmpdir(), 'registry-bootstrap-local-')); fs.chmodSync(parent, 0o700);
const identity = fs.lstatSync(parent), marker = randomBytes(24).toString('hex');
const markerPath = path.join(parent, 'owned-runner'); fs.writeFileSync(markerPath, marker, { mode: 0o600, flag: 'wx' });
const root = fs.mkdtempSync(path.join(parent, 'registry-bootstrap-state-')); fs.chmodSync(root, 0o700);
fs.writeFileSync(path.join(root, 'owned-state'), marker, { mode: 0o600, flag: 'wx' });
let child, timer, hardStop, testExit = null, timedOut = false, overflow = false, cleaned = false, exitCode = 1;
let stdout = '', stderr = '', failureTag;
function kill(signal) { try { process.kill(-child.pid, signal); } catch (e) { if (e.code !== 'ESRCH') throw e; } }
try {
  child = spawn(process.execPath, ['--test', '--test-concurrency=1', '--test-reporter=tap', '--test-timeout=120000',
    fileURLToPath(new URL('./registry-bootstrap.test.mjs', import.meta.url))], {
    cwd: fileURLToPath(new URL('.', import.meta.url)), detached: true, stdio: ['ignore', 'pipe', 'pipe'],
    env: { PATH: '/usr/local/bin:/usr/bin:/bin', HOME: parent, TMPDIR: parent, LANG: 'C', LC_ALL: 'C', TZ: 'UTC',
      NODE_OPTIONS: '', NODE_DISABLE_COMPILE_CACHE: '1', PI1_REGISTRY_BOOTSTRAP_TEST: 'fresh-local-registry-bootstrap-v1',
      REGISTRY_BOOTSTRAP_TEST_ROOT: root },
  });
  for (const [stream, isError] of [[child.stdout, false], [child.stderr, true]]) {
    stream.setEncoding('utf8'); stream.on('data', text => {
      if (Buffer.byteLength(isError ? stderr : stdout) + Buffer.byteLength(text) > 65536) { overflow = true; kill('SIGKILL'); return; }
      if (isError) { stderr += text; process.stderr.write(text); } else { stdout += text; process.stdout.write(text); }
    });
  }
  timer = setTimeout(() => { timedOut = true; kill('SIGTERM'); hardStop = setTimeout(() => kill('SIGKILL'), 1000); }, 150000);
  const ended = await new Promise((resolve, reject) => {
    child.once('error', reject); child.once('close', (code, signal) => resolve({ code, signal }));
  });
  clearTimeout(timer); clearTimeout(hardStop); testExit = ended.code;
  assert(!timedOut && !overflow && ended.signal === null && Number.isInteger(ended.code), 'REGISTRY_BOOTSTRAP_TEST_EXIT_UNKNOWN');
  let alive = true;
  try { process.kill(-child.pid, 0); } catch (e) { if (e.code === 'ESRCH') alive = false; else throw e; }
  assert(!alive, 'REGISTRY_BOOTSTRAP_RUNTIME_PROCESS_GROUP_REMAINS');
  const current = fs.lstatSync(parent), mark = fs.lstatSync(markerPath), state = fs.lstatSync(root);
  assert(current.isDirectory() && current.dev === identity.dev && current.ino === identity.ino && (current.mode & 0o777) === 0o700);
  assert(mark.isFile() && (mark.mode & 0o777) === 0o600 && state.isDirectory() && (state.mode & 0o777) === 0o700);
  assert.equal(fs.readFileSync(markerPath, 'utf8'), marker);
  assert.equal(fs.readFileSync(path.join(root, 'owned-state'), 'utf8'), marker);
  fs.rmSync(parent, { recursive: true }); cleaned = true;
  assert.equal(ended.code, 0, 'REGISTRY_BOOTSTRAP_TESTS_FAILED');
  for (const [name, expected] of Object.entries({ tests: 15, suites: 0, pass: 15, fail: 0, cancelled: 0, skipped: 0, todo: 0 })) {
    const matches = [...stdout.matchAll(new RegExp('^# ' + name + ' ([0-9]+)$', 'gm'))];
    assert.equal(matches.length, 1, 'REGISTRY_BOOTSTRAP_TAP_SUMMARY_MISSING'); assert.equal(Number(matches[0][1]), expected);
  }
  assert.deepEqual([...stdout.matchAll(/^# Subtest: (RB[0-9]{2}) /gm)].map(m => m[1]),
    Array.from({ length: 15 }, (_, i) => 'RB' + String(i + 1).padStart(2, '0')), 'REGISTRY_BOOTSTRAP_DISCOVERY_MISMATCH');
  const facts = prefix => {
    const matches = [...stdout.matchAll(new RegExp('^# ' + prefix + ' (\\{.*\\})$', 'gm'))];
    assert.equal(matches.length, 1, 'REGISTRY_BOOTSTRAP_FACTS_MISSING'); return JSON.parse(matches[0][1]);
  };
  const meta = facts('REGISTRY_BOOTSTRAP_LOCAL_META'), clean = facts('REGISTRY_BOOTSTRAP_LOCAL_CLEAN');
  for (const item of [meta, clean]) {
    assert.equal(item.profile, 'supabase-auth-registry-read.v1-local-candidate'); assert.equal(item.authority, 'project_registry');
    assert.equal(item.miniflare, '4.20260730.0'); assert.equal(item.workerd, '1.20260730.1');
    assert.equal(item.storage, 'actual local DO SQLite'); assert.equal(item.local_journal_implemented, true);
    for (const flag of ['initial_host_seed', 'real_auth', 'registry_transaction', 'credentials_published', 'production_entry_wired',
      'control_authentication_established', 'independent_currentness_established', 'hosted_admission', 'cloud_access']) assert.equal(item[flag], false);
  }
  assert.equal(clean.network_denials, 0); assert.equal(clean.unexpected_outbound, 0); assert.equal(clean.open_runtimes, 0);
  assert(Number.isInteger(clean.synthetic_refresh_calls) && clean.synthetic_refresh_calls > 0);
  assert.equal(stderr, ''); exitCode = 0;
} catch (error) {
  failureTag = error.code === 'ERR_ASSERTION' ? error.message.split('\n')[0] : 'REGISTRY_BOOTSTRAP_RUNNER_FAILED';
  if (child?.pid) try { kill('SIGKILL'); } catch {}
  // Unknown ownership/process settlement retains ONLY this run's owned directory; no broad sweep or retry.
} finally {
  clearTimeout(timer); clearTimeout(hardStop);
  console.log(JSON.stringify({ status: 'REGISTRY_BOOTSTRAP_LOCAL_VERIFICATION_EXIT', exit_code: exitCode, test_exit_code: testExit,
    local_journal_verified: exitCode === 0, credentials_published: false, hosted_admission: false,
    cleanup_confirmed: cleaned, timed_out: timedOut, output_overflow: overflow, ...(failureTag ? { failure_tag: failureTag } : {}) }));
  process.exitCode = exitCode;
}
