/** Dedicated local SQL test launcher. No install, cloud target, data input or report rewriting. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { randomBytes } from 'node:crypto';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

// Fixed allowlist only; never a caller-supplied path. Default keeps the original D01-D20 behavior.
const allowed = ['sql.test.mjs', 'rpc-http-sql.test.mjs', 'write-rpc-sql.test.mjs', 'review-rpc-sql.test.mjs', 'recall-rpc-sql.test.mjs', 'tension-rpc-sql.test.mjs', 'moment-rpc-sql.test.mjs', 'meaning-rpc-sql.test.mjs', 'timely-rpc-sql.test.mjs', 'correction-rpc-sql.test.mjs', 'keep-sql.test.mjs', 'tone-rpc-sql.test.mjs', 'banter-rpc-sql.test.mjs', 'prefer-rpc-sql.test.mjs', 'dislike-rpc-sql.test.mjs', 'feedback-rpc-sql.test.mjs', 'hush-rpc-sql.test.mjs', 'guess-rpc-sql.test.mjs'];
assert(process.argv.length <= 3 && (process.argv.length === 2 || allowed.includes(process.argv[2])), 'USAGE_ERROR');
const testFile = process.argv[2] ?? allowed[0];
const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'memory-rpc-'));
fs.chmodSync(dir, 0o700);
const stat = fs.lstatSync(dir), marker = randomBytes(24).toString('hex');
const markerPath = path.join(dir, 'owned-by-sql-runner');
fs.writeFileSync(markerPath, marker, { mode: 0o600, flag: 'wx' });
let child, timer, hardStop, timedOut = false;
let exitCode = 1, cleaned = false;
function kill(signal) { try { process.kill(-child.pid, signal); } catch (e) { if (e.code !== 'ESRCH') throw e; } }
try {
  child = spawn(process.execPath, ['--test', '--test-reporter=tap', '--test-timeout=60000', fileURLToPath(new URL('./' + testFile, import.meta.url))], {
    cwd: fileURLToPath(new URL('.', import.meta.url)), detached: true, stdio: ['ignore', 'inherit', 'inherit'],
    env: { PATH: '/usr/local/bin:/usr/bin:/bin', HOME: dir, TMPDIR: dir, LANG: 'C', LC_ALL: 'C', TZ: 'UTC',
      NODE_OPTIONS: '', NODE_DISABLE_COMPILE_CACHE: '1', PI1_MEMORY_RPC_SQL_TEST: 'fresh-local-only' },
  });
  timer = setTimeout(() => { timedOut = true; kill('SIGTERM'); hardStop = setTimeout(() => kill('SIGKILL'), 1000); }, 90000);
  const ended = await new Promise((resolve, reject) => { child.once('error', reject); child.once('exit', (code, signal) => resolve({ code, signal })); });
  clearTimeout(timer); clearTimeout(hardStop);
  assert(!timedOut && ended.signal === null && Number.isInteger(ended.code), 'SQL_TEST_PROCESS_DID_NOT_FINISH_NORMALLY');
  exitCode = ended.code;
  let alive = true;
  try { process.kill(-child.pid, 0); } catch (e) { if (e.code === 'ESRCH') alive = false; else throw e; }
  assert(!alive, 'SQL_TEST_PROCESS_GROUP_STILL_PRESENT');
  const current = fs.lstatSync(dir);
  assert(current.isDirectory() && current.dev === stat.dev && current.ino === stat.ino);
  assert.equal(fs.readFileSync(markerPath, 'utf8'), marker);
  assert.deepEqual(fs.readdirSync(dir), ['owned-by-sql-runner'], 'SQL_TEST_CHILD_LEFT_TEMPORARY_FILES');
  fs.rmSync(dir, { recursive: true }); cleaned = true;
} catch {
  if (child?.pid) { try { kill('SIGKILL'); } catch {} }
  exitCode = 1; // Unknown cleanup retains the private directory; never delete an uncertain running target.
} finally {
  clearTimeout(timer); clearTimeout(hardStop);
  console.log(JSON.stringify({ status: 'RPC_SQL_LOCAL_VERIFICATION_EXIT', test_file: testFile, exit_code: exitCode, cleanup_confirmed: cleaned, timed_out: timedOut }));
  process.exitCode = exitCode;
}
