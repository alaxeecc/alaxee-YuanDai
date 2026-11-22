/** TEST ONLY. A NEW owned PG; explicit synthetic enrollment, LOCAL caller logins and transport faults. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { randomBytes, randomUUID } from 'node:crypto';
import { createRequire } from 'node:module';
import { setTimeout as delay } from 'node:timers/promises';
import { start, reset, networkDenials, issuer, F } from './sql-fixtures.mjs';
import { createLocalRegistryStopObserver } from './registry-stop-observer.mjs';
export { issuer, F, networkDenials };

assert.equal(process.env.PI1_REGISTRY_STOP_TEST, 'fresh-registry-stop-only-v1', 'USE_REGISTRY_STOP_RUNNER');
const { Client } = createRequire(new URL('../../contracts/postgres/package.json', import.meta.url))('pg');
export const PROFILE = 'supabase-auth-registry-read.v1-local-candidate';
export const STOP = 'pi1_rgc_stop_local_v1', OBSERVE = 'pi1_rgc_observe_local_v1';
export const machine = Object.freeze({ subject: F.id(28001), session: F.id(28002), generation: F.id(28003) });
export const extensionSql = fs.readFileSync(new URL('./sql/registry-stop-fixture.sql', import.meta.url), 'utf8');
export const scope = Object.freeze({ profile: PROFILE, authority: 'project_registry', local_same_transaction_receipt: true,
  real_auth: false, gateway_jwt_signature_verified: false, user_jwt_signature_verified: false, production_control_wired: false,
  control_authentication_established: false, durable_control_intent_implemented: false, independent_currentness_established: false,
  credentials_published: false, registry_stop_confirmed: false, hosted_admission: false, cloud_access: false,
  old_b_repaired: false, duration_bound_proven: false });

export async function startLocalStopFixture() {
  const db = await start(), open = new Set(), passwords = new Map(), targetId = randomUUID();
  const a = db.cluster.admin;
  let observationConnections = 0;
  try {
    await a.query("SET pi1.registry_gateway_fixture='fresh-registry-authority-only-v1'");
    await a.query(fs.readFileSync(new URL('./sql/registry-gateway-fixture.sql', import.meta.url), 'utf8'));
    await a.query("SET pi1.registry_stop_fixture='fresh-registry-stop-only-v1'"); await a.query(extensionSql);
    for (const table of ['pi1_rgw_control_v1.gateway', 'pi1_rgc_control_v1.target', 'pi1_rgc_control_v1.receipts']) {
      assert.equal((await a.query('SELECT count(*)::int AS n FROM ' + table)).rows[0].n, 0, 'RGC_INSTALL_MUST_NOT_ENROLL');
    }
    for (const role of [STOP, OBSERVE]) {
      assert.equal((await a.query('SELECT rolcanlogin FROM pg_roles WHERE rolname=$1', [role])).rows[0].rolcanlogin, false);
      const password = randomBytes(24).toString('hex'); passwords.set(role, password);
      assert.match(password, /^[0-9a-f]{48}$/); await a.query('ALTER ROLE ' + role + " LOGIN PASSWORD '" + password + "'");
    }
    await a.query('INSERT INTO pi1_rgc_control_v1.target(target_id,profile) VALUES($1,$2)', [targetId, PROFILE]);
    // Nontransactional sequences record actual attempts, including those later rolled back. NOT production instrumentation.
    await a.query(`CREATE SCHEMA pi1_rgc_faults; REVOKE ALL ON SCHEMA pi1_rgc_faults FROM PUBLIC;
      CREATE SEQUENCE pi1_rgc_faults.gateway_updates;
      CREATE SEQUENCE pi1_rgc_faults.receipt_inserts;
      CREATE FUNCTION pi1_rgc_faults.attempt() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$ BEGIN
        IF TG_TABLE_NAME='gateway' THEN PERFORM nextval('pi1_rgc_faults.gateway_updates');
        ELSE PERFORM nextval('pi1_rgc_faults.receipt_inserts'); END IF; RETURN NEW; END $$;
      REVOKE ALL ON FUNCTION pi1_rgc_faults.attempt() FROM PUBLIC;
      CREATE TRIGGER aa_rgc_attempt BEFORE UPDATE ON pi1_rgw_control_v1.gateway FOR EACH ROW EXECUTE FUNCTION pi1_rgc_faults.attempt();
      CREATE TRIGGER aa_rgc_attempt BEFORE INSERT ON pi1_rgc_control_v1.receipts FOR EACH ROW EXECUTE FUNCTION pi1_rgc_faults.attempt();`);
    async function connection(role) {
      assert([STOP, OBSERVE].includes(role));
      const c = new Client({ host: a.connectionParameters.host, port: 5432, database: 'postgres', user: role, password: passwords.get(role),
        ssl: false, sslnegotiation: 'postgres', replication: false, options: '-c search_path=pg_catalog', client_encoding: 'UTF8',
        application_name: 'rgc-local-synthetic', connectionTimeoutMillis: 1500, statement_timeout: 4000, query_timeout: 5000 });
      c.on('error', () => {}); open.add(c); c.once('end', () => open.delete(c));
      try { await c.connect(); return c; } catch (error) { await c.end(); throw error; }
    }
    const registration = async () => {
      const row = (await a.query('SELECT to_jsonb(g)::text AS body FROM pi1_rgw_control_v1.gateway g WHERE singleton')).rows[0];
      return row ? JSON.parse(row.body) : null;
    };
    const receipts = async () => (await a.query('SELECT count(*)::int AS n FROM pi1_rgc_control_v1.receipts')).rows[0].n;
    const attempts = async () => {
      const out = {};
      for (const name of ['gateway_updates', 'receipt_inserts']) {
        const row = (await a.query('SELECT last_value::int,is_called FROM pi1_rgc_faults.' + name)).rows[0];
        out[name] = row.is_called ? row.last_value : 0;
      }
      return out;
    };
    const activate = async () => {
      await reset(db);
      await a.query(`INSERT INTO pi1_rgw_control_v1.gateway(issuer,subject,session_id,generation,credential_epoch,enabled,state,valid_from,valid_until)
        VALUES($1,$2,$3,$4,1,true,'active',clock_timestamp()-interval '1 minute',clock_timestamp()+interval '1 hour')
        ON CONFLICT(singleton) DO UPDATE SET issuer=excluded.issuer,subject=excluded.subject,session_id=excluded.session_id,
          generation=excluded.generation,credential_epoch=gateway.credential_epoch+1,enabled=true,state='active',
          valid_from=excluded.valid_from,valid_until=excluded.valid_until,max_token_seconds=300`,
        [issuer, machine.subject, machine.session, machine.generation]);
    };
    const expectation = async (beforeImage = undefined) => {
      beforeImage ??= await registration();
      return { operationId: randomUUID(), beforeImage, afterImage: { ...beforeImage, enabled: false, state: 'revoked', credential_epoch: beforeImage.credential_epoch + 1 } };
    };
    const apply = (c, expected, suppliedTarget = targetId) => c.query(
      'SELECT pi1_rgc_private_v1.stop_gateway($1::uuid,$2::uuid,$3::jsonb)::text AS body',
      [suppliedTarget, expected.operationId, JSON.stringify(expected.beforeImage)]);
    async function committedStop(expected) {
      const c = await connection(STOP); let attempted = false;
      try {
        assert.equal((await c.query('BEGIN ISOLATION LEVEL READ COMMITTED')).command, 'BEGIN');
        const out = await apply(c, expected); attempted = true;
        assert.equal((await c.query('COMMIT')).command, 'COMMIT'); return JSON.parse(out.rows[0].body);
      } catch (error) { if (!attempted) assert.equal((await c.query('ROLLBACK')).command, 'ROLLBACK'); throw error; }
      finally { await c.end(); }
    }
    function observer({ timeoutMs = 3000, beforeConnect, beforeQuery, afterQuery, beforeEnd } = {}) {
      const traces = [];
      const component = createLocalRegistryStopObserver({ enabled: true, targetId, timeoutMs }, async () => {
        observationConnections++;
        if (beforeConnect) await beforeConnect();
        const c = await connection(OBSERVE), trace = { pid: c.processID, steps: [], endCalls: 0, client: c };
        traces.push(trace);
        return {
          async query(text, parameters) {
            trace.steps.push(text.startsWith('SELECT') ? 'OBSERVE' : text);
            if (beforeQuery) await beforeQuery(text, parameters, c, trace);
            const out = await c.query(text, parameters);
            return afterQuery ? afterQuery(text, out, c, trace) : out;
          },
          async end() { trace.endCalls++; if (beforeEnd) await beforeEnd(c, trace); await c.end(); },
        };
      });
      return { component, traces };
    }
    async function blockedBy(pid, blocker) {
      const until = performance.now() + 1200;
      while (performance.now() < until) {
        if ((await a.query('SELECT $2::int=ANY(pg_blocking_pids($1::int)) AS yes', [pid, blocker])).rows[0].yes) return;
        await delay(5);
      }
      assert.fail('RGC_EXPECTED_SPECIFIC_OWNED_LOCK_WAIT');
    }
    async function close() {
      for (const c of open) await c.end();
      assert.equal(open.size, 0); const counts = await attempts();
      await db.close();
      return { ...counts, observation_connections: observationConnections, open_connections: open.size, network_denials: networkDenials() };
    }
    return { db, a, targetId, registration, receipts, attempts, activate, expectation, connection, apply, committedStop, observer, blockedBy,
      openConnections: () => open.size, observationConnections: () => observationConnections, close };
  } catch (error) { for (const c of open) await c.end(); await db.close(); throw error; }
}
