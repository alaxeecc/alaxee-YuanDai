/** Owned loopback HTTP only; not a Vercel emulator, platform context or TLS provenance proof. */
import assert from 'node:assert/strict';
import http from 'node:http';
import net from 'node:net';
import { once } from 'node:events';
import { createIngressObserver } from './observer.mjs';

const ORIGIN = 'https://pilot.example.invalid', HOST = 'pilot.example.invalid';
const ROUTE = '/__pi1_synthetic_probe/v1', COMMAND = Buffer.from('{"step":1}');
const names = ['L01_disabled_and_invalid_config', 'L02_canonical_and_immutable_config',
  'L03_raw_target_host_method_origin', 'L04_duplicate_critical_headers', 'L05_forwarded_is_not_tls_or_authority',
  'L06_canonical_bytes_and_fatal_utf8', 'L07_body_limit_and_deadline', 'L08_interrupted_body_settles',
  'L09_no_reflection_and_cookie_or_authorization', 'L10_owned_http_cleanup'];
const results = [], servers = [], sockets = new Set(), pending = new Set(), summaries = [];
let requests = 0, started = 0, settled = 0, active = 0, peak = 0, closed = false, failure = null;
function checkDenial(value) {
  assert.equal(value.observation_only, true);
  for (const key of ['application_enabled', 'database_used', 'platform_provenance_proven',
    'raw_wire_preservation_proven', 'acceptance_passed', 'currentness_proven', 'authorization_granted', 'service_allowed']) assert.equal(value[key], false);
}
async function makeServer(listener) {
  const server = http.createServer({ maxHeaderSize: 16384, insecureHTTPParser: false }, (req, res) => {
    started++; active++; peak = Math.max(peak, active);
    const job = listener(req, res).then(value => { checkDenial(value); summaries.push(value); })
      .finally(() => { active--; settled++; pending.delete(job); });
    // Capture only a closed failure category, never raw Node/HTTP errors.
    job.catch(() => { failure = 'PILOT_TEST_HANDLER_FAILURE'; }); pending.add(job);
  });
  server.on('connection', socket => { sockets.add(socket); socket.once('close', () => sockets.delete(socket)); socket.on('error', () => {}); });
  server.on('clientError', (_error, socket) => socket.destroy());
  servers.push(server); server.listen(0, '127.0.0.1'); await once(server, 'listening');
  return { server, port: server.address().port };
}
async function request(port, { body = COMMAND, method = 'POST', target = ROUTE,
  extra = [], replace = {}, chunked = false, stall = false } = {}) {
  requests++;
  const pairs = [['Host', HOST], ['Content-Type', 'application/json']];
  if (chunked) pairs.push(['Transfer-Encoding', 'chunked']);
  else pairs.push(['Content-Length', String(body.length)]);
  const headers = pairs.filter(([key]) => !(key.toLowerCase() in replace));
  for (const [key, value] of Object.entries(replace)) if (value !== null) headers.push([key, value]);
  headers.push(...extra);
  return new Promise((resolve, reject) => {
    let done = false;
    const fail = () => { if (!done) { done = true; reject(new Error('PILOT_TEST_CLIENT_FAILURE')); } };
    const req = http.request({ host: '127.0.0.1', port, method, path: target, headers: headers.flat(), agent: false }, res => {
      const chunks = []; let size = 0;
      res.on('data', chunk => { size += chunk.length; if (size > 2048) { req.destroy(); fail(); } else chunks.push(chunk); });
      res.once('error', fail);
      res.once('end', () => {
        if (done) return;
        try {
          assert.equal(res.statusCode, 503); assert.equal(res.headers['cache-control'], 'no-store');
          assert.equal(res.headers['x-content-type-options'], 'nosniff');
          assert.equal(res.headers['set-cookie'], undefined); assert.equal(res.headers.location, undefined);
          const text = Buffer.concat(chunks).toString('utf8');
          assert.equal(Number(res.headers['content-length']), Buffer.byteLength(text));
          const value = res.headers['content-type'].startsWith('application/json') ? JSON.parse(text) : null;
          if (value) checkDenial(value);
          done = true; resolve({ value, text }); req.destroy();
        } catch { fail(); req.destroy(); }
      });
    });
    req.setTimeout(3000, () => { fail(); req.destroy(); }); req.on('error', fail);
    if (stall) { req.flushHeaders(); req.write(body); }
    else req.end(body);
  });
}
async function drain() { await Promise.allSettled([...pending]); assert.equal(active, 0); }
async function cleanup() {
  await drain();
  await Promise.all(servers.map(server => new Promise((resolve, reject) => server.close(error => error ? reject(new Error('PILOT_TEST_CLOSE')) : resolve()))));
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(sockets.size, 0); assert.equal(active, 0); assert.equal(started, settled); closed = true;
}
async function test(name, fn) { await fn(); assert.equal(failure, null); results.push({ name, status: 'passed' }); }
try {
  const disabled = await makeServer(createIngressObserver());
  const invalid = await makeServer(createIngressObserver({ origin: 'http://pilot.example.invalid', observationEnabled: true }));
  const initiallyOff = { origin: ORIGIN, observationEnabled: false };
  const cannotActivate = await makeServer(createIngressObserver(initiallyOff)); initiallyOff.observationEnabled = true;
  const config = { origin: ORIGIN, observationEnabled: true };
  const listener = createIngressObserver(config), good = await makeServer(listener);
  // Mutation cannot change the origin or activation state captured by the library.
  config.origin = 'https://untrusted.example.invalid'; config.observationEnabled = false;
  await test(names[0], async () => {
    for (const port of [disabled.port, invalid.port, cannotActivate.port]) {
      const r = await request(port); assert.equal(r.value, null);
      assert.equal(r.text, 'Intelligence entry is not enabled.');
    }
  });
  await test(names[1], async () => {
    const r = (await request(good.port)).value;
    assert.equal(r.code, 'INPUT_SHAPE_OBSERVED'); assert.equal(r.body, 'CANONICAL');
    assert.equal(r.raw_headers_available, true); assert.equal(r.raw_target_exact, true);
    assert.equal(r.host_exact, true); assert.equal(r.critical_headers_unique, true);
    assert.equal(r.node_tls_observed, false); checkDenial(r);
    const r2 = (await request(good.port, { replace: { host: 'untrusted.example.invalid' } })).value;
    assert.equal(r2.code, 'INPUT_REJECTED');
  });
  await test(names[2], async () => {
    for (const options of [
      { target: ROUTE + '?x=1' }, { target: '/a/..' + ROUTE }, { target: 'https://' + HOST + ROUTE },
      { target: ROUTE + '/' }, { target: '/__pi1_synthetic_probe/%76%31' }, { method: 'PUT' },
      { replace: { host: HOST + ':443' } }, { extra: [['Origin', 'https://untrusted.example.invalid']] },
      { replace: { 'content-type': 'application/json; charset=utf-8' } }, { extra: [['Content-Encoding', 'gzip']] },
    ]) {
      const r = (await request(good.port, options)).value;
      assert.equal(r.code, 'INPUT_REJECTED'); assert.equal(r.body, 'NOT_READ');
    }
  });
  await test(names[3], async () => {
    const rows = [
      [['Host', HOST]], [['Content-Type', 'application/json']],
      [['Cookie', 'synthetic=a'], ['cOoKiE', 'synthetic=b']],
      [['Origin', ORIGIN], ['oRiGiN', ORIGIN]],
      [['X-PI1-Probe-MAC', 'synthetic-a'], ['x-pi1-probe-mac', 'synthetic-b']],
      [['Authorization', 'SYNTHETIC-A'], ['authorization', 'SYNTHETIC-B']],
    ];
    for (const extra of rows) {
      const r = (await request(good.port, { extra })).value;
      assert.equal(r.raw_headers_available, true); assert.equal(r.critical_headers_unique, false);
      assert.equal(r.code, 'INPUT_REJECTED'); assert.equal(r.body, 'NOT_READ');
    }
  });
  await test(names[4], async () => {
    for (const extra of [[['X-Forwarded-Proto', 'https']], [['Forwarded', 'proto=https;host=' + HOST]]]) {
      const r = (await request(good.port, { extra })).value;
      assert.equal(r.code, 'FORWARDING_UNVERIFIED'); assert.equal(r.forwarding_present, true);
      assert.equal(r.node_tls_observed, false); checkDenial(r);
    }
  });
  await test(names[5], async () => {
    for (const body of [Buffer.from('{"step":0}'), Buffer.from('{"step":21}'), Buffer.from('{"step":1,"step":1}'),
      Buffer.from('{ "step":1}'), Buffer.from('{"step":1.0}'), Buffer.from([239, 187, 191, ...COMMAND]), Buffer.from([255, 254])]) {
      const r = (await request(good.port, { body })).value;
      assert.equal(r.code, 'BODY_REJECTED');
      assert.equal(r.body, body[0] === 255 ? 'INVALID_UTF8' : 'NONCANONICAL');
    }
  });
  await test(names[6], async () => {
    const large = (await request(good.port, { body: Buffer.alloc(33, 97), chunked: true })).value;
    assert.equal(large.code, 'BODY_REJECTED'); assert.equal(large.body, 'LIMIT');
    const begin = performance.now();
    const slow = (await request(good.port, { body: Buffer.from('{'), chunked: true, stall: true })).value;
    const elapsed = performance.now() - begin;
    assert.equal(slow.code, 'BODY_REJECTED'); assert.equal(slow.body, 'TIMEOUT');
    assert(elapsed >= 900 && elapsed < 2500); // loopback wall time only, not hosted/CPU evidence
  });
  await test(names[7], async () => {
    const before = summaries.length, admitted = once(good.server, 'request');
    const socket = net.connect({ host: '127.0.0.1', port: good.port });
    socket.on('error', () => {}); await once(socket, 'connect'); requests++;
    socket.write('POST ' + ROUTE + ' HTTP/1.1\r\nHost: ' + HOST + '\r\nContent-Type: application/json\r\nContent-Length: 10\r\nConnection: close\r\n\r\n{"s');
    await admitted; const disconnected = once(socket, 'close'); socket.destroy(); await disconnected; await drain();
    assert.equal(summaries.length, before + 1);
    assert.equal(summaries.at(-1).code, 'BODY_REJECTED'); assert.equal(summaries.at(-1).body, 'INTERRUPTED');
    assert.equal(summaries.at(-1).node_response_finished, false);
  });
  await test(names[8], async () => {
    const markers = ['DO-NOT-REFLECT-COOKIE', 'DO-NOT-REFLECT-AUTH', 'DO-NOT-REFLECT-MAC'];
    const r = await request(good.port, { extra: [['Cookie', 'synthetic=' + markers[0]],
      ['Authorization', markers[1]], ['X-PI1-Probe-MAC', markers[2]]] });
    for (const marker of markers) assert(!r.text.includes(marker));
    assert(!r.text.includes(HOST)); assert(!r.text.includes(ROUTE)); assert(!r.text.includes(COMMAND.toString()));
    assert.equal(r.value.code, 'INPUT_SHAPE_OBSERVED'); checkDenial(r.value);
  });
  await test(names[9], cleanup);
} catch (error) {
  failure = /^PILOT_TEST_[A-Z_]+$/.test(error?.message ?? '') ? error.message : 'PILOT_TEST_ASSERTION_FAILED';
  results.push({ name: names[results.length], status: 'failed', code: failure });
} finally {
  if (!closed) {
    for (const socket of sockets) socket.destroy();
    try { await cleanup(); } catch { /* cleanup remains unconfirmed */ }
  }
}
console.log(JSON.stringify({
  results, not_run: names.slice(results.length), failure, loopback_requests_sent: requests,
  owned_handlers_started: started, owned_handlers_settled: settled, owned_handler_peak: peak,
  owned_http_server_count: servers.length, owned_http_servers_closed: closed, owned_handlers_remaining: active, owned_sockets_remaining: sockets.size,
  database_connections: 0, external_target_requests: 0, platform_provenance_proven: false,
  raw_wire_preservation_proven: false, application_enabled: false, currentness_proven: false,
  authorization_granted: false, service_allowed: false,
}));
if (failure || !closed || active || sockets.size) process.exitCode = 1;
