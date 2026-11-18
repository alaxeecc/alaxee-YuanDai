/** PI-1.12 restricted HTTP/1.1 adapter. Factory only: never listens, enrolls or persists by itself. */
import assert from 'node:assert/strict';
import http from 'node:http';
import { performance } from 'node:perf_hooks';
import { createRawReadApi } from './raw-read-api.mjs';
import { manifest, validateResponse } from '../memory-api/validate.mjs';

export const HTTP_LIMITS = Object.freeze({ header_bytes: 16384, header_pairs: 32,
  max_connections: 8, max_in_flight: 8, headers_timeout_ms: 5000, receive_timeout_ms: 10000,
  work_timeout_ms: 15000, send_timeout_ms: 5000 });
const failure = code => ({ api_version: '0.1', request_id: null, operation: null, status: 'error',
  error: { code, retryable: ['UNAVAILABLE', 'BUSY'].includes(code) } });
const fixed = Object.fromEntries(['INVALID_REQUEST', 'BUSY', 'UNAVAILABLE', 'INTEGRITY_ERROR'].map(code =>
  [code, { status: manifest.error_http_status[code], bytes: Buffer.from(JSON.stringify(failure(code))) }]));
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
    || req.rawHeaders.length > HTTP_LIMITS.header_pairs * 2) return null;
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
  const api = createRawReadApi(trustedConfig), sockets = new Map();
  let inFlight = 0;
  // Disable Node's independent 408/automatic Continue paths; every accepted connection has our absolute deadlines.
  // No TLS, proxy identity, cookie authentication, browser/CORS profile, transfer coding, decompression or keep-alive.
  const server = http.createServer({ maxHeaderSize: HTTP_LIMITS.header_bytes, insecureHTTPParser: false,
    // Enforce Host ourselves so a missing header gets the same fixed DTO, not Node's automatic empty 400.
    requireHostHeader: false, requestTimeout: 0, headersTimeout: 0, keepAliveTimeout: 1 }, onRequest);
  server.maxHeadersCount = 0; // Inspect the complete size-bounded raw list, not a silently truncated header map.
  function clear(ctx, ...names) { for (const name of names) { clearTimeout(ctx[name]); ctx[name] = undefined; } }
  function abort(ctx) { if (ctx.body) { ctx.body.abort(); ctx.body = null; } }
  function drop(ctx) {
    ctx.phase = 'closed'; clear(ctx, 'headerTimer', 'receiveTimer', 'workTimer', 'sendTimer'); abort(ctx); ctx.authorization = undefined;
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
    // A setTimeout callback can lag behind Promise/parser callbacks. Check monotonic time again after encoding.
    wire = elapsed(ctx) ?? wire;
    ctx.phase = 'sending'; clear(ctx, 'headerTimer', 'receiveTimer', 'workTimer'); abort(ctx); ctx.authorization = undefined;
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
    if (sockets.size >= maxConnections) { socket.destroy(); return; } // Admission includes clients that have not sent headers.
    const ctx = { socket, phase: 'headers', seen: false, body: null, authorization: undefined,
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
      req.socket.destroySoon(); // Local Writable finish is NOT client receipt; escaped bytes cannot be retracted.
    });
    const selected = forcedRejection ? null : requestHeaders(req, authority);
    if (!selected || performance.now() >= ctx.headerDeadline) { send(ctx, failure('INVALID_REQUEST')); return; }
    ctx.authorization = selected.authorization;
    ctx.body = api.createBody(); let received = 0;
    ctx.receiveDeadline = performance.now() + receiveTimeoutMs;
    ctx.receiveTimer = setTimeout(() => send(ctx, failure('INVALID_REQUEST')), receiveTimeoutMs);
    req.on('data', chunk => {
      if (ctx.phase !== 'receiving') return;
      if (performance.now() >= ctx.receiveDeadline) { send(ctx, failure('INVALID_REQUEST')); return; }
      received += chunk.length;
      if (received > selected.length) { send(ctx, failure('INVALID_REQUEST')); return; }
      const part = ctx.body.write(chunk);
      if (!part.valid) send(ctx, part.response);
    });
    req.once('end', async () => {
      if (ctx.phase !== 'receiving') return;
      clear(ctx, 'receiveTimer');
      if (performance.now() >= ctx.receiveDeadline || !req.complete || req.aborted || received !== selected.length || req.rawTrailers.length !== 0) {
        send(ctx, failure('INVALID_REQUEST')); return;
      }
      if (inFlight >= maxInFlight) { send(ctx, failure('BUSY')); return; }
      ctx.phase = 'working'; inFlight++;
      ctx.workDeadline = performance.now() + workTimeoutMs;
      ctx.workTimer = setTimeout(() => send(ctx, failure('UNAVAILABLE')), workTimeoutMs);
      try {
        const response = await ctx.body.finish(ctx.authorization);
        if (ctx.phase === 'working' && !req.socket.destroyed && !res.destroyed && !res.writableEnded) send(ctx, response);
      } catch { if (ctx.phase === 'working') send(ctx, failure('UNAVAILABLE')); }
      finally {
        // Disconnect/deadline suppresses output, NOT underlying SQL. Hold capacity until that work actually settles.
        inFlight--; abort(ctx); ctx.authorization = undefined;
      }
    });
  }
  return server;
}
