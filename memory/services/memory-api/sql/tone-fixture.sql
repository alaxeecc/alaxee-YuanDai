-- TEST-ONLY "how you said it" overlay (local surface 'tone-local.0', OUTSIDE Memory API 0.1) for a FRESH synthetic
-- PostgreSQL, applied AFTER read-, write-, recall-, tension-, moment-, meaning-, timely- and correction-fixture.sql.
-- Product direction (user, 2026-11-17, Companion §4.5 item 5 and §4.6 item 6): jokes and things said in passing may be
-- remembered, but as what they were: "那次你开玩笑说……" or "可能是玩笑", never as fact; when unsure, keep the doubt.
-- A tone says HOW something you said was meant. It is not a negation: a joke still tells something about you (that you
-- were fed up with work, say) and stays a basis for that; it only must not be read as a plain statement of fact.
-- Trust floors (no judgement rules):
--   * only what YOU said has a tone (user_stated memories); an AI guess is not something you joked about;
--   * "it was a joke" / "I meant it" is settled only by your own words: the same memory ("哈哈开玩笑的，我要把老板炒了")
--     or words said after it, recallable, user_stated, with an explicit 'tone' Grant (nobody has it by default);
--   * the partner may only sense "maybe a joke" (no words): it stays a doubt, never becomes "a joke", and your own words
--     always outweigh it, whichever came later;
--   * a tone binds the version it was about; a later revision by you is new experience and starts plain again;
--   * a tone resting on words you rejected ("I never said that") no longer applies; the history still shows it;
--   * nothing is deleted, changed or hidden: the memory, its standing and every other overlay stay as they were; a mark
--     is never updated or deleted (changing your mind is a new mark, and all of them stay).
-- NOT a migration: never paste into Supabase/production. Synthetic data only.
DO $$ BEGIN
  IF session_user <> 'pi14_admin' OR current_setting('server_version_num') <> '170011'
    OR current_setting('listen_addresses') <> ''
    OR current_setting('pi1.memory_rpc_fixture', true) IS DISTINCT FROM 'fresh-synthetic-only'
    OR to_regprocedure('pi1_memory_rpc_private_v1.recallable(uuid,uuid)') IS NULL
    OR to_regprocedure('pi1_memory_rpc_v1.correction_dispatch(text,jsonb,jsonb)') IS NULL
    OR to_regprocedure('pi1_memory_rpc_private_v1.standing(uuid,uuid)') IS NULL
    OR to_regprocedure('pi1_memory_rpc_private_v1.tone_now(uuid,uuid)') IS NULL THEN
    RAISE EXCEPTION 'MEMORY_RPC_TONE_REQUIRES_FRESH_CORRECTION_OVERLAY';
  END IF;
END $$;
ALTER TABLE pi14_core.grants DROP CONSTRAINT grants_actions_check,
  ADD CONSTRAINT grants_actions_check CHECK (cardinality(actions)>0
    AND actions <@ ARRAY['read','search','propose','revise','review','recall','ask','moment','meaning','timely','correct','tone']::text[]);

-- One mark of how one version of something you said was meant. Append-only: never updated, never deleted.
CREATE TABLE pi1_memory_rpc_control_v1.tones (
  owner_id uuid NOT NULL REFERENCES pi14_core.principals, tone_id uuid NOT NULL, -- Chosen by the caller (retry-safe).
  about_record_id uuid NOT NULL, about_version integer NOT NULL CHECK (about_version>=1),
  tone text NOT NULL CHECK (tone IN ('joke','earnest','maybe_joke')),
  said_record_id uuid, made_at timestamptz NOT NULL, made_by_client uuid NOT NULL,
  PRIMARY KEY (owner_id,tone_id),
  CHECK ((tone='maybe_joke')=(said_record_id IS NULL)), -- Your words settle it; the partner only ever senses a doubt.
  FOREIGN KEY (owner_id,about_record_id) REFERENCES pi14_core.items(owner_id,record_id),
  FOREIGN KEY (owner_id,said_record_id) REFERENCES pi14_core.items(owner_id,record_id),
  FOREIGN KEY (owner_id,made_by_client) REFERENCES pi1_memory_rpc_control_v1.clients(owner_id,client_id)
);
CREATE INDEX tones_about ON pi1_memory_rpc_control_v1.tones (owner_id,about_record_id);

CREATE ROLE pi1_memory_rpc_toner_v1 NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
GRANT USAGE ON SCHEMA pi14_core,pi14_private,pi14_fixture,pi16_core,pi1_memory_rpc_private_v1,pi1_memory_rpc_control_v1 TO pi1_memory_rpc_toner_v1;
GRANT EXECUTE ON FUNCTION pi14_fixture.current_context(),pi14_private.allowed(uuid,uuid,text,text,text,text),
  pi1_memory_rpc_private_v1.client_valid(),pi1_memory_rpc_private_v1.bound_client_id(),
  pi1_memory_rpc_private_v1.recallable(uuid,uuid),pi1_memory_rpc_private_v1.standing(uuid,uuid) TO pi1_memory_rpc_toner_v1;
GRANT SELECT, UPDATE (data_epoch) ON pi14_core.principals TO pi1_memory_rpc_toner_v1; -- SHARE row lock only.
CREATE POLICY rpc_toner_owner ON pi14_core.principals FOR SELECT TO pi1_memory_rpc_toner_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_toner_owner_lock ON pi14_core.principals FOR UPDATE TO pi1_memory_rpc_toner_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (false);
GRANT SELECT ON pi14_core.items,pi14_core.revisions,pi16_core.revision_metadata TO pi1_memory_rpc_toner_v1;
CREATE POLICY rpc_toner_items ON pi14_core.items FOR SELECT TO pi1_memory_rpc_toner_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_toner_revisions ON pi14_core.revisions FOR SELECT TO pi1_memory_rpc_toner_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_toner_metadata ON pi16_core.revision_metadata FOR SELECT TO pi1_memory_rpc_toner_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
-- The ONLY table this role may change, and only by adding: no UPDATE, no DELETE.
GRANT SELECT, INSERT ON pi1_memory_rpc_control_v1.tones TO pi1_memory_rpc_toner_v1;

-- Marking or reading how something was meant is permitted by an explicit 'tone' Grant (nobody has it by default).
CREATE FUNCTION pi1_memory_rpc_private_v1.may_tone(o uuid,rid uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT coalesce((SELECT pi14_private.allowed(o,i.scope_id,'tone',i.domain,i.kind,i.sensitivity)
    FROM pi14_core.items i WHERE i.owner_id=o AND i.record_id=rid),false)
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.may_tone(uuid,uuid) OWNER TO pi1_memory_rpc_toner_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.may_tone(uuid,uuid) FROM PUBLIC;

-- Something you said, remembered now, with the Grant: its creation time, or an error.
CREATE FUNCTION pi1_memory_rpc_private_v1.your_words(o uuid,rid uuid) RETURNS timestamptz
LANGUAGE plpgsql STABLE SET search_path=pg_catalog AS $$
DECLARE rc record;
BEGIN
  SELECT * INTO rc FROM pi1_memory_rpc_private_v1.recallable(o,rid);
  IF NOT FOUND OR rc.basis IS NULL THEN RAISE EXCEPTION 'MEMORY_RPC_NOT_FOUND'; END IF;
  IF rc.basis<>'user_stated' OR NOT pi1_memory_rpc_private_v1.may_tone(o,rid) THEN RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN'; END IF;
  RETURN rc.created;
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.your_words(uuid,uuid) OWNER TO pi1_memory_rpc_toner_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.your_words(uuid,uuid) FROM PUBLIC;

-- Does this mark still apply? About the memory's CURRENT version, and not resting on words you rejected.
CREATE FUNCTION pi1_memory_rpc_private_v1.tone_applies(t pi1_memory_rpc_control_v1.tones) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT EXISTS (SELECT 1 FROM pi14_core.items i WHERE (i.owner_id,i.record_id)=(t.owner_id,t.about_record_id)
      AND i.current_version=t.about_version)
    AND NOT EXISTS (SELECT 1 FROM pi14_core.items i WHERE (i.owner_id,i.record_id)=(t.owner_id,t.said_record_id)
      AND i.lifecycle_state='rejected')
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.tone_applies(pi1_memory_rpc_control_v1.tones) OWNER TO pi1_memory_rpc_toner_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.tone_applies(pi1_memory_rpc_control_v1.tones) FROM PUBLIC;

-- How it was meant, now: your latest applying words decide (joke / earnest); without them, an applying partner sense is
-- only "maybe a joke"; otherwise plain. Ordered as shown (millisecond, then id), so the device can check it.
-- Replaces the recall overlay's stub in place (the five surfaces keep their EXECUTE), so every memory handed out carries
-- it. Told WITHOUT the 'tone' Grant: hiding it would let a joke be taken as plain fact. 'tone' still gates marking and
-- reading the whole story (tone.of). Only memories those surfaces may hand out are asked about.
CREATE OR REPLACE FUNCTION pi1_memory_rpc_private_v1.tone_now(o uuid,rid uuid) RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog AS $$
  SELECT coalesce(
    (SELECT t.tone FROM pi1_memory_rpc_control_v1.tones t WHERE (t.owner_id,t.about_record_id)=(o,rid)
      AND t.said_record_id IS NOT NULL AND pi1_memory_rpc_private_v1.tone_applies(t)
      ORDER BY date_trunc('milliseconds',t.made_at) DESC,t.tone_id DESC LIMIT 1),
    (SELECT 'maybe_joke' WHERE EXISTS (SELECT 1 FROM pi1_memory_rpc_control_v1.tones t WHERE (t.owner_id,t.about_record_id)=(o,rid)
      AND t.said_record_id IS NULL AND pi1_memory_rpc_private_v1.tone_applies(t))),
    'plain')
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.tone_now(uuid,uuid) OWNER TO pi1_memory_rpc_toner_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.tone_now(uuid,uuid) FROM PUBLIC;

CREATE FUNCTION pi1_memory_rpc_private_v1.tone_document(t pi1_memory_rpc_control_v1.tones) RETURNS jsonb
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT jsonb_build_object('tone_id',t.tone_id,'about_record_id',t.about_record_id,'about_version',t.about_version,
    'tone',t.tone,'by',CASE WHEN t.said_record_id IS NULL THEN 'partner' ELSE 'you' END,
    -- Words the caller cannot recall now (rejected, out of scope) are not pointed to.
    'said_record_id',CASE WHEN t.said_record_id IS NOT NULL
      AND (pi1_memory_rpc_private_v1.recallable(t.owner_id,t.said_record_id)).basis IS NOT NULL THEN t.said_record_id END,
    'applies',pi1_memory_rpc_private_v1.tone_applies(t),
    'made_at',to_char(t.made_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'))
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.tone_document(pi1_memory_rpc_control_v1.tones) OWNER TO pi1_memory_rpc_toner_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.tone_document(pi1_memory_rpc_control_v1.tones) FROM PUBLIC;

-- Defense-in-depth on the trusted gateway's JSONB; the context is checked by the UNCHANGED read validator.
CREATE FUNCTION pi1_memory_rpc_private_v1.valid_tone_request(r jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog AS $$
DECLARE b jsonb:=r->'body';
BEGIN
  IF pi1_memory_rpc_private_v1.keys(r,ARRAY['version','request_id','operation','context','body']) IS NOT TRUE
    OR jsonb_typeof(r->'version') IS DISTINCT FROM 'string' OR r->>'version'<>'tone-local.0'
    OR NOT pi1_memory_rpc_private_v1.uuid_value(r->'request_id')
    OR jsonb_typeof(r->'operation') IS DISTINCT FROM 'string'
    OR jsonb_typeof(b) IS DISTINCT FROM 'object'
    OR pi1_memory_rpc_private_v1.valid_request(jsonb_build_object('api_version','0.1','request_id',r->'request_id',
      'operation','knowledge.get','context',r->'context','body',jsonb_build_object('record_id',r->'request_id'))) IS NOT TRUE THEN
    RETURN false;
  END IF;
  CASE r->>'operation'
    WHEN 'tone.mark' THEN
      RETURN pi1_memory_rpc_private_v1.keys(b,ARRAY['tone_id','about_record_id','version','tone','said_record_id'])
        AND pi1_memory_rpc_private_v1.uuid_value(b->'tone_id') AND pi1_memory_rpc_private_v1.uuid_value(b->'about_record_id')
        AND jsonb_typeof(b->'version')='number' AND (b->>'version') ~ '^[1-9][0-9]{0,8}$'
        AND jsonb_typeof(b->'tone')='string' AND b->>'tone' IN ('joke','earnest','maybe_joke')
        AND CASE WHEN b->>'tone'='maybe_joke' THEN jsonb_typeof(b->'said_record_id')='null'
          ELSE pi1_memory_rpc_private_v1.uuid_value(b->'said_record_id') END;
    WHEN 'tone.of' THEN
      RETURN pi1_memory_rpc_private_v1.keys(b,ARRAY['record_ids']) AND jsonb_typeof(b->'record_ids')='array'
        AND jsonb_array_length(b->'record_ids') BETWEEN 1 AND 20
        AND NOT EXISTS (SELECT 1 FROM jsonb_array_elements(b->'record_ids') e WHERE NOT pi1_memory_rpc_private_v1.uuid_value(e))
        AND (SELECT count(DISTINCT e) FROM jsonb_array_elements(b->'record_ids') e)=jsonb_array_length(b->'record_ids');
    ELSE RETURN false;
  END CASE;
END $$;

CREATE FUNCTION pi1_memory_rpc_private_v1.apply_tone(p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE ctx pi14_fixture.bindings; o uuid; b jsonb:=p_request->'body'; cid uuid; rid uuid; wid uuid; rc record;
  said_at timestamptz; created boolean; t pi1_memory_rpc_control_v1.tones; result jsonb:='[]'::jsonb; e jsonb;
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

  IF p_request->>'operation'='tone.mark' THEN
    rid:=(b->>'about_record_id')::uuid;
    -- Only something you said, remembered now, has a tone.
    SELECT * INTO rc FROM pi1_memory_rpc_private_v1.recallable(o,rid);
    IF NOT FOUND OR rc.basis IS NULL THEN RAISE EXCEPTION 'MEMORY_RPC_NOT_FOUND'; END IF;
    IF rc.basis<>'user_stated' OR NOT pi1_memory_rpc_private_v1.may_tone(o,rid) THEN RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN'; END IF;
    IF (SELECT i.current_version FROM pi14_core.items i WHERE (i.owner_id,i.record_id)=(o,rid)) IS DISTINCT FROM (b->>'version')::integer THEN
      RAISE EXCEPTION 'MEMORY_RPC_VERSION_CONFLICT'; -- The memory changed since it was read: that is not what was meant.
    END IF;
    IF b->>'tone'<>'maybe_joke' THEN
      wid:=(b->>'said_record_id')::uuid;
      said_at:=pi1_memory_rpc_private_v1.your_words(o,wid);
      -- The same words ("哈哈开玩笑的……"), or words said after THIS version was said; earlier words never decide what
      -- later words meant (a revision is new experience).
      IF wid<>rid AND said_at<=(SELECT m.updated_at FROM pi14_core.items i JOIN pi16_core.revision_metadata m
          ON (i.owner_id,i.record_id,i.current_version,i.current_revision_id)=(m.owner_id,m.record_id,m.version,m.revision_id)
          WHERE (i.owner_id,i.record_id)=(o,rid)) THEN
        RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN';
      END IF;
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended('pi1_memory_rpc_toner_v1:'||o::text||':'||rid::text,0));
    SELECT * INTO t FROM pi1_memory_rpc_control_v1.tones x WHERE (x.owner_id,x.tone_id)=(o,(b->>'tone_id')::uuid);
    IF FOUND THEN
      -- The same mark again: the same answer. Different content under the same id is never silently replaced.
      IF (t.about_record_id,t.about_version,t.tone,t.said_record_id) IS DISTINCT FROM (rid,(b->>'version')::integer,b->>'tone',wid) THEN
        RAISE EXCEPTION 'MEMORY_RPC_VERSION_CONFLICT';
      END IF;
      created:=false;
    ELSE
      IF (SELECT count(*) FROM pi1_memory_rpc_control_v1.tones x WHERE (x.owner_id,x.about_record_id)=(o,rid))>=20 THEN
        RAISE EXCEPTION 'MEMORY_RPC_VERSION_CONFLICT'; -- Storage bound: at most 20 marks per memory.
      END IF;
      INSERT INTO pi1_memory_rpc_control_v1.tones VALUES (o,(b->>'tone_id')::uuid,rid,(b->>'version')::integer,b->>'tone',wid,
        clock_timestamp(),cid) RETURNING * INTO t;
      created:=true;
    END IF;
    RETURN jsonb_build_object('mark',pi1_memory_rpc_private_v1.tone_document(t),'created',created);
  END IF;

  -- tone.of: how each was meant, with whether it is still a basis and every mark, in the order asked. A read.
  FOR e IN SELECT x FROM jsonb_array_elements(b->'record_ids') x LOOP
    rid:=(e#>>'{}')::uuid;
    SELECT * INTO rc FROM pi1_memory_rpc_private_v1.recallable(o,rid);
    IF NOT FOUND OR rc.basis IS NULL OR NOT pi1_memory_rpc_private_v1.may_tone(o,rid) THEN RAISE EXCEPTION 'MEMORY_RPC_NOT_FOUND'; END IF;
    result:=result||jsonb_build_array(jsonb_build_object('record_id',rid,
      'version',(SELECT i.current_version::integer FROM pi14_core.items i WHERE (i.owner_id,i.record_id)=(o,rid)),
      'standing',pi1_memory_rpc_private_v1.standing(o,rid),'tone',pi1_memory_rpc_private_v1.tone_now(o,rid),
      'marks',(SELECT coalesce(jsonb_agg(pi1_memory_rpc_private_v1.tone_document(x) ORDER BY date_trunc('milliseconds',x.made_at),x.tone_id),'[]'::jsonb)
        FROM pi1_memory_rpc_control_v1.tones x WHERE (x.owner_id,x.about_record_id)=(o,rid))));
  END LOOP;
  RETURN jsonb_build_object('records',result);
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.apply_tone(jsonb) OWNER TO pi1_memory_rpc_toner_v1;

CREATE FUNCTION pi1_memory_rpc_private_v1.run_tone(p_profile text,p_identity jsonb,p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE expires numeric; out jsonb; result jsonb; deleted integer; error_message text; public_code text;
BEGIN
  IF session_user<>'authenticator' OR current_setting('role',true) IS DISTINCT FROM 'pi1_memory_rpc_gateway_v1'
    OR current_setting('request.method',true) IS DISTINCT FROM 'POST'
    OR current_setting('transaction_isolation')<>'read committed' THEN RAISE EXCEPTION 'MEMORY_RPC_CALLER_REQUIRED'; END IF;
  IF p_profile IS DISTINCT FROM 'supabase-https-rpc-tone.local-0-candidate'
    OR octet_length(p_request::text)>65536 OR pi1_memory_rpc_private_v1.valid_tone_request(p_request) IS NOT TRUE THEN
    RETURN jsonb_build_object('version','tone-local.0','request_id',NULL,'operation',NULL,'status','error',
      'error',jsonb_build_object('code','INVALID_REQUEST','retryable',false));
  END IF;
  BEGIN -- Subtransaction: any known failure undoes bindings and changes together.
    expires:=pi1_memory_rpc_private_v1.bind_caller(p_identity,p_request->'context');
    out:=pi1_memory_rpc_private_v1.apply_tone(p_request);
    result:=jsonb_build_object('version','tone-local.0','request_id',p_request->'request_id','operation',p_request->>'operation',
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
    RETURN jsonb_build_object('version','tone-local.0','request_id',p_request->'request_id','operation',p_request->>'operation',
      'status','error','error',jsonb_build_object('code',public_code,'retryable',public_code='UNAVAILABLE'));
  END;
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.run_tone(text,jsonb,jsonb) OWNER TO pi1_memory_rpc_executor_v1;
CREATE FUNCTION pi1_memory_rpc_v1.tone_dispatch(p_profile text,p_identity jsonb,p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
  IF session_user<>'authenticator' OR current_user<>'pi1_memory_rpc_gateway_v1' THEN RAISE EXCEPTION 'MEMORY_RPC_CALLER_REQUIRED'; END IF;
  PERFORM set_config('response.headers','[{"Cache-Control":"no-store"}]',true);
  RETURN pi1_memory_rpc_private_v1.run_tone(p_profile,p_identity,p_request);
END $$;
ALTER FUNCTION pi1_memory_rpc_v1.tone_dispatch(text,jsonb,jsonb) OWNER TO pi14_owner;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.apply_tone(jsonb),pi1_memory_rpc_private_v1.run_tone(text,jsonb,jsonb),
  pi1_memory_rpc_private_v1.valid_tone_request(jsonb),pi1_memory_rpc_v1.tone_dispatch(text,jsonb,jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.valid_tone_request(jsonb),
  pi1_memory_rpc_private_v1.apply_tone(jsonb) TO pi1_memory_rpc_executor_v1;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.may_tone(uuid,uuid),pi1_memory_rpc_private_v1.your_words(uuid,uuid),
  pi1_memory_rpc_private_v1.tone_applies(pi1_memory_rpc_control_v1.tones),pi1_memory_rpc_private_v1.tone_now(uuid,uuid),
  pi1_memory_rpc_private_v1.tone_document(pi1_memory_rpc_control_v1.tones) TO pi1_memory_rpc_toner_v1;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_v1.tone_dispatch(text,jsonb,jsonb),
  pi1_memory_rpc_private_v1.run_tone(text,jsonb,jsonb) TO pi1_memory_rpc_gateway_v1;
