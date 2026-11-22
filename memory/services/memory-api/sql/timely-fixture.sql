-- TEST-ONLY "bring it up at the right time" overlay (local surface 'timely-local.3', OUTSIDE Memory API 0.1) for a FRESH
-- synthetic PostgreSQL, applied AFTER read-, write-, recall-, tension-, moment- and meaning-fixture.sql.
-- Product direction (Companion §4.5/§4.6, user choice "timely_recall"): remember to mention what matters when it matters
-- (a check-up you said is next Wednesday; before Mother's Day, that your mum loves orchids), with restraint and under
-- the user's control. This overlay does NOT decide to speak: it answers "what might be worth recalling now, and why",
-- with the cues (a date the user said, or closeness in meaning to the current occasion) and what happened the previous
-- times it was brought up (moments and reactions). Whether, when and how to say anything is the model's judgement.
-- Deliberately NO judgement rules (no frequency limits, no "remind N days before", no relevance threshold). Trust floors:
--   * only memories the caller can recall now, with an explicit 'timely' Grant (nobody has it by default);
--   * a date cue must be words the user actually said in that memory's current text (never an invented reason), bound to
--     that revision; a date interpretation is never silently replaced;
--   * "don't bring this up" / "don't remind me of anything for a while" are the user's OWN words (user_stated) and hold
--     until the user's own LATER words lift them; a quiet is never lost through a permission change;
--   * nothing is erased: date cues and quiets stay, and so do the links to the words; quiets based on words the user
--     rejected no longer apply.
-- Hush (user choice "do_not_mention", Companion §4.6 item 1): "别再提复查了", said ONCE about one memory, holds wherever
-- the partner would bring that memory up on its own, not only here: no new gentle question about it (tension-local,
-- enforced below on the questions table) and no joke about it (banter-local.1). Only your own later words lift it.
-- NOT a migration: never paste into Supabase/production. Synthetic data only.
DO $$ BEGIN
  IF session_user <> 'pi14_admin' OR current_setting('server_version_num') <> '170011'
    OR current_setting('listen_addresses') <> ''
    OR current_setting('pi1.memory_rpc_fixture', true) IS DISTINCT FROM 'fresh-synthetic-only'
    OR to_regprocedure('pi1_memory_rpc_private_v1.recallable(uuid,uuid)') IS NULL
    OR to_regprocedure('pi1_memory_rpc_v1.moment_dispatch(text,jsonb,jsonb)') IS NULL
    OR to_regprocedure('pi1_memory_rpc_v1.meaning_dispatch(text,jsonb,jsonb)') IS NULL THEN
    RAISE EXCEPTION 'MEMORY_RPC_TIMELY_REQUIRES_FRESH_MEANING_OVERLAY';
  END IF;
END $$;
ALTER TABLE pi14_core.grants DROP CONSTRAINT grants_actions_check,
  ADD CONSTRAINT grants_actions_check CHECK (cardinality(actions)>0
    AND actions <@ ARRAY['read','search','propose','revise','review','recall','ask','moment','meaning','timely']::text[]);

-- A time the user said in a memory ("下周三", "5月12号"), read as a date on their device. Derived from that revision.
CREATE TABLE pi1_memory_rpc_control_v1.timely_anchors (
  owner_id uuid NOT NULL, record_id uuid NOT NULL,
  words text NOT NULL CHECK (length(words) BETWEEN 1 AND 40 AND words !~ '[[:cntrl:]]' AND words ~ '[^[:space:]]'),
  version integer NOT NULL CHECK (version>=1),
  on_date date NOT NULL, yearly boolean NOT NULL,
  anchored_by_client uuid NOT NULL, anchored_at timestamptz(3) NOT NULL,
  PRIMARY KEY (owner_id,record_id,words),
  FOREIGN KEY (owner_id,record_id) REFERENCES pi14_core.items(owner_id,record_id),
  FOREIGN KEY (owner_id,anchored_by_client) REFERENCES pi1_memory_rpc_control_v1.clients(owner_id,client_id)
);
-- "Don't bring this up" (about one memory) or "don't remind me of anything" (about_record_id NULL), in the user's words.
CREATE TABLE pi1_memory_rpc_control_v1.timely_quiets (
  owner_id uuid NOT NULL REFERENCES pi14_core.principals, quiet_id uuid NOT NULL, -- Chosen by the caller (retry-safe).
  about_record_id uuid, said_record_id uuid, until date,
  state text NOT NULL CHECK (state IN ('on','lifted')),
  lifted_by_record_id uuid, set_at timestamptz(3) NOT NULL, lifted_at timestamptz(3),
  PRIMARY KEY (owner_id,quiet_id),
  CHECK ((state='on')=(lifted_at IS NULL)),
  FOREIGN KEY (owner_id,about_record_id) REFERENCES pi14_core.items(owner_id,record_id),
  FOREIGN KEY (owner_id,said_record_id) REFERENCES pi14_core.items(owner_id,record_id),
  FOREIGN KEY (owner_id,lifted_by_record_id) REFERENCES pi14_core.items(owner_id,record_id)
);
CREATE INDEX timely_quiets_about ON pi1_memory_rpc_control_v1.timely_quiets (owner_id,about_record_id);

CREATE ROLE pi1_memory_rpc_timely_v1 NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
GRANT USAGE ON SCHEMA pi14_core,pi14_private,pi14_fixture,pi16_core,pi1_memory_rpc_private_v1,pi1_memory_rpc_control_v1 TO pi1_memory_rpc_timely_v1;
GRANT EXECUTE ON FUNCTION pi14_fixture.current_context(),pi14_private.allowed(uuid,uuid,text,text,text,text),
  pi1_memory_rpc_private_v1.client_valid(),pi1_memory_rpc_private_v1.bound_client_id(),
  pi1_memory_rpc_private_v1.recallable(uuid,uuid),pi1_memory_rpc_private_v1.may_mean(uuid,uuid),
  pi1_memory_rpc_private_v1.meaning_vector(jsonb,text),pi1_memory_rpc_private_v1.may_note(uuid,uuid),
  pi1_memory_rpc_private_v1.moment_visible(uuid,uuid) TO pi1_memory_rpc_timely_v1;
GRANT SELECT, UPDATE (data_epoch) ON pi14_core.principals TO pi1_memory_rpc_timely_v1; -- SHARE row lock only.
CREATE POLICY rpc_timely_owner ON pi14_core.principals FOR SELECT TO pi1_memory_rpc_timely_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_timely_owner_lock ON pi14_core.principals FOR UPDATE TO pi1_memory_rpc_timely_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (false);
GRANT SELECT ON pi14_core.items,pi14_core.revisions,pi16_core.revision_metadata TO pi1_memory_rpc_timely_v1;
CREATE POLICY rpc_timely_items ON pi14_core.items FOR SELECT TO pi1_memory_rpc_timely_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_timely_revisions ON pi14_core.revisions FOR SELECT TO pi1_memory_rpc_timely_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_timely_metadata ON pi16_core.revision_metadata FOR SELECT TO pi1_memory_rpc_timely_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
-- Read-only use of the meaning and moment overlays (every query below filters by the bound Owner).
GRANT SELECT ON pi1_memory_rpc_control_v1.meaning_models,pi1_memory_rpc_control_v1.meaning_vectors,
  pi1_memory_rpc_control_v1.moments,pi1_memory_rpc_control_v1.moment_about,pi1_memory_rpc_control_v1.moment_reactions
  TO pi1_memory_rpc_timely_v1;
-- The ONLY tables this role may change. No memory is writable.
GRANT SELECT, INSERT, UPDATE ON pi1_memory_rpc_control_v1.timely_anchors,pi1_memory_rpc_control_v1.timely_quiets
  TO pi1_memory_rpc_timely_v1;

-- Timing help is permitted by an explicit 'timely' Grant on the memory's scope (nobody has it by default).
CREATE FUNCTION pi1_memory_rpc_private_v1.may_time(o uuid,rid uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT coalesce((SELECT pi14_private.allowed(o,i.scope_id,'timely',i.domain,i.kind,i.sensitivity)
    FROM pi14_core.items i WHERE i.owner_id=o AND i.record_id=rid),false)
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.may_time(uuid,uuid) OWNER TO pi1_memory_rpc_timely_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.may_time(uuid,uuid) FROM PUBLIC;

-- A quiet applies until lifted, until its own end day, or unless the words it rests on were rejected by the user.
-- (Forgotten words leave said_record_id NULL: the quiet stays. A permission change never ends a quiet.)
CREATE FUNCTION pi1_memory_rpc_private_v1.quiet_applies(q pi1_memory_rpc_control_v1.timely_quiets,today date) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT q.state='on' AND (q.until IS NULL OR q.until>=today)
    AND NOT EXISTS (SELECT 1 FROM pi14_core.items i WHERE (i.owner_id,i.record_id)=(q.owner_id,q.said_record_id)
      AND i.lifecycle_state='rejected')
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.quiet_applies(pi1_memory_rpc_control_v1.timely_quiets,date) OWNER TO pi1_memory_rpc_timely_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.quiet_applies(pi1_memory_rpc_control_v1.timely_quiets,date) FROM PUBLIC;

-- May this memory be offered as worth recalling now? Recallable, permitted, and not quieted by the user.
CREATE FUNCTION pi1_memory_rpc_private_v1.timely_eligible(o uuid,rid uuid,today date) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT (pi1_memory_rpc_private_v1.recallable(o,rid)).basis IS NOT NULL AND pi1_memory_rpc_private_v1.may_time(o,rid)
    AND NOT EXISTS (SELECT 1 FROM pi1_memory_rpc_control_v1.timely_quiets q
      WHERE (q.owner_id,q.about_record_id)=(o,rid) AND pi1_memory_rpc_private_v1.quiet_applies(q,today))
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.timely_eligible(uuid,uuid,date) OWNER TO pi1_memory_rpc_timely_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.timely_eligible(uuid,uuid,date) FROM PUBLIC;

-- Hush: the latest "别再提这个了" about this memory that still applies. Its last day ("这几天别提了") is your day; with no
-- "today" from the device, the server keeps it one day longer rather than one day shorter. A quiet about everything
-- ("这几天别提醒我了") is about reminders and stays here; it is not a hush about any one memory.
CREATE FUNCTION pi1_memory_rpc_private_v1.hush_of(o uuid,rid uuid) RETURNS pi1_memory_rpc_control_v1.timely_quiets
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog AS $$
  SELECT q.* FROM pi1_memory_rpc_control_v1.timely_quiets q
  WHERE q.owner_id=o AND q.about_record_id=rid
    AND pi1_memory_rpc_private_v1.quiet_applies(q,(statement_timestamp() AT TIME ZONE 'UTC')::date-1)
  ORDER BY q.set_at DESC, q.quiet_id DESC LIMIT 1
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.hush_of(uuid,uuid) OWNER TO pi1_memory_rpc_timely_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.hush_of(uuid,uuid) FROM PUBLIC;
-- The hush as other surfaces show it next to their answer, or NULL when there is none.
CREATE FUNCTION pi1_memory_rpc_private_v1.hush_document(o uuid,rid uuid) RETURNS jsonb
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog AS $$
  SELECT CASE WHEN h.quiet_id IS NOT NULL THEN jsonb_build_object('quiet_id',h.quiet_id,
    'said_record_id',CASE WHEN (pi1_memory_rpc_private_v1.recallable(o,h.said_record_id)).basis IS NOT NULL THEN h.said_record_id END,
    'until',CASE WHEN h.until IS NULL THEN NULL ELSE to_char(h.until,'YYYY-MM-DD') END,
    'set_at',to_char(h.set_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"')) END
  FROM pi1_memory_rpc_private_v1.hush_of(o,rid) h
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.hush_document(uuid,uuid) OWNER TO pi1_memory_rpc_timely_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.hush_document(uuid,uuid) FROM PUBLIC;
-- Floor on the gentle question (tension-local): no NEW question about a memory you said not to bring up. Questions
-- asked before stay (history), and answering or "别问了" are never blocked.
CREATE FUNCTION pi1_memory_rpc_private_v1.hush_question() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN
  IF (pi1_memory_rpc_private_v1.hush_of(NEW.owner_id,NEW.record_lo)).quiet_id IS NOT NULL
    OR (pi1_memory_rpc_private_v1.hush_of(NEW.owner_id,NEW.record_hi)).quiet_id IS NOT NULL THEN
    RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN';
  END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.hush_question() OWNER TO pi1_memory_rpc_timely_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.hush_question() FROM PUBLIC;
CREATE TRIGGER pi1_hush_question BEFORE INSERT ON pi1_memory_rpc_control_v1.tensions
  FOR EACH ROW EXECUTE FUNCTION pi1_memory_rpc_private_v1.hush_question();

-- The next day a yearly date comes round (29 February falls on 28 February in other years).
CREATE FUNCTION pi1_memory_rpc_private_v1.next_yearly(d date,today date) RETURNS date
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog AS $$
  SELECT CASE WHEN x>=today THEN x ELSE (d+make_interval(years=>extract(year FROM today)::integer+1-extract(year FROM d)::integer))::date END
  FROM (SELECT (d+make_interval(years=>extract(year FROM today)::integer-extract(year FROM d)::integer))::date AS x) s
$$;

-- What happened the last times it was brought up: the moments (moment-local.0) about it and whether you replied.
-- Facts only; reading anything into them is the model's job.
CREATE FUNCTION pi1_memory_rpc_private_v1.timely_brought_up(o uuid,rid uuid) RETURNS jsonb
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT coalesce(jsonb_agg(x.doc ORDER BY x.at DESC,x.moment_id),'[]'::jsonb) FROM (
    SELECT m.moment_id,m.recorded_at AS at,jsonb_build_object('moment_id',m.moment_id,'kind',m.kind,
      'at',to_char(m.recorded_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'),
      'reaction',CASE
        WHEN EXISTS (SELECT 1 FROM pi1_memory_rpc_control_v1.moment_reactions r WHERE (r.owner_id,r.moment_id)=(o,m.moment_id)
          AND r.type='words' AND (pi1_memory_rpc_private_v1.recallable(o,r.record_id)).basis IS NOT NULL) THEN 'words'
        WHEN EXISTS (SELECT 1 FROM pi1_memory_rpc_control_v1.moment_reactions r WHERE (r.owner_id,r.moment_id)=(o,m.moment_id)
          AND r.type='no_reply') THEN 'no_reply'
        ELSE NULL END) AS doc
    FROM pi1_memory_rpc_control_v1.moments m
    JOIN pi1_memory_rpc_control_v1.moment_about a ON (a.owner_id,a.moment_id)=(m.owner_id,m.moment_id)
    WHERE m.owner_id=o AND a.record_id=rid AND pi1_memory_rpc_private_v1.moment_visible(o,m.moment_id)
    ORDER BY m.recorded_at DESC,m.moment_id LIMIT 3) x
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.timely_brought_up(uuid,uuid) OWNER TO pi1_memory_rpc_timely_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.timely_brought_up(uuid,uuid) FROM PUBLIC;

CREATE FUNCTION pi1_memory_rpc_private_v1.quiet_document(q pi1_memory_rpc_control_v1.timely_quiets) RETURNS jsonb
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT jsonb_build_object('quiet_id',q.quiet_id,'about_record_id',q.about_record_id,
    -- Words the caller cannot recall (e.g. rejected) are not pointed to.
    'said_record_id',CASE WHEN q.said_record_id IS NOT NULL
      AND (pi1_memory_rpc_private_v1.recallable(q.owner_id,q.said_record_id)).basis IS NOT NULL THEN q.said_record_id END,
    'until',CASE WHEN q.until IS NULL THEN NULL ELSE to_char(q.until,'YYYY-MM-DD') END,'state',q.state,
    'set_at',to_char(q.set_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'),
    'lifted_at',CASE WHEN q.lifted_at IS NULL THEN NULL ELSE to_char(q.lifted_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"') END,
    'lifted_by_record_id',CASE WHEN q.lifted_by_record_id IS NOT NULL
      AND (pi1_memory_rpc_private_v1.recallable(q.owner_id,q.lifted_by_record_id)).basis IS NOT NULL THEN q.lifted_by_record_id END)
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.quiet_document(pi1_memory_rpc_control_v1.timely_quiets) OWNER TO pi1_memory_rpc_timely_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.quiet_document(pi1_memory_rpc_control_v1.timely_quiets) FROM PUBLIC;

-- Defense-in-depth on the trusted gateway's JSONB; the context is checked by the UNCHANGED read validator.
CREATE FUNCTION pi1_memory_rpc_private_v1.date_value(v jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog AS $$
BEGIN
  IF jsonb_typeof(v) IS DISTINCT FROM 'string' OR (v#>>'{}') !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' THEN RETURN false; END IF;
  RETURN to_char((v#>>'{}')::date,'YYYY-MM-DD')=(v#>>'{}');
EXCEPTION WHEN OTHERS THEN RETURN false;
END $$;
CREATE FUNCTION pi1_memory_rpc_private_v1.valid_timely_request(r jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog AS $$
DECLARE b jsonb:=r->'body'; m jsonb;
BEGIN
  IF pi1_memory_rpc_private_v1.keys(r,ARRAY['version','request_id','operation','context','body']) IS NOT TRUE
    OR jsonb_typeof(r->'version') IS DISTINCT FROM 'string' OR r->>'version'<>'timely-local.3'
    OR NOT pi1_memory_rpc_private_v1.uuid_value(r->'request_id')
    OR jsonb_typeof(r->'operation') IS DISTINCT FROM 'string'
    OR jsonb_typeof(b) IS DISTINCT FROM 'object'
    OR pi1_memory_rpc_private_v1.valid_request(jsonb_build_object('api_version','0.1','request_id',r->'request_id',
      'operation','knowledge.get','context',r->'context','body',jsonb_build_object('record_id',r->'request_id'))) IS NOT TRUE THEN
    RETURN false;
  END IF;
  CASE r->>'operation'
    WHEN 'timely.anchor' THEN
      RETURN pi1_memory_rpc_private_v1.keys(b,ARRAY['record_id','version','words','on','yearly'])
        AND pi1_memory_rpc_private_v1.uuid_value(b->'record_id')
        AND jsonb_typeof(b->'version')='number' AND (b->>'version') ~ '^[1-9][0-9]{0,8}$'
        AND jsonb_typeof(b->'words')='string' AND length(b->>'words') BETWEEN 1 AND 40
        AND (b->>'words') !~ '[[:cntrl:]]' AND (b->>'words') ~ '[^[:space:]]'
        AND pi1_memory_rpc_private_v1.date_value(b->'on') AND jsonb_typeof(b->'yearly')='boolean';
    WHEN 'timely.candidates' THEN
      m:=b->'meaning';
      RETURN pi1_memory_rpc_private_v1.keys(b,ARRAY['today','horizon_days','meaning','limit'])
        AND pi1_memory_rpc_private_v1.date_value(b->'today')
        AND jsonb_typeof(b->'horizon_days')='number' AND (b->>'horizon_days') ~ '^([0-9]|[12][0-9]|30)$'
        AND jsonb_typeof(b->'limit')='number' AND (b->>'limit') ~ '^([1-9]|10)$'
        AND (jsonb_typeof(m)='null' OR (pi1_memory_rpc_private_v1.keys(m,ARRAY['model_id','vector'])
          AND jsonb_typeof(m->'model_id')='string' AND (m->>'model_id') ~ '^[A-Za-z0-9._@:-]{1,100}$'
          AND jsonb_typeof(m->'vector')='string' AND length(m->>'vector') BETWEEN 8 AND 15359));
    WHEN 'timely.quiet' THEN
      RETURN pi1_memory_rpc_private_v1.keys(b,ARRAY['quiet_id','about_record_id','said_record_id','until'])
        AND pi1_memory_rpc_private_v1.uuid_value(b->'quiet_id') AND pi1_memory_rpc_private_v1.uuid_value(b->'said_record_id')
        AND (jsonb_typeof(b->'about_record_id')='null' OR pi1_memory_rpc_private_v1.uuid_value(b->'about_record_id'))
        AND (jsonb_typeof(b->'until')='null' OR pi1_memory_rpc_private_v1.date_value(b->'until'));
    WHEN 'timely.lift' THEN
      RETURN pi1_memory_rpc_private_v1.keys(b,ARRAY['quiet_id','said_record_id'])
        AND pi1_memory_rpc_private_v1.uuid_value(b->'quiet_id') AND pi1_memory_rpc_private_v1.uuid_value(b->'said_record_id');
    WHEN 'timely.quiets' THEN
      RETURN pi1_memory_rpc_private_v1.keys(b,ARRAY['today']) AND pi1_memory_rpc_private_v1.date_value(b->'today');
    ELSE RETURN false;
  END CASE;
END $$;

-- The user's own words: recallable now and user_stated (never an AI guess, even a confirmed one).
CREATE FUNCTION pi1_memory_rpc_private_v1.user_words(o uuid,rid uuid) RETURNS timestamptz
LANGUAGE plpgsql STABLE SET search_path=pg_catalog AS $$
DECLARE rc record;
BEGIN
  SELECT * INTO rc FROM pi1_memory_rpc_private_v1.recallable(o,rid);
  IF NOT FOUND OR rc.basis IS NULL THEN RAISE EXCEPTION 'MEMORY_RPC_NOT_FOUND'; END IF;
  IF rc.basis<>'user_stated' OR NOT pi1_memory_rpc_private_v1.may_time(o,rid) THEN RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN'; END IF;
  RETURN rc.created;
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.user_words(uuid,uuid) OWNER TO pi1_memory_rpc_timely_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.user_words(uuid,uuid) FROM PUBLIC;

CREATE FUNCTION pi1_memory_rpc_private_v1.apply_timely(p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE ctx pi14_fixture.bindings; o uuid; b jsonb:=p_request->'body'; op text:=p_request->>'operation';
  cid uuid; now3 timestamptz(3); server_day date; today date; rid uuid; cur integer; txt text; created boolean;
  a pi1_memory_rpc_control_v1.timely_anchors; q pi1_memory_rpc_control_v1.timely_quiets; vec real[]; model text;
  lim integer; horizon integer; said_at timestamptz; result jsonb;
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
  server_day:=(statement_timestamp() AT TIME ZONE 'UTC')::date;

  IF op='timely.anchor' THEN
    rid:=(b->>'record_id')::uuid;
    IF (pi1_memory_rpc_private_v1.recallable(o,rid)).basis IS NULL THEN RAISE EXCEPTION 'MEMORY_RPC_NOT_FOUND'; END IF;
    IF NOT pi1_memory_rpc_private_v1.may_time(o,rid) THEN RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN'; END IF;
    SELECT i.current_version,r.title||' '||coalesce(r.payload::text,'') INTO cur,txt FROM pi14_core.items i
      JOIN pi14_core.revisions r ON (i.owner_id,i.record_id,i.current_version,i.current_revision_id)=(r.owner_id,r.record_id,r.version,r.revision_id)
      WHERE (i.owner_id,i.record_id)=(o,rid);
    IF cur IS DISTINCT FROM (b->>'version')::integer THEN RAISE EXCEPTION 'MEMORY_RPC_VERSION_CONFLICT'; END IF;
    -- Never an invented reason: the time must be words the user actually said in this memory.
    IF strpos(txt,b->>'words')=0 THEN RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN'; END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended('pi1_memory_rpc_timely_v1:anchor:'||o::text||':'||rid::text,0));
    SELECT * INTO a FROM pi1_memory_rpc_control_v1.timely_anchors x WHERE (x.owner_id,x.record_id,x.words)=(o,rid,b->>'words');
    IF FOUND AND a.version=cur THEN
      -- Same reading again: the same anchor. A different reading of the same words is never silently replaced.
      IF (a.on_date,a.yearly)<>((b->>'on')::date,(b->>'yearly')::boolean) THEN RAISE EXCEPTION 'MEMORY_RPC_VERSION_CONFLICT'; END IF;
      created:=false;
    ELSE
      IF NOT FOUND AND (SELECT count(*) FROM pi1_memory_rpc_control_v1.timely_anchors x
          WHERE (x.owner_id,x.record_id)=(o,rid) AND x.version=cur)>=5 THEN
        RAISE EXCEPTION 'MEMORY_RPC_VERSION_CONFLICT'; -- Storage bound: at most 5 times per memory revision.
      END IF;
      -- New, or derived from an older revision of the memory: (re)computed from the current text.
      INSERT INTO pi1_memory_rpc_control_v1.timely_anchors AS x VALUES (o,rid,b->>'words',cur,(b->>'on')::date,(b->>'yearly')::boolean,cid,now3)
        ON CONFLICT (owner_id,record_id,words) DO UPDATE SET version=excluded.version,on_date=excluded.on_date,
          yearly=excluded.yearly,anchored_by_client=excluded.anchored_by_client,anchored_at=excluded.anchored_at
          WHERE x.version<excluded.version
        RETURNING * INTO a;
      IF NOT FOUND THEN RAISE EXCEPTION 'MEMORY_RPC_VERSION_CONFLICT'; END IF;
      created:=true;
    END IF;
    RETURN jsonb_build_object('anchor',jsonb_build_object('record_id',a.record_id,'version',a.version,'words',a.words,
      'on',to_char(a.on_date,'YYYY-MM-DD'),'yearly',a.yearly,
      'anchored_at',to_char(a.anchored_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"')),'created',created);
  END IF;

  IF op IN ('timely.candidates','timely.quiets') THEN
    today:=(b->>'today')::date; -- The user's own calendar day: within one day of the server's UTC day.
    IF abs(today-server_day)>1 THEN RAISE EXCEPTION 'MEMORY_RPC_INVALID_REQUEST'; END IF;
  END IF;

  IF op='timely.quiets' THEN
    -- Everything the user asked not to be reminded of (most recent first), so they can see and change it.
    SELECT coalesce(jsonb_agg(pi1_memory_rpc_private_v1.quiet_document(x) ORDER BY x.set_at DESC,x.quiet_id),'[]'::jsonb) INTO result
      FROM (SELECT * FROM pi1_memory_rpc_control_v1.timely_quiets y WHERE y.owner_id=o
        AND (y.about_record_id IS NULL OR (pi1_memory_rpc_private_v1.recallable(o,y.about_record_id)).basis IS NOT NULL)
        ORDER BY y.set_at DESC,y.quiet_id LIMIT 20) x;
    RETURN jsonb_build_object('quiets',result);
  END IF;

  IF op='timely.candidates' THEN
    -- "Don't remind me of anything for a while": nothing at all is offered.
    SELECT * INTO q FROM pi1_memory_rpc_control_v1.timely_quiets x WHERE x.owner_id=o AND x.about_record_id IS NULL
      AND pi1_memory_rpc_private_v1.quiet_applies(x,today) ORDER BY x.set_at DESC,x.quiet_id LIMIT 1;
    IF FOUND THEN
      RETURN jsonb_build_object('quiet',jsonb_build_object('quiet_id',q.quiet_id,
        'until',CASE WHEN q.until IS NULL THEN NULL ELSE to_char(q.until,'YYYY-MM-DD') END),'candidates','[]'::jsonb);
    END IF;
    lim:=(b->>'limit')::integer; horizon:=(b->>'horizon_days')::integer;
    IF jsonb_typeof(b->'meaning')='object' THEN
      model:=b->'meaning'->>'model_id';
      vec:=pi1_memory_rpc_private_v1.meaning_vector(b->'meaning'->'vector',model);
      IF vec IS NULL THEN RAISE EXCEPTION 'MEMORY_RPC_INVALID_REQUEST'; END IF;
    END IF;
    WITH dated AS (
      SELECT x.record_id,x.words,CASE WHEN x.yearly THEN pi1_memory_rpc_private_v1.next_yearly(x.on_date,today) ELSE x.on_date END AS next_on
      FROM pi1_memory_rpc_control_v1.timely_anchors x JOIN pi14_core.items i ON (i.owner_id,i.record_id)=(x.owner_id,x.record_id)
      WHERE x.owner_id=o AND x.version=i.current_version), -- Only times read from the CURRENT text.
    date_cues AS (
      SELECT d.record_id,min(d.next_on-today) AS soonest,
        jsonb_agg(jsonb_build_object('type','date','words',d.words,'on',to_char(d.next_on,'YYYY-MM-DD'),'days_away',d.next_on-today)
          ORDER BY d.next_on,d.words COLLATE "C") AS cues
      FROM dated d WHERE d.next_on BETWEEN today AND today+horizon
        AND pi1_memory_rpc_private_v1.timely_eligible(o,d.record_id,today)
      GROUP BY d.record_id),
    meaning_cues AS (
      SELECT s.record_id,s.score FROM (
        SELECT v.record_id,round((SELECT sum(x::float8*y::float8) FROM unnest(v.vector,vec) AS t(x,y))::numeric,6)::float8 AS score
        FROM pi1_memory_rpc_control_v1.meaning_vectors v JOIN pi14_core.items i ON (i.owner_id,i.record_id)=(v.owner_id,v.record_id)
        WHERE vec IS NOT NULL AND v.owner_id=o AND v.model_id=model AND v.version=i.current_version
          AND pi1_memory_rpc_private_v1.may_mean(o,v.record_id)
          AND pi1_memory_rpc_private_v1.timely_eligible(o,v.record_id,today)) s
      ORDER BY s.score DESC,s.record_id LIMIT lim),
    merged AS (
      SELECT coalesce(d.record_id,m.record_id) AS record_id,d.soonest,m.score,
        coalesce(d.cues,'[]'::jsonb)||CASE WHEN m.record_id IS NULL THEN '[]'::jsonb
          ELSE jsonb_build_array(jsonb_build_object('type','meaning','score',m.score)) END AS cues
      FROM date_cues d FULL JOIN meaning_cues m ON d.record_id=m.record_id
      ORDER BY d.soonest ASC NULLS LAST,m.score DESC NULLS LAST,coalesce(d.record_id,m.record_id) LIMIT lim)
    SELECT coalesce(jsonb_agg(jsonb_build_object('record_id',x.record_id,'version',i.current_version,'cues',x.cues,
        'brought_up',pi1_memory_rpc_private_v1.timely_brought_up(o,x.record_id),
        'standing',pi1_memory_rpc_private_v1.standing(o,x.record_id), -- Negated is offered too: not taboo, not a basis.
        'tone',pi1_memory_rpc_private_v1.tone_now(o,x.record_id), -- A joke is offered as a joke ("那次你开玩笑说……").
        'source',pi1_memory_rpc_private_v1.source_now(o,x.record_id)) -- A guess as a guess ("我猜你可能……", timely-local.3).
        ORDER BY x.soonest ASC NULLS LAST,x.score DESC NULLS LAST,x.record_id),'[]'::jsonb) INTO result
      FROM merged x JOIN pi14_core.items i ON (i.owner_id,i.record_id)=(o,x.record_id);
    -- Ordering is only an order (sooner dates, then closer meaning); whether any of it is worth saying is not decided here.
    RETURN jsonb_build_object('quiet',NULL,'candidates',result);
  END IF;

  IF op='timely.quiet' THEN
    said_at:=pi1_memory_rpc_private_v1.user_words(o,(b->>'said_record_id')::uuid);
    IF jsonb_typeof(b->'about_record_id')='string' THEN
      rid:=(b->>'about_record_id')::uuid;
      IF (pi1_memory_rpc_private_v1.recallable(o,rid)).basis IS NULL THEN RAISE EXCEPTION 'MEMORY_RPC_NOT_FOUND'; END IF;
      IF NOT pi1_memory_rpc_private_v1.may_time(o,rid) THEN RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN'; END IF;
    END IF;
    IF jsonb_typeof(b->'until')='string' AND (b->>'until')::date<server_day-1 THEN RAISE EXCEPTION 'MEMORY_RPC_INVALID_REQUEST'; END IF;
    INSERT INTO pi1_memory_rpc_control_v1.timely_quiets VALUES (o,(b->>'quiet_id')::uuid,rid,(b->>'said_record_id')::uuid,
      (b->>'until')::date,'on',NULL,now3,NULL)
      ON CONFLICT (owner_id,quiet_id) DO NOTHING RETURNING * INTO q;
    created:=FOUND;
    IF NOT created THEN
      SELECT * INTO q FROM pi1_memory_rpc_control_v1.timely_quiets x WHERE (x.owner_id,x.quiet_id)=(o,(b->>'quiet_id')::uuid);
      IF (q.about_record_id,q.said_record_id,q.until) IS DISTINCT FROM (rid,(b->>'said_record_id')::uuid,(b->>'until')::date) THEN
        RAISE EXCEPTION 'MEMORY_RPC_VERSION_CONFLICT';
      END IF;
    END IF;
    RETURN jsonb_build_object('quiet',pi1_memory_rpc_private_v1.quiet_document(q),'created',created);
  END IF;

  -- timely.lift: the user changed their mind, in their own words said AFTER the quiet.
  SELECT * INTO q FROM pi1_memory_rpc_control_v1.timely_quiets x WHERE (x.owner_id,x.quiet_id)=(o,(b->>'quiet_id')::uuid) FOR UPDATE;
  IF NOT FOUND OR (q.about_record_id IS NOT NULL AND (pi1_memory_rpc_private_v1.recallable(o,q.about_record_id)).basis IS NULL) THEN
    RAISE EXCEPTION 'MEMORY_RPC_NOT_FOUND';
  END IF;
  said_at:=pi1_memory_rpc_private_v1.user_words(o,(b->>'said_record_id')::uuid);
  IF said_at<=q.set_at THEN RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN'; END IF; -- Older words never undo a later request.
  IF q.state='lifted' THEN
    IF q.lifted_by_record_id IS DISTINCT FROM (b->>'said_record_id')::uuid THEN RAISE EXCEPTION 'MEMORY_RPC_VERSION_CONFLICT'; END IF;
    RETURN jsonb_build_object('quiet',pi1_memory_rpc_private_v1.quiet_document(q),'changed',false);
  END IF;
  UPDATE pi1_memory_rpc_control_v1.timely_quiets x SET state='lifted',lifted_by_record_id=(b->>'said_record_id')::uuid,lifted_at=now3
    WHERE (x.owner_id,x.quiet_id)=(o,q.quiet_id) RETURNING * INTO q;
  RETURN jsonb_build_object('quiet',pi1_memory_rpc_private_v1.quiet_document(q),'changed',true);
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.apply_timely(jsonb) OWNER TO pi1_memory_rpc_timely_v1;

-- Nothing about a memory is ever deleted (user decision, Companion §4.5 item 9): date cues and quiets stay even if the core's unopened
-- tombstone ran, and a memory something here refers to cannot be deleted (plain foreign keys; no cascade, no erase trigger).

CREATE FUNCTION pi1_memory_rpc_private_v1.run_timely(p_profile text,p_identity jsonb,p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE expires numeric; out jsonb; result jsonb; deleted integer; error_message text; public_code text;
BEGIN
  IF session_user<>'authenticator' OR current_setting('role',true) IS DISTINCT FROM 'pi1_memory_rpc_gateway_v1'
    OR current_setting('request.method',true) IS DISTINCT FROM 'POST'
    OR current_setting('transaction_isolation')<>'read committed' THEN RAISE EXCEPTION 'MEMORY_RPC_CALLER_REQUIRED'; END IF;
  IF p_profile IS DISTINCT FROM 'supabase-https-rpc-timely.local-0-candidate'
    OR octet_length(p_request::text)>65536 OR pi1_memory_rpc_private_v1.valid_timely_request(p_request) IS NOT TRUE THEN
    RETURN jsonb_build_object('version','timely-local.3','request_id',NULL,'operation',NULL,'status','error',
      'error',jsonb_build_object('code','INVALID_REQUEST','retryable',false));
  END IF;
  BEGIN -- Subtransaction: any known failure undoes bindings and changes together.
    expires:=pi1_memory_rpc_private_v1.bind_caller(p_identity,p_request->'context');
    out:=pi1_memory_rpc_private_v1.apply_timely(p_request);
    result:=jsonb_build_object('version','timely-local.3','request_id',p_request->'request_id','operation',p_request->>'operation',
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
    RETURN jsonb_build_object('version','timely-local.3','request_id',p_request->'request_id','operation',p_request->>'operation',
      'status','error','error',jsonb_build_object('code',public_code,'retryable',public_code='UNAVAILABLE'));
  END;
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.run_timely(text,jsonb,jsonb) OWNER TO pi1_memory_rpc_executor_v1;
CREATE FUNCTION pi1_memory_rpc_v1.timely_dispatch(p_profile text,p_identity jsonb,p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
  IF session_user<>'authenticator' OR current_user<>'pi1_memory_rpc_gateway_v1' THEN RAISE EXCEPTION 'MEMORY_RPC_CALLER_REQUIRED'; END IF;
  PERFORM set_config('response.headers','[{"Cache-Control":"no-store"}]',true);
  RETURN pi1_memory_rpc_private_v1.run_timely(p_profile,p_identity,p_request);
END $$;
ALTER FUNCTION pi1_memory_rpc_v1.timely_dispatch(text,jsonb,jsonb) OWNER TO pi14_owner;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.apply_timely(jsonb),pi1_memory_rpc_private_v1.run_timely(text,jsonb,jsonb),
  pi1_memory_rpc_private_v1.valid_timely_request(jsonb),pi1_memory_rpc_private_v1.date_value(jsonb),
  pi1_memory_rpc_private_v1.next_yearly(date,date),pi1_memory_rpc_v1.timely_dispatch(text,jsonb,jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.valid_timely_request(jsonb),pi1_memory_rpc_private_v1.date_value(jsonb),
  pi1_memory_rpc_private_v1.apply_timely(jsonb) TO pi1_memory_rpc_executor_v1;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.may_time(uuid,uuid),
  pi1_memory_rpc_private_v1.quiet_applies(pi1_memory_rpc_control_v1.timely_quiets,date),
  pi1_memory_rpc_private_v1.timely_eligible(uuid,uuid,date),pi1_memory_rpc_private_v1.next_yearly(date,date),
  pi1_memory_rpc_private_v1.timely_brought_up(uuid,uuid),
  pi1_memory_rpc_private_v1.quiet_document(pi1_memory_rpc_control_v1.timely_quiets),
  pi1_memory_rpc_private_v1.user_words(uuid,uuid),pi1_memory_rpc_private_v1.standing(uuid,uuid),
  pi1_memory_rpc_private_v1.tone_now(uuid,uuid),pi1_memory_rpc_private_v1.source_now(uuid,uuid) TO pi1_memory_rpc_timely_v1;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_v1.timely_dispatch(text,jsonb,jsonb),
  pi1_memory_rpc_private_v1.run_timely(text,jsonb,jsonb) TO pi1_memory_rpc_gateway_v1;
