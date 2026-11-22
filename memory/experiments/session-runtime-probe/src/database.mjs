import pg from 'pg';
import { checkServerIdentity } from 'node:tls';
import { Buffer } from 'node:buffer';
import { requireThat } from './crypto.mjs';
import { OutcomeUnknown } from './protocol.mjs';

const PREFIX = 'pi1_session_probe_v1';
// This closed map is the entire runtime SQL mutation surface. No SQL/URL from requests.
const QUERIES = Object.freeze({
  claim: `SELECT ${PREFIX}.claim($1::uuid,$2::integer) AS result`,
  complete: `SELECT ${PREFIX}.complete($1::uuid,$2::integer,$3::text) AS result`,
  seed: `SELECT ${PREFIX}.seed($1::uuid,$2::text,$3::bytea,$4::bytea) AS result`,
  reserve: `SELECT ${PREFIX}.reserve($1::uuid,$2::text,$3::bytea,$4::integer,$5::uuid) AS result`,
  note_exchange: `SELECT ${PREFIX}.note_exchange($1::uuid,$2::text,$3::uuid) AS result`,
  save: `SELECT ${PREFIX}.save($1::uuid,$2::text,$3::uuid,$4::bytea,$5::bytea) AS result`,
  publish: `SELECT ${PREFIX}.publish($1::uuid,$2::text,$3::uuid) AS result`,
  observe: `SELECT ${PREFIX}.observe($1::uuid,$2::text,$3::bytea) AS result`,
  finish: `SELECT ${PREFIX}.finish($1::uuid) AS result`,
});
// Own-role/new-object effective privileges only. In particular, NO auth.* access,
// account rows/counts, policy expressions, other role inventory or activity/log inspection.
export const DIAGNOSTICS_SQL = `SELECT jsonb_build_object(
  'exact_runtime', current_user = 'pi1_probe_runtime_v1' AND session_user = 'pi1_probe_runtime_v1',
  'non_privileged', NOT (r.rolsuper OR r.rolbypassrls OR r.rolcreatedb OR r.rolcreaterole OR r.rolreplication),
  'no_memberships', NOT EXISTS (SELECT 1 FROM pg_catalog.pg_auth_members m WHERE m.member = r.oid),
  'no_database_ddl', NOT pg_catalog.has_database_privilege(current_user,current_database(),'CREATE')
    AND NOT pg_catalog.has_database_privilege(current_user,current_database(),'TEMPORARY'),
  'no_schema_create', NOT EXISTS (SELECT 1 FROM pg_catalog.pg_namespace n
    WHERE pg_catalog.has_schema_privilege(current_user,n.oid,'CREATE')),
  'new_owner_distinct', (SELECT n.nspowner <> r.oid AND n.nspowner =
    (SELECT oid FROM pg_catalog.pg_roles WHERE rolname = 'pi1_probe_owner_v1')
    FROM pg_catalog.pg_namespace n WHERE n.nspname = 'pi1_session_probe_v1'),
  'new_tables_locked', (SELECT count(*) = 3 AND bool_and(c.relrowsecurity AND c.relforcerowsecurity
    AND c.relpersistence = 'p' AND c.relowner = (SELECT oid FROM pg_catalog.pg_roles WHERE rolname = 'pi1_probe_owner_v1')
    AND NOT pg_catalog.has_table_privilege(current_user,c.oid,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER'))
    FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'pi1_session_probe_v1' AND c.relkind = 'r'),
  'new_functions_not_public', NOT EXISTS (SELECT 1 FROM pg_catalog.pg_proc p
    JOIN pg_catalog.pg_namespace n ON n.oid = p.pronamespace,
    LATERAL pg_catalog.aclexplode(COALESCE(p.proacl,pg_catalog.acldefault('f',p.proowner))) a
    WHERE n.nspname = 'pi1_session_probe_v1' AND a.grantee = 0 AND a.privilege_type = 'EXECUTE'),
  'durable_server_writes', pg_catalog.current_setting('fsync') = 'on' AND pg_catalog.current_setting('full_page_writes') = 'on',
  'backend_tls', (SELECT s.ssl FROM pg_catalog.pg_stat_ssl s WHERE s.pid = pg_catalog.pg_backend_pid()),
  'postgres_17', pg_catalog.current_setting('server_version_num')::integer / 10000 = 17
) AS result FROM pg_catalog.pg_roles r WHERE r.rolname = current_user`;

export function readConfig(env, now = Date.now()) {
  requireThat(typeof env.PROBE_CONFIG === 'string' && env.PROBE_CONFIG.length <= 16384, 'PROBE_CONFIG');
  const c = JSON.parse(env.PROBE_CONFIG);
  requireThat(c && Object.keys(c).sort().join(',') ===
    'controlKey,database,encryptionKey,lookupKey,origin,runTag,windowUntil', 'PROBE_CONFIG_FIELDS');
  const u = new URL(c.origin);
  requireThat(u.protocol === 'https:' && !u.username && !u.password && u.origin === c.origin &&
    !u.search && !u.hash && u.pathname === '/', 'PROBE_ORIGIN');
  requireThat(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(c.runTag), 'PROBE_RUN');
  const end = Date.parse(c.windowUntil);
  requireThat(Number.isFinite(end) && end > now && end <= now + 3600000, 'PROBE_WINDOW');
  const d = c.database;
  requireThat(d && Object.keys(d).sort().join(',') === 'ca,host,name,password,port,user', 'PROBE_DB_FIELDS');
  requireThat(typeof d.host === 'string' && d.host.length <= 253 &&
    /^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)*[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(d.host), 'PROBE_DB_HOST');
  requireThat(Number.isInteger(d.port) && d.port >= 1 && d.port <= 65535, 'PROBE_DB_PORT');
  requireThat(typeof d.name === 'string' && /^[a-z][a-z0-9_]{0,62}$/.test(d.name), 'PROBE_DB_NAME');
  requireThat(typeof d.user === 'string' && /^pi1_probe_runtime_v1(?:\.[a-z0-9]{1,64})?$/.test(d.user), 'PROBE_DB_ROLE');
  requireThat(typeof d.password === 'string' && d.password.length >= 24 && d.password.length <= 256 &&
    !/[\u0000-\u001f\u007f]/.test(d.password), 'PROBE_DB_PASSWORD');
  requireThat(typeof d.ca === 'string' && d.ca.startsWith('-----BEGIN CERTIFICATE-----\n') &&
    d.ca.includes('\n-----END CERTIFICATE-----') && d.ca.length <= 8192, 'PROBE_DB_CA');
  return c;
}

export async function connectDatabase(config, { wrongHostname = false } = {}) {
  let identities = 0, identityRejected = false, transportLost = false, closed = false;
  const d = config.database;
  const client = new pg.Client({
    host: d.host, port: d.port, database: d.name, user: d.user, password: d.password,
    // No connectionString, URL-derived sslmode, pgpass, native driver, pipeline or Pool.
    ssl: { ca: d.ca, rejectUnauthorized: true, minVersion: 'TLSv1.2',
      checkServerIdentity(host, certificate) {
        identities++;
        const error = checkServerIdentity(wrongHostname ? 'pi1-hostname-mismatch.invalid' : d.host, certificate);
        if (error || host !== d.host) {
          identityRejected = true;
          return error || new Error('PROBE_TLS_HOSTNAME');
        }
      } },
    sslnegotiation: 'postgres', replication: 'false', options: '-c search_path=pg_catalog',
    client_encoding: 'UTF8', application_name: 'pi1-synthetic-probe', fallback_application_name: 'pi1-synthetic-probe',
    connectionTimeoutMillis: 8000, query_timeout: 8000, statement_timeout: 2500,
    lock_timeout: 750, idle_in_transaction_session_timeout: 5000, keepAlive: false,
    enableChannelBinding: true, pipeline: false, binary: false,
  });
  client.on('error', () => { transportLost = true; }); // Never log raw driver errors/config.
  async function close() {
    if (!closed) { closed = true; await client.end(); }
  }
  let stage = 'connect';
  try {
    await client.connect(); stage = 'verify_tls';
    const stream = client.connection.stream;
    requireThat(!wrongHostname && identities === 1 && stream.authorized === true &&
      !stream.authorizationError, 'PROBE_TLS_NOT_OBSERVED');
  } catch (cause) {
    let connectionClosed = false;
    try { await close(); connectionClosed = true; } catch { /* no retry/second connection */ }
    const error = new Error(identityRejected ? 'PROBE_TLS_HOSTNAME_REJECTED' : 'PROBE_CONNECTION_FAILED');
    error.identityRejected = identityRejected; error.identityChecks = identities; error.connectionClosed = connectionClosed;
    // Closed vocabulary only: never expose cause.message, host, username, certificates,
    // password, query text, or driver error detail to logs/control responses.
    const text = String(cause?.message ?? '');
    error.safeDiagnostics = { stage, identity_checks: identities,
      driver_code: /^(?:ERR_[A-Z0-9_]+|E(?:CONN|HOST|TIMEDOUT)[A-Z0-9_]*|SELF_SIGNED_CERT_IN_CHAIN|UNABLE_TO_VERIFY_LEAF_SIGNATURE|UNABLE_TO_GET_ISSUER_CERT_LOCALLY|DEPTH_ZERO_SELF_SIGNED_CERT)$/.test(String(cause?.code)) ? cause.code : 'REDACTED',
      unsupported_api: /not implemented|not supported|unsupported/i.test(text),
      tls_options_mentioned: ['ca','checkServerIdentity','getPeerCertificate','minVersion','exportKeyingMaterial']
        .filter(name => new RegExp('\\b'+name+'\\b').test(text)) };
    throw error;
  }
  return {
    tls: Object.freeze({ authorized: true, hostname_checked: true, connections_created: 1 }),
    async call(name, values, fault = 'none') {
      requireThat(Object.hasOwn(QUERIES, name) && ['none','commit_ack_loss','rollback_ack_loss'].includes(fault));
      requireThat(!closed && !transportLost, 'PROBE_CONNECTION_CLOSED');
      let began = false, commitSent = false;
      try {
        await client.query('BEGIN'); began = true;
        const result = await client.query({ text: QUERIES[name],
          values: values.map(v => v instanceof Uint8Array ? Buffer.from(v) : v) });
        requireThat(result.rows.length === 1 && typeof result.rows[0].result === 'object', 'PROBE_DB_RESULT');
        if (fault === 'rollback_ack_loss') {
          await client.query('ROLLBACK'); began = false;
          throw new OutcomeUnknown(name, true); // Deliberately HIDE known rollback from protocol.
        }
        commitSent = true;
        await client.query('COMMIT'); began = false;
        if (fault === 'commit_ack_loss') throw new OutcomeUnknown(name, true); // HIDE real commit ACK.
        return result.rows[0].result;
      } catch (error) {
        if (error instanceof OutcomeUnknown) throw error;
        if (commitSent) {
          transportLost = true; // Unknown COMMIT: no further SQL, retry or rollback; close in finally.
          throw new OutcomeUnknown(name, false);
        }
        if (began && !transportLost) { try { await client.query('ROLLBACK'); } catch { transportLost = true; } }
        throw new Error('PROBE_SQL_FAILED');
      }
    },
    async diagnostics() {
      requireThat(!closed && !transportLost);
      const result = await client.query(DIAGNOSTICS_SQL);
      requireThat(result.rows.length === 1, 'PROBE_ROLE_MISSING');
      const flags = result.rows[0].result;
      requireThat(Object.keys(flags).length === 11 && Object.values(flags).every(v => v === true), 'PROBE_PRIVILEGE_GATE');
      return flags;
    },
    isUsable: () => !closed && !transportLost,
    close,
  };
}
