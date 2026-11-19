-- FIRST set the existing Worker's PROBE_ENABLED=false / restore its blank entry.
-- Then this exact new-unit SQL is a transaction barrier, NOT a snapshot rollback.
BEGIN;
SET LOCAL statement_timeout = '5s';
SET LOCAL lock_timeout = '1s';
SET LOCAL idle_in_transaction_session_timeout = '10s';
SET LOCAL search_path = pg_catalog;
SET LOCAL synchronous_commit = 'on';
GRANT pi1_probe_owner_v1 TO CURRENT_USER WITH INHERIT FALSE, SET TRUE;
SET LOCAL ROLE pi1_probe_owner_v1;
LOCK TABLE pi1_session_probe_v1.control, pi1_session_probe_v1.calls, pi1_session_probe_v1.sessions
  IN ACCESS EXCLUSIVE MODE;
UPDATE pi1_session_probe_v1.control SET enabled = false WHERE singleton;
REVOKE ALL ON FUNCTION
  pi1_session_probe_v1.claim(uuid,integer), pi1_session_probe_v1.complete(uuid,integer,text),
  pi1_session_probe_v1.seed(uuid,text,bytea,bytea), pi1_session_probe_v1.reserve(uuid,text,bytea,integer,uuid),
  pi1_session_probe_v1.note_exchange(uuid,text,uuid), pi1_session_probe_v1.save(uuid,text,uuid,bytea,bytea),
  pi1_session_probe_v1.publish(uuid,text,uuid), pi1_session_probe_v1.observe(uuid,text,bytea),
  pi1_session_probe_v1.finish(uuid)
FROM pi1_probe_runtime_v1;
REVOKE USAGE ON SCHEMA pi1_session_probe_v1 FROM pi1_probe_runtime_v1;
SELECT jsonb_build_object(
  'disabled', NOT EXISTS (SELECT 1 FROM pi1_session_probe_v1.control WHERE enabled),
  'open_calls', (SELECT count(*) FROM pi1_session_probe_v1.calls WHERE state = 'started'),
  'unresolved_sessions_preserved', (SELECT count(*) FROM pi1_session_probe_v1.sessions WHERE pending_operation IS NOT NULL)
) AS bounded_cleanup_state;
RESET ROLE;
ALTER ROLE pi1_probe_runtime_v1 NOLOGIN;
GRANT pi1_probe_owner_v1 TO CURRENT_USER WITH INHERIT FALSE, SET FALSE;
COMMIT;
-- Timeout/unknown result: STOP, retain objects. Do not resubmit blindly or kill sessions.
-- Remove only this unit's Worker secrets through the controlled channel. The objects
-- remain until BOTH platform quiescence evidence AND no open calls are established.
