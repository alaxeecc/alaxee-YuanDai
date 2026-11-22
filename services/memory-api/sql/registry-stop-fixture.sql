-- LOCAL EXTENSION ONLY. Install solely on a NEW owned registry-gateway fixture, never SQL Editor/hosted DB.
-- A receipt and its exact stop share ONE PG transaction. Function return is NOT COMMIT.
-- Labels/receipts in this same DB do NOT prove independent currentness, production control identity or recovery.
DO $$ BEGIN
  IF session_user <> 'pi14_admin' OR current_setting('server_version_num') <> '170011'
    OR current_setting('listen_addresses') <> ''
    OR current_setting('pi1.memory_rpc_fixture',true) IS DISTINCT FROM 'fresh-synthetic-only'
    OR current_setting('pi1.registry_stop_fixture',true) IS DISTINCT FROM 'fresh-registry-stop-only-v1'
    OR to_regclass('pi1_rgw_control_v1.gateway') IS NULL
    OR to_regnamespace('pi1_rgc_control_v1') IS NOT NULL
    OR to_regrole('pi1_rgc_stop_local_v1') IS NOT NULL THEN
    RAISE EXCEPTION 'RGC_FRESH_LOCAL_FIXTURE_REQUIRED';
  END IF;
END $$;
CREATE ROLE pi1_rgc_writer_v1 NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE pi1_rgc_reader_v1 NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
-- Only the test harness may give these LOCAL callers random, ephemeral login passwords.
CREATE ROLE pi1_rgc_stop_local_v1 NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE pi1_rgc_observe_local_v1 NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
GRANT CONNECT ON DATABASE postgres TO pi1_rgc_stop_local_v1,pi1_rgc_observe_local_v1;
CREATE SCHEMA pi1_rgc_control_v1 AUTHORIZATION pi14_owner;
CREATE SCHEMA pi1_rgc_private_v1 AUTHORIZATION pi14_owner;
REVOKE ALL ON SCHEMA pi1_rgc_control_v1,pi1_rgc_private_v1 FROM PUBLIC;
CREATE TABLE pi1_rgc_control_v1.target (
  singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
  target_id uuid UNIQUE NOT NULL,
  profile text NOT NULL CHECK(profile='supabase-auth-registry-read.v1-local-candidate')
);
CREATE TABLE pi1_rgc_control_v1.receipts (
  operation_id uuid PRIMARY KEY,
  target_id uuid NOT NULL REFERENCES pi1_rgc_control_v1.target(target_id),
  profile text NOT NULL CHECK(profile='supabase-auth-registry-read.v1-local-candidate'),
  before_image jsonb NOT NULL,
  after_image jsonb NOT NULL,
  operation_xid xid8 NOT NULL,
  CHECK(jsonb_typeof(before_image)='object'
    AND before_image ?& ARRAY['singleton','issuer','subject','session_id','generation','credential_epoch','enabled','state','valid_from','valid_until','max_token_seconds']
    AND before_image-ARRAY['singleton','issuer','subject','session_id','generation','credential_epoch','enabled','state','valid_from','valid_until','max_token_seconds']='{}'::jsonb),
  CHECK(jsonb_typeof(before_image->'credential_epoch')='number'
    AND (before_image->>'credential_epoch')::bigint BETWEEN 1 AND 9007199254740990),
  CHECK(after_image=before_image||jsonb_build_object('enabled',false,'state','revoked',
    'credential_epoch',(before_image->>'credential_epoch')::bigint+1))
);
ALTER TABLE pi1_rgc_control_v1.target OWNER TO pi14_owner;
ALTER TABLE pi1_rgc_control_v1.receipts OWNER TO pi14_owner;
ALTER TABLE pi1_rgc_control_v1.target ENABLE ROW LEVEL SECURITY;
ALTER TABLE pi1_rgc_control_v1.target FORCE ROW LEVEL SECURITY;
ALTER TABLE pi1_rgc_control_v1.receipts ENABLE ROW LEVEL SECURITY;
ALTER TABLE pi1_rgc_control_v1.receipts FORCE ROW LEVEL SECURITY;
CREATE POLICY target_read ON pi1_rgc_control_v1.target FOR SELECT TO pi1_rgc_writer_v1,pi1_rgc_reader_v1 USING(true);
CREATE POLICY receipt_read ON pi1_rgc_control_v1.receipts FOR SELECT TO pi1_rgc_writer_v1,pi1_rgc_reader_v1 USING(true);
CREATE POLICY receipt_insert ON pi1_rgc_control_v1.receipts FOR INSERT TO pi1_rgc_writer_v1 WITH CHECK(true);
GRANT USAGE ON SCHEMA pi1_rgc_control_v1 TO pi1_rgc_writer_v1,pi1_rgc_reader_v1;
GRANT SELECT ON pi1_rgc_control_v1.target,pi1_rgc_control_v1.receipts TO pi1_rgc_writer_v1,pi1_rgc_reader_v1;
GRANT INSERT ON pi1_rgc_control_v1.receipts TO pi1_rgc_writer_v1;
CREATE POLICY stop_read ON pi1_rgw_control_v1.gateway FOR SELECT TO pi1_rgc_writer_v1,pi1_rgc_reader_v1 USING(true);
CREATE POLICY stop_write ON pi1_rgw_control_v1.gateway FOR UPDATE TO pi1_rgc_writer_v1
  USING(true) WITH CHECK(NOT enabled AND state='revoked');
GRANT USAGE ON SCHEMA pi1_rgw_control_v1 TO pi1_rgc_writer_v1,pi1_rgc_reader_v1;
GRANT SELECT ON pi1_rgw_control_v1.gateway TO pi1_rgc_writer_v1,pi1_rgc_reader_v1;
GRANT UPDATE(enabled,state,credential_epoch) ON pi1_rgw_control_v1.gateway TO pi1_rgc_writer_v1;
CREATE FUNCTION pi1_rgc_private_v1.reject_history_rewrite() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$ BEGIN
  RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='RGC_HISTORY_REWRITE_FORBIDDEN';
END $$;
CREATE TRIGGER receipt_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON pi1_rgc_control_v1.receipts
  FOR EACH STATEMENT EXECUTE FUNCTION pi1_rgc_private_v1.reject_history_rewrite();
CREATE TRIGGER target_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON pi1_rgc_control_v1.target
  FOR EACH STATEMENT EXECUTE FUNCTION pi1_rgc_private_v1.reject_history_rewrite();

-- RS16: immediate postconditions cannot certify the final COMMIT image. Deferred work can run after function return.
-- Queue from BOTH tables: a later deferred gateway mutation queues its OWN check, even after a prior check already ran.
CREATE INDEX receipt_original_xid ON pi1_rgc_control_v1.receipts(operation_xid);
CREATE FUNCTION pi1_rgc_private_v1.check_committing_stop() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog SET TimeZone='UTC' AS $$
DECLARE current_image jsonb; own_xid xid8:=pg_current_xact_id_if_assigned();
BEGIN
  IF own_xid IS NULL THEN RETURN NULL; END IF;
  SELECT to_jsonb(g) INTO current_image FROM pi1_rgw_control_v1.gateway g WHERE singleton;
  IF EXISTS(SELECT 1 FROM pi1_rgc_control_v1.receipts r WHERE r.operation_xid=own_xid
    AND (current_image IS DISTINCT FROM r.after_image OR r.target_id IS DISTINCT FROM
      (SELECT target_id FROM pi1_rgc_control_v1.target WHERE singleton))) THEN
    RAISE EXCEPTION USING ERRCODE='40001',MESSAGE='RGC_STOP_COMMIT_POSTCONDITION_FAILED';
  END IF;
  RETURN NULL;
END $$;
ALTER FUNCTION pi1_rgc_private_v1.check_committing_stop() OWNER TO pi1_rgc_reader_v1;
CREATE CONSTRAINT TRIGGER stop_receipt_commit_check AFTER INSERT ON pi1_rgc_control_v1.receipts
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION pi1_rgc_private_v1.check_committing_stop();
CREATE CONSTRAINT TRIGGER stop_gateway_commit_check AFTER INSERT OR UPDATE ON pi1_rgw_control_v1.gateway
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION pi1_rgc_private_v1.check_committing_stop();

CREATE FUNCTION pi1_rgc_private_v1.stop_gateway(p_target uuid,p_operation uuid,p_before jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog SET TimeZone='UTC' AS $$
DECLARE
  g pi1_rgw_control_v1.gateway; expected_after jsonb; actual jsonb; target uuid; n integer; own_xid xid8;
BEGIN
  IF session_user<>'pi1_rgc_stop_local_v1' OR current_setting('transaction_isolation')<>'read committed'
    OR current_setting('transaction_read_only')<>'off' THEN
    RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='RGC_STOP_CALLER_REQUIRED';
  END IF;
  IF p_target IS NULL OR p_operation IS NULL OR p_operation::text !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$'
    OR jsonb_typeof(p_before) IS DISTINCT FROM 'object' OR octet_length(p_before::text)>8192 THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='RGC_STOP_EXPECTATION_REQUIRED';
  END IF;
  -- EXACTLY the old registry's exclusive transaction lock, BEFORE authoritative reads. Never release before settlement.
  PERFORM pg_advisory_xact_lock(1446972231,2);
  SELECT target_id INTO target FROM pi1_rgc_control_v1.target WHERE singleton;
  IF NOT FOUND OR target IS DISTINCT FROM p_target THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='RGC_STOP_TARGET_REQUIRED';
  END IF;
  IF EXISTS(SELECT 1 FROM pi1_rgc_control_v1.receipts WHERE operation_id=p_operation) THEN
    RAISE EXCEPTION USING ERRCODE='23505',MESSAGE='RGC_OPERATION_ALREADY_RECORDED'; -- NEVER replay a write to discover settlement.
  END IF;
  SELECT * INTO g FROM pi1_rgw_control_v1.gateway WHERE singleton;
  IF NOT FOUND OR to_jsonb(g) IS DISTINCT FROM p_before OR (NOT g.enabled AND g.state='revoked') THEN
    RAISE EXCEPTION USING ERRCODE='40001',MESSAGE='RGC_STOP_PREIMAGE_MISMATCH';
  END IF;
  IF g.credential_epoch>=9007199254740991 THEN
    RAISE EXCEPTION USING ERRCODE='54000',MESSAGE='RGC_STOP_EPOCH_EXHAUSTED';
  END IF;
  expected_after:=p_before||jsonb_build_object('enabled',false,'state','revoked','credential_epoch',g.credential_epoch+1);
  UPDATE pi1_rgw_control_v1.gateway AS current SET enabled=false,state='revoked',credential_epoch=g.credential_epoch+1
    WHERE singleton AND to_jsonb(current)=p_before;
  GET DIAGNOSTICS n=ROW_COUNT;
  SELECT to_jsonb(current) INTO actual FROM pi1_rgw_control_v1.gateway AS current WHERE singleton;
  IF n<>1 OR actual IS DISTINCT FROM expected_after THEN
    RAISE EXCEPTION USING ERRCODE='40001',MESSAGE='RGC_STOP_POSTCONDITION_FAILED';
  END IF;
  own_xid:=pg_current_xact_id();
  INSERT INTO pi1_rgc_control_v1.receipts(operation_id,target_id,profile,before_image,after_image,operation_xid)
    VALUES(p_operation,p_target,'supabase-auth-registry-read.v1-local-candidate',p_before,expected_after,own_xid);
  SELECT to_jsonb(r) INTO actual FROM pi1_rgc_control_v1.receipts r WHERE operation_id=p_operation;
  IF actual IS DISTINCT FROM jsonb_build_object('operation_id',p_operation,'target_id',p_target,
    'profile','supabase-auth-registry-read.v1-local-candidate','before_image',p_before,'after_image',expected_after,'operation_xid',own_xid) THEN
    RAISE EXCEPTION USING ERRCODE='40001',MESSAGE='RGC_STOP_RECEIPT_POSTCONDITION_FAILED';
  END IF;
  -- A receipt trigger may itself touch the registration. Check the real complete row AGAIN, not only RETURNING.
  SELECT to_jsonb(current) INTO actual FROM pi1_rgw_control_v1.gateway AS current WHERE singleton;
  IF actual IS DISTINCT FROM expected_after THEN
    RAISE EXCEPTION USING ERRCODE='40001',MESSAGE='RGC_STOP_POSTCONDITION_FAILED';
  END IF;
  RETURN jsonb_build_object('disposition','STOP_APPLIED_IN_CALLER_TX','operation_id',p_operation,
    'target_id',p_target,'before_image',p_before,'after_image',expected_after,'authorization_granted',false);
END $$;
ALTER FUNCTION pi1_rgc_private_v1.stop_gateway(uuid,uuid,jsonb) OWNER TO pi1_rgc_writer_v1;

CREATE FUNCTION pi1_rgc_private_v1.observe_stop(p_target uuid,p_operation uuid,p_before jsonb,p_after jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog SET TimeZone='UTC' AS $$
DECLARE
  r pi1_rgc_control_v1.receipts; target uuid; current_image jsonb; status text;
BEGIN
  IF session_user<>'pi1_rgc_observe_local_v1' OR current_setting('transaction_isolation')<>'read committed'
    OR current_setting('transaction_read_only')<>'on' THEN
    RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='RGC_OBSERVER_CALLER_REQUIRED';
  END IF;
  IF p_target IS NULL OR p_operation IS NULL OR jsonb_typeof(p_before) IS DISTINCT FROM 'object'
    OR octet_length(p_before::text)>8192 OR jsonb_typeof(p_before->'credential_epoch') IS DISTINCT FROM 'number'
    OR (p_before->>'credential_epoch' ~ '^[1-9][0-9]{0,15}$') IS NOT TRUE THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='RGC_OBSERVATION_EXPECTATION_REQUIRED';
  END IF;
  IF (p_before->>'credential_epoch')::bigint NOT BETWEEN 1 AND 9007199254740990
    OR p_after IS DISTINCT FROM p_before||jsonb_build_object('enabled',false,'state','revoked',
      'credential_epoch',(p_before->>'credential_epoch')::bigint+1) THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='RGC_OBSERVATION_EXPECTATION_REQUIRED';
  END IF;
  -- Read-only bounded observation may WAIT/timeout; lack of receipt NEVER proves rollback or permits resubmission.
  PERFORM pg_advisory_xact_lock_shared(1446972231,2);
  SELECT target_id INTO target FROM pi1_rgc_control_v1.target WHERE singleton;
  IF NOT FOUND OR target IS DISTINCT FROM p_target THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='RGC_OBSERVATION_TARGET_REQUIRED';
  END IF;
  SELECT to_jsonb(g) INTO current_image FROM pi1_rgw_control_v1.gateway g WHERE singleton;
  SELECT * INTO r FROM pi1_rgc_control_v1.receipts WHERE operation_id=p_operation;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('profile','supabase-auth-registry-read.v1-local-candidate','target_id',p_target,
      'operation_id',p_operation,'status','UNRESOLVED','before_image',NULL,'after_image',NULL,'current_image',current_image,'operation_xid',NULL);
  END IF;
  IF r.target_id IS DISTINCT FROM p_target OR r.profile<>'supabase-auth-registry-read.v1-local-candidate'
    OR r.before_image IS DISTINCT FROM p_before OR r.after_image IS DISTINCT FROM p_after
    OR r.operation_xid=pg_current_xact_id_if_assigned() THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='RGC_RECEIPT_MISMATCH';
  END IF;
  status:=CASE WHEN current_image=p_after THEN 'EXACT_COMMITTED_CURRENT_MATCH' ELSE 'EXACT_COMMITTED_CURRENT_DIFFERS' END;
  RETURN jsonb_build_object('profile',r.profile,'target_id',p_target,'operation_id',p_operation,'status',status,
    'before_image',r.before_image,'after_image',r.after_image,'current_image',current_image,'operation_xid',r.operation_xid::text);
END $$;
ALTER FUNCTION pi1_rgc_private_v1.observe_stop(uuid,uuid,jsonb,jsonb) OWNER TO pi1_rgc_reader_v1;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA pi1_rgc_private_v1 FROM PUBLIC;
GRANT USAGE ON SCHEMA pi1_rgc_private_v1 TO pi1_rgc_stop_local_v1,pi1_rgc_observe_local_v1;
GRANT EXECUTE ON FUNCTION pi1_rgc_private_v1.stop_gateway(uuid,uuid,jsonb) TO pi1_rgc_stop_local_v1;
GRANT EXECUTE ON FUNCTION pi1_rgc_private_v1.observe_stop(uuid,uuid,jsonb,jsonb) TO pi1_rgc_observe_local_v1;
