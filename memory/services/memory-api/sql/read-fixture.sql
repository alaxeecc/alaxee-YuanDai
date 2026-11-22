-- CANDIDATE, LOCAL SYNTHETIC OVERLAY ONLY. Not a cloud migration or production bootstrap.
-- Requires the UNCHANGED PI-1.4/1.5/1.6 fixtures in a freshly owned, TCP-disabled PG 17.11.
-- The gateway verifies user signatures; SQL trusts only its narrow role, not arbitrary client assertions.
DO $$ BEGIN
  IF session_user <> 'pi14_admin' OR current_setting('server_version_num') <> '170011'
    OR current_setting('listen_addresses') <> ''
    OR current_setting('pi1.memory_rpc_fixture', true) IS DISTINCT FROM 'fresh-synthetic-only' THEN
    RAISE EXCEPTION 'MEMORY_RPC_FRESH_LOCAL_FIXTURE_REQUIRED';
  END IF;
END $$;
CREATE ROLE authenticator NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE pi1_memory_rpc_gateway_v1 NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE pi1_memory_rpc_executor_v1 NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
GRANT pi1_memory_rpc_gateway_v1 TO authenticator WITH INHERIT FALSE, SET TRUE;
GRANT CONNECT ON DATABASE postgres TO authenticator;
CREATE SCHEMA pi1_memory_rpc_v1 AUTHORIZATION pi14_owner;
CREATE SCHEMA pi1_memory_rpc_private_v1 AUTHORIZATION pi14_owner;
CREATE SCHEMA pi1_memory_rpc_control_v1 AUTHORIZATION pi14_owner;

-- Exclude the old entry roles BEFORE any request, only in this new disposable target.
ALTER ROLE pi14_api NOLOGIN;
REVOKE CONNECT ON DATABASE postgres FROM pi14_api, pi15_gateway;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA pi14_entry, pi15_entry, pi16_entry FROM pi14_api, pi15_gateway;
REVOKE ALL ON SCHEMA pi14_entry, pi15_entry, pi16_entry FROM pi14_api, pi15_gateway;

CREATE TABLE pi1_memory_rpc_control_v1.clients (
  owner_id uuid NOT NULL REFERENCES pi14_core.principals,
  client_id uuid NOT NULL,
  actor_id uuid NOT NULL,
  destination_id uuid NOT NULL,
  state text NOT NULL CHECK (state IN ('active','retired')),
  credential_epoch bigint NOT NULL CHECK (credential_epoch BETWEEN 1 AND 9007199254740991),
  PRIMARY KEY (owner_id,client_id),
  FOREIGN KEY (owner_id,actor_id) REFERENCES pi14_core.actors,
  FOREIGN KEY (owner_id,destination_id) REFERENCES pi14_core.contexts
);
ALTER TABLE pi15_control.sessions ADD CONSTRAINT rpc_session_owner UNIQUE (issuer,subject,session_id,owner_id);
CREATE TABLE pi1_memory_rpc_control_v1.session_clients (
  issuer text NOT NULL, subject text NOT NULL, session_id uuid NOT NULL, owner_id uuid NOT NULL,
  client_id uuid NOT NULL,
  client_epoch bigint NOT NULL CHECK (client_epoch BETWEEN 1 AND 9007199254740991),
  PRIMARY KEY (issuer,subject,session_id),
  FOREIGN KEY (issuer,subject,session_id,owner_id) REFERENCES pi15_control.sessions(issuer,subject,session_id,owner_id),
  FOREIGN KEY (owner_id,client_id) REFERENCES pi1_memory_rpc_control_v1.clients
);
CREATE TABLE pi1_memory_rpc_control_v1.authorities (
  owner_id uuid PRIMARY KEY REFERENCES pi14_core.principals,
  issuer text NOT NULL CHECK (length(issuer) BETWEEN 1 AND 256),
  generation uuid NOT NULL,
  admission_epoch bigint NOT NULL CHECK (admission_epoch BETWEEN 1 AND 9007199254740991),
  -- This is synthetic admission, not independent currentness or a real restore permit.
  state text NOT NULL CHECK (state IN ('synthetic_only','isolated'))
);
CREATE TABLE pi1_memory_rpc_control_v1.bound_clients (
  backend_pid integer NOT NULL, transaction_id xid8 NOT NULL, session_login name NOT NULL,
  owner_id uuid NOT NULL, client_id uuid NOT NULL, client_epoch bigint NOT NULL,
  generation uuid NOT NULL, admission_epoch bigint NOT NULL,
  PRIMARY KEY (backend_pid,transaction_id)
);
CREATE TABLE pi1_memory_rpc_control_v1.cursors (
  owner_id uuid NOT NULL REFERENCES pi14_core.principals,
  handle_hash bytea NOT NULL CHECK (octet_length(handle_hash)=32),
  binding_hash bytea NOT NULL CHECK (octet_length(binding_hash)=32),
  policy_epoch bigint NOT NULL, data_epoch bigint NOT NULL,
  next_transition timestamptz, generation uuid NOT NULL, admission_epoch bigint NOT NULL,
  after_id uuid NOT NULL, expires_at timestamptz NOT NULL,
  PRIMARY KEY (owner_id,handle_hash)
);
DO $$ DECLARE n text; BEGIN
  FOREACH n IN ARRAY ARRAY['clients','session_clients','authorities','bound_clients','cursors'] LOOP
    EXECUTE format('ALTER TABLE pi1_memory_rpc_control_v1.%I OWNER TO pi14_owner',n);
    EXECUTE format('ALTER TABLE pi1_memory_rpc_control_v1.%I ENABLE ROW LEVEL SECURITY',n);
    EXECUTE format('ALTER TABLE pi1_memory_rpc_control_v1.%I FORCE ROW LEVEL SECURITY',n);
  END LOOP;
  FOREACH n IN ARRAY ARRAY['clients','session_clients','authorities'] LOOP
    EXECUTE format('CREATE POLICY resolver_lookup ON pi1_memory_rpc_control_v1.%I FOR SELECT TO pi1_memory_rpc_executor_v1 USING (true)',n);
    EXECUTE format('CREATE TRIGGER rpc_policy_epoch AFTER INSERT OR UPDATE OR DELETE ON pi1_memory_rpc_control_v1.%I FOR EACH ROW EXECUTE FUNCTION pi16_private.bump_epoch(''policy'')',n);
  END LOOP;
END $$;

GRANT USAGE ON SCHEMA pi1_memory_rpc_control_v1,pi1_memory_rpc_private_v1,pi14_fixture,pi15_control,pi15_entry,pi16_entry TO pi1_memory_rpc_executor_v1;
GRANT SELECT ON pi15_control.sessions TO pi1_memory_rpc_executor_v1;
CREATE POLICY rpc_session_lookup ON pi15_control.sessions FOR SELECT TO pi1_memory_rpc_executor_v1 USING (true);
GRANT SELECT ON pi1_memory_rpc_control_v1.clients,pi1_memory_rpc_control_v1.session_clients,pi1_memory_rpc_control_v1.authorities TO pi1_memory_rpc_executor_v1;
GRANT SELECT,INSERT,DELETE ON pi14_fixture.bindings,pi15_control.bound_sessions,pi1_memory_rpc_control_v1.bound_clients TO pi1_memory_rpc_executor_v1;
DO $$ DECLARE t text; BEGIN
  FOREACH t IN ARRAY ARRAY['pi14_fixture.bindings','pi15_control.bound_sessions','pi1_memory_rpc_control_v1.bound_clients'] LOOP
    EXECUTE format('CREATE POLICY rpc_own_binding ON %s TO pi1_memory_rpc_executor_v1
      USING (backend_pid=pg_backend_pid() AND transaction_id=pg_current_xact_id() AND session_login=session_user
        AND session_user=''authenticator'' AND current_setting(''role'',true)=''pi1_memory_rpc_gateway_v1'')
      WITH CHECK (backend_pid=pg_backend_pid() AND transaction_id=pg_current_xact_id() AND session_login=session_user
        AND session_user=''authenticator'' AND current_setting(''role'',true)=''pi1_memory_rpc_gateway_v1'')',t);
  END LOOP;
END $$;
GRANT SELECT,INSERT,DELETE ON pi1_memory_rpc_control_v1.cursors TO pi1_memory_rpc_executor_v1;
CREATE POLICY rpc_own_cursors ON pi1_memory_rpc_control_v1.cursors TO pi1_memory_rpc_executor_v1
  USING (owner_id=(pi14_fixture.current_context()).owner_id)
  WITH CHECK (owner_id=(pi14_fixture.current_context()).owner_id);
GRANT EXECUTE ON FUNCTION pi14_fixture.current_context(),pi15_control.current_session_valid(),pi16_entry.snapshot_state(text),
  pi16_entry.get_current(uuid),pi16_entry.search_current(text,text[],text[],text[],uuid,integer) TO pi1_memory_rpc_executor_v1;

CREATE FUNCTION pi1_memory_rpc_private_v1.client_valid() RETURNS boolean
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
  SELECT session_user='authenticator' AND current_setting('role',true)='pi1_memory_rpc_gateway_v1'
    AND pi15_control.current_session_valid() AND EXISTS (
    SELECT 1 FROM pi1_memory_rpc_control_v1.bound_clients b
    JOIN pi15_control.bound_sessions bs USING (backend_pid,transaction_id,session_login)
    JOIN pi1_memory_rpc_control_v1.session_clients sc
      ON (sc.issuer,sc.subject,sc.session_id,sc.owner_id)=(bs.issuer,bs.subject,bs.session_id,b.owner_id)
    JOIN pi1_memory_rpc_control_v1.clients c ON (c.owner_id,c.client_id)=(sc.owner_id,sc.client_id)
    JOIN pi1_memory_rpc_control_v1.authorities a ON a.owner_id=b.owner_id
    WHERE b.backend_pid=pg_backend_pid() AND b.transaction_id=pg_current_xact_id() AND b.session_login=session_user
      AND c.state='active' AND (c.client_id,c.credential_epoch)=(b.client_id,b.client_epoch)
      AND sc.client_epoch=c.credential_epoch AND c.actor_id=(pi14_fixture.current_context()).actor_id
      AND c.destination_id=(pi14_fixture.current_context()).destination_id
      AND a.state='synthetic_only' AND (a.generation,a.admission_epoch)=(b.generation,b.admission_epoch)
      AND a.issuer=bs.issuer
  )
$$;
ALTER FUNCTION pi1_memory_rpc_private_v1.client_valid() OWNER TO pi1_memory_rpc_executor_v1;
GRANT USAGE ON SCHEMA pi1_memory_rpc_private_v1 TO pi14_reader;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_private_v1.client_valid() TO pi14_reader;
CREATE POLICY rpc_current_client_items ON pi14_core.items AS RESTRICTIVE FOR SELECT TO pi14_reader
  USING (pi1_memory_rpc_private_v1.client_valid());
CREATE POLICY rpc_current_client_revisions ON pi14_core.revisions AS RESTRICTIVE FOR SELECT TO pi14_reader
  USING (pi1_memory_rpc_private_v1.client_valid());

-- Defense-in-depth checks on a trusted gateway's JSONB arguments. NOT a replacement raw JSON decoder.
CREATE FUNCTION pi1_memory_rpc_private_v1.keys(v jsonb,required text[],optional text[] DEFAULT '{}') RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog AS $$
  SELECT CASE WHEN jsonb_typeof(v)='object' THEN v ?& required
    AND NOT EXISTS (SELECT 1 FROM jsonb_object_keys(v) k WHERE NOT (k=ANY(required||optional))) ELSE false END
$$;
CREATE FUNCTION pi1_memory_rpc_private_v1.uuid_value(v jsonb) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog AS $$
  SELECT coalesce(jsonb_typeof(v)='string' AND v#>>'{}' ~ '^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$',false)
$$;
CREATE FUNCTION pi1_memory_rpc_private_v1.strings(v jsonb,allowed text[],cap integer) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog AS $$
  SELECT CASE WHEN jsonb_typeof(v)='array' THEN jsonb_array_length(v) BETWEEN 1 AND cap
    AND NOT EXISTS (SELECT 1 FROM jsonb_array_elements(v) x WHERE jsonb_typeof(x)<>'string' OR NOT (x#>>'{}'=ANY(allowed)))
    AND (SELECT count(DISTINCT x) FROM jsonb_array_elements(v) x)=jsonb_array_length(v) ELSE false END
$$;
CREATE FUNCTION pi1_memory_rpc_private_v1.valid_request(r jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog AS $$
DECLARE c jsonb:=r->'context'; s jsonb:=c->'scope'; b jsonb:=r->'body'; f jsonb:=b->'filter'; p jsonb:=b->'page'; k text;
BEGIN
  IF pi1_memory_rpc_private_v1.keys(r,ARRAY['api_version','request_id','operation','context','body']) IS NOT TRUE
    OR r->>'api_version' IS DISTINCT FROM '0.1' OR jsonb_typeof(r->'api_version') IS DISTINCT FROM 'string'
    OR NOT pi1_memory_rpc_private_v1.uuid_value(r->'request_id')
    OR r->>'operation' NOT IN ('knowledge.get','knowledge.search') OR jsonb_typeof(r->'operation') IS DISTINCT FROM 'string'
    OR pi1_memory_rpc_private_v1.keys(c,ARRAY['purpose','scope','destination_id']) IS NOT TRUE
    OR c->>'purpose' NOT IN ('development','research','personal','maintenance') OR jsonb_typeof(c->'purpose') IS DISTINCT FROM 'string'
    OR NOT pi1_memory_rpc_private_v1.uuid_value(c->'destination_id')
    OR pi1_memory_rpc_private_v1.keys(s,ARRAY['kind'],ARRAY['project_id','device_id','task_id','agent_id','model_id','tool_id']) IS NOT TRUE THEN RETURN false; END IF;
  IF s->>'kind'='user' THEN
    IF s<>'{"kind":"user"}'::jsonb THEN RETURN false; END IF;
  ELSIF s->>'kind'='restricted' THEN
    IF (SELECT count(*) FROM jsonb_object_keys(s))<2 THEN RETURN false; END IF;
  ELSE RETURN false; END IF;
  FOREACH k IN ARRAY ARRAY['project_id','device_id','task_id','agent_id','model_id','tool_id'] LOOP
    IF s ? k AND NOT pi1_memory_rpc_private_v1.uuid_value(s->k) THEN RETURN false; END IF;
  END LOOP;
  IF r->>'operation'='knowledge.get' THEN
    RETURN pi1_memory_rpc_private_v1.keys(b,ARRAY['record_id']) AND pi1_memory_rpc_private_v1.uuid_value(b->'record_id');
  END IF;
  IF pi1_memory_rpc_private_v1.keys(b,ARRAY['query','filter','page']) IS NOT TRUE
    OR jsonb_typeof(b->'query') IS DISTINCT FROM 'string' OR length(b->>'query') NOT BETWEEN 1 AND 512
    OR b->>'query' !~ '[^[:space:]]'
    OR pi1_memory_rpc_private_v1.keys(f,'{}',ARRAY['domains','kinds','states']) IS NOT TRUE
    OR pi1_memory_rpc_private_v1.keys(p,ARRAY['limit','cursor']) IS NOT TRUE
    OR jsonb_typeof(p->'limit') IS DISTINCT FROM 'number' OR p->>'limit' !~ '^[1-9][0-9]{0,2}$' THEN RETURN false; END IF;
  IF (p->>'limit')::integer NOT BETWEEN 1 AND 100 THEN RETURN false; END IF;
  IF p->'cursor'<>'null'::jsonb AND (jsonb_typeof(p->'cursor') IS DISTINCT FROM 'string'
    OR length(p->>'cursor') NOT BETWEEN 16 AND 2048 OR p->>'cursor' !~ '^[A-Za-z0-9_-]+$') THEN RETURN false; END IF;
  IF f ? 'domains' AND NOT pi1_memory_rpc_private_v1.strings(f->'domains',ARRAY['personal','project','agent_model','device','engineering','tool','task','relation'],8) THEN RETURN false; END IF;
  IF f ? 'kinds' AND NOT pi1_memory_rpc_private_v1.strings(f->'kinds',ARRAY['fact','preference','episode','decision','experience','task_state','relation'],7) THEN RETURN false; END IF;
  IF f ? 'states' AND NOT pi1_memory_rpc_private_v1.strings(f->'states',ARRAY['candidate','active','superseded','deprecated','rejected'],5) THEN RETURN false; END IF;
  RETURN true;
END $$;
CREATE FUNCTION pi1_memory_rpc_private_v1.failure(r jsonb,code text) RETURNS jsonb
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog AS $$
  SELECT jsonb_build_object('api_version','0.1','request_id',r->'request_id','operation',r->'operation','status','error',
    'error',jsonb_build_object('code',code,'retryable',code='UNAVAILABLE'))
$$;

CREATE FUNCTION pi1_memory_rpc_private_v1.run_read(p_profile text,p_identity jsonb,p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE
  s pi15_control.sessions; cl pi1_memory_rpc_control_v1.clients; a pi1_memory_rpc_control_v1.authorities;
  sc pi1_memory_rpc_control_v1.session_clients; old pi1_memory_rpc_control_v1.cursors;
  c jsonb:=p_request->'context'; scope jsonb:=c->'scope'; b jsonb:=p_request->'body';
  state record; final_state record; result jsonb; items jsonb:='[]'; row record;
  searching boolean:=p_request->>'operation'='knowledge.search'; act text; limit_n integer:=1; after_id uuid;
  binding bytea; handle text; more boolean:=false; domains text[]; kinds text[]; error_message text; public_code text;
  issued numeric; expires numeric; deleted integer;
BEGIN
  IF session_user<>'authenticator' OR current_setting('role',true) IS DISTINCT FROM 'pi1_memory_rpc_gateway_v1'
    OR current_setting('request.method',true) IS DISTINCT FROM 'POST'
    OR current_setting('transaction_isolation')<>'read committed' THEN RAISE EXCEPTION 'MEMORY_RPC_CALLER_REQUIRED'; END IF;
  IF p_profile IS DISTINCT FROM 'supabase-https-rpc-read.v1-candidate'
    OR octet_length(p_request::text)>524288 OR pi1_memory_rpc_private_v1.valid_request(p_request) IS NOT TRUE THEN
    RETURN pi1_memory_rpc_private_v1.failure(NULL,'INVALID_REQUEST');
  END IF;
  -- The exception block is a subtransaction: known failures undo ALL bindings/cursor changes.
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
    act:=CASE WHEN searching THEN 'search' ELSE 'read' END;
    SELECT * INTO state FROM pi16_entry.snapshot_state(act);
    -- Existing RLS uses statement_timestamp. A single RPC must reject a boundary that
    -- passed even WHILE waiting for the initial Owner lock; simply repeating that timestamp is unsafe.
    IF state.owner_id IS NULL OR (state.next_transition IS NOT NULL AND state.next_transition::timestamptz<=clock_timestamp()) THEN RAISE EXCEPTION 'MEMORY_RPC_UNAVAILABLE'; END IF;
    -- The Client may have been revoked while acquiring the Owner lock. Do not let
    -- restrictive RLS turn that into a misleading NOT_FOUND before the final check.
    IF NOT pi1_memory_rpc_private_v1.client_valid() THEN RAISE EXCEPTION 'MEMORY_RPC_UNAUTHENTICATED'; END IF;
    IF searching THEN
      IF b->'filter' ? 'states' AND b->'filter'->'states'<>'["active"]'::jsonb THEN RAISE EXCEPTION 'MEMORY_RPC_FORBIDDEN'; END IF;
      limit_n:=(b->'page'->>'limit')::integer;
      binding:=sha256(convert_to(jsonb_build_object('request',p_request-'request_id'-'body','body',b-'page',
        'limit',limit_n,'identity',p_identity- 'issued_at'-'expires_at','owner',s.owner_id,'actor',s.actor_id,
        'client',cl.client_id,'actor_epoch',s.credential_epoch,'client_epoch',cl.credential_epoch)::text,'UTF8'));
      IF b->'page'->'cursor'<>'null'::jsonb THEN
        SELECT * INTO old FROM pi1_memory_rpc_control_v1.cursors x WHERE x.owner_id=s.owner_id
          AND x.handle_hash=sha256(convert_to(b->'page'->>'cursor','UTF8'));
        IF NOT FOUND OR old.expires_at<=clock_timestamp() OR old.binding_hash<>binding
          OR old.policy_epoch<>state.policy_epoch::bigint OR old.data_epoch<>state.data_epoch::bigint
          OR old.next_transition IS DISTINCT FROM state.next_transition::timestamptz
          OR (old.generation,old.admission_epoch)<>(a.generation,a.admission_epoch) THEN RAISE EXCEPTION 'MEMORY_RPC_STALE_CURSOR'; END IF;
        after_id:=old.after_id;
      END IF;
      IF b->'filter' ? 'domains' THEN SELECT array_agg(x) INTO domains FROM jsonb_array_elements_text(b->'filter'->'domains') x; END IF;
      IF b->'filter' ? 'kinds' THEN SELECT array_agg(x) INTO kinds FROM jsonb_array_elements_text(b->'filter'->'kinds') x; END IF;
      FOR row IN SELECT * FROM pi16_entry.search_current(b->>'query',domains,kinds,ARRAY['active'],after_id,limit_n+1) LOOP
        items:=items||jsonb_build_array(row.item_text::jsonb);
      END LOOP;
      more:=jsonb_array_length(items)>limit_n;
      IF more THEN items:=items-(jsonb_array_length(items)-1); END IF;
    ELSE
      FOR row IN SELECT * FROM pi16_entry.get_current((b->>'record_id')::uuid) LOOP items:=items||jsonb_build_array(row.item_text::jsonb); END LOOP;
      IF jsonb_array_length(items)=0 THEN RAISE EXCEPTION 'MEMORY_RPC_NOT_FOUND'; END IF;
      IF jsonb_array_length(items)<>1 THEN RAISE EXCEPTION 'MEMORY_RPC_INTEGRITY_ERROR'; END IF;
    END IF;
    LOOP
      result:=jsonb_build_object('api_version','0.1','request_id',p_request->'request_id','operation',p_request->>'operation','status','ok',
        'policy_version',state.policy_epoch::bigint,'data',CASE WHEN searching THEN jsonb_build_object('items',items,'next_cursor',CASE WHEN more THEN repeat('A',43) ELSE NULL END)
          ELSE jsonb_build_object('item',items->0) END);
      EXIT WHEN octet_length(result::text)<=262144;
      IF NOT searching OR jsonb_array_length(items)<=1 THEN RAISE EXCEPTION 'MEMORY_RPC_INTEGRITY_ERROR'; END IF;
      more:=true; items:=items-(jsonb_array_length(items)-1);
    END LOOP;
    SELECT * INTO final_state FROM pi16_entry.snapshot_state(act);
    IF to_jsonb(final_state) IS DISTINCT FROM to_jsonb(state)
      OR (state.next_transition IS NOT NULL AND state.next_transition::timestamptz<=clock_timestamp()) THEN RAISE EXCEPTION 'MEMORY_RPC_UNAVAILABLE'; END IF;
    IF NOT pi1_memory_rpc_private_v1.client_valid() OR expires<=extract(epoch FROM clock_timestamp()) THEN RAISE EXCEPTION 'MEMORY_RPC_UNAUTHENTICATED'; END IF;
    IF more THEN
      -- Owner SHARE locks serialize policy/data changes, NOT concurrent readers.
      -- Serialize cursor allocation through COMMIT so count+insert is a real cap.
      -- A 64-bit hash collision only adds contention; this lock is not an authorization primitive.
      PERFORM pg_advisory_xact_lock(hashtextextended('pi1_memory_rpc_cursor_v1:'||s.owner_id::text,0));
      DELETE FROM pi1_memory_rpc_control_v1.cursors x WHERE x.owner_id=s.owner_id AND x.expires_at<=clock_timestamp();
      IF (SELECT count(*) FROM pi1_memory_rpc_control_v1.cursors x WHERE x.owner_id=s.owner_id)>=256 THEN RAISE EXCEPTION 'MEMORY_RPC_UNAVAILABLE'; END IF;
      -- Two core UUID CSPRNG outputs, 244 random bits; no pgcrypto/extension/signing key required.
      handle:=translate(rtrim(encode(uuid_send(gen_random_uuid())||uuid_send(gen_random_uuid()),'base64'),'='),'+/','-_');
      INSERT INTO pi1_memory_rpc_control_v1.cursors VALUES (s.owner_id,sha256(convert_to(handle,'UTF8')),binding,
        state.policy_epoch::bigint,state.data_epoch::bigint,state.next_transition::timestamptz,a.generation,a.admission_epoch,
        (items->(jsonb_array_length(items)-1)->>'record_id')::uuid,clock_timestamp()+interval '60 seconds');
      result:=jsonb_set(result,'{data,next_cursor}',to_jsonb(handle));
    END IF;
    IF (state.next_transition IS NOT NULL AND state.next_transition::timestamptz<=clock_timestamp()) THEN RAISE EXCEPTION 'MEMORY_RPC_UNAVAILABLE'; END IF;
    IF NOT pi1_memory_rpc_private_v1.client_valid() OR expires<=extract(epoch FROM clock_timestamp()) THEN RAISE EXCEPTION 'MEMORY_RPC_UNAUTHENTICATED'; END IF;
    -- The old clear_context runs as pi15_binder and its fixed-login RLS cannot delete
    -- authenticator rows. Clean via this profile's own executor/policies; never weaken the old guard.
    DELETE FROM pi1_memory_rpc_control_v1.bound_clients WHERE backend_pid=pg_backend_pid() AND transaction_id=pg_current_xact_id() AND session_login=session_user;
    GET DIAGNOSTICS deleted=ROW_COUNT;
    IF deleted<>1 THEN RAISE EXCEPTION 'MEMORY_RPC_INTEGRITY_ERROR'; END IF;
    DELETE FROM pi15_control.bound_sessions WHERE backend_pid=pg_backend_pid() AND transaction_id=pg_current_xact_id() AND session_login=session_user;
    GET DIAGNOSTICS deleted=ROW_COUNT;
    IF deleted<>1 THEN RAISE EXCEPTION 'MEMORY_RPC_INTEGRITY_ERROR'; END IF;
    DELETE FROM pi14_fixture.bindings WHERE backend_pid=pg_backend_pid() AND transaction_id=pg_current_xact_id() AND session_login=session_user;
    GET DIAGNOSTICS deleted=ROW_COUNT;
    IF deleted<>1 THEN RAISE EXCEPTION 'MEMORY_RPC_INTEGRITY_ERROR'; END IF;
    RETURN result; -- Still BEFORE transaction COMMIT. No committed/currentness/authorization flag is fabricated.
  EXCEPTION WHEN OTHERS THEN
    GET STACKED DIAGNOSTICS error_message=MESSAGE_TEXT;
    public_code:=CASE error_message
      WHEN 'MEMORY_RPC_UNAUTHENTICATED' THEN 'UNAUTHENTICATED' WHEN 'PI15_UNAUTHENTICATED' THEN 'UNAUTHENTICATED'
      WHEN 'MEMORY_RPC_FORBIDDEN' THEN 'FORBIDDEN' WHEN 'PI15_FORBIDDEN' THEN 'FORBIDDEN' WHEN 'PI16_FORBIDDEN' THEN 'FORBIDDEN'
      WHEN 'MEMORY_RPC_NOT_FOUND' THEN 'NOT_FOUND' WHEN 'MEMORY_RPC_STALE_CURSOR' THEN 'STALE_CURSOR'
      WHEN 'MEMORY_RPC_INTEGRITY_ERROR' THEN 'INTEGRITY_ERROR' WHEN 'PI16_INTEGRITY_ERROR' THEN 'INTEGRITY_ERROR'
      ELSE 'UNAVAILABLE' END;
    RETURN pi1_memory_rpc_private_v1.failure(p_request,public_code);
  END;
END $$;
ALTER FUNCTION pi1_memory_rpc_private_v1.run_read(text,jsonb,jsonb) OWNER TO pi1_memory_rpc_executor_v1;
CREATE FUNCTION pi1_memory_rpc_v1.read_dispatch(p_profile text,p_identity jsonb,p_request jsonb) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
  IF session_user<>'authenticator' OR current_user<>'pi1_memory_rpc_gateway_v1' THEN RAISE EXCEPTION 'MEMORY_RPC_CALLER_REQUIRED'; END IF;
  PERFORM set_config('response.headers','[{"Cache-Control":"no-store"}]',true);
  RETURN pi1_memory_rpc_private_v1.run_read(p_profile,p_identity,p_request);
END $$;
ALTER FUNCTION pi1_memory_rpc_v1.read_dispatch(text,jsonb,jsonb) OWNER TO pi14_owner;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA pi1_memory_rpc_v1,pi1_memory_rpc_private_v1 FROM PUBLIC;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA pi1_memory_rpc_private_v1 TO pi1_memory_rpc_executor_v1;
GRANT USAGE ON SCHEMA pi1_memory_rpc_v1,pi1_memory_rpc_private_v1 TO pi1_memory_rpc_gateway_v1;
GRANT EXECUTE ON FUNCTION pi1_memory_rpc_v1.read_dispatch(text,jsonb,jsonb),pi1_memory_rpc_private_v1.run_read(text,jsonb,jsonb) TO pi1_memory_rpc_gateway_v1;
-- No enroll/refresh/write/history/maintenance/export/restore endpoint. Runtime gets no tables or executor membership.
