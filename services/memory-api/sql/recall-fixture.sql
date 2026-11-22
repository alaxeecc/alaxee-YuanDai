-- TEST-ONLY recall overlay for a FRESH synthetic PostgreSQL, applied AFTER read-fixture.sql and write-fixture.sql.
-- Product direction (2026-11-17, Companion §4.5): what the user SAID is memory and must be recallable with its date and
-- context without first being "confirmed". API 0.1 still saves every proposal as 'candidate' and lets an explicit
-- non-active search filter require a separate permission; this overlay is that separate path:
--   * a separate 'recall' Grant action (nobody has it by default),
--   * knowledge.get / knowledge.search ONLY, read-only role, own RPC profile and entry point,
--   * returns active memories, plus candidates whose stated basis is 'user_stated'. AI guesses ('inferred'/'unknown'),
--     'observed' claims, rejected/deprecated/superseded records stay invisible; nothing is relabelled or activated.
-- The ordinary read path (read_dispatch/run_read) is NOT changed and still serves active records only.
-- recall-local.2 (a LOCAL surface beside the unchanged 0.1 recall_dispatch): the same recall, where each memory also
-- says whether it is still a basis ("standing") and how you meant it ("tone": a joke stays a joke). Same visibility,
-- authorization and paging; its own cursors. (recall-local.1 carried standing only.)
-- NOT a migration: never paste into Supabase/production. Synthetic data only.
DO $$ BEGIN
  IF session_user <> 'pi14_admin' OR current_setting('server_version_num') <> '170011'
    OR current_setting('listen_addresses') <> ''
    OR current_setting('pi1.memory_rpc_fixture', true) IS DISTINCT FROM 'fresh-synthetic-only'
    OR to_regprocedure('pi1_memory_rpc_private_v1.bind_caller(jsonb,jsonb)') IS NULL
    OR to_regclass('pi1_memory_rpc_control_v1.review_clients') IS NULL THEN
    RAISE EXCEPTION 'MEMORY_RPC_RECALL_REQUIRES_FRESH_READ_AND_WRITE_OVERLAYS';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid='pi14_core.grants'::regclass AND conname='grants_actions_check') THEN
    RAISE EXCEPTION 'MEMORY_RPC_RECALL_UNEXPECTED_GRANT_SCHEMA';
  END IF;
END $$;
ALTER TABLE pi14_core.grants DROP CONSTRAINT grants_actions_check,
  ADD CONSTRAINT grants_actions_check CHECK (cardinality(actions)>0 AND actions <@ ARRAY['read','search','propose','revise','review','recall']::text[]);

CREATE ROLE pi1_memory_rpc_recaller_v1 NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
GRANT USAGE ON SCHEMA pi14_core,pi14_private,pi14_fixture,pi16_core,pi16_private,pi1_memory_rpc_private_v1 TO pi1_memory_rpc_recaller_v1;
GRANT EXECUTE ON FUNCTION pi14_fixture.current_context(),pi14_private.allowed(uuid,uuid,text,text,text,text),
  pi1_memory_rpc_private_v1.client_valid(),
  pi16_private.document(pi14_core.items,pi14_core.revisions,pi14_core.scopes,pi16_core.revision_metadata) TO pi1_memory_rpc_recaller_v1;
-- Owner row: SELECT plus a SHARE row lock (needs a column UPDATE privilege; the UPDATE policy can never pass a change).
GRANT SELECT, UPDATE (data_epoch) ON pi14_core.principals TO pi1_memory_rpc_recaller_v1;
CREATE POLICY rpc_recaller_owner ON pi14_core.principals FOR SELECT TO pi1_memory_rpc_recaller_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_recaller_owner_lock ON pi14_core.principals FOR UPDATE TO pi1_memory_rpc_recaller_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (false);
GRANT SELECT ON pi14_core.items,pi14_core.revisions,pi14_core.scopes,pi16_core.revision_metadata TO pi1_memory_rpc_recaller_v1;
CREATE POLICY rpc_recaller_items ON pi14_core.items FOR SELECT TO pi1_memory_rpc_recaller_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_recaller_revisions ON pi14_core.revisions FOR SELECT TO pi1_memory_rpc_recaller_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_recaller_scopes ON pi14_core.scopes FOR SELECT TO pi1_memory_rpc_recaller_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_recaller_metadata ON pi16_core.revision_metadata FOR SELECT TO pi1_memory_rpc_recaller_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);

-- "Is this still a basis?" (recall-local.2, tension-local.3, moment-local.2, meaning-local.2, timely-local.2). Every
-- memory handed out can carry the answer, so whoever uses it knows when the user has negated it (negated is not hidden,
-- only no longer a basis). Defined here, by the first overlay that hands out memories; without the correction overlay
-- nothing can be negated, so every memory stands as a basis. correction-fixture.sql replaces this with the real answer.
CREATE FUNCTION pi1_memory_rpc_private_v1.standing(o uuid,rid uuid) RETURNS text
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$ SELECT 'basis'::text $$;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.standing(uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.standing(uuid,uuid) TO pi1_memory_rpc_recaller_v1;

-- "How did you mean it?" (the same five surfaces): every memory handed out also carries its tone, so whoever uses it
-- does not take a joke as plain fact ("我要把老板炒了" ... "哈哈开玩笑的"). Defined here for the same reason; without the
-- tone overlay nothing has been marked, so everything is 'plain'. tone-fixture.sql replaces this with the real answer.
CREATE FUNCTION pi1_memory_rpc_private_v1.tone_now(o uuid,rid uuid) RETURNS text
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$ SELECT 'plain'::text $$;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.tone_now(uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.tone_now(uuid,uuid) TO pi1_memory_rpc_recaller_v1;

-- "Whose is this?" (meaning-local.3, moment-local.3, tension-local.4, timely-local.3; recall already hands out the whole
-- 0.1 record with its assertion_basis). Every memory handed out says where it came from, so an AI guess -- even one you
-- confirmed -- is never passed off as something you said (Companion §4.6 item 1; user choice `soft_use_of_guess`):
-- user_stated (you said it), inferred (a guess), observed, unknown -- the 0.1 record's own words, of the current version.
-- A real answer, not a stub: nothing later replaces it.
CREATE FUNCTION pi1_memory_rpc_private_v1.source_now(o uuid,rid uuid) RETURNS text
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT r.assertion_basis FROM pi14_core.items i JOIN pi14_core.revisions r
    ON (i.owner_id,i.record_id,i.current_version,i.current_revision_id)=(r.owner_id,r.record_id,r.version,r.revision_id)
  WHERE i.owner_id=o AND i.record_id=rid
$$;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.source_now(uuid,uuid) FROM PUBLIC;

-- The visible set is narrowed BEFORE matching/paging (API README §5): Owner, current authorization, lifecycle, basis.
CREATE FUNCTION pi1_memory_rpc_private_v1.apply_recall(p_request jsonb,p_after uuid) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE ctx pi14_fixture.bindings; o uuid; b jsonb:=p_request->'body'; f jsonb:=b->'filter';
  searching boolean:=p_request->>'operation'='knowledge.search'; states text[]; doms text[]; ks text[]; lim integer;
  items jsonb:='[]'::jsonb; marks jsonb:='[]'::jsonb; more boolean:=false; x record; pe bigint; de bigint;
BEGIN
  ctx:=pi14_fixture.current_context();
  IF ctx.owner_id IS NULL THEN RAISE EXCEPTION 'MEMORY_RPC_UNAUTHENTICATED'; END IF;
  o:=ctx.owner_id;
  -- SHARE lock through COMMIT: this Owner's writes, reviews and Grant/epoch changes wait, so one recall sees one state.
  SELECT p.policy_epoch,p.data_epoch INTO pe,de FROM pi14_core.principals p WHERE p.owner_id=o FOR SHARE;
  IF NOT FOUND THEN RAISE EXCEPTION 'MEMORY_RPC_UNAVAILABLE'; END IF;
  IF NOT pi1_memory_rpc_private_v1.client_valid() THEN RAISE EXCEPTION 'MEMORY_RPC_UNAUTHENTICATED'; END IF;
  IF searching THEN
    states:=ARRAY['active']; -- Contract default.
    IF f ? 'states' THEN SELECT array_agg(v) INTO states FROM jsonb_array_elements_text(f->'states') v; END IF;
    -- Only active and candidate can ever be recalled; any other requested state is refused, not silently dropped.
    IF NOT states <@ ARRAY['active','candidate'] THEN RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN'; END IF;
    IF f ? 'domains' THEN SELECT array_agg(v) INTO doms FROM jsonb_array_elements_text(f->'domains') v; END IF;
    IF f ? 'kinds' THEN SELECT array_agg(v) INTO ks FROM jsonb_array_elements_text(f->'kinds') v; END IF;
    lim:=(b->'page'->>'limit')::integer;
  ELSE
    states:=ARRAY['active','candidate']; lim:=1;
  END IF;
  -- A current item without its revision/scope/metadata is corruption, never an authorized empty result.
  IF EXISTS (SELECT 1 FROM pi14_core.items i
      LEFT JOIN pi14_core.revisions r ON (i.owner_id,i.record_id,i.current_version,i.current_revision_id)=(r.owner_id,r.record_id,r.version,r.revision_id)
      LEFT JOIN pi14_core.scopes s ON (i.owner_id,i.scope_id)=(s.owner_id,s.scope_id)
      LEFT JOIN pi16_core.revision_metadata m ON (i.owner_id,i.record_id,i.current_version,i.current_revision_id)=(m.owner_id,m.record_id,m.version,m.revision_id)
      WHERE i.owner_id=o AND i.lifecycle_state IN ('active','candidate') AND (r.record_id IS NULL OR s.scope_id IS NULL OR m.record_id IS NULL)) THEN
    RAISE EXCEPTION 'MEMORY_RPC_INTEGRITY_ERROR';
  END IF;
  FOR x IN SELECT i AS ir,r AS rr,s AS sr,m AS mr FROM pi14_core.items i
    JOIN pi14_core.revisions r ON (i.owner_id,i.record_id,i.current_version,i.current_revision_id)=(r.owner_id,r.record_id,r.version,r.revision_id)
    JOIN pi14_core.scopes s ON (i.owner_id,i.scope_id)=(s.owner_id,s.scope_id)
    JOIN pi16_core.revision_metadata m ON (i.owner_id,i.record_id,i.current_version,i.current_revision_id)=(m.owner_id,m.record_id,m.version,m.revision_id)
    WHERE i.owner_id=o AND i.lifecycle_state=ANY(states)
      AND CASE WHEN searching THEN (p_after IS NULL OR i.record_id>p_after) AND (doms IS NULL OR i.domain=ANY(doms))
        AND (ks IS NULL OR i.kind=ANY(ks)) AND position(b->>'query' in r.title)>0
        ELSE i.record_id=(b->>'record_id')::uuid END
      AND pi14_private.allowed(o,i.scope_id,CASE WHEN searching THEN 'search' ELSE 'read' END,i.domain,i.kind,i.sensitivity)
      -- What the user said is recallable before review; a guess is not passed off as the user's words.
      AND (i.lifecycle_state='active' OR (r.assertion_basis='user_stated'
        AND pi14_private.allowed(o,i.scope_id,'recall',i.domain,i.kind,i.sensitivity)))
      AND (m.valid_from IS NULL OR m.valid_from<=statement_timestamp()) AND (m.valid_until IS NULL OR statement_timestamp()<m.valid_until)
    ORDER BY i.record_id LIMIT lim+1
  LOOP
    items:=items||jsonb_build_array(pi16_private.document(x.ir,x.rr,x.sr,x.mr));
    -- Read under the same Owner lock as the memory itself; only recall-local.2 hands them out.
    marks:=marks||jsonb_build_array(jsonb_build_object('standing',pi1_memory_rpc_private_v1.standing(o,(x.ir).record_id),
      'tone',pi1_memory_rpc_private_v1.tone_now(o,(x.ir).record_id)));
  END LOOP;
  IF searching AND jsonb_array_length(items)>lim THEN more:=true; items:=items-(jsonb_array_length(items)-1); marks:=marks-(jsonb_array_length(marks)-1); END IF;
  RETURN jsonb_build_object('items',items,'marks',marks,'more',more,'policy_epoch',pe,'data_epoch',de);
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.apply_recall(jsonb,uuid) OWNER TO pi1_memory_rpc_recaller_v1;

-- One recall for both surfaces: p_marked=false is the unchanged 0.1 reply; true also hands out each memory's marks.
CREATE FUNCTION pi1_memory_rpc_private_v1.recall_core(p_profile text,p_identity jsonb,p_request jsonb,p_marked boolean) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE expires numeric; out jsonb; result jsonb; items jsonb; marks jsonb; shown jsonb; more boolean; searching boolean:=p_request->>'operation'='knowledge.search';
  bc pi1_memory_rpc_control_v1.bound_clients; ctx pi14_fixture.bindings; old pi1_memory_rpc_control_v1.cursors;
  after_id uuid; binding bytea; handle text; deleted integer; error_message text; public_code text;
BEGIN
  IF session_user<>'authenticator' OR current_setting('role',true) IS DISTINCT FROM 'pi1_memory_rpc_gateway_v1'
    OR current_setting('request.method',true) IS DISTINCT FROM 'POST'
    OR current_setting('transaction_isolation')<>'read committed' THEN RAISE EXCEPTION 'MEMORY_RPC_CALLER_REQUIRED'; END IF;
  IF p_marked IS NULL OR p_profile IS DISTINCT FROM (CASE WHEN p_marked THEN 'supabase-https-rpc-recall.local-1-candidate'
      ELSE 'supabase-https-rpc-recall.v1-candidate' END)
    OR octet_length(p_request::text)>524288 OR pi1_memory_rpc_private_v1.valid_request(p_request) IS NOT TRUE THEN
    RETURN pi1_memory_rpc_private_v1.failure(NULL,'INVALID_REQUEST');
  END IF;
  BEGIN -- Subtransaction: any known failure undoes bindings and cursor changes together.
    expires:=pi1_memory_rpc_private_v1.bind_caller(p_identity,p_request->'context');
    SELECT * INTO STRICT bc FROM pi1_memory_rpc_control_v1.bound_clients b
      WHERE b.backend_pid=pg_backend_pid() AND b.transaction_id=pg_current_xact_id() AND b.session_login=session_user;
    ctx:=pi14_fixture.current_context();
    IF searching THEN
      -- 'profile' keeps recall, marked-recall and ordinary-read cursors from ever being interchangeable.
      binding:=sha256(convert_to(jsonb_build_object('profile',CASE WHEN p_marked THEN 'recall-local.2' ELSE 'recall' END,'request',p_request-'request_id'-'body',
        'body',(p_request->'body')-'page','limit',(p_request->'body'->'page'->>'limit')::integer,
        'identity',p_identity-'issued_at'-'expires_at','context',to_jsonb(ctx)-'backend_pid'-'transaction_id'-'session_login',
        'client',bc.client_id,'client_epoch',bc.client_epoch)::text,'UTF8'));
      IF p_request->'body'->'page'->'cursor'<>'null'::jsonb THEN
        SELECT * INTO old FROM pi1_memory_rpc_control_v1.cursors x WHERE x.owner_id=bc.owner_id
          AND x.handle_hash=sha256(convert_to(p_request->'body'->'page'->>'cursor','UTF8'));
        IF NOT FOUND OR old.expires_at<=clock_timestamp() OR old.binding_hash<>binding
          OR (old.generation,old.admission_epoch)<>(bc.generation,bc.admission_epoch) THEN RAISE EXCEPTION 'MEMORY_RPC_STALE_CURSOR'; END IF;
        after_id:=old.after_id;
      END IF;
    END IF;
    out:=pi1_memory_rpc_private_v1.apply_recall(p_request,after_id);
    -- A page cursor is valid only for the exact policy/data state it was issued under (compared under the Owner lock).
    IF old.owner_id IS NOT NULL AND (old.policy_epoch,old.data_epoch)<>((out->>'policy_epoch')::bigint,(out->>'data_epoch')::bigint) THEN
      RAISE EXCEPTION 'MEMORY_RPC_STALE_CURSOR';
    END IF;
    items:=out->'items'; marks:=out->'marks'; more:=(out->>'more')::boolean;
    IF NOT searching THEN
      IF jsonb_array_length(items)=0 THEN RAISE EXCEPTION 'MEMORY_RPC_NOT_FOUND'; END IF;
      IF jsonb_array_length(items)<>1 THEN RAISE EXCEPTION 'MEMORY_RPC_INTEGRITY_ERROR'; END IF;
    END IF;
    LOOP
      -- Trimming drops from the end, so each memory keeps its own standing and tone (matched by position).
      shown:=CASE WHEN p_marked THEN (SELECT coalesce(jsonb_agg(jsonb_build_object('memory',e.v)||(marks->(e.n::integer-1)) ORDER BY e.n),'[]'::jsonb)
        FROM jsonb_array_elements(items) WITH ORDINALITY e(v,n)) ELSE items END;
      result:=jsonb_build_object('api_version','0.1','request_id',p_request->'request_id','operation',p_request->>'operation','status','ok',
        'policy_version',(out->>'policy_epoch')::bigint,'data',CASE WHEN searching THEN jsonb_build_object('items',shown,'next_cursor',CASE WHEN more THEN repeat('A',43) ELSE NULL END)
          ELSE jsonb_build_object('item',shown->0) END);
      EXIT WHEN octet_length(result::text)<=262144;
      IF NOT searching OR jsonb_array_length(items)<=1 THEN RAISE EXCEPTION 'MEMORY_RPC_INTEGRITY_ERROR'; END IF;
      more:=true; items:=items-(jsonb_array_length(items)-1);
    END LOOP;
    IF NOT pi1_memory_rpc_private_v1.client_valid() OR expires<=extract(epoch FROM clock_timestamp()) THEN RAISE EXCEPTION 'MEMORY_RPC_UNAUTHENTICATED'; END IF;
    IF more THEN
      PERFORM pg_advisory_xact_lock(hashtextextended('pi1_memory_rpc_cursor_v1:'||bc.owner_id::text,0));
      DELETE FROM pi1_memory_rpc_control_v1.cursors x WHERE x.owner_id=bc.owner_id AND x.expires_at<=clock_timestamp();
      IF (SELECT count(*) FROM pi1_memory_rpc_control_v1.cursors x WHERE x.owner_id=bc.owner_id)>=256 THEN RAISE EXCEPTION 'MEMORY_RPC_UNAVAILABLE'; END IF;
      handle:=translate(rtrim(encode(uuid_send(gen_random_uuid())||uuid_send(gen_random_uuid()),'base64'),'='),'+/','-_');
      INSERT INTO pi1_memory_rpc_control_v1.cursors VALUES (bc.owner_id,sha256(convert_to(handle,'UTF8')),binding,
        (out->>'policy_epoch')::bigint,(out->>'data_epoch')::bigint,NULL,bc.generation,bc.admission_epoch,
        (items->(jsonb_array_length(items)-1)->>'record_id')::uuid,clock_timestamp()+interval '60 seconds');
      result:=jsonb_set(result,'{data,next_cursor}',to_jsonb(handle));
    END IF;
    DELETE FROM pi1_memory_rpc_control_v1.bound_clients WHERE backend_pid=pg_backend_pid() AND transaction_id=pg_current_xact_id() AND session_login=session_user;
    GET DIAGNOSTICS deleted=ROW_COUNT;
    IF deleted<>1 THEN RAISE EXCEPTION 'MEMORY_RPC_INTEGRITY_ERROR'; END IF;
    DELETE FROM pi15_control.bound_sessions WHERE backend_pid=pg_backend_pid() AND transaction_id=pg_current_xact_id() AND session_login=session_user;
    GET DIAGNOSTICS deleted=ROW_COUNT;
    IF deleted<>1 THEN RAISE EXCEPTION 'MEMORY_RPC_INTEGRITY_ERROR'; END IF;
    DELETE FROM pi14_fixture.bindings WHERE backend_pid=pg_backend_pid() AND transaction_id=pg_current_xact_id() AND session_login=session_user;
    GET DIAGNOSTICS deleted=ROW_COUNT;
    IF deleted<>1 THEN RAISE EXCEPTION 'MEMORY_RPC_INTEGRITY_ERROR'; END IF;
    RETURN result; -- Still BEFORE COMMIT; nothing here claims currentness after it.
  EXCEPTION WHEN OTHERS THEN
    GET STACKED DIAGNOSTICS error_message=MESSAGE_TEXT;
    public_code:=CASE
      WHEN error_message IN ('MEMORY_RPC_UNAUTHENTICATED','PI15_UNAUTHENTICATED') THEN 'UNAUTHENTICATED'
      WHEN error_message IN ('MEMORY_RPC_FORBIDDEN','PI15_FORBIDDEN','PI16_FORBIDDEN') THEN 'FORBIDDEN'
      WHEN error_message='MEMORY_RPC_NOT_FOUND' THEN 'NOT_FOUND'
      WHEN error_message='MEMORY_RPC_STALE_CURSOR' THEN 'STALE_CURSOR'
      WHEN error_message IN ('MEMORY_RPC_INTEGRITY_ERROR','PI16_INTEGRITY_ERROR') THEN 'INTEGRITY_ERROR'
      ELSE 'UNAVAILABLE' END;
    RETURN pi1_memory_rpc_private_v1.failure(p_request,public_code);
  END;
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.recall_core(text,jsonb,jsonb,boolean) OWNER TO pi1_memory_rpc_executor_v1;
CREATE FUNCTION pi1_memory_rpc_private_v1.run_recall(p_profile text,p_identity jsonb,p_request jsonb) RETURNS jsonb
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$ SELECT pi1_memory_rpc_private_v1.recall_core(p_profile,p_identity,p_request,false) $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.run_recall(text,jsonb,jsonb) OWNER TO pi1_memory_rpc_executor_v1;
-- recall-local.2: the 0.1 request with 'version' in place of 'api_version'; the reply likewise, each memory as
-- { memory: <the 0.1 record>, standing, tone }. Anything else (including a 0.1 request) is refused as INVALID_REQUEST.
CREATE FUNCTION pi1_memory_rpc_private_v1.run_recall_marked(p_profile text,p_identity jsonb,p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE out jsonb;
BEGIN
  IF session_user<>'authenticator' OR current_setting('role',true) IS DISTINCT FROM 'pi1_memory_rpc_gateway_v1' THEN RAISE EXCEPTION 'MEMORY_RPC_CALLER_REQUIRED'; END IF;
  IF pi1_memory_rpc_private_v1.keys(p_request,ARRAY['version','request_id','operation','context','body']) IS NOT TRUE
    OR p_request->'version' IS DISTINCT FROM to_jsonb('recall-local.2'::text) THEN
    RETURN jsonb_build_object('version','recall-local.2','request_id',NULL,'operation',NULL,'status','error',
      'error',jsonb_build_object('code','INVALID_REQUEST','retryable',false));
  END IF;
  out:=pi1_memory_rpc_private_v1.recall_core(p_profile,p_identity,jsonb_build_object('api_version','0.1','request_id',p_request->'request_id',
    'operation',p_request->'operation','context',p_request->'context','body',p_request->'body'),true);
  RETURN (out-'api_version')||jsonb_build_object('version','recall-local.2');
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.run_recall_marked(text,jsonb,jsonb) OWNER TO pi1_memory_rpc_executor_v1;
CREATE FUNCTION pi1_memory_rpc_v1.recall_dispatch(p_profile text,p_identity jsonb,p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
  IF session_user<>'authenticator' OR current_user<>'pi1_memory_rpc_gateway_v1' THEN RAISE EXCEPTION 'MEMORY_RPC_CALLER_REQUIRED'; END IF;
  PERFORM set_config('response.headers','[{"Cache-Control":"no-store"}]',true);
  RETURN pi1_memory_rpc_private_v1.run_recall(p_profile,p_identity,p_request);
END $$;
ALTER FUNCTION pi1_memory_rpc_v1.recall_dispatch(text,jsonb,jsonb) OWNER TO pi14_owner;
CREATE FUNCTION pi1_memory_rpc_v1.recall_marked_dispatch(p_profile text,p_identity jsonb,p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
  IF session_user<>'authenticator' OR current_user<>'pi1_memory_rpc_gateway_v1' THEN RAISE EXCEPTION 'MEMORY_RPC_CALLER_REQUIRED'; END IF;
  PERFORM set_config('response.headers','[{"Cache-Control":"no-store"}]',true);
  RETURN pi1_memory_rpc_private_v1.run_recall_marked(p_profile,p_identity,p_request);
END $$;
ALTER FUNCTION pi1_memory_rpc_v1.recall_marked_dispatch(text,jsonb,jsonb) OWNER TO pi14_owner;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.apply_recall(jsonb,uuid),pi1_memory_rpc_private_v1.run_recall(text,jsonb,jsonb),
  pi1_memory_rpc_v1.recall_dispatch(text,jsonb,jsonb),pi1_memory_rpc_private_v1.recall_core(text,jsonb,jsonb,boolean),
  pi1_memory_rpc_private_v1.run_recall_marked(text,jsonb,jsonb),pi1_memory_rpc_v1.recall_marked_dispatch(text,jsonb,jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.apply_recall(jsonb,uuid) TO pi1_memory_rpc_executor_v1;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_v1.recall_dispatch(text,jsonb,jsonb),
  pi1_memory_rpc_private_v1.run_recall(text,jsonb,jsonb) TO pi1_memory_rpc_gateway_v1;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_v1.recall_marked_dispatch(text,jsonb,jsonb),
  pi1_memory_rpc_private_v1.run_recall_marked(text,jsonb,jsonb) TO pi1_memory_rpc_gateway_v1;
-- Read-only: no write, review, enroll, history, maintenance or export endpoint here.
