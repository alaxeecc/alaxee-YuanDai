-- PI-1.16 ONLY: fresh synthetic DATA-side PG, never an existing/production database.
-- Requires unchanged PI-1.4/1.14. The CONTROL-side PG separately installs PI-1.15.
CREATE ROLE pi116_executor NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE pi116_checker NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE SCHEMA pi116_core AUTHORIZATION pi14_owner;
CREATE SCHEMA pi116_private AUTHORIZATION pi14_owner;
CREATE SCHEMA pi116_entry AUTHORIZATION pi14_owner;
CREATE TABLE pi116_core.heads (
  owner_id uuid PRIMARY KEY REFERENCES pi14_core.principals(owner_id),
  generation bigint NOT NULL CHECK (generation BETWEEN 1 AND 9007199254740991),
  last_seq bigint NOT NULL CHECK (last_seq BETWEEN 0 AND 9007199254740991),
  commit_digest text NOT NULL CHECK (commit_digest ~ '^[0-9a-f]{64}$'),
  CHECK (last_seq<>0 OR commit_digest=repeat('0',64))
);
CREATE TABLE pi116_core.bindings (
  owner_id uuid NOT NULL REFERENCES pi116_core.heads(owner_id), actor_id uuid NOT NULL,
  operation text NOT NULL CHECK (operation IN ('knowledge.propose','knowledge.revise')),
  fingerprint_contract text NOT NULL CHECK (fingerprint_contract='alaxee.idempotency-fingerprint:0.1'),
  api_version text NOT NULL CHECK (api_version='0.1'), key_version text NOT NULL REFERENCES pi114_core.key_policy(key_version),
  key_digest text NOT NULL CHECK (key_digest ~ '^[0-9a-f]{64}$'), request_digest text NOT NULL CHECK (request_digest ~ '^[0-9a-f]{64}$'),
  scope_id uuid NOT NULL, generation bigint NOT NULL CHECK (generation BETWEEN 1 AND 9007199254740991),
  control_seq bigint NOT NULL CHECK (control_seq BETWEEN 1 AND 9007199254740991), reservation_id uuid NOT NULL,
  effect_id uuid NOT NULL, effect_version bigint NOT NULL CHECK (effect_version=1),
  commit_digest text NOT NULL CHECK (commit_digest ~ '^[0-9a-f]{64}$'),
  PRIMARY KEY (owner_id,actor_id,operation,key_digest), UNIQUE (owner_id,control_seq), UNIQUE (owner_id,reservation_id),
  FOREIGN KEY (owner_id,actor_id,operation,key_digest) REFERENCES pi114_core.used_keys(owner_id,actor_id,operation,key_digest),
  FOREIGN KEY (owner_id,actor_id,operation,scope_id,effect_id,effect_version)
    REFERENCES pi114_core.effects(owner_id,actor_id,operation,scope_id,effect_id,effect_version)
);
DO $$ DECLARE n text; BEGIN
  FOREACH n IN ARRAY ARRAY['heads','bindings'] LOOP
    EXECUTE format('ALTER TABLE pi116_core.%I OWNER TO pi14_owner',n);
    EXECUTE format('ALTER TABLE pi116_core.%I ENABLE ROW LEVEL SECURITY',n);
    EXECUTE format('ALTER TABLE pi116_core.%I FORCE ROW LEVEL SECURITY',n);
  END LOOP;
END $$;
GRANT USAGE ON SCHEMA pi116_core,pi116_private,pi14_core,pi14_fixture,pi114_core,pi114_private,pi114_entry TO pi116_executor;
GRANT USAGE ON SCHEMA pi116_core,pi116_private,pi14_fixture,pi114_core TO pi116_checker;
GRANT EXECUTE ON FUNCTION pi14_fixture.current_context() TO pi116_executor,pi116_checker;
GRANT EXECUTE ON FUNCTION pi114_private.probe_allowed(uuid,uuid,text) TO pi116_executor;
GRANT EXECUTE ON FUNCTION pi114_entry.apply_probe(uuid,uuid,text,text,text,text,text,text,uuid,timestamptz) TO pi116_executor;
GRANT SELECT ON pi116_core.heads,pi116_core.bindings,pi14_core.principals,pi14_core.actors,pi114_core.key_policy,pi114_core.used_keys TO pi116_executor;
GRANT SELECT ON pi116_core.heads,pi116_core.bindings,pi114_core.used_keys TO pi116_checker;
GRANT INSERT ON pi116_core.bindings TO pi116_executor;
GRANT UPDATE (last_seq,commit_digest) ON pi116_core.heads TO pi116_executor;
GRANT UPDATE (commit_digest) ON pi116_core.bindings TO pi116_executor;
GRANT UPDATE (data_epoch) ON pi14_core.principals TO pi116_executor;
CREATE POLICY local_key_policy ON pi114_core.key_policy FOR SELECT TO pi116_executor USING (true);
CREATE POLICY local_owner ON pi14_core.principals FOR SELECT TO pi116_executor USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY local_actor ON pi14_core.actors FOR SELECT TO pi116_executor USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY local_owner_lock ON pi14_core.principals FOR UPDATE TO pi116_executor
USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (false);
CREATE POLICY local_used_key ON pi114_core.used_keys FOR SELECT TO pi116_executor
USING ((owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id));
CREATE POLICY local_head_read ON pi116_core.heads FOR SELECT TO pi116_executor USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY local_head_update ON pi116_core.heads FOR UPDATE TO pi116_executor
USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY local_binding_read ON pi116_core.bindings FOR SELECT TO pi116_executor
USING ((owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id));
CREATE POLICY local_binding_insert ON pi116_core.bindings FOR INSERT TO pi116_executor
WITH CHECK ((owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id));
CREATE POLICY local_binding_lock ON pi116_core.bindings FOR UPDATE TO pi116_executor
USING ((owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id)) WITH CHECK (false);
CREATE POLICY local_check_heads ON pi116_core.heads FOR SELECT TO pi116_checker USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY local_check_bindings ON pi116_core.bindings FOR SELECT TO pi116_checker USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY local_check_keys ON pi114_core.used_keys FOR SELECT TO pi116_checker USING (owner_id=(pi14_fixture.current_context()).owner_id);

-- Fixed versioned ASCII line framing; every input field is non-null and line-free by its type/profile.
-- This is a body-free LOCAL result digest, NOT the RFC 8785 request digest or a signature.
CREATE FUNCTION pi116_private.result_digest(o uuid,a uuid,op text,fc text,av text,kv text,kd text,rd text,sid uuid,
  g bigint,seq bigint,rid uuid,eid uuid,ver bigint) RETURNS text
LANGUAGE sql IMMUTABLE STRICT SET search_path=pg_catalog AS $$
  SELECT encode(sha256(convert_to(concat_ws(E'\n','alaxee.local-control-result:0.1',o::text,a::text,op,fc,av,kv,kd,rd,sid::text,
    g::text,seq::text,rid::text,eid::text,ver::text)||E'\n','UTF8')),'hex')
$$;
ALTER FUNCTION pi116_private.result_digest(uuid,uuid,text,text,text,text,text,text,uuid,bigint,bigint,uuid,uuid,bigint) OWNER TO pi14_owner;
CREATE FUNCTION pi116_private.check_mirror() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE o uuid:=CASE WHEN TG_OP='DELETE' THEN OLD.owner_id ELSE NEW.owner_id END; h pi116_core.heads; n bigint; m bigint; bad boolean; latest text;
BEGIN
  SELECT * INTO h FROM pi116_core.heads WHERE owner_id=o;
  IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='PI116_MIRROR_INVALID'; END IF;
  SELECT count(*),coalesce(max(control_seq),0),coalesce(bool_or(generation<>h.generation),false) INTO n,m,bad FROM pi116_core.bindings WHERE owner_id=o;
  IF n<>h.last_seq OR m<>h.last_seq OR bad THEN RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='PI116_MIRROR_INVALID'; END IF;
  IF EXISTS (SELECT 1 FROM pi116_core.bindings b LEFT JOIN pi114_core.used_keys k
    ON (k.owner_id,k.actor_id,k.operation,k.key_digest)=(b.owner_id,b.actor_id,b.operation,b.key_digest)
    WHERE b.owner_id=o AND ((k.fingerprint_contract,k.api_version,k.key_version,k.request_digest,k.scope_id,k.effect_id,k.effect_version)
      IS DISTINCT FROM (b.fingerprint_contract,b.api_version,b.key_version,b.request_digest,b.scope_id,b.effect_id,b.effect_version)
      OR b.commit_digest IS DISTINCT FROM pi116_private.result_digest(b.owner_id,b.actor_id,b.operation,b.fingerprint_contract,b.api_version,b.key_version,
        b.key_digest,b.request_digest,b.scope_id,b.generation,b.control_seq,b.reservation_id,b.effect_id,b.effect_version))) THEN
    RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='PI116_MIRROR_INVALID';
  END IF;
  IF h.last_seq>0 THEN
    SELECT commit_digest INTO latest FROM pi116_core.bindings WHERE owner_id=o AND control_seq=h.last_seq;
    IF latest IS DISTINCT FROM h.commit_digest THEN RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='PI116_MIRROR_INVALID'; END IF;
  END IF;
  RETURN NULL;
END $$;
ALTER FUNCTION pi116_private.check_mirror() OWNER TO pi116_checker;
CREATE CONSTRAINT TRIGGER local_head_mirror AFTER INSERT OR UPDATE OR DELETE ON pi116_core.heads
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION pi116_private.check_mirror();
CREATE CONSTRAINT TRIGGER local_binding_mirror AFTER INSERT OR UPDATE OR DELETE ON pi116_core.bindings
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION pi116_private.check_mirror();
CREATE FUNCTION pi116_entry.apply_bound_probe(o uuid,a uuid,op text,fc text,av text,kv text,kd text,rd text,sid uuid,
  g bigint,seq bigint,rid uuid,deadline timestamptz,require_existing boolean)
RETURNS TABLE(disposition text,generation bigint,control_seq bigint,reservation_id uuid,effect_id uuid,effect_version bigint,commit_digest text,head_seq bigint,head_digest text)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE c pi14_fixture.bindings; h pi116_core.heads; b pi116_core.bindings; result record; digest text; existing boolean;
BEGIN
  IF current_setting('transaction_isolation')<>'read committed' OR current_setting('transaction_read_only')='on' THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI116_UNAVAILABLE';
  END IF;
  IF o IS NULL OR a IS NULL OR sid IS NULL OR op IS NULL OR op NOT IN ('knowledge.propose','knowledge.revise')
    OR fc IS DISTINCT FROM 'alaxee.idempotency-fingerprint:0.1' OR av IS DISTINCT FROM '0.1'
    OR NOT coalesce(kv ~ '^[a-z0-9][a-z0-9._-]{0,31}$',false) OR NOT coalesce(kd ~ '^[0-9a-f]{64}$',false) OR NOT coalesce(rd ~ '^[0-9a-f]{64}$',false)
    OR g IS NULL OR g NOT BETWEEN 1 AND 9007199254740991 OR seq IS NULL OR seq NOT BETWEEN 1 AND 9007199254740991 OR rid IS NULL
    OR deadline IS NULL OR NOT isfinite(deadline) OR require_existing IS NULL THEN RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='PI116_INVALID_METADATA'; END IF;
  c:=pi14_fixture.current_context();
  IF c.owner_id IS NULL OR c.owner_id IS DISTINCT FROM o OR c.actor_id IS DISTINCT FROM a THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI116_UNAVAILABLE'; END IF;
  PERFORM 1 FROM pi14_core.principals p WHERE p.owner_id=o FOR UPDATE;
  IF NOT EXISTS (SELECT 1 FROM pi14_core.principals p JOIN pi14_core.actors x ON x.owner_id=p.owner_id
    WHERE p.owner_id=o AND p.state='active' AND x.actor_id=a AND x.state='active' AND x.credential_epoch=c.credential_epoch) THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI116_UNAVAILABLE'; END IF;
  IF NOT pi114_private.probe_allowed(o,sid,CASE op WHEN 'knowledge.propose' THEN 'propose' ELSE 'revise' END) THEN
    RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='PI116_FORBIDDEN'; END IF;
  IF NOT EXISTS (SELECT 1 FROM pi114_core.key_policy WHERE key_version=kv) THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI116_UNAVAILABLE'; END IF;
  SELECT * INTO h FROM pi116_core.heads WHERE owner_id=o FOR UPDATE;
  IF NOT FOUND OR h.generation<>g THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI116_UNAVAILABLE'; END IF;
  SELECT * INTO b FROM pi116_core.bindings x WHERE (x.owner_id,x.actor_id,x.operation,x.key_digest)=(o,a,op,kd) FOR UPDATE;
  existing:=FOUND;
  IF existing THEN
    IF (b.fingerprint_contract,b.api_version,b.key_version,b.request_digest,b.scope_id,b.generation,b.control_seq,b.reservation_id)
      IS DISTINCT FROM (fc,av,kv,rd,sid,g,seq,rid) THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI116_INTEGRITY_ERROR'; END IF;
  ELSE
    -- The coordinator already has a confirmed control result: never execute even an INSERT
    -- that we intend to roll back later. Missing local proof requires reconciliation, not reexecution.
    IF require_existing THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI116_INTEGRITY_ERROR'; END IF;
    -- Never attach a fresh reservation to an old, unbound used key (or to restored old state).
    IF EXISTS (SELECT 1 FROM pi114_core.used_keys k WHERE (k.owner_id,k.actor_id,k.operation,k.key_digest)=(o,a,op,kd)) THEN
      RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI116_INTEGRITY_ERROR'; END IF;
    IF h.last_seq>=9007199254740991 OR seq<>h.last_seq+1 THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI116_UNAVAILABLE'; END IF;
  END IF;
  SELECT * INTO STRICT result FROM pi114_entry.apply_probe(o,a,op,fc,av,kv,kd,rd,sid,deadline);
  IF result.disposition='IDEMPOTENCY_EXPIRED' THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI116_IDEMPOTENCY_EXPIRED'; END IF;
  IF result.disposition<>(CASE WHEN existing THEN 'SAME_LOCAL' ELSE 'NEW_LOCAL' END) THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI116_INTEGRITY_ERROR'; END IF;
  digest:=pi116_private.result_digest(o,a,op,fc,av,kv,kd,rd,sid,g,seq,rid,result.effect_id,result.effect_version);
  IF existing THEN
    IF (b.effect_id,b.effect_version,b.commit_digest) IS DISTINCT FROM (result.effect_id,result.effect_version,digest) THEN
      RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI116_INTEGRITY_ERROR'; END IF;
  ELSE
    INSERT INTO pi116_core.bindings VALUES (o,a,op,fc,av,kv,kd,rd,sid,g,seq,rid,result.effect_id,result.effect_version,digest);
    UPDATE pi116_core.heads SET last_seq=seq,commit_digest=digest WHERE owner_id=o;
    h.last_seq:=seq;h.commit_digest:=digest;
  END IF;
  RETURN QUERY SELECT CASE WHEN existing THEN 'SAME_LOCAL' ELSE 'NEW_LOCAL' END,g,seq,rid,result.effect_id,result.effect_version,digest,h.last_seq,h.commit_digest;
END $$;
ALTER FUNCTION pi116_entry.apply_bound_probe(uuid,uuid,text,text,text,text,text,text,uuid,bigint,bigint,uuid,timestamptz,boolean) OWNER TO pi116_executor;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA pi116_entry,pi116_private FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pi116_private.result_digest(uuid,uuid,text,text,text,text,text,text,uuid,bigint,bigint,uuid,uuid,bigint) TO pi116_executor,pi116_checker;
GRANT USAGE ON SCHEMA pi116_entry TO pi14_api;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA pi116_entry TO pi14_api;
REVOKE EXECUTE ON FUNCTION pi114_entry.apply_probe(uuid,uuid,text,text,text,text,text,text,uuid,timestamptz) FROM pi14_api;
-- Only a trusted coordinator may supply a reservation; SQL cannot query/verify the separate control PG.
-- No knowledge mutation, public port, cancellation, generation switch, restore, or real-data authority.
