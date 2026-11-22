-- TEST-ONLY "a small joke from what we went through" overlay (local surface 'banter-local.1', OUTSIDE Memory API 0.1)
-- for a FRESH synthetic PostgreSQL, applied AFTER read-, write-, recall-, tension-, moment-, meaning-, timely-,
-- correction- and tone-fixture.sql.
-- Product direction (user, 2026-11-17, Companion §4.6 items 3 and 4): the partner may tease you lightly with what you went
-- through together ("上次你也这么说的哦" when you promise an early night again), only when the mood is right and you can
-- take it. WHEN and HOW to joke is the model's judgement, informed by experience (moment.record kind 'joke' and how you
-- reacted); nothing here decides it. This overlay only keeps the lines that cannot be uncrossed, and your say over them:
--   * only what YOU said is something you went through together; an AI guess about you is not joke material;
--   * what you said you meant in earnest ("我是认真的", tone-local.0) is not joked about, unless you later say it may be;
--   * "别拿这个开玩笑" (about one memory) and "先别跟我开玩笑" (about joking at all) are settled only by your own words,
--     recallable, user_stated, with an explicit 'banter' Grant (nobody has it by default), and lifted only by your words
--     again ("这个可以开玩笑了" / "好了，可以开玩笑了"); "not now" for everything outweighs "this one is fine";
--   * words you rejected ("I never said that") no longer count; the history still shows them;
--   * "别再提复查了" (a hush, said once through timely.quiet, Companion §4.6 item 1) also means no joke about it (banter-local.1,
--     why_not 'quiet', the hush shown beside it); only your own later words lift it (timely.lift);
--   * a memory you negated is NOT off-limits (negating is not taboo, Companion §4.5); its standing is told beside it;
--   * nothing is deleted, changed or hidden: words are only ever added (changing your mind is new words; all stay), and
--     no memory, standing, tone or other overlay is touched. There is NO frequency rule, cooldown, mood or score.
-- The database cannot stop anyone from speaking: banter.may is the answer a speaker must ask for first; it cannot be
-- answered differently by the partner, and only your words change it.
-- NOT a migration: never paste into Supabase/production. Synthetic data only.
DO $$ BEGIN
  IF session_user <> 'pi14_admin' OR current_setting('server_version_num') <> '170011'
    OR current_setting('listen_addresses') <> ''
    OR current_setting('pi1.memory_rpc_fixture', true) IS DISTINCT FROM 'fresh-synthetic-only'
    OR to_regprocedure('pi1_memory_rpc_private_v1.recallable(uuid,uuid)') IS NULL
    OR to_regprocedure('pi1_memory_rpc_private_v1.standing(uuid,uuid)') IS NULL
    OR to_regprocedure('pi1_memory_rpc_v1.tone_dispatch(text,jsonb,jsonb)') IS NULL
    OR to_regprocedure('pi1_memory_rpc_private_v1.tone_applies(pi1_memory_rpc_control_v1.tones)') IS NULL
    OR to_regprocedure('pi1_memory_rpc_private_v1.hush_document(uuid,uuid)') IS NULL THEN
    RAISE EXCEPTION 'MEMORY_RPC_BANTER_REQUIRES_FRESH_TONE_OVERLAY';
  END IF;
END $$;
ALTER TABLE pi14_core.grants DROP CONSTRAINT grants_actions_check,
  ADD CONSTRAINT grants_actions_check CHECK (cardinality(actions)>0
    AND actions <@ ARRAY['read','search','propose','revise','review','recall','ask','moment','meaning','timely','correct','tone','banter']::text[]);

-- Your words about being joked with: about one memory, or (about_record_id NULL) about joking at all.
-- Append-only: never updated, never deleted.
CREATE TABLE pi1_memory_rpc_control_v1.banter_words (
  owner_id uuid NOT NULL REFERENCES pi14_core.principals, word_id uuid NOT NULL, -- Chosen by the caller (retry-safe).
  about_record_id uuid, stance text NOT NULL CHECK (stance IN ('hold','allow')),
  said_record_id uuid NOT NULL, made_at timestamptz NOT NULL, made_by_client uuid NOT NULL,
  PRIMARY KEY (owner_id,word_id),
  FOREIGN KEY (owner_id,about_record_id) REFERENCES pi14_core.items(owner_id,record_id),
  FOREIGN KEY (owner_id,said_record_id) REFERENCES pi14_core.items(owner_id,record_id),
  FOREIGN KEY (owner_id,made_by_client) REFERENCES pi1_memory_rpc_control_v1.clients(owner_id,client_id)
);
CREATE INDEX banter_words_about ON pi1_memory_rpc_control_v1.banter_words (owner_id,about_record_id);

CREATE ROLE pi1_memory_rpc_banterer_v1 NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
GRANT USAGE ON SCHEMA pi14_core,pi14_private,pi14_fixture,pi16_core,pi1_memory_rpc_private_v1,pi1_memory_rpc_control_v1 TO pi1_memory_rpc_banterer_v1;
GRANT EXECUTE ON FUNCTION pi14_fixture.current_context(),pi14_private.allowed(uuid,uuid,text,text,text,text),
  pi1_memory_rpc_private_v1.client_valid(),pi1_memory_rpc_private_v1.bound_client_id(),
  pi1_memory_rpc_private_v1.recallable(uuid,uuid),pi1_memory_rpc_private_v1.standing(uuid,uuid),
  pi1_memory_rpc_private_v1.tone_now(uuid,uuid),pi1_memory_rpc_private_v1.tone_applies(pi1_memory_rpc_control_v1.tones)
  TO pi1_memory_rpc_banterer_v1;
GRANT SELECT, UPDATE (data_epoch) ON pi14_core.principals TO pi1_memory_rpc_banterer_v1; -- SHARE row lock only.
CREATE POLICY rpc_banterer_owner ON pi14_core.principals FOR SELECT TO pi1_memory_rpc_banterer_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_banterer_owner_lock ON pi14_core.principals FOR UPDATE TO pi1_memory_rpc_banterer_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (false);
GRANT SELECT ON pi14_core.items,pi14_core.revisions,pi16_core.revision_metadata TO pi1_memory_rpc_banterer_v1;
CREATE POLICY rpc_banterer_items ON pi14_core.items FOR SELECT TO pi1_memory_rpc_banterer_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_banterer_revisions ON pi14_core.revisions FOR SELECT TO pi1_memory_rpc_banterer_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_banterer_metadata ON pi16_core.revision_metadata FOR SELECT TO pi1_memory_rpc_banterer_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
-- Read-only on how things were meant (to see WHEN you last said "我是认真的"); never written here.
GRANT SELECT ON pi1_memory_rpc_control_v1.tones TO pi1_memory_rpc_banterer_v1;
-- The ONLY table this role may change, and only by adding: no UPDATE, no DELETE.
GRANT SELECT, INSERT ON pi1_memory_rpc_control_v1.banter_words TO pi1_memory_rpc_banterer_v1;

-- Saying or asking anything here is permitted by an explicit 'banter' Grant (nobody has it by default).
CREATE FUNCTION pi1_memory_rpc_private_v1.may_banter(o uuid,rid uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT coalesce((SELECT pi14_private.allowed(o,i.scope_id,'banter',i.domain,i.kind,i.sensitivity)
    FROM pi14_core.items i WHERE i.owner_id=o AND i.record_id=rid),false)
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.may_banter(uuid,uuid) OWNER TO pi1_memory_rpc_banterer_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.may_banter(uuid,uuid) FROM PUBLIC;

-- Do these words still count? Not if you rejected them ("I never said that"); the history still shows them.
CREATE FUNCTION pi1_memory_rpc_private_v1.banter_word_applies(w pi1_memory_rpc_control_v1.banter_words) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT NOT EXISTS (SELECT 1 FROM pi14_core.items i WHERE (i.owner_id,i.record_id)=(w.owner_id,w.said_record_id)
    AND i.lifecycle_state='rejected')
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.banter_word_applies(pi1_memory_rpc_control_v1.banter_words) OWNER TO pi1_memory_rpc_banterer_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.banter_word_applies(pi1_memory_rpc_control_v1.banter_words) FROM PUBLIC;

-- Your latest words that still count, about one memory (rid) or about joking at all (rid NULL). Ordered as shown
-- (millisecond, then id), so the device can check it.
CREATE FUNCTION pi1_memory_rpc_private_v1.banter_latest(o uuid,rid uuid) RETURNS pi1_memory_rpc_control_v1.banter_words
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT w FROM pi1_memory_rpc_control_v1.banter_words w
  WHERE w.owner_id=o AND w.about_record_id IS NOT DISTINCT FROM rid AND pi1_memory_rpc_private_v1.banter_word_applies(w)
  ORDER BY date_trunc('milliseconds',w.made_at) DESC,w.word_id DESC LIMIT 1
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.banter_latest(uuid,uuid) OWNER TO pi1_memory_rpc_banterer_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.banter_latest(uuid,uuid) FROM PUBLIC;

-- Why this memory may NOT be joked about now, or NULL when it may. The caller has checked it is recallable.
CREATE FUNCTION pi1_memory_rpc_private_v1.banter_why_not(o uuid,rid uuid) RETURNS text
LANGUAGE plpgsql STABLE SET search_path=pg_catalog AS $$
DECLARE rc record; w pi1_memory_rpc_control_v1.banter_words; meant timestamptz;
BEGIN
  SELECT * INTO rc FROM pi1_memory_rpc_private_v1.recallable(o,rid);
  IF rc.basis IS DISTINCT FROM 'user_stated' THEN RETURN 'not_yours'; END IF; -- A guess about you is not shared experience.
  IF (pi1_memory_rpc_private_v1.banter_latest(o,NULL)).stance='hold' THEN RETURN 'all_held'; END IF; -- "先别跟我开玩笑".
  w:=pi1_memory_rpc_private_v1.banter_latest(o,rid);
  IF w.stance='hold' THEN RETURN 'held'; END IF; -- "别拿这个开玩笑".
  IF (pi1_memory_rpc_private_v1.hush_of(o,rid)).quiet_id IS NOT NULL THEN RETURN 'quiet'; END IF; -- "别再提这个了": not even as a joke.
  IF pi1_memory_rpc_private_v1.tone_now(o,rid)='earnest' THEN
    -- "我是认真的": not joked about unless your words AFTER it say this one may be.
    SELECT max(date_trunc('milliseconds',t.made_at)) INTO meant FROM pi1_memory_rpc_control_v1.tones t
      WHERE (t.owner_id,t.about_record_id)=(o,rid) AND t.said_record_id IS NOT NULL AND pi1_memory_rpc_private_v1.tone_applies(t);
    IF w.word_id IS NULL OR date_trunc('milliseconds',w.made_at)<=meant THEN RETURN 'earnest'; END IF;
  END IF;
  RETURN NULL;
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.banter_why_not(uuid,uuid) OWNER TO pi1_memory_rpc_banterer_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.banter_why_not(uuid,uuid) FROM PUBLIC;

CREATE FUNCTION pi1_memory_rpc_private_v1.banter_word_document(w pi1_memory_rpc_control_v1.banter_words) RETURNS jsonb
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT jsonb_build_object('word_id',w.word_id,'about_record_id',w.about_record_id,'stance',w.stance,
    -- Words the caller cannot recall now (rejected, out of scope) are not pointed to.
    'said_record_id',CASE WHEN (pi1_memory_rpc_private_v1.recallable(w.owner_id,w.said_record_id)).basis IS NOT NULL
      THEN w.said_record_id END,
    'applies',pi1_memory_rpc_private_v1.banter_word_applies(w),
    'made_at',to_char(w.made_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'))
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.banter_word_document(pi1_memory_rpc_control_v1.banter_words) OWNER TO pi1_memory_rpc_banterer_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.banter_word_document(pi1_memory_rpc_control_v1.banter_words) FROM PUBLIC;

-- Every word about one memory (or about joking at all), oldest first.
CREATE FUNCTION pi1_memory_rpc_private_v1.banter_words_of(o uuid,rid uuid) RETURNS jsonb
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT coalesce(jsonb_agg(pi1_memory_rpc_private_v1.banter_word_document(w) ORDER BY date_trunc('milliseconds',w.made_at),w.word_id),'[]'::jsonb)
  FROM pi1_memory_rpc_control_v1.banter_words w WHERE w.owner_id=o AND w.about_record_id IS NOT DISTINCT FROM rid
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.banter_words_of(uuid,uuid) OWNER TO pi1_memory_rpc_banterer_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.banter_words_of(uuid,uuid) FROM PUBLIC;

-- Defense-in-depth on the trusted gateway's JSONB; the context is checked by the UNCHANGED read validator.
CREATE FUNCTION pi1_memory_rpc_private_v1.valid_banter_request(r jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog AS $$
DECLARE b jsonb:=r->'body';
BEGIN
  IF pi1_memory_rpc_private_v1.keys(r,ARRAY['version','request_id','operation','context','body']) IS NOT TRUE
    OR jsonb_typeof(r->'version') IS DISTINCT FROM 'string' OR r->>'version'<>'banter-local.1'
    OR NOT pi1_memory_rpc_private_v1.uuid_value(r->'request_id')
    OR jsonb_typeof(r->'operation') IS DISTINCT FROM 'string'
    OR jsonb_typeof(b) IS DISTINCT FROM 'object'
    OR pi1_memory_rpc_private_v1.valid_request(jsonb_build_object('api_version','0.1','request_id',r->'request_id',
      'operation','knowledge.get','context',r->'context','body',jsonb_build_object('record_id',r->'request_id'))) IS NOT TRUE THEN
    RETURN false;
  END IF;
  CASE r->>'operation'
    WHEN 'banter.say' THEN
      RETURN pi1_memory_rpc_private_v1.keys(b,ARRAY['word_id','about_record_id','stance','said_record_id'])
        AND pi1_memory_rpc_private_v1.uuid_value(b->'word_id')
        AND (jsonb_typeof(b->'about_record_id')='null' OR pi1_memory_rpc_private_v1.uuid_value(b->'about_record_id'))
        AND jsonb_typeof(b->'stance')='string' AND b->>'stance' IN ('hold','allow')
        AND pi1_memory_rpc_private_v1.uuid_value(b->'said_record_id');
    WHEN 'banter.may' THEN
      RETURN pi1_memory_rpc_private_v1.keys(b,ARRAY['record_ids']) AND jsonb_typeof(b->'record_ids')='array'
        AND jsonb_array_length(b->'record_ids') BETWEEN 1 AND 20
        AND NOT EXISTS (SELECT 1 FROM jsonb_array_elements(b->'record_ids') e WHERE NOT pi1_memory_rpc_private_v1.uuid_value(e))
        AND (SELECT count(DISTINCT e) FROM jsonb_array_elements(b->'record_ids') e)=jsonb_array_length(b->'record_ids');
    ELSE RETURN false;
  END CASE;
END $$;

CREATE FUNCTION pi1_memory_rpc_private_v1.apply_banter(p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE ctx pi14_fixture.bindings; o uuid; b jsonb:=p_request->'body'; cid uuid; rid uuid; wid uuid; rc record; said record;
  created boolean; w pi1_memory_rpc_control_v1.banter_words; result jsonb:='[]'::jsonb; e jsonb; why text;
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

  IF p_request->>'operation'='banter.say' THEN
    rid:=CASE WHEN b->'about_record_id'='null'::jsonb THEN NULL ELSE (b->>'about_record_id')::uuid END;
    wid:=(b->>'said_record_id')::uuid;
    -- Only your own words, remembered now, with the Grant, say whether you may be joked with.
    SELECT * INTO said FROM pi1_memory_rpc_private_v1.recallable(o,wid);
    IF NOT FOUND OR said.basis IS NULL THEN RAISE EXCEPTION 'MEMORY_RPC_NOT_FOUND'; END IF;
    IF said.basis<>'user_stated' OR NOT pi1_memory_rpc_private_v1.may_banter(o,wid) THEN RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN'; END IF;
    IF rid IS NOT NULL THEN
      SELECT * INTO rc FROM pi1_memory_rpc_private_v1.recallable(o,rid);
      IF NOT FOUND OR rc.basis IS NULL THEN RAISE EXCEPTION 'MEMORY_RPC_NOT_FOUND'; END IF;
      IF NOT pi1_memory_rpc_private_v1.may_banter(o,rid) THEN RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN'; END IF;
      -- Words said before the memory existed cannot be about it (the same words may: "我爸住院了，别拿这个开玩笑").
      IF said.created<rc.created THEN RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN'; END IF;
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended('pi1_memory_rpc_banterer_v1:'||o::text||':'||coalesce(rid::text,'all'),0));
    SELECT * INTO w FROM pi1_memory_rpc_control_v1.banter_words x WHERE (x.owner_id,x.word_id)=(o,(b->>'word_id')::uuid);
    IF FOUND THEN
      -- The same words again: the same answer. Different content under the same id is never silently replaced.
      IF (w.about_record_id,w.stance,w.said_record_id) IS DISTINCT FROM (rid,b->>'stance',wid) THEN
        RAISE EXCEPTION 'MEMORY_RPC_VERSION_CONFLICT';
      END IF;
      created:=false;
    ELSE
      IF (SELECT count(*) FROM pi1_memory_rpc_control_v1.banter_words x
          WHERE x.owner_id=o AND x.about_record_id IS NOT DISTINCT FROM rid)>=20 THEN
        RAISE EXCEPTION 'MEMORY_RPC_VERSION_CONFLICT'; -- Storage bound: at most 20 words per memory (and about joking at all).
      END IF;
      INSERT INTO pi1_memory_rpc_control_v1.banter_words VALUES (o,(b->>'word_id')::uuid,rid,b->>'stance',wid,clock_timestamp(),cid)
        RETURNING * INTO w;
      created:=true;
    END IF;
    RETURN jsonb_build_object('word',pi1_memory_rpc_private_v1.banter_word_document(w),'created',created);
  END IF;

  -- banter.may: may each be joked about now, why not, and every word you said about it, in the order asked. A read.
  FOR e IN SELECT x FROM jsonb_array_elements(b->'record_ids') x LOOP
    rid:=(e#>>'{}')::uuid;
    SELECT * INTO rc FROM pi1_memory_rpc_private_v1.recallable(o,rid);
    IF NOT FOUND OR rc.basis IS NULL OR NOT pi1_memory_rpc_private_v1.may_banter(o,rid) THEN RAISE EXCEPTION 'MEMORY_RPC_NOT_FOUND'; END IF;
    why:=pi1_memory_rpc_private_v1.banter_why_not(o,rid);
    result:=result||jsonb_build_array(jsonb_build_object('record_id',rid,
      'standing',pi1_memory_rpc_private_v1.standing(o,rid),'tone',pi1_memory_rpc_private_v1.tone_now(o,rid),
      'may_joke',why IS NULL,'why_not',why,'words',pi1_memory_rpc_private_v1.banter_words_of(o,rid),
      'quiet',pi1_memory_rpc_private_v1.hush_document(o,rid)));
  END LOOP;
  RETURN jsonb_build_object('all_held',coalesce((pi1_memory_rpc_private_v1.banter_latest(o,NULL)).stance='hold',false),
    'all_words',pi1_memory_rpc_private_v1.banter_words_of(o,NULL),'records',result);
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.apply_banter(jsonb) OWNER TO pi1_memory_rpc_banterer_v1;

CREATE FUNCTION pi1_memory_rpc_private_v1.run_banter(p_profile text,p_identity jsonb,p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE expires numeric; out jsonb; result jsonb; deleted integer; error_message text; public_code text;
BEGIN
  IF session_user<>'authenticator' OR current_setting('role',true) IS DISTINCT FROM 'pi1_memory_rpc_gateway_v1'
    OR current_setting('request.method',true) IS DISTINCT FROM 'POST'
    OR current_setting('transaction_isolation')<>'read committed' THEN RAISE EXCEPTION 'MEMORY_RPC_CALLER_REQUIRED'; END IF;
  IF p_profile IS DISTINCT FROM 'supabase-https-rpc-banter.local-1-candidate'
    OR octet_length(p_request::text)>65536 OR pi1_memory_rpc_private_v1.valid_banter_request(p_request) IS NOT TRUE THEN
    RETURN jsonb_build_object('version','banter-local.1','request_id',NULL,'operation',NULL,'status','error',
      'error',jsonb_build_object('code','INVALID_REQUEST','retryable',false));
  END IF;
  BEGIN -- Subtransaction: any known failure undoes bindings and changes together.
    expires:=pi1_memory_rpc_private_v1.bind_caller(p_identity,p_request->'context');
    out:=pi1_memory_rpc_private_v1.apply_banter(p_request);
    result:=jsonb_build_object('version','banter-local.1','request_id',p_request->'request_id','operation',p_request->>'operation',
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
    RETURN jsonb_build_object('version','banter-local.1','request_id',p_request->'request_id','operation',p_request->>'operation',
      'status','error','error',jsonb_build_object('code',public_code,'retryable',public_code='UNAVAILABLE'));
  END;
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.run_banter(text,jsonb,jsonb) OWNER TO pi1_memory_rpc_executor_v1;
CREATE FUNCTION pi1_memory_rpc_v1.banter_dispatch(p_profile text,p_identity jsonb,p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
  IF session_user<>'authenticator' OR current_user<>'pi1_memory_rpc_gateway_v1' THEN RAISE EXCEPTION 'MEMORY_RPC_CALLER_REQUIRED'; END IF;
  PERFORM set_config('response.headers','[{"Cache-Control":"no-store"}]',true);
  RETURN pi1_memory_rpc_private_v1.run_banter(p_profile,p_identity,p_request);
END $$;
ALTER FUNCTION pi1_memory_rpc_v1.banter_dispatch(text,jsonb,jsonb) OWNER TO pi14_owner;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.apply_banter(jsonb),pi1_memory_rpc_private_v1.run_banter(text,jsonb,jsonb),
  pi1_memory_rpc_private_v1.valid_banter_request(jsonb),pi1_memory_rpc_v1.banter_dispatch(text,jsonb,jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.valid_banter_request(jsonb),
  pi1_memory_rpc_private_v1.apply_banter(jsonb) TO pi1_memory_rpc_executor_v1;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.may_banter(uuid,uuid),
  pi1_memory_rpc_private_v1.banter_word_applies(pi1_memory_rpc_control_v1.banter_words),
  pi1_memory_rpc_private_v1.banter_latest(uuid,uuid),pi1_memory_rpc_private_v1.banter_why_not(uuid,uuid),
  pi1_memory_rpc_private_v1.banter_word_document(pi1_memory_rpc_control_v1.banter_words),
  pi1_memory_rpc_private_v1.banter_words_of(uuid,uuid),pi1_memory_rpc_private_v1.hush_of(uuid,uuid),
  pi1_memory_rpc_private_v1.hush_document(uuid,uuid) TO pi1_memory_rpc_banterer_v1;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_v1.banter_dispatch(text,jsonb,jsonb),
  pi1_memory_rpc_private_v1.run_banter(text,jsonb,jsonb) TO pi1_memory_rpc_gateway_v1;
