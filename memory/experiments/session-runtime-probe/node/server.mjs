/** Direct Node HTTPS/HTTP1 server factory only. No listen(), env, app imports or network clients. */
import https from 'node:https';

export const SERVER_LIMITS = Object.freeze({
  header_bytes: 8192, headers_ms: 2000, request_ms: 3000, handshake_ms: 2000,
  checking_interval_ms: 250, requests_per_socket: 1,
});
const BODY = 'Intelligence entry is not enabled.';
const SECURITY = Object.freeze({
  'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
  'Referrer-Policy': 'no-referrer', 'Content-Security-Policy': "default-src 'none'; frame-ancestors 'none'",
});

function deny(res) {
  if (res.destroyed || res.writableEnded) return;
  if (res.headersSent) { res.destroy(); return; } // Cannot retract already-sent bytes/Cookies.
  try {
    for (const name of res.getHeaderNames()) res.removeHeader(name);
    res.writeHead(503, { ...SECURITY, 'Content-Type': 'text/plain; charset=utf-8',
      'Content-Length': String(Buffer.byteLength(BODY)), Connection: 'close' });
    res.shouldKeepAlive = false; res.end(BODY);
  } catch { res.destroy(); }
}
function denySocket(socket, status = 503) {
  if (socket.destroyed) return;
  // No request/error values enter this fixed response. Only rejected sockets get this timeout.
  const reason = status === 400 ? 'Bad Request' : 'Service Unavailable';
  socket.on('error', () => socket.destroy());
  socket.setTimeout(1000, () => socket.destroy());
  socket.end(`HTTP/1.1 ${status} ${reason}\r\nConnection: close\r\nCache-Control: no-store\r\nContent-Length: 0\r\n\r\n`);
}
function pem(value, bound) {
  if (!(typeof value === 'string' || Buffer.isBuffer(value))) throw new Error();
  const copy = Buffer.from(value);
  if (!copy.length || copy.length > bound) throw new Error();
  return copy;
}

export function createNodeHttpsServer(config = {}) {
  let server;
  try {
    const { key, cert, listener } = config;
    if (typeof listener !== 'function') throw new Error();
    server = https.createServer({ key: pem(key, 32768), cert: pem(cert, 65536),
      minVersion: 'TLSv1.2', maxVersion: 'TLSv1.3', maxHeaderSize: SERVER_LIMITS.header_bytes,
      headersTimeout: SERVER_LIMITS.headers_ms, requestTimeout: SERVER_LIMITS.request_ms,
      handshakeTimeout: SERVER_LIMITS.handshake_ms, connectionsCheckingInterval: SERVER_LIMITS.checking_interval_ms,
    }, (req, res) => {
      const ignore = () => {};
      req.on('error', ignore); res.on('error', ignore);
      try { Promise.resolve(listener(req, res)).catch(() => deny(res)); }
      catch { deny(res); }
    });
    // maxHeadersCount is a collection limit, NOT a fail-closed header-count rejection.
    // 0 preserves the COMPLETE list inside the finite 8192-byte parser budget; it does not
    // disable maxHeaderSize/timeouts. Set it BEFORE listen()/parser allocation. Public Node API only.
    // Pin the factory's invariants against accidental later host-option assignment. A trusted
    // host can still replace handlers; this is not a sandbox against malicious hosting code.
    for (const [name, value] of Object.entries({ maxHeadersCount: 0,
      maxHeaderSize: SERVER_LIMITS.header_bytes, headersTimeout: SERVER_LIMITS.headers_ms,
      requestTimeout: SERVER_LIMITS.request_ms, connectionsCheckingInterval: SERVER_LIMITS.checking_interval_ms,
      maxRequestsPerSocket: SERVER_LIMITS.requests_per_socket }))
      Object.defineProperty(server, name, { value, writable: false, configurable: false, enumerable: true });
    const rejectExpectation = (req, res) => { req.pause(); deny(res); };
    // Neither Expect variant may auto-send 100 Continue or bypass the ordinary rejection policy.
    server.on('checkContinue', rejectExpectation); server.on('checkExpectation', rejectExpectation);
    server.on('connect', (_req, socket) => denySocket(socket));
    server.on('upgrade', (_req, socket) => denySocket(socket));
    server.on('clientError', (_error, socket) => denySocket(socket, 400));
    server.on('tlsClientError', (_error, socket) => socket.destroy());
    // No abort/signal handler cancels, retries, replaces or claims settlement of application SQL.
    // No whole-handler timeout kills an in-flight COMMIT. Request/header deadlines bound reception.
    return server;
  } catch { throw new Error('PROBE_NODE_SERVER_CONFIG'); }
}
