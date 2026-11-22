-- PI-1.21 ONLY: NEW owned synthetic CONTROL PG, installed before requests after baseline/ledger.
-- New history profile, NOT a change to PI115/116 mirrors, independent currentness or remote attestation.
CREATE ROLE pi121_guard NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE pi121_auditor NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE pi121_reserver NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE pi121_confirmer NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE pi121_maintenance NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE pi121_reconciler NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE SCHEMA pi121_core AUTHORIZATION pi14_owner;
CREATE SCHEMA pi121_private AUTHORIZATION pi14_owner;
CREATE SCHEMA pi121_entry AUTHORIZATION pi14_owner;
CREATE SCHEMA pi121_admin AUTHORIZATION pi14_owner;
CREATE TABLE pi121_core.profiles (
  owner_id uuid PRIMARY KEY REFERENCES pi14_core.principals(owner_id),
  history_id uuid NOT NULL, local_target_id uuid NOT NULL, control_target_id uuid NOT NULL,
  generation bigint NOT NULL CHECK (generation=1), key_version text NOT NULL REFERENCES pi114_core.key_policy(key_version),
  CHECK (local_target_id<>control_target_id), UNIQUE(owner_id,history_id,local_target_id,control_target_id,generation)
);
CREATE TABLE pi121_core.fences (
  owner_id uuid PRIMARY KEY REFERENCES pi121_core.profiles(owner_id),
  admission_epoch bigint NOT NULL CHECK (admission_epoch BETWEEN 1 AND 9007199254740991)
);
CREATE TABLE pi121_core.admissions (
  backend_pid integer NOT NULL, transaction_id xid8 NOT NULL, session_login name NOT NULL,
  owner_id uuid NOT NULL, actor_id uuid NOT NULL,
  admission_epoch bigint NOT NULL CHECK (admission_epoch BETWEEN 1 AND 9007199254740991),
  PRIMARY KEY(backend_pid,transaction_id), FOREIGN KEY(owner_id,actor_id) REFERENCES pi14_core.actors(owner_id,actor_id)
);
CREATE TABLE pi121_core.heads (
  owner_id uuid PRIMARY KEY REFERENCES pi121_core.profiles(owner_id),
  reserved_seq bigint NOT NULL CHECK (reserved_seq BETWEEN 0 AND 8),
  settled_seq bigint NOT NULL CHECK (settled_seq BETWEEN 0 AND 8),
  tail_digest text NOT NULL CHECK (tail_digest ~ '^[0-9a-f]{64}$'),
  CHECK (reserved_seq=settled_seq OR reserved_seq=settled_seq+1)
);
CREATE TABLE pi121_core.attempts (
  owner_id uuid NOT NULL, actor_id uuid NOT NULL,
  operation text NOT NULL CHECK (operation IN ('knowledge.propose','knowledge.revise')),
  fingerprint_contract text NOT NULL CHECK (fingerprint_contract='alaxee.idempotency-fingerprint:0.1'),
  api_version text NOT NULL CHECK (api_version='0.1'), key_version text NOT NULL,
  key_digest text NOT NULL CHECK (key_digest ~ '^[0-9a-f]{64}$'),
  request_digest text NOT NULL CHECK (request_digest ~ '^[0-9a-f]{64}$'), scope_id uuid NOT NULL,
  history_id uuid NOT NULL, local_target_id uuid NOT NULL, control_target_id uuid NOT NULL,
  generation bigint NOT NULL CHECK (generation=1),
  execution_epoch bigint NOT NULL CHECK (execution_epoch BETWEEN 1 AND 9007199254740991),
  attempt_seq bigint NOT NULL CHECK (attempt_seq BETWEEN 1 AND 8),
  reservation_id uuid NOT NULL, previous_digest text NOT NULL CHECK (previous_digest ~ '^[0-9a-f]{64}$'),
  state text NOT NULL CHECK (state IN ('PENDING','COMMITTED','ABORTED_FENCED')),
  effect_id uuid, effect_version bigint, closed_epoch bigint, terminal_digest text,
  reserved_xid xid8 NOT NULL DEFAULT pg_current_xact_id(), terminal_xid xid8,
  PRIMARY KEY(owner_id,attempt_seq), UNIQUE(owner_id,reservation_id),
  -- Version is metadata, NOT part of lookup identity. All terminal keys remain reserved forever in this profile.
  UNIQUE(owner_id,actor_id,operation,key_digest), UNIQUE(owner_id,effect_id),
  FOREIGN KEY(owner_id,actor_id) REFERENCES pi14_core.actors(owner_id,actor_id),
  FOREIGN KEY(owner_id,scope_id) REFERENCES pi14_core.scopes(owner_id,scope_id),
  FOREIGN KEY(owner_id,history_id,local_target_id,control_target_id,generation)
    REFERENCES pi121_core.profiles(owner_id,history_id,local_target_id,control_target_id,generation),
  CHECK ((state='PENDING' AND num_nonnulls(effect_id,effect_version,closed_epoch,terminal_digest,terminal_xid)=0)
    OR (state='COMMITTED' AND effect_id IS NOT NULL AND effect_version=1 AND effect_version IS NOT NULL AND closed_epoch IS NULL
      AND terminal_digest ~ '^[0-9a-f]{64}$' AND terminal_digest IS NOT NULL AND terminal_xid IS NOT NULL)
    OR (state='ABORTED_FENCED' AND effect_id IS NULL AND effect_version IS NULL AND closed_epoch>execution_epoch
      AND closed_epoch<=9007199254740991 AND closed_epoch IS NOT NULL
      AND terminal_digest ~ '^[0-9a-f]{64}$' AND terminal_digest IS NOT NULL AND terminal_xid IS NOT NULL))
);
CREATE UNIQUE INDEX one_pending_per_owner ON pi121_core.attempts(owner_id) WHERE state='PENDING';
DO $$ DECLARE n text; BEGIN
  FOREACH n IN ARRAY ARRAY['profiles','fences','admissions','heads','attempts'] LOOP
    EXECUTE format('ALTER TABLE pi121_core.%I OWNER TO pi14_owner',n);
    EXECUTE format('ALTER TABLE pi121_core.%I ENABLE ROW LEVEL SECURITY',n);
    EXECUTE format('ALTER TABLE pi121_core.%I FORCE ROW LEVEL SECURITY',n);
  END LOOP;
END $$;
CREATE FUNCTION pi121_private.fixed_profile() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='PI121_FIXED_PROFILE'; END $$;
ALTER FUNCTION pi121_private.fixed_profile() OWNER TO pi14_owner;
CREATE TRIGGER fixed_profile BEFORE UPDATE OR DELETE ON pi121_core.profiles FOR EACH ROW EXECUTE FUNCTION pi121_private.fixed_profile();
CREATE FUNCTION pi121_private.monotonic_fence() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
  IF TG_OP='DELETE' OR NEW.owner_id IS DISTINCT FROM OLD.owner_id OR OLD.admission_epoch>=9007199254740991
    OR NEW.admission_epoch<>OLD.admission_epoch+1 THEN
    RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='PI121_FENCE_NOT_MONOTONIC'; END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION pi121_private.monotonic_fence() OWNER TO pi14_owner;
CREATE TRIGGER monotonic_fence BEFORE UPDATE OR DELETE ON pi121_core.fences FOR EACH ROW EXECUTE FUNCTION pi121_private.monotonic_fence();
CREATE FUNCTION pi121_private.attempt_transition() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
  IF TG_OP='INSERT' THEN
    IF NEW.state<>'PENDING' OR NEW.reserved_xid<>pg_current_xact_id() THEN
      RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='PI121_INVALID_RESERVATION'; END IF;
    RETURN NEW;
  END IF;
  IF TG_OP='DELETE' THEN RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='PI121_ATTEMPT_IMMUTABLE'; END IF;
  IF (NEW.owner_id,NEW.actor_id,NEW.operation,NEW.fingerprint_contract,NEW.api_version,NEW.key_version,NEW.key_digest,
      NEW.request_digest,NEW.scope_id,NEW.history_id,NEW.local_target_id,NEW.control_target_id,NEW.generation,
      NEW.execution_epoch,NEW.attempt_seq,NEW.reservation_id,NEW.previous_digest,NEW.reserved_xid)
    IS DISTINCT FROM
     (OLD.owner_id,OLD.actor_id,OLD.operation,OLD.fingerprint_contract,OLD.api_version,OLD.key_version,OLD.key_digest,
      OLD.request_digest,OLD.scope_id,OLD.history_id,OLD.local_target_id,OLD.control_target_id,OLD.generation,
      OLD.execution_epoch,OLD.attempt_seq,OLD.reservation_id,OLD.previous_digest,OLD.reserved_xid)
    OR OLD.state<>'PENDING' OR NEW.state NOT IN ('COMMITTED','ABORTED_FENCED') THEN
    RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='PI121_ATTEMPT_IMMUTABLE'; END IF;
  IF OLD.reserved_xid=pg_current_xact_id() OR NEW.terminal_xid IS DISTINCT FROM pg_current_xact_id() THEN
    RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='PI121_RESERVATION_NOT_SETTLED'; END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION pi121_private.attempt_transition() OWNER TO pi14_owner;
CREATE TRIGGER attempt_transition BEFORE INSERT OR UPDATE OR DELETE ON pi121_core.attempts FOR EACH ROW EXECUTE FUNCTION pi121_private.attempt_transition();
CREATE FUNCTION pi121_private.head_transition() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
  IF TG_OP='DELETE' OR NEW.owner_id IS DISTINCT FROM OLD.owner_id OR NOT (
    (NEW.reserved_seq=OLD.reserved_seq+1 AND NEW.settled_seq=OLD.settled_seq AND NEW.tail_digest=OLD.tail_digest)
    OR (NEW.reserved_seq=OLD.reserved_seq AND NEW.settled_seq=OLD.settled_seq+1)) THEN
    RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='PI121_HEAD_NOT_MONOTONIC'; END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION pi121_private.head_transition() OWNER TO pi14_owner;
CREATE TRIGGER head_transition BEFORE UPDATE OR DELETE ON pi121_core.heads FOR EACH ROW EXECUTE FUNCTION pi121_private.head_transition();

GRANT USAGE ON SCHEMA pi121_core,pi121_private,pi14_core,pi14_fixture TO pi121_guard,pi121_auditor,pi121_reserver,pi121_confirmer,pi121_maintenance;
GRANT EXECUTE ON FUNCTION pi14_fixture.current_context() TO pi121_guard,pi121_auditor,pi121_reserver,pi121_confirmer,pi121_maintenance;
GRANT SELECT ON pi14_core.principals,pi14_core.actors,pi121_core.admissions,pi121_core.fences TO pi121_guard;
GRANT UPDATE(data_epoch) ON pi14_core.principals TO pi121_guard;
GRANT UPDATE(admission_epoch) ON pi121_core.fences TO pi121_guard,pi121_maintenance;
CREATE POLICY guard_owner ON pi14_core.principals FOR SELECT TO pi121_guard USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY guard_actor ON pi14_core.actors FOR SELECT TO pi121_guard USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY guard_lock ON pi14_core.principals FOR UPDATE TO pi121_guard USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (false);
CREATE POLICY exact_admission ON pi121_core.admissions FOR SELECT TO pi121_guard
USING (backend_pid=pg_backend_pid() AND transaction_id=pg_current_xact_id() AND session_login=session_user
  AND (owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id));
CREATE POLICY guard_fence_lock ON pi121_core.fences FOR UPDATE TO pi121_guard USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (false);
CREATE POLICY maintenance_fence ON pi121_core.fences FOR UPDATE TO pi121_maintenance USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (owner_id=(pi14_fixture.current_context()).owner_id);
DO $$ DECLARE n text; BEGIN
  FOREACH n IN ARRAY ARRAY['profiles','fences','heads'] LOOP
    EXECUTE format('GRANT SELECT ON pi121_core.%I TO pi121_guard,pi121_auditor,pi121_reserver,pi121_confirmer,pi121_maintenance',n);
    EXECUTE format('CREATE POLICY own_read ON pi121_core.%I FOR SELECT TO pi121_guard,pi121_auditor,pi121_reserver,pi121_confirmer,pi121_maintenance USING (owner_id=(pi14_fixture.current_context()).owner_id)',n);
  END LOOP;
END $$;
GRANT SELECT ON pi121_core.attempts TO pi121_auditor,pi121_reserver,pi121_confirmer;
CREATE POLICY audit_owner ON pi121_core.attempts FOR SELECT TO pi121_auditor USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY own_actor_read ON pi121_core.attempts FOR SELECT TO pi121_reserver,pi121_confirmer USING ((owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id));
GRANT INSERT ON pi121_core.attempts TO pi121_reserver;
GRANT UPDATE(reserved_seq) ON pi121_core.heads TO pi121_reserver;
GRANT UPDATE(settled_seq,tail_digest) ON pi121_core.heads TO pi121_confirmer;
GRANT UPDATE(state,effect_id,effect_version,closed_epoch,terminal_digest,terminal_xid) ON pi121_core.attempts TO pi121_confirmer;
CREATE POLICY own_reserve ON pi121_core.attempts FOR INSERT TO pi121_reserver WITH CHECK ((owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id));
CREATE POLICY own_confirm ON pi121_core.attempts FOR UPDATE TO pi121_confirmer USING ((owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id)) WITH CHECK ((owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id));
CREATE POLICY own_head_write ON pi121_core.heads FOR UPDATE TO pi121_reserver,pi121_confirmer USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (owner_id=(pi14_fixture.current_context()).owner_id);
GRANT USAGE ON SCHEMA pi114_core,pi114_private TO pi121_guard,pi121_auditor;
GRANT SELECT ON pi114_core.key_policy TO pi121_guard,pi121_auditor;
CREATE POLICY guard_key ON pi114_core.key_policy FOR SELECT TO pi121_guard,pi121_auditor USING (true);
GRANT EXECUTE ON FUNCTION pi114_private.probe_allowed(uuid,uuid,text) TO pi121_guard;

CREATE FUNCTION pi121_private.lock_current(o uuid,a uuid) RETURNS bigint
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE c pi14_fixture.bindings; admitted bigint; current_epoch bigint;
BEGIN
  IF current_setting('transaction_isolation')<>'read committed' OR current_setting('transaction_read_only')='on' THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI121_UNAVAILABLE'; END IF;
  c:=pi14_fixture.current_context();
  IF o IS NULL OR a IS NULL OR (c.owner_id,c.actor_id) IS DISTINCT FROM (o,a) THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI121_UNAVAILABLE'; END IF;
  -- Owner FIRST; read live values in a separate VOLATILE query after the wait.
  PERFORM 1 FROM pi14_core.principals p WHERE p.owner_id=o FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI121_UNAVAILABLE'; END IF;
  IF NOT EXISTS (SELECT 1 FROM pi14_core.principals p JOIN pi14_core.actors x ON x.owner_id=p.owner_id
    WHERE p.owner_id=o AND p.state='active' AND x.actor_id=a AND x.state='active' AND x.credential_epoch=c.credential_epoch) THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI121_UNAVAILABLE'; END IF;
  SELECT x.admission_epoch INTO admitted FROM pi121_core.admissions x
    WHERE x.backend_pid=pg_backend_pid() AND x.transaction_id=pg_current_xact_id() AND x.session_login=session_user AND x.owner_id=o AND x.actor_id=a;
  SELECT f.admission_epoch INTO current_epoch FROM pi121_core.fences f WHERE f.owner_id=o FOR SHARE;
  IF admitted IS NULL OR current_epoch IS NULL OR admitted<>current_epoch THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI121_UNAVAILABLE'; END IF;
  RETURN current_epoch;
END $$;
ALTER FUNCTION pi121_private.lock_current(uuid,uuid) OWNER TO pi121_guard;
CREATE FUNCTION pi121_private.require_scope(o uuid,sid uuid,op text,kv text) RETURNS void
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN
  IF sid IS NULL OR op IS NULL OR op NOT IN ('knowledge.propose','knowledge.revise')
    OR NOT EXISTS (SELECT 1 FROM pi114_core.key_policy k WHERE k.key_version=kv) THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI121_UNAVAILABLE'; END IF;
  IF NOT pi114_private.probe_allowed(o,sid,CASE op WHEN 'knowledge.propose' THEN 'propose' ELSE 'revise' END) THEN
    RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='PI121_FORBIDDEN'; END IF;
END $$;
ALTER FUNCTION pi121_private.require_scope(uuid,uuid,text,text) OWNER TO pi121_guard;
CREATE FUNCTION pi121_private.terminal_digest(j pi121_core.attempts) RETURNS text
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog AS $$
  SELECT encode(sha256(convert_to(array_to_string(ARRAY['alaxee.terminal-outcome-chain:0.1',j.owner_id::text,j.actor_id::text,
    j.operation,j.fingerprint_contract,j.api_version,j.key_version,j.key_digest,j.request_digest,j.scope_id::text,
    j.history_id::text,j.local_target_id::text,j.control_target_id::text,j.generation::text,j.execution_epoch::text,
    j.attempt_seq::text,j.reservation_id::text,j.previous_digest,j.state,coalesce(j.effect_id::text,'none'),
    coalesce(j.effect_version::text,'none'),coalesce(j.closed_epoch::text,'none')],E'\n')||E'\n','UTF8')),'hex')
$$;
ALTER FUNCTION pi121_private.terminal_digest(pi121_core.attempts) OWNER TO pi14_owner;
CREATE FUNCTION pi121_private.assert_history(o uuid) RETURNS void
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE p pi121_core.profiles; h pi121_core.heads; j pi121_core.attempts;
  n bigint:=0; complete bigint:=0; tail text:=repeat('0',64);
BEGIN
  IF o IS NULL OR o IS DISTINCT FROM (pi14_fixture.current_context()).owner_id THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI121_UNAVAILABLE'; END IF;
  SELECT * INTO p FROM pi121_core.profiles x WHERE x.owner_id=o;
  SELECT * INTO h FROM pi121_core.heads x WHERE x.owner_id=o;
  IF p.owner_id IS NULL OR h.owner_id IS NULL OR NOT EXISTS (SELECT 1 FROM pi114_core.key_policy k WHERE k.key_version=p.key_version) THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI121_INTEGRITY_ERROR'; END IF;
  FOR j IN SELECT * FROM pi121_core.attempts x WHERE x.owner_id=o ORDER BY x.attempt_seq LOOP
    n:=n+1;
    IF (j.history_id,j.local_target_id,j.control_target_id,j.generation,j.key_version)
      IS DISTINCT FROM (p.history_id,p.local_target_id,p.control_target_id,p.generation,p.key_version)
      OR j.attempt_seq<>n OR j.previous_digest<>tail THEN
      RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI121_INTEGRITY_ERROR'; END IF;
    IF j.state='PENDING' THEN
      IF j.attempt_seq<>h.reserved_seq OR j.attempt_seq<>h.settled_seq+1 THEN
        RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI121_INTEGRITY_ERROR'; END IF;
    ELSE
      complete:=complete+1;
      IF j.terminal_digest IS DISTINCT FROM pi121_private.terminal_digest(j) THEN
        RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI121_INTEGRITY_ERROR'; END IF;
      tail:=j.terminal_digest;
    END IF;
  END LOOP;
  IF n<>h.reserved_seq OR complete<>h.settled_seq OR tail<>h.tail_digest THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI121_INTEGRITY_ERROR'; END IF;
END $$;
ALTER FUNCTION pi121_private.assert_history(uuid) OWNER TO pi121_auditor;
CREATE FUNCTION pi121_private.deferred_history() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN PERFORM pi121_private.assert_history(CASE WHEN TG_OP='DELETE' THEN OLD.owner_id ELSE NEW.owner_id END); RETURN NULL; END $$;
ALTER FUNCTION pi121_private.deferred_history() OWNER TO pi121_auditor;
CREATE CONSTRAINT TRIGGER history_head AFTER INSERT OR UPDATE OR DELETE ON pi121_core.heads
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION pi121_private.deferred_history();
CREATE CONSTRAINT TRIGGER history_attempt AFTER INSERT OR UPDATE OR DELETE ON pi121_core.attempts
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION pi121_private.deferred_history();

-- API reservation result deliberately excludes effects, terminal digest, receipt and transaction IDs.
CREATE TYPE pi121_core.reservation AS (
  owner_id uuid,actor_id uuid,operation text,fingerprint_contract text,api_version text,key_version text,key_digest text,request_digest text,scope_id uuid,
  history_id uuid,local_target_id uuid,control_target_id uuid,generation bigint,execution_epoch bigint,attempt_seq bigint,reservation_id uuid,previous_digest text,state text
);
ALTER TYPE pi121_core.reservation OWNER TO pi14_owner;
-- Typed, protected synthetic metadata, not a replacement for strict raw/HMAC or a peer-epoch oracle.
CREATE FUNCTION pi121_entry.reserve_probe(o uuid,a uuid,op text,fc text,av text,kv text,kd text,rd text,sid uuid,ee bigint)
RETURNS SETOF pi121_core.reservation LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE p pi121_core.profiles; h pi121_core.heads; r pi121_core.attempts;
BEGIN
  PERFORM pi121_private.lock_current(o,a); PERFORM pi121_private.require_scope(o,sid,op,kv);
  PERFORM pi121_private.assert_history(o);
  IF fc IS DISTINCT FROM 'alaxee.idempotency-fingerprint:0.1' OR av IS DISTINCT FROM '0.1'
    OR NOT coalesce(kd ~ '^[0-9a-f]{64}$',false) OR NOT coalesce(rd ~ '^[0-9a-f]{64}$',false)
    OR ee IS NULL OR ee NOT BETWEEN 1 AND 9007199254740991 THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='PI121_INVALID_METADATA'; END IF;
  SELECT * INTO r FROM pi121_core.attempts x WHERE (x.owner_id,x.actor_id,x.operation,x.key_digest)=(o,a,op,kd);
  IF FOUND THEN
    IF (r.fingerprint_contract,r.api_version,r.key_version,r.scope_id,r.execution_epoch) IS DISTINCT FROM (fc,av,kv,sid,ee) THEN
      RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI121_INTEGRITY_ERROR'; END IF;
    IF r.request_digest<>rd THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI121_IDEMPOTENCY_CONFLICT'; END IF;
    RETURN NEXT jsonb_populate_record(NULL::pi121_core.reservation,to_jsonb(r)); RETURN;
  END IF;
  SELECT * INTO p FROM pi121_core.profiles x WHERE x.owner_id=o;
  SELECT * INTO h FROM pi121_core.heads x WHERE x.owner_id=o;
  IF h.reserved_seq<>h.settled_seq THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI121_BUSY'; END IF;
  IF h.reserved_seq>=8 THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI121_BOUND_EXCEEDED'; END IF;
  INSERT INTO pi121_core.attempts(owner_id,actor_id,operation,fingerprint_contract,api_version,key_version,key_digest,request_digest,scope_id,
    history_id,local_target_id,control_target_id,generation,execution_epoch,attempt_seq,reservation_id,previous_digest,state)
  VALUES(o,a,op,fc,av,kv,kd,rd,sid,p.history_id,p.local_target_id,p.control_target_id,p.generation,ee,h.reserved_seq+1,gen_random_uuid(),h.tail_digest,'PENDING') RETURNING * INTO r;
  UPDATE pi121_core.heads SET reserved_seq=r.attempt_seq WHERE owner_id=o;
  PERFORM pi121_private.assert_history(o);
  RETURN NEXT jsonb_populate_record(NULL::pi121_core.reservation,to_jsonb(r));
END $$;
ALTER FUNCTION pi121_entry.reserve_probe(uuid,uuid,text,text,text,text,text,text,uuid,bigint) OWNER TO pi121_reserver;
-- PRIVATE: accepts only complete original+result metadata from the trusted paired host.
-- A digest is NOT remote attestation; SQL cannot verify the separate local PG or its COMMIT.
CREATE FUNCTION pi121_admin.confirm_terminal(proof jsonb) RETURNS SETOF pi121_core.attempts
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE c pi14_fixture.bindings; p pi121_core.attempts; r pi121_core.attempts; h pi121_core.heads;
BEGIN
  c:=pi14_fixture.current_context(); PERFORM pi121_private.lock_current(c.owner_id,c.actor_id);
  IF jsonb_typeof(proof) IS DISTINCT FROM 'object' THEN RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='PI121_INVALID_PROOF'; END IF;
  IF (SELECT count(*) FROM jsonb_object_keys(proof))<>22 OR EXISTS (SELECT 1 FROM jsonb_object_keys(proof) AS k(name)
    WHERE name NOT IN ('owner_id','actor_id','operation','fingerprint_contract','api_version','key_version','key_digest','request_digest','scope_id',
      'history_id','local_target_id','control_target_id','generation','execution_epoch','attempt_seq','reservation_id','previous_digest',
      'state','effect_id','effect_version','closed_epoch','terminal_digest')) THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='PI121_INVALID_PROOF'; END IF;
  p:=jsonb_populate_record(NULL::pi121_core.attempts,proof);
  IF (p.owner_id,p.actor_id) IS DISTINCT FROM (c.owner_id,c.actor_id) THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI121_INTEGRITY_ERROR'; END IF;
  PERFORM pi121_private.require_scope(p.owner_id,p.scope_id,p.operation,p.key_version);
  PERFORM pi121_private.assert_history(p.owner_id);
  SELECT * INTO r FROM pi121_core.attempts x WHERE x.owner_id=p.owner_id AND x.reservation_id=p.reservation_id AND x.actor_id=p.actor_id;
  IF NOT FOUND OR (p.owner_id,p.actor_id,p.operation,p.fingerprint_contract,p.api_version,p.key_version,p.key_digest,p.request_digest,p.scope_id,
      p.history_id,p.local_target_id,p.control_target_id,p.generation,p.execution_epoch,p.attempt_seq,p.reservation_id,p.previous_digest)
    IS DISTINCT FROM (r.owner_id,r.actor_id,r.operation,r.fingerprint_contract,r.api_version,r.key_version,r.key_digest,r.request_digest,r.scope_id,
      r.history_id,r.local_target_id,r.control_target_id,r.generation,r.execution_epoch,r.attempt_seq,r.reservation_id,r.previous_digest) THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI121_INTEGRITY_ERROR'; END IF;
  IF r.reserved_xid=pg_current_xact_id() THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI121_RESERVATION_NOT_SETTLED'; END IF;
  IF NOT coalesce((p.state='COMMITTED' AND p.effect_id IS NOT NULL AND p.effect_version=1 AND p.closed_epoch IS NULL)
    OR (p.state='ABORTED_FENCED' AND p.effect_id IS NULL AND p.effect_version IS NULL AND p.closed_epoch>p.execution_epoch AND p.closed_epoch<=9007199254740991),false)
    OR p.terminal_digest IS DISTINCT FROM pi121_private.terminal_digest(p) OR p.terminal_digest IS NULL THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI121_INTEGRITY_ERROR'; END IF;
  SELECT * INTO h FROM pi121_core.heads x WHERE x.owner_id=p.owner_id;
  -- Even an exact old terminal may NOT bypass a later pending/current head.
  IF h.reserved_seq<>r.attempt_seq OR (r.state='PENDING' AND h.settled_seq<>r.attempt_seq-1)
    OR (r.state<>'PENDING' AND (h.settled_seq<>r.attempt_seq OR h.tail_digest IS DISTINCT FROM r.terminal_digest)) THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI121_INTEGRITY_ERROR'; END IF;
  IF r.state<>'PENDING' THEN
    IF (p.state,p.effect_id,p.effect_version,p.closed_epoch,p.terminal_digest)
      IS DISTINCT FROM (r.state,r.effect_id,r.effect_version,r.closed_epoch,r.terminal_digest) THEN
      RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI121_INTEGRITY_ERROR'; END IF;
    RETURN NEXT r; RETURN;
  END IF;
  UPDATE pi121_core.attempts SET state=p.state,effect_id=p.effect_id,effect_version=p.effect_version,closed_epoch=p.closed_epoch,
    terminal_digest=p.terminal_digest,terminal_xid=pg_current_xact_id() WHERE owner_id=r.owner_id AND reservation_id=r.reservation_id RETURNING * INTO r;
  UPDATE pi121_core.heads SET settled_seq=r.attempt_seq,tail_digest=r.terminal_digest WHERE owner_id=r.owner_id;
  PERFORM pi121_private.assert_history(r.owner_id);
  RETURN NEXT r;
END $$;
ALTER FUNCTION pi121_admin.confirm_terminal(jsonb) OWNER TO pi121_confirmer;
CREATE FUNCTION pi121_admin.advance_fence(o uuid,expected_epoch bigint) RETURNS bigint
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE c pi14_fixture.bindings; current_epoch bigint;
BEGIN
  c:=pi14_fixture.current_context(); current_epoch:=pi121_private.lock_current(o,c.actor_id);
  IF expected_epoch IS NULL OR expected_epoch NOT BETWEEN 1 AND 9007199254740990 THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='PI121_INVALID_EPOCH'; END IF;
  IF current_epoch<>expected_epoch THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI121_FENCE_CONFLICT'; END IF;
  UPDATE pi121_core.fences SET admission_epoch=current_epoch+1 WHERE owner_id=o;
  RETURN current_epoch+1;
END $$;
ALTER FUNCTION pi121_admin.advance_fence(uuid,bigint) OWNER TO pi121_maintenance;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA pi121_private,pi121_entry,pi121_admin FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pi121_private.lock_current(uuid,uuid) TO pi121_reserver,pi121_confirmer,pi121_maintenance;
GRANT EXECUTE ON FUNCTION pi121_private.require_scope(uuid,uuid,text,text),pi121_private.assert_history(uuid) TO pi121_reserver,pi121_confirmer;
GRANT EXECUTE ON FUNCTION pi121_private.terminal_digest(pi121_core.attempts) TO pi121_confirmer,pi121_auditor;
GRANT EXECUTE ON FUNCTION pi121_private.assert_history(uuid) TO pi121_auditor;
GRANT USAGE ON SCHEMA pi121_entry TO pi14_api;
GRANT EXECUTE ON FUNCTION pi121_entry.reserve_probe(uuid,uuid,text,text,text,text,text,text,uuid,bigint) TO pi14_api;
GRANT USAGE ON SCHEMA pi121_admin TO pi121_reconciler,pi121_maintenance;
GRANT EXECUTE ON FUNCTION pi121_admin.confirm_terminal(jsonb) TO pi121_reconciler;
-- Control installation never exposes a local effect entry or a caller-supplied digest confirmation to API.
REVOKE EXECUTE ON FUNCTION pi114_entry.apply_probe(uuid,uuid,text,text,text,text,text,text,uuid,timestamptz) FROM pi14_api;
-- No DELETE, slot-freeing cancel, generation rewrite, old mirror modification, or claim of peer currentness.
