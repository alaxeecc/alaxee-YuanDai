/** TEST ONLY. Complete HTTP bytes on caller-owned Unix sockets; no DB, listener, credentials or environment lookup. */
import assert from 'node:assert/strict';
import http from 'node:http';
import https from 'node:https';

function headersWithHost(headers, hostname) {
  if (!Array.isArray(headers)) return { host: hostname, ...headers };
  // Node adds Host only for object headers. Preserve raw order/duplicates and explicit Host tests.
  const hasHost = headers.some((name, index) => index % 2 === 0 && typeof name === 'string' && name.toLowerCase() === 'host');
  return hasHost ? headers.slice() : ['Host', hostname, ...headers];
}

export function createSyntheticHttpWire({ sockets, hostname, maxResponseBytes }) {
  assert(sockets instanceof Set && typeof hostname === 'string' && hostname.length > 0);
  assert(Number.isSafeInteger(maxResponseBytes) && maxResponseBytes > 0);
  return function wire(socket, { secure = false, ca, servername = hostname, method = 'POST', target = '/rpc/read_dispatch', headers = {}, body = '', signal } = {}) {
    assert(sockets.has(socket));
    return new Promise((resolve, reject) => {
      let settled = false;
      const fail = () => { if (!settled) { settled = true; reject(new Error('SYNTHETIC_HTTP_UNAVAILABLE')); } };
      const request = (secure ? https : http).request({ socketPath: socket, hostname, servername, path: target, method,
        ca, rejectUnauthorized: true, agent: false, signal,
        headers: headersWithHost(headers, hostname) }, response => {
        const chunks = []; let size = 0;
        response.on('data', chunk => { size += chunk.length; if (size > maxResponseBytes) { response.destroy(); fail(); } else chunks.push(chunk); });
        response.on('aborted', fail); response.on('error', fail);
        response.on('end', () => {
          if (settled) return;
          if (!response.complete) return fail();
          settled = true; resolve({ status: response.statusCode, headers: response.headers, bytes: Buffer.concat(chunks), complete: true });
        });
      });
      request.on('error', fail); request.setTimeout(9000, () => { request.destroy(); fail(); });
      request.end(body);
    });
  };
}
