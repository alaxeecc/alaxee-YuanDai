/**
 * Restricted HTTP/1.1 host for the existing RPC read backend.
 * Factory only: never listens, discovers configuration, installs, deploys or opens a browser/CORS profile.
 * The trusted host owns TLS, proxy topology, process lifecycle and any listen() call; none is performed here.
 */
import http from 'node:http';
import { performance } from 'node:perf_hooks';
import { manifest, validateResponse } from '../../contracts/memory-api/validate.mjs';

export const RPC_HTTP_LIMITS = Object.freeze({ header_bytes: 16384, header_pairs: 32,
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
    || req.rawHeaders.length > RPC_HTTP_LIMITS.header_pairs * 2) return null;
  const values = new Map();
  for (let i = 0; i < req.rawHeaders.length; i += 2) {
    const name = req.rawHeaders[i].toLowerCase();
    if (values.has(name)) return null; // Never trust Node's joined/discarded duplicate identity or framing headers.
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
  const sockets = new Map();
  let inFlight = 0;
  // Node's independent 408/automatic Continue paths are disabled; every accepted connection uses our absolute deadlines.
  // No TLS, proxy identity, cookie authentication, browser/CORS profile, transfer coding, decompression or keep-alive.
  const server = new http.Server({ maxHeaderSize: RPC_HTTP_LIMITS.header_bytes, insecureHTTPParser: false,
    // Host is enforced below, so a missing header gets the same fixed DTO, not Node's automatic empty 400.
    requireHostHeader: false, requestTimeout: 0, headersTimeout: 0, keepAliveTimeout: 1 }, onRequest);
  server.maxHeadersCount = 0; // Inspect the complete size-bounded raw list, never a silently truncated map.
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
    if (sockets.size >= maxConnections) { socket.destroy(); return; } // Admission includes clients without headers.
    const ctx = { socket, phase: 'headers', seen: false, body: null, controller: null, authorization: undefined,
      headerDeadline: performance.now() + headersTimeoutMs };
    sockets.set(socket, ctx);
    ctx.headerTimer = setTimeout(() => rejectSocket(socket), headersTimeoutMs);
    socket.on('error', () => drop(ctx));
    socket.once('close', () => { drop(ctx); sockets.delete(socket); });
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
      }
    });
  }
  return server;
}
