/** PI-1.14 public synthetic fixtures only. This context binder is NOT authentication. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { createSecretKey } from 'node:crypto';
import { setTimeout as delay } from 'node:timers/promises';
import { F, contextA, contextB, install as installBase, reset, bind, withContext, withAdmin, expectSql, expectSqlAction, snapshot } from '../fixtures.mjs';
import { createWriteFingerprinter } from '../../memory-api/idempotency/fingerprint.mjs';
import { request as rawRequest, bytes } from '../../memory-api/raw-json/fixtures.mjs';
export { F, contextA, contextB, reset, bind, withContext, withAdmin, expectSql, expectSqlAction, snapshot };

export const keyVersion = 'synthetic-v1';
// Public test-only bytes, never a real key/custody/rotation configuration.
export const fingerprinter = createWriteFingerprinter({ key_version: keyVersion, hmac_key: createSecretKey(Buffer.alloc(32, 0x58)) });
// Deliberately explicit fixture input; no SQL/product receipt-window default exists.
export const deadline = '2999-01-01T00:00:00.000Z';
export const past = '2000-01-01T00:00:00.000Z';
export async function install(cluster) {
  await installBase(cluster);
  await cluster.admin.query(fs.readFileSync(new URL('ledger.sql', import.meta.url), 'utf8'));
  await cluster.admin.query('INSERT INTO pi114_core.key_policy VALUES (true,$1)', [keyVersion]);
}
export function request({ operation = 'knowledge.propose', context = contextA, key = 'synthetic_ledger_key_0001', payload = { sample: 'synthetic-probe' } } = {}) {
  const r = rawRequest(operation), scope = { kind: context.scope_kind };
  for (const k of ['project_id', 'device_id', 'task_id', 'agent_id', 'model_id', 'tool_id']) if (context[k]) scope[k] = context[k];
  r.context = { purpose: context.purpose, destination_id: context.destination_id, scope };
  r.idempotency_key = key;
  if (r.body.record) Object.assign(r.body.record, { kind: 'fact', title: 'Synthetic non-content transaction probe', payload, scope: { ...scope }, claimed_basis: 'unknown' });
  return r;
}
export function metadata(r = request(), context = contextA, instance = fingerprinter) {
  const result = instance.fingerprint(bytes(JSON.stringify(r)), { owner_id: context.owner_id, actor_id: context.actor_id });
  assert.equal(result.valid, true, 'PUBLIC_FIXTURE_MUST_HAVE_VALID_RAW_FINGERPRINT');
  assert.equal(result.authorization_granted, false);
  return result.fingerprint;
}
export async function apply(client, fp = metadata(), scope = F.scopeA, receiptDeadline = deadline) {
  const row = (await client.query('SELECT * FROM pi114_entry.apply_probe($1,$2,$3,$4,$5,$6,$7,$8,$9,$10::timestamptz)', [
    fp.owner_id, fp.actor_id, fp.operation, fp.fingerprint_contract, fp.api_version,
    fp.key_version, fp.key_digest, fp.request_digest, scope, receiptDeadline,
  ])).rows;
  assert.equal(row.length, 1, 'EXACTLY_ONE_LOCAL_DISPOSITION_REQUIRED');
  assert.deepEqual(Object.keys(row[0]), ['disposition', 'effect_id', 'effect_version']);
  return row[0];
}
export async function counts(cluster) {
  return (await cluster.admin.query('SELECT (SELECT count(*)::integer FROM pi114_core.effects) AS effects,(SELECT count(*)::integer FROM pi114_core.used_keys) AS keys')).rows[0];
}
export async function stored(cluster) {
  return (await cluster.admin.query('SELECT * FROM pi114_core.used_keys ORDER BY owner_id,actor_id,operation,key_digest')).rows;
}
export async function allowSecondActor(cluster) {
  await cluster.admin.query("INSERT INTO pi14_core.grants SELECT owner_id,$1,$2,scope_id,effect,state,actions,domains,kinds,sensitivities,purpose,destination_id,valid_from,valid_until FROM pi14_core.grants WHERE grant_id=$3", [F.extra, F.actorA2, F.grantA]);
}
export async function open(cluster, context = contextA) {
  const client = await cluster.connect();
  try { const pid = await bind(cluster.admin, client, context); return { client, pid }; }
  catch (e) { await client.end(); throw e; }
}
export const settled = promise => promise.then(value => ({ value }), error => ({ error }));
export function noError(result) { assert.equal(result.error, undefined, 'UNEXPECTED_SYNTHETIC_SQL_ERROR'); return result.value; }
export function sqlError(result, code, message) {
  assert(result.error, 'EXPECTED_SQL_REJECTION'); assert.equal(result.error.code, code);
  if (message) assert.equal(result.error.message, message);
}
export async function blocked(cluster, waiter, holder) {
  const until = performance.now() + 1800;
  while (performance.now() < until) {
    const row = (await cluster.admin.query('SELECT pg_blocking_pids($1) AS blockers', [waiter])).rows[0];
    if (row.blockers.includes(holder)) return;
    await delay(10);
  }
  assert.fail('EXPECTED_REAL_DATABASE_LOCK_NOT_OBSERVED');
}
export async function startedBefore(cluster, pid, instant) {
  const rows = (await cluster.admin.query('SELECT query_start<$2::timestamptz AS before_boundary FROM pg_stat_activity WHERE pid=$1 AND state=\'active\'', [pid, instant])).rows;
  assert.deepEqual(rows, [{ before_boundary: true }], 'WAITING_STATEMENT_MUST_ACTUALLY_PREDATE_TIME_BOUNDARY');
}
export async function pastDatabaseTime(cluster, instant) {
  const until = performance.now() + 1800;
  while (performance.now() < until) {
    if ((await cluster.admin.query('SELECT clock_timestamp()>=$1::timestamptz AS past', [instant])).rows[0].past) return;
    await delay(10);
  }
  assert.fail('SYNTHETIC_CLOCK_BOUNDARY_NOT_REACHED');
}
export async function closePair(first, second, pending) {
  // Release the blocking transaction before awaiting the other query, even on assertion failure.
  try { await first?.query('ROLLBACK'); } catch { /* An intentionally terminated backend may already be closed. */ }
  if (pending) await pending;
  try { await second?.query('ROLLBACK'); } catch { /* Preserve original assertions during fault cleanup. */ }
  if (first) await first.end(); if (second) await second.end();
}
export async function withFault(cluster, { deferred = false } = {}, fn) {
  // Test-only admin trigger: an actual PG statement/COMMIT error, not a mocked query result.
  await cluster.admin.query(`CREATE FUNCTION pi114_private.synthetic_fault() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS $$ BEGIN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI114_SYNTHETIC_FAULT'; END $$;
    ${deferred ? 'CREATE CONSTRAINT TRIGGER synthetic_fault AFTER INSERT ON pi114_core.used_keys DEFERRABLE INITIALLY DEFERRED' : 'CREATE TRIGGER synthetic_fault BEFORE INSERT ON pi114_core.used_keys'} FOR EACH ROW EXECUTE FUNCTION pi114_private.synthetic_fault()`);
  try { return await fn(); }
  finally { await cluster.admin.query('DROP TRIGGER synthetic_fault ON pi114_core.used_keys; DROP FUNCTION pi114_private.synthetic_fault()'); }
}
