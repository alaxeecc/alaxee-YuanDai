/**
 * Restricted HTTP/1.1 host for the existing RPC read backend.
 * Factory only: never listens, discovers configuration, installs, deploys or opens a browser/CORS profile.
 * The trusted host owns TLS, proxy topology, process lifecycle and any listen() call; none is performed here.
 * Framing, deadlines, admission and the output gate are the shared PI-1.12 restricted core.
 */
import { RESTRICTED_HTTP_PROFILE, createRestrictedHttpServer } from '../../contracts/identity/restricted-http-host.mjs';
// Bounded local drain for servers returned below (same shared core); the caller still owns any listener.
export { shutdownRestrictedHttpServer as shutdownReadRpcHttpServer } from '../../contracts/identity/restricted-http-host.mjs';

export const RPC_HTTP_LIMITS = Object.freeze({ header_bytes: RESTRICTED_HTTP_PROFILE.header_bytes, header_pairs: RESTRICTED_HTTP_PROFILE.header_pairs,
  max_connections: 8, max_in_flight: 4, headers_timeout_ms: 5000, receive_timeout_ms: 10000,
  work_timeout_ms: 15000, send_timeout_ms: 5000 });
const own = (o, k) => Object.hasOwn(o, k);
function dataObject(value, allowed, required = []) {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    && [Object.prototype, null].includes(Object.getPrototypeOf(value))
    && Reflect.ownKeys(value).every(key => typeof key === 'string' && allowed.includes(key)
      && own(Object.getOwnPropertyDescriptor(value, key), 'value'))
    && required.every(key => own(value, key));
}
function backendEntry(backend) {
  // Shape check only. It is not provenance: the backend object is trusted host configuration.
  if (backend === null || typeof backend !== 'object' || !Object.isFrozen(backend)) return null;
  const keys = Reflect.ownKeys(backend).sort();
  if (keys.length !== 2 || keys[0] !== 'createBody' || keys[1] !== 'dispatch') return null;
  const entry = Object.getOwnPropertyDescriptor(backend, 'createBody');
  return own(entry, 'value') && typeof entry.value === 'function' ? entry.value : null;
}

/**
 * backend: the frozen object returned by createReadRpcBackend(trustedConfiguration).
 * policy: trusted host configuration, never request JSON. Returns an http.Server that is NOT listening.
 */
export function createReadRpcHttpServer(backend, policy) {
  let createBody, authority, maxConnections, maxInFlight, headersTimeoutMs, receiveTimeoutMs, workTimeoutMs, sendTimeoutMs;
  try {
    createBody = backendEntry(backend);
    if (!createBody || !dataObject(policy, ['authority', 'maxConnections', 'maxInFlight', 'headersTimeoutMs',
      'receiveTimeoutMs', 'workTimeoutMs', 'sendTimeoutMs'], ['authority'])) throw new Error();
    ({ authority, maxConnections = RPC_HTTP_LIMITS.max_connections, maxInFlight = RPC_HTTP_LIMITS.max_in_flight,
      headersTimeoutMs = RPC_HTTP_LIMITS.headers_timeout_ms, receiveTimeoutMs = RPC_HTTP_LIMITS.receive_timeout_ms,
      workTimeoutMs = RPC_HTTP_LIMITS.work_timeout_ms, sendTimeoutMs = RPC_HTTP_LIMITS.send_timeout_ms } = policy);
    if (typeof authority !== 'string' || authority.length > 255
      || !/^[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?(?::[1-9][0-9]{0,4})?$/.test(authority)) throw new Error();
    for (const value of [maxConnections, maxInFlight]) if (!Number.isSafeInteger(value) || value < 1 || value > 32) throw new Error();
    for (const value of [headersTimeoutMs, receiveTimeoutMs, workTimeoutMs, sendTimeoutMs]) {
      if (!Number.isSafeInteger(value) || value < 1 || value > 60000) throw new Error();
    }
  } catch { throw new TypeError('INVALID_RPC_HTTP_CONFIGURATION'); }
  // Bound call: a frozen backend collector factory, invoked once per framed request.
  return createRestrictedHttpServer({ createBody: () => Reflect.apply(createBody, backend, []), authority, maxConnections,
    maxInFlight, headersTimeoutMs, receiveTimeoutMs, workTimeoutMs, sendTimeoutMs });
}
