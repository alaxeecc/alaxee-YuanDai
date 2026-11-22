/** Node HTTP/1 entry library only. No listen(), env discovery, proxy trust or deployment. */
import { IncomingMessage, ServerResponse } from 'node:http';
import { TLSSocket } from 'node:tls';
import worker from '../src/worker.mjs';

const ROUTE = '/__pi1_synthetic_probe/v1';
const DISABLED = 'Intelligence entry is not enabled.';
const SECURITY = Object.freeze({
  'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
  'Referrer-Policy': 'no-referrer', 'Content-Security-Policy': "default-src 'none'; frame-ancestors 'none'",
});
const CRITICAL = new Set(['host', 'content-type', 'content-length', 'content-encoding',
  'transfer-encoding', 'cookie', 'origin', 'expect', 'x-pi1-probe-mac']);

function disabled() {
  return new Response(DISABLED, { status: 503,
    headers: { ...SECURITY, 'Content-Type': 'text/plain; charset=utf-8' } });
}
function validOrigin(value) {
  if (typeof value !== 'string' || value.length > 2048) return null;
  try {
    const url = new URL(value);
    return url.protocol === 'https:' && url.origin === value && !url.username && !url.password &&
      url.pathname === '/' && !url.search && !url.hash ? url : null;
  } catch { return null; }
}
function envelope(req, origin) {
  // This library accepts DIRECT Node TLS only. A forwarded header is never TLS evidence.
  // Managed platforms require a separately reviewed Request/proxy adapter, not this bypassed check.
  if (!(req.socket instanceof TLSSocket) || req.socket.encrypted !== true ||
    !['TLSv1.2', 'TLSv1.3'].includes(req.socket.getProtocol()) ||
    (req.socket.servername && req.socket.servername !== origin.hostname) ||
    req.method !== 'POST' || req.url !== ROUTE || req.headers.host !== origin.host) return false;
  const seen = new Set();
  for (let i = 0; i < req.rawHeaders.length; i += 2) {
    const name = req.rawHeaders[i].toLowerCase();
    if (name === 'forwarded' || name.startsWith('x-forwarded-') ||
      (CRITICAL.has(name) && seen.has(name))) return false;
    seen.add(name);
  }
  if (req.headers.origin !== undefined && req.headers.origin !== origin.origin) return false;
  if (req.headers.expect !== undefined || req.headers['content-type'] !== 'application/json' ||
    req.headers['content-encoding'] !== undefined) return false;
  const length = req.headers['content-length'], transfer = req.headers['transfer-encoding'];
  if (length !== undefined && (typeof length !== 'string' || !/^[1-9][0-9]?$/.test(length) || Number(length) > 32)) return false;
  return transfer === undefined || (transfer === 'chunked' && length === undefined);
}
function readBody(req) {
  // Pre-read at most 32 bytes under ONE deadline; do not normalize JSON or use parsed-body helpers.
  return new Promise(resolve => {
    const parts = []; let size = 0, settled = false;
    const timer = setTimeout(() => finish(null), 1000);
    function finish(value) {
      if (settled) return;
      settled = true; clearTimeout(timer);
      req.off('data', data); req.off('end', end); req.off('aborted', aborted); req.off('error', aborted);
      req.pause(); resolve(value);
    }
    function data(chunk) {
      if (!(chunk instanceof Uint8Array) || (size += chunk.byteLength) > 32) finish(null);
      else parts.push(Buffer.from(chunk));
    }
    function end() { finish(req.complete ? Buffer.concat(parts, size) : null); }
    function aborted() { finish(null); }
    if (req.aborted || req.destroyed || req.readableEnded) { finish(null); return; }
    req.on('data', data); req.once('end', end); req.once('aborted', aborted); req.once('error', aborted);
  });
}
async function send(res, response) {
  const body = Buffer.from(await response.arrayBuffer());
  if (body.length > 16384) throw new Error('PROBE_NODE_RESPONSE_BOUND');
  // Disconnect does NOT cancel/retry SQL, clear pending, or justify a second connection.
  // Core has completed its own finally/close before returning this Response.
  if (res.destroyed || res.writableEnded) return;
  res.statusCode = response.status;
  for (const [name, value] of response.headers) if (name !== 'set-cookie') res.setHeader(name, value);
  const cookies = response.headers.getSetCookie();
  if (cookies.length > 1) throw new Error('PROBE_NODE_COOKIE_BOUND');
  if (cookies.length) res.setHeader('Set-Cookie', cookies);
  res.setHeader('Content-Length', String(body.length));
  res.setHeader('Connection', 'close'); res.shouldKeepAlive = false;
  res.end(body);
}

export function createNodeListener({ env, origin: configuredOrigin } = {}) {
  const origin = validOrigin(configuredOrigin);
  // Trusted immutable inputs only. Never read process.env, Host, URL or forwarding headers as config.
  const snapshot = Object.freeze({ PROBE_ENABLED: env?.PROBE_ENABLED, PROBE_CONFIG: env?.PROBE_CONFIG });
  return async function nodeListener(req, res) {
    if (!(req instanceof IncomingMessage) || !(res instanceof ServerResponse)) throw new Error('PROBE_NODE_HTTP_TYPES');
    // Errors and disconnects are intentionally not logged (even as stack/driver messages).
    const ignore = () => {};
    req.on('error', ignore); res.on('error', ignore);
    try {
      if (!origin || snapshot.PROBE_ENABLED !== 'true' || !envelope(req, origin)) {
        await send(res, disabled()); return;
      }
      const bytes = await readBody(req);
      if (bytes === null || req.aborted || res.destroyed) { await send(res, disabled()); return; }
      const headers = new Headers();
      for (const name of ['content-type', 'cookie', 'x-pi1-probe-mac']) {
        if (typeof req.headers[name] === 'string') headers.set(name, req.headers[name]);
      }
      const request = new Request(origin.origin + ROUTE, { method: 'POST', headers, body: bytes });
      const response = await worker.fetch(request, snapshot);
      await send(res, response);
    } catch {
      if (!res.headersSent) {
        // Never expose request values, driver diagnostics or a partially prepared Cookie on fallback.
        for (const name of res.getHeaderNames()) res.removeHeader(name);
        try { await send(res, disabled()); } catch { res.destroy(); }
      } else res.destroy();
    } finally {
      // Keep only inert error consumers until the Node streams close; no material is captured.
      req.pause();
    }
  };
}
