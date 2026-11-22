-- TEST-ONLY "nothing is ever erased" guard (local 'keep-local.0', OUTSIDE Memory API 0.1) for a FRESH synthetic
-- PostgreSQL, applied LAST: after read-, write-, recall-, tension-, moment-, meaning-, timely- and correction-fixture.sql.
-- Product decision (user, 2026-11-17, Companion §4.5 item 9): memory cannot be deleted, only corrected by later memory, and
-- the correcting is memory too. Asked whether a separate "erase completely" should exist (e.g. a password saved by mistake),
-- the user answered: no, nothing is deleted. This guard turns that into a database fact instead of a convention:
--   * a memory is never deleted, never tombstoned, and its words are never erased or rewritten: revisions are append-only;
--   * what the user and companion lived through together is never deleted either: review decisions, revision reasons,
--     source/time metadata, questions asked and answered, moments and reactions, "don't bring it up", corrections, and
--     "this guess is the same as one you said no to" (correction-local.3);
--   * the refusal holds for every role, the database administrator included, and for wholesale TRUNCATE (CASCADE too);
--   * ordinary life is unaffected: new memories, revisions (a new version beside the old), reviews, corrections, answers.
-- Not guarded, because they are not memory but numbers derived from it and may be rebuilt: meaning vectors, date cues,
-- idempotency receipts, sessions/bindings. The older overlays' "erase together" triggers stay in place but can no longer
-- fire: the tombstone or deletion that would start them is refused before anything happens.
-- Limit (stated, not hidden): a superuser can still drop or disable triggers; that is a platform/operator question.
-- NOT a migration: never paste into Supabase/production. Synthetic data only.
DO $$ BEGIN
  IF session_user <> 'pi14_admin' OR current_setting('server_version_num') <> '170011'
    OR current_setting('listen_addresses') <> ''
    OR current_setting('pi1.memory_rpc_fixture', true) IS DISTINCT FROM 'fresh-synthetic-only'
    OR to_regprocedure('pi1_memory_rpc_v1.correction_dispatch(text,jsonb,jsonb)') IS NULL THEN
    RAISE EXCEPTION 'MEMORY_KEEP_REQUIRES_FRESH_CORRECTION_OVERLAY';
  END IF;
END $$;

CREATE FUNCTION pi1_memory_rpc_private_v1.never_erased() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
  RAISE EXCEPTION USING ERRCODE='P0001', MESSAGE='PI1_MEMORY_NEVER_ERASED',
    DETAIL=format('%s on %I.%I', TG_OP, TG_TABLE_SCHEMA, TG_TABLE_NAME);
END $$;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.never_erased() FROM PUBLIC;

-- The memory itself: never deleted, never tombstoned. Other changes (a new version, a review) go on as before.
CREATE TRIGGER pi1_keep_items_delete BEFORE DELETE ON pi14_core.items
  FOR EACH STATEMENT EXECUTE FUNCTION pi1_memory_rpc_private_v1.never_erased();
CREATE TRIGGER pi1_keep_items_truncate BEFORE TRUNCATE ON pi14_core.items
  FOR EACH STATEMENT EXECUTE FUNCTION pi1_memory_rpc_private_v1.never_erased();
CREATE TRIGGER pi1_keep_items_tombstone BEFORE UPDATE OF lifecycle_state ON pi14_core.items
  FOR EACH ROW WHEN (NEW.lifecycle_state='tombstoned') EXECUTE FUNCTION pi1_memory_rpc_private_v1.never_erased();

-- What was said, version by version: append-only. No update, no deletion, and no new version that erases the words.
CREATE TRIGGER pi1_keep_revisions_change BEFORE UPDATE OR DELETE ON pi14_core.revisions
  FOR EACH STATEMENT EXECUTE FUNCTION pi1_memory_rpc_private_v1.never_erased();
CREATE TRIGGER pi1_keep_revisions_truncate BEFORE TRUNCATE ON pi14_core.revisions
  FOR EACH STATEMENT EXECUTE FUNCTION pi1_memory_rpc_private_v1.never_erased();
CREATE TRIGGER pi1_keep_revisions_erased BEFORE INSERT ON pi14_core.revisions
  FOR EACH ROW WHEN (NEW.body_erased_at IS NOT NULL) EXECUTE FUNCTION pi1_memory_rpc_private_v1.never_erased();

-- Everything lived through together: never deleted (updates that their own overlays allow, e.g. an answer, go on).
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['pi16_core.revision_metadata', 'pi1_memory_rpc_control_v1.review_records',
    'pi1_memory_rpc_control_v1.revision_reasons', 'pi1_memory_rpc_control_v1.tensions', 'pi1_memory_rpc_control_v1.moments',
    'pi1_memory_rpc_control_v1.moment_about', 'pi1_memory_rpc_control_v1.moment_reactions',
    'pi1_memory_rpc_control_v1.timely_quiets', 'pi1_memory_rpc_control_v1.corrections', 'pi1_memory_rpc_control_v1.guess_links'] LOOP
    EXECUTE format('CREATE TRIGGER pi1_keep_delete BEFORE DELETE ON %s FOR EACH STATEMENT EXECUTE FUNCTION pi1_memory_rpc_private_v1.never_erased()', t);
    EXECUTE format('CREATE TRIGGER pi1_keep_truncate BEFORE TRUNCATE ON %s FOR EACH STATEMENT EXECUTE FUNCTION pi1_memory_rpc_private_v1.never_erased()', t);
  END LOOP;
END $$;
