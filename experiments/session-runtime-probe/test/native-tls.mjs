/** Three real workerd -> owned PostgreSQL TLS handshakes. No target/config input. */
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';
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
let startSession;
function dependencyChoice(mechanisms) {
  // Exercise the ACTUAL pinned pg function. This is an opaque truthy stream stand-in,
  // not a TLS socket or a fake peer certificate. No Client/connect/response is used.
  try {
    const session=startSession(mechanisms, Object.freeze({}));
    return session.mechanism==='SCRAM-SHA-256' && session.message==='SASLInitialResponse' &&
      session.response.startsWith('y,,n=*,r=') ? 'plain_scram_with_y' : 'unexpected';
  } catch(error) {
    if(error.message==='SASL: Mechanism SCRAM-SHA-256-PLUS requires a certificate') return 'peer_certificate_required';
    if(error.message==='SASL: Only mechanism(s) SCRAM-SHA-256-PLUS and SCRAM-SHA-256 are supported') return 'unsupported_mechanisms';
    return 'unclassified';
  }
}
const driverControls=[];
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
  phase = 'driver_negotiation_controls';
  ({startSession}=createRequire(import.meta.url)(path.join(root,'node_modules/pg/lib/crypto/sasl.js')));
  for(const [id,name,offer,expected] of [
    ['D01','Plain-only offer uses SCRAM with GS2 y without needing a peer certificate',['SCRAM-SHA-256'],'plain_scram_with_y'],
    ['D02','PLUS and plain offer fails closed without peer certificate, never falls back',['SCRAM-SHA-256','SCRAM-SHA-256-PLUS'],'peer_certificate_required'],
    ['D03','PLUS-only offer fails closed without peer certificate',['SCRAM-SHA-256-PLUS'],'peer_certificate_required'],
    ['D04','Unknown mechanism fails closed',['NOT-A-PROVIDER-MECHANISM'],'unsupported_mechanisms'],
  ]) {
    const choice=dependencyChoice(offer), passed=choice===expected;
    driverControls.push({id,name,status:passed?'passed':'failed',choice});
    if(!passed) throw new Error('TEST_NATIVE_DRIVER_NEGOTIATION_CONTROL');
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
      const mechanisms=value.server_mechanisms;
      const hasLocalFixtureOffer=Array.isArray(mechanisms) && mechanisms.length===2 &&
        mechanisms.includes('SCRAM-SHA-256-PLUS') && mechanisms.includes('SCRAM-SHA-256');
      value.pg_start_session_on_observed_offer=c.verified && hasLocalFixtureOffer ? dependencyChoice(mechanisms) : 'not_run';
      const mechanismEvidence=c.verified ? hasLocalFixtureOffer && value.pg_start_session_on_observed_offer==='peer_certificate_required' :
        Array.isArray(mechanisms) && mechanisms.length===0;
      const passed = response.status === 200 && value.tls_verified === c.verified && rejectionProven && mechanismEvidence &&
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
  driver_negotiation_controls:{basis:'installed_pg_startSession_with_opaque_truthy_stream',
    client_connection_run:false,authentication_response_sent:false,sql_sent:false,
    passed:driverControls.filter(r=>r.status==='passed').length,results:driverControls},
  local_cluster_started:clusterStarted, local_cluster_stopped:clusterStopped,
  local_workers_disposed:workersDisposed && active.size === 0, target_calls:0,
  currentness_proven:false, authorization_granted:false, service_allowed:false }));
if (failure || !clusterStopped || !workersDisposed) process.exitCode = 1;
