/** Sanitized, bounded native-TLS supplement; NEVER grants application/cloud acceptance. */
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
const root = path.dirname(fileURLToPath(import.meta.url));
const sha = b => crypto.createHash('sha256').update(b).digest('hex');
const inputs = ['package.json','package-lock.json','verification/dependency-audit.json','verify-native-tls.mjs',
  'test/native-tls.mjs','test/native-tls-worker.mjs','test/cluster.mjs','src/crypto.mjs','verification/native-tls-source-review.json'];
function hashes() { return Object.fromEntries(inputs.map(p=>[p,sha(fs.readFileSync(path.join(root,p)))])); }
const before = hashes(), output = path.join(root,'verification/native-tls-validation.json');
const cloud = { deployed:false, schema_writes:false, secrets_written:false, protected_calls:0,
  target_tls_verified:false, target_pool_verified:false, target_cpu_verified:false, free_entitlements_verified:false };
let home, identity, marker, result, cleanup = false;
try {
  const reviewed = { pg:'8.23.1',esbuild:'0.28.2',miniflare:'4.20260730.0',workerd:'1.20260730.1',
    undici:'7.30.1',sharp:'0.35.5','@embedded-postgres/linux-x64':'17.11.0-beta.19' };
  for (const [p,v] of Object.entries(reviewed)) {
    if (JSON.parse(fs.readFileSync(path.join(root,'node_modules',p,'package.json'))).version!==v) throw new Error('TEST_NATIVE_DEPENDENCY_DRIFT');
  }
  const audit = JSON.parse(fs.readFileSync(path.join(root,'verification/dependency-audit.json')));
  if (audit.package_lock_sha256!==before['package-lock.json'] || audit.exit_code!==0 || audit.vulnerabilities.total!==0)
    throw new Error('TEST_NATIVE_AUDIT_GATE');
  const review = JSON.parse(fs.readFileSync(path.join(root,'verification/native-tls-source-review.json'))).installed_driver_review;
  const driverPaths = ['pg/lib/client.js','pg/lib/crypto/sasl.js','pg-cloudflare/dist/index.js'];
  if (JSON.stringify(review.files.map(f=>f.package_relative_path))!==JSON.stringify(driverPaths) ||
    JSON.parse(fs.readFileSync(path.join(root,'node_modules/pg-cloudflare/package.json'))).version!==review.pg_cloudflare_version)
    throw new Error('TEST_NATIVE_DRIVER_REVIEW');
  for (const file of review.files) {
    const bytes=fs.readFileSync(path.join(root,'node_modules',file.package_relative_path));
    if (bytes.length!==file.bytes || sha(bytes)!==file.sha256) throw new Error('TEST_NATIVE_DRIVER_DRIFT');
  }
  const local=path.join(root,'.local'); fs.mkdirSync(local,{recursive:true,mode:0o700});
  home=fs.mkdtempSync(path.join(local,'native-tls-home-')); fs.chmodSync(home,0o700);
  identity=fs.lstatSync(home); marker=crypto.randomBytes(24).toString('hex');
  fs.writeFileSync(path.join(home,'.owned'),marker,{mode:0o600,flag:'wx'});
  result=spawnSync(process.execPath,[path.join(root,'test/native-tls.mjs')],{
    cwd:root,encoding:'utf8',timeout:120000,maxBuffer:2*1024*1024,
    env:{PATH:'/usr/local/bin:/usr/bin:/bin',HOME:home,TMPDIR:'/tmp',LANG:'C.UTF-8',LC_ALL:'C.UTF-8',TZ:'UTC',NODE_DISABLE_COMPILE_CACHE:'1',NODE_OPTIONS:''},
  });
  let run;
  try { run=JSON.parse(result.stdout); } catch { throw new Error('TEST_NATIVE_CHILD_OUTPUT'); }
  const stat=fs.lstatSync(home);
  if (stat.ino!==identity.ino || stat.dev!==identity.dev || fs.readFileSync(path.join(home,'.owned'),'utf8')!==marker)
    throw new Error('TEST_NATIVE_TEMP_IDENTITY');
  if (!result.error && result.signal===null && run.local_cluster_stopped && run.local_workers_disposed) {
    fs.rmSync(home,{recursive:true}); cleanup=true;
  }
  if (JSON.stringify(before)!==JSON.stringify(hashes())) throw new Error('TEST_NATIVE_INPUT_CHANGED');
  const passed=run.results.filter(r=>r.status==='passed').length, failed=run.results.filter(r=>r.status==='failed').length;
  const controls=run.driver_negotiation_controls;
  const expectedChoices=['plain_scram_with_y','peer_certificate_required','peer_certificate_required','unsupported_mechanisms'];
  const driverControlsPassed=controls?.basis==='installed_pg_startSession_with_opaque_truthy_stream' &&
    controls.client_connection_run===false && controls.authentication_response_sent===false && controls.sql_sent===false &&
    controls.passed===4 && Array.isArray(controls.results) && controls.results.length===4 &&
    controls.results.every((r,i)=>r.id===`D0${i+1}` && r.status==='passed' && r.choice===expectedChoices[i]);
  const ok=result.status===0 && passed===3 && failed===0 && !run.failure && run.not_run.length===0 &&
    run.native_verifier_reason_controls_passed===8 && driverControlsPassed && cleanup;
  const report={format:'pi1-native-tls-only-local/v1',
    status:ok?'LOCAL_NATIVE_TLS_ONLY_PASS_APPLICATION_BLOCKED_CLOUD_NOT_RUN':'LOCAL_NATIVE_TLS_FAILED_APPLICATION_BLOCKED_CLOUD_NOT_RUN',
    native_tls_only_passed:ok,application_recipe_run:false,acceptance_passed:false,deployment_allowed_by_this_report:false,
    environment:{node:process.version,postgres:'17.11',installed_reviewed_versions:reviewed},
    inputs_sha256:before,passed,failed,...run,local_runner_temp_removed:cleanup,cloud_status:cloud,
    limitations:['Default native startTls plus encrypted synthetic StartupMessage/server challenge only; no authentication response or SQL.',
      'opened resolved even in certificate-negative cases; it is NOT handshake or verification evidence.',
      'Certificate-negative reasons require exact categories from this one-request, one-connection owned local runtime; Worker-visible errors remain unclassified.',
      'Runtime stderr is bounded to 8192 characters in memory only; no raw logs, paths, certificates or generated materials are reported.',
      'CA trust is configured only on a fresh local workerd network, not via Worker API or deployed Secrets.',
      'Negative hostname uses DNS-only local certificate versus the SAME owned PG at a loopback IP, not unsupported expectedServerHostname.',
      'The complete local AuthenticationSASL challenge is bounded to 4096 bytes and one overall 3-second read; only closed mechanism names are reported.',
      'Driver controls invoke the actual pinned pg startSession with an opaque truthy stream, not a Client/TLS socket or SCRAM exchange; generated initial-response material is not reported or sent.',
      'enableChannelBinding is opportunistic: no-PLUS uses plain SCRAM with GS2 y; offered PLUS still requires a real peer certificate and must not silently fall back.',
      'Public Supavisor source is a compatibility candidate only; its deployed version, authentication feature flags and target mechanism offer are unobserved.',
      'The existing application adapter and its channel-binding setting are unchanged; this is not a replacement PG recipe.',
      'No hosted pool, entitlements, CPU, Auth/currentness, business, memory or recovery acceptance.']};
  fs.writeFileSync(output,JSON.stringify(report,null,2)+'\n');
  console.log(JSON.stringify({status:report.status,passed,failed,not_run:run.not_run.length,failure:run.failure,
    driver_negotiation_controls_passed:controls?.passed??0,
    cleanup_confirmed:cleanup,application_recipe_run:false,target_calls:0,report:'verification/native-tls-validation.json'}));
  if (!ok) process.exitCode=1;
} catch (error) {
  const code=/^TEST_[A-Z0-9_]+$/.test(error.message)?error.message:'TEST_NATIVE_RUNNER_FAILED';
  fs.writeFileSync(output,JSON.stringify({format:'pi1-native-tls-only-local/v1',status:'NATIVE_TLS_RUNNER_FAILED_CLOUD_NOT_RUN',
    native_tls_only_passed:false,application_recipe_run:false,acceptance_passed:false,deployment_allowed_by_this_report:false,
    code,inputs_sha256:before,local_cleanup_confirmed:cleanup,cloud_status:cloud,
    currentness_proven:false,authorization_granted:false,service_allowed:false},null,2)+'\n');
  console.error(code); process.exitCode=1;
}
