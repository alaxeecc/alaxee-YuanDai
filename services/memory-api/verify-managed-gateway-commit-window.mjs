/** Owned one-shot NEGATIVE witness. Exit 2 = reproduced blocker, NOT passing native/hosted admission. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { randomBytes } from 'node:crypto';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

assert.equal(process.argv.length, 2, 'NATIVE_WINDOW_NO_ARGUMENTS');
const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'memory-mgw-window-')); fs.chmodSync(dir, 0o700);
const identity = fs.lstatSync(dir), marker = randomBytes(24).toString('hex'), markerPath = path.join(dir, 'owned-by-window-runner');
fs.writeFileSync(markerPath, marker, { mode:0o600, flag:'wx' });
let child, timer, hardStop, timedOut = false, cleaned = false, exitCode = 1;
function kill(signal) { try { process.kill(-child.pid, signal); } catch (e) { if (e.code !== 'ESRCH') throw e; } }
try {
  child = spawn(process.execPath, [fileURLToPath(new URL('./managed-gateway-commit-window.mjs', import.meta.url))], {
    cwd:fileURLToPath(new URL('.', import.meta.url)), detached:true, stdio:['ignore','inherit','inherit'],
    env:{ PATH:'/usr/local/bin:/usr/bin:/bin', HOME:dir, TMPDIR:dir, LANG:'C', LC_ALL:'C', TZ:'UTC',
      NODE_OPTIONS:'', NODE_DISABLE_COMPILE_CACHE:'1', PI1_MEMORY_RPC_SQL_TEST:'fresh-local-only',
      PI1_MGW_COMMIT_WINDOW_PROBE:'fresh-local-negative-witness-v1' },
  });
  timer = setTimeout(() => { timedOut = true; kill('SIGTERM'); hardStop = setTimeout(() => kill('SIGKILL'), 1000); }, 90000);
  const ended = await new Promise((resolve, reject) => { child.once('error', reject); child.once('exit', (code, signal) => resolve({ code,signal })); });
  clearTimeout(timer); clearTimeout(hardStop);
  assert(!timedOut && ended.signal === null && Number.isInteger(ended.code), 'NATIVE_WINDOW_EXIT_UNKNOWN');
  let alive = true;
  try { process.kill(-child.pid, 0); } catch (e) { if (e.code === 'ESRCH') alive = false; else throw e; }
  assert(!alive, 'NATIVE_WINDOW_PROCESS_GROUP_REMAINS');
  const current = fs.lstatSync(dir);
  assert(current.isDirectory() && current.dev === identity.dev && current.ino === identity.ino);
  assert.equal(fs.readFileSync(markerPath, 'utf8'), marker);
  assert.deepEqual(fs.readdirSync(dir), ['owned-by-window-runner']);
  fs.rmSync(dir, { recursive:true }); cleaned = true;
  assert.equal(ended.code, 2, 'NATIVE_WINDOW_WITNESS_NOT_REPRODUCED');
  exitCode = 2;
} catch {
  if (child?.pid) { try { kill('SIGKILL'); } catch {} }
  // Unknown state keeps only this owned directory; no broad cleanup, external target, retry or cloud action.
  exitCode = 1;
} finally {
  clearTimeout(timer); clearTimeout(hardStop);
  console.log(JSON.stringify({ status:'NATIVE_POSTCHECK_COMMIT_WINDOW_EXIT', exit_code:exitCode,
    counterexample_reproduced:exitCode === 2, admission_accepted:false, cleanup_confirmed:cleaned, timed_out:timedOut }));
  process.exitCode = exitCode;
}
