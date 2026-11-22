-- TEST-ONLY "moments and reactions" overlay (local surface 'moment-local.3', OUTSIDE Memory API 0.1) for a FRESH
-- synthetic PostgreSQL, applied AFTER read-, write-, recall- and tension-fixture.sql.
-- Product direction (Companion §4.6): the user's reactions are experiences too. A "moment" is something the companion
-- did (asked, suggested, joked, gave, reminded, comforted); a "reaction" is what the user actually did in response:
-- their OWN words (a user_stated memory) or the plain fact that they did not reply. Experiences, never conclusions:
-- there is NO field for "annoyed", "liked", a score or a verdict; understanding is formed later, by the model, at use.
-- Deliberately NO judgement rules here (no frequency limits, no "ask only once"); only irreversible-trust floors:
--   * a reaction in words must be the user's own words, recorded after the moment, about something they can recall;
--   * the companion's words are kept apart and never become "something you said" (not reachable through recall);
--   * "did not reply" can never be recorded once the user has replied (no false experience);
--   * nothing is silently overwritten (same id + different content = VERSION_CONFLICT);
--   * nothing is ever deleted: the moments about a memory, and the reaction it was, stay (nothing is erased).
-- NOT a migration: never paste into Supabase/production. Synthetic data only.
DO $$ BEGIN
  IF session_user <> 'pi14_admin' OR current_setting('server_version_num') <> '170011'
    OR current_setting('listen_addresses') <> ''
    OR current_setting('pi1.memory_rpc_fixture', true) IS DISTINCT FROM 'fresh-synthetic-only'
    OR to_regprocedure('pi1_memory_rpc_private_v1.recallable(uuid,uuid)') IS NULL
    OR to_regprocedure('pi1_memory_rpc_private_v1.standing(uuid,uuid)') IS NULL THEN
    RAISE EXCEPTION 'MEMORY_RPC_MOMENT_REQUIRES_FRESH_RECALL_OVERLAY';
  END IF;
END $$;
ALTER TABLE pi14_core.grants DROP CONSTRAINT grants_actions_check,
  ADD CONSTRAINT grants_actions_check CHECK (cardinality(actions)>0
    AND actions <@ ARRAY['read','search','propose','revise','review','recall','ask','moment']::text[]);

CREATE TABLE pi1_memory_rpc_control_v1.moments (
  owner_id uuid NOT NULL REFERENCES pi14_core.principals,
  moment_id uuid NOT NULL, -- Chosen by the caller: a retry with the same id and content is the same moment.
  kind text NOT NULL CHECK (kind IN ('question','suggestion','joke','gift','reminder','comfort','other')),
  text text NOT NULL CHECK (length(text) BETWEEN 1 AND 300),
  recorded_by_actor uuid NOT NULL, recorded_by_client uuid NOT NULL,
  recorded_at timestamptz(3) NOT NULL,
  PRIMARY KEY (owner_id,moment_id),
  FOREIGN KEY (owner_id,recorded_by_client) REFERENCES pi1_memory_rpc_control_v1.clients(owner_id,client_id)
);
CREATE TABLE pi1_memory_rpc_control_v1.moment_about (
  owner_id uuid NOT NULL, moment_id uuid NOT NULL, record_id uuid NOT NULL,
  PRIMARY KEY (owner_id,moment_id,record_id),
  FOREIGN KEY (owner_id,moment_id) REFERENCES pi1_memory_rpc_control_v1.moments,
  FOREIGN KEY (owner_id,record_id) REFERENCES pi14_core.items(owner_id,record_id)
);
CREATE TABLE pi1_memory_rpc_control_v1.moment_reactions (
  owner_id uuid NOT NULL, moment_id uuid NOT NULL, reaction_id uuid NOT NULL DEFAULT gen_random_uuid(),
  type text NOT NULL CHECK (type IN ('words','no_reply')),
  record_id uuid, noted_at timestamptz(3) NOT NULL,
  PRIMARY KEY (owner_id,reaction_id),
  CHECK ((type='words')=(record_id IS NOT NULL)),
  UNIQUE (owner_id,moment_id,record_id),
  FOREIGN KEY (owner_id,moment_id) REFERENCES pi1_memory_rpc_control_v1.moments,
  FOREIGN KEY (owner_id,record_id) REFERENCES pi14_core.items(owner_id,record_id)
);
CREATE UNIQUE INDEX moment_reactions_one_no_reply ON pi1_memory_rpc_control_v1.moment_reactions (owner_id,moment_id) WHERE type='no_reply';
CREATE INDEX moment_about_record ON pi1_memory_rpc_control_v1.moment_about (owner_id,record_id);

CREATE ROLE pi1_memory_rpc_momenter_v1 NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
GRANT USAGE ON SCHEMA pi14_core,pi14_private,pi14_fixture,pi16_core,pi1_memory_rpc_private_v1,pi1_memory_rpc_control_v1 TO pi1_memory_rpc_momenter_v1;
GRANT EXECUTE ON FUNCTION pi14_fixture.current_context(),pi14_private.allowed(uuid,uuid,text,text,text,text),
  pi1_memory_rpc_private_v1.client_valid(),pi1_memory_rpc_private_v1.bound_client_id(),
  pi1_memory_rpc_private_v1.recallable(uuid,uuid) TO pi1_memory_rpc_momenter_v1;
GRANT SELECT, UPDATE (data_epoch) ON pi14_core.principals TO pi1_memory_rpc_momenter_v1; -- SHARE row lock only.
CREATE POLICY rpc_momenter_owner ON pi14_core.principals FOR SELECT TO pi1_memory_rpc_momenter_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_momenter_owner_lock ON pi14_core.principals FOR UPDATE TO pi1_memory_rpc_momenter_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (false);
GRANT SELECT ON pi14_core.items,pi14_core.revisions,pi16_core.revision_metadata TO pi1_memory_rpc_momenter_v1;
CREATE POLICY rpc_momenter_items ON pi14_core.items FOR SELECT TO pi1_memory_rpc_momenter_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_momenter_revisions ON pi14_core.revisions FOR SELECT TO pi1_memory_rpc_momenter_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_momenter_metadata ON pi16_core.revision_metadata FOR SELECT TO pi1_memory_rpc_momenter_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
-- Insert-only experience tables (never deleted). No memory, revision, key or receipt table is writable here.
GRANT SELECT, INSERT ON pi1_memory_rpc_control_v1.moments,pi1_memory_rpc_control_v1.moment_about,
  pi1_memory_rpc_control_v1.moment_reactions TO pi1_memory_rpc_momenter_v1;

-- Recording moments is permitted by an explicit 'moment' Grant on the memory's scope (nobody has it by default).
CREATE FUNCTION pi1_memory_rpc_private_v1.may_note(o uuid,rid uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT coalesce((SELECT pi14_private.allowed(o,i.scope_id,'moment',i.domain,i.kind,i.sensitivity)
    FROM pi14_core.items i WHERE i.owner_id=o AND i.record_id=rid),false)
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.may_note(uuid,uuid) OWNER TO pi1_memory_rpc_momenter_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.may_note(uuid,uuid) FROM PUBLIC;

-- A moment is shown only while every memory it is about is recallable and notable; a reaction in words only while its
-- memory is recallable (a rejected reply is not used). "No reply" is a plain fact and stays.
CREATE FUNCTION pi1_memory_rpc_private_v1.moment_visible(o uuid,mid uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT EXISTS (SELECT 1 FROM pi1_memory_rpc_control_v1.moment_about a WHERE (a.owner_id,a.moment_id)=(o,mid))
    AND NOT EXISTS (SELECT 1 FROM pi1_memory_rpc_control_v1.moment_about a WHERE (a.owner_id,a.moment_id)=(o,mid)
      AND ((pi1_memory_rpc_private_v1.recallable(o,a.record_id)).basis IS NULL OR NOT pi1_memory_rpc_private_v1.may_note(o,a.record_id)))
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.moment_visible(uuid,uuid) OWNER TO pi1_memory_rpc_momenter_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.moment_visible(uuid,uuid) FROM PUBLIC;

-- Whether each memory a moment is about, and each reply in your words, is still a basis (moment-local.1): a reaction you
-- later negated ("其实那次没生气") is still told, marked negated, so it is not taken as how you feel.
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.standing(uuid,uuid) TO pi1_memory_rpc_momenter_v1;
-- ...and how each was meant (moment-local.2): a reply "那就辞职呗哈哈" you marked a joke is not how you feel.
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.tone_now(uuid,uuid) TO pi1_memory_rpc_momenter_v1;
-- ...and whose each is (moment-local.3): a moment about a guess is not about something you said.
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.source_now(uuid,uuid) TO pi1_memory_rpc_momenter_v1;
CREATE FUNCTION pi1_memory_rpc_private_v1.moment_document(o uuid,mid uuid) RETURNS jsonb
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT jsonb_build_object('moment_id',m.moment_id,'kind',m.kind,'text',m.text,
    'about_record_ids',(SELECT jsonb_agg(a.record_id ORDER BY a.record_id) FROM pi1_memory_rpc_control_v1.moment_about a
      WHERE (a.owner_id,a.moment_id)=(o,mid)),
    'about_standing',(SELECT jsonb_agg(pi1_memory_rpc_private_v1.standing(o,a.record_id) ORDER BY a.record_id)
      FROM pi1_memory_rpc_control_v1.moment_about a WHERE (a.owner_id,a.moment_id)=(o,mid)),
    'about_tone',(SELECT jsonb_agg(pi1_memory_rpc_private_v1.tone_now(o,a.record_id) ORDER BY a.record_id)
      FROM pi1_memory_rpc_control_v1.moment_about a WHERE (a.owner_id,a.moment_id)=(o,mid)),
    'about_source',(SELECT jsonb_agg(pi1_memory_rpc_private_v1.source_now(o,a.record_id) ORDER BY a.record_id)
      FROM pi1_memory_rpc_control_v1.moment_about a WHERE (a.owner_id,a.moment_id)=(o,mid)),
    'recorded_at',to_char(m.recorded_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'),
    'reactions',coalesce((SELECT jsonb_agg(jsonb_build_object('type',r.type,'record_id',r.record_id,
        'standing',CASE WHEN r.type='words' THEN pi1_memory_rpc_private_v1.standing(o,r.record_id) END,
        'tone',CASE WHEN r.type='words' THEN pi1_memory_rpc_private_v1.tone_now(o,r.record_id) END,
        'source',CASE WHEN r.type='words' THEN pi1_memory_rpc_private_v1.source_now(o,r.record_id) END,
        'noted_at',to_char(r.noted_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"')) ORDER BY r.noted_at,r.type,r.record_id)
      FROM pi1_memory_rpc_control_v1.moment_reactions r WHERE (r.owner_id,r.moment_id)=(o,mid)
        AND (r.type='no_reply' OR (pi1_memory_rpc_private_v1.recallable(o,r.record_id)).basis IS NOT NULL)),'[]'::jsonb))
  FROM pi1_memory_rpc_control_v1.moments m WHERE (m.owner_id,m.moment_id)=(o,mid)
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.moment_document(uuid,uuid) OWNER TO pi1_memory_rpc_momenter_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.moment_document(uuid,uuid) FROM PUBLIC;

-- Defense-in-depth on the trusted gateway's JSONB; the context is checked by the UNCHANGED read validator.
CREATE FUNCTION pi1_memory_rpc_private_v1.valid_moment_request(r jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog AS $$
DECLARE b jsonb:=r->'body'; x jsonb;
BEGIN
  IF pi1_memory_rpc_private_v1.keys(r,ARRAY['version','request_id','operation','context','body']) IS NOT TRUE
    OR jsonb_typeof(r->'version') IS DISTINCT FROM 'string' OR r->>'version'<>'moment-local.3'
    OR NOT pi1_memory_rpc_private_v1.uuid_value(r->'request_id')
    OR jsonb_typeof(r->'operation') IS DISTINCT FROM 'string'
    OR pi1_memory_rpc_private_v1.valid_request(jsonb_build_object('api_version','0.1','request_id',r->'request_id',
      'operation','knowledge.get','context',r->'context','body',jsonb_build_object('record_id',r->'request_id'))) IS NOT TRUE THEN
    RETURN false;
  END IF;
  CASE r->>'operation'
    WHEN 'moment.record' THEN
      IF pi1_memory_rpc_private_v1.keys(b,ARRAY['moment_id','kind','text','about_record_ids']) IS NOT TRUE
        OR NOT pi1_memory_rpc_private_v1.uuid_value(b->'moment_id')
        OR jsonb_typeof(b->'kind') IS DISTINCT FROM 'string' OR b->>'kind' NOT IN ('question','suggestion','joke','gift','reminder','comfort','other')
        OR jsonb_typeof(b->'text') IS DISTINCT FROM 'string' OR length(b->>'text') NOT BETWEEN 1 AND 300
        OR b->>'text' !~ '[^[:space:]]' OR b->>'text' ~ '[[:cntrl:]]'
        OR jsonb_typeof(b->'about_record_ids') IS DISTINCT FROM 'array' OR jsonb_array_length(b->'about_record_ids') NOT BETWEEN 1 AND 5
        OR (SELECT count(DISTINCT v) FROM jsonb_array_elements(b->'about_record_ids') v)<>jsonb_array_length(b->'about_record_ids') THEN
        RETURN false;
      END IF;
      FOR x IN SELECT * FROM jsonb_array_elements(b->'about_record_ids') LOOP
        IF NOT pi1_memory_rpc_private_v1.uuid_value(x) THEN RETURN false; END IF;
      END LOOP;
      RETURN true;
    WHEN 'moment.react' THEN
      IF pi1_memory_rpc_private_v1.keys(b,ARRAY['moment_id','reaction']) IS NOT TRUE
        OR NOT pi1_memory_rpc_private_v1.uuid_value(b->'moment_id') THEN RETURN false; END IF;
      IF b->'reaction'->>'type'='words' AND jsonb_typeof(b->'reaction'->'type')='string' THEN
        RETURN pi1_memory_rpc_private_v1.keys(b->'reaction',ARRAY['type','record_id'])
          AND pi1_memory_rpc_private_v1.uuid_value(b->'reaction'->'record_id');
      END IF;
      RETURN b->'reaction'='{"type":"no_reply"}'::jsonb;
    WHEN 'moment.list' THEN
      RETURN pi1_memory_rpc_private_v1.keys(b,ARRAY['about_record_id','kind'])
        AND (b->'about_record_id'='null'::jsonb OR pi1_memory_rpc_private_v1.uuid_value(b->'about_record_id'))
        AND (b->'kind'='null'::jsonb OR (jsonb_typeof(b->'kind')='string'
          AND b->>'kind' IN ('question','suggestion','joke','gift','reminder','comfort','other')));
    ELSE RETURN false;
  END CASE;
END $$;

CREATE FUNCTION pi1_memory_rpc_private_v1.apply_moment(p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE ctx pi14_fixture.bindings; o uuid; b jsonb:=p_request->'body'; op text:=p_request->>'operation';
  mid uuid; m pi1_memory_rpc_control_v1.moments; about uuid[]; existing uuid[]; rid uuid; cid uuid; now3 timestamptz(3);
  said record; inserted integer; out jsonb:='[]'::jsonb; f uuid;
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

  IF op='moment.list' THEN
    f:=CASE WHEN b->'about_record_id'='null'::jsonb THEN NULL ELSE (b->>'about_record_id')::uuid END;
    FOR mid IN SELECT x.moment_id FROM pi1_memory_rpc_control_v1.moments x WHERE x.owner_id=o
        AND (b->'kind'='null'::jsonb OR x.kind=b->>'kind')
        AND (f IS NULL OR EXISTS (SELECT 1 FROM pi1_memory_rpc_control_v1.moment_about a WHERE (a.owner_id,a.moment_id,a.record_id)=(o,x.moment_id,f)))
        AND pi1_memory_rpc_private_v1.moment_visible(o,x.moment_id)
      ORDER BY x.recorded_at DESC, x.moment_id LIMIT 20 LOOP
      out:=out||jsonb_build_array(pi1_memory_rpc_private_v1.moment_document(o,mid));
    END LOOP;
    RETURN jsonb_build_object('moments',out);
  END IF;

  mid:=(b->>'moment_id')::uuid;
  IF op='moment.record' THEN
    SELECT array_agg(v::uuid ORDER BY v::uuid) INTO about FROM jsonb_array_elements_text(b->'about_record_ids') v;
    FOREACH rid IN ARRAY about LOOP
      IF (pi1_memory_rpc_private_v1.recallable(o,rid)).basis IS NULL THEN RAISE EXCEPTION 'MEMORY_RPC_NOT_FOUND'; END IF;
      IF NOT pi1_memory_rpc_private_v1.may_note(o,rid) THEN RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN'; END IF;
    END LOOP;
    INSERT INTO pi1_memory_rpc_control_v1.moments VALUES (o,mid,b->>'kind',b->>'text',ctx.actor_id,cid,now3) ON CONFLICT DO NOTHING;
    GET DIAGNOSTICS inserted=ROW_COUNT;
    IF inserted=1 THEN
      INSERT INTO pi1_memory_rpc_control_v1.moment_about SELECT o,mid,x FROM unnest(about) x;
      RETURN jsonb_build_object('moment',pi1_memory_rpc_private_v1.moment_document(o,mid),'created',true);
    END IF;
    -- Same id again: the same moment only if it is the same content; never a silent overwrite.
    SELECT * INTO m FROM pi1_memory_rpc_control_v1.moments x WHERE (x.owner_id,x.moment_id)=(o,mid);
    SELECT array_agg(a.record_id ORDER BY a.record_id) INTO existing FROM pi1_memory_rpc_control_v1.moment_about a WHERE (a.owner_id,a.moment_id)=(o,mid);
    IF (m.kind,m.text)<>(b->>'kind',b->>'text') OR existing IS DISTINCT FROM about THEN RAISE EXCEPTION 'MEMORY_RPC_VERSION_CONFLICT'; END IF;
    RETURN jsonb_build_object('moment',pi1_memory_rpc_private_v1.moment_document(o,mid),'created',false);
  END IF;

  -- moment.react: reactions to one moment are decided one at a time, so "replied" and "did not reply" can never both
  -- be decided at once (an advisory lock keeps the experience tables insert-only: no UPDATE privilege for a row lock).
  PERFORM pg_advisory_xact_lock(hashtextextended('pi1_memory_rpc_moment_v1:'||o::text||':'||mid::text,0));
  SELECT * INTO m FROM pi1_memory_rpc_control_v1.moments x WHERE (x.owner_id,x.moment_id)=(o,mid);
  IF NOT FOUND OR NOT pi1_memory_rpc_private_v1.moment_visible(o,mid) THEN RAISE EXCEPTION 'MEMORY_RPC_NOT_FOUND'; END IF;
  IF b->'reaction'->>'type'='no_reply' THEN
    IF EXISTS (SELECT 1 FROM pi1_memory_rpc_control_v1.moment_reactions r WHERE (r.owner_id,r.moment_id,r.type)=(o,mid,'words')) THEN
      RAISE EXCEPTION 'MEMORY_RPC_VERSION_CONFLICT'; -- They did reply: "no reply" would be a false experience.
    END IF;
    INSERT INTO pi1_memory_rpc_control_v1.moment_reactions (owner_id,moment_id,type,record_id,noted_at)
      VALUES (o,mid,'no_reply',NULL,now3) ON CONFLICT DO NOTHING;
    GET DIAGNOSTICS inserted=ROW_COUNT;
    RETURN jsonb_build_object('moment',pi1_memory_rpc_private_v1.moment_document(o,mid),'created',inserted=1);
  END IF;
  rid:=(b->'reaction'->>'record_id')::uuid;
  IF EXISTS (SELECT 1 FROM pi1_memory_rpc_control_v1.moment_about a WHERE (a.owner_id,a.moment_id,a.record_id)=(o,mid,rid)) THEN
    RAISE EXCEPTION 'MEMORY_RPC_INVALID_REQUEST';
  END IF;
  SELECT * INTO said FROM pi1_memory_rpc_private_v1.recallable(o,rid);
  IF said.basis IS NULL THEN RAISE EXCEPTION 'MEMORY_RPC_NOT_FOUND'; END IF;
  -- The user's own words, said after the moment; the model's impression of them is not a reaction.
  IF said.basis<>'user_stated' OR said.created<m.recorded_at THEN RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN'; END IF;
  IF NOT EXISTS (SELECT 1 FROM pi1_memory_rpc_control_v1.moment_reactions r WHERE (r.owner_id,r.moment_id,r.record_id)=(o,mid,rid))
    AND (SELECT count(*) FROM pi1_memory_rpc_control_v1.moment_reactions r WHERE (r.owner_id,r.moment_id)=(o,mid))>=20 THEN
    RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN'; -- Storage bound, not a judgement rule.
  END IF;
  INSERT INTO pi1_memory_rpc_control_v1.moment_reactions (owner_id,moment_id,type,record_id,noted_at)
    VALUES (o,mid,'words',rid,now3) ON CONFLICT DO NOTHING;
  GET DIAGNOSTICS inserted=ROW_COUNT;
  RETURN jsonb_build_object('moment',pi1_memory_rpc_private_v1.moment_document(o,mid),'created',inserted=1);
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.apply_moment(jsonb) OWNER TO pi1_memory_rpc_momenter_v1;

-- Nothing about a memory is ever deleted (user decision, Companion §4.5 item 9): moments and reactions, wording included, stay even if the core's unopened
-- tombstone ran, and a memory something here refers to cannot be deleted (plain foreign keys; no cascade, no erase trigger).

CREATE FUNCTION pi1_memory_rpc_private_v1.run_moment(p_profile text,p_identity jsonb,p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE expires numeric; out jsonb; result jsonb; deleted integer; error_message text; public_code text;
BEGIN
  IF session_user<>'authenticator' OR current_setting('role',true) IS DISTINCT FROM 'pi1_memory_rpc_gateway_v1'
    OR current_setting('request.method',true) IS DISTINCT FROM 'POST'
    OR current_setting('transaction_isolation')<>'read committed' THEN RAISE EXCEPTION 'MEMORY_RPC_CALLER_REQUIRED'; END IF;
  IF p_profile IS DISTINCT FROM 'supabase-https-rpc-moment.local-0-candidate'
    OR octet_length(p_request::text)>65536 OR pi1_memory_rpc_private_v1.valid_moment_request(p_request) IS NOT TRUE THEN
    RETURN jsonb_build_object('version','moment-local.3','request_id',NULL,'operation',NULL,'status','error',
      'error',jsonb_build_object('code','INVALID_REQUEST','retryable',false));
  END IF;
  BEGIN -- Subtransaction: any known failure undoes bindings and experience changes together.
    expires:=pi1_memory_rpc_private_v1.bind_caller(p_identity,p_request->'context');
    out:=pi1_memory_rpc_private_v1.apply_moment(p_request);
    result:=jsonb_build_object('version','moment-local.3','request_id',p_request->'request_id','operation',p_request->>'operation',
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
    RETURN jsonb_build_object('version','moment-local.3','request_id',p_request->'request_id','operation',p_request->>'operation',
      'status','error','error',jsonb_build_object('code',public_code,'retryable',public_code='UNAVAILABLE'));
  END;
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.run_moment(text,jsonb,jsonb) OWNER TO pi1_memory_rpc_executor_v1;
CREATE FUNCTION pi1_memory_rpc_v1.moment_dispatch(p_profile text,p_identity jsonb,p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
  IF session_user<>'authenticator' OR current_user<>'pi1_memory_rpc_gateway_v1' THEN RAISE EXCEPTION 'MEMORY_RPC_CALLER_REQUIRED'; END IF;
  PERFORM set_config('response.headers','[{"Cache-Control":"no-store"}]',true);
  RETURN pi1_memory_rpc_private_v1.run_moment(p_profile,p_identity,p_request);
END $$;
ALTER FUNCTION pi1_memory_rpc_v1.moment_dispatch(text,jsonb,jsonb) OWNER TO pi14_owner;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.apply_moment(jsonb),pi1_memory_rpc_private_v1.run_moment(text,jsonb,jsonb),
  pi1_memory_rpc_private_v1.valid_moment_request(jsonb),pi1_memory_rpc_v1.moment_dispatch(text,jsonb,jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.valid_moment_request(jsonb),
  pi1_memory_rpc_private_v1.apply_moment(jsonb) TO pi1_memory_rpc_executor_v1;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.may_note(uuid,uuid),pi1_memory_rpc_private_v1.moment_visible(uuid,uuid),
  pi1_memory_rpc_private_v1.moment_document(uuid,uuid) TO pi1_memory_rpc_momenter_v1;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_v1.moment_dispatch(text,jsonb,jsonb),
  pi1_memory_rpc_private_v1.run_moment(text,jsonb,jsonb) TO pi1_memory_rpc_gateway_v1;
