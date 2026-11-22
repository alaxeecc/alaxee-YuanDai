/**
 * Private Node RECALL-backend boundary (knowledge.get / knowledge.search only). No listener, environment discovery,
 * SQL installation or cloud bootstrap. Derived from rpc-backend.mjs with the SAME transport guards; it differs only in
 * its RPC profile and in allowing an explicit active/candidate state filter (product direction: what the user said is
 * recallable before review). It never accepts any other state and refuses a candidate that is not the user's own words.
 * The ordinary read backend (rpc-backend.mjs) is unchanged and still serves active records only.
 */
import { PostgrestClient } from '@supabase/postgrest-js';
import { createSupabaseEs256Verifier } from '../../contracts/identity/supabase-es256/verifier.mjs';
import { decodeMemoryRequest, createMemoryRequestDecoder } from '../../contracts/memory-api/raw-json/request.mjs';
import { decodeRawJson, RESPONSE_LIMITS, createResponseJsonDecoder } from '../../contracts/memory-api/raw-json/decode.mjs';
import { manifest, validateExchange } from '../../contracts/memory-api/validate.mjs';

// Candidate DB contract, NOT an assertion that these roles/functions exist or have been authorized.
export const RPC_RECALL_PROFILE = Object.freeze({
  id: 'supabase-https-rpc-recall.v1-candidate',
  schema: 'pi1_memory_rpc_v1',
  function: 'recall_dispatch',
  gateway_role: 'pi1_memory_rpc_gateway_v1',
  path: '/rest/v1/rpc/recall_dispatch',
  operations: Object.freeze(['knowledge.get', 'knowledge.search']),
  states: Object.freeze(['active', 'candidate']),
});
export const RPC_RECALL_LIMITS = Object.freeze({
  request_bytes: manifest.transport.request_bytes_max,
  rpc_request_bytes: manifest.transport.request_bytes_max + 4096,
  response_bytes: RESPONSE_LIMITS.raw_bytes, // Fixed 1 MiB; request and gateway-token decoders remain 256 KiB.
  timeout_ms: 10000,
  timeout_ms_max: 60000,
  max_in_flight: 4,
});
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
const cancel = stream => {
  try { Promise.resolve(stream.cancel()).catch(() => {}); } catch { /* Never expose upstream text. */ }
};
function endpointFor(origin) {
  const u = new URL(origin);
  if (typeof origin !== 'string' || origin.length > 256 || u.protocol !== 'https:' || u.origin !== origin
    || u.pathname !== '/' || u.port || u.username || u.password || u.search || u.hash) throw new Fault();
  return origin + RPC_RECALL_PROFILE.path;
}
function gatewayTokenShape(token) {
  // This is ONLY an accidental broad-role guard, not signature/currentness verification.
  if (typeof token !== 'string' || token.length > 8192 || !/^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/.test(token)) return false;
  const parts = token.split('.');
  if (!parts.every(p => Buffer.from(p, 'base64url').toString('base64url') === p)) return false;
  const parsed = decodeRawJson(Buffer.from(parts[1], 'base64url'));
  return parsed.valid && parsed.value !== null && typeof parsed.value === 'object'
    && !Array.isArray(parsed.value) && parsed.value.role === RPC_RECALL_PROFILE.gateway_role;
}

/**
 * Trusted host configuration only. identity is the existing static public-JWKS profile.
 * credentials() is a host Secret binding adapter, never request/model-provided configuration.
 * enabled defaults false; true here is NOT cloud/configuration/deployment authorization.
 */
export async function createRecallRpcBackend(configuration) {
  let endpoint, origin, enabled, credentials, fetchImpl, timeoutMs, maxInFlight, verifier, clock;
  try {
    if (!dataObject(configuration,
      ['origin', 'identity', 'credentials', 'enabled', 'fetchImpl', 'timeoutMs', 'maxInFlight'],
      ['origin', 'identity', 'credentials'])) throw new Fault();
    ({ origin, credentials, enabled = false, fetchImpl = globalThis.fetch,
      timeoutMs = RPC_RECALL_LIMITS.timeout_ms, maxInFlight = RPC_RECALL_LIMITS.max_in_flight } = configuration);
    endpoint = endpointFor(origin);
    if (typeof enabled !== 'boolean' || typeof credentials !== 'function' || typeof fetchImpl !== 'function'
      || !Number.isSafeInteger(timeoutMs) || timeoutMs < 1 || timeoutMs > RPC_RECALL_LIMITS.timeout_ms_max
      || !Number.isSafeInteger(maxInFlight) || maxInFlight < 1 || maxInFlight > 16
      || !dataObject(configuration.identity, ['issuer', 'publicJWKS', 'maxTokenLifetimeSeconds', 'clock'],
        ['issuer', 'publicJWKS', 'maxTokenLifetimeSeconds'])
      || configuration.identity.issuer !== origin + '/auth/v1') throw new Fault();
    clock = configuration.identity.clock ?? (() => Math.floor(Date.now() / 1000));
    // The existing factory snapshots public keys before its first await; config cannot replace them later.
    verifier = await createSupabaseEs256Verifier(configuration.identity);
  } catch { throw new TypeError('INVALID_RPC_CONFIGURATION'); }

  let active = 0;
  // One private execution path and one capacity counter for complete and chunked requests.
  async function dispatchDecoded(decoded, authorization, options, started) {
    if (!decoded.valid) return decoded.response;
    const request = decoded.request;
    if (!RPC_RECALL_PROFILE.operations.includes(request.operation)) return failure(request, 'INVALID_REQUEST');
    let signal;
    try {
      if (!dataObject(options, ['signal'], []) || (options.signal !== undefined && !(options.signal instanceof AbortSignal))) throw new Fault();
      signal = options.signal;
    } catch { return failure(request, 'INVALID_REQUEST'); }
    if (!enabled || active >= maxInFlight || signal?.aborted) return failure(request, 'UNAVAILABLE');

    const controller = new AbortController(), deadline = started + timeoutMs;
    let stopped = false, reader, response, timer, rejectStopped;
    const stoppedPromise = new Promise((_, reject) => { rejectStopped = reject; });
    stoppedPromise.catch(() => {});
    function stop() {
      if (stopped) return;
      stopped = true;
      rejectStopped(new Fault());
      controller.abort(); // A local stop is NEVER proof of remote SQL cancellation/rollback.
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
        const assertion = identity.assertion; // Assertion only; no authorization_granted:true is invented.
        checkIdentity(assertion);
        if (request.operation === 'knowledge.search') {
          const states = request.body.filter.states ?? ['active'];
          // Only active and candidate may be recalled; anything else is refused before the single send.
          if (!states.every(state => RPC_RECALL_PROFILE.states.includes(state))) throw new Fault('FORBIDDEN');
        }
        const supplied = await credentials();
        check(); checkIdentity(assertion);
        if (!dataObject(supplied, ['apiKey', 'gatewayToken'])) throw new Fault();
        ({ apiKey, gatewayToken } = supplied);
        // A publishable routing key is not authority. Never substitute a project admin/service key.
        if (typeof apiKey !== 'string' || !/^sb_publishable_[A-Za-z0-9_-]{1,200}$/.test(apiKey)
          || !gatewayTokenShape(gatewayToken)) throw new Fault();
        const args = { p_profile: RPC_RECALL_PROFILE.id, p_identity: assertion, p_request: request };
        const expectedBody = JSON.stringify(args);
        if (Buffer.byteLength(expectedBody) > RPC_RECALL_LIMITS.rpc_request_bytes) throw new Fault('INTEGRITY_ERROR');
        let sent = false, captured;

        const guardedFetch = async (url, init) => {
          check(); checkIdentity(assertion);
          if (sent || url !== endpoint || init?.method !== 'POST' || init.body !== expectedBody
            || init.signal !== controller.signal) throw new Fault();
          const headers = new Headers(init.headers);
          if (headers.get('content-profile') !== RPC_RECALL_PROFILE.schema
            || headers.get('authorization') !== 'Bearer ' + gatewayToken
            || headers.get('apikey') !== apiKey || headers.get('content-type') !== 'application/json'
            || headers.get('accept') !== 'application/json' || headers.has('prefer') || headers.has('x-retry-count')) throw new Fault();
          sent = true; // At most one transport invocation, including an unexpected SDK retry.
          headers.set('Accept-Encoding', 'identity');
          headers.set('Content-Length', String(Buffer.byteLength(expectedBody)));
          response = await fetchImpl(endpoint, { method: 'POST', headers, body: expectedBody,
            signal: controller.signal, redirect: 'error', credentials: 'omit', cache: 'no-store', referrerPolicy: 'no-referrer' });
          check();
          if (!(response instanceof Response) || response.url !== endpoint || response.redirected
            || ['error', 'opaque', 'opaqueredirect'].includes(response.type)) throw new Fault();
          // Reject BEFORE SDK 404 normalization or permissive parsing; a missing RPC is not NOT_FOUND.
          if (response.status !== 200) throw new Fault();
          if (!response.body || !/^application\/json(?:;\s*charset=utf-8)?$/i.test(response.headers.get('content-type') ?? '')
            || response.headers.has('content-encoding') || response.headers.has('set-cookie')
            || response.headers.has('preference-applied')
            || !(response.headers.get('cache-control') ?? '').split(',').some(v => v.trim().toLowerCase() === 'no-store')) {
            throw new Fault('INTEGRITY_ERROR');
          }
          const length = response.headers.get('content-length');
          if (length !== null && (!/^[1-9][0-9]{0,6}$/.test(length) || Number(length) > RPC_RECALL_LIMITS.response_bytes)) {
            throw new Fault('INTEGRITY_ERROR');
          }
          reader = response.body.getReader();
          let received = 0;
          for (;;) {
            const part = await reader.read();
            check();
            if (part.done) break;
            if (!decoder.write(part.value).valid) throw new Fault('INTEGRITY_ERROR');
            received += part.value.byteLength;
          }
          if (length !== null && received !== Number(length)) throw new Fault('INTEGRITY_ERROR');
          const value = decoder.finish();
          if (!value.valid || !validateExchange(request, value.value).valid) throw new Fault('INTEGRITY_ERROR');
          captured = value.value;
          // The SDK sees ONLY bounded, strict-decoded, canonical JSON, not the original unbounded stream.
          return new Response(JSON.stringify(captured), { status: 200, headers: { 'content-type': 'application/json' } });
        };
        const sdk = new PostgrestClient(origin + '/rest/v1', {
          schema: RPC_RECALL_PROFILE.schema, retry: false, fetch: guardedFetch,
          headers: { apikey: apiKey, Authorization: 'Bearer ' + gatewayToken, Accept: 'application/json' },
        });
        const result = await sdk.rpc(RPC_RECALL_PROFILE.function, args, { get: false, head: false })
          .retry(false).abortSignal(controller.signal).throwOnError();
        check(); checkIdentity(assertion);
        if (!sent || !captured || result.status !== 200 || result.error !== null || result.success !== true
          || JSON.stringify(result.data) !== JSON.stringify(captured)) throw new Fault('INTEGRITY_ERROR');
        if (captured.status === 'ok') {
          const items = request.operation === 'knowledge.get' ? [captured.data.item] : captured.data.items;
          // Preserve the existing read profile: never remove unsupported provenance to manufacture success.
          if (items.some(item => item.source_refs.length || item.evidence_refs.length || item.verification_at !== null)) throw new Fault();
          // Second line of defence: a candidate is only ever the user's own stated words, never a guess.
          if (items.some(item => !(item.lifecycle_state === 'active'
            || (item.lifecycle_state === 'candidate' && item.assertion_basis === 'user_stated')))) throw new Fault('INTEGRITY_ERROR');
        }
        check(); checkIdentity(assertion);
        return captured; // Trusts the FUTURE DB authority; no current DB implementation is claimed here.
      } finally {
        decoder.abort();
        if (reader) {
          cancel(reader);
          try { reader.releaseLock(); } catch { /* A hostile/uncooperative local stream may remain pending. */ }
        } else if (response instanceof Response && response.body) cancel(response.body);
        apiKey = undefined; gatewayToken = undefined;
      }
    }
    // Do not release local work capacity merely because the caller timed out. The actual local
    // execution promise must settle. This is not a remote COMMIT/drain or cross-process guarantee.
    const work = execute().finally(() => { active--; });
    try {
      const result = await Promise.race([work, stoppedPromise]);
      check();
      return result;
    } catch (error) {
      return failure(request, !stopped && error instanceof Fault ? error.code : 'UNAVAILABLE');
    } finally {
      clearTimeout(timer);
      signal?.removeEventListener('abort', onAbort);
      controller.abort();
    }
  }
  return Object.freeze({
    /** Host supplies a COMPLETE body, not an HTTP prefix. This method does not attest network framing. */
    async dispatch(bytes, authorization, options = {}) {
      const started = performance.now();
      const decoded = decodeMemoryRequest(bytes); // Copies/finalizes before any await.
      return dispatchDecoded(decoded, authorization, options, started);
    },
    /** Collection only. The host must verify framing/EOF and bound receive time, connections and collectors. */
    createBody() {
      const decoder = createMemoryRequestDecoder();
      return Object.freeze({
        write(chunk) { return decoder.write(chunk); },
        finish(authorization, options = {}) {
          const started = performance.now();
          // Consume once synchronously, before authentication, credentials or SDK work.
          // Authorization is supplied at EOF, never retained while bytes arrive.
          const decoded = decoder.finish();
          return dispatchDecoded(decoded, authorization, options, started);
        },
        abort() { return decoder.abort(); },
      });
    },
  });
}
