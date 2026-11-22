/** Public synthetic control metadata only; neither Auth nor a remote commit-proof verifier. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { F, contextA, contextB, install as installBase, reset as resetBase, bind, withContext, withAdmin, expectSql, expectSqlAction,
  request, metadata, allowSecondActor, open, settled, noError, sqlError, blocked, closePair, snapshot } from '../idempotency/fixtures.mjs';
export { F, contextA, contextB, bind, withContext, withAdmin, expectSql, expectSqlAction, request, metadata, allowSecondActor, open,
  settled, noError, sqlError, blocked, closePair, snapshot };
export const generation = '1', zero = '0'.repeat(64), commitDigest = 'a'.repeat(64);
export async function install(cluster) {
  await installBase(cluster); await cluster.admin.query(fs.readFileSync(new URL('control.sql', import.meta.url), 'utf8'));
}
export async function reset(cluster) {
  await resetBase(cluster);
  for (const context of [contextA, contextB]) await withAdmin(cluster, context, c => c.query('INSERT INTO pi115_core.heads VALUES ($1,$2,0,0,$3)', [context.owner_id, generation, zero]));
}
function tuple(fp, scope, gen) { return [fp.owner_id, fp.actor_id, fp.operation, fp.fingerprint_contract, fp.api_version, fp.key_version, fp.key_digest, fp.request_digest, scope, gen]; }
function row(result) {
  assert.equal(result.rows.length, 1); assert.deepEqual(Object.keys(result.rows[0]), ['disposition', 'generation', 'control_seq', 'reservation_id', 'commit_digest']); return result.rows[0];
}
export async function reserve(c, fp = metadata(), scope = F.scopeA, gen = generation) {
  return row(await c.query('SELECT * FROM pi115_entry.reserve_probe($1,$2,$3,$4,$5,$6,$7,$8,$9,$10::bigint)', tuple(fp, scope, gen)));
}
export async function confirm(c, attempt, { fp = metadata(), scope = F.scopeA, gen = generation, digest = commitDigest, seq = attempt.control_seq, id = attempt.reservation_id } = {}) {
  return row(await c.query('SELECT * FROM pi115_entry.confirm_probe($1,$2,$3,$4,$5,$6,$7,$8,$9,$10::bigint,$11::bigint,$12,$13)', [...tuple(fp, scope, gen), seq, id, digest]));
}
export async function matches(c, { gen = generation, seq = '0', digest = zero, fp = metadata(), scope = F.scopeA } = {}) {
  const result = await c.query('SELECT pi115_entry.matches_head($1,$2,$3,$4,$5::bigint,$6::bigint,$7) AS matches', [fp.owner_id, fp.actor_id, fp.operation, scope, gen, seq, digest]);
  assert.equal(result.rows.length, 1); return result.rows[0].matches;
}
export async function state(cluster) {
  return { heads: (await cluster.admin.query('SELECT * FROM pi115_core.heads ORDER BY owner_id')).rows,
    attempts: (await cluster.admin.query('SELECT * FROM pi115_core.attempts ORDER BY owner_id,control_seq')).rows };
}
export async function withFault(cluster, fn) {
  // An actual control-head statement fault, installed only by the synthetic admin.
  await cluster.admin.query("CREATE FUNCTION pi115_private.synthetic_fault() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS $$ BEGIN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI115_SYNTHETIC_FAULT'; END $$; CREATE TRIGGER synthetic_fault BEFORE UPDATE ON pi115_core.heads FOR EACH ROW EXECUTE FUNCTION pi115_private.synthetic_fault()");
  try { return await fn(); }
  finally { await cluster.admin.query('DROP TRIGGER synthetic_fault ON pi115_core.heads; DROP FUNCTION pi115_private.synthetic_fault()'); }
}
