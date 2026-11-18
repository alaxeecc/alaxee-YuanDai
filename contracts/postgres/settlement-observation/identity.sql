-- PI-1.22 ONLY: install into EACH newly owned synthetic target, before any request.
-- Same live server-incarnation stamp, NOT independent currentness, a remote certificate or recovery authority.
CREATE ROLE pi122_identity NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE SCHEMA pi122_private AUTHORIZATION pi14_owner;
GRANT EXECUTE ON FUNCTION pg_catalog.pg_control_system() TO pi122_identity;
CREATE FUNCTION pi122_private.session_identity()
RETURNS TABLE(system_identifier text,server_started text,database_oid text,backend_pid integer,transaction_id text,session_login text)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN
  IF pg_is_in_recovery() OR current_setting('transaction_isolation')<>'read committed'
    OR current_setting('transaction_read_only')='on' THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI122_UNAVAILABLE'; END IF;
  RETURN QUERY SELECT s.system_identifier::text,extract(epoch FROM pg_postmaster_start_time())::text,
    (SELECT d.oid::text FROM pg_database d WHERE d.datname=current_database()),
    pg_backend_pid(),pg_current_xact_id()::text,session_user::text FROM pg_control_system() s;
END $$;
ALTER FUNCTION pi122_private.session_identity() OWNER TO pi122_identity;
REVOKE ALL ON FUNCTION pi122_private.session_identity() FROM PUBLIC;
-- No path/URL/password/body, discovery, failover, restart, imported handle or durable quarantine table.
