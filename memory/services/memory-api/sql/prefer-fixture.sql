-- TEST-ONLY "what you told me you like, kept quietly" overlay (local surface 'prefer-local.1', OUTSIDE Memory API 0.1)
-- for a FRESH synthetic PostgreSQL, applied AFTER read-, write-, recall-, tension-, moment-, meaning-, timely-,
-- correction- and tone-fixture.sql.
-- Product direction (user, 2026-11-17, Companion §4.6 items 3 and 5): you say "我喝咖啡不加糖" once; from then on it
-- simply does it: it does not ask again and does not keep saying "我记得你不加糖哦". What to do with a preference, and
-- when, is the model's judgement; this overlay only gives it ONE trusted list of what you told it you like or dislike,
-- newest first, each said plainly whether it is settled (act on it, no need to ask) or why not. A READ: nothing is
-- stored, changed or hidden here, and there is no "confirm" or "remind" anywhere. Lines kept (trust, not judgement):
--   * only what YOU said (user_stated, kind 'preference') is listed; an AI guess about your taste is never here, so it
--     can never be acted on quietly as if you had said it;
--   * negated ("其实我现在加糖了" as a correction) is not settled: no longer a basis, still listed and told as such;
--   * said as a joke ("我最爱加班了"), or sensed as maybe a joke, is not settled: never acted on as real taste;
--   * only while it holds: "下周开始不喝咖啡" is listed from next week, and something you said only for a while stops
--     being listed when that while ends (the memory itself stays);
--   * changing your mind is new experience: a revised preference moves to the top, starting plain (tone binds a version).
-- prefer-local.1 (user, 2026-11-17, `preference_conflict`: "喜好变了，自然地问一句"): you once said "我爱吃辣" and lately keep
-- saying "太辣了". It never decides you were wrong; it asks gently ("最近口味变清淡了？", the tension overlay), and your
-- answer is a new memory. Lines kept here (trust, not judgement):
--   * while such a question about a preference is still waiting for you, that preference is not settled ('asking'): it
--     is not quietly acted on as if nothing had changed; the open question is told with it (no 'ask' Grant needed:
--     hiding it would make the old taste look settled; the question's wording is not told here);
--   * your latest answer about it is told with it ('answered'), so the explanation is never cut off from what it explains;
--   * asking or answering never marks the old preference negated, wrong or hidden: it stays a basis and is still listed.
-- NOT a migration: never paste into Supabase/production. Synthetic data only.
DO $$ BEGIN
  IF session_user <> 'pi14_admin' OR current_setting('server_version_num') <> '170011'
    OR current_setting('listen_addresses') <> ''
    OR current_setting('pi1.memory_rpc_fixture', true) IS DISTINCT FROM 'fresh-synthetic-only'
    OR to_regprocedure('pi1_memory_rpc_private_v1.recallable(uuid,uuid)') IS NULL
    OR to_regprocedure('pi1_memory_rpc_private_v1.standing(uuid,uuid)') IS NULL
    OR to_regprocedure('pi1_memory_rpc_v1.tone_dispatch(text,jsonb,jsonb)') IS NULL
    OR to_regprocedure('pi1_memory_rpc_v1.tension_dispatch(text,jsonb,jsonb)') IS NULL THEN
    RAISE EXCEPTION 'MEMORY_RPC_PREFER_REQUIRES_FRESH_TONE_OVERLAY';
  END IF;
END $$;
ALTER TABLE pi14_core.grants DROP CONSTRAINT grants_actions_check,
  ADD CONSTRAINT grants_actions_check CHECK (cardinality(actions)>0
    AND actions <@ ARRAY['read','search','propose','revise','review','recall','ask','moment','meaning','timely','correct','tone',
      'banter','prefer']::text[]);

-- A reading role: it may change NOTHING (no INSERT, UPDATE or DELETE anywhere; it owns no table).
CREATE ROLE pi1_memory_rpc_preferer_v1 NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
GRANT USAGE ON SCHEMA pi14_core,pi14_private,pi14_fixture,pi16_core,pi1_memory_rpc_private_v1,pi1_memory_rpc_control_v1 TO pi1_memory_rpc_preferer_v1;
GRANT EXECUTE ON FUNCTION pi14_fixture.current_context(),pi14_private.allowed(uuid,uuid,text,text,text,text),
  pi1_memory_rpc_private_v1.client_valid(),pi1_memory_rpc_private_v1.bound_client_id(),
  pi1_memory_rpc_private_v1.recallable(uuid,uuid),pi1_memory_rpc_private_v1.standing(uuid,uuid),
  pi1_memory_rpc_private_v1.tone_now(uuid,uuid) TO pi1_memory_rpc_preferer_v1;
GRANT SELECT, UPDATE (data_epoch) ON pi14_core.principals TO pi1_memory_rpc_preferer_v1; -- SHARE row lock only.
CREATE POLICY rpc_preferer_owner ON pi14_core.principals FOR SELECT TO pi1_memory_rpc_preferer_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_preferer_owner_lock ON pi14_core.principals FOR UPDATE TO pi1_memory_rpc_preferer_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (false);
GRANT SELECT ON pi14_core.items,pi14_core.revisions,pi16_core.revision_metadata TO pi1_memory_rpc_preferer_v1;
CREATE POLICY rpc_preferer_items ON pi14_core.items FOR SELECT TO pi1_memory_rpc_preferer_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_preferer_revisions ON pi14_core.revisions FOR SELECT TO pi1_memory_rpc_preferer_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_preferer_metadata ON pi16_core.revision_metadata FOR SELECT TO pi1_memory_rpc_preferer_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);

-- Listing is permitted by an explicit 'prefer' Grant (nobody has it by default), per memory scope/domain/kind.
CREATE FUNCTION pi1_memory_rpc_private_v1.may_prefer(o uuid,rid uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT coalesce((SELECT pi14_private.allowed(o,i.scope_id,'prefer',i.domain,i.kind,i.sensitivity)
    FROM pi14_core.items i WHERE i.owner_id=o AND i.record_id=rid),false)
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.may_prefer(uuid,uuid) OWNER TO pi1_memory_rpc_preferer_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.may_prefer(uuid,uuid) FROM PUBLIC;

-- prefer-local.1: the newest question still waiting for your answer about this memory, counted exactly while
-- tension.list would show it (every memory it mentions still recallable), or NULL. Read with the asker's own rights;
-- the wording of the question is not handed out here.
CREATE FUNCTION pi1_memory_rpc_private_v1.prefer_asking(o uuid,rid uuid) RETURNS jsonb
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog AS $$
  SELECT jsonb_build_object('tension_id',t.tension_id,
      'other_record_id',CASE WHEN t.record_lo=rid THEN t.record_hi ELSE t.record_lo END,
      'raised_at',to_char(t.raised_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'))
    FROM pi1_memory_rpc_control_v1.tensions t
    WHERE t.owner_id=o AND rid IN (t.record_lo,t.record_hi) AND t.state='open'
      AND (pi1_memory_rpc_private_v1.recallable(o,t.record_lo)).basis IS NOT NULL
      AND (pi1_memory_rpc_private_v1.recallable(o,t.record_hi)).basis IS NOT NULL
    ORDER BY t.raised_at DESC, t.tension_id DESC LIMIT 1
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.prefer_asking(uuid,uuid) OWNER TO pi1_memory_rpc_asker_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.prefer_asking(uuid,uuid) FROM PUBLIC;

-- ...and your latest answer to such a question (by when you said it; kept after a later "别问了"), or NULL.
CREATE FUNCTION pi1_memory_rpc_private_v1.prefer_answered(o uuid,rid uuid) RETURNS jsonb
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog AS $$
  SELECT jsonb_build_object('tension_id',t.tension_id,
      'other_record_id',CASE WHEN t.record_lo=rid THEN t.record_hi ELSE t.record_lo END,
      'answer_record_id',t.answer_record_id)
    FROM pi1_memory_rpc_control_v1.tensions t
      CROSS JOIN LATERAL pi1_memory_rpc_private_v1.recallable(o,t.answer_record_id) a
    WHERE t.owner_id=o AND rid IN (t.record_lo,t.record_hi) AND t.answer_record_id IS NOT NULL AND a.basis IS NOT NULL
      AND (pi1_memory_rpc_private_v1.recallable(o,t.record_lo)).basis IS NOT NULL
      AND (pi1_memory_rpc_private_v1.recallable(o,t.record_hi)).basis IS NOT NULL
    ORDER BY a.created DESC, t.tension_id DESC LIMIT 1
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.prefer_answered(uuid,uuid) OWNER TO pi1_memory_rpc_asker_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.prefer_answered(uuid,uuid) FROM PUBLIC;

-- Why a preference you stated is NOT settled now (act on it without asking), or NULL when it is.
CREATE FUNCTION pi1_memory_rpc_private_v1.prefer_why_not(o uuid,rid uuid) RETURNS text
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT CASE WHEN pi1_memory_rpc_private_v1.standing(o,rid)='negated' THEN 'negated'
    WHEN pi1_memory_rpc_private_v1.tone_now(o,rid) IN ('joke','maybe_joke') THEN pi1_memory_rpc_private_v1.tone_now(o,rid)
    WHEN pi1_memory_rpc_private_v1.prefer_asking(o,rid) IS NOT NULL THEN 'asking' END
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.prefer_why_not(uuid,uuid) OWNER TO pi1_memory_rpc_preferer_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.prefer_why_not(uuid,uuid) FROM PUBLIC;

-- Defense-in-depth on the trusted gateway's JSONB; the context is checked by the UNCHANGED read validator.
CREATE FUNCTION pi1_memory_rpc_private_v1.valid_prefer_request(r jsonb) RETURNS boolean
LANGUAGE plpgsql STABLE SET search_path=pg_catalog AS $$
DECLARE b jsonb:=r->'body'; a jsonb:=r->'body'->'after';
BEGIN
  IF pi1_memory_rpc_private_v1.keys(r,ARRAY['version','request_id','operation','context','body']) IS NOT TRUE
    OR jsonb_typeof(r->'version') IS DISTINCT FROM 'string' OR r->>'version'<>'prefer-local.1'
    OR NOT pi1_memory_rpc_private_v1.uuid_value(r->'request_id')
    OR jsonb_typeof(r->'operation') IS DISTINCT FROM 'string' OR r->>'operation'<>'prefer.list'
    OR jsonb_typeof(b) IS DISTINCT FROM 'object'
    OR pi1_memory_rpc_private_v1.valid_request(jsonb_build_object('api_version','0.1','request_id',r->'request_id',
      'operation','knowledge.get','context',r->'context','body',jsonb_build_object('record_id',r->'request_id'))) IS NOT TRUE THEN
    RETURN false;
  END IF;
  IF pi1_memory_rpc_private_v1.keys(b,ARRAY['limit','after']) IS NOT TRUE
    OR jsonb_typeof(b->'limit') IS DISTINCT FROM 'number' OR (b->>'limit') !~ '^[1-9][0-9]?$' OR (b->>'limit')::integer>50 THEN
    RETURN false;
  END IF;
  IF jsonb_typeof(a)='null' THEN RETURN true; END IF;
  -- Where the previous page ended: exactly as this surface prints it (millisecond UTC) and a record id.
  RETURN pi1_memory_rpc_private_v1.keys(a,ARRAY['updated_at','record_id']) IS TRUE
    AND pi1_memory_rpc_private_v1.uuid_value(a->'record_id') AND jsonb_typeof(a->'updated_at')='string'
    AND a->>'updated_at' ~ '^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$'
    AND to_char((a->>'updated_at')::timestamptz AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"')=a->>'updated_at';
EXCEPTION WHEN OTHERS THEN RETURN false;
END $$;

CREATE FUNCTION pi1_memory_rpc_private_v1.apply_prefer(p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE ctx pi14_fixture.bindings; o uuid; b jsonb:=p_request->'body'; cid uuid; lim integer; after_at timestamptz;
  after_id uuid; x record; why text; result jsonb:='[]'::jsonb; n integer:=0; more boolean:=false; last_at text; last_id uuid;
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
  lim:=(b->>'limit')::integer;
  IF jsonb_typeof(b->'after')='object' THEN
    after_at:=(b->'after'->>'updated_at')::timestamptz; after_id:=(b->'after'->>'record_id')::uuid;
  END IF;
  -- What you told it you like or dislike, as you can recall it now (scope, Grant, while it holds), newest first.
  FOR x IN SELECT i.record_id, i.current_version::integer AS version, m.created_at, date_trunc('milliseconds',m.updated_at) AS at
      FROM pi14_core.items i JOIN pi16_core.revision_metadata m
        ON (i.owner_id,i.record_id,i.current_version,i.current_revision_id)=(m.owner_id,m.record_id,m.version,m.revision_id)
      WHERE i.owner_id=o AND i.kind='preference'
        AND (pi1_memory_rpc_private_v1.recallable(o,i.record_id)).basis='user_stated'
        AND pi1_memory_rpc_private_v1.may_prefer(o,i.record_id)
        AND (after_id IS NULL OR (date_trunc('milliseconds',m.updated_at),i.record_id)<(after_at,after_id))
      ORDER BY date_trunc('milliseconds',m.updated_at) DESC, i.record_id DESC LIMIT lim+1 LOOP
    n:=n+1;
    IF n>lim THEN more:=true; EXIT; END IF;
    why:=pi1_memory_rpc_private_v1.prefer_why_not(o,x.record_id);
    last_at:=to_char(x.at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'); last_id:=x.record_id;
    result:=result||jsonb_build_array(jsonb_build_object('record_id',x.record_id,'version',x.version,
      'said_at',to_char(x.created_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'),'updated_at',last_at,
      'standing',pi1_memory_rpc_private_v1.standing(o,x.record_id),'tone',pi1_memory_rpc_private_v1.tone_now(o,x.record_id),
      'settled',why IS NULL,'why_not',why,
      'asking',pi1_memory_rpc_private_v1.prefer_asking(o,x.record_id),'answered',pi1_memory_rpc_private_v1.prefer_answered(o,x.record_id)));
  END LOOP;
  RETURN jsonb_build_object('preferences',result,
    'next',CASE WHEN more THEN jsonb_build_object('updated_at',last_at,'record_id',last_id) END);
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.apply_prefer(jsonb) OWNER TO pi1_memory_rpc_preferer_v1;

CREATE FUNCTION pi1_memory_rpc_private_v1.run_prefer(p_profile text,p_identity jsonb,p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE expires numeric; out jsonb; result jsonb; deleted integer; error_message text; public_code text;
BEGIN
  IF session_user<>'authenticator' OR current_setting('role',true) IS DISTINCT FROM 'pi1_memory_rpc_gateway_v1'
    OR current_setting('request.method',true) IS DISTINCT FROM 'POST'
    OR current_setting('transaction_isolation')<>'read committed' THEN RAISE EXCEPTION 'MEMORY_RPC_CALLER_REQUIRED'; END IF;
  IF p_profile IS DISTINCT FROM 'supabase-https-rpc-prefer.local-1-candidate'
    OR octet_length(p_request::text)>65536 OR pi1_memory_rpc_private_v1.valid_prefer_request(p_request) IS NOT TRUE THEN
    RETURN jsonb_build_object('version','prefer-local.1','request_id',NULL,'operation',NULL,'status','error',
      'error',jsonb_build_object('code','INVALID_REQUEST','retryable',false));
  END IF;
  BEGIN -- Subtransaction: any known failure undoes the bindings together.
    expires:=pi1_memory_rpc_private_v1.bind_caller(p_identity,p_request->'context');
    out:=pi1_memory_rpc_private_v1.apply_prefer(p_request);
    result:=jsonb_build_object('version','prefer-local.1','request_id',p_request->'request_id','operation',p_request->>'operation',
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
    RETURN jsonb_build_object('version','prefer-local.1','request_id',p_request->'request_id','operation',p_request->>'operation',
      'status','error','error',jsonb_build_object('code',public_code,'retryable',public_code='UNAVAILABLE'));
  END;
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.run_prefer(text,jsonb,jsonb) OWNER TO pi1_memory_rpc_executor_v1;
CREATE FUNCTION pi1_memory_rpc_v1.prefer_dispatch(p_profile text,p_identity jsonb,p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
  IF session_user<>'authenticator' OR current_user<>'pi1_memory_rpc_gateway_v1' THEN RAISE EXCEPTION 'MEMORY_RPC_CALLER_REQUIRED'; END IF;
  PERFORM set_config('response.headers','[{"Cache-Control":"no-store"}]',true);
  RETURN pi1_memory_rpc_private_v1.run_prefer(p_profile,p_identity,p_request);
END $$;
ALTER FUNCTION pi1_memory_rpc_v1.prefer_dispatch(text,jsonb,jsonb) OWNER TO pi14_owner;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.apply_prefer(jsonb),pi1_memory_rpc_private_v1.run_prefer(text,jsonb,jsonb),
  pi1_memory_rpc_private_v1.valid_prefer_request(jsonb),pi1_memory_rpc_v1.prefer_dispatch(text,jsonb,jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.valid_prefer_request(jsonb),
  pi1_memory_rpc_private_v1.apply_prefer(jsonb) TO pi1_memory_rpc_executor_v1;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.may_prefer(uuid,uuid),pi1_memory_rpc_private_v1.prefer_why_not(uuid,uuid),
  pi1_memory_rpc_private_v1.prefer_asking(uuid,uuid),pi1_memory_rpc_private_v1.prefer_answered(uuid,uuid) TO pi1_memory_rpc_preferer_v1;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_v1.prefer_dispatch(text,jsonb,jsonb),
  pi1_memory_rpc_private_v1.run_prefer(text,jsonb,jsonb) TO pi1_memory_rpc_gateway_v1;
