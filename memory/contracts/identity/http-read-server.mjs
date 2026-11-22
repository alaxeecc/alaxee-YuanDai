/** PI-1.12 restricted HTTP/1.1 adapter. Factory only: never listens, enrolls or persists by itself. */
import assert from 'node:assert/strict';
import { createRawReadApi } from './raw-read-api.mjs';
import { RESTRICTED_HTTP_PROFILE, createRestrictedHttpServer } from './restricted-http-host.mjs';

// Framing, deadlines, admission and the output gate now live in the shared restricted core.
// This wrapper keeps the original policy validation, defaults and raw-read binding unchanged.
export const HTTP_LIMITS = Object.freeze({ header_bytes: RESTRICTED_HTTP_PROFILE.header_bytes, header_pairs: RESTRICTED_HTTP_PROFILE.header_pairs,
  max_connections: 8, max_in_flight: 8, headers_timeout_ms: 5000, receive_timeout_ms: 10000,
  work_timeout_ms: 15000, send_timeout_ms: 5000 });

/** trustedConfig is the unchanged raw-read API configuration. policy is trusted host configuration, not request JSON. */
export function createReadHttpServer(trustedConfig, policy = {}) {
  assert(policy && Object.getPrototypeOf(policy) === Object.prototype, 'TRUSTED_HTTP_POLICY_REQUIRED');
  const allowed = ['authority', 'maxConnections', 'maxInFlight', 'headersTimeoutMs', 'receiveTimeoutMs', 'workTimeoutMs', 'sendTimeoutMs'];
  assert(Object.keys(policy).every(k => allowed.includes(k)), 'UNKNOWN_HTTP_POLICY');
  const { authority, maxConnections = HTTP_LIMITS.max_connections, maxInFlight = HTTP_LIMITS.max_in_flight,
    headersTimeoutMs = HTTP_LIMITS.headers_timeout_ms, receiveTimeoutMs = HTTP_LIMITS.receive_timeout_ms,
    workTimeoutMs = HTTP_LIMITS.work_timeout_ms, sendTimeoutMs = HTTP_LIMITS.send_timeout_ms } = policy;
  assert(typeof authority === 'string' && authority.length <= 255 && /^[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?(?::[1-9][0-9]{0,4})?$/.test(authority), 'EXPLICIT_HTTP_AUTHORITY_REQUIRED');
  for (const value of [maxConnections, maxInFlight]) assert(Number.isSafeInteger(value) && value >= 1 && value <= 32, 'INVALID_HTTP_CAPACITY');
  for (const value of [headersTimeoutMs, receiveTimeoutMs, workTimeoutMs, sendTimeoutMs]) {
    assert(Number.isSafeInteger(value) && value >= 1 && value <= 60000, 'INVALID_HTTP_DEADLINE');
  }
  const api = createRawReadApi(trustedConfig);
  // The raw-read collector's finish(authorization) ignores the extra local signal argument.
  return createRestrictedHttpServer({ createBody: () => api.createBody(), authority, maxConnections, maxInFlight,
    headersTimeoutMs, receiveTimeoutMs, workTimeoutMs, sendTimeoutMs });
}
