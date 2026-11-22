/**
 * TEST ONLY: an in-memory client transport bridge for composing the official API client with a
 * non-listening http.Server. It normalizes the client's fetch call with the standard Request class,
 * serializes it as HTTP/1.1 bytes onto an in-memory Duplex and parses the server's bytes back into a
 * Response. It is NOT Node/undici's wire encoder, TLS, DNS, a socket or a network, and never a product path.
 */
import { Duplex } from 'node:stream';

const deferred = () => { let resolve; const promise = new Promise(r => { resolve = r; }); return { promise, resolve }; };
// Bytes the bridge adds beyond the client's explicit headers. These model common Node fetch request
// metadata to prove the host tolerates it; they are not a capture of undici's actual output.
export const fetchMetadata = [['connection', 'keep-alive'], ['accept-language', '*'], ['sec-fetch-mode', 'cors'], ['user-agent', 'node']];
export function bridge(server, { metadata = fetchMetadata, split = 7, log = [] } = {}) {
  return async function fetchImpl(url, init) {
    const request = new Request(url, init), target = new URL(request.url);
    const body = Buffer.from(await request.arrayBuffer());
    const fields = [['host', target.host], ...metadata, ...[...request.headers].filter(([k]) => k !== 'content-length'),
      ['content-length', String(body.length)]];
    const raw = Buffer.concat([Buffer.from(`${request.method} ${target.pathname}${target.search} HTTP/1.1\r\n`
      + fields.map(([k, v]) => `${k}: ${v}\r\n`).join('') + '\r\n'), body]);
    log.push({ url: request.url, fields, raw });
    const out = [], closed = deferred();
    const side = new Duplex({ read() {}, write(chunk, _e, callback) { out.push(Buffer.from(chunk)); callback(); }, final(callback) { callback(); } });
    side.once('close', () => closed.resolve());
    const onAbort = () => side.destroy();
    init.signal?.addEventListener('abort', onAbort, { once: true });
    server.emit('connection', side);
    for (let i = 0; i < raw.length; i += split) side.push(raw.subarray(i, i + split));
    await Promise.race([closed.promise, new Promise((_, reject) => init.signal?.addEventListener('abort',
      () => reject(new DOMException('aborted', 'AbortError')), { once: true }))]);
    init.signal?.removeEventListener('abort', onAbort);
    const wire = Buffer.concat(out), end = wire.indexOf('\r\n\r\n');
    if (end < 0) throw new TypeError('fetch failed');
    const lines = wire.subarray(0, end).toString('latin1').split('\r\n'), status = /^HTTP\/1\.1 (\d{3}) /.exec(lines.shift());
    if (!status) throw new TypeError('fetch failed');
    const headers = new Headers();
    for (const line of lines) { const at = line.indexOf(':'); headers.append(line.slice(0, at), line.slice(at + 1).trim()); }
    const payload = wire.subarray(end + 4);
    if (headers.get('content-length') !== String(payload.length)) throw new TypeError('fetch failed');
    const response = new Response(payload, { status: Number(status[1]), headers });
    Object.defineProperty(response, 'url', { value: request.url });
    return response;
  };
}
