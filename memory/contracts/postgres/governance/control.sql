-- PI-1.15 ONLY: new disposable synthetic PG; NOT an independent recovery domain or coordinator.
-- Requires the unchanged PI-1.4 and PI-1.14 overlays. Stores no knowledge/request/credential bodies.
CREATE ROLE pi115_executor NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE pi115_checker NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE SCHEMA pi115_core AUTHORIZATION pi14_owner;
CREATE SCHEMA pi115_private AUTHORIZATION pi14_owner;
CREATE SCHEMA pi115_entry AUTHORIZATION pi14_owner;
CREATE TABLE pi115_core.heads (
  owner_id uuid PRIMARY KEY REFERENCES pi14_core.principals(owner_id),
  generation bigint NOT NULL CHECK (generation BETWEEN 1 AND 9007199254740991),
  last_seq bigint NOT NULL CHECK (last_seq BETWEEN 0 AND 9007199254740991),
  confirmed_seq bigint NOT NULL CHECK (confirmed_seq BETWEEN 0 AND last_seq),
  confirmed_digest text NOT NULL CHECK (confirmed_digest ~ '^[0-9a-f]{64}$'),
  CHECK (last_seq-confirmed_seq BETWEEN 0 AND 1),
  CHECK (confirmed_seq<>0 OR confirmed_digest=repeat('0',64))
);
CREATE TABLE pi115_core.attempts (
  owner_id uuid NOT NULL REFERENCES pi115_core.heads(owner_id),
  actor_id uuid NOT NULL,
  operation text NOT NULL CHECK (operation IN ('knowledge.propose','knowledge.revise')),
  fingerprint_contract text NOT NULL CHECK (fingerprint_contract='alaxee.idempotency-fingerprint:0.1'),
  api_version text NOT NULL CHECK (api_version='0.1'),
  key_version text NOT NULL REFERENCES pi114_core.key_policy(key_version),
  key_digest text NOT NULL CHECK (key_digest ~ '^[0-9a-f]{64}$'),
  request_digest text NOT NULL CHECK (request_digest ~ '^[0-9a-f]{64}$'),
  scope_id uuid NOT NULL,
  generation bigint NOT NULL CHECK (generation BETWEEN 1 AND 9007199254740991),
  control_seq bigint NOT NULL CHECK (control_seq BETWEEN 1 AND 9007199254740991),
  reservation_id uuid NOT NULL,
  state text NOT NULL CHECK (state IN ('pending','confirmed')),
  commit_digest text,
  PRIMARY KEY (owner_id,actor_id,operation,key_digest),
  UNIQUE (owner_id,control_seq), UNIQUE (owner_id,reservation_id),
  CHECK ((state='pending' AND commit_digest IS NULL) OR (state='confirmed' AND commit_digest ~ '^[0-9a-f]{64}$' AND commit_digest IS NOT NULL)),
  FOREIGN KEY (owner_id,actor_id) REFERENCES pi14_core.actors(owner_id,actor_id),
  FOREIGN KEY (owner_id,scope_id) REFERENCES pi14_core.scopes(owner_id,scope_id)
);
CREATE UNIQUE INDEX one_pending_per_owner ON pi115_core.attempts(owner_id) WHERE state='pending';
DO $$ DECLARE n text; BEGIN
  FOREACH n IN ARRAY ARRAY['heads','attempts'] LOOP
    EXECUTE format('ALTER TABLE pi115_core.%I OWNER TO pi14_owner',n);
    EXECUTE format('ALTER TABLE pi115_core.%I ENABLE ROW LEVEL SECURITY',n);
    EXECUTE format('ALTER TABLE pi115_core.%I FORCE ROW LEVEL SECURITY',n);
  END LOOP;
END $$;
GRANT USAGE ON SCHEMA pi115_core,pi115_private,pi14_core,pi14_fixture,pi114_core,pi114_private TO pi115_executor;
GRANT USAGE ON SCHEMA pi115_core,pi115_private,pi14_fixture TO pi115_checker;
GRANT EXECUTE ON FUNCTION pi14_fixture.current_context() TO pi115_executor,pi115_checker;
GRANT EXECUTE ON FUNCTION pi114_private.probe_allowed(uuid,uuid,text) TO pi115_executor;
GRANT SELECT ON pi114_core.key_policy,pi14_core.principals,pi14_core.actors,pi115_core.heads,pi115_core.attempts TO pi115_executor;
GRANT SELECT ON pi115_core.heads,pi115_core.attempts TO pi115_checker;
GRANT INSERT ON pi115_core.attempts TO pi115_executor;
GRANT UPDATE (last_seq,confirmed_seq,confirmed_digest) ON pi115_core.heads TO pi115_executor;
GRANT UPDATE (state,commit_digest) ON pi115_core.attempts TO pi115_executor;
GRANT UPDATE (data_epoch) ON pi14_core.principals TO pi115_executor;
CREATE POLICY configured_control_key ON pi114_core.key_policy FOR SELECT TO pi115_executor USING (true);
CREATE POLICY control_owner_read ON pi14_core.principals FOR SELECT TO pi115_executor USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY control_actor_read ON pi14_core.actors FOR SELECT TO pi115_executor USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY control_owner_lock ON pi14_core.principals FOR UPDATE TO pi115_executor
USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (false);
CREATE POLICY own_head_read ON pi115_core.heads FOR SELECT TO pi115_executor USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY own_head_update ON pi115_core.heads FOR UPDATE TO pi115_executor
USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY own_attempt_read ON pi115_core.attempts FOR SELECT TO pi115_executor
USING ((owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id));
CREATE POLICY own_attempt_insert ON pi115_core.attempts FOR INSERT TO pi115_executor
WITH CHECK ((owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id));
CREATE POLICY own_attempt_update ON pi115_core.attempts FOR UPDATE TO pi115_executor
USING ((owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id))
WITH CHECK ((owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id));
-- A private nonlogin integrity checker needs all body-free attempts of this Owner, not client disclosure.
CREATE POLICY checker_heads ON pi115_core.heads FOR SELECT TO pi115_checker USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY checker_attempts ON pi115_core.attempts FOR SELECT TO pi115_checker USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE FUNCTION pi115_private.check_head_mirror() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE h pi115_core.heads; o uuid:=CASE WHEN TG_OP='DELETE' THEN OLD.owner_id ELSE NEW.owner_id END;
  total bigint; complete bigint; pend bigint; maximum bigint; bad_generation boolean; pending_seq bigint; latest_digest text;
BEGIN
  SELECT * INTO h FROM pi115_core.heads WHERE owner_id=o;
  IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='PI115_HEAD_MIRROR_INVALID'; END IF;
  SELECT count(*),count(*) FILTER (WHERE state='confirmed'),count(*) FILTER (WHERE state='pending'),
    coalesce(max(control_seq),0),coalesce(bool_or(generation<>h.generation),false),max(control_seq) FILTER (WHERE state='pending')
    INTO total,complete,pend,maximum,bad_generation,pending_seq FROM pi115_core.attempts WHERE owner_id=o;
  IF total<>h.last_seq OR maximum<>h.last_seq OR complete<>h.confirmed_seq OR pend<>h.last_seq-h.confirmed_seq
    OR (pend=1 AND pending_seq<>h.last_seq) OR bad_generation THEN
    RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='PI115_HEAD_MIRROR_INVALID';
  END IF;
  IF h.confirmed_seq>0 THEN
    SELECT commit_digest INTO latest_digest FROM pi115_core.attempts WHERE owner_id=o AND control_seq=h.confirmed_seq AND state='confirmed';
    IF latest_digest IS DISTINCT FROM h.confirmed_digest THEN RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='PI115_HEAD_MIRROR_INVALID'; END IF;
  END IF;
  RETURN NULL;
END $$;
ALTER FUNCTION pi115_private.check_head_mirror() OWNER TO pi115_checker;
CREATE CONSTRAINT TRIGGER control_head_mirror AFTER INSERT OR UPDATE OR DELETE ON pi115_core.heads
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION pi115_private.check_head_mirror();
CREATE CONSTRAINT TRIGGER control_attempt_mirror AFTER INSERT OR UPDATE OR DELETE ON pi115_core.attempts
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION pi115_private.check_head_mirror();

CREATE FUNCTION pi115_private.require_probe(o uuid,a uuid,op text,sid uuid,g bigint) RETURNS void
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog AS $$
DECLARE c pi14_fixture.bindings;
BEGIN
  IF current_setting('transaction_isolation')<>'read committed' OR current_setting('transaction_read_only')='on' THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI115_UNAVAILABLE';
  END IF;
  IF o IS NULL OR a IS NULL OR sid IS NULL OR op IS NULL OR op NOT IN ('knowledge.propose','knowledge.revise')
    OR g IS NULL OR g NOT BETWEEN 1 AND 9007199254740991 THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='PI115_INVALID_METADATA';
  END IF;
  c:=pi14_fixture.current_context();
  IF c.owner_id IS NULL OR c.owner_id IS DISTINCT FROM o OR c.actor_id IS DISTINCT FROM a THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI115_UNAVAILABLE';
  END IF;
  PERFORM 1 FROM pi14_core.principals p WHERE p.owner_id=o FOR UPDATE;
  IF NOT EXISTS (SELECT 1 FROM pi14_core.principals p JOIN pi14_core.actors x ON x.owner_id=p.owner_id
    WHERE p.owner_id=o AND p.state='active' AND x.actor_id=a AND x.state='active' AND x.credential_epoch=c.credential_epoch) THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI115_UNAVAILABLE';
  END IF;
  IF NOT pi114_private.probe_allowed(o,sid,CASE op WHEN 'knowledge.propose' THEN 'propose' ELSE 'revise' END) THEN
    RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='PI115_FORBIDDEN';
  END IF;
END $$;
ALTER FUNCTION pi115_private.require_probe(uuid,uuid,text,uuid,bigint) OWNER TO pi14_owner;
CREATE FUNCTION pi115_private.require_fingerprint(fc text,av text,kv text,kd text,rd text) RETURNS void
LANGUAGE plpgsql STABLE SET search_path=pg_catalog AS $$
BEGIN
  IF fc IS DISTINCT FROM 'alaxee.idempotency-fingerprint:0.1' OR av IS DISTINCT FROM '0.1'
    OR NOT coalesce(kv ~ '^[a-z0-9][a-z0-9._-]{0,31}$',false)
    OR NOT coalesce(kd ~ '^[0-9a-f]{64}$',false) OR NOT coalesce(rd ~ '^[0-9a-f]{64}$',false) THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='PI115_INVALID_METADATA';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pi114_core.key_policy WHERE key_version=kv) THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI115_UNAVAILABLE';
  END IF;
END $$;
ALTER FUNCTION pi115_private.require_fingerprint(text,text,text,text,text) OWNER TO pi14_owner;
CREATE FUNCTION pi115_entry.reserve_probe(o uuid,a uuid,op text,fc text,av text,kv text,kd text,rd text,sid uuid,g bigint)
RETURNS TABLE(disposition text,generation bigint,control_seq bigint,reservation_id uuid,commit_digest text)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE h pi115_core.heads; r pi115_core.attempts; next_id uuid; next_seq bigint;
BEGIN
  PERFORM pi115_private.require_probe(o,a,op,sid,g); PERFORM pi115_private.require_fingerprint(fc,av,kv,kd,rd);
  SELECT * INTO h FROM pi115_core.heads WHERE owner_id=o FOR UPDATE;
  IF NOT FOUND OR h.generation<>g THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI115_UNAVAILABLE'; END IF;
  SELECT * INTO r FROM pi115_core.attempts t WHERE (t.owner_id,t.actor_id,t.operation,t.key_digest)=(o,a,op,kd) FOR UPDATE;
  IF FOUND THEN
    IF r.scope_id IS DISTINCT FROM sid THEN RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='PI115_FORBIDDEN'; END IF;
    IF (r.fingerprint_contract,r.api_version,r.key_version,r.generation) IS DISTINCT FROM (fc,av,kv,g) THEN
      RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI115_INTEGRITY_ERROR';
    END IF;
    IF r.request_digest<>rd THEN RETURN QUERY SELECT 'IDEMPOTENCY_CONFLICT'::text,NULL::bigint,NULL::bigint,NULL::uuid,NULL::text; RETURN; END IF;
    RETURN QUERY SELECT CASE r.state WHEN 'pending' THEN 'PENDING_LOCAL' ELSE 'CONFIRMED_LOCAL' END,r.generation,r.control_seq,r.reservation_id,r.commit_digest; RETURN;
  END IF;
  IF h.last_seq<>h.confirmed_seq THEN RETURN QUERY SELECT 'BUSY'::text,NULL::bigint,NULL::bigint,NULL::uuid,NULL::text; RETURN; END IF;
  IF h.last_seq>=9007199254740991 THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI115_UNAVAILABLE'; END IF;
  next_seq:=h.last_seq+1; next_id:=gen_random_uuid();
  INSERT INTO pi115_core.attempts VALUES (o,a,op,fc,av,kv,kd,rd,sid,g,next_seq,next_id,'pending',NULL);
  UPDATE pi115_core.heads SET last_seq=next_seq WHERE owner_id=o;
  RETURN QUERY SELECT 'RESERVED_LOCAL'::text,g,next_seq,next_id,NULL::text;
END $$;
ALTER FUNCTION pi115_entry.reserve_probe(uuid,uuid,text,text,text,text,text,text,uuid,bigint) OWNER TO pi115_executor;
CREATE FUNCTION pi115_entry.confirm_probe(o uuid,a uuid,op text,fc text,av text,kv text,kd text,rd text,sid uuid,g bigint,
  expected_seq bigint,rid uuid,cd text)
RETURNS TABLE(disposition text,generation bigint,control_seq bigint,reservation_id uuid,commit_digest text)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE h pi115_core.heads; r pi115_core.attempts;
BEGIN
  PERFORM pi115_private.require_probe(o,a,op,sid,g); PERFORM pi115_private.require_fingerprint(fc,av,kv,kd,rd);
  IF expected_seq IS NULL OR expected_seq NOT BETWEEN 1 AND 9007199254740991 OR rid IS NULL OR NOT coalesce(cd ~ '^[0-9a-f]{64}$',false) THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='PI115_INVALID_METADATA';
  END IF;
  SELECT * INTO h FROM pi115_core.heads WHERE owner_id=o FOR UPDATE;
  IF NOT FOUND OR h.generation<>g THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI115_UNAVAILABLE'; END IF;
  SELECT * INTO r FROM pi115_core.attempts t WHERE (t.owner_id,t.actor_id,t.operation,t.key_digest)=(o,a,op,kd) FOR UPDATE;
  IF NOT FOUND OR (r.fingerprint_contract,r.api_version,r.key_version,r.request_digest,r.scope_id,r.generation,r.control_seq,r.reservation_id)
    IS DISTINCT FROM (fc,av,kv,rd,sid,g,expected_seq,rid) THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI115_UNAVAILABLE';
  END IF;
  IF r.state='confirmed' THEN
    IF r.commit_digest<>cd THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI115_INTEGRITY_ERROR'; END IF;
    RETURN QUERY SELECT 'CONFIRMED_LOCAL'::text,g,r.control_seq,r.reservation_id,r.commit_digest; RETURN;
  END IF;
  IF h.last_seq<>expected_seq OR h.confirmed_seq<>expected_seq-1 THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI115_INTEGRITY_ERROR';
  END IF;
  UPDATE pi115_core.attempts SET state='confirmed',commit_digest=cd WHERE (owner_id,actor_id,operation,key_digest)=(o,a,op,kd);
  UPDATE pi115_core.heads SET confirmed_seq=expected_seq,confirmed_digest=cd WHERE owner_id=o;
  RETURN QUERY SELECT 'CONFIRMED_LOCAL'::text,g,expected_seq,rid,cd;
END $$;
ALTER FUNCTION pi115_entry.confirm_probe(uuid,uuid,text,text,text,text,text,text,uuid,bigint,bigint,uuid,text) OWNER TO pi115_executor;
CREATE FUNCTION pi115_entry.matches_head(o uuid,a uuid,op text,sid uuid,g bigint,expected_seq bigint,expected_digest text) RETURNS boolean
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE h pi115_core.heads;
BEGIN
  PERFORM pi115_private.require_probe(o,a,op,sid,g);
  IF expected_seq IS NULL OR expected_seq NOT BETWEEN 0 AND 9007199254740991 OR NOT coalesce(expected_digest ~ '^[0-9a-f]{64}$',false) THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='PI115_INVALID_METADATA';
  END IF;
  SELECT * INTO h FROM pi115_core.heads WHERE owner_id=o FOR SHARE;
  IF NOT FOUND THEN RETURN false; END IF;
  RETURN h.generation=g AND h.last_seq=h.confirmed_seq AND h.confirmed_seq=expected_seq AND h.confirmed_digest=expected_digest;
END $$;
ALTER FUNCTION pi115_entry.matches_head(uuid,uuid,text,uuid,bigint,bigint,text) OWNER TO pi115_executor;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA pi115_entry,pi115_private FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pi115_private.require_probe(uuid,uuid,text,uuid,bigint),pi115_private.require_fingerprint(text,text,text,text,text) TO pi115_executor;
GRANT USAGE ON SCHEMA pi115_entry TO pi14_api;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA pi115_entry TO pi14_api;
REVOKE EXECUTE ON FUNCTION pi114_entry.apply_probe(uuid,uuid,text,text,text,text,text,text,uuid,timestamptz) FROM pi14_api;
-- No bootstrap, cancel, generation switch, timeout cleanup, restore, or marker DELETE API.
-- A caller-supplied commit digest is NOT verified evidence of a local effect or distributed confirmation.
-- This fixed-generation prototype retains all synthetic rows for mirror checks; no production retention/performance claim.
