/** LOCAL NEGATIVE WITNESS, NOT AN ACCEPTANCE SUITE. Exit 2 means the admission blocker was reproduced.
 * Real fresh PG; synthetic claims/native projection. No Auth/PostgREST/JWT verification or hosted target.
 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { start, reset, networkDenials, issuer, subjects, F, S } from './sql-fixtures.mjs';
import { search } from '../../contracts/identity/read-api-fixtures.mjs';
import { validateExchange } from '../../contracts/memory-api/validate.mjs';

assert.equal(process.argv.length, 2, 'NATIVE_WINDOW_NO_ARGUMENTS');
assert.equal(process.env.PI1_MGW_COMMIT_WINDOW_PROBE, 'fresh-local-negative-witness-v1', 'USE_NATIVE_WINDOW_RUNNER');
assert.equal(process.env.HOME, os.tmpdir());
const owned = os.tmpdir();
assert.match(path.basename(owned), /^memory-mgw-window-[A-Za-z0-9]+$/);
const directory = fs.lstatSync(owned), marker = path.join(owned, 'owned-by-window-runner');
assert(directory.isDirectory() && directory.uid === process.getuid() && (directory.mode & 0o777) === 0o700);
const markerStat = fs.lstatSync(marker);
assert(markerStat.isFile() && markerStat.uid === process.getuid() && (markerStat.mode & 0o777) === 0o600);
assert.match(fs.readFileSync(marker, 'utf8'), /^[0-9a-f]{48}$/);

const profile = 'supabase-auth-managed-read.v1-candidate', role = 'pi1_memory_rpc_gateway_v1';
const machine = { subject:F.id(21001), session:F.id(21002), generation:F.id(21003) };
const input = search({ limit:2 });
const began = performance.now();
let db, result;
try {
  db = await start(); const a = db.cluster.admin;
  await a.query("SET pi1.managed_gateway_fixture='fresh-local-only-v1'");
  await a.query(fs.readFileSync(new URL('./sql/managed-gateway-fixture.sql', import.meta.url), 'utf8'));
  await reset(db);
  await a.query(`INSERT INTO pi1_mgw_control_v1.gateway
    (issuer,subject,session_id,generation,credential_epoch,enabled,state,valid_from,valid_until)
    VALUES ($1,$2,$3,$4,1,true,'active',clock_timestamp()-interval '1 minute',clock_timestamp()+interval '1 hour')`,
  [issuer, machine.subject, machine.session, machine.generation]);
  await a.query("INSERT INTO pi1_mgw_native_fixture_v1.sessions VALUES ($1,$2,true,clock_timestamp()+interval '1 hour')",
    [machine.session, machine.subject]);
  const registry = async () => (await a.query('SELECT to_jsonb(g)::text AS body FROM pi1_mgw_control_v1.gateway g')).rows[0].body;
  const cursors = async () => (await a.query('SELECT count(*)::int AS n FROM pi1_memory_rpc_control_v1.cursors')).rows[0].n;
  const bindings = async () => {
    const out = [];
    for (const table of ['pi14_fixture.bindings','pi15_control.bound_sessions','pi1_memory_rpc_control_v1.bound_clients']) {
      out.push((await a.query('SELECT to_jsonb(b)::text AS body FROM ' + table + ' b ORDER BY 1')).rows);
    }
    return out;
  };
  const registration = await registry(), baseline = await bindings();
  assert.deepEqual(baseline.map(rows => rows.length), [4,0,0]); assert.equal(await cursors(), 0);
  const now = Math.floor(Date.now() / 1000);
  // Test SET LOCAL only: deliberately no signed credential or assertion about real native eligibility.
  const claims = { iss:issuer, sub:machine.subject, session_id:machine.session, aud:'authenticated', role,
    iat:now-2, exp:now+240, aal:'aal1', is_anonymous:false,
    pi1_gateway:{ profile, generation:machine.generation, credential_epoch:1 } };
  const identity = { issuer, subject:subjects.a, session_id:S.sessionA, issued_at:now-2, expires_at:now+240 };
  const c = await db.client();
  const begin = async () => {
    await c.query('BEGIN ISOLATION LEVEL READ COMMITTED'); await c.query('SET LOCAL ROLE ' + role);
    await c.query("SELECT set_config('request.method','POST',true),set_config('request.jwt.claims',$1,true)", [JSON.stringify(claims)]);
  };
  const dispatch = () => c.query('SELECT pi1_mgw_rpc_v1.read_dispatch($1,$2::jsonb,$3::jsonb)::text AS body',
    [profile, JSON.stringify(identity), JSON.stringify(input)]);
  const registryLockHeld = async () => (await a.query(`SELECT EXISTS(SELECT 1 FROM pg_locks
    WHERE pid=$1 AND locktype='advisory' AND classid=1446972231::oid AND objid=1::oid AND objsubid=2
      AND mode='ShareLock' AND granted) AS held`, [c.processID])).rows[0].held;

  await begin(); const returned = JSON.parse((await dispatch()).rows[0].body);
  assert.equal(returned.status, 'ok'); assert(validateExchange(input, returned).valid);
  assert.equal(returned.data.items.length, 2); assert.match(returned.data.next_cursor, /^[A-Za-z0-9_-]{43}$/);
  // Both candidate gates have returned, but the RPC transaction has NOT committed.
  assert.equal(await registryLockHeld(), true); assert.equal(await cursors(), 0);
  await a.query('BEGIN');
  const revoked = await a.query('UPDATE pi1_mgw_native_fixture_v1.sessions SET active=false WHERE session_id=$1 RETURNING active', [machine.session]);
  assert.equal(revoked.rowCount, 1); assert.equal(revoked.rows[0].active, false);
  assert.equal((await a.query('COMMIT')).command, 'COMMIT');
  assert.equal((await a.query('SELECT active FROM pi1_mgw_native_fixture_v1.sessions WHERE session_id=$1', [machine.session])).rows[0].active, false);
  assert.equal(await registryLockHeld(), true); assert.equal(await registry(), registration);
  // The independent synthetic native change is committed first; the original RPC still commits its cursor.
  assert.equal((await c.query('COMMIT')).command, 'COMMIT');
  assert.equal(await cursors(), 1); assert.equal(await registryLockHeld(), false);
  await begin();
  await assert.rejects(dispatch(), error => error.code === '42501' && error.message === 'MGW_GATEWAY_REJECTED');
  assert.equal((await c.query('ROLLBACK')).command, 'ROLLBACK');
  assert.equal(await cursors(), 1); assert.equal(await registry(), registration); assert.deepEqual(await bindings(), baseline);
  result = { status:'NATIVE_POSTCHECK_COMMIT_WINDOW_REPRODUCED', engine:db.cluster.engine, ...db.cluster.settings,
    rpc_returned_before_projection_revocation:true, registry_lock_held_during_projection_revocation:true,
    projection_revocation_committed_before_rpc_commit:true, rpc_commit_observed:true, cursor_visible_after_commit:true,
    next_call_rejected:true, registration_and_bindings_unchanged:true,
    native_projection:'SYNTHETIC_NOT_AUTH_SESSIONS', claims_source:'test SET LOCAL, NOT JWT verification',
    strict_native_currentness_through_commit:false, hosted_admission:false,
    auth_started:false, postgrest_started:false, http_tested:false, cloud_access:false };
} finally {
  if (db) await db.close();
}
assert.equal(networkDenials(), 0);
console.log(JSON.stringify({ ...result, network_denials:networkDenials(), duration_ms:performance.now()-began }));
// A reproduced counterexample is intentionally NONZERO, never a new green admission result.
process.exitCode = 2;
