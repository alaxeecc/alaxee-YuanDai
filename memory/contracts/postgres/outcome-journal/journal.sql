-- PI-1.20 ONLY: install BEFORE requests in ONE NEW owned synthetic PG, never an existing target.
-- New local storage profile; no control confirmation, pending clearance, online cutover or restore.
-- Bootstrap/issue/admission binder is trusted SYNTHETIC authority, not Auth or remote attestation.
CREATE ROLE pi120_guard NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE pi120_auditor NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE pi120_executor NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE pi120_maintenance NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE SCHEMA pi120_core AUTHORIZATION pi14_owner;
CREATE SCHEMA pi120_private AUTHORIZATION pi14_owner;
CREATE SCHEMA pi120_entry AUTHORIZATION pi14_owner;
CREATE SCHEMA pi120_admin AUTHORIZATION pi14_owner;
CREATE TABLE pi120_core.profiles (
  owner_id uuid PRIMARY KEY REFERENCES pi14_core.principals(owner_id),
  history_id uuid NOT NULL, local_target_id uuid NOT NULL, control_target_id uuid NOT NULL,
  generation bigint NOT NULL CHECK (generation=1),
  key_version text NOT NULL REFERENCES pi114_core.key_policy(key_version),
  CHECK (local_target_id<>control_target_id),
  UNIQUE (owner_id,history_id,local_target_id,control_target_id,generation)
);
CREATE TABLE pi120_core.fences (
  owner_id uuid PRIMARY KEY REFERENCES pi120_core.profiles(owner_id),
  admission_epoch bigint NOT NULL CHECK (admission_epoch BETWEEN 1 AND 9007199254740991)
);
CREATE TABLE pi120_core.admissions (
  backend_pid integer NOT NULL, transaction_id xid8 NOT NULL, session_login name NOT NULL,
  owner_id uuid NOT NULL, actor_id uuid NOT NULL,
  admission_epoch bigint NOT NULL CHECK (admission_epoch BETWEEN 1 AND 9007199254740991),
  PRIMARY KEY (backend_pid,transaction_id),
  FOREIGN KEY (owner_id,actor_id) REFERENCES pi14_core.actors(owner_id,actor_id)
);
-- These are protected test-issuer inputs, NOT a second database or proof of its COMMIT/currentness.
CREATE TABLE pi120_core.issues (
  owner_id uuid NOT NULL, actor_id uuid NOT NULL,
  operation text NOT NULL CHECK (operation IN ('knowledge.propose','knowledge.revise')),
  fingerprint_contract text NOT NULL CHECK (fingerprint_contract='alaxee.idempotency-fingerprint:0.1'),
  api_version text NOT NULL CHECK (api_version='0.1'),
  key_version text NOT NULL REFERENCES pi114_core.key_policy(key_version),
  key_digest text NOT NULL CHECK (key_digest ~ '^[0-9a-f]{64}$'),
  request_digest text NOT NULL CHECK (request_digest ~ '^[0-9a-f]{64}$'), scope_id uuid NOT NULL,
  history_id uuid NOT NULL, local_target_id uuid NOT NULL, control_target_id uuid NOT NULL,
  generation bigint NOT NULL CHECK (generation=1),
  execution_epoch bigint NOT NULL CHECK (execution_epoch BETWEEN 1 AND 9007199254740991),
  attempt_seq bigint NOT NULL CHECK (attempt_seq BETWEEN 1 AND 8),
  reservation_id uuid NOT NULL, previous_digest text NOT NULL CHECK (previous_digest ~ '^[0-9a-f]{64}$'),
  issued_xid xid8 NOT NULL DEFAULT pg_current_xact_id(),
  PRIMARY KEY (owner_id,reservation_id),
  FOREIGN KEY (owner_id,actor_id) REFERENCES pi14_core.actors(owner_id,actor_id),
  FOREIGN KEY (owner_id,scope_id) REFERENCES pi14_core.scopes(owner_id,scope_id),
  FOREIGN KEY (owner_id,history_id,local_target_id,control_target_id,generation)
    REFERENCES pi120_core.profiles(owner_id,history_id,local_target_id,control_target_id,generation)
);
CREATE TABLE pi120_core.heads (
  owner_id uuid PRIMARY KEY REFERENCES pi120_core.profiles(owner_id),
  registered_seq bigint NOT NULL CHECK (registered_seq BETWEEN 0 AND 8),
  terminal_seq bigint NOT NULL CHECK (terminal_seq BETWEEN 0 AND 8),
  tail_digest text NOT NULL CHECK (tail_digest ~ '^[0-9a-f]{64}$'),
  CHECK (registered_seq=terminal_seq OR registered_seq=terminal_seq+1)
);
CREATE TABLE pi120_core.journal (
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
  registered_xid xid8 NOT NULL DEFAULT pg_current_xact_id(), terminal_xid xid8,
  PRIMARY KEY (owner_id,attempt_seq), UNIQUE (owner_id,reservation_id),
  -- key_version is deliberately NOT part of this lookup identity; aborted keys remain used.
  UNIQUE (owner_id,actor_id,operation,key_digest), UNIQUE (owner_id,effect_id),
  FOREIGN KEY (owner_id,reservation_id) REFERENCES pi120_core.issues(owner_id,reservation_id),
  CHECK ((state='PENDING' AND num_nonnulls(effect_id,effect_version,closed_epoch,terminal_digest,terminal_xid)=0)
    OR (state='COMMITTED' AND effect_id IS NOT NULL AND effect_version=1 AND effect_version IS NOT NULL AND closed_epoch IS NULL
      AND terminal_digest ~ '^[0-9a-f]{64}$' AND terminal_digest IS NOT NULL AND terminal_xid IS NOT NULL)
    OR (state='ABORTED_FENCED' AND effect_id IS NULL AND effect_version IS NULL
      AND closed_epoch>execution_epoch AND closed_epoch<=9007199254740991 AND closed_epoch IS NOT NULL
      AND terminal_digest ~ '^[0-9a-f]{64}$' AND terminal_digest IS NOT NULL AND terminal_xid IS NOT NULL))
);
DO $$ DECLARE n text; BEGIN
  FOREACH n IN ARRAY ARRAY['profiles','fences','admissions','issues','heads','journal'] LOOP
    EXECUTE format('ALTER TABLE pi120_core.%I OWNER TO pi14_owner',n);
    EXECUTE format('ALTER TABLE pi120_core.%I ENABLE ROW LEVEL SECURITY',n);
    EXECUTE format('ALTER TABLE pi120_core.%I FORCE ROW LEVEL SECURITY',n);
  END LOOP;
END $$;
CREATE FUNCTION pi120_private.fixed_input() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='PI120_FIXED_INPUT'; END $$;
ALTER FUNCTION pi120_private.fixed_input() OWNER TO pi14_owner;
CREATE TRIGGER fixed_profile BEFORE UPDATE OR DELETE ON pi120_core.profiles FOR EACH ROW EXECUTE FUNCTION pi120_private.fixed_input();
CREATE TRIGGER fixed_issue BEFORE UPDATE OR DELETE ON pi120_core.issues FOR EACH ROW EXECUTE FUNCTION pi120_private.fixed_input();
CREATE FUNCTION pi120_private.monotonic_fence() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
  IF TG_OP='DELETE' OR NEW.owner_id IS DISTINCT FROM OLD.owner_id OR OLD.admission_epoch>=9007199254740991
    OR NEW.admission_epoch<>OLD.admission_epoch+1 THEN
    RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='PI120_FENCE_NOT_MONOTONIC'; END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION pi120_private.monotonic_fence() OWNER TO pi14_owner;
CREATE TRIGGER monotonic_fence BEFORE UPDATE OR DELETE ON pi120_core.fences FOR EACH ROW EXECUTE FUNCTION pi120_private.monotonic_fence();
CREATE FUNCTION pi120_private.journal_transition() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
  IF TG_OP='INSERT' THEN
    IF NEW.state<>'PENDING' OR NEW.registered_xid<>pg_current_xact_id() THEN
      RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='PI120_INVALID_REGISTRATION'; END IF;
    RETURN NEW;
  END IF;
  IF TG_OP='DELETE' THEN RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='PI120_JOURNAL_IMMUTABLE'; END IF;
  IF (NEW.owner_id,NEW.actor_id,NEW.operation,NEW.fingerprint_contract,NEW.api_version,NEW.key_version,NEW.key_digest,
      NEW.request_digest,NEW.scope_id,NEW.history_id,NEW.local_target_id,NEW.control_target_id,NEW.generation,
      NEW.execution_epoch,NEW.attempt_seq,NEW.reservation_id,NEW.previous_digest,NEW.registered_xid)
    IS DISTINCT FROM
     (OLD.owner_id,OLD.actor_id,OLD.operation,OLD.fingerprint_contract,OLD.api_version,OLD.key_version,OLD.key_digest,
      OLD.request_digest,OLD.scope_id,OLD.history_id,OLD.local_target_id,OLD.control_target_id,OLD.generation,
      OLD.execution_epoch,OLD.attempt_seq,OLD.reservation_id,OLD.previous_digest,OLD.registered_xid)
    OR OLD.state<>'PENDING' OR NEW.state NOT IN ('COMMITTED','ABORTED_FENCED') THEN
    RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='PI120_JOURNAL_IMMUTABLE'; END IF;
  IF OLD.registered_xid=pg_current_xact_id() OR NEW.terminal_xid IS DISTINCT FROM pg_current_xact_id() THEN
    RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='PI120_REGISTRATION_NOT_SETTLED'; END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION pi120_private.journal_transition() OWNER TO pi14_owner;
CREATE TRIGGER journal_transition BEFORE INSERT OR UPDATE OR DELETE ON pi120_core.journal FOR EACH ROW EXECUTE FUNCTION pi120_private.journal_transition();
CREATE FUNCTION pi120_private.head_transition() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
  IF TG_OP='DELETE' THEN RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='PI120_HEAD_IMMUTABLE'; END IF;
  IF NEW.owner_id IS DISTINCT FROM OLD.owner_id OR NOT (
    (NEW.registered_seq=OLD.registered_seq+1 AND NEW.terminal_seq=OLD.terminal_seq AND NEW.tail_digest=OLD.tail_digest)
    OR (NEW.registered_seq=OLD.registered_seq AND NEW.terminal_seq=OLD.terminal_seq+1)) THEN
    RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='PI120_HEAD_NOT_MONOTONIC'; END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION pi120_private.head_transition() OWNER TO pi14_owner;
CREATE TRIGGER head_transition BEFORE UPDATE OR DELETE ON pi120_core.heads FOR EACH ROW EXECUTE FUNCTION pi120_private.head_transition();

GRANT USAGE ON SCHEMA pi120_core,pi120_private,pi14_core,pi14_fixture TO pi120_guard,pi120_auditor,pi120_executor,pi120_maintenance;
GRANT EXECUTE ON FUNCTION pi14_fixture.current_context() TO pi120_guard,pi120_auditor,pi120_executor,pi120_maintenance;
GRANT SELECT ON pi14_core.principals,pi14_core.actors,pi120_core.profiles,pi120_core.fences,pi120_core.admissions TO pi120_guard;
GRANT UPDATE (data_epoch) ON pi14_core.principals TO pi120_guard;
GRANT UPDATE (admission_epoch) ON pi120_core.fences TO pi120_guard,pi120_maintenance;
CREATE POLICY guard_principals ON pi14_core.principals FOR SELECT TO pi120_guard USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY guard_actors ON pi14_core.actors FOR SELECT TO pi120_guard USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY guard_owner_lock ON pi14_core.principals FOR UPDATE TO pi120_guard USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (false);
CREATE POLICY exact_admission ON pi120_core.admissions FOR SELECT TO pi120_guard
USING (backend_pid=pg_backend_pid() AND transaction_id=pg_current_xact_id() AND session_login=session_user
  AND (owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id));
DO $$ DECLARE n text; BEGIN
  FOREACH n IN ARRAY ARRAY['profiles','fences'] LOOP
    EXECUTE format('CREATE POLICY own_read ON pi120_core.%I FOR SELECT TO pi120_guard,pi120_auditor,pi120_executor,pi120_maintenance USING (owner_id=(pi14_fixture.current_context()).owner_id)',n);
  END LOOP;
  FOREACH n IN ARRAY ARRAY['issues','heads','journal'] LOOP
    EXECUTE format('CREATE POLICY audit_owner ON pi120_core.%I FOR SELECT TO pi120_auditor USING (owner_id=(pi14_fixture.current_context()).owner_id)',n);
  END LOOP;
  FOREACH n IN ARRAY ARRAY['issues','journal'] LOOP
    EXECUTE format('CREATE POLICY own_actor_read ON pi120_core.%I FOR SELECT TO pi120_executor,pi120_maintenance USING ((owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id))',n);
  END LOOP;
END $$;
CREATE POLICY guard_fence_lock ON pi120_core.fences FOR UPDATE TO pi120_guard USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (false);
CREATE POLICY maintenance_fence ON pi120_core.fences FOR UPDATE TO pi120_maintenance USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (owner_id=(pi14_fixture.current_context()).owner_id);
GRANT SELECT ON pi120_core.profiles,pi120_core.fences,pi120_core.issues,pi120_core.heads,pi120_core.journal TO pi120_auditor,pi120_executor,pi120_maintenance;
GRANT INSERT ON pi120_core.journal TO pi120_executor;
GRANT UPDATE (state,effect_id,effect_version,closed_epoch,terminal_digest,terminal_xid) ON pi120_core.journal TO pi120_executor;
GRANT UPDATE (state,closed_epoch,terminal_digest,terminal_xid) ON pi120_core.journal TO pi120_maintenance;
GRANT UPDATE (registered_seq,terminal_seq,tail_digest) ON pi120_core.heads TO pi120_executor;
GRANT UPDATE (terminal_seq,tail_digest) ON pi120_core.heads TO pi120_maintenance;
CREATE POLICY own_head_read ON pi120_core.heads FOR SELECT TO pi120_executor,pi120_maintenance USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY own_head_write ON pi120_core.heads FOR UPDATE TO pi120_executor,pi120_maintenance USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY own_registration ON pi120_core.journal FOR INSERT TO pi120_executor WITH CHECK ((owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id));
CREATE POLICY own_terminal ON pi120_core.journal FOR UPDATE TO pi120_executor,pi120_maintenance
USING ((owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id))
WITH CHECK ((owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id));
GRANT USAGE ON SCHEMA pi114_core TO pi120_auditor;
GRANT SELECT ON pi114_core.key_policy,pi114_core.effects,pi114_core.used_keys TO pi120_auditor;
CREATE POLICY audit_key_policy ON pi114_core.key_policy FOR SELECT TO pi120_auditor USING (true);
CREATE POLICY audit_effects ON pi114_core.effects FOR SELECT TO pi120_auditor USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY audit_keys ON pi114_core.used_keys FOR SELECT TO pi120_auditor USING (owner_id=(pi14_fixture.current_context()).owner_id);
GRANT USAGE ON SCHEMA pi114_entry TO pi120_executor;
GRANT USAGE ON SCHEMA pi114_private TO pi120_executor,pi120_maintenance;
GRANT EXECUTE ON FUNCTION pi114_private.probe_allowed(uuid,uuid,text) TO pi120_executor,pi120_maintenance;
GRANT EXECUTE ON FUNCTION pi114_entry.apply_probe(uuid,uuid,text,text,text,text,text,text,uuid,timestamptz) TO pi120_executor;

CREATE FUNCTION pi120_private.lock_current(o uuid,a uuid) RETURNS bigint
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE c pi14_fixture.bindings; admitted bigint; current_epoch bigint;
BEGIN
  IF current_setting('transaction_isolation')<>'read committed' OR current_setting('transaction_read_only')='on' THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI120_UNAVAILABLE'; END IF;
  c:=pi14_fixture.current_context();
  IF o IS NULL OR a IS NULL OR (c.owner_id,c.actor_id) IS DISTINCT FROM (o,a) THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI120_UNAVAILABLE'; END IF;
  -- Always Owner FIRST. A VOLATILE READ COMMITTED query AFTER this wait reads the live fence.
  PERFORM 1 FROM pi14_core.principals p WHERE p.owner_id=o FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI120_UNAVAILABLE'; END IF;
  IF NOT EXISTS (SELECT 1 FROM pi14_core.principals p JOIN pi14_core.actors x ON x.owner_id=p.owner_id
    WHERE p.owner_id=o AND p.state='active' AND x.actor_id=a AND x.state='active' AND x.credential_epoch=c.credential_epoch) THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI120_UNAVAILABLE'; END IF;
  SELECT x.admission_epoch INTO admitted FROM pi120_core.admissions x
    WHERE x.backend_pid=pg_backend_pid() AND x.transaction_id=pg_current_xact_id() AND x.session_login=session_user AND x.owner_id=o AND x.actor_id=a;
  SELECT f.admission_epoch INTO current_epoch FROM pi120_core.fences f WHERE f.owner_id=o FOR SHARE;
  IF admitted IS NULL OR current_epoch IS NULL OR admitted<>current_epoch THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI120_UNAVAILABLE'; END IF;
  RETURN current_epoch;
END $$;
ALTER FUNCTION pi120_private.lock_current(uuid,uuid) OWNER TO pi120_guard;
-- Exactly the PI-1.19 terminal-outcome-chain:0.1 ASCII framing, not raw-request canonicalization/signature.
CREATE FUNCTION pi120_private.terminal_digest(j pi120_core.journal) RETURNS text
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog AS $$
  SELECT encode(sha256(convert_to(array_to_string(ARRAY['alaxee.terminal-outcome-chain:0.1',j.owner_id::text,j.actor_id::text,
    j.operation,j.fingerprint_contract,j.api_version,j.key_version,j.key_digest,j.request_digest,j.scope_id::text,
    j.history_id::text,j.local_target_id::text,j.control_target_id::text,j.generation::text,j.execution_epoch::text,
    j.attempt_seq::text,j.reservation_id::text,j.previous_digest,j.state,coalesce(j.effect_id::text,'none'),
    coalesce(j.effect_version::text,'none'),coalesce(j.closed_epoch::text,'none')],E'\n')||E'\n','UTF8')),'hex')
$$;
ALTER FUNCTION pi120_private.terminal_digest(pi120_core.journal) OWNER TO pi14_owner;
CREATE FUNCTION pi120_private.assert_history(o uuid) RETURNS void
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE p pi120_core.profiles; h pi120_core.heads; j pi120_core.journal; r pi120_core.issues;
  k pi114_core.used_keys; n bigint:=0; terminal_count bigint:=0; committed_count bigint:=0; tail text:=repeat('0',64);
BEGIN
  IF o IS NULL OR o IS DISTINCT FROM (pi14_fixture.current_context()).owner_id THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI120_UNAVAILABLE'; END IF;
  SELECT * INTO p FROM pi120_core.profiles x WHERE x.owner_id=o;
  IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI120_INTEGRITY_ERROR'; END IF;
  SELECT * INTO h FROM pi120_core.heads x WHERE x.owner_id=o;
  IF NOT FOUND OR NOT EXISTS (SELECT 1 FROM pi114_core.key_policy x WHERE x.key_version=p.key_version) THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI120_INTEGRITY_ERROR'; END IF;
  FOR j IN SELECT * FROM pi120_core.journal x WHERE x.owner_id=o ORDER BY x.attempt_seq LOOP
    n:=n+1;
    SELECT * INTO r FROM pi120_core.issues x WHERE x.owner_id=o AND x.reservation_id=j.reservation_id;
    IF NOT FOUND OR (j.owner_id,j.actor_id,j.operation,j.fingerprint_contract,j.api_version,j.key_version,j.key_digest,
        j.request_digest,j.scope_id,j.history_id,j.local_target_id,j.control_target_id,j.generation,j.execution_epoch,j.attempt_seq,j.reservation_id,j.previous_digest)
      IS DISTINCT FROM
       (r.owner_id,r.actor_id,r.operation,r.fingerprint_contract,r.api_version,r.key_version,r.key_digest,
        r.request_digest,r.scope_id,r.history_id,r.local_target_id,r.control_target_id,r.generation,r.execution_epoch,r.attempt_seq,r.reservation_id,r.previous_digest)
      OR (j.history_id,j.local_target_id,j.control_target_id,j.generation,j.key_version)
        IS DISTINCT FROM (p.history_id,p.local_target_id,p.control_target_id,p.generation,p.key_version)
      OR j.attempt_seq<>n OR j.previous_digest<>tail THEN
      RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI120_INTEGRITY_ERROR'; END IF;
    IF j.state='PENDING' THEN
      IF j.attempt_seq<>h.registered_seq OR j.attempt_seq<>h.terminal_seq+1 THEN
        RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI120_INTEGRITY_ERROR'; END IF;
    ELSE
      terminal_count:=terminal_count+1;
      IF j.terminal_digest IS DISTINCT FROM pi120_private.terminal_digest(j) THEN
        RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI120_INTEGRITY_ERROR'; END IF;
      tail:=j.terminal_digest;
      IF j.state='COMMITTED' THEN
        committed_count:=committed_count+1;
        SELECT * INTO k FROM pi114_core.used_keys x WHERE (x.owner_id,x.actor_id,x.operation,x.key_digest)=(o,j.actor_id,j.operation,j.key_digest);
        IF NOT FOUND OR (k.fingerprint_contract,k.api_version,k.key_version,k.request_digest,k.scope_id,k.effect_id,k.effect_version)
            IS DISTINCT FROM (j.fingerprint_contract,j.api_version,j.key_version,j.request_digest,j.scope_id,j.effect_id,j.effect_version)
          OR NOT EXISTS (SELECT 1 FROM pi114_core.effects x WHERE (x.owner_id,x.actor_id,x.operation,x.scope_id,x.effect_id,x.effect_version)
            =(o,j.actor_id,j.operation,j.scope_id,j.effect_id,j.effect_version)) THEN
          RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI120_INTEGRITY_ERROR'; END IF;
      END IF;
    END IF;
    IF j.state<>'COMMITTED' AND EXISTS (SELECT 1 FROM pi114_core.used_keys x WHERE (x.owner_id,x.actor_id,x.operation,x.key_digest)=(o,j.actor_id,j.operation,j.key_digest)) THEN
      RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI120_INTEGRITY_ERROR'; END IF;
  END LOOP;
  IF n<>h.registered_seq OR terminal_count<>h.terminal_seq OR tail<>h.tail_digest
    OR (SELECT count(*) FROM pi114_core.used_keys x WHERE x.owner_id=o)<>committed_count
    OR (SELECT count(*) FROM pi114_core.effects x WHERE x.owner_id=o)<>committed_count THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI120_INTEGRITY_ERROR'; END IF;
END $$;
ALTER FUNCTION pi120_private.assert_history(uuid) OWNER TO pi120_auditor;

CREATE FUNCTION pi120_entry.register_intent(rid uuid) RETURNS text
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE c pi14_fixture.bindings; current_epoch bigint; r pi120_core.issues; h pi120_core.heads;
BEGIN
  c:=pi14_fixture.current_context(); current_epoch:=pi120_private.lock_current(c.owner_id,c.actor_id);
  PERFORM pi120_private.assert_history(c.owner_id);
  SELECT * INTO r FROM pi120_core.issues x WHERE x.owner_id=c.owner_id AND x.actor_id=c.actor_id AND x.reservation_id=rid;
  IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI120_UNAVAILABLE'; END IF;
  IF NOT pi114_private.probe_allowed(c.owner_id,r.scope_id,CASE r.operation WHEN 'knowledge.propose' THEN 'propose' ELSE 'revise' END) THEN
    RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='PI120_FORBIDDEN'; END IF;
  IF EXISTS (SELECT 1 FROM pi120_core.journal x WHERE x.owner_id=c.owner_id AND x.reservation_id=rid) THEN RETURN 'EXISTING_INTENT'; END IF;
  IF r.execution_epoch<>current_epoch OR r.issued_xid=pg_current_xact_id() THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI120_FENCED'; END IF;
  IF EXISTS (SELECT 1 FROM pi120_core.journal x WHERE (x.owner_id,x.actor_id,x.operation,x.key_digest)=(r.owner_id,r.actor_id,r.operation,r.key_digest)) THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI120_KEY_REUSED'; END IF;
  SELECT * INTO h FROM pi120_core.heads x WHERE x.owner_id=c.owner_id;
  IF h.registered_seq<>h.terminal_seq THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI120_BUSY'; END IF;
  IF r.attempt_seq<>h.registered_seq+1 OR r.previous_digest<>h.tail_digest THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI120_INTEGRITY_ERROR'; END IF;
  INSERT INTO pi120_core.journal (owner_id,actor_id,operation,fingerprint_contract,api_version,key_version,key_digest,request_digest,scope_id,
      history_id,local_target_id,control_target_id,generation,execution_epoch,attempt_seq,reservation_id,previous_digest,state)
    VALUES (r.owner_id,r.actor_id,r.operation,r.fingerprint_contract,r.api_version,r.key_version,r.key_digest,r.request_digest,r.scope_id,
      r.history_id,r.local_target_id,r.control_target_id,r.generation,r.execution_epoch,r.attempt_seq,r.reservation_id,r.previous_digest,'PENDING');
  UPDATE pi120_core.heads SET registered_seq=r.attempt_seq WHERE owner_id=c.owner_id;
  PERFORM pi120_private.assert_history(c.owner_id);
  RETURN 'REGISTERED_IN_CALLER_TX';
END $$;
ALTER FUNCTION pi120_entry.register_intent(uuid) OWNER TO pi120_executor;
CREATE FUNCTION pi120_entry.apply_registered_probe(rid uuid,deadline timestamptz)
RETURNS TABLE(disposition text,terminal_state text,terminal_digest text,authorization_granted boolean)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE c pi14_fixture.bindings; current_epoch bigint; j pi120_core.journal; result record;
BEGIN
  c:=pi14_fixture.current_context(); current_epoch:=pi120_private.lock_current(c.owner_id,c.actor_id);
  PERFORM pi120_private.assert_history(c.owner_id);
  SELECT * INTO j FROM pi120_core.journal x WHERE x.owner_id=c.owner_id AND x.actor_id=c.actor_id AND x.reservation_id=rid;
  IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI120_INTEGRITY_ERROR'; END IF;
  IF j.registered_xid=pg_current_xact_id() THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI120_REGISTRATION_NOT_SETTLED'; END IF;
  IF NOT pi114_private.probe_allowed(c.owner_id,j.scope_id,CASE j.operation WHEN 'knowledge.propose' THEN 'propose' ELSE 'revise' END) THEN
    RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='PI120_FORBIDDEN'; END IF;
  IF j.state<>'PENDING' THEN RETURN QUERY SELECT 'EXISTING_TERMINAL'::text,j.state,j.terminal_digest,false; RETURN; END IF;
  -- A NEW live admission must NEVER upgrade the immutable original execution epoch of a pending intent.
  IF current_epoch<>j.execution_epoch THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI120_FENCED'; END IF;
  SELECT * INTO result FROM pi114_entry.apply_probe(j.owner_id,j.actor_id,j.operation,j.fingerprint_contract,j.api_version,j.key_version,j.key_digest,j.request_digest,j.scope_id,deadline);
  IF result.disposition IS DISTINCT FROM 'NEW_LOCAL' OR result.effect_id IS NULL OR result.effect_version IS DISTINCT FROM 1::bigint THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI120_INTEGRITY_ERROR'; END IF;
  j.state:='COMMITTED'; j.effect_id:=result.effect_id; j.effect_version:=result.effect_version; j.terminal_xid:=pg_current_xact_id();
  j.terminal_digest:=pi120_private.terminal_digest(j);
  UPDATE pi120_core.journal SET state=j.state,effect_id=j.effect_id,effect_version=j.effect_version,terminal_xid=j.terminal_xid,terminal_digest=j.terminal_digest
    WHERE owner_id=j.owner_id AND reservation_id=rid;
  UPDATE pi120_core.heads SET terminal_seq=j.attempt_seq,tail_digest=j.terminal_digest WHERE owner_id=j.owner_id;
  PERFORM pi120_private.assert_history(c.owner_id);
  RETURN QUERY SELECT 'NEW_TERMINAL_IN_CALLER_TX'::text,j.state,j.terminal_digest,false;
END $$;
ALTER FUNCTION pi120_entry.apply_registered_probe(uuid,timestamptz) OWNER TO pi120_executor;
CREATE FUNCTION pi120_admin.advance_fence(o uuid,expected_epoch bigint) RETURNS bigint
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE c pi14_fixture.bindings; current_epoch bigint;
BEGIN
  c:=pi14_fixture.current_context(); current_epoch:=pi120_private.lock_current(o,c.actor_id);
  IF expected_epoch IS NULL OR expected_epoch NOT BETWEEN 1 AND 9007199254740990 THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='PI120_INVALID_EPOCH'; END IF;
  IF current_epoch<>expected_epoch THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI120_FENCE_CONFLICT'; END IF;
  UPDATE pi120_core.fences SET admission_epoch=current_epoch+1 WHERE owner_id=o;
  RETURN current_epoch+1;
END $$;
ALTER FUNCTION pi120_admin.advance_fence(uuid,bigint) OWNER TO pi120_maintenance;
CREATE FUNCTION pi120_admin.close_intent(rid uuid)
RETURNS TABLE(disposition text,terminal_state text,terminal_digest text,authorization_granted boolean)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE c pi14_fixture.bindings; current_epoch bigint; j pi120_core.journal;
BEGIN
  c:=pi14_fixture.current_context(); current_epoch:=pi120_private.lock_current(c.owner_id,c.actor_id);
  PERFORM pi120_private.assert_history(c.owner_id);
  SELECT * INTO j FROM pi120_core.journal x WHERE x.owner_id=c.owner_id AND x.actor_id=c.actor_id AND x.reservation_id=rid;
  -- Absence/timeout/a caller's ROLLBACK claim is NOT an original registered intent.
  IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI120_INTEGRITY_ERROR'; END IF;
  IF j.registered_xid=pg_current_xact_id() THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI120_REGISTRATION_NOT_SETTLED'; END IF;
  IF NOT pi114_private.probe_allowed(c.owner_id,j.scope_id,CASE j.operation WHEN 'knowledge.propose' THEN 'propose' ELSE 'revise' END) THEN
    RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='PI120_FORBIDDEN'; END IF;
  IF j.state<>'PENDING' THEN RETURN QUERY SELECT 'EXISTING_TERMINAL'::text,j.state,j.terminal_digest,false; RETURN; END IF;
  IF current_epoch<=j.execution_epoch THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI120_NOT_FENCED'; END IF;
  -- Owner lock + committed original registration + strict live successor + complete history/mirror;
  -- every installed effect entry obeys the same Owner/fence gate or is inaccessible to API.
  j.state:='ABORTED_FENCED'; j.closed_epoch:=current_epoch; j.terminal_xid:=pg_current_xact_id();
  j.terminal_digest:=pi120_private.terminal_digest(j);
  UPDATE pi120_core.journal SET state=j.state,closed_epoch=j.closed_epoch,terminal_xid=j.terminal_xid,terminal_digest=j.terminal_digest
    WHERE owner_id=j.owner_id AND reservation_id=rid;
  UPDATE pi120_core.heads SET terminal_seq=j.attempt_seq,tail_digest=j.terminal_digest WHERE owner_id=j.owner_id;
  PERFORM pi120_private.assert_history(c.owner_id);
  RETURN QUERY SELECT 'CLOSED_IN_CALLER_TX'::text,j.state,j.terminal_digest,false;
END $$;
ALTER FUNCTION pi120_admin.close_intent(uuid) OWNER TO pi120_maintenance;
CREATE FUNCTION pi120_admin.read_terminal(rid uuid) RETURNS SETOF pi120_core.journal
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE c pi14_fixture.bindings; j pi120_core.journal;
BEGIN
  c:=pi14_fixture.current_context(); PERFORM pi120_private.lock_current(c.owner_id,c.actor_id);
  PERFORM pi120_private.assert_history(c.owner_id);
  SELECT * INTO j FROM pi120_core.journal x WHERE x.owner_id=c.owner_id AND x.actor_id=c.actor_id AND x.reservation_id=rid;
  IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI120_INTEGRITY_ERROR'; END IF;
  IF j.state='PENDING' THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI120_PENDING'; END IF;
  IF j.terminal_xid=pg_current_xact_id() THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI120_TERMINAL_NOT_SETTLED'; END IF;
  IF NOT pi114_private.probe_allowed(c.owner_id,j.scope_id,CASE j.operation WHEN 'knowledge.propose' THEN 'propose' ELSE 'revise' END) THEN
    RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='PI120_FORBIDDEN'; END IF;
  RETURN NEXT j;
END $$;
ALTER FUNCTION pi120_admin.read_terminal(uuid) OWNER TO pi120_maintenance;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA pi120_private,pi120_entry,pi120_admin FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pi120_private.lock_current(uuid,uuid),pi120_private.assert_history(uuid),pi120_private.terminal_digest(pi120_core.journal)
  TO pi120_executor,pi120_maintenance;
GRANT EXECUTE ON FUNCTION pi120_private.terminal_digest(pi120_core.journal) TO pi120_auditor;
GRANT USAGE ON SCHEMA pi120_entry TO pi14_api;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA pi120_entry TO pi14_api;
GRANT USAGE ON SCHEMA pi120_admin TO pi120_maintenance;
REVOKE EXECUTE ON FUNCTION pi114_entry.apply_probe(uuid,uuid,text,text,text,text,text,text,uuid,timestamptz) FROM pi14_api;
-- Baseline propose/revise were already revoked by ledger.sql in this same fresh target.
-- No API/maintenance membership, binder, issue INSERT, DELETE/TRUNCATE, control COMMIT or receipt reissue.
