/** Default-off LOCAL Request->Response candidate, NOT an exported Worker/listener or a hosted authorization/release gate. */
import { createHash, randomBytes, timingSafeEqual } from 'node:crypto';
import { decodeRawJson } from '../../contracts/memory-api/raw-json/decode.mjs';
import { CONTROL_PROFILE, CONTROL_UNAVAILABLE, parseLocalControlConfiguration, createLocalControlAccessProfile }
  from '../../contracts/identity/cloudflare-access-local/verifier.mjs';
const REGISTRY = 'supabase-auth-registry-read.v1-local-candidate';
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const INTENT_FLAGS = ['registryStopConfirmed', 'authorizationGranted', 'credentialsPublished', 'hostedAdmission'];
const OBS_FLAGS = [...INTENT_FLAGS, 'currentMatchEstablished', 'independentCurrentnessEstablished'];
const FLAGS = Object.freeze({ registryStopConfirmed: false, authorizationGranted: false, credentialsPublished: false,
  hostedAdmission: false, independentCurrentnessEstablished: false, productionControlAuthenticated: false });
const ROUTES = Object.freeze(['/registry-control/status', '/registry-control/stop/confirmation',
  '/registry-control/stop', '/registry-control/observe-original']);
const bad = () => { throw new Error(CONTROL_UNAVAILABLE); };
const need = value => { if (!value) bad(); };
const digest = token => createHash('sha256').update(token).digest('hex');
function data(raw, required) {
  need(raw && typeof raw === 'object' && [Object.prototype, null].includes(Object.getPrototypeOf(raw)));
  const keys = Reflect.ownKeys(raw), out = {};
  need(keys.length === required.length && required.every(k => Object.hasOwn(raw, k)));
  for (const k of keys) {
    need(typeof k === 'string' && required.includes(k)); const d = Object.getOwnPropertyDescriptor(raw, k);
    need(Object.hasOwn(d, 'value')); Object.defineProperty(out, k, { value: d.value, enumerable: true });
  }
  return Object.freeze(out);
}
function privateCapabilities(raw, c) {
  const p = data(raw, ['profile', 'objectId', 'targetId', 'intent', 'settlement']);
  need(p.profile === REGISTRY && p.objectId === c.objectId && p.targetId === c.targetId);
  const i = data(p.intent, ['status', 'dispatch']), s = data(p.settlement, ['status', 'observe']);
  need([i.status, i.dispatch, s.status, s.observe].every(f => typeof f === 'function'));
  // These are TRUSTED zero-argument closures over the EXISTING journals, never values sourced from an HTTP caller.
  // A matching descriptor is NOT evidence that a malicious host actually bound this target.
  return Object.freeze({ intentStatus: i.status, dispatch: i.dispatch, observationStatus: s.status, observe: s.observe });
}
function intentReceipt(raw) {
  const r = data(raw, ['phase', 'revision', 'operationId', ...INTENT_FLAGS]);
  need(INTENT_FLAGS.every(k => r[k] === false) && ['empty', 'staged', 'pending', 'isolated'].includes(r.phase)
    && r.revision === { empty: 0, staged: 1, pending: 2, isolated: 1 }[r.phase]
    && (r.phase === 'empty' ? r.operationId === null : typeof r.operationId === 'string' && UUID.test(r.operationId)));
  return Object.freeze({ phase: r.phase, revision: r.revision, operationId: r.operationId });
}
function observationSummary(raw, acknowledged) {
  const r = data(raw, ['disposition', 'observationCount', 'everHistoricalCommitObserved', 'observationWriteAcknowledged', 'history', ...OBS_FLAGS]);
  need(OBS_FLAGS.every(k => r[k] === false) && Number.isInteger(r.observationCount) && r.observationCount >= 0 && r.observationCount <= 64
    && r.observationWriteAcknowledged === acknowledged && Array.isArray(r.history) && Object.getPrototypeOf(r.history) === Array.prototype);
  const keys = Reflect.ownKeys(r.history), length = Object.getOwnPropertyDescriptor(r.history, 'length').value;
  need(length === r.observationCount && keys.length === length + 1 && keys.includes('length'));
  const history = [];
  for (let n = 0; n < length; n++) {
    const d = Object.getOwnPropertyDescriptor(r.history, String(n)); need(d && Object.hasOwn(d, 'value'));
    const h = data(d.value, ['observationSequence', 'phase', 'observationOutcome', 'historicalCommitObserved', 'currentRowMatchedWhenObserved']);
    need(h.observationSequence === n + 1 && ['observing', 'recorded'].includes(h.phase));
    if (h.phase === 'observing') need(n === length - 1 && h.observationOutcome === null
      && h.historicalCommitObserved === false && h.currentRowMatchedWhenObserved === null);
    else {
      need(['UNRESOLVED', 'EXACT_COMMITTED_CURRENT_MATCH', 'EXACT_COMMITTED_CURRENT_DIFFERS'].includes(h.observationOutcome));
      need(h.historicalCommitObserved === (h.observationOutcome !== 'UNRESOLVED') && h.currentRowMatchedWhenObserved ===
        (h.observationOutcome === 'UNRESOLVED' ? null : h.observationOutcome === 'EXACT_COMMITTED_CURRENT_MATCH'));
    }
    history.push(h);
  }
  const disposition = !length ? 'NO_OBSERVATIONS' : history.at(-1).phase === 'observing' ? 'OBSERVATION_PENDING' : 'STORED_HISTORY';
  need(r.disposition === disposition && r.everHistoricalCommitObserved === history.some(h => h.historicalCommitObserved)
    && (!acknowledged || length > 0 && history.at(-1).phase === 'recorded'));
  return Object.freeze({ disposition, observationCount: length, everHistoricalCommitObserved: r.everHistoricalCommitObserved,
    observationWriteAcknowledged: acknowledged, history: Object.freeze(history) });
}
function response(body, status = 200) {
  return new Response(JSON.stringify({ profile: CONTROL_PROFILE, ...body, ...FLAGS }), { status, headers: {
    'Content-Type': 'application/json', 'Cache-Control': 'no-store', Pragma: 'no-cache',
    'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'no-referrer', 'X-Frame-Options': 'DENY',
    'Content-Security-Policy': "default-src 'none'; frame-ancestors 'none'",
  } }); // No CORS, Set-Cookie, raw errors, identity/claims, images, credentials or target/op selector.
}
const unavailable = () => response({ code: CONTROL_UNAVAILABLE }, 503);
const publicIntent = r => Object.freeze({ phase: r.phase, revision: r.revision });

/** No env lookup/auto enrol. Off returns null BEFORE inspecting any private input. Narrow closures must be assembled by a trusted host. */
export async function createLocalRegistryControlEntry(rawConfiguration, rawCapabilities) {
  try {
    const c = parseLocalControlConfiguration(rawConfiguration); if (c === null) return null;
    need(arguments.length === 2);
    const caps = privateCapabilities(rawCapabilities, c); // Snapshot functions/binding synchronously, before key import await.
    const p = await createLocalControlAccessProfile(rawConfiguration);
    let confirmation = null, stopAttempted = false, busy = false, sealed = false;
    return Object.freeze({
      async fetch(request, ctx) {
        if (arguments.length !== 2 || sealed) return unavailable();
        let reader, readerDone = false, timer, onAbort, signal, abandoned = false, enteredPrivate = false;
        const beganWall = Date.now(), deadline = performance.now() + p.timeoutMs;
        let accessFact;
        function live() {
          need(!abandoned && !signal?.aborted && Date.now() >= beganWall && performance.now() < deadline
            && Date.now() < p.validUntil * 1000 && (!accessFact || Date.now() < accessFact.expiresAt * 1000));
        }
        function cancelBody() { if (reader && !readerDone) { try { Promise.resolve(reader.cancel()).catch(() => {}); } catch {} } }
        const work = async () => {
          need(request instanceof Request && Object.getPrototypeOf(request) === Request.prototype);
          signal = request.signal; live();
          const url = new URL(request.url), headers = request.headers;
          need(request.method === 'POST' && url.origin === p.controlOrigin && ROUTES.includes(url.pathname)
            && request.url === p.controlOrigin + url.pathname && headers.get('origin') === p.controlOrigin
            && headers.get('sec-fetch-site') === 'same-origin' && headers.get('sec-fetch-mode') === 'same-origin'
            && headers.get('sec-fetch-dest') === 'empty' && headers.get('x-registry-control') === '1'
            && headers.get('content-type') === 'application/json');
          for (const k of ['authorization', 'cf-access-client-id', 'cf-access-client-secret', 'content-encoding', 'transfer-encoding']) need(!headers.has(k));
          // Runtime ctx is a HOST trust boundary. Never accept it from a request/body/header/binding parameter or a forwarded boolean.
          // A simulated matching ctx is still NOT proof that real Access authenticated a directly invoked Worker.
          const access = ctx?.access; need(access && access.aud === p.audience && typeof access.getIdentity === 'function');
          const token = headers.get('cf-access-jwt-assertion'); accessFact = await p.verifyToken(token); live();
          const tokenDigest = digest(token), declared = headers.get('content-length');
          need(declared === null || /^(0|[1-9][0-9]{0,2})$/.test(declared) && Number(declared) <= 512);
          need(request.body !== null); reader = request.body.getReader();
          const bytes = new Uint8Array(512); let used = 0;
          try {
            while (true) {
              const part = await reader.read(); live();
              if (part.done) { readerDone = true; break; }
              need(part.value instanceof Uint8Array && part.value.byteLength <= 512 - used);
              bytes.set(part.value, used); used += part.value.byteLength;
            }
          } finally { cancelBody(); try { reader.releaseLock(); } catch {} }
          need(declared === null || Number(declared) === used);
          const parsed = decodeRawJson(bytes.subarray(0, used)); need(parsed.valid);
          const stopping = url.pathname === ROUTES[2];
          const body = data(parsed.value, stopping ? ['confirmation'] : []);
          if (stopping) need(typeof body.confirmation === 'string' && /^[A-Za-z0-9_-]{43}$/.test(body.confirmation)
            && Buffer.from(body.confirmation, 'base64url').toString('base64url') === body.confirmation);
          live(); need(!busy && !sealed); busy = true;
          try {
            const call = async fn => { live(); enteredPrivate = true; const value = await fn(); live(); return value; }; // Exactly zero args; no signal/selector forwarded.
            if (url.pathname === ROUTES[0]) {
              const i = intentReceipt(await call(caps.intentStatus)), s = observationSummary(await call(caps.observationStatus), false);
              need(s.observationCount === 0 || i.phase === 'pending');
              return response({ disposition: 'LOCAL_STATUS', intent: publicIntent(i), observation: s });
            }
            if (url.pathname === ROUTES[1]) {
              need(!stopAttempted); const i = intentReceipt(await call(caps.intentStatus)); need(i.phase === 'staged'); live();
              const nonce = randomBytes(32), createdWall = Date.now();
              confirmation = Object.freeze({ nonce, operationId: i.operationId, tokenDigest, createdWall,
                expiresMono: performance.now() + p.confirmationMs, expiresWall: Math.min(createdWall + p.confirmationMs, accessFact.expiresAt * 1000, p.validUntil * 1000) });
              return response({ disposition: 'LOCAL_STOP_CONFIRMATION', confirmation: nonce.toString('base64url'),
                expiresInMs: Math.max(0, confirmation.expiresWall - createdWall) });
            }
            if (stopping) {
              const original = confirmation;
              need(!stopAttempted && original && tokenDigest === original.tokenDigest && Date.now() >= original.createdWall
                && Date.now() < original.expiresWall && performance.now() < original.expiresMono
                && timingSafeEqual(Buffer.from(body.confirmation, 'base64url'), original.nonce));
              confirmation = null; stopAttempted = true; // Consume BEFORE any fallible private await. No reuse, prepare, replacement op or automatic retry.
              const i = intentReceipt(await call(caps.intentStatus)); need(i.phase === 'staged' && i.operationId === original.operationId);
              const pending = intentReceipt(await call(caps.dispatch)); need(pending.phase === 'pending' && pending.operationId === original.operationId);
              return response({ disposition: 'DISPATCH_UNCONFIRMED', intent: publicIntent(pending) }); // NOT COMMIT/rollback/stop or currentness confirmation.
            }
            const i = intentReceipt(await call(caps.intentStatus)); need(i.phase === 'pending');
            const s = observationSummary(await call(caps.observe), true), after = intentReceipt(await call(caps.intentStatus));
            need(after.phase === 'pending' && after.operationId === i.operationId);
            return response({ disposition: 'LOCAL_ORIGINAL_OBSERVATION', intent: publicIntent(after), observation: s });
          } finally { busy = false; } // Runs when work actually settles, not merely when caller waiting times out.
        };
        try {
          const stopped = new Promise(resolve => {
            const abandon = () => { abandoned = true; if (enteredPrivate) sealed = true; cancelBody(); resolve(unavailable()); };
            onAbort = abandon; timer = setTimeout(abandon, p.timeoutMs);
            // Set up after work starts so signal comes only from the genuine Request. Pre-aborted requests are rejected by live().
          });
          const running = work().catch(() => unavailable());
          signal?.addEventListener('abort', onAbort, { once: true });
          if (signal?.aborted) onAbort();
          return await Promise.race([running, stopped]);
        } catch { return unavailable(); }
        finally { abandoned = true; clearTimeout(timer); signal?.removeEventListener('abort', onAbort); cancelBody(); }
        // Timeout/abort only stops waiting here. Private I/O may complete later; sealed stays closed, no cancellation/rollback claim.
        // Durable pending and cross-runtime no-replay are owned by the unchanged intent journal, NOT this volatile confirmation.
      },
    });
  } catch { bad(); }
}
