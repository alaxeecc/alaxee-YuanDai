/** LOCAL handshake fixture only. Never bundled into the application or deployed. */
import { connect } from 'cloudflare:sockets';
const denial = { currentness_proven: false, authorization_granted: false, service_allowed: false };
function fail(ok) { if (!ok) throw new Error('TEST_NATIVE_TLS_FIXTURE'); }
async function bounded(promise) {
  let timer;
  try { return await Promise.race([promise, new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error('TEST_NATIVE_TLS_DEADLINE')), 3000);
  })]); } finally { clearTimeout(timer); }
}
function classify(error) {
  const text = String(error?.message ?? '');
  if (/hostname mismatch|IP address mismatch|ERR_TLS_CERT_ALTNAME_INVALID/i.test(text)) return 'hostname';
  if (/self.signed|unable to.*(?:issuer|verify)|untrusted|certificate.*(?:trust|issuer|verif)|unknown ca/i.test(text)) return 'untrusted_ca';
  return 'unclassified'; // Refusal, timeout and unsupported options are NOT certificate proof.
}
async function readSaslMechanisms(reader) {
  // Read one COMPLETE bounded challenge, including across fragmented TCP reads.
  // Diagnostic-only local fixture: no SCRAM response, credentials or SQL implementation.
  const frame=new Uint8Array(4096); let used=0, expected=9;
  while(used<expected) {
    const part=await reader.read();
    fail(!part.done && part.value instanceof Uint8Array && part.value.length>0);
    fail(used+part.value.length<=frame.length);
    frame.set(part.value,used); used+=part.value.length;
    if(used>=5) {
      const length=new DataView(frame.buffer).getUint32(1);
      fail(length>=10 && length<frame.length); expected=length+1;
    }
  }
  fail(used===expected && frame[0]===82 && new DataView(frame.buffer).getUint32(5)===10);
  const text=new TextDecoder('utf-8',{fatal:true}).decode(frame.subarray(9,expected));
  fail(text.endsWith('\0\0'));
  const mechanisms=text.slice(0,-2).split('\0');
  fail(mechanisms.length>=1 && mechanisms.length<=2 && new Set(mechanisms).size===mechanisms.length &&
    mechanisms.every(value=>['SCRAM-SHA-256-PLUS','SCRAM-SHA-256'].includes(value)));
  return mechanisms; // Closed names ONLY; never raw server bytes or nonce material.
}
function syntheticStartup() {
  // Only a fixed LOCAL, unusable-as-provider username; NEVER a password or SQL.
  const parameters=new TextEncoder().encode('user\0pi1_native_tls_fixture\0database\0probe_fixture\0\0');
  const bytes=new Uint8Array(8+parameters.length), view=new DataView(bytes.buffer);
  view.setUint32(0,bytes.length); view.setUint32(4,196608); bytes.set(parameters,8);
  return bytes;
}
export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.origin !== 'https://pi1-synthetic.invalid' || url.pathname !== '/__local_native_tls' ||
      url.search || request.method !== 'POST' || !['localhost','127.0.0.1'].includes(env.LOCAL_HOST) ||
      !Number.isInteger(env.LOCAL_PORT) || env.LOCAL_PORT < 1024 || env.LOCAL_PORT > 65535) {
      return new Response('Local fixture only.', { status: 503 });
    }
    let socket, reader, writer, stage='fixture_request', calls=0, sslRequest=false,
      closeKnown=false, opened=false, verified=false, startup=false, responseReceived=false;
    let rejection=null, caught, nativeError, mechanisms=[];
    function watchClosed(s) { void s.closed.catch(error=>{ nativeError=error; }); }
    try {
      // Miniflare may expose an empty POST body as a stream rather than null.
      if (request.body) {
        const body=request.body.getReader();
        try { fail((await bounded(body.read())).done); }
        finally { await body.cancel().catch(()=>{}); body.releaseLock(); }
      }
      stage='connect'; calls++;
      socket=connect({ hostname:env.LOCAL_HOST, port:env.LOCAL_PORT }, { secureTransport:'starttls' });
      watchClosed(socket);
      await bounded(socket.opened);
      stage='postgres_ssl_request';
      writer=socket.writable.getWriter(); reader=socket.readable.getReader();
      // The sole plaintext message is PostgreSQL's standard eight-byte SSLRequest.
      await bounded(writer.write(new Uint8Array([0,0,0,8,4,210,22,47])));
      const reply=await bounded(reader.read());
      fail(!reply.done && reply.value.length===1 && reply.value[0]===83); sslRequest=true;
      writer.releaseLock(); writer=undefined; reader.releaseLock(); reader=undefined;
      stage='native_tls_opened';
      socket=socket.startTls(); // DEFAULT connected hostname; no unsupported override/options.
      watchClosed(socket);
      await bounded(socket.opened); opened=true;
      // opened may resolve BEFORE the lazy TLS handshake! Require real encrypted I/O.
      // Stop at the server's authentication challenge; no authentication response is sent.
      stage='native_tls_io';
      writer=socket.writable.getWriter(); reader=socket.readable.getReader();
      startup=true; await bounded(writer.write(syntheticStartup()));
      // One overall 3-second bound covers the COMPLETE AuthenticationSASL frame.
      mechanisms=await bounded(readSaslMechanisms(reader));
      responseReceived=true; verified=true;
    } catch (error) { caught=error; }
    finally {
      if(socket) { try { await bounded(socket.close()); closeKnown=true; } catch { /* host disposal still required */ } }
      if(reader) { try { await bounded(reader.cancel()); } catch { /* closed stream */ }
        try { reader.releaseLock(); } catch { /* no raw diagnostics */ } }
      if(writer) { try { writer.releaseLock(); } catch { /* no raw diagnostics */ } }
    }
    if(!verified) { rejection=classify(caught); if(rejection==='unclassified' && nativeError) rejection=classify(nativeError); }
    const errorEvidence=[caught,nativeError].filter(Boolean).map(error=>({
      fixture_assertion:error.message==='TEST_NATIVE_TLS_FIXTURE',
      driver_code:/^(?:ERR_|E)[A-Z0-9_]{1,64}$/.test(String(error.code))?error.code:'REDACTED',
      words:['certificate','TLS','SSL','network','connection','EOF','abort','verify','trust','hostname']
        .filter(word=>String(error.message).toLowerCase().includes(word.toLowerCase())),
    }));
    return Response.json({ opened_resolved:opened, tls_verified:verified, rejection, stage, error_evidence:errorEvidence,
      connection_attempts:calls, ssl_request_sent:sslRequest, synthetic_startup_attempted:startup,
      server_challenge_received:responseReceived, server_mechanisms:mechanisms,
      authentication_response_sent:false, sql_sent:false,
      close_acknowledged:closeKnown, ...denial });
  },
};
