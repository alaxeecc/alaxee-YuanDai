import { networkAttemptCount } from '../../contracts/identity/supabase-es256/network-guard.mjs';
import test, { after } from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import { Duplex } from 'node:stream';
import { setTimeout as delay } from 'node:timers/promises';
import { createRestrictedHttpServer, shutdownRestrictedHttpServer, RESTRICTED_HTTP_PROFILE } from '../../contracts/identity/restricted-http-host.mjs';
import { shutdownReadRpcHttpServer } from './rpc-http-host.mjs';
import { manifest, validateResponse } from '../../contracts/memory-api/validate.mjs';

// Bounded local drain of the shared restricted core. Actual Node parser on in-memory Duplex connections to an
// http.Server that never listens; the collector is synthetic so finish() timing is controlled exactly.
// No socket, listener, backend SDK, database, account or real data.
const authority = 'memory.synthetic.invalid';
const deferred = () => { let resolve; const promise = new Promise(r => { resolve = r; }); return { promise, resolve }; };
const answer = Object.freeze({ api_version: '0.1', request_id: '018f2d6e-7a1b-7c3d-8e4f-5a6b7c8d9e0f', operation: 'knowledge.get',
  status: 'error', error: Object.freeze({ code: 'NOT_FOUND', retryable: false }) });
const body = Buffer.from('{"synthetic":true}');
function boot({ hold, ignoreAbort = false, policy = {} } = {}) {
  const stats = { created: 0, finished: 0, aborted: 0, settled: 0, signals: [], abortedAtSettle: [] };
  const server = createRestrictedHttpServer({ authority, maxConnections: 8, maxInFlight: 4, headersTimeoutMs: 5000,
    receiveTimeoutMs: 10000, workTimeoutMs: 15000, sendTimeoutMs: 5000, ...policy,
    createBody() {
      stats.created++;
      return {
        write() { return { valid: true }; },
        async finish(_authorization, { signal }) {
          stats.finished++; stats.signals.push(signal);
          try {
            if (hold) await (ignoreAbort ? hold : Promise.race([hold, new Promise(r => signal.addEventListener('abort', r, { once: true }))]));
            return answer;
          } finally { stats.settled++; stats.abortedAtSettle.push(signal.aborted); }
        },
        abort() { stats.aborted++; },
      };
    } });
  return { server, stats };
}
function connect(server) {
  const out = [], closed = deferred();
  const side = new Duplex({ read() {}, write(chunk, _e, callback) { out.push(Buffer.from(chunk)); callback(); }, final(callback) { callback(); } });
  side.once('close', () => closed.resolve());
  server.emit('connection', side);
  return {
    side,
    send(input) { if (!side.destroyed) side.push(input); },
    async done(safetyMs = 3000) {
      let timer; const timedOut = await Promise.race([closed.promise.then(() => false),
        new Promise(resolve => { timer = setTimeout(() => resolve(true), safetyMs); })]);
      clearTimeout(timer); if (timedOut) side.destroy();
      return { raw: Buffer.concat(out), timedOut };
    },
  };
}
const head = (length = body.length) => Buffer.from(`POST ${manifest.transport.path} HTTP/1.1\r\nHost: ${authority}\r\n`
  + `Content-Type: application/json\r\nContent-Length: ${length}\r\nAuthorization: Bearer synthetic\r\nConnection: close\r\n\r\n`);
function parsed(raw) {
  const at = raw.indexOf('\r\n\r\n'); assert(at > 0, 'NO_HTTP_HEAD');
  const lines = raw.subarray(0, at).toString('latin1').split('\r\n'), payload = raw.subarray(at + 4);
  const length = lines.find(l => /^content-length:/i.test(l)); assert.equal(Number(length.split(':')[1]), payload.length);
  return { status: Number(lines[0].split(' ')[1]), json: JSON.parse(payload.toString('utf8')) };
}
const unavailable = { api_version: '0.1', request_id: null, operation: null, status: 'error', error: { code: 'UNAVAILABLE', retryable: true } };
async function pending(promise, ms = 30) {
  return Promise.race([promise.then(() => false), delay(ms).then(() => true)]);
}
// Test-side safety bound: a drain that never resolves becomes this test's assertion failure, never a pass.
async function bounded(promise, ms = 2000) {
  let timer; const result = await Promise.race([promise, new Promise(resolve => { timer = setTimeout(() => resolve('DRAIN_DID_NOT_RESOLVE'), ms); })]);
  clearTimeout(timer); assert.notEqual(result, 'DRAIN_DID_NOT_RESOLVE'); return result;
}
after(() => assert.equal(networkAttemptCount(), 0));

test('SD01 validation, idempotence, shared re-export and an idle drain', async () => {
  assert(validateResponse(answer).valid); assert.equal(RESTRICTED_HTTP_PROFILE.shutdown_grace_max_ms, 60000);
  assert.equal(shutdownReadRpcHttpServer, shutdownRestrictedHttpServer);
  for (const other of [new http.Server(), null, undefined, {}, 'server']) {
    await assert.rejects(shutdownRestrictedHttpServer(other, 100), e => e instanceof TypeError && e.message === 'NOT_A_RESTRICTED_HTTP_SERVER');
  }
  const { server } = boot();
  for (const bad of [0, -1, 1.5, 60001, '100', undefined, NaN]) {
    await assert.rejects(shutdownRestrictedHttpServer(server, bad), e => e instanceof RangeError && e.message === 'INVALID_SHUTDOWN_GRACE');
  }
  const first = shutdownRestrictedHttpServer(server, 100), again = shutdownRestrictedHttpServer(server, 5);
  assert.equal(first, again);
  const result = await first;
  assert.deepEqual(result, { drained: true, abandoned_connections: 0, unsettled_work: 0 }); assert(Object.isFrozen(result));
  assert.equal(server.listening, false);
});

test('SD02 after shutdown begins a new connection is destroyed with zero bytes and no collector', async () => {
  const { server, stats } = boot(), drain = shutdownRestrictedHttpServer(server, 1000);
  const c = connect(server); c.send(Buffer.concat([head(), body]));
  const out = await c.done(); assert.equal(out.timedOut, false); assert.equal(out.raw.length, 0);
  assert.equal(stats.created, 0); assert.deepEqual(await drain, { drained: true, abandoned_connections: 0, unsettled_work: 0 });
});

test('SD03 a connection still sending headers is dropped without bytes; nothing was framed or dispatched', async () => {
  const { server, stats } = boot(), c = connect(server);
  c.send(head().subarray(0, 20)); await delay(10);
  const drain = shutdownRestrictedHttpServer(server, 1000), out = await c.done();
  assert.equal(out.raw.length, 0); assert.equal(stats.created, 0);
  assert.deepEqual(await drain, { drained: true, abandoned_connections: 0, unsettled_work: 0 });
});

test('SD04 a request still receiving its body gets the fixed retryable UNAVAILABLE and never reaches finish()', async () => {
  const { server, stats } = boot(), c = connect(server);
  c.send(Buffer.concat([head(), body.subarray(0, 5)])); await delay(10); assert.equal(stats.created, 1);
  const drain = shutdownRestrictedHttpServer(server, 1000), out = await c.done();
  const r = parsed(out.raw); assert.equal(r.status, 503); assert.deepEqual(r.json, unavailable);
  assert.equal(stats.finished, 0); assert.equal(stats.aborted, 1);
  c.send(body.subarray(5)); assert.equal(stats.finished, 0);
  assert.deepEqual(await drain, { drained: true, abandoned_connections: 0, unsettled_work: 0 });
});

test('SD05 dispatched work finishing inside the grace is answered normally and the drain waits for it', async () => {
  const hold = deferred(), { server, stats } = boot({ hold: hold.promise }), c = connect(server);
  c.send(Buffer.concat([head(), body])); await delay(10); assert.equal(stats.finished, 1);
  const drain = shutdownRestrictedHttpServer(server, 2000);
  assert.equal(await pending(drain), true, 'drain must wait for dispatched work');
  const late = connect(server); late.send(Buffer.concat([head(), body])); assert.equal((await late.done()).raw.length, 0);
  hold.resolve();
  const r = parsed((await c.done()).raw); assert.equal(r.status, 404); assert.deepEqual(r.json, answer);
  assert.deepEqual(await drain, { drained: true, abandoned_connections: 0, unsettled_work: 0 });
  // The core aborts the local signal during post-send cleanup; what matters is it was not aborted before settling.
  assert.deepEqual(stats.abortedAtSettle, [false]); assert.equal(stats.created, 1);
});

test('SD06 work outlasting the grace is dropped without a response, aborted locally and reported unsettled', async () => {
  const hold = deferred(), { server, stats } = boot({ hold: hold.promise, ignoreAbort: true }), c = connect(server);
  c.send(Buffer.concat([head(), body])); await delay(10);
  const started = performance.now(), result = await bounded(shutdownRestrictedHttpServer(server, 80));
  assert(performance.now() - started >= 75);
  assert.deepEqual(result, { drained: false, abandoned_connections: 1, unsettled_work: 1 });
  const out = await c.done(); assert.equal(out.raw.length, 0); assert.equal(stats.signals[0].aborted, true);
  assert.equal(stats.settled, 0); // Ignored abort: the host does not claim the work stopped.
  hold.resolve(); await delay(10); assert.equal(stats.settled, 1); assert.equal(out.raw.length, 0);
});

test('SD07 the work deadline still answers during a drain, but the drain waits until finish() actually settles', async () => {
  const hold = deferred(), { server, stats } = boot({ hold: hold.promise, ignoreAbort: true, policy: { workTimeoutMs: 40 } });
  const c = connect(server); c.send(Buffer.concat([head(), body])); await delay(10);
  const drain = shutdownRestrictedHttpServer(server, 2000);
  const r = parsed((await c.done()).raw); assert.equal(r.status, 503); assert.deepEqual(r.json, unavailable);
  assert.equal(stats.signals[0].aborted, true);
  assert.equal(await pending(drain), true, 'closed socket alone must not finish the drain while work is unsettled');
  hold.resolve();
  assert.deepEqual(await drain, { drained: true, abandoned_connections: 0, unsettled_work: 0 }); assert.equal(stats.settled, 1);
});

test('SD08 mixed phases at once: only the dispatched request is answered; nothing new is admitted', async () => {
  const hold = deferred(), { server, stats } = boot({ hold: hold.promise });
  const working = connect(server); working.send(Buffer.concat([head(), body])); await delay(10);
  const receiving = connect(server); receiving.send(Buffer.concat([head(), body.subarray(0, 3)]));
  const headers = connect(server); headers.send(head().subarray(0, 10)); await delay(10);
  assert.equal(stats.created, 2); assert.equal(stats.finished, 1);
  const drain = shutdownRestrictedHttpServer(server, 2000);
  assert.equal((await headers.done()).raw.length, 0);
  assert.deepEqual(parsed((await receiving.done()).raw).json, unavailable);
  hold.resolve(); assert.deepEqual(parsed((await working.done()).raw).json, answer);
  assert.deepEqual(await drain, { drained: true, abandoned_connections: 0, unsettled_work: 0 });
  assert.equal(stats.finished, 1); assert.equal(stats.created, 2);
});
