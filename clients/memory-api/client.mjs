/** Node.js API 0.1 caller. No enrollment, token storage, database access or automatic retries. */
import { manifest, validateRequest, validateResponse, validateExchange } from '../../contracts/memory-api/validate.mjs';
import { RESPONSE_LIMITS, createResponseJsonDecoder } from '../../contracts/memory-api/raw-json/decode.mjs';

// One shared strict parser, with a fixed response profile. Request validation remains 256 KiB.
// Receiving 1 MiB never relaxes EOF, lexical, structural, DTO or authorization requirements.
export const CLIENT_LIMITS = Object.freeze({
  request_bytes: manifest.transport.request_bytes_max,
  response_bytes: RESPONSE_LIMITS.raw_bytes,
  timeout_ms: 30000,
  timeout_ms_max: 60000,
});

const localCodes = new Set(['INVALID_CONFIGURATION', 'INVALID_REQUEST', 'INVALID_ACCESS_TOKEN', 'INVALID_OPTIONS',
  'ABORTED', 'DEADLINE_EXCEEDED', 'TRANSPORT_ERROR', 'INVALID_RESPONSE', 'RESPONSE_TOO_LARGE']);
export class MemoryApiClientError extends Error {
  constructor(code, submission = 'not_sent') {
    super(localCodes.has(code) ? code : 'TRANSPORT_ERROR');
    this.name = 'MemoryApiClientError';
    this.code = this.message;
    this.submission = submission === 'unconfirmed' ? 'unconfirmed' : 'not_sent';
    // No cause, URL, token, request/response body, remote exception text or fabricated API envelope.
  }
}
const fault = (code, submission) => new MemoryApiClientError(code, submission);
function dataOptions(value, allowed) {
  try {
    return value !== null && typeof value === 'object' && Object.getPrototypeOf(value) === Object.prototype
      && Reflect.ownKeys(value).every(key => typeof key === 'string' && allowed.includes(key)
        && Object.hasOwn(Object.getOwnPropertyDescriptor(value, key), 'value'));
  } catch { return false; }
}

function endpointFor(origin) {
  try {
    const url = new URL(origin);
    if (typeof origin !== 'string' || url.protocol !== 'https:' || url.origin !== origin
      || url.pathname !== '/' || url.search || url.hash || url.username || url.password) throw null;
    return origin + manifest.transport.path;
  } catch { throw fault('INVALID_CONFIGURATION'); }
}

/** Configuration is trusted application configuration, never an endpoint/headers object from model output. */
export function createMemoryApiClient(configuration) {
  if (!dataOptions(configuration, ['origin', 'fetchImpl', 'timeoutMs'])) {
    throw fault('INVALID_CONFIGURATION');
  }
  const { origin, fetchImpl = globalThis.fetch, timeoutMs = CLIENT_LIMITS.timeout_ms } = configuration;
  const endpoint = endpointFor(origin);
  if (typeof fetchImpl !== 'function' || !Number.isSafeInteger(timeoutMs) || timeoutMs < 1
    || timeoutMs > CLIENT_LIMITS.timeout_ms_max) throw fault('INVALID_CONFIGURATION');

  return Object.freeze({
    /** All eleven request shapes are supported; the server still decides implemented operations and authorization. */
    async dispatch(input, options) {
      let request, body;
      try {
        if (!validateRequest(input).valid) throw null;
        request = structuredClone(input); // Snapshot before any asynchronous transport work.
        body = JSON.stringify(request);
      } catch { throw fault('INVALID_REQUEST'); }
      if (!dataOptions(options, ['accessToken', 'signal'])) throw fault('INVALID_OPTIONS');
      let accessToken = options.accessToken;
      // This is only a safe Bearer transport shape, NOT JWT verification or current-session authorization.
      if (typeof accessToken !== 'string' || accessToken.length > 8192
        || !/^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/.test(accessToken)) throw fault('INVALID_ACCESS_TOKEN');
      const { signal } = options;
      if (signal !== undefined && !(signal instanceof AbortSignal)) throw fault('INVALID_OPTIONS');
      if (signal?.aborted) throw fault('ABORTED');

      const controller = new AbortController();
      const deadline = performance.now() + timeoutMs;
      let submission = 'not_sent', response, reader, timer, stoppedCode, rejectStopped;
      const stopped = new Promise((_, reject) => { rejectStopped = reject; });
      // A synchronous deadline check may reject before the first race has been attached.
      stopped.catch(() => {});
      const stop = code => {
        if (stoppedCode) return;
        stoppedCode = code;
        rejectStopped(fault(code, submission));
        controller.abort(); // Suppresses local work; never proves remote rollback/cancellation.
      };
      const onAbort = () => stop('ABORTED');
      const check = () => {
        if (signal?.aborted) stop('ABORTED');
        if (performance.now() >= deadline) stop('DEADLINE_EXCEEDED');
        if (stoppedCode) throw fault(stoppedCode, submission);
      };
      const decoder = createResponseJsonDecoder();
      const cancel = stream => {
        try { Promise.resolve(stream.cancel()).catch(() => {}); } catch { /* No remote text in errors. */ }
      };
      signal?.addEventListener('abort', onAbort, { once: true });
      timer = setTimeout(() => stop('DEADLINE_EXCEEDED'), timeoutMs);
      try {
        check();
        const fetching = Promise.resolve().then(() => {
          check();
          submission = 'unconfirmed'; // Once fetch is invoked, a local failure cannot establish non-execution.
          return fetchImpl(endpoint, {
            method: manifest.transport.method,
            headers: {
              'Content-Type': manifest.transport.content_type,
              Accept: manifest.transport.content_type,
              'Content-Length': String(Buffer.byteLength(body, 'utf8')),
              'Accept-Encoding': 'identity',
              Authorization: `Bearer ${accessToken}`,
            },
            body,
            redirect: 'error',
            credentials: 'omit',
            cache: 'no-store',
            referrerPolicy: 'no-referrer',
            signal: controller.signal,
          });
        }).then(value => {
          if (stoppedCode) {
            if (value instanceof Response && value.body) cancel(value.body);
            throw fault(stoppedCode, submission);
          }
          return value;
        });
        response = await Promise.race([fetching, stopped]);
        accessToken = undefined;
        check();
        if (!(response instanceof Response)) throw fault('INVALID_RESPONSE', submission);
        // Native fetch honors redirect:error; also refuse a violating injected transport's final URL.
        if (response.url !== endpoint || response.redirected || ['error', 'opaque', 'opaqueredirect'].includes(response.type)) {
          throw fault('INVALID_RESPONSE', submission);
        }
        if (!response.body) throw fault('INVALID_RESPONSE', submission);
        reader = response.body.getReader();
        const type = response.headers.get('content-type');
        if (!/^application\/json(?:;\s*charset=utf-8)?$/i.test(type ?? '')
          || response.headers.has('content-encoding')
          || !(response.headers.get('cache-control') ?? '').split(',').some(value => value.trim().toLowerCase() === 'no-store')) {
          throw fault('INVALID_RESPONSE', submission);
        }
        const declared = response.headers.get('content-length');
        if (declared !== null && (!/^[1-9][0-9]{0,6}$/.test(declared) || Number(declared) > CLIENT_LIMITS.response_bytes)) {
          throw fault(/^\d+$/.test(declared) && Number(declared) > CLIENT_LIMITS.response_bytes
            ? 'RESPONSE_TOO_LARGE' : 'INVALID_RESPONSE', submission);
        }
        let received = 0;
        for (;;) {
          const part = await Promise.race([reader.read(), stopped]);
          check();
          if (part.done) break;
          const chunk = part.value;
          const collected = decoder.write(chunk);
          if (!collected.valid) throw fault(collected.code === 'RAW_BYTES_EXCEEDED' ? 'RESPONSE_TOO_LARGE' : 'INVALID_RESPONSE', submission);
          received += chunk.byteLength;
        }
        if (declared !== null && received !== Number(declared)) throw fault('INVALID_RESPONSE', submission);
        const decoded = decoder.finish();
        if (!decoded.valid || !validateResponse(decoded.value).valid) throw fault('INVALID_RESPONSE', submission);
        const reply = decoded.value;
        const uncorrelated = reply.status === 'error' && reply.request_id === null && reply.operation === null;
        if (!uncorrelated && !validateExchange(request, reply).valid) throw fault('INVALID_RESPONSE', submission);
        const status = reply.status === 'ok' ? manifest.operations[request.operation].success_http_status
          : manifest.error_http_status[reply.error.code];
        if (response.status !== status) throw fault('INVALID_RESPONSE', submission);
        check();
        return reply; // A validated service reply, not independent proof of persistence or authorization.
      } catch (error) {
        throw fault(stoppedCode ?? (error instanceof MemoryApiClientError ? error.code : 'TRANSPORT_ERROR'), submission);
      } finally {
        clearTimeout(timer);
        signal?.removeEventListener('abort', onAbort);
        decoder.abort();
        controller.abort();
        if (reader) {
          cancel(reader);
          try { reader.releaseLock(); } catch { /* An uncooperative injected stream may still be pending. */ }
        } else if (response instanceof Response && response.body) cancel(response.body);
        accessToken = undefined;
      }
    },
  });
}
