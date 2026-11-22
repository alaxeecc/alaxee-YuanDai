/**
 * Private Node WRITE-backend boundary for knowledge.propose / knowledge.revise / knowledge.review ONLY.
 * No listener, environment discovery, SQL installation, retry or cloud bootstrap. Disabled by default.
 *
 * Outcome rule (never claim "saved" falsely): only an HTTP 200 whose strict-decoded body validates
 * against the request is returned as ok. That body is produced by the DB function BEFORE its
 * transaction COMMIT; a correct gateway only sends it after COMMIT. Any transport/COMMIT/timeout
 * failure after the single send is UNKNOWN to this process and becomes UNAVAILABLE (retryable:
 * the caller may resend the SAME idempotency_key, which replays the original receipt instead of
 * writing twice). This module itself never resends.
 */
import { PostgrestClient } from '@supabase/postgrest-js';
import { createSupabaseEs256Verifier } from '../../contracts/identity/supabase-es256/verifier.mjs';
import { decodeMemoryRequest, createMemoryRequestDecoder } from '../../contracts/memory-api/raw-json/request.mjs';
import { decodeRawJson, createResponseJsonDecoder } from '../../contracts/memory-api/raw-json/decode.mjs';
import { FINGERPRINT_CONTRACT } from '../../contracts/memory-api/idempotency/fingerprint.mjs';
import { validateExchange } from '../../contracts/memory-api/validate.mjs';
import { RPC_READ_LIMITS } from './rpc-backend.mjs';

// Candidate DB contract (services/memory-api/sql/write-fixture.sql), NOT a deployed/authorized endpoint.
export const RPC_WRITE_PROFILE = Object.freeze({
  id: 'supabase-https-rpc-write.v1-candidate',
  schema: 'pi1_memory_rpc_v1',
  function: 'write_dispatch',
  gateway_role: 'pi1_memory_rpc_gateway_v1',
  path: '/rest/v1/rpc/write_dispatch',
  operations: Object.freeze(['knowledge.propose', 'knowledge.revise', 'knowledge.review']),
});
export const RPC_WRITE_LIMITS = Object.freeze({
  rpc_request_bytes: RPC_READ_LIMITS.rpc_request_bytes + 1024, // + fixed-size fingerprint object.
  response_bytes: 4096, // A write receipt is a few hundred bytes; anything larger is not a receipt.
  timeout_ms: 10000,
  timeout_ms_max: 60000,
  max_in_flight: 4,
});
// PI-1.13 requires an identity argument but includes it in NEITHER digest (it is echoed only). This host does not
// know the Owner/Actor (the DB resolves them from the session), so it passes this explicit all-zero placeholder,
// verifies it was echoed unchanged and DROPS both fields. The DB binds the ledger key to the session's Owner/Actor.
const UNBOUND = '00000000-0000-0000-0000-000000000000';
const FINGERPRINT_FIELDS = ['fingerprint_contract', 'api_version', 'operation', 'key_version', 'key_digest', 'request_digest'];
const own = (o, k) => Object.hasOwn(o, k);
function dataObject(value, allowed, required = allowed) {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    && [Object.prototype, null].includes(Object.getPrototypeOf(value))
    && Reflect.ownKeys(value).every(key => typeof key === 'string' && allowed.includes(key)
      && own(Object.getOwnPropertyDescriptor(value, key), 'value'))
    && required.every(key => own(value, key));
}
class Fault extends Error {
  constructor(code = 'UNAVAILABLE') { super(code); this.code = code; }
}
function failure(request, code) {
  return Object.freeze({ api_version: '0.1', request_id: request?.request_id ?? null,
    operation: request?.operation ?? null, status: 'error',
    error: Object.freeze({ code, retryable: code === 'UNAVAILABLE' }) });
}
const deepFreeze = v => {
  if (v && typeof v === 'object') { for (const x of Object.values(v)) deepFreeze(x); Object.freeze(v); }
  return v;
};
const cancel = stream => {
  try { Promise.resolve(stream.cancel()).catch(() => {}); } catch { /* Never expose upstream text. */ }
};
function endpointFor(origin) {
  const u = new URL(origin);
  if (typeof origin !== 'string' || origin.length > 256 || u.protocol !== 'https:' || u.origin !== origin
    || u.pathname !== '/' || u.port || u.username || u.password || u.search || u.hash) throw new Fault();
  return origin + RPC_WRITE_PROFILE.path;
}
function gatewayTokenShape(token) {
  // ONLY an accidental broad-role guard, not signature/currentness verification.
  if (typeof token !== 'string' || token.length > 8192 || !/^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/.test(token)) return false;
  const parts = token.split('.');
  if (!parts.every(p => Buffer.from(p, 'base64url').toString('base64url') === p)) return false;
  const parsed = decodeRawJson(Buffer.from(parts[1], 'base64url'));
  return parsed.valid && parsed.value !== null && typeof parsed.value === 'object'
    && !Array.isArray(parsed.value) && parsed.value.role === RPC_WRITE_PROFILE.gateway_role;
}
// Receipt semantics beyond the JSON schema/exchange check (which already binds revise record_id/version).
function receiptConsistent(request, data) {
  if (request.operation === 'knowledge.propose') {
    return data.version === 1 && data.outcome === 'created' && data.lifecycle_state === 'candidate';
  }
  if (request.operation === 'knowledge.review') {
    // A review always creates the next revision; confirm -> active, reject -> rejected. No 'unchanged' path.
    return data.record_id === request.body.record_id && data.version === request.body.expected_version + 1
      && (request.body.decision === 'confirm'
        ? data.outcome === 'confirmed' && data.lifecycle_state === 'active'
        : data.outcome === 'rejected' && data.lifecycle_state === 'rejected');
  }
  return data.record_id === request.body.record_id
    && (data.outcome === 'unchanged' || data.lifecycle_state === 'candidate');
}

/**
 * Trusted host configuration only. fingerprinter = the UNCHANGED PI-1.13 createWriteFingerprinter({key_version, hmac_key})
 * built by the host from a Secret binding (never request/model/environment-provided).
 * enabled defaults false; true is NOT cloud/configuration/deployment authorization.
 */
export async function createWriteRpcBackend(configuration) {
  let endpoint, origin, enabled, credentials, fetchImpl, timeoutMs, maxInFlight, verifier, clock, fingerprinter;
  try {
    if (!dataObject(configuration,
      ['origin', 'identity', 'credentials', 'fingerprinter', 'enabled', 'fetchImpl', 'timeoutMs', 'maxInFlight'],
      ['origin', 'identity', 'credentials', 'fingerprinter'])) throw new Fault();
    ({ origin, credentials, fingerprinter, enabled = false, fetchImpl = globalThis.fetch,
      timeoutMs = RPC_WRITE_LIMITS.timeout_ms, maxInFlight = RPC_WRITE_LIMITS.max_in_flight } = configuration);
    endpoint = endpointFor(origin);
    if (typeof enabled !== 'boolean' || typeof credentials !== 'function' || typeof fetchImpl !== 'function'
      || !Object.isFrozen(fingerprinter) || typeof fingerprinter?.fingerprint !== 'function'
      || !Number.isSafeInteger(timeoutMs) || timeoutMs < 1 || timeoutMs > RPC_WRITE_LIMITS.timeout_ms_max
      || !Number.isSafeInteger(maxInFlight) || maxInFlight < 1 || maxInFlight > 16
      || !dataObject(configuration.identity, ['issuer', 'publicJWKS', 'maxTokenLifetimeSeconds', 'clock'],
        ['issuer', 'publicJWKS', 'maxTokenLifetimeSeconds'])
      || configuration.identity.issuer !== origin + '/auth/v1') throw new Fault();
    clock = configuration.identity.clock ?? (() => Math.floor(Date.now() / 1000));
    verifier = await createSupabaseEs256Verifier(configuration.identity);
  } catch { throw new TypeError('INVALID_RPC_CONFIGURATION'); }

  let active = 0;
  async function dispatchDecoded(decoded, authorization, options, started) {
    if (!decoded.valid) return decoded.response;
    const request = decoded.request;
    if (!RPC_WRITE_PROFILE.operations.includes(request.operation)) return failure(request, 'INVALID_REQUEST');
    let signal;
    try {
      if (!dataObject(options, ['signal'], []) || (options.signal !== undefined && !(options.signal instanceof AbortSignal))) throw new Fault();
      signal = options.signal;
    } catch { return failure(request, 'INVALID_REQUEST'); }
    if (!enabled || active >= maxInFlight || signal?.aborted) return failure(request, 'UNAVAILABLE');

    const controller = new AbortController(), deadline = started + timeoutMs;
    let stopped = false, dispatched = false, reader, response, timer, rejectStopped;
    const stoppedPromise = new Promise((_, reject) => { rejectStopped = reject; });
    stoppedPromise.catch(() => {});
    function stop() {
      if (stopped) return;
      stopped = true;
      rejectStopped(new Fault());
      controller.abort(); // A local stop is NEVER proof that the remote write did not COMMIT.
      if (reader) cancel(reader);
    }
    function check() {
      if (signal?.aborted || performance.now() >= deadline) stop();
      if (stopped) throw new Fault();
    }
    function checkIdentity(assertion) {
      const t = clock();
      if (!Number.isSafeInteger(t) || t < assertion.issued_at) throw new Fault();
      if (t >= assertion.expires_at) throw new Fault('UNAUTHENTICATED');
    }
    const onAbort = () => stop();
    signal?.addEventListener('abort', onAbort, { once: true });
    timer = setTimeout(stop, Math.max(1, deadline - performance.now()));
    active++;

    async function execute() {
      let apiKey, gatewayToken;
      const decoder = createResponseJsonDecoder();
      try {
        check();
        const identity = await verifier.verifyAuthorization(authorization);
        check();
        if (identity.status !== 'verified_identity_assertion') throw new Fault('UNAUTHENTICATED');
        const assertion = identity.assertion;
        checkIdentity(assertion);
        // The strict-decoded value re-serializes to bytes that decode to the SAME value, so the
        // digests equal those of the original bytes (both stream and complete-body paths).
        const fp = fingerprinter.fingerprint(Buffer.from(JSON.stringify(request), 'utf8'), { owner_id: UNBOUND, actor_id: UNBOUND });
        if (!fp?.valid || fp.authorization_granted !== false
          || !dataObject(fp.fingerprint, [...FINGERPRINT_FIELDS, 'owner_id', 'actor_id'])
          || fp.fingerprint.owner_id !== UNBOUND || fp.fingerprint.actor_id !== UNBOUND
          || fp.fingerprint.fingerprint_contract !== FINGERPRINT_CONTRACT || fp.fingerprint.operation !== request.operation) throw new Fault();
        const digests = Object.fromEntries(FINGERPRINT_FIELDS.map(k => [k, fp.fingerprint[k]]));
        const supplied = await credentials();
        check(); checkIdentity(assertion);
        if (!dataObject(supplied, ['apiKey', 'gatewayToken'])) throw new Fault();
        ({ apiKey, gatewayToken } = supplied);
        if (typeof apiKey !== 'string' || !/^sb_publishable_[A-Za-z0-9_-]{1,200}$/.test(apiKey)
          || !gatewayTokenShape(gatewayToken)) throw new Fault();
        // Owner/Actor are NOT supplied by this host: the DB binds the ledger key to the session's Owner/Actor.
        const args = { p_profile: RPC_WRITE_PROFILE.id, p_identity: assertion, p_request: request, p_fingerprint: digests };
        const expectedBody = JSON.stringify(args);
        if (Buffer.byteLength(expectedBody) > RPC_WRITE_LIMITS.rpc_request_bytes) throw new Fault('INTEGRITY_ERROR');
        let sent = false, captured;

        const guardedFetch = async (url, init) => {
          check(); checkIdentity(assertion);
          if (sent || url !== endpoint || init?.method !== 'POST' || init.body !== expectedBody
            || init.signal !== controller.signal) throw new Fault();
          const headers = new Headers(init.headers);
          if (headers.get('content-profile') !== RPC_WRITE_PROFILE.schema
            || headers.get('authorization') !== 'Bearer ' + gatewayToken
            || headers.get('apikey') !== apiKey || headers.get('content-type') !== 'application/json'
            || headers.get('accept') !== 'application/json' || headers.has('prefer') || headers.has('x-retry-count')) throw new Fault();
          sent = true; dispatched = true; // At most ONE transport invocation, including an unexpected SDK retry.
          headers.set('Accept-Encoding', 'identity');
          headers.set('Content-Length', String(Buffer.byteLength(expectedBody)));
          response = await fetchImpl(endpoint, { method: 'POST', headers, body: expectedBody,
            signal: controller.signal, redirect: 'error', credentials: 'omit', cache: 'no-store', referrerPolicy: 'no-referrer' });
          check();
          if (!(response instanceof Response) || response.url !== endpoint || response.redirected
            || ['error', 'opaque', 'opaqueredirect'].includes(response.type)) throw new Fault();
          if (response.status !== 200) throw new Fault();
          if (!response.body || !/^application\/json(?:;\s*charset=utf-8)?$/i.test(response.headers.get('content-type') ?? '')
            || response.headers.has('content-encoding') || response.headers.has('set-cookie')
            || response.headers.has('preference-applied')
            || !(response.headers.get('cache-control') ?? '').split(',').some(v => v.trim().toLowerCase() === 'no-store')) {
            throw new Fault('INTEGRITY_ERROR');
          }
          const length = response.headers.get('content-length');
          if (length !== null && (!/^[1-9][0-9]{0,6}$/.test(length) || Number(length) > RPC_WRITE_LIMITS.response_bytes)) {
            throw new Fault('INTEGRITY_ERROR');
          }
          reader = response.body.getReader();
          let received = 0;
          for (;;) {
            const part = await reader.read();
            check();
            if (part.done) break;
            received += part.value.byteLength;
            if (received > RPC_WRITE_LIMITS.response_bytes || !decoder.write(part.value).valid) throw new Fault('INTEGRITY_ERROR');
          }
          if (length !== null && received !== Number(length)) throw new Fault('INTEGRITY_ERROR');
          const value = decoder.finish();
          if (!value.valid || !validateExchange(request, value.value).valid) throw new Fault('INTEGRITY_ERROR');
          if (value.value.status === 'ok' && !receiptConsistent(request, value.value.data)) throw new Fault('INTEGRITY_ERROR');
          captured = value.value;
          return new Response(JSON.stringify(captured), { status: 200, headers: { 'content-type': 'application/json' } });
        };
        const sdk = new PostgrestClient(origin + '/rest/v1', {
          schema: RPC_WRITE_PROFILE.schema, retry: false, fetch: guardedFetch,
          headers: { apikey: apiKey, Authorization: 'Bearer ' + gatewayToken, Accept: 'application/json' },
        });
        const result = await sdk.rpc(RPC_WRITE_PROFILE.function, args, { get: false, head: false })
          .retry(false).abortSignal(controller.signal).throwOnError();
        check(); checkIdentity(assertion);
        if (!sent || !captured || result.status !== 200 || result.error !== null || result.success !== true
          || JSON.stringify(result.data) !== JSON.stringify(captured)) throw new Fault('INTEGRITY_ERROR');
        check();
        return deepFreeze(captured); // A receipt, not proof of current authority or of later durability.
      } finally {
        decoder.abort();
        if (reader) {
          cancel(reader);
          try { reader.releaseLock(); } catch { /* A hostile/uncooperative local stream may remain pending. */ }
        } else if (response instanceof Response && response.body) cancel(response.body);
        apiKey = undefined; gatewayToken = undefined;
      }
    }
    const work = execute().finally(() => { active--; });
    try {
      const result = await Promise.race([work, stoppedPromise]);
      check();
      return result;
    } catch (error) {
      // Codes raised BEFORE the send (auth/config) are definite: nothing was written. After the send,
      // only a returned, validated DB reply is definite. Malformed replies, expiry, timeouts and
      // transport/COMMIT failures leave the outcome UNKNOWN: UNAVAILABLE, never success or a final code.
      return failure(request, !stopped && !dispatched && error instanceof Fault ? error.code : 'UNAVAILABLE');
    } finally {
      clearTimeout(timer);
      signal?.removeEventListener('abort', onAbort);
      controller.abort();
    }
  }
  return Object.freeze({
    async dispatch(bytes, authorization, options = {}) {
      const started = performance.now();
      const decoded = decodeMemoryRequest(bytes);
      return dispatchDecoded(decoded, authorization, options, started);
    },
    createBody() {
      const decoder = createMemoryRequestDecoder();
      return Object.freeze({
        write(chunk) { return decoder.write(chunk); },
        finish(authorization, options = {}) {
          const started = performance.now();
          const decoded = decoder.finish();
          return dispatchDecoded(decoded, authorization, options, started);
        },
        abort() { return decoder.abort(); },
      });
    },
  });
}
