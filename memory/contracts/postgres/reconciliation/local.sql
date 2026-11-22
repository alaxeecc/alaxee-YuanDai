-- PI-1.18 ONLY: install BEFORE requests in a NEW owned synthetic local PG after PI-1.17.
-- A private read of existing body-free commit proof, never an execution/receipt/restore path.
CREATE ROLE pi118_reader NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE pi118_reconciler NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE SCHEMA pi118_admin AUTHORIZATION pi14_owner;
GRANT USAGE ON SCHEMA pi14_fixture,pi14_core,pi114_core,pi114_private,pi116_core,pi116_private,pi117_core TO pi118_reader;
GRANT EXECUTE ON FUNCTION pi14_fixture.current_context(),pi114_private.probe_allowed(uuid,uuid,text) TO pi118_reader;
GRANT EXECUTE ON FUNCTION pi116_private.result_digest(uuid,uuid,text,text,text,text,text,text,uuid,bigint,bigint,uuid,uuid,bigint) TO pi118_reader;
GRANT SELECT ON pi14_core.principals,pi14_core.actors,pi114_core.key_policy,pi114_core.used_keys,pi114_core.effects,
  pi116_core.heads,pi116_core.bindings,pi117_core.fences,pi117_core.admissions TO pi118_reader;
-- Only row-lock privileges, not a content/effect write capability.
GRANT UPDATE (data_epoch) ON pi14_core.principals TO pi118_reader;
GRANT UPDATE (admission_epoch) ON pi117_core.fences TO pi118_reader;
CREATE POLICY reconcile_owner ON pi14_core.principals FOR SELECT TO pi118_reader
USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY reconcile_actor ON pi14_core.actors FOR SELECT TO pi118_reader
USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY reconcile_owner_lock ON pi14_core.principals FOR UPDATE TO pi118_reader
USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (false);
CREATE POLICY reconcile_key_policy ON pi114_core.key_policy FOR SELECT TO pi118_reader USING (true);
CREATE POLICY reconcile_key ON pi114_core.used_keys FOR SELECT TO pi118_reader
USING ((owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id));
CREATE POLICY reconcile_effect ON pi114_core.effects FOR SELECT TO pi118_reader
USING ((owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id));
CREATE POLICY reconcile_head ON pi116_core.heads FOR SELECT TO pi118_reader
USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY reconcile_binding ON pi116_core.bindings FOR SELECT TO pi118_reader
USING ((owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id));
CREATE POLICY reconcile_fence ON pi117_core.fences FOR SELECT TO pi118_reader
USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY reconcile_fence_lock ON pi117_core.fences FOR UPDATE TO pi118_reader
USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (false);
CREATE POLICY reconcile_admission ON pi117_core.admissions FOR SELECT TO pi118_reader
USING (backend_pid=pg_backend_pid() AND transaction_id=pg_current_xact_id() AND session_login=session_user
  AND (owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id));
CREATE FUNCTION pi118_admin.read_committed_probe(o uuid,a uuid,op text,fc text,av text,kv text,kd text,rd text,sid uuid,
  g bigint,seq bigint,rid uuid)
RETURNS TABLE(generation bigint,control_seq bigint,reservation_id uuid,effect_id uuid,effect_version bigint,commit_digest text)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE c pi14_fixture.bindings; admitted bigint; current_epoch bigint; h pi116_core.heads; b pi116_core.bindings; k pi114_core.used_keys;
BEGIN
  IF current_setting('transaction_isolation')<>'read committed' OR current_setting('transaction_read_only')='on' THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI118_UNAVAILABLE'; END IF;
  IF o IS NULL OR a IS NULL OR sid IS NULL OR op IS NULL OR op NOT IN ('knowledge.propose','knowledge.revise')
    OR fc IS DISTINCT FROM 'alaxee.idempotency-fingerprint:0.1' OR av IS DISTINCT FROM '0.1'
    OR NOT coalesce(kv ~ '^[a-z0-9][a-z0-9._-]{0,31}$',false) OR NOT coalesce(kd ~ '^[0-9a-f]{64}$',false) OR NOT coalesce(rd ~ '^[0-9a-f]{64}$',false)
    OR g IS NULL OR g NOT BETWEEN 1 AND 9007199254740991 OR seq IS NULL OR seq NOT BETWEEN 1 AND 9007199254740991 OR rid IS NULL THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='PI118_INVALID_METADATA'; END IF;
  c:=pi14_fixture.current_context();
  IF c.owner_id IS NULL OR c.owner_id IS DISTINCT FROM o OR c.actor_id IS DISTINCT FROM a THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI118_UNAVAILABLE'; END IF;
  -- Keep this local Owner lock through the OTHER store's inspect/confirm/COMMIT.
  -- A waiting READ COMMITTED statement must read admission/fence/proof AFTER this lock.
  PERFORM 1 FROM pi14_core.principals p WHERE p.owner_id=o FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI118_UNAVAILABLE'; END IF;
  SELECT x.admission_epoch INTO admitted FROM pi117_core.admissions x
    WHERE x.backend_pid=pg_backend_pid() AND x.transaction_id=pg_current_xact_id() AND x.session_login=session_user AND x.owner_id=o AND x.actor_id=a;
  SELECT f.admission_epoch INTO current_epoch FROM pi117_core.fences f WHERE f.owner_id=o FOR SHARE;
  IF admitted IS NULL OR current_epoch IS NULL OR admitted<>current_epoch THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI118_UNAVAILABLE'; END IF;
  IF NOT EXISTS (SELECT 1 FROM pi14_core.principals p JOIN pi14_core.actors x ON x.owner_id=p.owner_id
    WHERE p.owner_id=o AND p.state='active' AND x.actor_id=a AND x.state='active' AND x.credential_epoch=c.credential_epoch) THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI118_UNAVAILABLE'; END IF;
  IF NOT pi114_private.probe_allowed(o,sid,CASE op WHEN 'knowledge.propose' THEN 'propose' ELSE 'revise' END) THEN
    RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='PI118_FORBIDDEN'; END IF;
  IF NOT EXISTS (SELECT 1 FROM pi114_core.key_policy x WHERE x.key_version=kv) THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI118_UNAVAILABLE'; END IF;
  SELECT * INTO h FROM pi116_core.heads x WHERE x.owner_id=o;
  IF NOT FOUND OR h.generation<>g OR h.last_seq<>seq THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI118_INTEGRITY_ERROR'; END IF;
  SELECT * INTO b FROM pi116_core.bindings x WHERE (x.owner_id,x.actor_id,x.operation,x.key_digest)=(o,a,op,kd);
  IF NOT FOUND OR (b.fingerprint_contract,b.api_version,b.key_version,b.request_digest,b.scope_id,b.generation,b.control_seq,b.reservation_id)
    IS DISTINCT FROM (fc,av,kv,rd,sid,g,seq,rid) THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI118_INTEGRITY_ERROR'; END IF;
  SELECT * INTO k FROM pi114_core.used_keys x WHERE (x.owner_id,x.actor_id,x.operation,x.key_digest)=(o,a,op,kd);
  IF NOT FOUND OR (k.fingerprint_contract,k.api_version,k.key_version,k.request_digest,k.scope_id,k.effect_id,k.effect_version)
    IS DISTINCT FROM (fc,av,kv,rd,sid,b.effect_id,b.effect_version)
    OR NOT EXISTS (SELECT 1 FROM pi114_core.effects x WHERE (x.owner_id,x.actor_id,x.operation,x.scope_id,x.effect_id,x.effect_version)
      =(o,a,op,sid,b.effect_id,b.effect_version))
    OR b.commit_digest IS DISTINCT FROM pi116_private.result_digest(o,a,op,fc,av,kv,kd,rd,sid,g,seq,rid,b.effect_id,b.effect_version)
    OR h.commit_digest IS DISTINCT FROM b.commit_digest THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI118_INTEGRITY_ERROR'; END IF;
  -- receipt_deadline deliberately does NOT authorize or prevent internal governance reconciliation.
  -- No effect function/INSERT, new reservation, body read, receipt extension or client reference.
  RETURN QUERY SELECT b.generation,b.control_seq,b.reservation_id,b.effect_id,b.effect_version,b.commit_digest;
END $$;
ALTER FUNCTION pi118_admin.read_committed_probe(uuid,uuid,text,text,text,text,text,text,uuid,bigint,bigint,uuid) OWNER TO pi118_reader;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA pi118_admin FROM PUBLIC;
GRANT USAGE ON SCHEMA pi118_admin TO pi118_reconciler;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA pi118_admin TO pi118_reconciler;
-- API has neither schema access nor membership; synthetic admin binds a separate private transaction.
-- The read-only proof role has NO EXECUTE on any effect entry, INSERT/DELETE or effect UPDATE.
