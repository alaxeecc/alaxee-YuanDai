-- PI-1.17 ONLY: overlay installed BEFORE requests in a NEW owned synthetic local PG.
-- NOT online cutover, deployment-generation replacement, pending cancellation, recovery or Auth.
CREATE ROLE pi117_gate NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE pi117_maintenance NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE SCHEMA pi117_core AUTHORIZATION pi14_owner;
CREATE SCHEMA pi117_private AUTHORIZATION pi14_owner;
CREATE SCHEMA pi117_entry AUTHORIZATION pi14_owner;
CREATE SCHEMA pi117_admin AUTHORIZATION pi14_owner;
CREATE TABLE pi117_core.fences (
  owner_id uuid PRIMARY KEY REFERENCES pi14_core.principals(owner_id),
  admission_epoch bigint NOT NULL CHECK (admission_epoch BETWEEN 1 AND 9007199254740991)
);
CREATE TABLE pi117_core.admissions (
  backend_pid integer NOT NULL, transaction_id xid8 NOT NULL, session_login name NOT NULL,
  owner_id uuid NOT NULL, actor_id uuid NOT NULL,
  admission_epoch bigint NOT NULL CHECK (admission_epoch BETWEEN 1 AND 9007199254740991),
  PRIMARY KEY (backend_pid,transaction_id),
  FOREIGN KEY (owner_id,actor_id) REFERENCES pi14_core.actors(owner_id,actor_id)
);
DO $$ DECLARE n text; BEGIN
  FOREACH n IN ARRAY ARRAY['fences','admissions'] LOOP
    EXECUTE format('ALTER TABLE pi117_core.%I OWNER TO pi14_owner',n);
    EXECUTE format('ALTER TABLE pi117_core.%I ENABLE ROW LEVEL SECURITY',n);
    EXECUTE format('ALTER TABLE pi117_core.%I FORCE ROW LEVEL SECURITY',n);
  END LOOP;
END $$;
CREATE FUNCTION pi117_private.monotonic_fence() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
  IF TG_OP='DELETE' THEN RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='PI117_FENCE_IMMUTABLE'; END IF;
  IF NEW.owner_id IS DISTINCT FROM OLD.owner_id OR OLD.admission_epoch>=9007199254740991
    OR NEW.admission_epoch<>OLD.admission_epoch+1 THEN
    RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='PI117_FENCE_NOT_MONOTONIC';
  END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION pi117_private.monotonic_fence() OWNER TO pi14_owner;
CREATE TRIGGER monotonic_fence BEFORE UPDATE OR DELETE ON pi117_core.fences
FOR EACH ROW EXECUTE FUNCTION pi117_private.monotonic_fence();
GRANT USAGE ON SCHEMA pi117_core,pi117_private,pi14_core,pi14_fixture TO pi117_gate,pi117_maintenance;
GRANT USAGE ON SCHEMA pi116_entry TO pi117_gate;
GRANT EXECUTE ON FUNCTION pi14_fixture.current_context() TO pi117_gate,pi117_maintenance;
GRANT SELECT ON pi14_core.principals,pi117_core.fences TO pi117_gate,pi117_maintenance;
GRANT SELECT ON pi117_core.admissions TO pi117_gate;
-- Required for SELECT row locks. Gate UPDATE cannot pass its WITH CHECK false policy.
GRANT UPDATE (data_epoch) ON pi14_core.principals TO pi117_gate,pi117_maintenance;
GRANT UPDATE (admission_epoch) ON pi117_core.fences TO pi117_gate,pi117_maintenance;
CREATE POLICY gate_principal ON pi14_core.principals FOR SELECT TO pi117_gate,pi117_maintenance
USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY gate_owner_lock ON pi14_core.principals FOR UPDATE TO pi117_gate,pi117_maintenance
USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (false);
CREATE POLICY own_fence_read ON pi117_core.fences FOR SELECT TO pi117_gate,pi117_maintenance
USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY gate_fence_lock ON pi117_core.fences FOR UPDATE TO pi117_gate
USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (false);
CREATE POLICY maintain_fence ON pi117_core.fences FOR UPDATE TO pi117_maintenance
USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY exact_admission ON pi117_core.admissions FOR SELECT TO pi117_gate
USING (backend_pid=pg_backend_pid() AND transaction_id=pg_current_xact_id() AND session_login=session_user
  AND (owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id));
GRANT EXECUTE ON FUNCTION pi116_entry.apply_bound_probe(uuid,uuid,text,text,text,text,text,text,uuid,bigint,bigint,uuid,timestamptz,boolean) TO pi117_gate;
CREATE FUNCTION pi117_entry.apply_admitted_probe(o uuid,a uuid,op text,fc text,av text,kv text,kd text,rd text,sid uuid,
  g bigint,seq bigint,rid uuid,deadline timestamptz,require_existing boolean)
RETURNS TABLE(disposition text,generation bigint,control_seq bigint,reservation_id uuid,effect_id uuid,effect_version bigint,commit_digest text,head_seq bigint,head_digest text)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE c pi14_fixture.bindings; admitted bigint; current_epoch bigint;
BEGIN
  IF current_setting('transaction_isolation')<>'read committed' OR current_setting('transaction_read_only')='on' THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI117_UNAVAILABLE'; END IF;
  c:=pi14_fixture.current_context();
  IF o IS NULL OR a IS NULL OR c.owner_id IS NULL OR c.owner_id IS DISTINCT FROM o OR c.actor_id IS DISTINCT FROM a THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI117_UNAVAILABLE'; END IF;
  -- Ordering is essential: after any wait, the VOLATILE function's READ COMMITTED query
  -- must see the current fence, not the snapshot/clock from before acquiring this lock.
  PERFORM 1 FROM pi14_core.principals p WHERE p.owner_id=o FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI117_UNAVAILABLE'; END IF;
  SELECT x.admission_epoch INTO admitted FROM pi117_core.admissions x
    WHERE x.backend_pid=pg_backend_pid() AND x.transaction_id=pg_current_xact_id() AND x.session_login=session_user
      AND x.owner_id=o AND x.actor_id=a;
  SELECT f.admission_epoch INTO current_epoch FROM pi117_core.fences f WHERE f.owner_id=o FOR SHARE;
  IF admitted IS NULL OR current_epoch IS NULL OR admitted<>current_epoch THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI117_UNAVAILABLE'; END IF;
  -- Owner lock remains held through nested effect writes AND the caller's COMMIT/ROLLBACK.
  RETURN QUERY SELECT * FROM pi116_entry.apply_bound_probe(o,a,op,fc,av,kv,kd,rd,sid,g,seq,rid,deadline,require_existing);
END $$;
ALTER FUNCTION pi117_entry.apply_admitted_probe(uuid,uuid,text,text,text,text,text,text,uuid,bigint,bigint,uuid,timestamptz,boolean) OWNER TO pi117_gate;
CREATE FUNCTION pi117_admin.advance_fence(o uuid,expected_epoch bigint) RETURNS bigint
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE c pi14_fixture.bindings; current_epoch bigint; next_epoch bigint;
BEGIN
  IF current_setting('transaction_isolation')<>'read committed' OR current_setting('transaction_read_only')='on' THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI117_UNAVAILABLE'; END IF;
  IF o IS NULL OR expected_epoch IS NULL OR expected_epoch NOT BETWEEN 1 AND 9007199254740990 THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='PI117_INVALID_EPOCH'; END IF;
  c:=pi14_fixture.current_context();
  IF c.owner_id IS NULL OR c.owner_id IS DISTINCT FROM o THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI117_UNAVAILABLE'; END IF;
  -- No forced cancellation: if an admitted old writer already holds Owner, wait for its
  -- real settlement, then preserve/reconcile any committed effect rather than claiming rollback.
  PERFORM 1 FROM pi14_core.principals p WHERE p.owner_id=o FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI117_UNAVAILABLE'; END IF;
  SELECT f.admission_epoch INTO current_epoch FROM pi117_core.fences f WHERE f.owner_id=o FOR UPDATE;
  IF current_epoch IS NULL OR current_epoch<>expected_epoch THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI117_FENCE_CONFLICT'; END IF;
  next_epoch:=current_epoch+1;
  UPDATE pi117_core.fences SET admission_epoch=next_epoch WHERE owner_id=o;
  RETURN next_epoch;
END $$;
ALTER FUNCTION pi117_admin.advance_fence(uuid,bigint) OWNER TO pi117_maintenance;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA pi117_entry,pi117_private,pi117_admin FROM PUBLIC;
GRANT USAGE ON SCHEMA pi117_entry TO pi14_api;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA pi117_entry TO pi14_api;
-- Private maintenance role owns its function; no API schema USAGE, EXECUTE or membership.
GRANT USAGE ON SCHEMA pi117_admin TO pi117_maintenance;
REVOKE EXECUTE ON FUNCTION pi116_entry.apply_bound_probe(uuid,uuid,text,text,text,text,text,text,uuid,bigint,bigint,uuid,timestamptz,boolean) FROM pi14_api;
-- Only the synthetic bootstrap/binder can INSERT admissions. No client claim/GUC creates one.
-- No pending clear, receipt mutation, deployment generation change, target failover or recovery API.
