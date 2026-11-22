-- PI-1.18 ONLY: new owned synthetic CONTROL PG, installed BEFORE any requests, after PI-1.15.
-- Independent admission epoch, NOT deployment generation, atomic cutover, cancel or recovery.
CREATE ROLE pi118_gate NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE pi118_maintenance NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE pi118_inspector NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE pi118_reconciler NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE SCHEMA pi118_core AUTHORIZATION pi14_owner;
CREATE SCHEMA pi118_private AUTHORIZATION pi14_owner;
CREATE SCHEMA pi118_entry AUTHORIZATION pi14_owner;
CREATE SCHEMA pi118_admin AUTHORIZATION pi14_owner;
CREATE TABLE pi118_core.fences (
  owner_id uuid PRIMARY KEY REFERENCES pi14_core.principals(owner_id),
  admission_epoch bigint NOT NULL CHECK (admission_epoch BETWEEN 1 AND 9007199254740991)
);
CREATE TABLE pi118_core.admissions (
  backend_pid integer NOT NULL, transaction_id xid8 NOT NULL, session_login name NOT NULL,
  owner_id uuid NOT NULL, actor_id uuid NOT NULL,
  admission_epoch bigint NOT NULL CHECK (admission_epoch BETWEEN 1 AND 9007199254740991),
  PRIMARY KEY (backend_pid,transaction_id),
  FOREIGN KEY (owner_id,actor_id) REFERENCES pi14_core.actors(owner_id,actor_id)
);
DO $$ DECLARE n text; BEGIN
  FOREACH n IN ARRAY ARRAY['fences','admissions'] LOOP
    EXECUTE format('ALTER TABLE pi118_core.%I OWNER TO pi14_owner',n);
    EXECUTE format('ALTER TABLE pi118_core.%I ENABLE ROW LEVEL SECURITY',n);
    EXECUTE format('ALTER TABLE pi118_core.%I FORCE ROW LEVEL SECURITY',n);
  END LOOP;
END $$;
CREATE FUNCTION pi118_private.monotonic_fence() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
  IF TG_OP='DELETE' THEN RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='PI118_FENCE_IMMUTABLE'; END IF;
  IF NEW.owner_id IS DISTINCT FROM OLD.owner_id OR OLD.admission_epoch>=9007199254740991 OR NEW.admission_epoch<>OLD.admission_epoch+1 THEN
    RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='PI118_FENCE_NOT_MONOTONIC'; END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION pi118_private.monotonic_fence() OWNER TO pi14_owner;
CREATE TRIGGER monotonic_fence BEFORE UPDATE OR DELETE ON pi118_core.fences
FOR EACH ROW EXECUTE FUNCTION pi118_private.monotonic_fence();
GRANT USAGE ON SCHEMA pi118_core,pi118_private,pi14_core,pi14_fixture TO pi118_gate,pi118_maintenance;
GRANT EXECUTE ON FUNCTION pi14_fixture.current_context() TO pi118_gate,pi118_maintenance;
GRANT SELECT ON pi14_core.principals,pi118_core.fences TO pi118_gate,pi118_maintenance;
GRANT SELECT ON pi118_core.admissions TO pi118_gate;
GRANT UPDATE (data_epoch) ON pi14_core.principals TO pi118_gate,pi118_maintenance;
GRANT UPDATE (admission_epoch) ON pi118_core.fences TO pi118_gate,pi118_maintenance;
CREATE POLICY gate_principal ON pi14_core.principals FOR SELECT TO pi118_gate,pi118_maintenance
USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY gate_owner_lock ON pi14_core.principals FOR UPDATE TO pi118_gate,pi118_maintenance
USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (false);
CREATE POLICY own_fence ON pi118_core.fences FOR SELECT TO pi118_gate,pi118_maintenance
USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY gate_fence_lock ON pi118_core.fences FOR UPDATE TO pi118_gate
USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (false);
CREATE POLICY maintain_fence ON pi118_core.fences FOR UPDATE TO pi118_maintenance
USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY exact_admission ON pi118_core.admissions FOR SELECT TO pi118_gate
USING (backend_pid=pg_backend_pid() AND transaction_id=pg_current_xact_id() AND session_login=session_user
  AND (owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id));
CREATE FUNCTION pi118_private.require_admission(o uuid,a uuid) RETURNS void
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE c pi14_fixture.bindings; admitted bigint; current_epoch bigint;
BEGIN
  IF current_setting('transaction_isolation')<>'read committed' OR current_setting('transaction_read_only')='on' THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI118_UNAVAILABLE'; END IF;
  c:=pi14_fixture.current_context();
  IF o IS NULL OR a IS NULL OR c.owner_id IS NULL OR c.owner_id IS DISTINCT FROM o OR c.actor_id IS DISTINCT FROM a THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI118_UNAVAILABLE'; END IF;
  -- All control mutations and maintenance share Owner -> live admission/fence ordering.
  PERFORM 1 FROM pi14_core.principals p WHERE p.owner_id=o FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI118_UNAVAILABLE'; END IF;
  SELECT x.admission_epoch INTO admitted FROM pi118_core.admissions x
    WHERE x.backend_pid=pg_backend_pid() AND x.transaction_id=pg_current_xact_id() AND x.session_login=session_user AND x.owner_id=o AND x.actor_id=a;
  SELECT f.admission_epoch INTO current_epoch FROM pi118_core.fences f WHERE f.owner_id=o FOR SHARE;
  IF admitted IS NULL OR current_epoch IS NULL OR admitted<>current_epoch THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI118_UNAVAILABLE'; END IF;
END $$;
ALTER FUNCTION pi118_private.require_admission(uuid,uuid) OWNER TO pi118_gate;
GRANT USAGE ON SCHEMA pi115_entry TO pi118_gate;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA pi115_entry TO pi118_gate;
CREATE FUNCTION pi118_entry.reserve_admitted_probe(o uuid,a uuid,op text,fc text,av text,kv text,kd text,rd text,sid uuid,g bigint)
RETURNS TABLE(disposition text,generation bigint,control_seq bigint,reservation_id uuid,commit_digest text)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN
  PERFORM pi118_private.require_admission(o,a);
  RETURN QUERY SELECT * FROM pi115_entry.reserve_probe(o,a,op,fc,av,kv,kd,rd,sid,g);
END $$;
ALTER FUNCTION pi118_entry.reserve_admitted_probe(uuid,uuid,text,text,text,text,text,text,uuid,bigint) OWNER TO pi118_gate;
CREATE FUNCTION pi118_entry.confirm_admitted_probe(o uuid,a uuid,op text,fc text,av text,kv text,kd text,rd text,sid uuid,g bigint,seq bigint,rid uuid,cd text)
RETURNS TABLE(disposition text,generation bigint,control_seq bigint,reservation_id uuid,commit_digest text)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN
  PERFORM pi118_private.require_admission(o,a);
  RETURN QUERY SELECT * FROM pi115_entry.confirm_probe(o,a,op,fc,av,kv,kd,rd,sid,g,seq,rid,cd);
END $$;
ALTER FUNCTION pi118_entry.confirm_admitted_probe(uuid,uuid,text,text,text,text,text,text,uuid,bigint,bigint,uuid,text) OWNER TO pi118_gate;
CREATE FUNCTION pi118_entry.matches_admitted_head(o uuid,a uuid,op text,sid uuid,g bigint,seq bigint,cd text) RETURNS boolean
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN
  PERFORM pi118_private.require_admission(o,a);
  RETURN pi115_entry.matches_head(o,a,op,sid,g,seq,cd);
END $$;
ALTER FUNCTION pi118_entry.matches_admitted_head(uuid,uuid,text,uuid,bigint,bigint,text) OWNER TO pi118_gate;
CREATE FUNCTION pi118_admin.advance_fence(o uuid,expected_epoch bigint) RETURNS bigint
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE c pi14_fixture.bindings; current_epoch bigint;
BEGIN
  IF current_setting('transaction_isolation')<>'read committed' OR current_setting('transaction_read_only')='on' THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI118_UNAVAILABLE'; END IF;
  IF o IS NULL OR expected_epoch IS NULL OR expected_epoch NOT BETWEEN 1 AND 9007199254740990 THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='PI118_INVALID_EPOCH'; END IF;
  c:=pi14_fixture.current_context();
  IF c.owner_id IS NULL OR c.owner_id IS DISTINCT FROM o THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI118_UNAVAILABLE'; END IF;
  PERFORM 1 FROM pi14_core.principals p WHERE p.owner_id=o FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI118_UNAVAILABLE'; END IF;
  SELECT f.admission_epoch INTO current_epoch FROM pi118_core.fences f WHERE f.owner_id=o FOR UPDATE;
  IF current_epoch IS NULL OR current_epoch<>expected_epoch THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI118_FENCE_CONFLICT'; END IF;
  UPDATE pi118_core.fences SET admission_epoch=current_epoch+1 WHERE owner_id=o;
  RETURN current_epoch+1;
END $$;
ALTER FUNCTION pi118_admin.advance_fence(uuid,bigint) OWNER TO pi118_maintenance;
-- Private inspection cannot allocate/repair an attempt. Control SQL still cannot verify another PG.
GRANT USAGE ON SCHEMA pi118_private,pi14_fixture,pi14_core,pi114_core,pi114_private,pi115_core,pi115_private TO pi118_inspector;
GRANT EXECUTE ON FUNCTION pi14_fixture.current_context(),pi114_private.probe_allowed(uuid,uuid,text),
  pi115_private.require_probe(uuid,uuid,text,uuid,bigint),pi115_private.require_fingerprint(text,text,text,text,text) TO pi118_inspector;
GRANT SELECT ON pi14_core.principals,pi14_core.actors,pi114_core.key_policy,pi115_core.heads,pi115_core.attempts TO pi118_inspector;
GRANT UPDATE (data_epoch) ON pi14_core.principals TO pi118_inspector;
CREATE POLICY inspect_owner ON pi14_core.principals FOR SELECT TO pi118_inspector USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY inspect_actor ON pi14_core.actors FOR SELECT TO pi118_inspector USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY inspect_owner_lock ON pi14_core.principals FOR UPDATE TO pi118_inspector
USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (false);
CREATE POLICY inspect_key ON pi114_core.key_policy FOR SELECT TO pi118_inspector USING (true);
CREATE POLICY inspect_head ON pi115_core.heads FOR SELECT TO pi118_inspector USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY inspect_attempt ON pi115_core.attempts FOR SELECT TO pi118_inspector
USING ((owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id));
CREATE FUNCTION pi118_admin.inspect_attempt(o uuid,a uuid,op text,fc text,av text,kv text,kd text,rd text,sid uuid,g bigint,seq bigint,rid uuid)
RETURNS TABLE(disposition text,generation bigint,control_seq bigint,reservation_id uuid,commit_digest text)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE h pi115_core.heads; r pi115_core.attempts;
BEGIN
  PERFORM pi118_private.require_admission(o,a);
  PERFORM pi115_private.require_probe(o,a,op,sid,g); PERFORM pi115_private.require_fingerprint(fc,av,kv,kd,rd);
  IF seq IS NULL OR seq NOT BETWEEN 1 AND 9007199254740991 OR rid IS NULL THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='PI118_INVALID_METADATA'; END IF;
  SELECT * INTO h FROM pi115_core.heads x WHERE x.owner_id=o;
  SELECT * INTO r FROM pi115_core.attempts x WHERE (x.owner_id,x.actor_id,x.operation,x.key_digest)=(o,a,op,kd);
  IF NOT FOUND OR (r.fingerprint_contract,r.api_version,r.key_version,r.request_digest,r.scope_id,r.generation,r.control_seq,r.reservation_id)
    IS DISTINCT FROM (fc,av,kv,rd,sid,g,seq,rid) OR h.owner_id IS NULL OR h.generation<>g OR h.last_seq<>seq
    OR (r.state='pending' AND h.confirmed_seq<>seq-1)
    OR (r.state='confirmed' AND (h.confirmed_seq<>seq OR h.confirmed_digest IS DISTINCT FROM r.commit_digest)) THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI118_INTEGRITY_ERROR'; END IF;
  RETURN QUERY SELECT CASE r.state WHEN 'pending' THEN 'PENDING_LOCAL' ELSE 'CONFIRMED_LOCAL' END,r.generation,r.control_seq,r.reservation_id,r.commit_digest;
END $$;
ALTER FUNCTION pi118_admin.inspect_attempt(uuid,uuid,text,text,text,text,text,text,uuid,bigint,bigint,uuid) OWNER TO pi118_inspector;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA pi118_entry,pi118_admin,pi118_private FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pi118_private.require_admission(uuid,uuid) TO pi118_inspector;
GRANT USAGE ON SCHEMA pi118_entry TO pi14_api;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA pi118_entry TO pi14_api;
GRANT USAGE ON SCHEMA pi118_admin TO pi118_maintenance,pi118_reconciler;
GRANT EXECUTE ON FUNCTION pi118_admin.inspect_attempt(uuid,uuid,text,text,text,text,text,text,uuid,bigint,bigint,uuid) TO pi118_reconciler;
GRANT USAGE ON SCHEMA pi118_entry TO pi118_reconciler;
GRANT EXECUTE ON FUNCTION pi118_entry.confirm_admitted_probe(uuid,uuid,text,text,text,text,text,text,uuid,bigint,bigint,uuid,text) TO pi118_reconciler;
REVOKE EXECUTE ON FUNCTION pi115_entry.reserve_probe(uuid,uuid,text,text,text,text,text,text,uuid,bigint),
  pi115_entry.confirm_probe(uuid,uuid,text,text,text,text,text,text,uuid,bigint,bigint,uuid,text),
  pi115_entry.matches_head(uuid,uuid,text,uuid,bigint,bigint,text) FROM pi14_api;
-- No API maintenance membership, direct DML, pending DELETE/cancel, timeout or generation rewrite.
