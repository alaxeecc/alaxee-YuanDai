/**
 * Shared restricted HTTP/1.1 host core (the PI-1.12 profile). Factory only: never listens, enrolls,
 * persists, discovers configuration or deploys. Callers validate trusted configuration and supply the
 * per-request collector factory; this core owns raw framing, deadlines, admission and the output gate.
 */
import http from 'node:http';
import { performance } from 'node:perf_hooks';
import { manifest, validateResponse } from '../memory-api/validate.mjs';

export const RESTRICTED_HTTP_PROFILE = Object.freeze({ header_bytes: 16384, header_pairs: 32, shutdown_grace_max_ms: 60000 });
const controls = new WeakMap(); // server -> private shutdown control; only servers built by this core have one.
/**
 * Bounded local drain of a server built by createRestrictedHttpServer. Never listens or closes a caller's
 * listener (the caller owns listen()/close()). From the call on: new connections are destroyed without bytes,
 * connections still sending headers are dropped, requests not yet dispatched get the fixed retryable
 * UNAVAILABLE (they never reached the backend), and dispatched work keeps its own deadlines until graceMs.
 * At graceMs remaining connections are dropped and local signals aborted. Resolves once every connection has
 * closed and either all host work has settled (drained: true) or the grace has expired (drained: false).
 * unsettled_work counts host work whose finish() had not settled; that is NOT proof of remote cancellation.
 * Idempotent: later calls return the first promise.
 */
export function shutdownRestrictedHttpServer(server, graceMs) {
  const control = (server !== null && typeof server === 'object') ? controls.get(server) : undefined;
  if (!control) return Promise.reject(new TypeError('NOT_A_RESTRICTED_HTTP_SERVER'));
  return control(graceMs);
}
const failure = code => ({ api_version: '0.1', request_id: null, operation: null, status: 'error',
  error: { code, retryable: ['UNAVAILABLE', 'BUSY'].includes(code) } });
const fixed = Object.fromEntries(['INVALID_REQUEST', 'BUSY', 'UNAVAILABLE', 'INTEGRITY_ERROR'].map(code =>
  [code, Object.freeze({ status: manifest.error_http_status[code], bytes: Buffer.from(JSON.stringify(failure(code))) })]));
function encoded(response) {
  if (!validateResponse(response).valid) return fixed.INTEGRITY_ERROR;
  const bytes = Buffer.from(JSON.stringify(response), 'utf8');
  if (bytes.length > manifest.transport.response_bytes_max) return fixed.INTEGRITY_ERROR;
  return { bytes, status: response.status === 'ok' ? manifest.operations[response.operation].success_http_status
    : manifest.error_http_status[response.error.code] };
}
function headers(wire) {
  return { 'Content-Type': 'application/json; charset=utf-8', 'Content-Length': String(wire.bytes.length),
    'Cache-Control': 'no-store', Pragma: 'no-cache', 'X-Content-Type-Options': 'nosniff', Connection: 'close',
    ...(wire.status === 401 ? { 'WWW-Authenticate': 'Bearer' } : {}) };
}
function requestHeaders(req, authority) {
  if (req.httpVersion !== '1.1' || req.method !== manifest.transport.method || req.url !== manifest.transport.path
    || req.rawHeaders.length > RESTRICTED_HTTP_PROFILE.header_pairs * 2) return null;
  const values = new Map();
  for (let i = 0; i < req.rawHeaders.length; i += 2) {
    const name = req.rawHeaders[i].toLowerCase();
    if (values.has(name)) return null; // Never use Node's joined/discarded duplicate identity or framing headers.
    values.set(name, req.rawHeaders[i + 1]);
  }
  if (values.get('host')?.toLowerCase() !== authority) return null;
  for (const name of ['transfer-encoding', 'content-encoding', 'trailer', 'te', 'expect', 'upgrade',
    'origin', 'cookie', 'proxy-authorization', 'proxy-connection']) if (values.has(name)) return null;
  if (!['application/json', 'application/json; charset=utf-8'].includes(values.get('content-type')?.toLowerCase())) return null;
  const length = values.get('content-length');
  if (typeof length !== 'string' || !/^[1-9][0-9]{0,5}$/.test(length) || Number(length) > manifest.transport.request_bytes_max) return null;
  if (values.has('connection') && !['close', 'keep-alive'].includes(values.get('connection').toLowerCase())) return null;
  return { length: Number(length), authorization: values.get('authorization') };
}

/**
 * options are already-validated trusted host values: { createBody, authority, maxConnections, maxInFlight,
 * headersTimeoutMs, receiveTimeoutMs, workTimeoutMs, sendTimeoutMs }. createBody() returns a single-use
 * collector with write(chunk) / finish(authorization, { signal }) / abort(). Returns a non-listening http.Server.
 */
export function createRestrictedHttpServer(options) {
  const { createBody, authority, maxConnections, maxInFlight, headersTimeoutMs, receiveTimeoutMs, workTimeoutMs, sendTimeoutMs } = options;
  if (typeof createBody !== 'function' || typeof authority !== 'string'
    || ![maxConnections, maxInFlight, headersTimeoutMs, receiveTimeoutMs, workTimeoutMs, sendTimeoutMs].every(v => Number.isSafeInteger(v) && v >= 1)) {
    throw new TypeError('INVALID_RESTRICTED_HTTP_OPTIONS'); // Defensive only; callers own policy validation.
  }
  const sockets = new Map();
  let inFlight = 0, draining = null;
  // Node's independent 408/automatic Continue paths are disabled; every accepted connection uses our absolute deadlines.
  // No TLS, proxy identity, cookie authentication, browser/CORS profile, transfer coding, decompression or keep-alive.
  const server = new http.Server({ maxHeaderSize: RESTRICTED_HTTP_PROFILE.header_bytes, insecureHTTPParser: false,
    // Host is enforced below, so a missing header gets the same fixed DTO, not Node's automatic empty 400.
    requireHostHeader: false, requestTimeout: 0, headersTimeout: 0, keepAliveTimeout: 1 }, onRequest);
  server.maxHeadersCount = 0; // Inspect the complete size-bounded raw list, never a silently truncated map.
  function settleShutdown() {
    if (!draining || draining.done || sockets.size !== 0 || (inFlight !== 0 && !draining.expired)) return;
    draining.done = true; clearTimeout(draining.timer);
    draining.resolve(Object.freeze({ drained: !draining.expired, abandoned_connections: draining.abandoned, unsettled_work: inFlight }));
  }
  controls.set(server, graceMs => {
    if (draining) return draining.promise;
    if (!Number.isSafeInteger(graceMs) || graceMs < 1 || graceMs > RESTRICTED_HTTP_PROFILE.shutdown_grace_max_ms) {
      return Promise.reject(new RangeError('INVALID_SHUTDOWN_GRACE'));
    }
    let resolve; const promise = new Promise(r => { resolve = r; });
    draining = { promise, resolve, done: false, expired: false, abandoned: 0, timer: undefined };
    for (const ctx of [...sockets.values()]) {
      if (ctx.phase === 'headers') drop(ctx); // No request was framed; nothing can have been dispatched.
      else if (ctx.phase === 'receiving') send(ctx, failure('UNAVAILABLE')); // Collector aborted before any finish().
    }
    draining.timer = setTimeout(() => {
      draining.expired = true;
      for (const ctx of [...sockets.values()]) if (ctx.phase !== 'closed') { draining.abandoned++; drop(ctx); }
      settleShutdown();
    }, graceMs);
    settleShutdown();
    return promise;
  });
  function clear(ctx, ...names) { for (const name of names) { clearTimeout(ctx[name]); ctx[name] = undefined; } }
  function release(ctx) {
    if (ctx.body) { try { ctx.body.abort(); } catch { /* Terminal collectors reject reuse. */ } ctx.body = null; }
    ctx.controller?.abort(); // Local stop only; never proof of remote SQL cancellation/rollback.
    ctx.authorization = undefined;
  }
  function drop(ctx) {
    ctx.phase = 'closed'; clear(ctx, 'headerTimer', 'receiveTimer', 'workTimer', 'sendTimer'); release(ctx);
    if (!ctx.socket.destroyed) ctx.socket.destroy();
  }
  function elapsed(ctx) {
    const now = performance.now();
    if (ctx.phase === 'receiving' && now >= ctx.receiveDeadline) return fixed.INVALID_REQUEST;
    if (ctx.phase === 'working' && now >= ctx.workDeadline) return fixed.UNAVAILABLE;
    return null;
  }
  function send(ctx, response) {
    if (['sending', 'raw_sending', 'sent', 'closed'].includes(ctx.phase) || ctx.socket.destroyed || ctx.res?.destroyed || ctx.res?.writableEnded) return;
    let wire;
    try { wire = elapsed(ctx) ?? encoded(response); } catch { wire = fixed.UNAVAILABLE; }
    // A timer callback can lag behind Promise/parser callbacks. Check monotonic time again after encoding.
    wire = elapsed(ctx) ?? wire;
    ctx.phase = 'sending'; clear(ctx, 'headerTimer', 'receiveTimer', 'workTimer'); release(ctx);
    ctx.req.pause(); ctx.sendDeadline = performance.now() + sendTimeoutMs;
    ctx.sendTimer = setTimeout(() => drop(ctx), sendTimeoutMs);
    try {
      ctx.res.sendDate = false; ctx.res.shouldKeepAlive = false;
      ctx.res.writeHead(wire.status, headers(wire)); ctx.res.end(wire.bytes);
    } catch { drop(ctx); } // Never append a second JSON/error after headers or bytes might have escaped.
  }
  function rejectSocket(socket) {
    const ctx = sockets.get(socket);
    if (!ctx || socket.destroyed || !socket.writable) { socket.destroy(); return; }
    if (ctx.res) {
      if (ctx.res.headersSent || ['sending', 'sent', 'closed'].includes(ctx.phase)) drop(ctx);
      else send(ctx, failure('INVALID_REQUEST'));
      return;
    }
    if (ctx.phase !== 'headers') { drop(ctx); return; }
    ctx.phase = 'raw_sending'; clear(ctx, 'headerTimer');
    const wire = fixed.INVALID_REQUEST, fields = headers(wire);
    const head = `HTTP/1.1 ${wire.status} ${http.STATUS_CODES[wire.status]}\r\n`
      + Object.entries(fields).map(([k, v]) => `${k}: ${v}\r\n`).join('') + '\r\n';
    ctx.sendTimer = setTimeout(() => drop(ctx), sendTimeoutMs);
    try { socket.end(Buffer.concat([Buffer.from(head, 'ascii'), wire.bytes]), () => drop(ctx)); }
    catch { drop(ctx); }
  }
  server.on('connection', socket => {
    if (draining || sockets.size >= maxConnections) { socket.destroy(); return; } // Admission includes clients without headers.
    const ctx = { socket, phase: 'headers', seen: false, body: null, controller: null, authorization: undefined,
      headerDeadline: performance.now() + headersTimeoutMs };
    sockets.set(socket, ctx);
    ctx.headerTimer = setTimeout(() => rejectSocket(socket), headersTimeoutMs);
    socket.on('error', () => drop(ctx));
    socket.once('close', () => { drop(ctx); sockets.delete(socket); settleShutdown(); });
  });
  server.on('clientError', (_error, socket) => rejectSocket(socket)); // Never echo parser messages/rawPacket.
  server.on('upgrade', (_req, socket) => rejectSocket(socket));
  server.on('connect', (_req, socket) => rejectSocket(socket));
  server.on('checkContinue', (req, res) => onRequest(req, res, true));
  server.on('checkExpectation', (req, res) => onRequest(req, res, true));
  function onRequest(req, res, forcedRejection = false) {
    const ctx = sockets.get(req.socket);
    if (!ctx || ctx.seen || ctx.phase !== 'headers') {
      req.on('error', () => {}); res.on('error', () => {}); rejectSocket(req.socket); return;
    }
    ctx.seen = true; ctx.req = req; ctx.res = res; ctx.phase = 'receiving'; clear(ctx, 'headerTimer');
    req.on('error', () => drop(ctx)); req.once('aborted', () => drop(ctx));
    res.on('error', () => drop(ctx));
    res.once('close', () => { if (!res.writableFinished) drop(ctx); });
    res.once('finish', () => {
      if (ctx.phase !== 'sending' || performance.now() >= ctx.sendDeadline) { drop(ctx); return; }
      ctx.phase = 'sent'; clear(ctx, 'receiveTimer', 'workTimer', 'sendTimer');
      // Local Writable finish is NOT client receipt; escaped bytes cannot be retracted.
      const socket = req.socket;
      if (typeof socket.destroySoon === 'function') socket.destroySoon();
      else if (socket.writableFinished) socket.destroy();
      else { socket.once('finish', () => socket.destroy()); socket.end(); }
    });
    const selected = forcedRejection ? null : requestHeaders(req, authority);
    if (!selected || performance.now() >= ctx.headerDeadline) { send(ctx, failure('INVALID_REQUEST')); return; }
    if (draining) { send(ctx, failure('UNAVAILABLE')); return; } // Defensive: draining admits no new request.
    try { ctx.body = createBody(); } catch { send(ctx, failure('UNAVAILABLE')); return; }
    // The header value is held only for this connection and is not verified before real EOF.
    ctx.authorization = selected.authorization;
    let received = 0;
    ctx.receiveDeadline = performance.now() + receiveTimeoutMs;
    ctx.receiveTimer = setTimeout(() => send(ctx, failure('INVALID_REQUEST')), receiveTimeoutMs);
    req.on('data', chunk => {
      if (ctx.phase !== 'receiving') return;
      if (performance.now() >= ctx.receiveDeadline) { send(ctx, failure('INVALID_REQUEST')); return; }
      received += chunk.length;
      if (received > selected.length) { send(ctx, failure('INVALID_REQUEST')); return; }
      let part;
      try { part = ctx.body.write(chunk); } catch { send(ctx, failure('UNAVAILABLE')); return; }
      if (!part?.valid) send(ctx, part?.response ?? failure('INVALID_REQUEST'));
    });
    req.once('end', async () => {
      if (ctx.phase !== 'receiving') return;
      clear(ctx, 'receiveTimer');
      if (performance.now() >= ctx.receiveDeadline || !req.complete || req.aborted || received !== selected.length || req.rawTrailers.length !== 0) {
        send(ctx, failure('INVALID_REQUEST')); return;
      }
      if (draining) { send(ctx, failure('UNAVAILABLE')); return; }
      if (inFlight >= maxInFlight) { send(ctx, failure('BUSY')); return; }
      const body = ctx.body, authorization = ctx.authorization;
      ctx.body = null; ctx.authorization = undefined; ctx.controller = new AbortController();
      ctx.phase = 'working'; inFlight++;
      ctx.workDeadline = performance.now() + workTimeoutMs;
      ctx.workTimer = setTimeout(() => send(ctx, failure('UNAVAILABLE')), workTimeoutMs);
      try {
        // Real framed EOF only. The backend consumes the collector once and receives the local signal.
        const response = await body.finish(authorization, { signal: ctx.controller.signal });
        if (ctx.phase === 'working' && !req.socket.destroyed && !res.destroyed && !res.writableEnded) send(ctx, response);
      } catch { if (ctx.phase === 'working') send(ctx, failure('UNAVAILABLE')); }
      finally {
        // Disconnect/deadline suppresses output, NOT remote work. Host capacity waits for finish to settle;
        // the backend separately holds its own capacity until its local execution actually settles.
        inFlight--;
        settleShutdown();
      }
    });
  }
  return server;
}
