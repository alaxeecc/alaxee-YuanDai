-- NOT AUTOMATIC. Only after 090's ACK and actual Worker/request quiescence evidence.
-- A human-controlled maintenance session must first explicitly set
--   SET pi1_probe.worker_quiescent = 'externally-proven';
-- This acknowledgement is a MISOPERATION GUARD, NOT evidence or an authorization oracle.
-- If the external evidence is missing, leave this file UNRUN and retain minimal state.
BEGIN;
SET LOCAL statement_timeout = '5s';
SET LOCAL lock_timeout = '1s';
SET LOCAL idle_in_transaction_session_timeout = '10s';
SET LOCAL search_path = pg_catalog;
SET LOCAL synchronous_commit = 'on';
DO $gate$
BEGIN
  IF current_setting('pi1_probe.worker_quiescent', true) IS DISTINCT FROM 'externally-proven'
    OR EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pi1_probe_runtime_v1' AND rolcanlogin)
    OR has_schema_privilege('pi1_probe_runtime_v1','pi1_session_probe_v1','USAGE')
    OR EXISTS (SELECT 1 FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.member
      WHERE r.rolname IN ('pi1_probe_owner_v1','pi1_probe_runtime_v1'))
    OR EXISTS (SELECT 1 FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.roleid
      WHERE r.rolname IN ('pi1_probe_owner_v1','pi1_probe_runtime_v1')
        AND m.member <> (SELECT oid FROM pg_roles WHERE rolname = current_user))
    OR EXISTS (SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
      WHERE n.nspname = 'pi1_session_probe_v1' AND has_function_privilege('pi1_probe_runtime_v1',p.oid,'EXECUTE'))
  THEN RAISE EXCEPTION USING MESSAGE = 'PI1_PROBE_CLEANUP_NOT_PROVEN', ERRCODE = 'P0001'; END IF;
END $gate$;
GRANT pi1_probe_owner_v1 TO CURRENT_USER WITH INHERIT FALSE, SET TRUE;
SET LOCAL ROLE pi1_probe_owner_v1;
LOCK TABLE pi1_session_probe_v1.control, pi1_session_probe_v1.calls, pi1_session_probe_v1.sessions
  IN ACCESS EXCLUSIVE MODE;
DO $state$
BEGIN
  IF EXISTS (SELECT 1 FROM pi1_session_probe_v1.control WHERE enabled)
    OR EXISTS (SELECT 1 FROM pi1_session_probe_v1.calls WHERE state = 'started')
  THEN RAISE EXCEPTION USING MESSAGE = 'PI1_PROBE_CLEANUP_OPEN_STATE', ERRCODE = 'P0001'; END IF;
END $state$;
DROP FUNCTION pi1_session_probe_v1.claim(uuid,integer) RESTRICT;
DROP FUNCTION pi1_session_probe_v1.complete(uuid,integer,text) RESTRICT;
DROP FUNCTION pi1_session_probe_v1.seed(uuid,text,bytea,bytea) RESTRICT;
DROP FUNCTION pi1_session_probe_v1.reserve(uuid,text,bytea,integer,uuid) RESTRICT;
DROP FUNCTION pi1_session_probe_v1.note_exchange(uuid,text,uuid) RESTRICT;
DROP FUNCTION pi1_session_probe_v1.save(uuid,text,uuid,bytea,bytea) RESTRICT;
DROP FUNCTION pi1_session_probe_v1.publish(uuid,text,uuid) RESTRICT;
DROP FUNCTION pi1_session_probe_v1.observe(uuid,text,bytea) RESTRICT;
DROP FUNCTION pi1_session_probe_v1.finish(uuid) RESTRICT;
DROP FUNCTION pi1_session_probe_v1.guard(uuid,boolean) RESTRICT;
DROP FUNCTION pi1_session_probe_v1.initialize(uuid,timestamptz) RESTRICT;
DROP POLICY probe_owner_only ON pi1_session_probe_v1.sessions;
DROP POLICY probe_owner_only ON pi1_session_probe_v1.calls;
DROP POLICY probe_owner_only ON pi1_session_probe_v1.control;
DROP TABLE pi1_session_probe_v1.sessions RESTRICT;
DROP TABLE pi1_session_probe_v1.calls RESTRICT;
DROP TABLE pi1_session_probe_v1.control RESTRICT;
DROP SCHEMA pi1_session_probe_v1 RESTRICT;
-- Reset ONLY the new owner's default ACL, removing its catalog dependency.
ALTER DEFAULT PRIVILEGES GRANT EXECUTE ON FUNCTIONS TO PUBLIC;
RESET ROLE;
DROP ROLE pi1_probe_runtime_v1;
DROP ROLE pi1_probe_owner_v1;
COMMIT;
-- RESTRICT/dependency/gate/unknown failure: retain/report, no CASCADE, DROP OWNED,
-- broad grants, age-based clearing, repeated exchange or secret/database snapshot restore.
