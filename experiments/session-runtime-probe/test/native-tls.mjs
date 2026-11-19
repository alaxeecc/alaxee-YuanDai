/** Three real workerd -> owned PostgreSQL TLS handshakes. No target/config input. */
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { Miniflare, Log, LogLevel } from 'miniflare';
import { freshCluster } from './cluster.mjs';
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const results = [];
function safeError(error) {
  // Closed categories ONLY. Never persist raw messages, stderr, paths or generated materials.
  return {
    code: /^(?:TEST|PROBE)_[A-Z0-9_]+$/.test(error?.message) ? error.message : 'TEST_NATIVE_TLS_FAILED',
    chain: Array.from((function* () {
      let current = error;
      for (let i = 0; i < 4 && current; i++, current = current.cause) yield current;
    })(), e => ({
      type: ['Error','TypeError','MiniflareCoreError','MiniflareError','ZodError','SyntaxError'].includes(e.name) ? e.name : 'REDACTED',
      driver_code: /^(?:ERR_|E)[A-Z0-9_]{1,64}$/.test(String(e.code)) ? e.code : 'REDACTED',
      mentions: ['tlsOptions','minVersion','network','certificate','service','module','runtime','parse','configuration','binding','socket']
        .filter(word => String(e.message).toLowerCase().includes(word.toLowerCase())),
    })),
  };
}
function nativeCertificateReason(text) {
  // A fresh owned runtime has just ONE request/connection. Generic closure is not proof.
  const reasons = [];
  if (/kj\/compat\/tls\.c\+\+:\d+: failed: TLS peer's certificate is not trusted; reason = unable to get local issuer certificate/i.test(text)) reasons.push('untrusted_ca');
  if (/kj\/compat\/tls\.c\+\+:\d+: failed: TLS peer's certificate is not trusted; reason = (?:hostname mismatch|IP address mismatch)/i.test(text)) reasons.push('hostname');
  return reasons.length === 1 ? reasons[0] : null; // Missing OR conflicting evidence fails closed.
}
let cluster, clusterStarted = false, clusterStopped = false, workersDisposed = true, failure, phase = 'reason_controls';
let reasonControlsPassed = 0;
const active = new Set();
try {
  const prefix = "kj/compat/tls.c++:269: failed: TLS peer's certificate is not trusted; reason = ";
  for (const [text, expected] of [
    [prefix + 'unable to get local issuer certificate', 'untrusted_ca'],
    [prefix + 'hostname mismatch', 'hostname'],
    [prefix + 'IP address mismatch', 'hostname'],
    ['connection refused; certificate TLS network EOF', null],
    ['TEST_NATIVE_TLS_DEADLINE', null],
    ['checkServerIdentity is not implemented', null],
    ['TLS peer\'s certificate is not trusted; reason = hostname mismatch', null],
    [prefix + 'hostname mismatch\n' + prefix + 'unable to get local issuer certificate', null],
  ]) {
    if (nativeCertificateReason(text) !== expected) throw new Error('TEST_NATIVE_TLS_REASON_CONTROL');
    reasonControlsPassed++;
  }
  phase = 'fixture';
  cluster = await freshCluster({ dnsOnlyCertificate: true }); clusterStarted = true;
  const cases = [
    { id:'T01', name:'Trusted CA and matching DNS hostname complete native TLS', host:'localhost', ca:cluster.configDatabase.ca, verified:true, rejection:null },
    { id:'T02', name:'Unrelated CA rejects the same local PG before authentication', host:'localhost', ca:cluster.untrustedCA, verified:false, rejection:'untrusted_ca' },
    { id:'T03', name:'Trusted CA but IP absent from SAN rejects the same local PG', host:'127.0.0.1', ca:cluster.configDatabase.ca, verified:false, rejection:'hostname' },
  ];
  for (const c of cases) {
    let mf, primaryError, runtimeText = '';
    try {
      phase = c.id + '_startup';
      mf = new Miniflare({ host:'127.0.0.1', port:0, modules:true,
        scriptPath:path.join(root,'test/native-tls-worker.mjs'),
        compatibilityDate:'2026-07-30', compatibilityFlags:['nodejs_compat','nodejs_compat_do_not_populate_process_env'],
        bindings:{ LOCAL_HOST:c.host, LOCAL_PORT:cluster.configDatabase.port }, log:new Log(LogLevel.NONE),
        handleRuntimeStdio:(stdout,stderr) => {
          stdout.resume();
          stderr.on('data',chunk => { runtimeText = (runtimeText + chunk.toString('utf8')).slice(-8192); });
        },
        // LOCAL ONLY trust store, not a Worker API/custom-CA claim. All public egress denied.
        outboundService:{ network:{ allow:['127.0.0.1/32'], tlsOptions:{ trustBrowserCas:false,
          trustedCertificates:[c.ca], minVersion:4 } } },
      });
      active.add(mf);
      phase = c.id + '_dispatch';
      const response = await mf.dispatchFetch('https://pi1-synthetic.invalid/__local_native_tls',{ method:'POST' });
      const value = await response.json();
      const nativeReason = nativeCertificateReason(runtimeText);
      value.owned_runtime_certificate_rejection = nativeReason;
      value.negative_evidence_source = nativeReason === null ? null : 'owned_local_runtime_verifier';
      // The Worker-visible error remains unclassified when it provides no reason.
      // Do NOT relabel it. Independently require the local native verifier's exact category.
      const rejectionProven = c.verified ? value.rejection === null && nativeReason === null : nativeReason === c.rejection;
      const passed = response.status === 200 && value.tls_verified === c.verified && rejectionProven &&
        value.stage === 'native_tls_io' && value.connection_attempts === 1 && value.ssl_request_sent &&
        value.synthetic_startup_attempted && value.server_challenge_received === c.verified &&
        value.authentication_response_sent === false && value.sql_sent === false && value.close_acknowledged &&
        value.currentness_proven === false && value.authorization_granted === false && value.service_allowed === false;
      results.push({ id:c.id, name:c.name, status:passed ? 'passed' : 'failed', observation:value });
      if (!passed) throw new Error('TEST_NATIVE_TLS_EXPECTATION');
    } catch (error) { primaryError = error; }
    finally {
      if (mf) { try { await mf.dispose(); active.delete(mf); } catch (error) { primaryError ??= error; } }
      runtimeText = ''; // No raw runtime text leaves this owned case.
    }
    if (primaryError) throw primaryError;
  }
} catch (error) {
  failure = { ...safeError(error), phase };
} finally {
  for (const mf of active) { try { await mf.dispose(); active.delete(mf); } catch { workersDisposed = false; } }
  if (cluster) { try { await cluster.stop(); clusterStopped = true; } catch { failure = { code:'TEST_NATIVE_TLS_CLUSTER_CLEANUP' }; } }
}
const planned = ['T01','T02','T03'];
process.stdout.write(JSON.stringify({ results, not_run:planned.filter(id => !results.some(r => r.id === id)), failure:failure ?? null,
  native_verifier_reason_controls_passed:reasonControlsPassed,
  local_cluster_started:clusterStarted, local_cluster_stopped:clusterStopped,
  local_workers_disposed:workersDisposed && active.size === 0, target_calls:0,
  currentness_proven:false, authorization_granted:false, service_allowed:false }));
if (failure || !clusterStopped || !workersDisposed) process.exitCode = 1;
