-- TEST-ONLY "hearing a dislike in a complaint" overlay (local surface 'dislike-local.0', OUTSIDE Memory API 0.1)
-- for a FRESH synthetic PostgreSQL, applied AFTER read-, write-, recall-, tension-, moment-, meaning-, timely-,
-- correction- and tone-fixture.sql.
-- Product direction (user, 2026-11-17, Companion §4.6 items 1-2): you say "这家外卖味道一般" or "这个东西太难用了", and it
-- knows you probably don't like it. Your complaint is already kept as your own words (an experience). The partner's
-- understanding "你可能不喜欢这家外卖" is its GUESS: proposed through the unchanged write path as an inferred preference, so
-- it stays pending until you confirm it (Companion §4.5: confirmation is only for AI inferences). This overlay adds the
-- one thing missing: which of YOUR words a guess was heard from, and whether it still has footing. Lines kept (trust,
-- not judgement):
--   * a guess is never your words: only inferred guesses are noted here, and they are never told as something you said;
--   * a guess is heard only from your own words (user_stated, remembered now, with an explicit 'dislike' Grant, nobody
--     has it by default); another guess is not footing, and nothing can be cited that you did not say;
--   * a complaint said as a joke ("难吃死了哈哈"), sensed as maybe a joke, or negated by you no longer holds; a guess with
--     no complaint that holds has no footing (why_not 'no_footing'), and is still shown;
--   * a guess you rejected ("没有啊，我挺喜欢的") is negated: shown, never a basis, and gets no new footing; the same once
--     your own words negated it, in review or not (`guess_from_chat`);
--   * footing belongs to what the guess SAYS: confirming or rejecting it keeps its footing, but if the partner rewrites
--     the guess ("可能不喜欢这家外卖" -> "可能不喜欢重口味"), the old footing does not carry over by itself;
--   * nothing is deleted, changed or hidden: notes are only ever added; no memory or other overlay is touched.
-- Whether to act on a pending guess, how softly, and whether to ask ("you didn't like that place, right?") is the model's
-- judgement; there is no "remind", "confirm by" or frequency here.
-- NOT a migration: never paste into Supabase/production. Synthetic data only.
DO $$ BEGIN
  IF session_user <> 'pi14_admin' OR current_setting('server_version_num') <> '170011'
    OR current_setting('listen_addresses') <> ''
    OR current_setting('pi1.memory_rpc_fixture', true) IS DISTINCT FROM 'fresh-synthetic-only'
    OR to_regprocedure('pi1_memory_rpc_private_v1.recallable(uuid,uuid)') IS NULL
    OR to_regprocedure('pi1_memory_rpc_private_v1.standing(uuid,uuid)') IS NULL
    OR to_regprocedure('pi1_memory_rpc_v1.tone_dispatch(text,jsonb,jsonb)') IS NULL THEN
    RAISE EXCEPTION 'MEMORY_RPC_DISLIKE_REQUIRES_FRESH_TONE_OVERLAY';
  END IF;
END $$;
ALTER TABLE pi14_core.grants DROP CONSTRAINT grants_actions_check,
  ADD CONSTRAINT grants_actions_check CHECK (cardinality(actions)>0
    AND actions <@ ARRAY['read','search','propose','revise','review','recall','ask','moment','meaning','timely','correct','tone',
      'banter','prefer','dislike']::text[]);

-- "I heard this guess from these words of yours." Append-only: never updated, never deleted.
CREATE TABLE pi1_memory_rpc_control_v1.dislike_notes (
  owner_id uuid NOT NULL REFERENCES pi14_core.principals, note_id uuid NOT NULL, -- Chosen by the caller (retry-safe).
  guess_record_id uuid NOT NULL, guess_version integer NOT NULL CHECK (guess_version>=1),
  from_record_id uuid NOT NULL, made_at timestamptz NOT NULL, made_by_client uuid NOT NULL,
  PRIMARY KEY (owner_id,note_id),
  UNIQUE (owner_id,guess_record_id,guess_version,from_record_id),
  CHECK (guess_record_id<>from_record_id),
  FOREIGN KEY (owner_id,guess_record_id) REFERENCES pi14_core.items(owner_id,record_id),
  FOREIGN KEY (owner_id,from_record_id) REFERENCES pi14_core.items(owner_id,record_id),
  FOREIGN KEY (owner_id,made_by_client) REFERENCES pi1_memory_rpc_control_v1.clients(owner_id,client_id)
);

CREATE ROLE pi1_memory_rpc_disliker_v1 NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
GRANT USAGE ON SCHEMA pi14_core,pi14_private,pi14_fixture,pi16_core,pi1_memory_rpc_private_v1,pi1_memory_rpc_control_v1 TO pi1_memory_rpc_disliker_v1;
GRANT EXECUTE ON FUNCTION pi14_fixture.current_context(),pi14_private.allowed(uuid,uuid,text,text,text,text),
  pi1_memory_rpc_private_v1.client_valid(),pi1_memory_rpc_private_v1.bound_client_id(),
  pi1_memory_rpc_private_v1.recallable(uuid,uuid),pi1_memory_rpc_private_v1.standing(uuid,uuid),
  pi1_memory_rpc_private_v1.tone_now(uuid,uuid) TO pi1_memory_rpc_disliker_v1;
GRANT SELECT, UPDATE (data_epoch) ON pi14_core.principals TO pi1_memory_rpc_disliker_v1; -- SHARE row lock only.
CREATE POLICY rpc_disliker_owner ON pi14_core.principals FOR SELECT TO pi1_memory_rpc_disliker_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_disliker_owner_lock ON pi14_core.principals FOR UPDATE TO pi1_memory_rpc_disliker_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (false);
GRANT SELECT ON pi14_core.items,pi14_core.revisions,pi16_core.revision_metadata TO pi1_memory_rpc_disliker_v1;
CREATE POLICY rpc_disliker_items ON pi14_core.items FOR SELECT TO pi1_memory_rpc_disliker_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_disliker_revisions ON pi14_core.revisions FOR SELECT TO pi1_memory_rpc_disliker_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_disliker_metadata ON pi16_core.revision_metadata FOR SELECT TO pi1_memory_rpc_disliker_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
-- The ONLY table this role may change, and only by adding: no UPDATE, no DELETE.
GRANT SELECT, INSERT ON pi1_memory_rpc_control_v1.dislike_notes TO pi1_memory_rpc_disliker_v1;

-- Noting and listing are permitted by an explicit 'dislike' Grant (nobody has it by default), per memory scope/domain/kind.
CREATE FUNCTION pi1_memory_rpc_private_v1.may_dislike(o uuid,rid uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT coalesce((SELECT pi14_private.allowed(o,i.scope_id,'dislike',i.domain,i.kind,i.sensitivity)
    FROM pi14_core.items i WHERE i.owner_id=o AND i.record_id=rid),false)
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.may_dislike(uuid,uuid) OWNER TO pi1_memory_rpc_disliker_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.may_dislike(uuid,uuid) FROM PUBLIC;

-- A guess of the partner's about your taste: own, kind 'preference', its current version claimed 'inferred', readable,
-- with the Grant; pending (candidate), confirmed (active) or rejected. Nothing at all otherwise.
CREATE FUNCTION pi1_memory_rpc_private_v1.dislike_guess(o uuid,rid uuid,OUT record_id uuid,OUT version integer,
  OUT review text,OUT guessed_at timestamptz,OUT at timestamptz) RETURNS record
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT i.record_id,i.current_version::integer,
    CASE i.lifecycle_state WHEN 'candidate' THEN 'pending' WHEN 'active' THEN 'confirmed' ELSE 'rejected' END,
    m.created_at,date_trunc('milliseconds',m.updated_at)
  FROM pi14_core.items i
    JOIN pi14_core.revisions r ON (i.owner_id,i.record_id,i.current_version,i.current_revision_id)=(r.owner_id,r.record_id,r.version,r.revision_id)
    JOIN pi16_core.revision_metadata m ON (i.owner_id,i.record_id,i.current_version,i.current_revision_id)=(m.owner_id,m.record_id,m.version,m.revision_id)
  WHERE i.owner_id=o AND i.record_id=rid AND i.kind='preference' AND r.assertion_basis='inferred'
    AND i.lifecycle_state IN ('candidate','active','rejected')
    AND pi14_private.allowed(o,i.scope_id,'read',i.domain,i.kind,i.sensitivity)
    AND pi1_memory_rpc_private_v1.may_dislike(o,i.record_id)
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.dislike_guess(uuid,uuid) OWNER TO pi1_memory_rpc_disliker_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.dislike_guess(uuid,uuid) FROM PUBLIC;

-- Does a note made on version ver still speak about this guess? Yes while the guess says the same thing (a review makes
-- a new version with the same content); no once the partner has rewritten it.
CREATE FUNCTION pi1_memory_rpc_private_v1.dislike_same_guess(o uuid,gid uuid,ver integer) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT EXISTS (SELECT 1 FROM pi14_core.items i
    JOIN pi14_core.revisions c ON (i.owner_id,i.record_id,i.current_version,i.current_revision_id)=(c.owner_id,c.record_id,c.version,c.revision_id)
    JOIN pi14_core.revisions v ON (v.owner_id,v.record_id,v.version)=(i.owner_id,i.record_id,ver)
    WHERE (i.owner_id,i.record_id)=(o,gid)
      AND (v.domain,v.kind,v.title,v.payload,v.scope_id) IS NOT DISTINCT FROM (c.domain,c.kind,c.title,c.payload,c.scope_id))
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.dislike_same_guess(uuid,uuid,integer) OWNER TO pi1_memory_rpc_disliker_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.dislike_same_guess(uuid,uuid,integer) FROM PUBLIC;

-- The words a guess was heard from (while it says the same thing), as you can recall them now, each once, oldest said
-- first; each says whether it still holds (not negated, not a joke, not maybe a joke).
CREATE FUNCTION pi1_memory_rpc_private_v1.dislike_from(o uuid,gid uuid) RETURNS jsonb
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT coalesce(jsonb_agg(jsonb_build_object('record_id',x.rid,
      'said_at',to_char(x.said AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'),'standing',x.standing,'tone',x.tone,
      'holds',x.standing='basis' AND x.tone IN ('plain','earnest')) ORDER BY x.said,x.rid),'[]'::jsonb)
  FROM (SELECT f.rid,date_trunc('milliseconds',rc.created) AS said,
      pi1_memory_rpc_private_v1.standing(o,f.rid) AS standing,pi1_memory_rpc_private_v1.tone_now(o,f.rid) AS tone
    FROM (SELECT DISTINCT n.from_record_id AS rid FROM pi1_memory_rpc_control_v1.dislike_notes n
        WHERE (n.owner_id,n.guess_record_id)=(o,gid) AND pi1_memory_rpc_private_v1.dislike_same_guess(o,gid,n.guess_version)) f
      CROSS JOIN LATERAL pi1_memory_rpc_private_v1.recallable(o,f.rid) rc
    WHERE rc.basis='user_stated' AND pi1_memory_rpc_private_v1.may_dislike(o,f.rid)) x
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.dislike_from(uuid,uuid) OWNER TO pi1_memory_rpc_disliker_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.dislike_from(uuid,uuid) FROM PUBLIC;

CREATE FUNCTION pi1_memory_rpc_private_v1.dislike_note_document(n pi1_memory_rpc_control_v1.dislike_notes) RETURNS jsonb
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT jsonb_build_object('note_id',n.note_id,'guess_record_id',n.guess_record_id,'guess_version',n.guess_version,
    'from_record_id',n.from_record_id,'made_at',to_char(n.made_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'))
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.dislike_note_document(pi1_memory_rpc_control_v1.dislike_notes) OWNER TO pi1_memory_rpc_disliker_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.dislike_note_document(pi1_memory_rpc_control_v1.dislike_notes) FROM PUBLIC;

-- Defense-in-depth on the trusted gateway's JSONB; the context is checked by the UNCHANGED read validator.
CREATE FUNCTION pi1_memory_rpc_private_v1.valid_dislike_request(r jsonb) RETURNS boolean
LANGUAGE plpgsql STABLE SET search_path=pg_catalog AS $$
DECLARE b jsonb:=r->'body'; a jsonb:=r->'body'->'after';
BEGIN
  IF pi1_memory_rpc_private_v1.keys(r,ARRAY['version','request_id','operation','context','body']) IS NOT TRUE
    OR jsonb_typeof(r->'version') IS DISTINCT FROM 'string' OR r->>'version'<>'dislike-local.0'
    OR NOT pi1_memory_rpc_private_v1.uuid_value(r->'request_id')
    OR jsonb_typeof(r->'operation') IS DISTINCT FROM 'string'
    OR jsonb_typeof(b) IS DISTINCT FROM 'object'
    OR pi1_memory_rpc_private_v1.valid_request(jsonb_build_object('api_version','0.1','request_id',r->'request_id',
      'operation','knowledge.get','context',r->'context','body',jsonb_build_object('record_id',r->'request_id'))) IS NOT TRUE THEN
    RETURN false;
  END IF;
  CASE r->>'operation'
    WHEN 'dislike.note' THEN
      RETURN pi1_memory_rpc_private_v1.keys(b,ARRAY['note_id','guess_record_id','version','from_record_id']) IS TRUE
        AND pi1_memory_rpc_private_v1.uuid_value(b->'note_id') AND pi1_memory_rpc_private_v1.uuid_value(b->'guess_record_id')
        AND pi1_memory_rpc_private_v1.uuid_value(b->'from_record_id')
        AND jsonb_typeof(b->'version')='number' AND (b->>'version') ~ '^[1-9][0-9]{0,8}$';
    WHEN 'dislike.list' THEN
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
    ELSE RETURN false;
  END CASE;
EXCEPTION WHEN OTHERS THEN RETURN false;
END $$;

CREATE FUNCTION pi1_memory_rpc_private_v1.apply_dislike(p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE ctx pi14_fixture.bindings; o uuid; b jsonb:=p_request->'body'; cid uuid; g record; said record; n pi1_memory_rpc_control_v1.dislike_notes;
  created boolean; lim integer; after_at timestamptz; after_id uuid; x record; standing text; footing jsonb; why text;
  result jsonb:='[]'::jsonb; k integer:=0; more boolean:=false; last_at text; last_id uuid;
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

  IF p_request->>'operation'='dislike.note' THEN
    SELECT * INTO g FROM pi1_memory_rpc_private_v1.dislike_guess(o,(b->>'guess_record_id')::uuid);
    IF g.record_id IS NULL THEN RAISE EXCEPTION 'MEMORY_RPC_NOT_FOUND'; END IF;
    -- You said no -- in review, or in your own words since ("不是", `guess_from_chat`): no new footing for it.
    IF g.review='rejected' OR pi1_memory_rpc_private_v1.standing(o,g.record_id)='negated' THEN RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN'; END IF;
    -- Only your own words, remembered now, with the Grant; never another guess.
    SELECT * INTO said FROM pi1_memory_rpc_private_v1.recallable(o,(b->>'from_record_id')::uuid);
    IF NOT FOUND OR said.basis IS NULL THEN RAISE EXCEPTION 'MEMORY_RPC_NOT_FOUND'; END IF;
    IF said.basis<>'user_stated' OR NOT pi1_memory_rpc_private_v1.may_dislike(o,(b->>'from_record_id')::uuid) THEN
      RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended('pi1_memory_rpc_disliker_v1:'||o::text||':'||g.record_id::text,0));
    SELECT * INTO n FROM pi1_memory_rpc_control_v1.dislike_notes y WHERE (y.owner_id,y.note_id)=(o,(b->>'note_id')::uuid);
    IF FOUND THEN
      -- The same note again: the same answer. Different content under the same id is never silently replaced.
      IF (n.guess_record_id,n.guess_version,n.from_record_id) IS DISTINCT FROM
        (g.record_id,(b->>'version')::integer,(b->>'from_record_id')::uuid) THEN RAISE EXCEPTION 'MEMORY_RPC_VERSION_CONFLICT'; END IF;
      created:=false;
    ELSE
      IF g.version<>(b->>'version')::integer THEN RAISE EXCEPTION 'MEMORY_RPC_VERSION_CONFLICT'; END IF; -- About THIS guess.
      IF EXISTS (SELECT 1 FROM pi1_memory_rpc_control_v1.dislike_notes y
          WHERE (y.owner_id,y.guess_record_id,y.from_record_id)=(o,g.record_id,(b->>'from_record_id')::uuid)
            AND pi1_memory_rpc_private_v1.dislike_same_guess(o,g.record_id,y.guess_version))
        OR (SELECT count(*) FROM pi1_memory_rpc_control_v1.dislike_notes y WHERE (y.owner_id,y.guess_record_id)=(o,g.record_id))>=20 THEN
        RAISE EXCEPTION 'MEMORY_RPC_VERSION_CONFLICT'; -- Already noted; or the storage bound (20 per guess) is reached.
      END IF;
      INSERT INTO pi1_memory_rpc_control_v1.dislike_notes
        VALUES (o,(b->>'note_id')::uuid,g.record_id,g.version,(b->>'from_record_id')::uuid,clock_timestamp(),cid) RETURNING * INTO n;
      created:=true;
    END IF;
    RETURN jsonb_build_object('note',pi1_memory_rpc_private_v1.dislike_note_document(n),'created',created);
  END IF;

  -- dislike.list: every noted guess you may see, newest first, with what it was heard from and whether it has footing.
  lim:=(b->>'limit')::integer;
  IF jsonb_typeof(b->'after')='object' THEN
    after_at:=(b->'after'->>'updated_at')::timestamptz; after_id:=(b->'after'->>'record_id')::uuid;
  END IF;
  FOR x IN SELECT d.* FROM (SELECT DISTINCT y.guess_record_id FROM pi1_memory_rpc_control_v1.dislike_notes y WHERE y.owner_id=o) e
      CROSS JOIN LATERAL pi1_memory_rpc_private_v1.dislike_guess(o,e.guess_record_id) d
      WHERE d.record_id IS NOT NULL AND (after_id IS NULL OR (d.at,d.record_id)<(after_at,after_id))
      ORDER BY d.at DESC, d.record_id DESC LIMIT lim+1 LOOP
    k:=k+1;
    IF k>lim THEN more:=true; EXIT; END IF;
    standing:=CASE WHEN x.review='rejected' OR pi1_memory_rpc_private_v1.standing(o,x.record_id)='negated' THEN 'negated' ELSE 'basis' END;
    footing:=pi1_memory_rpc_private_v1.dislike_from(o,x.record_id);
    why:=CASE WHEN standing='negated' THEN 'negated'
      WHEN NOT jsonb_path_exists(footing,'$[*] ? (@.holds == true)') THEN 'no_footing' END;
    last_at:=to_char(x.at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'); last_id:=x.record_id;
    result:=result||jsonb_build_array(jsonb_build_object('record_id',x.record_id,'version',x.version,
      'guessed_at',to_char(x.guessed_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'),'updated_at',last_at,
      'review',x.review,'standing',standing,'from',footing,'why_not',why));
  END LOOP;
  RETURN jsonb_build_object('guesses',result,
    'next',CASE WHEN more THEN jsonb_build_object('updated_at',last_at,'record_id',last_id) END);
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.apply_dislike(jsonb) OWNER TO pi1_memory_rpc_disliker_v1;

CREATE FUNCTION pi1_memory_rpc_private_v1.run_dislike(p_profile text,p_identity jsonb,p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE expires numeric; out jsonb; result jsonb; deleted integer; error_message text; public_code text;
BEGIN
  IF session_user<>'authenticator' OR current_setting('role',true) IS DISTINCT FROM 'pi1_memory_rpc_gateway_v1'
    OR current_setting('request.method',true) IS DISTINCT FROM 'POST'
    OR current_setting('transaction_isolation')<>'read committed' THEN RAISE EXCEPTION 'MEMORY_RPC_CALLER_REQUIRED'; END IF;
  IF p_profile IS DISTINCT FROM 'supabase-https-rpc-dislike.local-0-candidate'
    OR octet_length(p_request::text)>65536 OR pi1_memory_rpc_private_v1.valid_dislike_request(p_request) IS NOT TRUE THEN
    RETURN jsonb_build_object('version','dislike-local.0','request_id',NULL,'operation',NULL,'status','error',
      'error',jsonb_build_object('code','INVALID_REQUEST','retryable',false));
  END IF;
  BEGIN -- Subtransaction: any known failure undoes bindings and changes together.
    expires:=pi1_memory_rpc_private_v1.bind_caller(p_identity,p_request->'context');
    out:=pi1_memory_rpc_private_v1.apply_dislike(p_request);
    result:=jsonb_build_object('version','dislike-local.0','request_id',p_request->'request_id','operation',p_request->>'operation',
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
    RETURN jsonb_build_object('version','dislike-local.0','request_id',p_request->'request_id','operation',p_request->>'operation',
      'status','error','error',jsonb_build_object('code',public_code,'retryable',public_code='UNAVAILABLE'));
  END;
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.run_dislike(text,jsonb,jsonb) OWNER TO pi1_memory_rpc_executor_v1;
CREATE FUNCTION pi1_memory_rpc_v1.dislike_dispatch(p_profile text,p_identity jsonb,p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
  IF session_user<>'authenticator' OR current_user<>'pi1_memory_rpc_gateway_v1' THEN RAISE EXCEPTION 'MEMORY_RPC_CALLER_REQUIRED'; END IF;
  PERFORM set_config('response.headers','[{"Cache-Control":"no-store"}]',true);
  RETURN pi1_memory_rpc_private_v1.run_dislike(p_profile,p_identity,p_request);
END $$;
ALTER FUNCTION pi1_memory_rpc_v1.dislike_dispatch(text,jsonb,jsonb) OWNER TO pi14_owner;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.apply_dislike(jsonb),pi1_memory_rpc_private_v1.run_dislike(text,jsonb,jsonb),
  pi1_memory_rpc_private_v1.valid_dislike_request(jsonb),pi1_memory_rpc_v1.dislike_dispatch(text,jsonb,jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.valid_dislike_request(jsonb),
  pi1_memory_rpc_private_v1.apply_dislike(jsonb) TO pi1_memory_rpc_executor_v1;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.may_dislike(uuid,uuid),pi1_memory_rpc_private_v1.dislike_guess(uuid,uuid),
  pi1_memory_rpc_private_v1.dislike_from(uuid,uuid),pi1_memory_rpc_private_v1.dislike_same_guess(uuid,uuid,integer),
  pi1_memory_rpc_private_v1.dislike_note_document(pi1_memory_rpc_control_v1.dislike_notes) TO pi1_memory_rpc_disliker_v1;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_v1.dislike_dispatch(text,jsonb,jsonb),
  pi1_memory_rpc_private_v1.run_dislike(text,jsonb,jsonb) TO pi1_memory_rpc_gateway_v1;
