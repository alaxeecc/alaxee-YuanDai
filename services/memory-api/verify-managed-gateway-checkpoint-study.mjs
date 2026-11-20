/** Owned one-shot runner for separately approved checkpoint-semantics LOCAL STUDY; never admission. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { randomBytes } from 'node:crypto';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

assert.equal(process.argv.length, 2, 'CHECKPOINT_STUDY_NO_ARGUMENTS');
const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'memory-mgw-checkpoint-')); fs.chmodSync(dir, 0o700);
const identity = fs.lstatSync(dir), marker = randomBytes(24).toString('hex'), markerPath = path.join(dir, 'owned-by-checkpoint-runner');
fs.writeFileSync(markerPath, marker, { mode:0o600, flag:'wx' });
let child, timer, hardStop, timedOut = false, cleaned = false, exitCode = 1, stdout = '', overflow = false, failureTag;
function kill(signal) { try { process.kill(-child.pid, signal); } catch (e) { if (e.code !== 'ESRCH') throw e; } }
try {
  child = spawn(process.execPath, [fileURLToPath(new URL('./managed-gateway-checkpoint-study.mjs', import.meta.url))], {
    cwd:fileURLToPath(new URL('.', import.meta.url)), detached:true, stdio:['ignore','pipe','inherit'],
    env:{ PATH:'/usr/local/bin:/usr/bin:/bin', HOME:dir, TMPDIR:dir, LANG:'C', LC_ALL:'C', TZ:'UTC',
      NODE_OPTIONS:'', NODE_DISABLE_COMPILE_CACHE:'1', PI1_MEMORY_RPC_SQL_TEST:'fresh-local-only',
      PI1_MGW_CHECKPOINT_STUDY:'fresh-local-approved-checkpoint-study-v1' },
  });
  child.stdout.setEncoding('utf8');
  child.stdout.on('data', text => {
    if (Buffer.byteLength(stdout)+Buffer.byteLength(text) > 65536) { overflow = true; kill('SIGKILL'); return; }
    stdout += text; process.stdout.write(text);
  });
  timer = setTimeout(() => { timedOut = true; kill('SIGTERM'); hardStop = setTimeout(() => kill('SIGKILL'), 1000); }, 90000);
  const ended = await new Promise((resolve,reject) => { child.once('error',reject); child.once('close',(code,signal) => resolve({ code,signal })); });
  clearTimeout(timer); clearTimeout(hardStop);
  assert(!timedOut && !overflow && ended.signal === null && Number.isInteger(ended.code), 'CHECKPOINT_STUDY_EXIT_UNKNOWN');
  let alive = true;
  try { process.kill(-child.pid, 0); } catch (e) { if (e.code === 'ESRCH') alive = false; else throw e; }
  assert(!alive, 'CHECKPOINT_STUDY_PROCESS_GROUP_REMAINS');
  const current = fs.lstatSync(dir);
  assert(current.isDirectory() && current.dev === identity.dev && current.ino === identity.ino, 'CHECKPOINT_STUDY_DIRECTORY_CHANGED');
  assert.equal(fs.readFileSync(markerPath,'utf8'), marker, 'CHECKPOINT_STUDY_MARKER_CHANGED');
  assert.deepEqual(fs.readdirSync(dir), ['owned-by-checkpoint-runner'], 'CHECKPOINT_STUDY_ARTIFACTS_REMAIN');
  fs.rmSync(dir,{ recursive:true }); cleaned = true;
  assert.equal(ended.code, 0, 'CHECKPOINT_STUDY_EXPECTATIONS_NOT_OBSERVED');
  const lines = stdout.trim().split('\n'); assert.equal(lines.length, 1, 'CHECKPOINT_STUDY_RESULT_SHAPE');
  const result = JSON.parse(lines[0]);
  assert.equal(result.status, 'MGW_CHECKPOINT_LOCAL_STUDY_COMPLETED', 'CHECKPOINT_STUDY_INCOMPLETE');
  assert.equal(result.semantics, 'managed-native-final-check.v1-local-study');
  assert.deepEqual(result.observations.map(x => x.id), ['CP1','CP2','CP3','CP4','CP5','CP6']);
  for (const flag of ['operational_profile_added','strict_native_currentness_through_commit','claims_currentness_through_commit',
    'duration_bound_proven','hosted_admission','real_native_eligibility','auth_started','postgrest_started','http_tested','cloud_access']) {
    assert.equal(result[flag], false, 'CHECKPOINT_STUDY_SCOPE_FLAG');
  }
  assert.equal(result.network_denials, 0); exitCode = 0;
} catch (error) {
  failureTag = error.code === 'ERR_ASSERTION' ? error.message.split('\n')[0] : 'CHECKPOINT_STUDY_RUNNER_FAILED';
  if (child?.pid) { try { kill('SIGKILL'); } catch {} }
  // Unknown state retains only this runner's directory. No external targets, retries or broad cleanup.
} finally {
  clearTimeout(timer); clearTimeout(hardStop);
  console.log(JSON.stringify({ status:'MGW_CHECKPOINT_LOCAL_STUDY_EXIT', exit_code:exitCode, local_study_completed:exitCode === 0,
    admission_accepted:false, strict_candidate_repaired:false, cleanup_confirmed:cleaned, timed_out:timedOut, ...(failureTag ? { failure_tag:failureTag } : {}) }));
  process.exitCode = exitCode;
}
