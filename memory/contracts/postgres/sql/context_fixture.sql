-- PI-1.4 ONLY: a fixture authority, NOT Auth, JWT validation, or a production migration.
-- Bootstrap executes only in the freshly owned synthetic cluster.
CREATE ROLE pi14_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE pi14_policy NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE pi14_integrity NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE pi14_reader NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE pi14_writer NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE pi14_context_reader NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE pi14_api NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
REVOKE ALL ON DATABASE postgres FROM PUBLIC;
GRANT CONNECT ON DATABASE postgres TO pi14_api;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
CREATE SCHEMA pi14_fixture AUTHORIZATION pi14_owner;
CREATE TABLE pi14_fixture.bindings (
  backend_pid integer NOT NULL,
  transaction_id xid8 NOT NULL,
  session_login name NOT NULL,
  owner_id uuid NOT NULL,
  actor_id uuid NOT NULL,
  credential_epoch bigint NOT NULL CHECK (credential_epoch BETWEEN 1 AND 9007199254740991),
  purpose text NOT NULL CHECK (purpose IN ('development','research','personal','maintenance')),
  destination_id uuid NOT NULL,
  scope_kind text NOT NULL CHECK (scope_kind IN ('user','restricted')),
  project_id uuid, device_id uuid, task_id uuid, agent_id uuid, model_id uuid, tool_id uuid,
  PRIMARY KEY (backend_pid,transaction_id),
  CHECK ((scope_kind='user' AND num_nonnulls(project_id,device_id,task_id,agent_id,model_id,tool_id)=0)
      OR (scope_kind='restricted' AND num_nonnulls(project_id,device_id,task_id,agent_id,model_id,tool_id)>0))
);
ALTER TABLE pi14_fixture.bindings OWNER TO pi14_owner;
ALTER TABLE pi14_fixture.bindings ENABLE ROW LEVEL SECURITY;
ALTER TABLE pi14_fixture.bindings FORCE ROW LEVEL SECURITY;
CREATE POLICY own_backend_transaction ON pi14_fixture.bindings FOR SELECT TO pi14_context_reader
USING (backend_pid=pg_backend_pid() AND transaction_id=pg_current_xact_id() AND session_login=session_user);
GRANT USAGE ON SCHEMA pi14_fixture TO pi14_context_reader,pi14_policy,pi14_integrity,pi14_reader,pi14_writer;
GRANT SELECT ON pi14_fixture.bindings TO pi14_context_reader;
CREATE FUNCTION pi14_fixture.current_context() RETURNS pi14_fixture.bindings
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog AS $$
  SELECT b FROM pi14_fixture.bindings AS b
  WHERE b.backend_pid=pg_backend_pid() AND b.transaction_id=pg_current_xact_id() AND b.session_login=session_user
$$;
ALTER FUNCTION pi14_fixture.current_context() OWNER TO pi14_context_reader;
REVOKE ALL ON FUNCTION pi14_fixture.current_context() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pi14_fixture.current_context() TO pi14_policy,pi14_integrity,pi14_reader,pi14_writer;
-- Only the fixture administrator can bind a backend + transaction + login.
-- The API role cannot INSERT/SELECT bindings, call a binder, SET ROLE, or forge this with a custom GUC.
