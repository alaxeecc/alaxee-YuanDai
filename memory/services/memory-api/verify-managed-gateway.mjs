/** Dedicated owned local PG test only. No install, target argument, cloud access, Auth server or CI. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { randomBytes } from 'node:crypto';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'memory-mgw-')); fs.chmodSync(dir, 0o700);
const identity = fs.lstatSync(dir), marker = randomBytes(24).toString('hex'), markerPath = path.join(dir, 'owned-by-mgw-runner');
fs.writeFileSync(markerPath, marker, { mode: 0o600, flag: 'wx' });
let child, timer, hardStop, timedOut = false, cleaned = false, exitCode = 1;
function kill(signal) { try { process.kill(-child.pid, signal); } catch (e) { if (e.code !== 'ESRCH') throw e; } }
try {
  child = spawn(process.execPath, ['--test', '--test-reporter=tap', '--test-timeout=60000',
    fileURLToPath(new URL('./managed-gateway.test.mjs', import.meta.url))], {
    cwd: fileURLToPath(new URL('.', import.meta.url)), detached: true, stdio: ['ignore', 'inherit', 'inherit'],
    env: { PATH: '/usr/local/bin:/usr/bin:/bin', HOME: dir, TMPDIR: dir, LANG: 'C', LC_ALL: 'C', TZ: 'UTC',
      NODE_OPTIONS: '', NODE_DISABLE_COMPILE_CACHE: '1', PI1_MEMORY_RPC_SQL_TEST: 'fresh-local-only',
      PI1_MANAGED_GATEWAY_TEST: 'fresh-local-only-v1' },
  });
  timer = setTimeout(() => { timedOut = true; kill('SIGTERM'); hardStop = setTimeout(() => kill('SIGKILL'), 1000); }, 90000);
  const ended = await new Promise((resolve, reject) => { child.once('error', reject); child.once('exit', (code, signal) => resolve({ code, signal })); });
  clearTimeout(timer); clearTimeout(hardStop);
  assert(!timedOut && ended.signal === null && Number.isInteger(ended.code), 'MGW_TEST_PROCESS_DID_NOT_FINISH_NORMALLY');
  exitCode = ended.code;
  let alive = true;
  try { process.kill(-child.pid, 0); } catch (e) { if (e.code === 'ESRCH') alive = false; else throw e; }
  assert(!alive, 'MGW_TEST_PROCESS_GROUP_STILL_PRESENT');
  const current = fs.lstatSync(dir);
  assert(current.isDirectory() && current.dev === identity.dev && current.ino === identity.ino);
  assert.equal(fs.readFileSync(markerPath, 'utf8'), marker);
  assert.deepEqual(fs.readdirSync(dir), ['owned-by-mgw-runner'], 'MGW_TEST_CHILD_LEFT_TEMPORARY_FILES');
  fs.rmSync(dir, { recursive: true }); cleaned = true;
} catch {
  if (child?.pid) { try { kill('SIGKILL'); } catch {} }
  // Unknown process/cleanup state retains the owned directory; never sweep other tests or cloud resources.
  exitCode = 1;
} finally {
  clearTimeout(timer); clearTimeout(hardStop);
  console.log(JSON.stringify({ status: 'MANAGED_GATEWAY_LOCAL_VERIFICATION_EXIT', exit_code: exitCode,
    cleanup_confirmed: cleaned, timed_out: timedOut }));
  process.exitCode = exitCode;
}
