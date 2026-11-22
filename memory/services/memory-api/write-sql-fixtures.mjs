/** TEST-ONLY write overlay helpers for the fresh synthetic PG started by sql-fixtures.mjs. No cloud, no real data. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { origin, gatewayToken, apiKey } from './sql-fixtures.mjs';
import { RPC_WRITE_PROFILE as PROFILE } from './write-rpc-backend.mjs';

// Applied on the same admin session that installed the unchanged read overlay (its fresh-fixture GUC is still set).
export async function installWrite(db) {
  await db.cluster.admin.query(fs.readFileSync(new URL('./sql/write-fixture.sql', import.meta.url), 'utf8'));
}
// Explicit synthetic policy row; nothing is defaulted by the overlay.
export async function setWritePolicy(db, { keyVersion = 'synthetic-1', window = '10 minutes' } = {}) {
  await db.cluster.admin.query(`INSERT INTO pi1_memory_rpc_control_v1.write_policy VALUES (true,'alaxee.idempotency-fingerprint:0.1',$1,$2::interval)
    ON CONFLICT (singleton) DO UPDATE SET key_version=EXCLUDED.key_version,receipt_window=EXCLUDED.receipt_window`, [keyVersion, window]);
}
/**
 * In-process stand-in for the gateway: one connection, READ COMMITTED, the narrow role, ONE function SELECT,
 * then COMMIT. Like a correct gateway, the body is released only AFTER an observed COMMIT. Hooks let tests hold a
 * transaction before COMMIT (concurrency) or lose the response after COMMIT. Not PostgREST, TLS or a network.
 */
export function writeBridge(db, { beforeRpc, beforeCommit, afterCommit } = {}) {
  const traces = [];
  return { traces, async fetch(url, init) {
    assert.equal(url, origin + PROFILE.path); assert.equal(init.method, 'POST');
    const headers = new Headers(init.headers);
    assert.equal(headers.get('content-profile'), PROFILE.schema); assert.equal(headers.get('authorization'), 'Bearer ' + gatewayToken);
    assert.equal(headers.get('apikey'), apiKey); assert.equal(init.redirect, 'error');
    const args = JSON.parse(init.body); // Test-only decoding of the SDK's own canonical, bounded argument object.
    assert.deepEqual(Object.keys(args), ['p_profile', 'p_identity', 'p_request', 'p_fingerprint']);
    const c = await db.client(), trace = { pid: c.processID, args, steps: [], committed: false, rolled_back: false };
    traces.push(trace);
    try {
      await c.query('BEGIN ISOLATION LEVEL READ COMMITTED'); trace.steps.push('BEGIN');
      await c.query('SET LOCAL ROLE pi1_memory_rpc_gateway_v1'); trace.steps.push('ROLE');
      await c.query("SET LOCAL request.method='POST'"); trace.steps.push('METHOD');
      if (beforeRpc) await beforeRpc(trace);
      const result = await c.query(`WITH r AS MATERIALIZED (SELECT pi1_memory_rpc_v1.write_dispatch($1,$2::jsonb,$3::jsonb,$4::jsonb)::text AS body)
        SELECT body,current_setting('response.headers',true) AS response_headers FROM r`,
      [args.p_profile, JSON.stringify(args.p_identity), JSON.stringify(args.p_request), JSON.stringify(args.p_fingerprint)]);
      trace.steps.push('RPC'); trace.body = result.rows[0].body;
      if (beforeCommit) await beforeCommit(trace);
      trace.commit_attempted = true;
      const end = await c.query('COMMIT'); trace.steps.push('COMMIT'); assert.equal(end.command, 'COMMIT'); trace.committed = true;
      if (afterCommit) await afterCommit(trace);
      const row = result.rows[0], outHeaders = new Headers({ 'content-type': 'application/json; charset=utf-8', 'content-length': String(Buffer.byteLength(row.body)) });
      for (const h of JSON.parse(row.response_headers)) for (const [k, v] of Object.entries(h)) outHeaders.set(k, v);
      const response = new Response(row.body, { status: 200, headers: outHeaders });
      Object.defineProperty(response, 'url', { value: url }); return response;
    } catch {
      if (!trace.committed) {
        try { const result = await c.query('ROLLBACK'); trace.rolled_back = result.command === 'ROLLBACK'; } catch { /* connection lost */ }
      }
      throw new Error('SYNTHETIC_RPC_TRANSPORT_UNAVAILABLE');
    } finally { await c.end(); }
  } };
}
