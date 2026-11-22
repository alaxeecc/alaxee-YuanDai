/** Approved local boundary unit only. Does not invoke old runners, PG, a target URL or deployment tools. */
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { fileURLToPath, pathToFileURL } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const inputs = ['node/server.mjs', 'node/server-boundary-test.mjs', 'node/verify-server-boundary.mjs'];
const IDS = Array.from({ length: 11 }, (_, i) => `B${String(i + 1).padStart(2, '0')}`);
const reports = {
  'verification/local-validation.json': 'c802eb8114f15b93247ef44287b1c044e5744e03443c4ebf7fa0c3ccb92f64f1',
  'verification/native-tls-validation.json': '72eee832a04e0cc5dc70279aff191ef7e4f0a10688ba0417d1593e1f243efc0b',
  'verification/node-entry-validation.json': 'c9ee3e6e7450e86259c4934da31a41ed1ca81f91822a7d910b7f0ce32a57eee1',
  'verification/ingress-observer-validation.json': 'b9550fdce6660e6ac226e34f4da624fa85103d0634550529669acf5b244e160b',
};
const sha = bytes => crypto.createHash('sha256').update(bytes).digest('hex');
const hashes = names => Object.fromEntries(names.map(name => [name, sha(fs.readFileSync(path.join(root, name)))]));
const before = hashes(inputs), frozen = {}, reused = [], syntax = [], controls = [], driverFiles = [];
const executable = { node_sha256: sha(fs.readFileSync(process.execPath)), openssl_sha256: sha(fs.readFileSync('/usr/bin/openssl')) };
let run, result, home, identity, marker, runnerCode = null, cleanup = false, bindingCount = 0;
const env = { PATH: '/usr/local/bin:/usr/bin:/bin', LANG: 'C.UTF-8', LC_ALL: 'C.UTF-8', TZ: 'UTC',
  NODE_DISABLE_COMPILE_CACHE: '1', NODE_OPTIONS: '' };
const check = (ok, code) => { if (!ok) throw new Error(code); };
function ownedHome() {
  const stat = fs.lstatSync(home);
  return stat.isDirectory() && !stat.isSymbolicLink() && stat.ino === identity.ino && stat.dev === identity.dev &&
    stat.uid === process.getuid() && (stat.mode & 0o777) === 0o700 &&
    fs.readFileSync(path.join(home, '.owned'), 'utf8') === marker;
}
try {
  check(process.versions.node.startsWith('22.') && process.platform === 'linux' && process.getuid() !== 0, 'BOUNDARY_RUNNER_ENVIRONMENT');
  const serverSource = fs.readFileSync(path.join(root, inputs[0]), 'utf8');
  const imports = [...serverSource.matchAll(/^import[^;]+from '([^']+)';/gm)].map(match => match[1]);
  check(JSON.stringify(imports) === JSON.stringify(['node:https']) &&
    !/process\s*\.\s*env|\bfetch\s*\(|\.\s*(listen|connect|createConnection)\s*\(|console\s*\./.test(serverSource), 'BOUNDARY_FACTORY_SCOPE');
  for (const [name, expected] of Object.entries(reports)) {
    const bytes = fs.readFileSync(path.join(root, name));
    check(sha(bytes) === expected, 'BOUNDARY_FROZEN_REPORT_CHANGED'); frozen[name] = expected;
    const report = JSON.parse(bytes);
    let bindings = 0;
    for (const section of ['inputs_sha256', 'preserved_inputs_sha256']) {
      for (const [input, digest] of Object.entries(report[section] ?? {})) {
        check(!path.isAbsolute(input) && !input.split('/').includes('..') && /^[0-9a-f]{64}$/.test(digest), 'BOUNDARY_FROZEN_PATH');
        check(sha(fs.readFileSync(path.join(root, input))) === digest && (!frozen[input] || frozen[input] === digest), 'BOUNDARY_FROZEN_INPUT_CHANGED');
        frozen[input] = digest; bindings++; bindingCount++;
      }
    }
    reused.push({ report: name, sha256: expected, status: report.status, bound_entries: bindings, rerun: false });
  }
  check(bindingCount === 77, 'BOUNDARY_FROZEN_BINDING_SET');
  check(JSON.parse(fs.readFileSync(path.join(root, 'node_modules/pg/package.json'))).version === '8.23.1', 'BOUNDARY_TEST_DRIVER_VERSION');
  const driverReview = JSON.parse(fs.readFileSync(path.join(root, 'verification/node-entry-validation.json')));
  check(driverReview.installed_driver_files?.length === 4, 'BOUNDARY_TEST_DRIVER_SET');
  for (const file of driverReview.installed_driver_files) {
    check(/^pg\/lib\/(?:stream|connection|client|crypto\/sasl)\.js$/.test(file.package_relative_path), 'BOUNDARY_TEST_DRIVER_PATH');
    const bytes = fs.readFileSync(path.join(root, 'node_modules', file.package_relative_path));
    check(bytes.length === file.bytes && sha(bytes) === file.sha256, 'BOUNDARY_TEST_DRIVER_CHANGED');
    driverFiles.push(file);
  }
  for (const input of inputs) {
    const parsed = spawnSync(process.execPath, ['--check', path.join(root, input)], {
      cwd: root, env, encoding: 'utf8', timeout: 10000, maxBuffer: 65536,
    });
    const ok = !parsed.error && parsed.signal === null && parsed.status === 0 && parsed.stdout === '' && parsed.stderr === '';
    syntax.push({ path: input, passed: ok }); check(ok, 'BOUNDARY_SYNTAX');
  }
  const local = path.join(root, '.local'); fs.mkdirSync(local, { recursive: true, mode: 0o700 });
  const parent = fs.lstatSync(local);
  // The existing .local parent may be 0755; do not chmod it or touch other fixtures.
  // It must be owner-controlled/non-writable by others. Our NEW secret-bearing HOME is 0700.
  check(parent.isDirectory() && !parent.isSymbolicLink() && parent.uid === process.getuid() && (parent.mode & 0o022) === 0, 'BOUNDARY_FIXTURE_PARENT');
  home = fs.mkdtempSync(path.join(local, 'server-boundary-home-')); fs.chmodSync(home, 0o700);
  identity = fs.lstatSync(home); marker = crypto.randomBytes(24).toString('hex');
  fs.writeFileSync(path.join(home, '.owned'), marker, { encoding: 'utf8', mode: 0o600, flag: 'wx' });
  result = spawnSync(process.execPath, [path.join(root, inputs[1])], {
    cwd: root, env: { ...env, HOME: home }, encoding: 'utf8', timeout: 45000, maxBuffer: 512 * 1024,
  });
  try { run = JSON.parse(result.stdout); } catch { throw new Error('BOUNDARY_CHILD_OUTPUT'); }
  check(!result.error && result.signal === null && result.stderr === '', 'BOUNDARY_CHILD_EXECUTION');
  check(ownedHome(), 'BOUNDARY_HOME_IDENTITY');
  if (run.owned_servers_closed === true && run.owned_handlers_remaining === 0 && run.owned_server_sockets_remaining === 0 &&
    run.owned_client_sockets_remaining === 0 && run.test_interceptors_restored === true) {
    fs.rmSync(home, { recursive: true }); cleanup = !fs.existsSync(home);
  }
  check(Array.isArray(run.results) && run.results.length === IDS.length &&
    JSON.stringify(run.results.map(row => row.id)) === JSON.stringify(IDS) &&
    run.results.every(row => row.status === 'passed') && Array.isArray(run.not_run) && run.not_run.length === 0 &&
    run.failure === null && result.status === 0, 'BOUNDARY_CHILD_ASSERTION');
  check(run.counts.blocked_outbound_attempts === 0 && run.counts.provider_fetch_attempts === 0 && run.counts.pg_query_interceptions === 0 &&
    run.counts.pg_connect_interceptions > 0 && run.counts.pg_connect_interceptions === run.counts.pg_end_interceptions &&
    run.counts.handlers_started === run.counts.handlers_settled && run.counts.servers_started === run.counts.servers_closed &&
    run.actual_database_connections === 0 && run.external_target_requests === 0 && run.application_enabled_for_real_service === false &&
    run.pg_authentication_or_sql_verified === false && run.currentness_proven === false && run.authorization_granted === false &&
    run.service_allowed === false && cleanup, 'BOUNDARY_NO_DATABASE_OR_CLEANUP');

  // One bounded sensitivity control: restore only the NEW factory's default collection cap
  // in an owned copy. Never alter frozen inputs, the worktree factory or the old suites.
  const control = { id: 'restore_default_header_collection_cap', passed: false, owned_private_home_removed: false };
  controls.push(control);
  const target = 'maxHeadersCount: 0,';
  check(serverSource.split(target).length === 2, 'BOUNDARY_CONTROL_TARGET');
  const mutant = serverSource.replace(target, 'maxHeadersCount: null,');
  const controlHome = fs.mkdtempSync(path.join(local, 'server-boundary-home-')); fs.chmodSync(controlHome, 0o700);
  const controlIdentity = fs.lstatSync(controlHome), controlMarker = crypto.randomBytes(24).toString('hex');
  fs.writeFileSync(path.join(controlHome, '.owned'), controlMarker, { mode: 0o600, flag: 'wx' });
  const testSource = fs.readFileSync(path.join(root, inputs[1]), 'utf8');
  const copiedTest = testSource
    .replace("from './listener.mjs';", `from '${pathToFileURL(path.join(root, 'node/listener.mjs')).href}';`)
    .replace("from '../src/crypto.mjs';", `from '${pathToFileURL(path.join(root, 'src/crypto.mjs')).href}';`);
  fs.writeFileSync(path.join(controlHome, 'server.mjs'), mutant, { mode: 0o600, flag: 'wx' });
  fs.writeFileSync(path.join(controlHome, 'test.mjs'), copiedTest, { mode: 0o600, flag: 'wx' });
  const broken = spawnSync(process.execPath, [path.join(controlHome, 'test.mjs')], {
    cwd: root, env: { ...env, HOME: controlHome }, encoding: 'utf8', timeout: 45000, maxBuffer: 512 * 1024,
  });
  let brokenRun;
  try { brokenRun = JSON.parse(broken.stdout); } catch { throw new Error('BOUNDARY_CONTROL_OUTPUT'); }
  const controlAfter = fs.lstatSync(controlHome);
  check(controlAfter.isDirectory() && !controlAfter.isSymbolicLink() && controlAfter.ino === controlIdentity.ino &&
    controlAfter.dev === controlIdentity.dev && controlAfter.uid === process.getuid() && (controlAfter.mode & 0o777) === 0o700 &&
    fs.readFileSync(path.join(controlHome, '.owned'), 'utf8') === controlMarker, 'BOUNDARY_CONTROL_HOME_IDENTITY');
  if (!broken.error && broken.signal === null && brokenRun.owned_servers_closed === true && brokenRun.owned_handlers_remaining === 0 &&
    brokenRun.owned_server_sockets_remaining === 0 && brokenRun.owned_client_sockets_remaining === 0 && brokenRun.test_interceptors_restored === true) {
    fs.rmSync(controlHome, { recursive: true }); control.owned_private_home_removed = !fs.existsSync(controlHome);
  }
  control.child_exit_code = broken.status;
  control.mutated_factory_sha256 = sha(mutant);
  control.failed_ids = brokenRun.results?.filter(row => row.status === 'failed').map(row => row.id) ?? [];
  check(!broken.error && broken.signal === null && broken.status === 1 && broken.stderr === '' && brokenRun.failure === null &&
    JSON.stringify(brokenRun.results?.map(row => row.id)) === JSON.stringify(IDS) && brokenRun.not_run?.length === 0 &&
    ['B02', 'B03'].every(id => brokenRun.results.some(row => row.id === id && row.status === 'failed' && row.code === 'BOUNDARY_ASSERTION')) &&
    brokenRun.counts.blocked_outbound_attempts === 0 && brokenRun.counts.provider_fetch_attempts === 0 && brokenRun.counts.pg_query_interceptions === 0 &&
    brokenRun.actual_database_connections === 0 && brokenRun.external_target_requests === 0 && control.owned_private_home_removed,
    'BOUNDARY_CONTROL_DID_NOT_DETECT');
  control.passed = true;
} catch (error) {
  runnerCode = /^BOUNDARY_[A-Z0-9_]+$/.test(error?.message ?? '') ? error.message : 'BOUNDARY_RUNNER_FAILED';
}
try {
  check(JSON.stringify(before) === JSON.stringify(hashes(inputs)), 'BOUNDARY_NEW_INPUT_CHANGED');
  check(Object.entries(frozen).every(([name, digest]) => sha(fs.readFileSync(path.join(root, name))) === digest), 'BOUNDARY_FROZEN_AFTER_CHANGED');
  check(driverFiles.length === 4 && driverFiles.every(file => sha(fs.readFileSync(path.join(root, 'node_modules', file.package_relative_path))) === file.sha256), 'BOUNDARY_TEST_DRIVER_AFTER_CHANGED');
  check(sha(fs.readFileSync(process.execPath)) === executable.node_sha256 &&
    sha(fs.readFileSync('/usr/bin/openssl')) === executable.openssl_sha256, 'BOUNDARY_EXECUTABLE_CHANGED');
} catch (error) { runnerCode ??= /^BOUNDARY_[A-Z0-9_]+$/.test(error?.message ?? '') ? error.message : 'BOUNDARY_POSTCHECK_FAILED'; }

const ok = runnerCode === null;
const report = {
  format: 'pi1-node-server-boundary-local/v1',
  status: ok ? 'LOCAL_NODE_SERVER_BOUNDARY_PASS_NO_DATABASE_CLOUD_NOT_RUN' : 'LOCAL_NODE_SERVER_BOUNDARY_FAILED_CLOUD_NOT_RUN',
  server_boundary_local_passed: ok, acceptance_passed: false, deployment_allowed_by_this_report: false,
  approval_scope: 'node_ingress_local_act=approve_local_boundary_act: local server boundary, no-database tests, necessary docs and same-branch Draft delivery only',
  environment: { node: process.version, platform: process.platform, arch: process.arch, new_runtime_dependencies: 0,
    reused_test_driver: 'pg 8.23.1; connect/end/query intercepted before network or SQL', ...executable },
  inputs_sha256: before, preserved_inputs_sha256: frozen, installed_driver_files_checked: driverFiles,
  reused_evidence: reused, original_bound_entries_checked: bindingCount,
  syntax_checks: syntax, negative_controls: controls, passed: run?.results?.filter(row => row.status === 'passed').length ?? 0,
  failed: run?.results?.filter(row => row.status === 'failed').length ?? 0, run: run ?? null,
  runner_code: runnerCode, child_exit_code: result?.status ?? null, child_timeout_ms: 45000, child_output_bound_bytes: 524288,
  owned_private_tls_home_removed: cleanup,
  node_source_review: { version: 'v22.22.3', commit: 'fdfa0ff0dbaf0fbf4d7d6d89a2ab807f3177fa5c',
    files: ['doc/api/http.md', 'lib/_http_common.js', 'lib/_http_incoming.js', 'lib/_http_server.js'],
    production_or_build_correspondence_proven: false },
  cloud_status: { resources_created: 0, deployments: 0, dependencies_installed: 0, target_requests: 0,
    actual_database_connections: 0, sql_calls: 0, application_secrets_accessed: 0, pilot_sends_used: 0, original_worker_sends_used: 0,
    hosting_selected: false, total_cost_known: false, backup_or_recovery_verified: false },
  currentness_proven: false, authorization_granted: false, service_allowed: false,
  limitations: [
    'Only owned loopback Node HTTPS/HTTP1 is exercised. No user-device, managed host, proxy path, DNS change or cloud deployment is involved.',
    'The unchanged original listener is invoked with synthetic in-memory configuration; pg connect/end/query are TEST INTERCEPTIONS, not a PG handshake, rollback, backend close or unknown-COMMIT test.',
    'The unmodified-options baseline reproduces header truncation in a collector, not a production authentication bypass. Positive controls stop at the intercepted connector.',
    'maxHeadersCount=0 preserves collection within the unchanged finite byte budget; it does not remove the byte/header/request/TLS-handshake reception limits.',
    'This non-listening factory must be assembled by a trusted host with the original listener. A malicious host can replace handlers; property pinning is not a JavaScript or OS security boundary.',
    'Loopback connection guards and fixed source/import checks reduce accidental egress, but do not establish OS isolation, formal completeness or an independent security audit.',
    'Only owned handlers and sockets are drained. HTTP finish or local socket closure does not prove client receipt, hosted global quiescence, SQL settlement or recovery admission.',
    'No original suite is rerun or overwritten. Original Worker TLS failure, cloud ingress budgets, platform selection, full cost and E01/E03/E04/E07 recovery blockers remain.',
  ],
};
const output = 'verification/node-server-boundary-validation.json';
fs.writeFileSync(path.join(root, output), JSON.stringify(report, null, 2) + '\n');
console.log(JSON.stringify({ status: report.status, passed: report.passed, failed: report.failed, code: runnerCode,
  cleanup_confirmed: cleanup && controls.every(control => control.owned_private_home_removed),
  negative_controls_passed: controls.filter(control => control.passed).length,
  original_bound_entries_checked: bindingCount, actual_database_connections: 0, target_calls: 0, report: output }));
if (!ok) process.exitCode = 1;
