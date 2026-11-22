-- Exact, non-idempotent installation into an EMPTY NEW namespace. No credential literals.
-- Maintenance uses its CREATEROLE/DB CREATE; runtime never gets those capabilities.
BEGIN;
SET LOCAL statement_timeout = '5s';
SET LOCAL lock_timeout = '1s';
SET LOCAL idle_in_transaction_session_timeout = '10s';
SET LOCAL search_path = pg_catalog;
SET LOCAL synchronous_commit = 'on';
DO $gate$
BEGIN
  IF current_setting('server_version_num')::integer / 10000 <> 17
    OR current_setting('fsync') <> 'on' OR current_setting('full_page_writes') <> 'on'
    OR NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = current_user AND NOT rolsuper AND rolcreaterole)
    OR NOT has_database_privilege(current_user, current_database(), 'CREATE')
    OR NOT EXISTS (SELECT 1 FROM pg_database d,
      LATERAL aclexplode(COALESCE(d.datacl, acldefault('d', d.datdba))) a
      WHERE d.datname = current_database() AND a.grantee = 0 AND a.privilege_type = 'CONNECT')
    OR EXISTS (SELECT 1 FROM pg_database d,
      LATERAL aclexplode(COALESCE(d.datacl, acldefault('d', d.datdba))) a
      WHERE d.datname = current_database() AND a.grantee = 0 AND a.privilege_type = 'TEMPORARY')
    OR EXISTS (SELECT 1 FROM pg_namespace n,
      LATERAL aclexplode(COALESCE(n.nspacl, acldefault('n', n.nspowner))) a
      WHERE a.grantee = 0 AND a.privilege_type = 'CREATE')
    OR EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = 'pi1_session_probe_v1')
    OR EXISTS (SELECT 1 FROM pg_roles WHERE rolname IN ('pi1_probe_owner_v1', 'pi1_probe_runtime_v1'))
  THEN RAISE EXCEPTION USING MESSAGE = 'PI1_PROBE_INSTALL_GATE', ERRCODE = 'P0001'; END IF;
END $gate$;
SELECT set_config('pi1_probe.install_actor', current_user, true);
CREATE ROLE pi1_probe_owner_v1 NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION NOINHERIT;
CREATE ROLE pi1_probe_runtime_v1 NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION NOINHERIT CONNECTION LIMIT 3;
-- PG17 already grants the creator ADMIN on these two NEW roles. Do not grant
-- ADMIN back to its own grantor (0LP01); only adjust SET/INHERIT for maintenance.
GRANT pi1_probe_owner_v1 TO CURRENT_USER WITH INHERIT FALSE, SET TRUE;
GRANT pi1_probe_runtime_v1 TO CURRENT_USER WITH INHERIT FALSE, SET FALSE;
CREATE SCHEMA pi1_session_probe_v1 AUTHORIZATION pi1_probe_owner_v1;
SET LOCAL ROLE pi1_probe_owner_v1;
REVOKE ALL ON SCHEMA pi1_session_probe_v1 FROM PUBLIC;
-- Only this NEW owner's default; existing creation identities/default ACLs stay unchanged.
ALTER DEFAULT PRIVILEGES REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;

CREATE TABLE pi1_session_probe_v1.control (
  singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
  run_tag uuid NOT NULL UNIQUE,
  window_until timestamptz NOT NULL,
  enabled boolean NOT NULL DEFAULT true,
  calls integer NOT NULL DEFAULT 0 CHECK (calls BETWEEN 0 AND 20)
);
CREATE TABLE pi1_session_probe_v1.calls (
  step integer PRIMARY KEY CHECK (step BETWEEN 1 AND 20),
  state text NOT NULL CHECK (state IN ('started','done','reserved_tls_negative')),
  outcome text CHECK (outcome IN ('ok','injected','closed','failed'))
);
CREATE TABLE pi1_session_probe_v1.sessions (
  case_key text PRIMARY KEY CHECK (case_key IN ('happy','race','exchange_loss','save_commit_loss',
    'save_rollback_loss','publish_commit_loss','response_loss','reserve_commit_loss')),
  version integer NOT NULL DEFAULT 0 CHECK (version BETWEEN 0 AND 1),
  phase text NOT NULL DEFAULT 'active' CHECK (phase IN ('active','in_flight','sealed')),
  active_lookup bytea UNIQUE CHECK (octet_length(active_lookup) = 32),
  candidate_lookup bytea UNIQUE CHECK (octet_length(candidate_lookup) = 32),
  retired_lookup bytea CHECK (octet_length(retired_lookup) = 32),
  material_cipher bytea NOT NULL CHECK (octet_length(material_cipher) BETWEEN 64 AND 1024),
  pending_operation uuid,
  exchange_noted boolean NOT NULL DEFAULT false,
  exchange_markers integer NOT NULL DEFAULT 0 CHECK (exchange_markers BETWEEN 0 AND 1),
  CHECK ((phase = 'active' AND active_lookup IS NOT NULL AND candidate_lookup IS NULL
      AND pending_operation IS NULL AND NOT exchange_noted)
    OR (phase = 'in_flight' AND active_lookup IS NULL AND candidate_lookup IS NULL AND pending_operation IS NOT NULL)
    OR (phase = 'sealed' AND active_lookup IS NULL AND candidate_lookup IS NOT NULL
      AND pending_operation IS NOT NULL AND exchange_noted)),
  CHECK (NOT exchange_noted OR exchange_markers = 1),
  CHECK (retired_lookup IS NULL OR active_lookup IS NULL OR retired_lookup <> active_lookup),
  CHECK (retired_lookup IS NULL OR candidate_lookup IS NULL OR retired_lookup <> candidate_lookup),
  CHECK ((phase = 'active' AND version = 0 AND retired_lookup IS NULL)
    OR (retired_lookup IS NOT NULL AND (phase <> 'active' OR version = 1)))
);
ALTER TABLE pi1_session_probe_v1.control ENABLE ROW LEVEL SECURITY;
ALTER TABLE pi1_session_probe_v1.control FORCE ROW LEVEL SECURITY;
ALTER TABLE pi1_session_probe_v1.calls ENABLE ROW LEVEL SECURITY;
ALTER TABLE pi1_session_probe_v1.calls FORCE ROW LEVEL SECURITY;
ALTER TABLE pi1_session_probe_v1.sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE pi1_session_probe_v1.sessions FORCE ROW LEVEL SECURITY;
CREATE POLICY probe_owner_only ON pi1_session_probe_v1.control TO pi1_probe_owner_v1 USING (true) WITH CHECK (true);
CREATE POLICY probe_owner_only ON pi1_session_probe_v1.calls TO pi1_probe_owner_v1 USING (true) WITH CHECK (true);
CREATE POLICY probe_owner_only ON pi1_session_probe_v1.sessions TO pi1_probe_owner_v1 USING (true) WITH CHECK (true);

CREATE FUNCTION pi1_session_probe_v1.initialize(p_run uuid, p_until timestamptz)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $f$
BEGIN
  PERFORM set_config('synchronous_commit','on',true);
  IF p_run IS NULL OR p_until IS NULL OR p_until <= clock_timestamp()
    OR current_setting('fsync') <> 'on' OR current_setting('full_page_writes') <> 'on'
    OR p_until > clock_timestamp() + interval '1 hour'
    OR EXISTS (SELECT 1 FROM pi1_session_probe_v1.control)
  THEN RAISE EXCEPTION USING MESSAGE = 'PI1_PROBE_INITIALIZE_GATE', ERRCODE = 'P0001'; END IF;
  INSERT INTO pi1_session_probe_v1.control(run_tag, window_until) VALUES (p_run, p_until);
  RETURN true;
END $f$;

-- Every operation takes a transaction-scoped control-row lock. Disable/cleanup is a
-- durable barrier; no session lock/GUC, cross-transaction connection identity or timer reclaim.
CREATE FUNCTION pi1_session_probe_v1.guard(p_run uuid, p_allow_disabled boolean DEFAULT false)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $f$
DECLARE c pi1_session_probe_v1.control%ROWTYPE;
BEGIN
  PERFORM set_config('statement_timeout','2500',true);
  PERFORM set_config('lock_timeout','750',true);
  PERFORM set_config('idle_in_transaction_session_timeout','5000',true);
  PERFORM set_config('synchronous_commit','on',true);
  SELECT * INTO c FROM pi1_session_probe_v1.control WHERE singleton FOR SHARE;
  IF NOT FOUND OR p_run IS NULL OR p_allow_disabled IS NULL
    OR current_setting('fsync') <> 'on' OR current_setting('full_page_writes') <> 'on'
    OR session_user <> 'pi1_probe_runtime_v1' OR c.run_tag IS DISTINCT FROM p_run
    OR (NOT p_allow_disabled AND (NOT c.enabled OR c.window_until <= clock_timestamp()))
  THEN RAISE EXCEPTION USING MESSAGE = 'PI1_PROBE_DISABLED', ERRCODE = 'P0001'; END IF;
END $f$;

CREATE FUNCTION pi1_session_probe_v1.claim(p_run uuid, p_step integer)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $f$
DECLARE c pi1_session_probe_v1.control%ROWTYPE;
BEGIN
  -- Lock EXCLUSIVE FIRST to avoid a shared-to-exclusive upgrade deadlock in the race.
  SELECT * INTO c FROM pi1_session_probe_v1.control WHERE singleton FOR UPDATE;
  PERFORM pi1_session_probe_v1.guard(p_run);
  IF p_step IS NULL OR p_step NOT BETWEEN 1 AND 20 OR p_step = 19
    OR c.calls >= 20 THEN RETURN jsonb_build_object('ok',false); END IF;
  UPDATE pi1_session_probe_v1.control SET calls = calls + 1 WHERE singleton;
  IF EXISTS (SELECT 1 FROM pi1_session_probe_v1.calls WHERE step = p_step)
    THEN RETURN jsonb_build_object('ok',false); END IF;
  INSERT INTO pi1_session_probe_v1.calls VALUES (p_step,'started',NULL);
  -- Slot 19 cannot touch SQL: its ONLY connection must fail certificate hostname
  -- validation. Reserve/account it ahead of time; the trusted one-shot runner sends it once.
  IF p_step = 18 THEN
    IF c.calls >= 19 OR EXISTS (SELECT 1 FROM pi1_session_probe_v1.calls WHERE step = 19)
      THEN RAISE EXCEPTION USING MESSAGE = 'PI1_PROBE_BUDGET', ERRCODE = 'P0001'; END IF;
    INSERT INTO pi1_session_probe_v1.calls VALUES (19,'reserved_tls_negative',NULL);
    UPDATE pi1_session_probe_v1.control SET calls = calls + 1 WHERE singleton;
  END IF;
  RETURN jsonb_build_object('ok',true);
END $f$;

CREATE FUNCTION pi1_session_probe_v1.complete(p_run uuid, p_step integer, p_outcome text)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $f$
BEGIN
  PERFORM pi1_session_probe_v1.guard(p_run,true);
  IF p_outcome NOT IN ('ok','injected','closed','failed') OR p_outcome IS NULL
    THEN RAISE EXCEPTION USING MESSAGE = 'PI1_PROBE_OUTCOME', ERRCODE = 'P0001'; END IF;
  UPDATE pi1_session_probe_v1.calls SET state = 'done', outcome = p_outcome WHERE step = p_step AND state = 'started';
  RETURN jsonb_build_object('ok', FOUND);
END $f$;

CREATE FUNCTION pi1_session_probe_v1.seed(p_run uuid, p_case text, p_hash bytea, p_cipher bytea)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $f$
BEGIN
  PERFORM pi1_session_probe_v1.guard(p_run);
  INSERT INTO pi1_session_probe_v1.sessions(case_key,active_lookup,material_cipher) VALUES (p_case,p_hash,p_cipher);
  RETURN jsonb_build_object('ok',true);
END $f$;

CREATE FUNCTION pi1_session_probe_v1.reserve(p_run uuid, p_case text, p_old bytea, p_version integer, p_operation uuid)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $f$
DECLARE c bytea;
BEGIN
  PERFORM pi1_session_probe_v1.guard(p_run);
  IF p_operation IS NULL THEN RAISE EXCEPTION USING MESSAGE = 'PI1_PROBE_OPERATION', ERRCODE = 'P0001'; END IF;
  UPDATE pi1_session_probe_v1.sessions SET phase = 'in_flight', retired_lookup = active_lookup, active_lookup = NULL,
    pending_operation = p_operation
    WHERE case_key = p_case AND phase = 'active' AND version = p_version AND version = 0 AND active_lookup = p_old
    RETURNING material_cipher INTO c;
  IF NOT FOUND THEN RETURN jsonb_build_object('ok',false); END IF;
  RETURN jsonb_build_object('ok',true,'version',p_version,'ciphertext',encode(c,'base64'));
END $f$;

CREATE FUNCTION pi1_session_probe_v1.note_exchange(p_run uuid, p_case text, p_operation uuid)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $f$
BEGIN
  PERFORM pi1_session_probe_v1.guard(p_run);
  UPDATE pi1_session_probe_v1.sessions SET exchange_noted = true, exchange_markers = exchange_markers + 1
    WHERE case_key = p_case AND phase = 'in_flight' AND pending_operation = p_operation
      AND NOT exchange_noted AND exchange_markers = 0;
  RETURN jsonb_build_object('ok',FOUND);
END $f$;

CREATE FUNCTION pi1_session_probe_v1.save(p_run uuid, p_case text, p_operation uuid, p_next bytea, p_cipher bytea)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $f$
BEGIN
  PERFORM pi1_session_probe_v1.guard(p_run);
  UPDATE pi1_session_probe_v1.sessions SET phase = 'sealed', version = version + 1,
    candidate_lookup = p_next, material_cipher = p_cipher
    WHERE case_key = p_case AND phase = 'in_flight' AND version = 0
      AND pending_operation = p_operation AND exchange_noted AND exchange_markers = 1;
  RETURN jsonb_build_object('ok',FOUND);
END $f$;

CREATE FUNCTION pi1_session_probe_v1.publish(p_run uuid, p_case text, p_operation uuid)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $f$
BEGIN
  PERFORM pi1_session_probe_v1.guard(p_run);
  UPDATE pi1_session_probe_v1.sessions SET phase = 'active', active_lookup = candidate_lookup,
    candidate_lookup = NULL, pending_operation = NULL, exchange_noted = false
    WHERE case_key = p_case AND phase = 'sealed' AND version = 1 AND pending_operation = p_operation;
  RETURN jsonb_build_object('ok',FOUND);
END $f$;

CREATE FUNCTION pi1_session_probe_v1.observe(p_run uuid, p_case text, p_hash bytea)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $f$
DECLARE s pi1_session_probe_v1.sessions%ROWTYPE;
BEGIN
  PERFORM pi1_session_probe_v1.guard(p_run);
  SELECT * INTO s FROM pi1_session_probe_v1.sessions WHERE case_key = p_case;
  IF NOT FOUND THEN RAISE EXCEPTION USING MESSAGE = 'PI1_PROBE_MISSING_FIXTURE', ERRCODE = 'P0001'; END IF;
  RETURN jsonb_build_object('phase',s.phase,'version',s.version,'exchange_markers',s.exchange_markers,
    'in_flight',s.pending_operation IS NOT NULL,'usable',s.phase = 'active' AND s.active_lookup = p_hash);
END $f$;

CREATE FUNCTION pi1_session_probe_v1.finish(p_run uuid)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $f$
DECLARE c pi1_session_probe_v1.control%ROWTYPE;
BEGIN
  SELECT * INTO c FROM pi1_session_probe_v1.control WHERE singleton FOR UPDATE;
  PERFORM pi1_session_probe_v1.guard(p_run);
  UPDATE pi1_session_probe_v1.control SET enabled = false WHERE singleton;
  RETURN jsonb_build_object('ok',true,'calls_accounted',c.calls,'disabled',true,
    'pending_preserved',(SELECT count(*) FROM pi1_session_probe_v1.sessions WHERE pending_operation IS NOT NULL),
    'open_calls',(SELECT count(*) FROM pi1_session_probe_v1.calls WHERE state = 'started' AND step <> 20));
END $f$;

REVOKE ALL ON ALL TABLES IN SCHEMA pi1_session_probe_v1 FROM PUBLIC, pi1_probe_runtime_v1;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA pi1_session_probe_v1 FROM PUBLIC;
GRANT USAGE ON SCHEMA pi1_session_probe_v1 TO pi1_probe_runtime_v1;
GRANT EXECUTE ON FUNCTION
  pi1_session_probe_v1.claim(uuid,integer), pi1_session_probe_v1.complete(uuid,integer,text),
  pi1_session_probe_v1.seed(uuid,text,bytea,bytea), pi1_session_probe_v1.reserve(uuid,text,bytea,integer,uuid),
  pi1_session_probe_v1.note_exchange(uuid,text,uuid), pi1_session_probe_v1.save(uuid,text,uuid,bytea,bytea),
  pi1_session_probe_v1.publish(uuid,text,uuid), pi1_session_probe_v1.observe(uuid,text,bytea),
  pi1_session_probe_v1.finish(uuid)
TO pi1_probe_runtime_v1;
DO $grant$
BEGIN
  EXECUTE format('GRANT USAGE ON SCHEMA pi1_session_probe_v1 TO %I', current_setting('pi1_probe.install_actor'));
  EXECUTE format('GRANT EXECUTE ON FUNCTION pi1_session_probe_v1.initialize(uuid,timestamptz) TO %I',
    current_setting('pi1_probe.install_actor'));
END $grant$;
RESET ROLE;
GRANT pi1_probe_owner_v1 TO CURRENT_USER WITH INHERIT FALSE, SET FALSE;
COMMIT;
-- Runtime remains NOLOGIN with NO password. Enable ONLY via a protected vendor/psql channel.
