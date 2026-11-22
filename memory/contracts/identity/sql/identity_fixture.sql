-- PI-1.5 ONLY. Overlay for a NEW synthetic PI-1.4 cluster, never a cloud migration.
-- Trusted gateway credentials are part of the TCB. DB does not verify JWT signatures.
CREATE ROLE pi15_gateway NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE pi15_binder NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE pi15_session_reader NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE SCHEMA pi15_control AUTHORIZATION pi14_owner;
CREATE SCHEMA pi15_private AUTHORIZATION pi14_owner;
CREATE SCHEMA pi15_entry AUTHORIZATION pi14_owner;
CREATE TABLE pi15_control.identities (
  issuer text NOT NULL CHECK (length(issuer) BETWEEN 1 AND 200),
  subject text NOT NULL CHECK (length(subject) BETWEEN 1 AND 128),
  owner_id uuid NOT NULL REFERENCES pi14_core.principals(owner_id),
  PRIMARY KEY (issuer,subject), UNIQUE (issuer,subject,owner_id)
);
CREATE TABLE pi15_control.sessions (
  issuer text NOT NULL, subject text NOT NULL, session_id uuid NOT NULL,
  owner_id uuid NOT NULL, actor_id uuid NOT NULL,
  credential_epoch bigint NOT NULL CHECK (credential_epoch BETWEEN 1 AND 9007199254740991),
  destination_id uuid NOT NULL,
  state text NOT NULL CHECK (state IN ('active','revoked')),
  expires_at timestamptz NOT NULL,
  PRIMARY KEY (issuer,subject,session_id),
  FOREIGN KEY (issuer,subject,owner_id) REFERENCES pi15_control.identities(issuer,subject,owner_id),
  FOREIGN KEY (owner_id,actor_id) REFERENCES pi14_core.actors(owner_id,actor_id),
  FOREIGN KEY (owner_id,destination_id) REFERENCES pi14_core.contexts(owner_id,context_id)
);
CREATE TABLE pi15_control.bound_sessions (
  backend_pid integer NOT NULL, transaction_id xid8 NOT NULL, session_login name NOT NULL,
  issuer text NOT NULL, subject text NOT NULL, session_id uuid NOT NULL,
  token_expires_at timestamptz NOT NULL,
  PRIMARY KEY (backend_pid,transaction_id),
  FOREIGN KEY (issuer,subject,session_id) REFERENCES pi15_control.sessions(issuer,subject,session_id)
);
DO $$ DECLARE n text; BEGIN
  FOREACH n IN ARRAY ARRAY['identities','sessions','bound_sessions'] LOOP
    EXECUTE format('ALTER TABLE pi15_control.%I OWNER TO pi14_owner',n);
    EXECUTE format('ALTER TABLE pi15_control.%I ENABLE ROW LEVEL SECURITY',n);
    EXECUTE format('ALTER TABLE pi15_control.%I FORCE ROW LEVEL SECURITY',n);
  END LOOP;
END $$;
GRANT USAGE ON SCHEMA pi15_control,pi14_fixture TO pi15_binder,pi15_session_reader;
GRANT USAGE ON SCHEMA pi14_core TO pi15_session_reader;
GRANT EXECUTE ON FUNCTION pi14_fixture.current_context() TO pi15_session_reader;
-- Only the nonlogin resolver can look up pre-context session metadata.
-- Its fixed function uses the complete verified issuer/subject/session tuple; no content grants.
-- The composite FK enforces identity-to-Owner registration; the resolver cannot read identities.
GRANT SELECT ON pi15_control.sessions TO pi15_binder;
CREATE POLICY session_lookup ON pi15_control.sessions FOR SELECT TO pi15_binder USING (true);
GRANT SELECT ON pi15_control.sessions,pi15_control.bound_sessions,pi14_core.principals,pi14_core.actors TO pi15_session_reader;
CREATE POLICY session_owner ON pi15_control.sessions FOR SELECT TO pi15_session_reader USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY session_principal ON pi14_core.principals FOR SELECT TO pi15_session_reader USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY session_actor ON pi14_core.actors FOR SELECT TO pi15_session_reader USING (owner_id=(pi14_fixture.current_context()).owner_id);
CREATE POLICY own_bound_session ON pi15_control.bound_sessions FOR SELECT TO pi15_session_reader
USING (backend_pid=pg_backend_pid() AND transaction_id=pg_current_xact_id() AND session_login=session_user);
GRANT SELECT,INSERT,DELETE ON pi14_fixture.bindings,pi15_control.bound_sessions TO pi15_binder;
CREATE POLICY binder_context_select ON pi14_fixture.bindings FOR SELECT TO pi15_binder
USING (backend_pid=pg_backend_pid() AND transaction_id=pg_current_xact_id() AND session_login=session_user AND session_user='pi15_gateway');
CREATE POLICY binder_context_insert ON pi14_fixture.bindings FOR INSERT TO pi15_binder
WITH CHECK (backend_pid=pg_backend_pid() AND transaction_id=pg_current_xact_id() AND session_login=session_user AND session_user='pi15_gateway');
CREATE POLICY binder_context_delete ON pi14_fixture.bindings FOR DELETE TO pi15_binder
USING (backend_pid=pg_backend_pid() AND transaction_id=pg_current_xact_id() AND session_login=session_user AND session_user='pi15_gateway');
CREATE POLICY binder_session_select ON pi15_control.bound_sessions FOR SELECT TO pi15_binder
USING (backend_pid=pg_backend_pid() AND transaction_id=pg_current_xact_id() AND session_login=session_user AND session_user='pi15_gateway');
CREATE POLICY binder_session_insert ON pi15_control.bound_sessions FOR INSERT TO pi15_binder
WITH CHECK (backend_pid=pg_backend_pid() AND transaction_id=pg_current_xact_id() AND session_login=session_user AND session_user='pi15_gateway');
CREATE POLICY binder_session_delete ON pi15_control.bound_sessions FOR DELETE TO pi15_binder
USING (backend_pid=pg_backend_pid() AND transaction_id=pg_current_xact_id() AND session_login=session_user AND session_user='pi15_gateway');

CREATE FUNCTION pi15_entry.bind_verified(iss text,sub text,sid uuid,token_exp bigint,purpose text,destination uuid,scope_kind text,
  project uuid,device uuid,task uuid,agent uuid,model uuid,tool uuid) RETURNS void
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE s pi15_control.sessions;
BEGIN
  IF session_user<>'pi15_gateway' OR token_exp IS NULL OR token_exp NOT BETWEEN 1 AND 32503680000 THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI15_UNAUTHENTICATED';
  END IF;
  SELECT * INTO s FROM pi15_control.sessions x WHERE (x.issuer,x.subject,x.session_id)=(iss,sub,sid);
  IF NOT FOUND OR s.state<>'active' OR s.expires_at<=clock_timestamp() OR to_timestamp(token_exp)<=clock_timestamp() THEN
    RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI15_UNAUTHENTICATED';
  END IF;
  IF destination IS DISTINCT FROM s.destination_id THEN RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='PI15_FORBIDDEN'; END IF;
  INSERT INTO pi14_fixture.bindings VALUES (pg_backend_pid(),pg_current_xact_id(),session_user,s.owner_id,s.actor_id,s.credential_epoch,purpose,s.destination_id,scope_kind,project,device,task,agent,model,tool);
  INSERT INTO pi15_control.bound_sessions VALUES (pg_backend_pid(),pg_current_xact_id(),session_user,iss,sub,sid,to_timestamp(token_exp));
END $$;
ALTER FUNCTION pi15_entry.bind_verified(text,text,uuid,bigint,text,uuid,text,uuid,uuid,uuid,uuid,uuid,uuid) OWNER TO pi15_binder;
CREATE FUNCTION pi15_entry.clear_context() RETURNS void
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN
  DELETE FROM pi15_control.bound_sessions WHERE backend_pid=pg_backend_pid() AND transaction_id=pg_current_xact_id() AND session_login=session_user;
  DELETE FROM pi14_fixture.bindings WHERE backend_pid=pg_backend_pid() AND transaction_id=pg_current_xact_id() AND session_login=session_user;
END $$;
ALTER FUNCTION pi15_entry.clear_context() OWNER TO pi15_binder;

CREATE FUNCTION pi15_control.current_session_valid() RETURNS boolean
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
  SELECT EXISTS (
    SELECT 1 FROM pi15_control.bound_sessions b JOIN pi15_control.sessions s
      ON (s.issuer,s.subject,s.session_id)=(b.issuer,b.subject,b.session_id)
    JOIN pi14_core.principals p ON p.owner_id=s.owner_id
    JOIN pi14_core.actors a ON (a.owner_id,a.actor_id)=(s.owner_id,s.actor_id)
    WHERE b.backend_pid=pg_backend_pid() AND b.transaction_id=pg_current_xact_id() AND b.session_login=session_user
      AND s.state='active' AND s.expires_at>clock_timestamp() AND b.token_expires_at>clock_timestamp()
      AND p.state='active' AND a.state='active' AND a.credential_epoch=s.credential_epoch
      AND (s.owner_id,s.actor_id,s.credential_epoch)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id,(pi14_fixture.current_context()).credential_epoch)
  )
$$;
ALTER FUNCTION pi15_control.current_session_valid() OWNER TO pi15_session_reader;
GRANT USAGE ON SCHEMA pi15_control,pi15_private,pi14_entry TO pi14_reader;
GRANT EXECUTE ON FUNCTION pi15_control.current_session_valid() TO pi14_reader;
-- Defense in depth: the existing RLS reader also needs a current bound session in this overlay.
CREATE POLICY current_session_items ON pi14_core.items AS RESTRICTIVE FOR SELECT TO pi14_reader USING (pi15_control.current_session_valid());
CREATE POLICY current_session_revisions ON pi14_core.revisions AS RESTRICTIVE FOR SELECT TO pi14_reader USING (pi15_control.current_session_valid());
CREATE FUNCTION pi15_private.require_request(act text) RETURNS void
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog AS $$
BEGIN
  IF NOT pi15_control.current_session_valid() THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI15_UNAUTHENTICATED'; END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pi14_core.grants g CROSS JOIN LATERAL unnest(g.domains) d(dom)
      CROSS JOIN LATERAL unnest(g.kinds) k(kind) CROSS JOIN LATERAL unnest(g.sensitivities) s(sensitivity)
    WHERE g.owner_id=(pi14_fixture.current_context()).owner_id AND g.actor_id=(pi14_fixture.current_context()).actor_id
      AND pi14_private.allowed(g.owner_id,g.scope_id,act,d.dom,k.kind,s.sensitivity)
  ) THEN RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='PI15_FORBIDDEN'; END IF;
END $$;
ALTER FUNCTION pi15_private.require_request(text) OWNER TO pi14_owner;
CREATE FUNCTION pi15_entry.read_current(rid uuid) RETURNS TABLE(record_id uuid,version bigint,title text,payload jsonb,scope_id uuid)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN
  PERFORM 1 FROM pi14_core.principals WHERE owner_id=(pi14_fixture.current_context()).owner_id FOR SHARE;
  PERFORM pi15_private.require_request('read');
  RETURN QUERY SELECT * FROM pi14_entry.read_current(rid);
  PERFORM pi15_private.require_request('read');
END $$;
ALTER FUNCTION pi15_entry.read_current(uuid) OWNER TO pi14_reader;
CREATE FUNCTION pi15_entry.search_current(q text) RETURNS TABLE(record_id uuid,title text)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN
  PERFORM 1 FROM pi14_core.principals WHERE owner_id=(pi14_fixture.current_context()).owner_id FOR SHARE;
  PERFORM pi15_private.require_request('read');PERFORM pi15_private.require_request('search');
  RETURN QUERY SELECT * FROM pi14_entry.search_current(q);
  PERFORM pi15_private.require_request('read');PERFORM pi15_private.require_request('search');
END $$;
ALTER FUNCTION pi15_entry.search_current(text) OWNER TO pi14_reader;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA pi15_entry,pi15_private,pi15_control FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pi15_private.require_request(text) TO pi14_reader;
GRANT CONNECT ON DATABASE postgres TO pi15_gateway;
GRANT USAGE ON SCHEMA pi15_entry TO pi15_gateway;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA pi15_entry TO pi15_gateway;
-- No table DML/DDL, executor membership, signing key, enrollment or session mutation to gateway.
-- No production Auth/PKCE/pairing/refresh/signing service, cloud resources, or real data.
