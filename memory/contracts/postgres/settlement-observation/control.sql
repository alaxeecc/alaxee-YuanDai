-- PI-1.22 ONLY: private READ-ONLY observation on a NEW PI121 synthetic CONTROL target.
CREATE ROLE pi122_reader NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE pi122_pairer NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE pi122_observer NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE SCHEMA pi122_control AUTHORIZATION pi14_owner;
GRANT pi121_reconciler TO pi122_pairer;
GRANT USAGE ON SCHEMA pi121_core,pi121_private,pi14_fixture,pi122_private TO pi122_reader;
GRANT EXECUTE ON FUNCTION pi14_fixture.current_context(),pi122_private.session_identity(),
  pi121_private.lock_current(uuid,uuid),pi121_private.require_scope(uuid,uuid,text,text),
  pi121_private.assert_history(uuid),pi121_private.terminal_digest(pi121_core.attempts) TO pi122_reader;
GRANT SELECT ON pi121_core.attempts,pi121_core.heads,pi121_core.admissions TO pi122_reader;
CREATE POLICY observation_rows ON pi121_core.attempts FOR SELECT TO pi122_reader
USING ((owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id));
CREATE POLICY observation_head ON pi121_core.heads FOR SELECT TO pi122_reader
USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY observation_original_admission ON pi121_core.admissions FOR SELECT TO pi122_reader
USING ((owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id));
CREATE FUNCTION pi122_control.capture_session()
RETURNS TABLE(system_identifier text,server_started text,database_oid text,backend_pid integer,transaction_id text,session_login text)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE c pi14_fixture.bindings;
BEGIN
  c:=pi14_fixture.current_context(); PERFORM pi121_private.lock_current(c.owner_id,c.actor_id);
  RETURN QUERY SELECT i.* FROM pi122_private.session_identity() i;
END $$;
ALTER FUNCTION pi122_control.capture_session() OWNER TO pi122_reader;
CREATE FUNCTION pi122_control.observe_terminal(proof jsonb,original_identity jsonb)
RETURNS TABLE(transaction_status text,reservation jsonb,origin_identity jsonb,observer_identity jsonb)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE c pi14_fixture.bindings; p pi121_core.attempts; r pi121_core.attempts; h pi121_core.heads;
  i record; old_pid integer; old_xid xid8; old_login name; status text; payload jsonb;
BEGIN
  IF jsonb_typeof(original_identity) IS DISTINCT FROM 'object' OR jsonb_typeof(proof) IS DISTINCT FROM 'object' THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='PI122_INVALID_PROOF'; END IF;
  IF (SELECT count(*) FROM jsonb_object_keys(original_identity))<>6 OR EXISTS (SELECT 1 FROM jsonb_object_keys(original_identity) AS k(name)
    WHERE name NOT IN ('system_identifier','server_started','database_oid','backend_pid','transaction_id','session_login'))
    OR (SELECT count(*) FROM jsonb_object_keys(proof))<>22 OR EXISTS (SELECT 1 FROM jsonb_object_keys(proof) AS k(name)
    WHERE name NOT IN ('owner_id','actor_id','operation','fingerprint_contract','api_version','key_version','key_digest','request_digest','scope_id',
      'history_id','local_target_id','control_target_id','generation','execution_epoch','attempt_seq','reservation_id','previous_digest',
      'state','effect_id','effect_version','closed_epoch','terminal_digest')) THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='PI122_INVALID_PROOF'; END IF;
  SELECT * INTO i FROM pi122_private.session_identity();
  IF (original_identity->>'system_identifier',original_identity->>'server_started',original_identity->>'database_oid')
    IS DISTINCT FROM (i.system_identifier,i.server_started,i.database_oid) THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI122_TARGET_CHANGED'; END IF;
  old_pid:=(original_identity->>'backend_pid')::integer;
  old_xid:=(original_identity->>'transaction_id')::xid8; old_login:=(original_identity->>'session_login')::name;
  IF old_pid IS NULL OR old_pid<=0 OR old_xid IS NULL OR old_xid>=pg_current_xact_id() OR old_login IS NULL THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI122_UNAVAILABLE'; END IF;
  c:=pi14_fixture.current_context(); PERFORM pi121_private.lock_current(c.owner_id,c.actor_id);
  p:=jsonb_populate_record(NULL::pi121_core.attempts,proof);
  IF (p.owner_id,p.actor_id) IS DISTINCT FROM (c.owner_id,c.actor_id) THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI122_INTEGRITY_ERROR'; END IF;
  PERFORM pi121_private.require_scope(p.owner_id,p.scope_id,p.operation,p.key_version);
  PERFORM pi121_private.assert_history(p.owner_id);
  IF NOT EXISTS (SELECT 1 FROM pi121_core.admissions a WHERE a.backend_pid=old_pid AND a.transaction_id=old_xid
    AND a.session_login=old_login AND (a.owner_id,a.actor_id)=(p.owner_id,p.actor_id)) THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI122_INTEGRITY_ERROR'; END IF;
  -- A now-free Owner lock / missing backend / driver claim is NOT the status of the original xid8.
  status:=pg_xact_status(old_xid);
  IF status IS NULL OR status NOT IN ('committed','aborted') THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI122_UNSETTLED'; END IF;
  SELECT * INTO r FROM pi121_core.attempts x WHERE x.owner_id=p.owner_id AND x.reservation_id=p.reservation_id AND x.actor_id=p.actor_id;
  IF NOT FOUND OR (p.owner_id,p.actor_id,p.operation,p.fingerprint_contract,p.api_version,p.key_version,p.key_digest,p.request_digest,p.scope_id,
      p.history_id,p.local_target_id,p.control_target_id,p.generation,p.execution_epoch,p.attempt_seq,p.reservation_id,p.previous_digest)
    IS DISTINCT FROM (r.owner_id,r.actor_id,r.operation,r.fingerprint_contract,r.api_version,r.key_version,r.key_digest,r.request_digest,r.scope_id,
      r.history_id,r.local_target_id,r.control_target_id,r.generation,r.execution_epoch,r.attempt_seq,r.reservation_id,r.previous_digest) THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI122_INTEGRITY_ERROR'; END IF;
  IF r.reserved_xid>=old_xid OR pg_xact_status(r.reserved_xid) IS DISTINCT FROM 'committed' THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI122_INTEGRITY_ERROR'; END IF;
  IF NOT coalesce((p.state='COMMITTED' AND p.effect_id IS NOT NULL AND p.effect_version=1 AND p.closed_epoch IS NULL)
    OR (p.state='ABORTED_FENCED' AND p.effect_id IS NULL AND p.effect_version IS NULL AND p.closed_epoch>p.execution_epoch AND p.closed_epoch<=9007199254740991),false)
    OR p.terminal_digest IS NULL OR p.terminal_digest IS DISTINCT FROM pi121_private.terminal_digest(p) THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI122_INTEGRITY_ERROR'; END IF;
  SELECT * INTO h FROM pi121_core.heads x WHERE x.owner_id=p.owner_id;
  IF h.owner_id IS NULL OR h.reserved_seq<>r.attempt_seq OR (r.state='PENDING' AND h.settled_seq<>r.attempt_seq-1)
    OR (r.state<>'PENDING' AND (h.settled_seq<>r.attempt_seq OR h.tail_digest IS DISTINCT FROM r.terminal_digest)) THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI122_INTEGRITY_ERROR'; END IF;
  -- Transaction ABORTED may leave a PREVIOUSLY confirmed terminal intact. Never relabel that terminal.
  IF r.state<>'PENDING' AND ((p.state,p.effect_id,p.effect_version,p.closed_epoch,p.terminal_digest)
    IS DISTINCT FROM (r.state,r.effect_id,r.effect_version,r.closed_epoch,r.terminal_digest)
    OR pg_xact_status(r.terminal_xid) IS DISTINCT FROM 'committed') THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI122_INTEGRITY_ERROR'; END IF;
  SELECT jsonb_object_agg(x.key,to_jsonb(x.value)) INTO payload FROM jsonb_each_text(to_jsonb(r)) x;
  RETURN QUERY SELECT status,payload,original_identity,to_jsonb(i);
END $$;
ALTER FUNCTION pi122_control.observe_terminal(jsonb,jsonb) OWNER TO pi122_reader;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA pi122_control FROM PUBLIC;
GRANT USAGE ON SCHEMA pi122_control TO pi122_pairer,pi122_observer;
GRANT EXECUTE ON FUNCTION pi122_control.capture_session() TO pi122_pairer,pi122_observer;
GRANT EXECUTE ON FUNCTION pi122_control.observe_terminal(jsonb,jsonb) TO pi122_observer;
-- Observer/reader have NO control DML, confirm, reserve, fence or effect permission. No new tables/history.
