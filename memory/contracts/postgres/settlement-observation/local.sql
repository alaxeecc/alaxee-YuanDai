-- PI-1.22 ONLY: read-only overlay on a NEW PI120+PI121 synthetic LOCAL target.
CREATE ROLE pi122_reader NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE pi122_pairer NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE SCHEMA pi122_local AUTHORIZATION pi14_owner;
GRANT pi121_reconciler TO pi122_pairer;
GRANT USAGE ON SCHEMA pi121_local,pi122_private TO pi122_reader;
GRANT EXECUTE ON FUNCTION pi121_local.read_terminal(uuid),pi122_private.session_identity() TO pi122_reader;
CREATE FUNCTION pi122_local.held_terminal(rid uuid)
RETURNS TABLE(terminal jsonb,system_identifier text,server_started text,database_oid text,backend_pid integer,transaction_id text,session_login text)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE j record; payload jsonb;
BEGIN
  -- Re-run the frozen complete proof/current authorization gate, retaining Owner in THIS same transaction.
  SELECT * INTO j FROM pi121_local.read_terminal(rid);
  SELECT jsonb_object_agg(x.key,to_jsonb(x.value)) INTO payload FROM jsonb_each_text(to_jsonb(j)) x;
  RETURN QUERY SELECT payload,i.* FROM pi122_private.session_identity() i;
END $$;
ALTER FUNCTION pi122_local.held_terminal(uuid) OWNER TO pi122_reader;
REVOKE ALL ON FUNCTION pi122_local.held_terminal(uuid) FROM PUBLIC;
GRANT USAGE ON SCHEMA pi122_local TO pi122_pairer;
GRANT EXECUTE ON FUNCTION pi122_local.held_terminal(uuid) TO pi122_pairer;
-- No reconnect of local, effect/register/close/fence entry, body, receipt or permission issuance.
