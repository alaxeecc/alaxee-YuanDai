-- TEST-ONLY "gentle question" overlay (local surface 'tension-local.4', OUTSIDE Memory API 0.1) for a FRESH synthetic
-- PostgreSQL, applied AFTER read-fixture.sql, write-fixture.sql and recall-fixture.sql.
-- Product direction (Companion §4.5): when two things the user SAID seem to disagree, ask naturally once
-- ("你之前不是说喜欢香菜吗？"); the user's explanation becomes a NEW memory. Nothing is overwritten, deprecated or
-- turned into a rule. Detecting the disagreement is the model's job and is NOT implemented here.
-- tension-local.1 (Companion §4.6, "trust floors in code, 分寸 learned"): WHEN and HOW OFTEN to ask is judgement, not
-- enforced here any more (no "ask each pair once", no "one question at a time", no 24-hour auto-close; the old values
-- survive only as reference defaults in tension-request.mjs). What remains enforced are the irreversible-trust floors:
--   * only about memories the caller can currently recall (never an unconfirmed guess, a rejected or another person's);
--   * "别问了" is permanent for that pair, can be said at any time, and no later question about the pair is accepted;
--   * the answer must be the user's own words (user_stated), recorded after the question was asked; recorded once;
--   * "did not reply" can never be recorded after they replied; a retry is the same question, never a second one;
--   * the memories themselves are never modified, and no question about them is ever deleted (nothing is erased).
-- NOT a migration: never paste into Supabase/production. Synthetic data only.
DO $$ BEGIN
  IF session_user <> 'pi14_admin' OR current_setting('server_version_num') <> '170011'
    OR current_setting('listen_addresses') <> ''
    OR current_setting('pi1.memory_rpc_fixture', true) IS DISTINCT FROM 'fresh-synthetic-only'
    OR to_regprocedure('pi1_memory_rpc_v1.recall_dispatch(text,jsonb,jsonb)') IS NULL
    OR to_regprocedure('pi1_memory_rpc_private_v1.standing(uuid,uuid)') IS NULL THEN
    RAISE EXCEPTION 'MEMORY_RPC_TENSION_REQUIRES_FRESH_RECALL_OVERLAY';
  END IF;
END $$;
ALTER TABLE pi14_core.grants DROP CONSTRAINT grants_actions_check,
  ADD CONSTRAINT grants_actions_check CHECK (cardinality(actions)>0 AND actions <@ ARRAY['read','search','propose','revise','review','recall','ask']::text[]);

CREATE TABLE pi1_memory_rpc_control_v1.tensions (
  owner_id uuid NOT NULL REFERENCES pi14_core.principals,
  tension_id uuid NOT NULL,
  record_lo uuid NOT NULL, record_hi uuid NOT NULL,
  question text NOT NULL CHECK (length(question) BETWEEN 1 AND 300),
  raised_by_actor uuid NOT NULL, raised_by_client uuid NOT NULL,
  raised_at timestamptz(3) NOT NULL,
  state text NOT NULL CHECK (state IN ('open','unanswered','answered','dismissed')),
  answer_record_id uuid, resolved_at timestamptz(3),
  PRIMARY KEY (owner_id,tension_id), -- Chosen by the caller: a retry with the same id and content is the same question.
  CHECK (record_lo<record_hi),
  CHECK ((state='open')=(resolved_at IS NULL)),
  CHECK (state<>'answered' OR answer_record_id IS NOT NULL), -- "别问了" after an answer keeps the answer.
  CHECK (state NOT IN ('open','unanswered') OR answer_record_id IS NULL),
  CHECK (answer_record_id IS NULL OR answer_record_id NOT IN (record_lo,record_hi)),
  CHECK (resolved_at IS NULL OR resolved_at>=raised_at),
  FOREIGN KEY (owner_id,record_lo) REFERENCES pi14_core.items(owner_id,record_id),
  FOREIGN KEY (owner_id,record_hi) REFERENCES pi14_core.items(owner_id,record_id),
  FOREIGN KEY (owner_id,answer_record_id) REFERENCES pi14_core.items(owner_id,record_id),
  FOREIGN KEY (owner_id,raised_by_client) REFERENCES pi1_memory_rpc_control_v1.clients(owner_id,client_id)
);
-- The same question is never pending twice (a backstop; apply_tension decides this under the per-person lock).
CREATE UNIQUE INDEX tensions_one_pending_per_pair ON pi1_memory_rpc_control_v1.tensions (owner_id,record_lo,record_hi) WHERE state='open';
CREATE INDEX tensions_pair ON pi1_memory_rpc_control_v1.tensions (owner_id,record_lo,record_hi);

CREATE ROLE pi1_memory_rpc_asker_v1 NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
GRANT USAGE ON SCHEMA pi14_core,pi14_private,pi14_fixture,pi16_core,pi1_memory_rpc_private_v1,pi1_memory_rpc_control_v1 TO pi1_memory_rpc_asker_v1;
GRANT EXECUTE ON FUNCTION pi14_fixture.current_context(),pi14_private.allowed(uuid,uuid,text,text,text,text),
  pi1_memory_rpc_private_v1.client_valid(),pi1_memory_rpc_private_v1.bound_client_id() TO pi1_memory_rpc_asker_v1;
GRANT SELECT, UPDATE (data_epoch) ON pi14_core.principals TO pi1_memory_rpc_asker_v1; -- SHARE row lock only.
CREATE POLICY rpc_asker_owner ON pi14_core.principals FOR SELECT TO pi1_memory_rpc_asker_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_asker_owner_lock ON pi14_core.principals FOR UPDATE TO pi1_memory_rpc_asker_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (false);
GRANT SELECT ON pi14_core.items,pi14_core.revisions,pi16_core.revision_metadata TO pi1_memory_rpc_asker_v1;
CREATE POLICY rpc_asker_items ON pi14_core.items FOR SELECT TO pi1_memory_rpc_asker_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_asker_revisions ON pi14_core.revisions FOR SELECT TO pi1_memory_rpc_asker_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_asker_metadata ON pi16_core.revision_metadata FOR SELECT TO pi1_memory_rpc_asker_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
-- The ONLY table this role may change. No memory, revision, key or receipt table is writable here.
GRANT SELECT, INSERT, UPDATE (state,answer_record_id,resolved_at) ON pi1_memory_rpc_control_v1.tensions TO pi1_memory_rpc_asker_v1;

-- The same visible set as recall: own, read-allowed, in validity, and active or (user_stated candidate + 'recall').
-- Returns the basis and creation time, or nothing at all.
CREATE FUNCTION pi1_memory_rpc_private_v1.recallable(o uuid,rid uuid,OUT basis text,OUT created timestamptz) RETURNS record
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT r.assertion_basis,m.created_at FROM pi14_core.items i
    JOIN pi14_core.revisions r ON (i.owner_id,i.record_id,i.current_version,i.current_revision_id)=(r.owner_id,r.record_id,r.version,r.revision_id)
    JOIN pi16_core.revision_metadata m ON (i.owner_id,i.record_id,i.current_version,i.current_revision_id)=(m.owner_id,m.record_id,m.version,m.revision_id)
  WHERE i.owner_id=o AND i.record_id=rid AND i.lifecycle_state IN ('active','candidate')
    AND pi14_private.allowed(o,i.scope_id,'read',i.domain,i.kind,i.sensitivity)
    AND (i.lifecycle_state='active' OR (r.assertion_basis='user_stated'
      AND pi14_private.allowed(o,i.scope_id,'recall',i.domain,i.kind,i.sensitivity)))
    AND (m.valid_from IS NULL OR m.valid_from<=statement_timestamp()) AND (m.valid_until IS NULL OR statement_timestamp()<m.valid_until)
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.recallable(uuid,uuid) OWNER TO pi1_memory_rpc_asker_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.recallable(uuid,uuid) FROM PUBLIC;

-- Asking is permitted by an explicit 'ask' Grant on BOTH memories' scopes (nobody has it by default).
CREATE FUNCTION pi1_memory_rpc_private_v1.may_ask(o uuid,rid uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT coalesce((SELECT pi14_private.allowed(o,i.scope_id,'ask',i.domain,i.kind,i.sensitivity)
    FROM pi14_core.items i WHERE i.owner_id=o AND i.record_id=rid),false)
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.may_ask(uuid,uuid) OWNER TO pi1_memory_rpc_asker_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.may_ask(uuid,uuid) FROM PUBLIC;

-- "Is this still a basis?" (tension-local.2): every memory id handed out carries the answer. The shared function is
-- defined by the recall overlay (the first to hand out memories) and replaced in place by correction-fixture.sql.
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.standing(uuid,uuid) TO pi1_memory_rpc_asker_v1;
-- ...and how each was meant (tension-local.3): asking "you said you'd quit?" about a joke is not a contradiction.
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.tone_now(uuid,uuid) TO pi1_memory_rpc_asker_v1;
-- ...and whose each is (tension-local.4): "你之前不是说不爱早起吗？" about a guess would put words in your mouth.
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.source_now(uuid,uuid) TO pi1_memory_rpc_asker_v1;

CREATE FUNCTION pi1_memory_rpc_private_v1.tension_document(t pi1_memory_rpc_control_v1.tensions) RETURNS jsonb
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT jsonb_build_object('tension_id',t.tension_id,'record_ids',jsonb_build_array(t.record_lo,t.record_hi),
    'question',t.question,
    'state',t.state,
    'raised_at',to_char(t.raised_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'),
    'resolved_at',CASE WHEN t.resolved_at IS NULL THEN NULL ELSE to_char(t.resolved_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"') END,
    'answer_record_id',t.answer_record_id,
    -- Whether each memory, and your answer, is still a basis (tension-local.2): a question about something you negated is
    -- still told, marked; what to make of it is not decided here.
    'record_standing',jsonb_build_array(pi1_memory_rpc_private_v1.standing(t.owner_id,t.record_lo),
      pi1_memory_rpc_private_v1.standing(t.owner_id,t.record_hi)),
    'answer_standing',CASE WHEN t.answer_record_id IS NULL THEN NULL ELSE pi1_memory_rpc_private_v1.standing(t.owner_id,t.answer_record_id) END,
    -- How each was meant (tension-local.3): a side you said as a joke is told as one.
    'record_tone',jsonb_build_array(pi1_memory_rpc_private_v1.tone_now(t.owner_id,t.record_lo),
      pi1_memory_rpc_private_v1.tone_now(t.owner_id,t.record_hi)),
    'answer_tone',CASE WHEN t.answer_record_id IS NULL THEN NULL ELSE pi1_memory_rpc_private_v1.tone_now(t.owner_id,t.answer_record_id) END,
    -- Whose each is (tension-local.4): a side that is an AI guess is told as one, never as something you said.
    'record_source',jsonb_build_array(pi1_memory_rpc_private_v1.source_now(t.owner_id,t.record_lo),
      pi1_memory_rpc_private_v1.source_now(t.owner_id,t.record_hi)),
    'answer_source',CASE WHEN t.answer_record_id IS NULL THEN NULL ELSE pi1_memory_rpc_private_v1.source_now(t.owner_id,t.answer_record_id) END)
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.tension_document(pi1_memory_rpc_control_v1.tensions) OWNER TO pi1_memory_rpc_asker_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.tension_document(pi1_memory_rpc_control_v1.tensions) FROM PUBLIC;

-- Defense-in-depth on the trusted gateway's JSONB; the context is checked by the UNCHANGED read validator.
CREATE FUNCTION pi1_memory_rpc_private_v1.valid_tension_request(r jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog AS $$
DECLARE b jsonb:=r->'body';
BEGIN
  IF pi1_memory_rpc_private_v1.keys(r,ARRAY['version','request_id','operation','context','body']) IS NOT TRUE
    OR jsonb_typeof(r->'version') IS DISTINCT FROM 'string' OR r->>'version'<>'tension-local.4'
    OR NOT pi1_memory_rpc_private_v1.uuid_value(r->'request_id')
    OR jsonb_typeof(r->'operation') IS DISTINCT FROM 'string'
    OR pi1_memory_rpc_private_v1.valid_request(jsonb_build_object('api_version','0.1','request_id',r->'request_id',
      'operation','knowledge.get','context',r->'context','body',jsonb_build_object('record_id',r->'request_id'))) IS NOT TRUE THEN
    RETURN false;
  END IF;
  CASE r->>'operation'
    WHEN 'tension.raise' THEN
      RETURN pi1_memory_rpc_private_v1.keys(b,ARRAY['tension_id','record_ids','question'])
        AND pi1_memory_rpc_private_v1.uuid_value(b->'tension_id') AND jsonb_typeof(b->'record_ids')='array' AND jsonb_array_length(b->'record_ids')=2
        AND pi1_memory_rpc_private_v1.uuid_value(b->'record_ids'->0) AND pi1_memory_rpc_private_v1.uuid_value(b->'record_ids'->1)
        AND b->'record_ids'->0<>b->'record_ids'->1
        AND jsonb_typeof(b->'question')='string' AND length(b->>'question') BETWEEN 1 AND 300 AND b->>'question' ~ '[^[:space:]]'
        AND b->>'question' !~ '[[:cntrl:]]';
    WHEN 'tension.resolve' THEN
      IF NOT coalesce(pi1_memory_rpc_private_v1.uuid_value(b->'tension_id'),false) THEN RETURN false; END IF;
      IF b->>'outcome'='answered' AND jsonb_typeof(b->'outcome')='string' THEN
        RETURN pi1_memory_rpc_private_v1.keys(b,ARRAY['tension_id','outcome','answer_record_id'])
          AND pi1_memory_rpc_private_v1.uuid_value(b->'answer_record_id');
      END IF;
      RETURN b->>'outcome' IN ('unanswered','dismissed') AND jsonb_typeof(b->'outcome')='string'
        AND pi1_memory_rpc_private_v1.keys(b,ARRAY['tension_id','outcome']);
    WHEN 'tension.list' THEN
      RETURN pi1_memory_rpc_private_v1.keys(b,ARRAY['record_id'])
        AND (b->'record_id'='null'::jsonb OR pi1_memory_rpc_private_v1.uuid_value(b->'record_id'));
    ELSE RETURN false;
  END CASE;
END $$;

CREATE FUNCTION pi1_memory_rpc_private_v1.apply_tension(p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE ctx pi14_fixture.bindings; o uuid; b jsonb:=p_request->'body'; op text:=p_request->>'operation';
  a uuid; z uuid; t pi1_memory_rpc_control_v1.tensions; ans record; cid uuid; now3 timestamptz(3); out jsonb:='[]'::jsonb; f uuid;
BEGIN
  ctx:=pi14_fixture.current_context();
  IF ctx.owner_id IS NULL THEN RAISE EXCEPTION 'MEMORY_RPC_UNAUTHENTICATED'; END IF;
  o:=ctx.owner_id;
  -- SHARE lock through COMMIT: Grant/epoch changes and this Owner's memory writes and reviews wait for us.
  PERFORM 1 FROM pi14_core.principals p WHERE p.owner_id=o FOR SHARE;
  IF NOT FOUND THEN RAISE EXCEPTION 'MEMORY_RPC_UNAVAILABLE'; END IF;
  -- Questions of one person are decided one at a time, so "别问了", "already pending" and "already replied" cannot be raced.
  PERFORM pg_advisory_xact_lock(hashtextextended('pi1_memory_rpc_tension_v1:'||o::text,0));
  IF NOT pi1_memory_rpc_private_v1.client_valid() THEN RAISE EXCEPTION 'MEMORY_RPC_UNAUTHENTICATED'; END IF;
  cid:=pi1_memory_rpc_private_v1.bound_client_id();
  IF cid IS NULL THEN RAISE EXCEPTION 'MEMORY_RPC_UNAUTHENTICATED'; END IF;
  now3:=clock_timestamp()::timestamptz(3);

  IF op='tension.list' THEN
    f:=CASE WHEN b->'record_id'='null'::jsonb THEN NULL ELSE (b->>'record_id')::uuid END;
    -- A question is shown only while every memory it mentions is still recallable (a rejected one hides it).
    FOR t IN SELECT * FROM pi1_memory_rpc_control_v1.tensions x WHERE x.owner_id=o
        AND (f IS NULL OR f IN (x.record_lo,x.record_hi) OR f=x.answer_record_id)
        AND pi1_memory_rpc_private_v1.may_ask(o,x.record_lo) AND pi1_memory_rpc_private_v1.may_ask(o,x.record_hi)
        AND (pi1_memory_rpc_private_v1.recallable(o,x.record_lo)).basis IS NOT NULL
        AND (pi1_memory_rpc_private_v1.recallable(o,x.record_hi)).basis IS NOT NULL
        AND (x.answer_record_id IS NULL OR (pi1_memory_rpc_private_v1.recallable(o,x.answer_record_id)).basis IS NOT NULL)
      ORDER BY x.raised_at DESC, x.tension_id LIMIT 20 LOOP
      out:=out||jsonb_build_array(pi1_memory_rpc_private_v1.tension_document(t));
    END LOOP;
    RETURN jsonb_build_object('tensions',out);
  END IF;

  IF op='tension.raise' THEN
    a:=LEAST((b->'record_ids'->>0)::uuid,(b->'record_ids'->>1)::uuid); z:=GREATEST((b->'record_ids'->>0)::uuid,(b->'record_ids'->>1)::uuid);
    IF a=z THEN RAISE EXCEPTION 'MEMORY_RPC_INVALID_REQUEST'; END IF;
    -- Only about memories the caller can recall right now; anything else does not exist for this purpose.
    IF (pi1_memory_rpc_private_v1.recallable(o,a)).basis IS NULL OR (pi1_memory_rpc_private_v1.recallable(o,z)).basis IS NULL THEN
      RAISE EXCEPTION 'MEMORY_RPC_NOT_FOUND';
    END IF;
    IF NOT pi1_memory_rpc_private_v1.may_ask(o,a) OR NOT pi1_memory_rpc_private_v1.may_ask(o,z) THEN RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN'; END IF;
    -- A retry (same id, same content) is the same question; the same id with anything else is refused, never overwritten.
    SELECT * INTO t FROM pi1_memory_rpc_control_v1.tensions x WHERE (x.owner_id,x.tension_id)=(o,(b->>'tension_id')::uuid);
    IF FOUND THEN
      IF (t.record_lo,t.record_hi,t.question)<>(a,z,b->>'question') THEN RAISE EXCEPTION 'MEMORY_RPC_VERSION_CONFLICT'; END IF;
      RETURN jsonb_build_object('tension',pi1_memory_rpc_private_v1.tension_document(t),'created',false);
    END IF;
    -- Floor: once the user said "别问了" about this pair, it is never asked about again.
    IF EXISTS (SELECT 1 FROM pi1_memory_rpc_control_v1.tensions x WHERE (x.owner_id,x.record_lo,x.record_hi)=(o,a,z) AND x.state='dismissed') THEN
      RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN';
    END IF;
    -- The same question is never pending twice; settle the pending one (answered / did not reply) first.
    IF EXISTS (SELECT 1 FROM pi1_memory_rpc_control_v1.tensions x WHERE (x.owner_id,x.record_lo,x.record_hi)=(o,a,z) AND x.state='open') THEN
      RAISE EXCEPTION 'MEMORY_RPC_VERSION_CONFLICT';
    END IF;
    -- Asking again later, or several things at once, is the companion's judgement; earlier questions stay visible to it.
    INSERT INTO pi1_memory_rpc_control_v1.tensions VALUES (o,(b->>'tension_id')::uuid,a,z,b->>'question',ctx.actor_id,cid,
      now3,'open',NULL,NULL) RETURNING * INTO t;
    RETURN jsonb_build_object('tension',pi1_memory_rpc_private_v1.tension_document(t),'created',true);
  END IF;

  -- tension.resolve
  SELECT * INTO t FROM pi1_memory_rpc_control_v1.tensions x WHERE (x.owner_id,x.tension_id)=(o,(b->>'tension_id')::uuid) FOR UPDATE;
  IF NOT FOUND OR (pi1_memory_rpc_private_v1.recallable(o,t.record_lo)).basis IS NULL
    OR (pi1_memory_rpc_private_v1.recallable(o,t.record_hi)).basis IS NULL THEN RAISE EXCEPTION 'MEMORY_RPC_NOT_FOUND'; END IF;
  IF NOT pi1_memory_rpc_private_v1.may_ask(o,t.record_lo) OR NOT pi1_memory_rpc_private_v1.may_ask(o,t.record_hi) THEN
    RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN';
  END IF;
  IF b->>'outcome'='dismissed' THEN
    -- Floor: "别问了" is honoured whenever it is said (pending, unreplied or already answered; an answer is kept).
    IF t.state='dismissed' THEN RETURN jsonb_build_object('tension',pi1_memory_rpc_private_v1.tension_document(t)); END IF; -- Same outcome again.
    UPDATE pi1_memory_rpc_control_v1.tensions x SET state='dismissed',resolved_at=now3
      WHERE (x.owner_id,x.tension_id)=(o,t.tension_id) RETURNING * INTO t;
    RETURN jsonb_build_object('tension',pi1_memory_rpc_private_v1.tension_document(t));
  END IF;
  IF b->>'outcome'='unanswered' THEN
    -- "Did not reply" is a plain fact recorded by the conversation layer (no built-in deadline). Never after a reply or "别问了".
    IF t.state='unanswered' THEN RETURN jsonb_build_object('tension',pi1_memory_rpc_private_v1.tension_document(t)); END IF;
    IF t.state<>'open' THEN RAISE EXCEPTION 'MEMORY_RPC_VERSION_CONFLICT'; END IF;
    UPDATE pi1_memory_rpc_control_v1.tensions x SET state='unanswered',resolved_at=now3
      WHERE (x.owner_id,x.tension_id)=(o,t.tension_id) RETURNING * INTO t;
    RETURN jsonb_build_object('tension',pi1_memory_rpc_private_v1.tension_document(t));
  END IF;
  -- answered (also later, after "did not reply": a late answer is still their answer)
  IF (b->>'answer_record_id')::uuid IN (t.record_lo,t.record_hi) THEN RAISE EXCEPTION 'MEMORY_RPC_INVALID_REQUEST'; END IF;
  SELECT * INTO ans FROM pi1_memory_rpc_private_v1.recallable(o,(b->>'answer_record_id')::uuid);
  IF ans.basis IS NULL THEN RAISE EXCEPTION 'MEMORY_RPC_NOT_FOUND'; END IF;
  IF t.state='answered' THEN
    IF t.answer_record_id=(b->>'answer_record_id')::uuid THEN RETURN jsonb_build_object('tension',pi1_memory_rpc_private_v1.tension_document(t)); END IF;
    RAISE EXCEPTION 'MEMORY_RPC_VERSION_CONFLICT';
  END IF;
  IF t.state NOT IN ('open','unanswered') THEN RAISE EXCEPTION 'MEMORY_RPC_VERSION_CONFLICT'; END IF;
  -- The answer is the user's own words, given after being asked; a guess or an older remark cannot be passed off as it.
  IF ans.basis<>'user_stated' OR ans.created<t.raised_at THEN RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN'; END IF;
  UPDATE pi1_memory_rpc_control_v1.tensions x SET state='answered',answer_record_id=(b->>'answer_record_id')::uuid,resolved_at=now3
    WHERE (x.owner_id,x.tension_id)=(o,t.tension_id) RETURNING * INTO t;
  RETURN jsonb_build_object('tension',pi1_memory_rpc_private_v1.tension_document(t));
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.apply_tension(jsonb) OWNER TO pi1_memory_rpc_asker_v1;

-- Nothing about a memory is ever deleted (user decision, Companion §4.5 item 9): questions asked and answered, wording included, stay even if the core's unopened
-- tombstone ran, and a memory something here refers to cannot be deleted (plain foreign keys; no cascade, no erase trigger).

CREATE FUNCTION pi1_memory_rpc_private_v1.run_tension(p_profile text,p_identity jsonb,p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE expires numeric; out jsonb; result jsonb; deleted integer; error_message text; public_code text;
BEGIN
  IF session_user<>'authenticator' OR current_setting('role',true) IS DISTINCT FROM 'pi1_memory_rpc_gateway_v1'
    OR current_setting('request.method',true) IS DISTINCT FROM 'POST'
    OR current_setting('transaction_isolation')<>'read committed' THEN RAISE EXCEPTION 'MEMORY_RPC_CALLER_REQUIRED'; END IF;
  IF p_profile IS DISTINCT FROM 'supabase-https-rpc-tension.local-1-candidate'
    OR octet_length(p_request::text)>65536 OR pi1_memory_rpc_private_v1.valid_tension_request(p_request) IS NOT TRUE THEN
    RETURN jsonb_build_object('version','tension-local.4','request_id',NULL,'operation',NULL,'status','error',
      'error',jsonb_build_object('code','INVALID_REQUEST','retryable',false));
  END IF;
  BEGIN -- Subtransaction: any known failure undoes bindings and question changes together.
    expires:=pi1_memory_rpc_private_v1.bind_caller(p_identity,p_request->'context');
    out:=pi1_memory_rpc_private_v1.apply_tension(p_request);
    result:=jsonb_build_object('version','tension-local.4','request_id',p_request->'request_id','operation',p_request->>'operation',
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
    RETURN jsonb_build_object('version','tension-local.4','request_id',p_request->'request_id','operation',p_request->>'operation',
      'status','error','error',jsonb_build_object('code',public_code,'retryable',public_code='UNAVAILABLE'));
  END;
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.run_tension(text,jsonb,jsonb) OWNER TO pi1_memory_rpc_executor_v1;
CREATE FUNCTION pi1_memory_rpc_v1.tension_dispatch(p_profile text,p_identity jsonb,p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
  IF session_user<>'authenticator' OR current_user<>'pi1_memory_rpc_gateway_v1' THEN RAISE EXCEPTION 'MEMORY_RPC_CALLER_REQUIRED'; END IF;
  PERFORM set_config('response.headers','[{"Cache-Control":"no-store"}]',true);
  RETURN pi1_memory_rpc_private_v1.run_tension(p_profile,p_identity,p_request);
END $$;
ALTER FUNCTION pi1_memory_rpc_v1.tension_dispatch(text,jsonb,jsonb) OWNER TO pi14_owner;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.apply_tension(jsonb),pi1_memory_rpc_private_v1.run_tension(text,jsonb,jsonb),
  pi1_memory_rpc_private_v1.valid_tension_request(jsonb),pi1_memory_rpc_v1.tension_dispatch(text,jsonb,jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.valid_tension_request(jsonb),
  pi1_memory_rpc_private_v1.apply_tension(jsonb) TO pi1_memory_rpc_executor_v1;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.recallable(uuid,uuid),pi1_memory_rpc_private_v1.may_ask(uuid,uuid),
  pi1_memory_rpc_private_v1.tension_document(pi1_memory_rpc_control_v1.tensions) TO pi1_memory_rpc_asker_v1;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_v1.tension_dispatch(text,jsonb,jsonb),
  pi1_memory_rpc_private_v1.run_tension(text,jsonb,jsonb) TO pi1_memory_rpc_gateway_v1;
