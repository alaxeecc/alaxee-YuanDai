-- PI-1.14: NEW disposable synthetic cluster only. NOT a migration or Memory API write path.
-- A real transaction effect probe, not a knowledge mutation; no body, raw key or credentials stored.
CREATE ROLE pi114_executor NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE SCHEMA pi114_core AUTHORIZATION pi14_owner;
CREATE SCHEMA pi114_private AUTHORIZATION pi14_owner;
CREATE SCHEMA pi114_entry AUTHORIZATION pi14_owner;
CREATE TABLE pi114_core.key_policy (
  singleton boolean PRIMARY KEY CHECK (singleton),
  key_version text NOT NULL UNIQUE CHECK (key_version ~ '^[a-z0-9][a-z0-9._-]{0,31}$')
);
CREATE TABLE pi114_core.effects (
  owner_id uuid NOT NULL,
  actor_id uuid NOT NULL,
  operation text NOT NULL CHECK (operation IN ('knowledge.propose','knowledge.revise')),
  scope_id uuid NOT NULL,
  effect_id uuid NOT NULL,
  effect_version bigint NOT NULL CHECK (effect_version=1),
  PRIMARY KEY (owner_id,actor_id,effect_id),
  UNIQUE (owner_id,actor_id,operation,scope_id,effect_id,effect_version),
  FOREIGN KEY (owner_id,actor_id) REFERENCES pi14_core.actors(owner_id,actor_id),
  FOREIGN KEY (owner_id,scope_id) REFERENCES pi14_core.scopes(owner_id,scope_id)
);
CREATE TABLE pi114_core.used_keys (
  owner_id uuid NOT NULL,
  actor_id uuid NOT NULL,
  operation text NOT NULL CHECK (operation IN ('knowledge.propose','knowledge.revise')),
  fingerprint_contract text NOT NULL CHECK (fingerprint_contract='alaxee.idempotency-fingerprint:0.1'),
  api_version text NOT NULL CHECK (api_version='0.1'),
  key_version text NOT NULL REFERENCES pi114_core.key_policy(key_version),
  key_digest text NOT NULL CHECK (key_digest ~ '^[0-9a-f]{64}$'),
  request_digest text NOT NULL CHECK (request_digest ~ '^[0-9a-f]{64}$'),
  scope_id uuid NOT NULL,
  effect_id uuid NOT NULL,
  effect_version bigint NOT NULL CHECK (effect_version=1),
  receipt_deadline timestamptz NOT NULL CHECK (isfinite(receipt_deadline)),
  PRIMARY KEY (owner_id,actor_id,operation,key_digest),
  FOREIGN KEY (owner_id,actor_id,operation,scope_id,effect_id,effect_version)
    REFERENCES pi114_core.effects(owner_id,actor_id,operation,scope_id,effect_id,effect_version)
);
DO $$ DECLARE n text; BEGIN
  FOREACH n IN ARRAY ARRAY['key_policy','effects','used_keys'] LOOP
    EXECUTE format('ALTER TABLE pi114_core.%I OWNER TO pi14_owner',n);
    EXECUTE format('ALTER TABLE pi114_core.%I ENABLE ROW LEVEL SECURITY',n);
    EXECUTE format('ALTER TABLE pi114_core.%I FORCE ROW LEVEL SECURITY',n);
  END LOOP;
END $$;
CREATE FUNCTION pi114_private.key_policy_immutable() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='PI114_KEY_POLICY_IMMUTABLE'; END $$;
ALTER FUNCTION pi114_private.key_policy_immutable() OWNER TO pi14_owner;
CREATE TRIGGER key_policy_immutable BEFORE UPDATE OR DELETE ON pi114_core.key_policy
FOR EACH ROW EXECUTE FUNCTION pi114_private.key_policy_immutable();
-- A single explicit version only; unknown versions fail closed. This is NOT rotation continuity.
CREATE POLICY configured_key ON pi114_core.key_policy FOR SELECT TO pi114_executor USING (true);
GRANT USAGE ON SCHEMA pi114_core,pi114_private,pi14_core,pi14_private,pi14_fixture TO pi114_executor;
GRANT EXECUTE ON FUNCTION pi14_fixture.current_context() TO pi114_executor;
GRANT SELECT ON pi114_core.key_policy,pi114_core.effects,pi114_core.used_keys,pi14_core.principals,pi14_core.actors TO pi114_executor;
GRANT INSERT ON pi114_core.effects,pi114_core.used_keys TO pi114_executor;
-- Row-locking needs UPDATE privilege, but no UPDATE can pass the WITH CHECK false policies.
GRANT UPDATE (data_epoch) ON pi14_core.principals TO pi114_executor;
GRANT UPDATE (receipt_deadline) ON pi114_core.used_keys TO pi114_executor;
CREATE POLICY probe_owner_read ON pi14_core.principals FOR SELECT TO pi114_executor
USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY probe_actor_read ON pi14_core.actors FOR SELECT TO pi114_executor
USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY probe_owner_lock ON pi14_core.principals FOR UPDATE TO pi114_executor
USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (false);
CREATE POLICY own_used_key_read ON pi114_core.used_keys FOR SELECT TO pi114_executor
USING ((owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id));
CREATE POLICY own_used_key_insert ON pi114_core.used_keys FOR INSERT TO pi114_executor
WITH CHECK ((owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id));
CREATE POLICY own_used_key_lock ON pi114_core.used_keys FOR UPDATE TO pi114_executor
USING ((owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id)) WITH CHECK (false);
CREATE POLICY own_effect_read ON pi114_core.effects FOR SELECT TO pi114_executor
USING ((owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id));
CREATE POLICY own_effect_insert ON pi114_core.effects FOR INSERT TO pi114_executor
WITH CHECK ((owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id));

-- Preserve the old scope/registration/policy predicate, plus an additional clock-based
-- Grant gate after lock waits. statement_timestamp alone can predate an expiry/new deny.
-- The old predicate may conservatively reject a newly eligible Grant; never broaden it.
CREATE FUNCTION pi114_private.probe_allowed(o uuid,sid uuid,act text) RETURNS boolean
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE c pi14_fixture.bindings; t timestamptz:=clock_timestamp();
BEGIN
  c:=pi14_fixture.current_context();
  RETURN pi14_private.allowed(o,sid,act,'engineering','fact','standard') AND EXISTS (
    SELECT 1 FROM pi14_core.grants g
    JOIN pi14_core.scopes gs ON (gs.owner_id,gs.scope_id)=(g.owner_id,g.scope_id)
    JOIN pi14_core.scopes rs ON rs.owner_id=o AND rs.scope_id=sid
    WHERE g.owner_id=o AND g.actor_id=c.actor_id AND g.effect='allow' AND g.state='active'
      AND act=ANY(g.actions) AND 'engineering'=ANY(g.domains) AND 'fact'=ANY(g.kinds) AND 'standard'=ANY(g.sensitivities)
      AND g.purpose=c.purpose AND g.destination_id=c.destination_id
      AND pi14_private.scope_matches(gs,c) AND pi14_private.scope_covers(gs,rs)
      AND g.valid_from<=t AND (g.valid_until IS NULL OR t<g.valid_until)
  ) AND NOT EXISTS (
    SELECT 1 FROM pi14_core.grants g JOIN pi14_core.scopes gs ON (gs.owner_id,gs.scope_id)=(g.owner_id,g.scope_id)
    WHERE g.owner_id=o AND g.actor_id=c.actor_id AND g.effect='deny' AND g.state='active'
      AND act=ANY(g.actions) AND 'engineering'=ANY(g.domains) AND 'fact'=ANY(g.kinds) AND 'standard'=ANY(g.sensitivities)
      AND g.purpose=c.purpose AND g.destination_id=c.destination_id AND pi14_private.scope_matches(gs,c)
      AND g.valid_from<=t AND (g.valid_until IS NULL OR t<g.valid_until)
  );
END $$;
ALTER FUNCTION pi114_private.probe_allowed(uuid,uuid,text) OWNER TO pi14_policy;

CREATE FUNCTION pi114_entry.apply_probe(p_owner uuid,p_actor uuid,p_operation text,p_contract text,p_api text,
  p_key_version text,p_key_digest text,p_request_digest text,p_scope uuid,p_deadline timestamptz)
RETURNS TABLE(disposition text,effect_id uuid,effect_version bigint)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE c pi14_fixture.bindings; prior pi114_core.used_keys; new_effect uuid; act text;
BEGIN
  IF current_setting('transaction_isolation')<>'read committed' OR current_setting('transaction_read_only')='on' THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI114_UNAVAILABLE';
  END IF;
  IF p_owner IS NULL OR p_actor IS NULL OR p_scope IS NULL OR p_operation IS NULL
    OR p_operation NOT IN ('knowledge.propose','knowledge.revise')
    OR p_contract IS DISTINCT FROM 'alaxee.idempotency-fingerprint:0.1' OR p_api IS DISTINCT FROM '0.1'
    OR NOT coalesce(p_key_version ~ '^[a-z0-9][a-z0-9._-]{0,31}$',false)
    OR NOT coalesce(p_key_digest ~ '^[0-9a-f]{64}$',false) OR NOT coalesce(p_request_digest ~ '^[0-9a-f]{64}$',false)
    OR p_deadline IS NULL OR NOT isfinite(p_deadline) THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='PI114_INVALID_FINGERPRINT';
  END IF;
  c:=pi14_fixture.current_context();
  IF c.owner_id IS NULL OR c.owner_id IS DISTINCT FROM p_owner OR c.actor_id IS DISTINCT FROM p_actor THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI114_UNAVAILABLE';
  END IF;
  -- Fixed Owner -> used-key order. All cooperating policy writers must take the same Owner lock.
  PERFORM 1 FROM pi14_core.principals p WHERE p.owner_id=p_owner FOR UPDATE;
  IF NOT EXISTS (SELECT 1 FROM pi14_core.principals p JOIN pi14_core.actors a ON a.owner_id=p.owner_id
    WHERE p.owner_id=p_owner AND p.state='active' AND a.actor_id=p_actor AND a.state='active' AND a.credential_epoch=c.credential_epoch) THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI114_UNAVAILABLE';
  END IF;
  act:=CASE p_operation WHEN 'knowledge.propose' THEN 'propose' ELSE 'revise' END;
  IF NOT pi114_private.probe_allowed(p_owner,p_scope,act) THEN
    RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='PI114_FORBIDDEN';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pi114_core.key_policy k WHERE k.key_version=p_key_version) THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI114_UNAVAILABLE';
  END IF;
  SELECT * INTO prior FROM pi114_core.used_keys k
    WHERE (k.owner_id,k.actor_id,k.operation,k.key_digest)=(p_owner,p_actor,p_operation,p_key_digest) FOR UPDATE;
  IF FOUND THEN
    -- Original scope is protected even if a caller supplies a different currently allowed scope.
    IF prior.scope_id IS DISTINCT FROM p_scope OR NOT pi114_private.probe_allowed(p_owner,prior.scope_id,act) THEN
      RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='PI114_FORBIDDEN';
    END IF;
    IF prior.fingerprint_contract IS DISTINCT FROM p_contract OR prior.api_version IS DISTINCT FROM p_api
      OR prior.key_version IS DISTINCT FROM p_key_version THEN
      RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI114_INTEGRITY_ERROR';
    END IF;
    IF prior.request_digest<>p_request_digest THEN
      RETURN QUERY SELECT 'IDEMPOTENCY_CONFLICT'::text,NULL::uuid,NULL::bigint; RETURN;
    END IF;
    IF prior.receipt_deadline<=clock_timestamp() THEN
      RETURN QUERY SELECT 'IDEMPOTENCY_EXPIRED'::text,NULL::uuid,NULL::bigint; RETURN;
    END IF;
    RETURN QUERY SELECT 'SAME_LOCAL'::text,prior.effect_id,prior.effect_version; RETURN;
  END IF;
  IF p_deadline<=clock_timestamp() THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='PI114_INVALID_FINGERPRINT';
  END IF;
  -- A synthetic durable effect and its used-key marker are in ONE caller-owned transaction.
  -- No function can claim its caller has COMMITted, or independent governance has confirmed it.
  new_effect:=gen_random_uuid();
  INSERT INTO pi114_core.effects VALUES (p_owner,p_actor,p_operation,p_scope,new_effect,1);
  INSERT INTO pi114_core.used_keys VALUES (p_owner,p_actor,p_operation,p_contract,p_api,p_key_version,
    p_key_digest,p_request_digest,p_scope,new_effect,1,p_deadline);
  RETURN QUERY SELECT 'NEW_LOCAL'::text,new_effect,1::bigint;
END $$;
ALTER FUNCTION pi114_entry.apply_probe(uuid,uuid,text,text,text,text,text,text,uuid,timestamptz) OWNER TO pi114_executor;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA pi114_entry,pi114_private FROM PUBLIC;
-- Only the nonlogin executor receives this private policy function, never the API login.
GRANT EXECUTE ON FUNCTION pi114_private.probe_allowed(uuid,uuid,text) TO pi114_executor;
GRANT USAGE ON SCHEMA pi114_entry TO pi14_api;
GRANT EXECUTE ON FUNCTION pi114_entry.apply_probe(uuid,uuid,text,text,text,text,text,text,uuid,timestamptz) TO pi14_api;
-- Disable legacy lab-only content writes in THIS new disposable overlay, not in old source/experiments.
REVOKE EXECUTE ON FUNCTION pi14_entry.propose(text,text,text,jsonb,uuid) FROM pi14_api;
REVOKE EXECUTE ON FUNCTION pi14_entry.revise(uuid,bigint,text,text,text,jsonb,uuid) FROM pi14_api;
-- No DELETE/UPDATE/DDL/role membership or raw receipt-table access to the API login.
-- No Auth/session binding, real content, wire dispatch, independent control head or production retention default.
