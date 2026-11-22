-- CANDIDATE, LOCAL SYNTHETIC OVERLAY ONLY. Not a cloud migration, production bootstrap or retention commitment.
-- Requires the UNCHANGED read overlay (read-fixture.sql) in the same freshly owned, TCP-disabled PG 17.11.
-- Enables ONLY knowledge.propose / knowledge.revise (always written as 'candidate') and knowledge.review
-- (candidate -> active/rejected, only from Clients enrolled as the user's own review surface). History, deletion,
-- deprecation and Source/Evidence authorization/exposure are NOT implemented here.
DO $$ BEGIN
  IF session_user <> 'pi14_admin' OR current_setting('server_version_num') <> '170011'
    OR current_setting('listen_addresses') <> ''
    OR current_setting('pi1.memory_rpc_fixture', true) IS DISTINCT FROM 'fresh-synthetic-only'
    OR to_regprocedure('pi1_memory_rpc_v1.read_dispatch(text,jsonb,jsonb)') IS NULL THEN
    RAISE EXCEPTION 'MEMORY_RPC_WRITE_FRESH_LOCAL_FIXTURE_REQUIRED';
  END IF;
END $$;
-- Separate least-privilege role for data changes; the read executor gains no table write privilege.
CREATE ROLE pi1_memory_rpc_writer_v1 NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
-- Only this separate role may make a record active/rejected; the writer role can never activate anything.
CREATE ROLE pi1_memory_rpc_reviewer_v1 NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
-- This fresh synthetic target adds an explicit 'review' Grant action (PI-1.4 listed only four). Nothing grants it by default.
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid='pi14_core.grants'::regclass AND conname='grants_actions_check') THEN
    RAISE EXCEPTION 'MEMORY_RPC_WRITE_UNEXPECTED_GRANT_SCHEMA';
  END IF;
END $$;
ALTER TABLE pi14_core.grants DROP CONSTRAINT grants_actions_check,
  ADD CONSTRAINT grants_actions_check CHECK (cardinality(actions)>0 AND actions <@ ARRAY['read','search','propose','revise','review']::text[]);

-- Trusted, explicitly inserted synthetic policy. No default key version, secret or retention window.
CREATE TABLE pi1_memory_rpc_control_v1.write_policy (
  singleton boolean PRIMARY KEY CHECK (singleton),
  fingerprint_contract text NOT NULL CHECK (fingerprint_contract='alaxee.idempotency-fingerprint:0.1'),
  key_version text NOT NULL CHECK (key_version ~ '^[a-z0-9][a-z0-9._-]{0,31}$'),
  receipt_window interval NOT NULL CHECK (receipt_window>interval '0' AND receipt_window<=interval '30 days')
);
-- Used-key ledger: (Owner, Actor, operation, HMAC(key)) -> request digest + minimal receipt. No body, raw key or request_id.
CREATE TABLE pi1_memory_rpc_control_v1.used_keys (
  owner_id uuid NOT NULL, actor_id uuid NOT NULL,
  operation text NOT NULL CHECK (operation IN ('knowledge.propose','knowledge.revise','knowledge.review')),
  key_digest text NOT NULL CHECK (key_digest ~ '^[0-9a-f]{64}$'),
  fingerprint_contract text NOT NULL CHECK (fingerprint_contract='alaxee.idempotency-fingerprint:0.1'),
  key_version text NOT NULL CHECK (key_version ~ '^[a-z0-9][a-z0-9._-]{0,31}$'),
  request_digest text NOT NULL CHECK (request_digest ~ '^[0-9a-f]{64}$'),
  record_id uuid NOT NULL, revision_id uuid NOT NULL,
  version bigint NOT NULL CHECK (version BETWEEN 1 AND 9007199254740991),
  outcome text NOT NULL CHECK (outcome IN ('created','revised','unchanged','confirmed','rejected')),
  lifecycle_state text NOT NULL CHECK (lifecycle_state IN ('candidate','active','deprecated','rejected')),
  policy_version bigint NOT NULL CHECK (policy_version BETWEEN 1 AND 9007199254740991),
  receipt_deadline timestamptz NOT NULL,
  PRIMARY KEY (owner_id,actor_id,operation,key_digest),
  FOREIGN KEY (owner_id,actor_id) REFERENCES pi14_core.actors,
  FOREIGN KEY (owner_id,record_id,version,revision_id) REFERENCES pi14_core.revisions(owner_id,record_id,version,revision_id),
  CHECK ((operation='knowledge.propose' AND outcome='created' AND version=1 AND lifecycle_state='candidate')
      OR (operation='knowledge.revise' AND outcome IN ('revised','unchanged') AND lifecycle_state<>'rejected' AND (outcome<>'revised' OR lifecycle_state='candidate'))
      OR (operation='knowledge.review' AND ((outcome='confirmed' AND lifecycle_state='active') OR (outcome='rejected' AND lifecycle_state='rejected'))))
);
-- Explicit enrollment of the Clients that ARE the user's own confirmation surface. Agent/model Clients are never
-- enrolled, so a model cannot confirm (or self-confirm) anything. Authority data: changes bump the policy epoch.
CREATE TABLE pi1_memory_rpc_control_v1.review_clients (
  owner_id uuid NOT NULL, client_id uuid NOT NULL,
  PRIMARY KEY (owner_id,client_id),
  FOREIGN KEY (owner_id,client_id) REFERENCES pi1_memory_rpc_control_v1.clients
);
-- Server-bound record of each review (who, through which Client, when, and a digest of the reviewed content).
-- A 'reject' row is also the minimal marker that blocks automatic re-proposal of the identical content.
-- NOT exposed by any read operation yet: the read layer still shows no Evidence and no user_confirmed basis.
CREATE TABLE pi1_memory_rpc_control_v1.review_records (
  owner_id uuid NOT NULL, record_id uuid NOT NULL, version bigint NOT NULL, revision_id uuid NOT NULL,
  decision text NOT NULL CHECK (decision IN ('confirm','reject')),
  reviewer_actor_id uuid NOT NULL, client_id uuid NOT NULL, reviewed_at timestamptz NOT NULL,
  content_digest text NOT NULL CHECK (content_digest ~ '^[0-9a-f]{64}$'),
  PRIMARY KEY (owner_id,record_id,version),
  FOREIGN KEY (owner_id,record_id,version,revision_id) REFERENCES pi14_core.revisions(owner_id,record_id,version,revision_id),
  FOREIGN KEY (owner_id,reviewer_actor_id) REFERENCES pi14_core.actors,
  FOREIGN KEY (owner_id,client_id) REFERENCES pi1_memory_rpc_control_v1.clients
);
CREATE INDEX review_records_rejected_content ON pi1_memory_rpc_control_v1.review_records (owner_id,content_digest) WHERE decision='reject';
-- The validated reason_code is persisted, not silently dropped. Not exposed by any active read operation.
CREATE TABLE pi1_memory_rpc_control_v1.revision_reasons (
  owner_id uuid NOT NULL, record_id uuid NOT NULL, version bigint NOT NULL,
  reason_code text NOT NULL CHECK (reason_code IN ('correction','new_information','scope_change')),
  PRIMARY KEY (owner_id,record_id,version),
  FOREIGN KEY (owner_id,record_id,version) REFERENCES pi14_core.revisions(owner_id,record_id,version)
);
DO $$ DECLARE n text; BEGIN
  FOREACH n IN ARRAY ARRAY['write_policy','used_keys','revision_reasons','review_clients','review_records'] LOOP
    EXECUTE format('ALTER TABLE pi1_memory_rpc_control_v1.%I OWNER TO pi14_owner',n);
    EXECUTE format('ALTER TABLE pi1_memory_rpc_control_v1.%I ENABLE ROW LEVEL SECURITY',n);
    EXECUTE format('ALTER TABLE pi1_memory_rpc_control_v1.%I FORCE ROW LEVEL SECURITY',n);
  END LOOP;
END $$;
CREATE TRIGGER rpc_policy_epoch AFTER INSERT OR UPDATE OR DELETE ON pi1_memory_rpc_control_v1.review_clients
  FOR EACH ROW EXECUTE FUNCTION pi16_private.bump_epoch('policy');
-- Client of THIS backend/transaction's binding (executor-owned; the binding policy is the executor's).
CREATE FUNCTION pi1_memory_rpc_private_v1.bound_client_id() RETURNS uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog AS $$
  SELECT b.client_id FROM pi1_memory_rpc_control_v1.bound_clients b
  WHERE b.backend_pid=pg_backend_pid() AND b.transaction_id=pg_current_xact_id() AND b.session_login=session_user
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.bound_client_id() OWNER TO pi1_memory_rpc_executor_v1;
CREATE FUNCTION pi1_memory_rpc_private_v1.content_digest(dom text,k text,title text,payload jsonb,sid uuid) RETURNS text
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog AS $$
  SELECT encode(sha256(convert_to(jsonb_build_object('domain',dom,'kind',k,'title',title,'payload',payload,'scope_id',sid)::text,'UTF8')),'hex')
$$;

GRANT USAGE ON SCHEMA pi14_core,pi14_private,pi14_fixture,pi16_core,pi1_memory_rpc_control_v1,pi1_memory_rpc_private_v1 TO pi1_memory_rpc_writer_v1;
GRANT EXECUTE ON FUNCTION pi14_fixture.current_context(),pi14_private.allowed(uuid,uuid,text,text,text,text),
  pi1_memory_rpc_private_v1.client_valid() TO pi1_memory_rpc_writer_v1;
-- Row locks need an UPDATE privilege; WITH CHECK (false) forbids actually updating the Owner row.
GRANT SELECT, UPDATE (data_epoch) ON pi14_core.principals TO pi1_memory_rpc_writer_v1;
CREATE POLICY rpc_writer_owner ON pi14_core.principals FOR SELECT TO pi1_memory_rpc_writer_v1 USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_writer_owner_lock ON pi14_core.principals FOR UPDATE TO pi1_memory_rpc_writer_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (false);
GRANT SELECT ON pi14_core.scopes TO pi1_memory_rpc_writer_v1;
CREATE POLICY rpc_writer_scopes ON pi14_core.scopes FOR SELECT TO pi1_memory_rpc_writer_v1 USING (owner_id=(pi14_fixture.current_context()).owner_id);
GRANT SELECT, INSERT, UPDATE (current_version,current_revision_id,scope_id,domain,kind,sensitivity,lifecycle_state) ON pi14_core.items TO pi1_memory_rpc_writer_v1;
CREATE POLICY rpc_writer_items_select ON pi14_core.items FOR SELECT TO pi1_memory_rpc_writer_v1 USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_writer_items_insert ON pi14_core.items FOR INSERT TO pi1_memory_rpc_writer_v1
  WITH CHECK (owner_id=(pi14_fixture.current_context()).owner_id AND current_version=1 AND lifecycle_state='candidate' AND sensitivity='standard');
CREATE POLICY rpc_writer_items_update ON pi14_core.items FOR UPDATE TO pi1_memory_rpc_writer_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id)
  WITH CHECK (owner_id=(pi14_fixture.current_context()).owner_id AND lifecycle_state='candidate' AND sensitivity='standard');
GRANT SELECT, INSERT ON pi14_core.revisions TO pi1_memory_rpc_writer_v1;
CREATE POLICY rpc_writer_revisions_select ON pi14_core.revisions FOR SELECT TO pi1_memory_rpc_writer_v1 USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_writer_revisions_insert ON pi14_core.revisions FOR INSERT TO pi1_memory_rpc_writer_v1
  WITH CHECK (owner_id=(pi14_fixture.current_context()).owner_id AND actor_id=(pi14_fixture.current_context()).actor_id
    AND lifecycle_state='candidate' AND sensitivity='standard' AND body_erased_at IS NULL);
GRANT SELECT, INSERT ON pi16_core.revision_metadata TO pi1_memory_rpc_writer_v1;
CREATE POLICY rpc_writer_metadata_select ON pi16_core.revision_metadata FOR SELECT TO pi1_memory_rpc_writer_v1 USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_writer_metadata_insert ON pi16_core.revision_metadata FOR INSERT TO pi1_memory_rpc_writer_v1
  WITH CHECK (owner_id=(pi14_fixture.current_context()).owner_id AND source_refs='[]'::jsonb AND evidence_refs='[]'::jsonb AND verification_at IS NULL);
GRANT SELECT ON pi1_memory_rpc_control_v1.write_policy TO pi1_memory_rpc_writer_v1;
CREATE POLICY rpc_writer_policy ON pi1_memory_rpc_control_v1.write_policy FOR SELECT TO pi1_memory_rpc_writer_v1 USING (true);
GRANT SELECT, INSERT ON pi1_memory_rpc_control_v1.used_keys TO pi1_memory_rpc_writer_v1;
CREATE POLICY rpc_writer_used_keys ON pi1_memory_rpc_control_v1.used_keys TO pi1_memory_rpc_writer_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id AND actor_id=(pi14_fixture.current_context()).actor_id)
  WITH CHECK (owner_id=(pi14_fixture.current_context()).owner_id AND actor_id=(pi14_fixture.current_context()).actor_id);
GRANT SELECT, INSERT ON pi1_memory_rpc_control_v1.revision_reasons TO pi1_memory_rpc_writer_v1;
CREATE POLICY rpc_writer_reasons ON pi1_memory_rpc_control_v1.revision_reasons TO pi1_memory_rpc_writer_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (owner_id=(pi14_fixture.current_context()).owner_id);
GRANT SELECT ON pi1_memory_rpc_control_v1.review_clients,pi1_memory_rpc_control_v1.review_records TO pi1_memory_rpc_writer_v1,pi1_memory_rpc_reviewer_v1;
CREATE POLICY rpc_review_clients_lookup ON pi1_memory_rpc_control_v1.review_clients FOR SELECT TO pi1_memory_rpc_writer_v1,pi1_memory_rpc_reviewer_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_review_records_lookup ON pi1_memory_rpc_control_v1.review_records FOR SELECT TO pi1_memory_rpc_writer_v1,pi1_memory_rpc_reviewer_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id);

-- Reviewer role: lifecycle transition only (content is copied from the current revision, never supplied).
GRANT USAGE ON SCHEMA pi14_core,pi14_private,pi14_fixture,pi16_core,pi1_memory_rpc_control_v1,pi1_memory_rpc_private_v1 TO pi1_memory_rpc_reviewer_v1;
GRANT EXECUTE ON FUNCTION pi14_fixture.current_context(),pi14_private.allowed(uuid,uuid,text,text,text,text),
  pi1_memory_rpc_private_v1.client_valid() TO pi1_memory_rpc_reviewer_v1;
GRANT SELECT, UPDATE (data_epoch) ON pi14_core.principals TO pi1_memory_rpc_reviewer_v1;
CREATE POLICY rpc_reviewer_owner ON pi14_core.principals FOR SELECT TO pi1_memory_rpc_reviewer_v1 USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_reviewer_owner_lock ON pi14_core.principals FOR UPDATE TO pi1_memory_rpc_reviewer_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id) WITH CHECK (false);
GRANT SELECT, UPDATE (current_version,current_revision_id,lifecycle_state) ON pi14_core.items TO pi1_memory_rpc_reviewer_v1;
CREATE POLICY rpc_reviewer_items_select ON pi14_core.items FOR SELECT TO pi1_memory_rpc_reviewer_v1 USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_reviewer_items_update ON pi14_core.items FOR UPDATE TO pi1_memory_rpc_reviewer_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id)
  WITH CHECK (owner_id=(pi14_fixture.current_context()).owner_id AND lifecycle_state IN ('active','rejected'));
GRANT SELECT, INSERT ON pi14_core.revisions TO pi1_memory_rpc_reviewer_v1;
CREATE POLICY rpc_reviewer_revisions_select ON pi14_core.revisions FOR SELECT TO pi1_memory_rpc_reviewer_v1 USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_reviewer_revisions_insert ON pi14_core.revisions FOR INSERT TO pi1_memory_rpc_reviewer_v1
  WITH CHECK (owner_id=(pi14_fixture.current_context()).owner_id AND actor_id=(pi14_fixture.current_context()).actor_id
    AND lifecycle_state IN ('active','rejected') AND sensitivity='standard' AND body_erased_at IS NULL);
GRANT SELECT, INSERT ON pi16_core.revision_metadata TO pi1_memory_rpc_reviewer_v1;
CREATE POLICY rpc_reviewer_metadata_select ON pi16_core.revision_metadata FOR SELECT TO pi1_memory_rpc_reviewer_v1 USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY rpc_reviewer_metadata_insert ON pi16_core.revision_metadata FOR INSERT TO pi1_memory_rpc_reviewer_v1
  WITH CHECK (owner_id=(pi14_fixture.current_context()).owner_id AND source_refs='[]'::jsonb AND evidence_refs='[]'::jsonb AND verification_at IS NULL);
GRANT SELECT ON pi1_memory_rpc_control_v1.write_policy TO pi1_memory_rpc_reviewer_v1;
CREATE POLICY rpc_reviewer_policy ON pi1_memory_rpc_control_v1.write_policy FOR SELECT TO pi1_memory_rpc_reviewer_v1 USING (true);
GRANT SELECT, INSERT ON pi1_memory_rpc_control_v1.used_keys TO pi1_memory_rpc_reviewer_v1;
CREATE POLICY rpc_reviewer_used_keys ON pi1_memory_rpc_control_v1.used_keys TO pi1_memory_rpc_reviewer_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id AND actor_id=(pi14_fixture.current_context()).actor_id)
  WITH CHECK (owner_id=(pi14_fixture.current_context()).owner_id AND actor_id=(pi14_fixture.current_context()).actor_id);
GRANT INSERT ON pi1_memory_rpc_control_v1.review_records TO pi1_memory_rpc_reviewer_v1;
CREATE POLICY rpc_reviewer_records_insert ON pi1_memory_rpc_control_v1.review_records FOR INSERT TO pi1_memory_rpc_reviewer_v1
  WITH CHECK (owner_id=(pi14_fixture.current_context()).owner_id AND reviewer_actor_id=(pi14_fixture.current_context()).actor_id);

-- Defense-in-depth shape checks. The host's strict decoder/validator remains the primary request gate.
CREATE FUNCTION pi1_memory_rpc_private_v1.valid_scope(s jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog AS $$
DECLARE k text;
BEGIN
  IF pi1_memory_rpc_private_v1.keys(s,ARRAY['kind'],ARRAY['project_id','device_id','task_id','agent_id','model_id','tool_id']) IS NOT TRUE THEN RETURN false; END IF;
  IF s->>'kind'='user' THEN RETURN s='{"kind":"user"}'::jsonb; END IF;
  IF s->>'kind' IS DISTINCT FROM 'restricted' OR jsonb_typeof(s->'kind')<>'string' OR (SELECT count(*) FROM jsonb_object_keys(s))<2 THEN RETURN false; END IF;
  FOREACH k IN ARRAY ARRAY['project_id','device_id','task_id','agent_id','model_id','tool_id'] LOOP
    IF s ? k AND NOT pi1_memory_rpc_private_v1.uuid_value(s->k) THEN RETURN false; END IF;
  END LOOP;
  RETURN true;
END $$;
CREATE FUNCTION pi1_memory_rpc_private_v1.utc_value(v jsonb) RETURNS timestamptz
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog AS $$
BEGIN
  IF v IS NULL OR v='null'::jsonb THEN RETURN NULL; END IF;
  IF jsonb_typeof(v)<>'string' OR v#>>'{}' !~ '^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:[0-5]\d(\.\d{3})?Z$' THEN RAISE EXCEPTION 'MEMORY_RPC_INVALID_REQUEST'; END IF;
  RETURN (v#>>'{}')::timestamptz;
EXCEPTION WHEN OTHERS THEN RAISE EXCEPTION 'MEMORY_RPC_INVALID_REQUEST';
END $$;
CREATE FUNCTION pi1_memory_rpc_private_v1.valid_draft(d jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog AS $$
DECLARE x jsonb; k text; vf timestamptz; vu timestamptz;
BEGIN
  IF pi1_memory_rpc_private_v1.keys(d,ARRAY['domain','kind','title','payload','scope','source_refs','claimed_basis','observed_at','valid_from','valid_until'],ARRAY['extensions']) IS NOT TRUE
    OR jsonb_typeof(d->'domain') IS DISTINCT FROM 'string' OR d->>'domain' NOT IN ('personal','project','agent_model','device','engineering','tool','task','relation')
    OR jsonb_typeof(d->'kind') IS DISTINCT FROM 'string' OR d->>'kind' NOT IN ('fact','preference','episode','decision','experience','task_state','relation')
    OR jsonb_typeof(d->'title') IS DISTINCT FROM 'string' OR length(d->>'title') NOT BETWEEN 1 AND 200 OR d->>'title' !~ '\S'
    OR NOT pi1_memory_rpc_private_v1.valid_scope(d->'scope')
    OR jsonb_typeof(d->'source_refs') IS DISTINCT FROM 'array' OR jsonb_array_length(d->'source_refs')>100
    OR jsonb_typeof(d->'claimed_basis') IS DISTINCT FROM 'string' OR d->>'claimed_basis' NOT IN ('unknown','inferred','user_stated','observed') THEN RETURN false; END IF;
  FOR x IN SELECT * FROM jsonb_array_elements(d->'source_refs') LOOP
    IF pi1_memory_rpc_private_v1.keys(x,ARRAY['id','version']) IS NOT TRUE OR NOT pi1_memory_rpc_private_v1.uuid_value(x->'id')
      OR jsonb_typeof(x->'version') IS DISTINCT FROM 'number' OR x->>'version' !~ '^[1-9][0-9]{0,15}$' THEN RETURN false; END IF;
  END LOOP;
  IF d ? 'extensions' THEN
    IF jsonb_typeof(d->'extensions')<>'object' OR (SELECT count(*) FROM jsonb_object_keys(d->'extensions'))>16 THEN RETURN false; END IF;
    FOR k IN SELECT * FROM jsonb_object_keys(d->'extensions') LOOP
      IF k !~ '^[a-z][a-z0-9_]{0,31}:[a-z][a-z0-9_]{0,31}$' THEN RETURN false; END IF;
    END LOOP;
  END IF;
  PERFORM pi1_memory_rpc_private_v1.utc_value(d->'observed_at');
  vf:=pi1_memory_rpc_private_v1.utc_value(d->'valid_from'); vu:=pi1_memory_rpc_private_v1.utc_value(d->'valid_until');
  RETURN vf IS NULL OR vu IS NULL OR vf<vu;
EXCEPTION WHEN OTHERS THEN RETURN false;
END $$;
CREATE FUNCTION pi1_memory_rpc_private_v1.valid_write_request(r jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog AS $$
DECLARE c jsonb:=r->'context'; b jsonb:=r->'body';
BEGIN
  IF pi1_memory_rpc_private_v1.keys(r,ARRAY['api_version','request_id','operation','context','body','idempotency_key']) IS NOT TRUE
    OR jsonb_typeof(r->'api_version') IS DISTINCT FROM 'string' OR r->>'api_version'<>'0.1'
    OR NOT pi1_memory_rpc_private_v1.uuid_value(r->'request_id')
    OR jsonb_typeof(r->'operation') IS DISTINCT FROM 'string' OR r->>'operation' NOT IN ('knowledge.propose','knowledge.revise','knowledge.review')
    OR jsonb_typeof(r->'idempotency_key') IS DISTINCT FROM 'string' OR r->>'idempotency_key' !~ '^[A-Za-z0-9_-]{16,128}$'
    OR pi1_memory_rpc_private_v1.keys(c,ARRAY['purpose','scope','destination_id']) IS NOT TRUE
    OR jsonb_typeof(c->'purpose') IS DISTINCT FROM 'string' OR c->>'purpose' NOT IN ('development','research','personal','maintenance')
    OR NOT pi1_memory_rpc_private_v1.uuid_value(c->'destination_id') OR NOT pi1_memory_rpc_private_v1.valid_scope(c->'scope') THEN RETURN false; END IF;
  IF r->>'operation'='knowledge.propose' THEN
    RETURN pi1_memory_rpc_private_v1.keys(b,ARRAY['record']) AND pi1_memory_rpc_private_v1.valid_draft(b->'record');
  END IF;
  IF r->>'operation'='knowledge.review' THEN
    RETURN pi1_memory_rpc_private_v1.keys(b,ARRAY['record_id','expected_version','decision'])
      AND pi1_memory_rpc_private_v1.uuid_value(b->'record_id')
      AND jsonb_typeof(b->'expected_version')='number' AND b->>'expected_version' ~ '^[1-9][0-9]{0,15}$'
      AND (b->>'expected_version')::numeric<=9007199254740990
      AND jsonb_typeof(b->'decision')='string' AND b->>'decision' IN ('confirm','reject');
  END IF;
  RETURN pi1_memory_rpc_private_v1.keys(b,ARRAY['record_id','expected_version','record','reason_code'])
    AND pi1_memory_rpc_private_v1.uuid_value(b->'record_id')
    AND jsonb_typeof(b->'expected_version')='number' AND b->>'expected_version' ~ '^[1-9][0-9]{0,15}$'
    AND (b->>'expected_version')::numeric<=9007199254740990
    AND jsonb_typeof(b->'reason_code')='string' AND b->>'reason_code' IN ('correction','new_information','scope_change')
    AND pi1_memory_rpc_private_v1.valid_draft(b->'record');
END $$;
CREATE FUNCTION pi1_memory_rpc_private_v1.valid_fingerprint(f jsonb,op text) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog AS $$
  SELECT coalesce(pi1_memory_rpc_private_v1.keys(f,ARRAY['fingerprint_contract','api_version','operation','key_version','key_digest','request_digest'])
    AND f->>'fingerprint_contract'='alaxee.idempotency-fingerprint:0.1' AND f->>'api_version'='0.1' AND f->>'operation'=op
    AND jsonb_typeof(f->'key_version')='string' AND f->>'key_version' ~ '^[a-z0-9][a-z0-9._-]{0,31}$'
    AND jsonb_typeof(f->'key_digest')='string' AND f->>'key_digest' ~ '^[0-9a-f]{64}$'
    AND jsonb_typeof(f->'request_digest')='string' AND f->>'request_digest' ~ '^[0-9a-f]{64}$',false)
$$;

-- Same session/Client/authority binding as run_read (kept as a separate helper so run_read stays byte-identical).
CREATE FUNCTION pi1_memory_rpc_private_v1.bind_caller(p_identity jsonb,c jsonb) RETURNS numeric
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog AS $$
DECLARE s pi15_control.sessions; cl pi1_memory_rpc_control_v1.clients; a pi1_memory_rpc_control_v1.authorities;
  sc pi1_memory_rpc_control_v1.session_clients; scope jsonb:=c->'scope'; issued numeric; expires numeric;
BEGIN
  IF pi1_memory_rpc_private_v1.keys(p_identity,ARRAY['issuer','subject','session_id','issued_at','expires_at']) IS NOT TRUE
    OR jsonb_typeof(p_identity->'issuer') IS DISTINCT FROM 'string' OR length(p_identity->>'issuer') NOT BETWEEN 1 AND 256
    OR NOT pi1_memory_rpc_private_v1.uuid_value(p_identity->'subject') OR NOT pi1_memory_rpc_private_v1.uuid_value(p_identity->'session_id')
    OR jsonb_typeof(p_identity->'issued_at') IS DISTINCT FROM 'number' OR p_identity->>'issued_at' !~ '^[1-9][0-9]{0,11}$'
    OR jsonb_typeof(p_identity->'expires_at') IS DISTINCT FROM 'number' OR p_identity->>'expires_at' !~ '^[1-9][0-9]{0,11}$' THEN
    RAISE EXCEPTION 'MEMORY_RPC_UNAUTHENTICATED';
  END IF;
  issued:=(p_identity->>'issued_at')::numeric; expires:=(p_identity->>'expires_at')::numeric;
  IF issued>extract(epoch FROM clock_timestamp()) OR expires<=extract(epoch FROM clock_timestamp())
    OR expires>253402300799 OR expires-issued NOT BETWEEN 1 AND 3600 THEN RAISE EXCEPTION 'MEMORY_RPC_UNAUTHENTICATED'; END IF;
  SELECT * INTO s FROM pi15_control.sessions x WHERE (x.issuer,x.subject,x.session_id)=
    (p_identity->>'issuer',p_identity->>'subject',(p_identity->>'session_id')::uuid);
  IF NOT FOUND OR s.state<>'active' OR s.expires_at<=clock_timestamp() THEN RAISE EXCEPTION 'MEMORY_RPC_UNAUTHENTICATED'; END IF;
  SELECT * INTO sc FROM pi1_memory_rpc_control_v1.session_clients x WHERE (x.issuer,x.subject,x.session_id)=(s.issuer,s.subject,s.session_id);
  IF NOT FOUND OR sc.owner_id<>s.owner_id THEN RAISE EXCEPTION 'MEMORY_RPC_UNAUTHENTICATED'; END IF;
  SELECT * INTO cl FROM pi1_memory_rpc_control_v1.clients x WHERE (x.owner_id,x.client_id)=(sc.owner_id,sc.client_id);
  IF NOT FOUND OR cl.state<>'active' OR cl.credential_epoch<>sc.client_epoch OR cl.actor_id<>s.actor_id THEN RAISE EXCEPTION 'MEMORY_RPC_UNAUTHENTICATED'; END IF;
  SELECT * INTO a FROM pi1_memory_rpc_control_v1.authorities x WHERE x.owner_id=s.owner_id;
  IF NOT FOUND OR a.state<>'synthetic_only' OR a.issuer<>s.issuer THEN RAISE EXCEPTION 'MEMORY_RPC_UNAVAILABLE'; END IF;
  IF (c->>'destination_id')::uuid<>s.destination_id OR s.destination_id<>cl.destination_id THEN RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN'; END IF;
  INSERT INTO pi14_fixture.bindings VALUES (pg_backend_pid(),pg_current_xact_id(),session_user,s.owner_id,s.actor_id,s.credential_epoch,
    c->>'purpose',s.destination_id,scope->>'kind',(scope->>'project_id')::uuid,(scope->>'device_id')::uuid,(scope->>'task_id')::uuid,
    (scope->>'agent_id')::uuid,(scope->>'model_id')::uuid,(scope->>'tool_id')::uuid);
  INSERT INTO pi15_control.bound_sessions VALUES (pg_backend_pid(),pg_current_xact_id(),session_user,s.issuer,s.subject,s.session_id,to_timestamp(expires::double precision));
  INSERT INTO pi1_memory_rpc_control_v1.bound_clients VALUES (pg_backend_pid(),pg_current_xact_id(),session_user,s.owner_id,cl.client_id,cl.credential_epoch,a.generation,a.admission_epoch);
  IF NOT pi1_memory_rpc_private_v1.client_valid() THEN RAISE EXCEPTION 'MEMORY_RPC_UNAUTHENTICATED'; END IF;
  RETURN expires;
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.bind_caller(jsonb,jsonb) OWNER TO pi1_memory_rpc_executor_v1;

-- Data changes, as the writer role. Runs inside run_write's subtransaction: any exception undoes everything here.
CREATE FUNCTION pi1_memory_rpc_private_v1.apply_write(p_request jsonb,p_fingerprint jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE ctx pi14_fixture.bindings; o uuid; op text:=p_request->>'operation'; b jsonb:=p_request->'body'; d jsonb:=b->'record';
  ds jsonb:=d->'scope'; dom text:=d->>'domain'; k text:=d->>'kind'; ext jsonb:=coalesce(d->'extensions','{}'::jsonb);
  pol pi1_memory_rpc_control_v1.write_policy; used pi1_memory_rpc_control_v1.used_keys; i pi14_core.items;
  old pi14_core.revisions; om pi16_core.revision_metadata; sid uuid; rid uuid; rev uuid; ver bigint; outcome text; state text;
  pv bigint; now_ts timestamptz(3):=clock_timestamp(); obs timestamptz; vf timestamptz; vu timestamptz;
BEGIN
  ctx:=pi14_fixture.current_context();
  IF ctx.owner_id IS NULL THEN RAISE EXCEPTION 'MEMORY_RPC_UNAUTHENTICATED'; END IF;
  o:=ctx.owner_id;
  -- Every write of this Owner serializes here through COMMIT: same-key races wait and then replay.
  PERFORM 1 FROM pi14_core.principals p WHERE p.owner_id=o FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'MEMORY_RPC_UNAVAILABLE'; END IF;
  -- Re-check after possibly waiting for the lock: revocation while waiting must win.
  IF NOT pi1_memory_rpc_private_v1.client_valid() THEN RAISE EXCEPTION 'MEMORY_RPC_UNAUTHENTICATED'; END IF;
  SELECT * INTO pol FROM pi1_memory_rpc_control_v1.write_policy x WHERE x.singleton;
  IF NOT FOUND OR (pol.fingerprint_contract,pol.key_version) IS DISTINCT FROM (p_fingerprint->>'fingerprint_contract',p_fingerprint->>'key_version') THEN
    RAISE EXCEPTION 'MEMORY_RPC_UNAVAILABLE';
  END IF;
  -- Source/Evidence authorization is not implemented: never store references nobody verified.
  IF d->'source_refs'<>'[]'::jsonb THEN RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN'; END IF;
  SELECT x.scope_id INTO sid FROM pi14_core.scopes x WHERE x.owner_id=o AND x.kind=ds->>'kind'
    AND x.project_id IS NOT DISTINCT FROM (ds->>'project_id')::uuid AND x.device_id IS NOT DISTINCT FROM (ds->>'device_id')::uuid
    AND x.task_id IS NOT DISTINCT FROM (ds->>'task_id')::uuid AND x.agent_id IS NOT DISTINCT FROM (ds->>'agent_id')::uuid
    AND x.model_id IS NOT DISTINCT FROM (ds->>'model_id')::uuid AND x.tool_id IS NOT DISTINCT FROM (ds->>'tool_id')::uuid;
  IF sid IS NULL OR NOT pi14_private.allowed(o,sid,CASE op WHEN 'knowledge.propose' THEN 'propose' ELSE 'revise' END,dom,k,'standard') THEN
    RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN';
  END IF;
  IF op='knowledge.revise' THEN
    SELECT * INTO i FROM pi14_core.items x WHERE x.owner_id=o AND x.record_id=(b->>'record_id')::uuid FOR UPDATE;
    -- Invisible, unrevisable and terminal records are indistinguishable from absent ones.
    IF NOT FOUND OR i.lifecycle_state NOT IN ('candidate','active','deprecated')
      OR NOT pi14_private.allowed(o,i.scope_id,'revise',i.domain,i.kind,i.sensitivity) THEN RAISE EXCEPTION 'MEMORY_RPC_NOT_FOUND'; END IF;
  END IF;
  -- Ledger lookup only AFTER current authorization: a replay never relies on the original authority.
  SELECT * INTO used FROM pi1_memory_rpc_control_v1.used_keys x
    WHERE (x.owner_id,x.actor_id,x.operation,x.key_digest)=(o,ctx.actor_id,op,p_fingerprint->>'key_digest');
  IF FOUND THEN
    IF (used.fingerprint_contract,used.key_version)<>(pol.fingerprint_contract,pol.key_version) THEN RAISE EXCEPTION 'MEMORY_RPC_INTEGRITY_ERROR'; END IF;
    -- A different request always conflicts, even after expiry; an expired identical request is never re-executed.
    IF used.request_digest<>p_fingerprint->>'request_digest' THEN RAISE EXCEPTION 'MEMORY_RPC_IDEMPOTENCY_CONFLICT'; END IF;
    IF used.receipt_deadline<=clock_timestamp() THEN RAISE EXCEPTION 'MEMORY_RPC_IDEMPOTENCY_EXPIRED'; END IF;
    RETURN jsonb_build_object('policy_version',used.policy_version,'data',jsonb_build_object('record_id',used.record_id,
      'revision_id',used.revision_id,'version',used.version,'outcome',used.outcome,'lifecycle_state',used.lifecycle_state));
  END IF;
  obs:=pi1_memory_rpc_private_v1.utc_value(d->'observed_at');
  vf:=pi1_memory_rpc_private_v1.utc_value(d->'valid_from'); vu:=pi1_memory_rpc_private_v1.utc_value(d->'valid_until');
  IF op='knowledge.propose' THEN
    -- Rejection marker: content the user rejected is not re-proposed automatically. Only the user's own enrolled
    -- review Client may deliberately save it again. Exact content match only; near-duplicates are not detected.
    IF EXISTS (SELECT 1 FROM pi1_memory_rpc_control_v1.review_records x WHERE x.owner_id=o AND x.decision='reject'
        AND x.content_digest=pi1_memory_rpc_private_v1.content_digest(dom,k,d->>'title',d->'payload',sid))
      AND NOT EXISTS (SELECT 1 FROM pi1_memory_rpc_control_v1.review_clients x
        WHERE x.owner_id=o AND x.client_id=pi1_memory_rpc_private_v1.bound_client_id()) THEN
      RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN';
    END IF;
    rid:=gen_random_uuid(); rev:=gen_random_uuid(); ver:=1; outcome:='created'; state:='candidate';
    INSERT INTO pi14_core.items VALUES (o,rid,1,rev,sid,dom,k,'standard','candidate');
    INSERT INTO pi14_core.revisions VALUES (o,rid,1,rev,NULL,ctx.actor_id,sid,dom,k,'standard','candidate',d->>'claimed_basis',d->>'title',d->'payload',NULL);
    INSERT INTO pi16_core.revision_metadata VALUES (o,rid,1,rev,'[]'::jsonb,'[]'::jsonb,now_ts,now_ts,obs,vf,vu,NULL,ext);
  ELSE
    -- First execution checks the base version atomically; no last-write-wins and no disclosure of the newer version.
    IF i.current_version<>(b->>'expected_version')::bigint THEN RAISE EXCEPTION 'MEMORY_RPC_VERSION_CONFLICT'; END IF;
    SELECT * INTO STRICT old FROM pi14_core.revisions x
      WHERE (x.owner_id,x.record_id,x.version,x.revision_id)=(o,i.record_id,i.current_version,i.current_revision_id);
    SELECT * INTO STRICT om FROM pi16_core.revision_metadata x
      WHERE (x.owner_id,x.record_id,x.version,x.revision_id)=(o,i.record_id,i.current_version,i.current_revision_id);
    IF old.body_erased_at IS NOT NULL THEN RAISE EXCEPTION 'MEMORY_RPC_NOT_FOUND'; END IF;
    rid:=i.record_id;
    -- No-op only if EVERY mutable field (content, scope, claim, validity, references, extensions) is equal.
    IF (old.domain,old.kind,old.title,old.payload,old.scope_id,old.assertion_basis,i.sensitivity,
        om.source_refs,om.evidence_refs,om.verification_at,om.observed_at,om.valid_from,om.valid_until,om.extensions)
      IS NOT DISTINCT FROM (dom,k,d->>'title',d->'payload',sid,d->>'claimed_basis','standard'::text,
        '[]'::jsonb,'[]'::jsonb,NULL::timestamptz,obs,vf,vu,ext) THEN
      rev:=i.current_revision_id; ver:=i.current_version; outcome:='unchanged'; state:=i.lifecycle_state;
    ELSE
      rev:=gen_random_uuid(); ver:=i.current_version+1; outcome:='revised'; state:='candidate';
      INSERT INTO pi14_core.revisions VALUES (o,rid,ver,rev,i.current_version,ctx.actor_id,sid,dom,k,'standard','candidate',d->>'claimed_basis',d->>'title',d->'payload',NULL);
      INSERT INTO pi16_core.revision_metadata VALUES (o,rid,ver,rev,'[]'::jsonb,'[]'::jsonb,om.created_at,greatest(now_ts,om.created_at),obs,vf,vu,NULL,ext);
      INSERT INTO pi1_memory_rpc_control_v1.revision_reasons VALUES (o,rid,ver,b->>'reason_code');
      UPDATE pi14_core.items x SET current_version=ver,current_revision_id=rev,scope_id=sid,domain=dom,kind=k,sensitivity='standard',lifecycle_state='candidate'
        WHERE x.owner_id=o AND x.record_id=rid;
    END IF;
  END IF;
  SELECT p.policy_epoch INTO STRICT pv FROM pi14_core.principals p WHERE p.owner_id=o;
  INSERT INTO pi1_memory_rpc_control_v1.used_keys VALUES (o,ctx.actor_id,op,p_fingerprint->>'key_digest',pol.fingerprint_contract,pol.key_version,
    p_fingerprint->>'request_digest',rid,rev,ver,outcome,state,pv,clock_timestamp()+pol.receipt_window);
  -- The current-mirror integrity triggers read through context-bound RLS, and run_write removes the binding
  -- before returning. Run exactly those checks NOW, still bound and inside this subtransaction (a mismatch is
  -- INTEGRITY_ERROR with everything undone). Every other deferred constraint still runs at the real COMMIT.
  SET CONSTRAINTS pi14_core.item_current_mirror, pi14_core.revision_current_mirror IMMEDIATE;
  RETURN jsonb_build_object('policy_version',pv,'data',jsonb_build_object('record_id',rid,'revision_id',rev,'version',ver,
    'outcome',outcome,'lifecycle_state',state));
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.apply_write(jsonb,jsonb) OWNER TO pi1_memory_rpc_writer_v1;

-- Review (confirm/reject) of the CURRENT candidate, as the reviewer role, inside run_write's subtransaction.
-- Content is copied from the current revision; the request supplies only record, expected version and decision.
CREATE FUNCTION pi1_memory_rpc_private_v1.apply_review(p_request jsonb,p_fingerprint jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE ctx pi14_fixture.bindings; o uuid; b jsonb:=p_request->'body'; cid uuid;
  pol pi1_memory_rpc_control_v1.write_policy; used pi1_memory_rpc_control_v1.used_keys; i pi14_core.items;
  old pi14_core.revisions; om pi16_core.revision_metadata; rev uuid; ver bigint; outcome text; state text; pv bigint;
  now_ts timestamptz(3):=clock_timestamp();
BEGIN
  ctx:=pi14_fixture.current_context();
  IF ctx.owner_id IS NULL THEN RAISE EXCEPTION 'MEMORY_RPC_UNAUTHENTICATED'; END IF;
  o:=ctx.owner_id;
  PERFORM 1 FROM pi14_core.principals p WHERE p.owner_id=o FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'MEMORY_RPC_UNAVAILABLE'; END IF;
  IF NOT pi1_memory_rpc_private_v1.client_valid() THEN RAISE EXCEPTION 'MEMORY_RPC_UNAUTHENTICATED'; END IF;
  SELECT * INTO pol FROM pi1_memory_rpc_control_v1.write_policy x WHERE x.singleton;
  IF NOT FOUND OR (pol.fingerprint_contract,pol.key_version) IS DISTINCT FROM (p_fingerprint->>'fingerprint_contract',p_fingerprint->>'key_version') THEN
    RAISE EXCEPTION 'MEMORY_RPC_UNAVAILABLE';
  END IF;
  -- Model self-assessment is not confirmation: only an enrolled user review Client may review at all.
  cid:=pi1_memory_rpc_private_v1.bound_client_id();
  IF cid IS NULL OR NOT EXISTS (SELECT 1 FROM pi1_memory_rpc_control_v1.review_clients x WHERE x.owner_id=o AND x.client_id=cid) THEN
    RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN';
  END IF;
  SELECT * INTO i FROM pi14_core.items x WHERE x.owner_id=o AND x.record_id=(b->>'record_id')::uuid FOR UPDATE;
  -- 'rejected' stays reachable ONLY for the replay of the review that rejected it (checked below).
  IF NOT FOUND OR i.lifecycle_state NOT IN ('candidate','active','deprecated','rejected')
    OR NOT pi14_private.allowed(o,i.scope_id,'review',i.domain,i.kind,i.sensitivity) THEN RAISE EXCEPTION 'MEMORY_RPC_NOT_FOUND'; END IF;
  -- Replay only after current authorization; review has no 'unchanged' path, a retry gets the original receipt.
  SELECT * INTO used FROM pi1_memory_rpc_control_v1.used_keys x
    WHERE (x.owner_id,x.actor_id,x.operation,x.key_digest)=(o,ctx.actor_id,'knowledge.review',p_fingerprint->>'key_digest');
  IF FOUND THEN
    IF (used.fingerprint_contract,used.key_version)<>(pol.fingerprint_contract,pol.key_version) THEN RAISE EXCEPTION 'MEMORY_RPC_INTEGRITY_ERROR'; END IF;
    IF used.request_digest<>p_fingerprint->>'request_digest' THEN RAISE EXCEPTION 'MEMORY_RPC_IDEMPOTENCY_CONFLICT'; END IF;
    IF used.receipt_deadline<=clock_timestamp() THEN RAISE EXCEPTION 'MEMORY_RPC_IDEMPOTENCY_EXPIRED'; END IF;
    RETURN jsonb_build_object('policy_version',used.policy_version,'data',jsonb_build_object('record_id',used.record_id,
      'revision_id',used.revision_id,'version',used.version,'outcome',used.outcome,'lifecycle_state',used.lifecycle_state));
  END IF;
  IF i.lifecycle_state='rejected' THEN RAISE EXCEPTION 'MEMORY_RPC_NOT_FOUND'; END IF; -- Terminal, like revise.
  -- Only the exact candidate version the user looked at can be reviewed (no newer data disclosed).
  IF i.current_version<>(b->>'expected_version')::bigint THEN RAISE EXCEPTION 'MEMORY_RPC_VERSION_CONFLICT'; END IF;
  IF i.lifecycle_state<>'candidate' THEN RAISE EXCEPTION 'MEMORY_RPC_VERSION_CONFLICT'; END IF;
  SELECT * INTO STRICT old FROM pi14_core.revisions x
    WHERE (x.owner_id,x.record_id,x.version,x.revision_id)=(o,i.record_id,i.current_version,i.current_revision_id);
  SELECT * INTO STRICT om FROM pi16_core.revision_metadata x
    WHERE (x.owner_id,x.record_id,x.version,x.revision_id)=(o,i.record_id,i.current_version,i.current_revision_id);
  IF old.body_erased_at IS NOT NULL THEN RAISE EXCEPTION 'MEMORY_RPC_NOT_FOUND'; END IF;
  rev:=gen_random_uuid(); ver:=i.current_version+1;
  IF b->>'decision'='confirm' THEN outcome:='confirmed'; state:='active'; ELSE outcome:='rejected'; state:='rejected'; END IF;
  -- The claimed basis is kept as stated: this local profile does NOT upgrade it to user_confirmed (no Evidence exposure yet).
  INSERT INTO pi14_core.revisions VALUES (o,i.record_id,ver,rev,i.current_version,ctx.actor_id,old.scope_id,old.domain,old.kind,
    old.sensitivity,state,old.assertion_basis,old.title,old.payload,NULL);
  INSERT INTO pi16_core.revision_metadata VALUES (o,i.record_id,ver,rev,'[]'::jsonb,'[]'::jsonb,om.created_at,greatest(now_ts,om.created_at),
    om.observed_at,om.valid_from,om.valid_until,NULL,om.extensions);
  INSERT INTO pi1_memory_rpc_control_v1.review_records VALUES (o,i.record_id,ver,rev,b->>'decision',ctx.actor_id,cid,clock_timestamp(),
    pi1_memory_rpc_private_v1.content_digest(old.domain,old.kind,old.title,old.payload,old.scope_id));
  UPDATE pi14_core.items x SET current_version=ver,current_revision_id=rev,lifecycle_state=state WHERE x.owner_id=o AND x.record_id=i.record_id;
  SELECT p.policy_epoch INTO STRICT pv FROM pi14_core.principals p WHERE p.owner_id=o;
  INSERT INTO pi1_memory_rpc_control_v1.used_keys VALUES (o,ctx.actor_id,'knowledge.review',p_fingerprint->>'key_digest',pol.fingerprint_contract,
    pol.key_version,p_fingerprint->>'request_digest',i.record_id,rev,ver,outcome,state,pv,clock_timestamp()+pol.receipt_window);
  SET CONSTRAINTS pi14_core.item_current_mirror, pi14_core.revision_current_mirror IMMEDIATE;
  RETURN jsonb_build_object('policy_version',pv,'data',jsonb_build_object('record_id',i.record_id,'revision_id',rev,'version',ver,
    'outcome',outcome,'lifecycle_state',state));
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.apply_review(jsonb,jsonb) OWNER TO pi1_memory_rpc_reviewer_v1;

CREATE FUNCTION pi1_memory_rpc_private_v1.run_write(p_profile text,p_identity jsonb,p_request jsonb,p_fingerprint jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE expires numeric; out jsonb; deleted integer; error_message text; error_state text; public_code text;
BEGIN
  IF session_user<>'authenticator' OR current_setting('role',true) IS DISTINCT FROM 'pi1_memory_rpc_gateway_v1'
    OR current_setting('request.method',true) IS DISTINCT FROM 'POST'
    OR current_setting('transaction_isolation')<>'read committed' THEN RAISE EXCEPTION 'MEMORY_RPC_CALLER_REQUIRED'; END IF;
  IF p_profile IS DISTINCT FROM 'supabase-https-rpc-write.v1-candidate'
    OR octet_length(p_request::text)>524288 OR pi1_memory_rpc_private_v1.valid_write_request(p_request) IS NOT TRUE THEN
    RETURN pi1_memory_rpc_private_v1.failure(NULL,'INVALID_REQUEST');
  END IF;
  -- The fingerprint is trusted host input: SQL checks its shape and binding to this operation, NOT that the
  -- digests were computed from this request (the host owns RFC 8785/HMAC and the secret key).
  IF pi1_memory_rpc_private_v1.valid_fingerprint(p_fingerprint,p_request->>'operation') IS NOT TRUE THEN
    RETURN pi1_memory_rpc_private_v1.failure(p_request,'UNAVAILABLE');
  END IF;
  BEGIN
    expires:=pi1_memory_rpc_private_v1.bind_caller(p_identity,p_request->'context');
    IF p_request->>'operation'='knowledge.review' THEN out:=pi1_memory_rpc_private_v1.apply_review(p_request,p_fingerprint);
    ELSE out:=pi1_memory_rpc_private_v1.apply_write(p_request,p_fingerprint); END IF;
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
    -- Still BEFORE transaction COMMIT: the caller must observe COMMIT before treating this as saved.
    RETURN jsonb_build_object('api_version','0.1','request_id',p_request->'request_id','operation',p_request->>'operation',
      'status','ok','policy_version',out->'policy_version','data',out->'data');
  EXCEPTION WHEN OTHERS THEN
    GET STACKED DIAGNOSTICS error_message=MESSAGE_TEXT, error_state=RETURNED_SQLSTATE;
    public_code:=CASE
      WHEN error_message IN ('MEMORY_RPC_UNAUTHENTICATED','PI15_UNAUTHENTICATED') THEN 'UNAUTHENTICATED'
      WHEN error_message IN ('MEMORY_RPC_FORBIDDEN','PI15_FORBIDDEN','PI16_FORBIDDEN') THEN 'FORBIDDEN'
      WHEN error_message='MEMORY_RPC_NOT_FOUND' THEN 'NOT_FOUND'
      WHEN error_message='MEMORY_RPC_VERSION_CONFLICT' THEN 'VERSION_CONFLICT'
      WHEN error_message='MEMORY_RPC_IDEMPOTENCY_CONFLICT' THEN 'IDEMPOTENCY_CONFLICT'
      WHEN error_message='MEMORY_RPC_IDEMPOTENCY_EXPIRED' THEN 'IDEMPOTENCY_EXPIRED'
      WHEN error_message='MEMORY_RPC_INVALID_REQUEST' THEN 'INVALID_REQUEST'
      WHEN error_message IN ('MEMORY_RPC_INTEGRITY_ERROR','PI16_INTEGRITY_ERROR') OR error_state LIKE '23%' THEN 'INTEGRITY_ERROR'
      ELSE 'UNAVAILABLE' END;
    RETURN pi1_memory_rpc_private_v1.failure(p_request,public_code);
  END;
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.run_write(text,jsonb,jsonb,jsonb) OWNER TO pi1_memory_rpc_executor_v1;
CREATE FUNCTION pi1_memory_rpc_v1.write_dispatch(p_profile text,p_identity jsonb,p_request jsonb,p_fingerprint jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
  IF session_user<>'authenticator' OR current_user<>'pi1_memory_rpc_gateway_v1' THEN RAISE EXCEPTION 'MEMORY_RPC_CALLER_REQUIRED'; END IF;
  PERFORM set_config('response.headers','[{"Cache-Control":"no-store"}]',true);
  RETURN pi1_memory_rpc_private_v1.run_write(p_profile,p_identity,p_request,p_fingerprint);
END $$;
ALTER FUNCTION pi1_memory_rpc_v1.write_dispatch(text,jsonb,jsonb,jsonb) OWNER TO pi14_owner;
REVOKE ALL ON FUNCTION pi1_memory_rpc_private_v1.valid_scope(jsonb),pi1_memory_rpc_private_v1.utc_value(jsonb),
  pi1_memory_rpc_private_v1.valid_draft(jsonb),pi1_memory_rpc_private_v1.valid_write_request(jsonb),
  pi1_memory_rpc_private_v1.valid_fingerprint(jsonb,text),pi1_memory_rpc_private_v1.bind_caller(jsonb,jsonb),
  pi1_memory_rpc_private_v1.apply_write(jsonb,jsonb),pi1_memory_rpc_private_v1.run_write(text,jsonb,jsonb,jsonb),
  pi1_memory_rpc_private_v1.apply_review(jsonb,jsonb),pi1_memory_rpc_private_v1.bound_client_id(),
  pi1_memory_rpc_private_v1.content_digest(text,text,text,jsonb,uuid),
  pi1_memory_rpc_v1.write_dispatch(text,jsonb,jsonb,jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.valid_scope(jsonb),pi1_memory_rpc_private_v1.utc_value(jsonb),
  pi1_memory_rpc_private_v1.valid_draft(jsonb),pi1_memory_rpc_private_v1.valid_write_request(jsonb),
  pi1_memory_rpc_private_v1.valid_fingerprint(jsonb,text),pi1_memory_rpc_private_v1.bind_caller(jsonb,jsonb),
  pi1_memory_rpc_private_v1.apply_write(jsonb,jsonb),pi1_memory_rpc_private_v1.apply_review(jsonb,jsonb),
  pi1_memory_rpc_private_v1.bound_client_id() TO pi1_memory_rpc_executor_v1;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.utc_value(jsonb) TO pi1_memory_rpc_writer_v1;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.bound_client_id(),pi1_memory_rpc_private_v1.content_digest(text,text,text,jsonb,uuid)
  TO pi1_memory_rpc_writer_v1,pi1_memory_rpc_reviewer_v1;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_v1.write_dispatch(text,jsonb,jsonb,jsonb),
  pi1_memory_rpc_private_v1.run_write(text,jsonb,jsonb,jsonb) TO pi1_memory_rpc_gateway_v1;
-- No history, delete, deprecate, enroll, maintenance or export endpoint. Runtime gets no tables or role membership.
