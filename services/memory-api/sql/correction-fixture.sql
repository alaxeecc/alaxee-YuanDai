-- TEST-ONLY "you corrected it" overlay (local surface 'correction-local.3', OUTSIDE Memory API 0.1) for a FRESH synthetic
-- PostgreSQL, applied AFTER read-, write-, recall-, tension-, moment-, meaning- and timely-fixture.sql.
-- Product direction (user, 2026-11-17, Companion §4.5): memory cannot be deleted, only corrected by later memory, and the
-- correcting itself is memory. When the user negates something ("忘了这件事", "不是那样的", "我有新情况了"), the negated
-- memory is NOT hidden, NOT deleted and NOT taboo: it is still remembered, may still be recalled and brought up. The only
-- effect is that it is no longer a BASIS FOR JUDGEMENT. The negation, the words that made it and when, are kept as well.
-- Trust floors (no judgement rules):
--   * a negation is made only by the user's own words (user_stated), said AFTER the version they negate, about a memory
--     the caller can recall, with an explicit 'correct' Grant (nobody has it by default);
--   * nothing is deleted or changed by negating: the memory, its versions and every other overlay stay as they were;
--   * a negation binds the version it negated; a later revision by the user is new experience and stands on its own;
--   * a negation is withdrawn only by the user's own words said after it; the withdrawal is kept too (nothing is lost);
--   * a negation resting on words the user rejected no longer applies (the history still shows it);
--   * whoever asks whether memories may serve as a basis gets the whole story: standing, every correction, and a review
--     rejection of an AI guess. Asking is a read; it never changes anything.
--   * correction-local.1: what the user rejected in review is told in full on request (correction.rejected): the guess
--     exactly as it was, when it was rejected, marked negated. Never a basis, never re-proposed, but not concealed.
--   * "不是" in chat counts too (user choice `guess_from_chat`): an AI guess still waiting for review may be negated by
--     the user's later words, like any memory. It is not rejected (that stays the user's own review decision); it is
--     negated, told, and holds through rewordings of the guess while it still waits. Only the user lifts it: later words
--     withdrawing it, or confirming the guess themselves in review afterwards.
--   * correction-local.3 ("说过不是的，别换个说法再来", user choice `no_repeat_denied_guess`): a guess waiting for review that
--     is the same thing as a guess the user said no to (rejected in review, or negated by their words) is negated too:
--     word for word automatically; in other words when the partner records "this is the same as that" (correction.same).
--     Recognising that two guesses mean the same is the model's judgement; a link can only make it more careful (never a
--     basis), is never deleted, and holds only while the user's no holds and they have not confirmed the new guess since.
-- Tombstoning is NOT "forgetting", and the user decided there is no hard erase at all: no correction is ever deleted or
-- unlinked, and a memory a correction refers to cannot be deleted (plain foreign keys).
-- NOT a migration: never paste into Supabase/production. Synthetic data only.
DO $$ BEGIN
  IF session_user <> 'pi14_admin' OR current_setting('server_version_num') <> '170011'
    OR current_setting('listen_addresses') <> ''
    OR current_setting('pi1.memory_rpc_fixture', true) IS DISTINCT FROM 'fresh-synthetic-only'
    OR to_regprocedure('pi1_memory_rpc_private_v1.recallable(uuid,uuid)') IS NULL
    OR to_regprocedure('pi1_memory_rpc_v1.timely_dispatch(text,jsonb,jsonb)') IS NULL
    OR to_regprocedure('pi1_memory_rpc_private_v1.standing(uuid,uuid)') IS NULL THEN
    RAISE EXCEPTION 'MEMORY_RPC_CORRECTION_REQUIRES_FRESH_TIMELY_OVERLAY';
  END IF;
END $$;
ALTER TABLE pi14_core.grants DROP CONSTRAINT grants_actions_check,
  ADD CONSTRAINT grants_actions_check CHECK (cardinality(actions)>0
    AND actions <@ ARRAY['read','search','propose','revise','review','recall','ask','moment','meaning','timely','correct']::text[]);

-- "This is no longer a basis": one negation of one version of one memory, in the user's words. Never deleted by use.
CREATE TABLE pi1_memory_rpc_control_v1.corrections (
  owner_id uuid NOT NULL REFERENCES pi14_core.principals, correction_id uuid NOT NULL, -- Chosen by the caller (retry-safe).
  about_record_id uuid NOT NULL, about_version integer NOT NULL CHECK (about_version>=1),
  said_record_id uuid, state text NOT NULL CHECK (state IN ('on','withdrawn')),
  made_at timestamptz NOT NULL, made_by_client uuid NOT NULL,
  withdrawn_at timestamptz, withdrawn_by_record_id uuid,
  PRIMARY KEY (owner_id,correction_id),
  CHECK ((state='on')=(withdrawn_at IS NULL)),
  FOREIGN KEY (owner_id,about_record_id) REFERENCES pi14_core.items(owner_id,record_id),
  FOREIGN KEY (owner_id,said_record_id) REFERENCES pi14_core.items(owner_id,record_id),
  FOREIGN KEY (owner_id,withdrawn_by_record_id) REFERENCES pi14_core.items(owner_id,record_id),
  FOREIGN KEY (owner_id,made_by_client) REFERENCES pi1_memory_rpc_control_v1.clients(owner_id,client_id)
);
CREATE INDEX corrections_about ON pi1_memory_rpc_control_v1.corrections (owner_id,about_record_id);

-- "This guess is the same as one you said no to" (correction-local.3), recorded by the partner. Only ever added.
CREATE TABLE pi1_memory_rpc_control_v1.guess_links (
  owner_id uuid NOT NULL REFERENCES pi14_core.principals, link_id uuid NOT NULL, -- Chosen by the caller (retry-safe).
  record_id uuid NOT NULL, record_version integer NOT NULL CHECK (record_version>=1),
  same_as_record_id uuid NOT NULL, made_at timestamptz NOT NULL, made_by_client uuid NOT NULL,
  PRIMARY KEY (owner_id,link_id), UNIQUE (owner_id,record_id,same_as_record_id), CHECK (record_id<>same_as_record_id),
  FOREIGN KEY (owner_id,record_id) REFERENCES pi14_core.items(owner_id,record_id),
  FOREIGN KEY (owner_id,same_as_record_id) REFERENCES pi14_core.items(owner_id,record_id),
  FOREIGN KEY (owner_id,made_by_client) REFERENCES pi1_memory_rpc_control_v1.clients(owner_id,client_id)
);

CREATE ROLE pi1_memory_rpc_corrector_v1 NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
GRANT USAGE ON SCHEMA pi14_core,pi14_private,pi14_fixture,pi16_core,pi16_private,pi1_memory_rpc_private_v1,pi1_memory_rpc_control_v1 TO pi1_memory_rpc_corrector_v1;
GRANT EXECUTE ON FUNCTION pi14_fixture.current_context(),pi14_private.allowed(uuid,uuid,text,text,text,text),
  pi1_memory_rpc_private_v1.client_valid(),pi1_memory_rpc_private_v1.bound_client_id(),
  pi1_memory_rpc_private_v1.recallable(uuid,uuid),
  pi16_private.document(pi14_core.items,pi14_core.revisions,pi14_core.scopes,pi16_core.revision_metadata) TO pi1_memory_rpc_corrector_v1;
GRANT SELECT, UPDATE (data_epoch) ON pi14_core.principals TO pi1_memory_rpc_corrector_v1; -- SHARE row lock only.
CREATE POLICY rpc_corrector_owner ON pi14_core.principals FOR SELECT TO pi1_memory_rpc_corrector_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_corrector_owner_lock ON pi14_core.principals FOR UPDATE TO pi1_memory_rpc_corrector_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (false);
GRANT SELECT ON pi14_core.items,pi14_core.revisions,pi16_core.revision_metadata TO pi1_memory_rpc_corrector_v1;
CREATE POLICY rpc_corrector_items ON pi14_core.items FOR SELECT TO pi1_memory_rpc_corrector_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_corrector_revisions ON pi14_core.revisions FOR SELECT TO pi1_memory_rpc_corrector_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_corrector_metadata ON pi16_core.revision_metadata FOR SELECT TO pi1_memory_rpc_corrector_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
-- correction-local.1: a rejected guess is told in full, so its scope is read too (read-only, own Owner).
GRANT SELECT ON pi14_core.scopes TO pi1_memory_rpc_corrector_v1;
CREATE POLICY rpc_corrector_scopes ON pi14_core.scopes FOR SELECT TO pi1_memory_rpc_corrector_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
-- Read-only use of review decisions (a rejected AI guess is part of the story); every query filters by the bound Owner.
GRANT SELECT ON pi1_memory_rpc_control_v1.review_records TO pi1_memory_rpc_corrector_v1;
CREATE POLICY rpc_corrector_review_records ON pi1_memory_rpc_control_v1.review_records FOR SELECT TO pi1_memory_rpc_corrector_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
-- The ONLY table this role may change. Not DELETE: a correction is never removed by use.
GRANT SELECT, INSERT, UPDATE (state,withdrawn_at,withdrawn_by_record_id) ON pi1_memory_rpc_control_v1.corrections
  TO pi1_memory_rpc_corrector_v1;
GRANT SELECT, INSERT ON pi1_memory_rpc_control_v1.guess_links TO pi1_memory_rpc_corrector_v1; -- Never changed or deleted.

-- Correcting is permitted by an explicit 'correct' Grant on the memory's scope (nobody has it by default).
CREATE FUNCTION pi1_memory_rpc_private_v1.may_correct(o uuid,rid uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT coalesce((SELECT pi14_private.allowed(o,i.scope_id,'correct',i.domain,i.kind,i.sensitivity)
    FROM pi14_core.items i WHERE i.owner_id=o AND i.record_id=rid),false)
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.may_correct(uuid,uuid) OWNER TO pi1_memory_rpc_corrector_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.may_correct(uuid,uuid) FROM PUBLIC;

-- "不是" to a guess you never confirmed (user choice `guess_from_chat`): an AI guess still waiting for your review -- own,
-- read-allowed, in validity, its current revision not your words. Returns its basis and when this version was made.
CREATE FUNCTION pi1_memory_rpc_private_v1.pending_guess(o uuid,rid uuid,OUT basis text,OUT created timestamptz) RETURNS record
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT r.assertion_basis,m.created_at FROM pi14_core.items i
    JOIN pi14_core.revisions r ON (i.owner_id,i.record_id,i.current_version,i.current_revision_id)=(r.owner_id,r.record_id,r.version,r.revision_id)
    JOIN pi16_core.revision_metadata m ON (i.owner_id,i.record_id,i.current_version,i.current_revision_id)=(m.owner_id,m.record_id,m.version,m.revision_id)
  WHERE i.owner_id=o AND i.record_id=rid AND i.lifecycle_state='candidate' AND r.assertion_basis<>'user_stated'
    AND pi14_private.allowed(o,i.scope_id,'read',i.domain,i.kind,i.sensitivity)
    AND (m.valid_from IS NULL OR m.valid_from<=statement_timestamp()) AND (m.valid_until IS NULL OR statement_timestamp()<m.valid_until)
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.pending_guess(uuid,uuid) OWNER TO pi1_memory_rpc_corrector_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.pending_guess(uuid,uuid) FROM PUBLIC;

-- Which memories the story may be told about: recallable now, an AI guess still waiting for review, or an AI guess the
-- user rejected in review (read-allowed).
-- Returns the current version and, for a rejection, when it happened; nothing at all otherwise.
CREATE FUNCTION pi1_memory_rpc_private_v1.correctable(o uuid,rid uuid,OUT version integer,OUT rejected_at timestamptz) RETURNS record
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT i.current_version::integer,
    CASE WHEN i.lifecycle_state='rejected' THEN (SELECT v.reviewed_at FROM pi1_memory_rpc_control_v1.review_records v
      WHERE (v.owner_id,v.record_id,v.version)=(o,rid,i.current_version) AND v.decision='reject') END
  FROM pi14_core.items i
  WHERE i.owner_id=o AND i.record_id=rid AND pi1_memory_rpc_private_v1.may_correct(o,rid)
    AND ((pi1_memory_rpc_private_v1.recallable(o,rid)).basis IS NOT NULL
      OR (pi1_memory_rpc_private_v1.pending_guess(o,rid)).basis IS NOT NULL
      OR (i.lifecycle_state='rejected' AND pi14_private.allowed(o,i.scope_id,'read',i.domain,i.kind,i.sensitivity)))
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.correctable(uuid,uuid) OWNER TO pi1_memory_rpc_corrector_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.correctable(uuid,uuid) FROM PUBLIC;

-- Does this negation still apply? On, about the memory's CURRENT version, and not resting on words the user rejected.
-- (Erased words leave said_record_id NULL: the negation stays.) A "不是" to an AI GUESS also holds through later rewordings
-- while the guess still waits for review (rewording a guess you denied does not make it new; nor does relabelling whose
-- it is), unless you confirmed it yourself in review after saying "不是".
CREATE FUNCTION pi1_memory_rpc_private_v1.correction_applies(c pi1_memory_rpc_control_v1.corrections) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT c.state='on'
    AND EXISTS (SELECT 1 FROM pi14_core.items i WHERE (i.owner_id,i.record_id)=(c.owner_id,c.about_record_id)
      AND (i.current_version=c.about_version
        OR (i.lifecycle_state='candidate' AND i.current_version>c.about_version
          AND EXISTS (SELECT 1 FROM pi14_core.revisions r WHERE (r.owner_id,r.record_id,r.version)=(c.owner_id,c.about_record_id,c.about_version)
            AND r.assertion_basis<>'user_stated')
          AND NOT EXISTS (SELECT 1 FROM pi1_memory_rpc_control_v1.review_records v WHERE (v.owner_id,v.record_id)=(c.owner_id,c.about_record_id)
            AND v.decision='confirm' AND v.reviewed_at>c.made_at))))
    AND NOT EXISTS (SELECT 1 FROM pi14_core.items i WHERE (i.owner_id,i.record_id)=(c.owner_id,c.said_record_id)
      AND i.lifecycle_state='rejected')
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.correction_applies(pi1_memory_rpc_control_v1.corrections) OWNER TO pi1_memory_rpc_corrector_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.correction_applies(pi1_memory_rpc_control_v1.corrections) FROM PUBLIC;

-- When the user's own "no" to an AI GUESS holds directly: rejected in review, or negated by their words (a correction about
-- a guess version that still applies). NULL otherwise. Never through another link: a link points at the original "no".
CREATE FUNCTION pi1_memory_rpc_private_v1.guess_no_at(o uuid,rid uuid) RETURNS timestamptz
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT CASE WHEN i.lifecycle_state='rejected' THEN
      (SELECT v.reviewed_at FROM pi1_memory_rpc_control_v1.review_records v
        WHERE (v.owner_id,v.record_id,v.version)=(o,rid,i.current_version) AND v.decision='reject'
          AND EXISTS (SELECT 1 FROM pi14_core.revisions r WHERE (r.owner_id,r.record_id,r.version)=(o,rid,i.current_version)
            AND r.assertion_basis<>'user_stated'))
    ELSE (SELECT min(x.made_at) FROM pi1_memory_rpc_control_v1.corrections x
      WHERE (x.owner_id,x.about_record_id)=(o,rid) AND pi1_memory_rpc_private_v1.correction_applies(x)
        AND EXISTS (SELECT 1 FROM pi14_core.revisions r WHERE (r.owner_id,r.record_id,r.version)=(o,rid,x.about_version)
          AND r.assertion_basis<>'user_stated')) END
  FROM pi14_core.items i WHERE (i.owner_id,i.record_id)=(o,rid)
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.guess_no_at(uuid,uuid) OWNER TO pi1_memory_rpc_corrector_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.guess_no_at(uuid,uuid) FROM PUBLIC;

-- Does "the same as one you said no to" still hold? While the linked guess waits for review, the user's no to the earlier
-- guess holds, and the user has not confirmed the linked guess themselves since that no (their later decision wins; a link
-- is only the partner's judgement, so its own time does not count).
CREATE FUNCTION pi1_memory_rpc_private_v1.link_holds(l pi1_memory_rpc_control_v1.guess_links) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT EXISTS (SELECT 1 FROM pi14_core.items i WHERE (i.owner_id,i.record_id)=(l.owner_id,l.record_id) AND i.lifecycle_state='candidate')
    AND pi1_memory_rpc_private_v1.guess_no_at(l.owner_id,l.same_as_record_id) IS NOT NULL
    AND NOT EXISTS (SELECT 1 FROM pi1_memory_rpc_control_v1.review_records v WHERE (v.owner_id,v.record_id)=(l.owner_id,l.record_id)
      AND v.decision='confirm' AND v.reviewed_at>pi1_memory_rpc_private_v1.guess_no_at(l.owner_id,l.same_as_record_id))
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.link_holds(pi1_memory_rpc_control_v1.guess_links) OWNER TO pi1_memory_rpc_corrector_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.link_holds(pi1_memory_rpc_control_v1.guess_links) FROM PUBLIC;

-- Earlier guesses the user said no to that a guess waiting for review repeats WORD FOR WORD (same scope, domain, kind, title
-- and payload as the earlier guess's current version or a version their no was about), not linked already, and not
-- confirmed by the user since their no. Mechanical, so no judgement is needed; at most 20 are told.
CREATE FUNCTION pi1_memory_rpc_private_v1.repeats(o uuid,rid uuid) RETURNS TABLE(same_as_record_id uuid)
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT d.record_id FROM pi14_core.items g
    JOIN pi14_core.revisions gr ON (g.owner_id,g.record_id,g.current_version,g.current_revision_id)=(gr.owner_id,gr.record_id,gr.version,gr.revision_id)
    JOIN pi14_core.items d ON d.owner_id=g.owner_id AND d.record_id<>g.record_id
    CROSS JOIN LATERAL (SELECT pi1_memory_rpc_private_v1.guess_no_at(o,d.record_id) AS at) n
  WHERE (g.owner_id,g.record_id)=(o,rid) AND g.lifecycle_state='candidate' AND gr.assertion_basis<>'user_stated' AND n.at IS NOT NULL
    AND EXISTS (SELECT 1 FROM pi14_core.revisions dr WHERE (dr.owner_id,dr.record_id)=(o,d.record_id)
      AND (dr.scope_id,dr.domain,dr.kind,dr.title,dr.payload) IS NOT DISTINCT FROM (gr.scope_id,gr.domain,gr.kind,gr.title,gr.payload)
      AND (dr.version=d.current_version OR EXISTS (SELECT 1 FROM pi1_memory_rpc_control_v1.corrections x
        WHERE (x.owner_id,x.about_record_id,x.about_version)=(o,d.record_id,dr.version) AND pi1_memory_rpc_private_v1.correction_applies(x))))
    AND NOT EXISTS (SELECT 1 FROM pi1_memory_rpc_control_v1.guess_links l WHERE (l.owner_id,l.record_id,l.same_as_record_id)=(o,rid,d.record_id))
    AND NOT EXISTS (SELECT 1 FROM pi1_memory_rpc_control_v1.review_records v WHERE (v.owner_id,v.record_id)=(o,rid)
      AND v.decision='confirm' AND v.reviewed_at>n.at)
  ORDER BY d.record_id LIMIT 20
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.repeats(uuid,uuid) OWNER TO pi1_memory_rpc_corrector_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.repeats(uuid,uuid) FROM PUBLIC;

-- Is this guess the same as one you said no to (linked and holding, or repeated word for word)?
CREATE FUNCTION pi1_memory_rpc_private_v1.said_no_before(o uuid,rid uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT EXISTS (SELECT 1 FROM pi1_memory_rpc_control_v1.guess_links l WHERE (l.owner_id,l.record_id)=(o,rid) AND pi1_memory_rpc_private_v1.link_holds(l))
    OR EXISTS (SELECT 1 FROM pi1_memory_rpc_private_v1.repeats(o,rid))
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.said_no_before(uuid,uuid) OWNER TO pi1_memory_rpc_corrector_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.said_no_before(uuid,uuid) FROM PUBLIC;

-- The real "is this still a basis?" behind every surface that hands out memories (replacing the meaning overlay's stub; its
-- EXECUTE grants to the meaning and timely roles stay). Told with every memory handed out, WITHOUT the 'correct' Grant:
-- hiding it would let a negated memory be used as a basis. 'correct' still gates negating and reading the history.
-- Only memories those surfaces can return are asked about, so a rejected AI guess (never recallable) does not arise.
CREATE OR REPLACE FUNCTION pi1_memory_rpc_private_v1.standing(o uuid,rid uuid) RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog AS $$
  SELECT CASE WHEN EXISTS (SELECT 1 FROM pi1_memory_rpc_control_v1.corrections x
    WHERE (x.owner_id,x.about_record_id)=(o,rid) AND pi1_memory_rpc_private_v1.correction_applies(x))
    OR pi1_memory_rpc_private_v1.said_no_before(o,rid) THEN 'negated' ELSE 'basis' END
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.standing(uuid,uuid) OWNER TO pi1_memory_rpc_corrector_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.standing(uuid,uuid) FROM PUBLIC;

CREATE FUNCTION pi1_memory_rpc_private_v1.correction_document(c pi1_memory_rpc_control_v1.corrections) RETURNS jsonb
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT jsonb_build_object('correction_id',c.correction_id,'about_record_id',c.about_record_id,'about_version',c.about_version,
    -- Words the caller cannot recall now (rejected, out of scope) are not pointed to.
    'said_record_id',CASE WHEN c.said_record_id IS NOT NULL
      AND (pi1_memory_rpc_private_v1.recallable(c.owner_id,c.said_record_id)).basis IS NOT NULL THEN c.said_record_id END,
    -- correction-local.2: whether what was negated was an AI guess (not the user's words) -- such a "不是" may still apply
    -- to a later rewording of the guess while it waits for review.
    'about_guess',EXISTS (SELECT 1 FROM pi14_core.revisions r WHERE (r.owner_id,r.record_id,r.version)=(c.owner_id,c.about_record_id,c.about_version)
      AND r.assertion_basis<>'user_stated'),
    'state',c.state,'applies',pi1_memory_rpc_private_v1.correction_applies(c),
    'made_at',to_char(c.made_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'),
    'withdrawn_at',CASE WHEN c.withdrawn_at IS NULL THEN NULL ELSE to_char(c.withdrawn_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"') END,
    'withdrawn_by_record_id',CASE WHEN c.withdrawn_by_record_id IS NOT NULL
      AND (pi1_memory_rpc_private_v1.recallable(c.owner_id,c.withdrawn_by_record_id)).basis IS NOT NULL THEN c.withdrawn_by_record_id END)
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.correction_document(pi1_memory_rpc_control_v1.corrections) OWNER TO pi1_memory_rpc_corrector_v1;

CREATE FUNCTION pi1_memory_rpc_private_v1.link_document(l pi1_memory_rpc_control_v1.guess_links) RETURNS jsonb
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT jsonb_build_object('link_id',l.link_id,'record_id',l.record_id,'record_version',l.record_version,
    'same_as_record_id',l.same_as_record_id,'made_at',to_char(l.made_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'),
    'holds',pi1_memory_rpc_private_v1.link_holds(l))
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.link_document(pi1_memory_rpc_control_v1.guess_links) OWNER TO pi1_memory_rpc_corrector_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.link_document(pi1_memory_rpc_control_v1.guess_links) FROM PUBLIC;

-- Readable by the caller now (own, 'read' allowed), whatever its state.
CREATE FUNCTION pi1_memory_rpc_private_v1.readable(o uuid,rid uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT coalesce((SELECT pi14_private.allowed(o,i.scope_id,'read',i.domain,i.kind,i.sensitivity)
    FROM pi14_core.items i WHERE i.owner_id=o AND i.record_id=rid),false)
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.readable(uuid,uuid) OWNER TO pi1_memory_rpc_corrector_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.readable(uuid,uuid) FROM PUBLIC;

-- What a guess is the same as (correction-local.3), told with its story: links first (oldest first), then word-for-word
-- repeats. An earlier guess the caller cannot read now is not pointed to (record_id null), but still counts.
CREATE FUNCTION pi1_memory_rpc_private_v1.same_as_document(o uuid,rid uuid) RETURNS jsonb
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT coalesce((SELECT jsonb_agg(e ORDER BY k) FROM (
      SELECT jsonb_build_object('record_id',CASE WHEN pi1_memory_rpc_private_v1.readable(o,l.same_as_record_id) THEN l.same_as_record_id END,
        'link_id',l.link_id,'made_at',to_char(l.made_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'),
        'holds',pi1_memory_rpc_private_v1.link_holds(l)) AS e,
        '0'||to_char(date_trunc('milliseconds',l.made_at) AT TIME ZONE 'UTC','YYYYMMDDHH24MISSMS')||l.link_id::text AS k
      FROM pi1_memory_rpc_control_v1.guess_links l WHERE (l.owner_id,l.record_id)=(o,rid)
      UNION ALL
      SELECT jsonb_build_object('record_id',CASE WHEN pi1_memory_rpc_private_v1.readable(o,x.same_as_record_id) THEN x.same_as_record_id END,
        'link_id',NULL,'made_at',NULL,'holds',true),'1'||x.same_as_record_id::text
      FROM pi1_memory_rpc_private_v1.repeats(o,rid) x) y),'[]'::jsonb)
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.same_as_document(uuid,uuid) OWNER TO pi1_memory_rpc_corrector_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.same_as_document(uuid,uuid) FROM PUBLIC;

REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.correction_document(pi1_memory_rpc_control_v1.corrections) FROM PUBLIC;

-- Defense-in-depth on the trusted gateway's JSONB; the context is checked by the UNCHANGED read validator.
CREATE FUNCTION pi1_memory_rpc_private_v1.valid_correction_request(r jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog AS $$
DECLARE b jsonb:=r->'body';
BEGIN
  IF pi1_memory_rpc_private_v1.keys(r,ARRAY['version','request_id','operation','context','body']) IS NOT TRUE
    OR jsonb_typeof(r->'version') IS DISTINCT FROM 'string' OR r->>'version'<>'correction-local.3'
    OR NOT pi1_memory_rpc_private_v1.uuid_value(r->'request_id')
    OR jsonb_typeof(r->'operation') IS DISTINCT FROM 'string'
    OR jsonb_typeof(b) IS DISTINCT FROM 'object'
    OR pi1_memory_rpc_private_v1.valid_request(jsonb_build_object('api_version','0.1','request_id',r->'request_id',
      'operation','knowledge.get','context',r->'context','body',jsonb_build_object('record_id',r->'request_id'))) IS NOT TRUE THEN
    RETURN false;
  END IF;
  CASE r->>'operation'
    WHEN 'correction.record' THEN
      RETURN pi1_memory_rpc_private_v1.keys(b,ARRAY['correction_id','about_record_id','version','said_record_id'])
        AND pi1_memory_rpc_private_v1.uuid_value(b->'correction_id') AND pi1_memory_rpc_private_v1.uuid_value(b->'about_record_id')
        AND jsonb_typeof(b->'version')='number' AND (b->>'version') ~ '^[1-9][0-9]{0,8}$'
        AND pi1_memory_rpc_private_v1.uuid_value(b->'said_record_id');
    WHEN 'correction.same' THEN
      RETURN pi1_memory_rpc_private_v1.keys(b,ARRAY['link_id','record_id','version','same_as_record_id'])
        AND pi1_memory_rpc_private_v1.uuid_value(b->'link_id') AND pi1_memory_rpc_private_v1.uuid_value(b->'record_id')
        AND jsonb_typeof(b->'version')='number' AND (b->>'version') ~ '^[1-9][0-9]{0,8}$'
        AND pi1_memory_rpc_private_v1.uuid_value(b->'same_as_record_id') AND b->>'record_id'<>b->>'same_as_record_id';
    WHEN 'correction.withdraw' THEN
      RETURN pi1_memory_rpc_private_v1.keys(b,ARRAY['correction_id','said_record_id'])
        AND pi1_memory_rpc_private_v1.uuid_value(b->'correction_id') AND pi1_memory_rpc_private_v1.uuid_value(b->'said_record_id');
    WHEN 'correction.of' THEN
      RETURN pi1_memory_rpc_private_v1.keys(b,ARRAY['record_ids']) AND jsonb_typeof(b->'record_ids')='array'
        AND jsonb_array_length(b->'record_ids') BETWEEN 1 AND 20
        AND NOT EXISTS (SELECT 1 FROM jsonb_array_elements(b->'record_ids') e WHERE NOT pi1_memory_rpc_private_v1.uuid_value(e))
        AND (SELECT count(DISTINCT e) FROM jsonb_array_elements(b->'record_ids') e)=jsonb_array_length(b->'record_ids');
    WHEN 'correction.rejected' THEN
      RETURN pi1_memory_rpc_private_v1.keys(b,ARRAY['record_id','limit'])
        AND (jsonb_typeof(b->'record_id')='null' OR pi1_memory_rpc_private_v1.uuid_value(b->'record_id'))
        AND jsonb_typeof(b->'limit')='number' AND (b->>'limit') ~ '^([1-9]|1[0-9]|20)$';
    WHEN 'correction.list' THEN
      RETURN pi1_memory_rpc_private_v1.keys(b,ARRAY['limit']) AND jsonb_typeof(b->'limit')='number'
        AND (b->>'limit') ~ '^([1-9]|1[0-9]|20)$';
    ELSE RETURN false;
  END CASE;
END $$;

-- The user's own words: recallable now and user_stated (never an AI guess, even a confirmed one), with the Grant.
CREATE FUNCTION pi1_memory_rpc_private_v1.correcting_words(o uuid,rid uuid) RETURNS timestamptz
LANGUAGE plpgsql STABLE SET search_path=pg_catalog AS $$
DECLARE rc record;
BEGIN
  SELECT * INTO rc FROM pi1_memory_rpc_private_v1.recallable(o,rid);
  IF NOT FOUND OR rc.basis IS NULL THEN RAISE EXCEPTION 'MEMORY_RPC_NOT_FOUND'; END IF;
  IF rc.basis<>'user_stated' OR NOT pi1_memory_rpc_private_v1.may_correct(o,rid) THEN RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN'; END IF;
  RETURN rc.created;
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.correcting_words(uuid,uuid) OWNER TO pi1_memory_rpc_corrector_v1;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.correcting_words(uuid,uuid) FROM PUBLIC;

CREATE FUNCTION pi1_memory_rpc_private_v1.apply_correction(p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE ctx pi14_fixture.bindings; o uuid; b jsonb:=p_request->'body'; op text:=p_request->>'operation';
  cid uuid; now3 timestamptz; rid uuid; rc record; cr record; said_at timestamptz; created boolean;
  c pi1_memory_rpc_control_v1.corrections; l pi1_memory_rpc_control_v1.guess_links; result jsonb:='[]'::jsonb; e jsonb;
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
  now3:=clock_timestamp(); -- Full precision: "said after" is compared exactly; shown to the millisecond.

  IF op='correction.record' THEN
    rid:=(b->>'about_record_id')::uuid;
    -- Only what is remembered can be negated (a memory the caller can recall now), or an AI guess still waiting for your
    -- review: "不是" in chat counts too (`guess_from_chat`), without making the guess rejected.
    SELECT * INTO rc FROM pi1_memory_rpc_private_v1.recallable(o,rid);
    IF NOT FOUND OR rc.basis IS NULL THEN
      SELECT * INTO rc FROM pi1_memory_rpc_private_v1.pending_guess(o,rid);
      IF NOT FOUND OR rc.basis IS NULL THEN RAISE EXCEPTION 'MEMORY_RPC_NOT_FOUND'; END IF;
    END IF;
    IF NOT pi1_memory_rpc_private_v1.may_correct(o,rid) THEN RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN'; END IF;
    IF (SELECT i.current_version FROM pi14_core.items i WHERE (i.owner_id,i.record_id)=(o,rid)) IS DISTINCT FROM (b->>'version')::integer THEN
      RAISE EXCEPTION 'MEMORY_RPC_VERSION_CONFLICT'; -- The memory changed since it was read: that is not what was negated.
    END IF;
    said_at:=pi1_memory_rpc_private_v1.correcting_words(o,(b->>'said_record_id')::uuid);
    -- Later memory corrects earlier memory, never the other way round.
    IF said_at<=rc.created THEN RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN'; END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended('pi1_memory_rpc_corrector_v1:'||o::text||':'||rid::text,0));
    SELECT * INTO c FROM pi1_memory_rpc_control_v1.corrections x WHERE (x.owner_id,x.correction_id)=(o,(b->>'correction_id')::uuid);
    IF FOUND THEN
      -- The same correction again: the same answer. Different content under the same id is never silently replaced.
      IF (c.about_record_id,c.about_version,c.said_record_id) IS DISTINCT FROM (rid,(b->>'version')::integer,(b->>'said_record_id')::uuid) THEN
        RAISE EXCEPTION 'MEMORY_RPC_VERSION_CONFLICT';
      END IF;
      created:=false;
    ELSE
      IF (SELECT count(*) FROM pi1_memory_rpc_control_v1.corrections x WHERE (x.owner_id,x.about_record_id)=(o,rid))>=20 THEN
        RAISE EXCEPTION 'MEMORY_RPC_VERSION_CONFLICT'; -- Storage bound: at most 20 corrections per memory.
      END IF;
      INSERT INTO pi1_memory_rpc_control_v1.corrections VALUES (o,(b->>'correction_id')::uuid,rid,(b->>'version')::integer,
        (b->>'said_record_id')::uuid,'on',now3,cid,NULL,NULL) RETURNING * INTO c;
      created:=true;
    END IF;
    RETURN jsonb_build_object('correction',pi1_memory_rpc_private_v1.correction_document(c),'created',created);
  END IF;

  IF op='correction.same' THEN
    -- "This guess is the same as one you said no to" (correction-local.3). The partner's judgement; it can only make the
    -- guess negated (never a basis), changes no memory, and is never deleted.
    rid:=(b->>'record_id')::uuid;
    SELECT * INTO rc FROM pi1_memory_rpc_private_v1.pending_guess(o,rid);
    IF NOT FOUND OR rc.basis IS NULL THEN RAISE EXCEPTION 'MEMORY_RPC_NOT_FOUND'; END IF; -- Only a guess still waiting.
    IF NOT pi1_memory_rpc_private_v1.may_correct(o,rid) THEN RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN'; END IF;
    IF (SELECT i.current_version FROM pi14_core.items i WHERE (i.owner_id,i.record_id)=(o,rid)) IS DISTINCT FROM (b->>'version')::integer THEN
      RAISE EXCEPTION 'MEMORY_RPC_VERSION_CONFLICT';
    END IF;
    -- The earlier one: yours, readable, and a guess you said no to yourself (not through another link).
    IF NOT pi1_memory_rpc_private_v1.readable(o,(b->>'same_as_record_id')::uuid) THEN RAISE EXCEPTION 'MEMORY_RPC_NOT_FOUND'; END IF;
    IF NOT pi1_memory_rpc_private_v1.may_correct(o,(b->>'same_as_record_id')::uuid)
      OR pi1_memory_rpc_private_v1.guess_no_at(o,(b->>'same_as_record_id')::uuid) IS NULL THEN RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN'; END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended('pi1_memory_rpc_corrector_v1:'||o::text||':'||rid::text,0));
    SELECT * INTO l FROM pi1_memory_rpc_control_v1.guess_links x WHERE (x.owner_id,x.link_id)=(o,(b->>'link_id')::uuid);
    IF FOUND THEN
      IF (l.record_id,l.record_version,l.same_as_record_id) IS DISTINCT FROM (rid,(b->>'version')::integer,(b->>'same_as_record_id')::uuid) THEN
        RAISE EXCEPTION 'MEMORY_RPC_VERSION_CONFLICT';
      END IF;
      created:=false;
    ELSE
      IF EXISTS (SELECT 1 FROM pi1_memory_rpc_control_v1.guess_links x WHERE (x.owner_id,x.record_id,x.same_as_record_id)=(o,rid,(b->>'same_as_record_id')::uuid))
        OR (SELECT count(*) FROM pi1_memory_rpc_control_v1.guess_links x WHERE (x.owner_id,x.record_id)=(o,rid))>=20 THEN
        RAISE EXCEPTION 'MEMORY_RPC_VERSION_CONFLICT'; -- Already linked; or the storage bound (20 per guess).
      END IF;
      IF EXISTS (SELECT 1 FROM pi1_memory_rpc_control_v1.review_records v WHERE (v.owner_id,v.record_id)=(o,rid) AND v.decision='confirm'
        AND v.reviewed_at>pi1_memory_rpc_private_v1.guess_no_at(o,(b->>'same_as_record_id')::uuid)) THEN
        RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN'; -- You confirmed this guess yourself after your no: your later decision.
      END IF;
      INSERT INTO pi1_memory_rpc_control_v1.guess_links VALUES (o,(b->>'link_id')::uuid,rid,(b->>'version')::integer,
        (b->>'same_as_record_id')::uuid,now3,cid) RETURNING * INTO l;
      created:=true;
    END IF;
    RETURN jsonb_build_object('link',pi1_memory_rpc_private_v1.link_document(l),'created',created);
  END IF;

  IF op='correction.withdraw' THEN
    -- The user changed their mind again, in their own words said AFTER the negation. Both stay in the history.
    SELECT * INTO c FROM pi1_memory_rpc_control_v1.corrections x WHERE (x.owner_id,x.correction_id)=(o,(b->>'correction_id')::uuid) FOR UPDATE;
    IF NOT FOUND OR (pi1_memory_rpc_private_v1.correctable(o,c.about_record_id)).version IS NULL THEN RAISE EXCEPTION 'MEMORY_RPC_NOT_FOUND'; END IF;
    said_at:=pi1_memory_rpc_private_v1.correcting_words(o,(b->>'said_record_id')::uuid);
    IF said_at<=c.made_at THEN RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN'; END IF; -- Older words never undo a later correction.
    IF c.state='withdrawn' THEN
      IF c.withdrawn_by_record_id IS DISTINCT FROM (b->>'said_record_id')::uuid THEN RAISE EXCEPTION 'MEMORY_RPC_VERSION_CONFLICT'; END IF;
      RETURN jsonb_build_object('correction',pi1_memory_rpc_private_v1.correction_document(c),'changed',false);
    END IF;
    UPDATE pi1_memory_rpc_control_v1.corrections x SET state='withdrawn',withdrawn_at=now3,withdrawn_by_record_id=(b->>'said_record_id')::uuid
      WHERE (x.owner_id,x.correction_id)=(o,c.correction_id) RETURNING * INTO c;
    RETURN jsonb_build_object('correction',pi1_memory_rpc_private_v1.correction_document(c),'changed',true);
  END IF;

  IF op='correction.of' THEN
    -- "May these serve as a basis?" The whole story for each, in the order asked. A read: nothing changes.
    FOR e IN SELECT x FROM jsonb_array_elements(b->'record_ids') x LOOP
      rid:=(e#>>'{}')::uuid;
      SELECT * INTO cr FROM pi1_memory_rpc_private_v1.correctable(o,rid);
      IF NOT FOUND OR cr.version IS NULL THEN RAISE EXCEPTION 'MEMORY_RPC_NOT_FOUND'; END IF;
      result:=result||jsonb_build_array(jsonb_build_object('record_id',rid,'version',cr.version,
        'standing',CASE WHEN cr.rejected_at IS NOT NULL OR EXISTS (SELECT 1 FROM pi1_memory_rpc_control_v1.corrections x
          WHERE (x.owner_id,x.about_record_id)=(o,rid) AND pi1_memory_rpc_private_v1.correction_applies(x))
          OR pi1_memory_rpc_private_v1.said_no_before(o,rid) THEN 'negated' ELSE 'basis' END,
        'same_as',pi1_memory_rpc_private_v1.same_as_document(o,rid),
        'rejected_at',CASE WHEN cr.rejected_at IS NULL THEN NULL ELSE to_char(cr.rejected_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"') END,
        'corrections',(SELECT coalesce(jsonb_agg(pi1_memory_rpc_private_v1.correction_document(x) ORDER BY date_trunc('milliseconds',x.made_at),x.correction_id),'[]'::jsonb)
          FROM pi1_memory_rpc_control_v1.corrections x WHERE (x.owner_id,x.about_record_id)=(o,rid))));
    END LOOP;
    RETURN jsonb_build_object('records',result);
  END IF;

  IF op='correction.rejected' THEN
    -- What you rejected in review, told in full (correction-local.1): the guess exactly as it was, when you rejected it,
    -- and that it is not a basis. Not hidden and not taboo; the same 'correct' + 'read' Grants as the rest of the story.
    rid:=CASE WHEN jsonb_typeof(b->'record_id')='string' THEN (b->>'record_id')::uuid END;
    -- A rejected memory without its revision, scope, metadata or review decision is corruption, never an empty answer.
    IF EXISTS (SELECT 1 FROM pi14_core.items i
        LEFT JOIN pi14_core.revisions r ON (i.owner_id,i.record_id,i.current_version,i.current_revision_id)=(r.owner_id,r.record_id,r.version,r.revision_id)
        LEFT JOIN pi14_core.scopes s ON (i.owner_id,i.scope_id)=(s.owner_id,s.scope_id)
        LEFT JOIN pi16_core.revision_metadata m ON (i.owner_id,i.record_id,i.current_version,i.current_revision_id)=(m.owner_id,m.record_id,m.version,m.revision_id)
        WHERE i.owner_id=o AND i.lifecycle_state='rejected' AND (r.record_id IS NULL OR s.scope_id IS NULL OR m.record_id IS NULL
          OR NOT EXISTS (SELECT 1 FROM pi1_memory_rpc_control_v1.review_records v
            WHERE (v.owner_id,v.record_id,v.version)=(o,i.record_id,i.current_version) AND v.decision='reject'))) THEN
      RAISE EXCEPTION 'MEMORY_RPC_INTEGRITY_ERROR';
    END IF;
    SELECT coalesce(jsonb_agg(jsonb_build_object('record_id',(y.ir).record_id,'version',y.version,'standing','negated',
        'rejected_at',to_char(y.rejected_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'),
        'memory',pi16_private.document(y.ir,y.rr,y.sr,y.mr)) ORDER BY date_trunc('milliseconds',y.rejected_at) DESC,(y.ir).record_id),'[]'::jsonb)
      INTO result
      FROM (SELECT i AS ir,r AS rr,s AS sr,m AS mr,cr2.version,cr2.rejected_at FROM pi14_core.items i
        JOIN pi14_core.revisions r ON (i.owner_id,i.record_id,i.current_version,i.current_revision_id)=(r.owner_id,r.record_id,r.version,r.revision_id)
        JOIN pi14_core.scopes s ON (i.owner_id,i.scope_id)=(s.owner_id,s.scope_id)
        JOIN pi16_core.revision_metadata m ON (i.owner_id,i.record_id,i.current_version,i.current_revision_id)=(m.owner_id,m.record_id,m.version,m.revision_id)
        CROSS JOIN LATERAL pi1_memory_rpc_private_v1.correctable(o,i.record_id) cr2
        WHERE i.owner_id=o AND i.lifecycle_state='rejected' AND (rid IS NULL OR i.record_id=rid) AND cr2.rejected_at IS NOT NULL
        ORDER BY date_trunc('milliseconds',cr2.rejected_at) DESC,i.record_id LIMIT (b->>'limit')::integer) y;
    IF rid IS NOT NULL AND jsonb_array_length(result)=0 THEN RAISE EXCEPTION 'MEMORY_RPC_NOT_FOUND'; END IF;
    RETURN jsonb_build_object('rejected',result);
  END IF;

  -- correction.list: every correction about memories the story may be told about, most recent first.
  SELECT coalesce(jsonb_agg(pi1_memory_rpc_private_v1.correction_document(y) ORDER BY date_trunc('milliseconds',y.made_at) DESC,y.correction_id),'[]'::jsonb) INTO result
    FROM (SELECT * FROM pi1_memory_rpc_control_v1.corrections x WHERE x.owner_id=o
      AND (pi1_memory_rpc_private_v1.correctable(o,x.about_record_id)).version IS NOT NULL
      ORDER BY date_trunc('milliseconds',x.made_at) DESC,x.correction_id LIMIT (b->>'limit')::integer) y;
  RETURN jsonb_build_object('corrections',result);
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.apply_correction(jsonb) OWNER TO pi1_memory_rpc_corrector_v1;

-- Nothing about a memory is ever deleted (user decision, Companion §4.5 item 9): corrections stay even if the core's unopened
-- tombstone ran, and a memory something here refers to cannot be deleted (plain foreign keys; no cascade, no erase trigger).

CREATE FUNCTION pi1_memory_rpc_private_v1.run_correction(p_profile text,p_identity jsonb,p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE expires numeric; out jsonb; result jsonb; deleted integer; error_message text; public_code text;
BEGIN
  IF session_user<>'authenticator' OR current_setting('role',true) IS DISTINCT FROM 'pi1_memory_rpc_gateway_v1'
    OR current_setting('request.method',true) IS DISTINCT FROM 'POST'
    OR current_setting('transaction_isolation')<>'read committed' THEN RAISE EXCEPTION 'MEMORY_RPC_CALLER_REQUIRED'; END IF;
  IF p_profile IS DISTINCT FROM 'supabase-https-rpc-correction.local-0-candidate'
    OR octet_length(p_request::text)>65536 OR pi1_memory_rpc_private_v1.valid_correction_request(p_request) IS NOT TRUE THEN
    RETURN jsonb_build_object('version','correction-local.3','request_id',NULL,'operation',NULL,'status','error',
      'error',jsonb_build_object('code','INVALID_REQUEST','retryable',false));
  END IF;
  BEGIN -- Subtransaction: any known failure undoes bindings and changes together.
    expires:=pi1_memory_rpc_private_v1.bind_caller(p_identity,p_request->'context');
    out:=pi1_memory_rpc_private_v1.apply_correction(p_request);
    result:=jsonb_build_object('version','correction-local.3','request_id',p_request->'request_id','operation',p_request->>'operation',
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
    RETURN jsonb_build_object('version','correction-local.3','request_id',p_request->'request_id','operation',p_request->>'operation',
      'status','error','error',jsonb_build_object('code',public_code,'retryable',public_code='UNAVAILABLE'));
  END;
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.run_correction(text,jsonb,jsonb) OWNER TO pi1_memory_rpc_executor_v1;
CREATE FUNCTION pi1_memory_rpc_v1.correction_dispatch(p_profile text,p_identity jsonb,p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
  IF session_user<>'authenticator' OR current_user<>'pi1_memory_rpc_gateway_v1' THEN RAISE EXCEPTION 'MEMORY_RPC_CALLER_REQUIRED'; END IF;
  PERFORM set_config('response.headers','[{"Cache-Control":"no-store"}]',true);
  RETURN pi1_memory_rpc_private_v1.run_correction(p_profile,p_identity,p_request);
END $$;
ALTER FUNCTION pi1_memory_rpc_v1.correction_dispatch(text,jsonb,jsonb) OWNER TO pi14_owner;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.apply_correction(jsonb),pi1_memory_rpc_private_v1.run_correction(text,jsonb,jsonb),
  pi1_memory_rpc_private_v1.valid_correction_request(jsonb),pi1_memory_rpc_v1.correction_dispatch(text,jsonb,jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.valid_correction_request(jsonb),
  pi1_memory_rpc_private_v1.apply_correction(jsonb) TO pi1_memory_rpc_executor_v1;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.may_correct(uuid,uuid),pi1_memory_rpc_private_v1.correctable(uuid,uuid),
  pi1_memory_rpc_private_v1.pending_guess(uuid,uuid),pi1_memory_rpc_private_v1.guess_no_at(uuid,uuid),
  pi1_memory_rpc_private_v1.link_holds(pi1_memory_rpc_control_v1.guess_links),pi1_memory_rpc_private_v1.repeats(uuid,uuid),
  pi1_memory_rpc_private_v1.said_no_before(uuid,uuid),pi1_memory_rpc_private_v1.link_document(pi1_memory_rpc_control_v1.guess_links),
  pi1_memory_rpc_private_v1.same_as_document(uuid,uuid),pi1_memory_rpc_private_v1.readable(uuid,uuid),
  pi1_memory_rpc_private_v1.correction_applies(pi1_memory_rpc_control_v1.corrections),
  pi1_memory_rpc_private_v1.correction_document(pi1_memory_rpc_control_v1.corrections),
  pi1_memory_rpc_private_v1.correcting_words(uuid,uuid) TO pi1_memory_rpc_corrector_v1;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_v1.correction_dispatch(text,jsonb,jsonb),
  pi1_memory_rpc_private_v1.run_correction(text,jsonb,jsonb) TO pi1_memory_rpc_gateway_v1;
-- Negating is permitted on the memory's scope only via 'correct'; asking "may this serve as a basis" is the same Grant.
