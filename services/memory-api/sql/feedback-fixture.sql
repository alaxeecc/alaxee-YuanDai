-- TEST-ONLY "taking your joke" overlay (local surface 'feedback-local.0', OUTSIDE Memory API 0.1) for a FRESH synthetic
-- PostgreSQL, applied AFTER read-, write-, recall-, tension-, moment-, meaning-, timely-, correction- and tone-fixture.sql.
-- Product direction (user, 2026-11-17, Companion §4.6 items 4 and 6): you say half-jokingly "我又胖了，都怪你提醒我吃饭";
-- it knows you are joking and does not take it as a complaint: no earnest apology, no quietly giving up reminding you.
-- What the partner did and how you replied are already experiences (moment-local: your words, or no reply), each reply
-- with its tone (tone-local). Before it changes what it does, the model needs ONE trusted answer: of what you said back,
-- what counts as feedback to act on? This overlay lists your replies in words, newest first, each saying whether it
-- counts or why not. A READ: nothing is stored, changed or hidden. Lines kept (trust, not judgement):
--   * a reply you said was a joke never counts as feedback to act on;
--   * a reply the partner sensed might be a joke does not count either: it never changes what it does on a guess (it may
--     ask lightly; that is the model's judgement); your own "我是认真的" outweighs the partner's sense (tone-local);
--   * a reply you negated ("其实那次没生气") no longer counts; still listed, told as such;
--   * only your own words count; the partner's own text is shown as what it did, never as your feedback; "no reply" is
--     a plain fact kept in moment.list, not words of yours, and not listed here;
--   * only what moment.list would show (every memory it is about recallable, with 'moment'), and only replies you can
--     recall now, with an explicit 'feedback' Grant on them (nobody has it by default).
-- How to answer a joke (with a joke, a smile, nothing) is the model's judgement; there is no score, mood or frequency.
-- NOT a migration: never paste into Supabase/production. Synthetic data only.
DO $$ BEGIN
  IF session_user <> 'pi14_admin' OR current_setting('server_version_num') <> '170011'
    OR current_setting('listen_addresses') <> ''
    OR current_setting('pi1.memory_rpc_fixture', true) IS DISTINCT FROM 'fresh-synthetic-only'
    OR to_regprocedure('pi1_memory_rpc_private_v1.moment_visible(uuid,uuid)') IS NULL
    OR to_regprocedure('pi1_memory_rpc_private_v1.standing(uuid,uuid)') IS NULL
    OR to_regprocedure('pi1_memory_rpc_v1.tone_dispatch(text,jsonb,jsonb)') IS NULL THEN
    RAISE EXCEPTION 'MEMORY_RPC_FEEDBACK_REQUIRES_FRESH_TONE_OVERLAY';
  END IF;
END $$;
ALTER TABLE pi14_core.grants DROP CONSTRAINT grants_actions_check,
  ADD CONSTRAINT grants_actions_check CHECK (cardinality(actions)>0
    AND actions <@ ARRAY['read','search','propose','revise','review','recall','ask','moment','meaning','timely','correct','tone',
      'banter','prefer','dislike','feedback']::text[]);

-- A reading role: it may change NOTHING (no INSERT, UPDATE or DELETE anywhere; it owns no table).
CREATE ROLE pi1_memory_rpc_feedbacker_v1 NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
GRANT USAGE ON SCHEMA pi14_core,pi14_private,pi14_fixture,pi16_core,pi1_memory_rpc_private_v1,pi1_memory_rpc_control_v1 TO pi1_memory_rpc_feedbacker_v1;
GRANT EXECUTE ON FUNCTION pi14_fixture.current_context(),pi14_private.allowed(uuid,uuid,text,text,text,text),
  pi1_memory_rpc_private_v1.client_valid(),pi1_memory_rpc_private_v1.bound_client_id(),
  pi1_memory_rpc_private_v1.recallable(uuid,uuid),pi1_memory_rpc_private_v1.standing(uuid,uuid),
  pi1_memory_rpc_private_v1.tone_now(uuid,uuid),pi1_memory_rpc_private_v1.may_note(uuid,uuid),
  pi1_memory_rpc_private_v1.moment_visible(uuid,uuid) TO pi1_memory_rpc_feedbacker_v1;
GRANT SELECT, UPDATE (data_epoch) ON pi14_core.principals TO pi1_memory_rpc_feedbacker_v1; -- SHARE row lock only.
CREATE POLICY rpc_feedbacker_owner ON pi14_core.principals FOR SELECT TO pi1_memory_rpc_feedbacker_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_feedbacker_owner_lock ON pi14_core.principals FOR UPDATE TO pi1_memory_rpc_feedbacker_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (false);
GRANT SELECT ON pi14_core.items,pi14_core.revisions,pi16_core.revision_metadata TO pi1_memory_rpc_feedbacker_v1;
CREATE POLICY rpc_feedbacker_items ON pi14_core.items FOR SELECT TO pi1_memory_rpc_feedbacker_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_feedbacker_revisions ON pi14_core.revisions FOR SELECT TO pi1_memory_rpc_feedbacker_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_feedbacker_metadata ON pi16_core.revision_metadata FOR SELECT TO pi1_memory_rpc_feedbacker_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
-- Read-only on what the partner did and how you replied; never written here.
GRANT SELECT ON pi1_memory_rpc_control_v1.moments,pi1_memory_rpc_control_v1.moment_about,
  pi1_memory_rpc_control_v1.moment_reactions TO pi1_memory_rpc_feedbacker_v1;

-- Listing your replies is permitted by an explicit 'feedback' Grant on them (nobody has it by default).
CREATE FUNCTION pi1_memory_rpc_private_v1.may_feedback(o uuid,rid uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT coalesce((SELECT pi14_private.allowed(o,i.scope_id,'feedback',i.domain,i.kind,i.sensitivity)
    FROM pi14_core.items i WHERE i.owner_id=o AND i.record_id=rid),false)
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.may_feedback(uuid,uuid) OWNER TO pi1_memory_rpc_feedbacker_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.may_feedback(uuid,uuid) FROM PUBLIC;

-- Why a reply of yours does NOT count as feedback to act on now, or NULL when it does.
CREATE FUNCTION pi1_memory_rpc_private_v1.feedback_why_not(o uuid,rid uuid) RETURNS text
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT CASE WHEN pi1_memory_rpc_private_v1.standing(o,rid)='negated' THEN 'negated'
    ELSE CASE pi1_memory_rpc_private_v1.tone_now(o,rid) WHEN 'joke' THEN 'joke' WHEN 'maybe_joke' THEN 'maybe_joke' END END
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.feedback_why_not(uuid,uuid) OWNER TO pi1_memory_rpc_feedbacker_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.feedback_why_not(uuid,uuid) FROM PUBLIC;

-- Defense-in-depth on the trusted gateway's JSONB; the context is checked by the UNCHANGED read validator.
CREATE FUNCTION pi1_memory_rpc_private_v1.valid_feedback_request(r jsonb) RETURNS boolean
LANGUAGE plpgsql STABLE SET search_path=pg_catalog AS $$
DECLARE b jsonb:=r->'body'; a jsonb:=r->'body'->'after';
BEGIN
  IF pi1_memory_rpc_private_v1.keys(r,ARRAY['version','request_id','operation','context','body']) IS NOT TRUE
    OR jsonb_typeof(r->'version') IS DISTINCT FROM 'string' OR r->>'version'<>'feedback-local.0'
    OR NOT pi1_memory_rpc_private_v1.uuid_value(r->'request_id')
    OR jsonb_typeof(r->'operation') IS DISTINCT FROM 'string' OR r->>'operation'<>'feedback.list'
    OR jsonb_typeof(b) IS DISTINCT FROM 'object'
    OR pi1_memory_rpc_private_v1.valid_request(jsonb_build_object('api_version','0.1','request_id',r->'request_id',
      'operation','knowledge.get','context',r->'context','body',jsonb_build_object('record_id',r->'request_id'))) IS NOT TRUE THEN
    RETURN false;
  END IF;
  IF pi1_memory_rpc_private_v1.keys(b,ARRAY['kind','limit','after']) IS NOT TRUE
    OR NOT (b->'kind'='null'::jsonb OR (jsonb_typeof(b->'kind')='string'
      AND b->>'kind' IN ('question','suggestion','joke','gift','reminder','comfort','other')))
    OR jsonb_typeof(b->'limit') IS DISTINCT FROM 'number' OR (b->>'limit') !~ '^[1-9][0-9]?$' OR (b->>'limit')::integer>50 THEN
    RETURN false;
  END IF;
  IF jsonb_typeof(a)='null' THEN RETURN true; END IF;
  -- Where the previous page ended: exactly as this surface prints it (millisecond UTC), the moment and your words.
  RETURN pi1_memory_rpc_private_v1.keys(a,ARRAY['noted_at','moment_id','record_id']) IS TRUE
    AND pi1_memory_rpc_private_v1.uuid_value(a->'moment_id') AND pi1_memory_rpc_private_v1.uuid_value(a->'record_id')
    AND jsonb_typeof(a->'noted_at')='string' AND a->>'noted_at' ~ '^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$'
    AND to_char((a->>'noted_at')::timestamptz AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"')=a->>'noted_at';
EXCEPTION WHEN OTHERS THEN RETURN false;
END $$;

CREATE FUNCTION pi1_memory_rpc_private_v1.apply_feedback(p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE ctx pi14_fixture.bindings; o uuid; b jsonb:=p_request->'body'; cid uuid; lim integer; after_at timestamptz;
  after_mid uuid; after_rid uuid; x record; why text; result jsonb:='[]'::jsonb; n integer:=0; more boolean:=false;
  last_at text; last_mid uuid; last_rid uuid;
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
    after_at:=(b->'after'->>'noted_at')::timestamptz; after_mid:=(b->'after'->>'moment_id')::uuid;
    after_rid:=(b->'after'->>'record_id')::uuid;
  END IF;
  -- Your replies in words to what the partner did, as moment.list would show them, newest first.
  FOR x IN SELECT m.moment_id,m.kind,m.text,m.recorded_at,r.record_id,r.noted_at
      FROM pi1_memory_rpc_control_v1.moment_reactions r
        JOIN pi1_memory_rpc_control_v1.moments m ON (m.owner_id,m.moment_id)=(r.owner_id,r.moment_id)
      WHERE r.owner_id=o AND r.type='words'
        AND (b->'kind'='null'::jsonb OR m.kind=b->>'kind')
        AND (pi1_memory_rpc_private_v1.recallable(o,r.record_id)).basis='user_stated'
        AND pi1_memory_rpc_private_v1.may_feedback(o,r.record_id)
        AND pi1_memory_rpc_private_v1.moment_visible(o,m.moment_id)
        AND (after_rid IS NULL OR (r.noted_at,m.moment_id,r.record_id)<(after_at,after_mid,after_rid))
      ORDER BY r.noted_at DESC, m.moment_id DESC, r.record_id DESC LIMIT lim+1 LOOP
    n:=n+1;
    IF n>lim THEN more:=true; EXIT; END IF;
    why:=pi1_memory_rpc_private_v1.feedback_why_not(o,x.record_id);
    last_at:=to_char(x.noted_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'); last_mid:=x.moment_id; last_rid:=x.record_id;
    result:=result||jsonb_build_array(jsonb_build_object('moment_id',x.moment_id,'kind',x.kind,'text',x.text,
      'recorded_at',to_char(x.recorded_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'),
      'record_id',x.record_id,'noted_at',last_at,
      'standing',pi1_memory_rpc_private_v1.standing(o,x.record_id),'tone',pi1_memory_rpc_private_v1.tone_now(o,x.record_id),
      'counts',why IS NULL,'why_not',why));
  END LOOP;
  RETURN jsonb_build_object('replies',result,
    'next',CASE WHEN more THEN jsonb_build_object('noted_at',last_at,'moment_id',last_mid,'record_id',last_rid) END);
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.apply_feedback(jsonb) OWNER TO pi1_memory_rpc_feedbacker_v1;

CREATE FUNCTION pi1_memory_rpc_private_v1.run_feedback(p_profile text,p_identity jsonb,p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE expires numeric; out jsonb; result jsonb; deleted integer; error_message text; public_code text;
BEGIN
  IF session_user<>'authenticator' OR current_setting('role',true) IS DISTINCT FROM 'pi1_memory_rpc_gateway_v1'
    OR current_setting('request.method',true) IS DISTINCT FROM 'POST'
    OR current_setting('transaction_isolation')<>'read committed' THEN RAISE EXCEPTION 'MEMORY_RPC_CALLER_REQUIRED'; END IF;
  IF p_profile IS DISTINCT FROM 'supabase-https-rpc-feedback.local-0-candidate'
    OR octet_length(p_request::text)>65536 OR pi1_memory_rpc_private_v1.valid_feedback_request(p_request) IS NOT TRUE THEN
    RETURN jsonb_build_object('version','feedback-local.0','request_id',NULL,'operation',NULL,'status','error',
      'error',jsonb_build_object('code','INVALID_REQUEST','retryable',false));
  END IF;
  BEGIN -- Subtransaction: any known failure undoes the bindings together.
    expires:=pi1_memory_rpc_private_v1.bind_caller(p_identity,p_request->'context');
    out:=pi1_memory_rpc_private_v1.apply_feedback(p_request);
    result:=jsonb_build_object('version','feedback-local.0','request_id',p_request->'request_id','operation',p_request->>'operation',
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
    RETURN jsonb_build_object('version','feedback-local.0','request_id',p_request->'request_id','operation',p_request->>'operation',
      'status','error','error',jsonb_build_object('code',public_code,'retryable',public_code='UNAVAILABLE'));
  END;
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.run_feedback(text,jsonb,jsonb) OWNER TO pi1_memory_rpc_executor_v1;
CREATE FUNCTION pi1_memory_rpc_v1.feedback_dispatch(p_profile text,p_identity jsonb,p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
  IF session_user<>'authenticator' OR current_user<>'pi1_memory_rpc_gateway_v1' THEN RAISE EXCEPTION 'MEMORY_RPC_CALLER_REQUIRED'; END IF;
  PERFORM set_config('response.headers','[{"Cache-Control":"no-store"}]',true);
  RETURN pi1_memory_rpc_private_v1.run_feedback(p_profile,p_identity,p_request);
END $$;
ALTER FUNCTION pi1_memory_rpc_v1.feedback_dispatch(text,jsonb,jsonb) OWNER TO pi14_owner;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.apply_feedback(jsonb),pi1_memory_rpc_private_v1.run_feedback(text,jsonb,jsonb),
  pi1_memory_rpc_private_v1.valid_feedback_request(jsonb),pi1_memory_rpc_v1.feedback_dispatch(text,jsonb,jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.valid_feedback_request(jsonb),
  pi1_memory_rpc_private_v1.apply_feedback(jsonb) TO pi1_memory_rpc_executor_v1;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.may_feedback(uuid,uuid),pi1_memory_rpc_private_v1.feedback_why_not(uuid,uuid)
  TO pi1_memory_rpc_feedbacker_v1;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_v1.feedback_dispatch(text,jsonb,jsonb),
  pi1_memory_rpc_private_v1.run_feedback(text,jsonb,jsonb) TO pi1_memory_rpc_gateway_v1;
