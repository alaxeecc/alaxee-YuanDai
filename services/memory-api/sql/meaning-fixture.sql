-- TEST-ONLY "find by meaning" overlay (local surface 'meaning-local.1', OUTSIDE Memory API 0.1) for a FRESH synthetic
-- PostgreSQL, applied AFTER read-, write-, recall-, tension- and moment-fixture.sql (it extends the same Grant actions).
-- Product direction (Companion §4.6, user choice "run an open-source model on my own device"): "外卖" should also find
-- "点的那家饭". A local embedding model (services/meaning-embedder) turns each memory's words into 512 numbers on the
-- user's own device; this overlay only keeps those numbers and compares them. It never sees a query's words (only the
-- query's numbers), never returns stored numbers, and never decides what is relevant: it returns scores, the caller judges.
-- Trust floors:
--   * only memories the caller can recall right now (never an unconfirmed guess, a rejected or another person's), and only
--     with an explicit 'meaning' Grant (nobody has it by default);
--   * numbers belong to ONE revision: a memory that changed is not found through its old meaning until re-indexed;
--   * numbers of different models are never compared (each model is registered with its own size);
--   * "forget" (tombstone or deletion) erases the numbers too: they are derived from what was said.
-- NOT a migration: never paste into Supabase/production. Synthetic data only. Brute-force comparison, sized for one
-- person's memories; a hosted version would use an index (e.g. pgvector), which is not part of this local check.
DO $$ BEGIN
  IF session_user <> 'pi14_admin' OR current_setting('server_version_num') <> '170011'
    OR current_setting('listen_addresses') <> ''
    OR current_setting('pi1.memory_rpc_fixture', true) IS DISTINCT FROM 'fresh-synthetic-only'
    OR to_regprocedure('pi1_memory_rpc_private_v1.recallable(uuid,uuid)') IS NULL
    OR to_regprocedure('pi1_memory_rpc_v1.moment_dispatch(text,jsonb,jsonb)') IS NULL THEN
    RAISE EXCEPTION 'MEMORY_RPC_MEANING_REQUIRES_FRESH_MOMENT_OVERLAY';
  END IF;
END $$;
ALTER TABLE pi14_core.grants DROP CONSTRAINT grants_actions_check,
  ADD CONSTRAINT grants_actions_check CHECK (cardinality(actions)>0
    AND actions <@ ARRAY['read','search','propose','revise','review','recall','ask','moment','meaning']::text[]);

-- Which local models exist, and how many numbers each produces. Operator-registered; nothing else may compare.
CREATE TABLE pi1_memory_rpc_control_v1.meaning_models (
  model_id text PRIMARY KEY CHECK (model_id ~ '^[A-Za-z0-9._@:-]{1,100}$'),
  dims integer NOT NULL CHECK (dims BETWEEN 1 AND 1536)
);
INSERT INTO pi1_memory_rpc_control_v1.meaning_models VALUES ('bge-small-zh-v1.5-int8@15b717c3',512);

CREATE TABLE pi1_memory_rpc_control_v1.meaning_vectors (
  owner_id uuid NOT NULL, record_id uuid NOT NULL,
  model_id text NOT NULL REFERENCES pi1_memory_rpc_control_v1.meaning_models,
  version integer NOT NULL CHECK (version>=1), -- The revision these numbers were computed from.
  vector real[] NOT NULL CHECK (array_ndims(vector)=1 AND cardinality(vector) BETWEEN 1 AND 1536),
  indexed_by_client uuid NOT NULL, indexed_at timestamptz(3) NOT NULL,
  PRIMARY KEY (owner_id,record_id,model_id),
  FOREIGN KEY (owner_id,record_id) REFERENCES pi14_core.items(owner_id,record_id) ON DELETE CASCADE,
  FOREIGN KEY (owner_id,indexed_by_client) REFERENCES pi1_memory_rpc_control_v1.clients(owner_id,client_id)
);

CREATE ROLE pi1_memory_rpc_meaning_v1 NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
GRANT USAGE ON SCHEMA pi14_core,pi14_private,pi14_fixture,pi16_core,pi1_memory_rpc_private_v1,pi1_memory_rpc_control_v1 TO pi1_memory_rpc_meaning_v1;
GRANT EXECUTE ON FUNCTION pi14_fixture.current_context(),pi14_private.allowed(uuid,uuid,text,text,text,text),
  pi1_memory_rpc_private_v1.client_valid(),pi1_memory_rpc_private_v1.bound_client_id(),
  pi1_memory_rpc_private_v1.recallable(uuid,uuid) TO pi1_memory_rpc_meaning_v1;
GRANT SELECT, UPDATE (data_epoch) ON pi14_core.principals TO pi1_memory_rpc_meaning_v1; -- SHARE row lock only.
CREATE POLICY rpc_meaning_owner ON pi14_core.principals FOR SELECT TO pi1_memory_rpc_meaning_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_meaning_owner_lock ON pi14_core.principals FOR UPDATE TO pi1_memory_rpc_meaning_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (false);
GRANT SELECT ON pi14_core.items,pi14_core.revisions,pi16_core.revision_metadata TO pi1_memory_rpc_meaning_v1;
CREATE POLICY rpc_meaning_items ON pi14_core.items FOR SELECT TO pi1_memory_rpc_meaning_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_meaning_revisions ON pi14_core.revisions FOR SELECT TO pi1_memory_rpc_meaning_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_meaning_metadata ON pi16_core.revision_metadata FOR SELECT TO pi1_memory_rpc_meaning_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
GRANT SELECT ON pi1_memory_rpc_control_v1.meaning_models TO pi1_memory_rpc_meaning_v1;
-- The ONLY table this role may change: derived numbers (replaced on re-index, erased on forget). No memory is writable.
GRANT SELECT, INSERT, UPDATE (version,vector,indexed_by_client,indexed_at), DELETE ON pi1_memory_rpc_control_v1.meaning_vectors
  TO pi1_memory_rpc_meaning_v1;

-- "Is this still a basis?" (meaning-local.1). Every memory handed out carries the answer, so that whoever uses it knows
-- when the user has negated it (it stays findable: negated is not hidden, only no longer a basis). Without the correction
-- overlay nothing can be negated, and a rejected AI guess is never recallable, so every memory found stands as a basis;
-- correction-fixture.sql replaces this with the real answer.
CREATE FUNCTION pi1_memory_rpc_private_v1.standing(o uuid,rid uuid) RETURNS text
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$ SELECT 'basis'::text $$;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.standing(uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.standing(uuid,uuid) TO pi1_memory_rpc_meaning_v1;

-- Finding by meaning is permitted by an explicit 'meaning' Grant on the memory's scope (nobody has it by default).
CREATE FUNCTION pi1_memory_rpc_private_v1.may_mean(o uuid,rid uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT coalesce((SELECT pi14_private.allowed(o,i.scope_id,'meaning',i.domain,i.kind,i.sensitivity)
    FROM pi14_core.items i WHERE i.owner_id=o AND i.record_id=rid),false)
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.may_mean(uuid,uuid) OWNER TO pi1_memory_rpc_meaning_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.may_mean(uuid,uuid) FROM PUBLIC;

-- The numbers travel as ONE fixed-format text ("0.016801,-0.059112,..."): the shared strict JSON decoder caps arrays
-- at 128 entries, and a text of 6-decimal numbers is exact and easy to bound. A unit-length list of the model's
-- size, or NULL. Checked in exact numeric before any float conversion.
CREATE FUNCTION pi1_memory_rpc_private_v1.meaning_vector(v jsonb,model text) RETURNS real[]
LANGUAGE plpgsql STABLE SET search_path=pg_catalog AS $$
DECLARE d integer; parts text[]; norm numeric;
BEGIN
  SELECT m.dims INTO d FROM pi1_memory_rpc_control_v1.meaning_models m WHERE m.model_id=model;
  IF d IS NULL OR jsonb_typeof(v) IS DISTINCT FROM 'string' OR length(v#>>'{}') NOT BETWEEN d*9-1 AND d*10-1
    OR (v#>>'{}') !~ '^-?[01][.][0-9]{6}(,-?[01][.][0-9]{6})*$' THEN RETURN NULL; END IF;
  parts:=string_to_array(v#>>'{}',',');
  IF cardinality(parts)<>d OR EXISTS (SELECT 1 FROM unnest(parts) x WHERE abs(x::numeric)>1) THEN RETURN NULL; END IF;
  SELECT sum(x::numeric^2) INTO norm FROM unnest(parts) x;
  IF norm NOT BETWEEN 0.98 AND 1.02 THEN RETURN NULL; END IF; -- (squared length; a unit vector within rounding)
  RETURN parts::real[];
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.meaning_vector(jsonb,text) OWNER TO pi1_memory_rpc_meaning_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.meaning_vector(jsonb,text) FROM PUBLIC;

-- Defense-in-depth on the trusted gateway's JSONB; the context is checked by the UNCHANGED read validator.
CREATE FUNCTION pi1_memory_rpc_private_v1.valid_meaning_request(r jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog AS $$
DECLARE b jsonb:=r->'body';
BEGIN
  IF pi1_memory_rpc_private_v1.keys(r,ARRAY['version','request_id','operation','context','body']) IS NOT TRUE
    OR jsonb_typeof(r->'version') IS DISTINCT FROM 'string' OR r->>'version'<>'meaning-local.1'
    OR NOT pi1_memory_rpc_private_v1.uuid_value(r->'request_id')
    OR jsonb_typeof(r->'operation') IS DISTINCT FROM 'string'
    OR pi1_memory_rpc_private_v1.valid_request(jsonb_build_object('api_version','0.1','request_id',r->'request_id',
      'operation','knowledge.get','context',r->'context','body',jsonb_build_object('record_id',r->'request_id'))) IS NOT TRUE THEN
    RETURN false;
  END IF;
  IF jsonb_typeof(b->'model_id') IS DISTINCT FROM 'string' OR b->>'model_id' !~ '^[A-Za-z0-9._@:-]{1,100}$'
    OR jsonb_typeof(b->'vector') IS DISTINCT FROM 'string' OR length(b->>'vector') NOT BETWEEN 8 AND 15359 THEN RETURN false; END IF;
  CASE r->>'operation'
    WHEN 'meaning.index' THEN
      RETURN pi1_memory_rpc_private_v1.keys(b,ARRAY['record_id','version','model_id','vector'])
        AND pi1_memory_rpc_private_v1.uuid_value(b->'record_id')
        AND jsonb_typeof(b->'version')='number' AND (b->>'version') ~ '^[1-9][0-9]{0,8}$';
    WHEN 'meaning.search' THEN
      RETURN pi1_memory_rpc_private_v1.keys(b,ARRAY['model_id','vector','limit'])
        AND jsonb_typeof(b->'limit')='number' AND (b->>'limit') ~ '^([1-9]|1[0-9]|20)$';
    ELSE RETURN false;
  END CASE;
END $$;

CREATE FUNCTION pi1_memory_rpc_private_v1.apply_meaning(p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE ctx pi14_fixture.bindings; o uuid; b jsonb:=p_request->'body'; op text:=p_request->>'operation';
  q real[]; rid uuid; cur integer; cid uuid; now3 timestamptz(3); out jsonb; created boolean;
BEGIN
  ctx:=pi14_fixture.current_context();
  IF ctx.owner_id IS NULL THEN RAISE EXCEPTION 'MEMORY_RPC_UNAUTHENTICATED'; END IF;
  o:=ctx.owner_id;
  -- SHARE lock through COMMIT: Grant/epoch changes and this Owner's memory writes and reviews wait for us.
  PERFORM 1 FROM pi14_core.principals p WHERE p.owner_id=o FOR SHARE;
  IF NOT FOUND THEN RAISE EXCEPTION 'MEMORY_RPC_UNAVAILABLE'; END IF;
  IF NOT pi1_memory_rpc_private_v1.client_valid() THEN RAISE EXCEPTION 'MEMORY_RPC_UNAUTHENTICATED'; END IF;
  cid:=pi1_memory_rpc_private_v1.bound_client_id();
  IF cid IS NULL THEN RAISE EXCEPTION 'MEMORY_RPC_UNAUTHENTICATED'; END IF;
  now3:=clock_timestamp()::timestamptz(3);
  -- Unknown model, wrong size, not unit length: refused (numbers of different models are never compared).
  q:=pi1_memory_rpc_private_v1.meaning_vector(b->'vector',b->>'model_id');
  IF q IS NULL THEN RAISE EXCEPTION 'MEMORY_RPC_INVALID_REQUEST'; END IF;

  IF op='meaning.search' THEN
    -- Only what the caller can recall now, with permission, through numbers of its CURRENT revision and the same model.
    -- The caller gets ids, versions and scores, never the stored numbers; how close is close enough is its judgement.
    SELECT coalesce(jsonb_agg(jsonb_build_object('record_id',s.record_id,'version',s.version,'score',s.score,
        'standing',pi1_memory_rpc_private_v1.standing(o,s.record_id))
        ORDER BY s.score DESC, s.record_id),'[]'::jsonb) INTO out
      FROM (SELECT v.record_id,v.version,
          round((SELECT sum(x::float8*y::float8) FROM unnest(v.vector,q) AS t(x,y))::numeric,6)::float8 AS score
        FROM pi1_memory_rpc_control_v1.meaning_vectors v JOIN pi14_core.items i ON (i.owner_id,i.record_id)=(v.owner_id,v.record_id)
        WHERE v.owner_id=o AND v.model_id=b->>'model_id' AND v.version=i.current_version
          AND (pi1_memory_rpc_private_v1.recallable(o,v.record_id)).basis IS NOT NULL
          AND pi1_memory_rpc_private_v1.may_mean(o,v.record_id)
        ORDER BY score DESC, v.record_id LIMIT (b->>'limit')::integer) s;
    RETURN jsonb_build_object('matches',out);
  END IF;

  -- meaning.index: the numbers of one memory's current revision, computed on the user's device.
  rid:=(b->>'record_id')::uuid;
  IF (pi1_memory_rpc_private_v1.recallable(o,rid)).basis IS NULL THEN RAISE EXCEPTION 'MEMORY_RPC_NOT_FOUND'; END IF;
  IF NOT pi1_memory_rpc_private_v1.may_mean(o,rid) THEN RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN'; END IF;
  SELECT i.current_version INTO cur FROM pi14_core.items i WHERE (i.owner_id,i.record_id)=(o,rid);
  IF cur IS DISTINCT FROM (b->>'version')::integer THEN RAISE EXCEPTION 'MEMORY_RPC_VERSION_CONFLICT'; END IF; -- Stale text.
  -- Derived data: re-indexing the same revision replaces the numbers (recomputable; nothing the user said changes).
  INSERT INTO pi1_memory_rpc_control_v1.meaning_vectors AS v VALUES (o,rid,b->>'model_id',cur,q,cid,now3)
    ON CONFLICT (owner_id,record_id,model_id) DO UPDATE
      SET version=excluded.version,vector=excluded.vector,indexed_by_client=excluded.indexed_by_client,indexed_at=excluded.indexed_at
      WHERE v.version<=excluded.version
    RETURNING (xmax=0) INTO created;
  IF created IS NULL THEN RAISE EXCEPTION 'MEMORY_RPC_VERSION_CONFLICT'; END IF;
  RETURN jsonb_build_object('indexed',jsonb_build_object('record_id',rid,'version',cur,'model_id',b->>'model_id',
    'indexed_at',to_char(now3 AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"')),'created',created);
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.apply_meaning(jsonb) OWNER TO pi1_memory_rpc_meaning_v1;

-- "Forget" must truly forget: a tombstoned memory takes its numbers with it (deletion cascades through the foreign key).
CREATE FUNCTION pi1_memory_rpc_private_v1.forget_meaning() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN
  DELETE FROM pi1_memory_rpc_control_v1.meaning_vectors v WHERE (v.owner_id,v.record_id)=(NEW.owner_id,NEW.record_id);
  RETURN NULL;
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.forget_meaning() OWNER TO pi1_memory_rpc_meaning_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.forget_meaning() FROM PUBLIC;
CREATE TRIGGER rpc_forget_meaning AFTER UPDATE OF lifecycle_state ON pi14_core.items
  FOR EACH ROW WHEN (NEW.lifecycle_state='tombstoned' AND OLD.lifecycle_state IS DISTINCT FROM 'tombstoned')
  EXECUTE FUNCTION pi1_memory_rpc_private_v1.forget_meaning();

CREATE FUNCTION pi1_memory_rpc_private_v1.run_meaning(p_profile text,p_identity jsonb,p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE expires numeric; out jsonb; result jsonb; deleted integer; error_message text; public_code text;
BEGIN
  IF session_user<>'authenticator' OR current_setting('role',true) IS DISTINCT FROM 'pi1_memory_rpc_gateway_v1'
    OR current_setting('request.method',true) IS DISTINCT FROM 'POST'
    OR current_setting('transaction_isolation')<>'read committed' THEN RAISE EXCEPTION 'MEMORY_RPC_CALLER_REQUIRED'; END IF;
  IF p_profile IS DISTINCT FROM 'supabase-https-rpc-meaning.local-0-candidate'
    OR octet_length(p_request::text)>65536 OR pi1_memory_rpc_private_v1.valid_meaning_request(p_request) IS NOT TRUE THEN
    RETURN jsonb_build_object('version','meaning-local.1','request_id',NULL,'operation',NULL,'status','error',
      'error',jsonb_build_object('code','INVALID_REQUEST','retryable',false));
  END IF;
  BEGIN -- Subtransaction: any known failure undoes bindings and index changes together.
    expires:=pi1_memory_rpc_private_v1.bind_caller(p_identity,p_request->'context');
    out:=pi1_memory_rpc_private_v1.apply_meaning(p_request);
    result:=jsonb_build_object('version','meaning-local.1','request_id',p_request->'request_id','operation',p_request->>'operation',
      'status','ok','data',out);
    IF NOT pi1_memory_rpc_private_v1.client_valid() OR expires<=extract(epoch FROM clock_timestamp()) THEN RAISE EXCEPTION 'MEMORY_RPC_UNAUTHENTICATED'; END IF;
    DELETE FROM pi1_memory_rpc_control_v1.bound_clients WHERE backend_pid=pg_backend_pid() AND transaction_id=pg_current_xact_id() AND session_login=session_user;
    GET DIAGNOSTICS deleted=ROW_COUNT;
    IF deleted<>1 THEN RAISE EXCEPTION 'MEMORY_RPC_INTEGRITY_ERROR'; END IF;
    DELETE FROM pi15_control.bound_sessions WHERE backend_pid=pg_backend_pid() AND transaction_id=pg_current_xact_id() AND session_login=session_user;
    GET DIAGNOSTICS deleted=ROW_COUNT;
    IF deleted<>1 THEN RAISE EXCEPTION 'MEMORY_RPC_INTEGRITY_ERROR'; END IF;
    DELETE FROM pi14_fixture.bindings WHERE backend_pid=pg_backend_pid() AND transaction_id=pg_current_xact_id() AND session_login=session_user;
    GET DIAGNOSTICS deleted=ROW_COUNT;
    IF deleted<>1 THEN RAISE EXCEPTION 'MEMORY_RPC_INTEGRITY_ERROR'; END IF;
    RETURN result; -- Still BEFORE COMMIT: success is only known to the caller after an observed COMMIT.
  EXCEPTION WHEN OTHERS THEN
    GET STACKED DIAGNOSTICS error_message=MESSAGE_TEXT;
    public_code:=CASE
      WHEN error_message IN ('MEMORY_RPC_UNAUTHENTICATED','PI15_UNAUTHENTICATED') THEN 'UNAUTHENTICATED'
      WHEN error_message IN ('MEMORY_RPC_FORBIDDEN','PI15_FORBIDDEN') THEN 'FORBIDDEN'
      WHEN error_message='MEMORY_RPC_NOT_FOUND' THEN 'NOT_FOUND'
      WHEN error_message='MEMORY_RPC_INVALID_REQUEST' THEN 'INVALID_REQUEST'
      WHEN error_message='MEMORY_RPC_VERSION_CONFLICT' THEN 'VERSION_CONFLICT'
      WHEN error_message='MEMORY_RPC_INTEGRITY_ERROR' THEN 'INTEGRITY_ERROR'
      ELSE 'UNAVAILABLE' END;
    RETURN jsonb_build_object('version','meaning-local.1','request_id',p_request->'request_id','operation',p_request->>'operation',
      'status','error','error',jsonb_build_object('code',public_code,'retryable',public_code='UNAVAILABLE'));
  END;
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.run_meaning(text,jsonb,jsonb) OWNER TO pi1_memory_rpc_executor_v1;
CREATE FUNCTION pi1_memory_rpc_v1.meaning_dispatch(p_profile text,p_identity jsonb,p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
  IF session_user<>'authenticator' OR current_user<>'pi1_memory_rpc_gateway_v1' THEN RAISE EXCEPTION 'MEMORY_RPC_CALLER_REQUIRED'; END IF;
  PERFORM set_config('response.headers','[{"Cache-Control":"no-store"}]',true);
  RETURN pi1_memory_rpc_private_v1.run_meaning(p_profile,p_identity,p_request);
END $$;
ALTER FUNCTION pi1_memory_rpc_v1.meaning_dispatch(text,jsonb,jsonb) OWNER TO pi14_owner;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.apply_meaning(jsonb),pi1_memory_rpc_private_v1.run_meaning(text,jsonb,jsonb),
  pi1_memory_rpc_private_v1.valid_meaning_request(jsonb),pi1_memory_rpc_v1.meaning_dispatch(text,jsonb,jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.valid_meaning_request(jsonb),
  pi1_memory_rpc_private_v1.apply_meaning(jsonb) TO pi1_memory_rpc_executor_v1;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.may_mean(uuid,uuid),
  pi1_memory_rpc_private_v1.meaning_vector(jsonb,text) TO pi1_memory_rpc_meaning_v1;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_v1.meaning_dispatch(text,jsonb,jsonb),
  pi1_memory_rpc_private_v1.run_meaning(text,jsonb,jsonb) TO pi1_memory_rpc_gateway_v1;
