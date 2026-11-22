-- LOCAL SYNTHETIC CANDIDATE ONLY. Never a hosted migration or Auth bootstrap.
-- Extends, without editing, the frozen PI-1.4/1.5/1.6 + read-fixture.sql.
-- request.jwt.claims is SET BY THE TEST, not a verified PostgREST/Auth credential.
-- The native-session projection below is SYNTHETIC, not auth.sessions or an Auth implementation.
DO $$ BEGIN
  IF session_user <> 'pi14_admin' OR current_setting('server_version_num') <> '170011'
    OR current_setting('listen_addresses') <> ''
    OR current_setting('pi1.memory_rpc_fixture',true) IS DISTINCT FROM 'fresh-synthetic-only'
    OR current_setting('pi1.managed_gateway_fixture',true) IS DISTINCT FROM 'fresh-local-only-v1'
    OR to_regnamespace('pi1_mgw_rpc_v1') IS NOT NULL OR to_regrole('supabase_auth_admin') IS NOT NULL THEN
    RAISE EXCEPTION 'MGW_FRESH_LOCAL_FIXTURE_REQUIRED';
  END IF;
END $$;

-- Local replicas of the observed managed role topology, not changes to a real project.
CREATE ROLE anon NOLOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE authenticated NOLOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE service_role NOLOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION BYPASSRLS;
GRANT anon,authenticated,service_role TO authenticator WITH INHERIT FALSE, SET TRUE;
CREATE ROLE supabase_auth_admin NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
GRANT CONNECT ON DATABASE postgres TO supabase_auth_admin;
CREATE ROLE pi1_mgw_hook_owner_v1 NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;

CREATE SCHEMA pi1_mgw_rpc_v1 AUTHORIZATION pi14_owner;
CREATE SCHEMA pi1_mgw_private_v1 AUTHORIZATION pi14_owner;
CREATE SCHEMA pi1_mgw_hook_v1 AUTHORIZATION pi14_owner;
CREATE SCHEMA pi1_mgw_control_v1 AUTHORIZATION pi14_owner;
CREATE SCHEMA pi1_mgw_native_fixture_v1 AUTHORIZATION pi14_owner;
REVOKE ALL ON SCHEMA pi1_mgw_rpc_v1,pi1_mgw_private_v1,pi1_mgw_hook_v1,pi1_mgw_control_v1,pi1_mgw_native_fixture_v1 FROM PUBLIC;

CREATE TABLE pi1_mgw_control_v1.gateway (
  singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
  issuer text NOT NULL CHECK (length(issuer) BETWEEN 1 AND 256),
  subject uuid NOT NULL, session_id uuid NOT NULL, generation uuid NOT NULL,
  credential_epoch bigint NOT NULL CHECK (credential_epoch BETWEEN 1 AND 9007199254740991),
  enabled boolean NOT NULL DEFAULT false,
  state text NOT NULL DEFAULT 'isolated' CHECK (state IN ('active','isolated','revoked','refresh_pending')),
  valid_from timestamptz NOT NULL, valid_until timestamptz NOT NULL CHECK (valid_until > valid_from),
  -- Gateway-only ceiling: registration must never inherit a longer ordinary Auth token lifetime.
  max_token_seconds integer NOT NULL DEFAULT 300 CHECK (max_token_seconds BETWEEN 60 AND 300)
);
-- A projection used solely to exercise a future native-session check. No real Auth schema is read or changed.
CREATE TABLE pi1_mgw_native_fixture_v1.sessions (
  session_id uuid PRIMARY KEY, subject uuid NOT NULL,
  active boolean NOT NULL DEFAULT false, expires_at timestamptz NOT NULL
);
ALTER TABLE pi1_mgw_control_v1.gateway OWNER TO pi14_owner;
ALTER TABLE pi1_mgw_native_fixture_v1.sessions OWNER TO pi14_owner;
ALTER TABLE pi1_mgw_control_v1.gateway ENABLE ROW LEVEL SECURITY;
ALTER TABLE pi1_mgw_control_v1.gateway FORCE ROW LEVEL SECURITY;
ALTER TABLE pi1_mgw_native_fixture_v1.sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE pi1_mgw_native_fixture_v1.sessions FORCE ROW LEVEL SECURITY;
CREATE POLICY gateway_lookup ON pi1_mgw_control_v1.gateway FOR SELECT
  TO pi1_mgw_hook_owner_v1,pi1_memory_rpc_executor_v1 USING (true);
CREATE POLICY native_projection_lookup ON pi1_mgw_native_fixture_v1.sessions FOR SELECT
  TO pi1_mgw_hook_owner_v1,pi1_memory_rpc_executor_v1 USING (true);
GRANT USAGE ON SCHEMA pi1_mgw_control_v1,pi1_mgw_native_fixture_v1
  TO pi1_mgw_hook_owner_v1,pi1_memory_rpc_executor_v1;
GRANT SELECT ON pi1_mgw_control_v1.gateway,pi1_mgw_native_fixture_v1.sessions
  TO pi1_mgw_hook_owner_v1,pi1_memory_rpc_executor_v1;
GRANT USAGE ON SCHEMA pi1_memory_rpc_private_v1 TO pi1_mgw_hook_owner_v1;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.uuid_value(jsonb) TO pi1_mgw_hook_owner_v1;

-- One service-gateway registry, one fixed lock. This serializes OUR registry writes with reads through COMMIT.
-- No trigger is installed on the native projection: actual platform Auth cooperation is NOT being simulated.
CREATE FUNCTION pi1_mgw_private_v1.lock_registry_write() RETURNS trigger
LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
  IF TG_OP IN ('DELETE','TRUNCATE') THEN
    RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='MGW_REGISTRY_RESET_FORBIDDEN';
  END IF;
  PERFORM pg_advisory_xact_lock(1446972231,1);
  RETURN NULL; -- Statement-level trigger; no row is suppressed.
END $$;
CREATE TRIGGER gateway_write_lock BEFORE INSERT OR UPDATE OR DELETE OR TRUNCATE
  ON pi1_mgw_control_v1.gateway FOR EACH STATEMENT EXECUTE FUNCTION pi1_mgw_private_v1.lock_registry_write();
-- A control operator must not accidentally revive old JWTs by disable/re-enable, replacement or window changes.
-- This is LOCAL monotonicity, not protection against privileged trigger bypass, rollback of a whole DB or restore.
CREATE FUNCTION pi1_mgw_private_v1.guard_registry_epoch() RETURNS trigger
LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
  IF NEW.credential_epoch < OLD.credential_epoch OR
    ((to_jsonb(NEW)-'credential_epoch') IS DISTINCT FROM (to_jsonb(OLD)-'credential_epoch')
      AND NEW.credential_epoch <= OLD.credential_epoch) THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='MGW_REGISTRY_EPOCH_ADVANCE_REQUIRED';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER gateway_epoch_guard BEFORE UPDATE ON pi1_mgw_control_v1.gateway
  FOR EACH ROW EXECUTE FUNCTION pi1_mgw_private_v1.guard_registry_epoch();

CREATE FUNCTION pi1_mgw_hook_v1.custom_access_token(event jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE
  c jsonb; g pi1_mgw_control_v1.gateway; n pi1_mgw_native_fixture_v1.sessions;
  issued numeric; expires numeric; now_s numeric; capped numeric;
BEGIN
  IF session_user <> 'supabase_auth_admin' THEN RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='MGW_HOOK_CALLER_REQUIRED'; END IF;
  IF current_setting('transaction_isolation') <> 'read committed' THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='MGW_HOOK_READ_COMMITTED_REQUIRED';
  END IF;
  IF jsonb_typeof(event) IS DISTINCT FROM 'object' OR octet_length(event::text)>16384
    OR NOT pi1_memory_rpc_private_v1.uuid_value(event->'user_id')
    OR jsonb_typeof(event->'claims') IS DISTINCT FROM 'object' THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='MGW_HOOK_REJECTED';
  END IF;
  c := (event->'claims')-'pi1_gateway'; -- Reserved output is NEVER copied from metadata/input.
  IF c->>'sub' IS DISTINCT FROM event->>'user_id' OR c->>'role' IS DISTINCT FROM 'authenticated'
    OR NOT pi1_memory_rpc_private_v1.uuid_value(c->'session_id') THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='MGW_HOOK_REJECTED';
  END IF;
  -- Deny-only MVCC prefilter: unrelated ordinary sessions must not wait for a registry writer.
  -- A concurrent enrollment may yield ordinary claims, NEVER gateway authority from this unlocked read.
  -- Matching tuples still take the lock and re-read all authorization state below.
  -- Refresh has no OAuth client authentication: any client_id presence is outside this candidate.
  IF c ? 'client_id' OR NOT EXISTS (SELECT 1 FROM pi1_mgw_control_v1.gateway WHERE singleton
    AND subject::text=c->>'sub' AND session_id::text=c->>'session_id' AND issuer=c->>'iss') THEN
    RETURN jsonb_build_object('claims',c);
  END IF;
  PERFORM pg_advisory_xact_lock_shared(1446972231,1);
  SELECT * INTO g FROM pi1_mgw_control_v1.gateway WHERE singleton;
  -- An unregistered/new service session gets no gateway role; it may be enrolled only by trusted control.
  IF NOT FOUND OR NOT g.enabled OR g.state<>'active' OR g.subject::text<>c->>'sub'
    OR g.session_id::text<>c->>'session_id' OR g.issuer IS DISTINCT FROM c->>'iss'
    OR g.valid_from>clock_timestamp() OR g.valid_until<=clock_timestamp() THEN
    RETURN jsonb_build_object('claims',c);
  END IF;
  SELECT * INTO n FROM pi1_mgw_native_fixture_v1.sessions WHERE session_id=g.session_id AND subject=g.subject;
  IF NOT FOUND OR NOT n.active OR n.expires_at<=clock_timestamp() THEN RETURN jsonb_build_object('claims',c); END IF;
  IF c->'aud' IS DISTINCT FROM '"authenticated"'::jsonb AND c->'aud' IS DISTINCT FROM '["authenticated"]'::jsonb THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='MGW_HOOK_REJECTED';
  END IF;
  IF c->'is_anonymous' IS DISTINCT FROM 'false'::jsonb
    OR jsonb_typeof(c->'iat') IS DISTINCT FROM 'number' OR c->>'iat' !~ '^[1-9][0-9]{0,11}$'
    OR jsonb_typeof(c->'exp') IS DISTINCT FROM 'number' OR c->>'exp' !~ '^[1-9][0-9]{0,11}$' THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='MGW_HOOK_REJECTED';
  END IF;
  issued:=(c->>'iat')::numeric; expires:=(c->>'exp')::numeric; now_s:=extract(epoch FROM clock_timestamp());
  capped:=floor(least(expires,issued+g.max_token_seconds,extract(epoch FROM g.valid_until),extract(epoch FROM n.expires_at)));
  IF issued>now_s OR capped<=now_s OR expires>253402300799 OR capped-issued NOT BETWEEN 1 AND g.max_token_seconds THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='MGW_HOOK_REJECTED';
  END IF;
  c:=jsonb_set(jsonb_set(c,'{role}','"pi1_memory_rpc_gateway_v1"'::jsonb),'{exp}',to_jsonb(capped));
  c:=jsonb_set(c,'{pi1_gateway}',jsonb_build_object('profile','supabase-auth-managed-read.v1-candidate',
    'generation',g.generation,'credential_epoch',g.credential_epoch));
  RETURN jsonb_build_object('claims',c); -- Auth signing/refresh is NOT implemented by this function/test.
END $$;
ALTER FUNCTION pi1_mgw_hook_v1.custom_access_token(jsonb) OWNER TO pi1_mgw_hook_owner_v1;
GRANT USAGE ON SCHEMA pi1_mgw_hook_v1 TO supabase_auth_admin;

CREATE FUNCTION pi1_mgw_private_v1.assert_gateway() RETURNS void
LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE raw text; c jsonb; proof jsonb; g pi1_mgw_control_v1.gateway; n pi1_mgw_native_fixture_v1.sessions;
  issued numeric; expires numeric; now_s numeric;
BEGIN
  IF session_user<>'authenticator' OR current_setting('role',true) IS DISTINCT FROM 'pi1_memory_rpc_gateway_v1'
    OR current_setting('request.method',true) IS DISTINCT FROM 'POST'
    OR current_setting('transaction_isolation')<>'read committed' THEN
    RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='MGW_GATEWAY_REJECTED';
  END IF;
  raw:=current_setting('request.jwt.claims',true);
  IF raw IS NULL OR octet_length(raw) NOT BETWEEN 2 AND 8192 THEN
    RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='MGW_GATEWAY_REJECTED';
  END IF;
  BEGIN c:=raw::jsonb;
  EXCEPTION WHEN invalid_text_representation THEN RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='MGW_GATEWAY_REJECTED'; END;
  proof:=c->'pi1_gateway';
  IF jsonb_typeof(c) IS DISTINCT FROM 'object' OR c->>'role' IS DISTINCT FROM 'pi1_memory_rpc_gateway_v1'
    OR c ? 'client_id'
    OR NOT pi1_memory_rpc_private_v1.uuid_value(c->'sub') OR NOT pi1_memory_rpc_private_v1.uuid_value(c->'session_id')
    OR c->'is_anonymous' IS DISTINCT FROM 'false'::jsonb
    OR (c->'aud' IS DISTINCT FROM '"authenticated"'::jsonb AND c->'aud' IS DISTINCT FROM '["authenticated"]'::jsonb)
    OR jsonb_typeof(c->'iat') IS DISTINCT FROM 'number' OR c->>'iat' !~ '^[1-9][0-9]{0,11}$'
    OR jsonb_typeof(c->'exp') IS DISTINCT FROM 'number' OR c->>'exp' !~ '^[1-9][0-9]{0,11}$'
    OR pi1_memory_rpc_private_v1.keys(proof,ARRAY['profile','generation','credential_epoch']) IS NOT TRUE
    OR proof->>'profile' IS DISTINCT FROM 'supabase-auth-managed-read.v1-candidate'
    OR NOT pi1_memory_rpc_private_v1.uuid_value(proof->'generation')
    OR jsonb_typeof(proof->'credential_epoch') IS DISTINCT FROM 'number'
    OR proof->>'credential_epoch' !~ '^[1-9][0-9]{0,15}$' THEN
    RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='MGW_GATEWAY_REJECTED';
  END IF;
  -- Acquire BEFORE fetching registry state; waiters must see the committed replacement/revocation.
  PERFORM pg_advisory_xact_lock_shared(1446972231,1);
  SELECT * INTO g FROM pi1_mgw_control_v1.gateway WHERE singleton;
  IF NOT FOUND OR NOT g.enabled OR g.state<>'active' OR g.issuer IS DISTINCT FROM c->>'iss'
    OR g.subject::text<>c->>'sub' OR g.session_id::text<>c->>'session_id'
    OR g.generation::text<>proof->>'generation' OR g.credential_epoch::numeric<>(proof->>'credential_epoch')::numeric THEN
    RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='MGW_GATEWAY_REJECTED';
  END IF;
  SELECT * INTO n FROM pi1_mgw_native_fixture_v1.sessions WHERE session_id=g.session_id AND subject=g.subject;
  IF NOT FOUND OR NOT n.active OR n.expires_at<=clock_timestamp() THEN
    RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='MGW_GATEWAY_REJECTED';
  END IF;
  issued:=(c->>'iat')::numeric; expires:=(c->>'exp')::numeric; now_s:=extract(epoch FROM clock_timestamp());
  IF g.valid_from>clock_timestamp() OR g.valid_until<=clock_timestamp()
    OR issued>now_s OR expires<=now_s OR expires>253402300799 OR expires-issued NOT BETWEEN 1 AND g.max_token_seconds THEN
    RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='MGW_GATEWAY_REJECTED';
  END IF;
END $$;

CREATE FUNCTION pi1_mgw_private_v1.run_managed_read(p_profile text,p_identity jsonb,p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE result jsonb;
BEGIN
  -- Check gateway BEFORE interpreting any caller-supplied user identity, and AGAIN after business locks/work.
  PERFORM pi1_mgw_private_v1.assert_gateway();
  IF p_profile IS DISTINCT FROM 'supabase-auth-managed-read.v1-candidate' THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='MGW_PROFILE_REQUIRED';
  END IF;
  result:=pi1_memory_rpc_private_v1.run_read('supabase-https-rpc-read.v1-candidate',p_identity,p_request);
  PERFORM pi1_mgw_private_v1.assert_gateway();
  RETURN result; -- Still pre-COMMIT. A final gate failure aborts the SELECT, including newly issued cursors.
END $$;
ALTER FUNCTION pi1_mgw_private_v1.run_managed_read(text,jsonb,jsonb) OWNER TO pi1_memory_rpc_executor_v1;
CREATE FUNCTION pi1_mgw_rpc_v1.read_dispatch(p_profile text,p_identity jsonb,p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
  IF session_user<>'authenticator' OR current_user<>'pi1_memory_rpc_gateway_v1' THEN
    RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='MGW_CALLER_REQUIRED';
  END IF;
  PERFORM set_config('response.headers','[{"Cache-Control":"no-store"}]',true);
  RETURN pi1_mgw_private_v1.run_managed_read(p_profile,p_identity,p_request);
END $$;
ALTER FUNCTION pi1_mgw_rpc_v1.read_dispatch(text,jsonb,jsonb) OWNER TO pi14_owner;

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA pi1_mgw_rpc_v1,pi1_mgw_private_v1,pi1_mgw_hook_v1 FROM PUBLIC;
GRANT USAGE ON SCHEMA pi1_mgw_rpc_v1,pi1_mgw_private_v1 TO pi1_memory_rpc_gateway_v1;
GRANT USAGE ON SCHEMA pi1_mgw_private_v1 TO pi1_memory_rpc_executor_v1;
GRANT EXECUTE ON FUNCTION pi1_mgw_private_v1.assert_gateway(),pi1_mgw_private_v1.run_managed_read(text,jsonb,jsonb)
  TO pi1_memory_rpc_executor_v1;
GRANT EXECUTE ON FUNCTION pi1_mgw_hook_v1.custom_access_token(jsonb) TO supabase_auth_admin;
GRANT EXECUTE ON FUNCTION pi1_mgw_rpc_v1.read_dispatch(text,jsonb,jsonb),pi1_mgw_private_v1.run_managed_read(text,jsonb,jsonb)
  TO pi1_memory_rpc_gateway_v1;
-- The NEW disposable target has no gateway-accessible legacy wrapper/definer that skips the new gate.
-- The frozen SQL source is untouched. This is not evidence of any old cloud executor being excluded.
REVOKE EXECUTE ON FUNCTION pi1_memory_rpc_v1.read_dispatch(text,jsonb,jsonb),pi1_memory_rpc_private_v1.run_read(text,jsonb,jsonb)
  FROM pi1_memory_rpc_gateway_v1;
