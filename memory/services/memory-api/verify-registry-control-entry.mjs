/** One-shot LOCAL entry/crypto verifier. No install, target lookup, listener, cloud, Access, DO, database or Hyperdrive. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createHash, randomBytes } from 'node:crypto';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

assert.equal(process.argv.length, 2, 'REGISTRY_CONTROL_RUNNER_NO_ARGUMENTS');
const sources = ['./registry-control-entry.mjs', './verify-registry-control-entry.mjs',
  '../../contracts/identity/cloudflare-access-local/verifier.mjs', '../../contracts/identity/cloudflare-access-local/control-entry.test.mjs'];
const hashes = () => sources.map(p => createHash('sha256').update(fs.readFileSync(new URL(p, import.meta.url))).digest('hex'));
const before = hashes(), dependency = JSON.parse(fs.readFileSync(new URL('../../contracts/identity/node_modules/jose/package.json', import.meta.url), 'utf8'));
assert.equal(dependency.name, 'jose'); assert.equal(dependency.version, '6.2.17', 'REGISTRY_CONTROL_DEPENDENCY_CHANGED');
const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'registry-control-entry-local-')); fs.chmodSync(dir, 0o700);
const original = fs.lstatSync(dir), marker = randomBytes(24).toString('hex'), markerName = 'owned-by-registry-control-entry-runner';
const markerPath = path.join(dir, markerName); fs.writeFileSync(markerPath, marker, { mode: 0o600, flag: 'wx' });
let child, timer, hardStop, timedOut = false, overflow = false, cleaned = false, exitCode = 1, stdout = '', stderr = '', failureTag;
function kill(signal) { try { process.kill(-child.pid, signal); } catch (e) { if (e.code !== 'ESRCH') throw e; } }
try {
  child = spawn(process.execPath, ['--test', '--test-concurrency=1', '--test-reporter=tap', '--test-timeout=20000',
    fileURLToPath(new URL('../../contracts/identity/cloudflare-access-local/control-entry.test.mjs', import.meta.url))], {
    cwd: fileURLToPath(new URL('../../contracts/identity/cloudflare-access-local/', import.meta.url)), detached: true, stdio: ['ignore', 'pipe', 'pipe'],
    env: { PATH: '/usr/local/bin:/usr/bin:/bin', HOME: dir, TMPDIR: dir, LANG: 'C', LC_ALL: 'C', TZ: 'UTC',
      NODE_OPTIONS: '', NODE_DISABLE_COMPILE_CACHE: '1', PI1_REGISTRY_CONTROL_ENTRY_TEST: 'fresh-synthetic-registry-control-entry-v1' },
  });
  for (const [stream, isError] of [[child.stdout, false], [child.stderr, true]]) {
    stream.setEncoding('utf8');
    stream.on('data', text => {
      if (Buffer.byteLength(isError ? stderr : stdout) + Buffer.byteLength(text) > 131072) { overflow = true; kill('SIGKILL'); return; }
      if (isError) { stderr += text; process.stderr.write(text); } else { stdout += text; process.stdout.write(text); }
    });
  }
  timer = setTimeout(() => { timedOut = true; kill('SIGTERM'); hardStop = setTimeout(() => kill('SIGKILL'), 1000); }, 30000);
  const ended = await new Promise((resolve, reject) => {
    child.once('error', reject); child.once('close', (code, signal) => resolve({ code, signal }));
  });
  clearTimeout(timer); clearTimeout(hardStop);
  assert(!timedOut && !overflow && ended.signal === null && Number.isInteger(ended.code), 'REGISTRY_CONTROL_EXIT_UNKNOWN');
  let alive = true;
  try { process.kill(-child.pid, 0); } catch (e) { if (e.code === 'ESRCH') alive = false; else throw e; }
  assert(!alive, 'REGISTRY_CONTROL_PROCESS_GROUP_REMAINS');
  assert.deepEqual(hashes(), before, 'REGISTRY_CONTROL_SOURCE_CHANGED_DURING_RUN');
  const current = fs.lstatSync(dir), owned = fs.lstatSync(markerPath);
  assert(current.isDirectory() && current.dev === original.dev && current.ino === original.ino && (current.mode & 0o777) === 0o700);
  assert(owned.isFile() && (owned.mode & 0o777) === 0o600 && fs.readFileSync(markerPath, 'utf8') === marker);
  assert.deepEqual(fs.readdirSync(dir), [markerName], 'REGISTRY_CONTROL_ARTIFACTS_REMAIN');
  fs.rmSync(dir, { recursive: true }); cleaned = true;
  assert.equal(ended.code, 0, 'REGISTRY_CONTROL_TESTS_FAILED');
  for (const [name, expected] of Object.entries({ tests: 20, suites: 0, pass: 20, fail: 0, cancelled: 0, skipped: 0, todo: 0 })) {
    const matches = [...stdout.matchAll(new RegExp('^# ' + name + ' ([0-9]+)$', 'gm'))];
    assert.equal(matches.length, 1, 'REGISTRY_CONTROL_TAP_SUMMARY_MISSING'); assert.equal(Number(matches[0][1]), expected);
  }
  assert.deepEqual([...stdout.matchAll(/^# Subtest: (RC[0-9]{2}) /gm)].map(m => m[1]),
    Array.from({ length: 20 }, (_, i) => 'RC' + String(i + 1).padStart(2, '0')), 'REGISTRY_CONTROL_DISCOVERY_MISMATCH');
  const facts = prefix => {
    const matches = [...stdout.matchAll(new RegExp('^# ' + prefix + ' (\\{.*\\})$', 'gm'))];
    assert.equal(matches.length, 1, 'REGISTRY_CONTROL_FACTS_MISSING'); return JSON.parse(matches[0][1]);
  };
  const meta = facts('REGISTRY_CONTROL_LOCAL_META'), clean = facts('REGISTRY_CONTROL_LOCAL_CLEAN');
  for (const f of [meta, clean]) {
    assert.equal(f.profile, 'cloudflare-access-registry-control.v1-local-candidate'); assert.equal(f.dependency, 'jose@6.2.17');
    for (const k of ['local_synthetic_signatures', 'request_response_only', 'private_capabilities_mocked']) assert.equal(f[k], true);
    for (const k of ['auth_started', 'http_listener_started', 'do_runtime_started', 'database_started', 'hyperdrive_started', 'cloud_access',
      'production_control_authenticated', 'registry_stop_confirmed', 'authorization_granted', 'credentials_published',
      'hosted_admission', 'independent_currentness_established']) assert.equal(f[k], false, 'REGISTRY_CONTROL_SCOPE_FLAG');
  }
  assert.equal(clean.network_attempts, 0); assert.equal(clean.full_identity_reads, 0);
  assert(Number.isSafeInteger(clean.mock_private_calls) && clean.mock_private_calls > 0);
  assert.equal(stderr, ''); exitCode = 0;
} catch (error) {
  failureTag = error.code === 'ERR_ASSERTION' ? error.message.split('\n')[0] : 'REGISTRY_CONTROL_RUNNER_FAILED';
  if (child?.pid) try { kill('SIGKILL'); } catch {}
  // Keep only this owned directory when cleanup is unknown; no scan/retry/other-state cleanup.
} finally {
  clearTimeout(timer); clearTimeout(hardStop);
  console.log(JSON.stringify({ status: 'REGISTRY_CONTROL_LOCAL_VERIFICATION_EXIT', exit_code: exitCode,
    local_entry_candidate_verified: exitCode === 0, private_capabilities_mocked: true, production_control_authenticated: false,
    hosted_admission: false, cleanup_confirmed: cleaned, timed_out: timedOut, output_overflow: overflow,
    ...(failureTag ? { failure_tag: failureTag } : {}) }));
  process.exitCode = exitCode;
}
