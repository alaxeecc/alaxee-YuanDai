/** No-database observation library. No listen(), environment reads, network clients or app imports. */
import { IncomingMessage, ServerResponse } from 'node:http';
import { TLSSocket } from 'node:tls';

const ROUTE = '/__pi1_synthetic_probe/v1';
const DISABLED = 'Intelligence entry is not enabled.';
const SECURITY = Object.freeze({
  'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
  'Referrer-Policy': 'no-referrer', 'Content-Security-Policy': "default-src 'none'; frame-ancestors 'none'",
});
const DENIAL = Object.freeze({
  format: 'pi1-ingress-observation/v1', observation_only: true, application_enabled: false,
  database_used: false, platform_provenance_proven: false, raw_wire_preservation_proven: false,
  acceptance_passed: false, currentness_proven: false, authorization_granted: false, service_allowed: false,
});
const CRITICAL = new Set(['host', 'content-type', 'content-length', 'content-encoding',
  'transfer-encoding', 'cookie', 'origin', 'expect', 'authorization', 'x-pi1-probe-mac']);

function trustedOrigin(value) {
  if (typeof value !== 'string' || value.length > 2048) return null;
  try {
    const url = new URL(value);
    return url.protocol === 'https:' && url.origin === value && !url.username && !url.password &&
      url.pathname === '/' && !url.search && !url.hash ? url : null;
  } catch { return null; }
}
function inspect(req, origin) {
  const view = { raw_headers_available: false, raw_target_exact: req.url === ROUTE,
    host_exact: false, critical_headers_unique: false, forwarding_present: false,
    node_tls_observed: req.socket instanceof TLSSocket && req.socket.encrypted === true,
    input_shape_matches: false, body: 'NOT_READ' };
  const raw = req.rawHeaders;
  if (!Array.isArray(raw) || raw.length % 2 !== 0 || raw.length > 256) return view;
  const seen = new Set(); let unique = true, host, size = 0;
  for (let i = 0; i < raw.length; i += 2) {
    const name = raw[i], value = raw[i + 1];
    if (typeof name !== 'string' || typeof value !== 'string' || (size += name.length + value.length) > 16384) return view;
    const lower = name.toLowerCase();
    if (lower === 'forwarded' || lower.startsWith('x-forwarded-')) view.forwarding_present = true;
    if (CRITICAL.has(lower) && seen.has(lower)) unique = false;
    seen.add(lower);
    // Never copy or report credential / Cookie / forwarding values.
    if (lower === 'host') host = value;
  }
  view.raw_headers_available = true; view.critical_headers_unique = unique;
  view.host_exact = host === origin.host && req.headers.host === origin.host;
  const length = req.headers['content-length'], transfer = req.headers['transfer-encoding'];
  const lengthOK = length === undefined || (typeof length === 'string' && /^[1-9][0-9]?$/.test(length) && Number(length) <= 32);
  const transferOK = transfer === undefined || (transfer === 'chunked' && length === undefined);
  view.input_shape_matches = unique && req.method === 'POST' && view.raw_target_exact && view.host_exact &&
    (req.headers.origin === undefined || req.headers.origin === origin.origin) &&
    req.headers['content-type'] === 'application/json' && req.headers['content-encoding'] === undefined &&
    req.headers.expect === undefined && lengthOK && transferOK;
  return view;
}
function readBody(req) {
  return new Promise(resolve => {
    const chunks = []; let size = 0, settled = false;
    const expires = performance.now() + 1000;
    const timer = setTimeout(() => finish('TIMEOUT'), 1000);
    function finish(code, bytes) {
      if (settled) return;
      settled = true; clearTimeout(timer);
      req.off('data', data); req.off('end', end); req.off('aborted', interrupted); req.off('error', interrupted);
      req.pause(); resolve({ code, bytes });
    }
    function data(chunk) {
      if (performance.now() >= expires) { finish('TIMEOUT'); return; }
      if (!(chunk instanceof Uint8Array) || (size += chunk.byteLength) > 32) { finish('LIMIT'); return; }
      chunks.push(Buffer.from(chunk));
    }
    function end() {
      if (performance.now() >= expires) finish('TIMEOUT');
      else if (!req.complete) finish('INTERRUPTED');
      else finish('READ', Buffer.concat(chunks, size));
    }
    function interrupted() { finish('INTERRUPTED'); }
    if (req.aborted || req.destroyed || req.readableEnded) { finish('INTERRUPTED'); return; }
    req.on('data', data); req.once('end', end); req.once('aborted', interrupted); req.once('error', interrupted);
  });
}
function classify(bytes) {
  let text;
  try { text = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(bytes); }
  catch { return 'INVALID_UTF8'; }
  return /^\{"step":([1-9]|1[0-9]|20)\}$/.test(text) ? 'CANONICAL' : 'NONCANONICAL';
}
async function send(res, diagnostic, enabled) {
  if (res.destroyed || res.writableEnded) return false;
  const body = Buffer.from(enabled ? JSON.stringify(diagnostic) : DISABLED);
  if (body.length > 2048) throw new Error('PILOT_RESPONSE_BOUND');
  res.statusCode = 503;
  for (const [name, value] of Object.entries(SECURITY)) res.setHeader(name, value);
  res.setHeader('Content-Type', enabled ? 'application/json; charset=utf-8' : 'text/plain; charset=utf-8');
  res.setHeader('Content-Length', String(body.length));
  res.setHeader('Connection', 'close'); res.shouldKeepAlive = false;
  return new Promise(resolve => {
    let settled = false;
    const timer = setTimeout(() => { finish(false); res.destroy(); }, 1000);
    function finish(written) {
      if (settled) return;
      settled = true; clearTimeout(timer);
      res.off('finish', completed); res.off('close', closed); res.off('error', closed); resolve(written);
    }
    function completed() { finish(true); }
    function closed() { finish(false); }
    res.once('finish', completed); res.once('close', closed); res.once('error', closed);
    try { res.end(body); } catch { finish(false); res.destroy(); }
  });
}

export function createIngressObserver({ origin: value, observationEnabled = false } = {}) {
  const origin = trustedOrigin(value), enabled = observationEnabled === true && origin !== null;
  // These are trusted HOST inputs, not a claim that a hosted platform is trusted or has been tested.
  return async function observe(req, res) {
    if (!(req instanceof IncomingMessage) || !(res instanceof ServerResponse)) throw new Error('PILOT_NODE_HTTP_TYPES');
    const ignore = () => {};
    req.on('error', ignore); res.on('error', ignore);
    let diagnostic = { ...DENIAL, code: 'OBSERVER_DISABLED' };
    try {
      if (enabled) {
        const view = inspect(req, origin);
        diagnostic = { ...DENIAL, ...view, code: 'INPUT_REJECTED' };
        if (view.input_shape_matches) {
          const body = await readBody(req);
          diagnostic.body = body.code === 'READ' ? classify(body.bytes) : body.code;
          diagnostic.code = diagnostic.body !== 'CANONICAL' ? 'BODY_REJECTED'
            : view.forwarding_present ? 'FORWARDING_UNVERIFIED' : 'INPUT_SHAPE_OBSERVED';
        }
        // Inspection may read a forwarded request ONLY for diagnostics, never application admission.
        // Even apparently canonical input cannot prove upstream raw path/header preservation or TLS.
      }
      const written = await send(res, diagnostic, enabled);
      // A Node finish is NOT evidence that the browser/edge received this response, or global drain.
      return { ...diagnostic, node_response_finished: written };
    } catch {
      if (!res.headersSent) {
        for (const name of res.getHeaderNames()) res.removeHeader(name);
        diagnostic = { ...DENIAL, code: 'OBSERVER_CLOSED' };
        try { return { ...diagnostic, node_response_finished: await send(res, diagnostic, false) }; }
        catch { /* fixed closed outcome below; never expose raw errors */ }
      }
      res.destroy(); return { ...DENIAL, code: 'OBSERVER_CLOSED', node_response_finished: false };
    } finally { req.pause(); }
  };
}
