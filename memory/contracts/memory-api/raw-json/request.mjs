/** API 0.1 pre-authentication request decoding; deliberately no dispatch hook. */
import { validateRequest } from '../validate.mjs';
import { decodeRawJson, createRawJsonDecoder } from './decode.mjs';

// Every pre-acceptance failure is uncorrelated. Never reflect a field from a
// malformed, duplicate-keyed, partially read or unsupported request.
function reject(diagnostic, code = 'INVALID_REQUEST') {
  return Object.freeze({ valid: false, diagnostic, authorization_granted: false,
    http_status: code === 'UNAVAILABLE' ? 503 : 400,
    response: Object.freeze({ api_version: '0.1', request_id: null, operation: null, status: 'error',
      error: Object.freeze({ code, retryable: code === 'UNAVAILABLE' }) }) });
}
function requestResult(decoded) {
  if (!decoded.valid) return reject(decoded.code, decoded.code === 'DECODE_UNAVAILABLE' ? 'UNAVAILABLE' : 'INVALID_REQUEST');
  try {
    const request = decoded.value;
    if (request && !Array.isArray(request) && typeof request === 'object' && Object.hasOwn(request, 'api_version')
      && typeof request.api_version === 'string' && request.api_version !== '0.1') {
      // Report unsupported version only for an otherwise valid 0.1 envelope.
      // Other shapes/unknown operations still fail without trusting correlation.
      const shape = validateRequest({ ...request, api_version: '0.1' });
      return shape.valid ? reject('UNSUPPORTED_VERSION', 'UNSUPPORTED_VERSION') : reject(shape.code);
    }
    const checked = validateRequest(request);
    if (!checked.valid) return reject(checked.code);
    return Object.freeze({ valid: true, request, authorization_granted: false });
  } catch { return reject('VALIDATION_UNAVAILABLE', 'UNAVAILABLE'); }
}

export const decodeMemoryRequest = input => requestResult(decodeRawJson(input));
export function createMemoryRequestDecoder() {
  const decoder = createRawJsonDecoder();
  return Object.freeze({
    write(chunk) { const result = decoder.write(chunk); return result.valid ? result : requestResult(result); },
    finish() { return requestResult(decoder.finish()); },
    abort() { return requestResult(decoder.abort()); },
  });
}
