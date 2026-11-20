-- PI-1.21 ONLY: new private read-only overlay on a NEW synthetic PI120 target before requests.
-- PI120 SQL is unchanged. New caller cannot register/execute/close/advance or issue an intent.
CREATE ROLE pi121_reader NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE pi121_reconciler NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE SCHEMA pi121_local AUTHORIZATION pi14_owner;
GRANT USAGE ON SCHEMA pi120_admin,pi120_core,pi14_fixture TO pi121_reader;
GRANT EXECUTE ON FUNCTION pi120_admin.read_terminal(uuid),pi14_fixture.current_context() TO pi121_reader;
GRANT SELECT ON pi120_core.heads TO pi121_reader;
CREATE POLICY paired_head ON pi120_core.heads FOR SELECT TO pi121_reader USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE FUNCTION pi121_local.read_terminal(rid uuid)
RETURNS TABLE(owner_id uuid,actor_id uuid,operation text,fingerprint_contract text,api_version text,key_version text,
  key_digest text,request_digest text,scope_id uuid,history_id uuid,local_target_id uuid,control_target_id uuid,generation bigint,
  execution_epoch bigint,attempt_seq bigint,reservation_id uuid,previous_digest text,state text,effect_id uuid,effect_version bigint,
  closed_epoch bigint,terminal_digest text)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE j pi120_core.journal; h pi120_core.heads;
BEGIN
  -- This old private reader takes Owner FIRST, reads current admission/fence/Grant and audits full history.
  -- It rejects a terminal created in this same transaction; the lock is retained in the CALLER transaction.
  SELECT * INTO j FROM pi120_admin.read_terminal(rid);
  SELECT * INTO h FROM pi120_core.heads x WHERE x.owner_id=j.owner_id;
  IF h.owner_id IS NULL OR h.registered_seq<>j.attempt_seq OR h.terminal_seq<>j.attempt_seq
    OR h.tail_digest IS DISTINCT FROM j.terminal_digest THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI121_INTEGRITY_ERROR'; END IF;
  RETURN QUERY SELECT j.owner_id,j.actor_id,j.operation,j.fingerprint_contract,j.api_version,j.key_version,j.key_digest,
    j.request_digest,j.scope_id,j.history_id,j.local_target_id,j.control_target_id,j.generation,j.execution_epoch,j.attempt_seq,
    j.reservation_id,j.previous_digest,j.state,j.effect_id,j.effect_version,j.closed_epoch,j.terminal_digest;
END $$;
ALTER FUNCTION pi121_local.read_terminal(uuid) OWNER TO pi121_reader;
REVOKE ALL ON FUNCTION pi121_local.read_terminal(uuid) FROM PUBLIC;
GRANT USAGE ON SCHEMA pi121_local TO pi121_reconciler;
GRANT EXECUTE ON FUNCTION pi121_local.read_terminal(uuid) TO pi121_reconciler;
-- No body/receipt/deadline output, effect functions/DML, maintenance membership or public API grants.
