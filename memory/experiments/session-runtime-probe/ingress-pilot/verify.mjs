/** Approved ingress-only pilot: local preparation. This runner cannot deploy or target a URL. */
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const inputs = ['ingress-pilot/observer.mjs', 'ingress-pilot/test.mjs', 'ingress-pilot/verify.mjs'];
const preserved = ['verification/local-validation.json', 'verification/native-tls-validation.json',
  'verification/node-entry-validation.json', 'node/listener.mjs', 'node/test.mjs', 'node/verify.mjs',
  'src/crypto.mjs', 'src/protocol.mjs', 'src/database.mjs', 'src/worker.mjs', 'sql/000_preflight.sql',
  'sql/001_install.sql', 'sql/090_disable_runtime.sql', 'sql/091_drop_exact.sql', 'package.json',
  'package-lock.json', 'build.mjs', 'worker.config.json'];
const sha = value => crypto.createHash('sha256').update(value).digest('hex');
const hashes = names => Object.fromEntries(names.map(name => [name, sha(fs.readFileSync(path.join(root, name)))]));
const before = hashes(inputs), frozen = hashes(preserved), reused = [];
const cloud = { resources_created: 0, deployments_created: 0, uploads: 0, application_secrets_read_or_written: 0,
  database_connections: 0, external_target_requests: 0, approved_pilot_send_limit: 12, approved_pilot_sends_used: 0,
  original_worker_sends_used: 0, free_entitlements_verified: false, privacy_optout_verified: false,
  deployment_channel_verified: false, production_bootstrap_implemented: false, upload_artifact_created: false };
let run, result, code = null;
try {
  if (!process.versions.node.startsWith('22.')) throw new Error('PILOT_NODE22_REQUIRED');
  const source = fs.readFileSync(path.join(root, inputs[0]), 'utf8');
  const imports = [...source.matchAll(/^import[^;]+from '([^']+)';/gm)].map(match => match[1]);
  if (JSON.stringify(imports) !== JSON.stringify(['node:http', 'node:tls']) ||
    /process\s*\.\s*env|\bfetch\s*\(|\.\s*(listen|connect|createConnection)\s*\(/.test(source)) throw new Error('PILOT_OBSERVER_SCOPE');
  for (const [name, count] of [['verification/local-validation.json', 19], ['verification/native-tls-validation.json', 9], ['verification/node-entry-validation.json', 15]]) {
    const r = JSON.parse(fs.readFileSync(path.join(root, name)));
    if (Object.keys(r.inputs_sha256).length !== count) throw new Error('PILOT_REUSED_INPUT_SET');
    for (const [input, digest] of Object.entries({ ...r.inputs_sha256, ...r.preserved_inputs_sha256 }))
      if (sha(fs.readFileSync(path.join(root, input))) !== digest) throw new Error('PILOT_REUSED_INPUT_DRIFT');
    reused.push({ report: name, sha256: frozen[name], bound_inputs: count, status: r.status, rerun: false });
  }
  result = spawnSync(process.execPath, [path.join(root, 'ingress-pilot/test.mjs')], {
    cwd: root, encoding: 'utf8', timeout: 15000, maxBuffer: 256 * 1024,
    env: { PATH: '/usr/local/bin:/usr/bin:/bin', LANG: 'C.UTF-8', LC_ALL: 'C.UTF-8', TZ: 'UTC',
      NODE_DISABLE_COMPILE_CACHE: '1', NODE_OPTIONS: '' },
  });
  try { run = JSON.parse(result.stdout); } catch { throw new Error('PILOT_CHILD_OUTPUT'); }
  if (result.error || result.signal !== null || result.status !== 0 || result.stderr.length !== 0) throw new Error('PILOT_CHILD_FAILED');
  if (JSON.stringify(before) !== JSON.stringify(hashes(inputs)) || JSON.stringify(frozen) !== JSON.stringify(hashes(preserved))) throw new Error('PILOT_INPUT_CHANGED');
  if (run.failure || run.results.length !== 10 || run.results.some(row => row.status !== 'passed') || run.not_run.length !== 0 ||
    !run.owned_http_servers_closed || run.owned_handlers_remaining !== 0 || run.owned_sockets_remaining !== 0 ||
    run.owned_handlers_started !== run.owned_handlers_settled || run.external_target_requests !== 0 ||
    run.database_connections !== 0 || run.platform_provenance_proven !== false || run.raw_wire_preservation_proven !== false ||
    run.application_enabled !== false || run.currentness_proven !== false || run.authorization_granted !== false || run.service_allowed !== false)
    throw new Error('PILOT_LOCAL_ASSERTION');
} catch (error) {
  code = /^PILOT_[A-Z0-9_]+$/.test(error?.message ?? '') ? error.message : 'PILOT_RUNNER_FAILED';
}
const ok = code === null;
const report = { format: 'pi1-ingress-observer-local/v1',
  status: ok ? 'LOCAL_NO_DATABASE_OBSERVER_PASS_CLOUD_NOT_RUN' : 'LOCAL_NO_DATABASE_OBSERVER_FAILED_CLOUD_NOT_RUN',
  observer_local_passed: ok, hosted_pilot_passed: false, production_adapter_complete: false,
  acceptance_passed: false, deployment_allowed_by_this_report: false,
  approval_scope: 'User approved HOSTING_PLAN section 6: one conditional free protected project, no database/application secrets, at most 12 external sends; this is local preparation only.',
  approved_plan_commit: 'cd6dd1b422d662992d6f8318d4d045e5d9bc104e',
  environment: { node: process.version, platform: process.platform, arch: process.arch, third_party_runtime_dependencies: 0 },
  inputs_sha256: before, preserved_inputs_sha256: frozen, reused_evidence: reused,
  passed: run?.results?.filter(row => row.status === 'passed').length ?? 0,
  failed: run?.results?.filter(row => row.status === 'failed').length ?? 0,
  ...(run ?? {}), runner_code: code, child_exit_code: result?.status ?? null,
  child_output_bound_bytes: 262144, child_timeout_ms: 15000, cloud_status: cloud,
  platform_provenance_proven: false, raw_wire_preservation_proven: false, application_enabled: false,
  currentness_proven: false, authorization_granted: false, service_allowed: false,
  limitations: [
    'Actual owned loopback Node HTTP/1 requests; no Vercel runtime, TLS terminator or production bridge was emulated or observed.',
    'The explicit synthetic HTTPS origin is a trusted local HOST input, not a platform attestation. Header/URL/metadata cannot grant trust.',
    'The observer reads forwarded input only for closed diagnostics, never calls the application, and always denies application/auth/service and raw-wire/provenance claims.',
    'No platform bootstrap, upload artifact or external execution driver exists yet; the 12-send cloud budget and original Worker budget are unused.',
    'One-second body bounds start when this Node handler observes the stream; upstream buffering/upload timing is not established.',
    'Only this owned fixture is drained. Node finish does not prove edge/client delivery or global hosted-instance quiescence.',
    'The isolated child inherits no private environment. Source/import gates and fixed loopback calls are not an OS-level egress or supply-chain audit.',
    'No new dependencies, PG, Auth, existing Secrets, account metadata, resource creation, cloud deployment or real data is accessed by this runner.',
  ] };
fs.writeFileSync(path.join(root, 'verification/ingress-observer-validation.json'), JSON.stringify(report, null, 2) + '\n');
console.log(JSON.stringify({ status: report.status, passed: report.passed, failed: report.failed,
  not_run: run?.not_run?.length ?? 10, code, cleanup_confirmed: run?.owned_http_servers_closed ?? false,
  target_calls: 0, report: 'verification/ingress-observer-validation.json' }));
if (!ok) process.exitCode = 1;
