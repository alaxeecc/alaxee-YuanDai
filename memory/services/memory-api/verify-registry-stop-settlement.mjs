/** ONE-SHOT owned LOCAL private observation-history verifier. Zero arguments, supplied target, install, real identity, cloud, CI or release. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { randomBytes } from 'node:crypto';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

assert.equal(process.argv.length, 2, 'REGISTRY_STOP_SETTLEMENT_NO_ARGUMENTS');
const parent = fs.mkdtempSync(path.join(os.tmpdir(), 'memory-rgs-')); fs.chmodSync(parent, 0o700);
const identity = fs.lstatSync(parent), marker = randomBytes(24).toString('hex');
const markerPath = path.join(parent, 'owned-runner'); fs.writeFileSync(markerPath, marker, { mode: 0o600, flag: 'wx' });
const root = fs.mkdtempSync(path.join(parent, 'registry-stop-settlement-state-')); fs.chmodSync(root, 0o700);
const rootIdentity = fs.lstatSync(root), stateMarker = path.join(root, 'owned-state'); fs.writeFileSync(stateMarker, marker, { mode: 0o600, flag: 'wx' });
let child, timer, hardStop, testExit = null, timedOut = false, overflow = false, cleaned = false, exitCode = 1;
let stdout = '', stderr = '', failureTag;
function kill(signal) { try { process.kill(-child.pid, signal); } catch (error) { if (error.code !== 'ESRCH') throw error; } }
try {
  child = spawn(process.execPath, ['--test', '--test-concurrency=1', '--test-reporter=tap', '--test-timeout=120000',
    fileURLToPath(new URL('./registry-stop-settlement.test.mjs', import.meta.url))], {
    cwd: fileURLToPath(new URL('.', import.meta.url)), detached: true, stdio: ['ignore', 'pipe', 'pipe'],
    env: { PATH: '/usr/local/bin:/usr/bin:/bin', HOME: parent, TMPDIR: parent, LANG: 'C', LC_ALL: 'C', TZ: 'UTC',
      NODE_OPTIONS: '', NODE_DISABLE_COMPILE_CACHE: '1', PI1_REGISTRY_STOP_SETTLEMENT_TEST: 'fresh-local-stop-settlement-v1',
      REGISTRY_STOP_SETTLEMENT_ROOT: root },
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
  assert(!timedOut && !overflow && ended.signal === null && Number.isInteger(ended.code), 'REGISTRY_STOP_SETTLEMENT_TEST_EXIT_UNKNOWN');
  let alive = true;
  try { process.kill(-child.pid, 0); } catch (error) { if (error.code === 'ESRCH') alive = false; else throw error; }
  assert(!alive, 'REGISTRY_STOP_SETTLEMENT_PROCESS_GROUP_REMAINS');
  const current = fs.lstatSync(parent), mark = fs.lstatSync(markerPath), state = fs.lstatSync(root), stateMark = fs.lstatSync(stateMarker);
  assert(current.isDirectory() && current.dev === identity.dev && current.ino === identity.ino && current.uid === process.getuid() && (current.mode & 0o777) === 0o700);
  assert(state.isDirectory() && state.dev === rootIdentity.dev && state.ino === rootIdentity.ino && state.uid === process.getuid() && (state.mode & 0o777) === 0o700);
  for (const s of [mark, stateMark]) assert(s.isFile() && s.uid === process.getuid() && (s.mode & 0o777) === 0o600);
  assert.equal(fs.readFileSync(markerPath, 'utf8'), marker); assert.equal(fs.readFileSync(stateMarker, 'utf8'), marker);
  assert.deepEqual(fs.readdirSync(parent).sort(), ['owned-runner', path.basename(root)].sort(), 'REGISTRY_STOP_SETTLEMENT_PG_ARTIFACTS_REMAIN');
  fs.rmSync(parent, { recursive: true }); cleaned = true;
  const count = name => {
    const matches = [...stdout.matchAll(new RegExp('^# ' + name + ' ([0-9]+)$', 'gm'))];
    assert.equal(matches.length, 1, 'REGISTRY_STOP_SETTLEMENT_TAP_SUMMARY_MISSING'); return Number(matches[0][1]);
  };
  assert.equal(count('tests'), 20); assert.equal(count('suites'), 0);
  for (const name of ['cancelled', 'skipped', 'todo']) assert.equal(count(name), 0);
  assert.equal(count('pass') + count('fail'), 20);
  assert.deepEqual([...stdout.matchAll(/^# Subtest: (RGS[0-9]{2}) /gm)].map(m => m[1]),
    Array.from({ length: 20 }, (_, i) => 'RGS' + String(i + 1).padStart(2, '0')), 'REGISTRY_STOP_SETTLEMENT_DISCOVERY_MISMATCH');
  const facts = prefix => {
    const matches = [...stdout.matchAll(new RegExp('^# ' + prefix + ' (\\{.*\\})$', 'gm'))];
    assert.equal(matches.length, 1, 'REGISTRY_STOP_SETTLEMENT_FACTS_MISSING'); return JSON.parse(matches[0][1]);
  };
  const meta = facts('REGISTRY_STOP_SETTLEMENT_LOCAL_META'), clean = facts('REGISTRY_STOP_SETTLEMENT_LOCAL_CLEAN');
  for (const item of [meta, clean]) {
    assert.equal(item.profile, 'supabase-auth-registry-read.v1-local-candidate'); assert.equal(item.authority, 'project_registry');
    assert.equal(item.miniflare, '4.20260730.0'); assert.equal(item.workerd, '1.20260730.1'); assert.equal(item.storage, 'actual local DO SQLite');
    assert.equal(item.local_settlement_history, true); assert.equal(item.actual_local_readonly_pg_bridge, true);
    for (const flag of ['real_auth', 'production_control_authentication', 'independent_currentness', 'production_entry_wired',
      'credentials_published', 'registry_stop_confirmed', 'hosted_admission', 'cloud_access', 'duration_bound_proven']) assert.equal(item[flag], false);
  }
  assert.equal(meta.engine, 'postgres (PostgreSQL) 17.11'); assert.equal(meta.version, '170011');
  assert.equal(meta.tcp, ''); assert.equal(meta.fsync, 'on'); assert.equal(meta.sync, 'on'); assert.equal(meta.install_enrolled_nothing, true);
  for (const name of ['network_denials', 'unexpected_outbound', 'open_runtimes', 'open_connections']) assert.equal(clean[name], 0);
  for (const name of ['dispatch_calls', 'sql_stop_calls', 'observed_stop_commits', 'observed_stop_rollbacks', 'synthetic_stop_ack_losses', 'observation_bridge_calls', 'observation_connections', 'observed_readonly_commits', 'synthetic_observation_commit_ack_losses', 'runtime_starts'])
    assert(Number.isInteger(clean[name]) && clean[name] > 0);
  assert.equal(stderr, ''); assert.equal(ended.code, 0, 'REGISTRY_STOP_SETTLEMENT_TESTS_FAILED'); assert.equal(count('pass'), 20); assert.equal(count('fail'), 0);
  exitCode = 0;
} catch (error) {
  failureTag = error.code === 'ERR_ASSERTION' ? error.message.split('\n')[0] : 'REGISTRY_STOP_SETTLEMENT_RUNNER_FAILED';
  if (child?.pid) try { kill('SIGKILL'); } catch {}
  // Unknown ownership/process settlement retains ONLY this run's owned directory. No broad sweep, replay or external-writer recovery.
} finally {
  clearTimeout(timer); clearTimeout(hardStop);
  console.log(JSON.stringify({ status: 'REGISTRY_STOP_SETTLEMENT_LOCAL_VERIFICATION_EXIT', exit_code: exitCode, test_exit_code: testExit,
    local_history_verified: exitCode === 0, registry_stop_confirmed: false, credentials_published: false, hosted_admission: false,
    cleanup_confirmed: cleaned, timed_out: timedOut, output_overflow: overflow, ...(failureTag ? { failure_tag: failureTag } : {}) }));
  process.exitCode = exitCode;
}
