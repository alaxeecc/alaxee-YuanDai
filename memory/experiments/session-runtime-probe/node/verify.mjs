/** Approved LOCAL Node-entry variant. No build, install, target URL, env inheritance or deployment. */
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const sha = value => crypto.createHash('sha256').update(value).digest('hex');
const inputs = ['node/listener.mjs', 'node/test.mjs', 'node/verify.mjs', 'package.json', 'package-lock.json',
  'verification/dependency-audit.json', 'src/crypto.mjs', 'src/protocol.mjs', 'src/database.mjs', 'src/worker.mjs',
  'sql/000_preflight.sql', 'sql/001_install.sql', 'sql/090_disable_runtime.sql', 'sql/091_drop_exact.sql', 'test/cluster.mjs'];
const preserved = ['verification/local-validation.json', 'verification/native-tls-validation.json',
  'verification/native-tls-source-review.json', 'verification/runtime-tls-blocker.json', 'build.mjs', 'worker.config.json',
  'verify.mjs', 'test/run.mjs', 'test/handle-once.mjs', 'test/native-tls.mjs', 'test/native-tls-worker.mjs', 'verify-native-tls.mjs', 'src/node-stream.cjs'];
const fingerprints = paths => Object.fromEntries(paths.map(name => [name, sha(fs.readFileSync(path.join(root, name)))]));
const before = fingerprints(inputs), frozen = fingerprints(preserved);
const output = path.join(root, 'verification/node-entry-validation.json');
const cloud = { resources_created: false, deployed: false, secrets_written: false, target_sql_calls: 0,
  protected_calls: 0, original_worker_budget_used: 0, hosting_selected: false, free_entitlements_verified: false,
  target_tls_verified: false, shared_pool_verified: false, target_cpu_verified: false };
let home, identity, marker, cleanup = false, result;
try {
  if (!process.versions.node.startsWith('22.')) throw new Error('TEST_NODE_ENTRY_NODE22_REQUIRED');
  const reviewed = { pg: '8.23.1', '@embedded-postgres/linux-x64': '17.11.0-beta.19' };
  for (const [name, expected] of Object.entries(reviewed))
    if (JSON.parse(fs.readFileSync(path.join(root, 'node_modules', name, 'package.json'))).version !== expected) throw new Error('TEST_NODE_ENTRY_VERSION_DRIFT');
  const audit = JSON.parse(fs.readFileSync(path.join(root, 'verification/dependency-audit.json')));
  if (audit.package_lock_sha256 !== before['package-lock.json'] || audit.exit_code !== 0 || audit.vulnerabilities.total !== 0)
    throw new Error('TEST_NODE_ENTRY_LOCK_AUDIT_GATE');
  const driverFiles = [
    ['pg/lib/stream.js', '0bd4001775301604ddf7c94152e05f6f30a9354876717bdae2ab636d00eb12ba'],
    ['pg/lib/connection.js', 'f93e914bf408657f2301393489da561a5a464e9c30f4f51b681b18a21a5f1c84'],
    ['pg/lib/client.js', 'ad6aa93c26b0bf26db1f2ebe74216212790a04c41af5585c63760f9fa8322a32'],
    ['pg/lib/crypto/sasl.js', '99f1a2607fe2a29f1c4dd1aaf43dec0fc2b5de8755de72b39d3aa8c575bd6a71'],
  ].map(([name, expected]) => {
    const bytes = fs.readFileSync(path.join(root, 'node_modules', name));
    if (sha(bytes) !== expected) throw new Error('TEST_NODE_ENTRY_DRIVER_DRIFT');
    return { package_relative_path: name, bytes: bytes.length, sha256: expected };
  });
  const reused = [];
  for (const [name, count] of [['verification/local-validation.json', 19], ['verification/native-tls-validation.json', 9]]) {
    const report = JSON.parse(fs.readFileSync(path.join(root, name)));
    if (Object.keys(report.inputs_sha256).length !== count) throw new Error('TEST_NODE_ENTRY_OLD_INPUT_SET');
    for (const [input, digest] of Object.entries(report.inputs_sha256))
      if (sha(fs.readFileSync(path.join(root, input))) !== digest) throw new Error('TEST_NODE_ENTRY_FROZEN_EVIDENCE_STALE');
    reused.push({ report: name, sha256: frozen[name], bound_inputs: count, rerun: false, status: report.status });
  }
  const local = path.join(root, '.local'); fs.mkdirSync(local, { recursive: true, mode: 0o700 });
  home = fs.mkdtempSync(path.join(local, 'node-entry-home-')); fs.chmodSync(home, 0o700);
  identity = fs.lstatSync(home); marker = crypto.randomBytes(24).toString('hex');
  fs.writeFileSync(path.join(home, '.owned'), marker, { mode: 0o600, flag: 'wx' });
  result = spawnSync(process.execPath, [path.join(root, 'node/test.mjs')], {
    cwd: root, encoding: 'utf8', timeout: 120000, maxBuffer: 2 * 1024 * 1024,
    env: { PATH: '/usr/local/bin:/usr/bin:/bin', HOME: home, TMPDIR: '/tmp', LANG: 'C.UTF-8', LC_ALL: 'C.UTF-8',
      TZ: 'UTC', NODE_DISABLE_COMPILE_CACHE: '1', NODE_OPTIONS: '' },
  });
  let run;
  try { run = JSON.parse(result.stdout); } catch { throw new Error('TEST_NODE_ENTRY_CHILD_OUTPUT'); }
  const stat = fs.lstatSync(home);
  if (stat.ino !== identity.ino || stat.dev !== identity.dev || stat.uid !== process.getuid() ||
    fs.readFileSync(path.join(home, '.owned'), 'utf8') !== marker) throw new Error('TEST_NODE_ENTRY_TEMP_IDENTITY');
  if (!result.error && result.signal === null && run.local_cluster_stopped && run.local_servers_stopped &&
    run.local_handlers_drained && run.local_sockets_remaining === 0) { fs.rmSync(home, { recursive: true }); cleanup = true; }
  if (JSON.stringify(before) !== JSON.stringify(fingerprints(inputs)) || JSON.stringify(frozen) !== JSON.stringify(fingerprints(preserved)))
    throw new Error('TEST_NODE_ENTRY_INPUT_CHANGED');
  const passed = run.results.filter(r => r.status === 'passed').length, failed = run.results.filter(r => r.status === 'failed').length;
  const ok = result.status === 0 && !run.failure && passed === 14 && failed === 0 && run.not_run.length === 0 && cleanup &&
    run.target_calls === 0 && run.currentness_proven === false && run.authorization_granted === false && run.service_allowed === false;
  const report = { format: 'pi1-node-https-entry-local/v1',
    status: ok ? 'LOCAL_NODE_HTTPS_PASS_CLOUD_NOT_RUN' : 'LOCAL_NODE_HTTPS_FAILED_CLOUD_NOT_RUN',
    node_entry_passed: ok, acceptance_passed: false, deployment_allowed_by_this_report: false,
    approval_scope: 'approve_local_node: local entry adaptation and public free-hosting assessment only',
    environment: { node: process.version, postgres: '17.11', platform: process.platform, arch: process.arch, installed_reviewed_versions: reviewed },
    inputs_sha256: before, preserved_inputs_sha256: frozen, installed_driver_files: driverFiles,
    reused_evidence: reused, passed, failed, ...run, local_runner_temp_removed: cleanup, cloud_status: cloud,
    limitations: [
      'Actual loopback HTTPS and a fresh local PostgreSQL; neither a hosted Node function nor the original Worker recipe.',
      'The new entry accepts only direct Node TLS, exact trusted Host/raw path and raw bounded bodies; no forwarded-header or platform-proxy trust is established.',
      'One new PG Client per handler in the SAME Node process; fresh-process evidence remains the unchanged older Node report.',
      '19 authenticated connections observe genuine peer-certificate raw bytes and negotiated SCRAM-SHA-256-PLUS; no certificate/nonce/response bytes are reported.',
      '20 local recipe calls plus one separately counted bad-CA request; all malformed/unauthorized requests connect to PG zero times.',
      'Body truncation/disconnect is a local controlled input; response/ACK losses remain the original deliberate injections, not natural network-failure measurements.',
      'Secure Cookie attributes are checked over local HTTPS by a test client, not a browser acceptance or real Console session.',
      'HTTP closure and PG end events/backend absence prove only this owned fixture drains, not hosted instance termination or SQL cancellation on disconnect.',
      'Public hosting documentation does not prove an account, eligibility, budget, deployment trust boundary, supported exact patch version, target pool, CPU or successful execution.',
      'No new resources, installs, cloud SQL/Secrets/deployment, Auth, private memory, business authorization or recovery; original Worker budget remains 0/20.',
    ] };
  fs.writeFileSync(output, JSON.stringify(report, null, 2) + '\n');
  console.log(JSON.stringify({ status: report.status, passed, failed, not_run: run.not_run.length, failure: run.failure,
    cleanup_confirmed: cleanup, target_calls: 0, report: 'verification/node-entry-validation.json' }));
  if (!ok) process.exitCode = 1;
} catch (error) {
  const code = /^TEST_[A-Z0-9_]+$/.test(error.message) ? error.message : 'TEST_NODE_ENTRY_RUNNER_FAILED';
  fs.writeFileSync(output, JSON.stringify({ format: 'pi1-node-https-entry-local/v1', status: 'NODE_ENTRY_RUNNER_FAILED_CLOUD_NOT_RUN',
    node_entry_passed: false, acceptance_passed: false, deployment_allowed_by_this_report: false, code,
    inputs_sha256: before, preserved_inputs_sha256: frozen, local_runner_temp_removed: cleanup, cloud_status: cloud,
    currentness_proven: false, authorization_granted: false, service_allowed: false }, null, 2) + '\n');
  console.error(code); process.exitCode = 1;
}
