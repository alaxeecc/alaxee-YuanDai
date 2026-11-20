/** CI-only, one-attempt launcher. Installs nothing, accepts no DB target, preserves uncertain cleanup. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { fileURLToPath } from 'node:url';

assert.equal(process.env.GITHUB_ACTIONS, 'true', 'POSTGREST_APPROVED_CI_ONLY');
assert.equal(process.env.GITHUB_REPOSITORY, 'alaxeecc/Alaxee-Personal-Intelligence');
assert.equal(process.env.GITHUB_REF, 'refs/heads/arena/ea1d33df-alaxee-personal-intelligence');
assert.equal(process.env.GITHUB_EVENT_NAME, 'push');
assert.equal(process.env.GITHUB_RUN_ATTEMPT, '1', 'POSTGREST_RERUN_NOT_AUTHORIZED');
assert.equal(process.env.PI1_POSTGREST_ONCE, 'pi1-postgrest-synthetic-01');
assert.equal(process.argv.length, 3);
const binary = path.resolve(process.argv[2]);
assert.equal(binary, path.join(process.env.RUNNER_TEMP, 'pi1-postgrest-once', 'postgrest'));
const bs = fs.lstatSync(binary); assert(bs.isFile() && bs.uid === process.getuid() && (bs.mode & 0o777) === 0o700);
fs.accessSync('/usr/bin/openssl', fs.constants.X_OK);
const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'mpg-ci-')); fs.chmodSync(dir, 0o700);
const stat = fs.lstatSync(dir), marker = randomBytes(24).toString('hex'), markerPath = path.join(dir, 'owned-by-postgrest-runner');
fs.writeFileSync(markerPath, marker, { mode: 0o600, flag: 'wx' });
let child, timer, hardStop, timedOut = false, cleaned = false, exitCode = 1, outputTail = '', metadata = null;
const tap = {};
function line(text) {
  const count = /^# (tests|pass|fail|cancelled|skipped|todo) (\d+)$/.exec(text);
  if (count) tap[count[1]] = Number(count[2]);
  const meta = /^# POSTGREST_SYNTHETIC_META (.+)$/.exec(text);
  if (meta) {
    const parsed = JSON.parse(meta[1]);
    const fields = ['postgrest', 'binary_sha256', 'engine', 'version', 'tcp', 'fsync', 'sync', 'db_pool', 'db_tx_end',
      'db_config', 'anonymous_role', 'jwt_algorithm', 'readiness_probes', 'transport', 'cloud_database'];
    metadata = Object.fromEntries(fields.filter(k => Object.hasOwn(parsed, k)).map(k => [k, parsed[k]]));
  }
}
function kill(signal) { try { process.kill(-child.pid, signal); } catch (e) { if (e.code !== 'ESRCH') throw e; } }
try {
  child = spawn(process.execPath, ['--test', '--test-reporter=tap', '--test-timeout=120000', fileURLToPath(new URL('./postgrest.test.mjs', import.meta.url))], {
    cwd: fileURLToPath(new URL('.', import.meta.url)), detached: true, stdio: ['ignore', 'pipe', 'inherit'],
    env: { PATH: path.dirname(process.execPath) + ':/usr/bin:/bin', HOME: dir, TMPDIR: dir, LANG: 'C', LC_ALL: 'C', TZ: 'UTC',
      NODE_OPTIONS: '', NODE_DISABLE_COMPILE_CACHE: '1', PI1_MEMORY_POSTGREST_TEST: 'fresh-ci-once', PI1_SYNTHETIC_POSTGREST_BINARY: binary },
  });
  child.stdout.on('data', chunk => {
    process.stdout.write(chunk); outputTail += chunk.toString('utf8');
    let p; while ((p = outputTail.indexOf('\n')) !== -1) { const text = outputTail.slice(0, p); outputTail = outputTail.slice(p + 1); line(text); }
    if (outputTail.length > 32768) outputTail = ''; // Never retain unbounded diagnostic output.
  });
  timer = setTimeout(() => { timedOut = true; kill('SIGTERM'); hardStop = setTimeout(() => kill('SIGKILL'), 1000); }, 150000);
  const ended = await new Promise((resolve, reject) => { child.once('error', reject); child.once('close', (code, signal) => resolve({ code, signal })); });
  clearTimeout(timer); clearTimeout(hardStop);
  assert(!timedOut && ended.signal === null && Number.isInteger(ended.code), 'POSTGREST_TEST_DID_NOT_FINISH_NORMALLY'); exitCode = ended.code;
  let alive = true; try { process.kill(-child.pid, 0); } catch (e) { if (e.code === 'ESRCH') alive = false; else throw e; }
  assert(!alive, 'POSTGREST_TEST_PROCESS_GROUP_STILL_PRESENT');
  const current = fs.lstatSync(dir); assert(current.isDirectory() && current.dev === stat.dev && current.ino === stat.ino);
  assert.equal(fs.readFileSync(markerPath, 'utf8'), marker);
  assert.deepEqual(fs.readdirSync(dir), ['owned-by-postgrest-runner'], 'POSTGREST_TEST_LEFT_TEMPORARY_FILES');
  fs.rmSync(dir, { recursive: true }); cleaned = true;
  if (exitCode === 0) {
    assert.deepEqual(tap, { tests: 12, pass: 12, fail: 0, cancelled: 0, skipped: 0, todo: 0 });
    assert.match(metadata?.postgrest ?? '', /^PostgREST 14\.18(?:\s|$)/i);
    assert.match(metadata?.binary_sha256 ?? '', /^[0-9a-f]{64}$/);
    assert.equal(metadata.db_tx_end, 'commit'); assert.equal(metadata.db_pool, 1);
  }
} catch {
  if (child?.pid) { try { kill('SIGKILL'); } catch {} }
  exitCode = 1; // No destructive cleanup when liveness/ownership/settlement is uncertain.
} finally {
  clearTimeout(timer); clearTimeout(hardStop);
  const report = { status: 'POSTGREST_SYNTHETIC_CI_EXIT', exit_code: exitCode, cleanup_confirmed: cleaned, timed_out: timedOut, tap, metadata };
  console.log(JSON.stringify(report));
  // Native check annotation: retrievable from api.github.com without log/archive redirect hosts,
  // extra write permissions, a project Secret, uploaded artifact, cache or request/credential bodies.
  const message = JSON.stringify(report).replaceAll('%', '%25').replaceAll('\r', '%0D').replaceAll('\n', '%0A');
  console.log('::notice title=POSTGREST_SYNTHETIC_RESULT::' + message);
  process.exitCode = exitCode;
}
