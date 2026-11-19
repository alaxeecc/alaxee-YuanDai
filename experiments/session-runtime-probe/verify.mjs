/** Bounded NEW-suite runner. Sanitized child; no old suites, URLs, ambient PG or Python. */
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { buildWorker } from './build.mjs';
const root = path.dirname(fileURLToPath(import.meta.url));
const sha = b => crypto.createHash('sha256').update(b).digest('hex');
const inputs = [ 'package.json','package-lock.json','worker.config.json','build.mjs','verify.mjs',
  'src/crypto.mjs','src/protocol.mjs','src/database.mjs','src/worker.mjs','src/node-stream.cjs',
  'sql/000_preflight.sql','sql/001_install.sql','sql/090_disable_runtime.sql','sql/091_drop_exact.sql',
  'test/cluster.mjs','test/run.mjs','test/handle-once.mjs','verification/runtime-tls-blocker.json','verification/dependency-audit.json' ];
function fingerprints() { return Object.fromEntries(inputs.map(p => [p,sha(fs.readFileSync(path.join(root,p)))])); }
const before = fingerprints();
const reportPath = path.join(root,'verification/local-validation.json');
let home, identity, marker, result, build, versions;
function removeHomeIfProven(run) {
  const stat = fs.lstatSync(home);
  if (stat.ino !== identity.ino || stat.dev !== identity.dev || fs.readFileSync(path.join(home,'.owned'),'utf8') !== marker) throw new Error('PROBE_TEST_TEMP_IDENTITY');
  if (!result?.error && result?.signal === null && run.local_clusters_stopped === true &&
    run.local_workers_disposed === true && run.local_node_processes_disposed === true) {
    fs.rmSync(home,{ recursive: true }); return true;
  }
  // Timeout/unknown cleanup: never delete a potentially live PG/workerd tree.
  return false;
}
const cloudStatus = Object.freeze({ deployed: false, schema_writes: false, secrets_written: false, protected_calls: 0,
  cloudflare_channel: 'not_available', free_entitlements_verified: false, actual_target_tls_verified: false,
  shared_transaction_pool_verified: false, target_cpu_verified: false });
try {
  const expectedVersions = { pg:'8.23.1',esbuild:'0.28.2',miniflare:'4.20260730.0',workerd:'1.20260730.1',
    undici:'7.30.1',sharp:'0.35.5','@embedded-postgres/linux-x64':'17.11.0-beta.19' };
  versions = Object.fromEntries(Object.keys(expectedVersions).map(name =>
    [name,JSON.parse(fs.readFileSync(path.join(root,'node_modules',name,'package.json'),'utf8')).version]));
  if (JSON.stringify(versions) !== JSON.stringify(expectedVersions)) throw new Error('PROBE_DEPENDENCY_VERSION_DRIFT');
  const audit = JSON.parse(fs.readFileSync(path.join(root,'verification/dependency-audit.json'),'utf8'));
  if (audit.package_lock_sha256 !== before['package-lock.json'] || audit.exit_code !== 0 || audit.vulnerabilities.total !== 0)
    throw new Error('PROBE_DEPENDENCY_AUDIT_GATE');
  build = await buildWorker();
  const local = path.join(root,'.local'); fs.mkdirSync(local,{ recursive: true, mode: 0o700 });
  home = fs.mkdtempSync(path.join(local,'verify-home-')); fs.chmodSync(home,0o700);
  identity = fs.lstatSync(home); marker = crypto.randomBytes(24).toString('hex');
  fs.writeFileSync(path.join(home,'.owned'),marker,{ mode: 0o600, flag: 'wx' });
  result = spawnSync(process.execPath,[path.join(root,'test/run.mjs')],{
    cwd: root, encoding: 'utf8', timeout: 170000, maxBuffer: 4*1024*1024,
    env: { PATH: '/usr/local/bin:/usr/bin:/bin', HOME: home, TMPDIR: '/tmp',
      LANG: 'C.UTF-8', LC_ALL: 'C.UTF-8', TZ: 'UTC', NODE_DISABLE_COMPILE_CACHE: '1', NODE_OPTIONS: '' },
  });
  let run;
  try { run = JSON.parse(result.stdout); } catch { throw new Error('PROBE_TEST_CHILD_OUTPUT'); }
  const cleanup = removeHomeIfProven(run);
  if (JSON.stringify(before) !== JSON.stringify(fingerprints())) throw new Error('PROBE_TEST_INPUT_CHANGED');
  if (run.mode !== '--all') throw new Error('PROBE_TEST_INCOMPLETE_MODE');
  const passed = run.results.filter(r => r.status === 'passed').length;
  const failed = run.results.filter(r => r.status === 'failed').length;
  const acceptance = result.status === 0 && failed === 0 && !run.failure && run.not_run.length === 0 && cleanup;
  const cause = run.failure?.diagnostics?.failure;
  const tlsBlock = cause?.driver_code === 'ERR_OPTION_NOT_IMPLEMENTED' && cause?.stage === 'connect' &&
    cause?.identity_checks === 0 && cause?.tls_options_mentioned?.includes('checkServerIdentity') &&
    run.results.some(r => r.id === 'W07' && r.status === 'failed');
  const summary = { format: 'pi1-synthetic-session-runtime-local/v1',
    status: acceptance ? 'LOCAL_PASS_CLOUD_NOT_RUN' : tlsBlock ? 'LOCAL_BLOCKED_WORKER_TLS_CLOUD_NOT_RUN' : 'LOCAL_FAILED_CLOUD_NOT_RUN',
    acceptance_passed: acceptance, deployment_allowed_by_this_report: false,
    environment: { node: process.version, platform: process.platform, arch: process.arch,
      postgres: '17.11', installed_reviewed_versions: versions },
    inputs_sha256: before, build, passed, failed, not_run_count: run.not_run.length, ...run,
    local_runner_temp_removed: cleanup, cloud_status: cloudStatus,
    limitations: [ 'Fresh local PostgreSQL, not the hosted target or shared transaction pool.',
      'Each local workerd request uses a separately disposed instance; TLS failure stops the recipe before fixtures.',
      'Local workerd is not a deployed Worker; local elapsed time is not Free 10ms CPU evidence.',
      'Losses are deliberate injections, not natural infrastructure failures or provider/Auth calls.',
      'No real Auth, PKCE, JWT/JWKS, users, business authorization, memory or recovery.' ],
  };
  fs.mkdirSync(path.dirname(reportPath),{ recursive: true });
  fs.writeFileSync(reportPath,JSON.stringify(summary,null,2)+'\n');
  console.log(JSON.stringify({ status: summary.status, passed, failed, not_run: run.not_run.length,
    error: run.failure, local_cleanup_confirmed: cleanup, protected_target_calls: 0, report: 'verification/local-validation.json' }));
  if (!acceptance) process.exitCode = 1; // A known blocker NEVER becomes a passing/skipped test.
} catch (error) {
  const code = /^(?:PROBE|TEST)_[A-Z0-9_]+$/.test(error.message) ? error.message : 'PROBE_VERIFICATION_FAILED';
  fs.mkdirSync(path.dirname(reportPath),{ recursive: true });
  fs.writeFileSync(reportPath,JSON.stringify({ format: 'pi1-synthetic-session-runtime-local/v1', status: 'RUNNER_FAILED_CLOUD_NOT_RUN',
    acceptance_passed: false, deployment_allowed_by_this_report: false, code, inputs_sha256: before,
    build: build ?? null, local_cleanup_confirmed: false, cloud_status: cloudStatus,
    currentness_proven: false, authorization_granted: false, service_allowed: false },null,2)+'\n');
  console.error(code); process.exitCode = 1;
}
