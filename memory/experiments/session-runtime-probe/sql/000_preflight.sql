-- READ ONLY. New-unit gates only; no Auth tables, policies, rows, or role inventory.
-- Run only AFTER dedicated-target/free-budget/blank-entry/controlled-channel gates.
BEGIN READ ONLY;
SET LOCAL statement_timeout = '5s';
SET LOCAL lock_timeout = '1s';
SET LOCAL idle_in_transaction_session_timeout = '10s';
SET LOCAL search_path = pg_catalog;
SELECT jsonb_build_object(
  'maintenance_non_superuser', NOT r.rolsuper,
  'can_create_restricted_roles', r.rolcreaterole,
  'database_create', has_database_privilege(current_user, current_database(), 'CREATE'),
  'durable_server_writes', current_setting('fsync') = 'on' AND current_setting('full_page_writes') = 'on',
  'public_connect', EXISTS (
    SELECT 1 FROM pg_database d, LATERAL aclexplode(COALESCE(d.datacl, acldefault('d', d.datdba))) a
    WHERE d.datname = current_database() AND a.grantee = 0 AND a.privilege_type = 'CONNECT'),
  'public_temp_absent', NOT EXISTS (
    SELECT 1 FROM pg_database d, LATERAL aclexplode(COALESCE(d.datacl, acldefault('d', d.datdba))) a
    WHERE d.datname = current_database() AND a.grantee = 0 AND a.privilege_type = 'TEMPORARY'),
  'public_schema_create_absent', NOT EXISTS (
    SELECT 1 FROM pg_namespace n, LATERAL aclexplode(COALESCE(n.nspacl, acldefault('n', n.nspowner))) a
    WHERE a.grantee = 0 AND a.privilege_type = 'CREATE'),
  'new_names_absent', NOT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = 'pi1_session_probe_v1')
    AND NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname IN ('pi1_probe_owner_v1', 'pi1_probe_runtime_v1')),
  'server_major_supported', current_setting('server_version_num')::integer / 10000 = 17
) AS gates FROM pg_roles r WHERE r.rolname = current_user;
ROLLBACK;
-- ALL booleans must be true. Unknown/false: STOP, do not alter existing PUBLIC ACLs.
