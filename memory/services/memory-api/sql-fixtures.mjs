/** TEST ONLY: fresh PG + an in-process SDK/PG transport bridge, never a PostgREST replacement. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import net from 'node:net';
import tls from 'node:tls';
import http from 'node:http';
import https from 'node:https';
import dgram from 'node:dgram';
import { randomBytes } from 'node:crypto';
import { createRequire, syncBuiltinESMExports } from 'node:module';
import { startSyntheticCluster } from '../../contracts/postgres/cluster.mjs';
import { install as installCore } from '../../contracts/postgres/fixtures.mjs';
import { reset as resetRead, F, S, X, expectedA, visibleA } from '../../contracts/identity/read-api-fixtures.mjs';
import { RPC_READ_PROFILE as PROFILE } from './rpc-backend.mjs';
export { F, S, X, expectedA, visibleA };

assert.equal(process.env.PI1_MEMORY_RPC_SQL_TEST, 'fresh-local-only', 'USE_SANITIZED_SQL_TEST_RUNNER');
assert(!Object.keys(process.env).some(k => k.startsWith('PG') || k === 'NODE_PG_FORCE_NATIVE'));
const requirePg = createRequire(new URL('../../contracts/postgres/package.json', import.meta.url));
const { Client } = requirePg('pg');
let denied = 0;
function forbidden() { denied++; throw new Error('SYNTHETIC_SQL_EXTERNAL_NETWORK_FORBIDDEN'); }
const connect = net.Socket.prototype.connect;
// Test-process tripwire. The original harness creates these private, marked directories itself.
// This is not an OS sandbox or an authorization check for a production socket.
net.Socket.prototype.connect = function (...args) {
  const p = typeof args[0] === 'string' ? args[0] : args[0]?.path;
  try {
    assert(typeof p === 'string' && path.basename(p) === '.s.PGSQL.5432');
    const socket = path.dirname(p), root = path.dirname(socket);
    assert.equal(path.dirname(root), os.tmpdir()); assert.match(path.basename(root), /^pi14-[A-Za-z0-9]+$/);
    assert.equal(path.basename(socket), 'socket');
    for (const name of [root, socket]) {
      const stat = fs.lstatSync(name); assert(stat.isDirectory()); assert.equal(stat.uid, process.getuid()); assert.equal(stat.mode & 0o777, 0o700);
    }
    const marker = fs.lstatSync(path.join(root, 'owned-by-this-run')); assert(marker.isFile()); assert.equal(marker.mode & 0o777, 0o600);
  } catch { return forbidden(); }
  return connect.apply(this, args);
};
for (const [module, names] of [[tls, ['connect', 'createServer']], [http, ['get', 'request', 'createServer']],
  [https, ['get', 'request', 'createServer']], [dgram, ['createSocket']]]) for (const name of names) module[name] = forbidden;
net.Server.prototype.listen = forbidden;
globalThis.fetch = forbidden;
if ('WebSocket' in globalThis) globalThis.WebSocket = class { constructor() { forbidden(); } };
syncBuiltinESMExports();
export const networkDenials = () => denied;
export const origin = 'https://rpc-fixture.invalid';
export const issuer = origin + '/auth/v1';
export const subjects = { a: F.id(9801), b: F.id(9802) };
export const clients = { a: F.id(9901), a2: F.id(9902), b: F.id(9903) };
const encode = value => Buffer.from(JSON.stringify(value)).toString('base64url');
// Deliberately NOT a signed gateway credential; live PostgREST verification is not in this bridge.
export const gatewayToken = encode({ alg: 'ES256', typ: 'JWT' }) + '.' + encode({ role: PROFILE.gateway_role, fixture_only: true }) + '.' + encode('unsigned-fixture');
export const apiKey = 'sb_publishable_synthetic_local_fixture';

export async function start() {
  const cluster = await startSyntheticCluster(), open = new Set();
  const password = randomBytes(24).toString('hex');
  try {
    await installCore(cluster);
    for (const name of ['identity_fixture.sql', 'read_api_fixture.sql']) {
      await cluster.admin.query(fs.readFileSync(new URL('../../contracts/identity/sql/' + name, import.meta.url), 'utf8'));
    }
    await cluster.admin.query("SET pi1.memory_rpc_fixture='fresh-synthetic-only'");
    await cluster.admin.query(fs.readFileSync(new URL('./sql/read-fixture.sql', import.meta.url), 'utf8'));
    assert.match(password, /^[0-9a-f]{48}$/);
    await cluster.admin.query("ALTER ROLE authenticator LOGIN PASSWORD '" + password + "'");
    async function client() {
      const c = new Client({ host: cluster.admin.connectionParameters.host, port: 5432, database: 'postgres', user: 'authenticator', password,
        ssl: false, sslnegotiation: 'postgres', replication: false, options: '-c search_path=pg_catalog', client_encoding: 'UTF8',
        application_name: 'memory-rpc-synthetic', connectionTimeoutMillis: 4000, statement_timeout: 8000, query_timeout: 10000 });
      c.on('error', () => {}); open.add(c); c.once('end', () => open.delete(c));
      await c.connect(); return c;
    }
    return { cluster, client, async close() { for (const c of open) await c.end(); await cluster.stop(); assert.equal(open.size, 0); } };
  } catch (error) { for (const c of open) await c.end(); await cluster.stop(); throw error; }
}
export async function reset(db) {
  const a = db.cluster.admin;
  await resetRead(db.cluster); // Explicit synthetic enrollment/content; no existing database input.
  await a.query('INSERT INTO pi15_control.identities VALUES ($1,$2,$3),($1,$4,$5)', [issuer, subjects.a, F.ownerA, subjects.b, F.ownerB]);
  for (const [sub, sid, owner, actor, dest] of [[subjects.a, S.sessionA, F.ownerA, F.actorA, F.local],
    [subjects.a, S.sessionA2, F.ownerA, F.actorA2, F.local], [subjects.a, X.sameActorSession, F.ownerA, F.actorA, F.local],
    [subjects.b, S.sessionB, F.ownerB, F.actorB, F.bLocal]]) {
    await a.query("INSERT INTO pi15_control.sessions VALUES ($1,$2,$3,$4,$5,1,$6,'active',clock_timestamp()+interval '1 hour')", [issuer, sub, sid, owner, actor, dest]);
  }
  for (const [owner, cid, actor, dest] of [[F.ownerA, clients.a, F.actorA, F.local], [F.ownerA, clients.a2, F.actorA2, F.local], [F.ownerB, clients.b, F.actorB, F.bLocal]]) {
    await a.query("INSERT INTO pi1_memory_rpc_control_v1.clients VALUES ($1,$2,$3,$4,'active',1)", [owner, cid, actor, dest]);
  }
  for (const [sub, sid, owner, cid] of [[subjects.a, S.sessionA, F.ownerA, clients.a], [subjects.a, S.sessionA2, F.ownerA, clients.a2],
    [subjects.a, X.sameActorSession, F.ownerA, clients.a], [subjects.b, S.sessionB, F.ownerB, clients.b]]) {
    await a.query('INSERT INTO pi1_memory_rpc_control_v1.session_clients VALUES ($1,$2,$3,$4,$5,1)', [issuer, sub, sid, owner, cid]);
  }
  for (const owner of [F.ownerA, F.ownerB]) await a.query("INSERT INTO pi1_memory_rpc_control_v1.authorities VALUES ($1,$2,gen_random_uuid(),1,'synthetic_only')", [owner, issuer]);
}
export function bridge(db, { beforeRpc, afterCommit } = {}) {
  const traces = [];
  return { traces, async fetch(url, init) {
    assert.equal(url, origin + PROFILE.path); assert.equal(init.method, 'POST');
    const headers = new Headers(init.headers);
    assert.equal(headers.get('content-profile'), PROFILE.schema); assert.equal(headers.get('authorization'), 'Bearer ' + gatewayToken);
    assert.equal(headers.get('apikey'), apiKey); assert.equal(init.redirect, 'error');
    const args = JSON.parse(init.body); // Test-only decoding of the SDK's own canonical, bounded argument object.
    const c = await db.client(), trace = { pid: c.processID, steps: [], committed: false, rolled_back: false };
    traces.push(trace);
    try {
      await c.query('BEGIN ISOLATION LEVEL READ COMMITTED'); trace.steps.push('BEGIN');
      await c.query('SET LOCAL ROLE pi1_memory_rpc_gateway_v1'); trace.steps.push('ROLE');
      await c.query("SET LOCAL request.method='POST'"); trace.steps.push('METHOD');
      if (beforeRpc) await beforeRpc(trace);
      // Exactly ONE function SELECT. Fetch JSON text, never pg's lossy automatic JSON.parse.
      const result = await c.query(`WITH r AS MATERIALIZED (SELECT pi1_memory_rpc_v1.read_dispatch($1,$2::jsonb,$3::jsonb)::text AS body)
        SELECT body,current_setting('response.headers',true) AS response_headers FROM r`,
      [args.p_profile, JSON.stringify(args.p_identity), JSON.stringify(args.p_request)]);
      trace.steps.push('RPC');
      trace.commit_attempted = true;
      const end = await c.query('COMMIT'); trace.steps.push('COMMIT'); assert.equal(end.command, 'COMMIT'); trace.committed = true;
      if (afterCommit) await afterCommit(trace);
      const row = result.rows[0], outHeaders = new Headers({ 'content-type': 'application/json; charset=utf-8', 'content-length': String(Buffer.byteLength(row.body)) });
      for (const h of JSON.parse(row.response_headers)) for (const [k, v] of Object.entries(h)) outHeaders.set(k, v);
      const response = new Response(row.body, { status: 200, headers: outHeaders });
      Object.defineProperty(response, 'url', { value: url }); return response;
    } catch {
      if (!trace.committed) {
        const result = await c.query('ROLLBACK'); trace.rolled_back = result.command === 'ROLLBACK';
      }
      throw new Error('SYNTHETIC_RPC_TRANSPORT_UNAVAILABLE'); // No driver message, parameters or SQL in public results.
    } finally { await c.end(); }
  } };
}
