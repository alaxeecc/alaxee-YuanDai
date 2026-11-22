/** APPROVED LOCAL STUDY, NOT HOSTED ADMISSION OR A REPAIR OF THE STRICT CANDIDATE.
 * The separately named checkpoint semantics permits two post-check windows below.
 * Existing SQL/profile and the original nonzero strict witness remain unchanged.
 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';
import { start, reset, networkDenials, issuer, subjects, F, S } from './sql-fixtures.mjs';
import { search } from '../../contracts/identity/read-api-fixtures.mjs';
import { validateExchange } from '../../contracts/memory-api/validate.mjs';

assert.equal(process.argv.length, 2, 'CHECKPOINT_STUDY_NO_ARGUMENTS');
assert.equal(process.env.PI1_MGW_CHECKPOINT_STUDY, 'fresh-local-approved-checkpoint-study-v1', 'USE_CHECKPOINT_STUDY_RUNNER');
assert.equal(process.env.HOME, os.tmpdir());
const owned = os.tmpdir(), marker = path.join(owned, 'owned-by-checkpoint-runner');
assert.match(path.basename(owned), /^memory-mgw-checkpoint-[A-Za-z0-9]+$/);
const directory = fs.lstatSync(owned), markerStat = fs.lstatSync(marker);
assert(directory.isDirectory() && directory.uid === process.getuid() && (directory.mode & 0o777) === 0o700);
assert(markerStat.isFile() && markerStat.uid === process.getuid() && (markerStat.mode & 0o777) === 0o600);
assert.match(fs.readFileSync(marker, 'utf8'), /^[0-9a-f]{48}$/);

const semantics = 'managed-native-final-check.v1-local-study'; // Study label, NEVER a deployed RPC/JWT profile.
const profile = 'supabase-auth-managed-read.v1-candidate', role = 'pi1_memory_rpc_gateway_v1';
const input = search({ limit:2 }), observations = [], began = performance.now();
const gateError = error => error.code === '42501' && error.message === 'MGW_GATEWAY_REJECTED';
const settled = promise => promise.then(value => ({ value }), error => ({ error }));
let db, meta, failure;
try {
  db = await start(); const a = db.cluster.admin;
  meta = { engine:db.cluster.engine, ...db.cluster.settings };
  await a.query("SET pi1.managed_gateway_fixture='fresh-local-only-v1'");
  await a.query(fs.readFileSync(new URL('./sql/managed-gateway-fixture.sql', import.meta.url), 'utf8'));
  await reset(db);
  const registry = async () => (await a.query('SELECT to_jsonb(g)::text AS body FROM pi1_mgw_control_v1.gateway g')).rows[0].body;
  const cursors = async () => (await a.query('SELECT count(*)::int AS n FROM pi1_memory_rpc_control_v1.cursors')).rows[0].n;
  const clock = async () => Number((await a.query('SELECT extract(epoch FROM clock_timestamp())::text AS n')).rows[0].n);
  const bindings = async () => {
    const out = [];
    for (const table of ['pi14_fixture.bindings','pi15_control.bound_sessions','pi1_memory_rpc_control_v1.bound_clients']) {
      out.push((await a.query('SELECT to_jsonb(b)::text AS body FROM ' + table + ' b ORDER BY 1')).rows);
    }
    return out;
  };
  const baseline = await bindings(); assert.deepEqual(baseline.map(rows => rows.length), [4,0,0]);
  let epoch = 0, published = 0;
  const lockHeld = async (c, mode = 'ShareLock') => (await a.query(`SELECT EXISTS(SELECT 1 FROM pg_locks
    WHERE pid=$1 AND locktype='advisory' AND classid=1446972231::oid AND objid=1::oid AND objsubid=2
      AND mode=$2 AND granted) AS held`, [c.processID, mode])).rows[0].held;
  async function blockedBy(pid, blocker) {
    const until = performance.now() + 1500;
    while (performance.now() < until) {
      if ((await a.query('SELECT $2::int=ANY(pg_blocking_pids($1::int)) AS blocked', [pid,blocker])).rows[0].blocked) return;
      await delay(5);
    }
    assert.fail('CHECKPOINT_STUDY_EXPECTED_OWNED_LOCK_WAIT');
  }
  async function fresh(short = false) {
    epoch++;
    const m = { subject:F.id(22000+epoch*10+1), session:F.id(22000+epoch*10+2), generation:F.id(22000+epoch*10+3) };
    // A fresh tuple and strictly increasing registry epoch per observation; no old tuple is revived.
    const args = [issuer,m.subject,m.session,m.generation,epoch];
    if (epoch === 1) await a.query(`INSERT INTO pi1_mgw_control_v1.gateway
      (issuer,subject,session_id,generation,credential_epoch,enabled,state,valid_from,valid_until)
      VALUES ($1,$2,$3,$4,$5,true,'active',clock_timestamp()-interval '1 minute',clock_timestamp()+interval '1 hour')`, args);
    else await a.query(`UPDATE pi1_mgw_control_v1.gateway SET issuer=$1,subject=$2,session_id=$3,generation=$4,
      credential_epoch=$5,enabled=true,state='active',valid_from=clock_timestamp()-interval '1 minute',valid_until=clock_timestamp()+interval '1 hour'`, args);
    await a.query("INSERT INTO pi1_mgw_native_fixture_v1.sessions VALUES ($1,$2,true,clock_timestamp()+interval '1 hour')", [m.session,m.subject]);
    const now = Math.floor(await clock());
    const claims = { iss:issuer, sub:m.subject, session_id:m.session, aud:'authenticated', role,
      iat:now-2, exp:now+(short ? 4 : 240), aal:'aal1', is_anonymous:false,
      pi1_gateway:{ profile, generation:m.generation, credential_epoch:epoch } };
    const identity = { issuer, subject:subjects.a, session_id:S.sessionA, issued_at:now-2, expires_at:now+240 };
    assert.equal(await cursors(), published); assert.deepEqual(await bindings(), baseline);
    return { ...m, claims, identity, epoch, registration:await registry() };
  }
  async function begin(c, ctx) {
    await c.query('BEGIN ISOLATION LEVEL READ COMMITTED'); await c.query('SET LOCAL ROLE ' + role);
    await c.query("SELECT set_config('request.method','POST',true),set_config('request.jwt.claims',$1,true)", [JSON.stringify(ctx.claims)]);
  }
  const dispatch = (c, ctx) => c.query('SELECT pi1_mgw_rpc_v1.read_dispatch($1,$2::jsonb,$3::jsonb)::text AS body',
    [profile,JSON.stringify(ctx.identity),JSON.stringify(input)]);
  async function returned(c, ctx) {
    const out = JSON.parse((await dispatch(c,ctx)).rows[0].body);
    assert.equal(out.status, 'ok'); assert(validateExchange(input,out).valid);
    assert.equal(out.data.items.length, 2); assert.match(out.data.next_cursor, /^[A-Za-z0-9_-]{43}$/);
    assert.equal(await cursors(), published, 'CURSOR_MUST_NOT_BE_VISIBLE_BEFORE_COMMIT');
    assert.equal(await lockHeld(c), true); assert(await clock() < ctx.claims.exp, 'STUDY_SETUP_EXPIRED_BEFORE_FUNCTION_RETURN');
  }
  async function denied(c, ctx) {
    await begin(c,ctx); await assert.rejects(dispatch(c,ctx), gateError);
    assert.equal((await c.query('ROLLBACK')).command, 'ROLLBACK');
    assert.equal(await lockHeld(c), false); assert.equal(await cursors(), published);
  }
  async function clean(ctx) {
    assert.equal(await registry(), ctx.registration); assert.deepEqual(await bindings(), baseline);
    assert.equal(await cursors(), published);
  }
  async function expire(ctx) {
    // Wait against the PG clock, then observe the boundary; this is not a guessed host-clock sleep.
    await a.query('SELECT pg_sleep(GREATEST(0, $1::numeric-extract(epoch FROM clock_timestamp())+0.05)::double precision)', [ctx.claims.exp]);
    assert(await clock() >= ctx.claims.exp, 'CLAIM_EXPIRY_NOT_OBSERVED');
  }
  async function revokeNative(ctx) {
    await a.query('BEGIN');
    const r = await a.query('UPDATE pi1_mgw_native_fixture_v1.sessions SET active=false WHERE session_id=$1 RETURNING active', [ctx.session]);
    assert.equal(r.rowCount, 1); assert.equal(r.rows[0].active, false);
    assert.equal((await a.query('COMMIT')).command, 'COMMIT');
    assert.equal((await a.query('SELECT active FROM pi1_mgw_native_fixture_v1.sessions WHERE session_id=$1', [ctx.session])).rows[0].active, false);
  }

  { // CP1: native invalidation already committed before ingress must still be denied.
    const ctx = await fresh(), c = await db.client();
    try { await revokeNative(ctx); await denied(c,ctx); await clean(ctx);
      observations.push({ id:'CP1', classification:'DENIAL_REQUIRED', boundary:'native_revoked_before_ingress', rejected:true, cursor_delta:0 });
    } finally { await c.end(); }
  }
  for (const [id, cause] of [['CP2','native'],['CP4','claims_expiry']]) {
    const ctx = await fresh(cause === 'claims_expiry'), c = await db.client();
    try {
      await a.query('BEGIN'); await a.query('SELECT owner_id FROM pi14_core.principals WHERE owner_id=$1 FOR UPDATE', [F.ownerA]);
      await begin(c,ctx); const reading = settled(dispatch(c,ctx));
      await blockedBy(c.processID,a.processID); assert.equal(await lockHeld(c), true); // Entry gate passed; unchanged business code waits.
      if (cause === 'native') {
        const changed = await a.query('UPDATE pi1_mgw_native_fixture_v1.sessions SET active=false WHERE session_id=$1 RETURNING active', [ctx.session]);
        assert.equal(changed.rowCount, 1); assert.equal(changed.rows[0].active, false);
      } else await expire(ctx);
      assert.equal((await a.query('COMMIT')).command, 'COMMIT');
      const finished = await reading; assert(finished.error && gateError(finished.error), 'FINAL_GATE_MUST_REJECT_DURING_BUSINESS_WAIT');
      assert.equal((await c.query('ROLLBACK')).command, 'ROLLBACK');
      assert.equal(await lockHeld(c), false); await clean(ctx);
      observations.push({ id, classification:'DENIAL_REQUIRED', boundary:cause+'_during_business_wait', entry_registry_lock_observed:true, owner_wait_observed:true, final_gate_rejected:true, cursor_delta:0 });
    } finally { await c.end(); }
  }
  for (const [id, cause] of [['CP3','native'],['CP5','claims_expiry']]) {
    const ctx = await fresh(cause === 'claims_expiry'), c = await db.client();
    try {
      await begin(c,ctx); await returned(c,ctx); // Both original gateway checks have returned; transaction is still open.
      if (cause === 'native') await revokeNative(ctx); else await expire(ctx);
      assert.equal(await lockHeld(c), true); assert.equal(await registry(), ctx.registration); assert.equal(await cursors(), published);
      assert.equal((await c.query('COMMIT')).command, 'COMMIT'); published++;
      assert.equal(await lockHeld(c), false); assert.equal(await cursors(), published);
      await denied(c,ctx); await clean(ctx);
      observations.push({ id, classification:'PERMITTED_INFLIGHT_WINDOW_NOT_STRICT_FIX', boundary:cause+'_after_final_check_before_commit',
        invalidation_observed_before_rpc_commit:true, cursor_visible_after_commit:true, next_call_rejected:true, cursor_delta:1,
        strict_currentness_through_commit:false });
    } finally { await c.end(); }
  }
  { // CP6: B does NOT relax our own registry/epoch's conflict ordering through COMMIT.
    const ctx = await fresh(), c = await db.client(), writer = await db.cluster.connect('pi14_admin');
    try {
      await begin(c,ctx); await returned(c,ctx); await writer.query('BEGIN'); let completed = false;
      const changing = settled(writer.query("UPDATE pi1_mgw_control_v1.gateway SET state='revoked',credential_epoch=credential_epoch+1").finally(() => { completed = true; }));
      await blockedBy(writer.processID,c.processID); assert.equal(completed, false);
      assert.equal(await lockHeld(c), true); assert.equal(await registry(), ctx.registration);
      assert.equal((await c.query('COMMIT')).command, 'COMMIT'); published++;
      const changed = await changing; assert(!changed.error); assert.equal(changed.value.rowCount, 1);
      assert.equal(await lockHeld(c), false); assert.equal(await lockHeld(writer,'ExclusiveLock'), true);
      assert.equal(await cursors(), published); assert.equal(await registry(), ctx.registration, 'REGISTRY_WRITER_STILL_UNCOMMITTED');
      assert.equal((await writer.query('COMMIT')).command, 'COMMIT');
      assert.deepEqual(JSON.parse(await registry()), { ...JSON.parse(ctx.registration), state:'revoked', credential_epoch:ctx.epoch+1 });
      assert.equal(await lockHeld(writer,'ExclusiveLock'), false); await denied(c,ctx);
      assert.deepEqual(await bindings(), baseline); assert.equal(await cursors(), published);
      observations.push({ id:'CP6', classification:'REGISTRY_COMMIT_ORDER_PRESERVED', writer_blocked_by_rpc:true,
        rpc_commit_before_registry_revocation_commit:true, epoch_advanced:true, next_call_rejected:true, cursor_delta:1 });
    } finally { await c.end(); await writer.end(); }
  }
  observations.sort((x,y) => x.id.localeCompare(y.id));
  assert.deepEqual(observations.map(x => x.id), ['CP1','CP2','CP3','CP4','CP5','CP6']);
  assert.equal(published, 3); assert.equal(await cursors(), 3); assert.deepEqual(await bindings(), baseline);
} catch (error) { failure = error; }
finally { if (db) await db.close(); }
const common = { semantics, executed_rpc_profile:profile, operational_profile_added:false, ...meta, observations,
  native_projection:'SYNTHETIC_NOT_AUTH_SESSIONS', claims_source:'test SET LOCAL, NOT JWT verification',
  strict_native_currentness_through_commit:false, claims_currentness_through_commit:false, duration_bound_proven:false,
  hosted_admission:false, real_native_eligibility:false, auth_started:false, postgrest_started:false, http_tested:false, cloud_access:false,
  network_denials:networkDenials(), duration_ms:performance.now()-began };
if (failure) { console.log(JSON.stringify({ status:'MGW_CHECKPOINT_LOCAL_STUDY_FAILED', ...common })); throw failure; }
assert.equal(networkDenials(), 0);
console.log(JSON.stringify({ status:'MGW_CHECKPOINT_LOCAL_STUDY_COMPLETED', ...common }));
// Exit 0 = these separately approved LOCAL STUDY expectations were observed. NEVER strict/hosted admission.
