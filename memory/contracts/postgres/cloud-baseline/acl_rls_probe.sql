-- Opt-in, approved-target-only synthetic probe. NOT a migration or a service.
-- Never auto-run this file or substitute an existing table. No connection settings,
-- project identifiers, credentials, Auth users, JWT claims, or business inputs.
-- Requires a separate target/permission preflight and explicit approval to execute.
-- Exactly one ordinary public table and two integer rows, in a transaction that
-- ends with ROLLBACK. CREATE TABLE invokes existing database DDL event triggers.
-- No function bodies are read, modified, or manually called; no policies created.
-- SET LOCAL ROLE below is an administrative SQL permission test, NOT a login test.
-- The only GRANT is SELECT on this uncommitted probe table, never PUBLIC/role grants.
-- Stop on a provider filter. On an uncertain result, read back; NEVER blindly replay
-- or DROP an object. Do not weaken guards or fix platform settings during the probe.
-- Rollback removes logical test objects/grants, not platform logs, WAL or OID gaps.

BEGIN;
SET LOCAL lock_timeout = '3s';
SET LOCAL statement_timeout = '12s';
SET LOCAL idle_in_transaction_session_timeout = '15s';
SET LOCAL row_security = on;

DO $acl_rls_probe$
DECLARE
  helper record;
  checked_role record;
  probe_oid oid;
  phase integer;
  target_role text;
  privilege_name text;
  observed bigint;
  acl_denials integer := 0;
  ordinary_rls_checks integer := 0;
  bypass_controls integer := 0;
  owner_controls integer := 0;
  before_metadata jsonb;
  current_metadata jsonb;
BEGIN
  IF CURRENT_USER <> 'postgres' OR SESSION_USER <> 'postgres'
     OR pg_catalog.current_database() <> 'postgres'
     OR pg_catalog.current_setting('server_version_num')::integer / 10000 <> 17
     OR NOT pg_catalog.has_schema_privilege(CURRENT_USER, 'public', 'CREATE')
  THEN
    RAISE EXCEPTION 'probe identity, version or schema permission mismatch';
  END IF;
  IF pg_catalog.to_regclass('public.pi_acl_rls_probe') IS NOT NULL THEN
    RAISE EXCEPTION 'probe name occupied: do not reuse, replace or drop it';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_catalog.pg_namespace AS n
    WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
      AND n.nspname NOT IN ('public','auth','storage','realtime','extensions',
        'graphql','graphql_public','net','pgbouncer','pgsodium','pgsodium_masks',
        'supabase_functions','supabase_migrations','supabase_vault','vault',
        'cron','_analytics','_realtime','_supavisor','_supabase')
  ) OR EXISTS (
    SELECT 1 FROM pg_catalog.pg_class WHERE relnamespace = 'public'::pg_catalog.regnamespace
  ) OR EXISTS (
    SELECT 1 FROM pg_catalog.pg_type
    WHERE typnamespace = 'public'::pg_catalog.regnamespace AND typtype IN ('e','d')
  ) THEN
    RAISE EXCEPTION 'unexpected application schema, relation, enum or domain';
  END IF;

  -- Deliberately exclude function bodies and configuration from this projection,
  -- the snapshots, and output. Only signature/owner/ACL attributes are inspected.
  SELECT p.oid, p.proowner, p.pronargs, p.proallargtypes, p.prokind,
         p.prorettype, p.prosecdef, p.proacl
  INTO helper FROM pg_catalog.pg_proc AS p
  WHERE p.oid = pg_catalog.to_regprocedure('public.rls_auto_enable()');
  IF NOT FOUND THEN
    RAISE EXCEPTION 'expected helper missing';
  END IF;
  IF helper.proowner <> 'postgres'::pg_catalog.regrole OR helper.pronargs <> 0
     OR helper.proallargtypes IS NOT NULL OR helper.prokind <> 'f'
     OR helper.prorettype <> 'pg_catalog.event_trigger'::pg_catalog.regtype
     OR helper.prosecdef IS DISTINCT FROM true
     OR NOT pg_catalog.has_function_privilege('postgres', helper.oid, 'EXECUTE')
     OR EXISTS (
       SELECT 1 FROM pg_catalog.aclexplode(COALESCE(helper.proacl,
         pg_catalog.acldefault('f', helper.proowner))) AS a
       WHERE a.grantee <> 'postgres'::pg_catalog.regrole
     )
  THEN
    RAISE EXCEPTION 'helper signature, owner, attributes or ACL mismatch';
  END IF;
  IF (SELECT count(*) FROM pg_catalog.pg_proc AS p
      WHERE p.pronamespace = 'public'::pg_catalog.regnamespace AND NOT EXISTS (
        SELECT 1 FROM pg_catalog.pg_depend AS d
        WHERE d.classid = 'pg_catalog.pg_proc'::pg_catalog.regclass
          AND d.objid = p.oid AND d.deptype = 'e')) <> 1
     OR (SELECT count(*) FROM pg_catalog.pg_event_trigger WHERE evtfoid = helper.oid) <> 1
     OR (SELECT count(*) FROM pg_catalog.pg_event_trigger
         WHERE evtname = 'ensure_rls' AND evtowner = 'postgres'::pg_catalog.regrole
           AND evtfoid = helper.oid AND evtevent = 'ddl_command_end' AND evtenabled = 'O'
           AND evttags = ARRAY['CREATE TABLE','CREATE TABLE AS','SELECT INTO']::text[]) <> 1
  THEN
    RAISE EXCEPTION 'application routine or helper event-trigger metadata mismatch';
  END IF;

  FOREACH target_role IN ARRAY ARRAY['anon','authenticated','service_role']::text[] LOOP
    SELECT r.rolsuper, r.rolbypassrls INTO checked_role
    FROM pg_catalog.pg_roles AS r WHERE r.rolname = target_role;
    IF NOT FOUND THEN
      RAISE EXCEPTION 'expected test role missing';
    END IF;
    IF checked_role.rolsuper OR checked_role.rolbypassrls IS DISTINCT FROM (target_role = 'service_role')
       OR NOT pg_catalog.pg_has_role(SESSION_USER, target_role, 'SET')
       OR NOT pg_catalog.has_schema_privilege(target_role, 'public', 'USAGE')
       OR pg_catalog.has_schema_privilege(target_role, 'public', 'CREATE')
       OR pg_catalog.pg_has_role(target_role, 'postgres', 'USAGE')
       OR pg_catalog.pg_has_role(target_role, 'supabase_admin', 'USAGE')
       OR pg_catalog.has_function_privilege(target_role, helper.oid, 'EXECUTE')
    THEN
      RAISE EXCEPTION 'test role attributes, permissions or SET authority mismatch';
    END IF;
  END LOOP;
  IF EXISTS (
    SELECT 1 FROM (
      SELECT a.grantee
      FROM (VALUES ('r'::"char"),('S'::"char"),('f'::"char")) AS k(object_type)
      LEFT JOIN pg_catalog.pg_default_acl AS d ON d.defaclrole = 'postgres'::pg_catalog.regrole
        AND d.defaclnamespace = 0 AND d.defaclobjtype = k.object_type
      CROSS JOIN LATERAL pg_catalog.aclexplode(COALESCE(d.defaclacl,
        pg_catalog.acldefault(k.object_type, 'postgres'::pg_catalog.regrole))) AS a
      UNION ALL
      SELECT a.grantee FROM pg_catalog.pg_default_acl AS d
      CROSS JOIN LATERAL pg_catalog.aclexplode(d.defaclacl) AS a
      WHERE d.defaclrole = 'postgres'::pg_catalog.regrole
        AND d.defaclnamespace = 'public'::pg_catalog.regnamespace AND d.defaclobjtype IN ('r','S','f')
    ) AS g WHERE g.grantee IN (0, 'anon'::pg_catalog.regrole,
      'authenticated'::pg_catalog.regrole, 'service_role'::pg_catalog.regrole)
  ) THEN
    RAISE EXCEPTION 'postgres default grants no longer match hardened precondition';
  END IF;

  -- Same selected metadata before/after; only this probe relation is excluded.
  -- No existing table contents, function bodies, policy expressions or secrets.
  FOR phase IN 0..1 LOOP
    SELECT pg_catalog.jsonb_build_object(
      'defaults', (SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(d.oid,
        d.defaclrole,d.defaclnamespace,d.defaclobjtype,d.defaclacl::text) ORDER BY d.oid)
        FROM pg_catalog.pg_default_acl AS d),
      'routines', (SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(p.oid,
        p.pronamespace,p.proowner,p.prokind,p.prorettype,p.pronargs,p.proargtypes::text,
        p.prosecdef,p.proacl::text) ORDER BY p.oid) FROM pg_catalog.pg_proc AS p),
      'relations', (SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(c.oid,
        c.relnamespace,c.relkind,c.relowner,c.relacl::text,c.relrowsecurity,
        c.relforcerowsecurity) ORDER BY c.oid)
        FROM pg_catalog.pg_class AS c JOIN pg_catalog.pg_namespace AS n ON n.oid=c.relnamespace
        WHERE n.nspname !~ '^pg_(toast_)?temp_' AND c.oid IS DISTINCT FROM probe_oid),
      'column_acls', (SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(a.attrelid,
        a.attnum,a.attacl::text) ORDER BY a.attrelid,a.attnum)
        FROM pg_catalog.pg_attribute AS a JOIN pg_catalog.pg_class AS c ON c.oid=a.attrelid
        JOIN pg_catalog.pg_namespace AS n ON n.oid=c.relnamespace
        WHERE n.nspname !~ '^pg_(toast_)?temp_' AND a.attacl IS NOT NULL
          AND c.oid IS DISTINCT FROM probe_oid),
      'schemas', (SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(n.oid,
        n.nspname,n.nspowner,n.nspacl::text) ORDER BY n.oid)
        FROM pg_catalog.pg_namespace AS n WHERE n.nspname !~ '^pg_(toast_)?temp_'),
      'events', (SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(e.oid,
        e.evtname,e.evtowner,e.evtfoid,e.evtevent,e.evtenabled,e.evttags) ORDER BY e.oid)
        FROM pg_catalog.pg_event_trigger AS e),
      'role_flags', (SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(r.oid,
        r.rolname,r.rolsuper,r.rolbypassrls) ORDER BY r.oid)
        FROM pg_catalog.pg_roles AS r WHERE r.rolname IN ('anon','authenticated','service_role'))
    ) INTO current_metadata;
    IF phase = 1 THEN
      IF current_metadata IS DISTINCT FROM before_metadata THEN
        RAISE EXCEPTION 'selected non-probe permission/security metadata changed';
      END IF;
      EXIT;
    END IF;
    before_metadata := current_metadata;

    CREATE TABLE public.pi_acl_rls_probe (marker integer NOT NULL);
    SELECT c.oid INTO probe_oid FROM pg_catalog.pg_class AS c
    WHERE c.oid = pg_catalog.to_regclass('public.pi_acl_rls_probe')
      AND c.relkind = 'r' AND c.relowner = 'postgres'::pg_catalog.regrole
      AND c.relrowsecurity AND NOT c.relforcerowsecurity;
    IF NOT FOUND THEN
      RAISE EXCEPTION 'automatic RLS or probe relation attributes not as expected: do not fix them';
    END IF;
    IF (SELECT count(*) FROM pg_catalog.pg_class
        WHERE relnamespace = 'public'::pg_catalog.regnamespace) <> 1
       OR EXISTS (SELECT 1 FROM pg_catalog.pg_policy WHERE polrelid = probe_oid)
       OR EXISTS (SELECT 1 FROM pg_catalog.pg_trigger WHERE tgrelid = probe_oid AND NOT tgisinternal)
       OR EXISTS (
         SELECT 1 FROM pg_catalog.pg_class AS c
         CROSS JOIN LATERAL pg_catalog.aclexplode(COALESCE(c.relacl,
           pg_catalog.acldefault('r',c.relowner))) AS a
         WHERE c.oid = probe_oid AND a.grantee <> 'postgres'::pg_catalog.regrole
       )
    THEN
      RAISE EXCEPTION 'unexpected probe objects, policies, row triggers or initial ACL';
    END IF;
    FOREACH target_role IN ARRAY ARRAY['anon','authenticated','service_role']::text[] LOOP
      FOREACH privilege_name IN ARRAY ARRAY['SELECT','INSERT','UPDATE','DELETE',
          'TRUNCATE','REFERENCES','TRIGGER','MAINTAIN']::text[] LOOP
        IF pg_catalog.has_table_privilege(target_role, probe_oid, privilege_name) THEN
          RAISE EXCEPTION 'unexpected effective initial table privilege';
        END IF;
      END LOOP;
      IF pg_catalog.has_any_column_privilege(target_role, probe_oid, 'SELECT') THEN
        RAISE EXCEPTION 'unexpected effective initial column SELECT';
      END IF;
    END LOOP;

    INSERT INTO public.pi_acl_rls_probe (marker) VALUES (11),(22);
    SELECT count(*) INTO observed FROM public.pi_acl_rls_probe;
    IF observed IS DISTINCT FROM 2::bigint THEN
      RAISE EXCEPTION 'nonempty owner control failed';
    END IF;
    owner_controls := owner_controls + 1;

    FOREACH target_role IN ARRAY ARRAY['anon','authenticated','service_role']::text[] LOOP
      EXECUTE pg_catalog.format('SET LOCAL ROLE %I', target_role);
      IF CURRENT_USER IS DISTINCT FROM target_role THEN
        RAISE EXCEPTION 'ACL test did not enter requested SQL role';
      END IF;
      BEGIN
        EXECUTE 'SELECT count(*) FROM public.pi_acl_rls_probe' INTO observed;
        RAISE EXCEPTION 'missing-grant SELECT unexpectedly succeeded';
      EXCEPTION WHEN insufficient_privilege THEN
        -- Only the SELECT's exact SQLSTATE 42501 is expected; not SET ROLE errors,
        -- generic exceptions, provider failures, empty results or timeouts.
        acl_denials := acl_denials + 1;
      END;
      EXECUTE 'SET LOCAL ROLE NONE';
    END LOOP;

    GRANT SELECT ON TABLE public.pi_acl_rls_probe TO anon, authenticated, service_role;
    FOREACH target_role IN ARRAY ARRAY['anon','authenticated','service_role']::text[] LOOP
      EXECUTE pg_catalog.format('SET LOCAL ROLE %I', target_role);
      IF CURRENT_USER IS DISTINCT FROM target_role
         OR NOT pg_catalog.has_table_privilege(CURRENT_USER, probe_oid, 'SELECT')
      THEN
        RAISE EXCEPTION 'RLS test role or explicit probe-only SELECT mismatch';
      END IF;
      EXECUTE 'SELECT count(*) FROM public.pi_acl_rls_probe' INTO observed;
      IF target_role = 'service_role' THEN
        IF pg_catalog.row_security_active(probe_oid) OR observed IS DISTINCT FROM 2::bigint THEN
          RAISE EXCEPTION 'BYPASSRLS counterexample not observed';
        END IF;
        bypass_controls := bypass_controls + 1;
      ELSE
        IF NOT pg_catalog.row_security_active(probe_oid) OR observed IS DISTINCT FROM 0::bigint THEN
          RAISE EXCEPTION 'ordinary-role default-deny RLS failed';
        END IF;
        ordinary_rls_checks := ordinary_rls_checks + 1;
      END IF;
      EXECUTE 'SET LOCAL ROLE NONE';
    END LOOP;
    IF CURRENT_USER <> 'postgres' OR SESSION_USER <> 'postgres' THEN
      RAISE EXCEPTION 'SQL role reset failed';
    END IF;
    SELECT count(*) INTO observed FROM public.pi_acl_rls_probe;
    IF observed IS DISTINCT FROM 2::bigint THEN
      RAISE EXCEPTION 'final nonempty owner control failed';
    END IF;
    owner_controls := owner_controls + 1;
    IF acl_denials <> 3 OR ordinary_rls_checks <> 2 OR bypass_controls <> 1 OR owner_controls <> 2 THEN
      RAISE EXCEPTION 'probe did not reach every required check';
    END IF;
  END LOOP;
END
$acl_rls_probe$;

ROLLBACK;

-- Guarded path acknowledgement, not standalone evidence or independently retained
-- row observations: these labels apply only if the WHOLE batch completed without
-- an error. Compare the batch MD5 for copy integrity (not a security attestation),
-- retain the saved input's SHA-256, and perform a separate metadata readback.
SELECT pg_catalog.jsonb_build_object(
  'submitted_batch_md5', pg_catalog.md5(pg_catalog.current_query()),
  'guarded_assertion_path', 'completed',
  'acl_denials_sqlstate_42501', 3,
  'ordinary_role_default_deny_checks', 2,
  'bypass_role_counterexample_checks', 1,
  'nonempty_owner_controls', 2,
  'transaction_end', 'rollback',
  'probe_relation_absent', pg_catalog.to_regclass('public.pi_acl_rls_probe') IS NULL
) AS acl_rls_probe_result;
