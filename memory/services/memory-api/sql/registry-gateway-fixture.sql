-- SEPARATELY APPROVED LOCAL CANDIDATE ONLY. Not a hosted migration, Auth setup or B repair.
-- This profile authorizes the SERVER-HELD gateway bearer from OUR registry, NOT current Auth eligibility.
-- A platform ban/logout alone is NOT a reliable registry revocation. Trusted registry COMMIT is required.
-- Requires the unchanged business fixtures in a fresh, owned, TCP-disabled PG 17.11.
-- All Hook events and request.jwt.claims in this experiment are synthetic, NOT signed/verified JWTs.
DO $$ BEGIN
  IF session_user <> 'pi14_admin' OR current_setting('server_version_num') <> '170011'
    OR current_setting('listen_addresses') <> ''
    OR current_setting('pi1.memory_rpc_fixture',true) IS DISTINCT FROM 'fresh-synthetic-only'
    OR current_setting('pi1.registry_gateway_fixture',true) IS DISTINCT FROM 'fresh-registry-authority-only-v1'
    OR to_regnamespace('pi1_rgw_rpc_v1') IS NOT NULL OR to_regnamespace('pi1_mgw_rpc_v1') IS NOT NULL
    OR to_regrole('supabase_auth_admin') IS NOT NULL THEN
    RAISE EXCEPTION 'RGW_FRESH_LOCAL_FIXTURE_REQUIRED';
  END IF;
END $$;

-- Local topology only; this does not establish any hosted ACL or Hook caller identity.
CREATE ROLE anon NOLOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE authenticated NOLOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE service_role NOLOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION BYPASSRLS;
GRANT anon,authenticated,service_role TO authenticator WITH INHERIT FALSE, SET TRUE;
CREATE ROLE supabase_auth_admin NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
GRANT CONNECT ON DATABASE postgres TO supabase_auth_admin;
CREATE ROLE pi1_rgw_hook_owner_v1 NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;

CREATE SCHEMA pi1_rgw_rpc_v1 AUTHORIZATION pi14_owner;
CREATE SCHEMA pi1_rgw_private_v1 AUTHORIZATION pi14_owner;
CREATE SCHEMA pi1_rgw_hook_v1 AUTHORIZATION pi14_owner;
CREATE SCHEMA pi1_rgw_control_v1 AUTHORIZATION pi14_owner;
REVOKE ALL ON SCHEMA pi1_rgw_rpc_v1,pi1_rgw_private_v1,pi1_rgw_hook_v1,pi1_rgw_control_v1 FROM PUBLIC;

-- No row is installed; even an explicitly inserted registration defaults disabled/isolated.
-- There is deliberately NO auth.* or synthetic native-session table in this candidate.
CREATE TABLE pi1_rgw_control_v1.gateway (
  singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
  issuer text NOT NULL CHECK (length(issuer) BETWEEN 1 AND 256),
  subject uuid NOT NULL, session_id uuid NOT NULL, generation uuid NOT NULL,
  credential_epoch bigint NOT NULL CHECK (credential_epoch BETWEEN 1 AND 9007199254740991),
  enabled boolean NOT NULL DEFAULT false,
  state text NOT NULL DEFAULT 'isolated' CHECK (state IN ('active','isolated','revoked','refresh_pending')),
  valid_from timestamptz NOT NULL, valid_until timestamptz NOT NULL CHECK (valid_until > valid_from),
  max_token_seconds integer NOT NULL DEFAULT 300 CHECK (max_token_seconds BETWEEN 60 AND 300)
);
ALTER TABLE pi1_rgw_control_v1.gateway OWNER TO pi14_owner;
ALTER TABLE pi1_rgw_control_v1.gateway ENABLE ROW LEVEL SECURITY;
ALTER TABLE pi1_rgw_control_v1.gateway FORCE ROW LEVEL SECURITY;
CREATE POLICY registry_lookup ON pi1_rgw_control_v1.gateway FOR SELECT
  TO pi1_rgw_hook_owner_v1,pi1_memory_rpc_executor_v1 USING (true);
GRANT USAGE ON SCHEMA pi1_rgw_control_v1 TO pi1_rgw_hook_owner_v1,pi1_memory_rpc_executor_v1;
GRANT SELECT ON pi1_rgw_control_v1.gateway TO pi1_rgw_hook_owner_v1,pi1_memory_rpc_executor_v1;
GRANT USAGE ON SCHEMA pi1_memory_rpc_private_v1 TO pi1_rgw_hook_owner_v1;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.uuid_value(jsonb) TO pi1_rgw_hook_owner_v1;

-- Distinct local lock, not the old native/B candidate's lock. Held through transaction settlement.
CREATE FUNCTION pi1_rgw_private_v1.lock_registry_write() RETURNS trigger
LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
  IF TG_OP IN ('DELETE','TRUNCATE') THEN
    RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='RGW_REGISTRY_RESET_FORBIDDEN';
  END IF;
  PERFORM pg_advisory_xact_lock(1446972231,2);
  RETURN NULL;
END $$;
CREATE TRIGGER gateway_write_lock BEFORE INSERT OR UPDATE OR DELETE OR TRUNCATE
  ON pi1_rgw_control_v1.gateway FOR EACH STATEMENT EXECUTE FUNCTION pi1_rgw_private_v1.lock_registry_write();
CREATE FUNCTION pi1_rgw_private_v1.guard_registry_epoch() RETURNS trigger
LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
  IF NEW.credential_epoch < OLD.credential_epoch OR
    ((to_jsonb(NEW)-'credential_epoch') IS DISTINCT FROM (to_jsonb(OLD)-'credential_epoch')
      AND NEW.credential_epoch <= OLD.credential_epoch) THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='RGW_REGISTRY_EPOCH_ADVANCE_REQUIRED';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER gateway_epoch_guard BEFORE UPDATE ON pi1_rgw_control_v1.gateway
  FOR EACH ROW EXECUTE FUNCTION pi1_rgw_private_v1.guard_registry_epoch();

CREATE FUNCTION pi1_rgw_hook_v1.custom_access_token(event jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE
  c jsonb; g pi1_rgw_control_v1.gateway;
  issued numeric; expires numeric; now_s numeric; capped numeric;
BEGIN
  IF session_user <> 'supabase_auth_admin' THEN
    RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='RGW_HOOK_CALLER_REQUIRED';
  END IF;
  IF current_setting('transaction_isolation') <> 'read committed' THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='RGW_HOOK_READ_COMMITTED_REQUIRED';
  END IF;
  IF jsonb_typeof(event) IS DISTINCT FROM 'object' OR octet_length(event::text)>16384
    OR pi1_memory_rpc_private_v1.uuid_value(event->'user_id') IS NOT TRUE
    OR jsonb_typeof(event->'claims') IS DISTINCT FROM 'object' THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='RGW_HOOK_REJECTED';
  END IF;
  -- Neither metadata nor either profile's reserved input can supply gateway authority.
  c := (event->'claims')-'pi1_registry_gateway'-'pi1_gateway';
  IF c->>'sub' IS DISTINCT FROM event->>'user_id' OR c->>'role' IS DISTINCT FROM 'authenticated'
    OR pi1_memory_rpc_private_v1.uuid_value(c->'session_id') IS NOT TRUE THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='RGW_HOOK_REJECTED';
  END IF;
  -- Deny-only unlocked prefilter: unrelated ordinary sessions do not queue behind registry writes.
  -- A matching tuple MUST acquire the lock and reread. No privilege comes from this first snapshot.
  IF c ? 'client_id' OR NOT EXISTS (SELECT 1 FROM pi1_rgw_control_v1.gateway WHERE singleton
    AND subject::text=c->>'sub' AND session_id::text=c->>'session_id' AND issuer=c->>'iss') THEN
    RETURN jsonb_build_object('claims',c);
  END IF;
  PERFORM pg_advisory_xact_lock_shared(1446972231,2);
  SELECT * INTO g FROM pi1_rgw_control_v1.gateway WHERE singleton;
  IF NOT FOUND OR NOT g.enabled OR g.state<>'active' OR g.subject::text<>c->>'sub'
    OR g.session_id::text<>c->>'session_id' OR g.issuer IS DISTINCT FROM c->>'iss'
    OR g.valid_from>clock_timestamp() OR g.valid_until<=clock_timestamp() THEN
    RETURN jsonb_build_object('claims',c);
  END IF;
  IF c->'aud' IS DISTINCT FROM '"authenticated"'::jsonb AND c->'aud' IS DISTINCT FROM '["authenticated"]'::jsonb THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='RGW_HOOK_REJECTED';
  END IF;
  IF c->'is_anonymous' IS DISTINCT FROM 'false'::jsonb
    OR jsonb_typeof(c->'iat') IS DISTINCT FROM 'number' OR c->>'iat' !~ '^[1-9][0-9]{0,11}$'
    OR jsonb_typeof(c->'exp') IS DISTINCT FROM 'number' OR c->>'exp' !~ '^[1-9][0-9]{0,11}$' THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='RGW_HOOK_REJECTED';
  END IF;
  issued:=(c->>'iat')::numeric; expires:=(c->>'exp')::numeric; now_s:=extract(epoch FROM clock_timestamp());
  capped:=floor(least(expires,issued+g.max_token_seconds,extract(epoch FROM g.valid_until)));
  IF issued>now_s OR capped<=now_s OR expires>253402300799 OR capped-issued NOT BETWEEN 1 AND g.max_token_seconds THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='RGW_HOOK_REJECTED';
  END IF;
  c:=jsonb_set(jsonb_set(c,'{role}','"pi1_memory_rpc_gateway_v1"'::jsonb),'{exp}',to_jsonb(capped));
  c:=jsonb_set(c,'{pi1_registry_gateway}',jsonb_build_object('profile','supabase-auth-registry-read.v1-local-candidate',
    'authority','project_registry','generation',g.generation,'credential_epoch',g.credential_epoch));
  RETURN jsonb_build_object('claims',c); -- Actual Auth eligibility, signing and rotation are NOT implemented here.
END $$;
ALTER FUNCTION pi1_rgw_hook_v1.custom_access_token(jsonb) OWNER TO pi1_rgw_hook_owner_v1;
GRANT USAGE ON SCHEMA pi1_rgw_hook_v1 TO supabase_auth_admin;

CREATE FUNCTION pi1_rgw_private_v1.assert_gateway() RETURNS void
LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE
  raw text; c jsonb; proof jsonb; g pi1_rgw_control_v1.gateway;
  issued numeric; expires numeric; now_s numeric;
BEGIN
  IF session_user<>'authenticator' OR current_setting('role',true) IS DISTINCT FROM 'pi1_memory_rpc_gateway_v1'
    OR current_setting('request.method',true) IS DISTINCT FROM 'POST'
    OR current_setting('transaction_isolation')<>'read committed' THEN
    RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='RGW_GATEWAY_REJECTED';
  END IF;
  raw:=current_setting('request.jwt.claims',true);
  IF raw IS NULL OR octet_length(raw) NOT BETWEEN 2 AND 8192 THEN
    RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='RGW_GATEWAY_REJECTED';
  END IF;
  BEGIN c:=raw::jsonb;
  EXCEPTION WHEN invalid_text_representation THEN RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='RGW_GATEWAY_REJECTED'; END;
  proof:=c->'pi1_registry_gateway';
  IF jsonb_typeof(c) IS DISTINCT FROM 'object' OR c->>'role' IS DISTINCT FROM 'pi1_memory_rpc_gateway_v1'
    OR c ? 'client_id' OR c ? 'pi1_gateway'
    OR pi1_memory_rpc_private_v1.uuid_value(c->'sub') IS NOT TRUE
    OR pi1_memory_rpc_private_v1.uuid_value(c->'session_id') IS NOT TRUE
    OR c->'is_anonymous' IS DISTINCT FROM 'false'::jsonb
    OR (c->'aud' IS DISTINCT FROM '"authenticated"'::jsonb AND c->'aud' IS DISTINCT FROM '["authenticated"]'::jsonb)
    OR jsonb_typeof(c->'iat') IS DISTINCT FROM 'number' OR c->>'iat' !~ '^[1-9][0-9]{0,11}$'
    OR jsonb_typeof(c->'exp') IS DISTINCT FROM 'number' OR c->>'exp' !~ '^[1-9][0-9]{0,11}$'
    OR pi1_memory_rpc_private_v1.keys(proof,ARRAY['profile','authority','generation','credential_epoch']) IS NOT TRUE
    OR proof->>'profile' IS DISTINCT FROM 'supabase-auth-registry-read.v1-local-candidate'
    OR proof->>'authority' IS DISTINCT FROM 'project_registry'
    OR pi1_memory_rpc_private_v1.uuid_value(proof->'generation') IS NOT TRUE
    OR jsonb_typeof(proof->'credential_epoch') IS DISTINCT FROM 'number'
    OR proof->>'credential_epoch' !~ '^[1-9][0-9]{0,15}$' THEN
    RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='RGW_GATEWAY_REJECTED';
  END IF;
  -- The lock precedes the authoritative read; revoked writers that already COMMIT cannot be missed.
  PERFORM pg_advisory_xact_lock_shared(1446972231,2);
  SELECT * INTO g FROM pi1_rgw_control_v1.gateway WHERE singleton;
  IF NOT FOUND OR NOT g.enabled OR g.state<>'active' OR g.issuer IS DISTINCT FROM c->>'iss'
    OR g.subject::text<>c->>'sub' OR g.session_id::text<>c->>'session_id'
    OR g.generation::text<>proof->>'generation' OR g.credential_epoch::numeric<>(proof->>'credential_epoch')::numeric THEN
    RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='RGW_GATEWAY_REJECTED';
  END IF;
  issued:=(c->>'iat')::numeric; expires:=(c->>'exp')::numeric; now_s:=extract(epoch FROM clock_timestamp());
  IF g.valid_from>clock_timestamp() OR g.valid_until<=clock_timestamp()
    OR issued>now_s OR expires<=now_s OR expires>253402300799
    OR expires>floor(extract(epoch FROM g.valid_until)) OR expires-issued NOT BETWEEN 1 AND g.max_token_seconds THEN
    RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='RGW_GATEWAY_REJECTED';
  END IF;
END $$;

CREATE FUNCTION pi1_rgw_private_v1.run_registry_read(p_profile text,p_identity jsonb,p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE result jsonb;
BEGIN
  -- Gateway authority first; the unchanged business function still enforces USER identity and permissions.
  PERFORM pi1_rgw_private_v1.assert_gateway();
  IF p_profile IS DISTINCT FROM 'supabase-auth-registry-read.v1-local-candidate' THEN
    RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='RGW_PROFILE_REQUIRED';
  END IF;
  result:=pi1_memory_rpc_private_v1.run_read('supabase-https-rpc-read.v1-candidate',p_identity,p_request);
  PERFORM pi1_rgw_private_v1.assert_gateway();
  RETURN result; -- Before COMMIT; time can expire AFTER this final check, with no proven completion bound.
END $$;
ALTER FUNCTION pi1_rgw_private_v1.run_registry_read(text,jsonb,jsonb) OWNER TO pi1_memory_rpc_executor_v1;
CREATE FUNCTION pi1_rgw_rpc_v1.read_dispatch(p_profile text,p_identity jsonb,p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
  IF session_user<>'authenticator' OR current_user<>'pi1_memory_rpc_gateway_v1' THEN
    RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='RGW_CALLER_REQUIRED';
  END IF;
  PERFORM set_config('response.headers','[{"Cache-Control":"no-store"}]',true);
  RETURN pi1_rgw_private_v1.run_registry_read(p_profile,p_identity,p_request);
END $$;
ALTER FUNCTION pi1_rgw_rpc_v1.read_dispatch(text,jsonb,jsonb) OWNER TO pi14_owner;

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA pi1_rgw_rpc_v1,pi1_rgw_private_v1,pi1_rgw_hook_v1 FROM PUBLIC;
GRANT USAGE ON SCHEMA pi1_rgw_rpc_v1,pi1_rgw_private_v1 TO pi1_memory_rpc_gateway_v1;
GRANT USAGE ON SCHEMA pi1_rgw_private_v1 TO pi1_memory_rpc_executor_v1;
GRANT EXECUTE ON FUNCTION pi1_rgw_private_v1.assert_gateway(),pi1_rgw_private_v1.run_registry_read(text,jsonb,jsonb)
  TO pi1_memory_rpc_executor_v1;
GRANT EXECUTE ON FUNCTION pi1_rgw_hook_v1.custom_access_token(jsonb) TO supabase_auth_admin;
GRANT EXECUTE ON FUNCTION pi1_rgw_rpc_v1.read_dispatch(text,jsonb,jsonb),pi1_rgw_private_v1.run_registry_read(text,jsonb,jsonb)
  TO pi1_memory_rpc_gateway_v1;
-- Remove ungated business entry paths ONLY in this newly owned disposable database.
-- No original SQL source, old/B installation or deployed executor is changed or certified excluded.
REVOKE EXECUTE ON FUNCTION pi1_memory_rpc_v1.read_dispatch(text,jsonb,jsonb),pi1_memory_rpc_private_v1.run_read(text,jsonb,jsonb)
  FROM pi1_memory_rpc_gateway_v1;
