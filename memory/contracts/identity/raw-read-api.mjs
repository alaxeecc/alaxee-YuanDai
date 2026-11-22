/** PI-1.11 raw bytes -> existing authenticated, controlled get/search. No listener or persistence. */
import { decodeMemoryRequest, createMemoryRequestDecoder } from '../memory-api/raw-json/request.mjs';
import { validateExchange } from '../memory-api/validate.mjs';
import { createReadApi } from './read-api.mjs';

const failure = (request, code) => ({ api_version: '0.1', request_id: request.request_id, operation: request.operation,
  status: 'error', error: { code, retryable: code === 'UNAVAILABLE' } });

export function createRawReadApi(trustedConfig) {
  // Configuration/connection factories remain host authority, never request fields.
  // Do not expose the parsed entry or accept an injected dispatch/identity callback.
  const readApi = createReadApi(trustedConfig);
  async function dispatchDecoded(decoded, authorization) {
    if (!decoded.valid) return decoded.response;
    const request = decoded.request;
    try {
      if (!['knowledge.get', 'knowledge.search'].includes(request.operation)) return failure(request, 'INVALID_REQUEST');
      // Decoding (including authorization_granted:false) is not authentication.
      // Only the separate transport argument reaches the existing verifier; the
      // current registration/session/Grant is checked there on EVERY dispatch.
      const response = await readApi.dispatch(request, authorization);
      if (!validateExchange(request, response).valid) return failure(request, 'INTEGRITY_ERROR');
      return response;
    } catch { return failure(request, 'UNAVAILABLE'); }
  }
  return Object.freeze({
    dispatch(bytes, authorization) { return dispatchDecoded(decodeMemoryRequest(bytes), authorization); },
    createBody() {
      const decoder = createMemoryRequestDecoder();
      return Object.freeze({
        write(chunk) { return decoder.write(chunk); },
        // Host attests complete, verified EOF. finish consumes the decoder
        // synchronously BEFORE the first await, including failed authentication.
        // Credentials are supplied now, not cached while an untrusted body arrives.
        finish(authorization) { return dispatchDecoded(decoder.finish(), authorization); },
        abort() { return decoder.abort(); },
      });
    },
  });
}
